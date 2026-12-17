#!/bin/bash
# Fails unless the service runs the task definition this deploy registered and its
# PRIMARY deployment completed. The services-stable waiter also succeeds after a
# circuit breaker or alarm rollback, since the service settles on the old revision, and
# returns while the deployment alarms' bake time still holds the rollout IN_PROGRESS,
# so this polls until the rollout leaves IN_PROGRESS or the budget runs out
# (decisions/deployment.md).
#
# Usage: verify-ecs-deployment.sh <registered task definition ARN>
# Environment: VERIFY_CLUSTER, VERIFY_SERVICE, VERIFY_POLL_SECONDS, VERIFY_TIMEOUT_SECONDS

set -euo pipefail

registered="${1:-}"
cluster="${VERIFY_CLUSTER:?VERIFY_CLUSTER is required}"
service="${VERIFY_SERVICE:?VERIFY_SERVICE is required}"
poll="${VERIFY_POLL_SECONDS:?VERIFY_POLL_SECONDS is required}"
timeout="${VERIFY_TIMEOUT_SECONDS:?VERIFY_TIMEOUT_SECONDS is required}"

if [[ -z "$registered" ]]; then
  echo "No task definition was registered, so the deployment did not start." >&2
  exit 1
fi

started=$SECONDS
while true; do
  services=$(aws ecs describe-services --cluster "$cluster" --services "$service" --output json)
  current=$(jq -r '.services[0].taskDefinition' <<< "$services")
  rollout=$(jq -r '[.services[0].deployments[] | select(.status == "PRIMARY")][0].rolloutState // "UNKNOWN"' <<< "$services")
  reason=$(jq -r '[.services[0].deployments[] | select(.status == "PRIMARY")][0].rolloutStateReason // ""' <<< "$services")
  elapsed=$(( SECONDS - started ))

  if [[ "$current" != "$registered" ]]; then
    echo "Deployment rolled back (circuit breaker or alarm): the service runs ${current##*/}, not ${registered##*/}. ${reason}" >&2
    exit 1
  fi
  case "$rollout" in
    COMPLETED)
      echo "The service runs ${registered##*/} and its deployment completed (${elapsed} s after the waiter)."
      exit 0
      ;;
    IN_PROGRESS)
      if (( elapsed >= timeout )); then
        echo "Deployment of ${registered##*/} is still IN_PROGRESS after ${elapsed} s. ${reason}" >&2
        exit 1
      fi
      echo "Deployment of ${registered##*/} is IN_PROGRESS after ${elapsed} s (alarm bake time); polling again."
      # Never sleep past the deadline: the last poll happens at the budget's end.
      remaining=$(( timeout - elapsed ))
      sleep $(( poll < remaining ? poll : remaining ))
      ;;
    *)
      echo "Deployment of ${registered##*/} is ${rollout}, not COMPLETED. ${reason}" >&2
      exit 1
      ;;
  esac
done

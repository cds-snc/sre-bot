#!/usr/bin/env zsh
# Production deploy checks: a baseline before a merge and verification after its deploy. Read-only:
# describe, get and Logs Insights queries only; no write, registration, update-service or workflow dispatch.
# Never prints a secret: values stay in local variables and are compared in-process; log samples are masked.
# The deploy and terraform apply workflows run post edge as their jobs' last steps (role sre-bot-checks); a developer runs
# pre, and post with log samples, by hand (decisions/deployment.md, Post-deploy checks).
#
# Usage (from any directory; needs AWS read credentials, and gh auth outside GitHub Actions):
#   zsh bin/deploy-checks.zsh pre [CHECK ...]   # before a merge: rollback image tag, task definition, 24h baseline,
#                                               # plus the pre part of each named task check that has one
#   zsh bin/deploy-checks.zsh post [CHECK ...]  # after the deploy: run, rollout, boot errors, runtime errors,
#                                               # Slack up, configuration summary, HTTP, plus each named task check
# The configuration summary check: every running task logged configuration_summary since the rollout,
# service.instance.id is distinct per task, config_hash is identical across tasks (drift is a FAIL), the
# security_setting_weakened count (informational), and no token-shaped value (xox*-, xapp-, -----BEGIN) in any boot line.
# Task checks (each belongs to a task; delete it once that task is Done):
#   edge        post: the app, not the WAF, answers an /api/v1 path (EDGE_PROBE_PATH, default an unmounted one: 404 JSON,
#               or 401 with WWW-Authenticate: Bearer on an authenticated route); /docs and /openapi.json answer 200;
#               on an authenticated route a bad token gets 401; with SREBOT_PROBE_TOKEN in the environment (a Backstage
#               token, never printed) a valid token gets neither 401 nor 403; jwt_validation_failed count (informational).
#               Body limits (TASK-215): a 9 KiB body to EDGE_PROBE_PATH is answered by the app, 600 KiB to /hook/x by
#               the app's 413, and 9 KiB to /version by the WAF's 403 (the 8 KB body rule outside /api/v1/).
#               Kept until the first authenticated /api/v1 route has run it with a token (TASK-163); the deploy workflow
#               runs it after every deploy
#   google      post: every running task logged the google_workspace configuration_slice with a tenant, the credential
#               source each uses (aws_federation, key or application_default, read from which tenant fields are set:
#               names only), and no google_token_refused since the rollout (counted by cause). google:federation also
#               requires aws_federation on every task, after the cutover. TASK-180 and TASK-180.1; TASK-183 deletes it
# Output: tmp/deploy-checks/<phase>-<UTC timestamp>.txt (gitignored, never commit it), or DEPLOY_CHECKS_OUT_DIR.
# In GitHub Actions (GITHUB_ACTIONS=true) the run logs are public: no log sample is printed, only names, counts and
# verdicts; the deployed version is compared with EXPECTED_SHA when set; the verdicts go to GITHUB_STEP_SUMMARY.
# DEPLOY_CHECKS_SINCE (epoch seconds, after a terraform apply) starts the window there; see the Rollout section.
# Exit status: 1 when any verdict is FAIL.
# Rollback: docs/runbooks/roll-back-a-deployment.md, with the image_tag printed by pre.

setopt no_unset
unsetopt xtrace verbose

TASK_CHECKS=(edge google google:federation)
PRE_CHECKS=()  # task checks with a pre part
phase=${1:-}
[[ $phase == pre || $phase == post ]] || { print -u2 "usage: $0 pre | post [${(j:|:)TASK_CHECKS} ...]"; exit 2 }
shift
checks=("$@")
for c in $checks; do (( ${TASK_CHECKS[(Ie)$c]} )) || { print -u2 "unknown check '$c'; known: $TASK_CHECKS"; exit 2 }; done
if [[ $phase == pre ]]; then
  for c in $checks; do (( ${PRE_CHECKS[(Ie)$c]} )) || { print -u2 "check '$c' has no pre part; pre parts: $PRE_CHECKS"; exit 2 }; done
fi

ROOT=$(git -C ${0:A:h} rev-parse --show-toplevel)
REGION=ca-central-1
CLUSTER=sre-bot-cluster
SERVICE=sre-bot-service
LOG_GROUP=/ecs/sre-bot-app
BASE_URL=https://sre-bot.cdssandbox.xyz
OUT_DIR=${DEPLOY_CHECKS_OUT_DIR:-$ROOT/tmp/deploy-checks}
IN_CI=0; [[ ${GITHUB_ACTIONS:-} == true ]] && IN_CI=1
OUT=$OUT_DIR/$phase${checks:+-${(j:-:)checks}}-$(date -u +%Y%m%dT%H%M%SZ).txt
mkdir -p $OUT_DIR
exec > >(tee $OUT) 2>&1

section() { print "\n== $1 =="; }
results=()
result() { print "RESULT $1: $2"; results+=("$1"$'\t'"$2"); }
mask() { sed -E "s/(xox[abpersu]-|xapp-)[A-Za-z0-9-]+/\1***/g; s/input_value=('[^']*'|\"[^\"]*\"|[^,} ]*)/input_value=***/g" | cut -c1-200; }
# Log samples: masked locally; never printed in GitHub Actions, whose run logs are public.
samples() { if (( IN_CI )); then cat > /dev/null; print "(log samples are not printed in CI: run the checks locally to read them)"; else mask; fi; }

# Logs Insights: li <epoch start> <query> [epoch end, default now]; prints the rows as compact JSON objects.
li() {
  local start=$1 query=$2 end=${3:-$(date -u +%s)} qid qstate
  qid=$(aws logs start-query --region $REGION --log-group-name $LOG_GROUP \
    --start-time $start --end-time $end --query-string "$query" --output text --query queryId)
  for _ in {1..30}; do
    qstate=$(aws logs get-query-results --region $REGION --query-id $qid --query status --output text)
    [[ $qstate == Complete || $qstate == Failed || $qstate == Cancelled ]] && break
    sleep 2
  done
  [[ $qstate == Complete ]] || { print "query $qstate"; return 0; }
  aws logs get-query-results --region $REGION --query-id $qid --output json \
    | jq -c '.results[] | map({(.field): .value}) | add | del(."@ptr")'
}
li_count() { local v; v=$(li $1 "$2 | stats count() as n" ${3:-} | jq -r '.n // empty' | head -1); print -r -- ${v:-0}; }
# HTTP probe: probe <path> [bearer token]; prints "<status> <content type> <WWW-Authenticate>". The token goes to curl
# on stdin as a header line, so it never appears in the process list or the output.
probe() {
  local fmt='%{http_code} %{content_type} %header{www-authenticate}'
  if (( $# > 1 )); then
    print -r -- "Authorization: Bearer $2" | curl -s -o /dev/null -H @- -w $fmt $BASE_URL$1
  else
    curl -s -o /dev/null -w $fmt $BASE_URL$1
  fi
}

# Body probe: body_probe <path> <bytes>; POSTs that many bytes of "a" as JSON and prints "<status> <content type>".
# The body is generated, so it carries nothing a content rule matches.
body_probe() {
  head -c $2 /dev/zero | tr '\0' a \
    | curl -s -o /dev/null -X POST -H 'Content-Type: application/json' --data-binary @- -w '%{http_code} %{content_type}' $BASE_URL$1
}

primary_deployment() {
  aws ecs describe-services --region $REGION --cluster $CLUSTER --services $SERVICE --output json \
    | jq -c '.services[0].deployments[] | select(.status=="PRIMARY") | {taskDefinition, rolloutState, runningCount, desiredCount, createdAt}'
}

print "phase=$phase checks=${checks:-none} run_at=$(date -u +%FT%TZ)"

section "ECS service and image (rollback target in pre)"
dep=$(primary_deployment); print -r -- $dep
td=$(print -r -- $dep | jq -r .taskDefinition)
image=$(aws ecs describe-task-definition --region $REGION --task-definition $td --query 'taskDefinition.containerDefinitions[0].image' --output text)
print "task_definition=$td"
print "image=$image"
if [[ $image == *@sha256:* ]]; then
  digest=${image##*@}
  print "image_digest=$digest"
  print "image_tag=$(aws ecr describe-images --region $REGION --repository-name sre-bot --image-ids imageDigest=$digest --query 'imageDetails[0].imageTags' --output text)  (rollback: image_tag input of build_and_deploy)"
else
  print "image_tag=${image##*:}"
fi

section "Task definition names only"
aws ecs describe-task-definition --region $REGION --task-definition $td --output json \
  | jq -c '.taskDefinition.containerDefinitions[0] | {secrets: [.secrets[]?.name] | sort, environment: [.environment[]?.name] | sort}'

if [[ $phase == pre ]]; then
  section "Baseline, last 24h"
  since=$(( $(date -u +%s) - 86400 ))
  print "slack_app_initialized: $(li_count $since 'filter event = "slack_app_initialized"')"
  print "error or critical lines: $(li_count $since 'filter level in ["error","critical"]')"
  li $since 'filter level in ["error","critical"] | stats count() as n by event, level | sort n desc | limit 10'
  li $since 'filter event = "core_services_initialized" | fields @timestamp, @message | sort @timestamp desc | limit 3' | samples

fi

if [[ $phase == post ]]; then
  if [[ -n ${EXPECTED_SHA:-} ]]; then
    head_sha=$EXPECTED_SHA
  elif (( IN_CI )); then
    head_sha=""  # after a terraform apply: no deploy in this run, so no version to compare
  else
    section "Deploy run (judge build and deploy jobs; sbom may fail on the trivy-db rate limit)"
    run=$(gh run list --repo cds-snc/sre-bot --workflow build_and_deploy.yml --branch main --limit 1 --json databaseId,headSha,status,conclusion,createdAt)
    print -r -- $run
    gh run view --repo cds-snc/sre-bot $(print -r -- $run | jq -r '.[0].databaseId') --json jobs --jq '.jobs[] | "\(.name): \(.conclusion)"'
    head_sha=$(print -r -- $run | jq -r '.[0].headSha')
  fi

  section "Rollout"
  rollout=$(print -r -- $dep | jq -r .rolloutState)
  [[ $rollout == COMPLETED ]] && result rollout PASS || result rollout "FAIL ($rollout)"
  since=$(print -r -- $dep | jq -r '.createdAt | if type=="number" then floor else (sub("\\.[0-9]+";"") | sub("[+-][0-9:]+$";"Z") | fromdateiso8601) end')
  # DEPLOY_CHECKS_SINCE (epoch seconds, set after a terraform apply): the window starts there instead, and the boot
  # and configuration summary checks run only if a rollout started inside it.
  booting=1
  if [[ -n ${DEPLOY_CHECKS_SINCE:-} ]]; then
    if (( DEPLOY_CHECKS_SINCE > since )); then since=$DEPLOY_CHECKS_SINCE; booting=0
    else print "a rollout started inside the window (a deploy during the apply): it is judged as a rollout"; fi
  fi
  print "window_start=$(date -u -d @$since +%FT%TZ)"

  if (( booting )); then
    # Boot ends 5 minutes after the last core_services_initialized (10 minutes after the rollout started if none).
    booted=$(li $since 'filter event = "core_services_initialized" | stats max(toMillis(@timestamp)) as t' | jq -r '.t // empty' | head -1)
    if [[ -n $booted ]]; then boot_end=$(( ${booted%%.*} / 1000 + 300 )); else boot_end=$(( since + 600 )); fi
    now=$(date -u +%s); (( boot_end > now )) && boot_end=$now

    section "Boot errors, rollout to $(date -u -d @$boot_end +%FT%TZ) (event names, masked samples)"
    n=$(li_count $since 'filter level in ["error","critical"] or @message like /ValidationError|ConfigurationError|Traceback|configuration files not loaded/' $boot_end)
    li $since 'filter level in ["error","critical"] or @message like /ValidationError|ConfigurationError|Traceback|configuration files not loaded/ | fields @timestamp, event, level, @message | limit 10' $boot_end | samples
    [[ $n == 0 ]] && result boot_errors PASS || result boot_errors "FAIL ($n lines)"
  else
    boot_end=$since
    print "\nno rollout since the window start: boot and configuration summary checks skipped"
  fi

  section "Runtime errors after boot (a Socket Mode reconnect followed by a new session on the same task is WARN)"
  other=$(li_count $boot_end 'filter (level in ["error","critical"] or @message like /Traceback/) and @message not like /on_error invoked/')
  li $boot_end 'filter (level in ["error","critical"] or @message like /Traceback/) and @message not like /on_error invoked/ | fields @timestamp, @logStream, event, level, @message | limit 10' | samples
  # Per task (one log stream each): the last Socket Mode on_error and the last session established.
  errors=$(li $boot_end 'filter @message like /on_error invoked/ | stats max(toMillis(@timestamp)) as t, count() as n by @logStream')
  sessions=$(li $boot_end 'filter @message like /session has been established/ | stats max(toMillis(@timestamp)) as t by @logStream')
  reconnected=0 lost=0
  for row in ${(f)errors}; do
    stream=$(print -r -- $row | jq -r '."@logStream"')
    error_at=$(print -r -- $row | jq -r '.t | tonumber | floor')
    session_at=$(print -r -- $sessions | jq -r --arg s $stream 'select(."@logStream" == $s) | .t | tonumber | floor' | head -1)
    if [[ -n $session_at ]] && (( session_at > error_at )); then
      (( reconnected++ )); print "reconnected: $stream ($(print -r -- $row | jq -r .n) on_error, last at $(date -u -d @$(( error_at / 1000 )) +%FT%TZ))"
    else
      (( lost++ )); print "no session after the last on_error: $stream"
    fi
  done
  print "other runtime error lines: $other; Socket Mode reconnects: $reconnected; tasks without a session after on_error: $lost"
  if (( other > 0 || lost > 0 )); then result runtime_errors "FAIL (other=$other lost=$lost)"
  elif (( reconnected > 0 )); then result runtime_errors "WARN (Socket Mode reconnected on $reconnected task(s))"
  else result runtime_errors PASS; fi

  section "Non-JSON lines since the deploy (every line is JSON except import-time output: webhook pattern events and warnings)"
  # The webhook pattern events and Python warnings raised while modules import are printed before the app factory
  # configures logging, so they stay plain. TASK-168 removes the import-time discovery and this exclusion with it.
  nonjson='filter @message not like /^\s*\{/ and @message not like /registered_notification_pattern|registered_pattern|no_handlers_found_in_module|notification_handlers_initialization_complete/ and @message not like /[A-Za-z]*Warning: /'
  nonjson_count=$(li_count $since $nonjson)
  print "count=$nonjson_count"
  li $since "$nonjson | fields @message | limit 15" | samples
  [[ $nonjson_count == 0 ]] && result non_json_lines PASS || result non_json_lines "WARN ($nonjson_count plain lines; read the samples above, or run the checks locally for them)"

  tasks=$(print -r -- $dep | jq -r .runningCount)

  section "Slack up"
  print "slack_app_initialized: $(li_count $since 'filter event = "slack_app_initialized"')"
  print "socket session established: $(li_count $since 'filter @message like /session has been established/')"
  bad=$(li_count $since 'filter event in ["slack_disabled_skipping_init","slack_app_initialization_failed","slack_provider_app_unavailable","incident_comms_registration_skipped"] or @message like /missing_bot_token|missing_app_token|invalid_auth|not_authed/')
  [[ $bad == 0 ]] && result slack_up PASS || result slack_up "FAIL ($bad lines; rerun the samples above)"

  if (( booting )); then
    section "Configuration summary (configuration_summary per task, identity, hash agreement; names, counts and verdicts only)"
    rows=$(li $since 'filter event = "configuration_summary" | stats count() as n, latest(config_hash) as h, latest(`service.instance.id`) as i by @logStream')
    streams=$(print -r -- $rows | jq -s 'length')
    print "tasks running=$tasks; log streams with configuration_summary since the rollout=$streams"
    (( streams >= tasks && streams > 0 )) && result summary_present PASS || result summary_present "FAIL ($streams of $tasks tasks)"
    ids=$(print -r -- $rows | jq -s '[.[].i] | unique | length')
    [[ $ids == $streams ]] && result summary_instance_ids PASS || result summary_instance_ids "FAIL ($ids distinct ids for $streams tasks)"
    hashes=$(print -r -- $rows | jq -s '[.[].h] | unique | length')
    [[ $hashes == 1 ]] && result summary_config_hash PASS || result summary_config_hash "FAIL ($hashes distinct config_hash values: configuration drift between tasks)"
    print "security_setting_weakened lines since the rollout (informational): $(li_count $since 'filter event = "security_setting_weakened"')"
    leaked=$(li_count $since 'filter @message like /(xox[abpersu]-|xapp-)[A-Za-z0-9-]+|-----BEGIN/' $boot_end)
    [[ $leaked == 0 ]] && result summary_no_token_in_boot PASS || result summary_no_token_in_boot "FAIL ($leaked boot lines carry a token-shaped value; rerun the query by hand)"
  fi

  section "HTTP"
  version=$(curl -s $BASE_URL/version)
  print "version=$version head_sha=$head_sha"
  if [[ -z $head_sha ]]; then print "version not compared: no deploy in this run"
  elif [[ $version == *${head_sha[1,7]}* ]]; then result version PASS
  elif [[ -n ${EXPECTED_SHA:-} ]]; then result version "FAIL (expected ${EXPECTED_SHA[1,7]})"
  else result version "CHECK (compare with the run's head sha)"; fi
  print "health=$(curl -s -o /dev/null -w '%{http_code}' $BASE_URL/health) root=$(curl -s -o /dev/null -w '%{http_code}' $BASE_URL/)"

  if (( ${checks[(Ie)google]} || ${checks[(Ie)google:federation]} )); then  # TASK-180, TASK-180.1
    section "Google (TASK-180: credential source per task from the field names set; refusal causes only)"
    rows=$(li $since 'filter event = "configuration_slice" and slice = "google_workspace" | stats latest(@message) as m by @logStream')
    streams=0 configured=0 federated=0
    for row in ${(f)rows}; do
      (( streams++ ))
      # A set field is listed under "set", or under "partial" with its tail when it is non-public and long; tails are not printed.
      fields=$(print -r -- $row | jq -r '.m | fromjson | ((.set // []) + ((.partial // {}) | keys)) | join(" ")')
      if [[ " $fields " != *" tenant.customer_id "* ]]; then source=unconfigured
      elif [[ " $fields " == *" tenant.federation_audience "* ]]; then source=aws_federation; (( federated++ ))
      elif [[ " $fields " == *" tenant.service_account_key "* ]]; then source=key
      else source=application_default; fi
      [[ $source != unconfigured ]] && (( configured++ ))
      email=$([[ " $fields " == *" tenant.service_account_email "* ]] && print set || print unset)
      print "$(print -r -- $row | jq -r '."@logStream"'): source=$source service_account_email=$email"
    done
    (( streams >= tasks && configured == streams && streams > 0 )) && result google_configured PASS \
      || result google_configured "FAIL ($configured configured of $streams log streams, $tasks tasks running)"
    refused=$(li_count $since 'filter event = "google_token_refused"')
    li $since 'filter event = "google_token_refused" | stats count() as n by cause'
    [[ $refused == 0 ]] && result google_no_refusal PASS || result google_no_refusal "FAIL ($refused refusals; causes above, see the runbook troubleshooting table)"
    if (( ${checks[(Ie)google:federation]} )); then
      (( federated == streams && streams > 0 )) && result google_federation PASS \
        || result google_federation "FAIL ($federated of $streams tasks on aws_federation)"
    fi
  fi

  if (( ${checks[(Ie)edge]} )); then  # TASK-163
    edge_path=${EDGE_PROBE_PATH:-/api/v1/edge-probe}
    section "Edge (TASK-163: the WAF allow-list follows the route table; statuses and header names only)"
    read -r code ctype auth <<< "$(probe $edge_path)"
    print "GET $edge_path (no token): $code $ctype ${auth:-no WWW-Authenticate}"
    if [[ $code == 404 && $ctype == application/json* ]]; then result edge_api_reaches_app "PASS (no route at $edge_path; the app answered)"; authenticated=0
    elif [[ $code == 401 && $auth == Bearer* ]]; then result edge_api_reaches_app PASS; authenticated=1
    else result edge_api_reaches_app "FAIL ($code $ctype: a WAF 403 is text/html)"; authenticated=0
    fi
    for p in /docs /openapi.json; do
      c=$(curl -s -o /dev/null -w '%{http_code}' $BASE_URL$p)
      [[ $c == 200 ]] && result edge_docs${p//[^a-z]/_} PASS || result edge_docs${p//[^a-z]/_} "FAIL ($c)"
    done
    if (( authenticated )); then
      read -r code ctype auth <<< "$(probe $edge_path not-a-valid-token)"
      [[ $code == 401 && $auth == Bearer* ]] && result edge_bad_token PASS || result edge_bad_token "FAIL ($code, ${auth:-no WWW-Authenticate})"
      if [[ -n ${SREBOT_PROBE_TOKEN:-} ]]; then
        read -r code ctype auth <<< "$(probe $edge_path $SREBOT_PROBE_TOKEN)"
        [[ $code != 401 && $code != 403 ]] && result edge_valid_token "PASS ($code)" || result edge_valid_token "FAIL ($code; check jwt_validation_failed and the jwks_uri egress)"
      else
        result edge_valid_token "SKIPPED (SREBOT_PROBE_TOKEN not set)"
      fi
    else
      result edge_bad_token "SKIPPED (set EDGE_PROBE_PATH to an authenticated /api/v1 route once one is live)"
    fi
    print "jwt_validation_failed lines since the rollout (informational): $(li_count $since 'filter event = "jwt_validation_failed"')"

    section "Edge body limits (TASK-215: the app's cap on /api/v1/ and /hook/, the WAF's 8 KB rule elsewhere)"
    read -r code ctype <<< "$(body_probe $edge_path 9216)"
    print "POST $edge_path, 9 KiB: $code $ctype"
    if [[ $ctype == application/json* || $ctype == application/problem+json* ]]; then result edge_body_api_reaches_app "PASS ($code)"
    else result edge_body_api_reaches_app "FAIL ($code $ctype: a WAF 403 is text/html)"; fi
    read -r code ctype <<< "$(body_probe /hook/x 614400)"
    print "POST /hook/x, 600 KiB: $code $ctype"
    [[ $code == 413 ]] && result edge_body_hook_app_cap PASS || result edge_body_hook_app_cap "FAIL ($code $ctype: expected the app's 413)"
    read -r code ctype <<< "$(body_probe /version 9216)"
    print "POST /version, 9 KiB: $code $ctype"
    [[ $code == 403 && $ctype == text/html* ]] && result edge_body_waf_outside_api PASS \
      || result edge_body_waf_outside_api "FAIL ($code $ctype: expected the WAF's 403; 405 means the body rule no longer blocks outside /api/v1/)"
  fi
fi

print "\nwritten: $OUT"
failed=0
for row in $results; do [[ ${row#*$'\t'} == FAIL* ]] && (( failed++ )); done
if [[ -n ${GITHUB_STEP_SUMMARY:-} ]]; then
  {
    print "### Post-deploy checks ($phase${checks:+ ${checks}})\n"
    print "| Check | Verdict |\n| --- | --- |"
    for row in $results; do print -r -- "| ${row%%$'\t'*} | ${row#*$'\t'} |"; done
    print "\n$failed failed. Names, counts and verdicts only; run \`zsh bin/deploy-checks.zsh $phase\` locally for log samples."
  } >> $GITHUB_STEP_SUMMARY
fi
exit $(( failed > 0 ))

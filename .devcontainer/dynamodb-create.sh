#!/bin/bash
#
# DynamoDB Local Table Creation Script
# This script creates all tables defined in terraform/dynamodb.tf for local development
# Table names, keys and indexes MUST match the Terraform definitions; a test compares them
# (app/tests/integration/bin/test_bin_dynamodb_create_matches_terraform.py). Capacity, expiry,
# recovery and deletion protection are not set locally. Safe to run again: an existing table keeps
# its items and gets any index it lacks.
#

ENDPOINT="http://dynamodb-local:8000"

echo "Creating DynamoDB tables for local development..."

# Helper function to check if table exists
table_exists() {
  local output
  if output=$(aws dynamodb describe-table --table-name "$1" --endpoint-url "$ENDPOINT" --no-cli-pager 2>&1); then
    return 0
  fi

  if echo "$output" | grep -q -E 'ResourceNotFoundException|Cannot do operations on a non-existent table'; then
    return 1
  fi

  echo "Warning: aws describe-table failed for '$1': $output" >&2
  return 1
}

# Helper function to check if a table has a global secondary index
gsi_exists() {
  aws dynamodb describe-table --table-name "$1" --endpoint-url "$ENDPOINT" --no-cli-pager --output json 2>/dev/null \
    | jq -e --arg index "$2" '.Table.GlobalSecondaryIndexes // [] | any(.IndexName == $index)' >/dev/null
}

# Helper function to wait until a table and one of its indexes are ACTIVE
wait_for_active() {
  local attempt status
  for attempt in $(seq 1 30); do
    status=$(aws dynamodb describe-table --table-name "$1" --endpoint-url "$ENDPOINT" --no-cli-pager --output json 2>/dev/null \
      | jq -r --arg index "$2" '[.Table.TableStatus, (.Table.GlobalSecondaryIndexes // [] | map(select(.IndexName == $index)) | .[0].IndexStatus // "MISSING")] | join(" ")')
    if [ "$status" = "ACTIVE ACTIVE" ]; then
      return 0
    fi
    sleep 1
  done
  echo "Error: table '$1' index '$2' not ACTIVE after 30s (status: $status)" >&2
  return 1
}

# Helper function to add a missing index to an existing table (one index per update-table call)
add_gsi_if_missing() {
  local table="$1" index="$2" attribute_definitions="$3" index_json="$4"
  if gsi_exists "$table" "$index"; then
    echo "✓ $table index $index already exists"
    return 0
  fi
  echo "Adding $index index to $table table..."
  # shellcheck disable=SC2086 # attribute_definitions holds several space-separated arguments
  aws dynamodb update-table \
    --table-name "$table" \
    --attribute-definitions $attribute_definitions \
    --global-secondary-index-updates "[{\"Create\":$index_json}]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null || return 1
  wait_for_active "$table" "$index" || return 1
  echo "✓ $table index $index added"
}

# webhooks table - Simple hash key with the sparse by_instance_ref GSI
WEBHOOKS_BY_INSTANCE_REF_GSI="{\"IndexName\":\"by_instance_ref\",\"KeySchema\":[{\"AttributeName\":\"instance_ref\",\"KeyType\":\"HASH\"}],\"Projection\":{\"ProjectionType\":\"ALL\"},\"ProvisionedThroughput\":{\"ReadCapacityUnits\":1,\"WriteCapacityUnits\":1}}"
if table_exists "webhooks"; then
  echo "✓ webhooks table already exists"
  add_gsi_if_missing webhooks by_instance_ref \
    "AttributeName=instance_ref,AttributeType=S" "$WEBHOOKS_BY_INSTANCE_REF_GSI"
else
  echo "Creating webhooks table..."
  aws dynamodb create-table \
    --table-name webhooks \
    --attribute-definitions \
      AttributeName=id,AttributeType=S \
      AttributeName=instance_ref,AttributeType=S \
    --key-schema AttributeName=id,KeyType=HASH \
    --provisioned-throughput ReadCapacityUnits=1,WriteCapacityUnits=1 \
    --global-secondary-indexes "[$WEBHOOKS_BY_INSTANCE_REF_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ webhooks table created"
fi

# sre_bot_webhook_inbox table - One item per accepted webhook delivery, with the sparse by_due GSI and by_instance
WEBHOOK_INBOX_BY_DUE_GSI="{\"IndexName\":\"by_due\",\"KeySchema\":[{\"AttributeName\":\"due\",\"KeyType\":\"HASH\"},{\"AttributeName\":\"due_at\",\"KeyType\":\"RANGE\"}],\"Projection\":{\"ProjectionType\":\"ALL\"}}"
WEBHOOK_INBOX_BY_INSTANCE_GSI="{\"IndexName\":\"by_instance\",\"KeySchema\":[{\"AttributeName\":\"instance_ref\",\"KeyType\":\"HASH\"},{\"AttributeName\":\"received_at\",\"KeyType\":\"RANGE\"}],\"Projection\":{\"ProjectionType\":\"ALL\"}}"
if table_exists "sre_bot_webhook_inbox"; then
  echo "✓ sre_bot_webhook_inbox table already exists"
  add_gsi_if_missing sre_bot_webhook_inbox by_due \
    "AttributeName=due,AttributeType=S AttributeName=due_at,AttributeType=N" "$WEBHOOK_INBOX_BY_DUE_GSI"
  add_gsi_if_missing sre_bot_webhook_inbox by_instance \
    "AttributeName=instance_ref,AttributeType=S AttributeName=received_at,AttributeType=N" "$WEBHOOK_INBOX_BY_INSTANCE_GSI"
else
  echo "Creating sre_bot_webhook_inbox table with GSIs..."
  aws dynamodb create-table \
    --table-name sre_bot_webhook_inbox \
    --attribute-definitions \
      AttributeName=item_key,AttributeType=S \
      AttributeName=due,AttributeType=S \
      AttributeName=due_at,AttributeType=N \
      AttributeName=instance_ref,AttributeType=S \
      AttributeName=received_at,AttributeType=N \
    --key-schema AttributeName=item_key,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --global-secondary-indexes "[$WEBHOOK_INBOX_BY_DUE_GSI,$WEBHOOK_INBOX_BY_INSTANCE_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_webhook_inbox table created"
fi

# sre_bot_managed_content table - Versions of the managed kinds kept by version count (item_key, version_key)
if table_exists "sre_bot_managed_content"; then
  echo "✓ sre_bot_managed_content table already exists"
else
  echo "Creating sre_bot_managed_content table..."
  aws dynamodb create-table \
    --table-name sre_bot_managed_content \
    --attribute-definitions \
      AttributeName=item_key,AttributeType=S \
      AttributeName=version_key,AttributeType=S \
    --key-schema \
      AttributeName=item_key,KeyType=HASH \
      AttributeName=version_key,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_managed_content table created"
fi

# sre_bot_managed_content_expiring table - Versions of the managed kinds with a time-based expiry (item_key, version_key)
if table_exists "sre_bot_managed_content_expiring"; then
  echo "✓ sre_bot_managed_content_expiring table already exists"
else
  echo "Creating sre_bot_managed_content_expiring table..."
  aws dynamodb create-table \
    --table-name sre_bot_managed_content_expiring \
    --attribute-definitions \
      AttributeName=item_key,AttributeType=S \
      AttributeName=version_key,AttributeType=S \
    --key-schema \
      AttributeName=item_key,KeyType=HASH \
      AttributeName=version_key,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_managed_content_expiring table created"
fi

# sre_bot_people table - Persons, identities, accounts, links and homes of the people capability (pk, sk),
# with the sparse keys-only by_email_key GSI the sso_email match reads
PEOPLE_BY_EMAIL_KEY_GSI="{\"IndexName\":\"by_email_key\",\"KeySchema\":[{\"AttributeName\":\"email_key\",\"KeyType\":\"HASH\"}],\"Projection\":{\"ProjectionType\":\"KEYS_ONLY\"}}"
if table_exists "sre_bot_people"; then
  echo "✓ sre_bot_people table already exists"
  add_gsi_if_missing sre_bot_people by_email_key \
    "AttributeName=email_key,AttributeType=S" "$PEOPLE_BY_EMAIL_KEY_GSI"
else
  echo "Creating sre_bot_people table..."
  aws dynamodb create-table \
    --table-name sre_bot_people \
    --attribute-definitions \
      AttributeName=pk,AttributeType=S \
      AttributeName=sk,AttributeType=S \
      AttributeName=email_key,AttributeType=S \
    --key-schema \
      AttributeName=pk,KeyType=HASH \
      AttributeName=sk,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST \
    --global-secondary-indexes "[$PEOPLE_BY_EMAIL_KEY_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_people table created"
fi

# sre_bot_outbox table - One entry per committed queue message, with the sparse by_pending GSI the relay reads
OUTBOX_BY_PENDING_GSI="{\"IndexName\":\"by_pending\",\"KeySchema\":[{\"AttributeName\":\"pending\",\"KeyType\":\"HASH\"},{\"AttributeName\":\"pending_since\",\"KeyType\":\"RANGE\"}],\"Projection\":{\"ProjectionType\":\"ALL\"}}"
if table_exists "sre_bot_outbox"; then
  echo "✓ sre_bot_outbox table already exists"
  add_gsi_if_missing sre_bot_outbox by_pending \
    "AttributeName=pending,AttributeType=S AttributeName=pending_since,AttributeType=N" "$OUTBOX_BY_PENDING_GSI"
else
  echo "Creating sre_bot_outbox table with GSI..."
  aws dynamodb create-table \
    --table-name sre_bot_outbox \
    --attribute-definitions \
      AttributeName=entry_id,AttributeType=S \
      AttributeName=pending,AttributeType=S \
      AttributeName=pending_since,AttributeType=N \
    --key-schema AttributeName=entry_id,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST \
    --global-secondary-indexes "[$OUTBOX_BY_PENDING_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_outbox table created"
fi

# sre_bot_access table - Generic PK/SK pattern
if table_exists "sre_bot_access"; then
  echo "✓ sre_bot_access table already exists"
else
  echo "Creating sre_bot_access table..."
  aws dynamodb create-table \
    --table-name sre_bot_access \
    --attribute-definitions \
      AttributeName=PK,AttributeType=S \
      AttributeName=SK,AttributeType=S \
    --key-schema \
      AttributeName=PK,KeyType=HASH \
      AttributeName=SK,KeyType=RANGE \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_access table created"
fi

# sre_bot_access_requests table - Access Requests lifecycle records (PK/SK pattern)
if table_exists "sre_bot_access_requests"; then
  echo "✓ sre_bot_access_requests table already exists"
else
  echo "Creating sre_bot_access_requests table..."
  aws dynamodb create-table \
    --table-name sre_bot_access_requests \
    --attribute-definitions \
      AttributeName=PK,AttributeType=S \
      AttributeName=SK,AttributeType=S \
    --key-schema \
      AttributeName=PK,KeyType=HASH \
      AttributeName=SK,KeyType=RANGE \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_access_requests table created"
fi

# sre_bot_incident_status_updates table - One item per incident status update (PK/SK pattern)
if table_exists "sre_bot_incident_status_updates"; then
  echo "✓ sre_bot_incident_status_updates table already exists"
else
  echo "Creating sre_bot_incident_status_updates table..."
  aws dynamodb create-table \
    --table-name sre_bot_incident_status_updates \
    --attribute-definitions \
      AttributeName=PK,AttributeType=S \
      AttributeName=SK,AttributeType=S \
    --key-schema \
      AttributeName=PK,KeyType=HASH \
      AttributeName=SK,KeyType=RANGE \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_incident_status_updates table created"
fi

# incidents table - Simple hash key with the by_channel GSI and the sparse open GSI
INCIDENTS_BY_CHANNEL_GSI="{\"IndexName\":\"by_channel\",\"KeySchema\":[{\"AttributeName\":\"channel_id\",\"KeyType\":\"HASH\"}],\"Projection\":{\"ProjectionType\":\"ALL\"},\"ProvisionedThroughput\":{\"ReadCapacityUnits\":1,\"WriteCapacityUnits\":2}}"
INCIDENTS_OPEN_GSI="{\"IndexName\":\"open\",\"KeySchema\":[{\"AttributeName\":\"open_bucket\",\"KeyType\":\"HASH\"},{\"AttributeName\":\"opened_at\",\"KeyType\":\"RANGE\"}],\"Projection\":{\"ProjectionType\":\"ALL\"},\"ProvisionedThroughput\":{\"ReadCapacityUnits\":1,\"WriteCapacityUnits\":2}}"
if table_exists "incidents"; then
  echo "✓ incidents table already exists"
  # Existing local tables predate the GSIs; codespaces are not rebuilt, so add what is missing.
  add_gsi_if_missing incidents by_channel \
    "AttributeName=channel_id,AttributeType=S" "$INCIDENTS_BY_CHANNEL_GSI"
  add_gsi_if_missing incidents open \
    "AttributeName=open_bucket,AttributeType=S AttributeName=opened_at,AttributeType=S" "$INCIDENTS_OPEN_GSI"
else
  echo "Creating incidents table with GSIs..."
  aws dynamodb create-table \
    --table-name incidents \
    --attribute-definitions \
      AttributeName=id,AttributeType=S \
      AttributeName=channel_id,AttributeType=S \
      AttributeName=open_bucket,AttributeType=S \
      AttributeName=opened_at,AttributeType=S \
    --key-schema AttributeName=id,KeyType=HASH \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --global-secondary-indexes "[$INCIDENTS_BY_CHANNEL_GSI,$INCIDENTS_OPEN_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ incidents table created"
fi

# sre_bot_incident_timeline table - One item per timeline entry, entry_key '<posted_at ISO-8601>#<entry_id>'
if table_exists "sre_bot_incident_timeline"; then
  echo "✓ sre_bot_incident_timeline table already exists"
else
  echo "Creating sre_bot_incident_timeline table..."
  aws dynamodb create-table \
    --table-name sre_bot_incident_timeline \
    --attribute-definitions \
      AttributeName=incident_id,AttributeType=S \
      AttributeName=entry_key,AttributeType=S \
    --key-schema \
      AttributeName=incident_id,KeyType=HASH \
      AttributeName=entry_key,KeyType=RANGE \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_incident_timeline table created"
fi

# sre_bot_incident_bindings table - One item per place responders work an incident, with the sparse by_conversation GSI
INCIDENT_BINDINGS_BY_CONVERSATION_GSI="{\"IndexName\":\"by_conversation\",\"KeySchema\":[{\"AttributeName\":\"conversation_id\",\"KeyType\":\"HASH\"}],\"Projection\":{\"ProjectionType\":\"ALL\"},\"ProvisionedThroughput\":{\"ReadCapacityUnits\":1,\"WriteCapacityUnits\":2}}"
if table_exists "sre_bot_incident_bindings"; then
  echo "✓ sre_bot_incident_bindings table already exists"
  add_gsi_if_missing sre_bot_incident_bindings by_conversation \
    "AttributeName=conversation_id,AttributeType=S" "$INCIDENT_BINDINGS_BY_CONVERSATION_GSI"
else
  echo "Creating sre_bot_incident_bindings table with its GSI..."
  aws dynamodb create-table \
    --table-name sre_bot_incident_bindings \
    --attribute-definitions \
      AttributeName=incident_id,AttributeType=S \
      AttributeName=binding_key,AttributeType=S \
      AttributeName=conversation_id,AttributeType=S \
    --key-schema \
      AttributeName=incident_id,KeyType=HASH \
      AttributeName=binding_key,KeyType=RANGE \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --global-secondary-indexes "[$INCIDENT_BINDINGS_BY_CONVERSATION_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_incident_bindings table created"
fi

# sre_bot_incident_members table - One item per member of an incident (PK incident id, SK person id)
if table_exists "sre_bot_incident_members"; then
  echo "✓ sre_bot_incident_members table already exists"
else
  echo "Creating sre_bot_incident_members table..."
  aws dynamodb create-table \
    --table-name sre_bot_incident_members \
    --attribute-definitions \
      AttributeName=PK,AttributeType=S \
      AttributeName=SK,AttributeType=S \
    --key-schema \
      AttributeName=PK,KeyType=HASH \
      AttributeName=SK,KeyType=RANGE \
    --billing-mode PAY_PER_REQUEST \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_incident_members table created"
fi

# sre_bot_idempotency table - Idempotency cache with TTL
if table_exists "sre_bot_idempotency"; then
  echo "✓ sre_bot_idempotency table already exists"
else
  echo "Creating sre_bot_idempotency table..."
  aws dynamodb create-table \
    --table-name sre_bot_idempotency \
    --attribute-definitions AttributeName=idempotency_key,AttributeType=S \
    --key-schema AttributeName=idempotency_key,KeyType=HASH \
    --provisioned-throughput ReadCapacityUnits=5,WriteCapacityUnits=5 \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_idempotency table created"
fi

# sre_bot_audit_trail table - Complex with GSIs
AUDIT_TRAIL_BY_USER_GSI="{\"IndexName\":\"user_email-timestamp-index\",\"KeySchema\":[{\"AttributeName\":\"user_email\",\"KeyType\":\"HASH\"},{\"AttributeName\":\"timestamp\",\"KeyType\":\"RANGE\"}],\"Projection\":{\"ProjectionType\":\"ALL\"},\"ProvisionedThroughput\":{\"ReadCapacityUnits\":1,\"WriteCapacityUnits\":1}}"
AUDIT_TRAIL_BY_CORRELATION_GSI="{\"IndexName\":\"correlation_id-index\",\"KeySchema\":[{\"AttributeName\":\"correlation_id\",\"KeyType\":\"HASH\"}],\"Projection\":{\"ProjectionType\":\"ALL\"},\"ProvisionedThroughput\":{\"ReadCapacityUnits\":1,\"WriteCapacityUnits\":1}}"
if table_exists "sre_bot_audit_trail"; then
  echo "✓ sre_bot_audit_trail table already exists"
  add_gsi_if_missing sre_bot_audit_trail user_email-timestamp-index \
    "AttributeName=user_email,AttributeType=S AttributeName=timestamp,AttributeType=S" "$AUDIT_TRAIL_BY_USER_GSI"
  add_gsi_if_missing sre_bot_audit_trail correlation_id-index \
    "AttributeName=correlation_id,AttributeType=S" "$AUDIT_TRAIL_BY_CORRELATION_GSI"
else
  echo "Creating sre_bot_audit_trail table with GSIs..."
  aws dynamodb create-table \
    --table-name sre_bot_audit_trail \
    --attribute-definitions \
      AttributeName=resource_id,AttributeType=S \
      AttributeName=timestamp_correlation_id,AttributeType=S \
      AttributeName=user_email,AttributeType=S \
      AttributeName=timestamp,AttributeType=S \
      AttributeName=correlation_id,AttributeType=S \
    --key-schema \
      AttributeName=resource_id,KeyType=HASH \
      AttributeName=timestamp_correlation_id,KeyType=RANGE \
    --provisioned-throughput ReadCapacityUnits=2,WriteCapacityUnits=2 \
    --global-secondary-indexes "[$AUDIT_TRAIL_BY_USER_GSI,$AUDIT_TRAIL_BY_CORRELATION_GSI]" \
    --endpoint-url "$ENDPOINT" \
    --no-cli-pager >/dev/null
  echo "✓ sre_bot_audit_trail table created"
fi

echo ""
echo "✓ All DynamoDB tables ready for local development"
echo ""
echo "Available tables:"
aws dynamodb list-tables --endpoint-url "$ENDPOINT" --output table --no-cli-pager
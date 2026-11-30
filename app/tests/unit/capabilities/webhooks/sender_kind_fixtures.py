"""The deliveries each shipped sender kind is tested with, and loaders for the shipped content.

``CASES`` are SNS deliveries as the aws_sns protocol decodes them, with the identifying facts
the legacy post shows for the same message: layout the bot builds is compared by those facts,
not block by block. ``UPPTIME`` are legacy_slack_json bodies and the header each one gets.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from capabilities.webhooks.domain.kinds import SenderKind
from capabilities.webhooks.entrypoints.http_aws_sns import _document
from capabilities.webhooks.schemas import SNS_MESSAGE, sender_kinds_content_kind
from contracts.content import ContentCatalogue
from infrastructure.content.loader import ContentLoader
from tests.unit.capabilities.webhooks.sns_signing import signed_message

CONTENT = Path(__file__).resolve().parents[4] / "content"
ROOTS = (CONTENT, CONTENT / "examples")
ACCOUNT_ID = "123456789012"
TOPIC = f"arn:aws:sns:ca-central-1:{ACCOUNT_ID}:alerts"
# The SNS kinds in the legacy handlers' priority order.
SNS_ORDER = (
    "api-key-detected",
    "dynamodb-access",
    "step-functions",
    "cloudwatch-alarm",
    "abuse-notification",
    "blazer-check",
    "budget-notification",
    "auto-mitigation",
    "iam-user",
    "budget-auto-adjustment",
)
ALL_KINDS = (*SNS_ORDER, "upptime")


@dataclass(frozen=True)
class Case:
    kind: str
    document: dict[str, Any]
    facts: tuple[str, ...]


def sns(message: object, subject: str | None = None) -> dict[str, Any]:
    """The document the aws_sns protocol decodes for ``message`` (text as is, anything else as JSON)."""
    text = message if isinstance(message, str) else json.dumps(message)
    overrides: dict[str, Any] = {"topic": TOPIC}
    body = signed_message(message=text, **overrides)
    body.pop("Subject", None)
    if subject is not None:
        body["Subject"] = subject
    document = _document(SNS_MESSAGE.validate_python(body), 64)
    assert isinstance(document, dict)
    return document


AFT_INPUT = {
    "account_request": {
        "control_tower_parameters": {"AccountName": "sandbox-7"},
        "change_management_parameters": {"change_reason": "new product", "change_requested_by": "platform team"},
    }
}
DYNAMODB_TEXT = (
    "Unexpected DynamoDB access\nEvent: Scan\nPrincipal: arn:aws:iam::123456789012:user/mallory\nSource IP: 198.51.100.4"
)

# A made-up key, put together here so no whole key-shaped string is in the source (push protection).
LEAK_SERVICE_ID = "11111111-2222-3333-4444-555555555555"
LEAK_KEY_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
LEAK_TEXT = (
    f"API Key with value token='gcntfy-pipeline-key-{LEAK_SERVICE_ID}-{LEAK_KEY_ID}', "
    "type='cds-tokens' and source='github' has been detected in url='https://github.com/example-org/example-repo/blob/main/.env'!"
)

CASES = (
    Case("api-key-detected", sns(LEAK_TEXT), ("A GC Notify API key was reported leaked",)),
    Case(
        "cloudwatch-alarm",
        sns(
            {
                "AlarmName": "checkout-5xx-rate",
                "AlarmArn": f"arn:aws:cloudwatch:ca-central-1:{ACCOUNT_ID}:alarm:checkout-5xx-rate",
                "AWSAccountId": ACCOUNT_ID,
                "NewStateValue": "ALARM",
                "OldStateValue": "OK",
                "NewStateReason": "Threshold crossed: 7 datapoints were above 5",
                "AlarmDescription": "Checkout is returning server errors",
            }
        ),
        ("checkout-5xx-rate", "ALARM", "ca-central-1", "Threshold crossed", "Checkout is returning server errors"),
    ),
    Case(
        "budget-notification",
        sns("AWS Budget Notification: actual spend has passed 85% of the monthly budget", "AWS Budget Notification"),
        ("85%", ACCOUNT_ID),
    ),
    Case(
        "step-functions",
        sns(
            {
                "ExecutionArn": f"arn:aws:states:ca-central-1:{ACCOUNT_ID}:execution:aft-account-provisioning:run-42",
                "StateMachineArn": f"arn:aws:states:ca-central-1:{ACCOUNT_ID}:stateMachine:aft-account-provisioning",
                "Status": "FAILED",
                "Name": "run-42",
                "StartDate": 1764504000000,
                "Error": "States.TaskFailed",
                "Cause": "the account request was rejected",
                "Input": json.dumps(AFT_INPUT),
            }
        ),
        (
            "aft-account-provisioning",
            "FAILED",
            "run-42",
            "the account request was rejected",
            "sandbox-7",
            "new product",
            "platform team",
            "2025-11-30 12:00:00",
        ),
    ),
    Case("dynamodb-access", sns(DYNAMODB_TEXT), ("Unexpected DynamoDB access", "Scan", "user/mallory", "198.51.100.4")),
    Case("dynamodb-access", sns(json.dumps(DYNAMODB_TEXT)), ("Event: Scan\nPrincipal", "198.51.100.4")),
    Case(
        "abuse-notification",
        sns(
            {
                "detail": {
                    "service": "ABUSE",
                    "eventTypeCode": "AWS_ABUSE_PII_REPORT",
                    "eventDescription": [{"latestDescription": "Your account may be hosting exposed personal data"}],
                }
            }
        ),
        ("AWS ABUSE PII REPORT", "exposed personal data", ACCOUNT_ID),
    ),
    Case(
        "blazer-check",
        sns("Check Failing: slow checkout query\nhttps://blazer.example.test/queries/7", "Blazer check"),
        ("slow checkout query", "Failing", "https://blazer.example.test/queries/7"),
    ),
    Case(
        "blazer-check",
        sns(
            {
                "source": "blazer",
                "query_name": "slow checkout query",
                "state": "failing",
                "query_url": "https://blazer.example.test/queries/7",
                "description": "Checkout latency",
                "message": "12 rows",
            }
        ),
        ("slow checkout query", "failing", "https://blazer.example.test/queries/7", "Checkout latency", "12 rows"),
    ),
    Case(
        "auto-mitigation",
        sns(
            "AUTO-MITIGATED: security group: sg-0abc123 that was added by "
            f"arn:aws:sts::{ACCOUNT_ID}:assumed-role/Admin/alice: "
            '[{"IpProtocol": "tcp", "FromPort": 22, "ToPort": 22, "IpRanges": []}]'
        ),
        ("22", "alice", "sg-0abc123", ACCOUNT_ID),
    ),
    Case(
        "iam-user",
        sns(f"IAM User: svc-ci\nActor: arn:aws:sts::{ACCOUNT_ID}:assumed-role/Admin/alice"),
        ("svc-ci", "alice", ACCOUNT_ID),
    ),
)
UPPTIME = (
    ("🟥 **shop** is down", "Service Down Alert"),
    (":large_green_square: shop is back up", "Service Recovered"),
    ("🟨 shop has Degraded performance", "Service Degraded"),
    ("🟩 SHOP IS BACK UP", "Service Recovered"),
    ("🟨 Shop Is Back Up", "Service Recovered"),
    ("🟨 SHOP IS BACK UP", "Service Recovered"),
    ("🟨 Shop Performance Has Improved", "Service Recovered"),
    ("🟨 SHOP PERFORMANCE HAS IMPROVED", "Service Recovered"),
    ("🟨 Shop Has Degraded Performance", "Service Degraded"),
    ("🟨 SHOP EXPERIENCING DEGRADED PERFORMANCE", "Service Degraded"),
)
SUPPRESSED = sns({"previousBudgetLimit": "100", "currentBudgetLimit": "120"})


def load(root: Path) -> ContentCatalogue:
    """Load the sender kinds under ``root`` with the loader the app boots with."""
    loader = ContentLoader(root, max_file_bytes=16384, max_items_per_kind=200)
    loader.register(sender_kinds_content_kind())
    return loader.load()


def kinds(*names: str) -> tuple[SenderKind, ...]:
    """The shipped kinds by name, in the order given."""
    items = load(CONTENT).items(sender_kinds_content_kind())
    return tuple(items[name] for name in names)

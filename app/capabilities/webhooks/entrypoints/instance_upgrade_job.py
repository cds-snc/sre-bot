"""The webhook instance upgrade: brings every legacy record to the instance shape.

The runner of the legacy data upgrade rules (decisions/incident-management.md Migration): one
capped whole-table read, the pure plan per record (``domain/instance_upgrade.py``), one guarded
update per record and one structured report per run. Any blocker (the cap, a failed read, a record
the plan cannot map, an unverified Slack tenant) fails the run before its first write, and a dry
run reports the same. A record is named by its creation time only: its key is the URL credential.

The plugin registers it under the scheduler's lease when ``[webhooks] upgrade_mode`` is not off.
Imports no composition root, so the plugin module reaches no platform SDK.
TODO(TASK-37.6.2): delete with the legacy create, once a run reports nothing pending.
"""

import uuid
from dataclasses import asdict, dataclass
from typing import Literal

import structlog

from capabilities.webhooks.domain.instance_upgrade import InstanceUpgrade, UnreadableInstance, plan_instance_upgrade
from capabilities.webhooks.settings import get_webhooks_settings
from capabilities.webhooks.store import instances_table
from contracts.operations import OperationStatus
from contracts.records import READ_LIMIT_EXCEEDED, RecordStore, RecordTable
from contracts.services import ServiceScopeOpener
from contracts.workplace import TenantVerifier, WorkplaceSystem

logger = structlog.get_logger()

# Stands in for the tenant in plans a failed check keeps from being written.
_UNVERIFIED = "unverified"

type Failure = Literal["read_failed", "read_limit_exceeded", "unreadable_records", "tenant_check_failed", "write_failed"]


@dataclass(frozen=True)
class InstanceUpgradeReport:
    """What one run read, wrote and could not do.

    ``pending`` counts the planned records not written: every one in a dry run, and in apply those
    whose guard was lost or that a failure left behind. ``unreadable`` holds (created_at, attribute)
    and never a stored value. ``tenant_check`` is the verifier's status.
    """

    mode: Literal["dry_run", "apply"]
    failures: tuple[Failure, ...]
    cap: int
    scanned: int = 0
    already_upgraded: int = 0
    to_upgrade: int = 0
    upgraded: int = 0
    guard_lost: int = 0
    pending: int = 0
    unreadable: tuple[tuple[str, str], ...] = ()
    tenant_check: str | None = None
    tenant_error: str | None = None

    @property
    def outcome(self) -> Literal["succeeded", "failed"]:
        """``failed`` when any blocker or write failure occurred."""
        return "failed" if self.failures else "succeeded"


class InstanceUpgradeRunner:
    """Upgrades the webhooks table's records below the marker.

    ``run`` never raises for a store or tenant-check failure: it returns the failure in the report.
    """

    def __init__(self, records: RecordStore, table: RecordTable, verifier: TenantVerifier, max_items: int) -> None:
        self._records = records
        self._table = table
        self._verifier = verifier
        self._max_items = max_items

    def run(self, *, apply: bool) -> InstanceUpgradeReport:
        """Read, plan and check the tenant; with ``apply`` and no blocker, write each record; log the report."""
        report = self._run(apply=apply)
        log = logger.error if report.failures else logger.info
        log("webhook_instance_upgrade_report", outcome=report.outcome, **asdict(report))
        return report

    def _run(self, *, apply: bool) -> InstanceUpgradeReport:
        mode: Literal["dry_run", "apply"] = "apply" if apply else "dry_run"
        read = self._records.read_all(self._table, max_items=self._max_items)
        if not read.is_success:
            failure: Failure = "read_limit_exceeded" if read.error_code == READ_LIMIT_EXCEEDED else "read_failed"
            return InstanceUpgradeReport(mode=mode, failures=(failure,), cap=self._max_items)
        check = self._verifier.verified_tenant(WorkplaceSystem.SLACK)
        tenant = check.data if check.is_success and check.data else None

        items = read.data or []
        plans: list[InstanceUpgrade] = []
        unreadable: list[tuple[str, str]] = []
        already_upgraded = 0
        for item in items:
            plan = plan_instance_upgrade(item, tenant or _UNVERIFIED, new_ref=lambda: str(uuid.uuid4()))
            if plan is None:
                already_upgraded += 1
            elif isinstance(plan, UnreadableInstance):
                unreadable.append((plan.created_at, plan.field))
            else:
                plans.append(plan)

        failures: list[Failure] = []
        if unreadable:
            failures.append("unreadable_records")
        if tenant is None:
            failures.append("tenant_check_failed")

        upgraded = guard_lost = 0
        if apply and not failures:
            for plan in plans:
                result = self._records.update(self._table, {"id": plan.key}, plan.changes, expected=plan.expected)
                if result.is_success and result.data is not None:
                    upgraded += 1
                elif result.is_success or result.status is OperationStatus.NOT_FOUND:
                    guard_lost += 1
                else:
                    failures.append("write_failed")
                    break

        return InstanceUpgradeReport(
            mode=mode,
            failures=tuple(failures),
            cap=self._max_items,
            scanned=len(items),
            already_upgraded=already_upgraded,
            to_upgrade=len(plans),
            upgraded=upgraded,
            guard_lost=guard_lost,
            pending=len(plans) - upgraded,
            unreadable=tuple(unreadable),
            tenant_check=check.status.value,
            tenant_error=check.error_code,
        )


def run_instance_upgrade(scopes: ServiceScopeOpener, *, apply: bool) -> None:
    """One run: one service scope; a failure reaches the scheduler's error boundary, which logs it once."""
    settings = get_webhooks_settings()
    with scopes.create_scope() as services:
        InstanceUpgradeRunner(
            services.get(RecordStore),
            instances_table(settings.instances_table_name),
            services.get(TenantVerifier),
            settings.upgrade_max_items,
        ).run(apply=apply)

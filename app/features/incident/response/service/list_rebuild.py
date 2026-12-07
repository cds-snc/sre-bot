"""The incident list rebuild: rewrites the list sheet from the stored incidents, every row kept where it is.

The list is a projection of the records, rebuilt by a standing scheduled job
(decisions/workplace-systems.md, rule 5). One run is one whole-table read of the
incidents (``IncidentStore.read_all``, capped by ``[incident_core]
full_read_max_items``); an item the store cannot read, or an incident whose
conversation the list cannot link, is skipped and counted, and its keyed row is
left as it is: nothing is guessed, and the next run reads it again. The
incidents, in declared order, go to ``IncidentListRebuild``, which plans the
sheet and, in apply, writes it; a plan that would append rows while rows stay
unmatched is not applied, since an unmatched row may be an appended incident's
own legacy row. One structured report event per run, with ids and row numbers
only, never a title. A failure is reported, never raised.
"""

from dataclasses import dataclass
from typing import Literal

import structlog

from contracts.records import READ_LIMIT_EXCEEDED
from contracts.workplace import WorkplaceSystem
from features.incident.core.api import Incident, IncidentListRebuild, IncidentStore, ListRebuildPlan

logger = structlog.get_logger()

type Failure = Literal["read_failed", "read_limit_exceeded", "sheet_failed", "unmatched_rows_with_appends"]


@dataclass(frozen=True)
class ListRebuildPorts:
    """The ports a run reads and writes through."""

    incidents: IncidentStore
    sheet: IncidentListRebuild


@dataclass(frozen=True)
class ListRebuildReport:
    """What one run read, planned and wrote.

    ``scanned`` counts the items read; ``skipped`` holds the ids of items not
    rebuilt (unreadable, or a conversation the list cannot link); ``plan`` is the
    sheet's plan (absent when the read or the sheet failed); ``error_code`` the
    code of a failed read or sheet call.
    """

    mode: Literal["dry_run", "apply"]
    cap: int
    failures: tuple[Failure, ...] = ()
    scanned: int = 0
    skipped: tuple[str, ...] = ()
    plan: ListRebuildPlan | None = None
    error_code: str | None = None

    @property
    def outcome(self) -> Literal["succeeded", "failed"]:
        """``failed`` when the read, the sheet or the append guard stopped the run."""
        return "failed" if self.failures else "succeeded"


async def rebuild_incident_list(ports: ListRebuildPorts, *, apply: bool, max_items: int) -> ListRebuildReport:
    """Read every incident, plan the sheet and, with ``apply``, write it; log and return the report."""
    report = await _run(ports, apply=apply, max_items=max_items)
    _log(report)
    return report


async def _run(ports: ListRebuildPorts, *, apply: bool, max_items: int) -> ListRebuildReport:
    mode: Literal["dry_run", "apply"] = "apply" if apply else "dry_run"
    read = await ports.incidents.read_all(max_items=max_items)
    if not read.is_success or read.data is None:
        failure: Failure = "read_limit_exceeded" if read.error_code == READ_LIMIT_EXCEEDED else "read_failed"
        return ListRebuildReport(mode=mode, cap=max_items, failures=(failure,), error_code=read.error_code)
    scan = read.data
    unlinkable = [incident.id for incident in scan.incidents if _unlinkable(incident)]
    incidents = sorted(
        (incident for incident in scan.incidents if not _unlinkable(incident)),
        key=lambda incident: (incident.declared_at, incident.id),
    )
    skipped = (*scan.unreadable, *unlinkable)
    scanned = len(scan.incidents) + len(scan.unreadable)
    result = await ports.sheet.rebuild(incidents, apply=apply, kept_ids=skipped)
    if not result.is_success or result.data is None:
        return ListRebuildReport(
            mode=mode,
            cap=max_items,
            failures=("sheet_failed",),
            scanned=scanned,
            skipped=skipped,
            error_code=result.error_code,
        )
    plan = result.data
    failures: tuple[Failure, ...] = ("unmatched_rows_with_appends",) if apply and plan.blocked else ()
    return ListRebuildReport(mode=mode, cap=max_items, failures=failures, scanned=scanned, skipped=skipped, plan=plan)


def _unlinkable(incident: Incident) -> bool:
    """The list links Slack channels only; an incident bound elsewhere is skipped."""
    return incident.conversation is not None and incident.conversation.system is not WorkplaceSystem.SLACK


def _log(report: ListRebuildReport) -> None:
    plan = report.plan
    fields: dict[str, object] = {
        "mode": report.mode,
        "outcome": report.outcome,
        "failures": list(report.failures),
        "cap": report.cap,
        "scanned": report.scanned,
        "skipped": list(report.skipped),
        "error_code": report.error_code,
        "blocked": plan.blocked if plan else False,
        "keyed": plan.keyed if plan else 0,
        "found_by_f": plan.found_by_f if plan else 0,
        "found_by_channel": plan.found_by_channel if plan else 0,
        "rows_planned": len(plan.writes) if plan else 0,
        "appended": list(plan.appended) if plan else [],
        "duplicates_cleared": list(plan.cleared) if plan else [],
        "unmatched_rows": list(plan.unmatched) if plan else [],
        "changed_cells": dict(zip("ABCDEFGHIJK", plan.changed_cells, strict=True)) if plan else {},
    }
    if report.failures:
        logger.error("incident_list_rebuild_report", **fields)
    else:
        logger.info("incident_list_rebuild_report", **fields)

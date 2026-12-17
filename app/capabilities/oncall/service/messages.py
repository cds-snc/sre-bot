"""Wording shared by the on-call capability's Slack view, replies and handover posts.

Every string comes from the capability's catalogue (decisions/i18n.md) through ``Say``: a key and its
variables in one language. A shift's start and end are Slack date tokens, which each reader sees in
their own time; a member's coverage hours are their own, written in their zone (decisions/i18n.md).
"""

from collections.abc import Callable
from datetime import datetime

from capabilities.oncall.domain import SLACK_PLATFORM, OnCallPerson, Rotation, Shift, coverage_window, member_zone

DOMAIN = "oncall"

type Say = Callable[..., str]


def mention(person: OnCallPerson) -> str:
    """A Slack mention of the person, else their address."""
    if person.account is not None and person.account.platform == SLACK_PLATFORM:
        return f"<@{person.account.account_id}>"
    return person.email or "unknown"


def date_token(value: datetime) -> str:
    """A Slack date token with the day and time, in the reader's zone; the fallback names the zone."""
    fallback = value.strftime("%Y-%m-%d %H:%M %Z")
    return f"<!date^{int(value.timestamp())}^{{date_short}} {{time}}|{fallback}>"


def day_token(value: datetime) -> str:
    """A Slack date token with the day only."""
    return f"<!date^{int(value.timestamp())}^{{date_short}}|{value.strftime('%Y-%m-%d')}>"


def hours_text(rotation: Rotation, shift: Shift, say: Say) -> str | None:
    """The member's covered weekdays and hours in their zone, with the abbreviation of the shift's first covered day."""
    coverage = rotation.coverage
    if coverage is None:
        return None
    window = coverage_window(rotation, shift)
    first = window[0] if window is not None else shift.start.astimezone(member_zone(rotation, shift.person))
    return say(
        "view.hours",
        weekdays=weekdays_text(coverage.weekdays, say),
        start=coverage.start.strftime("%H:%M"),
        end=coverage.end.strftime("%H:%M"),
        zone=first.tzname() or "",
    )


def weekdays_text(weekdays: frozenset[int], say: Say) -> str:
    """ISO weekdays as short names; three or more consecutive days are written as a range."""
    runs: list[list[int]] = []
    for day in sorted(weekdays):
        if runs and runs[-1][-1] == day - 1:
            runs[-1].append(day)
        else:
            runs.append([day])
    parts: list[str] = []
    for run in runs:
        names = [say(f"time.weekday_short.{day}") for day in run]
        if len(run) >= 3:
            parts.append(say("time.weekday_range", first=names[0], last=names[-1]))
        else:
            parts.extend(names)
    return ", ".join(parts)

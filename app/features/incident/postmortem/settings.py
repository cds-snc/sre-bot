"""Incident postmortem settings: the [incident_postmortem] table of the configuration files.

The calendar id is a non-public value (decisions/configuration.md): declared empty in
base.toml, set only from the environment as INCIDENT_POSTMORTEM__CALENDAR_ID. Every
meeting search policy, tuning and bound value is a typed field whose default mirrors
base.toml; an out-of-range value fails the slice at boot, naming the field.
``meeting_change_roles`` names the incident roles that may change a booked meeting
(decisions/incident-management.md, who may change what), and ``max_meetings`` bounds
the booking keys one booking tries. The ``draft_*`` fields bound the report draft:
how much of the conversation it reads and the AI writer's output budget.
"""

from datetime import time, timedelta
from functools import lru_cache
from typing import Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import SettingsConfigDict

from contracts.configuration import ConfigurationSlice, env_only
from features.incident.common.vocabulary import IncidentRole
from features.incident.postmortem.domain import HolidayLookupFailure, SlotPolicy


class IncidentPostmortemSettings(ConfigurationSlice):
    """Where the retro meeting is booked, how its time is chosen, and how much the report draft reads and writes.

    Environment only (non-public values):
        INCIDENT_POSTMORTEM__CALENDAR_ID.
    """

    model_config = SettingsConfigDict(toml_table_header=("incident_postmortem",), env_prefix="INCIDENT_POSTMORTEM__")

    calendar_id: str = env_only("Google Calendar id the retro meeting is booked on.", "codespaces", default="")
    window_start: time = Field(
        default=time(13, 0), description="Local time, in [incident_core] time_zone, the first meeting of a day may start."
    )
    window_end: time = Field(default=time(15, 0), description="Local time the last meeting of a day must end by.")
    weekdays: tuple[int, ...] = Field(
        default=(1, 2, 3, 4, 5), description="ISO weekdays (1 Monday to 7 Sunday) a meeting may be on."
    )
    duration_minutes: int = Field(default=30, description="The meeting's length; it fits inside the window.")
    slot_step_minutes: int = Field(default=30, gt=0, description="Minutes between two candidate starts on a day.")
    search_days: int = Field(default=60, ge=1, le=120, description="Days the search covers from its first date.")
    default_start_offset_days: int = Field(
        default=1, ge=0, description="Days after today the search starts unless the person picks another number."
    )
    max_start_offset_days: int = Field(default=60, ge=1, description="The most days after today a person may start the search.")
    optional_quorum_percent: int = Field(
        default=50,
        ge=0,
        le=100,
        description="Share of optional attendees that must be free; 0 never blocks, 100 needs every one counted.",
    )
    holiday_lookup_failure: HolidayLookupFailure = Field(
        default=HolidayLookupFailure.PROCEED,
        description="When the holiday list cannot be read: proceed without holidays (and say so) or refuse to book.",
    )
    meeting_change_roles: tuple[IncidentRole, ...] = Field(
        default=(IncidentRole.INCIDENT_COMMANDER, IncidentRole.OPERATIONS_LEAD, IncidentRole.POSTMORTEM_OWNER),
        description=(
            "Incident roles whose holders may reschedule, cancel or follow up a booked meeting; "
            "the declarer may when none of them is held."
        ),
    )
    max_meetings: int = Field(
        default=10,
        ge=1,
        le=50,
        description=(
            "Booking keys one booking tries: each deleted or ended meeting of the incident uses one, "
            "and a booking that finds them all used is refused."
        ),
    )
    draft_default_history_limit: int = Field(
        default=500, ge=1, description="Conversation messages the report draft reads when the command names no --limit."
    )
    draft_max_history_limit: int = Field(
        default=1000, ge=1, description="The most conversation messages the report draft reads; a larger --limit is capped."
    )
    draft_default_since_hours: int = Field(
        default=24,
        ge=1,
        description="Hours of conversation the report draft reads when the conversation's start cannot be read.",
    )
    draft_max_output_tokens: int = Field(
        default=4000,
        ge=1,
        description=(
            "Output budget of the report draft's one AI call: one JSON object answers every section, "
            "so a small budget cuts later sections off."
        ),
    )

    @field_validator("weekdays")
    @classmethod
    def _iso_weekdays_once_each(cls, value: tuple[int, ...]) -> tuple[int, ...]:
        if not value:
            raise ValueError("needs at least one weekday")
        if any(day < 1 or day > 7 for day in value):
            raise ValueError("weekdays are ISO numbers, 1 Monday to 7 Sunday")
        if len(set(value)) != len(value):
            raise ValueError("lists a weekday more than once")
        return value

    @field_validator("meeting_change_roles")
    @classmethod
    def _roles_once_each(cls, value: tuple[IncidentRole, ...]) -> tuple[IncidentRole, ...]:
        if not value:
            raise ValueError("needs at least one incident role")
        if len(set(value)) != len(value):
            raise ValueError("lists a role more than once")
        return value

    @model_validator(mode="after")
    def _window_fits(self) -> Self:
        window = timedelta(hours=self.window_end.hour, minutes=self.window_end.minute) - timedelta(
            hours=self.window_start.hour, minutes=self.window_start.minute
        )
        if window <= timedelta(0):
            raise ValueError("window_end must be after window_start")
        if self.duration_minutes <= 0 or timedelta(minutes=self.duration_minutes) > window:
            raise ValueError("duration_minutes must be positive and fit between window_start and window_end")
        if self.default_start_offset_days > self.max_start_offset_days:
            raise ValueError("default_start_offset_days must not exceed max_start_offset_days")
        if self.draft_default_history_limit > self.draft_max_history_limit:
            raise ValueError("draft_default_history_limit must not exceed draft_max_history_limit")
        return self

    def slot_policy(self, *, time_zone: str) -> SlotPolicy:
        """The search policy these settings describe, its window and meeting in ``time_zone`` (an IANA name)."""
        return SlotPolicy(
            time_zone=time_zone,
            window_start=self.window_start,
            window_end=self.window_end,
            weekdays=frozenset(self.weekdays),
            duration=timedelta(minutes=self.duration_minutes),
            step=timedelta(minutes=self.slot_step_minutes),
            search_days=self.search_days,
            optional_quorum_percent=self.optional_quorum_percent,
        )


@lru_cache(maxsize=1)
def get_incident_postmortem_settings() -> IncidentPostmortemSettings:
    """Return the process-wide [incident_postmortem] slice."""
    return IncidentPostmortemSettings()

"""Pydantic models of the on-call capability's stored records: rotation overrides and declared time off.

Stored managed content is untrusted input (decisions/managed-content.md), read back through these
models. People are named by their Slack key (issuer ``slack:<team id>``, the user id exactly as Slack
gives it) until person ids exist (decisions/people-and-accounts.md Migration); never in an item key.
"""

from datetime import date
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from contracts.security import ActorKind, ActorReference

SLACK_ISSUER_PREFIX = "slack:"


class PersonKey(BaseModel):
    """A person as stored in a rotation record: the Slack actor key, until person ids exist."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    issuer: str = Field(pattern=r"^slack:\S+$", description="slack: and the person's own Slack team id.")
    subject: str = Field(min_length=1, description="The Slack user id, exactly as Slack gives it.")

    def matches(self, actor: ActorReference) -> bool:
        """Whether ``actor`` is this person: a user with the same key; a workload never acts as a person."""
        return actor.kind is ActorKind.USER and (actor.issuer, actor.subject) == (self.issuer, self.subject)


class StoredHandover(BaseModel):
    """From ``at`` (absent: the shift's start) on, ``to`` holds the shift."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    at: AwareDatetime | None = None
    to: PersonKey


class RotationOverride(BaseModel):
    """Who holds the shift starting on local date ``shift``, as handovers in time order; only the first may have no time."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shift: date
    handovers: tuple[StoredHandover, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        times = [handover.at for handover in self.handovers]
        if any(at is None for at in times[1:]):
            raise ValueError("only the first handover may start with the shift")
        timed = [at for at in times if at is not None]
        if any(later <= earlier for earlier, later in zip(timed, timed[1:], strict=False)):
            raise ValueError("handovers must be in time order")
        return self

    @property
    def last(self) -> PersonKey:
        """Who holds the shift after its last handover."""
        return self.handovers[-1].to


class TimeOff(BaseModel):
    """A member away from ``first_day`` to ``last_day``, both included; no reason is held."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    member: PersonKey
    first_day: date
    last_day: date

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if self.first_day > self.last_day:
            raise ValueError("first_day must be on or before last_day")
        return self

"""Pydantic models of the on-call capability's stored records: rotation overrides and declared time off.

Stored managed content is untrusted input (decisions/managed-content.md), read back through these
models. People are named by their Slack key (issuer ``slack:<team id>``, the user id exactly as Slack
gives it) until person ids exist (decisions/people-and-accounts.md Migration); never in an item key.
"""

from datetime import date
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from contracts.security import ActorReference

SLACK_ISSUER_PREFIX = "slack:"


class PersonKey(BaseModel):
    """A person as stored in a rotation record: the Slack actor key, until person ids exist."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    issuer: str = Field(pattern=r"^slack:\S+$", description="slack: and the person's own Slack team id.")
    subject: str = Field(min_length=1, description="The Slack user id, exactly as Slack gives it.")

    def matches(self, actor: ActorReference) -> bool:
        """Whether ``actor`` is this person."""
        return (actor.issuer, actor.subject) == (self.issuer, self.subject)


class RotationOverride(BaseModel):
    """A substitute for the shift starting on local date ``shift``; from ``effective_from`` on a shift in progress."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    shift: date
    substitute: PersonKey
    effective_from: AwareDatetime | None = None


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

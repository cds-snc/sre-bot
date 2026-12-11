"""Every access request body bounds each string it accepts and refuses values of the wrong JSON type.

The request bodies of the access request and sync routes are read field by field: every field
that accepts a string must declare a maximum length, a value one character past it must be
refused, and strict validation must refuse an integer where a boolean or a string is declared
(lax validation would read 0 as false). Each model is validated directly from a minimal valid
payload, so no route or service is involved.
"""

import typing
from types import NoneType, UnionType
from typing import Any

import pytest
from annotated_types import MaxLen
from pydantic import BaseModel, ValidationError

from packages.access.request.schemas import (
    ApproveRequestBody,
    CancelRequestBody,
    RejectRequestBody,
    RetryRequestBody,
    SubmitAccessRequestBody,
)
from packages.access.sync.schemas import PlatformSyncRequest, UserSyncRequest

pytestmark = pytest.mark.unit

VALID: dict[type[BaseModel], dict[str, Any]] = {
    SubmitAccessRequestBody: {"platform": "aws", "group_slug": "sg-aws-scratch", "justification": "on call"},
    ApproveRequestBody: {},
    RejectRequestBody: {"comment": "no"},
    CancelRequestBody: {},
    RetryRequestBody: {},
    UserSyncRequest: {"user_email": "person@example.com", "platform": "aws"},
    PlatformSyncRequest: {"platform": "aws"},
}


def _accepts_text(annotation: Any) -> bool:
    if typing.get_origin(annotation) in (UnionType, typing.Union):
        return any(_accepts_text(member) for member in typing.get_args(annotation) if member is not NoneType)
    return (
        annotation is str
        or (isinstance(annotation, type) and issubclass(annotation, str))
        or getattr(annotation, "__name__", None) == "EmailStr"
    )


def _max_length(model: type[BaseModel], name: str) -> int | None:
    return next((item.max_length for item in model.model_fields[name].metadata if isinstance(item, MaxLen)), None)


def _text_fields() -> list[tuple[type[BaseModel], str]]:
    return [(model, name) for model in VALID for name, field in model.model_fields.items() if _accepts_text(field.annotation)]


@pytest.mark.parametrize(("model", "name"), _text_fields(), ids=lambda value: getattr(value, "__name__", value))
def test_every_text_field_has_a_maximum_length_and_refuses_one_past_it(model: type[BaseModel], name: str) -> None:
    """The field declares max_length, and a value one character longer is refused."""
    limit = _max_length(model, name)
    assert limit is not None, f"{model.__name__}.{name} has no max_length"

    too_long = "a" * (limit - len("@example.com") + 1) + "@example.com" if name == "user_email" else "a" * (limit + 1)
    with pytest.raises(ValidationError):
        model.model_validate({**VALID[model], name: too_long})


@pytest.mark.parametrize("model", list(VALID), ids=lambda model: model.__name__)
def test_every_body_validates_strictly(model: type[BaseModel]) -> None:
    """An integer is refused where the body declares a string or a boolean."""
    field = next(name for name in model.model_fields if name not in ("sync_type",))
    with pytest.raises(ValidationError):
        model.model_validate({**VALID[model], field: 0})


@pytest.mark.parametrize("model", [UserSyncRequest, PlatformSyncRequest], ids=lambda model: model.__name__)
def test_sync_bodies_refuse_zero_as_dry_run(model: type[BaseModel]) -> None:
    """dry_run must be a JSON boolean; lax validation would read 0 as false."""
    with pytest.raises(ValidationError):
        model.model_validate({**VALID[model], "dry_run": 0})

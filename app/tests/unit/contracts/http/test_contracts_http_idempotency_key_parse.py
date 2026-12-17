"""An Idempotency-Key header reads as one bounded key or a 400 that says why.

Pure-function tests over header strings, no stubs. The draft's sf-string form
("...") and the bare token most clients send both read as the key; an absent
header is idempotency_key_missing, anything else outside the character set or
the length bound is idempotency_key_invalid.
"""

import pytest

from contracts.http.idempotency import parse_idempotency_key
from contracts.operations import ErrorCode, OperationStatus

pytestmark = pytest.mark.unit

UUID = "8e03978e-40d5-43e8-bc93-6894a57f9324"


@pytest.mark.parametrize("header", [f'"{UUID}"', UUID, f"  {UUID} ", "a", "a.b_c:d-e"])
def test_a_quoted_or_bare_key_reads_as_its_value(header: str) -> None:
    result = parse_idempotency_key(header, max_chars=255)

    assert result.is_success
    assert result.data == header.strip().strip('"')


def test_an_absent_header_is_missing() -> None:
    result = parse_idempotency_key(None, max_chars=255)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.IDEMPOTENCY_KEY_MISSING


@pytest.mark.parametrize("header", ["", '""', "   ", "has space", "semi;colon", '"unclosed', 'two"quotes"', "é-accent", "a,b"])
def test_a_key_outside_the_character_set_is_invalid(header: str) -> None:
    result = parse_idempotency_key(header, max_chars=255)

    assert result.status is OperationStatus.PERMANENT_ERROR
    assert result.error_code == ErrorCode.IDEMPOTENCY_KEY_INVALID


def test_a_key_longer_than_the_bound_is_invalid_and_one_at_the_bound_is_kept() -> None:
    assert parse_idempotency_key("k" * 8, max_chars=8).data == "k" * 8
    assert parse_idempotency_key("k" * 9, max_chars=8).error_code == ErrorCode.IDEMPOTENCY_KEY_INVALID

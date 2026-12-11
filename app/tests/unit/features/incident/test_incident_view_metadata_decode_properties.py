"""The incident modals' private_metadata decoders survive any string Slack can hand back.

Slack returns a view's private_metadata (at most 3,000 characters) as the app stored it, so a
malformed value means a bug or an old view, not an attacker. Four decoders answer a malformed
value with an empty dict; the postmortem one raises KeyError, TypeError or ValueError, which
its only caller catches and answers with the instance languages. Hypothesis draws arbitrary
Unicode, JSON documents of any shape, and objects carrying the postmortem keys with values of
the wrong type; each decoder is checked against its own contract.
"""

import json
from collections.abc import Callable
from typing import Any

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from features.incident.comms.entrypoints.slack import _parse_metadata as comms_metadata
from features.incident.postmortem.entrypoints.slack_views import read_metadata
from features.incident.response.entrypoints.slack_declare import _parse as declare_metadata
from features.incident.response.entrypoints.slack_roles import _parse_metadata as roles_metadata
from features.incident.response.entrypoints.slack_show import _parse as show_metadata

pytestmark = [pytest.mark.unit, pytest.mark.generated]

PRIVATE_METADATA_MAX = 3000

JSON_VALUES = st.recursive(
    st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=20),
    lambda children: st.lists(children, max_size=5) | st.dictionaries(st.text(max_size=12), children, max_size=5),
    max_leaves=40,
)

POSTMORTEM_SHAPED = st.fixed_dictionaries({}, optional={"channel_id": JSON_VALUES, "languages": JSON_VALUES})

METADATA = st.one_of(
    st.text(max_size=PRIVATE_METADATA_MAX),
    JSON_VALUES.map(json.dumps),
    POSTMORTEM_SHAPED.map(json.dumps),
).filter(lambda raw: len(raw) <= PRIVATE_METADATA_MAX)

EMPTYING_DECODERS: list[Callable[[Any], dict[str, Any]]] = [comms_metadata, roles_metadata, show_metadata, declare_metadata]


@pytest.mark.parametrize("decode", EMPTYING_DECODERS, ids=["comms", "roles", "show", "declare"])
@given(raw=METADATA)
@example(raw="[" * 1500 + "]" * 1500)
@example(raw="1" * PRIVATE_METADATA_MAX)
@example(raw="")
def test_emptying_decoders_return_a_dict_for_any_metadata(decode: Callable[[Any], dict[str, Any]], raw: str) -> None:
    """Each decoder returns a dict: the stored object, or an empty one when the value is not a JSON object."""
    assert isinstance(decode(raw), dict)


@given(raw=METADATA)
@example(raw='{"channel_id": "C1", "languages": 5}')
@example(raw='{"channel_id": "C1"}')
@example(raw="[]")
def test_postmortem_decoder_returns_its_pair_or_raises_what_its_caller_catches(raw: str) -> None:
    """read_metadata returns (channel, languages) or raises KeyError, TypeError or ValueError."""
    try:
        channel, languages = read_metadata(raw)
    except KeyError, TypeError, ValueError:
        return
    assert isinstance(channel, str)
    assert all(isinstance(language, str) for language in languages)

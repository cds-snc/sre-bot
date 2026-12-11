"""The legacy command tokenizer and flag splitter accept any command text Slack can deliver.

parse_command splits text up to Slack's 4,000-character command limit into arguments, and
parse_flags splits those into positionals and flags. Neither documents an error, so the
property is that both return their declared shapes for arbitrary Unicode and for text built
from quotes, dashes and spaces. Every non-empty token parse_command returns comes from the
input, so the test also checks that no argument holds a character the text did not.
"""

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from integrations.slack.commands import parse_command, parse_flags

pytestmark = [pytest.mark.unit, pytest.mark.generated]

SLACK_COMMAND_TEXT_MAX = 4000

QUOTED_AND_DASHED = st.lists(st.sampled_from(['"', " ", "-", "--", "-x", "--key", "value", '""', "é"]), max_size=200).map("".join)


@given(st.one_of(st.text(max_size=SLACK_COMMAND_TEXT_MAX), QUOTED_AND_DASHED))
@example('"unterminated quote')
@example("-- - --x")
def test_command_text_splits_into_arguments_and_flags(text: str) -> None:
    """parse_command returns strings drawn from the text; parse_flags returns positionals and a flag map."""
    arguments = parse_command(text)

    assert all(isinstance(argument, str) and set(argument) <= set(text) for argument in arguments)
    positional, flags = parse_flags(arguments)
    assert all(isinstance(value, str) for value in positional)
    assert all(isinstance(key, str) and isinstance(value, str | bool) for key, value in flags.items())

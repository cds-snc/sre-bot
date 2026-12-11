"""Any slash-command text Slack can deliver parses into arguments or raises ArgumentParsingError, never another error.

The parser is built over one argument of every type: a boolean flag, string, email, integer,
choice and CSV options with aliases, a multiple-value option, and a required positional.
Hypothesis draws two kinds of text up to Slack's 4,000-character command limit: arbitrary
Unicode, and text assembled from the parser's own syntax (flags, aliases, quotes, escapes,
commas, equals signs) so that cases reach validation, not only tokenization. The assertion is
the parser's documented contract: ArgumentParsingError, or a dict keyed only by declared
argument names that holds the required positional and the defaulted option.
"""

import pytest
from hypothesis import example, given
from hypothesis import strategies as st

from contracts.slack.models import Argument, ArgumentParsingError, ArgumentType
from integrations.slack.parser import CommandArgumentParser

pytestmark = [pytest.mark.unit, pytest.mark.generated]

SLACK_COMMAND_TEXT_MAX = 4000

ARGUMENTS = [
    Argument(name="--managed", type=ArgumentType.BOOLEAN),
    Argument(name="--role", type=ArgumentType.CHOICE, choices=["OWNER", "MEMBER"], aliases=["-r"]),
    Argument(name="--email", type=ArgumentType.EMAIL),
    Argument(name="--count", type=ArgumentType.INTEGER, default=1),
    Argument(name="--tags", type=ArgumentType.CSV),
    Argument(name="--label", type=ArgumentType.STRING, allow_multiple=True),
    Argument(name="group_id", type=ArgumentType.STRING, required=True),
]

DECLARED = {argument.get_canonical_name() for argument in ARGUMENTS}

SYNTAX = st.sampled_from(
    [
        "--managed",
        "--role",
        "-r",
        "OWNER",
        "MEMBER,OWNER",
        "--email",
        "a@b.ca",
        "--count",
        "-1",
        "99999999999999999999",
        "--tags",
        "x,,y,",
        "--label",
        "--label=",
        "=",
        '"',
        '""',
        '"a b"',
        "\\",
        '\\"',
        "'",
        "--",
        "-",
        "group_123",
        " ",
        "\t",
        "\n",
    ]
)

COMMAND_LIKE = st.lists(st.one_of(SYNTAX, st.text(max_size=12)), max_size=60).map(" ".join)


@given(st.one_of(st.text(max_size=SLACK_COMMAND_TEXT_MAX), COMMAND_LIKE.filter(lambda text: len(text) <= SLACK_COMMAND_TEXT_MAX)))
@example('--role "OWNER')
@example("--count " + "9" * 5000)
@example("--label a --label b g")
def test_command_text_parses_or_raises_argument_parsing_error(text: str) -> None:
    """The parser returns the declared arguments, the required positional and the default included, or raises ArgumentParsingError."""
    parser = CommandArgumentParser(ARGUMENTS)
    try:
        result = parser.parse(text)
    except ArgumentParsingError:
        return
    assert set(result) <= DECLARED
    assert isinstance(result["group_id"], str)
    assert "--count" in result

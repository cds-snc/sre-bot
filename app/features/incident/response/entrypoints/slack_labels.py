"""Bot-written labels on Slack in every language that fits: the capped-label rule of decisions/languages.md.

A label carries every language in order, joined by ``" / "``, whenever that joined
form fits the platform's cap for the label; otherwise it shows the first language
alone, and the message body carries every language. Languages whose label reads the
same as an earlier one ("Google Meet") add nothing.
"""

from collections.abc import Sequence

# Slack's limit on a button's text (Block Kit reference, button element).
SLACK_BUTTON_CAP = 75

# The joiner of a label's languages on every platform (decisions/languages.md).
LABEL_JOINER = " / "


def capped_label(labels: Sequence[str], *, cap: int) -> str:
    """Return ``labels``, one per language in order, joined when that fits ``cap``, else the first cut to ``cap``.

    Raises:
        ValueError: ``labels`` is empty.
    """
    if not labels:
        raise ValueError("a label needs at least one language")
    distinct = list(dict.fromkeys(labels))
    joined = LABEL_JOINER.join(distinct)
    if len(joined) <= cap:
        return joined
    return distinct[0][:cap]

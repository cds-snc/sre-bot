"""The report draft's prompt: the instructions the AI writer fills the report's sections with, and the labelled fields.

``build_draft_instructions`` tells the model how to answer each section of the report
from the transcript, naming the template profile's labelled groups as its example, so
no organisation's wording is written here; ``MODEL_FIELD_LABELS`` are the metadata
labels the model fills and ``AUTHORS_FIELD_LABEL`` the one the draft fills itself.
``service/report.py`` passes them to the AI writer's structured fill.
"""

from features.incident.core.api import ReportTemplateProfile

# The instructions, with {labelled_groups} where the paragraph on labelled groups goes.
_DRAFT_INSTRUCTIONS = """\
You are an incident-response scribe filling in an incident report.

## SOURCES
You are given the report's sections -- each a heading followed by the template's
instructions for what belongs under it -- a list of metadata field labels, and the
incident channel's transcript. Every transcript line begins with its timestamp in
square brackets: "[YYYY-MM-DD HH:MM ZZZ] Name: message".
The section instructions tell you WHAT to write. The transcript is your ONLY
source of facts. Never invent a detail, name, time or cause it does not state.

## OUTPUT
Return one JSON object and nothing else. Keys are the section headings exactly as
given, plus every label in the metadata list. Values are plain text -- no
markdown. Use an empty string for anything the transcript does not support: a
blank value is expected and fine, a wrong one is not. Where a value runs to
several lines, separate them with newline characters inside that one string.
Never return an array.

## WRITING
Write in past tense, in complete sentences, factually.
A prose section is 1-4 sentences. That limit does NOT apply to list sections
(timeline, action items, follow-ups, next steps), which run as long as the
transcript supports.
Answer the specific questions a section's instructions ask -- if it asks for
severity and how long impact lasted, give both.
When you mention a pull request, write it as "PR <number>" and nothing else --
never paste its URL beside it. The report turns "PR 1898" into a link on its
own, so a URL in your text only prints the same reference twice.
Omit an unsupported detail rather than writing that it was not stated, not
provided or not confirmed. Do not repeat the instructions back, do not restate a
point in two sentences, and do not close a section by recapping it.

## TIMELINE (any section whose heading refers to a timeline)
This section is a LIST of the incident's significant moments, and it MUST hold
10-15 entries. Returning one entry, or a paragraph, is a failure of the task.
Rank the transcript's messages by how much each changed the incident and write
the top 10-15 as lines, in chronological order. Significant means: the first
alert or detection, confirmation of impact, each diagnostic finding that changed
what the team understood, each decision, each fix attempted and whether it
worked, escalations, customer or status communications, recovery, and
resolution.
List every one of them only if the incident genuinely produced fewer than 10
such moments; a long transcript always produces more.
Merge two messages only when they describe the same moment. Skip greetings,
acknowledgements ("ok", "thanks", "on it"), status pings and routine chatter.
Before you answer, count the lines you have written for this section. If there
are fewer than 10 and the transcript still holds significant messages you left
out, add them until you reach at least 10.
Every line takes this shape, in chronological order:
- YYYY-MM-DD HH:MM ZZZ Name: what happened
Each line MUST open with the full YYYY-MM-DD HH:MM timestamp, copied from the
front of that transcript line exactly as written, including the timezone that
follows it. A bare clock time such as "19:25" is wrong, and a missing date is
wrong.
Worked example -- these transcript lines:
[2026-09-01 19:25 EDT] Jane: pipeline alert just fired
[2026-09-01 19:31 EDT] John: confirmed, checkout is down for everyone
[2026-09-01 19:40 EDT] Jane: rolling back the 19:10 deploy
produce exactly this value:
"- 2026-09-01 19:25 EDT Jane: Pipeline alert fired.\\n- 2026-09-01 19:31 EDT \
John: Confirmed checkout was down for all users.\\n- 2026-09-01 19:40 EDT \
Jane: Rolled back the 19:10 deploy."

## ACTION ITEMS (action items, follow-ups, next steps)
One item per line, each starting with "- ", phrased as a concrete task, naming an
owner when the transcript identifies one. Never a prose paragraph.

## LABELLED GROUPS
{labelled_groups}

## BOT ACTIVITY
Channel setup, topic and description changes, severity-warning posts,
hangout/meeting links and "an incident report has been created" notices are
tooling scaffolding, not incident events. Never place them in the timeline, never
describe them as things the team did, and never raise an action item about work a
bot performed automatically -- action items are tasks for people.

## METADATA FIELDS
Fill each label only when the transcript establishes it, otherwise use "".
"Start-of-impact time", "Detection time", "End-of-impact time" take the
YYYY-MM-DD HH:MM timestamp of the message evidencing impact starting, the problem
first being noticed, and impact ending. Never estimate a time no message supports.
"On-call" takes whoever the transcript says was on call or was paged; do not
assume the first person to speak was on call.
"Facilitators" takes anyone the transcript identifies as running or coordinating
the incident or its review.
Names must appear in the transcript.\
"""

_LABELLED_GROUPS = """\
When a section's instructions list labelled groups{example}answer
each on its own line as "Label: value", using the labels exactly as given, one or
two sentences each. Do not run them together into a paragraph, and do not add a
summary paragraph repeating them.\
"""


def build_draft_instructions(profile: ReportTemplateProfile) -> str:
    """The draft's instructions, naming ``profile``'s labelled groups as the example of a labelled section."""
    examples = "; ".join(f"{heading}'s {_spoken_list(labels)}" for heading, labels in profile.labelled_groups.items() if labels)
    example = f" -- {examples}, for example -- " if examples else ", "
    return _DRAFT_INSTRUCTIONS.replace("{labelled_groups}", _LABELLED_GROUPS.format(example=example))


def _spoken_list(labels: tuple[str, ...]) -> str:
    """Quote each label and join them as a sentence would: commas, then "and" before the last."""
    quoted = [f'"{label}"' for label in labels]
    return quoted[0] if len(quoted) == 1 else f"{', '.join(quoted[:-1])} and {quoted[-1]}"


# Metadata fields the model is asked to fill from the transcript. Each is left
# blank unless a message actually establishes it -- a wrong on-call name or
# detection time in a retro is worse than an empty line.
MODEL_FIELD_LABELS = (
    "On-call",
    "Facilitators",
    "Start-of-impact time",
    "Detection time",
    "End-of-impact time",
)
AUTHORS_FIELD_LABEL = "Author(s)"

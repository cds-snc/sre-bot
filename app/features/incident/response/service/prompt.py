"""The prompt of the catch-up summary: what it says, and how it is formatted."""

# What a catch-up summary says; FORMAT_INSTRUCTIONS is always appended to it.
CONTENT_INSTRUCTIONS = (
    "You are an incident-response assistant. Summarize the following chat "
    "transcript from an incident channel so that a responder joining now can "
    "quickly catch up. Be brief and high-signal -- aim for a summary readable "
    "in under 30 seconds. Cover, each in at most 1-2 short sentences: what is "
    "happening, current status, and key actions taken. End with next steps as "
    "short bullets. Prefer fewer, denser bullets over long chronological logs. "
    "Do not invent details that are not in the transcript.\n\n"
    "The current time is given above the transcript, and each transcript line "
    "that has a time begins with it in square brackets. An incident can span "
    "days or weeks. Later messages supersede earlier ones: describe the current "
    "status from the most recent messages only, and say when that state was "
    "last confirmed, for example as of Sep 25. A measure, fix or plan that a "
    "later message shows was lifted, completed, changed or overtaken is written "
    "in the past tense under actions taken, never as current status or a next "
    "step. Words such as today, tomorrow or being tested are relative to the "
    "time of the message that says them. If the channel has been quiet for a long time "
    "before the current time, say when the last activity was. Name any open "
    "question in the transcript that no later message answers."
)

# Slack renders its own "mrkdwn", not standard/GitHub Markdown: headers (``#``)
# and ``**bold**`` show up as literal text. Steer the model toward Slack-safe
# formatting so the ephemeral summary renders correctly.
FORMAT_INSTRUCTIONS = (
    "Format the summary using Slack mrkdwn, NOT standard Markdown. "
    "Rules: use *single asterisks* for bold (never **double**); use _underscores_ "
    "for italics; do NOT use Markdown headings (#, ##, ###) -- make section titles "
    "a bold line instead (e.g. *Current status*); start bullet lines with '• '; "
    "separate sections with a blank line. Keep links as plain URLs."
)

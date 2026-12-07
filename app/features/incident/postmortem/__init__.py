"""Incident postmortem subdomain: the retro meeting and the report after the incident (decisions/incident-management.md).

Holds its settings, the meeting search rules (domain.py), its interfaces, the schedule
service, the schedule flow's Slack handlers, view builders and catalogue, and the
adapters: Canada Holidays, the attendee directory, the Sentinel event sink and their
fakes. The entry point ``incident.postmortem`` names ``plugin.py``, which registers the
schedule flow (``/sre incident schedule`` and the stale notice's schedule button).
"""

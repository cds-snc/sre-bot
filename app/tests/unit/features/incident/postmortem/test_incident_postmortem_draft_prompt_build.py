"""The report draft's instructions, built from the report template profile.

The organisation's group labels come from the profile, so a template naming other
groups gets them in its example. The default profile must give the model exactly
the text it read before the labels moved into the profile: the built text is held
to that text's SHA-256 digest and length, and the sentence naming the labels is
spelled out so a failure shows what moved.
"""

import hashlib
from dataclasses import replace

import pytest

from features.incident.postmortem.domain import DEFAULT_REPORT_PROFILE
from features.incident.postmortem.service.prompt import build_draft_instructions

pytestmark = pytest.mark.unit

# The instructions as the model read them before the labels moved into the profile, whitespace runs as single spaces.
_DEFAULT_DIGEST = "fc6aa23a1c7fc3e9937517b8082759dad6fa8f95f28667770b7939f1edc4082c"
_DEFAULT_LENGTH = 5208


def test_the_default_profile_gives_the_model_unchanged_instructions() -> None:
    built = " ".join(build_draft_instructions(DEFAULT_REPORT_PROFILE).split())

    assert (hashlib.sha256(built.encode()).hexdigest(), len(built)) == (_DEFAULT_DIGEST, _DEFAULT_LENGTH)
    assert 'Impact\'s "End-users", "CDS Staff", "Other government department(s)" and "Other", for example' in built


def test_another_templates_groups_are_named_in_the_example() -> None:
    profile = replace(DEFAULT_REPORT_PROFILE, labelled_groups={"Effects": ("Clients", "Partners")})

    built = build_draft_instructions(profile)

    assert 'Effects\'s "Clients" and "Partners", for example' in " ".join(built.split())
    assert "CDS Staff" not in built


def test_a_template_without_labelled_groups_gets_no_example() -> None:
    built = build_draft_instructions(replace(DEFAULT_REPORT_PROFILE, labelled_groups={}))

    assert "When a section's instructions list labelled groups, answer" in " ".join(built.split())
    assert "for example" not in built.split("## LABELLED GROUPS")[1].split("##")[0]

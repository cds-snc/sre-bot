"""The exactly-once guard: no code or decision text claims exactly-once delivery.

Each case writes a small tree under tmp_path and an allow list, runs the scan over it, and
reads the reported lines; the last case runs the check on the repository itself, which must
pass, so a new claim anywhere in app/ or decisions/ fails the build.
"""

from pathlib import Path

import pytest

from bin import check_exactly_once

pytestmark = pytest.mark.unit


def _tree(tmp_path: Path, files: dict[str, str]) -> Path:
    for relative, text in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def test_a_claim_in_code_or_docs_is_reported_with_its_path_and_line(tmp_path: Path):
    root = _tree(
        tmp_path,
        {
            "app/features/x/service.py": "# first\n# the post is Exactly-Once across replicas\n",
            "decisions/queue.md": "Delivery is exactly once.\n",
        },
    )

    found = check_exactly_once.claims([root / "app", root / "decisions"], root, allowed={})

    assert found == ["app/features/x/service.py:2", "decisions/queue.md:1"]


def test_a_line_holding_an_allowed_phrase_of_its_file_passes(tmp_path: Path):
    root = _tree(tmp_path, {"decisions/reliability.md": "Nothing here provides exactly-once delivery.\n"})
    allowed = {"decisions/reliability.md": ("provides exactly-once delivery",)}

    assert check_exactly_once.claims([root / "decisions"], root, allowed=allowed) == []


def test_an_allowed_phrase_does_not_cover_another_file(tmp_path: Path):
    root = _tree(tmp_path, {"decisions/other.md": "Nothing here provides exactly-once delivery.\n"})
    allowed = {"decisions/reliability.md": ("provides exactly-once delivery",)}

    assert check_exactly_once.claims([root / "decisions"], root, allowed=allowed) == ["decisions/other.md:1"]


def test_tests_and_the_virtual_environment_are_not_scanned(tmp_path: Path):
    root = _tree(
        tmp_path,
        {
            "app/tests/unit/test_x.py": "# called exactly once\n",
            "app/.venv/lib/x.py": "# exactly once\n",
        },
    )

    assert check_exactly_once.claims([root / "app"], root, allowed={}) == []


def test_the_allow_list_file_reads_path_and_phrase_pairs(tmp_path: Path):
    allow_list = tmp_path / "allowed.txt"
    allow_list.write_text(
        "# comment\n\ndecisions/reliability.md: provides exactly-once delivery\ndecisions/reliability.md: no exactly-once\n",
        encoding="utf-8",
    )

    assert check_exactly_once.read_allowed(allow_list) == {
        "decisions/reliability.md": ("provides exactly-once delivery", "no exactly-once")
    }


def test_the_repository_makes_no_exactly_once_claim():
    assert check_exactly_once.main([]) == 0

"""Unit tests for configuring the handover post: the rotation file's announcement block and the job it registers.

The loader runs over real JSON files in a pytest ``tmp_path`` directory. The job registration runs
against a recording registry, with the capability's loaded posts patched to the case under test, so
the assertions are on the post each file yields and on the job's name, interval and lease.
"""

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from capabilities.oncall.adapters.rotations import handover_posts, load_rotation_files, load_rotation_schedules
from capabilities.oncall.domain import HandoverPost
from capabilities.oncall.entrypoints import handover_post
from contracts.services import ServiceScopeOpener

pytestmark = pytest.mark.unit


def _write(directory: Path, name: str, handle: str, **extra: Any) -> None:
    payload: dict[str, Any] = {
        "slack-usergroup-handle": handle,
        "slack-usergroup-name": handle.title(),
        "members": ["U1", "U2"],
        "purpose": "point_of_contact",
        "time_zone": "America/Toronto",
        "rotation_start": "2026-09-07T09:00:00",
        **extra,
    }
    (directory / name).write_text(json.dumps(payload))


def test_an_announcement_block_names_the_channel_and_is_on_by_default(tmp_path: Path) -> None:
    _write(tmp_path, "a.json", "website", announcement={"channel": "C0WEBSITE1"})
    _write(tmp_path, "b.json", "quiet", announcement={"channel": "G0PRIVATE1", "enabled": False})
    _write(tmp_path, "c.json", "silent")

    posts = handover_posts(load_rotation_files(tmp_path))

    assert posts == {"website": HandoverPost("C0WEBSITE1"), "quiet": HandoverPost("G0PRIVATE1", enabled=False)}
    assert len(load_rotation_schedules(tmp_path)) == 3


@pytest.mark.parametrize(
    "block",
    [{"channel": "#cl-website"}, {"channel": "cl-website"}, {}, {"channel": "C0WEBSITE1", "time": "09:00"}],
    ids=["hash-name", "name", "no-channel", "unknown-key"],
)
def test_an_announcement_block_with_a_channel_name_or_an_unknown_key_fails_the_load_naming_the_file(
    tmp_path: Path, block: dict[str, Any]
) -> None:
    _write(tmp_path, "bad.json", "website", announcement=block)

    with pytest.raises(ValidationError, match=r"rotation_files/bad\.json"):
        load_rotation_files(tmp_path)


class _NoScopes:
    def create_scope(self) -> Any:
        raise AssertionError("registration opens no scope; only a run does")


class _Registry:
    def __init__(self) -> None:
        self.intervals: list[dict[str, Any]] = []

    @property
    def service_scopes(self) -> ServiceScopeOpener:
        return _NoScopes()

    def register_interval(self, **kwargs: Any) -> None:
        self.intervals.append(kwargs)

    def register_daily(self, **kwargs: Any) -> None:
        raise AssertionError("the handover post is an interval job")


def test_an_enabled_post_registers_a_leased_five_minute_job(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(handover_post, "get_handover_posts", lambda: {"website": HandoverPost("C0WEBSITE1")})
    registry = _Registry()

    assert handover_post.register_handover_post_job(registry) is True

    ((job),) = registry.intervals
    assert (job["job_name"], job["every"]) == ("oncall_handover_post", timedelta(minutes=5))
    assert job["lease_ttl"] == timedelta(seconds=120)
    assert "run_at_start" not in job


@pytest.mark.parametrize("posts", [{}, {"quiet": HandoverPost("C0WEBSITE1", enabled=False)}], ids=["none", "disabled"])
def test_without_an_enabled_post_no_job_is_registered(monkeypatch: pytest.MonkeyPatch, posts: dict[str, HandoverPost]) -> None:
    monkeypatch.setattr(handover_post, "get_handover_posts", lambda: posts)
    registry = _Registry()

    assert handover_post.register_handover_post_job(registry) is False
    assert registry.intervals == []

"""Unit tests for reading a leak report out of the sender's text, in linear time."""

import time

import pytest

from features.notify_key_leak.domain import LeakReport, parse_report
from tests.unit.features.notify_key_leak.conftest import KEY, LOCATION, SECRET, SERVICE_ID, message

pytestmark = pytest.mark.unit

CAP = 512 * 1024


def _report(text: str) -> LeakReport:
    report = parse_report(text)
    assert report is not None
    return report


def test_a_well_formed_message_gives_the_key_and_its_facts() -> None:
    report = _report(message())

    assert (report.token, report.type, report.source, report.url) == (KEY, "cds_canada_notify_api_key", "commit", LOCATION)
    assert (report.key_name, report.service_id, report.location) == ("my_test-key", SERVICE_ID, LOCATION)


def test_the_key_is_in_no_representation() -> None:
    report = _report(message())

    assert SECRET not in repr(report) and SECRET not in str(report)


def test_text_around_the_report_is_ignored_and_an_empty_url_is_allowed() -> None:
    """GitHub documents that the location of a match may be empty."""
    report = _report(f"Alert!\n{message(url='')}\nbye")

    assert (report.token, report.url, report.location) == (KEY, "", None)


@pytest.mark.parametrize(
    "token",
    [
        "gcntfy-short",
        "not-a-notify-key",
        f"gcntfy-name-{SERVICE_ID}-{SECRET}x",
        f"gcntfy-name-{'z' * 36}-{SECRET}",
        f"gcntfy-{SERVICE_ID}{SECRET}",
        f"gcntfy-name-{SECRET}-{SERVICE_ID}-trailing",
    ],
)
def test_a_key_of_another_shape_names_nothing(token: str) -> None:
    """A name cut from a malformed key could hold its secret, so it stays unknown."""
    report = _report(message(token=token))

    assert report.token == token
    assert report.key_name is None and report.service_id is None


@pytest.mark.parametrize("url", [f"https://example.com/?k={KEY}", f"https://example.com/{SECRET}"])
def test_a_location_holding_the_key_is_not_shown(url: str) -> None:
    report = _report(message(url=url))

    assert report.url == url
    assert report.location is None


def test_a_key_name_holding_the_secret_is_not_shown() -> None:
    report = _report(message(token=f"gcntfy-{SECRET}-{SERVICE_ID}-{SECRET}"))

    assert report.key_name is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "the key gcntfy-abc leaked",
        "API Key with value token='",
        message().replace("' and source='", "' source "),
        message()[:-2],
        message(token=""),
        message(token="two words"),
        message(token="line\nbreak"),
    ],
)
def test_anything_else_is_unreadable(text: str) -> None:
    assert parse_report(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "API Key with value token='" * (CAP // 26),
        "API Key with value token='" + "', type='" * (CAP // 9),
        "API Key with value token='" + "a" * CAP,
        message(token="gcntfy-" + "-" * CAP),
        message(url="'" * CAP),
    ],
    ids=["openings", "types", "one long key", "dashes", "quotes"],
)
def test_an_adversarial_text_is_read_well_under_a_second(text: str) -> None:
    started = time.perf_counter()

    parse_report(text)

    assert time.perf_counter() - started < 0.5

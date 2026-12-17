"""Unit tests that every rotation refusal code has wording on each surface that shows it.

The refusal codes are operator text only: Slack answers from the ``refusal.<code>`` catalogue
keys in the reader's language, and the HTTP routes give an English problem detail per code
(decisions/i18n.md, decisions/errors-and-http.md). The catalogues are read from the capability's
``locales/`` files and the routes' failure mapping is called directly, so a new code without its
wording fails here instead of reaching a user as an operator code or a generic reply.
"""

from pathlib import Path

import pytest
import yaml

from capabilities.oncall.entrypoints import http_admin
from capabilities.oncall.store import RotationRefusal
from contracts.http import OperationFailed
from contracts.operations import ErrorCode, OperationResult, OperationStatus

pytestmark = pytest.mark.unit

LOCALES = Path(http_admin.__file__).resolve().parents[1] / "locales"


@pytest.mark.parametrize("catalogue", ["oncall.en-US.yml", "oncall.fr-FR.yml"])
def test_every_refusal_has_a_catalogue_key_in_each_language(catalogue: str) -> None:
    keys = yaml.safe_load((LOCALES / catalogue).read_text(encoding="utf-8"))["oncall"]

    missing = [code.value for code in RotationRefusal if f"refusal.{code.value}" not in keys]

    assert missing == []


@pytest.mark.parametrize("refusal", list(RotationRefusal))
def test_every_refusal_has_its_own_http_detail_and_never_the_code(refusal: RotationRefusal) -> None:
    result: OperationResult[None] = OperationResult.error(OperationStatus.PERMANENT_ERROR, refusal, ErrorCode.INVALID_STATE)

    with pytest.raises(OperationFailed) as raised:
        http_admin._fail(result)

    detail = raised.value.detail
    assert detail and refusal.value not in detail

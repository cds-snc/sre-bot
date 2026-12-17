#!/usr/bin/env python3
"""Exactly-once guard: no code or decision text claims exactly-once delivery.

decisions/reliability.md: nothing in this system provides exactly-once delivery, so every
durable guarantee reduces to idempotent consumers, and no code or doc may claim otherwise.
This check scans app/ (tests, the virtual environment and the deployment files excluded) and decisions/ for
"exactly once" or "exactly-once", any case. A line passes only when it holds a phrase the
allow list names for its file: a line that denies the claim, or a call count such as
"called exactly once". The allow list is app/bin/exactly_once_allowed.txt, one
``<repository path>: <phrase>`` per line; it grows only by review.

Usage: python -m bin.check_exactly_once
"""

import re
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
REPOSITORY_ROOT = APP_ROOT.parent
ALLOW_LIST_PATH = Path(__file__).resolve().parent / "exactly_once_allowed.txt"
SCANNED_SUFFIXES = frozenset({".py", ".md", ".toml", ".json", ".yml", ".yaml", ".txt"})
SKIPPED_PARTS = frozenset({"tests", ".venv", "__pycache__", "node_modules"})
CLAIM = re.compile(r"exactly[- ]once", re.IGNORECASE)
# Deployment files hold values, not prose, and no check reads them (decisions/testing.md).
CONFIG_FILES_SCANNED = frozenset({"base.toml", "ci.toml", "local.toml"})


def read_allowed(path: Path) -> dict[str, tuple[str, ...]]:
    """The allow list: each file's allowed phrases, in file order."""
    allowed: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        relative, _, phrase = stripped.partition(": ")
        allowed.setdefault(relative, []).append(phrase)
    return {relative: tuple(phrases) for relative, phrases in allowed.items()}


def _files(directory: Path, root: Path) -> Iterable[Path]:
    for path in sorted(directory.rglob("*")):
        relative = path.relative_to(root)
        if not path.is_file() or path.suffix not in SCANNED_SUFFIXES or SKIPPED_PARTS & set(relative.parts):
            continue
        if path.parent.name == "config" and path.suffix == ".toml" and path.name not in CONFIG_FILES_SCANNED:
            continue
        yield path


def claims(directories: Iterable[Path], root: Path, *, allowed: Mapping[str, tuple[str, ...]]) -> list[str]:
    """``<path>:<line>`` of every line claiming exactly-once that no allowed phrase of its file covers."""
    found: list[str] = []
    for directory in directories:
        for path in _files(directory, root):
            relative = path.relative_to(root).as_posix()
            phrases = allowed.get(relative, ())
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
                if CLAIM.search(line) and not any(phrase in line for phrase in phrases):
                    found.append(f"{relative}:{number}")
    return found


def main(argv: list[str]) -> int:
    """Report each unallowed claim and return 1, or return 0."""
    del argv
    allowed = read_allowed(ALLOW_LIST_PATH)
    allowed_self = {"app/bin/check_exactly_once.py", "app/bin/exactly_once_allowed.txt"}
    found = [
        entry
        for entry in claims([APP_ROOT, REPOSITORY_ROOT / "decisions"], REPOSITORY_ROOT, allowed=allowed)
        if entry.rsplit(":", 1)[0] not in allowed_self
    ]
    for entry in found:
        print(
            f"{entry}: claims exactly-once delivery (decisions/reliability.md); reword it, or allow a denial in {ALLOW_LIST_PATH.name}"
        )
    if found:
        return 1
    print("OK: no exactly-once claim in app/ or decisions/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

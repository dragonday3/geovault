"""The breached-password list ships in a public repository: it must not carry anything that
looks like a person's email address (some breach corpora contain addresses used as passwords)."""

import re
from pathlib import Path

LIST = Path(__file__).resolve().parents[2] / "app" / "security" / "common_passwords.txt"
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")


def test_no_email_shaped_entries():
    entries = LIST.read_text(encoding="utf-8").splitlines()[1:]
    found = [e for e in entries if EMAIL.match(e)]
    assert not found, f"{len(found)} email-shaped entries"


def test_list_still_substantial():
    entries = [e for e in LIST.read_text(encoding="utf-8").splitlines()[1:] if e]
    assert len(entries) > 30_000

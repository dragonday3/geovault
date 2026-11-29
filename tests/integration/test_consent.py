"""Consent record and privacy notice (PIA actions A1-A3, A5).

Registration requires explicit consent to the CURRENT notice and an 18+ declaration; the
consent is stored with its version and time; accounts that accepted an older notice are asked
again; the notice version is the same in the API and in the #/privacy view.
"""

import re
from pathlib import Path

import pytest

from app.privacy import NOTICE_VERSION
from tests.helpers import PASSWORD, consent, make_user, new_email

VIEW = Path(__file__).resolve().parents[2] / "frontend" / "js" / "views" / "privacy.js"


def _register(client, **overrides):
    body = {"email": new_email(), "password": PASSWORD, "display_name": "Consent Test", **consent()}
    body.update(overrides)
    body = {k: v for k, v in body.items() if v is not ...}
    return client.post("/api/auth/register", json=body), body["email"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"accept_notice": ...},  # missing
        {"accept_notice": False},  # box left unticked
        {"adult": ...},
        {"adult": False},  # under 18
        {"notice_version": "2020-01-01"},  # consented to an outdated notice
        {"notice_version": ...},
    ],
)
def test_registration_requires_explicit_current_consent_and_18_plus(client, conn, overrides):
    r, email = _register(client, **overrides)
    assert r.status_code == 422
    assert conn.execute("SELECT 1 FROM users WHERE email = %s", (email,)).fetchone() is None


def test_consent_is_recorded_with_version_and_time(client, conn):
    r, email = _register(client)
    assert r.status_code == 202
    row = conn.execute(
        "SELECT notice_version, consented_at IS NOT NULL, adult_confirmed_at IS NOT NULL "
        "FROM users WHERE email = %s",
        (email,),
    ).fetchone()
    assert row == (NOTICE_VERSION, True, True)
    assert (
        conn.execute(
            "SELECT count(*) FROM audit_log a JOIN users u ON u.id = a.actor_id "
            "WHERE u.email = %s AND a.action = 'user.consent' AND a.target_id = %s",
            (email, NOTICE_VERSION),
        ).fetchone()[0]
        == 1
    )


def test_old_notice_means_consent_required_until_accepted(client, conn):
    u = make_user(client)
    assert client.get("/api/users/me", headers=u["headers"]).json()["consent_current"] is True

    conn.execute(  # simulate an account that accepted an earlier notice
        "UPDATE users SET notice_version = '2025-01-01' WHERE id = %s", (u["id"],)
    )
    conn.commit()
    assert client.get("/api/users/me", headers=u["headers"]).json()["consent_current"] is False

    assert (
        client.post(
            "/api/users/me/consent", headers=u["headers"], json={**consent(), "adult": False}
        ).status_code
        == 422
    )
    r = client.post("/api/users/me/consent", headers=u["headers"], json=consent())
    assert r.status_code == 200
    assert r.json()["consent_current"] is True


def test_consent_endpoint_needs_auth(client):
    assert client.post("/api/users/me/consent", json=consent()).status_code == 401


def test_legacy_accounts_without_consent_are_asked(client, conn):
    u = make_user(client)
    conn.execute(
        "UPDATE users SET notice_version = NULL, consented_at = NULL, adult_confirmed_at = NULL "
        "WHERE id = %s",
        (u["id"],),
    )
    conn.commit()
    assert client.get("/api/users/me", headers=u["headers"]).json()["consent_current"] is False


def test_partial_consent_rows_are_refused_by_the_database(client, conn):
    u = make_user(client)
    with pytest.raises(Exception, match="users_consent_complete"):
        conn.execute("UPDATE users SET adult_confirmed_at = NULL WHERE id = %s", (u["id"],))
    conn.rollback()


def test_export_includes_the_consent_record(client):
    u = make_user(client)
    profile = client.get("/api/users/me/export", headers=u["headers"]).json()["profile"]
    assert profile["notice_version"] == NOTICE_VERSION
    assert profile["consented_at"] and profile["adult_confirmed_at"]


def test_privacy_notice_endpoint_is_public_and_versioned(client):
    r = client.get("/api/privacy-notice")
    assert r.status_code == 200
    assert r.json()["version"] == NOTICE_VERSION


def test_notice_view_states_the_same_version():
    """The text users read and the version they consent to must not drift apart."""
    found = re.findall(r"NOTICE_VERSION = \"(\d{4}-\d{2}-\d{2})\"", VIEW.read_text(encoding="utf-8"))
    assert found == [NOTICE_VERSION]

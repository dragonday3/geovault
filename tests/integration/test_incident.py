"""Incident response tooling: containment really contains, scope is respected, evidence and
audit trail are kept, and the detection report counts what happened."""

import sys

import pytest

from app.services import incident
from tests.helpers import PASSWORD, make_user


def _live_sessions(conn, user_id):
    return conn.execute(
        "SELECT count(*) FROM refresh_tokens "
        "WHERE user_id = %s AND revoked_at IS NULL AND expires_at > now()",
        (user_id,),
    ).fetchone()[0]


def _active_shares(conn, owner_id):
    return conn.execute(
        "SELECT count(*) FROM shares s JOIN favourites f ON f.id = s.favourite_id "
        "WHERE f.owner_id = %s AND s.revoked_at IS NULL",
        (owner_id,),
    ).fetchone()[0]


def _shared_box(client, user):
    r = client.post(
        "/api/favourites",
        headers=user["headers"],
        json={
            "label": "Box",
            "location": {"lat": -37.8136, "lon": 144.9631},
            "visibility": "shared",
            "share_precision_m": 500,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _link(client, user, fav):
    r = client.post(
        f"/api/favourites/{fav}/share", headers=user["headers"], json={"type": "link", "expires_in_hours": 24}
    )
    assert r.status_code == 201, r.text
    return r.json()["path"]


def test_revoke_sessions_for_one_account_only(client, conn):
    victim, bystander = make_user(client), make_user(client)
    assert _live_sessions(conn, victim["id"]) >= 1 and _live_sessions(conn, bystander["id"]) >= 1

    n = incident.revoke_sessions(conn, victim["email"])

    assert n >= 1
    assert _live_sessions(conn, victim["id"]) == 0
    assert _live_sessions(conn, bystander["id"]) >= 1  # scope respected
    # Evidence preserved: the rows still exist, only marked revoked.
    assert (
        conn.execute("SELECT count(*) FROM refresh_tokens WHERE user_id = %s", (victim["id"],)).fetchone()[0]
        >= 1
    )


def test_revoked_session_cannot_be_refreshed(client, conn):
    u = make_user(client)  # the test client now holds u's refresh + CSRF cookies
    incident.revoke_sessions(conn, u["email"])
    csrf = client.cookies.get("__Host-gv_csrf")
    r = client.post("/api/auth/refresh", headers={"X-CSRF-Token": csrf or ""})
    assert r.status_code == 401


def test_revoke_all_sessions(client, conn):
    a, b = make_user(client), make_user(client)
    incident.revoke_sessions(conn)
    assert _live_sessions(conn, a["id"]) == 0 and _live_sessions(conn, b["id"]) == 0


def test_revoke_shares_for_one_owner_and_links_stop_working(client, conn):
    owner, other = make_user(client), make_user(client)
    path = _link(client, owner, _shared_box(client, owner))
    _link(client, other, _shared_box(client, other))
    assert client.get(path).status_code == 200

    n = incident.revoke_shares(conn, owner["email"])

    assert n == 1
    assert client.get(path).status_code == 404
    assert _active_shares(conn, owner["id"]) == 0
    assert _active_shares(conn, other["id"]) == 1  # scope respected


def test_containment_is_audited(client, conn):
    u = make_user(client)
    incident.revoke_sessions(conn, u["email"])
    incident.revoke_shares(conn, u["email"])
    actions = [
        r[0]
        for r in conn.execute(
            "SELECT action FROM audit_log WHERE target_id = %s ORDER BY id", (str(u["id"]),)
        )
    ]
    assert "system.incident_revoke_sessions" in actions
    assert "system.incident_revoke_shares" in actions


def test_unknown_account_is_an_error_not_a_silent_no_op(conn):
    with pytest.raises(incident.UnknownAccount):
        incident.revoke_sessions(conn, "nobody-here@example.com")


def test_security_report_counts_failed_logins_by_source(client, conn):
    u = make_user(client)
    for _ in range(3):
        client.post("/api/auth/login", json={"email": u["email"], "password": "definitely wrong 123"})
    report = incident.security_report(conn, hours=1)
    assert report.counts["credential attacks"]["auth.login_failure"] >= 3
    assert any(n >= 3 for _, n in report.failed_login_sources)
    text = report.render()
    assert "credential attacks" in text and PASSWORD not in text and u["email"] not in text


@pytest.mark.parametrize(
    "argv, expected",
    [
        (["security-report", "--hours", "2"], "Security-relevant audit events, last 2 h"),
        (["revoke-shares", "--email", "nobody-here@example.com"], SystemExit),
    ],
)
def test_operator_cli(dsn, monkeypatch, capsys, argv, expected):
    from app import manage

    monkeypatch.setattr(sys, "argv", ["manage", *argv])
    if expected is SystemExit:
        with pytest.raises(SystemExit):
            manage.main()
    else:
        manage.main()
        assert capsys.readouterr().out.startswith(expected)

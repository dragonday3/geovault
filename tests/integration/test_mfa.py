"""Multi-factor authentication: enrolment, the two-step sign-in, replay and brute-force
protection, recovery codes, session handling, and the administrator requirement."""

import sys

import pytest

from app.routers.auth import CSRF_COOKIE, CSRF_HEADER
from app.security.totp import code_at, current_step
from tests.helpers import PASSWORD, bearer, enrol_mfa, make_user, mfa_login


def _login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def _mfa(client, ticket, code):
    return client.post("/api/auth/mfa", json={"mfa_ticket": ticket, "code": code})


@pytest.fixture
def mfa_user(client):
    u = make_user(client)
    u.update(enrol_mfa(client, u))
    return u


def test_enrolment_needs_password_and_a_valid_code(client, conn):
    u = make_user(client)
    assert (
        client.post(
            "/api/users/me/mfa/setup", headers=u["headers"], json={"password": "wrong password here"}
        ).status_code
        == 403
    )
    secret = client.post("/api/users/me/mfa/setup", headers=u["headers"], json={"password": PASSWORD}).json()[
        "secret"
    ]
    bad = code_at(secret, current_step() + 7)  # far outside the window
    assert (
        client.post("/api/users/me/mfa/enable", headers=u["headers"], json={"code": bad}).status_code == 400
    )
    assert client.get("/api/users/me/mfa", headers=u["headers"]).json()["enabled"] is False
    # The secret is stored encrypted, never in plain text.
    stored = conn.execute("SELECT mfa_secret FROM users WHERE id = %s", (u["id"],)).fetchone()[0]
    assert stored and secret.encode() not in bytes(stored)


def test_enabling_revokes_existing_sessions(client, conn):
    u = make_user(client)
    live = conn.execute(
        "SELECT count(*) FROM refresh_tokens WHERE user_id = %s AND revoked_at IS NULL", (u["id"],)
    ).fetchone()[0]
    assert live >= 1
    u.update(enrol_mfa(client, u))  # enables, then signs in again with MFA (one new session)
    sessions = conn.execute(
        "SELECT mfa FROM refresh_tokens WHERE user_id = %s AND revoked_at IS NULL", (u["id"],)
    ).fetchall()
    assert sessions == [(True,)]  # only the MFA-verified session survives


def test_password_alone_gives_no_session_once_mfa_is_on(client, mfa_user):
    r = _login(client, mfa_user["email"])
    assert r.status_code == 200
    body = r.json()
    assert body["mfa_required"] is True and "access_token" not in body
    assert "gv_refresh" not in r.headers.get("set-cookie", "")
    # The ticket is not an access token.
    assert client.get("/api/users/me", headers=bearer(body["mfa_ticket"])).status_code == 401


def test_wrong_code_rejected_and_audited(client, conn, mfa_user):
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert _mfa(client, ticket, "000000").status_code == 401
    assert (
        conn.execute(
            "SELECT count(*) FROM audit_log WHERE action = 'auth.mfa_failure' AND target_id = %s",
            (mfa_user["id"],),
        ).fetchone()[0]
        >= 1
    )


def test_a_used_code_cannot_be_replayed(client, mfa_user):
    used = code_at(mfa_user["mfa_secret"], mfa_user["mfa_step"])  # the code enrol_mfa signed in with
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert _mfa(client, ticket, used).status_code == 401


def test_mfa_attempts_are_rate_limited(client, mfa_user):
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    statuses = [_mfa(client, ticket, f"{i:06d}").status_code for i in range(12)]
    assert 429 in statuses


def test_recovery_code_works_exactly_once(client, conn, mfa_user):
    code = mfa_user["recovery_codes"][0]
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert _mfa(client, ticket, code).status_code == 200
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert _mfa(client, ticket, code).status_code == 401
    assert (
        client.get("/api/users/me/mfa", headers=mfa_user["headers"]).json()["recovery_codes_remaining"] == 7
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM audit_log WHERE action = 'auth.mfa_recovery_used' AND actor_id = %s",
            (mfa_user["id"],),
        ).fetchone()[0]
        == 1
    )


def test_refresh_keeps_the_mfa_claim(client, conn):
    admin = make_user(client, None, admin=False)
    admin.update(enrol_mfa(client, admin))
    conn.execute("UPDATE users SET role = 'admin' WHERE id = %s", (admin["id"],))
    conn.commit()
    csrf = {CSRF_HEADER: client.cookies.get(CSRF_COOKIE)}
    refreshed = client.post("/api/auth/refresh", headers=csrf).json()["access_token"]
    assert client.get("/api/admin/users", headers=bearer(refreshed)).status_code == 200


def test_refresh_never_upgrades_a_password_only_session(client):
    """A session that did not pass MFA must not gain the otp claim by refreshing."""
    import os

    from app.security.tokens import decode_access_claims

    make_user(client)  # password-only session; its refresh cookie is in the client
    for _ in range(3):  # several rotations: the flag must survive every one, never flip to True
        r = client.post("/api/auth/refresh", headers={CSRF_HEADER: client.cookies.get(CSRF_COOKIE)})
        assert r.status_code == 200
        _, mfa_passed = decode_access_claims(r.json()["access_token"], os.environ["GEOVAULT_JWT_SECRET"])
        assert mfa_passed is False


def test_admin_without_mfa_is_refused(client, dsn):
    from app.manage import promote_admin

    u = make_user(client)
    assert promote_admin(dsn, u["email"])
    r = client.get("/api/admin/users", headers=u["headers"])
    assert r.status_code == 403 and "multi-factor" in r.json()["detail"]


def test_admin_with_mfa_enabled_but_password_only_session_is_refused(client, dsn, conn):
    """A session opened before MFA existed (or any non-MFA token) must not reach admin APIs."""
    import os

    from app.security.tokens import create_access_token

    admin = make_user(client, dsn, admin=True)
    assert client.get("/api/admin/users", headers=admin["headers"]).status_code == 200
    pwd_only = create_access_token(admin["id"], os.environ["GEOVAULT_JWT_SECRET"], 5, mfa=False)
    assert client.get("/api/admin/users", headers=bearer(pwd_only)).status_code == 403


def test_disable_needs_password_and_code(client, mfa_user):
    h = mfa_user["headers"]
    # Steps s and s+1 were used by enrolment and sign-in, and s+2 is outside the window until the
    # clock moves, so disabling uses a recovery code (also accepted by design).
    nxt = mfa_user["recovery_codes"][0]
    assert (
        client.request(
            "DELETE", "/api/users/me/mfa", headers=h, json={"password": "wrong password here", "code": nxt}
        ).status_code
        == 403
    )
    assert (
        client.request(
            "DELETE", "/api/users/me/mfa", headers=h, json={"password": PASSWORD, "code": "000000"}
        ).status_code
        == 400
    )
    assert (
        client.request(
            "DELETE", "/api/users/me/mfa", headers=h, json={"password": PASSWORD, "code": nxt}
        ).status_code
        == 204
    )
    r = _login(client, mfa_user["email"])
    assert "access_token" in r.json()  # back to password-only sign-in


def test_operator_reset_mfa(client, dsn, conn, monkeypatch, capsys, mfa_user):
    from app import manage

    monkeypatch.setattr(sys, "argv", ["manage", "reset-mfa", mfa_user["email"]])
    manage.main()
    assert "MFA reset" in capsys.readouterr().out
    assert client.get("/api/users/me", headers=mfa_user["headers"]).json()["mfa_enabled"] is False
    assert (
        conn.execute(
            "SELECT count(*) FROM refresh_tokens WHERE user_id = %s AND revoked_at IS NULL", (mfa_user["id"],)
        ).fetchone()[0]
        == 0
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM audit_log WHERE action = 'system.mfa_reset' AND target_id = %s",
            (mfa_user["id"],),
        ).fetchone()[0]
        == 1
    )


def test_account_deletion_erases_mfa_material(client, conn, mfa_user):
    r = client.request("DELETE", "/api/users/me", headers=mfa_user["headers"], json={"password": PASSWORD})
    assert r.status_code == 204
    row = conn.execute(
        "SELECT mfa_secret, mfa_enabled_at FROM users WHERE id = %s", (mfa_user["id"],)
    ).fetchone()
    assert row == (None, None)
    assert (
        conn.execute(
            "SELECT count(*) FROM mfa_recovery_codes WHERE user_id = %s", (mfa_user["id"],)
        ).fetchone()[0]
        == 0
    )


def test_mfa_login_helper_round_trip(client, mfa_user):
    token = mfa_login(client, mfa_user["email"], mfa_user["recovery_codes"][1])
    assert client.get("/api/users/me", headers=bearer(token)).json()["mfa_enabled"] is True


# --- review fixes (2026-11-30) ------------------------------------------------------------------


def test_disable_code_guessing_is_rate_limited(client, mfa_user):
    statuses = [
        client.request(
            "DELETE",
            "/api/users/me/mfa",
            headers=mfa_user["headers"],
            json={"password": PASSWORD, "code": f"{i:06d}"},
        ).status_code
        for i in range(12)
    ]
    assert 429 in statuses


def test_enable_code_guessing_is_rate_limited(client):
    u = make_user(client)
    assert (
        client.post("/api/users/me/mfa/setup", headers=u["headers"], json={"password": PASSWORD}).status_code
        == 200
    )
    statuses = [
        client.post("/api/users/me/mfa/enable", headers=u["headers"], json={"code": f"{i:06d}"}).status_code
        for i in range(12)
    ]
    assert 429 in statuses


def test_password_only_session_dies_once_mfa_is_on(client, conn):
    """Even if a password-only refresh token escaped revocation (refresh racing enable), it
    cannot be used once the account has MFA."""
    u = make_user(client)  # password-only session cookie in the client
    conn.execute(
        "UPDATE users SET mfa_secret = %s, mfa_enabled_at = now() WHERE id = %s", (b"x" * 40, u["id"])
    )
    conn.commit()
    r = client.post("/api/auth/refresh", headers={CSRF_HEADER: client.cookies.get(CSRF_COOKIE)})
    assert r.status_code == 401


def test_non_ascii_digits_are_a_failed_code_not_a_server_error(client, mfa_user):
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert _mfa(client, ticket, "١٢٣٤٥٦").status_code == 401


def test_ticket_for_a_deleted_account_is_refused_cleanly(client, mfa_user):
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert (
        client.request(
            "DELETE", "/api/users/me", headers=mfa_user["headers"], json={"password": PASSWORD}
        ).status_code
        == 204
    )
    assert _mfa(client, ticket, mfa_user["recovery_codes"][2]).status_code == 401


def test_undecryptable_secret_fails_closed(client, conn, mfa_user):
    """Wrong or rotated GEOVAULT_MFA_KEY: sign-in is refused (401), never a 500."""
    import uuid

    from app.security.totp import encrypt_secret, new_secret

    uid = uuid.UUID(mfa_user["id"])
    blob = encrypt_secret(new_secret(), "55" * 32, uid)  # encrypted under a different key
    conn.execute("UPDATE users SET mfa_secret = %s WHERE id = %s", (blob, uid))
    conn.commit()
    ticket = _login(client, mfa_user["email"]).json()["mfa_ticket"]
    assert _mfa(client, ticket, "123456").status_code == 401

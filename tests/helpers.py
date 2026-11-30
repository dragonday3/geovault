"""Shared test helpers: create users through the real API, promote via the operator CLI."""

import uuid

PASSWORD = "correct horse battery staple 42"


def consent() -> dict:
    """The explicit consent fields every registration must carry (privacy notice + 18+)."""
    from app.privacy import NOTICE_VERSION

    return {"accept_notice": True, "notice_version": NOTICE_VERSION, "adult": True}


def new_email() -> str:
    return f"user-{uuid.uuid4().hex[:12]}@example.com"


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def make_user(client, dsn=None, *, admin=False, display_name="Test User"):
    """Register + log in a fresh user. Returns dict(email, token, id, headers)."""
    from app.manage import promote_admin

    email = new_email()
    r = client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": display_name, **consent()},
    )
    assert r.status_code == 202, r.text
    if admin:
        assert promote_admin(dsn, email)
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    me = client.get("/api/users/me", headers=bearer(token)).json()
    user = {"email": email, "token": token, "id": me["id"], "headers": bearer(token)}
    if admin:  # administrators must use MFA: enrol and open an MFA-verified session
        user.update(enrol_mfa(client, user))
    return user


def enrol_mfa(client, user) -> dict:
    """Turn on TOTP for `user` and sign in again through the MFA step. Returns the new token,
    headers, the TOTP secret, recovery codes and the last time step used."""
    from app.security.totp import code_at, current_step

    r = client.post("/api/users/me/mfa/setup", headers=user["headers"], json={"password": PASSWORD})
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    step = current_step()
    r = client.post("/api/users/me/mfa/enable", headers=user["headers"], json={"code": code_at(secret, step)})
    assert r.status_code == 200, r.text
    recovery = r.json()["recovery_codes"]
    token = mfa_login(client, user["email"], code_at(secret, step + 1))  # next step: no replay
    return {
        "token": token,
        "headers": bearer(token),
        "mfa_secret": secret,
        "recovery_codes": recovery,
        "mfa_step": step + 1,
    }


def mfa_login(client, email, code, password=PASSWORD) -> str:
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200 and r.json().get("mfa_required"), r.text
    r = client.post("/api/auth/mfa", json={"mfa_ticket": r.json()["mfa_ticket"], "code": code})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def add_favourite(conn, owner_id, label="Home", note="private note", lon=144.9631, lat=-37.8136):
    """Insert a favourite directly (the favourites API arrives in milestone 7)."""
    row = conn.execute(
        """
        INSERT INTO favourites (owner_id, region, label, note, geom)
        VALUES (%s, 'melbourne', %s, %s, ST_SetSRID(ST_MakePoint(%s, %s), 4326))
        RETURNING id
        """,
        (owner_id, label, note, lon, lat),
    ).fetchone()
    conn.commit()
    return row[0]

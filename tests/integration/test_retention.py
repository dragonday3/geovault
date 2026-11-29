"""Data retention (PRIV-003): what is removed, what must survive, and the CERT-In floor.

Rows are back-dated, then the real purge runs against PostGIS. Assertions target the
specific rows each test created, so other data in the database cannot affect them.
"""

import sys
import uuid

import pytest

from app.services.retention import MIN_LOG_DAYS, RetentionPolicy, purge
from tests.helpers import PASSWORD, add_favourite, make_user

AGO = "now() - %s::float8 * interval '1 day'"  # back-date by N days (parameter; NULL stays NULL)
AHEAD = "now() + %s::float8 * interval '1 day'"


def _token(conn, user_id, *, created_ago, expires_ago, revoked_ago=None):
    expires_sql = AGO if expires_ago >= 0 else AHEAD
    revoked_sql = AGO if revoked_ago is not None else "%s"
    return conn.execute(
        "INSERT INTO refresh_tokens (user_id, family_id, token_hash, created_at, expires_at, revoked_at) "  # noqa: S608 - only module constants interpolated
        f"VALUES (%s, gen_random_uuid(), %s, {AGO}, {expires_sql}, {revoked_sql}) RETURNING id",
        (user_id, uuid.uuid4().bytes * 2, created_ago, abs(expires_ago), revoked_ago),
    ).fetchone()[0]


def _audit(conn, *, days_ago):
    marker = uuid.uuid4().hex[:16]
    conn.execute(
        "INSERT INTO audit_log (action, target_type, target_id, ip, user_agent, created_at) "  # noqa: S608 - only module constants interpolated
        f"VALUES ('test.retention', 'test', %s, '203.0.113.7', 'pytest-agent', {AGO})",
        (marker, days_ago),
    )
    return marker


def _audit_row(conn, marker):
    return conn.execute(
        "SELECT host(ip), user_agent FROM audit_log WHERE target_id = %s", (marker,)
    ).fetchone()


def _exists(conn, table, row_id):
    assert table in {"refresh_tokens", "shares", "users"}
    return conn.execute(f"SELECT 1 FROM {table} WHERE id = %s", (row_id,)).fetchone() is not None  # noqa: S608


def _purge_events(conn):
    return conn.execute("SELECT count(*) FROM audit_log WHERE action = 'system.retention_purge'").fetchone()[
        0
    ]


def test_refresh_tokens_only_expired_ones_go(client, conn):
    u = make_user(client)
    expired = _token(conn, u["id"], created_ago=20, expires_ago=3)
    # Revoked but not yet expired: must stay, or replaying it would no longer trigger reuse
    # detection (family revocation).
    revoked_live = _token(conn, u["id"], created_ago=2, expires_ago=-12, revoked_ago=1)
    just_expired = _token(conn, u["id"], created_ago=14, expires_ago=0.5)  # inside 1-day grace
    conn.commit()

    purge(conn)

    assert not _exists(conn, "refresh_tokens", expired)
    assert _exists(conn, "refresh_tokens", revoked_live)
    assert _exists(conn, "refresh_tokens", just_expired)


def test_ended_shares_go_after_30_days_active_ones_stay(client, conn):
    owner, friend = make_user(client), make_user(client)
    fav = add_favourite(conn, owner["id"])
    # name: (created_ago, expires_in_days (+future/-past) or None, revoked_ago or None, user share?)
    cases = {
        "expired_long_ago": (60, -40, None, False),
        "revoked_long_ago": (60, None, 31, True),
        "expired_recently": (20, -5, None, False),
        "active_link": (1, 5, None, False),
        "open_ended_user_share": (500, None, None, True),
    }
    ids = {}
    for name, (created_ago, expires, revoked_ago, user_share) in cases.items():
        ids[name] = conn.execute(
            "INSERT INTO shares (favourite_id, shared_with_user_id, share_token_hash, "  # noqa: S608 - constants only
            "created_at, expires_at, revoked_at) "
            f"VALUES (%s, %s, %s, {AGO}, {AHEAD}, {AGO}) RETURNING id",
            (
                fav,
                friend["id"] if user_share else None,
                None if user_share else uuid.uuid4().bytes * 2,
                created_ago,
                expires,
                revoked_ago,
            ),
        ).fetchone()[0]
    conn.commit()

    purge(conn)

    assert not _exists(conn, "shares", ids["expired_long_ago"])
    assert not _exists(conn, "shares", ids["revoked_long_ago"])
    assert _exists(conn, "shares", ids["expired_recently"])
    assert _exists(conn, "shares", ids["active_link"])
    assert _exists(conn, "shares", ids["open_ended_user_share"])


def test_audit_log_minimised_after_365_days_deleted_after_400(conn):
    fresh, minimise, delete = (_audit(conn, days_ago=d) for d in (364, 366, 401))
    conn.commit()

    purge(conn)

    assert _audit_row(conn, fresh) == ("203.0.113.7", "pytest-agent")  # DPDP/CERT-In period: in full
    assert _audit_row(conn, minimise) == (None, None)  # event kept, who-was-where removed
    assert _audit_row(conn, delete) is None


def test_deleted_accounts_removed_after_400_days_active_never(client, conn):
    gone, recent, active = make_user(client), make_user(client), make_user(client)
    for u in (gone, recent):
        r = client.request("DELETE", "/api/users/me", json={"password": PASSWORD}, headers=u["headers"])
        assert r.status_code == 204, r.text
    conn.execute("UPDATE users SET deleted_at = now() - interval '401 days' WHERE id = %s", (gone["id"],))
    conn.execute("UPDATE users SET created_at = now() - interval '900 days' WHERE id = %s", (active["id"],))
    conn.commit()

    purge(conn)

    assert not _exists(conn, "users", gone["id"])
    assert _exists(conn, "users", recent["id"])  # anonymised; kept while audit may reference it
    assert _exists(conn, "users", active["id"])  # retention never touches live accounts


def test_dry_run_changes_nothing(conn):
    marker = _audit(conn, days_ago=500)
    conn.commit()
    events = _purge_events(conn)

    result = purge(conn, dry_run=True)

    assert result.audit_deleted >= 1  # it would have deleted the row...
    assert _audit_row(conn, marker) is not None  # ...but did not
    assert _purge_events(conn) == events  # and logged nothing


def test_each_run_is_itself_audited(conn):
    before = _purge_events(conn)
    purge(conn)
    assert _purge_events(conn) == before + 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"audit_minimise_days": MIN_LOG_DAYS - 1},
        {"audit_delete_days": MIN_LOG_DAYS - 1, "audit_minimise_days": MIN_LOG_DAYS - 1},
        {"audit_minimise_days": 380, "audit_delete_days": 370},
        {"audit_minimise_days": 180},  # CERT-In alone is not enough: DPDP Rules need a year
        {"ended_share_days": -1},
    ],
)
def test_policy_refuses_unsafe_settings(kwargs):
    with pytest.raises(ValueError):
        RetentionPolicy(**kwargs)


def test_operator_cli_purge_dry_run(dsn, monkeypatch, capsys):
    from app import manage

    monkeypatch.setattr(sys, "argv", ["manage", "purge", "--dry-run"])
    manage.main()
    assert capsys.readouterr().out.startswith("Would remove: rt=")

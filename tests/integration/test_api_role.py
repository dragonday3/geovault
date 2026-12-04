"""R-15: the API's runtime role cannot tamper with the audit trail or the schema.

The app connects as geovault_api (migration 0014). These tests open their own connections
as that role and try what an attacker with the API's credentials would try.
"""

import uuid

import psycopg
import pytest

from app.services.retention import RetentionPolicy, purge

AGO = "now() - %s::float8 * interval '1 day'"


@pytest.fixture
def api(api_dsn, client):
    with psycopg.connect(api_dsn, autocommit=True) as c:
        yield c


def _old_audit_row(dsn, days_ago):
    """Committed, back-dated audit row (inserted by the owner, as only the owner can back-date)."""
    marker = uuid.uuid4().hex[:16]
    with psycopg.connect(dsn, autocommit=True) as owner:
        owner.execute(
            "INSERT INTO audit_log (action, target_type, target_id, ip, user_agent, created_at) "  # noqa: S608 - constant
            f"VALUES ('test.api_role', 'test', %s, '203.0.113.9', 'pytest', {AGO})",
            (marker, days_ago),
        )
    return marker


def _row(dsn, marker):
    with psycopg.connect(dsn) as owner:
        return owner.execute(
            "SELECT host(ip), user_agent FROM audit_log WHERE target_id = %s", (marker,)
        ).fetchone()


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM audit_log",
        "UPDATE audit_log SET action = 'x.y'",
        "UPDATE audit_log SET ip = NULL",
        "TRUNCATE audit_log",
    ],
)
def test_api_role_cannot_alter_or_erase_audit_rows(api, dsn, sql):
    marker = _old_audit_row(dsn, 1)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        api.execute(sql)
    assert _row(dsn, marker) == ("203.0.113.9", "pytest")


@pytest.mark.parametrize(
    "sql",
    [
        "ALTER TABLE audit_log DISABLE TRIGGER ALL",
        "DROP TABLE audit_log",
        "CREATE TABLE evil (id int)",
        "ALTER TABLE users ADD COLUMN evil text",
        "SELECT * FROM schema_migrations",
    ],
)
def test_api_role_cannot_change_the_schema_or_its_own_rights(api, sql):
    with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.WrongObjectType)):
        api.execute(sql)


def test_api_role_cannot_grant_itself_audit_rights(api):
    api.execute("GRANT DELETE, UPDATE, TRUNCATE ON audit_log TO geovault_api")  # only a WARNING
    for priv in ("DELETE", "UPDATE", "TRUNCATE"):
        assert not api.execute(
            "SELECT has_table_privilege('geovault_api', 'audit_log', %s)", (priv,)
        ).fetchone()[0], priv


def test_api_role_can_append_and_read_the_audit_log(api):
    marker = uuid.uuid4().hex[:16]
    api.execute(
        "INSERT INTO audit_log (action, target_type, target_id) VALUES ('test.append', 'test', %s)",
        (marker,),
    )
    assert api.execute("SELECT 1 FROM audit_log WHERE target_id = %s", (marker,)).fetchone()


@pytest.mark.parametrize("minimise,delete", [(30, 400), (364, 400), (365, 30), (0, 0)])
def test_retention_function_refuses_periods_below_the_floor(api, dsn, minimise, delete):
    marker = _old_audit_row(dsn, 100)
    with pytest.raises(psycopg.errors.CheckViolation):
        api.execute("SELECT * FROM audit_retention(%s, %s)", (minimise, delete))
    assert _row(dsn, marker) == ("203.0.113.9", "pytest")


def test_retention_purge_works_as_the_api_role(api, dsn):
    """The real purge (app.manage purge runs it with the API's credentials)."""
    young, old, ancient = _old_audit_row(dsn, 10), _old_audit_row(dsn, 370), _old_audit_row(dsn, 410)
    result = purge(api, RetentionPolicy())
    assert result.audit_minimised >= 1 and result.audit_deleted >= 1
    assert _row(dsn, young) == ("203.0.113.9", "pytest")
    assert _row(dsn, old) == (None, None)
    assert _row(dsn, ancient) is None

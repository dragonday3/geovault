"""R-14: behind a reverse proxy, each client keeps its own address, and clients cannot forge one.

Each test builds an app whose TCP peer is set explicitly, then reads back the address the app
recorded (audit log of a failed login) or the rate-limit bucket it used.
"""

import uuid

import pydantic
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

PROXY = "10.0.0.2"


@pytest.fixture
def make_client(api_dsn, client):  # `client`: the session app has already migrated the DB
    opened = []

    def _make(peer, trusted=""):
        app = create_app(Settings(database_url=api_dsn, env="local", trusted_proxies=trusted))
        c = TestClient(app, base_url="https://testserver", client=(peer, 40000))
        c.__enter__()
        opened.append(c)
        return c

    yield _make
    for c in opened:
        c.__exit__(None, None, None)


def _recorded_ip(c, dsn, xff=None):
    """Fail one login with a unique user agent; return the IP the audit log stored for it."""
    import psycopg

    agent = f"proxy-test-{uuid.uuid4().hex[:12]}"
    headers = {"User-Agent": agent, **({"X-Forwarded-For": xff} if xff else {})}
    r = c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x" * 12}, headers=headers)
    assert r.status_code == 401
    with psycopg.connect(dsn) as owner:
        return owner.execute("SELECT host(ip) FROM audit_log WHERE user_agent = %s", (agent,)).fetchone()[0]


def test_forwarded_header_ignored_by_default(make_client, dsn):
    c = make_client("203.0.113.5")
    assert _recorded_ip(c, dsn, xff="198.51.100.7") == "203.0.113.5"


def test_trusted_proxy_passes_the_real_client_address(make_client, dsn):
    c = make_client(PROXY, trusted=PROXY)
    assert _recorded_ip(c, dsn, xff="198.51.100.7") == "198.51.100.7"


def test_client_cannot_forge_an_address_through_the_proxy(make_client, dsn):
    # The client sends "X-Forwarded-For: 1.2.3.4"; the proxy appends the address it really saw.
    c = make_client(PROXY, trusted=f"{PROXY}/32")
    assert _recorded_ip(c, dsn, xff="1.2.3.4, 198.51.100.7") == "198.51.100.7"


def test_untrusted_peer_cannot_use_the_header(make_client, dsn):
    c = make_client("203.0.113.5", trusted=PROXY)
    assert _recorded_ip(c, dsn, xff="198.51.100.7") == "203.0.113.5"


def test_per_ip_limits_separate_clients_behind_the_proxy(make_client):
    """The Drill 1 finding: behind one proxy address, one client's limit must not block others."""
    from tests.helpers import PASSWORD, consent, new_email

    c = make_client(PROXY, trusted=PROXY)

    def register(ip):
        body = {"email": new_email(), "password": PASSWORD, "display_name": "P", **consent()}
        return c.post("/api/auth/register", json=body, headers={"X-Forwarded-For": ip}).status_code

    codes = [register("198.51.100.10") for _ in range(11)]
    assert codes[:10] == [202] * 10 and codes[10] == 429
    assert register("198.51.100.11") == 202  # a different client is unaffected


@pytest.mark.parametrize("bad", ["*", "caddy", "10.0.0.0/33", "10.0.0.2, *"])
def test_trust_everyone_or_hostnames_are_refused(bad):
    with pytest.raises(pydantic.ValidationError):
        Settings(database_url="postgresql://x@localhost/x", trusted_proxies=bad)

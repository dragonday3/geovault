"""Incident response tooling for the operator (docs/privacy/breach-response.md).

Containment:
  revoke_sessions  - end refresh-token sessions (one account, or everyone). Access tokens
                     already issued stay valid until they expire (<= 15 minutes); rotating
                     GEOVAULT_JWT_SECRET ends those too.
  revoke_shares    - disable share links and user shares (one owner's, or all).
Detection:
  security_report  - counts of security-relevant audit events in a time window, plus the
                     client addresses behind failed sign-ins.

Every containment action writes its own audit event, so the response is part of the record.
Nothing here deletes data: evidence is preserved.
"""

from dataclasses import dataclass

from psycopg import Connection

# Audit actions that matter when looking for an incident, grouped for the report.
WATCH = {
    "credential attacks": ("auth.login_failure", "auth.login_rate_limited"),
    "stolen session signs": ("auth.refresh_reuse_detected",),
    "privilege changes": ("admin.role_grant_admin", "admin.role_revoke_admin"),
    "bulk data access": ("user.export", "admin.audit_view", "share.link_view"),
    "new access granted": ("share.create_link", "share.create_user"),
    "destruction": ("favourite.delete", "photo.delete", "user.delete", "user.delete_denied"),
    "rejected uploads": ("photo.upload_rejected",),
}


class UnknownAccount(LookupError):
    pass


def _user_id(conn: Connection, email: str):
    row = conn.execute("SELECT id FROM users WHERE email = %s AND deleted_at IS NULL", (email,)).fetchone()
    if row is None:
        raise UnknownAccount(email)
    return row[0]


def _record(conn: Connection, action: str, target_type: str, target_id: str) -> None:
    conn.execute(
        "INSERT INTO audit_log (actor_id, action, target_type, target_id) VALUES (NULL, %s, %s, %s)",
        (action, target_type, target_id[:64]),
    )


def revoke_sessions(conn: Connection, email: str | None = None) -> int:
    """Revoke every live refresh token (of one account, or of everyone). Returns the count."""
    with conn.transaction():
        if email is None:
            n = conn.execute(
                "UPDATE refresh_tokens SET revoked_at = now() WHERE revoked_at IS NULL AND expires_at > now()"
            ).rowcount
            _record(conn, "system.incident_revoke_sessions", "scope", f"all:{n}")
        else:
            uid = _user_id(conn, email)
            n = conn.execute(
                "UPDATE refresh_tokens SET revoked_at = now() "
                "WHERE user_id = %s AND revoked_at IS NULL AND expires_at > now()",
                (uid,),
            ).rowcount
            _record(conn, "system.incident_revoke_sessions", "user", str(uid))
    return n


def revoke_shares(conn: Connection, owner_email: str | None = None) -> int:
    """Revoke every active share and link (of one owner's places, or all). Returns the count."""
    with conn.transaction():
        if owner_email is None:
            n = conn.execute("UPDATE shares SET revoked_at = now() WHERE revoked_at IS NULL").rowcount
            _record(conn, "system.incident_revoke_shares", "scope", f"all:{n}")
        else:
            uid = _user_id(conn, owner_email)
            n = conn.execute(
                "UPDATE shares SET revoked_at = now() WHERE revoked_at IS NULL "
                "AND favourite_id IN (SELECT id FROM favourites WHERE owner_id = %s)",
                (uid,),
            ).rowcount
            _record(conn, "system.incident_revoke_shares", "user", str(uid))
    return n


@dataclass
class SecurityReport:
    hours: int
    counts: dict[str, dict[str, int]]
    failed_login_sources: list[tuple[str, int]]

    def render(self) -> str:
        lines = [f"Security-relevant audit events, last {self.hours} h"]
        for group, actions in self.counts.items():
            total = sum(actions.values())
            detail = ", ".join(f"{a}={n}" for a, n in actions.items() if n)
            lines.append(f"  {group:<22} {total:>6}  {detail}")
        if self.failed_login_sources:
            lines.append("  failed sign-ins by client address (top 10):")
            lines += [f"    {ip:<40} {n:>6}" for ip, n in self.failed_login_sources]
        return "\n".join(lines)


def security_report(conn: Connection, hours: int = 24) -> SecurityReport:
    rows = dict(
        conn.execute(
            "SELECT action, count(*) FROM audit_log "
            "WHERE created_at > now() - make_interval(hours => %s::int) GROUP BY action",
            (hours,),
        ).fetchall()
    )
    counts = {group: {a: rows.get(a, 0) for a in actions} for group, actions in WATCH.items()}
    sources = conn.execute(
        "SELECT coalesce(host(ip), 'unknown'), count(*) FROM audit_log "
        "WHERE action = 'auth.login_failure' AND created_at > now() - make_interval(hours => %s::int) "
        "GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT 10",
        (hours,),
    ).fetchall()
    return SecurityReport(hours, counts, [(ip, n) for ip, n in sources])

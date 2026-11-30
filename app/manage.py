"""Operator commands, run with direct database access (never exposed over HTTP).

Bootstrapping the first administrator is deliberately not an API feature: only an admin can
promote someone via the API, so the first one must come from someone who already controls
the server.

    docker compose exec api python -m app.manage promote-admin someone@example.com
    docker compose exec api python -m app.manage purge [--dry-run]   # daily retention run

Incident response (docs/privacy/breach-response.md):
    ... app.manage security-report [--hours 24]
    ... app.manage revoke-sessions (--email someone@example.com | --all)
    ... app.manage revoke-shares   (--email owner@example.com  | --all)
    ... app.manage reset-mfa someone@example.com   # locked-out user: MFA off, sessions revoked
"""

import argparse
import sys

import psycopg
from psycopg.rows import dict_row


def promote_admin(dsn: str, email: str) -> bool:
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        row = conn.execute(
            "UPDATE users SET role = 'admin' WHERE email = %s AND deleted_at IS NULL RETURNING id",
            (email,),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "INSERT INTO audit_log (actor_id, action, target_type, target_id) "
            "VALUES (NULL, 'admin.bootstrap_promote', 'user', %s)",
            (str(row["id"]),),
        )
    return True


def reset_mfa(dsn: str, email: str) -> bool:
    """Operator recovery for a user who lost both authenticator and recovery codes. Out-of-band
    identity verification is the operator's job; the action is audited."""
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        row = conn.execute(
            "UPDATE users SET mfa_secret = NULL, mfa_enabled_at = NULL, mfa_last_step = NULL "
            "WHERE email = %s AND deleted_at IS NULL RETURNING id",
            (email,),
        ).fetchone()
        if row is None:
            return False
        conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (row["id"],))
        conn.execute(
            "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL",
            (row["id"],),
        )
        conn.execute(
            "INSERT INTO audit_log (actor_id, action, target_type, target_id) "
            "VALUES (NULL, 'system.mfa_reset', 'user', %s)",
            (str(row["id"]),),
        )
    return True


def _hours(value: str) -> int:
    n = int(value)
    if not 1 <= n <= 24 * 400:
        raise argparse.ArgumentTypeError("hours must be between 1 and 9600")
    return n


def main() -> None:
    from app.config import get_settings

    ap = argparse.ArgumentParser(description="GeoVault operator commands")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("promote-admin", help="grant the admin role to an existing account")
    p.add_argument("email")
    pp = sub.add_parser("purge", help="apply the data-retention policy (docs/privacy/retention.md)")
    pp.add_argument("--dry-run", action="store_true", help="report what would be removed; change nothing")
    mp = sub.add_parser("reset-mfa", help="turn MFA off for a locked-out account (verify identity first!)")
    mp.add_argument("email")
    sr = sub.add_parser("security-report", help="security-relevant audit events in a time window")
    sr.add_argument("--hours", type=_hours, default=24, help="1 to 9600 (400 days)")
    for name, what in (("revoke-sessions", "sign-in sessions"), ("revoke-shares", "shares and share links")):
        rp = sub.add_parser(name, help=f"incident containment: revoke {what}")
        scope = rp.add_mutually_exclusive_group(required=True)
        scope.add_argument("--email", help="one account")
        scope.add_argument("--all", action="store_true", help="every account")
    args = ap.parse_args()

    dsn = get_settings().database_url.get_secret_value()
    if args.cmd == "promote-admin":
        if not promote_admin(dsn, args.email):
            sys.exit("No active account with that email.")
        print("Promoted.")
    elif args.cmd == "purge":
        from app.services.retention import purge

        with psycopg.connect(dsn) as conn:
            result = purge(conn, dry_run=args.dry_run)
        print(("Would remove: " if args.dry_run else "Removed: ") + result.summary())
    elif args.cmd == "reset-mfa":
        if not reset_mfa(dsn, args.email):
            sys.exit("No active account with that email.")
        print("MFA reset; all sessions revoked. The user signs in with a password and can enrol again.")
    elif args.cmd in ("security-report", "revoke-sessions", "revoke-shares"):
        from app.services import incident

        with psycopg.connect(dsn) as conn:
            if args.cmd == "security-report":
                print(incident.security_report(conn, args.hours).render())
                return
            fn = incident.revoke_sessions if args.cmd == "revoke-sessions" else incident.revoke_shares
            try:
                n = fn(conn, None if args.all else args.email)
            except incident.UnknownAccount:
                sys.exit("No active account with that email.")
        print(f"Revoked {n}.")


if __name__ == "__main__":
    main()

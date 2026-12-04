"""Data retention: delete or minimise personal information once its purpose has ended.

One function, run daily by the operator (`python -m app.manage purge`). Every rule is a
single SQL statement with its reason next to it; the policy is documented in
docs/privacy/retention.md. All of it runs in one transaction: either the whole purge happens
or none of it.

Legal anchors (see the retention doc for detail):
  - APP 11.2 (AU) / DPDP Act s.8(7) (IN): erase personal data once no longer needed.
  - CERT-In Directions (28 April 2022): keep ICT system logs for 180 days.
  - DPDP Rules 2025, r.6(1)(e) and r.8(3) (in force ~May 2027): keep logs and the associated
    personal data for ONE YEAR to detect, investigate and remediate unauthorised access.
    The stricter of the two wins: the audit log, including IP addresses, is kept in full for at
    least 365 days, and the policy refuses anything shorter. (The privacy impact assessment
    found that P3-1's original 180-day minimisation would have breached the DPDP Rules.)
"""

from dataclasses import asdict, dataclass

from psycopg import Connection, Rollback
from psycopg.rows import tuple_row

CERT_IN_MIN_LOG_DAYS = 180  # CERT-In Directions 2022
DPDP_MIN_LOG_DAYS = 365  # DPDP Rules 2025 r.6(1)(e), r.8(3)
MIN_LOG_DAYS = max(CERT_IN_MIN_LOG_DAYS, DPDP_MIN_LOG_DAYS)


@dataclass(frozen=True)
class RetentionPolicy:
    refresh_token_grace_days: int = 1  # after expiry (revoked-but-unexpired rows are kept)
    ended_share_days: int = 30  # after a share expired or was revoked
    audit_minimise_days: int = 365  # then IP address and user agent are removed
    audit_delete_days: int = 400  # then the audit row itself is removed
    deleted_account_days: int = 400  # anonymised account rows of deleted users

    def __post_init__(self):
        if min(self.audit_minimise_days, self.audit_delete_days) < MIN_LOG_DAYS:
            raise ValueError(
                f"audit data must be kept in full at least {MIN_LOG_DAYS} days (DPDP Rules, CERT-In)"
            )
        if self.audit_delete_days < self.audit_minimise_days:
            raise ValueError("audit_delete_days must be >= audit_minimise_days")
        if min(self.refresh_token_grace_days, self.ended_share_days, self.deleted_account_days) < 0:
            raise ValueError("retention periods cannot be negative")


@dataclass
class PurgeResult:
    refresh_tokens: int = 0
    shares: int = 0
    audit_minimised: int = 0
    audit_deleted: int = 0
    accounts: int = 0

    def summary(self) -> str:
        """Short form for the audit log (target_id holds at most 64 characters)."""
        short = {
            "refresh_tokens": "rt",
            "shares": "sh",
            "audit_minimised": "am",
            "audit_deleted": "ad",
            "accounts": "ac",
        }
        return ",".join(f"{short[k]}={v}" for k, v in asdict(self).items())


def purge(
    conn: Connection, policy: RetentionPolicy = RetentionPolicy(), *, dry_run: bool = False
) -> PurgeResult:
    """Apply the retention policy. With dry_run, report counts and change nothing."""
    p = policy
    result = PurgeResult()
    with conn.transaction() as tx:
        # Refresh tokens: only EXPIRED ones. A revoked token that has not expired yet is still
        # needed for reuse detection (replaying it revokes the whole session family).
        result.refresh_tokens = conn.execute(
            "DELETE FROM refresh_tokens WHERE expires_at < now() - make_interval(days => %s::int)",
            (p.refresh_token_grace_days,),
        ).rowcount

        # Shares that ended: revoked, or past their expiry.
        result.shares = conn.execute(
            """
            DELETE FROM shares  -- LEAST() skips NULLs: whichever of revoked/expired came first
             WHERE least(revoked_at, expires_at) < now() - make_interval(days => %s::int)
            """,
            (p.ended_share_days,),
        ).rowcount

        # Audit log: keep the event but drop who-was-where (IP, browser) once the legal
        # log-retention period (DPDP Rules: one year) has passed, then remove the event itself.
        # The API role cannot UPDATE or DELETE audit rows (R-15); this owner-defined function
        # is its only way in, and it refuses periods shorter than the floor (migration 0014).
        result.audit_minimised, result.audit_deleted = (
            conn.cursor(row_factory=tuple_row)  # callers pass dict_row and tuple connections
            .execute(
                "SELECT minimised, deleted FROM audit_retention(%s, %s)",
                (p.audit_minimise_days, p.audit_delete_days),
            )
            .fetchone()
        )

        # Deleted accounts are anonymised at once (services/users.delete_account); the empty
        # row stays only while audit events may still point at it.
        result.accounts = conn.execute(
            """
            DELETE FROM users
             WHERE deleted_at IS NOT NULL
               AND deleted_at < now() - make_interval(days => %s::int)
            """,
            (p.deleted_account_days,),
        ).rowcount

        if dry_run:
            raise Rollback(tx)  # undo everything above; the transaction block swallows it
        else:
            conn.execute(
                "INSERT INTO audit_log (actor_id, action, target_type, target_id) "
                "VALUES (NULL, 'system.retention_purge', 'retention', %s)",
                (result.summary()[:64],),
            )
    return result

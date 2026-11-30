"""MFA (TOTP) enrolment, verification, recovery codes and resets.

Lifecycle:
  setup   -> a new secret is stored encrypted, NOT yet enabled (re-running setup replaces it)
  enable  -> the user proves possession with a code; MFA turns on, recovery codes are issued
             once, and every existing session is revoked (they never passed MFA)
  verify  -> at sign-in: a TOTP code newer than the last accepted step, or an unused
             recovery code (marked used)
  disable -> needs the password and a current code (checked by the router)
  reset   -> operator only (app.manage reset-mfa), for a locked-out user
"""

import logging
import uuid
from dataclasses import dataclass

from cryptography.exceptions import InvalidTag
from psycopg import Connection
from psycopg.rows import dict_row

from app.security import totp

log = logging.getLogger("geovault.mfa")


class MfaError(Exception):
    pass


def _one(conn: Connection, sql: str, params: tuple) -> dict | None:
    """Fetch one row as a dict whatever the connection's default row factory."""
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(sql, params).fetchone()


@dataclass
class MfaState:
    enabled: bool
    secret: str | None  # decrypted; only ever held in memory
    last_step: int | None


_STATE = "SELECT mfa_secret, mfa_enabled_at, mfa_last_step FROM users WHERE id = %s AND deleted_at IS NULL"
_STATE_FOR_UPDATE = _STATE + " FOR UPDATE"  # serialises concurrent verifications (replay race)


def _state(conn: Connection, user_id: uuid.UUID, key: str, *, lock: bool = False) -> MfaState:
    row = _one(conn, _STATE_FOR_UPDATE if lock else _STATE, (user_id,))
    if row is None:
        raise MfaError("no such account")
    try:
        secret = totp.decrypt_secret(row["mfa_secret"], key, user_id) if row["mfa_secret"] else None
    except InvalidTag:  # wrong or rotated GEOVAULT_MFA_KEY: fail closed (operator: reset-mfa)
        log.error("MFA secret could not be decrypted: check GEOVAULT_MFA_KEY")
        raise MfaError("MFA unavailable") from None
    return MfaState(row["mfa_enabled_at"] is not None, secret, row["mfa_last_step"])


def is_enabled(conn: Connection, user_id: uuid.UUID) -> bool:
    row = _one(conn, "SELECT mfa_enabled_at IS NOT NULL AS enabled FROM users WHERE id = %s", (user_id,))
    return bool(row and row["enabled"])


def setup(conn: Connection, user_id: uuid.UUID, email: str, key: str) -> tuple[str, str]:
    """Start enrolment: store a fresh encrypted secret. Returns (secret, otpauth URI)."""
    if is_enabled(conn, user_id):
        raise MfaError("MFA is already enabled")
    secret = totp.new_secret()
    updated = conn.execute(
        "UPDATE users SET mfa_secret = %s, mfa_last_step = NULL WHERE id = %s AND mfa_enabled_at IS NULL",
        (totp.encrypt_secret(secret, key, user_id), user_id),
    ).rowcount
    if updated != 1:  # enabled concurrently: never hand out a secret that was not stored
        raise MfaError("MFA is already enabled")
    return secret, totp.provisioning_uri(secret, email)


def enable(conn: Connection, user_id: uuid.UUID, code: str, key: str) -> list[str]:
    """Finish enrolment with a valid code. Returns the recovery codes (shown once)."""
    st = _state(conn, user_id, key, lock=True)
    if st.enabled:
        raise MfaError("MFA is already enabled")
    if st.secret is None:
        raise MfaError("Start MFA setup first")
    step = totp.verify(st.secret, code, st.last_step)
    if step is None:
        raise MfaError("That code is not valid")
    conn.execute("UPDATE users SET mfa_enabled_at = now(), mfa_last_step = %s WHERE id = %s", (step, user_id))
    codes = totp.new_recovery_codes()
    conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO mfa_recovery_codes (user_id, code_hash) VALUES (%s, %s)",
            [(user_id, totp.hash_recovery_code(c, key)) for c in codes],
        )
    # Sessions opened before MFA never passed it: end them all.
    conn.execute(
        "UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = %s AND revoked_at IS NULL", (user_id,)
    )
    return codes


def verify_login(conn: Connection, user_id: uuid.UUID, code: str, key: str) -> str | None:
    """Check a sign-in second factor. Returns 'totp' or 'recovery' on success, else None."""
    st = _state(conn, user_id, key, lock=True)
    if not st.enabled or st.secret is None:
        return None
    code = (code or "").strip().lower()
    if code.isascii() and code.isdigit():
        step = totp.verify(st.secret, code, st.last_step)
        if step is None:
            return None
        conn.execute("UPDATE users SET mfa_last_step = %s WHERE id = %s", (step, user_id))
        return "totp"
    used = _one(
        conn,
        "UPDATE mfa_recovery_codes SET used_at = now() "
        "WHERE user_id = %s AND code_hash = %s AND used_at IS NULL RETURNING id",
        (user_id, totp.hash_recovery_code(code, key)),
    )
    return "recovery" if used else None


def disable(conn: Connection, user_id: uuid.UUID) -> None:
    conn.execute(
        "UPDATE users SET mfa_secret = NULL, mfa_enabled_at = NULL, mfa_last_step = NULL WHERE id = %s",
        (user_id,),
    )
    conn.execute("DELETE FROM mfa_recovery_codes WHERE user_id = %s", (user_id,))


def remaining_recovery_codes(conn: Connection, user_id: uuid.UUID) -> int:
    return _one(
        conn,
        "SELECT count(*) AS n FROM mfa_recovery_codes WHERE user_id = %s AND used_at IS NULL",
        (user_id,),
    )["n"]

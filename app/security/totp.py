"""Time-based one-time passwords (RFC 6238) and encryption of TOTP secrets at rest.

TOTP is HOTP (RFC 4226) over 30-second time steps with HMAC-SHA1 and 6 digits: the settings
every authenticator app supports. Written on the standard library (it is a few lines) and
checked against the RFC 6238 test vectors.

Replay protection: a code is accepted only for a time step LATER than the last accepted one
(users.mfa_last_step), so an intercepted code cannot be reused, even within its window.

Secrets at rest: AES-256-GCM with a dedicated key (GEOVAULT_MFA_KEY) and the user's id as
associated data, so an encrypted secret copied onto another user's row will not decrypt.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from urllib.parse import quote, urlencode

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

STEP_SECONDS = 30
DIGITS = 6
WINDOW = 1  # accept the previous and next step too (clock drift)
ISSUER = "GeoVault"


def new_secret() -> str:
    """160-bit random secret, base32 without padding (what authenticator apps expect)."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret_b32: str) -> bytes:
    return base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)


def hotp(key: bytes, counter: int, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**digits).zfill(digits)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def code_at(secret_b32: str, step: int) -> str:
    return hotp(_key(secret_b32), step)


def verify(secret_b32: str, code: str, last_step: int | None, now: float | None = None) -> int | None:
    """Return the matched time step if `code` is valid and newer than `last_step`, else None."""
    if not (isinstance(code, str) and len(code) == DIGITS and code.isascii() and code.isdigit()):
        return None
    key, step = _key(secret_b32), current_step(now)
    for candidate in range(step - WINDOW, step + WINDOW + 1):
        if last_step is not None and candidate <= last_step:
            continue  # already used (or older): replay
        if hmac.compare_digest(hotp(key, candidate), code):
            return candidate
    return None


def provisioning_uri(secret_b32: str, account: str) -> str:
    """otpauth:// URI that authenticator apps import (also what a QR code would encode)."""
    label = quote(f"{ISSUER}:{account}")
    query = urlencode(
        {
            "secret": secret_b32,
            "issuer": ISSUER,
            "algorithm": "SHA1",
            "digits": DIGITS,
            "period": STEP_SECONDS,
        }
    )
    return f"otpauth://totp/{label}?{query}"


# --- secrets at rest -----------------------------------------------------------------------


def encrypt_secret(secret_b32: str, key_hex: str, user_id: uuid.UUID) -> bytes:
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(bytes.fromhex(key_hex)).encrypt(nonce, secret_b32.encode(), user_id.bytes)


def decrypt_secret(blob: bytes, key_hex: str, user_id: uuid.UUID) -> str:
    nonce, ct = bytes(blob[:12]), bytes(blob[12:])
    return AESGCM(bytes.fromhex(key_hex)).decrypt(nonce, ct, user_id.bytes).decode()


# --- recovery codes ------------------------------------------------------------------------

RECOVERY_CODES = 8
_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i


def new_recovery_codes() -> list[str]:
    """8 single-use codes like 'k7wq-3hzp-x2m9': 12 characters from 31 symbols, about 59 bits each."""
    return [
        "-".join("".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3))
        for _ in range(RECOVERY_CODES)
    ]


def hash_recovery_code(code: str, key_hex: str) -> bytes:
    """HMAC-SHA256 keyed with GEOVAULT_MFA_KEY: a database leak alone gives nothing to brute-force."""
    return hmac.new(bytes.fromhex(key_hex), code.strip().lower().encode(), hashlib.sha256).digest()

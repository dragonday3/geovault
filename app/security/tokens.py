"""Access tokens (short-lived JWT) and refresh tokens (opaque, rotated, stored hashed).

Access token: HS256 JWT, 15 min, carries the user id and `amr` (authentication methods:
["pwd"] or ["pwd", "otp"] after MFA). Role is NOT in the token;
authorization reads it from the database on each request, so a demotion takes effect
immediately and a forged role claim is meaningless.

Refresh token: 256-bit random opaque string. Only its SHA-256 digest is stored.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt

ALGORITHM = "HS256"
ISSUER = "geovault"
AUDIENCE = "geovault-api"


class InvalidToken(Exception):
    pass


def create_access_token(user_id: uuid.UUID, secret: str, minutes: int, mfa: bool = False) -> str:
    now = datetime.now(UTC)
    claims = {
        "amr": ["pwd", "otp"] if mfa else ["pwd"],
        "sub": str(user_id),
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=minutes),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "typ": "access",
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_access_claims(token: str, secret: str) -> tuple[uuid.UUID, bool]:
    """Return (user id, whether this session passed MFA)."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],  # pinned: rejects alg=none and algorithm confusion
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "nbf", "sub", "iss", "aud"]},
        )
        if claims.get("typ") != "access":
            raise InvalidToken("wrong token type")
        return uuid.UUID(claims["sub"]), "otp" in (claims.get("amr") or [])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidToken(str(exc)) from None


# --- MFA ticket: proof that the password step passed, valid for one short MFA attempt window --

MFA_TICKET_MINUTES = 5


def create_mfa_ticket(user_id: uuid.UUID, secret: str) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "iat": now,
        "nbf": now,
        "exp": now + timedelta(minutes=MFA_TICKET_MINUTES),
        "iss": ISSUER,
        "aud": AUDIENCE,
        "typ": "mfa_ticket",
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, secret, algorithm=ALGORITHM)


def decode_mfa_ticket(token: str, secret: str) -> uuid.UUID:
    """A ticket is NOT an access token (typ differs both ways), so it cannot call the API."""
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[ALGORITHM],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "iat", "nbf", "sub", "iss", "aud"]},
        )
        if claims.get("typ") != "mfa_ticket":
            raise InvalidToken("wrong token type")
        return uuid.UUID(claims["sub"])
    except (jwt.PyJWTError, ValueError) as exc:
        raise InvalidToken(str(exc)) from None


def new_refresh_token() -> tuple[str, bytes]:
    """Return (raw token for the client cookie, SHA-256 digest for the database)."""
    raw = secrets.token_urlsafe(32)
    return raw, hash_refresh_token(raw)


def sha256_token(raw: str) -> bytes:
    """Digest for storing high-entropy bearer secrets (refresh tokens, share-link tokens).

    A plain SHA-256 is sufficient: the token is 256 bits of randomness, so there is nothing
    to brute-force (unlike passwords, which need a slow hash)."""
    return hashlib.sha256(raw.encode()).digest()


hash_refresh_token = sha256_token

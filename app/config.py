"""Runtime configuration, read from environment variables (never from code or Git).

Secure-by-default: the app refuses to start with a weak JWT secret or token lifetimes
beyond safe bounds, so a misconfiguration fails loudly instead of running insecurely.
"""

import ipaddress
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_WEAK_SECRETS = {"secret", "changeme", "change-me", "password", "jwt-secret", "geovault"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GEOVAULT_", extra="ignore")

    # SecretStr keeps the DSN (which embeds the DB password) out of reprs and logs.
    database_url: SecretStr
    # Owner-role DSN, used ONLY to run migrations at startup. Dev and production leave it unset:
    # there the one-shot `migrate` service runs them, so the API never holds the owner password
    # (R-15). The test suite sets it to migrate the throwaway test database.
    migration_database_url: SecretStr | None = None
    env: Literal["local", "production"] = "local"
    migrations_dir: Path = Path(__file__).resolve().parent.parent / "db" / "migrations"
    frontend_dir: Path = Path(__file__).resolve().parent.parent / "frontend"
    # Uploaded photos (server-generated file names only). A named volume in docker-compose.
    photo_dir: Path = Path("/data/photos")

    # HS256 signing key. 32+ chars of high-entropy random data (e.g. secrets.token_urlsafe(48)).
    jwt_secret: SecretStr
    # AES-256-GCM key for TOTP secrets at rest: 64 hex chars (openssl rand -hex 32). Separate from
    # the JWT secret on purpose: rotating the JWT secret (incident response) must not destroy MFA.
    mfa_key: SecretStr
    access_token_minutes: int = Field(default=15, ge=1, le=60)
    refresh_token_days: int = Field(default=14, ge=1, le=30)
    # Where privacy requests and complaints go (APP 1.4(e); DPDP s.8(9)). Empty = not configured.
    privacy_contact: str = Field(default="", max_length=200)
    # Reverse proxies whose X-Forwarded-For / X-Forwarded-Proto are believed (R-14), as
    # comma-separated IPs or CIDRs: in production, the Caddy container only. Empty (default) =
    # trust nobody, so a client cannot forge its address to dodge per-IP rate limits.
    trusted_proxies: str = ""

    @field_validator("trusted_proxies")
    @classmethod
    def _proxy_list(cls, v: str) -> str:
        entries = [e.strip() for e in v.split(",") if e.strip()]
        for e in entries:
            try:
                ipaddress.ip_network(e, strict=False)  # "*" and hostnames fail here, on purpose
            except ValueError:
                raise ValueError(f"GEOVAULT_TRUSTED_PROXIES: {e!r} is not an IP address or CIDR") from None
        return ",".join(entries)

    @field_validator("mfa_key")
    @classmethod
    def _mfa_key_32_bytes(cls, v: SecretStr) -> SecretStr:
        try:
            ok = len(bytes.fromhex(v.get_secret_value())) == 32
        except ValueError:
            ok = False
        if not ok:
            raise ValueError("GEOVAULT_MFA_KEY must be 64 hex characters (32 random bytes)")
        return v

    @field_validator("jwt_secret")
    @classmethod
    def _strong_secret(cls, v: SecretStr) -> SecretStr:
        s = v.get_secret_value()
        if len(s) < 32 or s.lower() in _WEAK_SECRETS or len(set(s)) < 12:
            raise ValueError("GEOVAULT_JWT_SECRET must be 32+ characters of random data")
        return v

    @property
    def docs_enabled(self) -> bool:
        # Interactive API docs are a recon gift; only expose them on a developer machine.
        return self.env == "local"


@lru_cache
def get_settings() -> Settings:
    return Settings()

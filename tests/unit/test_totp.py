"""TOTP primitives against RFC 6238, replay protection, and secret encryption."""

import base64
import hashlib
import uuid

import pytest
from cryptography.exceptions import InvalidTag

from app.security import totp

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()  # RFC 6238 Appendix B, SHA-1


@pytest.mark.parametrize(
    "unix_time, expected",  # RFC 6238 Appendix B (8 digits)
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1111111111, "14050471"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
        (20000000000, "65353130"),
    ],
)
def test_rfc6238_vectors(unix_time, expected):
    key = base64.b32decode(RFC_SECRET)
    assert totp.hotp(key, unix_time // 30, digits=8, digest=hashlib.sha1) == expected


def test_verify_accepts_current_and_adjacent_steps_only():
    t = 1_700_000_000
    step = totp.current_step(t)
    for delta in (-1, 0, 1):
        assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step + delta), None, now=t) == step + delta
    for delta in (-3, 2, 5):
        assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step + delta), None, now=t) is None


def test_verify_rejects_replay_of_used_or_older_steps():
    t = 1_700_000_000
    step = totp.current_step(t)
    code = totp.code_at(RFC_SECRET, step)
    assert totp.verify(RFC_SECRET, code, last_step=step, now=t) is None  # same step again
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step - 1), last_step=step, now=t) is None
    assert totp.verify(RFC_SECRET, totp.code_at(RFC_SECRET, step + 1), last_step=step, now=t) == step + 1


@pytest.mark.parametrize("bad", ["", "12345", "1234567", "abcdef", " 12345", None, "١٢٣٤٥٦"])
def test_verify_rejects_malformed_codes(bad):
    assert totp.verify(RFC_SECRET, bad, None) is None


def test_secret_encryption_roundtrip_and_binding_to_user():
    key = "11" * 32
    alice, bob = uuid.uuid4(), uuid.uuid4()
    secret = totp.new_secret()
    blob = totp.encrypt_secret(secret, key, alice)
    assert secret.encode() not in blob
    assert totp.decrypt_secret(blob, key, alice) == secret
    with pytest.raises(InvalidTag):  # copied onto another user's row: refuses to decrypt
        totp.decrypt_secret(blob, key, bob)
    with pytest.raises(InvalidTag):  # wrong key
        totp.decrypt_secret(blob, "22" * 32, alice)


def test_recovery_codes_are_distinct_and_high_entropy():
    codes = totp.new_recovery_codes()
    assert len(codes) == 8 and len(set(codes)) == 8
    assert all(len(c) == 14 and c.count("-") == 2 for c in codes)
    key = "33" * 32
    assert totp.hash_recovery_code(codes[0].upper() + " ", key) == totp.hash_recovery_code(codes[0], key)
    # Keyed: the same code under another key hashes differently (a DB leak alone is useless).
    assert totp.hash_recovery_code(codes[0], key) != totp.hash_recovery_code(codes[0], "44" * 32)


def test_provisioning_uri_carries_parameters():
    uri = totp.provisioning_uri("ABC", "someone@example.com")
    assert uri.startswith("otpauth://totp/GeoVault%3Asomeone%40example.com?")
    assert "secret=ABC" in uri and "issuer=GeoVault" in uri and "period=30" in uri

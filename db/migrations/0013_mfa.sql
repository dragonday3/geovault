-- Multi-factor authentication (TOTP), required for administrators (Essential Eight E1, risk R-16).
--  * mfa_secret: AES-256-GCM ciphertext of the TOTP secret (key GEOVAULT_MFA_KEY, user id as AAD).
--    Set during enrolment; mfa_enabled_at is set only once a code has been verified.
--  * mfa_last_step: last accepted TOTP time step; codes for that step or earlier are refused
--    (no replay of an intercepted code).
--  * refresh_tokens.mfa: whether the session passed MFA, so refreshed access tokens keep it.
ALTER TABLE users
    ADD COLUMN mfa_secret     bytea CHECK (octet_length(mfa_secret) BETWEEN 28 AND 256),
    ADD COLUMN mfa_enabled_at timestamptz,
    ADD COLUMN mfa_last_step  bigint,
    ADD CONSTRAINT users_mfa_enabled_needs_secret CHECK (mfa_enabled_at IS NULL OR mfa_secret IS NOT NULL);

ALTER TABLE refresh_tokens ADD COLUMN mfa boolean NOT NULL DEFAULT false;

-- Single-use recovery codes, stored as SHA-256 digests of high-entropy random codes.
CREATE TABLE mfa_recovery_codes (
    id         bigserial PRIMARY KEY,
    user_id    uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    code_hash  bytea NOT NULL UNIQUE CHECK (octet_length(code_hash) = 32),
    used_at    timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX mfa_recovery_codes_user_idx ON mfa_recovery_codes (user_id);

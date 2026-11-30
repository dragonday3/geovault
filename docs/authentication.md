# Authentication design

## Flow

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as PostgreSQL
  B->>A: POST /api/auth/login {email, password}
  A->>A: rate limit (per account + per IP)
  A->>D: SELECT user; Argon2id verify (dummy hash if no such user)
  A->>D: INSERT refresh_tokens(sha256(token), family_id, +14d); INSERT audit_log
  A-->>B: {access_token (15 min)} + Set-Cookie gv_refresh (HttpOnly) + __Host-gv_csrf
  Note over B: access token kept in JS memory only
  B->>A: GET /api/users/me (Authorization: Bearer ...)
  A->>D: user by id, not deleted (role read from DB, never from the token)
  B->>A: POST /api/auth/refresh (cookie + X-CSRF-Token)
  A->>D: SELECT ... FOR UPDATE by sha256(token)
  alt token already rotated (reuse)
    A->>D: revoke entire family; audit auth.refresh_reuse_detected
    A-->>B: 401 + cookies cleared
  else valid
    A->>D: revoke old, insert new (same family)
    A-->>B: new access token + rotated cookies
  end
```

## Controls

| Threat | Control | Verified by |
|---|---|---|
| Password cracking after a DB leak | Argon2id (RFC 9106 profile), unique salt per hash; DB `CHECK` refuses non-Argon2id values | `test_argon2id_hash_and_verify`, `test_user_password_must_be_argon2id` |
| Weak or breached passwords | 12–128 chars; 30,474 breached passwords (12+ chars) rejected (email-shaped entries removed from the list); repetitive and email-containing passwords rejected (NIST SP 800-63B: no composition rules) | `test_password_policy`, `test_password_must_not_contain_email` |
| Online guessing / credential stuffing | Failed logins limited to 5 per account and 20 per IP per 15 min; registrations 10 per IP per hour; `429` + `Retry-After` | `test_login_rate_limited_per_account`, `test_register_is_rate_limited_per_client` |
| User enumeration | Identical login failure for unknown email and wrong password; unknown email still runs an Argon2 verify (timing parity); registration returns the same `202` whether or not the email exists, and hashes the password either way | `test_login_failure_is_generic`, `test_unknown_email_still_runs_argon2`, `test_duplicate_registration_is_indistinguishable` |
| Mass assignment | `extra="forbid"` on every request model: `{"role": "admin"}` at registration → 422 | `test_register_rejects_extra_fields_mass_assignment` |
| JWT forgery / confusion | HS256 pinned (`alg=none` and algorithm switching rejected); 32+ char secret enforced at start-up; `exp`, `nbf`, `iat`, `iss`, `aud`, `sub` required; `typ=access` | `test_rejects_alg_none_token`, `test_rejects_invalid_claims_even_with_valid_signature`, `test_weak_jwt_secrets_refuse_to_start` |
| Privilege via token claims | The token carries only the user id. Role is read from the DB on every request, so a forged `role` claim does nothing and demotion is immediate | `test_role_claim_in_token_is_ignored` |
| Stolen refresh token | 256-bit opaque token, stored only as SHA-256; rotated on every use; reuse of a rotated token revokes the whole family | `test_refresh_tokens_are_stored_hashed`, `test_refresh_token_reuse_revokes_whole_family` |
| Deleted account still active | Access tokens re-check `deleted_at`; refresh fails for deleted users | `test_token_for_deleted_user_is_rejected` |
| Secrets in error responses | Custom 422 handler drops the submitted `input` (FastAPI echoes it by default, which would include a rejected password) | `test_password_policy` asserts the password is not in the response |
| Secrets in the audit trail | Audit rows hold only action, actor/target ids, IP, user agent. Attempted email addresses are not stored, because a password is often typed into the email field | `test_auth_events_are_audited_without_secrets` |

## Multi-factor authentication (TOTP)

Optional for everyone and **required for administrators** (Essential Eight E1; risk R-16).

```
password ok, MFA on --> 200 {mfa_required, mfa_ticket}   (no session, no cookies; ticket 5 min)
POST /api/auth/mfa {ticket, code} --> session (refresh token flagged mfa=true, access token amr=["pwd","otp"])
```

| Threat | Control | Verified by |
|---|---|---|
| Stolen password | Accounts with MFA get no session from the password alone, only a 5-minute ticket that is **not** an access token | `test_password_alone_gives_no_session_once_mfa_is_on` |
| Password-only session surviving MFA being turned on | Refreshing a password-only session of an account that now has MFA revokes the whole token family (closes the race between a refresh and enabling) | `test_password_only_session_dies_once_mfa_is_on` |
| Admin access with a password-only session | `require_admin` needs the account's MFA **and** an `otp` session claim. Sessions opened before MFA, and refreshed copies of them, are refused. | `test_admin_without_mfa_is_refused`, `test_admin_with_mfa_enabled_but_password_only_session_is_refused`, `test_refresh_never_upgrades_a_password_only_session` |
| Intercepted code replayed | A code is accepted only for a time step **after** the last accepted one (`users.mfa_last_step`) | `test_a_used_code_cannot_be_replayed`, `test_verify_rejects_replay_of_used_or_older_steps` |
| Guessing 6-digit codes | **Every** code check (sign-in, enable, disable) shares one per-account and per-IP budget (`mfa:<user id>`), like passwords; failures are audited | `test_mfa_attempts_are_rate_limited`, `test_disable_code_guessing_is_rate_limited`, `test_enable_code_guessing_is_rate_limited`, `test_wrong_code_rejected_and_audited` |
| Secret theft from a DB leak | TOTP secrets are encrypted with AES-256-GCM under `GEOVAULT_MFA_KEY` (separate from the JWT secret, so incident-time JWT rotation does not destroy MFA). The user id is associated data, so a secret copied to another row will not decrypt. | `test_secret_encryption_roundtrip_and_binding_to_user`, `test_enrolment_needs_password_and_a_valid_code` |
| Attacker binds their own authenticator with a stolen token | Setup needs the password; enabling needs a valid code; enabling revokes every existing session | `test_enrolment_needs_password_and_a_valid_code`, `test_enabling_revokes_existing_sessions` |
| Lost phone | 8 single-use recovery codes (about 59 bits each, stored as HMAC-SHA256 keyed with the MFA key, so a database leak alone is not enough to attack them); operator `app.manage reset-mfa <email>` after out-of-band identity checks, audited | `test_recovery_code_works_exactly_once`, `test_operator_reset_mfa` |
| Turning MFA off with a stolen session | Needs the password **and** a current or recovery code | `test_disable_needs_password_and_code` |

TOTP follows RFC 6238 (SHA-1, 6 digits, 30 s, ±1 step), checked against the RFC test vectors
(`tests/unit/test_totp.py`). **Limit:** TOTP is not phishing-resistant: a real-time phishing
proxy can relay a code. WebAuthn/passkeys would close that (future work).

**Accepted residual:** the 5-minute MFA ticket is not single-use. One correct password can be
followed by several sign-ins inside that window, but each one still needs a fresh valid code.
If `GEOVAULT_MFA_KEY` is lost or rotated, MFA users **cannot sign in** (fail closed): the
operator must run `reset-mfa` for each. Back the key up.

## Authorization

| Rule | Implementation | Verified by |
|---|---|---|
| Identity only from credentials | `get_current_user` (token + live DB row); self-service routes have no user id in path or body | `test_account_endpoints_require_authentication` |
| Property-level authz (API3) | `UserUpdateIn` accepts only `display_name` (`extra="forbid"`) | `test_update_rejects_protected_or_invalid_fields` |
| Function-level authz (API5) | `require_admin` on the admin **router**, so new routes inherit it; role read from DB; MFA-verified session required | `test_admin_routes_reject_ordinary_users`, `test_every_admin_route_is_protected` |
| No admin lock-out | admins cannot change their own role; the last admin cannot delete their account | `test_admin_cannot_change_own_role`, `test_last_admin_cannot_delete_account` |
| First admin | operator CLI `app.manage promote-admin` (needs server access), audited with a null actor | `test_bootstrap_promotion_is_audited` |
| Accountability | role changes, exports, deletions and audit-log viewing are audited | `test_role_change_takes_effect_immediately_and_is_audited`, `test_audit_view_filters_and_is_itself_audited` |

## Account deletion and export

- **Delete** (`DELETE /api/users/me`) requires re-entering the password, rate-limited like
  login, so a stolen access token alone cannot erase an account. In one transaction:
  - favourites, their shares and photos, shares received and refresh tokens are **deleted**;
  - the user row is **anonymised**: email becomes `deleted-<id>@invalid`, name becomes
    "Deleted user", the password hash becomes unusable, and `deleted_at` is set;
  - audit rows are **retained** as security evidence. They contain no name, email or content.
  The email address can be registered again immediately.
- **Export** (`GET /api/users/me/export`) returns profile, favourites with exact coordinates and
  notes (the user's own data), shares, photo metadata, sessions and the user's own activity.
  Secrets are excluded (password hash, token hashes), and so are other people's personal
  information: share recipients appear by display name only.

## Token storage: memory + HttpOnly cookie (decision)

| Option | XSS impact | CSRF exposure | Verdict |
|---|---|---|---|
| Both tokens in `localStorage` | Script can read and **exfiltrate** both; the attacker keeps access after the tab closes | none | Rejected |
| Both tokens in cookies (cookie session) | Script cannot read the tokens | **every** endpoint needs CSRF protection | Rejected: large CSRF surface |
| **Access token in memory, refresh token in HttpOnly cookie** | Script can use the access token while the page is open (max 15 min) but can never read the refresh token | only `/refresh` and `/logout` use the cookie, and both require a CSRF header | **Chosen** |

Cookie attributes:
- `gv_refresh`: `HttpOnly; Secure; SameSite=Strict; Path=/api/auth`. It is sent only to auth endpoints.
- `__Host-gv_csrf`: `Secure; SameSite=Strict; Path=/`. JS-readable on purpose. The `__Host-` prefix forbids a `Domain` attribute, so a sibling subdomain cannot plant it.

Refresh and logout require `X-CSRF-Token` to equal that cookie (double-submit, constant-time compare). Other sites cannot read the cookie, so they cannot forge the header.

Browsers treat `http://127.0.0.1` and `http://localhost` as secure contexts, so `Secure` cookies work in local development. In AWS the app is served over HTTPS.

## Residual risks (accepted, documented)

- **XSS can still act as the user** while the page is open, using the in-memory access token.
  Mitigations: `textContent`-only rendering, no inline script, and a strict CSP (milestone 9).
  Tokens are short-lived.
- **Concurrent refresh race.** Two tabs refreshing the same token at the same instant: the second one looks like reuse and logs the session out. This is the safe failure direction.
- **The rate limiter is per process.** It is correct for the single-worker deployment, and is noted in code with its upgrade path.
- **No email verification.** No mail service is in scope. Registration does not prove ownership of the address, but it also reveals nothing about whether an address is registered.

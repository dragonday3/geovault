# Personal information inventory and data flows

What personal information GeoVault holds, where, why, who can see it, and how long it is kept.
It is derived from the schema (`db/migrations/`) and the code paths cited in each row, so it
describes what the system does, not what it intends. It is the basis for the privacy impact
assessment (APP / DPDP) and the breach response plan.

**Sensitivity:**
- **High:** exact location, free-text notes and photos. Together they can reveal a home,
  workplace or routine.
- **Medium:** identity and contact data.
- **Low:** pseudonymous technical records.

Neither the Privacy Act's "sensitive information" categories nor the DPDP Act single out
location. It is treated as high here because of what it reveals.

## 1. Inventory

| # | Data element | Where | Category | Purpose | Who can see it | Retention |
|---|---|---|---|---|---|---|
| 1 | Email address | `users.email` | Identity / contact (medium) | Login; unique account key | The user (account and export); admins (users list). **Never** shown to share recipients. | Until account deletion, when it is replaced by `deleted-<uuid>@invalid` (`services/users.delete_account`) |
| 2 | Display name | `users.display_name` | Identity (medium) | How the user appears to people they share with | The user, admins, share recipients, link holders | Until deletion, when it is replaced by an anonymised name |
| 3 | Password | `users.password_hash` (Argon2id) | Credential | Authentication | Nobody: only a one-way hash is stored, and it is never exported | Until deletion, when it is replaced by `!deleted` |
| 4 | Role, created / last-login times | `users.role`, `created_at`, `last_login_at` | Account metadata (low) | Authorisation; account hygiene | The user, admins | Until deletion (`last_login_at` cleared); the anonymised row is removed 400 days after deletion |
| 4b | MFA: TOTP secret (encrypted, AES-256-GCM), last accepted step, recovery-code hashes | `users.mfa_secret`, `mfa_enabled_at`, `mfa_last_step`; `mfa_recovery_codes` | Credential (low; the secret is encrypted) | Second sign-in factor | Nobody: never exported or shown again after setup | Until MFA is turned off or the account is deleted (erased on deletion) |
| 4a | Consent record: notice version, consent time, 18+ confirmation time | `users.notice_version`, `consented_at`, `adult_confirmed_at` | Compliance evidence (low) | Proof of consent (DPDP s.6) and age declaration (s.9) | The user (export), admins | With the account row |
| 5 | **Exact location of a saved place** | `favourites.geom` | **Location (high)** | The core feature: the user's own place | **Owner only**. All other views get a grid-snapped point computed in SQL (`cloak_point`, migration 0007). | Until the user deletes the place or the account |
| 6 | Label | `favourites.label` | Free text (medium; may contain PI) | Naming a place | The owner. Share recipients and link holders **see it as written** (a documented residual risk). | As #5 |
| 7 | **Private note** | `favourites.note` | **Free text (high)** | The user's own notes | Owner only. Never selected in non-owner queries. | As #5 |
| 8 | Visibility and share precision | `favourites.visibility`, `share_precision_m` | Settings (low) | Sharing controls | Owner | As #5 |
| 9 | **Photo** | file on the photo volume (`storage_key` = random UUID) plus `photos` row | **Image (high)** | Attach a picture to a place | Owner, and recipients of a non-private place. **EXIF and GPS removed** by re-encoding (`services/photos`); the DB refuses rows without `exif_stripped`. | As #5; the file is removed with the row |
| 10 | Share with a user | `shares.shared_with_user_id` | Relationship (medium) | Who a place is shared with | The owner (recipient's display name only), the recipient | Until revoked or expired; **then deleted after 30 days** (retention job) |
| 11 | Share link | `shares.share_token_hash` (SHA-256 only), `expires_at` | Capability (medium) | Anyone-with-the-link access | Owner. The token itself is shown once and never stored. | Expiry ≤ 30 days; deleted 30 days after it ends |
| 12 | Refresh token | `refresh_tokens.token_hash` (SHA-256), `family_id`, times | Session (low) | Staying signed in; reuse detection | Nobody (hash only) | 14-day lifetime; **deleted 1 day after expiry**. Revoked-but-unexpired rows are kept for reuse detection. |
| 13 | Audit event | `audit_log.action`, `target_type`, `target_id`, `actor_id` | Security record (low) | Accountability, incident investigation | Admins (Register screen) | **400 days**, then deleted |
| 14 | IP address and browser user agent | `audit_log.ip`, `user_agent` | Network identifiers (medium) | Investigating abuse (failed logins, token reuse) | Admins | **365 days** (DPDP Rules r.6(1)(e)/r.8(3) one year; CERT-In 180 days), then set to NULL; the event itself is kept |
| 15 | Access log line (path without query string, status, duration, client IP, request ID) | stdout JSON (`app/observability.py`) | Technical (medium) | Operations, debugging | Operators with host access | Container log rotation (local). The deployed retention must be at least 1 year (DPDP Rules), held in India (CERT-In); C4 uses CloudWatch with 400 days in ap-south-1. Emails, tokens, share links and high-precision coordinates are redacted before writing. |
| 16 | Access token (JWT, 15 min) | **browser memory only** | Session (low) | API authorisation | The user's tab | Gone on reload or expiry; never written to disk |
| 17 | Cookies `gv_refresh` (HttpOnly, path `/api/auth`) and `__Host-gv_csrf` | Browser | Session (low) | Silent refresh; CSRF protection | Browser only (the refresh cookie is not readable by script) | 14 days, or until logout |
| 18 | Synthetic check-ins | `checkins_synthetic` | **Synthetic (none)** | The re-identification experiment (P3-5) | Operators | Not personal information: generated data with no link to real people |
| 19 | Public places | `places`, `place_sources` | Open data (none) | The public map | Everyone | Refreshed from source snapshots |

### Third parties that receive data from the user's browser

| Recipient | What they receive | When | Note |
|---|---|---|---|
| OpenStreetMap tile servers (`tile.openstreetmap.org`) | The user's IP address and the **map tiles being viewed**, which reveal the approximate area on screen | Every map view | Governed by the OSMF privacy policy. GeoVault sends no account data. A self-hosted or proxied tile source would remove this disclosure. |
| ISRO Bhuvan (`bhuvan-app1.nrsc.gov.in`) | The user's IP address when they **choose** to open Bhuvan | Only on click (link-out, Indian cities) | Coordinates are copied by the user, not sent automatically |

No analytics, advertising or third-party scripts are loaded (strict CSP; `frontend/index.html`).

## 2. Data flows

```mermaid
flowchart LR
  U((User's browser)) -- "email, password (TLS)" --> A[API]
  U -- "exact location, label, note, photo" --> A
  A -- "Argon2id hash" --> DB[(PostgreSQL)]
  A -- "exact geom, note (owner rows)" --> DB
  A -- "re-encoded photo, EXIF removed" --> P[(Photo volume)]
  A -- "event, actor id, IP, user agent" --> AL[(audit_log)]
  A -- "redacted JSON lines" --> LOG[[stdout logs]]
  DB -- "cloak_point(): grid-snapped point" --> A
  A -- "owner view: exact" --> U
  A -- "recipient / link view: cloaked, no note, no email" --> R((Share recipient))
  U -- "IP + viewed tiles" --> OSM[(OSM tile servers)]
  U -. "on click" .-> BH[(ISRO Bhuvan)]
  RJ[Retention job, daily] -- "delete / minimise" --> DB
  GS[GeoServer] -- "public_places view only" --> DB
```

Exact coordinates of private places never leave the database on a non-owner path: cloaking
happens inside SQL, and the non-owner response models have no field that could carry them
(`docs/privacy/location-precision.md`).

## 3. Rights the system already supports

| Right | How | Code |
|---|---|---|
| Access / portability (APP 12; DPDP s.11) | **Export my data**: a JSON file with profile, places (exact), notes, shares made and received, and photo metadata | `services/users.export_data`, `GET /api/users/me/export` |
| Correction (APP 13; DPDP s.12) | Edit display name, labels, notes, visibility | `PATCH /api/users/me`, `PATCH /api/favourites/{id}` |
| Erasure (APP 11.2; DPDP s.12) | **Delete my account** (password confirmed): places, notes, photos (files too), shares and sessions are erased; identity is anonymised; audit events are kept, de-identified | `services/users.delete_account` |
| Withdraw sharing | Revoke a key; make a place private, which disables every share at once | `services/sharing` |

## 4. Gaps carried into the PIA

- **Free-text labels** are shared as written, and could contain personal information.
- **OSM tiles** disclose the viewed area to a third party.
- **App-level access to the audit log:** closed 2026-12 (R-15). The API's role can only append
  and read audit rows. Shipping logs off the host (C4) adds a copy the host cannot touch.
- **Unconfirmed emails:** accounts are not email-verified, so someone could register an
  address they don't own. Low impact, because nothing is sent to that address.
- **Deployed log retention:** the one-year DPDP requirement and the in-India CERT-In
  requirement for the deployed instance depend on C4 log shipping.

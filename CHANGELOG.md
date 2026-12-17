# Changelog

All notable changes to GeoVault. Format: [Keep a Changelog](https://keepachangelog.com/).

## [Unreleased]

### Dependencies (2026-12-17)
- Merged Dependabot PRs:
  - #8: pandas 3.1.2, notebooks.
  - #10: PostGIS 16-3.6 → 16-3.7, still PostgreSQL 16 (16.16). All six image pins, including
    the backup services, moved together.
  - #11: cryptography 51.0.1, fastapi 0.165.2, psycopg 3.3.10, psycopg-pool 3.3.4,
    pydantic-settings 2.16.4, uvicorn 0.56.0, idna, opentelemetry-api.
- Checked: 421 tests and the CI restore drill pass. The dev database was backed up first, then
  `ALTER EXTENSION postgis UPDATE` (3.6.4 → 3.7.0) and `postgis_topology` (3.5.2 → 3.7.0).
- **Found by the restore drill on the dev database:** older PostGIS images installed
  `postgis_tiger_geocoder` automatically, and 16-3.7 no longer ships it. A backup of an older
  volume therefore failed to restore on the new image. CI did not catch this because its
  database is created fresh.
  - `ops/restore.sh` now skips extensions the target server does not have, with a warning,
    together with their configuration-table rows. GeoVault uses none of them; a missing
    extension it does need still fails loudly.
  - The dev drill now passes: 29,402 places, 28 users and 2 photos identical.

### Encrypted backups and a restore drill (R-18, 2026-12-05)
- `ops/backup.sh` writes `backups/geovault-<UTC>.tar.gpg`. It contains a custom-format
  `pg_dump`, a tar of the photos and a SHA-256 manifest, encrypted with GnuPG AES-256 under
  `GEOVAULT_BACKUP_PASSPHRASE` (20+ characters). The archive is written to a temporary name and
  then renamed. Archives older than 30 days are deleted, so erasure reaches the backups.
- `ops/restore.sh` decrypts, verifies every checksum, and restores ownership and grants as
  dumped. It refuses a database that already has tables (exit 3) and a non-empty photo folder,
  so it can never overwrite the live data.
- `ops/drill.sh` and `ops/check_restore.sh`: back up, restore into a scratch database, compare
  every table's row count and every photo's checksum, and check that the audit log is still
  append-only for the API role (R-15). Then they prove refusal of a wrong passphrase, a
  one-byte change and a restore over a non-empty database, and drop the scratch database.
- Compose `ops` profile services (`backup`, `drill`, `restore`) run as uid 10001: read-only
  root, no capabilities, photos mounted read-only for backups.
- CI runs the drill after the test suite.
- Mutation-checked: removing the non-empty guard, the photo restore or the expiry each fails
  the drill. The first version of the drill passed without the guard, because `pg_restore`
  also failed; it now requires the guard's own exit code.
- Dev drill on the live data: PASS. 29,402 places, 28 users, 2 photos identical, grants intact.
- R-18 is reduced from High to Medium and stays open for the off-host copy in C4.

### Real client addresses behind a reverse proxy (R-14, 2026-12-05)
- Drill 1 found that behind NAT or a proxy every client shares one address, which blinds
  per-IP rate limits and the audit log. Uvicorn trusted forwarded headers only from
  `127.0.0.1`, hard-coded in the Dockerfile. Caddy in another container would not have
  matched, and the setting was invisible to tests.
- Forwarded headers are now handled in the app. `GEOVAULT_TRUSTED_PROXIES` lists IPs or CIDRs
  and defaults to empty, meaning trust nobody. `*`, hostnames and invalid networks are refused
  at start-up. Uvicorn runs with `--no-proxy-headers`, so there is a single place that decides.
- The right-most address the proxy did not vouch for wins, so `X-Forwarded-For: <fake>, <real>`
  records the real one.
- Tests cover:
  - the header ignored by default;
  - a trusted proxy passing the real client address;
  - forged prefixes;
  - an untrusted peer sending the header;
  - two clients behind one proxy keeping separate registration limits;
  - invalid settings.
  Mutation-checked: no middleware, trust-all, and no validation each fail. R-14 is closed
  (register 7/10/9). C4 must set the Caddy
  container's address.

### Append-only audit log: separate owner and runtime roles (R-15, 2026-12-05)
- The API used to connect as `geovault_app`, the schema **owner**. An owner can always re-grant
  itself rights, drop triggers or delete rows, so a compromised API could erase its own audit
  trail. A plain `REVOKE` or a trigger would not have stopped this.
- New runtime role **`geovault_api`** (`db/init/25_api_role.sh`, grants in migration 0014):
  - data access only;
  - on `audit_log`, `INSERT` and `SELECT` only;
  - no access to `schema_migrations`.
- Default privileges give later tables the same data access. Retention reaches old audit rows
  only through `audit_retention()`, a `SECURITY DEFINER` function owned by `geovault_app`. It
  refuses periods below the 365-day floor, so a shorter period is blocked in the database too,
  not only in Python.
- Migrations now run in a one-shot **`migrate`** compose service with the owner credentials.
  The API starts only after it succeeds and never receives the owner password. `create_app`
  migrates only when `migration_database_url` is set (the test suite does this).
- The test suite now runs the app as `geovault_api`, so a missing grant fails CI. New
  `tests/integration/test_api_role.py` tries, as the API role:
  - `DELETE`, `UPDATE` and `TRUNCATE` on the audit log;
  - `DROP`, `ALTER` and `CREATE`;
  - a self-`GRANT`;
  - retention below the floor;
  - and runs the real purge.
- Mutation-checked: removing the `REVOKE` or weakening the floor fails the tests. 412 tests pass.
- Existing volumes: see the README, *Upgrading an existing database to the split roles*. Add
  `GEOVAULT_API_DB_PASSWORD` to `.env`.
- Risk register: R-15 closed (8 open, 10 accepted, 8 closed).

### Sharing warnings and a commit-ordering fix (2026-12-03)
- **R-26 (home + work to one person).** Issuing a user key now returns
  `recipient_also_holds`: the labels of the owner's other boxes that person can currently
  see. Revoked or expired keys and private boxes are excluded. A dialog names those boxes,
  explains why a pair is more identifying than either place alone, and offers a one-click
  revoke. Tested and mutation-checked.
- **R-02 (re-sharing at a finer precision).** Lowering a box's precision while keys are
  active now asks first. The dialog gives the number of keys, warns that holders see the
  smaller cell at once, and suggests a new box instead.
- R-02 and R-26 are now accepted risks: the owner is warned, then decides. Register: 9 open,
  10 accepted, 7 closed.
- **Bug fixed: writes were committed after the response was sent.** FastAPI's default
  `yield`-dependency scope runs teardown, here the pool commit, after the response goes out.
  A client acting on a 2xx at once could miss its own write. Examples:
  - logging in straight after registering got "Invalid email or password";
  - the key list fetched just after issuing a key did not show it.
  `Conn` now uses `Depends(get_conn, scope="function")`, which commits before responding. A
  raw-ASGI test checks from a second connection that the row is visible when the response
  starts; it fails without the fix. 396 tests pass.

### Dependencies (2026-12-02)
- Merged Dependabot #5: certifi 2026.11.20, httpx 0.29.0, packaging 26.4 (dev/test). 393 tests
  pass.
- **Rejected Dependabot #4.** The app Dockerfile pinned only a digest (`python@sha256:…`), so
  the "digest update" was actually **Python 3.12 → 3.15**, and Trivy failed it. The base image
  is now pinned by tag **and** digest (`python:3.12-slim@sha256:5b5fe805…`, the current 3.12
  security rebuild; Trivy clean), so future updates stay on 3.12.
- **Rejected Dependabot #2** (PostGIS 16 → 18). A PostgreSQL major upgrade cannot start on the
  existing data volume; it needs a planned dump and restore.
- `dependabot.yml` now ignores Python ≥ 3.13 and PostGIS ≥ 17, with the reasons above, so both
  kinds of upgrade are deliberate projects rather than weekly PRs.
- Dependabot then auto-closed #2 and #4 (the ignore rules apply) and proposed in-policy
  updates. Merged:
  - **#6 PostGIS 16-3.5 → 16-3.6**, still PostgreSQL 16;
  - **#7 uvicorn 0.55.0**.
- The PostGIS image moved to a newer OS (glibc 2.31 → 2.41). On the existing dev volume this
  needed `ALTER EXTENSION postgis UPDATE` (3.5.2 → 3.6.4), then `REINDEX` and
  `REFRESH COLLATION VERSION`, because text index ordering can change with glibc. The
  procedure is in the README under *Upgrading the database image*.
- The new PostgreSQL patch release checks privileges before read-only mode. The GeoServer-role
  test now asserts `transaction_read_only = on` directly and accepts either refusal for a write,
  which makes it stronger and version-independent. 393 tests pass at that commit (395 with the
  sharing warnings that follow).

### Security: multi-factor authentication, required for administrators (2026-11-30)
- **TOTP (RFC 6238)** on the standard library, checked against the RFC test vectors.
  - Secrets are encrypted with AES-256-GCM under a new required `GEOVAULT_MFA_KEY` (64 hex),
    with the user id as associated data. The key is separate from the JWT secret, so rotating
    that during an incident keeps MFA working.
  - Replay protection through `users.mfa_last_step`.
  - 8 single-use recovery codes, stored as SHA-256.
  - Migration 0013; new dependency `cryptography` (pinned).
- **Two-step sign-in:** with MFA on, the password returns only a 5-minute `mfa_ticket` (no
  session). `POST /api/auth/mfa` exchanges it, plus a code, for a session.
  - Attempts are rate-limited and audited (`auth.mfa_challenge`, `auth.mfa_failure`,
    `auth.mfa_recovery_used`).
  - Access tokens carry `amr`, and refresh tokens carry an `mfa` flag that rotation preserves
    and never upgrades.
- **Admins need an MFA-verified session**: `require_admin` checks the account's MFA and the
  session's `otp` claim.
- **Self-service:**
  - `GET /api/users/me/mfa`;
  - `POST /api/users/me/mfa/setup` (needs the password);
  - `POST /api/users/me/mfa/enable` (needs a valid code; revokes all sessions; returns the
    recovery codes once);
  - `DELETE /api/users/me/mfa` (needs the password and a code).
- **Operator recovery:** `app.manage reset-mfa <email>`, audited. Account deletion erases MFA
  material. The admin user list shows MFA status.
- **UI:** a two-step sign-in screen; Account → Two-step sign-in (setup key, otpauth link,
  recovery codes); the Register explains the requirement.
- Tests: 40 new. Seven key controls were mutation-checked: admin check, session `otp` claim,
  replay, session revocation on enable, single-use recovery codes, refresh never upgrading a
  session, and the password-only challenge. One mutation (refresh upgrade) first survived; a
  repeated-refresh test now catches it.
- Risk R-16 closed; Essential Eight E1 done. Limit: TOTP is not phishing-resistant; WebAuthn is
  the next step.
- **Fresh-eyes review fixes, before shipping:**
  - **(high)** Disabling MFA checked the code without an attempt limit. Someone with a stolen
    session and the password could guess codes indefinitely and switch MFA off. Every code
    check (sign-in, enable, disable) now shares one per-account limiter.
  - Enabling had the same gap against a pending secret. Fixed the same way.
  - A refresh racing an enable could leave a password-only token alive. Refreshing a
    password-only session of an MFA account now revokes its family.
  - Non-ASCII digits caused a 500; they are now a failed code.
  - A deleted account, or an undecryptable secret (wrong key), now fails closed with 401
    instead of 500.
  - Recovery codes are hashed with HMAC keyed by the MFA key, and their entropy is documented
    correctly (about 59 bits).
  - The setup race no longer returns a secret that was never stored.
  - A correct password clears its failure count, and `last_login_at` is set only when a
    session is issued.
  - Dead code removed.
  - Accepted residual: the 5-minute ticket is not single-use (each use still needs a fresh code).
  - 9 mutations, all caught; 393 tests.

### Data minimisation: breached-password list (2026-11-30)
- Removed 18 email-shaped entries (strings such as `name@yahoo.com` that people had used as
  passwords) from `app/security/common_passwords.txt`. The list ships in a public repository,
  and those strings could be real people's addresses. They add nothing to password checking.
  The list now has 30,474 entries.
- Test `tests/unit/test_password_list.py` keeps future refreshes free of them. Note: the
  entries remain in git history; history is not rewritten.

### Privacy P3-5: re-identification experiment (2026-11-30)
- `notebooks/reidentification.ipynb` (executed, with outputs), `notebooks/reid_lib.py`, and 8
  tests in a pinned container (`notebooks/Dockerfile`). Setup:
  - 200 synthetic users and 5,000 synthetic residents per city, placed around real OSM places
    used only as a density proxy, with 28 days of check-ins;
  - mechanisms: grid (GeoVault's `cloak_point`, reproduced exactly), planar Laplace with fresh
    or fixed noise (ε matched to the grid's mean error), and k-anonymity;
  - attacks: home and work inference, linkage with strong auxiliary data, population-wide
    home linkage, and single-release anonymity sets;
  - utility: mean error and 1 km "nearby" search overlap.
- Results (`docs/privacy/reidentification.md`):
  - fresh noise is averaged away, with homes recovered to 4–49 m and 72–87 % re-identified at
    1 km-equivalent noise, against 13–20 % for the 1 km grid; the grid matches fixed-noise
    Laplace;
  - 100 m allows 80–97 % home re-identification, against 20–44 % at 500 m, while the "nearby"
    overlap is 0.80.
- **Default share precision 100 m → 500 m** for API clients (schema and migration 0012). The UI
  already used 500 m.
- Risk register: R-01 is quantified; new R-26 (home + work shared with one person). The PIA
  and location-precision docs are updated.
- CI: a `notebook` job runs the experiment library tests. Dependabot now covers `notebooks/`.

### Privacy P3-4: Essential Eight and risk register (2026-11-29)
- `docs/privacy/essential-eight.md`: a self-assessment against the Essential Eight Maturity
  Model (November 2023), with each strategy mapped to what GeoVault actually runs.
  - Overall **Maturity Level 0** (no MFA, no backups, workstation unverified).
  - Strong on patching of the app's own components and on admin privilege restriction.
  - Adopted patch SLAs: 48 h for critical or exploited; 2 weeks for other fixable
    HIGH/CRITICAL.
  - Actions E1–E5.
- **CI runs daily** (02:17 UTC) as well as on push, so a newly published CVE in a pinned
  dependency or the base image fails CI without a new commit.
- `docs/privacy/risk-register.csv` + `.md`: 25 risks (11 open, 8 accepted, 6 closed) from the
  threat model, PIA, Drill 1, geovault-infra C1–C3, the cost estimate and Essential Eight.
  Likelihood × impact with inherent and residual ratings. A unit test keeps scores, ratings
  and required fields consistent.

### Privacy P3-3: breach and incident response (2026-11-29)
- `docs/privacy/breach-response.md`. It covers:
  - the clocks for CERT-In (6 h), DPDP r.7 (users and Board without delay; Board report in
    72 h) and NDB (assess in 30 days; OAIC and individuals as soon as practicable);
  - roles and six phases;
  - detection queries;
  - harm assessment for GeoVault's data;
  - six playbooks (leaked link, stolen session, credential stuffing, database exposure, admin
    compromise, cloud misconfiguration);
  - notification templates;
  - the incident log format (`incident-register.csv`, empty).
- Operator tooling, `app/services/incident.py`:
  - `app.manage security-report [--hours]` groups security-relevant audit events and lists
    the top failed-sign-in sources;
  - `revoke-sessions` and `revoke-shares` (`--email` or `--all`) contain an incident without
    deleting evidence;
  - each containment action is audited as `system.incident_*`.
- **Drill 1** on the local stack (leaked share link):
  - detected in about 1.8 s and contained in about 3.2 s of tool time; the link went from
    200 to 404;
  - finding: client addresses behind Docker NAT all appear as the gateway, so trusted proxy
    headers are needed for C4.
- Tests: 9 new (350 total). Mutation-checked: per-user revocation hitting everyone, per-owner
  share revocation hitting everyone, and unaudited containment are each caught.
- PIA action A6 closed.

### Privacy P3-2b: notice, consent and age declaration (2026-11-29)
- **Privacy notice** at `#/privacy` (APP 1/5; DPDP s.5, r.3), written in plain language. It
  covers:
  - who is responsible, what is collected and why, and who sees what (cloaking explained);
  - the OSM and Bhuvan disclosures;
  - where data is stored, with a retention table;
  - rights and how to withdraw consent;
  - adults only;
  - contact and complaints (OAIC, Data Protection Board);
  - versioning.
  It is linked from registration and the Hall.
- **Explicit consent** (DPDP s.6):
  - registration requires an unticked "I have read the privacy notice" box, tied to the
    *current* `NOTICE_VERSION`, and an **18+ declaration** (s.9);
  - both are stored (`users.notice_version`, `consented_at`, `adult_confirmed_at`; migration
    0011, with a DB check that the record is complete) and audited as `user.consent`;
  - accounts that accepted an older notice, or none, are sent to `#/consent` until they
    accept (`GET /api/users/me` returns `consent_current`; `POST /api/users/me/consent`);
  - the export includes the consent record.
- `GET /api/privacy-notice`: version and contact. The contact comes from
  `GEOVAULT_PRIVACY_CONTACT`, so no personal address is committed.
- The label field warns that it is shown as written to people you share with.
- A test keeps the notice view's version equal to the server's.
- Tests: 16 new (341 total). Mutation-checked: an unticked box accepted, any notice version
  accepted, under-18 accepted, and consent always current are each caught.

### Privacy P3-2: privacy impact assessment (2026-11-29)
- `docs/privacy/pia.md`: an OAIC-method PIA. It covers:
  - applicability (the Privacy Act small-business exemption; the DPDP Act and phased Rules;
    CERT-In);
  - analysis of all 13 APPs;
  - DPDP Act/Rules obligations with commencement dates;
  - an APP-vs-DPDP comparison;
  - the key risks;
  - an action plan (A1–A8).
  Rule text for DPDP Rules 1, 6, 7 and 8 was checked against a published reproduction.
- **Compliance fix found by the PIA:** DPDP Rules r.6(1)(e) and r.8(3) require logs and the
  associated personal data for **one year**. P3-1 nulled audit IP addresses at 180 days (the
  CERT-In minimum). The retention floor is now 365 days (`MIN_LOG_DAYS`). Tests were updated,
  and a mutation reverting to the CERT-In-only floor is caught.
- Open actions:
  - A1–A3 and A5 (privacy notice, consent record, 18+ declaration, contact and grievance
    route) are next, in P3-2b.
  - A6 (breach plan) is P3-3.
  - A4 (r.8(3) deletion record, legal advice) and A8 (processor terms, backups, log
    shipping) come before deployment or May 2027.

### Privacy P3-1: data inventory and retention (2026-11-29)
- `docs/privacy/pi-inventory.md`: every personal-information element, with its location,
  sensitivity, purpose, who can see it and its retention, all derived from the schema and code.
  It also covers:
  - a data-flow map;
  - third parties reached from the browser (OSM tiles reveal the viewed area; Bhuvan only on
    click);
  - rights already supported (export, correction, erasure);
  - gaps carried into the PIA.
- Retention job (PRIV-003): `app/services/retention.py`, run as `app.manage purge [--dry-run]`,
  in one transaction, with each run audited:
  - expired refresh tokens are deleted (revoked-but-unexpired ones are kept for reuse
    detection);
  - shares are deleted 30 days after they end;
  - audit IP and user agent are nulled after 180 days (the CERT-In minimum);
  - audit events are deleted after 400 days;
  - anonymised account rows are deleted after 400 days.
  `RetentionPolicy` refuses audit retention under 180 days.
- `docs/privacy/retention.md`: the policy, its reasons and scheduling.
- Tests: 11 new (324 total). Mutation-checked: deleting revoked tokens, dropping the 180-day
  floor, a committing dry run and keeping IPs are each caught.

### Data and map (2026-11-21)
- **Far more places: 29,402 (was 3,295).** The OSM extract now covers every bus stop, BRT and
  bus station, railway station, halt and tram stop, plus hospitals, clinics, police and fire
  stations, schools, colleges, places of worship, community centres, cinemas, stadiums and post
  offices. Melbourne gains an OSM extract alongside City of Melbourne data; points within 40 m of
  a same-category CoM place are skipped as duplicates.
- Categories: `Transport` split into `Rail, metro and tram` and `Bus and BRT`; added
  `Community centre` and `Post office`.
- **Map key:** eight category groups, each with its own colour and shape (colour-blind-validated
  palette; shapes separate the hue pairs that are too close). The chips are the key and filter.
  `category` may now be repeated on `/api/places` and `/api/places/near` (max 20).
- Unsearched place lists use a stable hash order, so a capped page is an even spatial sample.
- Known gap documented: OSM has only ~185 Ahmedabad bus/BRT stops (AMTS runs ~4,000), and no
  open AMTS stop dataset exists.

### Fixed
- Switching city froze the tab: `setRegion` iterated the live listener `Set` while the hall view
  unsubscribed and re-subscribed, so the loop never ended. It now iterates a snapshot.

### Docs (2026-11-21)
- `docs/project-guide.md`: what GeoVault is, a screen-by-screen tour, how it works, milestone
  status, skills and knowledge applied, 30-second interview explanations, cheat-sheet and glossary.
- Stale facts corrected after a docs-vs-code audit: README status (3,295 places, lab mode the only
  unbuilt milestone), Bhuvan link-out covers both Indian cities, Ahmedabad's projection in the
  location-precision doc, PRODUCT.md counts. The suite stands at 295 tests (M12 and M13).

### Added — Milestone 13: threat model and test plan (2026-11-21)
- `docs/threat-model.md`: assets, threat actors, data-flow diagram with nine trust boundaries,
  attack-surface inventory, STRIDE per element (API, browser, DB, GeoServer, photo store, logs,
  supply chain), abuse cases, OWASP API Top 10 (2023) coverage, residual risks and assumptions.
  Every control is mapped to an existing automated test (all references verified).
- `docs/test-plan.md`: scope and rules of engagement (localhost only, third parties excluded),
  environment, WSTG v4.2 methodology, 40+ test cases traced to the threat model with expected
  secure behaviour and the automated test, CVSS v3.1 scoring, finding template, exit criteria.

### Added — Milestone 12: GeoServer (2026-11-21)
- Opt-in `geoserver` compose profile: GeoServer 2.28.0 (digest-pinned) on 127.0.0.1:8080,
  mandatory admin password, demo data skipped, unprivileged Tomcat, `cap_drop: ALL` plus the minimum
  needed to drop privileges, `no-new-privileges`, CORS off.
- `geoserver_ro` database role (`db/init/30_geoserver_role.sh`, idempotent): SELECT on the
  `public_places` view only (migration `0010`), read-only transactions, statement timeout.
- `geoserver/bootstrap.py` (REST, idempotent): workspace, PostGIS store as `geoserver_ro`, one
  published layer, WFS service level BASIC (no transactions), WCS disabled.
- `geoserver/verify.py`: 16 checks, including default/anonymous credentials refused, only
  `public_places` advertised, private typeNames refused, WFS-T rejected, an admin-published
  `favourites` layer returning no data, and no LAN exposure. All pass.
- `tests/integration/test_geoserver_role.py` (12 tests, CI) and `docs/geoserver.md`.

### Added — Milestone 10: the full interface (2026-11-21)
- New visual world, the "safe-deposit hall": vault-green enamel rail and header, steel map, brass
  reserved for number plates, the primary action and focus, engraved condensed-caps plates,
  self-hosted Archivo (wght+wdth) and JetBrains Mono (OFL), and an authored SVG icon sprite.
- Vanilla-JS ES-module app with a hash router: Hall (search, category plates, nearby, Bhuvan
  link-out), sign-in and registration, My vault (numbered boxes, deposit by map click or from a
  public place), box detail (owner truth, the cloak lens, photo, keys, visibility, delete),
  Keys (shared with me), public share-link view, Account (profile, export, delete), and
  Register (admin users/roles and access register).
- `GET /api/favourites/{id}/cloak-preview` (owner only): the server-computed cell and point
  that recipients get at each precision, drawn by the cloak lens.
- Security: access token in memory only, silent refresh with CSRF header, share tokens in the URL
  fragment, textContent-only rendering, CSP-compatible (no inline code); CSP `img-src` gains
  `blob:` for photos fetched with auth.
- Static tests now cover every frontend module (DOM sinks, storage, import resolution, inline
  styles, font licences); 283 tests in total.
- `PRODUCT.md`, `DESIGN.md` and UI screenshots in `docs/images/`.

### Added — Ahmedabad region (2026-11-20)
- Migration `0009_region_ahmedabad` (UTM 43N cloaking CRS, city-zoom clamp) and an OpenStreetMap
  snapshot of 375 public places. Overpass selectors are shared across Indian cities.
- `GEOVAULT_OVERPASS_URL` lets the fetcher use another public Overpass instance when the default
  is overloaded; the manifest records the URL actually used.

### Added — Milestone 9: HTTP hardening and logging (2026-11-20)
- `SecurityHeaders` middleware: strict CSP, nosniff, X-Frame-Options, Referrer-Policy,
  Permissions-Policy, COOP/CORP, `no-store` on `/api/*`, HSTS in production; route-specific
  headers preserved; relaxed CSP only for local Swagger UI.
- `RequestContext` middleware: validated/generated `X-Request-ID`, redacting JSON access log
  without query strings, and a central generic 500 handler (details only in server logs).
- JSON logging for app and uvicorn with redaction of JWTs, bearer tokens, password/secret
  fields, emails, DSNs, share tokens and coordinates.
- Uvicorn runs with `--no-server-header --no-access-log`. CORS deliberately not enabled.
- 28 new tests (256 total).

### Added — Milestone 8: photos (2026-11-20)
- `POST/GET/DELETE /api/favourites/{id}/photo` (owner) and photo routes for valid share links
  and received shares; `has_photo` on owner and shared views.
- Sanitising pipeline (Pillow 13): content-based format detection (JPEG/PNG/WebP only), pixel
  limit before decode, orientation applied, pixels rebuilt into a fresh image so all metadata
  (EXIF incl. GPS, XMP, ICC, PNG text) is dropped, then re-encoded.
- `UploadGuard` ASGI middleware: 411 without Content-Length, 413 above 5 MB, before multipart
  parsing; received bytes counted.
- Random UUID storage keys with path-containment checks and atomic writes; files removed on
  replace, photo delete, favourite delete and account deletion. Photos volume owned by the
  unprivileged user; `/tmp` tmpfs size-capped.
- Migration `0008`: one photo per favourite. Safe delivery headers (nosniff, sandbox CSP, no-store).
- `docs/privacy/photo-handling.md`; 38 new tests (228 total).

### Added — Milestone 7: favourites and sharing (2026-11-20)
- Favourites CRUD (`/api/favourites`). Server-derived region; create from coordinates or a public
  place; exact location and private note returned only to the owner; per-user cap.
- Object-level authorization via one `get_owned_favourite` dependency: non-owners get the same
  404 as a missing id on every favourite and share route.
- Sharing with registered users (by email) or expiring links (1 h to 30 days). Link tokens are
  256-bit, shown once and stored as SHA-256. Revocation; share creation rate-limited per user.
- `GET /api/shared/{token}` (anonymous, `Referrer-Policy: no-referrer`), `GET /api/shared/with-me`,
  `GET /api/favourites/public`.
- Migration `0007_cloaking`: SQL `cloak_point()` snaps non-owner locations to the centre of a
  100/500/1000 m grid cell in each region's metric CRS (MGA 55 / UTM 43N). Shared views carry
  no note, email or linked place; making a favourite private disables its shares.
- `docs/privacy/location-precision.md`; 59 new tests (190 total).

### Added — Milestone 6: accounts and administration (2026-11-20)
- `PATCH /api/users/me` (display name only), `GET /api/users/me/export` (JSON download),
  `DELETE /api/users/me` (password re-entry, rate-limited; erase content, anonymise identity,
  retain audit evidence; last admin protected).
- `GET /api/admin/users`, `PATCH /api/admin/users/{id}/role`, `GET /api/admin/audit`, all behind a
  router-level `require_admin` that reads the role from the database; no self role change.
- Operator CLI `python -m app.manage promote-admin <email>` to bootstrap the first admin (audited).
- `Cache-Control: no-store` on all account and admin responses.
- 30 new tests (131 total); authorization and data-rights sections in `docs/authentication.md`.

### Added — Milestone 5: authentication (2026-11-20)
- Migrations `0004` (users, refresh_tokens, audit_log), `0005` (favourites, shares, photos with
  defensive constraints), `0006` (checkins_synthetic, synthetic data only).
- `POST /api/auth/register|login|refresh|logout`, `GET /api/users/me`.
- Argon2id hashing; password policy (12-128 chars, 30,492 breached passwords from SecLists (MIT),
  repetition and email checks); per-account and per-IP login rate limiting; registration rate limit.
- HS256 access tokens (15 min, pinned algorithm, required claims, role never in the token) and
  opaque refresh tokens stored as SHA-256, rotated on use, with family revocation on reuse.
- HttpOnly/Secure/SameSite=Strict refresh cookie scoped to `/api/auth`; `__Host-` CSRF cookie
  and `X-CSRF-Token` double-submit for refresh and logout.
- Audit events for every auth action, without secrets or attempted email addresses.
- 422 responses no longer echo submitted input (FastAPI's default would return a rejected password).
- Start-up refuses weak `GEOVAULT_JWT_SECRET` values and token lifetimes above safe caps.
- `docs/authentication.md`: flow, control-to-test mapping, token-storage decision, residual risks.
- 51 new tests (101 total).

### Added — Milestone 3: tests and CI (2026-11-20)
- 50 pytest tests against real PostGIS: API behaviour, input caps (API4), SQL-injection payloads,
  DB privileges/constraints/trigger/migrations, import integrity and pruning, adapter privacy
  exclusions, static frontend XSS/CSP/SRI guards, docs disabled in production.
- `compose.test.yml`: isolated test project (`geovault-test`) with an in-memory database;
  `tests/conftest.py` refuses any non-test database host.
- Dockerfile `test` stage (pytest never ships in the runtime image); `app/requirements-dev.txt`.
- GitHub Actions CI: ruff, tests, Gitleaks (full history), pip-audit, Trivy image + config scans;
  SHA-pinned actions, digest-pinned scanner images, read-only token.
- Pre-commit hooks: ruff, Gitleaks, private-key detection, YAML/JSON checks, file hygiene.

### Security
- Trivy found HIGH CVE-2026-85091 (zlib heap overflow) in the Debian base layer; the image now
  applies Debian security updates at build time (zlib1g 1.3.1-1+deb13u1). Image scan is clean.

### Added — Milestone 2: real open data (2026-11-20)
- Dataset catalogue `data/sources.py`: 5 City of Melbourne datasets (CC BY 4.0) and an
  OpenStreetMap Bengaluru extract (ODbL), each with an adapter into one shared category list.
- `data/fetch_sources.py`: one-time HTTPS snapshot download (stdlib only) with
  `data/raw/MANIFEST.json` recording licence, attribution, URL, fetch time and SHA-256.
- `data/import_sources.py`: offline import that verifies each snapshot hash, records provenance,
  upserts, prunes stale rows, and runs one transaction per source. Re-import is idempotent.
- Migration `0003_place_sources` and `GET /api/sources` for licence attribution.
- Map: viewport-based loading with cap notice, data-source attributions in the sidebar,
  Bhuvan 2D link-out and copy-coordinates for Bengaluru places, stale-response guard.
- `docs/data-sources.md`: provenance, exclusions, known gaps, refresh procedure, manual
  Indian-government data workflow, Bhuvan licence reasoning.

### Changed
- Hand-made sample rows replaced by ~2,900 real places (925 Melbourne, 1,995 Bengaluru).
  `data/samples/` is kept as a small test seed.
- Melbourne landmarks exclude offices, vacant land, industrial sites and private dwellings.
- `.gitattributes`: `data/raw/**` stored byte-exact so snapshot hashes survive Windows checkouts.

### Added — Milestone 1: starter (2026-11-20)
- Docker Compose stack: PostGIS 16-3.5 + FastAPI API (Python 3.12), images pinned by digest.
- Public places API: `/api/health`, `/api/categories`, `/api/places`, `/api/places/near`,
  `/api/places/{id}`, plus `/` (map UI) and `/docs` (local only).
- Numbered SQL migration runner (`app/migrate.py`) with advisory lock; migration `0001_places`
  (GIST indexes on geometry and geography, Victoria bounding-box check, `(source, source_id)` unique key).
- Least-privilege `geovault_app` database role created at DB initialisation.
- Idempotent GeoJSON loader with per-feature validation and rejection report.
- Leaflet map UI: search, category filters, nearby search, place details, responsive layout.
- Hardening: non-root container, read-only root FS, capabilities dropped, 127.0.0.1-only port
  binding, statement timeout, input caps, vendored Leaflet with SRI, `textContent`-only rendering.
- Ruff configuration including bandit (`S`) security rules.
- `GEOVAULT_API_PORT` to change the host port when 8000 is in use.

### Added — Multi-region support: Melbourne (AU) + Bengaluru (IN) (2026-11-20)
- Migration `0002_regions`: `regions` table (bounds, centre, zoom limits, projected CRS for
  cloaking), `places.region` foreign key, and a trigger enforcing that every place lies inside its
  region (replaces the Victoria-only check from `0001`, which is left unmodified).
- `GET /api/regions`; optional `region` filter on `/api/categories`, `/api/places`, `/api/places/near`.
- Loader requires `--region`; samples moved to `data/samples/{melbourne,bengaluru}.geojson`.
- Map UI region switcher; each region's view is clamped to city bounds at city zoom so national
  boundaries are never rendered.

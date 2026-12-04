# Data breach and incident response plan

How GeoVault detects, contains, assesses, notifies and learns from a security incident or
personal data breach. It covers three regimes with different clocks: Australia's Notifiable
Data Breaches (NDB) scheme, India's DPDP Rules 2025, and the CERT-In Directions 2022. It is the
answer to PIA action **A6** ([pia.md](pia.md)).

> **Not legal advice.** It is a self-assessed plan for a portfolio project. The law is
> paraphrased with sources (§10). Confirm current contact points and forms before relying on
> them in a real incident.

## 1. Clocks: what must happen by when

| Regime | Trigger | Deadline | To whom | Source |
|---|---|---|---|---|
| **CERT-In Directions** (28 April 2022) | Any incident of the 20 types in Annexure I (for example unauthorised access to systems or data, data breach, data leak, compromise of servers or applications), noticed or brought to notice | **Within 6 hours** of noticing | CERT-In (email, phone or web form as published on cert-in.org.in) | Directions under IT Act s.70B(6) |
| **DPDP Rules r.7(1)** | **Any** personal data breach. There is no harm threshold. | **Without delay** | **Each affected Data Principal**, through their account or a registered contact | DPDP Act s.8(6), Rules r.7 |
| **DPDP Rules r.7(2)(a)** | As above | **Without delay** | **Data Protection Board**: initial description | r.7(2)(a) |
| **DPDP Rules r.7(2)(b)** | As above | **Within 72 hours** of becoming aware (longer only if the Board allows it on written request) | **Board**: detailed report | r.7(2)(b) |
| **NDB scheme** (Privacy Act Part IIIC) | A **suspected** eligible data breach | Assess **within 30 calendar days**, expeditiously | — (internal assessment) | s.26WH |
| **NDB scheme** | An **eligible** data breach: unauthorised access, disclosure or loss **likely to result in serious harm**, not prevented by remedial action | **As soon as practicable** | OAIC (statement, via the online form), then the individuals at risk (or publish the statement if notifying them individually is impracticable) | s.26WK, s.26WL |

The NDB scheme binds APP entities, and GeoVault adopts it voluntarily (see the PIA on the
small-business exemption). DPDP r.7 commences around May 2027; GeoVault follows it now.

**The strictest clock wins.** For an incident involving Indian users' data, **CERT-In's
6 hours** comes first. The DPDP *without delay* notices to users and the Board run in parallel,
then the 72-hour report. The NDB 30-day assessment must not delay any of these.

## 2. Roles

| Role | Who | Responsibilities |
|---|---|---|
| Incident lead | The operator of the GeoVault instance | Runs this plan, decides, keeps the incident log |
| Privacy contact | `GEOVAULT_PRIVACY_CONTACT` (shown in the notice) | Receives reports from users; sends notifications |
| Technical responder | The operator (single-person project) | Detection, containment, evidence, recovery |
| Legal adviser | To be engaged for a real deployment | Notification decisions, wording, regulator contact |
| Hosting provider | AWS (when deployed, C4) | Provider-side logs; AWS Trust & Safety for abuse |

With one person in every role, **writing things down** matters most. The incident log (§8) is
the second pair of eyes.

## 3. The six phases

```mermaid
flowchart LR
  D[1 Detect and triage] --> C[2 Contain]
  C --> E[3 Preserve evidence]
  E --> A[4 Assess]
  A --> N[5 Notify]
  N --> R[6 Recover and review]
  A -. "CERT-In type?<br/>report within 6 h" .-> N
```

### 1. Detect and triage (first 30 minutes)

Signals:
- the **security report** (below);
- user reports to the privacy contact;
- `auth.refresh_reuse_detected` events (a stolen refresh token has been replayed);
- unusual `share.link_view` volume;
- CI or dependency alerts (Dependabot, Trivy, pip-audit) for an exploitable vulnerability;
- AWS budget or CloudTrail anomalies (C4).

```powershell
docker compose exec api sh -c 'exec $0 -m app.manage security-report --hours 24' python3
```

The report groups audit events into: credential attacks, stolen-session signs, privilege
changes, bulk data access, new access granted, destruction, and rejected uploads. It also
lists the top client addresses behind failed sign-ins.

**Triage questions.** Is personal data involved? Whose, and how many people? Is it ongoing?
Is it a CERT-In Annexure I type? Start the incident log and **note the time you became
aware**: every clock starts there.

### 2. Contain (stop the harm; minutes, not hours)

| Situation | Action | Command / step |
|---|---|---|
| One account's sessions are compromised | Revoke that account's sessions | `app.manage revoke-sessions --email <account>` |
| Widespread session theft | Revoke all sessions | `app.manage revoke-sessions --all` |
| Access tokens in attacker hands | Tokens last at most 15 minutes. To end them at once, **rotate `GEOVAULT_JWT_SECRET`** and restart the API (every user signs in again). | edit `.env`, then `docker compose up -d api` |
| Share links leaked | Revoke one owner's shares, or all | `app.manage revoke-shares --email <owner>` / `--all` |
| A place is exposed through its visibility | The owner (or an admin, by asking the owner) sets it to **Private**. Every share of it stops at once. | UI |
| An admin account is compromised | Revoke its sessions; revoke the role from another admin account | Register → Users |
| Active exploitation of an app flaw | Take the API offline; the public map goes down with it | `docker compose stop api` |
| GeoServer is involved | Stop it; it only ever had read access to public places | `docker compose stop geoserver` |

Every containment command writes an audit event (`system.incident_*`), so the response is
itself on the record. None of them delete anything.

### 3. Preserve evidence (before any clean-up)

```powershell
docker compose logs --no-color api > incident-<id>-api.log
docker compose exec -T db pg_dump -U postgres -d geovault -t audit_log -Fc > incident-<id>-audit.dump
```

Keep the evidence offline and encrypted. Record SHA-256 hashes in the incident log. The
retention job keeps audit events, with IP addresses, for a year (DPDP r.6(1)(e)). **Pause the
daily purge during an incident**, so nothing ages out mid-investigation.

### 4. Assess

1. **What data, whose, how many?** Use [pi-inventory.md](pi-inventory.md) to name every
   element involved.
2. **Harm** (§5). For the NDB scheme, decide whether serious harm is *likely* and whether the
   containment already prevented it. Under DPDP, notify regardless of harm.
3. **CERT-In:** is the incident one of the Annexure I types? If so, the 6-hour report is due.

### 5. Notify

Use the templates in §7.

| Audience | When | How |
|---|---|---|
| Affected users | DPDP: without delay; NDB: as soon as practicable once eligible | In-app notice and email to the registered address |
| Data Protection Board | Without delay, then 72 hours | The Board's digital office (it operates online) |
| CERT-In | Within 6 hours (Annexure I types) | The channel published on cert-in.org.in |
| OAIC | As soon as practicable (eligible breach) | The OAIC online notifiable data breach form |

### 6. Recover and review

- Fix the root cause and add a **regression test** (the project rule: every control has a
  test, and key controls are mutation-checked).
- Restore normal service and **resume the retention job**.
- Write the review within 2 weeks: timeline, what worked, what to change. Update this plan,
  the threat model and the risk register.

## 4. Detection queries (beyond the report)

```sql
-- A user's activity timeline (no secrets are ever stored in the audit log)
SELECT created_at, action, target_type, target_id, host(ip) AS ip
FROM audit_log WHERE actor_id = '<uuid>' ORDER BY created_at;

-- Which share links were viewed, and how often, in the last day
SELECT target_id AS share_id, count(*) FROM audit_log
WHERE action = 'share.link_view' AND created_at > now() - interval '1 day'
GROUP BY 1 ORDER BY 2 DESC;

-- Role changes (privilege escalation)
SELECT created_at, actor_id, action, target_id FROM audit_log
WHERE action LIKE 'admin.role_%' ORDER BY created_at DESC;
```

Logs carry a `request_id` that is returned to clients as `X-Request-ID`. A user-reported
error ID leads straight to the server log line. Logs are redacted: no tokens, passwords,
emails or precise coordinates.

## 5. Harm assessment for GeoVault's data

| Data element exposed | Likely harm | NDB: serious harm likely? | DPDP |
|---|---|---|---|
| **Exact locations** of private places, with or without labels or notes | Physical safety (stalking, burglary), revealing home, work, religion or health | **Yes, presume so** | Notify |
| Notes, photos | Embarrassment, revealing third parties, sensitive information | Likely | Notify |
| Email + display name only | Phishing, account targeting | Depends on volume and context; usually lower | Notify |
| Password hashes (Argon2id) | Offline cracking of weak passwords; mitigated by Argon2id cost and the breached-password check | Assess; recommend password changes | Notify |
| Refresh token hashes (SHA-256 of 256-bit random values) | Not reversible; low | Unlikely | Notify (personal data breach) |
| Cloaked share views | Already designed to be shareable; at most grid-cell precision | Unlikely | Assess whether it counts as a breach |
| Audit IP addresses | Linking activity to a network location | Usually lower | Notify |

## 6. Playbooks

**P1 — Share link leaked publicly.** Signals: a spike in `share.link_view` for one share;
a user report.
- Contain: `revoke-shares --email <owner>`, or the owner revokes that key.
- Assess: the viewer saw the label, display name and **a grid cell**, never the exact spot
  (by design). Usually not an eligible breach, but check the label for personal information.
- Notify the owner. *This is the drill in §9.*

**P2 — Stolen session (refresh-token reuse).** Signal: `auth.refresh_reuse_detected`. The
token family is already revoked automatically.
- Contain: `revoke-sessions --email <account>`.
- Assess: what the account accessed in the window (detection query 1).
- Notify the user, and recommend a password change and checking their places and shares.

**P3 — Account takeover (credential stuffing).** Signals: `auth.login_failure` bursts from
few addresses, `auth.login_rate_limited`, then a success.
- Contain: revoke the account's sessions; revoke shares created during the window.
- Assess the data accessed. Notify (DPDP always; NDB if locations were exposed).

**P4 — Database or backup exposure.** Signal: anything that suggests a database dump or a
volume left the host.
- Contain: rotate the database passwords and `GEOVAULT_JWT_SECRET`; revoke all sessions.
- Assess: the **entire user base and its exact locations**. Presume an eligible breach and a
  CERT-In Annexure I incident.
- Notify everyone, on every clock.

**P5 — Admin account compromise.** Signals: unexpected `admin.role_grant_admin`,
`admin.audit_view`.
- Contain: revoke sessions; remove the role (from another admin, or with SQL as the operator).
- Assess: admins see account lists and the audit log, but **not** exact locations or notes.

**P6 — Cloud storage misconfiguration (after C4).** Signal: the account S3 scan or Prowler
reports a public bucket.
- Contain: account-level Block Public Access blocks it (see geovault-infra exercise C3).
- Assess through S3 server access logs: was anything actually downloaded?

## 7. Notification templates

**To an affected user (DPDP r.7(1)(a)–(e); also covers the NDB individual notice):**

> Subject: Security incident affecting your GeoVault account
>
> On [date] we became aware that [what happened, in plain words], which affected your
> account between [start] and [end]. The information involved was [items]. As a result,
> [likely consequences for you]. We have [measures taken: e.g. revoked all share links and
> sessions, fixed the flaw]. To protect yourself, we recommend you [steps: change your
> password; review your places and shares; be cautious of emails claiming to be from
> GeoVault]. For questions, contact [privacy contact]. You may also complain to the Data
> Protection Board of India or the Office of the Australian Information Commissioner.

**To the Data Protection Board, initial (r.7(2)(a)):** a description of the breach, its
nature, extent, timing and location of occurrence, and the likely impact.

**To the Board within 72 hours (r.7(2)(b)):**
1. updated, detailed description;
2. broad facts, circumstances and reasons;
3. mitigation measures, taken or proposed;
4. findings about who caused it;
5. remedial measures to prevent recurrence;
6. a report on the notices given to affected users.

**To the OAIC (NDB statement, Privacy Act s.26WK(3)):**
1. the entity's identity and contact details;
2. a description of the breach;
3. the kinds of information concerned;
4. the steps individuals should take in response.

**To CERT-In:** the incident report format published by CERT-In, including the Annexure I
category, time of occurrence and detection, affected systems, and actions taken.

## 8. Incident log

One row per incident in `docs/privacy/incident-register.csv`. It is empty: there have been
no incidents. Fields:

`id, became_aware_at, detected_by, summary, data_elements, people_affected, cert_in_type,
cert_in_reported_at, dpdp_users_notified_at, dpb_initial_at, dpb_report_at, ndb_eligible,
oaic_notified_at, contained_at, root_cause, regression_test, review_link`

## 9. Drill 1: leaked share link (2026-11-29, local stack)

A technical drill on the local Docker stack, using a throwaway account (`drill-…@example.com`):

| Step | What happened | Result |
|---|---|---|
| Set-up | Drill account created (with consent); a shared box and a 24-hour link | — |
| Incident | The link was "leaked": 6 outside views. 3 failed password guesses against the account. | 6 × HTTP 200 |
| Detect | `security-report --hours 1` | `share.link_view=6`, `share.create_link=1`, `auth.login_failure=3`, with the source address. **~1.8 s.** |
| Contain | `revoke-shares --email <drill>`, then `revoke-sessions --email <drill>` | "Revoked 1." ×2. **~3.2 s** of tool time. |
| Verify | The leaked link was requested again | **HTTP 404** |

**Finding from the drill: all client addresses were the Docker bridge gateway (`172.21.0.1`).**
Behind Docker's NAT, or later a reverse proxy, per-IP detection and per-IP rate limits see a
single address. **Fixed 2026-12-05 (R-14):** the app believes `X-Forwarded-For` only from
`GEOVAULT_TRUSTED_PROXIES`, and tests prove the real client address reaches the audit log.
**Action for C4:** set it to the Caddy container's address. Without that, P3 (credential
stuffing) detection is blind in production.

**Not yet exercised:** the people side, meaning timed decisions and drafting notices against
the 6-hour, 72-hour and 30-day clocks. A tabletop is planned with a second participant before
any real deployment.

## 10. Sources

- CERT-In Directions under s.70B(6) of the IT Act, 2000, 28 April 2022 (in effect June 2022),
  and the CERT-In FAQs (Annexure I incident types).
  Summaries: [Khaitan & Co](https://khaitanco.com/thought-leaderships/Indian-Computer-Emergency-Response-Team-Direction-Paradigm-Shift-in-Cyber-Incident-Reporting),
  [Nishith Desai Associates](https://nishithdesai.com/research-and-articles/hotline/technology-law-analysis/cert-in-releases-faqs-explaining-the-direction-on-cybersecurity-6139).
  **Check the current reporting channel on cert-in.org.in.**
- DPDP Rules 2025, r.7 (text checked 2026-11-29 at [dpdpa.com](https://www.dpdpa.com/dpdparules/rule7.html));
  DPDP Act 2023, s.8(6).
- Privacy Act 1988 (Cth), Part IIIC (ss.26WE–26WL); OAIC,
  [Data breach preparation and response](https://www.oaic.gov.au/privacy/guidance-and-advice/data-breach-preparation-and-response/part-4-notifiable-data-breach-ndb-scheme)
  and the [quick reference guide](https://www.oaic.gov.au/privacy/notifiable-data-breaches/quick-reference-guide-for-responding-to-data-breaches).

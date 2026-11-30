# Essential Eight self-assessment

An assessment of GeoVault against the Australian Signals Directorate's **Essential Eight
Maturity Model (November 2023)**, the version still in force at the time of writing. (ASD
consulted on a successor "Essentials" series in mid-2026, but has not published one.)

> **Scope caveat.** The Essential Eight is written for Microsoft Windows-based,
> internet-connected networks. GeoVault is a Linux-container web application with a Windows
> development workstation, GitHub for source and CI, and (planned) AWS. Each strategy below is
> assessed against the parts of that estate it actually applies to; where it does not apply,
> that is said rather than scored. **Anything not evidenced here is "unverified", not
> "achieved".** This is a self-assessment, not an ASD- or IRAP-style assessment.

## Result

| # | Strategy | Applies to | Evidence-backed state | Indicative level |
|---|---|---|---|---|
| 1 | Application control | Containers; workstation | Containers: fixed, digest-pinned images, read-only root filesystem, non-root user. Workstation: **unverified**. | Containers: control in spirit. **Workstation: unverified, so ML0.** |
| 2 | Patch applications | App dependencies, images, CI actions | Pinned dependencies; Dependabot weekly; pip-audit and Trivy fail CI on fixable HIGH/CRITICAL; **daily scheduled scan (added in P3-4)**. Patch SLA defined below. | ML1–ML2 practices for the app's own components |
| 3 | Configure Microsoft Office macros | — | No Office in the system | **N/A** |
| 4 | User application hardening | Workstation browsers; the app's own browser hardening | App: strict CSP, no third-party scripts, no plugins, sandboxed photo delivery. Workstation browser settings: **unverified**. | App-side strong; **workstation unverified** |
| 5 | Restrict administrative privileges | App admins, database, CI, cloud | App admin role from the DB (not the token); first admin only via server CLI; role changes audited; last-admin protection. Least-privilege DB roles. CI token `contents: read`. AWS via OIDC with an approval-gated apply role and a permissions boundary. Containers drop capabilities. | **Strong**, beyond ML2 practices for the app and cloud |
| 6 | Patch operating systems | Container base OS; workstation; (EC2) | Base image security updates applied at build; Trivy scans OS packages daily. Workstation OS: **unverified**. EC2: not deployed; patching plan in C4. | Container OS ML1–ML2; **others unverified** |
| 7 | Multi-factor authentication | App users and admins; GitHub; AWS | **TOTP MFA required for administrators** (an MFA-verified session is enforced by `require_admin`) and optional for all users. Not phishing-resistant (TOTP). GitHub and AWS account MFA: **unverified** (operator to attest). | App: admin MFA in place; phishing-resistant MFA (WebAuthn) would be the next step. **Overall still limited by the unattested GitHub/AWS MFA.** |
| 8 | Regular backups | Database, photos | **No backups configured** (local demo). Retention-aligned backup plan in C4. | **ML0: gap** |

**Overall maturity: Level 0.** Under the model, an organisation reaches a level only when all
eight strategies meet it. Backups are not in place, operator MFA on GitHub and AWS is
unattested, and the workstation is unverified. App-level admin MFA was added after this
assessment (E1 done).
This is the honest baseline. It reflects a portfolio project without an operations team, not
weak application security. The strategies that matter most for a web app's own code (2, 5)
are strong.

## Patch service levels (adopted)

Aligned with the November 2023 model for internet-facing services:

| Vulnerability | Fix or mitigate within |
|---|---|
| Critical, or an exploit exists | **48 hours** |
| Other HIGH/CRITICAL that is fixable | 2 weeks |
| Everything else | Next scheduled dependency update (weekly Dependabot) |

**Evidence:** CI fails on fixable HIGH/CRITICAL findings, on every push and daily at 02:17 UTC
(`.github/workflows/ci.yml`, `schedule`). Dependabot PRs are reviewed and merged when green,
but **not** a major-version database upgrade without a migration plan (e.g. PostGIS 16 → 18
needs a dump and restore).

## Actions (also in the risk register)

| # | Action | Strategy | Priority |
|---|---|---|---|
| E1 | **TOTP MFA for administrators** first, then optional for all users (location data is sensitive). **Done** (2026-11-30). | 7 | Done |
| E2 | Operator attests **phishing-resistant MFA** on GitHub and AWS (root + Identity Center) | 7, 5 | High (before C4) |
| E3 | **Encrypted, tested backups** of PostgreSQL and photos: retention no longer than the retention policy, and a quarterly restore test. AWS Backup or a `pg_dump` to S3 in C4. | 8 | High (before C4) |
| E4 | EC2 OS patching: SSM Patch Manager (or `dnf-automatic`) on Amazon Linux 2023, in the 48-hour / 2-week windows | 6 | Medium (C4) |
| E5 | Workstation baseline attested by the operator: OS and browser auto-update; Smart App Control or application control; non-admin daily account; Defender on | 1, 4, 6 | Medium |

## Sources

- ASD, *Essential Eight Maturity Model* (November 2023) and
  [*Essential Eight maturity model changes*](https://www.cyber.gov.au/business-government/asds-cyber-security-frameworks/essential-eight/essential-eight-maturity-model-changes).
- Status of the successor framework: [iTnews, October 2026](https://www.itnews.com.au/news/asds-essential-eight-replacement-moves-away-from-maturity-ladder-629637?edate=20261015&eid=1).

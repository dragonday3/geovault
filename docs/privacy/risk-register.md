# Risk register

One list of every known security, privacy, compliance and availability risk, wherever it was
found: the threat model, the PIA, the incident drill, the cloud milestones and the Essential
Eight assessment. The data is **[risk-register.csv](risk-register.csv)**, which opens in any
spreadsheet. `tests/unit/test_risk_register.py` checks that it stays internally consistent.

## Method

- **Likelihood** (1–5): rare, unlikely, possible, likely, almost certain.
- **Impact** (1–5): negligible, minor, moderate, major, severe. For personal data, impact is
  judged by harm to the *people affected*, not to the project.
- **Score** = likelihood × impact. **Rating:** 1–4 Low, 5–9 Medium, 10–19 High, 20–25 Critical.
- **Inherent** is the score without the listed controls; **residual** is the score with them.
- **Status:** Open (treatment pending), Accepted (residual tolerated, with reason), Closed
  (fixed, with evidence).

## Summary (2026-12-03)

26 risks: **9 open, 10 accepted, 7 closed**. No Critical risks. The open High risks are:

| ID | Risk | Residual | Treatment | When |
|---|---|---|---|---|
| R-14 | Behind NAT or a proxy, all clients share one address, so per-IP limits and detection go blind (found in Drill 1) | 12 High | Trusted proxy headers, set to Caddy only, with a test | C4 |
| R-18 | No backups | 12 High | Encrypted, retention-aligned backups with restore tests | Before C4 |
| R-19 | EC2 OS patching not automated | 12 High | SSM Patch Manager in the 48 h / 2-week windows | C4 |
| R-17 | GitHub and AWS account MFA not attested | 10 High | Operator attestation | Before C4 |

R-01 (location cell membership) was quantified by the P3-5 re-identification study and
remains accepted with evidence. That study also added R-26 (home + work shared with one person). R-26 and R-02 (re-sharing
at a finer precision) now have in-app warnings and are accepted at Low/Medium residual:
the owner is told, then decides.

All four are **deployment readiness** items. They block C4 (going live on AWS), not the
local portfolio build. R-16 (app MFA) was closed on 2026-11-30: TOTP is required for
administrators.

The closed risks show controls that work: R-10, the log retention defect the PIA found and
fixed; R-22, the CI admin escalation caught in review; R-23, account-level Block Public
Access from the C3 exercise; R-24, local Terraform reaching real AWS.

## Keeping it current

- Add a row whenever a review, test, drill, incident or assessment finds something. Never
  delete rows; close them with a reference to the fix.
- Review the open risks at each milestone, and after any incident (see
  [breach-response.md](breach-response.md) §3, phase 6).

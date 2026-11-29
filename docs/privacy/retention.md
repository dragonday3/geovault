# Data retention

GeoVault keeps personal information only while it serves its purpose. A daily job enforces
this (`app/services/retention.py`):

```powershell
docker compose exec api sh -c 'exec $0 -m app.manage purge --dry-run' python3   # what would go
docker compose exec api sh -c 'exec $0 -m app.manage purge' python3             # do it
```

The whole purge runs in one database transaction, and each run writes a
`system.retention_purge` audit event with its counts (for example `rt=3,sh=1,am=12,ad=0,ac=0`).

## Policy

| Data | Kept | Then | Reason |
|---|---|---|---|
| Refresh tokens | 14-day lifetime, plus a 1-day grace period | **deleted** | A dead session token has no purpose. Revoked tokens that have **not expired** are kept, because replaying one is how token theft is detected (family revocation). |
| Shares (user or link) | while active | **deleted 30 days after expiry or revocation** | Owners can still see recently ended keys; after that the relationship record serves no purpose |
| Audit log: IP address, user agent | **365 days** | **set to NULL**; the event stays | DPDP Rules 2025 **r.6(1)(e)** and **r.8(3)** (in force about May 2027) require logs and the associated personal data for one year. CERT-In Directions (28 April 2022) require 180 days. The stricter rule applies. After that, who-was-where is not needed to explain what happened. |
| Audit log: event | **400 days** | **deleted** | Covers both legal minimums with a margin |
| Deleted accounts | anonymised **immediately** on deletion | the empty row is **deleted after 400 days** | The row only exists so audit events can still refer to an actor id |
| Places, notes, photos | until the **user** deletes them or the account | erased immediately (files too) | User-controlled; APP 11.2 and DPDP s.8(7) erasure on request |
| Live accounts | not touched | none | No inactivity deletion. The PIA found that DPDP r.8(1)'s time-based erasure applies only to the Third Schedule classes, and GeoVault is not one ([pia.md](pia.md) §5) |

**Guard rails in code:**
- `RetentionPolicy` **refuses** any audit retention shorter than 365 days, and any setting
  that would delete events before minimising them.
- **History:** P3-1 first minimised IP addresses at 180 days, the CERT-In minimum. The
  privacy impact assessment (P3-2, [pia.md](pia.md)) checked the notified DPDP Rules text and
  raised the minimum to 365 days.
- Tests: `tests/integration/test_retention.py`.
- Mutation-checked: each of these was introduced on purpose and was caught by a test:
  - deleting revoked tokens too;
  - dropping the legal retention floor;
  - a dry run that commits;
  - keeping IP addresses past the retention period.

## Scheduling

| Where | How |
|---|---|
| Local / Docker host | Daily host cron or a systemd timer running the command above |
| AWS (C4) | An SSM State Manager association or a systemd timer on the instance; its output goes to CloudWatch Logs |

## Not covered (yet)

- **Orphaned photo files:** files on disk with no database row (for example after a crash
  between the DB commit and the file write). Rows and files are deleted together in normal
  operation. A sweep is future work.
- **Backups:** none are configured locally. When backups exist (C4), their retention must
  not exceed this policy, or deleted data lives on in them.

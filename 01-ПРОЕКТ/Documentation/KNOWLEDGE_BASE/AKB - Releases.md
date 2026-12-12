---
tags:
  - auraloom
  - kb/releases
status: imported
imported: 2026-12-12
---

# Auraloom - Releases

## Current release line (as documented)

- App version in the 2026-12-08 docs: **`2026.12.10-rc5.13`** (`01-РџР РћР•РљРў/app/branding.py`).
- `main` = `origin/main` = `9fc19e4` (2026-11-14); the documented HEAD was far ahead (236 commits on 2026-12-08); `main` has not been merged into in recent work.
- No git tags (checked 2026-12-08).
- PR #1 has been open since 2026-11-16 with failing CI (per audit A, 2026-12-08).

## Delivered kit

- Shipped: `B:\Auraloom-Delivery\Auraloom-Test-2026.12.10-rc5.13-8c72368.zip` - 6 commits behind the documented HEAD, missing `03925e4` (latency optimization).
- Verified build copy: `B:\Auraloom-BuildWork\build\Auraloom-Test-2026.12.10-rc5.13-8c72368.zip`.
- Stage 5 delivery (2026-12-11): `B:\Auraloom-Stage5-3-Delivery\Stage5-3-Owner-2026-12-11\` with ONEDIR, docs and kit; integrity report in `_integrity-2026-12-11\DELIVERY_INTEGRITY_REPORT.md`.

## Release evidence chain

| Document | Role |
|---|---|
| `CHANGELOG.md` | Chronological confirmed changes with date and proof |
| `RC3_BUILD_REPORT.md` | Build report of RC3 |
| `AUDIT/AURALOOM_RC5_2_RELEASE_HANDOFF_2026-12-04.md` | RC5.2 handoff |
| `AUDIT/AURALOOM_RC5_3_RELEASE_HANDOFF_2026-12-04.md` | RC5.3 handoff |
| `AUDIT/AURALOOM_RC53_HARDENING_2026-12-04.md` | RC5.3 hardening |
| `AUDIT/AURALOOM_RC5_4_RELEASE_HANDOFF_2026-12-04.md` | RC5.4 handoff |
| `AUDIT/RC57_OWNER_MANUAL_TEST_PREPARATION_2026-12-06/` | RC5.7 manual-test preparation |
| `BETA_INSTALLER.md`, `QA_TEST_BUILD.md` | Installer and QA build material |
| `LEGAL/DISTRIBUTION_COMPLIANCE.md` | Distribution obligations |

## Release rules

- Do not publish, deploy or merge branches without an explicit owner request (`AGENTS.md`).
- A kit is produced only through `build_kit.py --bundle` and `build_retention.py`.
- Commercial release stays `BLOCKED` until the licence, voice-rights and XTTS issues in [[AKB - Known Issues]] are resolved.

## Related notes

[[AKB - Operations]] | [[AKB - Testing]] | [[AKB - Known Issues]] | [[AKB - Historical Notes]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/README.md`
- `01-РџР РћР•РљРў/Documentation/CHANGELOG.md`
- `01-РџР РћР•РљРў/Documentation/PROJECT_STATUS.md`
- `01-РџР РћР•РљРў/Documentation/RC3_BUILD_REPORT.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/` (RC handoffs)

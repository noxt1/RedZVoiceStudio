# Known Issues and Blockers — Auraloom

Source: Documentation/AUDIT/COMMERCIAL_BLOCKERS_RESOLUTION_2026-12-05/BLOCKERS_STATUS.md
Last verified: 2026-12-05 (Sprint 25 inventory)

## Status review (Sprint 25)
| Blocker | Status | Basis | Source | Verified date |
|---|---|---|---|---|
| Gate commercial-bundle FAIL (18 findings) | OPEN | Gate FAIL 3/4 confirmed by README/Git | Documentation/README.md, SPRINT_14_REPORT | 2026-12-05 |
| XTTS-v2 (CPML) | BLOCKED | CPML license, excluded from commercial payload | tools/release_policy.py, README | 2026-12-05 |
| Voice resources (18 WAV, 132 MP3, tts_ref) | UNVERIFIED | Rights not confirmed | README, SPRINT_19 | 2026-12-05 |
| XTTS fixture (outgoing_ru.wav) | BLOCKED | CPML | README | 2026-12-05 |
| ZONOS3/MOSS (CONDITIONAL) | UNVERIFIED | Conditions not evidenced | README | 2026-12-05 |
| scipy sobol (notice required) | UNVERIFIED | Joe & Kuo 3-clause BSD notice not added | README | 2026-12-05 |
| SentencePiece (notice required) | UNVERIFIED | Unicode License v3 notice not added | README | 2026-12-05 |
| Memory: Projects/ not in git | RESOLVED | Projects/Auraloom tracked in vault git (commit 1486b06, +2d028c6) | vault git status/log (2026-12-05) | 2026-12-05 |
| Memory: MCP not read-only | RESOLVED | --read-only added, version pinned to 2.4.2 (Sprint 25) | .agents/mcp.json, tools/list test | 2026-12-05 |
| Memory: CURRENT_STATE stale HEAD | RESOLVED | HEAD corrected: actual 34a488a (Sprint 25), historical Sprint 23 10ca72d | git rev-parse HEAD (2026-12-05) | 2026-12-05 |
| Memory: Sprint 23 missing in Obsidian | RESOLVED | Sprint 23 note added (Sprint 25) | Projects/Auraloom/SPRINTS/ | 2026-12-05 |
| Obsidian Sync scope for Projects/ | UNVERIFIED | Cannot verify programmatically | .obsidian config (no sync scope file) | 2026-12-05 |
| Independent backup of Projects/ | VERIFIED (physical) | B: on disk 1 (ADATA), vault on disk 0 (XPG); recovery test 6/6 byte-identical | PowerShell Get-Partition/Get-PhysicalDisk + cmp/sha256 (2026-12-05) | 2026-12-05 |
| Context recovery in new chat | NOT VERIFIED | Requires manual test in separate chat | Sprint 25 Test A | 2026-12-05 |
| Project isolation | NOT VERIFIED | Requires manual test in separate project | Sprint 25 Test B | 2026-12-05 |

## Gate Status: FAIL (3/4)
- apache-default: PASS
- xtts-gate: PASS
- commercial-profile: PASS
- commercial-bundle: FAIL (18 findings, 5 remaining)

## Remaining Blockers
1. XTTS-v2 (CPML) — BLOCKED
2. Voice resources (UNVERIFIED)
3. XTTS fixture (CPML)
4. ZONOS3/MOSS (CONDITIONAL, evidence collected)
5. scipy sobol (notice required)
6. SentencePiece (notice required)

## Hardware/E2E Testing
Not performed. E2E matrix prepared: E2E_READINESS_MATRIX.md.
---
tags:
  - auraloom
  - kb/operations
status: imported
imported: 2026-12-12
---

# Auraloom - Operations

## Builds and artifacts

- Retention policy (D-10): locally allowed are `CURRENT`, `PREVIOUS` and temporary `STAGING`; anything older than one previous generation is deleted (`BUILD_RETENTION.md`).
- `03-РўР•РЎРўРћР’Р«Р™-EXE/`, `04-РЎР‘РћР РљР-Р”Р›РЇ-РўР•РЎРўР•Р РћР’/`, `05-РљРћРњРџР›Р•РљРў-Р”Р›РЇ-РўР•РЎРўР•Р РћР’/` are finished artifacts, not working copies. Rotation only via `01-РџР РћР•РљРў/tools/build_retention.py`.
- Kit builds only via `python tools/build_kit.py --bundle <bundle>`; `--out`, `--no-rotate` and `--staging` were removed on purpose; dated version directories are forbidden; experiments use `--ephemeral` in system temp.
- Build logs at the repo root: `build-*.log`, `engine-gate-*.log`, `rc3_pack.log`, `tests-*.log`.

## Storage

| Item | State |
|---|---|
| Working project | 21.90 GiB (target 20-25 GiB) |
| Deleted in Stage 0 | 18 category-C objects, 51.42 GiB |
| Research store `B:\Auraloom-TTS-Research-2026-12-08` | kept, 82.1 GiB, SHA-256 manifest 289,849 files / 0 errors |
| Category D (owner decision pending) | `%TEMP%\badcache`, `%TEMP%\cur`, `%TEMP%\cur2`, `B:\Auraloom-Backup-2026-12-06`, `B:\Auraloom-Delivery` - not deleted |

Do not move models, builds or venvs into the vault; keep Markdown only.

## Install / update / diagnostics

- Installer and test-build material: `BETA_INSTALLER.md`, `QA_TEST_BUILD.md`, `RC3_BUILD_REPORT.md`.
- Runtime updater (Component Lifecycle): real engine update `COMMITTED` with health-fail rollback restoring 21,697 files; crash-window recovery idempotent; 12 kill scenarios PASS; known residual defects - orphan staged tree and stale registry after a kill at the switch point. Manual GUI Setup and cross-version update are `UNVERIFIED`.
- Diagnostics: `op_id`, `diag` events and a cleaned ZIP; engine stderr goes to `workspace/logs/live_engine_stderr.log`.
- Packaging stays ONEDIR because LGPLv3 Qt requires replaceable DLLs; GPLv3-only Qt modules are forbidden (`tools/qt_modules.py`).

## Memory/Obsidian operations (from the vault, 2026-12-05)

- Filesystem MCP pinned to `@modelcontextprotocol/server-filesystem@2.4.2` with `--read-only`, scoped to `Projects/Auraloom`.
- Vault git tracks `Projects/Auraloom` (commit `1486b06`), push disabled.
- Independent backup on B: verified byte-identical 6/6; context recovery and project isolation tests still `UNVERIFIED`.

## Related notes

[[AKB - Releases]] | [[AKB - Testing]] | [[AKB - Known Issues]] | [[AKB - Historical Notes]]

## Primary sources

- `01-РџР РћР•РљРў/Documentation/BUILD_RETENTION.md`, `BETA_INSTALLER.md`, `QA_TEST_BUILD.md`, `RC3_BUILD_REPORT.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/STORAGE_INVENTORY_FINAL.md`, `STORAGE_CLEANUP_FINAL.md`
- `01-РџР РћР•РљРў/Documentation/AUDIT/COMPONENT_LIFECYCLE_*_2026-12-07.md`
- `AGENTS.md` (repo root)

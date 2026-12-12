# RELEASE HISTORY

- **Date:** 2026-12-12. The detailed change log stays in `CHANGELOG.md` (98 entries); this file records
  the *release lineage*, the verified delivery records and the rollback points - not every commit.

## 1. Version lineage (from CHANGELOG + Git history)

| Period | Line |
|---|---|
| 2026-11-11 → 11-18 | early UI/prototype, first `main` commits |
| 2026-11-29 → 12-05 | RC reliability series (RC1-RC5.13), Sprint 10-25, commercial/licensing remediation |
| 2026-12-08/09 | Stage 2 voice-engine review, Stage 3 streaming engine (contracts, ACK, queues, IPC) |
| 2026-12-10 | Stage 3.1 research, Wave 1 A-D, Wave 2 contract alignment |
| 2026-12-10/11 | Stage 4 real-Zonos runtime, Stage 5 full pipeline, 5.1 stabilization, 5.2 memory, 5.3 owner findings |
| 2026-12-11 | owner acceptance, streaming real models, soak/ASR memory attribution |
| 2026-12-12 | Stage 6 engine integration, Stage 6.1 remediation, UI-Motion, UI Design System, UI Final, OpenCode skills/hooks, commercial compliance, Wave 1 consolidation |

Application version string: `2026.12.10-rc5.13` (`01-ПРОЕКТ/app/branding.py`). The UI Final did not
bump the version; a version bump is a separate release decision.

## 2. Logical versions on this machine (2026-12-12)

| Role | Ref | Content |
|---|---|---|
| Working | branch `integration/ui-final-2026-12-12` (HEAD) | UI Final + all merged Wave 1 / review / handoff work + consolidation commits |
| Pre-release / rollback | tag `prerel-stage6.1-2e292a8` (`2e292a8`) | Stage 6.1 + UI-Motion final integration report, known-good checkpoint |
| Untouchable baseline | `main` = `origin/main` = `9fc19e4` | 2026-11-14, not merged into, no push |

Rollback: `git switch -c rollback/<tag> <tag>` (or inspect detached), then use a compatible runtime
config. There is **no** weight rollback - models are re-downloadable (see `MODEL_STORAGE_POLICY.md`).

## 3. Delivery records kept (verified copies)

| Record | Path | Note |
|---|---|---|
| Stage 5.3 owner kit ZIP | `B:\Auraloom-Stage5-3-Delivery\Stage5-3-Owner-2026-12-11\Auraloom-Stage5-3-Owner-2026-12-11.zip` | SHA-256 verified `34c27cf5...`; extracted copies deleted |
| Stage 6 ONEDIR acceptance ZIP | `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\delivery\` | extracted `package\` deleted (rebuildable from `e1e1741`) |
| Owner delivery ONEDIR ZIP | `B:\Auraloom-Owner-Delivery-2026-12-11\Auraloom-ONEDIR-2026.12.10-rc5.13-0fe43fe.zip` | extracted dir deleted |
| Current tester kit | `01-ПРОЕКТ\05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ` `Auraloom-Current` + `Auraloom-Previous` | retention CURRENT + PREVIOUS |

Retention policy: CURRENT + PREVIOUS + STAGING only (`BUILD_RETENTION.md`). A transfer ZIP is not a
version slot. No new build was produced during consolidation (`AGENTS.md` §I.4).

## 4. Builds removed or kept during consolidation (2026-12-12)

Removed as duplicates/regenerable (details and sizes in `CLEANUP_REPORT.md`): extracted Stage 5.3 kit
and ONEDIR, owner-delivery test installs and ONEDIR, Stage 6/6.1 reconciliation packages, Preview
PyInstaller build, old app copy in `02-АРХИВ`.

Kept: `05-КОМПЛЕКТ` CURRENT+PREVIOUS, `03-ТЕСТОВЫЙ-EXE`, `dist` current build, Stage 5.1
`packaged_build_final` (accepted Stage 5.1 evidence), Stage 5.1 `packaged_build` (not byte-identical -
pending owner decision), delivery ZIPs above.

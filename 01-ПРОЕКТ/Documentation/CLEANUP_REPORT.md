# CLEANUP REPORT - 2026-12-12

Executed from the verified audit plan `B:\Auraloom-Knowledge-Audit-2026-12-12\CLEANUP_*`
(planning only, nothing was deleted by the audit itself) plus the owner model policy.
Every row below was executed only after its precondition; sizes are GiB (2^30).

## 1. Space before / after (measured)

| Disk | Free before cleanup | Free after cleanup | Delta |
|---|---|---|---|
| B: | 41.61 | **153.38** | **+111.77** |
| C: | 98.74 | **104.07** | **+5.33** |

B: numbers include the 13 removed Git worktrees and all deleted build/research/model copies.
C: gained from the old app copy in `02-АРХИВ`; the 33.5 GiB model store was moved C:→C: (no net change)
and its dedupe was partly offset by re-downloading the Whisper model (see §4).

## 2. Deleted (each after its check)

| ID | Path | GiB | Check before delete |
|---|---|---|---|
| SD-01 | `B:\Auraloom-Stage5-3-Delivery\Stage5-3-Owner-2026-12-11\kit` | 5.129 | ZIP SHA-256 matches `zip_report.json`, testzip clean |
| SD-02 | same folder `Auraloom-ONEDIR` | 0.285 | inside the same verified ZIP |
| SD-04 | `B:\Auraloom-Packaged-Verify-2026-12-11\dist-verify` | 0.367 | logs kept outside |
| SD-05 | `B:\Auraloom-Owner-Delivery-2026-12-11\verify\clean` | 0.285 | junction listed and removed with `rmdir` first (target was already gone after the rename) |
| SD-06 | `...\verify\appdata-update` | 0.285 | same |
| SD-07 | `B:\Auraloom-Owner-Delivery-2026-12-11\Auraloom-ONEDIR-...-0fe43fe` | 0.285 | ZIP verified to contain the payload |
| SD-09/10 | Stage3 temp trees | 0.001 | empty |
| SN-01 | `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\build` | 1.937 | logs/manifests/verify kept outside |
| SN-02 | `B:\Auraloom-Preview-UI-2026-12-12\workspace` | 0.394 | no process running |
| SN-03 | `B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12\build` | 0.093 | manifests kept |
| SN-04 | `B:\Auraloom-Stage6.1-UI-Motion-Final-ONEDIR-2026-12-12\build` | 0.093 | build/app exited |
| VD-06 | `B:\Auraloom-Stage5-Runtime-2026-12-11\models\opus-mt-ru-es` | 0.292 | 7/7 files SHA-256 equal to the store snapshot |
| VD-01/02 | `B:\Auraloom-TTS-Research-2026-12-08\env` + `uv-cache` | 29.51 unique (48.15 apparent) | pip freeze of all 5 venvs saved in `INVESTIGATIONS/TTS_RESEARCH_ENV_PINS_2026-12-12.txt`, research docs migrated |
| VD-04 | 9 `.incomplete` files in the research HF cache | 1.49 | partial downloads, no references |
| VD-08 | `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\package` | 5.290 | delivery ZIP + manifests kept; commit `e1e1741` in history |
| VD-09 | `B:\Auraloom-Stage6.1-ONEDIR-Remediation-2026-12-12\package` | 5.207 | manifests kept; commit `32786c1` in history |
| OD-01 | `B:\Auraloom-Backup-2026-12-06\04-models-hf` | 35.28 unique (86.51 apparent) | owner policy: upstream-reproducible, no weight rollback; user-data part of the backup untouched |
| - | `B:\Auraloom-TTS-Research-2026-12-08\models\hf` (second HF cache) | 23.94 unique | owner policy: one cache only; research docs/pins kept; models re-downloadable |
| - | `B:\Auraloom-Preview-UI-2026-12-12\build` | 0.442 | PyInstaller output, shots/logs kept |
| - | `C:\...\Auraloom\02-АРХИВ\Auraloom-previous` (old app copy) | 5.416 | Git history is the rollback; junctions already dangling |

Worktrees: 13 removed with `git worktree remove` (their branches are merged in HEAD).

## 3. Kept - and why

| Path | GiB | Reason |
|---|---|---|
| `B:\Auraloom-Stage5-3-Delivery\...zip` | 5.32 | verified release record |
| `B:\Auraloom-Stage6-ONEDIR-Acceptance-2026-12-12\delivery` | 5.13 | delivery record |
| `B:\Auraloom-Delivery` (tester kit) | 5.22 | delivered release record (owner decision) |
| `B:\Auraloom-Stage5.2-2026-12-11\dumps` | 3.01 | R-03 crash evidence - owner must accept the report first |
| `B:\Auraloom-Stage5.1-2026-12-11\packaged_build` + `_final` | 0.92 | not byte-identical (same count, 2,667 bytes differ) - owner decision |
| Stage6/6.1 `userdata` test profiles | 1.2 | may contain test audio - inspect/owner confirm |
| `B:\Auraloom-Wave1\artifacts`, `Auraloom-Stage6-Work` | 0.02 | small unique evidence |
| `B:\Auraloom-Backup-2026-12-06` (minus models) | 6.34 | rollback + user-data snapshot |
| `B:\Auraloom-PreUpdate-2026-12-06\user-data` | - | pre-update user data |
| `B:\Maya-models` | 90.39 | personal, outside Auraloom scope - untouched |
| `01-ПРОЕКТ\05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ` Current+Previous | 10.46 | retention policy |
| `03-ТЕСТОВЫЙ-EXE`, `dist`, Stage 5.1 final | ~1.2 | current/accepted build artifacts |

## 4. Deviations and corrections to the audit plan

- **VD-03 central HF blobs: NOT deleted.** The audit found "no snapshot references" by resolving one
  symlink hop. A full chain resolution (snapshot → repo blob → shared blob) found all 13 remaining
  central blobs referenced. Deleting them would have broken the research models. Corrected check
  recorded in `OPEN_ISSUES.md` I7.
- **Research HF cache removed** under the owner policy (one cache, reproducible upstream) - the audit
  kept it as "unique research", the owner policy supersedes it. Research Markdown and pins moved to
  `INVESTIGATIONS/TTS_RESEARCH_2026-12-08/`.
- **Backup model mirror removed** under the same policy (OD-01 was an owner decision; the owner
  clarified it on 2026-12-12).
- **SD-03 not executed:** `packaged_build` and `packaged_build_final` have the same 3,188 files but
  differ by 2,667 bytes total - not byte-identical, so the row's precondition fails.
- **One incident, detected and repaired:** the HF cache API removed a shared Whisper blob used by the
  active ASR snapshot. Detected immediately (`installed=False`), the model was re-downloaded from
  upstream at the pinned revision and verified. No other model was affected (ASR/TTS/MT re-checked).

## 5. Verification after cleanup

- `git worktree list` = 1; `git branch --no-merged HEAD` = 0; `git fsck` no errors.
- Model store: `python tools\model_store.py report` - one ACTIVE snapshot per model id.
- Policy check: see `tools/governance/check_project_policy.py` output in the final state.

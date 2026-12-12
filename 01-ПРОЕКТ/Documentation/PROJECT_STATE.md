# PROJECT STATE

- **Date:** 2026-12-12 (consolidation)
- **Canonical working directory:** `C:\Users\cyril\Downloads\123\Auraloom`
- **Branch:** `integration/ui-final-2026-12-12` (single working branch)
- **Rollback point:** Git tag `prerel-stage6.1-2e292a8` (commit `2e292a8`)
- **`main` = `origin/main`:** `9fc19e4` - untouched, never merged into, no push.
- Current HEAD is always `git log -1`; this file is not a SHA mirror.

## What is true now

| Area | State |
|---|---|
| UI | UI Final accepted by the owner (positive feedback); ONEDIR acceptance report exists |
| Working branch | one branch, all local branches merged into it and removed; one worktree |
| Models | one store: `Auraloom\.local\models` (`AURALOOM_MODEL_HOME`), 33.54 GiB, one copy per model id+revision |
| Knowledge base | `01-ПРОЕКТ/Documentation` is the Obsidian vault, read/written by OpenCode and tracked by Git |
| Governance | `AGENTS.md` constitution + 4 skills + `auraloom-governance` plugin + `check_project_policy.py` + `.githooks/pre-commit` |
| Commercial release | **BLOCKED** - licences/voice rights (see `COMMERCIAL_COMPLIANCE.md`) |
| Live audio route | **NOT ACCEPTED** - real hardware end-to-end not accepted by the owner |
| T7 (Zonos human listening) | **UNVERIFIED** |
| Model Manager | functionality exists; owner check **UNFINISHED** |

## Tests (evidence, 2026-12-12)

- Targeted suites on the merged branch: model manager/registry 64 OK (17 skipped - no PySide6 in the
  engine venv), model download/manager 55 OK, component runtime 26 OK.
- Full `unittest discover` in the engine venv: 1532 tests ran, 138 skipped, 13 failures + 82 errors -
  all attributable to the environment or pre-existing issues, not to consolidation: missing
  `PySide6` in the engine venv (import errors/skips) and two Windows process-barrier tests that fail
  identically at the pre-release tag `2e292a8` (verified by a detached checkout). A full-suite PASS
  needs the complete dev environment; it is **not claimed** here.
- `compileall` on `app`, `tools`, `tests`: PASS.

## Owner-visible state

Positives and open problems reported by the owner are recorded in
[UI_OWNER_FEEDBACK_2026-12-12.md](UI_OWNER_FEEDBACK_2026-12-12.md) and summarised in `ROADMAP.md`.
The next UI stage must not start before consolidation is closed.

## Disk

- B: free after cleanup: **153.38 GiB** (was 41.61 GiB at cleanup start).
- C: free after cleanup: **104.07 GiB** (was 98.74 GiB). The model store (33.54 GiB) lives on C:
  inside the project, so it counts as used space there.
- Backup reality: Git commits + the local tag protect against code mistakes, **not** against physical
  disk loss - there is no independent backup (owner policy, see `GIT_WORKFLOW.md` §6).

## Next steps

1. Owner review of the open issues (UI, audio route, T7, Model Manager, commercial).
2. Only then the next UI stage (Liquid Glass completion), on this single branch.
3. Independent re-review of fixed P1/P2 after the next UI stage.

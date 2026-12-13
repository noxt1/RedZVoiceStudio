# PROJECT STATE

- **Date:** 2026-12-12 (consolidation + UI remediation)
- **Canonical working directory:** `C:\Users\cyril\Downloads\123\Auraloom`
- **Branch:** `integration/ui-final-2026-12-12` (single working branch)
- **Rollback point:** Git tag `prerel-stage6.1-2e292a8` (commit `2e292a8`)
- **`main` = `origin/main`:** `9fc19e4` - untouched, never merged into, no push.
- Current HEAD is always `git log -1`; this file is not a SHA mirror.

## What is true now

| Area | State |
|---|---|
| UI | UI Final **reviewed** by the owner: improvements accepted (visuals, animations, interactive highlight) but **NOT accepted as final** - O1-O3 remain open. 2026-12-12 remediation on this branch: O3 fixed (one soft light, no competing rays), **O4/O5 fixed in code - owner verification pending** (independent review: 16/16 slider probes, 0 nav/profile failures), O1/O2 material implemented - **pending owner visual acceptance**. O6 owner check pending. Independent review delivered (O9, no P0/P1, 17 P2 remarks in `OPEN_ISSUES.md` as UI-P2-01…17); acceptance prep 2026-12-12 fixed text contrast, slider write coalescing, ambient restart and extended motion coverage |
| Working branch | one branch, all local branches merged into it and removed; one worktree |
| Models | one store: `Auraloom\.local\models` (`AURALOOM_MODEL_HOME`), 33.54 GiB, one copy per model id+revision |
| Knowledge base | `01-ПРОЕКТ/Documentation` is the Obsidian vault, read/written by OpenCode and tracked by Git |
| Governance | `AGENTS.md` constitution + 4 skills + `auraloom-governance` plugin + `check_project_policy.py` + `.githooks/pre-commit` |
| Commercial release | **BLOCKED** - licences/voice rights (see `COMMERCIAL_COMPLIANCE.md`) |
| Live audio route | **NOT ACCEPTED** - real hardware end-to-end not accepted by the owner |
| T7 (Zonos human listening) | **UNVERIFIED** |
| Model Manager | functionality exists; 2026-12-12 checklist + QML tests delivered (store/revision shown, action bindings fixed); owner check **PENDING** |
| Startup / frozen EXE | **Owner retest failed on r3** (dark-blue veil with the big circle). Measured root cause 2026-12-13: the D3D11 vblank thread never signals here, so no frame is presented; earlier "main UI" screenshots were forced by `PrintWindow`. Fix `6f51139`: `QT_D3D_NO_VBLANK_THREAD=1` on Windows. Verified on the r4 EXE in session 1: continuous frames, screen matches the window. **2026-12-13 Testing System:** r4 and the current test build both 41 PASS / 3 BLOCKED / 0 FAIL; render loop `RENDERING` on two launches, veil normal, 7/7 pages, Engine READY - see `REPORTS/TESTING_SYSTEM_2026-12-13.md`. **Owner retest pending.** |

## Tests (evidence, 2026-12-12 / 2026-12-13)

- Testing System (2026-12-13): full suite **1645 tests, OK, 8 skipped**, 84,7 s
  after adding the render-loop regression (27 cases + R3 fixture); real EXE
  profile on r4 and the current test build: **41 PASS / 3 BLOCKED / 0 FAIL**
  each; Engine ASR->MT->TTS with repository test data **PASS**. See
  `REPORTS/TESTING_SYSTEM_2026-12-13.md` and `TESTING_STANDARD.md`.
- UI acceptance prep (2026-12-12, after `f8a64e0`): QML interaction suite **30 OK** (was 24):
  + `MotionCoverageCase` 5 tests (7 tabs × Full/Balanced/Reduced/Off, pixel movement, live
  indicator, restart after mode round-trip) and `test_release_commits_settings_once`.
  Settings persistence **3 OK** (`tests/test_ui_settings_persistence.py`): 151 writes per full
  drag on the old path vs 0 during + 1 on release now. Contrast audit
  (`tests/ui_contrast_audit.py`): **PASS**, 37/37 pairs ≥ 4.5:1 (`textMuted` min 5.05,
  `textFaint` min 4.54). Offscreen render matrix **168/168 frames PASS** - 1366x768 +
  1920x1080 × 100/125/150/200 % × Full/Reduced/Off × 7 tabs. Full `unittest discover`:
  **1623 tests, OK, 7 skipped**, 92 s. `qmllint`: 54 files, 0 errors, 819 warnings
  (all pre-existing categories). `compileall`: PASS.
- UI remediation (this branch, 2026-12-12): `tests/test_qml_interactions.py` **24 OK** - real QTest
  mouse/keyboard input on QQuickWindow for O4 (hover/move without press, press/drag/release, drag
  outside, disabled, keyboard, repeated) and O5 (active-tab re-click, rapid switching, combo binding,
  idempotent profile), O3 (rays/one light/honest status/Full-Balanced-Reduced-Off), O6 (store/revision,
  error+Retry, no re-download, progress, cancel/retry with a stubbed command channel, real store path).
- Offscreen render matrix 2026-12-12: **126/126 frames** at 100/125/150/200 % scale, 3 sizes
  (1366x768, 1600x900, 1920x1080), Full/Reduced/Off, all seven tabs - non-blank check PASS.
- `qmllint` whole QML tree: **0 errors**, 815 warnings (no new category).
- Targeted suites on the merged branch: model manager/registry 64 OK (17 skipped - no PySide6 in the
  engine venv), model download/manager 55 OK, component runtime 26 OK.
- Full `unittest discover` in the engine venv: 1532 tests ran, 138 skipped, 13 failures + 82 errors -
  all attributable to the environment or pre-existing issues, not to consolidation: missing
  `PySide6` in the engine venv (import errors/skips) and two Windows process-barrier tests that fail
  identically at the pre-release tag `2e292a8` (verified by a detached checkout).
- Full `unittest discover` in the **dev interpreter with PySide6** (2026-12-12, after the UI
  remediation): **1620 tests, OK, 6 skipped, 90.7 s**. The QML interaction classes skip in a
  single-process run when an earlier test already created a non-GUI `QCoreApplication`; they run
  separately (`tests.test_qml_interactions`: 24 OK).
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

1. **Owner visual acceptance** of the 2026-12-12 remediation (O1-O3) and **owner verification** of O4/O5 - automated tests cannot replace it.
2. Independent re-review of O4/O5 and the Liquid Glass/O3 changes (O9) - the report is delivered (`f8a64e0`); the owner may close it.
3. Owner check of the Model Manager checklist (O6).
4. UI P2 backlog UI-P2-01…17 in `OPEN_ISSUES.md` (the ones marked FIXED IN CODE need owner confirmation).
5. Real-hardware audio route (O7) and T7 human listening (O8).
6. Commercial licensing decisions remain blocked outside the UI work.

## Liquid Glass prototype (2026-12-13)

GlassSurface + GlassBackdropSource (qml/Auraloom) и изолированный
LiquidGlassLab (python app/qtapp/glass_lab.py, не в пользовательской
навигации): настоящий захват сцены, локальное размытие в шейдере, тонировка по
фону, кромка/блик/тёмный контур/тень/умеренное преломление, состояния
hover/press/focus, режимы Full/Balanced/Reduced/Off, 100/200 %.
	ests/qml_glass_lab_shots.py PASS на обоих масштабах. Визуальная приёмка
владельца - **PENDING** (O1/O2 не закрыты автоматическими метриками).
Подробности: REPORTS/LIQUID_GLASS_LAB_2026-12-13.md, AD-19.

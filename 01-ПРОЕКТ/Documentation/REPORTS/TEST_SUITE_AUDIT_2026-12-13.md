# Test suite audit - 2026-12-13

- **Repository:** `C:\Users\cyril\Downloads\123\Auraloom`
- **Branch / HEAD:** `integration/ui-final-2026-12-12` / `251d2d5`
- **Baseline run:** `python tools/run_test_suite.py`, `QT_QPA_PLATFORM=offscreen`,
  dev interpreter `C:\Python314` (3.14.7, PySide6 6.12.0):
  **1623 tests executed, OK, 7 skipped, 86.5 s.**
- **Inventory:** 138 test modules (+ `tests/streaming` 18 modules,
  `tests/runtime` harness scripts, `tests/qml` probe, `tests/fakes` 3 helpers).
  1651 test cases are loaded; the difference to 1623 is class-level skips
  counted once by unittest.
- The suite is **not** cut for statistics. Nothing was deleted.

## 1. Counts by category

Classification by module purpose (name + docstring); one category per case.

| Category | Cases | Share | What it protects |
|---|---:|---:|---|
| Runtime - engine/audio/playback/IPC | 854 | 52 % | queues, ACK, latency, capture, TTS/MT/ASR chain, streaming engine, component runtime |
| Unit / contract / storage | 318 | 19 % | protocol, gate, retention, history, paths, models, installer helpers |
| Security / privacy / licensing | 117 | 7 % | diagnostics allow-list, edition policy, XTTS gate, signature, adversarial gate |
| EXE / packaging / build | 108 | 7 % | spec content, delivery, kit reuse, retention, preflight |
| Regression | 98 | 6 % | cr5/rc5.3/rc3 regressions, long utterances, underrun, bridge/IPC failures |
| GUI / QML (in-process) | 88 | 5 % | QML interactions, UI policy, motion settings, sound, incoming Qt |
| Installer / update | 63 | 4 % | setup services, lifecycle, shortcuts, update journal |
| Performance / hardware | 5 | <1 % | denoise bench, hardware profiles |

Also outside unittest: 9 `qml_*` visual scripts (`grabWindow` frame strips,
glass lab shots, motion frames, perf) and `ui_contrast_audit.py`.

## 2. Risk assessment for the significant groups

- **Streaming engine (238 cases in `streaming/` + `test_streaming.py`)** -
  prevents crashes and silent drops in the audio streaming path; tests real
  contracts with fake backends (`tests/fakes`).  Risk of false confidence:
  medium - a fake backend is not a real TTS model, but the contract is the
  unit under test and model-backed runs exist separately.
- **Playback/ACK (126 cases: ack, metrics, publication, retention,
  teardown)** - prevents dropped or duplicated audio; module docstrings show
  distinct behaviours (R-05, D-RT-2/3), no proven duplication.
- **Model manager/download (97 cases in 6 modules)** - prevents corrupt
  downloads and clobbered stores; states/offline/resume are distinct aspects,
  not duplicates.
- **Incoming capture (29 cases)** - the most mocked module (Tk widgets are
  `MagicMock`).  It verifies wiring, not real devices: it can pass while real
  capture is broken.  Kept (logic is covered), limitation recorded.
- **QML interactions (30 cases)** - real `QTest` mouse/keyboard on a real
  `QQuickWindow`, but **offscreen** and `grabWindow`-based where images are
  used.  It cannot prove the on-screen render loop or the frozen EXE.
- **Security/privacy (117 cases)** - the diagnostics allow-list test is the
  reason raw user text is not shipped today.  High value.
- **Installer (63 cases)** - logic-level with temp dirs; the real Setup.exe is
  covered by `tools/kit_smoke.py`, the cross-version update remains manual.

## 3. False-confidence findings (with evidence)

| Finding | Evidence | Severity |
|---|---|---|
| **No automated test covers startup, the startup veil, `frameSwapped` or the render loop.** This is exactly the R3 failure class. | `grep` for `startup|veil|frameSwapped` over `tests/` matches only unrelated lines (`test_hotkeys_pref.startup`, `startupNotice`). | High - addressed in this change: `tests/test_render_loop_regression.py` (real Qt loop + captured R3 evidence) and `tools/testing/gui_runner.py` |
| GUI tests are offscreen and can pass while the real window never repaints. | `tests/test_qml_interactions.py` sets `QT_QPA_PLATFORM=offscreen`; `qml_motion_frames.py` uses `grabWindow()` which forces a render. | High - the EXE runner now separates real desktop capture from forced capture |
| Screenshot tools used as UI proof are PrintWindow-based. | `tools/shot.py`, `tools/switch_tab.py`, `tools/click_voice_all.py` call `PrintWindow(..., 2)`. | High - R3 was hidden by this; new captures are labelled `FORCED_WINDOW_CAPTURE` |
| First-run smoke only proves a process stayed alive offscreen. | `tools/first_run_smoke.py` uses `QT_QPA_PLATFORM=offscreen`, checks process alive + no traceback + workspace exists. | Medium - a hung window would pass; the EXE runner now checks the real window |
| Python passes, frozen EXE differs. | Startup/D3D11 bug only appears in the frozen ONEDIR; the full suite runs from source. | High - profile D requires the real EXE |
| One successful screenshot treated as continuous rendering. | R3 proof report: 18 samples over 12 s, frames all 0; the first frame appeared only after PrintWindow. | High - fixed by the render-loop verdict |
| Interface opened but Engine not connected. | `tests/test_ui_engine_policy.py` checks policy, not a live Engine; no test spawns the GUI + Engine together. | Medium - engine state is checked separately by the runner |

## 4. Flakiness / obsolescence

- In the engine venv the full suite reports 13 failures + 82 errors because
  PySide6/torch are missing there - environment, documented in
  `PROJECT_STATE.md`, not product failures.
- Two Windows process-barrier tests fail identically at the pre-release tag
  `2e292a8` - pre-existing, not caused by the current branch.
- QML interaction classes skip in a single-process run when an earlier test
  created a non-GUI `QCoreApplication`; they are run separately. Documented,
  not flaky randomness.
- No obsolete test was proven obsolete. Old regression modules (`rc3`,
  `rc53`, `cr5`) still pin behaviours that broke once.

## 5. Untested scenarios (gaps)

1. Startup: veil progress, force-finish, `frameSwapped` continuity (R3).
2. The frozen EXE's real window: visibility, DWM cloak, repaint, navigation.
3. GUI <-> Engine IPC in one session (GUI spawns Engine, READY reaches the UI).
4. Minimize/restore, move/resize render continuity.
5. Real hardware audio route (microphone, VB-CABLE, game) - owner only.
6. Cross-version installer update and uninstall residue - manual, UNVERIFIED.
7. Model "discovered vs installed vs loaded vs ready vs used" distinction in
   the UI - only parts are tested.

## 6. Kept / changed

- **Kept:** all 138 modules. No mass deletion, no rewrite. Duplication was not
  proven (docstrings show distinct aspects).
- **Added by this change:** `tests/test_testing_system.py` (18 cases:
  classifier, startup log, evidence privacy, EXE identity) and
  `tests/test_render_loop_regression.py` (9 cases: real Qt render loop,
  passive observation, forced capture is not a frame, captured R3 evidence).
  Fixtures: `tests/fixtures/r3_signature/` (sanitized `startup.log` excerpt +
  proof report, paths replaced, no user content).
- **Superseded method (not deleted):** `tools/shot.py` remains for ad-hoc
  look-dev, but its output is `FORCED_WINDOW_CAPTURE` and must not be used as
  render-loop evidence; `tools/testing/gui_runner.py` is the accepted method.

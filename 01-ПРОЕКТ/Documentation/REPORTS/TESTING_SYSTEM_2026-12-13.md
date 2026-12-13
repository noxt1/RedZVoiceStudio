# Testing System - implementation and real EXE validation (2026-12-13)

- **Repository:** `C:\Users\cyril\Downloads\123\Auraloom`
- **Branch:** `integration/ui-final-2026-12-12`
- **HEAD before this work:** `251d2d5` (docs: D3D11 vblank root cause + r4 verification)
- **Testing System version:** 1.0
- **Profile used:** D - Frozen EXE (GUI + Engine integration), R4 as the control build
- **Standard:** [TESTING_STANDARD.md](../TESTING_STANDARD.md)
- **Skill:** `.opencode/skills/auraloom-testing/SKILL.md`
- **Tools:** `01-ПРОЕКТ/tools/testing/{win32_tools,render_loop,gui_runner,engine_probe,evidence}.py`
- **Tests:** `tests/test_testing_system.py`, `tests/test_render_loop_regression.py`,
  `tests/fixtures/r3_signature/`
- **Suite audit:** [TEST_SUITE_AUDIT_2026-12-13.md](TEST_SUITE_AUDIT_2026-12-13.md)

## A. What was studied

- `AGENTS.md` (constitution, START/WORK/CLOSE, safety limits), `README.md`,
  `Documentation/README.md`, `PROJECT_STATE.md`, `TEST_PLAN.md`, `QA_TEST_BUILD.md`,
  `TESTING.md`, `MANUAL_TEST.md`.
- Existing infrastructure: `tools/run_tests.py`, `tools/run_test_suite.py`,
  `tools/first_run_smoke.py`, `tools/shot.py`, `tools/shot_qt.py`,
  `tools/ci_release_gate.py`, `tools/diagnostics_core.py`,
  `tools/support_reporter.py`, `tools/check_vram.py`, `tools/soak_live.py`,
  `tools/probe_partial.py`, `tests/test_qml_interactions.py`,
  `tests/qml_motion_frames.py`, `.github/workflows/*`.
- The D3D11 fix `6f51139` and the docs commit `251d2d5` in the real history.
- The R4 control artifact `B:\Auraloom-LivePreview-2026-12-13-r4\package\Auraloom\Auraloom.exe`
  and the R3 proof folder `B:\Auraloom-R3-Proof-2026-12-13` (the captured R3
  evidence: 18 samples over 12 s with `frames=0`, the only frame after
  `PrintWindow`).
- Environment: Windows 11 build 26300, session 1 (interactive), RTX 5080,
  32 GB RAM, PySide6 6.12.0, Python 3.14.7 (dev) / 3.12.9 (engine venv),
  Argus MCP available.

## B. What was implemented

1. **Testing Standard** `Documentation/TESTING_STANDARD.md`: mandatory levels
   L0-L5, profiles A-E, PASS/FAIL/BLOCKED/NOT TESTED definitions, allowed and
   forbidden methods, the false-confidence catalogue, test-data and safety
   rules, real-EXE rules, reporting fields, build-readiness criteria.
2. **Skill** `.opencode/skills/auraloom-testing/SKILL.md`: how to determine
   scope, which levels are mandatory, when the EXE is needed, exact commands
   for the real tools, how to reject false positives, how to write the report.
3. **GUI Test Runner** `tools/testing/gui_runner.py` (with
   `tools/testing/win32_tools.py`): verifies EXE path/SHA-256/version,
   launches in an isolated profile (`LOCALAPPDATA` override, engine junction,
   `AURALOOM_MODEL_HOME`), records launcher/GUI PID and PPID, start time and
   command line, finds the real top-level window (HWND, title, class, rect,
   client rect, DPI, visibility, DWM cloaked state, WM_NULL response), drives
   it with real `SendInput` mouse/keyboard input, checks all seven navigation
   pages, keyboard focus, QML errors, hang reaction and response time, takes
   REAL desktop screenshots (and separately labelled PrintWindow captures),
   closes cleanly, verifies no leftovers and relaunches once. It can seed
   `ui_settings.json` (auto-start the Engine) and a test `reference.wav`.
4. **Render-loop probe** `tools/testing/render_loop.py`: parses the app's own
   `startup.log` telemetry (watchdog ticks + `frameSwapped` counter + veil
   state), samples the real desktop image, and classifies RENDERING /
   R3_SIGNATURE / STALL_SUSPECTED / STATIC_IDLE / PROCESS_EXITED /
   WINDOW_MISSING / INCONCLUSIVE. PrintWindow is recorded separately and never
   decides.
5. **R3 regression test** `tests/test_render_loop_regression.py`: (a) the real
   captured R3 evidence (sanitized `startup.log` excerpt + proof report) must be
   classified `R3_SIGNATURE`; (b) a real offscreen `QQuickView` render loop
   proves frames advance while animating, that the probe's sampling creates no
   frames, and that `grabWindow` returns an image **without** a presented frame
   - the exact R3 trap.
6. **Evidence Collector** `tools/testing/evidence.py`: one ZIP with build/Git
   identity, EXE identity, process/resource history, window metadata,
   screenshots (method labelled), filtered and redacted logs, exception class
   names and code frames, Windows Event Log, WER, GPU/VRAM, Engine/model state,
   scenario history and environment. No audio, no speech text, no settings.
7. **Engine probe** `tools/testing/engine_probe.py`: the minimal ASR -> MT ->
   TTS test with repository test data through the real GUI IPC client; records
   event names, stages, durations, chunk counts and text *lengths* only.

## C. Test audit

Full detail: [TEST_SUITE_AUDIT_2026-12-13.md](TEST_SUITE_AUDIT_2026-12-13.md).
Summary: 138 modules, 1651 cases loaded, **1623 executed OK, 7 skipped,
86.5 s** before this change (dev interpreter with PySide6). Categories:
runtime/engine/audio 854, unit/contract 318, security/privacy 117,
EXE/packaging 108, regression 98, GUI/QML 88, installer 63, performance 5.
No test was deleted: no duplication was proven. The high-risk finding was a
real gap - no automated test covered startup, the veil, `frameSwapped` or the
render loop (the R3 class). 27 new cases close it; the false-confidence
sources (offscreen GUI tests, PrintWindow screenshot tools, process-only
first-run smoke) are documented and the EXE runner now supersedes them for
rendering claims.

## D. Real Auraloom check

### D1. R4 control build (unchanged artifact)

| Field | Value |
|---|---|
| EXE | `B:\Auraloom-LivePreview-2026-12-13-r4\package\Auraloom\Auraloom.exe` |
| SHA-256 | `CB0243EEFE398B2173B5A53770BD78248C31BB18C71E8C3F009EEE96C3631849` - **matches the expected value** |
| Size / mtime | 89,011,129 B / 2026-12-13 11:26:21 |
| Version resource | absent (BLOCKED: the EXE carries no version info) |
| GUI PID / HWND | 1924 / 20057288 (`Auraloom`, 1616x999, cloaked=0) |
| Relaunch PID / HWND | 15556 / 12454734 |
| Launch -> window | 7.5 s |

Result: **41 PASS, 3 BLOCKED, 0 FAIL**. Render loop: `RENDERING`
(frameSwapped advanced by 541), veil finished without force-finish, 7/7 pages
distinct, keyboard focus visible, no QML errors, clean exit 0 in 1.4 s, clean
relaunch. Engine started (load 11.2 s, ASR 4.1 s) and reached READY. GUI
process: 222.8 MB working set, 757.5 MB private, 63 threads.

Engine/model runtime (same Engine install, repository test data): **PASS** -
ASR `faster-whisper-large-v3-turbo` active, TTS `zonos3-mini` READY, MT
`ru->es` installed, 1 text event, 7 TTS chunks (177,496 bytes), done in ~3 s,
no error events.

### D2. Current test build (built by this task)

Built with the project spec: `python -m PyInstaller --clean --noconfirm
--distpath <staging> --workpath <staging> app\auraloom.spec` (the default
output `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ\ManualQA` is a protected artifact folder, so a
staging directory was used).

| Field | Value |
|---|---|
| EXE | `B:\Auraloom-Testing-2026-12-13\build\dist\Auraloom\Auraloom.exe` |
| SHA-256 | `BFE721DC80D652E0B7B17FD7135004ACDE8AEB534B9E8BAD7DB84FC7DF9F4828` |
| Size | 89,011,852 B |
| Version resource | absent (BLOCKED) |
| GUI PID / HWND | 20236 / 8588564 (`Auraloom`, 1616x999, cloaked=0) |
| Relaunch PID / HWND | 8884 / 5443556 |
| Launch -> window | 7.6 s |

Result: **41 PASS, 3 BLOCKED, 0 FAIL**. Render loop `RENDERING` on both
launches, veil normal, 7/7 pages, Engine READY (load 11.2 s, ASR 4.2 s), clean
close/relaunch. This build is **not** R4 and is never called R4.

Distinguished model states: the Engine reports models as *installed and
active* (ASR active, TTS READY) and the ASR->MT->TTS probe proves they are
*actually used* - catalogue presence alone was not accepted.

## E. Evidence

- R4: `B:\Auraloom-Testing-2026-12-13\evidence\r4-full-evidence.zip`
  (screenshots, process history, filtered logs, Event Log, WER, GPU/VRAM,
  Engine probe results).
- Current build:
  `B:\Auraloom-Testing-2026-12-13\evidence\newbuild-full-2-evidence.zip`.
- Screenshots are named `desktop_*` (REAL desktop capture) and
  `printwindow_*` (FORCED capture, labelled). Every capture has a JSON with
  its method and hashes.
- Event Log: no Auraloom entries in the run window; WER: none.
- No audio or speech text is in any bundle (verified by a privacy test and by
  the collector's allow-list).

## F. Problems

| Item | Status | Detail |
|---|---|---|
| EXE version resource | BLOCKED | the frozen EXE has no version info; identity relies on SHA-256 |
| Model report from the GUI | BLOCKED | the GUI did not request a models report; model state is proven separately by `engine_probe.py` |
| QML warnings | pre-existing | `qt_messages.log` has warnings unrelated to this task |
| Startup/render-loop coverage | fixed | 27 new tests + EXE runner |
| PrintWindow used as UI proof | fixed | capture method is labelled; forced capture never decides |
| Offscreen-only GUI tests | residual | they stay for logic; real rendering is covered by the EXE runner |

No FAIL remained in either EXE run.

## G. Git

- Branch: `integration/ui-final-2026-12-12`
- `main` = `origin/main` = `9fc19e4` - untouched.
- Owner work in the tree (lab edits, etc.) is preserved and not committed by
  this task.
- Changed files: this report, the standard, the audit, the skill, the five
  testing tools, two test modules, the R3 fixture, the canonical document
  updates.
- Commit SHA: recorded in `WORK_LOG.md` after the commit.

## H. Final statuses

| Area | Status |
|---|---|
| Testing System | **PASS** |
| Frozen EXE (R4 and current build) | **PASS** |
| Real GUI | **PASS** |
| Render Loop | **PASS** (continuous frames, veil normal, no R3 signature) |
| Engine Integration | **PASS** (Engine started by the GUI, READY event; model report BLOCKED in the GUI log) |
| Model Runtime | **PASS** (ASR->MT->TTS with repository test data) |
| Visual Verification | **OWNER VERIFICATION PENDING** (look-and-feel acceptance stays with the owner) |

The project is not declared wholly PASS: visual acceptance is the owner's,
and the two BLOCKED items above remain recorded as BLOCKED, never as PASS.

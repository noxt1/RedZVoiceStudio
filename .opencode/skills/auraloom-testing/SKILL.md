---
name: auraloom-testing
description: >-
  Run Auraloom's Testing System on a change: decide the profile from the change
  scope, run the mandatory levels, drive the BUILT Auraloom.exe on the real
  Windows desktop with the project's GUI Test Runner, collect one evidence ZIP
  and report PASS/FAIL/BLOCKED honestly. Use whenever code, QML, packaging,
  startup, rendering, Engine integration or models change, when a test result is
  claimed, or when the real EXE must be checked.
metadata:
  project: Auraloom
  standard: Documentation/TESTING_STANDARD.md
---

# Auraloom Testing System

The full rules live in `01-ПРОЕКТ/Documentation/TESTING_STANDARD.md`.  This
skill is the execution path - use the named tools, do not invent a parallel
one.

## 1. Determine the change scope

```bat
cd C:\Users\cyril\Downloads\123\Auraloom
git status --short
git diff --stat
git log --oneline -5
```

Classify the change and pick the profile (TESTING_STANDARD.md §1.1):

- logic only (engine, protocol, storage) -> **A Code Change**
- component manager / model loading / engine process -> **B Component Runtime**
- UI <-> Engine, IPC, settings, model discovery -> **C Application Integration**
- QML, startup, rendering, packaging, anything the user sees -> **D Frozen EXE**
- installer / updater / delivery kit -> **E Release/Installer**

When unsure, pick the higher profile.  A one-line QML change is D.

## 2. Run the mandatory levels

Work from `01-ПРОЕКТ`.

- **L0 static**: `python -m compileall -q app tools tests`,
  `python tools/governance/check_project_policy.py`,
  `pyside6-qmllint -I app/qtapp/qml app/qtapp/qml/main.qml app/qtapp/qml/pages/*.qml app/qtapp/qml/Auraloom/*.qml`.
- **L1/L2 unit + integration**: `python tools/run_test_suite.py`
  (full, GC-safe) or `python tools/run_tests.py core|ui`.
  QML interaction classes run separately:
  `python -m unittest tests.test_qml_interactions -v`.
- **L3 runtime**: engine and audio checks with the engine interpreter
  (`%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe`) - e.g.
  `tools/live_path_check.py`, `tools/probe_partial.py`,
  `tools/component_runtime_real_check.py`.  Model-backed tests:
  `python tools/run_tests.py models --python <engine python>`.
- **L4 frozen EXE**: §3 below.
- **L5 release/installer** (only profile E): `python tools/kit_smoke.py --kit <kit>`
  and the installer tests; never uninstall the working installation.

Record every command with its exit code.  A static check is not PASS for
runtime behaviour.

## 3. Check the real EXE

1. Confirm the artifact first - never test "some" Auraloom.exe:

```bat
python tools\testing\gui_runner.py ^
  --exe "B:\Auraloom-LivePreview-2026-12-13-r4\package\Auraloom\Auraloom.exe" ^
  --expected-sha256 CB0243EEFE398B2173B5A53770BD78248C31BB18C71E8C3F009EEE96C3631849 ^
  --out "B:\Auraloom-Testing-2026-12-13\r4-run" ^
  --scenario navigation ^
  --engine-link "%LOCALAPPDATA%\Auraloom\engine" ^
  --model-home "%LOCALAPPDATA%\Auraloom\models"
```

The runner verifies path + SHA-256 + version, launches in an isolated
profile (`<out>\profile`), records launcher/GUI PID and PPID, finds the real
window (HWND, title, state, size), observes the render loop, clicks the seven
navigation items with real mouse input, checks QML errors and hang
reaction, closes the app and can relaunch (`--scenario full`).

If the SHA-256 does not match, **stop**: report the discrepancy.  Do not
rename or substitute another build.

2. Read `<out>\results.json`: every check is PASS/FAIL/BLOCKED/NOT TESTED.
   Screenshots in `<out>\screenshots` are named `desktop_*` (REAL screen
   capture) or `printwindow_*` (FORCED - diagnostics only).

3. Collect the evidence ZIP:

```bat
python tools\testing\evidence.py --run-dir "B:\Auraloom-Testing-2026-12-13\r4-run" ^
  --out "B:\Auraloom-Testing-2026-12-13\evidence\r4-evidence.zip" --repo .
```

It adds Git/EXE identity, process history, window data, screenshots, filtered
logs, Python/Qt errors, Windows Event Log, WER, GPU/VRAM, Engine/model state
and the scenario history - with no audio, speech text or settings.

## 4. Distinguish real success from false positives

Accept only when:

- the EXE SHA-256 is the expected one and the window PID belongs to that EXE
  (path verified, not the name);
- the window is visible, not DWM-cloaked, and answers `WM_NULL`;
- the render loop verdict is `RENDERING`: the frame counter advanced **and/or
  the desktop image changed**, with no long no-render period; the startup
  veil finished without the watchdog force-finish;
- `desktop_*` captures show the UI; a `printwindow_*` image alone is never
  accepted;
- navigation produced a visible screen change for every page;
- the Engine is shown as connected only with an engine process + IPC state,
  and models are distinguished: discovered / installed / loaded / ready /
  actually used.

Reject: process started, window created without paint, screenshots only via
PrintWindow, Python test only, interface opened without Engine, clickable
button without the action's effect, a single good frame.

## 5. Argus MCP (when connected)

In an OpenCode session with the `argus` MCP server, use it for process
history, PID/parents, CPU/RAM/GPU over the run interval
(`list_processes`, `get_process`, `get_history_processes`,
`get_history_series`, `find_history_events`).  Export what you used as JSON
and pass it to the evidence collector with `--argus-export`.  Argus never
replaces the Windows Event Log, WER, app logs, desktop screenshots or Qt
render telemetry; if it is unavailable, say so and use the independent
Windows metrics the runner already records.

## 6. Write the final report

One report, one evidence bundle.  Mandatory fields (TESTING_STANDARD.md §7):
repository, branch, HEAD, changed files, Testing System version, profile,
EXE path and SHA-256, Windows build, Python/Qt environment, PID/PPID, HWND,
launch time, GUI scenario results, render-loop results, Engine integration,
model results, app/Windows errors, CPU/RAM/GPU/VRAM, screenshot links,
evidence ZIP, limits and untested scenarios.

Per result: **PASS** (proven), **FAIL**, **BLOCKED** (objective reason),
**NOT TESTED**.  Never turn BLOCKED into PASS.  Never declare the project
PASS while a mandatory level is BLOCKED.

## 7. Keep the suite honest

The existing suite (~1623 executed tests) is not cut for nice numbers.
Before deleting or rewriting a test, audit it:
`Documentation/REPORTS/TEST_SUITE_AUDIT_2026-12-13.md` records risk,
behaviour vs implementation, mocked boundaries, false confidence,
duplication and gaps.  Deduplicate only after the audit, and only when the
coverage is preserved elsewhere.

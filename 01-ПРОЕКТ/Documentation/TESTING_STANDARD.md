# Auraloom Testing Standard

- **Status:** canonical for verification claims on `integration/ui-final-2026-12-12`
- **Version:** 1.0 (2026-12-13)
- **Owner:** project owner; enforced by review, not by wishful wording.
- **Related:** `AGENTS.md`, `TEST_PLAN.md`, `MANUAL_TEST.md`, `TEST_RESULTS.md`,
  `tools/testing/`, `.opencode/skills/auraloom-testing/SKILL.md`.

A claim about behaviour is only as strong as the method that produced it.
This standard defines which methods count, how a result is recorded and
when a build may be called ready.  Static checks and process starts are
never a substitute for observing the behaviour that was changed.

## 1. Mandatory levels

| Level | Name | What it proves | Minimum method |
|---|---|---|---|
| L0 | Static | code parses, imports resolve, policy holds | `python -m compileall -q app tools tests`, `pyside6-qmllint`, `python tools/governance/check_project_policy.py` |
| L1 | Unit / contract | one function or contract behaves as specified | `python -m unittest ...` with real objects or documented fakes |
| L2 | Integration | two real components talk to each other | in-process run of the real boundary (e.g. QML window + Python bridge) |
| L3 | Runtime | a real process/engine/audio path works | engine process, IPC, real device or documented fixture |
| L4 | Frozen EXE | the **built** `Auraloom.exe` shows the behaviour on the real desktop | `tools/testing/gui_runner.py` + `tools/testing/evidence.py` |
| L5 | Release / Installer | install → update → launch → uninstall keeps user data | `tools/kit_smoke.py`, `tests/test_installer_lifecycle.py`, manual checklist |

### 1.1 Profiles - what a change requires

| Profile | When | Mandatory levels |
|---|---|---|
| A - Code Change | any change to logic that no UI/engine boundary reaches | L0 + L1 + the affected L2 suite |
| B - Component Runtime | component manager, model loading, engine process | A + L3 on the affected component |
| C - Application Integration | UI ↔ Engine, IPC, settings, model discovery | B + L2 with the real bridge + L4 launch |
| D - Frozen EXE | packaging, startup, QML, rendering, anything the user sees | C + full L4 with render-loop and evidence bundle |
| E - Release / Installer | installer, updater, delivery kit | D + L5; never required for intermediate tasks |

The profile is chosen by the **scope of the change**, not by the size of the
diff.  A one-line QML change is profile D because the user sees it.

## 2. Result vocabulary

Every check is exactly one of:

- **PASS** - the specified behaviour was observed with the specified method
  and the evidence is linked (log line, screenshot path, command + output).
- **FAIL** - the check ran and the behaviour was wrong, or the expected
  artifact was not the artifact that ran.
- **BLOCKED** - the check could not run for an objective external reason
  (no interactive desktop, hardware absent, model not installed, network
  off).  The reason is written down.  BLOCKED is **never** converted to PASS.
- **NOT TESTED** - no attempt was made (out of scope or consciously skipped).
  It is written down, not omitted.

Forbidden transformations: "started, so PASS", "no error in the log, so
PASS", "it worked once, so PASS", "the test passed in Python, so the EXE is
fine", "BLOCKED because the environment differs, so assume PASS".

## 3. Allowed and forbidden verification methods

Allowed:

- the real artifact (source process or the exact built EXE) with its
  identity recorded (path, SHA-256, size, PID, window handle);
- real desktop capture (`BitBlt` from the screen DC) for what the user sees;
- Qt/engine telemetry the app itself emits (`startup.log` frame counters,
  IPC events) - read, never injected;
- real input through the input queue (`SendInput`) and the resulting state;
- Windows Event Log / WER for crashes;
- `nvidia-smi` for GPU/VRAM; process counters for CPU/RAM;
- documented fixtures for audio (`tools/fixtures/`, `tests/fixtures/`,
  `voices/prompts/`).

Forbidden as proof:

- **PrintWindow / PW_RENDERFULLCONTENT as the main or only screenshot.**
  It may force a repaint; it is labelled `FORCED_WINDOW_CAPTURE` and is
  diagnostics only.  Every screenshot records its method.
- a process that started but whose window never appeared or never painted;
- a window that exists but whose QML animations never advance;
- `grabWindow()` / offscreen renders presented as proof of the on-screen
  render loop;
- tests that mock the boundary they claim to verify;
- hand-written "PASS" without a command, log or image behind it;
- screenshots of a different build than the one named in the report.

## 4. The false-confidence catalogue

Each of these has looked like success in this project before:

| Illusion | What really happened | How the standard catches it |
|---|---|---|
| process started | window hung on the startup veil | wait for `FIRST_INTERACTIVE_STATE`, require render-loop verdict |
| window created | nothing repainted | frame counter and desktop image change over time |
| screenshot looks fine | PrintWindow forced the frame (R3) | capture method label; desktop capture separate from forced |
| Python test passes | frozen EXE fails | L4 on the built EXE, never skipped for packaging changes |
| interface opened | Engine never connected | engine process + IPC state + UI state checked separately |
| button clickable | action never performed | observe the effect, not the widget |
| one good frame | render loop stalled afterwards | continuous sampling, no long no-render period |
| model listed | model not loaded / not usable | discovered ≠ installed ≠ loaded ≠ ready ≠ used |

## 5. Test data and safety

- Use an isolated profile: `LOCALAPPDATA=<run>/profile` (the GUI runner does
  this) and link the engine/model store read-only.  Never write to
  `%LOCALAPPDATA%\Auraloom` or the owner's workspace.
- Audio input for automated tests is a repository fixture, never the
  owner's recordings.  No user speech, translation text, voice samples or
  settings go into an evidence archive.
- Never delete models, voice profiles or builds; never purge caches; never
  uninstall the working installation.
- A process may be closed only if it was started by the test and is
  identified by path + PID + SHA-256.  The name `Auraloom.exe` alone is not
  an identity.
- One running instance at a time; if another instance exists, do not kill
  it - use a separate profile and say so.

## 6. Real EXE rules (L4)

1. Verify the file exists and its SHA-256 matches the expected value
   **before** launch.  If it differs, report the discrepancy; never present
   another file as the expected build.
2. Record: EXE path, SHA-256, size, mtime, version resource (or its
   absence), launcher PID/PPID, GUI PID/PPID, start time, command line.
3. Find the real top-level window; record HWND, title, class, rect, client
   rect, visibility, DWM cloaked state, responsiveness.
4. Observe the render loop with the four separated channels (desktop
   capture, forced capture, Qt telemetry, image change).  A single
   screenshot is not continuous rendering.
5. Drive the GUI with real input and record every action and its effect.
6. Check for hangs (no reaction, `IsHungAppWindow`, no WM_NULL answer).
7. Close cleanly, verify the process tree exited, then relaunch once.
8. Produce one evidence bundle (`tools/testing/evidence.py`).

## 7. Reporting

Every test report contains: repository, branch, HEAD, changed files,
Testing System version, profile used, exact EXE path, EXE SHA-256, Windows
build, Python/Qt/runtime environment, PID/PPID, HWND, launch time, GUI
scenario results, render-loop results, Engine integration results, model
test results, app and Windows errors, CPU/RAM/GPU/VRAM if available,
screenshot links, the evidence ZIP path, limits and untested scenarios.

The project never reports the whole project as PASS while a mandatory level
for the chosen profile is BLOCKED or FAIL.

## 8. Build readiness criteria

A build may be called ready for owner review only when, for its profile:

- L0 is PASS (`compileall`, policy check; `qmllint` has no new errors);
- the full unit suite is PASS or every skip is documented;
- the affected L2/L3 suites are PASS;
- for profile D/E: the EXE identity is verified, the real window renders
  continuously, the startup veil finishes without force-finish, the GUI
  scenarios are PASS, and the Engine/model state is recorded (PASS or
  explicit BLOCKED with reason);
- the evidence bundle exists and contains no user content;
- every FAIL and BLOCKED item is listed with a root cause or a reason.

Visual acceptance of the UI stays with the owner (`OWNER VERIFICATION
PENDING` is a legitimate status for look-and-feel, never for "does it
launch and render").

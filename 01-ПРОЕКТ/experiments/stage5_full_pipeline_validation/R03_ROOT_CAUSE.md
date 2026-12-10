# R03_ROOT_CAUSE - Direction E

Status: **BLOCKED** (crash reproduced, two thread-leak defects fixed, remaining
native crash not isolated). Repo: `integration/stage5-full-pipeline-validation-2026-12-11`.

## 1. Exact reproduction scenario

| Field | Value |
|---|---|
| Symptom | process exit `-1073741819` (`0xC0000005`), no Python traceback summary |
| Faulting module (Windows Application log, event 1000) | **Qt6Core.dll 6.12.0.0** (PySide6 in `AppData\Roaming\Python\Python314`), exception `0xc0000005`, offsets `0xa6d85` (x2) and `0xa99f1` |
| Current thread at crash (faulthandler) | `tests/test_peer_incoming_qt.py:125 _feed` ->
  `self.app.processEvents()`, called from `test_echo_gate_blocks_capture`
| Minimal suite slice | `stage5_suite_slice.py --count 53` (first 53 discovered modules + `test_peer_incoming_qt`): crash; `--count 52`: pass; module index 52 is `test_incoming_stream_locking` |
| Rate | full suite: 3 crashes / 5 attempts (2 OK), unchanged by the fixes below; slice 53: 3 crashes / 3 runs |

The same test alone passes (24/24), so the trigger is state accumulated by
earlier modules, not the test body.

## 2. What was found and fixed (real defects)

Thread dumps taken from the crash logs showed unbounded thread accumulation:

1. **`auraloom-segment` worker leak**: `LiveEngine._ensure_segment_worker`
   started a daemon thread whose bound method kept every `LiveEngine` QObject
   alive forever; nothing ever sent the stop sentinel in tests, and
   `shutdown()` did not join. Stress: **120/120 threads alive after 120
   engine instances**.
2. **`auraloom-incoming-drain` leak**: `_open_incoming_stream` started a new
   drain thread on every open; with a non-empty queue it never reached the
   2 s idle exit and kept the engine alive. Crash dump before the fix: **97
   drain threads** among 100.

Fixes in `app/qtapp/live_engine.py`:
- worker threads hold only a `weakref` to the engine and a stop event;
- `shutdown()` sets the stop event, sends the sentinel and **joins** both
  threads (bounded, idempotent, never joins itself);
- at most one incoming drain thread.

Evidence after the fix: stress **120 rounds -> 0 segment threads after
settle** (was 120); crash dumps dropped from 100 threads to 2 (`_read_loop`,
`_read_err`, unrelated subprocess pipes); regression tests
`tests/test_segment_worker_lifecycle.py` 3/3 pass.

## 3. Root cause of the remaining crash

Not isolated. Facts that constrain it:

- the fault is inside Qt6Core during `processEvents`, not in Python;
- it needs preceding modules (slice 53) and hits the same test every time;
- keeping one QCoreApplication alive for the whole run did not help;
- `PYTHONMALLOC=debug` detected no earlier Python-level corruption;
- no Qt warnings are printed; no C-level debugger (cdb/WinDbg) is installed
  on this machine, so the C stack and the faulting Qt object cannot be read.

Leading hypothesis (unproven): a Qt object created by an earlier test is
destroyed while a queued event for it is still in the event loop, and
`processEvents` dereferences it. Candidates are the Qt audio/timer objects
owned by `LiveEngine` instances that are torn down after their test.

## 4. Technical proposal (separate task)

1. Capture a minidump (`HKLM\...\Windows Error Reporting\LocalDumps`, dump
   for python.exe) on a crashing slice run.
2. Analyse it with WinDbg/cdb plus the Qt 6.12 PDBs (Qt online installer
   "Sources and symbols") to name the faulting Qt object/event.
3. If symbols are inconclusive, add a Qt-object lifetime probe (log
   construction/destruction of QAudio/timer objects per test) and bisect the
   object family.
4. Only then design a fix; if it means reworking test application lifecycle
   across the suite, treat it as test infrastructure work, not a product
   architecture change.

## 5. Verdict

`0xC0000005` is **not hidden and not marked PASS**: no exception was
swallowed, no test disabled, no assertion weakened. The two thread leaks are
fixed with regression tests; the remaining native crash is BLOCKED pending a
C-level dump analysis.

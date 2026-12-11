# DIAGNOSTICS - Stage 5.1

## 1. Environment

| Item | Value |
|---|---|
| OS | Windows 11 x64 |
| GPU | NVIDIA RTX 5080, 16303 MiB, driver via CUDA 12.8 |
| Product interpreter | `C:\Python314\python.exe` 3.14.7 |
| GUI stack | PySide6 6.12.0, numpy 2.5.3 |
| Engine interpreter | `C:\Users\cyril\AppData\Local\Auraloom\engine\Scripts\python.exe` 3.12.9, torch 2.11.0+cu128 |
| Research/soak interpreter | `B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv\Scripts\python.exe` |
| Build | PyInstaller 6.22.3 |
| Qt platform for tests | `QT_QPA_PLATFORM=offscreen` |

## 2. R-03 reproduction (recorded, not hidden)

Symptom: process exit `-1073741819` (`0xC0000005`), native access violation
inside Qt6Core during `QCoreApplication::processEvents`, most often at
`tests/test_peer_incoming_qt.py` in `_feed` / `test_echo_gate_blocks_capture`.

Reproduction used in this session:

```
cd 01-ПРОЕКТ
$env:QT_QPA_PLATFORM="offscreen"
python -X faulthandler -m unittest discover -s tests -q
```

Observed on this branch after the timer-lifecycle fix: 2 crashes in 2 plain
runs (logs `B:\Auraloom-Stage5.1-2026-12-11\r03_runs\run01_full_suite.log`,
`run02_full_suite.log`). A 54-module slice (`stage5_suite_slice.py --count 53`)
reproduced it as well; the same slice with `gc.disable()` passed (760 tests),
and with automatic GC disabled + `gc.collect()` between tests it passed 4/4.

## 3. R-03 facts vs hypothesis

Established facts (from the Stage 5 night research and re-checked here):

- the fault is native, inside Qt event dispatch, not a Python exception;
- one captured dump carried a `QTimerEvent` to a `QTimer` already destroyed;
- the crash disappears with cyclic GC disabled and with the leak fixes;
- the per-`LiveEngine` segment and incoming-drain thread leaks were real and
  were fixed at Stage 5 (weakrefs, joins).

Not established: the exact owner of the freed QObject and the exact thread or
site that destroys it. The "QTimerEvent use-after-free" remains a
**hypothesis** supported by one dump, not a proven identity.

What this branch changes:

1. `_duck_timer` is started only by `start()` and stopped in `stop()`/
   `shutdown()`; `_watchdog` is stopped on `stop()` too.
2. `shutdown()` flushes deferred deletes and runs `gc.collect()` at a safe
   point (outside Qt event dispatch).
3. Every test that constructs a `LiveEngine` now registers `shutdown()` as a
   cleanup, so QObject graphs are torn down deterministically.
4. `tools/run_test_suite.py` disables automatic cyclic GC for the suite and
   collects between tests - a test-runner policy, not a disabled test.

## 4. Limits

- The WER minidumps from the Stage 5 runs were not re-analysed with a
  debugger (cdb/WinDbg with Qt 6.12 symbols is not installed on this machine).
- No heap memory is present in the WER dumps, so the freed object cannot be
  named from them alone.
- T7: no physical measurement was possible (see `PHYSICAL_T7_RESULTS.md`).

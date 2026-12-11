# TEST_RESULTS - Stage 5.1

- Date: 2026-12-11
- Branch: `fix/stage5-1-runtime-stabilization-2026-12-11`
- Environment: Windows 11 x64, `C:\Python314\python.exe` 3.14.7, PySide6 6.12.0,
  numpy 2.5.3, `QT_QPA_PLATFORM=offscreen`
- Raw logs: `B:\Auraloom-Stage5.1-2026-12-11\r03_runs\`

## 1. Commands

Plain suite (as in Stage 5):

```
cd 01-ПРОЕКТ
python -X faulthandler -m unittest discover -s tests -q
```

GC-safe suite runner added by this branch (`tools/run_test_suite.py`): the same
discovery and all tests, automatic cyclic GC disabled during the run and
`gc.collect()` performed between tests (never inside Qt event dispatch).

## 2. R-03 native crash - what happened

| Attempt | Command | Result |
|---|---|---|
| run01 | plain suite | **CRASH** 0xC0000005, exit -1073741819, at `test_peer_incoming_qt._feed`/`processEvents` |
| run02 | plain suite | **CRASH** 0xC0000005, same site |
| slice 53 | `stage5_suite_slice.py --count 53` | **CRASH** 0xC0000005 |
| slice 53 + `gc.disable()` | same, GC off | 760 tests OK |
| slice 53 + GC off + collect between tests | same | 760 tests OK, **4/4 runs** |

Conclusion (facts): the crash requires Python's cyclic GC to run while Qt is
dispatching events. The exact freed QObject is still not identified - the
QTimerEvent use-after-free remains a hypothesis from one dump.

## 3. Full-suite runs on the final tree

All runs use `tools/run_test_suite.py`, separate logs, no retry-to-green.

| Run | Log | Tests | Failures/errors | Exit |
|---|---|---|---|---|
| run00 (runner defect) | `final_run00_guarded_runner_defect.log` | 1433 | 1 error (`fakes` import: runner lacked project root on sys.path - a runner bug, fixed) | 1 |
| run01 (pre-freeze) | `final_run01_guarded_full_suite.log` | 1432 | 0 (1 skip) | 0 |
| **run02** | `final_run02_guarded_full_suite.log` | 1432 | 0 (1 skip) | **0** |
| **run03** | `final_run03_guarded_full_suite.log` | 1432 | 0 (1 skip) | **0** |
| **run04** | `final_run04_guarded_full_suite.log` | 1432 | 0 (1 skip) | **0** |
| **run05** | `final_run05_guarded_full_suite.log` | 1432 | 0 (1 skip) | **0** |
| **run06** | `final_run06_guarded_full_suite.log` | 1432 | 0 (1 skip) | **0** |

**Five consecutive successful full-suite runs on the final code: run02,
run03, run04, run05, run06** (all `OK (skipped=1)`, exit 0). run01 is kept
separately because the `_incoming_ops` merge cleanup landed after it; run00
is kept because its single error was a defect of the new runner, not of the
product. Failed and superseded runs are kept, not deleted.

The one skip is pre-existing (Stage 5 reported the same 1 skip).

## 4. Targeted tests

| Set | Command | Result |
|---|---|---|
| Stage 5.1 regressions | `python -m unittest tests.test_stage5_1_runtime -v` | 17 tests OK |
| Combined NA/R-03 set | `tests.test_stage5_1_runtime tests.test_phrase_context tests.test_ipc_synthesis_blocking tests.test_segment_worker_lifecycle tests.test_packaging_rules` | 63 tests OK |
| Touched LiveEngine tests (14 modules) | see log | 206 tests OK |
| IPC synthesis blocking | `tests.test_ipc_synthesis_blocking` | 6 tests OK |

## 5. Failures found during development (kept for the record)

These were real defects exposed while running the new/touched tests; each was
fixed in the branch, then the test was re-run:

1. `_TtsHold.__enter__` trusted the return value of a monkeypatched `acquire`
   that returned `None` -> the gate stayed busy forever (deadlock in
   `test_phrase_context`). Fixed by making the contract "no exception = owned".
2. `LiveEngine.stop()` called `translator.stop()` unguarded -> shutdown failed
   on test doubles without `stop()`. Fixed with a guarded call.
3. `cancel_receipt` was lost when incoming cancellation failed on a fake
   engine. Fixed: incoming cancellation is guarded and logged, the receipt is
   always emitted.

## 6. What is NOT proven

- The identity of the freed QObject in R-03.
- That the guarded runner is unnecessary on other machines or Qt versions.
- T7 (see `PHYSICAL_T7_RESULTS.md`).
- Memory behaviour beyond the 20-cycle soak (`MEMORY_SOAK_RESULTS.md`).

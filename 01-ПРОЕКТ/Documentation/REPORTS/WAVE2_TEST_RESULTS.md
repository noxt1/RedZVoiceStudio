# WAVE2_TEST_RESULTS

What was actually run in this worktree, with exact commands and honest limits.
Every PASS below comes from a run on `fix/wave2-contract-alignment-2026-12-10`
in `B:\Auraloom-Wave1\wave2`; no number is copied from a report.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_TEST_RESULTS.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch / base | `fix/wave2-contract-alignment-2026-12-10` from `9317d49` |
| Interpreter | Python 3.14.7 (Windows) |
| Session date | 2026-12-10 |
| Levels | L1 unit/contract, L2 synthetic audio, L3 GPU, L4 device/T7, L5 soak |
| Logs | `B:\Auraloom-Wave1\artifacts\wave2\` (outside the worktree) |

---

## 1. Runs

| # | Command (cwd `01-ПРОЕКТ`) | Result | Status |
|---|---|---|---|
| 1 | `python -m unittest tests.test_auraloom_stream_contracts -q` | 64 tests, OK | **PASS** |
| 2 | `python -m unittest discover -s tests\streaming -t tests -q` | 162 tests, OK, 0.57 s | **PASS** |
| 3 | `python -m compileall -q auraloom_stream tests tools app` | exit 0 (one pre-existing `SyntaxWarning` in `tools/fix_structure.py`) | **PASS** |
| 4 | `python -X faulthandler -m unittest discover -s tests -v` (run 1) | 1412 tests, **2 failures**, 1 skipped, 67.8 s, exit 1 | **FAIL (baseline only)** |
| 5 | same command (run 2) | **crash `0xC0000005` (exit -1073741819)** | **BLOCKED (R-03)** |
| 6 | `python -m unittest tests.test_rc53_regressions -q` x5 | 10 tests each, 5/5 OK | **PASS (isolated)** |
| 7 | `python -m unittest tests.test_voice_navigation -q` | 9 tests, **2 failures** | **FAIL (pre-existing)** |

Nothing was retried until green: run 1 completed, run 2 crashed, and both are
reported. No PASS is raised from a subset.

## 2. Unique test count (no mechanical 64+122+89)

| Set | Count | Unique? |
|---|---|---|
| B contract suite (`tests/test_auraloom_stream_contracts.py`) | 64 | yes - own module |
| Wave 1/2 streaming suite (`tests/streaming/`, includes the original D 89) | 162 | yes - own modules |
| **Wave 1/2 streaming total** | **226** | no test counted twice |
| Related pre-existing production tests (6 modules) | 122 | not new - pre-existing product tests |
| Full product suite | 1412 | includes all of the above plus the rest of the product |

The correct statement is `64 + 162 = 226` streaming tests, of which 89 are the
original D set and 73 are new in Wave 2 (26 contract + 13 capabilities + 19
cache + 15 cancellation). The old `64 + 122 = 186` claim counted the
pre-existing production tests as if they were new. The 122 are reported
separately and not added to the new-test total.

## 3. Coverage by level

| Suite | Level | Status |
|---|---|---|
| B contract tests | L1 | PASS (64) |
| I-01 capabilities | L1 | PASS (13) |
| Conditioning-cache contract (in-memory double) | L1 | PASS (19) |
| Unified cancellation | L1/L2 | PASS (15) |
| Fake bound to I-01/I-02 (22 scenarios) | L1/L2 | PASS (26) |
| Original D streaming tests (rebound) | L1/L2 | PASS (89) |
| Full product suite | L1/L2 | BLOCKED by R-03 (one clean run, one crash) |
| `test_voice_navigation` | L1 | FAIL - pre-existing environment failure |
| L3 GPU inference | L3 | **NOT RUN** |
| L4 device / T7 audible | L4 | **NOT RUN** |
| L5 soak / listening | L5 | **NOT RUN** |

## 4. R-03 - `0xC0000005` full-suite access violation

| Field | Content |
|---|---|
| Fact | Intermittent native access violation with no Python summary. This session: run 1 completed (1412 tests), run 2 crashed. Earlier: 2/2 on base `8de9f63`, 2/3 on `6ed3ec0`, 2/2 on B, 1/2 on D. |
| Located occurrence | Run 2 crashed while `tests/test_rc53_regressions.py:186 wait_done` was executing inside `ExportFlowTests.test_failure_keeps_app_alive_and_allows_retry`; the `auraloom-segment` thread was waiting in `queue.get` at `app/qtapp/live_engine.py:1836 _segment_worker`. The log's last line is `Windows fatal exception: access violation`. |
| In isolation | `tests.test_rc53_regressions` passed 5/5 runs - the crash needs earlier suite state, so it is an interaction, not that test alone. |
| Reproduces on base 8de9f63? | Yes - recorded 2/2 crashes in the Wave 1 review session on the base checkout (review worktree has base production code). It is pre-existing, not caused by Wave 1/2. |
| Involves Wave 2 modules? | **No.** No `auraloom_stream`, `tests/fakes` or `tests/streaming` frame appears in the crash stack. Wave 2 code is pure Python/numpy and is not imported by the crashing production path. |
| Evidence that would close it | A captured native stack / Windows Error Reporting dump, then a bisect by preceding test module and by Qt thread teardown; compare Python 3.12 engine interpreter vs 3.14 GUI suite. A hardware session is **not** required - this is a software/native crash. |
| Status | **DEFERRED / OPEN** - never PASS by retry. |

## 5. `test_voice_navigation` baseline failures

| Test | Failure | Cause |
|---|---|---|
| `tests.test_voice_navigation.VoiceNavigationCase.test_prompt_audio_is_available_for_every_prompt` | `AssertionError: False is not true : нет аудио для промпта 1` | Prompt 1 reference audio is absent on this machine |
| `tests.test_voice_navigation.PreviewCase.test_preview_does_not_change_profile_or_prompt` | `AssertionError: 0 != 1` | The preview played nothing because the prompt audio is missing |

Both reproduce identically in the review worktree (base production code), so
they are **pre-existing environment failures**, unrelated to Wave 1/2. They are
recorded as baseline and **not fixed** in Wave 2.

## 6. What is not proven

No GPU inference, no audio device, no audible T7, no soak, no human listening,
no real backend, and no production conditioning cache. L3-L5 remain NOT RUN.

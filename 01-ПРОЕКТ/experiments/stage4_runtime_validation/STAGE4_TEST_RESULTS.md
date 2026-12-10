# STAGE4_TEST_RESULTS

Every test below was run in this session; statuses are `PASS` / `FAIL` /
`BLOCKED` / `NOT RUN` / `UNVERIFIED`. No PASS is raised from a subset and no
number is copied from another report.

- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Date: 2026-12-10/11
- Interpreter A (product suite): Python 3.14.7, PySide6, Windows
- Interpreter B (real model): Python 3.12.14, torch 2.9.1+cu128, transformers
  4.57.3, `zonos3` 0.1.0, RTX 5080 16 GB (WDDM, shared)
- cwd: `01-ПРОЕКТ`

## 1. Runs

| # | Level | Command | Result | Status |
|---|---|---|---|---|
| 1 | L1 | `python -m unittest tests.test_auraloom_stream_contracts -q` | Ran 64, OK | **PASS** |
| 2 | L1/L2 | `python -m unittest discover -s tests\streaming -t tests -q` | Ran 162, OK, 0,594 s | **PASS** |
| 3 | L1 | `python -m unittest tests.test_audio_queue_bounds tests.test_playback_metrics tests.test_playback_ack tests.test_incoming_queue_bounds tests.test_playback_teardown tests.test_playback_retention -q` | Ran 122, OK, 1,767 s | **PASS** |
| 4 | L1 | `python -m compileall -q app tools tests auraloom_stream` | exit 0 | **PASS** |
| 5 | L1/L2 | Stage 4 adapter: `python -m unittest discover -s experiments\stage4_runtime_validation -p "test_*.py" -t . -v` (Zonos interpreter) | Ran 16, OK | **PASS** |
| 6 | L1 | `python -m unittest tests.test_voice_navigation -q` | Ran 9, OK | **PASS (no regression)** |
| 7 | L1/L2 | `python -X faulthandler -m unittest discover -s tests -q` (2 attempts) | attempt 1 and 2: exit `-1073741819` (`0xC0000005`), no summary | **BLOCKED (R-03)** |
| 8 | L3 | Real ZONOS3-Mini benchmark: 180 runs x 3 modes warm + 9 cold (`stage4_bench.py`) | 540 warm runs, **0 errors**; cold runs completed | **PASS (executed)** |
| 9 | L3 | Real conditioning scenarios (`stage4_conditioning.py`) | all 12 scenarios PASS | **PASS** |
| 10 | L3 | Real GPU memory phases (`stage4_gpu_memory.py`) | 10 phases recorded | **PASS (data)** |
| 11 | L4 | Real device playback T6 (`stage4_playback.py`) | 5/5 requests consumed fully; T6 P50 255,61 / P90 321,18 ms | **PASS for T6** |
| 12 | L4 | Physical T7 route (`acoustic_route.py`) | positive control corr 1,0; every physical route <= 0,0055 | **UNVERIFIED (stand limit)** |
| 13 | L5 | Soak (`stage4_soak.py`) | 100 requests, 19 switches, 10 cancels, 5 reloads; no drift/leak | **PASS for this run** |
| 14 | L5 | Human listening gate (`stage4_quality.py` pack) | 36 clips + key + scores template prepared, no scores | **OPEN (not passed)** |
| 15 | L1 | E2E Mode A/B (`stage4_e2e.py`) | TTS->playback segment measured (T0->T3 192-229 ms); ASR/MT blocked | **BLOCKED** |

## 2. R-03 - `0xC0000005` recheck (separate task, not fixed here)

| Field | Value |
|---|---|
| Fact | Full suite crashed on both attempts on this branch (2/2), exit `-1073741819`, no Python summary |
| Located occurrence | attempt 2 crashed while `tests/test_peer_incoming_qt.py:125 _feed` ran in `test_echo_gate_blocks_capture`; many `auraloom-segment` threads were waiting in `app/qtapp/live_engine.py:1836 _segment_worker` |
| Same as the documented one? | The documented Wave 2 occurrence was `ExportFlowTests.test_failure_keeps_app_alive_and_allows_retry` in `wait_done` with the same `auraloom-segment`/`_segment_worker` threads. This occurrence has the same thread family but a different main-thread test, so "the same test" is not claimed - the same underlying area is |
| Reproduces on base? | Recorded before: 2/2 on base `8de9f63` (Wave 1 review), 2/3 on `6ed3ec0`, 2/2 on B, 1/2 on D. This session did not re-run base |
| Involves Stage 4 code? | No - the crashing tests are product Qt tests; the Stage 4 experiment package is not imported by the product suite |
| Status | `DEFERRED` / `OPEN` - **never PASS by retry** |

## 3. `test_voice_navigation`

The two baseline failures documented in Wave 2 (`test_prompt_audio_is_available_for_every_prompt`,
`test_preview_does_not_change_profile_or_prompt`) **did not reproduce** on this
checkout: 9/9 tests OK. Prompt audio behaviour was not changed by Stage 4.
Recorded as "not reproduced here", not as "fixed". No new regression.

## 4. Test pyramid summary

| Level | Coverage | Status |
|---|---|---|
| L1 unit/contract | Wave 2 contract suites + related production modules + adapter tests | **PASS** (64 + 162 + 122 + 16 + 9), full product suite BLOCKED by R-03 |
| L2 synthetic audio | FakeTTSBackend / stream harness suite | **PASS** (162) |
| L3 real GPU inference | Real ZONOS3-Mini benchmark, conditioning, memory | **EXECUTED** (540 warm runs + scenarios) |
| L4 physical/devices | Real playback T6; T7 | T6 **PASS**, T7 **UNVERIFIED** (no accepted acoustic route) |
| L5 soak / listening | Soak; human gate | Soak **PASS (this run)**; human gate **OPEN** (pack ready) |

## 5. Environment limits

- One machine, one GPU shared with desktop apps, one reference voice pair.
- No ASR/MT weights locally (0-byte placeholders), no downloads allowed.
- The headset is acoustically silent to the available microphones; T7 cannot
  be measured on this stand.

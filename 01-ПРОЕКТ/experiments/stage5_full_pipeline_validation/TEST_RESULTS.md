# TEST_RESULTS - Stage 5

Statuses are `PASS` / `FAIL` / `BLOCKED` / `UNVERIFIED` / `NOT RUN`. No PASS is
raised from a subset; a flaky crash is never mixed into PASS.

Environment: product interpreter Python 3.14.7 + PySide6 6.12.0; engine
interpreter Python 3.12.9 + torch 2.11.0+cu128 + faster-whisper 1.2.1
(ctranslate2 4.8.5) + transformers 4.57.3; ZONOS interpreter Python 3.12.14 +
torch 2.9.1+cu128; RTX 5080 16 GB, Windows. cwd `01-ПРОЕКТ` unless stated.

## 1. Product suite

| # | Command | Result | Status |
|---|---|---|---|
| 1 | `python -X faulthandler -m unittest discover -s tests -q` attempt 1 (pre-fix) | 1 412 tests, OK (1 skip) | **PASS** |
| 2 | same, attempt 2 (pre-fix) | exit `-1073741819`, Qt6Core.dll `0xC0000005` in `test_peer_incoming_qt._feed` | **BLOCKED (R-03)** |
| 3 | same, post-fix run 1 | exit `-1073741819`, same signature | **BLOCKED (R-03)** |
| 4 | same, post-fix run 2 | 1 412 tests, OK (1 skip) | **PASS** |
| 5 | same, post-fix run 3 | exit `-1073741819`, same signature | **BLOCKED (R-03)** |

5 attempts: **2 OK, 3 crashes**, all crashes in the same test. R-03 is a
pre-existing known issue (Stage 4); no new failure was introduced. The
intermittent crash is why the full suite is BLOCKED, not PASS.

| # | Targeted command | Result | Status |
|---|---|---|---|
| 6 | `python -m unittest tests.test_peer_incoming_qt -v` | Ran 24, OK | PASS |
| 7 | `python -m unittest tests.test_segment_worker_lifecycle -v` (new) | Ran 3, OK | PASS |
| 8 | `python -m unittest tests.test_peer_incoming_qt tests.test_audio_callback_offload tests.test_segment_length tests.test_incoming_capture -q` | Ran 57, OK | PASS |
| 9 | `python -m compileall -q app tools tests auraloom_stream` | exit 0 | PASS |

## 2. R-03 bisect

`stage5_suite_slice.py --count N` (first N discovered modules +
`test_peer_incoming_qt`): N=37 OK (547), 46 OK (671), 51 OK (739), 52 OK (747),
**53 crash** (repeated 4x: pre-fix, post-fix, keep-app, malloc-debug). Module
53 is `test_incoming_stream_locking`. Details in `R03_ROOT_CAUSE.md`.

## 3. Stage 5 runtime harnesses (real models/devices)

| # | Run | Result | Status |
|---|---|---|---|
| 10 | `stage5_models.py` inventory + SHA-256 | all local ASR/MT snapshots complete today; C: and B: hashes identical | PASS (inventory) |
| 11 | `stage5_asr_mt.py --repeats 3` | 11 stimuli x 3 ASR + 3 MT + 3 sequential; WER/CER 0; ASR+MT P50 360.7 ms | **PASS** |
| 12 | `stage5_vad.py` | 12 runs, endpoint 12/12, T2 P50 670 ms, 3 segments dropped by post-VAD gates | MEASURED |
| 13 | `stage5_playback.py --trials 3` | 5 pre-roll sizes x 3 requests + cancel: 0 chunk loss; underruns 65/5/9/0/0 | **PASS for the measurement** |
| 14 | `stage5_memory.py --cycles 5` | 5 load/unload cycles, threads stable, +288 MB VRAM and +574 MB RSS residual | MEASURED (residual) |
| 15 | `stage5_t7_route.py` | positive control 1.0; 28 physical endpoints, 0 accepted (best 0.409) | **UNVERIFIED (T7)** |

## 4. Flaky vs PASS

- The only flaky result is the full suite crash (R-03). It is reported as
  BLOCKED, never as PASS by retry.
- Everything marked PASS was deterministic in its run and is backed by a raw
  artifact under `B:\Auraloom-Stage5-Runtime-2026-12-11\raw\`.

## 5. Not run

- Human listening (Stage 6).
- A single-process full E2E - no interpreter on this stand has ASR+MT+ZONOS
  together (documented in `LATENCY_BUDGET.md`).
- Real GPU profile switching in Stage 5 (the last real run is the Stage 4
  soak: 19 switches, 10 cancels, 5 reloads, PASS for that run; the suite's
  profile tests pass on fakes).

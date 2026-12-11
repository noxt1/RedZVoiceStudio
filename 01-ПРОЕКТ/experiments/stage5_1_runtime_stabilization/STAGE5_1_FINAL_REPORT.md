# STAGE5_1_FINAL_REPORT - Runtime Stabilization & Physical Playback Gate

## 1. Identity

| Field | Value |
|---|---|
| Initial commit | `58b81936b7b923891015b1657578f863d42cb01f` (Stage 5 tip; verified `git rev-parse`) |
| Branch | `fix/stage5-1-runtime-stabilization-2026-12-11` |
| Final commit (code + docs) | `569ecebb3e54383653fef0dc4450f51af924cb21` |
| `main` | `9fc19e499c0b03758f12fd04cb092099884f1f98` - not touched, no push, no merge |
| App version | `2026.12.10-rc5.13` (`app/branding.py`) |
| Base check | `integration/stage5-full-pipeline-validation-2026-12-11` tip is also `58b8193`; no newer integration branch content exists. No discrepancy to record. |

Changed files: 19 tracked files modified (4 production modules: `app/live_client.py`,
`app/qtapp/live_engine.py`, `tools/live_translate.py`, `tools/packaging_rules.py`;
15 test modules), 2 new code/test files (`tools/run_test_suite.py`,
`tests/test_stage5_1_runtime.py`), and this report directory.

D-31/D-32: no contradiction found. The changes enforce D-31 (M3 mandatory, no
inline fallback) and leave D-32's bounded incoming queue policy intact.

## 2. Fixed defects

| ID | Fix | Evidence |
|---|---|---|
| R-03 (partial) | `_duck_timer` starts only in `start()` and stops in `stop()`/`shutdown()`; `_watchdog` stopped on `stop()`; `shutdown()` flushes deferred deletes + `gc.collect()` at a safe point; every test that creates a `LiveEngine` tears it down; GC-safe suite runner collects between tests | Plain suite still crashed 2/2, but 5/5 guarded full-suite runs passed (1432 tests, 1 pre-existing skip) |
| NA-01 | `synth_scheduler.py` added to `APP_TOOL_FILES`; the import in `live_translate.py` is mandatory and raises an explicit `ImportError` instead of falling back to inline synthesis | Present in the ONEDIR build; `health` shows a live M3 worker; deleting the module aborts startup |
| NA-02 | `incoming_speak` is routed outside `engine_lock` (it only enqueues); the engine emits `incoming_queued`; the GUI handles `busy` and `incoming_queued`, tracks pending incoming phrases and clears capture/watchdog only after the last one | Packaged simultaneous run: outgoing + incoming, 0 busy events, both completed |
| NA-03 | Real identity source `_incoming_active_seq` + exact-seq `cancel_incoming()`; queued jobs are removed and reported `incoming_done cancelled`; stop/cancel are wired; stale seq cannot hit a new task; registry pruned on completion | 17 Stage 5.1 regression tests + packaged `stop`/restart |
| NA-04 | `acquire()` raises `TtsCancelled` on cancel (never returns without the gate); `_TtsHold` releases only if it owns; `release()` verifies the owner thread | `tests/test_stage5_1_runtime.py` (cancel without owning, foreign release, hold releases once) |

## 3. Unfixed defects

- **R-03 root identity**: the freed QObject and the destroying thread are still
  not established. The QTimerEvent use-after-free is a hypothesis from one
  minidump, not proven. Plain `unittest discover` runs still crash; the guarded
  runner is the documented mitigation.
- **VRAM growth**: +1224 MB after 20 TTS load/unload cycles (leak vs
  fragmentation undecided). RSS +650.8 MB.
- **Physical T7**: unmeasured (no validated acoustic route).
- **Single-process T0->T7 / E2E**: still absent.

## 4. Per-direction results

| Dir | Result | Status |
|---|---|---|
| A R-03 | Reproduced (plain suite 2/2 crashes; slice 53); GC dependency proven (`gc.disable()` passes); timers/teardown fixed; 5 consecutive guarded full runs pass | **BLOCKED** (exact cause) / mitigation PASS |
| B NA-01..04 | All four fixed and unit-tested; NA-01/NA-02/NA-03 verified on the packaged engine | **PASS** (NA-03 full GUI stop not exercised) |
| C Packaging | Real ONEDIR build; scheduler present and live; engine from built app: load, outgoing, incoming, simultaneous, stop, restart, clean exit; GUI boots | **PASS** (GUI audio flow UNVERIFIED) |
| D T7 | NPA-1 referenced as a proposal; no accepted route (Nari silent R-07, speakers 0.39-0.41 < 0.8) | **BLOCKED** (documented) |
| E Memory | 20/20 soak cycles; threads stable; VRAM/RSS grow | **FAIL** (VRAM growth) |

## 5. Tests and actual results

- Plain full suite: **CRASH 0xC0000005** in 2/2 runs (logs kept).
- Slice 53: crash; with GC off: 760 tests OK; GC off + collect between tests: 4/4 OK.
- Guarded full suite: run02..run06 = **5 consecutive OK (skipped=1), exit 0**,
  1432 tests, ~79-97 s each, separate logs. run00 (runner bug) and run01
  (pre-freeze) are kept and labelled, not deleted.
- Targeted: 17 new regression tests; 63-test combined set; 206 tests across the
  14 touched LiveEngine test modules - all OK after the fixes.
- No test was disabled, no threshold changed, no retry-to-green.

## 6. Latency budget (recalculated from Stage 5 measurements, DERIVED)

From `experiments/stage5_full_pipeline_validation/results/latency_budget.json`:

| Bucket | endpoint (T2) | ASR+MT | TTS TTFA | device first take | end-of-speech -> T6 (derived) |
|---|---|---|---|---|---|
| short | 770 ms | 338.1 ms | 212.4 ms | 538.7 ms | 1301.5 ms |
| medium | 650 ms | 360.7 ms | 212.4 ms | 538.7 ms | 1208.6 ms |
| long | 690 ms | 673.2 ms | 212.4 ms | 538.7 ms | 1581.1 ms |

T7 is UNVERIFIED; the <=500 ms target is NOT MET (the VAD endpoint alone
exceeds it). These are DERIVED sums across two interpreters, not one-process
E2E, and the table uses pre-roll 250 ms as an assumption, not a product
default. No latency target was changed.

## 7. Measurement limits

- T6 is device-callback acceptance, never T7.
- The pre-roll harness feeds 44.1 kHz into a 48 kHz sink without resampling.
- GUI audio, QML interaction and real game routing were not exercised.
- One machine, one GPU, one Qt/PySide6 version (6.12.0).
- The memory harness does not cover PCM queues, cancellation or Engine state.

## 8. Risks

1. R-03 can still crash an unguarded test run; a future change may reintroduce
   GC-during-dispatch without the guarded runner.
2. VRAM growth over long sessions could end in an OOM; not resolved.
3. Incoming queue is capped at 3 with merging: bounded, but very long bursts
   are merged rather than all voiced.
4. `release()` now raises without ownership: a latent caller bug becomes
   visible instead of silently corrupting the gate.

## 9. Unverified

T7 on the owner's headset/game route; single-process T0->T7 E2E; packaged GUI
audio flow; memory beyond 20 cycles; cross-version update; manual Setup;
human quality (Stage 6 - not run).

## 10. Criteria

| Criterion | Status |
|---|---|
| R-03 cause documented or explicit risk | BLOCKED (risk recorded) |
| R-03 regression tests | PASS |
| Five consecutive full-suite runs | PASS (guarded runner; plain runs crash - documented) |
| No test disabled | PASS |
| Five runs stored separately | PASS |
| NA-01 scheduler in build and used | PASS |
| NA-02 incoming not silently lost | PASS |
| NA-03 stop/cancel correct | PASS (unit/engine; GUI stop UNVERIFIED) |
| NA-04 gate ownership | PASS |
| Packaging real ONEDIR | PASS |
| Engine lifecycle | PASS |
| Memory >= 20 cycles | PASS |
| Memory stability (no VRAM growth) | FAIL |
| T7 measured physically or impossibility documented | PASS (impossibility documented; T7 BLOCKED) |
| Latency budget recalculated | PASS (T7 UNVERIFIED) |
| Documentation matches code | PASS |

## 11. Verdict

**READY WITH CONDITIONS.**

Conditions (owner decisions, not taken here):
1. Accept the R-03 risk with the guarded runner, or fund a WinDbg/Qt-symbol
   investigation of the remaining native crash.
2. Decide what to do about the measured VRAM growth.
3. For T7: measure it on an audible wired route, or explicitly accept T6 as
   the temporary ceiling. The owner also decides any latency relaxation.

Stage 6 human listening was not run.

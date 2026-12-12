# WAVE1_D_RESULT - testing / benchmark infrastructure (Stream D, Wave 1)

| Field | Value |
|---|---|
| Package | `D_TESTING_INFRASTRUCTURE` |
| Branch | `wave1-d-testing-infra` |
| Worktree | `B:\Auraloom-Wave1\d` |
| Base SHA | `8de9f63` |
| Final code SHA | `a374f17` (`test(stream): add FakeTTSBackend and L1/L2 streaming test foundation`) |
| This report | committed after the code commit; `git log -1` on the branch shows it |
| Status | **L1/L2 infrastructure DELIVERED and green; L3-L5 NOT RUN** |
| Model / GPU / audio device | **none used** |
| Production code changed | **none** |

## 1. Result

`FakeTTSBackend` and the automated L1/L2 test foundation are implemented.
The Fake is a deterministic, scriptable TTS source with an event log and
fault injection; it runs on an injected clock, never imports torch, never
loads a model and never opens an audio device (proven in a fresh subprocess).
A companion harness models the bounded buffer, the playback callback
(underrun/tail taxonomy, single terminal lifecycle) and deterministically
interleaves producer and consumer.

**89 L1/L2 tests pass in ~0.5 s.** `compileall` passes. No production file,
no `auraloom_stream` file and no canonical document was touched.

## 2. Files delivered (all owned by Stream D)

| File | Purpose |
|---|---|
| `01-ПРОЕКТ/tests/fakes/__init__.py` | package exports |
| `01-ПРОЕКТ/tests/fakes/fake_tts_backend.py` | `FakeTTSBackend`, `FakeScenario`, `ChunkRow`, `FakeEvent`, `FakeStream`, `ManualClock`/`RealClock`, deterministic PCM, digests |
| `01-ПРОЕКТ/tests/fakes/stream_harness.py` | `ChunkBuffer` (TTS/captured/control policies), `PlaybackSink`, `drive()` |
| `01-ПРОЕКТ/tests/streaming/test_fake_backend.py` | the Fake's own contract (script, determinism, faults, restart, isolation) - 26 tests |
| `01-ПРОЕКТ/tests/streaming/test_stream_contracts.py` | L1 event sequence, ack monotonicity, cancel/flush, level honesty - 13 tests |
| `01-ПРОЕКТ/tests/streaming/test_chunk_assembly.py` | L2 assembly, cadence, pre-roll, underrun, backpressure, dropped frames, cleanup, lifecycle - 15 tests |
| `01-ПРОЕКТ/tests/streaming/test_cancel_flush.py` | L2 cancel at every checkpoint, flush, recovery, no hung tasks - 11 tests |
| `01-ПРОЕКТ/tests/streaming/test_error_recovery.py` | L2 error prefix, one terminal, recovery, no state leak - 9 tests |
| `01-ПРОЕКТ/tests/streaming/test_benchmark_record.py` | L1 `I-04` schema, honesty rules, aggregation, CLI - 15 tests |
| `01-ПРОЕКТ/tests/streaming/README.md` | levels, run commands, full behaviour-to-test matrix, reproducibility procedure |
| `01-ПРОЕКТ/tests/streaming/l3_l5_entrypoints.py` | L3-L5 status registry; refuses to run (exit 2) |
| `01-ПРОЕКТ/tools/benchmark_record.py` | `I-04` template, validator, digest, nearest-rank aggregation, CLI |
| `01-ПРОЕКТ/Documentation/REPORTS/PROPOSAL_D_TEST_INTERFACE_GAPS.md` | interface proposal for `I-01`..`I-04` (no contract doc edited) |

## 3. What `FakeTTSBackend` can simulate

- configurable first-chunk delay, cadence, and seeded jitter (reproducible);
- different chunk sizes, burst/slow phases, artificial gaps (underrun driver);
- capabilities `INCREMENTAL` / `CLAUSE` / `ONESHOT` switchable;
- injectable generation and decode errors at any row, gates (blocking point
  for cross-thread cancel), cancel at every checkpoint, flush, restart;
- completion, restart boundary events, one terminal event per generation;
- deterministic clock and `scenario`/`events` SHA-256 digests;
- configurable sample rate and codebook count;
- event log with `seq`, `t_ms`, `request_id`, `generation`, `index`, `frames`,
  `sample_offset`, `reason`, JSON `detail`.

## 4. What it cannot simulate

| Not possible | Owner / evidence needed |
|---|---|
| Real model compute, TTFA, RTF, VRAM | L3 - coordinator GPU window with a pinned model |
| Device/route timing, audible start, T7 | L4 - hardware session with the owner |
| Long-run drift, leaks, human preference | L5 - checkpointed soak + owner listening |
| Real OS scheduling / real-time glitches | only bounded with gates and join timeouts; not a timing measurement |
| B's exact frozen protocol | `I-01`..`I-03` are not frozen at this base; the Fake uses a structural protocol (see the proposal) |

**A L2 PASS never raises an L3/L4/L5 claim.** The level registry enforces
this: L3-L5 report `NOT RUN` and refuse to execute here.

## 5. Test results (exact commands)

From `01-ПРОЕКТ`:

```bat
python -m compileall -q app tools tests
:: exit 0 (two pre-existing SyntaxWarnings in app/live_tab.py:1068 and tools/fix_structure.py:41; not in Stream D files)

python -m unittest discover -s tests\streaming -t tests -q
:: Ran 89 tests in 0.48s - OK
```

| Suite | Tests | Result |
|---|---|---|
| `test_fake_backend.py` | 26 | OK |
| `test_stream_contracts.py` | 13 | OK |
| `test_chunk_assembly.py` | 15 | OK |
| `test_cancel_flush.py` | 11 | OK |
| `test_error_recovery.py` | 9 | OK |
| `test_benchmark_record.py` | 15 | OK |
| **Total** | **89** | **OK** |

Full repository suite (`python -m unittest discover -s tests -q`):

- run 1: exited `-1073741819` (`0xC0000005`, access violation) with no summary
  line - the pre-existing intermittent Windows crash recorded in the plan
  §2.4 and risk `R-03`. It is not a PASS and is not hidden here.
- run 2: `Ran 1275 tests in 68.9s - FAILED (failures=2, skipped=1)`.
  1275 = the documented 1186-test baseline + the 89 Stream D tests. Both
  failures are in `test_voice_navigation` and come from missing prompt
  reference audio in this checkout (`нет эталона для подсказки 1`; preview
  played 0 chunks) - unrelated to Stream D files. **No test under
  `tests/streaming/` failed.** The two runs are kept as they happened: one
  crash (`R-03`), one run with two environment-related failures.

No GPU, model or hardware test was run.

## 6. Required behaviours and what L1/L2 prove

| Behaviour | Proven by | Not proven |
|---|---|---|
| Chunk ordering | offsets contiguous, content position-addressable (`test_fake_backend.ScriptShape`, `test_stream_contracts.EventSequence`) | real generator order |
| No duplication | consumed offsets exactly once (`test_chunk_assembly.Assembly.test_no_duplication_no_loss_by_offsets`) | real backend |
| No data loss | assembled == exact script PCM; conservation delivered+residual+discarded == script (`test_chunk_assembly.Assembly.test_complete_stream_assembles_exactly`, `test_error_recovery.ErrorPrefix`) | real model audio |
| Cancellation | cancel after 0..N chunks, mid-delay, at hand-off, cross-thread (`test_cancel_flush.CancelAtEveryCheckpoint`, `NoHungTasks`) | cancel granularity on real compute (L3) |
| Flush | queued chunks cleared, tail discarded and accounted (`test_cancel_flush.Flush`) | real engine flush |
| Backpressure | full TTS buffer rejects, producer blocked, zero drops (`test_chunk_assembly.Backpressure`) | device callback pressure |
| Buffer cleanup | buffer empty and `cleared_frames` == residual after cancel/flush (`test_chunk_assembly.CleanupAndLifecycle`, `test_cancel_flush.Flush`) | production queue |
| Recovery after error | restart after error(s) yields a clean full stream, no flags leak (`test_error_recovery.Recovery`) | real backend restart |
| No hung tasks | gated cancel and error streams finish within a join bound (`test_cancel_flush.NoHungTasks`, `test_error_recovery.Recovery.test_no_hung_task_after_error`) | OS-level real-time |
| Playback lifecycle completion | exactly one terminal `completed`/`cancelled`/`failed` (`test_chunk_assembly.CleanupAndLifecycle`) | device playback |

The full behaviour-to-test matrix (including cadence, pre-roll, underrun,
dropped frames, event sequence, benchmark reproducibility) is in
`01-ПРОЕКТ/tests/streaming/README.md`.

## 7. Benchmark record (`I-04`) - schema example

`python tools\benchmark_record.py template --level L2` produces (abridged):

```json
{
  "record_version": 1,
  "level": "L2",
  "commit_sha": "8de9f63",
  "model": "none",
  "revision": "none",
  "generation_params": {"seed": 7, "temperature": "NOT MEASURED",
                        "max_tokens": "NOT MEASURED", "codebooks": 1,
                        "chunk_policy": "incremental 240-frame chunks"},
  "hardware": {"gpu": "NOT MEASURED", "cpu": "test-host",
               "ram_mb": "NOT MEASURED", "audio_devices": "none",
               "driver": "none", "shared_gpu_note": "no GPU used"},
  "warm_cold": "cold",
  "run_count": {"n": 1, "aggregation": "single run"},
  "p50": {"first_chunk_ms": 20.0, "inter_chunk_ms": 10.0},
  "p90": {"first_chunk_ms": 20.0, "inter_chunk_ms": 10.0},
  "p95": {"first_chunk_ms": 20.0, "inter_chunk_ms": 10.0},
  "ttfa_ms": "NOT MEASURED",
  "first_audible_ms": "NOT MEASURED",
  "cadence_ms": {"p50": 10.0, "p90": 10.0, "p95": 10.0},
  "underrun": {"count": 0, "frames": 0},
  "dropped": {"count": 0, "frames": 0},
  "total_duration_ms": 80.0,
  "ram_mb": "NOT MEASURED",
  "vram_mb": "NOT MEASURED"
}
```

The validator rejects: missing required fields, unknown levels, a L1/L2
record with a measured `first_audible_ms` or a VRAM number, a L3-L5 record
with `model: none`, unordered percentiles, and negative counters. `NOT
MEASURED` must be written explicitly; it is never inferred from another field.

## 8. Reproducibility

Same scenario + same seed -> identical digests (manual clock):

```
seed 11 -> scenario 68fb5815...cfe2, events 5598a890...8a32  (twice, equal)
seed 12 -> scenario c5df2418...2d4  (different, as expected)
```

Procedure: fix scenario and clock, record `backend.digest()` and
`benchmark_record.record_digest(record)`, re-run, compare. A differing digest
is recorded, never averaged away.

## 9. Interface gaps proposed (not blockers for L1/L2)

`PROPOSAL_D_TEST_INTERFACE_GAPS.md` asks the coordinator/Stream B for:
clock injection (G-1), cancellation handle with one-terminal guarantee (G-2),
flush distinct from cancel with residual accounting (G-3), the minimum event
schema (G-4), explicit backpressure results (G-5), playback lifecycle with a
single terminal (G-6), and the two `I-04` extensions `record_version`/`level`
(G-7). No contract document was edited.

## 10. Not run

- **L3** - no GPU window, no pinned real model in this worktree; the Fake is
  not real inference.
- **L4** - no audio device/acoustic route/owner session.
- **L5** - no soak window and no human listening.

## 11. Requests / blockers

1. Freeze `I-01`..`I-03` so the Fake and the contract tests can be re-bound to
   the real protocol (the current binding is structural).
2. Coordinator decision on the proposal items G-1..G-7.
3. The pre-existing full-suite `0xC0000005` crash belongs to `R-03`; it is not
   caused by Stream D but should not be hidden by retries.

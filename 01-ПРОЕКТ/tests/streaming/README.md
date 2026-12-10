# Stream D - streaming test infrastructure (L1/L2)

Owner: Stream D (test/benchmark infrastructure). This directory contains the
deterministic L1/L2 suites for the Streaming Engine work; `tests/fakes/` holds
the instruments. Nothing here is production code and nothing here proves
hardware behaviour.

**Rule: synthetic tests never replace hardware validation.** An L2 PASS does
not raise any L3/L4/L5 claim.

## Test levels (I-05)

| Level | Environment | Proves | Cannot prove |
|---|---|---|---|
| **L1** | pure Python, fake clock, no audio device | logic, schema, state machine, invariants | timing under load, audible behaviour |
| **L2** | `FakeTTSBackend`, deterministic delays, in-memory sink | cadence, buffering, backpressure, cancel/flush, underrun accounting, dropped frames, error recovery, event sequence | real model speed, real device timing, audible start |
| **L3** | pinned real model on the RTX 5080 | TTFA, first chunk, RTF, VRAM/RAM, cancel granularity on real compute | device playback, audible start |
| **L4** | real device + acoustic route | audible start, route latency, end-to-end | long-session stability, preference |
| **L5** | checkpointed 30/60-min runs + owner listening | drift, leaks, preference | statistical proof from small N |

L3-L5 are **NOT RUN** in this work package. Their entry points live in
`l3_l5_entrypoints.py` and refuse to run:

```
python tests/streaming/l3_l5_entrypoints.py --status   # JSON: all NOT RUN
python tests/streaming/l3_l5_entrypoints.py --run L4   # exit 2, no audio
```

## How to run

From `01-ПРОЕКТ`:

```bat
python -m unittest discover -s tests\streaming -t tests -q
python -m unittest discover -s tests\streaming -t tests -v
python -m compileall -q tests\fakes tests\streaming tools\benchmark_record.py
```

Single file:

```bat
python -m unittest discover -s tests\streaming -t tests -p "test_cancel_flush.py" -v
```

Benchmark record tool:

```bat
python tools\benchmark_record.py template --level L2 --out record.json
python tools\benchmark_record.py validate record.json
python tools\benchmark_record.py aggregate 12.1 10.9 11.4
```

No test in this directory loads a model, imports torch, opens an audio device
or needs a GPU. The no-torch rule is checked in a fresh subprocess
(`test_fake_backend.NoHeavyDependencies.test_no_torch_import_in_fresh_process`).

## Files

| File | Purpose |
|---|---|
| `tests/fakes/fake_tts_backend.py` | `FakeTTSBackend`, `FakeScenario`, `ChunkRow`, `FakeEvent`, `ManualClock`, deterministic PCM |
| `tests/fakes/stream_harness.py` | bounded `ChunkBuffer`, `PlaybackSink`, `drive()` deterministic interleaver |
| `tests/streaming/test_fake_backend.py` | the Fake's own contract: script shape, determinism, faults, restart, isolation |
| `tests/streaming/test_stream_contracts.py` | L1 event sequence, ack monotonicity, cancel/flush, level honesty |
| `tests/streaming/test_chunk_assembly.py` | L2 assembly, cadence, pre-roll, underrun, backpressure, dropped frames, cleanup, lifecycle |
| `tests/streaming/test_cancel_flush.py` | L2 cancel at every checkpoint, flush, recovery, no hung tasks |
| `tests/streaming/test_error_recovery.py` | L2 error prefix, single terminal, recovery, no state leak |
| `tests/streaming/test_benchmark_record.py` | L1 `I-04` schema, honesty rules, aggregation, CLI |
| `tools/benchmark_record.py` | `I-04` record template, validator, digest, percentile aggregation |
| `l3_l5_entrypoints.py` | L3-L5 status registry - NOT RUN here |

## Behaviour -> test matrix

Every test's docstring starts with its level (`L1 | ...`, `L2 | ...`) and the
behaviour it proves.

| Behaviour | Test(s) | Level |
|---|---|---|
| Time to first chunk | `test_fake_backend.ScriptShape.test_first_chunk_delay_and_cadence` | L1 |
| Cadence | `test_fake_backend.ScriptShape.test_first_chunk_delay_and_cadence`, `test_fake_backend.Determinism.test_jitter_stays_within_bounds`, `test_chunk_assembly.Assembly.test_cadence_follows_the_virtual_clock` | L1/L2 |
| Chunk ordering | `test_fake_backend.ScriptShape.test_pcm_is_position_addressable`, `test_stream_contracts.EventSequence.test_sample_offsets_are_contiguous_and_monotonic` | L1 |
| No duplication | `test_chunk_assembly.Assembly.test_no_duplication_no_loss_by_offsets` | L2 |
| No data loss | `test_chunk_assembly.Assembly.test_complete_stream_assembles_exactly`, `test_error_recovery.ErrorPrefix.test_error_prefix_is_intact` | L2 |
| Buffering / pre-roll | `test_chunk_assembly.PreRollAndUnderrun.test_pre_roll_defers_playback_start` | L2 |
| Backpressure | `test_chunk_assembly.Backpressure.test_backpressure_blocks_producer_without_dropping`, `...test_tts_buffer_rejects_instead_of_dropping`, `...test_control_buffer_rejects_when_full` | L2 |
| Cancellation | `test_fake_backend.Faults.test_cancel_before_start`, `...test_cancel_is_idempotent`, `test_cancel_flush.CancelAtEveryCheckpoint.test_cancel_at_every_checkpoint`, `...test_cancel_during_generation_delay_is_observed`, `...test_cancel_after_last_chunk_is_not_done`, `...test_cancel_before_first_chunk_leaves_no_audio`, `...test_double_cancel_keeps_one_terminal`, `test_stream_contracts.EventSequence.test_cancel_is_terminal_and_stops_chunks` | L1/L2 |
| Flush | `test_fake_backend.Faults.test_flush_records_discarded_frames`, `test_stream_contracts.EventSequence.test_flush_is_terminal_and_distinct_from_cancel`, `test_cancel_flush.Flush.test_flush_with_queued_and_in_flight`, `...test_cancel_takes_precedence_over_flush` | L1/L2 |
| Underrun | `test_chunk_assembly.PreRollAndUnderrun.test_burst_then_silence_causes_artificial_underruns`, `...test_steady_stream_has_no_underrun`, `...test_tail_callback_is_not_an_underrun`, `test_fake_backend.Faults.test_gap_is_recorded_and_advances_clock` | L2 |
| Dropped frames | `test_chunk_assembly.Backpressure.test_captured_buffer_drops_oldest_and_accounts` | L2 |
| Error recovery | `test_error_recovery.Recovery.test_recovery_after_restart_is_clean`, `...test_two_errors_then_success`, `...test_decode_error_recovers`, `...test_error_does_not_leak_cancel_flags`, `...test_error_after_cancel_is_not_reported` | L2 |
| Buffer cleanup | `test_chunk_assembly.CleanupAndLifecycle.test_buffer_cleanup_after_cancel`, `...test_drop_request_removes_only_that_request`, `test_cancel_flush.Flush.test_generator_close_mid_stream_accounts`, `test_fake_backend.Faults.test_close_before_start_releases_generation` | L2 |
| No hung tasks | `test_cancel_flush.NoHungTasks.test_cancel_from_another_thread_does_not_hang`, `...test_full_stream_in_thread_terminates`, `test_error_recovery.Recovery.test_no_hung_task_after_error` | L2 |
| Playback lifecycle completion | `test_chunk_assembly.CleanupAndLifecycle.test_playback_lifecycle_completes_exactly_once`, `...test_cancel_lifecycle_is_cancelled_not_completed` | L2 |
| Event sequence | `test_stream_contracts.EventSequence.test_completed_run_is_start_chunks_done`, `...test_sequence_numbers_strictly_increase`, `...test_exactly_one_terminal_per_generation_matrix`, `...test_restart_event_is_a_boundary_not_a_terminal`, `...test_terminal_is_not_repeated_by_later_pulls`, `...test_error_is_a_terminal_not_a_done` | L1 |
| Benchmark reproducibility | `test_fake_backend.Determinism.test_same_seed_same_script_and_events`, `...test_different_seed_differs`, `test_benchmark_record.Aggregation.test_digest_is_stable_and_content_sensitive`, `...test_nearest_rank_percentiles`, `Schema.test_template_is_valid` | L1 |

## Using the Fake

```python
from fakes.fake_tts_backend import FakeScenario, FakeTTSBackend, expected_pcm
from fakes.stream_harness import drive

backend = FakeTTSBackend(FakeScenario.jittery(seed=11, rows=12))
result = drive(backend, callback_frames=240)   # no device, no sleeps

assert result.lifecycle == "completed"
assert result.accounted_frames() == result.script_frames
assert result.delivers_expected_content()
```

Fault scenarios are plain data:

```python
scenario = FakeScenario.steady(rows=8).with_error_at(3)     # raises at row 3
scenario, gate = FakeScenario.steady(rows=4).with_gate_at(2)  # blocks at row 2
drive(backend, cancel_after=3)                                 # cancel mid-run
drive(backend, flush_after=2)                                  # flush mid-run
```

## Reproducibility procedure

1. Fix the scenario (`seed`, chunk sizes, delays, jitter, faults) and the
   clock (`ManualClock` for L1/L2).
2. Record `backend.digest()` (`scenario` + `events` SHA-256) and, for
   benchmark claims, `benchmark_record.record_digest(record)`.
3. Re-run: same seed + same scenario -> identical digests. A different digest
   means the environment changed something; record it, never average it away.
4. For benchmark records always fill the `I-04` fields (`tools/benchmark_record.py`);
   `NOT MEASURED` is written explicitly, never estimated from another field.

## What L1/L2 cannot prove

- Real model speed, TTFA/RTF, VRAM, cancel granularity on real compute (L3).
- Audible start, T7, route/device latency, end-to-end latency (L4).
- Long-run drift, leaks, human preference (L5).

Those remain `NOT RUN` until a coordinator GPU/hardware window and the owner's
listening session produce the evidence.

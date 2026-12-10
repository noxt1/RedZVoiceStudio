# WAVE2_FAKE_BACKEND_ALIGNMENT

How D's `FakeTTSBackend` was rebound to B's frozen `I-01`/`I-02`/`I-03`
contracts - no parallel protocol, no adapter that hides an incompatibility.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_FAKE_BACKEND_ALIGNMENT.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` |
| Sources | D `tests/fakes/**` from `c5d7983`; B `auraloom_stream/**` from `484ce90` |
| Tests | `tests/streaming/test_fake_backend_contract.py` (26), `tests/streaming/test_cancellation_model.py` (15) |
| Status | Rebinding implemented and tested (L1/L2); production integration NOT claimed |

Honesty statement: this is a test double. A PASS here proves the contract is
implementable and observable; it never proves a real model, GPU, device or
audible start (T7). L3-L5 remain `NOT RUN`.

---

## 1. What changed

| Old (D, `c5d7983`) | New (bound to B) | Why |
|---|---|---|
| `capabilities() -> dict` | `capabilities() -> BackendCapabilities` | one vocabulary |
| `stream(text, lang, params) -> Iterator[np.ndarray]` | `stream(text, lang, params, token) -> Iterator[AudioChunk]` | I-01/I-02 |
| own `cancel()`/`flush()` as the cancel path | B's `CancelToken` passed into `stream()`; the old events remain **fault drivers only** | one cancel mechanism |
| `load(reference: str, device)` | `load(cond: ConditioningArtifact, device)` | I-01 |
| `set_reference(path)` | `prepare_conditioning(ref, token)` + `set_conditioning(cond)` | I-01 |
| `warmup(lang) -> True` without audio | `warmup(lang, token)` produces synthetic PCM before returning True | I-01 B-6 |
| `stats() -> dict` | `stats() -> BackendStats` (`snapshot()` keeps the diagnostic dict) | I-01 |
| no `backend_id` | `backend_id = "fake"` | I-01 |
| no conditioning artifact | returns B's `ConditioningArtifact` (payload hidden from repr) | I-01/M-03 |

No class named `CancelToken`, `AudioChunk`, `StreamRequest`,
`BackendCapabilities` or `StreamMetrics` exists in `tests/fakes/**`.

`generation` is an event-log namespace, **not** a session lifecycle: the
session/request hierarchy is `CancellationManager`, and the Fake never creates
a competing one.

## 2. The 22 required scenarios

Each scenario is one test; `PASS` means it ran in this worktree on
`fix/wave2-contract-alignment-2026-12-10`.

| # | Scenario | Test | Level | Status |
|---|---|---|---|---|
| 1 | Session creation | `S01SessionCreation.test_session_creation` | L1 | PASS |
| 2 | StreamRequest | `S02StreamRequest.test_stream_request_fields_reach_the_backend` | L1 | PASS |
| 3 | AudioChunk sequence | `S03AudioChunkSequence.test_audio_chunk_sequence_is_the_contract_type` | L1 | PASS |
| 4 | Sequence numbers | `S04SequenceNumbers.test_sequence_numbers_strictly_increase` | L1 | PASS |
| 5 | First chunk / TTFA input | `S05FirstChunkTTFA.test_first_chunk_delay_is_observed_on_the_clock` | L1 | PASS |
| 6 | Cadence | `S06Cadence.test_cadence_between_chunks` | L1 | PASS |
| 7 | Pre-roll | `S07PreRoll.test_pre_roll_defers_playback_start` | L2 | PASS |
| 8 | Hold-back / ramp (declared in I-01) | `S08HoldBackRamp.test_hold_back_ramp_is_declared_and_honoured` | L1 | PASS |
| 9 | Backpressure | `S09Backpressure.test_backpressure_without_loss` | L2 | PASS |
| 10 | Underrun | `S10Underrun.test_underrun_taxonomy` | L2 | PASS |
| 11 | Duplicate chunks | `S11DuplicateChunks.test_duplicate_chunk_is_detected` | L2 | PASS |
| 12 | Lost chunks | `S12LostChunks.test_lost_chunk_is_detected` | L2 | PASS |
| 13 | Reordered chunks | `S13ReorderedChunks.test_reordered_chunks_are_detected` | L2 | PASS |
| 14 | Cancellation | `S14Cancellation.test_token_cancellation_is_terminal_and_stops_chunks`; `test_repeated_cancel_first_reason_wins` | L1/L2 | PASS |
| 15 | Flush | `S15Flush.test_flush_discards_unplayed_and_is_its_own_terminal` | L2 | PASS |
| 16 | Session end | `S16SessionEnd.test_session_end_is_one_done_and_exhaustion` | L1 | PASS |
| 17 | Backend errors | `S17BackendErrors.test_backend_error_is_terminal_and_recoverable` | L2 | PASS |
| 18 | Consumer errors | `S18ConsumerErrors.test_consumer_error_releases_the_generation` | L2 | PASS |
| 19 | Recovery | `S19Recovery.test_recovery_after_cancel_delivers_the_full_next_stream` | L2 | PASS |
| 20 | No hung tasks | `S20NoHungTasks.test_cross_thread_cancel_does_not_hang`; `test_full_stream_in_thread_terminates` | L2 | PASS |
| 21 | Resource release | `S21ResourceRelease.test_unload_cancels_and_releases` | L2 | PASS |
| 22 | Restart after session | `S22RestartAfterSession.test_restart_after_session_keeps_generations_isolated` | L1 | PASS |

Plus `ProtocolConformance`: the Fake is a structural `TTSBackend`, and
`plan_text` is the only planner.

## 3. ACK semantics in the harness

`stream_harness.AckTracker` is the only ACK producer and derives every ACK
from the playback sink (the harness `SinkLedger`):

- `registered` opens `(request_id, epoch)` and carries `frames=0`;
- `buffered` is a gauge and never feeds `played_ms`;
- `consumed` is cumulative device-taken frames = **T6**, never T7: the harness
  has no audible mark and reports `t7_frames == 0`.
- every ACK goes through B's `AckOrdering`; duplicates, seq regressions and a
  second post-terminal `consumed` are rejected, never applied.

`test_cancellation_model.AckAfterTerminal` proves a late ACK after a terminal
is accounted at most once and does not resurrect the session.

## 4. Determinism

`ManualClock` is the default (`RealClock` only for concurrency, capped). Same
scenario + seed -> identical script and event digests. No wall-clock sleep in
L1. Faults (duplicate/drop/reorder/error/gap/gate) are explicit script rows,
so a violation is never accidental.

## 5. What remains unproven

- Real TTS/GPU inference and VRAM (L3).
- Physical playback, T7 audible start, headset route (L4).
- Soak and human listening (L5).
- Whether the real production backend declares the same capabilities.

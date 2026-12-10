# Work Package D - Testing / Benchmark Infrastructure

| Field | Value |
|---|---|
| Package | `D_TESTING_INFRASTRUCTURE` |
| Stream | D - Test and benchmark infrastructure for the Streaming Engine |
| Status | **PREPARED - NOT LAUNCHED** |
| Proposed branch | `test/streaming-benchmark-infra-2026-12-10` |
| Proposed worktree | `..\wt-test-infra` |
| Base | `1bd96ede6560c2ef98407bfc543d2bb50c4a8f32` or the coordinator's integration branch at launch |
| Owner | one agent (Stream D) |
| Concurrent agents | max 1 in this stream; global max 4 |
| Depends on | Stream B `I-01`..`I-03` for interface-bound tests; can start taxonomy/schema/Fake immediately |
| Provides | `I-04` benchmark record schema, `I-05` test-level taxonomy, `FakeTTSBackend` |
| Blocks | B's L2 acceptance; any reproducible benchmark claim |

## 1. Mission

Build the testing and benchmark infrastructure that can prove the behaviour of
the Streaming Engine and of a generator backend **without confusing synthetic
tests with hardware validation**. Central artifact: `FakeTTSBackend` with
controlled synthetic chunk delay. Deliver a behaviour-to-test matrix, the five
test levels, the benchmark record schema and a reproducibility procedure.

## 2. Inputs

- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
  (§5 played_ms provenance, §8 adaptive buffer, §14 risks)
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md`
- `01-ПРОЕКТ/Documentation/TEST_RESULTS.md`, `TEST_PLAN.md`, `MANUAL_TEST.md`
- `01-ПРОЕКТ/tests/test_playback_metrics.py`,
  `tests/test_underrun_semantics.py`, `tests/test_playback_ack.py`,
  `tests/test_audio_queue_bounds.py`
- Stream B contracts (once frozen)

## 3. Scope (in)

1. **`FakeTTSBackend`** implementing `I-01`:
   - scripted chunk sequence: sizes, inter-chunk delay, jitter, burst/slow
     phases, silence, long gaps;
   - capabilities `INCREMENTAL` / `CLAUSE` / `ONESHOT` switchable;
   - deterministic clock and seed; event log (emit times, frames, request id);
   - injectable faults: exception at row N, decode error, stall, slow consumer,
     cancel at row/decode/hand-off, blocked producer;
   - configurable sample rate and codebook count;
   - no torch, no model, no device.
2. **Five test levels** with explicit definitions (below).
3. **Behaviour-to-test matrix**: behaviour -> level(s) -> what is proven ->
   what is *not* proven.
4. **Benchmark record schema** (`I-04`) and a validator.
5. **Reproducibility procedure**: same seed + same record fields -> same
   aggregate; record includes environment and noise sources.
6. **L1/L2 test suites**; L3-L5 scripts/harness entry points (not run here).

## 4. Scope (out)

- Fixing engine defects found by tests (reported to Stream B, not fixed here).
- Real model benchmarks (central GPU window, coordinator).
- Physical T7 setup (hardware session, coordinator + owner).
- Changing production code.

## 5. Forbidden

- Editing `auraloom_stream/**`, production code, `experiments/**`, or canonical docs.
- Presenting a synthetic test as hardware validation or a T7 measurement.
- Hiding failures with retries or aggregate averages.
- Downloading models or using CPML/XTTS artifacts.
- `git push`, merge, history rewriting.

## 6. Deliverables

| File | Content |
|---|---|
| `tests/fakes/fake_tts_backend.py` | The Fake, no torch, deterministic |
| `tests/fakes/__init__.py` | Package marker |
| `tests/streaming/test_fake_backend.py` | Fake's own contract tests (script, faults, determinism) |
| `tests/streaming/test_stream_contracts.py` | L1: event sequence, ack monotonicity, cancel/flush semantics |
| `tests/streaming/test_chunk_assembly.py` | L2: cadence, pre-roll, backpressure, underrun, dropped frames |
| `tests/streaming/test_cancel_flush.py` | L2: cancel at every checkpoint, residual accounting, exactly one terminal event |
| `tests/streaming/test_error_recovery.py` | L2: injected errors, recovery, no state leak |
| `tests/streaming/README.md` | Levels, how to run, what each proves |
| `tools/benchmark_record.py` | Schema + validation of `I-04` records |
| `REPORT_D.md` (this directory) | Result, evidence, not run, next |

## 7. Test levels (`I-05`)

| Level | Name | Environment | Proves | Cannot prove |
|---|---|---|---|---|
| **L1** | Unit / contract | pure Python, fake clock, no audio device | Logic, schema, state machine, invariants | Timing under load, audible behaviour |
| **L2** | Synthetic audio / chunk assembly / cancellation | `FakeTTSBackend`, deterministic delays, in-memory sink | Cadence, buffering, backpressure, cancel/flush, underrun accounting, dropped frames, error recovery, event sequence | Real model speed, real device timing, audible start |
| **L3** | Real GPU inference | Pinned real model on RTX 5080 | TTFA, first chunk, RTF, VRAM/RAM, cancel granularity on real compute | Device playback, audible start |
| **L4** | Physical T7 / e2e playback | Real device + acoustic route | Audible start, route latency, end-to-end | Long-session stability, preference |
| **L5** | Long soak / human listening | 30/60-min checkpointed runs; owner listening | Drift, leaks, preference | Statistical proof from small N |

**Rule: synthetic tests never replace hardware validation.** A L2 PASS does not
raise any L4/L5 claim.

## 8. Test-level selection by change type

| Change type | Required levels |
|---|---|
| Python logic (no audio) | **L1** |
| Queues / audio assembly | **L1 + L2** |
| Generator / backend | **L1 + L2 + L3** |
| Physical playback | **L1 + L2 + L4** |
| Control integration build | **full set** incl. soak and human listening (L5) |

GPU and T7 runs are centralized in the coordinator's run windows, never run in
parallel by several agents. Long runs stay required but move to checkpoints
(see the main plan §10).

## 9. Behaviours the Fake must be able to prove

| Behaviour | How the Fake drives it | Level |
|---|---|---|
| Time to first chunk | scripted first delay | L2 |
| Cadence | per-chunk delays + jitter | L2 |
| Buffering / pre-roll | burst then silence | L2 |
| Backpressure | fast producer, slow sink | L2 |
| Cancellation | cancel at row / decode / hand-off / after start | L2 |
| Flush | flush with queued and in-flight chunks | L2 |
| Underrun | sink faster than chunks | L2 |
| Dropped frames | bounded buffer overflow | L2 |
| Error recovery | exception at N, then healthy chunks | L2 |
| Event sequence | full event log assertion | L1/L2 |
| Benchmark reproducibility | same seed -> identical record | L1 |

## 10. Benchmark record (`I-04`) - required fields

Every benchmark record contains:

| Field | Rule |
|---|---|
| `commit_sha` | Exact commit the code ran from |
| `model` / `revision` | Model id and pinned revision, or `none` for synthetic |
| `generation_params` | Seed, temperature, max tokens, codebooks, chunk policy |
| `hardware` | GPU, CPU, RAM, audio devices, driver; shared-GPU note |
| `warm_cold` | `warm` or `cold`, with cache state |
| `run_count` | N and aggregation method |
| `p50` / `p90` / `p95` | Per metric, never merged across buckets |
| `ttfa_ms` | T3-T2 only |
| `first_audible_ms` | T7 only; `NOT MEASURED` if no acoustic detection |
| `cadence_ms` | Callback/chunk interval distribution |
| `underrun` / `dropped` | Counts and frames; never silently aggregated |
| `total_duration_ms` | Full playback or generation window |
| `ram_mb` / `vram_mb` | Process values where available; device values labelled |

Rules: TTFA is never presented as end-to-end latency; T6 is never T7; a
`NOT MEASURED` field is written explicitly, never estimated from another field.

## 11. Interfaces

- **Provides:** `I-04`, `I-05`, `FakeTTSBackend`.
- **Consumes:** `I-01` backend protocol, `I-02` chunk/metrics schema, `I-03`
  ack/cancel/flush.
- **Change process:** if a test needs an interface change, D requests it from
  the coordinator; D never changes B's protocol to make a test pass.

## 12. File ownership

May create: `tests/fakes/**`, `tests/streaming/**`,
`tools/benchmark_record.py`, `REPORT_D.md`.

Must not edit: `auraloom_stream/**`, `tools/tts_backends.py`,
`tools/live_translate.py`, `app/**`, `experiments/**`, canonical docs.

## 13. Readiness criteria

- [ ] Fake supports every behaviour in §9 and is deterministic.
- [ ] Every test names the behaviour it proves and its level.
- [ ] L1/L2 suites pass on the frozen contracts.
- [ ] Benchmark schema validates a good record and rejects a missing field.
- [ ] A documented run reproduces the same aggregate from the same seed.
- [ ] L3/L4/L5 entry points exist and say clearly that they were not run here.
- [ ] No torch import in L1/L2.
- [ ] Coordinator review completed.

## 14. Risks

| Risk | Mitigation |
|---|---|
| Fake too simple and tests pass trivially | Fault injection and adversarial timing in the Fake's own tests |
| Synthetic PASS read as hardware PASS | Level column and explicit "cannot prove" per level |
| Flaky timing tests | Fake clock, tolerances, no wall-clock sleeps where avoidable |
| Benchmark numbers not comparable | Mandatory `I-04` fields and pinned environment |
| Overlap with B's tests | Ownership table: D owns test infra, B owns engine tests |

## 15. Report format (`REPORT_D.md`)

Header (branch, base/final SHA), what the Fake can/cannot simulate, test results
with exact commands, benchmark schema example, what was not run (L3-L5),
coordinator requests.

## 16. Handoff

B consumes the Fake for L2; the coordinator uses the level matrix to decide
which claims may be reported after each run.

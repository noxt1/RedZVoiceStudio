# WAVE1_TEST_COVERAGE_MATRIX

Verification of the tests claimed by Wave 1 B and D, plus what the suites do
and do not prove. Every PASS below comes from a run in this review session, in
the branch's own worktree - never from an agent's report.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE1_TEST_COVERAGE_MATRIX.md` |
| Review branch | `review/wave1-architecture-consolidation-2026-12-10` |
| Interpreter | Python 3.14.7 (GUI suite interpreter) |
| Worktrees | B `B:\Auraloom-Wave1\b`, D `B:\Auraloom-Wave1\d`, review `B:\Auraloom-Wave1\review` |
| Status vocabulary | `PASS` / `FAIL` / `NOT RUN` / `BLOCKED` / `UNVERIFIED` |
| Levels | L1 unit/contract, L2 synthetic audio, L3 GPU, L4 hardware T7, L5 soak/listening (`I-05`) |

---

## 1. Claimed vs actual

| Claim | Source | Claimed | Actually run here | Result | Classification |
|---|---|---|---|---|---|
| B L1 contract suite | B report / contracts §13 | 64 | **64** (`python -m unittest tests.test_auraloom_stream_contracts`) | **OK**, 0.005 s, exit 0 | **PASS** |
| B related production modules | B report | 186 | **122** (`test_audio_queue_bounds, test_playback_metrics, test_playback_ack, test_incoming_queue_bounds, test_playback_teardown, test_playback_retention`) | **OK**, 1.334 s, exit 0 | **PASS** (count claim wrong) |
| B compileall | B report | pass | `python -m compileall -q auraloom_stream tests/test_auraloom_stream_contracts.py` | exit 0 | **PASS** |
| D L1/L2 suite | D report | 89 | **89** (`python -m unittest discover -s tests\streaming -t tests -q`) | **OK**, 0.465 s, exit 0 | **PASS** |
| D compileall | D report | pass | `python -m compileall -q app tools tests` | exit 0 | **PASS** |
| Full product suite | B/D reports, docs | green | `python -m unittest discover -s tests -q` in the review worktree (base `8de9f63`) | **exit -1073741819 (`0xC0000005`), 2/2 runs**, no summary | **BLOCKED** by R-03 - not PASS |
| `test_voice_navigation` | D report (2 failures) | 2 failures | `python -m unittest tests.test_voice_navigation -q` on base | 9 tests, **2 failures** (missing prompt audio) | **FAIL (pre-existing, environment)** |

**Discrepancy:** B's "186 related tests" is arithmetically `64 + 122`. The six
related production modules run **122** tests. The correct statement is:
"64 new L1 tests + 122 related production tests = 186 OK". This is a
documentation error in `WAVE1_B_RESULT.md` and `STREAMING_ENGINE_CONTRACTS.md`
§13, not a test failure.

---

## 2. Overlap and duplication between B and D

| Dimension | B (64) | D (89) | Overlap |
|---|---|---|---|
| Files | `tests/test_auraloom_stream_contracts.py` | `tests/streaming/*` | None - different directories and modules |
| Imports | `auraloom_stream.core.*` | `tests/fakes/*`, `streaming.*` | None |
| Concepts | Buffer math, ACK ordering, FSM, lifecycle, cancel token, privacy lint | Fake script/faults, chunk assembly, harness buffer, playback sink, underrun taxonomy, benchmark schema | Conceptual only (both model a bounded buffer and a single terminal event); no duplicated test code or assertions |
| Dependency | None on D | None on B (structural Fake) | D's Fake should later be rebound to B's contracts (D-FAKE-1) - then D's L2 tests become the consumer of B's L1 contract |

No test is counted twice. The 122 related production tests are pre-existing
product tests, not new Wave 1 tests.

---

## 3. What each suite actually proves

### 3.1 B L1 (64)

- Sink names equal current `SinkLedger` names; routing roles; request-id format.
- `SynthParams` immutability and insertion-order-independent digest.
- `AudioChunk` metadata validation; ingress sanitizer repairs NaN/inf/dtype/
  stereo/range; reference signature tracks size/mtime; missing reference is not
  an exception.
- Capability validation and `plan_text` for INCREMENTAL/CLAUSE/ONESHOT;
  structural fake satisfies the protocol; registry.
- Conditioning key components, idempotent release, stats, nested payload bytes.
- Cancel first-reason-wins, session hierarchy, sink targeting, bounded
  registry, finished request stays valid for its holder.
- Buffer time-based capacity and bytes, watermarks, pre-roll, overflow,
  FSM derivation.
- Rate-candidate order (matches `LiveEngine.PLAYBACK_RATES`), one owner per
  sink, config validation.
- Request FSM transitions, terminal outcomes, merge policy, priority
  selection, credit window.
- T0-T9 write-once/monotonic/derive, TTFA = T3-T2, T6 never T7, legacy aliases,
  privacy lint.
- Lifecycle FSM, attempt-generation staleness, frozen switch-step order,
  bounded switch policy.
- ACK validation, registered barrier, per-sink seq, consumed monotonicity,
  stale epoch, seal + one final consumed; cancel/flush/receipt/stream-end
  validators; error record privacy.

Not proven: any real backend, device, GPU, concurrency of the components
(the modules are contracts/protocols, not implementations).

### 3.2 D L1/L2 (89)

- Determinism: same seed -> identical scenario/event digests; jitter bounded;
  no wall-clock sleep with `ManualClock`.
- Script shape: first-chunk delay, cadence, chunk sizes, contiguous sample
  offsets, capability-driven chunking, configurable rate/codebooks.
- Faults: error at row, decode error distinct, gap recorded, cancel before
  start, idempotent cancel, flush discarded frames, generator close, close
  before start, gate timeout.
- Assembly: exact PCM assembled, no duplication/loss by offsets, cadence,
  pre-roll, artificial underrun, tail not underrun, backpressure without
  drops, captured drop-oldest accounting, control reject.
- Cancel/flush: cancel after 0..8 chunks, cancel during delay, cancel after
  last chunk, cancel before first chunk, double cancel, flush with queued and
  in-flight, cancel precedence, close mid-stream accounts, recovery after
  cancel, cross-thread cancel without hang, full stream in thread.
- Error recovery: prefix intact, single terminal, failed lifecycle, restart
  clean, two errors then success, decode recovery, no flag leak, error after
  cancel not reported, no hung task.
- Benchmark schema: template valid, missing field, unknown level, L1/L2
  audible-start rejected, level/model contradictions, percentile ordering,
  metric-set match, negative counters, explicit `NOT MEASURED`, TTFA vs T7
  separate, hardware/generation completeness; nearest-rank aggregation, empty
  rejected, digest stability, CLI round-trip.
- Level honesty: L3-L5 report NOT RUN and refuse to run.

Not proven: real model speed/RTF/VRAM, device timing/audible start, long-run
drift, human preference.

---

## 4. Gaps inside the D Fake (Phase IV check)

| Behaviour from the package | Covered? | Evidence / gap |
|---|---|---|
| Determinism / seeded digests | Yes | `Determinism.*` |
| Chunk sequence / ordering | Yes | `ScriptShape`, `EventSequence` |
| Duplication / loss | Yes | offset + `expected_pcm` assertions |
| Reordering | Partly | offsets are asserted monotonic; no test feeds a reordered chunk to the buffer |
| Cadence / first-chunk delay | Yes | `ScriptShape`, `Assembly.test_cadence_follows_the_virtual_clock` |
| Pre-roll | Yes | `PreRollAndUnderrun.test_pre_roll_defers_playback_start` |
| Underrun | Yes | `burst_then_silence`, steady, tail |
| Backpressure | Yes | `Backpressure.*` |
| Cancellation | Yes | `CancelAtEveryCheckpoint.*`, `NoHungTasks` |
| Flush | Yes | `Flush.*`, `EventSequence.test_flush...` |
| Recovery | Yes | `Recovery.*` |
| Backend exceptions | Yes | `Faults.*`, `ErrorPrefix` |
| Consumer errors | **No** | No fault injection into the sink/consumer path (e.g. callback raising) |
| No hung tasks | Yes (bounded) | thread join bounds; OS-level real-time not proven |
| Resource release | Yes | generator close/release, buffer cleanup |
| Concurrent access | **Thin** | only cross-thread cancel; no concurrent push/read or two-producer test |
| Timeouts | Yes | gate timeout |
| Session lifecycle | Yes | one terminal per generation, restart boundary |
| Clock injection without wall-clock flakiness | Yes | `ManualClock` default; a `mock` proves no `time.sleep` in L1 |

---

## 5. Classification

| Suite | Level | Status |
|---|---|---|
| B contract tests | L1 | **PASS** (64) |
| B related production tests | L1 | **PASS** (122) |
| B compileall | - | **PASS** |
| D streaming tests | L1/L2 | **PASS** (89) |
| D compileall | - | **PASS** |
| Full product suite | L1/L2 | **BLOCKED** by R-03 (`0xC0000005`) |
| `test_voice_navigation` | L1 | **FAIL** (pre-existing environment) |
| A / C documents | - | **NOT RUN** - documentation only, no code |
| L3 GPU inference | L3 | **NOT RUN** |
| L4 T7 / device | L4 | **NOT RUN** |
| L5 soak / listening | L5 | **NOT RUN** |
| Prefix quality advantage | L5 | **UNVERIFIED / INCONCLUSIVE** |

No PASS above is raised to a higher level, and no test count was taken from a
report without re-running it.

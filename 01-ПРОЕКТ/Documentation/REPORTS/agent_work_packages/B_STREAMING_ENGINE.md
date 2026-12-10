# Work Package B - Auraloom Streaming Engine

| Field | Value |
|---|---|
| Package | `B_STREAMING_ENGINE` |
| Stream | B - Independent streaming infrastructure (`auraloom_stream`) |
| Status | **PREPARED - NOT LAUNCHED** |
| Proposed branch | `feat/streaming-engine-contracts-2026-12-10` |
| Proposed worktree | `..\wt-streaming-engine` |
| Base | `1bd96ede6560c2ef98407bfc543d2bb50c4a8f32` or the coordinator's integration branch at launch |
| Owner | one agent (Stream B) |
| Concurrent agents | max 1 in this stream; global max 4 |
| Depends on | Coordinator approval of `I-01`..`I-06`; Stream D `I-05` for test levels |
| Provides | `I-01` backend protocol, `I-02` chunk/metrics schema, `I-03` ack/cancel/flush semantics |
| Blocks | A's generator adapter acceptance; C's generator-to-engine experiments; D's L1/L2 suites |

## 1. Mission

Build Auraloom's own streaming infrastructure as **one control plane that
absorbs the existing mechanisms**, not a second one beside them. The first pass
is deliberately limited to **architecture and contracts**: module ownership,
interfaces, FSMs, event schemas and the absorption table. No production audio
path change in the first pass.

Study first:
`AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md` and
`AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW.md` (both outside git, provisional),
`STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`, `STAGE_2_ARCHITECTURE_REVIEW.md`,
the Stage 3 M1/M1.1 reports (`STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION.md`,
`STAGE_3_M1_1_STREAMING_READINESS.md`), the Step 1-5 reports, and the current
code: `_TtsGate`, `Engine.gen`, `_tts_seq`, `_incoming_floor`,
`MicBridge._stream_q/_mon_q`, `LiveEngine._play_queue/_incoming_q`.

## 2. Inputs

- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_STEP_1_INSTRUMENTATION.md` .. `STAGE_3_STEP_5_INCOMING_PLAYBACK_CORRECTNESS.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_M1_PLAYBACK_ACK_RUNTIME_VERIFICATION.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_M1_1_STREAMING_READINESS.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`
- `01-ПРОЕКТ/Documentation/ARCHITECTURE.md`, `DECISIONS.md` (D-16..D-35)
- Code (read-only until the implementation phase): `tools/live_translate.py`,
  `tools/synth_scheduler.py`, `tools/tts_backends.py`, `app/mic_bridge.py`,
  `app/qtapp/live_engine.py`, `app/audio_queue.py`, `app/playback_ack.py`,
  `app/playback_metrics.py`
- External: `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`,
  `AURALOOM_STREAMING_ENGINE_INTEGRATION_REVIEW.md` (provisional, not project
  state)

## 3. Scope (in) - first pass

1. **Module contracts for all eight components:** `TTSBackend`,
   `VoiceConditioningCache`, `StreamingScheduler`, `AudioChunkBuffer`,
   `AudioPlayback`, `StreamMetrics`, `CancellationManager`, `ModelLifecycle`.
2. **Absorption table:** every existing mechanism -> new owner -> wrap/keep/
   adapt/retire -> migration phase. Rule: exactly one owner per resource per
   phase (gate, generation, queue, playback, conditioning, metrics).
3. **Single playback owner per sink** design: the four physical hosts
   (`MicBridge` cable/monitor, `LiveEngine` fallback playback/incoming) map to
   logical sinks without duplicating their queues.
4. **ACK / cancel / flush semantics:** additive IPC v3, `played_ms` only from
   the device callback, `buffered_ms` as credit, monotonic per
   `(request_id, epoch)`, exactly one terminal event, chunk-in-flight after
   cancel rejected by offset.
5. **Backpressure:** bounded buffers in time and elements, explicit overflow
   policy per class (captured / TTS / control), no blocking in the audio
   callback.
6. **Lifecycle FSM:** cancel-before-switch, attempt generation, gate acquire
   with cancel token and timeout, READY only after real warm-up.
7. **Contract tests (L1)** and the Fake-based L2 test plan (with Stream D).
8. **Migration phases M0-M6** with acceptance gates.

## 4. Scope (out) - first pass

- Any change to the production audio path, IPC, `MicBridge`, `LiveEngine`,
  `live_translate.py` or `tts_backends.py`.
- Scheduler/adaptive-buffer/single-owner implementation (later phases after
  contract approval).
- Prefix-decoder integration (Stream C, and only after its evidence).
- Model/weight changes, downloads, tuning, training.

## 5. Forbidden

- A second control plane: new generation counter, queue cap, playback deque or
  ledger next to an existing owner without declaring the old one replaced.
- Editing Stream A/C/D files, canonical docs, `main`.
- Reporting `queued` as `played`, `T6` as `T7`, or `TTFA` as end-to-end.
- Hiding underruns, drops or failed requests in aggregates.
- Production integration of the prefix decoder.
- `git push`, merge, history rewriting.

## 6. Deliverables

First pass (documentation + contract-only code):

| File | Content |
|---|---|
| `Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md` | Ownership, interfaces, FSMs, absorption table, migration phases |
| `auraloom_stream/__init__.py` | Package marker; no production import yet |
| `auraloom_stream/core/types.py` | `StreamRequest`, `AudioChunk`, `SynthParams`, sinks, enums |
| `auraloom_stream/core/backend.py` | `TTSBackend` protocol + `BackendCapabilities` (adapted from the existing contract) |
| `auraloom_stream/core/conditioning.py` | `VoiceConditioningCache`, `ConditioningArtifact` contracts |
| `auraloom_stream/core/scheduler.py` | Priority/credit/lookahead/preemption contract |
| `auraloom_stream/core/buffer.py` | `AudioChunkBuffer` pre-roll/watermark/underrun contract |
| `auraloom_stream/core/playback.py` | One-owner-per-sink contract |
| `auraloom_stream/core/metrics.py` | `StreamMetrics` T0-T9 + privacy rules |
| `auraloom_stream/core/cancellation.py` | `CancellationManager`, `CancelToken`, reasons |
| `auraloom_stream/core/lifecycle.py` | `ModelLifecycle` FSM + attempt generation |
| `auraloom_stream/core/transport.py` | Additive `ack`/`cancel`/`flush` schemas |
| `tests/test_auraloom_stream_contracts.py` | L1 contract tests |
| `REPORT_B.md` (this directory) | Result, evidence, not done, next |

Later phases (not this pass): adapter work in `tools/tts_backends.py`,
`tools/live_translate.py`, `app/mic_bridge.py`, `app/qtapp/live_engine.py`,
`app/audio_queue.py`, `app/playback_ack.py`, `app/playback_metrics.py`.

## 7. Interfaces

- **Provides:** `I-01` (backend protocol + capabilities), `I-02` (chunk and
  metrics schema), `I-03` (ack/cancel/flush).
- **Consumes:** `I-04` benchmark record, `I-05` test levels, `I-07` generator
  capabilities from Stream A.
- **Change process:** the coordinator freezes `I-01`..`I-03` before any other
  stream implements against them. Breaking changes need a new `I-xx` version
  and coordinator approval.

## 8. File ownership

May create: `auraloom_stream/**`, `tests/test_auraloom_stream_contracts.py`,
`Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`, `REPORT_B.md`.

Must not edit: `experiments/zonos_prefix_streaming/**`,
`experiments/voice_engine_cleanroom/**`, `tests/fakes/**`,
`tests/streaming/**`, `tools/benchmark_record.py`, canonical
`Documentation/*.md`, `main`.

In later phases, B is the only stream allowed to edit the production adapters
listed in section 6 - and only after the coordinator opens that phase.

## 9. Tests and evidence

| Level | What | Required |
|---|---|---|
| L1 unit/contract | types, capability planning, cancel token, ack monotonicity, buffer math, FSM transitions | yes |
| L2 synthetic audio/chunk assembly | FakeTTSBackend: cadence, pre-roll, backpressure, cancel/flush, underrun, dropped frames, error recovery, event sequence | yes, with Stream D |
| L3 real GPU inference | backend load/stream/cancel with the real model | only in the central GPU window |
| L4 physical T7/e2e playback | audible start on the real route | hardware window only |
| L5 long soak / human listening | 30/60-min drift; blind listening | checkpointed, owner-run |

Every test states the behaviour it proves. Synthetic tests never replace
hardware validation. Benchmark records use `I-04`.

## 10. Readiness criteria (first pass)

- [ ] All eight components have an owner, a contract, invariants and failure
      modes.
- [ ] The absorption table covers every mechanism listed in `STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` §4 with a phase.
- [ ] Exactly one owner per resource per phase; no second control plane.
- [ ] `played_ms` provenance matches D-16/D-23/D-26; `T6 != T7`.
- [ ] Cancel-before-switch FSM includes drain timeout, gate timeout and stale
      attempt guard.
- [ ] ACK/cancel/flush schemas are additive and versioned.
- [ ] L1 tests pass; L2 plan is executable with Stream D's Fake.
- [ ] No production import and no production behaviour change in this pass.
- [ ] Coordinator review completed.

## 11. Risks

| Risk | Mitigation |
|---|---|
| Second control plane | Absorption table + one-owner rule + review |
| `played_ms` computed from push | Ledger is the only source; invariant tests |
| Gate held during model load | Cancel-before-switch, token in acquire, timeout |
| Mixed sample-rate accounting | `sample_rate` and `epoch` in every record; rescale tests |
| Callback blocked by locks | No I/O, no heavy locks, `take_into` only |
| Hidden underruns | Taxonomy (real / partial / tail / idle) and no aggregate masking |
| Contract churn while A/C/D work | Freeze at Gate 0/1; changes through coordinator |

## 12. Report format (`REPORT_B.md`)

Header (branch, base/final SHA, date), contracts delivered, absorption decisions,
invariants proven by which test, what is not implemented, hardware not run,
contract change requests, next phase.

## 13. Handoff

The coordinator reviews the contracts and either freezes them or sends them
back. Only after freeze may A implement a generator against them, D write L2
tests and C plan generator-to-engine experiments.

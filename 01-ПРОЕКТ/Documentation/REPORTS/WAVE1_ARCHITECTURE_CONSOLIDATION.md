# WAVE1_ARCHITECTURE_CONSOLIDATION

Wave 1 architecture review of the four parallel agent streams (A voice
generation, B streaming contracts, C prefix research, D testing
infrastructure) for Auraloom.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE1_ARCHITECTURE_CONSOLIDATION.md` |
| Review branch | `review/wave1-architecture-consolidation-2026-12-10` |
| Review worktree | `B:\Auraloom-Wave1\review` |
| Base | `8de9f63` (`docs(plan): record Stage 3.1 human gate INCONCLUSIVE and prepare four agent streams`) |
| Date | 2026-12-10 |
| Coordinator | this review session (subagent), local commits only |
| Companion documents | `WAVE1_INTERFACE_DECISIONS.md`, `WAVE1_OWNERSHIP_MATRIX.md`, `WAVE1_OPEN_RISKS.md`, `WAVE1_INTEGRATION_PLAN.md`, `WAVE1_TEST_COVERAGE_MATRIX.md` |
| Verdict | **APPROVED WITH CONDITIONS** |

> **Honesty statement.** Nothing was merged, pushed or rewritten. `main` was not
> touched. The four agent branches were read as they are; every test number in
> this document was produced by a run in this session or is explicitly labelled
> as a report claim. No GPU, audio device or hardware run backs any statement
> here. `ROADMAP.md` remains the single strategic plan; this document does not
> compete with it.

---

## 1. Method

1. Read from the `8de9f63` checkout: `Documentation/README.md`, `AGENTS.md`,
   `CONTRIBUTING_AI.md`, `PROJECT_STATUS.md`, `ROADMAP.md`, `ARCHITECTURE.md`,
   `TEST_RESULTS.md`, `RESEARCH_INDEX.md`, `DECISIONS.md`, plus
   `REPORTS/AGENT_PARALLEL_WORK_PLAN.md` and the four
   `REPORTS/agent_work_packages/*.md`.
2. For every branch: `git status`, `HEAD`, parent chain, `merge-base` with
   `8de9f63`, commit list, `diff --stat`, full changed-file list, and the full
   content of every changed file (every change is a new file; there is no
   modified or deleted file on any branch).
3. Cross-checked each branch against its work package (declared scope, file
   ownership, forbidden actions).
4. Ran the fast, declared checks in the respective worktrees (section 7).
5. Consolidated interfaces, ownership, risks, integration order and test
   coverage into the five companion documents.

---

## 2. Branch verification

All four branches are linear descendants of `8de9f63`
(`merge-base == 8de9f63`), with clean working trees and no commits outside
their own branch.

| Stream | Worktree | Branch | HEAD (verified) | Expected | Commits | Files changed | Insertions |
|---|---|---|---|---|---|---|---|
| A | `B:\Auraloom-Wave1\a` | `wave1-a-voice-generation` | `ed1d3a7` | `ed1d3a7` | 1 | 3 | +1184 |
| B | `B:\Auraloom-Wave1\b` | `wave1-b-streaming-contracts` | `484ce90` | `e0c0915`→`484ce90` | 2 (`e0c0915`, `484ce90`) | 16 | +4515 |
| C | `B:\Auraloom-Wave1\c` | `wave1-c-prefix-research` | `b0b5930` | `c6962f9`→`b0b5930` | 2 (`c6962f9`, `b0b5930`) | 4 | +730 |
| D | `B:\Auraloom-Wave1\d` | `wave1-d-testing-infra` | `c5d7983` | `a374f17`→`c5d7983` | 2 (`a374f17`, `c5d7983`) | 15 | +3648 |

Scope check (`git diff --diff-filter=M/D 8de9f63..HEAD`): **no modified file, no
deleted file on any branch** - every branch only adds files. Every added file
falls inside the area its work package declares (with the deviations noted
below). No branch touched `main`, a canonical document, another stream's files
or user data.

### 2.1 Stream A - voice generation

Delivered: `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` (660 lines),
`VOICE_ENGINE_CONTRACTS.md` (454), `WAVE1_A_RESULT.md` (70).

Holds:

- No mechanism is claimed implemented: every card is `SPECIFIED`, `DESIGN`,
  `PLANNED`, `EXTERNAL-PROTOTYPE` or `PRODUCT-PARTIAL`; `IMPLEMENTED` appears
  only as a definition and as an explicit "none is implemented".
- PCM-only boundary is argued with four reasons and a precise "what crosses"
  table (§9.2/§9.2.1): PCM, order/offset, seam, capability descriptor once,
  conditioning hit/latency, T0-T9 marks; latents, KV cache, vocoder state,
  speaker embedding, `played_ms` never cross.
- Vocoder ownership: model-dependent, M-25, inside the backend, never in
  `auraloom_stream` (§7.3). Matches the ownership rule.
- `I-07` proposal carries `suspend_resume: NONE` and `early_partial_decode:
  OFF` as defaults and "unknown capability degrades to the safe default".
- Conditioning protects the reference: read-only, never written, derived
  artifacts separate, no embeddings in diagnostics.

Does not hold / incomplete:

- The work package declares **five** documents; only **three** exist. The
  principles register (`P-01..P-28`) and the unknowns triage (`U-01..U-22`)
  are missing; the spec itself lists them as "remaining Stream A documents"
  (§16). The package's readiness criteria therefore are not met.
- The `I-07` field list is written as a second capability record
  (`GeneratorCapabilities`) beside B's `BackendCapabilities`. Two capability
  records would be a second vocabulary for the same fact - see
  `WAVE1_INTERFACE_DECISIONS.md` D-I07-1.
- `ConditioningArtifact` in A's schema is a serialisable record with
  `prefix.latents: bytes`, while B's `ConditioningArtifact` is an opaque
  in-process object with `payload`/`release_fn`. Same name, different
  contract; reconciliation is required (D-I07-2).
- The 512 MB cache default is treated as a policy parameter (honest), but no
  measurement supports it (see `WAVE1_INTERFACE_DECISIONS.md` D-CACHE-1).

### 2.2 Stream B - streaming contracts

Delivered: `auraloom_stream/` (13 files: 11 core modules + `__init__` +
`core/__init__`), `tests/test_auraloom_stream_contracts.py` (64 tests),
`STREAMING_ENGINE_CONTRACTS.md` (797), `WAVE1_B_RESULT.md` (141).

Holds:

- 11 core modules exactly as declared: `types, backend, conditioning,
  scheduler, buffer, playback, metrics, cancellation, lifecycle, transport,
  errors` (+ package markers). All numpy-only; no production import; no
  `sounddevice` at module load.
- `I-01` protocol + `BackendCapabilities`; `I-02` request/chunk/metrics; `I-03`
  ACK/cancel/flush with validators and an ordering enforcer.
- ACK kinds are exactly `registered`/`buffered`/`consumed`; only `consumed`
  can feed `played_ms`; `consumed` is device-callback fact and is explicitly
  not T7 (audible start).
- `SinkLedger` remains the playback-fact source: contract §0.3, buffer
  docstring and absorption row 18 all say the ledger stays the consumer-fact
  owner and is only surfaced by `M-07`.
- T0-T9 defined with TTFA = T3-T2 and T6 ≠ T7 enforced by tests.
- Absorption table: 36 rows, every mechanism from the Stage 3 review §4 has a
  fate and a phase; no row deleted; one owner per row per phase.
- State/lifecycle ownership: request FSM, lifecycle FSM, attempt generation,
  session/request cancel hierarchy, `SinkOwnerRegistry` one owner per sink.
- No production behaviour change; `catch` of `StreamingScheduler` is a
  protocol only.

Does not hold / incomplete:

- `WAVE1_B_RESULT.md` claims "186 tests OK" for the six related production
  modules. The actual run is **122** tests (`64 + 122 = 186` - the report
  conflated the new suite with the related one). See
  `WAVE1_TEST_COVERAGE_MATRIX.md`.
- The report file is named `WAVE1_B_RESULT.md`, not `REPORT_B.md` as the
  package declares; the content follows the package's report format.
- `BufferLimits` has one default (30 s) while the production queues it absorbs
  have two different caps (MicBridge 30 s; LiveEngine fallback 60 s per D-32).
  A single default cannot represent both - see `WAVE1_OWNERSHIP_MATRIX.md`
  §4.
- `I-01` has no schema-version field and no optional capability fields; the
  protocol is a `runtime_checkable` `Protocol`, so adding methods later
  breaks `isinstance` for old implementations. This is the compatibility gap
  A and C both hit (D-I01-1, D-I01-2).

### 2.3 Stream C - prefix research

Delivered: `PREFIX_PORTABILITY_MATRIX.md` (343),
`PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md` (170),
`PROPOSAL_prefix_backend_attachment.md` (119), `WAVE1_C_RESULT.md` (98).

Holds:

- The portability matrix has **56 atomic items** (verified by counting rows and
  per-category entries: 31 / 6 / 10 / 9) classified as MEASURED,
  TESTED-NOT-E2E, NOT PROVEN, REFUTED/LIMITED, with one primary category each
  and explicit limits.
- Human Listening Gate is `INCONCLUSIVE` everywhere (header, S31-11..14,
  §5.1): Prefix 2 / Baseline 0 / ties 10, p = 0.5, 1/120 scales, one listener.
  It is never quoted as a win; ties are explicitly not equality.
- Technical latency results are kept separate from perceived quality
  (S3-01..08, S31-02..06) and T6 is never presented as T7.
- Portability is split into portable principles, Zonos-bound details, needs
  another architecture, may affect quality, needs a separate benchmark.
- The attachment proposal puts the prefix **behind `TtsBackend.stream()`**,
  not in the production pipeline; it asks for capability fields rather than
  creating a second contract; it explicitly withdraws a field if B's frozen
  text already covers it.
- Experiment plan is pre-registered: hypotheses H1-H8, baselines, corpus, N,
  metrics, stop rules, cost, checkpoints, `I-06` switch, analysis rules
  (ties excluded, ≥ 8 decided pairs, no equivalence from a non-significant
  test, critical defect rejects).
- No earlier result file was modified; checksum mismatches are explained as
  CRLF checkout artefacts and verified by re-hashing.

Does not hold / incomplete:

- `I-06` is proposed as `AURALOOM_PREFIX_EXPERIMENT` but no code or harness
  exists in this branch, so `I-06` is a plan, not a delivered interface
  (`WAVE1_INTERFACE_DECISIONS.md` I-06).
- `PROPOSAL_prefix_backend_attachment.md` is outside the literal
  `Documentation/REPORTS/PREFIX_*.md` ownership name pattern of the plan §6;
  its content is within C's mission (a proposal to the coordinator). Naming
  deviation only.

### 2.4 Stream D - testing infrastructure

Delivered: `tests/fakes/` (`__init__`, `fake_tts_backend.py` 859,
`stream_harness.py` 493), `tests/streaming/` (6 test files, README 138,
`__init__`, `l3_l5_entrypoints.py`), `tools/benchmark_record.py` (361),
`PROPOSAL_D_TEST_INTERFACE_GAPS.md` (181), `WAVE1_D_RESULT.md` (201).

Holds:

- 89 L1/L2 tests pass (independently re-run, 0.465 s, OK).
- `FakeTTSBackend` is deterministic, scriptable, on an injected clock
  (`ManualClock` default; `RealClock` capped), with an event log, seeded
  jitter, fault injection (error/decode/gate), cancel/flush/restart, one
  terminal event per generation, digests, and no torch (proven in a fresh
  subprocess).
- `drive()` interleaves producer and consumer deterministically; no sleeps,
  no threads in the core path.
- Behaviour coverage is broad: cadence, first-chunk delay, pre-roll, underrun
  taxonomy, backpressure, dropped frames, cancel at checkpoints, cross-thread
  cancel without hanging, flush, recovery, no state leak, buffer cleanup,
  single playback terminal.
- `I-04` schema + validator is real: level honesty (L1/L2 synthetic, no
  audible start, no VRAM; L3-L5 need a real model), explicit `NOT MEASURED`,
  percentile ordering, non-negative counters, digest, nearest-rank
  aggregation, CLI round-trip.
- L3-L5 entry points exist and refuse to run (exit 2), so nobody can claim
  those levels from this suite.
- The full-suite crash is recorded as R-03, not hidden; the two
  `test_voice_navigation` failures are attributed to missing prompt audio.

Does not hold / incomplete:

- The Fake is **not bound to the frozen `I-01`/`I-02`/`I-03`** (D's own
  proposal says so). It mirrors the old `TtsBackend` surface with
  `dict` capabilities, `stream()` without a token, raw `np.ndarray` chunks
  (not `AudioChunk`), and its own `cancel()`/`flush()` methods (a parallel
  cancel mechanism to B's `CancelToken`). `warmup()` returns `True` without
  producing audio, which contradicts `I-01` B-6. This is the single largest
  integration condition (D-FAKE-1).
- `PROPOSAL_D_TEST_INTERFACE_GAPS.md` is outside the package's declared
  deliverables (a proposal, not a contract edit - acceptable in spirit, a
  naming deviation in fact).
- Consumer-error injection and concurrent push/read stress are thin (see
  `WAVE1_TEST_COVERAGE_MATRIX.md` §4).

---

## 3. Mandatory architecture questions (7.1-7.7)

### 7.1 PCM-only boundary

**Decision: ACCEPT PCM-only.** The boundary carries PCM `AudioChunk`s plus
metadata; latents stay backend-internal. No common latent protocol is created
for hypothetical compatibility.

| Question | Answer from the reviewed code/contracts |
|---|---|
| Sample rate | Required `int > 0` per chunk (`AudioChunk.sample_rate`); producer-native, not fixed to 24 kHz. Playback negotiates the device rate (D-17) and resamples once at ingress. |
| Channel layout | Mono only: `AudioChunk.pcm` must be 1-D; `sanitize_pcm()` averages stereo at ingress. The device owner may duplicate to channels, never the generator. |
| Sample format | float32 normalized [-1, 1] in-process; `sanitize_pcm()` is the only repair point (finite, mono, contiguous, clipped); the wire keeps the existing int16/base64 chunk shape. |
| Normalization | Clip at ingress only; never in the audio callback; the generator does not renormalize per chunk. |
| Timestamps | Monotonic T-marks in metrics; ACK carries `timestamp` (= `ack_emit_ts`) plus optional `event_ts`, `ack_emit_ts`, `callback_ts`, `last_take_ts`; `ack_receive_ts` only at the receiver. `AudioChunk` itself has no wall-clock field (only `synth_ms`). |
| Sequence number | `AudioChunk.seq` = chunk ordinal per request; `StreamRequest.seq` = request number; ACK `seq` = per (sender run, sink), never reused. |
| Chunk boundaries | Frame-aligned, bounded by `max_chunk_ms` (policy, 40 ms default); `seam` marks a clause/segment boundary for crossfade policy. |
| Final chunk | `AudioChunk.final` is a marker, "never required for correctness"; the authoritative end is `end_of_request` + exactly one terminal event. |
| Partial vs final | `PARTIAL_FAILED` (some audio delivered) is distinct from `FAILED` (none); a complete request ends `DONE` after the tail is played. |
| Discontinuity | `seam` policy, epoch change on reopen/rate change, discard by `offset >= played`; played samples are never rolled back. |
| Resampling ownership | Playback/ingress owns exactly one resample with phase carry; the generator emits its native rate; the callback never resamples. |
| Backpressure | TTS producer waits outside the callback; CAPTURED drops oldest with accounting; CONTROL rejects; bounded by time + items + age; credit only from `buffered` ACK. |
| Cancellation | Token checked at least once per chunk; no chunk after cancel; buffer discards unplayed; exactly one terminal outcome. |

Evidence: B `types.py`, `buffer.py`, `playback.py`, contract §3; A
`VOICE_ENGINE_CONTRACTS.md` C-IO-01 §6.2-6.3 and spec §9; D harness. Latent
hand-off is not requested by anyone (`latent_handoff: PCM_ONLY` is the only
defined value); the alternative is documented as "not requested" in A §9.2.

### 7.2 `I-07` capability descriptor

**Decision: ACCEPT the intent, MODIFY the shape.** `I-07` must be an additive
extension of `I-01`'s `BackendCapabilities`, not a second `GeneratorCapabilities`
record.

- Schema version: required, `"auraloom.gencap/1"` (A's proposal). B's
  `I-01` has no version today, so the version field is genuinely new and must
  be added once.
- Required fields: `schema_version`, `streaming_mode`, `suspend_resume`,
  `conditioning_lifecycle`, `cancel_granularity`, `early_partial_decode`,
  `latent_handoff`, `sample_rate`, `languages`. Optional with safe defaults:
  `max_lookahead_ms`, `max_tokens`, `supports_conditioning_share`,
  `supports_warmup`, `metrics_marks`, `hold_back_ramp`,
  `first_chunk_policy`. A field that the engine does not know is ignored.
- Safe unknown behaviour: degrade to the conservative value -
  `ONESHOT`-equivalent planning, `suspend_resume: NONE`,
  `early_partial_decode: OFF`, `latent_handoff: PCM_ONLY`. Never assume an
  optimistic capability.
- Runtime negotiation: capabilities are read once at load (`capabilities()`)
  and are immutable for the session; a backend switch re-reads them. No
  dynamic upgrade of a running request.
- No auto-enabling of unproven features: early partial decode stays OFF until
  a first-chunk ABX (D-25); suspend/resume stays NONE until a state-equality
  probe (U-07); hot voice swap is only used if `hot_voice_swap=True` and
  `set_conditioning()` returns True.
- Old backend without `I-07` works: yes - the extension fields are optional;
  an old backend reports only B's current `BackendCapabilities` and is
  planned as today.
- Defaults kept: `suspend_resume: NONE`, `early_partial_decode: OFF`.

### 7.3 Conditioning cache (512 MB is not accepted automatically)

**Decision: MODIFY.** The cache is a good mechanism; the 512 MB default is
not accepted as-is.

- RAM/VRAM/total: `DEFAULT_MAX_BYTES = 512 MB` is applied to
  `artifact_bytes()`, which mixes host numpy memory and GPU tensors without a
  domain: a byte budget must state whether it bounds host RAM, CUDA allocated,
  CUDA reserved or the sum. The TTS envelope target is ≤ 6 GB and Zonos alone
  measures ~5.4 GB GPU + ~1 GB ASR - the budget must be measured per backend,
  not assumed.
- Global or per model/backend: one cache keyed by `backend_id`; since only one
  backend is loaded at a time this behaves per-backend, but the budget is
  global. Decision: keep one cache, invalidate on switch, and state that the
  byte budget is global.
- Cache key: `(backend_id, abspath, size, mtime_ns, voice_profile, text_hash)`.
  `model_revision` and `artifact_schema_version` are missing (A's proposal has
  them); a revision change without a switch could serve a stale artifact.
  Add them.
- Lifetime: until invalidation (reference change, unload, switch, explicit
  `invalidate`).
- LRU/TTL/eviction: LRU by entries (4) and bytes; no TTL is defined. Eviction
  must call `release()` exactly once under the model gate (idempotent release
  is implemented and tested).
- Concurrent access: the `VoiceConditioningCache` protocol says nothing
  about thread safety. Must declare it (decision: engine-thread confined, or
  internally locked) before implementation.
- Unload cleanup: invalidate on `unload`/model switch (B's O-03 default).
- Reload recovery: recompute on miss; whether artifacts *survive* a reload is
  U-06 (open, see `WAVE1_OPEN_RISKS.md`).
- Error handling: a failed prepare leaves no half entry; the engine stays
  alive; cache stays consistent.
- Protect user voice artifacts from diagnostics/logs: artifacts hide
  `payload`/`release_fn` in `repr`; the metrics lint forbids `reference`,
  `embedding`, `text` keys. Additional rule: cache keys contain an absolute
  reference path - they must never be logged raw; diagnostics use counts and
  hashes.

### 7.4 Vocoder ownership

**Decision: ACCEPT with one condition.** Exactly one lifecycle owner: the
backend (M-25) inside the generator owns the vocoder's load/state/release; B's
`ModelLifecycle` is the only owner of the backend instance (switch, attempt
generation, unload). There is no vocoder anywhere in `auraloom_stream`, so no
double load and no duplicated Model Lifecycle between generator and Streaming
Engine. Condition: A's spec must state explicitly that its release rules
(`gc`/`empty_cache` under the gate, §5.3) execute *inside* B's switch
transaction, not in a parallel lifecycle. The vocoder's VRAM is part of the
backend's measured VRAM, reported through `BackendStats`, never as a second
budget.

### 7.5 ACK semantics

**Decision: ACCEPT.** Three kinds, each with one meaning:

- `registered` - the playback owner knows the request `(request_id, epoch)`;
  it is the reuse barrier and carries no audio fact.
- `buffered` - PCM was accepted and accounted by the consumer; it is a gauge
  of the remainder and a *credit* signal only.
- `consumed` - the device callback actually took frames; cumulative within an
  epoch, range `(previous, frames]`; the only ACK that can feed `played_ms`.

`consumed` is **not** "physically heard": it is T6 (device took samples), not
T7 (audible start). `SinkLedger` remains the playback-fact source; the ACK is
produced from the ledger (`AckHub`) and consumed by the engine; it does not
replace the ledger, and losing ACK loses no audio.

- Duplicates / wrong order: rejected by `seq` regression, never applied.
- Losses: allowed; ledger stays authoritative; no audio loss.
- Late ACK after cancel: the terminal event seals the record; at most one
  final `consumed` is accepted for accounting; it never resurrects the
  request.
- Flush during generation: producers are cancelled, unplayed audio discarded,
  the sink epoch advances; ACKs from the old epoch are rejected as stale.
- Sequence reuse: reusing a `request_id` requires a new `registered` barrier;
  `seq` is never reused per (sender run, sink).
- Producer/consumer races: only the consumer produces ACKs; the producer never
  treats an ACK as played audio.

### 7.6 Cancellation consistency

**Decision: ACCEPT one owner (B's `CancellationManager`), MODIFY D's binding.**

- `I-03` cancel message + `CancelToken` + session/request hierarchy is the one
  mechanism (first reason wins, idempotent, bounded registry).
- D's Fake uses its own `cancel()`/`flush()` events instead of B's token. It is
  a test double, but a test double that proves an alternative interface cannot
  prove the frozen contract. Rebind `stream(..., token)` and drive the token;
  keep the Fake's checkpoint labels as diagnostics.
- `set_reference`: today it does not bump `Engine.gen` (B proposal P-04:
  cancel/flush both sinks with `VOICE_CHANGED` after the new conditioning is
  ready). Not implemented - open risk R-05.
- Model switch: `cancel_all(MODEL_SWITCHED)` before `gate.acquire`, attempt
  generation guards stale loads (B `switch_steps()`).
- Voice profile switch: invalidate conditioning + cancel with
  `VOICE_CHANGED` (same proposal).
- Shutdown: session cancel `SHUTDOWN`.
- No two independent mechanisms in production: the old guards
  (`Engine.gen`, `_incoming_floor`, `synth_scheduler.CancelToken`) keep sole
  ownership until their M2 absorption; the new modules may not run in
  parallel with them.
- Behaviour by phase: registration (barrier), generation (per-row check),
  decode (per-chunk check), buffering (offset discard), playback (fade,
  played kept), flush (epoch advance), recovery (token stays valid; next
  synthesis works).

### 7.7 Prefix attachment

**Decision: ACCEPT as research, DEFER production.**

- Attachment is behind `TtsBackend.stream()` (`I-01`), never in the production
  pipeline; the adapter owns generator state, the engine owns requests,
  buffer, playback and ACK; no second queue, ledger or playback owner.
- Portable principles (row-driven generation, stateful decode, frame-aligned
  chunks, pre-roll policy, cancel contract, T0-T9, soak pattern, quality
  proxies, isolation) are separated from Zonos-bound details (HF iSTFT /
  ConvNeXt / quantizer, upstream classes, row geometry, early partial decode,
  absolute numbers) in C §3.
- Experimental parameters (ramp, pre-roll, lookahead, early decode) are
  policy, not constants; unproven mechanisms (suspend/resume, latent
  hand-off, adapter-held credit, early partial decode) stay off.
- Quality gate: Human Listening Gate stays **INCONCLUSIVE**; no production
  inclusion. The only admissible quality sentence is the recorded one
  (Prefix 2 / Baseline 0 / ties 10, p = 0.5, one listener, 1/120 scales).

---

## 4. Cross-stream compatibility

| Pair | Compatible today? | What is needed |
|---|---|---|
| A ↔ B (I-01/I-02) | Partially: A writes against the plan-level shape, not B's frozen names. A's `AudioChunk` carries `request_id/op_id/offset_ms`; B's chunk event carries them, B's `AudioChunk` object does not. A's `CancelToken` is a 4-field record; B's is a class. | Reconcile at Gate 1: one event schema, one token. A acknowledges this (§1.3, C-IO-01 §6.2 "Stream B's schemas win"). |
| A ↔ C (I-07) | Yes in intent: both want capability fields (`incremental`, `cancel_granularity`, `suspend_resume`, `metrics_marks`). A's `early_partial_decode` = C's `first_chunk_policy` concern. | Merge the field list once, in B's `BackendCapabilities`. |
| B ↔ D (Fake) | No: D's Fake is structural, not I-01/I-02/I-03. | Rebind Fake; B does not change its contract for D. |
| B ↔ C (I-03 cancel receipt) | Mostly: B has additive `cancel_receipt` fields via `cancel_message`/legacy and `flush_receipt`; C asks for residual accounting fields. | Add optional receipt fields (`residual_pcm_ms`, `discarded_samples`, `state_released`, `next_synth_ok`) - no new transport. |
| C ↔ D | Yes: C's plan expects `FakeTTSBackend` at L2; D's Fake covers chunk assembly/cancel/flush. | After D's rebind. |

---

## 5. What is not proven by this review

- No GPU, audio device, headset, game or acoustic route was used.
- No full-suite green run: the base suite crashed twice with `0xC0000005`
  (R-03). The two `test_voice_navigation` failures reproduced on base are
  environment-related (missing prompt audio).
- Prefix quality stays `INCONCLUSIVE`; T7 stays route-limited/unverified on
  the headset.
- No production integration was tested because none exists.

---

## 6. Verdict

**APPROVED WITH CONDITIONS** - the four branches are scoped, disjoint,
linear from `8de9f63` and safe to consolidate locally. Conditions (detailed in
`WAVE1_INTEGRATION_PLAN.md` §3):

1. Rebind D's `FakeTTSBackend` to frozen `I-01`/`I-02`/`I-03` before any L2
   acceptance claim.
2. Deliver A's missing principles register and unknowns triage.
3. Decide the `I-01`/`I-07` capability evolution (one record, optional fields)
   before A/C adapter work.
4. Fix the conditioning cache key, byte-budget domain and thread-safety before
   M2.
5. Treat R-03 as open; never claim a full-suite PASS from a green subset.
6. Correct B's related-test count from 186 to 122 (+64 new).

---

## 7. Checks actually run in this session

| Check | Where | Result |
|---|---|---|
| `python -m unittest tests.test_auraloom_stream_contracts` | B worktree | **64 tests OK**, exit 0 |
| `python -m unittest` (6 related modules) | B worktree | **122 tests OK**, exit 0 (report claimed 186 - see matrix) |
| `python -m compileall -q auraloom_stream tests/test_auraloom_stream_contracts.py` | B worktree | exit 0 |
| `python -m unittest discover -s tests\streaming -t tests -q` | D worktree | **89 tests OK**, exit 0 |
| `python -m compileall -q app tools tests` | D worktree | exit 0 |
| `python -m unittest discover -s tests -q` | review worktree (`8de9f63`) | **crash `0xC0000005` (exit -1073741819), 2/2 runs**, no summary |
| `python -m unittest tests.test_voice_navigation -q` | review worktree | 9 tests, **2 failures** (missing prompt audio) - pre-existing |

Never claimed: any GPU/hardware level, any full-suite PASS, any Prefix quality
advantage.

---

## 8. Deliverable map

| Question | Document |
|---|---|
| Interfaces, schemas, proposal decisions | `WAVE1_INTERFACE_DECISIONS.md` |
| Who owns what, vocoder/ACK/cancel ownership | `WAVE1_OWNERSHIP_MATRIX.md` |
| R-03, U-06, U-07 and the risk registry | `WAVE1_OPEN_RISKS.md` |
| ACCEPT/MODIFY/REJECT/DEFER and merge order | `WAVE1_INTEGRATION_PLAN.md` |
| Claimed vs actual tests, levels, overlap | `WAVE1_TEST_COVERAGE_MATRIX.md` |

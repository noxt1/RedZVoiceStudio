# STREAMING_ENGINE_CONTRACTS

Frozen interface and ownership contracts for `auraloom_stream` (Stage 3,
Wave 1 Stream B). This document is the authority for `I-01`..`I-03` in this
wave; `I-04`..`I-06` are consumed from their owners.

| Field | Value |
|---|---|
| Document | `REPORTS/STREAMING_ENGINE_CONTRACTS.md` |
| Owner | Stream B (`wave1-b-streaming-contracts`) |
| Version | 1.0 - contracts frozen for Wave 1 |
| Date | 2026-12-10 |
| Branch / worktree | `wave1-b-streaming-contracts` / `B:\Auraloom-Wave1\b` |
| Base HEAD | `8de9f63` |
| Status | `CONTRACTS FROZEN` - no production integration in this pass |
| Code | `01-ПРОЕКТ/auraloom_stream/**` (numpy-only core), `tests/test_auraloom_stream_contracts.py` |
| L1 evidence | 64 tests, `python -m unittest tests.test_auraloom_stream_contracts` - OK |

> **Honesty statement.** This document defines contracts and protocol-only
> modules. It does not implement the scheduler, buffer or playback; it does
> not change the production audio path, IPC, `MicBridge`, `LiveEngine`,
> `live_translate.py` or `tts_backends.py`. No GPU, device or hardware run
> backs any number here - hardware levels (L3-L5) are `NOT RUN`.

---

## 0. Rules of this contract

1. **One control plane.** Every resource (gate, generation, queue, playback,
   conditioning, metrics) has exactly one owner per migration phase. A new
   module either absorbs the existing mechanism or adapts to it; two owners
   of one resource are forbidden (D-22, review §4).
2. **Interfaces are frozen.** `I-01`..`I-03` are published here; other
   streams must not edit them. A change needs a coordinator decision and a
   new `I-xx` version (AGENT_PARALLEL_WORK_PLAN.md §5).
3. **`played_ms` has one source:** the device callback, through
   `SinkLedger.note_take`. Push, drop, cancel, flush and rescale never
   increase or roll it back (D-16, D-23, D-26).
4. **Metric separation.** `TTFA` (`T3-T2`) is never end-to-end latency;
   `T6` is never `T7`; `queued` is never `played`.
5. **Additive IPC only.** Protocol stays v3; new messages/fields are
   optional and old clients ignore them.
6. **No claim without a run.** L1 contract tests are the only evidence in
   this pass; everything device/hardware related is `UNVERIFIED`.

---

## 1. Interface index

| ID | Interface | Owner | Consumers | Freeze | This document |
|---|---|---|---|---|---|
| `I-01` | `TTSBackend` protocol + `BackendCapabilities` | **B** | A, C, D | Gate 0/1 | §2 - frozen |
| `I-02` | `StreamRequest` / `AudioChunk` / `StreamMetrics` event schema | **B** | A, C, D | Gate 0/1 | §3 - frozen |
| `I-03` | `ack` / `cancel` / `flush` transport semantics | **B** | D | Gate 1 | §4 - frozen |
| `I-04` | Benchmark record schema | D | A, B, C | Gate 0 | §5 - consumed |
| `I-05` | Test-level taxonomy L1-L5 | D | A, B, C | Gate 0 | §5 - consumed |
| `I-06` | Experiment isolation switch | C | A, B, D | Gate 0 | §5 - consumed |

Code home: `auraloom_stream/core/{backend,types,transport}.py`.

---

## 2. I-01 - TTSBackend protocol and BackendCapabilities

Source of truth: `auraloom_stream/core/backend.py`.

### 2.1 Capability record

```text
BackendCapabilities (frozen)
  streaming:          INCREMENTAL | CLAUSE | ONESHOT
  native_sample_rate: int > 0
  languages:          tuple[str, ...]
  max_text_chars:     int >= 0
  chunk_ms_range:     (lo, hi), 0 <= lo <= hi
  hot_voice_swap:     bool
  deterministic:      bool
  thread_safe:        bool   # False for every backend today
```

Rules:

- The scheduler asks **only** capabilities - never a model name or engine id
  (SR-01).
- `thread_safe=False` is honest: the GPU invariant is one synthesis at a
  time, enforced by the model gate. The protocol never promises concurrent
  `stream()` calls.
- `deterministic=False` unless the backend proves identical output for
  identical params and seed; the phrase cache and parity checks depend on it.
- `chunk_ms_range` is a declaration used to size the ingress split, not a
  promise that every chunk has that size.

### 2.2 Protocol surface

```text
backend_id: str

capabilities() -> BackendCapabilities
prepare_conditioning(ref: ReferenceInput, token=None) -> ConditioningArtifact
load(cond: ConditioningArtifact, device="cuda") -> None
set_conditioning(cond: ConditioningArtifact) -> bool
warmup(lang: str, token=None) -> bool
stream(text: str, lang: str, params: SynthParams, token) -> Iterator[AudioChunk]
synth(text: str, lang: str, params: SynthParams, token) -> np.ndarray
supports(lang: str) -> bool
stats() -> BackendStats
unload() -> None
```

### 2.3 Invariants

| ID | Invariant | Failure mode if violated |
|---|---|---|
| B-1 | `stream()` checks `token` at least once per yielded chunk and raises `RequestCancelled` promptly. | Cancel cannot reach a running synthesis; played tail is wasted (D-24). |
| B-2 | No chunk is yielded after the token is set. | Audio of a cancelled request reaches the buffer (second control plane). |
| B-3 | `prepare_conditioning()` never writes the reference file and returns an immutable artifact. | User voice data corrupted; VC-01 broken. |
| B-4 | `stream()` never mutates the artifact. | Cross-request cache corruption (CR-02). |
| B-5 | Exactly one backend instance exists; `unload()` releases it and empties the CUDA cache. | Two models in VRAM (MR-01). |
| B-6 | `warmup()` returns True only after real audio; a False result forbids READY. | UI says "ready" while the first phrase is silent (SR-14). |
| B-7 | `stats()` returns numbers only - no text, paths, audio or embeddings. | Privacy violation (CR-09). |
| B-8 | `supports()` is the only language authority; the scheduler never guesses. | Wrong-language synthesis instead of a fast rejection. |

### 2.4 Text planning (capability-driven)

`plan_text(capabilities, text, max_clause_words)`:

- `INCREMENTAL` -> one request, the backend streams inside it.
- `CLAUSE` / `ONESHOT` -> deterministic clause slicing (sentence enders,
  commas, then word wrap). A `ONESHOT` backend is still sliced so first audio
  can start after the first clause (SR-12); it is labelled, not hidden.
- Empty text -> `()`; the caller must emit an empty-stream terminal event
  instead of synthesizing silence.

### 2.5 Absorption

`tools/tts_backends.TtsBackend` becomes an implementation of this protocol
(`adapt`, M1). `ENGINE_SPECS` stays the engine catalog; `create()` becomes a
`BackendRegistry` factory. No app code imports `tts_backends`.

---

## 3. I-02 - request, chunk and metrics schema

Source of truth: `auraloom_stream/core/types.py`, `metrics.py`.

### 3.1 Sinks and roles

| Sink (`SinkLedger` name) | Physical host today | Role |
|---|---|---|
| `cable_out` | `MicBridge._out` (mic mix + outgoing TTS) | OUTGOING |
| `monitor_out` | `MicBridge._mon` (outgoing duplicate + incoming) | INCOMING |
| `playback_out` | `LiveEngine._play_queue` fallback | OUTGOING |
| `incoming_out` | `LiveEngine._incoming_q` fallback | INCOMING |

Routing policy is unchanged: incoming audio never enters the CABLE sink
(echo guard). Two sinks may play simultaneously; synthesis stays serialized.

### 3.2 Value types

```text
StreamRequest (frozen)
  request_id: str        # out-<seq> / in-<seq> / rep-<seq>; opaque to consumers
  text, lang: str
  sink: Sink
  priority: LIVE_OUT(0) > LIVE_IN(1) > REPLAY(2)
  params: SynthParams    # immutable mapping + digest()
  seq: int
  op_id: str
  created_ts: float
  voice_profile: str | None

AudioChunk (frozen, eq=False)
  pcm: np.ndarray        # 1-D float32 mono, read-only after yield
  sample_rate: int > 0
  seq: int >= 0          # chunk ordinal within the request
  seam: bool             # first chunk after a clause/segment boundary
  final: bool            # last chunk of the request
  synth_ms: int

SynthParams (frozen)
  values: tuple[(key, frozen-value), ...]   # sorted; digest() stable
```

`AudioChunk` validates metadata only (`dtype`, `ndim`, rate, seq). The
**ingress sanitizer** `sanitize_pcm()` is the only place allowed to repair
NaN/inf, dtype, stereo and range - never the audio callback.

### 3.3 Down-direction events (engine -> app)

Existing shapes stay valid; new fields are additive.

```json
{"event":"stream_start","request_id":"out-7","op_id":"op-1","seq":1,
 "backend":"zonos3-mini","sample_rate":24000,"cond_hit":true,"cond_ms":12}

{"event":"chunk","seq":7,"op_id":"op-1","pcm":"<base64 int16>",
 "request_id":"out-7","offset_ms":0,"seam":false}

{"event":"stream_end","request_id":"out-7","outcome":"done",
 "first_chunk_ms":1200,"synth_ms":3400,"audio_ms":3200,"reason":""}

{"event":"stream_metrics","requests":[ ... privacy-linted records ... ]}
```

`incoming_chunk` / `incoming_done` keep their shape and gain the same
optional `request_id`/`offset_ms` fields. Exactly one terminal event per
request: `stream_end` for outgoing/replay, `incoming_done` for incoming.

### 3.4 StreamMetrics record (T0-T9)

| Stage | Mark | Definition |
|---|---|---|
| T0 | text received | full text for TTS received |
| T1 | text prepared | normalization/prompt done |
| T2 | generation start | prefill done, first LM step |
| T3 | first frame | first audio frame/latent |
| T4 | first fragment | first fragment decoded |
| T5 | pushed | fragment pushed to playback |
| T6 | device took | device callback copied samples |
| T7 | audible start | **loopback-confirmed only** |
| T8 | generation done | synthesis complete |
| T9 | playback done | device played the tail |

Derived (never renamed): `ttfa=T3-T2`, `first_chunk=T4-T2`,
`queue_delay=T5-T4`, `device_delay=T6-T5`, `route=T7-T6`,
`playback_start=T7-T0`, `generation=T8-T2`, `playback_complete=T9-T0`.
Legacy `phrase_timing` aliases (`wait_ms, first_ms, tts_ms, total_ms`) are
derived from the same marks - one record, two views.

Record fields: `request_id, op_id, seq, backend, lang, sink, priority,
marks, conditioning_hit/ms, gate_wait_ms, first_chunk_ms, first_audible_ms,
synth_ms, audio_ms, buffered_ms, played_ms, underruns, dropped_ms,
wasted_ms, cancelled_reason, outcome, error, finished_ts`.

**Privacy:** ids, counters, enums and timestamps only. `lint_record()`
rejects forbidden key tokens (`text, pcm, waveform, embedding, reference,
transcript, prompt, voice_sample`), non-primitive values and strings longer
than 64 chars. A missing mark is `NOT MEASURED`, never estimated.

---

## 4. I-03 - ack / cancel / flush transport semantics

Source of truth: `auraloom_stream/core/transport.py`; frozen ACK contract
D-26/D-27/D-33/D-34.

### 4.1 ACK (app -> engine)

Three kinds only:

| Kind | `frames` meaning | Rule |
|---|---|---|
| `registered` | 0 | First event of one `(request_id, epoch)` lifecycle; the reuse barrier. |
| `buffered` | current remainder (gauge) | PCM accepted and accounted, **not played**. Feeds scheduler credit. |
| `consumed` | cumulative within epoch, range `(previous, frames]` | Device callback actually took frames. **The only source of `played_ms`.** |

Fields: `request_id, epoch, sink_id, seq, kind, frames, sample_rate,
timestamp` (+ optional `event_ts, ack_emit_ts, callback_ts, last_take_ts`;
`ack_receive_ts` exists only at the receiver).

Ordering rules enforced by `AckOrdering`:

1. `seq` strictly increases per `sink_id`; duplicates and reordering are
   rejected, never applied (I-10).
2. `registered` precedes every other event of its lifecycle; reusing a
   `request_id` requires a new registered barrier.
3. `consumed` never decreases within an epoch; `buffered` is a gauge.
4. `epoch` never goes backwards for a request; it grows on reopen/rate
   change and is never reset.
5. After the terminal event (`stream_end`/`incoming_done`), the record is
   sealed: `buffered`/`registered` of that epoch are rejected, exactly one
   final `consumed` is accepted for accounting, and it never resurrects the
   request (I-12).
6. A rejected ACK is a metrics violation only: it never changes audio or
   the ledger.

Cadence: every ~200 ms or every 500 ms of audio, whichever first; no ACK
for > 3 s pauses pulling and marks a metric. Loss of ACK is never loss of
audio - the ledger stays authoritative.

### 4.2 cancel (app -> engine)

```json
{"cmd":"cancel","request_id":"out-7","reason":"superseded","epoch":3}
```

- Primary selector is `request_id`. During migration the legacy selectors
  (`seq`, `job_id`, `op_id`, `all`) may ride along in the same message so
  one command reaches both the old scheduler and the new manager.
- Reasons: `superseded, stopped, language_changed, voice_changed,
  model_switched, queue_overflow, shutdown, timeout, flushed, backend_error,
  playback_device_lost`. First reason wins.
- Receipt: existing `cancel_receipt` (additive `reason`, `request_id`).

### 4.3 flush (app -> engine)

```json
{"cmd":"flush","sink":"cable_out","reason":"stopped","epoch":3}
```

- Discards all unplayed audio of the sink, cancels in-flight producers for
  it, and never touches played samples.
- Receipt:

```json
{"event":"flush_receipt","sink":"cable_out","discarded_frames":4800,
 "requests":2,"epoch":3,"schema":1}
```

- After a flush the sink's epoch advances; a chunk in flight from the old
  epoch is rejected by offset/epoch, never appended.

### 4.4 Terminal events and recovery

| Situation | Terminal event | Engine |
|---|---|---|
| Normal end | `stream_end(done)` / `incoming_done` | alive |
| Backend error after N chunks | `stream_end(partial_failed)` + `tts_error` | alive |
| Backend error, no audio | `stream_end(failed)` + `tts_error` | alive |
| Cancel | `stream_end(cancelled)` / `incoming_done(cancelled)` | alive |
| Flush | `stream_end(flushed)` per affected request | alive |
| Model missing | `tts_state MODEL_MISSING` | alive, ASR/MT work |
| Device lost | no request terminal; playback reopens, buffer keeps audio | alive |

Exactly one terminal event per request, always. A broken request never
turns the process into ERROR.

---

## 5. I-04, I-05, I-06 - consumed interfaces

| ID | Contract B consumes | How |
|---|---|---|
| `I-04` | Benchmark record fields (commit, model/revision, params, hardware, warm/cold, N, P50/P90/P95, TTFA, T7, cadence, underrun/drop, duration, RAM/VRAM) | `StreamMetrics.derive()` and `BackendStats.as_dict()` supply the stream-side fields; records are emitted only in the central GPU window. Missing field = `NOT MEASURED`. |
| `I-05` | L1-L5 taxonomy | L1 = this package's contract tests. L2 = FakeTTSBackend suites (Stream D). L3-L5 are `NOT RUN` in this pass. |
| `I-06` | Experiment isolation (`AURALOOM_*`, no production import) | `auraloom_stream` is not imported by any production module; backends will live behind an env-gated experimental subpackage. |

---

## 6. Component contracts

The eight components required by B_STREAMING_ENGINE.md §3.1. Each entry:
owner, responsibility, invariants, failure modes, absorbed mechanism.

### M-01 `types` (owner: B) - §3 above
Value types only; no state, no I/O. Failure mode: `InvalidAudio` on a
contract violation; `ValueError` on an invalid request.

### M-02 `TTSBackend` (owner: B) - §2 above
The only model-specific surface. Failure modes: `BackendNotReady`,
`UnsupportedLanguage`, `BackendOOM`, `InvalidAudio`, `RequestCancelled`.

### M-03 `VoiceConditioningCache` (owner: B)

- Responsibility: one cross-request cache of immutable conditioning
  artifacts, keyed `(backend_id, abspath, size, mtime_ns, voice_profile,
  text_hash)`.
- Invariants: LRU by entries (default 4) **and** bytes (default 512 MB);
  eviction calls `artifact.release()` exactly once under the model gate;
  invalidation on reference change, unload, model switch; reference file is
  never written; outgoing and incoming share one artifact when the voice is
  the same.
- Failure modes: prepare failure -> backend error, cache stays consistent
  (no half entry); eviction during synthesis is deferred to a safe point.
- Absorbs: `backend.set_reference()` + `_reference_sig` (wrap), per-backend
  `gpt_latent/spk_emb/_prompt/_emb` fields (new owner over existing
  producers), `prepare_reference` (reused).
- Phase: M2.

### M-04 `StreamingScheduler` (owner: B)

- Responsibility: admission, priority, credit, lookahead, preemption at
  seams, merge, request FSM, exactly one terminal event.
- Invariants: bounded per-sink queues (cable 3, monitor 8); a waiting
  LIVE_OUT always beats a new LIVE_IN; a request produces only while
  `outstanding_ms < max_lookahead_ms`; no preemption mid-clause; merge only
  same sink/lang/voice; no played-offset math here.
- Failure modes: queue full -> explicit reject (`busy`, reason); credit
  stall -> pause + metric (never drop); backend error -> terminal outcome
  per §4.4; stale attempt -> discard.
- Absorbs: `synth_scheduler.SynthesisScheduler` (successor, not parallel),
  `_incoming_jobs`/`_incoming_worker`, `_queue`/`_pump_queue`/`_pump_guard`,
  `_TtsGate` admission. Phase: M3.

### M-05 `AudioChunkBuffer` (owner: B)

- Responsibility: per-sink bounded PCM buffer between the producer and the
  device callback; owns queued (not played) audio and its offsets.
- Invariants: MPSC ingress serialized by a short lock, single-consumer
  `read()`; `read()` never blocks/allocates/I/O/resamples; entries immutable
  `(request_id, offset, pcm)`; `played_ms` grows only in `read()`; caps in
  time + items + age; CAPTURED drop-oldest counted, TTS waits outside the
  callback, CONTROL rejects immediately; pre-roll and watermarks are policy
  fields.
- Failure modes: overflow (explicit outcome, ledger updated), stale chunk
  (rejected by offset/epoch), underrun (silence filled + counted, never
  hidden), device reopen (queue rescaled under lock, ledger rescaled with
  it).
- Absorbs: `MicBridge._stream_q/_mon_q`, `LiveEngine._play_queue/_incoming_q`,
  `BoundedPcmQueue` mechanics. Phase: M5.

### M-06 `AudioPlayback` (owner: B)

- Responsibility: one playback owner per sink; device open/start/stop/
  reopen; callback that reads the buffer and applies gain/duck/crossfade.
- Invariants: publication before start (D-20/D-29); never stop/close under
  the callback's lock (D-28); device owns the clock; rate negotiation by
  candidates; the callback does bounded numpy work only.
- Failure modes: device open failure -> retry list, explicit reason, queue
  preserved; device lost -> reopen with backoff, buffer untouched; owner
  conflict -> `PlaybackOwnerConflict` (never two streams on one sink).
- Absorbs: `MicBridge` stream callbacks (adapter), `_ensure_playback` /
  `_drain_play` / `_ensure_incoming_playback` / `_drain_incoming`.
  Phase: M5.

### M-07 `StreamMetrics` (owner: B)

- Responsibility: one record per request, T0-T9, aggregates, privacy lint.
- Invariants: append-only marks, monotonic in stage order, `NOT MEASURED`
  instead of estimates, no text/audio/embedding, bounded retention.
- Failure modes: a mark after terminal is dropped with a violation counter;
  a privacy violation rejects the record (never truncates silently).
- Absorbs: `phrase_timing`, `TtsBackend.stats()`, `SinkLedger` timeline
  fields (adapt - the ledger stays the consumer-fact owner). Phase: M1-M4.

### M-08 `CancellationManager` (owner: B)

- Responsibility: session -> request token hierarchy, reasons, first-wins,
  sink/global cancellation.
- Invariants: idempotent; a request born after its session died starts
  cancelled; bounded registry; terminal state never resurrected.
- Failure modes: unknown request -> counted stale, no crash; overflow ->
  explicit counter, token still valid for its holder.
- Absorbs: `Engine.gen`/`_bump_gen`, `_incoming_floor`,
  `synth_scheduler.CancelToken`. Phase: M2.

### M-09 `ModelLifecycle` (owner: B)

- Responsibility: the one backend instance and its FSM.
- Invariants: cancel-before-switch; gate acquisition with token + timeout;
  attempt generation checked before every publication; READY only after real
  warm-up; `MODEL_MISSING` is not `ERROR`.
- Failure modes: load error -> ERROR, engine alive; stale attempt ->
  discarded under the gate; warm-up failure -> ERROR, never READY.
- Absorbs: `switch_tts`, `_load_tts_backend`, `_warmup_tts`,
  `_discard_tts_attempt`, `_tts_seq`. Phase: M2.

### M-10 `StreamTransport` (owner: B) - §4 above
Additive schemas and ordering rules; no new pipe.

### ModelGate (owner: B, primitive inside M-04/M-09)
`acquire(priority, token, timeout)`, `release()`, `wait_ms`.
Absorbs `_TtsGate`/`_TtsHold` (wrap then absorb). Phase: M2-M3.
The gate's fairness problem (R-10: IN starvation under continuous OUT) is
solved by an aging policy in the scheduler, not by a second lock.

---

## 7. Ownership map (who owns what, per phase)

| Resource | Current owner(s) | Phase owner | Phase |
|---|---|---|---|
| Synthesis gate | `_TtsGate` | `ModelGate` inside M-04/M-09 | M2-M3 |
| Request generation | `Engine.gen` | M-08 session token | M2 |
| TTS attempt generation | `_tts_seq` | M-09 `AttemptGeneration` | M2 |
| Incoming cut | `_incoming_floor` | M-08 request token | M2 |
| Incoming queue | `_incoming_jobs` | M-04 | M3 |
| Outgoing ingress queue | `_queue`/`_pump_queue` | M-04 | M3 |
| Worker queue | `synth_scheduler` | M-04 | M3 |
| Cable buffer | `MicBridge._stream_q` | M-05 `cable_out` | M5 |
| Monitor buffer | `MicBridge._mon_q` | M-05 `monitor_out` | M5 |
| Fallback outgoing buffer | `LiveEngine._play_queue` | M-05 `playback_out` | M5 |
| Fallback incoming buffer | `LiveEngine._incoming_q` | M-05 `incoming_out` | M5 |
| Played accounting | `SinkLedger` / `PlaybackMetrics` | same ledger, surfaced by M-07 | M1-M4 |
| ACK production | `AckHub`/`AckTracker` | same (I-03), consumed by M-04 | M1 |
| ACK consumption | `_AckInbox` | same (I-03), consumed by M-04 | M1 |
| Conditioning | backend fields + `_ref_sig` | M-03 | M2 |
| Model lifecycle | `switch_tts` | M-09 | M2 |
| Metrics timeline | `phrase_timing` + ledger | M-07 | M1-M4 |

Rule: exactly one owner per row per phase. Until a phase lands, the old owner
stays fully responsible - a new module may not hold the same resource "in
parallel".

---

## 8. Absorption table

Legend: **absorb** = the new module becomes owner and the old code is removed
in that phase; **wrap** = the old class stays as the implementation behind
the new interface; **keep** = stays in its host, does not move; **adapt** =
the contract is renamed/extended without changing the owner; **retire** =
removed with the old path. (Same legend as STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md §4.)

| # | Existing mechanism (file) | Responsibility today | New owner | Fate | Phase |
|---|---|---|---|---|---|
| 1 | `_TtsGate` / `_TtsHold` (`tools/live_translate.py`) | priority acquisition of the single model | `ModelGate` (M-04/M-09) | wrap -> absorb | M2-M3 |
| 2 | `Engine.gen` + `_bump_gen(reason)` | global epoch invalidating stale results | `CancellationManager` session token | absorb | M2 |
| 3 | `Engine._tts_seq` + `_tts_attempt_stale()` + `_discard_tts_attempt()` | stale load attempt cannot publish READY | `ModelLifecycle` + `AttemptGeneration` | absorb | M2 |
| 4 | `switch_tts()` (thread from IPC) | unload/load/warm transaction | `ModelLifecycle` (`select` returns without waiting) | absorb | M2 |
| 5 | `_load_tts_backend()` / `_warmup_tts()` | load and real warm-up under gate | `ModelLifecycle` | absorb | M2 |
| 6 | `_incoming_floor` / `_clear_incoming()` (`app/qtapp/live_engine.py`) | cut chunks of cancelled incoming phrases | `CancellationManager` + buffer flush | absorb | M2/M5 |
| 7 | `_incoming_cancel` set + `_incoming_cancelled(seq)` | per-seq cancel registry | request token | absorb | M2 |
| 8 | `_clear_play()` | stop and empty fallback playback | `AudioChunkBuffer.cancel/clear` + `AudioPlayback.stop` | absorb | M5 |
| 9 | `LiveEngine._play_queue/_play_lock/_play_stream/_playing/_drain_play/_ensure_playback` | fallback outgoing playback | M-05 + M-06 (`playback_out`) | absorb | M5 |
| 10 | `LiveEngine._incoming_q/_incoming_lock/_incoming_stream/_incoming_sr/_incoming_carry/_incoming_retry_at/_incoming_playing/_incoming_opening/_drain_incoming/_ensure_incoming_playback` | fallback incoming playback + rate negotiation | M-05 + M-06 + M-09 (`incoming_out`) | absorb | M5 |
| 11 | `MicBridge._stream_q/_stream_len` | cable TTS buffer | M-05 (`cable_out`) | absorb | M5 |
| 12 | `MicBridge._mon_q/_mon_len` | monitor buffer (outgoing dup + incoming) | M-05 (`monitor_out`) | absorb | M5 |
| 13 | `MicBridge._out`/`_mix_out` callback, duck ramp, limiter | physical cable output + mic mix | M-06 adapter (mixing stays in MicBridge) | adapt | M5 |
| 14 | `MicBridge._mon`/`_mix_mon` callback | physical monitor output | M-06 adapter | adapt | M5 |
| 15 | `MicBridge.played_frames` | historical sample counter for UI | `StreamMetrics` view (ledger is truth) | adapt | M3 |
| 16 | `MicBridge` lifecycle `NEW..FAILED`, `start_error`, `cleanup_errors` | explicit device lifecycle | M-06 `PlaybackState` | adapt | M5 |
| 17 | `app/audio_queue.BoundedPcmQueue` | bounded queue with policies/watermarks | M-05 internals | adapt | M5 |
| 18 | `SinkLedger` / `_Request` / `PlaybackMetrics` | played offsets, underrun taxonomy, timeline, retention | M-07 (ledger stays the consumer-fact source) | adapt | M1-M4 |
| 19 | `AckHub` / `AckTracker` / `_Cursor` / `validate_ack` (`app/playback_ack.py`) | ACK production from ledger | M-10 producer (frozen I-03) | adapt | M1 |
| 20 | `_AckInbox` (`tools/live_translate.py`) | ACK consumption at the engine | M-10 consumer (frozen I-03) | adapt | M1 |
| 21 | `synth_scheduler.SynthesisScheduler` / `SynthesisJob` | one worker, bounded queue, timelines, cancel receipts | M-04 | absorb | M3 |
| 22 | `synth_scheduler.CancelToken` | worker cancel signal | M-08 `CancelToken` | wrap -> absorb | M2 |
| 23 | `LiveEngine._queue/_queue_lock/_pump_queue/_pump_guard` | phrase ingress to the engine | M-04 ingress | absorb | M3 |
| 24 | `Engine._incoming_jobs/_incoming_ops/_incoming_cur_op/_incoming_worker_on/_incoming_worker` | incoming synthesis queue + merge | M-04 | absorb | M3 |
| 25 | `Engine._peer_q` / `_peer_loop` | peer ASR/MT ingress | M-04 request class | keep -> absorb | M4 |
| 26 | `IncomingTTSProvider` (`app/incoming_tts.py`) | legacy Tk incoming queue | - | retire with Tk UI | out of Stage 3 |
| 27 | `LiveTranslator._proc_gen` | process generation | M-09 process attempt (kept in transport) | keep | - |
| 28 | `LiveTranslator._lines` | engine stdout queue | M-10 transport | keep (add bound) | M1 |
| 29 | `TtsBackend` / `ENGINE_SPECS` / `ENGINE_IDS` / `create()` (`tools/tts_backends.py`) | backend contract + catalog + factory | M-02 `TTSBackend` + `BackendRegistry` | adapt | M1 |
| 30 | `backend.set_reference()` + `_reference_sig` + `prepare_reference()` | conditioning by reference | M-03 | wrap | M2 |
| 31 | `Zonos3Backend` / `QwenBackend` / `MossRealtimeBackend` / `XttsBackend` | model adapters | `backends.*` | keep as M-02 implementations | M1+ |
| 32 | `MicBridge._phrase/_phrase_pos` | soundboard phrase (not a stream request) | - | keep in MicBridge | - |
| 33 | `MicBridge._mic_blocks/_recent` | capture and "last seconds" | - | keep (capture) | - |
| 34 | `LiveEngine._seg_queue/_seg_worker` | heavy segment work off the callback | - | keep (capture side) | - |
| 35 | `_metrics` dict, `AUDIO_OUTPUT` diagnostics | UI text metrics / diagnostics channel | M-07 view | keep (fields additive) | M1 |
| 36 | `LiveEngine._duck_reasons` | ducking source of truth | M-06 `pending_ms()` feeds it | adapt | M5 |

No row is deleted by this document. Removal happens only in its phase after
acceptance (D-22).

---

## 9. State machines

### 9.1 Model lifecycle (M-09)

```
UNLOADED --select--> LOADING --loaded--> WARMING --warmup ok--> READY
   ^                   |                  |                    |
   |                   | error            | error              | select(other)
   |                   v                  v                    v
   |                 ERROR <--------------+                 SWITCHING
   |                   | retry select                            |
   |                   +------------> LOADING                   v
   +----- unload <------------------------------- UNLOADING <---+

READY --no weights--> MODEL_MISSING --install+select--> LOADING
```

Illegal edges are rejected by `lifecycle.can_transition` (L1-tested).
`READY` implies a warm-up that produced real audio. `MODEL_MISSING` keeps
ASR/MT working.

### 9.2 Request (M-04)

```
QUEUED --admit--> CONDITIONING --ready--> SYNTHESIZING --EOS--> BUFFERED
  |                   |                        |                  |
  | cancel            | cancel                 | cancel           | playback
  v                   v                        v                  v
CANCELLED          CANCELLED               CANCELLED            PLAYING
                                                |                  |
                                                | error            | EOS + played
                                                v                  v
                                    FAILED / PARTIAL_FAILED     DRAINING
                                                                   |     |
                                                                   |     +-- flush --> FLUSHED
                                                                   v
                                                                  DONE
```

Rules: `QUEUED -> CONDITIONING` only with the gate held and lifecycle
READY; `CANCELLED` keeps already-pushed audio (the buffer decides by
`played_ms`); `PARTIAL_FAILED` is distinct from `FAILED`; `DONE` requires
`played_ms == audio_ms` or an explicit flush. Terminal states are final;
a reused id opens a new lifecycle behind a registered barrier.

### 9.3 Buffer (M-05)

```
EMPTY --push--> PREROLL --start_threshold--> HEALTHY --pending<low--> LOW
                  ^                            |                     |
                  |                            | pending==0          |
                  +-------- UNDERRUN <---------+---------------------+
                                 |  push
                                 +-------> HEALTHY (5 ms fade-in)

any state --end_of_request--> DRAINING --read tail--> EMPTY
any state --owner stop------> CLOSED (no push accepted)
```

### 9.4 Playback/device (M-06)

```
CLOSED --start--> OPENING --device ok--> RUNNING
                    |                      |
                    | open failed          | device lost / rate change
                    v                      v
                  FAILED <----------- REOPENING --ok--> RUNNING
                    |                      |
                    | owner stop           | owner stop
                    v                      v
                  STOPPING -------------> STOPPED --> CLOSED
```

Publication rule: `(stream ref, sample_rate, rescaled queue, ledger)` are
published under the sink lock before `start()`; on start failure the
reference is rolled back under the lock and the stream is closed outside it.

### 9.5 ACK cursor (I-03, `AckOrdering`)

```
(no state) --registered--> REGISTERED --buffered/consumed--> ACTIVE
ACTIVE --terminal event--> SEALED --one final consumed--> SEALED
SEALED --new epoch registered--> REGISTERED (new lifecycle)
```

Rejected events: `seq_regression`, `stale_epoch`, `registered_twice`,
`no_registered_barrier`, `consumed_not_monotonic`, `sealed`,
`post_terminal_consumed`.

---

## 10. Sequence diagrams

### 10.1 Normal outgoing request with ACK

```
GUI (app host)                Engine (scheduler)              Device callback
  | speak(text, seq, op)          |                                  |
  |----------------------------->| submit(req) -> token            |
  |                              | ensure_ready (gate, lifecycle)   |
  |                              | cond.get_or_prepare              |
  |                              | stream(text, token)              |
  |<-- stream_start -------------|                                  |
  |<-- chunk(request_id, offset)-|                                  |
  |                              |            buffer.push(chunk) -->|
  |                              |                                  | read()/take
  |                              |                                  | ledger.note_take
  |<-- ack(consumed) ------------|<----- AckHub (GUI thread) --------|
  |                              | credit -> pull next chunk        |
  |<-- stream_end(done) ---------|                                  |
  |                              |                                  | T9 after tail
```

### 10.2 Supersede / cancel

```
new speak(B) while A is playing
  -> scheduler.cancel(A, SUPERSEDED)
     -> token.cancel  (first reason wins)
     -> backend generator raises at the next chunk
     -> buffer keeps A[0:played], discards A[played:]
     -> playback fades 25 ms at the boundary
     -> stream_end(A, cancelled) + metrics(played_ms, wasted_ms)
```

### 10.3 Flush

```
GUI: flush(sink, reason=stopped, epoch=N)
  -> engine: scheduler.flush(sink)
     -> cancel in-flight producers of that sink
     -> buffer.clear(sink) returns discarded frames per request
     -> ledger.note_discard(...)  (never played)
     -> playback fade-out and drain
  <- flush_receipt(sink, discarded_frames, requests, epoch=N)
  -> every affected request gets exactly one terminal event
```

### 10.4 Model switch (cancel-before-switch)

```
set_tts(new)
  -> lifecycle.select(new)          # IPC returns immediately
  -> cancel_all(MODEL_SWITCHED)      # Engine.gen bump absorbed
  -> wait synthesis boundary (bounded drain_timeout)
  -> gate.acquire(OUT, token, gate_timeout)
  -> attempt = attempts.begin()      # _tts_seq += 1
  -> old.unload(); conditioning.invalidate(old); gc; empty_cache
  -> new.load(cond); new.warmup()    # real audio required
  -> if not attempts.is_current(attempt): discard attempt
  -> publish READY (tts_state/tts_ready)
  -> gate.release()
Requests arriving during the switch are rejected fast (`tts_switching`).
```

### 10.5 Backend failure mid-stream

```
backend raises after N chunks
  -> buffer keeps the N chunks (valid audio)
  -> request outcome = PARTIAL_FAILED (or FAILED if N == 0)
  -> stream_end(partial_failed) + tts_error
  -> gate released; scheduler starts the next request
  -> engine stays alive (operation_error, never process ERROR)
```

### 10.6 Device lost / reopen

```
callback error / device dead
  -> playback: REOPENING
  -> try rate candidates (remembered, source, device default, common)
  -> publish stream ref + rescaled queue + ledger under sink lock
  -> start() outside the lock
  -> RUNNING at the accepted rate (or FAILED with an explicit reason)
  -> buffer audio is never dropped by a reopen
```

### 10.7 Incoming path

```
peer PCM -> engine peer queue -> ASR/MT -> peer_text(ru)
  -> GUI incoming_speak(seq, op_id) -> scheduler (LIVE_IN)
  -> incoming_chunk(request_id=in-N) -> monitor/incoming sink buffer
  -> incoming_done (terminal)
  Incoming never enters the CABLE sink (echo guard).
```

---

## 11. Migration phases

| Phase | Work | Absorbs | Exit gate (test level) |
|---|---|---|---|
| **M0** | Freeze `I-01`..`I-03` (this document + code) | - | Coordinator review; L1 green |
| **M1** | Backend protocol adapter; ACK schema frozen (D-26) | `TtsBackend`, `AckHub`/`_AckInbox` | L1 + L2 with Fake |
| **M2** | `CancellationManager`, `ModelLifecycle`, cancellable gate, attempt generation, conditioning wrap | `Engine.gen`, `_tts_seq`, `switch_tts`, `_incoming_floor`, `set_reference` | L1 + L2 (cancel in gate, stale load, one model, recovery) |
| **M3** | Scheduler: synthesis off the IPC loop, priorities, credit, merge | `synth_scheduler`, `_incoming_jobs`, `_queue`/`_pump_queue` | L1 + L2 + IPC responsiveness (< 50 ms during synthesis) |
| **M4** | Peer request class; metrics consolidation | `_peer_q`, `phrase_timing`, ledger views | L1 + L2 |
| **M5** | `AudioChunkBuffer` + `AudioPlayback` for all four sinks; remove the duplicate fallback path | `MicBridge._stream_q/_mon_q`, `_play_queue`, `_incoming_q`, `_clear_play`, `_clear_incoming` | L1 + L2 + L4 (device) |
| **M6** | Delete absorbed code; ROADMAP evidence update | all `absorb` rows | L1-L4 regression; L5 soak/listening (owner) |

Rollback: every phase keeps the old path behind a flag until its exit gate
passes; a failed phase leaves the previous owner intact.

---

## 12. Open items and proposals

Open contract questions (need coordinator/owner decision):

| ID | Question | Default in this contract |
|---|---|---|
| O-01 | Default `SwitchPolicy` timeouts (drain 2 s, gate 10 s, load/warmup 120 s) | Conservative values frozen; tunable by settings later |
| O-02 | Can a backend generator be suspended mid-clause without losing state (U-07)? | Scheduler suspends only between chunks; preemption at seams |
| O-03 | Does a conditioning artifact survive a backend reload (U-06)? | Cache invalidates on unload; recompute is always correct |
| O-04 | Monitor sink has two producers (outgoing dup + incoming) | Buffer ingress is MPSC-serialized; read stays single-consumer |
| O-05 | `set_reference` does not bump `Engine.gen` today (review P2) | Proposal P-04 below |
| O-06 | `_TtsGate` IN starvation under continuous OUT (R-10) | Scheduler aging policy, not a second lock |
| O-07 | T7 on the owner's headset is acoustically unmeasurable | `UNVERIFIED`; T6 + loopback ceiling only by explicit decision |

Proposals to the coordinator (not applied to canonical docs):

- **P-01** Adopt D-26 ACK as the only ACK wire format and add
  `flush_receipt` / additive `cancel_receipt` fields to the protocol doc.
- **P-02** Move the switch transaction timeouts into user settings after the
  first device measurement.
- **P-03** Retire the `LiveEngine` fallback playback only after `MicBridge`
  covers every device; until then `playback_out`/`incoming_out` keep their
  own owner.
- **P-04** `set_reference` must cancel/flush both sinks with
  `VOICE_CHANGED` after the new conditioning is ready (today old-voice
  chunks keep playing).
- **P-05** Emit `stream_end` additively alongside `done`/`incoming_done`
  from day one, so the UI can migrate without a protocol bump.
- **P-06** Add an ACK-based `flow_stall_ms` metric; never drop audio on an
  ACK timeout.
- **P-07** Record `wasted_ms` (synthesized but never played) per cancelled
  request in `stream_metrics`.

---

## 13. Verification and limits

| Check | Result | Evidence |
|---|---|---|
| L1 contract tests | **PASS** (64 tests) | `python -m unittest tests.test_auraloom_stream_contracts` |
| `compileall` of the new package/tests | **PASS** | `python -m compileall -q auraloom_stream tests/test_auraloom_stream_contracts.py` |
| Production import of `auraloom_stream` | **none** | no production file references it |
| L2 (Fake backend, chunk assembly) | **NOT RUN** | needs Stream D's `FakeTTSBackend` |
| L3 (real GPU inference) | **NOT RUN** | central GPU window only |
| L4 (physical T7/e2e) | **NOT RUN** | hardware window only |
| L5 (soak / human listening) | **NOT RUN** | owner-run |

What is not verified: device behaviour, real underrun rates, gate wait
distributions, cancellation latency on hardware, crossfade audibility,
generator suspension safety, conditioning survive-reload. These are
contract questions answered by measurement in later phases, never assumed
here.

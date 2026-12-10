# VOICE_ENGINE_CONTRACTS

Formal contracts for Auraloom's clean-room Voice Generation Backend: AR
generation, conditioning, latent state, streaming vocoder, and hand-off to the
Streaming Engine. Plus the `I-07` proposal.

| Field | Value |
|---|---|
| Document | `VOICE_ENGINE_CONTRACTS.md` |
| Version | 1.0 — **SPEC ONLY** |
| Date | 2026-12-10 |
| Repository | `redz_mx_soundboard` (worktree `B:\Auraloom-Wave1\a`, branch `wave1-a-voice-generation`) |
| Base | `8de9f63` |
| Owner | Stream A |
| Status | `SPECIFIED`; `I-07` is a **proposal** for Stream B / coordinator approval |
| Frozen interfaces | `I-01`..`I-06` are not edited here. Any need for change is a proposal (§10) |
| Companion | `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` (mechanism descriptions) |

> **Clean-room statement.** Same boundary as the companion spec: public facts,
> Auraloom's own design and measurements only; no XTTS code, weights,
> vocabulary, config or other CPML artifact; no copied expression.

**Кратко по-русски.** Контракты собственного генератора Auraloom: AR-генерация,
кондиционирование, латентное состояние, потоковый вокодер, передача в
Streaming Engine и предложение `I-07`. Это спецификация, а не реализация;
`I-01`..`I-06` не изменяются, `I-07` предлагается.

---

## 0. Conventions

Each contract is named `C-<AREA>-<NN>`, versioned, and states:

- **Purpose** and **scope**;
- **Parties** (producer/consumer);
- **Types** (field tables with required/optional markers);
- **Invariants** (`INV-*`, testable statements);
- **Failure modes** (`FM-*`, typed errors);
- **Acceptance** (test level `L1`/`L2`, per `I-05`).

Rules:

1. An interface is documented in one place and referenced, never redefined
   (`AGENT_PARALLEL_WORK_PLAN.md` §5).
2. Producers never widen their own interface to make a consumer's test pass.
3. Anything not expressible through `I-01`/`I-02` is listed as an open question
   or a proposal (§10), never invented unilaterally.
4. Status of every contract in this document: `SPECIFIED` (no implementation).

---

## 1. Contract map

| Contract | Subject | Maps to | Producer → Consumer |
|---|---|---|---|
| `C-GEN-01` | Autoregressive generation | `I-01.stream`, `I-02` metrics | Generator → engine |
| `C-COND-01` | Conditioning artifact | `I-01.prepare_conditioning`, `I-07` schema | Generator → conditioning cache |
| `C-LAT-01` | Latent and per-request state | `I-01` (opaque handle) | Generator internal |
| `C-VOC-01` | Streaming vocoder | `I-01.stream` (PCM output) | Generator internal → chunk assembler |
| `C-IO-01` | Hand-off to Streaming Engine | `I-02` events | Backend adapter → engine |
| `I-07` | Capability descriptor + conditioning schema | proposed | A → B/coordinator |

`I-01` is the backend protocol plus `BackendCapabilities`; `I-02` is
`StreamRequest` / `AudioChunk` / `StreamMetrics` (`AGENT_PARALLEL_WORK_PLAN.md`
§5). Field names below follow the Stage-2 design baseline
(`AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` §3.3); Stream B's final schemas win
on conflict.

---

## 2. C-GEN-01 — Autoregressive generation

### 2.1 Purpose and parties

The generator turns one `StreamRequest` into an ordered frame stream.
Producer: generator backend. Consumer: chunk assembler / vocoder
(`C-VOC-01`).

### 2.2 Types

```text
GenerationRequest {
  request_id: str           # required, opaque, unique per lifecycle
  op_id: str                # required, attempt generation
  text: str                 # required, normalized
  lang: str                 # required, e.g. "ru", "es"
  params: SynthParams       # required: temperature, top_k, top_p, max_tokens, seed
  conditioning: ArtifactHandle  # required, immutable
  cancel: CancelToken       # required
}

FrameEvent {
  request_id, op_id, seq: int
  frame: LatentRow | CodebookRow  # union, model-dependent
  t_ms: int                  # monotonic
}

GenerationEnd {
  request_id, op_id
  outcome: "EOS" | "MAX_TOKENS" | "CLAUSE_BUDGET" | "CANCELLED" | "FAILED" | "PARTIAL_FAILED"
  frames: int
  reason: str                # required when not EOS
}
```

### 2.3 Invariants

| ID | Invariant |
|---|---|
| `INV-GEN-1` | Exactly one `GenerationEnd` per request; no frame after it. |
| `INV-GEN-2` | `seq` is strictly increasing per `(request_id, op_id)`; no gaps. |
| `INV-GEN-3` | The cancel token is checked at least once per generated row and before every prefill; a cancelled request emits no new frame. |
| `INV-GEN-4` | Per-request state (KV cache, prefix cache) is dropped on end/cancel/error and never reused by another request (`CR-03`). |
| `INV-GEN-5` | Same seed + same inputs + deterministic mode ⇒ identical frames. |
| `INV-GEN-6` | Generation never runs in the audio callback. |
| `INV-GEN-7` | The model never asks for or uses a model name at the engine boundary; capability values only (`SR-01`). |

### 2.4 Failure modes

| ID | Condition | Behaviour |
|---|---|---|
| `FM-GEN-1` | Unsupported language | Reject before prefill; typed `UNSUPPORTED_LANGUAGE` |
| `FM-GEN-2` | Invalid/empty text | Reject; typed `BAD_REQUEST` |
| `FM-GEN-3` | Conditioning handle invalidated mid-request | Abort as `FAILED` with `CONDITIONING_INVALID`; one terminal event |
| `FM-GEN-4` | Cancel during step | `GenerationEnd(CANCELLED)`; no partial frame emitted after cancel |
| `FM-GEN-5` | Sampling produces EOS at step 0 | Valid empty generation, `EOS`, `frames=0`; not an error |

### 2.5 Acceptance

`L1`: schema validation, cancel-token checks, deterministic seed, state-leak
test after cancel. `L2`: fake generator with deterministic delays. `L3`: only in
the central GPU window.

---

## 3. C-COND-01 — Conditioning artifact

### 3.1 Purpose and parties

One immutable artifact per reference, shared by all requests that use the same
voice. Producer: prefix/speaker encoders (M-23/M-24) via the backend.
Consumer: conditioning cache (M-03) and the generator.

### 3.2 Artifact schema (proposal for `I-07` part 2)

```text
ConditioningArtifact {
  schema_version: str        # required, e.g. "auraloom.cond/1"
  backend_id: str            # required
  model_revision: str        # required, pinned
  reference: {
    abspath: str, size: int, mtime_ns: int,
    sha256: str | null       # optional, recommended
  }
  prefix: {
    latents: bytes           # required, fixed length, dtype/shape declared
    length: int
    dtype: "float16" | "float32" | "bfloat16"
    shape: [int, ...]
  }
  speaker: {
    embedding: bytes         # required
    dim: int
    dtype: ...
    encoder_id: str          # required, e.g. "ecapa-tdnn:<hash>"
    encoder_licence: str     # required, SPDX or UNVERIFIED
  }
  reference_seconds: float
  created_ts: float          # unix time
  producer_versions: dict    # required: encoder + model versions
  language_independent: bool # required, true per VC-06 design
  bytes: int                 # required, for cache accounting
}
```

The schema is a **proposal**; Stream B approves it. Bytes fields are opaque to
the engine: the engine never interprets embeddings.

### 3.3 Invariants

| ID | Invariant |
|---|---|
| `INV-COND-1` | An artifact is immutable after publication; mutation attempts fail. |
| `INV-COND-2` | The reference file is never written, renamed or deleted by conditioning (`VC-01`). |
| `INV-COND-3` | The cache key includes the reference signature; a changed file is a miss (`CR-01`). |
| `INV-COND-4` | Two requests with the same voice share one artifact instance (`CR-02`). |
| `INV-COND-5` | Invalidation on reference change, model unload/switch; eviction releases CUDA memory under the gate. |
| `INV-COND-6` | Artifacts never appear in diagnostics, logs or metrics; only counts and timings (`CR-09`). |
| `INV-COND-7` | An artifact carries no text, no raw audio and no consent data; voice rights live in the provenance record (`VC-08`, `LC-06`). |

### 3.4 Failure modes

| ID | Condition | Behaviour |
|---|---|---|
| `FM-COND-1` | Reference missing/unreadable | Typed error; engine alive |
| `FM-COND-2` | No speech / silence | Typed error (existing product precedent: silence check in `tts_backends.py`) |
| `FM-COND-3` | Reference longer than the limit | Explicit clip policy with a recorded flag; never silent truncation without a flag |
| `FM-COND-4` | Encoder licence unrecorded | Artifact is not produced for a commercial configuration (`VC-03`) |

### 3.5 Acceptance

`L1`: immutability, cache hit/miss, invalidation, sharing, bounded memory,
diagnostics privacy. No `L3` claim until the encoders exist.

---

## 4. C-LAT-01 — Latent and per-request state

### 4.1 Purpose and parties

Define the opaque per-request state and the latent frame type that stays
inside the backend. Producer/consumer: the generator itself; the engine only
sees an opaque request handle.

### 4.2 Types

```text
LatentRow = Tensor[float]     # hidden row(s), model-dependent shape
CodebookRow = Tensor[int]     # alternative representation
RequestState {
  request_id, op_id
  lm_state      # KV cache + prefix cache; bounded by max_tokens
  voc_state     # vocoder carry buffers; bounded by receptive field
  frame_queue   # bounded by max_lookahead_ms
  cond_handle   # borrowed immutable artifact
  bytes_estimate: int
}
```

### 4.3 Invariants

| ID | Invariant |
|---|---|
| `INV-LAT-1` | State belongs to exactly one request; no cross-request sharing except the immutable artifact (`CR-03`). |
| `INV-LAT-2` | `lm_state` is bounded by `max_tokens` × per-token cache size; `frame_queue` by `max_lookahead_ms`. |
| `INV-LAT-3` | Primed/forked state is forbidden until a state-equivalence test passes (`CR-04`, today `UNVERIFIED`). |
| `INV-LAT-4` | Suspend/resume is only advertised if the capability proves it (`U-07`); default is `NONE`. |
| `INV-LAT-5` | State is released in order: stop producing → drop state → release gate → `gc`/`empty_cache` (`MR-04`). |
| `INV-LAT-6` | No latent, cache or embedding crosses `I-02` (§9 of the companion spec). |

### 4.4 Failure modes

| ID | Condition | Behaviour |
|---|---|---|
| `FM-LAT-1` | State leak after cancel | Test failure; must be impossible by construction |
| `FM-LAT-2` | OOM during prefill | Typed `OUT_OF_MEMORY`; unload/evict policy; engine alive |
| `FM-LAT-3` | Resume after suspend produces different frames | `UNVERIFIED` → do not advertise resume |

### 4.5 Acceptance

`L1`: state-leak test, bounded-memory math test, release-order test with a fake
allocator.

---

## 5. C-VOC-01 — Streaming vocoder

### 5.1 Purpose and parties

Convert frames into PCM incrementally and statefully. Producer: vocoder
(M-25). Consumer: chunk assembler → `C-IO-01`.

### 5.2 Types

```text
VocRequest {
  frames: Iterable[FrameEvent]
  speaker: SpeakerEmbeddingRef   # borrowed from artifact
  sample_rate: int               # native
}
VocChunk {
  request_id, op_id, seq
  pcm: float32[]                 # mono, native rate
  frames_consumed: int
  seam: bool                     # boundary needs crossfade policy
  t_ms: int
}
```

### 5.3 Invariants

| ID | Invariant |
|---|---|
| `INV-VOC-1` | Every frame is decoded exactly once; no full-prefix re-vocoding (`SR-03`). |
| `INV-VOC-2` | Output starts at frame/hop boundaries or is explicitly crossfaded (`SR-05`). |
| `INV-VOC-3` | Speaker conditioning is frozen across chunks; no re-encoding per chunk (`VC-10`). |
| `INV-VOC-4` | The vocoder state is per request and dropped on end/cancel. |
| `INV-VOC-5` | PCM is finite (NaN/inf sanitized), mono, native rate; one resample at ingress. |
| `INV-VOC-6` | A vocoder failure after partial output yields `PARTIAL_FAILED`, not `FAILED` (`SR-15`). |
| `INV-VOC-7` | Seam acceptance requires SNR + click detector + blind A/B; SNR alone is not quality (`VC-09`). |

### 5.4 Failure modes

| ID | Condition | Behaviour |
|---|---|---|
| `FM-VOC-1` | NaN/inf in PCM | Sanitize, count, never emit NaN |
| `FM-VOC-2` | State mismatch after resume | Refuse resume; regenerate from the last safe boundary |
| `FM-VOC-3` | Slow vocoder (RTF ≥ 1) | Backpressure; explicit underrun/credit accounting; no silent drop |

### 5.5 Acceptance

`L1`: frame-boundary math, state carry equality, NaN guard. `L2`: fake vocoder
with deterministic chunk sizes. `L3`: RTF and first-fragment time in the GPU
window. `L5`: blind listening planned, never inferred.

---

## 6. C-IO-01 — Hand-off to the Streaming Engine

### 6.1 Purpose and parties

Define the exchange across `I-01`/`I-02`. Producer: backend adapter.
Consumer: `auraloom_stream`. Reverse direction: engine sends requests, cancel,
ACK credit, flush.

### 6.2 Types (baseline; Stream B's schemas win)

```text
# engine -> backend (I-01 / I-02)
StreamRequest { request_id, op_id, text, lang, params, sink_id }
CancelToken   { request_id, op_id, cancelled: bool, reason: str }
AckCredit     { request_id, epoch, sink_id, kind: "registered"|"buffered"|"consumed",
                frames: int, sample_rate: int, seq: int }   # D-26 schema

# backend -> engine (I-02)
StreamStart { request_id, op_id, seq, backend_id, sample_rate, cond_hit: bool, cond_ms: int }
AudioChunk  { request_id, op_id, seq, pcm, offset_ms, seam: bool }
StreamEnd   { request_id, op_id, outcome: enum, first_chunk_ms, synth_ms, audio_ms }
StreamMetrics { request_id, marks: {T3,T4,T5,T8}, counters... }  # privacy: no text/audio/embeddings
```

### 6.3 Invariants

| ID | Invariant |
|---|---|
| `INV-IO-1` | `AudioChunk`s are ordered by `seq`; `offset_ms` is monotone and equals the sum of previous PCM durations. |
| `INV-IO-2` | Exactly one `StreamEnd` per request; `outcome` is an enum including `PARTIAL_FAILED` and `CANCELLED`. |
| `INV-IO-3` | A chunk in flight after `cancel` is discardable by `(request_id, op_id, offset)` and never counted as played. |
| `INV-IO-4` | `played_ms` is never produced by the generator; only the playback consumer reports it (`D-16`, `D-26`). |
| `INV-IO-5` | Metrics contain no text, audio or embeddings; T6/T7 are not reported as T3/T4 (`SR-11`). |
| `INV-IO-6` | The generator never blocks the IPC loop; synthesis runs on scheduler workers (`D-31`). |
| `INV-IO-7` | Protocol v3 is additive: unknown fields/events are ignored; `PROTOCOL_VERSION` changes only on removal. |
| `INV-IO-8` | One request has one owner of its output queue; no second control plane (`D-22`). |

### 6.4 Failure modes

| ID | Condition | Behaviour |
|---|---|---|
| `FM-IO-1` | Duplicate terminal event | Rejected by the engine; one terminal event only |
| `FM-IO-2` | Stale ACK after unload/switch | Ignored by attempt generation, never resurrects a request (`D-24`, `D-26`) |
| `FM-IO-3` | Ack for unattributed/unknown request | Rejected by contract; ledger remains source of truth |
| `FM-IO-4` | Slow GUI / full pipe | Bounded coalescing, non-blocking send; never blocks synthesis (`D-27`) |
| `FM-IO-5` | `flush` mid-stream | Policy gap: must define played offsets, crossfade, metrics (open question Q-07) |

### 6.5 Acceptance

`L1`: schema validation, monotone offsets, terminal-event uniqueness, stale ACK
ignored, metrics privacy lint. `L2`: fake backend end-to-end through the
protocol.

---

## 7. `I-07` proposal — generator capability descriptor + conditioning schema

Status: **proposed by A, to be approved by B/coordinator.** Not frozen.

### 7.1 GeneratorCapabilities

```text
GeneratorCapabilities {
  schema_version: str          # "auraloom.gencap/1"
  streaming_mode: "INCREMENTAL" | "CLAUSE" | "ONESHOT"
  suspend_resume: "NONE" | "BOUNDARY" | "MID_CLAUSE"   # default NONE (§U-07)
  conditioning_lifecycle: "PER_REQUEST" | "CACHED" | "SURVIVES_RELOAD"
  cancel_granularity: "CHUNK" | "FRAME" | "STEP"
  early_partial_decode: "OFF" | "ON"      # default OFF (D-25)
  latent_handoff: "PCM_ONLY"              # only defined value in this wave
  sample_rate: int
  languages: [str]                       # evidence-backed only (VC-12)
  max_lookahead_ms: int                  # policy bound, design default 1500
  max_tokens: int
  supports_conditioning_share: bool       # artifact shareable across requests
  supports_warmup: bool
  metrics_marks: [str]                   # subset of T3,T4,T5,T8 produced by the backend
}
```

Design intent: the scheduler plans from these values without knowing the
model (`SR-01`); every field has a conservative default so an older backend
still works.

### 7.2 ConditioningArtifact schema

See `C-COND-01` §3.2. Approval questions for B:

1. Should `reference.sha256` be required instead of optional? (Cost: one full
   file read per intake; benefit: robust against timestamp tricks.)
2. Is `bytes` provided by the producer or computed by the cache?
3. Does the cache store artifacts in host RAM, engine RAM or GPU, and who
   decides eviction under the gate?

### 7.3 Compatibility

Additive fields only; unknown fields ignored. A capability the engine does
not understand must degrade to the safe default (`ONESHOT`, `suspend_resume:
NONE`, `early_partial_decode: OFF`), never to an optimistic assumption.

---

## 8. Failure-mode index

| ID | Contract | Severity |
|---|---|---|
| `FM-GEN-1`..`5` | `C-GEN-01` | Per request |
| `FM-COND-1`..`4` | `C-COND-01` | Per request / legal |
| `FM-LAT-1`..`3` | `C-LAT-01` | Engine stability |
| `FM-VOC-1`..`3` | `C-VOC-01` | Per request / quality |
| `FM-IO-1`..`5` | `C-IO-01` | Protocol integrity |

A phrase error never kills the engine (`SR-15`); `MODEL_MISSING` is not
`ERROR`; `PARTIAL_FAILED` is distinct from `FAILED`.

---

## 9. Acceptance matrix (L1/L2, when code exists)

| Test | Contract | Behaviour proved | Level |
|---|---|---|---|
| Deterministic seed | `C-GEN-01` | Reproducibility | L1 |
| Cancel mid-generation | `C-GEN-01`, `C-LAT-01` | No leak, one terminal event | L1 |
| Artifact immutability | `C-COND-01` | Mutation rejected | L1 |
| Cache hit/miss/invalidation | `C-COND-01` | Signature key works | L1 |
| Diagnostics privacy | `C-COND-01`, `C-IO-01` | No text/audio/embeddings | L1 |
| Frame-boundary math | `C-VOC-01` | No off-by-one in chunk sizes | L1 |
| State carry equality | `C-VOC-01` | Stream == whole decode (numeric) | L1 |
| Offset monotonicity | `C-IO-01` | `offset_ms` = sum of durations | L1 |
| Stale ACK ignored | `C-IO-01` | Epoch/attempt semantics | L1 |
| Fake backend end-to-end | all | Protocol ordering and backpressure | L2 |
| Perceptual parity | `C-VOC-01` | Quality (not SNR) | L5 later |

---

## 10. Change requests and proposals

No change to `I-01`..`I-06` is requested in this wave. Recorded needs:

| ID | Need | Status |
|---|---|---|
| `CR-A-01` | `flush` semantics (played offsets, crossfade, metrics) | Open question to Stream B; not a unilateral change |
| `CR-A-02` | Latent-level hand-off, if ever needed | Not requested; would require a `PROPOSAL_<topic>.md` |
| `CR-A-03` | `I-07` approval (capabilities + artifact schema) | Proposal in §7, pending B/coordinator |

If a change becomes necessary, a separate `PROPOSAL_<topic>.md` is written in
this branch; `I-01`..`I-06` are never edited from Stream A.

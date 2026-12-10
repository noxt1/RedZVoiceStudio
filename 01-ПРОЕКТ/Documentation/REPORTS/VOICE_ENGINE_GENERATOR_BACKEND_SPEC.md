# VOICE_ENGINE_GENERATOR_BACKEND_SPEC

Technical specification of Auraloom's own Voice Generation Backend (clean-room).
This document is a specification, not an implementation.

| Field | Value |
|---|---|
| Document | `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` |
| Version | 1.0 — **SPEC ONLY** (no clean-room code exists) |
| Date | 2026-12-10 |
| Repository | `redz_mx_soundboard` (worktree `B:\Auraloom-Wave1\a`, branch `wave1-a-voice-generation`) |
| Base | `8de9f63` |
| Owner | Stream A (voice generation) |
| Roadmap stage | Stage 2 (`REVIEW`) input; Stage 4 (`NOT STARTED`) for training |
| Status | `SPECIFIED` — every mechanism is specified; **none is implemented in Auraloom's own engine** |
| Interfaces | Consumes `I-01`, `I-02`, `I-05`, `I-06`; proposes `I-07`. `I-01`..`I-06` are frozen for this wave and are not edited here. |
| Companion | `VOICE_ENGINE_CONTRACTS.md` (formal contracts and `I-07` proposal) |

> **Clean-room statement.** This specification is derived from Auraloom's own
> design documents, Auraloom's own measurements and the public architectural
> description of XTTS-v2 as summarised by the project. It contains no XTTS
> source code, no Coqui Public Model License (CPML) weights, vocabulary,
> configuration or other model artifacts, and no copied expression. XTTS-v2 is
> treated strictly as a research object. Architectural similarity is not legal
> clearance: the licence question stays with the owner and a lawyer (`LC-05`,
> `LC-08`).

**Кратко по-русски.** Спека собственного голосового генератора Auraloom
(clean-room): авторегрессивная генерация, кондиционирование голоса, спикерное
представление и латентное состояние, кэш кондиционирования, зависимый от модели
вокодер, инкрементальная генерация и передача промежуточного представления в
Streaming Engine. Для каждого механизма указаны назначение, входы/выходы,
статус реализации, доказательства, ограничения, ожидаемая цена по времени и
памяти и неизвестные. Ни один механизм не объявлен реализованным: кода
собственного движка нет, единственные локальные стриминговые доказательства
получены на чужой модели Zonos и помечены как внешние.

---

## 0. Evidence and status vocabulary

### 0.1 Evidence labels

Reused from `Documentation/README.md`, `TEST_RESULTS.md` and
`AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` §0:

| Label | Meaning |
|---|---|
| `MEASURED` | Reproduced in this repository on this machine, with a recorded run |
| `DERIVED` | Computed from other recorded numbers |
| `ESTIMATED` | Estimate from parameter counts or known facts; not measured |
| `CLAIMED` | Vendor/author statement; method may be unspecified |
| `UNVERIFIED` | Not checked; must not be treated as true |

### 0.2 Implementation-status labels (this document)

`IMPLEMENTED` is reserved for code that exists and runs in this repository.
Because no clean-room generator code exists, no mechanism below carries it.

| Status | Meaning |
|---|---|
| `SPECIFIED` | Written in this document with inputs, outputs, invariants, limits |
| `DESIGN` | Existing module design from `AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` §3.2 |
| `PLANNED` | Module planned, no code |
| `EXTERNAL-PROTOTYPE` | Evidence from the Zonos Stage 1 prototype or historical XTTS-era product code; **not** Auraloom's own engine |
| `PRODUCT-PARTIAL` | A minimal existing product mechanism that the future backend must absorb (e.g. `_reference_sig`) |
| `NOT STARTED` | Nothing exists and nothing is designed beyond the Stage 2 sketch |

A mechanism is never promoted from `SPECIFIED` to `IMPLEMENTED` without code
and a run. This follows `AGENTS.md` §2.7 and `Documentation/README.md`
("статусы честные").

---

## 1. Purpose, scope and position in the architecture

### 1.1 Purpose

The generator backend is the model-dependent half of Auraloom's voice engine:
it turns text plus a voice reference into a stream of audio chunks. The
Streaming Engine (`auraloom_stream`, Stream B) is the model-agnostic half:
scheduling, buffering, playback ownership, cancellation transport and metrics.
This document fixes the generator side so that it can be implemented through
Stream B's `I-01`/`I-02` protocol without inventing a second backend contract
(work package A §4, §6).

### 1.2 Scope

In scope: autoregressive generation, voice conditioning, speaker
representation and latent state, conditioning cache and reuse, the
model-dependent vocoder, incremental generation, and the hand-off of the
intermediate representation to the Streaming Engine.

Out of scope: training (Stage 4), dataset acquisition, text frontend and
tokenizer details (M-20/M-21, mentioned only where the generator consumes
them), scheduler/buffer/playback internals (Stream B), legal conclusions.

### 1.3 Position in the process architecture

The product keeps two processes: the PySide6/QML GUI (never imports torch) and
the engine host (`tools/live_translate.py` child process). The generator lives
in the engine host behind the backend adapter (M-11). The hand-off to the
engine is the `TTSBackend` protocol boundary (`I-01`), and the hand-off to the
app host is the JSON-lines transport (`I-02`, protocol v3, additive only).

```
text + reference
   │
   ▼
┌───────────────────────── ENGINE HOST ─────────────────────────┐
│ StreamRequest (I-01/I-02)                                      │
│   │                                                            │
│   ▼                                                            │
│ Scheduler / ModelGate  ──►  Generator backend adapter (M-11)   │
│                              │                                 │
│                              ├─ text frontend / tokenizer      │
│                              ├─ conditioning artifact (M-03)  │
│                              ├─ AR token LM (M-22)            │
│                              ├─ latent frame stream          │
│                              ├─ chunk assembler (M-26)       │
│                              └─ streaming vocoder (M-25)     │
│                              │ AudioChunk (PCM)              │
│   ▼                                                            │
│ StreamMetrics / transport (I-02)                               │
└────────────────────────────────────────────────────────────────┘
   │ chunk / stream_start / stream_end / metrics
   ▼
APP HOST: AudioChunkBuffer → AudioPlayback → sinks
   │ ack / cancel / flush
   └──────────────────────► engine
```

The generator is model-dependent; the engine is not. That boundary is the
central design rule of this document.

### 1.4 What this document is not

- Not an XTTS clone or a reimplementation of XTTS code.
- Not a quality claim: architecture is reproducible, quality depends on data
  and training that Auraloom does not have (`U-01`).
- Not a run: no test was executed for this document, so `TEST_RESULTS.md` is
  unchanged.
- Not an interface change: `I-01`..`I-06` are frozen; only the `I-07` proposal
  is in `VOICE_ENGINE_CONTRACTS.md` §7.

---

## 2. Generator capability model (summary of the `I-07` proposal)

Every backend declares capabilities; the scheduler plans from capabilities,
never from a model name (`SR-01`). The full field proposal is in
`VOICE_ENGINE_CONTRACTS.md` §7.

| Capability | Values | Meaning |
|---|---|---|
| `streaming_mode` | `INCREMENTAL` / `CLAUSE` / `ONESHOT` | Whether audio is produced during decode, per clause, or after one full generation |
| `suspend_resume` | `NONE` / `BOUNDARY` / `MID_CLAUSE` | Whether a generation can be paused and resumed without regeneration (`U-07`; default `NONE` until proven) |
| `conditioning_lifecycle` | `PER_REQUEST` / `CACHED` / `SURVIVES_RELOAD` | Whether an artifact can be reused, and whether it survives a backend reload (`U-06`) |
| `cancel_granularity` | `CHUNK` / `FRAME` / `STEP` | The finest point at which a cancel token is checked |
| `early_partial_decode` | `OFF` / `ON` | Early partial-frame decode is `OFF` by default (`D-25`) |
| `latent_handoff` | `PCM_ONLY` | What crosses `I-02`; `PCM_ONLY` is the only value defined in this wave |
| `max_lookahead_ms` | integer | Policy bound for unplayed audio per request (`SR-06`, default 1500 ms as a design value) |
| `sample_rate` | integer | Native model rate of the produced PCM |
| `languages` | list | Languages with evidence, not aspiration (`VC-12`) |

---

## 3. Autoregressive generation (M-22)

### 3.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Turn text tokens plus conditioning into a low-rate stream of latent frames (one AR stage), from which the vocoder produces waveform |
| **Inputs** | `StreamRequest`: normalized text or token ids, language tag, `SynthParams` (temperature, top-k/top-p, max tokens, seed), immutable `ConditioningArtifact`, `CancelToken` |
| **Outputs** | Latent frame stream (hidden states or codebook rows at the model's native rate); mark `T3` (first latent); stop reason (`EOS`, `MAX_TOKENS`, `CLAUSE_BUDGET`, `CANCELLED`, `ERROR`); per-step counters |
| **Implementation status** | `SPECIFIED`. No clean-room prototype: `01-ПРОЕКТ/experiments/voice_engine_cleanroom/` does not exist. The mechanism class is evidenced only by an external model (`EXTERNAL-PROTOTYPE`) |
| **Evidence** | Public GPT-style autoregressive inference facts (`P-08`); Zonos Stage 1 prefix prototype measured LM-dominated first-chunk latency (`P-15`, `MEASURED`, external); XTTS historical numbers (`AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` §10.1, labelled) |
| **Limits** | Token rate, codebook count, context length and parameter budget are not chosen; quality is `U-01`/`U-14`; KV-cache primed/forked state is `UNVERIFIED` (`CR-04`); speculative decoding acceptance unmeasured (`U-21`) |
| **Expected time/memory cost** | `ESTIMATED` by formula, not measured. Weights ≈ parameters × bytes/param (0.5B in bf16 ≈ 1 GB, `MR-09`). KV cache ≈ `2 × layers × heads × head_dim × seq_len × bytes` per request; worked example: 24 layers, 16 heads × 64 dim, bf16 → ≈ 98 KB/token → ≈ 98 MB at 1000 tokens (`ESTIMATED`, not a model decision). Step time unknown until Stage 4 |
| **Unknowns** | Token rate (`P-01` is XTTS-specific), codebooks, prefix length, parameter budget, whether hidden latents are vocodable without joint training (`P-02`), `U-07`, `U-21` |

### 3.2 Mechanism

1. **Prefill.** Embed text tokens, prepend the conditioning prefix latents and
   the language tag, run one forward pass, create the per-request state
   (KV cache and prefix cache). `T2` marks "prefill done, first LM step".
2. **Row loop.** At each step, sample one token per codebook (delayed /
   multi-codebook pattern is a model property) or one hidden row; append to the
   state; expose the hidden row to the frame assembler.
3. **Sampling.** Sampling (not beam search) with seeded RNG for deterministic
   tests; parameters are `SynthParams`, never constants.
4. **Stop.** `EOS`, `max_tokens`, clause budget, or a cancelled token. Exactly
   one terminal outcome is reported.

The AR stage is *one* stage over a low-rate token stream (`P-01`). The
21.53 Hz class rate is an XTTS-specific choice, not a universal property: Zonos
runs near 15 Hz and Qwen at 12 Hz (`STAGE_2_ARCHITECTURE_REVIEW` §2.3). The
rate for Auraloom's own model is an ablation question.

Two variants are kept open, because `P-02` (hidden latent straight into the
vocoder, no codec in the hot path) is an XTTS inference trick that requires a
vocoder trained on LM latents:

- **V-LATENT** (default specification): hidden row → vocoder, no discrete
  codec in the hot path.
- **V-DISCRETE** (alternative): codebook rows → codec decoder → vocoder.

The contract (`C-GEN-01`) is written on the frame stream so both variants fit;
the choice is an ablation, not a commitment.

### 3.3 Invariants

- Only the newest token is embedded per step; state is not recomputed
  (`P-08` design).
- Per-request state never leaks across requests (`CR-03`).
- The cancel token is checked at least once per generated row/chunk
  (`SR-07`).
- Generation and sampling never run in the audio callback.
- The same seed and inputs produce the same frames (deterministic test mode).

### 3.4 What is not claimed

- That a KV cache exists in Auraloom's own engine: it does not; the mechanism
  is specified only.
- That the Zonos measured TTFA (~300 ms P50 with prefix) transfers to
  Auraloom's model: it is evidence about the mechanism class on another model.
- That hidden-latent vocoding works without training the vocoder on those
  latents.

---

## 4. Voice conditioning (M-23, M-24)

### 4.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Convert one immutable reference into a reusable conditioning artifact: (a) a fixed-length semantic/prosodic prefix for the LM and (b) a timbre embedding for the vocoder |
| **Inputs** | `reference.wav` (immutable, never overwritten), optional reference text, optional language (text frontend only), backend id, model revision, artifact schema version |
| **Outputs** | `ConditioningArtifact` (immutable): schema version, backend id, model revision, reference signature `(abspath, size, mtime_ns)` + optional SHA-256, prefix latents, speaker embedding, producer versions, creation timestamp, byte size |
| **Implementation status** | Encoders: `PLANNED` (M-23/M-24). The product has only `set_reference()` + `_reference_sig` (`tools/tts_backends.py:619-624,705`), classified `PRODUCT-PARTIAL` / `MINIMAL` in `STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` §3.5. No artifact, no cache, no immutability test |
| **Evidence** | `CR-01`..`CR-09`, `VC-01`..`VC-12`; XTTS historical conditioning cost 1.37 s first / 0.03 s cached (`MEASURED`, historical, external); `D-15` provenance rules |
| **Limits** | Quality `U-14`; reference-length limits (product accepts up to 45 s; XTTS model card class ~6 s); multi-reference 6-s chunk averaging is XTTS-specific (`VC-05`, flagged); speaker-encoder licence and checkpoint hash must be recorded (`VC-03`); cross-lingual transfer `UNVERIFIED` (`VC-06`) |
| **Expected time/memory cost** | `ESTIMATED`: one mel extraction + prefix-encoder pass over 6–45 s of audio and one speaker-encoder pass over the waveform, tens–hundreds of ms on RTX 5080; artifact memory dominated by prefix latents and embedding, well under 1 MB each (`ESTIMATED`); historical XTTS first cost 1.37 s shows the order of magnitude. Cache hit avoids all of it |
| **Unknowns** | `U-06` (artifact survives reload?), `U-10`/`U-11` (CPML scope/rights holder), speaker-encoder choice and licence, whether timbre embedding transfers RU↔ES |

### 4.2 Dual conditioning

Two independent signals (`P-04`, `VC-02`):

- **Prefix (semantic/prosodic)** goes to the LM. It compresses the reference
  mel into a fixed small prefix (`P-05` Perceiver-style; the length is a tuning
  parameter, and 32 latents is XTTS-specific). Prefill cost is independent of
  reference length.
- **Timbre embedding** goes to the vocoder, injected at input and after each
  upsampling stage, or an equivalent per-stage scheme. The dimension and
  injection points are model-dependent.

Ablation (`VC-02`): removing either signal must measurably degrade cloning
under a fixed test; until that test exists, neither is declared necessary.

### 4.3 Reference intake rules

- `reference.wav` is opened read-only and never modified (`VC-01`).
- The signature drives invalidation; derived artifacts live in a separate
  directory.
- Only voices with documented consent/licence are accepted (`VC-08`,
  `LC-06`); voice rights are a separate layer from the model licence.
- Conditioning is language-independent; language lives in the text frontend
  (`VC-06`).
- Conditioning is computed once per reference and request-shared, never per
  phrase (`VC-04`, `CR-02`).

---

## 5. Speaker representation and latent state

### 5.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Define what the speaker representation is, what per-request latent state exists, who owns each piece, and how it is released |
| **Inputs** | `ConditioningArtifact` (immutable), request parameters |
| **Outputs** | Per-request state object; a state snapshot for metrics (counts, bytes; never embeddings or text in diagnostics) |
| **Implementation status** | `SPECIFIED`; no clean-room code. Product evidence exists for playback-side state ownership only (`SinkLedger`, ACK contract `D-26`) |
| **Evidence** | `CR-02`/`CR-03`/`CR-04`; `VC-10`; `P-08`; `D-16`, `D-26` (consumer-owned played state) |
| **Limits** | No cross-request sharing except the immutable artifact; primed/forked state allowed only after a state-equivalence test (`CR-04`, currently `UNVERIFIED`); suspend/resume unproven (`U-07`) |
| **Expected time/memory cost** | `ESTIMATED`: KV cache as in §3.1 plus vocoder carry buffers (a few frames) and a bounded frame queue (`SR-06`). The 1500 ms lookahead at 24 kHz mono float32 ≈ 144 KB of PCM; the latent queue is smaller |
| **Unknowns** | `U-07`, `U-18` (long-session drift), `U-19` (stateful vocoder perceptual parity) |

### 5.2 State ownership

| State | Owner | Lifetime | Shareable? |
|---|---|---|---|
| Prefix latents + speaker embedding | `ConditioningArtifact` (M-03 cache) | Until invalidation | Yes, immutable (`CR-02`) |
| LM KV cache + prefix cache | Request | Created at prefill, dropped at end/cancel | No (`CR-03`, `CR-04`) |
| Vocoder carry state (overlap, iSTFT phase) | Request | Created at first frame, dropped at end/cancel | No |
| Frame/chunk buffer | Request | Bounded by lookahead | No |
| `played_ms` / `buffered_ms` | Playback owner (`SinkLedger`), via ACK | Per request epoch | No (`D-16`, `D-26`) |

The speaker representation is the timbre embedding inside the artifact; it is
frozen for the request and never re-encoded per chunk (`VC-10`). The generator
must never own playback accounting: `played_ms` comes only from the device
callback (`D-16`, `D-23`, `D-26`).

### 5.3 Release rules

On end, cancel or error: close the generator, drop per-request state, release
the model gate, then `gc.collect()` + `torch.cuda.empty_cache()` under the gate
(`MR-04`). Retained allocator memory is reported as reserved vs allocated, not
as a leak.

---

## 6. Cache and reuse of conditioning (M-03)

### 6.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Avoid recomputing conditioning per phrase; share one immutable artifact across outgoing and incoming requests |
| **Inputs** | Reference signature + optional reference-text hash + backend id + model revision + schema version |
| **Outputs** | Cache hit/miss, artifact handle, eviction, bytes/VRAM accounting |
| **Implementation status** | `SPECIFIED`. Product has no LRU cache today (`PRODUCT-PARTIAL`: only `_reference_sig`) |
| **Evidence** | `CR-01`..`CR-09`; XTTS 1.37 s → 0.03 s (`MEASURED`, historical); `D-15` |
| **Limits** | Design default 4 entries / 512 MB may exceed the remaining ≤ 6 GB TTS envelope (`STAGE_2_ARCHITECTURE_REVIEW` P1-05) — the cap is a policy parameter, not a guarantee; no mic/peer audio is ever cached (`CR-09`) |
| **Expected time/memory cost** | Hit: near-zero vs historical 0.03 s. Miss: encoder cost (§4.1). 512 MB worst case is a design cap, `ESTIMATED` |
| **Unknowns** | `U-06`, whether artifacts should survive a backend reload, per-backend VRAM of the artifact |

### 6.2 Policy

- Key: `(backend_id, model_revision, reference_signature, optional text hash,
  artifact_schema_version)`.
- LRU, bounded entries and bytes; eviction releases CUDA memory under the gate.
- Invalidate on reference change, model unload or model switch.
- Artifacts are immutable and refcounted; a per-direction voice key is added
  when outgoing and incoming voices differ.
- Accounting: hits, misses, evictions, entries, bytes, VRAM (`CR-08`).
- Diagnostics never contain text, audio or embeddings (`CR-09`).

A phrase-audio cache is a different thing and stays opt-in and off for live
speech (`CR-05`).

---

## 7. Model-dependent vocoder (M-25)

### 7.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Convert latent frames into PCM incrementally and statefully: each frame decoded exactly once, per-stage speaker conditioning, incremental iSTFT / overlap-add |
| **Inputs** | Latent frame(s) at the model's native rate, frozen speaker embedding, vocoder carry state, frame-boundary policy |
| **Outputs** | PCM float32 mono at the model's native rate (24 kHz is an XTTS-era class, not a decision); mark `T4` (first fragment decoded); seam metadata |
| **Implementation status** | `PLANNED` (M-25). No clean-room streaming vocoder exists. Product had chunked vocoding with overlap crossfade in the XTTS era (`P-10`, `MEASURED` product config, 2048 samples ≈ 85 ms at 24 kHz) — that is `EXTERNAL-PROTOTYPE`-class evidence, and re-vocoding a prefix is the O(n²) anti-pattern (`SR-03`), not a model |
| **Evidence** | `P-03`, `P-10`, `P-13`, `SR-03`, `SR-05`; Stage 1 stateful codec decode on Zonos (`MEASURED`, external); `U-19` |
| **Limits** | HiFi-GAN class is one option, not universal; non-causal receptive field forces hold-back; frame-safe boundaries only; perceptual parity with whole decode `UNVERIFIED`; SNR alone is not acceptance (`VC-09`, P1-03) |
| **Expected time/memory cost** | `ESTIMATED`: vocoder FLOPs per frame must keep RTF < 1 on RTX 5080 with the LM; first-chunk target ≤ 100 ms (`ESTIMATED` design target, `AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC` §5.3). XTTS-era HiFi-GAN was 26M parameters (public fact) |
| **Unknowns** | `U-19`, vocoder family choice, receptive-field/hold-back size, whether LM hidden rows are vocodable (joint training dependency) |

### 7.2 Streaming rules

- Stateful decode: no full-prefix re-vocoding per chunk (`SR-03`).
- Emit at frame/hop boundaries or crossfade explicitly (`SR-05`).
- Missing codebooks are handled by an explicit policy (e.g. quantizer
  dropout), only where allowed.
- Speaker conditioning is frozen across chunks; no per-chunk re-encoding
  (`VC-10`).
- Seam acceptance = SNR + click detector + blind A/B; SNR is a technical seam
  check, never a quality metric (`VC-09`, P1-03).
- Long-phrase drift: parity stream vs whole decode with numerical tolerance +
  listening (P1-08).

### 7.3 Why the vocoder stays inside the backend

The vocoder is model-dependent: it is trained together with the latent
representation. Putting it in `auraloom_stream` would make the model-agnostic
engine model-dependent, break `SR-01` (plan by capabilities) and violate M-25
ownership. The engine therefore receives PCM, not latents (§9).

---

## 8. Incremental generation (M-26 and policy)

### 8.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Produce audio while decoding, with a growing chunk schedule, bounded lookahead, cooperative cancellation and honest clause/one-shot fallback |
| **Inputs** | Capability descriptor, `max_lookahead_ms`, `CancelToken`, backpressure credit (`buffered_ms` from ACK) |
| **Outputs** | Ordered `AudioChunk`s (via chunk assembler), marks `T3`/`T4`/`T5`, continuation state |
| **Implementation status** | `SPECIFIED`. No clean-room prototype. Growing ramp measured only on Zonos (`EXTERNAL-PROTOTYPE`) |
| **Evidence** | `SR-02`, `SR-04`, `SR-06`, `SR-07`, `SR-12`; `P-13`, `P-14`; Stage 1 ramp 1-2-4-8-15 (`MEASURED`, external) |
| **Limits** | First chunk must be the smallest decodable; early partial decode off by default (`D-25`); suspend/resume unproven (`U-07`); prosody at boundaries `U-05`; lookahead bounds memory but adds latency |
| **Expected time/memory cost** | Lookahead 1500 ms default bounds unplayed audio per request (`SR-06`); first-chunk time dominated by LM rows (`P-15`). `ESTIMATED` |
| **Unknowns** | Ramp parameters for Auraloom's model, seam audibility, optimal lookahead under a real device |

### 8.2 Policy

- `INCREMENTAL`: yield at least one chunk before the full text is decoded
  (`SR-02`).
- Growing schedule: start with the smallest decodable chunk and ramp
  (1-2-4-8-15 class); all parameters are policy, not constants (`SR-04`).
- Lookahead: producer suspends when `max_lookahead_ms` of unplayed audio is
  pending; resume never regenerates (`SR-06`).
- Cancellation: token checked per chunk; played samples are never cut
  mid-sample or regenerated; 25 ms fade at the boundary; exactly one terminal
  event (`SR-07`).
- Fallback: `CLAUSE`/`ONESHOT` backends work through clause planning and
  slicing, labelled as such (`SR-12`).
- Backpressure: the scheduler uses `buffered_ms` as credit; the generator
  never blocks the audio callback.

### 8.3 What is not claimed

The growing ramp, the stateful decode and the adaptive pre-roll are measured
properties of the **Zonos Stage 1 prototype** and the **Stage 3 product
playback path**, not of Auraloom's own generator. In the own engine they are
design, not result.

---

## 9. Hand-off of the intermediate representation to the Streaming Engine

### 9.1 Mechanism card

| Field | Content |
|---|---|
| **Purpose** | Define exactly what crosses the generator→engine boundary, in which form, with which metadata, and what never crosses it |
| **Inputs (engine→generator)** | `StreamRequest` (text, language, params, request id), conditioning artifact handle, `CancelToken`, ACK credit (`buffered_ms`), `cancel`, `flush` |
| **Outputs (generator→engine)** | `stream_start` (request id, op id, seq, backend id, sample rate, conditioning hit/latency), `AudioChunk` (PCM + request id, op id, seq, offset_ms, seam), `stream_end` (outcome enum, first-chunk ms, synth ms, audio ms), `stream_metrics` (T0..T9) |
| **Implementation status** | `SPECIFIED` against the plan-level definition of `I-01`/`I-02`. The actual contract documents are owned by Stream B and are not in this worktree; reconciliation happens at Gate 1. The playback-side ACK contract already exists in the product (`D-26`, `D-27`, 42 tests) |
| **Evidence** | `AGENT_PARALLEL_WORK_PLAN.md` §5; `AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` §3.3, §4.3; `D-16`, `D-23`, `D-26`, `D-27`; `STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` §5 |
| **Limits** | Exact field names of `I-01`/`I-02` unknown to this document; latent-level hand-off is not defined; `flush` semantics are a known gap (Stage 2 review §8.1); one terminal event per request; no text/audio/embeddings in metrics |
| **Expected time/memory cost** | One PCM copy per chunk into the transport; chunk size bounded by max chunk; no extra model work for the hand-off. `ESTIMATED`: negligible vs synthesis |
| **Unknowns** | Final `I-01`/`I-02` schemas; whether `I-01` includes `prepare_conditioning`; whether `flush` carries a crossfade policy; whether any future consumer needs latents |

### 9.2 The boundary decision

**Canonical hand-off: PCM `AudioChunk`.** The intermediate representation
(latent frames, hidden rows, vocoder carry state) stays inside the generator
backend. It is not serialised to the engine and not stored in the app host.

Reasons:

1. The vocoder is model-dependent (§7.3); the engine must stay
   capability-driven (`SR-01`).
2. `I-02` (frozen this wave) carries audio chunks and metrics, not latents.
3. The app host never imports torch (`MR-02`); a latent consumer would drag
   model code into the GUI process.
4. Per-request state must not leak across the boundary (`CR-03`).

Alternative considered and **not requested**: engine-side vocoding from
latents. It would need a changed `I-02`, a model-dependent engine and a new
state-ownership contract. If a future measurement shows a real need (e.g.
engine-side seam repair), it must be a written `PROPOSAL_<topic>.md` to the
coordinator, not a unilateral change.

### 9.2.1 What crosses, precisely

| Artifact | Crosses? | Form |
|---|---|---|
| PCM audio | Yes | `AudioChunk.pcm`, float32 mono, one resample at ingress |
| Chunk order/offset | Yes | `(request_id, op_id, seq, offset_ms)` |
| Seam marker | Yes | `seam` metadata for crossfade policy |
| Capability descriptor | Yes, once | `I-07` at handshake |
| Conditioning hit/latency | Yes | `stream_start` fields (`cond_hit`, `cond_ms`) |
| `T0`..`T9` marks | Yes | `stream_metrics`; `T6`/`T7` are produced by the playback side, not the generator |
| Latent frames / hidden rows | **No** | Internal to the backend |
| KV cache / vocoder state | **No** | Per-request, dropped on end/cancel |
| Speaker embedding / prefix | **No** | Inside the conditioning artifact; diagnostics never include it |
| `played_ms` | **No** (generator) | Owned by playback consumer via ACK (`D-16`, `D-26`) |

### 9.3 Metric marks at the boundary

Generator-produced: `T3` (first latent), `T4` (first fragment decoded), `T5`
(chunk pushed), `T8` (generation complete). Engine/playback-produced: `T5b`
(buffer ready, proposed by Stage 2 review P1-02), `T6` (device callback took
samples), `T7` (audible start, loopback-confirmed only), `T9` (playback
complete). `T0`/`T1` belong to the app/frontend. `TTFA = T3−T2` is never
reported as end-to-end latency or audible start (`P-18`, `SR-11`).

### 9.4 Cancellation and backpressure hand-off

- Engine sends `cancel(request_id, reason)`; the backend checks the token at
  least once per chunk and at gate waits (`D-31`).
- Engine sends ACK credit from the playback owner (`buffered` gauge, `consumed`
  cumulative); the generator uses it only to decide whether to continue, never
  to infer that audio was played.
- `flush(sink, reason)` must define what happens to played offsets, crossfade
  and metrics; today that is a gap in the transport contract (Stream B owns
  it).

---

## 10. Model-dependent vs model-independent code

| Concern | Model-independent (engine, portable design) | Model-dependent (backend, weights/architecture) |
|---|---|---|
| Scheduling, priorities, credit | Yes | No |
| Buffer, pre-roll, watermarks | Yes | No |
| Playback ownership, device clock | Yes | No |
| Cancellation manager and tokens | Yes | Token check points |
| Metrics, T0-T9, aggregation | Yes | Marks T3/T4/T5/T8 |
| IPC transport, schemas | Yes | Adapter mapping |
| Conditioning cache policy (LRU, keys, invalidation) | Yes | Encoder cost and artifact content |
| Capability planning | Yes | Capability values |
| Chunk ramp policy | Yes | Smallest decodable chunk |
| Token rate, codebooks, prefix length | No | Yes |
| Speaker embedding dimension/injection | No | Yes |
| Vocoder architecture and state | No | Yes |
| Sampling parameters, max context | No | Yes |
| Tokenizer/vocabulary, text frontend language data | Partly (policy) | Yes (model) |

Rule: anything in the right column lives behind the backend adapter (M-11); the
engine never asks for the model name, only its capabilities (`SR-01`).

---

## 11. Metrics, benchmark record and acceptance

Every benchmark record follows `I-04` (`AGENT_PARALLEL_WORK_PLAN.md` §9):
commit SHA, model/revision (or `none`), generation params, hardware, warm/cold,
run count, P50/P90/P95, TTFA, time to first audible sound (`NOT MEASURED` if not
detected), cadence, underrun/drop, total duration, RAM/VRAM.

Acceptance levels for any generator code (`I-05`):

| Level | Required for this package |
|---|---|
| `L1` unit/contract | Schema validation, capability planning, cancel-token checks, conditioning immutability |
| `L2` synthetic audio | `FakeTTSBackend` (Stream D), deterministic delays, chunk assembly, cancellation |
| `L3` real GPU inference | TTFA, RTF, VRAM/RAM on the pinned snapshot — central GPU window only |
| `L4` physical T7/e2e | Not in this package |
| `L5` soak/listening | Planned, never inferred |

No test has been run for this document. The Zonos numbers quoted throughout are
external evidence with their original conditions (one machine, one reference
voice, small N).

---

## 12. Error modes

| ID | Condition | Required behaviour |
|---|---|---|
| E-01 | Reference unreadable / no speech | Fail conditioning with a typed error; the engine stays alive |
| E-02 | Unsupported language | Reject quickly (`tts_switching`-style), never generate silently in the wrong language (`VC-12`) |
| E-03 | Cancel during prefill / decode / vocode | Stop at the next check point; one terminal event; played audio kept |
| E-04 | Vocoder failure mid-stream | `PARTIAL_FAILED` (distinct from `FAILED`); the engine stays alive (`SR-15`) |
| E-05 | Model missing | `MODEL_MISSING`, not `ERROR` (`SR-15`) |
| E-06 | Conditioning cache corrupted/stale | Invalidate by signature; recompute; never serve a stale voice (`CR-01`) |
| E-07 | Backpressure timeout | Explicit error per `D-32` TTS policy; no silent drop |
| E-08 | Double terminal event | Forbidden: exactly one terminal outcome per request |

---

## 13. Memory and GPU envelope

Target hardware: Windows 10/11, RTX 5080 16 GB, 16 cores, ~32 GB RAM; the GPU
is shared with a game in real use.

| Item | Value | Status |
|---|---|---|
| TTS stack VRAM target | ≤ 6 GB peak | `ESTIMATED` design budget (`MR-03`), not a guarantee |
| Zonos Stage 1 | ~5.4 GB GPU memory used | `MEASURED` (whole GPU usage, not weights only) |
| XTTS-v2 historical | 2.25 GB reserved / 1.83 allocated / 2.02 peak | `MEASURED`, historical |
| ASR (faster-whisper large-v3-turbo) | ~1019 MB | `MEASURED` |
| Conditioning cache cap | 4 entries / 512 MB design default | `ESTIMATED`; may exceed the remaining envelope |
| Lookahead buffer | 1500 ms default | `ESTIMATED` design value |
| 30-min soak (Zonos) | RAM 9228 MB; VRAM 4170 allocated / 4388 reserved | `MEASURED`, external |
| 60-min soak | none | `NOT VERIFIED` |
| Engine-process RAM budget | **not set** | Gap (Stage 2 review P1-05) |

The 6 GB is a project target for the TTS stack, not a measurement of the future
own model, and it is not a guarantee that Zonos + ASR + a game fit together.

---

## 14. Privacy and provenance

- Microphone and peer audio are never cached; diagnostics contain no text,
  audio or embeddings (`CR-09`).
- `reference.wav` remains the source of truth; derived artifacts are separate
  (`VC-01`).
- Every component that enters the product needs a provenance entry: licence,
  source URL, hash, retrieval date, consent (`LC-04`, `D-15`). An unknown
  licence is `UNVERIFIED` and not usable.
- No CPML artifact may be present in any build or experiment of this backend
  (`LC-02`); no distillation or fine-tuning of XTTS without written permission
  (`LC-03`).
- Output watermarking/disclosure is an owner decision before commercial
  release (`VC-11`).

---

## 15. Open questions

| ID | Question | Owner | Cheapest closure |
|---|---|---|---|
| Q-01 | Token rate and codebook layout for Auraloom's own model | A + coordinator | Ablation plan after Stage 4 resource calc |
| Q-02 | V-LATENT vs V-DISCRETE | A | Literature + prototype once weights exist |
| Q-03 | Does a conditioning artifact survive a backend reload? (`U-06`) | A | Probe per backend |
| Q-04 | Can generation suspend mid-clause without losing state? (`U-07`) | A | Suspend/resume probe |
| Q-05 | Is stateful vocoding perceptually identical to whole decode? (`U-19`) | A | Blind listening + numerical tolerance |
| Q-06 | Is a latent-level hand-off ever needed? | Coordinator | Only with a measured use case; then a proposal |
| Q-07 | `flush` semantics in `I-02`/`I-03` | B | Contract review at Gate 1 |
| Q-08 | Engine-process RAM budget | B + owner | Measure and set a budget |
| Q-09 | Which speaker encoder, under which licence? (`VC-03`) | Owner/lawyer + A | Legal record + hash |

---

## 16. What is not done, and next steps

Not done in this wave: no prototype, no training, no model download, no GPU
run, no tests, no interface edits, no legal conclusions.

Next steps:

1. Coordinator review of this spec and of the `I-07` proposal; reconcile
   `I-01`/`I-02` field names with Stream B at Gate 1.
2. Principles register (`P-01`..`P-28`) and unknowns triage (`U-01`..`U-22`) as
   the remaining Stream A documents.
3. If approved: an isolated prototype in
   `01-ПРОЕКТ/experiments/voice_engine_cleanroom/` behind the `AURALOOM_*`
   experiment switch (`I-06`), never imported by the product.
4. Stage 4 resource calculation before any training promise.

---

## Appendix A. Mapping to Stage-2 requirements

| Requirement group | Where this spec addresses it |
|---|---|
| `SR-01`..`SR-15` | §2, §8, §9; invariants per mechanism card |
| `CR-01`..`CR-09` | §4, §5, §6 |
| `VC-01`..`VC-12` | §4, §5, §7 |
| `MR-01`..`MR-11` | §3.1, §5.3, §13 |
| `LC-01`..`LC-10` | §0 clean-room statement, §14 |

## Appendix B. Sources

Repository (canonical):

- `Documentation/REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`
- `Documentation/REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`
- `Documentation/REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
- `Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`
- `Documentation/REPORTS/AGENT_PARALLEL_WORK_PLAN.md`,
  `agent_work_packages/A_VOICE_GENERATION.md`
- `Documentation/DECISIONS.md` (`D-16`, `D-22`..`D-27`, `D-31`, `D-32`,
  `D-36`, `D-37`)
- `tools/tts_backends.py` (read-only; existing `TtsBackend` at line 631)

Provisional research (outside git; never project state):

- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md`
- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`
- `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`

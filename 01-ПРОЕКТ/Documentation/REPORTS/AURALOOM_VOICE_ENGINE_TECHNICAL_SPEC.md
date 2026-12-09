# AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC

Clean-room technical specification of the Auraloom voice engine.

| Field | Value |
|---|---|
| Document | `AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` |
| Version | 1.0 — **SPEC ONLY** (no implementation) |
| Date | 2026-12-09 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch / HEAD at writing | `research/zonos-prefix-streaming-stage1-2026-12-08` / `cda5a9d` |
| Roadmap stage | Stage 2 — XTTS-v2 reverse engineering → technical spec |
| Status | `REVIEW` — prepared for owner review; nothing here is implemented |
| Long-term goal | **Auraloom's own commercially viable voice technology** |

> **Clean-room statement.** This specification is derived from published
> architectural facts, the project's own measurements and the project's own
> Streaming Engine design. It contains no XTTS source code, no Coqui Public
> Model License (CPML) weights or model artifacts, and no copied protected
> materials. XTTS-v2 is treated strictly as a **research object**: its public
> architecture is analysed for reproducible principles; its code is not copied
> into Auraloom; its weights are never used in a commercial path.

**Кратко по-русски.** Спека голосового движка Auraloom: архитектурная схема,
модули, потоки данных, таймлайн генерации, требования к стримингу, кэшированию,
клонированию голоса, памяти/GPU, список воспроизводимых архитектурных
принципов (из анализа XTTS, замеров Stage 1 и ранжирования Overnight-отчёта),
список неизвестного/непроверенного и юридические ограничения. Документ
описывает только дизайн: кода, обучения и загрузок моделей в этом этапе нет.
XTTS-веса (CPML) в коммерческом пути не используются; дистилляция и
fine-tuning XTTS — только с письменного разрешения правообладателя, личность
которого `UNVERIFIED`. Долгосрочная цель — собственная коммерчески
жизнеспособная голосовая технология Auraloom.

---

## 0. Evidence labels

Every factual claim carries one of the labels used across the project
(`Documentation/README.md`, `TEST_RESULTS.md`):

| Label | Meaning |
|---|---|
| `MEASURED` | Reproduced in this repository on this machine, with a recorded run |
| `DERIVED` | Computed from other recorded numbers |
| `ESTIMATED` | Estimate from parameter counts or known facts; not measured |
| `CLAIMED` | Vendor/author statement; hardware or method may be unspecified |
| `UNVERIFIED` | Not checked; must not be treated as true |

This document adds no new measurements. All measured numbers are cited from
the Stage 1 report, the Overnight research report or the XTTS historical audit,
with their original conditions (one machine, one reference voice, GPU shared
with Wallpaper Engine, small N).

---

## 1. Purpose, scope, and the long-term goal

### 1.1 Purpose

Stage 2 of the Auraloom roadmap turns the XTTS-v2 research
(`XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md`,
`XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`, `XTTS_LICENSE_AND_RIGHTS_AUDIT.md`)
into a neutral, implementable specification for Auraloom's **own** voice
engine. It is a design input for:

- Stage 3 — the `auraloom_stream` streaming engine (scheduler, buffer,
  playback owner, cancellation, metrics);
- Stage 4 — Auraloom's own voice model and data strategy;
- Stage 5 — quality and latency targets;
- Stage 7 — commercial readiness and licence gates.

### 1.2 Long-term goal

**Own commercially viable voice technology**: Auraloom's own engine,
streaming inference, own or clearly licensed data, own weights, Russian and
Spanish, voice cloning, fully offline operation, and controlled RAM/VRAM.

This is a direction, not a claim of current capability. Today Auraloom has:

- an integrated product with a replaceable `TtsBackend` contract;
- a measured prefix-streaming prototype on Zonos (Stage 1);
- a design-only Streaming Engine (Stage 3);
- **no** own weights and **no** own training.

XTTS-v2 is an interim research reference, not the product's target. Zonos3-Mini
is the current interim base. Neither is "Auraloom's own voice technology".

### 1.3 In scope

- Architecture schematic, modules, data flows, generation timeline.
- Streaming, caching, voice-cloning and memory/GPU requirements.
- Reproducible architectural principles.
- Unknowns and unverified hypotheses.
- Legal constraints that bound every future implementation.

### 1.4 Out of scope (deliberately)

- Implementation code, training, model downloads, dataset acquisition.
- Changes to the XTTS backend, release policy or commercial configuration.
- Legal advice; licence conclusions beyond the project's recorded dossier.
- Any promise that a clean-room build will match XTTS quality. Architecture is
  reproducible; quality depends on data and training that Auraloom does not
  have (`XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md` §6, §9).

---

## 2. Architecture schematic

### 2.1 Product view (two hosts, one library)

The product already runs two processes: a PySide6/QML GUI process and a Python
engine process that alone imports torch and model libraries
(`Documentation/ARCHITECTURE.md`). The voice engine keeps that boundary.

```
ENGINE HOST (tools/live_translate.py child process; torch, models)
┌────────────────────────────────────────────────────────────────────────────┐
│  IPC command loop (JSON-lines stdin/stdout, protocol v3, additive only)     │
│      │ submit(StreamRequest)                                               │
│      ▼                                                                     │
│  ┌─────────────┐   ┌──────────────────┐   ┌─────────────────────────────┐  │
│  │  Scheduler  │──▶│  ModelGate       │──▶│  TTSBackend adapter         │  │
│  │  priorities │   │  (one synthesis  │   │  (stream/synth/cancel)      │  │
│  │  credits    │   │   at a time)     │   └──────────┬──────────────────┘  │
│  │  lookahead  │   └──────────────────┘              │ AudioChunk          │
│  └──────┬──────┘                                     ▼                     │
│         │          ┌──────────────────┐   ┌─────────────────────────────┐  │
│         │          │ VoiceConditioning│   │  ModelLifecycle            │  │
│         │          │ Cache (LRU)      │   │  load/warm/switch/unload    │  │
│         │          └──────────────────┘   └─────────────────────────────┘  │
│         │          ┌──────────────────┐   ┌─────────────────────────────┐  │
│         └─────────▶│ CancellationMgr  │   │  StreamMetrics              │  │
│                    │ tokens, reasons  │   │  T0-T9 per request          │  │
│                    └──────────────────┘   └─────────────────────────────┘  │
└──────────────────────────────────┬─────────────────────────────────────────┘
                                   │ chunk / stream_start / stream_end / metrics
                                   │ up: ack(played_ms), cancel, flush
APP HOST (PySide6 GUI; numpy only, never imports torch)
┌──────────────────────────────────▼─────────────────────────────────────────┐
│ LiveTranslator → AudioChunkBuffer (per sink) → AudioPlayback → devices     │
│  pre-roll, watermarks, underrun counters      WASAPI/PortAudio, crossfade   │
│  sinks: CABLE (outgoing) and MONITOR (incoming)                             │
└────────────────────────────────────────────────────────────────────────────┘
```

This is the design recorded in `AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`
(design only; no code), extended with the voice-conditioning cache and the
model-side requirements of this spec.

### 2.2 Model view (one AR stage, latent → vocoder)

```
reference.wav ──┬─► reference mel ──► [semantic/prosodic encoder] ──► fixed prefix (32 latents class)
                └─► waveform ───────► [speaker encoder] ──────────► 512-d timbre embedding
                                                                           │
text ──► normalization ──► tokenizer (own BPE) ──► language tag/embedding   │
                                                       │                   │
                                                       ▼                   │
                        ┌───────────────────────────────────────────────┐  │
                        │  autoregressive token LM (one stage)          │  │
                        │  prefix + text + generated audio tokens       │  │
                        │  KV cache, cached prefix                      │  │
                        └───────────────────┬───────────────────────────┘  │
                                            │ hidden latents at low token rate
                                            ▼                              ▼
                        ┌───────────────────────────────────────────────────┐
                        │  streaming neural vocoder (HiFi-GAN class)        │
                        │  per-stage speaker conditioning, stateful iSTFT,  │
                        │  overlap-add; each frame decoded exactly once      │
                        └───────────────────┬───────────────────────────────┘
                                            ▼
                                     24 kHz (or native) waveform
```

The diagram states the *class* of architecture, not copied dimensions. The
provenance of each principle is in §10: XTTS-v2's public architecture, the
Zonos prefix-streaming measurements, and the project's Overnight ranking.

---

## 3. Modules

Module IDs are stable references for future implementation tasks. `PLANNED`
means no code; `DESIGN` means the interface exists only as a design document.

### 3.1 Streaming engine (`auraloom_stream`)

| ID | Module | Responsibility | Status |
|---|---|---|---|
| M-01 | `core.types` | `StreamRequest`, `AudioChunk`, `SynthParams`, enums, sinks | DESIGN |
| M-02 | `core.backend` | `TTSBackend` protocol, `BackendCapabilities`, registry | DESIGN |
| M-03 | `core.conditioning` | `VoiceConditioningCache`, `ConditioningArtifact` | DESIGN |
| M-04 | `core.scheduler` | Priority queues, credit window, lookahead, preemption, merge | DESIGN |
| M-05 | `core.buffer` | `AudioChunkBuffer`: pre-roll, watermarks, played offsets, underruns | DESIGN |
| M-06 | `core.playback` | `AudioPlayback`: one owner per sink, crossfade, device reopen | DESIGN |
| M-07 | `core.metrics` | `StreamMetrics`: one record per request, T0-T9, aggregates | DESIGN |
| M-08 | `core.cancellation` | `CancellationManager`, `CancelToken`, reasons, hierarchy | DESIGN |
| M-09 | `core.lifecycle` | `ModelLifecycle` FSM: load/warm/switch/unload, attempt generation | DESIGN |
| M-10 | `core.transport` | Additive IPC schemas: `ack`, `cancel`, `flush`, `stream_start/end/metrics` | DESIGN |
| M-11 | `backends.*` | Engine-host adapters (Zonos, Qwen, XTTS research-only, MOSS excluded) | PLANNED |

### 3.2 Voice engine (model-side)

| ID | Module | Responsibility | Status |
|---|---|---|---|
| M-20 | Text frontend | Per-language normalization, punctuation/pauses, clause planner | PLANNED |
| M-21 | Tokenizer | Auraloom's own BPE trained on Auraloom-owned text; language tag | PLANNED |
| M-22 | Token LM | One autoregressive stage over low-rate audio tokens, KV cache | PLANNED |
| M-23 | Prefix/conditioning encoder | Reference mel → fixed-length semantic/prosodic prefix | PLANNED |
| M-24 | Speaker encoder | Reference waveform → timbre embedding (own or permissive) | PLANNED |
| M-25 | Streaming vocoder | Stateful neural vocoder, per-stage conditioning, incremental iSTFT | PLANNED |
| M-26 | Chunk assembler | Frame/codebook assembly and boundary policy | PLANNED |
| M-27 | Provenance registry | Model/dataset/voice records: licence, source, hash, consent | PLANNED |
| M-28 | Training pipeline | Data, training and evaluation for Stage 4 | NOT STARTED |

### 3.3 Backend contract (the only model-specific interface)

Summarized from the project's design (`AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`
§5.1); it is Auraloom's own interface, not XTTS code:

```text
capabilities() -> BackendCapabilities
prepare_conditioning(ref) -> ConditioningArtifact
load(cond, device) -> None
set_conditioning(cond) -> bool
warmup(lang, token) -> bool
stream(text, lang, params, token) -> Iterator[AudioChunk]
synth(text, lang, params, token) -> np.ndarray
supports(lang) -> bool
stats() -> BackendStats
unload() -> None
```

Rules: the scheduler never asks for a model's name, only its capabilities;
`stream()` checks the cancel token at least once per chunk; conditioning
artifacts are immutable; `unload()` releases the model and empties the CUDA
cache.

---

## 4. Data flows

### 4.1 Synthesis data flow (text → audible audio)

```
1. Text intake          PTT release / continuous segment / soundboard text
2. Normalization         per-language cleaners, numbers, punctuation, pauses
3. Clause planning       sentence → comma → max N words; capability-driven
4. Tokenization          own BPE + language tag/embedding
5. Prefill              prefix latents + text embeddings + speaker conditioning
6. Token generation      AR rows; one frame per step (delayed/multi-codebook rules)
7. Frame assembly        rows → frames at the model's native rate
8. Streaming decode      stateful vocoder consumes frames, emits PCM chunks
9. Ingress               sanitize (NaN/inf), resample once, split to max chunk
10. Buffer               pre-roll/watermarks; played offsets; underrun counters
11. Playback             one owner per sink; crossfade; device callback
12. Sinks                outgoing → CABLE (+ monitor); incoming → monitor
```

### 4.2 Conditioning data flow (reference → cache)

```
reference.wav (immutable, never overwritten)
   │ signature = (abspath, size, mtime_ns)
   ├─► mel extraction ──► prefix encoder ──► semantic/prosodic prefix ─┐
   └─► waveform ────────► speaker encoder ──► timbre embedding ────────┤
                                                                       ▼
                                            ConditioningArtifact (immutable)
                                            key: (backend_id, signature)
                                            LRU: 4 entries / 512 MB default
                                            invalidate on reference change,
                                            model unload, or model switch
```

### 4.3 Control and feedback flow

- Down (engine → app): `stream_start`, `chunk`, `stream_end`,
  `stream_metrics`, existing `chunk`/`done` shapes preserved.
- Up (app → engine): `ack(played_ms, buffered_ms)`, `cancel(request_id,
  reason)`, `flush(sink, reason)`.
- Flow control: ack every ~200 ms or every 500 ms of audio, whichever is
  first; the scheduler uses `buffered_ms` as credit; no ack for > 3 s pauses
  pulling and records a metric.
- The IPC loop only enqueues; synthesis runs on scheduler workers so the next
  command is read immediately (fixes the measured 3.5–5.0 s stdin blocking,
  `LATENCY_DIAGNOSIS_RC513_2026-12-07.md` §5/§6.5).

### 4.4 Model lifecycle flow

```
UNLOADED → LOADING → WARMING → READY
                │        │        │ select(other)
                ▼        ▼        ▼
              ERROR   ERROR   SWITCHING → UNLOADING → UNLOADED
READY → MODEL_MISSING (weights absent; ASR/MT keep working)
```

`READY` only after a warm-up synthesis that produced real audio; the warm-up
is excluded from metrics. Exactly one backend instance exists at a time.

---

## 5. Generation timeline

### 5.1 Stage definitions

Reused from the Stage 1 instrumentation (`STAGE_1_ZONOS_PREFIX_STREAMING.md`
§C) so numbers stay comparable across engines:

| Mark | Definition |
|---|---|
| T0 | Full text for TTS received |
| T1 | Text preparation done (normalization, prompt) |
| T2 | Generation start (prefill done, first LM step) |
| T3 | First audio frame/latent available |
| T4 | First fragment decoded and ready |
| T5 | Fragment pushed to the playback queue |
| T6 | Device callback actually took samples |
| T7 | Audible start (loopback-confirmed only) |
| T8 | Generation complete |
| T9 | Playback complete |

Derived: `TTFA = T3−T2`, `First Chunk Ready = T4−T2`,
`Queue Delay = T5−T4`, `Playback Start = T7−T0`, `Generation Time = T8−T2`,
`Playback Complete = T9−T0`.

### 5.2 Reference timeline (Zonos Stage 1, RTX 5080)

These are Zonos measurements, not Auraloom-engine results, and they are not
guarantees:

| Phase | Reference value | Label |
|---|---|---|
| Baseline TTFA P50 (RU short/medium/long) | 1106 / 1520 / 1639 ms | `MEASURED` |
| Prefix TTFA P50 (full codebooks) | ~300 ms | `MEASURED` |
| Prefix TTFA P50 (early partial decode, k=1) | ~90 ms | `MEASURED` |
| First fragment (full codebooks) | 66.7 ms of audio | `MEASURED` |
| First Chunk Ready P50 | ~320 ms / ~110 ms (early) | `MEASURED` |
| T6 device accepted samples | 536–672 ms (proto) vs 1048–1157 ms (baseline) | `MEASURED` |
| T7 audible start | ~1558 ms (proto, route 920 ms); baseline 2350–2550 ms | `MEASURED` (1 run) |
| Route latency | 0.8–1.6 s in that configuration vs 267 ms old estimate | `MEASURED` / `ESTIMATED` |
| Adaptive pre-roll / underruns | 167 ms / 0 (vs minimal 33 ms / 24 underruns) | `MEASURED` (simulation over measured arrivals) |

### 5.3 Design timeline for the Auraloom engine

Targets are design goals (`ESTIMATED`), not promises:

| Segment | Owner | Design target | Notes |
|---|---|---|---|
| T1−T0 | Frontend | ≤ 10 ms per clause | CPU-only; deterministic; versioned in metrics |
| T3−T2 | Token LM | ≤ 300 ms proven on Zonos; aspirational ≤ 200 ms | Dominated by prefill + first rows; CUDA graphs/speculative decoding are options |
| T4−T3 | Vocoder | ≤ 100 ms first chunk | LM dominates first sound (Stage 1 §H.4) |
| T5−T4 | Scheduler | ≤ 5 ms | No base64/allocation in the audio callback |
| T6−T5 | Device | one block (~21 ms at 48 kHz) + pre-roll | 1024-frame block |
| T7−T6 | Route | device-defined | Never conflated with T6 |
| T8−T2 | Full generation | RTF < 1 | Faster than real time is required for live use |

---

## 6. Streaming requirements

Each requirement is testable. `PASS` needs a run, not a review.

| ID | Requirement | Acceptance |
|---|---|---|
| SR-01 | **Capability declaration.** Every backend declares `INCREMENTAL`, `CLAUSE` or `ONESHOT`; the scheduler plans text from the capability, never from a model name. | Unit test: two fake backends with different capabilities produce different plans. |
| SR-02 | **True streaming contract.** An `INCREMENTAL` backend yields at least one chunk before the full text is decoded. | Timestamp test: first chunk < generation end. |
| SR-03 | **Stateful decode, no re-decode.** Each audio frame is decoded exactly once; no full-prefix re-vocoding per chunk. | Decoder work per chunk is bounded; no accumulation of prefix work. The XTTS/CosyVoice O(n²) pattern is an anti-pattern, not a model. |
| SR-04 | **Growing chunk schedule.** Start with the smallest decodable chunk and grow (e.g. 1-2-4-8-15 frames class), bounded by hold-back and prefill; parameters are policy, not constants. | Config test + measured first-chunk time. |
| SR-05 | **Frame-safe boundaries.** Emit at frame/hop boundaries, or crossfade explicitly; missing codebooks are handled by an explicit policy (e.g. quantizer dropout) and only where allowed. | Seam SNR and click check against whole decode. |
| SR-06 | **Bounded lookahead.** `max_lookahead_ms` (default 1500 ms) of unplayed audio per request; the producer suspends instead of growing memory; resume never regenerates. | Memory bound test + played-offset accounting. |
| SR-07 | **Cooperative cancellation.** Token checked per chunk; played samples are never cut mid-sample or regenerated; 25 ms fade at the boundary; exactly one terminal event. | Cancellation test with played offsets. |
| SR-08 | **Buffer and underrun accounting.** Pre-roll/start threshold (150 ms default), low watermark (250 ms), max 30 s per sink, underrun counters, never block the callback. | Callback never exceeds its block; underruns counted, not silent. |
| SR-09 | **Device owns the clock.** Playback is driven by the PortAudio callback; one resample at ingress; slow drift correction only. | Drift test over > 5 s. |
| SR-10 | **One playback owner per sink.** Sinks may overlap; synthesis is serialized by the gate. | Two sinks, one synthesis: test. |
| SR-11 | **Metric separation.** TTFA, first chunk, T6, T7 and E2E are recorded separately; T6 is never reported as T7. | Report lint / schema test. |
| SR-12 | **Honest fallback.** `CLAUSE`/`ONESHOT` backends work through clause planning and slicing, labelled as such. | Full pipeline test with a fake non-streaming backend. |
| SR-13 | **Experiment isolation.** Research prototypes sit behind an env flag, are not imported by production, and have a no-production-impact test. | Import test in a clean process (Stage 1 test 13 pattern). |
| SR-14 | **Warm-up.** Warm-up synthesis after load, excluded from metrics; `READY` only after real audio. | State machine test. |
| SR-15 | **Error containment.** A phrase error never kills the engine; `PARTIAL_FAILED` is distinct from `FAILED`; `MODEL_MISSING` is not `ERROR`. | Fault-injection tests. |

Streaming-mode meanings:

- `INCREMENTAL` — audio during decode (prefix/stateful decoder).
- `CLAUSE` — generation per clause; first audio after the first clause.
- `ONESHOT` — one full generation, sliced afterwards.

---

## 7. Caching requirements

| ID | Requirement | Acceptance |
|---|---|---|
| CR-01 | **Conditioning cache.** Key `(backend_id, abspath, size, mtime_ns)` plus optional reference-text hash; LRU 4 entries / 512 MB default; invalidate on reference change, unload and model switch. | Cache test: same file hit; changed file miss; reference file never modified. |
| CR-02 | **Immutable conditioning.** Artifacts are immutable and shareable between outgoing and incoming requests; a per-direction voice key is added when voices differ. | Mutation attempt fails; two requests share one artifact. |
| CR-03 | **Per-request decoder state.** LM KV cache and vocoder state belong to one request; they are dropped on cancel/end and never leak across requests. | State-leak test after cancellation. |
| CR-04 | **Primed/forked state only if proven safe.** A primed silence stream fork and cached chunk CUDA graphs are allowed only after a state-equivalence test. | Currently `UNVERIFIED`. |
| CR-05 | **Phrase audio cache is opt-in.** Off for live speech; bounded (120 s default); key includes backend, voice signature, language, params hash and normalized text. | Bounded-memory test; stale-voice test. |
| CR-06 | **Clause plan cache.** `text_hash → clauses`, tiny and bounded, CPU-only. | Bounded size test. |
| CR-07 | **Warm model is a cache.** Avoid unnecessary switches; a switch costs a measured 7.6–10.4 s load + 2.6–12.6 s warm-up. | Lifecycle test. |
| CR-08 | **Cache accounting.** Hits, misses, evictions, entries, bytes and VRAM are reported; eviction releases CUDA memory under the gate. | Metrics snapshot test. |
| CR-09 | **Privacy.** Microphone/peer audio is never cached; diagnostics contain no text, audio or embeddings; `reference.wav` remains the source of truth. | Log-content inspection. |

Measured precedent (`MEASURED`, XTTS era): conditioning cost 1.37 s for the
first computation and 0.03 s when cached (`XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`
§3.2). A cached speaker representation is not an optimization detail; it is
the difference between +1.4 s per phrase and no cost.

---

## 8. Voice-cloning requirements

| ID | Requirement | Acceptance |
|---|---|---|
| VC-01 | **Immutable reference intake.** `reference.wav` is never overwritten; derived artifacts go to a separate directory; the signature drives invalidation. | File hash unchanged after all operations. |
| VC-02 | **Dual conditioning.** (a) A semantic/prosodic prefix from the reference mel for the LM; (b) a separate timbre embedding injected into the vocoder at input and after each upsampling stage (or an equivalent per-stage scheme). | Ablation: removing (a) or (b) measurably degrades cloning under a fixed test. |
| VC-03 | **Speaker encoder with recorded licence.** Own-trained, or permissively licensed (e.g. ECAPA-TDNN via SpeechBrain Apache-2.0; H/ASP reference MIT). Checkpoint, source and licence are recorded. | Legal record exists; encoder hash recorded. |
| VC-04 | **Condition once, reuse.** Conditioning is computed per reference and cached, not per phrase. | Cache hit test; latency delta recorded. |
| VC-05 | **Multi-reference and chunk averaging.** Reference audio is processed in 6-s chunks and averaged; multiple references average their embeddings. Reference limits are explicit (product accepts up to 45 s; model card class ~6 s). | Averaging test; limit test. |
| VC-06 | **Cross-lingual cloning.** Conditioning is language-independent; language lives in the text frontend; RU and ES are both exercised. | RU reference → ES text and ES reference → RU text round-trip tests. |
| VC-07 | **Zero-shot first.** The product path must not require fine-tuning. Fine-tuning of any CPML model is forbidden without written permission. | Release-policy test. |
| VC-08 | **Rights and consent.** Only voices with documented consent/licence are cloned; voice-reference rights are a separate layer from the model licence; no cloning of real people without permission. | Provenance record per shipped voice. |
| VC-09 | **Quality evidence.** Objective speaker similarity + ASR round-trip + blind human listening on RU/ES. SNR alone is not a quality metric. | Listening protocol signed off; results recorded. |
| VC-10 | **Timbre stability under streaming.** Conditioning is frozen across chunks and never re-encoded per chunk; long-session drift is measured. | Drift test over a long session. |
| VC-11 | **Output provenance.** Watermarking or an equivalent disclosure policy is decided before commercial release. | Owner decision recorded. |
| VC-12 | **Language honesty.** Only languages with listening evidence are advertised. | Language matrix matches evidence. |

---

## 9. Memory and GPU requirements

Target hardware: Windows 10/11, RTX 5080 16 GB (16303 MiB), 16 cores, ~32 GB
RAM; the GPU is shared with a game in real use.

| ID | Requirement | Acceptance |
|---|---|---|
| MR-01 | **One TTS model in memory.** No concurrent synthesis on one GPU; playback mixing is allowed. | Gate test. |
| MR-02 | **Process separation.** The GUI process never imports torch/TTS/transformers; the engine is a separate process. | Import test in a clean GUI process. |
| MR-03 | **VRAM budget.** The TTS stack targets ≤ 6 GB peak (`ESTIMATED` design budget) leaving room for ASR/MT and the game on 16 GB. Measured references: XTTS 2.25 GB reserved / 1.83 GB allocated / 2.02 GB peak; Zonos ~5.4 GB in Stage 1; MOSS ~11 GB (excluded). | Bench with `nvidia-smi` + torch counters. |
| MR-04 | **Report both allocated and reserved.** Release with `gc.collect()` + `torch.cuda.empty_cache()` on unload; allocator retention is not a leak but must be explained. | Before/after unload numbers. |
| MR-05 | **Precision policy.** fp32 is the baseline; bf16/fp16 only after A/B quality and SNR evidence. MT stays CPU fp16 (decision D-08). | A/B record per model. |
| MR-06 | **Load/unload targets.** Load ≤ 10 s warm (XTTS measured 9.3 s; Zonos 6.0–28.9 s depending on OS cache); unload ≤ 100 ms (XTTS 80 ms); visible states. | Timed load/unload. |
| MR-07 | **CPU path.** A CPU path exists for machines without a strong GPU, with measured expected latency stated instead of assumed. | CPU benchmark. |
| MR-08 | **Bounded buffers and caches.** 30 s float32 mono at 48 kHz ≈ 5.6 MB per sink; conditioning ≤ 512 MB; phrase cache ≤ 120 s. | Memory math test. |
| MR-09 | **Parameter budget.** Weights memory = parameters × bytes per parameter (e.g. a 0.5B-parameter model in bf16 ≈ 1 GB, `ESTIMATED`); the plan is computed before training. | Resource calculation (Stage 4). |
| MR-10 | **Long-session soak.** 30/60-minute runs with RSS/VRAM drift recorded; no unbounded growth. | Soak log. |
| MR-11 | **Shared-GPU honesty.** Benchmarks record GPU contention; numbers taken under game load are not compared with idle numbers. | Benchmark metadata. |

---

## 10. Reproducible architectural principles

Each principle is reproducible from public facts or the project's own measurements.
None transfers XTTS weights, vocabulary, configs or code.

### 10.1 From the XTTS-v2 analysis (public architecture + local evidence)

| ID | Principle | Provenance |
|---|---|---|
| P-01 | One autoregressive stage over a **low-rate token stream** (21.53 Hz class) instead of a high-rate mel frame rate; one step covers ~46 ms of audio. | Public XTTS paper/config fact; `XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md` §2.3, §3 |
| P-02 | Feed the LM's **hidden latent directly to the vocoder** at inference instead of decoding discrete codes; no codec stage in the hot path. | Public paper §2; local code reading |
| P-03 | Use a **non-autoregressive neural vocoder** (HiFi-GAN class) with per-upsampling-stage conditioning. | Paper; MIT upstream HiFi-GAN |
| P-04 | **Dual conditioning**: a semantic/prosodic prefix for the LM plus a separate timbre embedding for the vocoder. | Paper §2; local code reading |
| P-05 | **Compress the reference to a fixed small prefix** (Perceiver-style) so prefill cost is independent of reference length. | Paper; MIT Perceiver upstream |
| P-06 | **Compute conditioning once per reference** and cache it (1.37 s → 0.03 s measured). | `MEASURED` XTTS audit §3.2 |
| P-07 | Keep the LM compact and the prefix short (32 latents class); cap text per language. | Public config facts |
| P-08 | **KV cache + cached prefix**; only the newest token is embedded per step. | Public GPT inference facts |
| P-09 | **Token-level streaming reuses the hidden state** already computed for sampling; avoid a second forward pass. | Public streaming-generator design; local evidence |
| P-10 | **Chunked vocoding with overlap crossfade** (2048 samples ≈ 85 ms at 24 kHz measured in product). | `MEASURED` product config |
| P-11 | **Text splitting/clause planning** keeps each generation short. | Product evidence |
| P-12 | Sampling (not beam search) with tuned parameters; language as a text tag over one shared model; cross-lingual cloning works because conditioning is mel/waveform-based. | Paper; product evidence |

### 10.2 From Stage 1 measurements

| ID | Principle | Provenance |
|---|---|---|
| P-13 | **Stateful decoder, no re-decode**: each frame decoded exactly once; whole-prefix re-decoding is the anti-pattern. | `MEASURED`, Stage 1 §D, §E |
| P-14 | **Growing chunk schedule** (ramp 1-2-4-8-15 class) starts with the smallest decodable chunk. | `MEASURED`, Stage 1 §D.1 |
| P-15 | **The LM dominates first-chunk latency**, not the codec (10 rows at ~30 ms/step vs 20–100 ms first decode). | `MEASURED`, Stage 1 §H.4 |
| P-16 | **Early partial-frame decode is a dial, not a free win**: ~90 ms vs ~300 ms, but first-chunk SNR 17–32 dB vs 40–54 dB. | `MEASURED`, Stage 1 §E |
| P-17 | **Adaptive pre-roll** beats minimal buffering and matches moderate buffering with less latency (167 ms / 0 underrun; 33 ms / 24 underruns; 433 ms fixed). | `MEASURED` simulation over measured arrivals, Stage 1 §F |
| P-18 | **Separate TTFA, first chunk, T6, T7 and E2E**; never report one as another. | Stage 1 §C, §J; Overnight §1 |
| P-19 | **Parity check before trusting a streaming port**: generated codes must equal the reference decode. | Stage 1 §E (parity on 4 phrases) |
| P-20 | **Isolate experiments**: env flag, no production import, explicit no-production-impact test. | Stage 1 §I test 13 |

### 10.3 From the Overnight ranking (2026-12-09)

| ID | Principle | Provenance |
|---|---|---|
| P-21 | **Permissive streaming multilingual candidates exist**; benchmark them before committing (Qwen3-TTS and MOSS 1.7B are Apache-2.0 with RU/ES). | Overnight §5, §12 |
| P-22 | **The weights layer, not the code layer, is the commercial risk.** | Overnight §9.3 |
| P-23 | **Vendor first-packet claims are not playback start**; re-measure locally (CosyVoice claimed 150 ms, measured 2.1–6.0 s). | Overnight §4, §8 |
| P-24 | **No standard RU↔ES speech-translation benchmark exists**; evaluate a composed cascade or a custom parallel set. | Overnight §6.3 |
| P-25 | **Preserve timbre with frozen conditioning; preserve prosody with chunk policy at prosodic boundaries** and the largest lookahead the budget allows. | Overnight §7 |
| P-26 | **Streaming-aware prosody is an open research target**; plan blind listening tests, not just SNR. | Overnight §7.2 |
| P-27 | **Speculative decoding is a model-agnostic acceleration avenue**; acceptance rate must be measured, not assumed. | Overnight §3.3 |
| P-28 | **Keep one canonical metrics registry** with evidence labels, and never promote a claim without a run. | Overnight §1; `TEST_RESULTS.md` rules |

---

## 11. Unknowns and unverified hypotheses

| ID | Unknown / hypothesis | Status | Why it matters |
|---|---|---|---|
| U-01 | Can a clean-room architecture reach XTTS-class cloning quality without comparable data/training? Working hypothesis: **no**. | `UNVERIFIED` | Prevents promising quality from architecture alone |
| U-02 | Is audible playback start ≤ 500 ms reachable with the real route? | `UNVERIFIED` | Measured route was 0.8–1.6 s vs a 267 ms old estimate |
| U-03 | What is the real underrun rate today? | `UNVERIFIED` | No counters exist yet |
| U-04 | Is 150 ms pre-roll the right trade-off on the owner's CABLE device? | `UNVERIFIED` | Needs device measurement |
| U-05 | Are clause-seam crossfades audible? | `UNVERIFIED` | Listening test required |
| U-06 | Does a conditioning artifact survive a backend reload? | `UNVERIFIED` | Cache design depends on it |
| U-07 | Can a backend generator be suspended mid-clause without losing state? | `UNVERIFIED` | Lookahead/preemption design depends on it |
| U-08 | Is early partial-frame decode perceptually acceptable? | `UNVERIFIED` | Only SNR was measured (17–32 dB), no listening |
| U-09 | Is `mel_stats` actually consumed at runtime by XTTS? | `UNVERIFIED` | Historical artifact question; irrelevant to own engine |
| U-10 | Does CPML cover `vocab.json`/`config.json` and model outputs? | `UNVERIFIED` | Conservative reading: yes |
| U-11 | Who is the XTTS rights holder / successor? | `UNVERIFIED` | Needed for any permission or licence |
| U-12 | What are the exact MPL-2.0 obligations for Auraloom's distribution? | `UNVERIFIED` | Legal review needed |
| U-13 | RU/ES quality of Qwen3-TTS and MOSS 1.7B locally | `UNVERIFIED` | Top-ranked next benchmark |
| U-14 | Human listening quality of any streamed output | `UNVERIFIED` | Never run; biggest quality gap |
| U-15 | Does bf16/fp16 degrade quality? | `UNVERIFIED` | Precision policy cannot be decided without A/B |
| U-16 | CPU-only path latency | `UNVERIFIED` | Required for weak machines |
| U-17 | Is RU↔ES MT usable on partial hypotheses? | `UNVERIFIED` | Streaming cascade question |
| U-18 | Long-session voice and memory drift | `UNVERIFIED` | 30/60-min soak required |
| U-19 | Is a stateful vocoder port perceptually identical to whole decode? | `UNVERIFIED` | SNR 40–54 dB is not listening |
| U-20 | Resource cost of training an own model (GPU-hours, data, money) | `UNVERIFIED` | Must be calculated before any promise |
| U-21 | Is speculative decoding worth it on a small MoE? | `UNVERIFIED` | Needs acceptance-rate measurement |
| U-22 | Is "own voice technology" commercially viable without owned data? | `UNVERIFIED` | Strategic question for the owner |

No unknown above may be silently resolved by assumption; each needs a measurement,
a primary source, or an owner decision.

---

## 12. Legal constraints

These constraints bound every future implementation. They are the project's
recorded legal positions, not a legal opinion.

| ID | Constraint |
|---|---|
| LC-01 | **Code: MPL-2.0 only with its obligations.** Reusing Coqui code is commercially allowed, but MPL is file-level copyleft: keep the MPL text and notices, keep modified MPL files under MPL and make their source available, and never copy MPL code into a non-MPL file. A separate engine component is the pattern the product already uses. |
| LC-02 | **CPML weights are never commercial.** `model.pth`, `dvae.pth`, `vocab.json`, `config.json`, `mel_stats.pth`, `speakers_xtts.pth` and any fine-tune/derivative are CPML model artifacts: never bundle, load or use them in a commercial path. Conservative reading treats configs and vocabulary as covered. |
| LC-03 | **No distillation or fine-tuning without written permission.** CPML states that using the model to train other models for commercial use is not a non-commercial purpose. Do not distill, fine-tune, or use XTTS as a teacher for a commercial model without a written licence from the rights holder. The rights holder is `UNVERIFIED`. |
| LC-04 | **Own data and weights provenance.** Every dataset, checkpoint and voice reference in the own-technology path needs a recorded licence, source URL, hash, retrieval date and consent. Unknown licence means `UNVERIFIED` means not usable. |
| LC-05 | **Clean-room protocol.** Implementers work from public papers/documentation and independent measurements; no XTTS expression is copied; no CPML artifact is present in the build; every component has a provenance entry; a licence review precedes release. Independence must be evidenced, not asserted. |
| LC-06 | **Voice-reference rights are separate.** Cloning requires documented consent/licence for the voice. The existing 18 WAV prompts, 132 MP3, `tts_ref` and XTTS fixture are `UNVERIFIED`/`BLOCKED` and excluded from commercial payload by code. |
| LC-07 | **Third-party components: permissive only.** Apache-2.0/MIT/BSD with notices; MPL only as an isolated package with obligations; GPL components are prohibited (Qt GPL-only modules, `piper`). |
| LC-08 | **Not legal advice.** The owner and a qualified lawyer decide CPML/MPL questions. No agent sends legal mail or accepts obligations on the owner's behalf. |
| LC-09 | **Weights are not bundled.** The product keeps the scheme "user downloads weights from the official HF repository" (decision D-07); redistribution rights are not implied. |
| LC-10 | **No trademark use.** Coqui/XTTS names are not used in Auraloom branding or marketing claims. |

Recorded status: XTTS code is MPL-2.0 (`VERIFIED` locally); XTTS-v2 weights are
CPML and `BLOCKED` for commercial use; the rights holder is `UNVERIFIED`
(Coqui ceased operations, IP fate unknown). Zonos3-Mini (MIT upstream /
Apache-2.0 HF port and weights), CosyVoice (Apache-2.0 with checkpoint
provenance caveats), Qwen3-TTS and MOSS (Apache-2.0) are the permissive
alternatives; VoXtream3 weights are CC BY-NC 4.0.

---

## 13. What this specification is not

- It is **not** an XTTS clone, a reimplementation of XTTS code, or a licence to
  use XTTS artifacts.
- It does **not** claim XTTS-level quality, nor that a clean-room build will
  match it.
- It does **not** replace the Streaming Engine design
  (`AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`) or the legal dossier
  (`Documentation/LEGAL/`).
- It does **not** include any test run; no tests were executed for this
  document, so `TEST_RESULTS.md` is unchanged.

## 14. Next steps

1. Owner review of this spec (`REVIEW` → decision).
2. Continue Stage 1 integration (scheduler + adaptive buffer + single playback
   owner) in `auraloom_stream`, without production integration until the full
   test suite and listening checks pass.
3. Benchmark Qwen3-TTS and MOSS 1.7B locally on the RU/ES set (Overnight rank 1)
   before any architectural commitment.
4. Stage 4 resource calculation (data hours, GPU-hours, cost) before any
   training promise.
5. Legal review of CPML/MPL questions and of the voice-reference provenance.

---

## Appendix A. Sources

Repository (canonical):

- `Documentation/ROADMAP.md`, `PROJECT_STATUS.md`, `DECISIONS.md`,
  `RESEARCH_INDEX.md`, `TEST_RESULTS.md`.
- `Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`.
- `Documentation/REPORTS/OVERNIGHT_STREAMING_TTS_RESEARCH.md`.
- `Documentation/LEGAL/README.md`, `MODEL_LICENSES.md`,
  `LICENSE_DECISIONS.md`, `LICENSE_MATRIX.csv`.

Research storage (provisional; not project state):

- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md`
- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_HISTORICAL_PERFORMANCE_AUDIT.md`
- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_LICENSE_AND_RIGHTS_AUDIT.md`
- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_RIGHTSHOLDER_CONTACT_DRAFT.md` (draft only, not sent)
- `B:\Auraloom-TTS-Research-2026-12-08\ZONOS_STREAMING_AUDIT.md`
- `B:\Auraloom-TTS-Research-2026-12-08\COSYVOICE3_STREAMING_AUDIT.md`
- `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`

Public references (documentation only, no weights):

- XTTS paper: <https://arxiv.org/abs/2406.04904>
- XTTS-v2 model card: <https://huggingface.co/coqui/XTTS-v2>
- CPML text: <https://huggingface.co/coqui/XTTS-v2/raw/main/LICENSE.txt>
- HiFi-GAN: <https://github.com/jik876/hifi-gan>
- ZONOS3-Mini: <https://github.com/Zyphra/ZONOS3-Mini>,
  <https://huggingface.co/Zyphra/ZONOS3-Mini-hf>
- CosyVoice: <https://github.com/FunAudioLLM/CosyVoice>
- Qwen3-TTS: <https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice>
- MOSS-TTS: <https://huggingface.co/OpenMOSS-Team/MOSS-TTS>
- VoXtream: <https://github.com/herimor/voxtream>

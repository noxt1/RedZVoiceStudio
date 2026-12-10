# VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS

Closes the documentation gaps left by Stream A in Wave 1: the principles
register and the unknowns triage were missing from A's branch. This is a
**provisional, derived** register built from
`VOICE_ENGINE_CONTRACTS.md` and `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md`; the
IDs here are this document's own (`W2-P-*`, `W2-U-*`) and do not pretend to be
A's original numbering.

| Field | Value |
|---|---|
| Document | `REPORTS/VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` |
| Sources | A `VOICE_ENGINE_CONTRACTS.md`, `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` (`ed1d3a7`); B `core/*` (`484ce90`) |
| Status vocabulary | `SPECIFIED` (contract text), `PLANNED` (target, no code), `UNVERIFIED` (no measurement), `OPEN` (unresolved) |
| Implementation status | **No generator code exists.** Every mechanism below is SPECIFIED/PLANNED, never IMPLEMENTED. |

---

## 1. Generator principles (derived)

| ID | Principle | Status |
|---|---|---|
| W2-P-01 | The backend is the only model-specific interface; the engine asks capabilities, never a model name. | SPECIFIED |
| W2-P-02 | The generator emits PCM only. Latents, KV cache, vocoder state and speaker embeddings never cross the boundary. | SPECIFIED |
| W2-P-03 | One chunk type (`AudioChunk`): float32 mono, native sample rate, per-request seq, `seam`, `final`. | SPECIFIED |
| W2-P-04 | Conditioning is immutable and derived; the reference file is read-only and never written by the generator. | SPECIFIED |
| W2-P-05 | Every optional capability defaults off; unknown capabilities degrade to the safe value. | SPECIFIED (I-01) |
| W2-P-06 | Cancellation is cooperative through one token, checked at least once per chunk; no chunk after cancel. | SPECIFIED |
| W2-P-07 | Errors never kill the engine; cancellation is an outcome, not an error. | SPECIFIED |
| W2-P-08 | Exactly one terminal outcome per request; `final` is a marker, not the terminal. | SPECIFIED |
| W2-P-09 | VRAM is reported as numbers through `BackendStats`, never as a second budget. | SPECIFIED |
| W2-P-10 | A capability is never auto-enabled from a default or a guess. | SPECIFIED |

## 2. Generator responsibility boundary

The generator (backend) owns: model weights, conditioning application, token
generation, latent decode, vocoder, per-request state, and the production of
PCM chunks. It does **not** own: request identity, scheduling/priority,
buffering, playback, ACK production, `played_ms`, cancellation registry, or
metrics T0-T9 (they belong to the engine / `SinkLedger` / transport).

Boundary is `TTSBackend.stream()` (`I-01`). Everything on the engine side is
`auraloom_stream`; the generator never imports the app.

## 3. Latents ownership

Latents are produced, consumed and released inside the backend. The engine has
no latent type, no latent transport and no latent cache. `latent_handoff` has
exactly one defined value, `pcm_only`. Any future latent hand-off would be a
new contract with a proven consumer - it is not planned.

## 4. PCM output contract

- dtype float32, 1-D mono, contiguous; sample rate `> 0` and equal to the
  backend's declared native rate.
- `seq` 0-based, strictly increasing per request.
- `seam` marks the first chunk after a clause/segment boundary.
- `final` marks the last chunk; the authoritative end is the engine's
  `stream_end` + exactly one terminal event.
- No renormalization per chunk; ingress sanitizes once (finite, mono, clip).
- Resampling is the playback/ingress owner's single resample, never the
  callback and never the generator.

## 5. Conditioning lifecycle

`prepare_conditioning(ref, token) -> ConditioningArtifact` (immutable, opaque)
-> cache decides hit/miss (key: backend, model id/revision, schema, artifact
id/version, params, reference signature, profile, text hash) -> `load(cond)` or
`set_conditioning(cond) -> bool` for a hot swap -> use per request -> release
by the cache (eviction/invalidate/unload/switch), exactly once.

Status: contract SPECIFIED; production cache NOT implemented (see
`WAVE2_CONDITIONING_CACHE_SPEC.md`). Whether an artifact survives a reload is
U-06 / W2-U-04, OPEN.

## 6. Vocoder lifecycle - M-25 inside B's ModelLifecycle

Exactly one lifecycle owner: B's `ModelLifecycle` (`M-09`) owns the single
backend instance. The vocoder belongs to the backend (`M-25`) and its
load/state/release run **inside** that lifecycle's switch transaction - there is
no second FSM in the generator.

| Action | Initiator | Rule |
|---|---|---|
| Load | `ModelLifecycle` switch transaction | after cancel-before-switch, under the model gate, with an attempt generation |
| Warm-up | `ModelLifecycle` | `READY` only after a warm-up that produced real audio; excluded from metrics |
| Unload | `ModelLifecycle` | the only operation that empties the CUDA cache outside a switch |
| VRAM release | backend under the gate, inside the transaction | release order: stop producing -> drop state -> release gate -> `gc`/`empty_cache` |
| VRAM reporting | `BackendStats` | numbers only, part of the one backend budget |

Status: SPECIFIED. No code. GPU release behaviour is UNVERIFIED (no GPU run).

## 7. Error model

`StreamError` taxonomy: `BackendNotReady`, `UnsupportedLanguage`, `BackendOOM`,
`InvalidAudio`, `RequestCancelled`, `PlaybackDeviceError`, `StreamTimeout`,
`BufferOverflow`, `StaleChunk`, `PlaybackOwnerConflict`, `LifecycleError`,
`CapabilityVersionError` (Wave 2). Rules: a phrase error never kills the
engine; `MODEL_MISSING` is not `ERROR`; `PARTIAL_FAILED` (some audio) differs
from `FAILED` (none); errors carry `reason_code` and numbers/short ids only -
never text, audio or embeddings. A failed prepare leaves no half cache entry.

## 8. Cancellation semantics

One mechanism: `CancelToken` + `CancellationManager` (see
`WAVE2_CANCELLATION_SPEC.md`). First reason wins, idempotent, hierarchy
session -> request, terminal outcome `CANCELLED`, played samples never rolled
back, late ACK sealed. The generator checks the token at least once per chunk.

## 9. Model loading / unloading

Order: `load(cond)` -> `warmup(lang)` -> `stream()*` -> `unload()`.
`set_conditioning` is valid only while loaded. One backend instance; the
protocol makes no thread-safety promise (`thread_safe=False` is honest). A
switch is: cancel_all -> drain -> gate -> attempt -> unload old -> invalidate
conditioning -> load new -> warm-up -> publish READY.

## 10. Current spec limits

- No generator implementation, no real backend, no code.
- Capabilities are a contract; no real backend declares them yet.
- The quality question (early partial decode) is OFF until a first-chunk ABX.
- Suspend/resume is NONE until a state-equality probe.
- Latent hand-off is PCM-only; no consumer exists.
- VRAM numbers are UNVERIFIED without a GPU.

## 11. Unknowns

| ID | Unknown | Default until settled | Status |
|---|---|---|---|
| W2-U-01 | Does an artifact survive a backend reload? | invalidate on unload | OPEN (U-06) |
| W2-U-02 | Can generation pause mid-clause and resume? | no; boundary only | OPEN (U-07) |
| W2-U-03 | Real artifact size per backend and memory domain? | policy, not a guarantee | UNVERIFIED |
| W2-U-04 | Does early partial decode improve perceived TTFA? | OFF | OPEN (D-25) |
| W2-U-05 | Real T7 audible start on the owner's headset? | never claimed | UNVERIFIED (R-07) |
| W2-U-06 | Does a hot voice swap preserve prosody? | only if `hot_voice_swap` and `set_conditioning` True | UNVERIFIED |
| W2-U-07 | Real vocoder VRAM and release cost? | reported, not budgeted | UNVERIFIED |

## 12. Future backend requirements

1. Declare a full `BackendCapabilities` (I-01) with an honest `schema_version`.
2. Produce `AudioChunk`s with strictly increasing `seq` and the native rate.
3. Honour `CancelToken` at least once per chunk and release state on close.
4. Return immutable conditioning; never write the reference file.
5. Report VRAM through `BackendStats` and release inside the lifecycle.
6. Keep latents internal; no second lifecycle, no second cancel mechanism.
7. Pass the L1 contract suite and the L2 Fake scenarios before any L3 claim.

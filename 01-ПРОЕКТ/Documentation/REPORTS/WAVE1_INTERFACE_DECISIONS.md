# WAVE1_INTERFACE_DECISIONS

Interface matrix and proposal decisions for `I-01`..`I-07`, derived from the
real code of the four Wave 1 branches (not from file or test names).

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE1_INTERFACE_DECISIONS.md` |
| Review branch | `review/wave1-architecture-consolidation-2026-12-10` |
| Base | `8de9f63` |
| Sources | B `auraloom_stream/core/*.py` + `STREAMING_ENGINE_CONTRACTS.md`; A `VOICE_ENGINE_CONTRACTS.md`; C `PROPOSAL_prefix_backend_attachment.md`; D `benchmark_record.py` + `PROPOSAL_D_TEST_INTERFACE_GAPS.md` |
| Companion | `WAVE1_ARCHITECTURE_CONSOLIDATION.md`, `WAVE1_OWNERSHIP_MATRIX.md`, `WAVE1_TEST_COVERAGE_MATRIX.md` |
| Status vocabulary | `FROZEN-BY-B` = written by B, awaiting coordinator Gate 1; `IMPLEMENTED-IN-BRANCH` = code exists in its branch; `PROPOSED` = no code; `MODIFY` = needs change before use |

An interface here is a named contract with an owner, a source of truth, a
schema and a covering test. "Covered" means a test in the branch exercises the
behaviour; it never means hardware validation.

---

## 1. Interface matrix

| ID | Interface | Owner | Source of truth | Status | Depends on | Covering tests (real) |
|---|---|---|---|---|---|---|
| `I-01` | `TTSBackend` protocol + `BackendCapabilities` | B | `auraloom_stream/core/backend.py`; contracts §2 | `FROZEN-BY-B` | - | B `BackendContractTests` (6) |
| `I-02` | `StreamRequest` / `AudioChunk` / `StreamMetrics` | B | `core/types.py`, `core/metrics.py`; contracts §3 | `FROZEN-BY-B` | `I-01` (chunk producer) | B `SinkAndIdTests` (5), `SynthParamsTests` (4), `AudioChunkTests` (3), `ReferenceTests` (2), `MetricsTests` (5) |
| `I-03` | `ack` / `cancel` / `flush` transport | B | `core/transport.py`; contracts §4 | `FROZEN-BY-B` | D-26 ACK, `I-02` ids | B `TransportAckTests` (6), `TransportControlTests` (3) |
| `I-04` | Benchmark record schema | D | `tools/benchmark_record.py` | `IMPLEMENTED-IN-BRANCH` | plan §9 | D `Schema` (10) + `Aggregation` (5) |
| `I-05` | Test-level taxonomy L1-L5 | D | `tests/streaming/README.md`, `l3_l5_entrypoints.py` | `IMPLEMENTED-IN-BRANCH` | - | D `LevelHonesty` (3, via `I-03` branch test file) |
| `I-06` | Experiment isolation switch | C | `PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md` §9 | `PROPOSED` | a harness to isolate | none - no code exists |
| `I-07` | Generator capability descriptor + conditioning artifact schema | A proposes, B approves | A `VOICE_ENGINE_CONTRACTS.md` §7 | `PROPOSED` | `I-01`, `I-02` | none - no code exists |

---

## 2. `I-01` - TTSBackend protocol + BackendCapabilities

Owner: B. Source: `backend.py` (verified by reading).

### 2.1 Schema

`BackendCapabilities` (frozen dataclass):

| Field | Type | Required | Default | Validation |
|---|---|---|---|---|
| `streaming` | `StreamingMode` (`INCREMENTAL` / `CLAUSE` / `ONESHOT`) | yes | - | enum type; no explicit check |
| `native_sample_rate` | `int` | yes | - | `> 0` |
| `languages` | `tuple[str, ...]` | yes | - | none (lower-cased on query) |
| `max_text_chars` | `int` | no | `0` | `>= 0` |
| `chunk_ms_range` | `(int, int)` | no | `(0, 0)` | `0 <= lo <= hi` |
| `hot_voice_swap` | `bool` | no | `False` | - |
| `deterministic` | `bool` | no | `False` | - |
| `thread_safe` | `bool` | no | `False` | honest `False` today |

Protocol surface: `backend_id`, `capabilities()`, `prepare_conditioning(ref,
token=None)`, `load(cond, device="cuda")`, `set_conditioning(cond) -> bool`,
`warmup(lang, token=None) -> bool`, `stream(text, lang, params, token)`,
`synth(text, lang, params, token)`, `supports(lang)`, `stats()`, `unload()`.
`plan_text(capabilities, text, max_clause_words)` is the capability-driven
planner; `DictBackendRegistry` is the id -> factory map.

### 2.2 Operation order and lifecycle

`load(cond)` -> `warmup(lang)` (real audio required for True) ->
`stream()*` -> `unload()`. `set_conditioning()` is only valid for a loaded
backend; `unload()` releases the model and empties the CUDA cache. Only one
instance exists; the protocol makes no thread-safety promise.

### 2.3 Error handling and cancellation

Errors from `core/errors.py`: `BackendNotReady`, `UnsupportedLanguage`,
`BackendOOM`, `InvalidAudio`, `RequestCancelled`, `PlaybackDeviceError`,
`StreamTimeout`, `BufferOverflow`, `StaleChunk`, `PlaybackOwnerConflict`,
`LifecycleError`. Cancellation is a `token` parameter on `stream()` (required)
and optional on `prepare_conditioning()`/`warmup()`; the invariant is at least
one check per yielded chunk and no chunk after the token is set.

### 2.4 Versioning and compatibility

No schema version field. `TTSBackend` is `@runtime_checkable Protocol`:
`isinstance()` checks method presence, so **adding a required method later
makes every existing backend fail the check**. Evolution must therefore be
additive-optional (new capabilities as dataclass fields with defaults; new
methods only via a separate optional protocol or an adapter).

### 2.5 Decisions

- **D-I01-1: ACCEPT** `I-01` as the single backend contract; `TtsBackend`
  becomes an implementation (absorption row 29), never a second contract.
- **D-I01-2: MODIFY** - add `schema_version: str = "auraloom.caps/1"` to
  `BackendCapabilities` and fold `I-07` fields in as optional fields with
  defaults (see D-I07-1). Justification: one capability vocabulary; old
  backends keep working. Test: capability round-trip with an old-shaped
  backend and a new one; unknown fields ignored.
- **D-I01-3: ACCEPT** `plan_text` as the only planner; `ONESHOT` is still
  sliced (labelled, not hidden).

---

## 3. `I-02` - StreamRequest / AudioChunk / StreamMetrics

Owner: B. Source: `types.py`, `metrics.py`.

### 3.1 Schema

`StreamRequest` (frozen):

| Field | Type | Required | Default | Validation |
|---|---|---|---|---|
| `request_id` | `str` | yes | - | non-empty (`ValueError`) |
| `text` | `str` | yes | - | none (empty allowed) |
| `lang` | `str` | yes | - | non-empty (`ValueError`) |
| `sink` | `Sink` | yes | - | **not validated in `__post_init__`**; `role` raises `KeyError` for an unknown sink |
| `priority` | `Priority` | no | `LIVE_OUT` | enum not enforced |
| `params` | `SynthParams` | no | `EMPTY_PARAMS` | - |
| `seq` | `int` | no | `0` | - |
| `op_id` | `str` | no | `""` | - |
| `created_ts` | `float` | no | `0.0` | - |
| `voice_profile` | `str \| None` | no | `None` | - |

`AudioChunk` (frozen, `eq=False`): `pcm: np.ndarray` (required, 1-D float32 -
strict, no conversion), `sample_rate: int` (required, `> 0`), `seq: int = 0`
(`>= 0`), `seam: bool = False`, `final: bool = False`, `synth_ms: int = 0`
(no validation). `SynthParams`: sorted frozen `(key, value)` pairs,
`digest()` = blake2b/8 bytes, insertion-order independent.

`RequestMetrics` (T0-T9): marks write-once and stage-ordered; `derive()`
exports `ttfa_ms` (T3-T2), `first_chunk_ms` (T4-T2), `queue_delay_ms`,
`device_delay_ms`, `route_ms` (T7-T6), `playback_start_ms` (T7-T0),
`generation_ms`, `playback_complete_ms`, and legacy aliases
(`wait_ms`, `first_ms`, `tts_ms`, `total_ms`). `lint_record()` rejects
forbidden tokens in keys, non-primitive values and strings > 64 chars.

### 3.2 Operation order

T0 text received -> T1 prepared -> T2 generation start -> T3 first frame ->
T4 first fragment -> T5 pushed -> T6 device took -> T7 audible (loopback only)
-> T8 generation done -> T9 playback done. Missing marks stay missing (never
estimated); present marks must be non-decreasing in stage order.

### 3.3 Error handling and cancellation

`InvalidAudio` for dtype/ndim/rate/seq violations; `ValueError` for request
identity. Cancellation is external (token); a request record is sealed by the
terminal outcome. `outcome` and `cancelled_reason` carry the terminal fact.

### 3.4 Versioning and compatibility

No version field on the records; the down-direction JSON events are additive on
protocol v3 (`stream_start`, `chunk`, `stream_end`, `stream_metrics`; the
existing `incoming_chunk`/`incoming_done` gain optional fields only).

### 3.5 Decisions

- **D-I02-1: ACCEPT** the types and the metric separation (`TTFA` internal,
  `T6 != T7`).
- **D-I02-2: MODIFY** - validate `sink` (must be a `Sink`), `priority`,
  `synth_ms >= 0`, and `seam`/`final` booleans in `__post_init__`; today an
  invalid sink fails later with `KeyError` on `role`. Test: invalid values
  raise at construction.
- **D-I02-3: MODIFY** for A/C proposals: reuse B's names (`pcm`, `seq`,
  `seam`, `final`); add only missing fields (`attempt`, `is_first`, `t_marks`,
  `duration_ms`, `residual_pcm_ms`) as optional. No field is renamed.

---

## 4. `I-03` - ack / cancel / flush transport

Owner: B. Source: `transport.py`.

### 4.1 ACK schema

Required: `request_id: str` (non-empty), `epoch: int >= 1`, `sink_id: str`
(non-empty), `seq: int >= 1`, `kind` in `registered|buffered|consumed`,
`frames: int >= 0` (`consumed` requires `> 0`), `sample_rate: int >= 0`,
`timestamp: number >= 0`. Optional: `event_ts`, `ack_emit_ts`, `callback_ts`,
`last_take_ts` (numbers >= 0). `cmd` may be absent or `"ack"`.
`ack_receive_ts` exists only at the receiver. `TRANSPORT_SCHEMA_VERSION = 1`;
the IPC protocol stays v3.

### 4.2 Operation order (enforced by `AckOrdering`)

1. `seq` strictly increases per `sink_id`; duplicates and reordering are
   rejected, never applied.
2. `registered` is the first event of a `(request_id, epoch)` lifecycle and
   the reuse barrier.
3. `consumed` is cumulative within an epoch and strictly grows; `buffered` is
   a gauge and never feeds `played_ms`.
4. `epoch` never goes backwards for a request.
5. After the terminal event is sealed, `buffered`/`registered` are rejected;
   exactly one final `consumed` is accepted for accounting; nothing
   resurrects the request.
6. A rejected ACK is a metrics violation only - no audio, no ledger change.

### 4.3 cancel / flush

`cancel_message(request_id, reason, epoch?, legacy?)`; selectors
`request_id|seq|job_id|op_id|all`; reasons are the 11 `CANCEL_REASONS`;
`validate_cancel` rejects no selector, unknown reason, bad epoch.
`flush_message(sink, reason, epoch?)`; `flush_receipt(sink,
discarded_frames, requests, epoch, schema)`. Flush discards unplayed audio,
cancels in-flight producers of the sink, never touches played samples, and
advances the sink epoch; after a flush, an in-flight chunk of the old epoch is
rejected by offset/epoch.

### 4.4 Error handling and cancellation

Cancel is cooperative: `CancelToken` first-reason-wins, idempotent; the
terminal outcome is `CANCELLED`, not an error. Late ACK after cancel is
handled by the seal rule. Flush is a distinct terminal (`FLUSHED`), not a
disguised cancel.

### 4.5 Decisions

- **D-I03-1: ACCEPT** the three ACK kinds and the ordering rules; this freezes
  D-26/D-33/D-34 and keeps `SinkLedger` the fact source.
- **D-I03-2: MODIFY (minor)** - `validate_ack` does not enforce the documented
  `registered.frames == 0`; `validate_flush_receipt` does not check `schema`;
  `AckOrdering` can accept a late `registered` for an evicted sealed epoch
  (bounded-memory trade-off). Add the two checks and document the third.
- **D-I03-3: ACCEPT** `flush_receipt` and additive cancel-receipt fields
  (including C's `residual_pcm_ms`, `discarded_samples`, `state_released`,
  `next_synth_ok` as optional).

---

## 5. `I-04` - Benchmark record schema (D)

Owner: D. Source: `tools/benchmark_record.py`.

Required fields (21): `record_version` (= 1), `level` (L1-L5), `commit_sha`
(7-40 lowercase hex), `model`, `revision`, `generation_params`
(`seed, temperature, max_tokens, codebooks, chunk_policy`), `hardware`
(`gpu, cpu, ram_mb, audio_devices, driver, shared_gpu_note`), `warm_cold`
(`warm|cold`), `run_count` (`n >= 1`, `aggregation`), `p50/p90/p95`
(non-empty metric maps with p50 <= p90 <= p95 per metric), `ttfa_ms`,
`first_audible_ms`, `cadence_ms` (`p50/p90/p95`), `underrun`
(`count, frames`), `dropped` (`count, frames`), `total_duration_ms`,
`ram_mb`, `vram_mb`.

Honesty rules: L1/L2 must be `model none`, `revision none`, `first_audible_ms
NOT MEASURED`, `vram_mb NOT MEASURED`; L3-L5 cannot be `model none`; a real
model needs a pinned revision; unmeasured values are written `NOT MEASURED`,
never omitted or estimated.

Status: `IMPLEMENTED-IN-BRANCH`. 15 covering tests (`Schema` 10,
`Aggregation` 5), all pass.

Decision **D-I04-1: ACCEPT** both extensions `record_version` and `level`
(G-7) - they are what makes the validator able to reject a dishonest level.
Minor gap: the validator allows a measured `first_audible_ms` at L3, which is
equally unprovable without a device; recommend restricting T7 claims to L4.

---

## 6. `I-05` - Test-level taxonomy (D)

Owner: D. Source: `tests/streaming/README.md` §"Test levels" and
`l3_l5_entrypoints.py`.

L1 unit/contract (pure Python, fake clock, no device); L2 synthetic audio /
chunk assembly / cancellation (`FakeTTSBackend`, in-memory sink); L3 real GPU
inference (pinned model, central window); L4 physical T7/e2e (device +
acoustic route); L5 soak / human listening.

Rules: every test names the behaviour and level it proves; synthetic tests
never replace hardware validation; a L2 PASS never raises L3-L5.
L3-L5 entry points report `NOT RUN` and refuse to execute (exit 2).

Decision **D-I05-1: ACCEPT** the taxonomy; it matches the plan §8 and the
project's existing MEASURED-style vocabulary.

---

## 7. `I-06` - Experiment isolation switch (C)

Owner: C. Source: `PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md` §9. Proposed:
`AURALOOM_PREFIX_EXPERIMENT` (`0`/`1`, default `0` = off), no production
import, own temp dir, no weights in the repo, engine interpreter for runs, an
L1 test asserting no production module references the experiment package.

Status: **PROPOSED** - no harness exists in C's branch, so nothing imports or
tests the switch. It cannot be classified `IMPLEMENTED`.

Decision **D-I06-1: ACCEPT the definition, DEFER the implementation** until a
harness exists; the switch name and default become the contract now so no one
invents a second name.

---

## 8. `I-07` - Generator capability descriptor + conditioning schema (A proposes, B approves)

Owner: A proposes; B approves; coordinator freezes. Source:
`VOICE_ENGINE_CONTRACTS.md` §7. Status: **PROPOSED**, no code.

### 8.1 Proposed schema (A)

`GeneratorCapabilities`: `schema_version` (`"auraloom.gencap/1"`),
`streaming_mode` (INCREMENTAL/CLAUSE/ONESHOT), `suspend_resume`
(NONE/BOUNDARY/MID_CLAUSE, default NONE), `conditioning_lifecycle`
(PER_REQUEST/CACHED/SURVIVES_RELOAD), `cancel_granularity`
(CHUNK/FRAME/STEP), `early_partial_decode` (OFF/ON, default OFF),
`latent_handoff` (PCM_ONLY), `sample_rate`, `languages`, `max_lookahead_ms`,
`max_tokens`, `supports_conditioning_share`, `supports_warmup`,
`metrics_marks`.

`ConditioningArtifact` (A's schema): `schema_version`, `backend_id`,
`model_revision`, `reference{abspath,size,mtime_ns,sha256?}`,
`prefix{latents,length,dtype,shape}`, `speaker{embedding,dim,dtype,encoder_id,
encoder_licence}`, `reference_seconds`, `created_ts`, `producer_versions`,
`language_independent`, `bytes`.

### 8.2 Decisions

- **D-I07-1: ACCEPT intent, MODIFY shape.** Do not create a second
  `GeneratorCapabilities` record. Add the fields to B's `BackendCapabilities`
  as optional fields with defaults (`schema_version`, `cancel_granularity`,
  `finish_flush`, `metrics_marks`, `suspend_resume`, `early_partial_decode`,
  `latent_handoff`, `conditioning_lifecycle`, `hold_back_ramp`,
  `first_chunk_policy`). `streaming_mode` duplicates B's `streaming` and is
  dropped. Justification: one vocabulary; the scheduler must not learn a
  second record. Required test: an old backend (only B's fields) plans
  exactly as today; a new backend with unknown fields is ignored safely.
- **D-I07-2: MODIFY** - reconcile A's serialisable `ConditioningArtifact`
  with B's in-process opaque artifact: one object with an opaque `payload`
  plus an optional serialisable descriptor (`schema_version`,
  `model_revision`, `encoder_id`, `encoder_licence`, `bytes`). Never two
  classes with the same name.
- **D-I07-3: ACCEPT** the defaults: `suspend_resume: NONE`,
  `early_partial_decode: OFF`, `latent_handoff: PCM_ONLY`. Unknown
  capabilities degrade to these safe values; nothing is auto-enabled.
- **D-I07-4: ACCEPT** "old backend without I-07 works": all fields optional;
  absence = current behaviour.

---

## 9. Conditioning cache decisions (A + B)

- **D-CACHE-1: MODIFY - 512 MB is not accepted automatically.** The default
  stays a *policy parameter*, not a guarantee:
  - measure the real artifact size per backend first (A estimates well under
    1 MB for prefix + embedding; B's `artifact_bytes()` counts numpy and torch
    payloads);
  - declare the budget domain (host RAM / CUDA allocated / CUDA reserved /
    total) instead of one mixed number;
  - split accounting per backend and share one global budget only with a
    stated rule;
  - 4 entries is accepted only if measured artifact bytes stay below the
    measured envelope (TTS target <= 6 GB; Zonos ~5.4 GB GPU + ASR ~1 GB).
- **D-CACHE-2: ACCEPT** key components `(backend_id, abspath, size, mtime_ns,
  voice_profile, text_hash)` and add `model_revision` + `schema_version`.
- **D-CACHE-3: MODIFY** - the `VoiceConditioningCache` protocol must declare
  thread safety (engine-thread confined or internally locked).
- **D-CACHE-4: ACCEPT** LRU by entries and bytes, `release()` exactly once
  under the gate, invalidate on reference change/unload/switch, recompute on
  miss; U-06 stays open (see `WAVE1_OPEN_RISKS.md`).
- **D-CACHE-5: ACCEPT** privacy: no text/audio/embeddings in diagnostics; add
  "never log raw cache keys" (they contain the reference path).

---

## 10. FakeTTSBackend binding decision (D)

- **D-FAKE-1: MODIFY before L2 acceptance.** The Fake must be rebound to the
  frozen contracts:
  1. `stream(text, lang, params, token)` - drive B's `CancelToken`; remove the
     parallel `cancel()/flush()` from the contract-test path (keep them only
     as an internal fault driver if needed).
  2. Yield `AudioChunk` (or an object with the same fields) instead of raw
     `np.ndarray`; `capabilities()` returns `BackendCapabilities` instead of
     a dict.
  3. `warmup()` must produce (synthetic) audio before returning True, or it
     cannot be used to prove `I-01` B-6.
  4. Add consumer-error injection and a concurrent push/read stress test.
  Justification: a fake that implements an alternative interface proves the
  alternative, not the contract. D's `PROPOSAL_D_TEST_INTERFACE_GAPS.md`
  already asks for these; the decision is to bind to B's answer rather than
  let D define a competing one.

---

## 11. Interface compatibility summary

| Interface | Compatible with base | Needs before production | Blocking? |
|---|---|---|---|
| `I-01` | Additive new package, no production import | schema_version + optional `I-07` fields | No (contract-only) |
| `I-02` | Additive | sink/priority validation; A/C field reconciliation | No |
| `I-03` | Additive on v3 | minor validator checks; receipt fields | No |
| `I-04` | New tool | restrict T7 to L4 | No |
| `I-05` | Docs/tests only | - | No |
| `I-06` | Proposed | harness + isolation test | No |
| `I-07` | Proposed | fold into `I-01`; conditioning schema merge | Gate 1 decision |

No interface change was made by this review; all decisions are proposals to
the coordinator.

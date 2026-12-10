# WAVE1_OWNERSHIP_MATRIX

Who owns what in the Wave 1 architecture, one owner per resource, and where a
second claimant exists or could appear.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE1_OWNERSHIP_MATRIX.md` |
| Review branch | `review/wave1-architecture-consolidation-2026-12-10` |
| Base | `8de9f63` |
| Sources | production code at `8de9f63` (`tools/live_translate.py`, `tools/synth_scheduler.py`, `app/qtapp/live_engine.py`, `app/mic_bridge.py`, `app/audio_queue.py`, `app/playback_ack.py`, `app/playback_metrics.py`), B `STREAMING_ENGINE_CONTRACTS.md` §7-8, A `VOICE_ENGINE_*`, C `PREFIX_PORTABILITY_MATRIX.md` §4, D `tests/fakes/*` |
| Rule | Exactly one owner per resource per migration phase. A new module either absorbs the old mechanism or adapts to it; two owners are forbidden (D-22). |
| Companion | `WAVE1_ARCHITECTURE_CONSOLIDATION.md`, `WAVE1_INTERFACE_DECISIONS.md`, `WAVE1_OPEN_RISKS.md` |

---

## 1. Resource ownership (current -> Wave 1 contract owner -> phase)

| Resource | Current owner (production) | Wave 1 contract owner | Phase | Second claimant? |
|---|---|---|---|---|
| Synthesis gate (one model at a time) | `_TtsGate` / `_TtsHold` (`tools/live_translate.py`) | `ModelGate` primitive inside B M-04/M-09 | M2-M3 | No - "wrap then absorb" |
| Request generation / stale-result cut | `Engine.gen` + `_bump_gen` | B `CancellationManager` session token | M2 | No - old stays sole until M2 |
| TTS load attempt generation | `_tts_seq`, `_tts_attempt_stale`, `_discard_tts_attempt` | B `AttemptGeneration` inside M-09 | M2 | No |
| Model load/unload/warm lifecycle | `switch_tts`, `_load_tts_backend`, `_warmup_tts` | B `ModelLifecycle` (M-09) | M2 | **A must not add one** (see §3) |
| Incoming phrase cut | `_incoming_floor`, `_incoming_cancel` | B request token + buffer discard | M2/M5 | No |
| Incoming synthesis queue | `_incoming_jobs`, `_incoming_worker` | B scheduler (M-04) | M3 | No |
| Outgoing ingress queue | `_queue`, `_pump_queue`, `_pump_guard` | B scheduler (M-04) | M3 | No |
| Worker queue | `synth_scheduler.SynthesisScheduler` | B scheduler (M-04) | M3 | No |
| Cable PCM buffer | `MicBridge._stream_q/_stream_len` | B `AudioChunkBuffer` `cable_out` (M-05) | M5 | No |
| Monitor PCM buffer | `MicBridge._mon_q/_mon_len` | B `AudioChunkBuffer` `monitor_out` (M-05) | M5 | **Two producers** (see §4) |
| Fallback outgoing buffer | `LiveEngine._play_queue` | B `AudioChunkBuffer` `playback_out` (M-05) | M5 | No |
| Fallback incoming buffer | `LiveEngine._incoming_q` | B `AudioChunkBuffer` `incoming_out` (M-05) | M5 | No |
| Playback device stream per sink | `MicBridge._out/_mon`, `LiveEngine._play_stream/_incoming_stream` | B `AudioPlayback` (M-06), one owner per sink (`SinkOwnerRegistry`) | M5 | No - registry refuses a second owner |
| Played accounting (`played_ms`, underrun taxonomy, timeline) | `SinkLedger` / `PlaybackMetrics` | **Stays `SinkLedger`**; B M-07 only surfaces it | M1-M4 | **Forbidden:** no generator or buffer may own `played_ms` |
| ACK production | `AckHub` / `AckTracker` / `_Cursor` (`app/playback_ack.py`) | Same producer, frozen schema `I-03` | M1 | No |
| ACK consumption | `_AckInbox` (`tools/live_translate.py`) | B `AckOrdering` / scheduler | M1 | No |
| Conditioning artifact | Backend fields (`spk_emb`, `gpt_latent`, `_prompt`, `_emb`) + `_reference_sig` | B `VoiceConditioningCache` (M-03) owns cache; backend remains producer | M2 | **A's artifact schema** must merge (D-I07-2) |
| Vocoder | Backend model code | Backend (M-25), never `auraloom_stream` | - | **No engine claimant allowed** (§3) |
| Metrics timeline | `phrase_timing`, `TtsBackend.stats`, ledger timeline | B M-07 (ledger fields adapt) | M1-M4 | No |
| Transport / IPC stdout | `emit()` under `_emit_lock` | B M-10 (I-03), same transport | M1 | No |
| Test doubles (Fake, harness) | none | D `tests/fakes/**`, `tests/streaming/**` | now | **D must not define a second contract** (§5) |

Rule from B contracts §7: until a phase lands, the old owner stays fully
responsible; a new module may not hold the same resource "in parallel".

---

## 2. Per-sink playback ownership (four sinks)

The four physical hosts map 1:1 to the existing `SinkLedger` names; each sink
has exactly one playback owner at a time:

| Sink (`SinkLedger` name) | Host today | Role | Incoming audio allowed? |
|---|---|---|---|
| `cable_out` | `MicBridge._out` (mic mix + outgoing TTS) | OUTGOING | **No** - echo/audio-loop guard |
| `monitor_out` | `MicBridge._mon` (outgoing duplicate + incoming) | INCOMING | Yes |
| `playback_out` | `LiveEngine._play_stream` fallback | OUTGOING | No |
| `incoming_out` | `LiveEngine._incoming_stream` fallback | INCOMING | Yes |

`SinkOwnerRegistry.claim(sink, owner)` raises `PlaybackOwnerConflict` on a
second owner; hand-off is `release(old)` then `claim(new)`, never both at
once. This is the machine-checkable form of the "one playback owner" P0.

---

## 3. Vocoder and model lifecycle ownership (7.4)

**Decision: ACCEPT - exactly one lifecycle owner.**

- The backend (M-25) owns the vocoder: load, per-request state, release. The
  vocoder is model-dependent and is trained with the latent representation;
  it never moves into `auraloom_stream`.
- B's `ModelLifecycle` (M-09) owns the single backend instance: switch
  transaction, attempt generation, unload, warm-up, READY publication. A's
  release rules (`gc`/`empty_cache` under the gate, `VOICE_ENGINE_GENERATOR_
  BACKEND_SPEC.md` §5.3) run **inside** that transaction.
- There is no second `Model Lifecycle` in the generator: A's `C-LAT-01`
  `INV-LAT-5` states the release order (stop producing -> drop state ->
  release gate -> `gc`/`empty_cache`), which is a step, not a competing FSM.
- No double load: one backend instance, one gate, `unload()` is the only
  operation that empties the CUDA cache outside a switch transaction.
- Backend switch: `cancel_all(MODEL_SWITCHED)` -> drain -> gate -> attempt ->
  unload old -> invalidate conditioning -> load new -> warm-up -> publish.

---

## 4. Buffer ownership and the 30 s / 60 s discrepancy

B's `AudioChunkBuffer` becomes the single owner of queued (not yet played)
audio per sink. `SinkLedger` stays the owner of played accounting, fed from
the same read path (`read()` returns spans; the callback calls
`ledger.note_take`).

**Discrepancy found:** `BufferLimits` has one default (`max_seconds=30.0`,
`max_items=4096`, `max_age_sec=120`), while the production queues it absorbs
have two different caps: `MicBridge` stream/monitor 30 s (D-32) and
`LiveEngine` fallback playback/incoming 60 s (D-32). A single default cannot
represent both.

**Decision: per-sink `BufferLimits`.** Cable/monitor keep 30 s; fallback
playback/incoming keep 60 s until a measurement justifies one value. The
overflow policies stay as D-32: CAPTURED drop-oldest counted, TTS waits
outside the callback with explicit timeout failure, CONTROL rejects.

**Monitor sink has two producers** (outgoing duplicate + incoming). This is
not two owners: the buffer is MPSC at ingress (short lock) and
single-consumer at `read()`. Per-request offsets keep attribution. A
concurrency test is required (`WAVE1_OPEN_RISKS.md` R-04).

---

## 5. Test-double ownership (D)

`FakeTTSBackend` and the harness are instruments owned by D under
`tests/fakes/**` and `tests/streaming/**`. They are **not** a production
mechanism and must not become a second contract:

- it may simulate a backend, buffer, sink and clock;
- it may not define an alternative `TtsBackend`, an alternative chunk type or
  an alternative cancel API that the production contract would then have to
  match (current state - see D-FAKE-1 in `WAVE1_INTERFACE_DECISIONS.md`);
- B reads the Fake for L2 but never edits it; D never edits
  `auraloom_stream/**`.

---

## 6. Cancellation mechanism ownership (7.6)

| Mechanism | Owner | Phase | Status |
|---|---|---|---|
| `CancellationManager` session/request tokens | B M-08 | M2 | Contract defined, not implemented |
| `Engine.gen` / `_bump_gen` | production | until M2 | Absorbed by session token |
| `_incoming_floor` / `_incoming_cancel` | production | until M2 | Absorbed by request token |
| `synth_scheduler.CancelToken` | production | until M2 | Wrapped by B `CancelToken` (same `is_set`/`wait` surface) |
| `_TtsGate` cancellable acquire | production | M2 | `acquire(token, timeout)` |
| D Fake's `cancel()/flush()` events | test infra | now | **Parallel interface** - rebind to B's token |

There is exactly one mechanism per phase: the old guards keep sole ownership
until their absorption, the new manager is not enabled beside them. The D
Fake is the only place where a second mechanism exists today, and only in
tests.

`set_reference` currently does **not** bump `Engine.gen` (B O-05 / P-04); a
voice switch can therefore mix old and new voice chunks. Proposed rule
(P-04, not implemented): after the new conditioning is ready, cancel/flush
both sinks with `VOICE_CHANGED` (R-05).

---

## 7. ACK ownership (7.5)

- Producer: the playback consumer (`AckHub` from `SinkLedger`). The generator
  never produces `played_ms` (`INV-IO-4`).
- Consumer: the engine's `_AckInbox` / scheduler (`AckOrdering`).
- `registered` = known; `buffered` = accepted/credit; `consumed` = device
  callback took frames. `consumed` is T6, **not** T7 - it does not mean
  "heard".
- `SinkLedger` remains the single source of playback fact. ACK is a lossy
  notification: losing one loses no audio and changes no ledger value.
- D's harness `ChunkBuffer`/`PlaybackSink` keep their own counters - acceptable
  as a test double, but they must not be proposed as a production fact source.

---

## 8. Ownership conflicts to resolve

| Conflict | Parties | Resolution |
|---|---|---|
| Two capability records | B `BackendCapabilities` vs A `GeneratorCapabilities` | Fold I-07 into I-01 (D-I07-1) |
| Two `ConditioningArtifact` shapes | B opaque object vs A serialisable record | One object + descriptor (D-I07-2) |
| Fake's alternative backend/cancel API | D vs B `I-01`/`I-03` | Rebind (D-FAKE-1) |
| 30 s vs 60 s buffer default | B `BufferLimits` vs production D-32 | Per-sink limits |
| Vocoder lifecycle | Backend M-25 vs B ModelLifecycle | One lifecycle owner, vocoder inside it |

All five are contract-level, none requires touching a production file in this
wave.

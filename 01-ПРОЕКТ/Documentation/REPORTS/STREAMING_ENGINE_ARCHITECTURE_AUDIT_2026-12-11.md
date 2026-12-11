# STREAMING ENGINE ARCHITECTURE AUDIT — 2026-12-11

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Branch | `feat/streaming-engine-owner-acceptance-2026-12-11` |
| Base | `fix/stage5-3-owner-findings-2026-12-11` @ `e5f5073` |
| `main` | `9fc19e4` — untouched, no push, no merge |
| Scope | Architecture audit **before** implementation, then the prototype in `auraloom_stream`; no product replacement |
| Sources read | `Documentation/README.md`, `AI_HANDOFF.md` (there is no `GPT_HANDOFF.md`), `ROADMAP.md`, `ARCHITECTURE.md`, `REPORTS/STREAMING_ENGINE_CONTRACTS.md`, `REPORTS/STAGE5_2_*`, `REPORTS/STAGE5_3_OWNER_FINDINGS_REMEDIATION.md`, `auraloom_stream/**`, `tests/streaming/**` |

## 1. Verdict

`auraloom_stream` **is** the correct contract base for ROADMAP Stage 3: it already
absorbs the existing mechanisms by name (TTSBackend/I-01, ACK/cancel/flush/I-03,
scheduler FSM, buffer classes, sink names, T0–T9 metrics, lifecycle FSM). A second
parallel architecture is **not** allowed and was not created.

The audit found the contract package complete but the **session layer and every
concrete runtime component missing**. The prototype adds exactly those, reuses the
contracts unchanged, and leaves the product engine untouched:

```
CONTRACT (auraloom_stream.core, tests/streaming)   -> frozen, unchanged
PROTOTYPE (session.py, adapters.py, runtime.py)     -> this cycle, tested
INTEGRATION (tools/live_translate.py, app/qtapp)    -> NOT DONE; old engine is fallback
```

## 2. Mandated component map

| Mandated component | Existing contract / mechanism | This cycle | Status |
|---|---|---|---|
| Audio Capture Manager | `app/wasapi_loopback.py` (loopback, mono downmix), `app/mic_bridge.py`, `LiveEngine._on_loopback_pcm`; no `auraloom_stream` contract | Capture source per direction + routing invariants (`Direction.capture_source`, `assert_capture_route`, `mic_to_cable_allowed`) | PROTOTYPE invariants; host capture unchanged |
| Independent Stream Sessions | none (one `Engine.gen`, one `_incoming_jobs`) | `core/session.py`: `StreamSession`, `SessionIds`, per-direction queue/state/seq/context/cancel/stats | **PROTOTYPE, tested** |
| VAD / Segmentation | energy VAD in `LiveEngine._on_loopback_pcm`; `_flush_segment`, `_flush_peer_segment`; no contract | Sessions consume `Segment` objects; no VAD contract added | **GAP (integration)** |
| Streaming ASR Adapter | faster-whisper calls in `live_translate.Engine.transcribe` / `transcribe_peer` | `adapters.AsrAdapter` + `AsrResult` | PROTOTYPE protocol |
| Context-aware MT Adapter | opus-mt chains, cache, glossary in `live_translate` | `adapters.MtAdapter` with a bounded per-session context window | PROTOTYPE protocol |
| Streaming TTS Adapter | `core/backend.py` I-01 `TTSBackend` (the only model-facing contract) | `adapters.TtsAdapter` (thin, chunk-producing) delegating the model contract to I-01 | PROTOTYPE protocol |
| Unified Streaming Scheduler | `core/scheduler.py` contract (credit, priority, merge, FSM) | Per-session worker queues + session FSM; **credit/ACK scheduler is not implemented** | **GAP** |
| PCM Buffer Manager | `core/buffer.py` contract + `app/audio_queue.BoundedPcmQueue` | `runtime.MemoryPcmBuffer` (bounded by time, drop-oldest/TTS wait/control reject, per-request offsets, underrun accounting) | **PROTOTYPE, tested** |
| Playback Controller | `core/playback.py` contract; four existing device hosts | `SinkPlayback` + `PlaybackController` (one buffer/owner per sink, deterministic `pump` for the device callback) | PROTOTYPE; real PortAudio callback not wired |
| Cancellation Manager | `core/cancellation.py` + `_AckInbox` in engine | One `CancellationManager` per session; direction cancel discards only its queue/audio | **PROTOTYPE, tested** |
| Stream Telemetry | `core/metrics.py` T0–T9 + privacy lint; diagnostics `op_id` | `MetricsCollector` (privacy-linted records) + per-session counters | **PROTOTYPE, tested** |

## 3. Direction isolation contract

Two sessions are created from independent counters: `out-1` and `in-1`. They never
share a lock, queue, token or context.

| Property | Outgoing (RU→ES) | Incoming (ES→RU) |
|---|---|---|
| Session id | independent counter | independent counter |
| Queue / state | own bounded queue and FSM | own bounded queue and FSM |
| Segment seq | own sequence | own sequence |
| Cancellation | own session + request tokens | own session + request tokens |
| MT context | RU source phrases only | ES source phrases only |
| Audio destinations | CABLE (and its allowed monitor/fallback) | MONITOR / INCOMING only |
| Capture source | microphone | WASAPI loopback |

Hard invariants encoded in `runtime.py`:

1. `Direction.INCOMING.can_reach(Sink.CABLE)` is **False**; `EngineConfig`
   refuses `incoming_sinks=(CABLE,)` at construction.
2. `assert_capture_route(OUTGOING, CABLE)` raises while the outgoing session is
   busy (queued final, ASR/MT/TTS in flight) or translated audio is still queued at
   the cable. Incoming activity never closes the mic gate.
3. Incoming PCM is pushed only to `MONITOR`/`INCOMING`; outgoing PCM only to
   `CABLE`/`MONITOR`/`PLAYBACK`. No path exists from incoming to the cable buffer.
4. Cancelling one direction does not set the other direction's token.

## 4. Adapter boundary

`AdapterSet(asr, mt, tts, echo)` is immutable and swapped atomically under the
engine lock (`set_adapters`); every segment reads the set once. Replacing a model
therefore never rewrites session/scheduler/routing code. The GUI host imports only
`auraloom_stream` (numpy): no torch, no TTS, no transformers. Model implementations
stay in the engine host, as today.

## 5. Migration plan (incremental, old engine stays fallback)

| Phase | Content | Gate |
|---|---|---|
| 0 | Contracts + session/adapter/runtime skeleton (this cycle) | unit/L2 tests green |
| 1 | RU→ES session only behind `AURALOOM_STREAMING_ENGINE`, adapter wrapping the existing live path | identical recordings, old vs new comparison |
| 2 | ES→RU session independently | both directions isolated on identical recordings |
| 3 | Both directions in parallel | cancellation/synchronisation tests; no cross-return |
| 4 | Real playback sinks + ACK/credit scheduler | T6 measured; T7 only with loopback |
| 5 | Owner acceptance | blind listening + hardware checklist |

The flag is opt-in (`streaming_engine_enabled()`); the old engine remains the
default. Stage 1–5 integration work is not mixed with ROADMAP Stage 0–7 status.

## 6. Risks and gaps (not hidden)

- **VAD/segmentation has no contract.** The GUI's energy VAD and the incoming gate
  that drops loopback while Russian TTS plays are the most likely causes of the
  owner's incoming losses; they belong to the next integration phase.
- **The scheduler is a queue, not yet the ACK/credit scheduler** from
  `scheduler.py`. Backpressure is explicit, but lookahead/preemption/merge are not
  implemented in the runtime.
- **One TTS model in memory (SR-10).** Sessions are independent, but synthesis on
  one GPU is still serialized by the model gate; the prototype does not claim
  otherwise.
- **Real device callback not wired.** `pump()` is the deterministic stand-in; T6
  on hardware is UNVERIFIED.
- **Echo suppression** is an adapter protocol in the prototype; the product's
  own-voice heuristic is unchanged.
- **The 5.3 report's "no architectural change required"** is valid for the
  specific long-utterance defects it fixed; it does not close ROADMAP Stage 3
  (scheduler, adaptive buffer, single playback owner are still open).

# AURALOOM_STREAMING_ENGINE_ARCHITECTURE

Model-independent streaming engine for Auraloom TTS.

- **Status:** DESIGN ONLY. No production code was modified for this document.
- **Date:** 2026-12-08.
- **Repository:** `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch
  `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854` (verified with
  `git rev-parse` / `git log -1` before reading code).
- **Platform target:** Windows 10/11, local-only. All audio through
  PortAudio/WASAPI (`sounddevice`), models from local disk, GUI ↔ engine over
  stdin/stdout JSON-lines pipes. No network in the streaming path.
- **Rules observed:** read-only on production code, no downloads, no
  push/merge. This file is the only artifact produced.

---

## 0. TL;DR

Auraloom already has most of the *pieces* of a streaming engine, but they are
distributed across four files and several threads, with no single owner:

- the model-facing contract is `TtsBackend` (`tools/tts_backends.py:514-624`);
- the model is serialized by a priority lock, `_TtsGate`
  (`tools/live_translate.py:913-975`);
- staleness is handled by integer generations (`Engine.gen`,
  `tools/live_translate.py:1097,1433-1436`);
- playback is two separate ad-hoc deque consumers (`MicBridge`,
  `app/mic_bridge.py:81-624`, and `LiveEngine._play_callback`,
  `app/qtapp/live_engine.py:2129-2197`);
- there is no underrun accounting, no conditioning cache, no unified metrics
  timeline, and no cancel tokens with played-offset tracking.

This document proposes **`auraloom_stream`**, a library with two host roles:

1. **Engine host** (the `tools/live_translate.py` child process, where torch
   and models live): `TTSBackend` adapters, `VoiceConditioningCache`,
   `StreamingScheduler`, `CancellationManager`, `ModelLifecycle`,
   `ModelGate`, `StreamMetrics` (producer side).
2. **App host** (PySide6 GUI process): `AudioChunkBuffer`, `AudioPlayback`,
   `StreamMetrics` (consumer side), fed by the existing
   `LiveTranslator` (`app/live_client.py:38`).

The split is forced by an existing hard constraint: the GUI must never import
`torch`/`TTS`/`transformers` (`Documentation/ARCHITECTURE.md:35-36`,
`app/auraloom.spec` excludes). Therefore the shared core package must be
numpy-only, and backend adapters live in an engine-only subpackage.

The backend is replaceable because **only `TTSBackend` implementations know a
model's name**. Everything else consumes `BackendCapabilities`, `AudioChunk`
and `ConditioningArtifact` (opaque immutable payloads).

---

## 1. Scope and constraints

### 1.1 In scope

- A TTS streaming engine with replaceable backends.
- True streaming (chunk emitted before the whole text is decoded), with an
  honest capability flag for backends that cannot do it.
- Speaker-conditioning cache.
- Chunk-size control.
- No regeneration of already processed audio.
- Queue management, cancellation of stale requests, overlap protection.
- Underrun-free playback (best effort with measurement).
- Detailed timestamp metrics.
- Windows local-only operation.
- Extensibility to other models without touching the app.

### 1.2 Out of scope (deliberately)

- Replacing or retraining ASR/MT models.
- Changing the QML UI.
- Cloud inference.
- Multi-model concurrent inference on one GPU (the product invariant is one
  TTS model in memory; see `Documentation/TTS_ENGINES.md:75-85`).
- Changing the audio routing policy (mic → CABLE, incoming → headphones) or
  ducking policy.

### 1.3 Hard constraints inherited from the repository

| Constraint | Evidence |
|---|---|
| GUI builds exclude `torch`, `TTS`, `transformers` | `Documentation/ARCHITECTURE.md:35-36`; `app/auraloom.spec` excludes |
| Exactly one TTS engine loaded at a time | `Documentation/TTS_ENGINES.md:75-85`; `tools/live_translate.py:1013` |
| ONEDIR build, no `--onefile` | `AGENTS.md:78-80` |
| No downloads in the engine unless user-initiated | `Documentation/ARCHITECTURE.md:99-101`; `AGENTS.md:43-46` |
| IPC is additive: new event types/fields, old clients ignore them | `Documentation/ARCHITECTURE.md:154-155` |
| `reference.wav` is never overwritten | `tools/tts_backends.py:18-19,459-500` |
| Audio-output success only when sound actually started | `Documentation/ARCHITECTURE.md:144-145`; `app/qtapp/live_engine.py:2019-2025` |

---

## 2. Evidence base and current pipeline

### 2.1 Sources read

- `AGENTS.md` (repository rules).
- `Documentation/ARCHITECTURE.md`.
- `Documentation/TTS_ENGINES.md`.
- `Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`.
- `Documentation/AUDIT/DEEP_AUDIT_LATENCY_MT_LICENSES_2026-12-08.md` (headings).
- Code: `app/qtapp/live_engine.py` (191 defs), `app/live_client.py` (661
  lines), `app/mic_bridge.py` (624 lines), `app/incoming_tts.py`,
  `tools/tts_backends.py` (1467 lines), `tools/live_translate.py` (4878
  lines).

### 2.2 Pipeline as it exists today (verified by code)

```
PTT release / continuous segment
  └─ LiveEngine._flush_segment → _queue_translate            live_engine.py:1700,1921
       └─ bounded queue (max 3, drop oldest)                 live_engine.py:1937-1945
       └─ _pump_queue → LiveTranslator.translate_pcm         live_engine.py:1947-1965
            └─ JSON + base64 int16 over stdin                live_client.py:559-589
                 └─ engine IPC loop, one command at a time  live_translate.py:4646-4872
                      ASR → MT → speak()                    live_translate.py:3203-3272,4268
                        └─ _TtsGate (one model)             live_translate.py:913-975
                             └─ TtsBackend.stream()         tts_backends.py:577-579
                                 Zonos/Qwen/XTTS/MOSS       tts_backends.py:721,871,1144,1384
                        └─ _emit_chunk                      live_translate.py:4187-4200
            └─ stdout event "chunk"                         live_client.py:315-316
  └─ LiveEngine._on_event → _emit_audio                      live_engine.py:2985-2993,2027
       ├─ MicBridge.push_pcm (CABLE + monitor)               mic_bridge.py:451-488
       │    └─ audio callback, 1024-frame block              mic_bridge.py:158-229
       └─ or direct OutputStream queue                       live_engine.py:2074-2197
Incoming translation:
  peer PCM → engine peer queue (8) → ASR/MT → peer_text      live_translate.py:1045,3757
  GUI → incoming_speak → engine _incoming_jobs (≤3)          live_translate.py:4421-4478
       └─ speak_incoming → incoming_chunk → headphones      live_engine.py:2675-2781
```

### 2.3 Measured latency (from the repo's own audit, not re-measured here)

| Stage | Value | Source |
|---|---|---|
| Segment processing (trim/denoise) | 7–52 ms | LATENCY doc §5 |
| IPC send (base64+JSON+stdin) | 3–6 ms | LATENCY doc §5 |
| Wait for engine while previous TTS runs | 3.5–5.0 s | LATENCY doc §5, §6.5 |
| ASR | 150–478 ms (868 ms in live log) | LATENCY doc §5 |
| MT | 114–201 ms | LATENCY doc §5 |
| TTS first chunk (Zonos) | 2326–5386 ms, 21 182 ms live | LATENCY doc §5 |
| GUI poll | 0–100 ms before, ≤15 ms after | LATENCY doc §5, §7.4 |
| Bridge → CABLE Output | 17–40 ms warm; 124–153 ms first | LATENCY doc §5 |
| PTT release → audible | 5071 ms median AB (4763 at 10 ms poll) | LATENCY doc §5 |
| First phrase after engine start | +15–20 s ASR/MT, 7.6–10.4 s TTS load, 2.6–12.6 s warmup | LATENCY doc §5 |

These numbers are the design's motivation: the model's first chunk dominates,
so the engine must not add avoidable serialization on top of it.

---

## 3. Goals and non-goals

### 3.1 Goals, traced to requirements

| Requirement | Design answer |
|---|---|
| Backend replaceable without app rewrite | `TTSBackend` protocol + `BackendRegistry`; app sees only events |
| True streaming | `BackendCapabilities.streaming ∈ {INCREMENTAL, CLAUSE, ONESHOT}` and a scheduler that only slices when the backend cannot stream |
| Speaker-conditioning cache | `VoiceConditioningCache`, keyed by reference signature |
| Chunk-size control | `ChunkPolicy` at scheduler (clause words) and buffer ingress (`max_chunk_ms`) |
| No regeneration | Immutable buffer entries tagged `(request_id, sample_offset)`; cancel only offsets ≥ played |
| Queue management | Priority queues per sink with caps, merge, preemption |
| Cancellation of stale requests | `CancellationManager` tokens with reasons and hierarchy |
| Protection against overlapping voices | One active synthesis per backend + one active playback track per sink + crossfade |
| No audio underruns | Pre-roll, watermarks, non-blocking callback, device reopen, underrun counters |
| Detailed timestamp metrics | `StreamMetrics` per request with stage timestamps and counters |
| Windows local-only | WASAPI/PortAudio, local files, pipe IPC; no sockets/cloud |
| Extensible to other models | New model = new adapter + capability record; zero app changes |

### 3.2 Non-goals

- Guaranteeing a first chunk under 250 ms. The measured floor for the current
  model is ~1–3 s even with zero engine overhead (LATENCY doc §12). The engine
  reduces everything *around* the model; it cannot make Zonos decode faster.
- Parallel synthesis on one GPU.
- Changing ducking or routing policy.

---

## 4. Architecture at a glance

### 4.1 Two hosts, one library

```
┌──────────────────────────── ENGINE HOST (child process: tools/live_translate.py) ─────────────────────────────┐
│                                                                                                               │
│  IPC main loop (live_translate.py:4646) ──submit──▶ ┌──────────────────────────────────────────────────────┐  │
│                                                     │                 auraloom_stream.engine               │  │
│                                                     │                                                      │  │
│  ┌───────────────┐  gate/priority  ┌───────────────┐│  ┌────────────────────┐   ┌──────────────────────┐   │  │
│  │ModelLifecycle │◀────────────────│   ModelGate   ││  │   BackendRegistry  │──▶│ TTSBackend adapters  │   │  │
│  │ load/warm/    │                 │ (was _TtsGate)││  │ id → factory       │   │ Zonos/Qwen/XTTS/MOSS │   │  │
│  │ switch/unload │                 └───────────────┘│  └─────────┬──────────┘   └──────────┬───────────┘   │  │
│  └───────────────┘                                  │            │                         │ stream(token)  │  │
│                                                     │  ┌─────────▼──────────────┐           │                │  │
│  ┌────────────────────────┐  submit(StreamRequest)  │  │ VoiceConditioningCache │◀──────────┘ prepare()      │  │
│  │  StreamingScheduler    │────────────────────────▶│  │ LRU by ref signature   │                            │  │
│  │  priority queues       │                         │  └────────────────────────┘                            │  │
│  │  preemption, credits   │─────push(AudioChunk)──▶ │  ┌────────────────────┐   ┌────────────────────────┐    │  │
│  │  lookahead window      │                         │  │    StreamMetrics   │◀──│  CancellationManager   │    │  │
│  └───────────┬────────────┘                         │  └────────────────────┘   └────────────────────────┘    │  │
│              │                                      └──────────────────────────────────────────────────────┘  │
│              │ events: stream_start / chunk / stream_end / stream_metrics                                      │
└──────────────┼────────────────────────────────────────────────────────────────────────────────────────────────┘
               │                     StreamTransport = JSON-lines stdin/stdout
               │                     up:   ack(played_ms), cancel(request, reason), flush(sink)
               │                     down: chunk, stream_start, stream_end, stream_metrics, done
┌──────────────▼──────────────────────────────── APP HOST (PySide6 GUI process) ─────────────────────────────────┐
│  LiveTranslator (live_client.py:38) → LiveEngine._on_event (live_engine.py:2852)                              │
│                                                                                                               │
│  ┌─────────────────────────────┐   read(frames)   ┌───────────────────┐   callback   ┌─────────────────────┐  │
│  │     AudioChunkBuffer        │─────────────────▶│   AudioPlayback   │─────────────▶│ CABLE sink (mic mix │  │
│  │ per sink; pre-roll,         │  played frames   │ WASAPI/PortAudio  │              │  + duck + limiter)  │  │
│  │ watermarks, underrun count  │                  │ crossfade, gain   │              │ MONITOR sink        │  │
│  └─────────────────────────────┘                  └───────────────────┘              └─────────────────────┘  │
│               ▲                                                                                               │
│               └── StreamMetrics (consumer side) ──── ack every N ms ──────────────────────────────────────────┘
```

### 4.2 Design principles

1. **One model, one synthesis stream.** The GPU invariant is enforced by
   `ModelGate`. Playback mixing is allowed; synthesis overlap is not.
2. **Capabilities, not model identity.** The scheduler never asks "is this
   Zonos?"; it asks `capabilities()`.
3. **Immutable audio.** A chunk, once pushed, is never modified or
   re-synthesized. Cancellation only removes the *unplayed* tail.
4. **Cooperative cancellation.** Backends check a token between chunks; the
   scheduler stops pulling; the buffer stops playing at a request boundary.
5. **The device owns the clock.** Synthesis is bursty; playback is driven by
   the PortAudio callback. Buffers absorb the difference.
6. **Never block the audio callback.** No base64, no model calls, no
   allocation-heavy work inside `read()`.
7. **Metrics at every boundary.** Timestamps are recorded where data crosses
   a component, not reconstructed later from logs.
8. **Numpy-only core.** Everything importable by the GUI must not import
   torch; model adapters are engine-only.

---

## 5. Component contracts

The package layout:

```
auraloom_stream/
  core/                  # numpy-only, importable by GUI and engine
    types.py             # StreamRequest, AudioChunk, enums, params
    backend.py           # TTSBackend protocol, BackendCapabilities, registry
    conditioning.py      # VoiceConditioningCache
    scheduler.py         # StreamingScheduler
    buffer.py            # AudioChunkBuffer
    playback.py          # AudioPlayback (sounddevice imported lazily)
    metrics.py           # StreamMetrics
    cancellation.py      # CancellationManager, CancelToken
    lifecycle.py         # ModelLifecycle
    transport.py         # IPC message schemas
  backends/              # ENGINE HOST ONLY (imports torch / model libs)
    zonos.py qwen.py xtts.py moss.py
```

This split is required by the existing build excludes
(`Documentation/ARCHITECTURE.md:35-36`).

### 5.1 `TTSBackend` (the only model-specific interface)

```python
# core/types.py
Sink = Literal["cable", "monitor"]

class StreamingMode(Enum):
    INCREMENTAL = "incremental"   # yields during decode
    CLAUSE      = "clause"        # yields per clause, generation per clause
    ONESHOT     = "oneshot"       # one full generation, sliced afterwards

@dataclass(frozen=True)
class ReferenceInput:
    path: str
    signature: tuple[str, int, int]      # abspath, size, mtime_ns
    text: str | None = None              # optional transcription
    lang: str | None = None

@dataclass(frozen=True)
class AudioChunk:
    pcm: np.ndarray                     # float32, mono, native_sample_rate
    sample_rate: int
    seq: int = 0
    seam: bool = False                  # true at a clause/request join
    final: bool = False
    synth_ms: int = 0

@dataclass(frozen=True)
class BackendCapabilities:
    streaming: StreamingMode
    native_sample_rate: int
    languages: tuple[str, ...]
    max_text_chars: int
    chunk_ms_range: tuple[int, int]
    hot_voice_swap: bool
    deterministic: bool
    thread_safe: bool                   # always False today; kept honest

class TTSBackend(Protocol):
    backend_id: str

    def capabilities(self) -> BackendCapabilities: ...
    def prepare_conditioning(self, ref: ReferenceInput) -> ConditioningArtifact: ...
    def load(self, cond: ConditioningArtifact, device: str = "cuda") -> None: ...
    def set_conditioning(self, cond: ConditioningArtifact) -> bool: ...
    def warmup(self, lang: str, token: CancelToken | None = None) -> bool: ...
    def stream(self, text: str, lang: str, params: SynthParams,
               token: CancelToken) -> Iterator[AudioChunk]: ...
    def synth(self, text: str, lang: str, params: SynthParams,
              token: CancelToken) -> np.ndarray: ...      # default: concat(stream)
    def supports(self, lang: str) -> bool: ...
    def stats(self) -> BackendStats: ...
    def unload(self) -> None: ...

class BackendRegistry:
    def register(self, backend_id: str, factory: Callable[[], TTSBackend]) -> None: ...
    def create(self, backend_id: str) -> TTSBackend: ...
    def ids(self) -> list[str]: ...
```

Contract rules:

- `stream()` MUST yield at least one chunk before the full text is decoded
  **if** `capabilities().streaming == INCREMENTAL`; otherwise the scheduler
  treats it as CLAUSE/ONESHOT and plans text accordingly.
- `stream()` MUST check `token` at least once per yielded chunk and raise
  `RequestCancelled` promptly.
- `prepare_conditioning()` MUST be pure with respect to the reference file
  (never write it; the Qwen `tts_ref/` adaptation stays inside the backend,
  `tools/tts_backends.py:18-19`).
- `ConditioningArtifact` is immutable and must not be mutated by `stream()`.
- `unload()` must release the model and empty CUDA cache (today:
  `TtsBackend.unload`, `tools/tts_backends.py:612-619`).

Relation to existing code: the current abstract class already defines
`load/stream/synth/set_reference/warmup/supports/stats/unload`
(`tools/tts_backends.py:514-624`) and the factory `create()`
(`tools/tts_backends.py:1452-1467`). The new protocol keeps those names where
possible, adds `capabilities()`, `prepare_conditioning()`,
`set_conditioning()` and the cancel token.

### 5.2 `VoiceConditioningCache`

```python
@dataclass(frozen=True)
class ConditioningArtifact:
    backend_id: str
    signature: tuple[str, int, int]
    payload: Any                       # opaque, model-specific, immutable
    reference_seconds: float
    size_bytes: int
    created_ts: float

@dataclass
class CacheStats:
    hits: int; misses: int; evictions: int; entries: int; bytes: int

class VoiceConditioningCache:
    def __init__(self, max_entries: int = 4, max_bytes: int = 512 * 1024 * 1024) -> None: ...
    def get(self, backend_id: str, ref: ReferenceInput) -> ConditioningArtifact | None: ...
    def put(self, art: ConditioningArtifact) -> None: ...
    def get_or_prepare(self, backend: TTSBackend, ref: ReferenceInput,
                      token: CancelToken) -> tuple[ConditioningArtifact, bool]: ...
    def invalidate(self, backend_id: str | None = None) -> None: ...
    def trim(self) -> None: ...
    def stats(self) -> CacheStats: ...
```

Semantics:

- Key: `(backend_id, signature)` where signature is
  `(abspath, size, mtime_ns)`. This mirrors the existing `_ref_sig`
  (`tools/tts_backends.py:502-507`) and closes the "same path, new file"
  hole.
- Invalidation: on `set_reference` (existing command, engine
  `set_reference` at `tools/live_translate.py:2927`), on model unload, and by
  LRU eviction.
- The cache stores *conditioning*, not user audio; the reference file remains
  the source of truth on disk. Eviction never touches the user's file.
- One artifact may be shared by outgoing and incoming requests because both
  use the same voice today (`_synthesize_incoming` docstring,
  `tools/live_translate.py:4486-4489`). When per-direction voices arrive, the
  key gains a `voice_profile` component.

Relation to existing code: today conditioning lives *inside* each backend
(`XTTS.gpt_latent/spk_emb`, `Qwen._prompt`, `Zonos._emb`) and is recomputed on
every reload. There is no cross-request cache. This component is **new**, but
its invalidation primitive (`_ref_sig`) and adapters (`prepare_reference`,
`tools/tts_backends.py:459-500`) already exist.

### 5.3 `StreamingScheduler`

```python
@dataclass(frozen=True)
class StreamRequest:
    request_id: str            # op_id or generated
    text: str
    lang: str
    sink: Sink
    priority: int              # 0 live-out, 1 live-in, 2 replay
    params: SynthParams
    seq: int = 0
    created_ts: float = 0.0

class StreamingScheduler:
    def __init__(self, registry: BackendRegistry, conditionings: VoiceConditioningCache,
                 buffers: dict[Sink, AudioChunkBuffer], cancels: CancellationManager,
                 metrics: StreamMetrics, lifecycle: ModelLifecycle,
                 gate: ModelGate, policy: ChunkPolicy) -> None: ...
    def submit(self, req: StreamRequest) -> CancelToken: ...
    def cancel(self, request_id: str, reason: CancelReason) -> bool: ...
    def cancel_sink(self, sink: Sink, reason: CancelReason) -> int: ...
    def ack(self, request_id: str, played_ms: int, buffered_ms: int) -> None: ...
    def flush(self, sink: Sink, reason: CancelReason) -> int: ...   # ms discarded
    def start(self) -> None: ...
    def stop(self, timeout: float = 5.0) -> None: ...
    def stats(self) -> SchedulerStats: ...
```

Responsibilities:

- **Admission:** bounded per-sink queues. Cable: 3 requests (matches
  `live_engine.py:1937-1945`); monitor: 8 (matches `incoming_tts.py:42`).
- **Priority:** `0 live-out > 1 live-in > 2 replay`. A waiting live-out
  request prevents a new live-in request from taking the model
  (`ModelGate` semantics already implemented by `_TtsGate`,
  `tools/live_translate.py:913-975`).
- **Selection:** pick the highest-priority request whose language is
  supported and whose conditioning is ready; start it only when the buffer has
  room (credit from `ack`).
- **Pull loop:** acquire gate → ensure lifecycle READY → conditioning
  (`get_or_prepare`) → `backend.stream(..., token)` → sanitize/resample →
  `buffer.push()` → metrics mark → check token/backpressure → repeat.
- **Lookahead window:** at most `max_lookahead_ms` (default 1500 ms) of
  unplayed audio per request. When the window is full, the scheduler stops
  pulling (generator suspension) instead of growing memory. It does not cancel,
  so no audio is regenerated when the consumer catches up.
- **Preemption:** checked at clause boundaries only (`seam=True`), so a model
  call is never interrupted mid-clause unless the token is cancelled.
- **Merge:** if the queue overflows and the two oldest queued requests share
  lang/voice/sink, concatenate their text (existing behavior for incoming,
  `tools/live_translate.py:4444-4455`) instead of dropping.

### 5.4 `AudioChunkBuffer`

```python
@dataclass
class ReadResult:
    frames: int
    silence_frames: int
    underrun: bool
    request_id: str

class AudioChunkBuffer:
    def __init__(self, sample_rate: int, max_seconds: float = 30.0,
                 start_threshold_ms: int = 150,
                 low_watermark_ms: int = 250) -> None: ...
    def push(self, chunk: AudioChunk, request_id: str) -> bool: ...
    def end_of_request(self, request_id: str) -> None: ...
    def read(self, frames: int, out: np.ndarray) -> ReadResult: ...  # callback-safe
    def clear(self, request_id: str | None = None) -> float: ...     # returns seconds discarded
    def pending_ms(self) -> float: ...
    def played_ms(self) -> int: ...
    def underruns(self) -> int: ...
    def state(self) -> BufferState: ...
```

Properties:

- Single producer (scheduler thread) / single consumer (PortAudio callback);
  a short lock around deque operations, no I/O, no resampling inside
  `read()`.
- Entries are `(request_id, sample_offset, pcm)`; `sample_offset` is global
  per request so `played_ms` is exact.
- `read()` never blocks: on starvation it fills silence, increments
  `underruns`, and records the request and missing frames.
- Cap: `max_seconds` (default 30, matching `STREAM_MAX_SEC`,
  `app/mic_bridge.py:24`). Overflow drops the oldest *unplayed* request and
  counts it (existing drop counters: `mic_bridge.py:482-483`,
  `live_engine.py:1940-1942`).
- Watermarks: `start_threshold_ms` before opening/starting playback;
  `low_watermark_ms` raises a metric that the scheduler uses to keep pulling.

Relation to existing code: the concept exists twice as bare deques
(`MicBridge._stream_q`, `mic_bridge.py:132-138,191-209`;
`LiveEngine._play_queue`, `live_engine.py:2063-2065,2129-2154`; incoming
`_incoming_q`, `live_engine.py:2707-2747`). None has watermarks, pre-roll or
underrun accounting. The abstraction is **new**; the consumers are **adapted**.

### 5.5 `AudioPlayback`

```python
class AudioPlayback:
    def __init__(self, device: int | None, buffer: AudioChunkBuffer,
                 gain: float = 1.0, crossfade_ms: int = 10) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
    def reopen(self, device: int | None) -> str: ...     # "" = ok, else reason
    def set_gain(self, gain: float) -> None: ...
    def set_duck(self, ducked: bool) -> None: ...
    @property
    def running(self) -> bool: ...
```

- Opens the device at the first supported rate, same candidate order as today
  (`PLAYBACK_RATES = (24000, 48000, 44100, 32000, 16000)`,
  `live_engine.py:2072`; `pick_sample_rate`, `mic_bridge.py:56-78`).
- Callback: `buffer.read()` → gain → crossfade/limiter → `outdata`.
  Pure numpy, bounded work.
- Device failure: `reopen()` mirrors `MicBridge.ensure_alive`
  (`mic_bridge.py:575-613`) but is explicit and returns a reason.
- Crossfade owns the tail: keeps the last `crossfade_ms` of the outgoing track.
- For the CABLE sink, the microphone mix and duck ramp stay where they are
  today (`MicBridge._mix_out`, `mic_bridge.py:169-229`, duck ramp
  215-220); the playback consumes the TTS part only. This keeps the change
  scoped to the streaming audio, not the routing policy.

### 5.6 `StreamMetrics`

```python
class MetricStage(Enum):
    ENQUEUED = "enqueued"; SCHEDULED = "scheduled"
    CONDITIONING = "conditioning"; FIRST_CHUNK = "first_chunk"
    FIRST_AUDIBLE = "first_audible"; SYNTH_DONE = "synth_done"
    PLAYED = "played"; FINISHED = "finished"

@dataclass
class RequestMetrics:
    request_id: str; op_id: str; seq: int; backend: str; lang: str; sink: str
    enqueued_ts: float = 0.0; scheduled_ts: float = 0.0
    conditioning_hit: bool = False; conditioning_ms: int = 0
    gate_wait_ms: int = 0; first_chunk_ms: int = 0; first_audible_ms: int = 0
    synth_ms: int = 0; audio_ms: int = 0
    buffered_ms: int = 0; played_ms: int = 0; underruns: int = 0
    cancelled_reason: str = ""; outcome: str = ""; finished_ts: float = 0.0

class StreamMetrics:
    def begin(self, req: StreamRequest) -> RequestMetrics: ...
    def mark(self, request_id: str, stage: MetricStage, **fields) -> None: ...
    def end(self, request_id: str, outcome: Outcome, reason: str = "") -> None: ...
    def recent(self, seconds: float = 300) -> list[RequestMetrics]: ...
    def snapshot(self) -> dict: ...
```

Rules:

- One record per request, monotonically timestamped with
  `time.perf_counter()` for durations and wall clock for correlation.
- Emitted over IPC as `stream_metrics` (aggregate) and appended to
  `workspace/logs/diagnostics.log` as one JSON line per request (privacy: no
  text, no audio, no voice embeddings).
- Existing fields are preserved: `phrase_timing` fields
  (`wait_ms, asr_ms, mt_ms, gate_ms, first_ms, tts_ms, total_ms`,
  `live_translate.py:4202-4211`; GUI handler
  `live_engine.py:2963-2984`).

### 5.7 `CancellationManager`

```python
class CancelReason(Enum):
    SUPERSEDED = "superseded"        # newer request for same sink
    STOPPED = "stopped"              # user pressed stop
    LANGUAGE_CHANGED = "language_changed"
    VOICE_CHANGED = "voice_changed"
    MODEL_SWITCHED = "model_switched"
    QUEUE_OVERFLOW = "queue_overflow"
    SHUTDOWN = "shutdown"
    TIMEOUT = "timeout"

class CancelToken:
    request_id: str
    def cancel(self, reason: CancelReason) -> None: ...
    @property
    def cancelled(self) -> bool: ...
    @property
    def reason(self) -> CancelReason | None: ...
    def raise_if_cancelled(self) -> None: ...

class CancellationManager:
    def new_session(self) -> CancelToken: ...
    def new_request(self, session: CancelToken, request_id: str) -> CancelToken: ...
    def cancel(self, request_id: str, reason: CancelReason) -> bool: ...
    def cancel_sink(self, sink: Sink, reason: CancelReason) -> int: ...
    def cancel_all(self, reason: CancelReason) -> int: ...
    def token(self, request_id: str) -> CancelToken | None: ...
```

Semantics:

- Hierarchy: session token → request tokens. A model switch or shutdown
  cancels the session, which cancels every request.
- Cancellation is cooperative and idempotent; the first reason wins.
- A request in `PLAYING` is not cut mid-sample: cancellation marks the
  boundary, the buffer discards only samples with `offset >= played_ms`, and
  playback fades out over `cancel_fade_ms` (default 25 ms) at the boundary.
- Metrics record `cancelled_reason`, `played_ms`, `wasted_ms`
  (`synth_ms` audio produced but never played).
- Cancellation is *not* an error: the outcome is `CANCELLED`, and the UI gets
  `done(cancelled=True)` rather than `tts_error`.

Relation to existing code: `Engine.gen` with guards
(`live_translate.py:1097,1433-1436,3774-3783,4516-4538`), the GUI
`_incoming_floor` (`live_engine.py:2768-2781,3027-3043`) and the
`_tts_seq` attempt guard (`live_translate.py:1008,2776-2790`) are the
primitive ancestors. They are integers compared in several places; the new
component centralizes them into tokens with reasons and played offsets.

### 5.8 `ModelLifecycle`

```python
class LifecycleState(Enum):
    UNLOADED = "UNLOADED"; LOADING = "LOADING"; WARMING = "WARMING"
    READY = "READY"; SWITCHING = "SWITCHING"; UNLOADING = "UNLOADING"
    ERROR = "ERROR"; MODEL_MISSING = "MODEL_MISSING"

class ModelLifecycle:
    def __init__(self, registry: BackendRegistry, conditionings: VoiceConditioningCache,
                 gate: ModelGate, metrics: StreamMetrics) -> None: ...
    def select(self, backend_id: str) -> bool: ...          # async switch request
    def ensure_ready(self, backend_id: str, timeout: float | None = None) -> TTSBackend: ...
    def unload(self) -> None: ...
    def state(self) -> LifecycleState: ...
    def last_error(self) -> str: ...
```

Rules:

- Exactly one backend instance; `select()` while READY = unload old
  (`gc` + `empty_cache`) then load new, under the gate, with an attempt
  generation so a stale load cannot publish READY
  (today: `switch_tts`, `_tts_attempt_stale`, `_discard_tts_attempt`,
  `live_translate.py:2805-2874,2776-2803`).
- `READY` only after a successful warmup that produced audio
  (`_warmup_tts`, `live_translate.py:2876-2925`; TTS_ENGINES.md:113-120).
- Missing weights → `MODEL_MISSING`, engine stays alive, ASR/MT keep working
  (`live_translate.py:2819-2838`; TTS_ENGINES.md:117-120).
- `unload()` mirrors `Engine.unload_models`
  (`live_translate.py:2235-2285`) and also invalidates the conditioning cache
  for that backend.

### 5.9 `StreamTransport` (IPC, additive)

Existing protocol is v3 (`live_client.py:35`), JSON-lines over pipes
(`live_client.py:148-155,247-261`). New messages, all optional:

Engine → app:

```json
{"event":"stream_start","request_id":"...","op_id":"...","seq":1,
 "backend":"zonos3-mini","sample_rate":24000,"cond_hit":true,"cond_ms":12}
{"event":"chunk","request_id":"...","op_id":"...","seq":1,
 "pcm":"<base64 int16>","offset_ms":0,"seam":false}
{"event":"stream_end","request_id":"...","outcome":"done",
 "first_chunk_ms":1200,"synth_ms":3400,"audio_ms":3200}
{"event":"stream_metrics","requests":[ ... ]}
```

App → engine:

```json
{"cmd":"ack","request_id":"...","played_ms":1500,"buffered_ms":900}
{"cmd":"cancel","request_id":"...","reason":"superseded"}
{"cmd":"flush","sink":"cable","reason":"stopped"}
```

Backward compatibility: old clients ignore unknown events and fields; the
existing `chunk`/`done`/`incoming_chunk`/`incoming_done` shapes remain valid
(`Documentation/ARCHITECTURE.md:154-155`).

Flow control: `ack` every ~200 ms or every 500 ms of audio, whichever first.
The scheduler uses `buffered_ms` as credit; no ack for > 3 s pauses pulling
(conservative default) and marks a metric.

---

## 6. Request sequences

### 6.1 Normal outgoing request (live speech)

```
App                     Transport        Scheduler            Lifecycle/Gate      Backend          Buffer/Playback
 | speak(text,seq,op)       |                 |                      |                 |                  |
 |------------------------>| submit(req)     |                      |                 |                  |
 |                         |---------------->| enqueue P0 cable     |                 |                  |
 |                         |                 | pick highest         |                 |                  |
 |                         |                 | ensure_ready -------------> READY?      |                  |
 |                         |                 | cond.get_or_prepare --------------------> prepare()       |
 |                         |                 | acquire gate (P0) --------->|            |                  |
 |                         |                 | stream(text, token) ------------------->| first chunk      |
 |                         |                 |<-------------------------- AudioChunk --|                  |
 |                         |                 | resample/sanitize    |                 |                  |
 |                         |                 | push -------------------------------->| buffer (150 ms)  |
 |                         |                 | mark(FIRST_CHUNK)    |                 |                  |
 |                         |                 |                      |                 | read() -> device |
 |                         |                 | ack(played_ms) <-------------------------------------|
 |                         |                 | (credit available)   |                 |                  |
 |                         |                 | pull next chunk ...  |                 |                  |
 |                         |                 | stream end; end_of_request() ----------> EOS marker      |
 |                         |                 | release gate         |                 | played == audio  |
 |<--- stream_end(chunk/...)                |                      |                 |                  |
```

Important: the IPC loop only enqueues. Synthesis runs on scheduler worker
threads, so the next command is read immediately. This fixes the measured
3.5–5.0 s stdin blocking (LATENCY doc §5, §6.5).

### 6.2 Incoming translation / replay

Same path with `sink=monitor`, `priority=1` (replay = 2). The scheduler never
lets a queued live-out request wait behind a new incoming one (`ModelGate`
priority), and the monitor buffer is independent of the cable buffer so
headphone audio can keep playing while the next cable phrase is synthesized.

### 6.3 Cancellation (supersede)

```
new speak(B) arrives while A is PLAYING
  └─ scheduler.cancel(A, SUPERSEDED)
       ├─ token.cancel → backend generator raises at next chunk
       ├─ buffer: keep A[0:played_ms], discard A[played_ms:]
       ├─ playback: fade out 25 ms at boundary, fade in B
       └─ metrics: A outcome=CANCELLED, played_ms, wasted_ms
```

If A is still QUEUED (never synthesized), it is removed with
`wasted_ms = 0`. If A is SYNTHESIZING but has yielded 800 ms of unplayed
audio, at most the lookahead window (≤1500 ms) is wasted, never the whole
phrase.

### 6.4 Model switch

```
set_tts(new) → lifecycle.select(new)
  ├─ cancellation.cancel_all(MODEL_SWITCHED)       (stops pulling old model)
  ├─ gate.acquire(P0)                              (waits for current clause, not queue)
  ├─ old.unload() → gc → empty_cache
  ├─ conditionings.invalidate(old_backend)
  ├─ new = registry.create(new); load(cond); warmup()
  └─ state READY (or ERROR / MODEL_MISSING)
```

Stale load attempt completion is discarded by attempt generation
(`_tts_attempt_stale` behavior preserved).

### 6.5 Backend failure mid-stream

```
backend raises after N chunks
  ├─ buffer keeps the N chunks (they are valid audio)
  ├─ request outcome = PARTIAL_FAILED, event tts_error + done(failed=True)
  ├─ gate released; scheduler continues with next request
  └─ engine stays alive (operation_error pattern, live_client.py:371-375)
```

---

## 7. State machines

### 7.1 Model lifecycle

```
UNLOADED ──select──▶ LOADING ──loaded──▶ WARMING ──warmup ok──▶ READY
   ▲                    │                   │                     │
   │                    │ error             │ error               │ select(other)
   │                    ▼                   ▼                     ▼
   │                  ERROR ◀───────────────┘                 SWITCHING
   │                    │ retry select                             │
   │                    └────────────▶ LOADING                    │
   └──────────── unload ◀──────── UNLOADING ◀──────────────────────┘
READY ──no weights──▶ MODEL_MISSING ──install + select──▶ LOADING
```

Invariants:

- At most one backend instance exists (`self.tts_backend` semantics today).
- `READY` implies a successful warmup with real audio
  (`live_translate.py:2876-2925`).
- `MODEL_MISSING` is not `ERROR`: ASR/MT keep working
  (`live_translate.py:2819-2838`).

### 7.2 Request

```
QUEUED ──admit──▶ CONDITIONING ──ready──▶ SYNTHESIZING ──EOS──▶ BUFFERED
   │                  │                        │                   │
   │ cancel           │ cancel                 │ cancel            │ playback
   ▼                  ▼                        ▼                   ▼
CANCELLED         CANCELLED                CANCELLED            PLAYING
                                               │                   │
                                               │ error             │ EOS + played
                                               ▼                   ▼
                                         FAILED / PARTIAL_FAILED  DRAINING ──▶ DONE
                                                                        │
                                                                        └─ flush ──▶ STOPPED
```

Rules:

- `QUEUED → CONDITIONING` only when the gate is held and lifecycle is READY.
- `SYNTHESIZING → CANCELLED` keeps any already-pushed audio; buffer decides
  what is played based on `played_ms`.
- `PARTIAL_FAILED` is distinct from `FAILED`: some audio was delivered.
- `DONE` requires `played_ms == audio_ms` (or explicit flush).

### 7.3 Buffer

```
EMPTY ──push──▶ PREROLL ──start_threshold──▶ HEALTHY ──pending<low──▶ LOW
                   ▲                             │                     │
                   │                             │ pending==0         │
                   └────────── U N D E R R U N ◀─┴─────────────────────┘
                                     │
                                     └── push ──▶ HEALTHY (crossfade in)
```

---

## 8. Error handling

| Error | Detected by | Request outcome | Engine outcome | Event | Metric |
|---|---|---|---|---|---|
| Backend not loaded | `stream()` raises `BackendNotReady` | `FAILED` | alive | `tts_error` + `done(failed)` | `error=not_ready` |
| Unsupported language | `capabilities().languages` check before scheduling | `FAILED` | alive | `tts_error` | `error=lang` |
| OOM during load | `ModelLifecycle.load` | n/a | `ERROR`, ASR/MT alive | `tts_state ERROR` | `vram_mb` |
| OOM during synthesis | exception from `stream()` | `PARTIAL_FAILED` if chunks else `FAILED` | alive; model may need reload | `tts_error` | `error=oom` |
| Empty stream (no audio) | scheduler saw 0 chunks | `FAILED` | alive | `tts_error` + `done` | `audio_ms=0` |
| Invalid audio (NaN/inf, wrong dtype) | buffer ingress sanitizer | continues | alive | warning once | `sanitized_chunks` |
| Playback device lost | `AudioPlayback.reopen()` | n/a | playback reopens at another rate | log line | `device_reopens` |
| Buffer overflow | `push()` over cap | oldest unplayed dropped | alive | log line | `dropped_ms` |
| Ack timeout (3 s) | scheduler credit wait | pauses pulling | alive | log line | `flow_stall_ms` |
| Backend hang (no chunk > `stall_s`) | watchdog | `CANCELLED` + `FAILED` | gate released | `tts_error` | `stall_ms` |
| Cancellation | token | `CANCELLED` (not error) | alive | `done(cancelled=True)` | `reason`, `played_ms` |

Rules inherited from the repo:

- A phrase error must not put the UI into `ERROR`/`STOPPED`; the process and
  models stay alive (`Documentation/ARCHITECTURE.md:140-147`,
  `live_client.py:371-375`).
- `AUDIO_OUTPUT` is `SUCCESS` only after playback actually started, not when
  a chunk was queued (`live_engine.py:2019-2025`).
- Never claim a test ran if it did not (`AGENTS.md:47-50`).

Exception types in `auraloom_stream.core.errors`:
`StreamError`, `BackendNotReady`, `UnsupportedLanguage`, `BackendOOM`,
`InvalidAudio`, `RequestCancelled`, `PlaybackDeviceError`, `Timeout`.

---

## 9. Caching strategy

### 9.1 Level 1: voice conditioning (primary)

- Key: `(backend_id, abspath, size, mtime_ns)` + optional `reference_text`
  hash for Qwen's exact-clone mode (`read_reference_text`,
  `tools/tts_backends.py:438-456`).
- Value: `ConditioningArtifact` (opaque; e.g. XTTS `gpt_latent`+`spk_emb`,
  Qwen prompt, Zonos speaker embedding).
- Capacity: 4 entries / 512 MB default, LRU; artifacts report
  `size_bytes` (`vram_mb` for GPU tensors) so eviction can free CUDA memory.
- Invalidation: reference change, backend unload, model switch.
- Benefit: switching voices or reloading a backend does not recompute the
  speaker encoder; outgoing and incoming share one artifact.

### 9.2 Level 2: phrase audio cache (opt-in)

- Key: `(backend_id, voice_signature, lang, params_hash, normalized_text)`.
- Value: PCM float32 + sample rate, bounded by seconds (default 120 s).
- Enabled for short, repeated UI phrases and explicit replay only; **off for
  live speech** by default to avoid memory growth and stale-voice playback.
- Precedent: the MT text cache `_text_cache` (512 entries,
  `live_translate.py:1035-1039`).

### 9.3 Level 3: clause plan cache

- `text_hash → list[clause]` for the splitter (`_split_tts_chunks`,
  `tts_backends.py:362-414`). Tiny, bounded, CPU-only.

### 9.4 Level 4: warm model

- The loaded backend is itself a cache: keeping it READY avoids 7.6–10.4 s
  load + 2.6–12.6 s warmup (LATENCY doc §5). Lifecycle only switches on
  explicit user action.

### 9.5 What is never cached

- Microphone audio, peer audio, translated text beyond the existing MT cache.
- The user's `reference.wav` content is not copied into a new user-visible
  file; the cache holds derived conditioning only.

---

## 10. Streaming playback strategy

### 10.1 Buffering and pre-roll

- Device block is 1024 frames (`BLOCK`, `mic_bridge.py:16`) ≈ 21 ms at
  48 kHz. The callback asks for exactly one block.
- Playback starts only when `pending_ms >= start_threshold_ms` (default
  150 ms) or the request has ended. This trades up to 150 ms of first-audio
  latency for a much lower underrun probability; the threshold is a metric
  and a setting, not a constant buried in code.
- `max_lookahead_ms` (1500) bounds the producer; `max_seconds` (30) bounds
  the buffer.

### 10.2 Underrun protection

1. Never block the callback; fill silence and count (`underruns`,
   `silence_frames`) instead of the silent zero-fill done today
   (`mic_bridge.py:173-176`, `live_engine.py:2134-2149`).
2. Low watermark raises a metric; the scheduler keeps pulling.
3. Pre-roll before start and after an underrun (recover with a 5 ms fade).
4. Device reopen at the next supported rate when the stream dies
   (`ensure_alive` pattern, `mic_bridge.py:575-613`).
5. Because synthesis runs in a separate thread and the engine uses a
   lookahead window, a slow model causes a *late* chunk, not a blocked
   callback.

No design can prevent underrun if the backend stalls longer than the buffer
content; the engine's guarantee is bounded latency and honest counters.

### 10.2.1 Why the current design underruns invisibly

`MicBridge._mix_out` pads a short/empty mic block with zeros and leaves the
stream part at zero when `_stream_q` is empty (`mic_bridge.py:171-178,
194-209`). `LiveEngine._play_callback` does the same
(`live_engine.py:2133-2149`). Nothing counts the gap, so "translation
stuttered" is not distinguishable from "translation was silent". The buffer
fixes this by construction.

### 10.3 Crossfade rules

| Boundary | Fade | Rationale |
|---|---|---|
| Chunk join inside a request, backend `seam=False` | none | continuous PCM; any fade would eat speech |
| Clause seam, backend `seam=True` | 5 ms equal-power | Zonos clauses are independent generations; avoids clicks |
| Request → request (queue) | 10 ms equal-power | new phrase starts after old tail |
| Cancellation / flush | 25 ms fade-out | user pressed stop; no click |
| Underrun recovery | 5 ms fade-in | silence → audio without a step |
| Ducking (mic) | existing 80/250 ms ramp | `mic_bridge.py:215-220`; policy unchanged |

Equal-power: `out = a*cos(πt/2) + b*sin(πt/2)`.

### 10.4 Chunk-size control

Four independent knobs, each owned by one layer:

| Layer | Knob | Default | Effect |
|---|---|---|---|
| Backend | native chunk (capability `chunk_ms_range`) | model-specific | granularity of true streaming |
| Scheduler | `max_clause_words` | 8 (matches `_split_tts_chunks`, `tts_backends.py:379`) | how early the first clause starts for CLAUSE backends |
| Buffer ingress | `max_chunk_ms` | 40 ms | splits large chunks for the callback; no audio change |
| Device | `blocksize` | 1024 frames | callback period; fixed by PortAudio |

Mode mapping (existing modes, `live_translate.py:1455-1495`):

| Mode | Clause words | Buffer target | Start threshold |
|---|---|---|---|
| Fast | 6 | 300 ms | 100 ms |
| Balanced | 8 | 500 ms | 150 ms |
| Quality | 10 | 800 ms | 250 ms |
| Manual | user | user | user |

The rule: smaller chunks reduce first-audio latency but increase IPC and
callback overhead. The defaults above keep IPC under ~25 messages/s at
24 kHz with 40 ms chunks.

### 10.5 Clock drift

The backend produces at `native_sample_rate`; the device consumes at its own
rate. Resample once at buffer ingress to the device rate. Track
`produced_samples - played_samples - buffered_samples`; if the buffer trends
to empty or full over > 5 s, adjust with one dropped/duplicated crossfaded
frame per N samples. This is a slow correction, never a per-chunk resample of
already-correct audio.

### 10.6 Ducking and routing integration

`AudioPlayback.pending_ms()` and `playing` feed `_duck_reasons`
(`live_engine.py:2202-2223`) so the mic is released exactly when the last
sample played, not when the last chunk arrived. Routing policy is unchanged:
outgoing → CABLE (+ monitor duplicate), incoming → monitor only
(`push_incoming_pcm`, `mic_bridge.py:490-513`).

---

## 11. Queue management and overlap protection

### 11.1 Queues

| Queue | Cap | Overflow policy | Evidence |
|---|---|---|---|
| Cable requests (live-out) | 3 | drop oldest QUEUED, never PLAYING | `live_engine.py:1937-1945` |
| Monitor requests (incoming/replay) | 8 | drop oldest, or merge same lang/voice | `incoming_tts.py:42`; `live_translate.py:4444-4455` |
| Peer ASR queue | 8 | drop partials first | `live_translate.py:1045`; ARCHITECTURE §3.2 |
| Buffer per sink | 30 s | drop oldest unplayed | `mic_bridge.py:24` |

### 11.2 Overlap protection (three layers)

1. **Model:** `ModelGate` admits one `stream()` at a time per backend
   (`_TtsGate`, `live_translate.py:913-975,1013`).
2. **Sink:** one active playback track per sink; a new request either queues
   or crossfades in after the old one's boundary. Two TTS voices never mix
   within one sink.
3. **Echo:** `last_spoken` remains the acoustic-loop guard
   (`live_translate.py:1111,4339-4340,4512-4514`); incoming audio never enters
   the CABLE buffer (`mic_bridge.py:490-513`).

Intentional overlap: cable (translation) and monitor (incoming) are different
sinks and may play simultaneously; they are serialized only at synthesis.

### 11.3 Priority and preemption

- `LIVE_OUT(0) > LIVE_IN(1) > REPLAY(2)`.
- Preemption is checked at clause boundaries; a running clause completes (or
  is cancelled if the reason is `STOPPED`/`MODEL_SWITCHED`).
- The gate is priority-aware, so waiting incoming phrases cannot starve a new
  outgoing phrase (already implemented by `_TtsGate`).

---

## 12. Cancellation semantics

Reasons and what each can cancel:

| Reason | Trigger | Queued | Synthesizing | Playing |
|---|---|---|---|---|
| `SUPERSEDED` | newer same-sink request | remove | stop after clause | fade at boundary |
| `STOPPED` | user stop | remove all | immediate token cancel | fade 25 ms, flush |
| `LANGUAGE_CHANGED` | `lang` command | remove | stop after clause | keep (already in target lang?) → policy: flush |
| `VOICE_CHANGED` | `reference`/profile | remove | stop after clause | flush |
| `MODEL_SWITCHED` | `set_tts` | remove all | immediate | flush |
| `QUEUE_OVERFLOW` | cap exceeded | drop oldest | no | no |
| `SHUTDOWN` | `quit`/`stop()` | remove all | immediate | flush |

Guarantees:

- Played samples are never "unplayed" or regenerated.
- At most `max_lookahead_ms` of synthesized audio is wasted per cancelled request.
- Every cancellation emits exactly one terminal event (`done` with
  `cancelled=True`), so the UI never waits forever.

---

## 13. Metrics

Per request timeline (all relative to `enqueued_ts`):

```
enqueued ─ scheduled ─ gate_acquired ─ conditioning ─ first_chunk ─ first_audible
         ─ synth_done ─ buffered ─ played ─ finished
```

Fields: `request_id, op_id, seq, backend, lang, sink, priority,
conditioning_hit, conditioning_ms, gate_wait_ms, first_chunk_ms,
first_audible_ms, synth_ms, audio_ms, buffered_ms, played_ms, underruns,
dropped_ms, cancelled_reason, wasted_ms, outcome`.

Aggregates in `stats`: per backend `load_ms, warmup_ms, first_chunk_p50/p95,
rtf`, cache `hits/misses/evictions`, buffers `pending_ms, underruns`,
queues `depth, dropped`, cancellation `by_reason`.

Storage: `workspace/logs/diagnostics.log` (JSON lines, no text/audio) and the
existing GUI diagnostics ring buffer
(`Documentation/ARCHITECTURE.md:136-155`). The `diagnostics.log` privacy rule
stays: events, durations, sizes, levels only.

---

## 14. Expected bottlenecks

Ranked by expected impact, with the evidence that predicts them:

1. **Backend first-chunk latency (dominant).** Zonos 2326–5386 ms median
   4855, 21 182 ms in a live log; ~1–3 s is the technical floor without a
   truly streaming decoder (LATENCY doc §5, §12). The engine can only remove
   everything around it.
2. **Non-streaming backends.** Qwen 0.1.1 generates the whole phrase before
   the first byte (`tts_backends.py:914-930`); MOSS first frame 3.3 s
   (LATENCY doc §16.1). Clause planning is the only mitigation.
3. **Single-model serialization.** Outgoing and incoming share one model
   (`live_translate.py:913-975,1013`). Priority helps ordering, not
   throughput.
4. **Sequential IPC loop.** `translate`/`speak` execute inline in the command
   loop (`live_translate.py:4834,4695`); the next stdin write was measured
   blocked for 3.5–5.0 s (LATENCY doc §5, §6.5). Moving synthesis to worker
   threads is the single biggest architectural win after the model itself.
5. **IPC payload cost.** base64 + JSON of int16 PCM
   (`live_client.py:559-589`; `live_translate.py:4187-4200`) costs CPU and
   pipe bandwidth; large frames can block stdin (LATENCY doc §5).
6. **GUI poll latency.** 100 ms idle / 15 ms busy (`live_engine.py:65-66`,
   `_retune_poll` 3566); measured 0–100 ms before, ≤15 ms after
   (LATENCY doc §7.4). A push-based read is possible later; not required.
7. **Playback device negotiation.** First open 124–153 ms, then 17–40 ms to
   CABLE Output (LATENCY doc §5); rate fallbacks
   (`live_engine.py:2072`; `mic_bridge.py:56-78`) cost retries.
8. **Resampling.** Linear interpolation is repeated at several boundaries
   (`live_engine.py:1994-2005`; `mic_bridge.py:540-552`;
   `tts_backends.py:329-353`). Consolidating to one ingress resampler saves
   CPU and avoids compounding interpolation error.
9. **GIL and CPU contention with the audio callback.** The callback copies
   chunks under a lock (`mic_bridge.py:169-229`); at ~21 ms per block there
   is little headroom if a Python-level TTS loop holds the GIL. Backends that
   run heavy Python loops (e.g. the pre-optimization Zonos MoE,
   LATENCY doc §7.1) are the risk.
10. **Model load/switch cost.** 7.6–10.4 s load + 2.6–12.6 s warmup
    (LATENCY doc §5). Lifecycle must avoid unnecessary switches and keep the
    warm model.
11. **Memory.** 30 s float32 mono at 48 kHz ≈ 5.6 MB per sink (comment at
    `mic_bridge.py:23`), plus conditioning artifacts on GPU. Budgets are
    explicit in the cache and buffer defaults.

---

## 15. Mapping onto existing code: reused, adapted, new

| New component | Existing code that already does part of it | Status | What changes |
|---|---|---|---|
| `TTSBackend` protocol | `TtsBackend` (`tts_backends.py:514-624`), `create()` (`1452-1467`), `ENGINE_SPECS` (`67`) | **Adapted** | add `capabilities()`, `prepare_conditioning()`, `set_conditioning()`, cancel token; keep `load/stream/synth/supports/stats/unload` |
| `BackendRegistry` | `create()` factory (`tts_backends.py:1452-1467`) | **Adapted** | registry wrapper; no app-visible model names |
| `VoiceConditioningCache` | backend fields `gpt_latent/spk_emb` (`live_translate.py:1009-1010`), `_prompt` (`tts_backends.py:765`), `_emb` (`tts_backends.py:1102`), `_ref_sig` (`502-507`), `prepare_reference` (`459-500`), `set_reference` (`live_translate.py:2927`) | **New** | cross-request LRU over existing producers; invalidation by signature |
| `StreamingScheduler` | `_incoming_jobs` + `_incoming_worker` (`live_translate.py:1053-1059,4421-4478`); GUI `_pump_queue` (`live_engine.py:1921-1965`) | **New** | priority queues, credit window, preemption, merge |
| `ModelGate` | `_TtsGate`/`_TtsHold` (`live_translate.py:897-975,1013`) | **Reused (renamed)** | keep priority condition variable; expose wait metrics |
| `AudioChunkBuffer` | `MicBridge._stream_q` (`mic_bridge.py:132-138,191-209`), `_mon_q` (`136-138,365-383`); `LiveEngine._play_queue` (`2063-2065,2129-2154`); `_incoming_q` (`2707-2747`) | **New abstraction / adapted consumers** | add pre-roll, watermarks, underrun counters, played offsets |
| `AudioPlayback` | `MicBridge` streams (`mic_bridge.py:232-275,343-353`), `ensure_alive` (`575-613`); `LiveEngine._ensure_playback`/`_drain_play` (`2074-2179`), incoming playback (`2711-2766`), `PLAYBACK_RATES` (`2072`) | **Adapted / consolidated** | one implementation for both sinks; crossfade; explicit reopen |
| `StreamMetrics` | `_log_phrase` (`live_translate.py:4202-4211`), `phrase_timing` GUI handler (`live_engine.py:2963-2984`), `_apply_metrics` (`3402-3427`), `stats()` (`live_translate.py:1397-1421`), `TtsBackend.stats()` (`tts_backends.py:547-571`) | **New type over existing emissions** | one per-request record; keep existing fields |
| `CancellationManager` | `Engine.gen` + `_bump_gen` (`live_translate.py:1097,1433-1436`), guards (`3774-3783`, `4516-4538`), `_tts_seq` (`1008,2776-2790`), GUI `_incoming_floor` (`live_engine.py:2768-2781,3027-3043`), `_clear_play` (`2187-2197`), `_clear_incoming` (`2768-2781`) | **Adapted** | integers → tokens with reasons, hierarchy, played-offset accounting |
| `ModelLifecycle` | `switch_tts` (`live_translate.py:2805-2874`), `_load_tts_backend` (`2679-2774`), `_warmup_tts` (`2876-2925`), `unload_models` (`2235-2285`), states (`TTS_ENGINES.md:113-114`) | **Adapted** | explicit FSM, attempt generation, cache invalidation |
| `StreamTransport` | `LiveTranslator._send/poll` (`live_client.py:247-377`), protocol v3 (`35`), process generation (`62,174-175,271-273`) | **Adapted (additive)** | `ack`/`cancel`/`flush` + `stream_start`/`stream_end`/`stream_metrics` |
| Resampler stage | `_resample` (`live_engine.py:1994-2005`; `mic_bridge.py:540-552`; `tts_backends.py:329-353`) | **Adapted** | one ingress resampler per buffer |
| Clause planner | `_split_tts_chunks` (`tts_backends.py:362-414`) | **Reused** | driven by capability, not hardcoded in Zonos |
| Reference adaptation | `prepare_reference`, `read_reference_text` (`tts_backends.py:438-500`) | **Reused** | called by the cache/backend, original untouched |
| Incoming TTS queue | `IncomingTTSProvider` (`incoming_tts.py:27-115`, cap 8 at `42`) | **Adapted** | becomes monitor-sink requests in the scheduler |
| Engine process control | `LiveTranslator.start/stop` (`live_client.py:81-194,591-634`), `_proc_gen` | **Reused** | unchanged transport lifecycle |

### 15.1 Per-file summary

- **`tools/tts_backends.py`** (model layer): keep the file and all four
  backends; the base class becomes the protocol implementation; add
  capabilities and conditioning production. No app code imports it.
- **`tools/live_translate.py`** (engine host): the `Engine` class keeps
  ASR/MT/model-manager responsibilities; TTS streaming moves behind
  `StreamingScheduler`. `_TtsGate`, `gen`, `_tts_seq`, `switch_tts`,
  `_warmup_tts` are the seeds of the new components. The IPC loop stops
  executing `speak` inline.
- **`app/live_client.py`** (transport): mostly reused; add message types and
  an `ack` sender. `poll()` stays the demux point.
- **`app/qtapp/live_engine.py`** (app host): `_emit_audio`, `_ensure_playback`,
  `_play_callback`, `_drain_play`, `_clear_play`, and the incoming twins are
  replaced by `AudioPlayback` + `AudioChunkBuffer`; queue and duck logic stay.
- **`app/mic_bridge.py`** (device layer): keep mic capture, duck ramp, mixing
  and limiter; replace the TTS deques with buffer-backed producers.
- **`app/incoming_tts.py`** (queue): keep the public provider shape; it
  submits to the scheduler instead of owning its own queue.

---

## 16. Migration path (phased, each phase shippable)

1. **Instrument first.** Add underrun counters and per-request metrics to the
   existing deques and playback (no behavior change). Evidence before design.
2. **Extract `AudioChunkBuffer` + `AudioPlayback`** for the cable sink,
   preserving `MicBridge` mixing; then the monitor sink. Remove the duplicate
   direct-playback path.
3. **Add cancel tokens** wrapping `Engine.gen`/`_tts_seq`/`_incoming_floor`;
   keep integer generation as the internal implementation at first.
4. **Move `speak`/`incoming_speak` synthesis off the IPC loop** into the
   scheduler worker; add the credit window and `ack`.
5. **Add `VoiceConditioningCache`** in front of backend load/reference
   changes.
6. **Promote `ModelLifecycle`** to an explicit FSM with attempt generation.
7. **Backend capability audit**: mark each existing backend
   INCREMENTAL/CLAUSE/ONESHOT honestly (`zonos=CLAUSE`, `qwen=ONESHOT`,
   `xtts=INCREMENTAL`, `moss=INCREMENTAL` per measurement, subject to
   verification).

Each phase keeps the old event shapes so the GUI and the packaged EXE stay
compatible (`PROTOCOL_VERSION` bump only when a field is removed, never for
additive changes).

---

## 17. Risks, open questions, and what is NOT verified

### 17.1 Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Suspending a backend generator to run another request keeps GPU activations alive | VRAM pressure | preempt only at clause boundaries; measure `vram_mb` before/after suspension |
| Conditioned artifacts are model objects that may hold CUDA tensors | cache eviction must free VRAM correctly | artifact owns a `release()`; eviction runs under the gate |
| Crossfades at seams can be audible | quality | 5 ms default; listening test required before enabling at clause seams |
| Base64 IPC at 40 ms chunks | CPU/pipe | measure msgs/s; coalesce chunks up to 40 ms before emit |
| WASAPI device reopen under load | audio drop | reuse `ensure_alive` retry policy (3 s backoff, `mic_bridge.py:575-613`) |
| GUI thread doing base64 decode + resample | poll jitter | move decode to the reader thread; buffer ingress resamples |
| Two hosts make metrics span processes | harder debugging | shared `request_id`/`op_id`; clocks correlated in `stream_metrics` |

### 17.2 Open questions

- Can any backend actually be suspended mid-clause without losing model state?
  (UNVERIFIED; needs a per-backend probe.)
- Does the conditioning artifact survive a backend reload (serialize to CPU),
  or must it be recomputed? (UNVERIFIED per backend.)
- What is the real underrun rate today? (Not measured; no counters exist.)
- Is 150 ms pre-roll the right trade-off on the owner's machine? (Needs
  measurement on the CABLE device.)

### 17.3 Explicitly not verified in this document

- No code was run, no models were loaded, no audio was listened to.
- No latency numbers were re-measured; all figures are from the repository's
  audit documents cited inline.
- The proposed interfaces are a design, not a compiled contract.
- Crossfade audibility, generator suspension safety, and cache VRAM behavior
  are UNVERIFIED and need prototype measurements.

---

## 18. Reference index (file:line)

- Backend contract: `tools/tts_backends.py:514-624`; factory `1452-1467`;
  specs `67-236`; sample rate `56`.
- Zonos stream: `tools/tts_backends.py:1144-1177`; clause splitter
  `362-414`; lead-silence trim `1038-1051`.
- Qwen stream / non-streaming fallback: `tools/tts_backends.py:871-933`
  (`914-930`).
- XTTS stream: `tools/tts_backends.py:721-741`.
- MOSS worker: `tools/tts_backends.py:1237-1445`.
- Reference preparation and signature: `tools/tts_backends.py:438-507`.
- TTS gate: `tools/live_translate.py:897-975`; assignment `1013`.
- Generation guards: `tools/live_translate.py:1097,1433-1436,3774-3783,
  4516-4538`.
- TTS attempt staleness: `tools/live_translate.py:1008,2776-2803`.
- Model switch/warmup/unload: `tools/live_translate.py:2805-2925,
  2235-2285`.
- Chunk emitters: `tools/live_translate.py:4187-4231`.
- Streaming speak: `tools/live_translate.py:4268-4419`.
- Incoming pipeline: `tools/live_translate.py:4421-4567`.
- IPC loop and inline commands: `tools/live_translate.py:4646-4872`
  (`4695-4697`, `4834-4843`, `4844-4849`).
- Transport: `app/live_client.py:38-634` (`_send` 247-261, `poll` 264-377,
  `stop` 591-634, protocol 35).
- Playback (outgoing): `app/qtapp/live_engine.py:2027-2197`.
- Playback (incoming): `app/qtapp/live_engine.py:2675-2781`.
- Chunk routing and guards: `app/qtapp/live_engine.py:2985-3046`.
- Ducking: `app/qtapp/live_engine.py:2202-2248`.
- Bridge: `app/mic_bridge.py:81-624` (`_mix_out` 169-229, `push_pcm`
  451-488, `push_incoming_pcm` 490-513, `ensure_alive` 575-613).
- Incoming provider: `app/incoming_tts.py:27-115`.
- Latency evidence: `Documentation/AUDIT/LATENCY_DIAGNOSIS_RC513_2026-12-07.md`
  §5–§7, §12, §16.
- Engine states: `Documentation/ARCHITECTURE.md:157-173`.
- TTS states and contract: `Documentation/TTS_ENGINES.md:61-120`.

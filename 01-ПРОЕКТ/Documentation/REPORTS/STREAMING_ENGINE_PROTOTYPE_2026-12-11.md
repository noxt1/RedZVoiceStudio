# STREAMING ENGINE PROTOTYPE AND VERIFICATION — 2026-12-11

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Branch | `feat/streaming-engine-owner-acceptance-2026-12-11` |
| Base | `fix/stage5-3-owner-findings-2026-12-11` @ `e5f5073` |
| `main` | `9fc19e4` — untouched, no push, no merge |
| Environment | Windows 11, Python 3.14.7 for the GUI suite, engine-venv 3.12.9 with torch 2.11.0+cu128 available; RTX 5080 |
| Verdict | **PROTOTYPE PASS at L1/L2**; real-model, hardware and human levels **UNVERIFIED** |

## 1. What was built

| File | Lines | Purpose |
|---|---|---|
| `auraloom_stream/core/session.py` | 328 | `Direction`, `Segment`, `SessionIds`, `SessionStats`, `StreamSession` — independent per-direction queue/state/seq/context/cancel/telemetry |
| `auraloom_stream/core/adapters.py` | 61 | `AsrAdapter`, `MtAdapter`, `TtsAdapter`, `EchoDetector`, `AdapterSet` — swappable stages |
| `auraloom_stream/core/runtime.py` | 711 | `MemoryPcmBuffer`, `SinkPlayback`, `PlaybackController`, `MetricsCollector`, `EngineConfig`, `StreamingEngineCore`, `AURALOOM_STREAMING_ENGINE` flag |
| `tests/streaming/test_streaming_engine_runtime.py` | 392 | 19 L2 tests of isolation, routing, buffer invariants, cancellation, telemetry |
| `experiments/streaming_engine_owner_acceptance_2026-12-11/comparison.py` | 188 | old-serialized emulation vs new sessions on identical fake stages |
| `experiments/streaming_engine_owner_acceptance_2026-12-11/soak.py` | 261 | memory/thread/cancel soak (RSS via Windows API, no third-party deps) |

The frozen contracts in `auraloom_stream.core` were **not modified**: the
prototype implements them (`AudioChunkBuffer`, `TTSBackend` vocabulary,
`CancellationManager`, `RequestMetrics`, T0–T9).

## 2. Tests and checks actually run

| Check | Command | Result |
|---|---|---|
| New prototype suite | `python -m unittest tests.streaming.test_streaming_engine_runtime` | **19 OK** |
| Whole streaming suite (contracts + fakes + prototype) | `python -m unittest discover -s tests\streaming -t tests -q` | **181 OK**, 0.68 s |
| Full project suite | `python -X faulthandler -m unittest discover -s tests -q` (offscreen) | **1513 OK, 1 skip**, 73.4 s, exit 0 (`B:\Auraloom-Streaming-Owner-Acceptance-2026-12-11\full_suite_final2.log`) |
| Byte-compile | `python -m compileall -q app tools tests auraloom_stream experiments\...` | exit 0 |
| Model-download tests | `python -m unittest tests.test_model_download` | **24 OK** |
| Incoming ASR diagnostics | `python -m unittest tests.test_incoming_asr_diagnostics` | **5 OK** |
| Bidirectional routing | `python -m unittest tests.test_bidirectional_routing` | **8 OK** |

No test was weakened or disabled.

## 3. Old vs new on identical synthetic stages

`comparison.py` runs the same fake ASR (20 ms), MT (10 ms) and TTS (100 ms),
8 segments per direction, one shared TTS lock in both. The legacy side is an
**emulation of the current control plane** (one queue, one worker, one gen), not
the old code; the new side is `StreamingEngineCore`.

| Metric | Legacy serialized | New sessions | Change |
|---|---|---|---|
| Wall time, 16 segments | 2.151 s | 1.636 s | −24 % |
| Incoming max latency | 2.151 s | 1.535 s | −29 % |
| Outgoing p50 / max (new: max) | 1.102 s | 1.635 s | comparison limited by the shared TTS lock |
| Finished / errors | 16 / 0 | 16 / 0 | equal |

This proves **scheduling independence**, not translation quality. TTS remains
serialized by the one-GPU model gate (SR-10) in both.

## 4. Memory / thread / cancellation soak

`soak.py`, 10 000 segments per direction (20 000 total), jittery fake adapters,
periodic playback pumping and cancel/reset probes
(`B:\Auraloom-Streaming-Owner-Acceptance-2026-12-11\soak.json`):

| Metric | First | Last | Verdict |
|---|---|---|---|
| Working set | 32.6 MB | 38.9 MB | warm span 3.7 MB — plateau |
| Threads | 3 (main + 2 workers) | 3 | stable |
| Stuck worker threads | — | none | clean stop |
| Queue depth after drain | — | 0 / 0 | no growth |
| Buffer pending | — | bounded (≤30 s) | invariant holds |
| Errors | — | 0 | pass |
| Cancel accounting | accepted = processed + discarded | exact | pass |
| Wall time | — | 29.0 s | — |

VRAM was **not** measured: the prototype uses no CUDA. The Stage 5.2 100-cycle TTS
VRAM soak belongs to the old code and is not evidence for this prototype; VRAM of
the integrated engine remains UNVERIFIED.

## 5. Quality on identical recordings

| Length class | ASR WER/CER | Translation quality | Stage latency | Lost segments | Playback stability |
|---|---|---|---|---|---|
| 2–3 s, 10–15 s, 20–30 s, 45–60 s | **NOT RUN** | **NOT RUN** | **NOT RUN** with real models | **NOT RUN** | **NOT RUN** |

Reason: this cycle produced the model-free engine core; the real ASR/MT/TTS
adapters are the next integration phase. No quality improvement is claimed from
fewer chunks, fewer boundaries or less processing time.

**Blind listening:** no real TTS audio was generated in this cycle, so no pack was
built. The owner evaluation is **UNVERIFIED**; the existing
`research/stage3-1-blind-listening-player-2026-12-10` protocol/player must be
reused when real outputs exist.

**T6 vs T7:** the prototype measures only buffer-level T6 (the sink took samples).
T7 (audible start, loopback-confirmed) is **UNVERIFIED** and is never inferred
from T6.

## 6. Remaining risks

1. The VAD/segmentation and the incoming gate that drops loopback during Russian
   TTS are still in the GUI and are not absorbed by a contract (next phase).
2. The ACK/credit scheduler, preemption and request merge from `scheduler.py`
   are not implemented in the runtime yet.
3. The real PortAudio callback is represented by `pump()`; device timing,
   underrun behaviour and reopen are unverified.
4. One TTS model in memory means the two sessions still serialize synthesis.
5. The feature flag exists, but the product engine does not consume it yet: the
   old engine is the only production path.

## 7. Reproduce

```bat
cd 01-ПРОЕКТ
python -m unittest tests.streaming.test_streaming_engine_runtime -v
python experiments\streaming_engine_owner_acceptance_2026-12-11\comparison.py
python experiments\streaming_engine_owner_acceptance_2026-12-11\soak.py
```

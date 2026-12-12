# Auraloom Streaming Engine Integration Review

- Date: 2026-12-08
- Repository: `C:\Users\cyril\Downloads\123\redz_mx_soundboard`, branch `perf/latency-diagnosis-2026-12-07`, HEAD `8e63854f3bb6680e7de18c170a5de032fdb9eb90` (verified with `git rev-parse` before reading code).
- Input design: `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md` (design only, no code modified).
- Mode: read-only review. No production code was changed for this document.
- Method: every claim below was read from the current source at HEAD (file:line cited). Nothing was executed.

## 1. Verdict

The proposed `auraloom_stream` design is compatible with the existing engine and GUI **if** it is introduced as the single owner of TTS request state. The current code already contains the primitives it proposes (`_TtsGate`, `Engine.gen`, `_tts_seq`, `_incoming_floor`, the bridge deques), but they are spread over four files and are not sufficient for cancellation, back-pressure or honest underrun accounting. The main integration risks are not in the model layer; they are in (a) the IPC loop executing synthesis inline, (b) the gate being held during model load and being non-cancellable, and (c) two independent playback deques with no shared accounting.

## 2. What the existing code already provides

| Primitive | Location | What it does | Gap for the streaming engine |
|---|---|---|---|
| `_TtsGate` priority latch | `01-ПРОЕКТ/tools/live_translate.py:913-975` | One synthesis at a time; `PRIO_OUT=0` beats `PRIO_IN=1`; wait time recorded per thread (`_tls.wait_ms`, 938-956). | `acquire()` is not cancellable and has no timeout (940-951): a queued request cannot be cancelled while waiting. No metrics beyond the last wait. |
| `_TtsHold` context | `live_translate.py:897-910, 963-965` | `with lock.hold(PRIO_IN)` for incoming synthesis. | Fine as-is; maps to the design's `ModelGate`. |
| `Engine.gen` generation counter | `live_translate.py:1097`, bump `1433-1436`, guards `3774-3783` and `4516-4538` | Invalidates stale work after language/mode/voice changes; checked between chunks. | A single integer for all consumers; no reasons, no hierarchy, no played-offset accounting; a model call already in flight is not interrupted. |
| `_tts_seq` load-attempt guard | `live_translate.py:1008, 2776-2803, 2862-2867` | A slow load cannot publish `READY` after a newer switch. | Guards only the load result; requests queued before the switch are not tagged with the attempt. |
| `switch_tts` | `live_translate.py:2805-2874` | Checks policy/weights, unloads old, loads new under `self.lock` (2865). | Holds the gate for the whole load (7-20 s): outgoing synthesis waits. Runs in a thread from IPC (`4801-4809`), so the IPC loop itself stays alive. |
| `_warmup_tts` | `live_translate.py:2876-2925` | `READY` only after warmup produced audio; typed bool check. | Good invariant to keep in `ModelLifecycle`. |
| Incoming job queue | `live_translate.py:4421-4478` | Cap 3, merges same-language overflow pairs (4444-4455), one worker thread, gate priority `PRIO_IN` (4532). | Queue lives in the IPC process, not per sink; no credit window; merge policy is ad hoc. |
| `process_outgoing` in the IPC loop | `live_translate.py:4834-4843` | `translate` command executes **inline**: ASR → MT → speak. | The loop cannot read the next command (including a cancel) until the phrase is finished. This is the measured 3.5-5.0 s stdin blocking in the latency audit. |
| `_emit_chunk` | `live_translate.py:4187-4200` | base64 int16 chunk events; first-chunk metric at 4192-4195. | No request id, no offset, no seam flag; the GUI cannot ack played frames. |
| `MicBridge` cable+mix callback | `01-ПРОЕКТ/app/mic_bridge.py:169-229` | Pulls `_stream_q` under a lock into the WASAPI callback; `played_frames` counter at 203; zero-fills gaps (194-209). | No underrun counter: a gap is indistinguishable from silence. Queue cap 30 s drops oldest (479-484) with counters. |
| `MicBridge.push_pcm / push_incoming_pcm` | `mic_bridge.py:451-513` | Outgoing → cable + monitor; incoming → monitor only (echo guard). | No request identity, no ack, no cancel at a played offset. |
| `LiveEngine._emit_audio` + `_play_queue` | `01-ПРОЕКТ/app/qtapp/live_engine.py:2027-2068, 2129-2154` | Fallback direct playback when the bridge is not running; 20 s queue cap (2104-2106); `_clear_play` (2187-2197). | Second, independent playback mechanism with its own drop policy; duplicates `MicBridge`. |
| `LiveTranslator` transport | `01-ПРОЕКТ/app/live_client.py:35-377, 591-634` | JSON-lines protocol v3, `_send` 247-261, `poll` 264-377, process generation 62/174-175/271-273, `stop` 591-634. | No `ack`/`cancel`/`flush` messages; stop is process-level. |

## 3. Races and defects found (by severity)

### P0 - cancellation cannot reach a running synthesis through IPC
`translate` runs inline in the command loop (`live_translate.py:4834-4843`), so while a phrase is in ASR/MT/TTS no further stdin command is processed. A `cancel` or a new phrase cannot be delivered until `speak()` returns. The GUI's only reliable stop today is killing the engine process (`live_client.py:591-634`). The design's `CancellationManager` + scheduler worker fixes this only if synthesis is moved off the IPC loop (design §6.1, migration phase 4).

### P0 - model switch holds the synthesis gate while loading
`switch_tts` takes `self.lock` and loads/unloads inside it (`live_translate.py:2865`). During a 7-20 s load, outgoing synthesis blocks on the gate. The design's `ModelLifecycle` should perform load under the gate but must cancel queued requests first and must not let new requests enter `CONDITIONING` until `READY`; otherwise the priority latch turns into a long stall.

### P1 - `_TtsGate.acquire` is not cancellable
`acquire()` waits on a condition with no token and no timeout (`live_translate.py:942-951`). A stopped or superseded request cannot leave the queue; it will still synthesize when its turn comes. The design's `CancelToken` must be checked inside the wait loop (design §5.7), otherwise the "cooperative cancellation" guarantee is not met.

### P1 - two playback owners with separate drop policies
`MicBridge._stream_q/_mon_q` (`mic_bridge.py:134-137`) and `LiveEngine._play_queue/_incoming_q` (`live_engine.py:2063-2065, 2707-2747`) are independent deques. Depending on whether the bridge is running, the same audio takes a different path with a different cap (30 s vs 20 s) and different drop accounting. There is no single place that knows `played_ms` for a request. The design's `AudioChunkBuffer` per sink is the right consolidation; until it exists, metrics from the two paths are not comparable.

### P1 - underruns are invisible
Both callbacks zero-fill on starvation (`mic_bridge.py:171-178, 194-209`; `live_engine.py:2133-2149`) and count nothing. "Stuttered" and "silent" cannot be distinguished in logs. The design's `underruns`/`silence_frames` counters are new and necessary.

### P1 - seed and counter races across the two synthesis threads
`self._seed_counter` is read-modify-written (`live_translate.py:4397-4399`, `4527-4529`) and `torch.manual_seed()` is called **before** `with self.lock` (4399-4403): the other thread can overwrite the global seed between the seed call and the gate acquisition. Synthesis is serialized, but the effective seed is not the one intended. `last_spoken` is appended/deleted from both threads without a lock (4339-4340, 4513-4514).

### P2 - stale audio after a voice change
`set_reference` waits for the gate (`live_translate.py:2943`) but does not bump `Engine.gen` and cannot flush already-queued playback. Chunks of the old voice already in `MicBridge._stream_q` keep playing after the GUI reports the new voice. The `CancellationManager` with `VOICE_CHANGED` and a buffer flush is the fix.

### P2 - base64 IPC has no back-pressure
The engine emits chunks as fast as they are produced (`_emit_chunk`, 4187-4200) with no credit from the consumer. The consumer caps are the only back-pressure, and they drop silently. The design's `ack(played_ms, buffered_ms)` is new; the existing `phrase_timing` event (4202-4211) is post-hoc, not flow control.

### P2 - `token_hop_len` is shared mutable state (CosyVoice, if used as a backend)
`cosyvoice/cli/model.py:360` mutates the model instance's hop length per request. Two concurrent sessions would change each other's chunk sizes. The Auraloom gate serializes synthesis, so it is latent today, but the backend capability record must declare `thread_safe=False` (as the design already does for all backends).

### P2 - incoming and outgoing share one model and one gate
Intended (product invariant one model), but preemption happens only at phrase boundaries. A long incoming phrase delays a new outgoing one by its full remaining duration. The design's "preempt at clause seam" is the mitigation; it does not exist today.

## 4. Chunk ordering review

- Outgoing and incoming chunks travel on the same stdout pipe but as different event types (`chunk` vs `incoming_chunk`, `live_translate.py:4198, 4230`) with independent `seq` counters. Ordering within each stream is FIFO because each producer thread writes complete JSON lines under the GIL; there is no interleaving of a single line. The GUI demultiplexes by event type (`live_client.py:264-377`).
- The design's `request_id` + `offset_ms` + `seam` fields are additive and needed: today a reordered or dropped chunk cannot be detected by the client.
- `ack`-driven flow control must be per request and per sink; a global ack would let one stalled sink block the other.

## 5. "No second TTS control mechanism"

The review supports this rule, with a concrete list of mechanisms that must be **absorbed**, not duplicated:

1. `Engine.gen` / `_bump_gen` (guards) → `CancellationManager` tokens (keep the integer internally during migration).
2. `_tts_seq` attempt guard → `ModelLifecycle` attempt generation.
3. `_incoming_floor` / `_clear_incoming` (GUI) → cancellation + buffer flush for the monitor sink.
4. `_clear_play` / `_play_queue` (GUI) → `AudioChunkBuffer` per sink.
5. `MicBridge._stream_q` drop counters → buffer overflow metrics.
6. Process kill as "stop" → cooperative cancel; kill remains only as a last resort after timeout.

If the new engine adds its own generation counter, its own queue caps or its own playback deque instead of replacing these, the product will have two control planes and the races above will multiply.

## 6. Recommended integration order (evidence-based)

1. Instrument the existing deques and callbacks (underrun counters, per-request played offsets) - no behaviour change.
2. Move `translate` synthesis off the IPC loop into a worker; add `ack`/`cancel`/`flush` to the protocol (additive, v3-compatible).
3. Replace the integer guards with tokens while keeping the integer implementation behind them.
4. Consolidate the two playback paths into `AudioChunkBuffer` + `AudioPlayback`, cable first, monitor second.
5. Add `VoiceConditioningCache` (the `_ref_sig` primitive already exists, `tts_backends.py:502-507`).
6. Promote `switch_tts`/`_warmup_tts` to `ModelLifecycle` with attempt generations.
7. Only then add the priority scheduler and preemption.

## 7. Explicitly NOT verified

- Nothing was executed; no race was reproduced at runtime. The findings are static source analysis.
- The proposed interfaces in the design document were not compiled.
- Actual underrun rates, gate wait distributions and cancellation latencies are NOT MEASURED in this review.

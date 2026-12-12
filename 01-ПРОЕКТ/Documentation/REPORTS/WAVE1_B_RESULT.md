# WAVE1_B_RESULT

Wave 1, Stream B (Streaming Engine Contracts) - result report.

| Field | Value |
|---|---|
| Agent | Stream B - `B_STREAMING_ENGINE` |
| Branch | `wave1-b-streaming-contracts` |
| Worktree | `B:\Auraloom-Wave1\b` |
| Base HEAD | `8de9f63` |
| Contracts commit | `e0c0915` (15 files, +4374) |
| Final tip | the commit that adds this report (`git log -1 --oneline`) |
| Date | 2026-12-10 |
| Status | `CONTRACTS FROZEN` - no production integration |

## Scope

Contract-only pass: define and freeze the interfaces of the eight
components (`TTSBackend`, `VoiceConditioningCache`, `StreamingScheduler`,
`AudioChunkBuffer`, `AudioPlayback`, `StreamMetrics`, `CancellationManager`,
`ModelLifecycle`) plus the model gate and transport, and prove that they
absorb the existing mechanisms instead of creating a second control plane.
No production engine was implemented and no production file was edited.

## Frozen interfaces (authoritative for this wave)

| ID | Interface | Code |
|---|---|---|
| `I-01` | `TTSBackend` protocol + `BackendCapabilities` (+ `plan_text`, `BackendRegistry`) | `auraloom_stream/core/backend.py` |
| `I-02` | `StreamRequest` / `AudioChunk` / `SynthParams` / `Sink` / `ChunkPolicy` / `StreamMetrics` T0-T9 record | `auraloom_stream/core/types.py`, `metrics.py` |
| `I-03` | `ack` (registered/buffered/consumed), `cancel`, `flush` + receipt, ordering rules | `auraloom_stream/core/transport.py` |

Consumed, not owned: `I-04` benchmark record (D), `I-05` L1-L5 levels (D),
`I-06` experiment isolation (C). Other streams must not edit `I-01`..`I-03`;
changes go to the coordinator.

Code inventory: `backend, buffer, cancellation, conditioning, errors,
lifecycle, metrics, playback, scheduler, transport, types` - all numpy-only,
no production import, no sounddevice import at module load.

## Absorption decisions (summary)

Every existing mechanism has one destination and one phase (full table in
`STREAMING_ENGINE_CONTRACTS.md` §8):

- **Absorb:** `Engine.gen`/`_bump_gen` -> `CancellationManager` session token
  (M2); `_tts_seq`/`_tts_attempt_stale`/`switch_tts`/`_load_tts_backend`/
  `_warmup_tts` -> `ModelLifecycle` (M2); `_incoming_floor`/`_incoming_cancel`
  -> request token + buffer flush (M2/M5); `synth_scheduler` -> `M-04` (M3);
  `_incoming_jobs`/`_queue`/`_pump_queue` -> `M-04` ingress (M3);
  `MicBridge._stream_q/_mon_q`, `LiveEngine._play_queue/_incoming_q`,
  `_clear_play`/`_clear_incoming` -> `M-05`/`M-06` (M5).
- **Wrap:** `_TtsGate`/`_TtsHold` -> `ModelGate` primitive (M2-M3);
  `backend.set_reference` + `_reference_sig` -> `VoiceConditioningCache`
  (M2).
- **Adapt:** `TtsBackend`/`ENGINE_SPECS`/`create()` -> `I-01` + registry (M1);
  `SinkLedger`/`PlaybackMetrics` -> `M-07` (ledger remains the played-fact
  source); `AckHub`/`AckTracker`/`_AckInbox` -> `I-03` (M1).
- **Keep:** `_proc_gen`, `_lines` (bound it), capture-side `_seg_queue`,
  `MicBridge._phrase`, `_mic_blocks/_recent`, diagnostics channel.
- **Retire:** `IncomingTTSProvider` with the Tk UI (outside Stage 3).

Single playback owner: the four physical hosts map to the four existing
ledger sinks (`cable_out`, `monitor_out`, `playback_out`, `incoming_out`);
`SinkOwnerRegistry` machine-enforces one owner per sink and a handoff is
`release` then `claim`, never both.

## Invariants proven by L1 tests

64 tests in `tests/test_auraloom_stream_contracts.py` (`OK`):
sink names equal current ledger names and routing roles; request ids keep
`out-`/`in-`/`rep-`; `SynthParams` immutability and order-independent
digest; `AudioChunk` rejects bad dtype/shape/rate and `sanitize_pcm` repairs
only at ingress; reference signature tracks size/mtime_ns and a missing file
is not an exception; capability validation and capability-driven
`plan_text` for all three streaming modes; structural fake satisfies the
`TTSBackend` protocol; registry create/ids; conditioning key components and
idempotent `release`; cancel first-reason-wins, hierarchy, sink targeting,
bounded registry; buffer math (30 s @48 kHz = 1 440 000 frames = 5 760 000
bytes), pre-roll, watermarks, overflow and buffer FSM; rate-candidate order
and one-owner-per-sink; request FSM and terminal outcomes; merge policy;
priority selection; credit window; T0-T9 mark write-once/monotonic/derive
with `TTFA`, `T6 != T7`; metrics privacy lint; lifecycle transitions,
attempt-generation staleness and the frozen switch-step order; ACK shape,
`registered` barrier, per-sink `seq` monotonicity, consumed monotonicity,
stale epoch, terminal seal + one final consumed; cancel/flush/receipt/stream
end validators; error record privacy.

## Checks run

```
python -m compileall -q auraloom_stream tests/test_auraloom_stream_contracts.py   # exit 0
python -m unittest tests.test_auraloom_stream_contracts                            # 64 tests OK
python -m unittest tests.test_audio_queue_bounds tests.test_playback_metrics \
    tests.test_playback_ack tests.test_incoming_queue_bounds \
    tests.test_playback_teardown tests.test_playback_retention                     # 186 tests OK
git diff --cached --check                                                           # clean
```

Full suite: `python -m unittest discover -s tests -q` was run **twice** and
both runs ended with the pre-existing Windows `0xC0000005`
(exit `-1073741819`) before printing a summary. This is the documented
intermittent crash (AGENT_PARALLEL_WORK_PLAN §2.4, risk R-03) - it is
**recorded, not hidden, and is NOT a PASS**. No production file was touched
by this work; the targeted subset above passed.

Not run and not claimed: L2 (needs Stream D's `FakeTTSBackend`), L3 (GPU),
L4 (physical T7), L5 (soak/listening).

## Open items

| ID | Question | Default frozen |
|---|---|---|
| O-01 | `SwitchPolicy` defaults (drain 2 s, gate 10 s, load/warmup 120 s) | conservative, tunable later |
| O-02 | Can a generator be suspended mid-clause (U-07)? | suspend only between chunks; preempt at seams |
| O-03 | Does conditioning survive a backend reload (U-06)? | invalidate on unload; recompute is correct |
| O-04 | Monitor sink has two producers | MPSC ingress serialized, single-consumer read |
| O-05 | `set_reference` does not bump `Engine.gen` today | proposal P-04 |
| O-06 | `_TtsGate` IN starvation under continuous OUT (R-10) | scheduler aging, not a second lock |
| O-07 | T7 unmeasurable on the owner's headset | `UNVERIFIED`; T6 + loopback ceiling by explicit decision |

## Proposals to the coordinator

1. Adopt D-26 ACK as the only ACK wire format; add `flush_receipt` and
   additive `cancel_receipt` fields to the protocol document.
2. Move switch timeouts into settings after the first device measurement.
3. Retire the `LiveEngine` fallback playback only after `MicBridge` covers
   every device.
4. `set_reference` should cancel/flush both sinks with `VOICE_CHANGED` once
   the new conditioning is ready.
5. Emit `stream_end` additively next to `done`/`incoming_done` from day one.
6. Add `flow_stall_ms`; an ACK timeout pauses pulling, never drops audio.
7. Record `wasted_ms` for every cancelled request in `stream_metrics`.

## Next phase

Gate 1 review of `I-01`..`I-03`, then M1 (backend adapter + ACK schema) and
M2 (`CancellationManager`, `ModelLifecycle`, cancellable gate, attempt
generation). Stream D can write L1/L2 suites against this contract and
Stream A/C can express generator requirements through `I-01` without editing
it.

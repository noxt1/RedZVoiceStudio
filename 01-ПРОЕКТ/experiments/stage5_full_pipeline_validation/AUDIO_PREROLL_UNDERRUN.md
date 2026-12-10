# AUDIO_PREROLL_UNDERRUN - Direction D

Harness: `stage5_playback.py` on the real PortAudio output
(`CABLE Input (VB-Audio Virtual Cable)`, WASAPI/48 kHz in the engine listing),
with the Stage 4 `DeviceSink` callback ledger. Pre-roll is modelled exactly as
`ChunkPolicy.start_threshold_ms`: chunks are **staged** until N ms of audio is
buffered, then released to the device and the request becomes active; only
then are callback underruns attributed. No signal or algorithm was tuned.
Raw: `B:\...\raw\playback_preroll.json`.

## A/B (3 requests per size, same phrases/seeds)

| Pre-roll | Underruns (per request) | Incomplete | Pushed = consumed | Request -> first take P50 | TTS TTFA P50 |
|---|---|---|---|---|---|
| 0 ms | **65** (23, 21, 21) | 0 | 285 180 = 285 180 | 248.5 ms | 210.0 ms |
| 100 ms | 5 (1, 2, 2) | 0 | = | 611.1 ms | 206.4 ms |
| 150 ms | 9 (4, 4, 1) | 0 | = | 610.4 ms | 211.7 ms |
| **250 ms** | **0 (0, 0, 0)** | 0 | = | 760.7 ms | 212.4 ms |
| 500 ms | 0 (0, 0, 0) | 0 | = | 1 018.6 ms | 213.5 ms |

- Chunk loss / duplication: **0 frames** in every configuration
  (pushed == consumed per request; single-consumer bounded queue).
- Minimal sufficient pre-roll on this stand/run: **250 ms** - it eliminated
  the underruns; 100/150 ms reduce but do not eliminate them; 500 ms buys
  nothing over 250 ms and adds 258 ms.
- Cost: 250 ms pre-roll moves request->first device take from 248.5 to
  760.7 ms (+512 ms), of which ~250 ms is the pre-roll itself and the rest is
  when the staged chunks were produced. This is a direct trade against the
  latency budget, not a free win.
- Cancellation with buffered data: `RequestCancelled` raised, old request
  pushed 7 350 frames and all 7 350 were consumed, the next request consumed
  its own 7 350 frames, no stale chunk crossed over, dropped frames 0.
- Final chunk completion: every request drained (incomplete 0).

## Residual underruns at 100/150 ms

The residual is the generator's inter-chunk gap exceeding the buffered audio;
100/150 ms is not enough cushion for the prefix chunk ramp. n=3 per size, one
shared machine - the exact counts vary between runs (earlier no-roll run: 69).

**Status: PASS for the measurement and the 250 ms result** (underrun
eliminated in 3/3 at 250 ms, no loss/duplication, extra delay accounted).
It is not a claim of subjective audio quality (Stage 6), and 250 ms must be
weighed against the latency budget before becoming the product default.

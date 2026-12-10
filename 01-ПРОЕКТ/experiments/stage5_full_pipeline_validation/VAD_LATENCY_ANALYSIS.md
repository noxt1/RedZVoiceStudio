# VAD_LATENCY_ANALYSIS - Direction C, VAD endpoint

Harness: `stage5_vad.py` drives the real `LiveEngine._cont_callback` (product
code, offscreen Qt) with speech blocks from WAV files followed by 2 s silence.
T1 = first block where the product VAD sets `_cont_has_speech`; T2 = first
product endpoint flush at/after the end of the trimmed speech, measured in the
**audio timeline** (not wall clock). Raw: `B:\...\raw\vad_endpoint.json`.

Product constants (read from `live_engine.py`, not re-declared):
`BLOCK_SEC = 0.05 s`, `SILENCE_END = 0.6 s`, `SR_REC = 44100`.

## Results (12 runs: short/medium/long x 3 + noise x 3)

| Metric | P50 | min | max |
|---|---|---|---|
| T1 speech detected (from stream start) | **275.0 ms** | 100.0 | 450.0 |
| T2 endpoint (after speech end) | **670.0 ms** | 600.0 | 770.0 |

Per stimulus, clean:
short T2 770 ms, medium T2 650 ms, long T2 690 ms; 10 dB noise T2 600 ms but
T1 450 ms (slower detection).

- Endpoint fired in 12/12 runs; no early flush (the phrase was never cut
  during an internal pause in these runs).
- The segment reached `_queue_translate` in **9/12** runs: 3 runs were dropped
  by post-VAD gates (`_trim_silence`/`MIN_SPEECH`/`_has_speech_structure`).
  Two of those three are the 10 dB noise variant - noise raises T1 and can
  make the segment unusable for ASR even though the endpoint fired.
  This is a real product behaviour to investigate separately; it is not
  hidden here.

## Reading

`SILENCE_END = 0.6 s` is the dominant term: the endpoint cannot be earlier
than 600 ms after speech ends, plus block quantisation (50 ms) and detection
lag. The 500 ms full-path target is therefore unreachable **by construction**
while this constant is 0.6 s, before ASR/MT/TTS are added
(`LATENCY_BUDGET.md`). Lowering it is a trade-off against cutting phrases
during natural pauses and is a product decision, not something Stage 5 changes
to make a target pass.

**Status: MEASURED.** The VAD endpoint is P50 670 ms, P90 ~750 ms.

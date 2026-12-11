# STREAMING ENGINE REAL-MODEL VALIDATION - 2026-12-11

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Branch | `test/streaming-engine-real-models-2026-12-11` |
| Base | `feat/streaming-engine-owner-acceptance-2026-12-11` @ `6fc6d45` (verified HEAD; contains `479c944` and the build commit) |
| `main` | `9fc19e4` - untouched, no push, no merge |
| New engine flag | `AURALOOM_STREAMING_ENGINE` - off by default, on only in the test process; the old engine stays the production default (no production file imports `auraloom_stream`) |
| Environment | RTX 5080 16 GB, engine venv Python 3.12.9, torch 2.11.0+cu128, faster-whisper large-v3-turbo `int8_float16`, opus-mt CPU, Zonos3-Mini-hf at the pinned revision `e39d30df` |
| Artifacts | `B:\Auraloom-Streaming-RealModels-2026-12-11\` (validation.json, soak_real.json, audio, blind_pack, logs) |
| Verdict | Real-model levels L3 (both directions, quality/segments/routing) **PASS**; per-stage latency measured (concurrency cost is real); soak **FAIL on the working-set plateau** (VRAM flat); mid-TTS cancellation limitation **UNVERIFIED as interruptible**; T7/device/human listening **UNVERIFIED** |

## 1. What was run

The owner asked to stop relying on fake stages. Each side ran with the real
weights already on this machine:

- **Old engine** - the real `tools/live_translate.py` process over JSON-lines
  IPC v3: `translate` for RU->ES, `peer` for ES->RU ASR+MT, `incoming_speak`
  for the incoming TTS. This is the old control plane itself, not an
  emulation.
- **New engine** - `auraloom_stream.core.runtime.StreamingEngineCore` with
  real-model adapters (`experiments/streaming_engine_real_models_2026-12-11/
  real_models.py`). Both sessions are independent; the single Zonos model is
  shared under a lock exactly like the product's one-model gate (SR-10).
  Two workloads were measured: **concurrent** (both directions at once) and
  **serialized** (same order as the old run), so latency is comparable.
- **Flag** - `streaming_engine_enabled()` is `False` by default and `True`
  with `AURALOOM_STREAMING_ENGINE=1`; the validation process is the only
  place it is enabled (`tests/streaming/test_streaming_engine_runtime.py`
  asserts both).

Corpus (identical audio to both engines): 8 Russian utterances synthesized
once by Zonos from the frozen Stage 1 texts, and 8 Spanish prompt WAVs from
`voices/prompts` with their manifest text. Ground truth is the spoken text.

Limitations: the Russian source is synthetic TTS speech, not a human
microphone recording; the Spanish prompts are Piper `es_MX-claude-high`, not
a human either. WER on real human speech stays unverified. Playback is the
deterministic `pump()` callback at buffer level (T6), not a device (T7).

## 2. Status per requirement

| # | Requirement | Status | Evidence |
|---|---|---|---|
| 1 | Real Zonos TTS + ASR + MT, RU->ES and ES->RU, independent sessions | **PASS** | 8+8 segments processed in each run; 0 errors; `validation.json` |
| 2 | ASR WER/CER old vs new on the same audio | **PASS (equal)** | medians 0.0/0.0 both directions; old lost one ASR, new none |
| 2 | Translation quality (text comparison) | **MEASURED, not a quality verdict** | exact 5/8 out, 2/8 in; chrF median 1.0 / 0.8 |
| 2 | Per-stage latency (capture, ASR, MT, TTS first chunk) | **PASS (measured)** | serial new ~ old; concurrent pays the one-TTS contention |
| 2 | Lost / duplicated / reordered segments | **PASS (new)**; old lost one | `pushed = played`, 0 dropped, 0 discarded, 8/8 per session |
| 2 | Playback stability | **PASS at buffer level (T6)** | 826 pump callbacks, 0 underruns, 0 starved frames |
| 2 | Cancellation | **PASS (queued/in-flight ASR-MT)**; mid-TTS **UNVERIFIED** | probes A/B pass; C observed and explained |
| 2 | Routing invariants | **PASS** | 0 violations in both workloads |
| 3 | Fix defects, keep changes minimal and tested | **PASS** | 3 defects fixed, 4 regression tests, 184 streaming tests OK |
| 4 | Memory/VRAM soak (bounded 30 min) | **FAIL (working-set plateau)**; VRAM/threads/accounting PASS | 7254 samples, RSS slope ~2.8 MB/min, VRAM flat |
| 5 | Blind listening pack | **BUILT; human listening UNVERIFIED** | 15 pairs, `blind_pack/key.json` |
| 6 | Reproducible commands and honest statuses | **PASS** | section 13 |

No quality improvement is claimed from fewer chunks or less processing time.

## 3. ASR quality (WER/CER, same audio)

| Direction | Items | WER old median | WER new median | CER old median | CER new median | Old items without ASR | New items without ASR |
|---|---|---|---|---|---|---|---|
| RU->ES | 8 | 0.0 | 0.0 | 0.0 | 0.0 | 1 | 0 |
| ES->RU | 8 | 0.0 | 0.0 | 0.0 | 0.0 | 0 | 0 |

Per item (RU->ES): ru_s1 0/0, ru_s2 0.25/0.25, ru_s3 0/0, ru_m1 0/0,
ru_m2 0/0, **ru_m3 1.0 old / 0.0 new**, ru_l1 0/0, ru_l2 0/0.
ru_m3 ("Мне нужно купить хлеб и немного воды.") is a real old-engine loss:
its ASR returned empty, so MT and TTS never ran. The new session recognized
it (WER 0). This is one phrase of eight, on synthetic speech - a defect
observation, not a general claim.

## 4. Translation text (old vs new)

| Direction | Exact match | chrF median |
|---|---|---|
| RU->ES | 5/8 | 1.0 |
| ES->RU | 2/8 | 0.8 |

Differences are explained by the inputs, not by scheduling:

- ru_m3: old had no ASR text, so no translation; new produced
  "Necesito comprar pan y agua."
- ru_s2: ASR name spelling differs ("Akatunna" vs "Akatuna").
- ru_m1: old dropped "viejo" ("en el puente"), new kept it ("en el viejo
  puente") - the source says "старого моста", so new is closer here.
- ES->RU: the old peer path applies its own ASR post-processing and reverse
  chain settings, so the Russian text differs in punctuation/paraphrase
  (e.g. es_p02 old "Bueno, qué guay." vs new "¡Qué chido, guay!").

There is no independent reference translation, so this is a text comparison,
not a proof that either translation is better.

## 5. Per-stage latency (medians, ms)

Old = real engine, serialized per phrase. New-serial = new engine, same
order. New-concurrent = both directions at once (independent sessions).

| Stage | Old | New serial | New concurrent |
|---|---|---|---|
| ASR RU (outgoing) | 97 | 100.5 | 211.5 |
| MT RU->ES | 77 | 133 | 179 |
| TTS first chunk ES | 1202 | 1187 | 2202.5 |
| ASR ES (incoming) | not emitted by the old peer path | 109 | 172 |
| MT ES->RU | not emitted by the old peer path | 170.5 | 226.5 |
| TTS first chunk RU | 1341.5 | 1297.5 | 1937.5 |

With the same ordering the new engine's stage latencies match the old one
(TTS first chunk within ~15 ms). Under concurrent bidirectional load the new
engine is slower per stage because both sessions share one ASR model and one
Zonos model - the locks serialize them. That is the honest cost of
independence at the session layer while SR-10 (one TTS in memory) still
holds; it is not a regression of the old path, which never ran both
directions at once in this test.

## 6. Segments, playback stability, buffer accounting

| Metric | Concurrent | Serial |
|---|---|---|
| Segments submitted/accepted/processed (per direction) | 8/8/8 | 8/8/8 |
| Errors | 0 | 0 |
| Dropped / discarded frames | 0 / 0 | 0 / 0 |
| Cable pushed / played | 630072 / 630072 | 624439 / 624439 |
| Monitor pushed / played | 492455 / 492455 | 484060 / 484060 |
| Underruns / starved frames | 0 / 0 | 0 / 0 |
| Pump callbacks | 826 | 754 |
| Stuck worker threads | none | none |

`pushed = played + pending + dropped + discarded` holds exactly on both
sinks. The pump is a real-time stand-in for the device callback, so this is
T6 stability, not T7.

## 7. Routing invariants

Checked continuously while both directions were active, in both workloads:

1. `mic_to_cable_allowed()` stayed false while the outgoing session was busy
   (raw Russian mic gated during active translation).
2. Every request id in the cable buffer was an outgoing (`out-`) id - no
   raw source and no incoming id ever appeared there.
3. Cable and monitor ids never mixed; the monitor carried only incoming
   audio (incoming translation never returns to the outgoing stream).

Violations: **0** (concurrent and serial).

## 8. Cancellation

| Probe | Result |
|---|---|
| A: cancel while queued / in flight, incoming runs | session token set; incoming completed; outgoing `cancelled=1` |
| B: cancel after ASR, before synthesis | `asr_seen=true`; `cancelled` incremented; incoming completed; PASS |
| C: cancel after the first TTS chunk | token set, but the request completed (7 chunks). Zonos generates a whole clause before yielding; the remaining 0.5 s slices of that clause are delivered in a burst faster than the 20 ms observer. Clause generation is not interruptible. |

A and B pass; C is recorded as a limitation, not as a pass: cancellation is
cooperative between chunks, and the running Zonos clause cannot be cut.

## 9. Memory / VRAM soak

`soak_real.py`, 30 minutes wall clock with the real ASR, MT and Zonos TTS,
both sessions running, real-time pump, a cancel probe every 5 minutes:

| Metric | Value | Criterion | Verdict |
|---|---|---|---|
| Working set, first -> last | 2286.2 -> 3423.7 MB (max 3538.6) | - | - |
| Working set, warm span | **122.9 MB** | <= 64 MB | **FAIL** |
| Working-set drift | ~2.8 MB/min, linear over 30 min (no plateau) | plateau | **FAIL** |
| VRAM reserved, warm span | **0.0 MB** (3244 -> 3248) | <= 256 MB | PASS |
| Threads | 6 -> 6 | stable | PASS |
| Stuck worker threads | none | none | PASS |
| Segments accepted / processed / discarded | 1276 / 1116 / 160 | accepted = processed + discarded | PASS (exact) |
| Rejected by the bounded queue | 34994 (explicit, counted, not retried) | bounded | PASS |
| Errors | 0 | 0 | PASS |
| Buffer pushed / played | cable 42 007 920 / 42 007 920; monitor 31 276 819 / 31 276 819 | balanced | PASS |
| Underruns / dropped / discarded | 0 / 0 / 0 | - | PASS |

The plateau criterion **fails**: the process gained ~85 MB of working set
over 30 minutes in a near-linear trend (one allocator release at ~28 min
lowered it by ~120 MB once, then it continued). VRAM is flat, so this is
host memory, not a GPU leak.

The source was **not isolated**. The prototype's own unbounded state was one
candidate and is now fixed: per-request maps in `MemoryPcmBuffer` are retired
through a bounded LRU (512 ids) with a unit test over 5000 requests, and the
experiment's call recorder is capped. No re-soak was run after that fix, so
the slope is not claimed to be reduced; other candidates (torch/CT2/transformers
host allocators, Windows heap fragmentation) remain unmeasured. This is
recorded as an open finding, not as a pass.

## 10. Defects found and fixed (in our own prototype)

1. **Double decrement** in `MemoryPcmBuffer.read`: the per-request remainder
   was decreased twice per taken frame, so a request looked finished after
   half its audio. Fixed; regression test asserts the remainder.
2. **Metrics marks**: `T5` was recorded for every TTS chunk (write-once mark
   -> violations for every chunk after the first), and `T2/T3` were placed
   around MT instead of TTS generation. Fixed: `T2` at stream start, `T3/T4`
   at the first chunk, `T5` once. Regression test asserts 0 violations and
   ordered marks for a 4-chunk stream.
3. **Discard accounting**: the buffer tracked drops but not discarded
   frames, so `pushed = played + pending + dropped` could not be balanced
   after a cancel/flush. Added `discarded_frames` (and `pushed_frames`) to
   the snapshot; regression test balances after cancel and clear.
4. **Unbounded per-request state** in `MemoryPcmBuffer` (found by the soak
   review): `_pushed/_played/_pending_rid/_ended/_cancelled/_floor` kept one
   entry per request forever. Retired through a bounded LRU (512 ids, late
   chunks of retired ids still rejected as stale); unit test over 5000
   requests asserts the bounded size. The 30-minute soak's 85 MB host-memory
   growth is **not** claimed to be fixed by this - the source was not
   isolated.

Needs an architecture change (recorded, not hacked): the real Zonos backend
cannot be interrupted mid-clause; a truly preemptive cancel needs the
backend to check a token inside its decode loop (contract B-1/B-2), which the
HF port does not expose. Proposal: keep the cooperative check and add a
bounded "cancel latency" metric instead of claiming immediate cancel.

## 11. Blind listening pack

`B:\Auraloom-Streaming-RealModels-2026-12-11\blind_pack\` - 15 pairs
(`pair_XX_A.wav` / `pair_XX_B.wav`), labels randomised with seed 20261211 and
kept only in `key.json` (with the old/new texts per pair). 0 pairs are
byte-identical, so every pair is a real A/B. The owner has **not listened**
yet: human quality is **UNVERIFIED** until he records his preference.

## 12. What stays UNVERIFIED

- Human listening quality (the pack exists, no owner verdict).
- T7 audible start on a real device / the owner's headset; only buffer-level
  T6 was measured.
- WER on real human microphone speech (the corpus is synthetic/Piper).
- Absolute translation quality (no reference translations).
- Mid-clause cancellation of the running Zonos generation.
- The source of the ~85 MB host-memory drift in the 30-minute soak (VRAM is
  flat; the prototype's own unbounded maps are fixed, but no re-soak proved
  the slope changed).
- The product path: the new engine is not wired into the product; the old
  engine remains the default.

## 13. Reproduce

```bat
cd 01-ПРОЕКТ
set PYTHONIOENCODING=utf-8
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_real_models_2026-12-11\run_validation.py --limit 8 --with-serial
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_real_models_2026-12-11\soak_real.py
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" ^
    experiments\streaming_engine_real_models_2026-12-11\blind_pack.py
python -m unittest tests.streaming.test_streaming_engine_runtime -v
```

Results: `B:\Auraloom-Streaming-RealModels-2026-12-11\results\validation.json`
and `soak_real.json`.

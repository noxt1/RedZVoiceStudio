# STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH

Stage 3 research unit: an isolated Zonos prefix-streaming prototype on the
installed HF port, with a paired A/B benchmark, real cancellation, a quality
pack, a 30-minute soak and an honest acoustic-start probe.

Status vocabulary: **MEASURED / DERIVED / ESTIMATED / UNVERIFIED / NOT
REPRODUCED**. A loopback detection is never called an audible start.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` |
| Date | 2026-12-10 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Base checkpoint | `6ed3ec0` (M1.1 streaming readiness, branch `fix/stage3-m1-streaming-readiness-2026-12-10`) |
| Research branch | `research/stage3-zonos-prefix-prototype-2026-12-10` (created from `6ed3ec0`) |
| `main` | `9fc19e4` - not touched; no push, no merge |
| Production code | unchanged by this unit |

---

## 1. Base, branch, start and end SHA

- The base was verified before any change: `git cat-file -t 6ed3ec0` ->
  `commit`; `git log --oneline -1` -> `6ed3ec0 docs(stage3): M1.1 streaming
  readiness report (R-06, M3, F-2, F-1, MicBridge)`.
- `715c92c..6ed3ec0` was inspected and contains the M1/M1.1 work: 9 commits,
  26 files changed, +3877/-249, including `app/audio_queue.py` (new),
  `app/mic_bridge.py`, `app/playback_ack.py`, `app/playback_metrics.py`,
  `app/qtapp/live_engine.py`, `tools/synth_scheduler.py` (new),
  `tools/live_translate.py`, the runtime stress harness and the M1.1 report.
  The M1.1 changes are therefore confirmed present in the base.
- `6ed3ec0` was present; no substitution with `main` or another branch was
  needed.
- **Start SHA: `6ed3ec078ded3f778de4a5fe382a7bfbf962a313`.**
- **End SHA: `edc1682a520aef90e21de016590e9f4d90835586`** (code, tests and
  results); a documentation commit sits on top (branch HEAD at delivery).

Working tree at start: clean except the pre-existing untracked user audit
documents under `01-ПРОЕКТ/Documentation/AUDIT/` (left untouched).

---

## 2. What was implemented

An isolated Stage 3 research loop under
`01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3/`:

1. **Streaming research loop** (`streaming_loop.py`): loads the existing HF
   port of Zonos through the production `Zonos3Backend.load()`, builds the
   prompt with the port's own `build_prompt`, steps the LM row by row, feeds
   rows into the stateful `PrefixDecoder`/`HFISTFTStream`, decodes
   incrementally and hands every PCM fragment to a separate experimental
   consumer. Baseline mode is the installed HF full synthesis
   (`model.generate` whole take) + whole decode through the same consumer.
2. **T0..T9 timeline with T5b** (`stage3_common.py`): monotonic
   `perf_counter`, unique `run_id` per run, derived metrics exactly as
   specified (TTFA = T3-T2, First PCM Ready = T4-T2, Queue Delivery = T5-T4,
   Pre-roll = T5b-T5, Device Delay = T6-T5b, Acoustic Start = T7-T0,
   Generation = T8-T2, Playback Complete = T9-T0). T6 and T7 are separate
   fields; T7 is only ever set by an acoustic measurement.
3. **Experimental consumer** (`stream_consumer.py`): a separate sink with
   independent telemetry - bounded buffer (seconds), adaptive pre-roll
   (1.5 x P90 gap, 100..1000 ms, mirroring Stage 1's adaptive strategy),
   watermark-style backpressure, explicit overflow, underrun accounting,
   cancel with residual-PCM accounting, persistent-stream mode. No production
   playback path is used or duplicated in the product.
4. **Cancellation** (`stream_consumer.CancelToken` + hooks): checked before
   generation, between LM rows, before/after decode, during PCM hand-off and
   after playback start.
5. **Paired A/B benchmark** (`ab_benchmark.py`): 30 warm runs per bucket
   (short/medium/long) per mode, 5 cold starts per mode (fresh process), 5
   background-load runs per bucket per mode (8 separate CPU-bound processes).
6. **Eight real cancellation scenarios** (`cancel_scenarios.py`).
7. **Quality pack** (`quality_pack.py`): objective comparison + ASR
   round-trip + anonymized blind WAV pack + a listening protocol.
8. **Soak/fault run** (`soak_stage3.py`): 30 minutes with periodic cancels,
   decoder re-init, slow/fast consumer, bounded-buffer pressure, forced
   overflow, injected decode errors with recovery runs and a final CUDA
   release check.
9. **Acoustic probe** (`acoustic_check.py`) for T7.

All modules are research-only; `AURALOOM_ZONOS_PREFIX_EXPERIMENT=0` disables
everything.

---

## 3. Existing files used

| Existing file / component | Use |
|---|---|
| `experiments/zonos_prefix_streaming/hf_prefix.py` | row-driven LM loop, `HFISTFTStream`, experiment switch, sampling |
| `experiments/zonos_prefix_streaming/stream_fallback.py` | upstream `PrefixDecoder`/`IstftHeadStream`/`ResamplerStream` fallback (the upstream `zonos3` package is not importable in this environment) |
| `experiments/zonos_prefix_streaming/proto_prefix.py` | `load_backend`, `build_prompt`, `whole_decode`, `quality`, `seam_metrics`, `stream_settings` |
| `experiments/zonos_prefix_streaming/stage1_common.py` | pure helpers reused; Stage 1 outputs untouched |
| `tools/tts_backends.py::Zonos3Backend` | the installed HF port: snapshot pinning, load, reference embedding, warmup |
| HF snapshot `Zyphra/ZONOS3-Mini-hf` @ `e39d30df560125d9c434acd5cb0e83e4c2d64e0d` | the one model, already installed - no download |
| `B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav` | the same research reference voice as Stage 1 |
| `faster-whisper` + locally cached `mobiuslabsgmbh/faster-whisper-large-v3-turbo` | ASR round-trip only (no download) |
| VB-CABLE endpoint | experimental consumer's output device (T6 only) |

The Stage 1 result files (`out/*.csv`, `out/audio_*`) were neither read into
git nor modified.

---

## 4. What changed and why

Only new files were added (no production file changed):

| Path | Why |
|---|---|
| `experiments/zonos_prefix_streaming/stage3/*.py` | the research loop, consumer, benchmark, cancellation, quality, soak, acoustic probe, summarizer |
| `experiments/zonos_prefix_streaming/stage3/README.md` | run description |
| `experiments/zonos_prefix_streaming/stage3/config_stage3.json` | frozen configuration (model, stream, consumer, corpus, thresholds) |
| `experiments/zonos_prefix_streaming/stage3/results/*` | committed summary CSV/JSON, listening protocol, metrics tables, checksums; model identity/versions in `model_environment.json` |
| `experiments/zonos_prefix_streaming/tests/test_stage3_prefix.py` | unit tests for the new assembly |
| this report and the canonical-document updates | as required by `AGENTS.md` |

Why: the unit is isolated research. The product must not gain a second control
plane or a parallel playback path; everything lives in the existing research
experiment directory behind the existing experiment package, and the product
never imports it (verified by `test_no_production_reference`).

---

## 5. What stayed isolated from production

Not touched: `TtsBackend`/`Zonos3Backend`/`LiveEngine`/`live_translate.py`/
IPC/MicBridge/`playback_ack`/`audio_queue`/scheduler/production playback;
user settings, profiles, voice references or user data; Model Manager,
RuntimeUpdater, installer; `main`. No second production control plane, no
weights in the repository, no model downloads (the pinned local snapshot and
the already cached ASR model were used). Stage 1 results were not deleted or
overwritten. Local commits only.

---

## 6. Baseline vs prototype P50 / P90 / P95

Paired runs: 30 per bucket per mode, same phrase, seed, model, revision,
reference, precision and hardware. Never merged across buckets.

### 6.1 Warm (P50 / P90 / P95 ms, n = 30 each)

| bucket | mode | TTFA | First PCM Ready | T6 device delay (T6-T5b) | Generation (T8-T2) | Playback complete (T9-T0) |
|---|---|---|---|---|---|---|
| short | A baseline | 985.74 / 1319.42 / 1365.60 | 985.74 / 1319.42 / 1365.60 | 25.70 / 38.99 / 40.64 | 985.85 / 1319.65 / 1365.77 | 3014.42 / 4124.77 / 4378.18 |
| short | B prefix | **307.19 / 314.25 / 314.62** | 328.32 / 336.18 / 340.01 | 17.22 / 26.25 / 26.78 | 1107.90 / 1437.38 / 1518.73 | 2173.86 / 2968.66 / 3198.46 |
| medium | A baseline | 1743.60 / 2368.94 / 2392.16 | 1743.60 / 2368.94 / 2392.16 | 17.25 / 36.45 / 42.11 | 1743.91 / 2369.42 / 2392.74 | 5843.32 / 8170.73 / 8282.96 |
| medium | B prefix | **305.98 / 314.14 / 316.38** | 325.76 / 335.33 / 336.51 | 16.55 / 25.46 / 25.63 | 1898.53 / 2582.45 / 2628.45 | 4289.94 / 5996.64 / 6104.97 |
| long | A baseline | 3464.94 / 3714.19 / 3757.13 | 3464.94 / 3714.19 / 3757.13 | 24.88 / 48.81 / 49.26 | 3466.97 / 3716.32 / 3759.31 | 12230.44 / 13094.43 / 13237.09 |
| long | B prefix | **315.66 / 330.45 / 335.05** | 336.25 / 353.20 / 357.57 | 17.67 / 41.93 / 46.01 | 3780.52 / 4045.74 / 4092.73 | 8996.80 / 9649.78 / 9698.19 |

All `MEASURED`. TTFA is reduced by ~3x-11x (largest for long phrases); the
streaming decode costs ~9-12 % of generation time (e.g. long 3780 vs 3467 ms
P50) because every frame is decoded incrementally instead of once at the end.

### 6.2 Controlled background load (8 CPU-bound processes; P50 / P90 ms, n = 5 each)

| bucket | A TTFA | B TTFA |
|---|---|---|
| short | 1144.85 / 1645.31 | 350.00 / 352.93 |
| medium | 1945.14 / 2428.57 | 344.29 / 353.58 |
| long | 3894.03 / 3945.69 | 349.05 / 355.74 |

Background load adds ~35-45 ms to B and ~160-430 ms to A (`MEASURED`, n = 5 -
indicative, not a percentile of a load sweep).

### 6.3 Cold starts (fresh process per run; n = 5 per mode, same phrase/seed pairs)

| mode | TTFA P50 / P90 / P95 | First PCM Ready P50 | load_ms P50 |
|---|---|---|---|
| A baseline | 1634.41 / 1718.67 / 1723.12 | 1634.41 | 6088 |
| B prefix | 317.78 / 323.41 / 325.27 | 395.49 | 6106 |

Model load is identical for both modes (~6.1 s, `MEASURED`) and is excluded
from TTFA. Baseline cold T6 is missing: the process stops playback before the
first device callback (`UNVERIFIED`, not an acceptance metric for cold).

### 6.4 Acceptance against the targets

| Target | Result | Status |
|---|---|---|
| TTFA P50 <= 500 ms | B: 307.19 / 305.98 / 315.66 (short/medium/long) | **PASS (MEASURED)** |
| TTFA P90 <= 700 ms | B: 314.25 / 314.14 / 330.45 | **PASS (MEASURED)** |
| Acoustic Start P50 <= 500 ms, P90 <= 1000 ms | T7 not measurable on this route | **UNVERIFIED** |
| 0 underrun on the control set | 0 across all 210 benchmark runs | **PASS (MEASURED)** |
| 0 decode errors on the control set | 0 across all 210 benchmark runs | **PASS (MEASURED)** |

TTFA passes; acoustic start is unverified - that is not full success.

---

## 7. First PCM / T6 / T7 table

| bucket | mode | T4-T2 First PCM | T5b-T5 Pre-roll | buffered at start P50 (ms) | T6-T5b Device delay | T6-T5 | T7 Acoustic start |
|---|---|---|---|---|---|---|---|
| short | A | 985.74 | 0.01 | ~0 | 25.70 | 27.13 | **NOT MEASURED** |
| short | B | 328.32 | 68.73 | 480.6 | 17.22 | 85.95 | **NOT MEASURED** |
| medium | A | 1743.60 | 0.01 | ~0 | 17.25 | 19.07 | **NOT MEASURED** |
| medium | B | 325.76 | 68.50 | 586.1 | 16.55 | 85.59 | **NOT MEASURED** |
| long | A | 3464.94 | 0.01 | ~0 | 24.88 | 27.99 | **NOT MEASURED** |
| long | B | 336.25 | 70.49 | 597.6 | 17.67 | 88.68 | **NOT MEASURED** |

Values are P50 ms. `T6` is the first device callback that actually took
samples (real VB-CABLE WASAPI stream); it is **not** T7. `T7` is the first
audible sound and requires an independent acoustic measurement; on this
machine the headphone-to-microphone route failed the chirp correlation check
(see `acoustic_check.json`), so **T7 = UNVERIFIED** - it is never estimated
from T6. All other columns are `MEASURED`.

The adaptive pre-roll buffers 301-669 ms of audio before starting playback
(bucket P50 481/586/598 ms), which is above the 167 ms Stage 1 simulation and
above the ~500 ms `ESTIMATED` cap in the Stage 3 review - the value comes from
1.5 x P90 of the measured inter-fragment gaps, not from an assumption.

---

## 8. Real cancellation

All eight scenarios ran with the real Zonos model (same snapshot and
reference), monotonic clocks, one run per scenario (a protocol check, not a
distribution). Four facts are recorded separately and a PASS requires all four
plus a working next synthesis - a fast acknowledgement alone is never a PASS.

| scenario | acked | cmd->ack ms | ack->compute stop ms | ack->state release ms | rows after ack | decodes after ack | residual PCM ms | resources released | playback stopped | next synth TTFA ms | verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| before generation | yes | 0.001 | 0.02 | 0.02 | 0 | 0 | 0.0 | yes | yes (never started) | 69 | **PASS** |
| during LM | yes | 0.002 | 0.01 | 0.03 | 0 | 0 | 0.0 | yes | yes (never started) | 62 | **PASS** |
| while waiting prefix | yes | 0.002 | 0.01 | 0.03 | 0 | 0 | 0.0 | yes | yes (never started) | 89 | **PASS** |
| during decode | yes | 0.001 | **24.14** | 24.17 | 0 | **1** | 33.3 | yes | yes | 23 | **PASS** |
| during PCM hand-off | yes | 0.001 | 0.01 | 0.04 | 0 | 0 | 0.0 | yes | yes (never started) | 79 | **PASS** |
| after playback started | yes | 0.001 | **9.41** | 9.44 | 0 | 0 | 143.4 | yes | yes | 74 | **PASS** |
| replacing current phrase | yes | 0.001 | **22.84** | 22.86 | 0 | 0 | 143.4 | yes | yes | 62 | **PASS** |
| restart after cancel | yes | 0.001 | **24.14** | 24.17 | 0 | 0 | 143.4 | yes | yes | 85 | **PASS** |

Interpretation (all `MEASURED`):

- **Acknowledged:** the token is set immediately (`cmd->ack` 0.001-0.002 ms).
- **Generation stopped:** no row is *delivered* after the ack (0 in all eight).
  Granularity is one in-flight unit: when a decode or the next LM row was
  already running, it completes and is counted - residual compute
  **9.4-24.1 ms** in four scenarios, 0.01-0.02 ms at row boundaries. It is not
  hidden.
- **Resources released:** the decoder is closed, its weakref collected, and the
  VRAM delta is **0.0 MB** in all eight.
- **Playback stopped:** the consumer queue is cleared and counted
  (33.3-143.4 ms of residual PCM when fragments had been delivered), and no
  further take occurs; samples already inside the device buffer (<= one block)
  cannot be recalled and are not claimed.
- **Next synthesis works:** 8/8, TTFA 23-89 ms on a short phrase.

This measures cancellation of real Zonos generation in the isolated loop. It
does not change, and does not re-validate, the production cancellation path.

---

## 9. Blind quality comparison

Objective comparison of the streamed output against the whole decode of the
same generated rows and the installed full synthesis, 12 phrases (7 RU, 5 ES;
short/medium/long; questions, emotional, numbers/dates, names, hard Spanish
words, punctuation/pauses, noisy text, mixed languages):

| Metric | Result | Status |
|---|---|---|
| SNR of stream vs whole decode (same rows) | 46.74-53.25 dB, P50 ~49.5 | `MEASURED` (technical only) |
| Suspicious seams (step > max(0.02, 10 x p99.9)) | 0 / 12 | `MEASURED` |
| Duration ratio (offset-corrected) | 1.0 on all 12 | `MEASURED` |
| Trailing silence of the stream | 0.000-0.443 s (never cut) | `MEASURED` |
| ASR round-trip WER stream vs full synthesis | 0.0 on 12/12 | `MEASURED` (proxy, not MOS) |
| ASR WER stream vs source text | equal to full-vs-source on 12/12 (0.0 except 0.625 ru_m7, 0.167 es_m2, 0.4 es_m3 - both modes equally) | `MEASURED` (proxy) |
| Blind A/B human listening | not performed | **UNVERIFIED** |

The blind pack (24 anonymized WAVs, randomized A/B order) and `key.csv` are on
`B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix\runs\<run_id>\quality_pack\`;
the listening protocol is committed as `stage3/results/LISTENING_PROTOCOL.md`.
SNR 40-54 dB is a technical reference only, not proof of quality. **Human
evaluation is UNVERIFIED until the owner listens.**

---

## 10. RAM / VRAM / GPU / CPU

| Resource | Value | Status |
|---|---|---|
| VRAM allocated (Zonos + decoder states), per run | A P50 2299.4 MB, B P50 2330.0 MB (max 2344.7) | `MEASURED` (torch) |
| VRAM reserved | P50 3196 MB, peak 3600 MB both modes | `MEASURED` (torch) |
| GPU util / GPU memory used (whole device) | sampled during the soak | `MEASURED` (nvidia-smi, see §12) |
| Process RSS | soak start/end in §12 | `MEASURED` (psutil) |
| CPU util | sampled during the soak | `MEASURED` (psutil) |

The GPU is shared with Wallpaper Engine/other applications (documented project
condition); nvidia-smi memory is whole-device, torch numbers are this process.

---

## 11. Underrun / dropped / errors

| Source | Underruns | Dropped (overflow) | Discarded on cancel | Errors |
|---|---|---|---|---|
| A/B benchmark, 210 runs (warm + bg) | **0** | **0** | 0 | **0** |
| Cancellation scenarios | see §8 | see §8 | residual PCM recorded per scenario | see §8 |
| 30-min soak | see §12 | see §12 | see §12 | see §12 |

Every loss is a counter or a failed record - nothing is silently dropped.

---

## 12. 30-minute soak

30-minute wall-clock soak on the experimental loop (real VB-CABLE sink, one
persistent stream), with decoder re-init every run, 116 cancels, 25 injected
decode errors each followed by a recovery run, and a final CUDA release check.
Raw CSV and per-run rows: `B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix\runs\`.

| Field | Value | Status |
|---|---|---|
| Wall time | 1806.6 s (30.1 min) | `MEASURED` |
| Runs | 518 (135 short / 315 medium / 68 long) | `MEASURED` |
| Cancels | 116 | `MEASURED` |
| Injected decode errors / recovery runs / recovered | 25 / 25 / **25** | `MEASURED` |
| Underruns / underrun frames | **0 / 0** | `MEASURED` |
| Dropped by overflow | **0** | `MEASURED` |
| Discarded on cancel | 365 952 samples (~8.3 s over 116 cancels, accounted) | `MEASURED` |
| Max queue depth in a run | 6058.6 ms (cap 30 s) | `MEASURED` |
| RAM (RSS) start -> end | 2260.6 -> 2367.1 MB (**+106.5 MB**) | `MEASURED`; attribution `UNVERIFIED` |
| VRAM allocated drift | **0.0 MB** | `MEASURED` |
| CUDA release at the end (unload + gc + empty_cache) | allocated 2299.4 -> 9.1 MB (**2290.3 MB freed**), reserved 3600 -> 22 MB | `MEASURED` |

RAM notes: the ~100 MB increase appears already within the first minutes and
does not grow with duration (5-min run +104.4 MB, 3-min fault run +102.2 MB,
30-min +106.5 MB), while VRAM is flat. It is reported as measured, not
explained - no unbounded queue or ledger growth was observed, but a host-side
leak cannot be excluded from one soak.

A separate 3-minute fault run (no device clock) exercised the fault phases that
the 30-minute run did not: slow sink (0.4x), 8x device clock, bounded-buffer
pressure (0.5 s cap) and a stalled sink. The stalled sink produced an
**explicit `BufferOverflow`** ("consumer buffer full: 19110 samples (0.43 s)"),
counted, followed by a successful recovery run; no underrun materialized in
these runs (the producer outpaces even the 8x clock for these phrases), so
underrun accounting is proven by the deterministic unit test
`test_underrun_counted` instead. In the 30-minute run the fault-phase indices
coincided with cancels by schedule, so those phases are **not** claimed for it.
The 30-minute run is one soak, not a universal guarantee.

---

## 13. Tests and exact commands

### 13.1 Stage 3 unit tests (new)

```
cd 01-ПРОЕКТ\experiments\zonos_prefix_streaming
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" -m unittest tests.test_stage3_prefix -v
```

17 tests: timeline/metric contract, T6 != T7, percentiles, unique run ids,
corpus integrity, documented scenarios, cancel token, consumer pre-roll/T6,
adaptive threshold clamp, explicit overflow, accounted underruns, cancel
releases a waiting producer, cancel clears the queue and stops playback,
experiment switch, no production reference, WER helper, trailing-silence
helper. Result: **Ran 17 tests - OK** (`MEASURED`, engine Python 3.12.9).

### 13.2 Stage 1 experiment tests (unchanged experiment, rerun for regression)

```
"%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe" -m unittest tests.test_prefix_streaming -v
```

Result: **Ran 14 tests - OK** (13 required checks + the GPU check on this
machine). Stage 1 code and results were not modified.

### 13.3 Full product suite and the 0xC0000005 crash

On `6ed3ec0`, with the suite interpreter (Python 3.14.7, PySide6):

| Run | Result |
|---|---|
| 1 | process terminated with `0xC0000005` (exit -1073741819) |
| 2 | exit 0 |
| 3 | process terminated with `0xC0000005` (exit -1073741819) |

The access violation **reproduces on the base commit** (2 of 3 runs),
intermittently, exactly as documented in `STAGE_3_M1_1_STREAMING_READINESS.md`
§12.4. It is **not linked to this prototype**: the prototype lives under
`experiments/` and the product suite never imports it (proved by
`test_no_production_reference`), and the crash happened on the unmodified base.
It **does not block this experiment** (the experimental tests run separately
with the engine interpreter). It was **not fixed here** - it is a pre-existing
product issue and needs its own ticket. Status: `MEASURED` (reproduced),
`NOT REPRODUCED` never claimed.

The engine interpreter is not a valid suite interpreter (no PySide6): running
the product suite with it yields 57 errors / 13 failures from missing GUI
dependencies, not product defects.

### 13.4 Experiment harness runs

```
python stage3\ab_benchmark.py --runs 30 --cold 5 --bg-runs 5
python stage3\cancel_scenarios.py
python stage3\quality_pack.py
python stage3\soak_stage3.py --minutes 30
python stage3\acoustic_check.py
python stage3\env_probe.py
python stage3\summarize_stage3.py
```

(engine python, `TEMP=TMP=B:\Auraloom-BuildWork\tmp`, from the experiment
directory.)

---

## 14. Limits and unverified claims

1. **T7 acoustic start: UNVERIFIED.** The chirp probe through headphones ->
   microphone did not reach the correlation threshold; the acoustic route on
   this machine cannot register audible start. T6 is not substituted.
2. **Human listening: UNVERIFIED.** The blind pack and protocol exist; nobody
   listened. SNR and ASR round-trip are not proof of perceptual quality.
3. **ASR round-trip is a proxy**, not MOS/ABX; it shares one ASR model.
4. One reference voice, one machine, one GPU shared with other applications.
5. A/B runs differ only in synthesis strategy, but A decodes once at the end
   while B decodes incrementally - that is the object of study, not a
   confound. Both use the same consumer and adaptive pre-roll.
6. T9 = last sample taken by the device callback; the device buffer tail after
   that is not counted (<= one block).
7. Cold-start T6 for baseline is missing (process ends before the first
   callback); cold TTFA/load are complete.
8. Adaptive pre-roll parameters are empirical (1.5 x P90, 100..1000 ms), not a
   tuned production policy; they are measured, not assumed.
9. The `0xC0000005` suite crash is pre-existing and unfixed; it can hit any
   full-suite run.
10. One 30-minute soak is not a universal stability guarantee.
11. GPU memory numbers from nvidia-smi are whole-device; torch numbers are
    process-only.
12. Early partial-frame decode (Stage 1: 90-96 ms TTFA, SNR 17-32 dB) was
    **not** enabled in any Stage 3 run - it stays OFF by default, a separate
    experimental mode only.

---

## 15. Reproducible procedure

1. `git checkout research/stage3-zonos-prefix-prototype-2026-12-10` (local
   branch, no push), working tree at the base plus this unit's commits.
2. Set `TEMP` and `TMP` to `B:\Auraloom-BuildWork\tmp`.
3. Use the engine interpreter
   `%LOCALAPPDATA%\Auraloom\engine\Scripts\python.exe` with the pinned local
   HF snapshot `Zyphra/ZONOS3-Mini-hf @ e39d30df…` and the reference
   `B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav`.
4. Run the commands in §13.4. Raw CSVs, WAVs and runs go to
   `B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix\`; summaries to
   `stage3/results/`.
5. Aggregate with `summarize_stage3.py`; compare against this report.
6. `AURALOOM_ZONOS_PREFIX_EXPERIMENT=0` disables everything without touching
   the product.

Artifacts committed in the repository: experimental code, tests, config, run
description, this report, summary CSV/JSON, checksums, sample IDs, model
revision and versions. WAVs, packs and raw logs stay on `B:`.

---

## 16. Recommendation

**Verdict: NEEDS WORK** - a recommendation only.

Why not APPROVE yet: nothing measured failed, but the required perceptual
acceptance (blind A/B listening) and the acoustic start (T7) are UNVERIFIED,
and this unit deliberately did no production integration. Recommending
integration while the quality gate is unheard would overclaim.

Why not REJECT: every measured criterion passed -

- TTFA P50 306-316 ms and P90 314-330 ms (targets 500/700), 3x-11x better than
  the installed full synthesis (986-3465 ms P50);
- first PCM 326-358 ms, T6 device delay 17-46 ms;
- 0 underruns, 0 drops, 0 benchmark errors in 210 runs;
- 8/8 real Zonos cancellation scenarios, each with ack, compute stop, state
  release, playback stop and a working next synthesis verified separately;
- SNR 46.7-53.3 dB, 0 suspicious seams, ASR round-trip WER 0.0 stream-vs-full;
- 30-minute soak: 518 runs, 0 underruns, 0 drops, VRAM drift 0, clean CUDA
  release (2290 MB), 25/25 injected errors recovered; RAM +106.5 MB with
  UNVERIFIED attribution.

What is needed before integration can be recommended:

1. Owner blind A/B listening (`LISTENING_PROTOCOL.md`) - required; if the
   stream is audibly worse, the verdict becomes REJECT.
2. A working acoustic route to register T7, or an explicit owner decision to
   accept T6 + digital loopback as the ceiling on this machine.
3. The Stage 3 absorption phases (scheduler, buffer, single playback owner)
   from `STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` - the prefix decoder must
   go behind the existing `TtsBackend` interface, not beside it.
4. A ticket for the pre-existing `0xC0000005` full-suite crash (not part of
   this research and not fixed here).

Early partial-frame decode remains OFF by default; it is a separate
experimental mode and was not used in any Stage 3 run.

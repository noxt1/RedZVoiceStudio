# STAGE4_LATENCY_BENCHMARK

Comparative benchmark of the three technically available modes of the real
ZONOS3-Mini adapter: `baseline` (whole generation, whole decode, one chunk),
`streaming` (whole generation, 0.5 s slices - the installed HF-port behaviour)
and `prefix` (row-driven prefix decode, audio while generating).

- Branch: `integration/stage4-runtime-validation-2026-12-10`, base `bf4ac2f`
- Command: `python experiments/stage4_runtime_validation/stage4_bench.py --runs 5 --cold 3`
- Raw: `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\bench_full_runs.csv`,
  `bench_full_summary.json`, cold: `cold_rotated.json`
- Identical input per phrase across modes: same text, reference voice,
  seed (blake2b of phrase id + repetition), same sampling defaults.
- Mode order alternates per repetition; one shared real model instance; the
  adapters run strictly sequentially (no concurrent GPU use).

## 1. Corpus

36 phrases: **9 short / 18 medium / 9 long** after de-duplicating the frozen
Stage 1 corpus and the Stage 3 corpus by text and topping up with two
synthetic long sentences. The requested 10/10/10 per bucket was **not**
reached: the merged frozen corpora contain only 9 short and 9 long unique
texts, and inventing more phrases to hit a count would change the benchmark.
This is therefore a **frozen-set benchmark**, not the full 10/10/10 run; no
reduced sample is presented as the full benchmark.

## 2. Warm results (180 runs per mode, 0 errors)

| Mode | TTFA P50 / P90 ms | Generation P50 / P90 ms | Total P50 / P90 ms | RTF P50 / P90 |
|---|---|---|---|---|
| **prefix** | **284,98 / 538,60** | 2 588,78 / 5 693,11 | 2 588,96 / 5 693,63 | 0,66 / 0,81 |
| streaming | 2 453,83 / 5 481,81 | 2 454,11 / 5 482,48 | 2 454,15 / 5 482,54 | 0,60 / 0,68 |
| baseline | 2 447,93 / 5 368,38 | 2 447,93 / 5 368,38 | 2 447,98 / 5 368,45 | 0,60 / 0,67 |

Per bucket (TTFA P50, prefix): short **193,20 ms**, medium **284,98 ms**,
long **524,05 ms**. Baseline: short 1 428,99, medium 2 447,93, long 5 228,42 ms.

Reading:

- `streaming` and `baseline` TTFA equal generation time by construction: no
  audio leaves the backend before the whole clause is decoded (the difference
  between them is only the 0.5 s slicing after the fact).
- `prefix` delivers the first chunk **~8,6x earlier at P50** (284,98 vs
  2 447,93 ms) and ~10x at P90, with the same text/voice/seed.
- RTF is slightly higher for prefix at P50 (0,66 vs 0,60) - decode happens
  interleaved rather than in one batch; total generation time is comparable
  (2 589 vs 2 448 ms P50).
- This is a **latency** result only. It says nothing about quality or
  preference; the Prefix Human Listening Gate remains `INCONCLUSIVE`.

## 3. Cold starts

The main benchmark ran cold starts in a fixed mode order, so the first mode
after each reload bears the JIT/capture cost. `stage4_cold.py` rotates the
order over 3 cycles; `first_after_reload` is reported separately from
`not_first`.

| Source | Mode | n | TTFA P50 ms |
|---|---|---|---|
| bench_full (order-biased) | prefix (always first) | 3 | 10 786,98 |
| bench_full | streaming | 3 | 1 299,43 |
| bench_full | baseline | 3 | 1 278,87 |
| cold_rotated | prefix | 3 | first after reload **10 784,35**, other runs **191,71** |
| cold_rotated | streaming | 3 | first after reload **11 923,44**, other runs **1 426,89** |
| cold_rotated | baseline | 3 | first after reload **11 985,47**, other runs **1 386,66** |

Model load after a reload: ~1,08 s. The cold TTFA of the **first request after
a reload** is 10,8-12,0 s for whichever mode runs first (rotated order proves
it is not a mode property) and is dominated by one-time kernel capture, not by
the model weights. A second request in the same process is warm
(191,7 ms prefix / 1 386-1 427 ms whole-clause). No cold number is used to
rank modes.

## 4. Targets (goals, not results)

| Goal | Measured | Status |
|---|---|---|
| endpoint->T6 strive <= 500 ms | **NOT MEASURABLE**: ASR/MT weights absent, VAD endpoint not counted | BLOCKED |
| endpoint->T7 strive <= 1000 ms (ambitious 500) | T7 UNVERIFIED (no acoustic route) | UNVERIFIED |
| T0->T6 (TTS segment, CABLE, short phrase) | P50 ~221 ms (n=5, see playback report) | MEASURED for the segment |
| 0 lost chunks | 0 errors; every pushed frame consumed on the CABLE sink | PASS for this run |
| 0 unexplained duplicates | adapter yields strictly increasing seq per request (L1 test) | PASS |
| 0 hung tasks after cancel | cancel runs joined, next stream works | PASS |
| 0 uncontrolled VRAM growth | see GPU memory report | see that report |

What blocks 500 ms: (1) ASR and MT cannot run at all on this stand, so the
endpoint->TTS-start part has no measurement; (2) VAD endpoint delay is not
counted; (3) TTS prefix TTFA for long phrases is P50 524 ms, already above
500 ms before playback; (4) without pre-roll the playback path underruns.
The TTS->device segment for short phrases is already inside 500 ms.

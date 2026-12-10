# STAGE3_1_T7_MEASUREMENT_REPORT

Real acoustic-start (T7) measurement for the Stage 3 Zonos prefix-streaming
prototype. Research only - no production code was changed.

Status vocabulary: **MEASURED / DERIVED / ESTIMATED / UNVERIFIED / NOT
REPRODUCED**. A device callback is never called an audible start.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md` |
| Date | 2026-12-10 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch | `research/stage3-1-zonos-human-t7-validation-2026-12-10` |
| Branch base | `43431fb` (Stage 3 documentation commit; descendant of code `edc1682`, base `6ed3ec0`) |
| `main` | not touched; no push, no merge |
| Production code | unchanged |

## 1. Question and definition

T7 is the **first audible sound at the physical output**, measured
independently of the software: not the PCM, not the queue, not the IPC ack, not
the device callback (T6), not "buffer ready". A run without a detected acoustic
signal is INVALID for T7 and is never replaced by T6.

One time base: every timestamp is `time.perf_counter()` in the measuring
process. The microphone capture is mapped onto that base by a least-squares
line through the PortAudio callback timestamps (sample index -> time), fitted
per run - not assumed.

## 2. Measurement route

| Element | Value |
|---|---|
| Output device | `Динамики (Яндекс Станция Макс)` - MME index 12, 44 100 Hz, block 1024 (the consumer's `OutputStream`) |
| Input device | `Микрофон (2- fifine Microphone)` - WASAPI index 36, 48 000 Hz, block 480 (10 ms) |
| Input reported latency | 22.0 ms (PortAudio) - **recorded, not subtracted** |
| Air path | speaker and microphone on the same desk, < 2 m -> < 6 ms travel, included in T7 |
| Endpoint volume | Station Max render volume was 0.094; raised to 1.000 for the measurement session (recorded) and **restored to 0.094 afterwards** |
| Capture latency residual spread | clock fit residual p95 **1.0-1.8 ms** per run |

**What was ruled out before choosing this route.** The owner's Razer Nari
headset is the intended listening device, but it is acoustically silent to
every available microphone on this machine: the fifine microphone and the Nari
chat microphone captured nothing from it (`peak 0.00-0.04`, level 0.3-1.0),
both endpoints are already at 100 % volume and unmuted, and the chat-mic
endpoints are silent even at rest. The Station Max speaker is the only
physical output that the microphone actually hears. The T7 numbers below are
therefore true for that speaker route and are **not** the owner's headset
latency.

## 3. Route validation (before any T7 run)

Saved as `B:\Auraloom-BuildWork\tmp\stage3-1-t7\route_validation_final.json`
(run with `stage3/stage3_1_route_validation.py`).

| Check | Result | Status |
|---|---|---|
| Chirp detection, level 0.05 | peak 0.947, detected | MEASURED |
| Chirp detection, level 0.10 | peak 0.967, detected | MEASURED |
| Chirp detection, level 0.20 | peak 0.969, detected | MEASURED |
| Chirp detection, level 0.40 | peak 0.969, detected | MEASURED |
| Control: known inserted delay 250 ms | measured shift **246.4 ms** (error 3.6 ms, tolerance 15 ms) | MEASURED |
| Null: chirp template vs 5 s room silence | peak **0.62** | MEASURED |
| Null: speech template (3 s) vs 5 s room silence | peak **0.63** (second peak 0.53) | MEASURED |
| Clock drift check | fit residuals 1.0-1.8 ms p95 over 4 s captures | MEASURED |

The null correlation is not zero: both signals are positive envelopes, so even
unrelated audio correlates around 0.5-0.7. The threshold of 0.80 was fixed
**before** the measurement runs and was not changed afterwards; its margin over
the null is ~0.1-0.2, which is a documented weakness of the instrument.

## 4. Detection algorithm (fixed before the runs)

1. Resample the played PCM to the capture rate (44 100 -> 48 000) - a rate
   mismatch would smear the template by 8.8 %.
2. Band-pass both signals 300-3500 Hz.
3. 25 ms moving-average envelope of the absolute signal.
4. Normalized cross-correlation of the envelopes.
5. Template = the played PCM starting at its first sustained audible sample
   (50 ms RMS > 10 % of the max), length min(4.5 s, taken PCM - 0.1 s). This
   makes the lag the arrival of the first audible sound, not of leading
   digital silence.
6. Detect if peak >= 0.80 **and** the lag lies in
   `[T5b - 0.2 s, T6 + 2.5 s]` relative to capture start (gross-mismatch guard).
7. T7 = fitted capture time of the template's first sample. A failed
   detection has no T7.

Unit tests: `tests/test_stage3_1_acoustic.py` (9 tests, synthetic ground
truth: onset, rejection, known delay across 44.1/48 kHz, noise-only, window
rejection, no T7 on failure, clock fit) - **9 OK**.

## 5. Runs

- Corpus: the existing Stage 3 corpus (`stage3_common.CORPUS`), 30 warm runs
  per bucket (short/medium/long) per mode, paired phrase+seed, plus 5 cold
  starts per mode (fresh process, same phrase and seed pairs).
- Same model snapshot `Zyphra/ZONOS3-Mini-hf` `e39d30df...`, same reference,
  same settings, same adaptive pre-roll consumer as Stage 3. Only the playback
  device differs from the Stage 3 benchmark because T7 needs an audible one.
- 180 warm runs + 10 cold runs; **0 harness errors**.
- Warm detection: **166 / 180** (prefix 84/90, baseline 82/90). Cold: 10/10.
- Every detected run satisfies T0 < T5 <= T5b <= T6 < T7 - checked for all
  166, 0 violations, 0 negative T7-T6.

## 6. Results - T7 (ms)

P50 / P90 / P95 / min / max. Source: `t7_aggregate.json` from
`t7_raw.csv` (`stage3/stage3_1_summarize_t7.py`).

| group | runs | failed detection | T7 P50 | P90 | P95 | min | max |
|---|---|---|---|---|---|---|---|
| prefix/short | 28 | 2 | **1448.64** | 1607.19 | 1625.96 | 1290.23 | 1692.83 |
| prefix/medium | 28 | 2 | **1397.88** | 1605.29 | 1641.74 | 1239.52 | 1728.48 |
| prefix/long | 28 | 2 | **1479.24** | 1772.85 | 1859.92 | 1354.92 | 2147.98 |
| baseline/short | 27 | 3 | 2321.12 | 2589.45 | 2747.22 | 1944.04 | 2819.02 |
| baseline/medium | 27 | 3 | 3032.65 | 3387.80 | 3680.79 | 2543.20 | 3784.40 |
| baseline/long | 28 | 2 | 4848.57 | 5166.49 | 5302.58 | 4065.75 | 5678.84 |
| prefix/cold | 5 | 0 | **1533.83** | 1668.50 | 1696.96 | 1445.99 | 1725.42 |
| baseline/cold | 5 | 0 | 2877.54 | 3066.28 | 3114.04 | 2578.54 | 3161.80 |

T7 minus T6 (the acoustic leg: device render + leading near-silence + air +
microphone), P50:

| group | T7-T6 P50 | T7-T5b P50 | T7-T5 P50 |
|---|---|---|---|
| prefix/short | 1041.49 | 1047.48 | 1117.03 |
| prefix/medium | 959.16 | 994.07 | 1062.36 |
| prefix/long | 1055.55 | 1070.67 | 1137.17 |
| baseline/short | 1243.08 | 1275.64 | 1275.65 |
| baseline/medium | 1155.53 | 1175.66 | 1175.67 |
| baseline/long | 1253.59 | 1290.66 | 1290.67 |

All values **MEASURED** (with the ~±30 ms lag resolution of the envelope
correlation and the documented positive bias of the microphone capture).

## 7. Where the time goes (T7-T0 breakdown, P50, ms)

Per-run components (medians; source `t7_raw.csv`,
`stage3/stage3_1_t7_breakdown.py`). Medians are not additive; the last row is
the median of the per-run sum.

| component | prefix/short | prefix/long | baseline/short | baseline/long |
|---|---|---|---|---|
| T2-T0 request accepted -> LM start | 0.0 | 0.0 | 0.0 | 0.0 |
| T3-T2 TTFA (LM prefill -> prefix available) | 306.1 | 314.2 | 1043.0 | 3467.3 |
| T4-T3 decode -> first PCM | 20.1 | 21.0 | 0.0 | 0.0 |
| T5-T4 queue delivery | 0.0 | 0.0 | 0.0 | 0.0 |
| T5b-T5 pre-roll wait | 69.8 | 69.3 | 0.0 | 0.0 |
| T6-T5b device start | 22.2 | 22.0 | 24.5 | 21.0 |
| T7-T6 acoustic leg | 1041.5 | 1055.5 | 1243.1 | 1253.6 |
| **T7-T0** | **1448.6** | **1479.2** | **2321.1** | **4848.6** |

The acoustic leg decomposes as: model leading near-silence (0.27-1.53 s across
the 24 Stage 3 WAVs, median 0.53 - `ESTIMATED` for these seeds, measured on the
same corpus), the wireless speaker's own render latency, < 6 ms air, and the
22 ms microphone capture. The leading silence is a property of the generated
audio; the speaker render latency is the largest single device term.

## 8. Targets

| Target | Result (prefix) | Status |
|---|---|---|
| T7 P50 <= 500 ms | 1397.88-1479.24 | **NOT MET** |
| T7 P90 <= 700 ms | 1605.29-1772.85 | **NOT MET** |
| ~1 s acceptable now | > 1 s in every bucket | **NOT MET** |

These targets are not met on this route, and the pipeline is not the reason:
TTFA + decode + pre-roll + device start is ~0.42 s for the prefix. The acoustic
route alone (T7-T6) is ~1.0 s on the only audible speaker. Meeting 500/700 ms
acoustically needs a low-latency wired output (e.g. the headset once it is
audible) - it cannot be shown with a ~0.5 s-latency wireless speaker plus
0.5 s median leading silence. **No claim is made that the Auraloom latency
problem is solved.**

## 9. Failed detections

14 of 180 warm runs (prefix 6, baseline 8): peaks 0.47-0.79, spread over
`s3_ru_s1`, `s3_ru_m5` (4x), `s3_es_s1` (2x), `s3_es_s3`, `s3_es_m5`, `s3_ru_s3`.
They are kept as failures in the CSV and in the aggregate; T6 was never
substituted. This is an instrument limitation on those takes (weak correlation
against the speaker-distorted envelope), not a pipeline failure: every run
produced playback and T6.

## 10. Limits and unverified claims

1. The route is the Station Max speaker, not the owner's headset - T7 on the
   headset remains **UNVERIFIED** (the headset is acoustically silent to every
   available mic on this machine).
2. Envelope-correlation resolution is ~±30 ms; the null peak is 0.62-0.71, so
   the 0.80 threshold has a modest margin.
3. The microphone capture adds a documented positive bias (~22 ms + block).
4. The leading-silence split is `ESTIMATED` from the Stage 3 WAVs (same corpus,
   different seeds), not measured per run.
5. One speaker, one microphone, one room; the speaker's own DSP shapes the
   envelope.
6. The underruns counted in the T7 runs (92 prefix / 90 baseline warm, 15 cold)
   occur in the cancel-after-measurement path, after the onset; 0 dropped.
   They are reported, not hidden.

## 11. Reproduce

```
# engine python, from 01-ПРОЕКТ/experiments/zonos_prefix_streaming, TEMP on B:
python stage3\stage3_1_route_validation.py --out B:\...\route_validation_final.json
python stage3\stage3_1_t7_benchmark.py --runs 30 --cold 5 \
    --out B:\...\t7_raw.csv --json-out B:\...\t7_aggregate.json
python stage3\stage3_1_summarize_t7.py --json B:\...\t7_aggregate.json
python stage3\stage3_1_t7_breakdown.py --csv B:\...\t7_raw.csv
python -m unittest tests.test_stage3_1_acoustic -v
```

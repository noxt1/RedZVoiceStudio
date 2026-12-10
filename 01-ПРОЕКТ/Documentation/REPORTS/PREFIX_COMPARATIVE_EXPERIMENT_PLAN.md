# PREFIX_COMPARATIVE_EXPERIMENT_PLAN

Pre-registered plan for any future comparative run of prefix streaming against
the installed full synthesis. This document launches nothing: no GPU run, no
hardware session, no listening session.

| Field | Value |
|---|---|
| Document | `REPORTS/PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md` |
| Stream | C - Prefix research (Wave 1) |
| Branch | `wave1-c-prefix-research` |
| Base HEAD | `8de9f63` |
| Date | 2026-12-10 |
| Status | **PLAN - NOT RUN** |
| Existing evidence | Stage 1 / Stage 3 / Stage 3.1 (see `PREFIX_PORTABILITY_MATRIX.md`) |
| Human Listening Gate today | **INCONCLUSIVE** - this plan exists to replace that with a proper sample, not to reinterpret it |

Rules carried from the project:

- `TTFA` is a TTS-internal mark (`T3-T2`); it is never end-to-end latency.
- `T6` (device accepted samples) is never `T7` (first audible sound).
- `SNR`, seam metrics, WER and duration ratios are technical proxies, never
  proof of perceptual quality.
- No Prefix superiority claim may come from timing or proxies. A tie is not
  equality.
- Every benchmark record carries the `I-04` fields (commit SHA, model/revision,
  generation params, hardware, warm/cold, run count, P50/P90/P95, TTFA, T7 or
  `NOT MEASURED`, cadence, underrun/drop, duration, RAM/VRAM).

---

## 1. Hypotheses (fixed before any run)

| ID | Hypothesis | Null | Pass criterion (pre-registered) | Level |
|---|---|---|---|---|
| H1 | Prefix reaches TTFA P50 ≤ 500 ms and P90 ≤ 700 ms per bucket (short/medium/long, RU and ES) when driven through the engine adapter. | TTFA P50 > 500 ms or P90 > 700 ms in any bucket | All buckets pass, n = 30/bucket/mode, paired phrase+seed | L3 |
| H2 | First PCM is ready within 400 ms P50 and 450 ms P90 (full codebooks). | greater | Both pass in every bucket | L3 |
| H3 | Objective quality is not worse than full synthesis: stream-vs-whole SNR P50 ≥ 40 dB, 0 suspicious seams, duration ratio 1.0 ± 0.01, trailing silence never cut, ASR round-trip WER not worse per phrase. | any criterion fails | All criteria, 24 phrases (12 RU / 12 ES) | L3 |
| H4 | Adaptive pre-roll produces 0 real underruns on the real device over N = 30 runs per bucket with honest counters, and start-of-playback P50 ≤ 500 ms. | > 0 real underruns, or hidden underruns, or pre-roll P50 > 500 ms | All three; pre-roll is the current 481-598 ms P50 measured in Stage 3 and may fail the 500 ms bound - that is a result, not a reason to change the bound | L2+L4 |
| H5 | Cancellation through the production token: P95 compute stop ≤ 50 ms, no row delivered after ack, residual PCM accounted, next synthesis always works (8/8 scenarios, 10 repetitions). | any scenario fails | All facts per scenario plus repetition counts | L1+L2 |
| H6 | 60-min checkpointed soak on the production path: 0 underrun, 0 dropped, VRAM drift ≤ 10 MB, RAM growth bounded (< 200 MB) or attributed. | any bound exceeded | All; otherwise record as failed/unknown, never smooth over | L5 |
| H7 | On a wired low-latency output, T7 P50 ≤ 1 s (desired 500 ms) for short/medium/long. | greater | All buckets; otherwise record `NOT MEASURED` for unavailable routes and accept T6 + verified loopback only by owner decision | L4 |
| H8 | Early partial decode (first chunk only) passes a dedicated first-chunk ABX before being enabled. | cannot be shown | Only after H3 passes for full codebooks; default stays off (D-25) | L3+L5 |

H1-H2 restate already-measured prototype numbers as *acceptance* checks for the
engine adapter: the numbers exist on the isolated prototype (306-316 ms TTFA)
and must be re-confirmed behind `I-01`, not assumed.

## 2. Baselines

| Baseline | Role |
|---|---|
| Installed HF full synthesis (`model.generate` whole take + whole decode, same snapshot/reference/seed/text) | primary comparator for H1-H4 |
| Upstream native `77a3baf` runtime | context only; different implementation and reference length - never merged into one percentile |
| Future Auraloom own generator | later; the adapter contract must serve it unchanged |

No XTTS/CPML artifacts are used. No model is downloaded: the pinned snapshot
`Zyphra/ZONOS3-Mini-hf @ e39d30df560125d9c434acd5cb0e83e4c2d64e0d` and the
existing reference voice only.

## 3. Corpus

- Continuity set: the existing Stage 3 corpus (12 phrases, 7 RU / 5 ES,
  short/medium/long, questions, emotions, numbers/dates, names, hard Spanish
  words, punctuation, disfluent text, mixed language).
- Extension for H3: 24 phrases (12 RU / 12 ES) with the same category coverage,
  frozen and SHA-256 hashed before the first run.
- Same phrase + same seed is always paired between modes. Buckets are never
  merged.

## 4. N and metrics

| Phase | N | Metrics (`I-04`) |
|---|---|---|
| Timing (H1, H2) | 30 warm per bucket per mode + 5 cold per mode | TTFA, first PCM, T6, generation, playback complete, chunk sizes, max gap |
| Quality proxies (H3) | 12 phrases (continuity) + 24 (extension), one take each paired | SNR vs whole, seams, duration ratio, trailing silence, ASR round-trip WER |
| Buffer (H4) | 30 runs per bucket | real underruns (callback-based), pre-roll at start, max gap |
| Cancel (H5) | 8 scenarios x 10 | ack, compute stop, rows/decodes after ack, residual PCM, state release, VRAM delta, next synthesis |
| Soak (H6) | 1 x 60 min, checkpointed every 5-10 min | runs, underruns, dropped, errors recovered, VRAM/RAM, CUDA release |
| T7 (H7) | 30 per bucket per mode | T7 via independent microphone, route validation first, failed detections kept |
| Listening (H8 / quality) | ≥ 3 listeners x 12 pairs, all 5 criteria mandatory, plus per-variant confidence | preference, criterion scores, defect notes |

## 5. Analysis rules (pre-registered)

1. Ties are excluded from the sign test and counted separately; both shares
   ("of all pairs", "of decided pairs") are reported.
2. No PASS from fewer than 8 decided pairs per listener and no pooled PASS
   across listeners without a stated model (per-listener results shown first).
3. Exact binomial sign test, two-sided, H0 p = 0.5. p ≤ 0.05 in favour of
   Prefix is required for a positive claim; otherwise the result is
   `INCONCLUSIVE`.
4. Equivalence is not tested by a non-significant sign test: a non-inferiority
   margin must be declared (planned: no more than 40 % of decided pairs lost,
   no critical defect, mean criterion score not lower by > 0.5 on the 1-5
   scale) and analysed separately.
5. Any critical defect (hallucinated content, repeated phrase, skipped part,
   wrong language, systematic cut ending) rejects quality regardless of
   average scores.
6. All post-hoc analyses are labelled exploratory; the pre-registered table is
   not edited after results exist.
7. Every report row states the source file and the evidence label
   (`MEASURED` / `DERIVED` / `ESTIMATED` / `NOT VERIFIED`).

## 6. Stop rules

- Abort a phase on an integrity failure (hash mismatch, missing pair, key
  mismatch) - the result is `BLOCKED`, not retried silently.
- Abort the timing phase if the GPU baseline changes by more than the documented
  contention band between paired runs; record `nvidia-smi` before each block.
- Stop a soak on unrecovered state corruption, but keep the checkpoint and
  report it.
- Stop the listening phase on any critical defect and report quality REJECT.
- Never delete a failed run: failed detections, errors and overflow stay in the
  CSV with a reason.

## 7. Cost estimate

| Phase | Estimate |
|---|---|
| Timing 210 warm + 10 cold runs | ~1-2 h GPU (runs are 3-10 s synthesis + decode) |
| Quality pack + ASR round-trip | ~1 h GPU |
| Cancel scenarios | ~30 min GPU |
| 60-min soak | 1 h wall-clock |
| T7 session (route validation + 180 runs) | ~3-4 h wall-clock + owner present |
| Listening (3 listeners) | ~2-3 h owner time |
| Total | ~2 GPU days in one serialized window + owner sessions |

Costs are `ESTIMATED` from the Stage 3/3.1 run durations; they are not measured.

## 8. Checkpoints and artifacts

- Raw CSV/JSON per block under `B:\Auraloom-BuildWork\tmp\<unit>\` (TEMP/TMP
  override), committed summaries only.
- Each block records `nvidia-smi`, running processes and the model/reference
  hashes.
- Final aggregate JSON + a metrics table per phase; failed records kept.

## 9. Experiment isolation (`I-06`)

The harness must be fully disableable and must never be imported by production:

- Environment switch `AURALOOM_PREFIX_EXPERIMENT` (`0`/`1`, default `0` = off);
  when off, no model load, no output, immediate clean exit.
- The experiment package lives outside production import paths; an L1 test
  asserts no production module references it (pattern already proven by
  `test_no_production_reference` in Stage 1/3).
- Own temp output directory; never user data (`%LOCALAPPDATA%\Auraloom`).
- No weights copied into the repository.
- Runs use the engine interpreter, never the GUI suite interpreter.

## 10. Expected evidence per test level

| Level | What this plan could prove | What it never proves |
|---|---|---|
| L1 | Adapter contract, cancel checkpoints, switch isolation | anything about audio |
| L2 | Chunk assembly, cancel/flush, backpressure with `FakeTTSBackend` | real model behaviour |
| L3 | H1-H3, H5 timing on the pinned GPU | audible start, device behaviour |
| L4 | H4 device underruns, H7 T7 on a real route | general quality |
| L5 | H6 soak, H8/quality listening | population-level quality from one listener |

No level substitutes for the one below it. A green L2 never raises an L4
claim.

## 11. What would change the current verdict

- Human gate: only a multi-listener, criterion-complete study with a
  pre-registered model can move `INCONCLUSIVE` to PASS or FAIL.
- T7: only a wired low-latency output (or an owner decision to accept T6 +
  loopback) can close the audible-start question.
- Production readiness: only the full engine migration (M3-M6) plus H1-H6 can.

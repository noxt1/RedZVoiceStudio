# STAGE3_1_FINAL_REPORT

Stage 3.1: human quality validation and physical T7 measurement for the Zonos
prefix-streaming prototype. Research only - no production code, no main audio
path, no Streaming Engine, queues, IPC, ASR/MT/TTS/Playback changes.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE3_1_FINAL_REPORT.md` |
| Date | 2026-12-10 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch | `research/stage3-1-zonos-human-t7-validation-2026-12-10` |
| Branch created from | `43431fb` (Stage 3 docs; descendant of code `edc1682`, base `6ed3ec0`) |
| Commits on this branch | `7657fcf` (listening pack, protocol, results form), `f56bf3e` (T7 harness), this report commit |
| `main` | `9fc19e4` - not touched; no push, no merge, no cherry-pick |
| Production code | unchanged |

Why the branch was created from `43431fb` and not `edc1682`: `43431fb` is a
descendant of `edc1682` and keeps the Stage 3 documentation; all three commits
were verified to exist locally before starting.

## 1. Part A - blind listening pack (owner-run)

- Pack `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_pack\`: 24 WAV
  (12 pairs, Stage 3 corpus reused, byte-for-byte copies - no normalization,
  compression or EQ, no loudness alignment because no objective rule was
  pre-defined), neutral random ids, shuffled pair order and X/Y order.
- Key `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_key.csv` - **outside**
  the pack. Pack manifest `listening_pack_sha256.txt`.
- Protocol `STAGE3_1_HUMAN_LISTENING_PROTOCOL.md`; empty form
  `STAGE3_1_HUMAN_LISTENING_RESULTS.md` (the owner fills it; the agent cannot
  hear and did not fill any score).
- **Human quality: UNVERIFIED.** No PASS is claimed from objective metrics
  (SNR 46.7-53.3 dB and ASR round-trip WER 0.0 are proxies only).

## 2. Part B - real T7

Full detail: `STAGE3_1_T7_MEASUREMENT_REPORT.md`. Summary:

- Route: Station Max speaker -> air -> fifine microphone (the only audible
  physical output; the owner's Nari headset is acoustically silent to every
  mic, verified). Chirp detected at 4 levels (0.947-0.969), known 250 ms delay
  measured as 246.4 ms, null on room silence 0.62-0.71, capture clock fitted to
  `perf_counter` (residual p95 1.0-1.8 ms).
- 180 warm runs (30 per bucket per mode, paired) + 10 cold starts; 166/180
  warm and 10/10 cold detected acoustically; 14 failed detections kept as
  failures (T6 never substituted); 0 harness errors.
- **T7 P50 (real sound), Prefix:** short **1448.6 ms**, medium **1397.9 ms**,
  long **1479.2 ms** (P90 1605-1773); cold 1533.8 ms.
  **Baseline:** short **2321.1**, medium **3032.7**, long **4848.6 ms**;
  cold 2877.5 ms.
- Prefix is faster to real sound by **872 ms (short), 1635 ms (medium),
  3370 ms (long)**, cold 1344 ms (P50).
- Targets T7 P50 <= 500 / P90 <= 700 / ~1 s acceptable: **NOT MET**. The
  pipeline contributes ~0.42 s (TTFA 0.31 + decode 0.02 + pre-roll 0.07 +
  device start 0.02); the acoustic route alone (T7-T6) is ~1.0 s, dominated by
  the wireless speaker plus 0.3-1.5 s of model leading near-silence.
  **The Auraloom latency problem is not claimed solved.**

## 3. Part C - Baseline vs Prefix comparison

| Metric | Baseline | Prefix | Source | Status |
|---|---|---|---|---|
| TTFA P50 ms (short/med/long) | 985.74 / 1743.60 / 3464.94 | **307.19 / 305.98 / 315.66** | `stage3/results/ab_summary.json` | MEASURED |
| TTFA P90 ms | 1319.42 / 2368.94 / 3714.19 | **314.25 / 314.14 / 330.45** | same | MEASURED |
| First PCM P50 ms | = TTFA | 328.32 / 325.76 / 336.25 | same | MEASURED |
| T6-T5b P50 ms (VB-CABLE) | 25.70 / 17.25 / 24.88 | 17.22 / 16.55 / 17.67 | same | MEASURED |
| T6-T5b P50 ms (T7 route) | 24.5 / 27.6 / 21.0 | 22.2 / 24.2 / 22.0 | `t7_raw.csv` | MEASURED |
| **T7 P50 ms** | **2321.1 / 3032.7 / 4848.6** | **1448.6 / 1397.9 / 1479.2** | `t7_aggregate.json` | MEASURED (Station Max route; 14 failed detections) |
| T7 P90 ms | 2589 / 3388 / 5166 | 1607 / 1605 / 1773 | same | MEASURED |
| Underruns (Stage 3 A/B) | 0 | 0 | `ab_summary.json` | MEASURED |
| Underruns (T7 runs, warm) | 90 | 92 | `t7_aggregate.json` | MEASURED - post-onset cancel path |
| Dropped samples | 0 | 0 | both | MEASURED |
| Seam defects (objective) | - | 0 suspicious / 12 | `stage3/results/quality_pack.csv` | MEASURED (technical) |
| Seam defects (audible) | - | - | listening form | **UNVERIFIED** |
| Human score / preference | - | - | `STAGE3_1_HUMAN_LISTENING_RESULTS.md` | **UNVERIFIED** |
| Cancellation (8 scenarios) | - | 8/8 PASS | `stage3/results/cancellation_summary.json` | MEASURED |
| Post-cancel VRAM delta | - | 0.0 MB in 8/8 | same | MEASURED |

## 4. Part D - stability and integrity

- Stage 3 `checksums.sha256`: **27/27 files match** - Stage 3 code, tests and
  results unchanged by this unit.
- Listening pack: **24/24 WAV byte-identical** to the Stage 3 source WAVs.
- No new harness errors: 0 errors in 180 warm + 10 cold T7 runs.
- The prototype code and environment are unchanged, so **no new 30-minute
  soak was run**; the Stage 3 soak (`G39`) remains the stability evidence for
  the unchanged prototype. The new T7 harness is measurement-only code and
  does not alter the Stage 3 results.
- Unit tests: `tests.test_stage3_1_acoustic` 9/9 OK (synthetic ground truth).
  Stage 3 tests were not rerun because no Stage 3 file was modified (proven by
  the checksums).

## 5. Verdict

**Verdict: B NEEDS WORK.**

Concrete technical conclusion: the prefix pipeline is objectively sound and
substantially faster to real sound (0.9-3.4 s), but acoustic start on this
machine is ~1.4-1.5 s P50 for the prefix, above every T7 target, because the
only audible output route (wireless speaker + microphone) costs ~1.0 s by
itself plus the model's leading silence; and the perceptual quality gate is
still unheard. This does not reject the prefix approach - it says the
remaining gap is in the output route and the human gate, not in the TTS
pipeline.

Alternative to reach A: (1) the owner listens to the pack and accepts or
rejects the quality; (2) either accept T6 + verified loopback as the ceiling
on this machine by explicit owner decision, or repeat T7 on a low-latency
wired output (the headset) once it is acoustically available; (3) then
integrate behind the existing `TtsBackend` interface per the Stage 3
architecture review - not beside it.

## 6. Remaining UNVERIFIED

1. Human listening / preference / seam audibility - needs the owner.
2. T7 on the owner's actual headset (acoustic route unavailable here).
3. T7 on the real production route (VB-CABLE -> game -> headset) - never measurable end-to-end without the game.
4. The exact leading-silence split per run (ESTIMATED from the corpus WAVs).
5. The pre-existing `0xC0000005` full-suite crash - untouched, separate ticket.

## 7. Artifacts

Repository: `STAGE3_1_HUMAN_LISTENING_PROTOCOL.md`,
`STAGE3_1_HUMAN_LISTENING_RESULTS.md`, `STAGE3_1_T7_MEASUREMENT_REPORT.md`,
`STAGE3_1_FINAL_REPORT.md`, `stage3/stage3_1_*.py`,
`tests/test_stage3_1_acoustic.py`.

On `B:\Auraloom-BuildWork\tmp\stage3-1-t7\`: listening pack + key, `t7_raw.csv`,
`t7_aggregate.json`, `logs/t7_run.log`, `route_validation_final.json`,
`null_test.json`, cold JSONs, `STAGE3_1_SHA256_MANIFEST.txt` (51 old + 72 new
hashes).

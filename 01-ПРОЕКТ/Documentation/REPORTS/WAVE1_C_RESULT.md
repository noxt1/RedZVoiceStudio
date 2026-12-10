# WAVE1_C_RESULT

Result of Stream C (Prefix research), Wave 1.

| Field | Value |
|---|---|
| Package | `C_PREFIX_RESEARCH` |
| Branch | `wave1-c-prefix-research` |
| Base SHA | `8de9f63` (`docs(plan): record Stage 3.1 human gate INCONCLUSIVE and prepare four agent streams`) |
| Final SHA | content commit `c6962f9`; this header line is updated in the following commit (a commit cannot contain its own SHA) |
| Date | 2026-12-10 |
| Scope | Documentation only: no production code, no integration, no GPU run, no listening session |
| Human Listening Gate | **INCONCLUSIVE** - quoted, never upgraded to a Prefix advantage |

## Deliverables

| File | Content |
|---|---|
| `REPORTS/PREFIX_PORTABILITY_MATRIX.md` | Technical analysis, four-category evidence classification, portability map, proposed adapter interface |
| `REPORTS/PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md` | Pre-registered hypotheses H1-H8, baselines, corpus, N, metrics, stop rules, cost, checkpoints, `I-06` switch |
| `REPORTS/PROPOSAL_prefix_backend_attachment.md` | Proposal to the coordinator and Stream B for `I-01`/`I-02`/`I-03` capability additions and the attachment point |
| `REPORTS/WAVE1_C_RESULT.md` | This file |

## Matrix summary

Four evidence categories over 56 atomic result items:
**(1) measured 31, (2) tested-not-E2E 6, (3) not proven 10, (4) refuted/limited 9.**

Portability:

- **Portable to Auraloom's own engine**: row-driven incremental generation with
  hold-back/ramp, stateful decode, frame-aligned chunks with finish/flush,
  adaptive pre-roll policy, cancellation contract, T0-T9 metrics contract,
  soak/fault harness pattern, quality proxy suite, experiment isolation.
- **Zonos-bound**: the HF iSTFT/ConvNeXt/MOSS/quantiser port, upstream
  `PrefixDecoder`/`IstftHeadStream`/`ResamplerStream`, Zonos row geometry,
  early partial-frame decode semantics, and all absolute numbers.
- **Needs another architecture**: T7 targets on the current wireless route,
  prefix inside the production path (scheduler/buffer/single playback
  owner/ack credit), credit backpressure, early decode in the product,
  cross-model generator streaming, multi-listener quality validation.
- **May affect quality**: incremental decode, early partial decode (first
  chunk), ramp boundaries, +9-12 % generation cost, adaptive pre-roll, final
  chunk cap, model leading silence.
- **Needs a separate benchmark**: perceptual quality, production-route T7,
  wired-output T7, 60-min soak/RAM budget, other voices/languages/GPUs,
  scheduler behaviour in the real path, other codecs, E2E latency.

## Comparative plan summary

H1 TTFA ≤ 500/700 ms per bucket through the adapter; H2 first PCM ≤ 400/450 ms;
H3 objective non-regression (SNR ≥ 40 dB, 0 seams, duration 1.0, trailing
silence kept, WER not worse); H4 0 real underruns and honest counters;
H5 cancel P95 ≤ 50 ms with accounted residual; H6 60-min soak bounded;
H7 T7 ≤ 1 s on a wired output; H8 early decode only after a separate ABX.
Pre-registered analysis: ties excluded, exact sign test, ≥ 8 decided pairs,
no equivalence from a non-significant test, critical defect rejects quality.

## Numbers not re-measured

No number was re-measured in this wave. All cited numbers come from the Stage
1/3/3.1 reports and result files; the summary JSON values were checked against
`stage3/results/ab_summary.json` (TTFA, first PCM, T6 delay, generation).

## Checksums proof

- Stage 3 `checksums.sha256`: 27/27 content hashes match after LF normalisation
  of the checkout; the differing files are exactly the Git CRLF-normalised
  text files (verified on samples), all result CSV/JSON match byte-for-byte.
- Human gate `integrity_manifest.sha256`: 14 files; all match except five
  EOL-normalised text copies; for `blind_results.csv` and `decoded_results.csv`
  the originals under `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_results\`
  hash exactly to the manifest values and are content-identical to the repo
  copies after LF normalisation.
- No file in `stage1*`, `stage3/**`, `stage3_1_human_gate/**` or
  `stage3_1_blind_player/**` was modified (`git status` clean at the end).

## What remains unverified

1. Perceptual quality: human gate `INCONCLUSIVE` (2 Prefix, 0 Baseline,
   10 ties, p = 0.5, 1/120 scales, one listener).
2. T7 on the owner's headset and on the production route.
3. Full product-suite regression with Prefix integrated (and the pre-existing
   `0xC0000005` crash, which is not caused by the prototype).
4. RAM +106.5 MB attribution; 60-min soak.
5. Early partial decode perceptual value.
6. Generalisation to other hardware, voices, languages, listeners.

## Coordinator requests

1. Freeze or amend `I-01`..`I-03` against
   `PROPOSAL_prefix_backend_attachment.md` (capability fields, cancel receipt,
   attachment point behind `TtsBackend.stream`).
2. Confirm `I-06` as `AURALOOM_PREFIX_EXPERIMENT` (default off, no production
   import) for any future harness.
3. Keep the Human Listening Gate `INCONCLUSIVE`; approve a multi-listener
   study before any quality claim.
4. Owner decision on a wired low-latency output before any T7 target claim.

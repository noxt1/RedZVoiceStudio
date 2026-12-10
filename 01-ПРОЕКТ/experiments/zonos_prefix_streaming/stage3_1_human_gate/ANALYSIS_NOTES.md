# ANALYSIS_NOTES - how to read the Stage 3.1 human listening gate

## What the test measures

For 12 phrases, a blind A/B comparison of two ways of synthesizing the same
text with the same model, reference and seed:

- **Baseline** - installed HF full synthesis (`model.generate` whole take);
- **Prefix** - prefix stream (row-driven LM + incremental stateful decode).

The listener hears A then B (any number of replays), may score five 1–5
criteria per variant, and states one overall outcome per pair (A, B, tie, or
"both unacceptable"), with confidence and a free-text comment. Pair order and
X/Y assignment are seeded and fixed; the key is outside the pack and was
revealed only after all 12 pairs were completed.

What it produces is a **subjective preference and remarks of one listener on
one 12-pair pack** - a screening signal, not a measurement of audio quality.

## What it does NOT measure

- Objective quality: SNR, spectral distance, seam discontinuity, duration or
  loudness - the player does no audio analysis.
- MOS or any validated perceptual scale: the criteria are optional ad-hoc 1–5
  ratings, and in this session only **1 of 120** was filled.
- Intelligibility under a controlled protocol (no transcripts, no error
  counts, no noise conditions).
- Latency or real-time behaviour (measured separately; the T7 route numbers
  are in `STAGE3_1_T7_MEASUREMENT_REPORT.md` and are not part of this gate).
- Robustness across voices, references, languages, hardware or listeners -
  one listener, one session, one pack, one volume setting.
- Seam audibility specifically: the player's five criteria do not include a
  seam criterion, and the listener skipped all criteria anyway.
- Anything about the production route (VB-CABLE → game → headset).

## The 12-pair sample limit

Twelve pairs with a single listener give very wide uncertainty. Ten of the
twelve pairs were ties, so only **two** decided pairs remain for any preference
statement. With 2/2 decided pairs the exact two-sided sign-test p is **0.5** -
the data are fully compatible with "no preference" under the stated model, and
with almost any preference rate. A 12-pair single-listener session cannot
establish a perceptual advantage, and it cannot establish equivalence either:
the confidence interval around the preference share is enormous.

## Why a tie is not proven equality

A tie means *the listener did not state a preference* in that pair. It can mean
the files sounded the same, but also that the listener was unsure, tired,
distracted, focused on different aspects, or that the defects traded off.
A tie is absence of a decision, not evidence that the two variants are
perceptually identical. Ten ties are therefore not "10 proofs of equality".

## Why no explicit preference does not prove no audible difference

The listener is not a calibrated detector. A defect can be audible but not
decisive (e.g. the "swallowed letters" or "relaxed intonation" remarks in the
ties), or inaudible on one pair and audible on another with different content.
Conversely, a stated preference can come from one salient detail rather than
overall quality. Preference data say something about *this listener's overall
impression*, not about physical identity or difference of the audio.

## Which conclusions are admissible now

- The session is complete and intact: 12/12 pairs decided, 12/12 timestamps,
  A and B present everywhere, no duplicates, no corrupted ratings.
- Both explicit preferences went to Prefix (2), none to Baseline (0); 10 ties.
- No critical defect was reported by the listener.
- All criterion-level quality claims are **not supported**: 1 score in total.
- Per-mode defect claims are **not supported**: no comment names A or B, and
  ties have no winner to attribute to.
- Human Listening Gate: **INCONCLUSIVE**; no proven perceptual advantage.

## Which conclusions are premature

- "Prefix is perceptually better / significantly better."
- "Prefix and Baseline sound the same" (equivalence is not tested either).
- "Prefix is production-ready" or "the quality risk is cleared."
- "Prefix has better intonation / intelligibility / fewer artifacts."
- "The listener found no defects, therefore there are none."
- "2/2 decided pairs generalize to other listeners or other voices."

## INSUFFICIENT EVIDENCE

The preference data (2 Prefix, 0 Baseline, 10 ties, one listener) are
**INSUFFICIENT EVIDENCE** to accept or reject a perceptual difference between
Prefix and Baseline. Neither a PASS nor a FAIL would be honest on this data;
the gate is INCONCLUSIVE.

## The gate rule used in `human_gate_summary.json`

`check_human_gate.py` applies a deliberately conservative, documented rule:

| Condition | Gate |
|---|---|
| any integrity check fails | `BLOCKED` |
| Baseline wins more often than Prefix | `FAIL` |
| ≥ 8 decided pairs **and** one-sided exact sign-test p ≤ 0.05 in favour of Prefix | `PASS` |
| anything else | `INCONCLUSIVE` |

This session has 2 decided pairs → `INCONCLUSIVE`, and
`production_integration_supported = false`. The rule is a reproducibility aid,
not a validated release criterion; even a future `PASS` from it would be a
preference signal that still needs objective metrics and more listeners.

## Background reading

- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md` -
  pre-declared protocol and interpretation rules.
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_HUMAN_LISTENING_RESULTS.md` -
  the owner's empty form (kept; this package does not modify it).
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_FINAL_REPORT.md` - technical T7
  results and the pre-existing `UNVERIFIED` human gate.
- `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3_1_blind_player/` -
  the player (not modified by this package).

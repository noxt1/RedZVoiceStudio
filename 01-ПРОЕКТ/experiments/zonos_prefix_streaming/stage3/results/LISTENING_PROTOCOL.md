# Stage 3 blind listening protocol (Zonos prefix streaming vs full synthesis)

Status of the human evaluation: **UNVERIFIED** - no human has listened yet.
The pack is prepared; this protocol is what the owner must run.

## What is compared

For each phrase, one pair of WAV files:

- one file is the installed HF **full synthesis** (`model.generate` whole take),
- the other is the **prefix stream** (incremental decode, full codebooks),
- both use the same model snapshot `Zyphra/ZONOS3-Mini-hf`
  `e39d30df560125d9c434acd5cb0e83e4c2d64e0d`, the same reference
  (`B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav`) and the same seed.

The A/B order is randomized per pair; `key.csv` in the pack directory maps the
files. Do not open it before rating.

## Procedure

1. Use headphones or the monitor speakers, fixed comfortable volume; do not
   change volume between pairs.
2. For each pair: play A, then B, then A again if unsure (max 3 listens per file).
3. Rate each file independently, then the pair.
4. Record everything in a CSV with the sample number only (no file names).

## Rating form (per file)

| Field | Scale |
|---|---|
| intelligibility | 1 (unintelligible) .. 5 (perfect) |
| naturalness / prosody | 1 (robotic) .. 5 (natural) |
| missing words | yes / no (which) |
| repeated words | yes / no |
| hallucinated content | yes / no |
| clicks / glitches at seams | yes / no (where) |
| cut ending | yes / no |
| wrong intonation (question read as statement etc.) | yes / no |
| Spanish naturalness (es only) | 1 .. 5 |

Per pair: preference A / B / tie, and confidence 1..3.

## Acceptance rule (pre-declared)

The streaming output **fails acceptance** if any of these holds:

- any pair shows a missing word, a cut ending, or an audible click in the
  streamed file;
- the streamed file is preferred less than 40 % of pairs (i.e. full synthesis
  wins more than 60 %), or median intelligibility is lower by >= 1 point;
- question intonation is wrong in the streamed file when correct in the full one.

Otherwise it passes quality for this corpus. This is a recommendation input,
not a release decision.

## Analysis

After rating, join with `key.csv`, compute per-pair preference counts,
per-file mean scores and the failure flags. Report both raw ratings and the
joined table; keep the ratings file with the pack (outside the repo).

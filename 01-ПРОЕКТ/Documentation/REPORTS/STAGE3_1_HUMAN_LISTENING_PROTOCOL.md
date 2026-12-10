# STAGE3_1_HUMAN_LISTENING_PROTOCOL

Blind A/B listening protocol for the Stage 3 prefix-streaming prototype.
Owner-run; the agent cannot hear and never fills in the scores.

| Field | Value |
|---|---|
| Document | `REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md` |
| Date | 2026-12-10 |
| Branch | `research/stage3-1-zonos-human-t7-validation-2026-12-10` |
| Source corpus | the existing Stage 3 corpus (`stage3_common.CORPUS`), 12 phrases - no new corpus |
| Source audio | Stage 3 quality pack `quality-20261210T050728Z-eca6d908` (`B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix\runs\...\quality_pack\`) |
| Listening pack | `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_pack\` (24 WAV + pairs.csv + LISTEN_README.txt) |
| Key (not in the pack) | `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_key.csv` |
| Pack manifest | `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_pack_sha256.txt` |
| Builder | `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3/stage3_1_listening_pack.py` (seed 20261210) |
| Human result | **UNVERIFIED** - nobody has listened yet |

## 1. What is compared

For each of 12 texts, a pair of WAV files: one is the installed HF **full
synthesis** (baseline, `model.generate` whole take + whole decode), the other is
the **prefix stream** (row-driven LM + incremental stateful decode). Same model
snapshot `Zyphra/ZONOS3-Mini-hf` `e39d30df...`, same reference, same seed, same
text.

The WAVs are copied byte-for-byte from the Stage 3 pack. **Nothing was
normalized, compressed or EQ-ed**, and no loudness alignment was applied -
there was no pre-declared objective loudness rule for this pack, so the audio
is exactly what the two synthesis modes produced.

File names are neutral random ids. Pair order and the X/Y position inside each
pair are randomized. The mode mapping is only in the key file, which is kept
outside the listening package.

## 2. Preparation

1. Normal headphones (the owner's usual listening setup), comfortable volume,
   set once and **not changed between pairs**.
2. Close the key file; do not read `listening_key.csv` before rating.
3. Open `STAGE3_1_HUMAN_LISTENING_RESULTS.md` and fill one block per pair.

## 3. Procedure per pair

1. Open `pairs.csv` (in the pack) - it lists pair N with files X and Y.
2. Play X fully, then Y fully. If unsure, replay once (max 3 listens per file).
3. Rate each file independently (section 4), then state the pair preference.
4. Write defect notes for anything you hear (section 5).

## 4. Scoring form (per file, 12 pairs x 2 files)

| Field | Scale |
|---|---|
| naturalness | 1 (robotic) .. 5 (natural) |
| intonation / stress | 1 (wrong, flat) .. 5 (correct, expressive) |
| intelligibility | 1 (unintelligible) .. 5 (perfect) |
| seam smoothness | 1 (audible break) .. 5 (no seam audible); n/a if no seam |
| no clicks / artifacts | 1 (many) .. 5 (none) |
| sentence-ending completeness | PASS / FAIL |

Per pair, after both files:

| Field | Value |
|---|---|
| preferred | X / Y / no difference |

The preference is recorded as X or Y - the key maps it to Baseline/Prefix
afterwards. Do not try to guess the mode from the sound.

## 5. Defect notes (per file, free text + checklist)

- cut words / truncated ending
- repeated words or syllables
- missing parts of the sentence
- unnatural pauses
- timbre change at seams
- metallic / robotic
- changed pronunciation
- other

## 6. Interpretation rules (pre-declared, before any score exists)

A pair or the pack is **not PASS** if any of these holds - an average score
alone never yields PASS:

1. any systematic cut ending (the same defect in several pairs);
2. any repeated seam defect (clicks, breaks or timbre jumps at seams in more
   than one pair for the same mode);
3. any intelligibility loss (a word missing/unintelligible that the other
   file renders);
4. any critical defect: hallucinated content, repeated phrase, skipped
   sentence part, wrong language;
5. preference: the streamed file must not lose clearly - if it wins fewer
   than 40 % of decided pairs, that is a fail signal, not an automatic reject,
   but it must be explained.

The final verdict stays **UNVERIFIED** until the owner has filled the results
file. If the prefix stream is audibly worse, the Stage 3.1 verdict becomes
REJECT for quality regardless of latency.

## 7. Analysis after filling

Join the ratings with `listening_key.csv` (pair, file id -> mode), compute per
mode mean scores, preference counts and failure flags, and append the joined
table to `STAGE3_1_HUMAN_LISTENING_RESULTS.md` (section "joined analysis").
The key stays outside the pack; ratings stay with the pack.

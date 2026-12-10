# NEXT_STAGE_INSTRUCTION - Stage 6

Exact instruction to hand to the next subagent. Stage 6 is the human
listening gate; it is NOT part of Stage 5.

## Branch and base

- Start from the Stage 5 tip of
  `integration/stage5-full-pipeline-validation-2026-12-11` (record its SHA
  with `git rev-parse HEAD` before branching; verify it exists locally).
- New branch: `integration/stage6-human-listening-gate-2026-12-12` from that
  SHA. Never `main`, no push/merge, no branch deletion, no history rewrite.
- Read first: `Documentation/README.md`, `AGENTS.md`,
  `experiments/stage5_full_pipeline_validation/READINESS_DECISION.md`,
  `LATENCY_BUDGET.md`, `PHYSICAL_T7_VALIDATION.md`,
  `Documentation/REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md`.

## Goal

Run the blind human listening gate for the current Zonos prefix streaming
output against baseline, with the owner as listener, and turn the Stage 3.1
`INCONCLUSIVE` into a real `PASS` or `FAIL` - or keep it `INCONCLUSIVE` with
the reason. Subjective quality is the owner's judgement; the agent only
prepares, anonymizes and records.

## Steps

1. Build a fresh blind pack from the Stage 5 pre-roll configuration
   (250 ms) and the no-pre-roll configuration, plus baseline whole-clause:
   same 36 texts, same reference voice, randomized A/B order, key kept out of
   the listening directory. Reuse `stage4_quality.py`/`quality_pack.py`
   machinery, do not invent a new scale.
2. Include the underrun question: 6 pairs where only the pre-roll differs;
   the listener must not know which is which.
3. Owner listens and fills the scores CSV (MOS-style plus preference and
   any "gaps/clicks" notes). No agent may fill or infer scores.
4. Analyse: preference counts, per-bucket breakdown, inter-clip
   consistency, and explicit separation of quality vs latency preference.
5. Verdict: `PASS` only with the owner's completed scores and a stated
   criterion; `FAIL` if baseline is preferred beyond that criterion;
   otherwise `INCONCLUSIVE` with the exact reason.
6. Update `AUDIO_QUALITY` results in the Stage 6 package and
   `Documentation/TEST_RESULTS.md` (only significant results), `CHANGELOG.md`.
7. Deliverables: `experiments/stage6_human_listening/` README,
   PROTOCOL, SCORES, ANALYSIS, READINESS_DECISION, results with SHA-256.
   Raw WAVs/scores stay on B:.

## Constraints

- Keep the real ZONOS3-Mini, prefix streaming, timestamp contract and
  cancellation.
- Do not change the generation algorithm, conditioning or audio path in the
  same commit as the listening analysis.
- Do not tune the pack to favour one mode; do not disclose the key.
- T7 remains `UNVERIFIED` unless the route is proven - never substitute T6.
- R-03 stays `BLOCKED`; a full-suite run must report crashes honestly.

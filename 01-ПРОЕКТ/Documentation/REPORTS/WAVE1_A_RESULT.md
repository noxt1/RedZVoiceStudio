# WAVE1_A_RESULT

Stream A (voice generation) result for Wave 1. Short report; supersedes
`REPORT_A.md` for this wave.

| Field | Value |
|---|---|
| Branch | `wave1-a-voice-generation` |
| Worktree | `B:\Auraloom-Wave1\a` |
| Base SHA | `8de9f63` |
| Final SHA | This commit — `git log -1 --format=%h` on the branch |
| Date | 2026-12-10 |
| Agent | Stream A (Voice Generation), subagent |

## 1. What was specified

Two new documents under `01-ПРОЕКТ/Documentation/REPORTS/`:

- `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` — mechanism specification of the
  clean-room generator backend: AR generation, voice conditioning, speaker
  representation and latent state, conditioning cache/reuse, model-dependent
  vocoder, incremental generation, hand-off of the intermediate representation
  to the Streaming Engine. Each mechanism carries purpose, inputs/outputs,
  implementation status, evidence, limits, expected time/memory cost and
  unknowns.
- `VOICE_ENGINE_CONTRACTS.md` — formal contracts `C-GEN-01`, `C-COND-01`,
  `C-LAT-01`, `C-VOC-01`, `C-IO-01` with invariants and failure modes, plus the
  `I-07` proposal (generator capabilities + conditioning artifact schema).

No mechanism is claimed as implemented in Auraloom's own engine. The only
local streaming evidence is the Zonos Stage 1 prototype, labelled external.
No code, weights or CPML artifacts were copied or created.

## 2. Technical decisions needing coordinator approval

1. **PCM-only hand-off.** The intermediate representation (latents, KV cache,
   vocoder state) stays inside the backend; `I-02` carries PCM chunks and
   metrics. Engine-side vocoding is explicitly not requested.
2. **`I-07` proposal.** Capability descriptor with conservative defaults
   (`suspend_resume: NONE`, `early_partial_decode: OFF`, `latent_handoff:
   PCM_ONLY`); unknown capabilities degrade to the safe default.
3. **Conditioning artifact schema.** `reference.sha256` proposed optional;
   cache default 4 entries / 512 MB is a policy parameter because it may exceed
   the remaining ≤ 6 GB TTS envelope.
4. **Vocoder ownership.** The vocoder is model-dependent and belongs to M-25
   in the backend, never to `auraloom_stream`.

## 3. Open questions

- `U-06`: does a conditioning artifact survive a backend reload?
- `U-07`: can generation suspend mid-clause without losing state?
- `U-19`: is stateful vocoding perceptually identical to whole decode?
- `flush` semantics in `I-02`/`I-03` (CR-A-01, Stream B owns it).
- Engine-process RAM budget is not set.
- Speaker-encoder choice and licence (`VC-03`, `U-10`/`U-11`).

## 4. Blockers

None for this wave. The final `I-01`/`I-02` schemas are owned by Stream B and
are not present in this worktree; the contracts are written against the
plan-level definition and must be reconciled at Gate 1. No interface was
edited; no `PROPOSAL_<topic>.md` was needed because no change to `I-01`..`I-06`
is requested.

## 5. Commands and checks

- `git rev-parse --short HEAD` → `8de9f63`; `git branch --show-current` →
  `wave1-a-voice-generation` (verified before work).
- `git diff --check` → run before commit; no whitespace errors.
- Tests: none run; this is a documentation-only change and no code exists.

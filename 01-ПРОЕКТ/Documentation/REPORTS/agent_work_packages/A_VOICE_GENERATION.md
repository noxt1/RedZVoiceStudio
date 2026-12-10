# Work Package A - XTTS Architecture / Voice Generation (clean-room)

| Field | Value |
|---|---|
| Package | `A_VOICE_GENERATION` |
| Stream | A - Voice generation: clean-room implementation of architectural principles |
| Status | **PREPARED - NOT LAUNCHED** (this file is a plan, not a started agent) |
| Proposed branch | `research/voice-generation-cleanroom-2026-12-10` |
| Proposed worktree | `..\wt-voice-generation` (sibling of the repository; never a second checkout of the same files) |
| Base | `1bd96ede6560c2ef98407bfc543d2bb50c4a8f32` or the coordinator's integration branch at launch |
| Owner | one agent (Stream A) |
| Concurrent agents | max 1 in this stream; global max 4 across all streams |
| Depends on | Stream B interface freeze `I-01` (`TTSBackend` protocol + capabilities); Stream D `I-05` (test levels) |
| Provides | `I-07` generator capability descriptor + conditioning artifact schema proposal |
| Blocks | B's generator-adapter acceptance (L2/L3); C's generator-to-engineering interface experiments |

## 1. Mission

Turn the clean-room principles already written in the Stage 2 specification into
an implementable generator-side specification and, only if approved, a
proof-of-principle prototype that speaks Auraloom's own interface. The result is
not "an XTTS clone": it is a documented set of **proven principles**, **unknowns
and risks**, a **generator backend specification**, and **contracts** for AR
generation, conditioning, latent representation and vocoder.

Study first: `AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md` (M-01..M-28,
P-01..P-28, U-01..U-22, SR/CR/VC/MR requirements),
`STAGE_2_ARCHITECTURE_REVIEW.md` (3 P0, 5 XTTS-specific principles,
28 module verdicts), `STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md` (absorption
contract, played_ms provenance, cancel-before-switch).

## 2. Inputs

Canonical (repository):

- `01-ПРОЕКТ/Documentation/REPORTS/AURALOOM_VOICE_ENGINE_TECHNICAL_SPEC.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_2_ARCHITECTURE_REVIEW.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`
- `01-ПРОЕКТ/Documentation/REPORTS/OVERNIGHT_STREAMING_TTS_RESEARCH.md`
- `01-ПРОЕКТ/Documentation/LEGAL/README.md`, `MODEL_LICENSES.md`,
  `LICENSE_DECISIONS.md`
- `01-ПРОЕКТ/tools/tts_backends.py` (read-only: the existing backend contract)
- `01-ПРОЕКТ/experiments/zonos_prefix_streaming/` (read-only: measured streaming
  precedent)

Provisional research (outside git; never project state):

- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_ARCHITECTURE_AND_REIMPLEMENTATION.md`
- `B:\Auraloom-TTS-Research-2026-12-08\XTTS_LICENSE_AND_RIGHTS_AUDIT.md`
- `B:\Auraloom-TTS-Research-2026-12-08\AURALOOM_STREAMING_ENGINE_ARCHITECTURE.md`

## 3. Scope (in)

1. **Principles register** - every P-01..P-28 with evidence class
   (`public fact` / `local measurement` / `hypothesis`), whether it is an
   XTTS-specific choice or a family-level property, and the ablation needed
   before adopting it.
2. **Unknowns triage** - every U-01..U-22 with priority, category, blocking
   question, cheapest closure experiment (or "owner decision"), and stage.
3. **Generator backend specification** - capabilities, text frontend hand-off,
   AR row loop, chunk policy, cancellation points, state ownership, error modes,
   warm-up, metrics marks T0..T9.
4. **Contracts** - AR generation, conditioning (semantic/prosodic prefix +
   speaker embedding), latent representation, streaming vocoder state and
   boundaries. Contracts must be expressible through Stream B's `I-01`; do not
   invent a second backend protocol.
5. **Model-dependent vs model-independent code** - a table separating what is
   portable design from what requires specific weights/architecture.
6. **Optional prototype** - only after coordinator approval, inside
   `01-ПРОЕКТ/experiments/voice_engine_cleanroom/`, never imported by the
   product.

## 4. Forbidden

- Any CPML artifact or XTTS weight: `model.pth`, `dvae.pth`, `vocab.json`,
  `config.json`, `mel_stats.pth`, `speakers_xtts.pth`, fine-tunes or derivatives.
- Copying Coqui/XTTS source into Auraloom files; presenting a copied
  implementation as clean-room.
- Distillation, fine-tuning, or using XTTS as a teacher (needs written
  permission from an `UNVERIFIED` rights holder - not an agent decision).
- Editing `tools/tts_backends.py`, `auraloom_stream/**`, the production audio
  path, `main`, or another stream's files.
- Downloading models or weights without an explicit request.
- Declaring a perceptual claim from SNR, WER or any single objective metric.
- `git push`, merge, or history rewriting.

## 5. Deliverables

Documentation (new files, all under `01-ПРОЕКТ/Documentation/REPORTS/`):

| File | Content |
|---|---|
| `VOICE_ENGINE_CLEANROOM_PRINCIPLES.md` | P-01..P-28 register with evidence, XTTS-specific flags, ablations |
| `VOICE_ENGINE_UNKNOWNS_TRIAGE.md` | U-01..U-22 with priority, owner, closure experiment, cost |
| `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` | Capabilities, AR loop, chunking, cancel, state, errors, warm-up, metrics |
| `VOICE_ENGINE_CONTRACTS.md` | AR generation, conditioning, latent, vocoder contracts mapped to `I-01`/`I-02` |
| `REPORT_A.md` (this directory) | Result, evidence, what was not done, next step |

Optional prototype (only if approved): `01-ПРОЕКТ/experiments/voice_engine_cleanroom/`
with its own README, tests and an experiment-off switch.

## 6. Interfaces

- **Consumes:** `I-01` backend protocol, `I-02` chunk/metrics schema, `I-05`
  test levels, `I-06` experiment isolation switch.
- **Provides:** `I-07` generator capability descriptor (`INCREMENTAL` /
  `CLAUSE` / `ONESHOT`, suspend/resume support, conditioning lifecycle,
  cancellation granularity) and a conditioning artifact schema proposal.
- **Change process:** any change to `I-01`/`I-02` is a request to the
  coordinator; it is never made unilaterally, even if "obviously needed".

## 7. File ownership

May create: the five documents above; optionally
`01-ПРОЕКТ/experiments/voice_engine_cleanroom/**` after approval.

Must not edit: `01-ПРОЕКТ/auraloom_stream/**`, `01-ПРОЕКТ/tools/tts_backends.py`,
`01-ПРОЕКТ/tools/live_translate.py`, `01-ПРОЕКТ/app/**`,
`01-ПРОЕКТ/experiments/zonos_prefix_streaming/**`,
`01-ПРОЕКТ/tests/fakes/**`, `01-ПРОЕКТ/tests/streaming/**`, and the canonical
`Documentation/*.md` files (propose changes to the coordinator instead).

## 8. Tests and evidence

| Level | What | Required here |
|---|---|---|
| L1 unit/contract | schema validation, capability planning, cancel-token checks, conditioning immutability | yes, for any code |
| L2 synthetic audio/chunk assembly | FakeTTSBackend from Stream D, deterministic chunk delays, cancellation | yes, if the prototype exists |
| L3 real GPU inference | TTFA, RTF, VRAM/RAM on the pinned snapshot | only in the central GPU window |
| L4 physical T7/e2e playback | audible start | not in this package |
| L5 long soak / human listening | 30/60-min drift; blind listening | planned, not claimed |

Every test states which behaviour it proves. Synthetic tests never replace
hardware validation. Benchmark records use `I-04` fields (commit SHA, model and
revision, generation params, hardware, warm/cold, run count, P50/P90/P95, TTFA,
time to first audible sound, cadence, underrun/drop, total duration, RAM/VRAM).
TTFA is never reported as end-to-end latency.

## 9. Readiness criteria (definition of done for this package)

- [ ] All 28 principles have an evidence class and an XTTS-specific flag where
      applicable.
- [ ] All 22 unknowns have a priority, an owner and either a closure experiment
      or an explicit owner decision.
- [ ] The generator spec can be implemented through `I-01` without changing it
      (or lists exact change requests).
- [ ] Contracts for AR generation, conditioning, latent representation and
      vocoder are written with invariants and failure modes.
- [ ] Model-dependent vs model-independent code is tabulated.
- [ ] No CPML artifact is present and provenance is recorded.
- [ ] No production import; `AURALOOM_*` experiment switch tested.
- [ ] Coordinator review completed; report lists everything not verified.

## 10. Risks and unknowns

| Risk | Why it matters | Mitigation |
|---|---|---|
| U-01: clean-room quality may never match XTTS-class cloning | Architectural similarity is not quality | State the hypothesis "no"; require resource calc before any promise |
| U-14: human quality of streamed output never established | Stage 3.1 gate is `INCONCLUSIVE` | Plan listening before any claim |
| CPML scope ambiguous (`U-10`, `U-11`) | Legal risk | Conservative reading; owner/lawyer decision |
| Clean-room independence asserted, not evidenced | Licence and credibility | Provenance entry per component; no copied expression |
| VRAM budget conflict (`MR-03` vs Zonos ~5.4 GB + ASR ~1 GB) | Cannot fit a game GPU | Measure per backend; treat 6 GB as a project target, not a guarantee |
| XTTS-specific choices presented as universal (P-01, P-02, P-05, P-07, VC-05) | Wrong model design | Mark "choice; ablation required" |

## 11. Report format (`REPORT_A.md`)

1. Header: branch, base SHA, final SHA, date, agent.
2. What was produced, per deliverable, with file paths.
3. Which principles are proven / XTTS-specific / hypothesis.
4. Unknowns still open and who owns each.
5. Commands run and results (tests, no tests = say so).
6. What was **not** done and why.
7. Contract change requests to the coordinator.
8. Next package/stream that can absorb the output.

## 12. Handoff

Hand to the coordinator, not directly to another agent. Stream B consumes
`I-07` only after the coordinator approves it. Stream C may cite the principles
register but never edits it.

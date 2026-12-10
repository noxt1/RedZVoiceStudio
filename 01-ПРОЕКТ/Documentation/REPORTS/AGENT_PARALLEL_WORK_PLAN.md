# AGENT_PARALLEL_WORK_PLAN

Execution plan for four parallel agent streams around the Auraloom voice stack
(Streaming Engine, clean-room voice generation, prefix research, test
infrastructure).

| Field | Value |
|---|---|
| Document | `REPORTS/AGENT_PARALLEL_WORK_PLAN.md` |
| Version | 1.0 |
| Date | 2026-12-10 |
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Base branch | `research/stage3-1-human-listening-results-2026-12-10` |
| Base HEAD | `1bd96ede6560c2ef98407bfc543d2bb50c4a8f32` - verified locally and against `origin` (`git ls-remote` returned the same SHA) |
| This plan's branch | `docs/stage3-1-voice-engine-parallel-plan-2026-12-10` |
| `main` | `9fc19e4` - untouched; no merge, no push |
| Scope | Documentation only: no production code, no audio-path change, no Prefix production integration, no user data/model change, no deletion of historical results, no long GPU runs, no CPML/XTTS weights in the new engine |
| Status | **PLAN + 4 WORK PACKAGES PREPARED - NOT LAUNCHED** |

> **Honesty statement.** This document is a plan. No parallel development was
> launched: the four packages exist as documents, no agent branch or worktree
> has been created, and no task from them has been executed. `ROADMAP.md`
> remains the single strategic plan; this document is a subordinate execution
> plan and does not redefine stage statuses.

---

## 1. Why this plan exists

The project has four independent bodies of work that all feed the same target -
Auraloom's own commercially viable voice technology - but they share one GPU,
one repository and one set of interfaces:

1. the **Streaming Engine** (`auraloom_stream`) that must absorb the existing
   control mechanisms;
2. the **voice-generation** side (clean-room architectural principles from the
   Stage 2 specification);
3. the **prefix-streaming research** (Zonos evidence, portability, limits);
4. the **test/benchmark infrastructure** that decides what a result proves.

Running them without a coordination contract would duplicate queues, locks and
playback owners (already the main risk named by two architecture reviews) and
would produce numbers that cannot be compared. This plan fixes ownership,
interfaces, test levels and the order of integration.

---

## 2. Current facts the plan must respect

### 2.1 Stage 3.1 human listening gate - INCONCLUSIVE

Source: `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3_1_human_gate/`
(`HUMAN_LISTENING_REPORT.md`, `human_gate_summary.json`, `blind_results.csv`,
`decoded_results.csv`, `session.json`, `listening_key.csv`, manifests).
Those files are **canonical evidence and are not rewritten by this plan**.

| Fact | Value |
|---|---|
| Gate verdict | **INCONCLUSIVE** |
| Pairs completed | **12 / 12** |
| Preferences | **Prefix 2, Baseline 0, ties 10**, both unacceptable 0 |
| Sign test | exact binomial, ties excluded: **two-sided p = 0.5** (one-sided Prefix p = 0.25) - not significant |
| Criterion scales scored | **1 of 120** (5 criteria x 2 variants x 12 pairs) |
| Listeners / sessions | **one listener, one session** (`BL-20261210-CE4847`) |
| Listening conditions | **unrecorded** (only the player UI volume 80 is stored; headphones, device and environment are absent) |
| Proven Prefix subjective advantage? | **No - insufficient evidence** |
| Production integration on this basis? | **Not allowed** |
| Gate rule (documented in `ANALYSIS_NOTES.md`) | integrity fail -> `BLOCKED`; Baseline more wins -> `FAIL`; >= 8 decided pairs and one-sided p <= 0.05 for Prefix -> `PASS`; else `INCONCLUSIVE` |

`INCONCLUSIVE` means **insufficient evidence**, not a proven loss. Prefix is
**not** declared non-working: 2 decided pairs, both for Prefix, with 10 ties and
one listener cannot support either "better" or "equal". A tie is not proven
equality and 2/2 is not a win rate.

### 2.2 Technical Prefix results - kept separate from the subjective gate

These are engineering measurements of the isolated prototype, not quality
evidence. Sources: `STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`,
`STAGE3_1_T7_MEASUREMENT_REPORT.md`, `STAGE3_1_FINAL_REPORT.md`.

| Result | Prefix | Baseline / context | Status |
|---|---|---|---|
| TTFA P50 ms (short/medium/long) | 307.2 / 306.0 / 315.7 | 985.7 / 1743.6 / 3464.9 | MEASURED |
| TTFA P90 ms | 314.3 / 314.1 / 330.5 | 1319.4 / 2368.9 / 3714.2 | MEASURED |
| First PCM P50 ms | 328.3 / 325.8 / 336.3 | = TTFA | MEASURED |
| T7 (real audible start) P50 ms | 1448.6 / 1397.9 / 1479.2 | 2321.1 / 3032.7 / 4848.6 | MEASURED on the Station Max speaker route; headset T7 UNVERIFIED |
| T7 target P50 <= 500 / P90 <= 700 / ~1 s | NOT MET | - | route ~1.0 s dominates; pipeline ~0.42 s |
| Cancellation | 8/8 scenarios PASS, residual PCM accounted, VRAM delta 0 | - | MEASURED (real Zonos, isolated loop) |
| 30-min soak | 518 runs, 0 underrun, 0 dropped, 25/25 injected errors recovered, VRAM drift 0 | - | MEASURED (one soak) |
| Seam/quality proxies | SNR 46.7-53.3 dB, 0 suspicious seams, ASR round-trip WER 0.0 on 12/12 | - | MEASURED (technical proxies only) |
| Human quality | - | - | **INCONCLUSIVE** (section 2.1) |

The technical T7 conclusion is unaffected by the inconclusive human gate, and
the human gate is unaffected by the technical speed-up. Neither substitutes for
the other.

### 2.3 Stage statuses re-derived from evidence (2026-12-10)

No stage is marked `DONE` because a prototype or a specification exists.

| Stage | Evidence today | Status | Why not higher |
|---|---|---|---|
| 0 Stabilization | tests green, storage cleanup, retention policy | `DONE` | closed |
| 1 Zonos prefix decoder integration | prototype measured (TTFA ~300 ms, SNR 40-54 dB, parity); not behind `Zonos3Backend.stream`; full-suite regression on the experiment not run; human gate INCONCLUSIVE | `IN PROGRESS` | 6 criteria: 4 have evidence, "behind the existing backend" and "no regression" do not; quality unproven |
| 2 XTTS RE -> technical spec | spec v1.0 + review APPROVE WITH CONDITIONS | `REVIEW` | spec exists, no implementation; owner acceptance pending |
| 3 Auraloom Streaming Engine | design + M1/M1.1 + steps 1-5 + prototype; scheduler, adaptive buffer and single owner not implemented | `IN PROGRESS` | `auraloom_stream` package does not exist |
| 4 Own voice model | no dataset, no training, no resource calculation | `NOT STARTED` | spec is Stage 2 input, not a model |
| 5 Quality and performance goals | TTFA/T6/T7 measured; T7 targets NOT MET; E2E not measured; human gate INCONCLUSIVE | `IN PROGRESS` | targets are not results |
| 6 Integration into Auraloom | live path implemented; real mic/VB-CABLE/game not verified | `IN PROGRESS` | hardware E2E unverified |
| 7 Commercial readiness | legal blockers and owner decisions open | `BLOCKED` | external decisions needed |

This table is repeated with current results in `ROADMAP.md` §3-10;
`PROJECT_STATUS.md` carries the short version.

### 2.4 Documented discrepancies (kept, not silently resolved)

- `AI_HANDOFF.md` still describes rc5.4 / 616 tests, while the current tree is
  rc5.13 and the latest full run is 1186 OK / 1 skip (the entry document records
  this). The old section is historical by its own rule.
- `STAGE3_1_FINAL_REPORT.md` and the empty `STAGE3_1_HUMAN_LISTENING_RESULTS.md`
  were written before the blind player session: they say human listening
  `UNVERIFIED`. A session now exists and the gate is `INCONCLUSIVE`. The
  historical statements are kept; the gate package is canonical for the result.
- The Stage 3 prototype report records T7 `UNVERIFIED` (its acoustic probe
  failed); Stage 3.1 later measured T7 on a different, audible route. Both are
  true for their own routes and devices.
- Two full-suite runs ended with the pre-existing Windows `0xC0000005`; this is
  recorded, not hidden, and is not a PASS.

---

## 3. The four streams

| Stream | Package | Agent owns | Primary output | Start condition |
|---|---|---|---|---|
| **A** | [`agent_work_packages/A_VOICE_GENERATION.md`](agent_work_packages/A_VOICE_GENERATION.md) | Clean-room generator principles, unknowns triage, generator backend spec, AR/conditioning/latent/vocoder contracts | 5 documents; optional isolated prototype | Immediately for research; implementation after `I-01` freeze |
| **B** | [`agent_work_packages/B_STREAMING_ENGINE.md`](agent_work_packages/B_STREAMING_ENGINE.md) | `auraloom_stream` contracts: 8 components, absorption table, ACK/cancel/flush, backpressure, single playback owner, lifecycle | Contracts + protocol-only modules + L1 tests | Immediately for contract draft; implementation after coordinator approval |
| **C** | [`agent_work_packages/C_PREFIX_RESEARCH.md`](agent_work_packages/C_PREFIX_RESEARCH.md) | Portability matrix of Stage 1/3/3.1 evidence, generator-to-engine requirements, comparative experiment plan | 2 documents; optional isolated harness | Immediately; interface section after `I-01` freeze |
| **D** | [`agent_work_packages/D_TESTING_INFRASTRUCTURE.md`](agent_work_packages/D_TESTING_INFRASTRUCTURE.md) | `FakeTTSBackend`, L1-L5 taxonomy, behaviour-to-test matrix, benchmark record schema, reproducibility | Fake + L1/L2 suites + schema validator | Immediately for schema/Fake; contract tests after `I-01` |

Rules for every agent:

- **one branch and one worktree per agent**, based on the coordinator's
  integration branch, never on `main`;
- a written **file list** (may create / must not edit), **inputs**, **outputs**,
  **tests** and a **report** (`REPORT_<X>.md`);
- **interfaces are agreed by the coordinator before implementation**;
- **no two agents edit one module**;
- **contract changes go to the coordinator**, never sideways to another agent;
- **max four agents at once** (one per stream);
- local commits only - **no push, no merge**;
- an agent that cannot run a test says so; it never infers a PASS.

Readiness criteria (summary; the full definition of done is in each package):

| Stream | Ready to launch | Ready for integration |
|---|---|---|
| A | branch/worktree assigned; CPML boundary acknowledged | `I-01` frozen; principles + unknowns triage reviewed; contracts expressible through `I-01`; no production import |
| B | contract draft scoped; absorption inventory started | `I-01`..`I-03` frozen; L1 green; no production behaviour change in the first pass |
| C | read-only inputs and checksums verified | `I-01` frozen; portability matrix complete; experiment plan pre-registered; human gate recorded as `INCONCLUSIVE` |
| D | taxonomy and schema drafted | Fake deterministic; L1/L2 green; every test names the behaviour and level it proves |

---

## 4. Dependencies and integration order

```mermaid
flowchart TD
    K0["Coordinator: freeze I-01..I-06<br/>(contract review)"] --> B1["B: auraloom_stream contracts<br/>+ absorption table"]
    K0 --> D1["D: test levels L1-L5<br/>+ benchmark record schema"]
    K0 --> C1["C: evidence inventory<br/>Stage 1 / 3 / 3.1"]
    K0 --> A1["A: principle register<br/>+ U-01..U-22 triage"]

    A1 --> A2["A: generator backend spec<br/>against I-01"]
    B1 --> A2
    B1 --> D2["D: FakeTTSBackend<br/>+ L1 contract tests"]
    B1 --> C2["C: generator-to-engine<br/>interface requirements"]
    C1 --> C2
    D1 --> D2

    D2 --> B2["B: scheduler / buffer / playback /<br/>lifecycle contracts"]
    A2 --> A3["A: clean-room prototype<br/>(experiments only, if approved)"]
    C2 --> C3["C: comparative<br/>experiment plan"]

    B2 --> D3["D: L2 synthetic audio,<br/>cancel/flush, backpressure"]
    A3 --> D3
    B2 --> B3["B: implementation M2-M5<br/>behind adapters"]
    B3 --> D4["D: L1+L2 regression<br/>on real modules"]
    D4 --> G1["GPU window: L3 real inference<br/>(A/B/C, one at a time)"]
    C3 --> G1
    G1 --> H1["Hardware window: L4<br/>physical T7 / e2e"]
    H1 --> H2["L5: checkpointed soak<br/>+ human listening (owner)"]
    H2 --> R1["Coordinator: integration review<br/>+ ROADMAP evidence update"]
```

Reading the graph: **research and contract drafting are parallel**; anything
that implements against a frozen interface waits for it; GPU, hardware and
human gates are strictly serialized.

### 4.1 Waves

| Wave | Agents active | Gate at the end |
|---|---|---|
| 0 | A research, B contract draft, C inventory, D taxonomy/Fake skeleton | **Gate 0:** coordinator freezes `I-01`..`I-06` |
| 1 | A generator spec, B protocol-only modules, C interface requirements, D L1 tests | **Gate 1:** contract review of `I-01`..`I-03`, `I-07` |
| 2 | B scheduler/buffer/playback/lifecycle contracts, D L2 suites, C experiment plan, A optional prototype | **Gate 2:** coordinator authorizes B implementation phase |
| 3 | B implementation behind adapters + D regression; GPU window for A/C | **Gate 3:** L1+L2 green, L3 records complete |
| 4 | L4 hardware window (serialized) | **Gate 4:** T7 record accepted or explicitly not measured |
| 5 | L5 soak + human listening (owner) | **Gate 5:** evidence update; no status raised without it |

### 4.2 Integration order (strict)

1. `I-01`..`I-06` frozen by the coordinator.
2. B protocol-only modules merged into the integration branch.
3. D Fake + L1 tests, A generator spec, C interface requirements - in any
   order against the frozen protocol.
4. B scheduler/buffer/playback/lifecycle contracts reviewed.
5. B implementation behind adapters, with D L2 after each module.
6. L3 GPU runs (centralized), then L4 hardware, then L5 soak/listening.
7. Only then may any ROADMAP status be reconsidered by the coordinator.

---

## 5. Interfaces

Frozen by the coordinator **before** implementation. An interface is a named
contract with a version; changing it requires a coordinator decision.

| ID | Interface | Owner (defines) | Consumers | Freeze point |
|---|---|---|---|---|
| `I-01` | `TTSBackend` protocol + `BackendCapabilities` | B | A, C, D | Gate 0/1 |
| `I-02` | `StreamRequest` / `AudioChunk` / `StreamMetrics` event schema | B | A, C, D | Gate 0/1 |
| `I-03` | `ack` / `cancel` / `flush` transport semantics | B | D | Gate 1 |
| `I-04` | Benchmark record schema (section 9) | D | A, B, C | Gate 0 |
| `I-05` | Test-level taxonomy L1-L5 (section 8) | D | A, B, C | Gate 0 |
| `I-06` | Experiment isolation switch (`AURALOOM_*`, no production import) | C | A, B, D | Gate 0 |
| `I-07` | Generator capability descriptor + conditioning artifact schema | A (proposes), B (approves) | B, C | Gate 1 |

Interface rules:

- An interface is documented in one place and referenced, never redefined in a
  package.
- Producers never widen their own interface to make a consumer's test pass.
- A consumer that needs more asks the coordinator with a concrete use case,
  expected shape, and what breaks without it.
- The existing `TtsBackend` in `tools/tts_backends.py` is the starting point:
  the new protocol is adapted from it, and the old class becomes an
  implementation - not a second contract.

---

## 6. Conflicting files and module ownership

No file is edited by two streams. The coordinator is the only editor of
canonical documents.

| Path / module | Single owner | Other streams |
|---|---|---|
| `01-ПРОЕКТ/auraloom_stream/**` | **B** | A/C/D read-only; changes only via `I-xx` requests |
| `01-ПРОЕКТ/tools/tts_backends.py` | **B** (adapter phase) | A/C/D read-only |
| `01-ПРОЕКТ/tools/live_translate.py`, `tools/synth_scheduler.py` | **B** (integration phase) | none |
| `01-ПРОЕКТ/app/mic_bridge.py`, `app/qtapp/live_engine.py`, `app/audio_queue.py`, `app/playback_ack.py`, `app/playback_metrics.py` | **B** | none |
| `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage1*`, `stage3/**`, `stage3_1_human_gate/**`, `stage3_1_blind_player/**` | **C** (read-only for C itself) | nobody edits historical results |
| `01-ПРОЕКТ/experiments/zonos_prefix_streaming/prefix_portability/**` | **C** | none |
| `01-ПРОЕКТ/experiments/voice_engine_cleanroom/**` | **A** | none |
| `01-ПРОЕКТ/tests/fakes/**`, `tests/streaming/**`, `tools/benchmark_record.py` | **D** | B reads the Fake, never edits it |
| `01-ПРОЕКТ/Documentation/ROADMAP.md`, `PROJECT_STATUS.md`, `TEST_RESULTS.md`, `RESEARCH_INDEX.md`, `DECISIONS.md`, `CHANGELOG.md` | **Coordinator** | agents propose, never edit |
| `01-ПРОЕКТ/Documentation/REPORTS/AGENT_PARALLEL_WORK_PLAN.md`, `agent_work_packages/**` | **Coordinator** | read-only |
| `01-ПРОЕКТ/Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md` | **B** | reviewed by coordinator |
| `01-ПРОЕКТ/Documentation/REPORTS/VOICE_ENGINE_*.md` | **A** | reviewed by coordinator |
| `01-ПРОЕКТ/Documentation/REPORTS/PREFIX_*.md` | **C** | reviewed by coordinator |

Known conflict points to watch:

- `tools/tts_backends.py` - A wants a generator adapter, B owns the contract.
  Resolution: A writes a spec, B implements the adapter.
- `tests/` - B writes engine tests, D writes infra tests. Resolution: D owns
  `tests/streaming/` and `tests/fakes/`; B owns `tests/test_auraloom_stream_*`.
- `Documentation/REPORTS/` - one file per stream; no shared report file.
- Stage 3.1 evidence - read-only for everyone; this plan only references it.

---

## 7. Per-agent setup

| Agent | Branch | Worktree | Report |
|---|---|---|---|
| A | `research/voice-generation-cleanroom-2026-12-10` | `..\wt-voice-generation` | `REPORTS/agent_work_packages/REPORT_A.md` |
| B | `feat/streaming-engine-contracts-2026-12-10` | `..\wt-streaming-engine` | `REPORTS/agent_work_packages/REPORT_B.md` |
| C | `research/prefix-portability-2026-12-10` | `..\wt-prefix-research` | `REPORTS/agent_work_packages/REPORT_C.md` |
| D | `test/streaming-benchmark-infra-2026-12-10` | `..\wt-test-infra` | `REPORTS/agent_work_packages/REPORT_D.md` |

Each worktree is a separate checkout of a separate branch - never two agents in
the same working tree. Branch names may be adjusted by the coordinator at
launch; the one-branch/one-worktree rule may not.

---

## 8. Test-level selection rule

Definitions (full matrix in package D):

| Level | Meaning |
|---|---|
| **L1** | Unit / contract - pure logic, fake clock, no audio device |
| **L2** | Synthetic audio / chunk assembly / cancellation - `FakeTTSBackend`, deterministic delays, in-memory sink |
| **L3** | Real GPU inference - pinned real model, RTX 5080 |
| **L4** | Physical T7 / e2e playback - real device + acoustic route |
| **L5** | Long soak / human listening - 30/60-min checkpointed runs, owner listening |

Selection by change type:

| Change type | Required levels |
|---|---|
| Python logic (no audio) | **L1** |
| Queues / audio assembly | **L1 + L2** |
| Generator / backend | **L1 + L2 + L3** |
| Physical playback | **L1 + L2 + L4** |
| Control integration build | **full set** incl. soak and human listening (L5) |

Rules:

- Every test names the behaviour it proves and the level it runs at.
- **Synthetic tests never replace hardware validation**: L2 PASS does not raise
  an L4/L5 claim.
- GPU and T7 runs are centralized (section 10) - an individual agent does not
  start them.
- Long runs stay required but move to **checkpoints**: a run is split into
  resumable blocks (5-10 min) with CSV/JSON per block; a failure loses one block,
  not the run.

---

## 9. Benchmark record - minimum fields (`I-04`)

Every recorded benchmark carries:

| Field | Note |
|---|---|
| commit SHA | Exact code |
| model / revision | Or `none` for synthetic |
| generation params | Seed, temperature, max tokens, codebooks, chunk policy |
| hardware | GPU, CPU, RAM, audio devices, driver, shared-GPU note |
| warm / cold | With cache state |
| run count | N and aggregation |
| P50 / P90 / P95 | Per metric, per bucket |
| TTFA | T3-T2 only |
| time to first audible sound | T7 only; `NOT MEASURED` if not detected |
| cadence | Callback/chunk interval |
| underrun / drop | Counts and frames |
| total duration | ms |
| RAM / VRAM | MB, process vs device labelled |

**Never present TTFA as end-to-end latency.** TTFA is a TTS-internal mark;
end-to-end includes ASR, MT, scheduling, device and route. **T6 is never T7.**
A missing field is written `NOT MEASURED`, never estimated from another field.

---

## 10. GPU / hardware run plan (centralized)

Environment (measured references): Windows, RTX 5080 16 GB, 16 cores, ~31-32 GB
RAM, engine Python 3.12.9, model snapshot `Zyphra/ZONOS3-Mini-hf`
`e39d30df560125d9c434acd5cb0e83e4c2d64e0d`, reference
`B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav`.

Audio hardware facts:

- The **Station Max speaker -> fifine microphone** route is the only acoustic
  route that records a signal (`STAGE3_1_T7_MEASUREMENT_REPORT.md` §2).
- The owner's **Razer Nari headset is acoustically silent to every available
  microphone** - T7 on the headset remains `UNVERIFIED`.
- T7 numbers from the speaker route are not the owner's headset latency.

Run policy:

1. **One GPU user at a time.** The coordinator owns a run window; agents submit
   jobs, they do not run them concurrently.
2. **Record the baseline** (`nvidia-smi`, running processes, Wallpaper Engine /
   game) before each window; numbers taken under different contention are not
   compared.
3. **Pin the model and reference**; no downloads during a window.
4. **Checkpoint** every 5-10 min; keep raw CSV/JSON under
   `B:\Auraloom-BuildWork\tmp\<unit>\` (TEMP/TMP override) and committed
   summaries only in the repo.
5. **L3 windows** (GPU inference): A prototype (optional), B backend adapter
   checks, C comparative runs - serialized, each with an `I-04` record.
6. **L4 window** (physical T7/e2e): needs the owner present and the audible
   route; one measurement session, all modes paired, failed detections kept.
7. **L5** (soak/listening): checkpointed 30/60-min runs; listening is owner-run
   and can be `INCONCLUSIVE` - it is never inferred by an agent.
8. **No runs are launched by this documentation task.**

---

## 11. Risks, unknowns and owner decisions

| ID | Risk / unknown | Impact | Mitigation | Owner |
|---|---|---|---|---|
| R-01 | Human gate has one listener, 2 decided pairs, 1/120 scales | No quality claim possible | More listeners, per-variant ratings, larger sample | Owner |
| R-02 | T7 target cannot be shown on the headset (acoustically silent) | Stage 5 target unproven | Wired low-latency output; or accept T6 + verified loopback as the ceiling by explicit decision | Owner |
| R-03 | Pre-existing intermittent `0xC0000005` full-suite crash | Test evidence noisy | Separate ticket; never hide with retries; record each run | Coordinator |
| R-04 | XTTS/CPML rights holder `UNVERIFIED` | Commercial path blocked | Legal decision; conservative reading | Owner/lawyer |
| R-05 | Clean-room independence asserted, not evidenced | Licence and credibility risk | Provenance entry per component; no copied expression | A + Coordinator |
| R-06 | VRAM budget conflict (Zonos ~5.4 GB + ASR ~1 GB vs 6 GB target) | Cannot co-run with a game | Measure per backend; treat 6 GB as target, not guarantee | B + Owner |
| R-07 | Second control plane during migration | Duplicated races | Absorption table, one-owner rule, coordinator review | B |
| R-08 | Benchmarks not comparable (different contexts) | Wrong decisions | `I-04` mandatory fields; no cross-context comparison | D |
| R-09 | Zonos remote code / revision / notices | Legal and reproducibility | Pin revision, review remote code, notices | Owner |
| R-10 | GPU contention between streams | Noisy numbers | Centralized windows; record contention | Coordinator |
| R-11 | Documentation contradicts code/tests | Wrong status | Record discrepancy, code wins; update the doc | Coordinator |

Owner decisions needed before or during launch:

1. Approve launching the four streams (or a subset).
2. Accept the T6 + verified loopback ceiling, or fund a wired low-latency output for real T7.
3. Fund more listeners / a larger human sample for the quality gate.
4. XTTS/CPML stance: research only, exclude, or pursue permission.
5. Voice-resource replacement and reference-voice rights.
6. Storage category D (still undeleted).
7. Commercial distribution licence for Auraloom's own code.
8. Authorize a Stage 4 resource calculation before any training promise.

---

## 12. Launch order and true parallelism

**Can start simultaneously (Wave 0, four agents max):**

- **A** - principle register and unknowns triage: pure research, no shared code.
- **C** - evidence inventory: read-only over historical results.
- **D** - test-level taxonomy, benchmark schema and the standalone Fake
  skeleton: no dependency on B's exact protocol yet.
- **B** - contract draft only: owns the interface document everyone waits for.

**Truly parallel:** A <-> C (independent research), D's schema/Fake <-> B's
contract draft (different files), A's documentation <-> D's test infra.

**Sequential after Gate 0:**

- B freezes `I-01`..`I-03` -> A's generator spec, D's L1 tests, C's interface
  section.
- B's scheduler/buffer/playback/lifecycle contracts -> D's L2 suites.
- B's implementation -> D's regression -> L3 GPU (serialized) -> L4 hardware
  (serialized) -> L5 soak/listening (owner).
- Any ROADMAP status change: coordinator only, after evidence.

**Not launched by this document:** no branch, worktree, agent or GPU run was
created. The packages in `REPORTS/agent_work_packages/` are ready to be handed
out by the coordinator.

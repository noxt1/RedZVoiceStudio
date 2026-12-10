# Work Package C - Prefix Streaming Research

| Field | Value |
|---|---|
| Package | `C_PREFIX_RESEARCH` |
| Stream | C - Prefix streaming research: what is usable, what is not, what to measure next |
| Status | **PREPARED - NOT LAUNCHED** |
| Proposed branch | `research/prefix-portability-2026-12-10` |
| Proposed worktree | `..\wt-prefix-research` |
| Base | `1bd96ede6560c2ef98407bfc543d2bb50c4a8f32` or the coordinator's integration branch at launch |
| Owner | one agent (Stream C) |
| Concurrent agents | max 1 in this stream; global max 4 |
| Depends on | Stream B `I-01`/`I-02` contract freeze for the generator-to-engine interface section |
| Provides | `I-06` experiment isolation switch; evidence for A's generator spec and B's backend capabilities |
| Blocks | Any future decision to integrate a prefix decoder |

## 1. Mission

Decide, from evidence, **which Stage 1 / Stage 3 / Stage 3.1 results are usable**
for the Auraloom Streaming Engine and the future voice engine, which are
model-dependent Zonos facts, and which are still unknown. Produce a comparative
experiment plan - without claiming superiority and without integrating anything
into production.

The human gate result is `INCONCLUSIVE`: this package must treat it as
insufficient evidence, never as a Prefix loss and never as a Prefix win. The
technical Prefix measurements stay separate from the subjective quality result.

## 2. Inputs (read-only unless stated)

- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_FINAL_REPORT.md`
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md`
  (the empty form `STAGE3_1_HUMAN_LISTENING_RESULTS.md` stays untouched)
- `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3/results/*` (checksummed)
- `01-ПРОЕКТ/experiments/zonos_prefix_streaming/stage3_1_human_gate/*`
  (**read-only; never rewrite the CSV/JSON/key/manifests**)
- Upstream Zonos research source `Zyphra/ZONOS3-Mini @ 77a3baf` (MIT), already
  on disk, read-only
- `01-ПРОЕКТ/Documentation/REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`

## 3. What is already on the record (starting inventory)

| Source | Fact | Class | Portable? |
|---|---|---|---|
| Upstream Zonos `77a3baf` | True prefix streaming: row-driven LM, delayed rows, shear/undelay, stateful codec, chunk ramp 1-2-4-8-15, hold-back | MEASURED / source-read (MIT) | Algorithm yes; code no (per-model) |
| HF prototype (Stage 1) | Row loop parity with `generate()` on 4 phrases; stateful iSTFT port; TTFA P50 ~300 ms; SNR 40-54 dB | MEASURED (one machine) | Design yes; HF classes model-dependent |
| Early partial decode | TTFA 90-96 ms but first-chunk SNR 17-32 dB | MEASURED technical | Policy only; perceptual value unproven |
| Buffer strategies | adaptive 167 ms pre-roll, 0 underrun (simulation) vs minimal 24 underruns | MEASURED (simulated device clock) | Policy yes; parameters need device re-measurement |
| Stage 3 A/B | TTFA P50 307/306/316 ms vs baseline 986/1744/3465; first PCM 326-336; 0 underrun/dropped/errors on 210 runs; cold 318 vs 1634 | MEASURED | Relative speed yes on this hardware; absolute numbers no |
| Cancellation | 8/8 scenarios; ack 0.001-0.002 ms; compute stop 9.4-24.1 ms in-flight; residual PCM accounted; VRAM 0; next synth works | MEASURED | Contract yes; granularity model-dependent |
| 30-min soak | 518 runs, 0 underrun, 0 dropped, 25/25 injected errors recovered, VRAM drift 0, CUDA release 2290.3 MB, RAM +106.5 MB (attribution UNVERIFIED) | MEASURED (one soak) | Yes as evidence, not as a guarantee |
| Stage 3.1 T7 | Real acoustic start: Prefix P50 1448.6/1397.9/1479.2 ms; baseline 2321.1/3032.7/4848.6; route ~1.0 s; targets NOT MET; 14/180 failed detections | MEASURED on the Station Max route | Route-limited; headset T7 UNVERIFIED |
| Stage 3.1 human gate | 12/12 pairs, Prefix 2 / Baseline 0 / ties 10, sign test two-sided p=0.5, 1/120 criterion scores, one listener, listening conditions unrecorded, **INCONCLUSIVE** | Subjective, n=2 decided | **No perceptual advantage proven** |

## 4. Scope (in)

1. **Portability matrix** - per result: what was measured, the portable
   algorithm/principle, the model-dependent part, evidence class, limits,
   and the production question it can/cannot answer.
2. **Generator-to-Streaming-Engine interface requirements** - capabilities,
   chunk boundaries, cancel checkpoints, state ownership, finish/flush, metrics
   marks, backpressure, error taxonomy. Expressed through `I-01`/`I-02`, not a
   new protocol.
3. **Comparative experiment plan** - pre-registered hypotheses, baselines,
   corpus, N, metrics, stop conditions, cost, checkpoints, analysis rules.
4. Optional isolated harness under
   `01-ПРОЕКТ/experiments/zonos_prefix_streaming/prefix_portability/`, never
   importing production and never touching earlier results.

## 5. Forbidden

- Claiming Prefix is superior (or inferior) from TTFA/SNR/WER alone; the human
  gate is `INCONCLUSIVE`.
- Calling the human gate a failure or a pass: `INCONCLUSIVE` means insufficient
  evidence.
- Production integration, changes to `Zonos3Backend.stream`, the pipeline,
  IPC, playback or any production file.
- Editing or deleting Stage 1/3/3.1 results, CSVs, JSONs, keys, manifests or the
  empty listening form.
- Downloading models/weights; using XTTS/CPML artifacts.
- `git push`, merge, history rewriting.

## 6. Deliverables

| File | Content |
|---|---|
| `REPORTS/PREFIX_PORTABILITY_MATRIX.md` | One row per source result: fact, class, portable part, model-dependent part, limits, usable for what |
| `REPORTS/PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md` | Hypotheses H1..Hn, baselines, corpus, N, metrics, stop rules, cost, checkpoints, expected evidence |
| `REPORT_C.md` (this directory) | Result, evidence, what was not run, next |
| Optional harness | `experiments/zonos_prefix_streaming/prefix_portability/**` (own README, experiment switch, no production import) |

## 7. Interfaces

- **Provides:** `I-06` experiment isolation switch; evidence input for `I-01`
  capabilities (e.g. `INCREMENTAL`, suspend/resume, cancel granularity).
- **Consumes:** `I-01`, `I-02`, `I-04` benchmark record, `I-05` test levels.
- **Change process:** generator requirements go to the coordinator as `I-01`
  change requests. C never edits B's protocol.

## 8. File ownership

May create: the two reports and `REPORT_C.md`; optionally
`experiments/zonos_prefix_streaming/prefix_portability/**`.

Must not edit: existing `experiments/zonos_prefix_streaming/stage1*`,
`stage3/**`, `stage3_1_human_gate/**`, `stage3_1_blind_player/**`, any
production file, `auraloom_stream/**`, `tests/fakes/**`, `tests/streaming/**`,
canonical docs.

## 9. Tests and evidence

| Level | What | Required |
|---|---|---|
| L1 | portability-matrix schema, experiment-plan validation | yes (docs only may skip with a reason) |
| L2 | chunk assembly / cancel / flush with FakeTTSBackend | if a harness is built |
| L3 | real GPU inference for any new comparative number | central GPU window only |
| L4 | physical T7/e2e | only in a hardware session, never claimed from loopback |
| L5 | 30/60-min soak; human listening | checkpointed; human listening is planned, not claimed |

Every new number needs an `I-04` record. TTFA is never written as end-to-end
latency; T6 is never written as T7.

## 10. Readiness criteria

- [ ] Every Stage 1/3/3.1 result is classified: portable / model-dependent /
      route-limited / subjective / unknown.
- [ ] The human gate is recorded as `INCONCLUSIVE` with its exact numbers and
      never as a Prefix win or loss.
- [ ] Generator-to-engine requirements are expressible through `I-01`/`I-02`.
- [ ] The comparative plan has pre-registered hypotheses, baselines, N,
      metrics, stop rules and a cost estimate.
- [ ] No earlier result file changed (checksums verified).
- [ ] No production import; experiment switch tested.
- [ ] Coordinator review completed.

## 11. Risks and unknowns

| Risk | Mitigation |
|---|---|
| Overclaiming from TTFA/SNR | Separate technical and perceptual tables; no superiority claim |
| Human gate treated as PASS/FAIL | Quote the gate rule and p=0.5; `INCONCLUSIVE` only |
| T7 route limitations generalised to the product | Label route, device and failed detections; headset T7 `UNVERIFIED` |
| Re-measuring already measured facts | Start from `TEST_RESULTS.md` and the portability matrix |
| GPU contention between streams | Central GPU window, one run at a time |

## 12. Report format (`REPORT_C.md`)

Header (branch, base/final SHA), matrix summary, comparative plan summary,
numbers not remeasured, checksums proof, what remains unverified, coordinator
requests.

## 13. Handoff

The coordinator uses the matrix to decide whether any prefix work proceeds to
integration; the human gate must be re-run with more listeners before any
quality claim.

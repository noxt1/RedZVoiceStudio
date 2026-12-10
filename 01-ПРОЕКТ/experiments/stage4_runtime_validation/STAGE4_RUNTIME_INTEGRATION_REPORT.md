# STAGE4_RUNTIME_INTEGRATION_REPORT

Stage 4 runtime integration and real-path validation of the Wave 2 contract
set with the real ZONOS3-Mini backend.

| Field | Value |
|---|---|
| Repository | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` |
| Branch | `integration/stage4-runtime-validation-2026-12-10` |
| Base | `bf4ac2f3f71b74b65bbf4bddab4538aacb20be55` (verified locally: `git cat-file -t` = commit) |
| Date | 2026-12-10 |
| Coordinator | Stage 4 subagent, local commits only |
| Push / merge / PR | none |

## 1. Scope and naming

This is **Stage 4 of the Wave integration chain** ("Runtime Integration &
Real-Path Validation"), not `ROADMAP.md` Stage 4 ("Собственная голосовая
модель", `NOT STARTED`). The two share a number only; `ROADMAP.md` remains the
single strategic plan and was not edited.

The task: integrate the agreed Wave 2 contracts first, connect the real
ZONOS3-Mini through `TTSBackend`, validate conditioning cache, GPU memory,
latency, playback/T6/T7, quality, soak, and the E2E path where the stand
allows it. No architecture rewrite: no second backend interface, no second
cancel manager, no second playback owner, no duplicate audio-chunk queue.

## 2. Documents read

All read from the base commit `bf4ac2f` checkout (Wave 2 state), except
`AGENTS.md` which lives at the repository root of the same checkout.

| Document | Present | Key content for Stage 4 |
|---|---|---|
| `01-ПРОЕКТ/Documentation/README.md` | yes | entry point; says "code and tests win over docs"; B: is provisional |
| `AGENTS.md` (root) | yes | protected branches/artifacts; no destructive git; no model downloads; no unverified claims |
| `01-ПРОЕКТ/Documentation/CONTRIBUTING_AI.md` | yes | one change at a time; never overwrite old results; statuses MEASURED/DERIVED/ESTIMATED/NOT VERIFIED |
| `PROJECT_STATUS.md` | yes | Stage 3 IN PROGRESS; Prefix human gate INCONCLUSIVE; T7 route-limited; `0xC0000005` open |
| `ROADMAP.md` | yes | single strategic plan; Stage 1/3/5/6 in progress, Stage 7 blocked; no prod integration of Prefix |
| `ARCHITECTURE.md` | yes | two processes, five TTS ids, MicBridge/LiveEngine playback hosts, SinkLedger ownership |
| `TEST_RESULTS.md` | yes | measured registry; Zonos warm TTFA 219-587 ms upstream vs 1106-1771 ms HF port; T6/T7 records |
| `RESEARCH_INDEX.md` | yes | where past research lives; do not repeat; HF cache models listed |
| `DECISIONS.md` | yes | D-16 played_ms provenance, D-22 absorption, D-26 ACK, D-31..D-35 Stage 3, D-36 human gate, D-38 Wave 2 |
| `REPORTS/WAVE1_ARCHITECTURE_CONSOLIDATION.md` | yes | four branches verified; APPROVED WITH CONDITIONS |
| `REPORTS/WAVE1_INTERFACE_DECISIONS.md` | yes | I-01..I-07 matrix; D-I01-2 capability extension; D-CACHE-1..5 |
| `REPORTS/WAVE1_OWNERSHIP_MATRIX.md` | yes | one owner per resource; SinkLedger owns played accounting |
| `REPORTS/WAVE1_OPEN_RISKS.md` | yes | R-03 crash, U-06, U-07, R-04..R-08 |
| `REPORTS/WAVE1_INTEGRATION_PLAN.md` | yes | consolidation order B→D→A→C; six conditions |
| `REPORTS/WAVE1_TEST_COVERAGE_MATRIX.md` | yes | 64 B tests, 89 D tests, pre-existing failures |
| `REPORTS/WAVE2_CONTRACT_ALIGNMENT_REPORT.md` | yes | Wave 2 alignment summary; READY WITH CONDITIONS |
| `REPORTS/WAVE2_CANCELLATION_SPEC.md` | yes | one cancel mechanism; phases table |
| `REPORTS/WAVE2_CONDITIONING_CACHE_SPEC.md` | yes | key identity, thread safety, memory domain, 512 MB not approved |
| `REPORTS/WAVE2_I01_CAPABILITIES_SPEC.md` | yes | `auraloom.caps/1`, safe defaults, version rules |
| `REPORTS/WAVE2_FAKE_BACKEND_ALIGNMENT.md` | yes | Fake bound to I-01/I-02/I-03 |
| `REPORTS/WAVE2_INTEGRATION_READINESS.md` | yes | conditions C1-C7 |
| `REPORTS/WAVE2_TEST_RESULTS.md` | yes | 64 + 162 + full-suite status (R-03) |
| `REPORTS/VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS.md` | yes | W2-P/W2-U registers (the eighth Wave 2 document) |

## 3. Project constraints that shape Stage 4

1. **Contracts are the source of truth.** `auraloom_stream` (I-01..I-03) is
   frozen; the real backend adapts to it, not the other way round. Any change
   must be additive and justified.
2. **One owner per resource.** `SinkLedger` owns played accounting; ACK is a
   lossy notification; the backend owns the vocoder; `ModelLifecycle` owns the
   single backend instance; there is one playback owner per sink.
3. **T6 is not T7.** `consumed` means the device took frames. Physical T7 needs
   a proven acoustic route; the known headset limitation stands.
4. **Honest statuses.** No PASS without a run; UNVERIFIED/BLOCKED where not run.
5. **Protected assets.** `main`, release artifacts, user data, A/B/C/D
   branches and worktrees untouched. No `reset --hard`, no `clean`.
6. **Storage.** Temp/benchmark artifacts on B:; no duplicate HF caches; no
   weights in the repository.
7. **Privacy.** No user phrases, translations, ASR/MT/TTS payloads, user
   recordings or reference voice audio in reports or commits.
8. **The stand is shared.** RTX 5080 16 GB, GPU shared with desktop apps;
   one machine, one reference voice; numbers are not guarantees.

## 4. Results

### 4.1 Headline measurements (real ZONOS3-Mini, RTX 5080)

| Measurement | Result | Status |
|---|---|---|
| Adapter over real weights | 540 warm runs (3 modes x 180), 0 errors | MEASURED |
| Prefix TTFA P50 / P90 | **284,98 / 538,60 ms** | MEASURED |
| Whole-clause TTFA P50 (baseline) | 2 447,93 ms | MEASURED |
| Real chunks before phrase end | yes (prefix mode, `INCREMENTAL` declared) | MEASURED |
| T0->T6 on real device (CABLE) | P50 **255,61 ms**, P90 321,18 (n=5) | MEASURED |
| T0->T7 | - | UNVERIFIED (no acoustic route) |
| Endpoint->T6/T7 | - | BLOCKED (ASR/MT weights absent) |
| Soak 100 requests | no latency drift (-6,8 ms first25 vs last25), 0 errors | MEASURED |
| GPU after unload | driver 6 205 -> 3 077 MB, 5 stable reloads | MEASURED |

### 4.2 Verdict

**READY WITH CONDITIONS** (see `STAGE4_READINESS_DECISION.md`). The contract
integration and the real backend path are validated; the real-path E2E, T7 and
human quality gate are not, and no production claim is made.

### 4.3 Companion reports

| Question | Report |
|---|---|
| Real Zonos API and the adapter mapping | `STAGE4_ZONOS_BACKEND_ADAPTER.md` |
| Conditioning cache identity and scenarios | `STAGE4_CONDITIONING_CACHE_VALIDATION.md` |
| VRAM by phase, allocated vs reserved vs driver | `STAGE4_GPU_MEMORY_REPORT.md` |
| Baseline / streaming / prefix latency | `STAGE4_LATENCY_BENCHMARK.md` |
| Quality proxies and blind pack | `STAGE4_AUDIO_QUALITY_REPORT.md` |
| Playback, T6, T7 | `STAGE4_PLAYBACK_AND_T7_REPORT.md` |
| Soak | `STAGE4_SOAK_TEST_REPORT.md` |
| Test pyramid | `STAGE4_TEST_RESULTS.md` |
| Open risks | `STAGE4_OPEN_RISKS.md` |
| Final decision | `STAGE4_READINESS_DECISION.md` |

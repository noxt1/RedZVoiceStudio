# WAVE1_INTEGRATION_PLAN

Proposal decisions and the dependency-justified consolidation order for the
four Wave 1 branches. This is a plan: **no integration branch was created, no
merge was performed, nothing was pushed.**

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE1_INTEGRATION_PLAN.md` |
| Review branch | `review/wave1-architecture-consolidation-2026-12-10` |
| Base | `8de9f63` |
| Branches | A `ed1d3a7`, B `484ce90`, C `b0b5930`, D `c5d7983` |
| Rule | Decisions follow evidence and dependencies, never implementation convenience. |
| Companion | `WAVE1_ARCHITECTURE_CONSOLIDATION.md`, `WAVE1_INTERFACE_DECISIONS.md`, `WAVE1_OWNERSHIP_MATRIX.md`, `WAVE1_OPEN_RISKS.md`, `WAVE1_TEST_COVERAGE_MATRIX.md` |

Decision vocabulary: **ACCEPT** (use as proposed), **MODIFY** (use after the
listed change), **REJECT** (do not use), **DEFER** (keep the question open, no
change now).

---

## 1. Proposal decisions (Phase VI)

| # | Proposal | Source | Decision | Required change | Required test |
|---|---|---|---|---|---|
| 1 | PCM-only hand-off | A spec §9.2, contracts `C-IO-01` | **ACCEPT** | None. Latents stay backend-internal; no common latent protocol. | Boundary schema test: no latent/KV/vocoder field crosses `I-02`; `latent_handoff` only `PCM_ONLY`. |
| 2 | `I-07` generator capability descriptor | A contracts §7 | **ACCEPT intent, MODIFY shape** | Fold into B's `BackendCapabilities` as optional fields with `schema_version`; drop duplicate `streaming_mode`; keep `suspend_resume: NONE`, `early_partial_decode: OFF`; unknown -> safe default. | Old backend plans as today; new fields ignored if unknown; no auto-enable. |
| 3 | 512 MB conditioning cache | A spec §6, B `conditioning.py` | **MODIFY (not accepted automatically)** | Measure artifact bytes per backend; declare RAM/VRAM/reserved/total domain; add `model_revision` + `schema_version` to the key; declare thread safety; never log raw keys. | Cache hit/miss/invalidation, byte-budget accounting per domain, concurrent access, eviction releases exactly once. |
| 4 | M-25 vocoder ownership | A spec §7.3 | **ACCEPT with condition** | State that vocoder release runs inside B's `ModelLifecycle` switch transaction; no second lifecycle. | Ownership test: one backend instance, one gate, `unload()` empties cache once; no vocoder in `auraloom_stream`. |
| 5 | `I-01` capability additions | C proposal §2 | **MODIFY** | Accept `cancel_granularity`, `finish_flush`, `metrics_marks` as optional; `incremental` already covered by `StreamingMode`; defer `hold_back_ramp`, `first_chunk_policy` to `I-07` with defaults; `suspend_resume` default NONE. | Capability round-trip; unknown field ignored; old backend unchanged. |
| 6 | `I-02` event field additions | C proposal §3 | **MODIFY** | Reuse B's names (`pcm`, `seq`, `seam`, `final`, `request_id`); add only `attempt`, `is_first`, `t_marks`, `duration_ms`, `residual_pcm_ms` as optional; no rename. | Event schema validator accepts old and new shapes. |
| 7 | `I-03` cancel receipt additions | C proposal §4 | **MODIFY** | Add optional `residual_pcm_ms`, `discarded_samples`, `state_released`, `vram_freed_mb`, `next_synth_ok`; keep "no row after ack"; keep first-reason-wins. | Receipt validation; residual accounted; next synthesis works after cancel. |
| 8 | Prefix attachment behind `TtsBackend.stream()` | C proposal §5 | **ACCEPT as research, DEFER production** | No production inclusion until the quality gate is passed and M3-M6 land. Human gate stays **INCONCLUSIVE**. | Adapter L1/L2; quality gate H1-H8 (pre-registered plan) before any status change. |
| 9 | `record_version` | D G-7 | **ACCEPT** | Already implemented as `RECORD_VERSION = 1`. | Template validates; unknown version rejected. |
| 10 | `level` | D G-7 | **ACCEPT** | Already implemented; restrict measured `first_audible_ms` to L4 as well. | L2 with audible start rejected; L3 with audible start rejected after the change. |
| 11 | Injected clock | D G-1 | **ACCEPT** | Fake defaults to `ManualClock`; a capped `RealClock` only for concurrency tests; production code gets a clock parameter when it is touched (not in this wave). | Same seed + manual clock -> identical digests; no wall-clock sleep in L1. |
| 12 | Cancel handle | D G-2 | **MODIFY** | Do not add a parallel cancel API: drive B's `CancelToken` through `stream(..., token)`; keep checkpoint labels as diagnostics. | Cancel at every checkpoint, exactly one terminal, no chunk after cancel, cross-thread cancel does not hang. |

B's own coordinator proposals (`STREAMING_ENGINE_CONTRACTS.md` §12):
P-01 ACK format **ACCEPT**; P-02 timeouts to settings **DEFER** (after
measurement, R-08); P-03 retire fallback playback only after `MicBridge` covers
every device **ACCEPT as sequencing rule**; P-04 `set_reference` cancel/flush
**ACCEPT for M2** (R-05); P-05 additive `stream_end` **ACCEPT**; P-06
`flow_stall_ms` **ACCEPT**; P-07 `wasted_ms` **ACCEPT**.

No proposal was rejected outright. Nothing was decided by "it is easier to
implement".

---

## 2. What lands from each branch

| Branch | Lands as | Files |
|---|---|---|
| B | New contract package + L1 tests + contracts doc | `01-ПРОЕКТ/auraloom_stream/**` (13 files), `01-ПРОЕКТ/tests/test_auraloom_stream_contracts.py`, `Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md`, `WAVE1_B_RESULT.md` |
| D | Test infrastructure + benchmark schema | `01-ПРОЕКТ/tests/fakes/**` (3 files), `01-ПРОЕКТ/tests/streaming/**` (9 files), `01-ПРОЕКТ/tools/benchmark_record.py`, `Documentation/REPORTS/PROPOSAL_D_TEST_INTERFACE_GAPS.md`, `WAVE1_D_RESULT.md` |
| A | Documentation only (research/spec) | `Documentation/REPORTS/VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md`, `VOICE_ENGINE_CONTRACTS.md`, `WAVE1_A_RESULT.md` |
| C | Documentation only (research; **stays research-only**) | `Documentation/REPORTS/PREFIX_PORTABILITY_MATRIX.md`, `PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md`, `PROPOSAL_prefix_backend_attachment.md`, `WAVE1_C_RESULT.md` |

- **Files of A to move:** none into production. The two specs and the result
  stay under `Documentation/REPORTS/`; the future clean-room prototype would
  go to `01-ПРОЕКТ/experiments/voice_engine_cleanroom/` only after approval.
- **B modules to move unchanged:** all 13 `auraloom_stream` files and the L1
  test file; no production file imports them in this wave.
- **C docs that stay research-only:** all four C documents. They must not be
  copied into `auraloom_stream`, `tools/` or `app/`.
- **D components for the test infrastructure:** `tests/fakes/**`,
  `tests/streaming/**`, `tools/benchmark_record.py`.

---

## 3. Conditions of the verdict

| ID | Condition | Blocks the branch consolidation? | Blocks what? |
|---|---|---|---|
| C1 | Rebind `FakeTTSBackend` to frozen `I-01`/`I-02`/`I-03` (D-FAKE-1) | No | Any L2 acceptance claim for the streaming engine |
| C2 | Deliver A's principles register and unknowns triage | No | A package readiness criteria |
| C3 | Decide `I-01`/`I-07` capability evolution (D-I07-1) | No | A/C adapter work, Gate 1 |
| C4 | Fix conditioning cache key, byte domain, thread safety (D-CACHE-1..3) | No | M2 conditioning cache |
| C5 | Treat R-03 as open; no full-suite PASS from a subset | No | Test status claims |
| C6 | Correct B's related-test count 186 -> 122 (+64 new) | No | Documentation accuracy only |

All six are non-blocking for consolidating the branches (the changes are
disjoint and additive), but they are blocking for claiming the *Streaming
Engine contracts are ready for implementation*.

---

## 4. Consolidation order (dependency-justified, not A->B->C->D)

All four branches touch disjoint paths, so textual conflicts are zero in any
order. The order below is chosen by semantic dependencies:

1. **B - contracts and package.** It defines `I-01`..`I-03`, which A, C and D
   all reference or must bind to. Merging it first gives every later branch a
   concrete interface to reconcile against.
2. **D - test infrastructure.** It consumes `I-01`..`I-03`; its Fake rebind
   (C1) can only happen once B exists. Its files (`tests/fakes/**`,
   `tests/streaming/**`, `tools/benchmark_record.py`) do not collide with
   B's `tests/test_auraloom_stream_contracts.py`.
3. **A - generator spec and contracts.** It consumes `I-01`/`I-02` and
   proposes `I-07`; reconciling field names is only meaningful after B is in.
4. **C - prefix research.** Its interface section consumes B's frozen
   contract and A's `I-07` direction; it is the last because it only reads.

Why not alphabetical: A's and C's interface sections depend on B's names, and
D's contract tests depend on B's protocol - so B must precede them; D precedes
A/C because its executable tests can then validate any reconciliation A/C
propose. Why not D first: D's Fake would freeze an alternative interface
before the real one exists (exactly the defect found).

---

## 5. Tests after each step

| After | Command | Expected |
|---|---|---|
| B | `python -m unittest tests.test_auraloom_stream_contracts` | 64 OK |
| B | `python -m unittest tests.test_audio_queue_bounds tests.test_playback_metrics tests.test_playback_ack tests.test_incoming_queue_bounds tests.test_playback_teardown tests.test_playback_retention` | 122 OK (not 186) |
| B | `python -m compileall -q auraloom_stream tests/test_auraloom_stream_contracts.py` | exit 0 |
| D | `python -m unittest discover -s tests\streaming -t tests -q` | 89 OK |
| D | `python -m compileall -q app tools tests` | exit 0 |
| D (after C1) | the same streaming suite against the rebound Fake | 89+ OK, no alternative interface left |
| A | docs only: `git diff --check`; check `I-07` marked PROPOSED, no code | clean |
| C | docs only: `git diff --check`; `git status` in `experiments/zonos_prefix_streaming` | clean, evidence untouched |
| All | `python -m unittest discover -s tests -q` (N runs, record each) | **Currently crashes `0xC0000005` (R-03) - never a PASS from a subset** |

Known environment failures on this checkout: `tests.test_voice_navigation`
2 failures (missing prompt reference audio) reproduce on base `8de9f63`, not
caused by any Wave 1 branch.

---

## 6. Hardware tests for the control build (L4/L5, later, owner present)

These are not run now and not claimed:

1. Cold/warm playback cycles on CABLE and monitor; 0 underrun over a 30-min soak.
2. T6/T7 on `cable_out`, `monitor_out`, `incoming_out` with the loopback protocol
   (T6 is never reported as T7).
3. Model switch with active synthesis: no stale READY, cancel reaches the gate,
   next phrase works.
4. `set_reference` during playback: old request cancelled with `VOICE_CHANGED`,
   exactly one terminal, new voice used after.
5. Monitor two-producer stress: attribution, no loss, bounded wait.
6. Headset vs wired low-latency output T7 (R-07) - owner decision first.

---

## 7. Rollback

Nothing is merged in this wave. When integration happens, each branch is a
separate merge commit on the integration branch; `main` is untouched and any
branch can be dropped without touching the others. No production file changes
in any branch, so rollback is a branch reset, never a data restore.

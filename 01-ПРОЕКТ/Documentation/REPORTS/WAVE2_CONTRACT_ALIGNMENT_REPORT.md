# WAVE2_CONTRACT_ALIGNMENT_REPORT

Wave 2 alignment of the four Wave 1 streams into one contract set: D's Fake
bound to B's interfaces, one capability vocabulary, a conditioning-cache
contract, A's documentation gaps closed and one cancellation model.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_CONTRACT_ALIGNMENT_REPORT.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` |
| Base | `9317d49` (review HEAD, local), verified before branching |
| Sources | A `ed1d3a7`, B `484ce90`, C `b0b5930`, D `c5d7983` |
| Verdict | **READY WITH CONDITIONS** (see `WAVE2_INTEGRATION_READINESS.md`) |

Honesty statement: no merge, push, PR, rebase or history rewrite was done. No
source branch or worktree was deleted. `main` was never touched. No user data
or model was changed. No GPU, audio device or hardware run backs any statement
here; L3-L5 are `NOT RUN`.

---

## 1. Verification before work

| Item | Expected | Verified |
|---|---|---|
| Main repo | `C:\Users\cyril\Downloads\123\redz_mx_soundboard` | yes (on a docs branch, untracked audit docs left untouched) |
| A `B:\Auraloom-Wave1\a` | `ed1d3a7` / `wave1-a-voice-generation` | yes |
| B `B:\Auraloom-Wave1\b` | `484ce90` / `wave1-b-streaming-contracts` | yes |
| C `B:\Auraloom-Wave1\c` | `b0b5930` / `wave1-c-prefix-research` | yes |
| D `B:\Auraloom-Wave1\d` | `c5d7983` / `wave1-d-testing-infra` | yes |
| Review `B:\Auraloom-Wave1\review` | `9317d49` / `review/wave1-architecture-consolidation-2026-12-10` | yes |
| New worktree | `B:\Auraloom-Wave1\wave2` from `9317d49` | created, `HEAD == 9317d49` |

No mismatch was found. Each branch is a linear descendant of `8de9f63` and
none was merged.

## 2. What was brought in (provenance preserved)

Only the modules needed for alignment, through
`git checkout <branch> -- <path>` (never a whole-branch merge):

| From | Paths |
|---|---|
| B `484ce90` | `01-ПРОЕКТ/auraloom_stream/**`, `01-ПРОЕКТ/tests/test_auraloom_stream_contracts.py`, `Documentation/REPORTS/STREAMING_ENGINE_CONTRACTS.md` |
| D `c5d7983` | `01-ПРОЕКТ/tests/fakes/**`, `01-ПРОЕКТ/tests/streaming/**`, `01-ПРОЕКТ/tools/benchmark_record.py` |
| A `ed1d3a7` | `Documentation/REPORTS/VOICE_ENGINE_CONTRACTS.md`, `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md` |

C's documents were read but not brought in: nothing from C is needed to align
contracts, and C stays research-only.

## 3. P0 tasks

| # | Task | Result | Deliverable |
|---|---|---|---|
| 1 | Rebind `FakeTTSBackend` to B's real contract, 22 scenarios | **DONE** - no parallel protocol, token-driven cancel, `AudioChunk`, `BackendCapabilities`, `ConditioningArtifact`, `BackendStats`; warm-up produces audio | `WAVE2_FAKE_BACKEND_ALIGNMENT.md` |
| 2 | Single I-01 with capabilities, no I-07 | **DONE** - additive optional fields, `auraloom.caps/1`, safe defaults, unknown-field/version rules, scheduler never assumes | `WAVE2_I01_CAPABILITIES_SPEC.md` |
| 3 | Conditioning-cache contract (512 MB not approved) | **DONE as contract** - key/schema/thread safety/domain/measurements; in-memory double tested; production cache **NOT** delivered | `WAVE2_CONDITIONING_CACHE_SPEC.md` |
| 4 | Close A's documentation gaps | **DONE** - principles, boundary, latents, PCM, conditioning, vocoder/lifecycle, errors, cancel, limits, unknowns, future requirements; unproven = PLANNED/UNVERIFIED | `VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS.md` |
| 5 | Unified cancellation model | **DONE** - B's token is the only mechanism; D's handle rebound; phases and races tested | `WAVE2_CANCELLATION_SPEC.md` |

## 4. Contracts agreed / changed / open

**Agreed (implemented in this branch):**
- One capability record: `BackendCapabilities` extended additively; `I-07`
  folded into `I-01` (no second record).
- Capability versioning and safe fallback; `suspend_resume: none`,
  `early_partial_decode: False` by default.
- Fake bound to `I-01`/`I-02`; cancellation only through `CancelToken`.
- Cache key includes backend, model id, revision, schema, artifact
  id/version and params digest; raw keys are never logged.
- ACK seal: at most one late `consumed`, never a resurrection; `consumed` is
  T6, not T7; the playback sink stays the fact source.

**Changed (additive, no renames):**
- `BackendCapabilities` gained 10 optional fields and helpers
  (`effective_capabilities`, `has_capability`, `parse_capabilities`).
- `CacheBudget`, `ConditioningKey`, `MemoryDomain` added to conditioning.
- `CapabilityVersionError` added to the error taxonomy.
- `validate_ack` now rejects `registered` with `frames != 0`;
  `validate_flush_receipt` checks the schema when present.

**Open:**
- U-06 (artifact across reload), U-07 (suspend/resume), D-25 (early decode
  quality), R-05 (`set_reference` production cancel), R-03 (native crash).
- Real per-backend artifact size and CUDA memory domain - UNVERIFIED.
- 512 MB budget: **not approved**; a budget must be measured.

## 5. Regressions

- **R-03** `0xC0000005`: reproduced once (run 2) in this session while
  `test_rc53_regressions.ExportFlowTests.test_failure_keeps_app_alive_and_allows_retry`
  waited in `wait_done`, with the `auraloom-segment` thread in
  `live_engine._segment_worker`. One clean full run also occurred (1412
  tests). It reproduces on base, does not involve Wave 2 modules, and is
  DEFERRED - see `WAVE2_TEST_RESULTS.md` §4.
- **test_voice_navigation**: two exact pre-existing environment failures
  (missing prompt audio), identical on base - recorded, not fixed.

## 6. Test matrix

L1 on every change (contracts, capabilities, cache, cancellation, Fake),
L2 for streaming logic (buffer/playback/underrun/backpressure), L3-L5 out of
scope. Runs: 64 B contract tests OK, 162 streaming tests OK, compileall OK,
full suite 1 clean run + 1 crash (R-03), `test_rc53_regressions` 5/5 isolated.
Unique Wave 1/2 streaming tests: **226** (64 + 162), not the mechanical
64+122+89. See `WAVE2_TEST_RESULTS.md`.

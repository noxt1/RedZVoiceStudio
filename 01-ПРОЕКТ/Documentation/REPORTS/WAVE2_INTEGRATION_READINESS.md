# WAVE2_INTEGRATION_READINESS

Readiness of the Wave 2 contract set for integration into the Auraloom project.
This document does not compete with `ROADMAP.md`; it only records what is ready,
what is conditional and what is blocked.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_INTEGRATION_READINESS.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` (from `9317d49`) |
| Verdict | **READY WITH CONDITIONS** |

---

## 1. Verdict

**READY WITH CONDITIONS.** The two hard gates for software integration are met
in this branch:

1. **The Fake implements B's contracts** - `TTSBackend`, `AudioChunk`,
   `BackendCapabilities`, `ConditioningArtifact`, `BackendStats`, `CancelToken`;
   no parallel protocol or adapter hides an incompatibility.
2. **The capability vocabulary is agreed** - one `I-01` record with version,
   safe defaults, unknown-field/version rules and a scheduler that never assumes
   an undeclared capability.

Hardware-only questions (L3-L5, real T7, VRAM) do not block software
integration. The conditions below block a claim of *production readiness*, not
the integration of these modules.

## 2. Conditions

| ID | Condition | Blocks what | Owner |
|---|---|---|---|
| C1 | Real `VoiceConditioningCache` implementation + measured per-backend budget/domain | production conditioning cache | coordinator |
| C2 | U-06 probe (artifact across reload) before `survives_reload` | cache survival claim | A + B |
| C3 | U-07 state-equality probe before any suspend/resume | scheduler preemption | A + B |
| C4 | R-03 native crash investigation (WER dump, bisect) | full-suite green claim | coordinator |
| C5 | `set_reference` production cancel/flush (R-05) | voice-switch consistency | B + coordinator |
| C6 | L3/L4/L5 runs on real hardware | GPU/device/audible/soak claims | coordinator + owner |
| C7 | 512 MB budget approval - currently NOT approved | any cache budget number | coordinator |

## 3. File list and integration order

Dependency order (not alphabetical), each step independently testable:

1. **B contract package** - `01-ПРОЕКТ/auraloom_stream/**` (13 files),
   `01-ПРОЕКТ/tests/test_auraloom_stream_contracts.py` (64).
2. **Wave 2 contract extensions** (this branch) -
   `auraloom_stream/core/backend.py`, `conditioning.py`, `errors.py`,
   `transport.py`.
3. **D test infrastructure rebound** - `01-ПРОЕКТ/tests/fakes/**`
   (`fake_tts_backend.py`, `stream_harness.py`, `conditioning_cache.py`,
   `__init__.py`), `01-ПРОЕКТ/tests/streaming/**` (10 files incl. the 4 new
   test modules), `01-ПРОЕКТ/tools/benchmark_record.py`.
4. **A documentation** - `Documentation/REPORTS/VOICE_ENGINE_CONTRACTS.md`,
   `VOICE_ENGINE_GENERATOR_BACKEND_SPEC.md`,
   `VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS.md`.
5. **Wave 2 reports** - the seven `WAVE2_*` documents plus the A-gap document.
6. **Project docs** - `CHANGELOG.md`, `DECISIONS.md` entries.

After each step: `python -m unittest tests.test_auraloom_stream_contracts`
and `python -m unittest discover -s tests\streaming -t tests -q` must stay
green (64 + 162 today).

## 4. What integration must NOT do

- Do not merge the source branches wholesale: only the listed paths.
- Do not enable `auraloom_stream` in production code - no production import
  exists and none is added in this wave.
- Do not claim L3-L5, T7, VRAM or a Prefix quality advantage.
- Do not treat the in-memory conditioning cache as production.
- Do not delete or rewrite any source branch/worktree.
- Do not force-push or rewrite `main`.

## 5. Evidence

| Evidence | Location |
|---|---|
| Alignment report | `WAVE2_CONTRACT_ALIGNMENT_REPORT.md` |
| Capability spec | `WAVE2_I01_CAPABILITIES_SPEC.md` |
| Cache spec | `WAVE2_CONDITIONING_CACHE_SPEC.md` |
| Fake binding | `WAVE2_FAKE_BACKEND_ALIGNMENT.md` |
| Cancellation | `WAVE2_CANCELLATION_SPEC.md` |
| Test results | `WAVE2_TEST_RESULTS.md` |
| A gap closure | `VOICE_ENGINE_PRINCIPLES_AND_UNKNOWNS.md` |
| Raw logs | `B:\Auraloom-Wave1\artifacts\wave2\` |

Source branches `wave1-a/b/c/d` and the review branch are intact; nothing was
pushed or merged.

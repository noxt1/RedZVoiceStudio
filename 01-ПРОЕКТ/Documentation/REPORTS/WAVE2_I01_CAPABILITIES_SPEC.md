# WAVE2_I01_CAPABILITIES_SPEC

Single `I-01` capability vocabulary for the Auraloom Streaming Engine. There is
no separate `I-07`: the generator descriptor is an additive extension of B's
`BackendCapabilities`.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_I01_CAPABILITIES_SPEC.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` |
| Base | `9317d49` (review HEAD), never `main` |
| Source modules | `01-ПРОЕКТ/auraloom_stream/core/backend.py` (B, `484ce90`) |
| Tests | `tests/streaming/test_i01_capabilities.py` (13), `tests/test_auraloom_stream_contracts.py` (64) |
| Status | Contract implemented and tested in this branch; Gate 1 acceptance is the coordinator's |

Honesty statement: this document describes a contract, not a running production
backend. No GPU, model or audio device was involved. Old-backend compatibility is
proved structurally with a test double, not with a real engine backend.

---

## 1. Schema

`BackendCapabilities` is a frozen dataclass with `auraloom.caps/1`. Required
fields are the pre-Wave-2 baseline; every Wave 2 field is optional with a safe
default.

| Field | Type | Required | Default | Validation |
|---|---|---|---|---|
| `streaming` | `StreamingMode` (`incremental`/`clause`/`oneshot`) | yes | - | enum type |
| `native_sample_rate` | `int` | yes | - | `> 0` |
| `languages` | `tuple[str, ...]` | yes | - | none (lower-cased on query) |
| `max_text_chars` | `int` | no | `0` | `>= 0` |
| `chunk_ms_range` | `(int, int)` | no | `(0, 0)` | `0 <= lo <= hi` |
| `hot_voice_swap` | `bool` | no | `False` | - |
| `deterministic` | `bool` | no | `False` | - |
| `thread_safe` | `bool` | no | `False` | honest `False` today |
| `schema_version` | `str` | no | `"auraloom.caps/1"` | non-empty |
| `cancel_granularity` | `str` | no | `"chunk"` | known values `chunk`/`frame`/`step`; unknown degrades to `chunk` |
| `finish_flush` | `bool` | no | `False` | - |
| `metrics_marks` | `tuple[str, ...]` | no | `()` | tuple |
| `suspend_resume` | `str` | no | `"none"` | `none`/`boundary`/`mid_clause`; unknown degrades to `none` |
| `early_partial_decode` | `bool` | no | `False` | - |
| `latent_handoff` | `str` | no | `"pcm_only"` | only `pcm_only` is defined |
| `conditioning_lifecycle` | `str` | no | `"per_request"` | `per_request`/`cached`/`survives_reload`; unknown degrades |
| `hold_back_ramp_ms` | `int` | no | `0` | `>= 0` |
| `first_chunk_policy` | `str` | no | `"immediate"` | `immediate`/`after_preroll`; unknown degrades |

The JSON/IPC protocol stays v3. `schema_version` is the capability vocabulary,
not `TRANSPORT_SCHEMA_VERSION` (1) and not the IPC protocol version.

## 2. Safe defaults (never optimistically upgraded)

| Capability | Safe default | Meaning |
|---|---|---|
| `suspend_resume` | `none` | never preempt mid-generation; boundary-only if ever proved |
| `early_partial_decode` | `False` (OFF) | no first-chunk ABX, no early decode |
| `latent_handoff` | `pcm_only` | latents never cross the backend boundary |
| `conditioning_lifecycle` | `per_request` | no artifact survives a reload by assumption |
| `cancel_granularity` | `chunk` | cancel is observed per chunk at most |
| `hold_back_ramp_ms` | `0` | no hold-back without a policy value |
| `first_chunk_policy` | `immediate` | no pre-roll gate by assumption |
| `finish_flush` | `False` | a backend may not flush on finish unless it says so |
| `metrics_marks` | `()` | no metric is produced unless declared |

## 3. Who declares and who reads

- **Declares:** the backend implementation, through `capabilities()`. It is the
  only model-facing contract (`SR-01`).
- **Reads:** the planner (`plan_text`), the scheduler, the lifecycle and the
  conditioning cache - always through `effective_capabilities()` and
  `has_capability()`, never by trusting a raw optional field.
- **Lifecycle:** capabilities are read once when the backend becomes READY and
  are immutable for that backend's life. A backend switch re-reads them. There
  is no dynamic upgrade of a running request.
- **Conditioning cache:** uses `conditioning_lifecycle`; `survives_reload` is
  honoured only when declared, otherwise the cache invalidates on unload.

## 4. Version rules

| Case | Reader behaviour |
|---|---|
| Same major, unknown field | ignore the field; keep known values |
| Same major, unknown enum value | degrade that capability to its safe default |
| Unsupported major (e.g. `/9`) | keep the baseline (mode, rate, languages), force every optional capability to safe; `version_supported == False` |
| Unsupported major, strict mode | raise `CapabilityVersionError` (`reason_code=capability_version`) - the lifecycle uses non-strict and logs it |
| Missing required baseline field | `ValueError` (not a capability record) |
| Non-mapping record | `TypeError` |

A capability is "declared" only when its effective value differs from the safe
default (`has_capability`). The scheduler must never assume an undeclared
capability; absence can only remove features.

## 5. Scheduler impact

- `plan_text` still keys only on `streaming`; `ONESHOT` is sliced and labelled,
  never hidden.
- Preemption: only at chunk boundaries unless `suspend_resume` is declared and
  a state-equality probe passes (U-07 stays OPEN).
- Early decode: never scheduled unless `early_partial_decode` is declared and
  D-25's quality gate passed.
- Hot voice swap: only when `hot_voice_swap` is declared and
  `set_conditioning()` returns `True`.
- A degraded (unsupported-version) backend plans conservatively; the engine
  stays alive because the baseline is still readable.

## 6. Old-backend compatibility

The pre-Wave-2 shape (three required fields) constructs, plans exactly as
today, reports every optional capability as undeclared and still satisfies the
`runtime_checkable` `TTSBackend` protocol. Proven by
`OldBackendWithoutFields` in `tests/streaming/test_i01_capabilities.py`.

## 7. Tests (13, all PASS)

Old backend without fields; all fields; unknown field; unknown version (safe);
version strict error; missing capability defaults; NONE/OFF defaults; invalid
enum value; negative numeric; malformed record; protocol conformance; scheduler
never assumes; declaration visibility.

Not proven: that any real backend declares these values correctly, and any
GPU-side effect. Those are L3/L4 questions.

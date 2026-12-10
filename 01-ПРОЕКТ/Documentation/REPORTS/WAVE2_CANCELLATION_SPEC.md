# WAVE2_CANCELLATION_SPEC

One cancellation mechanism for the Auraloom Streaming Engine: B's
`CancelToken` + `CancellationManager` (`auraloom_stream/core/cancellation.py`).
D's Fake cancel handle is rebound to it; no second token, registry or session
lifecycle exists in the test infrastructure.

| Field | Value |
|---|---|
| Document | `REPORTS/WAVE2_CANCELLATION_SPEC.md` |
| Worktree | `B:\Auraloom-Wave1\wave2` |
| Branch | `fix/wave2-contract-alignment-2026-12-10` |
| Contract source | B `core/cancellation.py` (`484ce90`) |
| Tests | `tests/streaming/test_cancellation_model.py` (15), `tests/test_auraloom_stream_contracts.py` cancel/transport classes (64 total), 22-scenario `S14`/`S20` |
| Status | Semantics tested at L1/L2; production wiring is M2 (not this wave) |

---

## 1. Owners

| Mechanism | Owner | Phase | Status |
|---|---|---|---|
| `CancellationManager` session/request tokens | B M-08 | M2 | Contract defined and tested; production not wired |
| `Engine.gen` / `_bump_gen` | production | until M2 | Absorbed by the session token; sole owner until then |
| `_incoming_floor` / `_incoming_cancel` | production | until M2 | Absorbed by request tokens |
| `synth_scheduler.CancelToken` | production | until M2 | Wrapped by B's token (same `is_set`/`wait` surface) |
| D Fake `cancel()`/`flush()` | test infra | now | **Fault drivers only**, not the contract path |
| ACK seal after a terminal | B `AckOrdering` | M1 | Frozen |

There is exactly one mechanism per phase. The new manager is never enabled
beside the old guards in production.

## 2. Semantics (frozen)

- **Hierarchy:** session token -> request tokens. `cancel_all(reason)` cancels
  every request and the session; `new_session()` starts an epoch and cancels
  the previous one.
- **First reason wins:** `cancel()` is idempotent; a later reason never
  overwrites the first. `CancelReason` is a stable string set (11 values).
- **Not an error:** the outcome is `CANCELLED`; the UI sees
  `done(cancelled=True)`, not `tts_error`.
- **Played samples are never rolled back:** cancellation marks a boundary; the
  buffer discards `offset >= played` only.
- **A request created after its session was cancelled starts cancelled.**
- **Bounded registry:** finished requests are removed; the holder's token
  stays valid. Cancel of an unknown id is a counted `stale` no-op.

## 3. Behaviour by case

| Case | Required behaviour | Test |
|---|---|---|
| Repeated cancel | exactly one `True`, reason unchanged | `TokenSemantics.test_repeated_cancel_first_reason_wins` |
| Cancel of a finished operation | no-op, `stale` counter, holder token still usable | `test_cancel_of_finished_op` |
| Late callback | raises `RequestCancelled` with the first reason, twice | `test_late_callback_after_cancel` |
| Cancel during generation | checkpoint observes it, no chunk after, one terminal | `CancelPhases.test_generation_phase`, `S14` |
| Cancel during buffering | queued audio discarded and accounted, played kept | `test_buffering_phase` |
| Cancel during flush | one terminal; the first observed terminal wins | `test_flush_phase_first_terminal_wins` |
| Cancel during reload | switch reason, unload, clean reload | `test_reload_phase` |
| `set_reference` | new conditioning ready -> cancel/flush old with `VOICE_CHANGED` -> new request uses the new artifact | `test_set_reference_phase` |
| Model switch | `cancel_all(MODEL_SWITCHED)`; a later `SHUTDOWN` does not overwrite | `test_model_switch_and_shutdown_are_distinct_reasons` |
| Voice profile | invalidate conditioning + `VOICE_CHANGED` (same rule) | `test_set_reference_phase` |
| Shutdown | `cancel_all(SHUTDOWN)` | `test_session_hierarchy` |
| Cancel vs finish race | exactly one winner across threads | `test_cancel_race_with_finish_is_consistent` |
| Cross-thread cancel | producer thread joins, no hang | `S20NoHungTasks` |

## 4. ACK interaction

`consumed` ACKs are T6 (device took frames), never T7 (heard). After the
terminal event is sealed:

- at most one final `consumed` is accepted for accounting;
- a second one is rejected (`post_terminal_consumed`);
- `buffered`/`registered` of the sealed epoch are rejected (`sealed`);
- the request is never resurrected and `consumed_frames` is unchanged after
  the rejected ACK.

Proven by `AckAfterTerminal` and B's `AckOrderingTests`.

## 5. Races and hangs

- Token state is guarded by one lock; the first-wins check and timestamp write
  are atomic.
- `CancelToken.wait(timeout)` is bounded; no unbounded join is allowed in a
  switch (`SwitchPolicy` timeouts).
- The Fake checks the token at `pre_row`, `post_gate`, `post_delay` and
  `post_yield`; a consumer that stops pulling leaves the generator closable
  and the `finally` block emits at most one terminal event.
- `unload()` while active sets the internal stop signal; the next pull ends
  with one terminal.

## 6. Open items

- `set_reference` still does not bump `Engine.gen` in production (R-05, OPEN);
  the rule above is the M2 target, not implemented code.
- The old production guards remain the sole owners until their M2 absorption.
- No thread-sanitizer or long soak run backs the race section (L5 NOT RUN).

# PROPOSAL_D_TEST_INTERFACE_GAPS

| Field | Value |
|---|---|
| Author | Stream D (testing/benchmark infrastructure) |
| Status | **PROPOSAL** - for the coordinator and Stream B; no contract document was edited |
| Applies to | `I-01` (`TTSBackend` protocol), `I-02` (event schema), `I-03` (ack/cancel/flush), `I-04` (benchmark record) |
| Evidence | `tests/fakes/fake_tts_backend.py`, `tests/fakes/stream_harness.py`, `tests/streaming/*` in this worktree |

At this base commit the `auraloom_stream` package does not exist yet, so
`I-01`..`I-03` are not frozen and contract-bound tests could not be written
against them. The Fake therefore implements the existing
`tools/tts_backends.py::TtsBackend` surface plus the structural extensions
below. When the contracts freeze, the Fake should be re-bound to them; the
tests listed here are the ones that will then move from "structural" to
"frozen-contract" evidence.

Each gap below has: the concrete test that needs it, the example, the
proposal, and what cannot be proven without it.

---

## G-1 Clock injection

**Test that needs it:** every L2 timing test, e.g.
`test_chunk_assembly.Assembly.test_cadence_follows_the_virtual_clock`.

```python
backend = FakeTTSBackend(FakeScenario.steady(rows=6), clock=ManualClock())
result = drive(backend)
assert [e.t_ms for e in backend.events if e.kind == "chunk"] == \
       [20.0, 30.0, 40.0, 50.0, 60.0, 70.0]
```

Today the engine's timing reads `time.monotonic()` / sleeps directly. With a
real clock, L2 either sleeps wall-clock time (slow, flaky on a loaded CI box)
or cannot test cadence at all.

**Proposal:** accept an injected clock with `now_ms() -> float` and
`sleep(ms) -> None` (or `wait_until(t_ms)`), defaulting to the system clock in
production. The Fake's `ManualClock` is the reference implementation.

**Without it:** cadence, pre-roll, gap-induced underrun and stall tests stay
real-time and flaky - or are not written.

---

## G-2 Cancellation handle with checkpoint semantics

**Test that needs it:** `test_cancel_flush.CancelAtEveryCheckpoint.*`.

```python
stream = backend.stream()
next(stream); next(stream)
backend.cancel()
assert list(stream) == []                      # no chunk after cancel
terminal = backend.terminal_event()
assert terminal.kind == "cancel"
assert terminal.detail["checkpoint"] in ("pre_row:2", "post_yield:1")
assert len([e for e in backend.events if e.is_terminal]) == 1
```

**Proposal:** a request handle exposing `cancel(reason)` and a cancel event,
and a guarantee that **exactly one terminal event per request** is emitted
(`done` | `cancel` | `error` | `flush`), even when the consumer abandons the
iterator. The checkpoint label is the Fake's debugging field; the engine needs
at least the terminal guarantee and the no-chunk-after-cancel rule.

**Without it:** a test can show "cancel was requested" but not "cancel was
observed, once, at a known point".

---

## G-3 Flush distinct from cancel, with residual accounting

**Test that needs it:** `test_cancel_flush.Flush.test_flush_with_queued_and_in_flight`.

```python
result = drive(backend, flush_after=2)
assert result.terminal == "flush"
assert result.terminal_event.discarded_frames > 0
assert result.delivered_frames \
     + sum(f for _, f, _ in result.residual) \
     + result.terminal_event.discarded_frames == result.script_frames
```

**Proposal:** `flush()` as a separate operation from `cancel()`, a documented
priority when both are requested (the Fake gives cancel precedence), and
`discarded_frames` (plus per-request residual) on the terminal record. Played
frames are never rolled back.

**Without it:** flush and cancel are indistinguishable in evidence, and
undelivered audio cannot be reconciled.

---

## G-4 Event schema minimum

**Test that needs it:** `test_stream_contracts.EventSequence.*`, all L1 event
tests.

Concrete event as produced by the Fake:

```json
{"seq": 12, "kind": "chunk", "t_ms": 170.0, "request_id": "req-1",
 "generation": 1, "index": 5, "frames": 240, "sample_offset": 1200,
 "reason": "", "detail": {"delay_ms": 10.0, "first_sample": 0.31}}
```

**Proposal:** `I-02` should guarantee per event: `seq` strictly increasing,
`kind`, `t_ms` from the injected clock, `request_id`, `generation`, `index`,
`frames`, `sample_offset` (contiguous, never overlapping), `reason`, and a
JSON-serializable `detail`. Terminal events carry `discarded_frames` and
`checkpoint`. All values primitive (no numpy arrays) so records are directly
comparable and hashable.

**Without it:** ordering/duplication/loss assertions have to guess field
names and shapes per backend.

---

## G-5 Explicit backpressure result

**Test that needs it:** `test_chunk_assembly.Backpressure.*`.

```python
outcome = buffer.push("req-1", chunk, policy=TTS)
assert outcome.accepted is False and outcome.reason == "backpressure"
assert buffer.stats["dropped_frames"] == 0
```

**Proposal:** the queue/sink push returns `accepted`, `reason`, `dropped`
frames and `waited_ms` (the existing `app/audio_queue.py::PushResult` is the
model). TTS audio is never silently dropped; the producer backs off or fails
explicitly. Capture audio may evict, but must report the evicted frames.

**Without them:** backpressure is only observable as "it got slow", and a
silent drop looks like success.

---

## G-6 Playback lifecycle with a single terminal

**Test that needs it:** `test_chunk_assembly.CleanupAndLifecycle.test_playback_lifecycle_completes_exactly_once`.

```python
sink.start()
sink.tick(buffer, stream_done=False)
sink.complete()
with self.assertRaises(AssertionError):
    sink.cancel("late")          # a second terminal is a bug
```

**Proposal:** lifecycle `idle -> playing -> completed | cancelled | failed`,
exactly one terminal transition, and the pinned underrun taxonomy of
`tests/test_underrun_semantics.py` (real underrun vs idle vs tail vs partial)
kept as the definition. `complete` only after the stream is done and the
buffer drained.

**Without it:** "completed" can be reported for a cancelled or failed request,
which is exactly the kind of claim the plan forbids.

---

## G-7 I-04 record extensions (D-owned)

`tools/benchmark_record.py` adds two fields to the minimum list of plan
section 9: `record_version` (schema evolution) and `level` (L1-L5). `level`
is what lets the validator reject dishonest combinations, e.g. an L2 record
with a measured `first_audible_ms` or a non-`NOT MEASURED` `vram_mb`, or an
L3-L5 record with `model: "none"`. This is a proposal for the coordinator to
accept or trim; the validator is the executable definition.

---

## Requested decisions

1. Accept G-1..G-6 as input for the frozen `I-01`..`I-03` (or reject with the
   shape B prefers).
2. Confirm the terminal-event set and the cancel-over-flush priority.
3. Confirm the `I-04` extension in G-7.

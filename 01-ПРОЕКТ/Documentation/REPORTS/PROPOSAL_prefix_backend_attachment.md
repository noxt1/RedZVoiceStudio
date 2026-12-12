# PROPOSAL - Prefix attachment point and `I-01`/`I-02` capability additions

| Field | Value |
|---|---|
| Document | `REPORTS/PROPOSAL_prefix_backend_attachment.md` |
| From | Stream C (Prefix research), branch `wave1-c-prefix-research`, base `8de9f63` |
| To | Coordinator (owner of `I-01`..`I-06`) and Stream B (owner of `I-01`..`I-03`) |
| Date | 2026-12-10 |
| Status | **PROPOSAL - NOT A CONTRACT** |
| Rule | This file does not edit `STREAMING_ENGINE_CONTRACTS.md`, the work plan or any B document. If B's frozen interface already covers a field, the frozen text wins and this item is withdrawn. |

## 1. Why

The Stage 1/3/3.1 prototype proves an isolated prefix loop: TTFA P50
306-316 ms, cancellation 8/8, 30-min soak clean, quality proxies stable, human
gate `INCONCLUSIVE`. To attach it to Auraloom at all, the engine contract must
be able to express four facts that the current backend shape (as described in
`AGENT_PARALLEL_WORK_PLAN.md` §5 and `STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
§10) does not obviously carry:

1. a backend may emit audio **before** the end of text;
2. its decoder is **stateful** and each frame is decoded once;
3. cancellation has a known **granularity** and a receipt (ack vs compute stop);
4. the last chunk needs `finish()`/`flush()` with a cap.

Without these in `I-01`, a prefix adapter would either hide them (a private
contract - forbidden) or widen the interface itself (also forbidden).

## 2. Proposed `I-01` `BackendCapabilities` additions

```text
incremental: bool                 # default False
streaming_decode: bool            # default False
first_chunk_policy: enum          # full_codebooks | early_partial_allowed
hold_back_ramp: tuple[int, ...] | None
cancel_granularity: enum          # row | frame | decode_unit | none
finish_flush: bool                # default False
metrics_marks: tuple[str, ...]     # subset of T2,T3,T4,T8
suspend_resume: bool              # default False
```

Reasoning per field:

| Field | Measured basis | What breaks without it |
|---|---|---|
| `incremental` | TTFA 306-316 ms vs 986-3465 ms | Scheduler cannot distinguish a streaming backend from a clause backend; it would treat the first chunk as a full clause. |
| `streaming_decode` | SNR 40-54 dB, no re-decode by design | Buffer and metrics cannot know whether chunks are independent or stateful; replay/reorder rules become unsafe. |
| `first_chunk_policy` | Early decode SNR 17-32 dB, off by default (D-25) | The early-decode mode would have to be enabled by backend name, not by declared policy. |
| `hold_back_ramp` | Ramp 1-2-4-8-15, hold-back in Stage 1 §D.1 | Policy parameters become hardcoded Zonos constants inside the adapter. |
| `cancel_granularity` | 9.4-24.1 ms in-flight stop; ack 0.001-0.002 ms | Scheduler cannot bound drain time or decide preemption points at chunk boundaries. |
| `finish_flush` | Trailing silence never cut in 12 phrases | Last partial frame handling would be adapter-private. |
| `metrics_marks` | T2/T3/T4/T8 produced by the generator | The engine would have to guess which marks a backend can supply. |
| `suspend_resume` | Not supported by the prototype | Scheduler must know it may only preempt at boundaries. |

Defaults are backwards compatible (`False`/`None`), so existing backends keep
their behaviour.

## 3. Proposed `I-02` event fields (additive)

```text
chunk:          request_id, attempt, seq, pcm, sample_rate,
                frame_index, is_first, is_final,
                t_marks{t2,t3,t4}, duration_ms
stream_end:     request_id, outcome(completed|cancelled|failed|partial_failed),
                reason, first_chunk_ms, synth_ms, audio_ms, residual_pcm_ms
stream_metrics: request_id, ttfa_ms, first_pcm_ms, generation_ms,
                chunk_count, max_gap_ms, audio_ms, underruns, dropped
```

These reuse the existing `stream_start`/`chunk`/`stream_end`/`stream_metrics`
family from the architecture review §10.1; nothing here replaces `I-02`, it
asks for fields.

## 4. Proposed `I-03` semantics

- `cancel` receipt carries: `acked_ts`, `compute_stopped_ts`,
  `rows_after_ack`, `decodes_after_ack`, `residual_pcm_ms`,
  `discarded_samples`, `state_released`, `vram_freed_mb`, `next_synth_ok`.
- Guarantee requested: **no row is delivered after ack**; compute already in
  flight completes and is counted (the prototype measured 9.4-24.1 ms).
- Residual PCM that was already handed to playback is counted, never claimed
  as played or silently dropped.
- After `cancel`, the next synthesis on the same backend must work (8/8 in the
  prototype).

## 5. Attachment point

Preferred shape: the prefix decoder is an implementation detail **behind**
`TtsBackend.stream()` (`I-01`), selected by a capability/flag, absorbed in
migration phase M6 of the Stage 3 review - not a parallel control plane and not
a second playback path.

```text
engine scheduler -> I-01 backend (PrefixStreamAdapter) -> I-02 chunks
                  <- I-03 ack/cancel/flush
playback owner    -> I-03 ack (played_ms/buffered_ms) -> engine credit
```

The adapter owns generator state (LM cache, decoder state, finishing state);
the engine owns requests, buffer, playback and ack. No second queue, no second
ledger, no second playback owner (P0-1 of the architecture review).

## 6. Open questions for B

1. Does `I-01` v-frozen already include an `incremental`-like capability? If
   yes, only the cancel-granularity and finish/flush fields remain.
2. Should `cancel_granularity` be a capability or a property of the cancel
   token (`I-03`)? C proposes capability (it is a backend property).
3. Is `metrics_marks` acceptable, or are marks always synthetic from engine
   timestamps?
4. Credit policy: may the adapter consume the `buffered` ack (`I-03`) directly,
   or does only the scheduler hold credit?

## 7. What C does not request

- No change to `TTSBackend` method names or lifecycle.
- No new transport, no new protocol version.
- No prefix-specific field in the engine (names must stay model-agnostic).
- No production integration in this wave.

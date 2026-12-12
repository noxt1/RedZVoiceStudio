# PREFIX_PORTABILITY_MATRIX

Technical analysis of the Stage 1 / Stage 3 / Stage 3.1 prefix-streaming
evidence: what is proven, what is not, what is portable to Auraloom's own
engine, what is Zonos-bound, and what needs another architecture or a separate
benchmark.

| Field | Value |
|---|---|
| Document | `REPORTS/PREFIX_PORTABILITY_MATRIX.md` |
| Stream | C - Prefix research (Wave 1) |
| Branch | `wave1-c-prefix-research` |
| Base HEAD | `8de9f63` |
| Date | 2026-12-10 |
| Scope | Documentation only. No production code, no `Zonos3Backend.stream`, no pipeline, no playback, no integration. |
| Human Listening Gate | **INCONCLUSIVE** - quoted as-is; no quality advantage is attributed to Prefix anywhere in this document |

Status vocabulary follows `TEST_RESULTS.md` §1: `MEASURED` / `DERIVED` /
`ESTIMATED` / `NOT VERIFIED` / `NOT REPRODUCED`. The four evidence categories
below are an analysis overlay, not a replacement for those statuses.

---

## 1. Sources and method

Read in full (all in this worktree):

- `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`
- `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md`
- `REPORTS/STAGE3_1_T7_MEASUREMENT_REPORT.md`
- `REPORTS/STAGE3_1_FINAL_REPORT.md`
- `REPORTS/STAGE3_1_HUMAN_LISTENING_PROTOCOL.md`
- `REPORTS/STAGE_3_ARCHITECTURE_INTEGRATION_REVIEW.md`
- `TEST_RESULTS.md` (§2, §4.1, §6), `DECISIONS.md` (D-05, D-07, D-25, D-36,
  D-37), `REPORTS/AGENT_PARALLEL_WORK_PLAN.md`,
  `REPORTS/agent_work_packages/C_PREFIX_RESEARCH.md`
- Human gate package
  `experiments/zonos_prefix_streaming/stage3_1_human_gate/*`
  (`HUMAN_LISTENING_REPORT.md`, `human_gate_summary.json`,
  `ANALYSIS_NOTES.md`, `blind_results.csv`, `decoded_results.csv`,
  `session.json`, `listening_key.csv`, `listening_pairs.csv`,
  `listening_pack_sha256.txt`, `integrity_manifest.sha256`) - **read-only**,
  nothing rewritten.
- Stage 3 summary artifacts `experiments/zonos_prefix_streaming/stage3/results/*`
  (`ab_summary.json`, `quality_pack.csv`, `cancellation_summary.json`,
  `soak_summary.json`, `checksums.sha256`).

No new run was executed. No number was re-measured. Every number below is
quoted from one of these sources with its original label.

### 1.1 Integrity check (read-only)

- Working tree clean at `8de9f63`; `git diff --check` clean.
- `stage3/results/checksums.sha256`: 27 files. On this checkout 15 differ from
  the manifest **only because of Git line-ending normalisation** - the
  manifest was computed on LF originals and `core.autocrlf=true` checks text
  files out as CRLF. Re-hashing the content with LF endings reproduces the
  manifest for every sampled mismatch (`__init__.py`, `stage3_common.py`,
  `LISTENING_PROTOCOL.md`, `test_stage3_prefix.py`). All result CSV/JSON
  match byte-for-byte.
- `stage3_1_human_gate/integrity_manifest.sha256`: 14 files. `session.json`,
  `human_gate_summary.json`, `HUMAN_LISTENING_REPORT.md`, `ANALYSIS_NOTES.md`,
  `check_human_gate.py` and the tests match as-is. Five text copies differ only
  by EOL; for `blind_results.csv` and `decoded_results.csv` the original files
  on `B:\Auraloom-BuildWork\tmp\stage3-1-t7\listening_results\` hash exactly to
  the manifest values (`73c9fd2d…`, `cf2584ed…`) and are content-identical to
  the repository copies after LF normalisation.

Conclusion: the canonical evidence is intact; the sha256 differences are a
checkout artifact, not a content change. Nothing in the gate package was
modified.

---

## 2. Evidence classification

Every source result is classified into exactly one primary category:

1. **MEASURED** - proven by a measurement (direct run or observed artifact).
2. **TESTED, NOT E2E** - proven by tests or an instrumented harness, but not
   end-to-end through the product.
3. **NOT PROVEN** - claimed or expected, but the evidence cannot support it.
4. **REFUTED / LIMITED** - a test result contradicts the claim or bounds it.

A row can be *limited* while its measured part stays in category 1; the split
is listed explicitly where it matters. Category counts over the 56 atomic
items below: **(1) 31, (2) 6, (3) 10, (4) 9**.

### 2.1 Stage 1 (S1)

| ID | Result | Cat | Evidence / limit |
|---|---|---|---|
| S1-01 | Row loop reproduces `generate()` codes on 4 phrases (seed 1234) | 1 | `codes_equal=True` on `ru_s1, ru_m1, ru_l1, es_m1`; scope is 4 phrases, not the corpus |
| S1-02 | TTFA P50 288-330 ms vs baseline 1106-1639 ms | 1 | 24 runs, 8 phrases x3; installed HF port baseline |
| S1-03 | First chunk ready 307-405 ms | 1 | same runs |
| S1-04 | SNR vs whole decode 40.4-54.0 dB, 0/24 suspicious seams | 1 | technical proxy only, not MOS |
| S1-05 | Early partial decode TTFA 90-96 ms | 1 | timing only (`codebooks=1`, `first_only`) |
| S1-06 | Early partial decode keeps first-chunk quality | 4 | **limited**: first-chunk SNR 17-32 dB; off by default (D-25) |
| S1-07 | Buffer strategy simulation: minimal 24/24 underruns (0.84 s), adaptive 167 ms pre-roll 0 underruns, moderate 433 ms 0 underruns | 1 | simulation of the device clock over measured arrival times, not a real device |
| S1-08 | T6 (device accepted samples) proto 536-672 ms vs baseline 1048-1157 ms | 1 | real VB-CABLE WASAPI |
| S1-09 | T7 loopback proto 1558 ms vs baseline 2350-2551 ms | 2 | loopback correlation, one run `NOT MEASURED`; not an acoustic start |
| S1-10 | 14 experiment tests OK (13 checks + GPU) | 2 | isolated harness; full product suite not run |
| S1-11 | Cold start: load 7.4-7.8 s, TTFA 1769-1915 ms | 1 | 3 runs, one phrase |
| S1-12 | Full 973-test regression after Stage 1 | 3 | not run in that unit |

### 2.2 Stage 3 (S3)

| ID | Result | Cat | Evidence / limit |
|---|---|---|---|
| S3-01 | Paired A/B TTFA P50 307.19/305.98/315.66 ms vs baseline 985.74/1743.60/3464.94 | 1 | 30 runs per bucket per mode, same model/seed/text/reference |
| S3-02 | TTFA P90 314.25/314.14/330.45; P95 314.62/316.38/335.05 | 1 | same |
| S3-03 | First PCM 328.32/325.76/336.25 ms | 1 | same |
| S3-04 | T6-T5b device delay 17-46 ms | 1 | real VB-CABLE |
| S3-05 | Streaming decode costs 9-12 % generation time (long 3780.5 vs 3467.0 ms) | 1 | measured cost of incremental decode |
| S3-06 | Background load: Prefix +35-45 ms, baseline +160-430 ms | 1 | n=5 per cell, indicative |
| S3-07 | Cold TTFA 317.78 vs 1634.41 ms; model load ~6.1 s both | 1 | 5 cold runs per mode |
| S3-08 | 210 benchmark runs: 0 underrun, 0 dropped, 0 errors | 1 | warm + background |
| S3-09 | Adaptive pre-roll buffers 481/586/598 ms at start (P50) | 1 | real device, above the 167 ms simulation and the ~500 ms estimate |
| S3-10 | Cancellation 8/8 scenarios (ack, compute stop, state release, playback stop, next synthesis) | 1 | one run per scenario, real Zonos; a protocol check, not a distribution |
| S3-11 | Quality pack: SNR 46.74-53.25 dB, 0/12 seams, duration ratio 1.0, trailing silence never cut | 1 | technical proxies |
| S3-12 | ASR round-trip WER stream-vs-full 0.0 on 12/12 | 1 | proxy; one ASR model; not MOS |
| S3-13 | Perceptual quality of the stream | 3 | **INCONCLUSIVE** human gate (see S31-13) |
| S3-14 | 30-min soak: 518 runs, 0 underrun, 0 dropped, 25/25 injected errors recovered, VRAM drift 0 | 1 | one soak; not a universal guarantee |
| S3-15 | Attribution of the +106.5 MB RAM growth | 3 | measured but unexplained; not excluded as a host-side leak |
| S3-16 | CUDA release 2290.3 MB (2299.4 → 9.1) | 1 | measured |
| S3-17 | Fault run: explicit `BufferOverflow` + recovery; underrun accounting by deterministic unit test | 2 | 3-min run, no device clock; fault phases not all exercised in the 30-min soak |
| S3-18 | 17 new Stage 3 tests OK | 2 | isolated harness |
| S3-19 | Acoustic T7 probe registered a signal | 3 | no signal; T7 `UNVERIFIED`, never estimated from T6 |
| S3-20a | Product suite on base: 1186 OK, 1 skip (run 2 of 3) | 1 | one clean run |
| S3-20b | Product suite is deterministically green | 4 | **refuted**: 2 of 3 runs ended with the pre-existing `0xC0000005` |

### 2.3 Stage 3.1 (S31)

| ID | Result | Cat | Evidence / limit |
|---|---|---|---|
| S31-01 | Acoustic route validated: chirp 0.947-0.969 at 4 levels, known 250 ms measured 246.4 ms, null 0.62-0.71, clock residual p95 1.0-1.8 ms | 2 | instrument validated by its own tests; not an E2E proof |
| S31-02 | T7 P50 Prefix 1448.64/1397.88/1479.24 ms vs baseline 2321.12/3032.65/4848.57 | 1 | Station Max speaker → fifine mic route only; 166/180 warm detected |
| S31-03 | T7 P90 Prefix 1605.29/1605.29/1772.85; baseline 2589.45/3387.80/5166.49 | 1 | same route |
| S31-04 | T7 cold Prefix 1533.83 vs baseline 2877.54 ms | 1 | 10/10 cold detected |
| S31-05 | Acoustic leg T7-T6 ~0.96-1.06 s (P50) | 1 | derived per run from measured T7 and T6 |
| S31-06 | T7 targets P50 ≤ 500 / P90 ≤ 700 / ~1 s | 4 | **NOT MET** on this route (>1 s in every bucket) |
| S31-07a | T7 on the owner's headset | 3 | route acoustically silent; `UNVERIFIED` |
| S31-07b | The Nari headset is audible to an available microphone | 4 | **refuted on this machine**: every microphone captured nothing (peak 0.00-0.04) |
| S31-08 | Detection 166/180 warm (Prefix 84/90, baseline 82/90), 10/10 cold; 14 failures kept | 1 | instrument limit; T6 never substituted |
| S31-09 | Underruns in T7 runs 92/90 warm (post-onset cancel path), 0 dropped | 1 | reported, not hidden |
| S31-10 | 9 acoustic unit tests OK (synthetic ground truth) | 2 | harness tests |
| S31-11 | Human gate session complete and intact: 12/12 pairs, hashes verified | 1 | one listener, one session, conditions unrecorded |
| S31-12 | Preferences Prefix 2, Baseline 0, ties 10; exact sign test two-sided p = 0.5 (one-sided 0.25); 1/120 criterion scores | 1 | recorded facts of the session |
| S31-13 | Prefix has a proven perceptual advantage | 3 | **INCONCLUSIVE**: 2 decided pairs, 10 ties, one listener, p = 0.5; ties are not equality |
| S31-14 | The preference result generalises to other listeners/voices/languages | 3 | single listener, single pack |
| S31-15 | End-to-end PTT → audible output in the production path | 3 | never measured; ASR/MT/scheduler/route not included |

### 2.4 Cross-cutting (X)

| ID | Result | Cat | Evidence / limit |
|---|---|---|---|
| X-01 | "500 ms TTS latency with current Zonos is unreachable" (E9) | 4 | **limited/reinterpreted**: TTFA ~300 ms now passes 500 ms; audible start does not (T7 1.4-1.5 s). E9 was derived before prefix existed. |
| X-02 | The playback route is ~267 ms (G8) | 4 | **not reproduced** in the Stage 1/3.1 configurations (0.8-1.6 s there, ~1.0 s in 3.1); conflict documented, not reconciled |
| X-03 | Ten ties prove perceptual equality | 4 | **not supported**: a tie is absence of a decision; p = 0.5 with n = 2 has no power |
| X-04 | Prefix is production-ready | 3 | not proven; gate explicitly sets `production_integration_supported = false` |
| X-05 | The `0xC0000005` crash is caused by the prefix prototype | 4 | **refuted**: reproduces on the unmodified base; the suite never imports the experiment |
| X-06 | Incremental streaming decode is free | 4 | **limited**: +9-12 % generation time (S3-05) |
| X-07 | Absolute numbers generalise to other hardware, voices or languages | 3 | one machine, one GPU, one reference voice |

---

## 3. Portability map

Definitions used:

- **Portable** - the algorithm/principle can be implemented independently of
  Zonos inside Auraloom's own engine or generator.
- **Zonos-bound** - depends on Zonos LM/codec internals or the HF port; it can
  live in a Zonos adapter but must not leak into the engine contract.
- **Needs another architecture** - cannot be delivered by porting the
  prototype; needs an engine, product or hardware redesign.
- **May affect quality** - must pass a quality gate before being enabled.
- **Needs a separate benchmark** - existing evidence cannot decide it.

### 3.1 Portable to Auraloom's own engine

| Principle | Evidence | Why portable |
|---|---|---|
| Row-driven incremental generation with a hold-back window and chunk ramp | S1-01, Stage 1 §D.1 | It is a scheduling policy over any autoregressive generator: generate ahead, emit behind a safety window, ramp the first chunks. The ramp constants are per-model parameters, not Zonos facts. |
| Stateful incremental decode (each frame decoded exactly once, conv/OLA/resampler state kept) | S1-04, S3-11, Stage 1 §D.1 | Any streaming vocoder needs the same state ownership; the prototype proves the pattern works and measured its seams. |
| Frame-aligned chunk boundaries + `finish()`/`flush()` with a cap | Stage 1 §D.1, S3-11 | Boundary rule is generic: chunks at hop multiples, last partial via flush cap. |
| Adaptive pre-roll from measured inter-fragment gaps (1.5 x P90, clamped), watermarks, explicit underrun accounting | S1-07, S3-09, Stage 3 §7 | Buffer policy, not model code. Parameters must be re-derived per engine/device. |
| Cancellation contract: token checked at defined checkpoints, ack separate from compute stop, in-flight unit accounted, residual PCM reported, state released, next synthesis verified | S3-10 | The contract is the reusable part; the 9.4-24.1 ms granularity is not. |
| T0-T9 timeline, TTFA = T3-T2, T6 ≠ T7, per-run CSV, bucket-separated percentiles | S1-02, S3-01, S31-02 | Metric definitions are fully model-independent and already match the engine review. |
| Soak/fault harness: periodic cancels, decoder re-init, slow/fast sink, bounded-buffer pressure, injected decode errors with recovery, final CUDA release | S3-14, S3-17 | Test design transfers; results do not. |
| Quality proxy suite: SNR vs whole decode of the same rows, seam detector, duration ratio, trailing-silence check, ASR round-trip | S3-11, S3-12 | Objective regression checks that any generator can run; never a substitute for listening. |
| Experiment isolation: env switch, no production import, own temp dir, no weights in repo | Stage 1 §I.13, S3 tests | Required for any future harness (see I-06 in the experiment plan). |
| Two-process boundary: GUI never imports torch; heavy stack stays in the engine | Auraloom architecture | Already the product rule; prefix work must obey it. |

### 3.2 Zonos-bound

| Item | Why it does not transfer |
|---|---|
| `HFISTFTStream` over the HF port's `_ISTFTHead`, `_ConvNeXt`, `_MossStage`, `_Quantizer` | Tied to Zonos codec layers, hop size, conv histories and KV window (`context_frames`). Each model needs its own stateful codec implementation. |
| `PrefixDecoder` / `IstftHeadStream` / `ResamplerStream` from upstream `77a3baf` | MIT code, but per-model: shear/undelay mapping, `n_codebooks + 1` countdown, EOS/EOA handling, 15-frame (= 1 s) cap. |
| First sound after 9 shear rows + 1 generated frame; first chunk 2940 samples = 66.7 ms | Zonos LM/codec geometry. |
| Early partial-frame decode semantics (`-1` residual codes = quantiser dropout) | Zonos RVQ behaviour; its quality trade-off is Zonos-specific. |
| All absolute numbers: TTFA ~306-316 ms, T7 1.4-1.5 s, SNR 46-53 dB, VRAM ~2.3 GB, RTF, load ~6.1 s | One machine, one GPU, one reference voice, one revision. Guarantees none of them. |
| Reference/conditioning rows of the Zonos prompt | Zonos speaker conditioning format. |

Rule: these may live inside a Zonos adapter, but no field of the engine
contract may be named after them.

### 3.3 Needs another architecture

| Gap | Why porting cannot close it |
|---|---|
| Audible-start target (T7 ≤ 500/700 ms, ~1 s) | The acoustic leg (T7-T6) alone is ~1.0 s on the only audible output - the model's leading near-silence (0.27-1.53 s) plus the wireless speaker render, air and microphone - and T7 P50 is 1.4-1.5 s. Needs a wired low-latency output and/or a model with less leading silence - not a decoder port. |
| Prefix inside the production path | Requires scheduler, buffer, single playback owner, ack/credit and cancel-before-switch (Stage 3 review M3-M6). The current IPC/playback architecture cannot deliver cancellation to synthesis reliably; the prototype only proves the isolated loop. |
| Credit-based backpressure | Needs the playback-owner ack (D-26) wired end to end; the contract exists, the production loop does not use it for synthesis credit yet. |
| Early partial decode in the product | Needs a first-chunk quality policy and a listening decision; today it is a Zonos-specific experimental mode, off by default (D-25). |
| Cross-model generator streaming | A new engine needs a model-agnostic capability contract (`incremental`, `streaming_decode`, `cancel_granularity`, `finish_flush`), not a Zonos-shaped adapter. See §4. |
| Human quality validation | Needs a multi-listener, criterion-complete study; one listener cannot test equivalence or advantage. |

### 3.4 May affect quality (quality gates required)

| Item | Current evidence | Required gate |
|---|---|---|
| Incremental decode vs whole decode | SNR 40-54 dB, 0 seams (technical) | Human A/B with filled criteria; SNR never sufficient |
| Early partial decode (first chunk) | SNR 17-32 dB | Separate first-chunk ABX; default off |
| Chunk ramp / hold-back boundaries | 0/24 suspicious seams | Listen for seams on more phrases/voices |
| Streaming decode CPU/GPU cost (+9-12 %) | Measured | Check pacing/underrun on the production scheduler |
| Adaptive pre-roll (481-598 ms) | Measured | Trade-off start latency vs underrun on real traces |
| Trailing-silence cap at `finish()` | Never cut in 12 phrases | Sentence-ending check on more endings |
| Leading near-silence of the model (0.27-1.53 s) | Estimated from corpus WAVs | Per-run measurement; affects perceived responsiveness, not just the route |

### 3.5 Needs a separate benchmark

| Question | Why existing evidence cannot answer it |
|---|---|
| Perceptual quality (advantage/equivalence/inferiority) | Human gate `INCONCLUSIVE`; 2 decided pairs, 1/120 scales |
| T7 on the production route (VB-CABLE → game → headset) | Never measured; headset acoustically silent here |
| T7 on a wired low-latency output | Not available on this machine |
| 60-min soak / RAM budget | Only one 30-min soak; +106.5 MB unattributed |
| Other voices, languages, GPUs, power modes | One voice, one machine |
| Scheduler/buffer behaviour in the production path | Prototype consumer is experimental, not `auraloom_stream` |
| Prefix behind a different generator's codec | Each codec needs its own stateful decoder and seam check |
| End-to-end PTT → audible latency | ASR, MT, scheduler and route are outside the prototype |

---

## 4. Proposed adapter interface (for `I-01`/`I-02`/`I-03`)

This is a *proposal* to Stream B and the coordinator, not a contract. B owns
`I-01`..`I-03`; C never edits them. The full request is in
`REPORTS/PROPOSAL_prefix_backend_attachment.md`. Summary:

```text
# I-01 BackendCapabilities (proposed additions)
incremental: bool                 # can emit PCM before the end of text
streaming_decode: bool            # stateful decoder, each frame decoded once
first_chunk_policy: enum          # full_codebooks | early_partial_allowed
hold_back_ramp: tuple[int, ...]   # e.g. (1,2,4,8,15) - parameter, not constant
cancel_granularity: enum          # row | frame | decode_unit
finish_flush: bool                # final partial chunk via finish()/flush()
metrics_marks: tuple[str, ...]     # marks the backend produces: T2,T3,T4,T8
suspend_resume: bool              # false for the Zonos prototype
```

```text
# Adapter (an implementation of I-01, never a second contract)
class PrefixStreamAdapter(TTSBackend):
    capabilities() -> BackendCapabilities
    load() / warmup() / unload()                  # existing lifecycle
    open(request: StreamRequest) -> Handle
    stream(handle, token: CancelToken) -> Iterator[ChunkEvent]
    finish(handle) -> FinalChunkEvent
    flush(handle, reason)
    cancel(handle, reason) -> CancelReceipt
    metrics(handle) -> StreamMetrics
    close(handle)
```

Proposed event fields, mapped onto `I-02`/`I-03`:

| Event | Fields (minimum) |
|---|---|
| `chunk` | `request_id, attempt, seq, pcm, sample_rate, frame_index, is_first, is_final, t_marks{t2,t3,t4}, duration_ms` |
| `stream_end` | `request_id, outcome (completed/cancelled/failed/partial_failed), reason, first_chunk_ms, synth_ms, audio_ms, residual_pcm_ms` |
| `cancel_receipt` | `request_id, acked_ts, compute_stopped_ts, rows_after_ack, decodes_after_ack, residual_pcm_ms, discarded_samples, state_released, vram_freed_mb, next_synth_ok` |
| `stream_metrics` | `request_id, ttfa_ms, first_pcm_ms, generation_ms, chunk_count, max_gap_ms, audio_ms, underruns, dropped` |

State ownership (must be explicit before any implementation):

| State | Owner |
|---|---|
| LM KV/GDN cache, row cursor, sampling RNG | adapter |
| Decoder conv history, iSTFT OLA/env buffers, resampler state, frame counter, finishing state | adapter |
| Request registry, attempt/epoch, priorities, queue | engine (`auraloom_stream`) |
| PCM buffer, pre-roll, watermarks, credit | engine buffer |
| Playback stream, `played_ms`, ack | playback owner |
| Reference embedding cache | engine conditioning cache |

Rules the adapter must keep (all measured on the prototype): chunk boundaries
are frame-aligned; cancel is checked before generation, between rows, before
and after decode, during PCM hand-off and after playback start; no row is
delivered after ack; residual PCM is counted, never hidden; a decode error is
either recovered by flush + `partial_failed` or ends the request with a reason;
the adapter never owns playback and never infers `played_ms` from pushes.

Backpressure: the adapter steps only while
`credit = target_buffer - buffered_ms - in_flight` is positive, using the
`buffered` ack; without ack it enforces its own bounded in-flight cap (the
existing 30 s-per-sink order of magnitude, D-32). Error taxonomy:
`CANCELLED`, `MODEL_ERROR`, `DECODE_ERROR` (recoverable), `STATE_ERROR`
(decoder reinit), `TIMEOUT`, `RESOURCE_ERROR`.

Why this shape: it puts the prefix behind the existing backend interface
instead of beside it (Stage 3 review M-06), keeps one control plane, and lets
D's `FakeTTSBackend` model incremental output without new protocol.

---

## 5. What the evidence cannot answer

1. Whether Prefix sounds better, equal or worse - **INCONCLUSIVE**, and never
   to be quoted as a win. The only admissible statement is: on this pack and
   listener, two explicit preferences went to Prefix, none to Baseline, ten
   pairs were ties, sign test p = 0.5.
2. Whether the audible-start targets are reachable with the current output
   route - measured as not met on the Station Max route.
3. Whether the full product suite passes with the prefix integrated - never
   run; the base itself crashes intermittently (`0xC0000005`).
4. Whether the +106.5 MB RAM growth is a leak.
5. Whether any of this holds for another voice, language, GPU or listener.

## 6. Recommendations

1. Keep the human gate `INCONCLUSIVE`; do not integrate Prefix into
   production on quality grounds.
2. Take the *portable principles* (§3.1) into the engine design now; keep the
   *Zonos-bound* items inside a Zonos adapter (§3.2).
3. Do not chase T7 with the current wireless route; an owner decision on a
   wired low-latency output is required.
4. Run the comparative plan (`PREFIX_COMPARATIVE_EXPERIMENT_PLAN.md`) before
   any status change.
5. Request the `I-01` capability additions through the coordinator
   (`PROPOSAL_prefix_backend_attachment.md`), never by editing B's documents.

# TTS CANCELLATION ARCHITECTURE PROPOSAL - 2026-12-11

Record of the current Zonos cancellation bound and a technical proposal for
faster cancellation at clause granularity. **Documentation only**: this
document changes no production behaviour, no audio path, no queue and no IPC.

| Field | Value |
|---|---|
| Date | 2026-12-11 |
| Status | **PROPOSAL - DOCUMENTATION ONLY**; nothing implemented, nothing enabled |
| Branch (verified at write time) | `asr-memory-attribution-2026-12-11` @ `89c5bbe` |
| `main` | `9fc19e4` - untouched, no push, no merge |
| Scope | Measure-and-propose: the current bound is recorded from the latest streaming validation; the options below are analysed, not built |
| Primary evidence | `REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md` §8; `REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md` §8; `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` §8; `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`; `REPORTS/STREAMING_ENGINE_CONTRACTS.md` §2.3; `REPORTS/WAVE2_CANCELLATION_SPEC.md`; `REPORTS/WAVE2_I01_CAPABILITIES_SPEC.md` |
| Code inspected (read-only) | `tools/tts_backends.py` (`_split_tts_chunks`, `Zonos3Backend.stream`); pinned HF snapshot `Zyphra/ZONOS3-Mini-hf @ e39d30df560125d9c434acd5cb0e83e4c2d64e0d` (`modeling_zonos3.py`) |
| Canonical state | Unchanged by this document. `ROADMAP.md` remains the only strategic plan; decisions land in `DECISIONS.md` only when the owner takes them |

---

## 1. Purpose

The latest streaming validation proved that a cancellation request sent in the
middle of Zonos synthesis is honoured **only at the next clause/chunk
boundary**. That is not a bug in the cancellation bookkeeping - it is a
property of the installed Zonos backend, which runs `model.generate()` for a
whole clause and cannot be interrupted inside it. This document:

1. records the measured bound with its sources and limitations (§3);
2. separates what was measured from what is inferred (§4);
3. analyses five families of options - earlier clause boundaries, shorter
   clauses, a per-LM-step token check, an abandonable worker, and accepting
   the bound - with mechanism, expected improvement, quality risk,
   implementation cost and an objective measurement for each (§5-§6);
4. proposes measurable acceptance criteria (§8) and states the recommendation
   (§7).

No synthesis-quality trade is proposed as acceptable without a listening gate.

---

## 2. Evidence vocabulary

| Label | Meaning |
|---|---|
| `MEASURED` | A run produced the number; the source is named. |
| `CODE-INSPECTED` | Read directly in the pinned source; no run needed. |
| `DERIVED` | A conclusion from measured/code facts, with the reasoning shown. |
| `HYPOTHESIS` | Plausible but **not** measured; must be tested before being relied on. |
| `PROPOSED` | A design option, not implemented. |
| `UNVERIFIED` | No evidence either way. |

A hypothesis never becomes an acceptance criterion by being repeated.

---

## 3. Current cancellation limit

### 3.1 Where cancellation happens today

Production path (`tools/tts_backends.py`, `CODE-INSPECTED`):

```
stream(text):
  _split_tts_chunks(text)        # first clause <= 8 words, later clauses <= 14 words
  for clause in clauses:
      model.generate(clause)    # HF port e39d30df: LM rows + whole decode, one take
      resample 44.1 -> 24 kHz
      trim lead silence, 8 ms edge ramps
      yield 0.5 s slices        # cancellation can only be observed between slices
```

- `_split_tts_chunks` cuts at sentence enders `[.!?…]`; the first chunk is
  capped at `TTS_FIRST_CHUNK_WORDS = 8`; longer sentences are cut at
  `[,;:]` and wrapped at `TTS_CHUNK_MAX_WORDS = 14` words.
- `Zonos3Backend.stream()` calls `self.model.generate(...)` once per clause,
  decodes the whole clause, and only then yields 0.5 s slices. A consumer can
  stop pulling between slices, and the caller can stop between clauses; the
  running `generate()` call is not observed.
- The HF port's `generate()` has **no callback and no stopping criterion**
  (`CODE-INSPECTED`, `modeling_zonos3.py` lines 1423-1569). `generate_rows()`
  is a plain `while True` loop (lines 1334-1365). `max_new_frames` is a hard
  generation budget, not a cancel hook: stopping it early truncates the take
  instead of ending it cleanly.

### 3.2 Measured bound (`MEASURED`)

Source: `REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md` §8 - six probes,
alternating OUTGOING/INCOMING, during a 60-minute real-model run. All six
landed while the `model.generate` gauge was active.

| Direction | quiesce s | discarded queued | chunks after cancel | other direction processed |
|---|---|---|---|---|
| OUTGOING | 2.89 | 32 | 0 | 0 |
| INCOMING | 2.02 | 32 | 0 | 0 |
| OUTGOING | 1.27 | 32 | 0 | 0 |
| INCOMING | 0.50 | 32 | 0 | 0 |
| OUTGOING | 1.31 | 32 | 0 | 0 |
| INCOMING | 8.84 | 32 | 0 | 1 |

- **6/6 cancellations produced no subsequent chunks**; all six quiesced with
  `active 0` and `queue 0`.
- Quiesce range **0.50-8.84 s**, median **1.67 s** (the median is derived from
  the six values: sorted 0.50, 1.27, 1.31, 2.02, 2.89, 8.84 -> (1.31+2.02)/2).
  Mean 2.81 s. This is a six-sample protocol check, **not** a percentile
  distribution.
- `model.generate` was active in every probe (gauge), so the wait is the
  remaining generation of the current clause (`DERIVED` from the gauge, the
  clause loop and the absence of an in-loop hook).
- The shared TTS lock means the other direction can be blocked while the
  cancelled generation finishes; in the longest probe it processed one item.
  That is the serialized one-model stack (SR-10), not shared state.

### 3.3 Related measurements that bound the interpretation

| Fact | Value | Status | Source |
|---|---|---|---|
| Mid-TTS cancel probe C: token set after the first chunk, request still completed 7 chunks | Clause generation is not interruptible; the remaining 0.5 s slices of the already-generated clause were delivered in a burst faster than the 20 ms observer | `MEASURED` | `STREAMING_ENGINE_REAL_MODELS_2026-12-11.md` §8 |
| Isolated prefix loop with token checked **between LM rows**: 8/8 scenarios cancelled, ack -> compute stop | 9.41-24.17 ms in 4 scenarios (one in-flight decode counted), 0.01-0.03 ms at row boundaries; 0 rows delivered after ack; VRAM delta 0.0 MB | `MEASURED` (research experiment, not production) | `STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` §8 |
| LM step cost | ~30 ms per row | `MEASURED` (Stage 1 prototype) | `STAGE_1_ZONOS_PREFIX_STREAMING.md` §H.4 |
| Zonos model load | ~6.1 s P50 cold; 6.0-28.9 s cache-dependent | `MEASURED` | Stage 3 §6.3; Stage 1 §B |
| Contract for cancel during generation | Checkpoint observes it, no chunk after, one terminal event | `FROZEN CONTRACT` | `WAVE2_CANCELLATION_SPEC.md` §3; `STREAMING_ENGINE_CONTRACTS.md` B-1/B-2 |

The probe-C result and the six-probe result are not contradictory: both show
that generation is not interruptible; probe C additionally shows that slices
already produced may still be delivered if the consumer keeps pulling, while
the memory-attribution probes discarded 32 queued segments each and delivered
no chunk after the cancel. Delivery policy and generation bound are separate
measurements and are not conflated here.

### 3.4 What the bound is not

- It is not a buffer or scheduler defect: the queue is discarded and no late
  chunk is delivered in the six probes.
- It is not the audio already in the device buffer: that tail (<= one block)
  plays out and is not recalled.
- It is not a percentile: n = 6, one run, one machine, one voice, GPU shared
  with other applications.

---

## 4. Facts, hypotheses, proposals

| # | Statement | Label |
|---|---|---|
| F1 | Cancellation mid-Zonos-generation quiesces only after the current clause; 0.50-8.84 s, median 1.67 s, n = 6 | `MEASURED` |
| F2 | `model.generate()` is active throughout the quiesce; the HF port exposes no callback or stopping criterion | `MEASURED` + `CODE-INSPECTED` |
| F3 | 6/6 probes delivered no chunk after cancel; 32 queued segments discarded each | `MEASURED` |
| F4 | The production clause cap is 14 words (first clause 8), so the residual is bounded by one clause | `CODE-INSPECTED` |
| F5 | A row-driven loop with a per-row token check cancelled 8/8 in research with 9.41-24.17 ms residual compute | `MEASURED` (research) |
| F6 | The Zonos model is loaded for ~6.1 s P50 (cold), so a process-level abandon costs more than the median bound | `MEASURED` |
| H1 | Quiesce is approximately proportional to the remaining words/frames of the clause | `HYPOTHESIS` |
| H2 | Halving the clause cap roughly halves the median and worst quiesce | `HYPOTHESIS` - the 8.84 s probe's clause length is unknown |
| H3 | A production per-row check brings P95 quiesce to <= 100 ms and max <= 250 ms | `HYPOTHESIS` (anchored on F5 + one row ~30 ms) |
| H4 | A parity-exact row loop produces bit-identical audio for non-cancelled requests | `HYPOTHESIS` - testable by code/PCM equality |
| H5 | An abandonable worker without concurrent generation does not reduce time-to-next-audio, only the acknowledgement | `HYPOTHESIS` (gate is still held) |
| P1 | Clause policy can be shortened or cut earlier | `PROPOSED` |
| P2 | The cancel token can be checked between LM rows | `PROPOSED` |
| P3 | Generation can run in an abandonable worker | `PROPOSED` |
| P4 | Accept the bound and instrument it | `PROPOSED` |

---

## 5. Options

Each option is scored on the same five fields. "Expected improvement" is
stated with its basis - never as a promise.

### 5.1 Option 1 - Clause policy (earlier boundaries / shorter clauses)

**Variants**

- **1a Earlier boundaries**: keep the 14-word cap but prefer cuts at commas,
  conjunctions and breath groups even when a sentence is short; optionally
  shorten the first-clause cap (8 -> 5-6 words). The first clause is already
  capped, so this mostly affects the tail of long sentences.
- **1b Shorter clauses**: lower `TTS_CHUNK_MAX_WORDS` (14 -> 7-10) or
  `ChunkPolicy.max_clause_words` (default 8; `fast` is 6). Every clause becomes
  a smaller cancellation unit.
- **1c Request-class policy**: short clauses for live requests only, long
  clauses for replay, where latency does not matter.

**Mechanism.** Residual generation is bounded by one clause; a shorter clause
is a shorter worst case.

**Expected improvement.** `HYPOTHESIS` H2: roughly proportional to the cap -
e.g. 14 -> 7 words would halve the residual (median ~0.8 s, worst ~4.4 s if the
8.84 s probe was a maximal clause - unknown). No gain on the first clause
beyond the existing 8-word cap. Must be measured, not assumed.

**Risk to synthesis quality.** The highest of the options. The current policy
exists because each independent Zonos generation resets prosody: the
`_split_tts_chunks` docstring records that extra boundaries on long phrases
produced a "foreign" voice. More clauses also mean more trim/ramp seams and
more per-clause overhead. This is a documented engineering rationale, not a
completed perceptual study - but it is a real risk, and only blind listening
can settle it.

**Implementation cost.** S: policy change, unit tests, the same probe harness,
a listening pack.

**Objective measurement.** The §8 probe protocol with >= 30 probes; per-clause
generation-duration distribution; seam metrics (SNR vs whole decode, suspicious
seams); ASR round-trip WER; owner blind A/B; underrun count.

---

### 5.2 Option 2 - Check the cancel token between LM steps

**Variants**

- **2a Row-driven loop, parity-exact, no prefix decoder**: reimplement the
  port's `generate_rows` loop in the backend (as the Stage 1/3 experiments did
  in `hf_prefix.generate_rows_iter`), check the token every row, keep the
  existing whole decode. Delivered audio must be identical to `generate()` for
  the same seed.
- **2b Prefix-streaming loop** (Stage 1/3 research): same row loop plus the
  stateful streaming decoder, so audio is delivered while generating. Cancel
  measured at 9.41-24.17 ms.
- **2c Model-side hook**: add a callback/stopping criterion to the pinned
  remote code. **Not available** in `e39d30df`; editing the snapshot is a
  dependency change with licence/provenance implications, not a local fix.
- **2d Cheap partial**: pass the token into `stream()` and check it after
  `generate()` returns but before the whole decode. Saves only the decode of a
  clause already cancelled.

**Mechanism.** The token is observed at row granularity inside the loop that
currently cannot be reached; one LM row is the cancellation unit.

**Expected improvement.** 2a/2b: `MEASURED` precedent in the isolated loop
(9.41-24.17 ms residual compute, 8/8). Conservative production target
`HYPOTHESIS` H3: P95 <= 100 ms, max <= 250 ms (one row ~30 ms + one in-flight
decode <= 24.17 ms + scheduling/serialization jitter). 2d: `HYPOTHESIS` - the
decode share only (Stage 3 measured streaming decode at ~9-12 % of generation;
whole decode is not separately measured here), so a small fraction of the
bound.

**Risk to synthesis quality.**
- 2a: **none by construction if parity is exact** - same sampler, same seed,
  same rows, same `take_codes`/`decode_codes`. The real risk is a parity bug or
  divergence from the pinned revision, mitigated by exact row/PCM equality
  tests across the corpus and the full suite. Cancelled requests lose only a
  partial clause that would have been discarded anyway.
- 2b: the streaming decode's own quality risk - SNR 40-54 dB, 0 suspicious
  seams, but the Stage 1 human gate is `INCONCLUSIVE`; production integration
  is not allowed before it passes.
- 2c: not allowed without a dependency decision.
- 2d: none.

**Implementation cost.** 2a M (loop port, parity tests, measurement); 2b L
(blocked by the Stage 1 gate and Stage 3 absorption); 2c not recommended;
2d S (token plumbing, part of the M2 cancellation wiring).

**Objective measurement.** Exact row and PCM equality for a fixed corpus
(>= 12 phrases x RU/ES x short/medium/long, 2 seeds); the §8 cancel-latency
distribution; zero rows/chunks after cancel; one terminal event; quality pack
(SNR, WER, blind A/B for 2b).

---

### 5.3 Option 3 - Abandonable generation worker

**Variants**

- **3a Discard-result worker**: generation continues in a worker; cancel
  returns to the caller immediately and the result is discarded; the model
  gate stays held until generation ends.
- **3b Concurrent abandon/start**: release the gate and start a new generation
  while the old one still runs - two `generate()` calls on one model.
- **3c Process kill**: terminate the engine worker and reload.

**Mechanism.** Decouple the cancel acknowledgement from generation completion
(3a), or overlap generations (3b), or reset the process (3c).

**Expected improvement.**
- 3a: `HYPOTHESIS` H5 - UI acknowledgement becomes immediate, but
  time-to-next-audio is unchanged because the one-model gate is still held.
  It does not change the measured bound.
- 3b: could overlap, but `thread_safe=False` for every backend today, the
  contract forbids concurrent synthesis, and KV-cache memory would spike.
  `UNVERIFIED` and unsafe to assume.
- 3c: `DERIVED` from F6 - reload ~6.1 s P50 is worse than the 1.67 s median
  bound; it only beats the 8.84 s worst case if reload is fast, and costs VRAM
  churn and a cold first phrase.

**Risk to synthesis quality.** 3a: none to delivered audio if the result is
discarded, but thread/gate lifecycle bugs can corrupt the next request. 3b:
CUDA memory pressure, nondeterminism, possible model-state corruption. 3c:
none to audio, but a cold model and a dropped session.

**Implementation cost.** 3a M; 3b L (research only); 3c S but rejected.

**Objective measurement.** Cancel-to-ack, cancel-to-next-first-chunk,
VRAM/threads/queue bounds, zero late chunks, one terminal event, no stuck
workers.

---

### 5.4 Option 4 - Accept the current bound and instrument it

**Mechanism.** Keep cooperative cancellation; add `cancel_latency_ms`
(cancel request -> generation stop), `wasted_ms` (synthesized but never
played) and `rows/chunks_after_cancel` to stream metrics (P-07 in the
contracts), document the bound as a contract target, and surface a
"stopping" state in the UI.

**Expected improvement.** None in latency. It makes the bound visible,
prevents silent regressions, and gives every other option a baseline.

**Risk to synthesis quality.** None.

**Implementation cost.** XS.

**Objective measurement.** The metric is present in 100 % of cancelled
requests and matches the gauge over >= 30 probes.

---

## 6. Comparison

| Option | Expected quiesce after change | Basis | Quality risk | Cost | Gate |
|---|---|---|---|---|---|
| 1a earlier boundaries | small reduction | `HYPOTHESIS` | medium (prosody, seams) | S | blind listening |
| 1b shorter clauses | ~proportional reduction (e.g. halved at 7 words) | `HYPOTHESIS` H2 | **high** (documented prosody reset) | S | blind listening |
| 1c class-specific | same as 1b for live only | `HYPOTHESIS` | medium | S | blind listening |
| 2a row loop, parity | P95 <= 100 ms, max <= 250 ms (target) | `MEASURED` precedent 9.4-24.2 ms + `HYPOTHESIS` H3 | **low** if parity exact | M | owner approval + parity proof |
| 2b prefix loop | same as 2a, plus TTFA ~300 ms | `MEASURED` research | medium (stream decode; human gate) | L | Stage 1 human gate |
| 2c model hook | same as 2a | - | - | - | dependency change - rejected |
| 2d token before decode | small fraction | `HYPOTHESIS` | none | S | M2 wiring |
| 3a discard worker | ack immediate; audio latency unchanged | `HYPOTHESIS` H5 | low-medium (lifecycle) | M | - |
| 3b concurrent | unknown | `UNVERIFIED` | **high** | L | thread-safety proof |
| 3c process kill | ~6.1 s reload | `MEASURED` load | low to audio | S | rejected |
| 4 accept + instrument | unchanged | `MEASURED` | none | XS | - |

Ranking for latency with no quality sacrifice: **2a > 2b > 2d > 1a/1c > 1b >
3a > 4 > 3c > 3b** (3b last because it is unproven and unsafe).

---

## 7. Recommendation

1. **Record now (no code change): Option 4** - the bound above plus the
   `cancel_latency_ms` / `wasted_ms` metrics, so the baseline cannot silently
   regress. This document is that record.
2. **Best near-term technical option: 2a** (row-driven loop with a per-row
   token check, exact parity, unchanged decode). It attacks the actual bound
   by two orders of magnitude on the measured precedent, does not change
   delivered audio if parity holds, and does not depend on the prefix decoder's
   human gate. It requires owner approval, parity tests and the full suite.
3. **Strategic option: 2b** after the Stage 1 human gate passes and Stage 3
   absorption lands; it also improves TTFA (~300 ms measured in research), but
   it is blocked until then and must not be integrated beside the existing
   interface.
4. **Clause policy (1a-1c)** only if blind listening shows no perceptual
   regression; it is the cheapest to try and the most likely to trade quality.
   It is not a substitute for 2a.
5. **Abandonable worker (3a)** only as a UI-responsiveness complement, never
   as the latency fix; **3b rejected** until thread safety is proven; **3c
   rejected** as slower than the median bound.
6. **2d** can ride along with the M2 cancellation wiring at almost no cost.

---

## 8. Acceptance criteria (measurable)

A variant is accepted only if **all** applicable criteria below pass. Numbers
are targets for the proposal; the baseline is the measured bound.

### 8.1 Cancellation latency and correctness

| ID | Criterion | Target | Method |
|---|---|---|---|
| AC-1 | No chunk after cancel | 0 in **100 %** of probes | consumer/gauge counters; >= 30 probes, both directions |
| AC-2 | No LM row delivered after cancel (2a/2b) | 0 in 100 % | row counter vs token timestamp |
| AC-3 | Quiesce after cancel, 2a/2b | **P95 <= 100 ms, max <= 250 ms** | cancel request ts -> `zonos_generate_active == 0` and row counter frozen |
| AC-4 | Quiesce after cancel, clause policy 1a-1c | P95 reduced **>= 40 %** vs the same probe mix (absolute target after measurement) | same harness |
| AC-5 | Cancel acknowledgement, 3a | P95 <= 50 ms | app-side timestamp |
| AC-6 | Time to next request's first chunk | not worse than baseline; recorded always | T3 of the next request - cancel ts |
| AC-7 | Exactly one terminal event per cancelled request | 100 % | stream_end/incoming_done |
| AC-8 | All probes quiesced (`active 0`, `queue 0`) | 100 % | engine snapshot |

### 8.2 Voice quality unchanged

| ID | Criterion | Target | Method |
|---|---|---|---|
| AC-9 | Code parity (2a) | **exact** row equality for the same seed | >= 12 phrases x RU/ES x short/medium/long, 2 seeds |
| AC-10 | PCM parity (2a) | exact equality on the same decode path | byte compare |
| AC-11 | Stream vs whole decode (2b) | SNR >= 40 dB, 0 suspicious seams | Stage 1/3 seam metrics |
| AC-12 | ASR round-trip | WER not worse than baseline on the same audio | faster-whisper round-trip |
| AC-13 | Human quality | owner blind A/B does not prefer baseline; `INCONCLUSIVE` blocks enabling | existing blind listening protocol |

### 8.3 Stability and cost

| ID | Criterion | Target | Method |
|---|---|---|---|
| AC-14 | Full test suite | green (baseline 1513 OK, 1 skip) | `python -m unittest discover -s tests -q` |
| AC-15 | Underruns in the benchmark | 0 | existing harness |
| AC-16 | VRAM warm span | <= 256 MB | torch allocator |
| AC-17 | Threads / stuck workers | stable / none | soak |
| AC-18 | Host-memory slope | not worse than the recorded +1.88 MB/min ASR-attributed baseline | 60-min soak with the same attribution method |

### 8.4 Baseline for comparison (measured now)

| Metric | Baseline (n = 6) |
|---|---|
| Quiesce P50 | 1.67 s |
| Quiesce min / max | 0.50 / 8.84 s |
| Chunks after cancel | 0 / 6 probes |
| Queued segments discarded per probe | 32 |
| Next-request first chunk | not recorded in this run - to be captured by AC-6 |

---

## 9. Risks and open questions

1. **The 8.84 s outlier is unexplained** (n = 1). It could be a maximal clause,
   GPU contention with the ASR stage, or a scheduler hold. A repeat run with
   per-clause timing is needed before any cap change is justified by it.
2. **Six probes are not a distribution.** Every target above must be
   re-measured with >= 30 probes.
3. **U-07 stays open**: the contract does not establish that a backend
   generator can be suspended mid-clause and resumed with state equality.
   Option 2a does not suspend - it stops and discards - so it does not depend
   on U-07.
4. **`thread_safe=False` today** and one model in memory (SR-10): option 3b is
   a research question, not a plan.
5. **Reimplementing the HF port's loop** ties the backend to the pinned
   revision `e39d30df`; on any model upgrade, parity must be re-proven (exact
   code equality) before the loop is trusted.
6. **Shared TTS lock**: a cancelled outgoing generation can delay incoming
   synthesis; the bound is per direction but the lock is global. Any
   scheduler-level mitigation must not create a second control plane.
7. **Human listening remains the gate** for any option that changes audio
   (1a-1c, 2b); 2a is exempt only because it must be bit-identical.
8. **The pre-existing `0xC0000005` full-suite crash** can interrupt any
   validation run; it is a known separate issue and is not caused by this
   work.

---

## 10. What stays UNVERIFIED

- The clause length and GPU state behind the 8.84 s probe.
- The quiesce distribution over a larger sample.
- The per-row cost in the production backend (only the research loop measured it).
- That a production row loop can be parity-exact on the whole corpus.
- The perceptual effect of shorter clauses.
- Concurrency behaviour of two generations on one model.
- The Stage 1 human quality gate (still `INCONCLUSIVE`).

---

## 11. References

| Document | What it supplies |
|---|---|
| `REPORTS/STREAMING_MEMORY_ATTRIBUTION_2026-12-11.md` §8 | The six-probe bound, 32 discarded segments, 0 chunks after cancel |
| `REPORTS/STREAMING_ENGINE_REAL_MODELS_2026-12-11.md` §8, §10 | Probe C (7 chunks after token), clause not interruptible, B-1/B-2 proposal |
| `REPORTS/STAGE_3_ZONOS_PREFIX_PROTOTYPE_RESEARCH.md` §8 | 8/8 real cancellation in the isolated row loop, 9.41-24.17 ms |
| `REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md` §B, §H | Baseline clause path, ~30 ms LM step, TTFA |
| `REPORTS/STREAMING_ENGINE_CONTRACTS.md` §2.3, §6 M-04/M-08 | B-1/B-2 invariants, no preemption mid-clause, P-07 `wasted_ms` |
| `REPORTS/WAVE2_CANCELLATION_SPEC.md` | Token semantics, cancel during generation |
| `REPORTS/WAVE2_I01_CAPABILITIES_SPEC.md` | `cancel_granularity`, `suspend_resume`, safe defaults |
| `Documentation/ROADMAP.md` Stage 3 | Where this proposal sits in the plan |
| `tools/tts_backends.py` | `_split_tts_chunks`, `Zonos3Backend.stream` |
| HF snapshot `Zyphra/ZONOS3-Mini-hf @ e39d30df`, `modeling_zonos3.py` | `generate_rows` loop (no hook), `generate()` signature, `max_new_frames` |

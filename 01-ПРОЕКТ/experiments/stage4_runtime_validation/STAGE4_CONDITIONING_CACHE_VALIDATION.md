# STAGE4_CONDITIONING_CACHE_VALIDATION

Stage 4 validation of the conditioning cache against the real ZONOS3-Mini
backend. Contract source: `auraloom_stream/core/conditioning.py` (Wave 2,
`bf4ac2f`). Cache implementation under test:
`tests/fakes/conditioning_cache.InMemoryConditioningCache` (the Wave 2
contract double - the production cache is still NOT delivered, see
`WAVE2_CONDITIONING_CACHE_SPEC.md`).

- Branch: `integration/stage4-runtime-validation-2026-12-10`
- Base: `bf4ac2f3f71b74b65bbf4bddab4538aacb20be55`
- Run: `python experiments/stage4_runtime_validation/stage4_conditioning.py`
  (Zonos research interpreter, Python 3.12.14, torch 2.9.1+cu128)
- Raw artifact: `B:\Auraloom-Stage4-Runtime-2026-12-10\raw\conditioning.json`

## 1. What the real Zonos conditioning actually is

The adapter (`experiments/stage4_runtime_validation/zonos3_stream_backend.py`)
prepares voice conditioning from the reference clip with the upstream MECT
speaker encoder (`zonos3.models.speaker_cloning`, codec
`mect`, 192-d embedding).

| Fact | Value | Status |
|---|---|---|
| Embedding dimension | 192 | MEASURED |
| Artifact payload bytes | 768 (192 × float32) | MEASURED |
| Same reference prepared twice | identical embedding (bitwise) | MEASURED |
| Different reference voice | different embedding (cosine 0.9977 between the two test refs) | MEASURED |
| Reference seconds used | 10,0 (cap 10 s for this run) | MEASURED |
| First prepare | 3 861,85 ms (speaker encoder lazily loaded) | MEASURED |

The artifact is derived from the reference **audio only**. Text never enters
it. That is a property of this checkpoint's conditioning, not an assumption:
`plan_prompt` resolves the speaker before the text rows are built, and the
payload the adapter caches is exactly the encoder output.

## 2. Is text part of conditioning identity?

`ConditioningKey` (Wave 2) contains `text_hash`. Measured with the real
artifact:

| Key pair | Equal? |
|---|---|
| reference, no text vs reference with phrase 1 | **No** (`text_hash` differs) |
| phrase 1 vs phrase 2 on the same reference | **No** |

Consequence: two identical voice artifacts for different phrases get two
different cache entries. For Zonos this is a false split - the cached object
does not depend on text.

**Finding (recorded, not a contract edit):** voice conditioning must be keyed
without text (`ReferenceInput.text = None` in this adapter), while
text-dependent state (prompt rows, KV cache) must not be mixed into the same
cache at all. B's contract is frozen; the recommended change for the
coordinator is a split (voice conditioning key without text vs per-request
generation state), which is additive because `text_hash` already defaults to
empty. No public contract was changed in Stage 4.

## 3. Required scenarios

| Scenario | Result | Evidence |
|---|---|---|
| Same conditioning on different phrases | PASS - second call hit, same artifact object, identical embedding | `conditioning.json` |
| Different reference voice | PASS - separate entry, different embedding | same |
| Different model revision | PASS - key differs | key tuple test |
| Different schema | PASS - key differs | key tuple test |
| Concurrent requests (6 threads) | PASS - 1 real prepare, 6 results, 1 unique artifact, 0 errors | same |
| Single-flight | PASS - waiters shared the leader's artifact | same |
| Release once | PASS - double `release()` calls `release_fn` once | same |
| Eviction (budget 1 entry) | PASS - old entry released, new one alive | same |
| Unload / reload | PASS - invalidate + reload; the CPU artifact survives and is reusable | same |
| Error during conditioning | PASS - `InvalidAudio`, no half entry, next call recovers | same |
| Profile switch during active generation | PASS - old request ends `RequestCancelled`, thread joined, new voice used, 0 old chunks in the new stream | same |
| Resource release after cancel | PASS - cancel counted, artifact still valid, next stream works | same |

## 4. CUDA memory domain

Conditioning runs on the GPU and the prepared artifact is a CPU tensor. One
prepare measured on the real GPU:

| Metric | Before | After | Delta |
|---|---|---|---|
| torch allocated | 2 309,4 MB | 2 309,4 MB | **0,0 MB** |
| torch reserved | 2 418,0 MB | 2 664,0 MB | **+246,0 MB** |
| driver used (nvidia-smi) | sampled | sampled | see `gpu_memory.json` |

The reserved pool grew and is kept by torch; the allocated delta is zero.
Neither number is a driver return - a later `empty_cache()` is required and is
measured in `STAGE4_GPU_MEMORY_REPORT.md`. A 512 MiB cache budget is **not
approved**: the measured payload is 768 B per entry and the domain of any
future budget must be stated explicitly.

## 5. Limits

- Production `VoiceConditioningCache` is still NOT implemented; this validates
  the contract and the real artifact semantics with the Wave 2 double.
- The `survives_reload` claim is not advertised (`conditioning_lifecycle` is
  `cached`; the adapter declares `per_request` default semantics). U-06 stays
  open: the artifact is a CPU value that survives trivially, but backend
  internal state across reload was not proven.
- One reference voice pair, one machine; cosine similarity between two
  different refs is not voice-quality evidence.

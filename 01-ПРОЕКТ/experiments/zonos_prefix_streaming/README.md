# Zonos prefix streaming (Stage 1 research)

Research-only prototype: the upstream ZONOS3-Mini prefix decoder
(`Zyphra/ZONOS3-Mini` @ `77a3baf`, MIT) ported onto the installed HF port
(`Zyphra/ZONOS3-Mini-hf` @ `e39d30df…`, Apache-2.0). **Nothing here is imported
by the product.**

Full write-up: `../../Documentation/REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md`.

- `hf_prefix.py` — row-driven LM loop, `HFISTFTStream`, `PrefixStreamSession`.
- `stream_fallback.py` — self-contained upstream `PrefixDecoder`/iSTFT stream
  fallbacks (MIT attribution) used when the `zonos3` package is not importable.
- `bench_baseline.py` — baseline of the production HF path (warm/cold).
- `proto_prefix.py` — the streaming prototype, SNR/seam checks, WAV output.
- `buffering.py`, `summary.py` — buffer strategies and metric tables.
- `playback_check.py` — real T6/T7 on the VB-CABLE route with loopback.
- `tests/test_prefix_streaming.py` — 14 tests (13 required checks + GPU).

Disable switch: `AURALOOM_ZONOS_PREFIX_EXPERIMENT=0`.

Outputs go to `out/` (not committed).

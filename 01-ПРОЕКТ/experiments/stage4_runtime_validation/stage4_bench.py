"""Stage 4 comparative latency benchmark: baseline / streaming / prefix.

Identical input for every mode (same phrase, reference voice, seed and
sampling parameters); modes alternate across repetitions; one shared real
ZONOS3-Mini instance (adapters run sequentially). Cold starts are measured
separately after an unload/reload.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage4_runtime_validation/stage4_bench.py --runs 5

Artifacts (CSV, JSON, WAV, blind pack) are written under
``B:\\Auraloom-Stage4-Runtime-2026-12-10``.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import time

import numpy as np

from stage4_runtime_validation import stage4_common as S

MODES = ("prefix", "streaming", "baseline")


def _seed(phrase_id: str, rep: int) -> int:
    digest = hashlib.blake2b(f"{phrase_id}:{rep}".encode(), digest_size=4).digest()
    return int.from_bytes(digest, "little") & 0x7FFFFFFF


def run_one(backend, phrase: dict, rep: int) -> dict:
    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams

    token = CancelToken()
    params = SynthParams.from_dict({"seed": _seed(phrase["id"], rep)})
    marks: dict = {"t0": time.perf_counter()}
    chunks = []
    error = ""
    try:
        marks["t2"] = time.perf_counter()
        for chunk in backend.stream(phrase["text"], phrase["lang"], params, token):
            if not chunks:
                marks["t3"] = time.perf_counter()
                marks["first_frames"] = chunk.frames
            chunks.append(chunk)
            marks["t8"] = time.perf_counter()
    except Exception as exc:  # noqa: BLE001 - recorded, never hidden
        error = f"{type(exc).__name__}: {str(exc)[:200]}"
    marks["t9"] = time.perf_counter()
    audio = (np.concatenate([c.pcm for c in chunks])
             if chunks else np.zeros(0, np.float32))
    row = {
        "phrase_id": phrase["id"], "lang": phrase["lang"],
        "bucket": phrase["bucket"], "mode": backend.mode, "rep": rep,
        "seed": _seed(phrase["id"], rep),
        "ttfa_ms": (round((marks["t3"] - marks["t2"]) * 1000, 2)
                    if "t3" in marks else None),
        "generation_ms": round((marks["t8"] - marks["t2"]) * 1000, 2)
        if "t8" in marks else None,
        "total_ms": round((marks["t9"] - marks["t2"]) * 1000, 2),
        "chunks": len(chunks),
        "first_chunk_frames": marks.get("first_frames"),
        "audio_s": round(float(audio.size) / S_NATIVE_SR, 3),
        "rtf": (round((marks["t9"] - marks["t2"]) /
                      max(1e-6, audio.size / S_NATIVE_SR), 3)
                if audio.size else None),
        "error": error,
    }
    return row, audio


S_NATIVE_SR = 44_100


def summarize(rows: list[dict]) -> dict:
    out: dict = {}
    for mode in MODES:
        mode_rows = [r for r in rows if r["mode"] == mode]
        ok = [r for r in mode_rows if not r["error"]]
        entry = {
            "runs": len(mode_rows), "errors": len(mode_rows) - len(ok),
            "ttfa_ms": S.summary(r["ttfa_ms"] for r in ok if r["ttfa_ms"] is not None),
            "generation_ms": S.summary(r["generation_ms"] for r in ok if r["generation_ms"]),
            "total_ms": S.summary(r["total_ms"] for r in ok),
            "rtf": S.summary(r["rtf"] for r in ok if r["rtf"] is not None),
            "audio_s": S.summary(r["audio_s"] for r in ok),
        }
        for bucket in ("short", "medium", "long"):
            bucket_rows = [r for r in ok if r["bucket"] == bucket]
            entry[bucket] = {
                "n": len(bucket_rows),
                "ttfa_ms": S.summary(r["ttfa_ms"] for r in bucket_rows
                                     if r["ttfa_ms"] is not None),
                "total_ms": S.summary(r["total_ms"] for r in bucket_rows),
            }
        out[mode] = entry
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5, help="warm runs per phrase per mode")
    ap.add_argument("--cold", type=int, default=3, help="cold starts (0 disables)")
    ap.add_argument("--modes", default="prefix,streaming,baseline")
    ap.add_argument("--smoke", action="store_true", help="2 phrases, 1 run, no cold")
    ap.add_argument("--out-tag", default="bench")
    args = ap.parse_args()
    S.setup_env()
    modes = tuple(m.strip() for m in args.modes.split(",") if m.strip())
    global MODES
    MODES = modes
    phrases = S.corpus()
    if args.smoke:
        phrases, args.runs, args.cold = phrases[:2], 1, 0
    os.makedirs(S.RAW_DIR, exist_ok=True)
    os.makedirs(S.AUDIO_DIR, exist_ok=True)

    from auraloom_stream.core.conditioning import CacheBudget, MemoryDomain
    _condcache = S.wave2_conditioning_cache()
    InMemoryConditioningCache = _condcache.InMemoryConditioningCache

    shared = S.SharedModel()
    memory: dict = {"before_load": S.memory_snapshot()}
    ref = S.reference_input()
    cache = InMemoryConditioningCache(
        CacheBudget(max_entries=4, max_bytes=64 * 1024 * 1024,
                    domain=MemoryDomain.HOST_RAM))
    adapters = {}
    t_all = time.perf_counter()
    for mode in modes:
        adapters[mode] = S.make_backend(shared, mode)
    memory["after_load"] = S.memory_snapshot()

    # Conditioning is prepared once through the contract cache (text-free key).
    artifact, hit = cache.get_or_prepare(adapters[modes[0]], ref)
    memory["after_conditioning"] = S.memory_snapshot()
    for mode, backend in adapters.items():
        backend.load(artifact)
    warm_mode = "prefix" if "prefix" in adapters else modes[0]
    t_warm = time.perf_counter()
    warm_ok = adapters[warm_mode].warmup("ru")
    warmup_ms = round((time.perf_counter() - t_warm) * 1000, 2)
    memory["after_warmup"] = S.memory_snapshot()
    S.reset_peak()

    rows: list[dict] = []
    saved = 0
    t0 = time.perf_counter()
    try:
        for phrase in phrases:
            for rep in range(args.runs):
                order = list(modes)
                # Alternate the mode order across repetitions against drift.
                shift = rep % len(order)
                order = order[shift:] + order[:shift]
                for mode in order:
                    row, audio = run_one(adapters[mode], phrase, rep)
                    rows.append(row)
                    if (not row["error"] and saved < 6 and rep == 0
                            and audio.size):
                        name = f"{args.out_tag}_{phrase['id']}_{mode}.wav"
                        import soundfile as sf
                        sf.write(os.path.join(S.AUDIO_DIR, name), audio,
                                 S_NATIVE_SR)
                        saved += 1
                    if row["error"]:
                        print(f"ERROR {phrase['id']} {mode} rep{rep}: {row['error']}")
            if len(rows) % 30 < len(modes):
                print(f"progress {len(rows)} runs "
                      f"({time.perf_counter() - t0:.0f}s)", flush=True)
    finally:
        memory["after_runs"] = S.memory_snapshot()

    warm_summary = summarize(rows)
    fields = list(rows[0].keys()) if rows else []
    csv_path = os.path.join(S.RAW_DIR, f"{args.out_tag}_runs.csv")
    if os.path.exists(csv_path):
        os.remove(csv_path)
    for row in rows:
        S.append_csv(csv_path, row, fields)

    cold: list[dict] = []
    if args.cold:
        phrase = phrases[0]
        for i in range(args.cold):
            for mode in modes:
                adapters[mode].unload()
            shared.lm, shared.assets = None, None
            S.reset_peak()
            shared.ensure()
            mem = S.memory_snapshot()
            for mode in modes:
                adapters[mode] = S.make_backend(shared, mode)
                adapters[mode].load(artifact)
            for mode in modes:
                row, _ = run_one(adapters[mode], phrase, 1000 + i)
                row.update({"cold_index": i, "load_ms": round(shared.load_ms, 1),
                            "driver_used_mb": mem.get("driver_used_mb")})
                cold.append(row)
            print(f"cold {i + 1}/{args.cold} done", flush=True)
        memory["after_cold"] = S.memory_snapshot()

    artifact_size = int(artifact.size_bytes)
    summary = {
        "corpus": {"phrases": len(phrases),
                   "buckets": S.bucket_counts(phrases),
                   "source": "frozen Stage 1 set + Stage 3 corpus, deduped, topped up",
                   "composition": [{"id": p["id"], "lang": p["lang"],
                                    "bucket": p["bucket"]} for p in phrases]},
        "settings": {"runs": args.runs, "cold": args.cold, "modes": list(modes),
                     "modes_note": "order alternates per repetition; one shared "
                                   "real ZONOS3-Mini; identical seed/params",
                     "model": "Zyphra/ZONOS3-Mini",
                     "model_revision": S.MODEL_REVISION,
                     "reference": ref.path,
                     "reference_signature": list(ref.signature),
                     "conditioning_artifact_bytes": artifact_size},
        "timing": {"load_ms": round(shared.load_ms, 1),
                   "warmup_ms": warmup_ms, "warmup_ok": warm_ok,
                   "bench_wall_s": round(time.perf_counter() - t_all, 1)},
        "memory": memory,
        "warm": warm_summary,
        "cold": {mode: {
            "runs": len([r for r in cold if r["mode"] == mode]),
            "ttfa_ms": S.summary(r["ttfa_ms"] for r in cold
                                 if r["mode"] == mode and r["ttfa_ms"] is not None),
            "total_ms": S.summary(r["total_ms"] for r in cold if r["mode"] == mode),
            "load_ms": S.summary(r["load_ms"] for r in cold if r["mode"] == mode),
        } for mode in modes},
    }
    summary_path = os.path.join(S.RAW_DIR, f"{args.out_tag}_summary.json")
    S.write_json(summary_path, summary)
    print(json.dumps({"warm": {m: {"ttfa": warm_summary[m]["ttfa_ms"],
                                  "total": warm_summary[m]["total_ms"]}
                              for m in modes},
                      "wall_s": round(time.perf_counter() - t_all, 1)},
                     ensure_ascii=False, indent=2))
    print(f"summary: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Stage 1 baseline: the production HF Zonos path (tools/tts_backends.Zonos3Backend).

Measures the real TTS->playback-boundary path with monotonic clocks and the
Stage 1 timestamp contract (T0..T9, see stage1_common.Timestamps):

  T0 text ready | T1 prep done | T2 generation start | T3 first fragment |
  T4 first fragment ready | T5 handed to the playback consumer |
  T8 generation complete | T9 consumer finished (derived, real-time clock)

T6/T7 (device accepted / audible) are measured only with --playback (real
device + loopback); otherwise they stay NOT MEASURED.

Modes:
  warm  one process: load + warmup + N repeats (default 20 short / 20 medium / 10 long RU + ES check)
  cold  one process: load + warmup + ONE synthesis, exit (run it 3 times from the parent)

Run with the engine python (product environment). Example:
  $env:TEMP/TMP = B:\\Auraloom-BuildWork\\tmp
  python bench_baseline.py --mode warm --out out/baseline_warm.csv
"""

from __future__ import annotations

import argparse
import os
import statistics as st
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools"))

import stage1_common as S  # noqa: E402


def load_backend(lang_list=("ru", "es")):
    from tts_backends import Zonos3Backend
    backend = Zonos3Backend()
    t_load0 = time.perf_counter()
    backend.load(S.REF_WAV)
    load_ms = int((time.perf_counter() - t_load0) * 1000)
    warm = {}
    for lang in lang_list:
        t0 = time.perf_counter()
        ok = backend.warmup(lang)
        warm[lang] = {"ok": bool(ok), "ms": int((time.perf_counter() - t0) * 1000),
                      "error": backend.warmup_error}
    return backend, load_ms, warm


def run_once(backend, ph: dict, consumer=None) -> dict:
    ts = S.Timestamps()
    text, lang = ph["text"], ph["lang"]
    sizes, chunk_ts = [], []
    ts.t0 = time.perf_counter()  # complete text for TTS
    ts.t1 = time.perf_counter()  # text prep inside the backend is trivial
    gen = backend.stream(text, lang, {})
    ts.t2 = time.perf_counter()  # generation starts on the first next()
    pcm_parts = []
    try:
        while True:
            t_before = time.perf_counter()
            part = next(gen)
            t_after = time.perf_counter()
            if ts.t3 is None:
                ts.t3 = t_after   # first audio fragment out of the backend
                ts.t4 = t_after   # already decoded/prepared (48k numpy)
            sizes.append(int(len(part)))
            chunk_ts.append(t_after)
            pcm_parts.append(part)
            if consumer is not None:
                t_push = consumer.push(part)
                if ts.t5 is None:
                    ts.t5 = t_push
            _ = t_before
    except StopIteration:
        pass
    ts.t8 = time.perf_counter()
    pcm = np.concatenate(pcm_parts) if pcm_parts else np.zeros(0, np.float32)
    gaps = [(chunk_ts[i] - chunk_ts[i - 1]) * 1000 for i in range(1, len(chunk_ts))]
    audio_s = len(pcm) / float(S.SAMPLE_RATE)
    if consumer is not None:
        consumer.finish()
        ts.t9 = consumer.last_play_ts
        if ts.t9 is None and ts.t5 is not None:
            ts.t9 = ts.t5 + audio_s
    m = ts.metrics()
    m.update({
        "phrase_id": ph["id"], "lang": lang, "bucket": ph["bucket"], "words": ph["words"],
        "audio_s": round(audio_s, 3),
        "n_chunks": len(sizes),
        "chunk_sizes": sizes,
        "chunk_p50_ms": round(1000 * st.median(sizes) / S.SAMPLE_RATE, 1) if sizes else None,
        "inter_chunk_p50_ms": round(st.median(gaps), 1) if gaps else None,
        "inter_chunk_max_ms": round(max(gaps), 1) if gaps else None,
        "rtf": round((ts.t8 - ts.t2) / audio_s, 3) if audio_s else None,
        "peak": round(float(np.abs(pcm).max()), 4) if pcm.size else 0.0,
        "vram": S.vram_stats(), "ram_mb": S.ram_mb(),
    })
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=("warm", "cold"), default="warm")
    ap.add_argument("--out", default=os.path.join(S.OUT_DIR, "baseline.csv"))
    ap.add_argument("--reps-short", type=int, default=20)
    ap.add_argument("--reps-medium", type=int, default=20)
    ap.add_argument("--reps-long", type=int, default=10)
    ap.add_argument("--reps-es", type=int, default=6)
    ap.add_argument("--playback", action="store_true",
                    help="also open a real output device and measure T6/T7")
    args = ap.parse_args()

    os.makedirs(S.OUT_DIR, exist_ok=True)
    backend, load_ms, warm = load_backend()
    print(f"loaded: load_ms={load_ms} warmup={warm}", flush=True)

    import torch
    torch.cuda.reset_peak_memory_stats()
    sampler = S.GpuSampler(0.25)
    sampler.start()

    if args.mode == "cold":
        ph = S.phrase("ru_m1")
        row = run_once(backend, ph)
        row.update({"mode": "cold", "load_ms": load_ms, "warmup": warm,
                    "vram": S.vram_stats(), "ram_mb": S.ram_mb()})
        sampler.stop.set()
        row.update(sampler.summary())
        S.write_json(os.path.join(S.OUT_DIR, "baseline_cold.json"), row)
        print("cold", {k: row.get(k) for k in
                       ("ttfa_ms", "first_chunk_ready_ms", "generation_ms", "audio_s", "rtf",
                        "load_ms")}, flush=True)
        return 0

    consumer = None
    if args.playback:
        import sounddevice as sd
        devs = [d for d in sd.query_devices() if "CABLE Input" in d["name"]
                and d["max_output_channels"] > 0]
        if not devs:
            print("no CABLE Input device; T6/T7 NOT MEASURED", flush=True)
        else:
            consumer = S.TestPlaybackConsumer(S.SAMPLE_RATE, realtime=True,
                                              device=devs[0]["index"])
            consumer.start()

    plan = []
    for bucket, reps in (("short", args.reps_short), ("medium", args.reps_medium),
                         ("long", args.reps_long)):
        pool = [p for p in S.PHRASES if p["bucket"] == bucket and p["lang"] == "ru"]
        plan += [pool[i % len(pool)] for i in range(reps)]
    es_pool = [p for p in S.PHRASES if p["lang"] == "es"]
    plan += [es_pool[i % len(es_pool)] for i in range(args.reps_es)]

    fields = ["mode", "phrase_id", "lang", "bucket", "words", "audio_s", "n_chunks",
              "chunk_sizes", "chunk_p50_ms", "inter_chunk_p50_ms", "inter_chunk_max_ms",
              "rtf", "peak", "ttfa_ms", "first_chunk_ready_ms", "queue_delay_ms",
              "playback_start_ms", "generation_ms", "e2e_playback_start_ms",
              "text_prep_ms", "device_accept_ms", "playback_complete_ms",
              "load_ms", "ram_mb", "gpu_util_mean", "gpu_util_max", "gpu_mem_used_max_mb",
              "vram_allocated_mb", "vram_reserved_mb", "vram_peak_allocated_mb",
              "vram_peak_reserved_mb", "error"]
    rows = []
    for ph in plan:
        s = S.GpuSampler(0.25)
        s.start()
        try:
            row = run_once(backend, ph, consumer)
            err = ""
        except Exception as exc:  # noqa: BLE001
            row, err = {"phrase_id": ph["id"], "lang": ph["lang"],
                        "bucket": ph["bucket"], "words": ph["words"]}, f"{type(exc).__name__}: {exc}"
            print("ERROR", err, flush=True)
        s.stop.set()
        row.update({"mode": "warm", "load_ms": load_ms if not rows else "",
                    "vram": S.vram_stats(), "error": err, **s.summary()})
        vram = row.pop("vram", {})
        row.update(vram)
        rows.append(row)
        S.append_csv(args.out, row, fields)
        print(f"{row.get('phrase_id')} {row.get('bucket')} ttfa={row.get('ttfa_ms')} "
              f"gen={row.get('generation_ms')} audio={row.get('audio_s')} "
              f"rtf={row.get('rtf')} {err}", flush=True)

    summary = {}
    for bucket in ("short", "medium", "long", "es"):
        sel = [r for r in rows if (r["bucket"] == bucket) and not r.get("error")
               and (bucket != "es" or r["lang"] == "es")]
        if bucket == "es":
            sel = [r for r in rows if r["lang"] == "es" and not r.get("error")]
        if not sel:
            continue
        summary[bucket] = {
            k: S.summary([r[k] for r in sel if r.get(k) is not None])
            for k in ("ttfa_ms", "first_chunk_ready_ms", "generation_ms", "audio_s",
                      "rtf", "inter_chunk_p50_ms", "inter_chunk_max_ms", "n_chunks")
        }
    summary["environment"] = {
        "torch": torch.__version__, "cuda": torch.version.cuda,
        "gpu": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "",
        "python": sys.version.split()[0], "load_ms": load_ms, "warmup": warm,
        "reps": {"short": args.reps_short, "medium": args.reps_medium,
                 "long": args.reps_long, "es": args.reps_es},
    }
    S.write_json(os.path.join(S.OUT_DIR, "baseline_summary.json"), summary)
    print("SUMMARY", {b: summary.get(b, {}).get("ttfa_ms") for b in ("short", "medium", "long", "es")},
          flush=True)
    sampler.stop.set()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

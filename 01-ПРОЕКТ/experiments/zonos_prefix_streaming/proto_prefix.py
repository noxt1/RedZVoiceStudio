"""Stage 1 prototype: prefix streaming on the installed HF port.

Loads the pinned HF snapshot through the production backend (same voice
conditioning), builds the prompt with the port's own ``build_prompt``, drives
the LM rows one at a time, feeds them into a ported stateful codec stream
(upstream ``PrefixDecoder`` + ``HFISTFTStream``) and hands each ready PCM
fragment to a separate playback consumer. It never waits for the whole phrase
before the first fragment.

Quality check: the streamed PCM is compared with the port's whole decode of
the same generated codes (RMS/SNR), and the whole-take ``generate()`` waveform
is kept for listening.

Usage (engine python, pinned snapshot, no downloads):
  python proto_prefix.py --reps 3 --out out/proto.csv
"""

from __future__ import annotations

import argparse
import os
import sys
import time

import numpy as np
import torch

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools"))

import stage1_common as S  # noqa: E402
from hf_prefix import (HFISTFTStream, PrefixDecoder, PrefixStreamSession,  # noqa: E402
                       UPSTREAM_AVAILABLE, experiment_enabled, make_sampling,
                       model_module, stream_settings)


def load_backend():
    from tts_backends import Zonos3Backend
    backend = Zonos3Backend()
    t0 = time.perf_counter()
    backend.load(S.REF_WAV)
    load_ms = int((time.perf_counter() - t0) * 1000)
    warm = {}
    for lang in ("ru", "es"):
        t1 = time.perf_counter()
        warm[lang] = {"ok": bool(backend.warmup(lang)),
                      "ms": int((time.perf_counter() - t1) * 1000),
                      "error": backend.warmup_error}
    return backend, load_ms, warm


def build_prompt(model, backend, ph: dict, seed: int):
    lang = model._language(ph["lang"])
    normalized = model.normalize_text(ph["text"], lang, True)
    g = model.config.generation
    # generate() always resolves condition ids (unknown buckets when the
    # request carries none) and prepends one row per condition.
    condition_ids = model._condition_ids(None, None)
    cond, twin, silence = model.build_prompt(
        normalized,
        speaker_embedding=backend._emb,
        condition_ids=condition_ids,
        silence_prefill_frames=int(g["silence_prefill_frames"]),
        speaker_cfg=False,
    )
    return cond, twin, silence, normalized


def run_proto(backend, ph: dict, seed: int, *, settings, codebooks=None,
              first_only=False, consumer=None) -> dict:
    """One streamed take; returns metrics, PCM and the generated rows."""
    model = backend.model
    ts = S.Timestamps()
    ts.t0 = time.perf_counter()
    cond, twin, silence, normalized = build_prompt(model, backend, ph, seed)
    ts.t1 = time.perf_counter()
    session = PrefixStreamSession(
        model, cond, twin, sampling=make_sampling(model, {}), seed=seed,
        prefill_rows=silence, settings=settings, codebooks=codebooks,
        first_only=first_only)
    parts, frag_meta = [], []
    ts.t2 = time.perf_counter()
    gen = session.run()
    while True:
        try:
            pcm, meta = next(gen)
        except StopIteration:
            break
        t_after = time.perf_counter()
        parts.append(pcm)
        if consumer is not None:
            t_push = consumer.push(pcm)
            if ts.t5 is None:
                ts.t5 = t_push
    ts.t8 = time.perf_counter()
    for i, ft in enumerate(session.fragment_times):
        frag_meta.append({"t_row_ms": round((ft["t_row"] - ts.t2) * 1000, 2),
                          "t_pcm_ms": round((ft["t_pcm"] - ts.t2) * 1000, 2),
                          "samples": ft["samples"], "row": ft["row"],
                          "eos": ft["eos"]})
        if i == 0:
            ts.t3, ts.t4 = ft["t_row"], ft["t_pcm"]
    ts.t8 = time.perf_counter()
    pcm = np.concatenate(parts) if parts else np.zeros(0, np.float32)
    audio_s = len(pcm) / float(S.ZONOS_NATIVE_SR)
    if consumer is not None:
        consumer.finish()
        ts.t9 = consumer.last_play_ts
        if ts.t9 is None and ts.t5 is not None:
            ts.t9 = ts.t5 + audio_s
    gaps = [(frag_meta[i]["t_pcm_ms"] - frag_meta[i - 1]["t_pcm_ms"])
            for i in range(1, len(frag_meta))]
    m = ts.metrics()
    m.update({
        "phrase_id": ph["id"], "lang": ph["lang"], "bucket": ph["bucket"], "words": ph["words"],
        "seed": seed, "audio_s": round(audio_s, 3), "n_fragments": len(frag_meta),
        "fragment_ms_p50": round(float(np.median([f["samples"] for f in frag_meta])) / S.ZONOS_NATIVE_SR * 1000, 1) if frag_meta else None,
        "prefill_frames": len(silence),
        "inter_frag_p50_ms": round(float(np.median(gaps)), 1) if gaps else None,
        "inter_frag_max_ms": round(max(gaps), 1) if gaps else None,
        "first_frag_samples": frag_meta[0]["samples"] if frag_meta else 0,
        "rows": session.rows_seen,
        "rtf": round((ts.t8 - ts.t2) / audio_s, 3) if audio_s else None,
        "peak": round(float(np.abs(pcm).max()), 4) if pcm.size else 0.0,
        "codebooks": codebooks, "first_only": bool(first_only),
        "chunk_frames": settings.chunk, "first_chunk_frames": settings.first_chunk,
        "hold_back_frames": settings.hold_back,
        "upstream_package": bool(UPSTREAM_AVAILABLE),
        "vram": S.vram_stats(), "ram_mb": S.ram_mb(),
        "fragments": frag_meta,
    })
    return {"metrics": m, "pcm": pcm, "rows": None, "eos": None,
            "normalized": normalized, "session": session, "parts": parts}


def whole_decode(backend, ph: dict, seed: int, settings) -> dict:
    """Whole-take reference with the SAME row loop, decoded by the port's codec."""
    model = backend.model
    cond, twin, silence, _ = build_prompt(model, backend, ph, seed)
    session = PrefixStreamSession(
        model, cond, twin, sampling=make_sampling(model, {}), seed=seed,
        prefill_rows=silence, settings=settings)
    rows, eos = [], None
    for row, eos_frame, finished in _rows(session):
        rows.append(row)
        if eos_frame is not None:
            eos = eos_frame if eos is None else min(eos, eos_frame)
        if finished:
            break
    take, start = model.take_codes(rows, eos, silence)
    t0 = time.perf_counter()
    pcm = model.decode_codes(take).numpy() if len(take) else np.zeros(0, np.float32)
    return {"pcm": pcm, "rows": rows, "eos": eos, "take": take, "start": start,
            "decode_ms": round((time.perf_counter() - t0) * 1000, 1)}


def _rows(session):
    from hf_prefix import generate_rows_iter
    model = session.model
    for row, eos_frame, finished in generate_rows_iter(
            model, session.cond, session.twin, cfg_scale=session.cfg_scale,
            sampling=session.sampling, seed=session.seed,
            max_new_frames=session.max_new_frames):
        yield row, eos_frame, finished


def seam_metrics(parts: list[np.ndarray], whole_pcm: np.ndarray | None = None) -> dict:
    """Click check at fragment boundaries: the |step| between the last sample
    of one fragment and the first sample of the next, against the signal's
    own adjacent-sample step distribution."""
    if len(parts) < 2:
        return {"seams": 0}
    joins = [abs(float(b[0]) - float(a[-1])) for a, b in zip(parts, parts[1:]) if len(a) and len(b)]
    joined = np.concatenate(parts)
    inner = np.abs(np.diff(joined.astype(np.float64)))
    p999 = float(np.percentile(inner, 99.9)) if inner.size else 0.0
    return {"seams": len(joins),
            "seam_max_abs": round(max(joins), 5) if joins else None,
            "seam_p50_abs": round(float(np.median(joins)), 6) if joins else None,
            "inner_step_p999": round(p999, 6),
            "seam_suspicious": int(sum(1 for j in joins if j > max(0.02, 10 * p999)))}


def quality(stream_pcm: np.ndarray, whole_pcm: np.ndarray, offset: int = 0) -> dict:
    """SNR of the streamed PCM against the whole decode, aligned past the
    silence prefill (the stream drops those samples, the whole decode keeps
    them as codec left context)."""
    whole_pcm = whole_pcm[offset:]
    n = min(len(stream_pcm), len(whole_pcm))
    if n == 0:
        return {"snr_db": None, "rms_stream": None, "rms_whole": None,
                "samples_stream": len(stream_pcm), "samples_whole": len(whole_pcm)}
    a, b = stream_pcm[:n].astype(np.float64), whole_pcm[:n].astype(np.float64)
    noise = a - b
    snr = 10 * np.log10((np.sum(b ** 2) + 1e-20) / (np.sum(noise ** 2) + 1e-20))
    return {"snr_db": round(float(snr), 2),
            "rms_stream": round(float(np.sqrt(np.mean(a ** 2))), 5),
            "rms_whole": round(float(np.sqrt(np.mean(b ** 2))), 5),
            "max_abs_diff": round(float(np.abs(noise).max()), 5),
            "samples_stream": len(stream_pcm), "samples_whole": len(whole_pcm)}


def verify_against_generate(backend, ph: dict, seed: int, settings) -> dict:
    """The prototype row loop must reproduce the port's own ``generate()`` codes."""
    model = backend.model
    w = whole_decode(backend, ph, seed, settings)
    cond, twin, silence, normalized = build_prompt(model, backend, ph, seed)
    g = model.config.generation
    out = model.generate(
        normalized, language=model._language(ph["lang"]),
        speaker_embedding=backend._emb, seed=seed,
        silence_prefill_frames=int(g["silence_prefill_frames"]),
        temperature=g["temperature"], topk=g["topk"], top_p=g["top_p"], min_p=g["min_p"],
        repetition_penalty=g["repetition_penalty"], repetition_window=g["repetition_window"],
        repetition_codebooks=g["repetition_codebooks"])
    a = w["take"].reshape(-1).tolist()
    b = out.codes.reshape(-1).tolist()
    return {"phrase_id": ph["id"], "seed": seed, "n_take": len(a), "n_generate": len(b),
            "codes_equal": a == b, "eos_take": w["eos"], "eos_generate": None}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--phrases", default="ru_s1,ru_m1,ru_l1,es_m1",
                    help="comma separated ids; empty = all")
    ap.add_argument("--codebooks", type=int, default=None,
                    help="stream_codebooks (default: all; 1 = early partial decode)")
    ap.add_argument("--first-only", action="store_true")
    ap.add_argument("--hold-back", type=int, default=0)
    ap.add_argument("--chunk", type=int, default=15)
    ap.add_argument("--first-chunk", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(S.OUT_DIR, "proto.csv"))
    ap.add_argument("--audio-dir", default=os.path.join(S.OUT_DIR, "audio"))
    ap.add_argument("--check-generate", action="store_true",
                    help="compare the row loop with the port's generate() codes and exit")
    args = ap.parse_args()
    if not experiment_enabled():
        print("AURALOOM_ZONOS_PREFIX_EXPERIMENT=0: experiment disabled, nothing run")
        return 0

    os.makedirs(S.OUT_DIR, exist_ok=True)
    os.makedirs(args.audio_dir, exist_ok=True)
    backend, load_ms, warm = load_backend()
    print(f"loaded: load_ms={load_ms} warmup={warm}", flush=True)
    torch.cuda.reset_peak_memory_stats()
    sampler = S.GpuSampler(0.25)
    sampler.start()
    settings = stream_settings(args.chunk, args.first_chunk, args.hold_back)

    ids = [i for i in args.phrases.split(",") if i] or [p["id"] for p in S.PHRASES]
    fields = ["phrase_id", "lang", "bucket", "words", "seed", "audio_s", "n_fragments",
              "fragment_ms_p50", "inter_frag_p50_ms", "inter_frag_max_ms", "first_frag_samples",
              "rows", "rtf", "peak", "ttfa_ms", "first_chunk_ready_ms", "queue_delay_ms",
              "playback_start_ms", "generation_ms", "e2e_playback_start_ms", "text_prep_ms",
              "device_accept_ms", "playback_complete_ms", "codebooks", "first_only",
              "chunk_frames", "first_chunk_frames", "hold_back_frames", "upstream_package",
              "snr_db", "rms_stream", "rms_whole", "max_abs_diff", "samples_stream",
              "samples_whole", "seams", "seam_max_abs", "seam_p50_abs", "inner_step_p999",
              "seam_suspicious", "whole_decode_ms", "load_ms", "ram_mb", "gpu_util_mean",
              "gpu_util_max", "gpu_mem_used_max_mb", "vram_allocated_mb", "vram_reserved_mb",
              "vram_peak_allocated_mb", "vram_peak_reserved_mb", "fragments_json", "error"]
    import csv
    import json
    import soundfile as sf

    rows_out = []
    for pid in ids:
        ph = S.phrase(pid)
        for rep in range(args.reps):
            seed = 1234 + rep * 7919
            s = S.GpuSampler(0.25)
            s.start()
            try:
                if args.check_generate:
                    chk = verify_against_generate(backend, ph, seed, settings)
                    print("PARITY", chk, flush=True)
                    s.stop.set()
                    continue
                r = run_proto(backend, ph, seed, settings=settings,
                              codebooks=args.codebooks, first_only=args.first_only,
                              consumer=S.QueueSink())
                w = whole_decode(backend, ph, seed, settings)
                offset = max(0, int(r["metrics"].get("prefill_frames", 0))
                             - int(w.get("start") or 0)) * int(backend.model.config.codec["hop"])
                q = quality(r["pcm"], w["pcm"], offset=offset)
                q.update(seam_metrics(r.get("parts") or []))
                err = ""
            except Exception as exc:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                r, w, q, err = {"metrics": {}}, {"decode_ms": None}, {}, f"{type(exc).__name__}: {exc}"
            s.stop.set()
            m = dict(r["metrics"])
            m.pop("fragments", None)
            m.update(q)
            m.update({"whole_decode_ms": w.get("decode_ms"), "error": err,
                      "load_ms": load_ms if not rows_out else "",
                      "fragments_json": json.dumps(r["metrics"].get("fragments", []))[:60000],
                      **s.summary()})
            vram = m.pop("vram", {})
            m.update(vram)
            rows_out.append(m)
            S.append_csv(args.out, m, fields)
            if not err:
                name = f"{pid}_{rep}"
                sf.write(os.path.join(args.audio_dir, name + "_stream.wav"),
                         r["pcm"], S.ZONOS_NATIVE_SR, subtype="PCM_16")
                sf.write(os.path.join(args.audio_dir, name + "_whole.wav"),
                         w["pcm"], S.ZONOS_NATIVE_SR, subtype="PCM_16")
            print(f"{pid} rep={rep} ttfa={m.get('ttfa_ms')} first_ready={m.get('first_chunk_ready_ms')} "
                  f"gen={m.get('generation_ms')} audio={m.get('audio_s')} frags={m.get('n_fragments')} "
                  f"snr={m.get('snr_db')} {err}", flush=True)
    sampler.stop.set()
    print("done", len(rows_out), "runs", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

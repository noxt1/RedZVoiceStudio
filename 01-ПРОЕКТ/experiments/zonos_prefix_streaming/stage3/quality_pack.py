"""Quality comparison pack: streaming vs full synthesis on the same texts.

Research only. For every phrase in the quality set, with the same model,
revision, reference, text and seed:

  * B  prefix stream (incremental decode, full codebooks);
  * A1 whole decode of the SAME generated rows (technical reference for SNR);
  * A2 installed HF full synthesis ``model.generate`` (the listening baseline).

Objective checks (reported, never called quality proof): SNR of B against A1,
seam click detector, duration ratio, trailing silence. Optional ASR
round-trip with the locally cached faster-whisper model (no downloads).

The blind listening pack is written OUTSIDE the repo (B:) with an anonymized
A/B order and a separate key.csv. Human listening is UNVERIFIED until the
owner listens - this script cannot hear.

Usage (engine python):  python stage3/quality_pack.py [--asr/--no-asr]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import numpy as np  # noqa: E402

import stage3_common as S3  # noqa: E402
import streaming_loop as L  # noqa: E402
from proto_prefix import quality, seam_metrics, stream_settings, whole_decode  # noqa: E402

QUALITY_SET = [
    "s3_ru_s1", "s3_ru_m1", "s3_ru_m2", "s3_ru_m3", "s3_ru_m5", "s3_ru_m7",
    "s3_ru_l1", "s3_es_s1", "s3_es_m2", "s3_es_m3", "s3_es_m5", "s3_es_l1",
]


class NullConsumer:
    """Fast sink for quality runs: records hand-offs, no playback clock."""

    def __init__(self):
        self.pushes = []
        self.t5b = None
        self.t6 = None

    def push(self, pcm, cancel=None):
        ts = time.perf_counter()
        self.pushes.append((ts, len(pcm)))
        return ts

    def finish(self, timeout: float = 0.0):
        return None

    def cancel(self, fade_ms: int = 25) -> dict:
        return {"residual_pcm_samples": 0, "residual_pcm_ms": 0.0,
                "playback_stopped": False, "fade_ms": fade_ms}

    def summary(self) -> dict:
        return {"device_measured": False, "pushes": len(self.pushes),
                "push_samples": sum(n for _, n in self.pushes), "underruns": 0,
                "underrun_frames": 0, "dropped_samples": 0, "overflow_events": 0,
                "max_q_samples": 0, "max_q_ms": 0.0, "t5b": None, "t6": None,
                "last_take_ts": None, "start_threshold_ms": None, "error": ""}


def trailing_silence_s(pcm: np.ndarray, sr: int, threshold: float = 1e-3) -> float:
    if not len(pcm):
        return 0.0
    above = np.nonzero(np.abs(pcm) > threshold)[0]
    if not above.size:
        return round(len(pcm) / sr, 3)
    return round((len(pcm) - 1 - int(above[-1])) / sr, 3)


def wer(ref: str, hyp: str) -> float:
    """Word error rate after light normalization (no external dependency)."""
    import re

    def words(s):
        import unicodedata
        s = s.lower().replace("ё", "е")
        s = unicodedata.normalize("NFD", s)
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
        s = re.sub(r"[^\w\s]", " ", s, flags=re.UNICODE)
        return [w for w in s.split() if w]
    a, b = words(ref), words(hyp)
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, wa in enumerate(a, 1):
        cur = [i]
        for j, wb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (wa != wb)))
        prev = cur
    return round(prev[-1] / len(a), 4)


WHISPER_NAME = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"


def whisper_available() -> bool:
    """True when the faster-whisper model is already in the local HF cache."""
    hub = os.path.join(os.path.expanduser("~"), ".cache", "huggingface", "hub")
    base = os.path.join(hub, "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo",
                        "snapshots")
    if not os.path.isdir(base):
        return False
    return any(os.path.exists(os.path.join(base, d, "model.bin"))
               for d in os.listdir(base))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asr", dest="asr", action="store_true", default=True)
    ap.add_argument("--no-asr", dest="asr", action="store_false")
    ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--phrases", default=",".join(QUALITY_SET))
    args = ap.parse_args()
    if not L.experiment_enabled():
        print("AURALOOM_ZONOS_PREFIX_EXPERIMENT=0: experiment disabled, nothing run")
        return 0

    import soundfile as sf

    backend, load_ms, warm = L.load_backend()
    print(f"loaded load_ms={load_ms} warmup={warm}", flush=True)
    run_id = S3.new_run_id("quality")
    pack_dir = S3.run_dir(run_id, "quality_pack")
    ref_dir = os.path.join(pack_dir, "reference")
    os.makedirs(ref_dir, exist_ok=True)
    rng = random.Random(args.seed)
    settings = stream_settings()
    rows, key = [], []
    model = backend.model
    ids = [i for i in args.phrases.split(",") if i]
    for idx, pid in enumerate(ids):
        ph = S3.phrase(pid)
        consumer = NullConsumer()
        r = L.run_stream(backend, ph, args.seed, consumer=consumer,
                         settings=settings, collect_pcm=True,
                         wait_playback=False, run_id=S3.new_run_id("quality-prefix"))
        stream_pcm = r["pcm"]
        w = whole_decode(backend, ph, args.seed, settings)
        g = model.config.generation
        normalized = model.normalize_text(ph["text"], model._language(ph["lang"]), True)
        out = model.generate(
            normalized, language=model._language(ph["lang"]),
            speaker_embedding=backend._emb, seed=args.seed,
            silence_prefill_frames=int(g["silence_prefill_frames"]),
            temperature=g["temperature"], topk=g["topk"], top_p=g["top_p"],
            min_p=g["min_p"], repetition_penalty=g["repetition_penalty"],
            repetition_window=g["repetition_window"],
            repetition_codebooks=g["repetition_codebooks"])
        full_pcm = out.waveform.detach().cpu().float().reshape(-1).numpy()
        offset = max(0, int(r["row"].get("prefill_frames") or 0)
                     - int(w.get("start") or 0)) * int(model.config.codec["hop"])
        q = quality(stream_pcm, w["pcm"], offset=offset)
        q.update(seam_metrics(r["parts"]))
        # anonymized blind pair: A/B order independent of the real mode
        swap = rng.random() < 0.5
        a_name = f"sample_{idx:03d}_{'B' if swap else 'A'}.wav"
        b_name = f"sample_{idx:03d}_{'A' if swap else 'B'}.wav"
        sf.write(os.path.join(pack_dir, a_name), full_pcm,
                 S3.ZONOS_NATIVE_SR, subtype="PCM_16")
        sf.write(os.path.join(pack_dir, b_name), stream_pcm,
                 S3.ZONOS_NATIVE_SR, subtype="PCM_16")
        sf.write(os.path.join(ref_dir, f"{pid}_whole.wav"), w["pcm"],
                 S3.ZONOS_NATIVE_SR, subtype="PCM_16")
        key.append({"sample": idx, "phrase_id": pid, "lang": ph["lang"],
                    "bucket": ph["bucket"], "category": ph["category"],
                    "file_full_synthesis": a_name, "file_prefix_stream": b_name,
                    "text": ph["text"]})
        row = {"run_id": run_id, "sample": idx, "phrase_id": pid,
               "lang": ph["lang"], "bucket": ph["bucket"],
               "category": ph["category"], "seed": args.seed,
               "stream_s": round(len(stream_pcm) / S3.ZONOS_NATIVE_SR, 3),
               "whole_s": round(len(w["pcm"]) / S3.ZONOS_NATIVE_SR, 3),
               "full_synthesis_s": round(len(full_pcm) / S3.ZONOS_NATIVE_SR, 3),
               "duration_ratio": round(len(stream_pcm) / max(1, len(w["pcm"]) - offset), 4),
               "offset_samples": offset,
               "trailing_silence_stream_s": trailing_silence_s(stream_pcm, S3.ZONOS_NATIVE_SR),
               "trailing_silence_whole_s": trailing_silence_s(w["pcm"], S3.ZONOS_NATIVE_SR),
               "ttfa_ms": r["row"].get("ttfa_ms"),
               "generation_ms": r["row"].get("generation_ms"),
               **{k: v for k, v in q.items()},
               "asr": {}}
        rows.append(row)
        print(f"{pid}: snr={q.get('snr_db')} seams_susp={q.get('seam_suspicious')} "
              f"ratio={row['duration_ratio']} trail={row['trailing_silence_stream_s']}",
              flush=True)

    # ------------------------------------------------------------------ ASR
    asr_status = "NOT REQUESTED"
    if args.asr:
        if not whisper_available():
            asr_status = "UNVERIFIED: no locally cached faster-whisper model (no download allowed)"
        else:
            try:
                import torch
                from faster_whisper import WhisperModel
                device = "cuda" if torch.cuda.is_available() else "cpu"
                asr = WhisperModel(WHISPER_NAME, device=device,
                                   compute_type="float16" if device == "cuda" else "int8",
                                   local_files_only=True)
                for row in rows:
                    k = key[row["sample"]]
                    texts = {}
                    for side, field in (("full_synthesis", "file_full_synthesis"),
                                        ("prefix_stream", "file_prefix_stream")):
                        # decode with soundfile and feed the array: the installed
                        # PyAV rejects faster-whisper's file-path kwargs
                        wav, sr = sf.read(os.path.join(pack_dir, k[field]),
                                         dtype="float32")
                        wav = np.asarray(wav, np.float32).reshape(-1)
                        if sr != 16_000:
                            n = int(round(wav.size * 16_000 / sr))
                            wav = np.interp(np.linspace(0, 1, n, endpoint=False),
                                            np.linspace(0, 1, wav.size, endpoint=False),
                                            wav).astype(np.float32)
                        segs, _info = asr.transcribe(wav, language=k["lang"],
                                                    beam_size=1, vad_filter=False)
                        texts[side] = " ".join(s.text.strip() for s in segs).strip()
                    row["asr"] = {
                        "text_full_synthesis": texts["full_synthesis"],
                        "text_prefix_stream": texts["prefix_stream"],
                        "wer_stream_vs_full": wer(texts["full_synthesis"], texts["prefix_stream"]),
                        "wer_stream_vs_source": wer(k["text"], texts["prefix_stream"]),
                        "wer_full_vs_source": wer(k["text"], texts["full_synthesis"]),
                    }
                asr_status = f"OK ({device})"
            except Exception as exc:  # noqa: BLE001
                asr_status = f"UNVERIFIED: {type(exc).__name__}: {exc}"

    with open(os.path.join(pack_dir, "key.csv"), "w", newline="", encoding="utf-8") as fh:
        import csv
        w = csv.DictWriter(fh, fieldnames=list(key[0].keys()))
        w.writeheader()
        w.writerows(key)

    manifest = {
        "run_id": run_id, "pack_dir": pack_dir, "seed": args.seed,
        "anonymization": "per-pair random A/B order, key.csv kept beside the pack",
        "human_listening": "UNVERIFIED - no human listened; this script cannot hear",
        "asr_status": asr_status,
        "environment": S3.versions(), "load_ms": load_ms, "warmup": warm,
        "model_revision": backend.revision,
        "reference_sig": backend.reference_sig,
        "rows": rows, "key": key,
    }
    S3.write_json(os.path.join(S3.RESULTS_DIR, "quality_pack_manifest.json"), manifest)
    S3.write_csv(os.path.join(S3.RESULTS_DIR, "quality_pack.csv"), rows,
                 ["sample", "phrase_id", "lang", "bucket", "category",
                  "stream_s", "whole_s", "full_synthesis_s", "duration_ratio",
                  "trailing_silence_stream_s", "trailing_silence_whole_s",
                  "ttfa_ms", "generation_ms", "snr_db", "rms_stream", "rms_whole",
                  "max_abs_diff", "seams", "seam_max_abs", "seam_suspicious",
                  "wer_stream_vs_full", "wer_stream_vs_source", "wer_full_vs_source"])
    print("ASR:", asr_status, flush=True)
    print("pack:", pack_dir, flush=True)
    print("manifest:", os.path.join(S3.RESULTS_DIR, "quality_pack_manifest.json"),
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

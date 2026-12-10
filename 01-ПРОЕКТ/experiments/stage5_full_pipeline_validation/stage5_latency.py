"""Stage 5 Direction C: compose the latency budget from measured stage artifacts.

Stage semantics (kept from Stage 4 where they existed):
  T0 capture start, T1 speech activity detected, T2 VAD endpoint,
  T3 ASR start, T4 ASR result, T5 MT result, T6 first ZONOS audio fragment,
  T7 first confirmed physical output.

T3 is the engine dispatch after T2 (no separate measured delay); T7 stays
UNVERIFIED unless the physical route was accepted. Every input number is read
from a machine artifact written by the Stage 5 harnesses - nothing is typed by
hand. Because ASR/MT and TTS run in different interpreters on this stand, the
sum is DERIVED (stage-wise measured), not a single-process E2E.

Usage (any interpreter, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_latency.py
"""

from __future__ import annotations

import json
import os

import numpy as np

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW = os.path.join(OUT_ROOT, "raw")


def load(name):
    with open(os.path.join(RAW, name), encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    vad = load("vad_endpoint.json")
    asr_mt = load("asr_mt_e2e.json")
    try:
        playback = load("playback_preroll.json")
    except FileNotFoundError:
        playback = {}

    vad_rows = vad["rows"]
    t2_by_bucket = {}
    for bucket in ("short", "medium", "long"):
        vals = [r["T2_endpoint_ms_after_speech_end"] for r in vad_rows
                if r["bucket"] == bucket
                and r.get("variant") == "clean"
                and r["T2_endpoint_ms_after_speech_end"] is not None]
        t2_by_bucket[bucket] = round(sum(vals) / len(vals), 1) if vals else None
    t1_vals = [r["T1_ms_from_stream_start"] for r in vad_rows
               if r["T1_ms_from_stream_start"] is not None]
    t1_p50 = round(float(np.percentile(t1_vals, 50)), 1) if t1_vals else None

    abr = playback.get("abr", {})
    best_preroll = None
    if abr:
        best_preroll = min(abr, key=lambda k: (abr[k]["underruns_total"],
                                              abr[k]["preroll_delay_ms"].get("p50") or 0))
    tts_ttfa = (abr[best_preroll]["ttfa_ms"].get("p50") if abr else None)
    device_first_take = (abr[best_preroll]["t6_first_take_ms"].get("p50")
                         if abr else None)

    rows = []
    for bucket in ("short", "medium", "long"):
        b = asr_mt["summary"]["by_bucket"][bucket]
        asr = b["asr_ms"].get("p50")
        mt = b["mt_ms"].get("p50")
        seq = b["asr_mt_seq_ms"].get("p50")
        endpoint = t2_by_bucket.get(bucket)
        speech_to_t6 = (round(endpoint + asr + mt + tts_ttfa, 1)
                        if None not in (endpoint, asr, mt, tts_ttfa) else None)
        rows.append({
            "bucket": bucket,
            "T1_speech_detect_ms": t1_p50,
            "T2_endpoint_after_speech_ms": endpoint,
            "T3_asr_start_ms": 0.0,
            "T4_asr_result_ms": asr,
            "T5_mt_result_ms": mt,
            "T5_to_T6_tts_ttfa_ms": tts_ttfa,
            "device_first_take_after_first_chunk_ms": device_first_take,
            "end_of_speech_to_T6_ms_DERIVED": speech_to_t6,
            "end_of_speech_to_T7_ms": "UNVERIFIED",
            "asr_mt_seq_measured_ms": seq,
        })

    out = {
        "sources": {
            "vad_endpoint": os.path.join(RAW, "vad_endpoint.json"),
            "asr_mt_e2e": os.path.join(RAW, "asr_mt_e2e.json"),
            "playback_preroll": os.path.join(RAW, "playback_preroll.json"),
        },
        "preroll_used_for_tts": best_preroll,
        "rows": rows,
        "targets": {
            "T0_to_T6_research_300ms": "NOT MET (VAD endpoint alone exceeds it)",
            "full_path_P90_500ms": "NOT MET and cannot be declared without T7",
            "T7": "UNVERIFIED",
        },
        "notes": [
            "T2 is measured in the audio timeline on the product VAD "
            "(SILENCE_END=0.6 s + 50 ms blocks).",
            "ASR/MT are measured in the engine interpreter, TTS/device in the "
            "zonos interpreter: the sum is DERIVED, not one-process E2E.",
            "T6 is device callback consumption, never T7.",
        ],
    }
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, "latency_budget.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps(out["rows"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

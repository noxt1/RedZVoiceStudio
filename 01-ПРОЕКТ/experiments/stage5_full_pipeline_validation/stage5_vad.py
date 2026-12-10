"""Stage 5 Direction C: VAD endpoint latency on the real product segmentation.

Drives ``LiveEngine._cont_callback`` (the real capture callback) with speech
blocks from a WAV file followed by silence, and records - in the audio
timeline, not wall clock - when speech is first detected (T1) and when the
endpoint flush happens (T2). The product constants are read from the module,
not re-declared.

Run with the product interpreter (PySide6), offscreen Qt, from ``01-ПРОЕКТ``::

    python experiments/stage5_full_pipeline_validation/stage5_vad.py
"""

from __future__ import annotations

import json
import os
import sys
import time

import numpy as np

PROJECT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for path in (os.path.join(PROJECT, "app"), os.path.join(PROJECT, "app", "qtapp"),
             os.path.join(PROJECT, "tools"), os.path.join(PROJECT, "experiments")):
    if path not in sys.path:
        sys.path.insert(0, path)

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW_DIR = os.path.join(OUT_ROOT, "raw")
STAGE4_AUDIO = r"B:\Auraloom-Stage4-Runtime-2026-12-10\audio"


def load_wav(path: str, sr: int) -> np.ndarray:
    import soundfile as sf
    x, native = sf.read(path, dtype="float32", always_2d=True)
    x = x.mean(axis=1)
    if native != sr:
        n = int(round(len(x) * sr / native))
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x)
    return x.astype(np.float32)


def trim_silence(x: np.ndarray, sr: int, floor_db: float = -50.0) -> np.ndarray:
    win = max(1, int(sr * 0.02))
    n = x.size // win
    if n == 0:
        return x
    rms = np.sqrt((x[:n * win].reshape(n, win) ** 2).mean(axis=1))
    db = 20 * np.log10(np.maximum(rms, 1e-9))
    loud = np.where(db > floor_db)[0]
    if loud.size == 0:
        return x[:0]
    return x[loud[0] * win:(loud[-1] + 1) * win]


def add_noise(x: np.ndarray, snr_db: float) -> np.ndarray:
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(x.size).astype(np.float32)
    sr = float(np.sqrt(np.mean(x ** 2)) or 1e-9)
    nr = float(np.sqrt(np.mean(noise ** 2)) or 1e-9)
    return (x + noise * (sr / (nr * 10 ** (snr_db / 20.0)))).astype(np.float32)


def run_once(engine, speech: np.ndarray, tail_s: float, block_sec: float,
             sr: int) -> dict:
    engine._cont_on = True
    engine._hold_on = False
    engine._cont_buf = []
    engine._cont_has_speech = False
    engine._cont_silence = 0.0
    engine._strong_blocks = 0
    engine._rms_history.clear()
    engine._smooth.clear()
    engine._noise = sys.modules["live_engine"].ABS_SPEECH * 0.5
    engine._level = 0.0
    engine._cap_first_frame = True
    engine._capture_op = ""

    state = {"block": 0, "T1_block": None, "flushes": [],
             "accepted": 0, "dropped": 0}
    block = max(1, int(block_sec * sr))

    orig_flush = engine._flush_segment
    orig_qt = engine._queue_translate

    def flush_segment():
        pos = state["block"] * block_sec
        state["flushes"].append({"block": state["block"], "audio_pos_s": round(pos, 3)})
        return orig_flush()

    def queue_translate(*a, **kw):
        state["accepted"] += 1
        return None

    engine._flush_segment = flush_segment
    engine._queue_translate = queue_translate
    audio = np.concatenate([speech, np.zeros(int(tail_s * sr), np.float32)])
    try:
        for off in range(0, audio.size, block):
            chunk = audio[off:off + block]
            if chunk.size < block:
                chunk = np.pad(chunk, (0, block - chunk.size))
            engine._cont_callback(chunk.reshape(-1, 1), chunk.size, None, None)
            if state["T1_block"] is None and engine._cont_has_speech:
                state["T1_block"] = state["block"]
            state["block"] += 1
    finally:
        engine._flush_segment = orig_flush
        engine._queue_translate = orig_qt
        engine._cont_on = False

    speech_s = len(speech) / sr
    first_after = next((f for f in state["flushes"]
                        if f["audio_pos_s"] >= speech_s - block_sec), None)
    return {
        "T1_ms_from_stream_start": round(state["T1_block"] * block_sec * 1000, 1)
        if state["T1_block"] is not None else None,
        "T2_endpoint_ms_after_speech_end": round(
            (first_after["audio_pos_s"] - speech_s) * 1000, 1)
        if first_after else None,
        "flush_count": len(state["flushes"]),
        "flush_positions_s": [f["audio_pos_s"] for f in state["flushes"]],
        "early_flush_before_speech_end": sum(
            1 for f in state["flushes"] if f["audio_pos_s"] < speech_s - block_sec),
        "accepted_segments": state["accepted"],
        "speech_s": round(speech_s, 3),
    }


def main() -> int:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.instance() or QCoreApplication([])
    import live_engine
    from live_engine import LiveEngine, BLOCK_SEC, SILENCE_END, SR_REC
    from unittest import mock

    engine = LiveEngine()
    translator = mock.Mock()
    translator.ready = True
    engine._translator = translator

    variants = []
    for pid, bucket in (("ru_s1", "short"), ("ru_m2", "medium"), ("ru_l1", "long")):
        path = os.path.join(STAGE4_AUDIO, f"q_{pid}_prefix.wav")
        if os.path.exists(path):
            variants.append((pid, bucket, "clean",
                             trim_silence(load_wav(path, SR_REC), SR_REC)))
    if variants:
        base = variants[1][3] if len(variants) > 1 else variants[0][3]
        variants.append(("ru_m2", "medium", "noise10db", add_noise(base, 10.0)))

    rows = []
    for pid, bucket, variant, speech in variants:
        for trial in range(3):
            rows.append({"id": pid, "bucket": bucket, "variant": variant,
                         "trial": trial,
                         **run_once(engine, speech, 2.0, BLOCK_SEC, SR_REC)})

    def summ(key):
        vals = [r[key] for r in rows if r[key] is not None]
        if not vals:
            return {"n": 0}
        return {"n": len(vals), "p50": round(float(np.percentile(vals, 50)), 1),
                "min": round(min(vals), 1), "max": round(max(vals), 1)}

    result = {
        "harness": "stage5_vad.py",
        "product_constants": {"block_sec": BLOCK_SEC, "silence_end_s": SILENCE_END,
                              "sample_rate": SR_REC},
        "note": ("T1 = first block where the product VAD sets _cont_has_speech; "
                 "T2 = first product endpoint flush at/after the end of the "
                 "trimmed speech, in the audio timeline. Early flushes = the "
                 "product ended the phrase during an internal pause."),
        "rows": rows,
        "summary": {
            "T1_ms": summ("T1_ms_from_stream_start"),
            "T2_endpoint_ms_after_speech_end": summ("T2_endpoint_ms_after_speech_end"),
            "runs_with_endpoint": sum(1 for r in rows if r["T2_endpoint_ms_after_speech_end"] is not None),
            "runs_with_early_flush": sum(1 for r in rows if r["early_flush_before_speech_end"]),
            "runs": len(rows),
        },
        "environment": {"python": sys.version.split()[0], "platform": sys.platform},
    }
    os.makedirs(RAW_DIR, exist_ok=True)
    path = os.path.join(RAW_DIR, "vad_endpoint.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    for r in rows:
        print(f"{r['id']:6s} {r['variant']:9s} trial={r['trial']} "
              f"T1={r['T1_ms_from_stream_start']} ms  T2={r['T2_endpoint_ms_after_speech_end']} ms "
              f"flushes={r['flush_positions_s']} early={r['early_flush_before_speech_end']} "
              f"accepted={r['accepted_segments']} speech={r['speech_s']}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

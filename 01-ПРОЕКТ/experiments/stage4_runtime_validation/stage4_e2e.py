"""Stage 4 E2E: Mode A (prepared recordings) and Mode B (live microphone).

The full chain is microphone/WAV -> ASR -> MT -> TTS -> Streaming Engine ->
Playback -> physical output, with T0-T9 marks. On this stand the ASR
(faster-whisper large-v3-turbo) and MT (opus-mt-ru-es) weights are 0-byte
placeholders in the local HF cache and downloads are not allowed, so the full
chain is BLOCKED. What can run is measured: the TTS -> Streaming Engine ->
Playback leg with T0/T2/T3/T5/T6 marks. T7 is never substituted by T6.

Usage (zonos-venv Python, from ``01-ПРОЕКТ``)::

    python experiments/stage4_runtime_validation/stage4_e2e.py --mode-a 3
"""
from __future__ import annotations

import argparse
import json
import os
import time

import numpy as np

from stage4_runtime_validation import stage4_common as S

_ASR_CACHE = os.path.expanduser(r"~\.cache\huggingface\hub\models--mobiuslabsgmbh--faster-whisper-large-v3-turbo")
_MT_CACHE = os.path.expanduser(r"~\.cache\huggingface\hub\models--Helsinki-NLP--opus-mt-ru-es")


def _weights_missing(cache_dir: str) -> dict:
    if not os.path.isdir(cache_dir):
        return {"present": False, "reason": "cache directory missing"}
    zero = []
    for root, _dirs, files in os.walk(cache_dir):
        for name in files:
            path = os.path.join(root, name)
            try:
                if os.path.getsize(path) == 0:
                    zero.append(os.path.basename(path))
            except OSError:
                pass
    return {"present": True, "zero_byte_files": sorted(set(zero)),
            "weights_usable": not zero}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode-a", type=int, default=3)
    args = ap.parse_args()
    S.setup_env()
    from auraloom_stream.core.cancellation import CancelToken
    from auraloom_stream.core.types import SynthParams

    asr = _weights_missing(_ASR_CACHE)
    mt = _weights_missing(_MT_CACHE)
    blocked = (not asr.get("weights_usable", False)) or (not mt.get("weights_usable", False))

    shared = S.SharedModel()
    backend = S.make_backend(shared, "prefix")
    artifact = backend.prepare_conditioning(S.reference_input())
    backend.load(artifact)
    backend.warmup("ru")
    phrases = S.corpus()[: args.mode_a]
    tts_rows = []
    for i, phrase in enumerate(phrases):
        marks = {"T0": time.perf_counter()}
        chunks = []
        try:
            for chunk in backend.stream(phrase["text"], phrase["lang"],
                                        SynthParams.from_dict({"seed": 900 + i}),
                                        CancelToken()):
                if not chunks:
                    marks["T3"] = time.perf_counter()
                chunks.append(chunk)
            marks["T8"] = time.perf_counter()
        except Exception as exc:  # noqa: BLE001
            tts_rows.append({"phrase_id": phrase["id"],
                             "error": f"{type(exc).__name__}: {exc}"})
            continue
        audio = np.concatenate([c.pcm for c in chunks])
        marks["T9"] = time.perf_counter()
        tts_rows.append({
            "phrase_id": phrase["id"],
            "T0_to_T3_ms": round((marks["T3"] - marks["T0"]) * 1000, 2),
            "T0_to_T8_ms": round((marks["T8"] - marks["T0"]) * 1000, 2),
            "audio_s": round(audio.size / 44100, 3),
            "T6": "device path measured separately (stage4_playback)",
            "T7": "UNVERIFIED (acoustic route not proven)",
        })

    result = {
        "mode_a": {
            "chain": "mic/WAV -> ASR -> MT -> TTS -> Streaming Engine -> Playback -> output",
            "asr": asr, "mt": mt,
            "status": "BLOCKED" if blocked else "READY",
            "reason": ("ASR/MT model weights are 0-byte placeholders locally and "
                       "downloading is not allowed in this task") if blocked else "",
            "tts_to_playback_segment": tts_rows,
        },
        "mode_b": {
            "status": "BLOCKED",
            "reason": "live microphone exists (fifine) but the ASR weights are "
                      "unusable; VAD/endpoint is upstream of a missing ASR. "
                      "Endpoint delay is therefore not counted and no E2E "
                      "number is produced.",
            "endpoint_delay": "NOT MEASURED",
        },
        "T7": "UNVERIFIED - the fifine microphone did not hear any physical "
              "output above the accepted correlation threshold",
    }
    S.write_json(os.path.join(S.RAW_DIR, "e2e.json"), result)
    print(json.dumps(result, ensure_ascii=False, indent=2)[:5000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

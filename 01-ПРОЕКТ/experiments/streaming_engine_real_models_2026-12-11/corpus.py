"""Recordings used by the real-model validation (identical for both engines).

* Russian source speech is synthesized once by the product's Zonos backend from
  known texts (the frozen Stage 1 phrase set) and cached on B:. Ground truth
  is the spoken text, so ASR WER is exact. This is TTS-generated speech, not a
  human microphone recording - stated as a limitation in the report.
* Spanish source speech is the product's own 18 prompt WAVs
  (``voices/prompts/prompt_*.wav``) with their manifest Spanish text. They are
  read only; nothing is written next to them.
"""

from __future__ import annotations

import json
import os

from real_models import PROJECT, WORK_DIR, read_wav, write_wav

RU_ITEMS = [
    {"id": "ru_s1", "bucket": "short", "text": "Привет, как дела?"},
    {"id": "ru_s2", "bucket": "short", "text": "Я тебя не слышу."},
    {"id": "ru_s3", "bucket": "short", "text": "Подожди меня здесь."},
    {"id": "ru_m1", "bucket": "medium",
     "text": "Мы встретимся у старого моста через час."},
    {"id": "ru_m2", "bucket": "medium",
     "text": "Он сказал, что вернётся к вечеру."},
    {"id": "ru_m3", "bucket": "medium",
     "text": "Мне нужно купить хлеб и немного воды."},
    {"id": "ru_l1", "bucket": "long",
     "text": "Вчера вечером мы долго шли по берегу реки, пока не нашли "
             "маленький дом, где можно было переночевать."},
    {"id": "ru_l2", "bucket": "long",
     "text": "Если ты не успеешь к поезду, позвони мне, и я приеду за тобой "
             "на машине."},
]

# Prompt indices chosen to span short/medium/long (durations 2.2-4.3 s).
ES_PROMPT_INDICES = [0, 1, 3, 5, 8, 11, 13, 14]

PROMPTS_DIR = os.path.join(PROJECT, "voices", "prompts")


def es_items() -> list[dict]:
    """Manifest-backed Spanish items; the manifest is only read."""
    manifest_path = os.path.join(PROMPTS_DIR, "manifest.json")
    with open(manifest_path, encoding="utf-8") as handle:
        manifest = json.load(handle)
    by_index = {int(item["index"]): item for item in manifest["items"]}
    items = []
    for index in ES_PROMPT_INDICES:
        entry = by_index[index]
        path = os.path.join(PROMPTS_DIR, entry["file"])
        audio, sr = read_wav(path)
        items.append({"id": f"es_p{index + 1:02d}", "bucket": _bucket(
            audio.size / float(sr)), "text": entry["es"], "path": path,
            "sr": sr, "duration_s": round(audio.size / float(sr), 2)})
    return items


def _bucket(seconds: float) -> str:
    if seconds < 3.0:
        return "short"
    if seconds < 4.0:
        return "medium"
    return "long"


def ru_items(models) -> list[dict]:
    """Russian items with cached TTS audio on B: (synthesized once)."""
    out_dir = os.path.join(WORK_DIR, "ru_sources")
    os.makedirs(out_dir, exist_ok=True)
    items = []
    for entry in RU_ITEMS:
        path = os.path.join(out_dir, f"{entry['id']}.wav")
        if not os.path.isfile(path):
            parts = [chunk.pcm for chunk in
                     models.synthesize(entry["text"], "ru")]
            import numpy as np

            audio = (np.concatenate(parts) if parts
                     else np.zeros(0, dtype=np.float32))
            write_wav(path, audio, 24000)
        audio, sr = read_wav(path)
        items.append({**entry, "path": path, "sr": sr,
                      "duration_s": round(audio.size / float(sr), 2)})
    return items


def load_items() -> dict[str, list[dict]]:
    return {"ru": [], "es": es_items()}


__all__ = ["RU_ITEMS", "ES_PROMPT_INDICES", "PROMPTS_DIR", "es_items",
           "ru_items", "load_items"]

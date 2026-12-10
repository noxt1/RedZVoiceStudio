"""Shared environment, corpus and metric helpers for the Stage 4 runtime runs.

Research/integration harness only - nothing here is imported by the product.
Every output goes under ``OUT_ROOT`` (B:), never into the repository.
"""

from __future__ import annotations

import json
import os
import statistics as st
import subprocess
import sys
import time
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))      # 01-ПРОЕКТ
REPO = os.path.abspath(os.path.join(PROJECT, ".."))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

OUT_ROOT = os.environ.get("AURALOOM_STAGE4_OUT",
                          r"B:\Auraloom-Stage4-Runtime-2026-12-10")
RAW_DIR = os.path.join(OUT_ROOT, "raw")
AUDIO_DIR = os.path.join(OUT_ROOT, "audio")
LISTEN_DIR = os.path.join(OUT_ROOT, "listening_pack")

MODEL_HF_ROOT = (r"B:\Auraloom-TTS-Research-2026-12-08\models\hf\hub"
                 r"\models--Zyphra--ZONOS3-Mini\snapshots")
LM_SUBDIR = os.path.join("lm", "zonos3_mini")
MODEL_REVISION = "2921b8821772b0bd10a04456863d21abf9d2f283"
REF_WAV = r"B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav"
ZONOS_VENV_PY = (r"B:\Auraloom-TTS-Research-2026-12-08\env\zonos-venv"
                 r"\Scripts\python.exe")
FFMPEG_DIR = r"B:\Auraloom-TTS-Research-2026-12-08\tools\ffmpeg"
HF_HOME = r"B:\Auraloom-TTS-Research-2026-12-08\models\hf"


def setup_env() -> None:
    """Process env the real Zonos runtime needs (offline, local cache)."""
    if FFMPEG_DIR not in os.environ.get("PATH", ""):
        os.environ["PATH"] = FFMPEG_DIR + os.pathsep + os.environ.get("PATH", "")
    os.environ.setdefault("HF_HOME", HF_HOME)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")


def lm_path() -> str:
    snaps = [d for d in os.listdir(MODEL_HF_ROOT)
             if os.path.isdir(os.path.join(MODEL_HF_ROOT, d))]
    if not snaps:
        raise RuntimeError("ZONOS3-Mini snapshot is missing")
    path = os.path.join(MODEL_HF_ROOT, sorted(snaps)[0], LM_SUBDIR)
    if not os.path.isdir(path):
        raise RuntimeError(f"LM checkpoint missing: {path}")
    return path


# --------------------------------------------------------------------- corpus
_SHORT = ["ru_s1", "ru_s2", "ru_s3", "es_s1", "es_s2", "es_s3"]
# The corpus is the union of the frozen Stage 1 set and the Stage 3 corpus,
# de-duplicated by text, then topped up to ten per bucket with synthetic
# benchmark sentences (no user speech). Its exact composition is recorded in
# the run artifact.
_FROZEN = [
    {"id": "ru_s1", "lang": "ru", "bucket": "short", "text": "Привет, как дела?"},
    {"id": "ru_s2", "lang": "ru", "bucket": "short", "text": "Я тебя не слышу."},
    {"id": "ru_s3", "lang": "ru", "bucket": "short", "text": "Подожди меня здесь."},
    {"id": "ru_m1", "lang": "ru", "bucket": "medium", "text": "Мы встретимся у старого моста через час."},
    {"id": "ru_m2", "lang": "ru", "bucket": "medium", "text": "Он сказал, что вернётся к вечеру."},
    {"id": "ru_m3", "lang": "ru", "bucket": "medium", "text": "Мне нужно купить хлеб и немного воды."},
    {"id": "ru_l1", "lang": "ru", "bucket": "long", "text": "Вчера вечером мы долго шли по берегу реки, пока не нашли маленький дом, где можно было переночевать."},
    {"id": "ru_l2", "lang": "ru", "bucket": "long", "text": "Если ты не успеешь к поезду, позвони мне, и я приеду за тобой на машине."},
    {"id": "ru_l3", "lang": "ru", "bucket": "long", "text": "Старый рыбак рассказал нам, что в этой бухте всегда много рыбы, но выходить в море после заката очень опасно из-за сильного ветра."},
    {"id": "es_s1", "lang": "es", "bucket": "short", "text": "Hola, ¿qué tal?"},
    {"id": "es_s2", "lang": "es", "bucket": "short", "text": "No te escucho bien."},
    {"id": "es_s3", "lang": "es", "bucket": "short", "text": "Espérame aquí un momento."},
    {"id": "es_m1", "lang": "es", "bucket": "medium", "text": "Nos vemos en el puente viejo dentro de una hora."},
    {"id": "es_m2", "lang": "es", "bucket": "medium", "text": "El forastero llegó al pueblo al amanecer."},
    {"id": "es_m3", "lang": "es", "bucket": "medium", "text": "Necesito comprar pan y un poco de agua."},
    {"id": "es_l1", "lang": "es", "bucket": "long", "text": "Ayer por la noche caminamos mucho por la orilla del río hasta encontrar una casa pequeña donde poder pasar la noche."},
    {"id": "es_l2", "lang": "es", "bucket": "long", "text": "Si no llegas a tiempo al tren, llámame y voy a buscarte con el coche."},
    {"id": "es_l3", "lang": "es", "bucket": "long", "text": "El viejo pescador nos contó que en esta bahía siempre hay muchos peces, pero salir al mar después del atardecer es muy peligroso por el viento fuerte."},
]
_STAGE3 = [
    {"id": "s3_ru_s2", "lang": "ru", "bucket": "short", "text": "Сейчас подойду, подожди."},
    {"id": "s3_ru_s3", "lang": "ru", "bucket": "short", "text": "Ты меня слышишь?"},
    {"id": "s3_ru_m2", "lang": "ru", "bucket": "medium", "text": "Ты успеешь купить хлеб до закрытия магазина?"},
    {"id": "s3_ru_m3", "lang": "ru", "bucket": "medium", "text": "Я так устал от этого дня, честное слово!"},
    {"id": "s3_ru_m4", "lang": "ru", "bucket": "medium", "text": "Меня зовут Алексей, а моего друга зовут Мигель."},
    {"id": "s3_ru_m5", "lang": "ru", "bucket": "medium", "text": "Ну... не знаю, может быть, и правда?! Подожди... я сейчас вернусь."},
    {"id": "s3_ru_m6", "lang": "ru", "bucket": "medium", "text": "Эээ, ну, это самое, подожди немного, ага."},
    {"id": "s3_ru_m7", "lang": "ru", "bucket": "medium", "text": "Привет, amigo, как дела? Vamos a la plaza."},
    {"id": "s3_ru_l2", "lang": "ru", "bucket": "long", "text": "Встреча перенесена на десятое декабря две тысячи двадцать шестого года, в пятнадцать тридцать, в кабинет номер семь."},
    {"id": "s3_es_s2", "lang": "es", "bucket": "short", "text": "Espérame aquí un momento."},
    {"id": "s3_es_s3", "lang": "es", "bucket": "short", "text": "¿Me escuchas bien?"},
    {"id": "s3_es_m2", "lang": "es", "bucket": "medium", "text": "El murciélago revoloteaba alrededor del ferrocarril."},
    {"id": "s3_es_m3", "lang": "es", "bucket": "medium", "text": "La reunión es el diez de diciembre de dos mil veintiséis a las quince treinta."},
    {"id": "s3_es_m4", "lang": "es", "bucket": "medium", "text": "Llámame a Miguel Fernández, él vive en A Coruña."},
    {"id": "s3_es_m5", "lang": "es", "bucket": "medium", "text": "¡No puedo creer que esto esté pasando otra vez!"},
    {"id": "s3_es_m6", "lang": "es", "bucket": "medium", "text": "Bueno... no sé, ¿tal vez sí? Espera... ahora vuelvo."},
    {"id": "s3_es_m7", "lang": "es", "bucket": "medium", "text": "Hola, amigo, привет! Vamos a la plaza."},
]
# Two synthetic long sentences so every bucket reaches ten after dedup.
_TOPPED_UP = [
    {"id": "s4_ru_l4", "lang": "ru", "bucket": "long", "text": "Когда поезд наконец прибыл на станцию, мы поняли, что забыли билеты дома, и пришлось возвращаться через весь город под дождём."},
    {"id": "s4_es_l4", "lang": "es", "bucket": "long", "text": "Cuando el tren llegó por fin a la estación, nos dimos cuenta de que habíamos olvidado los billetes en casa y tuvimos que volver por toda la ciudad bajo la lluvia."},
]


def corpus() -> list[dict]:
    seen: set[str] = set()
    out: list[dict] = []
    for row in _FROZEN + _STAGE3 + _TOPPED_UP:
        text = row["text"].strip()
        if text in seen:
            continue
        seen.add(text)
        out.append(dict(row))
    return out


def bucket_counts(rows: Iterable[dict]) -> dict:
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["bucket"]] = counts.get(row["bucket"], 0) + 1
    return counts


# ------------------------------------------------------------------- imports
def load_module_from_path(name: str, path: str):
    """Import a repo module by path.

    ``01-ПРОЕКТ/tests`` is a namespace package while the research venv has a
    regular ``tests`` package in site-packages, so ``import tests.fakes``
    would resolve to the wrong tree. Loading by path keeps the Wave 2 test
    infrastructure untouched and unambiguous.
    """
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wave2_conditioning_cache(module_name: str = "stage4_wave2_condcache"):
    path = os.path.join(PROJECT, "tests", "fakes", "conditioning_cache.py")
    return load_module_from_path(module_name, path)


# -------------------------------------------------------------------- metrics
def pctl(values: Iterable[float], q: float):
    values = sorted(float(v) for v in values)
    if not values:
        return None
    k = (len(values) - 1) * q / 100.0
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def summary(values: Iterable[float]) -> dict:
    values = [float(v) for v in values]
    if not values:
        return {"n": 0}
    return {"n": len(values), "p50": pctl(values, 50), "p90": pctl(values, 90),
            "min": round(min(values), 2), "max": round(max(values), 2),
            "mean": round(st.mean(values), 2),
            "std": round(st.pstdev(values), 2) if len(values) > 1 else 0.0}


def write_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def append_csv(path: str, row: dict, fields: list[str]) -> None:
    import csv
    os.makedirs(os.path.dirname(path), exist_ok=True)
    exists = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        if not exists:
            writer.writeheader()
        writer.writerow({k: row.get(k) for k in fields})
        fh.flush()


# ------------------------------------------------------------------- GPU facts
def nvidia_smi() -> dict:
    try:
        out = subprocess.run(
            ["nvidia-smi",
             "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[0]
        used, total, util, temp = [float(x) for x in out.split(",")]
        return {"driver_used_mb": int(used), "driver_total_mb": int(total),
                "gpu_util": int(util), "temp_c": round(temp, 1)}
    except Exception:  # noqa: BLE001
        return {}


def torch_memory() -> dict:
    import torch
    if not torch.cuda.is_available():
        return {}
    return {
        "torch_allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
        "torch_reserved_mb": round(torch.cuda.memory_reserved() / 2**20, 1),
        "torch_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
        "torch_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20, 1),
    }


def memory_snapshot() -> dict:
    snap = {}
    snap.update(nvidia_smi())
    snap.update(torch_memory())
    return snap


def reset_peak() -> None:
    import torch
    if torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()


@dataclass
class SharedModel:
    """One real ZONOS3-Mini instance shared by the mode adapters of a run.

    The benchmark runs adapters strictly sequentially, so sharing the loaded
    weights keeps the three modes on identical model state without pretending
    to be thread-safe.
    """

    lm: object = None
    assets: object = None
    load_ms: float = 0.0

    def ensure(self) -> "SharedModel":
        if self.lm is not None:
            return self
        import torch
        from zonos3.reference.lm import Zonos3LM
        from zonos3.reference.synth import ReferenceAssets
        t0 = time.perf_counter()
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.lm = Zonos3LM.load(lm_path(), device=device,
                               dtype=torch.bfloat16)
        self.assets = ReferenceAssets.load()
        self.assets.grow(self.lm)
        self.load_ms = (time.perf_counter() - t0) * 1000
        return self


def make_backend(shared: SharedModel, mode: str, *, stream_settings=None,
                 queue_max_chunks: int = 64):
    from stage4_runtime_validation.zonos3_stream_backend import Zonos3StreamBackend
    shared.ensure()
    return Zonos3StreamBackend(
        lm_path(), mode=mode, stream_settings=stream_settings,
        queue_max_chunks=queue_max_chunks,
        lm_factory=lambda: shared.lm,
        assets_factory=lambda lm: shared.assets)


def reference_input():
    from auraloom_stream.core.types import ReferenceInput
    # text is deliberately None: the voice conditioning does not depend on it.
    return ReferenceInput.from_path(REF_WAV)

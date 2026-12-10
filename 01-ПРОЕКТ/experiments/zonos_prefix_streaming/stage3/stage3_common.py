"""Shared pieces for the Stage 3 prefix-streaming research loop.

Research only: nothing here is imported by the product.

The Stage 1 control point (``REPORTS/STAGE_1_ZONOS_PREFIX_STREAMING.md``) is
HISTORICAL: every number produced by this package is re-measured, never
assumed. Stage 1 results are never overwritten - Stage 3 writes to
``stage3/results`` and to ``B:\\Auraloom-BuildWork\\tmp\\stage3-zonos-prefix``.

Timeline (all ``time.perf_counter``, monotonic, one ``run_id`` per run):

    T0  full text received          T5b buffer start threshold reached
    T1  text + conditioning ready   T6  sink/device callback took first samples
    T2  LM generation start        T7  independently registered first audible sound
    T3  first prefix available     T8  generation done
    T4  first PCM fragment ready   T9  playback done (samples consumed)
    T5  PCM handed to consumer

T6 is NOT T7. T7 is only ever set by a real acoustic measurement; otherwise it
stays None and the metric is reported UNVERIFIED.
"""

from __future__ import annotations

import json
import os
import statistics as st
import sys
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
PROJECT = os.path.abspath(os.path.join(EXPERIMENT, "..", ".."))       # 01-ПРОЕКТ
REPO = os.path.abspath(os.path.join(PROJECT, ".."))
RESULTS_DIR = os.path.join(HERE, "results")
TMP_ROOT = os.environ.get("AURALOOM_STAGE3_TMP",
                          r"B:\Auraloom-BuildWork\tmp\stage3-zonos-prefix")

# The pinned snapshot the whole research loop uses (no downloads).
ZONOS3_HF_REVISION = "e39d30df560125d9c434acd5cb0e83e4c2d64e0d"
ZONOS3_HF_REPO = "Zyphra/ZONOS3-Mini-hf"
REF_WAV = r"B:\Auraloom-TTS-Research-2026-12-08\audio\ref\ref10.wav"

# Zonos codec native rate (the prefix stream output) and the engine TTS rate.
ZONOS_NATIVE_SR = 44_100
ENGINE_SR = 24_000


# --------------------------------------------------------------------------- corpus
# De-identified, synthetic benchmark corpus. No real user conversations,
# profiles or voices. Every entry has a stable id, bucket and category.
# Runtime scenarios (interruption, mid-sentence cancel, slow consumer,
# backpressure, stream end, trailing silence) are scenario configs that reuse
# these texts - see SCENARIOS below.
CORPUS = [
    # ---- Russian (source side of the RU->ES flow) ----
    {"id": "s3_ru_s1", "lang": "ru", "bucket": "short", "category": "colloquial",
     "text": "Привет, как дела?"},
    {"id": "s3_ru_s2", "lang": "ru", "bucket": "short", "category": "colloquial",
     "text": "Сейчас подойду, подожди."},
    {"id": "s3_ru_s3", "lang": "ru", "bucket": "short", "category": "question",
     "text": "Ты меня слышишь?"},
    {"id": "s3_ru_m1", "lang": "ru", "bucket": "medium", "category": "medium",
     "text": "Мы встретимся у старого моста через час."},
    {"id": "s3_ru_m2", "lang": "ru", "bucket": "medium", "category": "question",
     "text": "Ты успеешь купить хлеб до закрытия магазина?"},
    {"id": "s3_ru_m3", "lang": "ru", "bucket": "medium", "category": "emotional",
     "text": "Я так устал от этого дня, честное слово!"},
    {"id": "s3_ru_m4", "lang": "ru", "bucket": "medium", "category": "names",
     "text": "Меня зовут Алексей, а моего друга зовут Мигель."},
    {"id": "s3_ru_m5", "lang": "ru", "bucket": "medium", "category": "punctuation_pauses",
     "text": "Ну... не знаю, может быть, и правда?! Подожди... я сейчас вернусь."},
    {"id": "s3_ru_m6", "lang": "ru", "bucket": "medium", "category": "noisy_disfluent",
     "text": "Эээ, ну, это самое, подожди немного, ага."},
    {"id": "s3_ru_m7", "lang": "ru", "bucket": "medium", "category": "mixed_language",
     "text": "Привет, amigo, как дела? Vamos a la plaza."},
    {"id": "s3_ru_l1", "lang": "ru", "bucket": "long", "category": "long",
     "text": "Вчера вечером мы долго шли по берегу реки, пока не нашли маленький дом, где можно было переночевать."},
    {"id": "s3_ru_l2", "lang": "ru", "bucket": "long", "category": "numbers_dates",
     "text": "Встреча перенесена на десятое декабря две тысячи двадцать шестого года, в пятнадцать тридцать, в кабинет номер семь."},
    # ---- Spanish (target side / Spanish UI) ----
    {"id": "s3_es_s1", "lang": "es", "bucket": "short", "category": "colloquial",
     "text": "Hola, ¿qué tal?"},
    {"id": "s3_es_s2", "lang": "es", "bucket": "short", "category": "colloquial",
     "text": "Espérame aquí un momento."},
    {"id": "s3_es_s3", "lang": "es", "bucket": "short", "category": "question",
     "text": "¿Me escuchas bien?"},
    {"id": "s3_es_m1", "lang": "es", "bucket": "medium", "category": "medium",
     "text": "Nos vemos en el puente viejo dentro de una hora."},
    {"id": "s3_es_m2", "lang": "es", "bucket": "medium", "category": "hard_spanish",
     "text": "El murciélago revoloteaba alrededor del ferrocarril."},
    {"id": "s3_es_m3", "lang": "es", "bucket": "medium", "category": "numbers_dates",
     "text": "La reunión es el diez de diciembre de dos mil veintiséis a las quince treinta."},
    {"id": "s3_es_m4", "lang": "es", "bucket": "medium", "category": "names",
     "text": "Llámame a Miguel Fernández, él vive en A Coruña."},
    {"id": "s3_es_m5", "lang": "es", "bucket": "medium", "category": "emotional",
     "text": "¡No puedo creer que esto esté pasando otra vez!"},
    {"id": "s3_es_m6", "lang": "es", "bucket": "medium", "category": "punctuation_pauses",
     "text": "Bueno... no sé, ¿tal vez sí? Espera... ahora vuelvo."},
    {"id": "s3_es_m7", "lang": "es", "bucket": "medium", "category": "mixed_language",
     "text": "Hola, amigo, привет! Vamos a la plaza."},
    {"id": "s3_es_l1", "lang": "es", "bucket": "long", "category": "long",
     "text": "Ayer por la noche caminamos mucho por la orilla del río hasta encontrar una casa pequeña donde poder pasar la noche."},
]

BUCKETS = ("short", "medium", "long")

# Runtime scenarios exercised by cancel/stability scripts (not extra texts).
SCENARIOS = {
    "interruption": "cancel while a phrase is in any phase, then keep the engine usable",
    "mid_sentence_cancel": "cancel after the first fragment but before the phrase ends",
    "slow_consumer": "consumer takes samples slower than the stream produces them",
    "backpressure": "bounded buffer full: producer waits, then cancels or recovers",
    "stream_end": "normal end: final fragment, flush, playback drain",
    "trailing_silence": "PCM tail after the last speech frame is kept, not cut",
}


def phrase(pid: str) -> dict:
    return next(p for p in CORPUS if p["id"] == pid)


def bucket_phrases(bucket: str, lang: str | None = None) -> list[dict]:
    return [p for p in CORPUS if p["bucket"] == bucket and (lang is None or p["lang"] == lang)]


# --------------------------------------------------------------------------- run ids
def utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def new_run_id(kind: str) -> str:
    """Unique id per run: kind + UTC stamp + random suffix (never reused)."""
    return f"{kind}-{utc_stamp()}-{uuid.uuid4().hex[:8]}"


def run_dir(run_id: str, *parts: str) -> str:
    path = os.path.join(TMP_ROOT, "runs", run_id, *parts)
    os.makedirs(path, exist_ok=True)
    return path


def ensure_tmp(*parts: str) -> str:
    path = os.path.join(TMP_ROOT, *parts)
    os.makedirs(path, exist_ok=True)
    return path


# --------------------------------------------------------------------------- timeline
@dataclass
class Timeline:
    """One measurement timeline. All values are perf_counter seconds."""

    run_id: str
    mode: str                     # "baseline" | "prefix"
    phrase_id: str = ""
    seed: int | None = None
    t0: float | None = None
    t1: float | None = None
    t2: float | None = None
    t3: float | None = None
    t4: float | None = None
    t5: float | None = None
    t5b: float | None = None
    t6: float | None = None
    t7: float | None = None
    t8: float | None = None
    t9: float | None = None
    extra: dict = field(default_factory=dict)

    def mark(self, name: str, ts: float | None = None) -> float:
        ts = time.perf_counter() if ts is None else ts
        setattr(self, name, ts)
        return ts

    def _delta_ms(self, a: str, b: str):
        va, vb = getattr(self, a), getattr(self, b)
        if va is None or vb is None:
            return None
        return round((vb - va) * 1000.0, 2)

    def metrics(self) -> dict:
        m = {
            "ttfa_ms": self._delta_ms("t2", "t3"),
            "first_pcm_ready_ms": self._delta_ms("t2", "t4"),
            "queue_delivery_ms": self._delta_ms("t4", "t5"),
            "preroll_ms": self._delta_ms("t5", "t5b"),
            "device_delay_ms": self._delta_ms("t5b", "t6"),
            "acoustic_start_ms": self._delta_ms("t0", "t7"),
            "generation_ms": self._delta_ms("t2", "t8"),
            "playback_complete_ms": self._delta_ms("t0", "t9"),
            "text_prep_ms": self._delta_ms("t0", "t1"),
            # informational, never a substitute for T7:
            "device_accept_ms": self._delta_ms("t5", "t6"),
        }
        # Honest missing reasons, one per absent mark.
        reasons = {
            "t3": "no prefix emitted", "t4": "no PCM decoded",
            "t5": "no PCM handed to consumer", "t5b": "buffer threshold not reached",
            "t6": "no device/consumer callback took samples",
            "t7": "no independent acoustic measurement",
            "t9": "playback not drained",
        }
        missing = {k: reasons[k] for k in reasons if getattr(self, k) is None}
        m["missing"] = missing
        return m

    def row(self) -> dict:
        row = {"run_id": self.run_id, "mode": self.mode,
               "phrase_id": self.phrase_id, "seed": self.seed}
        for k in ("t0", "t1", "t2", "t3", "t4", "t5", "t5b", "t6", "t7", "t8", "t9"):
            row[k] = getattr(self, k)
        row.update(self.metrics())
        row.update(self.extra)
        return row


# --------------------------------------------------------------------------- stats
def pctl(values, q: float):
    values = sorted(float(v) for v in values)
    if not values:
        return None
    k = (len(values) - 1) * q / 100.0
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def summarize(values) -> dict:
    """P50/P90/P95/min/max/runs for measured values; missing count separately."""
    vals = [float(v) for v in values if v is not None]
    missing = sum(1 for v in values if v is None)
    if not vals:
        return {"runs": 0, "missing": missing}
    return {
        "runs": len(vals),
        "missing": missing,
        "p50": pctl(vals, 50),
        "p90": pctl(vals, 90),
        "p95": pctl(vals, 95),
        "min": round(min(vals), 2),
        "max": round(max(vals), 2),
        "mean": round(st.mean(vals), 2),
    }


def summarize_rows(rows: list[dict], fields: tuple[str, ...]) -> dict:
    """Per-field summaries; errors are counted, never silently dropped."""
    return {f: summarize([r.get(f) for r in rows]) for f in fields}


# --------------------------------------------------------------------------- io
def write_json(path: str, payload) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, default=_json_default)
    os.replace(tmp, path)


def _json_default(value):
    if isinstance(value, (np.floating, np.integer)):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    return str(value)


def read_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_csv(path: str, rows: list[dict], fields: list[str]) -> None:
    import csv
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow({k: _csv_value(row.get(k)) for k in fields})


def _csv_value(v):
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, ensure_ascii=False, default=_json_default)[:20000]
    if isinstance(v, (np.floating, np.integer)):
        return v.item()
    return v


def append_csv(path: str, row: dict, fields: list[str]) -> None:
    import csv
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    exists = os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        if not exists:
            w.writeheader()
        w.writerow({k: _csv_value(row.get(k)) for k in fields})
        fh.flush()


# --------------------------------------------------------------------------- resources
def ram_mb() -> float:
    try:
        import psutil
        return round(psutil.Process().memory_info().rss / 2 ** 20, 1)
    except Exception:  # noqa: BLE001
        return 0.0


def vram_stats() -> dict:
    try:
        import torch
        if not torch.cuda.is_available():
            return {}
        return {"vram_allocated_mb": round(torch.cuda.memory_allocated() / 2 ** 20, 1),
                "vram_reserved_mb": round(torch.cuda.memory_reserved() / 2 ** 20, 1),
                "vram_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 2 ** 20, 1),
                "vram_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2 ** 20, 1)}
    except Exception:  # noqa: BLE001
        return {}


def gpu_sample() -> dict:
    """One nvidia-smi sample (utilization + used memory). Cheap enough per run."""
    import subprocess
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=utilization.gpu,memory.used",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5).stdout.strip().splitlines()[0]
        util, mem = [int(x) for x in out.split(",")]
        return {"gpu_util": util, "gpu_mem_used_mb": mem}
    except Exception:  # noqa: BLE001
        return {}


def cpu_util_pct(interval: float = 0.2) -> float | None:
    try:
        import psutil
        return round(psutil.cpu_percent(interval=interval), 1)
    except Exception:  # noqa: BLE001
        return None


def versions() -> dict:
    data = {"python": sys.version.split()[0], "platform": sys.platform}
    try:
        import torch
        data["torch"] = torch.__version__
        data["cuda"] = torch.version.cuda
        data["cuda_available"] = torch.cuda.is_available()
        if torch.cuda.is_available():
            data["gpu"] = torch.cuda.get_device_name(0)
    except Exception:  # noqa: BLE001
        data["torch"] = "unavailable"
    try:
        import transformers
        data["transformers"] = transformers.__version__
    except Exception:  # noqa: BLE001
        data["transformers"] = "unavailable"
    data["model_repo"] = ZONOS3_HF_REPO
    data["model_revision"] = ZONOS3_HF_REVISION
    return data

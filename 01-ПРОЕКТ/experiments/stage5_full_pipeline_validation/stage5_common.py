"""Shared helpers for the Stage 5 full-pipeline validation.

Research harness only - nothing here is imported by the product.
All machine artifacts go under ``OUT_ROOT`` on B:, never into the repository.
"""

from __future__ import annotations

import json
import os
import statistics as st
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.abspath(os.path.join(HERE, "..", ".."))      # 01-ПРОЕКТ
REPO = os.path.abspath(os.path.join(PROJECT, ".."))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW_DIR = os.path.join(OUT_ROOT, "raw")
LOG_DIR = os.path.join(OUT_ROOT, "logs")
AUDIO_DIR = os.path.join(OUT_ROOT, "audio")
MODEL_WORK = os.path.join(OUT_ROOT, "models")

# Pre-existing model stores (no download, no second permanent copy).
USER_HF_HUB = os.path.expanduser(r"~\.cache\huggingface\hub")
BACKUP_HF = r"B:\Auraloom-Backup-2026-12-06\04-models-hf"
BACKUP_HF_HUB = os.path.join(BACKUP_HF, "hub")
ZONOS_HF = r"B:\Auraloom-TTS-Research-2026-12-08\models\hf"

# Product expectations (tools/live_translate.py, tools/model_registry.py).
ASR_ID = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
MT_ID = "Helsinki-NLP/opus-mt-ru-es"
MT_REV_ID = "Helsinki-NLP/opus-mt-es-ru"

# Working model dirs: resolved from the existing user HF cache (default
# product cache). No copy is made.
def find_snapshot(repo_dir: str, required: tuple[str, ...] = ()) -> str:
    snap_root = os.path.join(USER_HF_HUB, repo_dir, "snapshots")
    for snap in sorted(os.listdir(snap_root)):
        full = os.path.join(snap_root, snap)
        if not os.path.isdir(full):
            continue
        names = set()
        ok = True
        for root, _dirs, files in os.walk(full):
            for name in files:
                p = os.path.join(root, name)
                names.add(os.path.relpath(p, full))
                if os.path.getsize(p) <= 0:
                    ok = False
        if ok and all(r in names for r in required):
            return full
    raise RuntimeError(f"no complete snapshot for {repo_dir}")


ASR_SNAPSHOT = find_snapshot(
    "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo", ("model.bin",))
MT_WORK_DIR = find_snapshot(
    "models--Helsinki-NLP--opus-mt-ru-es",
    ("config.json", "pytorch_model.bin", "source.spm", "target.spm", "vocab.json"))
MT_REV_WORK_DIR = find_snapshot(
    "models--Helsinki-NLP--opus-mt-es-ru",
    ("config.json", "pytorch_model.bin", "source.spm", "target.spm", "vocab.json"))

# Stage 4 real speech corpus (RU TTS renders of the frozen corpus, known text).
STAGE4_AUDIO = r"B:\Auraloom-Stage4-Runtime-2026-12-10\audio"
NOISE_DIR = os.path.join(PROJECT, "sounds")


def setup_hf_env(home: str | None = None) -> None:
    """Use an existing HF cache; never download.

    ``home=None`` keeps the product default (``~/.cache/huggingface``),
    which today holds complete ASR/MT snapshots. Zonos runs pass
    ``ZONOS_HF``. No cache is copied.
    """
    if home:
        os.environ["HF_HOME"] = home
        os.environ.pop("HF_HUB_CACHE", None)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"


def pctl(values, q: float):
    values = sorted(float(v) for v in values)
    if not values:
        return None
    k = (len(values) - 1) * q / 100.0
    lo, hi = int(k), min(int(k) + 1, len(values) - 1)
    return round(values[lo] + (values[hi] - values[lo]) * (k - lo), 2)


def summary(values) -> dict:
    values = [float(v) for v in values]
    if not values:
        return {"n": 0}
    return {"n": len(values), "p50": pctl(values, 50), "p90": pctl(values, 90),
            "p95": pctl(values, 95), "min": round(min(values), 2),
            "max": round(max(values), 2), "mean": round(st.mean(values), 2),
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


def process_memory() -> dict:
    try:
        import psutil
        proc = psutil.Process()
        mem = proc.memory_info()
        return {"rss_mb": round(mem.rss / 2**20, 1),
                "vms_mb": round(mem.vms / 2**20, 1),
                "threads": proc.num_threads()}
    except Exception:  # noqa: BLE001
        return {}


def torch_memory() -> dict:
    try:
        import torch
        if not torch.cuda.is_available():
            return {}
        return {"torch_allocated_mb": round(torch.cuda.memory_allocated() / 2**20, 1),
                "torch_reserved_mb": round(torch.cuda.memory_reserved() / 2**20, 1),
                "torch_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / 2**20, 1),
                "torch_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20, 1)}
    except Exception:  # noqa: BLE001
        return {}


def nvidia_smi() -> dict:
    import subprocess
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.total,utilization.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10).stdout.strip().splitlines()[0]
        used, total, util = [float(x) for x in out.split(",")]
        return {"driver_used_mb": int(used), "driver_total_mb": int(total),
                "gpu_util": int(util)}
    except Exception:  # noqa: BLE001
        return {}


def sha256(path: str) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def now_ms() -> float:
    return time.perf_counter() * 1000.0

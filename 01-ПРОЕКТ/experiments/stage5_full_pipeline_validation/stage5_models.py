"""Stage 5 model inventory and provenance.

Scans every local HF cache store for the ASR (faster-whisper large-v3-turbo)
and MT (opus-mt-ru-es / es-ru) models, classifies each snapshot as
complete / incomplete / placeholder, and records sizes plus SHA-256 of key
files. Read-only: nothing is downloaded, moved or duplicated.

Usage (engine venv, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_models.py
"""

from __future__ import annotations

import os

from stage5_full_pipeline_validation import stage5_common as S

STORES = {
    "user_cache": S.USER_HF_HUB,
    "research_cache": os.path.join(S.ZONOS_HF, "hub"),
    "backup_cache": S.BACKUP_HF_HUB,
}
MODELS = {
    "asr": "models--mobiuslabsgmbh--faster-whisper-large-v3-turbo",
    "mt_ru_es": "models--Helsinki-NLP--opus-mt-ru-es",
    "mt_es_ru": "models--Helsinki-NLP--opus-mt-es-ru",
    "tts_zonos": "models--Zyphra--ZONOS3-Mini",
}
# Snapshot files that are not weight-sized metadata but are still required.
CORE_NAMES = ("config.json", "generation_config.json", "tokenizer_config.json",
              "vocab.json", "source.spm", "target.spm", "preprocessor_config.json",
              "tokenizer.json", "vocabulary.json", "model.bin",
              "model.safetensors", "pytorch_model.bin", "params.json")


def inspect_model(store: str, repo_dir: str) -> dict:
    path = os.path.join(store, repo_dir)
    row = {"store": store, "repo_dir": repo_dir, "path": path,
           "present": os.path.isdir(path), "snapshots": []}
    if not row["present"]:
        return row
    snaps_root = os.path.join(path, "snapshots")
    if not os.path.isdir(snaps_root):
        return row
    for snap in sorted(os.listdir(snaps_root)):
        snap_dir = os.path.join(snaps_root, snap)
        if not os.path.isdir(snap_dir):
            continue
        files = []
        complete = True
        for root, _dirs, names in os.walk(snap_dir):
            for name in sorted(names):
                full = os.path.join(root, name)
                rel = os.path.relpath(full, snap_dir)
                try:
                    size = os.path.getsize(full)
                except OSError:
                    size = -1
                entry = {"rel": rel, "size": size}
                if size <= 0:
                    complete = False
                    entry["placeholder"] = True
                elif name in CORE_NAMES or rel.endswith(".pth"):
                    entry["sha256"] = S.sha256(full)
                files.append(entry)
        row["snapshots"].append({
            "commit": snap,
            "path": snap_dir,
            "file_count": len(files),
            "total_bytes": sum(f["size"] for f in files if f["size"] > 0),
            "zero_byte_files": [f["rel"] for f in files if f["size"] <= 0],
            "complete": complete and bool(files),
            "files": files,
        })
    return row


def main() -> int:
    result = {"stores": STORES, "models": {}}
    for model_key, repo_dir in MODELS.items():
        result["models"][model_key] = [
            inspect_model(store, repo_dir) for store in STORES.values()]
    S.write_json(os.path.join(S.RAW_DIR, "model_inventory.json"), result)

    lines = []
    for model_key, rows in result["models"].items():
        for row in rows:
            if not row["present"]:
                continue
            for snap in row["snapshots"]:
                lines.append(
                    f"{model_key:9s} {os.path.basename(row['store']):14s} "
                    f"{snap['commit'][:12]} complete={snap['complete']} "
                    f"bytes={snap['total_bytes']} zero={len(snap['zero_byte_files'])}")
    text = "\n".join(lines)
    print(text)
    with open(os.path.join(S.RAW_DIR, "model_inventory_summary.txt"), "w",
              encoding="utf-8") as fh:
        fh.write(text + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

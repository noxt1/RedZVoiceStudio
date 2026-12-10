"""Publish sanitized Stage 5 machine results into the repository.

Reads the raw artifacts on B:, removes every free-text field (recognized
Russian text, Spanish translation, back-translation), and writes metrics-only
JSON into ``results/``. Also writes the SHA-256 manifest of the B: artifacts.
No transcript ever enters the repository.

Usage (any interpreter, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_publish.py
"""

from __future__ import annotations

import hashlib
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")
RAW = os.path.join(OUT_ROOT, "raw")
RESULTS = os.path.join(HERE, "results")

TEXT_KEYS = {"text", "asr_text", "mt_text", "back_translation", "ref", "phrase",
             "translation", "recognized", "source_text"}


def sanitize(obj):
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items() if k not in TEXT_KEYS}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return obj


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    os.makedirs(RESULTS, exist_ok=True)
    published = {}
    for name in ("model_inventory_summary.txt", "vad_endpoint.json",
                 "asr_mt_e2e.json", "playback_preroll.json",
                 "latency_budget.json", "memory_stability.json",
                 "physical_t7_route.json", "r03_stress_postfix.json"):
        path = os.path.join(RAW, name)
        if not os.path.exists(path):
            continue
        if name.endswith(".json"):
            with open(path, encoding="utf-8") as fh:
                payload = sanitize(json.load(fh))
            out = os.path.join(RESULTS, name)
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
        else:
            out = os.path.join(RESULTS, name)
            with open(path, encoding="utf-8") as src, \
                    open(out, "w", encoding="utf-8") as dst:
                dst.write(src.read())
        published[name] = {"repo_file": os.path.relpath(out, HERE),
                           "raw_sha256": sha256(path)}

    manifest = {}
    for root, _dirs, files in os.walk(OUT_ROOT):
        if os.path.commonpath([root, os.path.join(OUT_ROOT, "models")]) == \
                os.path.join(OUT_ROOT, "models"):
            continue
        for name in sorted(files):
            path = os.path.join(root, name)
            manifest[os.path.relpath(path, OUT_ROOT)] = {
                "size": os.path.getsize(path), "sha256": sha256(path)}
    with open(os.path.join(RESULTS, "ARTIFACTS_SHA256.json"), "w",
              encoding="utf-8") as fh:
        json.dump({"root": OUT_ROOT, "artifacts": manifest,
                   "published": published}, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: v["repo_file"] for k, v in published.items()},
                     ensure_ascii=False, indent=2))
    print(f"artifacts hashed: {len(manifest)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

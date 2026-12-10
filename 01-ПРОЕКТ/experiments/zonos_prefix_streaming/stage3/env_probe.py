"""Record the exact model identity and runtime versions used by Stage 3.

Research only. Writes ``stage3/results/model_environment.json``:
model repo/revision/snapshot, file hashes, weight sizes, reference signature,
Python/PyTorch/Transformers/CUDA versions, generation config.

Usage (engine python):  python stage3/env_probe.py
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EXPERIMENT = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, EXPERIMENT)

import stage3_common as S3  # noqa: E402
from proto_prefix import load_backend  # noqa: E402


def main() -> int:
    backend, load_ms, warm = load_backend()
    payload = {
        "environment": S3.versions(),
        "model": {
            "repo": S3.ZONOS3_HF_REPO,
            "revision": backend.revision,
            "snapshot": backend.snapshot,
            "revision_policy": backend.revision_policy,
            "fingerprint": backend.fingerprint,
            "reference": backend.reference,
            "reference_sig": backend.reference_sig,
            "reference_seconds": backend.reference_seconds,
            "generation_config": dict(backend.model.config.generation),
        },
        "load_ms": load_ms,
        "warmup": warm,
        "downloads": "none - local snapshot only",
    }
    out = os.path.join(S3.RESULTS_DIR, "model_environment.json")
    S3.write_json(out, payload)
    print("written", out, flush=True)
    print("revision", backend.revision, "snapshot", os.path.basename(backend.snapshot or ""),
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

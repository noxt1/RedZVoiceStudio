"""De-biased cold starts: rotate which mode runs first after each reload.

The main benchmark measures cold starts in a fixed mode order, so the first
mode after a reload pays the JIT/capture cost. Here every cycle rotates the
order and the position is recorded, so "first after reload" is separable from
"warm process".

Usage (zonos-venv Python, from ``01-ПРОЕКТ``):
    python experiments/stage4_runtime_validation/stage4_cold.py
"""
from __future__ import annotations

import json
import os

from stage4_runtime_validation import stage4_common as S
from stage4_runtime_validation.stage4_bench import run_one


def main() -> int:
    S.setup_env()
    shared = S.SharedModel()
    adapter = S.make_backend(shared, "prefix")
    artifact = adapter.prepare_conditioning(S.reference_input())
    adapter.load(artifact)
    adapter.warmup("ru")  # pay the first compile once, outside the cold cycles
    del adapter
    phrase = S.corpus()[0]
    modes = ["prefix", "streaming", "baseline"]
    rows = []
    adapters = {}
    for cycle in range(3):
        order = modes[cycle % 3:] + modes[:cycle % 3]
        adapters = {}
        shared.lm, shared.assets = None, None
        import gc
        import torch
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        shared.ensure()
        adapters = {mode: S.make_backend(shared, mode) for mode in modes}
        for mode in modes:
            adapters[mode].load(artifact)
        for position, mode in enumerate(order):
            row, _ = run_one(adapters[mode], phrase, 2000 + cycle)
            row.update({"cycle": cycle, "position": position,
                        "first_after_reload": position == 0,
                        "load_ms": round(shared.load_ms, 1)})
            rows.append(row)
        print(f"cycle {cycle + 1}/3 done", flush=True)
    by_mode = {}
    for mode in modes:
        mode_rows = [r for r in rows if r["mode"] == mode]
        by_mode[mode] = {
            "n": len(mode_rows),
            "ttfa_ms": S.summary(r["ttfa_ms"] for r in mode_rows
                                 if r["ttfa_ms"] is not None),
            "ttfa_first_after_reload": S.summary(
                r["ttfa_ms"] for r in mode_rows
                if r["first_after_reload"] and r["ttfa_ms"] is not None),
            "ttfa_not_first": S.summary(
                r["ttfa_ms"] for r in mode_rows
                if not r["first_after_reload"] and r["ttfa_ms"] is not None),
            "load_ms": S.summary(r["load_ms"] for r in mode_rows),
        }
    result = {"rows": rows, "by_mode": by_mode,
              "phrases": [phrase["id"]],
              "note": "one short phrase per mode per cycle; order rotated"}
    S.write_json(os.path.join(S.RAW_DIR, "cold_rotated.json"), result)
    print(json.dumps(by_mode, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

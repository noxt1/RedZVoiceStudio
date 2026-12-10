"""Print the Stage 3.1 T7 aggregate as Markdown tables (research only).

Usage:
  python stage3/stage3_1_summarize_t7.py --json B:\\...\\t7_aggregate.json
"""

from __future__ import annotations

import argparse
import json

METRICS = ("t7_latency_ms", "t7_minus_t5_ms", "t7_minus_t5b_ms",
           "t7_minus_t6_ms", "ttfa_ms", "first_pcm_ready_ms", "preroll_ms",
           "device_delay_ms", "det_peak", "clock_resid_p95_ms")


def fmt(st: dict) -> str:
    if not st.get("runs"):
        return "n/a"
    return (f"{st['p50']} / {st['p90']} / {st['p95']} / {st['min']} / {st['max']}"
            f" (n={st['runs']}, miss={st['missing']})")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True)
    args = ap.parse_args()
    with open(args.json, encoding="utf-8") as fh:
        agg = json.load(fh)
    print("| group | runs | failed det | errors | underruns | dropped |")
    print("|---|---|---|---|---|---|")
    for label, g in agg["groups"].items():
        print(f"| {label} | {g['count']} | {g['failed_detections']} | "
              f"{g['errors']} | {g['underruns']} | {g['dropped']} |")
    print()
    print("P50 / P90 / P95 / min / max (ms unless noted)")
    print()
    print("| group | " + " | ".join(METRICS) + " |")
    print("|---" * (len(METRICS) + 1) + "|")
    for label, g in agg["groups"].items():
        cells = [fmt(g["metrics"].get(m, {})) for m in METRICS]
        print(f"| {label} | " + " | ".join(cells) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Component breakdown of T7-T0 from the Stage 3.1 raw CSV (research only).

Every detected run satisfies, by construction:
  T7-T0 = (T2-T0) + (T3-T2) + (T4-T3) + (T5-T4) + (T5b-T5) + (T6-T5b) + (T7-T6)
This script prints the median of each component (medians are not additive;
the median of the per-run sum is printed as a check).
"""
from __future__ import annotations

import argparse
import csv
import statistics as st


def med(vals):
    vals = [v for v in vals if v is not None]
    return round(st.median(vals), 1) if vals else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    args = ap.parse_args()
    rows = list(csv.DictReader(open(args.csv, encoding="utf-8")))
    for mode in ("prefix", "baseline"):
        for bucket in ("short", "medium", "long"):
            sel = [r for r in rows if r["mode"] == mode and r["bucket"] == bucket
                   and r["t7"] not in ("", None)]
            if not sel:
                continue
            def g(k):
                return [float(r[k]) for r in sel if r[k] not in ("", None)]
            comp = {
                "T2-T0 (request->LM start)": med([float(r["t2"]) - float(r["t0"]) for r in sel]),
                "T3-T2 (TTFA)": med([(float(r["t3"]) - float(r["t2"])) * 1000 for r in sel]),
                "T4-T3 (decode->PCM)": med([(float(r["t4"]) - float(r["t3"])) * 1000 for r in sel]),
                "T5-T4 (queue)": med([(float(r["t5"]) - float(r["t4"])) * 1000 for r in sel]),
                "T5b-T5 (pre-roll wait)": med([(float(r["t5b"]) - float(r["t5"])) * 1000 for r in sel]),
                "T6-T5b (device start)": med([(float(r["t6"]) - float(r["t5b"])) * 1000 for r in sel]),
                "T7-T6 (acoustic leg)": med(g("t7_minus_t6_ms")),
                "T7-T0 (sum median)": med(g("t7_latency_ms")),
            }
            print(f"{mode}/{bucket} n={len(sel)}")
            for k, v in comp.items():
                print(f"   {k:32s} {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

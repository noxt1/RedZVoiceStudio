"""Analyze the 60-minute memory attribution run (2026-12-11).

Reads the raw CSV/JSON produced by ``attribution.py`` from B: and prints
markdown tables for the report: per-source deltas, phase slopes, 5-minute
window medians, sawtooth (jump/drop) events, plateau test and cancellation
probes. It does not decide anything by itself: it prints the numbers and a
conservative plateau criterion, the verdict is written by a human/agent.

Run with any Python 3.12 (stdlib only):
    python analyze_attribution.py --new B:\\Auraloom-Memory-Attribution-2026-12-11\\new_60min.json
"""

from __future__ import annotations

import argparse
import csv
import json
import os

KEYS = ("rss_mb", "private_mb", "cuda_reserved_mb", "cuda_allocated_mb",
        "traced_mb")


def load_json(path: str) -> dict:
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def load_csv(path: str) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            parsed = {}
            for key, value in row.items():
                if value == "":
                    continue
                try:
                    parsed[key] = float(value)
                except ValueError:
                    parsed[key] = value
            rows.append(parsed)
    return rows


def slope(rows: list[dict], key: str) -> float:
    points = [(r["t_s"], r[key]) for r in rows
              if key in r and isinstance(r.get(key), float)]
    n = len(points)
    if n < 3:
        return 0.0
    mx = sum(t for t, _ in points) / n
    my = sum(v for _, v in points) / n
    denom = sum((t - mx) ** 2 for t, _ in points)
    if denom == 0:
        return 0.0
    return sum((t - mx) * (v - my) for t, v in points) / denom * 60.0


def windows(rows: list[dict], key: str, size: float = 300.0) -> list[dict]:
    if not rows:
        return []
    out = []
    start = 0.0
    end = rows[-1]["t_s"]
    while start <= end:
        values = sorted(r[key] for r in rows
                        if start <= r["t_s"] < start + size and key in r
                        and isinstance(r.get(key), float))
        if values:
            out.append({"window": f"{int(start)}-{int(start + size)}",
                        "n": len(values),
                        "median": round(values[len(values) // 2], 1),
                        "min": round(values[0], 1),
                        "max": round(values[-1], 1)})
        start += size
    return out


def sawtooth(rows: list[dict], key: str = "private_mb",
             threshold: float = 50.0) -> dict:
    """Jumps and drops larger than threshold: the repeated release pattern."""
    events = []
    for previous, current in zip(rows, rows[1:]):
        if key not in previous or key not in current:
            continue
        change = current[key] - previous[key]
        if abs(change) >= threshold:
            events.append({"t_s": current["t_s"],
                           "delta_mb": round(change, 1),
                           "value_mb": round(current[key], 1),
                           "phase": current.get("phase", "")})
    drops = [e for e in events if e["delta_mb"] < 0]
    rises = [e for e in events if e["delta_mb"] > 0]
    return {"rises": len(rises), "drops": len(drops),
            "rise_mb": round(sum(e["delta_mb"] for e in rises), 1),
            "drop_mb": round(sum(e["delta_mb"] for e in drops), 1),
            "drop_median_mb": (sorted(-e["delta_mb"] for e in drops)
                               [len(drops) // 2] if drops else None),
            "floor_first": drops[0]["value_mb"] if drops else None,
            "floor_last": drops[-1]["value_mb"] if drops else None,
            "events": events[-40:]}


def plateau_test(rows: list[dict], key: str = "private_mb",
                 last_minutes: float = 15.0) -> dict:
    if not rows:
        return {}
    end = rows[-1]["t_s"]
    tail = [r for r in rows if r["t_s"] >= end - last_minutes * 60]
    earlier = [r for r in rows if r["t_s"] < end - last_minutes * 60]
    tail_slope = slope(tail, key)
    earlier_slope = slope(earlier, key)
    tail_windows = windows(tail, key)
    medians = [w["median"] for w in tail_windows]
    spread = (max(medians) - min(medians)) if medians else None
    # Conservative: a plateau needs a near-zero tail slope, a decay against
    # the earlier slope, and no monotonic window trend larger than noise.
    reached = (spread is not None and abs(tail_slope) < 1.0
               and abs(tail_slope) < 0.25 * abs(earlier_slope)
               and spread < 15.0)
    return {"key": key, "last_minutes": last_minutes,
            "tail_slope_mb_per_min": round(tail_slope, 3),
            "earlier_slope_mb_per_min": round(earlier_slope, 3),
            "tail_window_medians": medians, "tail_window_spread_mb": spread,
            "plateau_reached": reached}


def table(rows: list[dict], columns: list[str]) -> str:
    if not rows:
        return "_(no rows)_"
    lines = ["| " + " | ".join(columns) + " |",
             "|" + "|".join("---" for _ in columns) + "|"]
    for row in rows:
        lines.append("| " + " | ".join(str(row.get(c, "")) for c in columns)
                     + " |")
    return "\n".join(lines)


def report_new(data: dict, rows: list[dict]) -> None:
    print(f"\n## New engine: {data.get('tag')} "
          f"({data.get('counters')})\n")
    phases = {}
    for row in rows:
        phases.setdefault(row.get("phase"), []).append(row)
    phase_rows = []
    for phase, items in phases.items():
        phase_rows.append({
            "phase": phase, "n": len(items),
            "t_span_s": f"{items[0]['t_s']:.0f}-{items[-1]['t_s']:.0f}",
            "rss_first": items[0].get("rss_mb"),
            "rss_last": items[-1].get("rss_mb"),
            "private_first": items[0].get("private_mb"),
            "private_last": items[-1].get("private_mb"),
            "cuda_res_first": items[0].get("cuda_reserved_mb"),
            "cuda_res_last": items[-1].get("cuda_reserved_mb"),
            "traced_first": items[0].get("traced_mb"),
            "traced_last": items[-1].get("traced_mb"),
        })
    print(table(phase_rows, ["phase", "n", "t_span_s", "rss_first",
                             "rss_last", "private_first", "private_last",
                             "cuda_res_first", "cuda_res_last",
                             "traced_first", "traced_last"]))
    print("\n### Slopes (MB/min, least squares on raw samples)\n")
    slope_rows = []
    for phase, items in phases.items():
        if phase in ("warmup",) or len(items) < 5:
            continue
        slope_rows.append({"phase": phase,
                           **{key: round(slope(items, key), 3)
                              for key in KEYS}})
    print(table(slope_rows, ["phase", *KEYS]))
    print("\n### 5-minute window medians (load phase)\n")
    load = phases.get("load", [])
    window_rows = []
    for key in ("private_mb", "rss_mb", "cuda_reserved_mb", "traced_mb"):
        for window in windows(load, key):
            window_rows.append({"key": key, **window})
    print(table(window_rows, ["key", "window", "n", "median", "min", "max"]))
    print("\n### Plateau test (load phase, last 15 min)\n")
    for key in ("private_mb", "rss_mb", "cuda_reserved_mb", "traced_mb"):
        print(f"- {key}: {json.dumps(plateau_test(load, key), ensure_ascii=False)}")
    print("\n### Sawtooth on Private Bytes\n")
    print(json.dumps(sawtooth(rows), ensure_ascii=False, indent=1)[:3000])
    print("\n### Attribution summary (from JSON)\n")
    print(json.dumps({"attribution": data.get("attribution"),
                      "residual_estimate_mb": data.get(
                          "residual_estimate_mb"),
                      "trim_idle": data.get("trim_idle")},
                     ensure_ascii=False, indent=1)[:4000])
    print("\n### Cancel probes\n")
    probes = [event for event in data.get("events", [])
              if event.get("event") == "cancel_probe"]
    print(table(probes, ["direction", "mid_zonos_generation",
                         "zonos_generate_active_at_cancel", "active_at_cancel",
                         "discarded_queued", "quiesced", "quiesce_s",
                         "processed_delta", "cancelled_delta", "chunks_delta",
                         "other_direction_processed_delta"]))


def report_old(data: dict, rows: list[dict]) -> None:
    print(f"\n## Old engine control: {data.get('tag')} "
          f"({data.get('commands')} commands)\n")
    print(table([{"metric": row["window"], **{key: row["median"]
                                              for key in ("rss_mb",
                                                          "private_mb")}}
                 for row in windows(rows, "rss_mb")],
                ["metric", "rss_mb", "private_mb"]))
    print("\nSlopes MB/min: "
          f"rss={slope(rows, 'rss_mb'):.3f} "
          f"private={slope(rows, 'private_mb'):.3f}")
    print("\nEngine-reported stats (last 5):")
    print(json.dumps((data.get("engine_stats") or [])[-5:],
                     ensure_ascii=False, indent=1)[:2500])


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--new", default=r"B:\Auraloom-Memory-Attribution-2026-12-11\new_60min.json")
    parser.add_argument("--old", default=r"B:\Auraloom-Memory-Attribution-2026-12-11\old_12min.json")
    args = parser.parse_args()
    if os.path.isfile(args.new):
        data = load_json(args.new)
        report_new(data, load_csv(data["csv"]))
    if os.path.isfile(args.old):
        data = load_json(args.old)
        report_old(data, load_csv(data["csv"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

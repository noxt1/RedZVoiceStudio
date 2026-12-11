"""Analysis for the ASR memory-attribution runs (2026-12-11).

Two jobs:

1. Re-check an existing 60-minute attribution CSV (the +1.88 MB/min claim):
   exact phase intervals, least-squares slopes, 5-minute window minima and
   medians, a trough-to-trough fit, and the active / drain / idle split.
2. Summarise the ASR-only run: same statistics plus the native-probe view
   (32 MB write-combined region pool, residency, locked memory, heap,
   VRAM) aligned to the harness timeline.

Usage (engine venv):
    python analyze_asr_memory.py --harness-csv B:\\...\\asr_50min_2026-12-11.csv ^
        --probe-csv B:\\...\\asr_native.csv ^
        --events B:\\...\\asr_native_region_events.jsonl
    python analyze_asr_memory.py --harness-csv B:\\Auraloom-Memory-Attribution-2026-12-11\\new_60min.csv --recheck
"""

from __future__ import annotations

import argparse
import csv
import json
import statistics


def read_csv(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as handle:
        return [{k: (float(v) if v not in ("", None) else None) if k not in
                 ("phase", "wall") else v
                 for k, v in row.items()} for row in csv.DictReader(handle)]


def slope(rows: list[dict], key: str) -> float:
    points = [(r["t_s"], r[key]) for r in rows if r.get(key) is not None]
    if len(points) < 3:
        return 0.0
    mx = sum(t for t, _ in points) / len(points)
    my = sum(v for _, v in points) / len(points)
    denom = sum((t - mx) ** 2 for t, _ in points)
    return 0.0 if denom == 0 else (
        sum((t - mx) * (v - my) for t, v in points) / denom * 60.0)


def windows(rows: list[dict], key: str, span: int = 300) -> list[dict]:
    result = []
    if not rows:
        return result
    start = 0.0
    end = rows[-1]["t_s"]
    while start <= end:
        values = sorted(r[key] for r in rows
                        if start <= r["t_s"] < start + span
                        and r.get(key) is not None)
        if values:
            result.append({"window": f"{int(start)}-{int(start + span)}",
                           "n": len(values),
                           "median": round(statistics.median(values), 1),
                           "min": round(values[0], 1),
                           "max": round(values[-1], 1)})
        start += span
    return result


def troughs(rows: list[dict], key: str = "private_mb",
            min_drop: float = 40.0) -> list[tuple[float, float]]:
    """Return (t, value) right after every drop of at least min_drop."""
    out = []
    previous = None
    for row in rows:
        value = row.get(key)
        if value is None:
            continue
        if previous is not None and value - previous <= -min_drop:
            out.append((row["t_s"], value))
        previous = value
    return out


def phase_stats(rows: list[dict], name: str) -> dict:
    if not rows:
        return {"phase": name, "n": 0}
    return {
        "phase": name, "n": len(rows),
        "t_first": rows[0]["t_s"], "t_last": rows[-1]["t_s"],
        "private_first": rows[0]["private_mb"],
        "private_last": rows[-1]["private_mb"],
        "private_min": min(r["private_mb"] for r in rows),
        "private_max": max(r["private_mb"] for r in rows),
        "private_slope_ls": round(slope(rows, "private_mb"), 3),
        "ws_first": rows[0]["working_set_mb"],
        "ws_last": rows[-1]["working_set_mb"],
        "ws_slope_ls": round(slope(rows, "working_set_mb"), 3),
    }


def recheck_old(path: str) -> dict:
    rows = read_csv(path)
    phases: dict[str, list[dict]] = {}
    for row in rows:
        phases.setdefault(row["phase"], []).append(row)
    result = {"csv": path, "rows": len(rows),
              "t_last": rows[-1]["t_s"], "phases": {}}
    for name in ("load", "cancel", "drain", "release"):
        result["phases"][name] = phase_stats(phases.get(name, []), name)
    load = phases.get("load", [])
    result["load_windows_private"] = windows(load, "private_mb")
    result["load_windows_rss"] = windows(load, "rss_mb")
    tr = troughs(load)
    result["load_troughs"] = {"n": len(tr), "first": tr[0] if tr else None,
                              "last": tr[-1] if tr else None,
                              "slope_mb_per_min": round(
                                  _fit_slope(tr), 3) if len(tr) > 2 else None}
    all_tr = troughs(rows)
    result["all_troughs"] = {"n": len(all_tr),
                             "first": all_tr[0] if all_tr else None,
                             "last": all_tr[-1] if all_tr else None,
                             "slope_mb_per_min": round(
                                 _fit_slope(all_tr), 3) if len(all_tr) > 2 else None}
    # exact arithmetic of the quoted claim: first and last 5-min window minima
    win_min = [w["min"] for w in result["load_windows_private"]]
    result["quoted_check"] = {
        "first_min": win_min[0] if win_min else None,
        "last_min": win_min[-1] if win_min else None,
        "delta_mb": round(win_min[-1] - win_min[0], 1) if len(win_min) > 1 else None,
        "interval_between_window_starts_min": 5 * (len(win_min) - 1),
        "mb_per_min": round((win_min[-1] - win_min[0])
                            / (5 * (len(win_min) - 1)), 3)
        if len(win_min) > 1 else None,
    }
    return result


def _fit_slope(points: list[tuple[float, float]]) -> float:
    if len(points) < 3:
        return 0.0
    mx = sum(t for t, _ in points) / len(points)
    my = sum(v for _, v in points) / len(points)
    denom = sum((t - mx) ** 2 for t, _ in points)
    if denom == 0:
        return 0.0
    return sum((t - mx) * (v - my) for t, v in points) / denom * 60.0


def align_probe(harness: list[dict], probe: list[dict]) -> float:
    """Find the probe->harness time offset by matching private_mb series."""
    best = (1e18, 0.0)
    for offset in [x * 0.5 for x in range(-360, 721)]:
        diffs = []
        for row in harness[::10]:
            t = row["t_s"] - offset
            near = min(probe, key=lambda p: abs(p["t_s"] - t))
            if abs(near["t_s"] - t) <= 1.5:
                diffs.append(abs(near["private_mb"] - row["private_mb"]))
        if len(diffs) > 20:
            score = sum(diffs) / len(diffs)
            if score < best[0]:
                best = (score, offset)
    return best[1]


def probe_summary(path: str, events_path: str | None,
                  harness_offset: float | None) -> dict:
    rows = read_csv(path)
    result = {"csv": path, "rows": len(rows),
              "t_first": rows[0]["t_s"], "t_last": rows[-1]["t_s"],
              "private_first": rows[0]["private_mb"],
              "private_last": rows[-1]["private_mb"],
              "private_min": min(r["private_mb"] for r in rows),
              "private_max": max(r["private_mb"] for r in rows),
              "private_slope_ls": round(slope(rows, "private_mb"), 3),
              "ws_slope_ls": round(slope(rows, "working_set_mb"), 3),
              "region_scan_ms_p50": round(statistics.median(
                  r["region_scan_ms"] for r in rows
                  if r.get("region_scan_ms") is not None), 0),
              "big_locked_mb_max": max(
                  (r.get("big_locked_mb") or 0) for r in rows),
              "big_resident_mb_max": max(
                  (r.get("big_resident_mb") or 0) for r in rows),
              "heap_committed_mb_max": max(
                  (r.get("heap_committed_mb") or 0) for r in rows),
              "heap_blocks_max": max(
                  (r.get("heap_blocks") or 0) for r in rows),
              "vram_process_mb_max": max(
                  (r.get("vram_process_used_mb") or 0) for r in rows),
              "vram_device_mb_min": min(
                  (r.get("vram_device_used_mb") or 1e9) for r in rows),
              "vram_device_mb_max": max(
                  (r.get("vram_device_used_mb") or 0) for r in rows),
              "windows_private": windows(rows, "private_mb"),
              }
    if events_path:
        events = [json.loads(line) for line in open(events_path,
                                                   encoding="utf-8")
                  if line.strip()]
        pool = [e for e in events if e["size"] == 32 * 2 ** 20
                and e["protect"] == 1028]
        result["events_total"] = len(events)
        result["wc32_events"] = len(pool)
        result["wc32_appear"] = sum(1 for e in pool if e["kind"] == "appear")
        result["wc32_disappear"] = sum(1 for e in pool
                                      if e["kind"] == "disappear")
        result["wc32_distinct_bases"] = len({e["base"] for e in pool})
        result["wc32_resident_nonzero"] = sum(
            1 for e in pool if (e.get("resident_mb") or 0) > 0)
        result["wc32_locked_nonzero"] = sum(
            1 for e in pool if (e.get("locked_mb") or 0) > 0)
        result["wc32_median_live"] = _median_live(pool, 32 * 2 ** 20)
        sizes = {}
        for event in events:
            key = round(event["size"] / 2 ** 20, 1)
            sizes[key] = sizes.get(key, 0) + 1
        result["event_sizes_mb_top"] = sorted(
            sizes.items(), key=lambda kv: -kv[1])[:10]
    if harness_offset is not None:
        result["harness_offset_s"] = harness_offset
    return result


def _median_live(events: list[dict], size: int) -> float:
    live = set()
    samples = []
    for event in events:
        if event["kind"] == "appear":
            live.add(event["base"])
        elif event["kind"] == "disappear":
            live.discard(event["base"])
        samples.append(len(live))
    return statistics.median(samples) if samples else 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--harness-csv", required=True)
    parser.add_argument("--probe-csv")
    parser.add_argument("--events")
    parser.add_argument("--recheck", action="store_true",
                        help="verify a previous run's quoted arithmetic")
    parser.add_argument("--out")
    args = parser.parse_args()

    if args.recheck:
        result = recheck_old(args.harness_csv)
    else:
        harness = read_csv(args.harness_csv)
        phases: dict[str, list[dict]] = {}
        for row in harness:
            phases.setdefault(row["phase"], []).append(row)
        result = {"harness_csv": args.harness_csv,
                  "phases": {name: phase_stats(rows, name)
                             for name, rows in phases.items()},
                  "load_windows_private": windows(phases.get("load", []),
                                                  "private_mb"),
                  "load_troughs": {},
                  "probe": None}
        tr = troughs(phases.get("load", []))
        result["load_troughs"] = {
            "n": len(tr), "first": tr[0] if tr else None,
            "last": tr[-1] if tr else None,
            "slope_mb_per_min": round(_fit_slope(tr), 3)}
        if args.probe_csv:
            probe = read_csv(args.probe_csv)
            offset = align_probe(harness, probe)
            result["probe"] = probe_summary(args.probe_csv, args.events,
                                           offset)
    text = json.dumps(result, ensure_ascii=False, indent=1)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

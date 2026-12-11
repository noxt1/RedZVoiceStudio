"""Merge the native-probe segments into one timeline (ASR memory attribution).

The long run used two probe segments (the first probe was stopped after the
cross-process heap walk proved too slow).  Each segment is aligned to the
harness clock by wall time, then the live count of 32 MB write-combined
regions is compared with the harness Private Bytes per 5-minute window.

Usage (engine venv):
    python pool_timeline.py --out-dir B:\\Auraloom-ASR-Memory-Attribution-2026-12-11
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import statistics
from datetime import datetime

HARNESS_T0_WALL = "2026-12-11T23:38:53+03:00"  # measured_start in the events JSONL


def parse_wall(text: str) -> datetime:
    return datetime.fromisoformat(text)


def read_probe(csv_path: str, events_path: str, t0: datetime) -> dict:
    rows = list(csv.DictReader(open(csv_path, encoding="utf-8")))
    offset = (parse_wall(rows[0]["wall"]) - t0).total_seconds()
    events = [json.loads(line) for line in open(events_path, encoding="utf-8")
              if line.strip()]
    wc = [e for e in events if e["size"] == 32 * 2 ** 20
          and e["protect"] == 1028 and e["type"] == 131072]
    live = set()
    timeline = []
    for event in wc:
        if event["kind"] == "appear":
            live.add(event["base"])
        else:
            live.discard(event["base"])
        timeline.append((event["t_s"] + offset, len(live)))
    locked = [e for e in events if (e.get("locked_mb") or 0) > 0]
    resident = [e for e in events if (e.get("resident_mb") or 0) > 0]
    return {"csv": csv_path, "events": events_path, "offset_s": offset,
            "private": [(round(float(r["t_s"]) + offset, 1),
                         float(r["private_mb"]))
                        for r in rows if r["private_mb"]],
            "wc32": timeline, "locked_events": locked[:20],
            "resident_events": resident[:20],
            "wc_sizes": dict(collections.Counter(
                e["size"] // 2 ** 20 for e in events
                if e["protect"] == 1028 and e["type"] == 131072))}


def window_stats(pairs: list[tuple[float, float]], span: int = 300) -> list[dict]:
    out = []
    if not pairs:
        return out
    start = 0
    end = max(t for t, _ in pairs)
    while start <= end:
        values = sorted(v for t, v in pairs if start <= t < start + span)
        if values:
            out.append({"window": f"{start}-{start + span}",
                        "n": len(values),
                        "min": round(values[0], 1),
                        "median": round(statistics.median(values), 1),
                        "max": round(values[-1], 1)})
        start += span
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--harness-csv",
                        default=None)
    args = parser.parse_args()
    root = args.out_dir
    t0 = parse_wall(HARNESS_T0_WALL)
    seg1 = read_probe(f"{root}\\asr_native__seg1.csv",
                      f"{root}\\asr_native_region_events__seg1.jsonl", t0)
    seg2 = read_probe(f"{root}\\asr_native2.csv",
                      f"{root}\\asr_native2_region_events.jsonl", t0)
    result = {"harness_t0_wall": HARNESS_T0_WALL,
              "segments": [
                  {"csv": seg["csv"], "offset_s": seg["offset_s"],
                   "wc32_windows": window_stats(seg["wc32"]),
                   "private_windows": window_stats(seg["private"]),
                   "wc_sizes_mb": seg["wc_sizes"],
                   "locked_events": len(seg["locked_events"]),
                   "resident_events": len(seg["resident_events"]),
                   "locked_sample": seg["locked_events"][:3]}
                  for seg in (seg1, seg2)]}
    harness_csv = args.harness_csv or f"{root}\\asr_50min_2026-12-11.csv"
    harness = list(csv.DictReader(open(harness_csv, encoding="utf-8")))
    result["harness_private_windows"] = window_stats(
        [(float(r["t_s"]), float(r["private_mb"])) for r in harness
         if r["private_mb"]])
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

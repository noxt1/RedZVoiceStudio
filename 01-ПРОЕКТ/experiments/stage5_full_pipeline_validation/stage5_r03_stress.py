"""Stage 5 Direction E: R-03 stress harness.

Repeats the exact scenario that R-03 implicates - ``LiveEngine`` peer
segmentation with ``_segment_worker`` threads - many times in one process,
dropping each engine afterwards, and reports live thread counts. A crash here
is the 0xC0000005 reproduction; a growing ``auraloom-segment`` count is the
thread leak.

Run with the product interpreter, offscreen Qt, from ``01-ПРОЕКТ``::

    python experiments/stage5_full_pipeline_validation/stage5_r03_stress.py --rounds 200
"""

from __future__ import annotations

import argparse
import gc
import json
import os
import sys
import threading
import time

import numpy as np

PROJECT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for path in (os.path.join(PROJECT, "app"), os.path.join(PROJECT, "app", "qtapp"),
             os.path.join(PROJECT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)

OUT_ROOT = os.environ.get("AURALOOM_STAGE5_OUT",
                          r"B:\Auraloom-Stage5-Runtime-2026-12-11")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=200)
    ap.add_argument("--shutdown", action="store_true",
                    help="call LiveEngine.shutdown() when dropping each engine")
    ap.add_argument("--out", default=os.path.join(OUT_ROOT, "raw", "r03_stress.json"))
    args = ap.parse_args()
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication
    app = QCoreApplication.instance() or QCoreApplication([])
    from unittest import mock
    from live_engine import LiveEngine

    rows = []
    t0 = time.perf_counter()
    for round_no in range(args.rounds):
        live = LiveEngine()
        sent = []
        translator = mock.Mock()
        translator.ready = True
        translator.send_peer_pcm = lambda pcm, sr, last=True, phrase=None: (
            sent.append((len(pcm), sr)) or True)
        translator.last_send_error = ""
        live._translator = translator
        sr, block = 48000, 0.1
        block_len = int(sr * block)
        for i in range(15):
            level = 0.03 if i % 3 == 0 else 0.3
            data = (np.full(block_len, level, dtype=np.float32) * 32767)
            live._on_loopback_pcm(data.astype(np.int16).tobytes(), sr)
            app.processEvents()
        live._on_loopback_pcm(b"\x00\x00" * int(sr * 1.4), sr)
        live._seg_queue.join()
        if args.shutdown:
            live.shutdown()
            if live._seg_worker is not None:
                live._seg_worker.join(timeout=2.0)
        del live
        if round_no % 20 == 0:
            gc.collect()
            seg = [t for t in threading.enumerate() if t.name == "auraloom-segment"]
            rows.append({"round": round_no, "segment_threads": len(seg),
                         "alive": sum(1 for t in seg if t.is_alive()),
                         "elapsed_s": round(time.perf_counter() - t0, 1)})
            print(rows[-1], flush=True)
    gc.collect()
    # Workers wake at most every 0.5 s: let them observe the dropped engines.
    deadline = time.monotonic() + 6.0
    while time.monotonic() < deadline:
        seg = [t for t in threading.enumerate() if t.name == "auraloom-segment"]
        if not [t for t in seg if t.is_alive()]:
            break
        time.sleep(0.1)
    seg = [t for t in threading.enumerate() if t.name == "auraloom-segment"]
    result = {"rounds": args.rounds, "shutdown": args.shutdown,
              "segment_threads_at_end": len(seg),
              "segment_threads_alive_at_end": sum(1 for t in seg if t.is_alive()),
              "settle_wait_s": round(6.0 - max(0.0, deadline - time.monotonic()), 1),
              "elapsed_s": round(time.perf_counter() - t0, 1), "rows": rows}
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: result[k] for k in ("rounds", "shutdown",
                                            "segment_threads_at_end",
                                            "segment_threads_alive_at_end")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

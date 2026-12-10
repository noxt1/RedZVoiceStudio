"""Run a slice of the discovered test-module order plus the peer Qt module.

Used to bisect the R-03 crash trigger across preceding modules. Read-only.

Usage (product interpreter, from ``01-ПРОЕКТ``)::

    python experiments/stage5_full_pipeline_validation/stage5_suite_slice.py --count 30
"""

from __future__ import annotations

import argparse
import os
import sys
import unittest

PROJECT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ORDER_FILE = os.environ.get(
    "AURALOOM_STAGE5_ORDER",
    r"B:\Auraloom-Stage5-Runtime-2026-12-11\raw\test_module_order.txt")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, required=True,
                    help="number of preceding modules to include")
    ap.add_argument("--keep-app", action="store_true",
                    help="create one QCoreApplication before running the tests")
    args = ap.parse_args()
    with open(ORDER_FILE, encoding="utf-8") as fh:
        order = [line.strip() for line in fh if line.strip()]
    peer = "test_peer_incoming_qt"
    target = next(i for i, m in enumerate(order) if m == peer)
    selected = order[: min(args.count, target)] + [peer]
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, os.path.join(PROJECT, "tests"))
    _app = None
    if args.keep_app:
        from PySide6.QtCore import QCoreApplication
        _app = QCoreApplication.instance() or QCoreApplication([])
    suite = unittest.defaultTestLoader.loadTestsFromNames(selected)
    runner = unittest.TextTestRunner(verbosity=1)
    result = runner.run(suite)
    print(f"SLICE count={args.count} modules={len(selected)} "
          f"tests={result.testsRun} failures={len(result.failures)} "
          f"errors={len(result.errors)}", flush=True)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

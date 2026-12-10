"""Scaling / clean-exit smoke test (run in a subprocess per QT_SCALE_FACTOR).

Creates the real main window offscreen, prints its size hints and exits through
the normal Qt event loop. Exit code 0 and a bounded minimum size are the
assertions used by test_blind_player.py.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from blindplayer.ui import MainWindow, PlayerOptions  # noqa: E402


def main() -> int:
    app = QApplication([])
    results = tempfile.mkdtemp(prefix="blind-scale-")
    try:
        window = MainWindow(PlayerOptions(results_dir=results))
        window.show()
        print("SCALE", os.environ.get("QT_SCALE_FACTOR", "1"))
        print("SIZE", window.width(), window.height())
        print("MIN", window.minimumSizeHint().width(), window.minimumSizeHint().height())
        QTimer.singleShot(300, app.quit)
        code = app.exec()
        print("EXIT", code)
        return code
    finally:
        shutil.rmtree(results, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())

"""Stage 5.2 regression: AppState.shutdown() must stop every Qt timer.

R-03 evidence: a Python-owned AppState was cycle-collected on the audio
"emitter" worker thread. Its 30 ms PTT QTimer was still running because
AppState.shutdown() did not stop it, so the QTimer could not be unregistered
from the main-thread dispatcher and the next WM_TIMER was delivered into the
freed QObject (0xC0000005).
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if _path not in sys.path:
        sys.path.insert(0, _path)


class AppStateTimerTeardownTests(unittest.TestCase):
    """shutdown() must leave no live QTimer behind."""

    def setUp(self):
        from PySide6.QtCore import QCoreApplication

        self.app = QCoreApplication.instance() or QCoreApplication([])

    def test_shutdown_stops_every_child_timer(self):
        from PySide6.QtCore import QTimer

        import app_state

        tmp = tempfile.mkdtemp(prefix="stage5_2_appstate_")
        with mock.patch.object(app_state.sp, "workspace", return_value=tmp):
            state = app_state.AppState()
        self.addCleanup(state.shutdown)
        state.shutdown()
        timers = state.findChildren(QTimer)
        self.assertTrue(timers, "AppState should own QTimers")
        still_active = [(t.interval(), t.timerId()) for t in timers
                        if t.isActive()]
        self.assertEqual(
            still_active, [],
            f"QTimers still active after shutdown(): {still_active}")


if __name__ == "__main__":
    unittest.main()

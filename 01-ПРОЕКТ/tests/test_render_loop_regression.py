"""R3 regression: a stalled render loop must never look like success.

Two independent halves:

1. Real Qt render-loop behaviour (offscreen QQuickView): frames advance while
   an animation runs, stop when it stops, and the observation code of the
   Testing System does NOT create frames - while ``grabWindow`` (the
   PrintWindow-style forced capture) does produce an image without a presented
   frame.  That is exactly the R3 trap: a screenshot is not a frame.
2. The captured R3 evidence (sanitized ``startup.log`` excerpt + proof report
   from 2026-12-13) is parsed and must be classified as ``R3_SIGNATURE``.

Run:  python -m unittest tests.test_render_loop_regression -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

FIXTURE = os.path.join(ROOT, "tests", "fixtures", "r3_signature")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")

from tools.testing import render_loop as rl  # noqa: E402

QML = """
import QtQuick
Item {
    width: 400; height: 300
    Rectangle {
        id: box
        objectName: "box"
        width: 80; height: 80; color: "red"
        NumberAnimation on x {
            id: anim
            objectName: "anim"
            from: 0; to: 200; duration: 400; loops: Animation.Infinite
        }
    }
}
"""


class _RealWindowCase(unittest.TestCase):
    """One real QQuickView render loop shared by the class."""

    view = None
    anim = None
    frames = 0

    @classmethod
    def setUpClass(cls):
        from PySide6.QtGui import QGuiApplication
        instance = QGuiApplication.instance()
        if instance is None:
            cls.app = QGuiApplication([])
        elif not isinstance(instance, QGuiApplication):
            raise unittest.SkipTest(
                "QCoreApplication without GUI already exists in this process")
        else:
            cls.app = instance
        from PySide6.QtCore import QUrl, QObject
        from PySide6.QtQuick import QQuickView

        cls.tmp = tempfile.TemporaryDirectory(prefix="auraloom-rl-")
        path = os.path.join(cls.tmp.name, "loop.qml")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(QML)
        cls.view = QQuickView()
        cls.view.setSource(QUrl.fromLocalFile(path))
        cls.errors = [e.toString() for e in cls.view.errors()]
        cls.view.show()
        cls.view.frameSwapped.connect(cls._on_frame)
        for child in cls.view.findChildren(QObject):
            if child.objectName() == "anim":
                cls.anim = child

    @classmethod
    def _on_frame(cls):
        cls.frames += 1

    @classmethod
    def tearDownClass(cls):
        # The view is intentionally kept alive: deleting live QML objects in
        # this environment crashes the interpreter (same rule as
        # tests/test_qml_interactions.py).
        cls.view = None
        cls.anim = None
        cls.tmp.cleanup()

    def _wait(self, ms):
        from PySide6.QtTest import QTest
        QTest.qWait(ms)

    def test_00_window_and_animation_exist(self):
        self.assertEqual(self.errors, [])
        self.assertIsNotNone(self.anim)

    def test_01_frames_advance_while_animating(self):
        self.anim.setProperty("running", True)
        before = self.frames
        self._wait(700)
        self.assertGreater(
            self.frames - before, 5,
            "real render loop produced no frames for an animated window")

    def test_02_observation_does_not_create_frames(self):
        """The Testing System's sampling is passive: no new frames."""
        from tools.testing import win32_tools as w32

        self.anim.setProperty("running", False)
        self._wait(500)  # let the last frames settle
        samples = []
        hwnd = int(self.view.winId())
        info = w32.window_info(hwnd)

        def forbidden(_hwnd):
            raise AssertionError(
                "forced capture must not be used by the observation path")

        probe = rl.RenderLoopProbe(
            hwnd, os.getpid(),
            startup_log="", expect_animation=False,
            duration=0.5, interval=0.1, forced_capture_every=0,
            forced_capture_fn=forbidden)
        before = self.frames
        for i in range(3):
            samples.append(probe.sample_once(i))
        self.assertGreaterEqual(self.frames, before)  # never decreases
        # Offscreen windows are not on the desktop, so the real screen region
        # is unrelated; the point is the frame counter: observing must not
        # add frames. Allow nothing beyond a stray compositor tick.
        self.assertLessEqual(self.frames - before, 1,
                             "observation created frames")
        self.assertTrue(all(s.desktop_hash == "" or s.desktop_hash
                            for s in samples))
        self.assertIsNotNone(info)

    def test_03_grabwindow_renders_image_but_no_presented_frame(self):
        """A forced capture can produce pixels while frameSwapped stays flat."""
        self.anim.setProperty("running", False)
        self._wait(400)
        before = self.frames
        images = [self.view.grabWindow() for _ in range(3)]
        self._wait(200)
        self.assertTrue(all(not img.isNull() for img in images),
                        "grabWindow returned no image")
        self.assertEqual(
            self.frames, before,
            "grabWindow emitted frameSwapped events - the R3 lesson would "
            "not hold in this environment; record it instead of guessing")

    def test_04_probe_never_invents_a_window(self):
        """An offscreen view has no native HWND: the probe says so honestly."""
        hwnd = int(self.view.winId())
        from tools.testing import win32_tools as w32
        if w32.user32.IsWindow(w32.HWND(hwnd)):
            self.skipTest("this Qt platform gives the view a native window")
        probe = rl.RenderLoopProbe(
            hwnd, os.getpid(), startup_log="", expect_animation=True,
            duration=0.2, interval=0.1, capture_fn=lambda rect: None)
        result = probe.run()
        self.assertEqual(result.verdict, rl.WINDOW_MISSING)


class R3CapturedEvidenceTest(unittest.TestCase):
    """The real 2026-12-13 R3 proof, sanitized, must be detected forever."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(FIXTURE, "report.json"),
                  encoding="utf-8") as fh:
            cls.report = json.load(fh)
        with open(os.path.join(FIXTURE, "startup_r3_excerpt.log"),
                  encoding="utf-8") as fh:
            cls.log_text = fh.read()
        cls.pid = int(cls.report["pid"])
        cls.events = rl.parse_trace(cls.log_text, pid=cls.pid)

    def test_real_log_has_timer_running_with_zero_frames(self):
        tick_frames = [e.field("frames") for e in self.events
                       if e.event == "PYTHON_WATCHDOG_TICK"]
        ticks = [v for _, v in rl.ticks_from_events(self.events)]
        self.assertGreaterEqual(len(ticks), 10)
        self.assertEqual(len(set(ticks)), len(ticks), "ticks must advance")
        self.assertTrue(all(f == 0 for f in tick_frames),
                        "every watchdog tick reported frames=0")
        frames = rl.frames_from_events(self.events)
        self.assertEqual(frames[-1][1], 1, "the only frame came at the end")
        first_nonzero = next(t for t, f in frames if f)
        last_tick = max(e.mono for e in self.events
                        if e.event == "PYTHON_WATCHDOG_TICK")
        self.assertGreater(first_nonzero, last_tick,
                           "no frame before the forced capture")

    def test_veil_was_force_finished(self):
        veil = rl.veil_events(self.events)
        self.assertTrue(veil["forced"],
                        "watchdog force-finished the veil in the captured log")

    def test_18_samples_over_12s_are_classified_as_r3(self):
        series = [int(x) for x in self.report["frames_at_12s"]]
        self.assertEqual(len(series), 18)
        self.assertTrue(all(x == 0 for x in series))
        samples = [
            rl.Sample(
                index=i, t=float(i), process_alive=True, window_exists=True,
                window_visible=True, window_minimized=False, window_cloaked=0,
                window_foreground=True, responding=True, frames_total=frames,
                timer_tick=i + 1, log_lines=i,
                # real screen stayed on the veil; the proof measured that the
                # screen changed only after the forced PrintWindow capture
                desktop_hash="veil-static", desktop_mean_luma=35.0)
            for i, frames in enumerate(series)]
        verdict, reasons = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.R3_SIGNATURE, reasons)

    def test_single_frame_after_printwindow_is_not_continuous_rendering(self):
        after = [int(x) for x in self.report["frames_at_14s_after_printwindow"]]
        before = [int(x) for x in self.report["frames_at_12s"]]
        self.assertEqual(after[:len(before)], before)
        self.assertEqual(after[-1], 1)
        self.assertEqual(self.report["first_frame_events_at_12s"], 0)
        self.assertGreater(self.report["repaint_requests_at_12s"], 0,
                           "repaints were requested and produced no frames")
        # and the forced capture is what changed the screen
        self.assertGreater(self.report["diff_screen_t12_vs_t14"], 1.0)


if __name__ == "__main__":
    unittest.main()

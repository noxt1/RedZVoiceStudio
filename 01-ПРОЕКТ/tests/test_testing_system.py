"""Testing System: render-loop verdict, startup-log parsing and privacy.

These tests are the regression guard for the R3 incident: the render-loop
check must flag "timer running + window exists + process alive + no new
frames" as a stall, must never accept a forced PrintWindow capture as proof
of rendering, and the observation itself must not create frames.

Run:  python -m unittest tests.test_testing_system -v
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools.testing import evidence  # noqa: E402
from tools.testing import render_loop as rl  # noqa: E402


def _sample(index, *, alive=True, exists=True, visible=True, cloaked=0,
            foreground=True, responding=True, frames=None, tick=None,
            desktop="a", forced=""):
    return rl.Sample(
        index=index, t=float(index), process_alive=alive,
        window_exists=exists, window_visible=visible, window_minimized=False,
        window_cloaked=cloaked, window_foreground=foreground,
        responding=responding, frames_total=frames, timer_tick=tick,
        log_lines=index, desktop_hash=desktop, desktop_mean_luma=30.0,
        forced_hash=forced, forced_mean_luma=30.0 if forced else None)


class ClassifyTest(unittest.TestCase):
    def test_r3_signature_is_detected(self):
        """Timer ticks, window alive, frames frozen: the R3 shape."""
        samples = [
            _sample(0, frames=0, tick=1, desktop="veil", forced="f0"),
            _sample(1, frames=0, tick=2, desktop="veil", forced="f1"),
            _sample(2, frames=0, tick=3, desktop="veil", forced="f2"),
        ]
        verdict, reasons = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.R3_SIGNATURE)
        self.assertTrue(any("ticked" in r for r in reasons))
        self.assertTrue(any("PrintWindow" in r for r in reasons))

    def test_healthy_frames_are_rendering(self):
        samples = [_sample(i, frames=i * 30, tick=i + 1, desktop=f"d{i}")
                   for i in range(4)]
        verdict, _ = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.RENDERING)

    def test_visual_change_without_frame_telemetry_is_rendering(self):
        """Image evidence is independent: changing desktop pixels = frames."""
        samples = [_sample(0, desktop="a"), _sample(1, desktop="b")]
        verdict, _ = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.RENDERING)

    def test_forced_capture_alone_is_not_rendering(self):
        """PrintWindow changing while desktop is static is still the R3 shape."""
        samples = [
            _sample(0, frames=0, tick=1, desktop="same", forced="x"),
            _sample(1, frames=0, tick=2, desktop="same", forced="y"),
        ]
        verdict, reasons = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.R3_SIGNATURE)
        self.assertTrue(any("forced" in r for r in reasons))

    def test_static_window_without_animation_is_idle(self):
        samples = [_sample(i, desktop="same") for i in range(3)]
        verdict, _ = rl.classify(samples, expect_animation=False)
        self.assertEqual(verdict, rl.STATIC_IDLE)

    def test_animation_expected_but_nothing_moves(self):
        samples = [_sample(i, desktop="same") for i in range(3)]
        verdict, _ = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.STALL_SUSPECTED)

    def test_process_exit_wins(self):
        samples = [_sample(0, frames=0, tick=1),
                   _sample(1, alive=False, frames=0, tick=1)]
        verdict, _ = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.PROCESS_EXITED)

    def test_missing_window(self):
        samples = [_sample(0, exists=False)]
        verdict, _ = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.WINDOW_MISSING)

    def test_cloaked_window_is_inconclusive(self):
        samples = [_sample(0, cloaked=2)]
        verdict, _ = rl.classify(samples, expect_animation=True)
        self.assertEqual(verdict, rl.INCONCLUSIVE)

    def test_no_samples(self):
        verdict, _ = rl.classify([], expect_animation=True)
        self.assertEqual(verdict, rl.INCONCLUSIVE)


TRACE = (
    "2026-12-13 11:20:01 +0.100s seq=1 pid=42 tid=1 mode=frozen "
    "PYTHON_WATCHDOG_STARTED timeout_ms=15000 window=ptr=0x1\n"
    "2026-12-13 11:20:02 +1.100s seq=2 pid=42 tid=1 mode=frozen "
    "PYTHON_WATCHDOG_TICK tick=1 elapsed_ms=1000 frames=0 "
    "veil=ptr=0x2 class=StartupVeil done=False\n"
    "2026-12-13 11:20:03 +2.100s seq=3 pid=42 tid=1 mode=frozen "
    "PYTHON_WATCHDOG_TICK tick=2 elapsed_ms=2000 frames=0 "
    "veil=ptr=0x2 class=StartupVeil done=False\n"
    "2026-12-13 11:20:04 +3.100s seq=4 pid=42 tid=1 mode=frozen "
    "FIRST_FRAME_SWAPPED window=ptr=0x1 title=Auraloom\n"
    "2026-12-13 11:20:05 +4.100s seq=5 pid=42 tid=1 mode=frozen "
    "PYTHON_WATCHDOG_TICK tick=3 elapsed_ms=3000 frames=1 veil=done=True\n"
    "2026-12-13 11:20:06 +5.100s seq=6 pid=99 tid=1 mode=frozen "
    "PYTHON_WATCHDOG_TICK tick=1 elapsed_ms=1000 frames=0\n"
)


class StartupLogTest(unittest.TestCase):
    def test_parse_and_filter_by_pid(self):
        events = rl.parse_trace(TRACE, pid=42)
        self.assertEqual(len(events), 5)
        self.assertTrue(all(e.pid == 42 for e in events))
        self.assertEqual(events[1].event, "PYTHON_WATCHDOG_TICK")
        self.assertEqual(events[1].field("frames"), 0)
        self.assertEqual(events[1].field("tick"), 1)

    def test_frames_series(self):
        events = rl.parse_trace(TRACE, pid=42)
        frames = rl.frames_from_events(events)
        self.assertEqual(frames[0][1], 0)
        self.assertEqual(frames[-1][1], 1)
        ticks = rl.ticks_from_events(events)
        self.assertEqual([t for _, t in ticks], [1, 2, 3])

    def test_veil_state_done(self):
        events = rl.parse_trace(TRACE, pid=42)
        veil = rl.veil_events(events)
        self.assertTrue(veil["done"])

    def test_garbage_lines_are_ignored(self):
        events = rl.parse_trace("not a trace\n\n2026-13-99 broken\n")
        self.assertEqual(events, [])


class EvidencePrivacyTest(unittest.TestCase):
    """The evidence ZIP must never carry speech, audio or user settings."""

    def test_bundle_excludes_audio_and_speech(self):
        with tempfile.TemporaryDirectory(prefix="auraloom-ev-") as tmp:
            profile = os.path.join(tmp, "profile", "Auraloom", "workspace")
            logs = os.path.join(profile, "logs")
            os.makedirs(logs)
            with open(os.path.join(logs, "startup.log"), "w",
                      encoding="utf-8") as fh:
                fh.write("2026-12-13 11:00:00 +1.0s seq=1 pid=1 tid=1 "
                         "mode=frozen PYTHON_WATCHDOG_TICK tick=1 "
                         "frames=0 window=title=Auraloom visible=True\n")
            with open(os.path.join(logs, "live_engine.log"), "w",
                      encoding="utf-8") as fh:
                fh.write('{"event":"peer_text","text":"SECRET-SPEECH",'
                         '"ru":"СЕКРЕТНАЯ РЕЧЬ"}\n'
                         'Traceback (most recent call last):\n'
                         '  File "C:\\app\\live_translate.py", line 10, in run\n'
                         'RuntimeError: SECRET-SPEECH failed\n'
                         "[engine] state READY\n")
            with open(os.path.join(logs, "qt_messages.log"), "w",
                      encoding="utf-8") as fh:
                fh.write("qml: TypeError: cannot read property 'width' "
                         "of undefined\n")
            with open(os.path.join(profile, "reference.wav"), "wb") as fh:
                fh.write(b"RIFF-SECRET-AUDIO")
            with open(os.path.join(profile, "history.jsonl"), "w",
                      encoding="utf-8") as fh:
                fh.write('{"ru":"SECRET-SPEECH"}\n')
            with open(os.path.join(profile, "ui_settings.json"), "w",
                      encoding="utf-8") as fh:
                fh.write('{"secret_setting": "SECRET-SPEECH"}')
            os.makedirs(os.path.join(tmp, "screenshots"))
            with open(os.path.join(tmp, "screenshots",
                                   "desktop_001.png"), "wb") as fh:
                fh.write(b"\x89PNG fake")
            out = os.path.join(tmp, "bundle.zip")
            evidence.collect(tmp, out, include_event_log=False, repo=ROOT)
            with zipfile.ZipFile(out) as zf:
                names = zf.namelist()
                self.assertFalse(any(n.lower().endswith(
                    (".wav", ".jsonl")) and "scenarios" not in n and
                    "process" not in n
                    for n in names), names)
                self.assertNotIn("profile/reference.wav", names)
                blob = b""
                for name in names:
                    if name.endswith((".txt", ".log", ".json", ".md")):
                        blob += zf.read(name)
                text = blob.decode("utf-8", "replace")
                self.assertNotIn("SECRET-SPEECH", text)
                self.assertNotIn("СЕКРЕТНАЯ РЕЧЬ", text)
                self.assertNotIn("secret_setting", text)
                # technical error location is kept
                self.assertIn("RuntimeError", text)
                self.assertIn("TypeError", text)
                self.assertIn("logs/startup.log.filtered.txt", names)

    def test_forbidden_extensions_declared(self):
        for ext in (".wav", ".mp3", ".ogg", ".jsonl"):
            self.assertIn(ext, evidence.FORBIDDEN_EXT)


class ExeIdentityTest(unittest.TestCase):
    def test_sha_mismatch_is_detected(self):
        from tools.testing import gui_runner
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "fake.exe")
            with open(exe, "wb") as fh:
                fh.write(b"not a real exe")
            run = gui_runner.GuiRun(exe=exe, out_dir=os.path.join(tmp, "run"),
                                   scenario="smoke",
                                   expected_sha256="0" * 64)
            identity = run.verify_identity()
            self.assertTrue(identity["exists"])
            self.assertFalse(identity["sha_match"])
            self.assertEqual(len(identity["sha256"]), 64)
            code = run.run()
            self.assertEqual(code, 1)
            statuses = {c.id: c.status for c in run.checks}
            self.assertEqual(statuses["exe.sha256"], "FAIL")

    def test_missing_exe_is_blocked_not_passed(self):
        from tools.testing import gui_runner
        with tempfile.TemporaryDirectory() as tmp:
            run = gui_runner.GuiRun(
                exe=os.path.join(tmp, "missing.exe"),
                out_dir=os.path.join(tmp, "run"), scenario="smoke")
            self.assertEqual(run.run(), 1)
            self.assertEqual(run.checks[0].status, "FAIL")


if __name__ == "__main__":
    unittest.main()

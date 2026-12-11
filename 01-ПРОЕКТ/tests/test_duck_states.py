"""Заглушение русского микрофона: все состояния из таблицы ТЗ RC3.

Дефект RC2: `_update_duck()` не учитывал непрерывный режим (`_cont_on`).
Пока движок синтезировал следующую фразу, очередь моста пустела, `_busy`
был False — и русский на паузе между фразами возвращался в кабель.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakeBridge:
    """Минимальный мост: запоминает, что ему приказали делать."""

    def __init__(self, pending=False):
        self.running = True
        self.ducked = False
        self.mic_gain = 1.0
        self.phrase_gain = 1.0
        self.monitor_gain = 1.0
        self.monitor_device = 3
        self.monitor_error = ""
        self.stream_dropped = 0
        self.stream_dropped_sec = 0.0
        self.pending = pending
        self.calls: list[bool] = []

    def set_duck(self, flag):
        self.ducked = bool(flag)
        self.calls.append(bool(flag))

    def stream_pending(self):
        return self.pending

    def ensure_alive(self):
        return ""

    def status(self):
        return {"running": True, "monitor_ok": True, "monitor_error": "",
                "monitor": self.monitor_device}


class DuckCase(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self._tmp = tempfile.TemporaryDirectory()
        self._old = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.bridge = FakeBridge()
        self.live.bridge = self.bridge

    def tearDown(self):
        try:
            self.live.bridge = None
        except Exception:
            pass
        if self._old is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old
        self._tmp.cleanup()

    def duck(self):
        self.live._update_duck()
        return self.bridge.ducked

    # ---- таблица состояний -------------------------------------------
    def test_bridge_on_ptt_off_continuous_off_lets_russian(self):
        self.assertFalse(self.duck())

    def test_ptt_pressed_ducks_before_first_chunk(self):
        self.live._hold_on = True
        self.assertFalse(self.live._busy)
        self.assertTrue(self.duck())

    def test_ptt_released_while_translation_plays_stays_ducked(self):
        self.live._hold_wait_play = True
        self.bridge.pending = True
        self.assertTrue(self.duck())

    def test_ptt_released_after_last_chunk_restores_russian(self):
        self.live._hold_wait_play = True
        self.bridge.pending = False
        self.live._set_busy(False)
        self.assertTrue(self.duck())
        # последний чанк доиграл: таймер PTT снимает ожидание
        self.live._hold_release_at = 0.0
        self.live._check_hold()
        self.assertFalse(self.bridge.ducked)
        self.assertFalse(self.live._hold_wait_play)

    def test_continuous_keeps_ducked_between_phrases(self):
        self.live._cont_on = True
        self.bridge.pending = False
        self.live._set_busy(False)
        self.assertTrue(self.duck(), "пауза между фразами не должна "
                                     "возвращать русский в кабель")
        self.live._set_busy(True)
        self.assertTrue(self.duck())

    def test_continuous_off_waits_for_pending_queue(self):
        self.live._cont_on = True
        self.bridge.pending = True
        self.assertTrue(self.duck())
        self.live._cont_on = False
        self.live._set_busy(False)
        self.assertTrue(self.duck(), "русский не должен лечь поверх перевода")
        self.bridge.pending = False
        self.assertFalse(self.duck())

    def test_stop_continuous_does_not_restore_over_queue(self):
        self.live._cont_on = True
        self.bridge.pending = True
        self.duck()
        self.live._cont_on = False
        self.live._stop_cont()
        self.assertTrue(self.bridge.ducked)

    def test_duck_state_written_to_diagnostics(self):
        self.live._cont_on = True
        self.live._update_duck()
        path = os.path.join(self._tmp.name, "Auraloom", "workspace", "logs",
                            "diagnostics.log")
        self.assertTrue(os.path.exists(path))
        rows = [json.loads(line) for line in
                open(path, encoding="utf-8").read().splitlines() if line]
        duck_rows = [r for r in rows if r.get("event") == "duck"]
        self.assertTrue(duck_rows)
        last = duck_rows[-1]
        for key in ("ducked", "hold", "continuous", "bridge_pending"):
            self.assertIn(key, last)

    def test_no_duplicate_diagnostics_for_unchanged_state(self):
        self.live._cont_on = True
        self.live._update_duck()
        self.live._update_duck()
        self.live._update_duck()
        self.assertEqual(len([c for c in self.bridge.calls if c]), 3)
        path = os.path.join(self._tmp.name, "Auraloom", "workspace", "logs",
                            "diagnostics.log")
        rows = [json.loads(line) for line in
                open(path, encoding="utf-8").read().splitlines() if line]
        self.assertEqual(len([r for r in rows if r.get("event") == "duck"]), 1)


class CableMicToggle(unittest.TestCase):
    """«Русский микрофон в кабеле» управляет только оригинальной речью."""

    def setUp(self):
        try:
            import mic_bridge
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет numpy/sounddevice: {exc}")
        self.mb = mic_bridge

    def _mix(self, bridge, mic_value=0.5, blocks=20):
        """Микшер плавно возвращает микрофон — ждём несколько блоков."""
        mic = self.mb.np.full((256, 1), mic_value, dtype="float32")
        out = self.mb.np.zeros((256, 1), dtype="float32")
        peak = 0.0
        for _ in range(blocks):
            bridge._mic_blocks.clear()
            bridge._mic_blocks.append(mic[:, 0].copy())
            bridge._mix_out(out, 256)
            peak = max(peak, float(self.mb.np.abs(out).max()))
        return peak

    def test_switch_off_removes_russian_without_stopping_translation(self):
        bridge = self.mb.MicBridge(None, None, mic_gain=1.0, monitor_device=1)
        bridge.ducked = False
        bridge.mic_gain = 0.0            # так делает AppState.setCableMic(False)
        self.assertLess(self._mix(bridge), 0.01)
        # перевод при этом продолжает идти в кабель
        chunk = self.mb.np.ones(4800, dtype="float32") * 0.2
        self.assertTrue(bridge.push_pcm(chunk, bridge.sr))
        out = self.mb.np.zeros((256, 1), dtype="float32")
        bridge._mic_blocks.clear()
        bridge._mix_out(out, 256)
        self.assertGreater(float(self.mb.np.abs(out).max()), 0.05)

    def test_switch_on_returns_russian(self):
        bridge = self.mb.MicBridge(None, None, mic_gain=1.0, monitor_device=1)
        bridge.ducked = False
        bridge.mic_gain = 1.0
        self.assertGreater(self._mix(bridge), 0.1)

    def test_ducked_mic_silent_even_when_switch_on(self):
        bridge = self.mb.MicBridge(None, None, mic_gain=1.0, monitor_device=1)
        bridge.ducked = True
        self.assertLess(self._mix(bridge), 0.01)


if __name__ == "__main__":
    unittest.main()

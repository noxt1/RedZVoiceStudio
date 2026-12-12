"""Запись настроек слайдеров: без fsync на каждый шаг перетаскивания.

Перетаскивание шлёт значение на каждое движение мыши. Раньше каждое
изменение писало ui_settings.json целиком с fsync (~1,13 мс на запись).
Теперь запись отложена (350 мс покоя) и фиксируется на отпускании
(AppSlider.committed -> AppState.flushSettings) или при shutdown.

Проверяем фактическое поведение:
  • A/B: старый путь (запись на шаг) против нового (одна запись за жест);
  • после flush значение переживает перезапуск;
  • повтор того же значения не пишет файл.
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


class SliderPersistenceCase(unittest.TestCase):
    def setUp(self):
        try:
            import app_state  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = app_state
        self._tmp = tempfile.TemporaryDirectory()
        self._old_lad = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = self._tmp.name
        self.state = app_state.AppState()
        self.addCleanup(self.state.shutdown)
        self.writes = 0
        self._real_write = app_state.AppState._atomic_write_json

        def counting_write(path, data):
            self.writes += 1
            return self._real_write(path, data)

        app_state.AppState._atomic_write_json = staticmethod(counting_write)
        self.addCleanup(
            lambda: setattr(app_state.AppState, "_atomic_write_json",
                            staticmethod(self._real_write)))

    def tearDown(self):
        if self._old_lad is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old_lad
        self._tmp.cleanup()

    def _settings(self) -> dict:
        path = os.path.join(self._tmp.name, "Auraloom", "workspace",
                            "ui_settings.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def _drag(self, start: int, end: int) -> None:
        step = 1 if end >= start else -1
        for value in range(start, end + step, step):
            self.state.setVoiceVolume(value)

    def test_drag_coalesces_writes(self):
        # A/B в одном процессе: старый путь - запись на каждый шаг.
        real_schedule = self.state._schedule_settings_save
        self.state._schedule_settings_save = self.state._save_settings
        self.writes = 0
        self._drag(0, 150)
        writes_per_step = self.writes
        self.assertGreaterEqual(writes_per_step, 150,
                                "старый путь должен писать на каждый шаг")

        # Новый путь: ни одной записи во время жеста, одна на отпускании.
        self.state._schedule_settings_save = real_schedule
        self.writes = 0
        self._drag(150, 0)
        writes_during_drag = self.writes
        self.state.flushSettings()
        writes_after_release = self.writes
        self.assertEqual(writes_during_drag, 0,
                         "перетаскивание не должно писать на диск")
        self.assertEqual(writes_after_release, 1,
                         "отпускание фиксирует значение одной записью")

    def test_value_survives_restart_after_flush(self):
        self.state.setVoiceVolume(37)
        self.state.flushSettings()
        self.assertEqual(self._settings()["voice_volume"], 37)

        self.state.shutdown()
        restarted = self.module.AppState()
        self.addCleanup(restarted.shutdown)
        self.assertEqual(restarted.voiceVolume, 37)

    def test_unchanged_value_does_not_write(self):
        current = self.state.voiceVolume
        self.writes = 0
        self.state.setVoiceVolume(current)
        self.state.flushSettings()
        self.assertEqual(self.writes, 0)


if __name__ == "__main__":
    unittest.main()

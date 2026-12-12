"""Настройки движения и звуков интерфейса: значения, режимы, сохранение.

Проверяем только фактическое поведение AppState:
  • разумные значения по умолчанию;
  • «auto» честно разрешается в один из трёх режимов по железу;
  • выбор пользователя сохраняется в ui_settings.json и читается после
    перезапуска (новый экземпляр AppState);
  • звук можно выключить/приглушить отдельно.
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


class MotionSettingsCase(unittest.TestCase):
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

    def _restart(self):
        self.state.shutdown()
        self.state = self.module.AppState()
        self.addCleanup(self.state.shutdown)
        return self.state

    def test_defaults(self):
        st = self.state
        self.assertTrue(st.motionEnabled)
        self.assertEqual(st.motionMode, "auto")
        self.assertIn(st.effectiveMotionMode, ("full", "balanced", "reduced"))
        self.assertEqual(st.motionSpeed, 100)
        self.assertTrue(st.backgroundEffects)
        self.assertTrue(st.uiSounds)
        self.assertEqual(st.uiSoundVolume, 70)
        self.assertFalse(st.uiSoundsMuted)
        self.assertTrue(st.uiSoundActive)

    def test_hardware_recommendation_is_valid(self):
        self.assertIn(self.module.recommend_motion_mode(),
                      ("full", "balanced", "reduced"))

    def test_manual_mode_wins_over_auto(self):
        self.state.setMotionMode("reduced")
        self.assertEqual(self.state.effectiveMotionMode, "reduced")
        self.state.setMotionMode("full")
        self.assertEqual(self.state.effectiveMotionMode, "full")
        # неизвестное значение игнорируется, а не ломает настройку
        self.state.setMotionMode("turbo")
        self.assertEqual(self.state.motionMode, "full")

    def test_speed_is_clamped(self):
        self.state.setMotionSpeed(10)
        self.assertEqual(self.state.motionSpeed, 50)
        self.state.setMotionSpeed(999)
        self.assertEqual(self.state.motionSpeed, 200)

    def test_sound_switch_and_mute(self):
        self.state.setUiSoundVolume(0)
        self.assertFalse(self.state.uiSoundActive)
        self.state.setUiSoundVolume(55)
        self.assertTrue(self.state.uiSoundActive)
        self.state.setUiSoundsMuted(True)
        self.assertFalse(self.state.uiSoundActive)
        self.state.setUiSoundsMuted(False)
        self.state.setUiSounds(False)
        self.assertFalse(self.state.uiSoundActive)

    def test_persisted_between_launches(self):
        self.state.setMotionEnabled(False)
        self.state.setMotionMode("balanced")
        self.state.setMotionSpeed(140)
        self.state.setBackgroundEffects(False)
        self.state.setUiSounds(False)
        self.state.setUiSoundVolume(35)
        self.state.setUiSoundsMuted(True)
        # Запись слайдеров отложена: фиксируем до чтения файла.
        self.state.flushSettings()
        saved = self._settings()
        self.assertEqual(saved["motion_mode"], "balanced")
        self.assertEqual(saved["motion_speed"], 140)
        self.assertFalse(saved["motion_enabled"])
        self.assertFalse(saved["background_effects"])
        self.assertFalse(saved["ui_sounds"])
        self.assertEqual(saved["ui_sound_volume"], 35)
        self.assertTrue(saved["ui_sounds_muted"])

        st = self._restart()
        self.assertFalse(st.motionEnabled)
        self.assertEqual(st.motionMode, "balanced")
        self.assertEqual(st.effectiveMotionMode, "balanced")
        self.assertEqual(st.motionSpeed, 140)
        self.assertFalse(st.backgroundEffects)
        self.assertFalse(st.uiSounds)
        self.assertEqual(st.uiSoundVolume, 35)
        self.assertTrue(st.uiSoundsMuted)
        self.assertFalse(st.uiSoundActive)


if __name__ == "__main__":
    unittest.main()

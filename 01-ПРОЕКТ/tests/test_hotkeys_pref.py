"""Быстрые клавиши: предпочтение пользователя против факта регистрации.

Системная регистрация подменяется: тесты не трогают настоящие WM_HOTKEY.
"""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp"),
             os.path.join(ROOT, "tools")):
    if path not in sys.path:
        sys.path.insert(0, path)


class FakeHotkeys:
    """Подмена GlobalHotkeys: запоминает регистрации, умеет «занимать»."""

    register_ok = True

    def __init__(self):
        self.registered = set()
        self.calls = []
        self.started = False
        self.callback = None

    def set_callback(self, cb):
        self.callback = cb

    def start(self):
        self.started = True

    def register(self, combo, action):
        self.calls.append((combo, action))
        if not FakeHotkeys.register_ok:
            return False
        self.registered.add(action)
        return True

    def unregister_prefix(self, prefix):
        self.registered = {a for a in self.registered if not a.startswith(prefix)}

    def stop(self):
        self.started = False


class HotkeyPreference(unittest.TestCase):
    def setUp(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = app_state
        self._tmp = tempfile.TemporaryDirectory()
        self._old = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = self._tmp.name
        os.environ["APPDATA"] = self._tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"
        FakeHotkeys.register_ok = True
        self._patch = mock.patch.object(self.module.hk, "GlobalHotkeys",
                                        FakeHotkeys)
        self._patch.start()

    def tearDown(self):
        self._patch.stop()
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ.pop("AURALOOM_SKIP_SETUP", None)
        self._tmp.cleanup()

    # ---------- helpers ----------
    def make_state(self):
        state = self.module.AppState()
        self.addCleanup(state.shutdown)
        state.refreshDevices = lambda: None
        state._auto_route = lambda: None
        state._start_bridge = lambda: None
        state.startEngine = lambda: None
        return state

    def startup(self, state):
        """Сымитировать отложенный старт без аудио и движка."""
        state._apply_startup_defaults()

    def settings(self):
        path = os.path.join(self._tmp.name, "Auraloom", "workspace",
                            "ui_settings.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    # ---------- сценарии ----------
    def test_fresh_install_enables_automatically(self):
        state = self.make_state()
        self.assertEqual(state.hotkeyStatus, "off")
        self.startup(state)
        self.assertTrue(state.hotkeysOn)
        self.assertEqual(state.hotkeyStatus, "on")
        self.assertTrue(self.settings()["hotkeys_pref"])

    def test_explicit_enable_is_saved(self):
        state = self.make_state()
        self.assertTrue(state.toggleHotkeys())
        self.assertTrue(state.hotkeyStatus == "on")
        cfg = self.settings()
        self.assertTrue(cfg["hotkeys_pref"])
        self.assertTrue(cfg["hotkeys_on"])

    def test_explicit_disable_is_saved(self):
        state = self.make_state()
        state.toggleHotkeys()
        state.toggleHotkeys()
        self.assertFalse(state.hotkeysOn)
        self.assertEqual(state.hotkeyStatus, "off")
        cfg = self.settings()
        self.assertFalse(cfg["hotkeys_pref"])
        self.assertFalse(cfg["hotkeys_on"])

    def test_restart_after_disable_stays_off(self):
        state = self.make_state()
        state.toggleHotkeys()
        state.toggleHotkeys()
        again = self.make_state()
        self.startup(again)
        self.assertFalse(again.hotkeysOn)
        self.assertEqual(again.hotkeyStatus, "off")
        self.assertFalse(again.hotkeys.started)
        self.assertFalse(again.hotkeys.registered)

    def test_restart_after_enable_stays_on(self):
        state = self.make_state()
        state.toggleHotkeys()
        again = self.make_state()
        self.startup(again)
        self.assertTrue(again.hotkeysOn)
        self.assertIn("live:ptt:down", again.hotkeys.registered)

    def test_failed_registration_is_reported_and_retried(self):
        FakeHotkeys.register_ok = False
        state = self.make_state()
        self.assertFalse(state.toggleHotkeys())
        self.assertEqual(state.hotkeyStatus, "error")
        cfg = self.settings()
        # предпочтение остаётся «включено», факт — нет
        self.assertTrue(cfg["hotkeys_pref"])
        self.assertFalse(cfg["hotkeys_on"])
        FakeHotkeys.register_ok = True
        again = self.make_state()
        self.startup(again)
        self.assertTrue(again.hotkeysOn)
        self.assertEqual(again.hotkeyStatus, "on")

    def test_combo_change_while_on_reregisters(self):
        state = self.make_state()
        state.toggleHotkeys()
        self.assertTrue(state.setHotkey("f9"))
        self.assertTrue(state.hotkeysOn)
        self.assertIn("live:ptt:down", state.hotkeys.registered)
        self.assertEqual(state.hotkeyCombo, "f9")
        self.assertEqual(state.hotkeys.calls[-1][0], "f9")

    def test_combo_change_while_off_does_not_enable(self):
        state = self.make_state()
        state.toggleHotkeys()
        state.toggleHotkeys()          # пользователь явно выключил
        calls_before = len(state.hotkeys.calls)
        registered_before = set(state.hotkeys.registered)
        self.assertTrue(state.setHotkey("f9"))
        self.assertFalse(state.hotkeysOn)
        self.assertEqual(state.hotkeyStatus, "off")
        self.assertEqual(len(state.hotkeys.calls), calls_before)
        self.assertEqual(state.hotkeys.registered, registered_before)
        self.assertEqual(state.hotkeyCombo, "f9")
        self.assertFalse(self.settings()["hotkeys_pref"])


if __name__ == "__main__":
    unittest.main()

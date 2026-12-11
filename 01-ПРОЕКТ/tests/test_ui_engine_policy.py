"""UI-политика TTS: тот же release_policy, что у движка, и миграция старых
сохранённых профилей.

Коммерческая редакция не показывает и не активирует XTTS/MOSS, даже если
старый ui_settings.json или файл принятия CPML говорит обратное. Остальные
пользовательские настройки при миграции не теряются. Research-редакция
сохраняет прежнюю доступность.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
TOOLS = os.path.join(ROOT, "tools")
for path in (APP, QTAPP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

_EDITION_KEYS = ("AURALOOM_EDITION", "AURALOOM_RELEASE",
                 "AURALOOM_CHANNEL", "AURALOOM_STEAM")


@contextlib.contextmanager
def edition(name: str):
    """Временно выставить редакцию, не задев остальное окружение."""
    old = {key: os.environ.get(key) for key in _EDITION_KEYS}
    try:
        for key in _EDITION_KEYS:
            os.environ.pop(key, None)
        if name:
            os.environ["AURALOOM_EDITION"] = name
        yield
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


class UiPolicyCase(unittest.TestCase):
    def setUp(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        import model_registry
        import release_policy
        import studio_paths
        import tts_backends
        self.app_state = app_state
        self.mreg = model_registry
        self.policy = release_policy
        self.sp = studio_paths
        self.tb = tts_backends

        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old = {k: os.environ.get(k)
                     for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = self._tmp.name
        os.environ["APPDATA"] = self._tmp.name
        os.environ["AURALOOM_SKIP_SETUP"] = "1"
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        os.environ.pop("AURALOOM_SKIP_SETUP", None)

    # ---------- помощники ----------
    def _settings_path(self) -> str:
        return os.path.join(self.sp.workspace(), "ui_settings.json")

    def _write_settings(self, data: dict) -> None:
        path = self._settings_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)

    def _read_settings(self) -> dict:
        with open(self._settings_path(), encoding="utf-8") as fh:
            return json.load(fh)

    def _state(self):
        state = self.app_state.AppState()
        self.addCleanup(state.shutdown)
        return state

    @staticmethod
    def _values(state) -> list[str]:
        return [item["value"] for item in state.ttsEngineItems]

    def _messages(self, state) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        state.statusMessage.connect(lambda text, kind: out.append((text, kind)))
        return out


class CommercialVisibilityTests(UiPolicyCase):
    def test_commercial_ui_hides_xtts(self):
        with edition("commercial"):
            # Даже принятая CPML не возвращает XTTS в список.
            self.policy.accept_cpml(self.sp.workspace())
            values = self._values(self._state())
        self.assertNotIn("xtts", values)

    def test_commercial_ui_hides_moss(self):
        with edition("commercial"):
            values = self._values(self._state())
        self.assertNotIn("moss-tts-realtime", values)


class DirectActivationTests(UiPolicyCase):
    def test_direct_activation_xtts_rejected(self):
        with edition("commercial"):
            self.policy.accept_cpml(self.sp.workspace())
            self._write_settings({"tts_engine": self.policy.DEFAULT_ENGINE})
            state = self._state()
            messages = self._messages(state)
            state.setTtsEngine("xtts")
            self.assertNotEqual(state.ttsEngine, "xtts")
            self.assertEqual(self._read_settings().get("tts_engine"),
                             self.policy.DEFAULT_ENGINE)
        self.assertTrue(any("коммерческ" in text.lower()
                            for text, _ in messages), messages)

    def test_direct_activation_moss_rejected(self):
        with edition("commercial"):
            self._write_settings({"tts_engine": self.policy.DEFAULT_ENGINE})
            state = self._state()
            messages = self._messages(state)
            state.setTtsEngine("moss-tts-realtime")
            self.assertNotEqual(state.ttsEngine, "moss-tts-realtime")
            self.assertEqual(self._read_settings().get("tts_engine"),
                             self.policy.DEFAULT_ENGINE)
        self.assertTrue(any("moss" in text.lower() or "d-03" in text.lower()
                            for text, _ in messages), messages)


class OldProfileMigrationTests(UiPolicyCase):
    def _old_profile(self, engine: str) -> dict:
        data = {
            "tts_engine": engine,
            "voice_volume": 37,
            "hotkey": "ctrl+shift+f9",
            "target_lang": "en",
            "future_key": {"kept": True},
        }
        self._write_settings(data)
        return data

    def test_old_xtts_profile_handled(self):
        with edition("commercial"):
            self.policy.accept_cpml(self.sp.workspace())
            self._old_profile("xtts")
            state = self._state()
            saved = self._read_settings()
        self.assertEqual(state.ttsEngine, self.policy.DEFAULT_ENGINE)
        self.assertIn("xtts", state.startupNotice)
        self.assertEqual(saved["tts_engine"], self.policy.DEFAULT_ENGINE)

    def test_old_moss_profile_handled(self):
        with edition("commercial"):
            self._old_profile("moss-tts-realtime")
            state = self._state()
            saved = self._read_settings()
        self.assertEqual(state.ttsEngine, self.policy.DEFAULT_ENGINE)
        self.assertIn("moss-tts-realtime", state.startupNotice)
        self.assertEqual(saved["tts_engine"], self.policy.DEFAULT_ENGINE)

    def test_user_settings_preserved_by_migration(self):
        with edition("commercial"):
            original = self._old_profile("xtts")
            state = self._state()
            saved = self._read_settings()
        self.assertEqual(state.voiceVolume, 37)
        self.assertEqual(state.hotkeyCombo, "ctrl+shift+f9")
        self.assertEqual(state.targetLang, "en")
        for key, value in original.items():
            if key == "tts_engine":
                continue
            self.assertEqual(saved[key], value, key)

    def test_research_profile_availability_preserved(self):
        with edition("research"):
            self.policy.accept_cpml(self.sp.workspace())
            self._write_settings({"tts_engine": "xtts", "voice_volume": 51})
            state = self._state()
            self.assertEqual(state.ttsEngine, "xtts")
            self.assertIn("xtts", self._values(state))
            self._write_settings({"tts_engine": "moss-tts-realtime"})
            moss = self._state()
            self.assertEqual(moss.ttsEngine, "moss-tts-realtime")
            self.assertIn("moss-tts-realtime", self._values(moss))


class ConsistencyTests(UiPolicyCase):
    def test_ui_model_manager_and_runtime_agree(self):
        for name in ("commercial", "research"):
            with self.subTest(edition=name), edition(name):
                state = self._state()
                ui = set(self._values(state))
                catalog = {m["id"] for m in self.mreg._tts_models()}
                runtime = set(self.tb.engine_ids())
                self.assertEqual(ui, catalog)
                self.assertEqual(ui, runtime)
                self.assertIn(state.ttsEngine, ui)


if __name__ == "__main__":
    unittest.main()

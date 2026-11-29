"""Voice Studio: навигация по 18 подсказкам и прослушивание эталона.

Дефект RC1: QML обращался к `currentPromptRu()` / `currentPromptText()`
как к методам. Qt Quick не подписывается на notify-сигнал при вызове
метода, поэтому индекс менялся, а текст на экране — нет. Теперь это
Qt-свойства с notify=promptChanged.
"""

from __future__ import annotations

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
TOOLS = os.path.join(ROOT, "tools")
for path in (APP, QTAPP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

import prompt_library as plib  # noqa: E402


class VoiceNavigationCase(unittest.TestCase):
    def setUp(self):
        try:
            import voice_controller
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.controller = voice_controller.VoiceController()
        if len(self.controller._items) < 2:
            self.skipTest("нет манифеста подсказок")

    def texts(self):
        return (self.controller.currentPromptRu,
                self.controller.currentPromptText)

    def test_first_prompt_is_shown_on_open(self):
        self.assertEqual(self.controller.currentIndex, 0)
        ru, es = self.texts()
        self.assertTrue(ru)
        self.assertTrue(es)

    def test_next_changes_russian_spanish_and_index(self):
        ru1, es1 = self.texts()
        seen = []
        self.controller.nextPrompt()
        seen.append(self.controller.currentIndex)
        ru2, es2 = self.texts()
        self.assertEqual(seen, [1])
        self.assertNotEqual(ru1, ru2)
        self.assertNotEqual(es1, es2)

    def test_prev_returns_previous_prompt(self):
        ru1, es1 = self.texts()
        self.controller.nextPrompt()
        self.controller.nextPrompt()
        self.controller.prevPrompt()
        self.assertEqual(self.controller.currentIndex, 1)
        self.controller.prevPrompt()
        self.assertEqual(self.texts(), (ru1, es1))

    def test_prompt_changed_signal_fires(self):
        fired = []
        self.controller.promptChanged.connect(lambda: fired.append(1))
        self.controller.nextPrompt()
        self.controller.prevPrompt()
        self.assertEqual(len(fired), 2)

    def test_all_18_prompts_are_reachable_and_match_manifest(self):
        items = plib.manifest()
        self.assertGreaterEqual(len(items), 18)
        for index, item in enumerate(items):
            self.controller.selectPrompt(index)
            self.assertEqual(self.controller.currentIndex, index)
            self.assertEqual(self.controller.currentPromptRu, item["ru"])
            self.assertEqual(self.controller.currentPromptText, item["es"])

    def test_bounds_are_not_crossed(self):
        self.controller.selectPrompt(0)
        self.controller.prevPrompt()
        self.assertEqual(self.controller.currentIndex, 0)
        last = len(self.controller._items) - 1
        self.controller.selectPrompt(last)
        self.controller.nextPrompt()
        self.assertEqual(self.controller.currentIndex, last)

    def test_prompt_audio_is_available_for_every_prompt(self):
        for index in range(len(self.controller._items)):
            self.controller.selectPrompt(index)
            self.assertTrue(self.controller.promptAudioAvailable,
                            f"нет эталона для подсказки {index + 1}")
            self.assertTrue(plib.audio_path(index))


class PreviewCase(unittest.TestCase):
    def setUp(self):
        try:
            import voice_controller
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.controller = voice_controller.VoiceController()

    def test_missing_audio_reports_a_message(self):
        messages = []
        self.controller.statusMessage.connect(
            lambda text, kind="": messages.append(text))
        original = plib.audio_path
        plib.audio_path = lambda index: None
        try:
            self.controller.previewPrompt()
        finally:
            plib.audio_path = original
        self.assertTrue(messages)
        self.assertIn("нет файла эталона", messages[-1])

    def test_preview_does_not_change_profile_or_prompt(self):
        from ui import audio_play

        played: list[str] = []
        original = audio_play.player_toggle_file
        audio_play.player_toggle_file = (
            lambda path, studio=None: played.append(path) or True)
        try:
            before = self.controller.currentIndex
            self.controller.previewPrompt()
        finally:
            audio_play.player_toggle_file = original
        self.assertEqual(self.controller.currentIndex, before)
        self.assertEqual(len(played), 1)
        self.assertTrue(played[0].endswith(".wav"))


if __name__ == "__main__":
    unittest.main()

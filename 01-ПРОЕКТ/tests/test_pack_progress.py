"""Прогресс языкового пакета — в его карточке, а не только в общем статусе.

Дефект RC2: `_apply_pack()` обновлял `packageStatus`, но у карточки не было
своего состояния; между START и READY (2,3 ГБ) на экране ничего не менялось.
"""

from __future__ import annotations

import os
import sys
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for path in (os.path.join(ROOT, "app"), os.path.join(ROOT, "app", "qtapp")):
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakeTranslator:
    running = True
    ready = True

    def __init__(self):
        self.sent: list[dict] = []

    def send(self, msg):
        self.sent.append(dict(msg))
        return True


class PackProgressCase(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.fake = FakeTranslator()
        self.live._translator = self.fake

    def test_downloading_shows_mb_percent_speed_and_model(self):
        self.live.installPack("de")
        self.assertEqual(self.live.packProgress["de"]["state"], "CONNECTING")
        self.live._apply_pack({"event": "pack", "code": "de",
                               "state": "DOWNLOADING", "percent": 0,
                               "mb": 100.0, "expected_mb": 2300.0,
                               "model_name": "Helsinki-NLP/opus-mt-de-ru"})
        time.sleep(0.25)
        self.live._apply_pack({"event": "pack", "code": "de",
                               "state": "DOWNLOADING", "percent": 0,
                               "mb": 110.0, "expected_mb": 2300.0,
                               "model_name": "Helsinki-NLP/opus-mt-de-ru"})
        info = self.live.packProgress["de"]
        self.assertEqual(info["state"], "DOWNLOADING")
        self.assertAlmostEqual(info["mb"], 110.0)
        self.assertEqual(info["expected_mb"], 2300.0)
        self.assertEqual(info["percent"], 4)          # 110 / 2300
        self.assertGreater(info["speed"], 1.0)        # ~40 МБ/с на тесте
        self.assertIn("opus-mt-de-ru", info["model"])

    def test_ready_and_error_states(self):
        self.live.installPack("de")
        self.live._apply_pack({"event": "pack", "code": "de",
                               "state": "READY", "percent": 100})
        self.assertEqual(self.live.packProgress["de"]["state"], "READY")
        self.live.installPack("fr")
        self.live._apply_pack({"event": "pack", "code": "fr",
                               "state": "ERROR", "message": "нет сети"})
        self.assertEqual(self.live.packProgress["fr"]["state"], "ERROR")
        self.assertIn("нет сети", self.live.packProgress["fr"]["message"])

    def test_packs_do_not_mix(self):
        self.live.installPack("de")
        self.live.installPack("fr")
        self.live._apply_pack({"event": "pack", "code": "de",
                               "state": "DOWNLOADING", "mb": 50.0,
                               "expected_mb": 500.0})
        self.assertEqual(self.live.packProgress["de"]["mb"], 50.0)
        self.assertEqual(self.live.packProgress["fr"]["state"], "CONNECTING")

    def test_cancel_asks_engine_and_marks_state(self):
        self.live.cancelPack("de")
        self.assertTrue(any(m.get("cmd") == "model_cancel"
                            and m.get("request") == "pack:de"
                            for m in self.fake.sent))
        self.assertEqual(self.live.packProgress["de"]["state"], "CANCELLED")


class LanguageDirectionCase(unittest.TestCase):
    """Немецкий пакет — входящий канал, а не исходящий перевод."""

    def setUp(self):
        try:
            import app_state
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = app_state

    def test_german_not_in_outgoing_targets(self):
        items = self.module.AppState.targetLangItems.fget(None)
        values = [i["value"] for i in items]
        self.assertNotIn("de", values)

    def test_german_available_for_incoming(self):
        items = self.module.AppState.incomingLangItems.fget(None)
        values = [i["value"] for i in items]
        self.assertIn("de", values)


if __name__ == "__main__":
    unittest.main()


class PackCancelEvent(unittest.TestCase):
    """Отмена загрузки пакета — это CANCELLED, а не ERROR."""

    def setUp(self):
        try:
            import live_translate as lt
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет движка: {exc}")
        self.lt = lt

    def _engine(self, cancelled: bool):
        eng = object.__new__(self.lt.Engine)
        pack = {
            "code": "de", "models": [{"id": "repo/de", "installed": False}],
            "missing": ["repo/de"], "missing_mb": 100.0,
            "asr_supported": True, "tts_supported": True,
            "to_user": {"kind": "mt"}, "from_user": {"kind": "mt"},
        }
        eng.packs = lambda: [pack]

        def fake_download(repos, request, label=""):
            if cancelled:
                eng._progress_hook({"event": "download", "id": repos[0],
                                    "state": "CANCELLED", "request": request})
            return False

        eng.download_repos = fake_download
        events = []
        self._events = events
        eng._emit = events.append
        return eng

    def test_cancel_reports_cancelled(self):
        eng = self._engine(cancelled=True)
        import live_translate as lt
        sent = []
        original = lt.emit
        lt.emit = lambda payload: sent.append(payload)
        try:
            ok = eng.pack_install("de", "pack:de")
        finally:
            lt.emit = original
        self.assertFalse(ok)
        states = [e.get("state") for e in sent if e.get("event") == "pack"]
        self.assertIn("CANCELLED", states)
        self.assertNotIn("ERROR", states)

    def test_failure_without_cancel_is_error(self):
        eng = self._engine(cancelled=False)
        import live_translate as lt
        sent = []
        original = lt.emit
        lt.emit = lambda payload: sent.append(payload)
        try:
            eng.pack_install("de", "pack:de")
        finally:
            lt.emit = original
        states = [e.get("state") for e in sent if e.get("event") == "pack"]
        self.assertIn("ERROR", states)


if __name__ == "__main__":
    unittest.main()

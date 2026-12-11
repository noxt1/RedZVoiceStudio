"""Model Manager без запущенных AI-моделей.

Главный дефект ручного тестирования: каталог, языковые пакеты, выбор и
загрузка моделей не работали, пока не поднят движок, а движок не
поднимался без установленной ASR-модели. Здесь проверяется, что
управление моделями не требует инференса, а запуск перевода без весов
даёт понятный список недостающего.

Веса не скачиваются: кэш HuggingFace подменяется пустым временным
каталогом, модели в нём создаются пустыми файлами нужной формы.
"""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
TOOLS = os.path.join(ROOT, "tools")
QTAPP = os.path.join(APP, "qtapp")
for path in (APP, QTAPP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_translate  # noqa: E402
import model_registry as mreg  # noqa: E402
import tts_backends  # noqa: E402


class CacheCase(unittest.TestCase):
    """Общая фикстура: пустой временный кэш HF и чистый движок."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cache = os.environ.get("HF_HUB_CACHE")
        os.environ["HF_HUB_CACHE"] = self._tmp.name
        self.root = self._tmp.name
        self.engine = live_translate.Engine()

    def tearDown(self):
        if self._old_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = self._old_cache
        self._tmp.cleanup()

    def install(self, repo: str) -> None:
        base = os.path.join(self.root, "models--" + repo.replace("/", "--"))
        snap = os.path.join(base, "snapshots", "test")
        os.makedirs(snap, exist_ok=True)
        with open(os.path.join(snap, "config.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{}")
        with open(os.path.join(snap, "pytorch_model.bin"), "wb") as fh:
            fh.write(b"\0")


class MissingModelsTests(CacheCase):
    def test_missing_lists_asr_and_translation(self):
        missing = self.engine.missing_for_load()
        self.assertEqual(len(missing), 2, missing)
        self.assertIn("распознавания", missing[0])
        self.assertIn("ru->es", missing[1])

    def test_load_without_models_raises_models_missing(self):
        # Проверка идёт ДО import torch: на машине без torch тест всё равно
        # получает ModelsMissingError, а не ImportError.
        with self.assertRaises(live_translate.ModelsMissingError) as ctx:
            self.engine.load("")
        self.assertEqual(len(ctx.exception.missing), 2)

    def test_nothing_missing_when_asr_and_mt_installed(self):
        self.install(mreg.ASR_MODELS[0]["repo"])
        self.install("Helsinki-NLP/opus-mt-ru-es")
        self.assertEqual(self.engine.missing_for_load(), [])

    def test_load_reports_only_absent_part(self):
        self.install(mreg.ASR_MODELS[0]["repo"])
        missing = self.engine.missing_for_load()
        self.assertEqual(len(missing), 1)
        self.assertIn("ru->es", missing[0])


class SelectionTests(CacheCase):
    def test_select_asr_without_load_keeps_selection(self):
        repo = mreg.ASR_MODELS[0]["repo"]
        self.install(repo)
        self.assertFalse(self.engine.loaded)
        self.assertEqual(self.engine.set_asr(repo), repo)
        # Выбор сохранён, но веса не загружены: это разные состояния.
        self.assertEqual(self.engine.asr_wanted, repo)
        self.assertIsNone(self.engine.asr)
        self.assertEqual(self.engine.asr_model, "")

    def test_load_picks_selected_asr(self):
        repo = mreg.ASR_MODELS[1]["repo"]
        self.install(mreg.ASR_MODELS[0]["repo"])
        self.install(repo)
        self.engine.set_asr(repo)
        self.assertEqual(self.engine._pick_asr("balanced"), repo)

    def test_select_missing_asr_is_rejected(self):
        with self.assertRaises(RuntimeError):
            self.engine.set_asr("Helsinki-NLP/opus-mt-es-ru")

    def test_tts_state_ready_only_for_loaded_engine(self):
        zonos = mreg.model_by_id("zonos3-mini")
        qwen = mreg.model_by_id("qwen3-tts-0.6b")
        self.install(zonos["repo"])
        self.install(qwen["repo"])
        self.engine.tts = object()          # что-то загружено
        self.engine.tts_backend = types.SimpleNamespace(loaded=True)
        self.engine.tts_engine = "zonos3-mini"
        self.assertEqual(self.engine._model_state(zonos["repo"]), "READY")
        # Другая TTS-строка не должна выглядеть работающей.
        self.assertEqual(self.engine._model_state(qwen["repo"]), "STOPPED")

    def test_switch_tts_without_load_does_not_load_weights(self):
        with mock.patch.object(tts_backends, "model_installed",
                               return_value=True):
            ok = self.engine.switch_tts("qwen3-tts-0.6b")
        self.assertTrue(ok)
        self.assertEqual(self.engine.tts_engine, "qwen3-tts-0.6b")
        self.assertIsNone(self.engine.tts_backend)
        self.assertFalse(self.engine.loaded)


class ManagementCommandTests(unittest.TestCase):
    """GUI поднимает процесс без `load` для команд Model Manager."""

    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.module = live_engine
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.sent = []
        self.started = []
        live = self.live
        sent = self.sent

        class FakeTranslator:
            running = True

            def send(self, msg):
                sent.append(msg)
                return True

        def fake_start(load):
            self.started.append(load)
            live._translator = FakeTranslator()
            return True

        self.live._start_engine = fake_start

    def test_catalog_command_starts_engine_without_load(self):
        self.live.requestCatalog()
        self.assertEqual(self.started, [False])
        self.assertEqual(self.sent, [{"cmd": "catalog"}])

    def test_packs_command_works_with_stopped_inference(self):
        self.live.requestPacks()
        self.assertEqual(self.started, [False])
        self.assertEqual(self.sent, [{"cmd": "packs"}])

    def test_download_and_cancel_work_without_models(self):
        self.live.downloadModel("Helsinki-NLP/opus-mt-ru-es")
        self.live.cancelDownload("Helsinki-NLP/opus-mt-ru-es")
        self.assertEqual(self.started, [False])
        self.assertEqual([m["cmd"] for m in self.sent],
                         ["model_download", "model_cancel"])

    def test_load_models_autostarts_process_then_asks_load(self):
        self.live.loadModels()
        self.assertEqual(self.started, [False])
        self.assertEqual(self.sent, [{"cmd": "models_load"}])

    def test_missing_models_gives_actionable_error(self):
        self.live._on_event("models_missing", {
            "missing": ["модель распознавания речи (Whisper)"]})
        self.assertEqual(self.live.state, "ERROR")
        self.assertIn("не хватает моделей", self.live.error)
        self.assertIn("Модели", self.live.error)


if __name__ == "__main__":
    unittest.main()

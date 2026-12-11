"""Состояния менеджера моделей: установка, отмена, удаление, ошибка.

Проверяются причины, найденные в RC3 на втором ПК:

* недокачанный `.incomplete`-блоб больше не считается файлом весов;
* `HF_HOME`/`HUGGINGFACE_HUB_CACHE` — тот же кэш, что у huggingface_hub;
* после Cancel/Remove/ERROR модель не остаётся в «Загрузка»;
* удаление, которое Windows не дало выполнить, не выдаётся за успешное;
* GUI сохраняет ERROR/CANCELLED с причиной и разрешает повтор.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
TOOLS = os.path.join(ROOT, "tools")
QTAPP = os.path.join(APP, "qtapp")
for path in (APP, TOOLS, QTAPP):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_translate  # noqa: E402
import model_registry as mreg  # noqa: E402

REPO = "Helsinki-NLP/opus-mt-ru-es"


class CacheCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._old = {k: os.environ.get(k) for k in
                     ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE", "HF_HOME")}
        for key in self._old:
            os.environ.pop(key, None)
        os.environ["HF_HUB_CACHE"] = self.root
        self.engine = live_translate.Engine()

    def tearDown(self):
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def install(self, repo=REPO, weights=True, size=2 * 1024 * 1024):
        base = os.path.join(self.root, "models--" + repo.replace("/", "--"))
        snap = os.path.join(base, "snapshots", "rev")
        blobs = os.path.join(base, "blobs")
        os.makedirs(snap, exist_ok=True)
        os.makedirs(blobs, exist_ok=True)
        for name in ("config.json", "source.spm", "target.spm"):
            with open(os.path.join(snap, name), "w", encoding="utf-8") as fh:
                fh.write("{}")
        if weights:
            with open(os.path.join(blobs, "w"), "wb") as fh:
                fh.write(b"\0" * size)
            with open(os.path.join(snap, "pytorch_model.bin"), "wb") as fh:
                fh.write(b"\0" * size)
        return base, snap, blobs


class InstalledDetection(CacheCase):
    def test_valid_model_is_recognised_without_download(self):
        self.install()
        # Фикстура весит 2 МБ, а каталог ждёт ~300 МБ: размер не должен
        # мешать распознаванию.
        self.engine._expected_mb = lambda repo: 2.0
        self.assertTrue(mreg.installed(REPO))
        self.assertTrue(self.engine.verify_repo(REPO)["ok"])
        row = next(m for m in self.engine.catalog() if m["repo"] == REPO)
        self.assertTrue(row["installed"])
        self.assertNotEqual(row["state"], "DOWNLOADING")

    def test_incomplete_download_is_not_installed(self):
        base, _snap, blobs = self.install(weights=False)
        with open(os.path.join(blobs, "pytorch_model.bin.incomplete"),
                  "wb") as fh:
            fh.write(b"\0" * 4096)
        self.assertFalse(mreg.installed(REPO),
                         "оборванная загрузка выдана за установленную")
        res = self.engine.verify_repo(REPO)
        self.assertFalse(res["ok"])
        self.assertTrue(any("установлен" in m or "вес" in m
                            for m in res["missing"]))

    def test_empty_weight_file_is_not_installed(self):
        base, snap, _blobs = self.install(weights=False)
        with open(os.path.join(snap, "pytorch_model.bin"), "wb"):
            pass
        self.assertFalse(mreg.installed(REPO))
        self.assertFalse(self.engine.verify_repo(REPO)["ok"])

    def test_hf_home_cache_is_the_same_cache(self):
        os.environ.pop("HF_HUB_CACHE", None)
        home = os.path.join(self.root, "hf-home")
        os.environ["HF_HOME"] = home
        self.assertEqual(mreg.hf_hub_dir(), os.path.join(home, "hub"))
        self.assertEqual(live_translate._hf_hub_dir(), mreg.hf_hub_dir())
        base = os.path.join(home, "hub",
                            "models--" + REPO.replace("/", "--"))
        snap = os.path.join(base, "snapshots", "rev")
        os.makedirs(snap, exist_ok=True)
        for name in ("config.json", "pytorch_model.bin"):
            with open(os.path.join(snap, name), "wb") as fh:
                fh.write(b"\0" * 16)
        self.assertTrue(mreg.installed(REPO),
                        "модель из HF_HOME не распознана")

    def test_cache_without_write_access_reports_path(self):
        self.assertEqual(mreg.cache_problem(), "")
        blocker = os.path.join(self.root, "not-a-dir")
        with open(blocker, "w", encoding="utf-8") as fh:
            fh.write("x")
        os.environ["HF_HUB_CACHE"] = os.path.join(blocker, "hub")
        problem = mreg.cache_problem()
        self.assertIn("нет доступа", problem)
        self.assertIn("not-a-dir", problem)


class StateMachine(CacheCase):
    def test_cancel_clears_downloading_state(self):
        with mock.patch.object(self.engine, "_download_one_locked",
                               return_value=False):
            self.engine._download_cancelled.add("req")
            ok = self.engine.download_repos([REPO], "req")
        self.assertFalse(ok)
        self.assertNotIn(REPO, self.engine._download_ids)
        self.assertEqual(self.engine._model_state(REPO), "NOT INSTALLED")

    def test_error_clears_downloading_state(self):
        with mock.patch.object(self.engine, "_download_one_locked",
                               return_value=False):
            self.engine.download_repos([REPO], "req")
        self.assertNotIn(REPO, self.engine._download_ids)
        row = next(m for m in self.engine.catalog() if m["repo"] == REPO)
        self.assertEqual(row["state"], "NOT INSTALLED")

    def test_remove_deletes_and_reports_state(self):
        self.install()
        res = self.engine.remove_model(REPO)
        self.assertTrue(res["ok"])
        self.assertFalse(mreg.installed(REPO))
        row = next(m for m in self.engine.catalog() if m["repo"] == REPO)
        self.assertFalse(row["installed"])

    def test_failed_remove_is_not_reported_as_success(self):
        self.install()
        with mock.patch.object(live_translate.shutil, "rmtree",
                               return_value=None):
            res = self.engine.remove_model(REPO)
        self.assertFalse(res["ok"])
        self.assertIn("не удалось удалить", res.get("error", ""))
        self.assertTrue(mreg.installed(REPO))


class GuiStates(unittest.TestCase):
    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.sent = []
        sent = self.sent

        class FakeTranslator:
            running = True

            def send(self, msg):
                sent.append(msg)
                return True

        self.live._translator = FakeTranslator()
        self.live._start_engine = lambda load: True

    def test_cancel_leaves_cancelled_state_without_downloading(self):
        self.live.downloadModel(REPO)
        self.assertEqual(self.live.downloads[REPO]["state"], "CONNECTING")
        self.live.cancelDownload(REPO)
        self.assertEqual(self.live.downloads[REPO]["state"], "CANCELLED")
        self.assertEqual([m["cmd"] for m in self.sent],
                         ["model_download", "model_cancel"])

    def test_error_keeps_reason_and_retry(self):
        self.live.downloadModel(REPO)
        self.live._on_event("download", {
            "event": "download", "id": REPO, "request": REPO,
            "state": "ERROR", "message": "Permission denied: cache"})
        entry = self.live.downloads[REPO]
        self.assertEqual(entry["state"], "ERROR")
        self.assertIn("Permission denied", entry["message"])
        # повторная загрузка снова переводит карточку в CONNECTING
        self.live.downloadModel(REPO)
        self.assertEqual(self.live.downloads[REPO]["state"], "CONNECTING")

    def test_ready_clears_entry_and_refreshes_catalog(self):
        self.live.downloadModel(REPO)
        self.live._on_event("download", {
            "event": "download", "id": REPO, "request": REPO,
            "state": "READY", "percent": 100})
        self.assertNotIn(REPO, self.live.downloads)
        self.assertIn({"cmd": "catalog"}, self.sent)

    def test_remove_failure_is_shown_to_user(self):
        errors = []
        self.live.errorMessage.connect(errors.append)
        self.live._on_event("model_removed", {
            "id": REPO, "ok": False,
            "error": "не удалось удалить: файлы заняты"})
        self.assertTrue(errors)
        self.assertIn("файлы заняты", errors[-1])


if __name__ == "__main__":
    unittest.main()


class EngineStatusRegressionTests(unittest.TestCase):
    """Регрессии синхронизации общего состояния Engine и моделей (RC5.7)."""

    def setUp(self):
        try:
            import live_engine
        except Exception as exc:  # noqa: BLE001
            self.skipTest(f"нет PySide6: {exc}")
        self.live_engine = live_engine
        self.live = live_engine.LiveEngine()
        self.addCleanup(self.live.shutdown)
        self.sent: list[dict] = []

        class FakeTranslator:
            running = True
            ready = False

            def send(self, msg):
                return True

            def set_lang(self, *a, **k):
                return None

            def set_mode(self, *a, **k):
                return None

            def set_auto_download(self, *a, **k):
                return None

            def set_src_lang(self, *a, **k):
                return None

            def set_peer_lang(self, *a, **k):
                return None

            def set_incoming_lang(self, *a, **k):
                return None

            def set_liveliness(self, *a, **k):
                return None

            def set_asr_model(self, *a, **k):
                return None

            def request_models(self):
                return None

        self.fake = FakeTranslator()
        self.live._translator = self.fake
        self.live._start_engine = lambda load: True
        self.sent = []
        self.fake.send = lambda msg: self.sent.append(msg) or True

    def test_engine_starts_and_components_load(self):
        self.live._on_event("state", {"ready": True})
        self.assertTrue(self.live.ready)
        self.assertEqual(self.live.error, "")

    def test_asr_loaded_but_mt_missing_is_not_ready(self):
        self.live._on_event("models_missing", {
            "missing": ["Helsinki-NLP/opus-mt-ru-es"]})
        self.assertFalse(self.live.ready)
        self.assertIn("не хватает моделей", self.live.error)

    def test_mt_load_failure_sets_error_and_not_ready(self):
        self.live._on_event("error", "MT load failed")
        self.assertFalse(self.live.ready)
        self.assertEqual(self.live.error, "MT load failed")

    def test_component_recovers_from_error_to_ready(self):
        self.live._on_event("error", "MT load failed")
        self.assertFalse(self.live.ready)
        self.live._on_event("state", {"ready": True})
        self.assertTrue(self.live.ready)
        self.assertEqual(self.live.error, "")

    def test_unexpected_engine_exit_sets_error(self):
        self.live._on_event("process_exit", {"exit_code": 1})
        self.assertFalse(self.live.ready)
        self.assertIn("движок завершился", self.live.error)

    def test_gui_state_updates_after_error_event(self):
        states: list[str] = []
        self.live.stateChanged.connect(states.append)
        self.live._on_event("error", "boom")
        self.assertIn("ERROR", states)
        self.assertFalse(self.live.ready)

    def test_gui_state_updates_after_ready_event(self):
        states: list[str] = []
        self.live.stateChanged.connect(states.append)
        self.live._on_event("state", {"ready": True})
        self.assertIn("READY", states)
        self.assertTrue(self.live.ready)

    def test_no_false_overall_ready_after_mt_failure(self):
        self.live._on_event("state", {"ready": True})
        self.assertTrue(self.live.ready)
        self.live._on_event("error", "MT load failed")
        self.assertFalse(self.live.ready)
        # Повторная готовность должна прийти только после явного ready.
        self.live._on_event("models_missing", {"missing": ["mt"]})
        self.assertFalse(self.live.ready)

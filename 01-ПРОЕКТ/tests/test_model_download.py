"""Реальная загрузка моделей: дочерний процесс, прогресс, отмена, ошибки.

Дефект RC1: `_download_one` запускал загрузчик с stdout/stderr=PIPE и
читал оба потока только после выхода. Полосы tqdm заполняли буфер
stderr (64 КБ), ребёнок блокировался на записи, а движок бесконечно ждал
его завершения — загрузка «не начиналась». Плюс событие `download_run`
терялось в `live_client`, поэтому UI не видел ни старта, ни конца.

Здесь вместо HuggingFace запускается поддельный загрузчик (настоящий
дочерний процесс, настоящие pipe). Он пишет те же JSON-строки прогресса,
что и `download_model.py`, и создаёт файлы в кэше — движок должен
показать CONNECTING → DOWNLOADING → INSTALLING → READY, а при отмене
действительно убить процесс.
"""

from __future__ import annotations

import os
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, "app")
TOOLS = os.path.join(ROOT, "tools")
for path in (APP, TOOLS):
    if path not in sys.path:
        sys.path.insert(0, path)

import live_translate  # noqa: E402
import packaging_rules  # noqa: E402

FAKE = textwrap.dedent('''
    import json, os, sys, time

    argv = sys.argv[1:]
    repo = argv[argv.index("--repo") + 1]
    cache = argv[argv.index("--cache-dir") + 1]
    mode = os.environ.get("FAKE_DOWNLOAD_MODE", "ok")
    target = os.path.join(cache, "models--" + repo.replace("/", "--"), "blobs")
    os.makedirs(target, exist_ok=True)

    def out(payload):
        sys.stdout.write(json.dumps(payload) + "\\n")
        sys.stdout.flush()

    total = 4 * 1024 * 1024
    out({"event": "total", "repo": repo, "total_bytes": total})
    steps = 4 if mode != "slow" else 60
    for i in range(steps):
        time.sleep(0.35 if mode == "slow" else 0.05)
        with open(os.path.join(target, "part%02d.bin" % i), "wb") as fh:
            fh.write(b"x" * (1024 * 1024))
        out({"event": "progress", "repo": repo, "mb": float(i + 1),
             "total_mb": 4.0, "percent": int(min(99, (i + 1) * 100 / 4))})
    if mode == "error":
        sys.stderr.write("ошибка сети: connection reset by peer\\n")
        sys.exit(1)
    out({"event": "done", "repo": repo, "path": target})
    print(target)
''')


class DownloadCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._old_cache = os.environ.get("HF_HUB_CACHE")
        self._old_script = os.environ.get("AURALOOM_DOWNLOAD_SCRIPT")
        self._old_mode = os.environ.get("FAKE_DOWNLOAD_MODE")
        os.environ["HF_HUB_CACHE"] = os.path.join(self.root, "hub")
        os.makedirs(os.environ["HF_HUB_CACHE"], exist_ok=True)
        script = os.path.join(self.root, "fake_download.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write(FAKE)
        os.environ["AURALOOM_DOWNLOAD_SCRIPT"] = script
        os.environ.pop("FAKE_DOWNLOAD_MODE", None)
        self.events: list[dict] = []
        self._real_emit = live_translate.emit
        live_translate.emit = self._collect
        self.engine = live_translate.Engine()
        self.engine.verify_repo = lambda repo: {
            "id": repo, "ok": True, "size_mb": 4.0, "missing": []}

    def tearDown(self):
        live_translate.emit = self._real_emit
        for key, value in (("HF_HUB_CACHE", self._old_cache),
                           ("AURALOOM_DOWNLOAD_SCRIPT", self._old_script),
                           ("FAKE_DOWNLOAD_MODE", self._old_mode)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def _collect(self, payload: dict) -> None:
        self.events.append(dict(payload))

    def states(self) -> list[str]:
        return [e.get("state") for e in self.events
                if e.get("event") == "download"]

    def test_success_runs_child_process_and_reaches_ready(self):
        ok = self.engine.download_repos(["fake/model"], "fake/model")
        self.assertTrue(ok)
        states = self.states()
        for expected in ("CONNECTING", "DOWNLOADING", "INSTALLING", "READY"):
            self.assertIn(expected, states)
        self.assertLess(states.index("CONNECTING"),
                        states.index("DOWNLOADING"))
        run = [e for e in self.events if e.get("event") == "download_run"]
        self.assertEqual(run[0]["state"], "START")
        self.assertEqual(run[0]["total"], 1)
        self.assertEqual(run[-1]["state"], "READY")

    def test_progress_reports_real_megabytes_from_child(self):
        self.engine.download_repos(["fake/model"], "fake/model")
        seen = [e for e in self.events
                if e.get("state") == "DOWNLOADING" and e.get("mb")]
        self.assertTrue(seen, "прогресс не передавался")
        self.assertGreaterEqual(seen[-1]["mb"], 1.0)
        self.assertGreater(seen[-1]["percent"], 0)
        self.assertLessEqual(seen[-1]["percent"], 99)

    def test_network_error_is_reported_with_message(self):
        os.environ["FAKE_DOWNLOAD_MODE"] = "error"
        ok = self.engine.download_repos(["fake/model"], "fake/model")
        self.assertFalse(ok)
        errors = [e for e in self.events
                  if e.get("state") == "ERROR" and e.get("message")]
        self.assertTrue(errors)
        self.assertIn("ошибка сети", errors[-1]["message"])
        self.assertNotIn("READY", self.states())

    def test_missing_repo_does_not_report_ready(self):
        self.engine.verify_repo = lambda repo: {
            "id": repo, "ok": False, "missing": ["нет весов"]}
        ok = self.engine.download_repos(["fake/model"], "fake/model")
        self.assertFalse(ok)
        self.assertNotIn("READY", self.states())
        self.assertIn("ERROR", self.states())

    def test_cancel_stops_child_and_reports_cancelled(self):
        os.environ["FAKE_DOWNLOAD_MODE"] = "slow"
        result: list[bool] = []
        thread = threading.Thread(
            target=lambda: result.append(
                self.engine.download_repos(["fake/model"], "fake/model")))
        thread.start()
        deadline = time.time() + 20
        while time.time() < deadline and "DOWNLOADING" not in self.states():
            time.sleep(0.1)
        self.engine.cancel_download("fake/model")
        thread.join(timeout=25)
        self.assertFalse(thread.is_alive(), "загрузка не остановилась")
        self.assertIn("CANCELLED", self.states())
        self.assertNotIn("READY", self.states())
        run = [e for e in self.events if e.get("event") == "download_run"]
        self.assertEqual(run[-1]["state"], "CANCELLED")

    def test_retry_after_cancel_downloads_again(self):
        os.environ["FAKE_DOWNLOAD_MODE"] = "slow"
        thread = threading.Thread(
            target=lambda: self.engine.download_repos(["fake/model"],
                                                     "fake/model"))
        thread.start()
        deadline = time.time() + 20
        while time.time() < deadline and "DOWNLOADING" not in self.states():
            time.sleep(0.1)
        self.engine.cancel_download("fake/model")
        thread.join(timeout=25)
        os.environ["FAKE_DOWNLOAD_MODE"] = "ok"
        self.events.clear()
        ok = self.engine.download_repos(["fake/model"], "fake/model")
        self.assertTrue(ok, "повторная загрузка не прошла")
        self.assertIn("READY", self.states())

    def test_installed_model_is_not_downloaded_again(self):
        snap = os.path.join(self.root, "hub", "models--fake--model",
                            "snapshots", "rev")
        os.makedirs(snap, exist_ok=True)
        # Полная установка HF-снапшота: config + непустые веса.
        with open(os.path.join(snap, "config.json"), "w",
                  encoding="utf-8") as fh:
            fh.write("{}")
        with open(os.path.join(snap, "model.safetensors"), "wb") as fh:
            fh.write(b"0")
        self.engine.download_repos(["fake/model"], "fake/model")
        self.assertNotIn("CONNECTING", self.states())
        self.assertIn("READY", self.states())

    def test_several_repos_are_downloaded_in_order(self):
        ok = self.engine.download_repos(
            ["fake/main", "fake/tokenizer"], "fake/main")
        self.assertTrue(ok)
        ready = [e["id"] for e in self.events
                 if e.get("event") == "download" and e.get("state") == "READY"]
        self.assertEqual(ready, ["fake/main", "fake/tokenizer"])
        run = [e for e in self.events if e.get("event") == "download_run"]
        self.assertEqual(run[0]["total"], 2)


if __name__ == "__main__":
    unittest.main()


class ClientEventRouting(unittest.TestCase):
    """live_client обязан пропускать события загрузки в UI.

    RC1: `download_run` не входил в список forward-событий, поэтому
    начало и конец загрузки терялись — `_apply_download_run` в
    live_engine был недостижим, кнопка «Отменить» не появлялась.
    """

    def _client(self):
        import live_client

        events: list[tuple[str, dict]] = []
        tr = live_client.LiveTranslator(None, "script.py", "")
        tr.on_event = lambda kind, data: events.append((kind, data))
        return tr, events

    def test_download_run_reaches_ui(self):
        tr, events = self._client()
        tr._lines.put((tr._proc_gen,
                       '{"event": "download_run", "state": "START", "total": 2}'))
        tr._lines.put((tr._proc_gen,
                       '{"event": "download_run", "state": "READY", "total": 2}'))
        tr.poll()
        kinds = [k for k, _d in events]
        self.assertEqual(kinds, ["download_run", "download_run"])
        self.assertEqual(events[0][1]["total"], 2)

    def test_model_events_reach_ui(self):
        tr, events = self._client()
        for line in ('{"event": "download", "id": "a", "state": "DOWNLOADING"}',
                     '{"event": "catalog_refreshed", "ok": true}',
                     '{"event": "tts_error", "message": "нет весов"}'):
            tr._lines.put((tr._proc_gen, line))
        tr.poll()
        self.assertEqual([k for k, _d in events],
                         ["download", "catalog_refreshed", "tts_error"])


class DownloadScriptResolution(unittest.TestCase):
    """Owner finding: в собранной версии download_model.py не находился.

    Реальный лог: `python.exe: can't open file
    '..._MEI000047182\\tools\\download_model.py'`. Причина — путь строился
    только от `__file__` внутри бандла, а скрипта в allowlist не было.
    Эти тесты не требуют сети и не трогают рабочий кэш моделей.
    """

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._old_script = os.environ.pop("AURALOOM_DOWNLOAD_SCRIPT", None)
        self._old_file = live_translate.__file__
        self._old_cwd = os.getcwd()

    def tearDown(self):
        live_translate.__file__ = self._old_file
        os.chdir(self._old_cwd)
        if self._old_script is not None:
            os.environ["AURALOOM_DOWNLOAD_SCRIPT"] = self._old_script
        else:
            os.environ.pop("AURALOOM_DOWNLOAD_SCRIPT", None)
        self._tmp.cleanup()

    def test_allowlist_ships_the_downloader(self):
        # Причина дефекта: файла не было в APP_TOOL_FILES, поэтому
        # PyInstaller его не включал.
        self.assertIn("download_model.py", packaging_rules.APP_TOOL_FILES)
        self.assertNotIn("download_model.py",
                         packaging_rules.app_tool_missing(ROOT))

    def test_script_found_next_to_live_translate(self):
        script = live_translate._download_script()
        self.assertTrue(script.endswith("download_model.py"))
        self.assertTrue(os.path.isfile(script))

    def test_script_falls_back_to_meipass_tools(self):
        bundle = os.path.join(self.root, "bundle")
        inside = os.path.join(self.root, "no_tools_here")
        os.makedirs(os.path.join(bundle, "tools"))
        os.makedirs(inside)
        target = os.path.join(bundle, "tools", "download_model.py")
        with open(target, "w", encoding="utf-8") as fh:
            fh.write("# bundled downloader\n")
        live_translate.__file__ = os.path.join(inside, "live_translate.py")
        with mock.patch.object(sys, "_MEIPASS", bundle, create=True):
            self.assertEqual(live_translate._download_script(), target)

    def test_missing_script_reports_specific_error_and_never_spawns(self):
        live_translate.__file__ = os.path.join(self.root, "tools",
                                              "live_translate.py")
        os.chdir(self.root)
        events: list[dict] = []
        old_emit = live_translate.emit
        live_translate.emit = events.append
        engine = live_translate.Engine()
        try:
            with mock.patch.object(sys, "_MEIPASS", "", create=True), \
                    mock.patch.object(sys, "executable",
                                      os.path.join(self.root, "python.exe")), \
                    mock.patch.object(live_translate.subprocess, "Popen",
                                      side_effect=AssertionError(
                                          "загрузчик не должен запускаться")):
                ok = engine.download_repos(["fake/model"], "fake/model")
        finally:
            live_translate.emit = old_emit
        self.assertFalse(ok)
        errors = [e for e in events
                  if e.get("event") == "download" and e.get("state") == "ERROR"]
        self.assertTrue(errors)
        message = errors[-1]["message"]
        self.assertIn("download_model.py", message)
        self.assertIn("tools", message)
        self.assertIn("AURALOOM_DOWNLOAD_SCRIPT", message)


class DownloadCachePaths(DownloadCase):
    """Каталог кэша с пробелами/Unicode и повтор после обрыва."""

    def test_cache_dir_with_spaces_and_unicode(self):
        cache = os.path.join(self.root, "кэш моделей HF", "hub")
        os.environ["HF_HUB_CACHE"] = cache
        ok = self.engine.download_repos(["fake/model"], "fake/model")
        self.assertTrue(ok)
        self.assertIn("READY", self.states())
        self.assertTrue(os.path.isdir(
            os.path.join(cache, "models--fake--model", "blobs")))

    def test_retry_after_error_runs_the_downloader_again(self):
        os.environ["FAKE_DOWNLOAD_MODE"] = "error"
        self.assertFalse(
            self.engine.download_repos(["fake/model"], "fake/model"))
        self.assertNotIn("READY", self.states())
        os.environ["FAKE_DOWNLOAD_MODE"] = "ok"
        self.events.clear()
        self.assertTrue(
            self.engine.download_repos(["fake/model"], "fake/model"))
        self.assertIn("CONNECTING", self.states())
        self.assertIn("READY", self.states())

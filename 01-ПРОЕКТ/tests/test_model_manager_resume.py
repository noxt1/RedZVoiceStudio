"""Stage 5.3: Model Manager не начинает загрузку заново и не врёт про установку.

Проверяется:
* новая загрузка НЕ передаёт --force (оборванная продолжается, а не
  начинается с нуля); force остаётся только для явной переустановки;
* при нехватке места загрузчик не запускается, а причина уходит в UI;
* проверка целостности сравнивает размер снапшота, а не всего репозитория
  (у найденных на HF моделей size_mb — сумма всех ревизий), и не объявляет
  полную загрузку неполной;
* каталог переиспользует скачанное после «перезапуска».
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "tools")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import live_translate as lt  # noqa: E402


class DownloadPolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._old_cache = os.environ.get("HF_HUB_CACHE")
        os.environ["HF_HUB_CACHE"] = os.path.join(self.root, "hub")
        os.makedirs(os.environ["HF_HUB_CACHE"], exist_ok=True)
        self.eng = lt.Engine()
        self.eng.verify_repo = lambda repo: {"ok": False}  # type: ignore[method-assign]
        self.calls: list[bool] = []

        def fake_download(repo, request, label, force=False):
            self.calls.append(bool(force))
            return True

        self.eng._download_one = fake_download  # type: ignore[method-assign]

    def tearDown(self) -> None:
        if self._old_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = self._old_cache
        self._tmp.cleanup()

    def test_new_download_resumes_without_force(self) -> None:
        self.eng.download_repos(["test/repo"], "req")
        self.assertEqual(self.calls, [False])

    def test_explicit_reinstall_uses_force(self) -> None:
        self.eng.download_repos(["test/repo"], "req", reinstall=True)
        self.assertEqual(self.calls, [True])


class DiskPreflightTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cache = os.environ.get("HF_HUB_CACHE")
        os.environ["HF_HUB_CACHE"] = os.path.join(self._tmp.name, "hub")
        os.makedirs(os.environ["HF_HUB_CACHE"], exist_ok=True)
        self.eng = lt.Engine()
        self.events: list[dict] = []

    def tearDown(self) -> None:
        if self._old_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = self._old_cache
        self._tmp.cleanup()

    def test_no_space_reports_error_and_never_spawns(self) -> None:
        usage = shutil._ntuple_diskusage(total=10, used=9, free=1024 * 1024)
        with mock.patch.object(lt.shutil, "disk_usage", return_value=usage), \
                mock.patch.object(self.eng, "_expected_mb", return_value=2000.0), \
                mock.patch.object(lt.mreg, "cache_problem", return_value=""), \
                mock.patch.object(lt.subprocess, "Popen",
                                  side_effect=AssertionError("не должен запускаться")), \
                mock.patch.object(lt, "emit", self.events.append):
            ok = self.eng._download_one_locked("test/repo", "req", "")
        self.assertFalse(ok)
        self.assertTrue(any(e.get("state") == "ERROR" and
                            "недостаточно места" in str(e.get("message"))
                            for e in self.events))


def _make_snapshot(hub: str, repo: str, files: dict) -> str:
    base = os.path.join(hub, "models--" + repo.replace("/", "--"),
                        "snapshots", "rev1")
    os.makedirs(base, exist_ok=True)
    for name, payload in files.items():
        with open(os.path.join(base, name), "wb") as fh:
            fh.write(payload)
    return base


class VerifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._old_cache = os.environ.get("HF_HUB_CACHE")
        os.environ["HF_HUB_CACHE"] = os.path.join(self._tmp.name, "hub")
        os.makedirs(os.environ["HF_HUB_CACHE"], exist_ok=True)
        self.eng = lt.Engine()

    def tearDown(self) -> None:
        if self._old_cache is None:
            os.environ.pop("HF_HUB_CACHE", None)
        else:
            os.environ["HF_HUB_CACHE"] = self._old_cache
        self._tmp.cleanup()

    def _snapshot(self) -> None:
        _make_snapshot(os.environ["HF_HUB_CACHE"], "test/repo",
                       {"config.json": b"{}", "model.bin": b"x" * 1024})

    def test_incomplete_against_known_size_fails(self) -> None:
        self._snapshot()
        with mock.patch.object(self.eng, "_expected_mb", return_value=1000.0), \
                mock.patch.object(lt.mreg, "model_by_id", return_value={}):
            res = self.eng.verify_repo("test/repo")
        self.assertFalse(res["ok"])
        self.assertTrue(any("неполные" in m for m in res["missing"]))

    def test_discovered_model_size_is_not_compared_to_repo_total(self) -> None:
        # У найденной модели size_mb = объём ВСЕГО репозитория со всеми
        # ревизиями; полный снапшот из одной ревизии меньше и раньше
        # ложно объявлялся неполным.
        self._snapshot()
        with mock.patch.object(self.eng, "_expected_mb", return_value=1000.0), \
                mock.patch.object(lt.mreg, "model_by_id",
                                  return_value={"discovered": True}):
            res = self.eng.verify_repo("test/repo")
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["snapshot_mb"], round(1024 / 1048576.0, 1))

    def test_missing_weights_fails(self) -> None:
        _make_snapshot(os.environ["HF_HUB_CACHE"], "test/repo",
                       {"config.json": b"{}"})
        with mock.patch.object(self.eng, "_expected_mb", return_value=0.0):
            res = self.eng.verify_repo("test/repo")
        self.assertFalse(res["ok"])


FAKE = r'''
import json, os, sys
argv = sys.argv[1:]
repo = argv[argv.index("--repo") + 1]
cache = argv[argv.index("--cache-dir") + 1]
with open(os.environ["FAKE_ARGV_LOG"], "a", encoding="utf-8") as fh:
    fh.write(json.dumps(argv) + "\n")
snap = os.path.join(cache, "models--" + repo.replace("/", "--"),
                    "snapshots", "rev1")
os.makedirs(snap, exist_ok=True)
open(os.path.join(snap, "config.json"), "w").write("{}")
open(os.path.join(snap, "model.bin"), "wb").write(b"x" * 1024)
print(json.dumps({"event": "total", "repo": repo, "total_bytes": 1024}))
print(json.dumps({"event": "progress", "repo": repo, "mb": 1.0,
                  "total_mb": 1.0, "percent": 50}))
print(json.dumps({"event": "done", "repo": repo, "path": snap, "mb": 1.0}))
print(snap)
'''


class ResumeArgvTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._old = {k: os.environ.get(k) for k in
                     ("HF_HUB_CACHE", "AURALOOM_DOWNLOAD_SCRIPT",
                      "FAKE_ARGV_LOG")}
        os.environ["HF_HUB_CACHE"] = os.path.join(self.root, "hub")
        os.makedirs(os.environ["HF_HUB_CACHE"], exist_ok=True)
        script = os.path.join(self.root, "fake_dl.py")
        with open(script, "w", encoding="utf-8") as fh:
            fh.write(FAKE)
        os.environ["AURALOOM_DOWNLOAD_SCRIPT"] = script
        os.environ["FAKE_ARGV_LOG"] = os.path.join(self.root, "argv.log")
        self.eng = lt.Engine()
        self.eng.verify_repo = lambda repo: {"ok": True, "size_mb": 0.0}  # type: ignore[method-assign]

    def tearDown(self) -> None:
        for key, value in self._old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def _argv(self) -> list[list[str]]:
        with open(os.environ["FAKE_ARGV_LOG"], encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]

    def test_resume_by_default_and_force_only_on_reinstall(self) -> None:
        with mock.patch.object(self.eng, "_expected_mb", return_value=0.0):
            self.assertTrue(self.eng._download_one_locked("test/repo", "r1", ""))
            self.assertTrue(self.eng._download_one_locked(
                "test/repo", "r2", "", force=True))
        rows = self._argv()
        self.assertEqual(len(rows), 2)
        self.assertNotIn("--force", rows[0])
        self.assertIn("--force", rows[1])


if __name__ == "__main__":
    unittest.main()

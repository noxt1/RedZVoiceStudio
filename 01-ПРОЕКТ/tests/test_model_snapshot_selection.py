"""Выбор снапшота HF: полный вместо самого свежего (регресс RC5.7).

Неполная ревизия (например, PR-загрузка только с model.safetensors) может
быть новее по mtime. Движок обязан брать ревизию `refs/main` и только
полный снапшот (config.json + непустые веса), иначе transformers падает:
"Unrecognized model ... Should have a `model_type` key in its config.json".
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

import model_registry  # noqa: E402

REPO = "Helsinki-NLP/opus-mt-ru-es"
FULL = "f7fd0cd65fab" + "0" * 26
PARTIAL = "6d7aef0a" + "0" * 27


def _write(path: str, text: str = "x", size: int = 0) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text if not size else "x" * size)


class SnapshotCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._env = {k: os.environ.get(k)
                     for k in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE",
                               "HF_HOME")}
        for key in self._env:
            os.environ.pop(key, None)
        os.environ["HF_HUB_CACHE"] = os.path.join(self.tmp.name, "hub")
        self.addCleanup(self._restore)
        self.base = os.path.join(
            os.environ["HF_HUB_CACHE"], "models--" + REPO.replace("/", "--"))
        os.makedirs(os.path.join(self.base, "snapshots"))
        os.makedirs(os.path.join(self.base, "refs"))

    def _restore(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def _snapshot(self, rev: str, *, config: bool = True,
                  weights: bool = True, mtime: int = 0) -> str:
        folder = os.path.join(self.base, "snapshots", rev)
        os.makedirs(folder, exist_ok=True)
        if config:
            _write(os.path.join(folder, "config.json"),
                   '{"model_type": "marian"}')
        if weights:
            _write(os.path.join(folder, "pytorch_model.bin"), size=32)
        stamp = time.time() + mtime
        os.utime(folder, (stamp, stamp))
        return folder

    def _main(self, rev: str) -> None:
        _write(os.path.join(self.base, "refs", "main"), rev + "\n")

    def test_main_revision_wins_over_newer_partial(self):
        full = self._snapshot(FULL)
        self._snapshot(PARTIAL, config=False, weights=True, mtime=600)
        self._main(FULL)
        self.assertEqual(model_registry.snapshot_dir(REPO), full)
        self.assertTrue(model_registry.installed(REPO))

    def test_partial_main_falls_back_to_complete_snapshot(self):
        full = self._snapshot(FULL, mtime=10)
        self._snapshot(PARTIAL, config=False, mtime=900)
        self._main(PARTIAL)
        self.assertEqual(model_registry.snapshot_dir(REPO), full)

    def test_only_partial_is_not_installed_and_explains_why(self):
        self._snapshot(PARTIAL, config=False, mtime=900)
        self._main(PARTIAL)
        self.assertIsNone(model_registry.snapshot_dir(REPO))
        self.assertFalse(model_registry.installed(REPO))
        problem = model_registry.snapshot_problem(REPO)
        self.assertIn("config.json", problem)
        self.assertIn(PARTIAL[:8], problem)

    def test_no_weights_is_not_complete(self):
        folder = self._snapshot(FULL, weights=False)
        self.assertFalse(model_registry.snapshot_complete(folder))
        self._main(FULL)
        self.assertIsNone(model_registry.snapshot_dir(REPO))
        self.assertIn("весов", model_registry.snapshot_problem(REPO))

    def test_incomplete_download_file_is_not_weights(self):
        folder = self._snapshot(FULL, weights=False)
        _write(os.path.join(folder, "pytorch_model.bin.incomplete"), size=16)
        self.assertFalse(model_registry.snapshot_complete(folder))

    def test_complete_snapshot_without_refs_main(self):
        full = self._snapshot(FULL, mtime=10)
        self.assertEqual(model_registry.snapshot_dir(REPO), full)

    def test_es_ru_direction_uses_own_repo(self):
        repo = "Helsinki-NLP/opus-mt-es-ru"
        base = os.path.join(
            os.environ["HF_HUB_CACHE"], "models--" + repo.replace("/", "--"))
        folder = os.path.join(base, "snapshots", FULL)
        _write(os.path.join(folder, "config.json"), '{"model_type": "marian"}')
        _write(os.path.join(folder, "model.safetensors"), size=8)
        self.assertEqual(model_registry.snapshot_dir(repo), folder)


if __name__ == "__main__":
    unittest.main()

"""Сид рабочей папки: подсказки голоса копируются в workspace/voices/prompts.

Дефект: в `seed_workspace()` использовалась неопределённая `voices_dir`,
поэтому функция всегда падала с NameError, а вызывающий код молча глотал
исключение — готовые WAV-подсказки никогда не попадали в рабочую папку.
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


class SeedWorkspaceCase(unittest.TestCase):
    def setUp(self):
        import studio_paths as sp
        self.sp = sp
        self._tmp = tempfile.TemporaryDirectory()
        base = self._tmp.name
        self._old_local = os.environ.get("LOCALAPPDATA")
        os.environ["LOCALAPPDATA"] = os.path.join(base, "local")
        self.res = os.path.join(base, "resources")
        os.makedirs(os.path.join(self.res, "voices", "prompts"))
        with open(os.path.join(self.res, "voices", "prompts",
                               "prompt_01.wav"), "wb") as fh:
            fh.write(b"RIFF-fake-wav")
        with open(os.path.join(self.res, "voices", "prompts",
                               "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump({"items": []}, fh)
        self._old_resource = sp.resource_dir
        sp.resource_dir = lambda: self.res

    def tearDown(self):
        self.sp.resource_dir = self._old_resource
        if self._old_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = self._old_local
        self._tmp.cleanup()

    def test_prompts_are_seeded_into_workspace(self):
        # Дефект: NameError внутри seed_workspace.
        self.sp.seed_workspace()
        dst = os.path.join(self.sp.workspace(), "voices", "prompts")
        self.assertTrue(os.path.isfile(os.path.join(dst, "prompt_01.wav")))
        self.assertTrue(os.path.isfile(os.path.join(dst, "manifest.json")))

    def test_second_seed_does_not_raise(self):
        self.sp.seed_workspace()
        self.sp.seed_workspace()  # повторный запуск не должен падать


if __name__ == "__main__":
    unittest.main()

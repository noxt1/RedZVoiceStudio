"""Бета-установщик не должен пропускать обновлённый файл того же размера.

Дефект: copy_tree() пропускал копирование при совпадении ТОЛЬКО размера,
поэтому файл с изменённым содержимым того же размера оставался старым.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BETA = os.path.join(ROOT, "beta_installer")
if BETA not in sys.path:
    sys.path.insert(0, BETA)


class CopyTreeCase(unittest.TestCase):
    def setUp(self):
        import setup_beta
        self.installer = setup_beta
        self._tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self._tmp.name, "src")
        self.dst = os.path.join(self._tmp.name, "dst")
        os.makedirs(self.src)
        os.makedirs(self.dst)

    def tearDown(self):
        self._tmp.cleanup()

    def test_same_size_newer_source_is_copied(self):
        s = os.path.join(self.src, "engine.bin")
        d = os.path.join(self.dst, "engine.bin")
        with open(s, "wb") as fh:
            fh.write(b"NEW!")
        with open(d, "wb") as fh:
            fh.write(b"OLD!")
        old = os.path.getmtime(s) - 100
        os.utime(d, (old, old))
        self.installer.copy_tree(self.src, self.dst, "test")
        with open(d, "rb") as fh:
            self.assertEqual(fh.read(), b"NEW!")

    def test_unchanged_file_is_kept(self):
        s = os.path.join(self.src, "same.bin")
        d = os.path.join(self.dst, "same.bin")
        for p in (s, d):
            with open(p, "wb") as fh:
                fh.write(b"SAME")
        future = os.path.getmtime(s) + 100
        os.utime(d, (future, future))
        self.installer.copy_tree(self.src, self.dst, "test")
        with open(d, "rb") as fh:
            self.assertEqual(fh.read(), b"SAME")


if __name__ == "__main__":
    unittest.main()

"""Подпись движка реагирует на изменение любого поставляемого файла.

Дефект: engine_signature() хэшировала только python.exe и torch/version.py,
поэтому установщик считал обновлённый движок тем же самым и не переустанавливал.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))

import build_kit  # noqa: E402
import packaging_rules as rules  # noqa: E402


def make_engine(root: str) -> None:
    files = {rel: b"x" for rel in rules.ENGINE_REQUIRED}
    files["python/Lib/site-packages/some_pkg/module.py"] = b"v1"
    for rel, data in files.items():
        path = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)


class EngineSignatureCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.engine = self._tmp.name
        make_engine(self.engine)

    def tearDown(self):
        self._tmp.cleanup()

    def test_signature_changes_when_arbitrary_package_changes(self):
        first = build_kit.engine_signature(self.engine)
        path = os.path.join(self.engine, "python", "Lib", "site-packages",
                            "some_pkg", "module.py")
        with open(path, "wb") as fh:
            fh.write(b"v2")
        second = build_kit.engine_signature(self.engine)
        self.assertNotEqual(first, second)

    def test_signature_is_stable_for_same_tree(self):
        self.assertEqual(build_kit.engine_signature(self.engine),
                         build_kit.engine_signature(self.engine))


if __name__ == "__main__":
    unittest.main()

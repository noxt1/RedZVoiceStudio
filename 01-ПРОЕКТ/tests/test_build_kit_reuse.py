"""Переиспользование engine.zip: защита от подмены и несовпадения.

Комплект можно собрать без повторной упаковки 5,8 ГБ движка, но только если
архив пофайлово совпадает с движком бандла. Тесты проверяют, что при любом
расхождении сборка останавливается, а при совпадении в манифест попадает
SHA-256 именно этого архива и EXE именно этого бандла.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tools import build_kit, packaging_rules  # noqa: E402


def make_engine(root: str) -> str:
    engine = os.path.join(root, "engine")
    os.makedirs(os.path.join(engine, "python"))
    os.makedirs(os.path.join(engine, "Lib", "site-packages", "torch"))
    # Сборка требует наличия обязательных файлов движка (Sprint 11):
    # без них проверка состава не даёт отличить потерю от фикстуры.
    for rel in packaging_rules.ENGINE_REQUIRED:
        path = os.path.join(engine, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.isfile(path):
            with open(path, "wb") as fh:
                fh.write(b"required")
    with open(os.path.join(engine, "Lib", "site-packages", "torch",
                           "version.py"), "w", encoding="utf-8") as fh:
        fh.write("__version__ = '2.11.0'\n")
    with open(os.path.join(engine, "Lib", "site-packages", "torch",
                           "weights.bin"), "wb") as fh:
        fh.write(b"0" * 4096)
    return engine


def make_bundle(root: str, exe: bytes = b"exe-v1") -> str:
    bundle = os.path.join(root, "bundle")
    os.makedirs(os.path.join(bundle, "_internal"))
    with open(os.path.join(bundle, "Auraloom.exe"), "wb") as fh:
        fh.write(exe)
    with open(os.path.join(bundle, "_internal", "app.py"), "w",
              encoding="utf-8") as fh:
        fh.write("print('Auraloom')\n")
    # Сборка без LICENSES/ падает (LGPLv3), поэтому фикстура обязана их
    # содержать — иначе тесты проверяли бы не то поведение.
    lic = os.path.join(bundle, "_internal", "LICENSES")
    os.makedirs(lic)
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt", "THIRD_PARTY_NOTICES.md"):
        with open(os.path.join(lic, name), "w", encoding="utf-8") as fh:
            fh.write(name + "\n")
    make_engine(bundle)
    return bundle


class EngineReuseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="kit_reuse_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.bundle = make_bundle(os.path.join(self.tmp, "src"))
        self.source = os.path.join(self.tmp, "kit-src")
        build_kit.build_payload(self.bundle, self.source, "test")

    def build(self, out: str, reuse: str | None = None) -> dict:
        return build_kit.build_payload(self.bundle, out, "test", reuse or "")

    def test_reuse_keeps_engine_and_takes_new_exe(self):
        fresh = make_bundle(os.path.join(self.tmp, "new"), b"exe-v2")
        self.bundle = fresh
        out = os.path.join(self.tmp, "kit-new")
        manifest = build_kit.build_payload(fresh, out, "test", self.source)
        source_manifest = json.load(open(
            os.path.join(self.source, "payload", "manifest.json"),
            encoding="utf-8"))
        self.assertEqual(manifest["engine"]["sha256"],
                         source_manifest["engine"]["sha256"])
        self.assertEqual(manifest["engine"]["sig"],
                         source_manifest["engine"]["sig"])
        self.assertEqual(manifest["engine"]["unpacked"],
                         source_manifest["engine"]["unpacked"])
        # EXE в манифесте — от нового бандла, а не от предыдущей сборки
        self.assertNotEqual(manifest["app"]["exe_sha256"],
                            source_manifest["app"]["exe_sha256"])

    def test_tampered_engine_file_refused(self):
        with open(os.path.join(self.bundle, "engine", "Lib", "site-packages",
                               "torch", "weights.bin"), "wb") as fh:
            fh.write(b"1" * 4096)
        with self.assertRaises(SystemExit) as ctx:
            self.build(os.path.join(self.tmp, "kit-bad"), self.source)
        self.assertIn("не идентичен", str(ctx.exception))
        self.assertFalse(os.path.exists(
            os.path.join(self.tmp, "kit-bad", "payload", "engine.zip")))

    def test_extra_engine_file_refused(self):
        with open(os.path.join(self.bundle, "engine", "extra.dll"), "wb") as fh:
            fh.write(b"new")
        with self.assertRaises(SystemExit) as ctx:
            self.build(os.path.join(self.tmp, "kit-extra"), self.source)
        self.assertIn("не идентичен", str(ctx.exception))

    def test_missing_engine_file_refused(self):
        os.remove(os.path.join(self.bundle, "engine", "python", "python.exe"))
        with self.assertRaises(SystemExit):
            self.build(os.path.join(self.tmp, "kit-miss"), self.source)

    def test_wrong_manifest_sha_refused(self):
        manifest_path = os.path.join(self.source, "payload", "manifest.json")
        manifest = json.load(open(manifest_path, encoding="utf-8"))
        manifest["engine"]["sha256"] = "0" * 64
        json.dump(manifest, open(manifest_path, "w", encoding="utf-8"))
        with self.assertRaises(SystemExit) as ctx:
            self.build(os.path.join(self.tmp, "kit-sha"), self.source)
        self.assertIn("не совпадает с манифестом", str(ctx.exception))

    def test_foreign_entries_in_zip_refused(self):
        zip_path = os.path.join(self.source, "payload", "engine.zip")
        with zipfile.ZipFile(zip_path, "a") as zf:
            zf.writestr("../evil.py", "print('x')")
        # манифест пересчитан: проверка архива пройдена, ловится сам путь
        manifest_path = os.path.join(self.source, "payload", "manifest.json")
        manifest = json.load(open(manifest_path, encoding="utf-8"))
        digest = build_kit.sha256(zip_path)
        manifest["engine"]["sha256"] = digest
        json.dump(manifest, open(manifest_path, "w", encoding="utf-8"))
        with self.assertRaises(SystemExit) as ctx:
            self.build(os.path.join(self.tmp, "kit-trav"), self.source)
        self.assertIn("посторонний путь", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()

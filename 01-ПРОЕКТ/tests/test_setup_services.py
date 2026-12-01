"""Сервисы Setup: пакет, обнаружение, установка, обновление, удаление.

Настоящие 5,5 ГБ не нужны: проверяется логика на маленьком payload.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER = os.path.join(ROOT, "tools", "installer")
for path in (INSTALLER, os.path.join(ROOT, "app")):
    if path not in sys.path:
        sys.path.insert(0, path)

import detection  # noqa: E402
import install as install_service  # noqa: E402
import payload  # noqa: E402


def make_zip(path: str, prefix: str, files: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(f"{prefix}/{name}", text)


class PackageCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Никогда не трогаем реальные %LOCALAPPDATA%\Auraloom.
        self._env = {k: os.environ.get(k) for k in ("LOCALAPPDATA", "APPDATA")}
        os.environ["LOCALAPPDATA"] = os.path.join(self.tmp.name, "local")
        os.environ["APPDATA"] = os.path.join(self.tmp.name, "roaming")
        self.addCleanup(self._restore_env)
        self.pkg = os.path.join(self.tmp.name, "package")
        os.makedirs(self.pkg)
        self._write_package("2026.12.01-rc4", "new exe")

    def _write_package(self, version: str, exe_text: str) -> None:
        app_zip = os.path.join(self.pkg, payload.APP_ZIP)
        engine_zip = os.path.join(self.pkg, payload.ENGINE_ZIP)
        make_zip(app_zip, "app", {"Auraloom.exe": exe_text,
                                  "_internal/data.txt": "qml"})
        make_zip(engine_zip, "engine", {
            "python/python.exe": "python",
            "Lib/site-packages/torch/version.py": "__version__='2.11'",
        })
        manifest = {
            "product": "Auraloom",
            "version": version,
            "edition": "Beta",
            "app": {"name": "app.zip", "sha256": payload.sha256_file(app_zip),
                    "exe_sha256": "", "unpacked": 10},
            "engine": {"name": "engine.zip",
                       "sha256": payload.sha256_file(engine_zip),
                       "sig": "sig-v1", "unpacked": 10},
            "required_space": 0,
        }
        # exe_sha256 считаем по содержимому, которое окажется после распаковки
        import hashlib
        manifest["app"]["exe_sha256"] = hashlib.sha256(
            exe_text.encode()).hexdigest()
        with open(os.path.join(self.pkg, payload.MANIFEST), "w",
                  encoding="utf-8") as fh:
            json.dump(manifest, fh)
        with open(os.path.join(self.pkg, payload.SUMS), "w",
                  encoding="utf-8") as fh:
            fh.write(f"{manifest['app']['sha256']}  {payload.APP_ZIP}\n")
            fh.write(f"{manifest['engine']['sha256']}  {payload.ENGINE_ZIP}\n")

    def _restore_env(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def target(self) -> str:
        return os.path.join(self.tmp.name, "Auraloom")

    def test_verify_payload_pass_and_corruption(self):
        manifest = payload.verify_payload(self.pkg)
        self.assertEqual(manifest["version"], "2026.12.01-rc4")
        with open(os.path.join(self.pkg, payload.APP_ZIP), "ab") as fh:
            fh.write(b"broken")
        with self.assertRaises(payload.PayloadError):
            payload.verify_payload(self.pkg)

    def test_missing_payload_is_reported(self):
        with self.assertRaises(payload.PayloadError):
            payload.load_manifest(os.path.join(self.tmp.name, "nope"))

    def test_install_then_detect(self):
        inst = install_service.install(self.pkg, self.target(),
                                       shortcuts_enabled=False)
        self.assertEqual(inst["action"], "install")
        found = detection.detect(self.target())
        self.assertIsNotNone(found)
        self.assertTrue(found.valid)
        self.assertEqual(found.version, "2026.12.01-rc4")
        self.assertTrue(os.path.isfile(found.exe))
        info = json.load(open(os.path.join(self.target(),
                                           "install.json"), encoding="utf-8"))
        self.assertEqual(info["version"], "2026.12.01-rc4")

    def test_update_replaces_app_and_keeps_user_data(self):
        target = self.target()
        install_service.install(self.pkg, target, shortcuts_enabled=False)
        data = detection.user_data_dir()
        os.makedirs(data, exist_ok=True)
        marker = os.path.join(data, "profile.json")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write('{"voice": "keep"}')
        self._write_package("2026.12.02-rc5", "updated exe")
        result = install_service.install(self.pkg, target, update=True,
                                         shortcuts_enabled=False)
        self.assertEqual(result["action"], "update")
        self.assertTrue(os.path.isfile(marker))
        self.assertEqual(open(marker, encoding="utf-8").read(),
                         '{"voice": "keep"}')
        self.assertEqual(detection.read_install(target).version,
                         "2026.12.02-rc5")

    def test_failed_update_restores_previous_app(self):
        target = self.target()
        install_service.install(self.pkg, target, shortcuts_enabled=False)
        exe = os.path.join(target, "app", "Auraloom.exe")
        before = open(exe, encoding="utf-8").read()
        # Портим ожидаемый SHA: установка обязана откатиться.
        self._write_package("2026.12.03-rc6", "broken exe")
        manifest_path = os.path.join(self.pkg, payload.MANIFEST)
        manifest = json.load(open(manifest_path, encoding="utf-8"))
        manifest["app"]["exe_sha256"] = "0" * 64
        json.dump(manifest, open(manifest_path, "w", encoding="utf-8"))
        with self.assertRaises(install_service.InstallError):
            install_service.install(self.pkg, target, update=True,
                                    shortcuts_enabled=False)
        self.assertEqual(open(exe, encoding="utf-8").read(), before)

    def test_uninstall_keeps_user_data_by_default(self):
        target = self.target()
        install_service.install(self.pkg, target, shortcuts_enabled=False)
        data = detection.user_data_dir()
        os.makedirs(data, exist_ok=True)
        marker = os.path.join(data, "keep.txt")
        open(marker, "w").write("keep")
        result = install_service.uninstall(target)
        self.assertFalse(os.path.exists(os.path.join(target, "app")))
        self.assertTrue(os.path.isfile(marker))
        self.assertFalse(result["user_data_removed"])

    def test_uninstall_can_purge_data_on_request(self):
        target = self.target()
        install_service.install(self.pkg, target, shortcuts_enabled=False)
        data = detection.user_data_dir()
        os.makedirs(data, exist_ok=True)
        marker = os.path.join(data, "drop.txt")
        open(marker, "w").write("drop")
        result = install_service.uninstall(target, purge_user_data=True)
        self.assertFalse(os.path.exists(marker))
        self.assertTrue(result["user_data_removed"])


class VersionCase(unittest.TestCase):
    def test_compare_versions(self):
        self.assertLess(detection.compare_versions("2026.11.30-rc3",
                                                   "2026.12.01-rc4"), 0)
        self.assertEqual(detection.compare_versions("2026.12.01", "2026.12.01"),
                         0)
        self.assertGreater(detection.compare_versions("2027.1", "2026.12"), 0)


if __name__ == "__main__":
    unittest.main()

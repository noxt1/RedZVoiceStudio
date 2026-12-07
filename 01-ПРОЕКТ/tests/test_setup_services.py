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
import shortcuts  # noqa: E402


def make_zip(path: str, prefix: str, files: dict[str, str]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in files.items():
            zf.writestr(f"{prefix}/{name}", text)


def write_package(pkg: str, version: str, exe_text: str) -> None:
    """Собрать маленький, но настоящий payload-комплект."""
    os.makedirs(pkg, exist_ok=True)
    app_zip = os.path.join(pkg, payload.APP_ZIP)
    engine_zip = os.path.join(pkg, payload.ENGINE_ZIP)
    make_zip(app_zip, "app", {"Auraloom.exe": exe_text,
                              "_internal/data.txt": "qml"})
    make_zip(engine_zip, "engine", {
        "python/python.exe": "python",
        "Lib/site-packages/torch/version.py": "__version__='2.11'",
    })
    import hashlib
    manifest = {
        "product": "Auraloom",
        "version": version,
        "edition": "Beta",
        "app": {"name": "app.zip", "sha256": payload.sha256_file(app_zip),
                "exe_sha256": hashlib.sha256(exe_text.encode()).hexdigest(),
                "unpacked": 10},
        "engine": {"name": "engine.zip",
                   "sha256": payload.sha256_file(engine_zip),
                   "sig": "sig-v1", "unpacked": 10},
        "required_space": 0,
    }
    with open(os.path.join(pkg, payload.MANIFEST), "w",
              encoding="utf-8") as fh:
        json.dump(manifest, fh)
    with open(os.path.join(pkg, payload.SUMS), "w", encoding="utf-8") as fh:
        fh.write(f"{manifest['app']['sha256']}  {payload.APP_ZIP}\n")
        fh.write(f"{manifest['engine']['sha256']}  {payload.ENGINE_ZIP}\n")


class PackageCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Никогда не трогаем реальные %LOCALAPPDATA%\Auraloom и его ключ реестра.
        self._env = {k: os.environ.get(k) for k in
                     ("LOCALAPPDATA", "APPDATA", "AURALOOM_REG_KEY")}
        os.environ["LOCALAPPDATA"] = os.path.join(self.tmp.name, "local")
        os.environ["APPDATA"] = os.path.join(self.tmp.name, "roaming")
        os.environ["AURALOOM_REG_KEY"] = (
            "Software\\Auraloom-Tests-" + os.path.basename(self.tmp.name))
        self.addCleanup(self._drop_reg)
        self.addCleanup(self._restore_env)
        # Удаление вызывает shortcuts.remove(): подменяем каталоги, чтобы
        # тест не трогал реальные ярлыки владельца.
        self.desktop = os.path.join(self.tmp.name, "Desktop")
        self.menu = os.path.join(self.tmp.name, "Programs")
        os.makedirs(self.desktop, exist_ok=True)
        os.makedirs(self.menu, exist_ok=True)
        _orig_desktop = shortcuts._desktop_dir
        _orig_menu = shortcuts._start_menu_dir
        shortcuts._desktop_dir = lambda: self.desktop
        shortcuts._start_menu_dir = lambda: self.menu

        def _restore_shortcuts():
            shortcuts._desktop_dir = _orig_desktop
            shortcuts._start_menu_dir = _orig_menu

        self.addCleanup(_restore_shortcuts)
        self.pkg = os.path.join(self.tmp.name, "package")
        os.makedirs(self.pkg)
        self._write_package("2026.12.01-rc4", "new exe")

    def _write_package(self, version: str, exe_text: str) -> None:
        write_package(self.pkg, version, exe_text)

    # ---------- контракт прогресса ----------
    def _collector(self):
        calls = []

        def report(percent, stage):
            # Строгая проверка: вызов с одним аргументом даст TypeError.
            self.assertIsInstance(percent, int)
            self.assertIsInstance(stage, str)
            self.assertTrue(stage.strip())
            self.assertGreaterEqual(percent, 0)
            self.assertLessEqual(percent, 100)
            calls.append((percent, stage))

        return calls, report

    def test_install_progress_contract(self):
        calls, report = self._collector()
        install_service.install(self.pkg, self.target(), progress=report,
                                shortcuts_enabled=False)
        stages = [stage for _percent, stage in calls]
        for needed in ("проверка пакета", "закрытие Auraloom",
                       "распаковка приложения", "распаковка движка",
                       "применение файлов", "ярлыки", "завершение"):
            self.assertIn(needed, stages)
        self.assertEqual(stages[0], "проверка пакета")
        self.assertEqual(calls[-1], (100, "завершение"))
        self.assertEqual([p for p, _ in calls],
                         sorted(p for p, _ in calls))

    def test_update_progress_has_backup_stage(self):
        target = self.target()
        install_service.install(self.pkg, target, shortcuts_enabled=False)
        calls, report = self._collector()
        install_service.install(self.pkg, target, update=True,
                                progress=report, shortcuts_enabled=False)
        self.assertIn("резервная копия", [stage for _p, stage in calls])
        self.assertEqual([p for p, _ in calls], sorted(p for p, _ in calls))
        self.assertEqual(calls[-1], (100, "завершение"))

    def test_extract_reports_percent_and_stage_for_app(self):
        app_zip = os.path.join(self.pkg, payload.APP_ZIP)
        make_zip(app_zip, "app", {f"f{i}.txt": str(i) for i in range(240)})
        dest = os.path.join(self.tmp.name, "app-dest")
        calls, report = self._collector()
        install_service._extract(app_zip, dest, "app", report,
                                 base=20, span=35, stage="распаковка приложения")
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(all(20 <= p <= 55 for p, _ in calls))
        self.assertTrue(all(s == "распаковка приложения" for _, s in calls))
        self.assertTrue(os.path.isfile(os.path.join(dest, "app", "f239.txt")))

    def test_extract_reports_percent_and_stage_for_engine(self):
        engine_zip = os.path.join(self.pkg, payload.ENGINE_ZIP)
        make_zip(engine_zip, "engine",
                 {f"e{i}.bin": str(i) for i in range(240)})
        dest = os.path.join(self.tmp.name, "engine-dest")
        calls, report = self._collector()
        install_service._extract(engine_zip, dest, "engine", report,
                                 base=55, span=30, stage="распаковка движка")
        self.assertGreaterEqual(len(calls), 2)
        self.assertTrue(all(55 <= p <= 85 for p, _ in calls))
        self.assertTrue(all(s == "распаковка движка" for _, s in calls))
        self.assertTrue(os.path.isfile(
            os.path.join(dest, "engine", "e239.bin")))


    def _drop_reg(self):
        try:
            import winreg
            key = os.environ.get("AURALOOM_REG_KEY", "")
            if key:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except Exception:  # noqa: BLE001
            pass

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


class GuiWorkerProgressCase(unittest.TestCase):
    """Точный путь GUI: _Worker.run() с настоящим callback и QThread-сигналом."""

    def setUp(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self._env = {k: os.environ.get(k) for k in
                     ("LOCALAPPDATA", "APPDATA", "AURALOOM_REG_KEY")}
        os.environ["LOCALAPPDATA"] = os.path.join(self.tmp.name, "local")
        os.environ["APPDATA"] = os.path.join(self.tmp.name, "roaming")
        os.environ["AURALOOM_REG_KEY"] = (
            "Software\\Auraloom-Tests-" + os.path.basename(self.tmp.name))
        self.addCleanup(self._drop_reg)
        self.addCleanup(self._restore_env)
        # Удаление вызывает shortcuts.remove(): подменяем каталоги, чтобы
        # тест не трогал реальные ярлыки владельца.
        self.desktop = os.path.join(self.tmp.name, "Desktop")
        self.menu = os.path.join(self.tmp.name, "Programs")
        os.makedirs(self.desktop, exist_ok=True)
        os.makedirs(self.menu, exist_ok=True)
        _orig_desktop = shortcuts._desktop_dir
        _orig_menu = shortcuts._start_menu_dir
        shortcuts._desktop_dir = lambda: self.desktop
        shortcuts._start_menu_dir = lambda: self.menu

        def _restore_shortcuts():
            shortcuts._desktop_dir = _orig_desktop
            shortcuts._start_menu_dir = _orig_menu

        self.addCleanup(_restore_shortcuts)
        self.pkg = os.path.join(self.tmp.name, "package")
        write_package(self.pkg, "2026.12.03-rc4.1", "gui exe")
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication([])
        import pages.progress as progress_page
        self.progress_page = progress_page

    def _drop_reg(self):
        try:
            import winreg
            key = os.environ.get("AURALOOM_REG_KEY", "")
            if key:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key)
        except Exception:  # noqa: BLE001
            pass

    def _restore_env(self):
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_worker_run_emits_progress_and_installs(self):
        import types
        target = os.path.join(self.tmp.name, "Auraloom")
        options = types.SimpleNamespace(cb_desktop=None, cb_menu=None)
        # cb_desktop/cb_menu = None → isChecked() не вызывается: ярлыки выкл.
        options.cb_desktop = types.SimpleNamespace(isChecked=lambda: False)
        options.cb_menu = types.SimpleNamespace(isChecked=lambda: False)
        wizard = types.SimpleNamespace(
            action="install", package_dir=self.pkg, target=target,
            purge_data=False, pages={"options": options})

        worker = self.progress_page._Worker(wizard)
        events, done, failed = [], [], []
        worker.progress.connect(lambda percent, stage: events.append(
            (percent, stage)))
        worker.done.connect(done.append)
        worker.failed.connect(failed.append)
        worker.run()

        self.assertEqual(failed, [], failed[:1])
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["action"], "install")
        self.assertTrue(events)
        self.assertTrue(all(isinstance(p, int) and isinstance(s, str)
                            for p, s in events))
        self.assertIn("распаковка приложения", [s for _p, s in events])
        self.assertEqual(events[-1], (100, "завершение"))
        self.assertTrue(os.path.isfile(
            os.path.join(target, "app", "Auraloom.exe")))
        self.assertTrue(os.path.isfile(
            os.path.join(target, "engine", "python", "python.exe")))


class VersionCase(unittest.TestCase):
    def test_compare_versions(self):
        self.assertLess(detection.compare_versions("2026.11.30-rc3",
                                                   "2026.12.01-rc4"), 0)
        self.assertEqual(detection.compare_versions("2026.12.01", "2026.12.01"),
                         0)
        self.assertGreater(detection.compare_versions("2027.1", "2026.12"), 0)


if __name__ == "__main__":
    unittest.main()

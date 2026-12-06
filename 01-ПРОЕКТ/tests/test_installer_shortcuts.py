"""Установщик/деинсталлятор: ярлыки, Uninstall.exe, восстановление.

Реальный рабочий стол и установка владельца не затрагиваются: каталоги
ярлыков подменяются на temp, реестр — на тестовый ключ.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALLER = os.path.join(ROOT, "tools", "installer")
for path in (INSTALLER, os.path.join(ROOT, "app"), os.path.dirname(
        os.path.abspath(__file__))):
    if path not in sys.path:
        sys.path.insert(0, path)

import detection  # noqa: E402
import install as install_service  # noqa: E402
import shortcuts  # noqa: E402
from test_setup_services import write_package  # noqa: E402


class _Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        # Тесты не должны трогать реальные ярлыки владельца: удаление
        # вызывает shortcuts.remove(), который иначе смотрит в настоящие
        # Desktop и «Пуск».
        self.desktop = os.path.join(self.tmp.name, "Desktop")
        self.menu = os.path.join(self.tmp.name, "Programs")
        os.makedirs(self.desktop, exist_ok=True)
        os.makedirs(self.menu, exist_ok=True)
        original_desktop = shortcuts._desktop_dir
        original_menu = shortcuts._start_menu_dir
        shortcuts._desktop_dir = lambda: self.desktop
        shortcuts._start_menu_dir = lambda: self.menu
        self.addCleanup(lambda: setattr(shortcuts, "_desktop_dir",
                                        original_desktop))
        self.addCleanup(lambda: setattr(shortcuts, "_start_menu_dir",
                                        original_menu))
        self._env = {k: os.environ.get(k) for k in
                     ("LOCALAPPDATA", "APPDATA", "AURALOOM_REG_KEY")}
        os.environ["LOCALAPPDATA"] = os.path.join(self.tmp.name, "local")
        os.environ["APPDATA"] = os.path.join(self.tmp.name, "roaming")
        os.environ["AURALOOM_REG_KEY"] = (
            "Software\\Auraloom-Tests-" + os.path.basename(self.tmp.name))
        self.addCleanup(self._drop_reg)
        self.addCleanup(self._restore_env)
        self.pkg = os.path.join(self.tmp.name, "package")
        os.makedirs(self.pkg)
        write_package(self.pkg, "2026.12.04-rc5.7", "exe-v1")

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

    def target(self):
        return os.path.join(self.tmp.name, "Auraloom")

    def _reg(self):
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             os.environ["AURALOOM_REG_KEY"])
        try:
            out = {}
            index = 0
            while True:
                try:
                    name, value, _kind = winreg.EnumValue(key, index)
                except OSError:
                    break
                out[name] = value
                index += 1
            return out
        finally:
            key.Close()

    def _fake_setup(self):
        path = os.path.join(self.tmp.name, "Auraloom-Setup.exe")
        with open(path, "wb") as fh:
            fh.write(b"MZ fake setup payload")
        return path


@unittest.skipUnless(os.name == "nt", "Windows shortcuts")
class ShortcutCase(_Isolated):
    def _exe(self):
        path = os.path.join(self.tmp.name, "app", "Auraloom.exe")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(b"MZ exe")
        return path

    def test_create_verifies_target_and_removes(self):
        exe = self._exe()
        made = shortcuts.create(exe)
        self.assertEqual(len(made), 2, made)
        for lnk in made:
            self.assertTrue(os.path.isfile(lnk))
            self.assertTrue(shortcuts.verify(lnk, exe))
        removed = shortcuts.remove()
        self.assertEqual(sorted(removed), sorted(made))
        self.assertFalse(any(os.path.exists(p) for p in made))

    def test_desktop_and_menu_are_independent(self):
        exe = self._exe()
        self.assertEqual(len(shortcuts.create(exe, start_menu=False)), 1)
        self.assertTrue(os.path.isfile(
            os.path.join(self.desktop, "Auraloom.lnk")))
        self.assertFalse(os.path.isfile(
            os.path.join(self.menu, "Auraloom.lnk")))
        shortcuts.remove()
        self.assertEqual(len(shortcuts.create(exe, desktop=False)), 1)
        self.assertFalse(os.path.isfile(
            os.path.join(self.desktop, "Auraloom.lnk")))
        self.assertTrue(os.path.isfile(
            os.path.join(self.menu, "Auraloom.lnk")))

    def test_remove_legacy_start_menu_folder(self):
        legacy = os.path.join(self.menu, "Auraloom")
        os.makedirs(legacy)
        for name in ("Auraloom.lnk", "Удалить Auraloom.lnk"):
            with open(os.path.join(legacy, name), "wb") as fh:
                fh.write(b"stub")
        removed = shortcuts.remove()
        self.assertEqual(len(removed), 2)
        self.assertFalse(os.path.isdir(legacy))

    def test_verify_rejects_foreign_target(self):
        exe = self._exe()
        other = os.path.join(self.tmp.name, "app", "Other.exe")
        with open(other, "wb") as fh:
            fh.write(b"MZ other")
        made = shortcuts.create(exe, start_menu=False)
        self.assertEqual(len(made), 1)
        self.assertFalse(shortcuts.verify(made[0], other))


class UninstallerPresenceCase(_Isolated):
    def test_install_places_verified_uninstaller(self):
        setup = self._fake_setup()
        result = install_service.install(
            self.pkg, self.target(), shortcuts_enabled=False,
            uninstaller_source=setup)
        dest = os.path.join(self.target(), "Uninstall.exe")
        self.assertEqual(result["uninstall"], dest)
        self.assertTrue(os.path.isfile(dest))
        info = json.load(open(os.path.join(self.target(), "install.json"),
                              encoding="utf-8"))
        self.assertEqual(info["uninstall"], dest)
        values = self._reg()
        self.assertEqual(values["UninstallString"], f'"{dest}"')
        self.assertTrue(values["QuietUninstallString"].endswith("--silent"))
        self.assertEqual(values["DisplayName"], "Auraloom 2026.12.04-rc5.7")
        self.assertEqual(values["InstallLocation"], self.target())

    def test_uninstall_removes_uninstaller_and_keeps_workspace(self):
        setup = self._fake_setup()
        install_service.install(self.pkg, self.target(),
                                shortcuts_enabled=False,
                                uninstaller_source=setup)
        data = detection.user_data_dir()
        os.makedirs(data, exist_ok=True)
        marker = os.path.join(data, "keep.txt")
        open(marker, "w", encoding="utf-8").write("keep")
        result = install_service.uninstall(self.target())
        self.assertFalse(os.path.exists(os.path.join(self.target(), "app")))
        self.assertFalse(os.path.exists(
            os.path.join(self.target(), "Uninstall.exe")))
        self.assertTrue(os.path.isfile(marker))
        self.assertIn("shortcuts_removed", result)

    def test_uninstall_is_idempotent(self):
        install_service.install(self.pkg, self.target(),
                                shortcuts_enabled=False)
        install_service.uninstall(self.target())
        second = install_service.uninstall(self.target())
        self.assertEqual(second["action"], "uninstall")
        self.assertFalse(os.path.isdir(self.target()))

    def test_uninstall_main_works_without_payload(self):
        install_service.install(self.pkg, self.target(),
                                shortcuts_enabled=False)
        data = detection.user_data_dir()
        os.makedirs(data, exist_ok=True)
        marker = os.path.join(data, "keep.txt")
        with open(marker, "w", encoding="utf-8") as fh:
            fh.write("keep")
        import uninstall_main
        code = uninstall_main.main(["--silent", "--target", self.target()])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.isdir(os.path.join(self.target(), "app")))
        self.assertTrue(os.path.isfile(marker))

    def test_interrupted_update_keeps_previous_backup(self):
        target = self.target()
        install_service.install(self.pkg, target, shortcuts_enabled=False)
        write_package(self.pkg, "2026.12.05-rc5.8", "exe-v2")
        install_service.install(self.pkg, target, update=True,
                                shortcuts_enabled=False)
        exe = os.path.join(target, "app", "Auraloom.exe")
        self.assertEqual(open(exe, encoding="utf-8").read(), "exe-v2")
        # Имитация обрыва: приложение удалено, .backup цел.
        shutil.rmtree(os.path.join(target, "app"))
        write_package(self.pkg, "2026.12.06-rc5.9", "exe-v3")
        manifest_path = os.path.join(self.pkg, "manifest.json")
        manifest = json.load(open(manifest_path, encoding="utf-8"))
        manifest["app"]["exe_sha256"] = "0" * 64
        json.dump(manifest, open(manifest_path, "w", encoding="utf-8"))
        with self.assertRaises(install_service.InstallError):
            install_service.install(self.pkg, target, update=True,
                                    shortcuts_enabled=False)
        self.assertTrue(os.path.isfile(exe))
        # Восстановлена последняя целая копия — состояние перед обновлением
        # до v2, а не пустой каталог и не повреждённая v3.
        self.assertEqual(open(exe, encoding="utf-8").read(), "exe-v1")


if __name__ == "__main__":
    unittest.main()

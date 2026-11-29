"""Удаление Auraloom: программа и Engine, профили сохраняются.

Запуск:
    Uninstall.exe            удалить программу и движок, сохранить профили
    Uninstall.exe --purge    удалить всё, включая workspace (профили, записи)
    Uninstall.exe --silent   без вопросов
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys

APP_NAME = "Auraloom"
EXE_NAME = "Auraloom.exe"
SHORTCUT = "Auraloom.lnk"
UNINSTALL_LINK = "Удалить Auraloom.lnk"


def root_dir() -> str:
    # Uninstall.exe лежит в %LOCALAPPDATA%\Auraloom
    return os.path.dirname(os.path.abspath(sys.executable if getattr(
        sys, "frozen", False) else __file__))


def remove_tree(path: str) -> None:
    if not os.path.isdir(path):
        return
    for _ in range(3):
        try:
            shutil.rmtree(path, ignore_errors=False)
            return
        except Exception:
            subprocess.run(["taskkill", "/IM", EXE_NAME, "/F"],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30)
            import time
            time.sleep(1.5)


def _safe_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


def main() -> int:
    _safe_console()
    args = [a.lower() for a in sys.argv[1:]]
    purge = any("purge" in a for a in args)
    silent = any("silent" in a for a in args) or any(a in ("/s", "-s") for a in args)
    root = root_dir()
    print("=== Удаление Auraloom ===")
    print(f"  папка: {root}")
    print("  профили и записи: " + ("БУДУТ УДАЛЕНЫ" if purge
                                    else "сохранятся в workspace"))
    if not silent:
        try:
            answer = input("Продолжить? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            answer = ""
        if answer not in ("y", "д", "да"):
            print("  отменено")
            return 1

    subprocess.run(["taskkill", "/IM", EXE_NAME, "/F"],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    remove_tree(os.path.join(root, "app"))
    remove_tree(os.path.join(root, "engine"))
    if purge:
        remove_tree(os.path.join(root, "workspace"))
    for link in (
        os.path.join(os.environ.get("USERPROFILE", ""), "Desktop", SHORTCUT),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                     "Start Menu", "Programs", "Auraloom", SHORTCUT),
        os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows",
                     "Start Menu", "Programs", "Auraloom", UNINSTALL_LINK),
    ):
        try:
            os.remove(link)
        except OSError:
            pass
    try:
        os.remove(os.path.join(root, "install.json"))
        os.remove(os.path.join(root, "Uninstall.exe"))
        os.remove(os.path.join(root, "README_BETA.txt"))
    except OSError:
        pass
    if not purge:
        print("\nПрофили сохранены: " + os.path.join(root, "workspace"))
    print("Готово.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

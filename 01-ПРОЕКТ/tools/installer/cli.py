"""Автоматизированный режим Setup (используется тестами и тихой установкой).

    Auraloom-Setup.exe --silent --target D:\\Auraloom
    Auraloom-Setup.exe --silent --target D:\\Auraloom --update
    Auraloom-Setup.exe --silent --target D:\\Auraloom --uninstall
    Auraloom-Setup.exe --check
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import detection
import install as install_service
import payload
from update_lock import UpdateLock


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="Auraloom-Setup", add_help=True)
    parser.add_argument("--silent", action="store_true",
                        help="без графического интерфейса")
    parser.add_argument("--target", default="",
                        help="папка установки")
    parser.add_argument("--update", action="store_true",
                        help="обновить существующую установку")
    parser.add_argument("--uninstall", action="store_true",
                        help="удалить приложение")
    parser.add_argument("--purge-data", action="store_true",
                        help="при удалении стереть и пользовательские данные")
    parser.add_argument("--no-shortcuts", action="store_true",
                        help="не создавать ярлыки (для тестов)")
    parser.add_argument("--check", action="store_true",
                        help="только проверить пакет")
    parser.add_argument("--package-dir", default="",
                        help="каталог payload (по умолчанию рядом с Setup)")
    return parser


def uninstaller_source() -> str:
    """`Uninstall.exe` рядом с Setup.exe (свой, без payload).

    Копия самого Setup не годится: она ищет payload/manifest.json, которого
    после установки рядом нет. Возвращается только существующий файл;
    исходный запуск из репозитория деинсталлятор не подкладывает.
    """
    if not getattr(sys, "frozen", False):
        return ""
    path = os.path.join(os.path.dirname(sys.executable), "Uninstall.exe")
    return path if os.path.isfile(path) else ""


def package_dir(args) -> str:
    if args.package_dir:
        return os.path.abspath(args.package_dir)
    base = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    try:
        return payload.payload_dir(base)
    except payload.PayloadError:
        # из исходников payload лежит в комплекте, а не рядом с tools/
        return payload.payload_dir(os.getcwd())


def run(args) -> int:
    try:
        folder = package_dir(args)
    except payload.PayloadError as exc:
        print(json.dumps({"ok": False, "error": str(exc)},
                         ensure_ascii=False))
        return 2
    try:
        manifest = payload.load_manifest(folder)
        payload.verify_payload(folder, manifest,
                               check_engine=not args.check)
    except payload.PayloadError as exc:
        print(json.dumps({"ok": False, "error": str(exc)},
                         ensure_ascii=False))
        return 2
    if args.check:
        print(json.dumps({"ok": True, "version": manifest.get("version")},
                         ensure_ascii=False))
        return 0
    target = os.path.abspath(args.target or detection.default_target())
    try:
        with UpdateLock():
            if args.uninstall:
                result = install_service.uninstall(
                    target, purge_user_data=args.purge_data)
            else:
                existing = detection.detect(target)
                update = bool(args.update or existing)
                result = install_service.install(
                    folder, target, update=update,
                    action="update" if update else "install",
                    shortcuts_enabled=not args.no_shortcuts,
                    uninstaller_source=uninstaller_source())
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=False))
        return 1
    result["ok"] = True
    print(json.dumps(result, ensure_ascii=False))
    return 0

"""Бета-установщик Auraloom: ставит приложение и портативный Engine.

Запускается из self-extracting архива: рядом лежат app/ и engine/.
Ставит в %LOCALAPPDATA%\\Auraloom, не требует Python у тестировщика,
не трогает workspace (профили, настройки, записи).

Флаги:
    --silent             без вопросов
    --target ПАПКА       другая папка (для проверки)
    --no-shortcut        не создавать ярлыки
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

APP_NAME = "Auraloom"
EXE_NAME = "Auraloom.exe"
TITLE = "Auraloom — установка бета-версии"
SHORTCUT = "Auraloom.lnk"
UNINSTALL_LINK = "Удалить Auraloom.lnk"


def here() -> str:
    return os.path.dirname(os.path.abspath(sys.executable if getattr(
        sys, "frozen", False) else __file__))


def local_app_data() -> str:
    return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def target_root(explicit: str) -> str:
    return explicit or os.path.join(local_app_data(), APP_NAME)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def expected_sha(src: str) -> str:
    for name in ("checksums.json", os.path.join("..", "checksums.json")):
        path = os.path.join(here(), name)
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            return str(data.get(EXE_NAME) or data.get("app/Auraloom.exe") or "")
        except Exception:
            continue
    return ""


def close_running() -> None:
    try:
        subprocess.run(["taskkill", "/IM", EXE_NAME, "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=30)
        time.sleep(1.0)
    except Exception:
        pass


def copy_tree(src: str, dst: str, label: str) -> int:
    total = 0
    if not os.path.isdir(src):
        return 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        rel = os.path.relpath(root, src)
        out = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out, exist_ok=True)
        for name in files:
            s = os.path.join(root, name)
            d = os.path.join(out, name)
            try:
                # Пропускать файл можно только если он не старше источника:
                # совпадения одного размера недостаточно — обновлённый файл
                # того же размера раньше молча оставался старым.
                if (os.path.exists(d)
                        and os.path.getsize(d) == os.path.getsize(s)
                        and os.path.getmtime(d) >= os.path.getmtime(s)):
                    total += 1
                    continue
                shutil.copyfile(s, d)
                total += 1
                if total % 2000 == 0:
                    print(f"  {label}: {total} файлов…", flush=True)
            except Exception as exc:  # noqa: BLE001
                print(f"  ! {s}: {exc}")
    return total


def powershell(script: str) -> None:
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive",
                        "-Command", script],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=60)
    except Exception:
        pass


def make_shortcut(link: str, exe: str, description: str) -> None:
    powershell(
        "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{link}');"
        "$s.TargetPath='{exe}';$s.WorkingDirectory='{wd}';"
        "$s.IconLocation='{exe},0';$s.Description='{desc}';$s.Save()".format(
            link=link, exe=exe, wd=os.path.dirname(exe), desc=description))


def desktop() -> str:
    return os.path.join(os.environ.get("USERPROFILE", os.path.expanduser("~")),
                        "Desktop")


def start_menu() -> str:
    appdata = os.environ.get("APPDATA") or ""
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu",
                        "Programs", "Auraloom")


def write_uninstaller_info(root: str, files: int, exe_sha: str) -> None:
    try:
        with open(os.path.join(root, "install.json"), "w", encoding="utf-8") as fh:
            json.dump({
                "product": APP_NAME,
                "version": time.strftime("%Y-%m-%d"),
                "files": files,
                "exe_sha256": exe_sha,
                "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            }, fh, ensure_ascii=False, indent=2)
    except Exception:
        pass


def _safe_console() -> None:
    """Консоль Windows часто cp866/cp1251: без этого печать стрелок и
    длинных тире роняла установщик UnicodeEncodeError (код 1 на шаге 4).
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


def main() -> int:
    _safe_console()
    args = [a.strip().lower() for a in sys.argv[1:]]
    silent = any("silent" in a for a in args) or any(a in ("/s", "-s") for a in args)
    no_shortcut = any("no-shortcut" in a or "noshortcut" in a for a in args)
    explicit = ""
    raw = sys.argv[1:]
    for i, a in enumerate(raw):
        if a == "--target" and i + 1 < len(raw):
            explicit = raw[i + 1]
        elif a.startswith("--target="):
            explicit = a.split("=", 1)[1]

    src = here()
    src_app = os.path.join(src, "app")
    src_engine = os.path.join(src, "engine")
    print(f"=== {TITLE} ===")
    print(f"  источник: {src}")
    if not os.path.isfile(os.path.join(src_app, EXE_NAME)):
        print("  ОШИБКА: в архиве нет app\\Auraloom.exe — установщик повреждён.")
        return 2
    if not os.path.isfile(os.path.join(src_engine, "python", "python.exe")):
        print("  ОШИБКА: в архиве нет engine\\python\\python.exe — "
              "установщик повреждён.")
        return 3

    want = expected_sha(src)
    got = sha256(os.path.join(src_app, EXE_NAME))
    if want and want != got:
        print("  ОШИБКА: контрольная сумма Auraloom.exe не совпала.")
        print(f"    ожидалось: {want}")
        print(f"    получено:  {got}")
        return 4
    print(f"  SHA-256 приложения: {got}")

    root = target_root(explicit)
    app_dir = os.path.join(root, "app")
    engine_dir = os.path.join(root, "engine")
    workspace = os.path.join(root, "workspace")
    print(f"  куда: {root}")
    print(f"  профили и настройки: {workspace} (не изменяются)")
    free = shutil.disk_usage(os.path.dirname(root) or root).free
    needed = 7 * 1024 ** 3
    if free < needed:
        print(f"  ОШИБКА: мало места: {free / 1024**3:.1f} ГБ, нужно ~7 ГБ")
        return 5

    if not silent:
        try:
            input("\n  Enter — установить, Ctrl+C — отмена: ")
        except (EOFError, KeyboardInterrupt):
            print("\n  отменено")
            return 1

    close_running()
    os.makedirs(root, exist_ok=True)
    print("\n[1/4] приложение…")
    n_app = copy_tree(src_app, app_dir, "app")
    print(f"  файлов: {n_app}")
    print("\n[2/4] Engine (Python + torch + Qwen/XTTS библиотеки)…")
    n_engine = copy_tree(src_engine, engine_dir, "engine")
    print(f"  файлов: {n_engine}")

    print("\n[3/4] удалёнщик…")
    unins_src = os.path.join(src, "Uninstall.exe")
    unins = os.path.join(root, "Uninstall.exe")
    if os.path.isfile(unins_src):
        shutil.copyfile(unins_src, unins)
    exe = os.path.join(app_dir, EXE_NAME)
    write_uninstaller_info(root, n_app + n_engine, got)

    print("\n[4/4] ярлыки…")
    if not no_shortcut:
        os.makedirs(desktop(), exist_ok=True)
        make_shortcut(os.path.join(desktop(), SHORTCUT), exe,
                      "Auraloom — голосовой перевод")
        os.makedirs(start_menu(), exist_ok=True)
        make_shortcut(os.path.join(start_menu(), SHORTCUT), exe,
                      "Auraloom — голосовой перевод")
        if os.path.isfile(unins):
            make_shortcut(os.path.join(start_menu(), UNINSTALL_LINK), unins,
                          "Удалить Auraloom")

    readme = os.path.join(src, "README_BETA.txt")
    if os.path.isfile(readme):
        try:
            shutil.copyfile(readme, os.path.join(root, "README_BETA.txt"))
        except Exception:
            pass

    # Встроенный Health Check новой установки (быстрый, с timeout).
    tools_dir = os.path.join(app_dir, "_internal", "tools")
    if not os.path.isdir(tools_dir):
        tools_dir = os.path.join(app_dir, "tools")
    hc_script = os.path.join(tools_dir, "health_check.py")
    hc_python = os.path.join(engine_dir, "python", "python.exe")
    if os.path.isfile(hc_script) and os.path.isfile(hc_python):
        print("\n[Health Check] проверка установленной версии…")
        try:
            subprocess.run(
                [hc_python, hc_script,
                 "--app-dir", app_dir,
                 "--engine-dir", engine_dir,
                 "--workspace", workspace,
                 "--quick"],
                timeout=120, check=False)
        except subprocess.TimeoutExpired:
            print("  ! Health Check превысил timeout 120 с")
        except Exception as exc:  # noqa: BLE001
            print(f"  ! Health Check не запустился: {exc}")

    print("\nГотово.")
    print(f"  Программа: {exe}")
    print("  Модели ставятся в приложении: «Модели» -> карточка -> «Установить».")
    print("  Профили и настройки в workspace не тронуты.")
    if not silent:
        try:
            ans = input("Запустить Auraloom сейчас? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = ""
        if ans in ("y", "д", "да"):
            subprocess.Popen([exe], cwd=app_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

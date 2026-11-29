"""Собрать Steam-папку: Auraloom.exe + engine/ рядом.

Приложение ищет движок сначала рядом с EXE (`engine/`), потом в
%LOCALAPPDATA%. Поэтому для Steam движок кладётся прямо в депот — без
него на чистой машине приложение открывается, но переводить нечем.

    python tools/steam_package.py                 # копировать движок в бандл
    python tools/steam_package.py --link          # junction вместо копии (быстро)
    python tools/steam_package.py --verify        # только проверить бандл

Коды выхода: 0 — готово, 2 — нет движка-источника, 3 — нет бандла,
4 — мало места, 5 — проверка не прошла.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_BUNDLE = os.path.normpath(os.path.join(
    ROOT, "..", "03-ТЕСТОВЫЙ-EXE", "Auraloom"))


def local_engine() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "Auraloom", "engine")


def engine_python(engine: str) -> str | None:
    for rel in (("python", "python.exe"), ("Scripts", "python.exe")):
        path = os.path.join(engine, *rel)
        if os.path.isfile(path):
            return path
    return None


def venv_home(engine: str) -> str | None:
    """База venv из pyvenv.cfg (None — движок уже портативный)."""
    cfg = os.path.join(engine, "pyvenv.cfg")
    if not os.path.isfile(cfg):
        return None
    try:
        with open(cfg, encoding="utf-8") as fh:
            for line in fh:
                key, _, value = line.partition("=")
                if key.strip().lower() == "home":
                    return value.strip()
    except OSError:
        return None
    return None


def make_portable(dest: str) -> bool:
    """venv → портативный движок: engine/python + engine/Lib/site-packages.

    venv ссылается на Python по абсолютному пути и на другой машине не
    запустится, поэтому в депот кладётся сам интерпретатор. Пакеты уже
    лежат в engine/Lib — их не копируем повторно 5 ГБ.
    """
    if os.path.isfile(os.path.join(dest, "python", "python.exe")):
        return True
    home = venv_home(dest)
    if not home:
        return True                      # уже портативный или не venv
    if not os.path.isfile(os.path.join(home, "python.exe")):
        print(f"ОШИБКА: pyvenv.cfg указывает на {home}, но там нет python.exe — "
              "движок надо пересобрать (tools\\setup_env.ps1)")
        return False
    print(f"переношу интерпретатор: {home} -> {dest}\\python")
    target = os.path.join(dest, "python")
    os.makedirs(target, exist_ok=True)
    skip = {
        os.path.normcase(os.path.join(home, "Lib", "site-packages")),
        os.path.normcase(os.path.join(home, "Scripts")),
    }
    for base, dirs, files in os.walk(home):
        dirs[:] = [d for d in dirs
                   if os.path.normcase(os.path.join(base, d)) not in skip]
        rel = os.path.relpath(base, home)
        out = target if rel == "." else os.path.join(target, rel)
        os.makedirs(out, exist_ok=True)
        for name in files:
            src_file = os.path.join(base, name)
            try:
                shutil.copyfile(src_file, os.path.join(out, name))
                shutil.copystat(src_file, os.path.join(out, name))
            except Exception as exc:  # noqa: BLE001
                print(f"ОШИБКА: не скопирован {src_file}: {exc}")
                return False
    # pyvenv.cfg и Scripts от venv ломают портативный запуск.
    for extra in ("pyvenv.cfg", "Scripts", "Include"):
        path = os.path.join(dest, extra)
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                pass
    return True


def dir_size(path: str) -> int:
    total = 0
    for base, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return total


def counts(path: str) -> tuple[int, int]:
    files = 0
    size = 0
    for base, _dirs, names in os.walk(path):
        for name in names:
            files += 1
            try:
                size += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return files, size


def check_bundle(bundle: str) -> bool:
    exe = os.path.join(bundle, "Auraloom.exe")
    if not os.path.isfile(exe):
        print(f"ОШИБКА: нет {exe} — сначала соберите бандл "
              "(pyinstaller --distpath ../03-ТЕСТОВЫЙ-EXE app/auraloom_steam.spec)")
        return False
    return True


def link_engine(src: str, dest: str) -> bool:
    """Junction: те же файлы без копирования 5+ ГБ (только этот том)."""
    if os.path.exists(dest):
        print(f"движок уже на месте: {dest}")
        return True
    try:
        subprocess.run(["cmd", "/c", "mklink", "/J", dest, src],
                       check=True, capture_output=True, text=True)
        print(f"движок подключён junction'ом: {dest} -> {src}")
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"ОШИБКА: не удалось создать junction: {exc}")
        return False


def copy_engine(src: str, dest: str) -> bool:
    need = dir_size(src)
    parent = os.path.dirname(dest)
    free = shutil.disk_usage(parent).free
    if free < need + 512 * 1024 * 1024:
        print(f"ОШИБКА: мало места: нужно {need / 2**30:.1f} ГБ, "
              f"свободно {free / 2**30:.1f} ГБ")
        return False
    if os.path.isdir(dest):
        # Копия могла остаться от прошлой сборки: не дублируем 5 ГБ.
        print(f"движок уже на месте: {dest} "
              f"({counts(dest)[0]} файлов) — пропускаю копирование")
        return True
    print(f"копирую движок: {src} -> {dest} ({need / 2**30:.1f} ГБ)…")

    def _progress(done: int, total: int) -> None:
        if done % 2000 == 0 or done == total:
            print(f"  {done}/{total} файлов", flush=True)

    total = counts(src)[0]
    done = 0
    os.makedirs(dest, exist_ok=False)
    for base, dirs, files in os.walk(src):
        rel = os.path.relpath(base, src)
        target = dest if rel == "." else os.path.join(dest, rel)
        os.makedirs(target, exist_ok=True)
        for name in files:
            s = os.path.join(base, name)
            d = os.path.join(target, name)
            try:
                if os.path.islink(s):
                    continue
                shutil.copyfile(s, d)
                shutil.copystat(s, d)
            except Exception as exc:  # noqa: BLE001
                print(f"ОШИБКА: не скопирован {s}: {exc}")
                return False
            done += 1
            _progress(done, total)
    return True


def verify_engine(dest: str, run_torch: bool = True) -> bool:
    python = engine_python(dest)
    if not python:
        print("ОШИБКА: в бандле нет движка "
              "(engine\\Scripts\\python.exe или engine\\python\\python.exe)")
        return False
    files, size = counts(dest)
    print(f"движок в бандле: {python}")
    print(f"файлов: {files}, объём: {size / 2**30:.2f} ГБ")
    if not run_torch:
        return True
    print("проверяю движок (import torch)…", flush=True)
    # Так же, как app/studio_paths.engine_env(): пакеты лежат отдельно от
    # интерпретатора в engine/Lib/site-packages.
    env = os.environ.copy()
    site = os.path.join(dest, "Lib", "site-packages")
    if os.path.isdir(site):
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = site + (os.pathsep + old if old else "")
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        out = subprocess.run(
            [python, "-c",
             "import torch, transformers, soundfile; "
             "print(torch.__version__, torch.cuda.is_available())"],
            capture_output=True, text=True, timeout=180, env=env)
    except Exception as exc:  # noqa: BLE001
        print(f"ОШИБКА: движок не запускается: {exc}")
        return False
    version = (out.stdout or "").strip().splitlines()[-1:] or [""]
    if out.returncode != 0:
        print(f"ОШИБКА: import torch упал ({out.returncode}): "
              f"{(out.stderr or '').strip()[:400]}")
        return False
    print(f"torch (CUDA): {version[0]}")
    return True


def main() -> int:
    ap = argparse.ArgumentParser(description="Steam-пакет Auraloom")
    ap.add_argument("--bundle", default=DEFAULT_BUNDLE)
    ap.add_argument("--engine-src", default=local_engine())
    ap.add_argument("--link", action="store_true",
                    help="junction вместо копирования (тот же том)")
    ap.add_argument("--verify", action="store_true",
                    help="только проверить готовый бандл")
    ap.add_argument("--no-torch", action="store_true",
                    help="не запускать import torch при проверке")
    args = ap.parse_args()

    if not os.path.isdir(args.bundle):
        print(f"ОШИБКА: нет папки бандла {args.bundle}")
        return 3
    if not check_bundle(args.bundle):
        return 3

    dest = os.path.join(args.bundle, "engine")
    if not args.verify:
        if not os.path.isdir(args.engine_src):
            print(f"ОШИБКА: нет движка-источника {args.engine_src}. "
                  "Укажите --engine-src или поставьте движок "
                  "(tools\\setup_env.ps1).")
            return 2
        if not engine_python(args.engine_src):
            print(f"ОШИБКА: в {args.engine_src} нет python.exe — "
                  "это не установленный движок")
            return 2
        if not engine_python(args.engine_src) and not venv_home(args.engine_src):
            print(f"ОШИБКА: в {args.engine_src} нет python.exe — "
                  "это не установленный движок")
            return 2
        ok = (link_engine(args.engine_src, dest) if args.link
              else copy_engine(args.engine_src, dest))
        if not ok:
            return 5
        if not args.link and not make_portable(dest):
            return 5

    ok = verify_engine(dest, run_torch=not args.no_torch)
    print("ИТОГ:", "бандл готов" if ok else "бандл не готов")
    return 0 if ok else 5


if __name__ == "__main__":
    raise SystemExit(main())

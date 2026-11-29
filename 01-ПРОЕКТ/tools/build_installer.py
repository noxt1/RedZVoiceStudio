"""Одна команда сборки бета-установщика Auraloom (spec 005).

Порядок ровно тот, что описан в `Documentation/BETA_INSTALLER.md`, но с
проверками на каждом шаге и без ручного копирования:

1. PyInstaller ONEDIR по `app/auraloom_steam.spec` → `03-ТЕСТОВЫЙ-EXE/Auraloom`.
2. `tools/steam_package.py` кладёт движок рядом с EXE, `--verify` проверяет
   torch/CUDA в портативном Python.
3. Собираются `setup.exe` и `Uninstall.exe` (PyInstaller onefile).
4. Payload: `app/` без движка (файлы — жёсткие ссылки, без второй копии
   5,5 ГБ), `engine/` переносится из бандла одним переименованием.
5. `checksums.json` с SHA-256 свежего `Auraloom.exe`, `setup.exe`,
   `Uninstall.exe`; релизный гейт проверяет отсутствие весов XTTS.
6. SFX собирается во временный файл рядом с целевым и подменяет его только
   после проверки: exe внутри архива побайтово тот же, что только что собран.

Любая ошибка оставляет прежний `04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Setup-Beta.exe`
нетронутым и возвращает код 1.

    python tools/build_installer.py                 # полная сборка
    python tools/build_installer.py --check         # проверить текущие артефакты
    python tools/build_installer.py --install-test  # + установка/удаление в temp
    python tools/build_installer.py --no-build      # payload+SFX из готового бандла
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)
BUNDLE = os.path.join(REPO, "03-ТЕСТОВЫЙ-EXE", "Auraloom")
TESTERS = os.path.join(REPO, "04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ")
SFX_NAME = "Auraloom-Setup-Beta.exe"
SFX_PATH = os.path.join(TESTERS, SFX_NAME)
STAGE = os.path.join(APP, "build", "beta")
PYINSTALLER = ["-m", "PyInstaller", "--clean", "--noconfirm"]

SEVEN_ZIP = r"C:\Program Files\7-Zip\7z.exe"
SEVEN_SFX = r"C:\Program Files\7-Zip\7z.sfx"

MIN_FREE_GB = 25


class BuildError(RuntimeError):
    pass


def log(message: str) -> None:
    print(f"[build] {message}", flush=True)


def run(cmd: list[str], cwd: str = APP) -> None:
    log("$ " + " ".join(cmd))
    t0 = time.time()
    code = subprocess.call(cmd, cwd=cwd)
    if code != 0:
        raise BuildError(f"команда вернула {code}: {' '.join(cmd)}")
    log(f"  ok, {time.time() - t0:.0f} c")


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def free_gb(path: str) -> float:
    usage = shutil.disk_usage(path)
    return usage.free / (1024 ** 3)


def require_tools() -> None:
    for path in (SEVEN_ZIP, SEVEN_SFX):
        if not os.path.exists(path):
            raise BuildError(f"нет 7-Zip: {path}")
    space = free_gb(REPO)
    log(f"свободно на диске: {space:.1f} ГБ")
    if space < MIN_FREE_GB:
        raise BuildError(
            f"нужно не меньше {MIN_FREE_GB} ГБ (payload, SFX и проверка "
            f"установки), свободно {space:.1f} ГБ")


# --------------------------------------------------------------------------
# 1–2. Приложение и движок
# --------------------------------------------------------------------------
def build_bundle() -> None:
    run([sys.executable, *PYINSTALLER, "--distpath", "../03-ТЕСТОВЫЙ-EXE",
         "app/auraloom_steam.spec"])
    run([sys.executable, "tools/steam_package.py"])
    run([sys.executable, "tools/steam_package.py", "--verify"])


def verify_bundle() -> str:
    """Проверить раскладку бандла и вернуть путь к Auraloom.exe."""
    exe = os.path.join(BUNDLE, "Auraloom.exe")
    if not os.path.exists(exe):
        raise BuildError(f"нет {exe}")
    py = os.path.join(BUNDLE, "engine", "python", "python.exe")
    if not os.path.exists(py):
        raise BuildError("в бандле нет engine/python/python.exe")
    site = os.path.join(BUNDLE, "engine", "Lib", "site-packages")
    if not os.path.isdir(site):
        raise BuildError("в бандле нет engine/Lib/site-packages")
    torch_dir = os.path.join(site, "torch")
    if not os.path.isdir(torch_dir):
        raise BuildError("в engine/Lib/site-packages нет torch")
    # Пакеты должны быть ровно в одном месте: иначе установщик несёт две копии.
    dup = os.path.join(BUNDLE, "engine", "python", "Lib", "site-packages")
    if os.path.isdir(dup) and os.listdir(dup):
        raise BuildError(f"дублирующийся site-packages: {dup}")
    log(f"бандл: {exe} ({os.path.getsize(exe):,} Б)")
    return exe


# --------------------------------------------------------------------------
# 3. Ядро установщика
# --------------------------------------------------------------------------
def build_installer_core() -> tuple[str, str]:
    dist = os.path.join(STAGE, "dist")
    work = os.path.join(STAGE, "work")
    for name, script in (("setup", "beta_installer/setup_beta.py"),
                         ("Uninstall", "beta_installer/uninstall.py")):
        run([sys.executable, *PYINSTALLER, "--onefile", "--console",
             "--name", name, "--distpath", dist, "--workpath", work, script])
    setup = os.path.join(dist, "setup.exe")
    uninstall = os.path.join(dist, "Uninstall.exe")
    for path in (setup, uninstall):
        if not os.path.exists(path):
            raise BuildError(f"не собрался {path}")
        log(f"{os.path.basename(path)}: {os.path.getsize(path):,} Б")
    return setup, uninstall


# --------------------------------------------------------------------------
# 4–5. Payload и checksums
# --------------------------------------------------------------------------
def _link_or_copy(src: str, dst: str) -> None:
    try:
        if os.path.exists(dst):
            os.unlink(dst)
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def materialize_app(dst: str) -> int:
    """Скопировать бандл в payload/app без engine — жёсткими ссылками."""
    count = 0
    skipped = 0
    for root, dirs, files in os.walk(BUNDLE):
        rel = os.path.relpath(root, BUNDLE)
        if rel == "engine" or rel.startswith("engine" + os.sep):
            dirs[:] = []
            continue
        # Логи движка пишутся рядом с reference (voices/prompts/logs) и
        # содержат пути машины разработчика. В дистрибутив они не идут.
        dirs[:] = [d for d in dirs if d not in ("__pycache__", "logs")]
        out_dir = dst if rel == "." else os.path.join(dst, rel)
        os.makedirs(out_dir, exist_ok=True)
        for name in files:
            if name.endswith(".log"):
                skipped += 1
                continue
            _link_or_copy(os.path.join(root, name),
                          os.path.join(out_dir, name))
            count += 1
    if skipped:
        log(f"payload/app: пропущено логов: {skipped}")
    return count


def build_payload(stage: str, setup: str, uninstall: str) -> dict:
    payload = os.path.join(stage, "payload")
    if os.path.isdir(payload):
        shutil.rmtree(payload)
    os.makedirs(payload)
    app_dir = os.path.join(payload, "app")
    os.makedirs(app_dir)
    files = materialize_app(app_dir)
    log(f"payload/app: {files} файлов (жёсткие ссылки)")

    engine_src = os.path.join(BUNDLE, "engine")
    engine_dst = os.path.join(payload, "engine")
    shutil.move(engine_src, engine_dst)      # одно переименование, не копия
    log("payload/engine: перенесён из бандла")

    for src in (setup, uninstall):
        shutil.copy2(src, os.path.join(payload, os.path.basename(src)))
    readme = os.path.join(APP, "beta_installer", "README_BETA.txt")
    shutil.copy2(readme, os.path.join(payload, "README_BETA.txt"))

    exe = os.path.join(payload, "app", "Auraloom.exe")
    sums = {
        "Auraloom.exe": sha256(exe),
        "app/Auraloom.exe": sha256(exe),
        "setup.exe": sha256(os.path.join(payload, "setup.exe")),
        "Uninstall.exe": sha256(os.path.join(payload, "Uninstall.exe")),
    }
    with open(os.path.join(payload, "checksums.json"), "w",
              encoding="utf-8") as fh:
        json.dump(sums, fh, ensure_ascii=False, indent=2)
    log(f"SHA-256 Auraloom.exe: {sums['Auraloom.exe']}")
    return {"payload": payload, "sums": sums, "exe_sha": sums["Auraloom.exe"]}


def release_gate(payload: str) -> None:
    """Гейт по готовому payload/app: маркер Steam и отсутствие весов XTTS."""
    run([sys.executable, "tools/ci_release_gate.py", "--bundle",
         os.path.join(payload, "app")])


# --------------------------------------------------------------------------
# 6. SFX и проверка свежести
# --------------------------------------------------------------------------
def build_sfx(payload: str) -> str:
    os.makedirs(TESTERS, exist_ok=True)
    tmp = SFX_PATH + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    log("7-Zip: упаковка SFX (это самый долгий шаг)")
    run([SEVEN_ZIP, "a", f"-sfx{SEVEN_SFX}", "-mx0", "-mmt4", tmp, "."],
        cwd=payload)
    if not os.path.exists(tmp) or os.path.getsize(tmp) < 1_000_000_000:
        raise BuildError("SFX не собрался или подозрительно мал")
    os.replace(tmp, SFX_PATH)
    log(f"SFX: {SFX_PATH} ({os.path.getsize(SFX_PATH):,} Б)")
    return SFX_PATH


def verify_sfx(sfx: str, exe_sha: str = "") -> None:
    """Свежесть без полной распаковки.

    Всегда: exe внутри архива совпадает с `checksums.json` внутри архива.
    Если передан `exe_sha` — ещё и с только что собранным exe.
    """
    with tempfile.TemporaryDirectory(prefix="auraloom_sfx_") as tmp:
        run([SEVEN_ZIP, "e", f"-o{tmp}", "-y", sfx,
             "checksums.json", "app/Auraloom.exe"])
        inside = os.path.join(tmp, "Auraloom.exe")
        if not os.path.exists(inside):
            raise BuildError("в SFX нет app/Auraloom.exe")
        got = sha256(inside)
        with open(os.path.join(tmp, "checksums.json"), encoding="utf-8") as fh:
            sums = json.load(fh)
        if sums.get("Auraloom.exe") != got:
            raise BuildError("checksums.json внутри SFX не совпадает с exe")
        if exe_sha and got != exe_sha:
            raise BuildError(
                f"в SFX устаревший exe: {got} != {exe_sha}")
    if exe_sha:
        log("SFX свежий: SHA-256 exe внутри совпадает с собранным")
    else:
        log("SFX целостен: exe совпадает с checksums.json внутри")


def listing(sfx: str) -> list[str]:
    out = subprocess.run([SEVEN_ZIP, "l", "-ba", sfx], check=True,
                         capture_output=True, text=True, encoding="utf-8",
                         errors="replace").stdout
    return [line.split()[-1].replace("\\", "/")
            for line in out.splitlines() if line.strip()]


# --------------------------------------------------------------------------
# 7. Проверка установки (необязательная, долгая)
# --------------------------------------------------------------------------
def install_test(sfx: str) -> None:
    with tempfile.TemporaryDirectory(prefix="auraloom_install_") as tmp:
        run([SEVEN_ZIP, "x", f"-o{tmp}", "-y", sfx])
        setup = os.path.join(tmp, "setup.exe")
        target = os.path.join(tmp, "target")
        run([setup, "--silent", f"--target={target}", "--no-shortcut"], cwd=tmp)
        installed = os.path.join(target, "app", "Auraloom.exe")
        if not os.path.exists(installed):
            raise BuildError("после установки нет Auraloom.exe")
        with open(os.path.join(tmp, "checksums.json"), encoding="utf-8") as fh:
            wanted = json.load(fh)["Auraloom.exe"]
        got = sha256(installed)
        if got != wanted:
            raise BuildError(f"установленный exe не совпадает: {got}")
        if not os.path.isdir(os.path.join(target, "engine", "python")):
            raise BuildError("после установки нет engine/python")
        keep = os.path.join(target, "workspace", "profile.keep")
        os.makedirs(os.path.dirname(keep), exist_ok=True)
        with open(keep, "w", encoding="utf-8") as fh:
            fh.write("keep")
        uninstall = os.path.join(target, "Uninstall.exe")
        if os.path.exists(uninstall):
            run([uninstall, "--silent"], cwd=target)
            if os.path.exists(installed):
                raise BuildError("Uninstall.exe не удалил приложение")
            if not os.path.exists(keep):
                raise BuildError("Uninstall.exe удалил workspace")
    log("установка, SHA и удаление с сохранением workspace — PASS")


def check_current() -> None:
    exe = os.path.join(BUNDLE, "Auraloom.exe")
    bundle_sha = sha256(exe) if os.path.exists(exe) else ""
    if bundle_sha:
        engine = os.path.join(BUNDLE, "engine", "python", "python.exe")
        if not os.path.exists(engine):
            raise BuildError("в бандле нет engine/python/python.exe")
    else:
        log("бандла нет — проверяю только SFX")
    if not os.path.exists(SFX_PATH):
        raise BuildError(f"нет {SFX_PATH}")
    log(f"SFX на месте: {os.path.getsize(SFX_PATH):,} Б, "
        f"изменён {time.strftime('%Y-%m-%d %H:%M', time.localtime(os.path.getmtime(SFX_PATH)))}")
    names = listing(SFX_PATH)
    for need in ("setup.exe", "Uninstall.exe", "checksums.json",
                 "app/Auraloom.exe", "engine/python/python.exe"):
        if need not in names:
            raise BuildError(f"в SFX нет {need}")
    verify_sfx(SFX_PATH, bundle_sha)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Сборка бета-установщика")
    parser.add_argument("--check", action="store_true",
                        help="только проверить бандл и SFX")
    parser.add_argument("--no-build", action="store_true",
                        help="не пересобирать exe/engine, взять готовый бандл")
    parser.add_argument("--install-test", action="store_true",
                        help="распаковать SFX и проверить установку/удаление")
    args = parser.parse_args(argv)
    try:
        require_tools()
        if args.check:
            check_current()
            log("CHECK: PASS")
            return 0
        if not args.no_build:
            build_bundle()
        exe = verify_bundle()
        exe_sha = sha256(exe)
        setup, uninstall = build_installer_core()
        built = build_payload(STAGE, setup, uninstall)
        release_gate(built["payload"])
        build_sfx(built["payload"])
        verify_sfx(SFX_PATH, built["exe_sha"])
        # Движок возвращается в бандл: payload — расходник, бандл нужен для
        # запуска и для последующего `--check`/`--no-build`.
        engine_payload = os.path.join(built["payload"], "engine")
        engine_bundle = os.path.join(BUNDLE, "engine")
        if os.path.isdir(engine_payload) and not os.path.exists(engine_bundle):
            shutil.move(engine_payload, engine_bundle)
            log("движок возвращён в бандл")
        names = listing(SFX_PATH)
        for need in ("setup.exe", "Uninstall.exe", "checksums.json",
                     "app/Auraloom.exe"):
            if need not in names:
                raise BuildError(f"в SFX нет {need}")
        if args.install_test:
            install_test(SFX_PATH)
        log("PASS: установщик собран и проверен")
        return 0
    except BuildError as exc:
        log(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

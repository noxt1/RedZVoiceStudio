"""Одна команда сборки бета-установщика Auraloom (spec 005).

Порядок ровно тот, что описан в `Documentation/BETA_INSTALLER.md`, но с
проверками на каждом шаге и без ручного копирования:

1. PyInstaller ONEDIR по `app/auraloom_steam.spec` → staging
   `03-ТЕСТОВЫЙ-EXE/.Auraloom-staging/Auraloom`; действующая сборка не
   трогается до полного PASS.
2. `tools/steam_package.py --verify` проверяет torch/CUDA в портативном
   Python; движок подключается junction'ом на проверенный архивный.
3. Собираются `setup.exe` и `Uninstall.exe` (PyInstaller onefile).
4. Payload: `app/` и `engine/` — жёсткие ссылки на реальные файлы (junction
   не переносится как ссылка: содержимое движка попадает в SFX).
5. `checksums.json` с SHA-256 свежего `Auraloom.exe`, `setup.exe`,
   `Uninstall.exe`; релизный гейт проверяет отсутствие весов XTTS.
6. SFX собирается во временный `*.tmp`, проверяется (список, SHA, установка)
   и только потом атомарно заменяет целевой установщик.
7. После полного PASS staging-бандл становится `03-ТЕСТОВЫЙ-EXE/Auraloom`;
   прежний бандл удаляется. Откат держит комплект: два поколения kits
   (`CURRENT`/`PREVIOUS`) — политика в `tools/build_retention.py`.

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

try:  # запуск как tools/build_installer.py
    from tools import build_env, build_retention, packaging_rules
except ImportError:  # pragma: no cover
    import build_env
    import build_retention
    import packaging_rules

BUILDS = os.path.join(REPO, "03-ТЕСТОВЫЙ-EXE")
STAGING = os.path.join(BUILDS, ".Auraloom-staging")
STAGING_BUNDLE = os.path.join(STAGING, "Auraloom")
ACTIVE_BUNDLE = os.path.join(BUILDS, "Auraloom")
ARCHIVE_ENGINE = os.path.join(REPO, "02-АРХИВ", "Auraloom-previous",
                              "engine")
TESTERS = os.path.join(REPO, "04-СБОРКИ-ДЛЯ-ТЕСТЕРОВ")
SFX_NAME = "Auraloom-Setup-Beta.exe"
SFX_PATH = os.path.join(TESTERS, SFX_NAME)
STAGE = build_env.build_root("beta")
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
def link_engine(bundle: str) -> None:
    """Подключить движок junction'ом, не копируя 5,46 ГБ.

    `steam_package.py --link` передаёт в mklink относительный путь и падает
    на кириллице, поэтому junction создаём сами, абсолютными путями.
    """
    dst = os.path.join(bundle, "engine")
    if os.path.exists(dst):
        return
    if not os.path.isdir(ARCHIVE_ENGINE):
        raise BuildError(f"нет проверенного движка: {ARCHIVE_ENGINE}")
    if os.name == "nt":
        code = subprocess.call(["cmd", "/c", "mklink", "/J", dst,
                                ARCHIVE_ENGINE],
                               stdout=subprocess.DEVNULL)
        if code != 0 or not os.path.isdir(dst):
            raise BuildError("не удалось создать junction на движок")
        log(f"движок: junction -> {ARCHIVE_ENGINE}")
    else:
        os.symlink(ARCHIVE_ENGINE, dst, target_is_directory=True)
        log("движок: symlink (не Windows)")


def default_bundle() -> str:
    """Staging, если он уже собран, иначе действующая сборка."""
    if os.path.isdir(STAGING_BUNDLE):
        return STAGING_BUNDLE
    return ACTIVE_BUNDLE


def build_bundle() -> None:
    """Собрать новый ONEDIR в staging, не трогая действующую сборку."""
    if os.path.isdir(STAGING):
        shutil.rmtree(STAGING)
    run([sys.executable, *PYINSTALLER, "--distpath", STAGING,
         "app/auraloom_steam.spec"])
    link_engine(STAGING_BUNDLE)
    run([sys.executable, "tools/steam_package.py", "--bundle",
         STAGING_BUNDLE, "--verify"])


def verify_bundle(bundle: str) -> str:
    """Проверить раскладку бандла и вернуть путь к Auraloom.exe."""
    if not os.path.isdir(bundle):
        raise BuildError(f"нет бандла: {bundle}")
    exe = os.path.join(bundle, "Auraloom.exe")
    if not os.path.exists(exe):
        raise BuildError(f"нет {exe}")
    py = os.path.join(bundle, "engine", "python", "python.exe")
    if not os.path.exists(py):
        raise BuildError("в бандле нет engine/python/python.exe")
    site = os.path.join(bundle, "engine", "Lib", "site-packages")
    if not os.path.isdir(site):
        raise BuildError("в бандле нет engine/Lib/site-packages")
    torch_dir = os.path.join(site, "torch")
    if not os.path.isdir(torch_dir):
        raise BuildError("в engine/Lib/site-packages нет torch")
    # Пакеты должны быть ровно в одном месте: иначе установщик несёт две копии.
    dup = os.path.join(bundle, "engine", "python", "Lib", "site-packages")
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


def materialize_app(dst: str, bundle: str, commercial: bool = False) -> int:
    """Скопировать бандл в payload/app без engine — жёсткими ссылками."""
    count = 0
    skipped = 0
    excluded = 0
    for root, dirs, files in os.walk(bundle):
        rel = os.path.relpath(root, bundle)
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
            rel_file = (name if rel == "." else
                        os.path.join(rel, name).replace(os.sep, "/"))
            if commercial and packaging_rules.commercial_excluded(rel_file):
                excluded += 1
                continue
            _link_or_copy(os.path.join(root, name),
                          os.path.join(out_dir, name))
            count += 1
    if skipped:
        log(f"payload/app: пропущено логов: {skipped}")
    if excluded:
        log(f"payload/app: исключено из коммерческой поставки "
            f"(UNVERIFIED/BLOCKED): {excluded}")
    return count


def materialize_engine(engine_src: str, dst: str) -> int:
    """Положить реальные файлы движка в payload.

    Junction — не содержимое: файлы линкуются/копируются в payload, поэтому
    внутри SFX окажутся настоящие python.exe и site-packages, а не ссылка на
    папку разработчика.

    Состав — по единым правилам `packaging_rules.iter_engine_files` (те же,
    что у engine.zip): тестовые данные сторонних пакетов, заголовки и
    отладочные символы в поставку не попадают.
    """
    count = 0
    rels: list[str] = []
    for path, rel in packaging_rules.iter_engine_files(engine_src):
        out = os.path.join(dst, rel.replace("/", os.sep))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        _link_or_copy(path, out)
        count += 1
        rels.append(rel)
    missing = packaging_rules.check_engine_required(rels)
    if missing:
        raise BuildError("в payload/engine не хватает обязательных файлов: "
                         + ", ".join(missing))
    return count


def build_payload(stage: str, setup: str, uninstall: str, bundle: str,
                  edition: str = "Test") -> dict:
    commercial = str(edition).strip().lower() == "commercial"
    payload = os.path.join(stage, "payload")
    if os.path.isdir(payload):
        shutil.rmtree(payload)
    os.makedirs(payload)
    app_dir = os.path.join(payload, "app")
    os.makedirs(app_dir)
    files = materialize_app(app_dir, bundle, commercial=commercial)
    log(f"payload/app: {files} файлов (жёсткие ссылки)")

    engine_src = os.path.realpath(os.path.join(bundle, "engine"))
    engine_dst = os.path.join(payload, "engine")
    count = materialize_engine(engine_src, engine_dst)
    log(f"payload/engine: {count} файлов из {engine_src} (жёсткие ссылки)")
    for need in (os.path.join(engine_dst, "python", "python.exe"),
                 os.path.join(engine_dst, "Lib", "site-packages", "torch")):
        if not os.path.exists(need):
            raise BuildError(f"в payload нет {need}")

    for src in (setup, uninstall):
        shutil.copy2(src, os.path.join(payload, os.path.basename(src)))
    readme = os.path.join(APP, "beta_installer", "README_BETA.txt")
    shutil.copy2(readme, os.path.join(payload, "README_BETA.txt"))

    exe = os.path.join(payload, "app", "Auraloom.exe")
    sums = {
        "edition": edition,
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


def release_gate(payload: str, commercial: bool = False) -> None:
    """Гейт по готовому payload: политика движков и лицензии поставки.

    Для коммерческой сборки Commercial Gate обязателен и проверяет весь
    payload: профиль, app, engine и вложенные архивы. Любая ошибка гейта
    останавливает сборку до упаковки SFX.
    """
    app_dir = os.path.join(payload, "app")
    if commercial:
        run([sys.executable, "tools/ci_release_gate.py", "--commercial",
             "--bundle", payload])
        # check_distribution проверяет фактические файлы (Qt GPLv3-only,
        # piper, веса XTTS, LICENSES) по всему payload, включая engine.
        run([sys.executable, "tools/check_distribution.py", "--dist", payload])
        return
    run([sys.executable, "tools/ci_release_gate.py", "--bundle", app_dir])
    # check_distribution проверяет фактические файлы (Qt GPLv3-only, piper,
    # веса XTTS, LICENSES), а не только .spec.
    run([sys.executable, "tools/check_distribution.py", "--dist", app_dir])


def gate_installer(payload: str, sfx: str) -> None:
    """Проверить итоговый установщик: содержимое совпадает с payload."""
    run([sys.executable, "tools/ci_release_gate.py", "--commercial",
         "--bundle", payload, "--installer", sfx])


# --------------------------------------------------------------------------
# 6. SFX и проверка свежести
# --------------------------------------------------------------------------
def build_sfx(payload: str) -> str:
    """Собрать SFX во временный файл; замена целевого — только после PASS."""
    os.makedirs(TESTERS, exist_ok=True)
    tmp = SFX_PATH + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    log("7-Zip: упаковка SFX (это самый долгий шаг)")
    run([SEVEN_ZIP, "a", f"-sfx{SEVEN_SFX}", "-mx0", "-mmt4", tmp, "."],
        cwd=payload)
    if not os.path.exists(tmp) or os.path.getsize(tmp) < 1_000_000_000:
        raise BuildError("SFX не собрался или подозрительно мал")
    log(f"SFX (временный): {tmp} ({os.path.getsize(tmp):,} Б)")
    return tmp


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


def check_current(bundle: str | None = None) -> None:
    bundle = bundle or default_bundle()
    exe = os.path.join(bundle, "Auraloom.exe")
    bundle_sha = sha256(exe) if os.path.exists(exe) else ""
    if bundle_sha:
        engine = os.path.join(bundle, "engine", "python", "python.exe")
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
    parser.add_argument("--bundle", default="",
                        help="готовый ONEDIR (по умолчанию staging, иначе active)")
    parser.add_argument(
        "--edition", choices=("test", "commercial"), default="test",
        help="test — обычная сборка; commercial — обязательный Commercial "
             "Release Gate по профилю, app, engine и установщику")
    args = parser.parse_args(argv)
    build_env.start_log(build_env.build_root("logs"), "build-installer")
    commercial = args.edition == "commercial"
    if commercial:
        os.environ["AURALOOM_EDITION"] = "commercial"
    else:
        os.environ.pop("AURALOOM_EDITION", None)
    try:
        require_tools()
        if args.check:
            check_current(args.bundle or None)
            log("CHECK: PASS")
            return 0
        if not args.no_build:
            build_bundle()
        bundle = args.bundle or default_bundle()
        log(f"бандл: {bundle}")
        exe = verify_bundle(bundle)
        setup, uninstall = build_installer_core()
        built = build_payload(STAGE, setup, uninstall, bundle,
                              "Commercial" if commercial else "Test")
        release_gate(built["payload"], commercial)
        tmp_sfx = build_sfx(built["payload"])
        # Проверки — только по временному файлу. Целевой установщик
        # подменяется последним шагом, после полного PASS.
        verify_sfx(tmp_sfx, built["exe_sha"])
        names = listing(tmp_sfx)
        for need in ("setup.exe", "Uninstall.exe", "checksums.json",
                     "app/Auraloom.exe", "engine/python/python.exe"):
            if need not in names:
                raise BuildError(f"в SFX нет {need}")
        if commercial:
            # Итоговый установщик проверяется после упаковки и до замены
            # целевого файла: SFX не может нести того, чего нет в payload.
            gate_installer(built["payload"], tmp_sfx)
        if args.install_test:
            install_test(tmp_sfx)
        os.replace(tmp_sfx, SFX_PATH)
        verify_sfx(SFX_PATH, built["exe_sha"])
        log(f"SFX готов: {SFX_PATH} ({os.path.getsize(SFX_PATH):,} Б)")
        if not args.no_build and os.path.isdir(STAGING_BUNDLE):
            try:
                build_retention.promote_bundle(STAGING_BUNDLE, ACTIVE_BUNDLE)
            except build_retention.RetentionError as exc:
                raise BuildError(f"замена бандла: {exc}") from exc
            shutil.rmtree(STAGING, ignore_errors=True)
        log(f"RESULT: установщик {SFX_PATH}")
        log("PASS: установщик собран и проверен")
        return 0
    except BuildError as exc:
        log(f"FAIL: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

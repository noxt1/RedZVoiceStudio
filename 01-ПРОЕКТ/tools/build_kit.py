"""Собрать комплект для тестера: GUI Setup + payload + manifest + SHA.

    python tools/build_kit.py --bundle "../03-ТЕСТОВЫЙ-EXE/Auraloom"

Комплект не является одним огромным PE: Setup.exe — обычное x64 приложение,
рядом лежат payload/app.zip и payload/engine.zip с манифестом и checksums.

Штатный процесс единственный: BUILD → STAGING → VERIFY → ROTATE.
Комплект всегда собирается в `05-.../.Auraloom-staging`, проверяется по
SHA256SUMS.txt и только потом становится CURRENT; ошибка не трогает
CURRENT/PREVIOUS. Произвольный `--out` и отключение ротации удалены: они
позволяли обойти политику `Documentation/BUILD_RETENTION.md`.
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
import zipfile
import zlib

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)

try:  # запуск и как tools/build_kit.py, и как tools.build_kit из тестов
    from tools import build_env, build_retention, packaging_rules
except ImportError:  # pragma: no cover
    import build_env
    import build_retention
    import packaging_rules

# Каталог рабочей сборки Setup/Uninstall. B: — диск сборок (дисковая
# политика проекта), AURALOOM_BUILD_DIR переопределяет корень. Содержимое
# не меняется.
BUILD_ROOT = build_env.build_root("pyinstaller")

# Документы тестера кладутся в корень комплекта: человек, который не знает
# проекта, должен найти инструкцию рядом с Setup.exe, а не в Git.
TESTER_DOCS = (
    ("Documentation/TESTING/AURALOOM_TESTER_QUICK_START.md",
     "README-ТЕСТЕРУ.md"),
    ("Documentation/TESTING/AURALOOM_EXTERNAL_TESTING_CHECKLIST.md",
     "ЧЕК-ЛИСТ-ТЕСТИРОВАНИЯ.md"),
    ("Documentation/TESTING/AURALOOM_TEST_REPORT_TEMPLATE.md",
     "ФОРМА-ОТЧЁТА-ОБ-ОШИБКЕ.md"),
)


def log(message: str) -> None:
    print(f"[kit] {message}", flush=True)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def version_of(bundle: str) -> str:
    # Сначала исходник: PyInstaller компилирует branding.py в PYZ, и в
    # ONEDIR-бандле файла может не быть — тогда манифест молча получал
    # старую версию из захардкоженного fallback.
    for name in (os.path.join(APP, "app", "branding.py"),
                 os.path.join(bundle, "branding.py"),
                 os.path.join(bundle, "_internal", "branding.py")):
        path = name
        if os.path.isfile(path):
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
                for line in text.splitlines():
                    if line.strip().startswith("APP_VERSION"):
                        return line.split("=", 1)[1].strip().strip("\"'")
            except Exception:  # noqa: BLE001
                pass
    return "2026.11.30-rc3"


def engine_signature(engine: str) -> str:
    """Отпечаток содержимого движка по всем поставляемым файлам.

    Раньше хэшировались только python.exe и torch/version.py, поэтому
    обновление любого другого пакета не меняло подпись, и установщик
    пропускал переустановку движка. Считается по тому же списку файлов,
    что попадает в engine.zip (tools/packaging_rules.py), поэтому мусор
    и тестовые данные на подпись не влияют.
    """
    h = hashlib.sha256()
    try:
        entries = sorted(packaging_rules.iter_engine_files(engine),
                         key=lambda item: item[1])
    except Exception:  # noqa: BLE001
        entries = []
    if not entries:
        # Нет дерева движка (или правила недоступны): хотя бы не совпадать
        # с подписью настоящего движка.
        h.update(b"empty-engine")
        return h.hexdigest()[:32]
    for src, rel in entries:
        h.update(rel.replace("\\", "/").encode("utf-8"))
        h.update(b"\0")
        try:
            h.update(sha256(src).encode())
        except OSError:
            h.update(b"missing")
        h.update(b"\n")
    return h.hexdigest()[:32]


def installer_pyinstaller_cmd(name: str, entry: str, dist: str,
                              work: str) -> list[str]:
    """Команда PyInstaller для Setup/Uninstall.

    ``tools/`` в ``--paths`` обязателен: lifecycle_adapter и оркестратор
    импортируют component_* модули из ``tools/``, а не из ``tools/installer``.
    """
    return [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
            "--onefile", "--windowed", "--name", name,
            "--paths", os.path.join(APP, "tools"),
            "--paths", os.path.join(APP, "tools", "installer"),
            "--distpath", dist, "--workpath", work,
            "--specpath", work, entry]


def build_setup(out_dir: str) -> str:
    work = os.path.join(BUILD_ROOT, "setup")
    dist = os.path.join(BUILD_ROOT, "setup_dist")
    for path in (work, dist):
        if os.path.isdir(path):
            shutil.rmtree(path)
    entry = os.path.join(APP, "tools", "installer", "main.py")
    cmd = installer_pyinstaller_cmd("Auraloom-Setup", entry, dist, work)
    log("PyInstaller: Setup.exe")
    code = subprocess.call(cmd, cwd=APP)
    if code != 0:
        raise SystemExit(f"PyInstaller вернул {code}")
    built = os.path.join(dist, "Auraloom-Setup.exe")
    if not os.path.isfile(built):
        raise SystemExit("Setup.exe не собрался")
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "Auraloom-Setup.exe")
    shutil.copy2(built, target)
    return target


def build_uninstaller(out_dir: str) -> str:
    """Собрать отдельный Uninstall.exe (GUI, не требует payload)."""
    work = os.path.join(BUILD_ROOT, "uninstall")
    dist = os.path.join(BUILD_ROOT, "uninstall_dist")
    for path in (work, dist):
        if os.path.isdir(path):
            shutil.rmtree(path)
    entry = os.path.join(APP, "tools", "installer", "uninstall_main.py")
    cmd = installer_pyinstaller_cmd("Uninstall", entry, dist, work)
    log("PyInstaller: Uninstall.exe")
    code = subprocess.call(cmd, cwd=APP)
    if code != 0:
        raise SystemExit(f"PyInstaller вернул {code}")
    built = os.path.join(dist, "Uninstall.exe")
    if not os.path.isfile(built):
        raise SystemExit("Uninstall.exe не собрался")
    os.makedirs(out_dir, exist_ok=True)
    target = os.path.join(out_dir, "Uninstall.exe")
    shutil.copy2(built, target)
    return target


def zip_tree(zip_path: str, root: str, arc_prefix: str,
             skip_dirs=(), skip_ext=(), entries=None,
             skip_if=None) -> tuple[int, int]:
    """Упаковать каталог без сжатия (ZIP64), вернуть (файлов, байт).

    `entries` — готовый список `(абсолютный путь, путь внутри архива)`.
    Движок передаёт его из `packaging_rules.iter_engine_files()`: состав
    архива определяется правилами, а не содержимым каталога.
    """
    count = 0
    size = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED,
                         allowZip64=True) as zf:
        if entries is not None:
            for src, rel in entries:
                if skip_if is not None and skip_if(rel):
                    continue
                zf.write(src, arc_prefix + "/" + rel)
                count += 1
                size += os.path.getsize(src)
            return count, size
        for base, dirs, files in os.walk(root):
            rel = os.path.relpath(base, root)
            dirs[:] = [d for d in dirs if d not in skip_dirs]
            if rel == ".":
                arc_dir = arc_prefix
            else:
                arc_dir = arc_prefix + "/" + rel.replace(os.sep, "/")
            for name in files:
                if name.endswith(skip_ext):
                    continue
                rel_file = name if rel == "." else rel.replace(os.sep, "/") + "/" + name
                if skip_if is not None and skip_if(rel_file):
                    continue
                src = os.path.join(base, name)
                arc = arc_dir + "/" + name
                zf.write(src, arc)
                count += 1
                size += os.path.getsize(src)
    return count, size


def crc32_file(path: str) -> int:
    value = 0
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            value = zlib.crc32(chunk, value)
    return value & 0xFFFFFFFF


def verify_app_zip(zip_path: str) -> None:
    """В app.zip обязаны быть LGPLv3/GPLv3 и уведомления.

    Спека падает без LICENSES/, но проверять надо фактический архив: так
    исключён вариант «каталог есть, а в payload не попал».
    """
    with zipfile.ZipFile(zip_path) as zf:
        names = [name.replace("\\", "/") for name in zf.namelist()]
    needed = ("LICENSES/LGPL-3.0.txt", "LICENSES/GPL-3.0.txt",
              "LICENSES/THIRD_PARTY_NOTICES.md")
    missing = [need for need in needed
               if not any(name.endswith(need) for name in names)]
    if missing:
        raise SystemExit("в app.zip нет лицензионных файлов: "
                         + ", ".join(missing))
    log("app.zip: LGPLv3, GPLv3 и уведомления на месте")


def staging_dir() -> str:
    """Единственный временный слот сборки — без дат и номеров версий."""
    return os.path.join(build_retention.KITS,
                        build_retention.STAGING_NAME)


def reset_staging(path: str) -> None:
    """Очистить прошлую staging-сборку: новая заменяет её, не копится."""
    path = os.path.abspath(path)
    expected = os.path.abspath(staging_dir())
    if path != expected:
        raise SystemExit(f"чистить можно только staging: {path}")
    if os.path.isdir(path):
        shutil.rmtree(path)
    os.makedirs(path, exist_ok=True)


def _path_contains(parent: str, child: str) -> bool:
    """Безопасная проверка «child внутри parent».

    `os.path.commonpath` бросает ValueError, если пути лежат на разных
    дисках Windows. В этом случае child не может находиться внутри parent,
    поэтому возвращаем False, а не превращаем корректный внешний путь в
    ошибку (и не пропускаем запрещённый путь через исключение).
    """
    try:
        return os.path.commonpath([child, parent]) == parent
    except ValueError:
        return False


def validate_ephemeral(path: str) -> str:
    """Тестовый режим: только системный temp, никогда не репозиторий."""
    real = os.path.realpath(os.path.abspath(path))
    temp = os.path.realpath(tempfile.gettempdir())
    repo = os.path.realpath(REPO)
    # realpath/abspath уже разрешают относительные пути и символьные ссылки,
    # поэтому обход через `..` или symlink будет виден здесь как реальный путь.
    inside_temp = _path_contains(temp, real)
    inside_repo = _path_contains(repo, real)
    if not inside_temp or inside_repo:
        raise SystemExit(
            "--ephemeral разрешён только внутри системного temp и не в "
            f"репозитории: {path}")
    return real


def copy_tester_docs(out_dir: str) -> None:
    """Положить Quick Start, чек-лист и форму отчёта рядом с установщиком."""
    for source, target in TESTER_DOCS:
        path = os.path.join(APP, source)
        if not os.path.isfile(path):
            raise SystemExit(f"нет документа тестера: {source}")
        shutil.copy2(path, os.path.join(out_dir, target))
        log(f"документ: {target}")


def write_kit_checksums(out_dir: str, manifest: dict) -> str:
    """SHA-256 всех файлов комплекта (кроме самого списка) + версия."""
    path = os.path.join(out_dir, "SHA256SUMS.txt")
    lines = []
    for base, dirs, files in os.walk(out_dir):
        dirs[:] = [d for d in dirs if d not in ("__pycache__",)]
        for name in sorted(files):
            full = os.path.join(base, name)
            if full == path:
                continue
            rel = os.path.relpath(full, out_dir).replace(os.sep, "/")
            lines.append(f"{sha256(full)}  {rel}")
    # newline="\n": иначе Windows превращает список в CRLF, и
    # `sha256sum -c SHA256SUMS.txt` не находит файлы (\r в имени).
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(f"# Auraloom {manifest.get('version', '')} "
                 f"({manifest.get('built', '')})\n")
        fh.write("\n".join(sorted(lines)) + "\n")
    log(f"checksums: {path} ({len(lines)} файлов)")
    return path


def verify_engine_zip(zip_path: str, engine_dir: str,
                      expected_sha: str = "",
                      expected_sig: str = "") -> tuple[int, int]:
    """Сверить engine.zip с живым каталогом движка пофайлово.

    Не доверяем имени, размеру и дате: сверяем путь, размер и CRC32 каждого
    файла из архива с файлом на диске, а также SHA-256 самого архива и
    подпись движка с манифестом предыдущего комплекта. Лишний файл на диске
    (или отсутствующий в архиве) — тоже расхождение.
    """
    if not os.path.isdir(engine_dir):
        raise SystemExit(f"нет движка: {engine_dir}")
    if expected_sha:
        digest = sha256(zip_path)
        if digest != expected_sha:
            raise SystemExit("engine.zip не совпадает с манифестом: "
                             f"{digest} != {expected_sha}")
    if expected_sig:
        sig = engine_signature(engine_dir)
        if sig != expected_sig:
            raise SystemExit(
                f"движок в бандле не идентичен манифесту: "
                f"{sig} != {expected_sig}")
    problems: list[str] = []
    seen: set[str] = set()
    seen_rel: set[str] = set()
    total = 0
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if not name.startswith("engine/"):
                problems.append(f"посторонний путь: {name}")
                continue
            rel = name[len("engine/"):]
            if not rel or rel.startswith("/") or ".." in rel.split("/"):
                problems.append(f"небезопасный путь: {name}")
                continue
            excluded = packaging_rules.engine_skip_reason(rel, engine_dir)
            if excluded:
                # Архив, собранный старыми правилами (весь site-packages,
                # тестовые данные, __pycache__), не переиспользуем.
                problems.append(f"engine.zip собран по старым правилам: "
                                f"{rel} ({excluded})")
                continue
            path = os.path.join(engine_dir, *rel.split("/"))
            if not os.path.isfile(path):
                problems.append(f"в движке нет файла: {rel}")
            elif os.path.getsize(path) != info.file_size:
                problems.append(f"другой размер: {rel}")
            elif crc32_file(path) != info.CRC:
                problems.append(f"другое содержимое: {rel}")
            else:
                seen.add(os.path.normcase(os.path.realpath(path)))
                seen_rel.add(rel)
                total += info.file_size
            if len(problems) >= 6:
                break
    if not problems:
        # Сверяем не со всем каталогом, а с ожидаемым составом по правилам
        # упаковки: тестовые данные остаются на диске, но в архив не идут.
        expected = {rel for _src, rel in
                    packaging_rules.iter_engine_files(engine_dir)}
        if expected != seen_rel:
            extra = sorted(seen_rel - expected)[:3]
            absent = sorted(expected - seen_rel)[:3]
            problems.append(
                f"состав архива не совпадает с правилами: "
                f"в архиве {len(seen_rel)}, ожидается {len(expected)}; "
                f"лишние {extra}; нет {absent}")
    if problems:
        raise SystemExit("движок не идентичен архиву:\n  "
                         + "\n  ".join(problems))
    log(f"движок сверен пофайлово: {len(seen)} файлов, "
        f"{total / 1024 ** 3:.2f} ГБ, CRC32 совпал")
    return total, len(seen)


def _source_engine(source: str) -> tuple[str, str]:
    """Путь к engine.zip и manifest.json из предыдущего комплекта."""
    if os.path.isfile(source) and source.lower().endswith(".zip"):
        return source, os.path.join(os.path.dirname(source), "manifest.json")
    for payload in (os.path.join(source, "payload"), source):
        candidate = os.path.join(payload, "engine.zip")
        if os.path.isfile(candidate):
            return candidate, os.path.join(payload, "manifest.json")
    raise SystemExit(f"в {source} нет payload/engine.zip")


def reuse_engine(bundle: str, out_dir: str, source: str) -> dict:
    """Переиспользовать проверенный engine.zip предыдущего комплекта."""
    src_zip, src_manifest = _source_engine(source)
    if not os.path.isfile(src_manifest):
        raise SystemExit(f"нет манифеста предыдущего комплекта: {src_manifest}")
    try:
        with open(src_manifest, encoding="utf-8") as fh:
            meta = json.load(fh).get("engine") or {}
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"манифест комплекта не читается: {exc}") from exc
    engine = os.path.realpath(os.path.join(bundle, "engine"))
    log(f"переиспользование движка из {src_zip}")
    unpacked, _count = verify_engine_zip(
        src_zip, engine, meta.get("sha256", ""), meta.get("sig", ""))
    target = os.path.join(out_dir, "payload", "engine.zip")
    log("payload/engine.zip (копия проверенного архива)")
    digest = hashlib.sha256()
    with open(src_zip, "rb") as src, open(target, "wb") as dst:
        for chunk in iter(lambda: src.read(4 * 1024 * 1024), b""):
            dst.write(chunk)
            digest.update(chunk)
    got = digest.hexdigest()
    if got != meta.get("sha256"):
        os.remove(target)
        raise SystemExit(f"копия engine.zip повреждена: {got}")
    log(f"  {os.path.getsize(target) / 1024 ** 3:.2f} ГБ, SHA-256 совпал")
    return {"name": "engine.zip", "size": os.path.getsize(target),
            "sha256": got, "sig": engine_signature(engine),
            "unpacked": unpacked}


def commercial_gate(target: str) -> None:
    """Обязательный Commercial Gate комплекта: профиль и всё содержимое.

    Проверяются payload/app.zip, payload/engine.zip, Auraloom-Setup.exe и
    документы после фактической упаковки. Ненулевой код гейта останавливает
    сборку до ротации: CURRENT/PREVIOUS не трогаются.
    """
    log("Commercial Gate: профиль, app.zip, engine.zip, Setup.exe")
    code = subprocess.call(
        [sys.executable, "tools/ci_release_gate.py", "--commercial",
         "--bundle", target], cwd=APP)
    if code != 0:
        raise SystemExit(
            f"Commercial Gate завершился с кодом {code}: "
            "коммерческий комплект не собран")


def build_payload(bundle: str, out_dir: str, version: str,
                  reuse_from: str = "", edition: str = "Test") -> dict:
    payload_dir = os.path.join(out_dir, "payload")
    os.makedirs(payload_dir, exist_ok=True)
    app_zip = os.path.join(payload_dir, "app.zip")
    engine_zip = os.path.join(payload_dir, "engine.zip")

    commercial = str(edition).strip().lower() == "commercial"
    log("payload/app.zip")
    skip_if = packaging_rules.commercial_excluded if commercial else None
    files, unpacked_app = zip_tree(
        app_zip, bundle, "app",
        # engine в бандле — junction на архив: его кладём отдельным архивом
        skip_dirs=("__pycache__", "logs", "engine"),
        skip_ext=(".log",),
        skip_if=skip_if)
    log(f"  {files} файлов, {unpacked_app / 1024 ** 2:.0f} МБ")
    verify_app_zip(app_zip)
    exe = os.path.join(bundle, "Auraloom.exe")
    exe_sha = sha256(exe)

    engine = os.path.realpath(os.path.join(bundle, "engine"))
    if not os.path.isfile(os.path.join(engine, "python", "python.exe")):
        raise SystemExit(f"нет движка: {engine}")
    if reuse_from:
        engine_meta = reuse_engine(bundle, out_dir, reuse_from)
    else:
        log("payload/engine.zip (состав по tools/packaging_rules.py)")
        entries = list(packaging_rules.iter_engine_files(engine))
        missing = packaging_rules.check_engine_required(
            [rel for _src, rel in entries])
        if missing:
            raise SystemExit("в engine.zip не хватает обязательных файлов: "
                             + ", ".join(missing))
        files, unpacked_engine = zip_tree(
            engine_zip, engine, "engine", entries=entries)
        log(f"  {files} файлов, {unpacked_engine / 1024 ** 3:.2f} ГБ")
        engine_meta = {"name": "engine.zip",
                       "size": os.path.getsize(engine_zip),
                       "sha256": sha256(engine_zip),
                       "sig": engine_signature(engine),
                       "unpacked": unpacked_engine}

    manifest = {
        "product": "Auraloom",
        "version": version,
        "edition": edition,
        "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "app": {"name": "app.zip", "size": os.path.getsize(app_zip),
                "sha256": sha256(app_zip), "exe_sha256": exe_sha,
                "unpacked": unpacked_app},
        "engine": engine_meta,
        "required_space": int((unpacked_app + engine_meta["unpacked"]) * 1.02),
    }
    with open(os.path.join(payload_dir, "manifest.json"), "w",
              encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(payload_dir, "checksums.sha256"), "w",
              encoding="utf-8") as fh:
        fh.write(f"{manifest['app']['sha256']}  app.zip\n")
        fh.write(f"{manifest['engine']['sha256']}  engine.zip\n")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--bundle", default=os.path.join(
        REPO, "03-ТЕСТОВЫЙ-EXE", "Auraloom"))
    parser.add_argument("--skip-setup", action="store_true")
    parser.add_argument("--skip-payload", action="store_true")
    parser.add_argument("--reuse-engine", default="", metavar="KIT",
                        help="переиспользовать engine.zip предыдущего "
                             "комплекта после пофайловой сверки с бандлом")
    parser.add_argument(
        "--edition", choices=("test", "commercial"), default="test",
        help="test — обычный комплект; commercial — обязательный Commercial "
             "Release Gate по готовому payload")
    parser.add_argument("--no-docs", action="store_true",
                        help="не копировать документы тестера (коммерческий "
                             "комплект: Commercial Gate всё равно обязателен)")
    parser.add_argument("--ephemeral", default="", metavar="DIR",
                        help="тестовый режим: собрать в каталог внутри "
                             "системного temp и НЕ ротировать; постоянных "
                             "артефактов в репозитории не создаёт")
    parser.add_argument("--force", action="store_true",
                        help="ротировать даже замороженный CURRENT")
    args = parser.parse_args(argv)
    build_env.start_log(build_env.build_root("logs"), "build-kit")
    # "--no-docs" — документированный путь внутренней коммерческой сборки,
    # поэтому он обязан пройти Commercial Gate, а не обходить его.
    commercial = args.edition == "commercial" or args.no_docs
    bundle = os.path.abspath(args.bundle)
    if not os.path.isfile(os.path.join(bundle, "Auraloom.exe")):
        raise SystemExit(f"нет бандла: {bundle}")
    ephemeral = validate_ephemeral(args.ephemeral) if args.ephemeral else ""
    if ephemeral:
        out_dir = ephemeral
        os.makedirs(out_dir, exist_ok=True)
        log(f"тестовый режим: {out_dir} (без ротации)")
    else:
        out_dir = staging_dir()
        reset_staging(out_dir)
        log(f"staging: {out_dir}")
    version = version_of(bundle)
    if not args.skip_setup:
        setup = build_setup(out_dir)
        log(f"Setup.exe: {setup} ({os.path.getsize(setup):,} Б)")
        uninstall = build_uninstaller(out_dir)
        log(f"Uninstall.exe: {uninstall} "
            f"({os.path.getsize(uninstall):,} Б)")
    if not args.skip_payload:
        manifest = build_payload(
            bundle, out_dir, version, args.reuse_engine,
            "Commercial" if commercial else "Test")
        log(f"manifest: {manifest['version']}, "
            f"required {manifest['required_space'] / 1024 ** 3:.1f} ГБ")
        if not args.no_docs:
            copy_tester_docs(out_dir)
        write_kit_checksums(out_dir, manifest)
        if commercial:
            commercial_gate(out_dir)
    if not ephemeral:
        try:
            build_retention.rotate_kit(build_retention.KITS, out_dir,
                                       force=args.force)
        except build_retention.RetentionError as exc:
            log(f"ротация не выполнена: {exc}")
            return 1
        log("RESULT: комплект "
            + os.path.join(build_retention.KITS,
                           build_retention.CURRENT_NAME))
    else:
        log(f"RESULT: {out_dir}")
    log("готово")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

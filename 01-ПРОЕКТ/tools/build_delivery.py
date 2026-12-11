"""Одна проверенная поставка с уникальным именем на диске сборок.

    python tools/build_delivery.py --source "B:\\...\\Auraloom-ONEDIR" \
        --version 2026.12.10-rc5.13 --commit 479c944

Раскладка (ровно один архив, без копий):

    <build-root>/deliveries/<уникальное имя>/
        <имя>.zip          единственный архив поставки
        MANIFEST.json      манифест содержимого (файлы и размеры)
        SHA256SUMS.txt     SHA-256 архива и манифеста
        build.log          полный журнал

Архив пишется во временный ``.zip.tmp``, проверяется (testzip + SHA-256)
и только потом переименовывается: недоделанная поставка не выглядит готовой.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import zipfile

try:  # запуск и как tools/build_delivery.py, и как tools.build_delivery
    from tools import build_env
except ImportError:  # pragma: no cover
    import build_env


class DeliveryError(RuntimeError):
    """Поставка не собрана; временные файлы убраны, готовых копий нет."""


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def delivery_name(version: str, commit: str, stamp: str = "") -> str:
    """Уникальное имя: версия + короткий коммит + метка времени."""
    stamp = stamp or time.strftime("%Y%m%d-%H%M%S")
    safe = "".join(c if c.isalnum() or c in ".-_" else "-" for c in version)
    safe = safe.strip("-") or "dev"
    return f"Auraloom-{safe}-{(commit or 'unknown')[:7]}-{stamp}"


def unique_delivery_dir(root: str, name: str) -> str:
    """Создать новую папку поставки; совпадение имени не перезаписывает."""
    os.makedirs(root, exist_ok=True)
    path = os.path.join(root, name)
    index = 1
    while os.path.exists(path):
        path = os.path.join(root, f"{name}-{index}")
        index += 1
    os.makedirs(path)
    return path


def check_onedir(bundle: str) -> str:
    """ONEDIR полон: exe, непустой _internal и движок (если подключён)."""
    bundle = os.path.abspath(bundle)
    if not os.path.isdir(bundle):
        raise DeliveryError(f"нет каталога: {bundle}")
    exe = os.path.join(bundle, "Auraloom.exe")
    if not os.path.isfile(exe):
        raise DeliveryError(f"в ONEDIR нет Auraloom.exe: {bundle}")
    internal = os.path.join(bundle, "_internal")
    if not os.path.isdir(internal) or not os.listdir(internal):
        raise DeliveryError(f"в ONEDIR пустой _internal: {bundle}")
    engine = os.path.join(bundle, "engine")
    if os.path.isdir(engine):
        py = os.path.join(engine, "python", "python.exe")
        if not os.path.isfile(py):
            raise DeliveryError(f"в ONEDIR нет engine/python/python.exe: {bundle}")
    return exe


def _is_link_dir(path: str) -> bool:
    """Симлинк или junction (engine в бандле — junction на архив)."""
    return os.path.islink(path) or (
        hasattr(os.path, "isjunction") and os.path.isjunction(path))


def tree_files(root: str):
    """Отсортированный список (относительный путь, размер) без junction-каталогов."""
    entries = []
    root = os.path.abspath(root)
    for base, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs
                         if not _is_link_dir(os.path.join(base, d)))
        for name in sorted(files):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            entries.append((rel, os.path.getsize(path)))
    return entries


def write_zip(source: str, archive: str) -> tuple[int, int]:
    """Единственный архив (ZIP64, без сжатия) во временный .tmp."""
    tmp = archive + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    count = total = 0
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED,
                             allowZip64=True) as zf:
            for base, dirs, files in os.walk(source):
                dirs[:] = sorted(d for d in dirs
                                 if not _is_link_dir(os.path.join(base, d)))
                for name in sorted(files):
                    path = os.path.join(base, name)
                    rel = os.path.relpath(path, source).replace(os.sep, "/")
                    zf.write(path, rel)
                    count += 1
                    total += os.path.getsize(path)
        with zipfile.ZipFile(tmp) as zf:
            bad = zf.testzip()
            if bad:
                raise DeliveryError(f"повреждённый файл в архиве: {bad}")
        os.replace(tmp, archive)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise
    return count, total


def write_manifest(path: str, *, source: str, version: str, commit: str,
                   archive: str, archive_sha: str, files, total: int) -> dict:
    manifest = {
        "product": "Auraloom",
        "version": version,
        "commit": commit,
        "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "source": os.path.abspath(source),
        "archive": {"name": os.path.basename(archive),
                    "size": os.path.getsize(archive),
                    "sha256": archive_sha},
        "files": len(files),
        "bytes": total,
        "contents": [{"path": rel, "size": size} for rel, size in files],
    }
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(manifest, fh, ensure_ascii=False, indent=2)
    return manifest


def write_sha256sums(path: str, entries) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for digest, name in entries:
            fh.write(f"{digest}  {name}\n")


def _cleanup_staging(source: str, root: str) -> None:
    """Удалить staging-каталог только внутри корня сборки и не источник."""
    src = os.path.realpath(source)
    real_root = os.path.realpath(root)
    if src == real_root or os.path.commonpath([src, real_root]) != real_root:
        raise DeliveryError(f"cleanup вне корня сборки: {source}")
    shutil.rmtree(src)


def build_delivery(source: str, root: str = "", version: str = "dev",
                   commit: str = "unknown", stamp: str = "",
                   cleanup: bool = False) -> dict:
    """Собрать поставку и вернуть точные пути результата."""
    source = os.path.abspath(source)
    if not os.path.isdir(source):
        raise DeliveryError(f"нет источника: {source}")
    root = os.path.abspath(root or build_env.build_root("deliveries"))
    check_onedir(source)  # проверяем до создания папки и архива
    name = delivery_name(version, commit, stamp)
    delivery = unique_delivery_dir(root, name)
    log_path = os.path.join(delivery, "build.log")
    log_handle = open(log_path, "w", encoding="utf-8", buffering=1)
    old_stdout = sys.stdout
    sys.stdout = build_env.Tee(old_stdout, log_handle)
    try:
        print(f"[delivery] каталог: {delivery}", flush=True)
        print(f"[delivery] источник: {source}", flush=True)
        files = tree_files(source)
        archive = os.path.join(delivery, name + ".zip")
        count, total = write_zip(source, archive)
        archive_sha = sha256(archive)
        manifest_path = os.path.join(delivery, "MANIFEST.json")
        write_manifest(manifest_path, source=source, version=version,
                       commit=commit, archive=archive,
                       archive_sha=archive_sha, files=files, total=total)
        sums_path = os.path.join(delivery, "SHA256SUMS.txt")
        write_sha256sums(sums_path, [
            (archive_sha, os.path.basename(archive)),
            (sha256(manifest_path), os.path.basename(manifest_path)),
        ])
        print(f"[delivery] архив: {archive} "
              f"({os.path.getsize(archive):,} Б, {count} файлов, "
              f"{total / 1024 ** 3:.2f} ГБ)", flush=True)
        print(f"[delivery] SHA-256: {archive_sha}", flush=True)
        print(f"[delivery] манифест: {manifest_path}", flush=True)
        print(f"[delivery] контрольные суммы: {sums_path}", flush=True)
        print(f"[delivery] журнал: {log_path}", flush=True)
        result = {"delivery": delivery, "archive": archive,
                  "sha256": archive_sha, "manifest": manifest_path,
                  "sums": sums_path, "log": log_path, "files": count,
                  "bytes": total}
    finally:
        sys.stdout = old_stdout
        log_handle.close()
    if cleanup:
        _cleanup_staging(source, root)
        print(f"[delivery] staging удалён: {source}", flush=True)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Поставка Auraloom")
    parser.add_argument("--source", required=True,
                        help="каталог ONEDIR/комплекта для поставки")
    parser.add_argument("--root", default="",
                        help="корень поставок (по умолчанию B:...\\deliveries)")
    parser.add_argument("--version", default="dev")
    parser.add_argument("--commit", default="unknown")
    parser.add_argument("--stamp", default="", help="метка времени для имени")
    parser.add_argument("--cleanup", action="store_true",
                        help="удалить источник после успешной проверки "
                             "(только внутри корня сборки)")
    args = parser.parse_args(argv)
    try:
        result = build_delivery(args.source, args.root, args.version,
                                args.commit, args.stamp, args.cleanup)
    except DeliveryError as exc:
        print(f"[delivery] FAIL: {exc}", flush=True)
        return 1
    print(f"[delivery] RESULT: {result['archive']}", flush=True)
    print(f"[delivery] RESULT SHA-256: {result['sha256']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

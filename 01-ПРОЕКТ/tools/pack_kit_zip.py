"""Один ZIP-комплект для передачи тестеру.

Комплект уже состоит из сжатых `app.zip`/`engine.zip`, поэтому внешний архив
пишется без повторного сжатия (ZIP_STORED) и с ZIP64: размер больше 4 ГБ.
Внутри — одна папка с тем же составом, что и каталог комплекта.

    python tools/pack_kit_zip.py \
        --source ../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-Current \
        --out ../Auraloom-Test-2026.12.03-RC4.1.zip \
        --name Auraloom-Test-2026.12.03-RC4.1
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import zipfile

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKIP_DIRS = {"__pycache__", "logs", "build", ".staging", ".backup"}
SKIP_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}


def log(message: str) -> None:
    print(f"[zip] {message}", flush=True)


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect(source: str) -> list[tuple[str, str]]:
    items = []
    for base, dirs, files in os.walk(source):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for name in sorted(files):
            if name in SKIP_FILES or name.endswith((".log", ".tmp")):
                continue
            full = os.path.join(base, name)
            rel = os.path.relpath(full, source)
            items.append((full, rel.replace(os.sep, "/")))
    return items


def pack_kit(source: str, out: str, name: str = "") -> dict:
    """Упаковать каталог комплекта в один ZIP64 без сжатия."""
    source = os.path.abspath(source)
    out = os.path.abspath(out)
    if not os.path.isdir(source):
        raise SystemExit(f"нет каталога комплекта: {source}")
    if not os.path.isfile(os.path.join(source, "payload", "manifest.json")):
        raise SystemExit(f"в {source} нет payload/manifest.json — это не комплект")
    folder = name or os.path.basename(source)
    items = collect(source)
    if not items:
        raise SystemExit(f"в {source} нет файлов")
    tmp = out + ".tmp"
    if os.path.exists(tmp):
        os.remove(tmp)
    log(f"упаковка {len(items)} файлов -> {out}")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED,
                         allowZip64=True) as zf:
        for full, rel in items:
            zf.write(full, arcname=f"{folder}/{rel}")
    with zipfile.ZipFile(tmp) as zf:
        bad = zf.testzip()
        count = len(zf.namelist())
        if zf.comment or bad:
            os.remove(tmp)
            raise SystemExit(f"архив повреждён: {bad}")
    if count != len(items):
        os.remove(tmp)
        raise SystemExit(f"в архиве {count} записей, ожидалось {len(items)}")
    digest = sha256_file(tmp)
    os.replace(tmp, out)
    size = os.path.getsize(out)
    log(f"готово: {out} ({size:,} Б), SHA-256 {digest}")
    log(f"внутри: {folder}/, записей: {count}")
    return {"path": out, "size": size, "sha256": digest, "files": count,
            "folder": folder}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, help="каталог комплекта")
    parser.add_argument("--out", required=True, help="итоговый ZIP")
    parser.add_argument("--name", default="",
                        help="имя папки внутри архива (по умолчанию имя каталога)")
    args = parser.parse_args(argv)
    info = pack_kit(args.source, args.out, args.name)
    print(f"{info['sha256']}  {os.path.basename(info['path'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Payload-пакет: манифест, checksum и проверка целостности.

Формат комплекта (рядом с Auraloom-Setup.exe):

    payload/manifest.json
    payload/app.zip          — приложение (Auraloom.exe + _internal)
    payload/engine.zip       — движок (python + site-packages)
    payload/checksums.sha256 — SHA-256 zip-файлов
"""

from __future__ import annotations

import hashlib
import json
import os
import zipfile

MANIFEST = "manifest.json"
APP_ZIP = "app.zip"
ENGINE_ZIP = "engine.zip"
SUMS = "checksums.sha256"


class PayloadError(RuntimeError):
    pass


def sha256_file(path: str, block: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def payload_dir(setup_dir: str) -> str:
    """Каталог payload: рядом Setup.exe или в подкаталоге payload/."""
    direct = setup_dir
    if os.path.isfile(os.path.join(direct, MANIFEST)):
        return direct
    nested = os.path.join(setup_dir, "payload")
    if os.path.isfile(os.path.join(nested, MANIFEST)):
        return nested
    raise PayloadError(
        "рядом с установщиком нет payload/manifest.json — "
        "комплект неполный")


def load_manifest(folder: str) -> dict:
    path = os.path.join(folder, MANIFEST)
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as exc:  # noqa: BLE001
        raise PayloadError(f"manifest.json повреждён: {exc}") from exc
    if data.get("product") != "Auraloom":
        raise PayloadError("manifest.json относится к другому продукту")
    for key in ("version", "app", "engine"):
        if key not in data:
            raise PayloadError(f"в manifest.json нет поля {key}")
    return data


def read_sums(folder: str) -> dict[str, str]:
    path = os.path.join(folder, SUMS)
    if not os.path.isfile(path):
        return {}
    result = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            parts = line.split()
            if len(parts) == 2:
                result[parts[1].lstrip("*")] = parts[0]
    return result


def verify_payload(folder: str, manifest: dict | None = None,
                   check_engine: bool = True) -> dict:
    """Проверить manifest и SHA-256 архивов. Возвращает manifest."""
    manifest = manifest or load_manifest(folder)
    sums = read_sums(folder)
    wanted = {APP_ZIP: manifest["app"].get("sha256", "")}
    if check_engine:
        wanted[ENGINE_ZIP] = manifest["engine"].get("sha256", "")
    if not all(wanted.values()):
        raise PayloadError("в manifest.json нет SHA-256 архивов")
    for name, digest in wanted.items():
        if name in sums and sums[name] != digest:
            raise PayloadError(
                f"checksums.sha256 не совпадает с manifest для {name}")
        path = os.path.join(folder, name)
        if not os.path.isfile(path):
            raise PayloadError(f"в комплекте нет {name}")
        got = sha256_file(path)
        if got != digest:
            raise PayloadError(
                f"{name}: SHA-256 не совпадает (повреждённый пакет)")
        try:
            with zipfile.ZipFile(path) as zf:
                bad = zf.testzip()
        except Exception as exc:  # noqa: BLE001
            raise PayloadError(f"{name} не читается: {exc}") from exc
        if bad:
            raise PayloadError(f"{name}: повреждён файл {bad}")
    manifest["required_space"] = int(manifest.get("required_space") or 0)
    return manifest


def zip_names(path: str) -> list[str]:
    with zipfile.ZipFile(path) as zf:
        return zf.namelist()

"""Собрать комплект для тестера: GUI Setup + payload + manifest + SHA.

    python tools/build_kit.py --bundle "../03-ТЕСТОВЫЙ-EXE/Auraloom" \
        --out "../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-RC3"

Комплект не является одним огромным PE: Setup.exe — обычное x64 приложение,
рядом лежат payload/app.zip и payload/engine.zip с манифестом и checksums.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(APP)


def log(message: str) -> None:
    print(f"[kit] {message}", flush=True)


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def version_of(bundle: str) -> str:
    for name in ("branding.py", "_internal/branding.py"):
        path = os.path.join(bundle, name)
        if os.path.isfile(path):
            try:
                text = open(path, encoding="utf-8", errors="replace").read()
                for line in text.splitlines():
                    if line.strip().startswith("VERSION"):
                        return line.split("=", 1)[1].strip().strip("\"'")
            except Exception:  # noqa: BLE001
                pass
    return "2026.11.30-rc3"


def engine_signature(engine: str) -> str:
    h = hashlib.sha256()
    for rel in ("python/python.exe", "Lib/site-packages/torch/version.py"):
        path = os.path.join(engine, rel)
        if os.path.isfile(path):
            h.update(rel.encode())
            h.update(sha256(path).encode())
    return h.hexdigest()[:32]


def build_setup(out_dir: str) -> str:
    work = os.path.join(APP, "build", "setup")
    dist = os.path.join(APP, "build", "setup_dist")
    for path in (work, dist):
        if os.path.isdir(path):
            shutil.rmtree(path)
    entry = os.path.join(APP, "tools", "installer", "main.py")
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--onefile", "--windowed", "--name", "Auraloom-Setup",
           "--paths", os.path.join(APP, "tools", "installer"),
           "--distpath", dist, "--workpath", work,
           "--specpath", work, entry]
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


def zip_tree(zip_path: str, root: str, arc_prefix: str,
             skip_dirs=(), skip_ext=()) -> tuple[int, int]:
    """Упаковать каталог без сжатия (ZIP64), вернуть (файлов, байт)."""
    count = 0
    size = 0
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_STORED,
                         allowZip64=True) as zf:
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
                src = os.path.join(base, name)
                arc = arc_dir + "/" + name
                zf.write(src, arc)
                count += 1
                size += os.path.getsize(src)
    return count, size


def build_payload(bundle: str, out_dir: str, version: str) -> dict:
    payload_dir = os.path.join(out_dir, "payload")
    os.makedirs(payload_dir, exist_ok=True)
    app_zip = os.path.join(payload_dir, "app.zip")
    engine_zip = os.path.join(payload_dir, "engine.zip")

    log("payload/app.zip")
    files, unpacked_app = zip_tree(
        app_zip, bundle, "app",
        # engine в бандле — junction на архив: его кладём отдельным архивом
        skip_dirs=("__pycache__", "logs", "engine"),
        skip_ext=(".log",))
    log(f"  {files} файлов, {unpacked_app / 1024 ** 2:.0f} МБ")
    exe = os.path.join(bundle, "Auraloom.exe")
    exe_sha = sha256(exe)

    engine = os.path.realpath(os.path.join(bundle, "engine"))
    if not os.path.isfile(os.path.join(engine, "python", "python.exe")):
        raise SystemExit(f"нет движка: {engine}")
    log("payload/engine.zip (56k файлов, самый долгий шаг)")
    files, unpacked_engine = zip_tree(engine_zip, engine, "engine")
    log(f"  {files} файлов, {unpacked_engine / 1024 ** 3:.2f} ГБ")

    manifest = {
        "product": "Auraloom",
        "version": version,
        "edition": "Beta",
        "built": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "app": {"name": "app.zip", "size": os.path.getsize(app_zip),
                "sha256": sha256(app_zip), "exe_sha256": exe_sha,
                "unpacked": unpacked_app},
        "engine": {"name": "engine.zip",
                   "size": os.path.getsize(engine_zip),
                   "sha256": sha256(engine_zip),
                   "sig": engine_signature(engine),
                   "unpacked": unpacked_engine},
        "required_space": int((unpacked_app + unpacked_engine) * 1.02),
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
    parser.add_argument("--out", default=os.path.join(
        REPO, "05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ", "Auraloom-RC3"))
    parser.add_argument("--skip-setup", action="store_true")
    parser.add_argument("--skip-payload", action="store_true")
    args = parser.parse_args(argv)
    bundle = os.path.abspath(args.bundle)
    out_dir = os.path.abspath(args.out)
    if not os.path.isfile(os.path.join(bundle, "Auraloom.exe")):
        raise SystemExit(f"нет бандла: {bundle}")
    version = version_of(bundle)
    os.makedirs(out_dir, exist_ok=True)
    if not args.skip_setup:
        setup = build_setup(out_dir)
        log(f"Setup.exe: {setup} ({os.path.getsize(setup):,} Б)")
    if not args.skip_payload:
        manifest = build_payload(bundle, out_dir, version)
        log(f"manifest: {manifest['version']}, "
            f"required {manifest['required_space'] / 1024 ** 3:.1f} ГБ")
    log("готово")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

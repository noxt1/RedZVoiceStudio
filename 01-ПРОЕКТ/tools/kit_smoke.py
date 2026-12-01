"""Реальная проверка собранного комплекта: clean install → update → uninstall.

Запускает Auraloom-Setup.exe в тихом режиме во временных папках, с
изолированным LOCALAPPDATA, поэтому пользовательские данные не затрагиваются.

    python tools/kit_smoke.py --kit "../05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ/Auraloom-RC3"
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile


def run(cmd, cwd, env) -> tuple[int, str]:
    done = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace",
                          timeout=1800)
    return done.returncode, (done.stdout or "") + (done.stderr or "")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", default=os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "..", "05-КОМПЛЕКТ-ДЛЯ-ТЕСТЕРОВ", "Auraloom-RC3"))
    parser.add_argument("--target", default="")
    args = parser.parse_args(argv)
    kit = os.path.abspath(args.kit)
    setup = os.path.join(kit, "Auraloom-Setup.exe")
    manifest = json.load(open(os.path.join(kit, "payload", "manifest.json"),
                              encoding="utf-8"))
    base = tempfile.mkdtemp(prefix="auraloom_kit_")
    target = args.target or os.path.join(base, "Установка Auraloom")
    env = dict(os.environ)
    env["LOCALAPPDATA"] = os.path.join(base, "local")
    env["APPDATA"] = os.path.join(base, "roaming")
    failures = []

    def check(name, ok, detail=""):
        print(("PASS " if ok else "FAIL ") + name + (": " + detail
                                                     if detail and not ok else ""))
        if not ok:
            failures.append(name)

    code, out = run([setup, "--check"], kit, env)
    check("check payload", code == 0, out.strip()[-300:])

    code, out = run([setup, "--silent", "--target", target,
                     "--no-shortcuts"], kit, env)
    check("clean install", code == 0, out.strip()[-500:])
    exe = os.path.join(target, "app", "Auraloom.exe")
    check("installed exe", os.path.isfile(exe))
    if os.path.isfile(exe):
        import hashlib
        got = hashlib.sha256(open(exe, "rb").read()).hexdigest()
        check("installed exe sha", got == manifest["app"]["exe_sha256"])
    check("engine present", os.path.isfile(
        os.path.join(target, "engine", "python", "python.exe")))

    data = os.path.join(env["LOCALAPPDATA"], "Auraloom", "workspace")
    os.makedirs(data, exist_ok=True)
    marker = os.path.join(data, "profile.json")
    with open(marker, "w", encoding="utf-8") as fh:
        fh.write('{"voice": "keep"}')

    code, out = run([setup, "--silent", "--target", target, "--update",
                     "--no-shortcuts"], kit, env)
    check("update", code == 0, out.strip()[-500:])
    check("user data kept after update", os.path.isfile(marker))
    info = json.load(open(os.path.join(target, "install.json"),
                          encoding="utf-8"))
    check("version after update", info.get("version") == manifest["version"])

    code, out = run([setup, "--silent", "--target", target, "--uninstall"],
                    kit, env)
    check("uninstall", code == 0, out.strip()[-500:])
    check("app removed", not os.path.exists(os.path.join(target, "app")))
    check("user data kept by default", os.path.isfile(marker))

    code, out = run([setup, "--silent", "--target", target, "--uninstall",
                     "--purge-data"], kit, env)
    check("uninstall with purge", code == 0, out.strip()[-500:])
    check("user data purged on explicit choice", not os.path.exists(marker))

    # повреждённый пакет
    sums = os.path.join(kit, "payload", "checksums.sha256")
    backup = sums + ".bak"
    shutil.copy2(sums, backup)
    try:
        with open(sums, "w", encoding="utf-8") as fh:
            fh.write("0" * 64 + "  app.zip\n")
        code, out = run([setup, "--check"], kit, env)
        check("corrupted payload rejected", code != 0)
    finally:
        shutil.move(backup, sums)

    # Setup без payload рядом с собой (не в каталоге комплекта)
    solo = os.path.join(base, "solo")
    os.makedirs(solo, exist_ok=True)
    solo_setup = os.path.join(solo, "Auraloom-Setup.exe")
    shutil.copy2(setup, solo_setup)
    code, out = run([solo_setup, "--check"], solo, env)
    check("missing payload reported", code != 0, out[-200:])

    print(f"kit: {kit}")
    print(f"target: {target}")
    if failures:
        print("FAILURES:", ", ".join(failures))
        return 1
    print("KIT SMOKE: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

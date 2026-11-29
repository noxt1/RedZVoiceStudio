"""Группы тестов Auraloom: core / ui / models / all.

Зачем: один `unittest discover` требует сразу PySide6, torch и веса, а на
CI ни того, ни другого нет. Из-за этого проверялись два модуля, а красный
набор не замечался. Группы разделяют зависимости явно:

* `core`   — без PySide6: движок, перевод, протокол, гейт, хранилища.
             Model-backed класс внутри модуля сам пропускается с причиной.
* `ui`     — модули, которые импортируют PySide6 (QML, Qt-мост, клиент).
* `models` — model-backed проверки: нужен Python движка с torch и весами.
* `all`    — полный discover (поведение прежних прогонов).

Примеры:

    python tools/run_tests.py core -v
    python tools/run_tests.py ui -v
    python tools/run_tests.py models -v \\
        --python ../03-ТЕСТОВЫЙ-EXE/Auraloom/engine/python/python.exe
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
TESTS = os.path.join(ROOT, "tests")

# Model-backed проверки, которым нужны torch и скачанные веса.
MODEL_TESTS = [
    "tests.test_translation_completeness.TranslationCompletenessTest",
]


def _test_modules() -> list[str]:
    """Имена модулей в виде tests.test_x — так их видит unittest."""
    return sorted(
        "tests." + name[:-3] for name in os.listdir(TESTS)
        if name.startswith("test_") and name.endswith(".py"))


def _needs_pyside6(name: str) -> bool:
    path = os.path.join(TESTS, name.split(".")[-1] + ".py")
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "PySide6" in fh.read()
    except OSError:
        return False


def _groups() -> tuple[list[str], list[str]]:
    modules = _test_modules()
    ui = [m for m in modules if _needs_pyside6(m)]
    core = [m for m in modules if m not in ui]
    return core, ui


def _run(python: str, args: list[str]) -> int:
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    if python != sys.executable:
        # Пакеты движка лежат в engine/Lib/site-packages, а не в engine/python.
        engine_root = os.path.dirname(os.path.dirname(os.path.abspath(python)))
        site = os.path.join(engine_root, "Lib", "site-packages")
        if os.path.isdir(site):
            env["PYTHONPATH"] = site + (
                os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    print(f"[run_tests] {python} -m unittest {' '.join(args)}", flush=True)
    return subprocess.call([python, "-m", "unittest", *args], cwd=ROOT,
                           env=env)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("group", choices=("core", "ui", "models", "all"))
    parser.add_argument("--python", default=sys.executable,
                        help="интерпретатор; для models — Python движка")
    parser.add_argument("-v", "--verbose", action="store_true")
    known, rest = parser.parse_known_args(argv)
    tail = ["-v"] if known.verbose else []
    tail.extend(rest)

    core, ui = _groups()
    if known.group == "core":
        args = ["-q", *core] if not tail else [*core, *tail]
    elif known.group == "ui":
        args = [*ui, *tail] if tail else ["-q", *ui]
    elif known.group == "models":
        args = [*MODEL_TESTS, *tail] if tail else ["-q", *MODEL_TESTS]
    else:
        args = ["discover", "-s", "tests", *tail]

    code = _run(known.python, args)
    print(f"[run_tests] group={known.group} exit={code}", flush=True)
    return code


if __name__ == "__main__":
    raise SystemExit(main())

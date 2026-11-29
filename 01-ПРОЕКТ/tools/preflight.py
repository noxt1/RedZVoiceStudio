"""Preflight перед запуском: что сломано у тестера и что чинится само.

    python tools/preflight.py
    python tools/preflight.py --json        # для отчёта/письма
    python tools/preflight.py --no-engine   # не ждать импорт torch (~10 с)

Код возврата 1, если есть хотя бы один FAIL. Логика — `app/preflight.py`.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(APP, "app"))


def _load():
    """Загрузить `app/preflight.py` по пути.

    `import preflight` из папки `tools` нашёл бы этот же файл, поэтому имя
    модуля уникальное.
    """
    path = os.path.join(APP, "app", "preflight.py")
    spec = importlib.util.spec_from_file_location("auraloom_preflight", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


preflight = _load()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Preflight Auraloom")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--no-engine", action="store_true",
                        help="пропустить импорт torch")
    args = parser.parse_args(argv)

    exe = sys.executable if getattr(sys, "frozen", False) else ""
    results = preflight.run_checks(with_engine=not args.no_engine, exe=exe)

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
    else:
        print("=" * 62)
        print("AURALOOM PREFLIGHT")
        print("=" * 62)
        for item in results:
            print(f"  {item['status']:<4} {item['check']:<10} {item['detail']}")
        print("-" * 62)
        print(f"  итог: {preflight.worst(results)}")
    return 1 if preflight.worst(results) == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())

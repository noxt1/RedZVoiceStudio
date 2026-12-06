"""Реальный smoke inference MT.Marian через Engine.

Запускается интерпретатором движка (`engine/Scripts/python.exe`),
где доступны torch/transformers. Печатает один JSON-объект в stdout.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--artifact", required=True)
    parser.add_argument("--direction", choices=("ru-es", "es-ru"), required=True)
    args = parser.parse_args()

    spec = importlib.util.spec_from_file_location("mt_marian_smoke_module", args.artifact)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load artifact")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Отключаем диагностику после импорта: иначе exec_module перезапишет None.
    try:
        module.diag = None
    except Exception:  # noqa: BLE001
        pass

    engine = module.Engine()
    if args.direction == "ru-es":
        engine.lang = "es"
        result = engine.translate_text("Привет. Как дела?")
        payload = {
            "ok": bool(str(result or "").strip()),
            "direction": "ru->es",
            "input": "Привет. Как дела?",
            "result": str(result or ""),
        }
    else:
        result = engine.translate_text_to("Hola. ¿Qué tal?", "es", "ru")
        payload = {
            "ok": bool(str(result or "").strip()),
            "direction": "es->ru",
            "input": "Hola. ¿Qué tal?",
            "result": str(result or ""),
        }
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
PY
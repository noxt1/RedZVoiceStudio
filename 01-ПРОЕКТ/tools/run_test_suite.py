"""Полный набор тестов с GC-безопасной сборкой мусора (R-03).

Зачем: PySide6/Qt доставляет события объектам через C++ указатели, а
циклический GC Python может уничтожить QObject прямо во время
``processEvents()``. Это наблюдалось как нативный ``0xC0000005`` в
Qt6Core (Stage 5 / Stage 5.1): набор падал 2-3 раза из 5, а с выключенным
GC проходил.

Политика этого раннера (НЕ отключение тестов):
  * автоматическая сборка мусора выключена на время прогона;
  * ``gc.collect()`` выполняется между тестами - когда стек Qt-диспетчера
    пуст, а не внутри доставки события.

Все тесты запускаются как обычно. Код возврата - как у ``unittest``.

Usage (product interpreter, из ``01-ПРОЕКТ``)::

    python tools/run_test_suite.py            # весь tests/
    python tools/run_test_suite.py -v
"""

from __future__ import annotations

import argparse
import gc
import os
import sys
import unittest

# Как `python -m unittest` из корня проекта: корень на sys.path, иначе
# tests/fakes не импортирует auraloom_stream.
PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT not in sys.path:
    sys.path.insert(0, PROJECT)


class GcSafeTextResult(unittest.TextTestResult):
    """TextTestResult, собирающий мусор только между тестами."""

    def startTest(self, test: unittest.TestCase) -> None:
        # Перед тестом: мусор предыдущего собран в безопасной точке.
        gc.collect()
        super().startTest(test)


def build_suite(start: str = "tests", pattern: str = "test*.py"):
    return unittest.defaultTestLoader.discover(start, pattern=pattern)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("-s", "--start", default="tests")
    parser.add_argument("-p", "--pattern", default="test*.py")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    suite = build_suite(args.start, args.pattern)
    gc.disable()
    try:
        runner = unittest.TextTestRunner(
            verbosity=2 if args.verbose else 1,
            resultclass=GcSafeTextResult)
        result = runner.run(suite)
    finally:
        gc.enable()
        gc.collect()
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Auraloom Uninstall — удаление без payload установщика.

    Uninstall.exe                 графическое подтверждение
    Uninstall.exe --silent        без вопросов (для тестов и автоматизации)
    Uninstall.exe --purge-data    удалить и пользовательские данные

В отличие от копии Setup.exe этот файл не ищет `payload/manifest.json`:
после установки рядом с ним payload уже нет, а удаление должно работать.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import detection  # noqa: E402
import install as install_service  # noqa: E402
from update_lock import UpdateLock  # noqa: E402


def _target(args) -> str:
    if args.target:
        return os.path.abspath(args.target)
    found = detection.detect()
    if found is not None:
        return found.path
    return detection.default_target()


def _emit(payload: dict) -> None:
    """Печать в консоль, если она есть (windowed-EXE её не имеет)."""
    try:
        print(json.dumps(payload, ensure_ascii=False), flush=True)
    except Exception:  # noqa: BLE001
        pass


def _report(percent: int, stage: str) -> None:
    try:
        print(f"{percent:3d}%  {stage}", flush=True)
    except Exception:  # noqa: BLE001
        pass


def run(args) -> int:
    target = _target(args)
    if not os.path.isdir(target):
        _emit({"ok": False,
               "error": f"нет установки Auraloom: {target}"})
        return 2
    try:
        with UpdateLock():
            result = install_service.uninstall(
                target, purge_user_data=bool(args.purge_data),
                progress=None if args.silent else _report)
    except Exception as exc:  # noqa: BLE001
        _emit({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
        return 1
    result["ok"] = True
    _emit(result)
    return 0


def gui(args) -> int:
    from PySide6.QtWidgets import (QApplication, QCheckBox, QMessageBox,
                                   QProgressDialog)

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Auraloom Uninstall")
    target = _target(args)
    if not os.path.isdir(target):
        QMessageBox.critical(None, "Auraloom не найден",
                             f"Установка не найдена: {target}")
        return 2
    box = QMessageBox()
    box.setWindowTitle("Удаление Auraloom")
    box.setIcon(QMessageBox.Question)
    box.setText("Удалить приложение Auraloom?")
    box.setInformativeText(
        "Файлы приложения и ярлыки будут удалены.\n"
        "Настройки, профили голоса, история, отчёты и модели сохраняются.")
    purge = QCheckBox("Также удалить пользовательские данные")
    box.setCheckBox(purge)
    yes = box.addButton("Удалить", QMessageBox.AcceptRole)
    box.addButton("Отмена", QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is not yes:
        return 1
    if purge.isChecked():
        confirm = QMessageBox.warning(
            None, "Удалить данные пользователя?",
            "Будут безвозвратно удалены настройки, профили голоса, записи, "
            "история и скачанные модели.\n\nПродолжить?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if confirm != QMessageBox.Yes:
            return 1
    progress = QProgressDialog("Удаление Auraloom…", "", 0, 100)
    progress.setCancelButton(None)
    progress.setWindowTitle("Удаление Auraloom")
    progress.setMinimumDuration(0)
    progress.setAutoClose(False)

    def report(percent: int, stage: str) -> None:
        progress.setValue(max(0, min(100, int(percent))))
        progress.setLabelText(stage)
        app.processEvents()

    try:
        with UpdateLock():
            result = install_service.uninstall(
                target, purge_user_data=purge.isChecked(), progress=report)
    except Exception as exc:  # noqa: BLE001
        progress.close()
        QMessageBox.critical(None, "Удаление не завершено",
                             f"{type(exc).__name__}: {exc}")
        return 1
    progress.setValue(100)
    progress.close()
    if result.get("user_data_removed"):
        note = "Пользовательские данные удалены по вашему выбору."
    else:
        note = f"Данные сохранены: {result.get('user_data', '')}"
    QMessageBox.information(None, "Auraloom удалён", note)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="Auraloom Uninstall")
    parser.add_argument("--silent", action="store_true")
    parser.add_argument("--purge-data", action="store_true")
    parser.add_argument("--target", default="")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.silent:
        return run(args)
    # Двойной щелчок: у windowed-EXE нет консоли (stdout = None) → GUI.
    if sys.stdout is None or not sys.stdout.isatty():
        return gui(args)
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())

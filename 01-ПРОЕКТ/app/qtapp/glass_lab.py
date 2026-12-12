"""Developer-only launcher for the Liquid Glass lab.

Запуск из 01-ПРОЕКТ:
    python app/qtapp/glass_lab.py

Открывает изолированный экран материала (qml/lab/LiquidGlassLab.qml):
настоящая сцена Auraloom под стеклянными панелями, общий захват фона,
интерактивные состояния. Не входит в пользовательскую навигацию и не
трогает настройки, устройства или движок.
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import QUrl, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

HERE = os.path.dirname(os.path.abspath(__file__))
QML_DIR = os.path.join(HERE, "qml")


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication(sys.argv)
    app.setApplicationName("Auraloom Glass Lab")

    engine = QQmlApplicationEngine()
    engine.addImportPath(QML_DIR)
    engine.load(QUrl.fromLocalFile(os.path.join(QML_DIR, "lab", "LiquidGlassLab.qml")))

    if not engine.rootObjects():
        sys.stderr.write("Не удалось загрузить LiquidGlassLab.qml\n")
        return 1

    for obj in engine.rootObjects():
        if isinstance(obj, QQuickWindow):
            obj.show()
            obj.requestActivate()
            break

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import os
import subprocess

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton

import detection
from .base import Page


class FinishPage(Page):
    title = "Готово"
    subtitle = ""

    def __init__(self, wizard):
        super().__init__(wizard)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setObjectName("Subtitle")
        self.body.addWidget(self.summary)
        self.note = QLabel()
        self.note.setObjectName("Muted")
        self.note.setWordWrap(True)
        self.body.addWidget(self.note)
        row = QHBoxLayout()
        self.btn_launch = QPushButton("Запустить Auraloom")
        self.btn_launch.setObjectName("Primary")
        self.btn_launch.clicked.connect(self._launch)
        self.btn_open = QPushButton("Открыть папку")
        self.btn_open.clicked.connect(self._open)
        row.addWidget(self.btn_launch)
        row.addWidget(self.btn_open)
        self.body.addLayout(row)
        self.body.addStretch(1)

    def enter(self) -> None:
        result = self.wizard.result or {}
        action = result.get("action", self.wizard.action or "install")
        titles = {"install": "Установлено", "update": "Обновлено",
                  "reinstall": "Переустановлено", "uninstall": "Удалено"}
        self.set_title(titles.get(action, "Готово"))
        if action == "uninstall":
            self.summary.setText(
                f"Auraloom {result.get('version', '')} удалён.\n"
                "Пользовательские данные и настройки сохранены по умолчанию.")
            self.note.setText(
                f"Данные: {detection.user_data_dir()}")
            self.btn_launch.hide()
            self.btn_open.setText("Открыть папку данных")
            self.btn_open.show()
        else:
            self.summary.setText(
                f"Auraloom {result.get('version', '')} готов к работе.\n"
                f"Путь: {os.path.dirname(os.path.dirname(result.get('exe', '')))}")
            made = result.get("shortcuts") or []
            note = "Настройки, профили голоса и история не изменялись."
            if made:
                note += f"\nЯрлыки проверены: {len(made)}."
            self.note.setText(note)
            self.btn_launch.show()
            self.btn_open.setText("Открыть папку")
            self.btn_open.show()
        self.wizard.set_buttons(back=False, next_text="Готово",
                                next_visible=True)

    def _exe(self) -> str:
        return (self.wizard.result or {}).get("exe", "")

    def _launch(self) -> None:
        exe = self._exe()
        if exe and os.path.isfile(exe):
            try:
                subprocess.Popen([exe], cwd=os.path.dirname(exe))
            except Exception:  # noqa: BLE001
                pass

    def _open(self) -> None:
        if self.wizard.action == "uninstall":
            target = detection.user_data_dir()
        else:
            target = os.path.dirname(self._exe()) if self._exe() else \
                self.wizard.target
        if target and os.path.isdir(target):
            QDesktopServices.openUrl(QUrl.fromLocalFile(target))

    def next_page(self) -> str:
        return "close"

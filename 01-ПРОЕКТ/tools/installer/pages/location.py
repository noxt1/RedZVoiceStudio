from __future__ import annotations

import os
import shutil

from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel,
                               QLineEdit, QPushButton)

import detection
from .base import Page


class LocationPage(Page):
    title = "Папка установки"
    subtitle = "Обычные права пользователя: администратор не требуется."

    def __init__(self, wizard):
        super().__init__(wizard)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setText(detection.default_target())
        browse = QPushButton("Обзор…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        self.body.addLayout(row)
        self.space = QLabel()
        self.space.setObjectName("Muted")
        self.error = QLabel()
        self.error.setObjectName("Muted")
        self.error.setWordWrap(True)
        self.body.addWidget(self.space)
        self.body.addWidget(self.error)
        self.body.addStretch(1)

    def _browse(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Куда установить Auraloom", self.path.text())
        if chosen:
            self.path.setText(os.path.join(chosen, "Auraloom"))

    def enter(self) -> None:
        inst = self.wizard.installation
        if inst is not None:
            self.path.setText(inst.path)
        required = int((self.wizard.package or {}).get("required_space") or 0)
        target = self.path.text().strip()
        free = 0
        probe = target
        while probe and not os.path.isdir(probe):
            parent = os.path.dirname(probe)
            if parent == probe:
                break
            probe = parent
        try:
            free = shutil.disk_usage(probe or ".").free
        except Exception:  # noqa: BLE001
            free = 0
        self.space.setText(
            f"Требуется: {required / 1024 ** 3:.1f} ГБ · "
            f"свободно: {free / 1024 ** 3:.1f} ГБ")
        self.error.setText("")
        self.wizard.set_buttons(back=True, next_text="Продолжить")
        self.path.textChanged.connect(self._validate)
        self._validate()

    def _validate(self) -> None:
        target = self.path.text().strip()
        msg = ""
        if not target:
            msg = "Укажите папку установки."
        elif "\x00" in target:
            msg = "Недопустимый путь."
        if msg:
            self.error.setText(msg)
            self.wizard.set_next_enabled(False)
        else:
            self.error.setText("")
            self.wizard.set_next_enabled(True)

    def can_continue(self) -> bool:
        return bool(self.path.text().strip())

    def next_page(self) -> str:
        self.wizard.target = self.path.text().strip()
        self.wizard.action = self.wizard.action or "install"
        return "progress"

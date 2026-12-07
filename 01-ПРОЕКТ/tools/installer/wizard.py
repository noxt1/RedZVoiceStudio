"""Мастер установки: навигация, состояние и общий каркас окна."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QStackedWidget,
                               QVBoxLayout, QWidget)

import detection
import payload
from pages import (DetectPage, FinishPage, LocationPage, OptionsPage,
                   ProgressPage, WelcomePage)


class Wizard(QMainWindow):
    def __init__(self, package_dir: str):
        super().__init__()
        self.setWindowTitle("Установка Auraloom")
        self.resize(860, 620)
        self.setMinimumSize(760, 560)
        self.package_dir = package_dir
        self.manifest = payload.load_manifest(package_dir)
        payload.verify_payload(package_dir, self.manifest, check_engine=False)
        self.package = {
            "version": self.manifest.get("version", ""),
            "required_space": int(self.manifest.get("required_space") or 0),
            "edition": self.manifest.get("edition", "Beta"),
        }
        self.package_version = self.package["version"]
        self.installation = detection.detect()
        self.action: str | None = None
        self.target = detection.default_target()
        self.result: dict | None = None
        self.purge_data = False

        root = QWidget()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(28, 22, 28, 20)
        outer.setSpacing(16)

        header = QHBoxLayout()
        brand = QLabel("Auraloom")
        brand.setObjectName("Brand")
        self.header_state = QLabel("")
        self.header_state.setObjectName("Pill")
        header.addWidget(brand)
        header.addStretch(1)
        header.addWidget(self.header_state)
        outer.addLayout(header)

        card = QFrame()
        card.setObjectName("Card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(26, 22, 26, 22)
        self.stack = QStackedWidget()
        card_layout.addWidget(self.stack)
        outer.addWidget(card, 1)

        footer = QHBoxLayout()
        self.back_btn = QPushButton("Назад")
        self.back_btn.clicked.connect(self.back)
        self.next_btn = QPushButton("Продолжить")
        self.next_btn.setObjectName("Primary")
        self.next_btn.clicked.connect(self.next)
        self.cancel_btn = QPushButton("Отмена")
        self.cancel_btn.clicked.connect(self.close)
        footer.addWidget(self.back_btn)
        footer.addStretch(1)
        footer.addWidget(self.cancel_btn)
        footer.addWidget(self.next_btn)
        outer.addLayout(footer)

        self.pages = {
            "welcome": WelcomePage(self),
            "detect": DetectPage(self),
            "options": OptionsPage(self),
            "location": LocationPage(self),
            "progress": ProgressPage(self),
            "finish": FinishPage(self),
        }
        self.order = ["welcome", "detect", "options", "location", "progress",
                      "finish"]
        for name in self.order:
            self.stack.addWidget(self.pages[name])
        self.header_state.setText(f"версия {self.package_version}")
        self.go("welcome")

    # ---------- навигация ----------
    def go(self, name: str) -> None:
        page = self.pages[name]
        self.stack.setCurrentWidget(page)
        page.enter()

    def back(self) -> None:
        current = self.stack.currentWidget()
        if current is self.pages["detect"]:
            self.go("welcome")
        elif current is self.pages["options"]:
            self.go("detect")
        elif current is self.pages["location"]:
            self.go("options")
        else:
            self.go("welcome")

    def next(self) -> None:
        current = self.stack.currentWidget()
        if not current.can_continue():
            return
        target = current.next_page()
        if target == "close":
            self.close()
        elif target:
            self.go(target)

    def choose(self, action: str) -> None:
        self.action = action
        if action == "uninstall":
            self.target = (self.installation.path if self.installation
                           else self.target)
            self.go("progress")
        elif action in ("update", "reinstall"):
            self.go("options")
        else:
            self.go("options")

    def fail(self, message: str) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Critical)
        box.setWindowTitle("Установка не завершена")
        box.setText("Операция прервана. Предыдущая версия восстановлена, "
                    "если она была установлена.")
        box.setDetailedText(message)
        retry = box.addButton("Повторить", QMessageBox.AcceptRole)
        box.addButton("Закрыть", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is retry:
            self.pages["progress"].start()
        else:
            self.close()

    # ---------- элементы управления ----------
    def closeEvent(self, event) -> None:
        """Не убивать установку на середине: просить кооперативную отмену."""
        page = self.pages.get("progress") if hasattr(self, "pages") else None
        if (page is not None and page.busy()
                and (self.action or "") != "uninstall"):
            page.request_cancel()
            event.ignore()
            return
        super().closeEvent(event)

    def set_buttons(self, *, back: bool = True, next_text: str = "Далее",
                    cancel: bool = True, next_visible: bool = True) -> None:
        self.back_btn.setVisible(back)
        self.cancel_btn.setVisible(cancel)
        self.next_btn.setVisible(next_visible)
        self.next_btn.setText(next_text)
        self.next_btn.setEnabled(bool(next_text))

    def set_next_enabled(self, flag: bool) -> None:
        self.next_btn.setEnabled(bool(flag))

"""Общая основа страниц мастера."""

from __future__ import annotations

from PySide6.QtWidgets import (QFrame, QLabel, QVBoxLayout, QWidget)


class Page(QWidget):
    title = ""
    subtitle = ""

    def __init__(self, wizard):
        super().__init__()
        self.wizard = wizard
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.layout.setSpacing(14)
        self.heading = QLabel(self.title)
        self.heading.setObjectName("Title")
        self.layout.addWidget(self.heading)
        if self.subtitle:
            sub = QLabel(self.subtitle)
            sub.setObjectName("Subtitle")
            sub.setWordWrap(True)
            self.layout.addWidget(sub)
        self.card = QFrame()
        self.card.setObjectName("Card")
        self.body = QVBoxLayout(self.card)
        self.body.setContentsMargins(22, 20, 22, 20)
        self.body.setSpacing(10)
        self.layout.addWidget(self.card, 1)

    def set_title(self, value: str) -> None:
        self.title = value
        self.heading.setText(value)

    def can_continue(self) -> bool:
        return True

    def enter(self) -> None:
        """Вызывается при показе страницы."""

    def next_page(self) -> str | None:
        return None

from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QLabel

from .base import Page


class OptionsPage(Page):
    title = "Компоненты"
    subtitle = "Обязательные компоненты устанавливаются всегда."

    def __init__(self, wizard):
        super().__init__(wizard)
        required = QLabel("Auraloom (приложение) — обязательно\n"
                          "Engine (Python, PyTorch, модели перевода) — "
                          "обязательно для перевода")
        required.setObjectName("Subtitle")
        required.setWordWrap(True)
        self.body.addWidget(required)
        self.cb_desktop = QCheckBox("Ярлык на рабочем столе")
        self.cb_desktop.setChecked(True)
        self.cb_menu = QCheckBox("Ярлык в меню «Пуск»")
        self.cb_menu.setChecked(True)
        self.cb_launch = QCheckBox("Запустить Auraloom после установки")
        self.cb_launch.setChecked(True)
        for cb in (self.cb_desktop, self.cb_menu, self.cb_launch):
            self.body.addWidget(cb)
        self.body.addStretch(1)

    def enter(self) -> None:
        self.wizard.set_buttons(back=True, next_text="Продолжить")

    def next_page(self) -> str:
        return "location"

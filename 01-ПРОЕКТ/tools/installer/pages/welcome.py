from __future__ import annotations

from PySide6.QtWidgets import QLabel

from .base import Page


class WelcomePage(Page):
    title = "Auraloom"
    subtitle = ("Живой перевод голоса: распознавание, перевод и озвучка "
                "вашим голосом.")

    def __init__(self, wizard):
        super().__init__(wizard)
        self.version_label = QLabel()
        self.version_label.setObjectName("Pill")
        self.body.addWidget(self.version_label)
        text = QLabel(
            "Мастер установит приложение, движок и ярлыки. "
            "Пользовательские настройки, профили голоса, история и модели "
            "не удаляются ни при установке, ни при обновлении.")
        text.setObjectName("Subtitle")
        text.setWordWrap(True)
        self.body.addWidget(text)
        note = QLabel("Для установки не нужны права администратора.")
        note.setObjectName("Muted")
        self.body.addWidget(note)
        self.body.addStretch(1)

    def enter(self) -> None:
        info = self.wizard.package
        version = (info or {}).get("version", "неизвестна")
        kind = (info or {}).get("edition", "Beta")
        self.version_label.setText(f"Версия пакета: {version} · {kind}")
        self.wizard.set_buttons(back=False, next_text="Продолжить",
                                cancel=True)

    def next_page(self) -> str:
        return "detect"

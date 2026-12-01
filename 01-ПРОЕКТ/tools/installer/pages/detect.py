from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton)

import detection
from .base import Page


class DetectPage(Page):
    title = "Обнаружение установки"
    subtitle = ""

    def __init__(self, wizard):
        super().__init__(wizard)
        self.info = QLabel()
        self.info.setWordWrap(True)
        self.body.addWidget(self.info)
        self.warning = QLabel()
        self.warning.setObjectName("Muted")
        self.warning.setWordWrap(True)
        self.body.addWidget(self.warning)
        row = QHBoxLayout()
        self.btn_update = QPushButton("Обновить")
        self.btn_update.setObjectName("Primary")
        self.btn_reinstall = QPushButton("Переустановить")
        self.btn_uninstall = QPushButton("Удалить")
        self.btn_uninstall.setObjectName("Danger")
        self.btn_uninstall.clicked.connect(self._ask_uninstall)
        for btn, action in ((self.btn_update, "update"),
                            (self.btn_reinstall, "reinstall")):
            btn.clicked.connect(lambda _=False, a=action: wizard.choose(a))
        row.addWidget(self.btn_update)
        row.addWidget(self.btn_reinstall)
        row.addWidget(self.btn_uninstall)
        self.body.addLayout(row)
        self.body.addStretch(1)
        self.fresh = QLabel()
        self.fresh.setWordWrap(True)
        self.fresh.setObjectName("Subtitle")
        self.body.addWidget(self.fresh)

    def _ask_uninstall(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle("Удаление Auraloom")
        box.setText("Удалить приложение Auraloom?")
        box.setInformativeText(
            "Ярлыки и файлы приложения будут удалены. Пользовательские "
            "данные (настройки, профили голоса, история, модели) "
            "сохраняются по умолчанию.")
        purge = QCheckBox("Также удалить пользовательские данные")
        box.setCheckBox(purge)
        yes = box.addButton("Удалить", QMessageBox.AcceptRole)
        box.addButton("Отмена", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not yes:
            return
        if purge.isChecked():
            confirm = QMessageBox.warning(
                self, "Удалить данные пользователя?",
                "Будут безвозвратно удалены настройки, профили голоса, "
                "записи, история и скачанные модели.\n\nПродолжить?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if confirm != QMessageBox.Yes:
                return
            self.wizard.purge_data = True
        self.wizard.choose("uninstall")

    def enter(self) -> None:
        inst = self.wizard.installation
        pkg = self.wizard.package_version
        if inst is None:
            self.info.setText("Auraloom не найден — будет новая установка.")
            self.warning.setText("")
            self.fresh.setText("")
            for btn in (self.btn_update, self.btn_reinstall,
                        self.btn_uninstall):
                btn.hide()
            self.wizard.set_buttons(back=True, next_text="Продолжить")
            return
        state = "рабочая установка" if inst.valid else "установка повреждена"
        self.info.setText(
            f"Auraloom уже установлен\n\nВерсия: {inst.version or 'неизвестна'}"
            f"\nПуть: {inst.path}\nСостояние: {state}")
        self.fresh.setText(
            f"Доступная версия пакета: {pkg or 'неизвестна'}")
        compare = detection.compare_versions(pkg, inst.version or "0")
        if inst.version and compare < 0:
            self.warning.setText(
                "Установленная версия новее пакета — обновление отключено, "
                "чтобы не откатить приложение назад.")
            self.btn_update.setEnabled(False)
        else:
            self.warning.setText(
                "Обновление заменит файлы приложения и сохранит "
                "пользовательские данные.")
            self.btn_update.setEnabled(True)
        self.btn_update.show()
        self.btn_reinstall.show()
        self.btn_uninstall.show()
        self.wizard.set_buttons(back=True, next_text="", next_visible=False)

    def next_page(self) -> str | None:
        if self.wizard.installation is None:
            return "options"
        return None

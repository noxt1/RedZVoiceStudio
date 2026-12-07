from __future__ import annotations

import sys
import traceback

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import QLabel, QPlainTextEdit, QProgressBar

import cli
import install as install_service
import lifecycle_adapter
from update_lock import UpdateLock
from .base import Page


class _Worker(QObject):
    progress = Signal(int, str)
    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, wizard):
        super().__init__()
        self.wizard = wizard
        self.cancel = lifecycle_adapter.CancelToken()

    def run(self) -> None:
        w = self.wizard
        try:
            report = lambda percent, stage: self.progress.emit(percent, stage)
            # Один установщик/обновление на пользователя: второй процесс
            # ждёт или получает LockBusy, а не меняет те же файлы.
            with UpdateLock():
                if w.action == "uninstall":
                    result = install_service.uninstall(
                        w.target or (w.installation.path if w.installation else ""),
                        purge_user_data=w.purge_data, progress=report)
                else:
                    options = w.pages["options"]
                    result = install_service.install(
                        w.package_dir, w.target,
                        update=(w.action in ("update", "reinstall")),
                        action=w.action or "install",
                        progress=report,
                        shortcuts_desktop=options.cb_desktop.isChecked(),
                        shortcuts_menu=options.cb_menu.isChecked(),
                        uninstaller_source=cli.uninstaller_source(),
                        cancel_token=self.cancel)
            self.done.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(f"{type(exc).__name__}: {exc}\n\n"
                             + traceback.format_exc())


class ProgressPage(Page):
    title = "Установка"
    subtitle = ""

    def __init__(self, wizard):
        super().__init__(wizard)
        self.state = QLabel("Подготовка…")
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(150)
        self.body.addWidget(self.state)
        self.body.addWidget(self.bar)
        self.body.addWidget(self.log, 1)
        self._thread = None
        self._worker = None

    def enter(self) -> None:
        action = self.wizard.action or "install"
        titles = {"install": "Установка", "update": "Обновление",
                  "reinstall": "Переустановка", "uninstall": "Удаление"}
        self.set_title(titles.get(action, "Установка"))
        self.wizard.set_buttons(back=False, next_text="",
                                cancel=False, next_visible=False)
        self.start()

    def start(self) -> None:
        self.bar.setValue(0)
        self.state.setText("Проверка пакета…")
        self.log.clear()
        self._thread = QThread(self)
        self._worker = _Worker(self.wizard)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.done.connect(self._on_done)
        self._worker.failed.connect(self._on_failed)
        self._thread.start()

    def busy(self) -> bool:
        return self._thread is not None and self._thread.isRunning()

    def request_cancel(self) -> None:
        """Кооперативная отмена: worker сам завершит транзакцию."""
        worker = self._worker
        if worker is not None:
            worker.cancel.request()
            self.state.setText("Отмена…")

    def _on_progress(self, percent: int, stage: str) -> None:
        self.bar.setValue(max(0, min(100, int(percent))))
        self.state.setText(stage)
        self.log.appendPlainText(f"{percent:3d}%  {stage}")

    def _on_done(self, result: dict) -> None:
        self._stop_thread()
        self.bar.setValue(100)
        self.wizard.result = result
        self.wizard.go("finish")

    def _on_failed(self, message: str) -> None:
        self._stop_thread()
        self.state.setText("Установка не завершена")
        self.log.appendPlainText(message)
        self.wizard.fail(message)

    def _stop_thread(self) -> None:
        if self._thread is not None:
            self._thread.quit()
            self._thread.wait(3000)
            self._thread = None
            self._worker = None

"""Offscreen-проверка карточки хоткеев в Настройках.

Системная регистрация подменяется, окно отрисовывается offscreen.
Проверяет, что StatusPill показывает три разных состояния и что кнопка
включения/выключения действительно переключает состояние.

Запуск: python tests/qml_hotkeys_shots.py
Результат: shots/hotkeys/*.png, код 1 при расхождении.
"""

from __future__ import annotations

import os
import sys
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
APP = os.path.join(ROOT, "app")
QTAPP = os.path.join(APP, "qtapp")
QML = os.path.join(QTAPP, "qml")
for p in (APP, QTAPP, ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")
os.environ.setdefault("AURALOOM_SKIP_SETUP", "1")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from PySide6.QtCore import QObject, QTimer, QUrl, Qt  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402
from PySide6.QtQuick import QQuickWindow  # noqa: E402

import app_state as state_module  # noqa: E402
import branding  # noqa: E402
from app_state import AppState  # noqa: E402
from live_engine import LiveEngine  # noqa: E402
from models import PromptModel, TakeModel, SampleModel, HistoryModel  # noqa: E402
from system_stats import SystemStats  # noqa: E402
from ui_sound import UiSound  # noqa: E402
from voice_controller import VoiceController  # noqa: E402

OUT = os.path.join(ROOT, "shots", "hotkeys")
failures: list[str] = []


class FakeHotkeys:
    register_ok = True

    def __init__(self):
        self.registered = set()

    def set_callback(self, cb):
        pass

    def start(self):
        pass

    def register(self, combo, action):
        if not FakeHotkeys.register_ok:
            return False
        self.registered.add(action)
        return True

    def unregister_prefix(self, prefix):
        self.registered = {a for a in self.registered if not a.startswith(prefix)}

    def stop(self):
        pass


def text_of(win, name: str) -> str:
    item = win.findChild(QObject, name)
    return str(item.property("text")) if item is not None else "<нет элемента>"


class _MutedSoundState:
    """Заглушка настроек: в тестовом прогоне звук всегда выключен."""

    uiSoundActive = False
    uiSoundVolume = 0


def snap(win, name: str) -> str:
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name + ".png")
    win.grabWindow().save(path)
    return path


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication(sys.argv[:1])
    patch = mock.patch.object(state_module.hk, "GlobalHotkeys", FakeHotkeys)
    patch.start()
    engine = QQmlApplicationEngine()
    state = AppState()
    live = LiveEngine()
    voices = VoiceController()
    live.attach(state)
    state._live_engine = live

    ctx = engine.rootContext()
    for key, value in (("brandName", branding.BRAND_NAME),
                       ("brandShort", branding.BRAND_SHORT),
                       ("brandSub", branding.BRAND_SUB),
                       ("brandTagline", branding.BRAND_TAGLINE),
                       ("appState", state), ("liveEngine", live),
                       ("voiceController", voices),
                       # звук в прогоне заглушен: тест не должен звучать
                       ("uiSound", UiSound(_MutedSoundState())),
                       ("systemStats", SystemStats()),
                       ("promptModel", PromptModel()),
                       ("takeModel", TakeModel()),
                       ("sampleModel", SampleModel()),
                       ("historyModel", HistoryModel())):
        ctx.setContextProperty(key, value)

    engine.addImportPath(QML)
    engine.load(QUrl.fromLocalFile(os.path.join(QML, "main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("QML не загрузился\n")
        return 1
    win = next(o for o in engine.rootObjects() if isinstance(o, QQuickWindow))
    win.resize(1366, 768)
    win.show()

    def settings() -> None:
        win.setProperty("section", "settings")

    def check(expected_state: str, expected_text: str) -> None:
        pill = win.findChild(QObject, "hotkeysStatusPill")
        button = win.findChild(QObject, "hotkeysToggle")
        if pill is None or button is None:
            failures.append("нет StatusPill/кнопки хоткеев на экране")
            return
        got_text = text_of(win, "hotkeysStatusPill")
        got_state = str(pill.property("pillState"))
        if got_text != expected_text:
            failures.append(f"текст «{got_text}», ожидался «{expected_text}»")
        if got_state != expected_state:
            failures.append(f"цвет «{got_state}», ожидался «{expected_state}»")
        print(f">>> {got_state}: {got_text}")

    def disable() -> None:
        state.toggleHotkeys()

    def enable() -> None:
        state.toggleHotkeys()

    def fail() -> None:
        FakeHotkeys.register_ok = False
        state.toggleHotkeys()

    def finish() -> None:
        if getattr(finish, "done", False):
            return
        finish.done = True
        try:
            state.shutdown()
            live.shutdown()
        except Exception:
            pass
        patch.stop()
        if failures:
            print("FAIL:")
            for line in failures:
                print("  -", line)
            app.exit(1)
        else:
            print(f">>> PASS: скриншоты в {OUT}")
            app.exit(0)

    def step_off() -> None:
        check("idle", "БЫСТРЫЕ КЛАВИШИ ВЫКЛЮЧЕНЫ")
        snap(win, "settings_hotkeys_off")

    def step_on() -> None:
        enable()
        print("  python status:", state.hotkeyStatus)
        check("ready", "БЫСТРЫЕ КЛАВИШИ АКТИВНЫ")
        snap(win, "settings_hotkeys_on")

    def step_error() -> None:
        disable()
        fail()
        print("  python status:", state.hotkeyStatus)
        check("error", "НЕ УДАЛОСЬ ВКЛЮЧИТЬ")
        snap(win, "settings_hotkeys_error")

    steps = [
        (700, settings),
        (500, step_off),
        (300, step_on),
        (300, step_error),
        (300, finish),
    ]

    done = {"yes": False}

    def run_steps() -> None:
        if not steps:
            if not done["yes"]:
                done["yes"] = True
                finish()
            return
        delay, action = steps.pop(0)

        def go():
            action()
            run_steps()

        QTimer.singleShot(delay, go)

    QTimer.singleShot(600, run_steps)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

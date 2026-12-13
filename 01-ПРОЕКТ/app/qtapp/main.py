"""Точка входа Qt-интерфейса Auraloom.

Запуск:
    python app/qtapp/main.py

Или из собранного EXE — флаг --ui-qt (по умолчанию новый Qt-интерфейс).

Tkinter здесь не используется. Старый интерфейс (Tk) остаётся доступен
через --ui-old в app/voice_studio.py.
"""

from __future__ import annotations

import os
import sys
import time

# --- путь к app/ (чтобы импортировать studio_paths и прочие модули) ---
_HERE = os.path.dirname(os.path.abspath(__file__))   # app/qtapp
_APP_DIR = os.path.dirname(_HERE)                    # app
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, qInstallMessageHandler
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickWindow

import studio_paths as sp
try:
    import default_mic as dm
except Exception:
    dm = None

from app_state import AppState
from live_engine import LiveEngine
from voice_controller import VoiceController
from models import (PromptModel, TakeModel, SampleModel, HistoryModel)
from ui_sound import UiSound
from system_stats import SystemStats
import branding

QML_DIR = os.path.join(_HERE, "qml")

def _qml_import_paths() -> list[str]:
    """Каталог с модулем Auraloom (qmldir + компоненты)."""
    return [os.path.join(QML_DIR)]


# ---------------------------------------------------------------------------
# Диагностика старта. В windowed EXE нет консоли, поэтому предупреждения
# Qt/QML и решение сторожевого таймера обязаны попадать в файл workspace/logs.
# ---------------------------------------------------------------------------
STARTUP_VEIL_TIMEOUT_MS = 5000     # заставка не держит UI дольше этого

_QT_LOG_PATH: str | None = None


def _logs_dir() -> str:
    path = os.path.join(sp.workspace(), "logs")
    os.makedirs(path, exist_ok=True)
    return path


def _append_log(path: str | None, text: str) -> None:
    if not path:
        return
    try:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}\n")
    except Exception:
        pass


def _install_message_handler() -> str | None:
    """Сохранять Qt/QML warnings и errors в qt_messages.log.

    Без этого ошибка инициализации QML в собранном EXE выглядит как
    «пустое окно» и причину потом не восстановить.
    """
    global _QT_LOG_PATH
    try:
        _QT_LOG_PATH = os.path.join(_logs_dir(), "qt_messages.log")
    except Exception:
        _QT_LOG_PATH = None
    _append_log(_QT_LOG_PATH, "=== старт GUI: " + " ".join(sys.argv) + " ===")

    def handler(mode, context, message):  # noqa: ANN001
        level = getattr(mode, "name", str(mode))
        where = ""
        try:
            if context is not None and context.file:
                where = f" ({context.file}:{context.line})"
        except Exception:
            pass
        _append_log(_QT_LOG_PATH, f"[{level}] {message}{where}")
        try:
            sys.stderr.write(f"{level}: {message}{where}\n")
        except Exception:
            pass

    qInstallMessageHandler(handler)
    return _QT_LOG_PATH


def _veil_details(veil: QObject) -> str:
    """Техническое состояние анимаций заставки для лога."""
    parts = []
    for child in veil.children():
        cls = child.metaObject().className()
        if "Animation" not in cls:
            continue
        bits = [cls]
        for name in ("running", "duration", "property"):
            try:
                value = child.property(name)
            except Exception:
                value = None
            if value is not None:
                bits.append(f"{name}={value}")
        parts.append(" ".join(bits))
    return "; ".join(parts) or "анимационных объектов нет"


def _watch_startup(win, log_path: str | None) -> None:
    """Страховка: скрыть заставку, если её QML-анимации не продвигаются.

    StartupVeil завершается только через SequentialAnimation. Если
    анимационный драйвер QML не тикает (зафиксировано в этой среде:
    окно не выдаёт ни одного кадра, QML Timer тоже молчит), заставка
    остаётся навсегда и закрывает интерфейс. Python QTimer работает
    независимо от анимаций.
    """
    veil = win.findChild(QObject, "startupVeil")
    if veil is None:
        _append_log(log_path, "старт: StartupVeil не найден в QML-дереве")
        return
    started = time.monotonic()

    def check() -> None:
        try:
            if bool(veil.property("done")):
                elapsed = int((time.monotonic() - started) * 1000)
                _append_log(log_path,
                            f"старт: заставка завершилась штатно за {elapsed} мс")
                return
            details = _veil_details(veil)
            _append_log(log_path,
                        "старт: заставка НЕ завершилась - QML-анимации не "
                        "продвигаются; принудительное скрытие. " + details)
            veil.setProperty("failureReason", "animation driver stalled")
            veil.setProperty("forceFinish", True)
            if not bool(veil.property("done")):
                veil.setProperty("visible", False)
            win.setProperty(
                "startupWarning",
                "Стартовая заставка не завершилась (QML-анимации не "
                "выполняются). Интерфейс открыт принудительно; подробности "
                "в logs/qt_messages.log.")
        except Exception as exc:  # noqa: BLE001
            _append_log(log_path, f"старт: ошибка сторожевого таймера: {exc!r}")

    QTimer.singleShot(STARTUP_VEIL_TIMEOUT_MS, check)


def _fatal_dialog(text: str, log_path: str | None) -> None:
    """Явная ошибка вместо молчаливого выхода в windowed EXE."""
    body = text
    if log_path:
        body += "\n\nТехнический лог: " + log_path
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, body, "Auraloom", 0x10)
    except Exception:
        pass
    try:
        sys.stderr.write(body + "\n")
    except Exception:
        pass


def main() -> int:
    log_path = _install_message_handler()
    # Один кэш моделей на всю установку: GUI, движок и загрузчик должны
    # видеть один и тот же каталог (см. tools/model_paths.py).
    sp.apply_model_env()
    # Два экземпляра делят workspace, историю и движок. Штатный EXE-путь
    # берёт блокировку в voice_studio.py, но прямой запуск этого модуля
    # (документированный в docstring) её обходил.
    if not sp.ensure_single_instance():
        sys.stderr.write("Auraloom уже запущен\n")
        return 1

    # высокое DPI (Qt 6 делает это сам, но на всякий случай)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    # Восстановление устройств после аварийного завершения прошлого запуска.
    try:
        if dm is not None:
            dm.restore_pending_defaults()
    except Exception:
        pass
    # Сохранить текущие устройства до любых изменений.
    try:
        if dm is not None:
            dm.capture_defaults()
    except Exception:
        pass
    app = QGuiApplication(sys.argv)
    app.setApplicationName(branding.BRAND_NAME)
    app.setOrganizationName(branding.ORG_NAME)
    app.setApplicationDisplayName(branding.BRAND_NAME)

    # иконка окна
    ico = os.path.join(_APP_DIR, "studio.ico")
    if os.path.exists(ico):
        app.setWindowIcon(QIcon(ico))

    engine = QQmlApplicationEngine()

    # --- контроллеры (один на приложение) ---
    state = AppState()
    live = LiveEngine()
    # запись дублей идёт с того же микрофона, что выбран в настройках
    voices = VoiceController(mic_provider=lambda: state.inDevice)
    # Звуки интерфейса идут в обычный выход (не в кабель) и не блокируют UI.
    ui_sound = UiSound(state)
    # Перечисление аудиоустройств — после показа окна, не на старте.
    QTimer.singleShot(1500, ui_sound.refreshDevices)
    system_stats = SystemStats()

    # связываем
    live.attach(state)
    live.recorder = state.recorder
    state._live_engine = live
    # «Собрать из выбранных» пересобирает reference активного профиля —
    # подхватываем его движком сразу, без перезапуска/перезагрузки моделей.
    voices.referenceChanged.connect(
        lambda: live.setProfile(state.activeProfile))

    prompt_model = PromptModel()
    take_model = TakeModel()
    sample_model = SampleModel()
    history_model = HistoryModel()

    # --- история переводов заполняется в любом режиме UI ---
    live.textReady.connect(
        lambda ru, es, tone="": history_model.add("out", ru, es))
    # для входящих: перевод на русский + оригинал собеседника
    live.peerTextReady.connect(
        lambda lang, ru, original: history_model.add("in", ru, original))

    # громкость синтеза из пользовательских настроек
    live.setVolume(state.voiceVolume)

    # --- контекст QML ---
    ctx = engine.rootContext()
    # название продукта — из одного модуля (app/branding.py)
    ctx.setContextProperty("brandName", branding.BRAND_NAME)
    ctx.setContextProperty("brandShort", branding.BRAND_SHORT)
    ctx.setContextProperty("brandSub", branding.BRAND_SUB)
    ctx.setContextProperty("brandTagline", branding.BRAND_TAGLINE)
    ctx.setContextProperty("appState", state)
    ctx.setContextProperty("liveEngine", live)
    ctx.setContextProperty("voiceController", voices)
    ctx.setContextProperty("uiSound", ui_sound)
    ctx.setContextProperty("systemStats", system_stats)
    ctx.setContextProperty("promptModel", prompt_model)
    ctx.setContextProperty("takeModel", take_model)
    ctx.setContextProperty("sampleModel", sample_model)
    ctx.setContextProperty("historyModel", history_model)

    # стартовые данные
    state.refreshDevices()
    state.refreshPhrases()

    # настройка «Автозагрузка моделей»: поднять движок сразу после старта
    if state.autoStartEngine and state.engineInstalled() == "да":
        QTimer.singleShot(1500, state.startEngine)

    engine.addImportPath(os.path.join(QML_DIR))
    engine.load(QUrl.fromLocalFile(os.path.join(QML_DIR, "main.qml")))

    if not engine.rootObjects():
        _append_log(log_path, "старт: QML main.qml не загрузился")
        _fatal_dialog(
            "Не удалось загрузить интерфейс Auraloom (ошибка QML).", log_path)
        return 1

    # окно — maximize (QML уже задаёт размер)
    for obj in engine.rootObjects():
        if isinstance(obj, QQuickWindow):
            obj.show()
            obj.requestActivate()
            _watch_startup(obj, log_path)
            break

    # аккуратное завершение
    code = app.exec()

    try:
        state.shutdown()
        live.shutdown()
    except Exception:
        pass
    # Восстановить исходные устройства Windows.
    try:
        if dm is not None:
            dm.restore_defaults(remove=True)
    except Exception:
        pass
    return code


if __name__ == "__main__":
    raise SystemExit(main())
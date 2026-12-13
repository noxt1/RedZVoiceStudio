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
import startup_trace as startup

QML_DIR = os.path.join(_HERE, "qml")

# Диагностика: загрузить QML из исходного дерева, а не из упакованного
# ресурса. Никогда не включается по умолчанию; путь задаётся
# AURALOOM_QML_DIR. Нужно, чтобы отличить «файл не тот» от «файл не
# загрузился/не отрисовался».
_FORCE_SOURCE_QML = os.environ.get(
    "AURALOOM_DEBUG_FORCE_SOURCE_QML", "").strip().lower() in (
        "1", "true", "yes", "on")
if _FORCE_SOURCE_QML:
    _qml_override = os.environ.get("AURALOOM_QML_DIR", "").strip()
    if _qml_override:
        QML_DIR = os.path.abspath(_qml_override)

# Диагностика: полностью исключить заставку из старта.
_NO_STARTUP_VEIL = os.environ.get(
    "AURALOOM_DEBUG_NO_STARTUP_VEIL", "").strip().lower() in (
        "1", "true", "yes", "on")
# D3D11: выделенный vblank-поток swapchain не сигналит на этой машине
# (Windows 11, RTX 5080, Qt 6.12) - окно не получает ни одного кадра:
# frameSwapped=0 за 10+ с, при этом PrintWindow отрисовывает содержимое,
# а QML-анимации не продвигаются. Без vblank-потока D3D11 представляет
# кадры непрерывно (замерено ~90 fps), OpenGL здесь даёт белое окно,
# Vulkan и software работают. Только значение по умолчанию: явная
# настройка окружения имеет приоритет.
if os.name == "nt":
    os.environ.setdefault("QT_D3D_NO_VBLANK_THREAD", "1")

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


def _startup_veil_timeout_ms() -> int:
    """Таймаут сторожа; AURALOOM_STARTUP_VEIL_TIMEOUT_MS - только диагностика."""
    raw = os.environ.get("AURALOOM_STARTUP_VEIL_TIMEOUT_MS", "").strip()
    if not raw:
        return STARTUP_VEIL_TIMEOUT_MS
    try:
        return max(0, int(raw))
    except ValueError:
        return STARTUP_VEIL_TIMEOUT_MS


def _watch_startup(win, log_path: str | None) -> None:
    """Страховка: скрыть заставку, если её QML-анимации не продвигаются.

    StartupVeil завершается только через SequentialAnimation. Если
    анимационный драйвер QML не тикает (зафиксировано в этой среде:
    окно не выдаёт ни одного кадра, QML Timer тоже молчит), заставка
    остаётся навсегда и закрывает интерфейс. Python QTimer работает
    независимо от анимаций.

    Каждый шаг пишется в startup.log: событие, время, PID, поток,
    состояние объекта заставки и окна, результат и исключение.
    """
    if _NO_STARTUP_VEIL:
        startup.trace("STARTUP_VEIL_EXCLUDED_BY_FLAG",
                      window=startup.describe_window(win))
        no_veil_frames = {"n": 0}

        def _no_veil_frame() -> None:
            no_veil_frames["n"] += 1
            if no_veil_frames["n"] > 1:
                return
            startup.trace(
                "FIRST_MAIN_CONTENT_FRAME", frames=1, mode="no_veil",
                page=startup.describe_qobject(win.property("currentPage")),
                window=startup.describe_window(win))
            startup.trace(
                "FIRST_INTERACTIVE_STATE", frames=1, mode="no_veil",
                page=startup.describe_qobject(win.property("currentPage")),
                window=startup.describe_window(win))

        win.frameSwapped.connect(_no_veil_frame,
                                 Qt.ConnectionType.QueuedConnection)
        return
    veil = win.findChild(QObject, "startupVeil")
    if veil is None:
        _append_log(log_path, "старт: StartupVeil не найден в QML-дереве")
        startup.trace("STARTUP_VEIL_MISSING",
                      window=startup.describe_window(win))
        return
    started = time.monotonic()
    timeout_ms = _startup_veil_timeout_ms()
    frames = {"count": 0, "first_content": False, "interactive": False,
              "at_hide": None, "repaints": 0}

    def _elapsed_ms() -> int:
        return int((time.monotonic() - started) * 1000)

    def _request_repaint(reason: str) -> None:
        """Явно попросить кадр: в этой среде render loop не тикает сам.

        Замерено минимальным QtQuick-окном: без update() кадры не
        производятся вовсе, update() даёт ровно один отрисованный кадр.
        Смена свойств QML (visible=false) сама по себе кадр не гарантирует,
        поэтому после скрытия заставки кадр запрашивается явно.
        """
        try:
            frames["repaints"] += 1
            win.update()
            startup.trace("STARTUP_REPAINT_REQUESTED", reason=reason,
                          request_no=frames["repaints"],
                          frames=frames["count"],
                          window=startup.describe_window(win))
        except Exception as exc:  # noqa: BLE001
            startup.trace("STARTUP_REPAINT_ERROR", error=repr(exc))

    def _check_interactive(source: str) -> None:
        try:
            if frames["interactive"]:
                return
            page = win.property("currentPage")
            if page is None or not bool(veil.property("done")):
                return
            if not frames["first_content"]:
                # Кадр с уже скрытой заставкой ещё не отрисован: логическое
                # visible=false не значит, что пользователь видит интерфейс.
                return
            if not win.isExposed():
                return
            frames["interactive"] = True
            startup.trace(
                "FIRST_INTERACTIVE_STATE", source=source,
                frames=frames["count"],
                page=startup.describe_qobject(page),
                veil=startup.describe_qobject(veil),
                window=startup.describe_window(win))
        except Exception as exc:  # noqa: BLE001
            startup.trace("INTERACTIVE_CHECK_ERROR", error=repr(exc))

    def on_frame() -> None:
        frames["count"] += 1
        try:
            if frames["count"] == 1:
                startup.trace("FIRST_FRAME_SWAPPED",
                              window=startup.describe_window(win))
            if not frames["first_content"] and bool(veil.property("done")):
                frames["first_content"] = True
                startup.trace(
                    "FIRST_MAIN_CONTENT_FRAME", frames=frames["count"],
                    veil=startup.describe_qobject(veil),
                    window=startup.describe_window(win))
            _check_interactive("frame")
        except Exception as exc:  # noqa: BLE001
            startup.trace("FRAME_CALLBACK_ERROR", error=repr(exc))

    # frameSwapped приходит из render-потока: queued connection доставляет
    # его в GUI-поток, где безопасно читать свойства QML.
    win.frameSwapped.connect(on_frame, Qt.ConnectionType.QueuedConnection)

    startup.trace("PYTHON_WATCHDOG_STARTED", timeout_ms=timeout_ms,
                  veil=startup.describe_qobject(veil),
                  window=startup.describe_window(win))

    ticks = {"n": 0}
    tick_timer = QTimer(win)
    tick_timer.setInterval(1000)

    def tick() -> None:
        ticks["n"] += 1
        try:
            if ticks["n"] <= 10 or startup.debug_enabled():
                startup.trace(
                    "PYTHON_WATCHDOG_TICK", tick=ticks["n"],
                    elapsed_ms=_elapsed_ms(), frames=frames["count"],
                    veil=startup.describe_qobject(veil),
                    window=startup.describe_window(win))
            if (frames["at_hide"] is not None
                    and frames["count"] <= frames["at_hide"]
                    and frames["repaints"] < 10):
                _request_repaint("watchdog_tick")
            _check_interactive("tick")
        except Exception as exc:  # noqa: BLE001
            startup.trace("WATCHDOG_TICK_ERROR", error=repr(exc))
        if ticks["n"] >= 10 and not startup.debug_enabled():
            tick_timer.stop()

    tick_timer.timeout.connect(tick)
    tick_timer.start()

    def check() -> None:
        try:
            elapsed = _elapsed_ms()
            if bool(veil.property("done")):
                _append_log(log_path,
                            f"старт: заставка завершилась штатно за "
                            f"{elapsed} мс")
                startup.trace("STARTUP_VEIL_ALREADY_DONE",
                              elapsed_ms=elapsed,
                              veil=startup.describe_qobject(veil))
                return
            details = _veil_details(veil)
            _append_log(log_path,
                        "старт: заставка НЕ завершилась - QML-анимации не "
                        "продвигаются; принудительное скрытие. " + details)
            startup.trace(
                "STARTUP_VEIL_FORCE_FINISH_ENTERED", elapsed_ms=elapsed,
                frames=frames["count"], animations=details,
                veil=startup.describe_qobject(veil),
                window=startup.describe_window(win))
            veil.setProperty("failureReason", "animation driver stalled")
            set_ok = veil.setProperty("forceFinish", True)
            done = bool(veil.property("done"))
            if not done:
                veil.setProperty("visible", False)
            win.setProperty(
                "startupWarning",
                "Стартовая заставка не завершилась (QML-анимации не "
                "выполняются). Интерфейс открыт принудительно; подробности "
                "в logs/qt_messages.log.")
            startup.trace(
                "STARTUP_VEIL_HIDDEN", force_finish_set=set_ok, done=done,
                after=startup.describe_qobject(veil),
                window=startup.describe_window(win))
            frames["at_hide"] = frames["count"]
            _request_repaint("veil_hidden")
        except Exception as exc:  # noqa: BLE001
            _append_log(log_path, f"старт: ошибка сторожевого таймера: {exc!r}")
            startup.trace("STARTUP_VEIL_FORCE_FINISH_ERROR",
                          error=repr(exc))

    QTimer.singleShot(timeout_ms, check)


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
    startup.trace("PYTHON_ENTRYPOINT_STARTED", **startup.runtime_info())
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
    startup.trace(
        "APPLICATION_CREATED", app=startup.describe_qobject(app),
        argv=sys.argv)
    startup.trace(
        "QT_RUNTIME_INITIALIZED",
        platform=app.platformName(),
        library_paths=app.libraryPaths(),
        application_dir=app.applicationDirPath(),
        application_file=app.applicationFilePath(),
        pyside6=startup.runtime_info().get("pyside6"),
        qt=startup.runtime_info().get("qt"))

    # иконка окна
    ico = os.path.join(_APP_DIR, "studio.ico")
    if os.path.exists(ico):
        app.setWindowIcon(QIcon(ico))

    engine = QQmlApplicationEngine()
    startup.trace("QML_ENGINE_CREATED", engine=hex(id(engine)))
    startup_bridge = startup.make_qml_bridge()
    if startup_bridge is not None:
        engine.rootContext().setContextProperty("startupTrace", startup_bridge)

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
    # Диагностический флаг: заставка исключается из старта целиком.
    ctx.setContextProperty("startupVeilDisabled", _NO_STARTUP_VEIL)

    # стартовые данные
    state.refreshDevices()
    state.refreshPhrases()

    # настройка «Автозагрузка моделей»: поднять движок сразу после старта
    if state.autoStartEngine and state.engineInstalled() == "да":
        QTimer.singleShot(1500, state.startEngine)

    engine.addImportPath(os.path.join(QML_DIR))
    startup.trace("QML_IMPORT_PATHS_SET",
                  paths=engine.importPathList(),
                  qml_dir=QML_DIR,
                  force_source_qml=_FORCE_SOURCE_QML,
                  no_startup_veil=_NO_STARTUP_VEIL)
    root_url = QUrl.fromLocalFile(os.path.join(QML_DIR, "main.qml"))
    startup.trace("ROOT_QML_LOAD_STARTED", url=root_url.toString())
    engine.load(root_url)
    startup.trace("ROOT_QML_LOAD_FINISHED", url=root_url.toString(),
                  root_objects=len(engine.rootObjects()))

    if not engine.rootObjects():
        _append_log(log_path, "старт: QML main.qml не загрузился")
        _fatal_dialog(
            "Не удалось загрузить интерфейс Auraloom (ошибка QML).", log_path)
        return 1

    # окно — maximize (QML уже задаёт размер)
    for obj in engine.rootObjects():
        if isinstance(obj, QQuickWindow):
            startup.trace("MAIN_WINDOW_CREATED",
                          window=startup.describe_window(obj))
            obj.show()
            obj.requestActivate()
            startup.trace("MAIN_WINDOW_SHOWN",
                          window=startup.describe_window(obj))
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
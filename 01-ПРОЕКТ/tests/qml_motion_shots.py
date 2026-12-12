"""Дымовой прогон QML-интерфейса с движением и звуком (offscreen).

Проверяет то, что можно проверить без человека:
  • main.qml загружается с Motion/StartupVeil/UiSound;
  • стартовая заставка заканчивается сама и не ждёт моделей;
  • все разделы открываются, переходы не блокируют навигацию;
  • техпроцесс установки модели показывает реальные этапы
    (CONNECTING → DOWNLOADING → ERROR → PAUSED → READY);
  • режимы Full / Reduced / без анимаций не ломают интерфейс;
  • окно переживает разные размеры.

Запуск:  python tests/qml_motion_shots.py
Результат: shots/ui-motion/*.png и код 1 при ошибке.
Рабочая папка Auraloom изолирована во временном каталоге: настоящие
настройки, кабель и хоткеи не трогаются.
"""

from __future__ import annotations

import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = next((p for p in os.listdir(ROOT) if p.startswith("01-")), "")
PROJECT = os.path.join(ROOT, BASE)
APP = os.path.join(PROJECT, "app")
QTAPP = os.path.join(APP, "qtapp")
QML = os.path.join(QTAPP, "qml")
for p in (APP, QTAPP, PROJECT):
    if p not in sys.path:
        sys.path.insert(0, p)

# Изоляция: свои настройки во временной папке, а не рабочие.
_TMP = tempfile.mkdtemp(prefix="auraloom-qml-motion-")
os.environ["LOCALAPPDATA"] = _TMP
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
from PySide6.QtQuick import QQuickItem, QQuickWindow  # noqa: E402

import app_state as app_state_module  # noqa: E402
import branding  # noqa: E402
from app_state import AppState  # noqa: E402
from live_engine import LiveEngine  # noqa: E402
from models import HistoryModel, PromptModel, SampleModel, TakeModel  # noqa: E402
from system_stats import SystemStats  # noqa: E402
from ui_sound import UiSound  # noqa: E402
from voice_controller import VoiceController  # noqa: E402

OUT = os.path.join(PROJECT, "shots", "ui-motion")
failures: list[str] = []


def snap(win, name: str) -> None:
    os.makedirs(OUT, exist_ok=True)
    win.grabWindow().save(os.path.join(OUT, name + ".png"))


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication(sys.argv[:1])
    engine = QQmlApplicationEngine()

    # Никаких глобальных хоткеев/моста/движка в тестовом процессе: они могли
    # бы помешать запущенному экземпляру Auraloom.
    app_state_module.AppState._apply_startup_defaults = lambda self: None
    state = AppState()
    live = LiveEngine()
    voices = VoiceController()
    live.attach(state)
    live.recorder = state.recorder
    state._live_engine = live
    ui_sound = UiSound(state)
    system_stats = SystemStats()
    # Прогон без звука: на машине владельца он не должен звучать.
    state.setUiSounds(False)

    ctx = engine.rootContext()
    ctx.setContextProperty("brandName", branding.BRAND_NAME)
    ctx.setContextProperty("brandShort", branding.BRAND_SHORT)
    ctx.setContextProperty("brandSub", branding.BRAND_SUB)
    ctx.setContextProperty("brandTagline", branding.BRAND_TAGLINE)
    ctx.setContextProperty("appState", state)
    ctx.setContextProperty("liveEngine", live)
    ctx.setContextProperty("voiceController", voices)
    ctx.setContextProperty("uiSound", ui_sound)
    ctx.setContextProperty("systemStats", system_stats)
    ctx.setContextProperty("promptModel", PromptModel())
    ctx.setContextProperty("takeModel", TakeModel())
    ctx.setContextProperty("sampleModel", SampleModel())
    ctx.setContextProperty("historyModel", HistoryModel())

    state.refreshDevices()
    state.refreshPhrases()

    engine.addImportPath(QML)
    engine.load(QUrl.fromLocalFile(os.path.join(QML, "main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("QML не загрузился\n")
        return 1
    win = next(o for o in engine.rootObjects() if isinstance(o, QQuickWindow))
    win.resize(1366, 768)
    win.show()

    # Делегаты Repeater не видны через QObject.findChild: ищем по
    # визуальному дереву QQuickItem.
    def visual_find(name: str):
        stack = [win.contentItem()]
        while stack:
            item = stack.pop()
            if isinstance(item, QQuickItem) and item.objectName() == name:
                return item
            stack.extend(item.childItems())
        return None

    def visual_all(name: str) -> list:
        out = []
        stack = [win.contentItem()]
        while stack:
            item = stack.pop()
            if isinstance(item, QQuickItem) and item.objectName() == name:
                out.append(item)
            stack.extend(item.childItems())
        return out

    steps: list = []

    def run_steps() -> None:
        if not steps:
            finish()
            return
        delay, action = steps.pop(0)
        QTimer.singleShot(delay, lambda: (action(), run_steps()))

    def go(section: str) -> None:
        win.setProperty("section", section)

    def expect_page(section: str) -> None:
        page = win.property("currentPage")
        if page is None:
            failures.append(f"страница {section}: Loader пуст")
        if win.property("section") != section:
            failures.append(f"раздел {win.property('section')} != {section}")

    def capture(name: str) -> None:
        snap(win, name)

    def inject_model() -> None:
        live._catalog = [{
            "id": "smoke/test-model", "name": "Дымовая модель", "type": "asr",
            "installed": False, "state": "", "size_mb": 1200.0,
            "disk_mb": 0.0, "ram_mb": 600.0, "vram_mb": 400.0,
            "license": "test", "direction": "", "languages": [],
        }, {
            "id": "smoke/other-model", "name": "Вторая модель", "type": "asr",
            "installed": False, "state": "", "size_mb": 800.0,
            "disk_mb": 0.0, "ram_mb": 300.0, "vram_mb": 200.0,
            "license": "test", "direction": "", "languages": [],
        }]
        live._downloads["smoke/test-model"] = {
            "id": "smoke/test-model", "request": "smoke/test-model",
            "state": "CONNECTING", "percent": 0, "mb": 0.0,
            "expected_mb": 1200.0, "label": "Дымовая модель", "message": "",
        }
        live._downloads["smoke/other-model"] = {
            "id": "smoke/other-model", "request": "smoke/other-model",
            "state": "CONNECTING", "percent": 0, "mb": 0.0,
            "expected_mb": 800.0, "label": "Вторая модель", "message": "",
        }
        live.catalogChanged.emit()
        live.downloadsChanged.emit()

    def set_download(**fields) -> None:
        item = dict(live._downloads.get("smoke/test-model") or {})
        item.update(fields)
        live._downloads["smoke/test-model"] = item
        live.downloadsChanged.emit()

    def downloading() -> None:
        set_download(state="DOWNLOADING", percent=42, mb=504.0,
                     expected_mb=1200.0, speed_mbps=12.5, eta_sec=56)

    def failed() -> None:
        set_download(state="ERROR", message="нет сети (дымовой тест)")

    def paused() -> None:
        set_download(state="PAUSED", message="приостановлено; скачанное сохранено")

    def ready() -> None:
        live._downloads.pop("smoke/test-model", None)
        live.downloadsChanged.emit()
        live.modelInstalled.emit("smoke/test-model")

    def reduce_motion() -> None:
        state.setMotionMode("reduced")

    def full_motion() -> None:
        state.setMotionMode("full")

    def animations_off() -> None:
        state.setMotionEnabled(False)

    def animations_on() -> None:
        state.setMotionEnabled(True)

    def sounds_off() -> None:
        state.setUiSounds(False)
        state.setUiSoundsMuted(True)

    def rapid_nav() -> None:
        for name in ("voices", "models", "live", "home", "settings"):
            win.setProperty("section", name)

    def check_rapid() -> None:
        if win.property("section") != "settings":
            failures.append("быстрая навигация: последний раздел не открылся")
        if win.property("currentPage") is None:
            failures.append("быстрая навигация: страница не загрузилась")

    def resize_small() -> None:
        win.resize(1280, 840)

    def resize_large() -> None:
        win.resize(1600, 960)

    def check_veil() -> None:
        veil = visual_find("startupVeil")
        if veil is None:
            failures.append("StartupVeil не найден")
        elif bool(veil.property("done")) is not True:
            failures.append("стартовая заставка не завершилась сама")

    def check_pipeline(expected_state: str) -> None:
        items = visual_all("modelPipeline")
        if not items:
            failures.append("ModelPipelineCard не найден")
            return
        # обе загрузки одновременно: у каждой своя карточка процесса
        if len(items) < 2:
            failures.append(f"одновременные загрузки: карточек {len(items)}, ожидалось 2")
        states = [str(it.property("dlState") or "") for it in items]
        match = [it for it in items if str(it.property("dlState") or "") == expected_state]
        if expected_state and not match:
            failures.append(f"pipeline: нет карточки в состоянии {expected_state!r} "
                            f"(есть {states})")
            return
        if not match:
            return
        item = match[0]
        if not bool(item.property("visible")):
            failures.append("pipeline не виден при активной загрузке")
        if expected_state == "DOWNLOADING":
            if int(item.property("percent") or 0) != 42:
                failures.append("pipeline: процент не совпадает с реальным")
            if int(item.property("mark") or -1) < 2:
                failures.append("pipeline: этап скачивания не достигнут")

    def check_settings_cards() -> None:
        for name in ("motionSoundCard", "diagnosticsCard"):
            if visual_find(name) is None:
                failures.append(f"нет карточки {name}")

    steps.extend([
        (1800, lambda: check_veil()),
        (200, lambda: capture("01_home")),
        (150, lambda: go("live")),
        (500, lambda: (expect_page("live"), capture("02_live"))),
        (150, lambda: go("voices")),
        (500, lambda: (expect_page("voices"), capture("03_voices"))),
        (150, lambda: go("history")),
        (500, lambda: (expect_page("history"), capture("03b_history"))),
        (150, lambda: go("phrases")),
        (500, lambda: (expect_page("phrases"), capture("03c_phrases"))),
        (150, lambda: go("models")),
        (400, lambda: (expect_page("models"), inject_model())),
        (400, lambda: (capture("04_model_connecting"), downloading())),
        (400, lambda: (capture("05_model_downloading"),
                       check_pipeline("DOWNLOADING"), failed())),
        (400, lambda: (capture("06_model_error"), check_pipeline("ERROR"), paused())),
        (400, lambda: (capture("07_model_paused"), check_pipeline("PAUSED"), ready())),
        (400, lambda: (capture("08_model_ready"), go("settings"))),
        (500, lambda: (expect_page("settings"), check_settings_cards(),
                       capture("09_settings"))),
        (150, reduce_motion),
        (400, lambda: (capture("10_settings_reduced"), full_motion())),
        (150, animations_off),
        (400, lambda: (capture("10b_no_animations"), animations_on())),
        (150, sounds_off),
        (150, rapid_nav),
        (500, lambda: (check_rapid(), capture("11_rapid_nav"))),
        (150, resize_small),
        (500, lambda: (capture("12_window_1280x840"), resize_large())),
        (500, lambda: capture("13_window_1600x960")),
        (2500, lambda: capture("14_long_run")),
    ])

    def finish() -> None:
        try:
            state.shutdown()
            live.shutdown()
        except Exception:
            pass
        if failures:
            print("FAIL:")
            for line in failures:
                print("  -", line)
            app.exit(1)
        else:
            print(f">>> PASS: скриншоты в {OUT}")
            app.exit(0)

    QTimer.singleShot(250, run_steps)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

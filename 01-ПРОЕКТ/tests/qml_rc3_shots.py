"""Проверка реального QML-экрана RC3 + скриншоты.

Запускается offscreen, показывает окно, переключает страницы и СНИМАЕТ
отрисованное окно. Проверяет, что при навигации по подсказкам меняются
именно тексты в окне (`promptRu`, `promptEs`, `promptCounter`), а не только
значения в Python.

Запуск:  python tests/qml_rc3_shots.py
Результат: shots/rc3/*.png и код возврата 1, если текст на экране не сменился.
"""

from __future__ import annotations

import os
import sys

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

import branding  # noqa: E402
from app_state import AppState  # noqa: E402
from live_engine import LiveEngine  # noqa: E402
from models import PromptModel, TakeModel, SampleModel, HistoryModel  # noqa: E402
from system_stats import SystemStats  # noqa: E402
from ui_sound import UiSound  # noqa: E402
from voice_controller import VoiceController  # noqa: E402

OUT = os.path.join(ROOT, "shots", "rc3")
failures: list[str] = []


def text_of(win, name: str) -> str:
    item = win.findChild(QObject, name)
    return str(item.property("text")) if item is not None else "<нет элемента>"


def snap(win, name: str) -> str:
    os.makedirs(OUT, exist_ok=True)
    img = win.grabWindow()
    path = os.path.join(OUT, name + ".png")
    img.save(path)
    return path


class _MutedSoundState:
    """Заглушка настроек: в тестовом прогоне звук всегда выключен."""

    uiSoundActive = False
    uiSoundVolume = 0


def main() -> int:
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication(sys.argv[:1])
    engine = QQmlApplicationEngine()

    state = AppState()
    live = LiveEngine()
    voices = VoiceController()
    live.attach(state)
    live.recorder = state.recorder
    state._live_engine = live

    ctx = engine.rootContext()
    ctx.setContextProperty("brandName", branding.BRAND_NAME)
    ctx.setContextProperty("brandShort", branding.BRAND_SHORT)
    ctx.setContextProperty("brandSub", branding.BRAND_SUB)
    ctx.setContextProperty("brandTagline", branding.BRAND_TAGLINE)
    ctx.setContextProperty("appState", state)
    ctx.setContextProperty("liveEngine", live)
    ctx.setContextProperty("voiceController", voices)
    # звук в прогоне заглушен: тест не должен звучать
    ctx.setContextProperty("uiSound", UiSound(_MutedSoundState()))
    ctx.setContextProperty("systemStats", SystemStats())
    ctx.setContextProperty("promptModel", PromptModel())
    ctx.setContextProperty("takeModel", TakeModel())
    ctx.setContextProperty("sampleModel", SampleModel())
    ctx.setContextProperty("historyModel", HistoryModel())

    state.refreshDevices()
    state.refreshPhrases()

    # демонстрационный пакет для карточки прогресса (без загрузки гигабайт)
    live._packs = [{
        "code": "de", "title": "Немецкий",
        "status": "NOT INSTALLED", "asr_supported": True,
        "tts_supported": True, "missing": ["Helsinki-NLP/opus-mt-de-ru"],
        "missing_mb": 310.0, "models": [],
        "to_user": {"lang": "de", "models": ["opus-mt-ru-de"]},
        "from_user": {"lang": "de", "models": ["opus-mt-de-ru"]},
        "note": "входящий канал: собеседник говорит по-немецки",
    }]
    live._pack_downloads = {}
    live._package_status = ""

    engine.addImportPath(QML)
    engine.load(QUrl.fromLocalFile(os.path.join(QML, "main.qml")))
    if not engine.rootObjects():
        sys.stderr.write("QML не загрузился\n")
        return 1
    win = next(o for o in engine.rootObjects() if isinstance(o, QQuickWindow))
    root = win
    win.resize(1366, 768)
    win.show()

    steps: list = []

    def run_steps() -> None:
        if not steps:
            finish()
            return
        delay, action = steps.pop(0)
        QTimer.singleShot(delay, lambda: (action(), run_steps()))

    def check_prompt(expected_index: int) -> None:
        counter = text_of(win, "promptCounter")
        ru = text_of(win, "promptRu")
        es = text_of(win, "promptEs")
        want = f"подсказка {expected_index} / {voices.promptTotal}"
        if counter != want:
            failures.append(f"экран: «{counter}», ожидалось «{want}»")
        if ru != voices.currentPromptRu:
            failures.append(f"экран RU не совпал с моделью на {expected_index}")
        if es != voices.currentPromptText:
            failures.append(f"экран ES не совпал с моделью на {expected_index}")
        snap(win, f"voices_prompt_{expected_index:02d}")
        print(f">>> подсказка {expected_index}: {counter} | {ru[:40]}")

    def go_voices() -> None:
        root.setProperty("section", "voices")

    def go_home() -> None:
        root.setProperty("section", "home")

    def go_models() -> None:
        root.setProperty("section", "models")
        page = root.property("currentPage")
        if page is not None:
            page.setProperty("tab", "packs")

    def demo_pack() -> None:
        live.installPack("de")
        live._apply_pack({"event": "pack", "code": "de",
                          "state": "DOWNLOADING", "percent": 0,
                          "mb": 120.0, "expected_mb": 310.0,
                          "model_name": "opus-mt-de-ru"})
        live.packsChanged.emit()

    def next_prompt() -> None:
        voices.nextPrompt()

    def to_17() -> None:
        voices.selectPrompt(16)

    def capture_home() -> None:
        snap(win, "home_1366x768")

    def capture_models() -> None:
        snap(win, "models_pack_progress_1366x768")

    def resize_small() -> None:
        win.resize(1280, 840)

    def capture_home_small() -> None:
        snap(win, "home_1280x840")

    def capture_voices_small() -> None:
        snap(win, "voices_1280x840")

    steps.extend([
        (700, go_home),
        (500, capture_home),
        (200, go_voices),
        (500, lambda: check_prompt(1)),
        (250, next_prompt),
        (250, lambda: check_prompt(2)),
        (250, next_prompt),
        (250, lambda: check_prompt(3)),
        (250, to_17),
        (250, lambda: check_prompt(17)),
        (250, next_prompt),
        (250, lambda: check_prompt(18)),
        (200, go_models),
        (400, demo_pack),
        (500, capture_models),
        (200, resize_small),
        (300, go_home),
        (600, capture_home_small),
        (200, go_voices),
        (700, capture_voices_small),
    ])

    def finish() -> None:
        # 1→2→3 и 17→18 должны отличаться и в окне, и по модели
        if voices.promptNumber != 18:
            failures.append(f"после навигации индекс {voices.promptNumber}, "
                            f"ожидался 18")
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

    QTimer.singleShot(300, run_steps)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

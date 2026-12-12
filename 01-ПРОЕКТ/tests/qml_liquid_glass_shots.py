"""Offscreen-снимки всех семи вкладок Liquid Glass UI в матрице размеров.

Проверяет то, что можно проверить без человека:
  • main.qml загружается с новой дизайн-системой;
  • все семь вкладок открываются на 1366x768, 1600x900 и 1920x1080;
  • масштаб 100 / 125 / 150 / 200 % (QT_SCALE_FACTOR) не ломает раскладку;
  • режимы Full / Reduced Motion и полностью выключенные анимации.

Запуск:
    python tests/qml_liquid_glass_shots.py --all-scales
    python tests/qml_liquid_glass_shots.py --all-scales --all-modes \
        --sizes 1366x768,1920x1080      # полная матрица приёмки
Результат: Documentation/UI_REFERENCE_2026-12-12/shots/liquid-glass/
           scale-<n>/<ширина>x<высота>_<режим>_<вкладка>.png
Код 1 — если хоть одна страница не открылась.

Рабочая папка Auraloom изолирована во временном каталоге: настоящие настройки,
кабель и хоткеи не трогаются. Масштаб задаётся отдельным процессом на значение,
потому что QT_SCALE_FACTOR читается при создании QGuiApplication.
"""

from __future__ import annotations

import argparse
import os
import subprocess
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

OUT_BASE = os.path.join(PROJECT, "Documentation", "UI_REFERENCE_2026-12-12",
                       "shots", "liquid-glass")
# Переопределяется --out: прогон не обязан пачкать tracked-скриншоты.
OUT_OVERRIDE = ""

SIZES = [(1366, 768), (1600, 900), (1920, 1080)]
TABS = ["home", "live", "voices", "models", "settings", "history", "phrases"]
MODES = ["full", "reduced", "off"]
SCALES = [100, 125, 150, 200]
# --all-modes: снимать Reduced/Off и при масштабе != 100 % (полная матрица).
ALL_MODES = False

# Изоляция: свои настройки во временной папке, а не рабочие.
_TMP = tempfile.mkdtemp(prefix="auraloom-qml-glass-")
os.environ["LOCALAPPDATA"] = _TMP
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")
os.environ.setdefault("AURALOOM_SKIP_SETUP", "1")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def run_scale(scale: int) -> int:
    """Один процесс на масштаб: QT_SCALE_FACTOR фиксируется до QGuiApplication."""
    os.environ["QT_SCALE_FACTOR"] = str(scale / 100.0)

    from PySide6.QtCore import QObject, QTimer, QUrl, Qt  # noqa: F401
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow

    import app_state as app_state_module
    import branding
    from app_state import AppState
    from live_engine import LiveEngine
    from models import HistoryModel, PromptModel, SampleModel, TakeModel
    from system_stats import SystemStats
    from ui_sound import UiSound
    from voice_controller import VoiceController

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication(sys.argv[:1])
    engine = QQmlApplicationEngine()

    # Никаких глобальных хоткеев/моста/движка в тестовом процессе.
    app_state_module.AppState._apply_startup_defaults = lambda self: None
    state = AppState()
    live = LiveEngine()
    voices = VoiceController()
    live.attach(state)
    live.recorder = state.recorder
    state._live_engine = live
    ui_sound = UiSound(state)
    system_stats = SystemStats()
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
    win.resize(*SIZES[0])
    win.show()

    outdir = os.path.join(OUT_OVERRIDE or OUT_BASE, f"scale-{scale}")
    os.makedirs(outdir, exist_ok=True)
    failures: list[str] = []
    steps: list = []
    saved = 0

    def apply(size, mode) -> None:
        win.resize(*size)
        if mode == "full":
            state.setMotionEnabled(True)
            state.setMotionMode("full")
        elif mode == "reduced":
            state.setMotionEnabled(True)
            state.setMotionMode("reduced")
        else:
            state.setMotionEnabled(False)

    def select(tab: str) -> None:
        win.setProperty("section", tab)

    def capture(size, mode, tab) -> None:
        nonlocal saved
        if win.property("currentPage") is None:
            failures.append(f"{size[0]}x{size[1]} {mode} {tab}: Loader пуст")
            return
        name = f"{size[0]}x{size[1]}_{mode}_{tab}.png"
        img = win.grabWindow()
        if img.isNull() or img.width() < 10 or img.height() < 10:
            failures.append(f"{size[0]}x{size[1]} {mode} {tab}: пустой кадр")
            return
        # Кадр не должен быть однотонным (проверка, что страница реально
        # отрисовалась, а не только что Loader не null).
        colors = set()
        for y in range(0, img.height(), 50):
            for x in range(0, img.width(), 50):
                colors.add(img.pixelColor(x, y).rgba())
                if len(colors) > 2:
                    break
            if len(colors) > 2:
                break
        if len(colors) <= 1:
            failures.append(f"{size[0]}x{size[1]} {mode} {tab}: однотонный кадр")
            return
        img.save(os.path.join(outdir, name))
        saved += 1

    def run_steps() -> None:
        if not steps:
            finish()
            return
        delay, action = steps.pop(0)
        QTimer.singleShot(delay, lambda: (action(), run_steps()))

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
            print(f">>> PASS scale={scale}: {saved} кадров")
            app.exit(0)

    # Стартовая заставка гаснет сама; снимаем страницы после неё.
    steps.append((1800, lambda: None))
    for size in SIZES:
        for mode in MODES:
            # Reduced/Off при не-100 % масштабе снимаем только по флагу:
            # по умолчанию матрица размеров покрыта режимом full.
            if scale != 100 and mode != "full" and not ALL_MODES:
                continue
            steps.append((350, lambda s=size, m=mode: apply(s, m)))
            for tab in TABS:
                steps.append((300, lambda t=tab: select(t)))
                steps.append((260, lambda s=size, m=mode, t=tab: capture(s, m, t)))

    QTimer.singleShot(250, run_steps)
    return app.exec()


def main() -> int:
    global OUT_OVERRIDE, ALL_MODES
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=int, choices=SCALES)
    parser.add_argument("--all-scales", action="store_true")
    parser.add_argument("--sizes", default="",
                        help="список WxH через запятую (по умолчанию все три)")
    parser.add_argument("--all-modes", action="store_true",
                        help="снимать Full/Reduced/Off при каждом масштабе")
    parser.add_argument("--out", default="",
                        help="каталог для кадров (по умолчанию tracked shots)")
    args = parser.parse_args()
    OUT_OVERRIDE = args.out
    ALL_MODES = args.all_modes
    if args.sizes:
        SIZES[:] = [tuple(int(v) for v in part.lower().split("x"))
                    for part in args.sizes.split(",") if part.strip()]

    if args.all_scales:
        code = 0
        for scale in SCALES:
            print(f"=== scale {scale}% ===", flush=True)
            cmd = [sys.executable, os.path.abspath(__file__),
                   "--scale", str(scale)]
            if args.out:
                cmd += ["--out", args.out]
            if args.sizes:
                cmd += ["--sizes", args.sizes]
            if args.all_modes:
                cmd += ["--all-modes"]
            code |= subprocess.call(cmd)
        return code
    if args.scale is None:
        parser.error("нужен --scale <n> или --all-scales")
    return run_scale(args.scale)


if __name__ == "__main__":
    raise SystemExit(main())

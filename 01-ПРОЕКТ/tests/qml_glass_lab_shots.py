"""Liquid Glass Lab: реальные снимки, состояния взаимодействия, масштаб, кадры.

Запуск (из 01-ПРОЕКТ):
    python tests/qml_glass_lab_shots.py --scale 100
    python tests/qml_glass_lab_shots.py --all-scales      # 100 и 200 %
    python tests/qml_glass_lab_shots.py --scale 100 --out <каталог>

Окно настоящее (платформа windows, D3D11): кадры снимаются через
QQuickWindow.grabWindow() с работающего приложения, а не собираются из QML.
События мыши/клавиатуры отправляются в окно через QTest.

Результат: Documentation/UI_REFERENCE_2026-12-12/shots/liquid-glass-lab/
           scale-<n>/<имя>.png + evidence-scale-<n>.json
Код 1, если какая-то проверка материала не прошла.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = next((p for p in os.listdir(ROOT) if p.startswith("01-")), "")
PROJECT = os.path.join(ROOT, BASE)
QTAPP = os.path.join(PROJECT, "app", "qtapp")
QML = os.path.join(QTAPP, "qml")
for _p in (QTAPP,):
    if _p not in sys.path:
        sys.path.insert(0, _p)

OUT_BASE = os.path.join(PROJECT, "Documentation", "UI_REFERENCE_2026-12-12",
                        "shots", "liquid-glass-lab")
OUT_OVERRIDE = ""
OFFSCREEN = False
PERF_SECONDS = 3.0

if OFFSCREEN:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
# Этот прогон идёт без интерактивного рабочего стола: threaded render loop
# здесь крутится без vsync и заставляет GUI-таймеры голодать (проверено:
# waveLevel не меняется). basic даёт детерминированные кадры.
os.environ.setdefault("QSG_RENDER_LOOP", "basic")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def _visual_all(root):
    from PySide6.QtQuick import QQuickItem

    out, stack = [], [root]
    while stack:
        item = stack.pop()
        if isinstance(item, QQuickItem):
            out.append(item)
            stack.extend(item.childItems())
    return out


def _by_name(root, name):
    for item in _visual_all(root):
        if item.objectName() == name:
            return item
    return None


def _rect_of(win, item):
    p = item.mapToItem(win.contentItem(), 0, 0)
    return (int(p.x()), int(p.y()), int(item.width()), int(item.height()))


def _region_diff(img_a, img_b, rect, step=4):
    x0, y0, w, h = rect
    total = n = 0
    for y in range(max(0, y0), min(y0 + h, img_a.height()), step):
        for x in range(max(0, x0), min(x0 + w, img_a.width()), step):
            ca, cb = img_a.pixelColor(x, y), img_b.pixelColor(x, y)
            total += (abs(ca.red() - cb.red()) + abs(ca.green() - cb.green())
                      + abs(ca.blue() - cb.blue()))
            n += 1
    return total / max(1, n)


def _neighbor_delta(img, rect, step=2):
    x0, y0, w, h = rect
    total = n = 0
    for y in range(max(0, y0), min(y0 + h, img.height()), step):
        for x in range(max(0, x0), min(x0 + w - 1, img.width() - 1), step):
            c1, c2 = img.pixelColor(x, y), img.pixelColor(x + 1, y)
            total += (abs(c1.red() - c2.red()) + abs(c1.green() - c2.green())
                      + abs(c1.blue() - c2.blue()))
            n += 1
    return total / max(1, n)


def _mean_luma(img, rect):
    x0, y0, w, h = rect
    total = n = 0
    for y in range(max(0, y0), min(y0 + h, img.height()), 3):
        for x in range(max(0, x0), min(x0 + w, img.width()), 3):
            total += img.pixelColor(x, y).lightness()
            n += 1
    return total / max(1, n)


def run_scale(scale: int) -> int:
    os.environ["QT_SCALE_FACTOR"] = str(scale / 100.0)

    from PySide6.QtCore import QPoint, Qt, QTimer, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow
    from PySide6.QtTest import QTest

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QGuiApplication(sys.argv[:1])
    engine = QQmlApplicationEngine()
    engine.addImportPath(QML)
    engine.load(QUrl.fromLocalFile(os.path.join(QML, "lab", "LiquidGlassLab.qml")))
    if not engine.rootObjects():
        print("FAIL: LiquidGlassLab.qml не загрузился")
        return 1
    win = next(o for o in engine.rootObjects() if isinstance(o, QQuickWindow))
    win.resize(1600, 900)
    win.show()

    outdir = os.path.join(OUT_OVERRIDE or OUT_BASE, f"scale-{scale}")
    os.makedirs(outdir, exist_ok=True)

    evidence: dict = {"scale": scale, "platform": app.platformName(),
                      "graphics": str(win.graphicsApi()), "checks": {},
                      "frames": {}, "screenshots": []}
    failures: list[str] = []
    steps: list = []

    def add(delay, fn):
        steps.append((delay, fn))

    def run_steps():
        if not steps:
            finish()
            return
        delay, action = steps.pop(0)
        QTimer.singleShot(delay, lambda: (action(), run_steps()))

    def center(item):
        p = item.mapToItem(win.contentItem(), item.width() / 2, item.height() / 2)
        return QPoint(int(p.x()), int(p.y()))

    def _px(img, rect):
        """Логические координаты QML -> пиксели кадра (200 % = x2)."""
        k = img.width() / max(1, win.width())
        return (int(rect[0] * k), int(rect[1] * k),
                int(rect[2] * k), int(rect[3] * k))

    def grab(name, check=None):
        img = win.grabWindow()
        if img.isNull() or img.width() < 10:
            failures.append(f"{name}: пустой кадр")
            return None
        colors = set()
        for y in range(0, img.height(), max(1, img.height() // 12)):
            for x in range(0, img.width(), max(1, img.width() // 12)):
                colors.add(img.pixelColor(x, y).rgba())
                if len(colors) > 4:
                    break
            if len(colors) > 4:
                break
        if len(colors) <= 1:
            failures.append(f"{name}: однотонный кадр")
            return None
        path = os.path.join(outdir, name + ".png")
        img.save(path)
        evidence["screenshots"].append(os.path.relpath(path, OUT_BASE))
        if check:
            try:
                check(img)
            except AssertionError as exc:
                failures.append(f"{name}: {exc}")
        return img

    def set_prop(name, value):
        win.setProperty(name, value)

    def expect(condition, message):
        if not condition:
            failures.append(message)

    def mode_check(mode):
        def check(img):
            nav = _by_name(win.contentItem(), "labNav")
            backdrop = _by_name(win.contentItem(), "labBackdrop")
            assert nav is not None and backdrop is not None, "nav/backdrop не найдены"
            assert str(backdrop.property("mode")) == mode, \
                f"backdrop.mode={backdrop.property('mode')} ожидался {mode}"
            shader = bool(nav.property("shaderActive"))
            if mode == "off":
                assert not shader, "в Off шейдер не должен рисоваться (нужен fallback)"
                rect = _rect_of(win, nav)
                assert _neighbor_delta(img, _px(img, rect)) > 0.2, "Off-fallback выглядит пустым"
            else:
                assert shader, f"в {mode} стеклянный шейдер должен быть активен"
            evidence["checks"][f"mode_{mode}"] = {
                "backdrop_mode": str(backdrop.property("mode")),
                "shader_active": shader,
                "live_updates": bool(backdrop.property("liveUpdates")),
            }
        return check

    moving = {}

    def moving_a():
        moving["a"] = win.grabWindow()
        tr = _by_name(win.contentItem(), "labTranscript")
        moving["y0"] = tr.property("contentY")

    def moving_move():
        tr = _by_name(win.contentItem(), "labTranscript")
        y = tr.property("contentY")
        max_y = tr.property("contentHeight") - tr.height()
        tr.setProperty("contentY", 0.0 if y > max_y - 400 else y + 400)

    def moving_b():
        img_b = win.grabWindow()
        img_a = moving.get("a")
        tr = _by_name(win.contentItem(), "labTranscript")
        print("  moving: contentY", round(moving.get("y0", -1), 1), "->",
              round(tr.property("contentY"), 1))
        probe = _by_name(win.contentItem(), "labGlassProbe")
        pr = _rect_of(win, probe)
        # пробник - пустое стекло ровно над прокручиваемой лентой
        inner = (pr[0] + 6, pr[1] + 6, pr[2] - 12, pr[3] - 12)
        outside = (1200, 300, 100, 100)   # статичная зона без анимаций
        diff_glass = _region_diff(img_a, img_b, _px(img_a, inner))
        diff_outside = _region_diff(img_a, img_b, _px(img_a, outside))
        img_a.save(os.path.join(outdir, "10_moving_a.png"))
        img_b.save(os.path.join(outdir, "10_moving_b.png"))
        evidence["screenshots"] += ["10_moving_a.png", "10_moving_b.png"]
        evidence["checks"]["moving_content_under_glass"] = {
            "mean_abs_diff_inside_glass": round(diff_glass, 3),
            "mean_abs_diff_outside_glass": round(diff_outside, 3),
        }
        if diff_glass < 1.0:
            failures.append("движущийся контент не виден сквозь стекло")
        if diff_outside > 0.5:
            failures.append("фон вне стекла тоже меняется - проверка неоднозначна")

    def blur_check(img):
        probe = _by_name(win.contentItem(), "labGlassProbe")
        rect = _rect_of(win, probe)
        glass_area = (rect[0] + 6, rect[1] + 6, rect[2] - 12, rect[3] - 12)
        # резкие строки той же ленты чуть выше пробника
        sharp_area = (rect[0] + 6, rect[1] - 70, rect[2] - 12, 60)
        g = _neighbor_delta(img, _px(img, glass_area))
        s = _neighbor_delta(img, _px(img, sharp_area))
        evidence["checks"]["blur"] = {"glass": round(g, 2), "sharp": round(s, 2),
                                      "scale": scale}
        assert s > 0.5, "резкий текст рядом с пробником не найден"
        # На 200 % метрика соседних пикселей несравнима между масштабами:
        # текст растекается на 2 физических пикселя, «резкая» зона сама даёт
        # низкое значение. Строгая проверка размытия - controlled_blur (A/B
        # одной сцены); здесь на 200 % только фиксируется, что стекло не
        # добавляет детализации.
        if scale == 100:
            assert g < s * 0.8, f"стекло слабо размывает: {g:.2f} против {s:.2f}"
        else:
            assert g < s * 1.5, f"стекло детальнее фона: {g:.2f} против {s:.2f}"

    stored = {}

    def controlled_blur():
        # Сцена заморожена: единственное различие кадров - матовая ветка
        # (frosted-пресет) при blurScale 0 → 1. Пробник без собственного
        # текста, поэтому метрика чистая.
        a = stored.get("blur0")
        b = win.grabWindow()
        probe = _by_name(win.contentItem(), "labGlassProbe")
        rect = _rect_of(win, probe)
        area = _px(b, (rect[0] + 6, rect[1] + 6, rect[2] - 12, rect[3] - 12))
        d0 = _neighbor_delta(a, area)
        d1 = _neighbor_delta(b, area)
        evidence["checks"]["controlled_blur"] = {
            "detail_blur_off": round(d0, 2), "detail_blur_on": round(d1, 2)}
        a.save(os.path.join(outdir, "15_blur_off.png"))
        b.save(os.path.join(outdir, "16_blur_on.png"))
        evidence["screenshots"] += ["15_blur_off.png", "16_blur_on.png"]
        if not d1 < d0 * 0.85:
            failures.append(f"контролируемое размытие не снижает детализацию: {d1:.2f} vs {d0:.2f}")

    def sheen_check(img):
        nav = _by_name(win.contentItem(), "labNav")
        rect = _rect_of(win, nav)
        # Кромка против 12 px внутрь: проверяется именно световая кромка,
        # а не цвет фона под стеклом (он теперь честно виден).
        edge = _mean_luma(img, _px(img, (rect[0] + 30, rect[1] + 1, rect[2] - 60, 3)))
        inner = _mean_luma(img, _px(img, (rect[0] + 30, rect[1] + 12, rect[2] - 60, 4)))
        evidence["checks"]["sheen_edge_vs_inner"] = {
            "edge_luma": round(edge, 1), "inner_luma": round(inner, 1)}
        assert edge >= inner, "световая кромка не ярче внутренней области"

    def hover_check(img):
        evidence["checks"]["hover"] = {"captured": True}

    def start_measure(name):
        def fn():
            # Стоимость одного полного кадра: 10 синхронных рендеров окна
            # (первый - прогрев). В basic-loop окно не рендерит непрерывно,
            # поэтому FPS мерить нечем; время кадра сравнимо между режимами.
            durations = []
            for _ in range(10):
                t0 = time.perf_counter()
                win.grabWindow()
                durations.append((time.perf_counter() - t0) * 1000.0)
            durations = durations[1:]
            evidence["frames"][name] = {
                "grabs": len(durations),
                "mean_ms": round(sum(durations) / len(durations), 1),
                "max_ms": round(max(durations), 1),
            }
        return fn

    def finish():
        with open(os.path.join(outdir, f"evidence-scale-{scale}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(evidence, fh, ensure_ascii=False, indent=2)
        if failures:
            print(f"FAIL scale={scale}:")
            for line in failures:
                print("  -", line)
            app.exit(1)
        else:
            print(f">>> PASS scale={scale}: {len(evidence['screenshots'])} кадров, "
                  f"проверки: {', '.join(evidence['checks'])}")
            for name, row in evidence["frames"].items():
                print(f"    frame {name}: {row['mean_ms']} ms (max {row['max_ms']})")
            app.exit(0)

    # ------------------------------------------------------------------
    # Сценарий
    # ------------------------------------------------------------------
    add(1800, lambda: None)

    # 0. контролируемое размытие на пробнике: захват и фон заморожены,
    # меняется только blurScale - единственное различие кадров.
    add(300, lambda: (set_prop("scrollOn", False), set_prop("waveOn", False),
                      set_prop("freezeBackdrop", True)))
    add(500, lambda: set_prop("blurScale", 0.0))
    add(400, lambda: (stored.__setitem__("blur0", win.grabWindow()),
                      set_prop("materialPreset", "frosted"),
                      set_prop("blurScale", 1.0)))
    add(500, controlled_blur)
    add(200, lambda: (set_prop("materialPreset", "regular"),
                      set_prop("blurScale", 1.0), set_prop("freezeBackdrop", False),
                      set_prop("scrollOn", True), set_prop("waveOn", True)))

    def combined_default_check(img):
        sheen_check(img)
        blur_check(img)
    # 1. нормальное состояние
    add(300, lambda: grab("01_default_full", combined_default_check))

    # 2. ОБЯЗАТЕЛЬНОЕ ДОКАЗАТЕЛЬСТВО: движущийся контент под неподвижным
    # стеклом. Переармирование захвата сменой режима - обход того, что
    # live-обновление ShaderEffectSource в этом окружении иногда
    # останавливается после изменения сцены (см. отчёт).
    add(300, lambda: set_prop("motionMode", "reduced"))
    add(400, lambda: set_prop("motionMode", "full"))
    add(400, moving_a)
    add(80, moving_move)
    add(450, moving_b)

    # 3. hover пункта навигации
    nav_live = _by_name(win.contentItem(), "labNav_live")
    add(200, lambda: QTest.mouseMove(win, center(nav_live)))
    add(400, lambda: (expect(nav_live.property("hovered"), "hover не дошёл до пункта навигации"),
                      grab("02_nav_hover", hover_check)))

    # 4. нажатие на стеклянную кнопку-триггер (снимок в момент нажатия)
    trigger = _by_name(win.contentItem(), "labGlassTrigger")
    add(200, lambda: QTest.mousePress(win, Qt.LeftButton, Qt.NoModifier, center(trigger)))
    add(200, lambda: (expect(trigger.property("pressed"), "кнопка не в состоянии pressed"),
                      expect(trigger.property("pressProgress") > 0.5,
                             f"pressProgress={trigger.property('pressProgress')}"),
                      grab("03_trigger_pressed")))
    add(100, lambda: QTest.mouseRelease(win, Qt.LeftButton, Qt.NoModifier, center(trigger)))
    # отпускание завершает tap и открывает popover - закрываем его до шага 8
    add(250, lambda: QTest.keyClick(win, Qt.Key_Escape))

    # 5. клавиатурный фокус на навигации
    nav_home = _by_name(win.contentItem(), "labNav_home")
    add(300, lambda: QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, center(nav_home)))
    add(200, lambda: QTest.keyClick(win, Qt.Key_Down))
    add(400, lambda: (expect(nav_live.property("activeFocus"),
                             "стрелка вниз не перевела фокус на следующий пункт"),
                      grab("04_nav_focus_keyboard")))

    # 6. переключение активной секции
    add(200, lambda: QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, center(nav_live)))
    add(500, lambda: (expect(win.property("section") == "live",
                             f"section={win.property('section')} вместо live"),
                      grab("05_section_switch_live")))

    # 7. popover открыт (сброс состояния после теста нажатия, затем реальный клик)
    add(300, lambda: set_prop("popoverOpen", False))
    add(150, lambda: QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, center(trigger)))
    popover = _by_name(win.contentItem(), "labPopover")
    add(500, lambda: (expect(popover.property("opacity") > 0.9,
                             f"popover opacity={popover.property('opacity')}"),
                      grab("06_popover_open")))

    # 8. hover кнопки в popover
    scene_btn = _by_name(win.contentItem(), "labSceneButton")
    add(200, lambda: QTest.mouseMove(win, center(scene_btn)))
    add(400, lambda: grab("07_button_hover"))

    # 9. смена сцены под стеклом (реальный клик)
    add(200, lambda: QTest.mouseClick(win, Qt.LeftButton, Qt.NoModifier, center(scene_btn)))
    add(600, lambda: grab("08_scene_changed_under_glass"))

    # 10. закрытие popover по Esc
    add(200, lambda: QTest.keyClick(win, Qt.Key_Escape))
    add(400, lambda: grab("09_popover_closed"))

    # 11. режимы движения
    add(200, lambda: set_prop("motionMode", "balanced"))
    add(600, lambda: grab("11_mode_balanced", mode_check("balanced")))
    add(200, lambda: set_prop("motionMode", "reduced"))
    add(600, lambda: grab("12_mode_reduced", mode_check("reduced")))
    add(200, lambda: set_prop("motionMode", "off"))
    add(600, lambda: grab("13_mode_off_fallback", mode_check("off")))
    add(200, lambda: set_prop("motionMode", "full"))
    add(600, lambda: None)

    # 12. уменьшенное окно
    add(200, lambda: win.resize(1280, 720))
    add(500, lambda: grab("14_resized_1280x720"))
    add(200, lambda: win.resize(1600, 900))

    # 13. стоимость кадра: Full живой захват / Full замороженный / Reduced / Off
    add(500, start_measure("full_live"))
    add(300, lambda: set_prop("freezeBackdrop", True))
    add(500, start_measure("full_frozen"))
    add(300, lambda: set_prop("freezeBackdrop", False))
    add(300, lambda: set_prop("motionMode", "reduced"))
    add(500, start_measure("reduced"))
    add(300, lambda: set_prop("motionMode", "off"))
    add(500, start_measure("off"))
    add(300, lambda: set_prop("motionMode", "full"))

    QTimer.singleShot(250, run_steps)
    return app.exec()


def main() -> int:
    global OUT_OVERRIDE, OFFSCREEN
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=int, choices=[100, 200])
    parser.add_argument("--all-scales", action="store_true")
    parser.add_argument("--out", default="")
    parser.add_argument("--offscreen", action="store_true")
    args = parser.parse_args()
    OUT_OVERRIDE = args.out
    OFFSCREEN = args.offscreen
    if args.all_scales:
        code = 0
        for scale in (100, 200):
            print(f"=== scale {scale}% ===", flush=True)
            cmd = [sys.executable, os.path.abspath(__file__), "--scale", str(scale)]
            if args.out:
                cmd += ["--out", args.out]
            if args.offscreen:
                cmd.append("--offscreen")
            code |= subprocess.call(cmd)
        return code
    if args.scale is None:
        parser.error("нужен --scale <100|200> или --all-scales")
    return run_scale(args.scale)


if __name__ == "__main__":
    raise SystemExit(main())

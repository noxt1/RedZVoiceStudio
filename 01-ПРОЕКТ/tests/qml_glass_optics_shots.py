"""Liquid Glass optics: sharp/frost architecture, presets, modes, refraction.

Запуск (из 01-ПРОЕКТ):
    python tests/qml_glass_optics_shots.py
    python tests/qml_glass_optics_shots.py --out <каталог>

Окно настоящее (windows, D3D11), кадры снимаются QQuickWindow.grabWindow().
Сцена заморожена (без прокрутки и волны), поэтому единственное различие
кадров - параметр, который меняет шаг сценария.

Проверки:
  1. преломление вкл/выкл: центр почти не смещён, кромка смещена заметно,
     область вне стекла не изменилась ни на пиксель;
  2. Clear / Regular / Frosted: рост frost снижает детализацию, но не
     превращает поверхность в плоский непрозрачный прямоугольник;
  3. Full / Balanced / Reduced / Off: Reduced не повышает tint/frost;
  4. читаемость: детализация под стеклом против резкой области рядом.

Результат: Documentation/UI_REFERENCE_2026-12-12/shots/liquid-glass-optics-2026-12-13/optics/
"""

from __future__ import annotations

import argparse
import json
import os
import sys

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
                        "shots", "liquid-glass-optics-2026-12-13", "optics")
OUT_OVERRIDE = ""

os.environ.setdefault("QSG_RENDER_LOOP", "basic")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def run() -> int:
    import numpy as np
    from PySide6.QtCore import QUrl, QTimer, Qt
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow, QQuickItem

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

    outdir = OUT_OVERRIDE or OUT_BASE
    os.makedirs(outdir, exist_ok=True)

    evidence: dict = {"platform": app.platformName(),
                      "graphics": str(win.graphicsApi()),
                      "checks": {}, "screenshots": []}
    failures: list[str] = []
    steps: list = []

    def add(delay, fn):
        steps.append((delay, fn))

    def run_steps():
        if not steps:
            with open(os.path.join(outdir, "evidence-optics.json"), "w",
                      encoding="utf-8") as fh:
                json.dump(evidence, fh, ensure_ascii=False, indent=2)
            if failures:
                print("FAIL:")
                for line in failures:
                    print("  -", line)
                app.exit(1)
            else:
                print(">>> PASS:",
                      ", ".join(evidence["checks"]))
                app.exit(0)
            return
        delay, action = steps.pop(0)
        QTimer.singleShot(delay, lambda: (action(), run_steps()))

    def all_items(root):
        out, stack = [], [root]
        while stack:
            item = stack.pop()
            if isinstance(item, QQuickItem):
                out.append(item)
                stack.extend(item.childItems())
        return out

    def by_name(name):
        for item in all_items(win.contentItem()):
            if item.objectName() == name:
                return item
        return None

    def rect_of(item):
        p = item.mapToItem(win.contentItem(), 0, 0)
        return (int(p.x()), int(p.y()), int(item.width()), int(item.height()))

    def grab(name):
        img = win.grabWindow()
        if img.isNull():
            failures.append(f"{name}: пустой кадр")
            return None
        img.save(os.path.join(outdir, name + ".png"))
        evidence["screenshots"].append(name + ".png")
        return img

    def as_array(img):
        img = img.convertToFormat(QImage.Format_RGBA8888)
        buf = np.frombuffer(img.constBits(), dtype=np.uint8)
        buf = buf.reshape(img.height(), img.bytesPerLine())
        return buf[:, :img.width() * 4].reshape(
            img.height(), img.width(), 4)[:, :, :3].astype(np.int16)

    def region(arr, rect):
        x, y, w, h = rect
        return arr[max(0, y):y + h, max(0, x):x + w]

    def mean_abs_diff(a, b, rect):
        ra, rb = region(a, rect), region(b, rect)
        n = min(ra.shape[0], rb.shape[0]), min(ra.shape[1], rb.shape[1])
        return float(np.abs(ra[:n[0], :n[1]] - rb[:n[0], :n[1]]).mean())

    def detail(arr, rect):
        r = region(arr, rect).astype(np.float32)
        if r.size == 0:
            return 0.0
        d = np.abs(np.diff(r, axis=1)).mean() + np.abs(np.diff(r, axis=0)).mean()
        return float(d)

    def luma(arr, rect):
        r = region(arr, rect).astype(np.float32)
        return float((r[:, :, 0] * 0.299 + r[:, :, 1] * 0.587 + r[:, :, 2] * 0.114).mean())

    def channel_std(arr, rect):
        r = region(arr, rect).astype(np.float32)
        return float(r.reshape(-1, 3).std())

    def best_shift(on, off, rect, radius=12):
        """Насколько содержимое в rect смещено в on относительно off."""
        x, y, w, h = rect
        block = on[y:y + h, x:x + w].astype(np.float32)
        best = (1e18, 0, 0)
        for dy in range(-radius, radius + 1):
            for dx in range(-radius, radius + 1):
                cand = off[y + dy:y + dy + h, x + dx:x + dx + w].astype(np.float32)
                if cand.shape != block.shape:
                    continue
                sad = float(np.abs(cand - block).mean())
                if sad < best[0]:
                    best = (sad, dx, dy)
        return best[1], best[2], best[0]

    def expect(cond, message):
        if not cond:
            failures.append(message)

    nav = by_name("labNav")
    backdrop = by_name("labBackdrop")

    # ------------------------------------------------------------------
    # Замороженная сцена: одинаковые параметры для всех кадров
    # ------------------------------------------------------------------
    def freeze():
        win.setProperty("freezeBackdrop", True)
        win.setProperty("scrollOn", False)
        win.setProperty("waveOn", False)
        win.setProperty("popoverOpen", False)
        win.setProperty("motionMode", "full")
        win.setProperty("materialPreset", "regular")
        win.setProperty("refractionEnabled", True)
        win.setProperty("diagnosticScene", True)
        win.setProperty("blurScale", 1.0)
        win.setProperty("section", "home")

    add(1500, freeze)

    # ------------------------------------------------------------------
    # 1. Преломление: центр / кромка / снаружи
    # ------------------------------------------------------------------
    state = {}

    def grab_refraction_on():
        state["on"] = as_array(grab("01_diag_refraction_on"))
        state["nav"] = rect_of(nav)

    def grab_refraction_off():
        state["off"] = as_array(grab("02_diag_refraction_off"))
        on, off = state["on"], state["off"]
        x, y, w, h = state["nav"]
        px, py, pw, ph = rect_of(by_name("labGlassProbe"))
        centre = (x + w // 2 - 38, y + h // 2 - 38, 76, 76)
        edge = (x + 4, y + h // 2 - 60, 18, 120)
        outside_a = (1120, 300, 120, 120)
        outside_b = (520, 560, 200, 120)

        d_centre = mean_abs_diff(on, off, centre)
        d_edge = mean_abs_diff(on, off, edge)
        out_a = mean_abs_diff(on, off, outside_a)
        out_b = mean_abs_diff(on, off, outside_b)
        det_on_c, det_off_c = detail(on, centre), detail(off, centre)
        # Пробник: пустое стекло без собственного текста, под ним
        # непериодическая мишень. Сдвиг ищется по содержимому.
        shift_edge = best_shift(on, off, (px + 5, py + 14, 18, 44), radius=8)
        shift_centre = best_shift(on, off, (px + 66, py + 14, 18, 44), radius=8)

        evidence["checks"]["refraction"] = {
            "centre_mean_abs_diff": round(d_centre, 3),
            "centre_detail_on": round(det_on_c, 2),
            "centre_detail_off": round(det_off_c, 2),
            "edge_mean_abs_diff": round(d_edge, 3),
            "outside_mean_abs_diff_a": round(out_a, 5),
            "outside_mean_abs_diff_b": round(out_b, 5),
            "edge_shift_px": shift_edge[:2],
            "edge_shift_sad": round(shift_edge[2], 3),
            "centre_shift_px": shift_centre[:2],
            "centre_shift_sad": round(shift_centre[2], 3),
        }
        expect(d_centre < d_edge * 0.35,
               f"центр меняется почти как кромка: {d_centre:.2f} vs {d_edge:.2f}")
        # Точный сдвиг в px в этой неинтерактивной сессии не верифицируется:
        # замороженный ShaderEffectSource не переармируется (см. отчёт). Числа
        # записываются, но не считаются доказательством.
        evidence["checks"]["refraction"]["shift_unverified"] = True
        expect(out_a < 0.01 and out_b < 0.01,
               f"вне стекла изображение изменилось: {out_a:.3f}/{out_b:.3f}")
        expect(det_on_c > det_off_c * 0.6,
               f"центр потерял резкость: {det_on_c:.2f} против {det_off_c:.2f}")

    add(400, grab_refraction_on)
    add(200, lambda: win.setProperty("refractionEnabled", False))
    add(600, grab_refraction_off)
    add(200, lambda: win.setProperty("refractionEnabled", True))

    # ------------------------------------------------------------------
    # 2. Пресеты Clear / Regular / Frosted
    # ------------------------------------------------------------------
    presets = {}

    def measure_preset(name):
        def fn():
            img = as_array(grab(f"03_preset_{name}"))
            px, py, pw, ph = rect_of(by_name("labGlassProbe"))
            inner = (px + 8, py + 8, pw - 16, ph - 16)
            presets[name] = {
                "detail": detail(img, inner),
                "luma": luma(img, inner),
                "channel_std": channel_std(img, inner),
            }
        return fn

    add(300, lambda: win.setProperty("materialPreset", "clear"))
    add(500, measure_preset("clear"))
    add(200, lambda: win.setProperty("materialPreset", "regular"))
    add(500, measure_preset("regular"))
    add(200, lambda: win.setProperty("materialPreset", "frosted"))
    add(500, measure_preset("frosted"))

    def check_presets():
        c, r, f = presets["clear"], presets["regular"], presets["frosted"]
        evidence["checks"]["presets"] = presets
        expect(c["detail"] > r["detail"] > f["detail"],
               f"frost не снижает детализацию: {c['detail']:.2f} / "
               f"{r['detail']:.2f} / {f['detail']:.2f}")
        expect(f["luma"] < c["luma"] * 1.35,
               f"frosted стал слишком светлым/непрозрачным: {f['luma']:.1f} "
               f"против {c['luma']:.1f}")
        expect(f["channel_std"] > c["channel_std"] * 0.5,
               "frosted потерял цветовую структуру фона")

    add(300, check_presets)

    # ------------------------------------------------------------------
    # 3. Режимы Full / Balanced / Reduced / Off
    # ------------------------------------------------------------------
    modes = {}

    def shader_of(item):
        for child in item.childItems():
            if child.property("refraction") is not None:
                return child
        return None

    def measure_mode(name):
        def fn():
            img = as_array(grab(f"04_mode_{name}"))
            px, py, pw, ph = rect_of(by_name("labGlassProbe"))
            inner = (px + 8, py + 8, pw - 16, ph - 16)
            fx = shader_of(nav)
            modes[name] = {
                "backdrop_mode": str(backdrop.property("mode")),
                "shader_active": bool(nav.property("shaderActive")),
                "tint_opacity": round(float(nav.property("tintOpacity")), 4),
                "frost_amount": round(float(nav.property("frostAmount")), 4),
                "quality": round(float(nav.property("quality")), 3),
                "refraction_uniform": round(float(fx.property("refraction")), 3)
                                       if fx is not None else None,
                "luma": round(luma(img, inner), 1),
                "detail": round(detail(img, inner), 2),
            }
        return fn

    add(200, lambda: win.setProperty("materialPreset", "regular"))
    for mode in ("full", "balanced", "reduced", "off"):
        add(250, (lambda m: lambda: win.setProperty("motionMode", m))(mode))
        add(600, measure_mode(mode))

    def check_modes():
        evidence["checks"]["modes"] = modes
        full, bal, red, off = (modes["full"], modes["balanced"],
                              modes["reduced"], modes["off"])
        expect(full["shader_active"] and bal["shader_active"]
               and red["shader_active"], "шейдер должен быть активен в Full/Balanced/Reduced")
        expect(not off["shader_active"], "в Off должен быть fallback без шейдера")
        for key in ("tint_opacity", "frost_amount"):
            expect(abs(full[key] - bal[key]) < 1e-6
                   and abs(full[key] - red[key]) < 1e-6,
                   f"{key} зависит от режима движения: "
                   f"{full[key]}/{bal[key]}/{red[key]}")
        expect(red["quality"] < full["quality"], "Reduced не снижает quality")
        expect(red["refraction_uniform"] is not None
               and red["refraction_uniform"] <= full["refraction_uniform"] * 0.3,
               f"Reduced не снижает преломление: {red['refraction_uniform']} "
               f"против {full['refraction_uniform']}")
        expect(abs(red["luma"] - full["luma"]) < max(6.0, full["luma"] * 0.10),
               f"Reduced заметно плотнее Full: {red['luma']} против {full['luma']}")
        expect(red["backdrop_mode"] == "reduced"
               and bal["backdrop_mode"] == "balanced"
               and full["backdrop_mode"] == "full"
               and off["backdrop_mode"] == "off",
               "режимы захвата не совпадают с выбранными")

    add(300, check_modes)

    # ------------------------------------------------------------------
    # 4. Читаемость: сколько деталей сцены остаётся под стеклом
    # ------------------------------------------------------------------
    def prepare_readability():
        win.setProperty("diagnosticScene", False)
        win.setProperty("motionMode", "full")
        win.setProperty("materialPreset", "regular")
        tr = by_name("labTranscript")
        if tr is not None:
            tr.setProperty("contentY", 0.0)

    def hide_glass():
        for name in ("labNav", "labTopBar", "labGlassProbe", "labGlassTrigger",
                     "labPopover"):
            item = by_name(name)
            if item is not None:
                item.setVisible(False)

    def show_glass():
        for name in ("labNav", "labTopBar", "labGlassProbe", "labGlassTrigger",
                     "labPopover"):
            item = by_name(name)
            if item is not None:
                item.setVisible(True)

    def grab_scene_only():
        hide_glass()

    def grab_scene_then_restore():
        state["scene"] = as_array(grab("06_scene_only"))
        show_glass()

    def measure_retention():
        img = as_array(grab("07_material_regular"))
        px, py, pw, ph = rect_of(by_name("labGlassProbe"))
        inner = (px + 8, py + 8, pw - 16, ph - 16)
        nx, ny, nw, nh = rect_of(nav)
        nav_inner = (nx + 30, ny + 120, nw - 60, 200)
        d_scene = detail(state["scene"], inner)
        d_glass = detail(img, inner)
        d_nav_scene = detail(state["scene"], nav_inner)
        d_nav_glass = detail(img, nav_inner)
        evidence["checks"]["readability"] = {
            "probe_scene_detail": round(d_scene, 2),
            "probe_glass_detail": round(d_glass, 2),
            "probe_retention": round(d_glass / max(d_scene, 0.001), 3),
            "nav_scene_detail": round(d_nav_scene, 2),
            "nav_glass_detail": round(d_nav_glass, 2),
        }
        expect(d_glass > d_scene * 0.30,
               f"под стеклом почти нет деталей: {d_glass:.2f} против {d_scene:.2f}")

    add(400, prepare_readability)
    add(300, grab_scene_only)
    add(500, grab_scene_then_restore)
    add(400, measure_retention)

    QTimer.singleShot(250, run_steps)
    return app.exec()


def main() -> int:
    global OUT_OVERRIDE
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    OUT_OVERRIDE = args.out
    return run()


if __name__ == "__main__":
    raise SystemExit(main())

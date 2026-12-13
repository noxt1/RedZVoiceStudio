"""Liquid Glass performance: p50/p95 кадра для none / one / all поверхностей,
Full и Balanced, 100 % и 200 % масштаб.

Запуск (из 01-ПРОЕКТ):
    python tests/qml_glass_perf.py --scale 100
    python tests/qml_glass_perf.py --all-scales

Метод тот же, что в qml_glass_lab_shots.py: время одного синхронного рендера
окна через QQuickWindow.grabWindow(), 5 прогревов + 30 замеров. Это стоимость
кадра окна, а не FPS; сравнивать можно только между режимами в одном прогоне.

Результат: Documentation/UI_REFERENCE_2026-12-12/shots/liquid-glass-optics-2026-12-13/perf/
           perf-scale-<n>.json + perf-scale-<n>.txt
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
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
                        "shots", "liquid-glass-optics-2026-12-13", "perf")

os.environ.setdefault("QSG_RENDER_LOOP", "basic")
os.environ.setdefault("QT_LOGGING_RULES", "*.debug=false")

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

SAMPLES = 30
WARMUP = 5


def run_scale(scale: int) -> int:
    import time
    import numpy as np
    from PySide6.QtCore import QUrl, QTimer, Qt
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow, QQuickItem

    os.environ["QT_SCALE_FACTOR"] = str(scale / 100.0)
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

    surfaces = {n: by_name(n) for n in
                ("labNav", "labTopBar", "labGlassProbe", "labGlassTrigger",
                 "labPopover")}

    def show_only(names):
        for name, item in surfaces.items():
            if item is not None:
                item.setVisible(name in names)
        win.setProperty("popoverOpen", "labPopover" in names)

    def texture_info():
        info = {}
        for src_name in ("labBackdrop", "labPopoverBackdrop"):
            src = by_name(src_name)
            if src is None:
                continue
            for key in ("captureTexture", "frostTexture"):
                tex = src.property(key)
                if tex is None:
                    continue
                size = tex.property("textureSize")
                info[f"{src_name}.{key}"] = [int(size.width()), int(size.height())]
        return info

    def measure():
        for _ in range(WARMUP):
            win.grabWindow()
        samples = []
        for _ in range(SAMPLES):
            t0 = time.perf_counter()
            win.grabWindow()
            samples.append((time.perf_counter() - t0) * 1000.0)
        arr = np.array(samples)
        return {"p50_ms": round(float(np.percentile(arr, 50)), 3),
                "p95_ms": round(float(np.percentile(arr, 95)), 3),
                "mean_ms": round(float(arr.mean()), 3),
                "min_ms": round(float(arr.min()), 3),
                "max_ms": round(float(arr.max()), 3),
                "samples": SAMPLES}

    results = {"scale": scale, "samples": SAMPLES,
               "textures": {}, "targets": {}, "measurements": {}}
    steps = []

    def add(delay, fn):
        steps.append((delay, fn))

    def run_steps():
        if not steps:
            finish()
            return
        delay, action = steps.pop(0)
        QTimer.singleShot(delay, lambda: (action(), run_steps()))

    def scenario(name, names, mode):
        def fn():
            show_only(names)
            win.setProperty("motionMode", mode)
        return fn

    def record(name):
        def fn():
            results["measurements"][name] = measure()
            results["textures"][name] = texture_info()
        return fn

    def finish():
        outdir = OUT_BASE
        os.makedirs(outdir, exist_ok=True)
        path = os.path.join(outdir, f"perf-scale-{scale}.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False, indent=2)
        lines = [f"scale {scale}%  samples={SAMPLES}"]
        for name, row in results["measurements"].items():
            lines.append(f"  {name:<16} p50 {row['p50_ms']:>6} ms  "
                         f"p95 {row['p95_ms']:>6} ms  mean {row['mean_ms']:>6} ms")
        for name, tex in results["textures"].get("all_full", {}).items():
            lines.append(f"  texture {name}: {tex[0]}x{tex[1]}")
        text = "\n".join(lines)
        with open(os.path.join(outdir, f"perf-scale-{scale}.txt"), "w",
                  encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(text)
        app.exit(0)

    add(1800, lambda: None)
    for mode in ("full", "balanced"):
        for label, names in (("none", ()),
                             ("one", ("labNav",)),
                             ("all", ("labNav", "labTopBar", "labGlassProbe",
                                      "labGlassTrigger", "labPopover"))):
            add(250, scenario(label, names, mode))
            add(700, record(f"{label}_{mode}"))
    QTimer.singleShot(250, run_steps)
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", type=int, choices=[100, 200])
    parser.add_argument("--all-scales", action="store_true")
    args = parser.parse_args()
    if args.all_scales:
        code = 0
        for scale in (100, 200):
            print(f"=== scale {scale}% ===", flush=True)
            code |= subprocess.call([sys.executable, os.path.abspath(__file__),
                                     "--scale", str(scale)])
        return code
    if args.scale is None:
        parser.error("нужен --scale <100|200> или --all-scales")
    return run_scale(args.scale)


if __name__ == "__main__":
    raise SystemExit(main())

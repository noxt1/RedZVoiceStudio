"""Серия кадров главных анимационных сценариев (offscreen, без сборки).

Это «запись» движения там, где видеозахват недоступен автоматически:
переход между разделами, перетаскивание слайдера и смена режима движения
Full -> Reduced -> Off снимаются кадр за кадром через grabWindow().

Запуск:  python tests/qml_motion_frames.py [--out <каталог>]
Результат: <каталог>/<сценарий>_strip.png (раскадровка),
           <каталог>/<сценарий>.gif (анимированная запись, если есть Pillow).
"""

from __future__ import annotations

import argparse
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from tests.test_qml_interactions import (  # noqa: E402
    _require_gui_app, _shared_harness, _visual_all)

DEFAULT_OUT = os.path.join(ROOT, "Documentation", "UI_REFERENCE_2026-12-12",
                           "shots", "acceptance-2026-12-12", "recording")


def _qimage_to_pil(image):
    from PIL import Image
    from PySide6.QtCore import QBuffer, QIODevice

    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    return Image.open(io.BytesIO(bytes(buffer.data()))).convert("RGB")


def _save(frames, out_dir: str, name: str, gif_width: int = 800) -> dict:
    from PIL import Image

    os.makedirs(out_dir, exist_ok=True)
    images = [_qimage_to_pil(frame) for frame in frames]
    paths = {}
    if not images:
        return paths
    thumb_w = max(1, images[0].width // 3)
    thumb_h = max(1, images[0].height // 3)
    strip = Image.new("RGB", (thumb_w * len(images), thumb_h), "#060A18")
    for index, image in enumerate(images):
        strip.paste(image.resize((thumb_w, thumb_h)), (index * thumb_w, 0))
    strip_path = os.path.join(out_dir, f"{name}_strip.png")
    strip.save(strip_path)
    paths["strip"] = strip_path

    ratio = gif_width / images[0].width
    gif_frames = [image.resize((gif_width, int(images[0].height * ratio)))
                  for image in images]
    gif_path = os.path.join(out_dir, f"{name}.gif")
    gif_frames[0].save(gif_path, save_all=True, append_images=gif_frames[1:],
                      duration=120, loop=0)
    paths["gif"] = gif_path
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=DEFAULT_OUT)
    args = parser.parse_args()

    _require_gui_app()
    h = _shared_harness()
    h.state.setMotionEnabled(True)
    h.state.setMotionMode("full")
    h.state.syncEngineState("STOPPED")
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtTest import QTest

    def frames(count: int, delay: int = 25) -> list:
        out = []
        for _ in range(count):
            QTest.qWait(delay)
            out.append(h.window.grabWindow())
        return out

    results = {}

    # 1) Переход между разделами: слайд+фейд страницы.
    h.go("home")
    h.wait(500)
    h.window.setProperty("section", "settings")
    results["nav_transition"] = _save(frames(10, 30), args.out, "nav_transition")

    # 2) Слайдер: наведение -> нажатие -> перетаскивание -> отпускание.
    h.window.setProperty("section", "home")
    h.wait(500)
    sliders = _visual_all(
        h.window.contentItem(),
        lambda it: it.metaObject().className().startswith("AppSlider"))
    if sliders:
        slider = sliders[-1]
        track = _visual_all(
            slider, lambda it: it.objectName() == "sliderMouseArea")[0]
        captured = []
        QTest.mouseMove(h.window, h.point(track, 0.3), 10)
        captured += frames(2, 40)
        QTest.mousePress(h.window, Qt.LeftButton, Qt.NoModifier,
                         h.point(track, 0.3))
        captured += frames(2, 20)
        for fraction in (0.4, 0.5, 0.6, 0.7, 0.8):
            QTest.mouseMove(h.window, h.point(track, fraction), 10)
            captured += frames(1, 20)
        QTest.mouseRelease(h.window, Qt.LeftButton, Qt.NoModifier,
                           h.point(track, 0.8))
        captured += frames(2, 40)
        results["slider_drag"] = _save(captured, args.out, "slider_drag")

    # 3) Режимы движения: Full -> Reduced -> Off (фон замирает).
    captured = []
    for mode, enabled in (("full", True), ("reduced", True), ("off", False)):
        h.state.setMotionEnabled(enabled)
        if mode != "off":
            h.state.setMotionMode(mode)
        captured += frames(3, 120)
    results["motion_modes"] = _save(captured, args.out, "motion_modes")

    h.state.setMotionEnabled(True)
    h.state.setMotionMode("full")
    for name, paths in results.items():
        print(f"{name}: {paths.get('strip', '-')} | {paths.get('gif', 'нет GIF')}")
    return 0 if all("strip" in paths for paths in results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())

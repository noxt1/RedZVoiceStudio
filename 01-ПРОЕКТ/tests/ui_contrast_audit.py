"""Контраст текста на стеклянных поверхностях (WCAG 2.1, AA 4.5:1).

Читает цветовые токены из настоящего Theme.qml (не копию значений),
композитит полупрозрачные слои стекла над фоном страницы и считает
relative luminance / contrast ratio.

Запуск:  python tests/ui_contrast_audit.py
Код 1 — если обязательная пара ниже AA. Таблица печатается всегда:
её числа вносятся в TEST_RESULTS.md.
"""

from __future__ import annotations

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = next((p for p in os.listdir(ROOT) if p.startswith("01-")), "")
THEME = os.path.join(ROOT, BASE, "app", "qtapp", "qml", "Auraloom", "Theme.qml")

AA = 4.5
TOKEN_RE = re.compile(
    r'readonly\s+property\s+color\s+(\w+)\s*:\s*"(#[0-9A-Fa-f]{6,8})"')


def read_tokens() -> dict[str, str]:
    with open(THEME, encoding="utf-8") as fh:
        return dict(TOKEN_RE.findall(fh.read()))


def rgba(value: str) -> tuple[int, int, int, int]:
    h = value.lstrip("#")
    if len(h) == 8:
        return (int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16),
                int(h[0:2], 16))
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 255)


def over(top: str, bottom: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    r, g, b, a = rgba(top) if isinstance(top, str) else top
    alpha = a / 255.0
    return (round(r * alpha + bottom[0] * (1 - alpha)),
            round(g * alpha + bottom[1] * (1 - alpha)),
            round(b * alpha + bottom[2] * (1 - alpha)), 255)


def luminance(color) -> float:
    def channel(value: int) -> float:
        value /= 255.0
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    return (0.2126 * channel(color[0]) + 0.7152 * channel(color[1])
            + 0.0722 * channel(color[2]))


def contrast(fg, bg) -> float:
    hi, lo = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def main() -> int:
    tok = read_tokens()
    page_glow = rgba(tok["bgGlow"])
    page_mid = rgba("#070B1A")          # середина gradAppBg
    page_deep = rgba(tok["bgDeep"])
    sidebar = rgba(tok["sidebar"])
    card_top = over(tok["cardTop"], page_mid)
    card_bottom = over(tok["cardBottom"], page_mid)
    panel_top = over(tok["glassPanelTop"], page_mid)
    control = over(tok["glassControlFill"], card_top)
    input_fill = over(tok["glassInputFill"], card_top)

    surfaces = {
        "page glow": page_glow,
        "page mid": page_mid,
        "page deep": page_deep,
        "sidebar": sidebar,
        "card top": card_top,
        "card bottom": card_bottom,
        "panel top": panel_top,
        "control fill": control,
        "input fill": input_fill,
    }
    inks = ["textPrimary", "textSecondary", "textMuted", "textFaint"]

    failures = []
    print(f"{'ink':<14}{'surface':<14}{'ratio':>7}  AA")
    for ink in inks:
        fg = rgba(tok[ink])
        for name, surface in surfaces.items():
            ratio = contrast(fg, surface)
            ok = ratio >= AA
            if not ok:
                failures.append(f"{ink} on {name}: {ratio:.2f}")
            print(f"{ink:<14}{name:<14}{ratio:>7.2f}  {'PASS' if ok else 'FAIL'}")

    # Подпись на акцентной заливке (не стекло, но тот же AA-критерий).
    ratio = contrast(rgba(tok["accentInk"]), rgba(tok["accentPrimaryFill"]))
    ok = ratio >= AA
    if not ok:
        failures.append(f"accentInk on accentPrimaryFill: {ratio:.2f}")
    print(f"{'accentInk':<14}{'primary fill':<14}{ratio:>7.2f}  "
          f"{'PASS' if ok else 'FAIL'}")

    if failures:
        print("\nFAIL: " + "; ".join(failures))
        return 1
    print("\nPASS: все обязательные пары >= 4.5:1")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Визуальный стиль Setup — те же токены, что в QML-теме Auraloom."""

from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

BG = "#050819"
SURFACE = "#0B0F2A"
SURFACE2 = "#161D48"
BORDER = "#252C55"
BORDER_STRONG = "#333C6E"
ACCENT = "#8B5CF6"
ACCENT_BRIGHT = "#B79CFF"
TEXT = "#F2F5FF"
TEXT2 = "#AEB6DE"
MUTED = "#7C86B4"
SUCCESS = "#34D399"
WARNING = "#FBBF24"
DANGER = "#F87171"

STYLE = f"""
QWidget {{
    background: {BG};
    color: {TEXT};
    font-family: "Segoe UI";
    font-size: 14px;
}}
QFrame#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 14px;
}}
QLabel#Title {{ font-size: 26px; font-weight: 600; color: {TEXT}; }}
QLabel#Subtitle {{ font-size: 15px; color: {TEXT2}; }}
QLabel#Muted {{ color: {MUTED}; font-size: 12px; }}
QLabel#Brand {{ font-size: 18px; font-weight: 700; color: {ACCENT_BRIGHT}; }}
QLabel#Pill {{
    background: {SURFACE2}; border: 1px solid {BORDER_STRONG};
    border-radius: 12px; padding: 4px 12px; color: {TEXT2};
}}
QPushButton {{
    background: {SURFACE2};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 9px 18px;
    color: {TEXT};
}}
QPushButton:hover {{ background: #242D66; }}
QPushButton:disabled {{ color: {MUTED}; }}
QPushButton#Primary {{
    background: {ACCENT};
    border: none;
    color: #0B0620;
    font-weight: 600;
}}
QPushButton#Primary:hover {{ background: {ACCENT_BRIGHT}; }}
QPushButton#Danger {{
    background: transparent; border: 1px solid {DANGER}; color: {DANGER};
}}
QLineEdit {{
    background: {SURFACE2}; border: 1px solid {BORDER_STRONG};
    border-radius: 8px; padding: 8px 10px; color: {TEXT};
}}
QCheckBox {{ color: {TEXT2}; }}
QProgressBar {{
    background: {SURFACE2}; border: 1px solid {BORDER};
    border-radius: 8px; height: 18px; text-align: center; color: {TEXT2};
}}
QProgressBar::chunk {{
    background: {ACCENT}; border-radius: 7px;
}}
QPlainTextEdit {{
    background: #070B22; border: 1px solid {BORDER};
    border-radius: 8px; color: {TEXT2};
}}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BG))
    palette.setColor(QPalette.Base, QColor(SURFACE))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.WindowText, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor(SURFACE2))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.HighlightedText, QColor("#0B0620"))
    app.setPalette(palette)
    # Segoe UI есть на Windows 10 и 11; Variable Display — не везде.
    font = QFont("Segoe UI")
    font.setPointSize(10)
    app.setFont(font)

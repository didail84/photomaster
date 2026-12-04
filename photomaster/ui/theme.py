"""Thème clair / sombre."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette, QGuiApplication
from PySide6.QtWidgets import QApplication

ACCENT = "#2e7d5b"


def system_is_dark() -> bool:
    try:
        return QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark
    except Exception:
        return False


def apply_theme(app: QApplication, mode: str = "system"):
    dark = system_is_dark() if mode == "system" else (mode == "dark")
    app.setStyle("Fusion")
    pal = QPalette()
    if dark:
        base, alt, text, window, button = "#1e1f22", "#26282c", "#e6e6e6", "#2b2d31", "#33363b"
        mid = "#44474d"
    else:
        base, alt, text, window, button = "#ffffff", "#f4f5f7", "#1d1f23", "#eef0f2", "#f7f8f9"
        mid = "#c9ccd1"
    pal.setColor(QPalette.Window, QColor(window))
    pal.setColor(QPalette.WindowText, QColor(text))
    pal.setColor(QPalette.Base, QColor(base))
    pal.setColor(QPalette.AlternateBase, QColor(alt))
    pal.setColor(QPalette.Text, QColor(text))
    pal.setColor(QPalette.Button, QColor(button))
    pal.setColor(QPalette.ButtonText, QColor(text))
    pal.setColor(QPalette.ToolTipBase, QColor(alt))
    pal.setColor(QPalette.ToolTipText, QColor(text))
    pal.setColor(QPalette.Highlight, QColor(ACCENT))
    pal.setColor(QPalette.HighlightedText, QColor("#ffffff"))
    pal.setColor(QPalette.PlaceholderText, QColor("#8a8f98"))
    pal.setColor(QPalette.Mid, QColor(mid))
    pal.setColor(QPalette.Link, QColor(ACCENT))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#888888"))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#888888"))
    app.setPalette(pal)
    app.setProperty("pm_dark", dark)
    app.setStyleSheet(f"""
        QToolBar {{ spacing: 6px; padding: 4px; border: none; }}
        QToolButton {{ padding: 4px 8px; border-radius: 6px; }}
        QToolButton:hover {{ background: {mid}; }}
        QLineEdit#search {{ padding: 7px 10px; border-radius: 16px; border: 1px solid {mid};
                            background: {base}; font-size: 14px; min-width: 380px; }}
        QLineEdit#search:focus {{ border: 2px solid {ACCENT}; }}
        QPushButton#chip {{ border: 1px solid {ACCENT}; border-radius: 11px; padding: 2px 10px;
                            background: transparent; color: {text}; }}
        QPushButton#chip:hover {{ background: {ACCENT}; color: white; }}
        QPushButton#primary {{ background: {ACCENT}; color: white; border: none; border-radius: 6px;
                               padding: 6px 14px; font-weight: bold; }}
        QPushButton#primary:hover {{ background: #3a9a71; }}
        QTreeWidget, QListWidget, QListView, QTableWidget {{ border: none; }}
        QTabWidget::pane {{ border: none; }}
        QTabBar::tab {{ padding: 7px 16px; }}
        QLabel#understood {{ color: #8a8f98; font-style: italic; }}
        QLabel#h2 {{ font-size: 15px; font-weight: bold; }}
        QFrame#card {{ border: 1px solid {mid}; border-radius: 8px; background: {alt}; }}
    """)
    return dark

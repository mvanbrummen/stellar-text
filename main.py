#!/usr/bin/env python3
"""Stellar Text — a lightweight, dark-themed text editor for Linux."""

import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from main_window import MainWindow
from version import APP_VERSION

APP_NAME = "Stellar Text"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ICON_PATH = os.path.join(BASE_DIR, "icons", "stellar-text.png")


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # consistent dark menus across platforms
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    if os.path.exists(ICON_PATH):
        app.setWindowIcon(QIcon(ICON_PATH))
    # Lets the desktop shell tie our windows to the installed .desktop entry.
    if hasattr(app, "setDesktopFileName"):
        app.setDesktopFileName("stellar-text")

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
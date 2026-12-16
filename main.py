#!/usr/bin/env python3
"""Stellar Text — a lightweight, dark-themed text editor for Linux."""

import sys

from PySide6.QtWidgets import QApplication

from main_window import MainWindow

APP_NAME = "Stellar Text"


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # consistent dark menus across platforms
    app.setApplicationName(APP_NAME)

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
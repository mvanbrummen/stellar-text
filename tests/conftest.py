"""Shared fixtures for Stellar Text's test suite.

The suite runs Qt offscreen (no display needed) and gives every test an
isolated session file inside pytest's tmp_path, so the real
``~/.local/share/stellar-text/session.json`` is never touched (see the
``STELLAR_SESSION_FILE`` override in session.py).
"""

import os

# Must happen before any QApplication is created: the platform plugin is
# chosen when the application instance is constructed, and conftest.py is
# imported before any test module.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from PySide6.QtWidgets import QApplication


@pytest.fixture(scope="session")
def qapp():
    """A single QApplication instance for the whole test run."""
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def session_file(tmp_path, monkeypatch):
    """Isolated STELLAR_SESSION_FILE for one test.

    MainWindow resolves the session path when it is constructed, so the
    override must be in place before any window is created.
    """
    path = str(tmp_path / "session.json")
    monkeypatch.setenv("STELLAR_SESSION_FILE", path)
    return path


@pytest.fixture
def window_factory(qapp, session_file):
    """Factory for MainWindows backed by an isolated session store.

    Every window created through the factory is closed (and deleted) when
    the test ends, so timers and session writes cannot leak between tests.
    """
    from main_window import MainWindow

    created = []

    def factory():
        win = MainWindow()
        created.append(win)
        return win

    yield factory
    for win in created:
        win.close()
        win.deleteLater()
    qapp.processEvents()


@pytest.fixture
def window(window_factory):
    """A single fresh MainWindow with an empty (isolated) session store."""
    return window_factory()
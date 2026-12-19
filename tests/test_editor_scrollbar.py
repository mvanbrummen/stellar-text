"""Tests for the editor's scrollbar setup (editor.py).

The vertical scrollbar is hidden on purpose: scrolling is handled by the
minimap (drag/click) plus the usual wheel and keyboard scrolling.  The
minimap reads and drives the editor's QScrollBar directly (minimap.py),
so hiding the widget must not break the scrollbar's value/range sync.
"""

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor

from editor import CodeEditor

LONG_TEXT = "\n".join(f"line {i}" for i in range(500))


def test_vertical_scrollbar_is_hidden(qapp):
    editor = CodeEditor()
    assert (editor.verticalScrollBarPolicy()
            == Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    # Only the vertical one is hidden; long lines still scroll sideways.
    assert (editor.horizontalScrollBarPolicy()
            == Qt.ScrollBarPolicy.ScrollBarAsNeeded)


def test_hidden_scrollbar_tracks_programmatic_scroll(qapp):
    """The minimap's drag/click sets the scrollbar value; that must stick
    even though the scrollbar widget is not shown."""
    editor = CodeEditor()
    editor.setPlainText(LONG_TEXT)
    scrollbar = editor.verticalScrollBar()

    assert scrollbar.maximum() > 0
    scrollbar.setValue(0)
    assert scrollbar.value() == 0
    scrollbar.setValue(scrollbar.maximum())
    assert scrollbar.value() == scrollbar.maximum()


def test_hidden_scrollbar_tracks_cursor(qapp):
    """Cursor-following scrolling (typing past the bottom, Ctrl+End) must
    keep the scrollbar value in sync so the minimap overlay follows.  The
    value is only asserted to track, not to hit the maximum exactly: Qt
    scrolls the minimum amount that makes the cursor visible."""
    editor = CodeEditor()
    editor.setPlainText(LONG_TEXT)
    scrollbar = editor.verticalScrollBar()
    assert scrollbar.value() == 0

    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.ensureCursorVisible()
    assert scrollbar.value() > 0
"""Code editor widget for Stellar Text.

Provides a QPlainTextEdit with a custom line-number gutter, current-line
highlighting, automatic indentation, Tab-inserts-spaces behaviour and
Pygments-backed syntax highlighting (see syntax_highlighter.py).
"""

import re

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF,
                           QPainter, QPalette, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from syntax_highlighter import StellarSyntaxHighlighter

# --- Colour palette (Sublime-ish dark) -------------------------------------
EDITOR_BG = QColor("#1e2127")
EDITOR_FG = QColor("#f8f8f2")
SELECTION_BG = QColor("#3e4451")
CURRENT_LINE_BG = QColor("#262b34")
# The gutter is a lighter panel (same tone as the minimap's viewport
# square) so it reads as clearly demarcated from the editing area.
GUTTER_BG = QColor("#303339")
GUTTER_FG = QColor("#8a919e")
GUTTER_CURRENT_FG = QColor("#a6accd")

TAB_WIDTH_SPACES = 4
MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 32

_INDENT_RE = re.compile(r"[ \t]*")


def preferred_monospace_font():
    """Return the first available common monospace font family."""
    available = set(QFontDatabase.families())
    for name in ("DejaVu Sans Mono", "Liberation Mono", "Ubuntu Mono",
                 "Noto Sans Mono", "Cascadia Mono", "Source Code Pro"):
        if name in available:
            return name
    return "Monospace"


class LineNumberArea(QWidget):
    """Widget painted to the left of the editor viewport."""

    def __init__(self, editor: "CodeEditor"):
        super().__init__(editor)
        self._editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self._editor.line_number_area_width(), 0)

    def paintEvent(self, event):
        self._editor.paint_line_number_area(event)


class CodeEditor(QPlainTextEdit):
    """The central text-editing widget."""

    def __init__(self, parent=None):
        super().__init__(parent)

        # Absolute path of the file this editor shows, or None if unsaved.
        self.file_path = None

        # Appearance -------------------------------------------------------
        font = QFont(preferred_monospace_font(), 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)

        palette = self.palette()
        palette.setColor(QPalette.ColorRole.Base, EDITOR_BG)
        palette.setColor(QPalette.ColorRole.Text, EDITOR_FG)
        palette.setColor(QPalette.ColorRole.Highlight, SELECTION_BG)
        palette.setColor(QPalette.ColorRole.HighlightedText, EDITOR_FG)
        self.setPalette(palette)

        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setFrameShape(QPlainTextEdit.Shape.NoFrame)
        self.setTabStopDistance(self._tab_stop_distance())

        # Line-number gutter ------------------------------------------------
        self._line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self._update_line_number_area_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._cursor_moved)
        self._update_line_number_area_width()

        # Syntax highlighting: Pygments-backed, enabled per language.  The
        # main window picks the language from the file extension when a file
        # is opened; the status-bar selector can override it at any time.
        self._highlighter = StellarSyntaxHighlighter(self.document())

    # -- Public API ---------------------------------------------------------

    @property
    def syntax_language(self) -> str:
        """Key of the active highlighting language.

        This is a Pygments alias (e.g. ``"python"``) or, for languages that
        are not in the curated list, the lexer's own name."""
        return self._highlighter.language

    def set_syntax_language(self, name: str):
        """Highlight the document as the given language.

        ``name`` is a Pygments alias (e.g. ``"python"``) or lexer name;
        unknown names fall back to plain text.  Re-highlights immediately."""
        self._highlighter.set_language(name)

    def increase_font_size(self):
        self._set_font_size(self.font().pointSize() + 1)

    def decrease_font_size(self):
        self._set_font_size(self.font().pointSize() - 1)

    def line_number_area_width(self) -> int:
        digits = max(3, len(str(self.blockCount())))
        char_width = self.fontMetrics().horizontalAdvance("9")
        return 16 + digits * char_width

    def paint_line_number_area(self, event):
        painter = QPainter(self._line_number_area)
        painter.fillRect(event.rect(), GUTTER_BG)

        current_line = self.textCursor().blockNumber()
        font_height = self.fontMetrics().height()

        block = self.firstVisibleBlock()
        number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block)
                    .translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                painter.setPen(GUTTER_CURRENT_FG if number == current_line
                               else GUTTER_FG)
                painter.drawText(
                    0, top, self._line_number_area.width() - 6, font_height,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    str(number + 1))
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            number += 1

    # -- Internal -----------------------------------------------------------

    def _tab_stop_distance(self) -> float:
        return QFontMetricsF(self.font()).horizontalAdvance(" ") * TAB_WIDTH_SPACES

    def _set_font_size(self, size: int):
        size = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, size))
        font = self.font()
        if font.pointSize() == size:
            return
        font.setPointSize(size)
        self.setFont(font)
        self.setTabStopDistance(self._tab_stop_distance())
        self._update_line_number_area_width()
        self._line_number_area.update()

    def _update_line_number_area_width(self, _=0):
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)
        self._line_number_area.updateGeometry()

    def _update_line_number_area(self, rect: QRect, dy: int):
        if dy:
            self._line_number_area.scroll(0, dy)
        self._line_number_area.update(
            0, rect.y(), self._line_number_area.width(), rect.height())

    def _cursor_moved(self):
        self._update_current_line_highlight()
        self._line_number_area.update()

    def _update_current_line_highlight(self):
        document = self.document()
        block = self.textCursor().block()
        start = block.position()
        # The last character position is characterCount() - 1.
        end = min(start + block.length(), document.characterCount() - 1)
        if end <= start:
            self.setExtraSelections([])
            return
        selection = QTextCursor(document)
        selection.setPosition(start)
        selection.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
        fmt = QTextCharFormat()
        fmt.setBackground(CURRENT_LINE_BG)
        extra = QTextEdit.ExtraSelection()
        extra.cursor = selection
        extra.format = fmt
        self.setExtraSelections([extra])

    def resizeEvent(self, event):
        super().resizeEvent(event)
        rect = self.contentsRect()
        self._line_number_area.setGeometry(
            rect.left(), rect.top(),
            self.line_number_area_width(), rect.height())

    def keyPressEvent(self, event):
        key = event.key()
        no_modifier = not event.modifiers()

        # Tab inserts four spaces.
        if key == Qt.Key.Key_Tab and no_modifier:
            self.insertPlainText(" " * TAB_WIDTH_SPACES)
            return

        # Enter keeps the indentation of the current line.
        if (key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and no_modifier):
            indent = _INDENT_RE.match(self.textCursor().block().text()).group()
            self.insertPlainText("\n" + indent)
            return

        super().keyPressEvent(event)
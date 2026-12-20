"""Code editor widget for Stellar Text.

Provides a QPlainTextEdit with a custom line-number gutter, current-line
highlighting, Sublime-style modified-line marks, automatic indentation,
Tab-inserts-spaces behaviour and Pygments-backed syntax highlighting (see
syntax_highlighter.py).
"""

import difflib
import re

from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF,
                           QPainter, QPalette, QTextCharFormat, QTextCursor)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from syntax_highlighter import StellarSyntaxHighlighter

# --- Colour palette (Sublime-ish dark) -------------------------------------
EDITOR_BG = QColor("#1e2127")
# The inactive side of a split window gets a slightly darker background so
# the two panes read as separate (Sublime-style); see pane.py.
INACTIVE_EDITOR_BG = QColor("#181b21")
EDITOR_FG = QColor("#f8f8f2")
SELECTION_BG = QColor("#3e4451")
CURRENT_LINE_BG = QColor("#262b34")
# The gutter is a lighter panel (same tone as the minimap's viewport
# square) so it reads as clearly demarcated from the editing area.
GUTTER_BG = QColor("#303339")
GUTTER_FG = QColor("#8a919e")
GUTTER_CURRENT_FG = QColor("#a6accd")
# Sublime-style modified-line mark: lines that differ from the version on
# disk are flagged with a thin orange bar on the right edge of the gutter.
MODIFIED_LINE_COLOR = QColor("#e5934a")
MODIFIED_LINE_WIDTH = 3

TAB_WIDTH_SPACES = 4
MIN_FONT_SIZE = 6
MAX_FONT_SIZE = 32
# The buffer is diffed against its on-disk baseline this long after the last
# edit, so bursts of typing cost one diff instead of one per keystroke.
DIFF_DEBOUNCE_MS = 250
# Documents larger than this are not diffed: showing no marks beats a
# stalled UI in huge files (cf. MAX_HIGHLIGHT_CHARS in syntax_highlighter).
MAX_DIFF_CHARS = 256 * 1024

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

        # Character encoding the buffer's text was decoded with (see
        # main_window._read_text_file); new buffers default to utf-8.
        self.encoding = "utf-8"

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

        # Vertical scrolling is handled by the minimap (drag/click) plus
        # the usual wheel and keyboard scrolling, so the scrollbar itself
        # is hidden.  The QScrollBar object still exists and stays in sync,
        # which is what the minimap reads and drives (minimap.py).
        self.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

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

        # Modified-line marks ------------------------------------------------
        # Lines that differ from the version on disk get a thin orange bar
        # on the right edge of the gutter (Sublime-style).  The baseline is
        # the text the buffer was loaded from or last saved as; unsaved
        # buffers have no baseline and therefore never show marks.  The diff
        # runs a moment after editing stops, so bursts of edits cost one
        # pass instead of one per keystroke.
        self._baseline_text = None
        self._modified_lines = set()
        self._diff_timer = QTimer(self)
        self._diff_timer.setSingleShot(True)
        self._diff_timer.setInterval(DIFF_DEBOUNCE_MS)
        self._diff_timer.timeout.connect(self._recompute_modified_lines)
        self.document().contentsChanged.connect(self._schedule_diff)

    # -- Public API ---------------------------------------------------------

    @property
    def syntax_language(self) -> str:
        """Key of the active highlighting language.

        This is a Pygments alias (e.g. ``"python"``) or, for languages that
        are not in the curated list, the lexer's own name."""
        return self._highlighter.language

    def setPlainText(self, text: str):
        """Replace the buffer text and mark the document modified.

        Workaround for a Qt 6.12.1 inconsistency: there,
        ``QPlainTextEdit.setPlainText()`` leaves ``isModified()`` False
        while ``QTextDocument.setPlainText()`` marks the document
        modified.  Restoring the document semantics means a buffer built
        with setPlainText reports itself dirty (as a real edit does), so
        the session contract — dirty buffers keep their session copy on
        restore — works however the text got there.  Callers loading a
        file from disk clear the flag explicitly afterwards (see
        ``MainWindow._add_editor``)."""
        super().setPlainText(text)
        self.document().setModified(True)

    def set_syntax_language(self, name: str):
        """Highlight the document as the given language.

        ``name`` is a Pygments alias (e.g. ``"python"``) or lexer name;
        unknown names fall back to plain text.  Re-highlights immediately."""
        self._highlighter.set_language(name)

    def set_baseline_text(self, text):
        """Set the on-disk baseline the modified-line marks compare against.

        ``None`` (unsaved buffers, or a file that no longer exists) disables
        the marks entirely.  The main window calls this when a file is
        opened, after a successful save and when a session is restored.
        The marks update immediately: a baseline change is a deliberate
        action, not a burst of typing, so there is nothing to debounce."""
        self._baseline_text = text
        self._recompute_modified_lines()

    def set_selection_case(self, case: str):
        """Convert the selected text to upper or lower case.

        ``case`` is ``"upper"`` or ``"lower"``; any other value — and an
        empty selection — is a no-op.  The converted text stays selected,
        and the whole conversion is a single undo step."""
        if case not in ("upper", "lower"):
            return
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return
        start = cursor.selectionStart()
        text = cursor.selectedText()
        converted = text.upper() if case == "upper" else text.lower()
        if converted == text:
            return
        cursor.beginEditBlock()
        cursor.removeSelectedText()
        cursor.insertText(converted)
        cursor.endEditBlock()
        # Keep the converted text selected.  Character offsets stay valid
        # even when the conversion changes the text's length (e.g. ß → SS).
        # textCursor() is a detached copy, so commit it back to the widget.
        cursor.setPosition(start)
        cursor.setPosition(start + len(converted),
                           QTextCursor.MoveMode.KeepAnchor)
        self.setTextCursor(cursor)

    def set_word_wrap(self, enabled: bool):
        """Wrap the buffer's lines to the editor's current width.

        On: the widget-width wrap mode — lines wrap at the editor
        widget's own width, so the wrap width tracks the pane (or the
        window) as it is resized.  Off: no wrapping, and long lines
        scroll sideways instead.  Driven by the View → Word Wrap
        toggle in the main window."""
        self.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth if enabled
            else QPlainTextEdit.LineWrapMode.NoWrap)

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
                    6, top, self._line_number_area.width() - 12, font_height,
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    str(number + 1))
                if number in self._modified_lines:
                    # Modified-line mark: a thin orange bar flush with the
                    # right edge of the gutter, spanning the line's height.
                    painter.fillRect(
                        self._line_number_area.width() - MODIFIED_LINE_WIDTH,
                        top, MODIFIED_LINE_WIDTH, bottom - top,
                        MODIFIED_LINE_COLOR)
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

    def _schedule_diff(self):
        # Restart the debounce timer: the diff runs once editing stops, not
        # on every keystroke.
        self._diff_timer.start()

    def _recompute_modified_lines(self):
        """Recompute which block numbers differ from the baseline text.

        Runs from the debounce timer (after edits) and whenever the main
        window points the editor at a new baseline (open, save, restore).
        Lines that were inserted or replaced are marked; lines merely
        shifted by a deletion above them are not, and unsaved buffers (no
        baseline) never show marks."""
        modified = set()
        baseline = self._baseline_text
        if self.file_path is not None and baseline is not None:
            current = self.toPlainText()
            if (len(current) <= MAX_DIFF_CHARS
                    and len(baseline) <= MAX_DIFF_CHARS):
                matcher = difflib.SequenceMatcher(
                    a=baseline.splitlines(), b=current.splitlines(),
                    autojunk=False)
                for tag, _a1, _a2, b1, b2 in matcher.get_opcodes():
                    if tag != "equal":
                        # A pure deletion (b1 == b2) has nothing in the
                        # current document to mark.
                        modified.update(range(b1, b2))
        self._modified_lines = modified
        self._line_number_area.update()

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
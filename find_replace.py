"""Find & replace dialog for Stellar Text."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (QDialog, QGridLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout)

MAX_REPLACE_ALL = 100_000


class FindReplaceDialog(QDialog):
    """Non-modal find/replace bar bound to the editor currently in focus."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Find & Replace")
        self.setWindowModality(Qt.WindowModality.NonModal)
        self._editor = None

        self._find_edit = QLineEdit()
        self._find_edit.setPlaceholderText("Find…")
        self._replace_edit = QLineEdit()
        self._replace_edit.setPlaceholderText("Replace…")
        self._status = QLabel("")

        self._find_next_btn = QPushButton("Find Next")
        self._find_prev_btn = QPushButton("Find Prev")
        self._replace_btn = QPushButton("Replace")
        self._replace_all_btn = QPushButton("Replace All")
        self._close_btn = QPushButton("Close")

        self._find_next_btn.clicked.connect(self.find_next)
        self._find_prev_btn.clicked.connect(self.find_prev)
        self._replace_btn.clicked.connect(self.replace)
        self._replace_all_btn.clicked.connect(self.replace_all)
        self._close_btn.clicked.connect(self.close)
        self._find_edit.returnPressed.connect(self.find_next)
        self._replace_edit.returnPressed.connect(self.replace)

        layout = QGridLayout()
        layout.addWidget(QLabel("Find:"), 0, 0)
        layout.addWidget(self._find_edit, 0, 1)
        layout.addWidget(self._find_prev_btn, 0, 2)
        layout.addWidget(self._find_next_btn, 0, 3)
        layout.addWidget(QLabel("Replace:"), 1, 0)
        layout.addWidget(self._replace_edit, 1, 1)
        layout.addWidget(self._replace_btn, 1, 2)
        layout.addWidget(self._replace_all_btn, 1, 3)

        outer = QVBoxLayout(self)
        outer.addLayout(layout)
        outer.addWidget(self._status)
        outer.addWidget(self._close_btn, 0, Qt.AlignmentFlag.AlignRight)

    # -- Public API ---------------------------------------------------------

    def set_editor(self, editor):
        """Bind the dialog to an editor widget."""
        self._editor = editor
        self._set_status("")

    def set_show_replace(self, show: bool):
        self._replace_edit.setVisible(show)
        self._replace_btn.setVisible(show)
        self._replace_all_btn.setVisible(show)

    def set_search_text(self, text: str):
        self._find_edit.setText(text)

    # -- Internal -----------------------------------------------------------

    def _set_status(self, text: str):
        self._status.setText(text)

    def _search_text(self) -> str:
        return self._find_edit.text()

    def _doc_find(self, seek: int, backward: bool = False):
        """Find in the bound editor's document, seeking from `seek`."""
        doc = self._editor.document()
        if backward:
            return doc.find(self._search_text(), seek,
                            QTextDocument.FindFlag.FindBackward)
        return doc.find(self._search_text(), seek)

    def _apply_found(self, found):
        if found.isNull():
            return False
        self._editor.setTextCursor(found)
        return True

    def find_next(self):
        text = self._search_text()
        if not text or self._editor is None:
            return
        cursor = self._editor.textCursor()
        seek = (cursor.selectionEnd() if cursor.hasSelection()
                else cursor.position())
        if not self._apply_found(self._doc_find(seek)):
            if not self._apply_found(self._doc_find(0)):  # wrap around
                self._set_status(f"No matches for “{text}”")
                return
        self._set_status("")

    def find_prev(self):
        text = self._search_text()
        if not text or self._editor is None:
            return
        cursor = self._editor.textCursor()
        seek = (cursor.selectionStart() if cursor.hasSelection()
                else cursor.position())
        if not self._apply_found(self._doc_find(seek, backward=True)):
            end = self._editor.document().characterCount()
            if not self._apply_found(self._doc_find(end, backward=True)):
                self._set_status(f"No matches for “{text}”")
                return
        self._set_status("")

    def replace(self):
        text = self._search_text()
        if not text or self._editor is None:
            return
        cursor = self._editor.textCursor()
        if cursor.hasSelection() and cursor.selectedText() == text:
            cursor.insertText(self._replace_edit.text())
        self.find_next()

    def replace_all(self):
        text = self._search_text()
        if not text or self._editor is None:
            return
        count = 0
        seek = 0
        while count < MAX_REPLACE_ALL:
            found = self._doc_find(seek)
            if found.isNull():
                break
            self._editor.setTextCursor(found)
            cursor = self._editor.textCursor()
            cursor.insertText(self._replace_edit.text())
            count += 1
            seek = cursor.position()
        self._set_status(f"{count} replacement{'s' if count != 1 else ''}")
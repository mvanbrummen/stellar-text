"""Main application window for Stellar Text."""

import os

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QStackedWidget, QTabBar,
                               QVBoxLayout, QWidget)

from editor import CodeEditor
from find_replace import FindReplaceDialog
from minimap import MinimapWidget
from syntax_highlighter import StellarSyntaxHighlighter

APP_NAME = "Stellar Text"

STYLESHEET = """
QMainWindow, QStackedWidget {
    background: #1e2127;
}
QTabBar {
    background: #171a20;
}
QTabBar::tab {
    background: #21242c;
    color: #9aa0ae;
    padding: 6px 16px;
    border: none;
}
QTabBar::tab:selected {
    background: #1e2127;
    color: #f8f8f2;
    border-bottom: 2px solid #61afef;
}
QTabBar::tab:hover:!selected {
    color: #d7dae0;
}
QMenuBar {
    background: #171a20;
    color: #c5cad3;
}
QMenuBar::item:selected {
    background: #2c313a;
}
QMenu {
    background: #23262e;
    color: #c5cad3;
    border: 1px solid #101216;
}
QMenu::item:selected {
    background: #3a4150;
}
QStatusBar {
    background: #171a20;
    color: #8a919e;
}
QDialog {
    background: #23262e;
}
QDialog QLabel {
    color: #c5cad3;
}
QLineEdit {
    background: #1b1e24;
    color: #f8f8f2;
    border: 1px solid #3a4150;
    border-radius: 3px;
    padding: 4px 6px;
    selection-background-color: #3e4451;
}
QPushButton {
    background: #2c313a;
    color: #d7dae0;
    border: 1px solid #3a4150;
    border-radius: 3px;
    padding: 5px 12px;
}
QPushButton:hover {
    background: #3a4150;
}
QPushButton:pressed {
    background: #262b34;
}
"""


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1000, 700)
        self.setStyleSheet(STYLESHEET)

        # Tab bar spans the full width at the top; below it sits the page
        # area with the minimap (overview ruler) on the right, like
        # Sublime Text.
        self.tabs = QTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)

        self._pages = QStackedWidget()

        self._minimap = MinimapWidget()
        central = QWidget()
        vbox = QVBoxLayout(central)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(0)
        vbox.addWidget(self.tabs)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._pages, 1)
        row.addWidget(self._minimap)
        vbox.addLayout(row)
        self.setCentralWidget(central)

        self._find_dialog = FindReplaceDialog(self)

        self._line_column_label = QLabel("Ln 1, Col 1")
        self.statusBar().addPermanentWidget(self._line_column_label)

        self._create_actions()
        self._create_menus()

        # Start with a single empty document, like most editors.
        self.new_file()

    # -- Menu / actions ------------------------------------------------------

    def _create_actions(self):
        def action(text, shortcut, slot, shortcuts=None):
            act = QAction(text, self)
            if shortcuts:
                act.setShortcuts([QKeySequence(s) for s in shortcuts])
            elif shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(slot)
            return act

        self.act_new = action("New", "Ctrl+N", self.new_file)
        self.act_open = action("Open…", "Ctrl+O", self.open_file_dialog)
        self.act_save = action("Save", "Ctrl+S", self.save_file)
        self.act_save_as = action("Save As…", "Ctrl+Shift+S",
                                  self.save_file_as)
        self.act_close_tab = action("Close Tab", "Ctrl+W",
                                    self.close_current_tab)
        self.act_quit = action("Quit", "Ctrl+Q", self.close)

        self.act_undo = action("Undo", "Ctrl+Z",
                               lambda: self._call_editor("undo"))
        self.act_redo = action("Redo", "Ctrl+Y",
                               lambda: self._call_editor("redo"))
        self.act_cut = action("Cut", "Ctrl+X",
                              lambda: self._call_editor("cut"))
        self.act_copy = action("Copy", "Ctrl+C",
                               lambda: self._call_editor("copy"))
        self.act_paste = action("Paste", "Ctrl+V",
                                lambda: self._call_editor("paste"))
        self.act_select_all = action("Select All", "Ctrl+A",
                                     lambda: self._call_editor("selectAll"))
        self.act_find = action("Find…", "Ctrl+F",
                               lambda: self.show_find_replace(False))
        self.act_replace = action("Replace…", "Ctrl+H",
                                  lambda: self.show_find_replace(True))

        self.act_zoom_in = action("Increase Font Size", None,
                                  self._zoom_in,
                                  shortcuts=["Ctrl++", "Ctrl+="])
        self.act_zoom_out = action("Decrease Font Size", "Ctrl+-",
                                   self._zoom_out)

    def _create_menus(self):
        file_menu = self.menuBar().addMenu("&File")
        file_menu.addActions([self.act_new, self.act_open, self.act_save,
                              self.act_save_as])
        file_menu.addSeparator()
        file_menu.addActions([self.act_close_tab])
        file_menu.addSeparator()
        file_menu.addAction(self.act_quit)

        edit_menu = self.menuBar().addMenu("&Edit")
        edit_menu.addActions([self.act_undo, self.act_redo])
        edit_menu.addSeparator()
        edit_menu.addActions([self.act_cut, self.act_copy, self.act_paste,
                              self.act_select_all])
        edit_menu.addSeparator()
        edit_menu.addActions([self.act_find, self.act_replace])

        view_menu = self.menuBar().addMenu("&View")
        view_menu.addActions([self.act_zoom_in, self.act_zoom_out])

    # -- Editor helpers ------------------------------------------------------

    def _current_editor(self):
        return self._pages.currentWidget()

    def _call_editor(self, method_name: str):
        editor = self._current_editor()
        if editor is not None:
            getattr(editor, method_name)()

    def _add_editor(self, content: str = "", path: str = None) -> CodeEditor:
        editor = CodeEditor()
        editor.setPlainText(content)
        editor.document().setModified(False)
        editor.file_path = path
        StellarSyntaxHighlighter(editor.document())

        editor.cursorPositionChanged.connect(self._update_status_bar)
        editor.document().modificationChanged.connect(self._update_title)

        name = os.path.basename(path) if path else "Untitled"
        index = self._pages.addWidget(editor)
        self.tabs.addTab(name)
        self.tabs.setCurrentIndex(index)
        return editor

    def _tab_changed(self, _index):
        # Keep the page stack in sync with the tab bar, then refresh UI.
        self._pages.setCurrentIndex(_index)
        self._update_title()
        self._update_status_bar()
        self._minimap.set_editor(self._current_editor())
        # Keep an open find/replace bar bound to the newly focused editor.
        if self._find_dialog.isVisible():
            editor = self._current_editor()
            if editor is not None:
                self._find_dialog.set_editor(editor)

    def _update_title(self):
        editor = self._current_editor()
        if editor is None:
            self.setWindowTitle(APP_NAME)
            return
        name = os.path.basename(editor.file_path) if editor.file_path \
            else self.tabs.tabText(self.tabs.currentIndex())
        modified = "*" if editor.document().isModified() else ""
        self.setWindowTitle(f"{modified}{name} — {APP_NAME}")

    def _update_status_bar(self):
        editor = self._current_editor()
        if editor is None:
            return
        cursor = editor.textCursor()
        self._line_column_label.setText(
            f"Ln {cursor.blockNumber() + 1}, Col {cursor.columnNumber() + 1}")

    # -- File operations -----------------------------------------------------

    def new_file(self):
        self._add_editor()

    def open_file_dialog(self):
        start_dir = os.path.expanduser("~")
        editor = self._current_editor()
        if editor is not None and editor.file_path:
            start_dir = os.path.dirname(editor.file_path)
        path, _ = QFileDialog.getOpenFileName(
            self, "Open File", start_dir, "All Files (*)")
        if path:
            self.open_file(path)

    def open_file(self, path: str):
        if os.path.isdir(path):
            QMessageBox.critical(self, "Open File",
                                 f"“{path}” is a directory, not a file.")
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except UnicodeDecodeError:
            try:
                with open(path, "r", encoding="latin-1") as f:
                    content = f.read()
            except OSError as exc:
                self._file_error(path, exc)
                return
        except OSError as exc:
            self._file_error(path, exc)
            return
        self._add_editor(content, path)

    def save_file(self):
        editor = self._current_editor()
        if editor is None:
            return
        if editor.file_path:
            self._write_file(editor)
        else:
            self._save_as(editor)

    def save_file_as(self):
        editor = self._current_editor()
        if editor is not None:
            self._save_as(editor)

    def _save_as(self, editor: CodeEditor):
        start = editor.file_path or os.path.expanduser("~")
        path, _ = QFileDialog.getSaveFileName(
            self, "Save File As", start, "All Files (*)")
        if not path:
            return
        editor.file_path = path
        self.tabs.setTabText(self._pages.indexOf(editor),
                             os.path.basename(path))
        self._write_file(editor)

    def _write_file(self, editor: CodeEditor):
        try:
            with open(editor.file_path, "w", encoding="utf-8") as f:
                f.write(editor.toPlainText())
        except OSError as exc:
            self._file_error(editor.file_path, exc)
            return
        editor.document().setModified(False)
        self._update_title()

    def _file_error(self, path: str, exc: OSError):
        QMessageBox.critical(self, "File Error",
                             f"Could not access “{path}”:\n{exc}")

    # -- Tab operations ------------------------------------------------------

    def close_current_tab(self):
        index = self.tabs.currentIndex()
        if index >= 0:
            self.close_tab(index)

    def close_tab(self, index: int):
        editor = self._pages.widget(index)
        if editor is None:
            return
        if not self._confirm_discard(editor):
            return
        self.tabs.removeTab(index)
        self._pages.removeWidget(editor)
        editor.deleteLater()
        # removeTab() may have fired currentChanged() while the page stack
        # was still out of sync, so re-sync both widgets afterwards.
        new_index = self.tabs.currentIndex()
        self._pages.setCurrentIndex(new_index)
        self._tab_changed(new_index)

    def _confirm_discard(self, editor: CodeEditor) -> bool:
        if not editor.document().isModified():
            return True
        name = os.path.basename(editor.file_path) if editor.file_path \
            else "Untitled"
        answer = QMessageBox.question(
            self, "Unsaved Changes",
            f"“{name}” has unsaved changes. Save before closing?",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        if answer == QMessageBox.StandardButton.Save:
            self._pages.setCurrentWidget(editor)
            self.save_file()
            # If the save was cancelled or failed, treat as not confirmed.
            return not editor.document().isModified()
        if answer == QMessageBox.StandardButton.Discard:
            return True
        return False

    def closeEvent(self, event):
        for index in range(self._pages.count()):
            editor = self._pages.widget(index)
            if not self._confirm_discard(editor):
                event.ignore()
                return
        event.accept()

    # -- View ----------------------------------------------------------------

    def _zoom_in(self):
        editor = self._current_editor()
        if editor is not None:
            editor.increase_font_size()

    def _zoom_out(self):
        editor = self._current_editor()
        if editor is not None:
            editor.decrease_font_size()

    # -- Find / replace ------------------------------------------------------

    def show_find_replace(self, show_replace: bool):
        editor = self._current_editor()
        if editor is None:
            return
        self._find_dialog.set_editor(editor)
        self._find_dialog.set_show_replace(show_replace)
        if editor.textCursor().hasSelection():
            self._find_dialog.set_search_text(
                editor.textCursor().selectedText())
        self._find_dialog.show()
        self._find_dialog.raise_()
        self._find_dialog.activateWindow()
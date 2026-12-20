"""Main application window for Stellar Text."""

import os

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QIcon, QKeySequence
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QLabel,
                               QMainWindow, QMessageBox, QPushButton,
                               QSplitter, QStackedWidget, QVBoxLayout)

from commenting import toggle_comment
from editor import CodeEditor
from find_replace import FindReplaceDialog
from minimap import MINIMAP_WIDTH
from pane import EditorPane, NewTabTabBar
from session import SessionStore
from syntax_highlighter import (LANGUAGES, detect_language,
                                display_name_for)
from version import APP_VERSION

APP_NAME = "Stellar Text"

ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")


def _menu_icon(name: str) -> QIcon:
    """Return the bundled monochrome menu icon for *name* (``icons/*.svg``)."""
    return QIcon(os.path.join(ICON_DIR, name + ".svg"))

STYLESHEET = """
QMainWindow, QSplitter, QStackedWidget {
    background: #1e2127;
}
QSplitter::handle {
    background: #101216;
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
QComboBox {
    background: #21242c;
    color: #c5cad3;
    border: 1px solid #3a4150;
    border-radius: 3px;
    padding: 1px 6px;
}
QComboBox:hover {
    background: #2c313a;
}
QComboBox:pressed {
    background: #262b34;
}
QComboBox::drop-down {
    border: none;
    width: 16px;
}
QComboBox QAbstractItemView {
    background: #23262e;
    color: #c5cad3;
    border: 1px solid #3a4150;
    selection-background-color: #3a4150;
    selection-color: #f8f8f2;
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


def _read_text_file(path: str):
    """Read a text file, trying utf-8 then latin-1.

    Returns ``(content, encoding)`` for the encoding that decoded cleanly,
    or ``(None, None)`` on failure.
    """
    for encoding in ("utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as f:
                return f.read(), encoding
        except UnicodeDecodeError:
            continue
        except OSError:
            return None, None
    return None, None


def _encoding_display(codec: str) -> str:
    """Friendly name for the status bar (raw codecs read badly)."""
    return {"utf-8": "UTF-8", "latin-1": "Latin-1"}.get(codec.lower(), codec)


# Longest tab title derived from a buffer's first line (Sublime-style
# naming for unsaved files); longer lines are truncated with an ellipsis.
MAX_TAB_TITLE_CHARS = 32

# Most panes a session file may describe.  Caps a corrupt or hand-edited
# "pane" index (e.g. 999999) so startup cannot spin up an endless row of
# panes; tabs beyond the cap fall back to the active pane.
MAX_PANES = 16


def _tab_title_from_content(editor: CodeEditor) -> str:
    """Sublime-style tab name for an unsaved buffer: its first non-empty
    line, truncated to MAX_TAB_TITLE_CHARS characters (with a trailing
    ellipsis).  Returns "" when the buffer holds nothing but whitespace,
    so the caller can fall back to the Untitled-n name.
    """
    block = editor.document().firstBlock()
    while block.isValid():
        line = block.text().strip()
        if line:
            if len(line) > MAX_TAB_TITLE_CHARS:
                return line[: MAX_TAB_TITLE_CHARS - 1] + "…"
            return line
        block = block.next()
    return ""


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1000, 700)
        self.setStyleSheet(STYLESHEET)

        # The central widget is a horizontal QSplitter of EditorPanes
        # (one side of a split window each; see pane.py).  ``tabs`` and
        # ``_pages`` below are compatibility properties delegating to the
        # active pane, so existing single-pane call sites keep working.
        self._panes: list[EditorPane] = []
        self._active_pane: EditorPane | None = None

        # View → Word Wrap: a window-level setting — whether buffers wrap
        # their lines to the editor widget's width.  Applied to every
        # editor (existing and new) and persisted with the session.
        self._word_wrap = False

        self._find_dialog = FindReplaceDialog(self)

        # No size grip: the corner widgets (language selector) should sit
        # flush in the bottom-right corner, and the resize handle would push
        # them left.  The window still resizes by dragging its edges.
        self.statusBar().setSizeGripEnabled(False)

        self._line_column_label = QLabel("Ln 1, Col 1")
        self.statusBar().addPermanentWidget(self._line_column_label)

        # Character encoding of the active file (Sublime-style), between the
        # position indicator and the language selector.
        self._encoding_label = QLabel("UTF-8")
        self.statusBar().addPermanentWidget(self._encoding_label)

        # Language selector in the bottom-right corner (Sublime-style): it
        # shows the active file's syntax and lets the user override it.  The
        # item data is the Pygments language key persisted with the session.
        # The width matches the minimap above it so the corner reads as one
        # aligned column.
        self._syntax_combo = QComboBox()
        self._syntax_combo.setFixedWidth(MINIMAP_WIDTH)
        for display, alias in LANGUAGES:
            self._syntax_combo.addItem(display, alias)
        self._syntax_combo.currentIndexChanged.connect(self._syntax_selected)
        # The curated list is long, so cap the popup at a fixed height (about
        # a dozen rows) and let the user scroll instead.  The cap has to go on
        # the popup container as well as the view: sizing only the view leaves
        # the container at the full list height, showing a dark strip behind it.
        row_height = self._syntax_combo.fontMetrics().height() + 4
        max_popup_height = 12 * row_height + 2
        self._syntax_combo.view().setMaximumHeight(max_popup_height)
        popup = self._syntax_combo.view().window()
        popup.setMaximumHeight(max_popup_height + 2 * popup.frameWidth())
        self.statusBar().addPermanentWidget(self._syntax_combo)
        # Guard against re-entrancy while the combo is synced programmatically.
        self._syncing_syntax = False

        # Actions/menus must exist before the first pane: _add_pane()
        # updates the Single Pane action's enabled state.
        self._create_actions()
        self._create_menus()

        self._splitter = QSplitter(Qt.Orientation.Horizontal)
        self._splitter.setHandleWidth(2)
        self._splitter.setChildrenCollapsible(False)
        self.setCentralWidget(self._splitter)
        self._active_pane = self._add_pane(0)
        self._active_pane.set_active(True)

        # Sublime-style session persistence: open tabs (including unsaved
        # buffers) are saved to disk periodically and on exit, then restored
        # on the next launch. Quitting never prompts to discard changes.
        self._session = SessionStore()
        self._session_timer = QTimer(self)
        self._session_timer.setSingleShot(True)
        self._session_timer.setInterval(1500)
        self._session_timer.timeout.connect(self._save_session_now)

        if not self.restore_session():
            # No saved session: start with a single empty document.
            self.new_file()

    # -- Compatibility shims ---------------------------------------------------
    # ``tabs`` / ``_pages`` used to be the window's own widgets; they now
    # delegate to the active pane, so every existing call site (and test)
    # keeps working unchanged in single-pane mode and means "the pane the
    # user is working in" in split mode.

    @property
    def tabs(self) -> NewTabTabBar:      # active pane's tab bar
        return self._active_pane.tabs

    @property
    def _pages(self) -> QStackedWidget:  # active pane's editor stack
        return self._active_pane.stack

    @property
    def _minimap(self):                  # active pane's minimap
        return self._active_pane.minimap

    # -- Panes -----------------------------------------------------------------

    def _add_pane(self, index: int = None) -> EditorPane:
        """Create a pane, wire its signals and insert it at *index*."""
        pane = EditorPane()
        pane.activated.connect(
            lambda pane=pane: self._activate_pane(pane))
        pane.current_changed.connect(self._schedule_session_save)
        pane.current_changed.connect(
            lambda index, pane=pane: self._on_pane_tab_changed(pane, index))
        pane.tab_close_requested.connect(
            lambda index, pane=pane: self._close_tab(pane, index))
        pane.new_tab_requested.connect(
            lambda pane=pane: self._new_tab_in_pane(pane))
        pane.vertical_split_requested.connect(
            lambda pane=pane: self._split_pane(pane))
        if index is None:
            index = len(self._panes)
        index = max(0, min(index, len(self._panes)))
        self._panes.insert(index, pane)
        self._splitter.insertWidget(index, pane)
        if self._active_pane is None:
            self._active_pane = pane
        self._update_view_actions()
        return pane

    def _remove_pane(self, pane: EditorPane):
        """Remove *pane* from the splitter.  Guards: the pane must be
        tracked and must not be the active pane."""
        if pane not in self._panes or pane is self._active_pane:
            return
        self._panes.remove(pane)
        # QSplitter has no removeWidget(); reparenting detaches the pane
        # from the splitter synchronously (deleteLater alone would leave
        # it counted until the deferred deletion runs).
        pane.setParent(None)
        pane.deleteLater()
        self._update_view_actions()

    def _activate_pane(self, pane: EditorPane):
        """Make *pane* the active pane and refresh the global UI."""
        if pane is self._active_pane or pane not in self._panes:
            return
        old = self._active_pane
        self._active_pane = pane
        if old is not None:
            old.set_active(False)
        pane.set_active(True)
        self._update_title()
        self._update_status_bar()
        self._update_encoding_label()
        self._sync_syntax_combo()
        # Keep an open find/replace bar bound to the active editor; hide
        # it when the new pane is empty (a bar typing into a hidden
        # editor would be worse than none).
        if self._find_dialog.isVisible():
            editor = self._current_editor()
            if editor is not None:
                self._find_dialog.set_editor(editor)
            else:
                self._find_dialog.hide()
        self._schedule_session_save()

    def _on_pane_tab_changed(self, pane: EditorPane, index: int):
        """Re-sync *pane*'s stack (idempotent; the close path relies on
        it), then refresh the global UI only if this is the active pane."""
        pane.set_current_index(index)
        if pane is not self._active_pane:
            return
        self._update_title()
        self._update_status_bar()
        self._update_encoding_label()
        self._sync_syntax_combo()
        # Keep an open find/replace bar bound to the newly focused editor.
        if self._find_dialog.isVisible():
            editor = self._current_editor()
            if editor is not None:
                self._find_dialog.set_editor(editor)
            else:
                self._find_dialog.hide()

    def _pane_containing(self, editor: CodeEditor) -> EditorPane | None:
        """The pane holding *editor*, or None if it is in no pane."""
        for pane in self._panes:
            if pane.stack.indexOf(editor) >= 0:
                return pane
        return None

    def _pane_at(self, pane_index) -> EditorPane:
        """Pane by index, falling back to the active pane for anything
        invalid (older session files lack the field)."""
        if isinstance(pane_index, int) and not isinstance(pane_index, bool) \
                and 0 <= pane_index < len(self._panes):
            return self._panes[pane_index]
        return self._active_pane

    def _new_tab_in_pane(self, pane: EditorPane):
        """New-tab request from *pane*'s tab bar: activate that pane
        first, then open the tab there.  (A real double-click activates
        via the pane's event filter on the preceding press anyway; this
        also covers a double-click delivered straight to the tab bar.)"""
        self._activate_pane(pane)
        self.new_file()

    def _split_pane(self, pane: EditorPane = None):
        """View → Vertical Split (or a pane's split button): split *pane*
        — the active pane when not given (menu/shortcut) — inserting the
        new pane immediately to its right.  The new pane starts with a
        fresh empty tab and becomes active (and focused).  Repeatable —
        each call adds a pane with its own new tab."""
        if pane is None or pane not in self._panes:
            pane = self._active_pane
        index = self._splitter.indexOf(pane)
        sizes = self._splitter.sizes()                    # BEFORE inserting
        active_size = sizes[index] if index < len(sizes) else 0
        pane = self._add_pane(index + 1)
        # The active pane and the new pane share its width evenly; other
        # panes keep theirs. Before the window is laid out (sizes all 0),
        # an even split applies instead.
        if active_size > 0:
            right = active_size // 2
            new_sizes = (sizes[:index] + [active_size - right, right]
                         + sizes[index + 1:])
        else:
            new_sizes = [1] * len(self._panes)
        self._splitter.setSizes(new_sizes)
        # Show a new empty tab in the new pane rather than an empty pane.
        editor = self._add_editor(pane=pane)
        self._activate_pane(pane)
        editor.setFocus()
        self._schedule_session_save()

    def _merge_panes(self):
        """View → Single Pane: join every pane into the active one. No tab
        is ever lost; the active pane keeps its current tab."""
        if len(self._panes) <= 1:
            return
        target = self._active_pane
        remembered = target.current_editor()
        for pane in list(self._panes):
            if pane is target:
                continue
            while pane.stack.count():
                editor = pane.stack.widget(0)
                title = pane.tabs.tabText(0)
                pane.remove_tab(0)          # uninstalls the old filter
                target.add_tab(editor, title)  # reparents + installs new filter
            self._remove_pane(pane)
        if remembered is not None:
            index = target.stack.indexOf(remembered)
            if index >= 0:
                target.tabs.setCurrentIndex(index)
        self._schedule_session_save()

    def _update_view_actions(self):
        """Keep the Single Pane action enabled only in split mode."""
        self.act_single_pane.setEnabled(len(self._panes) > 1)

    # -- Menu / actions ------------------------------------------------------

    def _create_actions(self):
        def action(text, shortcut, slot, shortcuts=None, icon=None):
            act = QAction(text, self)
            if icon is not None:
                act.setIcon(icon)
            if shortcuts:
                act.setShortcuts([QKeySequence(s) for s in shortcuts])
            elif shortcut:
                act.setShortcut(QKeySequence(shortcut))
            act.triggered.connect(slot)
            return act

        # Icons only for the most common actions; the rest stay text-only.
        self.act_new = action("New", "Ctrl+N", self.new_file,
                              icon=_menu_icon("new"))
        self.act_open = action("Open…", "Ctrl+O", self.open_file_dialog,
                               icon=_menu_icon("open"))
        self.act_save = action("Save", "Ctrl+S", self.save_file,
                               icon=_menu_icon("save"))
        self.act_save_as = action("Save As…", "Ctrl+Shift+S",
                                  self.save_file_as)
        self.act_close_tab = action("Close Tab", "Ctrl+W",
                                    self.close_current_tab)
        self.act_quit = action("Quit", "Ctrl+Q", self.close)

        self.act_undo = action("Undo", "Ctrl+Z",
                               lambda: self._call_editor("undo"),
                               icon=_menu_icon("undo"))
        self.act_redo = action("Redo", "Ctrl+Y",
                               lambda: self._call_editor("redo"),
                               icon=_menu_icon("redo"))
        self.act_cut = action("Cut", "Ctrl+X",
                              lambda: self._call_editor("cut"),
                              icon=_menu_icon("cut"))
        self.act_copy = action("Copy", "Ctrl+C",
                               lambda: self._call_editor("copy"),
                               icon=_menu_icon("copy"))
        self.act_paste = action("Paste", "Ctrl+V",
                                lambda: self._call_editor("paste"),
                                icon=_menu_icon("paste"))
        self.act_select_all = action("Select All", "Ctrl+A",
                                     lambda: self._call_editor("selectAll"))
        self.act_find = action("Find…", "Ctrl+F",
                               lambda: self.show_find_replace(False),
                               icon=_menu_icon("find"))
        self.act_replace = action("Replace…", "Ctrl+H",
                                  lambda: self.show_find_replace(True))
        self.act_uppercase = action(
            "Uppercase", "Ctrl+Shift+U",
            lambda: self._change_selection_case("upper"))
        self.act_lowercase = action(
            "Lowercase", "Ctrl+Shift+L",
            lambda: self._change_selection_case("lower"))
        self.act_toggle_comment = action("Toggle Comment", "Ctrl+/",
                                         self._toggle_comment)

        self.act_zoom_in = action("Increase Font Size", None,
                                  self._zoom_in,
                                  shortcuts=["Ctrl++", "Ctrl+="],
                                  icon=_menu_icon("zoom_in"))
        self.act_zoom_out = action("Decrease Font Size", "Ctrl+-",
                                   self._zoom_out,
                                   icon=_menu_icon("zoom_out"))

        # A checkable view toggle (not a momentary action): Word Wrap is
        # applied to every editor and remembered across restarts.
        self.act_word_wrap = action("Word Wrap", None, self._toggle_word_wrap)
        self.act_word_wrap.setCheckable(True)

        self.act_vertical_split = action(
            "Vertical Split", "Alt+Shift+2", self._split_pane,
            icon=_menu_icon("vertical_split"))
        self.act_single_pane = action("Single Pane", "Alt+Shift+1",
                                      self._merge_panes)

        self.act_about = action("About", None, self.show_about,
                                icon=_menu_icon("about"))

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
        edit_menu.addSeparator()
        edit_menu.addActions([self.act_uppercase, self.act_lowercase])
        edit_menu.addSeparator()
        edit_menu.addAction(self.act_toggle_comment)

        view_menu = self.menuBar().addMenu("&View")
        view_menu.addActions([self.act_zoom_in, self.act_zoom_out])
        view_menu.addSeparator()
        view_menu.addAction(self.act_word_wrap)
        view_menu.addSeparator()
        view_menu.addActions([self.act_vertical_split, self.act_single_pane])

        help_menu = self.menuBar().addMenu("&Help")
        help_menu.addAction(self.act_about)

    # -- Editor helpers ------------------------------------------------------

    def _current_editor(self):
        if self._active_pane is None:
            return None
        return self._active_pane.current_editor()

    def _call_editor(self, method_name: str):
        editor = self._current_editor()
        if editor is not None:
            getattr(editor, method_name)()

    def _change_selection_case(self, case: str):
        """Edit → Uppercase/Lowercase: convert the selection's case."""
        editor = self._current_editor()
        if editor is not None:
            editor.set_selection_case(case)

    def _toggle_comment(self):
        """Edit → Toggle Comment: comment/uncomment the selection's lines."""
        editor = self._current_editor()
        if editor is not None:
            toggle_comment(editor)

    def _add_editor(self, content: str = "", path: str = None,
                    title: str = None, pane: EditorPane = None) -> CodeEditor:
        editor = CodeEditor()
        editor.setPlainText(content)
        editor.document().setModified(False)
        editor.file_path = path
        # Sublime-style: the file extension decides the syntax.  Untitled
        # buffers start as Plain Text.
        editor.set_syntax_language(detect_language(path))
        # View → Word Wrap applies to every buffer, new and restored alike.
        editor.set_word_wrap(self._word_wrap)

        editor.cursorPositionChanged.connect(self._update_status_bar)
        editor.document().modificationChanged.connect(self._update_title)
        editor.document().contentsChanged.connect(
            self._schedule_session_save)
        editor.document().contentsChanged.connect(
            lambda: self._update_untitled_tab_title(editor))

        if title is None:
            if path:
                title = os.path.basename(path)
            else:
                # Sublime-style: an unsaved buffer is named after its first
                # line of text; an empty one falls back to Untitled-n.
                title = _tab_title_from_content(editor) \
                    or self._next_untitled_name()
        pane = pane if pane is not None else self._active_pane
        pane.add_tab(editor, title)
        return editor

    def _next_untitled_name(self) -> str:
        # Untitled-n numbering is global across panes, so two panes never
        # produce the same name (Sublime-style).
        used = {pane.tabs.tabText(i)
                for pane in self._panes
                for i in range(pane.tabs.count())}
        number = 1
        while f"Untitled-{number}" in used:
            number += 1
        return f"Untitled-{number}"

    def _update_untitled_tab_title(self, editor: CodeEditor):
        """Follow the buffer's first line with an unsaved tab's title.

        Sublime-style: as soon as the buffer has text the tab is named
        after its first (non-empty) line, and clearing it falls back to
        Untitled-n.  Saved files are named after the file on disk, so
        their tabs are never renamed here.
        """
        if editor.file_path:
            return
        # Rename the tab in the editor's own pane — an editor in an
        # inactive pane is not in the active pane's stack at all.
        pane = self._pane_containing(editor)
        if pane is None:
            return
        index = pane.stack.indexOf(editor)
        if index < 0 or index >= pane.tabs.count():
            return
        title = _tab_title_from_content(editor) or self._next_untitled_name()
        if pane.tabs.tabText(index) != title:
            pane.tabs.setTabText(index, title)
            # The window title mirrors the active pane's current tab name.
            if pane is self._active_pane:
                self._update_title()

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

    def _update_encoding_label(self):
        editor = self._current_editor()
        if editor is None:
            return
        self._encoding_label.setText(_encoding_display(editor.encoding))

    # -- Syntax language selector ---------------------------------------------

    def _syntax_selected(self, _index):
        # Ignore changes caused by _sync_syntax_combo() itself.
        if self._syncing_syntax:
            return
        editor = self._current_editor()
        if editor is None:
            return
        alias = self._syntax_combo.currentData()
        if alias is None:
            return
        editor.set_syntax_language(alias)
        self._schedule_session_save()

    def _sync_syntax_combo(self):
        """Point the combo at the active editor's language."""
        editor = self._current_editor()
        if editor is None:
            return
        combo = self._syntax_combo
        alias = editor.syntax_language
        index = combo.findData(alias)
        if index < 0:
            # A language outside the curated list: add a temporary entry so
            # the combo reflects the real language.
            index = combo.count()
            combo.addItem(display_name_for(alias), alias)
        if combo.currentIndex() != index:
            self._syncing_syntax = True
            combo.setCurrentIndex(index)
            self._syncing_syntax = False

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
        content, encoding = _read_text_file(path)
        if content is None:
            self._file_error(path, OSError(f"could not read “{path}”"))
            return
        editor = self._add_editor(content, path)
        editor.encoding = encoding
        self._update_encoding_label()
        # The gutter's modified-line marks compare against what is on disk.
        editor.set_baseline_text(content)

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
        # The tab lives in the editor's own pane, which may be inactive.
        pane = self._pane_containing(editor)
        if pane is not None:
            index = pane.stack.indexOf(editor)
            if index >= 0:
                pane.tabs.setTabText(index, os.path.basename(path))
        self._write_file(editor)

    def _write_file(self, editor: CodeEditor):
        try:
            with open(editor.file_path, "w", encoding="utf-8") as f:
                f.write(editor.toPlainText())
        except OSError as exc:
            self._file_error(editor.file_path, exc)
            return
        editor.document().setModified(False)
        # The file on disk is utf-8 after a save, so the status bar follows.
        editor.encoding = "utf-8"
        # The saved text is the new baseline: the modified-line marks clear.
        editor.set_baseline_text(editor.toPlainText())
        # Title/encoding reflect the active pane only; saving an editor in
        # an inactive pane must not hijack them.
        if editor is self._current_editor():
            self._update_encoding_label()
            self._update_title()
        self._schedule_session_save()

    def _file_error(self, path: str, exc: OSError):
        QMessageBox.critical(self, "File Error",
                             f"Could not access “{path}”:\n{exc}")

    # -- Tab operations ------------------------------------------------------

    def close_current_tab(self):
        index = self.tabs.currentIndex()
        if index >= 0:
            self._close_tab(self._active_pane, index)

    def close_tab(self, index: int):
        # Targets the active pane (kept for existing callers/tests).
        if self._active_pane is not None:
            self._close_tab(self._active_pane, index)

    def _fallback_pane(self, pane: EditorPane) -> EditorPane | None:
        """The pane to activate when *pane* goes away: the nearest
        neighbouring pane that still has tabs, preferring the left;
        falling back to the nearest neighbour when none has tabs."""
        if pane not in self._panes:
            return None
        index = self._panes.index(pane)
        # Left neighbours nearest-first, then right neighbours.  (Slicing
        # with index - 1 would wrap to the last pane when index is 0.)
        candidates = self._panes[:index][::-1] + self._panes[index + 1:]
        for candidate in candidates:
            if candidate.stack.count():
                return candidate
        return candidates[0] if candidates else None

    def _close_tab(self, pane: EditorPane, index: int):
        """Close tab *index* of *pane* — works for an inactive pane too,
        without activating it.  Global UI is refreshed only when the
        closed pane is the active one (via _on_pane_tab_changed).

        Closing a pane's last tab closes the whole pane (the split
        collapses back), unless it is the only pane left — a window
        with no panes at all would have nowhere to put new tabs."""
        if pane is None or index < 0 or index >= pane.stack.count():
            return
        editor = pane.stack.widget(index)
        if editor is None:
            return
        if not self._confirm_discard(editor):
            return
        closes_pane = pane.stack.count() == 1 and len(self._panes) > 1
        was_active = pane is self._active_pane
        if closes_pane and was_active:
            # Activate the fallback pane *before* removing the tab/pane,
            # so the title/status/find bar settle on it directly and
            # _remove_pane's not-the-active-pane guard passes.
            fallback = self._fallback_pane(pane)
            if fallback is not None:
                self._activate_pane(fallback)
        pane.remove_tab(index)
        editor.deleteLater()
        if closes_pane:
            self._remove_pane(pane)
            if was_active:
                current = self._current_editor()
                if current is not None:
                    current.setFocus()
        else:
            # removeTab() may have fired currentChanged() while the page stack
            # was still out of sync, so re-sync both widgets afterwards.
            self._on_pane_tab_changed(pane, pane.tabs.currentIndex())
        # The closed tab must not come back on the next launch.
        self._schedule_session_save()

    def _confirm_discard(self, editor: CodeEditor) -> bool:
        if not editor.document().isModified():
            return True
        if not editor.toPlainText():
            # An empty buffer holds no content to save or lose (e.g.
            # everything typed was deleted again), so don't bother asking.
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
            # Save this editor directly: it may live in an inactive pane,
            # where switching the active pane's current widget (the old
            # trick) would save the wrong buffer.
            if editor.file_path:
                self._write_file(editor)
            else:
                self._save_as(editor)
            # If the save was cancelled or failed, treat as not confirmed.
            return not editor.document().isModified()
        if answer == QMessageBox.StandardButton.Discard:
            return True
        return False

    def closeEvent(self, event):
        # Sublime-style: quitting never prompts to discard changes. All open
        # buffers (saved or not) are persisted to the session file and
        # restored on the next launch.
        self._save_session_now()
        event.accept()

    # -- Session persistence -------------------------------------------------

    def _schedule_session_save(self, *_args):
        # Coalesce bursts of edits into a single write shortly after the
        # user stops typing; closeEvent() always saves immediately.
        # Pane signals can fire before the timer exists (pane tab changes
        # during early construction); a missing timer is not an error.
        timer = getattr(self, "_session_timer", None)
        if timer is not None:
            timer.start()

    def _save_session_now(self):
        self._session.save(self._session_state())

    def _session_state(self) -> dict:
        """Snapshot every open tab in every pane: file, content, dirty
        flag, cursor and the index of the pane it lives in."""
        tabs = []
        active = 0
        active_pane = 0
        for pane_index, pane in enumerate(self._panes):
            if pane is self._active_pane:
                active = max(pane.tabs.currentIndex(), 0)
                active_pane = pane_index
            for index in range(pane.stack.count()):
                editor = pane.stack.widget(index)
                cursor = editor.textCursor()
                tabs.append({
                    "path": editor.file_path,
                    # Untitled tabs keep their generated name across restarts.
                    "title": None if editor.file_path
                    else pane.tabs.tabText(index),
                    "content": editor.toPlainText(),
                    "modified": editor.document().isModified(),
                    "cursor": [cursor.blockNumber(), cursor.columnNumber()],
                    "syntax": editor.syntax_language,
                    "encoding": editor.encoding,
                    "pane": pane_index,
                })
        return {"tabs": tabs, "active": active, "active_pane": active_pane,
                "word_wrap": self._word_wrap}

    def restore_session(self) -> bool:
        """Rebuild the tabs (into their panes) from the saved session.
        Returns False when no session file exists (or it is unreadable),
        so the caller can start fresh instead."""
        state = self._session.load()
        if state is None:
            return False
        # Word Wrap is a window-level setting persisted with the session.
        # Restore it before any tab is built so every editor picks the mode
        # up in _add_editor(); setChecked() syncs the menu tick without
        # re-firing triggered(), so nothing is applied twice.
        word_wrap = bool(state.get("word_wrap", False))
        self._word_wrap = word_wrap
        self.act_word_wrap.setChecked(word_wrap)
        entries = [entry for entry in state.get("tabs", [])
                   if isinstance(entry, dict)]
        # The pane count comes from the highest tab pane index found,
        # capped so a corrupt/hand-edited value cannot spin up an endless
        # pane row at startup.  Flat version-1 sessions (no "pane" field)
        # yield one pane, exactly as before.
        pane_count = 1
        for entry in entries:
            pane_index = entry.get("pane", 0)
            if isinstance(pane_index, int) \
                    and not isinstance(pane_index, bool) and pane_index >= 0:
                pane_count = max(pane_count, pane_index + 1)
        # An empty trailing pane that was active (its tabs were closed,
        # then the window quit) has no tabs to derive a count from; the
        # active pane index still recreates it.
        active_pane_index = state.get("active_pane", 0)
        if isinstance(active_pane_index, int) \
                and not isinstance(active_pane_index, bool) \
                and active_pane_index >= 0:
            pane_count = max(pane_count, active_pane_index + 1)
        pane_count = min(pane_count, MAX_PANES)
        for index in range(1, pane_count):
            self._add_pane(index)
        for entry in entries:
            try:
                self._restore_tab(entry,
                                  pane=self._pane_at(entry.get("pane", 0)))
            except Exception:
                # A malformed entry must never break startup.
                continue
        # Restore the active tab within the active pane, then activate
        # that pane (which also fixes title/status/encoding/syntax).
        target = self._pane_at(state.get("active_pane", 0))
        active = state.get("active", 0)
        if isinstance(active, int) and not isinstance(active, bool) \
                and 0 <= active < target.tabs.count():
            target.tabs.setCurrentIndex(active)
        self._activate_pane(target)
        return True

    def _restore_tab(self, entry: dict,
                     pane: EditorPane = None) -> CodeEditor:
        path = entry.get("path")
        modified = bool(entry.get("modified"))
        content = entry.get("content")
        if not isinstance(content, str):
            content = ""
        # Encoding saved with the buffer; session files from older versions
        # lack the field and fall back to utf-8, the default.
        encoding = entry.get("encoding")
        if not isinstance(encoding, str):
            encoding = "utf-8"
        disk_content = None
        if path:
            disk_content, disk_encoding = _read_text_file(path)
            if disk_content is not None and not modified:
                # Clean buffer: the file on disk is the source of truth.
                content = disk_content
                encoding = disk_encoding
            else:
                # Dirty buffer — or the file vanished since the last save:
                # the session copy wins so no work is ever lost.
                modified = True
        title = None if path else entry.get("title")
        editor = self._add_editor(content, path, title=title, pane=pane)
        editor.document().setModified(modified)
        editor.encoding = encoding
        # The status bar reflects the active pane; restoring into an
        # inactive pane must not point it at this buffer (the final
        # _activate_pane() in restore_session() fixes it up).
        if editor is self._current_editor():
            self._update_encoding_label()
        # The gutter's modified-line marks compare the buffer against the
        # file on disk (if it still exists); unsaved buffers get no marks.
        editor.set_baseline_text(disk_content)

        # A language explicitly saved with the buffer wins over re-detection
        # from the path; session files from older versions lack the field and
        # keep whatever _add_editor detected.
        syntax = entry.get("syntax")
        if isinstance(syntax, str):
            editor.set_syntax_language(syntax)
            if editor is self._current_editor():
                self._sync_syntax_combo()

        # Restore the caret position saved with the buffer.
        line, col = entry.get("cursor") or [0, 0]
        if isinstance(line, int) and isinstance(col, int):
            cursor = editor.textCursor()
            block = editor.document().findBlockByNumber(max(line, 0))
            if block.isValid():
                cursor.setPosition(
                    block.position() + max(min(col, block.length()), 0))
                editor.setTextCursor(cursor)
        return editor

    # -- View ----------------------------------------------------------------

    def _zoom_in(self):
        editor = self._current_editor()
        if editor is not None:
            editor.increase_font_size()

    def _zoom_out(self):
        editor = self._current_editor()
        if editor is not None:
            editor.decrease_font_size()

    def _toggle_word_wrap(self, checked: bool):
        """View → Word Wrap: wrap every editor's lines to the width of its
        widget — the pane's editing area — so long lines fold onto as many
        wrapped lines as the pane is wide (and rewrap when it is resized),
        instead of scrolling sideways.  Window-level: it applies to every
        open buffer, including those in inactive panes, and new buffers
        inherit the setting (see ``_add_editor``)."""
        self._word_wrap = checked
        for pane in self._panes:
            for index in range(pane.stack.count()):
                pane.stack.widget(index).set_word_wrap(checked)
        self._schedule_session_save()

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

    # -- Help ----------------------------------------------------------------

    def show_about(self):
        """Show the About dialog (copyright and the technologies used)."""
        self._about_dialog().exec()

    def _about_dialog(self) -> QDialog:
        """Build the small modal shown by the Help → About menu option."""
        dialog = QDialog(self)
        dialog.setWindowTitle(f"About {APP_NAME} {APP_VERSION}")
        dialog.setModal(True)

        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"<h3>{APP_NAME}</h3>"))
        layout.addWidget(QLabel(f"Version {APP_VERSION}"))
        layout.addWidget(QLabel("Copyright © Stellar Text Authors 2026"))
        layout.addWidget(QLabel(
            "Built with:<br>"
            "&nbsp;&nbsp;Python 3<br>"
            "&nbsp;&nbsp;PySide6 (Qt for Python)<br>"
            "&nbsp;&nbsp;Pygments"))

        ok_button = QPushButton("OK")
        ok_button.setDefault(True)
        ok_button.clicked.connect(dialog.accept)
        layout.addWidget(ok_button, 0, Qt.AlignmentFlag.AlignRight)
        return dialog
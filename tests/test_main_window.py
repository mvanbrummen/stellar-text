"""End-to-end tests for MainWindow: file ops, tabs, marks and sessions.

Covers the invariants documented in AGENTS.md: the modified-line marks
compare against what is on disk, quitting never prompts and persists
unsaved work, clean buffers reload from disk on restore, malformed session
entries never break startup, and closing a tab keeps the page stack in
sync with the tab bar.
"""

import json

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QTextCursor
from PySide6.QtWidgets import QLabel, QMessageBox, QPlainTextEdit

from session import SessionStore
from version import APP_VERSION
from main_window import MAX_TAB_TITLE_CHARS


def test_open_file_sets_baseline_and_save_clears_marks(window, tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("line one\nline two\n")
    window.open_file(str(path))
    editor = window._current_editor()
    assert editor._baseline_text == "line one\nline two\n"
    assert not editor._modified_lines

    editor.setPlainText("line one\nLINE TWO\n")
    editor._recompute_modified_lines()
    assert editor._modified_lines == {1}

    window.save_file()
    assert not editor._modified_lines
    assert path.read_text() == "line one\nLINE TWO\n"


def test_restore_dirty_buffer_keeps_session_copy(window, tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("line one\nline two\n")
    editor = window._restore_tab({
        "path": str(path),
        "modified": True,
        "content": "line one\nline two\nCHANGED\n",
    })
    # The session copy wins so no work is ever lost; the baseline is the
    # file on disk, so the added line is marked as modified.
    assert editor.toPlainText() == "line one\nline two\nCHANGED\n"
    assert editor._baseline_text == "line one\nline two\n"
    assert editor._modified_lines == {2}


def test_restore_clean_buffer_reloads_from_disk(window, tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("fresh on disk\n")
    editor = window._restore_tab({
        "path": str(path),
        "modified": False,
        "content": "stale session copy\n",
    })
    # Clean buffers take the disk copy as the source of truth...
    assert editor.toPlainText() == "fresh on disk\n"
    # ...so buffer and baseline agree and nothing is marked.
    assert not editor._modified_lines


def test_restore_unsaved_buffer_has_no_marks(window):
    editor = window._restore_tab({
        "path": None,
        "modified": True,
        "content": "scratch notes\n",
    })
    # Unsaved buffers have no baseline, hence never show marks.
    assert editor.file_path is None
    assert editor._baseline_text is None
    assert editor.toPlainText() == "scratch notes\n"
    assert not editor._modified_lines


def test_quitting_persists_unsaved_work(window_factory, tmp_path,
                                         session_file):
    win = window_factory()
    win.close_tab(0)  # drop the initial untitled tab (nothing to lose)
    path = tmp_path / "doc.txt"
    path.write_text("original\n")
    win.open_file(str(path))
    win.new_file()
    scratch = win._current_editor()
    scratch.setPlainText("unsaved scratch\n")
    assert scratch.document().isModified()

    # Quitting is prompt-free: closeEvent() saves everything immediately.
    win.close()

    with open(session_file) as f:
        state = json.load(f)
    scratch_entry = next(tab for tab in state["tabs"]
                         if tab["content"] == "unsaved scratch\n")
    assert scratch_entry["modified"] is True
    # Untitled tabs take their name from the buffer's first line now.
    assert scratch_entry["title"] == "unsaved scratch"
    assert any(tab["path"] == str(path) for tab in state["tabs"])


def test_session_roundtrip_across_restarts(window_factory, tmp_path):
    win = window_factory()
    win.close_tab(0)
    path = tmp_path / "doc.py"
    path.write_text("print('one')\nprint('two')\n")
    win.open_file(str(path))
    editor = win._current_editor()
    editor.setPlainText("print('one')\nprint('TWO')\n")
    # Park the caret in the middle of the second line.
    block = editor.document().findBlockByNumber(1)
    cursor = editor.textCursor()
    cursor.setPosition(block.position() + 3)
    editor.setTextCursor(cursor)

    win.close()  # persists the dirty buffer

    win2 = window_factory()
    assert win2.tabs.count() == 1
    editor2 = win2._current_editor()
    assert editor2.file_path == str(path)
    assert editor2.toPlainText() == "print('one')\nprint('TWO')\n"
    assert editor2.document().isModified()
    assert editor2.syntax_language == "python"
    assert editor2.textCursor().blockNumber() == 1
    # Marks compare the restored buffer against the file on disk.
    assert editor2._baseline_text == "print('one')\nprint('two')\n"
    assert editor2._modified_lines == {1}


def test_malformed_session_entries_never_break_startup(
        window_factory, session_file, tmp_path):
    path = tmp_path / "doc.txt"
    path.write_text("hello\n")
    SessionStore(session_file).save({
        "tabs": [
            "not-a-dict",                 # skipped
            {"path": str(path), "modified": False, "content": "hello\n"},
            None,                         # skipped
            {"content": 123},             # non-string content -> ""
        ],
        "active": 99,                     # out of range: ignored
    })
    win = window_factory()
    assert win.tabs.count() == 2
    assert win._pages.currentWidget() is not None


def test_closing_tabs_keeps_pages_in_sync(window, tmp_path):
    a = tmp_path / "a.txt"
    a.write_text("a\n")
    b = tmp_path / "b.txt"
    b.write_text("b\n")
    window.open_file(str(a))
    window.open_file(str(b))
    editor_b = window._current_editor()
    assert window.tabs.currentIndex() == window._pages.currentIndex()

    # removeTab() can fire currentChanged() while the page stack is out of
    # sync; the explicit re-sync in close_tab() must keep both in step.
    window.close_tab(0)  # the initial untitled tab
    assert window.tabs.count() == 2
    assert window._pages.currentWidget() is editor_b
    assert window.tabs.currentIndex() == window._pages.currentIndex()

    window.close_tab(0)  # a.txt
    assert window.tabs.count() == 1
    assert window.tabs.tabText(0) == "b.txt"
    assert window._pages.currentWidget() is editor_b
    assert window.tabs.currentIndex() == window._pages.currentIndex()


def _double_click(tabbar, x, y=5):
    """Send a real double-click mouse event to *tabbar* at (x, y)."""
    point = QPointF(x, y)
    event = QMouseEvent(QEvent.MouseButtonDblClick, point, point,
                        Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)
    tabbar.mouseDoubleClickEvent(event)


def test_double_click_on_empty_tab_bar_space_opens_new_tab(window, qapp):
    window.show()
    qapp.processEvents()
    before = window.tabs.count()
    # Well past the last tab is empty tab-bar space.
    _double_click(window.tabs, window.tabs.width() + 20)
    assert window.tabs.count() == before + 1


def test_double_click_on_existing_tab_does_not_open_new_tab(window, qapp):
    window.show()
    qapp.processEvents()
    before = window.tabs.count()
    rect = window.tabs.tabRect(0)
    assert rect.isValid()
    _double_click(window.tabs, rect.center().x(), rect.center().y())
    assert window.tabs.count() == before


def test_encoding_label_tracks_the_open_file(window, tmp_path):
    # A latin-1 file (its bytes are invalid utf-8) is detected on open and
    # shown in the status bar; switching tabs switches the label too.
    plain = tmp_path / "plain.txt"
    plain.write_text("plain ✓ utf-8\n", encoding="utf-8")
    latin = tmp_path / "latin.txt"
    latin.write_bytes("café\n".encode("latin-1"))

    window.open_file(str(plain))
    assert window._current_editor().encoding == "utf-8"
    assert window._encoding_label.text() == "UTF-8"

    window.open_file(str(latin))
    assert window._current_editor().encoding == "latin-1"
    assert window._encoding_label.text() == "Latin-1"

    window.close_tab(window.tabs.currentIndex())
    assert window._current_editor().encoding == "utf-8"
    assert window._encoding_label.text() == "UTF-8"


def test_encoding_survives_session_roundtrip(window, tmp_path):
    latin = tmp_path / "latin.txt"
    latin.write_bytes("café\n".encode("latin-1"))
    window.open_file(str(latin))
    editor = window._current_editor()
    # A real edit marks the buffer dirty.
    editor.insertPlainText("more\n")

    entry = next(t for t in window._session_state()["tabs"]
                 if t["path"] == str(latin))
    assert entry["encoding"] == "latin-1"

    restored = window._restore_tab(entry)
    assert restored.encoding == "latin-1"
    assert restored.toPlainText() == editor.toPlainText()


def test_clean_buffer_restore_uses_disk_encoding(window, tmp_path):
    # Clean buffers reload from disk on restore, so their encoding is
    # re-detected from disk rather than taken from the (stale) entry.
    latin = tmp_path / "latin.txt"
    latin.write_bytes("café\n".encode("latin-1"))
    editor = window._restore_tab({
        "path": str(latin),
        "modified": False,
        "content": "stale session copy\n",
        "encoding": "utf-8",
    })
    assert editor.toPlainText() == "café\n"
    assert editor.encoding == "latin-1"


def test_uncurated_language_gets_a_temporary_combo_entry(window):
    # "coffee" is not in the curated list; the key is the lexer's own name
    # and the status-bar combo reflects it via a temporary entry.
    editor = window._restore_tab({
        "path": None, "content": "x = 1\n", "syntax": "coffee",
    })
    assert editor.syntax_language == "CoffeeScript"
    combo = window._syntax_combo
    assert combo.findData("CoffeeScript") >= 0
    assert combo.currentData() == "CoffeeScript"


@pytest.fixture
def record_discard_prompt(monkeypatch):
    """Stub QMessageBox.question and record every prompt it would show."""
    asked = []

    def fake_question(*args, **kwargs):
        asked.append(args)
        return QMessageBox.StandardButton.Discard

    monkeypatch.setattr(QMessageBox, "question", fake_question)
    return asked


def test_closing_empty_buffer_never_prompts(window, record_discard_prompt):
    # A buffer that ends up empty (everything typed was deleted again) has
    # nothing to save or lose, so closing it must not prompt.
    editor = window._current_editor()
    editor.insertPlainText("scratch\n")
    editor.selectAll()
    editor.insertPlainText("")
    assert editor.toPlainText() == ""
    assert editor.document().isModified()

    window.close_tab(window.tabs.currentIndex())

    assert record_discard_prompt == []
    assert window.tabs.count() == 0


def test_closing_modified_buffer_with_content_still_prompts(
        window, record_discard_prompt):
    # Non-empty modified buffers keep the save/discard/cancel prompt.
    editor = window._current_editor()
    editor.insertPlainText("precious notes\n")

    window.close_tab(window.tabs.currentIndex())

    assert len(record_discard_prompt) == 1
    assert window.tabs.count() == 0  # the stub answers Discard


def test_help_menu_has_about_option(window):
    help_menus = [a.menu() for a in window.menuBar().actions()
                  if a.menu() is not None and a.menu().title() == "&Help"]
    assert len(help_menus) == 1
    texts = [action.text() for action in help_menus[0].actions()]
    assert "About" in texts


# -- Sublime-style tab naming for unsaved buffers ----------------------------

def test_untitled_tab_is_named_after_its_first_line(window):
    editor = window._current_editor()  # the initial empty "Untitled-1" tab
    editor.insertPlainText("grocery list\nmilk\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "grocery list"


def test_untitled_tab_title_skips_blank_leading_lines(window):
    editor = window._current_editor()
    editor.insertPlainText("\n\nfirst real line\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "first real line"


def test_untitled_tab_title_truncates_long_first_lines(window):
    editor = window._current_editor()
    editor.insertPlainText("x" * 200 + "\n")
    title = window.tabs.tabText(window.tabs.currentIndex())
    assert title == "x" * (MAX_TAB_TITLE_CHARS - 1) + "…"
    assert len(title) == MAX_TAB_TITLE_CHARS


def test_untitled_tab_title_tracks_edits_to_the_first_line(window):
    editor = window._current_editor()
    editor.insertPlainText("one\ntwo\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "one"
    editor.setPlainText("uno\ntwo\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "uno"


def test_emptied_untitled_tab_falls_back_to_an_untitled_name(window):
    editor = window._current_editor()
    editor.insertPlainText("scratch\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "scratch"
    editor.selectAll()
    editor.insertPlainText("")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Untitled-1"


def test_saving_an_untitled_tab_renames_it_to_the_file_name(
        window, tmp_path, monkeypatch):
    editor = window._current_editor()
    editor.insertPlainText("draft notes\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "draft notes"

    path = tmp_path / "notes.txt"
    monkeypatch.setattr(
        "main_window.QFileDialog.getSaveFileName",
        lambda *args, **kwargs: (str(path), ""))
    window.save_file()

    # The file name takes over from the derived first-line name...
    assert window.tabs.tabText(window.tabs.currentIndex()) == "notes.txt"
    # ...and further edits never rename a saved tab.
    editor.insertPlainText("more\n")
    assert window.tabs.tabText(window.tabs.currentIndex()) == "notes.txt"
    assert path.read_text() == "draft notes\n"


def test_restored_unsaved_buffer_is_named_after_its_content(window):
    editor = window._restore_tab({
        "path": None,
        "content": "meeting notes\n",
    })
    assert window.tabs.tabText(window._pages.indexOf(editor)) == "meeting notes"


def test_derived_tab_name_survives_a_session_roundtrip(window_factory):
    win = window_factory()
    win._current_editor().insertPlainText("shopping list\n")
    win.close()  # persists the session immediately (closeEvent)

    win2 = window_factory()
    assert win2.tabs.count() == 1
    assert win2.tabs.tabText(0) == "shopping list"


# -- Menu icons ---------------------------------------------------------------

def test_common_actions_have_icons(window):
    # Icons are bundled (icons/*.svg) for the most common actions only; a
    # null icon means the SVG file is missing.
    for attr in ("act_new", "act_open", "act_save", "act_undo", "act_redo",
                 "act_cut", "act_copy", "act_paste", "act_find",
                 "act_zoom_in", "act_zoom_out", "act_about"):
        assert not getattr(window, attr).icon().isNull(), attr


def test_less_common_actions_stay_text_only(window):
    # The icon set is deliberately partial.
    for attr in ("act_save_as", "act_close_tab", "act_quit",
                 "act_select_all", "act_replace", "act_uppercase",
                 "act_lowercase", "act_toggle_comment"):
        assert getattr(window, attr).icon().isNull(), attr


def test_about_dialog_lists_copyright_and_technologies(window):
    dialog = window._about_dialog()
    assert dialog.isModal()
    texts = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert "Copyright © Stellar Text Authors 2026" in texts
    for tech in ("Python", "PySide6", "Pygments"):
        assert tech in texts


def test_about_dialog_shows_the_app_version(window):
    # The version comes from version.py, the single source of truth.
    dialog = window._about_dialog()
    texts = " ".join(label.text() for label in dialog.findChildren(QLabel))
    assert APP_VERSION in texts
    assert APP_VERSION in dialog.windowTitle()


# -- Edit → Uppercase / Lowercase -------------------------------------------

def _select(editor, start: int, end: int):
    """Select [start, end) in the editor and park the cursor there."""
    cursor = editor.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def test_edit_menu_has_case_actions(window):
    edit_menus = [a.menu() for a in window.menuBar().actions()
                  if a.menu() is not None and a.menu().title() == "&Edit"]
    assert len(edit_menus) == 1
    texts = [action.text() for action in edit_menus[0].actions()]
    assert "Uppercase" in texts
    assert "Lowercase" in texts


def test_case_conversion_transforms_the_selection(window):
    editor = window._current_editor()
    editor.setPlainText("hello World\n")

    _select(editor, 0, 5)  # "hello"
    editor.set_selection_case("upper")
    assert editor.toPlainText() == "HELLO World\n"
    # The converted text stays selected...
    assert editor.textCursor().selectedText() == "HELLO"

    editor.set_selection_case("lower")
    assert editor.toPlainText() == "hello World\n"
    assert editor.textCursor().selectedText() == "hello"


def test_case_conversion_handles_multi_line_selections(window):
    editor = window._current_editor()
    editor.setPlainText("one\ntwo\n")

    _select(editor, 0, 8)  # "one\ntwo\n" — paragraph breaks included
    editor.set_selection_case("upper")
    assert editor.toPlainText() == "ONE\nTWO\n"
    assert editor.document().blockCount() == 3  # breaks survive the edit


def test_case_conversion_survives_length_changes(window):
    # ß uppercases to the two-character SS: the re-selection must follow.
    editor = window._current_editor()
    editor.setPlainText("straße\n")

    _select(editor, 0, 6)
    editor.set_selection_case("upper")
    assert editor.toPlainText() == "STRASSE\n"
    assert editor.textCursor().selectedText() == "STRASSE"


def test_case_conversion_without_selection_is_a_noop(window):
    editor = window._current_editor()
    editor.setPlainText("abc\n")  # caret stays collapsed: no selection

    editor.set_selection_case("upper")
    assert editor.toPlainText() == "abc\n"


def test_case_conversion_is_one_undo_step(window):
    editor = window._current_editor()
    editor.insertPlainText("hello\n")
    _select(editor, 0, 5)

    editor.set_selection_case("upper")
    assert editor.toPlainText() == "HELLO\n"

    editor.undo()
    assert editor.toPlainText() == "hello\n"


# -- View → Word Wrap ---------------------------------------------------------

def test_view_menu_has_a_checkable_word_wrap_toggle(window):
    view_menus = [a.menu() for a in window.menuBar().actions()
                  if a.menu() is not None and a.menu().title() == "&View"]
    assert len(view_menus) == 1
    texts = [action.text() for action in view_menus[0].actions()]
    assert "Word Wrap" in texts
    # It is a toggle, not a momentary action, and starts off.
    assert window.act_word_wrap.isCheckable()
    assert not window.act_word_wrap.isChecked()


def test_word_wrap_toggle_wraps_and_unwraps_every_editor(window):
    first = window._current_editor()  # the initial tab
    window.new_file()
    second = window._current_editor()
    assert first is not second

    # trigger() on a checkable action flips its state and emits triggered,
    # exactly like clicking the menu item.
    window.act_word_wrap.trigger()
    assert window.act_word_wrap.isChecked()
    for editor in (first, second):
        assert editor.lineWrapMode() \
            == QPlainTextEdit.LineWrapMode.WidgetWidth

    window.act_word_wrap.trigger()
    assert not window.act_word_wrap.isChecked()
    for editor in (first, second):
        assert editor.lineWrapMode() == QPlainTextEdit.LineWrapMode.NoWrap


def test_word_wrap_applies_to_inactive_panes_too(window):
    first = window._current_editor()
    window._split_pane()  # the new pane becomes active; the first is not
    second = window._current_editor()
    assert second is not first

    window.act_word_wrap.trigger()
    # Word wrap is window-level: even the inactive pane's buffer wraps.
    assert first.lineWrapMode() \
        == QPlainTextEdit.LineWrapMode.WidgetWidth
    assert second.lineWrapMode() \
        == QPlainTextEdit.LineWrapMode.WidgetWidth


def test_new_editors_inherit_the_word_wrap_setting(window):
    window.act_word_wrap.trigger()
    window.new_file()
    editor = window._current_editor()
    assert editor.lineWrapMode() \
        == QPlainTextEdit.LineWrapMode.WidgetWidth


def test_word_wrap_setting_is_persisted_with_the_session(window_factory):
    win = window_factory()
    win.act_word_wrap.trigger()
    win.close()  # persists the session immediately (closeEvent)

    win2 = window_factory()
    # The menu tick and the restored buffers both reflect the setting.
    assert win2.act_word_wrap.isChecked()
    editor = win2._current_editor()
    assert editor.lineWrapMode() \
        == QPlainTextEdit.LineWrapMode.WidgetWidth


def test_sessions_without_a_word_wrap_setting_stay_unwrapped(
        window_factory, session_file):
    # Session files written before the setting existed lack the field;
    # they must restore with word wrap off, never crash.
    SessionStore(session_file).save({
        "tabs": [{"path": None, "content": "hello\n", "modified": False}],
        "active": 0,
    })
    win = window_factory()
    assert not win.act_word_wrap.isChecked()
    assert win._current_editor().lineWrapMode() \
        == QPlainTextEdit.LineWrapMode.NoWrap

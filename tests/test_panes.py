"""Tests for split panes (View → Vertical Split / Single Pane).

Covers the Sublime-style grouping in pane.py + main_window.py: each pane
has its own tabs, editor stack and minimap; clicking a pane activates
it; merging panes loses no tab; the split layout (every tab's pane plus
the active pane) round-trips through the session, and flat version-1
sessions still restore as a single pane.
"""

import json

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent, QPalette

from editor import EDITOR_BG, INACTIVE_EDITOR_BG
from session import SessionStore


def _write(tmp_path, name, content):
    path = tmp_path / name
    path.write_text(content)
    return path


def _mouse_press(qapp, widget, x=10, y=10):
    """Deliver a real mouse press to *widget* (through event filters,
    unlike calling mousePressEvent directly)."""
    point = QPointF(x, y)
    event = QMouseEvent(QEvent.Type.MouseButtonPress, point, point,
                        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                        Qt.NoModifier)
    qapp.sendEvent(widget, event)


def _titles(pane):
    return [pane.tabs.tabText(i) for i in range(pane.tabs.count())]


def _base_color(editor):
    return editor.palette().color(QPalette.ColorRole.Base)


def test_split_creates_independent_panes(window):
    pane0 = window._panes[0]
    window._split_pane()
    assert len(window._panes) == 2
    pane1 = window._panes[1]
    assert window._splitter.count() == 2
    # Each pane owns its own tab bar, editor stack and minimap.
    assert pane0.tabs is not pane1.tabs
    assert pane0.stack is not pane1.stack
    assert pane0.minimap is not pane1.minimap
    # The original tab stays in pane 0; the new pane starts with a
    # fresh empty tab (the initial tab is Untitled-1, so this one is
    # Untitled-2) and becomes the active pane.
    assert pane0.stack.count() == 1
    assert pane1.stack.count() == 1
    assert _titles(pane1) == ["Untitled-2"]
    assert pane1.current_editor().toPlainText() == ""
    assert window._current_editor() is pane1.current_editor()
    assert window._active_pane is pane1
    assert window.tabs is pane1.tabs
    assert window._pages is pane1.stack


def test_vertical_split_button_splits_its_pane(window):
    pane0 = window._panes[0]
    button = pane0.vertical_split_button
    assert not button.icon().isNull()
    assert "Vertical Split" in button.toolTip()

    button.click()

    assert len(window._panes) == 2
    pane1 = window._panes[1]
    assert window._splitter.indexOf(pane1) == 1
    assert pane0.stack.count() == 1  # its tab stayed put
    assert pane1.stack.count() == 1  # the split's fresh empty tab
    assert window._active_pane is pane1
    # Every pane carries its own button.
    assert pane1.vertical_split_button is not button


def test_vertical_split_button_in_inactive_pane_splits_that_pane(window):
    pane0 = window._panes[0]
    window._split_pane()
    pane1 = window._panes[1]
    window._activate_pane(pane0)

    # A synthetic click() bypasses the press-driven activation filter, so
    # this only splits pane 1 (inserting after it, not after the active
    # pane 0) if the button requests a split of its own pane.
    pane1.vertical_split_button.click()

    assert len(window._panes) == 3
    assert window._panes[1] is pane1
    assert window._panes[0] is pane0
    assert window._active_pane is window._panes[2]


def test_vertical_split_button_sits_above_the_minimap(window, qapp):
    from pane import _SPLIT_RIGHT_MARGIN

    window.show()
    qapp.processEvents()
    pane = window._panes[0]
    button = pane.vertical_split_button
    # Hard right in the tab bar (held a small margin off the pane's edge)
    # and above the minimap column...
    assert button.x() + button.width() == pane.width() - _SPLIT_RIGHT_MARGIN
    assert button.y() + button.height() <= pane.minimap.y()
    assert button.x() >= pane.minimap.x()
    # ...but only as big as its icon, not the width of that column.
    assert button.width() == button.iconSize().width()
    assert button.height() == button.iconSize().height()


def test_new_files_go_to_the_active_pane(window):
    pane0 = window._panes[0]
    window._split_pane()
    pane1 = window._panes[1]
    # The split itself opened one fresh tab in pane 1.
    assert pane1.stack.count() == 1
    window.new_file()
    assert pane1.stack.count() == 2
    assert pane0.stack.count() == 1  # only the initial untitled tab

    window._activate_pane(pane0)
    window.new_file()
    assert pane0.stack.count() == 2
    assert pane1.stack.count() == 2


def test_click_activates_the_pane(window, tmp_path, qapp):
    window.show()
    qapp.processEvents()
    window.close_tab(0)  # drop the initial untitled tab
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    pane0 = window._panes[0]
    editor0 = pane0.current_editor()
    window._split_pane()
    pane1 = window._panes[1]
    assert window._active_pane is pane1

    # Clicking pane 0's editor viewport activates pane 0.
    _mouse_press(qapp, editor0.viewport())
    assert window._active_pane is pane0
    assert window._current_editor() is editor0

    # Clicking pane 1's tab bar switches back.
    _mouse_press(qapp, pane1.tabs, x=10, y=5)
    assert window._active_pane is pane1


def test_closing_tab_in_inactive_pane(window, tmp_path):
    window.close_tab(0)  # drop the initial untitled tab
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    pane0 = window._panes[0]
    window._split_pane()
    pane1 = window._panes[1]
    window.open_file(str(_write(tmp_path, "b.txt", "b\n")))
    editor_b = window._current_editor()
    assert window._active_pane is pane1

    # The inactive pane's own close request carries its own index and
    # closes its tab without activating it (clean buffer: no prompt).
    # That was pane 0's last tab, so the pane itself closes too — the
    # split collapses back to the (still active) pane 1.
    pane0.tab_close_requested.emit(0)
    assert pane0 not in window._panes
    assert window._panes == [pane1]
    assert window._splitter.count() == 1
    assert pane1.stack.count() == 2  # the split's fresh tab + b.txt
    assert window._active_pane is pane1
    assert window._current_editor() is editor_b
    assert not window.act_single_pane.isEnabled()


def test_closing_last_tab_of_active_pane_closes_the_pane(window):
    pane0 = window._panes[0]
    editor0 = pane0.current_editor()
    window._split_pane()
    pane1 = window._panes[1]
    assert window._active_pane is pane1

    # Pane 1's only tab is the fresh one the split opened: closing it
    # closes the pane and hands activation back to pane 0.
    window.close_current_tab()
    assert window._panes == [pane0]
    assert pane1 not in window._panes
    assert window._splitter.count() == 1
    assert window._active_pane is pane0
    assert window._current_editor() is editor0
    assert window.tabs is pane0.tabs
    assert not window.act_single_pane.isEnabled()


def test_closing_last_tab_of_first_pane_closes_it(window, tmp_path):
    # The fallback for pane 0 can only come from the right.
    window.close_tab(0)
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    pane0 = window._panes[0]
    window._split_pane()
    pane1 = window._panes[1]
    editor1 = pane1.current_editor()
    window._activate_pane(pane0)
    window.close_current_tab()  # pane 0's only tab
    assert window._panes == [pane1]
    assert window._active_pane is pane1
    assert window._current_editor() is editor1


def test_closing_non_last_tab_keeps_the_pane(window, tmp_path):
    window.close_tab(0)
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    window.open_file(str(_write(tmp_path, "b.txt", "b\n")))
    pane0 = window._panes[0]
    window._split_pane()
    window._activate_pane(pane0)
    # b.txt is not pane 0's last tab (a.txt remains), so pane 0 stays.
    window.close_current_tab()
    assert window._panes[0] is pane0
    assert len(window._panes) == 2
    assert _titles(pane0) == ["a.txt"]
    assert window._active_pane is pane0


def test_closing_last_tab_in_the_only_pane_keeps_it(window):
    # A window must always have a pane to put new tabs in, so the sole
    # pane stays (empty) when its last tab is closed.
    window.close_current_tab()
    assert len(window._panes) == 1
    assert window._splitter.count() == 1
    assert window.tabs.count() == 0
    assert window._current_editor() is None


def test_merge_keeps_every_tab_and_the_active_tab(window, tmp_path):
    window.close_tab(0)
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    window._split_pane()
    window.open_file(str(_write(tmp_path, "b.txt", "b\n")))
    # b.txt is pane 1's (the active pane's) current tab; pane 1 also
    # still holds the fresh empty tab the split opened.
    window._merge_panes()
    assert len(window._panes) == 1
    assert window._splitter.count() == 1
    assert set(_titles(window._panes[0])) == {"a.txt", "b.txt", "Untitled-1"}
    assert window.tabs.tabText(window.tabs.currentIndex()) == "b.txt"
    assert window._current_editor().file_path.endswith("b.txt")


def test_split_roundtrips_through_the_session(window_factory, tmp_path):
    win = window_factory()
    win.close_tab(0)
    win.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    win._split_pane()
    # The split opened a fresh tab in pane 1; edit that buffer.
    editor = win._current_editor()
    editor.insertPlainText("pane one notes\n")  # a real edit: dirty buffer
    assert editor.document().isModified()
    win.close()  # persists the session immediately (closeEvent)

    win2 = window_factory()
    assert len(win2._panes) == 2
    pane0, pane1 = win2._panes
    assert pane0.stack.widget(0).toPlainText() == "a\n"
    assert pane1.stack.widget(0).toPlainText() == "pane one notes\n"
    assert win2._active_pane is pane1
    # The inactive side keeps its inactive styling after a restore.
    assert pane0.tabs.styleSheet() != ""
    assert pane1.tabs.styleSheet() == ""


def test_empty_active_pane_in_a_session_still_restores(window_factory,
                                                       session_file,
                                                       tmp_path):
    # Live UI never leaves an empty pane behind any more (closing a
    # pane's last tab closes the pane), but a session written by an
    # older version may still describe one: tabs only in pane 0 with
    # pane 1 active.  Restore recreates it via the active_pane index.
    path = _write(tmp_path, "doc.txt", "hello\n")
    SessionStore(session_file).save({
        "tabs": [{"path": str(path), "content": "hello\n",
                  "modified": False, "pane": 0}],
        "active": 0,
        "active_pane": 1,
    })
    win = window_factory()
    assert len(win._panes) == 2
    assert win._active_pane is win._panes[1]
    assert win._panes[1].stack.count() == 0
    assert win._panes[0].current_editor().toPlainText() == "hello\n"


def test_flat_v1_session_restores_as_a_single_pane(window_factory,
                                                   session_file, tmp_path):
    path = _write(tmp_path, "doc.txt", "hello\n")
    # Flat version-1 shape: no "pane" fields, no "active_pane".
    SessionStore(session_file).save({
        "tabs": [{"path": str(path), "title": None, "content": "hello\n",
                  "modified": False, "cursor": [0, 0]}],
        "active": 0,
    })
    win = window_factory()
    assert len(win._panes) == 1
    assert win._current_editor().toPlainText() == "hello\n"


def test_untitled_names_are_unique_across_panes(window):
    window.close_tab(0)  # drop the initial untitled tab
    pane0 = window._panes[0]
    window._split_pane()
    pane1 = window._panes[1]
    # The split's fresh tab in pane 1 took the first global name.
    assert _titles(pane1) == ["Untitled-1"]
    window._activate_pane(pane0)
    window.new_file()  # in pane 0
    assert _titles(pane0) == ["Untitled-2"]


def test_view_menu_has_split_actions(window):
    view_menus = [a.menu() for a in window.menuBar().actions()
                  if a.menu() is not None and a.menu().title() == "&View"]
    assert len(view_menus) == 1
    texts = [action.text() for action in view_menus[0].actions()]
    assert "Vertical Split" in texts
    assert "Single Pane" in texts
    assert not window.act_single_pane.isEnabled()
    window._split_pane()
    assert window.act_single_pane.isEnabled()
    window._merge_panes()
    assert not window.act_single_pane.isEnabled()


def test_inactive_pane_editor_background(window):
    editor = window._current_editor()  # pane 0's initial tab
    assert _base_color(editor) == EDITOR_BG
    window._split_pane()
    pane0 = window._panes[0]
    assert _base_color(editor) == INACTIVE_EDITOR_BG
    window._activate_pane(pane0)
    assert _base_color(editor) == EDITOR_BG


def test_find_bar_follows_the_active_pane(window, tmp_path):
    window.close_tab(0)
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    pane0 = window._panes[0]
    editor_a = pane0.current_editor()
    window._split_pane()
    window.open_file(str(_write(tmp_path, "b.txt", "b\n")))
    window.show_find_replace(False)
    assert window._find_dialog._editor is window._current_editor()

    window._activate_pane(pane0)
    assert window._find_dialog._editor is editor_a


def test_corrupt_pane_index_is_capped_on_restore(window_factory,
                                                 session_file, tmp_path):
    path = _write(tmp_path, "doc.txt", "hello\n")
    SessionStore(session_file).save({
        "tabs": [{"path": str(path), "content": "hello\n",
                  "modified": False, "pane": 999999}],
        "active": 0,
        "active_pane": 999999,
    })
    win = window_factory()
    # Capped at MAX_PANES instead of spinning up an endless pane row; the
    # tab itself survives in the (fallback) active pane.
    from main_window import MAX_PANES
    assert len(win._panes) == MAX_PANES
    contents = [pane.stack.widget(i).toPlainText()
                for pane in win._panes
                for i in range(pane.stack.count())]
    assert "hello\n" in contents


def test_session_state_records_pane_and_active_pane(window, tmp_path):
    window.close_tab(0)
    window.open_file(str(_write(tmp_path, "a.txt", "a\n")))
    window._split_pane()  # opens a fresh tab in pane 1
    state = window._session_state()
    assert [tab["pane"] for tab in state["tabs"]] == [0, 1]
    assert state["active_pane"] == 1
    assert state["active"] == 0
    # The persisted file carries the same fields (version stamped by
    # SessionStore).
    window._save_session_now()
    with open(window._session.path) as f:
        saved = json.load(f)
    assert saved["version"] == 2
    assert saved["active_pane"] == 1

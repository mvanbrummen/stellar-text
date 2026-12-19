"""Tests for Edit → Toggle Comment (commenting.py).

Covers the documented behaviour: line comments go after the line's
indentation, a selection ending at column 0 does not include that line,
blank lines are skipped, already-commented lines never get a second
prefix, block comments wrap/unwrap the selection, languages without
comment syntax are a no-op, and the whole toggle is a single undo step.
"""

from PySide6.QtGui import QKeySequence, QTextCursor

from commenting import comment_syntax, toggle_comment
from syntax_highlighter import LANGUAGES


def _select(editor, start: int, end: int):
    """Select [start, end) in the editor."""
    cursor = editor.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def _editor(qapp, text: str, language: str):
    from editor import CodeEditor

    editor = CodeEditor()
    editor.setPlainText(text)
    editor.set_syntax_language(language)
    return editor


# -- Menu wiring ----------------------------------------------------------------

def test_edit_menu_has_toggle_comment(window):
    edit_menus = [a.menu() for a in window.menuBar().actions()
                  if a.menu() is not None and a.menu().title() == "&Edit"]
    assert len(edit_menus) == 1
    actions = {action.text(): action for action in edit_menus[0].actions()}
    assert "Toggle Comment" in actions
    assert actions["Toggle Comment"].shortcut() == QKeySequence("Ctrl+/")


# -- Comment syntax coverage ------------------------------------------------------

def test_every_curated_language_has_comment_syntax_or_is_explicitly_skipped():
    # Languages without comment syntax are deliberately absent from the maps.
    no_comments = {"text", "json", "diff"}
    for _display, alias in LANGUAGES:
        assert comment_syntax(alias) is not None or alias in no_comments


# -- Line comments -----------------------------------------------------------------

def test_line_comment_toggles_selected_lines(qapp):
    editor = _editor(qapp, "def f():\n    return 1\n", "python")
    _select(editor, 0, 22)  # both lines
    toggle_comment(editor)
    assert editor.toPlainText() == "#def f():\n    #return 1\n"
    toggle_comment(editor)
    assert editor.toPlainText() == "def f():\n    return 1\n"


def test_no_selection_toggles_the_caret_line(qapp):
    editor = _editor(qapp, "one\ntwo\nthree\n", "python")
    block = editor.document().findBlockByNumber(1)
    cursor = editor.textCursor()
    cursor.setPosition(block.position() + 1)
    editor.setTextCursor(cursor)
    toggle_comment(editor)
    assert editor.toPlainText() == "one\n#two\nthree\n"


def test_blank_lines_are_skipped(qapp):
    editor = _editor(qapp, "a\n\nb\n", "python")
    editor.selectAll()
    toggle_comment(editor)
    assert editor.toPlainText() == "#a\n\n#b\n"


def test_line_comment_goes_after_the_indentation(qapp):
    editor = _editor(qapp, "    return 1\n", "python")
    editor.selectAll()
    toggle_comment(editor)
    assert editor.toPlainText() == "    #return 1\n"


def test_uncomment_drops_one_space(qapp):
    editor = _editor(qapp, "    # return 1\n", "python")
    editor.selectAll()
    toggle_comment(editor)
    assert editor.toPlainText() == "    return 1\n"


def test_mixed_selection_never_doubles_the_prefix(qapp):
    editor = _editor(qapp, "# already\nnot yet\n", "python")
    _select(editor, 0, 18)  # both lines
    toggle_comment(editor)
    assert editor.toPlainText() == "# already\n#not yet\n"
    toggle_comment(editor)
    assert editor.toPlainText() == "already\nnot yet\n"


def test_selection_ending_at_column_zero_excludes_that_line(qapp):
    editor = _editor(qapp, "one\ntwo\n", "python")
    _select(editor, 0, 4)  # "one\n" — ends at the start of line two
    toggle_comment(editor)
    assert editor.toPlainText() == "#one\ntwo\n"


def test_toggle_is_one_undo_step(qapp):
    editor = _editor(qapp, "code\n", "python")
    _select(editor, 0, 5)
    toggle_comment(editor)
    assert editor.toPlainText() == "#code\n"
    editor.undo()
    assert editor.toPlainText() == "code\n"


# -- Block comments ------------------------------------------------------------------

def test_block_comment_wraps_and_unwraps(qapp):
    editor = _editor(qapp, "<div>hello</div>", "html")
    _select(editor, 0, 16)  # the whole 16-character document
    toggle_comment(editor)
    assert editor.toPlainText() == "<!--<div>hello</div>-->"
    editor.selectAll()  # the selection now covers the wrapped comment
    toggle_comment(editor)
    assert editor.toPlainText() == "<div>hello</div>"


def test_block_comment_unwrap_ignores_whitespace_between_markers(qapp):
    editor = _editor(qapp, "<!--\nhello\n-->", "html")
    _select(editor, 5, 10)  # "hello"
    toggle_comment(editor)
    assert editor.toPlainText() == "hello"


def test_block_comment_unwraps_a_selection_covering_the_whole_comment(qapp):
    editor = _editor(qapp, "x <!-- hello --> y", "html")
    _select(editor, 2, 16)  # "<!-- hello -->"
    toggle_comment(editor)
    assert editor.toPlainText() == "x  hello  y"


def test_css_block_comment(qapp):
    editor = _editor(qapp, "color: red;", "css")
    _select(editor, 0, 11)
    toggle_comment(editor)
    assert editor.toPlainText() == "/*color: red;*/"


def test_empty_selection_is_a_noop_for_block_comments(qapp):
    editor = _editor(qapp, "hello", "css")
    cursor = editor.textCursor()
    cursor.setPosition(2)
    editor.setTextCursor(cursor)
    toggle_comment(editor)
    assert editor.toPlainText() == "hello"


# -- Unsupported languages ----------------------------------------------------------

def test_plain_text_is_a_noop(qapp):
    editor = _editor(qapp, "hello world\n", "text")
    _select(editor, 0, 11)
    toggle_comment(editor)
    assert editor.toPlainText() == "hello world\n"


def test_json_is_a_noop(qapp):
    editor = _editor(qapp, '{"a": 1}', "json")
    editor.selectAll()
    toggle_comment(editor)
    assert editor.toPlainText() == '{"a": 1}'
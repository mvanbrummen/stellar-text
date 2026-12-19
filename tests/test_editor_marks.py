"""Tests for the Sublime-style modified-line gutter marks (editor.py).

The marks compare the buffer against the on-disk baseline (the text it was
last opened or saved as); unsaved buffers have no baseline and never show
marks.  After edits the diff runs on a debounce timer, so a burst of typing
costs a single pass.
"""

import time

import pytest

from editor import MAX_DIFF_CHARS, CodeEditor


@pytest.fixture
def editor(qapp):
    return CodeEditor()


def wait_for_diff(editor, qapp, timeout=3.0):
    """Spin the event loop until the debounced diff timer has fired."""
    deadline = time.time() + timeout
    while editor._diff_timer.isActive() and time.time() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()


def test_set_plain_text_marks_the_document_modified(editor):
    # CodeEditor.setPlainText restores the QTextDocument semantics that
    # Qt 6.12.1's QPlainTextEdit.setPlainText drops: replacing the text
    # reports the buffer dirty.  Loaders of clean files clear the flag
    # explicitly afterwards (MainWindow._add_editor does).
    editor.setPlainText("alpha\n")
    assert editor.document().isModified()
    editor.document().setModified(False)
    assert not editor.document().isModified()


def test_clean_file_has_no_marks(editor):
    text = "alpha\nbeta\ngamma\ndelta\n"
    editor.setPlainText(text)
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text(text)
    assert not editor._modified_lines


def test_changed_line_is_marked(editor):
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("alpha\nbeta\ngamma\ndelta\n")
    editor.setPlainText("alpha\nBETA\ngamma\ndelta\n")
    editor._recompute_modified_lines()
    assert editor._modified_lines == {1}


def test_inserted_and_changed_lines_are_marked(editor):
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("alpha\nbeta\ngamma\ndelta\n")
    editor.setPlainText("alpha\nBETA\ngamma2\ngamma\ndelta\n")
    editor._recompute_modified_lines()
    assert editor._modified_lines == {1, 2}


def test_pure_deletion_marks_nothing(editor):
    # A deleted line has no counterpart to mark, and lines merely shifted
    # by the deletion above them are not flagged either.
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("alpha\nbeta\ngamma\ndelta\n")
    editor.setPlainText("alpha\ngamma\ndelta\n")
    editor._recompute_modified_lines()
    assert not editor._modified_lines


def test_two_separate_edits_mark_both_lines(editor):
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("one\ntwo\nthree\nfour\n")
    editor.setPlainText("ONE\ntwo\nthree\nFOUR\n")
    editor._recompute_modified_lines()
    assert editor._modified_lines == {0, 3}


def test_unsaved_buffer_never_shows_marks(editor):
    editor.setPlainText("totally\ndifferent\n")
    editor._recompute_modified_lines()
    assert editor.file_path is None
    assert not editor._modified_lines


def test_new_baseline_clears_marks(editor):
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("one\n")
    editor.setPlainText("two\n")
    editor._recompute_modified_lines()
    assert editor._modified_lines == {0}
    # A save points the editor at the new baseline; the marks update
    # immediately (a deliberate action, nothing to debounce).
    editor.set_baseline_text("two\n")
    assert not editor._modified_lines


def test_edit_schedules_debounced_diff(editor, qapp):
    editor.setPlainText("one\ntwo\n")
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("one\ntwo\n")
    editor._diff_timer.stop()
    # Edit the second line ("two") in place, like a real keystroke.
    block = editor.document().findBlockByNumber(1)
    cursor = editor.textCursor()
    cursor.setPosition(block.position() + len(block.text()))
    editor.setTextCursor(cursor)
    editor.insertPlainText("!")
    assert editor._diff_timer.isActive()
    wait_for_diff(editor, qapp)
    assert editor._modified_lines == {1}
    editor.undo()
    wait_for_diff(editor, qapp)
    assert not editor._modified_lines


def test_oversized_documents_are_not_diffed(editor):
    # Showing no marks in huge files beats a stalled UI.
    editor.file_path = "/fake/big.py"
    big = "x" * (MAX_DIFF_CHARS + 1)
    editor.set_baseline_text(big)
    editor.setPlainText("y" * (MAX_DIFF_CHARS + 1))
    editor._recompute_modified_lines()
    assert not editor._modified_lines


def test_gutter_with_marks_paints(editor, qapp):
    editor.setPlainText("a\nb\nc\n")
    editor.file_path = "/fake/file.py"
    editor.set_baseline_text("a\nb\nc\n")
    editor.setPlainText("a\nB\nc\n")
    editor._recompute_modified_lines()
    editor.resize(400, 200)
    editor.show()
    qapp.processEvents()
    assert not editor.grab().isNull()
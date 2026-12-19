"""Tests for language detection and the Pygments-backed highlighter.

The highlighter tokenizes the whole document in one pass per edit burst
(a dirty flag set from ``contentsChanged``) and caches coloured spans;
documents over MAX_HIGHLIGHT_CHARS are deliberately left unhighlighted.
"""

import pytest
from pygments.lexers import get_lexer_by_name
from pygments.token import Token
from PySide6.QtGui import QTextCursor, QTextDocument, QTextFormat

from syntax_highlighter import (LANGUAGES, MAX_HIGHLIGHT_CHARS, PALETTE,
                                StellarSyntaxHighlighter, detect_language,
                                display_name_for, language_key_for)


@pytest.mark.parametrize("path, expected", [
    ("script.py", "python"),
    ("data.json", "json"),
    ("Dockerfile", "dockerfile"),
    # *.sql is claimed by both the SQL and Transact-SQL lexers; detection
    # prefers plain SQL (Transact-SQL stays hand-selectable).
    ("query.SQL", "sql"),
    ("notes.unknownext", "text"),
    ("", "text"),
    (None, "text"),
])
def test_detect_language(path, expected):
    assert detect_language(path) == expected


def test_language_keys_prefer_curated_aliases():
    # Aliases and lexer names are both accepted; the stored/persisted key
    # is the curated alias whenever one exists.
    assert language_key_for(get_lexer_by_name("python3")) == "python"
    assert language_key_for(get_lexer_by_name("coffee")) == "CoffeeScript"
    assert display_name_for("python") == "Python"
    assert display_name_for("CoffeeScript") == "CoffeeScript"
    assert display_name_for("not-a-real-language") == "not-a-real-language"


def test_curated_language_list_is_unique():
    # The status-bar combo relies on findData(alias) being unambiguous.
    aliases = [alias for _, alias in LANGUAGES]
    assert len(aliases) == len(set(aliases))


def _highlight(text, language):
    doc = QTextDocument()
    doc.setPlainText(text)
    highlighter = StellarSyntaxHighlighter(doc, language)
    highlighter.rehighlight()
    return highlighter


def test_python_document_is_tokenized(qapp):
    highlighter = _highlight("def hello():\n    return 'world'\n", "python")
    assert highlighter.language == "python"
    # One Pygments pass produced coloured spans.
    assert highlighter._span_starts


def _layout_colors(block):
    """(start, length, colour) triples from a block's layout formats.

    QSyntaxHighlighter.setFormat() stores its formats in the block's
    text layout, not in the document fragments — checking fragment
    char formats (or toHtml()) would report no colours even when
    highlighting works."""
    colors = []
    for fmt_range in block.layout().formats():
        fmt = fmt_range.format
        if fmt.hasProperty(QTextFormat.Property.ForegroundBrush):
            colors.append((fmt_range.start, fmt_range.length,
                           fmt.foreground().color().name()))
    return colors


def test_highlighted_document_carries_layout_colours(qapp):
    # The spans are not merely computed: the document's blocks carry the
    # palette colours in their layout formats (what painting uses).
    # (Keep doc alive: the highlighter is a child of its document.)
    doc = QTextDocument()
    doc.setPlainText("def hello():\n")
    highlighter = StellarSyntaxHighlighter(doc, "python")
    highlighter.rehighlight()
    keyword_color = PALETTE[Token.Keyword][0]
    assert _layout_colors(doc.begin()) == [
        (0, 3, keyword_color), (4, 5, PALETTE[Token.Name.Function][0])]


def test_rehighlight_without_edits_does_not_retokenize(qapp):
    # Qt 6.12.1 emits contentsChanged after a rehighlight pass; that must
    # not re-arm the dirty flag and cost a second Pygments pass.
    doc = QTextDocument()
    doc.setPlainText("x = 1\n")
    highlighter = StellarSyntaxHighlighter(doc, "python")
    highlighter.rehighlight()
    passes = []
    original = highlighter._retokenize

    def counting():
        passes.append(1)
        return original()

    highlighter._retokenize = counting
    highlighter.rehighlight()
    assert not highlighter._dirty
    assert passes == []


def test_edit_repaints_colours_after_deferred_pass(qapp):
    # Qt highlights edited blocks before emitting contentsChanged, so an
    # edit first paints stale spans; the highlighter's deferred pass
    # repaints them with the new tokenization.
    doc = QTextDocument()
    doc.setPlainText("x = 1\n")
    highlighter = StellarSyntaxHighlighter(doc, "python")
    highlighter.rehighlight()
    cursor = QTextCursor(doc)
    cursor.setPosition(4)
    cursor.setPosition(5, QTextCursor.MoveMode.KeepAnchor)
    cursor.insertText("'hi'")
    assert highlighter._dirty
    qapp.processEvents()
    assert not highlighter._dirty
    assert (4, 4, PALETTE[Token.Literal.String][0]) in \
        _layout_colors(doc.begin())


def test_plain_text_produces_no_spans(qapp):
    highlighter = _highlight("def hello():\n", "text")
    assert highlighter._is_plain
    assert not highlighter._span_starts


def test_unknown_language_falls_back_to_plain_text(qapp):
    highlighter = _highlight("whatever\n", "definitely-not-a-language")
    assert highlighter.language == "text"
    assert not highlighter._span_starts


def test_oversized_documents_are_not_highlighted(qapp):
    # Leaving huge files unhighlighted beats a stalled interface.
    highlighter = _highlight("x" * (MAX_HIGHLIGHT_CHARS + 1), "python")
    assert not highlighter._span_starts


def test_edits_mark_the_highlighter_dirty(qapp):
    doc = QTextDocument()
    doc.setPlainText("x = 1\n")
    highlighter = StellarSyntaxHighlighter(doc, "python")
    highlighter.rehighlight()
    assert not highlighter._dirty
    # One pass per burst of edits, not one per keystroke: any change to
    # the document re-arms the dirty flag.
    doc.setPlainText("x = 2\n")
    assert highlighter._dirty
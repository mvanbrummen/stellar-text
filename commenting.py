"""Comment toggling for Stellar Text (Edit → Toggle Comment).

Sublime-style toggling for the languages the editor highlights: the lines
touched by the selection get their line comment (``#``, ``//``, ``--``,
``%``, ``!`` or ``;``) added or removed, and block comments (``<!-- -->``,
``/* */`` or ``(* *)``) wrap or unwrap the selected region.

The syntax map below is keyed by the same language keys the highlighter
uses (Pygments aliases — see ``syntax_highlighter.LANGUAGES``); languages
without comment syntax (Plain Text, JSON, Diff) are a deliberate no-op.
"""

import re
from typing import TYPE_CHECKING

from PySide6.QtGui import QTextCursor

if TYPE_CHECKING:
    from editor import CodeEditor

# --- Comment syntax per language ----------------------------------------------
# Line comments: the prefix inserted after a line's indentation.  Keys are
# Pygments aliases — the same keys the status-bar selector and the session
# file use.
LINE_COMMENTS = {
    "bash": "#",
    "c": "//",
    "cmake": "#",
    "csharp": "//",
    "cpp": "//",
    "dart": "//",
    "dockerfile": "#",
    "elixir": "#",
    "erlang": "%",
    "fsharp": "//",
    "fortran": "!",
    "go": "//",
    "graphql": "#",
    "groovy": "//",
    "haskell": "--",
    "ini": ";",
    "java": "//",
    "javascript": "//",
    "julia": "#",
    "kotlin": "//",
    "latex": "%",
    "lua": "--",
    "make": "#",
    "objective-c": "//",
    "pascal": "//",
    "perl": "#",
    "php": "//",
    "powershell": "#",
    "prolog": "%",
    "python": "#",
    "ruby": "#",
    "rust": "//",
    "scala": "//",
    "scheme": ";",
    "sql": "--",
    "swift": "//",
    "toml": "#",
    "tsql": "--",
    "typescript": "//",
    "verilog": "//",
    "vhdl": "--",
    "yaml": "#",
    "zig": "//",
}

# Block comments: (open, close) pairs that wrap a region.
BLOCK_COMMENTS = {
    "css": ("/*", "*/"),
    "html": ("<!--", "-->"),
    "markdown": ("<!--", "-->"),
    "ocaml": ("(*", "*)"),
    "xml": ("<!--", "-->"),
}


def comment_syntax(language: str):
    """Return the comment syntax for a language key.

    ``("line", prefix)`` or ``("block", open, close)``; ``None`` when the
    language has no comment syntax we know of (Plain Text, JSON, Diff,
    and anything outside the maps above)."""
    if language in LINE_COMMENTS:
        return ("line", LINE_COMMENTS[language])
    if language in BLOCK_COMMENTS:
        open_tag, close_tag = BLOCK_COMMENTS[language]
        return ("block", open_tag, close_tag)
    return None


def toggle_comment(editor: "CodeEditor"):
    """Toggle comments on the lines touched by the editor's selection.

    With no selection, the caret's line is toggled.  The whole operation
    is a single undo step; languages without comment syntax are a no-op."""
    syntax = comment_syntax(editor.syntax_language)
    if syntax is None:
        return
    if syntax[0] == "line":
        _toggle_line_comment(editor, syntax[1])
    else:
        _toggle_block_comment(editor, syntax[1], syntax[2])


# -- Line comments ----------------------------------------------------------------

def _toggle_line_comment(editor: "CodeEditor", prefix: str):
    """Add or remove ``prefix`` on the non-empty lines of the selection.

    Sublime-style: when every non-empty line is already commented the
    prefix comes off (together with one space after it), otherwise the
    uncommented lines get it — lines that already carry it are left
    alone, so no ``##`` piles up.  The prefix goes after the line's
    indentation, and blank lines are never touched.  A selection is kept
    over the touched lines, so toggling again uncomments the same lines."""
    document = editor.document()
    cursor = editor.textCursor()
    had_selection = cursor.hasSelection()
    if had_selection:
        first_pos = cursor.selectionStart()
        # A line is only touched when a character on it is selected, so a
        # selection ending at column 0 does not include that line.
        last_pos = cursor.selectionEnd() - 1
    else:
        first_pos = last_pos = cursor.position()

    first_block = document.findBlock(first_pos)
    last_block = document.findBlock(last_pos)
    if not first_block.isValid() or not last_block.isValid():
        return

    blocks = []
    block = first_block
    while block.isValid() and block.blockNumber() <= last_block.blockNumber():
        blocks.append(block)
        block = block.next()
    texts = [block.text() for block in blocks]
    nonblank = [text for text in texts if text.strip()]
    if not nonblank:
        return
    uncomment = all(text.lstrip().startswith(prefix) for text in nonblank)

    new_texts = []
    for text in texts:
        stripped = text.lstrip()
        indent = text[:len(text) - len(stripped)]
        if not stripped:
            new_texts.append(text)            # blank lines stay as they are
        elif uncomment:
            rest = stripped[len(prefix):]     # every line matches, by definition
            if rest.startswith(" "):
                rest = rest[1:]               # "# foo" -> "foo", not " foo"
            new_texts.append(indent + rest)
        elif stripped.startswith(prefix):
            new_texts.append(text)            # already commented: leave it
        else:
            new_texts.append(indent + prefix + stripped)
    if new_texts == texts:
        return

    # One replace of the whole touched range keeps it a single undo step.
    # The range stops before the last line's newline, so the block's own
    # terminator (and the document's trailing newline) survive.
    start = first_block.position()
    end = last_block.position() + len(texts[-1])
    chunk = "\n".join(new_texts)
    edit_cursor = editor.textCursor()
    edit_cursor.beginEditBlock()
    edit_cursor.setPosition(start)
    edit_cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    edit_cursor.insertText(chunk)
    edit_cursor.endEditBlock()

    # Keep the touched lines selected (Sublime-style).  Qt would otherwise
    # shift the old selection around the edit, and a second toggle would
    # act on the wrong lines.
    if had_selection:
        _keep_selection(editor, start, start + len(chunk))


# -- Block comments ------------------------------------------------------------------

def _toggle_block_comment(editor: "CodeEditor", open_tag: str,
                          close_tag: str):
    """Wrap the selection in ``open``/``close``, or unwrap it again.

    Three cases, in order: the selection covers a whole comment (markers
    included), the markers directly surround the selection (only
    whitespace in between, possibly across lines), or neither — in which
    case the selection gets wrapped.  An empty selection is a no-op."""
    cursor = editor.textCursor()
    if not cursor.hasSelection():
        return
    start = cursor.selectionStart()
    end = cursor.selectionEnd()
    text = editor.document().toPlainText()
    selected = text[start:end]

    edit_cursor = editor.textCursor()
    edit_cursor.beginEditBlock()
    if (len(selected) >= len(open_tag) + len(close_tag)
            and selected.startswith(open_tag)
            and selected.endswith(close_tag)):
        inner = selected[len(open_tag):len(selected) - len(close_tag)]
        if open_tag not in inner and close_tag not in inner:
            # The selection is a whole comment: drop its markers.  The
            # closing marker goes first — it sits further right, so the
            # opening marker's positions stay valid.
            _remove_range(edit_cursor, end - len(close_tag), end)
            _remove_range(edit_cursor, start, start + len(open_tag))
            edit_cursor.endEditBlock()
            # Keep the (now bare) content selected.
            _keep_selection(editor, start + len(open_tag),
                            end - len(close_tag))
            return
    # Markers directly around the selection (whitespace in between,
    # possibly across lines) count as the comment.
    open_re = re.compile(re.escape(open_tag) + r"[\s]*$")
    close_re = re.compile(r"^[\s]*" + re.escape(close_tag))
    m_open = open_re.search(text[:start])
    m_close = close_re.match(text[end:])
    if m_open and m_close:
        _remove_range(edit_cursor, end + m_close.start(), end + m_close.end())
        _remove_range(edit_cursor, m_open.start(), m_open.end())
        # The selected text did not move; keep it selected.
        _keep_selection(editor, start, end)
    else:
        edit_cursor.setPosition(end)
        edit_cursor.insertText(close_tag)
        edit_cursor.setPosition(start)
        edit_cursor.insertText(open_tag)
        # Keep the whole wrapped comment selected, so toggling again
        # unwraps it.
        _keep_selection(editor, start,
                        start + len(open_tag) + len(selected) + len(close_tag))
    edit_cursor.endEditBlock()


def _keep_selection(editor: "CodeEditor", start: int, end: int):
    """Select [start, end) in the editor after an edit."""
    cursor = editor.textCursor()
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)


def _remove_range(cursor: QTextCursor, start: int, end: int):
    """Delete the document range [start, end) via ``cursor``."""
    cursor.setPosition(start)
    cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
    cursor.removeSelectedText()
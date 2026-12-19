"""Syntax highlighting for Stellar Text.

Sublime-style highlighting powered by Pygments: opening a file enables the
language that matches its extension, and the status bar's language selector
(bottom-right) can override it at any time.

Design notes
------------
The whole document is tokenized in a single Pygments pass and the coloured
token spans are cached; each QSyntaxHighlighter block then applies only the
spans that fall inside it.  A dirty flag (set from ``contentsChanged``)
makes the tokenization run at most once per burst of edits, no matter how
many blocks Qt decides to re-highlight.  On Qt 6.12.1 ``contentsChanged``
also fires spuriously after a rehighlight pass and *after* edited blocks
have already been highlighted, so ``_mark_dirty()`` cross-checks the
document revision the spans were tokenized from and schedules a deferred
re-highlight for genuine changes (see ``rehighlight()`` / ``_mark_dirty()``).

Block indices are carried through ``setCurrentBlockState`` /
``previousBlockState`` (each block stores its own index), which survives
full passes, in-block edits, line splits and line deletions.  ``setFormat``
only works inside ``highlightBlock`` and expects block-relative offsets,
hence the conversion from the absolute span positions.
"""

import os
from bisect import bisect_right

from pygments.lexers import (get_lexer_by_name, get_lexer_for_filename,
                             TextLexer)
from pygments.token import Token
from pygments.util import ClassNotFound

from PySide6.QtCore import QTimer
from PySide6.QtGui import QColor, QSyntaxHighlighter, QTextCharFormat

# --- One Dark palette --------------------------------------------------------
# Maps token types to (colour, italic).  A token that matches no entry walks
# up its parent chain, so e.g. String.Doc inherits from String.
PALETTE = {
    Token.Comment:          ("#5c6370", True),
    Token.Keyword:          ("#c678dd", False),
    Token.Keyword.Constant: ("#d19a66", False),
    Token.Keyword.Type:     ("#e5c07b", False),
    Token.Name.Function:    ("#61afef", False),
    Token.Name.Class:       ("#e5c07b", False),
    Token.Name.Builtin:     ("#e5c07b", False),
    Token.Name.Decorator:   ("#e5c07b", False),
    Token.Literal.String:   ("#98c379", False),
    Token.Literal.Number:   ("#d19a66", False),
    Token.Literal.Date:     ("#d19a66", False),
    Token.Operator:         ("#56b6c2", False),
    Token.Error:            ("#e06c75", False),
    Token.Generic.Heading:  ("#e5c07b", False),
}

# Documents larger than this are left unhighlighted: Pygments manages
# roughly 1.4 MB/s, which would make typing in huge files feel sluggish.
MAX_HIGHLIGHT_CHARS = 256 * 1024

# Languages offered by the status-bar selector as (display name, Pygments
# alias) pairs.  "Plain Text" is first and is the default for new files and
# unknown extensions.  Pygments ships lexers for hundreds more languages;
# a detected language missing from this list is added to the selector on
# the fly (see display_name_for).
LANGUAGES = [
    ("Plain Text", "text"),
    ("Bash", "bash"),
    ("C", "c"),
    ("C++", "cpp"),
    ("C#", "csharp"),
    ("CMake", "cmake"),
    ("CSS", "css"),
    ("Dart", "dart"),
    ("Diff", "diff"),
    ("Dockerfile", "dockerfile"),
    ("Elixir", "elixir"),
    ("Erlang", "erlang"),
    ("F#", "fsharp"),
    ("Fortran", "fortran"),
    ("Go", "go"),
    ("GraphQL", "graphql"),
    ("Groovy", "groovy"),
    ("Haskell", "haskell"),
    ("HTML", "html"),
    ("INI", "ini"),
    ("Java", "java"),
    ("JavaScript", "javascript"),
    ("JSON", "json"),
    ("Julia", "julia"),
    ("Kotlin", "kotlin"),
    ("LaTeX", "latex"),
    ("Lua", "lua"),
    ("Makefile", "make"),
    ("Markdown", "markdown"),
    ("Objective-C", "objective-c"),
    ("OCaml", "ocaml"),
    ("Pascal", "pascal"),
    ("Perl", "perl"),
    ("PHP", "php"),
    ("PowerShell", "powershell"),
    ("Prolog", "prolog"),
    ("Python", "python"),
    ("Ruby", "ruby"),
    ("Rust", "rust"),
    ("Scala", "scala"),
    ("Scheme", "scheme"),
    ("SQL", "sql"),
    ("Swift", "swift"),
    ("TOML", "toml"),
    ("Transact-SQL", "tsql"),
    ("TypeScript", "typescript"),
    ("Verilog", "verilog"),
    ("VHDL", "vhdl"),
    ("XML", "xml"),
    ("YAML", "yaml"),
    ("Zig", "zig"),
]

_CURATED_ALIASES = frozenset(alias for _, alias in LANGUAGES)

# QTextCharFormat instances are value objects; sharing one cached instance
# per (colour, italic) pair keeps the highlighter allocation-free.
_FMT_CACHE = {}


def _char_format(color: str, italic: bool) -> QTextCharFormat:
    key = (color, italic)
    fmt = _FMT_CACHE.get(key)
    if fmt is None:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        if italic:
            fmt.setFontItalic(True)
        _FMT_CACHE[key] = fmt
    return fmt


def language_key_for(lexer) -> str:
    """Stable key for a lexer: its curated alias, else the lexer's name.

    The key is what the status-bar combo stores and what the session file
    persists; ``get_lexer_by_name()`` accepts both forms."""
    for alias in lexer.aliases:
        if alias in _CURATED_ALIASES:
            return alias
    return lexer.name


def display_name_for(key: str) -> str:
    """Human-readable name for a language key (used for combo labels)."""
    for display, alias in LANGUAGES:
        if alias == key:
            return display
    try:
        return get_lexer_by_name(key).name
    except ClassNotFound:
        return key


def detect_language(path: str) -> str:
    """Language key for a file path, guessed from its extension.

    Falls back to ``"text"`` (Plain Text) when the extension is unknown.
    Both the original and the lower-cased basename are tried: Pygments
    matches some filename patterns case-sensitively ("Dockerfile") while
    others only resolve lower-cased ("query.SQL")."""
    if not path:
        return "text"
    basename = os.path.basename(path)
    # *.sql is claimed by several Pygments lexers (SQL, Transact-SQL and
    # SQL+Jinja); with no code to analyse, Pygments breaks the tie by lexer
    # class name and picks Transact-SQL.  Plain SQL is the expected default
    # for a .sql file — Transact-SQL stays available in the selector.
    if basename.lower().endswith(".sql"):
        return "sql"
    for candidate in (basename, basename.lower()):
        try:
            lexer = get_lexer_for_filename(candidate)
        except ClassNotFound:
            continue
        return language_key_for(lexer)
    return "text"


class StellarSyntaxHighlighter(QSyntaxHighlighter):
    """Pygments-backed highlighting in the One Dark colour scheme."""

    def __init__(self, document, language: str = "text"):
        super().__init__(document)
        # Cached spans of the whole document: three parallel lists sorted by
        # start position (token spans never overlap).
        self._span_starts = []
        self._span_ends = []
        self._span_fmts = []
        # Absolute position of every document block; highlightBlock does not
        # receive the block itself, only its text.
        self._block_pos = []
        # Per-token-type format memo (the palette walk is repeated per pass).
        self._fmt_memo = {}
        self._dirty = True
        # Document revision the cached spans were tokenized from (see
        # _mark_dirty); None until the first tokenization.
        self._tokenized_revision = None
        # True while an explicit rehighlight() pass is running (see
        # rehighlight()).
        self._in_rehighlight = False
        # True while a deferred rehighlight (see _mark_dirty) is pending.
        self._rehighlight_scheduled = False
        self._lexer = None
        self._is_plain = True
        self._set_lexer(language)
        document.contentsChanged.connect(self._mark_dirty)

    # -- Language -----------------------------------------------------------

    @property
    def language(self) -> str:
        """Key of the active language (a Pygments alias or lexer name)."""
        return self._language

    def set_language(self, name: str):
        """Switch language and re-highlight immediately."""
        self._set_lexer(name)
        self._dirty = True
        self.rehighlight()

    def _set_lexer(self, name: str):
        try:
            lexer = get_lexer_by_name(name)
        except ClassNotFound:
            lexer = TextLexer()
        self._language = language_key_for(lexer)
        self._lexer = lexer
        # Plain text produces no spans at all: skip tokenizing it entirely.
        self._is_plain = isinstance(lexer, TextLexer)

    # -- Highlighting ---------------------------------------------------------

    def rehighlight(self):
        """Run a full highlighting pass, ignoring its contentsChanged.

        Qt 6.12.1 emits contentsChanged after a rehighlight pass even
        though the text did not change (and bumps the revision for the
        pass), which would otherwise re-arm _dirty and cost a second
        tokenization on the next pass.  The emission happens inside
        this call, so suppress _mark_dirty for its duration and adopt
        the pass's revision as the tokenized one afterwards."""
        self._in_rehighlight = True
        try:
            super().rehighlight()
        finally:
            self._in_rehighlight = False
        document = self.document()
        if document is not None:
            self._tokenized_revision = document.revision()

    def _mark_dirty(self):
        if self._in_rehighlight:
            return
        document = self.document()
        if (document is not None
                and self._tokenized_revision is not None
                and document.revision() == self._tokenized_revision):
            # contentsChanged with no revision change since the last
            # tokenization: on Qt 6.12.1 rehighlight() emits a spurious
            # contentsChanged after the highlighting pass, which must not
            # re-arm the dirty flag (it would cost a second tokenization
            # on the next pass).  A real edit bumps the revision before
            # emitting the signal, so it still marks the spans stale.
            return
        self._dirty = True
        # Qt 6.12.1 highlights the edited blocks *before* emitting
        # contentsChanged, so those blocks were just painted from the
        # stale spans and Qt will not highlight them again.  Schedule a
        # deferred rehighlight (coalesced to one per burst) to repaint
        # them from the fresh spans; if a layout-triggered highlightBlock
        # gets there first and clears _dirty, the timer does nothing.
        if not self._rehighlight_scheduled:
            self._rehighlight_scheduled = True
            QTimer.singleShot(0, self, self._rehighlight_deferred)

    def _rehighlight_deferred(self):
        self._rehighlight_scheduled = False
        if self._dirty:
            self.rehighlight()

    def _retokenize(self):
        """Tokenize the whole document and rebuild the span/block caches."""
        document = self.document()
        if document is not None:
            self._tokenized_revision = document.revision()
        self._span_starts = []
        self._span_ends = []
        self._span_fmts = []
        self._block_pos = []
        if document is None or self._is_plain:
            return
        text = document.toPlainText()
        if len(text) > MAX_HIGHLIGHT_CHARS:
            # Too big to tokenize quickly: leave the document unhighlighted
            # rather than stall the interface.
            return
        # Absolute position of every block (walked once per edit burst).
        block = document.begin()
        while block.isValid():
            self._block_pos.append(block.position())
            block = block.next()
        # One Pygments pass over the whole document; keep only coloured spans.
        for pos, token_type, value in \
                self._lexer.get_tokens_unprocessed(text):
            if value:
                fmt = self._format_for(token_type)
                if fmt is not None:
                    self._span_starts.append(pos)
                    self._span_ends.append(pos + len(value))
                    self._span_fmts.append(fmt)

    def _format_for(self, token_type):
        """Cached format for a token type, walking the token hierarchy."""
        if token_type in self._fmt_memo:
            return self._fmt_memo[token_type]
        fmt = None
        node = token_type
        while node is not None:
            entry = PALETTE.get(node)
            if entry is not None:
                fmt = _char_format(*entry)
                break
            node = node.parent
        self._fmt_memo[token_type] = fmt
        return fmt

    def highlightBlock(self, text: str):
        # Carry the block index through the block state: each block stores
        # its own index, so previousBlockState() yields the previous index
        # (-1 for block 0, and after a full rehighlight).  This stays correct
        # across full passes, in-block edits, line splits and deletions.
        previous = self.previousBlockState()
        index = previous + 1 if previous >= 0 else 0
        self.setCurrentBlockState(index)

        if self._dirty:
            self._retokenize()
            self._dirty = False
        if not self._span_starts or index >= len(self._block_pos):
            return

        start = self._block_pos[index]
        end = start + len(text)
        # First span ending after this block starts; spans are disjoint and
        # sorted, so everything from there on is a candidate.
        i = bisect_right(self._span_ends, start)
        count = len(self._span_starts)
        while i < count:
            span_start = self._span_starts[i]
            if span_start >= end:
                break
            span_end = self._span_ends[i]
            # Convert to block-relative offsets (setFormat requires them);
            # spans clipped at the block edges keep their visible parts.
            rel_start = span_start - start if span_start > start else 0
            rel_end = span_end - start if span_end < end else len(text)
            if rel_end > rel_start:
                self.setFormat(rel_start, rel_end - rel_start,
                               self._span_fmts[i])
            i += 1
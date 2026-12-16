"""Basic syntax highlighting for Stellar Text.

A small QSyntaxHighlighter covering the common building blocks of many
languages: comments, strings, keywords and numbers.
"""

from PySide6.QtCore import QRegularExpression
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat

COMMENT_COLOR = QColor("#5c6370")
STRING_COLOR = QColor("#98c379")
KEYWORD_COLOR = QColor("#c678dd")
NUMBER_COLOR = QColor("#d19a66")

KEYWORDS = (
    # Python / general
    "if elif else while for in return break continue def class lambda pass "
    "import from as try except finally raise with yield global nonlocal assert "
    "async await match case "
    # C-like / JavaScript
    "int float double char void bool true false struct enum union typedef "
    "static const unsigned signed long short public private protected new "
    "delete this var let function null undefined switch do throw catch "
    "typeof instanceof "
    # Misc
    "and or not None True False self"
)


class StellarSyntaxHighlighter(QSyntaxHighlighter):
    """Highlights comments, strings, keywords and numbers."""

    def __init__(self, document):
        super().__init__(document)
        self._rules = []

        comment = QTextCharFormat()
        comment.setForeground(COMMENT_COLOR)
        comment.setFontItalic(True)

        string = QTextCharFormat()
        string.setForeground(STRING_COLOR)

        keyword = QTextCharFormat()
        keyword.setForeground(KEYWORD_COLOR)
        keyword.setFontWeight(QFont.Weight.Bold)

        number = QTextCharFormat()
        number.setForeground(NUMBER_COLOR)

        self._add(r"/\*[\s\S]*?\*/", comment)      # block comments
        self._add(r"//[^\n]*", comment)            # C-style line comments
        self._add(r"#[^\n]*", comment)             # Python/shell comments
        self._add(r'"""[\s\S]*?"""', string)       # triple-quoted strings
        self._add(r"'''[\s\S]*?'''", string)
        self._add(r'"(?:\\.|[^"\\\n])*"', string)
        self._add(r"'(?:\\.|[^'\\\n])*'", string)
        self._add(r"\b(?:%s)\b" % KEYWORDS, keyword)
        self._add(r"\b\d+(?:\.\d+)?\b", number)

    def _add(self, pattern: str, fmt: QTextCharFormat):
        self._rules.append((QRegularExpression(pattern), fmt))

    def highlightBlock(self, text: str):
        for pattern, fmt in self._rules:
            matcher = pattern.globalMatch(text)
            while matcher.hasNext():
                match = matcher.next()
                self.setFormat(match.capturedStart(), match.capturedLength(),
                               fmt)
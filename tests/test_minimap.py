"""Tests for the minimap's preview colours (minimap.py).

Syntax colours live in each block's text-layout formats, so the
minimap must read them from there; the block/fragment char format is
unset and reads back as black, which made the whole preview render
black-on-dark.
"""

from pygments.token import Token

from editor import CodeEditor
from minimap import DIM_TEXT, MinimapWidget, line_color
from syntax_highlighter import PALETTE


def test_line_color_uses_the_first_syntax_colour(qapp):
    editor = CodeEditor()
    editor.setPlainText("def hello():\nplain words here\n")
    editor.set_syntax_language("python")
    first = editor.document().begin()
    assert line_color(first) == PALETTE[Token.Keyword][0]
    # A line with no coloured spans falls back to the dim default.
    assert line_color(first.next()) == DIM_TEXT


def test_rendered_preview_has_no_black_text(qapp):
    editor = CodeEditor()
    editor.setPlainText("def hello():\nplain words here\n")
    editor.set_syntax_language("python")
    editor.resize(500, 200)
    editor.show()
    minimap = MinimapWidget()
    minimap.resize(96, 200)
    minimap.show()
    minimap.set_editor(editor)
    qapp.processEvents()

    pixmap = minimap._content_pix
    assert pixmap is not None and not pixmap.isNull()
    image = pixmap.toImage()
    colors = {image.pixelColor(x, y).name()
              for x in range(image.width()) for y in range(image.height())}
    # The old bug painted every line with the unset foreground (black).
    assert "#000000" not in colors

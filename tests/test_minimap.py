"""Tests for the minimap (minimap.py).

The covered invariants:

* Syntax colours live in each block's text-layout formats, so the
  minimap must read them from there; the block/fragment char format is
  unset and reads back as black, which made the whole preview render
  black-on-dark.
* Qt's QPlainTextEdit scrollbar is line-based (value == first visible
  block number), so the viewport overlay must be mapped by normalised
  scroll fraction instead of treating the scrollbar value as pixels.
* The preview is positioned by block number: ``blockBoundingGeometry()``
  is relative to the current scroll offset, so positioning through it
  shifted the whole preview whenever the editor scrolled.
* The wheel over the minimap scrolls the editor's line-based scrollbar
  twice as fast as the editor's own wheel (sub-notch deltas
  accumulate).
"""

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from pygments.token import Token

from editor import CodeEditor
from minimap import DIM_TEXT, MinimapWidget, line_color
from syntax_highlighter import PALETTE


def _bound_pair(qapp, lines=500):
    """A shown editor + minimap pair, bound and rendered."""
    editor = CodeEditor()
    editor.setPlainText("\n".join(f"line {i}" for i in range(lines)))
    editor.resize(500, 200)
    editor.show()
    minimap = MinimapWidget()
    minimap.resize(96, 300)
    minimap.show()
    minimap.set_editor(editor)
    qapp.processEvents()
    return editor, minimap


def _wheel(qapp, widget, notches):
    """Send a wheel event of the given notch count (negative = down).

    Send to the minimap directly, or to the editor's viewport (that is
    the widget under the cursor over the text, and QPlainTextEdit
    handles wheel scrolling there)."""
    delta = int(round(notches * 120))
    event = QWheelEvent(
        QPointF(0, 0),
        QPointF(0, 0),
        QPoint(0, delta),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    qapp.sendEvent(widget, event)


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


def test_overlay_tracks_the_line_based_scrollbar(qapp):
    """Qt's QPlainTextEdit scrollbar is line-based — value() is the
    first visible block number, not a pixel offset — so the overlay is
    mapped by normalised fraction.  It must run from the top of the
    minimap to its bottom edge as the document scrolls."""
    editor, minimap = _bound_pair(qapp)
    scrollbar = editor.verticalScrollBar()

    # The scrollbar really is line-based (verified on Qt 6.12.1).
    scrollbar.setValue(scrollbar.maximum())
    qapp.processEvents()
    assert scrollbar.value() == editor.firstVisibleBlock().blockNumber()

    rect = minimap._overlay_rect()
    assert rect.bottom() == pytest.approx(minimap.height(), abs=0.5)

    scrollbar.setValue(scrollbar.maximum() // 2)
    qapp.processEvents()
    assert 0 < minimap._overlay_rect().top() < rect.top()

    scrollbar.setValue(0)
    qapp.processEvents()
    assert minimap._overlay_rect().top() == pytest.approx(0.0)


def test_minimap_positions_map_onto_the_scrollbar(qapp):
    """Click/drag positions drive the line-based scrollbar by normalised
    fraction: top -> 0, bottom -> maximum, middle -> middle, and
    out-of-range drags clamp instead of wrapping."""
    editor, minimap = _bound_pair(qapp)
    scrollbar = editor.verticalScrollBar()

    minimap._scroll_to_minimap_top(0.0)
    assert scrollbar.value() == 0
    minimap._scroll_to_minimap_top(float(minimap.height()))
    assert scrollbar.value() == scrollbar.maximum()
    # A click centres the overlay on the clicked point (jump semantics),
    # so the middle of the minimap maps to the middle of the scrollbar.
    minimap._jump_to(minimap.height() / 2)
    assert scrollbar.value() == pytest.approx(scrollbar.maximum() / 2, abs=2)

    minimap._scroll_to_minimap_top(-500.0)
    assert scrollbar.value() == 0
    minimap._scroll_to_minimap_top(5000.0)
    assert scrollbar.value() == scrollbar.maximum()


def test_preview_stays_put_while_the_editor_scrolls(qapp):
    """Regression: positioning the preview through
    blockBoundingGeometry() (relative to the scroll offset) shifted the
    whole pixmap once the editor scrolled; block-number positioning
    makes the render scroll-invariant."""
    editor, minimap = _bound_pair(qapp, lines=2000)

    def columns(pix):
        image = pix.toImage()
        return {x: [image.pixelColor(x, y).name()
                    for y in range(image.height())]
                for x in range(2, 10)}

    before = columns(minimap._content_pix)
    scrollbar = editor.verticalScrollBar()
    scrollbar.setValue(scrollbar.maximum())
    qapp.processEvents()
    minimap._render_content()
    assert columns(minimap._content_pix) == before


def test_wheel_over_the_minimap_scrolls_the_editor(qapp):
    """The wheel acts like a scrollbar over the minimap, but at twice
    the editor's speed: one notch scrolls 2 * wheelScrollLines()
    lines, and the value clamps at both ends instead of running out
    of range."""
    editor, minimap = _bound_pair(qapp)
    scrollbar = editor.verticalScrollBar()
    rate = 2 * qapp.wheelScrollLines()
    assert scrollbar.value() == 0

    # One notch toward the user scrolls down by two notches' worth of
    # editor speed; one notch away scrolls back up.
    _wheel(qapp, minimap, -1)
    assert scrollbar.value() == rate
    _wheel(qapp, minimap, 1)
    assert scrollbar.value() == 0

    _wheel(qapp, minimap, -5)
    assert scrollbar.value() == 5 * rate

    # Clamped at both ends, never out of range.
    for _ in range(scrollbar.maximum() // rate + 5):
        _wheel(qapp, minimap, -1)
    assert scrollbar.value() == scrollbar.maximum()
    for _ in range(scrollbar.maximum() // rate + 5):
        _wheel(qapp, minimap, 1)
    assert scrollbar.value() == 0


def test_minimap_wheel_is_twice_the_editor_speed(qapp):
    """Same wheel notch over the text vs. over the minimap: the
    minimap must move exactly twice as far (QPlainTextEdit scrolls
    wheelScrollLines() lines per notch)."""
    editor, minimap = _bound_pair(qapp)
    scrollbar = editor.verticalScrollBar()
    editor_rate = qapp.wheelScrollLines()

    _wheel(qapp, editor.viewport(), -1)
    assert scrollbar.value() == editor_rate
    scrollbar.setValue(0)

    _wheel(qapp, minimap, -1)
    assert scrollbar.value() == 2 * editor_rate


def test_wheel_sub_notch_deltas_accumulate(qapp):
    """High-resolution wheels send deltas below a full notch; they must
    accumulate rather than truncate to zero."""
    editor, minimap = _bound_pair(qapp)
    scrollbar = editor.verticalScrollBar()
    for _ in range(2):
        _wheel(qapp, minimap, -0.25)  # 30 units: a quarter of a notch
    # Two quarter-notches at double rate add up to half a double-rate
    # notch, i.e. exactly wheelScrollLines() lines.
    assert scrollbar.value() == qapp.wheelScrollLines()


def test_wheel_without_an_editor_is_inert(qapp):
    """A detached minimap ignores wheel events instead of crashing."""
    minimap = MinimapWidget()
    minimap.resize(96, 300)
    minimap.show()
    _wheel(qapp, minimap, -3)  # must not raise

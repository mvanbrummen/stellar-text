"""Minimap (overview ruler) for Stellar Text.

A narrow widget painted on the right edge of the window that renders a
zoomed-out preview of the current document together with a translucent
overlay marking the visible viewport.  The overlay can be dragged up and
down to scroll quickly, and clicking elsewhere in the minimap jumps the
editor view so the clicked area becomes centred.
"""

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QPainter,
                           QPen, QPixmap)
from PySide6.QtWidgets import QWidget

from editor import preferred_monospace_font

MINIMAP_WIDTH = 96
RENDER_DELAY_MS = 120
MIN_FONT_PX = 3
MAX_FONT_PX = 8
MIN_OVERLAY_HEIGHT = 6  # keep the overlay grabbable when zoomed out

BG_COLOR = QColor("#1b1e24")
SEPARATOR_COLOR = QColor("#101216")
OVERLAY_FILL = QColor(255, 255, 255, 24)
OVERLAY_BORDER = QColor(255, 255, 255, 70)
DIM_TEXT = QColor("#9aa0ae")


def line_color(block) -> QColor:
    """Colour to draw a line of the preview with.

    Syntax colours applied via ``QSyntaxHighlighter.setFormat()`` live in
    the block's text-layout formats, *not* in the block/fragment char
    formats — ``block.charFormat()`` is the (unset) document format, whose
    foreground reads back as black, which is why this must not consult it.
    The first layout range carrying a foreground decides the line colour;
    near-white colours are dimmed so highlighted text stays readable on
    the dark background.  Lines with no coloured range use DIM_TEXT."""
    layout = block.layout()
    if layout is not None:
        for fmt_range in layout.formats():
            brush = fmt_range.format.foreground()
            if brush.style() == Qt.BrushStyle.NoBrush:
                continue
            color = brush.color()
            if not color.isValid():
                continue
            if color.lightnessF() > 0.9:
                return DIM_TEXT
            return color
    return DIM_TEXT


class MinimapWidget(QWidget):
    """Zoomed-out document preview with a draggable viewport overlay."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedWidth(MINIMAP_WIDTH)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setMouseTracking(True)

        self._editor = None
        self._content_pix = None
        self._dragging = False
        self._drag_offset = 0.0

        # Content is re-rendered at most once per RENDER_DELAY_MS so typing
        # does not repaint the preview on every keystroke.
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(RENDER_DELAY_MS)
        self._render_timer.timeout.connect(self._render_content)

        # Stable slots so connections can be torn down cleanly.
        self._on_contents_changed = self._schedule_render
        self._on_layout_changed = self._schedule_render
        self._on_scrollbar_moved = self._update_overlay
        self._on_range_changed = self._schedule_render

    # -- Binding -------------------------------------------------------------

    def set_editor(self, editor):
        """Bind the preview to an editor, or detach with None."""
        if self._editor is editor:
            return
        old = self._editor
        self._editor = None
        self._render_timer.stop()
        if old is not None:
            document = old.document()
            document.contentsChanged.disconnect(self._on_contents_changed)
            document.documentLayout().documentSizeChanged.disconnect(
                self._on_layout_changed)
            scrollbar = old.verticalScrollBar()
            scrollbar.valueChanged.disconnect(self._on_scrollbar_moved)
            scrollbar.rangeChanged.disconnect(self._on_range_changed)
        self._content_pix = None

        if editor is not None:
            document = editor.document()
            document.contentsChanged.connect(self._on_contents_changed)
            document.documentLayout().documentSizeChanged.connect(
                self._on_layout_changed)
            scrollbar = editor.verticalScrollBar()
            scrollbar.valueChanged.connect(self._on_scrollbar_moved)
            scrollbar.rangeChanged.connect(self._on_range_changed)
        self._editor = editor
        self._render_content()
        self.update()

    # -- Geometry ------------------------------------------------------------

    def _current_scale(self) -> float:
        """Minimap pixels per document pixel (vertical)."""
        if self._editor is None or self.height() <= 0:
            return 1.0
        total = (self._editor.verticalScrollBar().maximum()
                 + self._editor.viewport().height())
        return self.height() / max(1, total)

    def _overlay_rect(self) -> QRectF:
        """Viewport indicator in widget coordinates."""
        editor = self._editor
        scale = self._current_scale()
        top = editor.verticalScrollBar().value() * scale
        height = max(editor.viewport().height() * scale, MIN_OVERLAY_HEIGHT)
        return QRectF(0, top, self.width(), height)

    # -- Scrolling -----------------------------------------------------------

    def _jump_to(self, widget_y: float):
        """Centre the visible viewport on the clicked document position."""
        scrollbar = self._editor.verticalScrollBar()
        doc_y = widget_y / self._current_scale()
        target = int(doc_y - self._editor.viewport().height() / 2)
        scrollbar.setValue(max(0, min(target, scrollbar.maximum())))

    def _drag_to(self, widget_y: float):
        """Place the top of the viewport indicator at a widget position."""
        scrollbar = self._editor.verticalScrollBar()
        target = int(widget_y / self._current_scale())
        scrollbar.setValue(max(0, min(target, scrollbar.maximum())))

    # -- Rendering -----------------------------------------------------------

    def _schedule_render(self, *_args):
        self._render_timer.start()

    def _update_overlay(self, *_args):
        self.update()

    def _render_content(self):
        """Render the zoomed-out document preview into a cached pixmap."""
        editor = self._editor
        w, h = self.width(), self.height()
        if editor is None or w <= 0 or h <= 0:
            self._content_pix = None
            self.update()
            return

        dpr = self.devicePixelRatioF() or 1.0
        image = QImage(int(w * dpr), int(h * dpr),
                       QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(BG_COLOR)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.scale(dpr, dpr)

        scale = h / max(1, editor.verticalScrollBar().maximum()
                        + editor.viewport().height())

        # Tiny text: shrink the editor font proportionally to the scale,
        # clamped so lines stay legible-ish and never vanish.
        font = QFont(preferred_monospace_font())
        base_px = editor.font().pixelSize()
        if not base_px:
            base_px = max(6, int(editor.font().pointSizeF() * 1.35))
        font.setPixelSize(
            max(MIN_FONT_PX, min(MAX_FONT_PX, round(base_px * scale))))
        painter.setFont(font)
        metrics = QFontMetricsF(font)
        max_chars = max(4, int(w / metrics.horizontalAdvance(" ")))

        document = editor.document()
        block = document.firstBlock()
        while block.isValid():
            # QPlainTextEdit.blockBoundingGeometry gives the block's
            # position in document coordinates (the layout's
            # blockBoundingRect is block-relative).
            y = editor.blockBoundingGeometry(block).top() * scale
            if y > h:
                break
            text = block.text()[:max_chars]
            if text.strip():
                painter.setPen(line_color(block))
                painter.drawText(3.0, y + metrics.ascent(), text)
            block = block.next()
        painter.end()

        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(dpr)
        self._content_pix = pixmap
        self.update()

    # -- Widget events -------------------------------------------------------

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), BG_COLOR)
        if self._content_pix is not None:
            painter.drawPixmap(self.rect(), self._content_pix,
                               self._content_pix.rect())
        if self._editor is not None:
            painter.setPen(QPen(OVERLAY_BORDER))
            painter.setBrush(OVERLAY_FILL)
            painter.drawRect(self._overlay_rect())
        painter.fillRect(0, 0, 1, self.height(), SEPARATOR_COLOR)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule_render()

    def mousePressEvent(self, event):
        if self._editor is None \
                or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position()
        overlay = self._overlay_rect()
        if overlay.top() <= pos.y() <= overlay.bottom():
            # Grabbed the overlay: remember where it was held.
            self._drag_offset = pos.y() - overlay.top()
        else:
            # Clicked outside: jump there, then allow dragging.
            self._jump_to(pos.y())
            self._drag_offset = self._overlay_rect().height() / 2.0
        self._dragging = True
        self.update()

    def mouseMoveEvent(self, event):
        if self._editor is None:
            return
        if self._dragging:
            self._drag_to(event.position().y() - self._drag_offset)
            self.update()
        elif self._overlay_rect().contains(event.position()):
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event):
        self._dragging = False

    def leaveEvent(self, event):
        self.unsetCursor()
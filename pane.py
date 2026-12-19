"""Editor pane (one side of a split window) for Stellar Text.

An ``EditorPane`` is one side of the window's horizontal split: it owns
exactly what the main window's central widget used to own — a tab bar on
top and, below it, a stacked widget of editors with a minimap on the
right — so the per-pane structure mirrors the old single-pane layout
1:1.  The main window holds several panes in a ``QSplitter`` and tracks
which one is active (see main_window.py).

Clicking anywhere inside a pane (editor, tab bar, minimap) makes it the
active pane, via a lightweight event filter installed on every widget
the pane owns.

At the far right of the tab bar, directly above the minimap, sits a
vertical-split button — exactly the size of its icon, held a few pixels
away from the pane's right edge.  Clicking it asks the main window to
split this pane (see ``vertical_split_requested``).
"""

import os

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import (QHBoxLayout, QStackedWidget, QTabBar,
                               QToolButton, QVBoxLayout, QWidget)

from editor import EDITOR_BG, INACTIVE_EDITOR_BG, CodeEditor
from minimap import MinimapWidget

_ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icons")

# The split button is exactly the size of its icon, with a small margin
# to its right so it does not touch the pane's edge.
_SPLIT_ICON_SIZE = QSize(18, 18)
_SPLIT_RIGHT_MARGIN = 6

# Inactive panes lose the selected tab's blue underline and the bar
# darkens a step.  Applied as the tab bar's own stylesheet — a widget's
# own stylesheet wins over the window's global one, and clearing it
# restores inheritance, so no dynamic-property machinery is needed.
_INACTIVE_TAB_STYLESHEET = """
QTabBar {
    background: #101216;
}
QTabBar::tab:selected {
    background: #181b21;
    color: #9aa0ae;
    border-bottom: 2px solid transparent;
}
"""

# The vertical-split button sits in the tab-bar row above the minimap and
# shares the tab bar's background in each state (active panes use the
# global tab-bar colour, inactive panes the darkened one above), so its
# icon-sized square blends into the bar until it is hovered.
_SPLIT_BUTTON_ACTIVE_STYLESHEET = """
QToolButton {
    background: #171a20;
    border: none;
}
QToolButton:hover {
    background: #2c313a;
}
QToolButton:pressed {
    background: #262b34;
}
"""

_SPLIT_BUTTON_INACTIVE_STYLESHEET = """
QToolButton {
    background: #101216;
    border: none;
}
QToolButton:hover {
    background: #2c313a;
}
QToolButton:pressed {
    background: #262b34;
}
"""


class NewTabTabBar(QTabBar):
    """Tab bar that opens a new tab when its empty space is double-clicked
    (Sublime Text behaviour).  Double-clicks on an existing tab are left to
    the default QTabBar handling."""

    new_tab_requested = Signal()

    def mouseDoubleClickEvent(self, event):
        if self.tabAt(event.position().toPoint()) < 0:
            self.new_tab_requested.emit()
            event.accept()
        else:
            super().mouseDoubleClickEvent(event)


class _ActivationFilter(QObject):
    """Notify the pane when the user clicks anywhere inside it.

    Installed on the pane and on every widget it owns (tab bar, page
    stack, minimap and each editor — including the editor's viewport,
    which is where real mouse presses on a QPlainTextEdit land).
    Event filters run before the target's handler, so activation always
    happens *before* the click is processed (tab change, caret move).
    """

    def __init__(self, pane):
        super().__init__(pane)
        self._pane = pane

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress:
            self._pane.activated.emit()
        return False


class EditorPane(QWidget):
    """One side of the split window: tab bar, editor stack and minimap."""

    activated = Signal()           # user clicked somewhere in this pane
    current_changed = Signal(int)  # the pane's current tab changed
    tab_close_requested = Signal(int)
    new_tab_requested = Signal()
    vertical_split_requested = Signal()  # split-this-pane button clicked

    def __init__(self, parent=None):
        super().__init__(parent)
        # None until set_active() runs: a fresh pane starts inactive, and
        # the tri-state ensures that first set_active(False) actually
        # applies the inactive styling (instead of early-returning).
        self._active = None

        self._activation_filter = _ActivationFilter(self)

        self.tabs = NewTabTabBar()
        self.tabs.setExpanding(False)
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.tabCloseRequested.connect(self.tab_close_requested)
        self.tabs.currentChanged.connect(self._on_tab_bar_changed)
        self.tabs.new_tab_requested.connect(self.new_tab_requested)

        # Vertical-split button at the far right of the tab bar, directly
        # above the minimap — exactly the size of its icon, so it reads as
        # a compact corner action instead of a segment of the bar.
        self.vertical_split_button = QToolButton()
        self.vertical_split_button.setIcon(
            QIcon(os.path.join(_ICON_DIR, "vertical_split.svg")))
        self.vertical_split_button.setIconSize(_SPLIT_ICON_SIZE)
        self.vertical_split_button.setFixedSize(_SPLIT_ICON_SIZE)
        self.vertical_split_button.setToolTip("Vertical Split (Alt+Shift+2)")
        self.vertical_split_button.setAccessibleName("Vertical Split")
        self.vertical_split_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.vertical_split_button.clicked.connect(
            lambda _checked=False: self.vertical_split_requested.emit())

        self.stack = QStackedWidget()
        self.minimap = MinimapWidget()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        tab_row = QHBoxLayout()
        tab_row.setContentsMargins(0, 0, 0, 0)
        tab_row.setSpacing(0)
        tab_row.addWidget(self.tabs, 1)
        # Hard right (the tab bar takes the stretch), vertically centred in
        # the row, and held off the pane's edge by the trailing spacing.
        tab_row.addWidget(self.vertical_split_button, 0,
                          Qt.AlignmentFlag.AlignRight |
                          Qt.AlignmentFlag.AlignVCenter)
        tab_row.addSpacing(_SPLIT_RIGHT_MARGIN)
        layout.addLayout(tab_row)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self.stack, 1)
        row.addWidget(self.minimap)
        layout.addLayout(row)

        self.installEventFilter(self._activation_filter)
        self.tabs.installEventFilter(self._activation_filter)
        self.vertical_split_button.installEventFilter(
            self._activation_filter)
        self.stack.installEventFilter(self._activation_filter)
        self.minimap.installEventFilter(self._activation_filter)

        # Panes start inactive (the main window activates the first one,
        # and _activate_pane() flips others as they become active).
        self.set_active(False)

    # -- Tab management ------------------------------------------------------

    def add_tab(self, editor: CodeEditor, title: str) -> int:
        """Add *editor* as a tab titled *title* and make it current."""
        self._install_activation_filter(editor)
        self._apply_active_background(editor)
        index = self.stack.addWidget(editor)
        self.tabs.addTab(title)
        self.tabs.setCurrentIndex(index)
        return index

    def remove_tab(self, index: int) -> CodeEditor | None:
        """Remove the tab at *index* and return its editor (or None).

        The tab-bar tab is removed first, then the page: ``removeTab()``
        may fire ``currentChanged`` while the stack is still out of sync
        (the quirk documented in AGENTS.md), so the caller re-syncs
        afterwards via :meth:`set_current_index`.  The activation filter
        is uninstalled from the editor so a tab moved between panes is
        never watched by this pane's filter.
        """
        editor = self.stack.widget(index) \
            if 0 <= index < self.stack.count() else None
        if editor is None and not (0 <= index < self.tabs.count()):
            return None
        self.tabs.removeTab(index)
        if editor is not None:
            self._uninstall_activation_filter(editor)
            self.stack.removeWidget(editor)
        # Re-sync the stack and minimap with whatever tab is current now
        # (the removal may have fired currentChanged prematurely, and the
        # minimap must not stay bound to the removed editor).
        self.stack.setCurrentIndex(self.tabs.currentIndex())
        self.minimap.set_editor(self.current_editor())
        return editor

    def current_editor(self) -> CodeEditor | None:
        """The editor of the pane's current tab, or None when empty."""
        return self.stack.currentWidget()

    def set_current_index(self, index: int) -> None:
        """Sync tab bar, page stack and minimap to tab *index*.

        Setting the tab bar's index fires ``currentChanged`` when it
        actually changes, which re-enters this method through
        :meth:`_on_tab_bar_changed`; Qt does not emit for an unchanged
        index, so the recursion bottoms out immediately and this method
        itself never emits ``current_changed``.
        """
        if self.tabs.currentIndex() != index:
            self.tabs.setCurrentIndex(index)
        self.stack.setCurrentIndex(index)
        self.minimap.set_editor(self.current_editor())

    def _on_tab_bar_changed(self, index):
        self.set_current_index(index)
        self.current_changed.emit(index)

    # -- Active / inactive styling -------------------------------------------

    def set_active(self, active: bool) -> None:
        """Apply the active or inactive look to this pane (idempotent)."""
        if self._active == active:
            return
        self._active = active
        for index in range(self.stack.count()):
            self._apply_active_background(self.stack.widget(index))
        self.tabs.setStyleSheet("" if active else _INACTIVE_TAB_STYLESHEET)
        self.vertical_split_button.setStyleSheet(
            _SPLIT_BUTTON_ACTIVE_STYLESHEET if active
            else _SPLIT_BUTTON_INACTIVE_STYLESHEET)

    def _apply_active_background(self, editor: CodeEditor):
        palette = editor.palette()
        palette.setColor(QPalette.ColorRole.Base,
                         EDITOR_BG if self._active else INACTIVE_EDITOR_BG)
        editor.setPalette(palette)

    # -- Click-to-activate -----------------------------------------------------

    @staticmethod
    def _editor_widgets(editor: CodeEditor):
        """Every widget of *editor* that should activate the pane.

        Real mouse presses on a QPlainTextEdit land on its viewport, not
        on the editor itself, and clicks on the line-number gutter land
        on that child widget — so the filter goes on the editor, its
        viewport and all of its child widgets.
        """
        widgets = {editor, editor.viewport()}
        widgets.update(editor.findChildren(QWidget))
        return widgets

    def _install_activation_filter(self, editor: CodeEditor):
        for widget in self._editor_widgets(editor):
            widget.installEventFilter(self._activation_filter)

    def _uninstall_activation_filter(self, editor: CodeEditor):
        for widget in self._editor_widgets(editor):
            widget.removeEventFilter(self._activation_filter)

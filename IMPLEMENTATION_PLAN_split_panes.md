# Implementation Plan — Vertical Split (Sublime-style panes)

**Feature:** View → Vertical Split — split the window into two (or more)
Sublime-style panes, each with its own tabs, line-number gutter and minimap.
Clicking into a side switches to it.

**Status:** planned, nothing implemented. The working tree is clean.

---

## 1. Goal and user experience

- `View → Vertical Split` splits the **active pane** into two side-by-side
  panes. Each side is a fully independent editing group: its own tab bar,
  stacked editors (each with its own gutter, highlighting, caret), and its
  own minimap.
- Clicking anywhere inside a pane (editor, tab bar, minimap) makes it the
  **active pane**: the status bar (Ln/Col, encoding, language selector),
  the window title and the find/replace bar all follow it. The active pane
  is visually distinguished (Sublime-style: slightly lighter editor
  background and accented selected tab).
- New files and opened files go to the **active pane**.
- `View → Single Pane` joins every pane back into one. **No tab is ever
  lost**: the other panes' tabs move into the active pane, which keeps its
  current tab.
- Splitting is repeatable (Sublime "groups"): splitting again adds another
  pane to the right of the active one. Panes form a flat horizontal row
  (a `QSplitter`), not a tree — simpler sessions, simpler UI, covers the
  requested use case.
- The split layout is persisted with the session (hot-exit contract in
  AGENTS.md is untouched: quitting still never prompts).

### Sublime fidelity notes

Verified against Sublime's defaults:

- Layout shortcuts are `Alt+Shift+2` (columns: 2) and `Alt+Shift+1`
  (single) on Linux/Windows → used here for the two menu actions.
- Sublime has no "merge" item per se; collapsing to a single group keeps
  every file → same behaviour here via `Single Pane`.
- Focus follows the mouse into a group → our click-to-activate.
- Keyboard group shortcuts (`Ctrl+1..9` focus, `Ctrl+Shift+1..9` move file)
  are **not** part of this change (out of scope, §9).

---

## 2. Architecture

### 2.1 New module: `pane.py`

One `EditorPane` = one side of the split. It owns exactly what the current
`MainWindow` central widget owns today, so the per-pane structure mirrors
the existing single-pane layout 1:1:

```
EditorPane (QWidget)
├── tabs      NewTabTabBar   (moved here from main_window.py)
└── row       QHBoxLayout
    ├── stack    QStackedWidget of CodeEditor
    └── minimap  MinimapWidget
```

Public API:

```python
class EditorPane(QWidget):
    activated = Signal()           # user clicked somewhere in this pane
    current_changed = Signal(int)  # the pane's current tab changed
    tab_close_requested = Signal(int)
    new_tab_requested = Signal()

    tabs: NewTabTabBar
    stack: QStackedWidget
    minimap: MinimapWidget

    def add_tab(self, editor: CodeEditor, title: str) -> int
    def remove_tab(self, index: int) -> CodeEditor | None
    def current_editor(self) -> CodeEditor | None
    def set_current_index(self, index: int) -> None
    def set_active(self, active: bool) -> None
```

Behaviour details:

- `add_tab`: `stack.addWidget` → `tabs.addTab` → `tabs.setCurrentIndex`
  (same ordering as today's `_add_editor`), plus installs the activation
  filter on the editor and applies the pane's current active-state
  background to it.
- `remove_tab`: `tabs.removeTab` first, then `stack.removeWidget` — this
  ordering is deliberate: `removeTab` may fire `currentChanged` while the
  stack is still out of sync, exactly the quirk the existing `close_tab`
  comment documents. The caller re-syncs afterwards via
  `set_current_index`. Also uninstalls the activation filter from the
  editor (needed when a tab moves between panes).
- `set_current_index`: syncs `stack.setCurrentIndex` **and** rebinds the
  pane's own minimap (`minimap.set_editor`).
- `_on_tab_bar_changed` (internal): on the tab bar's `currentChanged`,
  calls `set_current_index` and emits `current_changed`. The minimap is
  bound per pane, so nothing global is involved.
- `set_active(False/True)` — the visual treatment of the inactive side:
  - every editor's palette `Base` colour switches between `EDITOR_BG`
    (`#1e2127`) and a new `INACTIVE_EDITOR_BG` (`#181b21`, defined in
    `editor.py` next to the other palette constants, per AGENTS.md);
  - the tab bar gets a small per-pane stylesheet for the inactive state
    (selected tab loses the blue underline, bar darkens), cleared when
    active again. A widget's own stylesheet wins over the global
    `STYLESHEET`, and `setStyleSheet("")` restores inheritance — no
    dynamic-property/repolish machinery needed.
  - idempotent: early-returns when the state is unchanged.

**Click-to-activate** — an event filter, not focus tracking:

```python
class _ActivationFilter(QObject):
    def __init__(self, pane): super().__init__(pane); self._pane = pane
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.MouseButtonPress:
            self._pane.activated.emit()
        return False
```

Installed on the pane and on every widget it owns (`tabs`, `stack`,
`minimap`, and each editor via `add_tab`). Event filters run before the
target's handler, so activation always happens **before** the click is
processed (tab change, caret move) — the subsequent `current_changed`
then sees the pane as already active. Filters are parented to the pane
(auto-cleanup) and uninstalled from an editor in `remove_tab`, so a tab
moved between panes is never watched by the old pane's filter.

`NewTabTabBar` moves from `main_window.py` to `pane.py` verbatim (with
its docstring); `main_window.py` imports it. No test references the class
by name (they use `_double_click(window.tabs, ...)`, which works on any
QTabBar), and `window.tabs` keeps returning a real tab bar (see §2.2).

### 2.2 `main_window.py` rewiring

Central widget becomes a horizontal `QSplitter` of panes:

```python
self._panes: list[EditorPane] = []
self._splitter = QSplitter(Qt.Orientation.Horizontal)
self._splitter.setHandleWidth(2)
self._splitter.setChildrenCollapsible(False)
self.setCentralWidget(self._splitter)
self._active_pane = self._add_pane(0)
self._active_pane.set_active(True)
```

**Compatibility shims (keep the existing tests green):** the old
`self.tabs` attribute and `self._pages` attribute become properties that
delegate to the active pane:

```python
@property
def tabs(self) -> NewTabTabBar:      # active pane's tab bar
    return self._active_pane.tabs

@property
def _pages(self) -> QStackedWidget:  # active pane's editor stack
    return self._active_pane.stack
```

Every existing call site (`self.tabs.addTab`, `self._pages.addWidget`,
tests' `win._pages.currentWidget()`, `window.tabs.tabText(...)`, …) keeps
working unchanged in single-pane mode and means "the pane the user is
working in" in split mode.

Pane management helpers:

- `_add_pane(index) -> EditorPane` — create, wire signals (see below),
  insert into `_panes` **and** the splitter, update the View actions'
  enabled state.
- `_remove_pane(pane)` — guards: must be tracked and must not be the
  active pane; removes from splitter and `_panes`, `deleteLater`.
- `_activate_pane(pane)` — no-op if already active or untracked; else
  flips both panes' `set_active`, then refreshes the global UI: title,
  status bar, encoding label, syntax combo, and rebinds (or hides, when
  the new pane is empty) an open find/replace bar; schedules a session
  save.
- `_on_pane_tab_changed(pane, index)` — re-syncs the pane's stack
  (idempotent; the close path relies on it), then refreshes the global UI
  **only if this is the active pane**.
- `_pane_containing(editor) -> EditorPane | None` — linear scan of
  `pane.stack.indexOf(editor)`; needed wherever code operates on a
  *specific* editor that may live in any pane (`_save_as`,
  `_update_untitled_tab_title`).
- `_pane_at(pane_index) -> EditorPane` — pane by index, falling back to
  the active pane for anything invalid (older session files lack the
  field).

Signal wiring per pane (in `_add_pane`):

```python
pane.activated.connect(lambda: self._activate_pane(pane))
pane.current_changed.connect(self._schedule_session_save)
pane.current_changed.connect(
    lambda index: self._on_pane_tab_changed(pane, index))
pane.tab_close_requested.connect(
    lambda index: self._close_tab(pane, index))
pane.new_tab_requested.connect(self.new_file)
```

Note the tab-close routing: the pane's close request carries the pane's
**own** index, so closing a tab in an *inactive* pane works without
activating it (and `_close_tab` only refreshes global UI when the closed
pane is the active one).

Methods that must become pane-aware (operate on a specific editor, not
"the active one"):

| Method | Change |
|---|---|
| `_current_editor()` | `self._active_pane.current_editor()` |
| `_add_editor(..., pane=None)` | adds to `pane or self._active_pane` via `add_tab` |
| `_next_untitled_name()` | scans tab titles across **all** panes (Untitled-n stays globally unique, Sublime-style) |
| `_update_untitled_tab_title()` | renames the tab in the editor's **own** pane (via `_pane_containing`); the old `self._pages.indexOf` guard would skip editors in inactive panes |
| `_save_as()` | sets tab text via the editor's own pane |
| `_confirm_discard()` Save branch | calls `_write_file(editor)` / `_save_as(editor)` **directly** instead of `setCurrentWidget` + `save_file()` — the old trick relied on the editor being the active pane's current one, which is wrong across panes |
| `close_current_tab()` / `close_tab(index)` | delegate to new `_close_tab(pane, index)`; `close_tab(index)` keeps its signature and targets the active pane (tests call it) |
| `_restore_tab(entry, pane=None)` | passes `pane` through to `_add_editor` |

Removed/replaced: the `NewTabTabBar` class, the old central-widget
construction block, `_tab_changed` (replaced by `_on_pane_tab_changed`),
the single `self._minimap` (each pane owns one), the
`self.tabs.currentChanged → _schedule_session_save` connection (now per
pane). Imports: drop `Signal`, `QTabBar`, `QHBoxLayout`, `QWidget`,
`MinimapWidget` (check for remaining users); add `QSplitter`,
`from pane import EditorPane, NewTabTabBar`.

**`__init__` ordering constraint:** `_add_pane` calls
`_update_view_actions()`, which touches `self.act_single_pane` — so
`_create_actions()` must run **before** the first pane is created. New
order: window basics → find dialog → status-bar widgets → actions/menus →
splitter + panes → session store/timer → restore-or-new_file. (Nothing
created earlier is referenced by the action slots, so the reorder is
safe.)

Split/merge algorithms:

```python
def _split_pane(self):
    """View → Vertical Split: split the active pane; the new pane starts
    empty and becomes active. Repeatable — each call adds a pane."""
    index = self._splitter.indexOf(self._active_pane)
    sizes = self._splitter.sizes()                    # BEFORE inserting
    active_size = sizes[index] if index < len(sizes) else 0
    pane = self._add_pane(index + 1)
    # The active pane and the new pane share its width evenly; other
    # panes keep theirs. Before the window is laid out (sizes all 0),
    # an even split applies instead.
    if active_size > 0:
        right = active_size // 2
        new_sizes = (sizes[:index] + [active_size - right, right]
                     + sizes[index + 1:])
    else:
        new_sizes = [1] * len(self._panes)
    self._splitter.setSizes(new_sizes)
    self._activate_pane(pane)
    self._schedule_session_save()
```

(Careful with the slice: `sizes[:index]`, **not** `sizes[:index + 1]` —
the old size is replaced by the pair, not kept alongside it.)

```python
def _merge_panes(self):
    """View → Single Pane: join every pane into the active one. No tab
    is ever lost; the active pane keeps its current tab."""
    if len(self._panes) <= 1:
        return
    target = self._active_pane
    remembered = target.current_editor()
    for pane in list(self._panes):
        if pane is target:
            continue
        while pane.stack.count():
            editor = pane.stack.widget(0)
            title = pane.tabs.tabText(0)
            pane.remove_tab(0)          # uninstalls the old filter
            target.add_tab(editor, title)  # reparents + installs new filter
        self._remove_pane(pane)
    if remembered is not None:
        index = target.stack.indexOf(remembered)
        if index >= 0:
            target.tabs.setCurrentIndex(index)
    self._schedule_session_save()
```

### 2.3 Menu and actions

In `_create_actions`:

```python
self.act_vertical_split = action("Vertical Split", "Alt+Shift+2",
                                 self._split_pane)
self.act_single_pane = action("Single Pane", "Alt+Shift+1",
                              self._merge_panes)
```

In `_create_menus` (View menu):

```python
view_menu.addActions([self.act_zoom_in, self.act_zoom_out])
view_menu.addSeparator()
view_menu.addActions([self.act_vertical_split, self.act_single_pane])
```

- `act_single_pane` is disabled while there is only one pane; a small
  `_update_view_actions()` helper keeps it in sync (called from
  `_add_pane` / `_remove_pane`).
- No menu icons: the bundled icon set is deliberately partial and has no
  split icon; both actions stay text-only like Close Tab / Quit. The
  existing `test_less_common_actions_stay_text_only` only checks its own
  listed attributes, so nothing breaks.

### 2.4 `editor.py`

One constant, in the palette section (AGENTS.md: editor palette constants
live here):

```python
# The inactive side of a split window gets a slightly darker background so
# the two panes read as separate (Sublime-style); see pane.py.
INACTIVE_EDITOR_BG = QColor("#181b21")
```

### 2.5 `session.py`

`SESSION_VERSION = 2` with a short comment: version 2 lets tab entries
carry a `"pane"` index; version-1 files are flat single-pane sessions and
still load unchanged (the version field is informational — `load()` never
checked it, and still doesn't).

### 2.6 Stylesheet (`STYLESHEET` in `main_window.py`)

```css
QMainWindow, QSplitter, QStackedWidget {
    background: #1e2127;
}
QSplitter::handle {
    background: #101216;
}
```

The splitter handle is 2 px (`setHandleWidth(2)`) and dark, matching the
window's separator colour family. Panes fill the splitter edge-to-edge;
`setChildrenCollapsible(False)` prevents dragging a pane to zero width.

---

## 3. Session file format (version 2) and backward compatibility

New/changed fields:

```jsonc
{
  "version": 2,
  "tabs": [
    { "path": "...", "title": null, "content": "...", "modified": false,
      "cursor": [0, 0], "syntax": "python", "encoding": "utf-8",
      "pane": 0 }            // NEW: which pane the tab lives in
  ],
  "active": 1,               // unchanged meaning: index of the active tab
                             // WITHIN the active pane (old single-pane
                             // sessions: same as the old flat index)
  "active_pane": 1           // NEW: index of the active pane
}
```

`_session_state()` walks **all** panes in order, emitting one entry per
tab with its `pane` index; `active`/`active_pane` come from the active
pane.

`restore_session()`:

1. Load state; filter non-dict entries (existing tolerance rule).
2. Determine `pane_count` = max `pane` index found + 1 (min 1), **capped
   at `MAX_PANES` (16)** — a corrupt/hand-edited value like 999999 must
   not spin up an endless pane row at startup. Extra tabs beyond the cap
   fall back to the active pane via `_pane_at` (content preserved, layout
   degraded — corrupt-data territory only).
3. Create the extra panes (`_add_pane(1..pane_count-1)`).
4. Restore each entry into its pane via `_restore_tab(entry, pane=...)`,
   still wrapped in `try/except` — "a malformed entry must never break
   startup" (AGENTS.md invariant) is preserved.
5. Restore the active tab: clamp `active` against the *target pane's*
   tab count, `setCurrentIndex`, then `_activate_pane(active_pane)` (which
   also fixes title/status bar/encoding/syntax/combo for the restored
   active pane).

Backward compatibility:

- **Old flat session (v1):** no `pane` fields → `pane_count` 1 → one pane;
  `active` was already the index within that single pane → identical
  behaviour to today. Existing session tests keep passing untouched.
- **New session read by nothing older:** only this app reads the file.
- Empty panes survive round-trips naturally (a pane with no entries is
  recreated from `pane_count`; Sublime keeps empty groups too).
- The hot-exit invariants are unchanged: quitting never prompts, writes
  are atomic, failing saves never crash the app.

---

## 4. Edge cases and invariants

- **Session contract (AGENTS.md):** untouched. All panes' buffers are
  persisted on exit; quitting never prompts.
- **Tab-close ordering quirk (AGENTS.md):** preserved per pane —
  `remove_tab` removes the bar tab first, and `_close_tab` re-syncs the
  stack afterwards via `_on_pane_tab_changed(pane, currentIndex())`.
- **Untitled naming:** `Untitled-n` numbering is global across panes, so
  two panes never produce the same name.
- **Find/replace bar:** one shared dialog, bound to the active pane's
  current editor. On pane switch: rebind, or hide when the new pane has
  no editor (a bar typing into a hidden editor would be worse than none).
- **Status bar on an empty active pane:** title falls back to the app
  name; Ln/Col, encoding and syntax combo keep their last values (same
  behaviour as today when zero tabs are open).
- **Activation via real clicks:** the event filter fires before the tab
  bar/editor processes the press, so `current_changed` always sees the
  pane as active. Clicks on the splitter *handle* do not activate (the
  handle belongs to the splitter) — matches Sublime.
- **Zoom (Ctrl++/Ctrl+-):** stays per-editor, affects the active pane
  only (same as today's single-editor behaviour).
- **`_update_title`/`_update_status_bar` from background editors:**
  cursor-moved signals from an inactive pane's editor could in theory
  refresh the status bar; in practice those editors only move their caret
  after a click (which activates first) or during restore (ended with an
  explicit `_activate_pane` refresh). No guard needed.
- **Re-entrancy:** `_activate_pane` is idempotent (early return), and
  double filter installation on a moved editor is harmless (the old
  filter is uninstalled in `remove_tab` first).

---

## 5. Test plan

### New: `tests/test_panes.py`

All offscreen, via the existing `window` / `window_factory` fixtures
(isolated session file — conftest.py needs no changes).

1. **Split independence** — after `_split_pane()`: two distinct panes
   with distinct `tabs`/`stack`/`minimap`; original tab stays in pane 0;
   the new pane is empty and becomes the active pane.
2. **New files go to the active pane** — open a file in pane 0, split,
   `new_file()` lands in pane 1; after `_activate_pane(pane0)`, it lands
   in pane 0.
3. **Click-to-activate** — deliver a real `QMouseEvent(MouseButtonPress)`
   with `qapp.sendEvent` (goes through event filters, unlike calling
   `mousePressEvent` directly — mirror the existing `_double_click`
   helper's constructor signature): clicking pane 0's editor activates
   pane 0 (and `_current_editor()` follows); clicking pane 1's tab bar
   switches back.
4. **Closing a tab in the inactive pane** — emit
   `pane1.tab_close_requested` for a tab in pane 0 while pane 1 is
   active: the tab dies in pane 0, the active pane and its editor are
   unchanged, no prompt for clean buffers.
5. **Merge keeps everything** — close the initial untitled tab, open
   `a.txt` in pane 0, split, open `b.txt` in pane 1, `_merge_panes()`:
   one pane, both tabs present with their titles, and the pane that was
   active keeps its current tab (`b.txt`).
6. **Split round-trips through the session** — `a.txt` in pane 0; split;
   `new_file()` + `insertPlainText` in pane 1 (a real edit, so the dirty
   flag is set — avoids the known Qt 6.12.1 `setPlainText` quirk noted in
   the existing xfail comments); `win.close()` persists; new window:
   two panes, right contents survive, active pane is pane 1.
7. **Backward compat** — write a flat v1-style session (no `pane`/
   `active_pane` fields) via `SessionStore`; a fresh window restores it
   as exactly one pane.
8. **Untitled names unique across panes** — split, `new_file()` in each:
   titles are `Untitled-1` and `Untitled-2`.
9. **Menu** — View menu contains "Vertical Split" and "Single Pane";
   `act_single_pane` disabled with one pane, enabled after a split.
10. **Inactive styling** — after a split, the left pane's editor palette
    `Base` is `INACTIVE_EDITOR_BG`; re-activating it restores `EDITOR_BG`.
11. **Find bar follows the active pane** — open the find bar in pane 1,
    `_activate_pane(pane0)`: `_find_dialog._editor` is pane 0's editor
    (private access matches the existing suite's style, e.g.
    `editor._baseline_text`).

### Existing tests — expected to pass unchanged

The `tabs`/`_pages` properties keep every current assertion valid
(single pane ⇒ identical objects). Worth re-running specifically:
`test_closing_tabs_keeps_pages_in_sync`, `test_malformed_session_entries_never_break_startup`,
both xfail'd session tests, `test_derived_tab_name_survives_a_session_roundtrip`,
the double-click tab-bar tests.

---

## 6. Documentation updates (AGENTS.md requires these)

- **README.md**
  - Features: a bullet for the split view (View → Vertical Split,
    per-side tabs/gutter/minimap, click-to-switch, Single Pane joins
    back, no tab lost).
  - Shortcut table: `Alt+Shift+2` → Vertical split, `Alt+Shift+1` →
    Single pane.
  - Project layout: add `pane.py` (tab bar + stacked editors + minimap
    per split side).
  - Session-persistence section: the split layout is restored too —
    every tab remembers its pane, plus the active pane.
- **AGENTS.md**
  - Layout table: add the `pane.py` row; adjust the `main_window.py`
    description (splitter of panes).
  - Session invariants: note that the session format records each tab's
    pane and the active pane, and that v1 flat sessions restore into a
    single pane.

No version bump (`version.py` says bump at release time).

---

## 7. Out of scope

- Dragging tabs between panes (Sublime supports it; needs cross-widget
  QMimeData handling) — panes are independent for now.
- Keyboard group shortcuts (`Ctrl+1..9` focus / `Ctrl+Shift+1..9` move).
- 2-D layouts (rows, grids) — the flat horizontal row covers "vertical
  split"; the pane list could later feed a richer layout.
- Per-pane zoom or font settings.

---

## 8. Verification

```bash
.venv/bin/python -m py_compile main.py main_window.py editor.py minimap.py \
    syntax_highlighter.py commenting.py find_replace.py session.py pane.py
.venv/bin/python -m pytest          # full suite must stay green (xfails aside)
```

Manual smoke test: `.venv/bin/python main.py` — split, open two files on
each side, click across sides (status bar/title/find bar follow), close a
tab in the far pane, quit and relaunch (layout + contents + active pane
restored), Single Pane (all tabs back in one pane), and check an
old-style session file still restores as a single pane.

## 9. Suggested implementation order

1. `editor.py` constant + `pane.py` (with `NewTabTabBar` moved) — compile.
2. `main_window.py`: splitter + panes + properties + pane-aware method
   fixes; single-pane behaviour must be byte-for-byte compatible (run
   pytest here).
3. Split/merge actions + View menu + stylesheet.
4. Session format (state/restore) + `session.py` version bump.
5. `tests/test_panes.py`; run the full suite.
6. README + AGENTS.md.
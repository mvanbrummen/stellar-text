# AGENTS.md

Guidance for AI agents working in this repository.

## What this is

Stellar Text is a lightweight, dark-themed Linux text editor in the style of
Sublime Text. Python 3 + PySide6 (Qt for Python) with Pygments for syntax
highlighting. There is no packaging or install step for development — it is
run straight from this directory. Optional self-contained builds live in
`scripts/build-appimage.sh` (Linux) and `scripts/build-macos.sh` (macOS; see
Packaging below).

## Running and verifying

The test suite lives in `tests/` (pytest). There is no linter or CI beyond
it. Run the suite with:

```bash
.venv/bin/python -m pytest
```

Tests run headless — `tests/conftest.py` sets `QT_QPA_PLATFORM=offscreen` —
and every test gets an isolated session file through the `STELLAR_SESSION_FILE`
override, so the real `~/.local/share/stellar-text/session.json` is never
touched.

The app runs straight from this directory:

```bash
# Launch the app (uses the project virtualenv)
.venv/bin/python main.py
# or via the launcher (falls back to system python3 if .venv is absent)
./stellar-text
```

Dependencies live in `.venv` only. Install/update with:

```bash
uv pip install --python .venv/bin/python PySide6 Pygments pytest
```

Useful checks before declaring done:

```bash
.venv/bin/python -m py_compile main.py main_window.py editor.py minimap.py \
    syntax_highlighter.py commenting.py find_replace.py session.py pane.py
.venv/bin/python -m pytest
```

The same flows are wired up as `make` targets: `make venv`, `make run`,
`make test`, `make check` (py_compile + pytest), `make desktop` (user-level
icon + .desktop entry), `make clean`.

## Packaging

`make appimage` runs `scripts/build-appimage.sh`, which bundles a
relocatable CPython (python-build-standalone) + PySide6-Essentials +
Pygments + the app source into `dist/stellar-text-<version>-x86_64.AppImage`
via appimagetool. Downloads are cached in `build/cache/` (removed by
`make clean`); the script smoke-tests the bundle and the finished AppImage
headless before succeeding. `--with-tests` runs the pytest suite against
the bundled interpreter first. Notes:

- PySide6/Pygments versions are pinned at the top of the script — keep them
  in step with the dev venv when bumping.
- The app only imports QtCore/QtGui/QtWidgets, so the build uses
  PySide6-Essentials, not the full PySide6 (skips WebEngine/addons).
- `main.py`/`main_window.py` resolve `icons/` relative to themselves — the
  bundle copies the whole source tree + `icons/` together; don't split them.
- `make install-appimage` / `make uninstall-appimage` install/remove the
  built AppImage per-user (`~/.local/bin` + menu entry); it shares the menu
  entry with `make desktop`, and the icon loop lives in the Makefile's
  `_icons` helper used by both.

`make macos` runs `scripts/build-macos.sh` (**must run on macOS**), which
builds `dist/stellar-text-<version>-<arch>.app` from the same ingredients:
bundled python-build-standalone CPython (per-architecture tarball, same
release tag) + PySide6-Essentials + Pygments + app source, wrapped in a
`Contents/` layout with an `Info.plist` and an `.icns` generated via
`sips`/`iconutil`. Notes:

- Current macOS refuses to launch a bundle whose `CFBundleExecutable` is a
  shell script (LaunchServices error -10669), so the launcher is a compiled
  stub (`scripts/macos-launcher.c`, needs `cc` / Xcode Command Line Tools)
  that execs the bundled interpreter on `main.py`. Do not replace it with a
  script.
- The bundle is ad-hoc `codesign`ed for local testing — distribution needs
  Developer ID signing + notarization.
- The PySide6-Essentials macOS wheels are universal2 but target macOS 14+;
  the script writes that into `LSMinimumSystemVersion`.
- Downloads (the CPython tarball) are cached in `build/cache/`, shared with
  the AppImage build; `make clean` removes them. `--with-tests` runs the
  pytest suite against the bundled interpreter, like the AppImage script.

## Layout

Flat layout, one module per concern, no package structure. Imports are
plain top-level (`from editor import CodeEditor`) — do not convert to a
package or `src/` layout without a strong reason. `tests/` is a pytest
directory, not a package (no `__init__.py`); `pytest.ini` puts the project
root on `pythonpath` so plain top-level imports work in tests too.

| File | Role |
|------|------|
| `main.py` | Entry point: QApplication, Fusion style, window icon |
| `main_window.py` | MainWindow: splitter of panes, menus, file ops, session wiring, stylesheet; `tabs`/`_pages` delegate to the active pane |
| `pane.py` | `EditorPane`: one split side — own tab bar (`NewTabTabBar`), stacked editors and minimap; click-to-activate + inactive styling |
| `editor.py` | `CodeEditor` (QPlainTextEdit): gutter, current-line highlight, indentation, font zoom |
| `minimap.py` | Right-side overview ruler with draggable viewport overlay |
| `syntax_highlighter.py` | Pygments-backed highlighter, language list, extension detection |
| `commenting.py` | Comment syntax per language + toggle logic (Ctrl+/) |
| `find_replace.py` | Find & replace dialog |
| `session.py` | Session save/restore (Sublime-style hot exit) |
| `version.py` | App version (single source of truth, shown in the About dialog) |
| `tests/` | pytest suite (offscreen Qt): editor marks, sessions, MainWindow, highlighting |
| `Makefile` | Developer tasks: venv, run, test, check, appimage, macos, desktop, clean |
| `scripts/build-appimage.sh` | AppImage builder: bundled CPython + PySide6-Essentials + app source |
| `scripts/build-macos.sh` | macOS .app builder: same ingredients in a `Contents/` layout |
| `scripts/macos-launcher.c` | Compiled `CFBundleExecutable` stub for the macOS bundle (see below) |

## Code conventions

- Module docstring at the top of every file; section banner comments
  (`# -- Section ----`) group related methods.
- Type hints on public signatures where present; keep that style.
- The whole app is dark-themed. Colours are centralised: widget styling in
  `STYLESHEET` (main_window.py), editor palette constants in `editor.py`,
  minimap colours in `minimap.py`, syntax colours in `PALETTE`
  (syntax_highlighter.py). Change colours there, not ad hoc.
- Keep the README's feature list, keyboard-shortcut table and project layout
  in sync when adding user-facing behaviour.

## Invariants — do not break these

- **Session persistence contract** (session.py + main_window.py):
  quitting (Ctrl+Q / close button) must NEVER prompt to discard changes —
  unsaved buffers are persisted and restored. Clean buffers reload from disk
  on restore; dirty buffers keep the session copy. Session writes are atomic
  (temp file + `os.replace`) and a failing save must never crash the app.
  Malformed session entries are skipped, never fatal to startup. The session
  format (version 2) records each tab's pane index plus the active pane;
  flat version-1 sessions (no pane fields) restore into a single pane, and
  the pane count on restore is capped (`MAX_PANES`) against corrupt values.
- **Highlighting design** (syntax_highlighter.py): one Pygments pass per edit
  burst (dirty flag), spans cached and applied per block, block index carried
  through `setCurrentBlockState`/`previousBlockState`. Files over
  `MAX_HIGHLIGHT_CHARS` (256 KB) are deliberately left unhighlighted. Don't
  restructure this without understanding the block-index scheme.
- **Language keys**: languages are stored and persisted as Pygments aliases
  (or lexer names for non-curated ones). The status-bar combo has a
  re-entrancy guard (`_syncing_syntax`) — keep it when touching combo sync.
- **Tab close ordering** (`EditorPane.remove_tab` in pane.py, driven by
  main_window.py `_close_tab`): `removeTab()` can fire `currentChanged`
  while the page stack is out of sync; removing the bar tab first and the
  explicit re-sync after removal are intentional. Closing a tab works in
  an inactive pane too, without activating it. Closing a pane's last tab
  closes the whole pane (split collapses; the nearest tabbed neighbour
  becomes active) — unless it is the only pane, which stays empty.
- Editor behaviour: Tab inserts 4 spaces, Enter auto-indents (handled in
  `CodeEditor.keyPressEvent`); line numbers live in a separate
  `LineNumberArea` widget whose width is driven by `line_number_area_width()`.

## Qt 6.12.1 quirks — worked around in code, do not "fix" by guessing

These were investigated empirically on PySide6 6.12.1; the workarounds below
are load-bearing, and several earlier hypotheses turned out to be wrong.

- **`setFormat()` works, but stores formats in the block layout, not the
  document fragments.** After `setFormat()`, `block.layout().formats()` and
  the painted pixels carry the colours, while fragment/block `charFormat()`
  and `toHtml()` never show them (by Qt design, not a 6.12.1 bug — do not
  apply `QTextCursor.mergeCharFormat` in `highlightBlock` to "fix" this; it
  recurses and pollutes undo/modified state). The minimap therefore reads
  its per-line colour from `block.layout().formats()` via `line_color()`
  in minimap.py — reading `block.charFormat()` yields an unset foreground
  that reports as valid black, which painted the preview black-on-dark.
- **QPlainTextEdit's vertical scrollbar is line-based, not pixel-based**:
  `value()` is the first visible block's number and `maximum()` is
  `blockCount - pageStep` (verified empirically on PySide6 6.12.1).  The
  minimap therefore maps scroll positions by the normalised fraction
  (`value / maximum`) and positions preview lines by block number;
  `blockBoundingGeometry()` is relative to the current scroll offset
  (its `top()` goes negative once the view scrolls), so anything
  positioned through it shifts with the editor's scrolling.
- **`rehighlight()` emits a spurious `contentsChanged` after the pass** (and
  bumps the document revision for the pass), and **edits highlight their
  blocks before emitting `contentsChanged`**. `StellarSyntaxHighlighter`
  compensates: its `rehighlight()` override suppresses `_mark_dirty` for
  the pass and adopts the pass revision; `_mark_dirty` ignores signals
  whose revision is unchanged since the last tokenization; and a genuine
  change schedules a coalesced deferred `rehighlight()` to repaint blocks
  that were highlighted from stale spans. Keep these together.
- **`QPlainTextEdit.setPlainText()` leaves `isModified()` False**, unlike
  `QTextDocument.setPlainText()`. `CodeEditor.setPlainText()` marks the
  document modified afterwards; loaders of clean files (e.g.
  `MainWindow._add_editor`) clear the flag explicitly. This is what makes
  the session dirty/clean contract hold for buffers built with
  `setPlainText` as well as for real edits.
- **Pygments tie-break for `*.sql`**: SQL, Transact-SQL and SQL+Jinja all
  claim `*.sql`, and with no code to analyse Pygments picks Transact-SQL
  by class name. `detect_language()` therefore prefers plain `sql` for
  `*.sql` files; Transact-SQL remains hand-selectable in the status bar.

# AGENTS.md

Guidance for AI agents working in this repository.

## What this is

Stellar Text is a lightweight, dark-themed Linux text editor in the style of
Sublime Text. Python 3 + PySide6 (Qt for Python) with Pygments for syntax
highlighting. There is no packaging or install step — it is run straight
from this directory.

## Running and verifying

The test suite lives in `tests/` (pytest). There is no linter or CI beyond
it. Run the suite with:

```bash
.venv/bin/python -m pytest
```

Tests run headless — `tests/conftest.py` sets `QT_QPA_PLATFORM=offscreen` —
and every test gets an isolated session file through the `STELLAR_SESSION_FILE`
override, so the real `~/.local/share/stellar-text/session.json` is never
touched. A few tests are marked `xfail` as known-issue TODOs with investigation
notes in the source; `pytest -rx` lists them.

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
    syntax_highlighter.py commenting.py find_replace.py session.py
.venv/bin/python -m pytest
```

## Layout

Flat layout, one module per concern, no package structure. Imports are
plain top-level (`from editor import CodeEditor`) — do not convert to a
package or `src/` layout without a strong reason. `tests/` is a pytest
directory, not a package (no `__init__.py`); `pytest.ini` puts the project
root on `pythonpath` so plain top-level imports work in tests too.

| File | Role |
|------|------|
| `main.py` | Entry point: QApplication, Fusion style, window icon |
| `main_window.py` | MainWindow: tabs, page stack, menus, file ops, session wiring, stylesheet |
| `editor.py` | `CodeEditor` (QPlainTextEdit): gutter, current-line highlight, indentation, font zoom |
| `minimap.py` | Right-side overview ruler with draggable viewport overlay |
| `syntax_highlighter.py` | Pygments-backed highlighter, language list, extension detection |
| `commenting.py` | Comment syntax per language + toggle logic (Ctrl+/) |
| `find_replace.py` | Find & replace dialog |
| `session.py` | Session save/restore (Sublime-style hot exit) |
| `version.py` | App version (single source of truth, shown in the About dialog) |
| `tests/` | pytest suite (offscreen Qt): editor marks, sessions, MainWindow, highlighting |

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
  Malformed session entries are skipped, never fatal to startup.
- **Highlighting design** (syntax_highlighter.py): one Pygments pass per edit
  burst (dirty flag), spans cached and applied per block, block index carried
  through `setCurrentBlockState`/`previousBlockState`. Files over
  `MAX_HIGHLIGHT_CHARS` (256 KB) are deliberately left unhighlighted. Don't
  restructure this without understanding the block-index scheme.
- **Language keys**: languages are stored and persisted as Pygments aliases
  (or lexer names for non-curated ones). The status-bar combo has a
  re-entrancy guard (`_syncing_syntax`) — keep it when touching combo sync.
- **Tab close ordering** (main_window.py `close_tab`): `removeTab()` can fire
  `currentChanged` while the page stack is out of sync; the explicit re-sync
  after removal is intentional.
- Editor behaviour: Tab inserts 4 spaces, Enter auto-indents (handled in
  `CodeEditor.keyPressEvent`); line numbers live in a separate
  `LineNumberArea` widget whose width is driven by `line_number_area_width()`.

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
| `main_window.py` | MainWindow: tabs, page stack, menus, file ops, session wiring, stylesheet |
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

## Known issues — do not "fix" these by guessing

### Minimap text renders black / syntax highlighting never lands (Qt 6.12.1)

**Symptom.** The minimap's preview text is dark and unreadable, and the editor
shows no syntax colours. Changing the minimap text colour (`DIM_TEXT` in
`minimap.py`) or the editor palette has **no effect** — the relevant code paths
never run.

**Direct cause (minimap).** `MinimapWidget._render_content` reads the per-line
colour via `block.charFormat().foreground().color()`. When a block has no
foreground set, this returns black `#000000` with `isValid() == True` and
`lightnessF() == 0.0`. The guard

```python
if not color.isValid() or color.lightnessF() > 0.9:
    color = DIM_TEXT
```

therefore never fires: black *is* valid and its lightness is not `> 0.9`. The
`DIM_TEXT` fallback is effectively dead code, so every line is painted black on
the `#1b1e24` minimap background. Editing the colour constant changes nothing.

**Root cause (highlighting).** On Qt/PySide6 **6.12.1**,
`QSyntaxHighlighter.setFormat()` is a no-op. The highlighter computes correct
spans and calls `setFormat()` with the right block-relative offsets and
colours, but the formatting never reaches the document:

- after highlighting, **0 of N** characters have a foreground brush
  (`QTextCharFormat.hasProperty(QTextFormat.ForegroundBrush)` is `False`);
- `document().toHtml()` contains **no `<span>`** elements — text serialises as
  plain paragraphs;
- this holds for the file-open flow (`setPlainText` + `set_syntax_language`),
  after a real edit, and after an explicit `rehighlight()`;
- it reproduces with a **minimal** `QSyntaxHighlighter` subclass that only calls
  `self.setFormat(0, len(text), fmt)` in `highlightBlock` — so this is a Qt
  6.12.1 behaviour, **not** a bug in Stellar's highlighter logic. The span
  cache and the block-index scheme are verified correct; do not restructure
  them (see the invariant above).

Because no character format is ever applied, `block.charFormat()` (minimap) and
per-character `charFormat()` both fall back to the default black, which is what
makes the minimap look dark. Editor and minimap are two symptoms of this one
root cause.

**Related.** The existing `xfail` in `tests/test_syntax_highlighter.py` notes a
Qt 6.12.1 `rehighlight()`/`contentsChanged()` anomaly on this same build — very
likely the same family of regression.

**Guidance for the next agent.** The real fix is a workaround for `setFormat()`
being a no-op on Qt 6.12.1 — e.g. applying `QTextCharFormat` directly with
`QTextCursor.mergeCharFormat`, pinning to a Qt version where it works, or
upgrading/downgrading PySide6. Verify any candidate fix by checking that a
highlighted document actually has coloured characters (`hasProperty` / `toHtml`
spans), not merely that `_span_starts` is non-empty — the existing tests only
assert the spans are *computed*, which is why this went unnoticed.

# Stellar Text

A lightweight, native Linux text editor inspired by Sublime Text. Built with
Python 3 and PySide6 (Qt for Python), with a clean dark theme, tabbed
documents, line numbers and Sublime-style syntax highlighting.

![Stellar Text screenshot](assets/screenshot.png)

## Features

- Tabbed editing with multiple open documents
- Split view (View → Vertical Split, Alt+Shift+2, or the vertical-split
  button at the far right of a pane's tab bar, above its minimap):
  side-by-side panes, each with its own tabs, line-number gutter and
  minimap, opened with a fresh empty tab — click a side to make it the
  active pane (status bar, title and find/replace follow it); closing a
  side's last tab closes that side, and View → Single Pane joins every
  pane back into one (no tab is ever lost by joining)
- Double-click empty tab-bar space to open a new tab (Sublime-style)
- Sublime-style tab naming for unsaved buffers: the tab follows the first
  line of text (truncated), and the file name takes over once saved
- Minimap (overview ruler) on the right: drag the overlay to scroll, click
  elsewhere to jump, or hover and use the mouse wheel — it replaces the
  vertical scrollbar (keyboard scrolling still works)
- Line numbers, current-line highlighting and a monospaced programming font
- Sublime-style modified-line marks: lines changed since the last save are
  flagged with a vertical orange bar in the gutter; marks clear on save and
  never appear in unsaved buffers
- Sublime-style syntax highlighting in a One Dark colour scheme, powered by
  Pygments: the file extension picks the language automatically, and the
  status-bar selector (bottom-right) overrides it at any time
- Automatic indentation; Tab inserts four spaces
- Find & replace with wrap-around
- Case conversion for the selection: Uppercase / Lowercase (Ctrl+Shift+U /
  Ctrl+Shift+L), kept selected and undoable in one step
- Toggle code comments (Ctrl+/): the lines touched by the selection are
  commented or uncommented — `#`, `//`, `--`, `%` and friends for most
  languages, and `<!-- -->` / `/* */` wrapping for HTML, XML, Markdown and
  CSS
- Unsaved-change detection with save/discard/cancel prompts (empty buffers
  close without prompting — there is nothing to lose)
- Status bar with current line and column and the file's character encoding
  (UTF-8, or Latin-1 as a decoding fallback)
- Configurable font size (Ctrl++ / Ctrl+-)
- Application icon on the window, taskbar and desktop menu
- Monochrome menu icons for the most common actions (new, open, save,
  undo/redo, cut/copy/paste, find, font zoom, vertical split, about)
- Sublime-style session persistence: unsaved work survives restarts and
  quitting never prompts to discard changes
- Help menu with an About dialog: app version, copyright and the
  technologies behind the editor (Python 3, PySide6, Pygments)

## Requirements

- Python 3.10+
- PySide6 6.x
- Pygments 2.x (syntax highlighting)
- A Linux desktop session (X11 or Wayland)

## Installation

### Option A: uv (recommended)

```bash
cd stellar-text
uv venv .venv
uv pip install --python .venv/bin/python PySide6 Pygments
```

### Option B: pip + venv

```bash
cd stellar-text
python3 -m venv .venv
.venv/bin/pip install PySide6 Pygments
```

If PySide6 is not yet installed system-wide and you prefer a global install:

```bash
python3 -m pip install --user PySide6 Pygments
```

## Launch

From the project directory:

```bash
.venv/bin/python main.py
```

Or with the bundled launcher:

```bash
./stellar-text
```

If you installed PySide6 globally instead of into `.venv`, use:

```bash
python3 main.py
```

## Tests

The test suite runs headless with pytest:

```bash
.venv/bin/python -m pytest
```

Qt runs on the offscreen platform (no display needed) and each test uses an
isolated session file, so your real
`~/.local/share/stellar-text/session.json` is never touched. A handful of
tests are marked as known-issue TODOs (`pytest -rx` lists them with notes).

Install pytest into the venv with:

```bash
uv pip install --python .venv/bin/python pytest
```

## Desktop integration

The app icon lives at `icons/stellar-text.png`. To show it in the desktop
menu and taskbar, install it into the hicolor icon theme and add a
user-level `.desktop` entry (no root needed):

```bash
for s in 16 32 48 64 128 256 512; do
  mkdir -p ~/.local/share/icons/hicolor/${s}x${s}/apps
  magick icons/stellar-text.png -resize ${s}x${s} \
    ~/.local/share/icons/hicolor/${s}x${s}/apps/stellar-text.png
done
gtk-update-icon-cache -f -t ~/.local/share/icons/hicolor

cat > ~/.local/share/applications/stellar-text.desktop <<EOF
[Desktop Entry]
Type=Application
Name=Stellar Text
GenericName=Text Editor
Comment=Lightweight dark-themed text editor
Exec=$PWD/stellar-text
Icon=stellar-text
Terminal=false
Categories=TextEditor;Utility;
StartupWMClass=stellar-text
EOF
```

The app also sets its window icon and `desktopFileName` at startup, so the
taskbar and alt-tab entries pick up both the icon and the correct grouping.

`make desktop` automates the steps above (icons into `~/.local/share/icons`,
a `.desktop` entry into `~/.local/share/applications` pointing at the
bundled `stellar-text` launcher).

## Packaging

### AppImage (Linux)

`make appimage` (or `scripts/build-appimage.sh` directly) builds a
self-contained x86_64 AppImage:

```bash
make appimage
./dist/stellar-text-0.1.0-x86_64.AppImage
```

The build bundles a relocatable CPython
([python-build-standalone](https://github.com/astral-sh/python-build-standalone)),
PySide6-Essentials and Pygments — installed with pip into the bundle — plus
the app source and icons, so the target machine needs no Python or Qt at
all. PySide6-Essentials is used instead of the full PySide6 because the app
only needs QtCore/QtGui/QtWidgets; that keeps the AppImage a few hundred MB
smaller than bundling WebEngine/addons.

Notes:

- Downloads (standalone CPython and appimagetool) are cached under
  `build/cache/`, so repeat builds are fast; `make clean` removes them.
- The script smoke-tests both the bundle and the finished AppImage
  (headless) before reporting success; logs land in `build/`.
- `scripts/build-appimage.sh --with-tests` additionally runs the pytest
  suite against the bundled interpreter before packaging.
- The PySide6 wheels are `manylinux_2_34`, so the AppImage needs a
  reasonably modern glibc — fine on CachyOS/Arch and other current distros.
- ImageMagick (`magick`) generates the icon sizes when available.
- The bundled versions are pinned at the top of `scripts/build-appimage.sh`
  (PySide6 6.12.1, Pygments 2.21.0); bump them in step with the dev venv.

### Installing the AppImage

`make install-appimage` (after `make appimage`) installs it for the current
user: it copies the AppImage to `~/.local/bin/stellar-text.AppImage`,
installs the icons and writes a menu entry, so it shows up in the application
launcher — no root needed. `make uninstall-appimage` removes the AppImage and
the menu entry again. Note that `make desktop` (source-tree install) and
`make install-appimage` share the same menu entry — whichever ran last wins.

### macOS (.app)

`make macos` (run **on a Mac**; `scripts/build-macos.sh` directly works too)
builds a self-contained `.app` bundle:

```bash
make macos
open "dist/stellar-text-0.1.0-arm64.app"   # or double-click it in Finder
```

The bundle gets the same ingredients as the AppImage: a relocatable CPython
(python-build-standalone), PySide6-Essentials and Pygments installed with
pip, plus the app source and icons — the target machine needs no Python or
Qt at all.

Notes:

- The bundled interpreter matches your Mac's architecture (arm64 on Apple
  Silicon, x86_64 on Intel); the PySide6-Essentials wheel itself is
  universal2. The pinned wheels target **macOS 14 or newer**.
- Downloads are cached in `build/cache/`, shared with the AppImage build;
  `make clean` removes them.
- Current macOS refuses to launch a bundle whose main executable is a shell
  script, so the bundle's `CFBundleExecutable` is a tiny compiled stub
  (`scripts/macos-launcher.c`, built with `cc` — Xcode Command Line Tools
  required) that execs the bundled interpreter.
- The bundle is **ad-hoc signed** so Apple Silicon will run it. That is for
  local testing only: for distribution, sign with a Developer ID certificate
  and notarize.
- `scripts/build-macos.sh --with-tests` additionally runs the pytest suite
  against the bundled interpreter before packaging; the script smoke-tests
  the finished bundle headless either way. Logs land in `build/`.
- The bundled versions are pinned at the top of `scripts/build-macos.sh`
  (same CPython release, PySide6 6.12.1 and Pygments 2.21.0 as the AppImage
  build); bump them in step.

## Session persistence

Stellar Text keeps your work the way Sublime Text does:

- All open tabs — saved files and unsaved buffers alike — are written to
  `~/.local/share/stellar-text/session.json` shortly after you stop typing,
  and again when the window closes.
- On the next launch the session is restored: tabs, contents, dirty
  markers, caret positions, syntax language, file encoding and the active
  tab. The split layout is restored too — every tab remembers which pane
  it lives in, plus which pane was active.
- Quitting (Ctrl+Q or the window close button) never asks to discard
  changes — they are persisted, not lost.
- Clean buffers are reloaded from disk on restore, so external edits are
  picked up; dirty buffers keep their session copy so no work is ever lost.
- Closing a single tab (Ctrl+W) still asks before discarding unsaved
  changes — only quitting the app is prompt-free.  Empty buffers are the
  one exception: a tab whose contents are empty closes without a prompt.

The session file location can be overridden with the `STELLAR_SESSION_FILE`
environment variable.

## Syntax highlighting

Highlighting is powered by [Pygments](https://pygments.org) and uses a
Sublime-inspired One Dark colour scheme.

- **Automatic:** opening a file enables the language that matches its
  extension (`.py` → Python, `.json` → JSON, `Dockerfile` → Dockerfile, …).
  Unknown extensions and new untitled buffers start as Plain Text.
- **Manual:** the language selector in the bottom-right corner of the status
  bar lists 50+ languages; picking one re-highlights the document
  immediately. The choice is remembered per tab and survives restarts.
- Languages outside the curated list are still supported: when a file's
  detected language is not in the list, it is added to the selector on the
  fly (e.g. `.coffee` → CoffeeScript).
- Documents over 256 KB are left unhighlighted to keep typing responsive.

## Keyboard shortcuts

| Shortcut        | Action               |
|-----------------|----------------------|
| Ctrl+N          | New file             |
| Ctrl+O          | Open file            |
| Ctrl+S          | Save                 |
| Ctrl+Shift+S    | Save As              |
| Ctrl+W          | Close tab            |
| Ctrl+Q          | Quit                 |
| Ctrl+F          | Find                 |
| Ctrl+H          | Replace              |
| Ctrl+Shift+U    | Uppercase selection  |
| Ctrl+Shift+L    | Lowercase selection  |
| Ctrl+/          | Toggle comment       |
| Ctrl+Z          | Undo                 |
| Ctrl+Y          | Redo                 |
| Ctrl+X / C / V  | Cut / Copy / Paste   |
| Ctrl+A          | Select all           |
| Ctrl++ or Ctrl+=| Increase font size   |
| Ctrl+-          | Decrease font size   |
| Alt+Shift+2     | Vertical split (fresh tab in a new pane beside the active one; also the split button above the minimap) |
| Alt+Shift+1     | Single pane (join all panes back into one) |

## Project layout

```
stellar-text/
├── main.py                 # Application entry point
├── main_window.py          # Main window, menus, tabs, file operations
├── pane.py                 # One split side: tab bar + stacked editors + minimap
├── editor.py               # Code editor widget (gutter, highlight line, indenting)
├── minimap.py              # Right-side overview ruler with draggable overlay
├── syntax_highlighter.py   # Pygments-backed highlighting + language list
├── commenting.py           # Comment syntax per language + toggle logic (Ctrl+/)
├── find_replace.py         # Find & replace dialog
├── session.py              # Session save/restore (Sublime-style hot exit)
├── version.py              # App version (single source of truth)
├── tests/                  # pytest suite (offscreen Qt)
├── icons/                  # Application icon + monochrome menu icons (SVG)
├── assets/                 # README assets (screenshot)
├── scripts/
│   ├── build-appimage.sh   # AppImage builder (bundled CPython + PySide6)
│   ├── build-macos.sh      # macOS .app builder (same ingredients, .app layout)
│   └── macos-launcher.c    # compiled CFBundleExecutable stub for the .app
├── Makefile                # Developer tasks: venv, run, test, appimage, macos, …
└── README.md
```
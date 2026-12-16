# Stellar Text

A lightweight, native Linux text editor inspired by Sublime Text. Built with
Python 3 and PySide6 (Qt for Python), with a clean dark theme, tabbed
documents, line numbers and basic syntax highlighting.

## Features

- Tabbed editing with multiple open documents
- Minimap (overview ruler) on the right: drag the overlay to scroll or
  click elsewhere to jump
- Line numbers, current-line highlighting and a monospaced programming font
- Basic syntax highlighting (comments, strings, keywords, numbers)
- Automatic indentation; Tab inserts four spaces
- Find & replace with wrap-around
- Unsaved-change detection with save/discard/cancel prompts
- Status bar with current line and column
- Configurable font size (Ctrl++ / Ctrl+-)

## Requirements

- Python 3.10+
- PySide6 6.x
- A Linux desktop session (X11 or Wayland)

## Installation

### Option A: uv (recommended)

```bash
cd stellar-text
uv venv .venv
uv pip install --python .venv/bin/python PySide6
```

### Option B: pip + venv

```bash
cd stellar-text
python3 -m venv .venv
.venv/bin/pip install PySide6
```

If PySide6 is not yet installed system-wide and you prefer a global install:

```bash
python3 -m pip install --user PySide6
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
| Ctrl+Z          | Undo                 |
| Ctrl+Y          | Redo                 |
| Ctrl+X / C / V  | Cut / Copy / Paste   |
| Ctrl+A          | Select all           |
| Ctrl++ or Ctrl+=| Increase font size   |
| Ctrl+-          | Decrease font size   |

## Project layout

```
stellar-text/
├── main.py                 # Application entry point
├── main_window.py          # Main window, menus, tabs, file operations
├── editor.py               # Code editor widget (gutter, highlight line, indenting)
├── minimap.py              # Right-side overview ruler with draggable overlay
├── syntax_highlighter.py   # QSyntaxHighlighter implementation
├── find_replace.py         # Find & replace dialog
└── README.md
```
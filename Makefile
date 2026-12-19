# Stellar Text — developer tasks.
#
#   make venv       create/refresh .venv with PySide6, Pygments and pytest
#   make run        launch the app (needs: make venv)
#   make test       run the pytest suite headless (needs: make venv)
#   make check      byte-compile every module + run the test suite
#   make appimage   build dist/stellar-text-<version>-x86_64.AppImage
#   make desktop    install the icon + .desktop entry into ~/.local
#   make clean      remove build/ and dist/ (AppImage downloads included)

PYTHON  := .venv/bin/python
PYFILES := main.py main_window.py editor.py minimap.py syntax_highlighter.py \
 commenting.py find_replace.py session.py version.py

.DEFAULT_GOAL := help
.PHONY: help venv run test check appimage desktop clean

help:
	@echo "Stellar Text — make targets"
	@echo ""
	@echo "  make venv      create/refresh .venv with PySide6, Pygments and pytest"
	@echo "  make run       launch the app (needs: make venv)"
	@echo "  make test      run the pytest suite headless (needs: make venv)"
	@echo "  make check     byte-compile every module + run the test suite"
	@echo "  make appimage  build dist/stellar-text-<version>-x86_64.AppImage"
	@echo "  make desktop   install the icon + .desktop entry into ~/.local"
	@echo "  make clean     remove build/ and dist/ (AppImage downloads included)"

venv:
	@if [ ! -x "$(PYTHON)" ]; then \
	    if command -v uv >/dev/null 2>&1; then uv venv .venv; \
	    else python3 -m venv .venv; fi; \
	fi
	@if command -v uv >/dev/null 2>&1; then \
	    uv pip install --python "$(PYTHON)" PySide6 Pygments pytest; \
	else \
	    "$(PYTHON)" -m pip install --upgrade PySide6 Pygments pytest; \
	fi

run:
	@if [ ! -x "$(PYTHON)" ]; then echo "error: .venv missing — run 'make venv' first" >&2; exit 1; fi
	./stellar-text

test:
	@if [ ! -x "$(PYTHON)" ]; then echo "error: .venv missing — run 'make venv' first" >&2; exit 1; fi
	$(PYTHON) -m pytest

check:
	@if [ ! -x "$(PYTHON)" ]; then echo "error: .venv missing — run 'make venv' first" >&2; exit 1; fi
	$(PYTHON) -m py_compile $(PYFILES)
	$(PYTHON) -m pytest

appimage:
	bash scripts/build-appimage.sh

desktop:
	@mkdir -p ~/.local/share/applications ~/.local/share/icons/hicolor
	@for s in 16 32 48 64 128 256 512; do \
	    size=$${s}x$${s}; \
	    mkdir -p ~/.local/share/icons/hicolor/$$size/apps; \
	    if command -v magick >/dev/null 2>&1; then \
	        magick icons/stellar-text.png -resize $$size \
	            ~/.local/share/icons/hicolor/$$size/apps/stellar-text.png; \
	    else \
	        cp icons/stellar-text.png ~/.local/share/icons/hicolor/$$size/apps/stellar-text.png; \
	    fi; \
	done
	@gtk-update-icon-cache -f -t ~/.local/share/icons/hicolor 2>/dev/null || true
	@{ \
	    echo '[Desktop Entry]'; \
	    echo 'Type=Application'; \
	    echo 'Name=Stellar Text'; \
	    echo 'GenericName=Text Editor'; \
	    echo 'Comment=Lightweight dark-themed text editor'; \
	    echo 'Exec=$(CURDIR)/stellar-text'; \
	    echo 'Icon=stellar-text'; \
	    echo 'Terminal=false'; \
	    echo 'Categories=TextEditor;Utility;'; \
	    echo 'StartupWMClass=stellar-text'; \
	} > ~/.local/share/applications/stellar-text.desktop
	@echo "installed ~/.local/share/applications/stellar-text.desktop"

clean:
	rm -rf build dist
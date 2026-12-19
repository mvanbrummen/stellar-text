# Stellar Text — developer tasks.
#
#   make venv       create/refresh .venv with PySide6, Pygments and pytest
#   make run        launch the app (needs: make venv)
#   make test       run the pytest suite headless (needs: make venv)
#   make check      byte-compile every module + run the test suite
#   make appimage   build dist/stellar-text-<version>-x86_64.AppImage
#   make macos      build dist/stellar-text-<version>-<arch>.app (run on macOS)
#   make desktop    install the icon + .desktop entry into ~/.local
#   make clean      remove build/ and dist/ (packaging downloads included)

PYTHON  := .venv/bin/python
PYFILES := main.py main_window.py editor.py minimap.py syntax_highlighter.py \
 commenting.py find_replace.py session.py pane.py version.py
APPIMAGE_BIN  := $(HOME)/.local/bin/stellar-text.AppImage
DESKTOP_ENTRY := $(HOME)/.local/share/applications/stellar-text.desktop

.DEFAULT_GOAL := help
.PHONY: help venv run test check appimage macos desktop install-appimage \
        uninstall-appimage _icons clean

help:
	@echo "Stellar Text — make targets"
	@echo ""
	@echo "  make venv                 create/refresh .venv with PySide6, Pygments and pytest"
	@echo "  make run                  launch the app (needs: make venv)"
	@echo "  make test                 run the pytest suite headless (needs: make venv)"
	@echo "  make check                byte-compile every module + run the test suite"
	@echo "  make appimage             build dist/stellar-text-<version>-x86_64.AppImage"
	@echo "  make macos                build the macOS .app bundle (run on macOS)"
	@echo "  make install-appimage     install the AppImage for this user (~/.local/bin + menu entry)"
	@echo "  make uninstall-appimage   remove the installed AppImage + menu entry"
	@echo "  make desktop              install the icon + .desktop entry for the source tree"
	@echo "  make clean                remove build/ and dist/ (AppImage downloads included)"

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

# Build the macOS .app bundle. Must run on a Mac — see scripts/build-macos.sh.
macos:
	bash scripts/build-macos.sh

desktop: _icons
	@mkdir -p ~/.local/share/applications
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
	} > "$(DESKTOP_ENTRY)"
	@echo "installed $(DESKTOP_ENTRY)"

# Install the built AppImage for the current user: copy it to ~/.local/bin,
# install the icons and write the menu entry, so it shows up in the
# application launcher. Shares the menu entry with the `desktop` target —
# whichever ran last wins.
install-appimage: _icons
	@set -e; \
	img="$$(ls -t dist/stellar-text-*.AppImage 2>/dev/null | head -n 1)"; \
	if [ -z "$$img" ]; then \
	    echo "error: no AppImage in dist/ — run 'make appimage' first" >&2; \
	    exit 1; \
	fi; \
	mkdir -p ~/.local/bin ~/.local/share/applications; \
	cp "$$img" "$(APPIMAGE_BIN)"; \
	chmod +x "$(APPIMAGE_BIN)"; \
	{ \
	    echo '[Desktop Entry]'; \
	    echo 'Type=Application'; \
	    echo 'Name=Stellar Text'; \
	    echo 'GenericName=Text Editor'; \
	    echo 'Comment=Lightweight dark-themed text editor'; \
	    echo 'Exec=$(APPIMAGE_BIN)'; \
	    echo 'Icon=stellar-text'; \
	    echo 'Terminal=false'; \
	    echo 'Categories=TextEditor;Utility;'; \
	    echo 'StartupWMClass=stellar-text'; \
	} > "$(DESKTOP_ENTRY)"; \
	if command -v update-desktop-database >/dev/null 2>&1; then \
	    update-desktop-database ~/.local/share/applications 2>/dev/null || true; \
	fi; \
	echo "installed $(APPIMAGE_BIN) + $(DESKTOP_ENTRY)"

uninstall-appimage:
	@rm -f "$(APPIMAGE_BIN)" "$(DESKTOP_ENTRY)"
	@if command -v update-desktop-database >/dev/null 2>&1; then \
	    update-desktop-database ~/.local/share/applications 2>/dev/null || true; \
	fi
	@echo "removed $(APPIMAGE_BIN) and $(DESKTOP_ENTRY)"

# Install the app icon into the hicolor theme (shared by desktop and
# install-appimage).
_icons:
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

clean:
	rm -rf build dist
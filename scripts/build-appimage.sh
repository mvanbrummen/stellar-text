#!/usr/bin/env bash
# Build a self-contained Linux AppImage for Stellar Text.
#
# What it does:
#   1. Downloads a relocatable CPython (python-build-standalone) and
#      appimagetool, caching both under build/cache/ so repeat builds are
#      fast.
#   2. Assembles an AppDir: the bundled interpreter, PySide6-Essentials and
#      Pygments installed into it via pip, plus the app source and icons.
#      PySide6-Essentials is enough — the app only uses QtCore/QtGui/
#      QtWidgets — which avoids the much larger WebEngine/addons packages.
#   3. Smoke-tests the bundle by launching it headless.
#   4. Packs the AppDir into dist/stellar-text-<version>-x86_64.AppImage
#      with appimagetool and smoke-tests the finished AppImage too.
#
# Requirements: x86_64 Linux and curl. ImageMagick (magick) is used to
# generate icon sizes when available. The PySide6 wheels are manylinux_2_34,
# so the AppImage needs a reasonably modern glibc — fine on CachyOS/Arch and
# other current distros.
#
# Usage:
#   scripts/build-appimage.sh [--with-tests]
#
#     --with-tests  also run the pytest suite against the bundled interpreter
#                   before packaging (pytest is installed into a throwaway
#                   directory, not into the bundle)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# -- Pinned build inputs ------------------------------------------------------
PBS_RELEASE="20261215"  # python-build-standalone release tag
PBS_TARBALL="cpython-3.14.11+${PBS_RELEASE}-x86_64-unknown-linux-gnu-install_only.tar.gz"
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/${PBS_TARBALL}"
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage"
PYSIDE6_VERSION="6.12.1"  # keep in sync with the dev venv
PYGMENTS_VERSION="2.21.0"

APP_ID="stellar-text"
APP_NAME="Stellar Text"
SMOKE_SECONDS=6

RUN_TESTS=0
if [ "${1:-}" = "--with-tests" ]; then
    RUN_TESTS=1
elif [ $# -gt 0 ]; then
    printf 'error: unknown argument "%s" (try --with-tests)\n' "$1" >&2
    exit 1
fi

# -- Paths ---------------------------------------------------------------------
BUILD_DIR="$REPO_ROOT/build"
CACHE_DIR="$BUILD_DIR/cache"
APPDIR="$BUILD_DIR/AppDir"
DIST_DIR="$REPO_ROOT/dist"

log() { printf ':: %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

# -- Preflight ------------------------------------------------------------------
command -v curl >/dev/null 2>&1 || die "curl is required but not installed"
ARCH="$(uname -m)"
[ "$ARCH" = "x86_64" ] || die "only x86_64 is supported (found $ARCH): this build bundles an x86_64 CPython"

APP_VERSION="$(sed -nE 's/^APP_VERSION[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' version.py)"
[ -n "$APP_VERSION" ] || die "could not read APP_VERSION from version.py"
OUT="$DIST_DIR/${APP_ID}-${APP_VERSION}-${ARCH}.AppImage"

mkdir -p "$CACHE_DIR" "$DIST_DIR"

# -- Download cached inputs ------------------------------------------------------
download() {  # download <url> <dest>
    local url="$1" dest="$2"
    if [ -s "$dest" ]; then
        log "cache hit: $(basename "$dest")"
        return
    fi
    log "downloading $(basename "$dest")"
    curl -fL --retry 3 -o "$dest.part" "$url"
    mv "$dest.part" "$dest"
}

download "$PBS_URL" "$CACHE_DIR/$PBS_TARBALL"
download "$APPIMAGETOOL_URL" "$CACHE_DIR/appimagetool-x86_64.AppImage"
APPIMAGETOOL="$CACHE_DIR/appimagetool-x86_64.AppImage"
chmod +x "$APPIMAGETOOL"

# -- Assemble the AppDir ----------------------------------------------------------
log "assembling AppDir (bundled CPython + PySide6-Essentials)"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib"
# The tarball unpacks a single top-level "python/" directory.
tar -xzf "$CACHE_DIR/$PBS_TARBALL" -C "$APPDIR/usr" --strip-components=1
PYBIN="$APPDIR/usr/bin/python3"
"$PYBIN" --version >/dev/null || die "the bundled interpreter failed to start"
"$PYBIN" -m pip --version >/dev/null 2>&1 || die "the bundled interpreter has no pip"

"$PYBIN" -m pip install --disable-pip-version-check --cache-dir "$CACHE_DIR/pip" \
    "PySide6-Essentials==$PYSIDE6_VERSION" "Pygments==$PYGMENTS_VERSION"

# Optional: verify the bundle against the real test suite before packaging.
if [ "$RUN_TESTS" = 1 ]; then
    log "running the test suite against the bundled interpreter"
    "$PYBIN" -m pip install --disable-pip-version-check --cache-dir "$CACHE_DIR/pip" \
        --target "$BUILD_DIR/testdeps" pytest
    PYTHONPATH="$BUILD_DIR/testdeps" QT_QPA_PLATFORM=offscreen "$PYBIN" -m pytest -q
fi

# App source + icons live together: main.py resolves icons/ relative to itself.
log "copying app source and icons"
SRC_DIR="$APPDIR/usr/lib/stellar-text"
mkdir -p "$SRC_DIR"
cp ./*.py "$SRC_DIR/"
cp -r icons "$SRC_DIR/"

# Desktop entry (appimagetool picks it up from the AppDir root).
cat > "$APPDIR/$APP_ID.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=$APP_NAME
GenericName=Text Editor
Comment=Lightweight dark-themed text editor
Exec=AppRun
Icon=$APP_ID
Terminal=false
Categories=TextEditor;Utility;
StartupWMClass=$APP_ID
EOF

# Icons: multiple sizes for the hicolor theme, plus the AppDir root icon
# appimagetool uses for .DirIcon and desktop integration.
log "installing icons"
ICON_SRC="icons/stellar-text.png"
[ -f "$ICON_SRC" ] || die "missing $ICON_SRC"
HAVE_MAGICK=0
command -v magick >/dev/null 2>&1 && HAVE_MAGICK=1
for s in 16 32 48 64 128 256 512; do
    dest_dir="$APPDIR/usr/share/icons/hicolor/${s}x${s}/apps"
    mkdir -p "$dest_dir"
    if [ "$HAVE_MAGICK" = 1 ]; then
        magick "$ICON_SRC" -resize "${s}x${s}" "$dest_dir/$APP_ID.png"
    else
        cp "$ICON_SRC" "$dest_dir/$APP_ID.png"
    fi
done
[ "$HAVE_MAGICK" = 1 ] || log "warning: magick not found; icon sizes are unrescaled copies"
cp "$ICON_SRC" "$APPDIR/$APP_ID.png"
ln -sf "$APP_ID.png" "$APPDIR/.DirIcon"

# Launcher: run the bundled interpreter on the bundled source. The AppImage
# mounts at a random path, so resolve everything relative to this script.
cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Launch Stellar Text with the interpreter bundled in this AppImage.
APPDIR="$(dirname "$(readlink -f "$0")")"
exec "$APPDIR/usr/bin/python3" "$APPDIR/usr/lib/stellar-text/main.py" "$@"
EOF
chmod +x "$APPDIR/AppRun"

# -- Smoke test --------------------------------------------------------------------
# Exit code 124 means `timeout` killed a still-running app: it started fine.
smoke_test() {  # smoke_test <label> <executable>
    local label="$1"; shift
    local session="$BUILD_DIR/smoke-session.json"
    local logfile="$BUILD_DIR/smoke-$label.log"
    local rc=0
    rm -f "$session"
    timeout "$SMOKE_SECONDS" env QT_QPA_PLATFORM=offscreen STELLAR_SESSION_FILE="$session" \
        "$@" >"$logfile" 2>&1 || rc=$?
    rm -f "$session"
    if [ "$rc" -ne 124 ]; then
        printf 'error: smoke test "%s" exited with %s\n' "$label" "$rc" >&2
        if [ -s "$logfile" ]; then
            tail -n 20 "$logfile" >&2
        fi
        exit 1
    fi
    log "smoke test passed: $label"
}

smoke_test appdir "$APPDIR/AppRun"

# -- Pack the AppImage ---------------------------------------------------------------
log "packing AppImage with appimagetool"
rm -f "$OUT"
if ARCH="$ARCH" "$APPIMAGETOOL" "$APPDIR" "$OUT" 2>&1 | tee "$BUILD_DIR/appimagetool.log"; then
    :
else
    # Direct execution of appimagetool needs FUSE; fall back to extraction.
    log "appimagetool failed (FUSE unavailable?); retrying with --appimage-extract-and-run"
    ARCH="$ARCH" "$APPIMAGETOOL" --appimage-extract-and-run "$APPDIR" "$OUT" \
        2>&1 | tee -a "$BUILD_DIR/appimagetool.log"
fi
[ -x "$OUT" ] || die "appimagetool did not produce $OUT (see $BUILD_DIR/appimagetool.log)"

# -- Smoke test the finished AppImage --------------------------------------------------
# --appimage-extract unpacks the payload without needing FUSE.
log "smoke-testing the finished AppImage"
rm -rf "$BUILD_DIR/squashfs-root"
( cd "$BUILD_DIR" && "$OUT" --appimage-extract >/dev/null )
smoke_test appimage "$BUILD_DIR/squashfs-root/AppRun"
rm -rf "$BUILD_DIR/squashfs-root"

log "done: $OUT ($(du -h "$OUT" | cut -f1))"
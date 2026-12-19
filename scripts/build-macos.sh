#!/usr/bin/env bash
# Build a self-contained macOS .app bundle for Stellar Text.
#
# What it does:
#   1. Downloads a relocatable CPython (python-build-standalone) for this
#      Mac's architecture, caching it under build/cache/ (shared with the
#      AppImage build), so repeat builds are fast.
#   2. Assembles the bundle: the bundled interpreter, PySide6-Essentials and
#      Pygments installed into it via pip, plus the app source and icons —
#      the same ingredients as the AppImage build, wrapped in a Contents/
#      layout. PySide6-Essentials is enough — the app only uses
#      QtCore/QtGui/QtWidgets — and its macOS wheels are universal2.
#   3. Compiles scripts/macos-launcher.c into CFBundleExecutable: current
#      macOS refuses to launch a bundle whose main executable is a shell
#      script, so the launcher is a tiny Mach-O stub that execs the bundled
#      interpreter on the bundled main.py.
#   4. Generates the .icns app icon from icons/stellar-text.png with sips +
#      iconutil (macOS built-ins) and writes an Info.plist.
#   5. Ad-hoc codesigns the bundle (Apple Silicon will not run unsigned
#      binaries) and smoke-tests it headless before reporting success.
#
# Requirements: macOS 14+ (the pinned PySide6 wheels target macOS 14), curl
# and a C compiler (Xcode Command Line Tools: `xcode-select --install`).
# Ad-hoc signing is for local testing only — for distribution, sign with a
# Developer ID certificate and notarize.
#
# Usage:
#   scripts/build-macos.sh [--with-tests]
#
#     --with-tests  also run the pytest suite against the bundled interpreter
#                   before packaging (pytest is installed into a throwaway
#                   directory, not into the bundle)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

# -- Pinned build inputs ------------------------------------------------------
PBS_RELEASE="20261215"  # python-build-standalone release tag, same as AppImage
PBS_PYTHON="3.14.11"
PYSIDE6_VERSION="6.12.1"  # keep in sync with the dev venv
PYGMENTS_VERSION="2.21.0"

APP_ID="stellar-text"
APP_NAME="Stellar Text"
BUNDLE_ID="com.stellar-text.StellarText"
EXECUTABLE="StellarText"
LAUNCHER_SRC="$REPO_ROOT/scripts/macos-launcher.c"
MIN_MACOS="14.0"  # the pinned PySide6-Essentials wheels are macosx_14_0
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
CACHE_DIR="$BUILD_DIR/cache"  # shared with the AppImage build
DIST_DIR="$REPO_ROOT/dist"

log() { printf ':: %s\n' "$*"; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

# -- Preflight ------------------------------------------------------------------
[ "$(uname -s)" = "Darwin" ] \
    || die "this script builds the macOS .app bundle and must run on macOS (found $(uname -s))"
command -v curl >/dev/null 2>&1 || die "curl is required but not installed"
command -v cc >/dev/null 2>&1 \
    || die "a C compiler is required (for the launcher stub) — install the Xcode Command Line Tools: xcode-select --install"
[ -f "$LAUNCHER_SRC" ] || die "missing $LAUNCHER_SRC"

ARCH="$(uname -m)"
case "$ARCH" in
    arm64)  PBS_TARGET="aarch64-apple-darwin" ;;
    x86_64) PBS_TARGET="x86_64-apple-darwin" ;;
    *)      die "unsupported macOS architecture: $ARCH" ;;
esac

APP_VERSION="$(sed -nE 's/^APP_VERSION[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' version.py)"
[ -n "$APP_VERSION" ] || die "could not read APP_VERSION from version.py"
OUT="$DIST_DIR/${APP_ID}-${APP_VERSION}-${ARCH}.app"
CONTENTS="$OUT/Contents"
RESOURCES="$CONTENTS/Resources"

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

PBS_TARBALL="cpython-${PBS_PYTHON}+${PBS_RELEASE}-${PBS_TARGET}-install_only.tar.gz"
PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/${PBS_TARBALL}"
download "$PBS_URL" "$CACHE_DIR/$PBS_TARBALL"

# -- Assemble the .app bundle -----------------------------------------------------
log "assembling $OUT"
rm -rf "$OUT"
mkdir -p "$CONTENTS/MacOS" "$RESOURCES"

# The tarball unpacks a single top-level "python/" directory, so the
# interpreter tree lands at Resources/python/ as-is.
tar -xzf "$CACHE_DIR/$PBS_TARBALL" -C "$RESOURCES"
PYBIN="$RESOURCES/python/bin/python3"
[ -x "$PYBIN" ] || die "unexpected layout after unpacking $PBS_TARBALL (expected python/bin/python3)"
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
SRC_DIR="$RESOURCES/stellar-text"
mkdir -p "$SRC_DIR"
cp ./*.py "$SRC_DIR/"
cp -r icons "$SRC_DIR/"

# Launcher: current macOS (LaunchServices) refuses to launch a bundle whose
# CFBundleExecutable is a shell script, so compile the tiny C stub — it
# resolves its own location inside the bundle and execs the bundled
# interpreter on main.py, forwarding any arguments.
log "compiling the launcher stub"
cc -Os -Wall -Wextra -o "$CONTENTS/MacOS/$EXECUTABLE" "$LAUNCHER_SRC"
chmod +x "$CONTENTS/MacOS/$EXECUTABLE"

# Icons: generate an .icns from the 512px source PNG with the macOS
# built-ins. The source is 512px, so the 1024px representation (@2x of 512)
# is simply omitted — iconutil accepts a partial iconset.
ICON_SRC="icons/stellar-text.png"
[ -f "$ICON_SRC" ] || die "missing $ICON_SRC"
ICNS="$RESOURCES/${APP_ID}.icns"
ICONSET="$BUILD_DIR/${APP_ID}.iconset"
HAVE_ICON=0
if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
    rm -rf "$ICONSET"
    mkdir -p "$ICONSET"
    for entry in \
        16:icon_16x16 32:icon_16x16@2x 32:icon_32x32 64:icon_32x32@2x \
        128:icon_128x128 256:icon_128x128@2x 256:icon_256x256 \
        512:icon_256x256@2x 512:icon_512x512
    do
        size="${entry%%:*}"
        name="${entry#*:}"
        sips -z "$size" "$size" "$ICON_SRC" --out "$ICONSET/$name.png" >/dev/null \
            || log "warning: sips failed for $name; icon may be missing a size"
    done
    if iconutil -c icns "$ICONSET" -o "$ICNS" 2>/dev/null; then
        HAVE_ICON=1
        rm -rf "$ICONSET"
    else
        log "warning: iconutil failed; the app will use the generic icon"
    fi
else
    log "warning: sips/iconutil not found; the app will use the generic icon"
fi

# Info.plist. CFBundleIconFile is only set when the .icns was generated.
log "writing Info.plist"
ICON_KEY=""
if [ "$HAVE_ICON" = 1 ]; then
    ICON_KEY="    <key>CFBundleIconFile</key>
    <string>$APP_ID</string>"
fi
cat > "$CONTENTS/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>
    <string>$APP_NAME</string>
    <key>CFBundleDisplayName</key>
    <string>$APP_NAME</string>
    <key>CFBundleIdentifier</key>
    <string>$BUNDLE_ID</string>
    <key>CFBundleExecutable</key>
    <string>$EXECUTABLE</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundleVersion</key>
    <string>$APP_VERSION</string>
    <key>CFBundleShortVersionString</key>
    <string>$APP_VERSION</string>
    <key>LSMinimumSystemVersion</key>
    <string>$MIN_MACOS</string>
    <key>NSHighResolutionCapable</key>
    <true/>
    <key>NSPrincipalClass</key>
    <string>NSApplication</string>
$ICON_KEY
</dict>
</plist>
EOF

# -- Ad-hoc signing ------------------------------------------------------------------
# Apple Silicon refuses to launch unsigned binaries, so sign the whole bundle
# ad-hoc. This is for local testing only — for distribution, sign with a
# Developer ID certificate and notarize.
if command -v codesign >/dev/null 2>&1; then
    log "ad-hoc signing the bundle"
    codesign --force --deep --sign - "$OUT"
else
    log "warning: codesign not found; skipping signing — Apple Silicon may refuse to launch the app"
fi

# -- Smoke test ------------------------------------------------------------------------
# The app must still be running after SMOKE_SECONDS: it started fine. (Unlike
# GNU timeout, macOS has no built-in equivalent, so use a background process
# and kill it.)
smoke_test() {  # smoke_test <label> <executable...>
    local label="$1"; shift
    local session="$BUILD_DIR/smoke-$label-session.json"
    local logfile="$BUILD_DIR/smoke-$label.log"
    local rc=0
    rm -f "$session"
    QT_QPA_PLATFORM=offscreen STELLAR_SESSION_FILE="$session" "$@" >"$logfile" 2>&1 &
    local pid=$!
    sleep "$SMOKE_SECONDS"
    if kill -0 "$pid" 2>/dev/null; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    else
        wait "$pid" || rc=$?
    fi
    rm -f "$session"
    if [ "$rc" -ne 0 ]; then
        printf 'error: smoke test "%s" exited with %s\n' "$label" "$rc" >&2
        if [ -s "$logfile" ]; then
            tail -n 20 "$logfile" >&2
        fi
        exit 1
    fi
    log "smoke test passed: $label"
}

# Exercise the bundle the way Finder/`open` would: the compiled launcher
# execs the bundled interpreter on the bundled main.py.
smoke_test app "$OUT/Contents/MacOS/$EXECUTABLE"

log "done: $OUT ($(du -sh "$OUT" | cut -f1))"
log "run it with: open \"$OUT\""
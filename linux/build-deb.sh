#!/bin/bash
# Builds home-reels-<version>.deb for Linux Mint / Ubuntu / Debian from this folder.
# Usage: ./linux/build-deb.sh [output-folder]     (needs only dpkg-deb)
# The package just copies files: it has no install scripts, adds no service and
# starts nothing at login.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$SRC/linux}"
VERSION="3.8.1"
ROOT="$(mktemp -d)"
trap 'rm -rf "$ROOT"' EXIT
chmod 755 "$ROOT"

install -Dm644 "$SRC/server.py" "$ROOT/usr/share/home-reels/server.py"
install -Dm644 "$SRC/captions.py" "$ROOT/usr/share/home-reels/captions.py"
install -Dm644 "$SRC/similar.py" "$ROOT/usr/share/home-reels/similar.py"
for f in clip-vit-b16.onnx libonnxruntime-linux-x86_64.so LICENSE-clip.txt LICENSE-onnxruntime.txt ThirdPartyNotices.txt; do
  install -Dm644 "$SRC/engine/$f" "$ROOT/usr/share/home-reels/engine/$f"
done
for f in "$SRC"/static/*; do
  install -Dm644 "$f" "$ROOT/usr/share/home-reels/static/$(basename "$f")"
done
install -Dm755 "$SRC/linux/home-reels" "$ROOT/usr/bin/home-reels"
install -Dm644 "$SRC/linux/home-reels.desktop" "$ROOT/usr/share/applications/home-reels.desktop"
install -Dm644 "$SRC/static/icon.svg" "$ROOT/usr/share/icons/hicolor/scalable/apps/home-reels.svg"
install -Dm644 "$SRC/LICENSE" "$ROOT/usr/share/doc/home-reels/copyright"
install -Dm644 "$SRC/linux/README.md" "$ROOT/usr/share/doc/home-reels/README.md"

mkdir -p "$ROOT/DEBIAN"
cat > "$ROOT/DEBIAN/control" <<CONTROL
Package: home-reels
Version: $VERSION
Architecture: amd64
Maintainer: Home Reels <home-reels@localhost>
Section: video
Priority: optional
Installed-Size: $(du -sk "$ROOT/usr" | cut -f1)
Depends: python3 (>= 3.8), python3-numpy, ffmpeg, zenity, xdg-utils, libglib2.0-bin
Suggests: mpv
Conflicts: home-studio
Replaces: home-studio
Description: Private, local player for your own video folders
 Browse your video folders as rows of posters and play them in the browser
 with mpv's keys, with offline captions and translation to English. Listens on
 127.0.0.1 only and runs only while its terminal window is open.
CONTROL
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "$OUT/home-reels-$VERSION.deb"

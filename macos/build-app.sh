#!/bin/bash
# Builds "Home Studio.app" from this folder and puts it in ~/Applications.
# Usage: ./macos/build-app.sh [destination-folder]
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${1:-$HOME/Applications}"
APP="$DEST/Home Studio.app"

mkdir -p "$DEST"
rm -rf "$APP"
mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources/app"

cp "$SRC/server.py" "$SRC/captions.py" "$SRC/similar.py" "$SRC/Home Studio.command" "$APP/Contents/Resources/app/"
chmod +x "$APP/Contents/Resources/app/Home Studio.command"
cp -R "$SRC/static" "$SRC/engine" "$APP/Contents/Resources/app/"
cp "$SRC/macos/launcher.sh" "$APP/Contents/MacOS/HomeStudio"
chmod +x "$APP/Contents/MacOS/HomeStudio"

cat > "$APP/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Home Studio</string>
  <key>CFBundleDisplayName</key><string>Home Studio</string>
  <key>CFBundleIdentifier</key><string>local.homestudio.launcher</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>HomeStudio</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>LSUIElement</key><true/>
</dict>
</plist>
PLIST

# Icon: make an .icns from icon.png with the tools that ship with macOS.
if command -v iconutil >/dev/null && command -v sips >/dev/null; then
  ICONSET="$(mktemp -d)/AppIcon.iconset"
  mkdir -p "$ICONSET"
  for s in 16 32 128 256 512; do
    sips -z $s $s "$SRC/macos/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    sips -z $((s*2)) $((s*2)) "$SRC/macos/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
  done
  iconutil -c icns "$ICONSET" -o "$APP/Contents/Resources/AppIcon.icns"
fi

# It was built on this Mac, so clear any download flag and sign it ad hoc.
xattr -cr "$APP" 2>/dev/null || true
codesign --force --deep -s - "$APP" >/dev/null 2>&1 || true

echo "Built: $APP"
echo "Open it from Launchpad or Spotlight (\"Home Studio\"), or drag it to your Dock."

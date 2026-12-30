#!/bin/bash
# Builds Home-Reels-Mac.dmg: Home Reels.app with its own Python and ffmpeg inside, for
# both Apple silicon and Intel, so there is nothing else to install.
# Usage: ./macos/build-dmg.sh [output-folder]
# Runs on a Mac with Xcode's command line tools, plus: brew install meson ninja nasm pkgconf
# GitHub runs it on every change to the Mac app; see .github/workflows/mac-app.yml.
set -euo pipefail
SRC="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-$SRC/macos}"
VERSION="3.18"
export MACOSX_DEPLOYMENT_TARGET=11.0

PY_RELEASE=20261215
PY_VERSION=3.13.18
PY_SHA_arm64=d48c41b0e03bb060c3a87e18b00e4b1947671fb0286fa6c9066e1637f40c82c8
PY_SHA_x86_64=f42a1c210e73a27dcbecb5bafc0ef6733b5d9f2606c73fc714ecef3e3428cfc0
FFMPEG_TAG=n8.1.4
FFMPEG_COMMIT=b591b1fc0f69af869a2462963b96ef8aeeb456b6
DAV1D_TAG=1.5.5
DAV1D_COMMIT=6c7bee685677fd997a431302be4fea8ea4017606

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
APP="$WORK/dmg/Home Reels.app"
RES="$APP/Contents/Resources"
mkdir -p "$OUT" "$APP/Contents/MacOS" "$RES/app" "$RES/bin" "$RES/licences"
OUT="$(cd "$OUT" && pwd)"

fetch() {  # name, address, tag, commit
  git -c advice.detachedHead=false clone -q --depth 1 --branch "$3" "$2" "$WORK/$1"
  [ "$(git -C "$WORK/$1" rev-parse HEAD)" = "$4" ] || { echo "$1 isn't the expected version"; exit 1; }
}

# ---- Python, from https://github.com/astral-sh/python-build-standalone
for arch in arm64 x86_64; do
  triple="${arch/arm64/aarch64}-apple-darwin"
  sha="PY_SHA_$arch"
  curl -fsSL --retry 3 -o "$WORK/python-$arch.tar.gz" \
    "https://github.com/astral-sh/python-build-standalone/releases/download/$PY_RELEASE/cpython-$PY_VERSION%2B$PY_RELEASE-$triple-install_only_stripped.tar.gz"
  echo "${!sha}  $WORK/python-$arch.tar.gz" | shasum -a 256 -c -
  mkdir "$WORK/py-$arch"
  tar -xzf "$WORK/python-$arch.tar.gz" -C "$WORK/py-$arch"
  P="$WORK/py-$arch/python"
  L="$P/lib/python${PY_VERSION%.*}"
  # Parts Home Reels never uses.
  rm -rf "$P/include" "$P/share" "$P/lib/pkgconfig" "$P"/lib/{tcl,tk,itcl,thread}* "$P"/lib/lib{tcl,tk}* \
    "$L"/{test,idlelib,tkinter,turtledemo,ensurepip,lib2to3,site-packages} "$L"/lib-dynload/_tkinter*
  find "$P/bin" -type f ! -name "python${PY_VERSION%.*}" -delete
  find "$P/bin" -type l ! -name python3 -delete
  find "$P" -name __pycache__ -type d -prune -exec rm -rf {} +
  mv "$P" "$RES/python-$arch"
done

# ---- ffmpeg, without any GPL parts: macOS's own encoder makes the video
fetch dav1d https://github.com/videolan/dav1d.git "$DAV1D_TAG" "$DAV1D_COMMIT"
fetch ffmpeg https://github.com/FFmpeg/FFmpeg.git "$FFMPEG_TAG" "$FFMPEG_COMMIT"
for arch in arm64 x86_64; do
  cpu="${arch/arm64/aarch64}"
  cat > "$WORK/$arch.ini" <<INI
[binaries]
c = ['clang', '-arch', '$arch']
ar = 'ar'
strip = 'strip'
nasm = 'nasm'
[host_machine]
system = 'darwin'
cpu_family = '$cpu'
cpu = '$cpu'
endian = 'little'
INI
  meson setup "$WORK/dav1d-$arch" "$WORK/dav1d" --cross-file "$WORK/$arch.ini" --prefix "$WORK/deps-$arch" \
    --libdir lib --buildtype release --default-library static -Denable_tools=false -Denable_tests=false
  meson install -C "$WORK/dav1d-$arch"
  mkdir "$WORK/ffmpeg-$arch"
  (cd "$WORK/ffmpeg-$arch"
   PKG_CONFIG_LIBDIR="$WORK/deps-$arch/lib/pkgconfig" "$WORK/ffmpeg/configure" \
     --arch="$cpu" --target-os=darwin --enable-cross-compile --cc="clang -arch $arch" --pkg-config=pkg-config \
     --disable-autodetect --enable-videotoolbox --enable-audiotoolbox --enable-zlib --enable-libdav1d \
     --disable-network --disable-doc --disable-debug --disable-ffplay || { tail -40 ffbuild/config.log; exit 1; }
   make -s -j"$(sysctl -n hw.ncpu)" ffmpeg ffprobe)
done
for tool in ffmpeg ffprobe; do
  lipo -create "$WORK/ffmpeg-arm64/$tool" "$WORK/ffmpeg-x86_64/$tool" -output "$RES/bin/$tool"
done

# ---- Home Reels itself
cp "$SRC"/{server,captions,similar}.py "$RES/app/"
cp -R "$SRC/static" "$RES/app/"
mkdir "$RES/app/engine"
cp "$SRC"/engine/{*.onnx,*.dylib,*.txt} "$RES/app/engine/"
for arch in arm64 x86_64; do
  swiftc -O -target "$arch-apple-macos11.0" "$SRC/macos/app/main.swift" -o "$WORK/launcher-$arch"
done
lipo -create "$WORK"/launcher-{arm64,x86_64} -output "$APP/Contents/MacOS/Home Reels"

# Compiled ahead of time, because the app never writes into itself.
for arch in arm64 x86_64; do
  "$RES/python-$(uname -m)/bin/python3" -m compileall -q --invalidation-mode unchecked-hash "$RES/python-$arch/lib"
done
"$RES/python-$(uname -m)/bin/python3" -m compileall -q --invalidation-mode unchecked-hash "$RES/app"

# ---- Licences. ffmpeg's asks for its source to come along, so it does.
cp "$SRC/LICENSE" "$RES/licences/Home Reels.txt"
cp "$WORK/ffmpeg/COPYING.LGPLv2.1" "$RES/licences/ffmpeg.txt"
cp "$WORK/dav1d/COPYING" "$RES/licences/dav1d.txt"
cp "$RES/python-arm64/lib/python${PY_VERSION%.*}/LICENSE.txt" "$RES/licences/Python.txt"
git -C "$WORK/ffmpeg" archive --prefix="ffmpeg-$FFMPEG_TAG/" HEAD | xz -9 > "$RES/licences/ffmpeg-$FFMPEG_TAG-source.tar.xz"
cp "$SRC/macos/build-dmg.sh" "$RES/licences/how-it-was-built.sh"

ICONSET="$WORK/AppIcon.iconset"
mkdir "$ICONSET"
for s in 16 32 128 256 512; do
  sips -z $s $s "$SRC/macos/icon.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$SRC/macos/icon.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$RES/AppIcon.icns"

cat > "$APP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key><string>Home Reels</string>
  <key>CFBundleDisplayName</key><string>Home Reels</string>
  <key>CFBundleIdentifier</key><string>io.github.dsb4k8.home-reels</string>
  <key>CFBundleVersion</key><string>$VERSION</string>
  <key>CFBundleShortVersionString</key><string>$VERSION</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>Home Reels</string>
  <key>CFBundleIconFile</key><string>AppIcon</string>
  <key>LSMinimumSystemVersion</key><string>11.0</string>
  <key>LSApplicationCategoryType</key><string>public.app-category.video</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>NSDesktopFolderUsageDescription</key><string>To play the videos in the folders you add.</string>
  <key>NSDocumentsFolderUsageDescription</key><string>To play the videos in the folders you add.</string>
  <key>NSDownloadsFolderUsageDescription</key><string>To play the videos in the folders you add.</string>
  <key>NSRemovableVolumesUsageDescription</key><string>To play the videos in the folders you add.</string>
  <key>NSNetworkVolumesUsageDescription</key><string>To play the videos in the folders you add.</string>
</dict>
</plist>
PLIST

# ---- Sign (without an Apple developer account, so macOS asks once before opening it)
xattr -cr "$APP"
find "$RES" -type f \( -name '*.dylib' -o -name '*.so' -o -path '*/bin/*' \) -print0 |
  while IFS= read -r -d '' f; do codesign --force -s - "$f"; done
codesign --force -s - "$APP"
codesign --verify --deep --strict "$APP"

ln -s /Applications "$WORK/dmg/Applications"
rm -f "$OUT/Home-Reels-Mac.dmg"
hdiutil create -quiet -volname "Home Reels" -srcfolder "$WORK/dmg" -fs HFS+ -format UDZO "$OUT/Home-Reels-Mac.dmg"
echo "Built: $OUT/Home-Reels-Mac.dmg ($(du -h "$OUT/Home-Reels-Mac.dmg" | cut -f1))"

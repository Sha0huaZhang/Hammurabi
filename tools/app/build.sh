#!/bin/sh
# 构建 HamPreview.app 并安装到 ~/Applications。
#   ./tools/app/build.sh                 # 安装到 ~/Applications
#   PREFIX=/Applications ./tools/app/build.sh   # 需要 sudo
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
prefix=${PREFIX:-$HOME/Applications}
app="$prefix/HamPreview.app"
build="$root/.build"

mkdir -p "$build"
swiftc -O -parse-as-library \
    "$root/tools/swift/HamCore.swift" \
    "$root/tools/app/App.swift" \
    -o "$build/HamPreview"

rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
cp "$build/HamPreview" "$app/Contents/MacOS/HamPreview"

cat > "$app/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key>            <string>HamPreview</string>
    <key>CFBundleDisplayName</key>     <string>HamPreview</string>
    <key>CFBundleIdentifier</key>      <string>org.summerwave.hampreview</string>
    <key>CFBundleExecutable</key>      <string>HamPreview</string>
    <key>CFBundlePackageType</key>     <string>APPL</string>
    <key>CFBundleShortVersionString</key> <string>0.1.0</string>
    <key>CFBundleVersion</key>         <string>1</string>
    <key>LSMinimumSystemVersion</key>  <string>13.0</string>
    <key>NSHighResolutionCapable</key> <true/>
    <key>CFBundleDocumentTypes</key>
    <array>
        <dict>
            <key>CFBundleTypeName</key>   <string>Hammurabi document</string>
            <key>CFBundleTypeRole</key>   <string>Viewer</string>
            <key>LSHandlerRank</key>      <string>Alternate</string>
            <key>CFBundleTypeExtensions</key>
            <array><string>ham</string><string>hammu</string></array>
        </dict>
    </array>
</dict>
</plist>
PLIST

# 临时签名，避免每次启动都被 Gatekeeper 拦
codesign --force --deep --sign - "$app" >/dev/null 2>&1 || true

echo "已构建: $app"
echo "打开: open \"$app\""

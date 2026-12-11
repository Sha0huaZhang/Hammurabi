#!/bin/sh
# 构建 HamPreview.app 并安装到 ~/Applications。
#   ./App/macOS/build.sh                 # 安装到 ~/Applications
#   PREFIX=/Applications ./App/macOS/build.sh   # 需要 sudo
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
prefix=${PREFIX:-$HOME/Applications}
app="$prefix/HamPreview.app"
build="$root/build"

# App 的地板是 13.0，不是 CLI 的 12.0：App.swift 用了 Swift Concurrency
# （@MainActor / Task），而 libswift_Concurrency.dylib 从 macOS 13 才进系统。
# Info.plist 的 LSMinimumSystemVersion 与这里的部署目标**必须一致**，
# 否则会出现"plist 说 13.0、二进制却要 27.2"这种装上去打不开的产物。
APP_MIN_MACOS=13.0
# 版本号跟 CLI 走，不在这里另立一个：两个数字一旦分家，发行物里就会出现
# "hamc 0.2.0、App 0.1.0"这种说不清谁配谁的情况。
version=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$root/cli/python/hamc.py")
[ -n "$version" ] || { echo "读不到 VERSION" >&2; exit 1; }
host_arch=$(uname -m)
[ "${ALL_ARCHS:-0}" = "1" ] && archs="$host_arch $([ "$host_arch" = "arm64" ] && echo x86_64 || echo arm64)" || archs="$host_arch"

mkdir -p "$build"
for arch in $archs; do
    MACOSX_DEPLOYMENT_TARGET=$APP_MIN_MACOS swiftc -O -parse-as-library \
        -target "$arch-apple-macosx$APP_MIN_MACOS" \
        "$root/cli/swift/HamCore.swift" \
        "$root/App/macOS/App.swift" \
        -o "$build/HamPreview-$arch"
done

rm -rf "$app"
mkdir -p "$app/Contents/MacOS"
cp "$build/HamPreview-$host_arch" "$app/Contents/MacOS/HamPreview"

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
    <key>CFBundleShortVersionString</key> <string>VERSION_PLACEHOLDER</string>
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
            <array><string>ham</string></array>
        </dict>
    </array>
</dict>
</plist>
PLIST

# plist 里那行占位符现在填上真实版本（写在 heredoc 里展开的话，其他 $ 也要小心）
sed -i '' "s/VERSION_PLACEHOLDER/$version/" "$app/Contents/Info.plist"

# 临时签名，避免每次启动都被 Gatekeeper 拦
codesign --force --deep --sign - "$app" >/dev/null 2>&1 || true

echo "已构建: $app"
echo "打开: open \"$app\""

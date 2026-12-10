#!/bin/sh
# 编译并安装 hamc（Swift 参考渲染器）。
#   ./tools/install-swift.sh              → 安装到 ~/.local/bin
#   PREFIX=/usr/local ./tools/install-swift.sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
prefix=${PREFIX:-$HOME/.local}
dest="$prefix/bin"

mkdir -p "$root/.build"
swiftc -O \
    "$root/tools/swift/HamCore.swift" \
    "$root/tools/swift/main.swift" \
    -o "$root/.build/hamc.tmp"

mkdir -p "$dest" "$prefix/lib"
install -m 755 "$root/.build/hamc.tmp" "$dest/hamc"
install -m 644 "$root/python/ham.py" "$prefix/lib/ham.py"
rm -f "$root/.build/hamc.tmp"

echo "已安装: $dest/hamc"
echo "已安装: $prefix/lib/ham.py"
"$dest/hamc" --version
case ":$PATH:" in
  *":$dest:"*) ;;
  *) echo "提示: $dest 不在 PATH 上，请把它加入 shell 配置。" ;;
esac

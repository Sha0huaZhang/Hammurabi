#!/bin/sh
# 编译并安装 hamc（Swift 参考渲染器）。
#   ./tools/install-swift.sh                    # 安装到 ~/.local/bin（本机架构）
#   PREFIX=/usr/local ./tools/install-swift.sh  # 换前缀
#   ALL_ARCHS=1 ./tools/install-swift.sh        # 额外编另一架构到 .build/（不安装）
#
# 部署目标必须显式写死：swiftc 默认把 minos 设成**当前系统**版本，
# 那样的二进制换台机器就起不来（曾出现 minos 27.2 的情况）。
set -eu

MIN_MACOS=12.0
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
prefix=${PREFIX:-$HOME/.local}
dest="$prefix/bin"
build="$root/.build"

# uname 给的是 arm64 / x86_64，正好是 swiftc 的 target 名
host_arch=$(uname -m)
[ "$host_arch" = "arm64" ] || [ "$host_arch" = "x86_64" ] || {
    echo "不支持的架构: $host_arch" >&2; exit 1
}

build_one() {
    arch=$1
    out="$build/hamc-$arch"
    MACOSX_DEPLOYMENT_TARGET=$MIN_MACOS swiftc -O \
        -target "$arch-apple-macosx$MIN_MACOS" \
        "$root/cli/swift/HamCore.swift" \
        "$root/cli/swift/main.swift" \
        -o "$out"
    # ad-hoc 签名：只是让签名有效，**不等于**通过 Gatekeeper（未公证）
    codesign --force --sign - "$out" 2>/dev/null || true
}

mkdir -p "$build"
build_one "$host_arch"

if [ "${ALL_ARCHS:-0}" = "1" ]; then
    other=$([ "$host_arch" = "arm64" ] && echo x86_64 || echo arm64)
    build_one "$other"
fi

mkdir -p "$dest" "$prefix/lib"
install -m 755 "$build/hamc-$host_arch" "$dest/hamc"
install -m 644 "$root/cli/python/ham.py" "$prefix/lib/ham.py"

echo "已安装: $dest/hamc  ($host_arch, macOS >= $MIN_MACOS)"
echo "已安装: $prefix/lib/ham.py"
"$dest/hamc" --version
case ":$PATH:" in
  *":$dest:"*) ;;
  *) echo "提示: $dest 不在 PATH 上，请把它加入 shell 配置。" ;;
esac

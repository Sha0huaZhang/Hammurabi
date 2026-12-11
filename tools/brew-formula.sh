#!/bin/sh
# 生成 Homebrew formula（CLI 版 hamc），写进 tap 仓库。
#
#   ./tools/brew-formula.sh --tag v0.2.0 --tap ~/Projects/homebrew-hammurabi
#   ./tools/brew-formula.sh --tag v0.2.0 --stdout        # 只看不写
#
# 为什么用 formula 而不是 cask：CLI 是"装到 Cellar、软链进 PATH"的东西，
# 那是 formula 的语义；cask 是"把 .app 拖进 /Applications"，只给 GUI 用。
# 同一个 tap 里两者可以共存，名字要分开（formula: hammurabi，cask 建议
# hammurabi-desktop），否则 `brew install hammurabi` 会有歧义。
#
# 这里只出 macOS 的 formula：Linux 的 hamc 是 PyInstaller 单文件，
# 走 release 附件直装更直接；Linuxbrew 真要支持时再加一段 on_linux。
set -eu

repo=Sha0huaZhang/Hammurabi
tap=""
tag=""
stdout=0

while [ $# -gt 0 ]; do
    case "$1" in
        --tag)    tag=$2; shift 2 ;;
        --tap)    tap=$2; shift 2 ;;
        --stdout) stdout=1; shift ;;
        -h|--help) sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) echo "未知参数：$1" >&2; exit 2 ;;
    esac
done

[ -n "$tag" ] || { echo "必须给 --tag（如 v0.2.0）" >&2; exit 2; }
[ -n "$tap" ] || [ "$stdout" = "1" ] || { echo "必须给 --tap <tap 检出目录>，或 --stdout" >&2; exit 2; }
version=${tag#v}

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# 拿 sha256：直接从 release 下这两个包。它们只有一两百 KB，但走 GitHub，
# 所以给足超时；下载失败就说清楚，别生成一个 sha256 是空的 formula。
for arch in arm64 amd64; do
    name="Hammurabi-macOS-$arch.tar.gz"
    gh release download "$tag" --repo "$repo" --pattern "$name" --dir "$work" >/dev/null 2>&1 || {
        echo "下载失败：${name}（tag=${tag}）" >&2
        echo "先确认这个 release 存在且有 ${name} 附件。" >&2
        exit 1
    }
done

sum_arm=$(shasum -a 256 "$work/Hammurabi-macOS-arm64.tar.gz" | cut -d' ' -f1)
sum_intel=$(shasum -a 256 "$work/Hammurabi-macOS-amd64.tar.gz" | cut -d' ' -f1)

base="https://github.com/$repo/releases/download/$tag"

formula=$(cat <<RUBY
# 由 tools/brew-formula.sh 生成，别手改——升版本时重跑一次即可。
class Hammurabi < Formula
  desc "Typesetting-grade plain text: .ham documents and the hamc renderer"
  homepage "https://github.com/$repo"
  version "$version"
  license "Apache-2.0"

  on_macos do
    on_arm do
      url "$base/Hammurabi-macOS-arm64.tar.gz"
      sha256 "$sum_arm"
    end
    on_intel do
      url "$base/Hammurabi-macOS-amd64.tar.gz"
      sha256 "$sum_intel"
    end
  end

  def install
    # 包内是 Hammurabi-macOS-<arch>/{bin/hamc,lib/ham.py}。
    # hamc 按 <exe>/../lib/ham.py 找 Python 库（.hl 脚本要用），
    # 所以 bin/ 与 lib/ 必须保持这个相对位置——Homebrew 的 bin 软链
    # 会被 hamc 的 resolvingSymlinksInPath 解析回真实路径，因此软链也对。
    #
    # 用 **/ 而不是 */：Homebrew 解包时会剥掉单一的顶层目录，
    # 于是 buildpath 里其实是 bin/hamc 而不是 Hammurabi-macOS-arm64/bin/hamc。
    # 两种都认，免得哪天 Homebrew 改回保留顶层目录就装不上。
    bin.install Dir["**/bin/hamc"].first => "hamc"
    lib.install Dir["**/lib/ham.py"].first
    prefix.install Dir["**/LICENSE"].first
    prefix.install Dir["**/README.txt"].first
  end

  test do
    assert_match "hamc #{version}", shell_output("#{bin}/hamc --version 2>&1")
    system "#{bin}/hamc", "--help"
  end
end
RUBY
)

if [ "$stdout" = "1" ]; then
    printf '%s\n' "$formula"
    exit 0
fi

mkdir -p "$tap/Formula"
printf '%s\n' "$formula" > "$tap/Formula/hammurabi.rb"
echo "已写入 $tap/Formula/hammurabi.rb（${tag}）"

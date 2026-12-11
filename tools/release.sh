#!/bin/sh
# 打发布包到 dist/。
#   ./tools/release.sh                 # 编译全架构 + 打包 + 冒烟测试
#   ./tools/release.sh --no-build      # 复用 build/ 里已有的二进制
#
# 产出（命名规则与 Sha0huaZhang/Columbula 一致：<项目>-<OS>-<架构>，不带版本号）：
#   Hammurabi-macOS-arm64.tar.gz    Swift 版，minos 12.0
#   Hammurabi-macOS-amd64.tar.gz    Swift 版，minos 12.0
#   Hammurabi-Source.tar.gz         源码 + 启动包装，需 python3；含 --serve/--edit
#   Hammurabi-Repo.zip              整仓快照，给 Windows 一键构建用（tools/run-on-windows.ps1
#                                   要 tools\build-exe.ps1，Source 包里没有）
#   Hammurabi.vsix                  VS Code 扩展
#   SHA256SUMS                      **只在本机用于核对，不上传**
#
# 为什么不把 SHA256SUMS 作为附件发：它和文件放在同一个仓库的同一次发布里，
# 篡改者能同时改两者，所以它证明不了任何来源问题。它能证明的是"下载没被截断
# 或改坏"（镜像、代理、加速站是常见来源），而这一条 GitHub 的 assets[].digest
# 已经免费提供。release 正文里放一张 文件名/体积/SHA256 表就够了——
# 见 .github/RELEASE-NOTES.md 第 4 条。
#
# 与 Columbula 的两处差别：我们的产物是**目录**（要带 lib/ 或 _internal/），
# 所以加了归档扩展名；纯 Python 包没有 OS/架构，用 -Python 作为例外分支。
#
# 包里刻意**保持仓库的相对布局**：`hamc.py` 认同级的 `hammc/`，
# launcher 认 `../../lib/ham.py`。改布局就得改代码，这里选择不动代码。
set -eu

MIN_MACOS=12.0
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
dist="$root/dist"
build="$root/build"

version=$(sed -n 's/^VERSION = "\(.*\)"$/\1/p' "$root/cli/python/hamc.py")
swift_version=$(sed -n 's/^let version = "\(.*\)"$/\1/p' "$root/cli/swift/main.swift")
[ -n "$version" ] || { echo "读不到 VERSION" >&2; exit 1; }
[ "$version" = "$swift_version" ] || {
    echo "版本号不一致: Python=$version Swift=$swift_version" >&2; exit 1
}
echo "版本 $version"

if [ "${1:-}" != "--no-build" ]; then
    ALL_ARCHS=1 "$here/install-swift.sh" >/dev/null
fi
for a in arm64 x86_64; do
    [ -x "$build/hamc-$a" ] || { echo "缺少 $build/hamc-$a" >&2; exit 1; }
done

rm -rf "$dist"
mkdir -p "$dist"
export COPYFILE_DISABLE=1

# 归档要干净：不带 macOS 的 ._ 资源叉 / .DS_Store。
# COPYFILE_DISABLE 对 bsdtar 生效，--exclude 两种 tar 都认（GNU tar 不认
# --no-mac-metadata，bsdtar 不认 --owner，所以只用交集）。
pack() {
    name=$1
    ( cd "$dist" && COPYFILE_DISABLE=1 tar --exclude='._*' --exclude='.DS_Store' \
        -czf "$name.tar.gz" "$name" )
    rm -rf "$dist/$name"
}

write_readme() {
    stage=$1
    variant=$2
    {
        echo "hamc $version — Hammurabi 的参考渲染器"
        echo
        case "$variant" in
        swift-*) echo "这是 Swift 版（${variant#swift-}），需要 macOS >= ${MIN_MACOS}。";;
        *)       echo "这是源码版，需要 python3（3.9 以上），全平台通用。";;
        esac
        echo
        echo "安装：把 bin/hamc 放进 PATH 上任意目录（例如 ~/.local/bin）。"
        echo
        echo "用法："
        echo "  hamc 文档.ham                渲染并在浏览器打开"
        echo "  hamc 文档.ham -o out.html    写到文件"
        echo "  hamc check 文档.ham...       只检查语法"
        echo "  hamc -h                      全部选项"
        echo
        case "$variant" in
        swift-*)
            echo "注意：本地预览服务器（--serve / --edit）只有 Python 版提供。"
            echo "      Swift 版用到时会明确报错，而不是当作未知选项。"
            ;;
        *)
            echo "  hamc 文档.ham --serve        起本地服务器，边改边看"
            echo "  hamc 文档.ham --serve --edit 还能在网页里改字，⌘S 存回"
            echo
            echo "入口是 bin/hamc（一个转调 cli/python/hamc.py 的 shell 包装），"
            echo "所以请连同 cli/ 与 docs/ 一起保留，不要只拷 bin/hamc。"
            ;;
        esac
        echo
        echo "许可证：Apache-2.0，见 LICENSE。"
    } > "$stage/README.txt"
}

# ---- Swift 包 ----
# 只放二进制与 ham.py：`.hl` 脚本要 exec Python，所以 ham.py 必须跟上。
stage_swift() {
    arch=$1
    plat=$2
    name="Hammurabi-$plat"
    stage="$dist/$name"
    mkdir -p "$stage/bin" "$stage/lib"
    install -m 755 "$build/hamc-$arch" "$stage/bin/hamc"
    install -m 644 "$root/cli/python/ham.py" "$stage/lib/ham.py"
    cp "$root/LICENSE" "$stage/"
    write_readme "$stage" "swift-$arch"
    pack "$name"
}
stage_swift arm64 macOS-arm64
stage_swift x86_64 macOS-amd64

# ---- Python 包 ----
# 全平台；--serve / --edit 只有这一版有。
pyname="Hammurabi-Source"
pystage="$dist/$pyname"
mkdir -p "$pystage/bin" "$pystage/cli/python/hammc" "$pystage/cli/python/tests" \
         "$pystage/docs" "$pystage/examples" "$pystage/App/Desktop/ui"
# bin/hamc 是 shell 包装：这样 hamc.py 找同级的 `hammc/`、launcher 找
# `cli/python/ham.py` 都按原样成立，源码一行不改。
cat > "$pystage/bin/hamc" <<'WRAP'
#!/bin/sh
# 发布包里的 POSIX 入口：真正的实现在 ../cli/python/hamc.py
exec python3 "$(dirname "$0")/../cli/python/hamc.py" "$@"
WRAP
chmod 755 "$pystage/bin/hamc"
# Windows 没有 sh，单独给一个 .cmd。优先用 py 启动器（多版本共存时更可靠），
# 没有就退回 python。
cat > "$pystage/bin/hamc.cmd" <<'WRAPCMD'
@echo off
rem 发布包里的 Windows 入口：真正的实现在 ..\cli\python\hamc.py
setlocal
set "HAMC_PY=python"
where py >nul 2>nul && set "HAMC_PY=py -3"
%HAMC_PY% "%~dp0..\cli\python\hamc.py" %*
WRAPCMD
for f in hamc.py ham.py; do
    install -m 644 "$root/cli/python/$f" "$pystage/cli/python/$f"
done
for f in "$root"/cli/python/hammc/*.py; do
    install -m 644 "$f" "$pystage/cli/python/hammc/"
done
# 测试随包发布：`hamc --test` 要在包内跑得起来
for f in "$root"/cli/python/tests/test_*.py; do
    install -m 644 "$f" "$pystage/cli/python/tests/"
done
install -m 644 "$root/docs/SPEC.md" "$pystage/docs/SPEC.md"
# 编辑器 UI 是 `--serve --edit` 的全部界面。保持仓库的相对位置
# （App/Desktop/ui 在包根下），serve.py 的候选路径才认得出它。
for f in "$root"/App/Desktop/ui/*; do
    [ -f "$f" ] && install -m 644 "$f" "$pystage/App/Desktop/ui/"
done
# .hl 也要带上：它是唯一一个可执行成员的示例，缺了等于格式的一半没示范
for f in "$root"/examples/*.ham "$root"/examples/*.hl; do
    install -m 644 "$f" "$pystage/examples/"
done
cp "$root/LICENSE" "$pystage/"
write_readme "$pystage" python-plain
pack "$pyname"

# ---- VS Code 扩展（可选：要有 npx）----
ext_version=$(sed -n 's/^  "version": "\(.*\)",$/\1/p' "$root/tools/vscode/package.json" | head -1)
[ "$ext_version" = "$version" ] || {
    echo "扩展版本 $ext_version 与 hamc $version 不一致" >&2; exit 1
}
if command -v npx >/dev/null 2>&1; then
    ( cd "$root/tools/vscode" && npx --yes @vscode/vsce package \
        --no-dependencies --allow-missing-repository >/dev/null )
    mv "$root/tools/vscode/hammurabi-$version.vsix" "$dist/Hammurabi.vsix"
    echo "已打包 .vsix"
else
    echo "跳过 .vsix：本机没有 npx" >&2
fi

# ---- 整仓快照（Windows 一键构建的输入）----
# 走 `git archive` 而不是 zip 工作区：只收已入库的文件，drafts/ dist/ build/
# 这些本地垃圾不会混进去。代价是干净度取决于 HEAD——工作区有改动时提个醒。
if [ -n "$(git -C "$root" status --porcelain)" ]; then
    echo "注意：工作区有未提交改动，Hammurabi-Repo.zip 取的是 HEAD 的内容" >&2
fi
git -C "$root" archive --format=zip --output="$dist/Hammurabi-Repo.zip" HEAD
echo "已打包 Hammurabi-Repo.zip"

# ---- 校验和（本地核对用；**不要**当附件传上去）----
# GUI 安装包不在这里构建（CI 出，见 .github/workflows/ci.yml），但把它们放进 dist/
# 也会一起算进去——重发版本时最容易漏的就是这几项。
# 这些数字的用处是：① 填 release 正文那张表；② 上传后再 `-c` 一遍确认没传坏。
(cd "$dist" && {
    files=$(ls ./*.tar.gz ./*.zip ./*.vsix ./*.AppImage ./*.deb ./*.exe 2>/dev/null || true)
    [ -n "$files" ] && shasum -a 256 $files > SHA256SUMS && cat SHA256SUMS
})

# ---- 冒烟测试：解包后真跑一遍 ----
echo
echo "=== 冒烟测试 ==="
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

for plat in macOS-arm64 macOS-amd64; do
    tar -xzf "$dist/Hammurabi-$plat.tar.gz" -C "$work"
    d="$work/Hammurabi-$plat"
    [ -x "$d/bin/hamc" ] || { echo "缺 bin/hamc: $plat" >&2; exit 1; }
    [ -f "$d/lib/ham.py" ] || { echo "缺 lib/ham.py: $plat" >&2; exit 1; }
    vtool -show-build "$d/bin/hamc" 2>/dev/null | grep -m1 minos | sed "s/^/  $plat /"
    # 只有本机架构的二进制能真的执行；另一架构靠上面验架构与部署目标
    if [ "$(uname -m)" = "$(echo "$plat" | sed 's/macOS-//; s/amd64/x86_64/')" ]; then
        "$d/bin/hamc" --version | sed "s/^/  $plat: /"
    fi
    echo "  $plat: bin/hamc + lib/ham.py 齐备"
done

tar -xzf "$dist/Hammurabi-Source.tar.gz" -C "$work"
pyroot="$work/Hammurabi-Source"
"$pyroot/bin/hamc" --version | sed 's/^/  Python: /'
# 自检失败必须让整个发布失败——否则"1 个测试文件失败"会被当成正常输出
if ! "$pyroot/bin/hamc" --test > "$work/selftest.log" 2>&1; then
    echo "Python 包自检失败：" >&2
    tail -20 "$work/selftest.log" >&2
    exit 1
fi
tail -1 "$work/selftest.log" | sed 's/^/  Python 自检: /'
"$pyroot/bin/hamc" "$pyroot/examples/news-psm-1902.zh.ham" --stdout \
    | grep -o '<h1>' | wc -l | sed 's/^/  Python 渲染 h1 数: /'
"$pyroot/bin/hamc" check "$pyroot"/examples/*.ham 2>&1 | tail -1 | sed 's/^/  Python 全示例检查: /'
[ -f "$pyroot/bin/hamc.cmd" ] || { echo "缺 bin/hamc.cmd（Windows 入口）" >&2; exit 1; }
# .hl 的复核：能执行、且 check 只编译不执行
"$pyroot/bin/hamc" "$pyroot/examples/launcher.hl" >/dev/null 2>&1 \
    || { echo "Python 包无法执行 examples/launcher.hl" >&2; exit 1; }
"$pyroot/bin/hamc" check "$pyroot/examples/launcher.hl" 2>&1 | tail -1 \
    | sed 's/^/  Python .hl 检查: /'

echo
echo "全部通过。产物在 dist/"
ls -lh "$dist"

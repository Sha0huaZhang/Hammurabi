#!/bin/sh
# 在 Linux（或 macOS）上把 hamc 打成可执行文件（PyInstaller，onedir）。
#
#   ./tools/build-exe.sh                      # → dist/hamc/hamc（onedir）
#   ONEFILE=1 NAME=Hammurabi ./tools/build-exe.sh   # → dist/Hammurabi（单文件）
#
# onedir 启动快；onefile 是单个文件、方便分发，但每次运行要先解包到临时目录。
# Release 里用 onefile（附件叫 Hammurabi-Linux-amd64，无扩展名）。
#
# 与 Windows 的 tools/build-exe.ps1 是同一套参数。
# 唯一的数据文件是编辑器 UI（App/Desktop/ui → 包内 ui/）：`hamc --serve --edit`
# 从磁盘读它，所以打进包时必须带上，否则 --edit 打开是"找不到 UI 目录"。
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
cd "$root"

python=${PYTHON:-python3}
"$python" -V

if [ "${SKIP_PIP:-0}" != "1" ]; then
    "$python" -m pip install --upgrade --quiet --disable-pip-version-check pyinstaller
fi

# ham.py 不是被 hamc 静态 import 的（launcher 运行时 exec 前奏），
# PyInstaller 的依赖分析看不见它，必须显式声明。
mode=--onedir
[ "${ONEFILE:-0}" = "1" ] && mode=--onefile

exec "$python" -m PyInstaller \
    --noconfirm --clean --console --name "${NAME:-hamc}" "$mode" \
    --workpath build/pyinstaller \
    --paths cli/python/hammc \
    --paths cli/python \
    --hidden-import ham \
    --add-data "App/Desktop/ui:ui" \
    cli/python/hamc.py

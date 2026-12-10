#!/bin/sh
# 在 Linux（或 macOS）上把 hamc 打成可执行文件（PyInstaller，onedir）。
#
#   ./tools/build-exe.sh            # → dist/hamc/hamc
#
# 产物是**目录**，分发时要整个 dist/hamc/ 一起打包，不能只拷可执行文件。
# 默认 onedir：编辑器每次输入停顿都会调一次 `hamc check`，onefile 的解包开销
# 会让诊断延迟翻倍。
#
# 与 Windows 的 tools/build-exe.ps1 是同一套参数，唯一差别是 `--add-data` 的
# 分隔符：POSIX 是 `:`，Windows 是 `;`。
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
cd "$root"

python=${PYTHON:-python3}
"$python" -V

"$python" -m pip install --upgrade --quiet --disable-pip-version-check pyinstaller

# ham.py 不是被 hamc 静态 import 的（launcher 运行时 exec 前奏），
# PyInstaller 的依赖分析看不见它，必须显式声明。
exec "$python" -m PyInstaller \
    --noconfirm --clean --console --name hamc --onedir \
    --paths docs/reference \
    --paths python \
    --hidden-import ham \
    --add-data "docs/reference/testdata:hammc/testdata" \
    python/hamc.py

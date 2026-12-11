<#
.SYNOPSIS
在 Windows 上把 hamc 打成可执行文件（PyInstaller）。

.DESCRIPTION
    powershell -ExecutionPolicy Bypass -File tools\build-exe.ps1
    powershell -ExecutionPolicy Bypass -File tools\build-exe.ps1 -OneFile

产物：
    默认（onedir）  dist\hamc\hamc.exe  —— 连同 _internal\ 整个目录分发，缺一不可
    -OneFile        dist\hamc.exe       —— 单文件，但每次启动都要解包到 %TEMP%

为什么默认 onedir：VS Code 扩展在你每次停顿打字时都会调一次 `hamc check`，
onefile 每次多 200–400 ms，诊断延迟直接翻倍。

冻结之后有两个路径假设会变（见 cli/python/hammc/apppaths.py）：
  · ham.py 靠 --hidden-import 进 bundle（.hl 的 `from ham import *` 要用）
  · `--test` 没有解释器可 fork，改跑内置冒烟检查
唯一的数据文件是编辑器 UI（App\Desktop\ui → 包内 ui\）：`hamc --serve --edit`
从磁盘读它，所以打进包时必须带上，否则 --edit 打开是"找不到 UI 目录"。
#>
param(
    [switch]$OneFile,
    # 产物名。Windows 侧用 Hammurabi（与 Release 附件 Hammurabi.exe 一致）
    [string]$Name = "hamc",
    [string]$Python = "python",
    # 一键脚本已经把 PyInstaller 离线装好了，这里不要再联网
    [switch]$SkipPipInstall
)

# 不要设成 Stop：PowerShell 5.1 会把**原生命令写往 stderr 的每一行**都当成
# 终止性错误，而 PyInstaller 的 INFO 日志正是走 stderr —— 于是构建在打印第一行
# 日志时就中断了。失败一律靠 $LASTEXITCODE 显式判断。
$ErrorActionPreference = 'Continue'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Step($msg) { Write-Host "`n== $msg" -ForegroundColor Cyan }
# 用 throw 而不是 exit：exit 会终止整个 PowerShell 进程，调用方（一键脚本）
# 后面的步骤和汇总就都不会跑了。
function Fail($msg) { Write-Host "`nFAIL: $msg" -ForegroundColor Red; throw $msg }

Step "环境"
& $Python -V
if ($LASTEXITCODE -ne 0) { Fail "找不到 Python（用 -Python 指定完整路径）" }

Step "安装 PyInstaller"
if ($SkipPipInstall) {
    Write-Host "跳过（--SkipPipInstall：由一键脚本离线安装）"
} else {
    & $Python -m pip install --upgrade --quiet pyinstaller
    if ($LASTEXITCODE -ne 0) { Fail "pip install pyinstaller 失败" }
}

$mode = if ($OneFile) { '--onefile' } else { '--onedir' }
$pyArgs = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--console', '--name', $Name, $mode,
    '--workpath', 'build\pyinstaller',
    '--paths', 'cli\python\hammc',
    '--paths', 'cli\python',
    # ham.py 不是被 hamc 静态 import 的（launcher 是运行时 exec 前奏），
    # PyInstaller 的依赖分析看不见它，必须显式声明。
    '--hidden-import', 'ham',
    # Windows 的 --add-data 用分号分隔：源;目标
    '--add-data', 'App\Desktop\ui;ui',
    'cli\python\hamc.py'
)

Step "构建（$mode）"
# 2>&1 把 stderr 并进可读输出，顺便避免 PS5.1 把它当错误记录
& $Python @pyArgs 2>&1 | ForEach-Object { Write-Host $_ }
if ($LASTEXITCODE -ne 0) { Fail "PyInstaller 失败（退出码 $LASTEXITCODE）" }

$exe = if ($OneFile) { "dist\$Name.exe" } else { "dist\$Name\$Name.exe" }
if (-not (Test-Path $exe)) { Fail "没有产出 $exe" }

Step "冒烟测试"
Write-Host "--- --version"
& $exe --version; if ($LASTEXITCODE -ne 0) { Fail "--version 非零退出" }

Write-Host "--- --test（冻结后是内置冒烟检查）"
& $exe --test; if ($LASTEXITCODE -ne 0) { Fail "--test 失败" }

Write-Host "--- 渲染 + 检查"
& $exe examples\news-psm-1902.zh.ham -o "$env:TEMP\ham-smoke.html"
if ($LASTEXITCODE -ne 0) { Fail "渲染示例失败" }
& $exe check (Get-ChildItem examples\*.ham | ForEach-Object { $_.FullName })
if ($LASTEXITCODE -ne 0) { Fail "check 示例失败" }

Write-Host "--- .hl（验证打包里 ham 库可用）"
$hl = Join-Path $env:TEMP 'hl-smoke.hl'
# BOM 由 PowerShell 5.1 的 -Encoding UTF8 写入；规范容忍开头一个 BOM（§3.2）
Set-Content -Path $hl -Value "%!HL 0.2`nfrom ham import *`nsay('hl ok')" -Encoding UTF8
& $exe $hl
if ($LASTEXITCODE -ne 0) { Fail ".hl 执行失败（很可能 --hidden-import ham 没生效）" }

Write-Host "--- --serve（起得来、能响应、能关掉）"
$p = Start-Process -FilePath $exe -ArgumentList 'examples\news-psm-1902.zh.ham', '--serve', '--port', '8712' -PassThru
Start-Sleep -Seconds 2
try {
    $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8712/__mtime' -UseBasicParsing -TimeoutSec 5
    if ($r.StatusCode -ne 200) { Fail "--serve 返回 $($r.StatusCode)" }
    Write-Host "  /__mtime -> $($r.Content)"
} catch {
    Fail "--serve 无响应：$_"
} finally {
    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
}

Step "完成"
# 不写成 `$size = if (...) { } else { 跨行 }`：那形式 PowerShell 认，
# 但语法分析器会歧义。拆成两句更稳，也更好读。
$size = (Get-ChildItem (Join-Path 'dist' $Name) -Recurse -File | Measure-Object Length -Sum).Sum
if ($OneFile) { $size = (Get-Item $exe).Length }
# `$size / 1MB` 直接写会让语法分析器歧义（数字后缀紧跟在运算符后），先赋个变量
$oneMB = 1MB
$mb = [Math]::Round($size / $oneMB, 1)
Write-Host "产物: $exe  ($mb MB)"
if (-not $OneFile) {
    Write-Host ("分发时要把整个 dist\{0}\ 目录打包（{0}.exe + _internal\），不能只拷 exe。" -f $Name)
}

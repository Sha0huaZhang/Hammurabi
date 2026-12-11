#Requires -Version 5.1
<#
一键在 Windows 上构建 hamc.exe。

设计前提：使用者只能双击，不能敲命令。因此：
  · 不联网（PyInstaller 的 wheel 在 win-kit\wheels\）
  · 不要管理员（Python 装到用户目录）
  · 不依赖 PATH（装完直接用绝对路径找 python.exe）
  · 日志写在本脚本同目录的 BUILD-LOG.txt，带回 Mac 即可
  · 任何一步失败都不立刻退出，跑完再给一张 PASS/FAIL 表

摆放：本脚本、RUN-ON-WINDOWS.cmd、win-kit\、一份源码 zip，四样在同一个目录
（就是那块盘根目录）。源码 zip 名字**不写死**：同目录里所有 Hammurabi-*.zip
取修改时间最新的一份，版本号从解出来的 hamc.py 里读。早年手工打的
hammurabi-0.1.0-src.zip 因为忽略大小写也能认出来。

win-kit\ 不进版本库（体积 + 只有这台机器要），内容与做法：

    win-kit\python-3.12.10-amd64.exe   python.org 的官方安装器
    win-kit\wheels\*                  PyInstaller 及其依赖的 wheel

wheels 在任一有网的机器上一条命令就能备齐（会按目标平台下载，不用 Windows）：

    pip download pyinstaller --dest win-kit/wheels \
        --platform win_amd64 --python-version 3.12 --only-binary=:all:

盘上要**同时**放 python-3.12.10 与 wheels，是因为目标机器可能连 Python 都没有，
也可能有 Python 但没网装 PyInstaller——两种情况都得能跑通。
#>
param([string]$KitPath)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'

# $PSScriptRoot 放进 param 默认值里并不可靠（绑定顺序），进脚本后再取。
if (-not $KitPath) { $KitPath = $PSScriptRoot }
if (-not $KitPath) { $KitPath = (Get-Location).Path }

$kit     = $KitPath
$setup   = Join-Path $kit 'win-kit\python-3.12.10-amd64.exe'
$wheels  = Join-Path $kit 'win-kit\wheels'
$repo    = Join-Path $env:USERPROFILE 'Hammurabi'
$log     = Join-Path $kit 'BUILD-LOG.txt'
$summary = Join-Path $kit 'SUMMARY.txt'

# 源码 zip 不写死文件名：release.sh 出的是 Hammurabi-Repo.zip，早年手工打的是
# hammurabi-0.1.0-src.zip。认名字前缀 + 取最新，改名/升版本都不用动脚本。
$zipFile = Get-ChildItem -Path $kit -Filter '*.zip' -File -ErrorAction SilentlyContinue |
           Where-Object { $_.Name -match '(?i)^hammurabi' } |
           Sort-Object LastWriteTime -Descending |
           Select-Object -First 1
$zip = if ($zipFile) { $zipFile.FullName } else { $null }

$results = New-Object System.Collections.ArrayList

function Note($name, $ok, $detail = '') {
    $tag = if ($ok) { 'PASS' } else { 'FAIL' }
    $color = if ($ok) { 'Green' } else { 'Red' }
    Write-Host ("  [{0}] {1}{2}" -f $tag, $name, $(if ($detail) { "  — $detail" } else { '' })) -ForegroundColor $color
    [void]$results.Add(("{0}  {1}{2}" -f $tag, $name, $(if ($detail) { "  — $detail" } else { '' })))
}

function Section($t) { Write-Host "`n===== $t =====" -ForegroundColor Cyan }

# 把子进程的输出（原始字节）落到文件，并报告大小与前若干字节。
# 用字节而不是字符串，是为了绕开代码页解码——中文乱码与否必须看原始字节。
function Capture-Bytes($label, $exe, $arguments) {
    $err = Join-Path $env:TEMP 'hamc-capture.err'
    $out = Join-Path $env:TEMP 'hamc-capture.out'
    $cmdLine = '"{0}" {1} > "{2}" 2> "{3}"' -f $exe, $arguments, $out, $err
    cmd /c $cmdLine 2>&1 | Out-Null
    $code = $LASTEXITCODE
    Write-Host ("  {0}: exit={1}" -f $label, $code)

    foreach ($f in @($err, $out)) {
        if (-not (Test-Path $f)) { continue }
        $b = [IO.File]::ReadAllBytes($f)
        Write-Host ("  {0} 有 {1} 字节" -f (Split-Path -Leaf $f), $b.Length)
        if ($b.Length -gt 0) {
            $n = [Math]::Min(120, $b.Length)
            $hex = ($b[0..($n - 1)] | ForEach-Object { $_.ToString('x2') }) -join ' '
            Write-Host ("    hex: " + $hex)
            $txt = [Text.Encoding]::UTF8.GetString($b)
            Write-Host ("    utf8: " + ($txt -split "`r?`n" | Where-Object { $_ } | Select-Object -First 3 | Out-String).Trim())
        }
    }
    return $code
}

# 判断"这个 exe 是不是真能用的 Python"。
# 只看文件存不存在会被 Windows 商店的「应用执行别名」骗过去：
# %LOCALAPPDATA%\Microsoft\WindowsApps\python.exe 是个占位符，文件在，
# 但机器上根本没装 Python——跑起来要么弹商店，要么静默失败。
function Test-PythonExe($exe) {
    if (-not $exe) { return $false }
    if (-not (Test-Path $exe)) { return $false }
    if ($exe -like '*\WindowsApps\*') {
        Write-Host "  跳过商店占位符: $exe"
        return $false
    }
    try { $out = (& $exe -V 2>&1 | Out-String) } catch { return $false }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "  跳过（-V 退出码 $LASTEXITCODE）: $exe"
        return $false
    }
    if ($out -notmatch 'Python 3\.') {
        Write-Host "  跳过（不像 Python 3）: $exe"
        return $false
    }
    return $true
}

function Find-Python {
    # 1) 官方安装器的默认落点（装完 PrependPath 之后也在这里）
    $cand = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:ProgramFiles   'Python312\python.exe'),
        (Join-Path $env:ProgramFiles   'Python313\python.exe')
    )
    foreach ($c in $cand) { if (Test-PythonExe $c) { return $c } }

    # 2) py 启动器能直接问出真实路径，比翻 PATH 可靠
    $py = Get-Command py -ErrorAction SilentlyContinue
    if ($py) {
        $real = (& $py.Source -3 -c "import sys; print(sys.executable)" 2>$null | Out-String).Trim()
        if ($LASTEXITCODE -eq 0 -and $real -and (Test-PythonExe $real)) { return $real }
    }

    # 3) 最后才看 PATH 上的 python，同样要过 Test-PythonExe（会挡掉占位符）
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd -and (Test-PythonExe $cmd.Source)) { return $cmd.Source }
    return $null
}

Start-Transcript -Path $log -Force | Out-Null

Section "环境"
Write-Host "PowerShell : $($PSVersionTable.PSVersion)"
Write-Host "OS         : $([Environment]::OSVersion.VersionString)"
Write-Host "64 位      : $([Environment]::Is64BitOperatingSystem)"
Write-Host "代码页     : $(chcp)"
Write-Host "包目录     : $kit"

Write-Host "源码包     : $(if ($zip) { Split-Path -Leaf $zip } else { '（没找到）' })"

if (-not (Test-Path $setup)) { Write-Host "`n!!! 找不到 $setup —— 脚本必须和 win-kit\ 在同一目录" -ForegroundColor Red }
if (-not $zip) { Write-Host "`n!!! 找不到源码 zip —— 需要一份 Hammurabi-*.zip（release.sh 的 Hammurabi-Repo.zip）放在同一目录" -ForegroundColor Red }

# ---------- 1. Python ----------
Section "1/5 Python"
$py = Find-Python
if ($py) {
    Write-Host "已有可用 Python: $py"
} elseif (Test-Path $setup) {
    Write-Host "没有可用 Python，开始静默安装（装到用户目录，不需要管理员）..."
    $inst = Start-Process -FilePath $setup -Wait -PassThru -ArgumentList '/passive', 'InstallAllUsers=0', 'PrependPath=1', 'Include_pip=1'
    Write-Host "  安装器退出码: $($inst.ExitCode)  （0 与 3010 都算成功；3010 = 需要重启）"
    # 装完可能还在落盘/被杀软扫描，给几秒窗口重试
    for ($i = 0; $i -lt 20 -and -not $py; $i++) {
        Start-Sleep -Seconds 2
        $py = Find-Python
    }
} else {
    Write-Host "!!! 没有安装器 $setup"
}
if (-not $py) {
    Note "Python 可用" $false "装完也没找到能跑的 python.exe"
} else {
    $v = (& $py -V 2>&1 | Out-String).Trim()
    Write-Host "  $v"
    Note "Python 可用" ($LASTEXITCODE -eq 0 -and $v -match 'Python 3\.') $v
}

# ---------- 2. 解压源码 ----------
Section "2/5 解压源码"
if (Test-Path $repo) { Remove-Item $repo -Recurse -Force -ErrorAction SilentlyContinue }
try {
    if (-not $zip) { throw "同目录里没有 Hammurabi-*.zip" }
    Expand-Archive -Path $zip -DestinationPath $repo -Force
    $hasTools = Test-Path (Join-Path $repo 'tools\build-exe.ps1')
    Note "解压到 $repo" $hasTools "$(Split-Path -Leaf $zip)"
} catch {
    Note "解压到 $repo" $false "$_"
}

# 版本号从解出来的源码里读，不在这里写死——否则升版本必忘改一处。
# 读不到不算失败（可能只是 zip 打错了），但要把话说清楚。
$verFile = Join-Path $repo 'cli\python\hamc.py'
$ver = ''
if (Test-Path $verFile) {
    # 不用 Select-String：Windows PowerShell 5.1 上没有它的 -Encoding 参数，
    # 而 hamc.py 是纯 ASCII 的头部行，Get-Content 默认编码足够。
    $line = Get-Content -Path $verFile -TotalCount 60 -ErrorAction SilentlyContinue |
            Where-Object { $_ -match '^VERSION = "(.+)"$' } |
            Select-Object -First 1
    if ($line -match '^VERSION = "(.+)"$') { $ver = $Matches[1] }
}
if ($ver) { Write-Host "  版本: $ver" } else { Write-Host "  版本: 读不到（$verFile）" -ForegroundColor Yellow }

# ---------- 3. 离线装 PyInstaller ----------
Section "3/5 离线安装 PyInstaller"
if ($py -and (Test-Path $wheels)) {
    & $py -m pip install --no-index --find-links $wheels pyinstaller 2>&1 | ForEach-Object { Write-Host "  $_" }
    Note "pip --no-index 安装" ($LASTEXITCODE -eq 0)
} else {
    Note "pip --no-index 安装" $false "缺 python 或 $wheels"
}

# ---------- 4. 构建 ----------
Section "4/5 构建 hamc.exe"
$hamc = Join-Path $repo 'dist\hamc\hamc.exe'
$buildScript = Join-Path $repo 'tools\build-exe.ps1'
if ((Test-Path $buildScript) -and $py) {
    # build-exe.ps1 失败时 throw（不是 exit），这里接住，好让汇总照常跑完
    try {
        & $buildScript -Python $py -SkipPipInstall 2>&1 | ForEach-Object { Write-Host "  $_" }
    } catch {
        Write-Host "  构建脚本中止: $_" -ForegroundColor Red
    }
    Note "构建产出 hamc.exe" (Test-Path $hamc)
} else {
    Note "构建产出 hamc.exe" $false "缺 $buildScript 或 python"
}

# ---------- 5. 只有 Windows 能验的三件事 ----------
Section "5/5 只有这台机器能验的三件事"

if (Test-Path $hamc) {
    $doc = Join-Path $repo 'examples\news-psm-1902.zh.ham'

    Write-Host "`n-- 5a 中文输出（默认代码页）" -ForegroundColor Yellow
    $rc = Capture-Bytes "渲染" $hamc ('"{0}" -o "{1}" --lang zh' -f $doc, (Join-Path $env:TEMP 'a-default.html'))
    Note "中文输出·默认代码页" ($rc -eq 0) "exit=$rc"
    $html = Join-Path $env:TEMP 'a-default.html'
    if (Test-Path $html) {
        $h = [IO.File]::ReadAllText($html, [Text.Encoding]::UTF8)
        Note "HTML 里中文完好" ($h -match '科学短讯')
    }

    Write-Host "`n-- 5b 中文输出（chcp 65001）" -ForegroundColor Yellow
    chcp 65001 | Out-Null
    $rc = Capture-Bytes "渲染" $hamc ('"{0}" -o "{1}" --lang zh' -f $doc, (Join-Path $env:TEMP 'a-utf8.html'))
    Note "中文输出·chcp 65001" ($rc -eq 0) "exit=$rc"

    Write-Host "`n-- 5c check 的路径形状" -ForegroundColor Yellow
    $rc = Capture-Bytes "check" $hamc ('check "{0}" --lang zh' -f $doc)
    Note "check 退出码为 0" ($rc -eq 0) "exit=$rc"

    Write-Host "`n-- 5d --help" -ForegroundColor Yellow
    & $hamc --help --lang zh 2>&1 | ForEach-Object { Write-Host "  $_" }
    Note "--help 可运行" ($LASTEXITCODE -eq 0)
} else {
    Note "三件事" $false "没有 hamc.exe，跳过"
}

# ---------- 自动拷产物到盘上 ----------
Section "把产物拷到盘上"
if (Test-Path $hamc) {
    $dest = Join-Path $kit 'hamc'
    if (Test-Path $dest) { Remove-Item $dest -Recurse -Force -ErrorAction SilentlyContinue }
    try {
        Copy-Item (Split-Path -Parent $hamc) $kit -Recurse -Force
        Note "产物已拷到 $dest" (Test-Path (Join-Path $dest 'hamc.exe'))
    } catch {
        Note "产物已拷到 $dest" $false "$_"
    }
} else {
    Note "产物已拷到盘上" $false "没有 hamc.exe"
}

# ---------- 汇总 ----------
Section "汇总"
$failed = @($results | Where-Object { $_ -like 'FAIL*' })
$results | ForEach-Object { Write-Host "  $_" }
Write-Host ""
if ($failed.Count -eq 0) {
    Write-Host "全部通过。" -ForegroundColor Green
} else {
    Write-Host ("{0} 项失败。" -f $failed.Count) -ForegroundColor Red
}
if (Test-Path $hamc) { Write-Host "产物: $hamc" }

$results -join "`r`n" | Out-File -FilePath $summary -Encoding utf8
Write-Host "`n日志: $log"
Write-Host "摘要: $summary"
Write-Host "`n把 BUILD-LOG.txt 和 SUMMARY.txt 一起带回 Mac 就行。" -ForegroundColor Cyan

Stop-Transcript | Out-Null

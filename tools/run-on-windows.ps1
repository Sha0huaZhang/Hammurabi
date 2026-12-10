#Requires -Version 5.1
<#
一键在 Windows 上构建 hamc.exe。

设计前提：使用者只能双击，不能敲命令。因此：
  · 不联网（PyInstaller 的 wheel 在 win-kit\wheels\）
  · 不要管理员（Python 装到用户目录）
  · 不依赖 PATH（装完直接用绝对路径找 python.exe）
  · 日志写在本脚本同目录的 BUILD-LOG.txt，带回 Mac 即可
  · 任何一步失败都不立刻退出，跑完再给一张 PASS/FAIL 表

它必须和 win-kit\ 以及 hammurabi-0.1.0-src.zip 在同一个目录里。
#>
param([string]$KitPath)

$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'

# $PSScriptRoot 放进 param 默认值里并不可靠（绑定顺序），进脚本后再取。
if (-not $KitPath) { $KitPath = $PSScriptRoot }
if (-not $KitPath) { $KitPath = (Get-Location).Path }

$kit     = $KitPath
$zip     = Join-Path $kit 'hammurabi-0.1.0-src.zip'
$setup   = Join-Path $kit 'win-kit\python-3.12.10-amd64.exe'
$wheels  = Join-Path $kit 'win-kit\wheels'
$repo    = Join-Path $env:USERPROFILE 'Hammurabi'
$log     = Join-Path $kit 'BUILD-LOG.txt'
$summary = Join-Path $kit 'SUMMARY.txt'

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

function Find-Python {
    $cand = @(
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
        (Join-Path $env:ProgramFiles   'Python312\python.exe')
    )
    foreach ($c in $cand) { if (Test-Path $c) { return $c } }
    foreach ($n in @('python', 'py')) {
        $c = Get-Command $n -ErrorAction SilentlyContinue
        if ($c) { return $c.Source }
    }
    return $null
}

Start-Transcript -Path $log -Force | Out-Null

Section "环境"
Write-Host "PowerShell : $($PSVersionTable.PSVersion)"
Write-Host "OS         : $([Environment]::OSVersion.VersionString)"
Write-Host "64 位      : $([Environment]::Is64BitOperatingSystem)"
Write-Host "代码页     : $(chcp)"
Write-Host "包目录     : $kit"

if (-not (Test-Path $setup)) { Write-Host "`n!!! 找不到 $setup —— 脚本必须和 win-kit\ 在同一目录" -ForegroundColor Red }

# ---------- 1. Python ----------
Section "1/5 Python"
$py = Find-Python
if ($py) {
    Write-Host "已有 Python: $py"
} elseif (Test-Path $setup) {
    Write-Host "未检测到 Python，开始静默安装（装到用户目录，不需要管理员）..."
    Start-Process -FilePath $setup -Wait -ArgumentList '/passive', 'InstallAllUsers=0', 'PrependPath=1', 'Include_pip=1'
    $py = Find-Python
}
if (-not $py) {
    Note "Python 可用" $false "装完也没找到 python.exe"
} else {
    $v = (& $py -V 2>&1 | Out-String).Trim()
    Write-Host "  $v"
    Note "Python 可用" ($LASTEXITCODE -eq 0) $v
}

# ---------- 2. 解压源码 ----------
Section "2/5 解压源码"
if (Test-Path $repo) { Remove-Item $repo -Recurse -Force -ErrorAction SilentlyContinue }
try {
    Expand-Archive -Path $zip -DestinationPath $repo -Force
    $hasTools = Test-Path (Join-Path $repo 'tools\build-exe.ps1')
    Note "解压到 $repo" $hasTools
} catch {
    Note "解压到 $repo" $false "$_"
}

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
    & $buildScript -Python $py -SkipPipInstall 2>&1 | ForEach-Object { Write-Host "  $_" }
    Note "构建产出 hamc.exe" (Test-Path $hamc)
} else {
    Note "构建产出 hamc.exe" $false "缺 $buildScript 或 python"
}

# ---------- 5. 只有 Windows 能验的三件事 ----------
Section "5/5 只有这台机器能验的三件事"

if (Test-Path $hamc) {
    $doc = Join-Path $repo 'examples\news-psm-1902.zh.ham'

    Write-Host "`n-- 5a 中文输出（默认代码页）" -ForegroundColor Yellow
    $rc = Capture-Bytes "渲染" $hamc ('"{0}" -o "{1}"' -f $doc, (Join-Path $env:TEMP 'a-default.html'))
    Note "中文输出·默认代码页" ($rc -eq 0) "exit=$rc"
    $html = Join-Path $env:TEMP 'a-default.html'
    if (Test-Path $html) {
        $h = [IO.File]::ReadAllText($html, [Text.Encoding]::UTF8)
        Note "HTML 里中文完好" ($h -match '科学短讯')
    }

    Write-Host "`n-- 5b 中文输出（chcp 65001）" -ForegroundColor Yellow
    chcp 65001 | Out-Null
    $rc = Capture-Bytes "渲染" $hamc ('"{0}" -o "{1}"' -f $doc, (Join-Path $env:TEMP 'a-utf8.html'))
    Note "中文输出·chcp 65001" ($rc -eq 0) "exit=$rc"

    Write-Host "`n-- 5c check 的路径形状" -ForegroundColor Yellow
    $rc = Capture-Bytes "check" $hamc ('check "{0}"' -f $doc)
    Note "check 退出码为 0" ($rc -eq 0) "exit=$rc"

    Write-Host "`n-- 5d --help" -ForegroundColor Yellow
    & $hamc --help 2>&1 | ForEach-Object { Write-Host "  $_" }
    Note "--help 可运行" ($LASTEXITCODE -eq 0)
} else {
    Note "三件事" $false "没有 hamc.exe，跳过"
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

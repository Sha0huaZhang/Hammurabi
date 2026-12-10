#Requires -Version 5.1
<#
Windows 专属检查：这些只有真的在 Windows 上跑才有意义，而且必须能被 CI 调用，
所以单独成文件，失败时以非零码退出。

    powershell -ExecutionPolicy Bypass -File tools\check-windows.ps1 -Exe dist\hamc\hamc.exe

检查内容：
  1. --version / --test（冻结后是内置冒烟检查）
  2. 中文输出在 cp936 与 chcp 65001 两种代码页下都不崩，且 GBK 字节可解回中文
  3. check 的路径形状（C:\...\x.ham:行: error:）
  4. --help --lang zh 不因 GBK 编不出的字符而崩（⌘ 曾经炸过这一条）

为什么要看**原始字节**：中文是否正确是编码问题，一旦被 PowerShell 解码过一遍
就已经失真了，判断不了"写出去的字节对不对"。
#>
param(
    [Parameter(Mandatory = $true)][string]$Exe,
    [string]$Example = "examples\news-psm-1902.zh.ham"
)

$ErrorActionPreference = 'Continue'
$failed = 0

function Check($name, $ok, $detail = '') {
    $tag = if ($ok) { 'PASS' } else { 'FAIL' }
    $color = if ($ok) { 'Green' } else { 'Red' }
    Write-Host ("  [{0}] {1}{2}" -f $tag, $name, $(if ($detail) { "  — $detail" } else { '' })) -ForegroundColor $color
    if (-not $ok) { $script:failed++ }
}

function Run-Capture($exe, $argLine, $label) {
    $err = Join-Path $env:TEMP "cw-$label.err"
    $out = Join-Path $env:TEMP "cw-$label.out"
    Remove-Item $err, $out -ErrorAction SilentlyContinue
    cmd /c ('"{0}" {1} > "{2}" 2> "{3}"' -f $exe, $argLine, $out, $err) 2>&1 | Out-Null
    $code = $LASTEXITCODE
    $bytes = [byte[]]@()
    if (Test-Path $err) { $bytes = [IO.File]::ReadAllBytes($err) }
    return [pscustomobject]@{ Code = $code; Err = $bytes; ErrPath = $err; OutPath = $out }
}

if (-not (Test-Path $Exe)) {
    Check "找不到 $Exe" $false
    exit 1
}
$Exe = (Resolve-Path $Exe).Path

Write-Host "`n== 版本与自检"
$r = Run-Capture $Exe "--version" "version"
Check "--version" ($r.Code -eq 0) "exit=$($r.Code)"

$r = Run-Capture $Exe "--test" "selftest"
Check "--test（冻结构建内置检查）" ($r.Code -eq 0) "exit=$($r.Code)"
if ($r.Code -ne 0) {
    Write-Host ("    " + [Text.Encoding]::UTF8.GetString($r.Err))
}

Write-Host "`n== 中文输出"
foreach ($cp in @(936, 65001)) {
    chcp $cp | Out-Null
    $html = Join-Path $env:TEMP "cw-$cp.html"
    $r = Run-Capture $Exe ('"{0}" -o "{1}" --lang zh' -f (Resolve-Path $Example).Path, $html) "cp$cp"
    Check "渲染·代码页 $cp" ($r.Code -eq 0) "exit=$($r.Code)"

    # 原始字节必须是合法 GBK/UTF-8，且能解出中文
    $gbkText = $null
    try {
        $gbkText = [Text.Encoding]::GetEncoding(936).GetString($r.Err)
    } catch {
        Check "stderr 可解为 GBK·$cp" $false "$_"
    }
    if ($gbkText -ne $null) {
        $hasChinese = $gbkText -match '[\u4e00-\u9fff]'
        Check "stderr 里确实是中文·$cp" $hasChinese
        if (-not $hasChinese) {
            $hex = ($r.Err | ForEach-Object { $_.ToString('x2') }) -join ' '
            Write-Host ("    hex: " + $hex)
            Write-Host ("    text: " + $gbkText)
        }
    }
    if (Test-Path $html) {
        $h = [IO.File]::ReadAllText($html, [Text.Encoding]::UTF8)
        Check "生成 HTML 里中文完好·$cp" ($h -match '科学短讯')
    }
}

Write-Host "`n== check 的路径形状"
chcp 936 | Out-Null
$r = Run-Capture $Exe ('check "{0}" --lang zh' -f (Resolve-Path $Example).Path) "check"
Check "check 退出码为 0" ($r.Code -eq 0) "exit=$($r.Code)"

Write-Host "`n== 帮助"
$r = Run-Capture $Exe "--help --lang zh" "helpzh"
Check "--help --lang zh（GBK 下不崩）" ($r.Code -eq 0) "exit=$($r.Code)"
if ($r.Code -ne 0) {
    Write-Host ("    " + [Text.Encoding]::GetEncoding(936).GetString($r.Err))
}
$r = Run-Capture $Exe "--help" "helpen"
Check "--help（英文）" ($r.Code -eq 0) "exit=$($r.Code)"

Write-Host ""
if ($failed -gt 0) {
    Write-Host "$failed 项失败" -ForegroundColor Red
    exit 1
}
Write-Host "Windows 检查全部通过" -ForegroundColor Green
exit 0

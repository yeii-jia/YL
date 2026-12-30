# EchoWay 一路同声 · Windows 一键启动
#
# 做什么：找到 Python 3.10–3.12（推荐 3.12）→ 首次自动创建 .venv 并安装 requirements.txt → 启动 app.py → 自动打开浏览器。
# 用法：
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -Port 8000 -NoBrowser
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -NoVenv      # 复用当前已装好依赖的 Python（最快）
#   powershell -ExecutionPolicy Bypass -File .\start.ps1 -Reinstall   # 强制重装依赖 / 重建环境
#
# 说明：首次模型下载（约 460MB）由 app.py 启动后自动完成；一键启动只负责 Python 环境与依赖。
param(
    [int]$Port = 8000,
    [switch]$NoVenv,
    [switch]$Reinstall,
    [switch]$NoBrowser
)

Set-Location -LiteralPath $PSScriptRoot

function Write-Step([string]$msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Fail([string]$msg) { Write-Host "× $msg" -ForegroundColor Red; exit 1 }

$req = Join-Path $PSScriptRoot 'requirements.txt'
$venvDir = Join-Path $PSScriptRoot '.venv'
$marker = Join-Path $venvDir '.echoway-deps'
$probe = 'import sys; raise SystemExit(0 if (3, 10) <= sys.version_info < (3, 13) else 1)'

function Resolve-Python {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if ($py) {
        & $py.Source -c $probe 2>$null
        if ($LASTEXITCODE -eq 0) { return $py.Source }
    }
    $launcher = Get-Command py -ErrorAction SilentlyContinue
    if ($launcher) {
        $exe = & $launcher.Source -3 -c 'import sys; print(sys.executable)' 2>$null
        if ($LASTEXITCODE -eq 0 -and $exe) {
            $exe = "$exe".Trim()
            & $exe -c $probe 2>$null
            if ($LASTEXITCODE -eq 0) { return $exe }
        }
    }
    return $null
}

if (-not (Test-Path -LiteralPath $req)) { Fail "未找到 requirements.txt，请在仓库根目录运行本脚本。" }

$basePy = Resolve-Python
if (-not $basePy) {
    Fail "未找到兼容的 Python。请安装 Python 3.10–3.12（推荐 3.12；3.13+ 当前缺少 rapidocr-onnxruntime 兼容 wheel）：https://www.python.org/downloads/ ，安装时勾选 Add python.exe to PATH，然后重新运行。"
}
$baseVersion = (& $basePy --version 2>&1 | Out-String).Trim()
Write-Step "Python：$basePy（$baseVersion）"

if ($NoVenv) {
    $runPy = $basePy
    Write-Step '跳过虚拟环境（-NoVenv），使用当前 Python'
    & $runPy -c 'import fastapi, uvicorn, faster_whisper, rapidocr_onnxruntime' 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Host '! 当前 Python 似乎缺少依赖；若启动失败，请去掉 -NoVenv 让脚本自动安装，或先执行：pip install -r requirements.txt' -ForegroundColor Yellow
    }
} else {
    if ($Reinstall -and (Test-Path -LiteralPath $venvDir)) {
        Write-Step '删除旧虚拟环境 .venv（-Reinstall）'
        Remove-Item -LiteralPath $venvDir -Recurse -Force -ErrorAction SilentlyContinue
    }
    $venvPy = Join-Path $venvDir 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $venvPy)) {
        Write-Step '创建虚拟环境 .venv（仅首次，约 10 秒）'
        & $basePy -m venv $venvDir
        if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $venvPy)) {
            Fail "创建虚拟环境失败。可手动执行：python -m venv .venv；若仍失败请检查 Python 安装是否完整。"
        }
    }
    $runPy = $venvPy
    $needInstall = $Reinstall -or -not (Test-Path -LiteralPath $marker)
    if (-not $needInstall) {
        $want = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash
        $have = "$(Get-Content -LiteralPath $marker -Raw -ErrorAction SilentlyContinue)".Trim()
        if ($want -ne $have) { $needInstall = $true }
    }
    if ($needInstall) {
        Write-Step '安装依赖（首次约 5–10 分钟，视网速；依赖未变化时以后会跳过）'
        $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
        & $runPy -m pip install -r $req
        if ($LASTEXITCODE -ne 0) {
            Fail "依赖安装失败。检查网络后重试；国内网络可换源：$runPy -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple"
        }
        $hash = (Get-FileHash -LiteralPath $req -Algorithm SHA256).Hash
        Set-Content -LiteralPath $marker -Value $hash -Encoding ASCII
        Write-Step '依赖安装完成'
    } else {
        Write-Step '依赖已安装（requirements.txt 未变化），跳过安装'
    }
}

$env:PORT = "$Port"
$url = "http://127.0.0.1:$Port"
Write-Step "启动 EchoWay：$url （Ctrl+C 停止）"
if (-not $NoBrowser) {
    Start-Job -ScriptBlock {
        param($u)
        for ($i = 0; $i -lt 160; $i++) {
            try {
                Invoke-WebRequest -UseBasicParsing -Uri "$u/api/health" -TimeoutSec 2 | Out-Null
                Start-Process $u
                break
            } catch { Start-Sleep -Milliseconds 750 }
        }
    } -ArgumentList $url | Out-Null
}
# 把 Python 的 stdout/stderr 逐行转成宿主输出：Windows PowerShell 5.1 下避免把 INFO 日志显示成
# "powershell : ..." 报错样式，同时保留 Ctrl+C 结束行为。
& $runPy app.py 2>&1 | ForEach-Object { Write-Host $_ }
exit $LASTEXITCODE

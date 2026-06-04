# 工作经验积累 Agent — Windows 一键启动
# 若 PowerShell 报「禁止运行脚本」，请双击 start.bat，或在终端执行：
#   powershell -ExecutionPolicy Bypass -File .\start.ps1
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root "backend"
$VenvPy = Join-Path $Backend ".venv\Scripts\python.exe"

Set-Location $Backend

if (-not (Test-Path $VenvPy)) {
    Write-Host "创建虚拟环境并安装依赖…"
    python -m venv .venv
    & .\.venv\Scripts\pip.exe install -r requirements.txt
}

Write-Host ""
Write-Host "启动后浏览器打开: http://127.0.0.1:8000/"
Write-Host "首次使用请到「模型配置」填写您自己的 API Key（费用自理）"
Write-Host ""

& $VenvPy -m uvicorn app.main:app --host 127.0.0.1 --port 8000

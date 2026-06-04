@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
  echo [1/2] 创建虚拟环境并安装依赖...
  python -m venv .venv
  if errorlevel 1 (
    echo 错误：未找到 python，请先安装 Python 3.10+
    pause
    exit /b 1
  )
  .venv\Scripts\pip.exe install -r requirements.txt
)

echo.
echo ========================================
echo   工作经验积累 Agent
echo   浏览器打开: http://127.0.0.1:8000/
echo   首次使用请到「模型配置」填写 API Key
echo ========================================
echo.

.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
pause

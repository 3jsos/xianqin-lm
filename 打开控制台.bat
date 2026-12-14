@echo off
chcp 936 >nul
setlocal
cd /d "%~dp0"

set URL=http://127.0.0.1:8770/console
set HEALTH=http://127.0.0.1:8770/api/health

powershell -NoProfile -Command "if (Test-NetConnection -ComputerName 127.0.0.1 -Port 8770 -InformationLevel Quiet -WarningAction SilentlyContinue) { exit 0 } else { exit 1 }"
if not errorlevel 1 goto open

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 (
  echo [x] 未找到 Python 3.10+，请先安装 Python 并勾选 Add to PATH。
  pause
  exit /b 1
)

python bootstrap.py
if errorlevel 1 (
  echo [x] 环境准备失败，请查看上面的提示。
  pause
  exit /b 1
)

echo 服务未运行，正在启动……
start "" /b wscript //nologo "启动静默.vbs"

powershell -NoProfile -Command "$u='%HEALTH%'; for($i=0;$i -lt 90;$i++){ try { $r=Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -eq 200){ exit 0 } } catch {}; Start-Sleep -Seconds 2 }; exit 1"
if errorlevel 1 (
  echo [x] 启动超时，请查看 reports\web_console_restart.err
  pause
  exit /b 1
)

:open
if /i "%~1"=="--no-open" exit /b 0
start "" "%URL%"
exit /b 0

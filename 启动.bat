@echo off
chcp 936 >nul
cd /d "%~dp0"

echo.
echo   合乎周礼 · 先秦两汉
echo   ------------------------------------
echo.

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto NOPY

python bootstrap.py
if errorlevel 1 goto FAIL

echo [i] 正在启动，浏览器会自动打开 http://127.0.0.1:8770
echo     首次加载模型约需 30-60 秒。
echo.
start "" /b wscript //nologo "启动静默.vbs"
powershell -NoProfile -Command "$u='http://127.0.0.1:8770/api/health'; for($i=0;$i -lt 60;$i++){ try { $r=Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -eq 200){ exit 0 } } catch {}; Start-Sleep -Seconds 2 }; exit 1"
start "" "http://127.0.0.1:8770"
goto END

:NOPY
echo [x] 未找到 Python 3.10+，请先安装 Python 并勾选 Add to PATH。
goto FAIL

:FAIL
echo.
pause
exit /b 1

:END
echo.
echo 服务已启动。控制台：http://127.0.0.1:8770/console
timeout /t 3 >nul
exit /b 0

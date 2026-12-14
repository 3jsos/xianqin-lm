@echo off
chcp 936 >nul
setlocal
set TOKEN=%~1
if "%TOKEN%"=="" set TOKEN=zhouli
cd /d "%~dp0"
echo.
echo   合乎周礼 · 共享模式
echo   令牌：%TOKEN%
echo   本机访问：http://127.0.0.1:8770/?token=%TOKEN%
echo   局域网：用 ipconfig 查 IPv4，再把地址换成 http://你的IP:8770/?token=%TOKEN%
echo   停止：Ctrl+C
echo.

python bootstrap.py
if errorlevel 1 goto FAIL

python serve\web_server.py --host 0.0.0.0 --port 8770 --token %TOKEN% --open
goto END

:FAIL
echo [x] 环境准备失败。
pause
exit /b 1

:END
pause

@echo off
chcp 936 >nul
cd /d "%~dp0"

echo.
echo   合乎周礼 · 先秦两汉
echo   ------------------------------------
echo.

python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if errorlevel 1 goto NOPY

python -c "import torch, transformers, peft" >nul 2>nul
if errorlevel 1 goto INSTALL
goto CHECK

:INSTALL
echo [i] 首次运行，正在安装依赖，约 4.6 GB，请耐心等待……
python -m pip install -r requirements.txt
if errorlevel 1 goto PIPFAIL
goto CHECK

:CHECK
if not exist "out\wenyan-sft\adapter\adapter_model.safetensors" goto NOADAPTER
if not exist "data\models\Qwen3.5-2B\config.json" goto NOMODEL
goto RUN

:NOMODEL
echo [i] 未找到基座模型，正在下载 Qwen3.5-2B，约 4.6 GB……
python src\download_model.py Qwen/Qwen3.5-2B data/models/Qwen3.5-2B
if errorlevel 1 goto DOWNFAIL
goto RUN

:RUN
echo [i] 正在启动，浏览器会自动打开 http://127.0.0.1:8770
echo     首次加载模型约需 30-60 秒；关闭本窗口即停止服务。
echo.
start "" /b wscript //nologo "启动静默.vbs"
powershell -NoProfile -Command "$u='http://127.0.0.1:8770/api/health'; for($i=0;$i -lt 60;$i++){ try { $r=Invoke-WebRequest $u -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -eq 200){ exit 0 } } catch {}; Start-Sleep -Seconds 2 }; exit 1"
start "" "http://127.0.0.1:8770"
goto END

:NOPY
echo [x] 未找到 Python 3.10+，请先安装 Python 并勾选 Add to PATH。
goto FAIL

:PIPFAIL
echo [x] 依赖安装失败，请检查网络后重试。
goto FAIL

:NOADAPTER
echo [x] 未找到模型适配器 out\wenyan-sft\adapter
echo     请先按 README 训练，或把已训练好的 adapter 放回该目录。
goto FAIL

:DOWNFAIL
echo [x] 基座模型下载失败，请检查网络后重试。
goto FAIL

:FAIL
echo.
pause
exit /b 1

:END
echo.
echo 服务已停止。
pause

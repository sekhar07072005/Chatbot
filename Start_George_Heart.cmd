@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
if not exist "tools\environment.cmd" goto wrongfolder
if not exist "hybrid15\routing.py" goto wrongfolder
if not exist "backend\run_live.py" goto wrongfolder
if not exist "backend\kokoro_live.py" goto wrongfolder
if not exist "models\kokoro_aitam\speech.onnx" goto wrongfolder
call tools\environment.cmd
if not defined AITAM_PY (
    echo No working AITAM Python environment found. Check your Hybrid installation.
    goto failed
)
"%AITAM_PY%" -B backend\kokoro_live.py %*
if errorlevel 1 goto failed
exit /b 0
:wrongfolder
echo Extract the complete voice ZIP inside your AITAM folder beside Start_Hybrid.cmd.
echo Check that backend\run_live.py and your Hybrid v15 installation are present.
:failed
echo Your existing chatbot launchers are unchanged.
pause
exit /b 1

@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0" || exit /b 1
call tools\environment.cmd
if not defined AITAM_PY (
    echo No Python environment found. Run Setup.cmd from the project folder.
    goto failed
)
echo Using "%AITAM_PY%"
"%AITAM_PY%" -B tests\check_local.py
if errorlevel 1 goto failed
pause
exit /b 0
:failed
echo Review the message above.
pause
exit /b 1

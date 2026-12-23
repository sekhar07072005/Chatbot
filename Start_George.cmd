@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "Start_George_Heart.cmd" (
    echo Place this launcher beside Start_George_Heart.cmd in the AITAM folder.
    echo Extract the George and Heart voice pack there first.
    pause
    exit /b 1
)
call "Start_George_Heart.cmd" --george %*
exit /b %errorlevel%

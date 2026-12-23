@echo off
setlocal
cd /d "%~dp0" || exit /b 1
call tools\environment.cmd
if defined AITAM_PY (
    echo Ready to start using "%AITAM_PY%".
    pause
    exit /b 0
)
echo No usable environment was detected. This optional repair needs Python 3.13 and pip access.
if not exist ".venv\Scripts\python.exe" (
    py -3.13 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Setup finished.
pause
exit /b 0
:failed
echo Setup did not finish. Check Python and the messages above.
pause
exit /b 1

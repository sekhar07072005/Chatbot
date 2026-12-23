@echo off
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
set "AITAM_PY="
for %%P in (".venv\Scripts\python.exe" "runtime\.venv\Scripts\python.exe" "D:\AITAM_Restored\.venv\Scripts\python.exe" "D:\AITAM_Chatbot\.venv\Scripts\python.exe" "D:\AITAM COLLEGE CHATBOT\AITAM_College_Chatbot_Direct_V3\College chatbot\backend\voice_assistant\.venv\Scripts\python.exe") do (
    if not defined AITAM_PY if exist "%%~fP" (
        "%%~fP" -B -c "import docx,openpyxl,fastapi,uvicorn" >nul 2>&1
        if not errorlevel 1 set "AITAM_PY=%%~fP"
    )
)
exit /b 0

@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
    echo [ERROR] Сначала запустите setup.bat
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
python ulds.py gui
@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\activate.bat (
    echo [ERROR] Сначала запустите setup.bat
    pause
    exit /b 1
)
call .venv\Scripts\activate.bat
if "%PORT%"=="" set PORT=5000
echo Откройте http://localhost:%PORT%
python web_server.py
pause
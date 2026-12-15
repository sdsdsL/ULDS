@echo off
setlocal
cd /d "%~dp0"

echo === ULDS setup (Windows) ===

REM 1. Проверка Python
where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python не найден в PATH. Установите Python 3.8+ и добавьте в PATH.
    echo         https://www.python.org/downloads/
    pause
    exit /b 1
)
python --version

REM 2. Виртуальное окружение
if not exist .venv (
    echo Создаю .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Не удалось создать venv. Проверьте права на папку.
        pause
        exit /b 1
    )
)

REM 3. Активация и установка зависимостей
call .venv\Scripts\activate.bat
echo Обновляю pip...
python -m pip install --upgrade pip
echo Устанавливаю зависимости...
python -m pip install pillow numpy reedsolo pdf2image reportlab flask
if errorlevel 1 (
    echo [ERROR] pip install завершился с ошибкой.
    pause
    exit /b 1
)

REM 4. Проверка poppler (нужен только для декодирования PDF)
where pdftoppm >nul 2>nul
if errorlevel 1 (
    echo [WARN] poppler не найден в PATH.
    echo        Декодирование PDF работать не будет. Скачать:
    echo        https://github.com/oschwartz10612/poppler-windows/releases
    echo        Распаковать и добавить папку bin в PATH.
) else (
    echo poppler: OK
)

REM 5. Проверка импортов
echo Проверка модулей...
python -c "import ulds, ulds_gui, ulds_glass, web_server; print('OK', ulds.VERSION)"
if errorlevel 1 (
    echo [ERROR] Импорт модулей не удался. Проверьте, что все 5 файлов лежат рядом.
    pause
    exit /b 1
)

REM 6. Быстрый selftest
echo Запускаю selftest...
python ulds.py selftest --size 4096

echo.
echo === Готово ===
echo Запуск GUI:   run_gui.bat
echo Запуск веба:  run_web.bat
pause
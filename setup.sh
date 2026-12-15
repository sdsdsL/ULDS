#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

echo "=== ULDS setup (Linux) ==="

# 1. Python
if ! command -v python3 >/dev/null 2>&1; then
    echo "[ERROR] python3 не найден. Установите: sudo apt install python3 python3-venv python3-pip"
    exit 1
fi
python3 --version

# 2. venv
if [ ! -d .venv ]; then
    echo "Создаю .venv..."
    if ! python3 -m venv .venv; then
        echo "[ERROR] python3-venv не установлен. Выполните: sudo apt install python3-venv"
        exit 1
    fi
fi
source .venv/bin/activate

# 3. Зависимости
echo "Обновляю pip..."
python -m pip install --upgrade pip >/dev/null
echo "Устанавливаю зависимости..."
python -m pip install pillow numpy reedsolo pdf2image reportlab flask

# 4. poppler (только для PDF декодирования)
if ! command -v pdftoppm >/dev/null 2>&1; then
    echo "[WARN] poppler не найден. Декодирование PDF работать не будет."
    echo "       Установка:"
    echo "       Debian/Ubuntu: sudo apt install poppler-utils"
    echo "       Fedora:        sudo dnf install poppler-utils"
    echo "       Arch:          sudo pacman -S poppler"
else
    echo "poppler: OK"
fi

# 5. Импорты + selftest
echo "Проверка модулей..."
python -c "import ulds, ulds_gui, ulds_glass, web_server; print('OK', ulds.VERSION)"
echo "Запускаю selftest..."
python ulds.py selftest --size 4096

echo
echo "=== Готово ==="
echo "Запуск GUI:  ./run_gui.sh"
echo "Запуск веба: ./run_web.sh"
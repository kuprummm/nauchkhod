#!/bin/bash
# Запуск «Научхода» на macOS/Linux: двойной щелчок (macOS) или ./start.command
cd "$(dirname "$0")"
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python не найден. Установите его с https://www.python.org/downloads/ и запустите снова."
  open "https://www.python.org/downloads/" 2>/dev/null || xdg-open "https://www.python.org/downloads/" 2>/dev/null
  read -p "Нажмите Enter, чтобы закрыть"; exit 1
fi
echo "Устанавливаю Flask..."
python3 -m pip install -q --disable-pip-version-check -r requirements.txt || python3 -m pip install -q --user -r requirements.txt
echo "Сайт откроется в браузере: http://127.0.0.1:5000  (остановить: Ctrl+C)"
(sleep 3; open "http://127.0.0.1:5000" 2>/dev/null || xdg-open "http://127.0.0.1:5000" 2>/dev/null) &
python3 app.py

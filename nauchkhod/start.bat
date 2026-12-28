@echo off
chcp 65001 >nul
title Научход
cd /d "%~dp0"

rem --- ищем Python ---
set PY=
py --version >nul 2>nul && set PY=py
if not defined PY python --version >nul 2>nul && set PY=python
if not defined PY (
  echo.
  echo  Python не найден.
  echo  Сейчас откроется сайт python.org. Скачайте и установите Python,
  echo  при установке ОБЯЗАТЕЛЬНО отметьте галочку "Add Python to PATH".
  echo  Потом снова запустите start.bat.
  echo.
  start "" https://www.python.org/downloads/
  pause
  exit /b
)

echo  Устанавливаю Flask (только при первом запуске это займёт время)...
%PY% -m pip install -q --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo  Не удалось установить Flask. Проверьте интернет и попробуйте ещё раз.
  pause
  exit /b
)

echo.
echo  Сайт откроется в браузере: http://127.0.0.1:5000
echo  Не закрывайте это окно, пока пользуетесь сайтом. Остановить: Ctrl+C
echo.
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:5000"
%PY% app.py
pause

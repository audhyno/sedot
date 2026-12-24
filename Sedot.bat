@echo off
title Sedot
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if exist "%PY%" goto pasang
echo Menyiapkan Sedot untuk pertama kali. Tunggu beberapa menit.
py -3 -m venv .venv 2>nul || python -m venv .venv
if not exist "%PY%" (
  echo Python belum terpasang. Pasang dulu dari https://www.python.org/downloads/ lalu buka file ini lagi.
  pause
  exit /b 1
)
:pasang
echo Memeriksa pembaruan...
"%PY%" -m pip install -q --disable-pip-version-check -U -r requirements.txt uvicorn
if errorlevel 1 echo Pembaruan gagal. Sedot tetap dicoba dengan versi yang sudah ada.
echo.
echo Sedot berjalan di http://127.0.0.1:8000
echo Tutup jendela ini untuk berhenti.
start "" cmd /c "timeout /t 4 >nul & start http://127.0.0.1:8000"
"%PY%" -m uvicorn app:app --port 8000 --log-level warning
pause

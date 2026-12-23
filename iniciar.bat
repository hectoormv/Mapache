@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Preparando Mapache, solo la primera vez...
  py -3 -m venv .venv 2>nul || python -m venv .venv
  if not exist .venv\Scripts\python.exe (
    echo No encuentro Python. Instalalo desde https://www.python.org/downloads/
    pause
    exit /b 1
  )
)
.venv\Scripts\python -m pip install -q -r requirements.txt || (
  echo No se han podido instalar las dependencias.
  pause
  exit /b 1
)
start "" .venv\Scripts\pythonw.exe mapache.py

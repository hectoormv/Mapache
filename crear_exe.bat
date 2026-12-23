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
.venv\Scripts\python -m pip install -q -r requirements.txt pyinstaller || (
  echo No se han podido instalar las dependencias.
  pause
  exit /b 1
)
.venv\Scripts\python -m PyInstaller --noconfirm --clean --windowed --name Mapache --icon mapache.ico --add-data "mapache.ico;." --add-data "marca.png;." --add-data "marca_clara.png;." mapache.py || (
  echo No se ha podido crear el programa.
  pause
  exit /b 1
)
echo.
echo Listo: dist\Mapache\Mapache.exe
echo Copia la carpeta dist\Mapache entera donde quieras tenerla.
pause

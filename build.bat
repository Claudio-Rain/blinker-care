@echo off
REM Crea dist\BlinkerCare.exe (un solo archivo, sin consola)
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller
python make_icon.py
python -m PyInstaller --noconfirm --onefile --windowed --name BlinkerCare ^
    --icon assets\icon.ico --hidden-import pystray._win32 blinker_care.py
echo.
echo Listo: dist\BlinkerCare.exe

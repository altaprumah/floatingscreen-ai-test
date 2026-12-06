@echo off
chcp 65001 >nul
title Build FloatingAI.exe
cd /d "%~dp0"

echo.
echo [1/4] Menginstal dependensi...
python -m pip install --upgrade pip
python -m pip install --upgrade -r requirements.txt pyinstaller
if errorlevel 1 goto :err

echo.
echo [2/4] Membuat ikon...
python floating_ai.py --make-icon
if errorlevel 1 goto :err

echo.
echo [3/4] Membangun FloatingAI.exe (bisa 1-3 menit)...
python -m PyInstaller --noconfirm --clean --onefile --noconsole --name FloatingAI ^
  --icon icon.ico ^
  --add-data "CHANGELOG.md;." ^
  --collect-all tkinterdnd2 ^
  --collect-data docx ^
  --collect-data pptx ^
  --collect-data reportlab ^
  --collect-all pypdfium2 ^
  --collect-all pypdfium2_raw ^
  --hidden-import pystray._win32 ^
  --hidden-import pynput.keyboard._win32 ^
  --hidden-import pynput.mouse._win32 ^
  floating_ai.py
if errorlevel 1 goto :err

echo.
echo [4/4] Selesai!
echo File hasil: %~dp0dist\FloatingAI.exe
echo Klik dua kali file tersebut untuk menjalankan (tanpa terminal).
echo.
if not defined CI pause
exit /b 0

:err
echo.
echo Build GAGAL. Baca pesan error di atas, lalu coba lagi.
echo Jika error terkait versi Python 3.14, coba: python -m pip install --upgrade pyinstaller
echo atau gunakan Python 3.12 / 3.13.
echo.
if not defined CI pause
exit /b 1

@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" goto :setup
".venv\Scripts\python.exe" -I -c "import flask, flask_login, flask_wtf, openpyxl" >nul 2>&1
if errorlevel 1 goto :setup
echo Buka http://127.0.0.1:5000 di browser setelah server berjalan.
echo Tekan Ctrl+C pada jendela ini untuk menghentikan server.
".venv\Scripts\python.exe" app.py
set "RESULT=%ERRORLEVEL%"
pause
exit /b %RESULT%

:setup
echo Lingkungan Python tidak bisa dipakai atau dependensi belum lengkap.
echo Jalankan setup_windows.bat terlebih dahulu.
pause
exit /b 1

@echo off
setlocal
cd /d "%~dp0"
echo ==========================================
echo  SIPINANG - Persiapan lingkungan Windows
echo ==========================================
set "CHECK_VERSION=import sys; sys.exit(sys.version_info < (3, 12))"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -I -c "%CHECK_VERSION%" >nul 2>&1
  if not errorlevel 1 goto :install
)

set "PYTHON=py -3"
py -3 -I -c "%CHECK_VERSION%" >nul 2>&1
if errorlevel 1 (
  set "PYTHON=python"
  python -I -c "%CHECK_VERSION%" >nul 2>&1
)
if errorlevel 1 (
  echo Instal Python 3.12 atau yang lebih baru dan centang Add Python to PATH.
  pause
  exit /b 1
)

set "BACKUP=.venv-lama-%RANDOM%"
if exist ".venv" (
  echo Menyimpan .venv yang tidak bisa dipakai sebagai %BACKUP%...
  ren ".venv" "%BACKUP%"
  if errorlevel 1 goto :error
)
echo Membuat virtual environment...
%PYTHON% -m venv .venv
if errorlevel 1 goto :error

:install
".venv\Scripts\python.exe" --version
echo Menginstal dependensi SIPINANG...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto :error
echo.
echo Persiapan selesai. Jalankan run_sipinang.bat untuk membuka aplikasi.
pause
exit /b 0
:error
echo.
echo Terjadi kesalahan. Periksa koneksi internet dan pesan di atas.
pause
exit /b 1

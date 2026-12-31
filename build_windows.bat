@echo off
setlocal
cd /d "%~dp0"
title NetDiag Windows Build

echo ============================================
echo  NetDiag Windows EXE Build Script
echo ============================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found.
  echo Install Python 3.9+ and make sure "Add Python to PATH" is checked.
  goto :fail
)

python -m pip --version >nul 2>nul
if errorlevel 1 (
  echo [ERROR] pip is not available.
  goto :fail
)

echo [1/4] Installing / upgrading dependencies...
python -m pip install --upgrade pyinstaller PyQt5
if errorlevel 1 goto :fail

echo [2/4] Cleaning previous build...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist NetDiag.spec del /f /q NetDiag.spec

echo [3/4] Building native GUI exe (Qt, no browser, no console)...
python -m PyInstaller --noconfirm --clean --onefile --noconsole --name NetDiag --icon app.ico --version-file version.txt --add-data "app.ico;." --add-data "check.png;." --add-data "VERSION;." --hidden-import selectors native_app.py
if errorlevel 1 goto :fail

echo [4/4] Verifying output...
if not exist "dist\NetDiag.exe" (
  echo [ERROR] dist\NetDiag.exe was not created.
  goto :fail
)

echo.
echo ============================================
echo  Build finished: dist\NetDiag.exe
echo  Pure native Qt GUI - no browser, no WebView2.
echo  Works on older Windows 10.
echo ============================================
goto :end

:fail
echo.
echo [BUILD FAILED] Please check the messages above.
:end
pause
endlocal

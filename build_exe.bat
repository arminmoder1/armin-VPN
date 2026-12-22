@echo off
setlocal
cd /d "%~dp0"

echo [1/4] Checking Python and installing build dependencies...
where python >nul 2>nul
if %errorlevel% neq 0 (
    echo [ERROR] Python not found in PATH. Install Python 3.10+ first.
    pause
    exit /b 1
)

python -m pip install --upgrade pip pyinstaller pywebview pystray pillow
if %errorlevel% neq 0 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

echo [2/4] Checking for sing-box.exe (for Full TUN mode)...
set "ADD_SINGBOX="
if exist "sing-box.exe" (
    echo Found sing-box.exe - bundling into EXE.
    set ADD_SINGBOX=--add-binary "sing-box.exe;."
) else (
    echo [INFO] sing-box.exe not found. Run download_singbox.bat first if you want Full TUN bundled inside the EXE.
)

echo [3/4] Building single-file Windows EXE...
python -m PyInstaller --noconfirm --clean --onefile --windowed --name "armin-vpn" --icon "assets\armin_vpn.ico" --add-data "assets;assets" --add-data "ui;ui" %ADD_SINGBOX% app.py
if %errorlevel% neq 0 (
    echo [ERROR] PyInstaller build failed.
    pause
    exit /b 1
)

echo [4/4] Done! Executable created at:
echo %cd%\dist\armin-vpn.exe
pause

@echo off
setlocal
cd /d "%~dp0"

set "VERSION=1.10.7"
set "ZIP_NAME=sing-box-%VERSION%-windows-amd64.zip"
set "URL=https://github.com/SagerNet/sing-box/releases/download/v%VERSION%/%ZIP_NAME%"
set "EXTRACT_DIR=singbox_tmp"

echo [1/3] Downloading sing-box v%VERSION% for Windows x64...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "Invoke-WebRequest -Uri '%URL%' -OutFile '%ZIP_NAME%' -UseBasicParsing"
if %errorlevel% neq 0 (
    echo [ERROR] Download failed. Check your internet connection.
    pause
    exit /b 1
)

echo [2/3] Extracting sing-box.exe...
if exist "%EXTRACT_DIR%" rmdir /s /q "%EXTRACT_DIR%"
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "Expand-Archive -Path '%ZIP_NAME%' -DestinationPath '%EXTRACT_DIR%' -Force"
if %errorlevel% neq 0 (
    echo [ERROR] Extraction failed.
    pause
    exit /b 1
)

copy /y "%EXTRACT_DIR%\sing-box-%VERSION%-windows-amd64\sing-box.exe" "sing-box.exe" >nul
if %errorlevel% neq 0 (
    echo [ERROR] Could not copy sing-box.exe.
    pause
    exit /b 1
)

echo [3/3] Cleaning up temporary files...
rmdir /s /q "%EXTRACT_DIR%"
del /q "%ZIP_NAME%"

echo Done! sing-box.exe is ready at: %cd%\sing-box.exe
pause

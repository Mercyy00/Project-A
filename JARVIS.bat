@echo off
:: ============================================================================
::  PROJECT J.A.R.V.I.S. - PRIMARY ELECTRON DESKTOP LAUNCHER
:: ============================================================================
chcp 65001 >nul
setlocal
title JARVIS Desktop AI
cd /d "%~dp0"
color 0b

cls
echo.
echo ========================================================================
echo       PROJECT J.A.R.V.I.S. - AUTONOMOUS AI DESKTOP ASSISTANT
echo                    Mark-LVI  //  Quantum Core
echo ========================================================================
echo.

:: 1. Verify Node.js
echo [*] Checking Node.js runtime...
where node >nul 2>&1
if errorlevel 1 (
    color 0c
    echo.
    echo [ERROR] Node.js was not found on PATH.
    echo Please install Node.js from https://nodejs.org/
    echo.
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('node --version 2^>nul') do set "NODE_VER=%%v"
echo [OK] Node.js %NODE_VER% detected.

:: 2. Verify Python
echo [*] Checking Python virtual environment...
if exist "venv\Scripts\python.exe" (
    echo [OK] Python runtime verified: venv\Scripts\python.exe
) else (
    echo [!] venv\Scripts\python.exe not found, falling back to system python.
)

:: 3. Verify Electron
echo [*] Checking Electron desktop shell...
if not exist "desktop\node_modules\electron" (
    echo [*] Installing Electron dependencies in desktop folder...
    cd /d "%~dp0desktop"
    call npm install --no-audit --no-fund
    cd /d "%~dp0"
    if errorlevel 1 (
        color 0c
        echo.
        echo [ERROR] Failed to install Electron dependencies.
        pause
        exit /b 1
    )
    echo [OK] Electron packages installed successfully.
) else (
    echo [OK] Electron shell verified.
)

:: 4. Ensure Desktop Shortcut exists
if not exist "%USERPROFILE%\Desktop\JARVIS.lnk" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%USERPROFILE%\Desktop\JARVIS.lnk'); $s.TargetPath = '%~dp0JARVIS.bat'; $s.WorkingDirectory = '%~dp0'; $s.IconLocation = '%~dp0icon.ico,0'; $s.Description = 'Project J.A.R.V.I.S. Desktop AI'; $s.Save()" >nul 2>&1
)

echo.
echo ========================================================================
echo   Launching JARVIS Desktop Interface...
echo   Summon Hotkey      : Ctrl+Shift+Space
echo   Multimodal Uploads : Drag ^& Drop, Clipboard (Ctrl+V), 📎 Button
echo ========================================================================
echo.

cd /d "%~dp0desktop"
call npm start

if errorlevel 1 (
    echo.
    echo [!] Application exited with code %errorlevel%.
    pause
)

endlocal
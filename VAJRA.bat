@echo off
:: ============================================================================
::  PROJECT JARVIS // VAJRA DESKTOP LAUNCHER
:: ============================================================================
chcp 65001 >nul
setlocal
title VAJRA Desktop AI (Project JARVIS)
cd /d "%~dp0"
color 0b

cls
echo.
echo ========================================================================
echo       VAJRA - AUTONOMOUS AI DESKTOP ASSISTANT (Project JARVIS)
echo              Indra's Thunderbolt  //  Obsidian ^& Gold Core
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

:: 4. Ensure Desktop Shortcut launches Electron GUI directly (no terminal window)
if exist "desktop\node_modules\electron\dist\electron.exe" (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ws = New-Object -ComObject WScript.Shell; $s = $ws.CreateShortcut('%USERPROFILE%\Desktop\VAJRA.lnk'); $s.TargetPath = '%~dp0desktop\node_modules\electron\dist\electron.exe'; $s.Arguments = '.'; $s.WorkingDirectory = '%~dp0desktop'; $s.IconLocation = '%~dp0icon.ico,0'; $s.Description = 'Project VAJRA Desktop AI'; $s.Save()" >nul 2>&1
)

echo.
echo ========================================================================
echo   Launching VAJRA Desktop Interface...
echo   Summon Hotkey      : Ctrl+Shift+Space
echo   Multimodal Uploads : Drag ^& Drop, Clipboard (Ctrl+V), Attach Button
echo ========================================================================
echo.

cd /d "%~dp0desktop"
if exist "node_modules\electron\dist\electron.exe" (
    start "" "node_modules\electron\dist\electron.exe" .
    exit /b 0
)

:: Fallback if electron.exe binary path differs
call npm start

if errorlevel 1 (
    echo.
    echo [!] Application exited with code %errorlevel%.
    pause
)

endlocal

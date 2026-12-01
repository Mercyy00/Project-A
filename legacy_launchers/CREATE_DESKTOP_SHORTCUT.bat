@echo off
chcp 65001 >nul
setlocal
title JARVIS Shortcut Creator
cd /d "%~dp0.."

echo [*] Creating Desktop Shortcut for J.A.R.V.I.S...
if exist "venv\Scripts\python.exe" (
    venv\Scripts\python.exe -c "import os, win32com.client, pathlib; ws = win32com.client.Dispatch('WScript.Shell'); s = ws.CreateShortcut(os.path.join(ws.SpecialFolders('Desktop'), 'JARVIS.lnk')); s.TargetPath = str(pathlib.Path('JARVIS.bat').resolve()); s.WorkingDirectory = str(pathlib.Path('.').resolve()); s.IconLocation = str(pathlib.Path('icon.ico').resolve()) + ',0'; s.Description = 'Project J.A.R.V.I.S. Desktop AI'; s.Save(); print('[OK] Shortcut created on Desktop!')"
) else (
    python -c "import os, win32com.client, pathlib; ws = win32com.client.Dispatch('WScript.Shell'); s = ws.CreateShortcut(os.path.join(ws.SpecialFolders('Desktop'), 'JARVIS.lnk')); s.TargetPath = str(pathlib.Path('JARVIS.bat').resolve()); s.WorkingDirectory = str(pathlib.Path('.').resolve()); s.IconLocation = str(pathlib.Path('icon.ico').resolve()) + ',0'; s.Description = 'Project J.A.R.V.I.S. Desktop AI'; s.Save(); print('[OK] Shortcut created on Desktop!')"
)

pause

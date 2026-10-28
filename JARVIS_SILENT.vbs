' ============================================================================
'  PROJECT J.A.R.V.I.S. - SILENT WINDOWLESS ELECTRON LAUNCHER
'  Launches the frameless glass Electron HUD without opening a command prompt.
' ============================================================================
Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
rootDir = fso.GetParentFolderName(WScript.ScriptFullName)
desktopDir = rootDir & "\desktop"

WshShell.CurrentDirectory = desktopDir
WshShell.Run "cmd /c npm start", 0, False

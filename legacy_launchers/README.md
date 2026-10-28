# Legacy Launchers Archive

These launcher scripts have been consolidated into the primary project launchers to keep the workspace root clean and aesthetic.

## Active Canonical Launchers (in project root)
- **`JARVIS.bat`**: The primary one-click Windows desktop launcher for the full Electron glass HUD (includes runtime verification, desktop shortcut setup, and full multimodal HUD).
- **`JARVIS_SILENT.vbs`**: The silent, windowless launcher that opens the Electron app directly without displaying a command prompt.
- **`run.bat`**: The developer CLI and headless execution launcher (supports `--cli`, `--voice`, `--check`).

## Archived Scripts in this Folder
- `CREATE_DESKTOP_SHORTCUT.bat`: Legacy shortcut creator (now handled automatically by `JARVIS.bat`).
- `JARVIS_APP.bat`: Legacy PyWebView standalone app launcher.
- `START_JARVIS.bat`: Legacy monolithic Week 1 batch script.
- `START_JARVIS_ELECTRON.bat`: Earlier prototype of the Electron launcher (superseded by `JARVIS.bat`).
- `START_JARVIS_QT.bat`: Legacy PyQt6 GUI launcher.

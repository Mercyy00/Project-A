# Standalone Electron + Python Backend Packaging Guide

## Overview

The Electron desktop shell (`desktop/`) wraps the VAJRA Web HUD and launches the Python FastAPI backend (`main.py` / `ui/server.py`).

## Bundled Layout

[`desktop/package.json`](../desktop/package.json) configures `extraResources` so `electron-builder` copies the Python backend (`main.py`, `VERSION`, `requirements.txt`, `requirements.lock.txt`, `core/`, `ui/`, `tools/`, `memory/`, `voice/`, `vision/`, `creator/`, `messaging/`) into `resources/backend/` inside the packaged app.

## Building a Standalone Bundle

1. Verify Python dependencies from the lockfile:
   ```powershell
   pip install -r requirements.lock.txt
   ```
2. Optional single-binary backend (PyInstaller):
   ```powershell
   pyinstaller --noconfirm --onefile --name vajra-backend main.py
   ```
3. Package the Electron installer:
   ```powershell
   cd desktop
   npm ci
   npm run dist
   ```

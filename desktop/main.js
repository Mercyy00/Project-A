const { app, BrowserWindow, session, shell, globalShortcut, Menu, Tray, nativeImage, ipcMain, dialog } = require('electron');
const path = require('path');
const http = require('http');
const { spawn, execFileSync } = require('child_process');
const fs = require('fs');

const BACKEND_HOST = process.env.SERVER_HOST || '127.0.0.1';
const BACKEND_PORT = parseInt(process.env.SERVER_PORT || '8000', 10);
const BACKEND_URL = `http://${BACKEND_HOST}:${BACKEND_PORT}`;
const HEALTH_URL = `${BACKEND_URL}/health`;

let mainWindow = null;
let tray = null;
let pythonProcess = null;
let backendSpawnedByApp = false;
let isQuitting = false;

// Single-instance lock
const gotTheLock = app.requestSingleInstanceLock();
if (!gotTheLock) {
  console.log('[!] Another instance of VAJRA Desktop is already running. Focusing existing window...');
  app.quit();
} else {
  app.on('second-instance', () => {
    if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      if (!mainWindow.isVisible()) mainWindow.show();
      mainWindow.setAlwaysOnTop(true);
      mainWindow.focus();
      mainWindow.setAlwaysOnTop(false);
    }
  });
}

function findPythonExecutable() {
  const rootDir = path.resolve(__dirname, '..');
  const winVenv = path.join(rootDir, 'venv', 'Scripts', 'python.exe');
  const posixVenv = path.join(rootDir, 'venv', 'bin', 'python');

  if (process.platform === 'win32' && fs.existsSync(winVenv)) {
    return winVenv;
  }
  if (process.platform !== 'win32' && fs.existsSync(posixVenv)) {
    return posixVenv;
  }
  return process.platform === 'win32' ? 'python' : 'python3';
}

function checkBackendHealth(timeoutMs = 1000) {
  return new Promise((resolve) => {
    const req = http.get(HEALTH_URL, { timeout: timeoutMs }, (res) => {
      resolve(res.statusCode === 200);
    });
    req.on('error', () => resolve(false));
    req.on('timeout', () => {
      req.destroy();
      resolve(false);
    });
  });
}

async function waitForBackend(maxWaitMs = 30000) {
  const startTime = Date.now();
  while (Date.now() - startTime < maxWaitMs) {
    const isHealthy = await checkBackendHealth(800);
    if (isHealthy) return true;
    await new Promise((r) => setTimeout(r, 600));
  }
  return false;
}

function spawnPythonBackend() {
  if (pythonProcess) return;

  const pyExe = findPythonExecutable();
  const rootDir = path.resolve(__dirname, '..');
  const scriptPath = path.join(rootDir, 'main.py');

  const args = [
    scriptPath,
    '--no-browser',
    '--host', BACKEND_HOST,
    '--port', String(BACKEND_PORT),
  ];

  console.log(`[*] Spawning Python backend: ${pyExe} ${args.join(' ')}`);

  pythonProcess = spawn(pyExe, args, {
    cwd: rootDir,
    env: { ...process.env, PYTHONUNBUFFERED: '1' },
    stdio: ['ignore', 'pipe', 'pipe'],
    windowsHide: true,
  });
  backendSpawnedByApp = true;

  pythonProcess.stdout.on('data', (chunk) => {
    console.log(`[BACKEND STDOUT] ${chunk.toString().trim()}`);
  });

  pythonProcess.stderr.on('data', (chunk) => {
    console.error(`[BACKEND STDERR] ${chunk.toString().trim()}`);
  });

  pythonProcess.on('exit', (code, signal) => {
    console.log(`[*] Backend process exited with code ${code}, signal ${signal}`);
    pythonProcess = null;
    if (!isQuitting && mainWindow && !mainWindow.isDestroyed()) {
      dialog.showErrorBox(
        'VAJRA Backend Disconnected',
        `The Python core service terminated unexpectedly (Code: ${code}).\nPlease restart the application.`
      );
    }
  });
}

function isSafeExternalUrl(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

function isAllowedLocalOrigin(rawUrl) {
  try {
    const parsed = new URL(rawUrl);
    return (
      parsed.protocol === 'file:' ||
      parsed.origin === BACKEND_URL ||
      parsed.origin === `http://localhost:${BACKEND_PORT}` ||
      parsed.origin === `http://127.0.0.1:${BACKEND_PORT}`
    );
  } catch {
    return false;
  }
}

function stopPythonBackend() {
  if (pythonProcess && backendSpawnedByApp) {
    console.log('[*] Terminating spawned Python backend...');
    try {
      if (process.platform === 'win32') {
        execFileSync('taskkill', ['/pid', String(pythonProcess.pid), '/f', '/t'], {
          stdio: 'ignore',
          timeout: 5000,
        });
      } else {
        pythonProcess.kill('SIGTERM');
      }
    } catch (e) {
      console.warn('Error killing python child:', e);
    }
    pythonProcess = null;
  }
}

function createMainWindow() {
  const appIconPath = process.platform === 'win32'
    ? path.join(__dirname, 'icon.ico')
    : path.join(__dirname, 'icon.png');

  const windowOpts = {
    width: 1280,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    title: 'VAJRA',
    icon: fs.existsSync(appIconPath) ? appIconPath : undefined,
    frame: false,
    titleBarStyle: 'hidden',
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
      spellcheck: false,
    },
  };

  if (process.platform === 'win32') {
    // Windows 11 Acrylic with titleBarOverlay matching Obsidian & Gold HUD
    windowOpts.backgroundMaterial = 'acrylic';
    windowOpts.titleBarOverlay = {
      color: 'rgba(0, 0, 0, 0)',
      symbolColor: '#e6c280',
      height: 48,
    };
    windowOpts.backgroundColor = '#050507';
  } else if (process.platform === 'darwin') {
    windowOpts.vibrancy = 'under-window';
    windowOpts.visualEffectState = 'active';
  } else {
    windowOpts.backgroundColor = '#050507';
  }

  mainWindow = new BrowserWindow(windowOpts);

  // Grant microphone permissions only for trusted local origins
  session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
    const reqUrl = webContents ? webContents.getURL() : '';
    if (permission === 'media' && isAllowedLocalOrigin(reqUrl)) {
      callback(true);
    } else {
      callback(false);
    }
  });

  // Strict Navigation Security: prevent unexpected external navigation
  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (isSafeExternalUrl(url)) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, navigationUrl) => {
    if (!isAllowedLocalOrigin(navigationUrl)) {
      event.preventDefault();
      if (isSafeExternalUrl(navigationUrl)) {
        shell.openExternal(navigationUrl);
      }
    }
  });

  // Show splash screen immediately so window appears without delay
  const splashPath = path.join(__dirname, 'splash.html');
  mainWindow.loadFile(splashPath);

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
    mainWindow.focus();
  });

  mainWindow.on('close', (event) => {
    if (!isQuitting) {
      // Hide to system tray instead of destroying
      event.preventDefault();
      mainWindow.hide();
      console.log('[*] VAJRA window minimized to tray. Double-click tray icon or press Ctrl+Shift+Space to summon.');
    }
  });
}

function setupTray() {
  try {
    const pngPath = path.join(__dirname, 'icon.png');
    const icoPath = path.join(__dirname, 'icon.ico');
    const svgPath = path.join(__dirname, '..', 'ui', 'icon.svg');
    let trayIcon;
    if (fs.existsSync(pngPath)) {
      trayIcon = nativeImage.createFromPath(pngPath).resize({ width: 24, height: 24 });
    } else if (fs.existsSync(icoPath)) {
      trayIcon = nativeImage.createFromPath(icoPath);
    } else if (fs.existsSync(svgPath)) {
      trayIcon = nativeImage.createFromPath(svgPath);
    }
    if (!trayIcon || trayIcon.isEmpty()) {
      // Fallback empty transparent icon
      trayIcon = nativeImage.createEmpty();
    }

    tray = new Tray(trayIcon);
    tray.setToolTip('Project VAJRA Autonomous Assistant');

    const contextMenu = Menu.buildFromTemplate([
      {
        label: 'Show VAJRA',
        click: () => {
          if (mainWindow) {
            if (mainWindow.isMinimized()) mainWindow.restore();
            mainWindow.show();
            mainWindow.focus();
          }
        },
      },
      {
        label: 'Hide VAJRA',
        click: () => {
          if (mainWindow) mainWindow.hide();
        },
      },
      { type: 'separator' },
      {
        label: 'Quit VAJRA',
        click: () => {
          isQuitting = true;
          app.quit();
        },
      },
    ]);

    tray.setContextMenu(contextMenu);
    tray.on('double-click', () => {
      if (mainWindow) {
        if (mainWindow.isVisible()) {
          mainWindow.hide();
        } else {
          if (mainWindow.isMinimized()) mainWindow.restore();
          mainWindow.show();
          mainWindow.focus();
        }
      }
    });
  } catch (e) {
    console.warn('System tray setup notice:', e);
  }
}

async function initializeBackendConnection() {
  const alreadyRunning = await checkBackendHealth(500);
  if (!alreadyRunning) {
    spawnPythonBackend();
  } else {
    console.log('[*] Detected running VAJRA backend on port 8000. Attaching...');
  }

  const ready = await waitForBackend(30000);
  if (ready) {
    if (mainWindow && !mainWindow.isDestroyed()) {
      console.log(`[OK] Backend healthy. Loading interface: ${BACKEND_URL}`);
      mainWindow.loadURL(BACKEND_URL);
    }
  } else {
    console.error('[ERROR] Backend connection timed out.');
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.webContents.send('status-update', {
        type: 'STATUS_UPDATE',
        message: 'Could not connect to Python Core at 127.0.0.1:8000',
        failed: true,
      });
      dialog.showErrorBox(
        'VAJRA Backend Failed to Start',
        `Could not establish connection to ${BACKEND_URL}/health within 30 seconds.\n` +
        'Please verify that Python 3.11+ and project dependencies are installed.'
      );
    }
  }
}

// IPC Handlers for frameless window controls
ipcMain.on('window-minimize', () => {
  if (mainWindow) mainWindow.minimize();
});

ipcMain.on('window-maximize', () => {
  if (mainWindow) {
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
  }
});

ipcMain.on('window-close', () => {
  if (mainWindow) mainWindow.close();
});

ipcMain.on('open-external', (event, url) => {
  if (typeof url === 'string' && (url.startsWith('http://') || url.startsWith('https://'))) {
    shell.openExternal(url);
  }
});

ipcMain.on('retry-backend', async () => {
  console.log('[*] Retrying backend connection...');
  await initializeBackendConnection();
});

app.whenReady().then(async () => {
  if (!gotTheLock) {
    return;
  }
  // 1. Create Desktop Window immediately with loading splash
  createMainWindow();
  setupTray();

  // 2. Register Global Shortcut to Summon JARVIS (Ctrl+Shift+Space / Cmd+Shift+Space)
  const summonKey = 'CommandOrControl+Shift+Space';
  const registered = globalShortcut.register(summonKey, () => {
    if (mainWindow) {
      if (mainWindow.isVisible() && mainWindow.isFocused()) {
        mainWindow.hide();
      } else {
        if (mainWindow.isMinimized()) mainWindow.restore();
        mainWindow.show();
        mainWindow.focus();
      }
    }
  });
  if (registered) {
    console.log(`[OK] Global summon shortcut registered: ${summonKey}`);
  }

  // 3. Connect to backend in background and navigate when ready
  await initializeBackendConnection();

  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) {
      createMainWindow();
    } else if (mainWindow) {
      if (mainWindow.isMinimized()) mainWindow.restore();
      mainWindow.show();
      mainWindow.focus();
    }
  });
});

app.on('before-quit', () => {
  isQuitting = true;
  globalShortcut.unregisterAll();
  stopPythonBackend();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    isQuitting = true;
    app.quit();
  }
});

process.on('SIGINT', () => {
  isQuitting = true;
  stopPythonBackend();
  process.exit(0);
});

process.on('SIGTERM', () => {
  isQuitting = true;
  stopPythonBackend();
  process.exit(0);
});

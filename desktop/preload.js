const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('electronAPI', {
  isElectron: true,
  platform: process.platform,
  minimizeWindow: () => ipcRenderer.send('window-minimize'),
  maximizeWindow: () => ipcRenderer.send('window-maximize'),
  closeWindow: () => ipcRenderer.send('window-close'),
  openExternal: (url) => ipcRenderer.send('open-external', url),
  retryBackend: () => ipcRenderer.send('retry-backend'),
  onStatusUpdate: (callback) => {
    if (typeof callback === 'function') {
      ipcRenderer.on('status-update', (_event, payload) => callback(payload));
    }
  },
});

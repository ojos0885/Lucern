const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('captureOverlay', Object.freeze({
  onInit: callback => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('capture-overlay:init', handler);
    return () => ipcRenderer.removeListener('capture-overlay:init', handler);
  },
  completeSelection: payload => ipcRenderer.send('capture-overlay:select', payload),
  cancel: () => ipcRenderer.send('capture-overlay:cancel'),
}));

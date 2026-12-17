const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('captureResult', Object.freeze({
  onUpdate: callback => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on('capture-result:update', handler);
    return () => ipcRenderer.removeListener('capture-result:update', handler);
  },
  copyLatex: (mode, text) => ipcRenderer.invoke('capture-result:copy', { mode, text }),
  setPinned: pinned => ipcRenderer.invoke('capture-result:pin', Boolean(pinned)),
  sendToLucern: payload => ipcRenderer.invoke('capture-result:send-to-lucern', payload),
  close: () => ipcRenderer.send('capture-result:close'),
}));

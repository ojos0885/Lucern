// Bridge warm-up progress from the main process into the splash renderer.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('boot', {
  onProgress: (handler) => {
    ipcRenderer.on('boot-progress', (_event, payload) => handler(payload));
  },
});

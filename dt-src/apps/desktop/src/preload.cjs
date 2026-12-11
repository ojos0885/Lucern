const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('desktop', {
  platform: process.platform,
  status: () => ipcRenderer.invoke('desktop:status'),
  restart: () => ipcRenderer.invoke('desktop:restart'),
  logs: () => ipcRenderer.invoke('desktop:logs'),
  pickDirectory: title => ipcRenderer.invoke('desktop:pick-directory', title),
  pickFile: options => ipcRenderer.invoke('desktop:pick-file', options),
  onStatus: callback => { ipcRenderer.on('desktop:status', (_event, state) => callback(state)); },
});

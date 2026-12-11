// Electron's native window owns this local desktop home and its tray.
import('./native/attached.mjs').catch(error => {
  const { app, dialog } = require('electron');
  dialog.showErrorBox('Lucern', error.message);
  app.exit(1);
});

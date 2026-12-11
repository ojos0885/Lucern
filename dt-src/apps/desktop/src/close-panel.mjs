import { BrowserWindow, nativeTheme, screen } from 'electron';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { resolveDesktopThemePalette } from './theme-palettes.mjs';

const page = fileURLToPath(new URL('./close-panel.html', import.meta.url));

export function showClosePanel(parent, { icon, label, preferences, onPanelCreated } = {}) {
  const palette = resolveDesktopThemePalette(preferences, nativeTheme.shouldUseDarkColors);
  const theme = palette.theme;
  const area = screen.getDisplayMatching(parent.getBounds()).workArea;
  const width = Math.min(478, area.width);
  const panel = new BrowserWindow({
    parent, modal:true, frame:false, show:false, useContentSize:true, width, height:Math.min(350, area.height),
    resizable:false, minimizable:false, maximizable:false, fullscreenable:false, skipTaskbar:true,
    title:label('closeQuestion'), icon, backgroundColor:palette.bg,
    webPreferences:{ contextIsolation:true, sandbox:true, nodeIntegration:false, partition:'deeptutor-close-panel' },
  });
  onPanelCreated?.(panel);
  panel.setMenu(null);
  const contents = panel.webContents;
  contents.setWindowOpenHandler(() => ({ action:'deny' }));
  contents.on('will-navigate', event => event.preventDefault());
  contents.on('will-attach-webview', event => event.preventDefault());

  return new Promise((resolve, reject) => {
    let selection = 'cancel';
    let failure;
    panel.once('closed', () => failure ? reject(failure) : resolve(selection));
    contents.on('did-navigate-in-page', (_event, url, isMainFrame) => {
      const target = new URL(url);
      if (!isMainFrame || target.protocol !== 'file:' || fileURLToPath(target) !== page) return;
      const action = target.hash.slice(1);
      if (!['background', 'quit', 'cancel'].includes(action)) return;
      selection = action;
      panel.destroy();
    });
    contents.on('before-input-event', (event, input) => {
      if (input.type === 'keyDown' && input.key === 'Escape') { event.preventDefault(); panel.close(); }
    });
    const query = { language:preferences.language || 'en', theme, icon:pathToFileURL(icon).href,
      question:label('closeQuestion'), background:label('background'), keepDetail:label('keepDetail'),
      quit:label('quitFully'), quitDetail:label('quitDetail'), cancel:label('cancel') };
    panel.loadFile(page, { query }).then(async () => {
      if (panel.isDestroyed()) return;
      const measured = await contents.executeJavaScript('Math.ceil(document.querySelector("main").getBoundingClientRect().height)');
      if (panel.isDestroyed()) return;
      const height = Math.min(Math.max(200, measured), area.height);
      const bounds = parent.getBounds();
      const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, Math.round(v)));
      panel.setBounds({ width, height, x:clamp(bounds.x + (bounds.width-width)/2, area.x, area.x+area.width-width),
        y:clamp(bounds.y + (bounds.height-height)/2, area.y, area.y+area.height-height) });
      panel.show();
    }).catch(error => {
      if (panel.isDestroyed()) return;
      failure = error;
      panel.destroy();
    });
  });
}

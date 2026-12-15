import { shell } from 'electron';
import { externalHttpsUrl, selectedVideo } from './learning-browser-policy.mjs';

const isolated = { contextIsolation: true, sandbox: true, nodeIntegration: false, webSecurity: true };

export function openExternalHttps(url) {
  const target = externalHttpsUrl(url);
  if (target) void shell.openExternal(target).catch(() => undefined);
}

/** Open selected lessons inside the reader and other HTTPS links in the system browser. */
export function protectLearningLinks(contents, { parent, icon, isLocal, openOutside, onChildContents }) {
  const outside = url => {
    if (!externalHttpsUrl(url)) return;
    const owner=contents.getURL();
    if (isLocal(owner) && /^\/learning\/reading\/[^/]+/.test(new URL(owner).pathname) && selectedVideo(url)) {
      contents.send('learning-browser:lesson', url);
      return;
    }
    openOutside(url);
  };
  const restrict = (event, url) => {
    if (isLocal(url)) return;
    event.preventDefault();
    outside(url);
  };
  contents.on('will-navigate', restrict);
  contents.on('will-redirect', restrict);
  contents.on('will-attach-webview', event => event.preventDefault());
  contents.setWindowOpenHandler(({ url }) => {
    if (isLocal(url)) {
      return { action: 'allow', overrideBrowserWindowOptions: { parent, icon, autoHideMenuBar: true, webPreferences: isolated } };
    }
    outside(url);
    return { action: 'deny' };
  });
  contents.on('did-create-window', child => {
    onChildContents?.(child.webContents, child);
    protectLearningLinks(child.webContents, { parent, icon, isLocal, openOutside, onChildContents });
  });
}

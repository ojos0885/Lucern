/**
 * Strictly read-only native OS directory/file picker IPC handlers (R72 Batch 2.2).
 *
 * Only accepts invocations from the main frame of the local Lucern WebContentsView
 * running on `contentOrigin` (`http://127.0.0.1:<port>`). Returns either a single
 * chosen absolute path string or `null` when canceled — never performs writes or reads.
 */

const SAFE_EXT_RE = /^[a-zA-Z0-9]{1,16}$/;

export function sanitizeFileFilters(rawFilters) {
  if (!Array.isArray(rawFilters)) return undefined;
  const cleaned = [];
  for (const item of rawFilters.slice(0, 8)) {
    if (!item || typeof item !== 'object') continue;
    const name = String(item.name || '').trim().slice(0, 80);
    const exts = Array.isArray(item.extensions)
      ? item.extensions
          .map(ext => String(ext || '').trim().replace(/^\./, ''))
          .filter(ext => SAFE_EXT_RE.test(ext))
          .slice(0, 12)
      : [];
    if (name && exts.length > 0) cleaned.push({ name, extensions: exts });
  }
  return cleaned.length > 0 ? cleaned : undefined;
}

export function createPathPickerHandlers({
  getWindow,
  getContent,
  getContentOrigin,
  showOpenDialog,
}) {
  function assertTrustedContent(event) {
    const content = getContent();
    const origin = getContentOrigin();
    if (!content || !origin) {
      throw new Error('Untrusted desktop path picker caller');
    }
    const frameUrl = String(event?.senderFrame?.url || '');
    const isLocalOrigin = frameUrl === origin || frameUrl.startsWith(origin + '/');
    if (
      event?.sender !== content ||
      event?.senderFrame !== content.mainFrame ||
      !isLocalOrigin
    ) {
      throw new Error('Untrusted desktop path picker caller');
    }
  }

  return {
    assertTrustedContent,
    async pickDirectory(event, rawTitle) {
      assertTrustedContent(event);
      const win = getWindow();
      const title = typeof rawTitle === 'string' && rawTitle.trim() ? rawTitle.trim().slice(0, 120) : undefined;
      const choice = await showOpenDialog(win, {
        ...(title ? { title } : {}),
        properties: ['openDirectory'],
      });
      if (!choice || choice.canceled || !Array.isArray(choice.filePaths) || !choice.filePaths[0]) {
        return null;
      }
      return String(choice.filePaths[0]);
    },

    async pickFile(event, options) {
      assertTrustedContent(event);
      const win = getWindow();
      const title =
        options && typeof options.title === 'string' && options.title.trim()
          ? options.title.trim().slice(0, 120)
          : undefined;
      const filters = sanitizeFileFilters(options?.filters);
      const choice = await showOpenDialog(win, {
        ...(title ? { title } : {}),
        ...(filters ? { filters } : {}),
        properties: ['openFile'],
      });
      if (!choice || choice.canceled || !Array.isArray(choice.filePaths) || !choice.filePaths[0]) {
        return null;
      }
      return String(choice.filePaths[0]);
    },
  };
}

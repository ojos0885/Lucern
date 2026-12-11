// Desktop chrome follows the warm paper and dark palettes from DESIGN.md.
export const DESKTOP_PALETTES = {
  light: {
    theme: 'light',
    mode: 'light',
    bg: '#f7f5f0',
    fg: '#1e1b18',
    primary: '#a84b18',
    card: '#ffffff',
    muted: '#6e665d',
    edge: '#e3ddd1',
    danger: '#b83227',
    kbd: '#ece7dc',
    glow: '12%',
  },
  dark: {
    theme: 'dark',
    mode: 'dark',
    bg: '#181614',
    fg: '#ede9e2',
    primary: '#e0834f',
    card: '#211e1b',
    muted: '#a39b90',
    edge: '#342f2a',
    danger: '#f0736e',
    kbd: '#2b2723',
    glow: '20%',
  },
};

export function normalizePaletteId(value, fallback = 'light') {
  const raw = String(value || '').trim().toLowerCase();
  if (['glacier', 'glass', 'snow', 'gemini', 'study'].includes(raw)) return 'light';
  if (Object.hasOwn(DESKTOP_PALETTES, raw)) return raw;
  return fallback;
}

export function resolveDesktopThemePalette(prefs = {}, shouldUseDarkColors = false) {
  const pref = String(prefs?.theme || '').trim().toLowerCase();
  if (pref && pref !== 'system') {
    const id = normalizePaletteId(pref, 'light');
    return DESKTOP_PALETTES[id];
  }
  const pairedId = shouldUseDarkColors
    ? normalizePaletteId(prefs?.system_dark_theme, 'dark')
    : normalizePaletteId(prefs?.system_light_theme, 'light');
  return DESKTOP_PALETTES[pairedId];
}

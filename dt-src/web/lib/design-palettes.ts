// Generated from ../DESIGN.md by npm run design:generate. Do not edit.
export const READER_PAPERS = {
  "sepia": {
    "background": "#f4ecd8",
    "color": "#473c2c"
  },
  "night": {
    "background": "#16181d",
    "color": "#e8e5df"
  }
} as const;

export type ThemePreviewPalette = {
  bg: string;
  fg: string;
  card: string;
  primary: string;
  muted: string;
  border: string;
  sidebar?: string;
  sidebarInk?: string;
  split?: boolean;
};

export type ThemePreviewId = "system" | "light" | "dark";

export const THEME_PREVIEW_PALETTES: Record<ThemePreviewId, ThemePreviewPalette> = {
  "system": {
    "bg": "#f7f5f0",
    "fg": "#1e1b18",
    "card": "#211e1b",
    "primary": "#a84b18",
    "muted": "#ece7dc",
    "border": "#e3ddd1",
    "sidebar": "#efece4",
    "sidebarInk": "#1e1b18",
    "split": true
  },
  "light": {
    "bg": "#f7f5f0",
    "fg": "#1e1b18",
    "card": "#ffffff",
    "primary": "#a84b18",
    "muted": "#ece7dc",
    "border": "#e3ddd1",
    "sidebar": "#efece4",
    "sidebarInk": "#1e1b18"
  },
  "dark": {
    "bg": "#181614",
    "fg": "#ede9e2",
    "card": "#211e1b",
    "primary": "#e0834f",
    "muted": "#2b2723",
    "border": "#342f2a"
  }
};

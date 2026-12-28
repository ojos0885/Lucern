import { browserStorage } from "@/shared/storage";
import { subscribeToThemeChanges } from "@/lib/theme";

interface DesktopShellBridge {
  platform?: string;
  hasTitleBarOverlay?: boolean;
  setTitleBarTheme?: (theme: string) => Promise<unknown> | void;
}

export type PdfInkMode = "paper" | "adaptive";

export interface StudioTaskSnapshot {
  activeCount: number;
  primaryLabel: string;
  activeSessionId: string | null;
  activeHref: string | null;
}

const ZEN_MODE_KEY = "deeptutor.studio.zenMode";
const PDF_INK_KEY = "deeptutor.studio.pdfInkMode";
const EMPTY_TASK: StudioTaskSnapshot = {
  activeCount: 0,
  primaryLabel: "",
  activeSessionId: null,
  activeHref: null,
};

let zenModeState = false;
let pdfInkState: PdfInkMode = "adaptive";
let taskSnapshot: StudioTaskSnapshot = EMPTY_TASK;
let hydrated = false;
let detachDesktopTheme: (() => void) | null = null;

const zenListeners = new Set<() => void>();
const pdfInkListeners = new Set<() => void>();
const taskListeners = new Set<() => void>();
const paletteListeners = new Set<(action: "open" | "toggle" | "close") => void>();

function syncDocumentAttributes() {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (zenModeState) root.setAttribute("data-zen-mode", "true");
  else root.removeAttribute("data-zen-mode");
  if (pdfInkState === "adaptive") root.setAttribute("data-pdf-ink", "adaptive");
  else root.removeAttribute("data-pdf-ink");
}

export function hydrateDesktopShellBridge(): void {
  if (typeof window === "undefined" || typeof document === "undefined") return;
  const desktop = (window as Window & { deeptutorDesktop?: DesktopShellBridge })
    .deeptutorDesktop;
  const root = document.documentElement;

  // A replacement view must not inherit the previous bridge or its safe inset.
  detachDesktopTheme?.();
  detachDesktopTheme = null;
  if (desktop) root.dataset.desktopShell = "true";
  else delete root.dataset.desktopShell;
  if (desktop?.platform) root.dataset.desktopPlatform = desktop.platform;
  else delete root.dataset.desktopPlatform;
  if (desktop?.hasTitleBarOverlay === true) root.dataset.desktopOverlay = "true";
  else delete root.dataset.desktopOverlay;

  if (!desktop?.setTitleBarTheme) return;
  const pushTheme = (theme: string) => {
    try {
      void desktop.setTitleBarTheme?.(theme)?.catch(() => {});
    } catch {
      // Optional support in older shells. Layout only depends on the capability.
    }
  };
  pushTheme(root.dataset.theme || "light");
  detachDesktopTheme = subscribeToThemeChanges(pushTheme);
}

export function hydrateStudioChrome(): void {
  hydrateDesktopShellBridge();
  if (hydrated || typeof window === "undefined") return;
  hydrated = true;
  zenModeState = browserStorage.readRaw("local", ZEN_MODE_KEY) === "1";
  const rawInk = browserStorage.readRaw("local", PDF_INK_KEY);
  pdfInkState = rawInk === "paper" ? "paper" : "adaptive";
  syncDocumentAttributes();
  zenListeners.forEach((listener) => listener());
  pdfInkListeners.forEach((listener) => listener());
}

export function getZenModeSnapshot(): boolean {
  return zenModeState;
}

export function getServerZenModeSnapshot(): boolean {
  return false;
}

export function subscribeZenMode(listener: () => void): () => void {
  zenListeners.add(listener);
  return () => {
    zenListeners.delete(listener);
  };
}

export function setZenMode(enabled: boolean): void {
  hydrated = true;
  if (zenModeState === enabled) {
    syncDocumentAttributes();
    return;
  }
  zenModeState = enabled;
  browserStorage.writeRaw("local", ZEN_MODE_KEY, enabled ? "1" : "0");
  syncDocumentAttributes();
  zenListeners.forEach((listener) => listener());
}

export function toggleZenMode(): boolean {
  const next = !zenModeState;
  setZenMode(next);
  return next;
}

export function getPdfInkModeSnapshot(): PdfInkMode {
  return pdfInkState;
}

export function getServerPdfInkModeSnapshot(): PdfInkMode {
  return "adaptive";
}

export function subscribePdfInkMode(listener: () => void): () => void {
  pdfInkListeners.add(listener);
  return () => {
    pdfInkListeners.delete(listener);
  };
}

export function setPdfInkMode(mode: PdfInkMode): void {
  hydrated = true;
  if (pdfInkState === mode) {
    syncDocumentAttributes();
    return;
  }
  pdfInkState = mode;
  browserStorage.writeRaw("local", PDF_INK_KEY, mode);
  syncDocumentAttributes();
  pdfInkListeners.forEach((listener) => listener());
}

export function togglePdfInkMode(): PdfInkMode {
  const next: PdfInkMode = pdfInkState === "paper" ? "adaptive" : "paper";
  setPdfInkMode(next);
  return next;
}

export function publishStudioTaskStatus(next: StudioTaskSnapshot): void {
  if (
    taskSnapshot.activeCount === next.activeCount &&
    taskSnapshot.primaryLabel === next.primaryLabel &&
    taskSnapshot.activeSessionId === next.activeSessionId &&
    taskSnapshot.activeHref === next.activeHref
  ) {
    return;
  }
  taskSnapshot = next;
  taskListeners.forEach((listener) => listener());
}

export function getStudioTaskSnapshot(): StudioTaskSnapshot {
  return taskSnapshot;
}

export function getServerStudioTaskSnapshot(): StudioTaskSnapshot {
  return EMPTY_TASK;
}

export function subscribeStudioTaskStatus(listener: () => void): () => void {
  taskListeners.add(listener);
  return () => {
    taskListeners.delete(listener);
  };
}

export interface PaletteContextAction {
  id: string;
  label: string;
  detail?: string;
  keywords?: string;
  run: () => void;
}

const EMPTY_PALETTE_CONTEXT_ACTIONS: PaletteContextAction[] = [];
let paletteContextActions: PaletteContextAction[] = EMPTY_PALETTE_CONTEXT_ACTIONS;
const paletteContextListeners = new Set<() => void>();

export function registerPaletteContextActions(actions: PaletteContextAction[]): () => void {
  paletteContextActions = actions;
  paletteContextListeners.forEach((listener) => listener());
  return () => {
    if (paletteContextActions === actions) {
      paletteContextActions = EMPTY_PALETTE_CONTEXT_ACTIONS;
      paletteContextListeners.forEach((listener) => listener());
    }
  };
}

export function getPaletteContextActions(): PaletteContextAction[] {
  return paletteContextActions;
}

export function getServerPaletteContextActions(): PaletteContextAction[] {
  return EMPTY_PALETTE_CONTEXT_ACTIONS;
}

export function subscribePaletteContextActions(listener: () => void): () => void {
  paletteContextListeners.add(listener);
  return () => {
    paletteContextListeners.delete(listener);
  };
}

export function subscribePaletteCommand(
  listener: (action: "open" | "toggle" | "close") => void,
): () => void {
  paletteListeners.add(listener);
  return () => {
    paletteListeners.delete(listener);
  };
}

export function triggerStudioPalette(action: "open" | "toggle" | "close" = "open"): void {
  paletteListeners.forEach((listener) => listener(action));
}

/** Test-only helper to reset singleton module state cleanly between specs. */
export function resetStudioChromeForTest(): void {
  zenModeState = false;
  pdfInkState = "adaptive";
  taskSnapshot = EMPTY_TASK;
  paletteContextActions = EMPTY_PALETTE_CONTEXT_ACTIONS;
  hydrated = false;
  detachDesktopTheme?.();
  detachDesktopTheme = null;
  if (typeof document !== "undefined") {
    document.documentElement.removeAttribute("data-desktop-shell");
    document.documentElement.removeAttribute("data-desktop-platform");
    document.documentElement.removeAttribute("data-desktop-overlay");
  }
  syncDocumentAttributes();
}

import { browserStorage } from "@/shared/storage";

/**
 * Classic is the only supported presentation. Keep the storage identifiers
 * to migrate old browser preferences and previously drafted settings safely.
 */
export type UiLayout = "classic";

export const UI_LAYOUTS: readonly UiLayout[] = ["classic"];
export const DEFAULT_UI_LAYOUT: UiLayout = "classic";
export const UI_LAYOUT_STORAGE_KEY = "deeptutor.ui-layout";
export const UI_LAYOUT_EVENT = "deeptutor:ui-layout";
export const UI_LAYOUT_ATTRIBUTE = "data-ui-layout";

export function isUiLayout(value: unknown): value is UiLayout {
  return value === "classic";
}

export function readStoredUiLayout(): UiLayout {
  return DEFAULT_UI_LAYOUT;
}

export function applyUiLayoutToDocument(layout: UiLayout): void {
  if (typeof document === "undefined") return;
  document.documentElement.setAttribute(UI_LAYOUT_ATTRIBUTE, layout);
}

export function writeStoredUiLayout(layout: UiLayout): void {
  if (typeof window === "undefined") return;
  browserStorage.writeRaw("local", UI_LAYOUT_STORAGE_KEY, layout);
  applyUiLayoutToDocument(layout);
  window.dispatchEvent(new CustomEvent(UI_LAYOUT_EVENT, { detail: { layout } }));
}

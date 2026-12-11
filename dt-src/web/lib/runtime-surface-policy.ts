/**
 * Runtime surface policy: distinguishes local single-user Desktop mode from
 * Web / multi-user deployments so enterprise admin, external IM channels,
 * and developer/geek extensions stay out of the default student desktop UI
 * while preserving every backend module and multi-user web workflow intact.
 */

import { browserStorage } from "@/shared/storage";

const DEV_EXTENSIONS_STORAGE_KEY = "deeptutor.devExtensions";

export function isDesktopRuntime(): boolean {
  if (typeof window === "undefined") return false;
  const win = window as unknown as {
    deeptutorDesktop?: unknown;
    desktop?: unknown;
  };
  return Boolean(win.deeptutorDesktop || win.desktop);
}

export function devExtensionsEnabled(): boolean {
  if (process.env.NEXT_PUBLIC_DT_ENABLE_DEV_EXTENSIONS === "1") return true;
  if (typeof window === "undefined") return false;
  return browserStorage.readRaw("local", DEV_EXTENSIONS_STORAGE_KEY) === "1";
}

export function isDesktopSingleUserMode(authEnabled: boolean): boolean {
  return isDesktopRuntime() && !authEnabled && !devExtensionsEnabled();
}

export function shouldShowAdminEntry(
  authEnabled: boolean,
  isAdmin: boolean,
): boolean {
  if (isDesktopSingleUserMode(authEnabled)) return false;
  return Boolean(authEnabled && isAdmin);
}

export function shouldShowExternalImChannels(authEnabled: boolean): boolean {
  return !isDesktopSingleUserMode(authEnabled);
}

export function shouldShowGeekExtensions(
  authEnabled: boolean,
  labsExtensions = false,
): boolean {
  if (devExtensionsEnabled()) return true;
  if (isDesktopSingleUserMode(authEnabled)) return false;
  return Boolean(labsExtensions);
}

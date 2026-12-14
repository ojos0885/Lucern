"use client";

import { browserStorage } from "@/shared/storage";

export const LOCAL_SCHOLAR_AVATAR_KEY = "deeptutor.scholar.localAvatar";
export const LOCAL_SCHOLAR_AVATAR_EVENT = "deeptutor:scholar-local-avatar-updated";
export const LOCAL_SCHOLAR_AVATAR_IMAGE_KEY = "deeptutor.scholar.localAvatarImage";
export const LOCAL_SCHOLAR_NAME_KEY = "deeptutor.scholar.localName";
export const LOCAL_SCHOLAR_NAME_EVENT = "deeptutor:scholar-local-name-updated";

export const DEFAULT_LOCAL_SCHOLAR_AVATAR = "watercolor:owl";
const SAFE_DATA_IMAGE_RE = /^data:image\/(?:webp|png|jpeg);base64,[A-Za-z0-9+/=]+$/;
const MAX_LOCAL_AVATAR_DATA_URL_LEN = 320_000;

export function getLocalScholarAvatarMarker(): string {
  if (typeof window === "undefined") return DEFAULT_LOCAL_SCHOLAR_AVATAR;
  try {
    const raw = browserStorage.readRaw("local", LOCAL_SCHOLAR_AVATAR_KEY)?.trim();
    if (!raw || raw === "icon:sparkles:storybook") {
      return DEFAULT_LOCAL_SCHOLAR_AVATAR;
    }
    return raw;
  } catch {
    return DEFAULT_LOCAL_SCHOLAR_AVATAR;
  }
}

export function setLocalScholarAvatarMarker(marker: string): void {
  if (typeof window === "undefined") return;
  try {
    const trimmed = marker.trim();
    browserStorage.writeRaw(
      "local",
      LOCAL_SCHOLAR_AVATAR_KEY,
      trimmed || DEFAULT_LOCAL_SCHOLAR_AVATAR,
    );
    window.dispatchEvent(new Event(LOCAL_SCHOLAR_AVATAR_EVENT));
  } catch {
    // Ignore storage quota issues
  }
}

export function getLocalScholarAvatarImage(): string | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = browserStorage.readRaw("local", LOCAL_SCHOLAR_AVATAR_IMAGE_KEY)?.trim();
    if (
      raw &&
      raw.length <= MAX_LOCAL_AVATAR_DATA_URL_LEN &&
      SAFE_DATA_IMAGE_RE.test(raw)
    ) {
      return raw;
    }
    return null;
  } catch {
    return null;
  }
}

export function setLocalScholarAvatarImage(dataUrl: string): boolean {
  if (typeof window === "undefined") return false;
  const trimmed = dataUrl.trim();
  if (
    trimmed.length > MAX_LOCAL_AVATAR_DATA_URL_LEN ||
    !SAFE_DATA_IMAGE_RE.test(trimmed)
  ) {
    return false;
  }
  try {
    browserStorage.writeRaw("local", LOCAL_SCHOLAR_AVATAR_IMAGE_KEY, trimmed);
    const version = Date.now().toString(36);
    browserStorage.writeRaw("local", LOCAL_SCHOLAR_AVATAR_KEY, `local-img:${version}`);
    window.dispatchEvent(new Event(LOCAL_SCHOLAR_AVATAR_EVENT));
    return true;
  } catch {
    return false;
  }
}

export function clearLocalScholarAvatarImage(): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.removeRaw("local", LOCAL_SCHOLAR_AVATAR_IMAGE_KEY);
    if (getLocalScholarAvatarMarker().startsWith("local-img:")) {
      browserStorage.writeRaw("local", LOCAL_SCHOLAR_AVATAR_KEY, DEFAULT_LOCAL_SCHOLAR_AVATAR);
    }
    window.dispatchEvent(new Event(LOCAL_SCHOLAR_AVATAR_EVENT));
  } catch {
    // Ignore storage quota issues
  }
}

export function getLocalScholarName(): string {
  if (typeof window === "undefined") return "";
  try {
    return browserStorage.readRaw("local", LOCAL_SCHOLAR_NAME_KEY)?.trim() || "";
  } catch {
    return "";
  }
}

export function setLocalScholarName(name: string): void {
  if (typeof window === "undefined") return;
  try {
    const trimmed = name.trim().slice(0, 48);
    if (trimmed) {
      browserStorage.writeRaw("local", LOCAL_SCHOLAR_NAME_KEY, trimmed);
    } else {
      browserStorage.removeRaw("local", LOCAL_SCHOLAR_NAME_KEY);
    }
    window.dispatchEvent(new Event(LOCAL_SCHOLAR_NAME_EVENT));
  } catch {
    // Ignore storage quota issues
  }
}

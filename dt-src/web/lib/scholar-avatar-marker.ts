"use client";

import { browserStorage } from "@/shared/storage";

export const LOCAL_SCHOLAR_AVATAR_KEY = "deeptutor.scholar.localAvatar";
export const LOCAL_SCHOLAR_AVATAR_EVENT = "deeptutor:scholar-local-avatar-updated";
export const LOCAL_SCHOLAR_NAME_KEY = "deeptutor.scholar.localName";
export const LOCAL_SCHOLAR_NAME_EVENT = "deeptutor:scholar-local-name-updated";

export function getLocalScholarAvatarMarker(): string {
  if (typeof window === "undefined") return "icon:sparkles:storybook";
  try {
    return (
      browserStorage.readRaw("local", LOCAL_SCHOLAR_AVATAR_KEY)?.trim() ||
      "icon:sparkles:storybook"
    );
  } catch {
    return "icon:sparkles:storybook";
  }
}

export function setLocalScholarAvatarMarker(marker: string): void {
  if (typeof window === "undefined") return;
  try {
    browserStorage.writeRaw("local", LOCAL_SCHOLAR_AVATAR_KEY, marker.trim());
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

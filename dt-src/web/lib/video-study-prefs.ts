import { browserStorage } from "@/shared/storage";

export const VIDEO_AUTOPAUSE_NOTE_KEY = "dt_video_autopause_note";
export const VIDEO_PREFS_EVENT = "dt:video-study-prefs-changed";

export function readVideoAutoPauseOnNote(): boolean {
  const raw = browserStorage.readRaw("local", VIDEO_AUTOPAUSE_NOTE_KEY);
  if (raw === "0" || raw === "false") return false;
  return true;
}

export function writeVideoAutoPauseOnNote(enabled: boolean): void {
  browserStorage.writeRaw("local", VIDEO_AUTOPAUSE_NOTE_KEY, enabled ? "1" : "0");
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(VIDEO_PREFS_EVENT));
  }
}

export function subscribeVideoStudyPrefs(onChange: () => void): () => void {
  if (typeof window === "undefined") return () => undefined;
  window.addEventListener("storage", onChange);
  window.addEventListener(VIDEO_PREFS_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(VIDEO_PREFS_EVENT, onChange);
  };
}

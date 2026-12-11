export interface SidecarNote {
  id: string;
  seconds: number;
  text: string;
  frameUrl?: string;
  cardSaved?: boolean;
}

export interface SidecarMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  seconds?: number;
  frameUrl?: string;
}

export interface SubtitleLine {
  id: string;
  seconds: number;
  text: string;
  source?: string;
}

export function formatClock(sec: number): string {
  const safe = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = safe % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

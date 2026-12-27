import type { CustomLectureRequest } from "../transport/custom-lecture-api";
import type { PdfReferenceJumpTarget } from "../components/WhiteboardPdfReferenceRail";

export const CUSTOM_LECTURE_OPEN_EVENT = "lucern:open-custom-lecture";

export interface OpenCustomLectureDetail {
  request: CustomLectureRequest;
  workspaceId?: string;
  sessionId?: string;
  pdfRailSide?: "right" | "left";
  onOpenInReader?: (target: PdfReferenceJumpTarget) => void;
}

let hostListenerActive = false;
let pendingDetail: OpenCustomLectureDetail | null = null;

export function setCustomLectureHostActive(active: boolean): void {
  hostListenerActive = active;
}

function queuePendingCustomLecture(detail: OpenCustomLectureDetail): void {
  pendingDetail = { ...detail };
}

export function consumePendingCustomLecture(): OpenCustomLectureDetail | null {
  const next = pendingDetail;
  pendingDetail = null;
  return next;
}

/** The prior user turn may only say "break down the attached question".
 * Carry the visible transcription, never the file or folded discussion. */
export function questionForChatLecture(
  prompt: string,
  shownReply: string,
  hasAttachment: boolean,
): string {
  const question = prompt.trim();
  const shown = shownReply.trim();
  if (!question) return shown.slice(0, 1600);
  const refersToExercise = hasAttachment ||
    /拆解我选中|拆解第\s*\d+\s*页|拆解当前小节|(?:selected|attached|first) problem/i.test(question);
  if (!refersToExercise || !shown) return question.slice(0, 6000);
  return [question.slice(0, 4000), shown.slice(0, 1600)].join("\n\n");
}

export function dispatchOpenCustomLecture(detail: OpenCustomLectureDetail): void {
  if (typeof window === "undefined") return;
  if (!hostListenerActive) {
    queuePendingCustomLecture(detail);
  }
  window.dispatchEvent(
    new CustomEvent<OpenCustomLectureDetail>(CUSTOM_LECTURE_OPEN_EVENT, {
      detail,
    }),
  );
}

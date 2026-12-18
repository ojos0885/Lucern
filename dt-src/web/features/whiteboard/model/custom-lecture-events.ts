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

export function isCustomLectureHostActive(): boolean {
  return hostListenerActive;
}

export function setCustomLectureHostActive(active: boolean): void {
  hostListenerActive = active;
}

export function queuePendingCustomLecture(detail: OpenCustomLectureDetail): void {
  pendingDetail = { ...detail };
}

export function consumePendingCustomLecture(): OpenCustomLectureDetail | null {
  const next = pendingDetail;
  pendingDetail = null;
  return next;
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

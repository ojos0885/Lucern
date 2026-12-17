import type {
  FeynmanEntrySource,
  FeynmanRubricResponse,
} from "./feynman-client";

export const FEYNMAN_RUBRIC_OPEN_EVENT = "lucern:open-feynman-rubric";

export interface OpenFeynmanRubricDetail {
  conceptTitle: string;
  conceptSummary?: string;
  keyPoints?: string[];
  sourceContext?: string;
  familiarDomain?: string;
  entrySource?: FeynmanEntrySource;
  pathId?: string;
  kcId?: string;
  entryId?: number;
  materialId?: string;
  workspaceId?: string;
  sessionId?: string;
  initialDraft?: string;
  onPromoted?: (response: FeynmanRubricResponse) => void;
}

let pendingOpenDetail: OpenFeynmanRubricDetail | null = null;
let hostListenerActive = false;

export function setFeynmanHostListenerActive(active: boolean): void {
  hostListenerActive = active;
}

export function isFeynmanHostListenerActive(): boolean {
  return hostListenerActive;
}

export function queuePendingFeynmanRubric(detail: OpenFeynmanRubricDetail): void {
  if (!detail || typeof detail.conceptTitle !== "string" || !detail.conceptTitle.trim()) {
    return;
  }
  pendingOpenDetail = { ...detail };
}

export function consumePendingFeynmanRubric(): OpenFeynmanRubricDetail | null {
  const next = pendingOpenDetail;
  pendingOpenDetail = null;
  return next;
}

export function clearPendingFeynmanRubric(): void {
  pendingOpenDetail = null;
}

export function dispatchOpenFeynmanRubric(
  detail: OpenFeynmanRubricDetail,
): void {
  if (typeof window === "undefined") return;
  if (!hostListenerActive) {
    queuePendingFeynmanRubric(detail);
  }
  window.dispatchEvent(
    new CustomEvent<OpenFeynmanRubricDetail>(FEYNMAN_RUBRIC_OPEN_EVENT, {
      detail,
    }),
  );
}

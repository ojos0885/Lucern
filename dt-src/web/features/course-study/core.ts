import { READING_MATERIALS } from "@/lib/learning-routes";
import { scopedUrl } from "@/lib/workspace-scope";
import { isApiError } from "@/shared/api/errors";
import type { TFunction } from "i18next";
import type { Material, Selection, StudyLink } from "./api";

export const roles = ["lecture", "textbook", "paper", "assignment", "solution", "rubric"] as const;

export function sourceTitle(t: TFunction, row: Pick<Material, "unit">, n: number) {
  switch (row.unit) {
    case "slide": return t("study.slide", { n });
    case "page": return t("study.page", { n });
    default: return t("study.section", { n });
  }
}

export function courseLink({ material_id, revision, role, year }: StudyLink): StudyLink {
  return { material_id, revision, role, year: role === "paper" ? year ?? null : null };
}

export function selection({ material_id, revision }: StudyLink | Selection, locator?: number, quote?: string): Selection {
  return { material_id, revision, ...(locator ? { locator } : {}), ...(quote ? { quote } : {}) };
}

export function sourceKey(source: Selection) {
  return JSON.stringify([source.material_id, source.revision, source.locator ?? null]);
}

export function readerUrl({ material_id, locator }: Selection, workspaceId: string) {
  // Keep selected passages and the learner's question out of history and URLs.
  const query = new URLSearchParams({ material: material_id, unit: String(locator ?? 1) });
  return scopedUrl(`${READING_MATERIALS}?${query}`, workspaceId);
}

export function studyError(error: unknown, fallback = "study.failed") {
  if (!isApiError(error)) return fallback;
  switch (error.message) {
    case "question_on_hold": return "study.held";
    case "check_question_only": return "study.needsClean";
    case "figure_unavailable": return "study.noFigure";
    case "attempt_closed": return "study.closed";
    case "empty_answer": return "study.needAnswer";
    case "variant_unavailable": return "study.unsupported";
    case "strict_lock": return "study.locked";
    case "independent_attempt": return "study.independent";
    case "plan_changed": return "study.planChanged";
    case "lesson_changed": return "study.lessonChanged";
    case "version_conflict": return "study.conflict";
    case "selection_not_found": return "study.badQuote";
    case "duplicate_question": return "study.issue.duplicate";
    case "paper_needs_split": return "study.splitFile";
    case "invalid_parent": case "invalid_prerequisite": return "study.orderInvalid";
    case "paper_format": return "study.paperFormat";
    case "wrong_reference_role": return "study.wrongRole";
    case "outline_unavailable": return "study.outlineHeld";
    case "lookup_not_started": return "study.notReceived";
    case "lookup_interrupted": return "study.interrupted";
    case "lookup_pending": return "study.pending";
    case "source_changed": return "study.changed";
    case "plan_instruction_unrecognized": case "plan_instruction_empty": return "v130Playbook.nlError";
    case "course_not_found": return "Course not found";
  }
  if (error.status === 403) return "study.denied";
  if (error.status === 409) return "study.conflict";
  if (error.status === 422) return "study.checkInput";
  return fallback;
}

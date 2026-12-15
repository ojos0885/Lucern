import type { components } from "@/contracts/generated/api";
import { apiRequest } from "@/shared/api/typed-client";

export type Schema = components["schemas"];
export type StudyView = Schema["CourseStudyView"];
export type StudyLink = Schema["StudyLink"];
export type Material = Schema["StudyMaterial"];
export type Selection = Schema["StudySelection"];
export type Citation = Schema["StudyCitation"];
export type Lesson = Schema["StudyLesson"];
export type Note = Schema["StudyNote"];
export type Scope = { courseId: string; workspaceId: string };
export type Mode = "reading" | "playbook" | "exam";

export function courseParams({ courseId, workspaceId }: Scope) {
  return { workspaceId, path: { course_id: courseId } };
}

export function getStudy(scope: Scope, signal?: AbortSignal, overview = false) {
  return apiRequest("get", "/api/courses/{course_id}/study", {
    ...courseParams(scope), cache: "no-store", signal,
    ...(overview ? { query: { overview } } : {}),
  });
}

export function saveLinks(scope: Scope, body: Schema["PutStudySettings"]) {
  return apiRequest("put", "/api/courses/{course_id}/study", {
    ...courseParams(scope), body,
  });
}

export function consult(scope: Scope, body: Schema["StudyConsultation"], signal: AbortSignal, recoverOnly = false) {
  return apiRequest("post", "/api/courses/{course_id}/study/consult", {
    ...courseParams(scope), body, signal, timeoutMs: 75_000,
    ...(recoverOnly ? {query:{recover_only:true}} : {}),
  });
}

export function saveNote(scope: Scope, body: Schema["SaveStudyNote"]) {
  return apiRequest("post", "/api/courses/{course_id}/study/notes", {
    ...courseParams(scope), body,
  });
}

export function previewOutline(scope: Scope, body: Schema["ProposeStudyOutline"], signal: AbortSignal) {
  return apiRequest("post", "/api/courses/{course_id}/study/outline/preview", {
    ...courseParams(scope), body, signal,
  });
}

export function confirmOutline(scope: Scope, body: Schema["ConfirmStudyOutline"]) {
  return apiRequest("post", "/api/courses/{course_id}/study/outline/confirm", {
    ...courseParams(scope), body,
  });
}

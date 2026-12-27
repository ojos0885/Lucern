export type ReviewTab = "today" | "diagnosis" | "history" | "bank" | "calc300";

export type ReviewPracticeMode = "interleaved" | "targeted";

export type ReviewGradeBand =
  | "junior_high"
  | "high_school"
  | "university"
  | "custom";

export interface ReviewScope {
  tab: ReviewTab;
  gradeBand: ReviewGradeBand | "";
  subjectId: string;
  moduleId: string;
  kcId: string;
  misconceptionCode: string;
  courseId: string;
  materialId: string;
  questionId: number | null;
  sessionRunId: string;
  workspace: string;
  uncategorized: boolean;
  calcLevel?: number | null;
  calcTrack?: "M1" | "M2" | "M3";
  directorSessionId?: string;
  directorItemId?: string;
}

export const EMPTY_REVIEW_SCOPE: ReviewScope = {
  tab: "today",
  gradeBand: "",
  subjectId: "",
  moduleId: "",
  kcId: "",
  misconceptionCode: "",
  courseId: "",
  materialId: "",
  questionId: null,
  sessionRunId: "",
  workspace: "*",
  uncategorized: false,
  calcLevel: null,
  directorSessionId: "",
  directorItemId: "",
};

export const VALID_REVIEW_TABS: readonly ReviewTab[] = [
  "today",
  "diagnosis",
  "history",
  "bank",
  "calc300",
];

export const STEM_GRADE_BAND_ORDER: readonly Exclude<ReviewGradeBand, "custom">[] = [
  "junior_high",
  "high_school",
  "university",
];

export const STEM_SUBJECT_IDS = new Set([
  "j_math",
  "j_phys",
  "j_chem",
  "h_math",
  "h_phys",
  "h_chem",
  "h_bio",
  "u_calc",
  "u_linalg",
  "u_prob",
]);

export function isStemSubjectId(subjectId: string): boolean {
  return STEM_SUBJECT_IDS.has(subjectId.trim());
}

export function isValidGradeBand(value: string): value is ReviewGradeBand {
  return (
    value === "junior_high" ||
    value === "high_school" ||
    value === "university" ||
    value === "custom"
  );
}

export function isValidReviewTab(value: string): value is ReviewTab {
  return (
    value === "today" ||
    value === "diagnosis" ||
    value === "history" ||
    value === "bank" ||
    value === "calc300"
  );
}

export interface SearchParamsLike {
  get(name: string): string | null;
  has(name: string): boolean;
  toString(): string;
}

export function parseReviewScopeFromSearchParams(
  search: SearchParamsLike,
): ReviewScope {
  const rawTab = (search.get("tab") ?? "").trim();
  const rawGrade = (search.get("grade") ?? "").trim();
  const rawSubject = (search.get("subject") ?? "").trim();
  const rawModule = (search.get("module") ?? "").trim();
  const rawKc = (search.get("kc") ?? "").trim();
  const rawMisconception = (search.get("misconception") ?? "").trim();
  const rawCourse = (search.get("course") ?? "").trim();
  const rawMaterial = (search.get("material") ?? "").trim();
  const rawRun = (search.get("run") ?? "").trim();
  const rawQuestion = Number(search.get("question") ?? "");
  const questionId =
    Number.isSafeInteger(rawQuestion) && rawQuestion > 0 ? rawQuestion : null;
  const rawLevel = Number(search.get("level") ?? "");
  const calcLevel =
    Number.isSafeInteger(rawLevel) && rawLevel > 0 ? rawLevel : null;
  const rawTrack = search.get("track");
  const rawDirector = (search.get("director") ?? "").trim();
  const rawItem = (search.get("item") ?? "").trim();

  const rawWorkspace = search.has("workspace")
    ? (search.get("workspace") ?? "").trim()
    : "*";
  const uncategorized =
    search.get("uncategorized") === "1" ||
    rawSubject === "__uncategorized__" ||
    (rawGrade === "custom" && rawSubject === "" && search.get("uncategorized") === "1");

  let tab: ReviewTab = "today";
  if (isValidReviewTab(rawTab)) {
    tab = rawTab;
  } else if (rawCourse && !search.has("tab")) {
    tab = "bank";
  } else if (rawRun && !search.has("tab")) {
    tab = "history";
  } else if (calcLevel !== null && !search.has("tab")) {
    tab = "calc300";
  }

  return {
    tab,
    gradeBand: isValidGradeBand(rawGrade) ? rawGrade : "",
    subjectId: rawSubject === "__uncategorized__" ? "" : rawSubject,
    moduleId: rawModule,
    kcId: rawKc,
    misconceptionCode: rawMisconception,
    courseId: rawCourse,
    materialId: rawMaterial,
    questionId,
    sessionRunId: rawRun,
    workspace: rawWorkspace,
    uncategorized,
    calcLevel,
    ...(tab === "calc300" && (rawTrack === "M1" || rawTrack === "M2" || rawTrack === "M3")
      ? { calcTrack: rawTrack } : {}),
    directorSessionId: rawDirector,
    directorItemId: rawItem,
  };
}

const MANAGED_QUERY_KEYS = new Set([
  "tab",
  "grade",
  "subject",
  "module",
  "kc",
  "misconception",
  "course",
  "material",
  "question",
  "run",
  "workspace",
  "uncategorized",
  "level",
  "track",
  "director",
  "item",
]);

export function encodeReviewScopeToSearchParams(
  scope: Partial<ReviewScope>,
  base?: SearchParamsLike,
): URLSearchParams {
  const params = new URLSearchParams(base ? base.toString() : "");
  for (const key of MANAGED_QUERY_KEYS) {
    params.delete(key);
  }
  if (scope.tab && scope.tab !== "today") {
    params.set("tab", scope.tab);
  }
  if (scope.gradeBand) {
    params.set("grade", scope.gradeBand);
  }
  if (scope.subjectId) {
    params.set("subject", scope.subjectId);
  }
  if (scope.uncategorized) {
    params.set("uncategorized", "1");
    if (!scope.gradeBand) params.set("grade", "custom");
  }
  if (scope.moduleId) {
    params.set("module", scope.moduleId);
  }
  if (scope.kcId) {
    params.set("kc", scope.kcId);
  }
  if (scope.misconceptionCode) {
    params.set("misconception", scope.misconceptionCode);
  }
  if (scope.courseId) {
    params.set("course", scope.courseId);
  }
  if (scope.materialId) {
    params.set("material", scope.materialId);
  }
  if (typeof scope.questionId === "number" && scope.questionId > 0) {
    params.set("question", String(scope.questionId));
  }
  if (scope.sessionRunId) {
    params.set("run", scope.sessionRunId);
  }
  if (
    typeof scope.calcLevel === "number" &&
    Number.isSafeInteger(scope.calcLevel) &&
    scope.calcLevel > 0
  ) {
    params.set("level", String(scope.calcLevel));
  }
  if (scope.tab === "calc300" && scope.calcTrack) {
    params.set("track", scope.calcTrack);
  }
  if (scope.directorSessionId) {
    params.set("director", scope.directorSessionId);
  }
  if (scope.directorItemId) {
    params.set("item", scope.directorItemId);
  }
  if (scope.workspace === "") {
    params.set("workspace", "");
  } else if (scope.workspace && scope.workspace !== "*") {
    params.set("workspace", scope.workspace);
  }
  return params;
}

export function hasNarrowReviewScope(scope: ReviewScope): boolean {
  return Boolean(
    scope.gradeBand ||
      scope.subjectId ||
      scope.moduleId ||
      scope.kcId ||
      scope.misconceptionCode ||
      scope.courseId ||
      scope.materialId ||
      scope.uncategorized,
  );
}

export interface ApiScopeFilterParams {
  grade_band?: string;
  subject_id?: string;
  module_id?: string;
  kc_id?: string;
  misconception_code?: string;
  course_id?: string;
  material_id?: string;
}

export function toApiScopeFilterParams(
  scope: Pick<
    ReviewScope,
    | "gradeBand"
    | "subjectId"
    | "moduleId"
    | "kcId"
    | "misconceptionCode"
    | "courseId"
    | "materialId"
    | "uncategorized"
  >,
): ApiScopeFilterParams {
  const out: ApiScopeFilterParams = {};
  if (scope.uncategorized) {
    out.grade_band = "custom";
    out.subject_id = "";
    return out;
  }
  if (scope.gradeBand) out.grade_band = scope.gradeBand;
  if (scope.subjectId) out.subject_id = scope.subjectId;
  if (scope.moduleId) out.module_id = scope.moduleId;
  if (scope.kcId) out.kc_id = scope.kcId;
  if (scope.misconceptionCode) out.misconception_code = scope.misconceptionCode;
  if (scope.courseId) out.course_id = scope.courseId;
  if (scope.materialId) out.material_id = scope.materialId;
  return out;
}

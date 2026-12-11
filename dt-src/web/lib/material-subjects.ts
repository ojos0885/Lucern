import { browserStorage } from "@/shared/storage";

export type MaterialSubjectId =
  | "j_math"
  | "h_math"
  | "u_calc"
  | "u_linalg"
  | "u_prob"
  | "j_phys"
  | "h_phys"
  | "physics_general"
  | "j_chem"
  | "h_chem"
  | "chemistry_general"
  | "h_bio"
  | "biology_general"
  | "math_general"
  | "general";

/** Backward-compatible alias for callers importing `MaterialSubject`. */
export type MaterialSubject = MaterialSubjectId;
export type MaterialSubjectSource =
  | "user_override"
  | "inferred"
  | "legacy_local_storage";

export const MATERIAL_SUBJECTS: readonly MaterialSubjectId[] = [
  "u_calc",
  "u_linalg",
  "u_prob",
  "h_math",
  "h_phys",
  "h_chem",
  "h_bio",
  "j_math",
  "j_phys",
  "j_chem",
  "math_general",
  "physics_general",
  "chemistry_general",
  "biology_general",
  "general",
] as const;

export interface MaterialSubjectGroup {
  id: "university" | "high" | "junior" | "general";
  labelKey: string;
  defaultLabel: string;
  subjects: readonly MaterialSubjectId[];
}

export const MATERIAL_SUBJECT_GROUPS: readonly MaterialSubjectGroup[] = [
  {
    id: "university",
    labelKey: "materialsLibrary.subjectGroup.university",
    defaultLabel: "University",
    subjects: ["u_calc", "u_linalg", "u_prob"],
  },
  {
    id: "high",
    labelKey: "materialsLibrary.subjectGroup.high",
    defaultLabel: "High School",
    subjects: ["h_math", "h_phys", "h_chem", "h_bio"],
  },
  {
    id: "junior",
    labelKey: "materialsLibrary.subjectGroup.junior",
    defaultLabel: "Junior High",
    subjects: ["j_math", "j_phys", "j_chem"],
  },
  {
    id: "general",
    labelKey: "materialsLibrary.subjectGroup.general",
    defaultLabel: "Broad & General",
    subjects: [
      "math_general",
      "physics_general",
      "chemistry_general",
      "biology_general",
      "general",
    ],
  },
] as const;

const SUBJECT_STORAGE_KEY = "dt.materials.subjectOverrides.v1";
const LEGACY_SUBJECT_STORAGE_KEY = "dt.materials.subjectByKb.v1";

export interface SubjectStyleMeta {
  labelKey: string;
  defaultLabel: string;
  badgeClass: string;
  iconBoxClass: string;
  dotClass: string;
}

export const SUBJECT_META: Record<MaterialSubjectId, SubjectStyleMeta> = {
  j_math: {
    labelKey: "materialsLibrary.subject.j_math",
    defaultLabel: "Junior Math",
    badgeClass: "bg-[var(--dt-subj-j-math-wash)] text-[var(--dt-subj-j-math)]",
    iconBoxClass: "bg-[var(--dt-subj-j-math-wash)] text-[var(--dt-subj-j-math)]",
    dotClass: "bg-[var(--dt-subj-j-math)]",
  },
  h_math: {
    labelKey: "materialsLibrary.subject.h_math",
    defaultLabel: "High School Math",
    badgeClass: "bg-[var(--dt-subj-h-math-wash)] text-[var(--dt-subj-h-math)]",
    iconBoxClass: "bg-[var(--dt-subj-h-math-wash)] text-[var(--dt-subj-h-math)]",
    dotClass: "bg-[var(--dt-subj-h-math)]",
  },
  u_calc: {
    labelKey: "materialsLibrary.subject.u_calc",
    defaultLabel: "Calculus",
    badgeClass: "bg-[var(--dt-subj-u-calc-wash)] text-[var(--dt-subj-u-calc)]",
    iconBoxClass: "bg-[var(--dt-subj-u-calc-wash)] text-[var(--dt-subj-u-calc)]",
    dotClass: "bg-[var(--dt-subj-u-calc)]",
  },
  u_linalg: {
    labelKey: "materialsLibrary.subject.u_linalg",
    defaultLabel: "Linear Algebra",
    badgeClass:
      "bg-[var(--dt-subj-u-linalg-wash)] text-[var(--dt-subj-u-linalg)]",
    iconBoxClass:
      "bg-[var(--dt-subj-u-linalg-wash)] text-[var(--dt-subj-u-linalg)]",
    dotClass: "bg-[var(--dt-subj-u-linalg)]",
  },
  u_prob: {
    labelKey: "materialsLibrary.subject.u_prob",
    defaultLabel: "Probability & Stats",
    badgeClass: "bg-[var(--dt-subj-u-prob-wash)] text-[var(--dt-subj-u-prob)]",
    iconBoxClass: "bg-[var(--dt-subj-u-prob-wash)] text-[var(--dt-subj-u-prob)]",
    dotClass: "bg-[var(--dt-subj-u-prob)]",
  },
  j_phys: {
    labelKey: "materialsLibrary.subject.j_phys",
    defaultLabel: "Junior Physics",
    badgeClass: "bg-[var(--dt-subj-j-phys-wash)] text-[var(--dt-subj-j-phys)]",
    iconBoxClass: "bg-[var(--dt-subj-j-phys-wash)] text-[var(--dt-subj-j-phys)]",
    dotClass: "bg-[var(--dt-subj-j-phys)]",
  },
  h_phys: {
    labelKey: "materialsLibrary.subject.h_phys",
    defaultLabel: "High School Physics",
    badgeClass: "bg-[var(--dt-subj-h-phys-wash)] text-[var(--dt-subj-h-phys)]",
    iconBoxClass: "bg-[var(--dt-subj-h-phys-wash)] text-[var(--dt-subj-h-phys)]",
    dotClass: "bg-[var(--dt-subj-h-phys)]",
  },
  physics_general: {
    labelKey: "materialsLibrary.subject.physics_general",
    defaultLabel: "Physics",
    badgeClass: "bg-[var(--dt-subj-h-phys-wash)] text-[var(--dt-subj-h-phys)]",
    iconBoxClass: "bg-[var(--dt-subj-h-phys-wash)] text-[var(--dt-subj-h-phys)]",
    dotClass: "bg-[var(--dt-subj-h-phys)]",
  },
  j_chem: {
    labelKey: "materialsLibrary.subject.j_chem",
    defaultLabel: "Junior Chemistry",
    badgeClass: "bg-[var(--dt-subj-j-chem-wash)] text-[var(--dt-subj-j-chem)]",
    iconBoxClass: "bg-[var(--dt-subj-j-chem-wash)] text-[var(--dt-subj-j-chem)]",
    dotClass: "bg-[var(--dt-subj-j-chem)]",
  },
  h_chem: {
    labelKey: "materialsLibrary.subject.h_chem",
    defaultLabel: "High School Chemistry",
    badgeClass: "bg-[var(--dt-subj-h-chem-wash)] text-[var(--dt-subj-h-chem)]",
    iconBoxClass: "bg-[var(--dt-subj-h-chem-wash)] text-[var(--dt-subj-h-chem)]",
    dotClass: "bg-[var(--dt-subj-h-chem)]",
  },
  chemistry_general: {
    labelKey: "materialsLibrary.subject.chemistry_general",
    defaultLabel: "Chemistry",
    badgeClass: "bg-[var(--dt-subj-h-chem-wash)] text-[var(--dt-subj-h-chem)]",
    iconBoxClass: "bg-[var(--dt-subj-h-chem-wash)] text-[var(--dt-subj-h-chem)]",
    dotClass: "bg-[var(--dt-subj-h-chem)]",
  },
  h_bio: {
    labelKey: "materialsLibrary.subject.h_bio",
    defaultLabel: "High School Biology",
    badgeClass: "bg-[var(--dt-subj-h-bio-wash)] text-[var(--dt-subj-h-bio)]",
    iconBoxClass: "bg-[var(--dt-subj-h-bio-wash)] text-[var(--dt-subj-h-bio)]",
    dotClass: "bg-[var(--dt-subj-h-bio)]",
  },
  biology_general: {
    labelKey: "materialsLibrary.subject.biology_general",
    defaultLabel: "Biology",
    badgeClass: "bg-[var(--dt-subj-h-bio-wash)] text-[var(--dt-subj-h-bio)]",
    iconBoxClass: "bg-[var(--dt-subj-h-bio-wash)] text-[var(--dt-subj-h-bio)]",
    dotClass: "bg-[var(--dt-subj-h-bio)]",
  },
  math_general: {
    labelKey: "materialsLibrary.subject.math_general",
    defaultLabel: "Math",
    badgeClass: "bg-[var(--dt-subj-h-math-wash)] text-[var(--dt-subj-h-math)]",
    iconBoxClass: "bg-[var(--dt-subj-h-math-wash)] text-[var(--dt-subj-h-math)]",
    dotClass: "bg-[var(--dt-subj-h-math)]",
  },
  general: {
    labelKey: "materialsLibrary.subject.general",
    defaultLabel: "General",
    badgeClass: "bg-[var(--dt-state-unseen-wash)] text-[var(--dt-state-unseen)]",
    iconBoxClass:
      "bg-[var(--dt-state-unseen-wash)] text-[var(--dt-state-unseen)]",
    dotClass: "bg-[var(--dt-state-unseen)]",
  },
};

const VALID_SUBJECT_SET = new Set<string>(MATERIAL_SUBJECTS);

const LEGACY_SUBJECT_MIGRATION: Record<string, MaterialSubjectId> = {
  math: "math_general",
  physics: "physics_general",
  chemistry: "chemistry_general",
  biology: "biology_general",
};

export function normalizeSubjectId(value: unknown): MaterialSubjectId | null {
  if (typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed) return null;
  if (VALID_SUBJECT_SET.has(trimmed)) return trimmed as MaterialSubjectId;
  return LEGACY_SUBJECT_MIGRATION[trimmed] ?? null;
}

export function isMaterialSubject(value: unknown): value is MaterialSubjectId {
  return typeof value === "string" && VALID_SUBJECT_SET.has(value);
}

function parseSubjectMap(
  raw: string | null,
): Record<string, MaterialSubjectId> {
  if (!raw) return {};
  try {
    const parsed = JSON.parse(raw) as Record<string, unknown>;
    if (!parsed || typeof parsed !== "object") return {};
    const out: Record<string, MaterialSubjectId> = {};
    for (const [key, val] of Object.entries(parsed)) {
      const normalized = normalizeSubjectId(val);
      if (normalized) out[key] = normalized;
    }
    return out;
  } catch {
    return {};
  }
}

export function readStoredSubjects(): Record<string, MaterialSubjectId> {
  const legacy = parseSubjectMap(
    browserStorage.readRaw("local", LEGACY_SUBJECT_STORAGE_KEY),
  );
  const current = parseSubjectMap(
    browserStorage.readRaw("local", SUBJECT_STORAGE_KEY),
  );
  return { ...legacy, ...current };
}

export function getStoredKbSubject(kbRef: string): MaterialSubjectId | null {
  const map = readStoredSubjects();
  return map[kbRef] ?? null;
}

export function setStoredKbSubject(
  kbRef: string,
  subject: MaterialSubjectId | string,
): void {
  const cleanRef = kbRef.trim();
  const normalized = normalizeSubjectId(subject);
  if (!cleanRef || !normalized) return;
  const current = readStoredSubjects();
  current[cleanRef] = normalized;
  browserStorage.writeRaw("local", SUBJECT_STORAGE_KEY, JSON.stringify(current));
}

// Tier 1: University sub-subjects & classic textbook anchors
const U_PROB_RE =
  /概率论|数理统计|概率统计|浙大|盛骤|probability|stochastic|statistics|casella|ross/i;
const U_CALC_RE =
  /高等数学|高数|微积分|数学分析|同济|常微分方程|复变函数|实变函数|calculus|real analysis|rudin|stewart/i;
const U_LINALG_RE =
  /线性代数|线代|矩阵论|高等代数|strang|居余马|linear algebra|matrix/i;

// Tier 2: Explicit Junior / High School tokens
const JUNIOR_LEVEL_RE = /初中|初一|初二|初三|七年级|八年级|九年级|中考/i;
const HIGH_LEVEL_RE =
  /高中|高一|高二|高三|必修|选择性必修|人教[AB]版|高考/i;
const J_PHYS_RE =
  /初中物理|初二物理|初三物理|八年级物理|九年级物理|中考物理/i;
const H_PHYS_RE = /高中物理|高一物理|高二物理|高三物理|高考物理/i;
const J_CHEM_RE = /初中化学|初三化学|九年级化学|中考化学/i;
const H_CHEM_RE = /高中化学|高一化学|高二化学|高三化学|高考化学/i;
const H_BIO_RE =
  /高中生物|初中生物|生物学|分子与细胞|遗传与进化|biology/i;
const J_MATH_EXPLICIT_RE =
  /初中数学|初一数学|初二数学|初三数学|七年级数学|八年级数学|九年级数学|中考数学/i;
const H_MATH_EXPLICIT_RE =
  /高中数学|高一数学|高二数学|高三数学|人教[AB]版.*数学|高考数学/i;
const J_MATH_BARE_RE = /初一|初二|初三/i;
const H_MATH_BARE_RE = /高一|高二|高三|必修|选择性必修/i;

// Tier 3: Broad subject fallbacks
const MATH_GENERAL_RE =
  /math|algebra|geom|geometry|trig|数学|几何|函数|代数|方程|不等式/i;
const PHYSICS_GENERAL_RE =
  /phys|mechanic|electromagnet|optic|thermo|quantum|kinematic|circuit|物理|力学|电磁|光学|热学|相对论|动能|电路|磁场|压强/i;
const CHEMISTRY_GENERAL_RE =
  /chem|organic|inorganic|molecul|reaction|stoich|acid|化学|有机|无机|反应|分子|酸碱|氧化|元素|化学键/i;
const BIOLOGY_GENERAL_RE =
  /bio|cell|genetic|ecolog|anatom|enzyme|protein|生物|细胞|遗传|生态|基因|代谢|光合|呼吸作用|孟德尔/i;

export function inferMaterialSubject(
  kbName: string,
  filenames: readonly string[] = [],
): MaterialSubjectId {
  const haystack = [kbName, ...filenames].join(" ");
  // Tier 1: University sub-subjects & classic textbook anchors
  if (U_PROB_RE.test(haystack)) return "u_prob";
  if (U_CALC_RE.test(haystack)) return "u_calc";
  if (U_LINALG_RE.test(haystack)) return "u_linalg";
  // Tier 2a: Explicit non-math subject + junior/high cues (any token order)
  if (J_PHYS_RE.test(haystack) || (/物理/.test(haystack) && JUNIOR_LEVEL_RE.test(haystack))) {
    return "j_phys";
  }
  if (H_PHYS_RE.test(haystack) || (/物理/.test(haystack) && HIGH_LEVEL_RE.test(haystack))) {
    return "h_phys";
  }
  if (J_CHEM_RE.test(haystack) || (/化学/.test(haystack) && JUNIOR_LEVEL_RE.test(haystack))) {
    return "j_chem";
  }
  if (H_CHEM_RE.test(haystack) || (/化学/.test(haystack) && HIGH_LEVEL_RE.test(haystack))) {
    return "h_chem";
  }
  if (H_BIO_RE.test(haystack) || (/生物/.test(haystack) && (JUNIOR_LEVEL_RE.test(haystack) || HIGH_LEVEL_RE.test(haystack)))) {
    return "h_bio";
  }
  // Tier 2b: Explicit math + junior/high cues, then bare grade/curriculum fallbacks
  if (J_MATH_EXPLICIT_RE.test(haystack) || (/数学/.test(haystack) && JUNIOR_LEVEL_RE.test(haystack))) {
    return "j_math";
  }
  if (H_MATH_EXPLICIT_RE.test(haystack) || (/数学/.test(haystack) && HIGH_LEVEL_RE.test(haystack))) {
    return "h_math";
  }
  if (J_MATH_BARE_RE.test(haystack)) return "j_math";
  if (H_MATH_BARE_RE.test(haystack)) return "h_math";
  // Tier 3: Broad subject fallbacks
  if (MATH_GENERAL_RE.test(haystack)) return "math_general";
  if (PHYSICS_GENERAL_RE.test(haystack)) return "physics_general";
  if (CHEMISTRY_GENERAL_RE.test(haystack)) return "chemistry_general";
  if (BIOLOGY_GENERAL_RE.test(haystack)) return "biology_general";
  // Tier 4
  return "general";
}

export function resolveKbSubject(
  kbRef: string,
  kbName: string,
  filenames: readonly string[] = [],
  metadataSubjectId?: unknown,
): MaterialSubjectId {
  const fromMetadata = normalizeSubjectId(metadataSubjectId);
  if (fromMetadata) return fromMetadata;
  return (
    getStoredKbSubject(kbRef) ??
    getStoredKbSubject(kbName) ??
    inferMaterialSubject(kbName, filenames)
  );
}

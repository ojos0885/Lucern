export type StemGradeBand = "junior_high" | "high_school" | "university";

export type StemDomainCategory = "math" | "physics" | "chemistry" | "biology";

export interface StemSubjectCatalogItem {
  subjectId:
    | "j_math"
    | "j_phys"
    | "j_chem"
    | "h_math"
    | "h_phys"
    | "h_chem"
    | "h_bio"
    | "u_calc"
    | "u_linalg"
    | "u_prob";
  gradeBand: StemGradeBand;
  category: StemDomainCategory;
  nameZh: string;
  nameEn: string;
  moduleCount: number;
  kcCount: number;
  previewZh: string;
  previewEn: string;
}

export interface StemGradeBandInfo {
  id: StemGradeBand;
  labelKey: string;
  defaultLabelEn: string;
  defaultLabelZh: string;
}

export const STEM_GRADE_BANDS: readonly StemGradeBandInfo[] = [
  {
    id: "junior_high",
    labelKey: "pedagogy.stem.band.junior_high",
    defaultLabelEn: "Junior High",
    defaultLabelZh: "初中阶段",
  },
  {
    id: "high_school",
    labelKey: "pedagogy.stem.band.high_school",
    defaultLabelEn: "High School",
    defaultLabelZh: "高中阶段",
  },
  {
    id: "university",
    labelKey: "pedagogy.stem.band.university",
    defaultLabelEn: "University",
    defaultLabelZh: "大学阶段",
  },
] as const;

export const STEM_ATLAS_SUBJECTS: readonly StemSubjectCatalogItem[] = [
  {
    subjectId: "j_math",
    gradeBand: "junior_high",
    category: "math",
    nameZh: "初中数学",
    nameEn: "Junior High Mathematics",
    moduleCount: 14,
    kcCount: 448,
    previewZh: "有理数与整式 · 因式分解与分式 · 全等相似几何与二次函数",
    previewEn: "Rational numbers · Factorization · Congruence, similarity & quadratics",
  },
  {
    subjectId: "j_phys",
    gradeBand: "junior_high",
    category: "physics",
    nameZh: "初中物理",
    nameEn: "Junior High Physics",
    moduleCount: 12,
    kcCount: 380,
    previewZh: "声光热与透镜成像 · 力学压强浮力功 · 欧姆定律与电功率",
    previewEn: "Motion, optics & thermal states · Pressure, buoyancy & Ohm's law",
  },
  {
    subjectId: "j_chem",
    gradeBand: "junior_high",
    category: "chemistry",
    nameZh: "初中化学",
    nameEn: "Junior High Chemistry",
    moduleCount: 10,
    kcCount: 272,
    previewZh: "物质变化与实验规范 · 质量守恒与化学方程式 · 金属酸碱盐",
    previewEn: "Matter & lab basics · Mass conservation & equations · Metals, acids & salts",
  },
  {
    subjectId: "h_math",
    gradeBand: "high_school",
    category: "math",
    nameZh: "高中数学",
    nameEn: "Senior High Mathematics",
    moduleCount: 14,
    kcCount: 454,
    previewZh: "集合函数与三角向量 · 复数立几与解析几何 · 数列导数与概率统计",
    previewEn: "Functions, trig & vectors · Complex numbers, 3D & conics · Sequences, derivatives & stats",
  },
  {
    subjectId: "h_phys",
    gradeBand: "high_school",
    category: "physics",
    nameZh: "高中物理",
    nameEn: "Senior High Physics",
    moduleCount: 13,
    kcCount: 435,
    previewZh: "运动牛顿功能与动量 · 静电场电路与电磁感应 · 振动波光学热学与近代物理",
    previewEn: "Mechanics, energy & momentum · Fields, circuits & EM induction · Waves, optics, thermo & modern",
  },
  {
    subjectId: "h_chem",
    gradeBand: "high_school",
    category: "chemistry",
    nameZh: "高中化学",
    nameEn: "Senior High Chemistry",
    moduleCount: 13,
    kcCount: 424,
    previewZh: "物质分类离子与氧化还原 · 元素周期与晶体结构 · 平衡电解质电化学与有机合成",
    previewEn: "Stoichiometry & redox · Periodic law & crystals · Equilibrium, electrochem & organic synthesis",
  },
  {
    subjectId: "h_bio",
    gradeBand: "high_school",
    category: "biology",
    nameZh: "高中生物",
    nameEn: "Senior High Biology",
    moduleCount: 12,
    kcCount: 379,
    previewZh: "细胞代谢呼吸光合 · 遗传定律伴性与中心法则 · 稳态调节生态与生物工程",
    previewEn: "Cell metabolism & photosynthesis · Genetics & central dogma · Homeostasis, ecology & biotech",
  },
  {
    subjectId: "u_calc",
    gradeBand: "university",
    category: "math",
    nameZh: "大学微积分/高等数学",
    nameEn: "University Calculus",
    moduleCount: 12,
    kcCount: 469,
    previewZh: "函数极限与一元微积分 · 微分方程与空间解析几何 · 多元微积分与无穷级数",
    previewEn: "Limits, derivatives & single-variable integrals · ODEs & 3D geometry · Multivariable calculus & series",
  },
  {
    subjectId: "u_linalg",
    gradeBand: "university",
    category: "math",
    nameZh: "大学线性代数",
    nameEn: "University Linear Algebra",
    moduleCount: 10,
    kcCount: 356,
    previewZh: "行列式矩阵与初等变换 · 向量相关性与线性方程组 · 特征值二次型与正交化",
    previewEn: "Determinants, matrices & rank · Vector spaces & linear systems · Eigenvalues, quadratic forms & orthogonality",
  },
  {
    subjectId: "u_prob",
    gradeBand: "university",
    category: "math",
    nameZh: "大学概率论与数理统计",
    nameEn: "University Probability & Statistics",
    moduleCount: 11,
    kcCount: 375,
    previewZh: "条件概率与多维分布 · 数字特征与极限定理 · 参数估计置信区间假设检验与回归",
    previewEn: "Probability, distributions & moments · Limit theorems · Estimation, confidence intervals, testing & regression",
  },
] as const;

export const STEM_ATLAS_TOTAL_MODULES = STEM_ATLAS_SUBJECTS.reduce(
  (sum, item) => sum + item.moduleCount,
  0,
);

export const STEM_ATLAS_TOTAL_KCS = STEM_ATLAS_SUBJECTS.reduce(
  (sum, item) => sum + item.kcCount,
  0,
);

export function findStemAtlasSubject(
  subjectId: string | null | undefined,
): StemSubjectCatalogItem | undefined {
  const clean = (subjectId ?? "").trim();
  if (!clean) return undefined;
  return STEM_ATLAS_SUBJECTS.find((item) => item.subjectId === clean);
}

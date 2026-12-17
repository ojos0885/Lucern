"use client";

import { useId, useMemo, useState, type CSSProperties } from "react";
import { InlineMathText } from "./InlineMathText";
import {
  AlertTriangle,
  Atom,
  BarChart3,
  CheckCircle2,
  ChevronDown,
  Dna,
  FlaskConical,
  Sigma,
} from "lucide-react";
import { useTranslation } from "react-i18next";

export type StemSubjectId =
  | "j_math"
  | "h_math"
  | "u_calc"
  | "u_linalg"
  | "u_prob"
  | "j_phys"
  | "h_phys"
  | "j_chem"
  | "h_chem"
  | "h_bio";

export type VerificationSurface = "chat" | "whiteboard" | "practice" | "reading";

export type VerificationEngineType =
  | "sympy_symbolic"
  | "physics_dimensional"
  | "chem_stoichiometry"
  | "prob_exact"
  | "bio_genetics";

export interface VerifiedQuantityItem {
  label: string;
  value: string;
  unit?: string;
  exact?: string;
}

export interface VerificationStepItem {
  index?: number;
  title: string;
  detail?: string;
  result?: string;
}

export interface TenSubjectVerificationSummary {
  subject_id: StemSubjectId;
  subject_label_zh?: string;
  subject_label_en?: string;
  subject_label?: string;
  engine_type: VerificationEngineType;
  engine_label_zh?: string;
  engine_label_en?: string;
  engine_label?: string;
  surface?: VerificationSurface;
  verified: boolean;
  elapsed_ms?: number | null;
  token_var?: string;
  token_wash_var?: string;
  verified_quantities?: VerifiedQuantityItem[];
  steps?: VerificationStepItem[];
}

export interface SubjectBadgeMeta {
  subjectId: StemSubjectId;
  labelKey: string;
  defaultZh: string;
  defaultEn: string;
  engineType: VerificationEngineType;
  tokenVar: string;
  tokenWashVar: string;
}

export const TEN_SUBJECT_VERIFIER_META: Record<StemSubjectId, SubjectBadgeMeta> = {
  j_math: {
    subjectId: "j_math",
    labelKey: "boost6c.badge.subject.j_math",
    defaultZh: "初中数学",
    defaultEn: "Junior Math",
    engineType: "sympy_symbolic",
    tokenVar: "--dt-subj-j-math",
    tokenWashVar: "--dt-subj-j-math-wash",
  },
  h_math: {
    subjectId: "h_math",
    labelKey: "boost6c.badge.subject.h_math",
    defaultZh: "高中数学",
    defaultEn: "High School Math",
    engineType: "sympy_symbolic",
    tokenVar: "--dt-subj-h-math",
    tokenWashVar: "--dt-subj-h-math-wash",
  },
  u_calc: {
    subjectId: "u_calc",
    labelKey: "boost6c.badge.subject.u_calc",
    defaultZh: "大学微积分",
    defaultEn: "University Calculus",
    engineType: "sympy_symbolic",
    tokenVar: "--dt-subj-u-calc",
    tokenWashVar: "--dt-subj-u-calc-wash",
  },
  u_linalg: {
    subjectId: "u_linalg",
    labelKey: "boost6c.badge.subject.u_linalg",
    defaultZh: "线性代数",
    defaultEn: "Linear Algebra",
    engineType: "sympy_symbolic",
    tokenVar: "--dt-subj-u-linalg",
    tokenWashVar: "--dt-subj-u-linalg-wash",
  },
  u_prob: {
    subjectId: "u_prob",
    labelKey: "boost6c.badge.subject.u_prob",
    defaultZh: "概率统计",
    defaultEn: "Probability & Statistics",
    engineType: "prob_exact",
    tokenVar: "--dt-subj-u-prob",
    tokenWashVar: "--dt-subj-u-prob-wash",
  },
  j_phys: {
    subjectId: "j_phys",
    labelKey: "boost6c.badge.subject.j_phys",
    defaultZh: "初中物理",
    defaultEn: "Junior Physics",
    engineType: "physics_dimensional",
    tokenVar: "--dt-subj-j-phys",
    tokenWashVar: "--dt-subj-j-phys-wash",
  },
  h_phys: {
    subjectId: "h_phys",
    labelKey: "boost6c.badge.subject.h_phys",
    defaultZh: "高中物理",
    defaultEn: "High School Physics",
    engineType: "physics_dimensional",
    tokenVar: "--dt-subj-h-phys",
    tokenWashVar: "--dt-subj-h-phys-wash",
  },
  j_chem: {
    subjectId: "j_chem",
    labelKey: "boost6c.badge.subject.j_chem",
    defaultZh: "初中化学",
    defaultEn: "Junior Chemistry",
    engineType: "chem_stoichiometry",
    tokenVar: "--dt-subj-j-chem",
    tokenWashVar: "--dt-subj-j-chem-wash",
  },
  h_chem: {
    subjectId: "h_chem",
    labelKey: "boost6c.badge.subject.h_chem",
    defaultZh: "高中化学",
    defaultEn: "High School Chemistry",
    engineType: "chem_stoichiometry",
    tokenVar: "--dt-subj-h-chem",
    tokenWashVar: "--dt-subj-h-chem-wash",
  },
  h_bio: {
    subjectId: "h_bio",
    labelKey: "boost6c.badge.subject.h_bio",
    defaultZh: "高中生物",
    defaultEn: "High School Biology",
    engineType: "bio_genetics",
    tokenVar: "--dt-subj-h-bio",
    tokenWashVar: "--dt-subj-h-bio-wash",
  },
};

const ENGINE_COPY: Record<
  VerificationEngineType,
  { key: string; zh: string; en: string }
> = {
  sympy_symbolic: {
    key: "boost6c.badge.engine.sympy_symbolic",
    zh: "SymPy 符号验算",
    en: "SymPy Symbolic",
  },
  physics_dimensional: {
    key: "boost6c.badge.engine.physics_dimensional",
    zh: "物理量纲验算",
    en: "Physics Dimensional",
  },
  chem_stoichiometry: {
    key: "boost6c.badge.engine.chem_stoichiometry",
    zh: "化学计量验算",
    en: "Chem Stoichiometry",
  },
  prob_exact: {
    key: "boost6c.badge.engine.prob_exact",
    zh: "概率精确验算",
    en: "Exact Probability",
  },
  bio_genetics: {
    key: "boost6c.badge.engine.bio_genetics",
    zh: "生物遗传验算",
    en: "Bio Genetics",
  },
};

const SURFACE_COPY: Record<
  VerificationSurface,
  { key: string; zh: string; en: string }
> = {
  chat: { key: "boost6c.badge.surface.chat", zh: "对话", en: "Chat" },
  whiteboard: {
    key: "boost6c.badge.surface.whiteboard",
    zh: "白板剧场",
    en: "Whiteboard",
  },
  practice: {
    key: "boost6c.badge.surface.practice",
    zh: "错题精练",
    en: "Practice",
  },
  reading: {
    key: "boost6c.badge.surface.reading",
    zh: "沉浸阅读",
    en: "Reading",
  },
};

function EngineGlyph({ engineType }: { engineType: VerificationEngineType }) {
  switch (engineType) {
    case "physics_dimensional":
      return <Atom size={12} className="shrink-0" aria-hidden="true" />;
    case "chem_stoichiometry":
      return <FlaskConical size={12} className="shrink-0" aria-hidden="true" />;
    case "prob_exact":
      return <BarChart3 size={12} className="shrink-0" aria-hidden="true" />;
    case "bio_genetics":
      return <Dna size={12} className="shrink-0" aria-hidden="true" />;
    default:
      return <Sigma size={12} className="shrink-0" aria-hidden="true" />;
  }
}

export interface DeterministicVerificationBadgeProps {
  subjectId?: StemSubjectId;
  surface?: VerificationSurface;
  engineType?: VerificationEngineType;
  verified?: boolean;
  elapsedMs?: number | null;
  verifiedQuantities?: VerifiedQuantityItem[];
  steps?: VerificationStepItem[];
  summary?: TenSubjectVerificationSummary | null;
  defaultOpen?: boolean;
  compact?: boolean;
  className?: string;
}

function formatBadgeQuantityValue(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) return "";
  if (trimmed.includes("$") || trimmed.includes("\\(") || trimmed.includes("\\[")) {
    return trimmed;
  }
  if (/\\[A-Za-z]+|\^\{|_\{/.test(trimmed)) {
    return `$${trimmed}$`;
  }
  return trimmed;
}

export function DeterministicVerificationBadge({
  subjectId,
  surface,
  engineType,
  verified,
  elapsedMs,
  verifiedQuantities,
  steps,
  summary,
  defaultOpen = false,
  compact = false,
  className = "",
}: DeterministicVerificationBadgeProps) {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();
  const isEn = (i18n.language || "zh").toLowerCase().startsWith("en");

  const resolved = useMemo(() => {
    const rawSubj = subjectId ?? summary?.subject_id ?? "h_math";
    const meta =
      TEN_SUBJECT_VERIFIER_META[rawSubj] ?? TEN_SUBJECT_VERIFIER_META.h_math;
    const effEngine: VerificationEngineType =
      engineType ?? summary?.engine_type ?? meta.engineType;
    const effSurface: VerificationSurface =
      surface ?? summary?.surface ?? "whiteboard";
    const effVerified =
      typeof verified === "boolean"
        ? verified
        : typeof summary?.verified === "boolean"
          ? summary.verified
          : true;
    const effElapsed =
      elapsedMs !== undefined ? elapsedMs : (summary?.elapsed_ms ?? null);
    const effQuantities =
      verifiedQuantities ?? summary?.verified_quantities ?? [];
    const effSteps = steps ?? summary?.steps ?? [];
    return {
      meta,
      engineType: effEngine,
      surface: effSurface,
      verified: effVerified,
      elapsedMs: effElapsed,
      quantities: effQuantities,
      steps: effSteps,
    };
  }, [
    elapsedMs,
    engineType,
    steps,
    subjectId,
    summary,
    surface,
    verified,
    verifiedQuantities,
  ]);

  const subjectLabel = t(resolved.meta.labelKey, {
    defaultValue: isEn ? resolved.meta.defaultEn : resolved.meta.defaultZh,
  });
  const engineCopy =
    ENGINE_COPY[resolved.engineType] ?? ENGINE_COPY.sympy_symbolic;
  const engineLabel = t(engineCopy.key, {
    defaultValue: isEn ? engineCopy.en : engineCopy.zh,
  });
  const canUseSummaryEngineLabel =
    !engineType ||
    resolved.engineType === summary?.engine_type ||
    !(resolved.engineType in ENGINE_COPY);
  const detailEngineLabel =
    (canUseSummaryEngineLabel
      ? (isEn ? summary?.engine_label_en : summary?.engine_label_zh) ||
        summary?.engine_label
      : "") || engineLabel;
  const surfaceCopy =
    SURFACE_COPY[resolved.surface] ?? SURFACE_COPY.whiteboard;
  const surfaceLabel = t(surfaceCopy.key, {
    defaultValue: isEn ? surfaceCopy.en : surfaceCopy.zh,
  });
  const statusLabel = resolved.verified
    ? t("boost6c.badge.verified", { defaultValue: isEn ? "Verified" : "已验算" })
    : t("boost6c.badge.unverified", {
        defaultValue: isEn ? "Unverified" : "待复核",
      });

  const badgeText = compact
    ? `${subjectLabel} · ${statusLabel}`
    : `${subjectLabel} · ${engineLabel} · ${statusLabel}`;

  const subjectChipStyle: CSSProperties = {
    color: `var(${resolved.meta.tokenVar})`,
    backgroundColor: `var(${resolved.meta.tokenWashVar})`,
  };

  const triggerToneClasses = resolved.verified
    ? "border-success/35 bg-success-surface text-success-foreground hover:border-success/55"
    : "border-warning/35 bg-warning-surface text-warning-foreground hover:border-warning/55";

  return (
    <div
      data-testid="deterministic-verification-badge"
      data-subject-id={resolved.meta.subjectId}
      data-surface={resolved.surface}
      data-engine-type={resolved.engineType}
      data-verified={resolved.verified ? "true" : "false"}
      className={`inline-block max-w-full ${className}`}
    >
      <button
        type="button"
        data-testid="deterministic-verification-trigger"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={badgeText}
        onClick={() => setOpen((prev) => !prev)}
        className={`inline-flex min-h-7 max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors duration-150 motion-reduce:transition-none focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${triggerToneClasses}`}
      >
        {resolved.verified ? (
          <CheckCircle2
            size={13}
            className="shrink-0 text-[var(--success)]"
            aria-hidden="true"
          />
        ) : (
          <AlertTriangle
            size={13}
            className="shrink-0 text-[var(--warning)]"
            aria-hidden="true"
          />
        )}
        <EngineGlyph engineType={resolved.engineType} />
        <span className="truncate">{badgeText}</span>
        {typeof resolved.elapsedMs === "number" &&
        Number.isFinite(resolved.elapsedMs) &&
        resolved.elapsedMs >= 0 ? (
          <span className="shrink-0 font-mono text-xs tabular-nums opacity-80">
            {`${Math.round(resolved.elapsedMs)}ms`}
          </span>
        ) : null}
        <ChevronDown
          size={12}
          aria-hidden="true"
          className={`shrink-0 transition-transform duration-150 motion-reduce:transition-none ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>

      {open ? (
        <div
          id={panelId}
          role="region"
          aria-label={`${subjectLabel} ${engineLabel}`}
          data-testid="deterministic-verification-details"
          className="mt-2 max-w-[min(92vw,540px)] space-y-2.5 overflow-x-auto rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3 text-xs text-[var(--foreground)]"
        >
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] pb-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <span
                style={subjectChipStyle}
                className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold"
              >
                <EngineGlyph engineType={resolved.engineType} />
                <span>{subjectLabel}</span>
              </span>
              <span className="font-medium text-[var(--foreground-secondary)]">
                {detailEngineLabel}
              </span>
            </div>
            <span className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
              {surfaceLabel}
            </span>
          </div>

          {resolved.quantities.length > 0 ? (
            <div className="space-y-1.5">
              <div className="font-medium text-[var(--muted-foreground)]">
                {t("boost6c.badge.quantitiesTitle", {
                  defaultValue: isEn ? "Verified key quantities" : "已验算关键量",
                })}
              </div>
              <dl className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                {resolved.quantities.map((qty, idx) => {
                  const fullVal = `${qty.value}${
                    qty.unit && !qty.value.trim().endsWith(qty.unit.trim())
                      ? ` ${qty.unit}`
                      : ""
                  }`;
                  const formattedVal = formatBadgeQuantityValue(fullVal);
                  const hasMath =
                    formattedVal.includes("$") ||
                    formattedVal.includes("\\(") ||
                    formattedVal.includes("\\[");
                  return (
                    <div
                      key={`${qty.label}-${idx}`}
                      data-testid={`deterministic-quantity-${idx}`}
                      className="flex min-w-0 flex-wrap items-baseline justify-between gap-x-2 gap-y-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-1.5"
                    >
                      <dt className="shrink-0 text-[var(--muted-foreground)]">
                        {qty.label}
                      </dt>
                      <dd className="min-w-0 break-words font-mono font-semibold tabular-nums text-[var(--foreground)]">
                        {hasMath ? (
                          <InlineMathText text={formattedVal} />
                        ) : (
                          fullVal
                        )}
                      </dd>
                    </div>
                  );
                })}
              </dl>
            </div>
          ) : null}

          <div className="space-y-1.5">
            <div className="font-medium text-[var(--muted-foreground)]">
              {t("boost6c.badge.stepsTitle", {
                defaultValue: isEn
                  ? "Deterministic verification steps"
                  : "确定性验算过程",
              })}
            </div>
            {resolved.steps.length > 0 ? (
              <ol className="space-y-1.5">
                {resolved.steps.map((step, idx) => (
                  <li
                    key={`${step.title}-${idx}`}
                    data-testid={`deterministic-step-${idx}`}
                    className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-2"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <span className="font-medium text-[var(--foreground)]">
                        {`${step.index ?? idx + 1}. ${step.title}`}
                      </span>
                      {step.result ? (
                        <span className="shrink-0 font-mono font-semibold tabular-nums text-[var(--primary)]">
                          {step.result}
                        </span>
                      ) : null}
                    </div>
                    {step.detail ? (
                      <p className="mt-1 font-mono text-xs leading-5 text-[var(--foreground-secondary)]">
                        {step.detail}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : (
              <p className="rounded-[var(--dt-radius-md)] bg-[var(--secondary)] px-2.5 py-2 text-[var(--foreground-secondary)]">
                {t("boost6c.badge.noSteps", {
                  defaultValue: isEn
                    ? "Deterministic check passed with no extra intermediate steps."
                    : "已完成确定性校验，无额外中间步骤。",
                })}
              </p>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default DeterministicVerificationBadge;

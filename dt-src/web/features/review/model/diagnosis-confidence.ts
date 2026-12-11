import type {
  DiagnosisKcItem,
  ModuleEvidenceCounts,
  ModuleMasteryRow,
  PracticeHistoryAttemptItem,
  SubjectDiagnosisResponse,
} from "../transport/review-workbench-api";

export type ConfidenceLevel = "high" | "medium" | "low";

export type ConfidenceReasonCode =
  | "verified_fresh_multi"
  | "pending_confirmation"
  | "moderate_evidence"
  | "single_question"
  | "active_misconception"
  | "stale_or_decaying"
  | "self_claimed"
  | "guided_only"
  | "no_independent_evidence";

export interface KcConfidenceResult {
  level: ConfidenceLevel;
  reasonCode: ConfidenceReasonCode;
  independentEvidence: number;
  singleQuestionOnly: boolean;
  cardCount: number;
  historyIndependentCorrect: number;
  historyGuidedCount: number;
  recencyDays: number | null;
  retrievability: number | null;
  unresolvedMistakes: number;
  kcHistory: PracticeHistoryAttemptItem[];
  modEvidence?: ModuleEvidenceCounts;
}

export type PrimaryNextAction =
  | {
      kind: "cold_start";
      subjectName: string;
      moduleId?: string;
    }
  | {
      kind: "prereq";
      prereqKcName: string;
      prereqMasteryPct: number | null;
      weakKcName: string;
      moduleId?: string;
      misconceptionCode?: string;
    }
  | {
      kind: "misconception";
      tag: string;
      hits: number;
      moduleId?: string;
      misconceptionCode: string;
    }
  | {
      kind: "weak_kc";
      kcName: string;
      moduleName: string;
      masteryPct: number;
      moduleId?: string;
    }
  | {
      kind: "advance_module";
      moduleName: string;
      moduleId?: string;
    }
  | {
      kind: "maintain";
      subjectName: string;
      moduleId?: string;
    };

export function finiteNonNegInt(value: number | null | undefined): number {
  return typeof value === "number" && Number.isFinite(value)
    ? Math.max(0, Math.floor(value))
    : 0;
}

export function normalizeKcId(kcId: string | null | undefined): string {
  return (kcId ?? "").trim().toLowerCase();
}

export function groupHistoryByKc(
  items: PracticeHistoryAttemptItem[],
): Map<string, PracticeHistoryAttemptItem[]> {
  const grouped = new Map<string, PracticeHistoryAttemptItem[]>();
  for (const item of items) {
    const key = normalizeKcId(item.kc_id);
    if (!key) continue;
    const bucket = grouped.get(key);
    if (bucket) {
      bucket.push(item);
    } else {
      grouped.set(key, [item]);
    }
  }
  for (const bucket of grouped.values()) {
    bucket.sort((a, b) => {
      const tsA = Number.isFinite(a.occurred_at) ? a.occurred_at : 0;
      const tsB = Number.isFinite(b.occurred_at) ? b.occurred_at : 0;
      return tsB - tsA;
    });
  }
  return grouped;
}

export function deriveKcConfidence(
  kc: DiagnosisKcItem,
  kcHistory: PracticeHistoryAttemptItem[],
  modEvidence?: ModuleEvidenceCounts,
  nowSec: number = Math.floor(Date.now() / 1000),
): KcConfidenceResult {
  const verifiedAttempts = finiteNonNegInt(kc.verified_attempts);
  const cardCount = finiteNonNegInt(kc.card_count);
  const historyIndependentCorrect = kcHistory.filter(
    (h) =>
      h.is_correct === true &&
      h.hint_level_used === 0 &&
      !h.answer_revealed &&
      !h.is_cram,
  ).length;
  const historyGuidedCount = kcHistory.filter(
    (h) => h.hint_level_used > 0 || h.answer_revealed,
  ).length;
  const independentEvidence = Math.max(
    verifiedAttempts,
    historyIndependentCorrect,
  );
  const singleQuestionOnly = independentEvidence <= 1;

  let latestTs: number | null = null;
  for (const h of kcHistory) {
    if (Number.isFinite(h.occurred_at) && h.occurred_at > 0) {
      latestTs = latestTs === null ? h.occurred_at : Math.max(latestTs, h.occurred_at);
    }
  }
  if (
    typeof kc.fire_last_credited_at === "number" &&
    Number.isFinite(kc.fire_last_credited_at) &&
    kc.fire_last_credited_at > 0
  ) {
    latestTs =
      latestTs === null
        ? kc.fire_last_credited_at
        : Math.max(latestTs, kc.fire_last_credited_at);
  }

  const safeNow = Number.isFinite(nowSec) ? nowSec : Math.floor(Date.now() / 1000);
  const recencyDays =
    latestTs !== null
      ? Math.max(0, Math.floor((safeNow - latestTs) / 86400))
      : null;

  const retrievability =
    typeof kc.retrievability === "number" && Number.isFinite(kc.retrievability)
      ? Math.max(0, Math.min(1, kc.retrievability))
      : null;

  const unresolvedMistakes = finiteNonNegInt(kc.unresolved_mistakes);

  let level: ConfidenceLevel;
  let reasonCode: ConfidenceReasonCode;

  if (independentEvidence === 0) {
    level = "low";
    reasonCode =
      historyGuidedCount > 0
        ? "guided_only"
        : cardCount > 0 && kc.epistemic_tier === "self_claimed"
          ? "self_claimed"
          : "no_independent_evidence";
  } else if (
    kc.epistemic_tier === "misconception_active" ||
    unresolvedMistakes > 0
  ) {
    level = "low";
    reasonCode = "active_misconception";
  } else if (
    kc.epistemic_tier === "self_claimed" &&
    independentEvidence < 2
  ) {
    level = "low";
    reasonCode = "self_claimed";
  } else if (independentEvidence <= 1) {
    level = "low";
    reasonCode = "single_question";
  } else if (
    kc.epistemic_tier === "mastered_decaying" ||
    (recencyDays !== null && recencyDays > 30) ||
    (retrievability !== null && retrievability < 0.6)
  ) {
    level = "low";
    reasonCode = "stale_or_decaying";
  } else if (
    independentEvidence >= 3 &&
    kc.epistemic_tier === "mastered_fresh" &&
    unresolvedMistakes === 0 &&
    (recencyDays !== null ? recencyDays <= 14 : true) &&
    (retrievability !== null ? retrievability >= 0.75 : true) &&
    (recencyDays !== null || retrievability !== null)
  ) {
    level = "high";
    reasonCode = "verified_fresh_multi";
  } else {
    level = "medium";
    reasonCode =
      kc.epistemic_tier === "provisional_mastered"
        ? "pending_confirmation"
        : "moderate_evidence";
  }

  return {
    level,
    reasonCode,
    independentEvidence,
    singleQuestionOnly,
    cardCount,
    historyIndependentCorrect,
    historyGuidedCount,
    recencyDays,
    retrievability,
    unresolvedMistakes,
    kcHistory,
    modEvidence,
  };
}

export function selectPrimaryNextAction(
  data: SubjectDiagnosisResponse,
  moduleFilter?: string,
): PrimaryNextAction {
  const safeModuleFilter = moduleFilter || undefined;
  const coveredKcs = finiteNonNegInt(data.kpis.covered_kcs);
  const independentGraded = finiteNonNegInt(data.kpis.independent_graded);
  const dueCount = finiteNonNegInt(data.kpis.due_count);
  const unresolvedMistakes = finiteNonNegInt(data.kpis.unresolved_mistakes);

  const isColdStart =
    coveredKcs === 0 &&
    independentGraded === 0 &&
    dueCount === 0 &&
    unresolvedMistakes === 0;

  if (isColdStart) {
    return {
      kind: "cold_start",
      subjectName: data.subject_name || data.subject_id,
      moduleId: safeModuleFilter,
    };
  }

  if (data.prereq_root_causes.length > 0) {
    const topPrereq = data.prereq_root_causes[0];
    return {
      kind: "prereq",
      prereqKcName: topPrereq.prereq_kc_name,
      prereqMasteryPct:
        typeof topPrereq.prereq_mastery_pct === "number" &&
        Number.isFinite(topPrereq.prereq_mastery_pct)
          ? topPrereq.prereq_mastery_pct
          : null,
      weakKcName: topPrereq.weak_kc_name,
      moduleId: topPrereq.weak_module_id || safeModuleFilter,
      misconceptionCode: topPrereq.trigger_misconception_code || undefined,
    };
  }

  const coveredEntries: Array<{ kc: DiagnosisKcItem; mod: ModuleMasteryRow }> = [];
  for (const mod of data.modules) {
    for (const kc of mod.kcs) {
      if (
        finiteNonNegInt(kc.card_count) > 0 ||
        finiteNonNegInt(kc.verified_attempts) > 0 ||
        kc.epistemic_tier !== "unseen"
      ) {
        coveredEntries.push({ kc, mod });
      }
    }
  }

  coveredEntries.sort((a, b) => {
    const aActive =
      a.kc.epistemic_tier === "misconception_active" ||
      finiteNonNegInt(a.kc.unresolved_mistakes) > 0
        ? 1
        : 0;
    const bActive =
      b.kc.epistemic_tier === "misconception_active" ||
      finiteNonNegInt(b.kc.unresolved_mistakes) > 0
        ? 1
        : 0;
    if (aActive !== bActive) return bActive - aActive;

    const aRoi = Number.isFinite(a.kc.roi_score) ? a.kc.roi_score : 0;
    const bRoi = Number.isFinite(b.kc.roi_score) ? b.kc.roi_score : 0;
    if (aRoi !== bRoi) return bRoi - aRoi;

    const aKnown = Number.isFinite(a.kc.bkt_p_known) ? a.kc.bkt_p_known : 0;
    const bKnown = Number.isFinite(b.kc.bkt_p_known) ? b.kc.bkt_p_known : 0;
    return aKnown - bKnown;
  });

  const topWeak = coveredEntries[0] ?? null;

  if (
    data.top_misconceptions.length > 0 &&
    (!topWeak ||
      topWeak.kc.epistemic_tier === "misconception_active" ||
      finiteNonNegInt(data.top_misconceptions[0].hit_count) >= 2)
  ) {
    const topMc = data.top_misconceptions[0];
    return {
      kind: "misconception",
      tag: topMc.tag,
      hits: finiteNonNegInt(topMc.hit_count),
      moduleId: safeModuleFilter,
      misconceptionCode: topMc.code,
    };
  }

  if (topWeak) {
    const topKnown = Number.isFinite(topWeak.kc.bkt_p_known)
      ? topWeak.kc.bkt_p_known
      : 0;
    if (
      topKnown < 0.75 ||
      finiteNonNegInt(topWeak.kc.due_count) > 0 ||
      finiteNonNegInt(topWeak.kc.unresolved_mistakes) > 0 ||
      topWeak.kc.epistemic_tier !== "mastered_fresh"
    ) {
      return {
        kind: "weak_kc",
        kcName: topWeak.kc.name,
        moduleName: topWeak.mod.name,
        masteryPct: Math.max(0, Math.min(100, Math.round(topKnown * 100))),
        moduleId: topWeak.mod.module_id || safeModuleFilter,
      };
    }
  }

  const unstartedMod = data.modules.find(
    (m) => finiteNonNegInt(m.covered_kcs) < finiteNonNegInt(m.total_kcs),
  );
  const lowestMod =
    unstartedMod ??
    data.modules.reduce<ModuleMasteryRow | undefined>((best, curr) => {
      if (
        typeof curr.avg_mastery_pct !== "number" ||
        !Number.isFinite(curr.avg_mastery_pct)
      ) {
        return best;
      }
      if (
        !best ||
        typeof best.avg_mastery_pct !== "number" ||
        !Number.isFinite(best.avg_mastery_pct) ||
        curr.avg_mastery_pct < best.avg_mastery_pct
      ) {
        return curr;
      }
      return best;
    }, undefined);

  if (lowestMod) {
    return {
      kind: "advance_module",
      moduleName: lowestMod.name,
      moduleId: lowestMod.module_id || safeModuleFilter,
    };
  }

  return {
    kind: "maintain",
    subjectName: data.subject_name || data.subject_id,
    moduleId: safeModuleFilter,
  };
}

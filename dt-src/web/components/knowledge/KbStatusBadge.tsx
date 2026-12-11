"use client";

import { useTranslation } from "react-i18next";
import { AlertTriangle, BookOpen, CheckCircle2, Clock3 } from "lucide-react";
import {
  kbDocCount,
  kbEmbeddingUnavailable,
  kbHasLiveProgress,
  kbNeedsReindex,
  knownProgressPercent,
  resolveDocReadinessState,
  resolveKbStatus,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";

interface KbStatusBadgeProps {
  kb: KnowledgeBase;
  isReindexingLocally?: boolean;
}

export default function KbStatusBadge({
  kb,
  isReindexingLocally = false,
}: KbStatusBadgeProps) {
  const { t } = useTranslation();
  const status = resolveKbStatus(kb);
  const needsReindex = kbNeedsReindex(kb);
  const isLive = kbHasLiveProgress(kb) || isReindexingLocally;
  const isError = status === "error";
  const embeddingUnavailable = kbEmbeddingUnavailable(kb);
  const needsRepair = !isLive && (needsReindex || isError || embeddingUnavailable);
  const readiness = resolveDocReadinessState(kb);
  const percent = knownProgressPercent(kb.progress ?? kb.statistics?.progress);
  const isExternalVault =
    kb.metadata?.type === "obsidian" ||
    kb.metadata?.type === "marginnote4" ||
    kb.metadata?.type === "kiwix";
  const docCount = kbDocCount(kb);
  const isEmpty =
    !isLive &&
    !needsRepair &&
    !isExternalVault &&
    docCount === 0 &&
    !kb.metadata?.readiness_state &&
    !kb.statistics?.readiness_state;

  let tone = "bg-[var(--dt-state-verified-wash)] text-[var(--dt-state-verified)]";
  let Icon = CheckCircle2;
  let label = t("materialsLibrary.statusReadyFullText", {
    defaultValue: "Full text ready",
  });
  let stateAttr: string = readiness;

  if (isLive) {
    tone = "bg-[var(--dt-state-familiar-wash)] text-[var(--dt-state-familiar)]";
    Icon = Clock3;
    label =
      percent !== undefined
        ? t("materialsLibrary.statusParsingPercent", { percent })
        : t("materialsLibrary.statusParsingIndeterminate");
    stateAttr = "indexing";
  } else if (needsRepair || readiness === "error") {
    tone = "bg-[var(--dt-state-decaying-wash)] text-[var(--dt-state-decaying)]";
    Icon = AlertTriangle;
    label = t("materialsLibrary.statusRepairShort");
    stateAttr = "error";
  } else if (isEmpty) {
    tone = "bg-[var(--dt-state-unseen-wash)] text-[var(--dt-state-unseen)]";
    Icon = AlertTriangle;
    label = t("materialsLibrary.statusEmpty");
    stateAttr = "empty";
  } else if (readiness === "smart_toc_ready") {
    tone = "bg-[var(--dt-state-familiar-wash)] text-[var(--dt-state-familiar)]";
    Icon = BookOpen;
    label = t("materialsLibrary.statusSmartTocReady", {
      defaultValue: "Smart TOC ready (scanned · chapter navigation)",
    });
  } else if (readiness === "scan_unindexed") {
    tone =
      "bg-[var(--dt-state-practicing-wash)] text-[var(--dt-state-practicing)]";
    Icon = AlertTriangle;
    label = t("materialsLibrary.statusScanUnindexed", {
      defaultValue: "Scanned PDF · extract TOC or OCR",
    });
  }

  return (
    <span
      data-testid="kb-status-badge"
      data-readiness-state={stateAttr}
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium tabular-nums ${tone}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

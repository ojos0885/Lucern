"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { AlertTriangle, Settings } from "lucide-react";
import { useTranslation } from "react-i18next";
import { resolveKnowledgeIndexFailure, type KnowledgeBase } from "@/lib/knowledge-helpers";
import { mapFailureReasonKey } from "@/lib/materials-library-meta";

interface KbIndexFailureBannerProps {
  kb: KnowledgeBase;
  action?: ReactNode;
}

export default function KbIndexFailureBanner({
  kb,
  action,
}: KbIndexFailureBannerProps) {
  const { t } = useTranslation();
  const failure = resolveKnowledgeIndexFailure(kb);
  if (!failure) return null;

  const mapped = mapFailureReasonKey(
    failure.code,
    kb.metadata?.embedding_status,
    Boolean(kb.metadata?.indexing_model_unavailable),
  );
  const requiresModelSettings =
    failure.requiresModelChange || mapped.requiresModelSettings;

  return (
    <div className="flex flex-wrap items-start justify-between gap-3 rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-3 py-2 text-xs text-[var(--warning-foreground)]">
      <div className="flex min-w-0 flex-1 items-start gap-2">
        <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span className="break-words">{t(mapped.reasonKey)}</span>
      </div>
      <div className="flex shrink-0 flex-wrap items-center gap-2">
        {requiresModelSettings && (
          <Link
            href="/settings/llm"
            className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--ring)]"
          >
            <Settings className="h-3.5 w-3.5" aria-hidden="true" />
            {t("materialsLibrary.openModelSettings", {
              defaultValue: "Open AI model settings",
            })}
          </Link>
        )}
        {action}
      </div>
    </div>
  );
}

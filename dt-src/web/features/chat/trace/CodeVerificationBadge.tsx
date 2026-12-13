"use client";

import { useId, useMemo, useState } from "react";
import { CheckCircle2, ChevronDown, Terminal } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { StreamEvent } from "@/features/chat/model/protocol";
import { extractCodeVerification } from "./code-verification";

export interface CodeVerificationBadgeProps {
  events?: StreamEvent[];
  isStreaming?: boolean;
  className?: string;
}

export function CodeVerificationBadge({
  events,
  isStreaming = false,
  className = "",
}: CodeVerificationBadgeProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const panelId = useId();

  const summary = useMemo(
    () => (isStreaming ? null : extractCodeVerification(events)),
    [events, isStreaming],
  );

  if (!summary) return null;

  const baseTitle = summary.usesSymbolic
    ? t("synergy.isomorphicCheckBtn")
    : t("fix14Paper.pyRunnerTitle");
  const verifiedLabel = `${baseTitle} · ${t("Verified")}`;
  const badgeText =
    summary.verifiedCount > 1
      ? `${verifiedLabel} (${summary.verifiedCount})`
      : verifiedLabel;

  return (
    <div className={`mt-1.5 ${className}`}>
      <button
        type="button"
        data-testid="code-verification-badge"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={badgeText}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex min-h-7 max-w-full items-center gap-1.5 rounded-full border border-success/35 bg-success-surface px-2.5 py-0.5 text-xs font-medium text-success-foreground transition-colors duration-150 motion-reduce:transition-none hover:border-success/55 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
      >
        <CheckCircle2 size={13} className="shrink-0 text-[var(--success)]" aria-hidden="true" />
        <span className="truncate">{badgeText}</span>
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
          aria-label={baseTitle}
          data-testid="code-verification-details"
          className="mt-2 space-y-2.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--card)] p-3 text-xs text-[var(--foreground)]"
        >
          {summary.runs.map((run, idx) => (
            <div
              key={run.id}
              data-testid={`code-verification-run-${idx}`}
              className={idx > 0 ? "border-t border-[var(--border)] pt-2.5" : undefined}
            >
              {summary.runs.length > 1 ? (
                <div className="mb-1.5 flex items-center gap-1.5 font-medium text-[var(--muted-foreground)]">
                  <Terminal size={12} aria-hidden="true" />
                  <span>{t("Step {{n}}", { n: idx + 1 })}</span>
                </div>
              ) : null}

              {run.code ? (
                <div className="space-y-1">
                  <div className="font-medium text-[var(--muted-foreground)]">
                    {t("Code")}
                  </div>
                  <pre className="max-h-40 overflow-auto rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-2 font-mono text-xs leading-5 text-[var(--foreground)]">
                    <code>{run.code}</code>
                  </pre>
                </div>
              ) : null}

              <div className={run.code ? "mt-2 space-y-1" : "space-y-1"}>
                <div className="font-medium text-[var(--muted-foreground)]">
                  {t("Output")}
                </div>
                <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-words rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-2 font-mono text-xs leading-5 text-[var(--foreground)]">
                  {run.output || t("Completed")}
                </pre>
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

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

const COPY_ZH = {
  codeVerified: "已通过本地代码验算",
  symbolicVerified: "已通过本地符号与代码验算",
  runsSuffix: (count: number) => ` · ${count} 次`,
  toggleAria: "查看本地代码验算过程与结果",
  panelAria: "本地代码验算详情",
  runHeading: (index: number) => `第 ${index} 次验算`,
  codeLabel: "执行代码",
  outputLabel: "运行输出",
  emptyOutput: "执行完成（无标准输出）",
} as const;

const COPY_EN = {
  codeVerified: "Verified with local code",
  symbolicVerified: "Verified with local symbolic code",
  runsSuffix: (count: number) => ` · ${count} runs`,
  toggleAria: "Inspect local code verification input and output",
  panelAria: "Local code verification details",
  runHeading: (index: number) => `Verification run ${index}`,
  codeLabel: "Executed code",
  outputLabel: "Output",
  emptyOutput: "Completed cleanly (no stdout)",
} as const;

export function CodeVerificationBadge({
  events,
  isStreaming = false,
  className = "",
}: CodeVerificationBadgeProps) {
  const { i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const panelId = useId();

  const summary = useMemo(
    () => (isStreaming ? null : extractCodeVerification(events)),
    [events, isStreaming],
  );

  if (!summary) return null;

  const lang = String(i18n?.resolvedLanguage ?? i18n?.language ?? "zh").toLowerCase();
  const copy = lang.startsWith("zh") ? COPY_ZH : COPY_EN;
  const baseLabel = summary.usesSymbolic ? copy.symbolicVerified : copy.codeVerified;
  const badgeText =
    summary.verifiedCount > 1
      ? `${baseLabel}${copy.runsSuffix(summary.verifiedCount)}`
      : baseLabel;

  return (
    <div className={`mt-1.5 ${className}`}>
      <button
        type="button"
        data-testid="code-verification-badge"
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={copy.toggleAria}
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
          aria-label={copy.panelAria}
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
                  <span>{copy.runHeading(idx + 1)}</span>
                </div>
              ) : null}

              {run.code ? (
                <div className="space-y-1">
                  <div className="font-medium text-[var(--muted-foreground)]">
                    {copy.codeLabel}
                  </div>
                  <pre className="max-h-40 overflow-auto rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 py-2 font-mono text-xs leading-5 text-[var(--foreground)]">
                    <code>{run.code}</code>
                  </pre>
                </div>
              ) : null}

              <div className={run.code ? "mt-2 space-y-1" : "space-y-1"}>
                <div className="font-medium text-[var(--muted-foreground)]">
                  {copy.outputLabel}
                </div>
                <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-words rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-2 font-mono text-xs leading-5 text-[var(--foreground)]">
                  {run.output || copy.emptyOutput}
                </pre>
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

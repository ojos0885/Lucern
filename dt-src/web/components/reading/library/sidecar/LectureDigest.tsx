"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { Clock, Copy, Network } from "lucide-react";
import { useTranslation } from "react-i18next";
const Mermaid = dynamic(
  () =>
    import("@/components/Mermaid").then((module) => ({
      default: module.Mermaid,
    })),
  { ssr: false },
);
import { InlineMathText } from "@/shared/ui/InlineMathText";
import type { LectureDigestResponse } from "@/lib/learning-browser";

export function LectureDigest({ digest, onSeek }: {
  digest: LectureDigestResponse;
  onSeek: (seconds: number) => Promise<void>;
}) {
  const { t } = useTranslation();
  const [copiedMermaid, setCopiedMermaid] = useState(false);
  const reset = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(reset.current), []);

  async function copyMap() {
    if (!navigator.clipboard?.writeText) return;
    try {
      await navigator.clipboard.writeText(digest.concept_map.mermaid);
      setCopiedMermaid(true);
      clearTimeout(reset.current);
      reset.current = setTimeout(() => setCopiedMermaid(false), 1800);
    } catch {
      setCopiedMermaid(false);
    }
  }

  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-primary/20 bg-primary/5 p-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="font-semibold text-[var(--foreground)]">
            {t("Executive Summary")}
          </p>
          {digest.generation_mode === "deterministic_fallback" && (
            <span
              data-testid="digest-fallback-badge"
              className="rounded-full border border-[var(--border)] bg-[var(--muted)] px-2 py-0.5 text-[10px] font-medium text-[var(--muted-foreground)]"
            >
              {t("Offline deterministic outline")}
            </span>
          )}
        </div>
        <p className="mt-1 leading-relaxed text-[var(--muted-foreground)]">
          <InlineMathText text={digest.executive_summary} inlineDisplayMath />
        </p>
      </div>

      {/* Clickable Chapters */}
      <div className="space-y-2">
        <p className="text-[11px] font-semibold uppercase tracking-wide text-[var(--muted-foreground)]">
          {t("Time-Anchored Chapters ({{count}})", { count: digest.chapters.length })}
        </p>
        {digest.chapters.map((ch) => (
          <div
            key={ch.index}
            className="rounded-xl border border-border bg-[var(--card)] p-2.5 space-y-1"
          >
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => void onSeek(ch.start_seconds)}
                className="inline-flex items-center gap-1 rounded bg-secondary px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-[var(--primary)] hover:underline"
              >
                <Clock size={10} />
                {ch.clock}
              </button>
              <span className="truncate font-semibold text-[var(--foreground)]">
                <InlineMathText text={ch.title} inlineDisplayMath />
              </span>
            </div>
            <p className="leading-relaxed text-[var(--muted-foreground)]">
              <InlineMathText text={ch.summary} inlineDisplayMath />
            </p>
            {ch.keywords.length > 0 && (
              <div className="flex flex-wrap gap-1 pt-0.5">
                {ch.keywords.map((kw) => (
                  <span
                    key={kw}
                    className="rounded-md bg-secondary/70 px-1.5 py-0.5 text-[10px] text-[var(--foreground)]"
                  >
                    <InlineMathText text={kw} inlineDisplayMath />
                  </span>
                ))}
              </div>
            )}
          </div>
        ))}
      </div>

      {/* Interactive Concept Map Nodes + Copyable Mermaid */}
      {digest.concept_map?.nodes?.length > 1 && (
        <div className="rounded-xl border border-border bg-[var(--card)] p-2.5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <p className="inline-flex items-center gap-1 font-semibold text-[var(--foreground)]">
              <Network size={12} className="text-[var(--primary)]" />
              <span>{t("Lecture Concept Map")}</span>
            </p>
            <button
              type="button"
              onClick={() => void copyMap()}
              className="inline-flex items-center gap-1 rounded-md border border-border px-2 py-0.5 text-[10.5px] text-[var(--muted-foreground)] hover:bg-[var(--muted)]"
            >
              <Copy size={10} />
              <span>{copiedMermaid ? t("Copied Mermaid") : t("Copy Mermaid")}</span>
            </button>
          </div>
          {digest.concept_map.mermaid && (
            <div
              data-testid="sidecar-concept-map-mermaid"
              className="max-h-56 overflow-auto rounded-lg border border-border/60 bg-[var(--background)] p-1.5"
            >
              <Mermaid chart={digest.concept_map.mermaid} />
            </div>
          )}
          <div className="flex flex-wrap gap-1.5">
            {digest.concept_map.nodes
              .filter((node) => node.kind !== "root")
              .map((node) => (
                <button
                  key={node.id}
                  type="button"
                  onClick={() => void onSeek(node.timestamp_seconds)}
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10.5px] transition hover:opacity-90 ${
                    node.kind === "blackboard"
                      ? "border-border bg-[var(--warning-surface)] text-[var(--warning-foreground)]"
                      : node.kind === "chapter"
                        ? "border-primary/35 bg-primary/10 font-medium text-[var(--primary)]"
                        : "border-border bg-secondary/50 text-[var(--foreground)]"
                  }`}
                >
                  <span className="font-mono text-[9.5px] opacity-75">{node.clock}</span>
                  <span className="max-w-[180px] truncate">
                    <InlineMathText text={node.label} inlineDisplayMath />
                  </span>
                </button>
              ))}
          </div>
        </div>
      )}
    </div>
  );
}

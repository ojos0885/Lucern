"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, CheckCircle2, Compass, GraduationCap, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { apiRequest } from "@/shared/api/typed-client";
import { scopedUrl } from "@/lib/workspace-scope";

export interface LearningProposalStep {
  title: string;
  timeframe?: string;
  tasks?: string[];
}

export interface LearningProposalModule {
  name: string;
  kps?: string[];
}

export interface LearningProposalCardData {
  proposal_id: string;
  kind: "study_plan" | "mastery_course";
  title: string;
  summary?: string;
  duration?: string;
  level?: string;
  steps?: LearningProposalStep[];
  modules?: LearningProposalModule[];
  status?: string;
}

export function LearningProposalCard({ proposal }: { proposal: LearningProposalCardData }) {
  const { t } = useTranslation();
  const [status, setStatus] = useState<"pending" | "applying" | "applied">(
    proposal.status === "applied" ? "applied" : "pending",
  );
  const [route, setRoute] = useState<string>("");
  const [error, setError] = useState("");
  const pendingRef = useRef(false);

  useEffect(() => {
    let active = true;
    if (!proposal.proposal_id) return;
    void apiRequest("get", "/api/mastery-paths/proposals/{proposal_id}", {
      path: { proposal_id: proposal.proposal_id },
    }).then((row) => {
        if (!active || !row) return;
        if (row.status === "applied") {
          setStatus("applied");
          if (row.result?.route) setRoute(row.result.route);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [proposal.proposal_id]);

  async function handleApply() {
    if (pendingRef.current || status === "applied" || !proposal.proposal_id) return;
    pendingRef.current = true;
    setStatus("applying");
    setError("");
    try {
      const data = await apiRequest("post", "/api/mastery-paths/proposals/{proposal_id}/apply", {
        path: { proposal_id: proposal.proposal_id },
      });
      setStatus("applied");
      setRoute(data.route || "/learning/mastery");
    } catch (err) {
      setStatus("pending");
      setError(err instanceof Error ? err.message : t("Failed to apply learning plan."));
    } finally {
      pendingRef.current = false;
    }
  }

  const isCourse = proposal.kind === "mastery_course";
  const Icon = isCourse ? GraduationCap : Compass;

  return (
    <section
      data-testid="learning-proposal-card"
      data-proposal-id={proposal.proposal_id}
      className="my-3 rounded-2xl border border-primary/25 bg-[var(--card)] p-4 shadow-xs"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 items-start gap-2.5">
          <span className="mt-0.5 inline-flex size-8 shrink-0 items-center justify-center rounded-xl bg-primary/12 text-[var(--primary)]">
            <Icon size={16} aria-hidden="true" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-medium text-[var(--primary)]">
              {isCourse ? t("Mastery Course Proposal") : t("Study Plan Proposal")}
              {proposal.duration ? ` · ${proposal.duration}` : ""}
              {proposal.level ? ` · ${proposal.level}` : ""}
            </p>
            <h3 className="text-sm font-semibold text-[var(--foreground)]">{proposal.title}</h3>
            {proposal.summary ? (
              <p className="mt-0.5 text-xs leading-relaxed text-[var(--muted-foreground)]">
                {proposal.summary}
              </p>
            ) : null}
          </div>
        </div>
      </div>

      {Array.isArray(proposal.steps) && proposal.steps.length > 0 && (
        <ol className="mt-3 space-y-2 border-t border-border/60 pt-3">
          {proposal.steps.map((step, idx) => (
            <li key={`${step.title}-${idx}`} className="rounded-xl bg-secondary/45 px-3 py-2 text-xs">
              <div className="flex items-center justify-between gap-2 font-medium text-[var(--foreground)]">
                <span>
                  {idx + 1}. {step.title}
                </span>
                {step.timeframe ? (
                  <span className="text-[11px] text-[var(--muted-foreground)]">{step.timeframe}</span>
                ) : null}
              </div>
              {Array.isArray(step.tasks) && step.tasks.length > 0 && (
                <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[11.5px] text-[var(--muted-foreground)]">
                  {step.tasks.slice(0, 4).map((task, tIdx) => (
                    <li key={`${task}-${tIdx}`}>{task}</li>
                  ))}
                </ul>
              )}
            </li>
          ))}
        </ol>
      )}

      {Array.isArray(proposal.modules) && proposal.modules.length > 0 && (
        <div className="mt-3 grid gap-2 border-t border-border/60 pt-3 sm:grid-cols-2">
          {proposal.modules.map((mod, idx) => (
            <div key={`${mod.name}-${idx}`} className="rounded-xl bg-secondary/45 px-3 py-2 text-xs">
              <p className="font-medium text-[var(--foreground)]">
                {idx + 1}. {mod.name}
              </p>
              {Array.isArray(mod.kps) && mod.kps.length > 0 && (
                <p className="mt-1 line-clamp-2 text-[11px] text-[var(--muted-foreground)]">
                  {mod.kps.join(" · ")}
                </p>
              )}
            </div>
          ))}
        </div>
      )}

      {error && (
        <p role="alert" className="mt-2.5 text-xs text-[var(--destructive)]">
          {error}
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        {status === "applied" ? (
          <Link
            href={scopedUrl(route || "/learning/mastery")}
            data-testid="learning-proposal-open-link"
            className="inline-flex min-h-8 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-95"
          >
            <CheckCircle2 size={14} aria-hidden="true" />
            <span>{t("Applied · Open learning path")}</span>
            <ArrowRight size={13} aria-hidden="true" />
          </Link>
        ) : (
          <button
            type="button"
            data-testid="learning-proposal-apply-btn"
            disabled={status === "applying"}
            onClick={() => void handleApply()}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-xl bg-[var(--primary)] px-3.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] hover:opacity-95 disabled:opacity-50"
          >
            {status === "applying" ? (
              <Loader2 size={14} className="animate-spin" aria-hidden="true" />
            ) : (
              <CheckCircle2 size={14} aria-hidden="true" />
            )}
            <span>{isCourse ? t("Create mastery path") : t("Apply study plan")}</span>
          </button>
        )}
      </div>
    </section>
  );
}

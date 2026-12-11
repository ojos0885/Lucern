"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { BookOpen } from "lucide-react";
import { apiFetch, apiUrl } from "@/lib/api";

interface ResumeMaterial {
  material_id: string;
  title: string;
  page: number;
  total_pages: number;
  percentage: number;
  last_opened_at: number;
}

interface ResumeSession {
  session_id: string;
  title: string;
  updated_at: number;
  summary?: string;
}

interface ContinuePayload {
  resume: { material: ResumeMaterial; workspace_id: string; saved_at: number | null } | null;
  session: ResumeSession | null;
}

/**
 * "Pick up where you left off" — T1.
 *
 * Two halves travel in one request on purpose. The card only earns its place if
 * clicking it lands on the exact page the learner stopped at, and the page is
 * restored by the reader itself (it reads its own durable position), so all this
 * needs to carry is *which* book and *which* conversation.
 *
 * Nothing is rendered when the backend cannot answer: an empty or half-filled
 * card is worse than the plain greeting, because it invites a click that goes
 * nowhere.
 */
function relativeTime(epochSeconds: number): string {
  if (!epochSeconds) return "";
  const minutes = Math.round((Date.now() / 1000 - epochSeconds) / 60);
  if (minutes < 1) return "刚刚";
  if (minutes < 60) return `${minutes} 分钟前`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} 小时前`;
  const days = Math.round(hours / 24);
  if (days < 30) return `${days} 天前`;
  return new Date(epochSeconds * 1000).toLocaleDateString();
}

export default function ContinueLearning({ disabled = false }: { disabled?: boolean }) {
  const router = useRouter();
  const [payload, setPayload] = useState<ContinuePayload | null>(null);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void apiFetch(apiUrl("/api/dashboard/continue-learning"), {
      cache: "no-store",
      signal: controller.signal,
    })
      .then((response) => (response.ok ? (response.json() as Promise<ContinuePayload>) : null))
      .then((data) => {
        if (!controller.signal.aborted) setPayload(data);
      })
      .catch(() => {
        // No card, no lie: the greeting stands on its own.
      });
    return () => controller.abort();
  }, []);

  const openBook = useCallback(() => {
    const resume = payload?.resume;
    if (!resume) return;
    router.push(
      resume.workspace_id
        ? `/learning/reading/${resume.workspace_id}?unit=${resume.material.page}`
        : "/learning/reading/materials",
    );
  }, [payload, router]);

  const openSession = useCallback(() => {
    const session = payload?.session;
    if (!session) return;
    router.push(`/chat/${session.session_id}`);
  }, [payload, router]);

  const resume = payload?.resume;
  const session = payload?.session;
  if (dismissed || !resume) return null;

  const { material } = resume;
  const started = material.page > 1 || material.percentage > 0;
  const pageLabel =
    material.total_pages > 0
      ? `第 ${material.page} 页 / 共 ${material.total_pages} 页`
      : `第 ${material.page} 页`;

  return (
    <div className="mx-auto w-full max-w-[768px] px-6 pb-5 animate-fade-in">
      <div className="flex items-stretch gap-3 rounded-2xl border border-[color-mix(in_srgb,var(--foreground)_10%,transparent)] bg-[color-mix(in_srgb,var(--foreground)_3.5%,transparent)] p-3 transition-colors duration-200 hover:border-[color-mix(in_srgb,var(--primary)_35%,transparent)]">
        <button
          type="button"
          onClick={openBook}
          disabled={disabled}
          className="group flex min-w-0 flex-1 items-center gap-3 rounded-xl px-1 py-0.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--primary)] disabled:cursor-not-allowed disabled:opacity-50"
        >
          <span
            aria-hidden="true"
            className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] text-[var(--primary)]"
          >
            <BookOpen size={17} strokeWidth={1.7} />
          </span>
          <span className="min-w-0">
            <span className="block text-[10.5px] font-medium uppercase tracking-[0.14em] text-[color-mix(in_srgb,var(--muted-foreground)_85%,transparent)]">
              {started ? "继续学习" : "开始学习"}
            </span>
            <span className="mt-0.5 block truncate text-[14.5px] font-medium leading-tight text-[var(--foreground)] group-hover:text-[var(--primary)]">
              {material.title}
            </span>
            <span className="mt-0.5 block truncate text-[12px] tabular-nums text-[var(--muted-foreground)]">
              {pageLabel}
              {session ? ` · 上次对话「${session.title}」` : ""}
              {session?.updated_at ? ` · ${relativeTime(session.updated_at)}` : ""}
            </span>
          </span>
        </button>
        <div className="flex shrink-0 flex-col items-end justify-center gap-1">
          {session ? (
            <button
              type="button"
              onClick={openSession}
              disabled={disabled}
              className="rounded-lg px-2 py-1 text-[12px] text-[color-mix(in_srgb,var(--foreground)_70%,transparent)] transition-colors hover:bg-[color-mix(in_srgb,var(--foreground)_7%,transparent)] hover:text-[var(--primary)] disabled:opacity-50"
            >
              继续对话
            </button>
          ) : null}
          <button
            type="button"
            onClick={() => setDismissed(true)}
            className="rounded-lg px-2 py-1 text-[11.5px] text-[color-mix(in_srgb,var(--muted-foreground)_75%,transparent)] transition-colors hover:text-[var(--foreground)]"
          >
            先不看
          </button>
        </div>
      </div>
    </div>
  );
}

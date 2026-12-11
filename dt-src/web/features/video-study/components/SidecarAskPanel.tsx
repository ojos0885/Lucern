"use client";

import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import { BookOpen, Camera, Clock, Layers, Link2, Network, Square } from "lucide-react";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { LiveProgressChecklist } from "@/shared/ui/LiveProgressChecklist";
import type { ProgressStepItem } from "@/shared/ui/progress-checklist-types";
import {
  linkifySidecarDualCitations,
  parseSidecarCitationHref,
  type DualSourceCitation,
} from "../citations";

export type SidecarRagMode = "workspace" | "library" | "off";

export interface SidecarAskMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  seconds?: number;
  frameUrl?: string;
  citations?: DualSourceCitation[];
}

export interface WorkspaceOption {
  workspace_id: string;
  title: string;
}

export interface SidecarAskPanelProps {
  messages: SidecarAskMessage[];
  streamingSteps: ProgressStepItem[];
  streamingActive: boolean;
  ragMode: SidecarRagMode;
  onChangeRagMode: (mode: SidecarRagMode) => void;
  workspaces: WorkspaceOption[];
  linkedWorkspaceId?: string;
  onLinkWorkspace?: (workspaceId: string) => Promise<void>;
  hasVideo: boolean;
  cardBusyId: string | null;
  currentSec: number;
  onStopStream: () => void;
  onRetryLastAsk?: () => void;
  onSeek: (seconds: number) => Promise<void>;
  onOpenCitation: (citation: DualSourceCitation) => void;
  onSaveToFsrs: (id: string, text: string, seconds: number, frameUrl?: string) => Promise<void>;
  onCaptureBoard: () => Promise<void>;
  onOpenDigestTab: () => void;
}

function formatClockShort(sec: number): string {
  const s = Math.max(0, Math.floor(sec || 0));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

/**
 * ADR-VID-200 V2-P2 §5.1 & §5.2 + D-SEQ-1:
 * Streaming Sidecar Ask panel wired directly to `LiveProgressChecklist`,
 * `AbortController` Stop, 4-layer RAG scope dropdown (`D-VID-4`), and
 * delegated dual-source clickable citations (`[mm:ss]` + `[S1 p.48]`).
 */
export function SidecarAskPanel({
  messages,
  streamingSteps,
  streamingActive,
  ragMode,
  onChangeRagMode,
  workspaces,
  linkedWorkspaceId,
  onLinkWorkspace,
  hasVideo,
  cardBusyId,
  currentSec,
  onStopStream,
  onRetryLastAsk,
  onSeek,
  onOpenCitation,
  onSaveToFsrs,
  onCaptureBoard,
  onOpenDigestTab,
}: SidecarAskPanelProps) {
  const { t } = useTranslation();
  const scrollRef = useRef<HTMLDivElement>(null);
  const [userScrolledUp, setUserScrolledUp] = useState(false);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) return;
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    setUserScrolledUp(distance > 48);
  }, []);

  useEffect(() => {
    if (userScrolledUp || !scrollRef.current) return;
    scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, streamingSteps, userScrolledUp]);

  const handleDelegatedClick = useCallback(
    (event: MouseEvent<HTMLDivElement>, sources: DualSourceCitation[]) => {
      const target = event.target instanceof Element ? event.target.closest("a") : null;
      if (!target) return;
      const href = target.getAttribute("href");
      const parsed = parseSidecarCitationHref(href);
      if (!parsed) return;
      event.preventDefault();
      if (parsed.kind === "media_time") {
        void onSeek(parsed.seconds);
        return;
      }
      const match = sources.find((s) => s.source_id.toUpperCase() === parsed.sourceId);
      if (match) {
        onOpenCitation(match);
      }
    },
    [onOpenCitation, onSeek],
  );

  const lastMessage = messages[messages.length - 1];
  const hasDownstreamText =
    Boolean(lastMessage && lastMessage.role === "assistant" && lastMessage.content.trim().length > 0);

  return (
    <div
      ref={scrollRef}
      onScroll={handleScroll}
      style={{ overflowAnchor: "none", overscrollBehavior: "contain" }}
      className="space-y-3"
    >
      {/* D-VID-4 RAG scope selector & 1-click subject workspace linker */}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-2.5 py-1.5 text-[11px]">
        <label className="inline-flex items-center gap-1.5 text-[var(--muted-foreground)]">
          <BookOpen className="size-3 text-[var(--primary)]" aria-hidden="true" />
          <span>{t("Cross-material RAG")}</span>
          <select
            data-testid="sidecar-rag-mode-select"
            value={ragMode}
            onChange={(e) => onChangeRagMode(e.target.value as SidecarRagMode)}
            className="rounded-md border border-[var(--border)] bg-[var(--background)] px-1.5 py-0.5 text-[11px] font-medium text-[var(--foreground)]"
          >
            <option value="workspace">{t("Workspace")}</option>
            <option value="library">{t("Full library")}</option>
            <option value="off">{t("Video only")}</option>
          </select>
        </label>

        {workspaces.length > 0 && onLinkWorkspace && (
          <label className="inline-flex items-center gap-1 text-[var(--muted-foreground)]">
            <Link2 className="size-3" aria-hidden="true" />
            <select
              aria-label={t("Link subject workspace")}
              value={linkedWorkspaceId || ""}
              onChange={(e) => {
                if (e.target.value) void onLinkWorkspace(e.target.value);
              }}
              className="max-w-[140px] truncate rounded-md border border-[var(--border)] bg-[var(--background)] px-1.5 py-0.5 text-[11px] text-[var(--foreground)]"
            >
              <option value="">{t("Link subject workspace")}</option>
              {workspaces.map((ws) => (
                <option key={ws.workspace_id} value={ws.workspace_id}>
                  {ws.title}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {/* D-SEQ-1: Unified LiveProgressChecklist driven by real SSE steps_snapshot */}
      {streamingSteps.length > 0 && (
        <div className="space-y-1.5">
          <LiveProgressChecklist
            mode="execution"
            variant="card-compact"
            steps={streamingSteps}
            live={streamingActive}
            hasDownstreamContent={hasDownstreamText}
            onAction={(action) => {
              if (action === "retry_step" && onRetryLastAsk) onRetryLastAsk();
            }}
            dataTestId="sidecar-live-checklist"
          />
          {streamingActive && (
            <div className="flex justify-end">
              <button
                type="button"
                data-testid="sidecar-stop-stream-btn"
                onClick={onStopStream}
                className="inline-flex items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
              >
                <Square className="size-3 fill-current" aria-hidden="true" />
                <span>{t("Stop generating")}</span>
              </button>
            </div>
          )}
        </div>
      )}

      {messages.length === 0 ? (
        <div className="space-y-2.5 rounded-xl border border-dashed border-[var(--border)] p-3 text-xs text-[var(--muted-foreground)]">
          <p className="font-medium text-[var(--foreground)]">
            {t("Watch 1080P on the left, study right here")}
          </p>
          <p>
            {t(
              "Press Alt+S to snap the blackboard in 15ms, ask about any derivation, or save timestamped flashcards.",
            )}
          </p>
          <div className="flex flex-wrap gap-1.5 pt-1">
            <button
              type="button"
              disabled={!hasVideo}
              onClick={() => void onCaptureBoard()}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium text-[var(--primary)] hover:bg-[var(--muted)] disabled:opacity-45"
            >
              <Camera className="size-3" aria-hidden="true" />
              <span>{t("Snap current blackboard (Alt+S)")}</span>
            </button>
            <button
              type="button"
              onClick={onOpenDigestTab}
              className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[11px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
            >
              <Network className="size-3" aria-hidden="true" />
              <span>{t("Chapters & Concept Map")}</span>
            </button>
          </div>
        </div>
      ) : (
        messages.map((m) => {
          const sources = m.citations ?? [];
          const renderedContent =
            m.role === "assistant"
              ? linkifySidecarDualCitations(m.content, sources)
              : m.content;
          return (
            <div
              key={m.id}
              onClick={(e) => handleDelegatedClick(e, sources)}
              className={
                m.role === "user"
                  ? "rounded-xl border border-[var(--primary)] bg-[var(--card)] p-2.5 text-xs leading-relaxed"
                  : "rounded-xl border border-[var(--border)] bg-[var(--card)] p-2.5 text-xs leading-relaxed"
              }
            >
              {typeof m.seconds === "number" && (
                <button
                  type="button"
                  onClick={() => void onSeek(m.seconds!)}
                  className="mb-1 inline-flex items-center gap-1 rounded bg-[var(--muted)] px-1.5 py-0.5 font-mono text-[10px] tabular-nums text-[var(--primary)] hover:underline"
                >
                  <Clock className="size-2.5" aria-hidden="true" />
                  <span>{formatClockShort(m.seconds)}</span>
                </button>
              )}
              {m.frameUrl && (
                /* eslint-disable-next-line @next/next/no-img-element */
                <img
                  src={m.frameUrl}
                  alt={t("Captured blackboard")}
                  className="mb-1.5 max-h-32 w-full rounded-lg border border-[var(--border)] object-cover"
                />
              )}
              <MarkdownRenderer content={renderedContent} />

              {sources.length > 0 && (
                <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-[var(--border)] pt-2">
                  {sources.map((src) => (
                    <button
                      key={`${src.source_id}-${src.locator}`}
                      type="button"
                      onClick={() => onOpenCitation(src)}
                      className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--primary)] hover:bg-[var(--muted)]"
                    >
                      <BookOpen className="size-2.5" aria-hidden="true" />
                      <span className="max-w-[160px] truncate">
                        {`${src.source_id} · ${src.title} p.${src.locator}`}
                      </span>
                    </button>
                  ))}
                </div>
              )}

              {m.role === "assistant" && m.content.trim() && (
                <div className="mt-2 flex justify-end">
                  <button
                    type="button"
                    disabled={cardBusyId === m.id}
                    onClick={() =>
                      void onSaveToFsrs(m.id, m.content, m.seconds ?? currentSec, m.frameUrl)
                    }
                    className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] px-2 py-0.5 text-[10.5px] font-medium text-[var(--foreground)] hover:bg-[var(--muted)]"
                  >
                    <Layers className="size-3" aria-hidden="true" />
                    <span>{t("Turn into flashcard")}</span>
                  </button>
                </div>
              )}
            </div>
          );
        })
      )}
    </div>
  );
}

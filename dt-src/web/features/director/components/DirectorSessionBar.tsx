"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowRight,
  CheckCircle2,
  Compass,
  Flag,
  Loader2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  advanceDirectorItem,
  getDirectorTodayPlan,
  startDirectorSession,
  wrapDirectorSessionEarly,
  type DirectorDailyPlanPayload,
  type DirectorItemPayload,
  type SessionRecap30sPayload,
} from "@/features/director/transport/director-api";
import { InlineMathText } from "@/shared/ui/InlineMathText";

export interface DirectorSessionBarProps {
  pathId: string;
  directorSessionId: string;
  directorItemId?: string;
  workspaceId?: string;
  onAdvanceToItem?: (item: DirectorItemPayload) => void;
  onRecapReady?: (recap: SessionRecap30sPayload) => void;
}

export function DirectorSessionBar({
  pathId,
  directorSessionId,
  directorItemId,
  workspaceId,
  onAdvanceToItem,
  onRecapReady,
}: DirectorSessionBarProps) {
  const { t, i18n } = useTranslation();
  const zh = !String(i18n?.language ?? "zh")
    .toLowerCase()
    .startsWith("en");
  const language: "zh" | "en" = zh ? "zh" : "en";

  const [plan, setPlan] = useState<DirectorDailyPlanPayload | null>(null);
  const [busy, setBusy] = useState(false);
  const startedSessionRef = useRef<string>("");
  const itemStartedAtRef = useRef<number>(Date.now());

  useEffect(() => {
    itemStartedAtRef.current = Date.now();
  }, [directorItemId]);

  useEffect(() => {
    let active = true;
    void getDirectorTodayPlan({
      pathId,
      language,
      workspaceId,
    })
      .then((res) => {
        if (!active || !res.has_plan || !res.plan) return;
        setPlan(res.plan);
        if (
          res.plan.status === "planned" &&
          startedSessionRef.current !== res.plan.director_session_id
        ) {
          startedSessionRef.current = res.plan.director_session_id;
          void startDirectorSession(
            res.plan.director_session_id,
            directorItemId ? { item_id: directorItemId } : {},
            workspaceId,
          )
            .then((startedPlan) => {
              if (active) setPlan(startedPlan);
            })
            .catch(() => {
              /* non-blocking */
            });
        }
      })
      .catch(() => {
        if (active) setPlan(null);
      });
    return () => {
      active = false;
    };
  }, [directorItemId, directorSessionId, language, pathId, workspaceId]);

  const activeItems = useMemo(
    () =>
      (plan?.items ?? []).filter((item) => item.outcome !== "deferred"),
    [plan?.items],
  );

  const currentItem = useMemo(() => {
    if (!plan?.items.length) return null;
    if (directorItemId) {
      const explicit = plan.items.find((i) => i.item_id === directorItemId);
      if (explicit) return explicit;
    }
    return (
      plan.items.find((i) => i.outcome === "in_progress") ??
      plan.items.find((i) => i.outcome === "pending") ??
      plan.items[0] ??
      null
    );
  }, [directorItemId, plan?.items]);

  if (!plan || !currentItem) {
    return null;
  }

  const effectiveSessionId = plan.director_session_id || directorSessionId;
  const activeIdx = Math.max(
    0,
    activeItems.findIndex((i) => i.item_id === currentItem.item_id),
  );
  const currentTitle = zh
    ? currentItem.title_zh
    : currentItem.title_en || currentItem.title_zh;

  const elapsedSec = () =>
    Math.max(15, Math.min(14400, Math.round((Date.now() - itemStartedAtRef.current) / 1000)));

  const handleAdvance = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await advanceDirectorItem(
        effectiveSessionId,
        {
          item_id: currentItem.item_id,
          outcome: "completed",
          actual_active_sec: elapsedSec(),
        },
        workspaceId,
      );
      setPlan(res.plan);
      itemStartedAtRef.current = Date.now();
      if (res.session_completed && res.recap_30s) {
        onRecapReady?.(res.recap_30s);
      } else if (res.next_item) {
        onAdvanceToItem?.(res.next_item);
      }
    } catch {
      /* keep session bar stable */
    } finally {
      setBusy(false);
    }
  };

  const handleWrapEarly = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const res = await wrapDirectorSessionEarly(
        effectiveSessionId,
        {
          actual_active_sec: elapsedSec(),
          language,
        },
        workspaceId,
      );
      setPlan(res.plan);
      onRecapReady?.(res.recap_30s);
    } catch {
      /* keep session bar stable */
    } finally {
      setBusy(false);
    }
  };

  const allCompleted =
    plan.status === "completed" ||
    plan.status === "wrapped_early" ||
    currentItem.outcome === "completed";

  return (
    <div
      data-testid="director-session-bar"
      className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border)] bg-[var(--accent)] px-3 py-2 text-[12.5px] sm:px-4"
    >
      <div className="flex min-w-0 flex-1 items-center gap-2">
        <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[var(--card)] px-2.5 py-0.5 font-semibold tabular-nums text-[var(--primary)]">
          <Compass size={13} aria-hidden="true" />
          <span>
            {t("director.bar.actProgress", {
              current: activeIdx + 1,
              total: Math.max(1, activeItems.length),
              defaultValue: "今日领学第 {{current}}/{{total}} 幕",
            })}
          </span>
        </span>
        <span className="min-w-0 truncate font-medium text-[var(--accent-foreground)]">
          <InlineMathText text={currentTitle} inlineDisplayMath />
        </span>
      </div>

      <div className="flex shrink-0 flex-wrap items-center gap-1.5">
        {!allCompleted ? (
          <button
            type="button"
            data-testid="director-bar-advance-btn"
            disabled={busy}
            onClick={() => void handleAdvance()}
            className="inline-flex min-h-[32px] items-center gap-1 rounded-lg bg-[var(--primary)] px-3 py-1 text-[12.5px] font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            {busy ? (
              <Loader2
                size={12}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
            ) : (
              <CheckCircle2 size={12} aria-hidden="true" />
            )}
            <span>
              {t("director.bar.advanceBtn", {
                defaultValue: "完成本幕",
              })}
            </span>
            <ArrowRight size={12} aria-hidden="true" />
          </button>
        ) : null}

        <button
          type="button"
          data-testid="director-bar-wrap-early-btn"
          disabled={busy}
          onClick={() => void handleWrapEarly()}
          className="inline-flex min-h-[32px] items-center gap-1 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-[12.5px] font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
        >
          <Flag size={12} aria-hidden="true" />
          <span>
            {t("director.bar.wrapEarlyBtn", {
              defaultValue: "先收尾小结",
            })}
          </span>
        </button>
      </div>
    </div>
  );
}

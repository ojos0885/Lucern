"use client";

import { useCallback, useEffect, useRef, useState, type MouseEvent } from "react";
import { ChevronLeft, ChevronRight, Compass } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Tooltip } from "@/shared/ui/Tooltip";
import { InlineMathFormula } from "./InlineMathFormula";
import { publicSheetTitle } from "./sheet-shared";
import type { KnowledgeSheetDeck, KnowledgeSheetPage } from "./types";

function countPageCriticalNodes(page: KnowledgeSheetPage): number {
  let count = 0;
  for (const n of page.nodes) {
    if (n.fsrsMetrics?.heatTier === "critical") count += 1;
  }
  for (const grp of page.contrastMatrix?.groups ?? []) {
    for (const row of grp.rows) {
      if (row.heatTier === "critical") count += 1;
    }
  }
  return count;
}

export interface AtlasOverviewBarProps {
  deck: KnowledgeSheetDeck;
  activePageIndex: number;
  onSelectPage: (index: number) => void;
}

export function AtlasOverviewBar({
  deck,
  activePageIndex,
  onSelectPage,
}: AtlasOverviewBarProps) {
  const { t } = useTranslation();
  const navRef = useRef<HTMLElement>(null);
  const dragStateRef = useRef<{
    active: boolean;
    moved: boolean;
    startX: number;
    startScrollLeft: number;
  }>({ active: false, moved: false, startX: 0, startScrollLeft: 0 });
  const suppressClickRef = useRef(false);
  const [dragging, setDragging] = useState(false);
  const [scrollFade, setScrollFade] = useState<{ left: boolean; right: boolean }>({
    left: false,
    right: false,
  });
  const pages = deck.pages ?? [];

  const updateScrollFade = useCallback(() => {
    const el = navRef.current;
    if (!el) return;
    const left = el.scrollLeft > 4;
    const right = el.scrollLeft + el.clientWidth < el.scrollWidth - 4;
    setScrollFade((prev) =>
      prev.left === left && prev.right === right ? prev : { left, right },
    );
  }, []);

  useEffect(() => {
    const el = navRef.current;
    if (!el) return;
    updateScrollFade();
    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined") {
      ro = new ResizeObserver(updateScrollFade);
      ro.observe(el);
    }
    const onWheel = (event: WheelEvent) => {
      if (el.scrollWidth <= el.clientWidth + 2) return;
      if (Math.abs(event.deltaY) > Math.abs(event.deltaX) && event.deltaY !== 0) {
        event.preventDefault();
        el.scrollLeft += event.deltaY;
        updateScrollFade();
      }
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      ro?.disconnect();
      el.removeEventListener("wheel", onWheel);
    };
  }, [pages.length, updateScrollFade]);

  useEffect(() => {
    const handleMouseMove = (event: globalThis.MouseEvent) => {
      const ds = dragStateRef.current;
      const el = navRef.current;
      if (!ds.active || !el) return;
      const dx = event.clientX - ds.startX;
      if (!ds.moved && Math.abs(dx) >= 6) {
        ds.moved = true;
        setDragging(true);
      }
      if (ds.moved) {
        event.preventDefault();
        el.scrollLeft = ds.startScrollLeft - dx;
        updateScrollFade();
      }
    };
    const handleMouseUp = () => {
      const ds = dragStateRef.current;
      if (!ds.active) return;
      if (ds.moved) {
        suppressClickRef.current = true;
        window.setTimeout(() => {
          suppressClickRef.current = false;
        }, 0);
      }
      ds.active = false;
      ds.moved = false;
      setDragging(false);
    };
    window.addEventListener("mousemove", handleMouseMove);
    window.addEventListener("mouseup", handleMouseUp);
    return () => {
      window.removeEventListener("mousemove", handleMouseMove);
      window.removeEventListener("mouseup", handleMouseUp);
    };
  }, [updateScrollFade]);

  useEffect(() => {
    const el = navRef.current;
    if (!el) return;
    const activeBtn = el.querySelector<HTMLElement>(".ks-atlas-tab.is-active");
    if (activeBtn && typeof activeBtn.scrollIntoView === "function") {
      activeBtn.scrollIntoView({ inline: "nearest", block: "nearest" });
    }
    updateScrollFade();
  }, [activePageIndex, updateScrollFade]);

  if (pages.length <= 1 && !deck.atlasOverviewPageId) {
    return null;
  }

  const isOverflowing = scrollFade.left || scrollFade.right;

  const handleScrollBy = (direction: -1 | 1) => {
    const el = navRef.current;
    if (!el) return;
    const delta = Math.max(180, Math.round(el.clientWidth * 0.7)) * direction;
    if (typeof el.scrollBy === "function") {
      el.scrollBy({ left: delta, behavior: "smooth" });
    } else {
      el.scrollLeft += delta;
    }
    updateScrollFade();
  };

  const handleMouseDown = (event: MouseEvent<HTMLElement>) => {
    if (event.button !== 0) return;
    const el = navRef.current;
    if (!el || el.scrollWidth <= el.clientWidth + 2) return;
    dragStateRef.current = {
      active: true,
      moved: false,
      startX: event.clientX,
      startScrollLeft: el.scrollLeft,
    };
  };

  return (
    <div
      className={`ks-atlas-bar-shell${isOverflowing ? " is-overflowing" : ""}${dragging ? " is-dragging" : ""}`}
    >
      {isOverflowing ? (
        <Tooltip
          label={t("knowledgeSheet.scrollTabsLeft", {
            defaultValue: "向左查看前面分页",
          })}
        >
          <button
            type="button"
            className="ks-atlas-scroll-btn"
            data-testid="ks-atlas-scroll-left"
            disabled={!scrollFade.left}
            aria-label={t("knowledgeSheet.scrollTabsLeft", {
              defaultValue: "向左查看前面分页",
            })}
            onClick={() => handleScrollBy(-1)}
          >
            <ChevronLeft size={14} aria-hidden="true" />
          </button>
        </Tooltip>
      ) : null}

      <nav
        ref={navRef}
        className={`ks-atlas-bar${isOverflowing ? " is-overflowing" : ""}${dragging ? " is-dragging" : ""}`}
        data-testid="ks-atlas-overview-bar"
        data-fade-left={scrollFade.left ? "true" : undefined}
        data-fade-right={scrollFade.right ? "true" : undefined}
        onScroll={updateScrollFade}
        onMouseDown={handleMouseDown}
        aria-label={t("knowledgeSheet.pageSwitchAria", {
          defaultValue: "切换挂图分页",
        })}
      >
        <div className="ks-atlas-tabs" role="group">
          {pages.map((p, idx) => {
            const isOverview =
              p.pageId === deck.atlasOverviewPageId ||
              p.pageId === "pg_atlas_overview" ||
              (Boolean(deck.atlasOverviewPageId) && p.pageOrder === 0);
            const isActive = idx === activePageIndex;
            const criticalCount = countPageCriticalNodes(p);
            const spanLabel =
              p.pageSpan && p.pageSpan.length === 2
                ? `p.${p.pageSpan[0]}–${p.pageSpan[1]}`
                : null;

            return (
              <button
                key={p.pageId}
                type="button"
                data-testid={`ks-page-tab-${p.pageId}`}
                className={`ks-atlas-tab ${isOverview ? "is-overview" : ""} ${
                  isActive ? "is-active" : ""
                }`}
                aria-pressed={isActive}
                onClick={() => {
                  if (suppressClickRef.current) return;
                  onSelectPage(idx);
                }}
              >
                {isOverview ? (
                  <span
                    className="ks-atlas-overview-badge"
                    data-testid="ks-atlas-overview-tab"
                  >
                    <Compass size={12} aria-hidden="true" />
                    <span>
                      {t("knowledgeSheet.atlasOverviewBadge", {
                        defaultValue: "Page 0 总纲鸟瞰",
                      })}
                    </span>
                  </span>
                ) : (
                  <span className="ks-atlas-tab-num">{`${idx}.`}</span>
                )}
                <span
                  className="ks-atlas-tab-title"
                  title={publicSheetTitle(p.title)}
                >
                  <InlineMathFormula text={publicSheetTitle(p.title)} />
                </span>
                {spanLabel ? (
                  <span className="ks-atlas-tab-span">{spanLabel}</span>
                ) : null}
                {criticalCount > 0 ? (
                  <span
                    className="ks-atlas-critical-pill"
                    title={t("knowledgeSheet.atlasCriticalCountTitle", {
                      count: criticalCount,
                      defaultValue: `${criticalCount} 个高危节点`,
                    })}
                  >
                    {t("knowledgeSheet.atlasCriticalCount", {
                      count: criticalCount,
                      defaultValue: `危 ${criticalCount}`,
                    })}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      </nav>

      {isOverflowing ? (
        <Tooltip
          label={t("knowledgeSheet.scrollTabsRight", {
            defaultValue: "向右查看后面分页",
          })}
        >
          <button
            type="button"
            className="ks-atlas-scroll-btn"
            data-testid="ks-atlas-scroll-right"
            disabled={!scrollFade.right}
            aria-label={t("knowledgeSheet.scrollTabsRight", {
              defaultValue: "向右查看后面分页",
            })}
            onClick={() => handleScrollBy(1)}
          >
            <ChevronRight size={14} aria-hidden="true" />
          </button>
        </Tooltip>
      ) : null}
    </div>
  );
}

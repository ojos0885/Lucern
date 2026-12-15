"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Compass } from "lucide-react";
import { useTranslation } from "react-i18next";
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
    return () => {
      ro?.disconnect();
    };
  }, [pages.length, updateScrollFade]);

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

  return (
    <nav
      ref={navRef}
      className="ks-atlas-bar"
      data-testid="ks-atlas-overview-bar"
      data-fade-left={scrollFade.left ? "true" : undefined}
      data-fade-right={scrollFade.right ? "true" : undefined}
      onScroll={updateScrollFade}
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
              onClick={() => onSelectPage(idx)}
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
  );
}

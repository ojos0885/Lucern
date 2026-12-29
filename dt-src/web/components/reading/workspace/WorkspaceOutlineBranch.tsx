'use client'

import { observeReadingSize } from '../observeReadingSize'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { type OutlineRow } from '@/lib/reading-api'
import {
  type OutlineNode,
  type ReaderHeading,
  sanitizeOutlineTitle,
} from '@/lib/reading-outline'
import Tooltip from '@/shared/ui/Tooltip'

const OUTLINE_VIRTUALIZE_THRESHOLD = 260;
const ESTIMATED_OUTLINE_ROW_HEIGHT = 44;
const OUTLINE_OVERSCAN = 12;

function computeVariableOutlineWindow(
  heights: number[],
  scrollTop: number,
  viewportHeight: number,
) {
  const total = heights.length;
  if (total <= OUTLINE_VIRTUALIZE_THRESHOLD) {
    return { virtualized: false, start: 0, end: total, topPadding: 0, bottomPadding: 0 };
  }
  const offsets = new Array<number>(total + 1);
  offsets[0] = 0;
  for (let i = 0; i < total; i += 1) {
    offsets[i + 1] = offsets[i] + heights[i];
  }
  const totalHeight = offsets[total];
  const vp = viewportHeight > 0 ? viewportHeight : 520;
  const clampedTop = Math.max(0, Math.min(scrollTop, totalHeight));
  const clampedBottom = clampedTop + vp;

  // Binary search first row whose bottom edge exceeds clampedTop.
  let lo = 0;
  let hi = total;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (offsets[mid + 1] <= clampedTop) lo = mid + 1;
    else hi = mid;
  }
  const start = Math.max(0, lo - OUTLINE_OVERSCAN);

  lo = start;
  hi = total;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (offsets[mid] < clampedBottom) lo = mid + 1;
    else hi = mid;
  }
  const end = Math.min(total, lo + OUTLINE_OVERSCAN);

  return {
    virtualized: true,
    start,
    end,
    topPadding: offsets[start],
    bottomPadding: Math.max(0, totalHeight - offsets[end]),
  };
}

export function WorkspaceOutlineBranch({
  nodes,
  activeRow,
  pageFallback,
  collapsedNodes,
  onNavigateHeading,
  onToggle,
  onNavigate,
  showLocator,
  scrollRoot, scrollTop = 0, viewportHeight = 520,
}: {
  nodes: OutlineNode[];
  activeRow: OutlineRow | null;
  pageFallback: boolean;
  collapsedNodes: Set<string>;
  onNavigateHeading: (heading: ReaderHeading) => void;
  onToggle: (key: string) => void;
  onNavigate: (locator: number) => void;
  showLocator: boolean;
  scrollRoot?: React.RefObject<HTMLDivElement | null>;
  scrollTop?: number;
  viewportHeight?: number;
}) {
  const { t } = useTranslation();
  const list = useRef<HTMLUListElement>(null);
  const [offset, setOffset] = useState(0);
  const measuredHeightsRef = useRef<Map<string, number>>(new Map());
  const [measuredHeights, setMeasuredHeights] = useState<Map<string, number>>(() => new Map());
  const lastScrollerWidth = useRef<number>(0);
  void pageFallback;

  const flat = useMemo(() => {
    const visible: {node: OutlineNode; depth: number; key: string; displayTitle: string}[] = [];
    function visit(branch: OutlineNode[], depth: number, prefix: string) {
      branch.forEach((node, index) => {
        const key = prefix + "/" + index + "/" + node.row.locator + "/" + node.row.title;
        const displayTitle = sanitizeOutlineTitle(node.row.title) || node.row.title;
        visible.push({ node, depth, key, displayTitle });
        if (!collapsedNodes.has(key)) visit(node.children, depth + 1, key);
      });
    }
    visit(nodes, 0, "");
    return visible;
  }, [nodes, collapsedNodes]);

  useLayoutEffect(() => {
    const scroller = scrollRoot?.current;
    if (!scroller || !list.current) return;
    const measure = () => {
      if (scroller.clientWidth > 0 && scroller.clientWidth !== lastScrollerWidth.current) {
        lastScrollerWidth.current = scroller.clientWidth;
        if (measuredHeightsRef.current.size > 0) {
          measuredHeightsRef.current.clear();
          setMeasuredHeights(new Map());
        }
      }
      if (list.current) {
        const next = list.current.getBoundingClientRect().top -
          scroller.getBoundingClientRect().top + scroller.scrollTop;
        // Fractional scroll offsets at 125% / 150% DPI can differ by subpixels.
        setOffset((previous) => Math.abs(previous - next) < 0.5 ? previous : next);
      }
    };
    measure();
    return observeReadingSize([scroller], measure);
  }, [scrollRoot, scrollTop, flat.length]);

  const measureRow = useCallback((key: string, el: HTMLLIElement | null) => {
    if (!el) return;
    const h = Math.ceil(el.getBoundingClientRect().height);
    if (h > 0 && measuredHeightsRef.current.get(key) !== h) {
      measuredHeightsRef.current.set(key, h);
      if (flat.length > OUTLINE_VIRTUALIZE_THRESHOLD) {
        setMeasuredHeights(new Map(measuredHeightsRef.current));
      }
    }
  }, [flat.length]);

  const rowHeights = flat.map(
    (item) => measuredHeights.get(item.key) ?? ESTIMATED_OUTLINE_ROW_HEIGHT,
  );
  const window = computeVariableOutlineWindow(
    rowHeights,
    Math.max(0, scrollTop - offset),
    viewportHeight,
  );

  return (
    <ul
      ref={list}
      data-document-outline
      className="space-y-0.5"
      style={
        window.virtualized
          ? { paddingTop: window.topPadding, paddingBottom: window.bottomPadding }
          : undefined
      }
    >
      {flat.slice(window.start, window.end).map(({node, depth, key, displayTitle}, index) => {
        const active = node.row === activeRow;
        const collapsed = collapsedNodes.has(key);
        const hasAnchor = Boolean(node.row.source_href && node.row.source_anchor);
        const outlineButton = (
          <button
            type="button"
            data-liquid-control="nav"
            aria-current={active ? "location" : undefined}
            onClick={() => {
              if (hasAnchor) {
                onNavigateHeading({
                  id: node.row.source_anchor ?? "",
                  title: displayTitle,
                  level: node.row.level,
                  locator: node.row.locator,
                  sourceHref: node.row.source_href,
                });
                return;
              }
              onNavigate(node.row.locator);
            }}
            className="flex min-w-0 flex-1 items-start gap-2 px-2 py-1.5 text-left"
          >
            {showLocator && (
              <span className="mt-[1px] w-7 shrink-0 text-right text-[11px] leading-[1.45] tabular-nums text-[var(--muted-foreground)]">
                {node.row.locator}
              </span>
            )}
            <span className="line-clamp-3 min-w-0 break-words text-[12px] leading-[1.45]">
              {displayTitle}
            </span>
          </button>
        );
        return (
          <li
            key={key}
            ref={window.virtualized ? (el) => measureRow(key, el) : undefined}
            aria-posinset={window.start + index + 1}
            aria-setsize={flat.length}
            style={{ paddingInlineStart: depth * 8 }}
            className="min-w-0"
          >
            <div
              className={`group flex items-start gap-1 rounded-lg transition ${
                active
                  ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
                  : "text-[var(--foreground)] hover:bg-[var(--muted)]"
              }`}
            >
              <span className="inline-flex min-w-0 flex-1 [&>span]:w-full [&>span>button]:w-full">
                {showLocator ? (
                  <Tooltip label={t("p. {{page}}", { page: node.row.locator })}>
                    {outlineButton}
                  </Tooltip>
                ) : (
                  outlineButton
                )}
              </span>
              {node.children.length > 0 && (
                <button
                  type="button"
                  onClick={() => onToggle(key)}
                  data-liquid-control="icon"
                  aria-expanded={!collapsed}
                  aria-label={
                    collapsed ? t("Expand section") : t("Collapse section")
                  }
                  className="mr-1 mt-1 shrink-0 rounded-md p-1 text-[var(--muted-foreground)] hover:bg-[var(--accent)] hover:text-[var(--foreground)]"
                >
                  {collapsed ? <ChevronRight size={11} /> : <ChevronDown size={11} />}
                </button>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}

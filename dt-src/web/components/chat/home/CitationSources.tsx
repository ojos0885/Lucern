"use client";

import { SourceImage } from "@/shared/ui/SourceImage";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useRouter } from "next/navigation";
import { BookOpen, Columns2, Eye, Info } from "lucide-react";
import { apiFetch, apiUrl } from "@/lib/api";
import { writeReaderTarget } from "@/lib/reader-target";
import {
  activateReadingMaterial,
  createReadingWorkspace,
  ensureReadingMaterial,
  type ReadingMaterialUnavailableReason,
} from "@/lib/reading-workspace-api";
import { notify } from "@/lib/notifications";
import { ContextMenu } from "@/components/common/ContextMenu";
import { useBinarySource } from "@/components/chat/preview/previewers/useBinarySource";
import { AnchoredMenu } from "@/shared/ui/AnchoredMenu";
import Tooltip from "@/shared/ui/Tooltip";
import { CITATION_HOVER_EVENT, type CitationHoverDetail } from "@/lib/reading-reader-action";
import {
  citedPages,
  extractVisualInspectedPages,
  hasRagNoMatch,
  partitionCitations,
  toCitations,
  type Citation,
  type CitationEvent,
} from "@/lib/citation-sources";

interface WorkspaceTab {
  material?: { material_id?: string };
}

interface Workspace {
  workspace_id?: string;
  tabs?: WorkspaceTab[];
  active_material_id?: string | null;
  updated_at?: number;
}

/** One page of `/messages/{id}/events`; the endpoint caps `limit` at 1000. */
interface TracePage {
  events?: CitationEvent[];
  total?: number;
  /** Cursor for the next page; null when the turn has been fully read. */
  next_seq?: number | null;
  complete?: boolean;
}

/** The endpoint's maximum page size, so a long turn takes few round trips. */
const TRACE_PAGE_SIZE = 1000;
/**
 * Safety stop for a pathological turn. Real turns on this machine run
 * 15–5,600 events; 50 pages is 50,000 — high enough that it never truncates a
 * real conversation, low enough that a corrupt cursor cannot loop forever.
 */
const TRACE_MAX_PAGES = 50;

/**
 * Every `sources` event a message's turn produced.
 *
 * Reading one page is what made citation cards vanish when a conversation was
 * reopened: the retrieval event sits at the end of the turn (seq 874 of 876 in
 * the accounting case) while the endpoint's default page is 500, so the card
 * row silently had nothing to draw. Following `next_seq` to `complete` removes
 * that ceiling instead of moving it — a long turn behaves like a short one.
 */
async function loadSourceEvents(
  sessionId: string,
  messageId: number,
): Promise<CitationEvent[]> {
  if (!Number.isSafeInteger(messageId) || messageId <= 0) return [];
  const sources: CitationEvent[] = [];
  let after = 0;
  for (let page = 0; page < TRACE_MAX_PAGES; page += 1) {
    const query = new URLSearchParams({
      after_seq: String(after),
      limit: String(TRACE_PAGE_SIZE),
    });
    const response = await apiFetch(
      apiUrl(`/api/sessions/${sessionId}/messages/${messageId}/events?${query.toString()}`),
      { cache: "no-store" },
    );
    if (!response.ok) break;
    const payload = (await response.json()) as TracePage;
    for (const event of payload.events || []) {
      if (event?.type === "sources") sources.push(event);
    }
    if (payload.complete === true) break;
    const next = Number(payload.next_seq);
    // No forward progress means the server cannot give us the rest; stopping is
    // honest, and the cards we did read still render.
    if (!Number.isFinite(next) || next <= after) break;
    after = next;
  }
  return sources;
}

/** The one-line reason shown when the cited book cannot be opened at all. */
const UNAVAILABLE_REASON: Record<ReadingMaterialUnavailableReason, string> = {
  not_indexed: "This citation has no index information",
  source_missing: "The source file was moved or removed",
  source_changed: "The source changed and needs to be indexed again",
  no_text_layer: "This page has no text layer. Scanned pages need OCR",
  ingest_failed: "The book could not be read",
};

/** A cited book exists in the KB but cannot become a readable material. */
class CitedSourceUnavailable extends Error {
  constructor(
    readonly reason: ReadingMaterialUnavailableReason,
    detail?: string,
  ) {
    super(detail || reason);
  }
}

/**
 * Renders the retrieval sources behind an answer as cards that open the reader
 * at the cited page — and, when the retrieval layer recorded a rect, highlight
 * exactly that passage. A citation the learner cannot reach is decoration.
 *
 * Only pages the prose actually names become cards; every other retrieval hit
 * collapses behind a count, so the cards always line up with what was said.
 */

/**
 * The page a citation points at, as a thumbnail.
 *
 * It reads the same `/source-page` bytes the reader shows — the exact render
 * the parser failed on — and it is `pointer-events-none`, so a preview can
 * never take the click that a card is there for.
 */
function CitationPreview({ url, x, y }: { url: string; x: number; y: number }) {
  const { t } = useTranslation();
  const state = useBinarySource(apiUrl(url), "image/png");
  const image = state.kind === "ready" ? state.objectUrl : null;
  const left = Math.min(Math.max(8, x), Math.max(8, window.innerWidth - 244));
  const top = Math.min(Math.max(8, y), Math.max(8, window.innerHeight - 320));
  return (
    <div
      data-citation-preview="true"
      className="pointer-events-none fixed z-tooltip w-[228px] overflow-hidden rounded-lg border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] shadow-lg"
      style={{ left, top }}
    >
      {image ? (
        <SourceImage src={image} alt={t("Citation page preview")} className="block h-auto w-full" />
      ) : (
        <div role="status" className="p-3 text-[11px] text-[var(--dt-color-ink-3)]">
          {state.kind === "error"
            ? t("This page's thumbnail could not be opened right now.")
            : t("Loading preview…")}
        </div>
      )}
    </div>
  );
}

export default function CitationSources({
  events,
  answer,
  sessionId,
  messageId,
  isStreaming = false,
  onPeekCitation,
  onJumpToCitation,
}: {
  events: CitationEvent[];
  answer?: string;
  sessionId?: string | null;
  messageId?: number;
  isStreaming?: boolean;
  /** Optional inline split-drawer preview handler (provided by `/chat`, omitted inside ReadingCompanion). */
  onPeekCitation?: (
    citation: Citation,
    openFullReader: (targetPage?: number) => Promise<void>,
  ) => void;
  /** Optional in-place jump handler (provided by ReadingWorkspace) so clicking a citation in dual-pane reading jumps the left PDF without leaving or wiping the companion chat. */
  onJumpToCitation?: (
    citation: Citation,
    targetPage: number,
    options?: { compare?: boolean },
  ) => boolean | Promise<boolean>;
}) {
  const { t } = useTranslation();
  const live = useMemo(() => toCitations(events), [events]);
  // A reopened conversation carries no `sources` events in its messages — the
  // retrieval events live in the turn trace. Without this fallback the cards
  // show once while streaming and vanish the moment the learner comes back
  // from the reader, which is exactly when they are useful.
  const [traced, setTraced] = useState<Citation[]>([]);
  const needsTrace =
    live.length === 0 && Boolean(sessionId) && typeof messageId === "number" && messageId > 0;
  useEffect(() => {
    if (!needsTrace || !sessionId || typeof messageId !== "number") return;
    let cancelled = false;
    void (async () => {
      try {
        const sources = await loadSourceEvents(sessionId, messageId);
        if (cancelled) return;
        setTraced(toCitations(sources));
      } catch {
        /* a missing trace is not an error worth showing: no cards, no noise */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [needsTrace, sessionId, messageId]);

  const citations = live.length > 0 ? live : traced;
  const [showAll, setShowAll] = useState(false);
  const [compareOpen, setCompareOpen] = useState(false);
  const compareRef = useRef<HTMLDivElement>(null);

  // Cards answer "where does this sentence come from?" — so they are keyed to
  // the pages the sentence names. Retrieval routinely pulls a dozen chunks from
  // neighbouring pages; those stay one click behind a count.
  const { primary, extra } = useMemo(
    () => partitionCitations(citations, answer || ""),
    [answer, citations],
  );
  const answerHasCitedPages = useMemo(
    () => citedPages(answer || "").size > 0,
    [answer],
  );

  const router = useRouter();
  const [busy, setBusy] = useState<string>("");
  const [menu, setMenu] = useState<{ x: number; y: number; citation: Citation } | null>(null);
  const [preview, setPreview] = useState<{ citation: Citation; x: number; y: number } | null>(null);
  const [flipKey, setFlipKey] = useState<string | null>(null);
  const hoverTimer = useRef<number | null>(null);

  const cancelHover = useCallback(() => {
    if (hoverTimer.current !== null) {
      window.clearTimeout(hoverTimer.current);
      hoverTimer.current = null;
    }
    setPreview(null);
    window.dispatchEvent(
      new CustomEvent<CitationHoverDetail>(CITATION_HOVER_EVENT, {
        detail: { page: 0, active: false },
      }),
    );
  }, []);

  const startHover = useCallback((citation: Citation, element: HTMLElement) => {
    if (citation.readerPage === null) return;
    window.dispatchEvent(
      new CustomEvent<CitationHoverDetail>(CITATION_HOVER_EVENT, {
        detail: { page: citation.readerPage, active: true },
      }),
    );
    if (!citation.previewUrl) return;
    if (hoverTimer.current !== null) window.clearTimeout(hoverTimer.current);
    hoverTimer.current = window.setTimeout(() => {
      const rect = element.getBoundingClientRect();
      setPreview({ citation, x: rect.right + 10, y: rect.top });
    }, 300);
  }, []);

  const open = useCallback(
    async (
      citation: Citation,
      options?: { compare?: boolean; page?: number },
    ) => {
      if (citation.readerPage === null) return;
      const requestedPage =
        typeof options?.page === "number" && options.page >= 1
          ? Math.floor(options.page)
          : citation.readerPage;
      setBusy(citation.key);
      cancelHover();
      try {
        if (onJumpToCitation) {
          const handled = await onJumpToCitation(citation, requestedPage, options);
          if (handled) return;
        }
        // A citation already knows the book and the page. If a collection holds
        // the book, reuse it (making the book the active tab); if it does not,
        // create the collection here instead of sending the learner off to find
        // it — opening a workspace is a deterministic action, not a decision.
        const response = await apiFetch(apiUrl("/api/reading/workspaces"), { cache: "no-store" });
        if (!response.ok) throw new Error(`workspaces ${response.status}`);
        const payload = (await response.json()) as { workspaces?: Workspace[] };
        // Same book in several collections: prefer the one already showing it
        // (its active tab), then the most recently used collection. Sorting the
        // candidates makes the rule explicit instead of "first one wins".
        const holders = (payload.workspaces || []).filter((candidate) =>
          (candidate.tabs || []).some((tab) => tab.material?.material_id === citation.materialId),
        );
        holders.sort((a, b) => {
          const aActive = a.active_material_id === citation.materialId ? 1 : 0;
          const bActive = b.active_material_id === citation.materialId ? 1 : 0;
          if (aActive !== bActive) return bActive - aActive;
          return (b.updated_at || 0) - (a.updated_at || 0);
        });
        let workspace = holders[0];
        if (!workspace?.workspace_id) {
          const create = (materialId: string) =>
            createReadingWorkspace({
              title: citation.title || t("Reading"),
              material_ids: [materialId],
            });
          try {
            const created = await create(citation.materialId);
            workspace = {
              workspace_id: created.workspace_id,
              tabs: created.tabs || [],
              active_material_id: created.active_material_id ?? citation.materialId,
            };
          } catch (error) {
            // A book can be indexed for retrieval and still have no reading
            // material — it has never been opened here. The citation carries
            // the exact KB path and sha256, so register that same content with
            // the upload path's own ingest, then retry the one deterministic
            // action (create the workspace) instead of failing the click.
            if (
              !/unknown reading material/i.test(
                error instanceof Error ? error.message : String(error),
              )
            ) {
              throw error;
            }
            const ensured = await ensureReadingMaterial({
              kb_name: citation.kbName,
              document_key: citation.documentKey,
              source_digest: citation.digest,
              title: citation.title,
            });
            if (!ensured.available) {
              throw new CitedSourceUnavailable(
                ensured.reason || "ingest_failed",
                ensured.detail,
              );
            }
            const created = await create(ensured.material_id || citation.materialId);
            workspace = {
              workspace_id: created.workspace_id,
              tabs: created.tabs || [],
              active_material_id:
                created.active_material_id ?? (ensured.material_id || citation.materialId),
            };
          }
        } else if (workspace.active_material_id !== citation.materialId) {
          // The collection was last open on another book; switch the tab before
          // navigating or the reader lands on the wrong material.
          const activated = await activateReadingMaterial(workspace.workspace_id, citation.materialId);
          if (activated.active_material_id !== citation.materialId) {
            throw new Error("The cited material did not become active");
          }
          workspace = activated;
        }
        // The jump target is the physical page the retrieval layer recorded;
        // `citation.page` is only the printed label shown on the card.
        const materialId = workspace.active_material_id || citation.materialId;
        const targetPage =
          typeof options?.page === "number" && options.page >= 1
            ? Math.floor(options.page)
            : citation.readerPage;
        const sameAsCited = targetPage === citation.readerPage;
        const params = new URLSearchParams({ unit: String(targetPage), material: materialId });
        if (sameAsCited && citation.bbox) params.set("bbox", citation.bbox.join(","));
        if (sameAsCited && citation.bboxSpace) params.set("bboxSpace", citation.bboxSpace);
        // A page-only source cannot be marked, and pretending otherwise is the
        // "clicked a citation and landed on nothing" report. The reader lands on
        // the page and says which way the source is thin, so the click is never
        // mistaken for a highlight that failed.
        if (citation.locatorOnly) params.set("locatorOnly", "1");
        // Not every source carries a rect (text chunks do not), so the excerpt
        // travels too: the reader can then find the sentence in the text layer
        // and mark it, instead of landing on an unmarked page.
        const quote = sameAsCited ? citation.quote : undefined;
        if (quote) params.set("quote", quote);
        // Remember where we came from: when already inside this reading workspace
        // (e.g. compare drawer), stay on the active reading session route instead
        // of stripping `/sessions/<id>` and wiping the companion chat.
        const readingBase = `/learning/reading/${workspace.workspace_id}`;
        const alreadyInWorkspace =
          typeof window !== "undefined" &&
          window.location.pathname.startsWith(readingBase);
        if (!alreadyInWorkspace) {
          params.set("from", "chat");
          if (sessionId) params.set("session", sessionId);
        }
        // The reader arrives with its query stripped (see ReadingWorkspace), so
        // the target also travels through the parked hand-off. The URL params
        // stay for the case where they do survive.
        writeReaderTarget({
          workspaceId: workspace.workspace_id,
          materialId,
          page: targetPage,
          bbox: sameAsCited ? citation.bbox : undefined,
          ...(sameAsCited && citation.bboxSpace ? { bboxSpace: citation.bboxSpace } : {}),
          quote,
          ...(citation.locatorOnly ? { locatorOnly: true } : {}),
          ...(alreadyInWorkspace ? {} : { from: "chat" as const, session: sessionId ?? "" }),
          message: typeof messageId === "number" ? messageId : undefined,
          compare: options?.compare === true,
          ts: Date.now(),
        });
        const targetPath =
          alreadyInWorkspace && sessionId
            ? `${readingBase}/sessions/${encodeURIComponent(sessionId)}`
            : readingBase;
        const href = `${targetPath}?${params.toString()}`;
        // Shared element: the card is named, and the reader's page column
        // carries the same name, so the browser can carry the card into the
        // page instead of cutting. Browsers without View Transitions — and
        // reduced-motion users — simply navigate.
        const viewDocument = document as Document & {
          startViewTransition?: (callback: () => void) => { finished: Promise<void> };
        };
        const reduced =
          typeof window !== "undefined" &&
          window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
        if (viewDocument.startViewTransition && !reduced) {
          setFlipKey(citation.key);
          await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
          const transition = viewDocument.startViewTransition(() => {
            router.push(href);
          });
          transition.finished.finally(() => setFlipKey(null));
        } else {
          router.push(href);
        }
      } catch (error) {
        // No dead end: the page number stays in the message, and the action goes
        // where the learner can fix the cause themselves. A source that is
        // genuinely unusable says *which* way it is broken — "missing file" and
        // "scan without a text layer" need different actions, so they must not
        // collapse into the same sentence.
        const action = {
          label: t("Open Learning Space"),
          onClick: () => router.push("/space"),
        };
        if (error instanceof CitedSourceUnavailable) {
          const message = t("Page {{page}} could not be opened. {{reason}}. Check or reimport the book in Learning Space.", {
            page: citation.page,
            reason: t(UNAVAILABLE_REASON[error.reason]),
          });
          notify(message, {
            tone: "error",
            action,
          });
        } else {
          notify(t("Page {{page}} could not be opened. Open the book in Learning Space.", { page: citation.page }), {
            tone: "error",
            action,
          });
        }
      } finally {
        setBusy("");
      }
    },
    [cancelHover, messageId, onJumpToCitation, router, sessionId, t],
  );

  const visualInspected = useMemo(
    () => extractVisualInspectedPages(events),
    [events],
  );
  const ragNoMatch = useMemo(() => hasRagNoMatch(events), [events]);

  const pageCitations = citations.filter(c => c.readerPage !== null);
  const renderCard = (citation: Citation) => {
    if (citation.readerPage === null) {
      const label = citation.sectionLocator
        ? t("citation.sectionLabel", { locator: citation.sectionLocator })
        : t("citation.sectionEvidence");
      const caption = <>{citation.title} · {label}</>;
      const action = "min-h-11 max-w-full break-words rounded-lg border border-border bg-card px-3 py-2 text-left text-sm hover:bg-secondary focus-visible:outline-ring";
      return onPeekCitation ? (
        <button key={citation.key} type="button" className={action}
          onClick={() => onPeekCitation(citation, async () => {})}>
          {caption}
        </button>
      ) : (
        <details key={citation.key} className="w-full min-w-0">
          <summary className={action}>{caption}</summary>
          <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-relaxed">
            {citation.quote || t("citation.noSectionText")}
          </p>
        </details>
      );
    }
    const isVisualVerified =
      Boolean(citation.documentKey) &&
      visualInspected.has(`${citation.documentKey}:${citation.readerPage}`);
    return (
    <div key={citation.key} className="flex min-w-0 max-w-full flex-col items-start gap-0.5">
      {/* The excerpt rides on BOTH the hover tooltip and the native title: the
          title is what accessibility tooling and the citation acceptance reader
          (dt-flash-accept) use to state which text the card claims. */}
      <Tooltip
        label={citation.title}
        className="min-w-0 max-w-full"
        description={citation.excerpt || undefined}
        as="span"
      >
        <button
          type="button"
          onClick={() => {
            if (onPeekCitation && citation.kbName && citation.documentKey) {
              cancelHover();
              onPeekCitation(citation, (targetPage) =>
                open(citation, { page: targetPage }),
              );
              return;
            }
            void open(citation);
          }}
          onContextMenu={(event) => {
          event.preventDefault();
          setMenu({ x: event.clientX, y: event.clientY, citation });
        }}
        onPointerEnter={(event) => startHover(citation, event.currentTarget)}
        onPointerLeave={cancelHover}
        onFocus={(event) => startHover(citation, event.currentTarget)}
        onBlur={cancelHover}
        style={{ viewTransitionName: flipKey === citation.key ? "dt-citation-open" : undefined }}
        disabled={busy === citation.key}
        className="group flex min-w-0 max-w-full items-center gap-1.5 rounded-lg border border-[color-mix(in_srgb,var(--foreground)_12%,var(--border))] px-2.5 py-1.5 text-left text-xs transition hover:border-[var(--primary)] hover:bg-[color-mix(in_srgb,var(--primary)_6%,transparent)] disabled:opacity-60"
      >
        <BookOpen className="h-3.5 w-3.5 shrink-0 text-[var(--muted-foreground)]" />
        <span className="min-w-0 truncate font-medium text-[var(--foreground)]">{citation.title}</span>
        <span className="shrink-0 whitespace-nowrap text-[var(--muted-foreground)]">
          {t("Page {{page}}", { page: citation.page })}
          {citation.printedPage ? ` ${t("(printed p.{{p}})", { p: citation.printedPage })}` : ""}
        </span>
        {isVisualVerified ? (
          <span
            data-testid="citation-visual-verified"
            title={t("Original page image inspected by vision model")}
            className="inline-flex shrink-0 items-center gap-0.5 rounded bg-primary/10 px-1 py-0.5 text-[11px] font-medium text-[var(--primary)]"
          >
            <Eye className="h-2.5 w-2.5" aria-hidden="true" />
            {t("Visual")}
          </span>
        ) : null}
        {citation.locatorOnly ? (
          // "Only a locator": the retrieval layer knew the page and nothing
          // else. Marking it on the card is what keeps the click honest — the
          // reader will open the page, not pretend it found the passage.
          <span
            data-citation-locator-only="true"
            aria-label={t("This source has only a page number; there is no text to highlight.")}
            className="shrink-0 rounded border border-[var(--border)] px-1 text-[11px] leading-4 text-[var(--muted-foreground)]"
          >
            {t("Locate only")}
          </span>
        ) : null}
        </button>
      </Tooltip>
    </div>
    );
  };

  if (citations.length === 0) {
    if (!ragNoMatch || isStreaming) return null;
    return (
      <div
        role="status"
        data-testid="rag-no-match-notice"
        className="mt-2.5 inline-flex items-center gap-1.5 text-[11.5px] text-[var(--muted-foreground)]"
      >
        <Info className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
        <span>
          {t(
            "No direct match in the selected knowledge base — answered using general knowledge.",
          )}
        </span>
      </div>
    );
  }

  return (
    <div data-study-actions="" className="mt-3 flex min-w-0 max-w-full items-start gap-1.5">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {primary.map(renderCard)}
        {extra.length > 0 ? (
          showAll ? (
            extra.map(renderCard)
          ) : (
            <button
              type="button"
              onClick={() => setShowAll(true)}
              className="text-xs text-[var(--muted-foreground)] underline-offset-2 hover:text-[var(--foreground)] hover:underline"
            >
              {primary.length > 0 || answerHasCitedPages
                ? t("{{total}} additional retrieved sources", { total: extra.length })
                : t("No page cited in the answer · {{total}} retrieved sources", { total: extra.length })}
            </button>
          )
        ) : null}
      </div>
      {pageCitations.length > 0 && (<div ref={compareRef} className="relative w-fit shrink-0 whitespace-nowrap text-xs text-muted-foreground">
        <Tooltip label={t("Compare")} description={t("Formula areas may be garbled — trust the original page image.")} suppressed={compareOpen} side="top">
          <button
            type="button"
            data-citation-compare="true"
            aria-label={t("Compare")}
            aria-haspopup={pageCitations.length > 1 ? "menu" : undefined}
            aria-expanded={pageCitations.length > 1 ? compareOpen : undefined}
            onClick={() => {
              if (pageCitations.length === 1) void open(pageCitations[0], { compare: true });
              else setCompareOpen(value => !value);
            }}
            className="inline-flex h-7 w-7 items-center justify-center rounded hover:bg-muted hover:text-foreground"
          >
            <Columns2 size={14} aria-hidden="true" />
          </button>
        </Tooltip>
        {compareOpen && (
          <AnchoredMenu anchor={compareRef} setOpen={setCompareOpen} label={t("Citation sources")}>
            {pageCitations.map(citation => (
              <button
                type="button"
                role="menuitem"
                key={citation.key}
                onClick={() => {
                  setCompareOpen(false);
                  compareRef.current?.querySelector("button")?.focus();
                  void open(citation, { compare: true });
                }}
                className="break-words rounded px-2 py-1.5 text-left hover:bg-muted"
              >
                {t("Page {{page}} of {{title}}", { page: citation.page, title: citation.title })}
              </button>
            ))}
          </AnchoredMenu>
        )}
      </div>)}
      {preview ? (
        <CitationPreview url={preview.citation.previewUrl as string} x={preview.x} y={preview.y} />
      ) : null}
      {menu ? (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          label={t("Citation sources")}
          items={[
            {
              label: t("Copy original text"),
              onSelect: () => {
                const text = menu.citation.quote || menu.citation.excerpt || menu.citation.title;
                void navigator.clipboard?.writeText(text);
              },
            },
            {
              label: t("Open in reader"),
              onSelect: () => void open(menu.citation),
            },
          ]}
          onClose={() => setMenu(null)}
        />
      ) : null}
    </div>
  );
}

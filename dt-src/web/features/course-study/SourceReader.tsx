"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { memo, useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { BookOpen, ChevronLeft, ChevronRight, Minus, Plus, Quote, X } from "lucide-react";
import type { JumpRequest, SelectionPayload } from "@/components/reading/PdfDocumentView";
import { getMaterial, type AnnotationItem, type MaterialDetail, type UnitKind } from "@/lib/reading-api";
import { stepPdfZoom, MAX_PDF_ZOOM, MIN_PDF_ZOOM } from "@/lib/reading-zoom";
import type { Material, Selection } from "./api";
import { readerUrl, selection, sourceTitle, studyError } from "./core";

function LoadingSource() {
  const { t } = useTranslation();
  return <p role="status" className="study-meta p-5">{t("Loading")}</p>;
}

const Pdf = dynamic(() => import("@/components/reading/PdfDocumentView").then(m => m.PdfDocumentView), {
  ssr: false, loading: LoadingSource,
});
const TextSource = dynamic(() => import("@/components/reading/TextUnitView").then(m => m.TextUnitView), {
  ssr: false, loading: LoadingSource,
});
const annotations: AnnotationItem[] = [];

type Props = {
  file: Material;
  titleBar?: ReactNode;
  hideFullLink?: boolean;
  pageOverlay?: (page: number) => ReactNode;
  workspaceId: string;
  jump: JumpRequest;
  onPage: (locator: number) => void;
  onNavigate: (locator: number) => void;
  onSelect?: (source: Selection) => void;
  zoom: number;
  onZoom: (scale: number) => void;
};

function PageField({ current, total, label, onNavigate }: {
  current: number; total: number; label: string; onNavigate: (locator: number) => void;
}) {
  const [draft, setDraft] = useState<string | null>(null);
  function commit() {
    const value = Number(draft);
    if (Number.isInteger(value) && value >= 1 && value <= total && value !== current) onNavigate(value);
    setDraft(null);
  }
  return (
    <form className="inline-flex items-center gap-2 tabular-nums" onSubmit={event => { event.preventDefault(); commit(); }}>
      <input type="text" inputMode="numeric" className="h-11 rounded-md bg-transparent text-center hover:bg-muted"
        size={Math.max(3, String(total).length + 1)} maxLength={String(total).length}
        aria-label={label} value={draft ?? current} onFocus={event => event.target.select()}
        onChange={event => setDraft(event.target.value.replace(/\D/g, ""))} onBlur={commit}
        onKeyDown={event => { if (event.key === "Escape") setDraft(null); }} />
      <span className="study-meta">/ {total}</span>
    </form>
  );
}

/** Keep the viewer mounted on page turns. Only a document or a revision starts
 * a new viewer. A distant jump must not adopt an intermediate scroll report. */
function SourceReader({ file, titleBar, hideFullLink, pageOverlay, workspaceId, jump, onPage, onNavigate, onSelect, zoom, onZoom }: Props) {
  const { t } = useTranslation();
  const [detail, setDetail] = useState<MaterialDetail>();
  const [error, setError] = useState("");
  const [reload, setReload] = useState(0);
  const [location, setLocation] = useState(jump.locator);
  const [quote, setQuote] = useState<SelectionPayload | null>(null);
  const target = useRef(jump);
  const previousNonce = useRef(jump.nonce);
  const ready = useRef(false);
  const isPdf = file.format === "pdf";

  useEffect(() => {
    let ignore = false;
    void getMaterial(file.material_id).then(data => {
      if (ignore) return;
      if ((data.revision ?? 1) !== file.revision || data.material_id !== file.material_id) {
        setError("study.changed");
      } else setDetail(data);
    }).catch(reason => { if (!ignore) setError(studyError(reason, "study.sourceFailed")); });
    return () => { ignore = true; };
  }, [file.material_id, file.revision, reload]);

  const report = useCallback((n: number) => {
    if (!ready.current && n !== target.current.locator) return;
    ready.current = true;
    setLocation(n);
    onPage(n);
  }, [onPage]);

  // The PDF and reflow viewers report their own measured position. A nonce
  // barrier also covers the first callback immediately after an external jump.
  const visible = useCallback((n: number) => {
    if (previousNonce.current !== jump.nonce) {
      previousNonce.current = jump.nonce;
      target.current = jump;
      ready.current = false;
      setLocation(jump.locator);
      setQuote(null);
    }
    report(n);
  }, [jump, report]);
  const settled = useCallback((nonce: number) => {
    if (nonce === jump.nonce) report(jump.locator);
  }, [jump, report]);

  if (error) return (
    <div role="alert" className="p-6">
      {t(error)}
      <button type="button" className="study-action" onClick={() => { setError(""); setReload(prev => prev + 1); }}>{t("Retry")}</button>
    </div>
  );
  if (!detail) return <LoadingSource />;

  const viewer = {
    materialId: file.material_id, unitCount: file.unit_count, jump, annotations,
    onSelection: setQuote, onVisibleLocatorChange: visible,
  };
  const full = readerUrl(selection(file, location), workspaceId);

  return (
    <div className="relative flex h-full min-h-0 min-w-0 flex-col">
      <div className="flex min-h-12 flex-wrap items-center justify-between gap-x-2 border-b border-border bg-card px-3">
        {titleBar}
        {isPdf && <>
        <div className="flex items-center">
          <button type="button" className="study-tool" disabled={location <= 1} aria-label={t("study.previous")}
            onClick={() => onNavigate(location - 1)}><ChevronLeft size={16} aria-hidden /></button>
          <PageField current={location} total={file.unit_count} label={t("study.pageNumber")} onNavigate={onNavigate} />
          <button type="button" className="study-tool" disabled={location >= file.unit_count} aria-label={t("study.next")}
            onClick={() => onNavigate(location + 1)}><ChevronRight size={16} aria-hidden /></button>
        </div>
        <div className="flex items-center">
          <button className="study-tool" type="button" disabled={zoom <= MIN_PDF_ZOOM} aria-label={t("study.smaller")}
            onClick={() => onZoom(stepPdfZoom(zoom, -1))}><Minus size={16} aria-hidden /></button>
          <button type="button" className="study-tool tabular-nums" aria-label={t("study.fit")} onClick={() => onZoom(1)}>
            {Math.round(zoom * 100)}%
          </button>
          <button className="study-tool" type="button" disabled={zoom >= MAX_PDF_ZOOM} aria-label={t("study.larger")}
            onClick={() => onZoom(stepPdfZoom(zoom, 1))}><Plus size={16} aria-hidden /></button>
        </div>
        {!hideFullLink && <Link href={full} className="study-action" prefetch={false}><BookOpen size={16} aria-hidden />{t("study.fullReader")}</Link>}
        </>}
      </div>
      <div className="min-h-0 min-w-0 flex-1">
        {isPdf ? <Pdf {...viewer} workspaceId={workspaceId} materialTitle={file.title} materialRevision={file.revision}
          pageOverlay={pageOverlay} onJumpSettled={settled} zoomScale={zoom} onZoomChange={onZoom} />
          : file.format === "text" ? <TextSource {...viewer} unit={file.unit as UnitKind}
            contentFormat={detail.content_format} sourceType={detail.source_type} />
          : <Link href={full} className="study-action m-4 text-primary">{t("study.fullReader")}</Link>}
      </div>
      {quote && onSelect && <div className="absolute inset-x-3 bottom-4 z-10 mx-auto flex w-fit max-w-full items-center gap-2 rounded-lg border border-border bg-card p-1">
        <button type="button" className="study-action text-primary" disabled={quote.quote.length > 2000}
          onMouseDown={event => event.preventDefault()}
          onClick={() => {
            onSelect(selection(file, quote.locator, quote.quote));
            setQuote(null);
          }}>
          <Quote size={16} aria-hidden />
          {quote.quote.length > 2000 ? t("study.shorten") : t("study.quoteAt", { location: sourceTitle(t, file, quote.locator) })}
        </button>
        <button type="button" className="study-tool" aria-label={t("Close")} onClick={() => setQuote(null)}>
          <X size={16} aria-hidden />
        </button>
      </div>}
    </div>
  );
}

export default memo(SourceReader);

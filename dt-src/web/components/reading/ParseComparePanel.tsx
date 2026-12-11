"use client";

/**
 * Page-vs-parse spot check (P3 / T10) for an open reading material.
 *
 * Drag the seam, see the original page on the left and the extracted text on
 * the right. Why it exists: a PDF page can look perfect and still be parsed
 * into `y D x2` (a math font with no ToUnicode map turns `=` into `D`), and the
 * learner only discovers that when an answer misreads a formula. Putting the
 * two views on the same page turns "the model is probably right" into "I can
 * see whether the text under the answer matches the page".
 *
 * This component owns the data (two existing endpoints, no new storage) and
 * delegates every pixel and every key binding to ``ParseCompareSlider``, which
 * the knowledge-base import review reuses against a KB's own parse.
 *
 *   • original page  `GET /api/knowledge-bases/{kb}/source-page?source_path=&page=`
 *   • parsed text    `GET /api/reading/materials/{id}/units/{locator}`
 */

import { useEffect, useState } from "react";
import dynamic from "next/dynamic";
import { useTranslation } from "react-i18next";

import { apiFetch, apiUrl } from "@/lib/api";
import { getUnitText, type MaterialDetail } from "@/lib/reading-api";

import { ParseCompareSlider } from "./ParseCompareSlider";

const PageCorrectionPanel = dynamic(() => import("./PageCorrectionPanel"), { ssr: false });

export interface ParseComparePanelProps {
  material: MaterialDetail;
  locator: number;
  onNavigate: (locator: number) => void;
  onClose: () => void;
  onApplied?: () => Promise<unknown>;
}

export function ParseComparePanel(props: ParseComparePanelProps) {
  if (props.material.render_mode === "pdf") {
    return <PageCorrectionPanel key={`${props.material.material_id}:${props.locator}`} {...props} />;
  }
  return <LegacyParseComparePanel {...props} />;
}

function LegacyParseComparePanel({
  material,
  locator,
  onNavigate,
  onClose,
}: ParseComparePanelProps) {
  const { t } = useTranslation();
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageError, setImageError] = useState("");
  const [text, setText] = useState<string | null>(null);
  const [textError, setTextError] = useState("");

  const knowledgeBase = material.knowledge_base ?? "";
  const sourcePath = material.filename;
  const canShowPage = material.render_mode === "pdf" && Boolean(knowledgeBase);

  // Parsed text for this page. Re-read on every page turn: a spot check is
  // about one page at a time, and caching would hide a re-parse.
  useEffect(() => {
    let alive = true;
    setText(null);
    setTextError("");
    getUnitText(material.material_id, locator)
      .then((unit) => {
        if (alive) setText(unit.text);
      })
      .catch((err: unknown) => {
        if (alive) setTextError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      alive = false;
    };
  }, [material.material_id, locator]);

  // Page image, authenticated like every other API read. The endpoint renders
  // from the knowledge base's own raw copy, so what is on screen is the source
  // the parser actually read.
  useEffect(() => {
    if (!canShowPage) {
      setImageUrl(null);
      setImageError(
        t("The original page is available for PDFs imported through a knowledge base."),
      );
      return;
    }
    let alive = true;
    let objectUrl: string | null = null;
    setImageUrl(null);
    setImageError("");
    const query = new URLSearchParams({
      source_path: sourcePath,
      page: String(locator),
    });
    apiFetch(
      apiUrl(
        `/api/knowledge-bases/${encodeURIComponent(knowledgeBase)}/source-page?${query.toString()}`,
      ),
      { cache: "no-store" },
    )
      .then(async (response) => {
        if (!response.ok) {
          const detail = await response.text().catch(() => "");
          throw new Error(detail || `HTTP ${response.status}`);
        }
        return response.blob();
      })
      .then((blob) => {
        if (!alive) return;
        objectUrl = URL.createObjectURL(blob);
        setImageUrl(objectUrl);
      })
      .catch((err: unknown) => {
        if (alive) setImageError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      alive = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
    // `t` is intentionally omitted: this effect must not refetch on language
    // change, and the error string is the only translated value.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canShowPage, knowledgeBase, sourcePath, locator]);

  return (
    <ParseCompareSlider
      locator={locator}
      pageCount={material.unit_count}
      extractor={material.extractor}
      text={text}
      textError={textError}
      imageUrl={imageUrl}
      imageError={imageError}
      onNavigate={onNavigate}
      onClose={onClose}
    />
  );
}

export default ParseComparePanel;

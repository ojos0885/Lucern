"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  Atom,
  BookmarkPlus,
  BookOpenCheck,
  Check,
  Copy,
  EyeOff,
  FileCode2,
  Languages,
  Loader2,
  MessageSquare,
  PenLine,
  Pin,
  ScanText,
  Settings,
  Sparkles,
  X,
} from "lucide-react";
import { READER_PIN_SNIP_EVENT } from "./StickyPinTray";
import { useTranslation } from "react-i18next";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import { extractBase64FromDataUrl } from "@/lib/file-attachments";
import {
  smartCommitQuestions,
  smartExtractQuestions,
  type SmartHarvestedItem,
} from "@/lib/closed-loop-api";
import { notify } from "@/lib/notifications";
import { practiceMarkdown } from "@/lib/practice-content";
import { activeWorkspaceId } from "@/lib/workspace-scope";
import {
  extractReadingOcr,
  getReadingOcrCapabilities,
  type OfflineOcrMode,
  type ReadingOcrCapabilities,
  type ReadingOcrExtractResponse,
} from "@/features/reading-ocr/transport/offline-ocr-client";
import { READER_ASK_EVENT } from "./reading-actions-context";
import { READER_CLEAR_FLASH_EVENT } from "@/lib/reading-reader-action";
import {
  detectSampleMaterialKind,
  isExperienceChapterKind,
  publishSampleFormulaSnip,
} from "./workspace/sample-material-helpers";
import { Button } from "@/shared/ui/Button";
import { Dialog } from "@/shared/ui/Dialog";
import {
  collectProtectedSubmitRects,
  computeSafeFloatingPosition,
  toRectLike,
} from "@/shared/ui/floating-collision";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import Tooltip from "@/shared/ui/Tooltip";
import type { TooltipSide } from "@/shared/ui/tooltip-position";
import type { PdfAreaSnipOverlayProps, SnipCapture } from "./pdf-snip-types";
import { QuickFollowUpPanel, QuickFollowUpTrigger } from "./QuickFollowUpChips";
import {
  createAmberAnchorId,
  saveAmberAnchor,
} from "@/lib/reading-amber-anchors";
import { dispatchReadingFastFollowUp } from "@/lib/reading-fast-ask";
import {
  FormulaAnatomyHost,
  useFormulaAnatomyOpen,
} from "@/features/formula-anatomy/components/FormulaAnatomyHost";
import { dispatchOpenFormulaAnatomy } from "@/features/formula-anatomy/model/events";
import { extractFormulaFromSelection } from "@/features/formula-anatomy/model/formula-detect";

const FALLBACK_BAR_WIDTH = 560;
const FALLBACK_BAR_HEIGHT = 40;

function computeSnipBarPosition(
  screenRect: SnipCapture["screenRect"],
  measuredWidth: number,
  measuredHeight: number,
  excludeBar?: Element | null,
  pane?: DOMRect,
): { left: number; top: number; side: TooltipSide; maxWidth: number } {
  const vw = typeof window !== "undefined" ? window.innerWidth : 1024;
  const vh = typeof window !== "undefined" ? window.innerHeight : 768;
  // The PDF shares its window with an outline and a companion. Keep the
  // toolbar in the reader, including when translated labels wrap onto two rows.
  const leftEdge = pane?.width ? Math.max(0, pane.left) : 0;
  const rightEdge = pane?.width ? Math.min(vw, pane.right) : vw;
  const maxWidth = Math.max(120, rightEdge - leftEdge - 24);
  const width = Math.min(measuredWidth || FALLBACK_BAR_WIDTH, maxWidth);
  const height = measuredHeight > 0 ? measuredHeight : FALLBACK_BAR_HEIGHT;
  const anchor = toRectLike({
    left: screenRect.left,
    top: screenRect.top,
    width: screenRect.width,
    height: screenRect.height,
  });
  const placed = computeSafeFloatingPosition({
    anchor,
    panel: { width, height, minHeight: height },
    preferredSide: "bottom",
    align: "start",
    viewport: { width: vw, height: vh },
    gap: 10,
    margin: 12,
    avoidRects: collectProtectedSubmitRects(excludeBar),
  });
  const left = Math.max(leftEdge + 12, Math.min(placed.left, rightEdge - width - 12));
  return { left, top: placed.top, side: placed.side, maxWidth };
}

const ImageOcclusionModal = dynamic(
  () => import("./ImageOcclusionModal").then((m) => m.ImageOcclusionModal),
  { ssr: false },
);

type Props = Pick<
  PdfAreaSnipOverlayProps,
  "materialId" | "materialTitle" | "materialKind" | "onExitSnipMode" | "onSaveExcerpt"
> & {
  initialCapture: SnipCapture;
  scrollRef?: PdfAreaSnipOverlayProps["scrollRef"];
  workspaceId?: string;
  onModalOpenChange?: (open: boolean) => void;
  onDismiss: () => void;
};

export function PdfSnipActions({
  initialCapture,
  scrollRef,
  materialId,
  materialTitle = "",
  materialKind = "general",
  workspaceId,
  onSaveExcerpt,
  onExitSnipMode,
  onModalOpenChange,
  onDismiss,
}: Props) {
  const { t, i18n } = useTranslation();
  const isZh = (i18n.language || "zh").startsWith("zh");
  const fallbackShortLabel = (zhText: string, enText: string) =>
    isZh ? zhText : enText;
  const [capture, setCapture] = useState<SnipCapture | null>(initialCapture);
  const barRef = useRef<HTMLDivElement>(null);
  const [barPos, setBarPos] = useState<ReturnType<typeof computeSnipBarPosition> | null>(null);

  const [occlusionCapture, setOcclusionCapture] = useState<SnipCapture | null>(
    null,
  );
  const [harvesting, setHarvesting] = useState(false);
  const [savingExcerpt, setSavingExcerpt] = useState(false);
  const [committing, setCommitting] = useState(false);
  const [visionRequired, setVisionRequired] = useState<{
    message: string;
    capture: SnipCapture;
  } | null>(null);
  const [manualStem, setManualStem] = useState("");
  const [manualAnswer, setManualAnswer] = useState("");
  const [submittingManual, setSubmittingManual] = useState(false);
  const [harvestPreview, setHarvestPreview] = useState<{
    token: string;
    items: SmartHarvestedItem[];
    selectedIds: Set<string>;
    answerOverrides: Record<string, string>;
    target: "mistakes" | "bank";
    capture: SnipCapture;
  } | null>(null);
  const [ocrMode, setOcrMode] = useState<OfflineOcrMode>("auto");
  const [ocrCaps, setOcrCaps] = useState<ReadingOcrCapabilities | null>(null);
  const [extractingOcr, setExtractingOcr] = useState(false);
  const [dissectingFormula, setDissectingFormula] = useState(false);
  const formulaAnatomyOpen = useFormulaAnatomyOpen();
  const [savingWiki, setSavingWiki] = useState(false);
  const [ocrResult, setOcrResult] = useState<
    (ReadingOcrExtractResponse & { capture: SnipCapture; mode: OfflineOcrMode }) | null
  >(null);
  const [ocrError, setOcrError] = useState<string | null>(null);
  const [copiedKind, setCopiedKind] = useState<"latex" | "markdown" | null>(null);
  const [wikiSavedIngestId, setWikiSavedIngestId] = useState<string | null>(null);
  const [followUpOpen, setFollowUpOpen] = useState(false);

  const resolvedWorkspace = workspaceId ?? activeWorkspaceId();

  const hasModalOpen = Boolean(
    occlusionCapture ||
      visionRequired ||
      harvestPreview ||
      ocrResult !== null ||
      extractingOcr ||
      dissectingFormula ||
      formulaAnatomyOpen,
  );
  useEffect(() => {
    onModalOpenChange?.(hasModalOpen);
    return () => onModalOpenChange?.(false);
  }, [hasModalOpen, onModalOpenChange]);

  const dismiss = useCallback(() => {
    onDismiss();
    setCapture(null);
    setHarvestPreview(null);
    setVisionRequired(null);
    setOcrResult(null);
    setOcrError(null);
    setWikiSavedIngestId(null);
    setManualStem("");
    setManualAnswer("");
    setFollowUpOpen(false);
  }, [onDismiss]);

  const handleQuickFollowUp = (prompt: string) => {
    if (!capture) return;
    const base64 = extractBase64FromDataUrl(capture.dataUrl);
    const detectedSample = detectSampleMaterialKind(undefined, materialTitle);
    if (detectedSample && !isExperienceChapterKind(detectedSample)) {
      publishSampleFormulaSnip({
        locator: capture.locator,
        imageDataUrl: capture.dataUrl,
        ts: Date.now(),
      });
    }
    const anchorId = createAmberAnchorId();
    if (materialId) {
      saveAmberAnchor({
        anchorId,
        materialId,
        locator: capture.locator,
        rects: [capture.normRect],
        quote: `[p.${capture.locator}]`,
        question: prompt,
        source: "snip",
        createdAt: Date.now(),
      });
    }
    dispatchReadingFastFollowUp({
      question: prompt,
      quote: `[p.${capture.locator}]`,
      locator: capture.locator,
      rects: [capture.normRect],
      source: "snip",
      anchorId,
      imageBase64: base64,
      imageDataUrl: capture.dataUrl,
      imageMimeType: "image/png",
    });
    dismiss();
    onExitSnipMode?.();
  };

  const handleAskCompanion = (breakdown = false) => {
    if (!capture) return;
    const base64 = extractBase64FromDataUrl(capture.dataUrl);
    const detectedSample = detectSampleMaterialKind(undefined, materialTitle);
    if (detectedSample && !isExperienceChapterKind(detectedSample)) {
      publishSampleFormulaSnip({
        locator: capture.locator,
        imageDataUrl: capture.dataUrl,
        ts: Date.now(),
      });
    }
    const prompt = breakdown
      ? t("problemBreakdown.selectedPrompt")
      : t("snip_ask_prompt", { page: capture.locator });
    const accepted = window.dispatchEvent(
      new CustomEvent(READER_ASK_EVENT, {
        cancelable: breakdown,
        detail: {
          ...(breakdown ? { breakdown } : {}),
          locator: capture.locator,
          quote: `[p.${capture.locator}]`,
          prompt,
          attachments: [
            {
              type: "image",
              filename: `page-${capture.locator}-snip.png`,
              base64,
              mime_type: "image/png",
            },
          ],
        },
      }),
    );
    if (!accepted) return;
    dismiss();
    onExitSnipMode?.();
  };

  const handleAcademicTranslate = () => {
    if (!capture) return;
    const base64 = extractBase64FromDataUrl(capture.dataUrl);
    const prompt = t("snip_translate_prompt", {
      page: capture.locator,
    });
    window.dispatchEvent(
      new CustomEvent(READER_ASK_EVENT, {
        detail: {
          locator: capture.locator,
          quote: `[p.${capture.locator}]`,
          prompt,
          attachments: [
            {
              type: "image",
              filename: `page-${capture.locator}-translate.png`,
              base64,
              mime_type: "image/png",
            },
          ],
        },
      }),
    );
    dismiss();
    onExitSnipMode?.();
  };

  const handleDissectSnipFormula = async () => {
    if (!capture || dissectingFormula || extractingOcr) return;
    setDissectingFormula(true);
    try {
      const base64 = extractBase64FromDataUrl(capture.dataUrl);
      const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
      const res = await extractReadingOcr(
        {
          image_base64: base64,
          mode: "formula",
          language: lang,
          material_id: materialId,
          page_1based: capture.locator,
          bbox_norm: capture.normRect,
          save_to_wiki: false,
        },
        resolvedWorkspace,
      );
      const extracted =
        res.latex.trim() ||
        extractFormulaFromSelection(res.markdown) ||
        res.markdown.trim();
      dispatchOpenFormulaAnatomy({
        latex: extracted,
        context: res.markdown || materialTitle,
        materialId,
        currentPage: capture.locator,
        materialKind,
        source: "pdf_snip",
      });
    } catch {
      dispatchOpenFormulaAnatomy({
        latex: "",
        context: materialTitle,
        materialId,
        currentPage: capture.locator,
        materialKind,
        source: "pdf_snip",
      });
    } finally {
      setDissectingFormula(false);
    }
  };

  const handleExtractOfflineOcr = async (
    overrideMode?: OfflineOcrMode,
    overrideCapture?: SnipCapture,
  ) => {
    const targetCapture = overrideCapture ?? ocrResult?.capture ?? capture;
    if (!targetCapture || extractingOcr) return;
    const targetMode = overrideMode ?? ocrMode;
    if (overrideMode) {
      setOcrMode(overrideMode);
    }
    setExtractingOcr(true);
    setOcrError(null);
    setWikiSavedIngestId(null);
    void getReadingOcrCapabilities({ workspaceId: resolvedWorkspace })
      .then((caps) => setOcrCaps(caps))
      .catch(() => {
        /* capabilities hint is best-effort */
      });
    try {
      const base64 = extractBase64FromDataUrl(targetCapture.dataUrl);
      const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
      const res = await extractReadingOcr(
        {
          image_base64: base64,
          mode: targetMode,
          language: lang,
          material_id: materialId,
          page_1based: targetCapture.locator,
          bbox_norm: targetCapture.normRect,
          save_to_wiki: false,
          wiki_title: materialTitle
            ? `${materialTitle} · p.${targetCapture.locator}`
            : `p.${targetCapture.locator}`,
        },
        resolvedWorkspace,
      );
      setOcrResult({ ...res, capture: targetCapture, mode: targetMode });
      if (!res.ok) {
        setOcrError(
          res.reason ||
            t("offlineOcr.extractFailed", {
              defaultValue: "未能识别该选区，可尝试切换识别模式后重试。",
            }),
        );
      }
    } catch (err) {
      const message =
        err instanceof Error
          ? err.message
          : t("offlineOcr.extractError", {
              defaultValue: "离线识图请求失败，请检查本地服务状态。",
            });
      setOcrResult((prev) =>
        prev ?? {
          ok: false,
          markdown: "",
          latex: "",
          engine: targetMode,
          elapsed_ms: 0,
          reason: message,
          capture: targetCapture,
          mode: targetMode,
        },
      );
      setOcrError(message);
    } finally {
      setExtractingOcr(false);
    }
  };

  const handleCopyOcrText = async (kind: "latex" | "markdown") => {
    if (!ocrResult) return;
    const text =
      kind === "latex"
        ? ocrResult.latex.trim() || ocrResult.markdown.trim()
        : ocrResult.markdown.trim() ||
          (ocrResult.latex.trim() ? `$$\n${ocrResult.latex.trim()}\n$$` : "");
    if (!text) return;
    try {
      await navigator.clipboard?.writeText(text);
      setCopiedKind(kind);
      notify(
        kind === "latex"
          ? t("offlineOcr.copiedLatex", { defaultValue: "已复制 LaTeX" })
          : t("offlineOcr.copiedMarkdown", { defaultValue: "已复制 Markdown" }),
        { tone: "success" },
      );
      window.setTimeout(() => {
        setCopiedKind((cur) => (cur === kind ? null : cur));
      }, 1500);
    } catch {
      notify(
        t("offlineOcr.copyFailed", { defaultValue: "复制失败，请手动选中复制" }),
        { tone: "error" },
      );
    }
  };

  const handleSaveOcrToWiki = async () => {
    if (!ocrResult || savingWiki) return;
    setSavingWiki(true);
    setOcrError(null);
    try {
      const base64 = extractBase64FromDataUrl(ocrResult.capture.dataUrl);
      const lang = (i18n.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";
      const res = await extractReadingOcr(
        {
          image_base64: base64,
          mode: ocrResult.mode,
          language: lang,
          material_id: materialId,
          page_1based: ocrResult.capture.locator,
          bbox_norm: ocrResult.capture.normRect,
          save_to_wiki: true,
          wiki_title: materialTitle
            ? `${materialTitle} · p.${ocrResult.capture.locator}`
            : `p.${ocrResult.capture.locator}`,
        },
        resolvedWorkspace,
      );
      setOcrResult((prev) =>
        prev ? { ...res, capture: prev.capture, mode: prev.mode } : prev,
      );
      if (res.ok && res.ingest_id) {
        setWikiSavedIngestId(res.ingest_id);
        notify(
          t("offlineOcr.savedToWikiToast", {
            defaultValue: "已存入笔记",
          }),
          { tone: "success" },
        );
      } else {
        setOcrError(
          res.reason ||
            t("offlineOcr.saveWikiFailed", {
              defaultValue: "存入笔记失败，请稍后重试。",
            }),
        );
      }
    } catch (err) {
      setOcrError(
        err instanceof Error
          ? err.message
          : t("offlineOcr.saveWikiFailed", {
              defaultValue: "保存到个人知识库失败，请稍后重试。",
            }),
      );
    } finally {
      setSavingWiki(false);
    }
  };

  const handleHarvestFsrs = async () => {
    if (!capture || harvesting || materialKind === "paper") return;
    if (detectSampleMaterialKind(undefined, materialTitle)) {
      publishSampleFormulaSnip({
        locator: capture.locator,
        imageDataUrl: capture.dataUrl,
        ts: Date.now(),
      });
      dismiss();
      onExitSnipMode?.();
      return;
    }
    setHarvesting(true);
    setVisionRequired(null);
    try {
      const base64 = extractBase64FromDataUrl(capture.dataUrl);
      const lang = (i18n.language || "zh").startsWith("zh") ? "zh" : "en";
      const preview = await smartExtractQuestions({
        target: "mistakes",
        file_base64: base64,
        filename: `page-${capture.locator}-snip.png`,
        mime_type: "image/png",
        language: lang,
        material_id: materialId,
        locator: capture.locator,
        bbox: capture.bbox,
        strict_vision: true,
      });
      if (preview.vision_required && !preview.items.length) {
        setVisionRequired({
          message:
            preview.vision_message ||
            t("snip_vision_required_fallback"),
          capture,
        });
        return;
      }
      if (!preview.items.length) {
        notify(t("snip_harvest_empty"), { tone: "info" });
        return;
      }
      const answers: Record<string, string> = {};
      for (const it of preview.items) {
        answers[it.item_id] = it.correct_answer || "";
      }
      setHarvestPreview({
        token: preview.token,
        items: preview.items,
        selectedIds: new Set(preview.items.map((it) => it.item_id)),
        answerOverrides: answers,
        target: "mistakes",
        capture,
      });
    } catch (err) {
      notify(
        err instanceof Error ? err.message : t("Failed to extract questions"),
        { tone: "error" },
      );
    } finally {
      setHarvesting(false);
    }
  };

  const handleManualHarvest = async () => {
    if (!visionRequired || submittingManual) return;
    const stem = manualStem.trim();
    if (!stem) return;
    setSubmittingManual(true);
    try {
      const lang = (i18n.language || "zh").startsWith("zh") ? "zh" : "en";
      const combined = manualAnswer.trim()
        ? `${stem}\n${t("Answer")}: ${manualAnswer.trim()}`
        : stem;
      const preview = await smartExtractQuestions({
        target: "mistakes",
        raw_text: combined,
        language: lang,
        material_id: materialId,
        locator: visionRequired.capture.locator,
        bbox: visionRequired.capture.bbox,
      });
      if (!preview.items.length) {
        notify(t("snip_harvest_empty"), { tone: "info" });
        return;
      }
      const answers: Record<string, string> = {};
      for (const it of preview.items) {
        answers[it.item_id] = manualAnswer.trim() || it.correct_answer || "";
      }
      const cap = visionRequired.capture;
      setVisionRequired(null);
      setManualStem("");
      setManualAnswer("");
      setHarvestPreview({
        token: preview.token,
        items: preview.items,
        selectedIds: new Set(preview.items.map((it) => it.item_id)),
        answerOverrides: answers,
        target: "mistakes",
        capture: cap,
      });
    } catch (err) {
      notify(
        err instanceof Error ? err.message : t("Failed to extract questions"),
        { tone: "error" },
      );
    } finally {
      setSubmittingManual(false);
    }
  };

  const handleConfirmHarvest = async () => {
    if (!harvestPreview || committing) return;
    const chosen = harvestPreview.items.filter((it) =>
      harvestPreview.selectedIds.has(it.item_id),
    );
    if (!chosen.length) return;
    setCommitting(true);
    try {
      const committed = await smartCommitQuestions({
        token: harvestPreview.token,
        selected_ids: chosen.map((it) => it.item_id),
        target: harvestPreview.target,
        overrides: chosen.map((it) => ({
          item_id: it.item_id,
          correct_answer:
            harvestPreview.answerOverrides[it.item_id] ?? it.correct_answer,
          material_id: materialId,
          material_title: materialTitle,
          page_locator: harvestPreview.capture.locator,
          bbox: harvestPreview.capture.bbox,
        })),
      });
      notify(
        t("snip_harvest_success", {
          count: committed.imported_count,
          page: harvestPreview.capture.locator,
        }),
        { tone: "success" },
      );
      dismiss();
      onExitSnipMode?.();
    } catch (err) {
      notify(
        err instanceof Error ? err.message : t("Failed to extract questions"),
        { tone: "error" },
      );
    } finally {
      setCommitting(false);
    }
  };

  const handleSaveExcerpt = async () => {
    if (!capture || !onSaveExcerpt || savingExcerpt) return;
    setSavingExcerpt(true);
    try {
      const saved = await onSaveExcerpt({
        locator: capture.locator,
        rects: [capture.normRect],
        bbox: capture.bbox,
      });
      if (!saved) {
        notify(t("That annotation could not be saved."), { tone: "error" });
        return;
      }
    } finally {
      setSavingExcerpt(false);
    }
    notify(
      t("snip_excerpt_saved", { page: capture.locator }),
      { tone: "success" },
    );
    dismiss();
    onExitSnipMode?.();
  };

  const hasSaveExcerpt = Boolean(onSaveExcerpt);
  useLayoutEffect(() => {
    if (!capture || harvestPreview || visionRequired || ocrResult) {
      setBarPos(null);
      return;
    }
    const updatePosition = () => {
      const el = barRef.current;
      if (!el) return;
      const rect = el.getBoundingClientRect();
      // Prefer transform-invariant offsetWidth/offsetHeight so scale(0.96 -> 1) entrance
      // animation never under-measures the snip bar during collision placement.
      const next = computeSnipBarPosition(
        capture.screenRect,
        el.offsetWidth || rect.width,
        el.offsetHeight || rect.height,
        el,
        scrollRef?.current?.getBoundingClientRect(),
      );
      setBarPos((prev) =>
        prev && prev.left === next.left && prev.top === next.top &&
          prev.side === next.side && prev.maxWidth === next.maxWidth
          ? prev
          : next,
      );
    };
    updatePosition();
    const observer =
      typeof ResizeObserver !== "undefined" && barRef.current
        ? new ResizeObserver(updatePosition)
        : undefined;
    if (observer && barRef.current) {
      observer.observe(barRef.current);
      if (scrollRef?.current) observer.observe(scrollRef.current);
    }
    window.addEventListener("resize", updatePosition);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", updatePosition);
    };
  }, [capture, harvestPreview, visionRequired, ocrResult, materialKind, hasSaveExcerpt, i18n.language, followUpOpen, scrollRef]);

  const actionBtnClass =
    "inline-flex h-7 shrink-0 items-center gap-1 rounded-[7px] px-2 text-xs font-medium text-foreground transition-colors hover:bg-secondary disabled:opacity-50";

  return (
    <>
      {capture && !harvestPreview && !visionRequired && !ocrResult && (() => {
        const resolvedBar = barPos ?? computeSnipBarPosition(capture.screenRect, 0, 0);
        return (
        <div
          ref={barRef}
          data-testid="pdf-area-snip-bar"
          data-snip-action-bar="true"
          data-side={resolvedBar.side}
          data-align="start"
          style={{ left: resolvedBar.left, top: resolvedBar.top, maxWidth: resolvedBar.maxWidth }}
          className="fixed z-popover flex max-w-[calc(100vw-24px)] flex-col rounded-[10px] border border-border bg-popover/95 px-1.5 py-1 shadow-[var(--shadow-raised)] backdrop-blur-sm max-sm:!inset-x-3 max-sm:!bottom-3 max-sm:!top-auto max-sm:!left-3"
        >
          <div className="flex flex-wrap items-center justify-center gap-1 sm:justify-start max-sm:justify-center">
          <button
            type="button"
            data-testid="snip-breakdown"
            onClick={() => handleAskCompanion(true)}
            disabled={harvesting || savingExcerpt || extractingOcr}
            className="inline-flex min-h-8 shrink-0 items-center rounded-md border border-border px-2 text-xs font-medium text-primary hover:bg-accent disabled:opacity-50"
          >
            {t("problemBreakdown.action")}
          </button>
          <QuickFollowUpTrigger
            expanded={followUpOpen}
            testId="snip-quick-followup-trigger"
            onToggle={() => setFollowUpOpen((open) => !open)}
          />
          <button
            type="button"
            data-testid="snip-ask-companion"
            onClick={() => handleAskCompanion()}
            disabled={harvesting || savingExcerpt}
            className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-[7px] bg-primary px-2.5 text-xs font-medium text-primary-foreground transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <MessageSquare size={13} className="shrink-0" aria-hidden="true" />
            <span className="whitespace-nowrap">{t("snip_action_ask")}</span>
          </button>

          <span className="mx-0.5 h-4 w-px shrink-0 bg-border" aria-hidden="true" />

          <Tooltip
            label={t("offlineOcr.snipActionTooltip", {
              defaultValue: "离线识别公式或文字",
            })}
            side="top"
          >
            <button
              type="button"
              data-testid="snip-ocr-extract-btn"
              aria-label={t("offlineOcr.snipActionAria", {
                defaultValue: "离线识别公式与文字",
              })}
              disabled={harvesting || savingExcerpt || extractingOcr}
              onClick={() => void handleExtractOfflineOcr()}
              className={actionBtnClass}
            >
              {extractingOcr ? (
                <Loader2
                  size={13}
                  className="shrink-0 animate-spin text-[var(--primary)]"
                  aria-hidden="true"
                />
              ) : (
                <ScanText
                  size={13}
                  className="shrink-0 text-[var(--primary)]"
                  aria-hidden="true"
                />
              )}
              <span className="whitespace-nowrap">
                {t("offlineOcr.snipActionShort", {
                  defaultValue: fallbackShortLabel("识图", "OCR"),
                })}
              </span>
            </button>
          </Tooltip>

          <Tooltip label={t("v130Formula.snipDissectTooltip")} side="top">
            <button
              type="button"
              data-testid="snip-formula-anatomy-btn"
              aria-label={t("v130Formula.dissectAction")}
              disabled={harvesting || savingExcerpt || extractingOcr || dissectingFormula}
              onClick={() => void handleDissectSnipFormula()}
              className={actionBtnClass}
            >
              {dissectingFormula ? (
                <Loader2
                  size={13}
                  className="shrink-0 animate-spin text-[var(--primary)] motion-reduce:animate-none"
                  aria-hidden="true"
                />
              ) : (
                <Atom
                  size={13}
                  className="shrink-0 text-[var(--primary)]"
                  aria-hidden="true"
                />
              )}
              <span className="whitespace-nowrap">{t("v130Formula.dissectShort")}</span>
            </button>
          </Tooltip>

          <Tooltip label={t("snip_action_translate")} side="top">
            <button
              type="button"
              data-testid="snip-academic-translate"
              aria-label={t("snip_action_translate")}
              disabled={harvesting || savingExcerpt}
              onClick={handleAcademicTranslate}
              className={actionBtnClass}
            >
              <Languages size={13} className="shrink-0 text-primary" aria-hidden="true" />
              <span className="whitespace-nowrap">{t("Translate")}</span>
            </button>
          </Tooltip>

          <Tooltip label={t("r82.paper.stickyPinSnipButton")} side="top">
            <button
              type="button"
              data-testid="snip-pin-figure"
              aria-label={t("r82.paper.stickyPinSnipButton")}
              disabled={harvesting || savingExcerpt}
              onClick={() => {
                if (!capture) return;
                window.dispatchEvent(
                  new CustomEvent(READER_PIN_SNIP_EVENT, {
                    detail: {
                      locator: capture.locator,
                      label: `${materialTitle || t("r82.paper.stickyPinDefaultLabel")} · p.${capture.locator}`,
                      imageDataUrl: capture.dataUrl,
                      bbox: capture.bbox,
                    },
                  }),
                );
                dismiss();
                onExitSnipMode?.();
              }}
              className={actionBtnClass}
            >
              <Pin size={13} className="shrink-0 text-primary" aria-hidden="true" />
              <span className="whitespace-nowrap">
                {t("snip_short_pin", {
                  defaultValue: fallbackShortLabel("钉图", "Pin"),
                })}
              </span>
            </button>
          </Tooltip>

          {onSaveExcerpt && (
            <Tooltip label={t("snip_action_excerpt")} side="top">
              <button
                type="button"
                data-testid="snip-save-excerpt"
                aria-label={t("snip_action_excerpt")}
                disabled={harvesting || savingExcerpt}
                onClick={() => void handleSaveExcerpt()}
                className={actionBtnClass}
              >
                <BookmarkPlus size={13} className="shrink-0 text-primary" aria-hidden="true" />
                <span className="whitespace-nowrap">{t("Excerpt")}</span>
              </button>
            </Tooltip>
          )}

          {materialKind !== "paper" && (
            <>
              <Tooltip label={t("snip_action_harvest")} side="top">
                <button
                  type="button"
                  data-testid="snip-harvest-fsrs"
                  aria-label={t("snip_action_harvest")}
                  disabled={harvesting || savingExcerpt}
                  onClick={() => void handleHarvestFsrs()}
                  className={actionBtnClass}
                >
                  {harvesting ? (
                    <Loader2
                      size={13}
                      className="shrink-0 animate-spin text-primary"
                      aria-hidden="true"
                    />
                  ) : (
                    <Sparkles
                      size={13}
                      className="shrink-0 text-primary"
                      aria-hidden="true"
                    />
                  )}
                  <span className="whitespace-nowrap">
                    {t("snip_short_harvest", {
                      defaultValue: fallbackShortLabel("录题", "Harvest"),
                    })}
                  </span>
                </button>
              </Tooltip>

              <Tooltip label={t("r82.occlusion.snipButton")} side="top">
                <button
                  type="button"
                  data-testid="snip-make-occlusion"
                  aria-label={t("r82.occlusion.snipButton")}
                  disabled={harvesting || savingExcerpt}
                  onClick={() => {
                    if (!capture) return;
                    setOcclusionCapture(capture);
                    setCapture(null);
                  }}
                  className={actionBtnClass}
                >
                  <EyeOff
                    size={13}
                    className="shrink-0 text-warning"
                    aria-hidden="true"
                  />
                  <span className="whitespace-nowrap">
                    {t("snip_short_occlusion", {
                      defaultValue: fallbackShortLabel("遮挡卡", "Occlude"),
                    })}
                  </span>
                </button>
              </Tooltip>
            </>
          )}

          <button
            type="button"
            data-testid="snip-dismiss-btn"
            aria-label={t("Dismiss")}
            onClick={() => {
              dismiss();
              window.dispatchEvent(new CustomEvent(READER_CLEAR_FLASH_EVENT));
              onExitSnipMode?.();
            }}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-[7px] text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground"
          >
            <X size={13} aria-hidden="true" />
          </button>
          </div>
          {followUpOpen && (
            <QuickFollowUpPanel
              testIdPrefix="snip-followup"
              onSubmitPrompt={handleQuickFollowUp}
            />
          )}
        </div>
        );
      })()}

      {ocrResult && (
        <Dialog
          open
          size="lg"
          onClose={() => {
            setOcrResult(null);
            setOcrError(null);
            setWikiSavedIngestId(null);
          }}
          closeLabel={t("Dismiss")}
          title={t("offlineOcr.dialogTitle", {
            page: ocrResult.capture.locator,
            defaultValue: "选区离线识别 · 第 {{page}} 页",
          })}
        >
          <div
            data-testid="snip-ocr-result-dialog"
            data-snip-action-bar="true"
            className="flex flex-col gap-3"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div
                data-testid="snip-ocr-mode-selector"
                className="flex flex-wrap items-center gap-1.5"
              >
                {(
                  [
                    {
                      id: "auto",
                      testId: "snip-ocr-mode-auto",
                      label: t("offlineOcr.modeAuto", { defaultValue: "自动" }),
                    },
                    {
                      id: "formula",
                      testId: "snip-ocr-mode-formula",
                      label: t("offlineOcr.modeFormula", { defaultValue: "公式" }),
                    },
                    {
                      id: "text",
                      testId: "snip-ocr-mode-umi-ocr",
                      label: t("offlineOcr.modeUmiOcr", { defaultValue: "Umi-OCR" }),
                    },
                    {
                      id: "vlm",
                      testId: "snip-ocr-mode-vlm",
                      label: t("offlineOcr.modeVlm", { defaultValue: "VLM" }),
                    },
                  ] as const
                ).map((item) => {
                  const active = ocrResult.mode === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      data-testid={item.testId}
                      disabled={extractingOcr || savingWiki}
                      onClick={() =>
                        void handleExtractOfflineOcr(item.id, ocrResult.capture)
                      }
                      className={`inline-flex min-h-[32px] items-center rounded-lg border px-2.5 text-xs font-medium transition-colors disabled:opacity-50 ${
                        active
                          ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                          : "border-[var(--border)] bg-[var(--secondary)] text-[var(--foreground)] hover:bg-[var(--accent)]"
                      }`}
                    >
                      {item.label}
                    </button>
                  );
                })}
              </div>

              <div className="flex flex-wrap items-center gap-1.5 text-xs">
                {ocrResult.engine ? (
                  <span
                    data-testid="snip-ocr-engine-badge"
                    className="rounded-full border border-success/30 bg-[var(--secondary)] px-2.5 py-0.5 font-medium text-[var(--success)]"
                  >
                    {ocrResult.engine}
                  </span>
                ) : null}
                {ocrResult.elapsed_ms > 0 ? (
                  <span className="text-[var(--muted-foreground)] tabular-nums">
                    {t("offlineOcr.elapsedMs", {
                      ms: Math.round(ocrResult.elapsed_ms),
                      defaultValue: "{{ms}} ms",
                    })}
                  </span>
                ) : null}
                {ocrCaps &&
                !ocrCaps.local_formula_ocr_available &&
                !ocrCaps.umi_ocr_available &&
                !ocrCaps.vlm_available ? (
                  <span className="text-[var(--warning)]">
                    {t("offlineOcr.noEngineHint", {
                      defaultValue: "请在设置中安装离线识别包或启动 Umi-OCR",
                    })}
                  </span>
                ) : null}
              </div>
            </div>

            {ocrError ? (
              <p
                data-testid="snip-ocr-error"
                className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs text-danger-text"
              >
                {ocrError}
              </p>
            ) : null}

            <div className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-3">
              <div className="mb-1.5 flex items-center justify-between text-xs font-medium text-[var(--muted-foreground)]">
                <span>
                  {t("offlineOcr.katexPreviewHeading", {
                    defaultValue: "公式与排版预览",
                  })}
                </span>
                {extractingOcr ? (
                  <span className="inline-flex items-center gap-1 text-[var(--primary)]">
                    <Loader2 size={12} className="animate-spin" aria-hidden="true" />
                    {t("offlineOcr.recognizing", { defaultValue: "识别中…" })}
                  </span>
                ) : null}
              </div>
              <div
                data-testid="snip-ocr-katex-preview"
                className="min-h-[48px] max-h-48 overflow-auto text-[14px] leading-relaxed text-[var(--foreground)]"
              >
                {ocrResult.markdown || ocrResult.latex ? (
                  <InlineMathText
                    text={
                      ocrResult.markdown.trim() ||
                      `$$${ocrResult.latex.trim()}$$`
                    }
                    inlineDisplayMath
                  />
                ) : (
                  <span className="text-xs text-[var(--muted-foreground)]">
                    {t("offlineOcr.emptyResult", {
                      defaultValue: "暂无识别文本。",
                    })}
                  </span>
                )}
              </div>
            </div>

            {(ocrResult.latex || ocrResult.markdown) && (
              <div className="rounded-xl border border-[var(--border)] bg-[var(--card)] p-2.5">
                <div className="mb-1 flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)]">
                  <FileCode2 size={12} aria-hidden="true" />
                  <span>
                    {t("offlineOcr.rawSourceHeading", {
                      defaultValue: "LaTeX / Markdown 源码",
                    })}
                  </span>
                </div>
                <pre
                  data-testid="snip-ocr-raw-source"
                  className="max-h-28 overflow-auto whitespace-pre-wrap break-words font-mono text-xs text-[var(--foreground)]"
                >
                  {ocrResult.markdown.trim() || ocrResult.latex.trim()}
                </pre>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)] pt-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  type="button"
                  data-testid="snip-ocr-anatomy-btn"
                  disabled={!(ocrResult.latex.trim() || ocrResult.markdown.trim())}
                  icon={<Atom size={13} />}
                  onClick={() => {
                    const extracted =
                      ocrResult.latex.trim() ||
                      extractFormulaFromSelection(ocrResult.markdown) ||
                      ocrResult.markdown.trim();
                    const page = ocrResult.capture.locator;
                    const ctx = ocrResult.markdown || materialTitle;
                    setOcrResult(null);
                    setOcrError(null);
                    dispatchOpenFormulaAnatomy({
                      latex: extracted,
                      context: ctx,
                      materialId,
                      currentPage: page,
                      materialKind,
                      source: "pdf_snip",
                    });
                  }}
                >
                  {t("v130Formula.dissectAction")}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  type="button"
                  data-testid="snip-ocr-copy-latex"
                  disabled={!(ocrResult.latex || ocrResult.markdown)}
                  icon={
                    copiedKind === "latex" ? (
                      <Check size={13} />
                    ) : (
                      <Copy size={13} />
                    )
                  }
                  onClick={() => void handleCopyOcrText("latex")}
                >
                  {t("offlineOcr.copyLatex", { defaultValue: "复制 LaTeX" })}
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  type="button"
                  data-testid="snip-ocr-copy-markdown"
                  disabled={!(ocrResult.markdown || ocrResult.latex)}
                  icon={
                    copiedKind === "markdown" ? (
                      <Check size={13} />
                    ) : (
                      <Copy size={13} />
                    )
                  }
                  onClick={() => void handleCopyOcrText("markdown")}
                >
                  {t("offlineOcr.copyMarkdown", {
                    defaultValue: "复制 Markdown",
                  })}
                </Button>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {wikiSavedIngestId ? (
                  <span
                    data-testid="snip-ocr-wiki-saved"
                    className="inline-flex items-center gap-1 rounded-lg bg-success-surface px-2.5 py-1 text-xs font-medium text-success-foreground"
                  >
                    <Check size={13} aria-hidden="true" />
                    {t("offlineOcr.savedToWikiBadge", {
                      defaultValue: "已存笔记",
                    })}
                  </span>
                ) : (
                  <Button
                    size="sm"
                    variant="primary"
                    type="button"
                    data-testid="snip-ocr-save-wiki"
                    loading={savingWiki}
                    disabled={
                      extractingOcr ||
                      !ocrResult.ok ||
                      !(ocrResult.markdown.trim() || ocrResult.latex.trim())
                    }
                    icon={!savingWiki ? <BookOpenCheck size={13} /> : undefined}
                    onClick={() => void handleSaveOcrToWiki()}
                  >
                    {t("offlineOcr.saveToWikiBtn", {
                      defaultValue: "存入笔记",
                    })}
                  </Button>
                )}
              </div>
            </div>
          </div>
        </Dialog>
      )}

      {occlusionCapture && (
        <ImageOcclusionModal
          open
          materialId={materialId}
          materialTitle={materialTitle}
          locator={occlusionCapture.locator}
          normRect={occlusionCapture.normRect}
          bbox={occlusionCapture.bbox}
          imageDataUrl={occlusionCapture.dataUrl}
          onClose={() => {
            setOcclusionCapture(null);
            dismiss();
            onExitSnipMode?.();
          }}
        />
      )}

      {visionRequired && !harvestPreview && (
        <Dialog
          open
          onClose={() => setVisionRequired(null)}
          closeLabel={t("Dismiss")}
          title={t("snip_vision_required_title")}
        >
          <div
            data-testid="snip-vision-required-card"
            data-snip-action-bar="true"
            className="flex flex-col gap-3"
          >
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
              {visionRequired.message}
            </p>

            <div className="flex flex-wrap items-center gap-2">
              <Link
                href="/settings/document-parsing"
                data-testid="snip-open-vision-settings"
                className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--primary)] px-2.5 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90"
              >
                <Settings size={12} />
                {t("snip_configure_vision_cta")}
              </Link>
            </div>

            <div className="space-y-2 border-t border-[var(--border)] pt-2.5">
              <div className="flex items-center gap-1.5 text-xs font-medium">
                <PenLine size={12} className="text-[var(--primary)]" />
                <span>{t("snip_manual_entry_title")}</span>
              </div>
              <textarea
                data-testid="snip-manual-stem-input"
                rows={3}
                value={manualStem}
                onChange={(e) => setManualStem(e.target.value)}
                placeholder={t("snip_manual_stem_placeholder")}
                className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-2 text-xs text-[var(--foreground)] focus:ring-1 focus:ring-[var(--primary)]"
              />
              <input
                type="text"
                data-testid="snip-manual-answer-input"
                value={manualAnswer}
                onChange={(e) => setManualAnswer(e.target.value)}
                onKeyDown={(e) => {
                  if (e.nativeEvent.isComposing || e.keyCode === 229) return;
                  if (e.key === "Enter" && manualStem.trim()) {
                    e.preventDefault();
                    void handleManualHarvest();
                  }
                }}
                placeholder={t("snip_manual_answer_placeholder")}
                className="h-8 w-full rounded-lg border border-[var(--border)] bg-[var(--background)] px-2 text-xs text-[var(--foreground)] focus:ring-1 focus:ring-[var(--primary)]"
              />
              <div className="flex justify-end gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  type="button"
                  onClick={() => setVisionRequired(null)}
                >
                  {t("Cancel")}
                </Button>
                <Button
                  size="sm"
                  variant="primary"
                  type="button"
                  data-testid="snip-manual-submit-btn"
                  loading={submittingManual}
                  disabled={!manualStem.trim()}
                  onClick={() => void handleManualHarvest()}
                >
                  {t("snip_manual_submit_cta")}
                </Button>
              </div>
            </div>
          </div>
        </Dialog>
      )}

      {harvestPreview && (
        <Dialog
          open
          size="lg"
          onClose={() => setHarvestPreview(null)}
          closeLabel={t("Dismiss")}
          title={t("snip_preview_title", {
            count: harvestPreview.items.length,
            page: harvestPreview.capture.locator,
          })}
        >
          <div
            data-testid="snip-harvest-preview-card"
            data-snip-action-bar="true"
            className="flex min-h-0 flex-col"
          >
            <div className="flex items-center gap-1.5 border-b border-[var(--border)] bg-[var(--background)] px-3.5 py-2 text-xs">
              <span className="text-[var(--muted-foreground)]">
                {t("snip_preview_target")}
              </span>
              {(["mistakes", "bank"] as const).map((mode) => (
                <Button
                  size="sm"
                  variant={harvestPreview.target === mode ? "primary" : "secondary"}
                  key={mode}
                  type="button"
                  data-testid={`snip-target-${mode}`}
                  onClick={() =>
                    setHarvestPreview((prev) =>
                      prev ? { ...prev, target: mode } : null,
                    )
                  }
                >
                  {mode === "mistakes"
                    ? t("snip_target_mistakes")
                    : t("snip_target_bank")}
                </Button>
              ))}
            </div>

            <ul className="flex-1 space-y-2 overflow-y-auto p-3 text-xs">
              {harvestPreview.items.map((item) => {
                const checked = harvestPreview.selectedIds.has(item.item_id);
                return (
                  <li
                    key={item.item_id}
                    className="rounded-xl border border-[var(--border)] bg-[var(--background)] p-2.5"
                  >
                    <label className="flex cursor-pointer items-start gap-2">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() =>
                          setHarvestPreview((prev) => {
                            if (!prev) return null;
                            const next = new Set(prev.selectedIds);
                            if (next.has(item.item_id)) next.delete(item.item_id);
                            else next.add(item.item_id);
                            return { ...prev, selectedIds: next };
                          })
                        }
                        className="mt-1 accent-[var(--primary)]"
                      />
                      <div className="min-w-0 flex-1 space-y-1.5">
                        <div className="leading-relaxed">
                          <MarkdownRenderer
                            content={practiceMarkdown(item.question)}
                          />
                        </div>
                        <div className="flex items-center gap-1.5">
                          <span className="shrink-0 text-xs font-medium text-[var(--muted-foreground)]">
                            {t("Answer")}:
                          </span>
                          <input
                            type="text"
                            data-testid={`snip-answer-input-${item.item_id}`}
                            value={
                              harvestPreview.answerOverrides[item.item_id] ?? ""
                            }
                            onChange={(e) => {
                              const val = e.target.value;
                              setHarvestPreview((prev) =>
                                prev
                                  ? {
                                      ...prev,
                                      answerOverrides: {
                                        ...prev.answerOverrides,
                                        [item.item_id]: val,
                                      },
                                    }
                                  : null,
                              );
                            }}
                            className="h-7 min-w-0 flex-1 rounded-md border border-[var(--border)] bg-[var(--card)] px-2 text-xs text-[var(--foreground)]"
                          />
                        </div>
                      </div>
                    </label>
                  </li>
                );
              })}
            </ul>

            <div className="flex items-center justify-end gap-2 border-t border-[var(--border)] px-3.5 py-2.5">
              <Button
                size="sm"
                variant="secondary"
                type="button"
                onClick={() => setHarvestPreview(null)}
                disabled={committing}
              >
                {t("Cancel")}
              </Button>
              <Button
                size="sm"
                variant="primary"
                type="button"
                data-testid="snip-harvest-confirm-btn"
                loading={committing}
                disabled={harvestPreview.selectedIds.size === 0}
                icon={!committing ? <Check size={13} /> : undefined}
                onClick={() => void handleConfirmHarvest()}
              >
                {t("snip_preview_confirm", {
                  count: harvestPreview.selectedIds.size,
                })}
              </Button>
            </div>
          </div>
        </Dialog>
      )}
      <FormulaAnatomyHost />
    </>
  );
}

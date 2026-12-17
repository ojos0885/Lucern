"use client";

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { READING_MATERIALS } from "@/lib/learning-routes";
import {
  DeterministicVerificationBadge,
  TEN_SUBJECT_VERIFIER_META,
  type StemSubjectId,
  type VerificationEngineType,
  type VerifiedQuantityItem,
} from "@/shared/ui/DeterministicVerificationBadge";
import {
  CUSTOM_LECTURE_OPEN_EVENT,
  consumePendingCustomLecture,
  setCustomLectureHostActive,
  type OpenCustomLectureDetail,
} from "../model/custom-lecture-events";
import type {
  CustomLectureLanguage,
  SolverDomain,
  VerifiedFactSheet,
} from "../transport/custom-lecture-api";
import {
  CustomLectureHostModal,
  type CustomLectureClosureSlotContext,
  type CustomLectureSubtitleSlotContext,
  type CustomLectureVerificationSlotContext,
} from "./CustomLectureHostModal";
import { LectureQuickCheckOverlay } from "./LectureQuickCheckOverlay";
import type { PdfReferenceJumpTarget } from "./WhiteboardPdfReferenceRail";
import { WhiteboardSubtitleBar } from "./WhiteboardSubtitleBar";

function resolveBadgeSubject(
  subjectHint: string | undefined,
  domain: SolverDomain,
): StemSubjectId {
  const hint = (subjectHint ?? "").trim() as StemSubjectId;
  if (hint && hint in TEN_SUBJECT_VERIFIER_META) {
    return hint;
  }
  switch (domain) {
    case "physics_mechanics":
    case "physics_circuit":
      return "h_phys";
    case "chemistry_stoichiometry":
      return "h_chem";
    case "calculus":
      return "u_calc";
    case "linear_algebra":
      return "u_linalg";
    default:
      return "h_math";
  }
}

function resolveBadgeEngine(
  subjectId: StemSubjectId,
  domain: SolverDomain,
): VerificationEngineType {
  if (domain === "physics_mechanics" || domain === "physics_circuit") {
    return "physics_dimensional";
  }
  if (domain === "chemistry_stoichiometry") {
    return "chem_stoichiometry";
  }
  return TEN_SUBJECT_VERIFIER_META[subjectId].engineType;
}

function buildFactQuantities(
  facts: VerifiedFactSheet,
  labels: { result: string; expression: string },
): VerifiedQuantityItem[] {
  const items: VerifiedQuantityItem[] = [];
  const finalAns = facts.computed_values?.final_answer;
  if (typeof finalAns === "string" && finalAns.trim()) {
    items.push({
      label: labels.result,
      value: finalAns.trim(),
    });
  }
  for (const expr of facts.expressions.slice(0, 3)) {
    const clean = expr.trim();
    if (clean) {
      items.push({
        label: labels.expression,
        value: clean,
      });
    }
  }
  return items;
}

export default function CustomLectureTheaterHost() {
  const router = useRouter();
  const { t, i18n } = useTranslation();
  const [initialPending] = useState<OpenCustomLectureDetail | null>(() =>
    consumePendingCustomLecture(),
  );
  const [open, setOpen] = useState(() => Boolean(initialPending));
  const [detail, setDetail] = useState<OpenCustomLectureDetail | null>(
    () => initialPending,
  );

  const language: CustomLectureLanguage = (i18n.language || "zh")
    .toLowerCase()
    .startsWith("en")
    ? "en"
    : "zh";

  useEffect(() => {
    setCustomLectureHostActive(true);
    const handleOpen = (event: Event) => {
      const next = (event as CustomEvent<OpenCustomLectureDetail>).detail;
      if (!next?.request) return;
      setDetail({ ...next });
      setOpen(true);
    };
    window.addEventListener(CUSTOM_LECTURE_OPEN_EVENT, handleOpen);
    return () => {
      window.removeEventListener(CUSTOM_LECTURE_OPEN_EVENT, handleOpen);
      setCustomLectureHostActive(false);
    };
  }, []);

  const handleClose = useCallback(() => {
    setOpen(false);
  }, []);

  const handleOpenInReader = useCallback(
    (target: PdfReferenceJumpTarget) => {
      if (detail?.onOpenInReader) {
        detail.onOpenInReader(target);
        setOpen(false);
        return;
      }
      setOpen(false);
      const params = new URLSearchParams();
      params.set("material", target.materialId);
      params.set("unit", String(Math.max(1, target.pageNumber)));
      if (target.quoteLocator) params.set("quote", target.quoteLocator);
      router.push(`${READING_MATERIALS}?${params.toString()}`);
    },
    [detail, router],
  );

  const renderSubtitleBar = useCallback((ctx: CustomLectureSubtitleSlotContext) => {
    const zeroBasedIndex = Math.max(0, ctx.frameIndex - 1);
    return (
      <WhiteboardSubtitleBar
        frameId={ctx.frame.frame_id}
        narration={ctx.frame.narration}
        language={ctx.language}
        paceMode={ctx.paceMode}
        hidePaceModeControl
        frameIndex={zeroBasedIndex}
        totalFrames={ctx.totalFrames}
        isFinalFrame={zeroBasedIndex >= ctx.totalFrames - 1}
        onPrevFrame={ctx.onPrevFrame}
        onNextFrame={ctx.onNextFrame}
      />
    );
  }, []);

  const renderVerificationBadge = useCallback(
    (ctx: CustomLectureVerificationSlotContext) => {
      const subjectId = resolveBadgeSubject(
        detail?.request.subject_hint,
        ctx.verifiedFacts.solver_domain,
      );
      const engineType = resolveBadgeEngine(
        subjectId,
        ctx.verifiedFacts.solver_domain,
      );
      const labels = {
        result: t("whiteboard.customLecture.factResult", {
          defaultValue: "Verified result",
        }),
        expression: t("whiteboard.customLecture.factExpression", {
          defaultValue: "Verified expression",
        }),
      };
      return (
        <DeterministicVerificationBadge
          subjectId={subjectId}
          surface="whiteboard"
          engineType={engineType}
          verified={ctx.verifiedFacts.sympy_verified}
          elapsedMs={ctx.verifiedFacts.elapsed_ms ?? null}
          verifiedQuantities={buildFactQuantities(ctx.verifiedFacts, labels)}
          steps={
            ctx.verifiedFacts.verification_summary
              ? [
                  {
                    index: 1,
                    title: ctx.verifiedFacts.verification_summary,
                  },
                ]
              : []
          }
          compact
        />
      );
    },
    [detail?.request.subject_hint, t],
  );

  const renderClosureFooter = useCallback(
    (ctx: CustomLectureClosureSlotContext) => {
      const subjectId = resolveBadgeSubject(
        detail?.request.subject_hint,
        ctx.verifiedFacts.solver_domain,
      );
      const question =
        detail?.request.question_text?.trim() ||
        ctx.closureSeed.capture_title ||
        ctx.lecture.frames[0]?.keypoint_zh ||
        ctx.lecture.kp_id;
      if (!question) return null;
      const finalAns = ctx.verifiedFacts.computed_values?.final_answer;
      const lastFrame = ctx.lecture.frames[ctx.lecture.frames.length - 1];
      return (
        <LectureQuickCheckOverlay
          mode="end_card"
          subjectId={subjectId}
          closureSource={{
            question,
            correct_answer: typeof finalAns === "string" ? finalAns : "",
            explanation: ctx.verifiedFacts.verification_summary || "",
            subject_id: subjectId,
            deck_id: ctx.lecture.deck_id,
            frame_id: lastFrame?.frame_id ?? "",
            question_id: ctx.closureSeed.wrong_question_id ?? undefined,
          }}
        />
      );
    },
    [detail?.request.question_text, detail?.request.subject_hint],
  );

  if (!detail) return null;

  return (
    <CustomLectureHostModal
      open={open}
      onClose={handleClose}
      request={detail.request}
      language={detail.request.language ?? language}
      workspaceId={detail.workspaceId}
      pdfRailSide={detail.pdfRailSide}
      onOpenInReader={handleOpenInReader}
      renderSubtitleBar={renderSubtitleBar}
      renderVerificationBadge={renderVerificationBadge}
      renderClosureFooter={renderClosureFooter}
    />
  );
}

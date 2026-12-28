"use client";

import dynamic from "next/dynamic";
import { useState } from "react";
import MarkdownRenderer from "@/components/common/MarkdownRenderer";
import Link from "next/link";
import { useTranslation } from "react-i18next";
import { displaySessionTitle } from "@/lib/session-title";
import {
  Bookmark,
  CheckCheck,
  ExternalLink,
  History,
  MessageSquare,
  NotebookPen,
  Presentation,
  RotateCcw,
  Tag,
  Trash2,
  X,
} from "lucide-react";

const TaxonomyKcPicker = dynamic(
  () =>
    import("@/features/review/components/TaxonomyKcPicker").then(
      (m) => m.TaxonomyKcPicker,
    ),
  { ssr: false },
);
import type { NotebookCategory, NotebookEntry, EntryLinks } from "@/lib/notebook-api";
import type { CanonicalKcItem } from "@/lib/closed-loop-api";
import { optionIsAnswer, questionResult, questionResultBadge } from "@/lib/question-bank-answers";
import { bookRoute, masterySessionRoute } from "@/lib/learning-routes";
import CategoryMenu from "./CategoryMenu";
import { practiceMarkdown } from "@/lib/practice-content";
import { filterChoiceOptionEntries } from "@/lib/practice-source-clean";
import Tooltip from "@/shared/ui/Tooltip";
import type { PracticeEvidence } from "@/lib/practice-api";
import { dispatchOpenCustomLecture } from "@/features/whiteboard/model/custom-lecture-events";

const SOURCE_LABELS: Record<NotebookEntry["source"], string> = {
  deep_question: "Deep Question",
  mastery_path: "Mastery Path",
  immersive_reading: "Immersive Reading",
  book: "Book",
  partner_chat: "Chat",
  import: "Imported",
};

const ASSESSMENT_TYPE_LABELS: Record<string, string> = {
  quiz: "Quiz",
  focus_check: "Focus Check",
  qualitative: "Qualitative",
  review: "Review",
};

const QUESTION_TYPE_LABELS: Record<string, string> = {
  choice: "Single Choice",
  short: "Short Answer",
  open: "Short Answer",
  written: "Written Answer",
  concept: "Concept Check",
  fill_in_blank: "Fill in the Blank",
  single_choice: "Single Choice",
  multiple_choice: "Single Choice",
  mcq: "Single Choice",
  multi_choice: "Multiple Select",
  true_false: "True or False",
  fill_blank: "Fill in the Blank",
  short_answer: "Short Answer",
  free_response: "Short Answer",
  essay: "Short Answer",
  coding: "Coding",
};

const DIFFICULTY_LABELS: Record<string, string> = {
  easy: "Easy",
  medium: "Medium",
  hard: "Hard",
};

const TREND_LABELS: Record<NotebookEntry["score_trend"], string> = {
  new: "First Attempt",
  improved: "Improved",
  declined: "Declined",
  unchanged: "Unchanged",
};

interface QuestionCardProps {
  entry: NotebookEntry;
  /** T11 chain resolved against the live stores; absent while loading. */
  links?: EntryLinks;
  focused?: boolean;
  evidence?: PracticeEvidence;
  mistakesOnly?: boolean;
  collapseAnswers?: boolean;
  categories: NotebookCategory[];
  selected: boolean;
  disabled: boolean;
  onToggleSelected: () => void;
  onToggleBookmark: () => void;
  onToggleResolved: () => void;
  onDelete: () => void;
  onFile: (categoryId: number) => Promise<boolean>;
  onUnfile: (categoryId: number) => Promise<boolean>;
  onCreateAndFile: (name: string) => Promise<boolean>;
  canonicalKcs?: CanonicalKcItem[];
  onRetagKc?: (
    entryId: number,
    payload: {
      kc_label: string;
      kc_id?: string;
      merge_old_alias?: boolean;
      grade_band?: string;
      subject_id?: string;
      module_id?: string;
    },
  ) => Promise<void>;
  onInspectAttempts?: (entryId: number) => void;
}

function AnswerBlock({
  label,
  body,
  tone,
  isCode,
}: {
  label: string;
  body: string;
  tone: "correct" | "wrong" | "neutral";
  isCode: boolean;
}) {
  const toneClass =
    tone === "wrong"
      ? "border-destructive/30 bg-destructive/10"
      : tone === "correct"
        ? "border-success/30 bg-success-surface"
        : "border-[var(--border)] bg-muted/30";
  const labelClass =
    tone === "wrong"
      ? "text-[var(--danger-text)]"
      : tone === "correct"
        ? "text-[var(--success)]"
        : "text-[var(--muted-foreground)]";

  return (
    <div className={`rounded-[var(--dt-radius-md)] border px-3 py-2 ${toneClass}`}>
      <div className={`mb-1 text-[12.5px] font-medium ${labelClass}`}>
        {label}
      </div>
      <div className="text-[13px] text-[var(--foreground)]">
        {body ? (
          <MarkdownRenderer
            learningTextSize={16}
            content={
              isCode && !body.trimStart().startsWith("```") ? `\`\`\`python\n${body}\n\`\`\`` : body
            }
            variant="prose"
            className="text-[13px] leading-relaxed"
            enableMath
          />
        ) : (
          <span className="text-[var(--muted-foreground)]">—</span>
        )}
      </div>
    </div>
  );
}

/**
 * One bank entry.
 *
 * Reading comes first — question, what was answered, what was right — and
 * the organising controls sit in the header where they are reachable
 * without scrolling past the explanation.
 */
export default function QuestionCard({
  entry,
  links,
  focused = false,
  evidence,
  mistakesOnly = false,
  collapseAnswers = false,
  categories,
  selected,
  disabled,
  onToggleSelected,
  onToggleBookmark,
  onToggleResolved,
  onDelete,
  onFile,
  onUnfile,
  onCreateAndFile,
  canonicalKcs = [],
  onRetagKc,
  onInspectAttempts,
}: QuestionCardProps) {
  const { t } = useTranslation();
  const [answersVisible, setAnswersVisible] = useState(!collapseAnswers);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [kcPopoverOpen, setKcPopoverOpen] = useState(false);
  const resolvedRegistryLabel = entry.knowledge_point_id
    ? canonicalKcs.find((k) => k.kc_id === entry.knowledge_point_id)?.label
    : "";
  const kcDisplayLabel = (
    entry.kc_label ||
    resolvedRegistryLabel ||
    entry.knowledge_point_id ||
    ""
  ).trim();
  const optionEntries = filterChoiceOptionEntries(entry.options as Record<string, unknown> | undefined);
  const hasOptions = optionEntries.length > 0;
  const isCode = entry.question_type === "coding";
  const filed = entry.categories || [];
  const result = questionResult(entry);
  const badge = questionResultBadge(entry);
  const showReviewState =
    !!entry.practice?.is_mistake || mistakesOnly || result === "incorrect" || result === "partial";
  const hasConversationSession =
    !!entry.session_id &&
    !entry.session_id.startsWith("reading-notebook:") &&
    !entry.session_id.startsWith("partner-notebook:");
  const independentProvenance =
    !hasConversationSession &&
    entry.source !== "book" &&
    entry.source !== "immersive_reading" &&
    entry.source !== "mastery_path"
      ? entry.material_title ||
        entry.section_title ||
        (entry.source === "partner_chat" ? displaySessionTitle(entry.session_title, "") : "") ||
        entry.origin_ref ||
        ""
      : "";

  // T11 links. IDs, not titles, are the navigation contract; the label may
  // come from the live title (a rename keeps working) and `status` decides
  // between a link and an explicit "deleted" text.
  const material = links?.material;
  const session = links?.session;
  // A hard-deleted conversation nulls the row's session_id (FK SET NULL) but
  // the resolver reads the id back from origin_ref; keep the chip visible so
  // the learner sees "deleted", not a row that silently lost its provenance.
  const chainSessionId = session?.session_id || entry.session_id;
  const showSessionLink = Boolean(chainSessionId);
  const readingQuery = new URLSearchParams();
  if (material?.page) readingQuery.set("unit", String(material.page));
  if (material?.bbox && material.bbox.length === 4) {
    readingQuery.set("bbox", material.bbox.join(","));
    readingQuery.set("bboxSpace", "normalised");
  }
  readingQuery.set("from", "questions");
  readingQuery.set("question", String(entry.id));
  if (session?.session_id) readingQuery.set("session", session.session_id);
  const materialHref =
    material?.status === "ok"
      ? material.kind === "book"
        ? bookRoute(material.material_id, material.section_id)
        : material.workspace_id
          ? `/learning/reading/${encodeURIComponent(material.workspace_id)}?${readingQuery.toString()}`
          : ""
      : "";
  const sessionParams = new URLSearchParams();
  if (session?.message_id) sessionParams.set("focus", String(session.message_id));
  if (material?.page) sessionParams.set("focusPage", String(material.page));
  sessionParams.set("from", "questions");
  sessionParams.set("entry", String(entry.id));
  const sessionHref =
    session?.status === "ok"
      ? `/chat/${encodeURIComponent(session.session_id)}?${sessionParams.toString()}`
      : "";

  return (
    <li
      data-entry-id={entry.id}
      onClick={onInspectAttempts ? () => onInspectAttempts(entry.id) : undefined}
      className={`group rounded-[var(--dt-radius-xl)] border bg-[var(--card)] px-4 py-3.5 transition-[border-color,box-shadow] duration-[var(--dt-duration-short)] ${
        onInspectAttempts ? "cursor-pointer hover:border-primary/35" : ""
      } ${
        selected
          ? "border-primary/50 shadow-sm ring-1 ring-primary/20"
          : focused
            ? "border-[var(--dt-color-primary)] shadow-sm ring-2 ring-dt-primary/35"
            : "border-[var(--border)] hover:shadow-sm"
      } ${disabled ? "pointer-events-none opacity-50" : ""}`}
    >
      <div className="flex items-start gap-3">
        <input
          type="checkbox"
          checked={selected}
          onChange={onToggleSelected}
          onClick={(e) => e.stopPropagation()}
          aria-label={t("Select")}
          className={`mt-1 h-3.5 w-3.5 shrink-0 cursor-pointer accent-[var(--primary)] transition-opacity ${
            selected ? "opacity-100" : "opacity-70 hover:opacity-100"
          }`}
        />

        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[12.5px]">
            <span
              className={`rounded-[var(--dt-radius-sm)] px-1.5 py-0.5 font-semibold ${badge.className}`}
            >
              {t(badge.label)}
            </span>
            {entry.difficulty && (
              <span
                className={`font-medium ${
                  entry.difficulty === "hard"
                    ? "text-[var(--danger-text)]"
                    : entry.difficulty === "medium"
                      ? "text-[var(--warning)]"
                      : "text-[var(--success)]"
                }`}
              >
                {`· ${t(DIFFICULTY_LABELS[entry.difficulty.toLowerCase()] || entry.difficulty)}`}
              </span>
            )}
            {entry.question_type && (
              <span className="text-[var(--muted-foreground)]">
                {`· ${t(QUESTION_TYPE_LABELS[entry.question_type] || entry.question_type)}`}
              </span>
            )}
            <span className="text-[var(--muted-foreground)]">
              {`· ${t(SOURCE_LABELS[entry.source] || "Unknown Source")}`}
            </span>
            {entry.assessment_type && ASSESSMENT_TYPE_LABELS[entry.assessment_type] ? (
              <span className="text-[var(--muted-foreground)]">
                {`· ${t(ASSESSMENT_TYPE_LABELS[entry.assessment_type])}`}
              </span>
            ) : null}
            {entry.score_trend && (
              <span className="text-[var(--muted-foreground)]">
                {`· ${t(TREND_LABELS[entry.score_trend] || "First Attempt")}`}
              </span>
            )}
            {evidence ? (
              <button
                type="button"
                data-evidence-open="true"
                aria-expanded={evidenceOpen}
                onClick={(e) => {
                  e.stopPropagation();
                  setEvidenceOpen((open) => !open);
                }}
                className="rounded-[var(--dt-radius-sm)] bg-[var(--muted)] px-1.5 py-0.5 text-[12.5px] font-semibold text-[var(--foreground)] hover:bg-muted/70"
              >
                {evidence.state === "independent"
                  ? t("Independent")
                  : evidence.state === "hinted"
                    ? t("Used hints")
                    : evidence.state === "revealed"
                      ? t("Answer revealed")
                      : evidence.state === "unmastered"
                        ? t("Unmastered")
                        : t("Not attempted")}
              </button>
            ) : null}
            {showReviewState && !evidence && (
              <span
                className={`font-semibold ${
                  entry.resolved
                    ? "text-[var(--success)]"
                    : "text-[var(--warning)]"
                }`}
              >
                {`· ${entry.resolved ? t("Resolved") : t("Needs Review")}`}
              </span>
            )}
            <div
              className="relative inline-flex items-center"
              onClick={(e) => e.stopPropagation()}
            >
              <button
                type="button"
                data-testid="question-card-kc-badge"
                aria-expanded={kcPopoverOpen}
                onClick={() => setKcPopoverOpen((open) => !open)}
                className="inline-flex items-center gap-1 rounded-[var(--dt-radius-sm)] border border-primary/25 bg-primary/10 px-2 py-0.5 text-[12.5px] font-medium text-[var(--primary)] transition-colors hover:bg-primary/15"
              >
                <Tag size={11} />
                <span>{kcDisplayLabel || t("kcRetag.untagged")}</span>
              </button>
              {kcPopoverOpen && onRetagKc ? (
                <div className="absolute right-0 top-full z-30 mt-1.5 max-w-[calc(100vw-2.5rem)] sm:left-0 sm:right-auto">
                  <TaxonomyKcPicker
                    entryId={entry.id}
                    initialKcId={entry.knowledge_point_id}
                    initialKcLabel={kcDisplayLabel}
                    initialGradeBand={(entry as { grade_band?: string }).grade_band}
                    initialSubjectId={(entry as { subject_id?: string }).subject_id}
                    initialModuleId={(entry as { module_id?: string }).module_id}
                    canonicalKcs={canonicalKcs}
                    onSaveLegacy={onRetagKc}
                    onClose={() => setKcPopoverOpen(false)}
                    className="max-w-[calc(100vw-2.5rem)]"
                  />
                </div>
              ) : null}
            </div>
          </div>
          {evidence && evidenceOpen ? (
            <dl
              data-evidence-detail="true"
              onClick={(e) => e.stopPropagation()}
              className="mb-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[12.5px] text-[var(--muted-foreground)]"
            >
              <div className="flex gap-1">
                <dt>{t("Hint level")}</dt>
                <dd data-evidence-hint={evidence.hint_level_used}>{evidence.hint_level_used}</dd>
              </div>
              <div className="flex gap-1">
                <dt>{t("Answer revealed")}</dt>
                <dd>{evidence.answer_revealed ? t("Yes") : t("No")}</dd>
              </div>
              <div className="flex gap-1">
                <dt>{t("Attempts")}</dt>
                <dd>{evidence.attempts}</dd>
              </div>
              {evidence.reviewed_at ? (
                <div className="flex gap-1">
                  <dt>{t("Reviewed")}</dt>
                  <dd>{new Date(evidence.reviewed_at * 1000).toLocaleString()}</dd>
                </div>
              ) : null}
              {evidence.state === "unattempted" ? <dd>{t("No graded answers yet")}</dd> : null}
            </dl>
          ) : null}
        </div>

        <div
          className="flex shrink-0 items-center gap-1"
          onClick={(e) => e.stopPropagation()}
        >
          {onInspectAttempts && (
            <>
              <button
                type="button"
                data-testid={`question-card-inspect-${entry.id}`}
                onClick={() => onInspectAttempts(entry.id)}
                disabled={disabled}
                className="rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2 py-1 text-[12px] font-medium text-[var(--foreground)] transition-colors hover:border-primary/40 hover:bg-[var(--muted)] disabled:opacity-40"
              >
                {t("View details")}
              </button>
              <Tooltip label={t("reviewWorkbench.recap.inspectBtn")}>
                <button
                  type="button"
                  data-testid={`question-card-attempts-${entry.id}`}
                  onClick={() => onInspectAttempts(entry.id)}
                  disabled={disabled}
                  aria-label={t("reviewWorkbench.recap.inspectBtn")}
                  className="rounded-[var(--dt-radius-md)] p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-muted/60 hover:text-[var(--foreground)] disabled:opacity-40"
                >
                  <History className="h-3.5 w-3.5" />
                </button>
              </Tooltip>
            </>
          )}
          <CategoryMenu
            categories={categories}
            activeIds={filed.map(category => category.id)}
            disabled={disabled}
            onPick={onFile}
            onUnpick={onUnfile}
            onCreate={onCreateAndFile}
          />
          <Tooltip label={entry.bookmarked ? t("Unmark question") : t("Mark question")}>
            <button
              type="button"
              onClick={onToggleBookmark}
              disabled={disabled}
              aria-label={entry.bookmarked ? t("Unmark question") : t("Mark question")}
              className={`rounded-lg p-1.5 transition-colors disabled:opacity-40 ${
                entry.bookmarked
                  ? "text-[var(--primary)]"
                  : "text-[var(--muted-foreground)] hover:bg-muted/60 hover:text-[var(--foreground)]"
              }`}
            >
              <Bookmark className="h-3.5 w-3.5" fill={entry.bookmarked ? "currentColor" : "none"} />
            </button>
          </Tooltip>
          {showReviewState && (
            <Tooltip label={entry.resolved ? t("Reopen Review") : t("Mark Resolved")}>
              <button
                type="button"
                onClick={onToggleResolved}
                disabled={disabled}
                aria-label={entry.resolved ? t("Reopen Review") : t("Mark Resolved")}
                className={`rounded-[var(--dt-radius-md)] p-1.5 transition-colors disabled:opacity-40 ${
                  entry.resolved
                    ? "text-[var(--success)]"
                    : "text-[var(--muted-foreground)] hover:bg-muted/60 hover:text-[var(--foreground)]"
                }`}
              >
                {entry.resolved ? (
                  <RotateCcw className="h-3.5 w-3.5" />
                ) : (
                  <CheckCheck className="h-3.5 w-3.5" />
                )}
              </button>
            </Tooltip>
          )}
          <Tooltip label={t("Delete")}>
            <button
              type="button"
              onClick={onDelete}
              disabled={disabled}
              aria-label={t("Delete")}
              className="rounded-[var(--dt-radius-md)] p-1.5 text-[var(--muted-foreground)] transition-colors hover:bg-destructive/10 hover:text-[var(--danger-text)] disabled:opacity-40"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </Tooltip>
        </div>
      </div>

      <div
        className="mt-3 min-w-0 text-[14px] text-foreground sm:pl-[1.625rem]"
        data-testid="question-stem"
      >
        <MarkdownRenderer
          learningTextSize={16}
          content={practiceMarkdown(entry.question)}
          variant="prose"
          className="text-[14px] leading-relaxed [overflow-wrap:anywhere] [&_pre]:max-w-full [&_pre]:overflow-x-auto"
          allowHtml={false}
        />
      </div>

      {/* Aligned with the question text: checkbox (0.875rem) + gap (0.75rem). */}
      <div className="mt-3 space-y-2" style={{ paddingLeft: "1.625rem" }}>
        {hasOptions && (
          <div className="space-y-1">
            {optionEntries.map(([key, text]) => {
              const isUserAnswer =
                answersVisible && optionIsAnswer(key, text, entry.user_answer || "");
              const isCorrectAnswer =
                answersVisible && optionIsAnswer(key, text, entry.correct_answer || "");
              const isWrongPick = isUserAnswer && result === "incorrect";
              return (
                <div
                  key={key}
                  className={`flex items-start gap-2.5 rounded-[var(--dt-radius-md)] border px-3 py-1.5 text-[13px] ${
                    isCorrectAnswer
                      ? "border-success/30 bg-success-surface"
                      : isWrongPick
                        ? "border-destructive/30 bg-destructive/10"
                        : "border-transparent bg-muted/30"
                  }`}
                >
                  <span
                    className={`mt-px shrink-0 font-semibold ${
                      isCorrectAnswer
                        ? "text-[var(--success)]"
                        : isWrongPick
                          ? "text-[var(--danger-text)]"
                          : "text-[var(--muted-foreground)]"
                    }`}
                  >
                    {key}.
                  </span>
                  <div
                    className={`min-w-0 flex-1 [overflow-wrap:anywhere] ${
                      isCorrectAnswer || isWrongPick
                        ? "text-[var(--foreground)]"
                        : "text-[var(--muted-foreground)]"
                    }`}
                  >
                    <MarkdownRenderer
                      learningTextSize={16}
                      content={practiceMarkdown(text)}
                      variant="compact"
                      className="font-sans text-[13px] [&_p:first-child]:mt-0 [&_p:last-child]:mb-0 [&_p]:my-0"
                      allowHtml={false}
                    />
                  </div>
                  {isCorrectAnswer && (
                    <span className="mt-px shrink-0 text-[12.5px] font-medium text-[var(--success)]">
                      ✓ {t("Correct")}
                    </span>
                  )}
                  {isWrongPick && (
                    <span className="mt-px shrink-0 text-[12.5px] font-medium text-[var(--danger-text)]">
                      ✗ {t("Your pick")}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
        )}
        <details
          open={collapseAnswers ? undefined : true}
          onClick={(e) => e.stopPropagation()}
          onToggle={event => setAnswersVisible(event.currentTarget.open)}
          className="space-y-2"
        >
          <summary className="cursor-pointer py-1 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]">
            {t("Answer and explanation")}
          </summary>

          {!hasOptions && (
            <div className="grid gap-2 sm:grid-cols-2">
              <AnswerBlock
                label={`${t("Your Answer")}${
                  result === "correct" ? " ✓" : result === "incorrect" ? " ✗" : ""
                }`}
                body={entry.user_answer}
                tone={
                  result === "correct" ? "correct" : result === "incorrect" ? "wrong" : "neutral"
                }
                isCode={isCode}
              />
              <AnswerBlock
                label={t("Reference Answer")}
                body={entry.correct_answer}
                tone="correct"
                isCode={isCode}
              />
            </div>
          )}

          {entry.explanation && (
            <div className="rounded-[var(--dt-radius-md)] border border-info/25 bg-info-surface px-3 py-2">
              <div className="mb-1 text-[12.5px] font-medium text-[var(--info-foreground)]">
                {t("Explanation")}
              </div>
              <div className="text-[13px] leading-relaxed text-[var(--foreground)]">
                <MarkdownRenderer
                  learningTextSize={16}
                  content={entry.explanation}
                  variant="prose"
                  className="text-[13px] leading-relaxed"
                  enableMath
                />
              </div>
            </div>
          )}

          {!!entry.practice?.review_count && (
            <AnswerBlock
              label={t("Latest practice answer")}
              body={entry.practice.last_answer || ""}
              tone={entry.practice.last_rating === "again" ? "wrong" : "neutral"}
              isCode={isCode}
            />
          )}
        </details>
        {links && (entry.material_id || showSessionLink) ? (
          <div
            data-entry-chain="true"
            onClick={(e) => e.stopPropagation()}
            className="mt-2 flex flex-wrap items-center gap-1.5 text-[12.5px] sm:pl-[1.625rem]"
          >
            {entry.material_id ? (
              materialHref ? (
                <Tooltip label={t("Original question page")} description={material?.title || entry.material_title}>
                  <Link
                    href={materialHref}
                    data-chain-link="material"
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 py-0.5 text-[var(--dt-color-ink-2)] transition-colors duration-[var(--dt-duration-short)] hover:text-[var(--dt-color-ink)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
                  >
                    <ExternalLink size={10} />
                    {t("Original question page")}
                  </Link>
                </Tooltip>
              ) : (
                <span
                  data-chain-link="material-missing"
                  title={t("The original material was deleted or cannot be opened.")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-dashed border-[var(--dt-color-line)] px-2 py-0.5 text-[var(--dt-color-ink-3)]"
                >
                  {t("Original page deleted")}
                </span>
              )
            ) : null}
            {showSessionLink ? (
              sessionHref ? (
                <Tooltip label={displaySessionTitle(session?.title || entry.session_title, t("Original conversation"))}>
                  <Link
                    href={sessionHref}
                    data-chain-link="message"
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 py-0.5 text-[var(--dt-color-ink-2)] transition-colors duration-[var(--dt-duration-short)] hover:text-[var(--dt-color-ink)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]"
                  >
                    <MessageSquare size={10} />
                    {session?.message_status === "ok"
                      ? t("Original message")
                      : session?.message_status === "missing"
                        ? t("Original message not located")
                        : t("Original conversation")}
                  </Link>
                </Tooltip>
              ) : (
                <span
                  data-chain-link="message-missing"
                  title={t("The original conversation was deleted.")}
                  className="inline-flex items-center gap-1.5 rounded-md border border-dashed border-[var(--dt-color-line)] px-2 py-0.5 text-[var(--dt-color-ink-3)]"
                >
                  {t("Original conversation deleted")}
                </span>
              )
            ) : null}
            {links.notes.length ? (
              <details className="relative" data-chain-link="notes">
                <summary className="inline-flex cursor-pointer items-center gap-1.5 rounded-md border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] px-2 py-0.5 text-[var(--dt-color-ink-2)] transition-colors duration-[var(--dt-duration-short)] hover:text-[var(--dt-color-ink)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--dt-color-primary)]">
                  <NotebookPen size={10} />
                  {t("Related notes")} {links.notes.length}
                </summary>
                <div className="mt-1.5 flex w-full max-w-[420px] flex-col gap-1 rounded-lg border border-[var(--dt-color-line)] bg-[var(--dt-color-surface)] p-2 shadow-sm">
                  {links.notes.map(note => {
                    const href =
                      note.kind === "notebook_record"
                        ? `/notebooks/${encodeURIComponent(note.notebook_id)}?record=${encodeURIComponent(note.id)}&from=questions&entry=${entry.id}`
                        : materialHref
                          ? `${materialHref}&notes=1`
                          : "";
                    return href ? (
                      <a
                        key={`${note.kind}:${note.id}`}
                        href={href}
                        className="block rounded-md px-1.5 py-1 text-[12px] text-[var(--dt-color-ink-2)] hover:bg-[color-mix(in_srgb,var(--dt-color-ink)_6%,transparent)] hover:text-[var(--dt-color-ink)]"
                      >
                        <span className="font-medium">{note.title || t("Note")}</span>
                        {note.excerpt ? (
                          <span className="ml-1.5 text-[var(--dt-color-ink-3)]">{note.excerpt}</span>
                        ) : null}
                      </a>
                    ) : null;
                  })}
                </div>
              </details>
            ) : null}
          </div>
        ) : null}
        <div
          className="flex flex-wrap items-center justify-between gap-2 pt-0.5 text-[12.5px]"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="flex flex-wrap items-center gap-1.5">
            {filed.map(category => (
              <span
                key={category.id}
                className="inline-flex items-center gap-1 rounded-md border border-[var(--border)] bg-muted/40 py-0.5 pl-2 pr-1 text-[var(--muted-foreground)]"
              >
                {category.name}
                <Tooltip label={t("Remove tag")}>
                  <button
                    type="button"
                    onClick={() => void onUnfile(category.id)}
                    disabled={disabled}
                    aria-label={t("Remove tag")}
                    className="rounded p-0.5 transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:opacity-40"
                  >
                    <X className="h-2.5 w-2.5" />
                  </button>
                </Tooltip>
              </span>
            ))}
            {!links && hasConversationSession && entry.source !== "import" && (
              <Link
                href={
                  entry.source === "mastery_path" && (entry.mastery_path_id || entry.material_id)
                    ? masterySessionRoute(
                        entry.mastery_path_id || entry.material_id,
                        entry.session_id
                      )
                    : `/chat/${encodeURIComponent(entry.session_id)}`
                }
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <ExternalLink size={10} />
                {displaySessionTitle(entry.session_title, t("Original Session"))}
              </Link>
            )}
            {independentProvenance && (
              <span className="inline-flex items-center rounded-md border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-[var(--muted-foreground)]">
                {independentProvenance}
              </span>
            )}
            {!links && entry.source === "book" && entry.material_id && (
              <Link
                href={bookRoute(entry.material_id, entry.section_id)}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <ExternalLink size={10} />
                {entry.section_title || entry.material_title || t("Material")}
              </Link>
            )}
            {!links && entry.source === "mastery_path" && entry.material_title && (
              <span className="inline-flex items-center rounded-md border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-[var(--muted-foreground)]">
                {entry.material_title}
                {entry.section_title ? ` · ${entry.section_title}` : ""}
              </span>
            )}
            {!links && entry.source === "immersive_reading" &&
              (entry.material_title || entry.section_title || entry.material_id) && (
                <span className="inline-flex items-center rounded-md border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-[var(--muted-foreground)]">
                  {entry.section_title || entry.material_title || entry.material_id}
                </span>
              )}
            {entry.followup_session_id && (
              <Link
                href={`/chat/${encodeURIComponent(entry.followup_session_id)}`}
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-muted/40 px-2 py-0.5 text-[var(--muted-foreground)] transition-colors hover:bg-[var(--muted)] hover:text-[var(--foreground)]"
              >
                <MessageSquare size={10} />
                {t("Follow-up")}
              </Link>
            )}
            {entry.question?.trim() ? (
              <button
                type="button"
                data-testid={`question-card-custom-lecture-${entry.id}`}
                onClick={() =>
                  dispatchOpenCustomLecture({
                    request: {
                      source_kind: "wrong_question",
                      question_text: entry.question ?? "",
                      wrong_question_id: String(entry.id),
                    },
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-md border border-[var(--border)] bg-[var(--background)] px-2 py-0.5 text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] hover:text-[var(--accent-foreground)]"
              >
                <Presentation size={11} className="text-[var(--primary)]" aria-hidden="true" />
                {t("whiteboard.customLecture.launchShort", {
                  defaultValue: "Whiteboard",
                })}
              </button>
            ) : null}
          </div>
          {!!entry.practice?.is_mistake && !entry.resolved && (
            <span className="text-[var(--muted-foreground)]">
              {t("Next review: {{date}}", {
                date: new Date(entry.practice.due_at * 1000).toLocaleDateString(),
              })}
            </span>
          )}
          <span className="text-[var(--muted-foreground)]">
            {new Date(entry.created_at * 1000).toLocaleString()}
          </span>
        </div>
      </div>
    </li>
  );
}

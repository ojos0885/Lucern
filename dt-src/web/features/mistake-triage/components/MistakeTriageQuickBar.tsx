"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpenCheck, Check, Compass, Calculator, Loader2, MessageSquarePlus } from "lucide-react";
import { isImeComposing } from "@/lib/ime";
import { useTranslation } from "react-i18next";
import {
  upsertMistakeTriage,
  type MistakeReasonDim,
  type MistakeTriageUpsertResponse,
} from "../transport/mistake-triage-client";

export interface MistakeTriageQuickBarProps {
  entryId: number;
  kcId?: string;
  materialId?: string;
  chapterKey?: string;
  artifactId?: string;
  anchorId?: string;
  initialReasonDim?: MistakeReasonDim | "";
  initialDerailStepK?: number | null;
  initialNoteShort?: string;
  workspaceId?: string;
  enableShortcuts?: boolean;
  compact?: boolean;
  onSynced?: (response: MistakeTriageUpsertResponse) => void;
}

const DERAIL_STEPS = [1, 2, 3, 4, 5, 6] as const;

function isEditableElement(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
    return true;
  }
  if (target.isContentEditable) return true;
  return Boolean(target.closest("[contenteditable='true'], [contenteditable='']"));
}

function isAbortError(err: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return true;
  if (!err || typeof err !== "object") return false;
  const rec = err as { name?: unknown; code?: unknown };
  return rec.name === "AbortError" || rec.code === "request_aborted";
}

export function MistakeTriageQuickBar({
  entryId,
  kcId = "",
  materialId = "",
  chapterKey = "",
  artifactId = "",
  anchorId = "",
  initialReasonDim = "",
  initialDerailStepK = null,
  initialNoteShort = "",
  workspaceId,
  enableShortcuts = true,
  compact = false,
  onSynced,
}: MistakeTriageQuickBarProps) {
  const { t } = useTranslation();

  const [selectedDim, setSelectedDim] = useState<MistakeReasonDim | "">(initialReasonDim);
  const [derailStepK, setDerailStepK] = useState<number | null>(initialDerailStepK);
  const [noteOpen, setNoteOpen] = useState(() => Boolean(initialNoteShort.trim()));
  const [noteShort, setNoteShort] = useState(() => initialNoteShort.slice(0, 240));
  const [saving, setSaving] = useState(false);
  const [syncReceipt, setSyncReceipt] = useState<MistakeTriageUpsertResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState("");

  const abortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setSaving(false);
    setSelectedDim(initialReasonDim);
    setDerailStepK(initialDerailStepK);
    setNoteShort(initialNoteShort.slice(0, 240));
    setNoteOpen(Boolean(initialNoteShort.trim()));
    setSyncReceipt(null);
    setErrorMsg("");
  }, [workspaceId, entryId, initialDerailStepK, initialNoteShort, initialReasonDim]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
    };
  }, []);

  const persistTriage = useCallback(
    async (
      dim: MistakeReasonDim,
      stepK: number | null,
      noteValue: string,
    ) => {
      if (!Number.isFinite(entryId) || entryId < 1) return;
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

      setSelectedDim(dim);
      setDerailStepK(dim === "reasoning_derail_step_k" ? stepK : null);
      setSyncReceipt(null);
      setSaving(true);
      setErrorMsg("");

      try {
        const res = await upsertMistakeTriage(
          entryId,
          {
            reason_dim: dim,
            derail_step_k: dim === "reasoning_derail_step_k" ? stepK : null,
            note_short: noteValue.trim().slice(0, 240),
            artifact_id: artifactId,
            chapter_key: chapterKey,
            anchor_id: anchorId,
          },
          { signal: controller.signal, workspaceId },
        );
        if (!controller.signal.aborted) {
          setSyncReceipt(res);
          onSynced?.(res);
        }
      } catch (err) {
        if (abortRef.current === controller && !controller.signal.aborted && !isAbortError(err, controller.signal)) {
          setErrorMsg(
            err instanceof Error
              ? err.message
              : t("v1_1_triage.quickBar.saveError", {
                  defaultValue: "暂未完成错因记录，请稍后重试。",
                }),
          );
        }
      } finally {
        if (!controller.signal.aborted) {
          setSaving(false);
        }
      }
    },
    [anchorId, artifactId, chapterKey, entryId, onSynced, t, workspaceId],
  );

  const handleSelectDim = useCallback(
    (dim: MistakeReasonDim) => {
      const nextStepK =
        dim === "reasoning_derail_step_k"
          ? derailStepK ?? 1
          : null;
      void persistTriage(dim, nextStepK, noteShort);
    },
    [derailStepK, noteShort, persistTriage],
  );

  const handleSelectStepK = useCallback(
    (stepK: number) => {
      setDerailStepK(stepK);
      void persistTriage("reasoning_derail_step_k", stepK, noteShort);
    },
    [noteShort, persistTriage],
  );

  const handleSaveNote = useCallback(() => {
    if (!selectedDim) {
      setNoteOpen(true);
      return;
    }
    void persistTriage(
      selectedDim,
      selectedDim === "reasoning_derail_step_k" ? derailStepK : null,
      noteShort,
    );
  }, [derailStepK, noteShort, persistTriage, selectedDim]);

  useEffect(() => {
    if (!enableShortcuts) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      if (isEditableElement(event.target) || isEditableElement(document.activeElement)) {
        return;
      }
      if (event.key === "1") {
        event.preventDefault();
        handleSelectDim("formula_theorem_gap");
      } else if (event.key === "2") {
        event.preventDefault();
        handleSelectDim("reasoning_derail_step_k");
      } else if (event.key === "3") {
        event.preventDefault();
        handleSelectDim("calculation_slip");
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [enableShortcuts, handleSelectDim]);

  const pills: Array<{
    dim: MistakeReasonDim;
    shortcut: string;
    label: string;
    testId: string;
    Icon: typeof BookOpenCheck;
  }> = [
    {
      dim: "formula_theorem_gap",
      shortcut: "1",
      label: t("v1_1_triage.dim.formulaTheoremGap", {
        defaultValue: "公式/定理不熟",
      }),
      testId: "triage-pill-formula",
      Icon: BookOpenCheck,
    },
    {
      dim: "reasoning_derail_step_k",
      shortcut: "2",
      label: t("v1_1_triage.dim.reasoningDerail", {
        defaultValue: "第 k 步思路跑偏",
      }),
      testId: "triage-pill-derail",
      Icon: Compass,
    },
    {
      dim: "calculation_slip",
      shortcut: "3",
      label: t("v1_1_triage.dim.calculationSlip", {
        defaultValue: "计算粗心",
      }),
      testId: "triage-pill-calculation",
      Icon: Calculator,
    },
  ];

  return (
    <section
      data-testid="mistake-triage-quickbar"
      data-kc-id={kcId || undefined}
      data-material-id={materialId || undefined}
      aria-label={t("v1_1_triage.quickBar.regionLabel", {
        defaultValue: "错因快标",
      })}
      className={`rounded-[var(--dt-radius-xl)] border border-[var(--border)] bg-[var(--card)] ${
        compact ? "p-3" : "p-3.5"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[12.5px] font-semibold text-[var(--foreground)]">
            {t("v1_1_triage.quickBar.title", {
              defaultValue: "1 秒记错因",
            })}
          </span>
          {enableShortcuts ? (
            <span className="text-[12.5px] text-[var(--muted-foreground)]">
              {t("v1_1_triage.quickBar.shortcutHint", {
                defaultValue: "快捷键 1 / 2 / 3",
              })}
            </span>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          {saving ? (
            <span
              role="status"
              className="inline-flex items-center gap-1.5 text-[12.5px] text-[var(--muted-foreground)]"
            >
              <Loader2
                size={13}
                className="animate-spin motion-reduce:animate-none"
                aria-hidden="true"
              />
              <span>
                {t("v1_1_triage.quickBar.syncing", {
                  defaultValue: "同步档案中…",
                })}
              </span>
            </span>
          ) : syncReceipt ? (
            <span
              role="status"
              data-testid="triage-sync-receipt"
              className="inline-flex items-center gap-1 rounded-full border border-[var(--success)] bg-[var(--success-surface)] px-2.5 py-0.5 text-[12.5px] font-medium text-[var(--success-foreground)]"
            >
              <Check size={13} aria-hidden="true" />
              <span>
                {t("v1_1_triage.quickBar.syncedReceipt", {
                  defaultValue: "已同步错因与知识档案",
                })}
              </span>
            </span>
          ) : null}

          <button
            type="button"
            data-testid="triage-toggle-note-btn"
            onClick={() => setNoteOpen((prev) => !prev)}
            aria-expanded={noteOpen}
            className="inline-flex min-h-[44px] items-center gap-1 rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--background)] px-2.5 text-[12.5px] text-[var(--muted-foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--foreground)]"
          >
            <MessageSquarePlus size={14} aria-hidden="true" />
            <span>
              {t("v1_1_triage.quickBar.noteToggle", {
                defaultValue: "短备注",
              })}
            </span>
          </button>
        </div>
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-2">
        {pills.map(({ dim, shortcut, label, testId, Icon }) => {
          const active = selectedDim === dim;
          return (
            <button
              key={dim}
              type="button"
              data-testid={testId}
              aria-pressed={active}
              onClick={() => handleSelectDim(dim)}
              className={`inline-flex min-h-[44px] items-center gap-2 rounded-full border px-3.5 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)] ${
                active
                  ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:border-[var(--primary)]"
              }`}
            >
              <span className="inline-flex h-5 w-5 items-center justify-center rounded-full border border-[var(--border)] bg-[var(--card)] text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
                {shortcut}
              </span>
              <Icon size={14} aria-hidden="true" />
              <span>{label}</span>
            </button>
          );
        })}
      </div>

      {selectedDim === "reasoning_derail_step_k" ? (
        <div
          data-testid="triage-derail-step-row"
          className="mt-2.5 flex flex-wrap items-center gap-1.5 rounded-[var(--dt-radius-lg)] border border-[var(--border)] bg-[var(--secondary)] px-3 py-2"
        >
          <span className="mr-1 text-[12.5px] font-medium text-[var(--foreground-secondary)]">
            {t("v1_1_triage.quickBar.stepPrompt", {
              defaultValue: "卡在哪一步：",
            })}
          </span>
          {DERAIL_STEPS.map((k) => {
            const stepActive = derailStepK === k;
            return (
              <button
                key={k}
                type="button"
                data-testid={`triage-step-k-${k}`}
                aria-pressed={stepActive}
                onClick={() => handleSelectStepK(k)}
                className={`inline-flex min-h-[44px] items-center rounded-full border px-3 text-[12.5px] font-medium tabular-nums transition-colors ${
                  stepActive
                    ? "border-[var(--primary)] bg-[var(--primary)] text-[var(--primary-foreground)]"
                    : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:border-[var(--primary)]"
                }`}
              >
                {t("v1_1_triage.quickBar.stepPill", {
                  step: k,
                  defaultValue: "第 {{step}} 步",
                })}
              </button>
            );
          })}
        </div>
      ) : null}

      {noteOpen ? (
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <input
            type="text"
            data-testid="triage-note-input"
            value={noteShort}
            maxLength={240}
            onChange={(event) => setNoteShort(event.target.value.slice(0, 240))}
            onKeyDown={(event) => {
              if (isImeComposing(event)) return;
              if (event.key === "Enter") {
                event.preventDefault();
                handleSaveNote();
              }
            }}
            aria-label={t("v1_1_triage.quickBar.noteInputAria", {
              defaultValue: "错因一句话备注",
            })}
            placeholder={t("v1_1_triage.quickBar.notePlaceholder", {
              defaultValue: "可选：记一句自己走偏的念头（最多 240 字）…",
            })}
            className="min-h-[44px] min-w-[220px] flex-1 rounded-[var(--dt-radius-md)] border border-[var(--input)] bg-[var(--background)] px-3 text-[13px] text-[var(--foreground)] placeholder:text-[var(--muted-foreground)] focus:border-[var(--primary)] focus:outline-none"
          />
          <span className="text-[12.5px] tabular-nums text-[var(--muted-foreground)]">
            {`${noteShort.length}/240`}
          </span>
          <button
            type="button"
            data-testid="triage-save-note-btn"
            disabled={!selectedDim || saving}
            onClick={handleSaveNote}
            className="inline-flex min-h-[44px] items-center rounded-[var(--dt-radius-md)] border border-[var(--border)] bg-[var(--secondary)] px-3.5 text-[12.5px] font-medium text-[var(--secondary-foreground)] transition-colors hover:border-[var(--primary)] disabled:opacity-50"
          >
            {t("v1_1_triage.quickBar.saveNoteBtn", {
              defaultValue: "保存备注",
            })}
          </button>
        </div>
      ) : null}

      {errorMsg ? (
        <p
          role="alert"
          data-testid="triage-error-msg"
          className="mt-2 text-[12.5px] text-[var(--danger-text)]"
        >
          {errorMsg}
        </p>
      ) : null}
    </section>
  );
}

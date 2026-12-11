"use client";

import { useMemo, useRef, useState } from "react";
import { CheckCircle2, Sigma } from "lucide-react";
import { useTranslation } from "react-i18next";
import { translateMathExprForPython } from "@/lib/math-lab-eval";
import { MathTextareaBar } from "@/components/common/math/MathTextareaAssist";
import {
  verifyLabEquation,
  verifyLabSteps,
} from "@/features/lab/transport/lab-client";
import { labExprToLatex } from "@/features/lab/model/lab-math-format";
import { LabFormulaInput } from "@/features/lab/components/LabFormulaInput";
import { InlineMathText } from "@/shared/ui/InlineMathText";
import { StatusChip } from "@/shared/ui/StatusChip";

export interface OfflineSympyVerifierCardProps {
  initialExprA?: string;
  initialExprB?: string;
}

export function OfflineSympyVerifierCard({
  initialExprA = "\\sin^{2}(x) + \\cos^{2}(x)",
  initialExprB = "1",
}: OfflineSympyVerifierCardProps) {
  const { t, i18n } = useTranslation();
  const lang = String(i18n?.language || "zh").toLowerCase().startsWith("zh") ? "zh" : "en";

  const [tab, setTab] = useState<"equation" | "steps">("equation");
  const [exprA, setExprA] = useState(initialExprA);
  const [exprB, setExprB] = useState(initialExprB);
  const [eqBusy, setEqBusy] = useState(false);
  const [eqResult, setEqResult] = useState<{
    equivalent: boolean | null;
    reason: string;
  } | null>(null);

  const [stepsText, setStepsText] = useState("2x + 4 = 10\n2x = 6\nx = 3");
  const [expectedAnswer, setExpectedAnswer] = useState("x = 3");
  const stepsTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const [stepsBusy, setStepsBusy] = useState(false);
  const [stepsResult, setStepsResult] = useState<{
    all_valid: boolean;
    earliest_error_step: number | null;
    socratic_followup: string;
  } | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const stepPreviewLines = useMemo(
    () =>
      stepsText
        .split(/\r?\n/)
        .map((line) => line.trim())
        .filter(Boolean)
        .map((line) =>
          line.includes("$") || line.includes("\\(") || line.includes("\\[") || /\\begin\s*\{/.test(line)
            ? line
            : `$${labExprToLatex(line)}$`,
        ),
    [stepsText],
  );

  const runEqCheck = async () => {
    if (eqBusy || !exprA.trim() || !exprB.trim()) return;
    setEqBusy(true);
    setErrMsg(null);
    try {
      // D-LAB-1: safely translate single-arg log(u) -> log10(u) and ln(u) -> log(u)
      let pyA = exprA.trim();
      let pyB = exprB.trim();
      try {
        pyA = translateMathExprForPython(pyA);
      } catch {
        // Keep raw LaTeX for backend latex_to_python_expr parser
      }
      try {
        pyB = translateMathExprForPython(pyB);
      } catch {
        // Keep raw LaTeX
      }
      const res = await verifyLabEquation(pyA, pyB);
      setEqResult({ equivalent: res.equivalent, reason: res.reason });
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setEqBusy(false);
    }
  };

  const runStepsCheck = async () => {
    if (stepsBusy || !stepsText.trim()) return;
    setStepsBusy(true);
    setErrMsg(null);
    try {
      const res = await verifyLabSteps({
        steps_text: stepsText.trim(),
        expected_answer: expectedAnswer.trim(),
        language: lang,
      });
      setStepsResult({
        all_valid: res.all_valid,
        earliest_error_step: res.earliest_error_step,
        socratic_followup: res.socratic_followup,
      });
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setStepsBusy(false);
    }
  };

  return (
    <div
      data-testid="lab-offline-sympy-card"
      className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-[var(--foreground)]">
          <Sigma size={14} aria-hidden="true" className="text-[var(--primary)]" />
          <span>{t("lab.sympy.heading")}</span>
        </span>
        <div className="inline-flex gap-1 rounded-lg bg-[var(--secondary)] p-0.5 text-xs">
          <button
            type="button"
            onClick={() => setTab("equation")}
            className={`min-h-[30px] rounded-md px-2.5 py-0.5 font-medium ${
              tab === "equation"
                ? "bg-[var(--card)] text-[var(--primary)]"
                : "text-[var(--muted-foreground)]"
            }`}
          >
            {t("lab.sympy.tabEquation")}
          </button>
          <button
            type="button"
            onClick={() => setTab("steps")}
            className={`min-h-[30px] rounded-md px-2.5 py-0.5 font-medium ${
              tab === "steps"
                ? "bg-[var(--card)] text-[var(--primary)]"
                : "text-[var(--muted-foreground)]"
            }`}
          >
            {t("lab.sympy.tabSteps")}
          </button>
        </div>
      </div>

      {tab === "equation" ? (
        <div className="space-y-2.5">
          {/* Two native WYSIWYG formula editors separated by a clean `=?` badge (no duplicate preview box) */}
          <div className="grid grid-cols-1 items-center gap-2 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
            <LabFormulaInput
              value={exprA}
              onChange={setExprA}
              onCommit={() => void runEqCheck()}
              ariaLabel={t("lab.sympy.exprALabel")}
              placeholder={t("lab.sympy.exprALabel")}
            />
            <span
              aria-hidden="true"
              className="mx-auto inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[var(--border)] bg-[var(--secondary)] text-sm text-[var(--foreground)]"
            >
              <InlineMathText text="$\stackrel{?}{=}$" />
            </span>
            <LabFormulaInput
              value={exprB}
              onChange={setExprB}
              onCommit={() => void runEqCheck()}
              ariaLabel={t("lab.sympy.exprBLabel")}
              placeholder={t("lab.sympy.exprBLabel")}
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              type="button"
              data-testid="lab-sympy-verify-eq-btn"
              disabled={eqBusy}
              onClick={() => void runEqCheck()}
              className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)] disabled:opacity-50"
            >
              <CheckCircle2 size={13} aria-hidden="true" />
              <span>{t("lab.sympy.verifyEqBtn")}</span>
            </button>
            {eqResult && (
              <StatusChip
                tone={
                  eqResult.equivalent === true
                    ? "success"
                    : eqResult.equivalent === false
                      ? "danger"
                      : "warning"
                }
              >
                {eqResult.equivalent === true
                  ? t("lab.sympy.verdictEquivalent")
                  : eqResult.equivalent === false
                    ? t("lab.sympy.verdictInequivalent")
                    : t("lab.sympy.verdictInconclusive")}
              </StatusChip>
            )}
          </div>
          {eqResult?.reason && (
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
              <InlineMathText text={eqResult.reason} inlineDisplayMath />
            </p>
          )}
        </div>
      ) : (
        <div className="space-y-2.5">
          <div className="space-y-1.5">
            <textarea
              ref={stepsTextareaRef}
              value={stepsText}
              onChange={(e) => setStepsText(e.target.value)}
              rows={4}
              spellCheck={false}
              aria-label={t("lab.sympy.stepsPlaceholder")}
              placeholder={t("lab.sympy.stepsPlaceholder")}
              className="w-full rounded-xl border border-[var(--border)] bg-[var(--background)] p-2.5 font-mono text-xs leading-relaxed text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
            <MathTextareaBar
              textareaRef={stepsTextareaRef}
              value={stepsText}
              onChange={setStepsText}
              palettePlacement="above"
            />
            {stepPreviewLines.length > 0 && (
              <ol className="space-y-1 rounded-xl border border-border/80 bg-secondary/45 px-3 py-2 text-xs text-[var(--foreground)]">
                {stepPreviewLines.map((line, i) => (
                  <li key={i} className="flex items-baseline gap-2">
                    <span className="shrink-0 font-mono text-[11px] tabular-nums text-[var(--muted-foreground)]">
                      {`${i + 1}.`}
                    </span>
                    <InlineMathText text={line} inlineDisplayMath />
                  </li>
                ))}
              </ol>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <LabFormulaInput
              value={expectedAnswer}
              onChange={setExpectedAnswer}
              onCommit={() => void runStepsCheck()}
              ariaLabel={t("lab.sympy.expectedAnswerLabel")}
              placeholder={t("lab.sympy.expectedAnswerLabel")}
              className="min-w-[180px]"
            />
            <button
              type="button"
              data-testid="lab-sympy-verify-steps-btn"
              disabled={stepsBusy}
              onClick={() => void runStepsCheck()}
              className="inline-flex min-h-[42px] shrink-0 items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-1 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)] disabled:opacity-50"
            >
              <CheckCircle2 size={13} aria-hidden="true" />
              <span>{t("lab.sympy.verifyStepsBtn")}</span>
            </button>
          </div>

          {stepsResult && (
            <div className="rounded-lg border border-[var(--border)] bg-[var(--secondary)] p-2.5 text-xs">
              <p className="font-semibold text-[var(--foreground)]">
                {stepsResult.all_valid
                  ? t("lab.sympy.stepsAllValid")
                  : t("lab.sympy.stepsErrorAt", {
                      step: stepsResult.earliest_error_step ?? 1,
                    })}
              </p>
              {stepsResult.socratic_followup && (
                <p className="mt-1 leading-relaxed text-[var(--muted-foreground)]">
                  <InlineMathText text={stepsResult.socratic_followup} inlineDisplayMath />
                </p>
              )}
            </div>
          )}
        </div>
      )}

      {errMsg && (
        <p role="alert" className="text-xs text-[var(--danger-text)]">
          {errMsg}
        </p>
      )}
    </div>
  );
}

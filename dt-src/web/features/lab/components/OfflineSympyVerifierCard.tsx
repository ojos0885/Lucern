"use client";

import { useMemo, useRef, useState } from "react";
import { CheckCircle2, HelpCircle, Sigma, XCircle } from "lucide-react";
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

type StepsResult = Awaited<ReturnType<typeof verifyLabSteps>>;

function stepVerdict(result: StepsResult) {
  const { steps, earliest_error_step: first } = result;
  if (
    !steps?.length ||
    !steps.every((step, i) => step.index === i + 1) ||
    result.error_category === "unverified" ||
    result.verification_tier === "heuristic"
  ) {
    return "unverified";
  }
  if (
    result.all_valid === true &&
    result.error_category === "complete" &&
    first === null &&
    steps.every((step) => step.status === "valid")
  ) {
    return "valid";
  }
  if (
    result.all_valid === false &&
    result.error_category !== "complete" &&
    first !== null &&
    Number.isInteger(first) &&
    first >= 1 &&
    first <= steps.length &&
    steps.find((step) => step.status === "error")?.index === first
  ) {
    return "error";
  }
  return "unverified";
}

function formatEquationReason(
  reason: string,
  t: (key: string, options?: Record<string, unknown>) => string,
): string {
  switch (reason.trim()) {
    case "exact_symbolic":
      return t("lab.sympy.reason.exact_symbolic");
    case "symbolic_equivalent":
      return t("lab.sympy.reason.symbolic_equivalent");
    case "numeric_equivalence":
      return t("lab.sympy.reason.numeric_equivalence");
    case "numeric_match":
      return t("lab.sympy.reason.numeric_match");
    case "symbolic_mismatch":
      return t("lab.sympy.reason.symbolic_mismatch");
    case "constant_offset":
      return t("lab.sympy.reason.constant_offset");
    case "parse_error":
      return t("lab.sympy.reason.parse_error");
    case "invalid_expression":
      return t("lab.sympy.reason.invalid_expression");
    case "inconclusive":
      return t("lab.sympy.verdictInconclusive");
    case "equivalent":
      return t("lab.sympy.verdictEquivalent");
    case "inequivalent":
      return t("lab.sympy.verdictInequivalent");
    default:
      return reason;
  }
}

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
  const [busy, setBusy] = useState(false);
  const revision = useRef(0);
  const [eqResult, setEqResult] = useState<{
    equivalent: boolean | null;
    reason: string;
  } | null>(null);

  const [stepsText, setStepsText] = useState("2x + 4 = 10\n2x = 6\nx = 3");
  const [expectedAnswer, setExpectedAnswer] = useState("x = 3");
  const stepsTextareaRef = useRef<HTMLTextAreaElement | null>(null);
  const [stepsResult, setStepsResult] = useState<StepsResult | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const verdict = stepsResult && stepVerdict(stepsResult);

  // Invalidate synchronously, including when an edit restores a previous input (A → B → A).
  const resetVerification = () => {
    revision.current += 1;
    setStepsResult(null);
    setEqResult(null);
    setErrMsg(null);
    setBusy(false);
    return revision.current;
  };

  const editSteps = (value: string) => {
    resetVerification();
    setStepsText(value);
  };

  const stepPreviewLines = useMemo(
    () =>
      (stepsResult?.steps?.length
        ? stepsResult.steps.map((step) => step.text)
        : stepsText.split(/\r?\n/).map((line) => line.trim()).filter(Boolean))
        .map((line) =>
          line.includes("$") || line.includes("\\(") || line.includes("\\[") || /\\begin\s*\{/.test(line)
            ? line
            : `$${labExprToLatex(line)}$`,
        ),
    [stepsText, stepsResult],
  );

  const runEqCheck = async () => {
    if (busy || !exprA.trim() || !exprB.trim()) return;
    const request = resetVerification();
    setBusy(true);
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
      if (request === revision.current) setEqResult(res);
    } catch (err) {
      if (request === revision.current) setErrMsg(err instanceof Error ? err.message : String(err));
    } finally {
      if (request === revision.current) setBusy(false);
    }
  };

  const runStepsCheck = async () => {
    if (busy || !stepsText.trim()) return;
    const request = resetVerification();
    setBusy(true);
    try {
      const res = await verifyLabSteps({
        steps_text: stepsText.trim(),
        expected_answer: expectedAnswer.trim(),
        language: lang,
      });
      if (request === revision.current) setStepsResult(res);
    } catch (err) {
      if (request === revision.current) setErrMsg(err instanceof Error ? err.message : String(err));
    } finally {
      if (request === revision.current) setBusy(false);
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
            onClick={() => {
              if (tab !== "equation") resetVerification();
              setTab("equation");
            }}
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
            onClick={() => {
              if (tab !== "steps") resetVerification();
              setTab("steps");
            }}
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
        <div className="space-y-2">
          {/* Single architectural row: [exprA] [=?] [exprB] [Verify] */}
          <div className="grid grid-cols-1 items-center gap-2 sm:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)_auto]">
            <LabFormulaInput
              value={exprA}
              onChange={(value) => {
                resetVerification();
                setExprA(value);
              }}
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
              onChange={(value) => {
                resetVerification();
                setExprB(value);
              }}
              onCommit={() => void runEqCheck()}
              ariaLabel={t("lab.sympy.exprBLabel")}
              placeholder={t("lab.sympy.exprBLabel")}
            />
            <button
              type="button"
              data-testid="lab-sympy-verify-eq-btn"
              disabled={busy || !exprA.trim() || !exprB.trim()}
              onClick={() => void runEqCheck()}
              className="dt-lab-pressable inline-flex min-h-[38px] shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg border border-[var(--border)] bg-secondary/65 px-3.5 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--secondary)] disabled:opacity-50"
            >
              <CheckCircle2 size={13} aria-hidden="true" className="text-[var(--primary)]" />
              <span>{t("lab.sympy.verifyEqBtn")}</span>
            </button>
          </div>

          {eqResult && (
            <div className="flex flex-wrap items-center gap-2.5 pt-0.5">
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
              {eqResult.reason && (
                <p
                  data-testid="lab-sympy-eq-reason"
                  className="text-xs leading-relaxed text-[var(--muted-foreground)]"
                >
                  <InlineMathText
                    text={formatEquationReason(eqResult.reason, t)}
                    inlineDisplayMath
                  />
                </p>
              )}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-2.5">
          <div className="space-y-1.5">
            <textarea
              ref={stepsTextareaRef}
              value={stepsText}
              onChange={(e) => editSteps(e.target.value)}
              rows={4}
              spellCheck={false}
              aria-label={t("lab.sympy.stepsPlaceholder")}
              placeholder={t("lab.sympy.stepsPlaceholder")}
              className="w-full rounded-lg border border-[var(--border)] bg-[var(--background)] p-2.5 font-mono text-xs leading-relaxed text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
            />
            <MathTextareaBar
              textareaRef={stepsTextareaRef}
              value={stepsText}
              onChange={editSteps}
              palettePlacement="above"
            />
            {stepPreviewLines.length > 0 && (
              <ol className="space-y-1 rounded-lg bg-secondary/45 px-2.5 py-2 text-xs text-[var(--foreground)]">
                {stepPreviewLines.map((line, i) => {
                  const rowStatus =
                    verdict === "unverified"
                      ? "unverified"
                      : stepsResult?.steps?.[i]?.status;
                  const isEarliestError =
                    verdict === "error" && stepsResult?.earliest_error_step === i + 1;
                  const isErrorRow = isEarliestError || rowStatus === "error";
                  return (
                    <li
                      key={i}
                      className={`flex items-center gap-2 rounded-md px-1.5 py-0.5 ${
                        isErrorRow
                          ? "bg-destructive/10 text-destructive"
                          : ""
                      }`}
                      data-step-status={rowStatus}
                      aria-current={isEarliestError ? "step" : undefined}
                    >
                      <span
                        className={`shrink-0 font-mono text-xs tabular-nums ${
                          isErrorRow
                            ? "font-semibold text-destructive"
                            : "text-[var(--muted-foreground)]"
                        }`}
                      >
                        {`${i + 1}.`}
                      </span>
                      {stepsResult && rowStatus === "valid" && (
                        <CheckCircle2
                          size={13}
                          aria-hidden="true"
                          data-testid={`lab-step-status-icon-${i + 1}`}
                          data-status-icon="valid"
                          className="shrink-0 text-[var(--success)]"
                        />
                      )}
                      {stepsResult && rowStatus === "error" && (
                        <XCircle
                          size={13}
                          aria-hidden="true"
                          data-testid={`lab-step-status-icon-${i + 1}`}
                          data-status-icon="error"
                          className="shrink-0 text-destructive"
                        />
                      )}
                      {stepsResult && rowStatus === "unverified" && (
                        <HelpCircle
                          size={13}
                          aria-hidden="true"
                          data-testid={`lab-step-status-icon-${i + 1}`}
                          data-status-icon="unverified"
                          className="shrink-0 text-[var(--muted-foreground)]"
                        />
                      )}
                      <InlineMathText text={line} inlineDisplayMath />
                    </li>
                  );
                })}
              </ol>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <LabFormulaInput
              value={expectedAnswer}
              onChange={(value) => {
                resetVerification();
                setExpectedAnswer(value);
              }}
              onCommit={() => void runStepsCheck()}
              ariaLabel={t("lab.sympy.expectedAnswerLabel")}
              placeholder={t("lab.sympy.expectedAnswerLabel")}
              className="min-w-[180px]"
            />
            <button
              type="button"
              data-testid="lab-sympy-verify-steps-btn"
              disabled={busy || !stepsText.trim()}
              onClick={() => void runStepsCheck()}
              className="inline-flex min-h-9 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3.5 py-1.5 text-xs font-medium text-[var(--foreground)] hover:bg-[var(--accent)] disabled:opacity-50"
            >
              <CheckCircle2 size={13} aria-hidden="true" />
              <span>{t("lab.sympy.verifyStepsBtn")}</span>
            </button>
          </div>

          {stepsResult && (
            <div
              role="status"
              data-verification-tier={stepsResult.verification_tier}
              data-verdict={verdict ?? "unverified"}
              className={`rounded-lg border p-2.5 text-xs ${
                verdict === "error"
                  ? "border-destructive/35 bg-destructive/10"
                  : verdict === "valid"
                    ? "border-success/35 bg-success-surface"
                    : "border-[var(--border)] bg-[var(--secondary)]"
              }`}
            >
              <p
                className={`inline-flex items-center gap-1.5 font-semibold ${
                  verdict === "error"
                    ? "text-destructive"
                    : verdict === "valid"
                      ? "text-success-foreground"
                      : "text-[var(--foreground)]"
                }`}
              >
                {verdict === "valid" && (
                  <CheckCircle2 size={14} aria-hidden="true" className="shrink-0" />
                )}
                {verdict === "error" && (
                  <XCircle size={14} aria-hidden="true" className="shrink-0" />
                )}
                <span>
                  {verdict === "valid"
                    ? t("lab.sympy.stepsAllValid")
                    : verdict === "error"
                      ? t("lab.sympy.stepsErrorAt", { step: stepsResult.earliest_error_step })
                      : t("lab.sympy.verdictInconclusive")}
                </span>
              </p>
              {stepsResult.socratic_followup && (verdict !== "unverified" || stepsResult.earliest_error_step == null) && (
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
          {tab === "steps" && <strong>{t("lab.sympy.verdictInconclusive")} </strong>}
          {errMsg}
        </p>
      )}
    </div>
  );
}

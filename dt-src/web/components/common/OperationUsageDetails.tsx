"use client";

import { useTranslation } from "react-i18next";
import type { OperationUsageReceipt } from "@/lib/operation-usage";

export function OperationUsageDetails({ receipt, label }: { receipt?: OperationUsageReceipt; label?: string }) {
  const { t } = useTranslation();
  const text = (value: unknown, fallback: string) => typeof value === "string" && value.trim() ? value : t(fallback);
  const status = (value: string | undefined) => t(value === "completed" ? "Completed" : value === "failed" ? "Failed" : value === "interrupted" ? "Interrupted" : value === "cancelled" ? "Cancelled" : value === "running" ? "Running" : "Unknown");
  const task = receipt?.task_kind === "reading_quiz" ? t("Reading quiz generation")
    : receipt?.task_kind === "quiz_semantic_grade" ? t("AI answer review") : receipt?.task_kind;
  const incomplete = receipt?.complete === false || (receipt?.pending_calls ?? 0) > 0;
  const totalMeasuredTokens = (receipt?.call_details ?? []).reduce(
    (acc, call) => acc + (typeof call.total_tokens === "number" && Number.isFinite(call.total_tokens) ? call.total_tokens : 0),
    0,
  );
  return (
    <details className="mt-2 min-w-0 border-t border-[var(--border)] pt-2 text-xs text-[var(--foreground)]">
      <summary className="cursor-pointer rounded-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-[var(--ring)]">
        {label || t("Model request details")}
      </summary>
      {!receipt ? (
        <p className="mt-2 text-[var(--muted-foreground)]">{t("Request details were not recorded for this action.")}</p>
      ) : (
        <div className="mt-2 max-h-72 space-y-2 overflow-y-auto overscroll-contain pr-1">
          {incomplete ? <p className="text-[var(--warning)]">{t("Some model requests have not finished; usage may be incomplete.")}</p> : null}
          {totalMeasuredTokens > 0 ? (
            <p className="text-[var(--muted-foreground)]" data-testid="operation-usage-quiet-total">
              {t("v129Retention.quietUsageSummary", {
                tokens: totalMeasuredTokens.toLocaleString(),
                calls: receipt.call_details.length,
              })}
            </p>
          ) : null}
          <dl className="space-y-1 break-all">
            <div><dt className="inline font-medium">{t("Task")}: </dt><dd className="inline">{task}</dd></div>
            <div><dt className="inline font-medium">{t("Operation ID")}: </dt><dd className="inline">{receipt.operation_id}</dd></div>
            <div><dt className="inline font-medium">{t("Status")}: </dt><dd className="inline">{status(receipt.status)}</dd></div>
            {receipt.session_id ? <div><dt className="inline font-medium">{t("Conversation ID")}: </dt><dd className="inline">{receipt.session_id}</dd></div> : null}
            {receipt.source_reference?.material_id ? <div><dt className="inline font-medium">{t("Material ID")}: </dt><dd className="inline">{receipt.source_reference.material_id}</dd></div> : null}
            {receipt.source_reference?.locator != null ? <div><dt className="inline font-medium">{t("Source position")}: </dt><dd className="inline">{receipt.source_reference.locator}</dd></div> : null}
          </dl>
          {receipt.call_details.length ? (
            <>
              <p className="text-[var(--muted-foreground)]">{t("Each row is one recorded request, including failures and retries.")}</p>
              <ol className="space-y-3">
                {receipt.call_details.map((call, index) => (
                  <li key={call.call_id || index} className="min-w-0 space-y-1 break-all">
                    <p className="font-medium">{t("Request {{number}}", { number: index + 1 })}</p>
                    <p>{t("Request model")}: {text("requested_model" in call ? call.requested_model : call.model, "Model not recorded")}</p>
                    {call.reported_model ? <p>{t("Provider-reported model")}: {call.reported_model}</p> : null}
                    <p>{t("Provider")}: {text(call.provider, "Provider not recorded")}</p>
                    <p>{t("Status")}: {status(call.status)}</p>
                    <p className="text-[var(--muted-foreground)]">{typeof call.total_tokens === "number" && Number.isFinite(call.total_tokens) ? call.total_tokens.toLocaleString() : "—"} {t("tokens")} · {call.estimated === true ? t("Estimated tokens") : call.estimated === false ? t("Reported tokens") : t("Token measurement not recorded")}</p>
                  </li>
                ))}
              </ol>
            </>
          ) : <p className="text-[var(--muted-foreground)]">{receipt.complete === true && !incomplete ? t("No model requests were recorded for this operation.") : t("Call details are not available yet.")}</p>}
        </div>
      )}
    </details>
  );
}

"use client";

import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { requestJson } from "@/shared/api/client";
import { useModelSetupAccess } from "@/hooks/useModelSetupAccess";
import { SettingsPageHeader, inputClass, subPanelClass } from "@/components/settings/shared";
import { registryButton } from "@/components/settings/RegistryControls";
import BillingPolicyEditor from "@/components/settings/BillingPolicyEditor";
import {
  fetchBillingPolicy,
  type BillRow,
  type BillSummary,
  type BillingPolicy,
  type Cost,
} from "@/lib/billing";

type Tariff = {
  price_id: string;
  model: string;
  currency: string;
  source: string;
  unit_tokens: number;
  rates: Record<string, [string, string] | null>;
};
type Ledger = { rows: BillRow[]; has_more: boolean };
type Tariffs = { prices: Tariff[]; builtin_prices: Tariff[] };
type Statement = { summary: BillSummary; ledger: Ledger; tariffs: Tariffs; policy: BillingPolicy | null };
const perPage = 25;
const rateNames: Record<string, string> = {
  input: "Input tokens",
  output: "Output tokens",
  cache_read: "Cached input tokens",
  cache_write: "Cache write tokens",
};
const costs = (item: Cost) =>
  `${item.currency} ${item.lower === item.upper ? item.lower : item.lower + "–" + item.upper}`;

export default function BillingSettingsSection() {
  const access = useModelSetupAccess();
  return access ? <AccountStatement key={access.owner + ":" + access.admin} admin={access.admin} /> : null;
}

function AccountStatement({ admin }: { admin: boolean }) {
  const { t, i18n } = useTranslation();
  const [month, setMonth] = useState(() => {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
  });
  const [offset, setOffset] = useState(0);
  const [revision, setRevision] = useState(0);
  const requestKey = [month, offset, revision].join("/");
  const [result, setResult] = useState<{ key: string; data?: Statement; error?: string } | null>(null);
  const data = result?.key === requestKey ? result.data : null;
  const error = result?.key === requestKey ? result.error : "";
  useEffect(() => {
    const controller = new AbortController();
    const query = new URLSearchParams({
      month,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC",
    });
    const options = { signal: controller.signal, scope: "settings" as const };
    Promise.all([
      requestJson<BillSummary>(`/api/billing/overview?${query}`, options),
      requestJson<Ledger>(`/api/billing/ledger?${query}&offset=${offset}&limit=${perPage}`, options),
      requestJson<Tariffs>("/api/billing/tariffs", options),
      admin ? fetchBillingPolicy(controller.signal) : null,
    ])
      .then(([summary, ledger, tariffs, policy]) => {
        if (!controller.signal.aborted) setResult({ key: requestKey, data: { summary, ledger, tariffs, policy } });
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setResult({ key: requestKey, error: String(failure) });
      });
    return () => controller.abort();
  }, [admin, month, offset, requestKey]);

  return (
    <div className="min-w-0 space-y-5">
      <SettingsPageHeader
        title={t("Billing")}
        actions={
          <input
            type="month"
            className={inputClass}
            aria-label={t("Billing month")}
            value={month}
            onChange={(event) => {
              if (event.target.value) {
                setMonth(event.target.value);
                setOffset(0);
              }
            }}
          />
        }
      />
      {error ? (
        <div role="alert" className="space-y-2">
          <p>{error}</p>
          <button className={registryButton} onClick={() => setRevision((value) => value + 1)}>
            {t("Retry")}
          </button>
        </div>
      ) : (
        !data && <p role="status">{t("Loading billing records…")}</p>
      )}
      {data && (
        <>
          <section className={subPanelClass + " space-y-3 p-4"}>
            <h2 className="font-medium">{t("Estimated monthly costs")}</h2>
            {data.summary.currencies.map((value) => (
              <p key={value.currency} className="font-mono">
                {costs(value)}
              </p>
            ))}
            <p className="text-sm">
              {t("Calls")} {data.summary.total_calls} · {t("Tokens")}{" "}
              {data.summary.total_tokens.toLocaleString(i18n.language)}
              {" · "}
              {t("Unpriced calls")} {data.summary.unknown_cost_calls}
            </p>
          </section>
          {data.policy && (
            <BillingPolicyEditor policy={data.policy} onSaved={() => setRevision((value) => value + 1)} />
          )}
          <section className={subPanelClass + " space-y-3 p-4"}>
            <h2 className="font-medium">{t("Usage ledger")}</h2>
            {!data.ledger.rows.length && (
              <p className="text-sm">{t("No calls recorded for this month.")}</p>
            )}
            {data.ledger.rows.map((row, index) => (
              <div
                className="grid gap-1 border-t border-border py-2 text-sm sm:grid-cols-[1fr_auto]"
                key={row.call_id || offset + index}
              >
                <span className="break-words">
                  {row.model || row.task_kind} · {row.task_kind}
                </span>
                <span>{row.cost ? costs(row.cost) : t("Unpriced")}</span>
                <time className="text-muted-foreground">
                  {new Date(row.started_at * 1000).toLocaleString(i18n.language)}
                </time>
              </div>
            ))}
            {(offset > 0 || data.ledger.has_more) && (
              <div className="flex gap-2">
                <button
                  className={registryButton}
                  disabled={offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - perPage))}
                >
                  {t("Previous")}
                </button>
                <button
                  className={registryButton}
                  disabled={!data.ledger.has_more}
                  onClick={() => setOffset(offset + perPage)}
                >
                  {t("Next")}
                </button>
              </div>
            )}
          </section>
          <details className={subPanelClass + " p-4"}>
            <summary className="cursor-pointer font-medium">{t("Model tariffs")}</summary>
            {[...data.tariffs.prices, ...data.tariffs.builtin_prices].map((price) => (
              <div className="space-y-1 border-b border-border py-3 text-sm" key={price.price_id}>
                <p className="break-words font-medium">
                  {price.model} · {price.currency} / {price.unit_tokens.toLocaleString(i18n.language)} {t("Tokens")}
                </p>
                {Object.entries(price.rates).map(([key, rate]) => (
                  <span className="me-4 inline-block" key={key}>
                    {t(rateNames[key] || key)}{" "}
                    {rate ? (rate[0] === rate[1] ? rate[0] : rate.join("–")) : t("Unpriced")}
                  </span>
                ))}
              </div>
            ))}
          </details>
        </>
      )}
    </div>
  );
}

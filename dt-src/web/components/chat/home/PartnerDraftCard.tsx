import { memo } from "react";
import { useTranslation } from "react-i18next";
import type { PartnerDraftData } from "@/lib/partner-draft";

export const PartnerDraftCard = memo(function PartnerDraftCard({ data }: { data: PartnerDraftData }) {
  const { t } = useTranslation();
  return (
    <article className="mt-3 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4">
      <h3 className="font-semibold">{data.emoji} {data.name}</h3>
      {data.description && <p className="mt-1 text-sm">{data.description}</p>}
      {data.soul && <details className="mt-2 text-xs">
        <summary>{t("Soul profile")}</summary>
        <p className="mt-2 whitespace-pre-wrap">{data.soul}</p>
      </details>}
    </article>
  );
});

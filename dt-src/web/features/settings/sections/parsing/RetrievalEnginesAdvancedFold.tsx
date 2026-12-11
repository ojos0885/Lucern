"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import {
  Check,
  ChevronRight,
  Cloud,
  HardDrive,
  Loader2,
  Server,
} from "lucide-react";
import KnowledgeEngineIcon from "@/components/knowledge/KnowledgeEngineIcon";
import {
  listKnowledgeBases,
  listRagProviders,
  type RagProviderSummary,
} from "@/features/knowledge/api/catalog";
import { updateRagProviderMode } from "@/features/knowledge/api/engines";
import { knowledgeEngineGroup } from "@/lib/knowledge-engine-group";
import {
  kbProvider,
  providerConnectionStatus,
  type KnowledgeBase,
  type ProviderConnectionStatus,
} from "@/lib/knowledge-helpers";
import { knowledgeBaseRoute } from "@/lib/resource-routes";

const EngineDetail = dynamic(
  () => import("@/features/knowledge/components/engines/EngineDetail"),
  {
    ssr: false,
    loading: () => (
      <div className="flex items-center justify-center py-8" aria-busy="true">
        <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
      </div>
    ),
  },
);

function EngineStatusPill({ status }: { status: ProviderConnectionStatus }) {
  const { t } = useTranslation();
  if (status === "ready") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-[var(--success-surface)] px-2 py-0.5 text-xs font-medium text-[var(--success-foreground)]">
        <Check className="h-3 w-3" aria-hidden="true" />
        {t("Ready")}
      </span>
    );
  }
  if (status === "needs_key") {
    return (
      <span className="inline-flex items-center rounded-full bg-[var(--warning-surface)] px-2 py-0.5 text-xs font-medium text-[var(--warning-foreground)]">
        {t("Needs key")}
      </span>
    );
  }
  if (status === "needs_setup") {
    return (
      <span className="inline-flex items-center rounded-full bg-[var(--info-surface)] px-2 py-0.5 text-xs font-medium text-[var(--info-foreground)]">
        {t("Needs setup")}
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-[var(--muted)] px-2 py-0.5 text-xs font-medium text-[var(--muted-foreground)]">
      {t("Not installed")}
    </span>
  );
}

export default function RetrievalEnginesAdvancedFold() {
  const { t } = useTranslation();
  const router = useRouter();
  const [providers, setProviders] = useState<RagProviderSummary[]>([]);
  const [kbs, setKbs] = useState<KnowledgeBase[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedEngineId, setSelectedEngineId] = useState<string | null>(null);

  const load = useCallback(async (force = false) => {
    setError(null);
    try {
      const [providerList, kbList] = await Promise.all([
        listRagProviders({ force }),
        listKnowledgeBases({ force, library: true }),
      ]);
      setProviders(providerList);
      setKbs(
        (kbList as KnowledgeBase[]).filter(
          (kb) => kb.metadata?.type !== "subagent",
        ),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load(false);
  }, [load]);

  const selectedProvider = useMemo(
    () => providers.find((item) => item.id === selectedEngineId) ?? null,
    [providers, selectedEngineId],
  );

  const kbCountByProvider = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const kb of kbs) {
      const id = kbProvider(kb);
      counts[id] = (counts[id] ?? 0) + 1;
    }
    return counts;
  }, [kbs]);

  const groupedProviders = useMemo(
    () => ({
      local: providers.filter((p) => knowledgeEngineGroup(p) === "local"),
      server: providers.filter((p) => knowledgeEngineGroup(p) === "server"),
      cloud: providers.filter((p) => knowledgeEngineGroup(p) === "cloud"),
    }),
    [providers],
  );

  const handleSelectMode = useCallback(
    async (id: string, mode: string) => {
      try {
        await updateRagProviderMode(id, mode);
        await load(true);
      } catch (err) {
        setError(err instanceof Error ? err.message : String(err));
      }
    },
    [load],
  );

  if (loading) {
    return (
      <div className="flex items-center justify-center py-6" aria-busy="true">
        <Loader2 className="h-4 w-4 animate-spin text-[var(--muted-foreground)]" />
      </div>
    );
  }

  if (selectedProvider) {
    return (
      <div className="rounded-xl border border-[var(--border)] bg-[var(--background)]">
        <EngineDetail
          provider={selectedProvider}
          kbs={kbs}
          onBack={() => setSelectedEngineId(null)}
          onOpenKb={(name) => router.push(knowledgeBaseRoute(name))}
          onSelectMode={handleSelectMode}
          onChanged={() => void load(true)}
          onError={(msg) => setError(msg)}
        />
      </div>
    );
  }

  const renderGroup = (
    title: string,
    desc: string,
    Icon: typeof HardDrive,
    items: RagProviderSummary[],
  ) => {
    if (!items.length) return null;
    return (
      <section className="space-y-2.5">
        <div className="flex items-start gap-2">
          <Icon
            className="mt-0.5 h-4 w-4 shrink-0 text-[var(--muted-foreground)]"
            aria-hidden="true"
          />
          <div>
            <h3 className="text-[13px] font-medium text-[var(--foreground)]">
              {title}
            </h3>
            <p className="text-xs text-[var(--muted-foreground)]">{desc}</p>
          </div>
        </div>
        <div className="grid gap-2.5 sm:grid-cols-2">
          {items.map((provider) => {
            const status = providerConnectionStatus(provider);
            const count = kbCountByProvider[provider.id] ?? 0;
            return (
              <button
                key={provider.id}
                type="button"
                data-testid={`settings-engine-card-${provider.id}`}
                onClick={() => setSelectedEngineId(provider.id)}
                className="group flex min-w-0 flex-col gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] p-3.5 text-left transition-colors hover:border-[var(--ring)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <KnowledgeEngineIcon engine={provider.id} size={24} />
                    <span className="truncate text-[13.5px] font-medium text-[var(--foreground)]">
                      {provider.name}
                    </span>
                  </div>
                  <EngineStatusPill status={status} />
                </div>
                <p className="line-clamp-2 text-xs leading-snug text-[var(--muted-foreground)]">
                  {provider.description}
                </p>
                <div className="mt-auto flex items-center gap-2 pt-1 text-xs text-[var(--muted-foreground)] tabular-nums">
                  {count > 0 && <span>{t("{{count}} KB", { count })}</span>}
                  <ChevronRight
                    className="ml-auto h-3.5 w-3.5 opacity-60 transition-opacity group-hover:opacity-100"
                    aria-hidden="true"
                  />
                </div>
              </button>
            );
          })}
        </div>
      </section>
    );
  };

  return (
    <div data-testid="retrieval-engines-panel" className="space-y-5 pt-2">
      <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
        {t("materialsLibrary.settingsEnginesDesc", {
          defaultValue:
            "Optional retrieval engines and external note vaults used when querying your Materials Library.",
        })}
      </p>

      {error && (
        <div
          role="alert"
          className="rounded-lg border border-[var(--border)] bg-[var(--warning-surface)] px-3 py-2 text-xs text-[var(--danger-text)]"
        >
          {error}
        </div>
      )}

      {renderGroup(
        t("Local engines"),
        t("Indexes and retrieves on this device."),
        HardDrive,
        groupedProviders.local,
      )}
      {renderGroup(
        t("Server engines"),
        t("Connects to a retrieval server you operate."),
        Server,
        groupedProviders.server,
      )}
      {renderGroup(
        t("Cloud services"),
        t("Managed providers connected with account credentials."),
        Cloud,
        groupedProviders.cloud,
      )}
    </div>
  );
}

"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import { Sparkles } from "lucide-react";
import { useTranslation } from "react-i18next";
import { ProvidersWorkspace } from "@/components/settings/ProvidersWorkspace";
import { registryButton } from "@/components/settings/RegistryControls";
import { useSettings } from "@/features/settings/store/SettingsStore";

export const EmbeddedFirstRunModelWizard = dynamic(
  () => import("@/components/chat/home/FirstRunModelWizard"),
  { ssr: false },
);

export default function LlmSettingsPage() {
  const { t } = useTranslation();
  const { draft, settingsLoading, reloadSettings } = useSettings();
  const [quickConnectOverride, setQuickConnectOverride] = useState<boolean | null>(
    null,
  );

  const hasAnyLlm = (draft.services.llm.profiles ?? []).some(
    (profile) => (profile.models?.length ?? 0) > 0,
  );
  const showQuickConnect =
    quickConnectOverride ?? (!settingsLoading && !hasAnyLlm);

  return (
    <div className="space-y-6" data-testid="settings-llm-page">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold tracking-tight text-[var(--foreground)]">
            {t("settings.aiModelCenter.title", {
              defaultValue: "Models & Providers",
            })}
          </h1>
          <p className="text-[13px] text-[var(--muted-foreground)]">
            {t("settings.aiModelCenter.subtitle", {
              defaultValue:
                "Connect model providers, test keys, and manage default models across services.",
            })}
          </p>
        </div>
        {!showQuickConnect && (
          <button
            type="button"
            data-testid="llm-quick-connect-toggle"
            onClick={() => setQuickConnectOverride(true)}
            className={registryButton}
          >
            <Sparkles size={14} aria-hidden="true" />
            {t("settings.aiModelCenter.quickConnect", {
              defaultValue: "Quick setup wizard",
            })}
          </button>
        )}
      </div>

      {showQuickConnect && (
        <div
          data-testid="llm-quick-connect-panel"
          className="rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4 sm:p-5"
        >
          <EmbeddedFirstRunModelWizard
            embedded
            onReady={() => {
              setQuickConnectOverride(false);
              void reloadSettings();
            }}
            onDismiss={() => setQuickConnectOverride(false)}
          />
        </div>
      )}

      <ProvidersWorkspace />
    </div>
  );
}

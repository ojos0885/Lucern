"use client";
import { useTranslation } from "react-i18next";
import { ModelsWorkspace } from "@/components/settings/ModelsWorkspace";
import { SettingsPageHeader } from "@/components/settings/shared";
import { HardwareRecommendationPanel } from "@/components/settings/HardwareRecommendationPanel";
export default function EmbeddingSettingsPage() {
  const { t } = useTranslation();
  return (
    <div>
      <SettingsPageHeader
        title={t("Embedding models")}
        description={t(
          "Manage embedding models for retrieval and knowledge bases.",
        )}
      />
      <ModelsWorkspace page="embedding" />
      <div className="mt-6">
        <HardwareRecommendationPanel />
      </div>
    </div>
  );
}

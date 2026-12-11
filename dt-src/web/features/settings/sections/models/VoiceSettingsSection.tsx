"use client";
import { useTranslation } from "react-i18next";
import { ModelsWorkspace } from "@/components/settings/ModelsWorkspace";
import { SettingsPageHeader } from "@/components/settings/shared";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { VoicePlaybackPrefs } from "./VoicePlaybackPrefs";
import { NaturalVoiceQuickEnableCard } from "./NaturalVoiceQuickEnableCard";
import { LocalVoicePacksCard } from "./LocalVoicePacksCard";
export default function VoiceSettingsPage() {
  const { t } = useTranslation();
  const { reloadSettings } = useSettings();
  return (
    <div>
      <SettingsPageHeader
        title={t("settings.serviceConfig.voiceServices")}
        description={t(
          "Manage speech synthesis and transcription models using saved providers.",
        )}
      />
      <VoicePlaybackPrefs />
      <NaturalVoiceQuickEnableCard onQuickEnabled={reloadSettings} />
      <LocalVoicePacksCard />
      <ModelsWorkspace page="voice" />
    </div>
  );
}

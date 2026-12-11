"use client";

import { useTranslation } from "react-i18next";
import { SettingsPageHeader } from "@/components/settings/shared";
import { MobileSyncAndRemindersSection } from "./MobileSyncAndRemindersSection";

export default function SyncSettingsSection() {
  const { t } = useTranslation();

  return (
    <section data-testid="settings-sync-page" className="space-y-6">
      <SettingsPageHeader
        title={t("wp08.settings.syncTitle")}
        description={t("wp08.settings.syncDesc")}
      />

      <MobileSyncAndRemindersSection />
    </section>
  );
}

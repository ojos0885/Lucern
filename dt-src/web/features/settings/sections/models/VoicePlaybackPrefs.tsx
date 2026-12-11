"use client";

import { useTranslation } from "react-i18next";

import { SettingRow, SettingSection } from "@/components/settings/shared";
import { Toggle } from "@/components/settings/Toggle";
import { useVoiceAutoplayPreference } from "@/hooks/useVoiceAutoplay";
import { useVoiceMathSpeakPreference } from "@/hooks/useVoiceMathSpeak";

export function VoicePlaybackPrefs() {
  const { t } = useTranslation();
  const autoplay = useVoiceAutoplayPreference();
  const mathSpeak = useVoiceMathSpeakPreference();
  return (
    <SettingSection
      data-testid="voice-playback-prefs"
      title={t("Playback")}
      description={t("How spoken replies behave in chat.")}
    >
      <SettingRow
        title={t("Auto-play replies")}
        description={t(
          "Read each assistant reply aloud automatically. You can also toggle this per conversation from the speaker button.",
        )}
        control={
          <Toggle
            checked={autoplay.value}
            disabled={autoplay.loading}
            onChange={autoplay.setValue}
            aria-label={t("Auto-play replies")}
          />
        }
      />
      <SettingRow
        title={t("Math speak")}
        description={t(
          "Read LaTeX as words — fractions, powers, and Greek letters. Turn this off to keep formulas closer to the written math. Dollar signs are never spoken.",
        )}
        control={
          <Toggle
            checked={mathSpeak.value}
            disabled={mathSpeak.loading}
            onChange={mathSpeak.setValue}
            aria-label={t("Math speak")}
          />
        }
      />
    </SettingSection>
  );
}

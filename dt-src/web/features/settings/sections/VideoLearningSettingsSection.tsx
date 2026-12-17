"use client";

import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";
import { CheckCircle2, Compass, Loader2, Server, Youtube } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useStagedSettings } from "@/features/settings/store/useStagedSettings";
import { useVideoLearningText } from "@/hooks/useVideoLearningText";
import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
  inputClass,
  selectClass,
  selectOptionClass,
} from "@/components/settings/shared";
import {
  getVideoLearningSettings,
  testInvidious,
  type VideoLearningSettings,
} from "@/lib/video-learning-api";
import {
  readVideoAutoPauseOnNote,
  subscribeVideoStudyPrefs,
  writeVideoAutoPauseOnNote,
} from "@/lib/video-study-prefs";

const DEFAULTS: VideoLearningSettings = {
  version: 1,
  default_provider: "youtube",
  youtube: { transcript_provider: "youtube_transcript_api" },
  invidious: { api_base_url: "", public_base_url: "" },
};

const serverAutoPause = () => true;

export default function VideoLearningSettingsPage() {
  const { t } = useTranslation();
  const videoText = useVideoLearningText();
  const { draftRevision } = useSettings();
  const [live, setLive] = useState(DEFAULTS);
  const [settings, setSettings] = useStagedSettings(
    "video-learning",
    live,
    setLive,
  );
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState("");
  const autoPauseOnNote = useSyncExternalStore(
    subscribeVideoStudyPrefs,
    readVideoAutoPauseOnNote,
    serverAutoPause,
  );

  useEffect(() => {
    void getVideoLearningSettings()
      .then(setLive)
      .catch((error) =>
        setMessage(
          error instanceof Error
            ? error.message
            : t("Settings could not be loaded."),
        ),
      )
      .finally(() => setLoading(false));
  }, [t, draftRevision]);

  const test = async () => {
    setMessage(t("Testing Invidious…"));
    try {
      const result = await testInvidious(settings);
      setMessage(
        result.ok
          ? t("Invidious connected ({{message}}).", result)
          : t("Invidious unavailable: {{message}}", result),
      );
    } catch (error) {
      setMessage(
        error instanceof Error ? error.message : t("Connection test failed."),
      );
    }
  };

  return (
    <div className="space-y-6">
      <SettingsPageHeader
        title={t("Video Learning")}
        description={videoText("settings_header_desc")}
      />
      {loading ? (
        <Loader2 className="h-5 w-5 animate-spin text-[var(--muted-foreground)]" />
      ) : (
        <>
          <SettingSection title={videoText("settings_focus_section")}>
            <SettingRow
              title={videoText("settings_autopause_title")}
              description={videoText("settings_autopause_desc")}
              control={
                <input
                  type="checkbox"
                  aria-label={videoText("settings_autopause_title")}
                  checked={autoPauseOnNote}
                  onChange={(e) => writeVideoAutoPauseOnNote(e.target.checked)}
                  className="h-4 w-4 rounded border-[var(--border)] accent-[var(--primary)]"
                />
              }
            />
            <SettingRow
              title={videoText("settings_shield_title")}
              description={videoText("settings_shield_desc")}
              control={
                <Link
                  href="/learning/reading/materials?view=video&tab=browser"
                  className="inline-flex min-h-8 shrink-0 items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)]"
                >
                  <Compass className="h-3.5 w-3.5 text-[var(--primary)]" />
                  <span>{videoText("settings_open_browser")}</span>
                </Link>
              }
            />
          </SettingSection>

          <SettingSection title={t("Transcripts & captions")}>
            <SettingRow
              title={t("YouTube transcript adapter")}
              description={t(
                "Optional captions; playback remains available when the package or captions are unavailable.",
              )}
              control={
                <select
                  aria-label={t("YouTube transcript adapter")}
                  value={settings.youtube.transcript_provider}
                  onChange={(event) =>
                    setSettings((current) => ({
                      ...current,
                      youtube: {
                        transcript_provider: event.target.value as
                          | "youtube_transcript_api"
                          | "none",
                      },
                    }))
                  }
                  className={`${selectClass} min-w-[14rem] py-1.5 text-[13px]`}
                >
                  <option
                    value="youtube_transcript_api"
                    className={selectOptionClass}
                  >
                    {t("youtube-transcript-api")}
                  </option>
                  <option value="none" className={selectOptionClass}>
                    {t("Disabled")}
                  </option>
                </select>
              }
            />
          </SettingSection>

          <details
            open={settings.default_provider === "invidious"}
            className="group rounded-2xl border border-[var(--border)] bg-card/55 p-4"
          >
            <summary className="cursor-pointer select-none text-sm font-medium text-[var(--foreground)]">
              {videoText("settings_advanced_source")}
            </summary>

            <div className="mt-4 space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                {(
                  [
                    [
                      "youtube",
                      Youtube,
                      t(
                        "Official privacy-enhanced IFrame Player. No media is proxied or stored.",
                      ),
                    ],
                    [
                      "invidious",
                      Server,
                      t(
                        "HTML5 playback through your configured Invidious instance.",
                      ),
                    ],
                  ] as const
                ).map(([provider, Icon, description]) => {
                  const active = settings.default_provider === provider;
                  return (
                    <button
                      key={provider}
                      type="button"
                      onClick={() =>
                        setSettings((current) => ({
                          ...current,
                          default_provider: provider,
                        }))
                      }
                      className={`rounded-2xl border p-4 text-left transition-colors ${
                        active
                          ? "border-[var(--primary)] bg-[color-mix(in_srgb,var(--primary)_6%,var(--card))]"
                          : "border-[var(--border)] bg-card/70 hover:border-ring/50"
                      }`}
                    >
                      <div className="flex items-center gap-2 font-medium text-[var(--foreground)]">
                        <Icon className="h-4 w-4 text-[var(--primary)]" />
                        {provider === "youtube"
                          ? t("Native YouTube")
                          : t("Self-hosted Invidious")}
                      </div>
                      <p className="mt-1.5 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                        {description}
                      </p>
                    </button>
                  );
                })}
              </div>

              {settings.default_provider === "invidious" && (
                <SettingSection title={t("Invidious connection")}>
                  <div className="space-y-4 py-4">
                    <label className="block text-sm">
                      <span className="mb-1.5 block font-medium text-[var(--foreground)]">
                        {t("Backend API origin")}
                      </span>
                      <input
                        value={settings.invidious.api_base_url}
                        onChange={(event) =>
                          setSettings((current) => ({
                            ...current,
                            invidious: {
                              ...current.invidious,
                              api_base_url: event.target.value,
                            },
                          }))
                        }
                        placeholder={t("Invidious API URL")}
                        className={`${inputClass} font-mono`}
                      />
                    </label>
                    <label className="block text-sm">
                      <span className="mb-1.5 block font-medium text-[var(--foreground)]">
                        {t("Browser-facing origin (optional)")}
                      </span>
                      <input
                        value={settings.invidious.public_base_url}
                        onChange={(event) =>
                          setSettings((current) => ({
                            ...current,
                            invidious: {
                              ...current.invidious,
                              public_base_url: event.target.value,
                            },
                          }))
                        }
                        placeholder={t("Defaults to the API origin")}
                        className={`${inputClass} font-mono`}
                      />
                    </label>
                    <button
                      type="button"
                      onClick={() => void test()}
                      className="inline-flex min-h-9 items-center rounded-lg border border-[var(--border)] bg-[var(--card)] px-3.5 py-1.5 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)]"
                    >
                      {t("Test connection")}
                    </button>
                  </div>
                </SettingSection>
              )}
            </div>
          </details>

          {message && (
            <div className="flex items-center gap-3">
              <p className="inline-flex items-center gap-1.5 text-sm text-[var(--muted-foreground)]">
                <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--primary)]" />
                {message}
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}

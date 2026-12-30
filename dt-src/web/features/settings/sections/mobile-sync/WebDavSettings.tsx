"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Cloud, CloudDownload, CloudUpload, RotateCcw } from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  getWebDavConfig,
  pullWebDavSync,
  pushWebDavSync,
  rollbackWebDavSync,
  saveWebDavConfig,
  testWebDavConfig,
  WebDavSyncError,
  type WebDavConfig,
  type WebDavPreset,
} from "@/features/sync-status/transport/webdav-sync-client";
import { recordBetaEvent } from "@/lib/beta-telemetry";
import { getLocale } from "@/lib/datetime";
import { Toggle } from "@/components/settings/Toggle";
import { inputClass, selectClass, selectOptionClass } from "@/components/settings/shared";
import Button from "@/components/ui/Button";

function dispatchWebDavSyncUpdated(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent("lucern:webdav-sync-updated"));
  }
}

function formatSyncTimestamp(ts: number | null | undefined, locale: "en" | "zh"): string {
  if (typeof ts !== "number" || !Number.isFinite(ts) || ts <= 0) return "";
  try {
    return new Date(ts * 1000).toLocaleString(getLocale(locale), {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  } catch {
    return new Date(ts * 1000).toISOString();
  }
}
const PRESET_DEFAULTS: Record<WebDavPreset, { base_url: string; remote_folder: string }> = {
  jianguoyun: { base_url: "https://dav.jianguoyun.com/dav/", remote_folder: "Lucern" },
  alist: { base_url: "https://your-alist.example.com/dav/", remote_folder: "Lucern" },
  nextcloud: {
    base_url: "https://your-nextcloud.example.com/remote.php/dav/files/USER/",
    remote_folder: "Lucern",
  },
  custom: { base_url: "", remote_folder: "Lucern" },
};

export function WebDavSettings() {
  const { t, i18n } = useTranslation();
  const enableToggleLabelId = useId();
  const uiLang: "en" | "zh" = String(i18n?.language || "zh").toLowerCase().startsWith("zh")
    ? "zh"
    : "en";

  const [wd, setWd] = useState<WebDavConfig>({
    enabled: false,
    preset: "jianguoyun",
    base_url: PRESET_DEFAULTS.jianguoyun.base_url,
    remote_folder: "Lucern",
    username: "",
    password: "",
    has_password: false,
    allow_lan_webdav: false,
    schema_version: "lucern.sync.v3",
    last_sync_at: null,
    last_push_at: null,
    last_pull_at: null,
    last_status: "",
    rolling_backups: [],
  });
  const [wdBusy, setWdBusy] = useState<"save" | "test" | "push" | "pull" | "rollback" | null>(null);
  const [wdNotice, setWdNotice] = useState("");
  const [wdError, setWdError] = useState("");
  const [selectedBackup, setSelectedBackup] = useState("");
  const userEditedRef = useRef(false);
  const reload = useCallback(async (forceApply = false) => {
    try {
      const data = await getWebDavConfig();
      if (forceApply || !userEditedRef.current) {
        setWd(data);
      }
      if (data.rolling_backups.length) {
        setSelectedBackup((prev) => prev || data.rolling_backups[0].filename);
      }
    } catch (err) {
      if (!(err instanceof WebDavSyncError)) {
        setWdError(t("mobileSync.actionFailed"));
      }
    }
  }, [t]);
  useEffect(() => {
    void reload(false);
  }, [reload]);
  const applyPreset = (preset: WebDavPreset) => {
    userEditedRef.current = true;
    const def = PRESET_DEFAULTS[preset];
    setWd((cur) => ({
      ...cur,
      preset,
      base_url: def.base_url || cur.base_url,
      remote_folder: cur.remote_folder || def.remote_folder,
    }));
    setWdError("");
    setWdNotice("");
  };

  async function saveWebDav() {
    setWdBusy("save");
    setWdError("");
    setWdNotice("");
    try {
      const data = await saveWebDavConfig({
        enabled: wd.enabled,
        preset: wd.preset,
        base_url: wd.base_url,
        remote_folder: wd.remote_folder,
        username: wd.username,
        password: wd.password,
        allow_lan_webdav: Boolean(wd.allow_lan_webdav),
      });
      userEditedRef.current = false;
      setWd(data);
      setWdNotice(t("mobileSync.webdavSaved"));
      dispatchWebDavSyncUpdated();
    } catch (err) {
      setWdError(err instanceof Error ? err.message : t("mobileSync.actionFailed"));
    } finally {
      setWdBusy(null);
    }
  }

  async function testWebDav() {
    setWdBusy("test");
    setWdError("");
    setWdNotice("");
    try {
      const data = await testWebDavConfig({
        base_url: wd.base_url,
        remote_folder: wd.remote_folder,
        username: wd.username,
        password: wd.password,
        allow_lan_webdav: Boolean(wd.allow_lan_webdav),
      });
      if (!data.ok) {
        throw new Error(data.detail || data.status || t("mobileSync.webdavTestFailed"));
      }
      setWdNotice(t("mobileSync.webdavTestOk"));
    } catch (err) {
      setWdError(err instanceof Error ? err.message : t("mobileSync.webdavTestFailed"));
    } finally {
      setWdBusy(null);
    }
  }

  async function runWebDavSync(direction: "push" | "pull") {
    setWdBusy(direction);
    setWdError("");
    setWdNotice("");
    try {
      if (direction === "push") {
        const data = await pushWebDavSync();
        void recordBetaEvent("webdav_sync_attempted", {
          statusCode: "ok",
          meta: { sync_direction: direction, surface: "settings", ui_language: uiLang },
        });
        await reload(true);
        dispatchWebDavSyncUpdated();
        setWdNotice(t("mobileSync.webdavPushOk", { count: data.card_count ?? 0 }));
      } else {
        const data = await pullWebDavSync();
        void recordBetaEvent("webdav_sync_attempted", {
          statusCode: "ok",
          meta: { sync_direction: direction, surface: "settings", ui_language: uiLang },
        });
        await reload(true);
        dispatchWebDavSyncUpdated();
        setWdNotice(
          t("mobileSync.webdavPullOk", {
            inserted: data.inserted_cards ?? 0,
            updated: data.updated_states ?? 0,
          }),
        );
      }
    } catch (err) {
      const httpStatus = err instanceof WebDavSyncError ? err.status : undefined;
      const statusCode =
        httpStatus === 401 || httpStatus === 403
          ? "auth_error"
          : httpStatus === 429 || httpStatus === 503
            ? "rate_limited"
            : "unavailable";
      void recordBetaEvent("webdav_sync_attempted", {
        statusCode,
        meta: { sync_direction: direction, surface: "settings", ui_language: uiLang },
      });
      setWdError(err instanceof Error ? err.message : t("mobileSync.actionFailed"));
    } finally {
      setWdBusy(null);
    }
  }

  async function runRollback() {
    if (!selectedBackup) return;
    setWdBusy("rollback");
    setWdError("");
    setWdNotice("");
    try {
      await rollbackWebDavSync(selectedBackup);
      await reload(true);
      dispatchWebDavSyncUpdated();
      setWdNotice(t("mobileSync.webdavRollbackOk", { file: selectedBackup }));
    } catch (err) {
      setWdError(err instanceof Error ? err.message : t("mobileSync.actionFailed"));
    } finally {
      setWdBusy(null);
    }
  }


  return (
      <div className="space-y-4 rounded-2xl border border-border/75 bg-card/80 p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-base font-semibold text-[var(--foreground)]">
              <Cloud size={17} className="text-[var(--primary)]" aria-hidden="true" />
              <span>{t("mobileSync.webdavTitle")}</span>
            </h3>
            <p className="mt-1 text-xs leading-relaxed text-[var(--muted-foreground)]">
              {t("mobileSync.webdavDesc")}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
              <span
                data-testid="webdav-schema-badge"
                className="rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 font-medium text-[var(--foreground)]"
              >
                {t("mobileSync.schemaV3Badge")}
              </span>
              <span
                data-testid="webdav-last-sync-label"
                className="text-[var(--muted-foreground)]"
              >
                {(() => {
                  const latest =
                    typeof wd.last_sync_at === "number" && wd.last_sync_at > 0
                      ? wd.last_sync_at
                      : Math.max(wd.last_push_at ?? 0, wd.last_pull_at ?? 0);
                  const formatted = formatSyncTimestamp(latest > 0 ? latest : null, uiLang);
                  return formatted
                    ? t("mobileSync.lastSyncedAt", { time: formatted })
                    : t("mobileSync.neverSynced");
                })()}
              </span>
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2.5">
            <span
              id={enableToggleLabelId}
              className="text-xs font-medium text-[var(--foreground)]"
            >
              {t("mobileSync.webdavEnable")}
            </span>
            <Toggle
              data-testid="webdav-enable-toggle"
              checked={wd.enabled}
              onChange={(enabled) => {
                userEditedRef.current = true;
                setWd((cur) => ({ ...cur, enabled }));
              }}
              aria-labelledby={enableToggleLabelId}
            />
          </div>
        </div>

        <div className="flex items-start justify-between gap-3 rounded-xl border border-[var(--border)] bg-[var(--secondary)] px-3.5 py-2.5">
          <div className="space-y-0.5">
            <p className="text-xs font-medium text-[var(--foreground)]">
              {t("mobileSync.allowLanTitle")}
            </p>
            <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
              {t("mobileSync.allowLanDesc")}
            </p>
          </div>
          <Toggle
            data-testid="webdav-allow-lan-toggle"
            checked={Boolean(wd.allow_lan_webdav)}
            onChange={(allow_lan_webdav) => {
              userEditedRef.current = true;
              setWd((cur) => ({ ...cur, allow_lan_webdav }));
            }}
            aria-label={t("mobileSync.allowLanTitle")}
          />
        </div>

        <div className="flex flex-wrap gap-1.5" role="group" aria-label={t("mobileSync.webdavPresetLabel")}>
          {(["jianguoyun", "alist", "nextcloud", "custom"] as const).map((preset) => (
            <button
              key={preset}
              type="button"
              data-testid={`webdav-preset-${preset}`}
              aria-pressed={wd.preset === preset}
              onClick={() => applyPreset(preset)}
              className={`rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors ${
                wd.preset === preset
                  ? "border-[var(--primary)] bg-primary/10 text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--background)] text-[var(--foreground)] hover:bg-[var(--muted)]"
              }`}
            >
              {t(`mobileSync.preset.${preset}`)}
            </button>
          ))}
        </div>

        <div className="grid gap-3 text-xs sm:grid-cols-2">
          <label className="space-y-1">
            <span className="block font-medium text-[var(--muted-foreground)]">
              {t("mobileSync.webdavUrl")}
            </span>
            <input
              type="text"
              data-testid="webdav-url-input"
              value={wd.base_url}
              onChange={(e) => {
                userEditedRef.current = true;
                setWd((cur) => ({ ...cur, base_url: e.target.value }));
              }}
              className={`${inputClass} font-mono`}
            />
          </label>
          <label className="space-y-1">
            <span className="block font-medium text-[var(--muted-foreground)]">
              {t("mobileSync.webdavFolder")}
            </span>
            <input
              type="text"
              data-testid="webdav-folder-input"
              value={wd.remote_folder}
              onChange={(e) => {
                userEditedRef.current = true;
                setWd((cur) => ({ ...cur, remote_folder: e.target.value }));
              }}
              className={inputClass}
            />
          </label>
          <label className="space-y-1">
            <span className="block font-medium text-[var(--muted-foreground)]">
              {t("mobileSync.webdavUsername")}
            </span>
            <input
              type="text"
              autoComplete="username"
              data-testid="webdav-username-input"
              value={wd.username}
              onChange={(e) => {
                userEditedRef.current = true;
                setWd((cur) => ({ ...cur, username: e.target.value }));
              }}
              className={inputClass}
            />
          </label>
          <label className="space-y-1">
            <span className="block font-medium text-[var(--muted-foreground)]">
              {t("mobileSync.webdavPassword")}
            </span>
            <input
              type="password"
              autoComplete="off"
              data-testid="webdav-password-input"
              value={wd.password}
              onChange={(e) => {
                userEditedRef.current = true;
                setWd((cur) => ({ ...cur, password: e.target.value }));
              }}
              className={inputClass}
            />
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="secondary"
            loading={wdBusy === "save"}
            disabled={wdBusy !== null}
            onClick={() => void saveWebDav()}
            data-testid="webdav-save-btn"
          >
            {t("mobileSync.saveConfig")}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            loading={wdBusy === "test"}
            disabled={wdBusy !== null || !wd.base_url.trim()}
            onClick={() => void testWebDav()}
            data-testid="webdav-test-btn"
          >
            {t("mobileSync.testConnection")}
          </Button>
          <Button
            type="button"
            size="sm"
            loading={wdBusy === "push"}
            disabled={wdBusy !== null || !wd.base_url.trim()}
            icon={<CloudUpload className="h-3.5 w-3.5" />}
            onClick={() => void runWebDavSync("push")}
            data-testid="webdav-push-btn"
          >
            {t("mobileSync.pushNow")}
          </Button>
          <Button
            type="button"
            size="sm"
            variant="secondary"
            loading={wdBusy === "pull"}
            disabled={wdBusy !== null || !wd.base_url.trim()}
            icon={<CloudDownload className="h-3.5 w-3.5" />}
            onClick={() => void runWebDavSync("pull")}
            data-testid="webdav-pull-btn"
          >
            {t("mobileSync.pullMergeNow")}
          </Button>
        </div>


        {wd.rolling_backups.length > 0 && (
          <div className="flex flex-wrap items-center gap-2 rounded-xl border border-border/70 bg-secondary/35 px-3 py-2 text-xs">
            <span className="font-medium text-[var(--muted-foreground)]">
              {t("mobileSync.rollingBackupsLabel")}
            </span>
            <select
              aria-label={t("mobileSync.rollingBackupsLabel")}
              value={selectedBackup}
              onChange={(e) => setSelectedBackup(e.target.value)}
              className={`${selectClass} max-w-xs`}
            >
              {wd.rolling_backups.map((bk) => (
                <option key={bk.filename} value={bk.filename} className={selectOptionClass}>
                  {bk.filename} ({t("units.kilobytes", { value: Math.max(1, Math.round(bk.size_bytes / 1024)) })})
                </option>
              ))}
            </select>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              loading={wdBusy === "rollback"}
              disabled={wdBusy !== null || !selectedBackup}
              icon={<RotateCcw className="h-3.5 w-3.5" />}
              onClick={() => void runRollback()}
              data-testid="webdav-rollback-btn"
            >
              {t("mobileSync.rollbackBtn")}
            </Button>
          </div>
        )}

        {wdError && (
          <p role="alert" className="text-xs text-[var(--destructive)]">
            {wdError}
          </p>
        )}
        {wdNotice && (
          <p role="status" className="text-xs text-[var(--primary)]">
            {wdNotice}
          </p>
        )}
      </div>
  );
}

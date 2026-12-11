"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Download,
  HardDrive,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { fetchVoiceLocalPacksV2 } from "@/features/settings/transport/local-packs-client";
import { apiRequest } from "@/shared/api/typed-client";
import { notify } from "@/lib/notifications";

interface LocalVoicePackRuntimeState {
  status:
    | "not_installed"
    | "downloading"
    | "verifying"
    | "ready"
    | "corrupted"
    | "removing";
  downloaded_bytes: number;
  verified_at?: string | null;
  error_code?: string | null;
}

interface LocalVoicePackFileEntry {
  relative_path: string;
  size_bytes: number;
  sha256: string;
}

interface LocalVoicePackPendingSource {
  mirror_id?: string;
  region?: string;
  url: string;
}

interface LocalVoicePackItem {
  pack_id: string;
  asset_domain?: string;
  display_name: { zh: string; en: string };
  license_spdx: string;
  total_bytes: number;
  sample_rate: number;
  languages: string[];
  min_ram_gb?: number;
  mutex_group?: string | null;
  fallback_pack_id?: string | null;
  files?: LocalVoicePackFileEntry[];
  pending_sources?: LocalVoicePackPendingSource[];
  runtime_state: LocalVoicePackRuntimeState;
  _v2Only?: boolean;
}

interface LocalVoicePacksListResponse {
  packs: LocalVoicePackItem[];
  onnx_runtime_available: boolean;
  os_native_available: boolean;
}

function formatMb(bytes: number): string {
  return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} MB`;
}

function toPlainVoiceError(err: unknown, fallback: string): string {
  if (!(err instanceof Error) || !err.message) return fallback;
  const msg = err.message.trim();
  if (!msg || /\/api\/|\b[a-z]+_[a-z0-9_]+\b/i.test(msg)) {
    return fallback;
  }
  return msg;
}

function resolveVoicePackErrorMessage(
  errorCode: string,
  t: (key: string, opts?: Record<string, unknown>) => string,
): string {
  const code = errorCode.trim().toLowerCase();
  if (code === "offline_mode") {
    return t("voice.localPacks.errOffline", {
      defaultValue:
        "Offline mode is enabled. Turn off offline mode or check your connection, then retry.",
    });
  }
  if (code === "insufficient_disk_space") {
    return t("voice.localPacks.errDiskSpace", {
      defaultValue:
        "Not enough free disk space to download and verify this voice pack.",
    });
  }
  if (code === "cancelled") {
    return t("voice.localPacks.errCancelled", {
      defaultValue: "Download was cancelled before completion.",
    });
  }
  if (
    code === "verify_failed" ||
    code.startsWith("missing:") ||
    code.startsWith("size_mismatch") ||
    code.startsWith("sha256_mismatch")
  ) {
    return t("voice.localPacks.errCorrupted", {
      defaultValue:
        "Downloaded voice files failed verification. Please retry the download.",
    });
  }
  return t("voice.localPacks.errNetwork", {
    defaultValue:
      "Unable to download the voice pack. Check your network or proxy settings and retry.",
  });
}

const VOICE_ASSET_DOMAINS = new Set([
  "voice_tts",
  "audio_briefings",
  "whiteboard_audio",
]);

const VOICE_PACK_PRIORITY: Record<string, number> = {
  "qwen3-tts-12hz-0.6b": 0,
  "kokoro-v1.1-zh-q8": 1,
  kokoro_v1_1_zh: 1,
};

function isVoiceAssetPack(pack: LocalVoicePackItem): boolean {
  return !pack.asset_domain || VOICE_ASSET_DOMAINS.has(pack.asset_domain);
}

function filterAndSortVoicePacks(
  packs: LocalVoicePackItem[],
): LocalVoicePackItem[] {
  return packs
    .filter(isVoiceAssetPack)
    .map((pack, idx) => ({
      pack,
      idx,
      priority: VOICE_PACK_PRIORITY[pack.pack_id] ?? 10,
    }))
    .sort((a, b) => a.priority - b.priority || a.idx - b.idx)
    .map((entry) => entry.pack);
}

function mergeVoicePackLists(
  v1Resp: LocalVoicePacksListResponse,
  v2Packs: LocalVoicePackItem[],
): LocalVoicePacksListResponse {
  const filteredV1 = filterAndSortVoicePacks(v1Resp.packs);
  if (v2Packs.length === 0) {
    return { ...v1Resp, packs: filteredV1 };
  }
  const v2ById = new Map<string, LocalVoicePackItem>();
  for (const item of v2Packs) {
    if (item && typeof item.pack_id === "string" && isVoiceAssetPack(item)) {
      v2ById.set(item.pack_id, item);
    }
  }
  const seen = new Set<string>();
  const merged: LocalVoicePackItem[] = filteredV1.map((p) => {
    seen.add(p.pack_id);
    const v2 = v2ById.get(p.pack_id);
    if (!v2) return p;
    return {
      ...p,
      asset_domain: p.asset_domain ?? v2.asset_domain,
      min_ram_gb: p.min_ram_gb ?? v2.min_ram_gb,
      mutex_group: p.mutex_group ?? v2.mutex_group,
      fallback_pack_id: p.fallback_pack_id ?? v2.fallback_pack_id,
      files: p.files ?? v2.files,
      pending_sources: p.pending_sources ?? v2.pending_sources,
    };
  });
  for (const v2 of v2Packs) {
    if (!seen.has(v2.pack_id) && isVoiceAssetPack(v2)) {
      merged.push({ ...v2, _v2Only: true });
    }
  }
  return { ...v1Resp, packs: filterAndSortVoicePacks(merged) };
}

export function LocalVoicePacksCard() {
  const { t, i18n } = useTranslation();
  const tRef = useRef(t);
  tRef.current = t;
  const localeKey: "zh" | "en" = (i18n.language || "")
    .toLowerCase()
    .startsWith("zh")
    ? "zh"
    : "en";
  const [data, setData] = useState<LocalVoicePacksListResponse | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [busyPackId, setBusyPackId] = useState<string | null>(null);
  const [localErrorByPack, setLocalErrorByPack] = useState<Record<string, string>>({});
  const prevStatusesRef = useRef<Record<string, string>>({});
  const userCancelledRef = useRef<Set<string>>(new Set());
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const applyPacksResponse = useCallback((rawResp: LocalVoicePacksListResponse) => {
    const resp: LocalVoicePacksListResponse = {
      ...rawResp,
      packs: filterAndSortVoicePacks(rawResp.packs),
    };
    setLoadError(null);
    setData(resp);
    setLocalErrorByPack((prevErrors) => {
      const nextErrors = { ...prevErrors };
      let changed = false;
      for (const pack of resp.packs) {
        const prevStatus = prevStatusesRef.current[pack.pack_id];
        const nextStatus = pack.runtime_state.status;
        prevStatusesRef.current[pack.pack_id] = nextStatus;

        const hasUnverifiedReadyError =
          nextStatus === "ready" &&
          pack.runtime_state.verified_at == null &&
          Boolean(pack.runtime_state.error_code?.trim());

        if (
          (nextStatus === "ready" && !hasUnverifiedReadyError) ||
          nextStatus === "downloading" ||
          nextStatus === "verifying"
        ) {
          if (pack.pack_id in nextErrors) {
            delete nextErrors[pack.pack_id];
            changed = true;
          }
          continue;
        }

        if (pack.runtime_state.error_code) {
          if (pack.pack_id in nextErrors) {
            delete nextErrors[pack.pack_id];
            changed = true;
          }
          userCancelledRef.current.delete(pack.pack_id);
          continue;
        }

        if (
          (prevStatus === "downloading" || prevStatus === "verifying") &&
          nextStatus === "not_installed"
        ) {
          if (userCancelledRef.current.has(pack.pack_id)) {
            userCancelledRef.current.delete(pack.pack_id);
          } else if (nextErrors[pack.pack_id] !== "download_failed") {
            nextErrors[pack.pack_id] = "download_failed";
            changed = true;
          }
        }
      }
      return changed ? nextErrors : prevErrors;
    });
  }, []);

  const loadPacks = useCallback(async () => {
    try {
      const resp = (await apiRequest(
        "get",
        "/api/voice/local-packs",
      )) as LocalVoicePacksListResponse;
      if (!mountedRef.current) return;

      applyPacksResponse(resp);

      // Enrich v2 metadata non-blockingly so v1 mocks resolve on the first microtask
      void fetchVoiceLocalPacksV2()
        .then((v2Packs) => {
          if (!mountedRef.current || v2Packs.length === 0) return;
          setData((current) =>
            current ? mergeVoicePackLists(current, v2Packs) : current,
          );
        })
        .catch(() => {
          // Tolerant enrichment: v1 packs remain rendered cleanly
        });
    } catch (err) {
      if (!mountedRef.current) return;
      const fallback = tRef.current("voice.localPacks.loadFailed", {
        defaultValue:
          "Could not check local voice packs. Check your local service connection and retry.",
      });
      setLoadError(toPlainVoiceError(err, fallback));
    }
  }, [applyPacksResponse]);

  useEffect(() => {
    void loadPacks();
  }, [loadPacks]);

  const anyActive = Boolean(
    data?.packs.some((p) =>
      ["downloading", "verifying", "removing"].includes(p.runtime_state.status),
    ),
  );

  useEffect(() => {
    if (!anyActive) return;
    const id = window.setInterval(() => void loadPacks(), 1200);
    return () => window.clearInterval(id);
  }, [anyActive, loadPacks]);

  const handleInstall = async (pack: LocalVoicePackItem) => {
    const packId = pack.pack_id;
    setBusyPackId(packId);
    userCancelledRef.current.delete(packId);
    setLocalErrorByPack((prev) => {
      if (!(packId in prev)) return prev;
      const next = { ...prev };
      delete next[packId];
      return next;
    });
    try {
      if (pack._v2Only) {
        await apiRequest("post", "/api/local-packs/{pack_id}/install", {
          path: { pack_id: packId },
        });
      } else {
        await apiRequest("post", "/api/voice/local-packs/{pack_id}/install", {
          path: { pack_id: packId },
        });
      }
      await loadPacks();
    } catch (err) {
      setLocalErrorByPack((prev) => ({ ...prev, [packId]: "download_failed" }));
      notify(
        toPlainVoiceError(
          err,
          t("voice.localPacks.installFailed", {
            defaultValue: "Could not start voice pack download.",
          }),
        ),
        { tone: "error" },
      );
    } finally {
      setBusyPackId(null);
    }
  };

  const handleCancel = async (pack: LocalVoicePackItem) => {
    const packId = pack.pack_id;
    setBusyPackId(packId);
    userCancelledRef.current.add(packId);
    try {
      if (pack._v2Only) {
        await apiRequest("post", "/api/local-packs/{pack_id}/cancel", {
          path: { pack_id: packId },
        });
      } else {
        await apiRequest("post", "/api/voice/local-packs/{pack_id}/cancel", {
          path: { pack_id: packId },
        });
      }
      await loadPacks();
    } catch (err) {
      userCancelledRef.current.delete(packId);
      notify(
        toPlainVoiceError(
          err,
          t("voice.localPacks.cancelFailed", {
            defaultValue: "Could not cancel voice pack download.",
          }),
        ),
        { tone: "error" },
      );
    } finally {
      setBusyPackId(null);
    }
  };

  const handleUninstall = async (pack: LocalVoicePackItem) => {
    const packId = pack.pack_id;
    setBusyPackId(packId);
    try {
      if (pack._v2Only) {
        await apiRequest("delete", "/api/local-packs/{pack_id}", {
          path: { pack_id: packId },
        });
      } else {
        await apiRequest("delete", "/api/voice/local-packs/{pack_id}", {
          path: { pack_id: packId },
        });
      }
      await loadPacks();
    } catch (err) {
      notify(
        toPlainVoiceError(
          err,
          t("voice.localPacks.removeFailed", {
            defaultValue: "Could not remove offline voice pack.",
          }),
        ),
        { tone: "error" },
      );
    } finally {
      setBusyPackId(null);
    }
  };

  if (!data && loadError) {
    return (
      <section
        data-testid="local-voice-packs-card"
        className="mb-6 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="space-y-1">
            <div className="flex items-center gap-2">
              <HardDrive size={16} aria-hidden="true" className="text-[var(--primary)]" />
              <h2 className="text-sm font-semibold text-[var(--foreground)]">
                {t("voice.localPacks.title")}
              </h2>
            </div>
            <p
              role="alert"
              data-testid="local-voice-packs-load-error"
              className="text-xs leading-relaxed text-[var(--danger-text)]"
            >
              {loadError}
            </p>
          </div>
          <button
            type="button"
            data-testid="local-voice-packs-retry-load"
            onClick={() => void loadPacks()}
            className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 [@media(pointer:coarse)]:min-h-[44px]"
          >
            <RefreshCw size={14} aria-hidden="true" />
            <span>{t("voice.localPacks.retry", { defaultValue: "Retry" })}</span>
          </button>
        </div>
      </section>
    );
  }

  if (!data || data.packs.length === 0) return null;

  return (
    <section
      data-testid="local-voice-packs-card"
      className="mb-6 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <HardDrive size={16} aria-hidden="true" className="text-[var(--primary)]" />
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("voice.localPacks.title")}
            </h2>
          </div>
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            {t("voice.localPacks.subtitle")}
          </p>
        </div>
        {data.os_native_available && (
          <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-xs text-[var(--foreground)]">
            <CheckCircle2 size={12} aria-hidden="true" className="text-[var(--primary)]" />
            <span>{t("voice.localPacks.osNativeReady")}</span>
          </span>
        )}
      </div>

      {loadError && (
        <p
          role="alert"
          data-testid="local-voice-packs-load-error"
          className="mt-2 text-xs leading-relaxed text-[var(--danger-text)]"
        >
          {loadError}
        </p>
      )}

      <div className="mt-3 space-y-2.5">
        {data.packs.map((pack) => {
          const st = pack.runtime_state;
          const pct =
            pack.total_bytes > 0
              ? Math.min(100, Math.round((st.downloaded_bytes / pack.total_bytes) * 100))
              : 0;
          const isQwen = pack.pack_id === "qwen3-tts-12hz-0.6b";
          const isKokoro =
            pack.pack_id === "kokoro-v1.1-zh-q8" || pack.pack_id === "kokoro_v1_1_zh";
          const title = isQwen
            ? t("voice.localPacks.packExpressiveName", {
                defaultValue: "Expressive Bilingual Offline Voice Pack",
              })
            : isKokoro
              ? t("voice.localPacks.packLightweightName", {
                  defaultValue: "Lucern Lightweight Bilingual Offline Voice Pack",
                })
              : pack.display_name[localeKey] || pack.pack_id;
          const isBusy =
            busyPackId === pack.pack_id ||
            st.status === "downloading" ||
            st.status === "verifying" ||
            st.status === "removing";
          const trimmedBackendError = st.error_code?.trim() || null;
          const hasUnverifiedReadyError =
            st.status === "ready" &&
            st.verified_at == null &&
            Boolean(trimmedBackendError);
          const isReady = st.status === "ready" && !hasUnverifiedReadyError;
          const effectiveErrorCode =
            trimmedBackendError ||
            localErrorByPack[pack.pack_id] ||
            (st.status === "corrupted" ? "verify_failed" : null);
          const hasError =
            Boolean(effectiveErrorCode) &&
            !isReady &&
            st.status !== "downloading" &&
            st.status !== "verifying";

          const awaitingMirror =
            !hasError &&
            st.status === "not_installed" &&
            Array.isArray(pack.files) &&
            pack.files.length === 0 &&
            ((pack.pending_sources ?? []).length > 0 || pack.files.length === 0);

          const ramGb = pack.min_ram_gb ?? (isQwen ? 12 : isKokoro ? 8 : undefined);
          const hasMutex = Boolean(pack.mutex_group) || isQwen;

          return (
            <div
              key={pack.pack_id}
              data-testid={`local-voice-pack-${pack.pack_id}`}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-[var(--foreground)]">{title}</span>
                  <span className="rounded border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 font-mono text-xs text-[var(--muted-foreground)]">
                    {pack.license_spdx}
                  </span>
                  {pack.total_bytes > 0 && (
                    <span className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                      {formatMb(pack.total_bytes)}
                    </span>
                  )}
                  {ramGb !== undefined && (
                    <span className="rounded border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs text-[var(--muted-foreground)]">
                      {isKokoro
                        ? t("voice.localPacks.fallbackRamBadge", {
                            defaultValue: "{{gb}} GB RAM fallback",
                            gb: ramGb,
                          })
                        : t("voice.localPacks.recommendedRamBadge", {
                            defaultValue: ">= {{gb}} GB RAM recommended",
                            gb: ramGb,
                          })}
                    </span>
                  )}
                </div>

                {hasMutex && (
                  <p
                    data-testid={`local-voice-pack-mutex-${pack.pack_id}`}
                    className="text-xs text-[var(--warning)]"
                  >
                    {t("voice.localPacks.mutexFallbackNote", {
                      defaultValue:
                        "Shares the high-memory local model slot and automatically falls back to the lightweight voice pack (8 GB RAM) when memory is tight.",
                    })}
                  </p>
                )}

                {st.status === "downloading" || st.status === "verifying" ? (
                  <div className="space-y-1">
                    <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--secondary)]">
                      <div
                        className="h-full bg-[var(--primary)] transition-[width]"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                    <p className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                      {st.status === "verifying"
                        ? t("voice.localPacks.verifying")
                        : t("voice.localPacks.downloading", { percent: pct })}
                    </p>
                  </div>
                ) : isReady ? (
                  <p className="text-xs text-[var(--primary)]">
                    {t("voice.localPacks.readyStatus")}
                  </p>
                ) : hasError && effectiveErrorCode ? (
                  <p
                    role="alert"
                    data-testid={`local-voice-pack-error-${pack.pack_id}`}
                    className="text-xs leading-relaxed text-[var(--danger-text)]"
                  >
                    {resolveVoicePackErrorMessage(effectiveErrorCode, t)}
                  </p>
                ) : awaitingMirror ? (
                  <p
                    data-testid={`local-voice-pack-awaiting-${pack.pack_id}`}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)] bg-[var(--warning-surface)] px-2 py-0.5 text-xs text-[var(--warning-foreground)]"
                  >
                    <ShieldCheck size={12} aria-hidden="true" />
                    <span>
                      {t("voice.localPacks.awaitingMirror", {
                        defaultValue:
                          "Awaiting release mirror · local cache weights are auto-detected if placed manually",
                      })}
                    </span>
                  </p>
                ) : (
                  <p className="text-xs text-[var(--muted-foreground)]">
                    {t("voice.localPacks.notInstalledHint")}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-2">
                {st.status === "downloading" || st.status === "verifying" ? (
                  <button
                    type="button"
                    onClick={() => void handleCancel(pack)}
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] [@media(pointer:coarse)]:min-h-[44px]"
                  >
                    <X size={14} aria-hidden="true" />
                    <span>{t("voice.localPacks.cancel")}</span>
                  </button>
                ) : isReady ? (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void handleUninstall(pack)}
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--danger-text)] disabled:opacity-50 [@media(pointer:coarse)]:min-h-[44px]"
                  >
                    <Trash2 size={14} aria-hidden="true" />
                    <span>{t("voice.localPacks.remove")}</span>
                  </button>
                ) : awaitingMirror ? null : (
                  <button
                    type="button"
                    disabled={isBusy}
                    data-testid={
                      hasError
                        ? `local-voice-pack-retry-${pack.pack_id}`
                        : `local-voice-pack-download-${pack.pack_id}`
                    }
                    onClick={() => void handleInstall(pack)}
                    className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50 [@media(pointer:coarse)]:min-h-[44px]"
                  >
                    {hasError ? (
                      <RefreshCw size={14} aria-hidden="true" />
                    ) : (
                      <Download size={14} aria-hidden="true" />
                    )}
                    <span>
                      {hasError
                        ? t("voice.localPacks.retry", { defaultValue: "Retry" })
                        : t("voice.localPacks.download")}
                    </span>
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}

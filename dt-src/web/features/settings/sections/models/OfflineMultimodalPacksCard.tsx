"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  Download,
  HardDrive,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  getReadingOcrCapabilities,
  type ReadingOcrCapabilities,
} from "@/features/reading-ocr/transport/offline-ocr-client";
import { apiRequest } from "@/shared/api/typed-client";
import { notify } from "@/lib/notifications";

export interface LocalPackRuntimeStateV2 {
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

export interface LocalPackPendingSource {
  mirror_id?: string;
  region?: string;
  url: string;
}

export interface LocalPackV2Descriptor {
  schema_version?: number;
  asset_domain: string;
  pack_id: string;
  display_name: { zh: string; en: string };
  engine: string;
  license_spdx: string;
  total_bytes: number;
  min_ram_gb?: number;
  languages?: string[];
  mutex_group?: string | null;
  fallback_pack_id?: string | null;
  files?: Array<{ relative_path: string; size_bytes: number; sha256: string }>;
  pending_sources?: LocalPackPendingSource[];
  install_dir_rel?: string;
  runtime_state: LocalPackRuntimeStateV2;
}

interface LocalPacksV2ListPayload {
  packs: LocalPackV2Descriptor[];
  onnx_runtime_available?: boolean;
}

const TARGET_DOMAINS = new Set(["ocr_formula", "asr_lecture"]);
const DEFAULT_UMI_LOOPBACK_URL = "http://127.0.0.1:1224";

function formatPackSize(bytes: number): string {
  if (!bytes || bytes <= 0) return "";
  return `${Math.max(1, Math.round(bytes / (1024 * 1024)))} MB`;
}

function isAwaitingMirror(pack: LocalPackV2Descriptor): boolean {
  const filesEmpty = Array.isArray(pack.files) && pack.files.length === 0;
  const pendingCount = (pack.pending_sources ?? []).length;
  return (
    pack.runtime_state.status === "not_installed" &&
    (filesEmpty || pendingCount > 0)
  );
}

export function OfflineMultimodalPacksCard() {
  const { t, i18n } = useTranslation();
  const localeKey: "zh" | "en" = (i18n.language || "")
    .toLowerCase()
    .startsWith("zh")
    ? "zh"
    : "en";

  const [packs, setPacks] = useState<LocalPackV2Descriptor[]>([]);
  const [onnxAvailable, setOnnxAvailable] = useState<boolean>(false);
  const [capabilities, setCapabilities] =
    useState<ReadingOcrCapabilities | null>(null);
  const [probingUmi, setProbingUmi] = useState<boolean>(false);
  const [busyPackId, setBusyPackId] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadPacks = useCallback(async () => {
    try {
      const resp = (await apiRequest(
        "get",
        "/api/local-packs",
      )) as LocalPacksV2ListPayload;
      if (!mountedRef.current) return;
      const list = Array.isArray(resp?.packs) ? resp.packs : [];
      setPacks(list.filter((p) => TARGET_DOMAINS.has(p.asset_domain)));
      setOnnxAvailable(Boolean(resp?.onnx_runtime_available));
      setLoadError(null);
    } catch {
      if (!mountedRef.current) return;
      setLoadError(
        t("settings.multimodalPacks.loadFailed", {
          defaultValue: "Could not load offline OCR and lecture ASR packs.",
        }),
      );
    }
  }, [t]);

  const probeCapabilities = useCallback(async (forceProbe = false) => {
    setProbingUmi(true);
    try {
      const payload = await getReadingOcrCapabilities({ forceProbe });
      if (!mountedRef.current) return;
      setCapabilities(payload);
    } catch {
      // Non-fatal: capability panel stays in unknown/offline fallback state
    } finally {
      if (mountedRef.current) setProbingUmi(false);
    }
  }, []);

  useEffect(() => {
    void loadPacks();
    void probeCapabilities(false);
  }, [loadPacks, probeCapabilities]);

  const anyActive = packs.some((p) =>
    ["downloading", "verifying", "removing"].includes(p.runtime_state.status),
  );

  useEffect(() => {
    if (!anyActive) return;
    const id = window.setInterval(() => void loadPacks(), 1200);
    return () => window.clearInterval(id);
  }, [anyActive, loadPacks]);

  const handleInstall = async (packId: string) => {
    setBusyPackId(packId);
    try {
      await apiRequest("post", "/api/local-packs/{pack_id}/install", {
        path: { pack_id: packId },
      });
      await loadPacks();
    } catch {
      notify(
        t("settings.multimodalPacks.installFailed", {
          defaultValue: "Could not start offline pack download.",
        }),
        { tone: "error" },
      );
    } finally {
      if (mountedRef.current) setBusyPackId(null);
    }
  };

  const handleCancel = async (packId: string) => {
    setBusyPackId(packId);
    try {
      await apiRequest("post", "/api/local-packs/{pack_id}/cancel", {
        path: { pack_id: packId },
      });
      await loadPacks();
    } catch {
      notify(
        t("settings.multimodalPacks.cancelFailed", {
          defaultValue: "Could not cancel pack download.",
        }),
        { tone: "error" },
      );
    } finally {
      if (mountedRef.current) setBusyPackId(null);
    }
  };

  const handleUninstall = async (packId: string) => {
    setBusyPackId(packId);
    try {
      await apiRequest("delete", "/api/local-packs/{pack_id}", {
        path: { pack_id: packId },
      });
      await loadPacks();
      await probeCapabilities(true);
    } catch {
      notify(
        t("settings.multimodalPacks.removeFailed", {
          defaultValue: "Could not remove offline pack.",
        }),
        { tone: "error" },
      );
    } finally {
      if (mountedRef.current) setBusyPackId(null);
    }
  };

  const umiLoopbackUrl = capabilities?.umi_ocr_url || DEFAULT_UMI_LOOPBACK_URL;
  const umiAvailable = Boolean(capabilities?.umi_ocr_available);
  const formulaOcrAvailable = Boolean(capabilities?.local_formula_ocr_available);

  return (
    <section
      data-testid="offline-multimodal-packs-card"
      className="mb-6 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Cpu size={16} aria-hidden="true" className="text-[var(--primary)]" />
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("settings.multimodalPacks.title", {
                defaultValue: "Offline Formula OCR & Lecture ASR Packs",
              })}
            </h2>
          </div>
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            {t("settings.multimodalPacks.subtitle", {
              defaultValue:
                "Zero-API-key local ONNX engines for formula OCR and long-lecture transcription. Heavy local engines automatically share memory slots.",
            })}
          </p>
        </div>

        <span className="inline-flex items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--secondary)] px-2.5 py-0.5 text-xs text-[var(--foreground)]">
          <HardDrive size={12} aria-hidden="true" className="text-[var(--primary)]" />
          <span>
            {onnxAvailable
              ? t("settings.multimodalPacks.onnxReady", {
                  defaultValue: "ONNX Runtime ready",
                })
              : t("settings.multimodalPacks.onnxMissing", {
                  defaultValue: "ONNX Runtime standby",
                })}
          </span>
        </span>
      </div>

      {/* Read-only Umi-OCR loopback status + manual re-probe (zero arbitrary URL input) */}
      <div
        data-testid="umi-ocr-loopback-panel"
        className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
      >
        <div className="min-w-0 flex-1 space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-[var(--foreground)]">
              {t("settings.multimodalPacks.umiTitle", {
                defaultValue: "Umi-OCR Local Loopback Bridge",
              })}
            </span>
            <code
              data-testid="umi-ocr-loopback-url"
              className="rounded border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 font-mono text-xs text-[var(--muted-foreground)]"
            >
              {umiLoopbackUrl}
            </code>
            <span
              data-testid="umi-ocr-status-badge"
              className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${
                umiAvailable
                  ? "border-[var(--success)] bg-[var(--success-surface)] text-[var(--success-foreground)]"
                  : "border-[var(--border)] bg-[var(--secondary)] text-[var(--muted-foreground)]"
              }`}
            >
              {umiAvailable
                ? t("settings.multimodalPacks.umiConnected", {
                    defaultValue: "Loopback online",
                  })
                : t("settings.multimodalPacks.umiOffline", {
                    defaultValue: "Not detected locally",
                  })}
            </span>
          </div>
          <p className="text-xs text-[var(--muted-foreground)]">
            {t("settings.multimodalPacks.umiReadonlyNote", {
              defaultValue:
                "Restricted to local loopback only for safety. Launch Umi-OCR locally on port 1224 and re-probe.",
            })}
          </p>
        </div>

        <button
          type="button"
          data-testid="umi-ocr-reprobe-btn"
          disabled={probingUmi}
          onClick={() => void probeCapabilities(true)}
          className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)] transition-colors hover:border-[var(--primary)] hover:text-[var(--primary)] disabled:opacity-50"
        >
          <RefreshCw
            size={13}
            aria-hidden="true"
            className={probingUmi ? "animate-spin" : ""}
          />
          <span>
            {t("settings.multimodalPacks.umiReprobeBtn", {
              defaultValue: "Re-probe local Umi-OCR",
            })}
          </span>
        </button>
      </div>

      {loadError && (
        <div className="mt-3 flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3">
          <p role="alert" className="text-xs text-[var(--danger-text)]">
            {loadError}
          </p>
          <button
            type="button"
            onClick={() => void loadPacks()}
            className="inline-flex items-center gap-1 rounded-lg bg-[var(--primary)] px-2.5 py-1 text-xs font-semibold text-[var(--primary-foreground)]"
          >
            <RefreshCw size={12} aria-hidden="true" />
            <span>
              {t("settings.multimodalPacks.retry", { defaultValue: "Retry" })}
            </span>
          </button>
        </div>
      )}

      <div className="mt-3 space-y-2.5">
        {packs.map((pack) => {
          const st = pack.runtime_state;
          const awaitingMirror = isAwaitingMirror(pack);
          const isReady =
            st.status === "ready" ||
            (pack.pack_id === "ocr-umi-rapid-v1" && formulaOcrAvailable);
          const isBusy =
            busyPackId === pack.pack_id ||
            st.status === "downloading" ||
            st.status === "verifying" ||
            st.status === "removing";
          const pct =
            pack.total_bytes > 0
              ? Math.min(100, Math.round((st.downloaded_bytes / pack.total_bytes) * 100))
              : 0;
          const sizeLabel = formatPackSize(pack.total_bytes);
          const hasMutex = Boolean(pack.mutex_group);

          return (
            <div
              key={pack.pack_id}
              data-testid={`offline-multimodal-pack-${pack.pack_id}`}
              className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
            >
              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-sm font-medium text-[var(--foreground)]">
                    {pack.display_name[localeKey] || pack.pack_id}
                  </span>
                  <span className="rounded border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 font-mono text-xs text-[var(--muted-foreground)]">
                    {pack.license_spdx}
                  </span>
                  {sizeLabel && (
                    <span className="font-mono text-xs tabular-nums text-[var(--muted-foreground)]">
                      {sizeLabel}
                    </span>
                  )}
                  {pack.min_ram_gb && (
                    <span className="rounded border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-xs text-[var(--muted-foreground)]">
                      {t("settings.multimodalPacks.minRamBadge", {
                        defaultValue: ">= {{gb}} GB RAM",
                        gb: pack.min_ram_gb,
                      })}
                    </span>
                  )}
                </div>

                {pack.pack_id === "sensevoice-small-int8-onnx" && (
                  <p className="text-xs text-[var(--muted-foreground)]">
                    {t("settings.multimodalPacks.asrVadNote", {
                      defaultValue:
                        "Apache-2.0 SenseVoice-small-int8 ONNX + MIT Silero VAD v5 (<= 450 MB isolated worker).",
                    })}
                  </p>
                )}

                {hasMutex && (
                  <p
                    data-testid={`offline-pack-mutex-${pack.pack_id}`}
                    className="text-xs text-[var(--warning)]"
                  >
                    {t("settings.multimodalPacks.mutexNote", {
                      defaultValue:
                        "Shares the heavy local engine memory slot and automatically yields to local tutor/vision models.",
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
                    <p className="font-mono text-xs text-[var(--muted-foreground)]">
                      {st.status === "verifying"
                        ? t("settings.multimodalPacks.verifying", {
                            defaultValue: "Verifying checksums…",
                          })
                        : t("settings.multimodalPacks.downloading", {
                            defaultValue: "Downloading… {{percent}}%",
                            percent: pct,
                          })}
                    </p>
                  </div>
                ) : isReady ? (
                  <p className="inline-flex items-center gap-1 text-xs text-[var(--success)]">
                    <CheckCircle2 size={13} aria-hidden="true" />
                    <span>
                      {t("settings.multimodalPacks.readyStatus", {
                        defaultValue: "Installed & ready for offline use",
                      })}
                    </span>
                  </p>
                ) : awaitingMirror ? (
                  <p
                    data-testid={`offline-pack-awaiting-${pack.pack_id}`}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--warning)] bg-[var(--warning-surface)] px-2 py-0.5 text-xs text-[var(--warning-foreground)]"
                  >
                    <ShieldCheck size={12} aria-hidden="true" />
                    <span>
                      {t("settings.multimodalPacks.awaitingMirror", {
                        defaultValue:
                          "Awaiting release mirror · local weights placed in cache folder are auto-detected",
                      })}
                    </span>
                  </p>
                ) : (
                  <p className="text-xs text-[var(--muted-foreground)]">
                    {t("settings.multimodalPacks.notInstalled", {
                      defaultValue: "Not installed",
                    })}
                  </p>
                )}
              </div>

              <div className="flex items-center gap-2">
                {st.status === "downloading" || st.status === "verifying" ? (
                  <button
                    type="button"
                    onClick={() => void handleCancel(pack.pack_id)}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--foreground)]"
                  >
                    <X size={13} aria-hidden="true" />
                    <span>
                      {t("settings.multimodalPacks.cancel", {
                        defaultValue: "Cancel",
                      })}
                    </span>
                  </button>
                ) : isReady ? (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void handleUninstall(pack.pack_id)}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs font-medium text-[var(--muted-foreground)] hover:text-[var(--danger-text)] disabled:opacity-50"
                  >
                    <Trash2 size={13} aria-hidden="true" />
                    <span>
                      {t("settings.multimodalPacks.remove", {
                        defaultValue: "Remove",
                      })}
                    </span>
                  </button>
                ) : awaitingMirror ? null : (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void handleInstall(pack.pack_id)}
                    className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                  >
                    <Download size={13} aria-hidden="true" />
                    <span>
                      {t("settings.multimodalPacks.download", {
                        defaultValue: "Download pack",
                      })}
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

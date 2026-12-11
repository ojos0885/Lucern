"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import {
  ChevronDown,
  KeyRound,
  Loader2,
  Play,
  Server,
  Sparkles,
  Volume2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import {
  fetchTtsAudioChunk,
  fetchVoiceCapabilities,
  quickEnableVoice,
  type ReusableTtsProviderItem,
  type VoiceCapabilitiesPayload,
  type VoiceQualityTier,
} from "@/features/settings/transport/voice-quickwin-api";
import { notify } from "@/lib/notifications";

export type {
  ReusableTtsProviderItem,
  VoiceCapabilitiesPayload,
  VoiceQualityTier,
} from "@/features/settings/transport/voice-quickwin-api";

function isLoopbackEndpointInput(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return false;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return false;
    const host = parsed.hostname.toLowerCase().replace(/^\[|\]$/g, "");
    return host === "127.0.0.1" || host === "localhost" || host === "::1";
  } catch {
    return false;
  }
}

export function NaturalVoiceQuickEnableCard({
  onQuickEnabled,
}: {
  onQuickEnabled?: () => void | Promise<void>;
}) {
  const { t } = useTranslation();
  const [capabilities, setCapabilities] = useState<VoiceCapabilitiesPayload | null>(null);
  const [loadingCaps, setLoadingCaps] = useState(true);
  const [enablingKey, setEnablingKey] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [localOpen, setLocalOpen] = useState(false);
  const [localUrl, setLocalUrl] = useState("http://127.0.0.1:8080/v1");
  const [localModel, setLocalModel] = useState("tts-1");
  const [localVoice, setLocalVoice] = useState("");

  const [auditionText, setAuditionText] = useState(() =>
    t("voice.quickWin.defaultAuditionText", {
      defaultValue:
        "Hello, I am your study tutor. Let us walk through this concept clearly.",
    }),
  );
  const [auditionPending, setAuditionPending] = useState(false);
  const [auditionUrl, setAuditionUrl] = useState<string | null>(null);
  const [auditionError, setAuditionError] = useState<string | null>(null);
  const auditionAbortRef = useRef<AbortController | null>(null);

  const urlInputId = useId();
  const modelInputId = useId();
  const voiceInputId = useId();
  const auditionInputId = useId();

  const loadCapabilities = useCallback(async () => {
    setLoadingCaps(true);
    try {
      const data = await fetchVoiceCapabilities();
      setCapabilities(data);
    } finally {
      setLoadingCaps(false);
    }
  }, []);

  useEffect(() => {
    void loadCapabilities();
  }, [loadCapabilities]);

  useEffect(
    () => () => {
      auditionAbortRef.current?.abort();
    },
    [],
  );

  useEffect(
    () => () => {
      if (auditionUrl) URL.revokeObjectURL(auditionUrl);
    },
    [auditionUrl],
  );

  const quality: VoiceQualityTier = capabilities?.active_voice_quality ?? "none";
  const reusableProviders = (capabilities?.reusable_tts_providers ?? []).filter(
    (item) => item && item.has_saved_key,
  );

  const qualityLabel = (() => {
    switch (quality) {
      case "neural_cloud":
        return t("voice.quickWin.qualityNeuralCloud", {
          defaultValue: "Natural Cloud AI Voice",
        });
      case "local_neural":
        return t("voice.quickWin.qualityLocalNeural", {
          defaultValue: "Offline Neural Voice",
        });
      case "local_openai_endpoint":
        return t("voice.quickWin.qualityLocalEndpoint", {
          defaultValue: "Local Voice Endpoint",
        });
      case "os_robotic":
        return t("voice.quickWin.qualityOsRobotic", {
          defaultValue: "System Basic Voice (Robotic)",
        });
      default:
        return t("voice.quickWin.qualityNone", {
          defaultValue: "Not Configured",
        });
    }
  })();

  const handleReuseEnable = async (item: ReusableTtsProviderItem) => {
    setEnablingKey(item.provider);
    setErrorMsg(null);
    try {
      const res = await quickEnableVoice({
        mode: "reuse_key",
        provider: item.provider,
        model: item.recommended_model,
        voice: item.recommended_voice ?? "",
      });
      if (!res.ok) {
        setErrorMsg(
          res.detail ||
            t("voice.quickWin.enableFailed", {
              defaultValue: "Could not enable natural voice.",
            }),
        );
        return;
      }
      await loadCapabilities();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("lucern:voice-capabilities-changed"));
      }
      await onQuickEnabled?.();
      notify(
        t("voice.quickWin.enabledSuccess", {
          provider: item.label,
          defaultValue: "Natural voice enabled with {{provider}}.",
        }),
        { tone: "success" },
      );
    } catch {
      setErrorMsg(
        t("voice.quickWin.enableFailed", {
          defaultValue: "Could not enable natural voice.",
        }),
      );
    } finally {
      setEnablingKey(null);
    }
  };

  const handleLocalEnable = async (event: React.FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    if (!isLoopbackEndpointInput(localUrl)) {
      setErrorMsg(
        t("voice.quickWin.loopbackOnlyError", {
          defaultValue:
            "Enter a local loopback URL (127.0.0.1, localhost, or ::1) over http/https.",
        }),
      );
      return;
    }
    setEnablingKey("local_openai_tts");
    try {
      const res = await quickEnableVoice({
        mode: "local_openai_tts",
        base_url: localUrl.trim(),
        model: localModel.trim() || "tts-1",
        voice: localVoice.trim(),
      });
      if (!res.ok) {
        setErrorMsg(
          res.detail ||
            t("voice.quickWin.enableFailed", {
              defaultValue: "Could not enable natural voice.",
            }),
        );
        return;
      }
      await loadCapabilities();
      if (typeof window !== "undefined") {
        window.dispatchEvent(new CustomEvent("lucern:voice-capabilities-changed"));
      }
      await onQuickEnabled?.();
      notify(
        t("voice.quickWin.localEnabledSuccess", {
          defaultValue: "Local OpenAI-compatible voice server enabled.",
        }),
        { tone: "success" },
      );
    } catch {
      setErrorMsg(
        t("voice.quickWin.enableFailed", {
          defaultValue: "Could not enable natural voice.",
        }),
      );
    } finally {
      setEnablingKey(null);
    }
  };

  const handleAudition = async () => {
    const trimmed = auditionText.trim();
    if (!trimmed) return;
    auditionAbortRef.current?.abort();
    const ac = new AbortController();
    auditionAbortRef.current = ac;
    setAuditionPending(true);
    setAuditionError(null);
    if (auditionUrl) {
      URL.revokeObjectURL(auditionUrl);
      setAuditionUrl(null);
    }
    try {
      const res = await fetchTtsAudioChunk(trimmed, ac.signal);
      if (ac.signal.aborted || (!res.ok && res.aborted)) return;
      if (!res.ok) {
        setAuditionError(
          res.detail ||
            (res.status === 502
              ? t("voice.quickWin.auditionEmpty", {
                  defaultValue: "Speech provider returned empty audio.",
                })
              : t("voice.quickWin.auditionFailed", {
                  defaultValue: "Voice audition failed. Check your active voice configuration.",
                })),
        );
        return;
      }
      setAuditionUrl(URL.createObjectURL(res.blob));
    } finally {
      if (auditionAbortRef.current === ac) {
        setAuditionPending(false);
      }
    }
  };

  return (
    <section
      data-testid="natural-voice-quick-enable-card"
      className="mb-6 rounded-xl border border-[var(--border)] bg-[var(--card)] p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Sparkles size={16} aria-hidden="true" className="text-[var(--primary)]" />
            <h2 className="text-sm font-semibold text-[var(--foreground)]">
              {t("voice.quickWin.title", {
                defaultValue: "Natural AI Voice Quick Setup",
              })}
            </h2>
          </div>
          <p className="text-xs leading-relaxed text-[var(--muted-foreground)]">
            {t("voice.quickWin.subtitle", {
              defaultValue:
                "Upgrade from robotic system speech to natural tutoring voices by reusing a saved API key or connecting a local speech server.",
            })}
          </p>
        </div>

        <span
          data-testid="voice-quality-badge"
          className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium ${
            quality === "os_robotic"
              ? "border-[var(--border)] bg-[var(--secondary)] text-[var(--muted-foreground)]"
              : quality === "none"
                ? "border-[var(--border)] bg-[var(--background)] text-[var(--muted-foreground)]"
                : "border-[var(--primary)] bg-[var(--secondary)] text-[var(--foreground)]"
          }`}
        >
          <Volume2 size={12} aria-hidden="true" className="text-[var(--primary)]" />
          <span>
            {loadingCaps
              ? t("voice.quickWin.checkingStatus", { defaultValue: "Checking…" })
              : capabilities?.active_tts_label
                ? `${qualityLabel} · ${capabilities.active_tts_label}`
                : qualityLabel}
          </span>
        </span>
      </div>

      {quality === "os_robotic" && (
        <p
          data-testid="voice-os-robotic-banner"
          className="mt-3 rounded-lg border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-xs leading-relaxed text-[var(--muted-foreground)]"
        >
          {t("voice.quickWin.osRoboticHint", {
            defaultValue:
              "Currently falling back to the built-in OS speech synthesizer. Enable a neural cloud voice or install the offline Kokoro pack below for natural pronunciation.",
          })}
        </p>
      )}

      {errorMsg && (
        <p
          role="alert"
          data-testid="voice-quick-enable-error"
          className="mt-3 text-xs leading-relaxed text-[var(--danger-text)]"
        >
          {errorMsg}
        </p>
      )}

      <div className="mt-3 space-y-2.5">
        {reusableProviders.length > 0 ? (
          reusableProviders.map((item) => {
            const busy = enablingKey === item.provider;
            return (
              <div
                key={item.provider}
                data-testid={`reusable-tts-provider-${item.provider}`}
                className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
              >
                <div className="min-w-0 flex-1 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <KeyRound size={14} aria-hidden="true" className="text-[var(--primary)]" />
                    <span className="text-sm font-medium text-[var(--foreground)]">
                      {item.label}
                    </span>
                    <span className="rounded border border-[var(--border)] bg-[var(--secondary)] px-1.5 py-0.5 text-[11px] text-[var(--muted-foreground)]">
                      {t("voice.quickWin.savedKeyBadge", {
                        defaultValue: "Saved key detected",
                      })}
                    </span>
                  </div>
                  <p className="font-mono text-xs text-[var(--muted-foreground)]">
                    {t("voice.quickWin.recommendedModelLine", {
                      model: item.recommended_model,
                      defaultValue: "Recommended model: {{model}}",
                    })}
                  </p>
                </div>

                <button
                  type="button"
                  disabled={Boolean(enablingKey)}
                  data-testid={`quick-enable-btn-${item.provider}`}
                  onClick={() => void handleReuseEnable(item)}
                  className="inline-flex min-h-[36px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  {busy ? (
                    <Loader2 size={14} className="animate-spin" aria-hidden="true" />
                  ) : (
                    <Sparkles size={14} aria-hidden="true" />
                  )}
                  <span>
                    {busy
                      ? t("voice.quickWin.enabling", { defaultValue: "Enabling…" })
                      : t("voice.quickWin.enableOneClick", {
                          defaultValue: "One-Click Enable",
                        })}
                  </span>
                </button>
              </div>
            );
          })
        ) : (
          <p className="text-xs text-[var(--muted-foreground)]">
            {t("voice.quickWin.noSavedKeyHint", {
              defaultValue:
                "No SiliconFlow or DashScope API key detected yet. Add one in Models & Providers, or connect a local OpenAI-compatible voice server below.",
            })}
          </p>
        )}
      </div>

      <div className="mt-4 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label
            htmlFor={auditionInputId}
            className="text-xs font-medium text-[var(--foreground)]"
          >
            {t("voice.quickWin.auditionLabel", {
              defaultValue: "Quick Voice Audition",
            })}
          </label>
          <button
            type="button"
            disabled={auditionPending || !auditionText.trim()}
            data-testid="quick-audition-btn"
            onClick={() => void handleAudition()}
            className="inline-flex min-h-[32px] items-center gap-1.5 rounded-lg border border-[var(--border)] bg-[var(--card)] px-2.5 py-1 text-xs font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--accent)] disabled:opacity-50"
          >
            {auditionPending ? (
              <Loader2 size={13} className="animate-spin" aria-hidden="true" />
            ) : (
              <Play size={13} aria-hidden="true" />
            )}
            <span>
              {auditionPending
                ? t("voice.quickWin.auditioning", { defaultValue: "Synthesizing…" })
                : t("voice.quickWin.auditionBtn", { defaultValue: "Preview Active Voice" })}
            </span>
          </button>
        </div>

        <input
          id={auditionInputId}
          type="text"
          value={auditionText}
          maxLength={300}
          placeholder={t("voice.quickWin.auditionPlaceholder", {
            defaultValue: "Enter sample text to test the active voice…",
          })}
          onChange={(e) => setAuditionText(e.target.value)}
          className="mt-2 w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
        />

        {auditionError && (
          <p role="alert" className="mt-2 text-xs text-[var(--danger-text)]">
            {auditionError}
          </p>
        )}
        {auditionUrl && (
          <audio
            aria-label={t("voice.quickWin.auditionAudioAria", {
              defaultValue: "Quick voice audition playback",
            })}
            src={auditionUrl}
            controls
            autoPlay
            className="mt-2 w-full"
          />
        )}
      </div>

      <div className="mt-3">
        <button
          type="button"
          aria-expanded={localOpen}
          data-testid="toggle-local-openai-tts"
          onClick={() => setLocalOpen((open) => !open)}
          className="inline-flex items-center gap-1.5 text-xs font-medium text-[var(--muted-foreground)] transition-colors hover:text-[var(--foreground)]"
        >
          <Server size={13} aria-hidden="true" />
          <span>
            {t("voice.quickWin.localEndpointToggle", {
              defaultValue: "Connect Local OpenAI-Compatible TTS (127.0.0.1)",
            })}
          </span>
          <ChevronDown
            size={13}
            aria-hidden="true"
            className={`transition-transform ${localOpen ? "rotate-180" : ""}`}
          />
        </button>

        {localOpen && (
          <form
            onSubmit={(e) => void handleLocalEnable(e)}
            data-testid="local-openai-tts-form"
            className="mt-2.5 space-y-2.5 rounded-lg border border-[var(--border)] bg-[var(--background)] p-3"
          >
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3">
              <div className="sm:col-span-2">
                <label
                  htmlFor={urlInputId}
                  className="mb-1 block text-xs font-medium text-[var(--foreground)]"
                >
                  {t("voice.quickWin.localUrlLabel", {
                    defaultValue: "Loopback Endpoint URL",
                  })}
                </label>
                <input
                  id={urlInputId}
                  type="text"
                  value={localUrl}
                  onChange={(e) => setLocalUrl(e.target.value)}
                  placeholder={t("voice.quickWin.localUrlPlaceholder", {
                    defaultValue: "http://127.0.0.1:8080/v1/audio/speech",
                  })}
                  className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 font-mono text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
                />
              </div>

              <div>
                <label
                  htmlFor={modelInputId}
                  className="mb-1 block text-xs font-medium text-[var(--foreground)]"
                >
                  {t("voice.quickWin.localModelLabel", {
                    defaultValue: "Model ID",
                  })}
                </label>
                <input
                  id={modelInputId}
                  type="text"
                  value={localModel}
                  onChange={(e) => setLocalModel(e.target.value)}
                  placeholder={t("voice.quickWin.localModelPlaceholder", {
                    defaultValue: "tts-1",
                  })}
                  className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 font-mono text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
                />
              </div>
            </div>

            <div className="flex flex-wrap items-end justify-between gap-2.5">
              <div className="min-w-[180px] flex-1">
                <label
                  htmlFor={voiceInputId}
                  className="mb-1 block text-xs font-medium text-[var(--foreground)]"
                >
                  {t("voice.quickWin.localVoiceLabel", {
                    defaultValue: "Voice ID (Optional)",
                  })}
                </label>
                <input
                  id={voiceInputId}
                  type="text"
                  value={localVoice}
                  onChange={(e) => setLocalVoice(e.target.value)}
                  placeholder={t("voice.quickWin.localVoicePlaceholder", {
                    defaultValue: "alloy / zf_001",
                  })}
                  className="w-full rounded-lg border border-[var(--border)] bg-[var(--card)] px-3 py-1.5 font-mono text-xs text-[var(--foreground)] outline-none focus:border-[var(--primary)]"
                />
              </div>

              <button
                type="submit"
                disabled={Boolean(enablingKey)}
                data-testid="local-openai-tts-submit"
                className="inline-flex min-h-[34px] items-center gap-1.5 rounded-lg bg-[var(--primary)] px-3 py-1.5 text-xs font-semibold text-[var(--primary-foreground)] transition-opacity hover:opacity-90 disabled:opacity-50"
              >
                {enablingKey === "local_openai_tts" && (
                  <Loader2 size={13} className="animate-spin" aria-hidden="true" />
                )}
                <span>
                  {t("voice.quickWin.localConnectBtn", {
                    defaultValue: "Use Local Endpoint",
                  })}
                </span>
              </button>
            </div>
          </form>
        )}
      </div>
    </section>
  );
}

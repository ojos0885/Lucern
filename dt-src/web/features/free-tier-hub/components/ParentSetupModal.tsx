"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  AlertTriangle,
  Check,
  Copy,
  KeyRound,
  ShieldCheck,
  Trash2,
  Wifi,
} from "lucide-react";
import { Dialog } from "@/shared/ui/Dialog";
import { inputClass, selectClass, selectOptionClass } from "@/components/settings/shared";
import {
  applySetupShortcode,
  createFamilyProxySession,
  encodeSetupShortcode,
  listLanDevices,
  previewSetupShortcode,
  revokeLanDevice,
  type FamilyProxySessionResponse,
  type LanPairedDeviceItem,
  type SetupShortcodeApplyResponse,
  type SetupShortcodeEncodeResponse,
  type SetupShortcodePreviewResponse,
} from "@/features/free-tier-hub/transport/free-tier-client";

export interface ParentSetupModalProps {
  open: boolean;
  onClose: () => void;
  initialTab?: "shortcode" | "family_proxy";
  initialSetupUri?: string;
  onApplied?: (result: SetupShortcodeApplyResponse) => void;
}

const PROVIDER_PRESET_DEFAULTS: ReadonlyArray<{
  id: string;
  label: string;
  baseUrl: string;
  model: string;
}> = [
  {
    id: "zhipu",
    label: "Zhipu (GLM-4.7-Flash)",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4",
    model: "glm-4.7-flash",
  },
  {
    id: "modelscope",
    label: "ModelScope (Qwen3-8B)",
    baseUrl: "https://api-inference.modelscope.cn/v1",
    model: "Qwen/Qwen3-8B",
  },
  {
    id: "openrouter",
    label: "OpenRouter (Nemotron 550B Free)",
    baseUrl: ["https://openrouter.ai", "api", "v1"].join("/"),
    model: "nvidia/nemotron-3-ultra-550b-a55b:free",
  },
  {
    id: "siliconflow",
    label: "SiliconFlow",
    baseUrl: "https://api.siliconflow.cn/v1",
    model: "deepseek-ai/DeepSeek-V4.1-Flash",
  },
  {
    id: "dashscope",
    label: "DashScope",
    baseUrl: "https://dashscope.aliyuncs.com/compatible-mode/v1",
    model: "qwen3.7-plus",
  },
  {
    id: "gemini",
    label: "Google Gemini",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
    model: "gemini-3.1-flash-lite",
  },
  {
    id: "groq",
    label: "Groq",
    baseUrl: "https://api.groq.com/openai/v1",
    model: "llama-3.1-8b-instant",
  },
];

export function ParentSetupModal(props: ParentSetupModalProps) {
  if (!props.open) return null;
  const resetKey = `${props.initialTab ?? "shortcode"}:${props.initialSetupUri ?? ""}`;
  return <ParentSetupModalContent key={resetKey} {...props} />;
}

function ParentSetupModalContent({
  open,
  onClose,
  initialTab = "shortcode",
  initialSetupUri = "",
  onApplied,
}: ParentSetupModalProps) {
  const { t } = useTranslation();
  const baseId = useId();
  const [activeTab, setActiveTab] = useState<"shortcode" | "family_proxy">(
    initialTab,
  );

  // Student import / preview / apply state
  const [rawCode, setRawCode] = useState(initialSetupUri);
  const [importPin, setImportPin] = useState("");
  const [previewResult, setPreviewResult] =
    useState<SetupShortcodePreviewResponse | null>(null);
  const [appliedMessage, setAppliedMessage] = useState("");
  const [importBusy, setImportBusy] = useState(false);
  const [importError, setImportError] = useState("");

  // Parent encode state
  const [encodeMode, setEncodeMode] = useState<"key" | "lan_proxy">("key");
  const [encodeProvider, setEncodeProvider] = useState("zhipu");
  const [encodeModel, setEncodeModel] = useState("glm-4.7-flash");
  const [encodeBaseUrl, setEncodeBaseUrl] = useState(
    "https://open.bigmodel.cn/api/paas/v4",
  );
  const [encodeApiKey, setEncodeApiKey] = useState("");
  const [encodePin, setEncodePin] = useState("");
  const [encodeResult, setEncodeResult] =
    useState<SetupShortcodeEncodeResponse | null>(null);
  const [encodeBusy, setEncodeBusy] = useState(false);
  const [encodeError, setEncodeError] = useState("");
  const [copiedTarget, setCopiedTarget] = useState<string | null>(null);

  // Family proxy state
  const [allowedModelsText, setAllowedModelsText] = useState(
    "glm-4.7-flash, Qwen/Qwen3-8B",
  );
  const [dailyReqLimit, setDailyReqLimit] = useState(120);
  const [dailyTokenLimit, setDailyTokenLimit] = useState(200000);
  const [expiresInHours, setExpiresInHours] = useState(720);
  const [proxySession, setProxySession] =
    useState<FamilyProxySessionResponse | null>(null);
  const [proxyBusy, setProxyBusy] = useState(false);
  const [proxyError, setProxyError] = useState("");
  const [devices, setDevices] = useState<LanPairedDeviceItem[]>([]);
  const [devicesLoading, setDevicesLoading] = useState(
    initialTab === "family_proxy",
  );
  const [revokingId, setRevokingId] = useState<string | null>(null);

  const handleClose = () => {
    setImportPin("");
    setEncodeApiKey("");
    setEncodePin("");
    setEncodeResult(null);
    setPreviewResult(null);
    setImportError("");
    setEncodeError("");
    setProxyError("");
    setCopiedTarget(null);
    onClose();
  };

  const refreshDevices = useCallback(async () => {
    setDevicesLoading(true);
    try {
      const items = await listLanDevices();
      setDevices(items);
    } catch {
      // Keep UI clean if devices endpoint is unavailable in tests
    } finally {
      setDevicesLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!open || activeTab !== "family_proxy") return;
    let active = true;
    void listLanDevices()
      .then((items) => {
        if (active) setDevices(items);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setDevicesLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, activeTab]);

  const handleCopy = async (label: string, text: string) => {
    try {
      await navigator.clipboard?.writeText(text);
      setCopiedTarget(label);
      window.setTimeout(() => {
        setCopiedTarget((curr) => (curr === label ? null : curr));
      }, 2200);
    } catch {
      setCopiedTarget(label);
    }
  };

  const handlePreviewShortcode = async () => {
    if (!rawCode.trim() || !importPin.trim() || importBusy) return;
    setImportBusy(true);
    setImportError("");
    setAppliedMessage("");
    try {
      const res = await previewSetupShortcode({
        raw_code: rawCode.trim(),
        pin: importPin.trim(),
      });
      setPreviewResult(res);
    } catch (err) {
      setPreviewResult(null);
      setImportError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.actionFailed", { defaultValue: "操作失败，请检查输入后重试。" }),
      );
    } finally {
      setImportBusy(false);
    }
  };

  const handleApplyShortcode = async () => {
    if (!rawCode.trim() || !importPin.trim() || importBusy) return;
    setImportBusy(true);
    setImportError("");
    try {
      const res = await applySetupShortcode({
        raw_code: rawCode.trim(),
        pin: importPin.trim(),
        activate: true,
      });
      setAppliedMessage(
        t("v1_1_p2.shortcodeApplied", {
          provider: res.provider,
          model: res.model,
          defaultValue: "已安全写入 {{provider}} ({{model}})",
        }),
      );
      setImportPin("");
      onApplied?.(res);
    } catch (err) {
      setImportError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.actionFailed", { defaultValue: "操作失败，请检查输入后重试。" }),
      );
    } finally {
      setImportBusy(false);
    }
  };

  const handleEncodeShortcode = async () => {
    if (!encodePin.trim() || encodeBusy) return;
    if (encodeMode === "key" && !encodeApiKey.trim()) return;
    setEncodeBusy(true);
    setEncodeError("");
    try {
      const res = await encodeSetupShortcode({
        mode: encodeMode,
        pin: encodePin.trim(),
        provider: encodeMode === "lan_proxy" ? "family_proxy" : encodeProvider,
        model: encodeModel.trim(),
        base_url: encodeBaseUrl.trim(),
        ...(encodeMode === "key" ? { api_key: encodeApiKey.trim() } : {}),
      });
      setEncodeResult(res);
      setEncodeApiKey("");
    } catch (err) {
      setEncodeError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.actionFailed", { defaultValue: "操作失败，请检查输入后重试。" }),
      );
    } finally {
      setEncodeBusy(false);
    }
  };

  const handleCreateFamilyProxy = async () => {
    if (proxyBusy) return;
    setProxyBusy(true);
    setProxyError("");
    try {
      const allowedModels = allowedModelsText
        .split(",")
        .map((m) => m.trim())
        .filter(Boolean);
      const session = await createFamilyProxySession({
        allowed_models: allowedModels,
        daily_req_limit: dailyReqLimit,
        daily_token_limit: dailyTokenLimit,
        expires_in_hours: expiresInHours,
      });
      setProxySession(session);
      await refreshDevices();
    } catch (err) {
      setProxyError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.actionFailed", { defaultValue: "操作失败，请检查输入后重试。" }),
      );
    } finally {
      setProxyBusy(false);
    }
  };

  const handleRevokeDevice = async (deviceId: string) => {
    setRevokingId(deviceId);
    try {
      await revokeLanDevice(deviceId);
      await refreshDevices();
    } catch (err) {
      setProxyError(
        err instanceof Error
          ? err.message
          : t("v1_1_p2.actionFailed", { defaultValue: "操作失败，请检查输入后重试。" }),
      );
    } finally {
      setRevokingId(null);
    }
  };

  const primaryLanIp = proxySession?.lan_addresses?.[0] ?? "";
  const proxyPort = proxySession?.proxy_port ?? proxySession?.backend_port ?? 8001;
  const proxyLanEndpoint = primaryLanIp
    ? `http://${primaryLanIp}:${proxyPort}/api/family-proxy/v1`
    : "";

  const familyDevices = devices.filter(
    (d) => d.scope === "family_proxy" && d.active,
  );

  return (
    <Dialog
      open={open}
      onClose={handleClose}
      size="lg"
      title={t("v1_1_p2.parentSetupTitle", {
        defaultValue: "家长 / 老师代配与家庭局域网代理",
      })}
      closeLabel={t("v1_1_p2.parentSetupClose", { defaultValue: "关闭" })}
    >
      <div className="space-y-4" data-testid="parent-setup-modal-body">
        <div
          role="tablist"
          aria-label={t("v1_1_p2.parentSetupTitle", {
            defaultValue: "家长 / 老师代配与家庭局域网代理",
          })}
          className="flex flex-wrap gap-2 border-b border-[var(--border)] pb-3"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "shortcode"}
            data-testid="parent-setup-tab-btn-shortcode"
            onClick={() => setActiveTab("shortcode")}
            className={`inline-flex min-h-[44px] items-center gap-2 rounded-xl border px-4 py-2 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
              activeTab === "shortcode"
                ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:bg-[var(--muted)]"
            }`}
          >
            <KeyRound size={15} aria-hidden="true" />
            <span>
              {t("v1_1_p2.parentTabShortcode", {
                defaultValue: "加密配置口令 (lucern://)",
              })}
            </span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "family_proxy"}
            data-testid="parent-setup-tab-btn-family-proxy"
            onClick={() => setActiveTab("family_proxy")}
            className={`inline-flex min-h-[44px] items-center gap-2 rounded-xl border px-4 py-2 text-[13px] font-medium transition-colors focus-visible:outline-2 focus-visible:outline-[var(--ring)] ${
              activeTab === "family_proxy"
                ? "border-[var(--primary)] bg-[var(--accent)] text-[var(--accent-foreground)]"
                : "border-[var(--border)] bg-[var(--card)] text-[var(--foreground)] hover:bg-[var(--muted)]"
            }`}
          >
            <Wifi size={15} aria-hidden="true" />
            <span>
              {t("v1_1_p2.parentTabFamilyProxy", {
                defaultValue: "局域网家庭代理",
              })}
            </span>
          </button>
        </div>

        {activeTab === "shortcode" ? (
          <div className="space-y-5" data-testid="parent-setup-tab-shortcode">
            {/* Student Import / Preview / Apply */}
            <section
              data-testid="parent-setup-import-section"
              className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <div className="flex items-center gap-2">
                <ShieldCheck
                  size={16}
                  aria-hidden="true"
                  className="text-[var(--primary)]"
                />
                <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                  {t("v1_1_p2.shortcodeImportHeading", {
                    defaultValue: "导入家长或老师发来的配置口令",
                  })}
                </h3>
              </div>

              <div className="grid gap-3 sm:grid-cols-3">
                <div className="space-y-1.5 sm:col-span-2">
                  <label
                    htmlFor={`${baseId}-import-code`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodePasteLabel", {
                      defaultValue: "配置口令或 lucern:// 链接",
                    })}
                  </label>
                  <input
                    id={`${baseId}-import-code`}
                    data-testid="parent-setup-import-input"
                    type="text"
                    autoComplete="off"
                    spellCheck={false}
                    className={inputClass}
                    value={rawCode}
                    onChange={(e) => {
                      setRawCode(e.target.value);
                      setPreviewResult(null);
                      setAppliedMessage("");
                      setImportError("");
                    }}
                    placeholder={t("v1_1_p2.shortcodePastePlaceholder", {
                      defaultValue:
                        "粘贴 LUCERN-SETUP-1:... 或 lucern://setup?...",
                    })}
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-import-pin`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodePinLabel", {
                      defaultValue: "4-12 位配对口令 PIN",
                    })}
                  </label>
                  <input
                    id={`${baseId}-import-pin`}
                    data-testid="parent-setup-import-pin"
                    type="password"
                    autoComplete="off"
                    maxLength={12}
                    className={inputClass}
                    value={importPin}
                    onChange={(e) => setImportPin(e.target.value)}
                    placeholder={t("v1_1_p2.shortcodePinLabel", {
                      defaultValue: "4-12 位配对口令 PIN",
                    })}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  data-testid="parent-setup-preview-btn"
                  disabled={importBusy || !rawCode.trim() || !importPin.trim()}
                  onClick={() => void handlePreviewShortcode()}
                  className="inline-flex min-h-[44px] items-center justify-center rounded-xl border border-[var(--border)] bg-[var(--background)] px-4 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                >
                  {t("v1_1_p2.shortcodePreviewBtn", {
                    defaultValue: "解密预览（不写入）",
                  })}
                </button>
                {previewResult && (
                  <button
                    type="button"
                    data-testid="parent-setup-apply-btn"
                    disabled={importBusy || previewResult.expired}
                    onClick={() => void handleApplyShortcode()}
                    className="inline-flex min-h-[44px] items-center justify-center rounded-xl bg-[var(--primary)] px-4 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-colors hover:brightness-95 focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                  >
                    {t("v1_1_p2.shortcodeApplyBtn", {
                      defaultValue: "确认并应用到本机",
                    })}
                  </button>
                )}
              </div>

              {importError && (
                <p
                  role="alert"
                  data-testid="parent-setup-import-error"
                  className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--danger-text)]"
                >
                  {importError}
                </p>
              )}

              {previewResult && (
                <div
                  data-testid="parent-setup-preview-card"
                  className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-[13px]"
                >
                  <p className="font-medium text-[var(--foreground)]">
                    {t("v1_1_p2.shortcodePreviewSummary", {
                      provider: previewResult.provider,
                      model: previewResult.model,
                      keyHint: previewResult.key_hint,
                      defaultValue:
                        "渠道：{{provider}} · 模型：{{model}} · 密钥掩码：{{keyHint}}",
                    })}
                  </p>
                  <p className="break-all font-mono text-[12.5px] text-[var(--muted-foreground)]">
                    {previewResult.base_url}
                  </p>
                  {previewResult.warnings?.includes("master_key_detected") && (
                    <div
                      role="status"
                      data-testid="parent-setup-preview-master-warning"
                      className="flex items-start gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[13px] text-[var(--warning-foreground)]"
                    >
                      <AlertTriangle
                        size={15}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0"
                      />
                      <span>
                        {t("v1_1_p2.masterKeyWarning", {
                          defaultValue:
                            "检测到疑似主账号/管理员密钥：建议改用有额度上限的子密钥或局域网家庭代理。",
                        })}
                      </span>
                    </div>
                  )}
                  {(!previewResult.is_official_host ||
                    previewResult.warnings?.includes("untrusted_base_url")) && (
                    <div
                      role="status"
                      data-testid="parent-setup-untrusted-host-warning"
                      className="flex items-start gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[13px] text-[var(--warning-foreground)]"
                    >
                      <AlertTriangle
                        size={15}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0"
                      />
                      <span>
                        {t("v1_1_p2.shortcodeUntrustedHost", {
                          defaultValue:
                            "注意：此口令指向非官方域名，请确认来源可信后再应用。",
                        })}
                      </span>
                    </div>
                  )}
                </div>
              )}

              {appliedMessage && (
                <p
                  role="status"
                  data-testid="parent-setup-applied-status"
                  className="rounded-xl border border-[var(--success)] bg-[var(--success-surface)] px-3 py-2 text-[13px] font-medium text-[var(--success-foreground)]"
                >
                  {appliedMessage}
                </p>
              )}
            </section>

            {/* Parent / Teacher Encode */}
            <section
              data-testid="parent-setup-encode-section"
              className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("v1_1_p2.shortcodeCreateHeading", {
                  defaultValue: "生成加密代配口令（家长 / 老师端）",
                })}
              </h3>
              <p className="text-[12.5px] text-[var(--muted-foreground)]">
                {t("v1_1_p2.shortcodePinHint", {
                  defaultValue:
                    "必须设置 4-12 位 PIN 码用于加密口令，绝不生成明文密钥口令。",
                })}
              </p>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-encode-mode`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodeModeLabel", {
                      defaultValue: "口令模式",
                    })}
                  </label>
                  <select
                    id={`${baseId}-encode-mode`}
                    data-testid="parent-setup-encode-mode"
                    className={selectClass}
                    value={encodeMode}
                    onChange={(e) => {
                      const nextMode =
                        e.target.value === "lan_proxy" ? "lan_proxy" : "key";
                      setEncodeMode(nextMode);
                      if (nextMode === "lan_proxy") {
                        setEncodeBaseUrl("");
                      } else {
                        const preset = PROVIDER_PRESET_DEFAULTS.find(
                          (p) => p.id === encodeProvider,
                        );
                        if (preset) setEncodeBaseUrl(preset.baseUrl);
                      }
                    }}
                  >
                    <option value="key" className={selectOptionClass}>
                      {t("v1_1_p2.shortcodeModeKey", {
                        defaultValue: "加密子密钥口令 (HTTPS)",
                      })}
                    </option>
                    <option value="lan_proxy" className={selectOptionClass}>
                      {t("v1_1_p2.shortcodeModeLanProxy", {
                        defaultValue: "局域网家庭代理口令 (不传原 Key)",
                      })}
                    </option>
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-encode-provider`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodeProviderLabel", {
                      defaultValue: "服务商",
                    })}
                  </label>
                  <select
                    id={`${baseId}-encode-provider`}
                    data-testid="parent-setup-encode-provider"
                    className={selectClass}
                    disabled={encodeMode === "lan_proxy"}
                    value={encodeProvider}
                    onChange={(e) => {
                      const next = e.target.value;
                      setEncodeProvider(next);
                      const preset = PROVIDER_PRESET_DEFAULTS.find(
                        (p) => p.id === next,
                      );
                      if (preset) {
                        setEncodeModel(preset.model);
                        setEncodeBaseUrl(preset.baseUrl);
                      }
                    }}
                  >
                    {PROVIDER_PRESET_DEFAULTS.map((p) => (
                      <option
                        key={p.id}
                        value={p.id}
                        className={selectOptionClass}
                      >
                        {p.label}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-encode-model`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodeModelLabel", {
                      defaultValue: "默认模型",
                    })}
                  </label>
                  <input
                    id={`${baseId}-encode-model`}
                    data-testid="parent-setup-encode-model"
                    type="text"
                    className={inputClass}
                    value={encodeModel}
                    onChange={(e) => setEncodeModel(e.target.value)}
                  />
                </div>

                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-encode-baseurl`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodeBaseUrlLabel", {
                      defaultValue: "接口地址 (Base URL)",
                    })}
                  </label>
                  <input
                    id={`${baseId}-encode-baseurl`}
                    data-testid="parent-setup-encode-baseurl"
                    type="url"
                    className={inputClass}
                    value={encodeBaseUrl}
                    onChange={(e) => setEncodeBaseUrl(e.target.value)}
                  />
                </div>

                {encodeMode === "key" && (
                  <div className="space-y-1.5">
                    <label
                      htmlFor={`${baseId}-encode-apikey`}
                      className="block text-[13px] font-medium text-[var(--foreground)]"
                    >
                      {t("v1_1_p2.shortcodeApiKeyLabel", {
                        defaultValue: "待分享的子账号 API Key",
                      })}
                    </label>
                    <input
                      id={`${baseId}-encode-apikey`}
                      data-testid="parent-setup-encode-apikey"
                      type="password"
                      autoComplete="off"
                      className={inputClass}
                      value={encodeApiKey}
                      onChange={(e) => setEncodeApiKey(e.target.value)}
                    />
                  </div>
                )}

                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-encode-pin`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.shortcodePinLabel", {
                      defaultValue: "4-12 位配对口令 PIN",
                    })}
                  </label>
                  <input
                    id={`${baseId}-encode-pin`}
                    data-testid="parent-setup-encode-pin"
                    type="password"
                    autoComplete="off"
                    minLength={4}
                    maxLength={12}
                    className={inputClass}
                    value={encodePin}
                    onChange={(e) => setEncodePin(e.target.value)}
                  />
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  data-testid="parent-setup-generate-btn"
                  disabled={
                    encodeBusy ||
                    !encodePin.trim() ||
                    (encodeMode === "key" && !encodeApiKey.trim())
                  }
                  onClick={() => void handleEncodeShortcode()}
                  className="inline-flex min-h-[44px] items-center justify-center rounded-xl bg-[var(--primary)] px-4 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-colors hover:brightness-95 focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                >
                  {t("v1_1_p2.shortcodeGenerateBtn", {
                    defaultValue: "生成加密口令",
                  })}
                </button>
              </div>

              {encodeError && (
                <p
                  role="alert"
                  data-testid="parent-setup-encode-error"
                  className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--danger-text)]"
                >
                  {encodeError}
                </p>
              )}

              {encodeResult && (
                <div
                  data-testid="parent-setup-encode-result"
                  className="space-y-3 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-[13px]"
                >
                  {encodeResult.warnings?.includes("master_key_detected") && (
                    <div
                      role="status"
                      data-testid="parent-setup-master-key-warning"
                      className="flex items-start gap-2 rounded-xl border border-[var(--warning)] bg-[var(--warning-surface)] px-3 py-2 text-[13px] text-[var(--warning-foreground)]"
                    >
                      <AlertTriangle
                        size={15}
                        aria-hidden="true"
                        className="mt-0.5 shrink-0"
                      />
                      <span>
                        {t("v1_1_p2.masterKeyWarning", {
                          defaultValue:
                            "检测到疑似主账号/管理员密钥：建议改用有额度上限的子密钥或局域网家庭代理。",
                        })}
                      </span>
                    </div>
                  )}

                  <p className="font-mono text-[12.5px] text-[var(--muted-foreground)]">
                    {encodeResult.key_hint}
                  </p>

                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      data-testid="parent-setup-copy-code-btn"
                      onClick={() =>
                        void handleCopy("shortcode", encodeResult.shortcode)
                      }
                      className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    >
                      {copiedTarget === "shortcode" ? (
                        <Check size={14} aria-hidden="true" />
                      ) : (
                        <Copy size={14} aria-hidden="true" />
                      )}
                      <span>
                        {t("v1_1_p2.shortcodeCopyCodeBtn", {
                          defaultValue: "复制短口令",
                        })}
                      </span>
                    </button>
                    <button
                      type="button"
                      data-testid="parent-setup-copy-uri-btn"
                      onClick={() => void handleCopy("uri", encodeResult.uri)}
                      className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    >
                      {copiedTarget === "uri" ? (
                        <Check size={14} aria-hidden="true" />
                      ) : (
                        <Copy size={14} aria-hidden="true" />
                      )}
                      <span>
                        {t("v1_1_p2.shortcodeCopyUriBtn", {
                          defaultValue: "复制 lucern:// 链接",
                        })}
                      </span>
                    </button>
                    {copiedTarget && (
                      <span
                        role="status"
                        className="text-[12.5px] font-medium text-[var(--success)]"
                      >
                        {t("v1_1_p2.shortcodeCopied", {
                          defaultValue: "已复制到剪贴板",
                        })}
                      </span>
                    )}
                  </div>
                </div>
              )}
            </section>
          </div>
        ) : (
          <div className="space-y-4" data-testid="parent-setup-tab-family-proxy">
            <section className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4">
              <h3 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("v1_1_p2.familyProxyHeading", {
                  defaultValue: "局域网家庭代理配对（同一 Wi-Fi 免传 API Key）",
                })}
              </h3>
              <p
                data-testid="parent-setup-family-honest-note"
                className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[12.5px] leading-relaxed text-[var(--muted-foreground)]"
              >
                {t("v1_1_p2.familyProxyHonestNote", {
                  defaultValue:
                    "说明：此模式仅在同一局域网且家长电脑保持开机时可用；孩子设备仅获得受限令牌，无法读取您的原始 API Key 或设置。",
                })}
              </p>

              <div className="grid gap-3 sm:grid-cols-2">
                <div className="space-y-1.5 sm:col-span-2">
                  <label
                    htmlFor={`${baseId}-proxy-models`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.familyProxyModelsLabel", {
                      defaultValue: "允许模型白名单（逗号分隔）",
                    })}
                  </label>
                  <input
                    id={`${baseId}-proxy-models`}
                    data-testid="family-proxy-models-input"
                    type="text"
                    className={inputClass}
                    value={allowedModelsText}
                    onChange={(e) => setAllowedModelsText(e.target.value)}
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-proxy-req-limit`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.familyProxyReqLimitLabel", {
                      defaultValue: "每日请求次数上限",
                    })}
                  </label>
                  <input
                    id={`${baseId}-proxy-req-limit`}
                    data-testid="family-proxy-req-limit-input"
                    type="number"
                    min={1}
                    max={5000}
                    className={inputClass}
                    value={dailyReqLimit}
                    onChange={(e) =>
                      setDailyReqLimit(Math.max(1, Number(e.target.value) || 1))
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-proxy-token-limit`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.familyProxyTokenLimitLabel", {
                      defaultValue: "每日 Token 上限",
                    })}
                  </label>
                  <input
                    id={`${baseId}-proxy-token-limit`}
                    data-testid="family-proxy-token-limit-input"
                    type="number"
                    min={1000}
                    max={10000000}
                    className={inputClass}
                    value={dailyTokenLimit}
                    onChange={(e) =>
                      setDailyTokenLimit(
                        Math.max(1000, Number(e.target.value) || 1000),
                      )
                    }
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor={`${baseId}-proxy-hours`}
                    className="block text-[13px] font-medium text-[var(--foreground)]"
                  >
                    {t("v1_1_p2.familyProxyHoursLabel", {
                      defaultValue: "授权有效时长（小时）",
                    })}
                  </label>
                  <input
                    id={`${baseId}-proxy-hours`}
                    data-testid="family-proxy-hours-input"
                    type="number"
                    min={1}
                    max={8760}
                    className={inputClass}
                    value={expiresInHours}
                    onChange={(e) =>
                      setExpiresInHours(Math.max(1, Number(e.target.value) || 1))
                    }
                  />
                </div>
              </div>

              <button
                type="button"
                data-testid="family-proxy-create-btn"
                disabled={proxyBusy}
                onClick={() => void handleCreateFamilyProxy()}
                className="inline-flex min-h-[44px] items-center justify-center rounded-xl bg-[var(--primary)] px-4 py-2 text-[13px] font-medium text-[var(--primary-foreground)] transition-colors hover:brightness-95 focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
              >
                {t("v1_1_p2.familyProxyCreateBtn", {
                  defaultValue: "生成局域网配对码与 PIN",
                })}
              </button>

              {proxyError && (
                <p
                  role="alert"
                  className="rounded-xl border border-[var(--border)] bg-[var(--background)] px-3 py-2 text-[13px] text-[var(--danger-text)]"
                >
                  {proxyError}
                </p>
              )}

              {proxySession && (
                <div
                  data-testid="family-proxy-session-result"
                  className="space-y-2 rounded-xl border border-[var(--border)] bg-[var(--background)] p-3 text-[13px]"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <p className="text-[12.5px] text-[var(--muted-foreground)]">
                        {t("v1_1_p2.familyProxyPinLabel", {
                          defaultValue: "6 位配对 PIN",
                        })}
                      </p>
                      <p
                        data-testid="family-proxy-pin"
                        className="font-mono text-lg font-semibold tracking-widest text-[var(--foreground)]"
                      >
                        {proxySession.pin}
                      </p>
                    </div>
                    <button
                      type="button"
                      data-testid="family-proxy-copy-btn"
                      onClick={() =>
                        void handleCopy(
                          "proxy",
                          `${proxyLanEndpoint} PIN:${proxySession.pin}`,
                        )
                      }
                      className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] font-medium text-[var(--foreground)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)]"
                    >
                      {copiedTarget === "proxy" ? (
                        <Check size={14} aria-hidden="true" />
                      ) : (
                        <Copy size={14} aria-hidden="true" />
                      )}
                      <span>
                        {t("v1_1_p2.familyProxyCopyBtn", {
                          defaultValue: "复制配对信息",
                        })}
                      </span>
                    </button>
                  </div>
                  {proxyLanEndpoint && (
                    <div>
                      <p className="text-[12.5px] text-[var(--muted-foreground)]">
                        {t("v1_1_p2.familyProxyAddressLabel", {
                          defaultValue: "局域网代理地址（Wi-Fi 优先）",
                        })}
                      </p>
                      <p
                        data-testid="family-proxy-lan-address"
                        className="break-all font-mono text-[13px] text-[var(--foreground)]"
                      >
                        {proxyLanEndpoint}
                      </p>
                    </div>
                  )}
                </div>
              )}
            </section>

            {/* Paired Devices List */}
            <section
              data-testid="family-proxy-devices-list"
              className="space-y-3 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-4"
            >
              <h4 className="text-[14px] font-semibold text-[var(--foreground)]">
                {t("v1_1_p2.familyProxyDevicesTitle", {
                  defaultValue: "已配对家庭设备",
                })}
              </h4>
              {!devicesLoading && familyDevices.length === 0 ? (
                <p className="text-[13px] text-[var(--muted-foreground)]">
                  {t("v1_1_p2.familyProxyNoDevices", {
                    defaultValue: "暂无已配对的家庭代理设备。",
                  })}
                </p>
              ) : (
                <ul className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] bg-[var(--background)]">
                  {familyDevices.map((device) => (
                    <li
                      key={device.device_id}
                      data-testid={`family-proxy-device-${device.device_id}`}
                      className="flex flex-wrap items-center justify-between gap-2 p-3"
                    >
                      <div className="min-w-0 flex-1 space-y-0.5">
                        <p className="truncate text-[13px] font-medium text-[var(--foreground)]">
                          {device.device_name}
                        </p>
                        {device.daily_req_limit !== null && (
                          <p className="text-[12.5px] text-[var(--muted-foreground)]">
                            {t("v1_1_p2.familyProxyDeviceQuota", {
                              used: device.daily_req_used ?? 0,
                              limit: device.daily_req_limit,
                              defaultValue: "今日已用 {{used}} / {{limit}} 次",
                            })}
                          </p>
                        )}
                      </div>
                      <button
                        type="button"
                        data-testid={`family-proxy-revoke-${device.device_id}`}
                        disabled={revokingId === device.device_id}
                        onClick={() => void handleRevokeDevice(device.device_id)}
                        className="inline-flex min-h-[44px] items-center gap-1.5 rounded-xl border border-[var(--border)] bg-[var(--card)] px-3 py-2 text-[13px] font-medium text-[var(--danger-text)] transition-colors hover:bg-[var(--muted)] focus-visible:outline-2 focus-visible:outline-[var(--ring)] disabled:opacity-50"
                      >
                        <Trash2 size={14} aria-hidden="true" />
                        <span>
                          {t("v1_1_p2.familyProxyRevokeBtn", {
                            defaultValue: "吊销设备",
                          })}
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </div>
    </Dialog>
  );
}

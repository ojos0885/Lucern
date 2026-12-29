"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useId, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import {
  ArrowRight,
  Cable,
  Check,
  ChevronDown,
  Cpu,
  Eye,
  EyeOff,
  FlaskConical,
  ListChecks,
  Plus,
  Trash2,
} from "lucide-react";
import Tooltip from "@/shared/ui/Tooltip";
import {
  useSettings,
  type CatalogConnection,
  type CatalogModel,
  type CatalogProfile,
  type Discovery,
  type ServiceName,
} from "@/features/settings/store/SettingsStore";
import ProviderIcon from "@/components/common/ProviderIcon";
import {
  formatConfiguredProviderName,
  formatProviderLabel,
} from "@/lib/provider-branding";
import { scrollToSettingsElement } from "@/features/settings/navigation/settings-scroll";
import { voiceModelOptions } from "@/lib/voice-settings";
import {
  PROVIDER_SERVICES,
  REGISTRY_SERVICES,
  SERVICE_TITLES,
  defaultModelFor,
  flattenModels,
  modelProviderRef,
  providerAdapter,
  providerIdentity,
  providerProbeInput,
  providerRegistry,
  providerServiceSupport,
  providerUsage,
  stageRegistryAction,
  updateProvider,
  type RegistryEdit,
} from "@/lib/provider-registry";
import { randomUuid } from "@/lib/random-uuid";
import { AddProviderPanel, ProviderProtocol, type CustomProviderInput } from "./AddProviderPanel";
import { BulkModelImport } from "./BulkModelImport";
import { ModelNetworkEditor } from "./ModelNetworkEditor";
import { ModelTestPanel } from "./ModelTestPanel";
import { ProviderServices } from "./ProviderServices";
import {
  EditableRegistryName,
  RegistryField,
  RegistryProbe,
  registryButton,
  registryDanger,
  registryPrimary,
} from "./RegistryControls";
import {
  WorkspaceDetailEmpty,
  WorkspaceRail,
  WorkspaceSplit,
  workspaceCardClass,
} from "./WorkspaceShell";
import {
  inputClass,
  selectClass,
  selectOptionClass,
  stringifyExtraHeaders,
  subPanelClass,
} from "./shared";

const HardwareRecommendationPanel = dynamic(
  () =>
    import("./HardwareRecommendationPanel").then((m) => ({
      default: m.HardwareRecommendationPanel,
    })),
  { ssr: false },
);

const FreeTierHubPanel = dynamic(
  () =>
    import("@/features/free-tier-hub/components/FreeTierHubPanel").then(
      (m) => ({
        default: m.FreeTierHubPanel,
      }),
    ),
  { ssr: false },
);

const ParentSetupModal = dynamic(
  () =>
    import("@/features/free-tier-hub/components/ParentSetupModal").then(
      (m) => ({
        default: m.ParentSetupModal,
      }),
    ),
  { ssr: false },
);

interface DeepTutorSetupHandoffBridge {
  onSetupHandoff?: (callback: (uri: string) => void) => () => void;
  consumePendingSetupLink?: () => Promise<string | null>;
}

const EMPTY_QUICKSTART_PROVIDERS = [
  {
    id: "deepseek",
    aliases: ["deepseek"],
    zhName: "DeepSeek",
    enName: "DeepSeek",
    zhHint: "高性价比数理推理与日常辅导",
    enHint: "High-value STEM reasoning and chat",
  },
  {
    id: "siliconflow",
    aliases: ["siliconflow"],
    zhName: "硅基流动 SiliconFlow",
    enName: "SiliconFlow",
    zhHint: "国内直连多模型聚合（支持 DeepSeek / Qwen）",
    enHint: "Fast domestic multi-model gateway",
  },
  {
    id: "dashscope",
    aliases: ["dashscope", "qwen", "alibaba"],
    zhName: "通义千问 DashScope",
    enName: "Qwen / DashScope",
    zhHint: "阿里云百炼文本与视觉多模态模型",
    enHint: "Alibaba Qwen text and vision models",
  },
  {
    id: "openrouter",
    aliases: ["openrouter"],
    zhName: "OpenRouter",
    enName: "OpenRouter",
    zhHint: "一站接入海外主流模型与免费体验额度",
    enHint: "Global model router with free-tier options",
  },
  {
    id: "ollama",
    aliases: ["ollama"],
    zhName: "Ollama（本机离线）",
    enName: "Ollama (Local)",
    zhHint: "零 API 费用，完全本机离线运行",
    enHint: "Run private models locally at zero API cost",
  },
] as const;

function isServiceName(value: string | null): value is ServiceName {
  return Boolean(
    value && (REGISTRY_SERVICES as readonly string[]).includes(value),
  );
}

function findProviderIdForService(
  draft: ReturnType<typeof useSettings>["draft"],
  sources: ReturnType<typeof providerRegistry>,
  service: ServiceName,
  connectionTargets: ReturnType<typeof useSettings>["connectionTargets"],
  providers: ReturnType<typeof useSettings>["providers"],
): string | null {
  const bucket = draft.services[service];
  if (bucket?.active_profile_id) {
    const activeProfile = bucket.profiles.find(
      (p) => p.id === bucket.active_profile_id && !p.provider_only,
    );
    if (activeProfile) {
      const model =
        service === "search"
          ? null
          : activeProfile.models.find((m) => m.id === bucket.active_model_id) ??
            activeProfile.models[0];
      if (service === "search" || model) {
        const identity = providerIdentity(
          modelProviderRef(service, activeProfile, model),
        );
        if (sources.some((s) => s.id === identity)) return identity;
      }
    }
  }
  for (const row of flattenModels(draft, [service])) {
    const identity = providerIdentity(
      modelProviderRef(row.service, row.profile, row.model),
    );
    if (sources.some((s) => s.id === identity)) return identity;
  }
  return (
    sources.find(
      (s) =>
        providerServiceSupport(s, service, connectionTargets, providers)
          .enabled,
    )?.id ?? null
  );
}

function findActiveProviderId(
  draft: ReturnType<typeof useSettings>["draft"],
  sources: ReturnType<typeof providerRegistry>,
): string | null {
  const llm = draft.services.llm;
  if (llm.active_profile_id) {
    const profile = llm.profiles.find((p) => p.id === llm.active_profile_id);
    if (profile && !profile.provider_only) {
      const model = llm.active_model_id
        ? profile.models.find((m) => m.id === llm.active_model_id)
        : profile.models[0];
      if (!model) return null;
      const identity = providerIdentity(
        modelProviderRef("llm", profile, model),
      );
      if (sources.some((s) => s.id === identity)) return identity;
    }
  }
  return null;
}

export function ProvidersWorkspace() {
  const { t, i18n } = useTranslation();
  const uiLanguage = i18n?.resolvedLanguage ?? i18n?.language ?? "en";
  const {
    catalog,
    draft,
    catalogEditable,
    applying,
    hasUnsavedChanges,
    providers,
    connectionTargets,
    mutateCatalog,
    reloadSettings,
  } = useSettings();

  const stageRegistry = async (edit: RegistryEdit) => {
    mutateCatalog((next) => stageRegistryAction(next, edit));
    return true;
  };

  const sources = providerRegistry(draft);
  // Selection is editable. Only a saved model can be active.
  const activeProviderId = findActiveProviderId(catalog, sources);
  const editorRef = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [vendor, setVendor] = useState("");
  const [query, setQuery] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [showAddModel, setShowAddModel] = useState(false);
  const [showBulkImport, setShowBulkImport] = useState(false);
  const [newModelService, setNewModelService] = useState<ServiceName>("llm");
  const [newModelId, setNewModelId] = useState("");
  const [testingModelKey, setTestingModelKey] = useState<string | null>(null);
  const [lastProbe, setLastProbe] = useState<{
    owner: CatalogConnection | CatalogProfile;
    result: Discovery;
  } | null>(null);
  const [showHardware, setShowHardware] = useState(false);
  const [parentSetupOpen, setParentSetupOpen] = useState(false);
  const [parentSetupTab, setParentSetupTab] = useState<
    "shortcode" | "family_proxy"
  >("shortcode");
  const [setupHandoffUri, setSetupHandoffUri] = useState("");
  const apiKeyInputId = useId();

  useEffect(() => {
    if (typeof window === "undefined") return;
    const bridge = (
      window as unknown as { deeptutorDesktop?: DeepTutorSetupHandoffBridge }
    ).deeptutorDesktop;
    if (!bridge) return;

    let active = true;
    const openWithUri = (uri: string | null | undefined) => {
      if (!active || !uri || !uri.startsWith("lucern://setup")) return;
      setSetupHandoffUri(uri);
      setParentSetupTab("shortcode");
      setParentSetupOpen(true);
    };

    void bridge
      .consumePendingSetupLink?.()
      .then(openWithUri)
      .catch(() => {});
    const unsubscribe = bridge.onSetupHandoff?.((uri) => {
      openWithUri(uri);
    });

    return () => {
      active = false;
      if (typeof unsubscribe === "function") unsubscribe();
    };
  }, []);

  const revealDetail = () => {
    if (window.matchMedia("(max-width: 1279px)").matches)
      requestAnimationFrame(() =>
        scrollToSettingsElement(editorRef.current),
      );
  };

  useEffect(() => {
    if (adding)
      requestAnimationFrame(() => scrollToSettingsElement(editorRef.current));
    else if (selected) revealDetail();
  }, [adding, selected]);

  const syncQuery = (updates: Record<string, string | null>) => {
    const params = new URLSearchParams(window.location.search);
    for (const [key, value] of Object.entries(updates)) {
      if (value) params.set(key, value);
      else params.delete(key);
    }
    const nextQuery = params.toString();
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${nextQuery ? `?${nextQuery}` : ""}`,
    );
  };

  const searchParams =
    typeof window !== "undefined"
      ? new URLSearchParams(window.location.search)
      : null;
  const urlProviderParam = searchParams?.get("provider") ?? null;
  const rawServiceParam = searchParams?.get("service") ?? null;
  const urlServiceParam = isServiceName(rawServiceParam) ? rawServiceParam : null;

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.get("add") === "1") setAdding(true);
    const id = params.get("provider");
    if (id && sources.some((p) => p.id === id)) {
      setSelected((current) => current || id);
    }
    const svc = params.get("service");
    if (isServiceName(svc)) {
      setNewModelService(svc);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sources.length, urlProviderParam, urlServiceParam]);

  const serviceProviderId = urlServiceParam
    ? findProviderIdForService(
        draft,
        sources,
        urlServiceParam,
        connectionTargets,
        providers,
      )
    : null;

  const effectiveSelected =
    (selected && sources.some((p) => p.id === selected) ? selected : null) ||
    (urlProviderParam && sources.some((p) => p.id === urlProviderParam)
      ? urlProviderParam
      : null) ||
    serviceProviderId ||
    activeProviderId ||
    sources[0]?.id ||
    null;

  const options = [
    ...new Map(
      REGISTRY_SERVICES.flatMap((service) =>
        (providers[service] ?? [])
          .filter((p) => p.value !== "none" && p.status !== "deprecated")
          .map((option) => [option.value, { ...option, service }] as const),
      ).reverse(),
    ).values(),
  ]
    .map((option) => ({
      ...option,
      services: PROVIDER_SERVICES.filter(
        (service) =>
          providers[service]?.some(
            (p) => p.value === option.value && p.status !== "deprecated",
          ) ||
          Boolean(
            connectionTargets.find((target) => target.provider === option.value)
              ?.services[service],
          ),
      ),
    }))
    .sort((a, b) => a.label.localeCompare(b.label));

  const addableOptions = options.filter((p) => p.status !== "legacy");
  const optionLabel = (provider: string) =>
    formatProviderLabel(
      provider,
      options.find((p) => p.value === provider)?.label ?? provider,
      uiLanguage,
    );

  const source = sources.find((p) => p.id === effectiveSelected);
  const option = options.find((p) => p.value === source?.provider);
  const managed = source?.provider === "openai_codex";
  const retired = Boolean(
    source &&
      [
        "openai_codex",
        "github_copilot",
        "claude_code",
        "codebuddy",
        "kilo_free",
      ].includes(source.provider),
  );
  const connection = source?.source;
  const hasLanguageModels =
    source &&
    flattenModels(draft, ["llm", "task"]).some(
      (row) =>
        providerIdentity(modelProviderRef(row.service, row.profile, row.model)) ===
        source.id,
    );
  const apiFormat =
    connection?.api_format ||
    (option?.default_api_format as CatalogConnection["api_format"]) ||
    "auto";
  const defaultBaseUrl =
    option?.base_urls?.[apiFormat] || option?.base_url || "";

  const change = (field: string, value: unknown) => {
    if (source)
      mutateCatalog((next) => {
        updateProvider(next, source.ref, field, value);
        if (field === "name" && managed)
          updateProvider(next, source.ref, "user_name", value);
      });
  };

  const create = (custom?: CustomProviderInput, vendorId = vendor) => {
    const selectedOption = addableOptions.find((o) => o.value === vendorId);
    if (!selectedOption) return;
    const id = `conn-${randomUuid()}`;
    const entry: CatalogConnection = {
      id,
      name: custom?.name || selectedOption.label,
      provider: selectedOption.value,
      source_service: selectedOption.service,
      api_key: "",
      base_url: custom?.base_url || "",
      api_version: "",
      ...(custom
        ? { service_overrides: { llm: { enabled: true, binding: "custom" } } }
        : {}),
      api_format: custom
        ? "auto"
        : (selectedOption.default_api_format as CatalogConnection["api_format"]) ||
          "auto",
    };
    mutateCatalog((next) => {
      (next.connections ??= []).push(entry);
    });
    setSelected(`connection:${id}`);
    setAdding(false);
    setShowKey(false);
    setShowAddModel(false);
    setShowBulkImport(false);
    setTestingModelKey(null);
    syncQuery({ add: null, provider: `connection:${id}` });
  };

  if (!catalogEditable)
    return (
      <p className="text-sm text-[var(--muted-foreground)]">
        {t("Only administrators can manage shared provider connections.")}
      </p>
    );

  const savedProviders = new Map(providerRegistry(catalog).map((p) => [p.id, p]));
  const original = source && savedProviders.get(source.id);
  const saved = Boolean(original);
  // A probe is a preview unless its connection details are new or edited.
  // Other unsaved settings must not turn a timestamp into a catalog edit.
  const previewOnly = Boolean(
    original && source &&
      JSON.stringify(providerProbeInput(source, defaultBaseUrl)) ===
        JSON.stringify(providerProbeInput(original, defaultBaseUrl)),
  );
  const discovery =
    previewOnly && lastProbe && lastProbe.owner === original?.source
      ? lastProbe.result
      : connection?.discovery;
  const filtered = sources.filter((p) =>
    `${formatConfiguredProviderName(p.provider, p.name, uiLanguage)} ${optionLabel(p.provider)} ${p.provider}`
      .toLowerCase()
      .includes(query.toLowerCase()),
  );
  const hints = source
    ? PROVIDER_SERVICES.filter(
        (service) =>
          providerServiceSupport(source, service, connectionTargets, providers)
            .enabled,
      ).map((service) =>
        ["tts", "stt"].includes(service)
          ? "voice"
          : ["imagegen", "videogen"].includes(service)
            ? "generation"
            : service,
      )
    : [];

  const supportedModelServices: ServiceName[] = source
    ? PROVIDER_SERVICES.filter(
        (service) =>
          providerServiceSupport(source, service, connectionTargets, providers)
            .enabled,
      )
    : ["llm"];
  const selectableModelServices: ServiceName[] = supportedModelServices.length
    ? supportedModelServices
    : ["llm"];
  const activeAddService = selectableModelServices.includes(newModelService)
    ? newModelService
    : selectableModelServices[0];

  const providerModels = source
    ? flattenModels(draft, [...REGISTRY_SERVICES]).filter(
        (row) =>
          providerIdentity(
            modelProviderRef(row.service, row.profile, row.model),
          ) === source.id,
      )
    : [];

  const existingModelsForService = providerModels
    .filter((row) => row.service === activeAddService)
    .map((row) => row.model?.model || "")
    .filter(Boolean);

  const addModelsToProvider = (targetService: ServiceName, values: string[]) => {
    if (!source) return;
    const existing = new Set(
      flattenModels(draft, [targetService])
        .filter(
          (row) =>
            providerIdentity(
              modelProviderRef(row.service, row.profile, row.model),
            ) === source.id,
        )
        .map((row) => row.model?.model),
    );
    const cleaned = [...new Set(values.map((v) => v.trim()).filter(Boolean))].filter(
      (id) => !existing.has(id),
    );
    if (targetService !== "search" && !cleaned.length) return;
    const entries = (targetService === "search" ? [""] : cleaned).map(
      (value) => ({
        value,
        profileId: `${targetService}-profile-${randomUuid()}`,
        modelId: `${targetService}-model-${randomUuid()}`,
      }),
    );
    const ref = providerAdapter(
      source,
      targetService,
      connectionTargets,
      providers,
    );
    const targetOption = providers[targetService]?.find(
      (p) => p.value === ref.binding,
    );
    mutateCatalog((next) => {
      for (const { value, profileId, modelId } of entries) {
        const profile: CatalogProfile = {
          id: profileId,
          name: source.name,
          binding: ref.binding,
          provider: targetService === "search" ? ref.binding : undefined,
          provider_ref: ref,
          api_key: "",
          base_url: "",
          api_version: "",
          models:
            targetService === "search"
              ? []
              : [
                  {
                    id: modelId,
                    model: value,
                    name: value,
                    provider_ref: ref,
                    ...(targetService === "tts"
                      ? {
                          voice: "",
                          response_format:
                            voiceModelOptions(
                              targetOption?.voice_options,
                              value,
                            )?.formats[0] || "mp3",
                        }
                      : {}),
                  },
                ],
        };
        if (targetService === "search") profile.display_name = source.name;
        next.services[targetService].profiles.push(profile);
      }
    });
  };

  if (adding)
    return (
      <div ref={editorRef} className="min-w-0 scroll-mt-4">
        <AddProviderPanel
          options={addableOptions}
          vendor={vendor}
          onVendor={setVendor}
          onCreate={create}
          onCancel={() => {
            setAdding(false);
            syncQuery({ add: null });
          }}
        />
      </div>
    );

  return (
    <div className="space-y-5">
      <WorkspaceSplit
        rail={
          <WorkspaceRail
            action={
              <button
                type="button"
                onClick={() => {
                  setAdding(true);
                  syncQuery({ add: "1", provider: effectiveSelected });
                }}
                className={`${registryButton} w-full py-2`}
              >
                <Plus size={14} aria-hidden="true" />
                {t("Add provider")}
              </button>
            }
            search={{
              label: t("Find provider"),
              value: query,
              onChange: setQuery,
              placeholder: t("Search by name"),
            }}
            empty={
              filtered.length
                ? undefined
                : sources.length
                  ? t("No providers match your search.")
                  : t("Add your first provider to start configuring models.")
            }
          >
            {filtered.map((p) => {
              const editing = !adding && p.id === effectiveSelected;
              const isPrimaryActive = p.id === activeProviderId;
              return (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={editing}
                  onClick={() => {
                    setSelected(p.id);
                    setAdding(false);
                    setShowKey(false);
                    setShowAddModel(false);
                    setShowBulkImport(false);
                    setTestingModelKey(null);
                    syncQuery({ add: null, provider: p.id });
                  }}
                  className={workspaceCardClass(editing)}
                >
                  <span className="flex items-center gap-2">
                    <ProviderIcon provider={p.provider} size={16} />
                    <span className="min-w-0 flex-1 truncate text-[14px] font-medium">
                      {formatConfiguredProviderName(
                        p.provider,
                        p.name,
                        uiLanguage,
                      )}
                    </span>
                    {isPrimaryActive && (
                      <span className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--foreground)]">
                        {t("Active")}
                      </span>
                    )}
                  </span>
                  <span className="mt-1 block pl-[24px] text-[12px] text-[var(--muted-foreground)]">
                    {t("{{count}} configured models", {
                      count: providerUsage(draft, p),
                    })}
                    {!savedProviders.has(p.id) && ` · ${t("Not saved")}`}
                  </span>
                  <span className="mt-2 flex flex-wrap gap-1 pl-6">
                    {PROVIDER_SERVICES.filter(
                      (service) =>
                        providerServiceSupport(
                          p,
                          service,
                          connectionTargets,
                          providers,
                        ).enabled,
                    ).map((service) => (
                      <span
                        key={service}
                        className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-[12px] text-[var(--muted-foreground)]"
                      >
                        {t(SERVICE_TITLES[service])}
                      </span>
                    ))}
                  </span>
                </button>
              );
            })}
          </WorkspaceRail>
        }
        detail={
          <div ref={editorRef} className="min-w-0 space-y-5 scroll-mt-4">
            {source && connection ? (
              <section
                aria-label={t("Provider settings")}
                className="min-w-0 overflow-hidden rounded-2xl border border-[color-mix(in_srgb,var(--primary)_35%,var(--border))]"
              >
                <header className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border)] bg-[color-mix(in_srgb,var(--primary)_4%,var(--background))] px-4 py-5 sm:px-6">
                  <div className="min-w-[180px] flex-1">
                    <p className="mb-1 text-[12px] font-medium text-[var(--primary)]">
                      {t("Configuring provider")}
                    </p>
                    <EditableRegistryName
                      key={source.id}
                      name={connection.name}
                      label={t("Rename provider")}
                      onChange={(name) => change("name", name)}
                    />
                    <p className="mt-1 text-[13px] text-[var(--muted-foreground)]">
                      {optionLabel(source.provider)}
                      {!saved && ` · ${t("Not saved")}`}
                    </p>
                  </div>
                  <Tooltip
                    label={
                      providerUsage(draft, source)
                        ? t(
                            "Change or remove the models using this provider first.",
                          )
                        : t("Remove provider")
                    }
                    side="top"
                  >
                    <button
                      type="button"
                      disabled={applying || providerUsage(draft, source) > 0}
                      aria-label={t("Remove provider")}
                      onClick={async () => {
                        await stageRegistry({
                          kind: "provider",
                          ref: source.ref,
                          delete: true,
                        });
                        setSelected(null);
                        syncQuery({ provider: null });
                      }}
                      className={registryDanger}
                    >
                      <Trash2 size={13} aria-hidden="true" />
                      {t("Remove provider")}
                    </button>
                  </Tooltip>
                </header>

                <div className="space-y-6 p-4 sm:p-6">
                  {!retired && (
                    <>
                      {/* Primary Connection Pane: API Key + Compact Probe */}
                      <div className="space-y-4">
                        {option?.requires_api_key !== false && (
                          <div className="space-y-3">
                            {Array.isArray(connection.api_key) ? (
                              connection.api_key.map(
                                (key: string, index: number) => (
                                  <RegistryField
                                    key={index}
                                    label={t("API key {{number}}", {
                                      number: index + 1,
                                    })}
                                    value={key}
                                    type="password"
                                    onChange={(value) => {
                                      const keys = [...connection.api_key];
                                      keys[index] = value;
                                      change("api_key", keys);
                                    }}
                                  />
                                ),
                              )
                            ) : (
                              <div className="space-y-1.5">
                                <label
                                  htmlFor={apiKeyInputId}
                                  className="block text-[13px] font-medium"
                                >
                                  {t(
                                    source.provider === "volcengine_speech" &&
                                      connection.app_id
                                      ? "Speech access token"
                                      : "API key",
                                  )}
                                </label>
                                <div className="relative">
                                  <input
                                    id={apiKeyInputId}
                                    type={showKey ? "text" : "password"}
                                    value={connection.api_key}
                                    onChange={(event) =>
                                      change("api_key", event.target.value)
                                    }
                                    className={`${inputClass} pr-10 font-mono`}
                                  />
                                  <button
                                    type="button"
                                    aria-label={
                                      showKey
                                        ? t("settings.aiModelCenter.hideApiKey", {
                                            defaultValue: "Hide API key",
                                          })
                                        : t("settings.aiModelCenter.showApiKey", {
                                            defaultValue: "Show API key",
                                          })
                                    }
                                    onClick={() => setShowKey((prev) => !prev)}
                                    className="absolute inset-y-0 right-0 flex w-9 items-center justify-center text-[var(--muted-foreground)] transition-colors duration-150 hover:text-[var(--foreground)]"
                                  >
                                    {showKey ? (
                                      <EyeOff size={15} aria-hidden="true" />
                                    ) : (
                                      <Eye size={15} aria-hidden="true" />
                                    )}
                                  </button>
                                </div>
                              </div>
                            )}
                          </div>
                        )}

                        {source.provider === "volcengine_speech" && (
                          <div className="space-y-2">
                            <RegistryField
                              label={t("Speech App ID (legacy console only)")}
                              value={connection.app_id ?? ""}
                              onChange={(v) => change("app_id", v)}
                            />
                            <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                              {t(
                                "Use the Speech console API key. For the legacy console, enter App ID and put the access token in the key field. Ark keys are separate.",
                              )}
                            </p>
                          </div>
                        )}

                        <RegistryProbe
                          compact
                          input={{
                            ...providerProbeInput(source, defaultBaseUrl),
                            api_format: apiFormat,
                          }}
                          discovery={discovery}
                          automatic={Boolean(
                            connection.api_key ||
                              (!option?.requires_api_key &&
                                (connection.base_url || defaultBaseUrl)),
                          )}
                          hints={hints}
                          showCapabilities={false}
                          onResult={(result) => {
                            if (previewOnly && original) {
                              setLastProbe({ owner: original.source, result });
                            } else if (result.status === "connected" || connection.discovery) {
                              change("discovery", result);
                            }
                          }}
                        />

                        {discovery?.status === "connected" &&
                          catalogEditable && (() => {
                            const supportsLlm = providerServiceSupport(
                              source,
                              "llm",
                              connectionTargets,
                              providers,
                            ).enabled;
                            const needsModel = providerModels.length === 0 && supportsLlm;
                            const discoveredModel =
                              discovery.models?.find(
                                (m) =>
                                  Boolean(m?.id?.trim()) &&
                                  (!m.services?.length || m.services.includes("llm")),
                              )?.id.trim() || "";
                            const recommendedModelId =
                              discoveredModel ||
                              defaultModelFor(source, "llm", connectionTargets, providers);
                            const canEnableRecommended = needsModel && Boolean(recommendedModelId);
                            if (!canEnableRecommended && (previewOnly || !hasUnsavedChanges)) return null;
                            const focusApplyToolbar = () => {
                              const btn = document.querySelector<HTMLButtonElement>(
                                '[data-tour="tour-actions"] button[data-liquid-control="primary"]',
                              );
                              btn?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
                              btn?.focus();
                            };
                            const handleQuickStageModel = () => {
                              if (canEnableRecommended) {
                                const ref = providerAdapter(
                                  source,
                                  "llm",
                                  connectionTargets,
                                  providers,
                                );
                                const profileId = `llm-profile-${randomUuid()}`;
                                const modelId = `llm-model-${randomUuid()}`;
                                mutateCatalog((next) => {
                                  next.services.llm.profiles.push({
                                    id: profileId,
                                    name: source.name,
                                    binding: ref.binding,
                                    provider_ref: ref,
                                    api_key: "",
                                    base_url: "",
                                    api_version: "",
                                    models: [
                                      {
                                        id: modelId,
                                        model: recommendedModelId,
                                        name: recommendedModelId,
                                        provider_ref: ref,
                                      },
                                    ],
                                  });
                                  next.services.llm.active_profile_id = profileId;
                                  next.services.llm.active_model_id = modelId;
                                });
                                requestAnimationFrame(focusApplyToolbar);
                                return;
                              }
                              focusApplyToolbar();
                            };
                            return (
                              <div
                                data-testid="provider-connected-quick-save"
                                className="flex flex-wrap items-center justify-between gap-2.5 rounded-xl border border-primary/30 bg-accent/60 px-3.5 py-2.5 text-xs"
                              >
                                <span className="text-[var(--foreground)]">
                                  {canEnableRecommended
                                    ? t("settings.aiModelCenter.connectedEnableHint", {
                                        model: recommendedModelId,
                                        defaultValue:
                                          "Connected — enable {{model}} and click Apply below to start chatting.",
                                      })
                                    : t("settings.aiModelCenter.connectedSaveHint", {
                                        defaultValue:
                                          "Connected — click Apply changes below (Ctrl+S) so this connection takes effect.",
                                      })}
                                </span>
                                <button
                                  type="button"
                                  data-testid="provider-connected-quick-save-btn"
                                  disabled={applying}
                                  onClick={handleQuickStageModel}
                                  className={registryPrimary}
                                >
                                  <Check size={13} aria-hidden="true" />
                                  <span>
                                    {canEnableRecommended
                                      ? t("settings.aiModelCenter.enableModelBtn", {
                                          defaultValue: "Enable recommended model",
                                        })
                                      : t("settings.aiModelCenter.jumpToApplyBtn", {
                                          defaultValue: "Apply changes below",
                                        })}
                                  </span>
                                </button>
                              </div>
                            );
                          })()}

                        <details
                          data-testid="provider-advanced-connection"
                          className={`group p-3.5 ${subPanelClass}`}
                        >
                          <summary className="flex cursor-pointer list-none items-center justify-between gap-2 rounded text-[13px] font-medium text-[var(--foreground)] select-none">
                            <span>
                              {t("settings.aiModelCenter.relayAdvanced", {
                                defaultValue:
                                  "API URL, Protocol, Proxy & Advanced Settings",
                              })}
                            </span>
                            <ChevronDown
                              size={14}
                              aria-hidden="true"
                              className="shrink-0 text-[var(--muted-foreground)] transition-transform duration-150 group-open:rotate-180"
                            />
                          </summary>
                          <div className="mt-4 space-y-5">
                            <div className="space-y-2">
                              <RegistryField
                                label={t("Provider URL")}
                                value={connection.base_url}
                                onChange={(v) => change("base_url", v)}
                                placeholder={
                                  defaultBaseUrl || "https://api.example.com/v1"
                                }
                              />
                              <p className="text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                                {t(
                                  "Leave blank to use the provider default. Enter a custom URL for a gateway or private deployment.",
                                )}
                              </p>
                            </div>

                            {providerServiceSupport(
                              source,
                              "llm",
                              connectionTargets,
                              providers,
                            ).enabled &&
                              option?.api_formats?.length !== 0 && (
                                <ProviderProtocol
                                  value={apiFormat}
                                  formats={option?.api_formats}
                                  onChange={(value: string) =>
                                    change("api_format", value)
                                  }
                                />
                              )}

                            {(hasLanguageModels ||
                              connection.llm_network ||
                              providerServiceSupport(
                                source,
                                "llm",
                                connectionTargets,
                                providers,
                              ).enabled) &&
                              ![
                                "github_copilot",
                                "claude_code",
                                "codebuddy",
                                "openai_codex",
                              ].includes(source.provider) && (
                                <ModelNetworkEditor
                                  key={`network:${source.id}`}
                                  value={connection.llm_network}
                                  onChange={(value) =>
                                    change("llm_network", value)
                                  }
                                />
                              )}

                            <ProviderServices
                              key={source.id}
                              source={source}
                              onChange={(value) =>
                                change("service_overrides", value)
                              }
                            />

                            <div className="grid gap-4 sm:grid-cols-2">
                              {source.provider !== "volcengine_speech" && (
                                <RegistryField
                                  label={t("API version")}
                                  value={connection.api_version || ""}
                                  onChange={(v) => change("api_version", v)}
                                />
                              )}
                              <div className="sm:col-span-2">
                                <RegistryField
                                  label={t("Extra headers (JSON)")}
                                  value={stringifyExtraHeaders(
                                    connection.extra_headers,
                                  )}
                                  onChange={(v) => change("extra_headers", v)}
                                />
                              </div>
                              {source.service === "search" && (
                                <RegistryField
                                  label={t("Proxy")}
                                  value={connection.proxy || ""}
                                  onChange={(v) => change("proxy", v)}
                                />
                              )}
                            </div>
                          </div>
                        </details>
                      </div>
                    </>
                  )}

                  {/* Bottom Pane: Unified Models & Service Defaults */}
                  <div
                    data-testid="provider-models-panel"
                    className="space-y-4 border-t border-[var(--border)] pt-5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h4 className="text-[14px] font-semibold text-[var(--foreground)]">
                          {t("settings.aiModelCenter.providerModelsTitle", {
                            defaultValue: "Models & default services",
                          })}
                        </h4>
                        <p className="text-[12px] text-[var(--muted-foreground)]">
                          {t("{{count}} configured models", {
                            count: providerModels.length,
                          })}
                        </p>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setShowBulkImport((prev) => !prev);
                            setShowAddModel(false);
                          }}
                          className={registryButton}
                        >
                          <ListChecks size={14} aria-hidden="true" />
                          {t("Get model list")}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            const nextState = !showAddModel;
                            setShowAddModel(nextState);
                            setShowBulkImport(false);
                            if (nextState && !newModelId.trim()) {
                              setNewModelId(
                                defaultModelFor(
                                  source,
                                  activeAddService,
                                  connectionTargets,
                                  providers,
                                ),
                              );
                            }
                          }}
                          className={registryPrimary}
                        >
                          <Plus size={14} aria-hidden="true" />
                          {t("Add model")}
                        </button>
                      </div>
                    </div>

                    {showBulkImport && (
                      <div className={`p-4 ${subPanelClass}`}>
                        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                          <label
                            htmlFor={`${apiKeyInputId}-import-service`}
                            className="text-[13px] font-medium text-[var(--foreground)]"
                          >
                            {t("settings.aiModelCenter.serviceType", {
                              defaultValue: "Service type",
                            })}
                          </label>
                          <select
                            id={`${apiKeyInputId}-import-service`}
                            className={`${selectClass} w-auto min-w-44`}
                            value={activeAddService}
                            onChange={(e) =>
                              setNewModelService(e.target.value as ServiceName)
                            }
                          >
                            {selectableModelServices.map((svc) => (
                              <option
                                key={svc}
                                value={svc}
                                className={selectOptionClass}
                              >
                                {t(SERVICE_TITLES[svc])}
                              </option>
                            ))}
                          </select>
                        </div>
                        <BulkModelImport
                          source={source}
                          service={activeAddService}
                          existingModels={existingModelsForService}
                          onImport={(models) => {
                            addModelsToProvider(activeAddService, models);
                            setShowBulkImport(false);
                          }}
                        />
                      </div>
                    )}

                    {showAddModel && (
                      <div className={`space-y-3 p-4 ${subPanelClass}`}>
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div className="space-y-1">
                            <label
                              htmlFor={`${apiKeyInputId}-add-service`}
                              className="block text-[13px] font-medium"
                            >
                              {t("settings.aiModelCenter.serviceType", {
                                defaultValue: "Service type",
                              })}
                            </label>
                            <select
                              id={`${apiKeyInputId}-add-service`}
                              className={selectClass}
                              value={activeAddService}
                              onChange={(e) => {
                                const svc = e.target.value as ServiceName;
                                setNewModelService(svc);
                                setNewModelId(
                                  defaultModelFor(
                                    source,
                                    svc,
                                    connectionTargets,
                                    providers,
                                  ),
                                );
                              }}
                            >
                              {selectableModelServices.map((svc) => (
                                <option
                                  key={svc}
                                  value={svc}
                                  className={selectOptionClass}
                                >
                                  {t(SERVICE_TITLES[svc])}
                                </option>
                              ))}
                            </select>
                          </div>
                          {activeAddService !== "search" && (
                            <RegistryField
                              label={t("Model ID")}
                              value={newModelId}
                              onChange={setNewModelId}
                              placeholder={t("settings.aiModelCenter.modelIdPlaceholder", {
                                defaultValue: "gpt-4o-mini / deepseek-chat",
                              })}
                            />
                          )}
                        </div>
                        <div className="flex flex-wrap items-center justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setShowAddModel(false)}
                            className={registryButton}
                          >
                            {t("Cancel")}
                          </button>
                          <button
                            type="button"
                            disabled={
                              activeAddService !== "search" && !newModelId.trim()
                            }
                            onClick={() => {
                              addModelsToProvider(activeAddService, [
                                newModelId,
                              ]);
                              setNewModelId("");
                              setShowAddModel(false);
                            }}
                            className={registryPrimary}
                          >
                            {t("Continue")}
                          </button>
                        </div>
                      </div>
                    )}

                    {providerModels.length === 0 ? (
                      <p className="rounded-xl border border-dashed border-[var(--border)] px-4 py-5 text-center text-[13px] text-[var(--muted-foreground)]">
                        {t("settings.aiModelCenter.noProviderModels", {
                          defaultValue:
                            "No models configured under this provider yet. Fetch the model list or add one manually.",
                        })}
                      </p>
                    ) : (
                      <ul className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] bg-[var(--background)]">
                        {providerModels.map((row) => {
                          const svcBucket = draft.services[row.service];
                          const isDefault =
                            svcBucket.active_profile_id === row.profile.id &&
                            (!row.model ||
                              svcBucket.active_model_id === row.model.id);
                          const displayName =
                            row.model?.name ||
                            row.profile.display_name ||
                            row.profile.name;
                          const isTesting = testingModelKey === row.key;
                          return (
                            <li key={row.key} className="p-3 sm:px-4">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="min-w-0 flex-1 space-y-0.5">
                                  <div className="flex flex-wrap items-center gap-2">
                                    <span className="truncate text-[13px] font-medium text-[var(--foreground)]">
                                      {displayName}
                                    </span>
                                    <span className="rounded bg-[var(--muted)] px-1.5 py-0.5 text-[12px] text-[var(--muted-foreground)]">
                                      {t(SERVICE_TITLES[row.service])}
                                    </span>
                                    {isDefault && (
                                      <span className="inline-flex items-center gap-1 rounded bg-[color-mix(in_srgb,var(--primary)_12%,transparent)] px-1.5 py-0.5 text-[12px] font-medium text-[var(--primary)]">
                                        <Check size={12} aria-hidden="true" />
                                        {t("Default")}
                                      </span>
                                    )}
                                  </div>
                                  {row.model?.model && (
                                    <p className="truncate font-mono text-[12px] text-[var(--muted-foreground)]">
                                      {row.model.model}
                                    </p>
                                  )}
                                </div>
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <button
                                    type="button"
                                    disabled={isDefault}
                                    onClick={() =>
                                      void stageRegistry({
                                        kind: "default",
                                        service: row.service,
                                        profile_id: row.profile.id,
                                        model_id: row.model?.id,
                                      })
                                    }
                                    className={registryButton}
                                  >
                                    {isDefault
                                      ? t("Default")
                                      : t("Set as default")}
                                  </button>
                                  <button
                                    type="button"
                                    aria-expanded={isTesting}
                                    onClick={() =>
                                      setTestingModelKey(
                                        isTesting ? null : row.key,
                                      )
                                    }
                                    className={registryButton}
                                  >
                                    <FlaskConical
                                      size={13}
                                      aria-hidden="true"
                                    />
                                    {t("Test")}
                                  </button>
                                  <button
                                    type="button"
                                    aria-label={t("Remove")}
                                    onClick={() => {
                                      if (isTesting) setTestingModelKey(null);
                                      void stageRegistry({
                                        kind: "model",
                                        service: row.service,
                                        profile_id: row.profile.id,
                                        model_id: row.model?.id,
                                        delete: true,
                                      });
                                    }}
                                    className={registryDanger}
                                  >
                                    <Trash2 size={13} aria-hidden="true" />
                                  </button>
                                </div>
                              </div>
                              {isTesting && (
                                <div className="mt-3">
                                  <ModelTestPanel
                                    service={row.service}
                                    profile={row.profile}
                                    model={row.model}
                                  />
                                </div>
                              )}
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                </div>
              </section>
            ) : sources.length === 0 ? (
              <section
                data-testid="providers-empty-quickstart"
                aria-label={t("settings.providers.quickStartTitle", {
                  defaultValue: "选择模型服务商",
                })}
                className="min-w-0 rounded-2xl border border-[var(--border)] bg-[var(--card)] p-5 sm:p-6"
              >
                <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h2 className="text-[15px] font-semibold text-[var(--foreground)]">
                      {t("settings.providers.quickStartTitle", {
                        defaultValue: "选择模型服务商",
                      })}
                    </h2>
                    <p className="mt-1 text-[13px] leading-relaxed text-[var(--muted-foreground)]">
                      {t("settings.providers.quickStartHint", {
                        defaultValue:
                          "选择服务商，填写 API Key 或本机地址，再测试连接。",
                      })}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setAdding(true);
                      syncQuery({ add: "1", provider: effectiveSelected });
                    }}
                    className={registryButton}
                  >
                    <Plus size={14} aria-hidden="true" />
                    {t("Other provider", { defaultValue: "自定义 / 其他" })}
                  </button>
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {EMPTY_QUICKSTART_PROVIDERS.map((preset) => {
                    const isZh = uiLanguage.toLowerCase().startsWith("zh");
                    const matched = addableOptions.find((o) =>
                      (preset.aliases as readonly string[]).includes(o.value),
                    );
                    if (!matched) return null;
                    return (
                      <button
                        key={preset.id}
                        type="button"
                        data-testid={`providers-quickstart-${preset.id}`}
                        onClick={() => create(undefined, matched.value)}
                        className="group flex min-h-[60px] items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--background)] px-3.5 py-3 text-left transition-colors hover:border-[var(--primary)] hover:bg-[var(--accent)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
                      >
                        <ProviderIcon provider={matched.value} size={20} />
                        <span className="min-w-0 flex-1">
                          <span className="block truncate text-[13.5px] font-medium text-[var(--foreground)]">
                            {isZh ? preset.zhName : preset.enName}
                          </span>
                          <span className="mt-0.5 block truncate text-xs text-[var(--muted-foreground)]">
                            {isZh ? preset.zhHint : preset.enHint}
                          </span>
                        </span>
                        <ArrowRight
                          size={14}
                          aria-hidden="true"
                          className="shrink-0 text-[var(--muted-foreground)] transition-transform group-hover:translate-x-0.5 group-hover:text-[var(--primary)]"
                        />
                      </button>
                    );
                  })}
                </div>
              </section>
            ) : (
              <WorkspaceDetailEmpty
                icon={<Cable size={17} />}
                title={t("Nothing selected")}
                hint={t(
                  "Select a provider to edit its API key, test connection, and configure models.",
                )}
              />
            )}

            <details
              data-testid="provider-local-hardware-drawer"
              onToggle={(e) => setShowHardware(e.currentTarget.open)}
              className={`group p-4 ${subPanelClass}`}
            >
              <summary className="flex cursor-pointer list-none items-center justify-between gap-2 text-[13px] font-medium text-[var(--foreground)] select-none">
                <span className="inline-flex items-center gap-2">
                  <Cpu size={14} aria-hidden="true" />
                  {t("settings.aiModelCenter.localHardwareSummary", {
                    defaultValue:
                      "Local hardware & local model recommendations",
                  })}
                </span>
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  className="shrink-0 text-[var(--muted-foreground)] transition-transform duration-150 group-open:rotate-180"
                />
              </summary>
              {showHardware && (
                <div className="mt-4">
                  <HardwareRecommendationPanel />
                </div>
              )}
            </details>

            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[var(--border)] bg-[var(--card)] px-4 py-3 text-[13px]">
              <span className="text-[var(--muted-foreground)]">
                {t("settings.aiModelCenter.voiceModalityHint", {
                  defaultValue:
                    "Speech synthesis, transcription, image/video generation, and web search settings remain available on dedicated pages.",
                })}
              </span>
              <div className="flex flex-wrap items-center gap-3">
                <Link
                  href="/settings/voice"
                  className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
                >
                  {t("Voice")}
                  <ArrowRight size={13} aria-hidden="true" />
                </Link>
                <Link
                  href="/settings/multimodal"
                  className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
                >
                  {t("Multimodal generation")}
                  <ArrowRight size={13} aria-hidden="true" />
                </Link>
                <Link
                  href="/settings/search"
                  className="inline-flex items-center gap-1 font-medium text-[var(--primary)] hover:underline"
                >
                  {t("Search")}
                  <ArrowRight size={13} aria-hidden="true" />
                </Link>
              </div>
            </div>
          </div>
        }
      />
      <FreeTierHubPanel
        onProviderConfigured={() => {
          void reloadSettings?.();
        }}
        onOpenParentSetup={() => {
          setSetupHandoffUri("");
          setParentSetupTab("shortcode");
          setParentSetupOpen(true);
        }}
        onSelectPreset={(item) => {
          const existing = sources.find(
            (s) => s.provider === item.binding || s.provider === item.id,
          );
          if (existing) {
            setSelected(existing.id);
            setAdding(false);
            syncQuery({ add: null, provider: existing.id });
            return;
          }
          const matchedVendor =
            addableOptions.find(
              (o) => o.value === item.binding || o.value === item.id,
            )?.value ?? "";
          if (matchedVendor) setVendor(matchedVendor);
          setAdding(true);
          syncQuery({ add: "1", provider: effectiveSelected });
        }}
      />
      {parentSetupOpen && (
        <ParentSetupModal
          open={parentSetupOpen}
          onClose={() => {
            setParentSetupOpen(false);
            setSetupHandoffUri("");
          }}
          initialTab={parentSetupTab}
          initialSetupUri={setupHandoffUri}
          onApplied={() => {
            setParentSetupOpen(false);
            setSetupHandoffUri("");
            void reloadSettings?.();
          }}
        />
      )}
    </div>
  );
}

"use client";

import dynamic from "next/dynamic";
import { Skeleton } from "@/shared/ui/Skeleton";
import Link from "next/link";
import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";
import { useSettings } from "@/features/settings/store/SettingsStore";
import { useSettingsAccess } from "@/features/settings/navigation/SettingsAccessProvider";
import {
  resolveSettingsKey,
  settingsAnchorHref,
} from "@/features/settings/navigation/settings-nav";
import {
  settingsPageFamily,
  visibleSettingsPages,
} from "@/features/settings/navigation/settings-pages";

const loading = () => (
  <div role="status" aria-busy="true" data-testid="settings-page-skeleton" className="min-h-48 space-y-5 py-2">
    <Skeleton className="h-7 w-44" />
    <Skeleton className="h-4 w-2/3" />
    {[1, 2, 3].map((key) => (
      <div key={key} className="flex items-center gap-6 border-t py-4">
        <div className="flex-1 space-y-2">
          <Skeleton className="h-4 w-36" />
          <Skeleton className="h-3 w-3/4" />
        </div>
        <Skeleton className="h-8 w-20" />
      </div>
    ))}
  </div>
);

const SECTION_LOADERS: Record<string, () => Promise<unknown>> = {
  general: () => import("./SettingsOverview"),
  llm: () => import("@/features/settings/sections/models/LlmSettingsSection"),
  routing: () => import("@/features/settings/sections/RoutingSettingsSection"),
  sync: () => import("@/features/settings/sections/SyncSettingsSection"),
  labs: () => import("@/features/settings/sections/LabsSettingsSection"),
  usage: () => import("@/features/settings/sections/UsageSettingsSection"),
  "data-migration": () =>
    import("@/features/settings/sections/DataMigrationSettingsSection"),
  status: () => import("./SettingsRuntimePage"),
  appearance: () =>
    import("@/features/settings/sections/AppearanceSettingsSection"),
  network: () => import("@/features/settings/sections/NetworkSettingsSection"),
  workspace: () =>
    import("@/features/settings/sections/WorkspaceSettingsSection"),
  knowledge: () =>
    import("@/features/settings/sections/DocumentParsingSettingsSection"),
  memory: () => import("@/features/settings/sections/MemorySettingsSection"),
  about: () => import("@/features/settings/sections/AboutSettingsSection"),
  "learner-profile": () =>
    import("@/features/settings/sections/LearnerProfileSettingsSection"),
  guardian: () =>
    import("@/features/settings/sections/GuardianSettingsSection"),
  search: () =>
    import("@/features/settings/sections/models/SearchSettingsSection"),
  "video-learning": () =>
    import("@/features/settings/sections/VideoLearningSettingsSection"),
  tools: () => import("@/features/settings/sections/ToolsSettingsSection"),
  capabilities: () =>
    import("@/features/settings/sections/CapabilitiesSettingsSection"),
  starters: () =>
    import("@/features/settings/sections/StartersSettingsSection"),
  progress: () =>
    import("@/features/settings/sections/LearningProgressSettingsSection"),
  attachments: () =>
    import("@/features/settings/sections/AttachmentsSettingsSection"),
  archive: () =>
    import("@/features/settings/sections/ArchivedChatsSettingsSection"),
  voice: () =>
    import("@/features/settings/sections/models/VoiceSettingsSection"),
  multimodal: () =>
    import("@/features/settings/sections/models/MultimodalSettingsSection"),
};

const preloadedKeys = new Set<string>();

export function preloadSettingsSection(rawKey: string): void {
  const key = resolveSettingsKey(rawKey);
  const loaderKey = key;
  if (preloadedKeys.has(loaderKey)) return;
  const loader = SECTION_LOADERS[loaderKey];
  if (!loader) return;
  preloadedKeys.add(loaderKey);
  void loader().catch(() => {
    preloadedKeys.delete(loaderKey);
  });
}

const VaultPanel = dynamic(() => import("@/features/settings/sections/VaultPanel"));
const General = dynamic(() => import("./SettingsOverview"), { loading });
const Sync = dynamic(
  () => import("@/features/settings/sections/SyncSettingsSection"),
  { loading },
);
const Labs = dynamic(
  () => import("@/features/settings/sections/LabsSettingsSection"),
  { loading },
);
const Usage = dynamic(
  () => import("@/features/settings/sections/UsageSettingsSection"),
  { loading },
);
const Routing = dynamic(() => import("@/features/settings/sections/RoutingSettingsSection"), { loading });
const DataMigration = dynamic(
  () => import("@/features/settings/sections/DataMigrationSettingsSection"),
  { loading },
);
const Status = dynamic(() => import("./SettingsRuntimePage"), { loading });
const Appearance = dynamic(
  () => import("@/features/settings/sections/AppearanceSettingsSection"),
  { loading },
);
const Network = dynamic(
  () => import("@/features/settings/sections/NetworkSettingsSection"),
  { loading },
);
const Workspace = dynamic(
  () => import("@/features/settings/sections/WorkspaceSettingsSection"),
  { loading },
);
const Knowledge = dynamic(
  () => import("@/features/settings/sections/DocumentParsingSettingsSection"),
  { loading },
);
const Memory = dynamic(
  () => import("@/features/settings/sections/MemorySettingsSection"),
  { loading },
);
const About = dynamic(
  () => import("@/features/settings/sections/AboutSettingsSection"),
  { loading },
);
const Learner = dynamic(
  () => import("@/features/settings/sections/LearnerProfileSettingsSection"),
  { loading },
);
const Guardian = dynamic(
  () => import("@/features/settings/sections/GuardianSettingsSection"),
  { loading },
);
const Llm = dynamic(
  () => import("@/features/settings/sections/models/LlmSettingsSection"),
  { loading },
);
const Search = dynamic(
  () => import("@/features/settings/sections/models/SearchSettingsSection"),
  { loading },
);
const VideoLearning = dynamic(
  () => import("@/features/settings/sections/VideoLearningSettingsSection"),
  { loading },
);
const Tools = dynamic(
  () => import("@/features/settings/sections/ToolsSettingsSection"),
  { loading },
);
const Capabilities = dynamic(
  () => import("@/features/settings/sections/CapabilitiesSettingsSection"),
  { loading },
);
const Starters = dynamic(
  () => import("@/features/settings/sections/StartersSettingsSection"),
  { loading },
);
const Progress = dynamic(
  () => import("@/features/settings/sections/LearningProgressSettingsSection"),
  { loading },
);
const Attachments = dynamic(
  () => import("@/features/settings/sections/AttachmentsSettingsSection"),
  { loading },
);
const Archive = dynamic(
  () => import("@/features/settings/sections/ArchivedChatsSettingsSection"),
  { loading },
);
const Voice = dynamic(
  () => import("@/features/settings/sections/models/VoiceSettingsSection"),
  { loading },
);
const Multimodal = dynamic(
  () => import("@/features/settings/sections/models/MultimodalSettingsSection"),
  { loading },
);

const PAGES: Record<string, React.ComponentType> = {
  sync: Sync,
  labs: Labs,
  "data-migration": DataMigration,
  voice: Voice,
  multimodal: Multimodal,
  archive: Archive,
  general: General,
  status: Status,
  usage: Usage,
  appearance: Appearance,
  network: Network,
  workspace: Workspace,
  knowledge: Knowledge,
  memory: Memory,
  about: About,
  "learner-profile": Learner,
  guardian: Guardian,
  llm: Llm,
  routing: Routing,
  search: Search,
  "video-learning": VideoLearning,
  tools: Tools,
  capabilities: Capabilities,
  starters: Starters,
  progress: Progress,
  attachments: Attachments,
};
export default function SettingsPageContent({ section }: { section: string }) {
  const { t, i18n } = useTranslation();
  const router = useRouter();
  const access = useSettingsAccess();
  const { settingsLoading, saving, applying } = useSettings();
  const key = resolveSettingsKey(section);
  const pages = visibleSettingsPages(access);
  const page = pages.find((item) => item.key === key);
  const family = settingsPageFamily(key).flatMap((member) =>
    pages.filter((item) => item.key === member),
  );
  const zh = i18n.language?.toLowerCase().startsWith("zh");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (key === "llm") {
      const tab = params.get("tab");
      if (tab === "routing" || tab === "usage") {
        params.delete("tab");
        const rest = params.toString();
        router.replace(`/settings/${tab}${rest ? `?${rest}` : ""}`, {
          scroll: false,
        });
        return;
      }
    }
    if (section === "embedding") {
      if (!params.has("service")) params.set("service", "embedding");
      const rest = params.toString();
      router.replace(`/settings/llm${rest ? `?${rest}` : ""}`, {
        scroll: false,
      });
      return;
    }
    const currentHash = window.location.hash;
    if (section === "appearance" || section === "theme") {
      const targetHash = currentHash || "#appearance";
      router.replace(`/settings/general${window.location.search}${targetHash}`, {
        scroll: false,
      });
      return;
    }
    if (key !== section)
      router.replace(`${settingsAnchorHref(key)}${window.location.search}${currentHash}`, {
        scroll: false,
      });
  }, [key, section, router]);

  // Pre-warm core personal & model sections on idle to eliminate skeleton flashes
  useEffect(() => {
    const timer = window.setTimeout(() => {
      for (const warmKey of ["general", "llm"]) {
        preloadSettingsSection(warmKey);
      }
    }, 140);
    return () => window.clearTimeout(timer);
  }, []);

  if (!access.resolved) return loading();
  if (settingsLoading) return loading();
  if (!page)
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold">
          {t("This settings page is unavailable.")}
        </h1>
        <Link href="/settings/general" className="text-sm underline">
          {t("Back to settings")}
        </Link>
      </div>
    );
  const Component = PAGES[key];
  return (
    <fieldset
      disabled={saving || applying}
      aria-busy={saving || applying}
      className="min-w-0"
      data-settings-page={key}
    >
      {!access.hideAdminOnly && <VaultPanel management={key === "data-migration"} />}
      {family.length > 1 && (
        <div className="mb-6">
          <nav
            role="tablist"
            aria-label={t("Related settings")}
            className="inline-flex flex-wrap items-center gap-1 rounded-xl border border-[var(--border)] bg-[var(--muted)] p-1"
          >
            {family.map((item) => {
              const Icon = item.icon;
              const active = item.key === key;
              return (
                <Link
                  key={item.key}
                  role="tab"
                  aria-selected={active}
                  href={settingsAnchorHref(item.key)}
                  scroll={false}
                  data-liquid-control="nav"
                  onMouseEnter={() => preloadSettingsSection(item.key)}
                  onFocus={() => preloadSettingsSection(item.key)}
                  aria-current={active ? "page" : undefined}
                  className={`inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 py-1.5 text-[13px] outline-none transition-colors focus-visible:ring-2 focus-visible:ring-[var(--ring)] ${
                    active
                      ? "bg-[var(--card)] font-medium text-[var(--foreground)]"
                      : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
                  }`}
                >
                  <Icon size={14} className="shrink-0" aria-hidden="true" />
                  <span>{zh ? item.label.zh : t(item.label.en)}</span>
                </Link>
              );
            })}
          </nav>
        </div>
      )}
      {Component && <Component key={key} />}
    </fieldset>
  );
}

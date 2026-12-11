"use client";

import Link from "next/link";
import {
  Activity,
  ArrowRight,
  FlaskConical,
  SlidersHorizontal,
  Wrench,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Toggle } from "@/components/settings/Toggle";
import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
} from "@/components/settings/shared";
import { useStudioSettingsCopy } from "@/hooks/useStudioSettingsCopy";
import {
  setLabsExtensionsEnabled,
  useLabsExtensionsEnabled,
} from "@/lib/study-style";

export default function LabsSettingsSection() {
  const { t } = useTranslation();
  const studioCopy = useStudioSettingsCopy();
  const labsExtensions = useLabsExtensionsEnabled();

  const developerLinks = [
    {
      href: "/settings/tools",
      icon: Wrench,
      title: t("wp08.labs.toolsTitle"),
      desc: t("wp08.labs.toolsDesc"),
    },
    {
      href: "/settings/capabilities",
      icon: SlidersHorizontal,
      title: t("wp08.labs.capabilitiesTitle"),
      desc: t("wp08.labs.capabilitiesDesc"),
    },
    {
      href: "/settings/status",
      icon: Activity,
      title: t("wp08.labs.runtimeStatusTitle"),
      desc: t("wp08.labs.runtimeStatusDesc"),
    },
  ];

  return (
    <section data-testid="settings-labs-page" className="space-y-6">
      <SettingsPageHeader
        title={t("wp08.settings.labsTitle")}
        description={t("wp08.settings.labsDesc")}
      />

      <SettingSection
        title={t("wp08.labs.switchSectionTitle")}
        description={t("wp08.labs.switchSectionDesc")}
      >
        <SettingRow
          title={studioCopy("labs_extensions_title")}
          description={studioCopy("labs_extensions_desc")}
          control={
            <Toggle
              checked={labsExtensions}
              onChange={(next) => setLabsExtensionsEnabled(next)}
              aria-label={studioCopy("labs_extensions_title")}
            />
          }
        />
      </SettingSection>

      <div className="rounded-2xl border border-border/80 bg-card/80 p-5">
        <div className="mb-3 flex items-center gap-2">
          <FlaskConical size={15} className="text-[var(--primary)]" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-[var(--foreground)]">
            {t("wp08.labs.devEntriesTitle")}
          </h3>
          <span className="rounded-full bg-[var(--muted)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted-foreground)]">
            {labsExtensions ? t("wp08.labs.statusOn") : t("wp08.labs.statusOff")}
          </span>
        </div>
        <p className="mb-4 text-xs leading-relaxed text-[var(--muted-foreground)]">
          {t("wp08.labs.devEntriesDesc")}
        </p>
        <div className="grid gap-2.5 sm:grid-cols-2">
          {developerLinks.map((item) => {
            const Icon = item.icon;
            return (
              <Link
                key={item.href}
                href={item.href}
                className="group flex items-center justify-between gap-3 rounded-xl border border-border/75 bg-[var(--background)] px-3.5 py-3 transition-colors hover:border-primary/40 hover:bg-muted/35"
              >
                <div className="flex min-w-0 items-start gap-2.5">
                  <Icon
                    size={15}
                    className="mt-0.5 shrink-0 text-[var(--muted-foreground)] group-hover:text-[var(--primary)]"
                    aria-hidden="true"
                  />
                  <div className="min-w-0">
                    <div className="truncate text-[13px] font-medium text-[var(--foreground)]">
                      {item.title}
                    </div>
                    <p className="mt-0.5 line-clamp-2 text-[11.5px] leading-snug text-[var(--muted-foreground)]">
                      {item.desc}
                    </p>
                  </div>
                </div>
                <ArrowRight
                  size={14}
                  className="shrink-0 text-[var(--muted-foreground)] group-hover:text-[var(--primary)]"
                  aria-hidden="true"
                />
              </Link>
            );
          })}
        </div>
      </div>
    </section>
  );
}

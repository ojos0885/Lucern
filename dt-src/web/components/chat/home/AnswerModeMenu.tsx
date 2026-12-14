"use client";

import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";
import { ArrowUpRight, Gauge, ShieldCheck, UserRound } from "lucide-react";
import { useTranslation } from "react-i18next";
import { listPersonas, type PersonaInfo } from "@/lib/personas-api";
import { fetchUsageStatistics, type DailyUsage } from "@/lib/usage-statistics";
import type { ResourceKind } from "@/lib/resource-reuse";
import {
  TrayFoot,
  TrayList,
  TrayMenu,
  TrayOption,
  TrayReuse,
  TraySearch,
  TraySection,
  type TrayPlacement,
} from "./ComposerTrayMenu";
import { personaDisplay } from '@/lib/persona-display';
import { usePersonaLabel } from '@/hooks/usePersonaLabel';
import { browserStorage } from "@/shared/storage";
import {
  readDataSaverMode,
  useDataSaverMode,
  writeDataSaverMode,
} from "@/shared/storage/data-saver";
import { PlainVoiceIcon } from "./ComposerIcons";

export { readDataSaverMode, useDataSaverMode, writeDataSaverMode };

function localTodayDateKey(): string {
  const now = new Date();
  const y = now.getFullYear();
  const m = String(now.getMonth() + 1).padStart(2, "0");
  const d = String(now.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

const SEARCH_FROM = 9;
const STRICT_REVIEW_STORAGE_KEY = "dt.strictAnswerReview";
const STRICT_REVIEW_EVENT = "dt:strict-answer-review";

export function readStrictAnswerReview(): boolean {
  if (typeof window === "undefined") return false;
  return browserStorage.readRaw("local", STRICT_REVIEW_STORAGE_KEY) === "1";
}

export function writeStrictAnswerReview(enabled: boolean): void {
  if (typeof window === "undefined") return;
  try {
    if (enabled) {
      browserStorage.writeRaw("local", STRICT_REVIEW_STORAGE_KEY, "1");
    } else {
      browserStorage.removeRaw("local", STRICT_REVIEW_STORAGE_KEY);
    }
    window.dispatchEvent(new CustomEvent(STRICT_REVIEW_EVENT, { detail: enabled }));
  } catch {
    // Ignore restricted environment failures.
  }
}

function subscribeStrictAnswerReview(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(STRICT_REVIEW_EVENT, callback);
  window.addEventListener("storage", callback);
  return () => {
    window.removeEventListener(STRICT_REVIEW_EVENT, callback);
    window.removeEventListener("storage", callback);
  };
}

export function useStrictAnswerReview(): boolean {
  return useSyncExternalStore(
    subscribeStrictAnswerReview,
    readStrictAnswerReview,
    () => false,
  );
}

export interface AnswerModeProps {
  /** DeepTutor's own register for this conversation; "" is its usual voice. */
  persona?: { value: string; onChange: (persona: string) => void };
  /** Controlled open state, so `/persona` can open this list. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export default function AnswerModeMenu({
  persona,
  open,
  onOpenChange,
  placement,
}: AnswerModeProps & { placement: TrayPlacement }) {
  const { t } = useTranslation();
  const strictReview = useStrictAnswerReview();
  const dataSaverMode = useDataSaverMode();
  const value = usePersonaLabel(persona?.value ?? "");
  return (
    <TrayMenu
      icon={<UserRound size={14} strokeWidth={1.7} />}
      label={t("Preferences")}
      value={value}
      active={Boolean(persona?.value) || strictReview || dataSaverMode}
      placement={placement}
      align="end"
      open={onOpenChange ? open : undefined}
      onOpenChange={onOpenChange}
    >
      {(close) => (
        <AnswerList
          persona={persona}
          strictReview={strictReview}
          dataSaverMode={dataSaverMode}
          close={close}
        />
      )}
    </TrayMenu>
  );
}

function AnswerList({
  persona,
  strictReview,
  dataSaverMode,
  close,
}: Pick<AnswerModeProps, "persona"> & {
  strictReview: boolean;
  dataSaverMode: boolean;
  close: () => void;
}) {
  const { t, i18n } = useTranslation();
  const [personas, setPersonas] = useState<PersonaInfo[]>([]);
  const [todayUsage, setTodayUsage] = useState<DailyUsage | null>(null);
  const [query, setQuery] = useState("");
  const wantsPersonas = Boolean(persona);
  useEffect(() => {
    if (!wantsPersonas) return;
    let alive = true;
    void listPersonas()
      .then((items) => {
        if (alive) setPersonas(items);
      })
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [wantsPersonas]);

  useEffect(() => {
    const controller = new AbortController();
    const year = new Date().getFullYear();
    const todayKey = localTodayDateKey();
    void fetchUsageStatistics(year, controller.signal)
      .then((stats) => {
        if (controller.signal.aborted) return;
        const found = stats.days.find((day) => day.date === todayKey) ?? {
          date: todayKey,
          total_tokens: 0,
          total_calls: 0,
          turns: 0,
          tracked_turns: 0,
        };
        setTodayUsage(found);
      })
      .catch(() => undefined);
    return () => {
      controller.abort();
    };
  }, []);

  const needle = query.trim().toLocaleLowerCase();
  const matches = (...text: (string | undefined)[]) =>
    !needle || text.join(" ").toLocaleLowerCase().includes(needle);
  const styleRows = personas.filter((item) => matches(item.name, item.description, personaDisplay(item,i18n.language).name, personaDisplay(item,i18n.language).description));
  const total = personas.length;
  const reuse: ResourceKind[] = persona ? ["persona"] : [];

  return (
    <>
      {total >= SEARCH_FROM && (
        <TraySearch value={query} onChange={setQuery} placeholder={t("composer.tray.searchAnswer")} />
      )}
      <TrayList label={t("Preferences")}>
        {persona && (
          <TraySection title={t("Response style")}>
            {matches(t("Default")) && (
              <TrayOption
                selected={!persona.value}
                onSelect={() => {
                  persona.onChange("");
                  close();
                }}
                leading={<PlainVoiceIcon size={16} strokeWidth={1.6} />}
                title={t("Default")}
                meta={t("No persona — the assistant's standard behavior")}
              />
            )}
            {styleRows.map((item) => (
              <TrayOption
                key={item.name}
                selected={persona.value === item.name}
                onSelect={() => {
                  persona.onChange(item.name);
                  close();
                }}
                leading={<UserRound size={14} strokeWidth={1.7} />}
                title={personaDisplay(item,i18n.language).name}
                meta={personaDisplay(item,i18n.language).description}
              />
            ))}
          </TraySection>
        )}
        {matches(t("groundingReview.strictToggleTitle"), t("groundingReview.strictToggleDescription")) && (
          <TraySection title={t("groundingReview.sectionTitle")}>
            <TrayOption
              selected={strictReview}
              onSelect={() => {
                writeStrictAnswerReview(!strictReview);
                close();
              }}
              leading={<ShieldCheck size={14} strokeWidth={1.7} />}
              title={t("groundingReview.strictToggleTitle")}
              meta={t("groundingReview.strictToggleDescription")}
            />
          </TraySection>
        )}
        {matches(t("dataSaver.toggleTitle"), t("dataSaver.toggleDescription")) && (
          <TraySection title={t("dataSaver.sectionTitle")}>
            <TrayOption
              selected={dataSaverMode}
              onSelect={() => {
                writeDataSaverMode(!dataSaverMode);
                close();
              }}
              leading={<Gauge size={14} strokeWidth={1.7} />}
              title={t("dataSaver.toggleTitle")}
              meta={t("dataSaver.toggleDescription")}
            />
            {todayUsage && (
              <div
                data-testid="data-saver-today-usage"
                className="flex items-center justify-between gap-2 px-3 py-1.5 text-xs tabular-nums text-muted-foreground"
              >
                <span>
                  {t("dataSaver.todayUsageCompact", {
                    tokens: todayUsage.total_tokens.toLocaleString(i18n.language),
                    calls: todayUsage.total_calls.toLocaleString(i18n.language),
                  })}
                </span>
                <Link
                  href="/settings/usage"
                  prefetch={false}
                  onClick={close}
                  className="shrink-0 font-medium text-foreground hover:underline"
                >
                  {t("dataSaver.viewUsageLink")}
                </Link>
              </div>
            )}
          </TraySection>
        )}
        {needle &&
          !styleRows.length &&
          !matches(t("groundingReview.strictToggleTitle"), t("groundingReview.strictToggleDescription")) &&
          !matches(t("dataSaver.toggleTitle"), t("dataSaver.toggleDescription")) && (
          <p className="dt-tray-empty">{t("navigation.noResults")}</p>
        )}
      </TrayList>
      <TrayFoot>
        {reuse.length > 0 && <TrayReuse kinds={reuse} />}
        <Link href="/personalization" prefetch={false} onClick={close}>
          {t("navigation.personalization")}
          <ArrowUpRight size={13} strokeWidth={1.9} />
        </Link>
      </TrayFoot>
    </>
  );
}

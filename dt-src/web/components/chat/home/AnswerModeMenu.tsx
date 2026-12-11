"use client";

import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";
import { ArrowUpRight, ShieldCheck, UserRound } from "lucide-react";
import { useTranslation } from "react-i18next";
import { listPersonas, type PersonaInfo } from "@/lib/personas-api";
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
import { PlainVoiceIcon } from "./ComposerIcons";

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
  const value = usePersonaLabel(persona?.value ?? "");
  return (
    <TrayMenu
      icon={<UserRound size={14} strokeWidth={1.7} />}
      label={t("Preferences")}
      value={value}
      active={Boolean(persona?.value) || strictReview}
      placement={placement}
      align="end"
      open={onOpenChange ? open : undefined}
      onOpenChange={onOpenChange}
    >
      {(close) => (
        <AnswerList
          persona={persona}
          strictReview={strictReview}
          close={close}
        />
      )}
    </TrayMenu>
  );
}

function AnswerList({
  persona,
  strictReview,
  close,
}: Pick<AnswerModeProps, "persona"> & { strictReview: boolean; close: () => void }) {
  const { t, i18n } = useTranslation();
  const [personas, setPersonas] = useState<PersonaInfo[]>([]);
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
        {needle &&
          !styleRows.length &&
          !matches(t("groundingReview.strictToggleTitle"), t("groundingReview.strictToggleDescription")) && (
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

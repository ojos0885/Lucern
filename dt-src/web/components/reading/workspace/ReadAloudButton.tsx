"use client";

import { ListChecks, Loader2, Sparkles, Square, Volume2 } from "lucide-react";
import { useTranslation } from "react-i18next";

import { useReadingActions } from "@/components/reading/reading-actions-context";
import Tooltip from "@/shared/ui/Tooltip";
import type { WorkspaceMenuItem } from "@/components/reading/workspace-menu-context";

const READ_ALOUD_KEY = "read_aloud:read";

/**
 * Read-aloud as one header toggle: speaker to start, square to stop.
 *
 * It used to be a chip in the action strip that, once pressed, grew a second
 * "Reading aloud ■" band above the page — two rows of chrome for one on/off
 * state. Younger learners keep the big button in their own toolbar, so this
 * one steps aside for them rather than offering the same thing twice.
 */
export function ReadAloudButton({ disabled }: { disabled?: boolean }) {
  const { t } = useTranslation();
  const shared = useReadingActions();
  const entry = shared?.actions.find((row) => row.key === READ_ALOUD_KEY);
  if (!shared || !entry || shared.ageMode !== "default") return null;

  const busy = shared.busyKey === READ_ALOUD_KEY;
  const label = shared.speaking
    ? t("Stop reading aloud")
    : t("Read this page aloud");
  const shortLabel = shared.speaking
    ? t("readingSpeed.chrome.stopAloudShort")
    : t("readingSpeed.chrome.readAloudShort");
  return (
    <Tooltip label={label}>
      <button
        type="button"
        data-liquid-control="icon"
        data-testid="reading-read-aloud-btn"
        aria-busy={busy || undefined}
        disabled={!shared.speaking && (disabled || busy)}
        onClick={() =>
          shared.speaking ? shared.stopSpeaking() : void shared.run(entry)
        }
        aria-label={label}
        aria-pressed={shared.speaking}
        className={`inline-flex h-7 shrink-0 items-center justify-center gap-1 rounded-md px-1.5 text-xs font-medium transition-colors hover:bg-[var(--muted)] disabled:cursor-not-allowed disabled:opacity-40 lg:px-2 ${
          shared.speaking
            ? "bg-[color-mix(in_srgb,var(--primary)_10%,transparent)] text-[var(--primary)]"
            : "text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
        }`}
      >
        {busy ? (
          <Loader2 size={14} className="animate-spin motion-reduce:animate-none" />
        ) : shared.speaking ? (
          <Square size={11} fill="currentColor" />
        ) : (
          <Volume2 size={14} />
        )}
        <span className="hidden whitespace-nowrap leading-none lg:inline">
          {shortLabel}
        </span>
      </button>
    </Tooltip>
  );
}

/**
 * Actions on the page in view, as icons on the workspace bar beside
 * read-aloud. They used to sit behind a sparkle menu in the companion's own
 * header — one entry, one level down, on a second bar.
 *
 * "Quiz me" is a quiz turn in the reading conversation (`onQuiz`); anything
 * else here is an installed extension, whose answer lands as a card.
 */
export function PageToolButtons({
  disabled,
}: {
  disabled?: boolean;
  onQuiz?: () => void;
}) {
  const { t } = useTranslation();
  const shared = useReadingActions();
  if (!shared || shared.ageMode !== "default") return null;
  const buttonClass =
    "flex size-7 shrink-0 items-center justify-center rounded-md text-[var(--muted-foreground)] transition hover:bg-[var(--muted)] hover:text-[var(--foreground)] disabled:cursor-not-allowed disabled:opacity-40";
  return (
    <>
      {shared.actions
        .filter(
          (entry) => !entry.needsSelection && entry.key !== READ_ALOUD_KEY,
        )
        .map((entry) => {
          const busy = shared.busyKey === entry.key;
          return (
            <Tooltip key={entry.key} label={entry.label}>
              <button
                type="button"
                data-liquid-control="icon"
                aria-busy={busy || undefined}
                disabled={disabled || busy}
                onClick={() => void shared.run(entry)}
                aria-label={entry.label}
                className={buttonClass}
              >
                {busy ? (
                  <Loader2 size={14} className="animate-spin" />
                ) : (
                  <Sparkles size={14} />
                )}
              </button>
            </Tooltip>
          );
        })}
    </>
  );
}

/** The header's page tools remain reachable in the narrow layout's menu. */
export function useMobilePageToolMenu({
  materialReady,
  streaming,
  onQuiz,
}: {
  materialReady: boolean;
  streaming: boolean;
  onQuiz: () => void;
}): WorkspaceMenuItem[] {
  const { t } = useTranslation();
  const shared = useReadingActions();
  if (!shared || shared.ageMode !== "default") return [];
  const read = shared.actions.find(entry => entry.key === READ_ALOUD_KEY);
  const items: WorkspaceMenuItem[] = [];
  if (read) {
    items.push({
      key: "page-read-aloud",
      icon: shared.speaking ? Square : Volume2,
      label: shared.speaking ? t("Stop reading aloud") : t("Read this page aloud"),
      // Stopping remains available even if loading or another operation begins.
      disabled: !shared.speaking && (!materialReady || shared.busyKey === READ_ALOUD_KEY),
      mobileOnly: true,
      onSelect: () => shared.speaking ? shared.stopSpeaking() : void shared.run(read),
    });
  }
  items.push({
    key: "page-quiz",
    icon: ListChecks,
    label: t("Quiz me on this page"),
    disabled: !materialReady || streaming,
    onSelect: onQuiz,
  });
  for (const entry of shared.actions.filter(entry => !entry.needsSelection && entry.key !== READ_ALOUD_KEY)) {
    items.push({
      key: `page-extension-${entry.key}`,
      icon: Sparkles,
      label: entry.label,
      disabled: !materialReady || streaming || shared.busyKey === entry.key,
      mobileOnly: true,
      onSelect: () => void shared.run(entry),
    });
  }
  return items;
}

"use client";

import { useTranslation } from "react-i18next";
import ReactiveNotebookLab from "@/components/visualize/ReactiveNotebookLab";
import type { ReactiveNotebookPayloadV2 } from "@/lib/reactive-notebook-runtime";
import { REACTIVE_LAB_PRESETS } from "@/features/lab/model/lab-presets";

export interface ReactiveStemModeProps {
  payload: ReactiveNotebookPayloadV2;
  presetId: string;
  hideFollowupButton?: boolean;
  hideResetButton?: boolean;
  embeddedInShell?: boolean;
  resetNonce?: number;
  onSelectPreset: (presetId: string) => void;
  onPayloadChange: (next: ReactiveNotebookPayloadV2) => void;
  onFollowup?: (summaryLines: string[], promptText: string) => void;
}

export default function ReactiveStemMode({
  payload,
  presetId,
  hideFollowupButton = false,
  hideResetButton = false,
  embeddedInShell = false,
  resetNonce = 0,
  onSelectPreset,
  onPayloadChange,
  onFollowup,
}: ReactiveStemModeProps) {
  const { t } = useTranslation();

  return (
    <div className="space-y-2" data-testid="lab-mode-reactive">
      <div
        className="dt-lab-preset-tabs flex items-center gap-1 overflow-x-auto border-b border-[var(--border)]"
        role="tablist"
        aria-label={t("lab.reactive.presetsAria")}
      >
        {REACTIVE_LAB_PRESETS.map((item) => {
          const active = item.id === presetId;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={active}
              onClick={() => onSelectPreset(item.id)}
              className={`dt-lab-preset-tab dt-lab-pressable inline-flex min-h-[32px] items-center whitespace-nowrap px-2.5 pb-2 pt-0.5 text-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--primary)] ${
                active
                  ? "font-semibold text-[var(--foreground)]"
                  : "font-medium text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
              }`}
            >
              {t(item.labelKey)}
            </button>
          );
        })}
      </div>

      <ReactiveNotebookLab
        payload={payload}
        editable
        hideFollowupButton={hideFollowupButton}
        hideResetButton={hideResetButton}
        embeddedInShell={embeddedInShell}
        resetNonce={resetNonce}
        onPayloadChange={onPayloadChange}
        onFollowup={onFollowup}
      />
    </div>
  );
}

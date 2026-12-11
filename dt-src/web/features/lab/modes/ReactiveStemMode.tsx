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
    <div className="space-y-2.5" data-testid="lab-mode-reactive">
      <div
        className="flex flex-wrap gap-1.5"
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
              className={`min-h-[34px] rounded-full border px-3 py-1 text-xs font-medium transition-colors ${
                active
                  ? "border-[var(--primary)] bg-[var(--secondary)] text-[var(--primary)]"
                  : "border-[var(--border)] bg-[var(--card)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]"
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

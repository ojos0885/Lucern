"use client";

import { Brain, Check } from "lucide-react";
import { useTranslation } from "react-i18next";
import type { LLMSelection } from "@/features/chat/model/protocol";
import { sameLLMSelection, type LLMOption } from "@/lib/llm-options";
import { reasoningEffortOptions, reasoningEffortOptionsFromSupportedLevels } from "@/lib/reasoning-effort";
import { TrayList, TrayMenu } from "./ComposerTrayMenu";
import styles from "./ReasoningSelector.module.css";

// Effort names intentionally remain English, including in the Chinese interface.
const labels: Record<string, string> = { "": "Auto", none: "Off", minimal: "Minimal", low: "Low", medium: "Medium", high: "High", xhigh: "Extra high", max: "Max", adaptive: "Adaptive" };

export default function ReasoningSelector({ options, value, activeDefault, onChange, disabled = false, onOpen }: {
  options: LLMOption[]; value: LLMSelection | null; activeDefault: LLMSelection | null;
  onChange: (value: LLMSelection) => void; disabled?: boolean; onOpen?: () => void;
}) {
  const { t } = useTranslation();
  const selection = value ?? activeDefault;
  const model = options.find(option => sameLLMSelection(option, selection));
  if (!model || !selection) return null;
  const current = selection.reasoning_effort ?? "";
  const choices = model.supported_reasoning_efforts
    ? reasoningEffortOptionsFromSupportedLevels(model.supported_reasoning_efforts)
    : reasoningEffortOptions(model.provider, model.model, "", model.declared_reasoning);
  const supported = choices.length > 1;
  const stale = Boolean(current) && !choices.some(choice => choice.value === current);
  const hint = t(supported
    ? "Applies to this conversation. Deeper reasoning may take longer and use more tokens. The current answer is unchanged."
    : "This model does not provide adjustable reasoning levels.");
  return <div data-reasoning-selector data-effort={current} title={!supported ? hint : undefined}>
    <TrayMenu icon={<Brain size={15} aria-hidden="true" />} label={t("Reasoning effort")}
      value={labels[current] ?? current} active={Boolean(current)} compact placement="up" align="end"
      disabled={disabled || (!supported && !stale)} onOpenChange={open => { if (open) onOpen?.(); }}>
      {close => <>
        <div className={styles.heading}>{t("Reasoning effort")}</div>
        <TrayList label={t("Reasoning effort")}>
          {[{ value: "", label: "Auto" }, ...choices.filter(choice => choice.value)].map(choice => <button
            type="button" role="option" data-tray-option aria-selected={choice.value === current}
            className={styles.option} key={choice.value} onClick={() => {
              const effort = choice.value as NonNullable<LLMSelection["reasoning_effort"]>;
              onChange({ profile_id: selection.profile_id, model_id: selection.model_id, ...(effort ? { reasoning_effort: effort } : {}) });
              close();
            }}>
            <span lang="en">{labels[choice.value] ?? choice.label}</span>
            {choice.value === current && <Check size={15} aria-hidden="true" />}
          </button>)}
        </TrayList>
        {stale && <p className={styles.hint} role="status">{t("Unsupported level; choose a new one")}</p>}
        <p className={styles.hint}>{hint}</p>
      </>}
    </TrayMenu>
  </div>;
}

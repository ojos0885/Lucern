"use client";

import { useCallback } from "react";
import { useTranslation } from "react-i18next";
import { classicTokens } from "./classic/tokens";
import type { UiLayoutTokens } from "./types";

/** Shared labels for the classic learning workspace. */
export function useUiLayoutLabel(key: keyof UiLayoutTokens["labels"]): string {
  const { t } = useTranslation();
  const label = classicTokens.labels[key];
  // An empty token means "this layout shows nothing here".
  return label ? t(label) : "";
}

/** The mode picker's name for a capability; the default one is layout copy. */
export function useCapabilityLabel(): (capability: { value: string; label: string }) => string {
  const { t } = useTranslation();
  const defaultLabel = useUiLayoutLabel("defaultCapability");
  return useCallback(
    // The layout names the default action; a surface that relabelled it
    // (the note companion's "Write together") keeps its own name.
    (capability) =>
      capability.value === "" && capability.label === "Chat"
        ? defaultLabel
        : t(capability.label),
    [defaultLabel, t],
  );
}

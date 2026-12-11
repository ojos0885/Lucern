"use client";

import dynamic from "next/dynamic";
import type { CSSProperties } from "react";
import {
  CONTENT_FONT_SCALES,
  CONTENT_LINE_SPACING,
  type ContentFontScale,
  type ContentLineSpacing,
} from "@/lib/learning-display";
import { useTranslation } from "react-i18next";

import { CODE_BLOCK_THEME_OPTIONS, type CodeBlockThemeId } from "@/lib/code-block-theme-id";
import { Toggle } from "@/components/settings/Toggle";
import { useComposerPetEnabled } from "@/components/chat/home/ComposerPet";
import { writeComposerPetEnabled, writeComposerPetPosition } from "@/lib/composer-pet";
import { useUiSettings } from "@/features/settings/store";
import { ThemePreviewCard } from "@/components/settings/ThemePreviewCard";
import { useStudioSettingsCopy } from "@/hooks/useStudioSettingsCopy";
import type { ProseFont, Theme } from "@/lib/theme";
import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
  selectClass,
  selectOptionClass,
} from "@/components/settings/shared";

const CODE_BLOCK_PREVIEW_SNIPPET = `def fibonacci(n):
    """Generate the first n Fibonacci numbers."""
    a, b = 0, 1
    result = []
    for _ in range(n):
        result.append(a)
        a, b = b, a + b
    return result


# Build a deliberately long summary so the wrapping preference is easy to see
summary = f"First twenty Fibonacci values rendered with the selected syntax theme, line-number setting, and wrapping preference: {', '.join(str(value) for value in fibonacci(20))}"
print(summary)
`;

const RichCodeBlockPreview = dynamic(
  () => import("@/components/common/RichCodeBlock"),
  { ssr: false },
);

export default function AppearanceSettingsPage() {
  const { t } = useTranslation();
  const studioCopy = useStudioSettingsCopy();
  const {
    theme,
    systemLightTheme,
    systemDarkTheme,
    proseFont,
    contentFontScale,
    contentLineSpacing,
    updateContentFontScale,
    updateContentLineSpacing,
    resetLearningText,
    codeBlockTheme,
    codeBlockShowLineNumbers,
    codeBlockWrapLongLines,
    updateTheme,
    updateSystemLightTheme,
    updateSystemDarkTheme,
    updateProseFont,
    updateCodeBlockTheme,
    updateCodeBlockShowLineNumbers,
    updateCodeBlockWrapLongLines,
  } = useUiSettings();
  const composerPetEnabled = useComposerPetEnabled();

  const paletteOptions: ReadonlyArray<{ id: Theme; label: string }> = [
    { id: "light", label: t("Warm Paper") },
    { id: "dark", label: t("Dark") },
  ];

  // All code-block values come straight from the settings context (backed by
  // AppShellContext, the single source of truth), so the toggles reflect the
  // current preference without any local mirror state.
  const handleShowLineNumbersChange = (next: boolean) => {
    void updateCodeBlockShowLineNumbers(next);
  };

  const handleWrapLongLinesChange = (next: boolean) => {
    void updateCodeBlockWrapLongLines(next);
  };

  return (
    <div data-tour="tour-appearance">
      <SettingsPageHeader
        title={t("Appearance")}
        description={t(
          "Theme, reading typography, and code blocks save and apply immediately.",
        )}
      />

      <SettingSection
        title={t("Theme")}
        description={t(
          "Pick the colour palette and interface style. Each tile previews the theme it applies.",
        )}
      >
        <div className="py-3.5">
          <div className="dt-theme-shelf">
            {(
              [
                { id: "system", label: t("System") },
                { id: "light", label: t("Warm Paper") },
                { id: "dark", label: t("Dark") },
              ] as const
            ).map(({ id, label }) => (
              <ThemePreviewCard
                key={id}
                theme={id}
                label={label}
                selected={theme === id}
                onSelect={updateTheme}
              />
            ))}
          </div>
          <p className="mt-4 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {t("System follows the device's light or dark appearance.")}
          </p>
        </div>
        {theme === "system" &&
          (
            [
              {
                key: "light",
                title: studioCopy("system_light_title"),
                desc: studioCopy("system_light_desc"),
                value: systemLightTheme,
                onChange: updateSystemLightTheme,
              },
              {
                key: "dark",
                title: studioCopy("system_dark_title"),
                desc: studioCopy("system_dark_desc"),
                value: systemDarkTheme,
                onChange: updateSystemDarkTheme,
              },
            ] as const
          ).map((pair) => (
            <SettingRow
              key={pair.key}
              title={pair.title}
              description={pair.desc}
              control={
                <select
                  aria-label={pair.title}
                  value={pair.value}
                  onChange={(event) => void pair.onChange(event.target.value as Theme)}
                  className={selectClass}
                >
                  {paletteOptions.map((option) => (
                    <option
                      key={option.id}
                      value={option.id}
                      className={selectOptionClass}
                    >
                      {option.label}
                    </option>
                  ))}
                </select>
              }
            />
          ))}
      </SettingSection>

      <SettingSection
        title={t("Study companion")}
        description={t(
          "A small pixel owl perches on the chat composer and reacts while you type and while answers are written.",
        )}
      >
        <SettingRow
          title={t("Show the study owl")}
          description={t("Saved in this browser. Click the owl to pat it, or drag it along the composer edge.")}
          control={
            <Toggle
              checked={composerPetEnabled}
              onChange={writeComposerPetEnabled}
              aria-label={t("Show the study owl")}
            />
          }
        />
        <SettingRow
          title={t("Perch position")}
          description={t("Put the owl back on its default spot at the right of the composer.")}
          control={
            <button
              type="button"
              onClick={() => writeComposerPetPosition(null)}
              className="rounded-md border border-[var(--border)] px-3 py-1.5 text-[13px] font-medium transition-colors hover:bg-[var(--muted)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
            >
              {t("Reset position")}
            </button>
          }
        />
      </SettingSection>

      <SettingSection
        title={t("Learning text")}
        description={t(
          "Adjust messages, lessons, and practice text. Changes save and apply immediately. Immersive Reading has its own display controls.",
        )}
      >
        <SettingRow
          title={t("Text size")}
          description={t(
            "Scale learning content while keeping navigation and controls the same size.",
          )}
          control={
            <select
              aria-label={t("Learning text size")}
              value={contentFontScale}
              onChange={(event) =>
                void updateContentFontScale(
                  Number(event.target.value) as ContentFontScale,
                )
              }
              className={selectClass}
            >
              {CONTENT_FONT_SCALES.map((scale) => (
                <option key={scale} value={scale} className={selectOptionClass}>
                  {scale}%
                </option>
              ))}
            </select>
          }
        />
        <SettingRow
          title={t("Line spacing")}
          description={t("Choose the space between lines of learning text.")}
          control={
            <select
              aria-label={t("Learning line spacing")}
              value={contentLineSpacing}
              onChange={(event) =>
                void updateContentLineSpacing(
                  event.target.value as ContentLineSpacing,
                )
              }
              className={selectClass}
            >
              <option value="compact" className={selectOptionClass}>
                {t("Compact")}
              </option>
              <option value="normal" className={selectOptionClass}>
                {t("Normal")}
              </option>
              <option value="relaxed" className={selectOptionClass}>
                {t("Relaxed")}
              </option>
            </select>
          }
        />
        <SettingRow
          title={studioCopy("prose_font_title")}
          description={studioCopy("prose_font_desc")}
          control={
            <select
              aria-label={studioCopy("prose_font_title")}
              value={proseFont}
              onChange={(event) =>
                void updateProseFont(event.target.value as ProseFont)
              }
              className={selectClass}
            >
              <option value="sans" className={selectOptionClass}>
                {studioCopy("prose_font_sans")}
              </option>
              <option value="serif" className={selectOptionClass}>
                {studioCopy("prose_font_serif")}
              </option>
            </select>
          }
        />
        <div className="border-t border-border/50 py-4">
          <div className="mb-3 text-[13.5px] font-medium">
            {t("Learning text preview")}
          </div>
          <div
            data-testid="learning-text-preview"
            data-prose-font={proseFont}
            className={`learning-text dt-learning-prose space-y-3 rounded-xl border border-border/60 bg-muted/45 p-4 [overflow-wrap:anywhere] ${
              proseFont === "serif" ? "font-serif" : "font-sans"
            }`}
            style={
              {
                "--learning-text-base": "16px",
                "--learning-font-scale": contentFontScale / 100,
                "--learning-line-height":
                  CONTENT_LINE_SPACING[contentLineSpacing],
              } as CSSProperties
            }
          >
            <p lang="en">
              {
                "Learning starts with a question. Explore an idea, connect it to what you know, and explain it in your own words."
              }
            </p>
            <p lang="zh">
              {
                "学习从一个问题开始。探索新的想法，将它与已有的知识联系起来，再用自己的语言解释。"
              }
            </p>
          </div>
          <button
            type="button"
            onClick={() => void resetLearningText()}
            className="mt-4 rounded-md border border-[var(--border)] px-3 py-2 text-[13px] font-medium transition-colors hover:bg-[var(--muted)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--ring)]"
          >
            {t("Reset learning text")}
          </button>
        </div>
      </SettingSection>

      <SettingSection
        title={t("Code blocks")}
        description={t(
          "Choose how code snippets look across the app. Changes apply immediately.",
        )}
      >
        <div className="border-t border-border/50 py-3.5 first:border-t-0">
          <div className="text-[13.5px] font-medium text-[var(--foreground)]">
            {t("Preview")}
          </div>
          <p className="mb-3 mt-1 text-[12px] leading-relaxed text-[var(--muted-foreground)]">
            {t("Updates live as you change the settings below.")}
          </p>
          <RichCodeBlockPreview
            raw={CODE_BLOCK_PREVIEW_SNIPPET}
            lang="python"
          />
        </div>

        <SettingRow
          title={t("Syntax theme")}
          description={t(
            "Select the Prism theme used for highlighted code blocks.",
          )}
          control={
            <select
              aria-label={t("Syntax theme")}
              value={codeBlockTheme}
              onChange={(event) =>
                void updateCodeBlockTheme(
                  event.target.value as CodeBlockThemeId,
                )
              }
              className={`${selectClass} min-w-[220px] pr-8`}
            >
              {CODE_BLOCK_THEME_OPTIONS.map((option) => (
                <option
                  key={option.id}
                  value={option.id}
                  className={selectOptionClass}
                >
                  {option.label}
                </option>
              ))}
            </select>
          }
        />

        <SettingRow
          title={t("Show line numbers")}
          description={t(
            "Display a gutter with line numbers beside each code block.",
          )}
          control={
            <Toggle
              checked={codeBlockShowLineNumbers}
              onChange={handleShowLineNumbersChange}
              aria-label={t("Show line numbers")}
            />
          }
        />

        <SettingRow
          title={t("Wrap long lines")}
          description={t(
            "Wrap long code lines instead of forcing horizontal scrolling.",
          )}
          control={
            <Toggle
              checked={codeBlockWrapLongLines}
              onChange={handleWrapLongLinesChange}
              aria-label={t("Wrap long lines")}
            />
          }
        />
      </SettingSection>
    </div>
  );
}

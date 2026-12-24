"use client";

import dynamic from "next/dynamic";
import { ChevronDown } from "lucide-react";
import { type CSSProperties, type ReactNode, useState } from "react";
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
import { themeChoices } from "@/features/settings/theme-choices";
import { SegmentedChoice } from "@/shared/ui/SegmentedChoice";
import { ThemePreviewCard } from "@/components/settings/ThemePreviewCard";
import { DesktopShortcutCard } from "@/features/desktop-os";
import { useStudioSettingsCopy } from "@/hooks/useStudioSettingsCopy";
import type { ProseFont, Theme } from "@/lib/theme";
import {
  SettingRow,
  SettingSection,
  SettingsPageHeader,
  selectClass,
  selectOptionClass,
} from "@/components/settings/shared";

function EmbeddedAppearanceGroup({
  embedded,
  testId,
  title,
  description,
  children,
}: {
  embedded: boolean;
  testId: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  if (!embedded) {
    return (
      <SettingSection title={title} description={description}>
        {children}
      </SettingSection>
    );
  }
  return (
    <details
      data-testid={testId}
      className="group mt-4 rounded-2xl border border-[var(--border)] bg-[var(--card)]"
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-5 py-3.5 text-[13.5px] font-medium text-[var(--foreground)]">
        <div className="min-w-0">
          <span>{title}</span>
          <span className="ml-2 hidden text-[12px] font-normal text-[var(--muted-foreground)] sm:inline">
            {description}
          </span>
        </div>
        <ChevronDown
          size={15}
          aria-hidden="true"
          className="shrink-0 text-[var(--muted-foreground)] transition-transform group-open:rotate-180"
        />
      </summary>
      <div className="border-t border-[var(--border)] px-5 pb-2">
        {children}
      </div>
    </details>
  );
}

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

const MixedText = dynamic(() =>
  import("@/shared/ui/InlineMathText").then(module => module.InlineMathText),
  { loading: () => <span className="inline-block min-h-12" aria-busy /> },
);

const RichCodeBlockPreview = dynamic(
  () => import("@/components/common/RichCodeBlock"),
  { ssr: false },
);

export default function AppearanceSettingsPage({
  embedded = false,
}: {
  embedded?: boolean;
}) {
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
    retryLearningText,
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
  // Preview the nearest rung during a drag. Persist just the final value.
  const [previewScale, setPreviewScale] = useState<ContentFontScale | null>(null);
  const scale = previewScale ?? contentFontScale;
  const scaleIndex = CONTENT_FONT_SCALES.indexOf(scale);
  const maxIndex = CONTENT_FONT_SCALES.length - 1;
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
      {!embedded && (
        <SettingsPageHeader
          title={t("Appearance")}
          description={t(
            "Theme, reading typography, and code blocks save and apply immediately.",
          )}
        />
      )}

      {!embedded ? (
        <SettingSection
          title={t("Theme")}
          description={t(
            "Pick the colour palette and interface style. Each tile previews the theme it applies.",
          )}
        >
          <div className="py-3.5">
            <div className="dt-theme-shelf">
              {themeChoices.map(({ value: id, label }) => (
                <ThemePreviewCard
                  key={id}
                  theme={id}
                  label={t(label)}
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
      ) : theme === "system" ? (
        <SettingSection
          title={t("System appearance")}
          description={t("System follows the device's light or dark appearance.")}
        >
          {(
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
      ) : null}

      <EmbeddedAppearanceGroup
        embedded={embedded}
        testId="appearance-learning-text-drawer"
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
            <div className="flex w-64 max-w-full items-center gap-4">
              <input
                className="lk-slider min-h-11 min-w-0 cursor-pointer"
                type="range"
                aria-label={t("Learning text size")}
                aria-valuetext={`${scale}%`}
                min={0} max={maxIndex} step={1} value={scaleIndex}
                style={{ "--pct": `${scaleIndex / maxIndex * 100}%` } as CSSProperties}
                onPointerDown={event => {
                  if (event.button !== 0) return;
                  event.currentTarget.setPointerCapture(event.pointerId);
                  setPreviewScale(contentFontScale);
                }}
                onPointerUp={event => {
                  const value = CONTENT_FONT_SCALES[event.currentTarget.valueAsNumber];
                  setPreviewScale(null);
                  if (value !== contentFontScale) void updateContentFontScale(value);
                }}
                onLostPointerCapture={() => setPreviewScale(null)}
                onPointerCancel={() => setPreviewScale(null)}
                onChange={event => {
                  const value = CONTENT_FONT_SCALES[event.currentTarget.valueAsNumber];
                  if (previewScale !== null) setPreviewScale(value);
                  else void updateContentFontScale(value);
                }}
              />
              <output className="w-14 shrink-0 text-right text-sm font-medium tabular-nums">{scale}%</output>
            </div>
          }
        />
        <SettingRow
          title={t("Line spacing")}
          description={t("Choose the space between lines of learning text.")}
          control={
            <SegmentedChoice<ContentLineSpacing>
              label={t("Learning line spacing")}
              value={contentLineSpacing}
              options={[
                { value: "compact", label: t("Compact") },
                { value: "normal", label: t("Normal") },
                { value: "relaxed", label: t("Relaxed") },
              ]}
              onChange={value => void updateContentLineSpacing(value)}
            />
          }
        />
        <SettingRow
          title={studioCopy("prose_font_title")}
          description={studioCopy("prose_font_desc")}
          control={
            <SegmentedChoice<ProseFont>
              label={studioCopy("prose_font_title")}
              value={proseFont}
              options={[
                { value: "sans", label: studioCopy("prose_font_sans") },
                { value: "serif", label: studioCopy("prose_font_serif") },
              ]}
              onChange={value => void updateProseFont(value)}
            />
          }
        />
        <div className="border-t border-border py-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-medium">{t("Learning text preview")}</h3>
            <button
              type="button"
              onClick={() => void resetLearningText()}
              className="min-h-11 rounded-md px-2 text-sm font-medium text-primary hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
            >
              {t("Reset learning text")}
            </button>
          </div>
          {retryLearningText && (
            <div role="alert" className="mb-3 flex flex-wrap items-center gap-2 text-sm">
              {t("settings.studyPreview.unsaved")}
              <button type="button" onClick={() => void retryLearningText()}
                className="min-h-11 px-2 font-medium text-primary hover:underline">
                {t("Retry")}
              </button>
            </div>
          )}
          <div
            data-testid="learning-text-preview"
            data-prose-font={proseFont}
            className={`learning-text dt-learning-prose dt-study-prose space-y-2 border-l-2 border-primary/60 pl-5 ${proseFont === "serif" ? "font-serif" : "font-sans"}`}
            style={{
              "--learning-font-scale": scale / 100,
              "--learning-line-height": CONTENT_LINE_SPACING[contentLineSpacing],
            } as CSSProperties}
          >
            <p><MixedText text={t("settings.studyPreview.problem")} /></p>
            <p><MixedText text={t("settings.studyPreview.sequence")} /></p>
          </div>
        </div>
      </EmbeddedAppearanceGroup>

      <EmbeddedAppearanceGroup
        embedded={embedded}
        testId="appearance-code-blocks-drawer"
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
      </EmbeddedAppearanceGroup>

      <EmbeddedAppearanceGroup
        embedded={embedded}
        testId="appearance-study-companion-drawer"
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
      </EmbeddedAppearanceGroup>

      {!embedded && (
        <div className="mt-6">
          <DesktopShortcutCard />
        </div>
      )}
    </div>
  );
}

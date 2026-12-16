"use client";

import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Copy, FlaskConical, WrapText, X } from "lucide-react";
import { openLabIntent } from "@/features/lab/model/lab-intent-bridge";
import { detectRiskyCommand } from "@/features/pedagogy/model/risky-commands";
import { useTranslation } from "react-i18next";
import { copyText } from "@/lib/clipboard";
import { IconButton } from "@/shared/ui/IconButton";
import { PrismLight as SyntaxHighlighter } from "./rich-code-languages";

import {
  getCodeBlockTheme,
  getCodeBlockThemeBackground,
  getCodeBlockThemeForeground,
  lucernAuto,
  type PrismTheme,
} from "./code-block-themes";
import * as AppShellContextModule from "../../context/AppShellContext";

const useCodeBlockShellPrefs =
  typeof AppShellContextModule.useOptionalAppShellPrefs === "function"
    ? AppShellContextModule.useOptionalAppShellPrefs
    : AppShellContextModule.useAppShell;

const PLAIN_LANGS = new Set(["", "text", "txt", "plain", "plaintext", "none"]);

function useCodeTheme(id: string) {
  const [loaded, setLoaded] = useState<{ id: string; theme: PrismTheme } | null>(null);
  useEffect(() => {
    if (id === "lucernAuto") return;
    let active = true;
    void getCodeBlockTheme(id).then(
      (theme) => { if (active) setLoaded({ id, theme }); },
      () => { /* Keep the built-in palette if the optional asset is unavailable. */ },
    );
    return () => { active = false; };
  }, [id]);
  return loaded?.id === id ? loaded.theme : lucernAuto;
}

export default function RichCodeBlock({
  raw,
  lang,
  className,
}: {
  raw: string;
  lang: string;
  className?: string;
}) {
  const shellPrefs = useCodeBlockShellPrefs();
  const codeBlockTheme = shellPrefs?.codeBlockTheme ?? "lucernAuto";
  const codeBlockShowLineNumbers = shellPrefs?.codeBlockShowLineNumbers ?? true;
  const codeBlockWrapLongLines = shellPrefs?.codeBlockWrapLongLines ?? false;
  const { t } = useTranslation();
  const normalizedLang = (lang || "").toLowerCase();
  const syntaxLanguage = PLAIN_LANGS.has(normalizedLang) ? "text" : normalizedLang;
  const [wrapOverride, setWrapOverride] = useState<boolean | undefined>();
  const wrap = wrapOverride ?? codeBlockWrapLongLines;
  const [feedback, setFeedback] = useState<"idle" | "copied" | "error">("idle");
  const feedbackTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(feedbackTimer.current), []);

  async function copyCode() {
    try {
      await copyText(raw);
      setFeedback("copied");
    } catch {
      setFeedback("error");
    }
    clearTimeout(feedbackTimer.current);
    feedbackTimer.current = setTimeout(() => setFeedback("idle"), 1600);
  }

  const copyLabel = feedback === "copied" ? t("Copied") :
    feedback === "error" ? t("r82.synthesis.copyFailedToast") : t("Copy code");
  const CopyIcon = feedback === "copied" ? Check : feedback === "error" ? X : Copy;
  const syntaxTheme = useCodeTheme(codeBlockTheme);
  const backgroundColor = getCodeBlockThemeBackground(syntaxTheme) ?? "var(--dt-code-paper)";
  const textColor = getCodeBlockThemeForeground(syntaxTheme) ?? "var(--dt-code-ink)";
  const riskyCommand = detectRiskyCommand(lang, raw);

  return (
    <div
      className={["md-code-block", className].filter(Boolean).join(" ")}
      style={{ backgroundColor, color: textColor }}
    >
      <div className="md-code-block__toolbar">
        <span className="md-code-block__language">
          {syntaxLanguage === "text" ? t("Text") : lang}
        </span>
        {(syntaxLanguage === "python" || lang.toLowerCase() === "py" || lang.toLowerCase() === "python") && (
          <IconButton
            label={t("lab.entry.openPythonInLab")}
            icon={<FlaskConical size={16} aria-hidden="true" />}
            size="sm"
            tooltipSide="top"
            onClick={() =>
              openLabIntent({
                version: 1,
                mode: "pyodide",
                displayTarget: "page",
                origin: { source: "chat_code" },
                pyodide: { code: raw, autoRun: false },
              })
            }
          />
        )}
        <IconButton
          label={t("Wrap long lines")}
          icon={<WrapText size={16} aria-hidden="true" />}
          size="sm"
          tooltipSide="top"
          aria-pressed={wrap}
          onClick={() => setWrapOverride(!wrap)}
        />
        <IconButton
          label={copyLabel}
          icon={<CopyIcon size={16} aria-hidden="true" />}
          size="sm"
          tooltipSide="top"
          onClick={copyCode}
        />
        <span className="sr-only" role="status">{feedback !== "idle" ? copyLabel : ""}</span>
      </div>
      <SyntaxHighlighter
        language={syntaxLanguage}
        style={syntaxTheme}
        PreTag="pre"
        customStyle={{
          margin: 0,
          borderRadius: 0,
          fontFamily: "var(--dt-font-mono)",
          background: backgroundColor,
          color: textColor,
          padding: "1rem",
          fontSize: "0.875rem",
          lineHeight: "1.7",
          overflowX: wrap ? "hidden" : "auto",
          whiteSpace: wrap ? "pre-wrap" : "pre",
          wordWrap: wrap ? "break-word" : "normal",
        }}
        codeTagProps={{
          className: "md-code-block__code",
          style: {
            fontFamily: "var(--dt-font-mono)",
            ...(wrap ? { wordWrap: "break-word" } : {}),
          },
        }}
        showLineNumbers={codeBlockShowLineNumbers}
        wrapLongLines={wrap}
        // react-syntax-highlighter's highlight.js forces `display:flex` onto
        // each per-line span when BOTH wrapLongLines and showLineNumbers are
        // on (so the line-number gutter can align in a column). That flex
        // layout makes each token span a flex item with the default
        // `min-width:auto`, which cannot shrink below content size — so a
        // long unbreakable token overflows the line wrapper and defeats
        // `overflow-wrap:break-word` set on <pre>/<code>. Overriding the
        // per-line wrapper back to `display:block` lets the tokens flow as
        // normal inline content, where `overflow-wrap:break-word` can
        // actually break long tokens.
        lineProps={
          wrap && codeBlockShowLineNumbers
            ? { style: { display: "block" } }
            : undefined
        }
      >
        {raw}
      </SyntaxHighlighter>
      {riskyCommand && (
        <div
          role="note"
          data-testid="code-risk-warning"
          className="flex items-center gap-2 border-t border-[var(--border)] bg-[var(--secondary)] px-3 py-1.5 text-xs text-[var(--warning-foreground)]"
        >
          <AlertTriangle
            size={13}
            strokeWidth={1.8}
            className="shrink-0 text-[var(--warning)]"
            aria-hidden="true"
          />
          <span>{t(riskyCommand.reasonKey)}</span>
        </div>
      )}
    </div>
  );
}

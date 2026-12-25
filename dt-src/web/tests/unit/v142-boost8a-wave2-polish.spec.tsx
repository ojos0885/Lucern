import fs from "node:fs";
import path from "node:path";
import React from "react";
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, opts?: Record<string, unknown>) =>
      typeof opts?.defaultValue === "string" ? opts.defaultValue : key,
    i18n: { language: "zh-CN" },
  }),
}));

import TokenSavingsTrustPill, {
  TOKEN_TELEMETRY_PREF_KEY,
  readTokenTelemetryPreference,
  writeTokenTelemetryPreference,
} from "@/shared/ui/TokenSavingsTrustPill";
import { Dialog } from "@/shared/ui/Dialog";
import { ConfirmDialog, useConfirmDialog } from "@/components/ui/ConfirmDialog";
import Modal from "@/components/common/Modal";
import { buildOfflineInteractiveHtml } from "@/features/whiteboard/lib/offline-lecture-exporter";

const WEB_ROOT = path.resolve(__dirname, "../..");
const DT_SRC_ROOT = path.resolve(WEB_ROOT, "..");
const SOURCE_DIRS = ["app", "components", "features", "shared", "lib", "hooks"];

function walkSourceFiles(dir: string, out: string[] = []): string[] {
  if (!fs.existsSync(dir)) return out;
  for (const ent of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, ent.name);
    if (ent.isDirectory()) {
      if (ent.name === "node_modules" || ent.name === ".next") continue;
      walkSourceFiles(full, out);
    } else if (/\.(ts|tsx|js|jsx)$/.test(ent.name)) {
      out.push(full);
    }
  }
  return out;
}

describe("v1.4.2 Boost 8A Wave 2 — Copy Detox, Token Convergence & Tactile Polish", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  describe("1. TokenSavingsTrustPill hidden in learning surfaces by default", () => {
    it("renders nothing on surface='learning' until opted in via usage settings preference", () => {
      const { container } = render(
        <TokenSavingsTrustPill
          surface="learning"
          mode="cache_hit"
          cacheHitRatio={0.62}
          estimatedTokensSaved={820}
        />,
      );
      expect(container.innerHTML).toBe("");
      expect(readTokenTelemetryPreference()).toBe(false);

      act(() => {
        writeTokenTelemetryPreference(true);
      });
      expect(window.localStorage.getItem(TOKEN_TELEMETRY_PREF_KEY)).toBe("1");
      expect(screen.getByTestId("token-savings-trust-pill")).toBeInTheDocument();

      act(() => {
        writeTokenTelemetryPreference(false);
      });
      expect(screen.queryByTestId("token-savings-trust-pill")).toBeNull();
    });

    it("always renders on surface='settings' without self-praising calmFooter copy", () => {
      render(
        <TokenSavingsTrustPill
          surface="settings"
          mode="local_zero_token"
          engineLabel="SymPy"
        />,
      );
      const pill = screen.getByTestId("token-savings-trust-pill");
      expect(pill).toBeInTheDocument();

      fireEvent.click(screen.getByTestId("token-savings-trust-trigger"));
      const popover = screen.getByTestId("token-savings-trust-details");
      expect(popover.textContent).not.toContain("无消耗焦虑");
      expect(popover.textContent).not.toContain("no billing anxiety");
    });
  });

  describe("2. Dialog 100ms exit transition & reduced-motion immediate unmount", () => {
    it("transitions open -> closing (100ms, non-blocking) -> unmounted, and cancels if reopened", () => {
      vi.useFakeTimers();
      vi.spyOn(window, "matchMedia").mockImplementation(
        (query: string) =>
          ({
            matches: false,
            media: query,
            onchange: null,
            addListener: () => {},
            removeListener: () => {},
            addEventListener: () => {},
            removeEventListener: () => {},
            dispatchEvent: () => false,
          }) as MediaQueryList,
      );

      const onClose = vi.fn();
      const { rerender } = render(
        <Dialog open={true} onClose={onClose} title="Exit Test">
          <p>Dialog Body</p>
        </Dialog>,
      );

      const dialog = screen.getByRole("dialog");
      expect(dialog).toHaveAttribute("data-state", "open");

      // Closing enters 100ms exit phase with role removed and aria-hidden=true
      rerender(
        <Dialog open={false} onClose={onClose} title="Exit Test">
          <p>Dialog Body</p>
        </Dialog>,
      );
      expect(screen.queryByRole("dialog")).toBeNull();
      const closingLayer = document.querySelector('[data-dialog-layer][data-state="closing"]');
      expect(closingLayer).not.toBeNull();
      expect(closingLayer).toHaveAttribute("aria-hidden", "true");

      // Reopening mid-exit cancels unmount cleanly
      act(() => {
        vi.advanceTimersByTime(50);
      });
      rerender(
        <Dialog open={true} onClose={onClose} title="Exit Test">
          <p>Dialog Body</p>
        </Dialog>,
      );
      expect(screen.getByRole("dialog")).toHaveAttribute("data-state", "open");

      // Closing again and advancing full 100ms unmounts cleanly
      rerender(
        <Dialog open={false} onClose={onClose} title="Exit Test">
          <p>Dialog Body</p>
        </Dialog>,
      );
      act(() => {
        vi.advanceTimersByTime(110);
      });
      expect(document.querySelector("[data-dialog-layer]")).toBeNull();
    });

    it("unmounts immediately without exit delay under prefers-reduced-motion: reduce", () => {
      vi.useFakeTimers();
      vi.spyOn(window, "matchMedia").mockImplementation(
        (query: string) =>
          ({
            matches: query.includes("prefers-reduced-motion"),
            media: query,
            onchange: null,
            addListener: () => {},
            removeListener: () => {},
            addEventListener: () => {},
            removeEventListener: () => {},
            dispatchEvent: () => false,
          }) as MediaQueryList,
      );

      const { rerender } = render(
        <Dialog open={true} onClose={() => {}} title="Reduced Motion Test">
          <p>Body</p>
        </Dialog>,
      );
      expect(screen.getByRole("dialog")).toBeInTheDocument();

      rerender(
        <Dialog open={false} onClose={() => {}} title="Reduced Motion Test">
          <p>Body</p>
        </Dialog>,
      );
      expect(document.querySelector("[data-dialog-layer]")).toBeNull();
    });
  });

  describe("3. Restrained Academic Publishing Tokens & Exporter Polish", () => {
    it("converges DESIGN.md & design-tokens.css radii (12px outer / 8px control) and removes unused bounce-easing", () => {
      const designMd = fs.readFileSync(path.join(DT_SRC_ROOT, "DESIGN.md"), "utf8");
      const tokensCss = fs.readFileSync(path.join(WEB_ROOT, "app/design-tokens.css"), "utf8");
      const tailwindCfg = fs.readFileSync(path.join(WEB_ROOT, "tailwind.config.js"), "utf8");

      expect(tokensCss).toContain("--dt-radius-lg: 8px;");
      expect(tokensCss).toContain("--dt-radius-xl: 12px;");
      expect(tokensCss).toContain("--dt-radius-2xl: 12px;");

      expect(designMd).not.toContain("ease-spring");
      expect(tokensCss).not.toContain("--dt-ease-spring");
      expect(tailwindCfg).not.toContain("--dt-ease-spring");
    });

    it("removes decorative thick border-left on .pitfall in exported offline lecture HTML", () => {
      const html = buildOfflineInteractiveHtml({
        schema_version: 1,
        deck_id: "deck-1",
        path_id: "path-1",
        kp_id: "kp-1",
        source_mode: "offline_compiled",
        total_frames: 1,
        estimated_minutes: 3,
        frames: [
          {
            frame_id: "f1",
            frame_index: 0,
            lesson_phase: "p1_hook",
            keypoint_zh: "常见误区",
            narration: {
              tts_fallback_mode: "silent_timer",
              spoken_narration_zh: "",
              duration_ms: 0,
              captions: [],
            },
            blocks: [
              {
                id: "b1",
                kind: "board_markdown",
                tone: "pitfall",
                markdown: "Do not confuse P(A|B) with P(B|A).",
              },
            ],
          },
        ],
      });

      const pitfallRule = html.match(/\.pitfall\s*\{[^}]*\}/)?.[0] ?? "";
      expect(pitfallRule).not.toBe("");
      expect(pitfallRule).not.toContain("border-left:");
      expect(pitfallRule).toContain("border-radius: 12px");
    });
  });

  describe("4. Overlay Continuity & Universal Button Tactile Feedback", () => {
    it("wires directional transform-origin, AnchoredMenu on review more-tools, and universal 0.97 press scale", () => {
      const liquidCss = fs.readFileSync(path.join(WEB_ROOT, "app/liquid-controls.css"), "utf8");
      const surfacesCss = fs.readFileSync(path.join(WEB_ROOT, "app/workspace-surfaces.css"), "utf8");
      const globalsCss = fs.readFileSync(path.join(WEB_ROOT, "app/globals.css"), "utf8");
      const composerSrc = fs.readFileSync(
        path.join(WEB_ROOT, "components/chat/home/ChatComposer.tsx"),
        "utf8",
      );
      const reviewShellSrc = fs.readFileSync(
        path.join(WEB_ROOT, "features/review/components/ReviewWorkbenchShell.tsx"),
        "utf8",
      );

      expect(liquidCss).toContain(":where(button:");
      expect(liquidCss).toContain("scale: 0.97;");
      expect(liquidCss).toContain('[data-tactile="commit"]');

      expect(composerSrc).toContain('data-testid="composer-tuning-popover"');
      expect(composerSrc).toContain('data-side="top"');
      expect(composerSrc).toContain('data-align="end"');

      expect(globalsCss).toContain('.dt-popup-up[data-align="end"]');
      expect(surfacesCss).toContain('.dt-popover[data-align="end"]');
      expect(surfacesCss).toContain('.dt-starter-card[data-side="top"]');

      expect(reviewShellSrc).toContain("AnchoredMenu");
      expect(reviewShellSrc).toContain('testId="review-more-tools-menu"');
    });
  });

  describe("5. Whole-Codebase Wave 2 Clean-Sweep Invariants", () => {
    const prodFiles = SOURCE_DIRS.flatMap((d) => walkSourceFiles(path.join(WEB_ROOT, d)));

    it("has 0 native window.confirm() calls across production source code", () => {
      const hits: string[] = [];
      for (const f of prodFiles) {
        const lines = fs.readFileSync(f, "utf8").split(/\r?\n/);
        lines.forEach((l, i) => {
          const t = l.trim();
          if (t.startsWith("//") || t.startsWith("*")) return;
          if (/\bwindow\.confirm\s*\(/.test(l)) {
            hits.push(`${path.relative(WEB_ROOT, f)}:${i + 1}`);
          }
        });
      }
      expect(hits).toEqual([]);
    });

    it("has 0 transition-all utilities across production source code", () => {
      const hits: string[] = [];
      for (const f of prodFiles) {
        const lines = fs.readFileSync(f, "utf8").split(/\r?\n/);
        lines.forEach((l, i) => {
          const t = l.trim();
          if (t.startsWith("//") || t.startsWith("*")) return;
          if (/\btransition-all\b/.test(l)) {
            hits.push(`${path.relative(WEB_ROOT, f)}:${i + 1}`);
          }
        });
      }
      expect(hits).toEqual([]);
    });

    it("has 0 decorative Latin uppercase + tracking-* eyebrows in production code", () => {
      const UPPER_TRACK_RE =
        /\buppercase\b.*?\btracking-(?:wide|wider|widest|\[[^\]]+\])|\btracking-(?:wide|wider|widest|\[[^\]]+\]).*?\buppercase\b/;
      const hits: string[] = [];
      for (const f of prodFiles) {
        const lines = fs.readFileSync(f, "utf8").split(/\r?\n/);
        lines.forEach((l, i) => {
          const t = l.trim();
          if (t.startsWith("//") || t.startsWith("*") || t.startsWith("/*")) return;
          if (UPPER_TRACK_RE.test(l)) {
            hits.push(`${path.relative(WEB_ROOT, f)}:${i + 1}`);
          }
        });
      }
      expect(hits).toEqual([]);
    });

    it("has 0 hardcoded Tailwind palette colors across production source code", () => {
      const PALETTE_RE =
        /(?<![\w-])(?:(?:dark|hover|focus|focus-visible|active|group-hover|disabled|peer-checked|aria-selected|data-\[[^\]]+\]|sm|md|lg|xl|2xl):)*(?:bg|text|border|border-[trblxy]|ring|ring-offset|outline|fill|stroke|from|via|to|divide|accent|caret|decoration|placeholder|shadow)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose)-(?:50|100|200|300|400|500|600|700|800|900|950)(?:\/(?:\d{1,3}|\[[^\]]+\]))?(?![\w-])/;
      const hits: string[] = [];
      for (const f of prodFiles) {
        const lines = fs.readFileSync(f, "utf8").split(/\r?\n/);
        lines.forEach((l, i) => {
          if (PALETTE_RE.test(l)) {
            hits.push(`${path.relative(WEB_ROOT, f)}:${i + 1}`);
          }
        });
      }
      expect(hits).toEqual([]);
    });
  });

  describe("6. Copy Detox & Desktop Accuracy Invariants", () => {
    const zh = JSON.parse(
      fs.readFileSync(path.join(WEB_ROOT, "locales/zh/app.json"), "utf8"),
    ) as Record<string, string>;
    const en = JSON.parse(
      fs.readFileSync(path.join(WEB_ROOT, "locales/en/app.json"), "utf8"),
    ) as Record<string, string>;

    it("detoxes high-priority onboarding/review/token-pill copy and keeps usage setting keys in parity", () => {
      expect(zh["onboarding.step1Pill"]).toBe("");
      expect(zh["boost7c.tokenPill.calmFooter"]).toBe("");
      expect(zh["closedLoop.todayReviewStartAllBtn"]).toBe("开始复习");
      expect(zh["usage.learningTokenPillTitle"]).toBeTruthy();
      expect(en["usage.learningTokenPillTitle"]).toBeTruthy();
      expect(zh["usage.learningTokenPillDesc"]).toBeTruthy();
      expect(en["usage.learningTokenPillDesc"]).toBeTruthy();
    });

    it("removes desktop-breaking '仅保存在当前浏览器' and legacy DeepTutor/TARN brand strings", () => {
      const browserLeak = Object.entries(zh).filter(([, v]) =>
        v.includes("仅保存在当前浏览器"),
      );
      expect(browserLeak).toEqual([]);

      const UPSTREAM_ATTRIBUTION_KEYS = new Set([
        "about.upstreamCreditTitle",
        "about.upstreamCreditDescription",
        "e.g. HKUDS/DeepTutor",
      ]);
      const legacyBrandZh = Object.entries(zh).filter(
        ([k, v]) => !UPSTREAM_ATTRIBUTION_KEYS.has(k) && /\bDeepTutor\b|\bTARN\b/.test(v),
      );
      const legacyBrandEn = Object.entries(en).filter(
        ([k, v]) => !UPSTREAM_ATTRIBUTION_KEYS.has(k) && /\bDeepTutor\b|\bTARN\b/.test(v),
      );
      expect(legacyBrandZh).toEqual([]);
      expect(legacyBrandEn).toEqual([]);
    });
  });

  describe("7. Review Hardening — Overlay Stacking, Confirm Exit, Tailwind JIT & Motion Guards", () => {
    it("closes only ConfirmDialog on Escape when stacked over <Dialog> or nested inside <Modal>", () => {
      const onDialogClose = vi.fn();
      const onConfirmCancel = vi.fn();

      const { unmount } = render(
        <>
          <Dialog open={true} onClose={onDialogClose} title="Parent Dialog">
            <p>Parent content</p>
          </Dialog>
          <ConfirmDialog
            open={true}
            title="Confirm Delete"
            confirmLabel="Delete"
            tone="danger"
            onConfirm={vi.fn()}
            onCancel={onConfirmCancel}
          />
        </>,
      );

      expect(screen.getByRole("dialog")).toBeInTheDocument();
      expect(screen.getByRole("alertdialog")).toBeInTheDocument();

      fireEvent.keyDown(document, { key: "Escape" });
      expect(onConfirmCancel).toHaveBeenCalledTimes(1);
      expect(onDialogClose).not.toHaveBeenCalled();
      unmount();

      const onModalClose = vi.fn();
      const onNestedConfirmCancel = vi.fn();
      const nested = render(
        <Modal isOpen={true} onClose={onModalClose} title="Scope Modal">
          <p>Inside Modal</p>
          <ConfirmDialog
            open={true}
            title="Delete Scope"
            confirmLabel="Delete"
            tone="danger"
            onConfirm={vi.fn()}
            onCancel={onNestedConfirmCancel}
          />
        </Modal>,
      );

      const alertDialog = screen.getByRole("alertdialog");
      fireEvent.keyDown(alertDialog, { key: "Escape" });
      expect(onNestedConfirmCancel).toHaveBeenCalledTimes(1);
      expect(onModalClose).not.toHaveBeenCalled();
      nested.unmount();
    });

    it("plays 100ms exit transition in useConfirmDialog() and resolves false if unmounted mid-flight", async () => {
      vi.useFakeTimers();
      vi.spyOn(window, "matchMedia").mockImplementation(
        (query: string) =>
          ({
            matches: false,
            media: query,
            onchange: null,
            addListener: () => {},
            removeListener: () => {},
            addEventListener: () => {},
            removeEventListener: () => {},
            dispatchEvent: () => false,
          }) as MediaQueryList,
      );

      let resolvePromise: Promise<boolean> | null = null;
      function Harness() {
        const { confirm, dialog } = useConfirmDialog();
        return (
          <>
            <button
              type="button"
              data-testid="open-confirm-btn"
              onClick={() => {
                resolvePromise = confirm({
                  title: "Delete item",
                  confirmLabel: "Delete",
                  tone: "danger",
                });
              }}
            >
              Open
            </button>
            {dialog}
          </>
        );
      }

      const { unmount } = render(<Harness />);
      fireEvent.click(screen.getByTestId("open-confirm-btn"));
      expect(screen.getByRole("alertdialog")).toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(await resolvePromise).toBe(false);

      // Immediately removes alertdialog semantics while playing 100ms closing animation
      expect(screen.queryByRole("alertdialog")).toBeNull();
      const closingLayer = document.querySelector('[data-dialog-layer][data-state="closing"]');
      expect(closingLayer).not.toBeNull();
      expect(closingLayer).toHaveAttribute("aria-hidden", "true");

      act(() => {
        vi.advanceTimersByTime(110);
      });
      expect(document.querySelector("[data-dialog-layer]")).toBeNull();

      // Reopen and unmount mid-flight -> pending promise settles cleanly to false
      fireEvent.click(screen.getByTestId("open-confirm-btn"));
      const pendingWhileUnmounting = resolvePromise;
      unmount();
      expect(await pendingWhileUnmounting).toBe(false);
    });

    it("guards CommandPalette exit mount, reduced-motion closing overrides, tactile exclusions, and Tailwind JIT scanning", () => {
      const shellSrc = fs.readFileSync(
        path.join(WEB_ROOT, "features/ui-layout/classic/ClassicSidebarShell.tsx"),
        "utf8",
      );
      const surfacesCss = fs.readFileSync(
        path.join(WEB_ROOT, "app/workspace-surfaces.css"),
        "utf8",
      );
      const globalsCss = fs.readFileSync(path.join(WEB_ROOT, "app/globals.css"), "utf8");
      const liquidCss = fs.readFileSync(path.join(WEB_ROOT, "app/liquid-controls.css"), "utf8");
      const tailwindCfg = fs.readFileSync(path.join(WEB_ROOT, "tailwind.config.js"), "utf8");
      const welcomeSrc = fs.readFileSync(
        path.join(WEB_ROOT, "features/chat/components/ChatWelcomeStage.tsx"),
        "utf8",
      );

      // CommandPalette stays mounted after first open so 100ms exit transition actually plays
      expect(shellSrc).toContain("<CommandPalette");
      expect(shellSrc).toContain("open={paletteOpen}");
      expect(shellSrc).not.toContain("{!bodySlot && paletteOpen ? (\n          <CommandPalette");

      // Reduced motion covers closing palette and overlay/pop animations
      expect(surfacesCss).toContain('.dt-palette[data-state="closing"]');
      expect(surfacesCss).toContain('.dt-palette-backdrop[data-state="closing"]');
      expect(globalsCss).toContain(".animate-overlay-in");
      expect(globalsCss).toContain(".animate-pop-in");

      // Tactile 0.97 press excludes pet perch, switches, and custom transform buttons; animates scale on transition-colors buttons
      expect(liquidCss).toContain("[data-composer-pet-perch]");
      expect(liquidCss).toContain('[data-liquid-control="switch"]');
      expect(liquidCss).toContain(".dt-new-conversation");
      expect(liquidCss).toContain("button.transition-colors");

      // Tailwind scans lib/ token files and binds rounded-2xl to 12px outer radius token
      expect(tailwindCfg).toContain("./lib/doc-attachments.ts");
      expect(tailwindCfg).toContain("./lib/notebook-selection-types.ts");
      expect(tailwindCfg).toContain("./lib/question-bank-answers.ts");
      expect(tailwindCfg).toContain("'2xl': 'var(--dt-radius-2xl)'");

      // Home welcome stage does not stack extra AmbientAutopilotStrip
      expect(welcomeSrc).not.toContain("AmbientAutopilotStrip");
    });
  });
});

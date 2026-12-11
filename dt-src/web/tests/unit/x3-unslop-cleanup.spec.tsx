import fs from "node:fs";
import path from "node:path";
import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { SetupCredentialCard } from "@/components/chat/home/SetupCredentialCard";
import { learningSurface } from "@/components/learning/surfaces";
import NotebookRecordRow from "@/components/notebook/NotebookRecordRow";
import QuizConfigPanel from "@/components/quiz/QuizConfigPanel";
import { SETTINGS_CATEGORIES } from "@/features/settings/navigation/settings-nav";
import { docIconFor } from "@/lib/doc-attachments";
import {
  resolveProgressionSummary,
  type MomentumState,
} from "@/lib/feedback-experience";
import type { NotebookRecordItem } from "@/lib/notebook-api";
import { getTypeColor } from "@/lib/notebook-selection-types";
import type { DeepQuestionFormConfig } from "@/lib/quiz-types";

const WEB_ROOT = process.cwd();

const PURPLE_PALETTE_RE =
  /\b(?:bg|text|border|ring|fill|stroke|from|via|to|divide|outline|shadow)-(?:violet|indigo|purple|fuchsia)-\d{2,3}\b/;
const AI_SLOP_COPY_RE =
  /\b(?:unlock your|supercharge your|revolutionize|game[- ]changing|seamless(?:ly)? unlock|next[- ]gen AI|elevate your learning)\b/i;

function readWebSource(relPath: string): string {
  return fs.readFileSync(path.join(WEB_ROOT, relPath), "utf8");
}

describe("X3 Track T4 unslop cleanup & emblem preservation", () => {
  const cleanedFiles = [
    "components/learning/surfaces.ts",
    "components/notebook/NotebookRecordRow.tsx",
    "components/quiz/QuizConfigPanel.tsx",
    "components/reading/ReadingConceptMapModal.tsx",
    "features/settings/navigation/settings-nav.ts",
    "lib/doc-attachments.ts",
    "lib/notebook-selection-types.ts",
    "components/chat/home/SetupCredentialCard.tsx",
    "features/chat/messages/ChatMessageList.tsx",
    "lib/feedback-experience.ts",
  ] as const;

  it("removes all purple/indigo/violet/fuchsia classes, raw UI chrome emojis, and AI-slop copy across the 10 cleaned targets", () => {
    for (const relPath of cleanedFiles) {
      const src = readWebSource(relPath);
      expect(src, `${relPath} must not contain U1 purple/indigo classes`).not.toMatch(
        PURPLE_PALETTE_RE,
      );
      expect(src, `${relPath} must not contain U4 AI-slop copy`).not.toMatch(
        AI_SLOP_COPY_RE,
      );
      expect(src, `${relPath} must not contain raw ⚡/🌐/🔑 UI chrome`).not.toMatch(
        /[\u26A1\u{1F310}\u{1F511}]/u,
      );
    }
  });

  it("1. learning/surfaces.ts uses warm-paper semantic tokens for practice surface", () => {
    const practice = learningSurface("practice");
    expect(practice.accent).toBe(
      "bg-[var(--accent)] text-[var(--accent-foreground)]",
    );
    expect(practice.accent).not.toContain("dark:");
  });

  it("2. NotebookRecordRow renders tutorbot badge with warm-paper semantic tokens", () => {
    const record: NotebookRecordItem = {
      id: "rec-1",
      type: "tutorbot",
      title: "Linear Algebra Partner Review",
      user_query: "Explain eigenvalues",
      output: "An eigenvalue satisfies Av = λv.",
      created_at: 1700000000,
    };
    const { container } = render(
      <NotebookRecordRow
        record={record}
        notebooks={[]}
        currentNotebookId="nb-1"
        expanded={false}
        onToggle={vi.fn()}
        onEdit={vi.fn(async () => undefined)}
        onDelete={vi.fn(async () => undefined)}
        onRelocate={vi.fn(async () => undefined)}
        onOpenSession={vi.fn()}
      />,
    );

    const badge = container.querySelector("button span.inline-flex");
    expect(badge).not.toBeNull();
    expect(badge?.className).toContain("bg-[var(--accent)]");
    expect(badge?.className).toContain("text-[var(--accent-foreground)]");
    expect(badge?.className).not.toMatch(/violet|dark:/);
  });

  it("3. QuizConfigPanel uses var(--primary) for short_answer ratio bar and legend dot", () => {
    const config: DeepQuestionFormConfig = {
      mode: "custom",
      topic: "Calculus",
      num_questions: 4,
      difficulty: "medium",
      question_types: ["choice", "short_answer"],
      per_type_counts: { choice: 2, short_answer: 2 },
      paper_path: "",
      max_questions: 10,
    };

    const { container } = render(
      <QuizConfigPanel
        value={config}
        onChange={vi.fn()}
        uploadedPdf={null}
        onUploadPdf={vi.fn()}
      />,
    );

    const primaryBars = container.querySelectorAll(".bg-\\[var\\(--primary\\)\\]");
    expect(primaryBars.length).toBeGreaterThanOrEqual(2);
    expect(container.innerHTML).not.toContain("bg-violet-");
  });

  it("4. ReadingConceptMapModal uses warm-paper warning tokens for occlusion badges", () => {
    const src = readWebSource("components/reading/ReadingConceptMapModal.tsx");
    expect(src).toContain(
      '<span className="inline-flex items-center gap-1 text-[var(--warning-foreground)]">',
    );
    expect(src).toContain(
      'className="inline-flex items-center gap-0.5 rounded-md bg-[var(--warning-surface)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--warning-foreground)]"',
    );
    expect(src).not.toMatch(/text-indigo-|bg-indigo-/);
  });

  it("5. settings-nav.ts starters leaf uses warm-paper semantic tile token", () => {
    const chatCat = SETTINGS_CATEGORIES.find((cat) => cat.key === "chat");
    const starters = chatCat?.children?.find((leaf) => leaf.key === "starters");
    expect(starters?.tile).toBe("bg-[var(--accent)] text-[var(--primary)]");
    expect(starters?.tile).not.toContain("dark:");
  });

  it("6. doc-attachments.ts returns primary token tint for code files", () => {
    const spec = docIconFor("solver.ts");
    expect(spec.tint).toBe("text-[var(--primary)]");
    expect(spec.label).toBe("TS");
  });

  it("7. notebook-selection-types.ts getTypeColor('question') uses warm-paper tokens", () => {
    expect(getTypeColor("question")).toBe(
      "bg-[var(--accent)] text-[var(--accent-foreground)] border-[var(--border)]",
    );
  });

  it("8. SetupCredentialCard renders KeyRound Lucide icon and var(--shadow-subtle)", () => {
    const { container } = render(
      <SetupCredentialCard
        data={{
          service: "openai",
          label: "OpenAI",
          settingsPath: "/settings/llm",
          reason: "Enter your provider API key in Settings.",
        }}
      />,
    );

    const card = container.firstElementChild;
    expect(card?.className).toContain("shadow-[var(--shadow-subtle)]");
    expect(card?.className).not.toContain("rgba(");
    expect(container.textContent).not.toContain("🔑");
    const iconSvg = container.querySelector('svg[aria-hidden="true"]');
    expect(iconSvg).not.toBeNull();
    expect(screen.getByText("This step needs credentials")).toBeInTheDocument();
  });

  it("9. ChatMessageList.tsx recovery actions use Zap/Globe/KeyRound Lucide icons and clean labels", () => {
    const src = readWebSource("features/chat/messages/ChatMessageList.tsx");
    expect(src).toContain("<Zap size={12} aria-hidden=\"true\" />");
    expect(src).toContain("<Globe size={12} aria-hidden=\"true\" />");
    expect(src).toContain("<KeyRound size={12} aria-hidden=\"true\" />");
    expect(src).toContain('t("Use direct & retry", { defaultValue: "设为直连并重试" })');
    expect(src).toContain(
      't("Use local proxy & retry", { defaultValue: "一键连本机代理重试" })',
    );
    expect(src).toContain('t("Update API key", { defaultValue: "原地去换 API Key" })');
  });

  it("10. feedback-experience.ts uses clean copy instead of 'unlock your'", () => {
    const momentum: MomentumState = {
      comboCount: 0,
      shieldAvailable: false,
      momentumTotal: 0,
      redeemedBounties: 0,
    };
    const summary = resolveProgressionSummary(momentum);
    const levelOne = summary.tiers.find((tier) => tier.level === 1);
    expect(levelOne?.rewardDescEn).toContain("open your first showcase slot");
    expect(levelOne?.rewardDescEn.toLowerCase()).not.toContain("unlock your");
  });

  it("preserves backend-stored emblem data keys in TopicWizardSteps.tsx and CreateTopicWizard.tsx", () => {
    const stepsSrc = readWebSource("components/space/learning/TopicWizardSteps.tsx");
    const wizardSrc = readWebSource("components/space/learning/CreateTopicWizard.tsx");

    for (const emblem of ["🧭", "🏔️", "🌿", "🔭", "🧪", "🧠", "📐", "🌌"]) {
      expect(stepsSrc).toContain(`'${emblem}'`);
    }
    expect(wizardSrc).toContain('useState("🧭")');
  });
});

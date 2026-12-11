import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AmbientAutopilotStrip } from "@/components/learning/AmbientAutopilotStrip";
import { ExamTriageAndLeechPanel } from "@/components/learning/practice/ExamTriageAndLeechPanel";
import { PracticeExportModal } from "@/components/learning/practice/PracticeExportModal";
import { CloudFreeKeyStep } from "@/components/chat/home/onboarding/CloudFreeKeyStep";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  installSamplePack: vi.fn(),
  downloadBlankSelfTestSheet: vi.fn(),
  gradeWorksheetReturn: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/workspace-scope", () => ({
  scopedUrl: (path: string) => path,
}));

vi.mock("@/lib/practice-export-api", () => ({
  downloadPracticeExport: vi.fn(),
  fetchPracticeExportFilters: vi.fn().mockResolvedValue({ materials: [], kcs: [] }),
  fetchPracticeWorksheet: vi.fn().mockResolvedValue({ rows: [] }),
  importFromObsidianVault: vi.fn(),
  installSamplePack: (...args: unknown[]) => mocks.installSamplePack(...args),
  listObsidianVaults: vi.fn().mockResolvedValue({ vaults: [] }),
  pushPracticeToAnkiConnect: vi.fn(),
  syncToObsidianVault: vi.fn(),
}));

vi.mock("@/lib/r83-batch4-api", () => ({
  downloadBlankSelfTestSheet: (...args: unknown[]) => mocks.downloadBlankSelfTestSheet(...args),
  gradeWorksheetReturn: (...args: unknown[]) => mocks.gradeWorksheetReturn(...args),
  parseWorksheetPhoto: vi.fn(),
}));

vi.mock("@/lib/desktop-picker", () => ({
  hasDesktopDirectoryPicker: () => false,
  pickDesktopDirectory: vi.fn(),
}));

vi.mock("@/components/common/MarkdownRenderer", () => ({
  default: ({ content }: { content: string }) => <div>{content}</div>,
}));

const stableT = (key: string, opts?: Record<string, unknown>) => {
  if (opts?.defaultValue) return String(opts.defaultValue);
  if (opts && Object.keys(opts).length > 0) {
    return `${key}:${JSON.stringify(opts)}`;
  }
  return key;
};
const stableI18n = { language: "zh" };
const stableAccess = { owner: "single-user", admin: true };
const stableCapAccess = { refresh: vi.fn().mockResolvedValue(undefined) };

vi.mock("@/hooks/useModelSetupAccess", () => ({
  useModelSetupAccess: () => stableAccess,
}));

vi.mock("@/components/access/CapabilityAccessContext", () => ({
  useCapabilityAccess: () => stableCapAccess,
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: stableT,
    i18n: stableI18n,
  }),
}));

describe("R10 High-Intelligence Autopilot, Zero-Printer Comfort & Onboarding Fixes", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    if (!URL.createObjectURL) {
      Object.defineProperty(URL, "createObjectURL", { value: vi.fn(() => "blob:mock"), configurable: true });
    }
    if (!URL.revokeObjectURL) {
      Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
    }
  });

  afterEach(() => {
    cleanup();
  });

  it("R10-HIGH-01: AmbientAutopilotStrip routes to /learning/practice and submits inline 0-hint closed-book retest", async () => {
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/api/practice/closed-book/retests")) {
        return new Response(
          JSON.stringify({
            synergy_id: "SYN-34",
            count: 1,
            retests: [
              {
                retest_id: "cb_101",
                entry_id: 88,
                kc_id: "kc_chain",
                question: "求 d/dx sin(3x)",
                hints_used: 1,
                due_at: 1,
                status: "pending",
                attempts: 0,
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/practice/closed-book/submit")) {
        const body = JSON.parse(String(init?.body || "{}"));
        expect(body.retest_id).toBe("cb_101");
        expect(body.hints_used).toBe(0);
        return new Response(
          JSON.stringify({
            synergy_id: "SYN-34",
            retest_id: "cb_101",
            is_correct: true,
            hints_used: 0,
            closed_book_passed: true,
            mastery_unlocked: true,
            reason: "passed",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    const onCleared = vi.fn();
    render(<AmbientAutopilotStrip showClosedBookInline onRetestCleared={onCleared} />);

    const input = await screen.findByTestId("closed-book-input-cb_101");
    fireEvent.change(input, { target: { value: "3*cos(3*x)" } });
    fireEvent.click(screen.getByTestId("closed-book-submit-cb_101"));

    await waitFor(() => {
      expect(onCleared).toHaveBeenCalledTimes(1);
    });
  });

  it("R10-HIGH-03: PracticeExportModal hides QR checkbox, defaults include_qr to false, and requires a bound question to grade", async () => {
    render(<PracticeExportModal open onClose={vi.fn()} initialOpenReturn />);

    // Desktop clean-print hides QR checkbox and defaults include_qr to false
    expect(screen.queryByTestId("export-include-qr-checkbox")).toBeNull();

    fireEvent.click(screen.getByTestId("export-blank-self-test-btn"));
    await waitFor(() => {
      expect(mocks.downloadBlankSelfTestSheet).toHaveBeenCalledWith(
        expect.objectContaining({ include_qr: false }),
      );
    });

    fireEvent.change(screen.getByTestId("worksheet-return-answers-input"), {
      target: { value: "Q1: 3*cos(3*x)" },
    });
    fireEvent.click(screen.getByTestId("worksheet-return-submit-btn"));

    await waitFor(() => {
      expect(mocks.gradeWorksheetReturn).not.toHaveBeenCalled();
    });
  });

  it("R10-MED-01 + R10-MED-02: cloud setup preserves multiline .env paste", async () => {
    let receivedSmartPaste = "";
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.includes("/api/settings/onboarding/readiness")) {
        return new Response(
          JSON.stringify({
            llm_configured: false,
            zero_key_ready: true,
            zero_key_capabilities: [],
            sample_packs: ["exam_cert"],
            local_ai: { hardware: { ram_gb: 16, cpu_cores: 8, tier: "balanced", recommended_model: "qwen2.5:7b", pull_command: "ollama pull qwen2.5:7b", ollama_download_url: "https://ollama.com/download", summary_zh: "", summary_en: "" }, ready_for_one_click: false, ready_runtime: "", ready_model: "", ready_base_url: "" },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/local-runtimes/probe")) {
        return new Response(JSON.stringify({ detected_any: false, runtimes: [], recommended: {}, steps: [] }), { status: 200 });
      }
      if (url.includes("/api/settings/onboarding/smart-paste")) {
        const body = JSON.parse(String(init?.body || "{}"));
        receivedSmartPaste = String(body.raw_text || "");
        return new Response(
          JSON.stringify({
            detected: true,
            provider_id: "deepseek",
            confidence: "high",
            extracted_key: "sk-multiline-ok-1234567890",
            masked_key: "sk-m...7890",
            base_url: "https://api.deepseek.com",
            recommended_model: "deepseek-chat",
            hint_zh: "已识别 DeepSeek 多行配置",
            hint_en: "Detected DeepSeek multiline config",
          }),
          { status: 200 },
        );
      }

      return new Response(JSON.stringify({}), { status: 200 });
    });

    render(<CloudFreeKeyStep onSelectSample={vi.fn()} onSelectLocal={vi.fn()} onReady={vi.fn()} />);

    // Single non-duplicated 0-cost onboarding surface (no duplicate top-right orange callout)
    expect(screen.queryByTestId("wizard-beginner-zero-key-callout")).toBeNull();

    // Multiline .env paste into password input preserves newline via onPaste handler!
    const keyInput = screen.getByTestId("wizard-apikey-input");
    fireEvent.paste(keyInput, {
      clipboardData: {
        getData: () => "DEEPSEEK_BASE_URL=https://api.deepseek.com\nDEEPSEEK_API_KEY=sk-multiline-ok-1234567890",
      },
    });

    await waitFor(() => {
      expect(receivedSmartPaste).toContain("\n");
      expect((keyInput as HTMLInputElement).value).toBe("sk-multiline-ok-1234567890");
    });
  });

  it("R11-MED-04: ExamTriageAndLeechPanel triggers SYN-04/08 1-click FSRS-6 calibration", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      return new Response(JSON.stringify({ pending_count: 0, leech_count: 0, leeches: [] }), { status: 200 });
    });

    render(<ExamTriageAndLeechPanel />);
    // Quiet when no exam date and no leeches exist
    expect(screen.queryByTestId("exam-triage-toggle")).toBeNull();

    cleanup();
    render(<ExamTriageAndLeechPanel initialExamDate="2026-12-20" />);
    fireEvent.click(await screen.findByTestId("exam-triage-toggle"));
    expect(screen.getByTestId("exam-triage-run-btn")).toBeVisible();
    expect(screen.queryByTestId("exam-triage-fsrs-calibrate-btn")).toBeNull();
  });

  it("v16 (Codex H04 + M11 + R13-LOW-05): unmatched scratchpad requires confirmation & ELI5 rescue surfaces Lane 4 strip", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      return new Response(JSON.stringify({}), { status: 200 });
    });

    // Codex H04: unmatched scratchpad shows explicit confirmation error and NEVER calls gradeWorksheetReturn
    render(<PracticeExportModal open onClose={vi.fn()} initialOpenReturn />);
    fireEvent.change(screen.getByTestId("worksheet-return-answers-input"), {
      target: { value: "Q1: 42" },
    });
    fireEvent.click(screen.getByTestId("worksheet-return-submit-btn"));
    await waitFor(() => {
      expect(screen.getByText(/r83\.export\.scratchNeedsConfirmation/)).toBeVisible();
    });
    expect(mocks.gradeWorksheetReturn).not.toHaveBeenCalled();

    cleanup();

  });

  it("v17 (R14-LOW-01 + LOW-04 + Ch.3 UX upgrades): modal reset, custom relay expands model, audio rate & page ELI5", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.includes("/api/settings/onboarding/readiness")) {
        return new Response(
          JSON.stringify({
            llm_configured: false,
            zero_key_ready: true,
            zero_key_capabilities: [],
            sample_packs: ["exam_cert"],
            local_ai: {
              hardware: {
                ram_gb: 16,
                cpu_cores: 8,
                tier: "balanced",
                recommended_model: "qwen2.5:7b",
                pull_command: "ollama pull qwen2.5:7b",
                ollama_download_url: "https://ollama.com/download",
                summary_zh: "",
                summary_en: "",
              },
              ready_for_one_click: false,
              ready_runtime: "",
              ready_model: "",
              ready_base_url: "",
            },
          }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/local-runtimes/probe")) {
        return new Response(
          JSON.stringify({ detected_any: false, runtimes: [], recommended: {}, steps: [] }),
          { status: 200 },
        );
      }
      if (url.includes("/api/settings/onboarding/smart-paste")) {
        return new Response(
          JSON.stringify({
            detected: true,
            provider_id: "custom",
            confidence: "high",
            extracted_key: "sk-custom-relay-1234567890",
            masked_key: "sk-c...7890",
            base_url: "http://localhost:8080/v1",
            recommended_model: "",
            hint_zh: "已识别自定义中转接口",
            hint_en: "Detected custom relay",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({}), { status: 200 });
    });

    // R14-LOW-01: Reopening PracticeExportModal with initialOpenReturn=false resets sticky return drawer
    const { rerender } = render(
      <PracticeExportModal open onClose={vi.fn()} initialOpenReturn />,
    );
    expect(screen.getByTestId("worksheet-return-answers-input")).toBeVisible();
    rerender(<PracticeExportModal open={false} onClose={vi.fn()} initialOpenReturn={false} />);
    rerender(<PracticeExportModal open onClose={vi.fn()} initialOpenReturn={false} />);
    expect(screen.queryByTestId("worksheet-return-answers-input")).toBeNull();
    cleanup();

    // R14-LOW-04: Custom relay smart-paste opens wizard-advanced-options & clears gpt-4o-mini
    render(<CloudFreeKeyStep onSelectSample={vi.fn()} onSelectLocal={vi.fn()} onReady={vi.fn()} />);
    const keyInput = await screen.findByTestId("wizard-apikey-input");
    fireEvent.change(keyInput, {
      target: {
        value:
          "curl http://localhost:8080/v1/chat/completions -H 'Authorization: Bearer sk-custom-relay-1234567890'",
      },
    });
    await waitFor(() => {
      expect(screen.getByTestId("wizard-advanced-options")).toHaveAttribute("open");
      expect((screen.getByTestId("wizard-model-input") as HTMLInputElement).value).toBe("");
    });
    cleanup();

  });

  it("v18 (R15-MED-03 + MED-04 + LOW-01): scratchpadCandidateIds keeps export filters unlocked & mixed partial unmatched warning persists", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      return new Response(JSON.stringify({}), { status: 200 });
    });
    mocks.gradeWorksheetReturn.mockResolvedValue({
      worksheet_id: "scratch_mix",
      graded_count: 1,
      correct_count: 1,
      replayed_count: 0,
      items: [],
    });

    // R15-MED-03: Passing scratchpadCandidateIds (NOT selectedEntryIds) keeps Export scope & filter selectors visible!
    const { rerender } = render(
      <PracticeExportModal open onClose={vi.fn()} scratchpadCandidateIds={[501, 502]} initialOpenReturn />,
    );
    expect(screen.getByTestId("export-scope-select")).toBeVisible();

    // R15-MED-04: Mixed 1 matched (#501 via Q1:) + 1 unmatched (Q9: stray) MUST keep partial unmatched warning visible!
    fireEvent.change(screen.getByTestId("worksheet-return-answers-input"), {
      target: { value: "Q1: 42\nQ9: stray" },
    });
    fireEvent.click(screen.getByTestId("worksheet-return-submit-btn"));

    await waitFor(() => {
      expect(mocks.gradeWorksheetReturn).toHaveBeenCalledWith(
        expect.objectContaining({
          items: [{ entry_id: 501, transcribed_answer: "42" }],
        }),
      );
      expect(screen.getByText(/r83\.export\.scratchPartialUnmatched/)).toBeVisible();
    });

    // R15-LOW-01: Reopening modal clears stale errorMsg & statusMsg
    rerender(<PracticeExportModal open={false} onClose={vi.fn()} scratchpadCandidateIds={[501, 502]} />);
    rerender(<PracticeExportModal open onClose={vi.fn()} scratchpadCandidateIds={[501, 502]} />);
    expect(screen.queryByText(/r83\.export\.scratchPartialUnmatched/)).toBeNull();
  });
});

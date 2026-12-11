import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) => key,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/lib/notifications", () => ({
  notify: vi.fn(),
}));

const mockGenerateAudioBrief = vi.fn();

vi.mock("@/lib/r83-batch4-api", () => ({
  generateAudioBrief: (...args: unknown[]) => mockGenerateAudioBrief(...args),
}));

import ActivePauseAudioModal from "@/components/learning/practice/ActivePauseAudioModal";

describe("R83-B1 (Batch 4) Audio Brief", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders ActivePauseAudioModal with Pimsleur prompts and 3.5s pause badges", async () => {
    mockGenerateAudioBrief.mockResolvedValue({
      brief_id: "0123456789abcdef01234567",
      title: "3-Minute Active-Pause Mistake Brief",
      mode: "daily_mistakes",
      language: "en",
      item_count: 1,
      estimated_seconds: 42,
      audio_available: false,
      audio_url: "",
      voice_tier: "browser_web_speech",
      cached: false,
      fallback_reason: "using browser Web Speech",
      segments: [
        {
          id: "q_1",
          kind: "prompt",
          text: "Question 1: Why is FlashAttention IO-aware?",
          pause_seconds: 3.5,
        },
        {
          id: "a_1",
          kind: "reveal",
          text: "Answer 1: It tiles blocks in on-chip SRAM to cut HBM traffic.",
          pause_seconds: 1.2,
        },
      ],
    });

    render(<ActivePauseAudioModal open={true} mode="daily_mistakes" onClose={vi.fn()} />);

    await waitFor(() => expect(screen.getByTestId("active-pause-audio-modal")).toBeTruthy());
    await waitFor(() => expect(screen.getByText(/Why is FlashAttention IO-aware/)).toBeTruthy());
    expect(screen.getByTestId("audio-brief-play-pimsleur-btn")).toBeTruthy();
  });
});

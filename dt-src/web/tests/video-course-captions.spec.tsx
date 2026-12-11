import React from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { VideoCourseTools } from "@/components/reading/workspace/VideoCourseTools";

const api = vi.hoisted(() => ({ getChineseTrack: vi.fn(), getVideoSeries: vi.fn() }));
vi.mock("@/lib/reading-workspace-api", () => ({ ...api, openVideoStudy: vi.fn() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));
vi.mock("@/hooks/useVideoLearningText", () => ({ useVideoLearningText: () => (key: string) => key }));

const props = { id: "lesson", video: "JGeTcRfKgBo", revision: 1, locator: 2, time: 25, source: "English speech" };
const empty = { status: "translation_available", cues: [], translations: {} };

beforeEach(() => {
  api.getVideoSeries.mockResolvedValue({ id: "", items: [] });
  api.getChineseTrack.mockReset();
});
afterEach(cleanup);

it("waits for opt-in and only retries a failed paid batch on the explicit retry button", async () => {
  api.getChineseTrack
    .mockResolvedValueOnce(empty)
    .mockResolvedValueOnce({ ...empty, status: "retry_required" })
    .mockResolvedValueOnce({ ...empty, status: "ready", translations: { "2": "条件概率" } });
  render(<VideoCourseTools {...props} />);
  const enable = await screen.findByRole("button", { name: "enable_paid_captions" });
  expect(api.getChineseTrack).toHaveBeenCalledTimes(1);
  fireEvent.click(enable);
  const retry = await screen.findByRole("button", { name: "retry" });
  expect(api.getChineseTrack).toHaveBeenCalledTimes(2);
  expect(api.getChineseTrack).toHaveBeenNthCalledWith(2, "lesson", 1, 2, true, undefined, false);
  fireEvent.click(retry);
  expect(await screen.findByText("条件概率")).toBeTruthy();
  expect(api.getChineseTrack).toHaveBeenCalledTimes(3);
  expect(api.getChineseTrack).toHaveBeenNthCalledWith(3, "lesson", 1, 2, true, undefined, true);
});

it("offers transcription when no source subtitles exist", async () => {
  api.getChineseTrack.mockResolvedValue({ ...empty, status: "transcription_required" });
  render(<VideoCourseTools {...props} />);
  expect(await screen.findByText("caption_needs_transcript")).toBeTruthy();
  expect(screen.queryByRole("button", { name: "enable_paid_captions" })).toBeNull();
  expect(api.getChineseTrack).toHaveBeenCalledTimes(1);
});

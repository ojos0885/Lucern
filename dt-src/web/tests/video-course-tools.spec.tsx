import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { VideoCourseTools } from "@/components/reading/workspace/VideoCourseTools";
import videoSeriesFixtures from "@/contracts/examples/video-series.json";

const mock = vi.hoisted(() => ({
  getVideoSeries: vi.fn(),
  getChineseTrack: vi.fn(),
  openVideoStudy: vi.fn(),
  push: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: mock.push }),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({ i18n: { language: "zh" } }),
}));

vi.mock("@/lib/reading-workspace-api", () => ({
  getVideoSeries: mock.getVideoSeries,
  getChineseTrack: mock.getChineseTrack,
  openVideoStudy: mock.openVideoStudy,
}));

const FIXTURES = ("cases" in videoSeriesFixtures
  ? (videoSeriesFixtures as unknown as { cases: Record<string, unknown> }).cases
  : videoSeriesFixtures) as Record<string, unknown>;

beforeEach(() => {
  mock.getVideoSeries.mockReset();
  mock.getChineseTrack.mockReset().mockResolvedValue({ cues: [{ start: 0, end: 10, text: "中文测试" }], translations: {} });
  mock.openVideoStudy.mockReset().mockResolvedValue("mat-next");
  mock.push.mockReset();
  window.history.replaceState(null, "", "/learning/reading/ws?material=m1&list=PL_TEST");
});

afterEach(() => {
  cleanup();
});

describe("VideoCourseTools (V02 B03 series contract)", () => {
  it("renders private/deleted/duplicate badges and scrolls the active lesson into view when opened", async () => {
    const fixture = FIXTURES.complete_with_private_and_duplicate as {
      items: Array<{ id: string; available: boolean; unavailable_reason?: string | null; duplicate_of?: number | null }>;
    };
    const scrollIntoView = vi.fn();
    Element.prototype.scrollIntoView = scrollIntoView;
    const activeLessonId = fixture.items.find((row) => row.available)?.id ?? "v1";

    mock.getVideoSeries.mockResolvedValue(fixture);
    render(
      <VideoCourseTools
        id="mat-1"
        video={activeLessonId}
        revision={1}
        locator={1}
        time={1}
        source="Linear algebra"
      />,
    );

    const toggle = await screen.findByRole("button", { name: /课程选集/ });
    await waitFor(() => expect(toggle).toHaveTextContent(String(fixture.items.length)));
    fireEvent.click(toggle);

    const current = screen.getByRole("button", { current: true });
    expect(current).toBeDisabled();
    expect(scrollIntoView).toHaveBeenCalled();

    if (fixture.items.some((r) => r.unavailable_reason === "private")) {
      expect(screen.getByText("私享")).toBeInTheDocument();
    }
    if (fixture.items.some((r) => r.duplicate_of != null)) {
      expect(screen.getByText(/与第 \d+ 讲重复/)).toBeInTheDocument();
    }
  });

  it("shows expected/received progress on partial series and unknown-total feedback", async () => {
    mock.getVideoSeries.mockResolvedValueOnce(FIXTURES.only_first_page);
    const first = render(
      <VideoCourseTools id="mat-1" video="v1" revision={1} locator={1} time={0} source="" />,
    );
    const toggle1 = await screen.findByRole("button", { name: /课程选集/ });
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalled());
    fireEvent.click(toggle1);
    expect(screen.getByText(/已读取 \d+ \/ \d+ 讲/)).toBeInTheDocument();
    first.unmount();

    mock.getVideoSeries.mockResolvedValueOnce(FIXTURES.unknown_total);
    render(<VideoCourseTools id="mat-1" video="v1" revision={1} locator={1} time={0} source="" />);
    const toggle2 = await screen.findByRole("button", { name: /课程选集/ });
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalledTimes(2));
    fireEvent.click(toggle2);
    expect(screen.getByText(/总数未知/)).toBeInTheDocument();
  });

  it("renders stale cached warning, ambiguous candidates picker, needs_playlist hint, and unavailable retry", async () => {
    mock.getVideoSeries.mockResolvedValueOnce(FIXTURES.cached_when_source_failed);
    const r1 = render(<VideoCourseTools id="mat-1" video="v1" revision={1} locator={1} time={0} source="" />);
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalled());
    fireEvent.click(screen.getByRole("button", { name: /课程选集/ }));
    expect(screen.getByText("显示上次保存的选集。")).toBeInTheDocument();
    r1.unmount();

    const ambiguous = FIXTURES.choose_course as { candidates: Array<{ id: string; title: string }> };
    mock.getVideoSeries
      .mockResolvedValueOnce(ambiguous)
      .mockResolvedValueOnce(FIXTURES.complete_with_private_and_duplicate);
    const r2 = render(<VideoCourseTools id="mat-1" video="v1" revision={1} locator={1} time={0} source="" />);
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalledTimes(2));
    fireEvent.click(screen.getByRole("button", { name: /课程选集/ }));
    expect(screen.getByText("多个播放列表包含当前视频，请选择对应课程：")).toBeInTheDocument();
    const firstCand = ambiguous.candidates[0];
    fireEvent.click(screen.getByRole("button", { name: firstCand.title || firstCand.id }));
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalledWith("mat-1", firstCand.id, false, expect.any(AbortSignal)));
    r2.unmount();

    mock.getVideoSeries.mockResolvedValueOnce(FIXTURES.no_known_course);
    const r3 = render(<VideoCourseTools id="mat-1" video="v1" revision={1} locator={1} time={0} source="" />);
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalledTimes(4));
    fireEvent.click(screen.getByRole("button", { name: /课程选集/ }));
    expect(screen.getByText(/粘贴包含本节课的 YouTube 播放列表/)).toBeInTheDocument();
    r3.unmount();

    mock.getVideoSeries.mockResolvedValueOnce(FIXTURES.source_unreachable);
    render(<VideoCourseTools id="mat-1" video="v1" revision={1} locator={1} time={0} source="" />);
    await waitFor(() => expect(mock.getVideoSeries).toHaveBeenCalledTimes(5));
    fireEvent.click(screen.getByRole("button", { name: /课程选集/ }));
    expect(screen.getByText(/选集来源暂时无法访问/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新读取" })).toBeInTheDocument();
  });
});

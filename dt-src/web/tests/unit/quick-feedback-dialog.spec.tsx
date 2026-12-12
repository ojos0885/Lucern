import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { initI18n } from "@/i18n/init";
import { QuickFeedbackDialog } from "@/components/feedback/QuickFeedbackDialog";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
  windowOpen: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/chat",
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("@/lib/clipboard", () => ({
  copyText: vi.fn().mockResolvedValue(true),
}));

describe("QuickFeedbackDialog", () => {
  beforeAll(async () => {
    const instance = await initI18n("zh");
    await instance.changeLanguage("zh");
  });

  beforeEach(() => {
    vi.clearAllMocks();
    vi.spyOn(window, "open").mockImplementation(mocks.windowOpen);
  });

  afterEach(() => {
    cleanup();
    vi.restoreAllMocks();
  });

  it("previews the saved report and opens a body-free URL only on explicit handoff", async () => {
    mocks.apiFetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        feedback_id: "FB-20261211-120000-ab12",
        delivered: "github_issue_handoff",
        branch_url: "https://github.com/ojos0885/Lucern/tree/feedback",
        github_issue_url: "https://github.com/ojos0885/Lucern/issues/new?labels=user-feedback&body=private&title=private",
        local_dir: "C:/data/user/feedback/FB-20261211-120000-ab12",
        screenshot_count: 1,
        markdown: "# FB-20261211-120000-ab12",
      }),
    });

    render(<QuickFeedbackDialog open onClose={vi.fn()} />);

    fireEvent.click(screen.getByTestId("feedback-category-ui"));
    fireEvent.change(screen.getByTestId("quick-feedback-description"), {
      target: { value: "首页反馈按钮测试说明" },
    });

    const pngBytes = new Uint8Array([137, 80, 78, 71, 13, 10, 26, 10]);
    const file = new File([pngBytes], "capture.png", { type: "image/png" });
    const fileInput = screen.getByTestId("quick-feedback-file-input") as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(screen.getByTestId("quick-feedback-screenshot-0")).toBeTruthy();
    });

    fireEvent.click(screen.getByTestId("quick-feedback-submit-btn"));

    await waitFor(() => {
      expect(screen.getByTestId("quick-feedback-result")).toBeTruthy();
    });

    expect(mocks.apiFetch).toHaveBeenCalledTimes(1);
    const [, init] = mocks.apiFetch.mock.calls[0] as [string, { body: string }];
    const body = JSON.parse(init.body);
    expect(body.category).toBe("ui");
    expect(body.description).toBe("首页反馈按钮测试说明");
    expect(body.screenshots).toHaveLength(1);
    expect(body.screenshots[0].filename).toBe("capture.png");
    expect(body.screenshots[0].data_url).toMatch(/^data:image\/png;base64,/);
    expect(screen.getByTestId("quick-feedback-reveal-folder-btn")).toBeTruthy();
    expect(screen.getByTestId("feedback-preview").textContent).toContain("FB-20261211");
    expect(mocks.windowOpen).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId("feedback-open-github"));
    expect(mocks.windowOpen).toHaveBeenCalledWith(
      "https://github.com/ojos0885/Lucern/issues/new?labels=user-feedback",
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("shows omitted screenshots when a remote report exceeds 4 MiB", async () => {
    mocks.apiFetch.mockResolvedValueOnce({ok: true, json: async () => ({
      feedback_id: "FB-test", delivered: "remote_branch", screenshot_count: 2,
      accepted_count: 2, uploaded_count: 1, omitted_count: 1, oversize_count: 1,
    })});
    render(<QuickFeedbackDialog open onClose={vi.fn()} />);
    fireEvent.change(screen.getByTestId("quick-feedback-description"), {target: {value: "Test"}});
    fireEvent.click(screen.getByTestId("quick-feedback-submit-btn"));
    expect((await screen.findByTestId("feedback-receipt")).textContent).toContain("4 MiB");
    expect(mocks.windowOpen).not.toHaveBeenCalled();
  });

  it("rejects non-image uploads with an inline error", async () => {
    render(<QuickFeedbackDialog open onClose={vi.fn()} />);
    const txt = new File(["hello"], "notes.txt", { type: "text/plain" });
    const fileInput = screen.getByTestId("quick-feedback-file-input") as HTMLInputElement;
    fireEvent.change(fileInput, { target: { files: [txt] } });

    await waitFor(() => {
      expect(screen.getByRole("alert")).toBeTruthy();
    });
    expect(screen.queryByTestId("quick-feedback-screenshot-0")).toBeNull();
  });
});

import { ReadAloudButton } from "@/components/reading/workspace/ReadAloudButton";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ReadingActionsProvider } from "@/components/reading/ReadingActionsProvider";
import { useReadingActions } from "@/components/reading/reading-actions-context";

const mocks = vi.hoisted(() => ({
  run: vi.fn(), speak: vi.fn(), stop: vi.fn(), notify: vi.fn(),
}));
vi.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key, i18n: { language: "zh" } }),
}));
vi.mock("@/lib/auth", () => ({ fetchAuthStatus: async () => ({ enabled: false }) }));
vi.mock("@/lib/profile-api", () => ({ getOwnLearnerProfile: vi.fn() }));
vi.mock("@/lib/notifications", () => ({ notify: mocks.notify }));
vi.mock("@/components/reading/use-read-aloud-speech", () => ({
  useReadAloudSpeech: () => ({ speak: mocks.speak, stop: mocks.stop, speaking: false }),
}));
vi.mock("@/lib/reading-api", () => ({
  listReadingExtensions: async () => [
    { id: "read_aloud", actions: [{ id: "read", label: "Read", requires: [] }] },
  ],
  runReadingExtension: mocks.run,
}));

function Button() {
  const ctx = useReadingActions();
  const entry = ctx?.actions[0];
  return ctx && entry ? (
    <button disabled={Boolean(ctx.busyKey)} onClick={() => void ctx.run(entry)}>Read</button>
  ) : null;
}
const reader = (page: number) => (
  <ReadingActionsProvider materialId="lesson" locator={page}><Button /></ReadingActionsProvider>
);
const text = { type: "browser_speech", payload: { text: "Verified page" } };
beforeEach(() => { vi.resetAllMocks(); });

it("clears busy and offers Voice settings when neither engine can play", async () => {
  mocks.run.mockResolvedValueOnce(text);
  mocks.speak.mockResolvedValueOnce(false);
  render(reader(1));
  const button = await screen.findByText("Read");
  fireEvent.click(button);
  await waitFor(() => expect(mocks.notify).toHaveBeenCalledWith(
    "No speech voice is available in this browser.",
    expect.objectContaining({
      action: { label: "voice.openVoiceSettings", onClick: expect.any(Function) },
    }),
  ));
  expect(button).toBeEnabled();
});

it("frees the next page immediately and ignores prior verified text", async () => {
  let resolve!: (result: typeof text) => void;
  mocks.run.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const { rerender } = render(reader(1));
  const button = await screen.findByText("Read");
  fireEvent.click(button);
  expect(button).toBeDisabled();
  rerender(reader(2));
  expect(button).toBeEnabled();
  await act(async () => resolve(text));
  expect(mocks.speak).not.toHaveBeenCalled();
  expect(mocks.notify).not.toHaveBeenCalled();
});

it("keeps the real header stop button usable while fetching verified text and ignores late results", async () => {
  let resolve!: (result: typeof text) => void;
  mocks.run.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  render(<ReadingActionsProvider materialId="lesson" locator={1}><ReadAloudButton /></ReadingActionsProvider>);
  const button = await screen.findByRole("button", { name: "Read this page aloud" });
  fireEvent.click(button);
  expect(button).toBeEnabled();
  expect(button).toHaveAccessibleName("Stop reading aloud");
  expect(button).toHaveAttribute("aria-busy", "true");
  const signal = mocks.run.mock.calls[0][4];
  expect(signal.aborted).toBe(false);
  fireEvent.click(button);
  expect(signal.aborted).toBe(true);
  expect(button).toHaveAccessibleName("Read this page aloud");
  await act(async () => resolve(text));
  expect(mocks.speak).not.toHaveBeenCalled();
  expect(mocks.notify).not.toHaveBeenCalled();
});

it("forwards the verified voice flag to the shared player", async () => {
  mocks.run.mockResolvedValueOnce({ type: "browser_speech", payload: { text: "Verified page", tts_configured: false } });
  mocks.speak.mockResolvedValueOnce(true);
  render(reader(1));
  fireEvent.click(await screen.findByText("Read"));
  await waitFor(() => expect(mocks.speak).toHaveBeenCalledWith(expect.objectContaining({
    fallbackText: "Verified page", ttsConfigured: false,
  })));
});

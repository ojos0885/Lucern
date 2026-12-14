import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import ContinueLearning from "@/components/chat/home/ContinueLearning";
import continueFixtures from "@/contracts/examples/continue-learning.json";
import { apiFetch } from "@/lib/api";
import { invalidateClientCache } from "@/lib/client-cache";
import { continueSignature } from "@/lib/continue-learning";
import { updateRecoveryPrincipal } from "@/lib/recovery-principal";
import { act } from "@testing-library/react";
vi.mock("@/lib/api", () => ({ apiFetch: vi.fn(), apiUrl: (path: string) => path }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string, values?: Record<string, unknown>) => key.replace(/{{(\w+)}}/g, (_, name) => String(values?.[name] ?? name)) }) }));
beforeEach(() => { localStorage.clear(); invalidateClientCache('navigation:'); updateRecoveryPrincipal({ enabled: false, authenticated: true, user_id: "local-reader" }); vi.mocked(apiFetch).mockReset(); });
afterEach(() => { cleanup(); updateRecoveryPrincipal(null); });
it("does not fetch or reveal saved work before the local identity is known", async () => {
  updateRecoveryPrincipal({ enabled: false, authenticated: false });
  await act(async () => { render(<ContinueLearning resumeOnly />); });
  expect(apiFetch).not.toHaveBeenCalled();
  expect(screen.queryByRole("link")).toBeNull();
});
const response = (resume: unknown, session: unknown = null) => ({ ok: true, json: async () => ({ resume, session }) }) as Response;
const book = { material: { material_id: "prob", title: "概率统计", page: 58, total_pages: 424 }, workspace_id: "workspace", saved_at: 123 };
it("starts an empty account with a textbook link and no invented resume", async () => {
  vi.mocked(apiFetch).mockResolvedValue(response(null)); render(<ContinueLearning />);
  expect(screen.getByRole("link", { name: "Choose a textbook" })).toHaveAttribute("href", "/learning/reading/materials");
  await screen.findByText("No saved learning task yet. Choose a textbook to begin.");
  expect(screen.queryByRole("link", { name: "Continue learning" })).not.toBeInTheDocument();
});
it("continues the saved book and conversation through their own durable routes", async () => {
  vi.mocked(apiFetch).mockResolvedValue(response(book, { session_id: "chat-1", title: "条件概率" })); render(<ContinueLearning />);
  expect(await screen.findByRole("link", { name: "Continue learning" })).toHaveAttribute("href", "/learning/reading/workspace?material=prob&unit=58");
  expect(screen.getByRole("link", { name: "Continue conversation" })).toHaveAttribute("href", "/chat/chat-1");
  expect(screen.getByText("Page 58 of 424")).toBeInTheDocument();
});
it("omits a stale PDF page when the server cannot confirm its position", async () => {
  const invalid = { ...book, material: { ...book.material, render_mode: "pdf", page: 900 }, progress: null, saved_at: 123 };
  vi.mocked(apiFetch).mockResolvedValue(response(invalid));
  render(<ContinueLearning />);
  expect(await screen.findByRole("link", { name: "Continue learning" }))
    .toHaveAttribute("href", "/learning/reading/workspace?material=prob");
});
it("does not overwrite the reader with page one when no position was saved", async () => {
  vi.mocked(apiFetch).mockResolvedValue(response({ ...book, progress: null, saved_at: null })); render(<ContinueLearning />);
  expect(await screen.findByRole("link", { name: "Start learning" })).toHaveAttribute("href", "/learning/reading/workspace?material=prob");
  expect(screen.queryByText("Page 58 of 424")).not.toBeInTheDocument();
});
it("formats B02 video resume timestamps (01:04 / 00:00) and avoids page counts", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce({ ok: true, json: async () => continueFixtures.video_saved } as Response);
  const first = render(<ContinueLearning />);
  expect(await screen.findByText("01:04")).toBeInTheDocument();
  expect(screen.queryByText(/Page 3/)).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Continue learning" })).toHaveAttribute("href", "/learning/reading/sample-workspace?material=aaaaaaaa");
  first.unmount();

  invalidateClientCache("navigation:");
  vi.mocked(apiFetch).mockResolvedValueOnce({ ok: true, json: async () => continueFixtures.video_saved_at_zero } as Response);
  const second = render(<ContinueLearning />);
  expect(await screen.findByText("00:00 / 12:28")).toBeInTheDocument();
  second.unmount();

  // Different saved seconds within the same subtitle segment must invalidate the dismiss signature
  const sig64 = continueSignature(continueFixtures.video_saved as never);
  const sig70 = continueSignature({
    ...continueFixtures.video_saved,
    resume: {
      ...continueFixtures.video_saved.resume,
      progress: { ...continueFixtures.video_saved.resume.progress, seconds: 70 },
    },
  } as never);
  expect(sig64).not.toBe(sig70);
});
it("distinguishes a failed request from an empty task and retries in place", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce({ ok: false } as Response).mockResolvedValueOnce(response(book)); render(<ContinueLearning />);
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  await screen.findByRole("link", { name: "Continue learning" });
  expect(apiFetch).toHaveBeenCalledTimes(2);
});
it("retains a previous dismissal but lets the learner reveal that task", async () => {
  localStorage.setItem(
    "dt:continue-learning:dismissed",
    JSON.stringify({
      sig: continueSignature({ resume: book as never, session: null, server_time: 0 }),
      at: Date.now(),
    }),
  );
  vi.mocked(apiFetch).mockResolvedValue(response(book)); render(<ContinueLearning />);
  fireEvent.click(await screen.findByRole("button", { name: "Show my last learning task" }));
  await waitFor(() => expect(screen.getByRole("link", { name: "Continue learning" })).toBeInTheDocument());
});
it('restores a fresh cached task immediately on return without another request', async () => {
  vi.mocked(apiFetch).mockResolvedValue(response(book));
  const first = render(<ContinueLearning />);
  await screen.findByText('Page 58 of 424'); first.unmount();
  render(<ContinueLearning />);
  expect(screen.getByText('Page 58 of 424')).toBeInTheDocument();
  await act(async () => {});
  expect(apiFetch).toHaveBeenCalledTimes(1);
});
it('hides the previous owner and ignores an old in-flight response after auth changes', async () => {
  let finish!: (value: Response) => void;
  vi.mocked(apiFetch).mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }))
    .mockResolvedValueOnce(response(null)).mockResolvedValue(response(null));
  render(<ContinueLearning />);
  act(() => updateRecoveryPrincipal({enabled: true, authenticated: true, user_id: 'other'}));
  await screen.findByText('No saved learning task yet. Choose a textbook to begin.');
  await act(async () => finish(response(book)));
  expect(screen.queryByText('概率统计')).not.toBeInTheDocument();
});
it('reads a newly saved position after navigation cache invalidation', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(response(book)).mockResolvedValueOnce(response({...book, material: {...book.material, page: 59}}));
  const first = render(<ContinueLearning />); await screen.findByText('Page 58 of 424'); first.unmount();
  invalidateClientCache('navigation:');
  render(<ContinueLearning />); await screen.findByText('Page 59 of 424');
  expect(apiFetch).toHaveBeenCalledTimes(2);
});

it("P1-01 a compact reading link requires a real saved page", async () => {
  vi.mocked(apiFetch).mockResolvedValue(response(book));
  const view = render(<ContinueLearning resumeOnly />);
  expect(await screen.findByRole("link")).toHaveAttribute("href", "/learning/reading/workspace?material=prob&unit=58");
  expect(screen.getByRole("link")).toHaveTextContent("Page 58");
  view.unmount();
  invalidateClientCache("navigation:");
  vi.mocked(apiFetch).mockResolvedValue(response({ ...book, progress: null, saved_at: null }));
  await act(async () => { render(<ContinueLearning resumeOnly />); });
  expect(screen.queryByRole("link")).toBeNull();
});

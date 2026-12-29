import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import SaveToNotebookModal from "@/components/notebook/SaveToNotebookModal";
import { apiFetch } from "@/lib/api";

vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/components/common/PickerShell", () => ({ default: ({ open, children }: { open: boolean; children: React.ReactNode }) => open ? <div>{children}</div> : null }));
vi.mock("@/components/common/PickerHeader", () => ({ default: () => null }));
vi.mock("@/lib/notebook-api", () => ({ listNotebooks: async () => [
  { id: "notes", name: "My notes", record_count: 0 },
  { id: "other", name: "Other folder", record_count: 0 },
], createNotebook: vi.fn() }));
vi.mock("@/lib/api", () => ({ apiUrl: (url: string) => url, apiFetch: vi.fn() }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

const payload = { recordType: "chat" as const, title: "Title", userQuery: "Question", output: "Answer" };

it("allows another save after closing an in-flight save and reopening", async () => {
  vi.mocked(apiFetch).mockImplementation((_url, options) => new Promise((_resolve, reject) => {
    options?.signal?.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError")));
  }));
  const onClose = vi.fn();
  const view = render(<SaveToNotebookModal open payload={payload} onClose={onClose} />);
  fireEvent.click(await screen.findByText("My notes"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(1));
  await act(async () => view.rerender(<SaveToNotebookModal open={false} payload={payload} onClose={onClose} />));
  view.rerender(<SaveToNotebookModal open payload={payload} onClose={onClose} />);
  fireEvent.click(await screen.findByText("My notes"));
  await waitFor(() => expect(screen.getByRole("button", { name: "Save" })).not.toBeDisabled());
});

it("aborts a pending save when the dialog component unmounts", async () => {
  let signal: AbortSignal | null = null;
  vi.mocked(apiFetch).mockImplementation((_url, options) => {
    signal = options?.signal ?? null;
    return new Promise(() => undefined);
  });
  const view = render(<SaveToNotebookModal open payload={payload} onClose={vi.fn()} />);
  fireEvent.click(await screen.findByText("My notes"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(1));
  view.unmount();
  expect((signal as AbortSignal | null)?.aborted).toBe(true);
});

it("keeps successful saves and their callbacks working", async () => {
  vi.mocked(apiFetch).mockResolvedValue(new Response('data: {"type":"result","added_to_notebooks":["notes"],"summary":"Saved summary"}\n\n'));
  const onClose = vi.fn();
  const onSaved = vi.fn();
  render(<SaveToNotebookModal open payload={payload} onClose={onClose} onSaved={onSaved} />);
  fireEvent.click(await screen.findByText("My notes"));
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledWith({ summary: "Saved summary" }));
  expect(onClose).toHaveBeenCalledTimes(1);
});

it("shows a safe, persistent retry hint beside Save when the provider rejects the summary", async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(
    'data: {"type":"error","code":"summary_auth","detail":"private provider diagnostic"}\n\n',
  ));
  const onClose = vi.fn();
  render(
    <SaveToNotebookModal
      open
      payload={payload}
      messages={[{ role: "assistant", content: "先看 $x^2$ 的系数。" }]}
      onClose={onClose}
    />,
  );
  fireEvent.click(await screen.findByText("My notes"));
  const save = screen.getByRole("button", { name: "Save" });
  fireEvent.click(save);
  const alert = await screen.findByRole("alert");
  expect(alert.parentElement).toContainElement(save);
  expect(alert).toHaveTextContent(/model provider/i);
  expect(document.body).not.toHaveTextContent("private provider diagnostic");
  expect(screen.getByText("先看 x² 的系数。")).toBeInTheDocument();
  expect(document.querySelector("button button")).toBeNull();
  expect(JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body)).output).toContain("$x^2$");
  expect(save).toBeEnabled();
  expect(onClose).not.toHaveBeenCalled();
});

it("suggests readable math before clipping, but sends the original and any custom title unchanged", async () => {
  const original = "先确认这是 $\\frac{0}{0}$ 型，" + "再看".repeat(28) +
    "$$\n\\frac{\\sin x}{x}\n$$，最后检查定义域。";
  const messages = [{ role: "user" as const, content: original }];
  const onSaved = vi.fn();
  const onClose = vi.fn();
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(
    'data: {"type":"result","added_to_notebooks":["notes"],"summary":"Worked"}\n\n',
  ));
  render(<SaveToNotebookModal open payload={payload} messages={messages} onClose={onClose} onSaved={onSaved} />);
  fireEvent.click(await screen.findByText("My notes"));
  fireEvent.click(screen.getByText("Other folder"));
  const title = screen.getByRole("textbox", { name: "Title" }) as HTMLInputElement;
  expect(title.value).toContain("0/0");
  expect(title.value).toContain("sin");
  expect(title.value).not.toMatch(/[$\\{}]/);
  fireEvent.change(title, { target: { value: "My handwritten $x$" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(onSaved).toHaveBeenCalledWith({ summary: "Worked", partial: true }));
  expect(onClose).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Could not save to");
  const request = JSON.parse(String(vi.mocked(apiFetch).mock.calls[0][1]?.body));
  expect(request.title).toBe("My handwritten $x$");
  expect(JSON.stringify(request)).toContain(JSON.stringify(original).slice(1, -1));
});

it("cleans a reply-only fallback and leaves prices alone", async () => {
  const source = "Cost $5 or $8. Compare $\\frac{1}{2}$ with \\(x^2\\).";
  render(<SaveToNotebookModal open payload={{ ...payload, title: source }}
    messages={[{ role: "assistant", content: source }]} onClose={vi.fn()} />);
  await screen.findByText("My notes");
  expect(screen.getByRole("textbox", { name: "Title" })).toHaveValue("Cost $5 or $8. Compare 1/2 with x².");
});

it("strips fold markup from the suggested title and preview without touching the source", async () => {
  const source = '<details open><summary>条件 $x\\ne0$</summary>再看 $x\\sin x$ 和 $\\dfrac13$</details>';
  const message = { role: "user" as const, content: source };
  render(<SaveToNotebookModal open payload={payload} messages={[message]} onClose={vi.fn()} />);
  await screen.findByText("My notes");
  const preview = "条件 x ≠ 0 再看 x sin x 和 1/3";
  expect(screen.getByRole("textbox", { name: "Title" })).toHaveValue(preview);
  expect(screen.getByText(preview)).toBeVisible();
  expect(message.content).toBe(source);
});

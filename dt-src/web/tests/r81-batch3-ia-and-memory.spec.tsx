import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import ChatSpaceMenu from "@/components/chat/space/ChatSpaceMenu";
import MemoryHub from "@/components/memory/MemoryHub";
import MemoryLayout from "@/app/(utility)/memory/layout";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, params?: Record<string, unknown>) =>
      params
        ? key.replace(/\{\{(\w+)\}\}/g, (_, k: string) => String(params[k] ?? ""))
        : key,
    i18n: { language: "en" },
  }),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
  asJsonOrThrow: async (res: Response) => res.json(),
}));

afterEach(() => {
  cleanup();
  mocks.apiFetch.mockReset();
});

describe("R81 Batch 3 — ChatSpaceMenu slimming & single-page MemoryHub", () => {
  it("surfaces 3 primary context items in ChatSpaceMenu, removes Books, and collapses secondary slots", () => {
    const onSelect = vi.fn();
    render(
      <ChatSpaceMenu
        variant="toolbar"
        readingAvailable
        knowledgeAvailable
        personaAvailable
        selectedCounts={{
          attachments: 0,
          knowledge: 0,
          chatHistory: 0,
          reading: 0,
          notebooks: 0,
          questionBank: 0,
          persona: 0,
          memory: 0,
        }}
        onSelectItem={onSelect}
      />,
    );

    // 3 primary entries immediately visible
    expect(screen.getByText("Reading")).toBeVisible();
    expect(screen.getByText("Question Bank")).toBeVisible();
    expect(screen.getByText("Attach files")).toBeVisible();

    // Retired Books entry is gone
    expect(screen.queryByText("Books")).toBeNull();

    // Secondary items collapsed behind "More context"
    expect(screen.queryByText("Knowledge")).toBeNull();
    expect(screen.getByTestId("chat-space-more-toggle")).toBeVisible();

    fireEvent.click(screen.getByTestId("chat-space-more-toggle"));
    expect(screen.getByText("Knowledge")).toBeVisible();
    expect(screen.getByText("Notebooks")).toBeVisible();
    expect(screen.queryByText("My Agents")).toBeNull();
    expect(screen.getByText("Chat History")).toBeVisible();
  });

  it("renders single-page MemoryHub without L1/L2/L3/graph DBA jargon", async () => {
    mocks.apiFetch.mockImplementation(async (url: string) => {
      if (url.endsWith("/api/memory/recording")) {
        return new Response(JSON.stringify({ paused: false }), { status: 200 });
      }
      if (url.endsWith("/api/memory/doc/L3/preferences/lines")) {
        return new Response(
          JSON.stringify({
            lines: [
              { kind: "bullet", entry_id: "m_pref_1", text: "- Explain with worked examples [^m_pref_1] [^m_pref_1]", section: "Preferences" },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/memory/doc/L3/profile/lines")) {
        return new Response(
          JSON.stringify({
            lines: [
              { kind: "bullet", entry_id: "pr1", text: "- Preparing for CS 408", section: "Profile" },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/api/memory/blindspots")) {
        return new Response(
          JSON.stringify({ active: [{ tag: "Fourier transform" }], dismissed: [], memory_audits: [{
            entry_id: "audit1", key: "recent", text: "Review fractions.", status: "superseded_by_decay", queued: false,
          }] }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ docs: [], backups: [] }), { status: 200 });
    });

    render(<main><MemoryLayout><MemoryHub /></MemoryLayout></main>);
    expect(screen.getAllByRole("main")).toHaveLength(1);
    const settingsLink = screen.getByRole("link", { name: "Memory settings" });
    expect(settingsLink).toHaveAttribute("href", "/settings#memory");
    expect(settingsLink.className).toBe(screen.getByRole("button", { name: "Refresh" }).className);
    expect(await screen.findByText("What AI knows about me")).toBeVisible();
    expect(await screen.findByText("Explain with worked examples")).toBeVisible();
    expect(await screen.findByText("Preparing for CS 408")).toBeVisible();
    expect(await screen.findByText("Fourier transform")).toBeVisible();
    for (const prefix of ["pref", "profile"]) {
      expect(screen.getByTestId("memory-" + prefix + "-add-btn")).toHaveTextContent(/^Add$/);
    }
    const row = within(screen.getByTestId("pref-entry-m_pref_1"));
    fireEvent.click(row.getByRole("button", { name: "Edit" }));
    const editor = row.getByRole("textbox", { name: "Edit" });
    expect(editor).toHaveValue("Explain with worked examples");
    fireEvent.change(editor, { target: { value: "Keep the citation [^source]." } });
    fireEvent.click(row.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(row.queryByRole("textbox")).toBeNull());
    expect(mocks.apiFetch.mock.calls.some(([url, options]) =>
      url.endsWith("/api/memory/doc/L3/preferences/entry/m_pref_1") && options?.method === "PATCH" &&
      JSON.parse(String(options.body)).text === "Keep the citation [^source]."
    )).toBe(true);

    mocks.apiFetch.mockClear();
    fireEvent.change(screen.getByTestId("memory-pref-add-input"), { target: { value: "Use diagrams" } });
    fireEvent.click(screen.getByTestId("memory-pref-add-btn"));
    await waitFor(() => expect(screen.getByTestId("memory-pref-add-input")).toHaveValue(""));
    expect(mocks.apiFetch.mock.calls.map(([url, options]) => [options.method, url])).toEqual([
      ["POST", "/api/memory/doc/L3/preferences/entry"],
      ["GET", "/api/memory/doc/L3/preferences/lines"],
    ]);
    expect(screen.getByText("Preparing for CS 408")).toBeVisible();
    expect(screen.getByText("Review evidence changed")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Edit memory" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Edit memory" }), { target: { value: "Practise fractions next week." } });
    fireEvent.click(screen.getByRole("button", { name: /^Save$/ }));
    await waitFor(() => expect(mocks.apiFetch.mock.calls.some(([url, options]) =>
      url.endsWith("/api/memory/doc/L3/recent/entry/audit1") && options?.method === "PATCH" &&
      JSON.parse(String(options.body)).text === "Practise fractions next week."
    )).toBe(true));

    // Zero L1/L2/L3/Memory graph DBA cards
    expect(screen.queryByText(/L1 ·/)).toBeNull();
    expect(screen.queryByText(/L2 ·/)).toBeNull();
    expect(screen.queryByText(/L3 ·/)).toBeNull();
    expect(screen.queryByText("Memory graph")).toBeNull();
  });
});

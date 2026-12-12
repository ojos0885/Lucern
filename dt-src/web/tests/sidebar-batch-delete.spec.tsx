import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import WorkspaceSidebar from "@/components/sidebar/WorkspaceSidebar";
import OrganizedSessionList from "@/components/courses/OrganizedSessionList";
import type { BatchDeleteResult, SessionSummary } from "@/lib/session-api";

type CapturedSidebar = {
  sessions: SessionSummary[];
  onBatchDelete: (ids: string[]) => Promise<BatchDeleteResult>;
};
const fixture = vi.hoisted(() => ({
  props: null as CapturedSidebar | null,
  list: vi.fn(),
  batch: vi.fn(),
  push: vi.fn(),
  adapter: {
    selectedSessionId: "active" as string | null,
    sessionStatuses: {},
    sidebarRefreshToken: 0,
    newSession: vi.fn(),
    configureSession: vi.fn(),
    cancelStreamingTurn: vi.fn(),
  },
}));

vi.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string, values?: Record<string, unknown>) =>
      key.replace(/\{\{(\w+)\}\}/g, (_, name: string) => String(values?.[name] ?? "")),
  }),
}));
vi.mock("next/navigation", () => ({ usePathname: () => "/", useRouter: () => ({ push: fixture.push }) }));
vi.mock("@/components/sidebar/SidebarShell", () => ({
  SidebarShell: (props: CapturedSidebar) => { fixture.props = props; return null; },
}));
vi.mock("@/features/ui-layout/classic/ClassicSidebarShell", () => ({
  ClassicSidebarShell: (props: CapturedSidebar) => { fixture.props = props; return null; },
}));
vi.mock("@/features/chat/ChatStateAdapter", () => ({ useChatStateAdapter: () => fixture.adapter }));
vi.mock("@/lib/session-api", () => ({
  listSessionPage: async () => ({ sessions: await fixture.list() }),
  batchDeleteSessions: fixture.batch,
  batchDeleteSessionsAcrossWorkspaces: fixture.batch,
  deleteSession: vi.fn(),
  updateSessionTitle: vi.fn(),
  updateSessionOrganization: vi.fn(),
  sessionWorkspaceId: (row?: SessionSummary) => row?.content_workspace_id ?? row?.preferences?.workspace_id ?? "",
}));
vi.mock("@/lib/courses-api", () => ({ listCourses: async () => [] }));
vi.mock("@/lib/reading-workspace-api", () => ({ fetchReadingCollectionIndex: async () => [] }));
vi.mock("@/lib/learning-api", () => ({ fetchMasteryTopicIndex: async () => [] }));
vi.mock("@/lib/session-events", () => ({ subscribeSessionChanges: () => () => {} }));
vi.mock("@/lib/session-unread", () => ({ reconcileUnread: vi.fn(), useUnreadSessions: () => new Set() }));
vi.mock("@/lib/task-board-store", () => ({ useTaskBoard: () => ({ board: null }) }));
vi.mock("@/components/auth/LogoutButton", () => ({ LogoutButton: () => null }));
vi.mock("@/components/auth/AdminLink", () => ({ AdminLink: () => null }));
vi.mock("@/components/auth/ProfileLink", () => ({ ProfileLink: () => null }));

const rows: SessionSummary[] = [
  { id: "active", session_id: "active", title: "Active lesson", content_workspace_id: "physics", created_at: 1, updated_at: 1, message_count: 1, last_message: "", preferences: {} },
  { id: "general", session_id: "general", title: "General lesson", content_workspace_id: "", created_at: 1, updated_at: 1, message_count: 1, last_message: "", preferences: {} },
];

beforeEach(() => {
  window.history.replaceState(null, "", "/");
  vi.clearAllMocks();
  fixture.props = null;
  fixture.adapter.selectedSessionId = "active";
  fixture.list.mockReset().mockResolvedValue(rows);
  fixture.batch.mockReset();
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

describe("sidebar batch deletion results", () => {
  it("preserves the open conversation when that item fails while another item is removed", async () => {
    fixture.list.mockResolvedValueOnce(rows).mockResolvedValue([rows[0]]);
    fixture.batch.mockResolvedValue({ deleted: 1, missing: 0, failed: 1, failed_ids: ["active"] });
    render(<WorkspaceSidebar />);
    await waitFor(() => expect(fixture.props?.sessions).toHaveLength(2));
    await act(async () => { await fixture.props!.onBatchDelete(["general", "active"]); });
    expect(fixture.batch).toHaveBeenCalledWith(["general", "active"], rows);
    expect(fixture.adapter.cancelStreamingTurn).not.toHaveBeenCalled();
    expect(fixture.adapter.newSession).not.toHaveBeenCalled();
    expect(fixture.push).not.toHaveBeenCalled();
    expect(fixture.props?.sessions.map(row => row.session_id)).toEqual(["active"]);
  });

  it("removes confirmed successes locally even when the following refresh fails", async () => {
    fixture.list.mockResolvedValueOnce(rows).mockRejectedValue(new Error("refresh offline"));
    fixture.batch.mockResolvedValue({ deleted: 1, missing: 0, failed: 0, failed_ids: [] });
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(<WorkspaceSidebar />);
    await waitFor(() => expect(fixture.props?.sessions).toHaveLength(2));
    await act(async () => { await fixture.props!.onBatchDelete(["general"]); });
    expect(fixture.props?.sessions.map(row => row.session_id)).toEqual(["active"]);
    expect(fixture.adapter.cancelStreamingTurn).not.toHaveBeenCalled();
    expect(fixture.push).not.toHaveBeenCalled();
  });

  it("clears the open conversation only after its confirmed removal", async () => {
    fixture.list.mockResolvedValueOnce(rows).mockResolvedValue([rows[1]]);
    fixture.batch.mockResolvedValue({ deleted: 1, missing: 0, failed: 0, failed_ids: [] });
    render(<WorkspaceSidebar />);
    await waitFor(() => expect(fixture.props?.sessions).toHaveLength(2));
    await act(async () => { await fixture.props!.onBatchDelete(["active"]); });
    expect(fixture.adapter.cancelStreamingTurn).toHaveBeenCalledOnce();
    expect(fixture.adapter.newSession).toHaveBeenCalledWith({ workspaceId: null });
    expect(fixture.push).toHaveBeenCalledWith("/chat?dt_workspace=");
  });

  it("keeps the material open when the removed conversation belonged to the reader", async () => {
    window.history.replaceState(null, "", "/learning/reading/textbook/sessions/active?dt_workspace=physics");
    const reading = { ...rows[0], preferences: { workspace_mode: "immersive_reading", reading_workspace_id: "textbook" } };
    fixture.list.mockResolvedValueOnce([reading, rows[1]]).mockResolvedValue([rows[1]]);
    fixture.batch.mockResolvedValue({ deleted: 1, missing: 0, failed: 0, failed_ids: [] });
    render(<WorkspaceSidebar />);
    await waitFor(() => expect(fixture.props?.sessions).toHaveLength(2));
    await act(async () => { await fixture.props!.onBatchDelete(["active"]); });
    expect(fixture.push).toHaveBeenCalledWith("/learning/reading/textbook?dt_workspace=physics");
  });
});

function renderList(onBatchDelete: (ids: string[]) => Promise<BatchDeleteResult>) {
  return render(<OrganizedSessionList
    sessions={rows} courses={[]} activeSessionId={null}
    onSelect={vi.fn()} onRename={vi.fn()} onDelete={vi.fn()} onOrganize={vi.fn()}
    onBatchDelete={onBatchDelete}
  />);
}

function selectBothAndAsk() {
  fireEvent.click(screen.getByRole("button", { name: "Manage" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Select all" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Delete selected (2)" })[0]);
  return screen.getByRole("alertdialog", { name: "Delete chat" });
}

describe("manage selection and confirmation", () => {
  it("does not delete when the confirmation is cancelled and retains the selection", async () => {
    const batch = vi.fn();
    renderList(batch);
    const dialog = selectBothAndAsk();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(batch).not.toHaveBeenCalled();
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("checkbox", { name: "Active lesson" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("checkbox", { name: "General lesson" })).toHaveAttribute("aria-checked", "true");
  });

  it("keeps only failed IDs selected so retry does not resend successful IDs", async () => {
    const batch = vi.fn()
      .mockResolvedValueOnce({ deleted: 1, missing: 0, failed: 1, failed_ids: ["active"] })
      .mockResolvedValueOnce({ deleted: 1, missing: 0, failed: 0, failed_ids: [] });
    renderList(batch);
    fireEvent.click(within(selectBothAndAsk()).getByRole("button", { name: /^Delete$/ }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.getByRole("alert")).toHaveTextContent("1 conversations could not be deleted");
    expect(screen.getByRole("checkbox", { name: "Active lesson" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("checkbox", { name: "General lesson" })).toHaveAttribute("aria-checked", "false");
    fireEvent.click(screen.getAllByRole("button", { name: "Delete selected (1)" })[0]);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: /^Delete$/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Manage" })).toBeInTheDocument());
    expect(batch.mock.calls.map(call => call[0])).toEqual([["active", "general"], ["active"]]);
  });

  it("shows a request error outside the closed confirmation and keeps all selections for retry", async () => {
    const batch = vi.fn().mockRejectedValue(new Error("offline"));
    renderList(batch);
    fireEvent.click(within(selectBothAndAsk()).getByRole("button", { name: /^Delete$/ }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.getByRole("alert")).toHaveTextContent("Batch delete failed. Check your connection and retry.");
    expect(screen.getByRole("checkbox", { name: "Active lesson" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("checkbox", { name: "General lesson" })).toHaveAttribute("aria-checked", "true");
  });

  it("retains selection when a failed response cannot identify the failed rows", async () => {
    const batch = vi.fn().mockResolvedValue({ deleted: 0, missing: 0, failed: 2 });
    renderList(batch);
    fireEvent.click(within(selectBothAndAsk()).getByRole("button", { name: /^Delete$/ }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(screen.getByRole("checkbox", { name: "Active lesson" })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("checkbox", { name: "General lesson" })).toHaveAttribute("aria-checked", "true");
  });
});

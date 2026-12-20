import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MobileSyncAndRemindersSection } from "@/features/settings/sections/MobileSyncAndRemindersSection";

const mocks = vi.hoisted(() => ({
  apiFetch: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  apiFetch: (...args: unknown[]) => mocks.apiFetch(...args),
  apiUrl: (path: string) => path,
}));

vi.mock("react-i18next", () => {
  // Like the production hook, keep t stable until a language change.
  const t = (key: string, opts?: Record<string, unknown>) =>
    opts ? key + ":" + JSON.stringify(opts) : key;
  return { useTranslation: () => ({ t, i18n: { language: "zh" } }) };
});

describe("R76 Phase 3 — MobileSyncAndRemindersSection (WebDAV + Due Reminders)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mocks.apiFetch.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === "/api/question-notebook/practice/sync/webdav/config" && (!init || !init.method)) {
        return new Response(
          JSON.stringify({
            enabled: true,
            preset: "jianguoyun",
            base_url: "https://dav.jianguoyun.com/dav/",
            remote_folder: "TARN",
            username: "alice@example.com",
            password: "***",
            has_password: true,
            last_push_at: null,
            last_pull_at: null,
            last_status: "",
            rolling_backups: [
              { filename: "pre-sync-20261122-100000-001.json.gz", size_bytes: 2048, created_at: 1760000000 },
            ],
          }),
          { status: 200 },
        );
      }
      if (url === "/api/question-notebook/practice/reminders/config" && (!init || !init.method)) {
        return new Response(
          JSON.stringify({
            enabled: true,
            channel: "feishu",
            webhook_url: "https://open.feishu.cn/***",
            has_webhook: true,
            schedule_times: ["08:30", "21:00"],
            timezone: "Asia/Shanghai",
            min_due_count: 1,
            language: "zh",
            pocket_hint_url: "",
            last_sent_at: null,
            last_status: "",
          }),
          { status: 200 },
        );
      }
      if (url === "/api/question-notebook/practice/sync/webdav/test") {
        return new Response(JSON.stringify({ ok: true, status: "connected" }), { status: 200 });
      }
      if (url === "/api/question-notebook/practice/sync/webdav/push") {
        return new Response(JSON.stringify({ ok: true, card_count: 18, event_count: 22, bytes_uploaded: 2352, pushed_at: 1760000200 }), { status: 200 });
      }
      if (url === "/api/question-notebook/practice/sync/webdav/rollback") {
        return new Response(JSON.stringify({ ok: true }), { status: 200 });
      }
      if (url === "/api/question-notebook/practice/reminders/test") {
        return new Response(JSON.stringify({ sent: true, due_count: 5 }), { status: 200 });
      }
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    });
  });

  afterEach(() => {
    cleanup();
  });

  it("tests WebDAV, pushes snapshot, rolls back a local pre-sync backup, and omits developer reminder/clipper cards", async () => {
    render(<MobileSyncAndRemindersSection />);

    await waitFor(() =>
      expect(screen.getByTestId("webdav-url-input")).toHaveValue("https://dav.jianguoyun.com/dav/"),
    );

    fireEvent.click(screen.getByTestId("webdav-test-btn"));
    expect(await screen.findByText("mobileSync.webdavTestOk")).toBeVisible();

    fireEvent.click(screen.getByTestId("webdav-push-btn"));
    expect(await screen.findByText(/mobileSync\.webdavPushOk/)).toBeVisible();

    fireEvent.click(screen.getByTestId("webdav-rollback-btn"));
    expect(await screen.findByText(/mobileSync\.webdavRollbackOk/)).toBeVisible();

    expect(screen.queryByTestId("reminder-test-btn")).toBeNull();
    expect(screen.queryByTestId("reminder-ics-btn")).toBeNull();
    expect(screen.queryByTestId("settings-aes-pack-card")).toBeNull();
    expect(screen.queryByTestId("webdav-pair-url-input")).toBeNull();
  });
});

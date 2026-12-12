import { afterEach, expect, it, vi } from "vitest";
import { applyDesktopUpdate, ensureDesktopRuntimeStaged, type DesktopUpdateState } from "@/lib/app-update";

const send = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({apiFetch: send, apiUrl: (path: string) => path}));
const state = {status: "staging", strategy: "runtime", manifest_path: "update.json"} as DesktopUpdateState;

afterEach(() => { send.mockReset(); vi.unstubAllGlobals(); });

it.each(["signature_invalid", "integrity_failed", "disk_or_permission", "shell_incompatible", "staging_unsupported"])(
  "routes %s without guessing from messages", async code => {
    vi.stubGlobal("deeptutorDesktop", {stageRuntimeUpdate: async () => ({ok: false, code})});
    send.mockResolvedValue(Response.json({status: "failed"}));
    await ensureDesktopRuntimeStaged(state);
    expect(JSON.parse(send.mock.calls[0][1].body)).toMatchObject({
      ok: false, error: code, fallback_to_installer: ["shell_incompatible", "staging_unsupported"].includes(code),
    });
  },
);

it.each([true, false])("queries a lost completion and retries only the report (already accepted = %s)", async accepted => {
  const stage = vi.fn().mockResolvedValue({ok: true, runtimeId: "next"});
  vi.stubGlobal("deeptutorDesktop", {stageRuntimeUpdate: stage});
  const ready = {...state, status: "ready_to_restart"};
  send.mockRejectedValueOnce(new Error("lost")).mockResolvedValueOnce(Response.json(accepted ? ready : state))
    .mockResolvedValueOnce(Response.json(ready));
  expect((await ensureDesktopRuntimeStaged(state)).status).toBe("ready_to_restart");
  expect(stage).toHaveBeenCalledTimes(1);
  expect(send).toHaveBeenCalledTimes(accepted ? 2 : 3);
  expect(send.mock.calls[1][0]).toBe("/api/system/update/desktop");
  expect(JSON.stringify(send.mock.calls)).not.toContain("fallback_to_installer");
});

it("does not select an installer when the capabilities IPC fails", async () => {
  vi.stubGlobal("deeptutorDesktop", {updateCapabilities: vi.fn().mockRejectedValue(new Error("offline"))});
  await expect(applyDesktopUpdate()).rejects.toThrow("report_failed");
  expect(send).not.toHaveBeenCalled();
});

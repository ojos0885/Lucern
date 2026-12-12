import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import {
  abandonDesktopUpdate, applyDesktopUpdate, desktopReleaseStatus, ensureDesktopRuntimeStaged,
  restartDesktopForUpdate, type AppUpdateStatus, type DesktopUpdateCapabilities, type DesktopUpdateState,
} from "@/lib/app-update";
import AboutSettingsPage from "@/features/settings/sections/AboutSettingsSection";

const send = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", () => ({ apiFetch: send, apiUrl: (url: string) => url }));
vi.mock("@/features/settings/store/SettingsStore", () => ({ useSettings: () => ({ draftRevision: 0 }) }));
vi.mock("@/features/settings/store/useStagedSettings", () => ({ useStagedSettings: () => [{ enabled: true }, vi.fn()] }));
vi.mock("@/features/settings/sections/BetaHealthExportCard", () => ({ BetaHealthExportCard: () => null }));
vi.mock("react-i18next", () => {
  const t = (key: string, values?: { expected?: string; actual?: string }) =>
    values?.expected ? [key, values.expected, values.actual].join(" ") : key;
  return { useTranslation: () => ({ t, i18n: { language: "en" } }) };
});
vi.mock("@/components/ui/ConfirmDialog", () => ({
  ConfirmDialog: ({ open, onConfirm }: { open: boolean; onConfirm: () => void }) =>
    open ? <button onClick={onConfirm}>Confirm</button> : null,
}));

const caps: DesktopUpdateCapabilities = {
  mode: "bundled", platform: "win32", arch: "x64", coreVersion: "1.0.3", shellVersion: "1.0.3",
  runtimeHotSwitch: true, silentInstaller: true, canDiscardUpdate: true,
};
const release = {
  version: "1.0.4", candidate_key: "a".repeat(64), checksums_url: "sums", installer_url: "setup",
  name: "release", url: "", published_at: "", excerpt: "", migration_warning: false,
};
const status: AppUpdateStatus = {
  current_version: "1.0.3", check_enabled: true, checked_at: "", check_error: "", cached: false,
  installation: { mode: "unknown", automatic_update: false, command: "", reason: "" },
  repository: {
    repository: "Lucern", url: "", branch: "main", current_revision: "a", latest_revision: "b",
    comparison: "behind", dirty: false, compare_url: "", checked: true,
  },
  is_admin: true, launcher_managed: false, job: null, update_available: true, release,
  desktop_installer_supported: true, desktop_runtime_supported: true, desktop_release_status: "installable",
};
const ready: DesktopUpdateState = {
  status: "ready_to_restart", strategy: "runtime", version: "1.0.4", runtime_id: "core-4",
  operation_id: "operation", manifest_sha256: "b".repeat(64), manifest_path: "update.json",
  installer_path: "setup.exe", installer_name: "setup.exe", downloaded_bytes: 10, total_bytes: 10,
  percent: 100, error: "", updated_at: "",
};
const installer: DesktopUpdateState = { ...ready, strategy: "installer", installer_sha256: "c".repeat(64) };
const identity = {
  version: "1.0.4", operationId: "operation", runtimeId: "core-4", manifestSha256: ready.manifest_sha256,
};
function desktop(overrides: Record<string, unknown> = {}) {
  vi.stubGlobal("deeptutorDesktop", { updateCapabilities: async () => caps, ...overrides });
}
afterEach(() => { cleanup(); vi.unstubAllGlobals(); send.mockReset(); });

it.each(["1.0.3", "v1.0", "1.0.5rc1", "1.0.4-beta", "1.0.4+build"])(
  "rejects %s even though main is behind and Setup is available", async version => {
    desktop();
    const candidate = { ...release, version };
    expect(desktopReleaseStatus({ ...status, release: candidate }, caps)).toBe("source");
    await expect(applyDesktopUpdate(candidate)).rejects.toThrow("alreadyUpToDate");
    expect(send).not.toHaveBeenCalled();
  },
);

it("requires both versions, a usable asset and checksums, independent of the repository flag", () => {
  for (const key of ["coreVersion", "shellVersion"]) {
    expect(desktopReleaseStatus(status, { ...caps, [key]: "1.0.4" })).toBe("source");
  }
  expect(desktopReleaseStatus({ ...status, release: { ...release, checksums_url: "" } }, caps)).toBe("preparing");
  expect(desktopReleaseStatus({ ...status, release: { ...release, installer_url: "" } }, caps)).toBe("preparing");
  expect(desktopReleaseStatus({ ...status, release: {
    ...release, installer_url: "", runtime_archive_url: "archive", runtime_manifest_url: "manifest",
  } }, caps)).toBe("installable");
  expect(desktopReleaseStatus({ ...status, update_available: false, repository: {
    ...status.repository!, comparison: "identical",
  } }, caps)).toBe("installable");
  expect(desktopReleaseStatus(status, undefined)).toBe("unverified");
});

it.each([
  ["source", "privateUpdates.sourceOnly"],
  ["preparing", "privateUpdates.preparingRelease"],
  ["installable", "privateUpdates.installable"],
] as const)("About separates %s from source status", async (state, key) => {
  desktop();
  send.mockResolvedValueOnce(Response.json({ ...status, desktop_release_status: state }));
  render(<AboutSettingsPage />);
  await screen.findByText(key);
  expect(screen.getByText("Update available")).toBeTruthy();
  expect(Boolean(screen.queryByTestId("about-desktop-install-update-btn"))).toBe(state === "installable");
});

it("About freezes the confirmed release and key when another check finds a newer package", async () => {
  desktop();
  send.mockResolvedValueOnce(Response.json(status))
    .mockResolvedValueOnce(Response.json({ ...status, release: { ...release, version: "1.0.5", candidate_key: "other" } }))
    .mockResolvedValueOnce(Response.json(ready));
  render(<AboutSettingsPage />);
  fireEvent.click(await screen.findByTestId("about-desktop-install-update-btn"));
  fireEvent.click(screen.getByText("Check now"));
  await screen.findByText("v1.0.5");
  fireEvent.click(screen.getByText("Confirm"));
  await screen.findByTestId("about-desktop-restart-update-btn");
  expect(JSON.parse(send.mock.calls[2][1].body)).toMatchObject({
    core_version: "1.0.3", target_version: "1.0.4", release_key: release.candidate_key,
  });
});

it("About surfaces the expected and recovered runtime IDs and an explicit quarantine", async () => {
  desktop({ updateCapabilities: async () => ({ ...caps, lastUpdate: {
    expectedRuntimeId: "new", actualRuntimeId: "old", fallbackReason: "runtime_rollback",
  } }) });
  send.mockResolvedValueOnce(Response.json({
    ...status, desktop_update: { ...ready, status: "failed", error: "runtime_quarantined" },
  }));
  render(<AboutSettingsPage />);
  await screen.findByText("privateUpdates.rolledBack new old");
  expect(await screen.findByText("privateUpdates.quarantined")).toBeTruthy();
});

it("binds both staging and restart to a single signed candidate and rejects swapped results", async () => {
  const stage = vi.fn().mockResolvedValue({ ok: true, runtimeId: "core-4", coreVersion: "1.0.4" });
  const restart = vi.fn().mockResolvedValue({ ok: true, mode: "runtime", runtimeId: "other" });
  desktop({ stageRuntimeUpdate: stage, restartForUpdate: restart });
  send.mockResolvedValueOnce(Response.json(ready));
  await ensureDesktopRuntimeStaged({ ...ready, status: "staging" });
  expect(stage).toHaveBeenCalledWith({ ...identity, manifestPath: ready.manifest_path });
  expect(JSON.parse(send.mock.calls[0][1].body).operation_id).toBe("operation");
  expect(JSON.parse(send.mock.calls[0][1].body)).toMatchObject({ runtime_id: "core-4", manifest_sha256: ready.manifest_sha256 });
  await expect(restartDesktopForUpdate(ready)).rejects.toThrow("notReadyToRestart");
  expect(restart).toHaveBeenCalledWith({ ...identity, mode: "runtime" });
  expect(send).toHaveBeenCalledTimes(1);
});

it.each(["runtime_quarantined", "signature_invalid", "staging_unsupported", "shell_incompatible"])(
  "never downgrades an identified candidate on %s except for an incompatible shell", async code => {
    desktop({ stageRuntimeUpdate: async () => ({ ok: false, code }) });
    send.mockResolvedValueOnce(Response.json({ ...ready, status: "failed" }));
    await ensureDesktopRuntimeStaged({ ...ready, status: "staging" });
    expect(JSON.parse(send.mock.calls[0][1].body)).toMatchObject({
      error: code, fallback_to_installer: code === "shell_incompatible",
    });
  },
);

it("About keeps the application usable after asynchronous installer failure and allows retry", async () => {
  const restart = vi.fn().mockRejectedValue(new Error("spawn"));
  desktop({ restartForUpdate: restart });
  send.mockResolvedValueOnce(Response.json({ ...status, desktop_update: installer }))
    .mockResolvedValueOnce(Response.json({ ...installer, status: "failed", error: "privateUpdates.stageFailed" }));
  render(<AboutSettingsPage />);
  fireEvent.click(await screen.findByTestId("about-desktop-restart-update-btn"));
  await screen.findByText("privateUpdates.launchFailed");
  expect(restart).toHaveBeenCalledWith({
    mode: "installer", installerPath: "setup.exe", installerSha256: installer.installer_sha256,
    operationId: "operation", version: release.version,
  });
  expect(JSON.parse(send.mock.calls[1][1].body)).toMatchObject({
    operation_id: "operation", action: "failed", target_version: installer.version, sha256: installer.installer_sha256,
  });
  expect(screen.getByTestId("about-desktop-install-update-btn")).toBeTruthy();
});

it("only discards with a supporting shell and a matching transaction", async () => {
  const restart = vi.fn().mockResolvedValue({ ok: true, abandoned: true });
  desktop({ restartForUpdate: restart, updateCapabilities: async () => ({ ...caps, canDiscardUpdate: false }) });
  await expect(abandonDesktopUpdate(ready)).rejects.toThrow("notReadyToRestart");
  expect(restart).not.toHaveBeenCalled();
  desktop({ restartForUpdate: restart });
  send.mockResolvedValueOnce(Response.json({ ...status, desktop_update: ready }))
    .mockResolvedValueOnce(Response.json({ status: "idle" }));
  render(<AboutSettingsPage />);
  fireEvent.click(await screen.findByText("privateUpdates.discardUpdate"));
  await waitFor(() => expect(screen.queryByTestId("about-desktop-restart-update-btn")).toBeNull());
  expect(restart).toHaveBeenCalledWith({ ...identity, mode: "runtime", abandon: true });
  expect(JSON.parse(send.mock.calls[1][1].body)).toMatchObject({
    action: "abandon", target_version: ready.version, sha256: ready.manifest_sha256, runtime_id: ready.runtime_id,
  });
});

it("coalesces About and notifier requests until the installer has spawned", async () => {
  const restart = vi.fn().mockResolvedValue({ ok: true, mode: "installer" });
  desktop({ restartForUpdate: restart });
  send.mockResolvedValueOnce(Response.json({ ...installer, status: "restarting" }));
  const results = await Promise.all([restartDesktopForUpdate(installer), restartDesktopForUpdate({ ...installer })]);
  expect(results.map(next => next.status)).toEqual(["restarting", "restarting"]);
  expect(restart).toHaveBeenCalledTimes(1);
  expect(send).toHaveBeenCalledTimes(1);
  expect(JSON.parse(send.mock.calls[0][1].body)).toEqual({
    handled_by_shell: true, operation_id: installer.operation_id,
    target_version: installer.version, sha256: installer.installer_sha256,
  });
});

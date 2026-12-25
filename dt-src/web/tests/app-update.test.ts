import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";

import {
  applyDesktopUpdate,
  checkAppUpdate,
  appUpdateIndicator,
  desktopReleaseStatus,
  desktopUpdateIsActive,
  ensureDesktopRuntimeStaged,
  fetchAppUpdateJob,
  fetchAppUpdateStatus,
  requestAppUpdate,
  restartDesktopForUpdate,
  setAppUpdateChecks,
  subscribeAppUpdateStatus,
  updateJobIsActive,
} from "../lib/app-update";

const statusPayload = {
  current_version: "1.6.1",
  check_enabled: true,
  checked_at: "2026-08-30T00:00:00Z",
  cached: false,
  check_error: "",
  update_available: true,
  release: {
    version: "1.7.0",
    name: "DeepTutor 1.7",
    published_at: "2026-08-30T00:00:00Z",
    url: "https://github.com/HKUDS/DeepTutor/releases/tag/v1.7.0",
    excerpt: "A stable release.",
    migration_warning: false,
  },
  installation: {
    mode: "pypi",
    automatic_update: true,
    command: "pip install -U deeptutor",
    reason: "",
  },
  launcher_managed: true,
  is_admin: true,
  job: null,
} as const;

const jobPayload = {
  id: "job-1",
  status: "pending",
  current_version: "1.6.1",
  target_version: "1.7.0",
  created_at: "2026-08-30T00:00:00Z",
  started_at: null,
  finished_at: null,
  error: null,
  restart_count: 0,
} as const;

test("app update client uses the canonical system routes", async () => {
  const requests: Array<{ path: string; method: string; body?: string }> = [];
  const signals: Array<{ version?: string; error: string }> = [];
  const unsubscribe = subscribeAppUpdateStatus((signal) => {
    signals.push({
      version: signal.status?.current_version,
      error: signal.error,
    });
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    requests.push({
      path: String(input),
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : undefined,
    });
    const updateRequest =
      String(input) === "/api/system/update?dt_workspace=" && init?.method === "POST";
    const body =
      String(input).endsWith("/job?dt_workspace=") || updateRequest
        ? jobPayload
        : statusPayload;
    return new Response(JSON.stringify(body), {
      status: updateRequest ? 202 : 200,
      headers: { "content-type": "application/json" },
    });
  };

  try {
    assert.equal((await fetchAppUpdateStatus()).current_version, "1.6.1");
    assert.equal((await checkAppUpdate()).release?.version, "1.7.0");
    assert.equal((await setAppUpdateChecks(false)).check_enabled, true);
    assert.equal((await requestAppUpdate()).id, "job-1");
    assert.equal((await fetchAppUpdateJob())?.id, "job-1");
  } finally {
    globalThis.fetch = originalFetch;
    unsubscribe();
  }

  assert.deepEqual(
    requests.map(({ path, method }) => ({ path, method })),
    [
      { path: "/api/system/update?dt_workspace=", method: "GET" },
      { path: "/api/system/update/check?dt_workspace=", method: "POST" },
      { path: "/api/system/update/settings?dt_workspace=", method: "PUT" },
      { path: "/api/system/update?dt_workspace=", method: "POST" },
      { path: "/api/system/update/job?dt_workspace=", method: "GET" },
    ],
  );
  assert.equal(requests[2]?.body, JSON.stringify({ enabled: false }));
  assert.equal(
    requests[3]?.body,
    JSON.stringify({ confirmation: "update-and-restart" }),
  );
  assert.deepEqual(signals, [
    { version: "1.6.1", error: "" },
    { version: "1.6.1", error: "" },
    { version: "1.6.1", error: "" },
  ]);
});

test("failed version checks notify compact status surfaces", async () => {
  const signals: string[] = [];
  const unsubscribe = subscribeAppUpdateStatus((signal) =>
    signals.push(signal.error),
  );
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: "Unable to check for updates" }), {
      status: 503,
      headers: { "content-type": "application/json" },
    });

  try {
    await assert.rejects(checkAppUpdate(), /Unable to check for updates/);
  } finally {
    globalThis.fetch = originalFetch;
    unsubscribe();
  }

  assert.deepEqual(signals, ["Unable to check for updates"]);
});

test("app update client preserves FastAPI error details", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async () =>
    new Response(
      JSON.stringify({ detail: "Finish the active conversation." }),
      {
        status: 409,
        headers: { "content-type": "application/json" },
      },
    );

  try {
    await assert.rejects(requestAppUpdate(), /Finish the active conversation/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("only non-terminal desktop update phases remain active", () => {
  for (const status of ["downloading", "verifying", "staging", "launching", "restarting"] as const) {
    assert.equal(desktopUpdateIsActive(status), true);
  }
  for (const status of ["idle", "ready_to_restart", "failed", "launched"] as const) {
    assert.equal(desktopUpdateIsActive(status), false);
  }
});

test("Plan 2 desktop update bridges Electron runtime staging single-flight and hot-switch restart", async () => {
  const requests: Array<{ path: string; method: string; body?: string }> = [];
  let stageCalls = 0;
  const restartCalls: Array<Record<string, unknown>> = [];
  const originalFetch = globalThis.fetch;
  const originalWindow = (globalThis as { window?: unknown }).window;

  (globalThis as { window?: unknown }).window = {
    location: { search: "", origin: "http://127.0.0.1:3782", href: "http://127.0.0.1:3782/" },
    deeptutorDesktop: {
      updateCapabilities: async () => ({
        mode: "bundled",
        platform: "win32",
        arch: "x64",
        shellVersion: "1.0.1",
        coreVersion: "1.0.1",
        runtimeHotSwitch: true,
        silentInstaller: true,
      }),
      stageRuntimeUpdate: async ({ manifestPath }: { manifestPath: string }) => {
        stageCalls += 1;
        assert.match(manifestPath, /manifest\.json$/);
        return { ok: true, runtimeId: "1.0.2-abc-x64", coreVersion: "1.0.2" };
      },
      restartForUpdate: async (input: Record<string, unknown>) => {
        restartCalls.push(input);
        return { ok: true, mode: input.mode };
      },
    },
  };

  globalThis.fetch = async (input, init) => {
    const url = String(input);
    requests.push({
      path: url,
      method: init?.method ?? "GET",
      body: typeof init?.body === "string" ? init.body : undefined,
    });
    if (url.includes("/update/desktop/apply")) {
      return new Response(
        JSON.stringify({
          status: "downloading",
          strategy: "runtime",
          version: "1.0.2",
          installer_name: "open-deeptutor-core-1.0.2-abc-x64.tar.gz",
          downloaded_bytes: 0,
          total_bytes: 1000,
          percent: 0,
          installer_path: "",
          manifest_path: "",
          error: "",
          updated_at: "2026-12-11T00:00:00Z",
        }),
        { status: 202, headers: { "content-type": "application/json" } },
      );
    }
    if (url.includes("/update/desktop/stage-complete")) {
      return new Response(
        JSON.stringify({
          status: "ready_to_restart",
          strategy: "runtime",
          version: "1.0.2",
          installer_name: "open-deeptutor-core-1.0.2-abc-x64.tar.gz",
          downloaded_bytes: 1000,
          total_bytes: 1000,
          percent: 100,
          installer_path: "C:/tmp/archive.tar.gz",
          manifest_path: "C:/tmp/manifest.json",
          error: "",
          updated_at: "2026-12-11T00:00:01Z",
        }),
        { status: 200, headers: { "content-type": "application/json" } },
      );
    }
    return new Response(
      JSON.stringify({
        status: "restarting",
        strategy: "runtime",
        version: "1.0.2",
        installer_name: "open-deeptutor-core-1.0.2-abc-x64.tar.gz",
        downloaded_bytes: 1000,
        total_bytes: 1000,
        percent: 100,
        installer_path: "C:/tmp/archive.tar.gz",
        manifest_path: "C:/tmp/manifest.json",
        error: "",
        updated_at: "2026-12-11T00:00:02Z",
      }),
      { status: 200, headers: { "content-type": "application/json" } },
    );
  };

  try {
    const started = await applyDesktopUpdate();
    assert.equal(started.strategy, "runtime");
    assert.deepEqual(JSON.parse(requests[0].body || "{}"), {
      confirmation: "update-and-restart",
      prefer_runtime: true,
      shell_version: "1.0.1",
    });

    const stagingState = {
      ...started,
      status: "staging" as const,
      manifest_path: "C:/tmp/manifest.json",
    };
    const [a, b] = await Promise.all([
      ensureDesktopRuntimeStaged(stagingState),
      ensureDesktopRuntimeStaged(stagingState),
    ]);
    assert.equal(stageCalls, 1);
    assert.equal(a.status, "ready_to_restart");
    assert.equal(b.status, "ready_to_restart");

    const restarted = await restartDesktopForUpdate(a);
    assert.equal(restarted.status, "restarting");
    assert.deepEqual(restartCalls, [{ mode: "runtime" }]);
  } finally {
    globalThis.fetch = originalFetch;
    if (originalWindow === undefined) {
      delete (globalThis as { window?: unknown }).window;
    } else {
      (globalThis as { window?: unknown }).window = originalWindow;
    }
  }
});

test("only non-terminal jobs remain active", () => {
  for (const status of [
    "pending",
    "handoff",
    "running",
    "restarting",
  ] as const) {
    assert.equal(updateJobIsActive(status), true);
  }
  assert.equal(updateJobIsActive("succeeded"), false);
  assert.equal(updateJobIsActive("failed"), false);
});

test("sidebar presents the update state as a clickable status dot", () => {
  const badge = readFileSync(
    path.join(process.cwd(), "components", "sidebar", "VersionBadge.tsx"),
    "utf8",
  );
  const shell = readFileSync(
    path.join(process.cwd(), "components", "sidebar", "WorkspaceSidebar.tsx"),
    "utf8",
  );

  assert.match(badge, /subscribeAppUpdateStatus/);
  assert.match(badge, /appUpdateIndicator\(status, error\)/);
  assert.match(badge, /var\(--success\)/);
  assert.match(badge, /var\(--destructive\)/);
  assert.match(badge, /href="\/settings\/about"/);
  assert.match(badge, /aria-label=\{state\.label/);
  assert.doesNotMatch(badge, /displayTag/);
  assert.doesNotMatch(shell, /GitHubMarkLink/);
  assert.doesNotMatch(shell, /GITHUB_REPO_URL/);
});

test("private update indicators require verified commit equality and never reuse a failed green result", () => {
  const repository = {
    repository: "ojos0885/Lucern", url: "https://github.com/ojos0885/Lucern",
    branch: "main", current_revision: "a".repeat(40), latest_revision: "a".repeat(40),
    comparison: "identical" as const, dirty: false, compare_url: "", checked: true,
  };
  const current = { ...statusPayload, repository, update_available: false };
  assert.equal(appUpdateIndicator(current).kind, "current");
  assert.equal(appUpdateIndicator({ ...current, check_error: "access denied" }).kind, "error");
  assert.equal(appUpdateIndicator(current, "offline").kind, "error");
  assert.equal(appUpdateIndicator({ ...current, repository: undefined }).kind, "unknown");
  assert.equal(appUpdateIndicator({ ...current, repository: { ...repository, dirty: true } }).kind, "unknown");
  for (const comparison of ["ahead", "diverged", "modified", "unknown"] as const) {
    assert.equal(appUpdateIndicator({ ...current, repository: { ...repository, comparison } }).kind, "unknown");
  }
  assert.equal(appUpdateIndicator({ ...current, repository: { ...repository, comparison: "behind" } }).kind, "update");
  assert.equal(appUpdateIndicator({ ...current, check_enabled: false }).kind, "current"); // an explicit manual check
  assert.equal(appUpdateIndicator({ ...current, check_enabled: false, repository: undefined }).kind, "disabled");
});

test("Microsoft Store managed capabilities suppress in-app installable status", () => {
  const status = {
    ...statusPayload,
    current_version: "1.3.1",
    desktop_installer_supported: true,
    desktop_runtime_supported: true,
    release: {
      ...statusPayload.release,
      version: "1.3.2",
      installer_url: "https://releases.lucern.cc/Setup.exe",
      checksums_url: "https://releases.lucern.cc/SHA256SUMS.txt",
    },
  };
  assert.equal(
    desktopReleaseStatus(status, {
      mode: "bundled",
      platform: "win32",
      arch: "x64",
      shellVersion: "1.3.1",
      coreVersion: "1.3.1",
      runtimeHotSwitch: false,
      silentInstaller: false,
      canDiscardUpdate: false,
      storeManaged: true,
      storeUpdatesUri: "ms-windows-store://downloadsandupdates",
    }),
    "current",
  );
  const behindStatus = {
    ...status,
    repository: {
      repository: "ojos0885/Lucern",
      url: "https://github.com/ojos0885/Lucern",
      branch: "main",
      current_revision: "a".repeat(40),
      latest_revision: "b".repeat(40),
      comparison: "behind" as const,
      dirty: false,
      compare_url: "",
      checked: true,
    },
  };
  assert.deepEqual(appUpdateIndicator(behindStatus, "", { storeManaged: true }), {
    kind: "current",
    label: "privateUpdates.storeManagedStatus",
  });
});

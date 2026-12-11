import { spawn, spawnSync, type ChildProcess } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const CONFIGURED_WEB_URL = (
  process.env.G0_LIVE_BASE_URL ||
  process.env.WEB_BASE_URL ||
  ""
).trim();

const CONFIGURED_BACKEND_URL = (
  process.env.G0_BACKEND_URL || ""
).trim();

const ISOLATED_BACKEND_PORT = 18001;
const ISOLATED_FRONTEND_PORT = 13782;
const ISOLATED_BACKEND_URL = `http://127.0.0.1:${ISOLATED_BACKEND_PORT}`;
const ISOLATED_WEB_URL = `http://127.0.0.1:${ISOLATED_FRONTEND_PORT}`;

const DT_SRC_ROOT = path.resolve(__dirname, "../../..");
const PDF_FIXTURE_PATH = path.join(
  DT_SRC_ROOT,
  "tests",
  "fixtures",
  "lightrag_bridge",
  "original.pdf",
);

function assertSafeIsolatedUrls(webUrl: string, backendUrl: string): void {
  for (const [label, raw] of [
    ["WEB_BASE_URL/G0_LIVE_BASE_URL", webUrl],
    ["G0_BACKEND_URL", backendUrl],
  ] as const) {
    if (!raw) continue;
    const parsed = new URL(raw);
    if (parsed.port === "8001" || parsed.port === "3782") {
      throw new Error(
        `${label} targets forbidden live desktop port ${parsed.port} (${raw}). Use isolated ports 18001/13782 only.`,
      );
    }
  }
}

async function waitForHttpReady(
  url: string,
  timeoutMs: number,
  label: string,
): Promise<void> {
  const deadline = Date.now() + timeoutMs;
  let lastError = "";
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
      lastError = `HTTP ${res.status}`;
    } catch (err) {
      lastError = err instanceof Error ? err.message : String(err);
    }
    await new Promise((r) => setTimeout(r, 400));
  }
  throw new Error(`${label} did not become ready at ${url} within ${timeoutMs}ms (${lastError})`);
}

function killProcessTree(proc: ChildProcess | null): void {
  if (!proc || proc.pid === undefined) return;
  try {
    if (process.platform === "win32") {
      spawnSync("taskkill", ["/T", "/F", "/PID", String(proc.pid)], {
        stdio: "ignore",
      });
    } else {
      proc.kill("SIGKILL");
    }
  } catch {
    // Best-effort cleanup
  }
}

interface IsolatedServerHandle {
  webUrl: string;
  backendUrl: string;
  cleanup: () => void;
}

async function ensureIsolatedServers(): Promise<IsolatedServerHandle> {
  if (CONFIGURED_WEB_URL) {
    const backendUrl = CONFIGURED_BACKEND_URL || ISOLATED_BACKEND_URL;
    assertSafeIsolatedUrls(CONFIGURED_WEB_URL, backendUrl);
    return {
      webUrl: CONFIGURED_WEB_URL,
      backendUrl,
      cleanup: () => {},
    };
  }

  assertSafeIsolatedUrls(ISOLATED_WEB_URL, ISOLATED_BACKEND_URL);

  const tempHome = fs.mkdtempSync(path.join(os.tmpdir(), "lucern-kb-e2e-"));
  const tempDataDir = path.join(tempHome, "data");
  fs.mkdirSync(tempDataDir, { recursive: true });

  const pythonBin =
    process.platform === "win32"
      ? path.join(DT_SRC_ROOT, ".venv", "Scripts", "python.exe")
      : path.join(DT_SRC_ROOT, ".venv", "bin", "python");
  const standaloneServer = path.join(
    DT_SRC_ROOT,
    "web",
    ".next",
    "standalone",
    "server.js",
  );
  if (!fs.existsSync(pythonBin)) {
    throw new Error(`Python venv executable not found: ${pythonBin}`);
  }
  if (!fs.existsSync(standaloneServer)) {
    throw new Error(`Next standalone server not found: ${standaloneServer}`);
  }

  const sharedEnv: NodeJS.ProcessEnv = {
    ...process.env,
    DEEPTUTOR_HOME: tempHome,
    DEEPTUTOR_DATA_DIR: tempDataDir,
    DEEPTUTOR_BIND_HOST: "127.0.0.1",
    BACKEND_PORT: String(ISOLATED_BACKEND_PORT),
    FRONTEND_PORT: String(ISOLATED_FRONTEND_PORT),
    DEEPTUTOR_API_BASE_URL: ISOLATED_BACKEND_URL,
    NEXT_PUBLIC_API_BASE: ISOLATED_BACKEND_URL,
    DEEPTUTOR_AUTH_ENABLED: "false",
    NEXT_PUBLIC_AUTH_ENABLED: "false",
    PYTHONPATH: DT_SRC_ROOT,
  };

  let backendProc: ChildProcess | null = null;
  let webProc: ChildProcess | null = null;

  const cleanup = () => {
    killProcessTree(webProc);
    killProcessTree(backendProc);
    webProc = null;
    backendProc = null;
    try {
      fs.rmSync(tempHome, { recursive: true, force: true });
    } catch {
      // Best-effort temp cleanup
    }
  };

  try {
    backendProc = spawn(pythonBin, ["-m", "deeptutor.api.main"], {
      cwd: DT_SRC_ROOT,
      env: sharedEnv,
      stdio: "pipe",
    });

    await waitForHttpReady(
      `${ISOLATED_BACKEND_URL}/health/ready`,
      60_000,
      "Isolated FastAPI backend",
    );

    webProc = spawn(process.execPath, [standaloneServer], {
      cwd: path.dirname(standaloneServer),
      env: {
        ...sharedEnv,
        PORT: String(ISOLATED_FRONTEND_PORT),
        HOSTNAME: "127.0.0.1",
      },
      stdio: "pipe",
    });

    await waitForHttpReady(
      `${ISOLATED_WEB_URL}/login`,
      45_000,
      "Isolated Next.js standalone server",
    );

    return {
      webUrl: ISOLATED_WEB_URL,
      backendUrl: ISOLATED_BACKEND_URL,
      cleanup,
    };
  } catch (err) {
    cleanup();
    throw err;
  }
}

async function applyClientPrefs(page: Page): Promise<void> {
  await page.addInitScript(() => {
    localStorage.setItem("deeptutor-language", "zh");
    localStorage.setItem("deeptutor-response-language", "zh");
    localStorage.setItem("deeptutor-onboarding-dismissed", "1");
  });
}

test.describe("R1.0_KB_Open_Reading_Live_E2E", () => {
  test.describe.configure({ mode: "serial" });

  test("uploads real PDF to KB, clicks 打开阅读, and opens PDF reader with 0 error toasts", async ({
    browser,
  }) => {
    test.setTimeout(180_000);
    expect(
      fs.existsSync(PDF_FIXTURE_PATH),
      `Missing fixture PDF at ${PDF_FIXTURE_PATH}`,
    ).toBe(true);

    const server = await ensureIsolatedServers();
    const liveUrl = (routePath: string) => new URL(routePath, server.webUrl).toString();

    const ctx = await browser.newContext({
      viewport: { width: 1280, height: 800 },
    });
    const page = await ctx.newPage();

    try {
      await applyClientPrefs(page);

      const kbName = `kb-open-read-${Date.now()}`;
      const pdfBytes = fs.readFileSync(PDF_FIXTURE_PATH);

      const createRes = await page.request.post(liveUrl("/api/knowledge-bases"), {
        multipart: {
          name: kbName,
          rag_provider: "native",
          files: {
            name: "original.pdf",
            mimeType: "application/pdf",
            buffer: pdfBytes,
          },
        },
      });
      expect(
        createRes.ok(),
        `POST /api/knowledge-bases failed with ${createRes.status()}: ${await createRes.text()}`,
      ).toBe(true);
      const created = (await createRes.json()) as { id?: string; name?: string };
      const kbRef = created.id || `account:kb:${kbName}`;

      const seenErrorToasts: string[] = [];
      const seenEnsureResponses: Array<{
        status: number;
        body: Record<string, unknown> | null;
      }> = [];

      page.on("response", async (res) => {
        if (res.url().includes("/api/reading/materials/ensure")) {
          let parsed: Record<string, unknown> | null = null;
          try {
            parsed = (await res.json()) as Record<string, unknown>;
          } catch {
            parsed = null;
          }
          seenEnsureResponses.push({ status: res.status(), body: parsed });
        }
      });

      await page.goto(liveUrl("/knowledge-bases"), { waitUntil: "domcontentloaded" });

      const kbCard = page.getByTestId(`textbook-work-card-${kbRef}`);
      await expect(kbCard).toBeVisible({ timeout: 30_000 });

      const readBtn = page.getByTestId(`work-card-read-${kbRef}`);
      await expect(readBtn).toBeVisible({ timeout: 30_000 });
      await expect(readBtn).toBeEnabled({ timeout: 30_000 });

      const ensurePromise = page.waitForResponse(
        (res) =>
          res.url().includes("/api/reading/materials/ensure") &&
          res.request().method() === "POST",
        { timeout: 30_000 },
      );

      await readBtn.click();
      const ensureRes = await ensurePromise;
      expect(ensureRes.status()).toBe(200);
      const ensureBody = (await ensureRes.json()) as {
        available?: boolean;
        material_id?: string;
        reused?: boolean;
      };
      expect(ensureBody.available).toBe(true);
      expect(ensureBody.material_id).toBeTruthy();

      await expect(page).toHaveURL(/\/learning\/reading\//, { timeout: 30_000 });
      await expect(page.locator(".dt-pdf-page").first()).toBeVisible({
        timeout: 30_000,
      });

      const errorToasts = page.locator('[data-toast-tone="error"]');
      const errorCount = await errorToasts.count();
      for (let i = 0; i < errorCount; i += 1) {
        seenErrorToasts.push(await errorToasts.nth(i).innerText());
      }
      expect(
        seenErrorToasts,
        `Unexpected error toasts shown: ${seenErrorToasts.join(" | ")}`,
      ).toEqual([]);

      const bodyText = await page.locator("body").innerText();
      expect(bodyText).not.toContain("indexed digest does not match the file");
      expect(seenEnsureResponses.length).toBeGreaterThanOrEqual(1);
      expect(
        JSON.stringify(seenEnsureResponses),
      ).not.toContain("indexed digest does not match the file");

      // Second click on 打开阅读 should reuse the registered material cleanly.
      await page.goto(liveUrl("/knowledge-bases"), { waitUntil: "domcontentloaded" });
      const readBtnAgain = page.getByTestId(`work-card-read-${kbRef}`);
      await expect(readBtnAgain).toBeVisible({ timeout: 30_000 });
      await expect(readBtnAgain).toBeEnabled({ timeout: 30_000 });

      const secondEnsurePromise = page.waitForResponse(
        (res) =>
          res.url().includes("/api/reading/materials/ensure") &&
          res.request().method() === "POST",
        { timeout: 30_000 },
      );
      await readBtnAgain.click();
      const secondEnsureRes = await secondEnsurePromise;
      expect(secondEnsureRes.status()).toBe(200);
      const secondEnsureBody = (await secondEnsureRes.json()) as {
        available?: boolean;
        material_id?: string;
        reused?: boolean;
      };
      expect(secondEnsureBody.available).toBe(true);
      expect(secondEnsureBody.material_id).toBe(ensureBody.material_id);
      expect(secondEnsureBody.reused).toBe(true);

      await expect(page).toHaveURL(/\/learning\/reading\//, { timeout: 30_000 });
      await expect(page.locator(".dt-pdf-page").first()).toBeVisible({
        timeout: 30_000,
      });
      expect(await page.locator('[data-toast-tone="error"]').count()).toBe(0);
    } finally {
      await ctx.close();
      server.cleanup();
    }
  });
});

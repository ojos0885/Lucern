import { expect, test, type BrowserContext } from "@playwright/test";
import { readFileSync } from "node:fs";
import path from "node:path";
import { mockUiRuntime } from "./fixtures/ui-runtime";
import type { OperationUsageReceipt } from "@/lib/operation-usage";

const workspaceId = "m1-synthetic-reading";
const materialId = "m1-synthetic-material";
const firstSession = "m1-synthetic-first";
const otherSession = "m1-synthetic-legacy";
const requestedModel = "synthetic-request-" + "long-model-".repeat(9);

async function fixture(context: BrowserContext, baseURL: string, theme: string, language: string) {
  const cookie = process.env.DEEPTUTOR_ACCEPTANCE_COOKIE;
  if (!cookie) throw new Error("A valid ephemeral cookie is required; production server auth remains enabled");
  await context.addCookies(cookie.split(";").map(part => {
    const [name, ...value] = part.trim().split("=");
    return { name, value: value.join("="), url: baseURL, httpOnly: true, sameSite: "Lax" as const };
  }));
  await context.route("**/*", route => new URL(route.request().url()).origin === baseURL ? route.continue() : route.abort("blockedbyclient"));
  await mockUiRuntime(context, { theme, language });
  await context.routeWebSocket("**/ws*", socket => socket.close());
  const attempts: Array<{ session_id: string; locator: number }> = [];
  const submissions: Array<{ session_id: string; locator: number }> = [];
  const receipts: OperationUsageReceipt[] = [];
  const material = {
    material_id: materialId, content_id: materialId, filename: "synthetic-m1.md", title: "Synthetic M1 reading",
    source_kind: "file", source_url: "", mime: "text/markdown", render_mode: "text", cover_url: "", duration_seconds: 0,
    status: "ready", progress: 100, error_code: "", error_detail: "", created_at: 1, updated_at: 2, last_opened_at: 2,
    size_bytes: 100, unit_count: 1, collections: [], unit: "section", byte_size: 100, char_count: 100, has_raw_view: false,
    revision: 3, annotation_count: 0, outline: [], outline_text: "", unit_refs: [],
  };
  const sessions = [firstSession, otherSession].map(sessionId => ({
    session_id: sessionId, id: sessionId, title: sessionId, capability: "immersive_reading", created_at: 1, updated_at: 2,
    status: "idle", message_count: 0, messages: [], preferences: { reading_workspace_id: workspaceId }, linked_session_ids: [],
  }));
  const workspace = { workspace_id: workspaceId, title: "Synthetic M1 reading", description: "Synthetic fixture only", active_material_id: materialId, created_at: 1, updated_at: 2, tabs: [{ material, tab_order: 0, pinned: false, opened: true, added_at: 1 }] };
  const questions = [{ id: "m1-question", prompt: "Which synthetic option matches this page?", choices: ["Synthetic A", "Synthetic B"], correct_choice_index: 1 }];
  const successReceipt: OperationUsageReceipt = {
    schema_version: 1, operation_id: "operation-m1-success", task_kind: "reading_quiz", status: "completed", session_id: firstSession,
    complete: true, pending_calls: 0, source_reference: { material_id: materialId, locator: 1, revision: 3 },
    call_details: [
      { call_id: "request-first", requested_model: requestedModel, provider: "synthetic-provider-a", status: "failed", estimated: true, total_tokens: 2 },
      { call_id: "request-retry", requested_model: requestedModel, reported_model: "provider-reported-id", provider: "synthetic-provider-b", status: "completed", estimated: false, total_tokens: 8 },
    ],
  };
  await context.route("**/api/**", async route => {
    const request = route.request(); const url = new URL(request.url()); const pathname = url.pathname;
    const json = (payload: unknown) => route.fulfill({ json: payload });
    if (request.method() === "POST" && pathname === `/api/reading/materials/${materialId}/extensions/quiz/actions/start`) {
      const body = request.postDataJSON() as { session_id: string; locator: number };
      attempts.push(body);
      if (attempts.length === 1) {
        const failedReceipt = { ...successReceipt, operation_id: "operation-m1-timeout", status: "failed", complete: false, pending_calls: 1, total_calls: 0, call_details: [] };
        receipts.push(failedReceipt);
        return route.fulfill({ status: 504, json: { detail: { message: "Synthetic provider timeout", usage_receipt: failedReceipt } } });
      }
      if (body.session_id === firstSession) receipts.push(successReceipt);
      return json({ type: "quiz", title: "Synthetic quiz", message: "", payload: { questions }, ...(body.session_id === firstSession ? { usage_receipt: successReceipt } : {}) });
    }
    if (request.method() === "POST" && pathname === `/api/reading/materials/${materialId}/extensions/quiz/answers`) {
      const body = request.postDataJSON(); submissions.push(body);
      return json({ answers: [{ question_id: "m1-question", is_correct: false, result: "incorrect" }], ...(body.session_id === firstSession ? { grading_method: "stored_answer_key", generation_usage_receipts: [successReceipt] } : {}) });
    }
    if (request.method() !== "GET") return route.fallback();
    if (pathname === "/api/auth/status") return json({ enabled: true, authenticated: true, role: "user", user_id: "m1-fixture", preset: "learner" });
    if (pathname === "/api/auth/profile/learner-profile") return json({ learner_profile: { age: 12 } });
    if (pathname === "/api/reading/extensions") return json([{ id: "quiz", name: "Quiz", version: "1", protocol_version: "1", actions: [{ id: "start", label: "Quiz me", trigger: "toolbar", requires: [] }], result_types: ["quiz"] }]);
    if (pathname === `/api/reading/workspaces/${workspaceId}`) return json({ workspace, sessions });
    if (pathname === `/api/reading/workspaces/${workspaceId}/sessions` || pathname === "/api/sessions") return json({ sessions });
    const session = sessions.find(item => pathname === `/api/sessions/${item.session_id}`);
    if (session) return json(session);
    if (pathname === "/api/reading/materials") return json([material]);
    if (pathname === `/api/reading/materials/${materialId}`) return json(material);
    if (pathname.endsWith("/units/1")) return json({ locator: 1, unit: "section", text: "# Synthetic page\n\nThis fixture contains no real learner data or textbook answers." });
    if (pathname.endsWith("/annotations") || pathname.endsWith("/bookmarks")) return json([]);
    if (pathname.endsWith("/position")) return json({ locator: 1, progress: 0, updated_at: 2 });
    if (pathname === "/api/reading/supported-formats") return json({ extensions: [".md"], max_bytes: 1024, raw_view_extensions: [] });
    if (pathname.includes("/ask-hint")) return json({ hint: "Synthetic hint" });
    return route.fallback();
  });
  return { attempts, submissions, receipts };
}

for (const [index, theme] of ["snow", "light", "dark", "glacier", "study"].entries()) {
  for (const width of [1440, 390]) {
    const language = width === 390 ? "zh" : "en";
    const motion = index % 2 ? "no-preference" : "reduce";
    test(`M1 HTTP quiz receipt ${theme}/${language}/${width}/${motion}`, async ({ browser }, info) => {
      const baseURL = process.env.S1_M1_TEST_URL;
      if (!baseURL || !/^http:\/\/127\.0\.0\.1:\d+$/.test(baseURL)) throw new Error("Use only the isolated loopback build");
      const labels = JSON.parse(readFileSync(path.join(process.cwd(), "locales", language, "app.json"), "utf8"));
      const t = (key: string) => labels[key] || key;
      const context = await browser.newContext({ baseURL, viewport: { width, height: width === 390 ? 844 : 1000 }, reducedMotion: motion });
      try {
        const evidence = await fixture(context, baseURL, theme, language);
        const page = await context.newPage(); const errors: string[] = [];
        page.on("pageerror", error => errors.push(error.message));
        await page.goto(`/learning/reading/${workspaceId}/sessions/${firstSession}`);
        const toolbar = page.locator('[data-reading-presentation="older"]');
        const quiz = toolbar.getByRole("button", { name: t("Quiz me"), exact: true });
        await quiz.click();
        await expect(page.getByRole("alert").filter({ hasText: "Synthetic provider timeout" }).last()).toBeVisible();
        await page.getByText(t("Model request details"), { exact: true }).click();
        await expect(page.getByText(t("Some model requests have not finished; usage may be incomplete."), { exact: true })).toBeVisible();
        await page.screenshot({ path: info.outputPath("pending-failure.png"), animations: "disabled" });
        await quiz.click();
        const summary = page.getByText(t("Generation request details"), { exact: true });
        await summary.click();
        await expect(page.getByRole("alert").filter({ hasText: "Synthetic provider timeout" })).toHaveCount(0);
        const details = summary.locator("..");
        await expect(details.getByRole("listitem")).toHaveCount(2);
        await expect(details).toContainText("synthetic-provider-a");
        await expect(details).toContainText("synthetic-provider-b");
        await expect(details).toContainText("provider-reported-id");
        await expect(details).toContainText("operation-m1-success");
        await expect(details).toContainText(firstSession);
        const geometry = await details.evaluate(element => { const box = element.getBoundingClientRect(); return { left: box.left, right: box.right, width: innerWidth, scrollWidth: element.scrollWidth, clientWidth: element.clientWidth }; });
        expect(geometry.left).toBeGreaterThanOrEqual(0);
        expect(geometry.right).toBeLessThanOrEqual(geometry.width);
        expect(geometry.scrollWidth).toBeLessThanOrEqual(geometry.clientWidth + 1);
        await page.screenshot({ path: info.outputPath("generation-receipt.png"), animations: "disabled" });
        await summary.focus(); await page.keyboard.press("Enter");
        await expect(details).not.toHaveAttribute("open"); await expect(summary).toBeFocused();
        await page.getByRole("button", { name: "A. Synthetic A", exact: true }).click();
        await expect(page.getByText(t("Checked against the saved answer; no model was called for grading."), { exact: true })).toBeVisible();
        expect(evidence.submissions[0].session_id).toBe(firstSession);
        await page.goto(`/learning/reading/${workspaceId}/sessions/${otherSession}`);
        await expect(page.getByText("operation-m1-success", { exact: true })).toHaveCount(0);
        await quiz.click(); await summary.click();
        await expect(page.getByText(t("Request details were not recorded for this action."), { exact: true })).toBeVisible();
        await page.getByRole("button", { name: "A. Synthetic A", exact: true }).click();
        await expect(page.getByText(t("Grading method was not recorded."), { exact: true })).toBeVisible();
        expect(evidence.attempts.map(item => item.session_id)).toEqual([firstSession, firstSession, otherSession]);
        expect(evidence.submissions.map(item => item.session_id)).toEqual([firstSession, otherSession]);
        expect(errors).toEqual([]);
        await info.attach("fixture-evidence", { body: JSON.stringify({ ...evidence, theme, language, width, motion, geometry, pageErrors: errors, scope: "Synthetic learner-preset HTTP toolbar only. No real age/config/data changes. Adult Quiz me still uses the durable deep_question turn. All API/WS traffic intercepted; server auth remains enabled." }, null, 2), contentType: "application/json" });
      } finally { await context.close(); }
    });
  }
}

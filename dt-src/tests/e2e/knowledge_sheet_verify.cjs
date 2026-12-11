"use strict";

const assert = require("node:assert/strict");
const { spawn, spawnSync } = require("node:child_process");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");

const DT_SRC_ROOT = path.resolve(__dirname, "../..");
const WEB_ROOT = path.join(DT_SRC_ROOT, "web");
const STANDALONE_SERVER = path.join(WEB_ROOT, ".next", "standalone", "server.js");
const GOLDEN_FIXTURE = path.join(
  DT_SRC_ROOT,
  "tests",
  "fixtures",
  "knowledge_sheet",
  "golden_deck_v1.json",
);
const VENV_PYTHON = path.join(DT_SRC_ROOT, ".venv", "Scripts", "python.exe");
const PYTHON_BIN = fs.existsSync(VENV_PYTHON) ? VENV_PYTHON : "python";
const { chromium } = require(
  require.resolve("playwright", { paths: [WEB_ROOT] }),
);

function findFreePort() {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.unref();
    srv.on("error", reject);
    srv.listen(0, "127.0.0.1", () => {
      const addr = srv.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      srv.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

async function waitForHttpReady(url, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  let lastErr = null;
  while (Date.now() < deadline) {
    try {
      const status = await new Promise((resolve, reject) => {
        const req = http.get(url, (res) => {
          res.resume();
          resolve(res.statusCode || 0);
        });
        req.on("error", reject);
        req.setTimeout(1500, () => {
          req.destroy(new Error("timeout"));
        });
      });
      if (status > 0 && status < 500) return;
    } catch (err) {
      lastErr = err;
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  throw new Error(`Timed out waiting for ${url}: ${lastErr}`);
}

function startBackendServer(port, tempHome, fixturePath) {
  const pyScript = `
import json, os, sys
from pathlib import Path

os.environ["DEEPTUTOR_HOME"] = sys.argv[2]
os.environ["DEEPTUTOR_DATA_DIR"] = str(Path(sys.argv[2]) / "data")

from fastapi import FastAPI
import uvicorn
import deeptutor.multi_user.learning_access as la
from deeptutor.services.path_service import PathService
from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet import save_deck
import deeptutor.api.routers.reading as reading_mod
from deeptutor.api.routers.reading_knowledge_sheet import router as ks_router

PathService.reset_instance()
fixture = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
mid = "rm_a1b2c3d4e5f6"
catalog = ReadingCatalogStore()
catalog.upsert_material(
    content_id="a1b2c3d4e5f60002",
    material_id=mid,
    filename="golden_physics.txt",
    title="高中物理必修与选择性必修核心讲义",
    source_kind=SourceKind.FILE,
    status="ready",
)
store = ReadingStore(catalog.root)
store.ingest_units(
    mid,
    filename="golden_physics.txt",
    units=[f"第 {i} 页物理讲义内容" for i in range(1, 15)],
)
fixture["sources"][0]["materialId"] = mid
save_deck(store, mid, fixture, workspace_id="default", status="ready", scope_hash="golden")

# Bypass ACL checks cleanly for the standalone test harness material
la.assert_learning_surface = lambda surface: None
la.assert_learning_material = lambda material_id: None
la.assert_learning_material_mutation = lambda material_id: None
la.assigned_reading_material_ids = lambda: None
reading_mod._store = lambda: ReadingStore(catalog.root)

app = FastAPI()
app.include_router(ks_router, prefix="/api/reading")

@app.get("/health")
def health():
    return {"ok": True}

@app.get("/api/reading/materials")
def list_materials():
    return [{
        "material_id": mid,
        "filename": "golden_physics.txt",
        "unit": "page",
        "unit_count": 14,
        "mime": "text/plain",
        "title": "高中物理必修与选择性必修核心讲义",
        "byte_size": 1024,
        "char_count": 200,
        "created_at": 1700000000.0,
        "has_raw_view": False,
        "render_mode": "text",
        "extractor": "plain_text",
        "annotation_count": 0,
        "revision": 1,
    }]

@app.get("/api/reading/outcomes")
def list_outcomes():
    return []

@app.get("/api/reading/outcomes/comparisons")
def list_comparisons():
    return []

@app.get("/api/reading/materials/{material_id}/bilinks")
def get_bilinks(material_id: str):
    return {"incoming_notes": [], "outgoing_notes": [], "linked_mistakes": []}

@app.get("/api/reading/materials/{material_id}/concept-map")
def get_concept_map(material_id: str):
    return {
        "material_id": material_id,
        "title": "高中物理必修与选择性必修核心讲义",
        "unit": "page",
        "unit_count": 14,
        "mode": "outline",
        "has_ai_cache": False,
        "generated_at": 1700000000.0,
        "nodes": [
            {
                "id": "n1",
                "label": "运动性质分类",
                "locator": 12,
                "level": 1,
                "parent_id": "root",
                "annotation_count": 0,
                "mistake_count": 0,
                "summary": "直线与曲线运动",
                "kc_tags": [],
            }
        ],
        "edges": [],
    }

@app.get("/api/modules")
def get_modules():
    manifests_dir = Path("deeptutor/modules/manifests")
    mods = []
    if manifests_dir.is_dir():
        for p in sorted(manifests_dir.glob("*.json")):
            m = json.loads(p.read_text(encoding="utf-8"))
            mods.append({
                "id": m.get("id"),
                "installed": True,
                "enabled": True,
                "ready": True,
                "navigation": m.get("navigation"),
                "issues": [],
            })
    return {"modules": mods}

@app.get("/api/auth/status")
def get_auth_status():
    return {"enabled": False, "authenticated": True, "role": "admin", "user_id": "e2e-verifier"}

@app.get("/api/settings/ui")
def get_settings_ui():
    return {"theme": "light", "language": "zh", "response_language": "zh", "chat_response_timeout": 300}

@app.get("/api/settings/page-customization")
def get_page_customization():
    return {
        "chat": {"hidden_modes": [], "controls": {"skills": True, "mcp": True, "partners": True, "preferences": True, "voice": True}, "starters": {}},
        "learning": {"hidden_features": []},
    }

@app.get("/api/settings")
def get_settings():
    return {
        "ui": {"theme": "light", "language": "zh", "response_language": "zh", "chat_response_timeout": 300},
        "catalog": {
            "version": 1,
            "connections": [],
            "services": {s: {"active_profile_id": None, "active_model_id": None, "profiles": []} for s in ["llm", "task", "embedding", "search", "tts", "stt", "imagegen", "videogen"]},
        },
        "providers": {},
        "connection_targets": [],
    }

@app.get("/api/settings/llm-options")
def get_llm_options():
    return {"active": {"profile_id": "fixture", "model_id": "local"}, "options": []}

@app.get("/api/settings/workspace/registrations")
def get_ws_regs():
    return {"workspaces": []}

@app.get("/api/settings/workspace/resources")
def get_ws_res():
    return {"skills": [], "mcp": [], "knowledge_bases": []}

@app.get("/api/settings/readiness")
def get_readiness():
    return {"schema_version": "deeptutor.settings-readiness/v2", "ok": True, "summary": {}, "rows": [], "notices": []}

@app.get("/api/system/status")
def get_sys_status():
    return {"backend": {"status": "online"}}

@app.get("/api/system/runtime")
def get_sys_runtime():
    return {
        "worker_id": "e2e-verifier",
        "worker_count": 1,
        "coordination_mode": "memory",
        "redis_configured": False,
        "redis_status": "not_configured",
        "leader_id": None,
        "leader_healthy": True,
        "lease_ttl_seconds": 30,
        "renew_interval_seconds": 10,
        "recovery_interval_seconds": 10,
    }

@app.get("/api/capabilities/registered")
def get_capabilities():
    return {"capabilities": ["chat", "deep_solve", "ask_questions", "deep_question", "deep_research", "visualize", "video_lesson"]}

@app.get("/api/sessions")
def get_sessions():
    return {"sessions": []}

@app.get("/api/sessions/capabilities")
def get_session_caps():
    return {"supports_delete": True}

@app.get("/api/notebooks")
def get_notebooks():
    return {"notebooks": []}

@app.get("/api/mastery-paths/topics")
@app.get("/api/mastery-paths/topics/index")
def get_topics():
    return {"topics": []}

@app.get("/api/reading/workspaces")
def get_reading_workspaces():
    return {"workspaces": []}

@app.get("/api/reading/library/materials")
def get_reading_library():
    return {"materials": [], "counts": {"total": 0}}

@app.get("/api/reading/folders")
def get_reading_folders():
    return []

@app.get("/api/knowledge-bases/rag-providers")
def get_rag_providers():
    return {"providers": []}

@app.get("/api/knowledge-bases/supported-file-types")
def get_supported_ft():
    return {"extensions": []}

@app.get("/api/documents")
def get_docs():
    return {"documents": []}

@app.get("/api/dashboard/suggestions")
def get_suggestions():
    return {"suggestions": [], "stale": False, "status": "no-material"}

@app.get("/api/dashboard/continue-learning")
def get_continue():
    return {"resume": None, "session": None}

@app.get("/api/dashboard/learning-library/{rest:path}")
def get_learning_library(rest: str):
    return {"items": [], "unavailable_workspaces": [], "can_create": True}

@app.get("/api/courses")
def get_courses():
    return {"courses": []}

@app.get("/api/knowledge")
@app.get("/api/knowledge-bases")
@app.get("/api/knowledge-bases/list")
def get_kbs():
    return {"knowledge_bases": []}

@app.get("/api/reading/workspaces/index")
def get_reading_workspaces_index():
    return {"workspaces": []}

@app.get("/api/reading/outline/bilinks")
def get_outline_bilinks():
    return {"incoming_notes": [], "outgoing_notes": [], "linked_mistakes": []}

@app.get("/api/settings/display")
def get_settings_display():
    return {"theme": "light", "language": "zh"}

@app.get("/api/settings/billing/budget-status")
def get_budget_status():
    return {"exceeded": False, "warning": False}

@app.post("/api/settings/beta-telemetry/event")
def post_beta_telemetry():
    return {"ok": True}

@app.get("/api/settings/learning-profile")
def get_learning_profile():
    return {}

@app.get("/api/question-notebook/practice/today-queue")
def get_today_queue():
    return {"items": [], "due_count": 0}

@app.get("/api/question-notebook/practice/reminder-prefs")
def get_reminder_prefs():
    return {"enabled": False}

@app.get("/api/question-notebook/practice/sync/webdav/config")
def get_webdav_config():
    return {"configured": False}

@app.get("/api/settings/public")
@app.get("/api/config")
@app.get("/api/updates/status")
@app.get("/api/billing/status")
@app.get("/api/billing/budget")
@app.get("/api/notifications")
@app.get("/api/tasks")
@app.get("/api/reading/tasks")
def stub_shell():
    return {}

uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[1]), log_level="warning")
`;
  const proc = spawn(
    PYTHON_BIN,
    ["-c", pyScript, String(port), tempHome, fixturePath],
    {
      cwd: DT_SRC_ROOT,
      env: { ...process.env, PYTHONUTF8: "1" },
      stdio: ["ignore", "pipe", "pipe"],
    },
  );
  proc.stderr.on("data", (chunk) => {
    const s = chunk.toString();
    if (s.trim()) process.stderr.write(`[py-backend] ${s}`);
  });
  return proc;
}

function startNextStandaloneServer(port, apiPort) {
  assert(
    fs.existsSync(STANDALONE_SERVER),
    `Standalone server missing at ${STANDALONE_SERVER}. Run npm run build in web/ first.`,
  );
  const proc = spawn(process.execPath, [STANDALONE_SERVER], {
    cwd: path.join(WEB_ROOT, ".next", "standalone"),
    env: {
      ...process.env,
      NODE_ENV: "production",
      PORT: String(port),
      HOSTNAME: "127.0.0.1",
      DEEPTUTOR_API_BASE_URL: `http://127.0.0.1:${apiPort}`,
      DEEPTUTOR_AUTH_ENABLED: "false",
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  proc.stderr.on("data", (chunk) => {
    const s = chunk.toString();
    if (s.trim()) process.stderr.write(`[next-server] ${s}`);
  });
  return proc;
}

async function auditRenderedSheetPage(page, scopeSelector, label) {
  const report = await page.evaluate((sel) => {
    const root = document.querySelector(sel);
    if (!root) return { missingRoot: true };

    const isVisible = (el) => {
      let cur = el;
      while (cur && cur instanceof HTMLElement) {
        if (cur.style.display === "none") return false;
        const cs = window.getComputedStyle(cur);
        if (cs.display === "none" || cs.visibility === "hidden") return false;
        cur = cur.parentElement;
      }
      return true;
    };

    // 1. KaTeX count
    const katexEls = Array.from(root.querySelectorAll(".katex")).filter(isVisible);

    // 2. Visible text raw-$ leakage check (exclude hidden katex-mathml / sr-only)
    const rawDollarLeaks = [];
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      const val = node.nodeValue || "";
      if (!val.includes("$")) continue;
      const parent = node.parentElement;
      if (!parent) continue;
      if (parent.closest(".katex-mathml, script, style, noscript")) continue;
      if (!isVisible(parent)) continue;
      const rect = parent.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) continue;
      rawDollarLeaks.push(val.trim().slice(0, 80));
    }

    // 3. Brace height drift check
    const braceDrifts = [];
    const braceGroups = Array.from(root.querySelectorAll("[data-brace-group]"));
    for (const grp of braceGroups) {
      if (!isVisible(grp)) continue;
      const slot = grp.querySelector(":scope > [data-brace-slot]");
      const childrenBox = grp.querySelector(":scope > [data-brace-children]");
      const svg = slot ? slot.querySelector(":scope > svg") : null;
      if (!slot || !childrenBox || !svg) {
        braceDrifts.push({ reason: "missing-svg-or-children", html: grp.className });
        continue;
      }
      const svgRect = svg.getBoundingClientRect();
      const childRect = childrenBox.getBoundingClientRect();
      const diff = Math.abs(svgRect.height - childRect.height);
      if (diff > 2.0) {
        braceDrifts.push({
          className: grp.className,
          svgH: svgRect.height,
          childH: childRect.height,
          diff,
        });
      }
    }

    // 4. Slot & sibling bounding-box overlap check
    const overlaps = [];
    const checkVerticalSiblings = (elements, kind) => {
      const visibleRects = elements
        .filter((el) => isVisible(el))
        .map((el) => ({ el, r: el.getBoundingClientRect() }))
        .filter(({ r }) => r.height > 1 && r.width > 1);
      for (let i = 1; i < visibleRects.length; i++) {
        const prev = visibleRects[i - 1].r;
        const curr = visibleRects[i].r;
        if (prev.bottom > curr.top + 1.5) {
          overlaps.push({
            kind,
            prevBottom: prev.bottom,
            currTop: curr.top,
            overlapPx: prev.bottom - curr.top,
          });
        }
      }
    };

    root.querySelectorAll(".ks-branch-text-col").forEach((col) => {
      checkVerticalSiblings(
        Array.from(col.children).filter((c) => c.classList.contains("ks-slot-row")),
        "slot-row",
      );
    });
    root.querySelectorAll(".ks-children-l2").forEach((box) => {
      checkVerticalSiblings(
        Array.from(box.children).filter((c) => c.classList.contains("ks-l2-branch")),
        "l2-branch",
      );
    });
    root.querySelectorAll(".ks-axiom-main").forEach((box) => {
      checkVerticalSiblings(
        Array.from(box.children).filter(
          (c) =>
            c.classList.contains("ks-axiom-tier") ||
            c.classList.contains("ks-deriv-arrow"),
        ),
        "axiom-tier",
      );
    });
    root.querySelectorAll(".ks-matrix-table tbody").forEach((tbody) => {
      checkVerticalSiblings(Array.from(tbody.querySelectorAll("tr")), "matrix-row");
    });

    return {
      missingRoot: false,
      katexCount: katexEls.length,
      rawDollarLeaks,
      braceCount: braceGroups.filter(isVisible).length,
      braceDrifts,
      overlaps,
    };
  }, scopeSelector);

  assert(!report.missingRoot, `[${label}] Missing root selector ${scopeSelector}`);
  assert(
    report.katexCount > 0,
    `[${label}] Expected KaTeX elements > 0, got ${report.katexCount}`,
  );
  assert.deepStrictEqual(
    report.rawDollarLeaks,
    [],
    `[${label}] Raw $ leakage detected: ${JSON.stringify(report.rawDollarLeaks)}`,
  );
  assert.deepStrictEqual(
    report.braceDrifts,
    [],
    `[${label}] Brace height drift > 2px: ${JSON.stringify(report.braceDrifts)}`,
  );
  assert.deepStrictEqual(
    report.overlaps,
    [],
    `[${label}] Bounding-box overlaps detected: ${JSON.stringify(report.overlaps)}`,
  );
  return report;
}

function inspectPdfWithPython(pdfPath, expectedPageCount, requiredTerms) {
  const script = `
import json, re, sys
from pypdf import PdfReader
reader = PdfReader(sys.argv[1])
texts = [page.extract_text() or "" for page in reader.pages]
joined = "\\n".join(texts)
compact = re.sub(r"\\s+", "", joined)
print(json.dumps({
    "page_count": len(reader.pages),
    "text_lengths": [len(t) for t in texts],
    "joined": joined,
    "compact": compact,
}, ensure_ascii=False))
`;
  const res = spawnSync(PYTHON_BIN, ["-c", script, pdfPath], {
    encoding: "utf8",
  });
  assert.equal(res.status, 0, `pypdf inspect failed: ${res.stderr}`);
  const parsed = JSON.parse(res.stdout.trim());
  assert.equal(
    parsed.page_count,
    expectedPageCount,
    `Expected ${expectedPageCount} PDF pages for ${pdfPath}, got ${parsed.page_count}`,
  );
  for (const len of parsed.text_lengths) {
    assert(len > 20, `Expected searchable vector text on every PDF page, got lengths=${parsed.text_lengths}`);
  }
  for (const term of requiredTerms) {
    const compactTerm = term.replace(/\s+/g, "");
    assert(
      parsed.compact.includes(compactTerm),
      `Expected searchable PDF text to contain ${JSON.stringify(term)}, got ${parsed.joined.slice(0, 300)}`,
    );
  }
  return parsed;
}

async function main() {
  const tempHome = fs.mkdtempSync(path.join(os.tmpdir(), "ks-e2e-home-"));
  const customPdfDir = process.env.KS_PDF_OUT_DIR;
  const pdfDir = customPdfDir
    ? (fs.mkdirSync(customPdfDir, { recursive: true }), customPdfDir)
    : fs.mkdtempSync(path.join(os.tmpdir(), "ks-e2e-pdfs-"));

  const pyPort = await findFreePort();
  const nextPort = await findFreePort();
  const pyProc = startBackendServer(pyPort, tempHome, GOLDEN_FIXTURE);
  let nextProc = null;
  let browser = null;

  try {
    await waitForHttpReady(`http://127.0.0.1:${pyPort}/health`, 30000);
    nextProc = startNextStandaloneServer(nextPort, pyPort);
    await waitForHttpReady(`http://127.0.0.1:${nextPort}/sheet-print/deck_golden_h_phys_v1?materialId=rm_a1b2c3d4e5f6`, 30000);

    browser = await chromium.launch({ headless: true });
    const baseUrl = `http://127.0.0.1:${nextPort}`;

    // =========================================================================
    // Part A: Workbench via ReadingConceptMapModal ("sheet" tab) at 1440x900 & 960x720
    // =========================================================================
    for (const vp of [
      { width: 1440, height: 900 },
      { width: 960, height: 720 },
    ]) {
      const context = await browser.newContext({ viewport: vp });
      await context.routeWebSocket("**/ws*", (socket) => socket.close());
      await context.addInitScript(() => {
        localStorage.setItem("deeptutor-theme", "light");
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-response-language", "zh");
      });
      const page = await context.newPage();
      const consoleErrors = [];
      const pageErrors = [];
      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });
      page.on("response", (res) => {
        if (res.status() >= 400) {
          console.error(`[http-${res.status()}] ${res.url()}`);
        }
      });
      page.on("pageerror", (err) => pageErrors.push(String(err)));

      await page.goto(`${baseUrl}/learning/outcomes`, { waitUntil: "networkidle" });
      await page.getByTestId("outcomes-spatial-board-btn").click();
      await page.getByTestId("outcomes-open-concept-map-btn").click();
      await page.getByTestId("concept-map-view-sheet").click();
      await page.getByTestId("knowledge-sheet-workbench").waitFor({ state: "visible" });
      await page.getByTestId("ks-archetype-brace-taxonomy").waitFor({ state: "visible" });
      await page.waitForTimeout(300);

      // Page 1: BraceTaxonomy
      const r1 = await auditRenderedSheetPage(
        page,
        '[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage',
        `Workbench-${vp.width}x${vp.height}-pg_motion`,
      );
      assert(r1.braceCount >= 4, `Expected >=4 braces on pg_motion, got ${r1.braceCount}`);

      // L1 / L2 / L3 zoom switching
      await page.getByTestId("ks-zoom-L1").click();
      await page.waitForTimeout(150);
      assert.equal(
        await page.locator('[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage').getAttribute("data-zoom"),
        "L1",
      );
      await page.getByTestId("ks-zoom-L2").click();
      await page.waitForTimeout(150);
      assert.equal(
        await page.locator('[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage').getAttribute("data-zoom"),
        "L2",
      );
      await page.getByTestId("ks-zoom-L3").click();
      await page.waitForTimeout(150);
      assert.equal(
        await page.locator('[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage').getAttribute("data-zoom"),
        "L3",
      );

      // Cloze self-test interaction
      await page.getByTestId("ks-cloze-select").selectOption("formulas");
      await page.waitForTimeout(100);
      const statusBefore = await page.getByTestId("ks-cloze-status").innerText();
      assert(statusBefore.includes("0 /"), `Expected cloze status 0 /, got ${statusBefore}`);
      await page.locator(".ks-cloze-target.is-masked").first().click();
      const statusAfterOne = await page.getByTestId("ks-cloze-status").innerText();
      assert(statusAfterOne.includes("1 /"), `Expected cloze status 1 /, got ${statusAfterOne}`);
      await page.getByTestId("ks-cloze-reveal-all-btn").click();
      assert.equal(await page.locator(".ks-cloze-target.is-masked").count(), 0);
      await page.getByTestId("ks-cloze-reset-btn").click();
      assert.equal(await page.locator(".ks-cloze-target.is-revealed").count(), 0);
      await page.getByTestId("ks-cloze-select").selectOption("none");

      // Page 2: AxiomDerivation
      await page.getByTestId("ks-page-tab-pg_newton").click();
      await page.getByTestId("ks-archetype-axiom-derivation").waitFor({ state: "visible" });
      await page.waitForTimeout(250);
      await auditRenderedSheetPage(
        page,
        '[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage',
        `Workbench-${vp.width}x${vp.height}-pg_newton`,
      );
      const railSvgs = await page.locator('[data-axiom-rail] svg path').count();
      assert(railSvgs >= 2, `Expected >=2 axiom rail SVG paths, got ${railSvgs}`);

      // Page 3: ContrastMatrix
      await page.getByTestId("ks-page-tab-pg_matrix").click();
      await page.getByTestId("ks-archetype-contrast-matrix").waitFor({ state: "visible" });
      await page.waitForTimeout(250);
      await auditRenderedSheetPage(
        page,
        '[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage',
        `Workbench-${vp.width}x${vp.height}-pg_matrix`,
      );

      // Source locator jump (switch back to pg_motion and click p.12)
      await page.getByTestId("ks-page-tab-pg_motion").click();
      await page.getByTestId("ks-archetype-brace-taxonomy").waitFor({ state: "visible" });
      await Promise.all([
        page.waitForURL(/\/learning\/reading\/materials.*locator=12/),
        page.locator('[data-jump-page="12"]').first().click(),
      ]);

      assert.deepStrictEqual(consoleErrors, [], `Console errors at ${vp.width}x${vp.height}: ${consoleErrors.join(" | ")}`);
      assert.deepStrictEqual(pageErrors, [], `Page errors at ${vp.width}x${vp.height}: ${pageErrors.join(" | ")}`);
      await context.close();
      console.log(`PASS Workbench audit at ${vp.width}x${vp.height}`);
    }

    // =========================================================================
    // Part B: Zero-Chrome /sheet-print/[deckId] + Real Single & Multi-Page A4 Vector PDF
    // =========================================================================
    for (const vp of [
      { width: 1440, height: 900 },
      { width: 960, height: 720 },
    ]) {
      const context = await browser.newContext({ viewport: vp });
      await context.routeWebSocket("**/ws*", (socket) => socket.close());
      await context.addInitScript(() => {
        localStorage.setItem("deeptutor-theme", "light");
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-response-language", "zh");
      });
      const page = await context.newPage();
      const consoleErrors = [];
      const pageErrors = [];
      page.on("console", (msg) => {
        if (msg.type() === "error") consoleErrors.push(msg.text());
      });
      page.on("response", (res) => {
        if (res.status() >= 400) {
          console.error(`[http-${res.status()}] ${res.url()}`);
        }
      });
      page.on("pageerror", (err) => pageErrors.push(String(err)));

      await page.goto(
        `${baseUrl}/sheet-print/deck_golden_h_phys_v1?materialId=rm_a1b2c3d4e5f6&paper=A4&landscape=1&zoom=L3&cloze=none`,
        { waitUntil: "networkidle" },
      );
      await page.waitForFunction(() => window.__LUCERN_SHEET_PRINT_READY__ === true, null, {
        timeout: 20000,
      });

      const frames = page.locator(".ks-page-frame");
      assert.equal(await frames.count(), 3, "Expected 3 print page frames");
      for (const pageId of ["pg_motion", "pg_newton", "pg_matrix"]) {
        const frame = page.locator(`.ks-page-frame[data-page-id="${pageId}"]`);
        const zoomAttr = Number(await frame.getAttribute("data-print-zoom"));
        assert(
          zoomAttr >= 0.65 && zoomAttr <= 0.79,
          `[${vp.width}x${vp.height}] Page ${pageId} --ks-print-zoom=${zoomAttr} out of [0.65, 0.79]`,
        );
        await auditRenderedSheetPage(
          page,
          `.ks-page-frame[data-page-id="${pageId}"]`,
          `PrintRoute-${vp.width}x${vp.height}-${pageId}`,
        );
        console.log(`PASS PrintRoute ${vp.width}x${vp.height} ${pageId} zoom=${zoomAttr}`);
      }

      if (vp.width === 1440) {
        // Multi-page PDF export
        const multiPdfPath = path.join(pdfDir, "golden_multi_a4.pdf");
        const multiBuf = await page.pdf({
          path: multiPdfPath,
          preferCSSPageSize: true,
          printBackground: true,
        });
        assert(multiBuf.subarray(0, 5).toString("ascii") === "%PDF-", "Multi-page PDF missing %PDF- header");
        inspectPdfWithPython(multiPdfPath, 3, ["运动的性质分类", "牛顿", "伏安法"]);
        console.log(`PASS Multi-page A4 Vector PDF verified (${multiBuf.length} bytes)`);

        // Single-page PDF export
        await page.goto(
          `${baseUrl}/sheet-print/deck_golden_h_phys_v1?materialId=rm_a1b2c3d4e5f6&paper=A4&landscape=1&zoom=L3&cloze=none&pages=pg_motion`,
          { waitUntil: "networkidle" },
        );
        await page.waitForFunction(() => window.__LUCERN_SHEET_PRINT_READY__ === true, null, {
          timeout: 20000,
        });
        assert.equal(await page.locator(".ks-page-frame").count(), 1, "Expected 1 print page frame");
        const singlePdfPath = path.join(pdfDir, "golden_single_a4.pdf");
        const singleBuf = await page.pdf({
          path: singlePdfPath,
          preferCSSPageSize: true,
          printBackground: true,
        });
        assert(singleBuf.subarray(0, 5).toString("ascii") === "%PDF-", "Single-page PDF missing %PDF- header");
        inspectPdfWithPython(singlePdfPath, 1, ["运动的性质分类"]);
        console.log(`PASS Single-page A4 Vector PDF verified (${singleBuf.length} bytes)`);
      }

      assert.deepStrictEqual(consoleErrors, [], `PrintRoute console errors: ${consoleErrors.join(" | ")}`);
      assert.deepStrictEqual(pageErrors, [], `PrintRoute page errors: ${pageErrors.join(" | ")}`);
      await context.close();
    }

    console.log("ALL KNOWLEDGE SHEET E2E CHECKS PASSED");
  } finally {
    if (browser) await browser.close().catch(() => {});
    if (nextProc && !nextProc.killed) nextProc.kill();
    if (pyProc && !pyProc.killed) pyProc.kill();
    fs.rmSync(tempHome, { recursive: true, force: true });
    if (!customPdfDir) {
      fs.rmSync(pdfDir, { recursive: true, force: true });
    }
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

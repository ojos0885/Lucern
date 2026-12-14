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
const GOLDEN_FIXTURE_V3 = path.join(
  DT_SRC_ROOT,
  "tests",
  "fixtures",
  "knowledge_sheet",
  "golden_deck_v3.json",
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

function startBackendServer(port, tempHome, fixturePath, fixtureV3Path) {
  const pyScript = `
import io, json, os, shutil, sqlite3, sys, time
from pathlib import Path

os.environ["DEEPTUTOR_HOME"] = sys.argv[2]
os.environ["DEEPTUTOR_DATA_DIR"] = str(Path(sys.argv[2]) / "data")

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response
from PIL import Image, ImageDraw
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
import uvicorn
import deeptutor.multi_user.learning_access as la
from deeptutor.services.path_service import PathService
from deeptutor.services.session import get_sqlite_session_store
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry
from deeptutor.reading import ReadingCatalogStore, ReadingStore, SourceKind
from deeptutor.reading.knowledge_sheet import _deck_dir, save_deck
from deeptutor.reading.page_render import render_studio_region_png
import deeptutor.api.routers.reading as reading_mod
from deeptutor.api.routers.reading_knowledge_sheet import router as ks_router

PathService.reset_instance()
SQLiteStoreRegistry.reset_all(runtime_home=False)
fixture = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
fixture_v3 = json.loads(Path(sys.argv[4]).read_text(encoding="utf-8"))
mid = "rm_a1b2c3d4e5f6"
mid_v3 = "rm_b1b2c3d4e5f6"
mid_slides = "rm_c1c2c3d4e5f6"
mid_notes = "rm_d1d2d3d4e5f6"
ACTIVE_FIXTURE_MODE = {"mode": "v1"}
catalog = ReadingCatalogStore()
store = ReadingStore(catalog.root)

# Build a real 15-page STEM PDF in tempHome so /figure-crop & /units/{loc}/render return real PNG bytes
pdf_path = Path(sys.argv[2]) / "golden_physics.pdf"
fig_img = Image.new("RGB", (220, 160), (255, 255, 255))
draw = ImageDraw.Draw(fig_img)
draw.rectangle([10, 10, 210, 150], outline=(20, 50, 110), width=3)
draw.line([(24, 130), (196, 30)], fill=(190, 45, 30), width=4)
draw.ellipse([75, 45, 145, 115], outline=(25, 130, 75), width=3)
fig_buf = io.BytesIO()
fig_img.save(fig_buf, format="PNG")
fig_reader = ImageReader(io.BytesIO(fig_buf.getvalue()))

c = Canvas(str(pdf_path), pagesize=(595, 842))
for p_idx in range(15):
    if p_idx == 0:
        c.setLineWidth(1.5)
        c.line(100, 520, 280, 520)
        c.line(100, 520, 280, 640)
        c.line(280, 520, 280, 640)
        c.rect(175, 575, 36, 24, stroke=1, fill=0)
        c.setFont("Helvetica", 10)
        c.drawString(120, 495, "Fig 1.1 Inclined plane force diagram")
    elif p_idx == 1:
        c.drawImage(fig_reader, 120, 480, width=220, height=160)
        c.setFont("Helvetica", 10)
        c.drawString(135, 455, "Fig 1.2 Velocity-time curve")
    else:
        c.setFont("Helvetica", 10)
        c.drawString(72, 700, f"Physics lecture notes page {p_idx + 1}")
    c.showPage()
c.save()

manifest = store.ingest(pdf_path)
catalog.upsert_material(
    content_id=manifest.material_id,
    material_id=mid,
    filename="golden_physics.pdf",
    title="高中物理必修与选择性必修核心讲义",
    source_kind=SourceKind.FILE,
    render_mode="pdf",
    mime="application/pdf",
    status="ready",
)
catalog.upsert_material(
    content_id=manifest.material_id,
    material_id=mid_v3,
    filename="golden_v3_atlas.pdf",
    title="物理化学跨学科全景讲义 V3",
    source_kind=SourceKind.FILE,
    render_mode="pdf",
    mime="application/pdf",
    status="ready",
)

# Seed SQLite FSRS telemetry so mastered (p.12) & critical (p.15) branches hydrate cleanly
db_path = Path(get_sqlite_session_store().db_path)
now = time.time()
with sqlite3.connect(db_path) as conn:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS practice_distractor_misconceptions (
            owner_id INTEGER,
            tag TEXT,
            cleared_at REAL
        );
        """
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO notebook_entries (
            id, origin_type, origin_ref, question_id, material_id, section_id,
            knowledge_point_id, question, question_type, created_at, updated_at
        ) VALUES (1, 'reading', 'ref1', 'q1', ?, 'p.12', '匀速直线运动', 'Q1', 'short_answer', ?, ?)
        """,
        (mid, now, now),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
        VALUES (1, 120.0, ?, ?, ?, 0, 0)
        """,
        (now - 60, now - 60, now + 864000),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO notebook_entries (
            id, origin_type, origin_ref, question_id, material_id, section_id,
            knowledge_point_id, question, question_type, created_at, updated_at
        ) VALUES (2, 'reading', 'ref2', 'q2', ?, 'p.15', '匀变速直线运动', 'Q2', 'short_answer', ?, ?)
        """,
        (mid, now, now),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
        VALUES (2, 1.2, ?, ?, ?, 2, 1)
        """,
        (now - 5 * 86400, now - 5 * 86400, now - 3600),
    )
    conn.execute(
        "INSERT INTO practice_distractor_misconceptions (owner_id, tag, cleared_at) VALUES (2, '刹车时间未判零', NULL)",
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO notebook_entries (
            id, origin_type, origin_ref, question_id, material_id, section_id,
            knowledge_point_id, question, question_type, created_at, updated_at
        ) VALUES (3, 'reading', 'ref3', 'q3', ?, 'p.104', '伏安法', 'Q3', 'short_answer', ?, ?)
        """,
        (mid, now, now),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
        VALUES (3, 3.0, ?, ?, ?, 0, 0)
        """,
        (now - 10 * 86400, now - 10 * 86400, now - 60),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO notebook_entries (
            id, origin_type, origin_ref, question_id, material_id, section_id,
            knowledge_point_id, question, question_type, created_at, updated_at
        ) VALUES (4, 'reading', 'ref4', 'q4', ?, 'p.108', '供电', 'Q4', 'short_answer', ?, ?)
        """,
        (mid, now, now),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO practice_review_state (entry_id, stability, last_review_at, first_wrong_at, due_at, lapses, is_mistake)
        VALUES (4, 120.0, ?, ?, ?, 0, 0)
        """,
        (now - 60, now - 60, now + 864000),
    )
    conn.commit()

fixture["sources"][0]["materialId"] = mid
fixture["sources"].append({"materialId": mid_slides, "role": "slides", "unitCount": 15})
for page in fixture.get("pages", []):
    for node in page.get("nodes", []):
        for anchor in node.get("sourceAnchors") or []:
            anchor["materialId"] = mid
        if any(a.get("locator") == 12 for a in node.get("sourceAnchors") or []):
            node["sourceAnchors"].append({
                "materialId": mid_slides, "locator": 12, "quote": "Physics lecture notes page 12",
                "groundingType": "verbatim_source", "matchScore": 1, "bboxNorm": [0.1, 0.2, 0.5, 0.6],
            })
        if node.get("id") == "ks_mot_c_proj":
            node["figureCrop"] = {
                "track": "zero_vlm",
                "materialId": mid,
                "locator": 1,
                "bboxNorm": [0.16, 0.23, 0.48, 0.39],
                "caption": "Fig 1.1 Inclined plane force diagram",
                "figureLabel": "Fig 1.1",
                "placement": "right_rail",
                "confidence": 0.60,
                "candidateAlternatives": [
                    {
                        "locator": 1,
                        "bboxNorm": [0.16, 0.23, 0.48, 0.39],
                        "caption": "Fig 1.1 Inclined plane force diagram",
                        "score": 0.60,
                    },
                    {
                        "locator": 2,
                        "bboxNorm": [0.19, 0.23, 0.58, 0.44],
                        "caption": "Fig 1.2 Velocity-time curve",
                        "score": 0.72,
                    },
                ],
            }

save_deck(store, mid, fixture, workspace_id="default", status="ready", scope_hash="golden")
save_deck(store, mid_v3, fixture_v3, workspace_id="default", status="ready", scope_hash="golden_v3")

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

@app.post("/api/reading/__test/active-fixture/{mode}")
def set_active_fixture(mode: str):
    ACTIVE_FIXTURE_MODE["mode"] = "v3" if mode == "v3" else "v1"
    return {"ok": True, "mode": ACTIVE_FIXTURE_MODE["mode"]}

@app.post("/api/reading/__test/reset-overrides")
def reset_overrides():
    for target_mid, target_did in ((mid, fixture["deckId"]), (mid_v3, fixture_v3["deckId"])):
        ddir = _deck_dir(store, target_mid, target_did)
        ov_path = ddir / "user_overrides.json"
        ov_path.write_text(json.dumps({"version": 1, "nodes": {}, "detachedOverrides": []}), encoding="utf-8")
        snap_dir = ddir / "snapshots"
        if snap_dir.is_dir():
            shutil.rmtree(snap_dir, ignore_errors=True)
        snap_dir.mkdir(parents=True, exist_ok=True)
    return {"ok": True}

@app.get("/api/reading/materials/{material_id}/units/{locator}/render")
def render_unit(material_id: str, locator: int, dpi: int = 150):
    png = render_studio_region_png(mid, locator, dpi=float(dpi), store=store)
    if not png:
        raise HTTPException(status_code=404, detail="render unavailable")
    return Response(content=png, media_type="image/png")

@app.get("/api/reading/materials")
def list_materials():
    primary = {
        "material_id": mid_v3 if ACTIVE_FIXTURE_MODE["mode"] == "v3" else mid,
        "filename": "golden_v3_atlas.pdf" if ACTIVE_FIXTURE_MODE["mode"] == "v3" else "golden_physics.pdf",
        "unit": "page",
        "unit_count": 15,
        "mime": "application/pdf",
        "title": "物理化学跨学科全景讲义 V3" if ACTIVE_FIXTURE_MODE["mode"] == "v3" else "高中物理必修与选择性必修核心讲义",
        "byte_size": pdf_path.stat().st_size,
        "char_count": 200,
        "created_at": 1700000000.0,
        "has_raw_view": True,
        "render_mode": "pdf",
        "extractor": "pdfium",
        "annotation_count": 0,
        "revision": 1,
    }
    extra_slides = {
        "material_id": mid_slides,
        "filename": "slides_v3.pdf",
        "unit": "slide",
        "unit_count": 15,
        "mime": "application/pdf",
        "title": "高三一轮精讲课件 PPT",
        "byte_size": pdf_path.stat().st_size,
        "char_count": 150,
        "created_at": 1700000001.0,
        "has_raw_view": True,
        "render_mode": "pdf",
        "extractor": "pdfium",
        "annotation_count": 0,
        "revision": 1,
    }
    extra_notes = {
        "material_id": mid_notes,
        "filename": "notes_v3.pdf",
        "unit": "page",
        "unit_count": 15,
        "mime": "application/pdf",
        "title": "课堂批注笔记",
        "byte_size": pdf_path.stat().st_size,
        "char_count": 120,
        "created_at": 1700000002.0,
        "has_raw_view": True,
        "render_mode": "pdf",
        "extractor": "pdfium",
        "annotation_count": 0,
        "revision": 1,
    }
    return [primary, extra_slides, extra_notes]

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
    ["-c", pyScript, String(port), tempHome, fixturePath, fixtureV3Path],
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

    // 5. SVG path/transform NaN/Infinity check across all visible SVGs (braces, rails, pathway edges)
    const svgNaNs = [];
    for (const svg of Array.from(root.querySelectorAll("svg"))) {
      if (!isVisible(svg)) continue;
      for (const attr of ["width", "height", "viewBox"]) {
        const val = svg.getAttribute(attr);
        if (val && /(?:NaN|Infinity)/.test(val)) {
          svgNaNs.push({ tag: "svg", attr, val });
        }
      }
      for (const el of Array.from(svg.querySelectorAll("path, [transform]"))) {
        const d = el.getAttribute("d");
        const tf = el.getAttribute("transform");
        if (d && /(?:NaN|Infinity)/.test(d)) {
          svgNaNs.push({ tag: el.tagName, attr: "d", val: d.slice(0, 80) });
        }
        if (tf && /(?:NaN|Infinity)/.test(tf)) {
          svgNaNs.push({ tag: el.tagName, attr: "transform", val: tf.slice(0, 80) });
        }
      }
    }

    // 6. 2D node bounding-box overlap check for Wave 3 archetypes (pathway, decision, chrono)
    const checkPairwise2DOverlaps = (elements, kind) => {
      const boxes = elements
        .filter((el) => isVisible(el))
        .map((el) => ({ id: el.getAttribute("data-node-id") || "", r: el.getBoundingClientRect() }))
        .filter(({ r }) => r.width > 1 && r.height > 1);
      for (let i = 0; i < boxes.length; i++) {
        for (let j = i + 1; j < boxes.length; j++) {
          const a = boxes[i].r;
          const b = boxes[j].r;
          const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
          const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
          if (ox > 1.5 && oy > 1.5) {
            overlaps.push({
              kind,
              a: boxes[i].id,
              b: boxes[j].id,
              overlapX: ox,
              overlapY: oy,
            });
          }
        }
      }
    };

    root.querySelectorAll(".ks-pathway-canvas").forEach((canvas) => {
      checkPairwise2DOverlaps(
        Array.from(canvas.querySelectorAll(".ks-pathway-node")),
        "pathway-node",
      );
    });
    root.querySelectorAll(".ks-decision-forest").forEach((forest) => {
      checkPairwise2DOverlaps(
        Array.from(forest.querySelectorAll(".ks-decision-card, .ks-decision-outcome-card")),
        "decision-card",
      );
    });
    root.querySelectorAll(".ks-lanes-container").forEach((lanes) => {
      checkPairwise2DOverlaps(
        Array.from(lanes.querySelectorAll(".ks-milestone-card")),
        "chrono-milestone",
      );
    });

    return {
      missingRoot: false,
      katexCount: katexEls.length,
      rawDollarLeaks,
      braceCount: braceGroups.filter(isVisible).length,
      braceDrifts,
      svgNaNs,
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
    report.svgNaNs,
    [],
    `[${label}] SVG NaN/Infinity detected: ${JSON.stringify(report.svgNaNs)}`,
  );
  assert.deepStrictEqual(
    report.overlaps,
    [],
    `[${label}] Bounding-box overlaps detected: ${JSON.stringify(report.overlaps)}`,
  );
  return report;
}

async function printZooms(page) {
  const sheetSizes = await page.locator(".ks-page-frame").evaluateAll(frames => frames.map(frame => {
    const inner = frame.querySelector(".ks-sheet-inner");
    const footer = frame.querySelector(".ks-print-footer");
    const zoom = Number(frame.dataset.printZoom);
    for (const chip of inner.querySelectorAll(".ks-fsrs-chip, .ks-cloze-target.is-masked")) {
      if (chip.clientWidth && chip.scrollWidth > chip.clientWidth + 1) {
        throw Error(`Review label overflow in ${frame.dataset.pageId}: ${chip.className}`);
      }
    }
    return {
      id: frame.dataset.pageId, zoom,
      width: inner.scrollWidth * zoom,
      height: (inner.scrollHeight + footer.offsetHeight) * zoom,
    };
  }));
  for (const sheet of sheetSizes) {
    assert(sheet.width <= 1055 && sheet.height <= 697, `A4 frame overflow ${JSON.stringify(sheet)}`);
  }
  return sheetSizes.map(sheet => sheet.zoom);
}

function inspectPdfWithPython(pdfPath, expectedPageCount, requiredTerms, zooms) {
  const script = String.raw`
import json
import math
import re
import statistics
import sys
import unicodedata

from pypdf import PdfReader


def inspect_page(page):
    # The report weights every Han character, including small labels and headings.
    # Chromium embeds the print zoom in Tf. Apply the text and graphics matrices,
    # including rotated text, once. The result is in PDF points, not CSS pixels.
    sizes = []

    def det(m):
        return m[0] * m[3] - m[1] * m[2]

    def measure(text, cm, tm, font, size):
        n = len(re.findall(r"[\u4e00-\u9fff]", text))
        if n:
            pt = float(size) * math.sqrt(abs(det(cm) * det(tm))) * float(page.user_unit)
            if not math.isfinite(pt) or pt <= 0:
                raise ValueError("Invalid measured font size")
            sizes.extend([pt] * n)

    text = page.extract_text(visitor_text=measure) or ""
    compact = re.sub(r"[\s\u200b\ufeff]+", "", unicodedata.normalize("NFKC", text))
    # Both '图4.1图4.1' and 'Fig1.1Fig1.1' occur in real caption patterns.
    normalized = re.sub(r"(?:图|圖|fig(?:ure)?)[.:：]?(?=\d)", "图", compact, flags=re.I)
    normalized = re.sub(r"(?<=\d)[·•-](?=\d)", ".", normalized)
    duplicate = re.search(r"图(\d+(?:\.\d+)*)[·.:,;、，。-]*图\1(?!\d|\.\d)", normalized)
    return text, {
        "han": len(sizes),
        "medianPt": statistics.median(sizes) if sizes else None,
        "below8Pct": 100 * sum(pt < 8 for pt in sizes) / len(sizes) if sizes else None,
        "rawId": bool(re.search(r"(?:pg_(?:motion|newton|matrix|decision|pathway|chrono|atlas_overview)|(?:->|→)pg_)", compact, re.I)),
        "interactive": bool(re.search(r"点击展开|clicktoexpand", compact, re.I)),
        "duplicate": duplicate[0] if duplicate else None,
    }
reader = PdfReader(sys.argv[1])
texts, audits = zip(*(inspect_page(page) for page in reader.pages))
joined = "\n".join(texts)
compact = re.sub(r"\s+", "", joined)
print(json.dumps({
    "page_count": len(reader.pages),
    "audits": audits,
    "text_lengths": [len(t) for t in texts],
    "joined": joined,
    "compact": compact,
}, ensure_ascii=False))
`;
  const res = spawnSync(PYTHON_BIN, ["-X", "utf8", "-c", script, pdfPath], {
    encoding: "utf8",
  });
  assert.equal(res.status, 0, `pypdf inspect failed: ${res.stderr}`);
  const parsed = JSON.parse(res.stdout.trim());
  assert.equal(
    parsed.page_count,
    expectedPageCount,
    `Expected ${expectedPageCount} PDF pages for ${pdfPath}, got ${parsed.page_count}`,
  );
  assert.equal(zooms.length, parsed.page_count, "Zoom records must match physical pages");
  for (const [i, audit] of parsed.audits.entries()) {
    const label = `${path.basename(pdfPath)} ${i + 1}/${parsed.page_count}`;
    console.log(`PDF ${label} Han=${audit.han} medianPt=${audit.medianPt?.toFixed(4)} <8pt=${audit.below8Pct?.toFixed(2)}% zoom=${zooms[i]}`);
    assert(!audit.rawId, `${label} leaked an internal page ID`);
    assert(!audit.interactive, `${label} has an interactive instruction`);
    assert(!audit.duplicate, `${label} repeated figure number ${audit.duplicate}`);
    assert(audit.han > 0 && audit.medianPt >= 8, `${label} physical Han median under 8pt`);
    assert(Number.isFinite(zooms[i]) && zooms[i] >= 0.65, `${label} print zoom under 0.65`);
  }
  console.log("PASS PDF text/typography", path.basename(pdfPath), "internal IDs=0, expansion prompts=0, duplicate figure labels=0");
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

function postEmpty(url) {
  return new Promise((resolve, reject) => {
    const req = http.request(url, { method: "POST" }, (res) => {
      res.resume();
      if ((res.statusCode || 0) >= 200 && (res.statusCode || 0) < 300) resolve();
      else reject(new Error(`POST ${url} failed with ${res.statusCode}`));
    });
    req.on("error", reject);
    req.end();
  });
}

async function checkViewport(page, vp, theme) {
  const wrap = page.locator(".ks-stage-wrap");
  const height = await wrap.evaluate((el) => el.clientHeight);
  assert(height >= 220, "Collapsed viewport: " + height);
  assert.equal(await page.locator(".ks-sheet-stage").evaluate(el => el.scrollHeight <= el.clientHeight + 1), true);
  const nodes = wrap.locator("[data-node-id]:visible");
  for (const card of [nodes.first(), nodes.last()]) {
    await card.evaluate(el => el.scrollIntoView({ block: "nearest" }));
    assert(await card.evaluate(el => {
      const box = el.getBoundingClientRect();
      const stage = el.closest(".ks-stage-wrap").getBoundingClientRect();
      return box.top < stage.bottom && box.bottom > stage.top;
    }));
  }
  await wrap.evaluate(el => { el.scrollTop = 0; });
  console.log("PASS viewport", vp.width, vp.height, theme, height, "px");
}

async function checkScrollReset(page) {
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true)))));
  assert.equal(await page.locator(".ks-stage-wrap").evaluate(el => el.scrollTop), 0);
}
async function openWorkbenchSheet(page, baseUrl) {
  await page.goto(`${baseUrl}/learning/outcomes`, { waitUntil: "networkidle" });
  await page.getByTestId("outcomes-spatial-board-btn").click();
  await page.getByTestId("outcomes-open-concept-map-btn").click();
  await page.getByTestId("concept-map-view-sheet").click();
  await page.getByTestId("knowledge-sheet-workbench").waitFor({ state: "visible" });
  await page.getByTestId("ks-archetype-brace-taxonomy").waitFor({ state: "visible" });
  await page.waitForTimeout(300);
}

async function waitForImgLoaded(locator, label) {
  await locator.waitFor({ state: "visible" });
  await locator.scrollIntoViewIfNeeded();
  const handle = await locator.elementHandle();
  assert(handle, `[${label}] Image element missing`);
  await locator.page().waitForFunction(
    (img) => Boolean(img && img.complete && img.naturalWidth > 0),
    handle,
    { timeout: 10000 },
  );
}

async function checkPathwayGeometry(page, baseUrl, direction) {
  const pairs = [[0,1],[1,2],[1,4],[0,4],[2,3],[3,4],[4,5],[5,6],[6,7],
    [6,1],[5,2],[4,2],[5,7],[3,2],[7,0],[8,1],[7,99]];
  const deck = JSON.parse(fs.readFileSync(GOLDEN_FIXTURE_V3, "utf8"));
  const graph = deck.pages.find(p => p.pageId === "pg_pathway");
  graph.layoutConfig = { ...graph.layoutConfig, direction };
  const root = graph.nodes.find(n => n.tier === "root");
  const latex = "\\frac{(a_1+b_1)^2+(a_2+b_2)^2+(a_3+b_3)^2}{\\sqrt{x_1^2+x_2^2+x_3^2}}";
  graph.nodes = [root, ...Array.from({ length: 10 }, (_, i) => ({
    id: "n" + i, parentId: root.id, orderIndex: i, tier: "species", zoomLevel: "L1",
    title: "转化节点 " + i, subtitle: i === 4 ? "反应条件与产物的对应关系".repeat(4) : "",
    formulas: i === 4 ? [{ id: "f_long", latex }, { id: "f_second", latex: "v_0+at" }] : [],
  }))];
  graph.edges = pairs.map(([s, t], i) => ({
    id: "e" + i, source: "n" + s, target: "n" + t, kind: "transforms",
    conditionLabel: i % 2 ? "条件 " + i : "先检查适用条件和变化方向，再比较两端的极限情况。".repeat(3),
    conditionLatex: i % 2 ? latex : undefined,
  }));
  await page.route("**/knowledge-sheets/deck_golden_v3_atlas*", async route => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), deck } });
  });
  await openWorkbenchSheet(page, baseUrl);
  await page.getByTestId("ks-page-tab-pg_pathway").click();
  await page.getByTestId("ks-zoom-L3").click();
  await page.locator('.ks-pathway-canvas[data-measured="true"]').waitFor();
  await page.locator(".ks-pathway-warning").waitFor({ timeout: 5000 });
  const result = await page.evaluate(async pairs => {
    await document.fonts.ready;
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    const root = document.querySelector(".ks-pathway-canvas");
    const cards = Array.from(root.querySelectorAll(".ks-pathway-node"), el => ({
      id: el.dataset.nodeId, rect: el.getBoundingClientRect(),
    }));
    const labels = Array.from(root.querySelectorAll("[data-edge-label]"), el => {
      const boxes = [el, ...el.querySelectorAll(".ks-edge-capsule,.katex")].map(n => n.getBoundingClientRect());
      return {
        left: Math.min(...boxes.map(r => r.left)), top: Math.min(...boxes.map(r => r.top)),
        right: Math.max(...boxes.map(r => r.right)), bottom: Math.max(...boxes.map(r => r.bottom)),
      };
    });
    const paths = [...root.querySelectorAll("path[data-route]")];
    const overlap = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
    const errors = [];
    for (const [index, box] of labels.entries()) {
      if (labels.slice(index + 1).some(r => overlap(box, r))) errors.push(["labels", index]);
      if (cards.some(c => overlap(box, c.rect))) errors.push(["card-label", index]);
    }
    for (const path of paths) {
      const endpoints = pairs[Number(path.dataset.route.slice(1))].map(n => "n" + n);
      const ctm = path.getScreenCTM();
      const margin = Math.hypot(ctm.a, ctm.b) * 9;
      const length = path.getTotalLength();
      for (let i = 0; i <= 200; i++) {
        const { x, y } = path.getPointAtLength(length * i / 200).matrixTransform(ctm);
        if (!Number.isFinite(x + y)) throw Error("Non-finite SVG coordinate");
        for (const { id, rect: b } of cards) {
          if (!endpoints.includes(id) && x > b.left - margin && x < b.right + margin &&
            y > b.top - margin && y < b.bottom + margin) errors.push([path.dataset.route, id, i]);
        }
      }
    }
    return { nodes: cards.length, paths: paths.length, back: paths.filter(p => p.classList.contains("is-back-edge")).length,
      labels: labels.length, errors, math: root.querySelectorAll("[data-edge-label] .katex").length };
  }, pairs);
  assert.deepEqual(result, { nodes: 10, paths: 16, back: 5, labels: 16, errors: [], math: 8 });
  console.log("PASS DOM routing", direction, "200 segments per edge, 9px clearance, one broken link", result);
}
async function main() {
  const tempHome = fs.mkdtempSync(path.join(os.tmpdir(), "ks-e2e-home-"));
  const customPdfDir = process.env.KS_VERIFY_PDF_DIR || process.env.KS_PDF_OUT_DIR;
  const pdfDir = customPdfDir
    ? (fs.mkdirSync(customPdfDir, { recursive: true }), customPdfDir)
    : fs.mkdtempSync(path.join(os.tmpdir(), "ks-e2e-pdfs-"));

  const pyPort = await findFreePort();
  const nextPort = await findFreePort();
  const pyProc = startBackendServer(pyPort, tempHome, GOLDEN_FIXTURE, GOLDEN_FIXTURE_V3);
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
      await postEmpty(`http://127.0.0.1:${pyPort}/api/reading/__test/reset-overrides`);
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

      await openWorkbenchSheet(page, baseUrl);
      await checkViewport(page, vp, "light");
      const modal = page.getByTestId("reading-concept-map-modal");
      await modal.getByRole("button").first().focus();
      for (const key of ["Shift+Tab", "Tab"]) {
        await page.keyboard.press(key);
        assert(await modal.evaluate(el => el.contains(document.activeElement)));
      }

      // Verify non-overview deck (golden_deck_v1.json) does NOT falsely render Page 0 overview badge
      assert.equal(
        await page.getByTestId("ks-atlas-overview-tab").count(),
        0,
        "Expected 0 ks-atlas-overview-tab on non-overview golden_deck_v1.json",
      );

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
      await page.waitForFunction(() =>
        /1\s*\//.test(document.querySelector('[data-testid="ks-cloze-status"]')?.textContent ?? ""));
      const statusAfterOne = await page.getByTestId("ks-cloze-status").innerText();
      assert(statusAfterOne.includes("1 /"), `Expected cloze status 1 /, got ${statusAfterOne}`);
      await page.getByTestId("ks-cloze-reveal-all-btn").click();
      assert.equal(await page.locator(".ks-cloze-target.is-masked").count(), 0);
      await page.getByTestId("ks-cloze-reset-btn").click();
      assert.equal(await page.locator(".ks-cloze-target.is-revealed").count(), 0);
      await page.getByTestId("ks-cloze-select").selectOption("none");

      // Wave 2: Medium-confidence figure candidate attach + /figure-crop PNG load + reload persistence
      const figPicker = page.getByTestId("ks-fig-picker-ks_mot_c_proj");
      await figPicker.waitFor({ state: "visible" });
      assert.equal(await figPicker.getAttribute("data-fig-tier"), "medium");
      await page.getByTestId("ks-fig-candidates-btn-ks_mot_c_proj").click();
      const figStrip = page.getByTestId("ks-fig-strip-ks_mot_c_proj");
      await figStrip.waitFor({ state: "visible" });
      await page.keyboard.press("Escape");
      await figStrip.waitFor({ state: "hidden" });
      assert(await modal.isVisible());
      const openCandidates = page.getByTestId("ks-fig-candidates-btn-ks_mot_c_proj");
      assert(await openCandidates.evaluate(el => el === document.activeElement));
      await openCandidates.click();
      await waitForImgLoaded(
        figStrip.locator("img").first(),
        `FigureStripThumb-${vp.width}x${vp.height}`,
      );
      const candCount = await figStrip.getByTestId("ks-fig-cand-ks_mot_c_proj").count();
      assert(candCount >= 2, `Expected >= 2 candidate thumbnails, got ${candCount}`);
      await Promise.all([
        page.waitForResponse(
          (res) => res.url().includes("/knowledge-sheets/deck_golden_h_phys_v1/overrides") && res.status() === 200,
        ),
        figStrip.getByTestId("ks-fig-cand-ks_mot_c_proj").nth(1).click(),
      ]);
      assert.equal(await figPicker.getAttribute("data-fig-tier"), "high");
      await waitForImgLoaded(
        figPicker.getByTestId("ks-figure-crop-img"),
        `AttachedFigureCrop-${vp.width}x${vp.height}`,
      );

      // Reload & verify figureOverride persisted from backend
      await openWorkbenchSheet(page, baseUrl);
      assert.equal(await page.getByTestId("ks-fig-picker-ks_mot_c_proj").getAttribute("data-fig-tier"), "high");
      await waitForImgLoaded(
        page.getByTestId("ks-fig-picker-ks_mot_c_proj").getByTestId("ks-figure-crop-img"),
        `PersistedFigureCrop-${vp.width}x${vp.height}`,
      );

      // Wave 2: Inline double-click edit + Undo/Redo + reload persistence + Snapshot rollback
      const expandTrigger = page.getByTestId("ks-expand-trigger-ks_mot_c_proj");
      await expandTrigger.click();
      const expandForm = page.getByTestId("ks-branch-expand-form");
      await expandForm.waitFor({ state: "visible" });
      await page.getByTestId("ks-expand-template").check();
      await page.keyboard.press("Escape");
      await expandForm.waitFor({ state: "hidden" });
      await page.waitForFunction(() => document.activeElement?.getAttribute("data-testid") === "ks-expand-trigger-ks_mot_c_proj");
      assert(await modal.isVisible());
      const projTitle = page.getByTestId("ks-edit-title-ks_mot_c_proj");
      await projTitle.scrollIntoViewIfNeeded();
      await projTitle.dblclick();
      const titleInput = page.getByTestId("ks-edit-title-ks_mot_c_proj-input");
      await titleInput.waitFor({ state: "visible" });
      await titleInput.fill("discard on escape");
      await titleInput.press("Escape");
      await titleInput.waitFor({ state: "hidden" });
      await page.waitForFunction(() => document.activeElement?.getAttribute("data-testid") === "ks-edit-title-ks_mot_c_proj");
      assert(await modal.isVisible());
      assert(!(await projTitle.innerText()).includes("discard on escape"));
      await projTitle.dblclick();
      await titleInput.fill("匀变速曲线运动（精修版）");
      await Promise.all([
        page.waitForResponse(
          (res) => res.url().includes("/knowledge-sheets/deck_golden_h_phys_v1/overrides") && res.status() === 200,
        ),
        titleInput.press("Enter"),
      ]);
      // Receiving PATCH headers can precede React committing the hydrated response.
      const waitForCommittedTitle = (title) => page.waitForFunction(
        (expected) => document.querySelector('[data-testid="ks-edit-title-ks_mot_c_proj"]')
          ?.textContent?.trim() === expected, title, { timeout: 5000 },
      );
      await waitForCommittedTitle("匀变速曲线运动（精修版）");
      assert.equal((await projTitle.innerText()).trim(), "匀变速曲线运动（精修版）");

      // Undo then Redo before reload
      await Promise.all([
        page.waitForResponse(
          (res) => res.url().includes("/knowledge-sheets/deck_golden_h_phys_v1/overrides") && res.status() === 200,
        ),
        page.getByTestId("ks-undo-btn").click(),
      ]);
      await waitForCommittedTitle("匀变速曲线运动");
      assert.equal((await projTitle.innerText()).trim(), "匀变速曲线运动");
      await Promise.all([
        page.waitForResponse(
          (res) => res.url().includes("/knowledge-sheets/deck_golden_h_phys_v1/overrides") && res.status() === 200,
        ),
        page.getByTestId("ks-redo-btn").click(),
      ]);
      await waitForCommittedTitle("匀变速曲线运动（精修版）");
      assert.equal((await projTitle.innerText()).trim(), "匀变速曲线运动（精修版）");

      // Reload & verify edited title persisted, then verify 10-slot Snapshot Rollback
      await openWorkbenchSheet(page, baseUrl);
      assert.equal(
        (await page.getByTestId("ks-edit-title-ks_mot_c_proj").innerText()).trim(),
        "匀变速曲线运动（精修版）",
      );
      const snapSelect = page.getByTestId("ks-snapshot-select");
      await snapSelect.waitFor({ state: "visible" });
      const inlineSnapVal = await snapSelect.evaluate((sel) => {
        const opt = Array.from(sel.options).find((o) => o.text.includes("inline_edit"));
        return opt ? opt.value : "";
      });
      assert(inlineSnapVal, "Expected an inline_edit snapshot option for rollback");
      await Promise.all([
        page.waitForResponse(
          (res) => res.url().includes("/snapshots/rollback") && res.status() === 200,
        ),
        snapSelect.selectOption(inlineSnapVal),
      ]);
      await page.waitForFunction(
        () => {
          const el = document.querySelector('[data-testid="ks-edit-title-ks_mot_c_proj"]');
          return el && el.textContent && el.textContent.trim() === "匀变速曲线运动";
        },
        null,
        { timeout: 5000 },
      );
      assert.equal(
        (await page.getByTestId("ks-edit-title-ks_mot_c_proj").innerText()).trim(),
        "匀变速曲线运动",
      );
      assert.equal(
        await page.getByTestId("ks-fig-picker-ks_mot_c_proj").getAttribute("data-fig-tier"),
        "high",
      );

      // Wave 2: Exam Cram Lens + Cloze combined state
      await page.getByTestId("ks-cram-toggle-btn").click();
      assert.equal(
        await page.locator('[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage').getAttribute("data-cram-active"),
        "true",
      );
      const masteredPill = page.getByTestId("ks-cram-pill-ks_mot_c_unif");
      await masteredPill.waitFor({ state: "visible" });
      assert.equal(await masteredPill.getAttribute("data-cram-collapsed"), "true");
      await page
        .locator('[data-node-id="ks_mot_c_accel"][data-cram-critical="true"]')
        .waitFor({ state: "visible" });

      // Expand mastered branch then re-collapse it
      await masteredPill.click();
      assert.equal(await page.getByTestId("ks-cram-pill-ks_mot_c_unif").count(), 0);
      await page.getByTestId("ks-cram-collapse-ks_mot_c_unif").click();
      await masteredPill.waitFor({ state: "visible" });

      // Enable Cloze formulas simultaneously with Cram Lens active
      await page.getByTestId("ks-cloze-select").selectOption("formulas");
      await page.waitForTimeout(150);
      assert((await page.locator(".ks-cloze-target.is-masked").count()) > 0, "Expected masked cloze formulas under Cram+Cloze");
      assert((await page.locator('[data-cram-collapsed="true"]').count()) >= 1, "Expected collapsed mastered pill under Cram+Cloze");
      await auditRenderedSheetPage(
        page,
        '[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage',
        `Workbench-${vp.width}x${vp.height}-CramCloze`,
      );
      await page.getByTestId("ks-cloze-select").selectOption("none");
      await page.getByTestId("ks-cram-toggle-btn").click();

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
      const p12Main = page.locator('[data-jump-page="12"][data-source-material="rm_a1b2c3d4e5f6"]').first();
      const p12Slides = page.locator('[data-jump-page="12"][data-source-material="rm_c1c2c3d4e5f6"]').first();
      assert(await p12Main.isVisible());
      await Promise.all([
        page.waitForURL(url => url.pathname.endsWith("/learning/reading/materials") &&
          url.searchParams.get("material") === "rm_c1c2c3d4e5f6" &&
          url.searchParams.get("unit") === "12" && url.searchParams.get("bbox") === "100,200,500,600" &&
          url.searchParams.get("bboxSpace") === "normalised"),
        p12Slides.click(),
      ]);
      console.log("PASS cross-book source jump, candidate, branch and inline Escape", vp.width);

      assert.deepStrictEqual(consoleErrors, [], `Console errors at ${vp.width}x${vp.height}: ${consoleErrors.join(" | ")}`);
      assert.deepStrictEqual(pageErrors, [], `Page errors at ${vp.width}x${vp.height}: ${pageErrors.join(" | ")}`);
      await context.close();
      console.log(`PASS Workbench audit at ${vp.width}x${vp.height}`);
    }

    // =========================================================================
    // Part B: Zero-Chrome /sheet-print/[deckId] + Real Single, Multi-Page & Cram+Cloze A4 Vector PDF
    // =========================================================================
    await postEmpty(`http://127.0.0.1:${pyPort}/api/reading/__test/reset-overrides`);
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
        inspectPdfWithPython(multiPdfPath, 3, ["运动的性质分类", "牛顿", "伏安法"], await printZooms(page));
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
        inspectPdfWithPython(singlePdfPath, 1, ["运动的性质分类"], await printZooms(page));
        console.log(`PASS Single-page A4 Vector PDF verified (${singleBuf.length} bytes)`);
      }

      // Wave 2: Cram + Cloze combined PrintRoute audit & A4 Vector PDF Export
      await page.goto(
        `${baseUrl}/sheet-print/deck_golden_h_phys_v1?materialId=rm_a1b2c3d4e5f6&paper=A4&landscape=1&zoom=L3&cram=1&cloze=formulas`,
        { waitUntil: "networkidle" },
      );
      await page.waitForFunction(() => window.__LUCERN_SHEET_PRINT_READY__ === true, null, {
        timeout: 20000,
      });
      assert.equal(await page.locator(".ks-page-frame").count(), 3, "Expected 3 print page frames in Cram+Cloze mode");
      const cramMotionFrame = page.locator('.ks-page-frame[data-page-id="pg_motion"]');
      assert((await cramMotionFrame.locator('[data-cram-collapsed="true"]').count()) >= 1, "Expected collapsed mastered pill on print route");
      assert((await cramMotionFrame.locator('[data-cram-critical="true"]').count()) >= 1, "Expected highlighted critical branch on print route");
      assert((await cramMotionFrame.locator(".ks-cloze-target.is-masked").count()) >= 1, "Expected masked cloze formula targets on print route");
      for (const pageId of ["pg_motion", "pg_newton", "pg_matrix"]) {
        const frame = page.locator(`.ks-page-frame[data-page-id="${pageId}"]`);
        const zoomAttr = Number(await frame.getAttribute("data-print-zoom"));
        assert(
          zoomAttr >= 0.65 && zoomAttr <= 0.79,
          `[${vp.width}x${vp.height}] Cram+Cloze Page ${pageId} --ks-print-zoom=${zoomAttr} out of [0.65, 0.79]`,
        );
        await auditRenderedSheetPage(
          page,
          `.ks-page-frame[data-page-id="${pageId}"]`,
          `PrintRoute-CramCloze-${vp.width}x${vp.height}-${pageId}`,
        );
      }

      if (vp.width === 1440) {
        const cramPdfPath = path.join(pdfDir, "golden_cram_cloze_a4.pdf");
        const cramBuf = await page.pdf({
          path: cramPdfPath,
          preferCSSPageSize: true,
          printBackground: true,
        });
        assert(cramBuf.subarray(0, 5).toString("ascii") === "%PDF-", "Cram+Cloze PDF missing %PDF- header");
        inspectPdfWithPython(cramPdfPath, 3, ["运动的性质分类", "牛顿", "伏安法"], await printZooms(page));
        console.log(`PASS Cram+Cloze A4 Vector PDF verified (${cramBuf.length} bytes)`);
      }

      assert.deepStrictEqual(consoleErrors, [], `PrintRoute console errors: ${consoleErrors.join(" | ")}`);
      assert.deepStrictEqual(pageErrors, [], `PrintRoute page errors: ${pageErrors.join(" | ")}`);
      await context.close();
    }

    // =========================================================================
    // Part C: Wave 3 Workbench (All 6 Archetypes, Page 0 Atlas Jump, Multi-Source UI, InfographicExportModal)
    // =========================================================================
    await postEmpty(`http://127.0.0.1:${pyPort}/api/reading/__test/active-fixture/v3`);
    await postEmpty(`http://127.0.0.1:${pyPort}/api/reading/__test/reset-overrides`);

    for (const vp of [
      { width: 1440, height: 900 },
      { width: 960, height: 720 },
    ]) {
      for (const theme of ["light", "dark"]) {
      const context = await browser.newContext({ viewport: vp });
      await context.routeWebSocket("**/ws*", (socket) => socket.close());
      await context.route(/\/api\/settings(\/ui)?(\?.*)?$/, async route => {
        const response = await route.fetch();
        const settings = await response.json();
        (settings.ui ?? settings).theme = theme;
        await route.fulfill({ response, json: settings });
      });
      await context.addInitScript((mode) => {
        localStorage.setItem("deeptutor-theme", mode);
        localStorage.setItem("deeptutor-language", "zh");
        localStorage.setItem("deeptutor-response-language", "zh");
      }, theme);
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

      await openWorkbenchSheet(page, baseUrl);
      await page.getByTestId("ks-atlas-overview-bar").waitFor({ state: "visible" });
      await page.getByTestId("ks-atlas-overview-tab").waitFor({ state: "visible" });
      await checkViewport(page, vp, theme);
      if (theme === "dark") {
        assert(await page.evaluate(() => document.documentElement.classList.contains("dark") ||
          document.documentElement.dataset.theme === "dark"));
      }

      // 1. Audit Page 0 Atlas Overview
      await auditRenderedSheetPage(
        page,
        '[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage',
        `V3-Workbench-${vp.width}x${vp.height}-pg_atlas_overview`,
      );

      // 2. Verify Multi-Source role badges & drawer lazy load
      const roleBadges = page.getByTestId("ks-source-role-badges");
      await roleBadges.waitFor({ state: "visible" });
      assert(
        (await roleBadges.locator("[data-source-role]").count()) >= 4,
        "Expected 4 source role badges (textbook/slides/mistakes/notes)",
      );
      await page.getByTestId("ks-multisource-toggle-btn").click();
      await page.getByTestId("ks-multisource-panel").waitFor({ state: "visible" });
      await page.getByTestId("ks-extra-source-rm_c1c2c3d4e5f6").waitFor({ state: "visible" });
      const archOptCount = await page.getByTestId("ks-archetype-select").locator("option").count();
      assert.equal(archOptCount, 7, `Expected 7 archetype options (auto + 6), got ${archOptCount}`);
      await page.keyboard.press("Escape");
      await page.getByTestId("ks-multisource-panel").waitFor({ state: "hidden" });
      assert(await page.getByTestId("ks-multisource-toggle-btn").evaluate(el => el === document.activeElement));

      // 3. Verify Page 0 Atlas cross-page jump -> pg_decision
      await page.locator(".ks-stage-wrap").evaluate(el => { el.scrollTop = el.scrollHeight; });
      await page.getByTestId("ks-atlas-jump-pg_decision").click();
      await page.getByTestId("ks-archetype-decision-router").waitFor({ state: "visible" });
      await checkScrollReset(page);
      assert.equal(
        await page.locator('[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage').getAttribute("data-active-page"),
        "pg_decision",
      );
      assert.equal(
        await page.locator('[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage').getAttribute("data-atlas-highlighted"),
        "true",
      );

      // 4. Verify InfographicExportModal opens prefilled & renders SVG preview
      await page.getByTestId("ks-export-infographic-btn").click();
      await page.getByTestId("infographic-export-modal").waitFor({ state: "visible" });
      await page.getByTestId("infographic-preview-svg").waitFor({ state: "visible" });
      const prefillTitle = await page.getByTestId("infographic-title-input").inputValue();
      const prefillFormulas = await page.getByTestId("infographic-formulas-input").inputValue();
      const prefillTraps = await page.getByTestId("infographic-traps-input").inputValue();
      assert(prefillTitle.includes("力学审题方法决策路由"), `Unexpected prefill title: ${prefillTitle}`);
      assert(prefillFormulas.length > 0, "Expected prefilled formulas in InfographicExportModal");
      assert(prefillTraps.includes("矢量方程先定正方向"), `Expected prefilled redline trap, got: ${prefillTraps}`);
      await page.keyboard.press("Escape");
      await page.getByTestId("infographic-export-modal").waitFor({ state: "hidden" });

      // 5. Audit all 6 cognitive archetypes cleanly
      const v3Pages = [
        ["pg_motion", "ks-archetype-brace-taxonomy"],
        ["pg_newton", "ks-archetype-axiom-derivation"],
        ["pg_matrix", "ks-archetype-contrast-matrix"],
        ["pg_decision", "ks-archetype-decision-router"],
        ["pg_pathway", "ks-archetype-pathway-web"],
        ["pg_chrono", "ks-archetype-chrono-causal-lane"],
      ];
      if (vp.width === 1440 && theme === "light") {
        for (const [pageId, testId] of v3Pages) {
          await page.getByTestId("ks-atlas-overview-tab").click();
          const stage = page.locator(".ks-sheet-stage");
          const jump = page.getByTestId(`ks-atlas-jump-${pageId}`);
          await jump.waitFor({ state: "visible" });
          assert(!/pg_/.test(await stage.innerText()), "Overview leaked a navigation ID");
          await jump.click();
          await page.getByTestId(testId).waitFor({ state: "visible" });
          assert.equal(await stage.getAttribute("data-active-page"), pageId);
        }
        console.log("PASS Atlas paper labels + 6/6 overview jump targets");
      }
      for (const [pageId, testId] of v3Pages) {
        await page.getByTestId(`ks-page-tab-${pageId}`).click();
        await page.getByTestId(testId).waitFor({ state: "visible" });
        await page.waitForTimeout(200);
        await checkScrollReset(page);
        await auditRenderedSheetPage(
          page,
          '[data-testid="knowledge-sheet-workbench"] .ks-sheet-stage',
          `V3-Workbench-${vp.width}x${vp.height}-${pageId}`,
        );
        if (customPdfDir && vp.width === 1440 && ["pg_decision", "pg_pathway", "pg_chrono"].includes(pageId)) {
          await page.evaluate(() => document.fonts.ready);
          await page.setViewportSize({ width: 1680, height: 1400 });
          await page.getByTestId("ks-fullscreen-btn").click();
          await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
          if (pageId === "pg_pathway") {
            assert(await page.locator(".ks-pathway-scroll").evaluate(el => el.scrollWidth <= el.clientWidth),
              "Full-screen pathway preview clips the rightmost card");
          }
          await page.locator(".ks-sheet-stage").screenshot({
            path: path.join(pdfDir, `${pageId.slice(3)}-${theme}.png`), animations: "disabled",
          });
          await page.getByTestId("ks-fullscreen-btn").click();
          await page.setViewportSize(vp);
        }
        if (pageId === "pg_pathway") {
          const pwEdges = await page.locator(".ks-pathway-edge-path").count();
          const pwDashed = await page.locator(".ks-pathway-edge-path.is-dashed").count();
          assert(pwEdges >= 4, `Expected >=4 pathway edge paths, got ${pwEdges}`);
          assert(pwDashed >= 1, `Expected >=1 dashed cross_link/back edge, got ${pwDashed}`);
        }
        if (pageId === "pg_chrono") {
          await page.locator('[data-lane-id="lane_classic"]').waitFor({ state: "visible" });
          await page.locator('[data-lane-id="lane_rel"]').waitFor({ state: "visible" });
        }
      }

      assert.deepStrictEqual(consoleErrors, [], `V3 Workbench console errors at ${vp.width}x${vp.height}: ${consoleErrors.join(" | ")}`);
      assert.deepStrictEqual(pageErrors, [], `V3 Workbench page errors at ${vp.width}x${vp.height}: ${pageErrors.join(" | ")}`);
      await context.close();
      console.log(`PASS V3 Workbench 6-archetype audit at ${vp.width}x${vp.height}`);
      }
    }

    for (const direction of ["LR", "TB"]) {
      const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: "zh-CN" });
      await context.routeWebSocket("**/ws*", socket => socket.close());
      await context.addInitScript(() => localStorage.setItem("deeptutor-language", "zh"));
      await checkPathwayGeometry(await context.newPage(), baseUrl, direction);
      await context.close();
    }
    // =========================================================================
    // Part D: Wave 3 Multi-Page A4 Vector PDF (Page 0 + All 6 Archetypes = 7 Pages)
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
        `${baseUrl}/sheet-print/deck_golden_v3_atlas?materialId=rm_b1b2c3d4e5f6&paper=A4&landscape=1&zoom=L3&cloze=none`,
        { waitUntil: "networkidle" },
      );
      await page.waitForFunction(() => window.__LUCERN_SHEET_PRINT_READY__ === true, null, {
        timeout: 20000,
      });

      const v3PageIds = [
        "pg_atlas_overview",
        "pg_motion",
        "pg_newton",
        "pg_matrix",
        "pg_decision",
        "pg_pathway",
        "pg_chrono",
      ];
      assert.equal(
        await page.locator(".ks-page-frame").count(),
        v3PageIds.length,
        `Expected ${v3PageIds.length} V3 print page frames`,
      );
      for (const pageId of v3PageIds) {
        const frame = page.locator(`.ks-page-frame[data-page-id="${pageId}"]`);
        const zoomAttr = Number(await frame.getAttribute("data-print-zoom"));
        assert(
          zoomAttr >= 0.65 && zoomAttr <= 0.79,
          `[V3 ${vp.width}x${vp.height}] Page ${pageId} --ks-print-zoom=${zoomAttr} out of [0.65, 0.79]`,
        );
        await auditRenderedSheetPage(
          page,
          `.ks-page-frame[data-page-id="${pageId}"]`,
          `V3-PrintRoute-${vp.width}x${vp.height}-${pageId}`,
        );
        console.log(`PASS V3 PrintRoute ${vp.width}x${vp.height} ${pageId} zoom=${zoomAttr}`);
      }

      if (vp.width === 1440) {
        const v3PdfPath = path.join(pdfDir, "golden_v3_all6_a4.pdf");
        const v3Buf = await page.pdf({
          path: v3PdfPath,
          preferCSSPageSize: true,
          printBackground: true,
        });
        assert(v3Buf.subarray(0, 5).toString("ascii") === "%PDF-", "V3 PDF missing %PDF- header");
        inspectPdfWithPython(v3PdfPath, 7, [
          "全书总纲鸟瞰",
          "运动的性质分类",
          "牛顿定律",
          "伏安法",
          "动量守恒定律",
          "亚铁离子",
          "狭义相对论",
        ], await printZooms(page));
        console.log(`PASS V3 7-Page All-6-Archetype A4 Vector PDF verified (${v3Buf.length} bytes)`);
      }

      if (vp.width === 1440) {
        for (const name of ["axis-original", "axis-reordered", "dense-page"]) {
          const fixture = JSON.parse(fs.readFileSync(path.join(path.dirname(GOLDEN_FIXTURE), "regression", name + ".json"), "utf8"));
          await page.route("**/knowledge-sheets/deck_golden_v3_atlas*", async route => {
            const response = await route.fetch();
            const body = await response.json();
            await route.fulfill({ response, json: { ...body, deck: fixture } });
          }, { times: 1 });
          await page.reload({ waitUntil: "networkidle" });
          await page.waitForFunction(() => window.__LUCERN_SHEET_PRINT_READY__ || window.__LUCERN_SHEET_PRINT_ERROR__);
          const report = await page.evaluate(() => ({
            error: window.__LUCERN_SHEET_PRINT_ERROR__, ready: window.__LUCERN_SHEET_PRINT_READY__,
            formulas: [...document.querySelectorAll("[data-formula-id]")].filter(el =>
              el.getClientRects().length && el.querySelector(".katex")).map(el => el.dataset.formulaId),
            zoom: [...document.querySelectorAll(".ks-page-frame")].map(el => Number(el.dataset.printZoom)),
          }));
          if (report.error) {
            assert.equal(name, "dense-page");
            assert(!report.ready && await page.getByTestId("ks-print-now-btn").isDisabled());
            assert(report.error.includes("A3"));
          } else {
            assert(report.ready && report.zoom.every(z => z >= 0.65));
            const expected = fixture.pages.flatMap(p => p.nodes.flatMap(n => (n.formulas ?? []).map(f => f.id)));
            assert.deepEqual(new Set(report.formulas), new Set(expected));
            if (name === "dense-page") {
              assert(report.zoom.length > 1 && report.zoom.length <= 24);
              const file = path.join(pdfDir, "dense-check.pdf");
              await page.pdf({ path: file, preferCSSPageSize: true, printBackground: true });
              inspectPdfWithPython(file, report.zoom.length, [], report.zoom);
            } else assert.equal(report.formulas.length, 4);
          }
          console.log("PASS replay", name, report.formulas.length, JSON.stringify(report.zoom), report.error || "");
        }
      }
      assert.deepStrictEqual(consoleErrors, [], `V3 PrintRoute console errors: ${consoleErrors.join(" | ")}`);
      assert.deepStrictEqual(pageErrors, [], `V3 PrintRoute page errors: ${pageErrors.join(" | ")}`);
      await context.close();
    }

    console.log("ALL KNOWLEDGE SHEET E2E CHECKS PASSED");
  } finally {
    if (browser) await browser.close().catch(() => {});
    const waitExit = (proc) =>
      new Promise((resolve) => {
        if (!proc || proc.exitCode !== null) return resolve();
        proc.once("exit", () => resolve());
        proc.kill();
        setTimeout(() => resolve(), 2000);
      });
    await Promise.all([waitExit(nextProc), waitExit(pyProc)]);
    try {
      fs.rmSync(tempHome, { recursive: true, force: true, maxRetries: 10, retryDelay: 150 });
    } catch {
      // ignore Windows SQLite handle release race
    }
    if (!customPdfDir) {
      try {
        fs.rmSync(pdfDir, { recursive: true, force: true, maxRetries: 10, retryDelay: 150 });
      } catch {
        // ignore
      }
    }
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});

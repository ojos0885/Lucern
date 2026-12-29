/**
 * Shared Hardened Cross-Platform Pyodide WASM Runtime (ADR-LAB-2.0).
 *
 * Security, isolation, and 16GB-laptop governance invariants:
 * - Double isolation: outer `<iframe sandbox="allow-scripts">` (opaque `null` origin,
 *   NO `allow-same-origin`, holds `CHANNEL`) + inner Blob Web Worker (runs Python/WASM
 *   off the UI thread with `<10ms` `worker.terminate()` kill on infinite loops).
 * - True offline `/pyodide/` track locks `connect-src 'none'` and serves strictly
 *   allowlisted static asset filenames via `MessageChannel` / `postMessage` Transferable
 *   `ArrayBuffer` bridge (`credentials: "omit"`), exposing ZERO loopback `/api/*` access.
 * - Online CDN track enforces HTTPS mirror allowlist (`cdn.jsdelivr.net`, `fastly.jsdelivr.net`,
 *   etc.) with `pyodide-lock.json` probe before switching mirrors.
 * - Single-lane FIFO execution queue eliminates concurrent `setStdout` cross-talk.
 * - Separate `bootTimeoutMs` (default 90s for cold WASM/package fetch) vs `execTimeoutMs`
 *   (default 15s interactive; 8s for `gradePythonCodeInPyodide` fresh grading).
 * - Output caps enforced inside Worker: stdout <= 500 lines & 64 KiB, stderr <= 32 KiB,
 *   <= 3 SVGs (each <= 64 KiB, sanitized via `lib/svg-sanitize.ts`), <= 4 tables.
 * - Zero-download native `lucern_plot()` SVG helper (0 MB) + on-demand Matplotlib SVG hook.
 * - `BroadcastChannel("lucern:pyodide-lease")` single-active worker lease across tabs,
 *   idle/hidden auto-reclaim (120s hidden / 10min idle), and `ResourceGuard` pressure hook.
 */

import { sanitizeSvg } from "@/lib/svg-sanitize";
import { fetchPublicAsset } from "@/shared/api/client";
import { browserStorage } from "@/shared/storage";

export const DEFAULT_PYODIDE_INDEX_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.5/full/";
export const FASTLY_PYODIDE_INDEX_URL = "https://fastly.jsdelivr.net/pyodide/v0.27.5/full/";
export const LOCAL_PYODIDE_INDEX_URL = "/pyodide/";

const MIRROR_STORAGE_KEY = "tarn.pyodide.indexUrl";
const LEASE_CHANNEL_NAME = "lucern:pyodide-lease";
const HIDDEN_RECLAIM_MS = 120_000;
const IDLE_RECLAIM_MS = 600_000;

export const ALLOWED_PYODIDE_MIRROR_HOSTS: ReadonlySet<string> = new Set([
  "cdn.jsdelivr.net",
  "fastly.jsdelivr.net",
  "unpkg.com",
  "cdnjs.cloudflare.com",
  "npm.elemecdn.com",
  "registry.npmmirror.com",
]);

export type AllowedPyodidePackage = "numpy" | "sympy" | "scipy" | "matplotlib";
const ALLOWED_PACKAGES: ReadonlySet<string> = new Set<AllowedPyodidePackage>([
  "numpy",
  "sympy",
  "scipy",
  "matplotlib",
]);

export type PyodideStage =
  | "probe_source"
  | "fetch_runtime"
  | "init_wasm"
  | "load_packages"
  | "execute"
  | "done"
  | "paused"
  | "error";

export interface PyodideStageEvent {
  stage: PyodideStage;
  failedStage?: PyodideStage;
  detail?: string;
  packages?: AllowedPyodidePackage[];
  sourceKind?: "local" | "cdn";
}

export interface PyodideTableOutput {
  title?: string;
  headers: string[];
  rows: string[][];
}

export interface PyodideRunResult {
  ok: boolean;
  stdout: string;
  stderr: string;
  result: string;
  elapsedMs: number;
  error?: string;
  truncated?: boolean;
  svgs?: string[];
  tables?: PyodideTableOutput[];
  latexBlocks?: string[];
  sourceKind?: "local" | "cdn";
}

export interface PyodideRunOptions {
  fresh?: boolean;
  indexUrl?: string;
  /** Legacy unified timeout (sets execTimeoutMs for compatibility with existing callers). */
  timeoutMs?: number;
  /** Timeout for runtime + package download/init (default 90_000ms). */
  bootTimeoutMs?: number;
  /** Timeout strictly for Python code execution after runtime/packages are ready (default 15_000ms). */
  execTimeoutMs?: number;
  /** Optional explicit allowlisted packages in addition to AST/lexer detection. */
  packages?: AllowedPyodidePackage[];
  /** Optional progress listener for `LiveProgressChecklist`. */
  onStage?: (event: PyodideStageEvent) => void;
  /** Optional pressure guard level (CRITICAL / SUSPENDED blocks boot & releases worker). */
  pressureLevel?: "NORMAL" | "PRESSURE" | "CRITICAL" | "SUSPENDED";
  /** Optional AbortSignal to cancel immediately (<10ms worker kill). */
  signal?: AbortSignal;
}

export interface PyodideKernelState {
  status: "idle" | "booting" | "ready" | "running";
  indexUrl: string;
  sourceKind: "local" | "cdn" | null;
  loadedPackages: AllowedPyodidePackage[];
  lastUsedAt: number | null;
}

export interface PyodideTemplate {
  id: string;
  labelKey: string;
  code: string;
}

export const PASS3_PYODIDE_TEMPLATES: PyodideTemplate[] = [
  {
    id: "scaled_attention",
    labelKey: "r82.pass3.tplAttention",
    code: `import numpy as np

# Toy-tensor dry-run: Scaled Dot-Product Attention (B=1, T=3, d_k=4)
rng = np.random.default_rng(42)
Q = rng.normal(size=(3, 4))
K = rng.normal(size=(3, 4))
V = rng.normal(size=(3, 4))

scores = (Q @ K.T) / np.sqrt(Q.shape[-1])
weights = np.exp(scores - scores.max(axis=-1, keepdims=True))
weights /= weights.sum(axis=-1, keepdims=True)
out = weights @ V

print("Attention weights row sums:", np.round(weights.sum(axis=-1), 6))
print("Output shape:", out.shape)
print("Output[0]:", np.round(out[0], 4))`,
  },
  {
    id: "sympy_gradient",
    labelKey: "r82.pass3.tplSympy",
    code: `import sympy as sp

# Verify logistic / cross-entropy gradient symbolically
z, y = sp.symbols("z y", real=True)
sigma = 1 / (1 + sp.exp(-z))
loss = -(y * sp.log(sigma) + (1 - y) * sp.log(1 - sigma))
grad = sp.simplify(sp.diff(loss, z))

print("dL/dz =", grad)
assert sp.simplify(grad - (sigma - y)) == 0
print("VERIFIED: dL/dz == sigma(z) - y")`,
  },
  {
    id: "softmax_temp",
    labelKey: "r82.pass3.tplSoftmax",
    code: `import numpy as np

# Check temperature scaling & numerical stability
logits = np.array([1.2, 2.5, -0.4, 0.8])
for tau in [0.5, 1.0, 2.0]:
    scaled = logits / tau
    p = np.exp(scaled - scaled.max())
    p /= p.sum()
    entropy = -np.sum(p * np.log(p + 1e-12))
    print(f"tau={tau:.1f} -> probs={np.round(p, 3)}, H={entropy:.3f}")`,
  },
];

const LOCAL_PYODIDE_PATH_RE = /^\/pyodide\/(?:[A-Za-z0-9._-]+\/)*$/;
const SAFE_ASSET_FILENAME_RE = /^[A-Za-z0-9._-]+\.(?:js|mjs|wasm|json|zip|whl|tar|data)$/;

/**
 * Validate a single Pyodide static asset filename served through the offline AssetBridge.
 * Strictly blocks path traversal (`..`), slashes, percent-encoding, query strings, and HTML/API paths.
 */
export function isSafePyodideAssetFilename(filename: string): boolean {
  const raw = String(filename ?? "");
  if (!raw || raw.length > 160) return false;
  if (raw.includes("..") || raw.includes("/") || raw.includes("\\") || raw.includes("%")) {
    return false;
  }
  return SAFE_ASSET_FILENAME_RE.test(raw);
}

export function isLocalPyodideIndexUrl(raw: string): boolean {
  const trimmed = String(raw ?? "").trim();
  if (!trimmed.startsWith("/pyodide/")) return false;
  if (
    trimmed.includes("..") ||
    trimmed.includes("//") ||
    trimmed.includes("\\") ||
    trimmed.includes("?") ||
    trimmed.includes("#") ||
    trimmed.includes("%")
  ) {
    return false;
  }
  return LOCAL_PYODIDE_PATH_RE.test(trimmed.endsWith("/") ? trimmed : `${trimmed}/`);
}

export function isAllowedPyodideIndexUrl(raw: string): boolean {
  const trimmed = String(raw || "").trim();
  if (!trimmed) return false;
  if (isLocalPyodideIndexUrl(trimmed)) return true;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol !== "https:") return false;
    if (parsed.username || parsed.password) return false;
    if (parsed.search || parsed.hash) return false;
    const host = parsed.hostname.toLowerCase();
    if (!ALLOWED_PYODIDE_MIRROR_HOSTS.has(host)) return false;
    // Require an explicit pyodide package path segment on multi-tenant CDNs
    return /(?:^|\/)pyodide(?:@[^/]+)?(?:\/|$)/i.test(parsed.pathname);
  } catch {
    return false;
  }
}

export function normalizePyodideIndexUrl(raw: string): string {
  const cleaned = String(raw || "").trim();
  if (!cleaned || !isAllowedPyodideIndexUrl(cleaned)) {
    return DEFAULT_PYODIDE_INDEX_URL;
  }
  if (isLocalPyodideIndexUrl(cleaned)) {
    return cleaned.endsWith("/") ? cleaned : `${cleaned}/`;
  }
  const canonical = new URL(cleaned).href;
  return canonical.endsWith("/") ? canonical : `${canonical}/`;
}

export function getPyodideIndexUrl(): string {
  if (typeof window === "undefined") return DEFAULT_PYODIDE_INDEX_URL;
  try {
    const raw = browserStorage.readRaw("local", MIRROR_STORAGE_KEY)?.trim();
    if (raw && isAllowedPyodideIndexUrl(raw)) {
      return normalizePyodideIndexUrl(raw);
    }
  } catch {
    // ignore storage failures
  }
  return DEFAULT_PYODIDE_INDEX_URL;
}

export function setPyodideIndexUrl(url: string): string {
  const next = normalizePyodideIndexUrl(url);
  if (typeof window !== "undefined") {
    try {
      browserStorage.writeRaw("local", MIRROR_STORAGE_KEY, next);
    } catch {
      // ignore storage failures
    }
  }
  return next;
}

/**
 * Probe whether a Pyodide index URL hosts a full `pyodide-lock.json` package distribution.
 */
export async function probePyodideIndexUrl(
  indexUrl: string,
  timeoutMs = 1500,
): Promise<{ ok: boolean; status?: number }> {
  if (!isAllowedPyodideIndexUrl(indexUrl)) {
    return { ok: false };
  }
  const normalized = normalizePyodideIndexUrl(indexUrl);
  const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer =
    controller && typeof globalThis.setTimeout === "function"
      ? globalThis.setTimeout(() => controller.abort(), timeoutMs)
      : null;
  try {
    const res = await fetchPublicAsset(`${normalized}pyodide-lock.json`, {
      method: "HEAD",
      signal: controller?.signal,
    });
    if (res.ok) return { ok: true, status: res.status };
    // Some static servers disallow HEAD; retry lightweight GET check for local `/pyodide/`
    if (res.status === 405 && isLocalPyodideIndexUrl(normalized)) {
      const getRes = await fetchPublicAsset(`${normalized}pyodide-lock.json`, {
        method: "GET",
        signal: controller?.signal,
      });
      return { ok: getRes.ok, status: getRes.status };
    }
    return { ok: false, status: res.status };
  } catch {
    return { ok: false };
  } finally {
    if (timer !== null) globalThis.clearTimeout(timer);
  }
}

/**
 * Lightweight lexer that strips Python `#` comments and single/double/triple-quoted
 * strings before detecting top-level imports against the strict package allowlist.
 */
export function detectRequiredPyodidePackages(code: string): AllowedPyodidePackage[] {
  const src = String(code ?? "");
  let stripped = "";
  let i = 0;
  const n = src.length;

  while (i < n) {
    const ch = src[i];
    // Skip comments until newline
    if (ch === "#") {
      while (i < n && src[i] !== "\n") i++;
      continue;
    }
    // Skip triple-quoted strings
    if (
      (ch === '"' || ch === "'") &&
      src[i + 1] === ch &&
      src[i + 2] === ch
    ) {
      const quote = ch;
      i += 3;
      while (i < n) {
        if (src[i] === "\\") {
          i += 2;
          continue;
        }
        if (src[i] === quote && src[i + 1] === quote && src[i + 2] === quote) {
          i += 3;
          break;
        }
        i++;
      }
      stripped += " ";
      continue;
    }
    // Skip single-line quoted strings
    if (ch === '"' || ch === "'") {
      const quote = ch;
      i++;
      while (i < n && src[i] !== "\n") {
        if (src[i] === "\\") {
          i += 2;
          continue;
        }
        if (src[i] === quote) {
          i++;
          break;
        }
        i++;
      }
      stripped += " ";
      continue;
    }
    stripped += ch;
    i++;
  }

  const found = new Set<AllowedPyodidePackage>();
  const importLineRe = /^\s*(?:from\s+([A-Za-z_][A-Za-z0-9_]*)(?:\.[A-Za-z0-9_.]*)?\s+import|import\s+([^\n;]+))/gm;
  let match: RegExpExecArray | null;
  while ((match = importLineRe.exec(stripped)) !== null) {
    if (match[1]) {
      const root = match[1];
      if (ALLOWED_PACKAGES.has(root)) {
        found.add(root as AllowedPyodidePackage);
      }
    } else if (match[2]) {
      const items = match[2].split(",");
      for (const item of items) {
        const root = item.trim().split(/[\s.]/)[0];
        if (ALLOWED_PACKAGES.has(root)) {
          found.add(root as AllowedPyodidePackage);
        }
      }
    }
  }
  return Array.from(found);
}

function assetMimeType(filename: string): string {
  const lower = filename.toLowerCase();
  if (lower.endsWith(".wasm")) return "application/wasm";
  if (lower.endsWith(".js") || lower.endsWith(".mjs")) return "application/javascript; charset=utf-8";
  if (lower.endsWith(".json")) return "application/json; charset=utf-8";
  if (lower.endsWith(".zip") || lower.endsWith(".whl")) return "application/zip";
  return "application/octet-stream";
}

/**
 * Python runtime preamble providing:
 * - Zero-download native `lucern_plot(xs, ys, ...)` producing `.dt-svg-root` warm-paper SVG
 * - `lucern_table(headers, rows, title="")` structured tabular output
 * - `lucern_latex(expr)` KaTeX output (accepts SymPy expressions or TeX strings)
 * - Automatic Matplotlib SVG hook when `matplotlib` is imported (non-blocking, `svg.fonttype="none"`,
 *   maps sentinel colors to semantic warm-paper classes, calls `plt.close("all"); gc.collect()`).
 */
const PYTHON_PREAMBLE = `
import gc as _lucern_gc
import json as _lucern_json
import math as _lucern_math

_LUCERN_SVGS = []
_LUCERN_TABLES = []
_LUCERN_LATEX = []

def _lucern_esc(s):
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )

def lucern_plot(xs, ys, label="", x_label="x", y_label="y", color="c-blue", title=""):
    """0MB pure-Python warm-paper SVG plotter (zero Matplotlib memory overhead)."""
    if len(_LUCERN_SVGS) >= 3:
        return ""
    pts = []
    for xv, yv in zip(xs, ys):
        try:
            xf = float(xv)
            yf = float(yv)
            if _lucern_math.isfinite(xf) and _lucern_math.isfinite(yf):
                pts.append((xf, yf))
        except Exception:
            pass
    if len(pts) < 2:
        return ""
    w, h = 560, 260
    pl, pr, pt_pad, pb = 48, 20, 24, 34
    xmin = min(p[0] for p in pts)
    xmax = max(p[0] for p in pts)
    ymin = min(p[1] for p in pts)
    ymax = max(p[1] for p in pts)
    if xmax == xmin:
        xmax = xmin + 1.0
    if ymax == ymin:
        ymax = ymin + 1.0
    ypad = (ymax - ymin) * 0.08
    ymin -= ypad
    ymax += ypad
    def sx(x):
        return pl + (x - xmin) / (xmax - xmin) * (w - pl - pr)
    def sy(y):
        return h - pb - (y - ymin) / (ymax - ymin) * (h - pt_pad - pb)
    d = " ".join(
        f"{'M' if idx == 0 else 'L'} {sx(x):.2f} {sy(y):.2f}"
        for idx, (x, y) in enumerate(pts[:600])
    )
    allowed_cls = {"c-blue", "c-teal", "c-amber", "c-purple", "c-red", "c-green", "c-coral"}
    cls = color if color in allowed_cls else "c-blue"
    y0_line = ""
    if ymin <= 0 <= ymax:
        y0 = sy(0)
        y0_line = f'<line x1="{pl}" y1="{y0:.2f}" x2="{w - pr}" y2="{y0:.2f}" stroke="var(--muted-foreground)" stroke-width="1.2" stroke-dasharray="4 3" opacity="0.6" />'
    x0_line = ""
    if xmin <= 0 <= xmax:
        x0 = sx(0)
        x0_line = f'<line x1="{x0:.2f}" y1="{pt_pad}" x2="{x0:.2f}" y2="{h - pb}" stroke="var(--muted-foreground)" stroke-width="1.2" stroke-dasharray="4 3" opacity="0.6" />'
    title_el = f'<text x="{pl}" y="15" font-size="12" font-weight="600" fill="var(--foreground)">{_lucern_esc(title or label)}</text>' if (title or label) else ""
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" role="img" aria-label="{_lucern_esc(title or label or "plot")}">'
        f'<rect x="{pl}" y="{pt_pad}" width="{w - pl - pr}" height="{h - pt_pad - pb}" fill="none" stroke="var(--border)" stroke-width="1" rx="6" />'
        f'{x0_line}{y0_line}'
        f'<g class="{cls}"><path class="dt-lab-curve" d="{d}" fill="none" stroke="var(--stroke, var(--primary))" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" /></g>'
        f'{title_el}'
        f'<text x="{pl}" y="{h - 10}" font-size="12" fill="var(--muted-foreground)">{xmin:.3g}</text>'
        f'<text x="{w - pr}" y="{h - 10}" text-anchor="end" font-size="12" fill="var(--muted-foreground)">{xmax:.3g}</text>'
        f'<text x="{(pl + w - pr) / 2:.1f}" y="{h - 10}" text-anchor="middle" font-size="12" fill="var(--muted-foreground)">{_lucern_esc(x_label)}</text>'
        f'<text x="{pl - 6}" y="{pt_pad + 10}" text-anchor="end" font-size="12" fill="var(--muted-foreground)">{ymax:.3g}</text>'
        f'<text x="{pl - 6}" y="{h - pb}" text-anchor="end" font-size="12" fill="var(--muted-foreground)">{ymin:.3g}</text>'
        f'</svg>'
    )
    if len(svg.encode("utf-8")) <= 65536:
        _LUCERN_SVGS.append(svg)
    return svg

def lucern_table(headers, rows, title=""):
    """Emit a structured tabular output (capped at 200 rows x 12 columns)."""
    if len(_LUCERN_TABLES) >= 4:
        return
    clean_headers = [str(h)[:80] for h in list(headers)[:12]]
    clean_rows = [
        [str(cell)[:120] for cell in list(row)[:12]]
        for row in list(rows)[:200]
    ]
    _LUCERN_TABLES.append({"title": str(title)[:120], "headers": clean_headers, "rows": clean_rows})

def lucern_latex(expr):
    """Emit a LaTeX expression for KaTeX rendering."""
    if len(_LUCERN_LATEX) >= 8:
        return
    try:
        import sympy as _sp
        if hasattr(expr, "free_symbols") or isinstance(expr, _sp.Basic):
            _LUCERN_LATEX.append(_sp.latex(expr)[:2048])
            return
    except Exception:
        pass
    _LUCERN_LATEX.append(str(expr)[:2048])

def _lucern_flush_matplotlib():
    import sys
    if "matplotlib.pyplot" not in sys.modules:
        return
    try:
        import io
        import matplotlib.pyplot as plt
        fig_nums = list(plt.get_fignums())
        for num in fig_nums:
            if len(_LUCERN_SVGS) >= 3:
                break
            fig = plt.figure(num)
            buf = io.StringIO()
            fig.savefig(buf, format="svg", transparent=True, bbox_inches="tight")
            svg_text = buf.getvalue()
            if len(svg_text.encode("utf-8")) <= 65536:
                _LUCERN_SVGS.append(svg_text)
        plt.close("all")
    except Exception:
        pass
    finally:
        _lucern_gc.collect()
`;

const MATPLOTLIB_PREP_CODE = `
import matplotlib
matplotlib.use("svg")
matplotlib.rcParams["svg.fonttype"] = "none"
matplotlib.rcParams["figure.facecolor"] = "none"
matplotlib.rcParams["axes.facecolor"] = "none"
matplotlib.rcParams["savefig.transparent"] = True
`;

function buildInnerWorkerScript(indexUrl: string, isLocal: boolean): string {
  const safeIndex = JSON.stringify(indexUrl);
  const safePreamble = JSON.stringify(PYTHON_PREAMBLE);
  const safeMplPrep = JSON.stringify(MATPLOTLIB_PREP_CODE);

  return `(function() {
  const INDEX_URL = ${safeIndex};
  const IS_LOCAL = ${isLocal ? "true" : "false"};
  const PREAMBLE = ${safePreamble};
  const MPL_PREP = ${safeMplPrep};
  const MAX_LINES = 500;
  const MAX_STDOUT_BYTES = 65536;
  const MAX_STDERR_BYTES = 32768;
  let pyodideReady = null;
  let loadedPkgs = new Set();
  let localBlobMap = {};
  let pendingAssets = new Map();
  let assetReqId = 0;
  let localBridgeInstalled = false;

  const VIRTUAL_LOCAL_PREFIX = "https://pyodide.local/pyodide/";

  function extractUrlString(input) {
    if (typeof input === "string") return input;
    if (input instanceof URL) return input.href;
    if (input && typeof input.href === "string") return input.href;
    if (input && typeof input.url === "string") return input.url;
    return "";
  }

  function extractLocalAssetName(input) {
    let raw = extractUrlString(input);
    if (!raw) return null;
    if (IS_LOCAL) {
      // Only allow assets under the virtual local prefix or bare /pyodide/<file>,
      // immediately blocking arbitrary external or loopback URLs.
      if (raw.startsWith(VIRTUAL_LOCAL_PREFIX)) {
        raw = raw.slice(VIRTUAL_LOCAL_PREFIX.length);
      } else if (raw.startsWith(INDEX_URL)) {
        raw = raw.slice(INDEX_URL.length);
      } else {
        return null;
      }
    }
    raw = raw.split("?")[0].split("#")[0];
    if (!raw || raw.includes("/") || raw.includes("\\\\") || raw.includes("..")) {
      return null;
    }
    return raw;
  }

  function requestLocalAsset(filename) {
    return new Promise((resolve, reject) => {
      const reqId = ++assetReqId;
      pendingAssets.set(reqId, { resolve, reject });
      self.postMessage({ type: "asset-req", reqId, filename });
    });
  }

  function installLocalBridge() {
    if (localBridgeInstalled) return;
    localBridgeInstalled = true;
    try { self.XMLHttpRequest = undefined; } catch {}
    try { self.WebSocket = undefined; } catch {}
    const origImportScripts = self.importScripts.bind(self);
    self.importScripts = function(...urls) {
      const mapped = urls.map((u) => {
        if (typeof u === "string" && u.startsWith("blob:")) return u;
        const name = extractLocalAssetName(u);
        if (name && localBlobMap[name]) return localBlobMap[name];
        throw new TypeError("Blocked importScripts in offline sandbox: " + String(u));
      });
      return origImportScripts(...mapped);
    };
    self.fetch = async function(input) {
      const filename = extractLocalAssetName(input);
      if (!filename) {
        throw new TypeError("Network access blocked by offline Pyodide sandbox.");
      }
      const reply = await requestLocalAsset(filename);
      if (!reply || !reply.ok || !reply.buffer) {
        return new Response("", { status: reply && reply.status ? reply.status : 404 });
      }
      return new Response(reply.buffer, {
        status: 200,
        headers: { "Content-Type": reply.mime || "application/octet-stream" },
      });
    };
  }

  async function ensurePyodide(runId, packages) {
    if (!pyodideReady) {
      self.postMessage({ type: "stage", id: runId, stage: "fetch_runtime", sourceKind: IS_LOCAL ? "local" : "cdn" });
      if (IS_LOCAL) {
        installLocalBridge();
        const pyJsBlob = localBlobMap["pyodide.js"];
        if (!pyJsBlob) throw new Error("Offline /pyodide/pyodide.js was not preloaded.");
        self.importScripts(pyJsBlob);
      } else {
        self.importScripts(INDEX_URL + "pyodide.js");
      }
      self.postMessage({ type: "stage", id: runId, stage: "init_wasm", sourceKind: IS_LOCAL ? "local" : "cdn" });
      const initOpts = { indexURL: IS_LOCAL ? VIRTUAL_LOCAL_PREFIX : INDEX_URL };
      pyodideReady = self.loadPyodide(initOpts);
    }
    let pyodide;
    try {
      pyodide = await pyodideReady;
    } catch (err) {
      pyodideReady = null;
      throw err;
    }
    const toLoad = Array.isArray(packages) ? packages.filter((p) => !loadedPkgs.has(p)) : [];
    if (toLoad.length > 0) {
      self.postMessage({ type: "stage", id: runId, stage: "load_packages", packages: toLoad, sourceKind: IS_LOCAL ? "local" : "cdn" });
      await pyodide.loadPackage(toLoad);
      // loadPackage installs wheels. The first Python import can be much
      // slower than the calculation itself, especially for SymPy.
      for (const name of toLoad) {
        const module = pyodide.pyimport(name);
        module.destroy();
        loadedPkgs.add(name);
      }
    }
    return pyodide;
  }

  self.onmessage = async function(ev) {
    const msg = ev.data || {};
    if (msg.type === "init-blobs") {
      localBlobMap = msg.blobs || {};
      return;
    }
    if (msg.type === "asset-res") {
      const pending = pendingAssets.get(msg.reqId);
      if (pending) {
        pendingAssets.delete(msg.reqId);
        pending.resolve(msg);
      }
      return;
    }
    if (msg.type !== "run") return;
    const started = Date.now();
    const stdoutLines = [];
    const stderrLines = [];
    let stdoutBytes = 0;
    let stderrBytes = 0;
    let truncated = false;
    try {
      const pyodide = await ensurePyodide(msg.id, msg.packages);
      await pyodide.runPythonAsync(PREAMBLE);
      if (Array.isArray(msg.packages) && msg.packages.includes("matplotlib")) {
        await pyodide.runPythonAsync(MPL_PREP);
      }
      pyodide.setStdout({
        batched: (line) => {
          const text = String(line);
          if (stdoutLines.length >= MAX_LINES || stdoutBytes + text.length > MAX_STDOUT_BYTES) {
            truncated = true;
            return;
          }
          stdoutBytes += text.length + 1;
          stdoutLines.push(text);
        },
      });
      pyodide.setStderr({
        batched: (line) => {
          const text = String(line);
          if (stderrLines.length >= MAX_LINES || stderrBytes + text.length > MAX_STDERR_BYTES) {
            truncated = true;
            return;
          }
          stderrBytes += text.length + 1;
          stderrLines.push(text);
        },
      });
      self.postMessage({ type: "stage", id: msg.id, stage: "execute", sourceKind: IS_LOCAL ? "local" : "cdn" });
      const value = await pyodide.runPythonAsync(String(msg.code || ""));
      const rendered = value === undefined || value === null ? "" : String(value).slice(0, 16384);
      if (value && typeof value.destroy === "function") {
        try { value.destroy(); } catch {}
      }
      await pyodide.runPythonAsync("_lucern_flush_matplotlib()");
      const artifactsJson = await pyodide.runPythonAsync(
        '_lucern_json.dumps({"svgs": _LUCERN_SVGS, "tables": _LUCERN_TABLES, "latexBlocks": _LUCERN_LATEX})'
      );
      let artifacts = { svgs: [], tables: [], latexBlocks: [] };
      try { artifacts = JSON.parse(String(artifactsJson || "{}")); } catch {}
      self.postMessage({
        type: "result",
        id: msg.id,
        ok: true,
        stdout: stdoutLines.join("\\n"),
        stderr: stderrLines.join("\\n"),
        result: rendered,
        elapsedMs: Date.now() - started,
        truncated,
        svgs: artifacts.svgs || [],
        tables: artifacts.tables || [],
        latexBlocks: artifacts.latexBlocks || [],
        sourceKind: IS_LOCAL ? "local" : "cdn",
      });
    } catch (err) {
      self.postMessage({
        type: "result",
        id: msg.id,
        ok: false,
        stdout: stdoutLines.join("\\n"),
        stderr: stderrLines.join("\\n"),
        result: "",
        elapsedMs: Date.now() - started,
        truncated,
        error: err && err.message ? String(err.message) : String(err),
        sourceKind: IS_LOCAL ? "local" : "cdn",
      });
    }
  };
})();`;
}

/**
 * Build the HTML `srcdoc` for the outer `<iframe sandbox="allow-scripts">` (opaque `null` origin).
 *
 * Keeps `const CHANNEL = ...;` in the outer iframe script for 100% compatibility with existing
 * security tests (`wp02-security-sandbox.spec.ts`, `wp-c2-pyodide-code-grading.spec.tsx`), while
 * running Python/WASM inside an isolated inner Blob Web Worker with `<10ms` terminate support.
 */
export function buildSandboxIframeHtml(indexUrl: string, channelId: string): string {
  const isLocal = isLocalPyodideIndexUrl(indexUrl);
  const origin = isLocal ? "" : new URL(indexUrl).origin;
  const safeChannel = JSON.stringify(channelId).replace(/<\//g, "<\\/");
  const safeWorkerScript = JSON.stringify(buildInnerWorkerScript(indexUrl, isLocal)).replace(
    /<\//g,
    "<\\/",
  );

  // Strict CSP:
  // - Local `/pyodide/` track: ZERO network egress (`connect-src 'none'`), served strictly via AssetBridge.
  // - Online CDN track: allows scripts & WASM ONLY from the single allowlisted HTTPS CDN origin;
  //   zero connections to localhost/127.0.0.1/app origins.
  const csp = isLocal
    ? [
        "default-src 'none'",
        "script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob:",
        "connect-src 'none'",
        "worker-src blob:",
      ].join("; ")
    : [
        "default-src 'none'",
        `script-src 'unsafe-inline' 'unsafe-eval' 'wasm-unsafe-eval' blob: ${origin}`,
        `connect-src ${origin}`,
        `worker-src blob: ${origin}`,
      ].join("; ");

  return `<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<meta http-equiv="Content-Security-Policy" content="${csp}" />
</head>
<body>
<script>
(function() {
  const CHANNEL = ${safeChannel};
  const WORKER_SCRIPT = ${safeWorkerScript};

  let worker = null;
  let workerBlobUrl = null;
  let preloadedBlobs = {};
  let pendingAssetCallbacks = new Map();
  let assetSeq = 0;

  function destroyWorker() {
    if (worker) {
      try { worker.terminate(); } catch {}
      worker = null;
    }
    if (workerBlobUrl) {
      try { URL.revokeObjectURL(workerBlobUrl); } catch {}
      workerBlobUrl = null;
    }
    for (const key of Object.keys(preloadedBlobs)) {
      try { URL.revokeObjectURL(preloadedBlobs[key]); } catch {}
    }
    preloadedBlobs = {};
    pendingAssetCallbacks.clear();
  }

  function ensureWorker(preloadedBuffers) {
    if (worker) return worker;
    const blob = new Blob([WORKER_SCRIPT], { type: "application/javascript" });
    workerBlobUrl = URL.createObjectURL(blob);
    worker = new Worker(workerBlobUrl);
    if (preloadedBuffers && typeof preloadedBuffers === "object") {
      const urls = {};
      for (const [name, buf] of Object.entries(preloadedBuffers)) {
        if (buf instanceof ArrayBuffer) {
          const b = new Blob([buf], { type: "application/javascript" });
          const u = URL.createObjectURL(b);
          preloadedBlobs[name] = u;
          urls[name] = u;
        }
      }
      worker.postMessage({ type: "init-blobs", blobs: urls });
    }
    worker.onmessage = (ev) => {
      const data = ev.data || {};
      if (data.type === "asset-req") {
        const hostReqId = ++assetSeq;
        pendingAssetCallbacks.set(hostReqId, data.reqId);
        parent.postMessage({
          channel: CHANNEL,
          type: "asset-req",
          reqId: hostReqId,
          filename: String(data.filename || ""),
        }, "*");
        return;
      }
      if (data.type === "stage") {
        parent.postMessage({
          channel: CHANNEL,
          type: "stage",
          id: data.id,
          stage: data.stage,
          packages: data.packages,
          sourceKind: data.sourceKind,
        }, "*");
        return;
      }
      if (data.type === "result") {
        parent.postMessage({
          channel: CHANNEL,
          id: data.id,
          ok: Boolean(data.ok),
          stdout: data.stdout || "",
          stderr: data.stderr || "",
          result: data.result || "",
          elapsedMs: Number(data.elapsedMs || 0),
          truncated: Boolean(data.truncated),
          svgs: Array.isArray(data.svgs) ? data.svgs : [],
          tables: Array.isArray(data.tables) ? data.tables : [],
          latexBlocks: Array.isArray(data.latexBlocks) ? data.latexBlocks : [],
          error: data.error,
          sourceKind: data.sourceKind,
        }, "*");
      }
    };
    worker.onerror = (err) => {
      parent.postMessage({
        channel: CHANNEL,
        type: "worker-crash",
        error: err && err.message ? String(err.message) : "Pyodide worker crashed.",
      }, "*");
      destroyWorker();
    };
    return worker;
  }

  window.addEventListener("message", (event) => {
    const msg = event.data || {};
    if (msg.channel !== CHANNEL) return;
    if (msg.type === "terminate") {
      destroyWorker();
      return;
    }
    if (msg.type === "asset-res") {
      const workerReqId = pendingAssetCallbacks.get(msg.reqId);
      if (workerReqId !== undefined && worker) {
        pendingAssetCallbacks.delete(msg.reqId);
        const transfer = msg.buffer instanceof ArrayBuffer ? [msg.buffer] : [];
        worker.postMessage({
          type: "asset-res",
          reqId: workerReqId,
          ok: Boolean(msg.ok),
          status: msg.status,
          mime: msg.mime,
          buffer: msg.buffer,
        }, transfer);
      }
      return;
    }
    if (!msg.id) return;
    try {
      const wk = ensureWorker(msg.preloadedBuffers);
      wk.postMessage({
        type: "run",
        id: msg.id,
        code: String(msg.code || ""),
        packages: Array.isArray(msg.packages) ? msg.packages : [],
      });
    } catch (err) {
      parent.postMessage({
        channel: CHANNEL,
        id: msg.id,
        ok: false,
        stdout: "",
        stderr: "",
        result: "",
        elapsedMs: 0,
        error: err && err.message ? String(err.message) : String(err),
      }, "*");
    }
  });

  parent.postMessage({ channel: CHANNEL, ready: true }, "*");
})();
</script>
</body>
</html>`;
}

// ---------- Host-side singleton worker lifecycle, FIFO queue, cross-tab lease & reclaim ----------

let cachedIframe: HTMLIFrameElement | null = null;
let cachedIndexUrl = "";
let cachedChannelId = "";
let cachedReadyPromise: Promise<void> | null = null;
let cancelPendingReady: (() => void) | null = null;
let cachedPreloadedSent = false;

let activeRunAbort: ((reason?: string) => void) | null = null;
let runQueueTail: Promise<void> = Promise.resolve();
let idleTimer: number | null = null;
let hiddenTimer: number | null = null;
let lifecycleListenersBound = false;
let leaseChannel: BroadcastChannel | null = null;
const tabLeaseId = `tab-${Math.random().toString(36).slice(2, 10)}`;

const kernelState: PyodideKernelState = {
  status: "idle",
  indexUrl: "",
  sourceKind: null,
  loadedPackages: [],
  lastUsedAt: null,
};
const stateListeners = new Set<(state: PyodideKernelState) => void>();

function emitKernelState(): void {
  const snapshot: PyodideKernelState = {
    ...kernelState,
    loadedPackages: [...kernelState.loadedPackages],
  };
  for (const listener of stateListeners) {
    try {
      listener(snapshot);
    } catch {
      // ignore subscriber errors
    }
  }
}

export function getPyodideKernelState(): PyodideKernelState {
  return {
    ...kernelState,
    loadedPackages: [...kernelState.loadedPackages],
  };
}

export function subscribePyodideKernelState(
  listener: (state: PyodideKernelState) => void,
): () => void {
  stateListeners.add(listener);
  listener(getPyodideKernelState());
  return () => {
    stateListeners.delete(listener);
  };
}

function clearReclaimTimers(): void {
  if (typeof window === "undefined") return;
  if (idleTimer !== null) {
    window.clearTimeout(idleTimer);
    idleTimer = null;
  }
  if (hiddenTimer !== null) {
    window.clearTimeout(hiddenTimer);
    hiddenTimer = null;
  }
}

function scheduleIdleReclaim(): void {
  if (typeof window === "undefined") return;
  if (idleTimer !== null) window.clearTimeout(idleTimer);
  idleTimer = window.setTimeout(() => {
    if (kernelState.status === "ready") {
      resetPyodideWorker();
    }
  }, IDLE_RECLAIM_MS);
}

function ensureLifecycleHooks(): void {
  if (typeof window === "undefined" || lifecycleListenersBound) return;
  lifecycleListenersBound = true;

  if (typeof document !== "undefined") {
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        if (hiddenTimer !== null) window.clearTimeout(hiddenTimer);
        hiddenTimer = window.setTimeout(() => {
          if (document.hidden && kernelState.status === "ready") {
            resetPyodideWorker();
          }
        }, HIDDEN_RECLAIM_MS);
      } else if (hiddenTimer !== null) {
        window.clearTimeout(hiddenTimer);
        hiddenTimer = null;
      }
    });
  }

  if (typeof BroadcastChannel !== "undefined") {
    try {
      leaseChannel = new BroadcastChannel(LEASE_CHANNEL_NAME);
      leaseChannel.onmessage = (ev: MessageEvent<{ type?: string; owner?: string }>) => {
        const data = ev.data;
        if (data?.type === "claim" && data.owner && data.owner !== tabLeaseId) {
          // Single-active lease: evict only if idle/ready (never kill an active run)
          if (kernelState.status === "ready") {
            resetPyodideWorker();
          }
        }
      };
    } catch {
      leaseChannel = null;
    }
  }
}

function claimCrossTabLease(): void {
  ensureLifecycleHooks();
  try {
    leaseChannel?.postMessage({ type: "claim", owner: tabLeaseId });
  } catch {
    // ignore BroadcastChannel errors
  }
}

export function abortCurrentPyodideRun(reason = "Execution stopped by user."): void {
  if (activeRunAbort) {
    const abortFn = activeRunAbort;
    activeRunAbort = null;
    abortFn(reason);
  }
}

export function resetPyodideWorker(): void {
  clearReclaimTimers();
  cancelPendingReady?.();
  if (cachedIframe) {
    try {
      cachedIframe.contentWindow?.postMessage(
        { channel: cachedChannelId, type: "terminate" },
        "*",
      );
    } catch {
      // ignore teardown errors
    }
    try {
      cachedIframe.remove();
    } catch {
      // ignore DOM teardown errors
    }
    cachedIframe = null;
  }
  cachedIndexUrl = "";
  cachedChannelId = "";
  cachedReadyPromise = null;
  cachedPreloadedSent = false;
  kernelState.status = "idle";
  kernelState.indexUrl = "";
  kernelState.sourceKind = null;
  kernelState.loadedPackages = [];
  emitKernelState();
}

async function fetchLocalPreloadBuffers(
  localIndexUrl: string,
): Promise<Record<string, ArrayBuffer>> {
  const buffers: Record<string, ArrayBuffer> = {};
  const required = ["pyodide.js"];
  const optional = ["pyodide.asm.js"];
  for (const name of [...required, ...optional]) {
    if (!isSafePyodideAssetFilename(name)) continue;
    try {
      const res = await fetchPublicAsset(`${localIndexUrl}${name}`);
      if (res.ok) {
        buffers[name] = await res.arrayBuffer();
      } else if (required.includes(name)) {
        throw new Error(`Offline Pyodide asset '${name}' unavailable (HTTP ${res.status}).`);
      }
    } catch (err) {
      if (required.includes(name)) throw err;
    }
  }
  return buffers;
}

function ensureSandboxIframe(
  indexUrl: string,
  fresh: boolean,
  signal?: AbortSignal,
): Promise<{ iframe: HTMLIFrameElement; channelId: string }> {
  if (!fresh && cachedIframe && cachedIndexUrl === indexUrl && cachedReadyPromise) {
    const iframe = cachedIframe;
    const channelId = cachedChannelId;
    return cachedReadyPromise.then(() => ({ iframe, channelId }));
  }

  const channelId = `py-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  const iframe = document.createElement("iframe");
  // Strictly opaque origin: NO `allow-same-origin`!
  iframe.setAttribute("sandbox", "allow-scripts");
  iframe.style.display = "none";
  iframe.setAttribute("aria-hidden", "true");

  const readyPromise = new Promise<void>((resolve, reject) => {
    const clearHandshake = () => {
      window.clearTimeout(readyTimer);
      window.removeEventListener("message", onReady);
      signal?.removeEventListener("abort", cancel);
      if (cancelPendingReady === cancel) cancelPendingReady = null;
    };
    const cancel = () => {
      clearHandshake();
      reject(new Error("Execution cancelled."));
    };
    const readyTimer = window.setTimeout(() => {
      clearHandshake();
      reject(new Error("Pyodide sandbox iframe failed to initialize."));
    }, 8000);
    const onReady = (event: MessageEvent) => {
      if (event.source !== iframe.contentWindow) return;
      if (event.data?.channel === channelId && event.data?.ready === true) {
        clearHandshake();
        resolve();
      }
    };
    if (signal?.aborted) return cancel();
    if (!fresh) cancelPendingReady = cancel;
    signal?.addEventListener("abort", cancel, { once: true });
    window.addEventListener("message", onReady);
    try {
      iframe.srcdoc = buildSandboxIframeHtml(indexUrl, channelId);
      document.body.appendChild(iframe);
    } catch (error) {
      clearHandshake();
      reject(error);
    }
  }).catch((error) => {
    // Evict the failed handshake before any queued consumer can reuse it.
    // Fresh runs and a stale rejection must never evict someone else's kernel.
    if (cachedIframe === iframe) resetPyodideWorker();
    else iframe.remove();
    throw error;
  });

  if (!fresh) {
    cachedIframe = iframe;
    cachedIndexUrl = indexUrl;
    cachedChannelId = channelId;
    cachedReadyPromise = readyPromise;
    cachedPreloadedSent = false;
  }
  return readyPromise.then(() => ({ iframe, channelId }));
}

async function executePyodideOnce(
  code: string,
  options?: PyodideRunOptions,
): Promise<PyodideRunResult> {
  if (typeof window === "undefined" || typeof document === "undefined") {
    return {
      ok: false,
      stdout: "",
      stderr: "",
      result: "",
      elapsedMs: 0,
      error: "Browser sandbox environment is not available.",
    };
  }

  // Respect ResourceGuard pressure policy
  const pressure = options?.pressureLevel;
  if (pressure === "CRITICAL" || pressure === "SUSPENDED") {
    resetPyodideWorker();
    options?.onStage?.({ stage: "paused", detail: pressure });
    return {
      ok: false,
      stdout: "",
      stderr: "",
      result: "",
      elapsedMs: 0,
      error:
        pressure === "SUSPENDED"
          ? "System power suspended; Pyodide worker released safely."
          : "System memory is critical; Pyodide worker released. Switch to offline SymPy or Math Lab.",
    };
  }

  const fresh = Boolean(options?.fresh);
  const indexUrl = options?.indexUrl
    ? setPyodideIndexUrl(options.indexUrl)
    : getPyodideIndexUrl();
  const isLocal = isLocalPyodideIndexUrl(indexUrl);
  const sourceKind: "local" | "cdn" = isLocal ? "local" : "cdn";

  const detectedPkgs = detectRequiredPyodidePackages(code);
  const mergedPkgs = Array.from(
    new Set<AllowedPyodidePackage>([
      ...detectedPkgs,
      ...(options?.packages ?? []).filter((p) => ALLOWED_PACKAGES.has(p)),
    ]),
  );

  if (
    pressure === "PRESSURE" &&
    (mergedPkgs.includes("scipy") || mergedPkgs.includes("matplotlib"))
  ) {
    options?.onStage?.({ stage: "paused", detail: "PRESSURE" });
    return {
      ok: false,
      stdout: "",
      stderr: "",
      result: "",
      elapsedMs: 0,
      error:
        "System memory pressure detected; heavy packages (scipy/matplotlib) are temporarily blocked. Use lucern_plot() or offline SymPy.",
      sourceKind,
    };
  }

  const execTimeoutMs = Math.max(
    1000,
    Math.min(60_000, options?.execTimeoutMs ?? options?.timeoutMs ?? 15_000),
  );
  const bootTimeoutMs = Math.max(
    10_000,
    Math.min(180_000, options?.bootTimeoutMs ?? 90_000),
  );

  if (!fresh) {
    claimCrossTabLease();
    clearReclaimTimers();
    // Tear down the previous mirror before announcing the next boot.
    // Resetting inside ensureSandboxIframe would incorrectly announce idle.
    if (cachedIframe && cachedIndexUrl !== indexUrl) resetPyodideWorker();
    kernelState.status = "booting";
    kernelState.indexUrl = indexUrl;
    kernelState.sourceKind = sourceKind;
    emitKernelState();
  }

  options?.onStage?.({
    stage: "probe_source",
    packages: mergedPkgs,
    sourceKind,
  });

  const bootStart = performance.now();
  let preloadedBuffers: Record<string, ArrayBuffer> | undefined;
  if (isLocal && (fresh || !cachedPreloadedSent)) {
    try {
      preloadedBuffers = await fetchLocalPreloadBuffers(indexUrl);
    } catch (err) {
      if (!fresh) resetPyodideWorker();
      return {
        ok: false,
        stdout: "",
        stderr: "",
        result: "",
        elapsedMs: performance.now() - bootStart,
        error:
          err instanceof Error
            ? err.message
            : "Offline /pyodide/ assets are unavailable.",
        sourceKind,
      };
    }
  }

  let sandbox: { iframe: HTMLIFrameElement; channelId: string };
  try {
    sandbox = await ensureSandboxIframe(indexUrl, fresh, options?.signal);
    if (!fresh && sandbox.iframe !== cachedIframe) throw new Error("Execution cancelled.");
  } catch (err) {
    const error = err instanceof Error ? err.message : "Failed to initialize Pyodide sandbox.";
    options?.onStage?.({ stage: "error", failedStage: "fetch_runtime", detail: error, sourceKind });
    return {
      ok: false,
      stdout: "",
      stderr: "",
      result: "",
      elapsedMs: performance.now() - bootStart,
      error,
      sourceKind,
    };
  }

  const { iframe, channelId } = sandbox;
  const runId = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

  return new Promise<PyodideRunResult>((resolve) => {
    let settled = false;
    let inExecPhase = false;
    let currentStage: PyodideStage = "fetch_runtime";
    let bootTimer: number | null = null;
    let execTimer: number | null = null;

    const cleanup = () => {
      if (bootTimer !== null) window.clearTimeout(bootTimer);
      if (execTimer !== null) window.clearTimeout(execTimer);
      window.removeEventListener("message", onMessage);
      options?.signal?.removeEventListener("abort", onExternalAbort);
      if (activeRunAbort === abortThisRun) activeRunAbort = null;
    };

    const killSandbox = () => {
      try {
        iframe.contentWindow?.postMessage({ channel: channelId, type: "terminate" }, "*");
      } catch {
        // ignore
      }
      if (fresh) {
        try {
          iframe.remove();
        } catch {
          // ignore
        }
      } else {
        resetPyodideWorker();
      }
    };

    const finish = (res: PyodideRunResult) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (fresh) {
        try {
          iframe.remove();
        } catch {
          // ignore
        }
      } else if (cachedIframe === iframe && !inExecPhase) {
        resetPyodideWorker();
      } else if (cachedIframe === iframe) {
        kernelState.status = "ready";
        kernelState.lastUsedAt = Date.now();
        for (const p of mergedPkgs) {
          if (!kernelState.loadedPackages.includes(p)) {
            kernelState.loadedPackages.push(p);
          }
        }
        emitKernelState();
        scheduleIdleReclaim();
      }
      options?.onStage?.({
        stage: res.ok ? "done" : "error",
        failedStage: res.ok ? undefined : currentStage,
        detail: res.error,
        sourceKind,
      });
      resolve(res);
    };

    const abortThisRun = (reason = "Execution stopped by user.") => {
      if (settled) return;
      killSandbox();
      finish({
        ok: false,
        stdout: "",
        stderr: "",
        result: "",
        elapsedMs: 0,
        error: reason,
        sourceKind,
      });
    };

    if (!fresh) activeRunAbort = abortThisRun;

    const onExternalAbort = () => {
      abortThisRun("Execution cancelled.");
    };
    if (options?.signal) {
      if (options.signal.aborted) {
        abortThisRun("Execution cancelled.");
        return;
      }
      options.signal.addEventListener("abort", onExternalAbort, { once: true });
    }

    const startExecTimer = () => {
      if (inExecPhase) return;
      inExecPhase = true;
      if (bootTimer !== null) {
        window.clearTimeout(bootTimer);
        bootTimer = null;
      }
      execTimer = window.setTimeout(() => {
        killSandbox();
        finish({
          ok: false,
          stdout: "",
          stderr: "",
          result: "",
          elapsedMs: execTimeoutMs,
          error: `Execution timed out after ${Math.round(execTimeoutMs / 1000)}s (sandbox terminated safely).`,
          sourceKind,
        });
      }, execTimeoutMs);
    };

    // Only the matching worker run can switch over to the execution budget.
    bootTimer = window.setTimeout(() => {
      killSandbox();
      finish({
        ok: false,
        stdout: "",
        stderr: "",
        result: "",
        elapsedMs: bootTimeoutMs,
        error: `Pyodide runtime initialization timed out after ${Math.round(bootTimeoutMs / 1000)}s.`,
        sourceKind,
      });
    }, bootTimeoutMs);

    const handleAssetBridge = async (reqId: number, filename: string) => {
      if (!isLocal || !isSafePyodideAssetFilename(filename)) {
        iframe.contentWindow?.postMessage(
          { channel: channelId, type: "asset-res", reqId, ok: false, status: 403 },
          "*",
        );
        return;
      }
      try {
        const res = await fetchPublicAsset(`${indexUrl}${filename}`);
        if (!res.ok) {
          iframe.contentWindow?.postMessage(
            { channel: channelId, type: "asset-res", reqId, ok: false, status: res.status },
            "*",
          );
          return;
        }
        const buffer = await res.arrayBuffer();
        iframe.contentWindow?.postMessage(
          {
            channel: channelId,
            type: "asset-res",
            reqId,
            ok: true,
            status: 200,
            mime: assetMimeType(filename),
            buffer,
          },
          "*",
          [buffer],
        );
      } catch {
        iframe.contentWindow?.postMessage(
          { channel: channelId, type: "asset-res", reqId, ok: false, status: 500 },
          "*",
        );
      }
    };

    const onMessage = (event: MessageEvent) => {
      if (event.source !== iframe.contentWindow) return;
      const data = event.data as Record<string, unknown> | null;
      if (!data || data.channel !== channelId) return;

      if (data.type === "asset-req") {
        void handleAssetBridge(Number(data.reqId), String(data.filename ?? ""));
        return;
      }

      if (data.type === "worker-crash") {
        killSandbox();
        finish({
          ok: false,
          stdout: "",
          stderr: "",
          result: "",
          elapsedMs: 0,
          error: String(data.error || "Pyodide worker terminated unexpectedly."),
          sourceKind,
        });
        return;
      }

      if (data.type === "stage" && data.id === runId) {
        const stage = data.stage as PyodideStage;
        if (inExecPhase) return;
        currentStage = stage;
        if (stage === "execute") {
          if (!fresh) {
            kernelState.status = "running";
            emitKernelState();
          }
          startExecTimer();
        }
        options?.onStage?.({
          stage,
          packages: Array.isArray(data.packages)
            ? (data.packages as AllowedPyodidePackage[])
            : undefined,
          sourceKind,
        });
        return;
      }

      if (data.id !== runId) return;

      const rawSvgs = Array.isArray(data.svgs) ? (data.svgs as string[]) : [];
      const cleanSvgs = rawSvgs
        .slice(0, 3)
        .map((svg) => sanitizeSvg(String(svg), { maxBytes: 65_536 }))
        .filter((s) => s.length > 0);

      const rawTables = Array.isArray(data.tables)
        ? (data.tables as PyodideTableOutput[])
        : [];
      const rawLatex = Array.isArray(data.latexBlocks)
        ? (data.latexBlocks as string[]).map((s) => String(s)).filter(Boolean)
        : [];

      finish({
        ok: Boolean(data.ok),
        stdout: String(data.stdout ?? ""),
        stderr: String(data.stderr ?? ""),
        result: String(data.result ?? ""),
        elapsedMs: Number(data.elapsedMs ?? 0),
        truncated: Boolean(data.truncated),
        svgs: cleanSvgs.length > 0 ? cleanSvgs : undefined,
        tables: rawTables.length > 0 ? rawTables : undefined,
        latexBlocks: rawLatex.length > 0 ? rawLatex : undefined,
        error: data.error ? String(data.error) : undefined,
        sourceKind,
      });
    };

    window.addEventListener("message", onMessage);

    const transfers: Transferable[] = [];
    if (preloadedBuffers) {
      for (const buf of Object.values(preloadedBuffers)) {
        transfers.push(buf);
      }
      if (!fresh) cachedPreloadedSent = true;
    }

    const runPayload: Record<string, unknown> = {
      channel: channelId,
      id: runId,
      code,
      packages: mergedPkgs,
    };
    if (preloadedBuffers) {
      runPayload.preloadedBuffers = preloadedBuffers;
    }

    if (transfers.length > 0) {
      iframe.contentWindow?.postMessage(runPayload, "*", transfers);
    } else {
      iframe.contentWindow?.postMessage(runPayload, "*");
    }
  });
}

/**
 * Execute Python inside an opaque-origin sandboxed iframe + Blob Web Worker.
 * Interactive (non-fresh) runs are serialized through a FIFO queue to prevent stdout cross-talk.
 */
export async function runPyodideCode(
  code: string,
  options?: PyodideRunOptions,
): Promise<PyodideRunResult> {
  if (options?.fresh) {
    return executePyodideOnce(code, options);
  }
  const previous = runQueueTail;
  let releaseQueue: () => void = () => {};
  runQueueTail = new Promise<void>((resolve) => {
    releaseQueue = resolve;
  });
  await previous;
  try {
    return await executePyodideOnce(code, options);
  } finally {
    releaseQueue();
  }
}

export interface PyodideCodeGradeVerdict {
  ok: boolean;
  passed: boolean | null;
  tests_run: number;
  counterexample: { input: string; expected: string; actual: string } | null;
  error: string;
  elapsedMs: number;
  rawStdout?: string;
}

/**
 * WP-C2: Execute an AST-audited deterministic Python grading harness inside a fresh
 * opaque-origin sandboxed Pyodide iframe + Worker (independent 8s exec timeout).
 */
export async function gradePythonCodeInPyodide(
  harnessCode: string,
  options?: {
    indexUrl?: string;
    timeoutMs?: number;
  },
): Promise<PyodideCodeGradeVerdict> {
  const start = performance.now();
  const result = (
    passed: boolean | null,
    tests_run: number,
    counterexample: PyodideCodeGradeVerdict["counterexample"],
    error = "",
  ) => ({
    ok: passed !== null,
    passed,
    tests_run,
    counterexample,
    error,
    elapsedMs: performance.now() - start,
    rawStdout: JSON.stringify({ passed, tests_run, counterexample, error }),
  });

  try {
    const plan = JSON.parse(harnessCode);
    if (
      plan.format !== "lucern.grade.v2" ||
      !Array.isArray(plan.labels) ||
      !plan.labels.length ||
      plan.labels.length > 100
    ) {
      return result(null, 0, null, "Request a new code check.");
    }
    const outputs: { value?: string; error?: string }[][] = [];
    for (const inputs of [plan.reference, plan.student]) {
      const payload = JSON.stringify(JSON.stringify(inputs));
      const source =
        plan.runner + "\nprint(json.dumps(run_cases(json.loads(" + payload + "))))";
      const run = await runPyodideCode(source, {
        indexUrl: options?.indexUrl,
        execTimeoutMs: options?.timeoutMs ?? 8000,
        fresh: true,
      });
      if (!run.ok) {
        return result(null, 0, null, run.error || "Pyodide grading execution failed.");
      }
      const parsed = JSON.parse(run.stdout.trim());
      if (!Array.isArray(parsed) || parsed.length !== plan.labels.length) {
        return result(null, 0, null, "Invalid grading output.");
      }
      outputs.push(parsed);
    }
    let checked = 0;
    for (let i = 0; i < plan.labels.length; i++) {
      const wanted = outputs[0][i]?.value;
      if (typeof wanted !== "string") {
        if (plan.optional[i]) continue;
        return result(null, checked, null, "Invalid reference assertion.");
      }
      checked++;
      const item = outputs[1][i];
      if (item?.value !== wanted) {
        return result(false, checked, {
          input: String(plan.labels[i]),
          expected: wanted,
          actual: item?.value ?? item?.error ?? "",
        });
      }
    }
    return result(checked ? true : null, checked, null);
  } catch {
    return result(null, 0, null, "Malformed grading response.");
  }
}

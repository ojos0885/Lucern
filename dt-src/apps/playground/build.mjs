#!/usr/bin/env node
/**
 * Zero-install static build & verification script for Lucern Playground.
 * Usage:
 *   node dt-src/apps/playground/build.mjs --out <dir> [--bundle-dir <dir>]
 */

import { spawnSync } from "node:child_process";
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  rmSync,
  statSync,
} from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const PLAYGROUND_DIR = __dirname;
const REPO_ROOT = path.resolve(PLAYGROUND_DIR, "..", "..", "..");
const DEFAULT_OUT_DIR = path.join(PLAYGROUND_DIR, "dist");
const DEFAULT_KATEX_DIST = path.join(REPO_ROOT, "dt-src", "web", "node_modules", "katex", "dist");
const EXPORTER_SCRIPT = path.join(REPO_ROOT, "dt-src", "scripts", "export_playground_bundle.py");

const MAX_INITIAL_SHELL_GZIP_BYTES = 180 * 1024;
const FORBIDDEN_CDN_RE = /(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|fonts\.googleapis\.com|fonts\.gstatic\.com)/i;
const FORBIDDEN_EXT_ASSET_RE = /<(?:script|link)\b[^>]*(?:src|href)\s*=\s*["']https?:\/\//i;
const FORBIDDEN_CSS_IMPORT_RE = /@import\s+(?:url\()?["']?https?:\/\//i;

function parseArgs(argv) {
  let outDir = DEFAULT_OUT_DIR;
  let bundleDir = null;
  let katexDist = DEFAULT_KATEX_DIST;

  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    if (arg === "--out" && i + 1 < argv.length) {
      outDir = path.resolve(argv[++i]);
    } else if (arg === "--bundle-dir" && i + 1 < argv.length) {
      bundleDir = path.resolve(argv[++i]);
    } else if (arg === "--katex-dist" && i + 1 < argv.length) {
      katexDist = path.resolve(argv[++i]);
    } else if (arg === "--help" || arg === "-h") {
      console.log("Usage: node build.mjs [--out <dir>] [--bundle-dir <dir>] [--katex-dist <dir>]");
      process.exit(0);
    } else {
      throw new Error(`Unknown argument: ${arg}`);
    }
  }
  return { outDir, bundleDir, katexDist };
}

function copyDirRecursive(srcDir, dstDir) {
  mkdirSync(dstDir, { recursive: true });
  for (const entry of readdirSync(srcDir)) {
    const srcPath = path.join(srcDir, entry);
    const dstPath = path.join(dstDir, entry);
    const st = statSync(srcPath);
    if (st.isDirectory()) {
      copyDirRecursive(srcPath, dstPath);
    } else if (st.isFile()) {
      copyFileSync(srcPath, dstPath);
    }
  }
}

function resolvePythonBin() {
  const winVenv = path.join(REPO_ROOT, "dt-src", ".venv", "Scripts", "python.exe");
  if (existsSync(winVenv)) return winVenv;
  const nixVenv = path.join(REPO_ROOT, "dt-src", ".venv", "bin", "python");
  if (existsSync(nixVenv)) return nixVenv;
  return process.platform === "win32" ? "python" : "python3";
}

function main() {
  const { outDir, bundleDir, katexDist } = parseArgs(process.argv.slice(2));

  if (!existsSync(katexDist)) {
    throw new Error(`Offline KaTeX dist directory not found: ${katexDist}`);
  }

  // Clean and recreate output directory cleanly
  rmSync(outDir, { recursive: true, force: true });
  mkdirSync(outDir, { recursive: true });

  // 1. Copy static shell files
  const shellFiles = ["index.html", "styles.css", "app.mjs", "grader.mjs"];
  for (const fname of shellFiles) {
    copyFileSync(path.join(PLAYGROUND_DIR, fname), path.join(outDir, fname));
  }

  // 2. Bundle offline KaTeX CSS, JS, auto-render, and woff2 fonts
  const katexOutDir = path.join(outDir, "vendor", "katex");
  const katexContribOut = path.join(katexOutDir, "contrib");
  const katexFontsOut = path.join(katexOutDir, "fonts");
  mkdirSync(katexContribOut, { recursive: true });
  mkdirSync(katexFontsOut, { recursive: true });

  copyFileSync(path.join(katexDist, "katex.min.css"), path.join(katexOutDir, "katex.min.css"));
  copyFileSync(path.join(katexDist, "katex.min.js"), path.join(katexOutDir, "katex.min.js"));
  copyFileSync(
    path.join(katexDist, "contrib", "auto-render.min.js"),
    path.join(katexContribOut, "auto-render.min.js"),
  );

  const fontFiles = readdirSync(path.join(katexDist, "fonts")).filter((f) => f.endsWith(".woff2"));
  if (fontFiles.length === 0) {
    throw new Error("No KaTeX .woff2 font files found in offline KaTeX dist");
  }
  for (const font of fontFiles) {
    copyFileSync(path.join(katexDist, "fonts", font), path.join(katexFontsOut, font));
  }

  // 3. Copy or export Playground JSON bundle
  const targetBundleDir = path.join(outDir, "bundle");
  if (bundleDir) {
    if (path.resolve(bundleDir) !== path.resolve(targetBundleDir)) {
      copyDirRecursive(bundleDir, targetBundleDir);
    }
  } else {
    const pyBin = resolvePythonBin();
    const res = spawnSync(pyBin, [EXPORTER_SCRIPT, "--out", targetBundleDir], {
      cwd: REPO_ROOT,
      encoding: "utf-8",
    });
    if (res.status !== 0) {
      throw new Error(`Exporter failed (exit ${res.status}): ${res.stderr || res.stdout}`);
    }
  }

  // 4. Hard verification assertions on built output
  const indexJsonPath = path.join(targetBundleDir, "index.json");
  if (!existsSync(indexJsonPath)) {
    throw new Error(`Missing bundle index.json at ${indexJsonPath}`);
  }
  const indexData = JSON.parse(readFileSync(indexJsonPath, "utf-8"));
  if (!Array.isArray(indexData.units) || indexData.units.length !== 14) {
    throw new Error(`Expected 14 units in index.json, found ${indexData.units?.length}`);
  }
  for (const unit of indexData.units) {
    const shardPath = path.join(targetBundleDir, unit.shard_path);
    if (!existsSync(shardPath)) {
      throw new Error(`Missing shard referenced by index.json: ${shardPath}`);
    }
  }

  let initialShellGzipBytes = 0;
  for (const fname of shellFiles) {
    const raw = readFileSync(path.join(outDir, fname), "utf-8");
    if (FORBIDDEN_CDN_RE.test(raw)) {
      throw new Error(`Forbidden external CDN URL detected in ${fname}`);
    }
    if (FORBIDDEN_EXT_ASSET_RE.test(raw) || FORBIDDEN_CSS_IMPORT_RE.test(raw)) {
      throw new Error(`Forbidden external script/link/@import detected in ${fname}`);
    }
    if (/allow-same-origin/i.test(raw)) {
      throw new Error(`Forbidden allow-same-origin detected in ${fname}`);
    }
    initialShellGzipBytes += gzipSync(Buffer.from(raw, "utf-8"), { level: 9 }).length;
  }

  const indexRaw = readFileSync(indexJsonPath, "utf-8");
  initialShellGzipBytes += gzipSync(Buffer.from(indexRaw, "utf-8"), { level: 9 }).length;

  const htmlRaw = readFileSync(path.join(outDir, "index.html"), "utf-8");
  if (!/sandbox="allow-scripts"/i.test(htmlRaw) || !/referrerpolicy="no-referrer"/i.test(htmlRaw)) {
    throw new Error("index.html iframe must enforce sandbox=\"allow-scripts\" referrerpolicy=\"no-referrer\"");
  }

  if (initialShellGzipBytes >= MAX_INITIAL_SHELL_GZIP_BYTES) {
    throw new Error(
      `Initial shell gzip size ${initialShellGzipBytes} B exceeds budget ${MAX_INITIAL_SHELL_GZIP_BYTES} B (< 180 KB)`,
    );
  }

  const summary = {
    ok: true,
    out_dir: outDir,
    unit_count: indexData.units.length,
    katex_fonts_count: fontFiles.length,
    initial_shell_gzip_bytes: initialShellGzipBytes,
    initial_shell_gzip_kb: Number((initialShellGzipBytes / 1024).toFixed(2)),
    budget_kb: 180,
  };
  console.log(JSON.stringify(summary));
}

main();

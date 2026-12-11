#!/usr/bin/env node
/**
 * Programmatic Vite IIFE builder for zero-dependency Lucern 2D & 3D kit runtimes.
 * Emits ONLY:
 *   dt-src/deeptutor/learning/atlas/kit_v2/runtime/euclid2d.bundle.js
 *   dt-src/deeptutor/learning/atlas/kit_v2/runtime/analytic2d.bundle.js
 *   dt-src/deeptutor/learning/atlas/kit_v2/runtime/spatial3d.bundle.js
 *
 * Enforces:
 * - publicDir: false + clean non-bundle files in kit_v2/runtime/
 * - raw <= 40 KiB per engine so geom_html_host stays < 65,536 B
 * - gzip <= 17.5 KiB (euclid2d/analytic2d), <= 19.0 KiB (spatial3d), <= 54 KiB combined
 * - 0 eval, 0 new Function, 0 https?://, 0 raw $, 0 feTurbulence, 0 three, 0 <select
 */

import { mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoDtSrc = path.resolve(__dirname, "..");
const webRoot = path.join(repoDtSrc, "web");
const runtimeOutDir = path.join(repoDtSrc, "deeptutor", "learning", "atlas", "kit_v2", "runtime");

const viteEntryUrl = pathToFileURL(
  path.join(webRoot, "node_modules", "vite", "dist", "node", "index.js"),
).href;
const { build, minifySync } = await import(viteEntryUrl);

// Reserve '$' and all 2-char '$*' identifiers so Oxc mangler never emits raw '$'
const RESERVED_MANGLE = ["$"];
for (const ch of "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_$0123456789") {
  RESERVED_MANGLE.push(`$${ch}`);
}

const TARGETS = [
  {
    key: "euclid2d",
    entry: path.join(webRoot, "kit-runtime", "euclid2d.ts"),
    globalName: "LucernEuclid2D",
    maxGzipBytes: 17.5 * 1024,
    maxRawBytes: 40 * 1024,
  },
  {
    key: "analytic2d",
    entry: path.join(webRoot, "kit-runtime", "analytic2d.ts"),
    globalName: "LucernAnalytic2D",
    maxGzipBytes: 17.5 * 1024,
    maxRawBytes: 40 * 1024,
  },
  {
    key: "spatial3d",
    entry: path.join(webRoot, "kit-runtime", "spatial3d.ts"),
    globalName: "LucernSpatial3D",
    maxGzipBytes: 19.0 * 1024,
    maxRawBytes: 40 * 1024,
  },
];

const FORBIDDEN_CHECKS = [
  { name: "raw '$'", re: /\$/ },
  { name: "external http(s)://", re: /https?:\/\//i },
  { name: "eval", re: /\beval\b/ },
  { name: "new Function", re: /\bnew\s+Function\b/ },
  { name: "feTurbulence", re: /feTurbulence/i },
  { name: "three", re: /\bthree\b/i },
  { name: "<select", re: /<select\b/i },
];

mkdirSync(runtimeOutDir, { recursive: true });
const allowedOut = new Set(TARGETS.map((t) => `${t.key}.bundle.js`));
for (const entry of readdirSync(runtimeOutDir)) {
  if (!allowedOut.has(entry)) {
    rmSync(path.join(runtimeOutDir, entry), { recursive: true, force: true });
  }
}

let combinedGz = 0;
let hasFailure = false;

for (const target of TARGETS) {
  const outFileName = `${target.key}.bundle.js`;
  await build({
    configFile: false,
    root: webRoot,
    publicDir: false,
    logLevel: "warn",
    build: {
      outDir: runtimeOutDir,
      emptyOutDir: false,
      sourcemap: false,
      minify: false,
      target: "es2020",
      lib: {
        entry: target.entry,
        name: target.globalName,
        formats: ["iife"],
        fileName: () => outFileName,
      },
      rollupOptions: {
        output: {
          exports: "default",
        },
      },
    },
  });

  const outPath = path.join(runtimeOutDir, outFileName);
  const unmin = readFileSync(outPath, "utf8");
  const minRes = minifySync(outFileName, unmin, {
    compress: true,
    mangle: { reserved: RESERVED_MANGLE },
  });
  const code = minRes.code;
  writeFileSync(outPath, code, "utf8");

  const rawBytes = Buffer.byteLength(code, "utf8");
  const gzBytes = gzipSync(Buffer.from(code, "utf8"), { level: 9 }).length;
  combinedGz += gzBytes;

  console.log(
    `[kit-runtime] ${outFileName}: raw=${rawBytes} B (${(rawBytes / 1024).toFixed(2)} KiB) / limit=${target.maxRawBytes} B, ` +
      `gzip=${gzBytes} B (${(gzBytes / 1024).toFixed(2)} KiB) / limit=${target.maxGzipBytes} B`,
  );

  if (rawBytes > target.maxRawBytes) {
    console.error(`ERROR: ${outFileName} raw ${rawBytes} B exceeds ${target.maxRawBytes} B`);
    hasFailure = true;
  }
  if (gzBytes > target.maxGzipBytes) {
    console.error(`ERROR: ${outFileName} gzip ${gzBytes} B exceeds ${target.maxGzipBytes} B`);
    hasFailure = true;
  }

  for (const chk of FORBIDDEN_CHECKS) {
    const m = chk.re.exec(code);
    if (m) {
      const idx = m.index;
      const snippet = code.slice(Math.max(0, idx - 30), Math.min(code.length, idx + 40));
      console.error(`ERROR: ${outFileName} matched forbidden ${chk.name} near: ${JSON.stringify(snippet)}`);
      hasFailure = true;
    }
  }
}

const COMBINED_LIMIT = 54 * 1024;
console.log(
  `[kit-runtime] combined gzip=${combinedGz} B (${(combinedGz / 1024).toFixed(2)} KiB) / limit=${COMBINED_LIMIT} B`,
);
if (combinedGz > COMBINED_LIMIT) {
  console.error(`ERROR: combined gzip ${combinedGz} B exceeds ${COMBINED_LIMIT} B`);
  hasFailure = true;
}

if (hasFailure) {
  process.exit(1);
}

import { cpSync, existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const webRoot = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
const katexDist = path.join(webRoot, "node_modules", "katex", "dist");
const targetDir = path.join(webRoot, "public", "katex");

/**
 * Copy minimal self-hosted KaTeX runtime assets into `public/katex` so
 * TARN Pocket serves offline vector math formulas over LAN without CDNs.
 */
export function copyKatexAssets() {
  if (!existsSync(katexDist)) {
    throw new Error(
      `Missing KaTeX assets at ${katexDist}. Run npm install first.`,
    );
  }
  rmSync(targetDir, { recursive: true, force: true });
  mkdirSync(path.join(targetDir, "fonts"), { recursive: true });
  for (const rel of ["katex.min.js", "katex.min.css"]) {
    cpSync(path.join(katexDist, rel), path.join(targetDir, rel));
  }
  cpSync(
    path.join(katexDist, "contrib", "auto-render.min.js"),
    path.join(targetDir, "auto-render.min.js"),
  );
  const mhchemPath = path.join(katexDist, "contrib", "mhchem.min.js");
  if (existsSync(mhchemPath)) {
    cpSync(mhchemPath, path.join(targetDir, "mhchem.min.js"));
  }
  cpSync(path.join(katexDist, "fonts"), path.join(targetDir, "fonts"), {
    recursive: true,
    filter: (src) => src.endsWith("fonts") || src.endsWith(".woff2"),
  });

  // Sandboxed srcdoc has an opaque origin. It receives a self-contained head
  // from the host rather than making cross-origin requests to a local server.
  const stylesheet = readFileSync(path.join(katexDist, "katex.min.css"), "utf8")
    .replace(/src:url\((fonts\/[\w-]+\.woff2)\)[^;}]+/g, (_, font) => {
      const bytes = readFileSync(path.join(katexDist, font)).toString("base64");
      return 'src:url(data:font/woff2;base64,' + bytes + ') format("woff2")';
    });
  const scriptFiles = ["katex.min.js", "contrib/auto-render.min.js"];
  if (existsSync(mhchemPath)) {
    scriptFiles.splice(1, 0, "contrib/mhchem.min.js");
  }
  const scripts = scriptFiles.map(file => {
    const js = readFileSync(path.join(katexDist, file), "utf8").replace(/<\/script/gi, "<\\/script");
    return "<script>" + js + "</script>";
  });
  writeFileSync(path.join(targetDir, "iframe-head.html"), ["<style data-dt-katex>" + stylesheet + "</style>", ...scripts].join("\n"));
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  copyKatexAssets();
}

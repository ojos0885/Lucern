import { cpSync, existsSync, mkdirSync, rmSync } from "node:fs";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const webRoot = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "..",
);
const sourceFontsDir = path.join(webRoot, "node_modules", "mathlive", "fonts");
const targetFontsDir = path.join(webRoot, "public", "mathlive", "fonts");

/**
 * Copy MathLive's self-hosted KaTeX/MathLive font files into `public/mathlive/fonts`
 * so the WYSIWYG visual formula editor renders 100% offline in the desktop app
 * without touching external CDNs.
 */
export function copyMathliveAssets() {
  if (!existsSync(sourceFontsDir)) {
    throw new Error(
      `Missing MathLive fonts at ${sourceFontsDir}. Run npm install first.`,
    );
  }
  rmSync(targetFontsDir, { recursive: true, force: true });
  mkdirSync(targetFontsDir, { recursive: true });
  cpSync(sourceFontsDir, targetFontsDir, { recursive: true });
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? "").href) {
  copyMathliveAssets();
}

import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import yaml from "js-yaml";
import { ratchetAgainstGit } from "./ui-ratchet.mjs";
import { auditStyles } from "./ui-style-audit.mjs";
import { DESKTOP_PALETTES } from "../../apps/desktop/src/theme-palettes.mjs";
import postcss from "postcss";

const web = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const source = fs.readFileSync(path.join(web, "../DESIGN.md"), "utf8");
const front = source.match(/^---\r?\n([\s\S]*?)\r?\n---/);
if (!front) throw new Error("DESIGN.md needs YAML front matter");
const doc = yaml.load(front[1]);
const errors = [];
const check = (condition, message) => { if (!condition) errors.push(message); };
const supportedKeys = new Set([
  "version", "name", "description", "colors", "typography", "rounded",
  "spacing", "components", "readingLayout", "themes", "colorAliases", "motion",
]);
for (const key of Object.keys(doc)) check(supportedKeys.has(key), `Unknown DESIGN.md field: ${key}`);
for (const key of supportedKeys) check(Object.hasOwn(doc, key), `Missing DESIGN.md field: ${key}`);

function reference(value) {
  if (typeof value !== "string") return;
  for (const match of value.matchAll(/\{([\w.-]+)\}/g)) {
    const result = match[1].split(".").reduce((node, key) => node?.[key], doc);
    check(result !== undefined, `Unresolved reference: ${match[0]}`);
  }
}
function walk(node) {
  if (node && typeof node === "object") Object.values(node).forEach(walk);
  else reference(node);
}
walk(doc.components);
const required = ["primary", "on-primary", "background", "surface", "ink", "ink-2", "ink-3", "line", "danger", "warning", "success", "citation-mark", "citation-mark-wash"];
for (const role of required) check(doc.colors[role], `Missing color role ${role}`);
const themeNames = ["light", "dark"];
check(Object.keys(doc.themes).length === themeNames.length, "Define exactly the two supported palettes");
for (const name of themeNames) {
  check(doc.themes[name], `Missing theme ${name}`);
  for (const variable of Object.values(doc.colorAliases)) {
    check(doc.themes[name]?.[variable], `${name} is missing ${variable}`);
  }
}

function color(value) {
  if (/^#[\da-f]{6}$/i.test(value)) return [1, 3, 5].map((at) => parseInt(value.slice(at, at + 2), 16)).concat(1);
  const rgba = value.match(/^rgba?\(([^)]+)\)$/);
  if (rgba) {
    const numbers = rgba[1].split(",").map(Number);
    return [numbers[0], numbers[1], numbers[2], numbers[3] ?? 1];
  }
  throw new Error(`Unsupported color ${value}`);
}
function over(fg, bg) { return fg.slice(0, 3).map((c, i) => c * fg[3] + bg[i] * (1 - fg[3])).concat(1); }
function luminance(rgb) {
  const linear = rgb.slice(0, 3).map((n) => n / 255).map((n) => n <= 0.04045 ? n / 12.92 : ((n + 0.055) / 1.055) ** 2.4);
  return linear[0] * 0.2126 + linear[1] * 0.7152 + linear[2] * 0.0722;
}
// The quote strip needs a paper backing. PDF annotations still blend with the page itself.
function citationRoles(name) {
  return name === "dark" ? { paper: "foreground", ink: "card" } : { paper: "card", ink: "foreground" };
}
function themeTokens(name) {
  const { paper, ink } = citationRoles(name);
  return { ...doc.themes[name], "--dt-citation-paper": `var(--${paper})`, "--dt-citation-ink": `var(--${ink})` };
}
const ratios = [];
for (const name of themeNames) {
  const palette = doc.themes[name];
  const { paper, ink } = citationRoles(name);
  const wash = color(doc.colors["citation-mark-wash"]);
  check(wash[3] === 0.5 && wash.slice(0, 3).every((c, i) => c === color(doc.colors["citation-mark"])[i]),
    "Citation evidence must use the original 50% mark");
  const backing = color(palette["--" + paper]);
  const markLum = luminance(over(wash, backing));
  const inkLum = luminance(color(palette["--" + ink]));
  const contrast = (Math.max(markLum, inkLum) + 0.05) / (Math.min(markLum, inkLum) + 0.05);
  ratios.push({ theme: name, pair: "citation-ink/composited-mark", ratio: Number(contrast.toFixed(2)) });
  check(contrast >= 4.5, `${name} composited citation contrast ${contrast.toFixed(2)} < 4.5`);
  const get = (role) => {
    if (role === "destructive-10-on-card") {
      const fill = color(palette["--destructive"]);
      fill[3] = 0.1;
      return over(fill, color(palette["--card"])).map(Math.round);
    }
    return color(palette["--" + role]);
  };
  const semanticInkWashPairs = [
    "dt-subj-j-math",
    "dt-subj-h-math",
    "dt-subj-u-calc",
    "dt-subj-u-linalg",
    "dt-subj-u-prob",
    "dt-subj-j-phys",
    "dt-subj-h-phys",
    "dt-subj-j-chem",
    "dt-subj-h-chem",
    "dt-subj-h-bio",
    "dt-state-unseen",
    "dt-state-familiar",
    "dt-state-practicing",
    "dt-state-verified",
    "dt-state-decaying",
    "dt-bridge-ochre",
  ];
  for (const [fg, bg] of [
    ["foreground", "background"],
    ["foreground", "surface-solid"],
    ["foreground-secondary", "surface-solid"],
    ["muted-foreground", "surface-solid"],
    ["danger-text", "destructive-10-on-card"],
    ["warning", "surface-solid"],
    ["success", "surface-solid"],
    ["primary-foreground", "primary"],
    ["primary", "surface-solid"],
    ["card-foreground", "card"],
    ["popover-foreground", "popover"],
    ["secondary-foreground", "secondary"],
    ["accent-foreground", "accent"],
    ["accent-foreground", "secondary"],
    ["accent-foreground", "muted"],
    ["destructive-foreground", "destructive"],
    ["danger-text", "card"],
    ["danger-text", "background"],
    ["success-foreground", "success-surface"],
    ["warning-foreground", "warning-surface"],
    ["info-foreground", "info-surface"],
    ["muted-foreground", "muted"],
    ["muted-foreground", "secondary"],
    ["muted-foreground", "paper-sidebar"],
    ["paper-sidebar-ink", "paper-sidebar"],
    ...semanticInkWashPairs.flatMap((token) => [
      [token, "background"],
      [token, "card"],
      [token, `${token}-wash`],
    ]),
  ]) {
    const background = over(get(bg), get("background"));
    const a = luminance(over(get(fg), background)), b = luminance(background);
    const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    ratios.push({ theme: name, pair: `${fg}/${bg}`, ratio: Number(ratio.toFixed(2)) });
    check(ratio >= 4.5, `${name} ${fg}/${bg} contrast ${ratio.toFixed(2)} < 4.5`);
  }
}
// Read the actual code-block declarations so CSS drift fails the same WCAG gate.
const codeSheet = postcss.parse(fs.readFileSync(path.join(web, "app/globals.css"), "utf8"));
for (const [selector, mode] of [[".md-code-block", "light"], [".dark .md-code-block", "dark"]]) {
  const palette = new Map();
  codeSheet.walkRules(selector, rule => {
    rule.walkDecls(/^--dt-code-/, decl => palette.set(decl.prop.slice(10), decl.value));
  });
  for (const role of ["ink", "keyword", "string", "comment", "constant"]) {
    const foreground = luminance(color(palette.get(role)));
    const paper = luminance(color(palette.get("paper")));
    const ratio = (Math.max(foreground, paper) + 0.05) / (Math.min(foreground, paper) + 0.05);
    ratios.push({ theme: mode, pair: "code-" + role + "/paper", ratio: Number(ratio.toFixed(2)) });
    check(ratio >= 4.5, mode + " code " + role + " contrast " + ratio.toFixed(2) + " < 4.5");
  }
}

for (const key of ["micro", "short", "medium", "long"]) check(/^\d+ms$/.test(doc.motion[key]), `Invalid motion duration ${key}`);
check(doc.motion.ease.length === 4, "Motion easing needs four coordinates");
const shellDir = path.resolve(web,"../apps/desktop/src");
const desktopCss = Object.fromEntries(["close-panel", "shell"].map(name => [name, postcss.parse(fs.readFileSync(path.join(shellDir,name+".css"),"utf8"))]));
for (const [name, sheet] of Object.entries(desktopCss)) {
  const imports = sheet.nodes.filter(node => node.type === "atrule" && node.name === "import");
  check(imports.some(node => node.params === '"./shell-tokens.css"'), name + " must load shared desktop tokens");
  sheet.walkDecls(decl => {
    check(!/(?:^|[^\w-])(?:\d*\.)?\d+(?:ms|s)\b/i.test(decl.value), name + " literal duration in " + decl.prop);
    check(!/^(?:box|text)-shadow$/.test(decl.prop) || /^(?:none|var\(--shadow-)/.test(decl.value),
      name + " local shadow in " + decl.prop);
    check(!/drop-shadow\(/.test(decl.value), name + " local drop shadow in " + decl.prop);
  });
  sheet.walkAtRules("media", rule => {
    if (!rule.params.includes("prefers-reduced-motion")) return;
    rule.walkRules(node => check(!node.selectors.some(sel => /^\*(?:::(?:before|after))?$/.test(sel.trim())), name+" must reduce motion on its actual components"));
  });
}
for (const [name, sheet] of Object.entries(desktopCss)) sheet.walkRules(rule => {
  if (!rule.selector.includes(":hover")) return;
  let parent = rule.parent;
  while (parent && !(parent.type === "atrule" && parent.name === "media")) parent = parent.parent;
  check(parent && (parent.params.includes("(hover: hover)") || parent.params.includes("prefers-reduced-motion")), name + " hover requires a pointer media query");
});
for (const theme of themeNames) {
  const p = doc.themes[theme], shell = DESKTOP_PALETTES[theme];
  const desktopMap = {bg:"background", fg:"foreground", primary:"primary", card:"card", muted:"muted-foreground", edge:"border", danger:"danger-text"};
  for (const [key, token] of Object.entries(desktopMap)) check(shell[key]===p["--"+token], theme+" desktop palette drift "+key);
  for(const [name,sheet] of Object.entries(desktopCss)) {
    const selector = theme==="light" ? ":root" : ':root[data-theme="dark"]';
    const values = {};
    sheet.walkRules(node=>{if (node.selectors.includes(selector)) node.walkDecls(d=>{values[d.prop]=d.value;});});
    const map = name==="shell" ? {bg:"background",fg:"foreground",muted:"muted-foreground",line:"border",accent:"primary",well:"muted"} : {bg:"background",ink:"foreground",muted:"muted-foreground",edge:"border",primary:"primary","danger-text":"danger-text",card:"card"};
    for(const [key, token] of Object.entries(map)) check(values["--"+key]===p["--"+token], name+" "+theme+" mismatch --"+key);
  }
}
if (errors.length) throw new Error(errors.join("\n"));

const vars = {};
for (const [role, value] of Object.entries(doc.colors)) vars[`--dt-color-${role}`] = doc.colorAliases[role] ? `var(${doc.colorAliases[role]})` : value;
for (const [role, spec] of Object.entries(doc.typography)) {
  vars[`--dt-text-${role}`] = spec.fontSize;
  vars[`--dt-leading-${role}`] = spec.lineHeight;
  vars[`--dt-weight-${role}`] = spec.fontWeight;
}
Object.assign(vars, {
  "--dt-font-ui": 'var(--font-sans), "PingFang SC", "HarmonyOS Sans SC", "MiSans", var(--font-sans-sc), "Noto Sans CJK SC", "Source Han Sans SC", "Hiragino Sans GB", sans-serif',
  "--dt-font-serif": 'var(--font-serif), var(--font-serif-sc), "Source Han Serif SC", "Noto Serif CJK SC", "Songti SC", serif',
  "--dt-font-mono": 'ui-monospace, "Cascadia Code", "JetBrains Mono", SFMono-Regular, Menlo, Consolas, monospace',
});
for (const [role, value] of Object.entries(doc.rounded)) vars[`--dt-radius-${role}`] = value;
for (const [role, value] of Object.entries(doc.spacing)) vars[`--dt-space-${role}`] = value;
for (const [role, value] of Object.entries(doc.readingLayout || {})) vars[`--dt-reading-${role}`] = value;
for (const key of ["micro", "short", "medium", "long"]) vars[`--dt-duration-${key}`] = doc.motion[key];
vars["--dt-ease-standard"] = `cubic-bezier(${doc.motion.ease.join(", ")})`;
if (Array.isArray(doc.motion["ease-spring"])) {
  vars["--dt-ease-spring"] = `cubic-bezier(${doc.motion["ease-spring"].join(", ")})`;
}
const declarations = (object) => Object.entries(object).map(([key, value]) => `    ${key}: ${value};`).join("\n");
// Electron loads file:// styles independently of the Next.js bundle. Export
// the same motion and caption values into the packaged desktop directory.
const shellVars = Object.fromEntries(Object.entries(vars).filter(([name]) =>
  name.startsWith("--dt-duration-") || name === "--dt-ease-standard" || name === "--dt-text-caption"
));
const shellTokens = `/* Generated from DESIGN.md by npm run design:generate. Do not edit. */\n:root {\n${declarations(shellVars)}\n}\n`;
const selector = { light: ".theme-light", dark: ".dark" };
const blocks = [
  `  :root {\n    color-scheme: light;\n${declarations(themeTokens("light"))}\n  }`,
  ...themeNames.map((name) => `  ${selector[name]} {\n    color-scheme: ${name === "dark" ? "dark" : "light"};\n${declarations(themeTokens(name))}\n  }`),
];
// Aliases live on the same theme element as their source tokens, so nested themes resolve correctly.
blocks.push(`  :root, ${themeNames.map((name) => selector[name]).join(", ")} {\n${declarations(vars)}\n  }`);
const css = `/* Generated from ../DESIGN.md by npm run design:generate. Do not edit. */\n${blocks.join("\n\n")}\n`;
// YAML treats an unquoted space followed by # as a comment, even inside a
// gradient. Parse the result before writing so truncated CSS fails this check.
postcss.parse(css, { from: "DESIGN.md (generated CSS)" });
const motion = `// Generated from repository DESIGN.md. Durations are seconds.\nexport const DESIGN_MOTION = {\n${["micro", "short", "medium", "long"].map((key) => `  ${key}: ${parseFloat(doc.motion[key]) / 1000},`).join("\n")}\n  ease: [${doc.motion.ease.join(", ")}] as const,\n} as const;\n`;
const previewEntry = (name) => {
  const palette = doc.themes[name];
  const entry = {
    bg: palette["--background"],
    fg: palette["--foreground"],
    card: palette["--card"],
    primary: palette["--primary"],
    muted: palette["--muted"],
    border: palette["--border"],
  };
  if (name === "light") {
    entry.sidebar = palette["--paper-sidebar"];
    entry.sidebarInk = palette["--paper-sidebar-ink"];
  }
  return entry;
};
const previewPalettesObject = {
  system: {
    ...previewEntry("light"),
    card: doc.themes.dark["--card"],
    split: true,
  },
  light: previewEntry("light"),
  dark: previewEntry("dark"),
};
// EPUB content lives in a separate document and cannot inherit CSS
// custom properties. Export the same two opt-in paper treatments to JS.
const readerPapers = Object.fromEntries(["sepia", "night"].map(name => {
  const background = doc.colors[`reader-${name}-paper`];
  const ink = doc.colors[`reader-${name}-ink`];
  const a = luminance(color(background)), b = luminance(color(ink));
  check((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05) >= 4.5,
    `Insufficient reader contrast for ${name}`);
  return [name, { background, color: ink }];
}));
const palettes = `// Generated from ../DESIGN.md by npm run design:generate. Do not edit.
export const READER_PAPERS = ${JSON.stringify(readerPapers, null, 2)} as const;

export type ThemePreviewPalette = {
  bg: string;
  fg: string;
  card: string;
  primary: string;
  muted: string;
  border: string;
  sidebar?: string;
  sidebarInk?: string;
  split?: boolean;
};

export type ThemePreviewId = "system" | "light" | "dark";

export const THEME_PREVIEW_PALETTES: Record<ThemePreviewId, ThemePreviewPalette> = ${JSON.stringify(previewPalettesObject, null, 2)};
`;
const sidecarFile = path.resolve(web, "../.impeccable/design.json");
const sidecarBase = {
  schemaVersion: 2, title: "Design System: Lucern",
  extensions: {
    motion: Object.fromEntries(["micro", "short", "medium", "long"].map(key => [key, {duration: doc.motion[key]}])),
    narrative: {northStar: "Inspect a passage, verify its source, and resume the same task."},
    colorMeta: {primary: {role: "primary", displayName: "Burnt orange", canonical: doc.colors.primary}},
  },
};
const existingSidecar = fs.existsSync(sidecarFile) ? JSON.parse(fs.readFileSync(sidecarFile, "utf8")) : {};
const {generatedAt, ...previousSidecar} = existingSidecar;
if (process.argv.includes("--write")) {
  if (JSON.stringify(previousSidecar) !== JSON.stringify(sidecarBase) || !generatedAt) {
    fs.mkdirSync(path.dirname(sidecarFile), {recursive: true});
    fs.writeFileSync(sidecarFile, JSON.stringify({...sidecarBase, generatedAt: new Date().toISOString()}, null, 2) + "\n");
  }
} else check(JSON.stringify(previousSidecar) === JSON.stringify(sidecarBase) && Number.isFinite(Date.parse(generatedAt)), "Stale .impeccable/design.json");
for (const [relative, content] of [
  ["app/design-tokens.css", css],
  ["../apps/desktop/src/shell-tokens.css", shellTokens],
  ["lib/design-motion.ts", motion],
  ["lib/design-palettes.ts", palettes],
]) {
  const target = path.join(web, relative);
  if (process.argv.includes("--write")) fs.writeFileSync(target, content);
  else check(fs.existsSync(target) && fs.readFileSync(target, "utf8").replace(/\r\n/g, "\n") === content, `${relative} is stale; run npm run design:generate`);
}
const debtFile = path.join(web, "scripts/ui-debt-ratchet.json");
const {debt, violations} = auditStyles(web);
const baseline = JSON.parse(fs.readFileSync(debtFile,"utf8"));
for (const [name, count] of Object.entries(debt)) {
  check(Number.isInteger(baseline.limits[name]) && count <= baseline.limits[name], name + " debt grew to " + count + " (limit " + baseline.limits[name] + ")");
}
for (const message of [...violations, ...ratchetAgainstGit(web, baseline)]) check(false, message);
// Guard against Tailwind v3 arbitrary var opacity syntax (`bg-[var(--muted)]/60`),
// which emits invalid CSS because theme tokens hold whole colour values rather
// than RGB triplets. Use semantic Tailwind classes (`bg-muted/60`) backed by color-mix.
const varAlphaRe = /[a-z-]+-\[var\(--[^)]+\)\]\/(?:\d+|\[[^\]]+\])/;
function scanVarAlpha(dir, hits) {
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === "node_modules" || entry.name === ".next" || entry.name === "tests") continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) scanVarAlpha(full, hits);
    else if (full.endsWith(".tsx") || full.endsWith(".ts")) {
      const content = fs.readFileSync(full, "utf8");
      const m = content.match(varAlphaRe);
      if (m) hits.push(`${path.relative(web, full).replace(/\\/g, "/")}: ${m[0]}`);
    }
  }
}
const varAlphaHits = [];
scanVarAlpha(web, varAlphaHits);
check(
  varAlphaHits.length === 0,
  `Broken Tailwind v3 var(--token)/alpha classes found (${varAlphaHits.length}): ${varAlphaHits.slice(0, 5).join(", ")}`
);
if (errors.length) throw new Error(errors.join("\n"));
if (process.argv.includes("--json")) console.log(JSON.stringify({ source: "DESIGN.md", themes: themeNames, ratios }, null, 2));
else console.log(`Design tokens: ${themeNames.length} themes, ${ratios.length} text contrast pairs, references and generated CSS/TS verified.`);

import { normalizeChemLatexInMath, parseSvgMathSegments } from "@/lib/katex-config";

export const SVG_MATH_TEXT_STYLE = {
  fontVariantNumeric: "lining-nums tabular-nums",
} as const;

function formatSvgTspanMarkup(raw: string): string {
  const segs = parseSvgMathSegments(raw);
  if (segs.length <= 1 && segs[0]?.kind === "normal") {
    return escapeXml(segs[0]?.text ?? "");
  }
  let dyOffset = 0;
  return segs
    .map((seg) => {
      if (seg.kind === "sub") {
        const delta = 0.25 - dyOffset;
        dyOffset = 0.25;
        return `<tspan dy="${delta}em" font-size="0.72em">${escapeXml(seg.text)}</tspan>`;
      }
      if (seg.kind === "sup") {
        const delta = -0.32 - dyOffset;
        dyOffset = -0.32;
        return `<tspan dy="${delta}em" font-size="0.72em">${escapeXml(seg.text)}</tspan>`;
      }
      if (dyOffset !== 0) {
        const reset = Number((-dyOffset).toFixed(2));
        dyOffset = 0;
        return `<tspan dy="${reset}em">${escapeXml(seg.text)}</tspan>`;
      }
      return escapeXml(seg.text);
    })
    .join("");
}

const CSS_VAR_FALLBACKS: Record<string, string> = {
  "--background": "#f7f5f0",
  "--foreground": "#1e1b18",
  "--foreground-secondary": "#4c463f",
  "--muted": "#ece7dc",
  "--muted-foreground": "#6e665d",
  "--card": "#ffffff",
  "--border": "#e3ddd1",
  "--primary": "#a84b18",
  "--primary-foreground": "#ffffff",
  "--accent": "#f3e7dc",
  "--accent-foreground": "#7c3410",
  "--info": "#1e4e79",
  "--info-surface": "#ebf2f8",
  "--success": "#1e6f43",
  "--success-surface": "#eaf6ef",
  "--warning": "#9a5700",
  "--warning-surface": "#fdf5e1",
  "--destructive": "#b83227",
  "--dt-state-familiar": "#1e4e79",
  "--dt-state-familiar-wash": "#ebf2f8",
  "--dt-state-verified": "#1e6f43",
  "--dt-state-verified-wash": "#eaf6ef",
  "--dt-state-decaying": "#b83227",
  "--dt-state-decaying-wash": "#fbedeb",
  "--dt-font-ui": 'Geist, "PingFang SC", "Noto Sans CJK SC", sans-serif',
  "--dt-font-serif": 'Lora, "Source Han Serif SC", "Noto Serif CJK SC", serif',
  "--dt-font-mono": 'ui-monospace, "Cascadia Code", Menlo, Consolas, monospace',
};

function slugifyName(raw: string): string {
  const slug = raw
    .toLowerCase()
    .replace(/[^a-z0-9\u4e00-\u9fff]+/gi, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48);
  return slug || "whiteboard-chart";
}

function readCssToken(name: string): string {
  if (typeof document !== "undefined") {
    const val = getComputedStyle(document.documentElement)
      .getPropertyValue(name)
      .trim();
    if (val) return val;
  }
  return CSS_VAR_FALLBACKS[name] ?? name;
}

export function resolveCssVarsInSvgMarkup(markup: string): string {
  return markup.replace(
    /var\(\s*(--[\w-]+)(?:\s*,\s*([^)]+))?\s*\)/g,
    (_m, token: string, fallback?: string) => {
      const resolved = readCssToken(token);
      if (resolved && resolved !== token) return resolved;
      return fallback?.trim() || CSS_VAR_FALLBACKS[token] || "#1e1b18";
    },
  );
}

function cloneAndInlineSvg(svg: SVGSVGElement): {
  markup: string;
  width: number;
  height: number;
} {
  const clone = svg.cloneNode(true) as SVGSVGElement;
  if (!clone.getAttribute("xmlns")) {
    clone.setAttribute("xmlns", "http://www.w3.org/2000/svg");
  }

  let width = 640;
  let height = 380;
  const vb = clone.getAttribute("viewBox");
  if (vb) {
    const parts = vb.trim().split(/[\s,]+/).map(Number);
    if (parts.length === 4 && parts[2] > 0 && parts[3] > 0) {
      width = parts[2];
      height = parts[3];
    }
  } else {
    const rect = svg.getBoundingClientRect();
    if (rect.width > 0 && rect.height > 0) {
      width = Math.round(rect.width);
      height = Math.round(rect.height);
      clone.setAttribute("viewBox", `0 0 ${width} ${height}`);
    }
  }

  const walk = (el: Element) => {
    for (const attr of Array.from(el.attributes)) {
      if (attr.value.includes("var(")) {
        el.setAttribute(attr.name, resolveCssVarsInSvgMarkup(attr.value));
      }
    }
    const inlineStyle = el.getAttribute("style");
    if (inlineStyle && inlineStyle.includes("var(")) {
      el.setAttribute("style", resolveCssVarsInSvgMarkup(inlineStyle));
    }
    for (const child of Array.from(el.children)) {
      walk(child);
    }
  };
  walk(clone);

  const serializer = new XMLSerializer();
  const raw = serializer.serializeToString(clone);
  return {
    markup: resolveCssVarsInSvgMarkup(raw),
    width,
    height,
  };
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function exportSvgElementAsSvg(
  svg: SVGSVGElement | null,
  title: string,
): boolean {
  if (!svg || typeof XMLSerializer === "undefined") return false;
  const { markup } = cloneAndInlineSvg(svg);
  const blob = new Blob([markup], { type: "image/svg+xml;charset=utf-8" });
  triggerDownload(blob, `${slugifyName(title)}.svg`);
  return true;
}

export async function exportSvgElementAsPng2x(
  svg: SVGSVGElement | null,
  title: string,
): Promise<boolean> {
  if (!svg || typeof XMLSerializer === "undefined") return false;
  const { markup, width, height } = cloneAndInlineSvg(svg);
  return exportSvgMarkupAsPng2x(markup, width, height, title);
}

export function exportSvgMarkupAsSvg(markup: string, title: string): boolean {
  if (!markup) return false;
  const resolved = resolveCssVarsInSvgMarkup(markup);
  const blob = new Blob([resolved], { type: "image/svg+xml;charset=utf-8" });
  triggerDownload(blob, `${slugifyName(title)}.svg`);
  return true;
}

export async function exportSvgMarkupAsPng2x(
  markup: string,
  width: number,
  height: number,
  title: string,
): Promise<boolean> {
  if (!markup || typeof document === "undefined") return false;
  const resolved = resolveCssVarsInSvgMarkup(markup);
  const safeW = Math.min(2048, Math.max(640, Math.round(width * 2)));
  const safeH = Math.min(
    2048,
    Math.max(360, Math.round((height / Math.max(1, width)) * safeW)),
  );
  const sized = resolved.replace(
    /<svg\b([^>]*)>/i,
    `<svg$1 width="${safeW}" height="${safeH}">`,
  );
  const svgBlob = new Blob([sized], { type: "image/svg+xml;charset=utf-8" });
  const svgUrl = URL.createObjectURL(svgBlob);
  try {
    const img = new window.Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error("SVG rasterization failed"));
      img.src = svgUrl;
    });
    const canvas = document.createElement("canvas");
    canvas.width = safeW;
    canvas.height = safeH;
    const ctx = canvas.getContext("2d");
    if (!ctx) return false;
    ctx.fillStyle = readCssToken("--card");
    ctx.fillRect(0, 0, safeW, safeH);
    ctx.drawImage(img, 0, 0, safeW, safeH);
    const pngBlob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, "image/png"),
    );
    if (!pngBlob) return false;
    triggerDownload(pngBlob, `${slugifyName(title)}@2x.png`);
    return true;
  } catch {
    return exportSvgMarkupAsSvg(resolved, title);
  } finally {
    URL.revokeObjectURL(svgUrl);
  }
}

function escapeXml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function wrapTextLines(text: string, maxChars = 26): string[] {
  const clean = text.replace(/\s+/g, " ").trim();
  if (!clean) return [];
  const lines: string[] = [];
  let cursor = 0;
  while (cursor < clean.length && lines.length < 4) {
    lines.push(clean.slice(cursor, cursor + maxChars));
    cursor += maxChars;
  }
  return lines;
}

/**
 * Pure-SVG mirror builder for HTML/KaTeX cards (FormulaAnatomyCard & ContrastPairCard)
 * so ↓ SVG and 2× PNG exports work cleanly with zero html2canvas dependency.
 */
export function buildMirrorCardSvg(options: {
  title: string;
  subtitle?: string;
  leftTitle: string;
  leftBody: string[];
  rightTitle: string;
  rightRows: Array<{ label: string; detail: string; tone?: "focal" | "info" | "ok" | "risk" }>;
  footer?: string;
}): { markup: string; width: number; height: number } {
  const width = 720;
  const rowsCount = Math.max(2, options.rightRows.length);
  const height = Math.max(360, 148 + rowsCount * 66 + (options.footer ? 52 : 0));
  const bg = readCssToken("--card");
  const paper = readCssToken("--background");
  const ink = readCssToken("--foreground");
  const ink2 = readCssToken("--foreground-secondary");
  const line = readCssToken("--border");
  const primary = readCssToken("--primary");
  const fontUi = readCssToken("--dt-font-ui");
  const fontSerif = readCssToken("--dt-font-serif");

  const toneColor = (tone?: "focal" | "info" | "ok" | "risk") => {
    if (tone === "focal") return readCssToken("--primary");
    if (tone === "ok") return readCssToken("--success");
    if (tone === "risk") return readCssToken("--destructive");
    return readCssToken("--info");
  };

  const leftText = options.leftBody
    .flatMap((b) => wrapTextLines(b, 20))
    .slice(0, 6)
    .map(
      (lineText, idx) =>
        `<text x="42" y="${152 + idx * 24}" font-family="${escapeXml(fontSerif)}" font-size="15" font-weight="600" font-variant-numeric="lining-nums tabular-nums" fill="${ink}">${formatSvgTspanMarkup(lineText)}</text>`,
    )
    .join("");

  const rightRowsSvg = options.rightRows
    .map((row, idx) => {
      const y = 96 + idx * 62;
      const accent = toneColor(row.tone);
      const detailLines = wrapTextLines(row.detail, 34).slice(0, 2);
      return `
        <rect x="272" y="${y}" width="420" height="52" rx="8" fill="${paper}" stroke="${line}" stroke-width="1"/>
        <circle cx="290" cy="${y + 26}" r="5" fill="${accent}"/>
        <text x="304" y="${y + 21}" font-family="${escapeXml(fontUi)}" font-size="13" font-weight="600" font-variant-numeric="lining-nums tabular-nums" fill="${accent}">${formatSvgTspanMarkup(row.label.slice(0, 24))}</text>
        ${detailLines
          .map(
            (dl, li) =>
              `<text x="304" y="${y + 39 + li * 14}" font-family="${escapeXml(fontUi)}" font-size="12.5" font-variant-numeric="lining-nums tabular-nums" fill="${ink2}">${formatSvgTspanMarkup(dl)}</text>`,
          )
          .join("")}
      `;
    })
    .join("");

  const footerSvg = options.footer
    ? `<rect x="28" y="${height - 50}" width="664" height="32" rx="8" fill="${paper}" stroke="${line}" stroke-width="1"/>
       <text x="44" y="${height - 30}" font-family="${escapeXml(fontUi)}" font-size="12.5" font-variant-numeric="lining-nums tabular-nums" fill="${ink2}">${formatSvgTspanMarkup(options.footer.slice(0, 72))}</text>`
    : "";

  const markup = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" fill="none">
    <rect width="${width}" height="${height}" rx="12" fill="${bg}" stroke="${line}" stroke-width="1.5"/>
    <text x="28" y="38" font-family="${escapeXml(fontSerif)}" font-size="19" font-weight="600" font-variant-numeric="lining-nums tabular-nums" fill="${ink}">${formatSvgTspanMarkup(options.title.slice(0, 44))}</text>
    ${options.subtitle ? `<text x="28" y="60" font-family="${escapeXml(fontUi)}" font-size="13" font-variant-numeric="lining-nums tabular-nums" fill="${ink2}">${formatSvgTspanMarkup(options.subtitle.slice(0, 68))}</text>` : ""}
    <rect x="28" y="96" width="224" height="${height - (options.footer ? 162 : 118)}" rx="10" fill="${paper}" stroke="${primary}" stroke-width="1.25"/>
    <text x="42" y="122" font-family="${escapeXml(fontUi)}" font-size="13" font-weight="600" font-variant-numeric="lining-nums tabular-nums" fill="${primary}">${formatSvgTspanMarkup(options.leftTitle.slice(0, 24))}</text>
    ${leftText}
    ${rightRowsSvg}
    ${footerSvg}
  </svg>`;

  return { markup, width, height };
}

export type ChartSemanticTone = "focal" | "info" | "ok" | "risk";

export function toneStyleTokens(tone: ChartSemanticTone = "info"): {
  ink: string;
  wash: string;
  border: string;
} {
  switch (tone) {
    case "focal":
      return {
        ink: "var(--primary)",
        wash: "var(--accent)",
        border: "var(--primary)",
      };
    case "ok":
      return {
        ink: "var(--success)",
        wash: "var(--success-surface)",
        border: "var(--success)",
      };
    case "risk":
      return {
        ink: "var(--destructive)",
        wash: "var(--dt-state-decaying-wash)",
        border: "var(--destructive)",
      };
    case "info":
    default:
      return {
        ink: "var(--info)",
        wash: "var(--info-surface)",
        border: "var(--info)",
      };
  }
}

const PURE_CJK_PUNCT_RE =
  /^[\u4e00-\u9fff，。、；：？！（）《》「」【】…—·\s]+$/;

export function isPureCjkNonFormula(raw: string): boolean {
  const trimmed = (raw || "").trim();
  if (!trimmed) return false;
  // Strip optional LaTeX thin spaces (`\,`, `\:`, `\;`, `\!`, `\ `)
  const withoutThinSpace = trimmed.replace(/\\[,;:!\s]/g, "").trim();
  if (!withoutThinSpace) return false;
  if (!/[\u4e00-\u9fff]/.test(withoutThinSpace)) return false;
  if (/\\[A-Za-z]+|[\^_{}$A-Za-z0-9]/.test(withoutThinSpace)) return false;
  if (/[=<>≤≥≠±×÷+\-*/|()]/.test(withoutThinSpace)) return false;
  return PURE_CJK_PUNCT_RE.test(withoutThinSpace);
}

export function formatLatexForInline(raw: string, display = false): string {
  const trimmed = (raw || "").trim();
  if (!trimmed) return "";
  if (
    (trimmed.startsWith("$") && trimmed.endsWith("$")) ||
    (trimmed.startsWith("\\(") && trimmed.endsWith("\\)")) ||
    (trimmed.startsWith("\\[") && trimmed.endsWith("\\]"))
  ) {
    return trimmed;
  }
  if (isPureCjkNonFormula(trimmed)) {
    return trimmed.replace(/\\[,;:!\s]/g, "").trim();
  }
  const normalized = normalizeChemLatexInMath(trimmed);
  return display ? `$$${normalized}$$` : `$${normalized}$`;
}

const UNICODE_GREEK: Record<string, string> = {
  alpha: "α",
  beta: "β",
  gamma: "γ",
  delta: "δ",
  epsilon: "ε",
  varepsilon: "ε",
  zeta: "ζ",
  eta: "η",
  theta: "θ",
  lambda: "λ",
  mu: "μ",
  nu: "ν",
  xi: "ξ",
  pi: "π",
  rho: "ρ",
  sigma: "σ",
  tau: "τ",
  phi: "φ",
  varphi: "φ",
  chi: "χ",
  psi: "ψ",
  omega: "ω",
  Delta: "Δ",
  Sigma: "Σ",
  Omega: "Ω",
  Phi: "Φ",
  Psi: "Ψ",
  partial: "∂",
  nabla: "∇",
  infty: "∞",
  cdot: "·",
  times: "×",
  div: "÷",
  pm: "±",
  le: "≤",
  leq: "≤",
  ge: "≥",
  geq: "≥",
  ne: "≠",
  neq: "≠",
  approx: "≈",
  to: "→",
  rightarrow: "→",
  leftrightarrow: "↔",
};

export function formatSvgMathLabel(raw: string): string {
  let text = (raw || "").trim();
  if (!text) return "";
  text = text.replace(/^\$\$|\$\$$/g, "").replace(/^\$|\$$/g, "");
  text = text.replace(/\\(?:text|mathrm|mathbf|mathit|boldsymbol)\{([^{}]*)\}/g, "$1");
  text = text.replace(/\\(?:vec|hat|bar|tilde)\{([^{}]*)\}/g, "$1");
  text = text.replace(/\\frac\{([^{}]+)\}\{([^{}]+)\}/g, "$1/$2");
  text = text.replace(/\\sqrt\{([^{}]+)\}/g, "√($1)");
  text = text.replace(/\\([A-Za-z]+)/g, (_m, cmd: string) => UNICODE_GREEK[cmd] ?? cmd);
  text = text.replace(/[{}]/g, "");
  return text.replace(/\s+/g, " ").trim();
}


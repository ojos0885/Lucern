import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { describe, expect, it } from "vitest";

const WEB_ROOT = process.cwd();

const FORBIDDEN_UI_TERMS_RE = /\b(?:univ_stem|check_[a-z_]+|KST|BKT|FSRS|L0|L1|L2)\b/;
const FORBIDDEN_SLASH_LEVELS_RE = /L0\/L1\/L2/;

function walkFiles(dirs: string[], exts: RegExp): string[] {
  const out: string[] = [];
  for (const rel of dirs) {
    const root = path.join(WEB_ROOT, rel);
    if (!fs.existsSync(root)) continue;
    const stack = [root];
    while (stack.length > 0) {
      const cur = stack.pop()!;
      for (const ent of fs.readdirSync(cur, { withFileTypes: true })) {
        if (ent.name === "node_modules" || ent.name === ".next" || ent.name === "tests") {
          continue;
        }
        const full = path.join(cur, ent.name);
        if (ent.isDirectory()) {
          stack.push(full);
        } else if (
          ent.isFile() &&
          exts.test(ent.name) &&
          !/\.(test|spec)\./.test(ent.name)
        ) {
          out.push(full);
        }
      }
    }
  }
  return out;
}

function checkString(
  value: string,
  location: string,
  violations: string[],
  re = FORBIDDEN_UI_TERMS_RE,
) {
  if (re.test(value) || FORBIDDEN_SLASH_LEVELS_RE.test(value)) {
    violations.push(`${location} -> "${value.slice(0, 120)}"`);
  }
}

describe("Pedagogy UI Zero-Leak & #FFDD00 Citation Exclusivity Guards", () => {
  it("enforces zero internal terminology leakage across student-facing TSX/TS AST and locale dictionaries", () => {
    const violations: string[] = [];
    const sourceFiles = walkFiles(
      ["app", "components", "features", "shared"],
      /\.(ts|tsx)$/,
    );

    const UI_ATTRS = new Set(["aria-label", "title", "placeholder", "label", "alt"]);

    for (const full of sourceFiles) {
      const rel = path.relative(WEB_ROOT, full).replace(/\\/g, "/");
      const src = fs.readFileSync(full, "utf8");
      const sf = ts.createSourceFile(
        full,
        src,
        ts.ScriptTarget.Latest,
        true,
        full.endsWith(".tsx") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
      );

      const checkUiExpr = (expr: ts.Expression, location: string) => {
        if (
          ts.isStringLiteral(expr) ||
          ts.isNoSubstitutionTemplateLiteral(expr)
        ) {
          checkString(expr.text, location, violations);
        } else if (ts.isTemplateExpression(expr)) {
          checkString(expr.head.text, location, violations);
          for (const span of expr.templateSpans) {
            checkUiExpr(span.expression, location);
            checkString(span.literal.text, location, violations);
          }
        } else if (ts.isConditionalExpression(expr)) {
          checkUiExpr(expr.whenTrue, location);
          checkUiExpr(expr.whenFalse, location);
        } else if (ts.isParenthesizedExpression(expr)) {
          checkUiExpr(expr.expression, location);
        }
      };

      const visit = (node: ts.Node) => {
        if (ts.isJsxText(node)) {
          const text = node.getText(sf).trim();
          if (text) checkString(text, `${rel}:JsxText`, violations);
        } else if (ts.isJsxAttribute(node)) {
          const attrName = node.name.getText(sf);
          if (UI_ATTRS.has(attrName) && node.initializer) {
            if (ts.isStringLiteral(node.initializer)) {
              checkString(node.initializer.text, `${rel}:${attrName}`, violations);
            } else if (
              ts.isJsxExpression(node.initializer) &&
              node.initializer.expression
            ) {
              checkUiExpr(node.initializer.expression, `${rel}:${attrName}`);
            }
          }
        } else if (
          ts.isJsxExpression(node) &&
          node.expression &&
          !ts.isJsxAttribute(node.parent)
        ) {
          checkUiExpr(node.expression, `${rel}:JsxExpr`);
        } else if (
          ts.isCallExpression(node) &&
          node.expression.getText(sf) === "t" &&
          node.arguments.length >= 2 &&
          ts.isObjectLiteralExpression(node.arguments[1])
        ) {
          for (const prop of node.arguments[1].properties) {
            if (
              ts.isPropertyAssignment(prop) &&
              prop.name.getText(sf) === "defaultValue"
            ) {
              checkUiExpr(prop.initializer, `${rel}:defaultValue`);
            }
          }
        }
        ts.forEachChild(node, visit);
      };
      visit(sf);
    }

    // Locale JSON value checks
    for (const lang of ["en", "zh"] as const) {
      const guidePath = path.join(WEB_ROOT, "locales", lang, "guide.json");
      const guideData = JSON.parse(fs.readFileSync(guidePath, "utf8")) as Record<
        string,
        unknown
      >;
      for (const [k, v] of Object.entries(guideData)) {
        if (typeof v === "string") {
          checkString(v, `locales/${lang}/guide.json:${k}`, violations);
        }
      }

      const appPath = path.join(WEB_ROOT, "locales", lang, "app.json");
      const appData = JSON.parse(fs.readFileSync(appPath, "utf8")) as unknown;
      const walkApp = (obj: unknown, keyPath: string) => {
        if (typeof obj === "string") {
          checkString(
            obj,
            `locales/${lang}/app.json:${keyPath}`,
            violations,
            FORBIDDEN_UI_TERMS_RE,
          );
        } else if (Array.isArray(obj)) {
          obj.forEach((item, idx) => walkApp(item, `${keyPath}[${idx}]`));
        } else if (obj && typeof obj === "object") {
          for (const [k, v] of Object.entries(obj)) {
            walkApp(v, keyPath ? `${keyPath}.${k}` : k);
          }
        }
      };
      walkApp(appData, "");
    }

    expect(violations).toEqual([]);
  });

  it("enforces #FFDD00 / --dt-color-citation-mark* exclusivity to design-tokens & .dt-reader-flash with zero shadow/motion", () => {
    const allFiles = walkFiles(
      ["app", "components", "features", "shared", "lib"],
      /\.(ts|tsx|css)$/,
    );

    const citationTokenRe = /#FFDD00|#fd0\b|255,\s*221,\s*0|--dt-color-citation-mark/i;
    const allowedCitationTokenFiles = new Set([
      "app/design-tokens.css",
      "app/globals.css",
    ]);
    const tokenViolations: string[] = [];

    for (const full of allFiles) {
      const rel = path.relative(WEB_ROOT, full).replace(/\\/g, "/");
      const src = fs.readFileSync(full, "utf8");
      if (citationTokenRe.test(src) && !allowedCitationTokenFiles.has(rel)) {
        tokenViolations.push(rel);
      }
    }
    expect(tokenViolations).toEqual([]);

    // Verify .dt-reader-flash rule in app/globals.css uses --dt-color-citation-mark-wash
    // and has zero box-shadow, transition, or animation (DESIGN.md:302).
    const globalsCss = fs.readFileSync(
      path.join(WEB_ROOT, "app/globals.css"),
      "utf8",
    );
    const flashRule = globalsCss.match(/\.dt-reader-flash\s*\{([^}]*)\}/);
    expect(flashRule).not.toBeNull();
    const flashBody = flashRule![1];
    expect(flashBody).toContain("--dt-color-citation-mark-wash");
    expect(flashBody).not.toMatch(/box-shadow|transition|animation/i);

    // Verify AnnotationLayer.tsx renders .dt-reader-flash without dt-citation-resonance, shadow, or transition
    const layerSrc = fs.readFileSync(
      path.join(WEB_ROOT, "components/reading/AnnotationLayer.tsx"),
      "utf8",
    );
    const flashSpanMatch = layerSrc.match(
      /className=[^\n]*dt-reader-flash[^\n]*/,
    );
    expect(flashSpanMatch).not.toBeNull();
    expect(flashSpanMatch![0]).not.toContain("dt-citation-resonance");
    expect(flashSpanMatch![0]).not.toMatch(/shadow|transition|animate/i);
  });
});

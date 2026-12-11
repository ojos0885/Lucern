import fs from "node:fs";
import path from "node:path";
import ts from "typescript";
import { NextRequest } from "next/server";
import { proxy, resolveProxyRedirect } from "../../proxy";
import { isPagePath, isPublicDocument } from "../helpers/app-pages";
import { isRetiredPagePath, isBackendPath, RETIRED_PAGE_PATHS } from "../../lib/proxy-policy";

import { describe, expect, it } from "vitest";

const WEB_ROOT = path.resolve(__dirname, "../..");

function walkFiles(dir: string, exts: string[]): string[] {
  const out: string[] = [];
  if (!fs.existsSync(dir)) return out;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    if (entry.name === "node_modules" || entry.name === ".next" || entry.name === "tests") continue;
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      out.push(...walkFiles(full, exts));
    } else if (exts.some((ext) => entry.name.endsWith(ext))) {
      out.push(full);
    }
  }
  return out;
}

describe("Repo-wide UX & Frontend Security Invariants (Anti-Loop P0)", () => {
  it("SEC-H1: VisualizationViewer SVG sanitizer must not rely on case-sensitive XML querySelectorAll alone", () => {
    const file = path.join(WEB_ROOT, "components/visualize/VisualizationViewer.tsx");
    const src = fs.readFileSync(file, "utf8");
    const sanitizerFile = path.join(WEB_ROOT, "lib/svg-sanitize.ts");
    const sanitizerSrc = fs.existsSync(sanitizerFile) ? fs.readFileSync(sanitizerFile, "utf8") : "";
    const delegatesToShared = /from\s+["']@\/lib\/svg-sanitize["']/.test(src);
    // Must normalize tag names case-insensitively inside the DOM walk (or use DOMPurify) AND block SMIL href/data:image/svg+xml
    const usesDomPurify = /DOMPurify\.sanitize/.test(src) || (delegatesToShared && /DOMPurify\.sanitize/.test(sanitizerSrc));
    const blocksTagInWalk = /STRIP_TAGS\.has\(tag\)/.test(src);
    const blocksSvgDataUri = /data:image\/svg\+xml/.test(src);
    const blocksSmilHref = /href/.test(src) && /(tag === "set"|tag === "animate")/.test(src) && /attributename/.test(src);
    expect(usesDomPurify || (blocksTagInWalk && blocksSvgDataUri && blocksSmilHref)).toBe(true);
  });

  it("UX-404: Zero production links to nonexistent /practice route or dead self-loop routes", () => {
    const prodFiles = [
      ...walkFiles(path.join(WEB_ROOT, "components"), [".ts", ".tsx"]),
      ...walkFiles(path.join(WEB_ROOT, "features"), [".ts", ".tsx"]),
      ...walkFiles(path.join(WEB_ROOT, "app"), [".ts", ".tsx"]),
      ...["hooks", "lib", "shared", "context"].flatMap((dir) => walkFiles(path.join(WEB_ROOT, dir), [".ts", ".tsx"])),
    ];
    const brokenPracticeLinks: string[] = [];
    const selfLoopLinks: string[] = [];

    for (const file of prodFiles) {
      const rel = path.relative(WEB_ROOT, file).replace(/\\/g, "/");
      const lines = fs.readFileSync(file, "utf8").split(/\r?\n/);
      lines.forEach((line, idx) => {
        if (/(?:scopedUrl\s*\(|router\.(?:replace|push)\s*\(|\bhref\s*[:=]\s*\{?)\s*["'\x60]\/(?:practice|space\/questions|partners\/groups)(?:["'\x60?#])/.test(line)) {
          brokenPracticeLinks.push(`${rel}:${idx + 1}: ${line.trim()}`);
        }
        if (
          rel.endsWith("ReviewHome.tsx") &&
          (/["']\/learning\/growth["']/.test(line) || /["']\/space\/questions["']/.test(line))
        ) {
          selfLoopLinks.push(`${rel}:${idx + 1}: ${line.trim()}`);
        }
      });
    }

    expect(brokenPracticeLinks).toEqual([]);
    expect(selfLoopLinks).toEqual([]);
  });

  it("resolves internal href literals from JSX and navigation configuration", () => {
    const failures: string[] = [];
    function check(file: string, source: ts.SourceFile, expr: ts.Expression) {
      if (ts.isConditionalExpression(expr)) {
        check(file, source, expr.whenTrue);
        check(file, source, expr.whenFalse);
        return;
      }
      let target;
      if (ts.isStringLiteralLike(expr)) target = expr.text;
      // Only the query or fragment varies. The target page is still statically known.
      else if (ts.isTemplateExpression(expr) && /[?#]/.test(expr.head.text)) target = expr.head.text;
      if (!target?.startsWith("/") || target.startsWith("//")) return;
      const pathname = target.split(/[?#]/, 1)[0];
      if (isBackendPath(pathname)) return;
      const destination = resolveProxyRedirect(pathname)?.destination ?? pathname;
      const asset = path.join(WEB_ROOT, "public", pathname);
      if (isRetiredPagePath(pathname) || (!isPagePath(destination) && !isPublicDocument(destination) &&
          !(fs.existsSync(asset) && fs.statSync(asset).isFile()))) {
        const { line } = source.getLineAndCharacterOfPosition(expr.getStart(source));
        failures.push(`${path.relative(WEB_ROOT, file)}:${line + 1} -> ${target}`);
      }
    }
    for (const dir of ["app", "components", "features", "hooks", "lib", "shared", "context"]) {
      for (const file of walkFiles(path.join(WEB_ROOT, dir), [".ts", ".tsx", ".js", ".jsx"])) {
        const code = fs.readFileSync(file, "utf8");
        if (!code.includes("href")) continue;
        const source = ts.createSourceFile(file, code, ts.ScriptTarget.Latest, true);
        function visit(node: ts.Node) {
          if (ts.isJsxAttribute(node) && node.name.getText(source) === "href") {
            const init = node.initializer;
            if (init && ts.isStringLiteral(init)) check(file, source, init);
            if (init && ts.isJsxExpression(init) && init.expression) check(file, source, init.expression);
          }
          if (ts.isPropertyAssignment(node) && node.name.getText(source) === "href") check(file, source, node.initializer);
          ts.forEachChild(node, visit);
        }
        visit(source);
      }
    }
    expect(failures).toEqual([]);
  });

  it("returns 404 for every retired page before applying compatibility redirects", () => {
    for (const pathname of RETIRED_PAGE_PATHS) {
      const response = proxy(new NextRequest(new URL(pathname, "http://localhost")));
      expect(response.status, pathname).toBe(404);
      expect(response.headers.get("location")).toBeNull();
    }
    // The rest of the retired Partners section still honors old bookmarks.
    const legacy = proxy(new NextRequest("http://localhost/partners/groups/previous"));
    expect(legacy.status).toBe(307);
    expect(legacy.headers.get("location")).toBe("http://localhost/chat");
  });

  it("Zero-Orphan-Wire: gradePythonCodeInPyodide must be invoked by production frontend UI", () => {
    const prodFiles = [
      ...walkFiles(path.join(WEB_ROOT, "components"), [".ts", ".tsx"]),
      ...walkFiles(path.join(WEB_ROOT, "features"), [".ts", ".tsx"]),
    ];
    const callers = prodFiles.filter((file) =>
      fs.readFileSync(file, "utf8").includes("gradePythonCodeInPyodide"),
    );
    expect(callers.length).toBeGreaterThan(0);
  });

  it("shared controls expose forced-color outlines and one Escape owner", () => {
    const ui = (name: string) => fs.readFileSync(path.join(WEB_ROOT, "shared/ui", name), "utf8");
    for (const name of ["Button.tsx","IconButton.tsx","WarmSelect.tsx"]) {
      expect(ui(name)).toContain("forced-colors:focus-visible:outline-[Highlight]");
      expect(ui(name)).not.toContain("focus-visible:outline-none");
    }
    expect(ui("Dialog.tsx")).toContain("createPortal");
    expect(ui("Dialog.tsx")).toContain("registerOverlay");
    expect(ui("WarmSelect.tsx")).toContain("z-modal-popover");
    expect(ui("overlay-stack.ts")).toContain("event.stopPropagation()");
  });

  it("UX-IME: Every text <input>/<textarea> handling Enter across app/, components/, features/ must guard CJK IME composition", () => {
    const prodTsxFiles = [
      ...walkFiles(path.join(WEB_ROOT, "app"), [".tsx"]),
      ...walkFiles(path.join(WEB_ROOT, "components"), [".tsx"]),
      ...walkFiles(path.join(WEB_ROOT, "features"), [".tsx"]),
      ...walkFiles(path.join(WEB_ROOT, "shared"), [".tsx"]),
    ];
    const textTags = new Set(["input", "textarea", "Input", "Textarea"]);
    const nonTextInputTypes = new Set([
      "checkbox",
      "radio",
      "range",
      "file",
      "color",
      "number",
      "button",
      "submit",
      "hidden",
    ]);
    const unguarded: string[] = [];

    for (const full of prodTsxFiles) {
      const src = fs.readFileSync(full, "utf8");
      if (!src.includes("onKeyDown")) continue;
      const sf = ts.createSourceFile(full, src, ts.ScriptTarget.Latest, true);
      const namedHandlers = new Map<string, string>();
      const collect = (node: ts.Node) => {
        if (ts.isFunctionDeclaration(node) && node.name) {
          namedHandlers.set(node.name.text, node.getText(sf));
        } else if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name) && node.initializer) {
          namedHandlers.set(node.name.text, node.initializer.getText(sf));
        }
        ts.forEachChild(node, collect);
      };
      collect(sf);

      const visit = (node: ts.Node) => {
        if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
          const tag = node.tagName.getText(sf);
          const typeAttr = node.attributes.properties.find(
            (p): p is ts.JsxAttribute =>
              ts.isJsxAttribute(p) &&
              p.name.getText(sf) === "type" &&
              Boolean(p.initializer && ts.isStringLiteral(p.initializer)),
          );
          const inputType =
            typeAttr?.initializer && ts.isStringLiteral(typeAttr.initializer)
              ? typeAttr.initializer.text
              : "text";
          const wrapsTextField = ts.isJsxOpeningElement(node) && ts.isJsxElement(node.parent) &&
            /<(?:input|textarea|Input|Textarea)\b/.test(node.parent.getText(sf));
          const combobox = node.attributes.properties.some(prop => ts.isJsxAttribute(prop) &&
            prop.name.getText(sf) === "role" && prop.initializer?.getText(sf).includes("combobox"));
          if ((textTags.has(tag) && !nonTextInputTypes.has(inputType)) || wrapsTextField || combobox) {
            for (const prop of node.attributes.properties) {
              if (
                ts.isJsxAttribute(prop) &&
                prop.name.getText(sf) === "onKeyDown" &&
                prop.initializer &&
                ts.isJsxExpression(prop.initializer) &&
                prop.initializer.expression
              ) {
                const expr = prop.initializer.expression;
                let bodyText = expr.getText(sf);
                if (ts.isIdentifier(expr) && namedHandlers.has(expr.text)) {
                  bodyText = namedHandlers.get(expr.text)!;
                }
                if (/["']Enter["']/.test(bodyText) && !/isComposing|isImeComposing|229/.test(bodyText)) {
                  const { line } = sf.getLineAndCharacterOfPosition(prop.getStart(sf));
                  const rel = path.relative(WEB_ROOT, full).replace(/\\/g, "/");
                  unguarded.push(`${rel}:${line + 1} <${tag}>`);
                }
              }
            }
          }
        }
        ts.forEachChild(node, visit);
      };
      visit(sf);
    }

    expect(unguarded).toEqual([]);
  });

  it("R24-MED-04 keeps retired destinations out of navigation and help", () => {
    const retiredPaths = ["/settings/labs", "/space/mcp", "/space/cli-apps", "/learning/gongkao"];
    for (const file of ["lib/space-items.ts", "lib/feature-help-content.ts", "components/chat/space/ChatSpaceMenu.tsx"]) {
      const source = fs.readFileSync(path.join(WEB_ROOT, file), "utf8");
      for (const retiredPath of retiredPaths) expect(source, file).not.toContain(retiredPath);
    }
  });
});

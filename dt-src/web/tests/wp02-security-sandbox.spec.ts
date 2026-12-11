import { describe, expect, it } from "vitest";
import { rehypeSafeHtml } from "../lib/rehype-safe-html";
import {
  buildSandboxIframeHtml,
  DEFAULT_PYODIDE_INDEX_URL,
  getPyodideIndexUrl,
  isAllowedPyodideIndexUrl,
  setPyodideIndexUrl,
} from "../lib/pyodide-sandbox";

describe("WP-02 Frontend Security Hardening", () => {
  it("rehypeSafeHtml strips script, iframe, svg, event handlers, style, and javascript: URIs at AST level", () => {
    const tree: any = {
      type: "root",
      children: [
        { type: "element", tagName: "script", properties: {}, children: [{ type: "text", value: "alert(1)" }] },
        { type: "element", tagName: "svg", properties: { onLoad: "alert(2)" }, children: [] },
        { type: "element", tagName: "iframe", properties: { src: "https://evil.example" }, children: [] },
        {
          type: "element",
          tagName: "a",
          properties: {
            href: "  JaVa\nScRiPt:alert(3)",
            onClick: "alert(4)",
            style: "background:url(javascript:alert(5))",
            title: "safe title",
          },
          children: [{ type: "text", value: "click" }],
        },
        {
          type: "element",
          tagName: "img",
          properties: {
            src: "data:image/svg+xml;base64,PHN2Zz4=",
            onError: "alert(6)",
            alt: "diagram",
          },
          children: [],
        },
        {
          type: "element",
          tagName: "a",
          properties: { href: "https://example.org/doc", target: "_blank" },
          children: [{ type: "text", value: "ok" }],
        },
      ],
    };

    rehypeSafeHtml()(tree);

    expect(tree.children).toHaveLength(3);
    const badLink = tree.children[0];
    expect(badLink.tagName).toBe("a");
    expect(badLink.properties.href).toBeUndefined();
    expect(badLink.properties.onClick).toBeUndefined();
    expect(badLink.properties.style).toBeUndefined();
    expect(badLink.properties.title).toBe("safe title");

    const badImg = tree.children[1];
    expect(badImg.properties.src).toBeUndefined();
    expect(badImg.properties.onError).toBeUndefined();
    expect(badImg.properties.alt).toBe("diagram");

    const goodLink = tree.children[2];
    expect(goodLink.properties.href).toBe("https://example.org/doc");
    expect(goodLink.properties.rel).toBe("noopener noreferrer");
  });

  it("pyodide-sandbox enforces HTTPS mirror allowlist and builds opaque-origin CSP iframe", () => {
    expect(isAllowedPyodideIndexUrl("https://cdn.jsdelivr.net/pyodide/v0.27.5/full/")).toBe(true);
    expect(isAllowedPyodideIndexUrl("https://registry.npmmirror.com/pyodide/")).toBe(true);
    expect(isAllowedPyodideIndexUrl("http://cdn.jsdelivr.net/pyodide/v0.27.5/full/")).toBe(false);
    expect(isAllowedPyodideIndexUrl("https://evil.attacker.example/pyodide/")).toBe(false);
    expect(isAllowedPyodideIndexUrl("javascript:alert(1)")).toBe(false);

    // Untrusted localStorage override falls back safely to DEFAULT_PYODIDE_INDEX_URL
    window.localStorage.setItem("tarn.pyodide.indexUrl", "http://evil.attacker.example/p/");
    expect(getPyodideIndexUrl()).toBe(DEFAULT_PYODIDE_INDEX_URL);
    expect(setPyodideIndexUrl("https://evil.attacker.example/p/")).toBe(DEFAULT_PYODIDE_INDEX_URL);

    const html = buildSandboxIframeHtml(DEFAULT_PYODIDE_INDEX_URL, "chan-test-1");
    expect(html).toContain("Content-Security-Policy");
    expect(html).toContain("connect-src https://cdn.jsdelivr.net");
    expect(html).not.toContain("allow-same-origin");
  });
});

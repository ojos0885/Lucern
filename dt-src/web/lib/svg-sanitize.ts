/**
 * Standalone DOMPurify-backed SVG sanitizer and ID scoper.
 *
 * Extracted out of `VisualizationViewer.tsx` so lightweight surfaces (Math Lab,
 * Pyodide Lab, Lab snapshots, Notes) can safely sanitize inline SVGs without
 * pulling Chart.js, Mermaid, or GeoGebra into their route bundles.
 */

import createDOMPurify from "dompurify";

const SVG_NAMESPACE = "http://www.w3.org/2000/svg";
const DEFAULT_MAX_SVG_BYTES = 131_072;

const PRESENTATION_ATTRS = [
  "fill",
  "stroke",
  "color",
  "opacity",
  "fill-opacity",
  "stroke-opacity",
  "stroke-width",
  "stroke-linecap",
  "stroke-linejoin",
  "stroke-dasharray",
  "stroke-dashoffset",
  "fill-rule",
  "font-family",
  "font-weight",
  "font-size",
  "font-style",
  "text-anchor",
  "dominant-baseline",
] as const;

const LOCAL_PAINT_RE = /^url\(\s*(['"]?)#[\w.:-]+\1\s*\)$/i;
const SAFE_COLOR_RE =
  /^(?:#[a-f0-9]{3,8}|[a-z]+|(?:rgb|rgba|hsl|hsla)\([0-9.+,%/\s-]+\)|var\(--[\w-]+\))$/i;

// Per-page sequence used to scope SVG ids so multiple inline SVGs never collide.
let svgScopeSeq = 0;

export interface SanitizeSvgOptions {
  /** Maximum accepted raw byte length (UTF-8). Defaults to 128 KiB. */
  maxBytes?: number;
}

function utf8ByteLength(text: string): number {
  if (typeof TextEncoder !== "undefined") {
    return new TextEncoder().encode(text).length;
  }
  return text.length * 2;
}

/**
 * Sanitize an inline SVG string using DOMParser + DOMPurify SVG profile,
 * blocking scripts, foreignObject, SMIL animations, external URIs, and
 * unsafe data URIs, while scoping internal `id` / `url(#id)` references.
 */
export function sanitizeSvg(raw: string, options?: SanitizeSvgOptions): string {
  if (typeof window === "undefined" || typeof DOMParser === "undefined") {
    return "";
  }
  const trimmed = String(raw ?? "").trim();
  if (!trimmed) return "";

  const maxBytes = options?.maxBytes ?? DEFAULT_MAX_SVG_BYTES;
  if (utf8ByteLength(trimmed) > maxBytes) {
    return "";
  }

  const parser = new DOMParser();
  let doc = parser.parseFromString(trimmed, "image/svg+xml");
  if (doc.documentElement.localName !== "svg" || doc.querySelector("parsererror")) {
    return "";
  }

  if (!doc.documentElement.namespaceURI && !doc.documentElement.hasAttribute("xmlns")) {
    // Standalone snippets often omit the namespace that inline HTML supplies.
    const xml = doc.documentElement.outerHTML.replace(
      /^<svg(?=[\s/>])/,
      `<svg xmlns="${SVG_NAMESPACE}"`,
    );
    doc = parser.parseFromString(xml, "image/svg+xml");
  }
  if (doc.documentElement.namespaceURI !== SVG_NAMESPACE) {
    return "";
  }

  // Promote safe presentation properties from inline `style="..."` before
  // DOMPurify strips the `style` attribute wholesale.
  for (const el of doc.querySelectorAll<SVGElement>("[style]")) {
    for (const name of PRESENTATION_ATTRS) {
      const value = el.style?.getPropertyValue(name);
      if (value) {
        el.setAttribute(name, value);
      }
    }
  }

  const DOMPurify = createDOMPurify(window);
  DOMPurify.addHook("uponSanitizeAttribute", (element, attr) => {
    const name = attr.attrName.toLowerCase();
    const value = attr.attrValue.trim();
    if (name === "href" || name.endsWith(":href")) {
      const localId = /^#[^\s]+$/.test(value);
      const rasterImage =
        element.localName === "image" &&
        /^data:image\/(?:png|jpeg|gif|webp);base64,[a-z0-9+/=]+$/i.test(value);
      attr.keepAttr = localId || rasterImage;
    } else if (name === "fill" || name === "stroke" || name === "color") {
      attr.keepAttr = SAFE_COLOR_RE.test(value) || LOCAL_PAINT_RE.test(value);
    } else if (
      name === "filter" ||
      name === "clip-path" ||
      name === "mask" ||
      name === "marker-start" ||
      name === "marker-mid" ||
      name === "marker-end"
    ) {
      attr.keepAttr = value === "none" || LOCAL_PAINT_RE.test(value);
    }
  });

  let fragment: DocumentFragment;
  try {
    fragment = DOMPurify.sanitize(doc.documentElement, {
      USE_PROFILES: { svg: true, svgFilters: true },
      FORBID_TAGS: [
        "script",
        "style",
        "foreignObject",
        "iframe",
        "object",
        "embed",
        "animate",
        "animateMotion",
        "animateTransform",
        "set",
        "feImage",
      ],
      FORBID_ATTR: ["style", "cursor"],
      RETURN_DOM_FRAGMENT: true,
    });
  } finally {
    DOMPurify.removeAllHooks();
  }

  const root = fragment.firstElementChild;
  if (!root || root.localName !== "svg") {
    return "";
  }

  // Scope ids so multiple inline SVGs on one page never collide on markers,
  // clipPaths, or gradients.
  const ids = new Set<string>();
  root.querySelectorAll("[id]").forEach((el) => {
    const id = el.getAttribute("id");
    if (id) ids.add(id);
  });

  if (ids.size > 0) {
    const prefix = `dtsvg${svgScopeSeq++}-`;
    const rescope = (el: Element) => {
      const ownId = el.getAttribute("id");
      if (ownId && ids.has(ownId)) {
        el.setAttribute("id", prefix + ownId);
      }
      for (const attr of Array.from(el.attributes)) {
        const lname = attr.name.toLowerCase();
        let next = attr.value.replace(
          /url\(\s*(['"]?)#([^)'"\s]+)\1\s*\)/g,
          (match, quote: string, id: string) =>
            ids.has(id) ? `url(${quote}#${prefix}${id}${quote})` : match,
        );
        if (
          (lname === "href" || lname.endsWith(":href")) &&
          next.charAt(0) === "#" &&
          ids.has(next.slice(1))
        ) {
          next = `#${prefix}${next.slice(1)}`;
        } else if (lname === "aria-labelledby" || lname === "aria-describedby") {
          next = next
            .split(/\s+/)
            .map((token) => (ids.has(token) ? prefix + token : token))
            .join(" ");
        }
        if (next !== attr.value) {
          el.setAttribute(attr.name, next);
        }
      }
      Array.from(el.children).forEach((child) => rescope(child));
    };
    rescope(root);
  }

  return root.outerHTML;
}

/**
 * Split a raw string containing multiple concatenated `<svg>...</svg>` blocks
 * so each figure can be sanitized and ID-scoped independently.
 */
export function splitSvgBlocks(raw: string): string[] {
  const trimmed = String(raw ?? "").trim();
  const blocks = trimmed.match(/<svg[\s\S]*?<\/svg>/gi);
  return blocks && blocks.length > 0 ? blocks : [trimmed];
}

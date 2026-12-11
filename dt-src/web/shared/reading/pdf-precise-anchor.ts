/**
 * Site-wide unified PDF precise anchor protocol (`PdfPreciseAnchor`).
 *
 * Pure 0-import leaf module: NEVER import external packages or internal `@/`
 * modules here so `.dependency-cruiser.cjs` keeps `shared/` dependency-free.
 */

export type NormBbox01 = [number, number, number, number];

export type PdfPreciseAnchorSourceKind =
  | "mineru_middle"
  | "pdf_text_layer"
  | "user_selection"
  | "locator_only";

export interface PdfPreciseAnchor {
  schema_version: 1;
  anchor_id?: string;
  /** Content workspace (`dt_workspace`; `""` = General, NEVER `"default"`). */
  content_workspace_id: string;
  /** Reading collection route segment `/learning/reading/[workspaceId]`. */
  reading_collection_id: string;
  material_id: string;
  /** Full 64-char SHA-256 or 16-char prefix. */
  sha256: string;
  page_1based: number;
  /** Visual bounding box strictly normalized to `[0..1]`. */
  bbox_norm: NormBbox01 | null;
  /** Optional multi-box extension (reserved for multi-line/table spans). */
  bboxes?: NormBbox01[];
  /** `sha256(normalize_ws(fallback_quote))[:16]` */
  quote_hash: string;
  /** Hard-truncated to `<= 200` chars. */
  fallback_quote: string;
  source_kind?: PdfPreciseAnchorSourceKind;
}

const MAX_FALLBACK_QUOTE_LEN = 200;

/** Normalize workspace ID across backend `"default"` and frontend `""` for General. */
export function normalizeWorkspaceId(id?: string | null): string {
  const trimmed = typeof id === "string" ? id.trim() : "";
  if (!trimmed || trimmed === "default") return "";
  return trimmed;
}

/** Clamp a fallback quote to `<= 200` characters. */
export function clampFallbackQuote(
  quote: string | null | undefined,
  maxLen = MAX_FALLBACK_QUOTE_LEN,
): string {
  const clean = typeof quote === "string" ? quote.trim() : "";
  if (!clean || maxLen <= 0) return "";
  return clean.slice(0, maxLen);
}

/**
 * Normalize an incoming `[x0, y0, x1, y1]` box (either `[0..1]` or `0..1000`)
 * to canonical `[0..1]`, sorting edges and rejecting degenerate/non-finite boxes.
 */
export function normalizeBboxTo01(
  bbox: readonly number[] | null | undefined,
): NormBbox01 | null {
  if (!Array.isArray(bbox) || bbox.length !== 4) return null;
  const nums = bbox.map((v) => Number(v));
  if (nums.some((n) => !Number.isFinite(n))) return null;

  let x0 = Math.min(nums[0], nums[2]);
  let y0 = Math.min(nums[1], nums[3]);
  let x1 = Math.max(nums[0], nums[2]);
  let y1 = Math.max(nums[1], nums[3]);

  const maxCoord = Math.max(x1, y1);
  if (maxCoord > 1.001) {
    if (x0 < -1 || y0 < -1 || x1 > 1001 || y1 > 1001) return null;
    x0 /= 1000;
    y0 /= 1000;
    x1 /= 1000;
    y1 /= 1000;
  } else if (x0 < -0.001 || y0 < -0.001 || x1 > 1.001 || y1 > 1.001) {
    return null;
  }

  x0 = Math.max(0, Math.min(1, x0));
  y0 = Math.max(0, Math.min(1, y0));
  x1 = Math.max(0, Math.min(1, x1));
  y1 = Math.max(0, Math.min(1, y1));

  if (x1 - x0 <= 1e-6 || y1 - y0 <= 1e-6) return null;
  return [x0, y0, x1, y1];
}

/**
 * Convert a `[0..1]` (or already `0..1000`) bbox to `0..1000` grid coordinates
 * expected by `PdfDocumentView` when `bboxSpace === "normalised"`.
 */
export function normalizeBboxTo1000(
  bbox: NormBbox01 | readonly number[] | null | undefined,
): [number, number, number, number] | null {
  const norm = normalizeBboxTo01(bbox);
  if (!norm) return null;
  return [
    Math.max(0, Math.min(1000, norm[0] * 1000)),
    Math.max(0, Math.min(1000, norm[1] * 1000)),
    Math.max(0, Math.min(1000, norm[2] * 1000)),
    Math.max(0, Math.min(1000, norm[3] * 1000)),
  ];
}

// Compact pure-JS SHA-256 fallback for environments without `crypto.subtle`
// (e.g. non-HTTPS origins or restricted test contexts).
const SHA256_K = new Uint32Array([
  0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1,
  0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
  0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786,
  0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
  0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147,
  0x06ca6351, 0x14292967, 0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
  0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b,
  0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
  0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a,
  0x5b9cca4f, 0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
  0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
]);

function sha256HexSync(bytes: Uint8Array): string {
  const h = new Uint32Array([
    0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
    0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
  ]);
  const bitLen = bytes.length * 8;
  const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
  const buf = new Uint8Array(paddedLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const view = new DataView(buf.buffer);
  view.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  view.setUint32(paddedLen - 4, bitLen >>> 0, false);

  const w = new Uint32Array(64);
  const rotr = (x: number, n: number) => (x >>> n) | (x << (32 - n));

  for (let offset = 0; offset < paddedLen; offset += 64) {
    for (let i = 0; i < 16; i += 1) {
      w[i] = view.getUint32(offset + i * 4, false);
    }
    for (let i = 16; i < 64; i += 1) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = (w[i - 16] + s0 + w[i - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let i = 0; i < 64; i += 1) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (hh + S1 + ch + SHA256_K[i] + w[i]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      hh = g;
      g = f;
      f = e;
      e = (d + temp1) >>> 0;
      d = c;
      c = b;
      b = a;
      a = (temp1 + temp2) >>> 0;
    }
    h[0] = (h[0] + a) >>> 0;
    h[1] = (h[1] + b) >>> 0;
    h[2] = (h[2] + c) >>> 0;
    h[3] = (h[3] + d) >>> 0;
    h[4] = (h[4] + e) >>> 0;
    h[5] = (h[5] + f) >>> 0;
    h[6] = (h[6] + g) >>> 0;
    h[7] = (h[7] + hh) >>> 0;
  }

  let out = "";
  for (let i = 0; i < h.length; i += 1) {
    out += h[i].toString(16).padStart(8, "0");
  }
  return out;
}

function encodeUtf8(value: string): Uint8Array {
  if (typeof TextEncoder !== "undefined") {
    return new TextEncoder().encode(value);
  }
  const encoded = unescape(encodeURIComponent(value));
  const out = new Uint8Array(encoded.length);
  for (let i = 0; i < encoded.length; i += 1) {
    out[i] = encoded.charCodeAt(i);
  }
  return out;
}

function decodeUtf8(bytes: Uint8Array): string {
  if (typeof TextDecoder !== "undefined") {
    return new TextDecoder().decode(bytes);
  }
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  return decodeURIComponent(escape(binary));
}

function toBase64Url(bytes: Uint8Array): string {
  let binary = "";
  for (let i = 0; i < bytes.length; i += 1) {
    binary += String.fromCharCode(bytes[i]);
  }
  const b64 =
    typeof btoa === "function"
      ? btoa(binary)
      : Buffer.from(bytes).toString("base64");
  return b64.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/g, "");
}

function fromBase64Url(token: string): Uint8Array | null {
  try {
    const padded =
      token.replace(/-/g, "+").replace(/_/g, "/") +
      "=".repeat((4 - (token.length % 4)) % 4);
    if (typeof atob === "function") {
      const binary = atob(padded);
      const out = new Uint8Array(binary.length);
      for (let i = 0; i < binary.length; i += 1) {
        out[i] = binary.charCodeAt(i);
      }
      return out;
    }
    return new Uint8Array(Buffer.from(padded, "base64"));
  } catch {
    return null;
  }
}

/** Compute 16-char SHA-256 prefix over whitespace-normalized quote text. */
export async function computeQuoteHash(quote: string): Promise<string> {
  const normalized = (quote ?? "").replace(/\s+/g, " ").trim();
  const bytes = encodeUtf8(normalized);
  const subtle = globalThis.crypto?.subtle;
  if (subtle) {
    try {
      const copy = new Uint8Array(bytes.byteLength);
      copy.set(bytes);
      const digest = await subtle.digest("SHA-256", copy);
      const hex = Array.from(new Uint8Array(digest))
        .map((b) => b.toString(16).padStart(2, "0"))
        .join("");
      return hex.slice(0, 16);
    } catch {
      // Fall through to pure-JS SHA-256.
    }
  }
  return sha256HexSync(bytes).slice(0, 16);
}

function canonicalAnchorPayload(anchor: PdfPreciseAnchor): PdfPreciseAnchor {
  const page = Math.max(1, Math.floor(Number(anchor.page_1based) || 1));
  const bboxNorm = normalizeBboxTo01(anchor.bbox_norm);
  const bboxes = Array.isArray(anchor.bboxes)
    ? anchor.bboxes
        .map((item) => normalizeBboxTo01(item))
        .filter((item): item is NormBbox01 => item !== null)
    : undefined;
  return {
    schema_version: 1,
    ...(anchor.anchor_id ? { anchor_id: String(anchor.anchor_id) } : {}),
    content_workspace_id: normalizeWorkspaceId(anchor.content_workspace_id),
    reading_collection_id:
      typeof anchor.reading_collection_id === "string"
        ? anchor.reading_collection_id.trim()
        : "",
    material_id:
      typeof anchor.material_id === "string" ? anchor.material_id.trim() : "",
    sha256: typeof anchor.sha256 === "string" ? anchor.sha256.trim() : "",
    page_1based: page,
    bbox_norm: bboxNorm,
    ...(bboxes && bboxes.length ? { bboxes } : {}),
    quote_hash:
      typeof anchor.quote_hash === "string" ? anchor.quote_hash.trim() : "",
    fallback_quote: clampFallbackQuote(anchor.fallback_quote),
    ...(anchor.source_kind ? { source_kind: anchor.source_kind } : {}),
  };
}

/** Serialize an anchor to canonical markdown `[p.N](#dt-anchor=<base64url>)`. */
export function serializeAnchorFragment(anchor: PdfPreciseAnchor): string {
  const payload = canonicalAnchorPayload(anchor);
  const encoded = toBase64Url(encodeUtf8(JSON.stringify(payload)));
  return `[p.${payload.page_1based}](#dt-anchor=${encoded})`;
}

/** Serialize an anchor to a `lucern://anchor/<base64url>` deep-link URI. */
export function serializeAnchorUri(anchor: PdfPreciseAnchor): string {
  const payload = canonicalAnchorPayload(anchor);
  const encoded = toBase64Url(encodeUtf8(JSON.stringify(payload)));
  return `lucern://anchor/${encoded}`;
}

const VALID_SOURCE_KINDS = new Set<PdfPreciseAnchorSourceKind>([
  "mineru_middle",
  "pdf_text_layer",
  "user_selection",
  "locator_only",
]);

/**
 * Parse a markdown fragment `[p.N](#dt-anchor=...)`, hash `#dt-anchor=...`,
 * `lucern://anchor/...`, or raw base64url payload into a normalized `PdfPreciseAnchor`.
 */
export function parseAnchorFragment(
  fragmentOrHref: string,
): PdfPreciseAnchor | null {
  const raw = typeof fragmentOrHref === "string" ? fragmentOrHref.trim() : "";
  if (!raw) return null;

  let token = raw;
  const hashMatch = raw.match(/#dt-anchor=([A-Za-z0-9_-]+)/);
  if (hashMatch) {
    token = hashMatch[1];
  } else if (raw.startsWith("dt-anchor=")) {
    token = raw.slice("dt-anchor=".length).trim();
  } else if (raw.startsWith("lucern://anchor/")) {
    token = raw.slice("lucern://anchor/".length).trim();
  }
  if (!/^[A-Za-z0-9_-]+$/.test(token)) return null;

  const bytes = fromBase64Url(token);
  if (!bytes) return null;

  let parsed: Record<string, unknown>;
  try {
    const obj = JSON.parse(decodeUtf8(bytes));
    if (!obj || typeof obj !== "object" || Array.isArray(obj)) return null;
    parsed = obj as Record<string, unknown>;
  } catch {
    return null;
  }

  if (parsed.schema_version !== undefined && parsed.schema_version !== 1) {
    return null;
  }

  const materialId =
    typeof parsed.material_id === "string" ? parsed.material_id.trim() : "";
  const page = Number(parsed.page_1based);
  if (!materialId || !Number.isFinite(page) || page < 1) {
    return null;
  }

  const rawContentWs =
    typeof parsed.content_workspace_id === "string"
      ? parsed.content_workspace_id
      : typeof parsed.reading_workspace_id === "string"
        ? parsed.reading_workspace_id
        : "";

  const bboxes = Array.isArray(parsed.bboxes)
    ? parsed.bboxes
        .map((box) =>
          Array.isArray(box) ? normalizeBboxTo01(box as number[]) : null,
        )
        .filter((box): box is NormBbox01 => box !== null)
    : undefined;

  const sourceKind =
    typeof parsed.source_kind === "string" &&
    VALID_SOURCE_KINDS.has(parsed.source_kind as PdfPreciseAnchorSourceKind)
      ? (parsed.source_kind as PdfPreciseAnchorSourceKind)
      : undefined;

  return {
    schema_version: 1,
    ...(typeof parsed.anchor_id === "string" && parsed.anchor_id.trim()
      ? { anchor_id: parsed.anchor_id.trim() }
      : {}),
    content_workspace_id: normalizeWorkspaceId(rawContentWs),
    reading_collection_id:
      typeof parsed.reading_collection_id === "string"
        ? parsed.reading_collection_id.trim()
        : "",
    material_id: materialId,
    sha256: typeof parsed.sha256 === "string" ? parsed.sha256.trim() : "",
    page_1based: Math.floor(page),
    bbox_norm: Array.isArray(parsed.bbox_norm)
      ? normalizeBboxTo01(parsed.bbox_norm as number[])
      : null,
    ...(bboxes && bboxes.length ? { bboxes } : {}),
    quote_hash:
      typeof parsed.quote_hash === "string" ? parsed.quote_hash.trim() : "",
    fallback_quote: clampFallbackQuote(
      typeof parsed.fallback_quote === "string" ? parsed.fallback_quote : "",
    ),
    ...(sourceKind ? { source_kind: sourceKind } : {}),
  };
}

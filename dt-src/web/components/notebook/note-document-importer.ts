"use client";

import { apiFetch, apiUrl } from "@/lib/api";

export const NOTE_IMPORT_ACCEPT = ".md,.markdown,.docx,.pdf";
export const MAX_NOTE_IMPORT_BYTES = 25 * 1024 * 1024;
const MAX_DOCX_XML_BYTES = 16 * 1024 * 1024;
const MAX_DOCX_ENTRIES = 500;
const WINDOWS_DRIVE_RE = /^[A-Za-z]:/;

export type NoteImportErrorCode =
  | "unsupported_format"
  | "too_large"
  | "empty_text_layer"
  | "empty_document"
  | "invalid_archive";

export class NoteImportClientError extends Error {
  readonly code: NoteImportErrorCode;

  constructor(code: NoteImportErrorCode, message: string) {
    super(message);
    this.name = "NoteImportClientError";
    this.code = code;
  }
}

export interface ParsedNoteImportResult {
  title: string;
  markdown: string;
  sourceFormat: "markdown" | "docx" | "pdf";
  sourceFilename: string;
  pageCount?: number;
}

function deriveTitle(markdown: string, filename: string): string {
  for (const rawLine of markdown.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;
    if (line.startsWith("#")) {
      const heading = line.replace(/^#+\s*/, "").trim();
      if (heading) return heading.slice(0, 120);
    }
    break;
  }
  const base = filename.replace(/\.[^.]+$/, "").trim();
  return (base || "Imported Note").slice(0, 120);
}

function readUint16LE(view: DataView, offset: number): number {
  return view.getUint16(offset, true);
}

function readUint32LE(view: DataView, offset: number): number {
  return view.getUint32(offset, true);
}

async function inflateRawBytes(compressed: Uint8Array): Promise<Uint8Array> {
  if (typeof DecompressionStream === "undefined") {
    throw new NoteImportClientError(
      "invalid_archive",
      "DecompressionStream is unavailable in this browser environment.",
    );
  }
  const stream = new DecompressionStream("deflate-raw");
  const writer = stream.writable.getWriter();
  const copy = new Uint8Array(compressed.byteLength);
  copy.set(compressed);
  // Swallow write/close rejections on the writer side so corrupt streams surface
  // through reader.read() instead of producing an unhandled promise rejection.
  const writePromise = writer.write(copy).then(() => writer.close()).catch(() => undefined);
  const reader = stream.readable.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      if (value) {
        total += value.byteLength;
        if (total > MAX_DOCX_XML_BYTES) {
          await reader.cancel().catch(() => undefined);
          throw new NoteImportClientError(
            "too_large",
            "Expanded DOCX XML exceeds safe size limit.",
          );
        }
        chunks.push(value);
      }
    }
  } catch (err) {
    if (err instanceof NoteImportClientError) throw err;
    throw new NoteImportClientError(
      "invalid_archive",
      "Corrupt or unsupported compressed DOCX entry.",
    );
  } finally {
    await writePromise;
  }
  const out = new Uint8Array(total);
  let offset = 0;
  for (const chunk of chunks) {
    out.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return out;
}

/** Locate and extract `word/document.xml` from a standard ZIP/DOCX buffer safely. */
export async function extractZipEntryBytes(
  buffer: ArrayBuffer,
  targetEntryName: string,
): Promise<Uint8Array | null> {
  const bytes = new Uint8Array(buffer);
  if (bytes.length < 22) {
    throw new NoteImportClientError("invalid_archive", "Invalid DOCX ZIP archive.");
  }
  const view = new DataView(buffer);
  const decoder = new TextDecoder("utf-8");

  // Locate End of Central Directory (0x06054b50) from the tail, verifying
  // the declared comment length reaches EOF so comment bytes cannot spoof EOCD.
  const minOffset = Math.max(0, bytes.length - 65557);
  let eocdOffset = -1;
  for (let pos = bytes.length - 22; pos >= minOffset; pos -= 1) {
    if (
      readUint32LE(view, pos) === 0x06054b50 &&
      pos + 22 + readUint16LE(view, pos + 20) === bytes.length
    ) {
      eocdOffset = pos;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new NoteImportClientError("invalid_archive", "Invalid DOCX ZIP archive.");
  }

  const entryCount = readUint16LE(view, eocdOffset + 10);
  if (entryCount > MAX_DOCX_ENTRIES) {
    throw new NoteImportClientError("too_large", "DOCX archive exceeds maximum entry limit.");
  }
  const cdOffset = readUint32LE(view, eocdOffset + 16);
  let cursor = cdOffset;
  const normalizedTarget = targetEntryName.replace(/\\/g, "/").replace(/^\.\//, "");
  const lowerTarget = normalizedTarget.toLowerCase();

  let matched:
    | {
        compressionMethod: number;
        compressedSize: number;
        uncompressedSize: number;
        localHeaderOffset: number;
      }
    | null = null;

  // Validate EVERY central-directory entry before extracting so a Zip Slip entry
  // appearing after `word/document.xml` can never slip past validation.
  for (let i = 0; i < entryCount; i += 1) {
    if (cursor + 46 > bytes.length || readUint32LE(view, cursor) !== 0x02014b50) {
      throw new NoteImportClientError("invalid_archive", "Corrupt DOCX central directory.");
    }
    const compressionMethod = readUint16LE(view, cursor + 10);
    const compressedSize = readUint32LE(view, cursor + 20);
    const uncompressedSize = readUint32LE(view, cursor + 24);
    const nameLen = readUint16LE(view, cursor + 28);
    const extraLen = readUint16LE(view, cursor + 30);
    const commentLen = readUint16LE(view, cursor + 32);
    const externalAttr = readUint32LE(view, cursor + 38);
    const localHeaderOffset = readUint32LE(view, cursor + 42);
    if (cursor + 46 + nameLen + extraLen + commentLen > bytes.length) {
      throw new NoteImportClientError("invalid_archive", "Truncated DOCX central directory.");
    }
    const unixMode = (externalAttr >>> 16) & 0xffff;
    if ((unixMode & 0o170000) === 0o120000) {
      throw new NoteImportClientError(
        "invalid_archive",
        "DOCX archive contains symbolic link entry.",
      );
    }
    const rawName = decoder.decode(bytes.subarray(cursor + 46, cursor + 46 + nameLen));
    cursor += 46 + nameLen + extraLen + commentLen;

    const normalizedName = rawName.replace(/\\/g, "/");
    if (
      normalizedName.includes("\0") ||
      normalizedName.startsWith("/") ||
      WINDOWS_DRIVE_RE.test(normalizedName) ||
      normalizedName.split("/").includes("..")
    ) {
      throw new NoteImportClientError(
        "invalid_archive",
        "DOCX archive contains unsafe path traversal entry.",
      );
    }

    const cleanedName = normalizedName.replace(/^\.\//, "");
    if (
      cleanedName === normalizedTarget ||
      (!matched && cleanedName.toLowerCase() === lowerTarget)
    ) {
      matched = {
        compressionMethod,
        compressedSize,
        uncompressedSize,
        localHeaderOffset,
      };
    }
  }

  if (!matched) return null;
  if (matched.uncompressedSize > MAX_DOCX_XML_BYTES) {
    throw new NoteImportClientError("too_large", "DOCX entry exceeds size ceiling.");
  }
  if (
    matched.localHeaderOffset + 30 > bytes.length ||
    readUint32LE(view, matched.localHeaderOffset) !== 0x04034b50
  ) {
    throw new NoteImportClientError("invalid_archive", "Corrupt DOCX local file header.");
  }
  const localNameLen = readUint16LE(view, matched.localHeaderOffset + 26);
  const localExtraLen = readUint16LE(view, matched.localHeaderOffset + 28);
  const dataStart = matched.localHeaderOffset + 30 + localNameLen + localExtraLen;
  if (dataStart > bytes.length || dataStart + matched.compressedSize > bytes.length) {
    throw new NoteImportClientError("invalid_archive", "Truncated DOCX entry payload.");
  }
  const slice = bytes.subarray(dataStart, dataStart + matched.compressedSize);

  if (matched.compressionMethod === 0) {
    if (slice.byteLength > MAX_DOCX_XML_BYTES) {
      throw new NoteImportClientError("too_large", "DOCX entry exceeds size ceiling.");
    }
    return slice;
  }
  if (matched.compressionMethod === 8) {
    return inflateRawBytes(slice);
  }
  throw new NoteImportClientError(
    "invalid_archive",
    `Unsupported DOCX compression method: ${matched.compressionMethod}`,
  );
}

function localName(node: Element): string {
  return (node.localName || node.tagName.split(":").pop() || "").toLowerCase();
}

function childElements(parent: Element, name?: string): Element[] {
  const out: Element[] = [];
  for (let i = 0; i < parent.childNodes.length; i += 1) {
    const child = parent.childNodes[i];
    if (child.nodeType !== 1) continue;
    const elem = child as Element;
    if (!name || localName(elem) === name) {
      out.push(elem);
    }
  }
  return out;
}

function attrVal(elem: Element, name: string): string {
  return (
    elem.getAttribute(`w:${name}`) ??
    elem.getAttribute(name) ??
    ""
  ).trim();
}

function extractRunMarkdown(run: Element): string {
  let text = "";
  for (const child of childElements(run)) {
    const name = localName(child);
    if (name === "t") text += child.textContent ?? "";
    else if (name === "tab") text += "    ";
    else if (name === "br" || name === "cr") text += "\n";
  }
  if (!text.trim()) return text;
  const rpr = childElements(run, "rpr")[0];
  let bold = false;
  let italic = false;
  if (rpr) {
    const b = childElements(rpr, "b")[0];
    const i = childElements(rpr, "i")[0];
    if (b && !["0", "false", "off", "none"].includes(attrVal(b, "val").toLowerCase())) {
      bold = true;
    }
    if (i && !["0", "false", "off", "none"].includes(attrVal(i, "val").toLowerCase())) {
      italic = true;
    }
  }
  if (!bold && !italic) return text;
  return text
    .split("\n")
    .map((segment) => {
      if (!segment.trim()) return segment;
      const match = /^([ \t]*)(.*?)([ \t]*)$/.exec(segment);
      const lead = match?.[1] ?? "";
      const core = match?.[2] ?? segment.trim();
      const tail = match?.[3] ?? "";
      const styled =
        bold && italic ? `***${core}***` : bold ? `**${core}**` : `*${core}*`;
      return `${lead}${styled}${tail}`;
    })
    .join("\n");
}

function extractParagraphMarkdown(para: Element): string {
  const ppr = childElements(para, "ppr")[0];
  let styleVal = "";
  let isList = false;
  if (ppr) {
    const pstyle = childElements(ppr, "pstyle")[0];
    if (pstyle) styleVal = attrVal(pstyle, "val");
    if (childElements(ppr, "numpr").length > 0) isList = true;
  }

  let body = "";
  for (const child of childElements(para)) {
    const name = localName(child);
    if (name === "r") {
      body += extractRunMarkdown(child);
    } else if (name === "hyperlink") {
      for (const run of childElements(child, "r")) {
        body += extractRunMarkdown(run);
      }
    }
  }
  const trimmed = body.trim();
  if (!trimmed) return "";

  const lower = styleVal.toLowerCase();
  if (lower === "title") return `# ${trimmed}`;
  if (lower === "subtitle") return `## ${trimmed}`;
  const headingMatch = /^(?:heading|标题)\s*([1-6])$/i.exec(styleVal);
  if (headingMatch) {
    const level = Number(headingMatch[1]);
    return `${"#".repeat(level)} ${trimmed}`;
  }
  if (isList || lower.includes("list")) {
    return `- ${trimmed.replace(/\s*\n\s*/g, " ")}`;
  }
  return trimmed;
}

function extractTableMarkdown(table: Element): string {
  const rows: string[][] = [];
  for (const tr of childElements(table, "tr")) {
    const cells = childElements(tr, "tc").map((tc) =>
      childElements(tc, "p")
        .map((p) =>
          extractParagraphMarkdown(p).replace(/\|/g, "\\|").replace(/\n/g, "<br>"),
        )
        .filter(Boolean)
        .join(" "),
    );
    if (cells.some(Boolean)) rows.push(cells);
  }
  if (!rows.length) return "";
  const cols = Math.max(...rows.map((r) => r.length));
  const padded = rows.map((r) => [...r, ...Array(cols - r.length).fill("")]);
  const header = `| ${padded[0].join(" | ")} |`;
  const sep = `| ${Array(cols).fill("---").join(" | ")} |`;
  const body = padded.slice(1).map((r) => `| ${r.join(" | ")} |`);
  return [header, sep, ...body].join("\n");
}

/** Decode raw DOCX XML bytes safely, handling UTF-8 BOM and UTF-16LE/BE encodings. */
export function decodeDocxXmlBytes(bytes: Uint8Array): string {
  let decoded: string;
  if (bytes.length >= 3 && bytes[0] === 0xef && bytes[1] === 0xbb && bytes[2] === 0xbf) {
    decoded = new TextDecoder("utf-8").decode(bytes.subarray(3));
  } else if (bytes.length >= 2 && bytes[0] === 0xff && bytes[1] === 0xfe) {
    decoded = new TextDecoder("utf-16le").decode(bytes.subarray(2));
  } else if (bytes.length >= 2 && bytes[0] === 0xfe && bytes[1] === 0xff) {
    decoded = new TextDecoder("utf-16be").decode(bytes.subarray(2));
  } else if (
    bytes.length >= 4 &&
    bytes[0] === 0x00 &&
    bytes[1] === 0x3c &&
    bytes[2] === 0x00 &&
    (bytes[3] === 0x3f || bytes[3] === 0x21 || (bytes[3] >= 0x41 && bytes[3] <= 0x7a))
  ) {
    decoded = new TextDecoder("utf-16be").decode(bytes);
  } else if (
    bytes.length >= 4 &&
    bytes[0] === 0x3c &&
    bytes[1] === 0x00 &&
    (bytes[2] === 0x3f || bytes[2] === 0x21 || (bytes[2] >= 0x41 && bytes[2] <= 0x7a)) &&
    bytes[3] === 0x00
  ) {
    decoded = new TextDecoder("utf-16le").decode(bytes);
  } else {
    decoded = new TextDecoder("utf-8").decode(bytes);
  }
  return decoded.replace(/^\uFEFF/, "");
}

/** Convert WordprocessingML `word/document.xml` text safely into Markdown. */
export function extractDocxXmlToMarkdown(xmlText: string): string {
  const cleanedXml = xmlText.replace(/^\uFEFF/, "");
  if (cleanedXml.includes("\0")) {
    throw new NoteImportClientError(
      "invalid_archive",
      "DOCX XML contains unexpected NUL byte.",
    );
  }
  if (/<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST|NOTATION)\b/i.test(cleanedXml)) {
    throw new NoteImportClientError(
      "invalid_archive",
      "DOCX XML contains forbidden DTD or ENTITY declaration.",
    );
  }
  const doc = new DOMParser().parseFromString(cleanedXml, "application/xml");
  if (doc.doctype) {
    throw new NoteImportClientError(
      "invalid_archive",
      "DOCX XML contains forbidden DTD or ENTITY declaration.",
    );
  }
  const parseErr = doc.getElementsByTagName("parsererror");
  if (parseErr.length > 0) {
    throw new NoteImportClientError("invalid_archive", "Malformed DOCX XML content.");
  }
  const root = doc.documentElement;
  const body = root ? childElements(root, "body")[0] ?? root : null;
  if (!body) return "";

  const blocks: string[] = [];
  const collectBlocks = (container: Element) => {
    for (const child of childElements(container)) {
      const name = localName(child);
      if (name === "p") {
        const md = extractParagraphMarkdown(child);
        if (md) blocks.push(md);
      } else if (name === "tbl") {
        const md = extractTableMarkdown(child);
        if (md) blocks.push(md);
      } else if (name === "sdt") {
        const sdtContent = childElements(child, "sdtcontent")[0];
        if (sdtContent) collectBlocks(sdtContent);
      }
    }
  };
  collectBlocks(body);
  return blocks.join("\n\n").trim();
}

async function extractPdfTextLayerMarkdown(
  buffer: ArrayBuffer,
): Promise<{ markdown: string; pageCount: number }> {
  const { loadPdfjs, pdfjsCMapUrl, pdfjsWasmUrl } = await import("@/lib/pdfjs-loader");
  const pdfjs = await loadPdfjs();
  let loadingTask: ReturnType<typeof pdfjs.getDocument> | null = null;
  try {
    loadingTask = pdfjs.getDocument({
      data: new Uint8Array(buffer),
      cMapUrl: pdfjsCMapUrl(),
      cMapPacked: true,
      wasmUrl: pdfjsWasmUrl(),
      disableAutoFetch: true,
      disableStream: true,
    });
    const pdf = await loadingTask.promise;
    const pageCount = pdf.numPages;
    const sections: string[] = [];
    let nonWhitespace = 0;
    const limit = Math.min(pageCount, 300);
    for (let pageNumber = 1; pageNumber <= limit; pageNumber += 1) {
      const page = await pdf.getPage(pageNumber);
      const content = await page.getTextContent();
      const lines: string[] = [];
      let currentLine = "";
      for (const item of content.items) {
        if (!("str" in item) || typeof item.str !== "string") continue;
        if (item.str) {
          currentLine = currentLine ? `${currentLine} ${item.str}` : item.str;
        }
        if ("hasEOL" in item && item.hasEOL) {
          lines.push(currentLine.replace(/[ \t]+/g, " ").trim());
          currentLine = "";
        }
      }
      if (currentLine.trim()) {
        lines.push(currentLine.replace(/[ \t]+/g, " ").trim());
      }
      const text = lines
        .join("\n")
        .replace(/\n{3,}/g, "\n\n")
        .trim();
      nonWhitespace += text.replace(/\s+/g, "").length;
      if (text) {
        sections.push(limit > 1 ? `## Page ${pageNumber}\n\n${text}` : text);
      }
    }
    if (nonWhitespace === 0) {
      throw new NoteImportClientError(
        "empty_text_layer",
        "This PDF has no extractable text layer.",
      );
    }
    return { markdown: sections.join("\n\n").trim(), pageCount };
  } catch (err) {
    if (err instanceof NoteImportClientError) throw err;
    throw new NoteImportClientError(
      "invalid_archive",
      err instanceof Error ? err.message : "Unable to read PDF document.",
    );
  } finally {
    if (loadingTask) {
      await loadingTask.destroy().catch(() => undefined);
    }
  }
}

/** Parse a local `.md`, `.docx`, or text-layer `.pdf` File into an editable note payload. */
export async function parseNoteImportFile(
  file: File,
): Promise<ParsedNoteImportResult> {
  if (file.size > MAX_NOTE_IMPORT_BYTES) {
    throw new NoteImportClientError("too_large", "File exceeds 25 MB limit.");
  }
  const lower = file.name.toLowerCase();

  if (lower.endsWith(".md") || lower.endsWith(".markdown")) {
    const raw =
      typeof file.text === "function"
        ? await file.text()
        : new TextDecoder("utf-8").decode(await file.arrayBuffer());
    const markdown = raw.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").trim();
    if (!markdown) {
      throw new NoteImportClientError("empty_document", "Markdown file is empty.");
    }
    return {
      title: deriveTitle(markdown, file.name),
      markdown,
      sourceFormat: "markdown",
      sourceFilename: file.name,
    };
  }

  if (lower.endsWith(".docx")) {
    const buffer = await file.arrayBuffer();
    const xmlBytes = await extractZipEntryBytes(buffer, "word/document.xml");
    if (!xmlBytes) {
      throw new NoteImportClientError(
        "invalid_archive",
        "DOCX file is missing word/document.xml.",
      );
    }
    const xmlText = decodeDocxXmlBytes(xmlBytes);
    const markdown = extractDocxXmlToMarkdown(xmlText);
    if (!markdown) {
      throw new NoteImportClientError("empty_document", "DOCX contains no readable text.");
    }
    return {
      title: deriveTitle(markdown, file.name),
      markdown,
      sourceFormat: "docx",
      sourceFilename: file.name,
    };
  }

  if (lower.endsWith(".pdf")) {
    const buffer = await file.arrayBuffer();
    const { markdown, pageCount } = await extractPdfTextLayerMarkdown(buffer);
    return {
      title: deriveTitle(markdown, file.name),
      markdown,
      sourceFormat: "pdf",
      sourceFilename: file.name,
      pageCount,
    };
  }

  throw new NoteImportClientError(
    "unsupported_format",
    "Unsupported file format.",
  );
}

export interface SaveImportedNotePayload {
  notebookId: string;
  title: string;
  markdown: string;
  sourceFormat: "markdown" | "docx" | "pdf";
  sourceFilename: string;
}

export interface SaveImportedNoteResult {
  recordId?: string;
}

/** Build a deterministic plain-text summary so local note import never blocks on an LLM call. */
export function buildImportedNoteSummary(
  markdown: string,
  fallbackTitle: string,
): string {
  const plain = markdown
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/^[ \t]*[-*+]\s+/gm, "")
    .replace(/^>\s?/gm, "")
    .replace(/\|/g, " ")
    .replace(/[*_`~]/g, "")
    .replace(/\s+/g, " ")
    .trim();
  const base = plain || fallbackTitle.trim() || "Imported note";
  return base.length > 180 ? `${base.slice(0, 179).trimEnd()}…` : base;
}

/** Persist an imported editable document page into the selected notebook. */
export async function saveImportedNoteRecord(
  payload: SaveImportedNotePayload,
): Promise<SaveImportedNoteResult> {
  const summary = buildImportedNoteSummary(payload.markdown, payload.title);
  const res = await apiFetch(apiUrl("/api/notebooks/actions/add-record"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      notebook_ids: [payload.notebookId],
      record_type: "co_writer",
      title: payload.title,
      summary,
      user_query: payload.sourceFilename,
      output: payload.markdown,
      metadata: {
        source_format: payload.sourceFormat,
        source_filename: payload.sourceFilename,
        editable: true,
      },
    }),
  });
  if (!res.ok) {
    throw new Error(`HTTP ${res.status}`);
  }
  try {
    const body = (await res.json()) as { record?: { id?: string } };
    const recordId =
      typeof body?.record?.id === "string" && body.record.id.trim()
        ? body.record.id.trim()
        : undefined;
    return { recordId };
  } catch {
    return {};
  }
}

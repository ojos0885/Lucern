"use client";

export const NOTE_IMPORT_ACCEPT = ".md,.markdown,.docx,.pdf";
export const MAX_NOTE_IMPORT_BYTES = 25 * 1024 * 1024;
const MAX_DOCX_XML_BYTES = 16 * 1024 * 1024;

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
  void writer.write(copy);
  void writer.close();
  const reader = stream.readable.getReader();
  const chunks: Uint8Array[] = [];
  let total = 0;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    if (value) {
      total += value.byteLength;
      if (total > MAX_DOCX_XML_BYTES) {
        throw new NoteImportClientError(
          "too_large",
          "Expanded DOCX XML exceeds safe size limit.",
        );
      }
      chunks.push(value);
    }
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
  const view = new DataView(buffer);
  const decoder = new TextDecoder("utf-8");

  // Locate End of Central Directory (0x06054b50) from the tail.
  const minOffset = Math.max(0, bytes.length - 65557);
  let eocdOffset = -1;
  for (let pos = bytes.length - 22; pos >= minOffset; pos -= 1) {
    if (readUint32LE(view, pos) === 0x06054b50) {
      eocdOffset = pos;
      break;
    }
  }
  if (eocdOffset < 0) {
    throw new NoteImportClientError("invalid_archive", "Invalid DOCX ZIP archive.");
  }

  const entryCount = readUint16LE(view, eocdOffset + 10);
  const cdOffset = readUint32LE(view, eocdOffset + 16);
  let cursor = cdOffset;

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
    const localHeaderOffset = readUint32LE(view, cursor + 42);
    const rawName = decoder.decode(bytes.subarray(cursor + 46, cursor + 46 + nameLen));
    cursor += 46 + nameLen + extraLen + commentLen;

    const normalizedName = rawName.replace(/\\/g, "/");
    if (
      normalizedName.startsWith("/") ||
      normalizedName.split("/").includes("..")
    ) {
      throw new NoteImportClientError(
        "invalid_archive",
        "DOCX archive contains unsafe path traversal entry.",
      );
    }

    if (normalizedName !== targetEntryName) continue;
    if (uncompressedSize > MAX_DOCX_XML_BYTES) {
      throw new NoteImportClientError("too_large", "DOCX entry exceeds size ceiling.");
    }
    if (
      localHeaderOffset + 30 > bytes.length ||
      readUint32LE(view, localHeaderOffset) !== 0x04034b50
    ) {
      throw new NoteImportClientError("invalid_archive", "Corrupt DOCX local file header.");
    }
    const localNameLen = readUint16LE(view, localHeaderOffset + 26);
    const localExtraLen = readUint16LE(view, localHeaderOffset + 28);
    const dataStart = localHeaderOffset + 30 + localNameLen + localExtraLen;
    const slice = bytes.subarray(dataStart, dataStart + compressedSize);

    if (compressionMethod === 0) {
      return slice;
    }
    if (compressionMethod === 8) {
      return inflateRawBytes(slice);
    }
    throw new NoteImportClientError(
      "invalid_archive",
      `Unsupported DOCX compression method: ${compressionMethod}`,
    );
  }
  return null;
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
  const core = text.trim();
  const styled = bold && italic ? `***${core}***` : bold ? `**${core}**` : italic ? `*${core}*` : core;
  const lead = text.slice(0, text.indexOf(core));
  const tail = text.slice(text.indexOf(core) + core.length);
  return `${lead}${styled}${tail}`;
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
        .map((p) => extractParagraphMarkdown(p).replace(/\|/g, "\\|"))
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

/** Convert WordprocessingML `word/document.xml` text safely into Markdown. */
export function extractDocxXmlToMarkdown(xmlText: string): string {
  if (/<!\s*(?:DOCTYPE|ENTITY|ELEMENT|ATTLIST)\b/i.test(xmlText)) {
    throw new NoteImportClientError(
      "invalid_archive",
      "DOCX XML contains forbidden DTD or ENTITY declaration.",
    );
  }
  const doc = new DOMParser().parseFromString(xmlText, "application/xml");
  const parseErr = doc.getElementsByTagName("parsererror");
  if (parseErr.length > 0) {
    throw new NoteImportClientError("invalid_archive", "Malformed DOCX XML content.");
  }
  const root = doc.documentElement;
  const body = root ? childElements(root, "body")[0] ?? root : null;
  if (!body) return "";

  const blocks: string[] = [];
  for (const child of childElements(body)) {
    const name = localName(child);
    if (name === "p") {
      const md = extractParagraphMarkdown(child);
      if (md) blocks.push(md);
    } else if (name === "tbl") {
      const md = extractTableMarkdown(child);
      if (md) blocks.push(md);
    }
  }
  return blocks.join("\n\n").trim();
}

async function extractPdfTextLayerMarkdown(
  buffer: ArrayBuffer,
): Promise<{ markdown: string; pageCount: number }> {
  const pdfjs = await import("pdfjs-dist");
  const loadingTask = pdfjs.getDocument({
    data: new Uint8Array(buffer),
    disableAutoFetch: true,
    disableStream: true,
  });
  const pdf = await loadingTask.promise;
  try {
    const pageCount = pdf.numPages;
    const sections: string[] = [];
    let nonWhitespace = 0;
    const limit = Math.min(pageCount, 300);
    for (let pageNumber = 1; pageNumber <= limit; pageNumber += 1) {
      const page = await pdf.getPage(pageNumber);
      const content = await page.getTextContent();
      const text = content.items
        .map((item) => ("str" in item && typeof item.str === "string" ? item.str : ""))
        .join(" ")
        .replace(/[ \t]+/g, " ")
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
  } finally {
    await loadingTask.destroy();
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
    const xmlText = new TextDecoder("utf-8").decode(xmlBytes);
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

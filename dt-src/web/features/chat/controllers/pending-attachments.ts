import type { AttachmentLimits } from "@/lib/attachment-limits";
import { ATTACHMENT_ACCEPT, classifyFile, isSvgFilename } from "@/lib/doc-attachments";
import {
  extractBase64FromDataUrl,
  readFileAsDataUrl,
} from "@/lib/file-attachments";
import { quoteAttachment } from "@/lib/quote-attachments";

export interface QuoteReplyMeta {
  sourceMessageId?: string;
  sourceRole?: "assistant" | "user";
}

export interface PendingAttachment {
  type: string;
  filename: string;
  base64?: string;
  previewUrl?: string;
  size?: number;
  mimeType?: string;
  /** Original browser File kept client-side so reader/KB handoffs stream natively without Base64 round-trips. */
  rawFile?: File;
  /** A quote's own text (``type: "quote"``), for the composer to show. */
  text?: string;
  /** Optional provenance for quote-reply attachments. */
  quoteMeta?: QuoteReplyMeta;
}

export const CHAT_ATTACHMENT_ACCEPT = `${ATTACHMENT_ACCEPT},.epub,application/epub+zip`;

export function isEpubFile(file: { name?: string; type?: string }): boolean {
  const name = (file.name ?? "").toLowerCase();
  const mime = (file.type ?? "").toLowerCase();
  return name.endsWith(".epub") || mime === "application/epub+zip";
}

/** Build a structured quote-reply attachment preserving source message identity. */
export function makeQuoteReplyAttachment(
  text: string,
  options?: {
    sourceMessageId?: string | number | null;
    sourceRole?: "assistant" | "user";
  },
): PendingAttachment | null {
  const base = quoteAttachment(text);
  if (!base) return null;
  const rawId =
    options?.sourceMessageId != null ? String(options.sourceMessageId).trim() : "";
  const safeId = rawId.replace(/[^A-Za-z0-9._:-]/g, "");
  const role: "assistant" | "user" = options?.sourceRole ?? "assistant";
  const filename = safeId ? `quote-reply-${role}-${safeId}.md` : base.filename;
  return {
    ...base,
    filename,
    quoteMeta: safeId ? { sourceMessageId: safeId, sourceRole: role } : { sourceRole: role },
  };
}

/** What one composer attachment becomes on the wire. */
export function toOutgoingAttachment(attachment: PendingAttachment): {
  type: string;
  filename: string;
  base64?: string;
  mime_type?: string;
} {
  return {
    type: attachment.type,
    filename: attachment.filename,
    base64: attachment.base64,
    mime_type: attachment.mimeType,
  };
}

export type AttachmentRejectionReason =
  | "unsupported"
  | "too_large"
  | "quota";

export interface AttachmentRejection {
  name: string;
  reason: AttachmentRejectionReason;
}

export function selectAttachmentFiles(
  files: File[],
  existingBytes: number,
  limits: AttachmentLimits,
): { accepted: File[]; rejected: AttachmentRejection[] } {
  let runningTotal = existingBytes;
  const accepted: File[] = [];
  const rejected: AttachmentRejection[] = [];

  // Preserve exact upload order even when multiple files share the same filename (#3640).
  for (const file of files) {
    if (!classifyFile(file) && !isEpubFile(file)) {
      rejected.push({ name: file.name, reason: "unsupported" });
      continue;
    }
    if (file.size > limits.maxFileBytes) {
      rejected.push({ name: file.name, reason: "too_large" });
      continue;
    }
    if (runningTotal + file.size > limits.maxTotalBytes) {
      rejected.push({ name: file.name, reason: "quota" });
      break;
    }
    runningTotal += file.size;
    accepted.push(file);
  }

  return { accepted, rejected };
}

export async function fileToPendingAttachment(
  file: File,
): Promise<PendingAttachment> {
  const raw = await readFileAsDataUrl(file);
  const svg = isSvgFilename(file.name) || file.type === "image/svg+xml";
  const epub = isEpubFile(file);
  const isImage = !svg && !epub && file.type.startsWith("image/");
  return {
    type: isImage ? "image" : "file",
    filename: file.name,
    base64: extractBase64FromDataUrl(raw),
    previewUrl: isImage || svg ? raw : undefined,
    size: file.size,
    mimeType: file.type || (epub ? "application/epub+zip" : undefined),
    rawFile: file,
  };
}

/** Convert a batch of files while guaranteeing identical output order (#3640). */
export async function filesToPendingAttachmentsOrdered(
  files: File[],
): Promise<PendingAttachment[]> {
  return Promise.all(files.map((file) => fileToPendingAttachment(file)));
}

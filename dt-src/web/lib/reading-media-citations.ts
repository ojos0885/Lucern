import { toolResultMetadata } from "@/lib/tool-event";
import { codeRanges } from "@/lib/reading-citations";

export const MEDIA_TIME_HREF_PREFIX = "#dt-media-time-";
const TIMESTAMPS = /\[((?:(?:\d{1,2}:)?[0-5]?\d:[0-5]\d)(?:\s*[,，、;–—-]\s*(?:\d{1,2}:)?[0-5]?\d:[0-5]\d)*)\]/g;

/** Convert only verified, non-code timestamp citations, including grouped times. */
export function linkifyMediaTimestamps(text: string, resolve?: (seconds: number) => string | null): string {
  const skip = codeRanges(text);
  return text.replace(TIMESTAMPS, (raw: string, clocks: string, offset: number) => {
    if (skip.some(([from, to]) => offset >= from && offset < to) || text[offset + raw.length] === "(") return raw;
    let found = false;
    const items = clocks.split(/(\s*[,，、;–—-]\s*)/).map((clock, i) => {
      if (i % 2) return clock;
      const total = clock.split(":").reduce((n, s) => n * 60 + Number(s), 0);
      const href = resolve ? resolve(total) : MEDIA_TIME_HREF_PREFIX + total;
      if (!href) return "[" + clock + "]";
      found = true;
      return "[" + clock + "](" + href + ")";
    });
    return found ? items.join("") : raw;
  });
}

export function mediaTimeFromHref(
  href: string | null | undefined,
): number | null {
  if (!href?.startsWith(MEDIA_TIME_HREF_PREFIX)) return null;
  const value = Number(href.slice(MEDIA_TIME_HREF_PREFIX.length));
  return Number.isFinite(value) && value >= 0 ? value : null;
}

export function videoEvidenceLinks(events: { type?: string; metadata?: unknown }[] | undefined, materialId?: string) {
  const links = new Map<number, string>();
  for (const event of events ?? []) {
    const outer = event.metadata as Record<string, unknown> | undefined;
    const row = toolResultMetadata(outer);
    if (event.type !== "tool_result" || (outer?.tool ?? outer?.tool_name) !== "read_material" || !row ||
        (materialId && row.material_id !== materialId) || typeof row.video_path !== "string" ||
        !/^\/learning\/reading\/[\w-]+(?:\/sessions\/[\w-]+)?\?/.test(row.video_path)) continue;
    for (const [key, locator] of Object.entries(row.video_times ?? {})) {
      if (/^\d+$/.test(key) && Number.isInteger(locator) && Number(locator)>0)
        links.set(Number(key), row.video_path + "&at=" + key + "&cue=" + locator);
    }
  }
  return links;
}

import type { TFunction } from "i18next";

/**
 * What to tell the user about a material that could not be prepared.
 *
 * The server's `error_detail` is English prose written for a log, so a known
 * `error_code` is translated instead — and the codes worth translating are the
 * ones the user can act on. Anything unrecognised falls through to the detail,
 * which is still better than a bare "something went wrong".
 */
export function isArchivedVideo(material: { source_kind?: string; source_url?: string; error_code?: string }) {
  if (material.source_kind === "bilibili" || material.error_code?.startsWith("bilibili_")) return true;
  if (!material.source_url) return false;
  try { return /(^|\.)(bilibili\.com|b23\.tv)$/i.test(new URL(material.source_url).hostname); }
  catch { return false; }
}

export function readingFailureMessage(
  material: { source_kind?: string; error_code?: string; error_detail?: string },
  t: TFunction,
): string {
  if (isArchivedVideo(material)) {
    return t("Video playback for this source has been retired. Previously saved subtitles and notes are kept.");
  }
  if (material.error_code === "stt_not_configured") {
    return t(
      "Audio and video need a speech-to-text model. Choose one in Settings → Voice, then retry.",
    );
  }
  if (material.error_code === "media_source_missing") {
    return t("The stored file is gone. Upload it again.");
  }
  return material.error_detail || "";
}

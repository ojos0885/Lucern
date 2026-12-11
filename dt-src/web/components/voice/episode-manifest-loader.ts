import { apiFetch, apiUrl } from "@/shared/api/client";
import {
  parseEpisodeManifest,
  type EpisodeManifest,
} from "./audio-player-types";

export function resolveAudioMediaUrl(raw: string): string {
  const clean = String(raw || "").trim();
  if (!clean) return "";
  if (/^(https?:\/\/|blob:|data:)/i.test(clean)) return clean;
  return apiUrl(clean);
}

/**
 * Load a generated workspace companion `episode.manifest.json` file.
 * Follows the same workspace file-fetch pattern as `useTextSource.ts`.
 */
export async function fetchEpisodeManifest(
  manifestUrl: string,
  signal?: AbortSignal,
): Promise<EpisodeManifest | null> {
  const target = resolveAudioMediaUrl(manifestUrl);
  if (!target) return null;
  const resp = await apiFetch(target, { signal });
  if (!resp.ok) return null;
  const json: unknown = await resp.json();
  return parseEpisodeManifest(json);
}

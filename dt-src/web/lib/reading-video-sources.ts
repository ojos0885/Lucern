const YOUTUBE_ID = /^[A-Za-z0-9_-]{11}$/;
export function youtubeVideoId(url: string): string {
  try {
    const parsed = new URL(url);
    if (!["https:", "http:"].includes(parsed.protocol) || parsed.username || parsed.password) return "";
    const host = parsed.hostname.toLowerCase();
    let candidate = "";
    if (host === "youtu.be") candidate = parsed.pathname.slice(1).split("/")[0];
    else if (
      [
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
      ].includes(host)
    ) {
      if (
        parsed.pathname.startsWith("/shorts/") ||
        parsed.pathname.startsWith("/live/") ||
        parsed.pathname.startsWith("/embed/")
      ) {
        candidate = parsed.pathname.split("/")[2] || "";
      } else if (parsed.pathname === "/watch") {
        candidate = parsed.searchParams.get("v") ?? "";
      }
    }
    return YOUTUBE_ID.test(candidate) ? candidate : "";
  } catch {
    return "";
  }
}

export function youtubeEntryTime(url: string): number {
  try {
    const parsed = new URL(url);
    return parseMediaTimestamp(
      parsed.searchParams.get("t") || parsed.searchParams.get("start") || "0",
    );
  } catch {
    return 0;
  }
}

export function parseMediaTimestamp(value: string): number {
  if (/^\d+$/.test(value)) return Math.max(0, Number(value));
  const match = /^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?$/i.exec(value);
  if (!match || !match.slice(1).some(Boolean)) return 0;
  return (
    Number(match[1] || 0) * 3600 +
    Number(match[2] || 0) * 60 +
    Number(match[3] || 0)
  );
}

const BILIBILI_BVID_RE = /^BV[0-9A-Za-z]{10}$/;
const BILIBILI_PATH_BVID_RE = /(?:^|\/)(BV[0-9A-Za-z]{10})(?:\/|$)/;
const BILIBILI_EPISODE_RE = /^(BV[0-9A-Za-z]{10})\?p=([1-9][0-9]{0,2})$/;
const BILIBILI_HOSTS = new Set(["bilibili.com", "www.bilibili.com", "m.bilibili.com"]);

export function bilibiliVideoIdAndPart(
  urlOrId: string | null | undefined,
): { bvid: string; part: number; episodeId: string } | null {
  if (!urlOrId) return null;
  const trimmed = urlOrId.trim();
  if (!trimmed) return null;
  const directEp = BILIBILI_EPISODE_RE.exec(trimmed);
  if (directEp) {
    const bvid = directEp[1];
    const part = Number.parseInt(directEp[2], 10);
    return { bvid, part, episodeId: `${bvid}?p=${part}` };
  }
  if (BILIBILI_BVID_RE.test(trimmed)) {
    return { bvid: trimmed, part: 1, episodeId: `${trimmed}?p=1` };
  }
  try {
    const parsed = new URL(trimmed);
    if (!["https:", "http:"].includes(parsed.protocol) || parsed.username || parsed.password) {
      return null;
    }
    const host = parsed.hostname.toLowerCase();
    if (!BILIBILI_HOSTS.has(host)) return null;
    const match = BILIBILI_PATH_BVID_RE.exec(parsed.pathname);
    if (!match) return null;
    const bvid = match[1];
    const pValues = parsed.searchParams.getAll("p");
    if (pValues.length === 0) {
      return { bvid, part: 1, episodeId: `${bvid}?p=1` };
    }
    if (pValues.length !== 1 || !/^[1-9][0-9]{0,2}$/.test(pValues[0].trim())) {
      return null;
    }
    const part = Number.parseInt(pValues[0].trim(), 10);
    return { bvid, part, episodeId: `${bvid}?p=${part}` };
  } catch {
    return null;
  }
}

export function bilibiliEpisodeUrl(bvid: string, part = 1): string {
  const safePart = Math.max(1, Math.min(999, Math.trunc(part || 1)));
  return `https://www.bilibili.com/video/${bvid}/${safePart > 1 ? `?p=${safePart}` : ""}`;
}

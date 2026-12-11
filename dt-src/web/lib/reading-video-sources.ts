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

import {youtubeVideoId, youtubeEntryTime} from './reading-video-sources';

export function videoLearningUrls(input: string): { urls: string[]; error?: 'invalid' } {
  const links = input.match(/https?:\/\/[^\s<>"\u3000]+/gi) ?? [];
  const urls = new Map<string, string>();
  for (const raw of links) {
    const link = raw.replace(/[。，；！）)\]】]+$/, '');
    const id = youtubeVideoId(link);
    if (!id) return {urls: [], error: 'invalid'};
    const start = youtubeEntryTime(link);
    urls.set(id, "https://www.youtube.com/watch?v=" + id + (start ? "&t=" + start : ""));
  }
  return urls.size ? {urls: [...urls.values()]} : {urls: [], error: 'invalid'};
}

export interface MultiSiteVideoLink {
  url: string;
  mode: 'youtube' | 'browser';
  platformLabel: string;
}

const PLATFORM_PATTERNS: Array<{ match: RegExp; label: string }> = [
  { match: /(?:^|\.)(?:bilibili\.com|b23\.tv)$/i, label: 'B站' },
  { match: /(?:^|\.)icourse163\.org$/i, label: '中国大学 MOOC' },
  { match: /(?:^|\.)xuetangx\.com$/i, label: '学堂在线' },
  { match: /(?:^|\.)chaoxing\.com$/i, label: '超星学习通' },
  { match: /(?:^|\.)yuketang\.cn$/i, label: '雨课堂' },
  { match: /(?:^|\.)pan\.baidu\.com$/i, label: '百度网盘' },
  { match: /(?:^|\.)pan\.quark\.cn$/i, label: '夸克网盘' },
  { match: /(?:^|\.)open\.163\.com$/i, label: '网易公开课' },
  { match: /(?:^|\.)smartedu\.cn$/i, label: '国家智慧教育' },
  { match: /(?:^|\.)ocw\.mit\.edu$/i, label: 'MIT OCW' },
  { match: /(?:^|\.)coursera\.org$/i, label: 'Coursera' },
  { match: /(?:^|\.)edx\.org$/i, label: 'edX' },
];

export function detectVideoPlatformLabel(rawUrl: string): string {
  try {
    const host = new URL(rawUrl).hostname.toLowerCase();
    for (const rule of PLATFORM_PATTERNS) {
      if (rule.match.test(host)) return rule.label;
    }
    return host.replace(/^www\./, '');
  } catch {
    return 'Web';
  }
}

export function parseMultiSiteVideoLinks(
  input: string,
): { items: MultiSiteVideoLink[]; error?: 'invalid' } {
  const links = input.match(/https?:\/\/[^\s<>"\u3000]+/gi) ?? [];
  if (!links.length) return { items: [], error: 'invalid' };
  const dedup = new Map<string, MultiSiteVideoLink>();
  for (const raw of links) {
    const clean = raw.replace(/[。，；！）)\]】]+$/, '');
    let parsed: URL;
    try {
      parsed = new URL(clean);
    } catch {
      return { items: [], error: 'invalid' };
    }
    if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
      return { items: [], error: 'invalid' };
    }
    const ytId = youtubeVideoId(clean);
    if (ytId) {
      const start = youtubeEntryTime(clean);
      const normalized = `https://www.youtube.com/watch?v=${ytId}${start ? `&t=${start}` : ''}`;
      dedup.set(`yt:${ytId}`, { url: normalized, mode: 'youtube', platformLabel: 'YouTube' });
    } else {
      dedup.set(`web:${clean}`, {
        url: clean,
        mode: 'browser',
        platformLabel: detectVideoPlatformLabel(clean),
      });
    }
  }
  return dedup.size ? { items: [...dedup.values()] } : { items: [], error: 'invalid' };
}

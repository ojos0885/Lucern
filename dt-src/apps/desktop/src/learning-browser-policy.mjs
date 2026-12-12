import { isIP } from 'node:net';

export const DOMESTIC_DIRECT_BYPASS_RULES =
  '<-loopback>;*.bilibili.com;bilibili.com;*.b23.tv;b23.tv;*.bilivideo.com;*.bilivideo.cn;*.hdslb.com;*.acgvideo.com;*.biliapi.net;*.biliapi.com;*.icourse163.org;icourse163.org;*.163.com;open.163.com;*.126.net;pan.baidu.com;yun.baidu.com;passport.baidu.com;wappass.baidu.com;*.baidupcs.com;pan.quark.cn;drive.quark.cn;*.quark.cn;*.xuetangx.com;xuetangx.com;*.chaoxing.com;chaoxing.com;*.yuketang.cn;yuketang.cn;*.rainclassroom.com;*.smartedu.cn;smartedu.cn;*.edu.cn';

const BILIBILI_ALLOWED_HOSTS = new Set([
  'bilibili.com',
  'www.bilibili.com',
  'm.bilibili.com',
  'search.bilibili.com',
  'space.bilibili.com',
  'passport.bilibili.com',
  't.bilibili.com',
  'b23.tv',
]);

const AUTHENTICATED_LECTURE_DOMAINS = [
  { provider: 'mooc', domestic: true, domains: ['icourse163.org', 'study.163.com'], authDomains: ['reg.163.com', 'dl.reg.163.com'] },
  { provider: 'baidu_pan', domestic: true, domains: ['pan.baidu.com', 'yun.baidu.com'], authDomains: ['passport.baidu.com', 'wappass.baidu.com'] },
  { provider: 'quark_pan', domestic: true, domains: ['pan.quark.cn', 'drive.quark.cn'], authDomains: ['uac.quark.cn', 'login.quark.cn'] },
  { provider: 'xuetangx', domestic: true, domains: ['xuetangx.com'], authDomains: [] },
  { provider: 'chaoxing', domestic: true, domains: ['chaoxing.com'], authDomains: ['passport2.chaoxing.com', 'passport.chaoxing.com'] },
  { provider: 'yuketang', domestic: true, domains: ['yuketang.cn', 'rainclassroom.com'], authDomains: ['open.weixin.qq.com'] },
  { provider: 'open163', domestic: true, domains: ['open.163.com'], authDomains: [] },
  { provider: 'smartedu', domestic: true, domains: ['smartedu.cn'], authDomains: ['auth.smartedu.cn'] },
  { provider: 'coursera', domestic: false, domains: ['coursera.org'], authDomains: [] },
  { provider: 'edx', domestic: false, domains: ['edx.org'], authDomains: ['authn.edx.org'] },
  { provider: 'ocw', domestic: false, domains: ['ocw.mit.edu'], authDomains: [] },
];

const SHORTENER_HOSTS = new Set([
  'bit.ly',
  't.co',
  'tinyurl.com',
  'goo.gl',
  'ow.ly',
  'is.gd',
  'buff.ly',
  'dwz.cn',
  'url.cn',
  'suo.im',
]);

const SENSITIVE_QUERY_KEYS = new Set([
  'api_key',
  'api-key',
  'api_token',
  'token',
  'access_token',
  'id_token',
  'refresh_token',
  'key',
  'secret',
  'password',
  'passwd',
  'pwd',
  'sig',
  'sign',
  'signature',
  'ticket',
  'st',
  'code',
  'samlresponse',
  'samlrequest',
  'auth',
  'auth_key',
  'session_id',
  'sessdata',
  'bili_jct',
  'bduss',
  'x-amz-signature',
  'x-amz-credential',
  'x-amz-security-token',
  'x-amz-date',
  'x-amz-expires',
  'timestamp',
  'ts',
  'expires',
  'expire',
  'nonce',
  'spm_id_from',
  'vd_source',
  'from',
  'from_spmid',
  'share_source',
  'share_medium',
  'share_plat',
  'share_session_id',
  'share_tag',
  'share_times',
  'share_from',
  'bbid',
  'fbclid',
  'gclid',
  'msclkid',
]);

const BILIBILI_BVID_RE = /\b(BV[0-9A-Za-z]{10})\b/;

function matchesDomain(host, domain) {
  return host === domain || host.endsWith('.' + domain);
}

/**
 * Permanently forbidden hosts (loopback, unspecified, link-local / cloud metadata)
 * that can NEVER be exempted even under Campus Intranet Lecture Capture Exemption (D-VID-2b).
 */
export function isForbiddenLoopbackOrMetadataHost(hostname) {
  const h = String(hostname || '').replace(/^\[|\]$/g, '').replace(/\.$/, '').toLowerCase();
  if (!h) return true;
  if (h === 'localhost' || h.endsWith('.localhost')) return true;
  if (h === '::1' || h === '::' || h.startsWith('fe80:') || h.startsWith('::ffff:127.') || h.startsWith('::ffff:169.254.') || h.startsWith('::ffff:0.')) {
    return true;
  }
  if (isIP(h) === 4) {
    const [a, b] = h.split('.').map(Number);
    if (a === 0 || a === 127 || a >= 224 || (a === 169 && b === 254)) {
      return true;
    }
  }
  return false;
}

export function normalizeTrustedSiteHost(raw) {
  try {
    const input = String(raw || '').trim();
    if (!input || input.includes('*')) return null;
    const candidate = /^https?:\/\//i.test(input) ? input : `https://${input}`;
    const safe = externalHttpsUrl(candidate);
    if (!safe) return null;
    const u = new URL(safe);
    if (u.port && u.port !== '443') return null;
    const host = u.hostname.toLowerCase().replace(/\.$/, '');
    if (SHORTENER_HOSTS.has(host) || isForbiddenLoopbackOrMetadataHost(host)) return null;
    return host;
  } catch {
    return null;
  }
}

/**
 * D-VID-2b: Normalize an explicit user-confirmed Campus Intranet `host:port` entry.
 * Supports `http:` or `https:` strictly inside Learning Browser WebContentsView only.
 * Permanently blocks loopback (`127.0.0.0/8`, `localhost`, `::1`) and cloud metadata (`169.254.0.0/16`).
 */
export function normalizeCampusIntranetOrigin(raw) {
  try {
    const input = String(raw || '').trim();
    if (!input || input.includes('*')) return null;
    const u = new URL(input);
    if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password) return null;
    const host = u.hostname.replace(/^\[|\]$/g, '').replace(/\.$/, '').toLowerCase();
    if (!host || isForbiddenLoopbackOrMetadataHost(host)) return null;
    const port = u.port || (u.protocol === 'https:' ? '443' : '80');
    const portNum = Number.parseInt(port, 10);
    if (!Number.isFinite(portNum) || portNum < 1 || portNum > 65535) return null;
    const defaultPort = (u.protocol === 'https:' && portNum === 443) || (u.protocol === 'http:' && portNum === 80);
    const formattedHost = host.includes(':') ? `[${host}]` : host;
    const origin = defaultPort ? `${u.protocol}//${formattedHost}` : `${u.protocol}//${formattedHost}:${portNum}`;
    return { origin, protocol: u.protocol, host, port: portNum };
  } catch {
    return null;
  }
}

export function matchCampusIntranetSite(value, campusIntranetSites = []) {
  if (!Array.isArray(campusIntranetSites) || campusIntranetSites.length === 0) return null;
  try {
    const u = new URL(value);
    if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password) return null;
    const host = u.hostname.replace(/^\[|\]$/g, '').replace(/\.$/, '').toLowerCase();
    if (isForbiddenLoopbackOrMetadataHost(host)) return null;
    const port = Number.parseInt(u.port || (u.protocol === 'https:' ? '443' : '80'), 10);
    for (const rawEntry of campusIntranetSites) {
      const originStr = typeof rawEntry === 'string' ? rawEntry : rawEntry?.origin;
      const norm = normalizeCampusIntranetOrigin(originStr);
      if (norm && norm.protocol === u.protocol && norm.host === host && norm.port === port) {
        return norm;
      }
    }
    return null;
  } catch {
    return null;
  }
}

export function matchTrustedSite(hostname, trustedSites = []) {
  if (!Array.isArray(trustedSites) || trustedSites.length === 0) return null;
  const host = String(hostname || '').replace(/\.$/, '').toLowerCase();
  if (!host || isForbiddenLoopbackOrMetadataHost(host)) return null;
  for (const item of trustedSites) {
    const rawHost = typeof item === 'string' ? item : item?.host;
    const normHost = normalizeTrustedSiteHost(rawHost);
    if (normHost && matchesDomain(host, normHost)) {
      return {
        host: normHost,
        routing: typeof item === 'object' && item?.routing ? item.routing : 'auto',
      };
    }
  }
  return null;
}

export function matchAuthenticatedLectureProvider(hostname) {
  const host = String(hostname || '').toLowerCase();
  for (const spec of AUTHENTICATED_LECTURE_DOMAINS) {
    if (spec.domains.some((d) => matchesDomain(host, d))) {
      return { provider: spec.provider, domestic: spec.domestic, isAuthPage: false };
    }
    if (spec.authDomains.some((d) => matchesDomain(host, d))) {
      return { provider: spec.provider, domestic: spec.domestic, isAuthPage: true };
    }
  }
  return null;
}

export function stripSensitiveQueryParams(value) {
  try {
    const u = new URL(value);
    u.username = '';
    u.password = '';
    const kept = [];
    for (const [k, v] of u.searchParams.entries()) {
      const low = k.toLowerCase();
      if (SENSITIVE_QUERY_KEYS.has(low) || low.startsWith('utm_') || low.startsWith('x-amz-')) {
        continue;
      }
      kept.push([k, v]);
    }
    const next = new URL(`${u.origin}${u.pathname}`);
    for (const [k, v] of kept) next.searchParams.append(k, v);
    return next.href;
  } catch {
    return String(value || '');
  }
}

export function cleanBrowserInputUrl(raw) {
  const text = String(raw || '').trim();
  if (!text) return '';
  const urlMatch = text.match(/https?:\/\/[^\s<>'"\u3000]+/i);
  if (urlMatch) {
    return urlMatch[0].replace(/[.,;!?)\]}'"\u3002\uff0c\uff1b\uff01\uff1f\u3011\u300d]+$/g, '');
  }
  const bvMatch = text.match(/^BV[0-9A-Za-z]{10}$/);
  if (bvMatch) {
    return `https://www.bilibili.com/video/${bvMatch[0]}/`;
  }
  if (
    /^(?:www\.|m\.|search\.|space\.|passport\.|t\.)?bilibili\.com\b|^b23\.tv\b|^(?:www\.|m\.)?youtube\.com\b|^youtu\.be\b|^(?:www\.)?icourse163\.org\b|^pan\.baidu\.com\b|^pan\.quark\.cn\b|^(?:www\.)?xuetangx\.com\b|^(?:[a-z0-9-]+\.)?chaoxing\.com\b|^(?:www\.)?coursera\.org\b|^(?:www\.)?edx\.org\b|^(?:[a-z0-9-]+\.)?yuketang\.cn\b|^ocw\.mit\.edu\b|^open\.163\.com\b|^(?:[a-z0-9-]+\.)?smartedu\.cn\b/i.test(
      text,
    )
  ) {
    return `https://${text}`;
  }
  return text;
}

export function isDomesticLearningUrl(value, { trustedSites = [], campusIntranetSites = [] } = {}) {
  try {
    const cleaned = cleanBrowserInputUrl(value);
    if (matchCampusIntranetSite(cleaned, campusIntranetSites)) return true;
    const u = new URL(cleaned);
    const host = u.hostname.toLowerCase().replace(/\.$/, '');
    const trustedMatch = matchTrustedSite(host, trustedSites);
    if (trustedMatch) {
      if (trustedMatch.routing === 'direct') return true;
      if (trustedMatch.routing === 'follow') return false;
      return host.endsWith('.cn') || host.endsWith('.edu.cn');
    }
    if (
      host === 'bilibili.com' ||
      host.endsWith('.bilibili.com') ||
      host === 'b23.tv' ||
      host.endsWith('.b23.tv') ||
      host.endsWith('.bilivideo.com') ||
      host.endsWith('.bilivideo.cn') ||
      host.endsWith('.hdslb.com') ||
      host.endsWith('.acgvideo.com')
    ) {
      return true;
    }
    const authMatch = matchAuthenticatedLectureProvider(host);
    if (authMatch) return Boolean(authMatch.domestic);
    return host.endsWith('.cn') || host.endsWith('.edu.cn');
  } catch {
    return false;
  }
}

export function isP2pMcdnUrl(value) {
  try {
    const u = new URL(value);
    const host = u.hostname.toLowerCase();
    return host === 'mcdn.bilivideo.cn' || host.endsWith('.mcdn.bilivideo.cn');
  } catch {
    return false;
  }
}

export function isBlockedShortsUrl(value) {
  try {
    const url = new URL(value);
    const host = url.hostname.toLowerCase();
    if (!(host === 'youtube.com' || host.endsWith('.youtube.com'))) return false;
    return url.pathname === '/shorts' || url.pathname.startsWith('/shorts/');
  } catch {
    return false;
  }
}

export function isSsoAuthLikeUrl(value) {
  try {
    const u = new URL(value);
    if (u.protocol !== 'https:') return false;
    if (!publicRequest(u.href)) return false;
    const p = `${u.pathname}${u.search}`.toLowerCase();
    return /\/(?:oauth|authorize|cas\/login|saml|sso|login|signin|qrconnect|auth)\b/.test(p);
  } catch {
    return false;
  }
}

export function learningSite(
  value,
  { allowShorts = true, trustedSites = [], campusIntranetSites = [], ephemeralAuthHosts = [] } = {},
) {
  try {
    const cleaned = cleanBrowserInputUrl(value);
    const url = new URL(cleaned);
    if (url.username || url.password) return null;

    // D-VID-2b: Explicit user-confirmed Campus Intranet exact host:port (strictly non-loopback/non-metadata)
    const intranet = matchCampusIntranetSite(url.href, campusIntranetSites);
    if (intranet) {
      return url.href;
    }

    if (url.protocol !== 'https:' || (url.port && url.port !== '443')) return null;
    const host = url.hostname.toLowerCase().replace(/\.$/, '');
    if (isForbiddenLoopbackOrMetadataHost(host)) return null;
    if (host === 'live.bilibili.com' || host.endsWith('.live.bilibili.com')) return null;
    const isYoutube = ['youtube.com', 'youtu.be', 'accounts.google.com'].some((domain) =>
      matchesDomain(host, domain),
    );
    const isBilibili = BILIBILI_ALLOWED_HOSTS.has(host);
    const isAuthenticatedLecture = matchAuthenticatedLectureProvider(host) !== null;
    const isTrusted = matchTrustedSite(host, trustedSites) !== null;
    const isEphemeralAuth =
      Array.isArray(ephemeralAuthHosts) &&
      ephemeralAuthHosts.some((ah) => matchesDomain(host, String(ah || '').toLowerCase()));
    if (!isYoutube && !isBilibili && !isAuthenticatedLecture && !isTrusted && !isEphemeralAuth) {
      return null;
    }
    if (!allowShorts && isBlockedShortsUrl(url.href)) return null;
    return url.href;
  } catch {
    return null;
  }
}

export function publicRequest(value) {
  try {
    const u = new URL(value);
    if (u.protocol === 'blob:' || u.protocol === 'data:') return true;
    if (!['https:', 'wss:'].includes(u.protocol) || u.username || u.password) return false;
    const h = u.hostname.replace(/^\[|\]$/g, '').toLowerCase();
    if (h === 'localhost' || h.endsWith('.local') || h.endsWith('.localhost') || (!h.includes('.') && !h.includes(':'))) return false;
    if (isIP(h) === 6) return /^[23][0-9a-f]{3}:/.test(h);
    if (isIP(h) === 4) {
      const [a, b] = h.split('.').map(Number);
      return !(
        [0, 10, 127].includes(a) ||
        a >= 224 ||
        (a === 169 && b === 254) ||
        (a === 172 && b >= 16 && b <= 31) ||
        (a === 192 && b === 168) ||
        (a === 100 && b >= 64 && b <= 127)
      );
    }
    return true;
  } catch {
    return false;
  }
}

/** Public DNS names only. Canonicalize a trailing dot before applying the host policy. */
export function externalHttpsUrl(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:') return null;
    const host = url.hostname.replace(/\.$/, '').toLowerCase();
    if (!host.includes('.') || isIP(host) || host.startsWith('[')) return null;
    url.hostname = host;
    return publicRequest(url.href) ? url.href : null;
  } catch {
    return null;
  }
}

// Keep this whitelist in sync with canonical_url.py. Signed URLs are for
// navigation only; only the file identity belongs in notes and checkpoints.
const DISK_FIELDS = {
  baidu_pan: new Set(['path', 'fid', 'fsid', 'fs_id', 'category']),
  quark_pan: new Set(['fid', 'pdir_fid', 'path']),
};

function diskQuery(provider, params) {
  const pairs = [];
  for (const [name, value] of params) {
    const key = name.toLowerCase();
    if (value && DISK_FIELDS[provider].has(key)) pairs.push([key, value]);
  }
  const encode = value => encodeURIComponent(value)
    .replace(/[!'()*]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase())
    .replace(/%20/g, '+');
  pairs.sort(([a, x], [b, y]) => a < b ? -1 : a > b ? 1 : x < y ? -1 : x > y ? 1 : 0);
  return pairs.map(([k, v]) => encode(k) + '=' + encode(v)).join('&');
}

function diskUrl(u, provider) {
  const query = diskQuery(provider, u.searchParams);
  const raw = u.hash.slice(1);
  const split = raw.indexOf('?');
  const bare = split < 0 && raw.includes('=');
  const route = bare ? '' : split < 0 ? raw : raw.slice(0, split);
  const params = new URLSearchParams(bare ? raw : split < 0 ? '' : raw.slice(split + 1));
  if (route && !/^\/(?:index|list|home|video|file|share|disk)(?:\/[^?#&=]*)?$/.test(route)) return null;
  const stable = diskQuery(provider, params);
  const fragment = route + (stable ? '?' + stable : '');
  if (!query && !fragment && /^\/(?:(?:disk(?:\/(?:main|home))?|list)\/?)?$/.test(u.pathname)) return null;
  return u.origin + u.pathname + (query ? '?' + query : '') + (fragment ? '#' + fragment : '');
}

export function committedVideo(value, seconds, opts, navigating = false) {
  if (!value || navigating) return null;
  try {
    if (/(^|\.)(b23\.tv|youtu\.be)$/i.test(new URL(value).hostname)) return null;
  } catch {
    return null;
  }
  return selectedVideo(value, seconds, opts);
}

export function selectedVideo(
  value,
  seconds = 0,
  { trustedSites = [], campusIntranetSites = [] } = {},
) {
  const safeUrl = learningSite(value, { trustedSites, campusIntranetSites });
  if (!safeUrl) return null;
  const u = new URL(safeUrl);
  const host = u.hostname.toLowerCase().replace(/\.$/, '');
  const safeSeconds = Number.isFinite(seconds) ? Math.max(0, Math.min(14400, Math.floor(seconds))) : 0;

  if (host === 'youtu.be' || host === 'youtube.com' || host.endsWith('.youtube.com')) {
    const id =
      host === 'youtu.be'
        ? u.pathname.slice(1)
        : u.pathname === '/watch'
          ? u.searchParams.get('v')
          : /^\/(?:shorts|embed|live)\/([\w-]{11})$/.exec(u.pathname)?.[1];
    if (!id || !/^[\w-]{11}$/.test(id)) return null;
    const result = new URL('https://www.youtube.com/watch');
    result.searchParams.set('v', id);
    const list = u.searchParams.get('list');
    if (list && /^[\w-]{10,130}$/.test(list)) result.searchParams.set('list', list);
    return { url: result.href, seconds: safeSeconds };
  }

  if (host === 'bilibili.com' || host === 'www.bilibili.com' || host === 'm.bilibili.com') {
    const bvMatch = BILIBILI_BVID_RE.exec(u.pathname);
    if (!bvMatch) return null;
    const bvid = bvMatch[1];
    const parts = u.searchParams.getAll('p');
    const episode = parts.length ? Number(parts[0]) : 1;
    if (!episode || parts.some(p => !/^[0-9]{1,3}$/.test(p) || Number(p) !== episode)) return null;
    const result = new URL(`https://www.bilibili.com/video/${bvid}/`);
    if (episode > 1) result.searchParams.set('p', String(episode));
    return {
      provider: 'bilibili',
      bvid,
      episode,
      url: result.href,
      seconds: safeSeconds,
    };
  }

  const authLecture = matchAuthenticatedLectureProvider(host);
  if (authLecture && !authLecture.isAuthPage) {
    // T-03: Strip volatile/sensitive query parameters before exposing or hashing URL
    const canonical = DISK_FIELDS[authLecture.provider]
      ? diskUrl(u, authLecture.provider)
      : stripSensitiveQueryParams(u.href);
    if (!canonical) return null;
    return {
      provider: authLecture.provider,
      url: canonical,
      seconds: safeSeconds,
    };
  }

  if (matchTrustedSite(host, trustedSites) || matchCampusIntranetSite(safeUrl, campusIntranetSites)) {
    const canonical = stripSensitiveQueryParams(`${u.origin}${u.pathname}${u.search}`);
    return {
      provider: 'trusted',
      url: canonical,
      seconds: safeSeconds,
    };
  }

  return null;
}

export function clipBounds(rect, bounds, zoom = 1, header = 0) {
  if (!rect || !['x', 'y', 'width', 'height'].every((k) => Number.isFinite(rect[k]))) return null;
  const x = Math.max(0, Math.round(rect.x * zoom));
  const y = Math.max(header, Math.round(rect.y * zoom) + header);
  const width = Math.min(Math.round(rect.width * zoom), bounds.width - x);
  const height = Math.min(Math.round(rect.height * zoom), bounds.height - y);
  return width >= 80 && height >= 80 ? { x, y, width, height } : null;
}

/**
 * T-08: Clamp a `<video>` rect strictly to view-relative `(0, 0)` DIP coordinates
 * for `view.webContents.capturePage(dipRect)` — NEVER adds `viewBounds.x/y`.
 */
export function clipCaptureRect(rect, viewBounds, zoom = 1) {
  if (
    !rect ||
    !viewBounds ||
    !['x', 'y', 'width', 'height'].every((k) => Number.isFinite(rect[k])) ||
    !Number.isFinite(viewBounds.width) ||
    !Number.isFinite(viewBounds.height)
  ) {
    return null;
  }
  const scale = Number.isFinite(zoom) && zoom > 0 ? zoom : 1;
  const maxW = Math.max(0, Math.floor(viewBounds.width));
  const maxH = Math.max(0, Math.floor(viewBounds.height));
  const left = Math.max(0, Math.min(maxW, Math.round(rect.x * scale)));
  const top = Math.max(0, Math.min(maxH, Math.round(rect.y * scale)));
  const right = Math.max(left, Math.min(maxW, Math.round((rect.x + rect.width) * scale)));
  const bottom = Math.max(top, Math.min(maxH, Math.round((rect.y + rect.height) * scale)));
  const width = right - left;
  const height = bottom - top;
  return width >= 80 && height >= 80 ? { x: left, y: top, width, height } : null;
}

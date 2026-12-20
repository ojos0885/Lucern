import { NextRequest, NextResponse } from "next/server";
import { parseAuthEnabled } from "./lib/api";
import { resolveBackendApiBase } from "./lib/backend-runtime-config";
import { prepareBackendForwardHeaders } from "./lib/backend-forward";
import {
  COOKIE_NAME,
  LOGIN_PATH,
  classifyToken,
  isAuthExempt,
  isBackendPath,
  isRetiredPagePath,
  isWebSocketPath,
} from "./lib/proxy-policy";

// Backend base URL for `/api/*` and `/ws/*` rewrites. The container entrypoint
// exports `DEEPTUTOR_API_BASE_URL` from `data/user/settings/system.json`
// (preferring `next_public_api_base`, then `next_public_api_base_external`,
// then `http://127.0.0.1:${BACKEND_PORT}`). This last-resort default applies
// only when nothing exported the variable at all.
//
// The loopback is spelled as the IPv4 literal, not `localhost`: on a dual-stack
// host that name resolves to ::1 first, while uvicorn binds 0.0.0.0 (IPv4
// only), so every rewrite would fail to connect.
const API_BASE_URL = resolveBackendApiBase();

const AUTH_ENABLED = parseAuthEnabled(
  process.env.DEEPTUTOR_AUTH_ENABLED ?? process.env.NEXT_PUBLIC_AUTH_ENABLED,
);

const SECURITY_HEADERS: Record<string, string> = {
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "SAMEORIGIN",
  "Referrer-Policy": "strict-origin-when-cross-origin",
  "Content-Security-Policy": "frame-ancestors 'self'; base-uri 'none'; object-src 'none'; form-action 'self'; img-src 'self' data: blob:",
};

function withSecurityHeaders(res: NextResponse): NextResponse {
  for (const [key, value] of Object.entries(SECURITY_HEADERS)) {
    if (!res.headers.has(key)) {
      res.headers.set(key, value);
    }
  }
  return res;
}

// Redirect to the login page, preserving the intended destination in `next`.
// A present-but-invalid cookie is cleared so the browser stops resending it;
// when no cookie was sent there is nothing to clear.
function redirectToLogin(
  req: NextRequest,
  { clearCookie }: { clearCookie: boolean },
): NextResponse {
  const loginUrl = req.nextUrl.clone();
  loginUrl.pathname = LOGIN_PATH;
  loginUrl.search = "";
  loginUrl.searchParams.set(
    "next",
    `${req.nextUrl.pathname}${req.nextUrl.search}`,
  );
  const response = NextResponse.redirect(loginUrl);
  if (clearCookie) response.cookies.delete(COOKIE_NAME);
  return withSecurityHeaders(response);
}

type ProxyRedirectRule = {
  destination: string;
  status: 301 | 307;
  searchParams?: Record<string, string>;
};

const PROXY_EXACT_REDIRECTS: Record<string, ProxyRedirectRule> = {
  "/": { destination: "/chat", status: 307 },
  "/space/questions": { destination: "/learning/practice", status: 307 },
  "/space/journal": { destination: "/notebooks", status: 307, searchParams: { tab: "journal" } },
  "/learning/outcomes": { destination: "/notebooks", status: 307, searchParams: { tab: "cheatsheets" } },
  "/practice": { destination: "/learning/practice", status: 301 },
  "/reading": { destination: "/learning/reading/materials", status: 301 },
  "/books": { destination: "/learning/reading/materials", status: 301 },
  "/watching": { destination: "/learning/reading/materials", status: 301, searchParams: { view: "video" } },
  "/learning/reading": { destination: "/learning/reading/materials", status: 307, searchParams: { view: "collections" } },
  "/learning/watching": { destination: "/learning/reading/materials", status: 307, searchParams: { view: "video" } },
  "/learning/video-browser": { destination: "/learning/reading/materials", status: 307, searchParams: { view: "video", tab: "browser" } },
  "/knowledge-bases": { destination: "/learning/reading/materials", status: 307, searchParams: { view: "packs" } },
  "/courses": { destination: "/learning/mastery", status: 307, searchParams: { view: "courses" } },
  "/learning/study": { destination: "/learning/mastery", status: 307, searchParams: { view: "courses" } },
  "/learning/review": { destination: "/learning/practice", status: 307 },
  "/learning/books": { destination: "/learning/reading/materials", status: 307 },
  "/partners": { destination: "/chat", status: 307 },
  "/calendar": { destination: "/learning/practice", status: 307 },
  "/kanban": { destination: "/learning/practice", status: 307 },
  "/learning/gongkao": { destination: "/learning/practice", status: 307 },
  "/learning/kaoyan": { destination: "/learning/reading/materials", status: 307 },
  "/learning/sprint": { destination: "/learning/practice", status: 307 },
  "/learning/growth": { destination: "/learning/practice", status: 307 },
  "/agents": { destination: "/chat", status: 307 },
  "/space/cli-apps": { destination: "/space", status: 307 },
  "/space/mcp": { destination: "/space", status: 307 },
  "/mcp": { destination: "/space", status: 307 },
  "/cli-apps": { destination: "/space", status: 307 },
};

const PROXY_PREFIX_REDIRECTS: Array<{ prefix: string } & ProxyRedirectRule> = [
  { prefix: "/space/journal/", destination: "/notebooks", status: 307, searchParams: { tab: "journal" } },
  { prefix: "/learning/outcomes/", destination: "/notebooks", status: 307, searchParams: { tab: "cheatsheets" } },
  { prefix: "/learning/video-browser/", destination: "/learning/reading/materials", status: 307, searchParams: { view: "video", tab: "browser" } },
  { prefix: "/memory/", destination: "/memory", status: 307 },
  { prefix: "/learning/books/", destination: "/learning/reading/materials", status: 307 },
  { prefix: "/partners/", destination: "/chat", status: 307 },
  { prefix: "/calendar/", destination: "/learning/practice", status: 307 },
  { prefix: "/kanban/", destination: "/learning/practice", status: 307 },
  { prefix: "/learning/gongkao/", destination: "/learning/practice", status: 307 },
  { prefix: "/learning/kaoyan/", destination: "/learning/reading/materials", status: 307 },
  { prefix: "/learning/sprint/", destination: "/learning/practice", status: 307 },
  { prefix: "/learning/growth/", destination: "/learning/practice", status: 307 },
  { prefix: "/agents/", destination: "/chat", status: 307 },
  { prefix: "/space/cli-apps/", destination: "/space", status: 307 },
  { prefix: "/space/mcp/", destination: "/space", status: 307 },
  { prefix: "/mcp/", destination: "/space", status: 307 },
  { prefix: "/cli-apps/", destination: "/space", status: 307 },
];

const LEGACY_LEARNING_SURFACES = ["books", "mastery", "practice", "reading", "watching"] as const;

export function resolveProxyRedirect(pathname: string): ProxyRedirectRule | null {
  const exact = PROXY_EXACT_REDIRECTS[pathname];
  if (exact) return exact;
  if (pathname === "/notebook" || pathname.startsWith("/notebook/")) {
    return { destination: `/notebooks${pathname.slice("/notebook".length)}`, status: 301 };
  }
  const masteryStudy = /^\/mastery\/([^/]+)\/study(?:\/([^/]+))?$/.exec(pathname);
  if (masteryStudy) {
    const [, pathId, sessionId] = masteryStudy;
    return {
      destination: sessionId
        ? `/learning/mastery/${pathId}/sessions/${sessionId}`
        : `/learning/mastery/${pathId}/sessions`,
      status: 301,
    };
  }
  for (const surface of LEGACY_LEARNING_SURFACES) {
    if (pathname === `/${surface}` || pathname.startsWith(`/${surface}/`)) {
      return { destination: `/learning${pathname}`, status: 301 };
    }
  }
  for (const rule of PROXY_PREFIX_REDIRECTS) {
    if (pathname.startsWith(rule.prefix)) {
      return {
        destination: rule.destination,
        status: rule.status,
        ...(rule.searchParams ? { searchParams: rule.searchParams } : {}),
      };
    }
  }
  return null;
}

export function proxy(req: NextRequest): NextResponse {
  const { pathname, search } = req.nextUrl;

  if (isRetiredPagePath(pathname)) {
    return withSecurityHeaders(new NextResponse(null, { status: 404 }));
  }

  const redirectRule = resolveProxyRedirect(pathname);
  if (redirectRule) {
    const dest = req.nextUrl.clone();
    dest.pathname = redirectRule.destination;
    if (redirectRule.searchParams) {
      for (const [paramKey, paramValue] of Object.entries(redirectRule.searchParams)) {
        dest.searchParams.set(paramKey, paramValue);
      }
    }
    return withSecurityHeaders(NextResponse.redirect(dest, redirectRule.status));
  }

  // 1. Bridge the origin gap: forward backend-relative paths to the API server.
  //    This keeps the URL knowledge in one place (the entrypoint + system.json)
  //    rather than baked into the frontend bundle.
  if (isBackendPath(pathname)) {
    return withSecurityHeaders(NextResponse.rewrite(new URL(pathname + search, API_BASE_URL), {
      request: {
        headers: prepareBackendForwardHeaders(req.headers, {
          allowWebSocketUpgrade:
            req.method === "GET" && isWebSocketPath(pathname),
        }),
      },
    }));
  }

  // 2. Auth gate — multi-user mode only. Disabled by default, and never blocks
  //    auth pages, Next.js internals, or public static assets (see
  //    isAuthExempt: that exemption is what keeps the logo/banner images
  //    loading once login is enabled — issue #599).
  if (!AUTH_ENABLED || isAuthExempt(pathname)) {
    return withSecurityHeaders(NextResponse.next());
  }

  const token = req.cookies.get(COOKIE_NAME)?.value;
  if (classifyToken(token, Date.now()) !== "valid") {
    return redirectToLogin(req, { clearCookie: Boolean(token) });
  }

  return withSecurityHeaders(NextResponse.next());
}

export const config = {
  // Run on every request except Next.js internals and the favicon. The /api/*
  // and /ws/* paths are explicitly handled above (rewritten to the backend);
  // Knowledge-base creation and upload requests that carry multipart bodies
  // are handled by dedicated App Router endpoints that stream directly to
  // FastAPI. The browser's list call uses /api/knowledge-bases/list so it can
  // pass through the normal backend rewrite below. Excluding multipart routes
  // here is crucial:
  // merely entering Proxy makes Next clone and cap the multipart body.
  // the browser's /_next/image optimizer requests are excluded here, while the
  // optimizer's loopback fetch for the source image (e.g. /logo.png) is let
  // through the auth gate by isAuthExempt.
  matcher: [
    "/((?!_next/static|_next/image|favicon.ico|api/reading/materials/?$|api/knowledge-bases(?:$|/[^/]+/upload(?:/|$))).*)",
  ],
};

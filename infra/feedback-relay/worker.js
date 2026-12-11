/**
 * Optional zero-GitHub-account relay for Lucern's Quick Feedback dialog.
 *
 * Deploy as a free Cloudflare Worker (100k requests/day free tier) so users
 * without a GitHub account can submit text + screenshots in-app directly into
 * the `feedback` branch of `ojos0885/Lucern` via `repository_dispatch`.
 *
 * Required Worker Secret (NEVER commit to git):
 *   wrangler secret put GITHUB_DISPATCH_TOKEN
 *     Fine-grained PAT scoped ONLY to `ojos0885/Lucern` with `Contents: Read and write`
 *     (needed by `repository_dispatch` to trigger `.github/workflows/feedback-intake.yml`).
 *
 * Optional Worker Env Var:
 *   GITHUB_REPO = "ojos0885/Lucern"
 */

const MAX_BODY_BYTES = 6 * 1024 * 1024; // 6 MiB total (up to 3 screenshots)

export default {
  async fetch(request, env) {
    const corsHeaders = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
    };

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders });
    }
    if (request.method !== "POST") {
      return Response.json(
        { error: "Method not allowed" },
        { status: 405, headers: corsHeaders },
      );
    }

    const contentLength = Number(request.headers.get("content-length") || "0");
    if (contentLength > MAX_BODY_BYTES) {
      return Response.json(
        { error: "Payload too large" },
        { status: 413, headers: corsHeaders },
      );
    }

    let payload;
    try {
      payload = await request.json();
    } catch {
      return Response.json(
        { error: "Invalid JSON" },
        { status: 400, headers: corsHeaders },
      );
    }

    const description = String(payload?.description || "").trim();
    if (!description || description.length > 8000) {
      return Response.json(
        { error: "Description is required (1..8000 chars)" },
        { status: 400, headers: corsHeaders },
      );
    }

    const repo = env.GITHUB_REPO || "ojos0885/Lucern";
    const token = env.GITHUB_DISPATCH_TOKEN;
    if (!token) {
      return Response.json(
        { error: "Relay token is not configured" },
        { status: 503, headers: corsHeaders },
      );
    }

    const screenshots = Array.isArray(payload?.screenshots)
      ? payload.screenshots.slice(0, 3).map((item) => ({
          filename: String(item?.filename || "screenshot.png").slice(0, 80),
          mime_type: String(item?.mime_type || "image/png").slice(0, 40),
          base64: String(item?.base64 || ""),
        }))
      : [];

    const feedbackId = String(payload?.feedback_id || `FB-${Date.now()}`)
      .replace(/[^A-Za-z0-9_-]/g, "")
      .slice(0, 40);

    const ghRes = await fetch(`https://api.github.com/repos/${repo}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: "application/vnd.github+json",
        "User-Agent": "lucern-feedback-relay/1.0",
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        event_type: "user_feedback",
        client_payload: {
          feedback_id: feedbackId,
          category: String(payload?.category || "bug").slice(0, 32),
          title: String(payload?.title || "客户端快捷反馈").slice(0, 120),
          description,
          contact: String(payload?.contact || "").slice(0, 120),
          diagnostics:
            payload?.diagnostics && typeof payload.diagnostics === "object"
              ? payload.diagnostics
              : {},
          screenshots,
        },
      }),
    });

    if (!ghRes.ok) {
      return Response.json(
        { error: "Upstream dispatch failed", status: ghRes.status },
        { status: 502, headers: corsHeaders },
      );
    }

    return Response.json(
      {
        ok: true,
        feedback_id: feedbackId,
        branch_url: `https://github.com/${repo}/tree/feedback`,
      },
      { status: 202, headers: corsHeaders },
    );
  },
};

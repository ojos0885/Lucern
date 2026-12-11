/**
 * Zero-GitHub-account Cloudflare Worker relay for Lucern's Quick Feedback modal.
 *
 * Writes redacted feedback reports + up to 3 PNG/JPEG/WebP screenshots directly
 * onto the isolated `feedback` branch of `ojos0885/Lucern` via the GitHub
 * Contents API (avoiding `repository_dispatch`'s 64 KB payload cap), and updates
 * `INDEX.md` on the `feedback` branch.
 *
 * Security model:
 * - Secret `GITHUB_FEEDBACK_TOKEN` lives ONLY in Cloudflare encrypted Worker
 *   secrets (`wrangler secret put GITHUB_FEEDBACK_TOKEN`), NEVER in git or client.
 * - Scope the Fine-Grained PAT strictly to `ojos0885/Lucern` with ONLY
 *   `Contents: Read and write`.
 * - This Worker ONLY EVER targets `branch = "feedback"` and paths under
 *   `reports/YYYY-MM/` plus `INDEX.md` — it can never touch `main`.
 */

const MAX_BODY_BYTES = 12 * 1024 * 1024; // 12 MiB total JSON request
const MAX_SCREENSHOTS = 3;
const MAX_SCREENSHOT_BYTES = 4 * 1024 * 1024; // 4 MiB decoded per image
const FEEDBACK_BRANCH = "feedback";

const CATEGORY_LABELS_ZH = {
  bug: "功能异常",
  ui: "界面排版",
  rag: "教材与检索",
  idea: "优化建议",
};

const SECRET_PATTERNS = [
  /\b(?:sk|pk)-[A-Za-z0-9_-]{16,}\b/g,
  /\bAIza[0-9A-Za-z_-]{20,}\b/g,
  /\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b/g,
  /\bgithub_pat_[A-Za-z0-9_]{20,}\b/g,
  /\bms-[0-9a-fA-F-]{20,}\b/g,
  /\bBearer\s+[A-Za-z0-9._-]{16,}\b/gi,
];

function redact(text) {
  let out = String(text ?? "");
  for (const pat of SECRET_PATTERNS) {
    out = out.replace(pat, "[REDACTED]");
  }
  return out;
}

function safeCell(text, limit = 72) {
  const cleaned = redact(text).replace(/[\r\n|]+/g, " ").trim();
  return cleaned.length > limit ? `${cleaned.slice(0, limit)}...` : cleaned;
}

function utf8ToBase64(str) {
  const bytes = new TextEncoder().encode(str);
  let binary = "";
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...bytes.subarray(i, i + chunk));
  }
  return btoa(binary);
}

function base64ToUtf8(b64) {
  const clean = b64.replace(/\s+/g, "");
  const binary = atob(clean);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new TextDecoder().decode(bytes);
}

function detectImageExt(b64) {
  const clean = String(b64 || "").replace(/^data:[^,]+,/, "").replace(/\s+/g, "");
  if (!clean) return null;
  // Estimate decoded byte size before decoding.
  const estBytes = Math.floor((clean.length * 3) / 4);
  if (estBytes === 0 || estBytes > MAX_SCREENSHOT_BYTES) return null;
  let head;
  try {
    head = atob(clean.slice(0, 24));
  } catch {
    return null;
  }
  if (head.length < 12) return null;
  const b = Array.from(head, (ch) => ch.charCodeAt(0));
  if (b[0] === 0x89 && b[1] === 0x50 && b[2] === 0x4e && b[3] === 0x47) {
    return { ext: "png", cleanBase64: clean };
  }
  if (b[0] === 0xff && b[1] === 0xd8 && b[2] === 0xff) {
    return { ext: "jpg", cleanBase64: clean };
  }
  if (
    b[0] === 0x52 && b[1] === 0x49 && b[2] === 0x46 && b[3] === 0x46 &&
    b[8] === 0x57 && b[9] === 0x45 && b[10] === 0x42 && b[11] === 0x50
  ) {
    return { ext: "webp", cleanBase64: clean };
  }
  return null;
}

async function githubRequest(repo, token, path, init = {}) {
  return fetch(`https://api.github.com/repos/${repo}/${path}`, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      Accept: "application/vnd.github+json",
      "User-Agent": "lucern-feedback-relay/1.0",
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });
}

async function putFeedbackFile(repo, token, filePath, base64Content, message, sha) {
  const body = {
    message,
    content: base64Content,
    branch: FEEDBACK_BRANCH,
    ...(sha ? { sha } : {}),
  };
  return githubRequest(repo, token, `contents/${filePath}`, {
    method: "PUT",
    body: JSON.stringify(body),
  });
}

async function updateIndex(repo, token, row, feedbackId) {
  const header = [
    "# Lucern 用户反馈整改总表",
    "",
    "> 本表由远程反馈中转与自动化工作流更新，按提交时间倒序排列。",
    "",
    "| 编号 | 时间 (UTC) | 分类 | 摘要 | 版本 | 截图 | 详情 |",
    "|---|---|---|---|---|---|---|",
  ].join("\n");

  for (let attempt = 0; attempt < 2; attempt += 1) {
    const getRes = await githubRequest(
      repo,
      token,
      `contents/INDEX.md?ref=${FEEDBACK_BRANCH}`,
    );
    let sha;
    const existingRows = [];
    if (getRes.ok) {
      const json = await getRes.json();
      sha = json.sha;
      const text = base64ToUtf8(json.content || "");
      for (const line of text.split(/\r?\n/)) {
        if (
          line.startsWith("| ") &&
          !line.startsWith("| 编号 ") &&
          !line.startsWith("|---") &&
          !line.includes(`| ${feedbackId} |`)
        ) {
          existingRows.push(line);
        }
      }
    }
    const nextContent = `${header}\n${[row, ...existingRows].join("\n")}\n`;
    const putRes = await putFeedbackFile(
      repo,
      token,
      "INDEX.md",
      utf8ToBase64(nextContent),
      `feedback(${feedbackId}): update INDEX.md`,
      sha,
    );
    if (putRes.ok) return true;
    if (putRes.status !== 409) return false;
  }
  return false;
}

export default {
  async fetch(request, env) {
    const corsHeaders = {
      "Access-Control-Allow-Origin": "*",
      "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
    };

    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders });
    }
    if (request.method === "GET") {
      return Response.json(
        {
          service: "lucern-feedback-relay",
          status: "ok",
          repo: env.GITHUB_REPO || "ojos0885/Lucern",
          branch: FEEDBACK_BRANCH,
          configured: Boolean(env.GITHUB_FEEDBACK_TOKEN || env.GITHUB_DISPATCH_TOKEN),
        },
        { status: 200, headers: corsHeaders },
      );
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

    const description = redact(payload?.description || "").trim();
    if (!description || description.length > 8000) {
      return Response.json(
        { error: "Description is required (1..8000 chars)" },
        { status: 400, headers: corsHeaders },
      );
    }

    const repo = String(env.GITHUB_REPO || "ojos0885/Lucern").trim();
    const token = String(
      env.GITHUB_FEEDBACK_TOKEN || env.GITHUB_DISPATCH_TOKEN || "",
    ).trim();
    if (!token) {
      return Response.json(
        { error: "Relay token is not configured" },
        { status: 503, headers: corsHeaders },
      );
    }

    const now = new Date();
    const yyyy = now.getUTCFullYear();
    const mm = String(now.getUTCMonth() + 1).padStart(2, "0");
    const dd = String(now.getUTCDate()).padStart(2, "0");
    const hh = String(now.getUTCHours()).padStart(2, "0");
    const min = String(now.getUTCMinutes()).padStart(2, "0");
    const sec = String(now.getUTCSeconds()).padStart(2, "0");
    const ym = `${yyyy}-${mm}`;
    const tsIso = `${yyyy}-${mm}-${dd} ${hh}:${min} UTC`;

    const rawId = String(payload?.feedback_id || "")
      .replace(/[^A-Za-z0-9_-]/g, "")
      .slice(0, 40);
    const feedbackId =
      rawId.startsWith("FB-") ? rawId : `FB-${yyyy}${mm}${dd}-${hh}${min}${sec}`;

    const rawCat = String(payload?.category || "bug").trim().toLowerCase();
    const category = rawCat in CATEGORY_LABELS_ZH ? rawCat : "bug";
    const catLabel = CATEGORY_LABELS_ZH[category];

    const title = (
      redact(payload?.title || "").trim() ||
      description.split(/\r?\n/)[0].trim().slice(0, 48) ||
      "客户端快捷反馈"
    ).slice(0, 120);
    const contact = redact(payload?.contact || "").trim().slice(0, 120);
    const diagnostics =
      payload?.diagnostics && typeof payload.diagnostics === "object"
        ? payload.diagnostics
        : {};
    const version = redact(
      diagnostics.version || diagnostics.app_version || "Lucern v1.0",
    )
      .trim()
      .slice(0, 64);

    // 1. Upload validated screenshots directly to reports/YYYY-MM/assets/ on `feedback` branch.
    const rawShots = Array.isArray(payload?.screenshots)
      ? payload.screenshots.slice(0, MAX_SCREENSHOTS)
      : [];
    const savedAssets = [];

    for (let i = 0; i < rawShots.length; i += 1) {
      const detected = detectImageExt(rawShots[i]?.base64 || rawShots[i]?.data_url || "");
      if (!detected) continue;
      const assetName = `${feedbackId}-${i + 1}.${detected.ext}`;
      const assetPath = `reports/${ym}/assets/${assetName}`;
      const res = await putFeedbackFile(
        repo,
        token,
        assetPath,
        detected.cleanBase64,
        `feedback(${feedbackId}): attach screenshot ${i + 1}`,
      );
      if (!res.ok) {
        return Response.json(
          { error: "Failed to store screenshot on feedback branch", status: res.status },
          { status: 502, headers: corsHeaders },
        );
      }
      savedAssets.push(assetName);
    }

    // 2. Write the structured Markdown report to reports/YYYY-MM/<feedbackId>.md on `feedback` branch.
    const diagLines = Object.entries(diagnostics)
      .filter(([, val]) => val !== null && val !== undefined && String(val).trim() !== "")
      .slice(0, 12)
      .map(([k, v]) => `- **${redact(k).slice(0, 40)}**: \`${redact(v).slice(0, 200)}\``);

    const shotsMd = savedAssets
      .map((fn, idx) => `### 截图 ${idx + 1}\n\n![反馈截图 ${idx + 1}](./assets/${fn})\n`)
      .join("\n");

    const mdParts = [
      `# ${feedbackId}: ${title}`,
      "",
      `- **提交时间**: ${tsIso}`,
      "- **来源**: 客户端远程直交 (Cloudflare Worker Relay)",
      `- **分类**: ${catLabel} (\`${category}\`)`,
      `- **版本**: ${version}`,
    ];
    if (contact) mdParts.push(`- **联系/备注**: ${contact}`);
    mdParts.push("", "## 问题描述", "", description, "");
    if (shotsMd) {
      mdParts.push(`## 补充截图 (${savedAssets.length})`, "", shotsMd);
    }
    if (diagLines.length) {
      mdParts.push("## 脱敏环境诊断", "", ...diagLines, "");
    }

    const reportRel = `reports/${ym}/${feedbackId}.md`;
    const reportRes = await putFeedbackFile(
      repo,
      token,
      reportRel,
      utf8ToBase64(mdParts.join("\n")),
      `feedback(${feedbackId}): ${safeCell(title, 60)}`,
    );
    if (!reportRes.ok) {
      return Response.json(
        { error: "Failed to commit feedback report", status: reportRes.status },
        { status: 502, headers: corsHeaders },
      );
    }

    // 3. Best-effort prepend to INDEX.md on `feedback` branch.
    const indexRow =
      `| ${feedbackId} | ${tsIso} | ${safeCell(catLabel, 24)} ` +
      `| ${safeCell(title, 60)} | ${safeCell(version, 28)} ` +
      `| ${savedAssets.length} 张 | [查看](./${reportRel}) |`;
    await updateIndex(repo, token, indexRow, feedbackId);

    const reportUrl = `https://github.com/${repo}/blob/${FEEDBACK_BRANCH}/${reportRel}`;
    return Response.json(
      {
        ok: true,
        feedback_id: feedbackId,
        report_url: reportUrl,
        branch_url: `https://github.com/${repo}/tree/${FEEDBACK_BRANCH}`,
        screenshot_count: savedAssets.length,
      },
      { status: 201, headers: corsHeaders },
    );
  },
};

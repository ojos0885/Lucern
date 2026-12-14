# Lucern 远程反馈中转 Worker（Cloudflare Workers 免费部署）

本目录下的 [worker.js](./worker.js) 与 [wrangler.toml](./wrangler.toml) 用于在 Cloudflare Workers 免费层（10 万次请求/天）上运行极简中转：
- 客户端发送脱敏反馈与最多 3 张截图（单张 ≤ 4 MB，PNG/JPG/WebP）到 Worker；
- Worker 使用加密保存的 Fine-Grained Token 直接通过 GitHub Contents API 将截图写入 `ojos0885/Lucern` 的 `feedback` 分支 `reports/YYYY-MM/assets/`、写入反馈单 `reports/YYYY-MM/FB-*.md` 并自动更新 `INDEX.md`（绕过 `repository_dispatch` 的 64 KB 限制，1~2 秒即落库，绝不触碰 `main`）。

## 部署步骤

1. 在 GitHub 生成一枚仅限 `ojos0885/Lucern` 单仓的 Fine-Grained Token，权限仅勾 `Contents: Read and write`。
2. 登录并部署 Worker：
   ```bash
   cd infra/feedback-relay
   npx wrangler login
   npx wrangler deploy
   npx wrangler secret put GITHUB_FEEDBACK_TOKEN
   ```
3. 将得到的自定义域名（如 `https://feedback.lucern.cc`，或 `https://lucern-feedback-relay.<你的子域>.workers.dev`）写入 `DEFAULT_FEEDBACK_RELAY_URL`（或设置环境变量 `LUCERN_FEEDBACK_RELAY_URL`）。该公开中转地址不含任何密钥，可安全内置进客户端。

# Lucern 远程反馈中转 Worker（可选）

默认情况下，Lucern 首页的「快捷反馈」窗口已支持**零服务器模式**：
- 自动脱敏并把反馈正文 + 截图保存在本地 `data/user/feedback/<编号>/`；
- 一键拉起 `ojos0885/Lucern` 的预填 GitHub Issue（带 `user-feedback` 标签），提交后由仓库的 `.github/workflows/feedback-intake.yml` 自动归档至 `feedback` 分支与 `INDEX.md`。

如果希望**普通用户完全无需 GitHub 账号**即可在软件内点一下「提交反馈」直接把文字和截图写入 `feedback` 分支，可免费部署本目录下的 `worker.js`（Cloudflare Workers 免费额度 10 万次/天）：

1. 在 GitHub 生成一枚仅限 `ojos0885/Lucern` 的 Fine-Grained Token，权限仅勾 `Contents: Read and write`。
2. 在 Cloudflare Workers 部署 `worker.js`，执行：
   ```bash
   wrangler secret put GITHUB_DISPATCH_TOKEN
   ```
3. 在打包或运行环境设置环境变量：
   ```bash
   LUCERN_FEEDBACK_RELAY_URL=https://<你的worker域名>
   ```
   设置后，客户端的 `POST /api/system/feedback` 会直接通过中转把反馈与截图静默写入 `feedback` 分支，无需暴露任何 GitHub Token 到客户端。

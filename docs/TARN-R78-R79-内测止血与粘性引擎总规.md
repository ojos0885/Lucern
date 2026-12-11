# TARN R78–R79 内测真机止血与 D30 粘性引擎总规

> **制定日期**：2026-11-22  
> **前置基线**：`main` `23d5dce`（R74–R77 全部合并）  
> **审计依据**：Post-R77 二轮深度代码审计与 8 项 `/grill-me` 锁定决策

---

## 一、 核心目标

彻底修复 R76/R77 在真实手机、桌面跨源网课与后台守护层遗留的 **4 处 P0 真机断层**（R78），并补齐面向 D30 留存的 **FSRS-6 算法、防逾期崩盘契约与零运维精选卡包冷启动生态**（R79）。

---

## 二、 分阶段实施蓝图

### 阶段一：R78 · 内测真机止血（分支 `feat/r78-beta-hardening-and-pwa`）
1. **Batch 78.1 · 后台守护与自动化闭环**
   - 新增 `deeptutor/services/practice/background_scheduler.py` 并注册至 `tarn_core/manifest.py`。
   - 接入 `deeptutor/api/main.py` `lifespan`：
     - 每 5 分钟巡检到期提醒时间段（15 分钟容错窗 + 按 `(date, HH:MM)` 幂等去重），自动触发 Bark/飞书/企微/Server酱。
     - 启动静默拉取 WebDAV（仅启用且开启自动同步时执行，先创建滚动快照再幂等合并）。
     - 每次复习写入后 30 秒防抖自动推送 WebDAV，应用退出前自动冲刷未推送变更。
2. **Batch 78.2 · 独立纯静态 HTTPS `TARN Pocket` PWA（Cloudflare Pages 一体化包）**
   - 新增 `dt-src/apps/pocket-pwa/`：
     - `public/index.html`、`manifest.webmanifest`、`sw.js`、`app.js`、`styles.css`：天然 HTTPS 安全上下文，iOS Safari / Android Chrome 100% 可装到桌面、支持离线 KaTeX + IndexedDB + FSRS 复习，**电脑完全关机也可地铁刷卡**。
     - `functions/api/webdav-proxy.js`：Cloudflare Pages 同源零日志代理，专破坚果云 WebDAV CORS 限制，严格限制公网 HTTPS 与防 SSRF（屏蔽私网/回环 IP），零持久化任何凭证；同时支持直连已开 CORS 的 Alist/Nextcloud 及 `.tarn-sync.json.gz` 离线快照文件导入导出兜底。
   - 桌面端 `PocketCompanionModal.tsx` 清晰区分「HTTPS 随身端（电脑关机可用）」与「局域网草稿纸直连模式」。
3. **Batch 78.3 · R77 网课工作台真机 4 项全闭环**
   - **1-Key 四合一**：`FirstRunModelWizard.tsx` 硅基流动预设自动绑定免费 `FunAudioLLM/SenseVoiceSmall` 为默认 STT（Chat + Vision + Embedding + STT 四合一）。
   - **音频双通道降级**：`learning-browser.mjs` 遇 `video.captureStream()` 跨源拦截或无音轨时，自动降级至 Electron 主进程 `desktopCapturer` 窗口/系统音频回环捕获。
   - **SQLite 持久化 + RAG**：新增 `lecture_sidecar_state` 表与 `GET/PUT /api/reading/browser-sidecar/state` 端点，切集/重启秒恢复笔记、字幕、章节与问答；`save-to-library` 同步写入/刷新知识库检索索引。
   - **刷题视频秒级回跳 + 内联 Mermaid**：`PracticeSession.tsx` 识别 `lecture:*` 卡片并提供「跳回网课 `[mm:ss]`」直达 `/learning/video-browser?url=...&t=...` 自动 seek；`BrowserStudySidecar.tsx` 复用 `Mermaid.tsx` 直接内联渲染视觉概念图谱。

### 阶段二：R79 · D30 强粘性引擎（分支 `feat/r79-fsrs6-and-retention-engine`）
1. **Batch 79.1 · FSRS-6（21 参数）向后兼容升级**
   - 升级 `deeptutor/learning/scheduler.py` 与 `deeptutor/services/practice/scheduler.py` 至 21 权重 FSRS-6（含同日短时复习稳定度公式与可训练遗忘衰减斜率 `w20`），完美向后兼容旧 19 权重与存量 SQLite 数据。
2. **Batch 79.2 · 防逾期崩盘与“今日 5 分钟保连胜契约”**
   - 新增逾期积压平滑分摊 API（将逾期卡均匀重排至未来 3/5 天，绝不清零记忆稳定度 `S`）与“今日 5 题极速热身保连胜”入口。
3. **Batch 79.3 · 零运维公共精选卡包库（`.tarnpack`）与 Anki `.apkg` 首日搬家**
   - 内置首批 5 套原创中英双语示范卡包（高等数学核心公式、线性代数特征值与矩阵分解、概率论高频陷阱、408 操作系统与计网核心、批判性阅读与论证逻辑），支持静态 JSON 远程清单扩展，并在首屏提供显眼的 Anki `.apkg` 一键迁入入口。

---

## 三、 严格门禁
- 仅保留 `en` / `zh` 严格双语（`npm run i18n:check` 100.0% strict）。
- `tarn_core` 零反向导入 `deeptutor.api`。
- 零秘密与运行期数据入库；每阶段全部单测、构建与体积预算全绿后提交并经确认合并至 `origin/main`。

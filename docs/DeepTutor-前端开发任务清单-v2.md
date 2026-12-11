# DeepTutor 前端开发与设计重构任务清单（v2.1 · Studio 改版规划 + 开源参考扩展）

> **编制日期**：2026-11-16  
> **适用仓库**：`Sdeeptutor/`（覆盖 `dt-src/web/`、`dt-src/DESIGN.md`、`dt-src/.agents/skills/deeptutor-ui/` 及 `deeptutor-home/desktop/` 原生壳与 `tools/`）  
> **设计前提**：依据「允许在现有 UI 基础上进行大幅度调整设计」与「先检索 GitHub 及开源生态优秀参考并扩展清单」，在守住 **Apache-2.0 许可安全、文档优先、引用高亮可核验、路由 JS 预算可控、Web 与 Codex 后端契约解耦** 的前提下完成体系化重设计。  
> **衔接文档**：[DeepTutor-UI开发规则升级与效果规划-供审查.md](./DeepTutor-UI开发规则升级与效果规划-供审查.md)、[DeepTutor-UI改造-开发清单.md](./DeepTutor-UI改造-开发清单.md)、[DeepTutor-审查包/05-开发与验收方法.md](./DeepTutor-审查包/05-开发与验收方法.md)

---

## 一、现状诊断：为什么需要一次结构性重构（基于 2026-11-16 代码实测）

对当前 `Sdeeptutor` 前端源码与桌面原生壳做全量测绘后，确认现有 UI 存在 **5 个架构与体验瓶颈**：

1. **双 UI 骨架遗留造成死代码与心智分裂**
   - `dt-src/web/app/layout.tsx` 同时引入 `classic/classic.css`（4 行）与 `modern/modern.css`（834 行），但 `dt-src/web/features/ui-layout/slots.tsx`（第 7 行）与 `lib/ui-layout.ts` 已锁死只用 `"classic"`，导致 `modernSlots`（`SidebarShell.tsx`、`CategoryNavigation.tsx`、`PageBar`）与大量 CSS 处于半闲置冗余状态。
2. **学习域入口碎片化，用户跳转成本高**
   - `/learning`（`LearningDashboard.tsx`）把 `LearningLaunchpad`（公考/冲刺/考研 + 视频/产出）、`ChapterResumeCard`、`TodayReviewCard`、视图切换、筛选胶囊、搜索栏、待办与工具方式卡片纵向平铺；而 `/calendar`、`/kanban`、`/co-writer`、`/notebooks`、`/knowledge-bases`、`/memory/*`、`/space/*` 又各自成页，缺少统一的「工作台驾驶舱」调度节奏。
3. **核心容器过重与样式治理欠账多**
   - `dt-src/web/features/chat/components/ChatWorkspace.tsx` 高达 **3,408 行**、`ReadingWorkspace.tsx` **899 行**；`features/notes/components/` 存在 **4 份**独立 CSS 文件（其中 `notes.css` 1,959 行仅映射了 `--bn-colors-editor-background` 与 `--bn-colors-editor-text`，未映射菜单/悬停/选中等 BlockNote CSS 变量且夹杂 `#00000014` 硬编码阴影）；
   - 全仓 `components/` + `features/` 的 `.tsx` 中存在 **185 处**硬编码十六进制色值（含 `ThemePreviewCard.tsx` 手写 `PALETTES` 与 `DESIGN.md` 分离），`components/`、`app/`、`features/` 内出现 **57 处** `backdrop-blur`（远超 `DESIGN.md` 同屏 `<= 2` 层合成约束）；
   - 双 `DESIGN.md` 分裂：`dt-src/DESIGN.md` 已升至 v2.0 五主题，`deeptutor-home/tools/design_lint.py` 仍指向旧 `DeepTutor-审查包/DESIGN.md`（v1.0）。
4. **核心学习与桌面体验尚有明显短板**
   - `PdfDocumentView.tsx` / `PdfPage.tsx` 缺少纸墨护眼模式（Text/EPUB 已有 `readerTheme`，唯独 PDF 夜间刺眼）；
   - `hooks/useChatAutoScroll.ts` 已实现 `ResizeObserver` / `MutationObserver` 跟随与用户上滑释放（`shouldAutoScrollRef`），但未向外暴露响应式滚动状态，缺少回底悬浮提示；
   - `lib/iframe-html.ts` 沙箱 Widget 缺少切主题实时桥接；
   - `lib/theme.ts` 未向 `<html>` 写入 `data-theme-mode`，导致系统深色+应用浅色时的视觉判断失效；
   - `deeptutor-home/desktop/native/attached.mjs`（第 178–182 行）仅把 `theme` 二分成 `dark` (`#1a1918`) 与暖米白 `light` (`#f7f2e8`)，且尚未采用无边框 `titleBarOverlay` 融合方案，导致 `snow`、`glacier`、`study` 原生窗框与启动/关闭画面视觉割裂。

---

## 二、外部标杆检索与可用素材库（2026-11-16 GitHub / 设计系统实证调研）

> **许可证红线（本项目 `pyproject.toml` 声明为 `Apache-2.0`）**：
> - **参考设计类（`AGPL-3.0` / 闭源产品）**：只借鉴产品交互、布局结构、设计原则与 CSS 思路，**严禁直接复制其源码**；
> - **可参考/按需吸收模式类（`MIT` / `CC0` / 零依赖规范）**：可在兼容许可证与不击穿 `route_budgets.mjs` 前提下提取局部模式或轻量 SVG 资产（仍遵循不新增重型运行时依赖的原则）。

### 2.1 对标开源项目与交互借鉴矩阵

| 领域 | 标杆项目 / 仓库（GitHub 实测数据） | 许可证 | 值得 DeepTutor Studio v2 吸收的具体设计与架构模式 | 落入任务 |
| :--- | :--- | :--- | :--- | :--- |
| **AI 桌面端 & 主题** | **[CherryHQ/cherry-studio](https://github.com/CherryHQ/cherry-studio)**（53,558★） | AGPL-3.0 *(仅作 UX 参考)* | 多模型/知识库桌面工作台形态：主图标导轨 + 上下文主题侧栏 + 极简专注模式切换、主题变量的自定义覆盖结构、Electron 无边框窗口融合 | `F1-1`, `F3-3`, `F4-1`, `F4-3` |
| **AI 对话壳与产物停靠** | **[lobehub/lobe-ui](https://github.com/lobehub/lobe-ui)**（2,273★） & **[lobehub/lobehub](https://github.com/lobehub/lobehub)**（85,619★） | MIT (`lobe-ui`) | `ConsoleShell` / `FilterSidebar` 可调分栏、动态产物停靠面板（`Artifact` 侧栏随生成流挂载而不打断阅读） | `F1-1`, `F2-1` |
| **Sources-Reader-Studio 三栏** | **[lfnovo/open-notebook](https://github.com/lfnovo/open-notebook)**（42,013★） / NotebookLM | MIT | 左「资料作用域（Sources）」→ 中「原文/产物检查区」→ 右「对话与笔记工作室（Studio）」明确边界，强化上下文作用域可信感 | `F1-1`, `F2-1`, `F2-2` |
| **科研文献双栏引用** | **[khoj-ai/openpaper](https://github.com/khoj-ai/openpaper)**（524★） | AGPL-3.0 *(仅作 UX 参考)* | FastAPI + Next.js + PDF 伴学双栏、流式内联引用标签与点击/悬停直跳对应文献段落的闭环 | `F2-6` |
| **现代电子书 / PDF 阅读器** | **[readest/readest](https://github.com/readest/readest)**（26,350★） | AGPL-3.0 *(仅作 UX 参考)* | 极简 Adwaita 风格克制阅读顶栏、Light/Dark/Sepia/E-ink 多纸面、**Parallel Read 并行同步对照**与字体/排版强接管 | `F2-4`, `F2-5`, `F2-7` |
| **学术精读与标注** | **[zotero/zotero](https://github.com/zotero/zotero)**（15,959★） & **[agentcooper/react-pdf-highlighter](https://github.com/agentcooper/react-pdf-highlighter)**（1,415★） | MIT (`react-pdf-highlighter`) | 缩略图/大纲/标注索引三视图、**「Locked Mode」连续高亮不重置工具条**、标注拖入笔记保留源页锚点、夜间阅读保护插图防负片 | `F2-5`, `F2-8` |
| **AI 聊天工程组件** | **[vercel/ai-elements](https://github.com/vercel/ai-elements)** / **[assistant-ui/assistant-ui](https://github.com/assistant-ui/assistant-ui)**（13,258★） / **[stackblitz-labs/use-stick-to-bottom](https://github.com/stackblitz-labs/use-stick-to-bottom)**（784★） | MIT | `use-stick-to-bottom` 的 `ResizeObserver` + 上滑让位 + 回底胶囊；`<ChainOfThought>` / `<Reasoning>`（结算自动收敛）；`<Checkpoint>` 节点回溯 | `F2-3` |
| **组件分层与微动效** | **[shadcn-ui/ui](https://github.com/shadcn-ui/ui)**（128,293★） / **[cosscom/ui](https://github.com/cosscom/ui)**（10,862★） / **[shadcnblocks/kibo](https://github.com/shadcnblocks/kibo)**（3,985★） / **[ibelick/motion-primitives](https://github.com/ibelick/motion-primitives)**（6,972★） | MIT | Collapsible Icon Rail（Sidebar-07 范式）、`Primitives → Particles → Atoms` 抽离、`cmdk` 全局动作面板、基于 `framer-motion` 的克制微动效 | `F1-1`, `F1-4`, `F2-3` |
| **间隔重复与学习驾驶舱** | **[andymatuschak/orbit](https://github.com/andymatuschak/orbit)**（1,841★） & RemNote / MarginNote / Heptabase | MIT/参考 | 「可编程注意力」队列（显示**预估剩余分钟数与分段进度环**而非焦虑总题数）；作答卡片上方保留可折叠**出处原文上下文窗** | `F1-3`, `F2-9` |
| **块级笔记与双向链接** | **[toeverything/AFFiNE](https://github.com/toeverything/AFFiNE)**（74,572★） / **[siyuan-note/siyuan](https://github.com/siyuan-note/siyuan)**（47,255★） / BlockNote | AGPL/MIT | BlockNote `.bn-root` 完整 `--bn-colors-*` 主题映射；卡片/白板关联思维与页内引用反链预览 | `F2-8` |

### 2.2 高性价比设计系统、色阶、材质与视觉素材选型

1. **视觉克制原则（Vercel Geist & Linear App UI）**
   - **Linear 退让原则（"Don't compete for attention you haven't earned"）**：把左侧导航与辅助面板的背景对比度、边框权重整体压低一档，仅在悬停或选中时浮现，把视觉对比度留给正文、PDF 页面与亮黄证据高亮；
   - **Vercel Geist 表面阶梯**：普通卡片与面板尽量用 `1px` 发丝线（`box-shadow: 0 0 0 1px ...` 或细边框）+ 明度阶梯区分层次，减少大阴影，UI 主字重封顶在 `600`（Semibold）保持工具感，彩色仅作交互与状态“标点”。
2. **颜色与纸张质感素材（零外部重资源）**
   - **OKLCH 感知等亮阶梯（参考 [radix-ui/colors](https://github.com/radix-ui/colors)，1,737★ MIT）**：用于校验 `light / dark / snow / glacier / study` 的 hover / muted / border 亮度递增幅度，保证 5 套主题在切换控件状态时感知对比度一致；
   - **纯 CSS SVG `feTurbulence` 纸张肌理（Paper Grain）**：利用 `<svg>` 内联 `data:image/svg+xml` 噪点滤镜（`opacity: 0.035–0.04`，零网络请求、~200 字节），仅轻敷于 `study` 书斋纸面与 `light` 暖纸背景，带来印刷级纸张温度（高对比模式与打印自动禁用）。
3. **图标与空状态插画素材库（严禁引入 Lottie）**
   - **功能图标**：继续复用已安装的 **[lucide-icons/lucide](https://github.com/lucide-icons/lucide)**（25,787★，通过 `lucide-react` 按需 tree-shake），特殊双色/教学图形可按需取单个 **[tabler/tabler-icons](https://github.com/tabler/tabler-icons)**（22,693★ MIT）静态 SVG；
   - **空状态/引导页轻量插画（`< 4 KB` 内联静态 SVG）**：从 **unDraw**（免署名开源许可）、**Open Peeps / Open Doodles**（CC0 公共领域）挑选或定制极简线条插画，**剥离固定色值改为 `currentColor` + `--primary` / `--muted-foreground` 双色响应**，随 5 套皮肤无缝变色，不增加 JS 路由负担。

---

## 三、总体改版目标：**DeepTutor Studio v2**

将 DeepTutor 从“多页拼装的 AI 聊天 + 工具箱”重塑为 **三栏自适应、文档与学习任务居中、Web 与 Electron 原生桌面一体同色** 的学习工作台：

* **统一工作台壳层（App Frame 2.0）**：收编 `classic`/`modern` 冗余，建立「极简主导轨 Rail + 上下文可折面板 + 紧凑上下文顶栏 + `⌘K` 全局动作中枢」；
* **四大学习心智域**：`对话辅导` · `沉浸精读与教材` · `刷题与冲刺` · `笔记与知识库`（将 `/calendar`、`/kanban` 融入学习驾驶舱与侧栏上下文）；
* **五套品牌皮肤完整体验**：在保住 `snow / light / dark / glacier / study` ID 不破坏兼容的前提下，引入 Linear/Geist 退让表面法则、纸张肌理、PDF 纸墨隔离、HTML Widget 实时主题桥与 Electron Windows 11 无边框标题栏同色融合；
* **严守前端性能与协同边界**：维持 `dt-src/web/scripts/route_budgets.mjs` 路由 JS 预算（`/chat <= 1,060 KB`、`/learning/reading/[workspaceId]/sessions/[sessionId] <= 1,220 KB`、`ROOT_SHELL_BUDGET_KB = 390`），并明确标出每项任务中需由 **Codex（后端）** 配合的 API/Schema 契约点。

> **协作标签约定**
> - `【前端独立】`：仅修改 `dt-src/web`、`dt-src/DESIGN.md`、`deeptutor-home/desktop` 等前端/桌面壳文件；
> - `【需 Codex 配合】`：涉及后端 Pydantic Schema / API 路由改动（改完须跑 `cd dt-src/web && npm run contracts:generate`）；
> - `【Web + 原生联动】`：需同步修改 `dt-src/web` 与 `deeptutor-home/desktop/`（`attached.mjs`、`splash-server.py`、`close-panel.*`、`preload.js`）。

---

## 四、分阶段前端开发任务清单

### Phase 0 · 设计系统底座清理、规则收口与积压闭环（P0 · 先修尺子再大改 · **2026-11-16 已落地并推入 `main`**）

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F0-1**<br>`✅ 已完成` | **唯一令牌源收口与 Lint 工具对齐** | `【前端独立】` | `dt-src/DESIGN.md`<br>`deeptutor-home/tools/design_lint.py`<br>`deeptutor-home/tools/dt-design-check.py` | 1. 正式将 `docs/DeepTutor-审查包/DESIGN.md` 标为历史归档；<br>2. 修改 `design_lint.py` 改读 `dt-src/DESIGN.md`（v2.0 五主题）与 `app/design-tokens.css`（并同步更新 `dt-design-check.py` 五主题与 `--static-only` 离线检查）；<br>3. 增加 **5 主题 WCAG AA 对比度自检**（163/163 通过，含 `study` 墨绿侧栏、`glacier` 合成背板与 `#FFDD00` 引用高亮）。 |
| **F0-2**<br>`✅ 已完成` | **清除双 UI 壳层历史包袱** | `【前端独立】` | `dt-src/web/app/layout.tsx`<br>`dt-src/web/app/workspace-surfaces.css`<br>`dt-src/web/components/common/BillingBudgetNotifierLazy.tsx` | 1. 抽取 `modern.css` 中经典壳仍在使用的共享表面/音影样式至 `app/workspace-surfaces.css`（补齐 `:root`/`.dark` `--dt-ink` 与 `--dt-shadow-*` 生效范围）；<br>2. 删除闲置 `features/ui-layout/modern/`（`index.ts`、`tokens.ts`、`modern.css`）及 `[data-ui-layout="modern"]` 死规则，并拆分 `BillingBudgetNotifierLazy` 保住 `root-app-shell` 预算（388/390 KB）。 |
| **F0-3**<br>`✅ 已完成` | **三层色值治理与散落样式瘦身** | `【前端独立】` | `dt-src/web/scripts/design-tokens.mjs`<br>`dt-src/web/lib/design-palettes.ts`<br>`dt-src/web/components/settings/ThemePreviewCard.tsx`<br>`dt-src/web/components/notebook/NotebookConsole.tsx` | 1. 扩展 `design-tokens.mjs` 输出 `lib/design-palettes.ts`，**消除 `ThemePreviewCard.tsx` 38 处手写 `PALETTES` 字面色**；<br>2. 将 `NotebookConsole.tsx` `SWATCHES` 与列表/动作回退色并入 `--folder-*`（保持测试覆盖）；<br>3. 清退非模态卡/拾取器/悬浮弹层冗余 **`backdrop-blur`**（从 41 文件 / 57 处降至仅 12 处全屏模态遮罩/正则，符合同屏 `<= 2` 层）。 |
| **F0-4**<br>`✅ 已完成` | **主题 DOM 双契约与 `data-theme-mode` 修复** | `【前端独立】` | `dt-src/web/lib/theme.ts`<br>`dt-src/web/components/ThemeScript.tsx`<br>`dt-src/web/vendor/thinking-orbs/theme.ts` | 1. 在 `ThemeScript.tsx` 与 `lib/theme.ts` 同步维护 `data-theme="<resolved>"` 与 `data-theme-mode="light" \| "dark"`（保持 `.dark`/`.theme-*` class 完全兼容既有单测）；<br>2. 更新 `vendor/thinking-orbs/theme.ts` 的 `ancestorTheme()` 与 `MutationObserver`，修复“OS 深色 + 应用浅色”时思考球误落深色基底的问题（补齐回归单测）。 |
| **F0-5**<br>`🟡 代码与单测已完成` | **交接包 `20261115` 既改未验项收尾与清单裁剪** | `【Web + 原生联动】` | `dt-src/web/lib/chapter-read.ts`<br>`dt-src/web/components/reading/workspace/SourceNavigator.tsx`<br>`dt-src/web/components/reading/workspace/ReadingWorkspace.tsx`<br>`dt-src/web/features/settings/store/SettingsStore.tsx`<br>`docs/DeepTutor-UI改造-开发清单.md` | 1. 补齐 `ThemePreviewCard.tsx` → `SettingsStore.tsx`（`applyUi`）点击中心 `{ x, y }` `origin` 圆形揭示透传；<br>2. 为 `SourceNavigator.tsx` 补充「已读 X / N 章节」汇总与多语种词条（11 语种全过），修正 `lib/chapter-read.ts` 的 `shared/storage` 边界与 React 19 ESLint 报错，并将 `ReadingWorkspace.tsx` 瘦身至 875 行（修复 `test:node` 2 项既有架构失败为 1383/1383 全过）；<br>3. 在 `DeepTutor-UI改造-开发清单.md` 正式裁剪 `P3-10`、`P3-12` 并明确 `P3-4` 走静态 SVG；真实桌面窗真机截图留待部署阶段与 Phase 4 一并收口。 |

> **Phase 0 门禁实测快照（`ef1d695` + `bb4660c`）**：`design_lint.py` **163/163 通过**、`dt-design-check.py --static-only` **1/1 通过**、`design:check` / `contracts:check` / `architecture:check`（1281 模块 0 违规） / `typecheck` / `lint`（0 error） / `i18n:check`（5369/5369 100%）全通过；`test:node` **1383/1383**（0 fail）；`build` + `perf:check` **10/10** 全在预算内（`root-app-shell` 388/390 KB）；全量 Vitest `297/300` 文件、`1623/1627` 用例通过（涉及及并发重跑 `9/10` 过，仅存既有基线 `learner-card-math.spec.tsx` 冷启动异步渲染 >1s 门限待独立跟进，其余零新回归）。

---

### Phase 1 · App Frame 2.0：工作台骨架与信息架构大改版（P1 · 视觉降噪与导航重组 · **2026-11-16 已完成代码与本地桌面端部署，并推入 `main`**）

> 参考 `shadcn-ui/ui`（Sidebar-07）、Linear "Receding Chrome" 与 `lfnovo/open-notebook` 工作台结构，已完成双层自适应导轨、`44px` 统一上下文顶栏、`/learning` 3 卡驾驶舱与全局 `⌘K` 命令中枢改造，并部署至本地桌面端 `runtime-studio-phase1`。

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F1-1**<br>`✅ 已完成` | **重设计「双层自适应导轨壳层（Icon Rail + Context Panel）」** | `【前端独立】` | `dt-src/web/lib/studio-domains.ts`<br>`dt-src/web/app/studio-shell.css`<br>`dt-src/web/components/layout/AppShell.tsx`<br>`dt-src/web/components/sidebar/StudioAccountMenu.tsx`<br>`dt-src/web/features/ui-layout/classic/ClassicSidebarShell.tsx` | 1. **导航降维 + 视觉退让**：设计 `52px` 极简图标主导轨 + 可折/可拖 `240–320px`（默认 `256px`）上下文面板，采用 Linear 低噪音底色与发丝分隔，把当前 10+ 平铺侧栏项收敛为 **4 个核心学习域**（对话辅导 / 精读与教材 / 刷题与冲刺 / 笔记与知识库）+ 底部账户与设置区；<br>2. **上下文联动**：切域时面板自动呈现高频列表（会话树 / 教材目录与学习驾驶舱 / 卷库与备考 / 笔记本与知识库），保留既有会话分组拖拽、批量删除与阅读视口；<br>3. 移动端 `< 768px` 保持遮罩抽屉、`inert` 焦点隔离与 `44×44px` 触达热区，严守 `ROOT_SHELL_BUDGET_KB <= 390`（实测 `390 / 390 KB`）。 |
| **F1-2**<br>`✅ 已完成` | **打造统一轻量「工作区上下文顶栏（Workspace Header, 44px）」** | `【前端独立】` | `dt-src/web/lib/studio-chrome.ts`<br>`dt-src/web/components/layout/StudioWorkspaceHeader.tsx`<br>`dt-src/web/components/layout/StudioHeaderPopovers.tsx`<br>`dt-src/web/components/sidebar/WorkspaceSidebar.tsx`<br>`dt-src/web/app/workspace-surfaces.css` | 1. 统一放置「工作区切换器 + 紧凑面包屑 (`PageChrome` 槽位) + `publishStudioTaskStatus` 运行中任务微胶囊 + 5 主题+System 快速切换弹层（含中心圆形揭示）+ `⌘K` 触发器 + 专注模式开关（`Esc` 退出）」；<br>2. 已预留 `[data-desktop-shell="true"]` 与 `[data-window-drag]` / `[data-no-drag]` 兼容挂钩（衔接 `F4-3`），在阅读/笔记等自有顶栏路由自动退让隐藏并抑制加载占位；<br>3. 仅对 `.dt-studio-header` 标定 `[data-liquid-surface="toolbar"]`。 |
| **F1-3**<br>`✅ 已完成` | **重塑 `/learning` 为「今日学习驾驶舱（Learning Cockpit）」** | `【前端独立】` | `dt-src/web/components/learning/LearningCockpitHero.tsx`<br>`dt-src/web/components/learning/LearningDashboard.tsx`<br>`dt-src/web/tests/studio-cockpit-and-palette.spec.tsx` | 1. **参照 `andymatuschak/orbit` 去焦虑队列设计**：将顶部入口大拼盘重塑为「3 卡驾驶舱 Hero + 延后加载扩展面板与资源网格」：<br>   - ① **断点续学卡**：读取 `learningLibrary`/`recentLearningActivity` 显示上次停留章节/进度并直达阅读，配合 `aria-describedby` 避免与 `#learning-recent` 链接角色碰撞；<br>   - ② **今日注意队列与双环进度**：使用双环 SVG `<ProgressRing />`（掌握度与活跃度）+ `useAnimatedNumber` 待复习与预估分钟数；<br>   - ③ **备考冲刺与近期任务**：融合 `useTaskBoard()` 本周待办原地勾选与「备考冲刺 / 周计划」切换卡，零未授权挂载请求，保留既有错误提示。 |
| **F1-4**<br>`✅ 已完成` | **升级全局 `⌘K` 命令与动作中枢** | `【前端独立】` | `dt-src/web/lib/studio-commands.ts`<br>`dt-src/web/components/sidebar/CommandPalette.tsx`<br>`dt-src/web/components/common/CommandPalette.tsx`<br>`dt-src/web/features/chat/components/ChatWorkspace.tsx` | 1. 借鉴 Linear / Raycast 模式，将统一动作注册表接入全局导航面板与 `/chat` `ChatWorkspace` 面板：支持一键切换 5+1 皮肤（`snow / light / dark / glacier / study / system`）、切换 Zen 阅读、切换 PDF 纸墨模式、直达笔记本 / 公考刷题 / 考前冲刺 / 外观与排版设置；<br>2. 全量 11 语种词条补齐（严格语种 `100.0%`）；保留 IME composition 中文输入法 `Enter` 拦截、`Esc` 单层消费 `stopPropagation()` 与安全的 `.dt-palette` 焦点回返。 |

> **Phase 1 收官实测与本地桌面部署快照（`bb461d8` + 本轮）**：Vitest 目标集 **9 文件 43/43 通过**、`design_lint.py` **163/163 PASS**、`dt-design-check.py --static-only` **1/1 PASS**、`design:check` / `contracts:check` / `architecture:check`（1293 模块 0 违规） / `typecheck`（0 err） / `lint`（0 err） / `i18n:check`（严格语种 100.0%） / `test:node` / `build`（53 页） / `perf:check`（10/10，`root-app-shell` 390/390 KB）；已于本地桌面运行目录 `default-workspace/deeptutor-home/runtime-studio-phase1` 完成三项桌面补丁、`dt-smoke.py`（14 项 11 通过 3 既有环境警告 0 失败）、HTTP/静态资源与无头 Edge（`1440×900` & `390×844`，`dark` / `study`、`overflowX: 0`、0 `pageerror`）实测。

---

### Phase 2 · 三大主战场深度重设计（P1–P2 · 改出高辨识度核心体验 · **2026-11-16 已完成代码与本地桌面端部署，并推入 `main`**）

#### 2A · `/chat` 对话与 AI 辅导工作台重构

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F2-1**<br>`✅ 已完成` | **拆解 3,408 行 `ChatWorkspace.tsx` + 支持可停靠右侧产物/原文栏** | `【前端独立】` | `dt-src/web/features/chat/components/ChatWorkspace.tsx`<br>`ChatWelcomeStage.tsx` / `ChatConversationPane.tsx` / `ChatCompanionDock.tsx`<br>`dt-src/web/components/chat/preview/FilePreviewDrawer.tsx` | 1. 已拆分为 `ChatWelcomeStage`、`ChatConversationPane`、`ChatCompanionDock` 与 `useChatStageCopy`（命名空间 `locales/{en,zh}/chat-stage.json`），保留 `canResendLastTurn={state.lastTurnFailed}`（兼容 `chat-resend-failed-turn.test.ts`）；<br>2. **参考 `lobe-ui` & `vercel/ai-elements` `<Artifact>` 交互**：`ChatCompanionDock` 承接右侧伴学停靠与预览抽屉（7 组选择器、`SaveToNotebookModal`、`PageCustomizeDialog`、`FilePreviewDrawer`、`SessionViewerPanel`）；<br>3. 通过 `npm run perf:check`（`/chat` = `1030 / 1060 KB`，`root-app-shell` = `390 / 390 KB`）。 |
| **F2-2**<br>`✅ 已完成` | **重设计「上下文启动台（Workspace Launchpad）」与双色 SVG 空状态** | `【前端独立】` | `dt-src/web/features/chat/components/ChatWelcomeStage.tsx`<br>`dt-src/web/components/chat/home/ChatComposer.tsx`<br>`dt-src/web/locales/{en,zh}/chat-stage.json` | 1. 落地居中启动台 + 4 枚快捷上下文芯片（教材 / 知识库 / 题库 / 收藏）；<br>2. 内置 `<= 2 KB` 双色 `StudyDeskVignette` SVG（`currentColor` 自动跟随主题切换，无 Lottie，零字节增量写入 `app.json`）。 |
| **F2-3**<br>`✅ 已完成` | **AI 流式体验、`<Reasoning>` 收敛与回底胶囊升级** | `【前端独立】` | `dt-src/web/hooks/useChatAutoScroll.ts`<br>`dt-src/web/features/chat/components/ChatConversationPane.tsx`<br>`dt-src/web/features/chat/messages/UsageFooter.tsx` | 1. `useChatAutoScroll.ts` 保持 `#2072` 拖动防抖（`SCROLLED_AWAY_THRESHOLD = 40`）并发出响应式 `isScrolledAway`，驱动 `[data-follow-pill="true"]` 胶囊显示；<br>2. `UsageFooter.tsx` 胶囊数值复用 `useAnimatedNumber`，弹窗分栏保持即时 `number(shown.total_tokens)`，严守无障碍降噪准则。 |

#### 2B · `/learning/reading` 沉浸式阅读与视频学习工作台重构

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F2-4**<br>`✅ 已完成` | **三态预设工具条 + 单键 `F` 专注阅读（Zen Mode）** | `【前端独立】` | `dt-src/web/components/reading/workspace/ReadingWorkspace.tsx`<br>`ReadingWorkspaceActions.tsx` / `useReadingPanelLayout.ts`<br>`dt-src/web/locales/{en,zh}/reading-studio.json` | 1. 抽出 `ReadingFocusBar` 与 `useReadingFocusKey`（`ReadingWorkspace.tsx` 保持 `886 < 900` 行）；桌面端顶栏接入 `[data-reading-presets="true"]` 三态预设分段开关，严格保留 `useReadingPanelLayout` 手动拖拽栏宽；<br>2. 绑定单键 `F` 切换专注模式并维持 `< 1024px` 响应式降级。 |
| **F2-5**<br>`✅ 已完成` | **PDF 纸墨三态引擎（`auto / sepia / night`）+ Zotero 级连续标注防失真** | `【前端独立】` | `dt-src/web/components/reading/ReaderPane.tsx`<br>`PdfDocumentView.tsx` / `PdfPage.tsx` / `AnnotationLayer.tsx`<br>`dt-src/web/app/globals.css` | 1. 将 `readerTheme`（`auto` / `sepia` / `night`）滤镜**严格隔离至 `.dt-pdf-page > canvas`**，保证 `.textLayer` 与高亮热区坐标零偏移，并在 `AnnotationLayer` 应用 `mix-blend-screen forced-colors:mix-blend-normal`；<br>2. 接入 `lockedHighlight` / `lockedColor`（`dt.reader.lockedHighlight`/`lockedColor`）实现连续划词高光自动落标；`/learning/reading/...` = `968 / 1220 KB`。 |
| **F2-6**<br>`✅ 已完成` | **「问答 ↔ 原文」双向悬停共振 + 原位标注反链** | `【前端独立】` | `dt-src/web/components/chat/home/CitationSources.tsx`<br>`dt-src/web/lib/reading-reader-action.ts`<br>`dt-src/web/components/reading/ReaderPane.tsx` & `AnnotationLayer.tsx` | 1. 在 `CitationSources` → `ReaderPane` → `PdfDocumentView` → `AnnotationLayer` 打通 `CITATION_HOVER_EVENT`（`dt:citation-hover`）与 `.dt-citation-resonance`；<br>2. 完整保留 `.dt-reader-flash` 落页静止高亮与 `ReaderReturnBar` 返回链路。 |
| **F2-7**<br>`✅ 已完成` | **音视频学习舞台 & 原文/解析并行对照升级（含 `V02`/`V03`/`V07`）** | `【前端独立】` | `dt-src/web/components/reading/workspace/MediaReadingStage.tsx`<br>`VideoCourseTools.tsx`<br>`dt-src/web/locales/{en,zh}/video-learning.json` | 1. 在 `MediaReadingStage.tsx` 新增 `[data-testid="media-freeze-ask"]`（暂停并带 `[MM:SS]` 时间码分发 `READER_ASK_EVENT`，保留 `Add segment note` 无障碍标签），强化 `[data-player-recovery="true"]` 与空安全滚动；<br>2. 在 `VideoCourseTools.tsx` 完整落地 B03 选集状态机（`complete`/`partial`/`stale`/`ambiguous`/`needs_playlist`/`unavailable`）、`duplicate_of`/`unavailable_reason`、`activePosition` 单一 `aria-current="true"`，并合入 PR #8 B04 `display_source`、`transcription_required` 与显式重试链路。 |

#### 2C · `notes` 富文本笔记、`co-writer`、`gongkao` & `practice` 专题工作流重构

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F2-8**<br>`✅ 已完成` | **彻底融合 BlockNote 主题令牌 + 打通「阅读/错题 → 笔记卡片」** | `【前端独立】` | `dt-src/web/features/notes/components/notes.css`<br>`note-workspace.css` / `note-library.css`<br>`NoteWorkspace.tsx` | 1. 将 `.dt-note-editor` 的 `--bn-colors-{menu,tooltip,hovered,selected,disabled,shadow,border,side-menu}*` 全量绑定到 `--dt-*` 主题令牌；<br>2. 消除硬编码十六进制色与阴影（全仓十六进制字面量 `406 -> 386`），完善 `.dt-note-backlinks-list` 反链徽章。 |
| **F2-9**<br>`✅ 已完成` | **重设计公考 / 刷题 / 冲刺专注做题台（Orbit 上下文嵌入模式）** | `【前端独立】` | `dt-src/web/components/learning/practice/PracticeSession.tsx`<br>`PracticeInsights.tsx` | 1. 升级响应式双栏布局（`max-w-5xl`，右栏 sticky 收纳可折叠 Orbit `[data-practice-source-context="true"]`、`EvidenceBadge`、`HintPanel`）；<br>2. 增加 `data-practice-stage` 四态徽章、`1–9`/`a–z` MCQ 快捷键及 `PracticeInsights` `useAnimatedNumber` 正确率展示。 |

> **Phase 2 门禁与本地桌面交付快照（Round 34 · 变基对齐 PR #8 后实测）**：Vitest 目标集（15 文件）**`140 / 140` 通过**、`design_lint.py` **163/163 通过**（0 警告 0 失败）、`dt-design-check.py --static-only` **1/1 通过**（`78/78` tokens，5 主题齐全）、`design:check` / `contracts:check` / `architecture:check`（1,303 模块 / 4,299 依赖 / 0 违规） / `typecheck`（0 err） / `lint`（0 err） / `i18n:check`（`en`/`zh` 等 8 严格语种 `5408/5408 100.0%`） / `test:node`（**`1,385/1,385`**） / `build` / `perf:check`（**`10/10 OK`**，`root-app-shell` `390/390 KB`）；本地桌面运行目录已部署并切换为 `default-workspace/deeptutor-home/runtime-studio-phase2`（含三项桌面补丁），`dt-smoke.py`（14 项 11 通过 3 警告 0 失败）、全路由 **HTTP 200**、无头 Edge 三视口（`1280×720` / `1440×900` / `390×844`）`0 pageerror` & `overflowX=0` 验证完成。

---

### Phase 3 · 主题深化、纸张肌理、异构表面与零 JS 现代 CSS 工程（P2 · **2026-11-16 已完成代码与本地桌面端部署，并推入 `main`**）

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F3-1**<br>`✅ 已完成` | **沙箱 `srcdoc` Widget 实时主题桥接** | `【前端独立】` | `dt-src/web/lib/iframe-html.ts`<br>`dt-src/web/components/visualize/VisualizationViewer.tsx`<br>`dt-src/web/tests/iframe-html.test.ts` | 1. 在 `iframe-html.ts` 初始拼装注入 `<meta name="color-scheme" data-dt-color-scheme>` 与 `--dt-bg/fg/accent/border`（通过 zero-specificity `:where(html[data-dt-theme-follow="true"] body)` 与启动背景检测保护作者显式背景）；<br>2. 在 `HtmlRenderer` 与 `PluginIframeRenderer` 订阅主题变更并通过 `postMessage('dt:theme-change')` 原地换肤，**零 `srcdoc` 重写**，交互状态不丢失。 |
| **F3-2**<br>`✅ 已完成` | **外观系统升级：`System` 浅/深自定义配对 + 全局正文排版开关** | `【需 Codex 配合】` | `dt-src/web/features/settings/sections/AppearanceSettingsSection.tsx`<br>`dt-src/web/features/settings/store/SettingsStore.tsx`<br>`dt-src/web/lib/theme.ts`<br>`dt-src/web/components/ThemeScript.tsx` | 1. 接入后端 `C-1` 已发布的 `system_light_theme`、`system_dark_theme` 与 `prose_font` 字段，在设置页提供「跟随系统·浅/深配对」与「学习正文排版字体（Geist 无衬线 / Lora 书斋衬线）」实时预览与持久保存；<br>2. 仅作用于 `.dt-learning-prose:not(.dt-reader-content)`，完整保留阅读器独立设定与 `ThemeScript` 首帧防闪烁；结合 `RootEffectsLazy` 保住 `root-app-shell` `390/390 KB`。 |
| **F3-3**<br>`✅ 已完成` | **「书斋 v2」纸张肌理、多语种字体栈与暗色防光晕** | `【前端独立】` | `dt-src/DESIGN.md`<br>`dt-src/web/app/study.css`<br>`dt-src/web/app/learning-typography.css` | 1. 为 `study` 与默认 `light` 主画布 `.dt-app-main` 叠入极轻量 **纯 CSS `feTurbulence` SVG 纸纹**（透明矩阵 `0.032 <= 0.035`，`forced-colors` 与打印自动禁用，0 外部资产）；<br>2. `.dark .dt-learning-prose:not(.dt-reader-content)` 引入 `-webkit-font-smoothing: antialiased` 防白字光学膨胀；补全 `:lang(zh-TW)` / `:lang(ja)` / `:lang(ko)` CJK 字体栈并改用 CSS 逻辑属性。 |
| **F3-4**<br>`✅ 已完成` | **零 JS 现代 CSS 稳定性三件套与原生动效基建** | `【前端独立】` | `dt-src/web/app/globals.css`<br>`dt-src/web/app/liquid-overlays.css` | 1. 在桌面指针环境主要滚动容器统一 `scrollbar-gutter: stable` 与 `overscroll-behavior: contain`；<br>2. `.dt-tray-popover` / `[data-liquid-surface]` 采用 `@starting-style` + `transition-behavior: allow-discrete`，`details.dt-reveal-accordion` 渐进采用 `@supports (interpolate-size: allow-keywords)`；<br>3. 完整落实 `prefers-reduced-motion`、`prefers-reduced-transparency`、`forced-colors`、`pointer: coarse`（44px）四态降级。 |

> **Phase 3 门禁与本地桌面交付快照（Round 35）**：Vitest（9 文件）**`83 / 83` 通过**（含 `phase3-studio.spec.tsx` 4/4）、`test:node` **`1,386/1,386`**、`design_lint.py` **163/163 PASS**、`dt-design-check.py --static-only` **1/1 PASS**（78/78 tokens）、`design:check` / `contracts:check` / `architecture:check`（1,308 模块 / 4,306 依赖 / 0 违规） / `typecheck`（0 err） / `lint`（0 err） / `i18n:check`（5408/5408 100.0%） / `build` / `perf:check`（**`10/10 OK`**，`root-app-shell` `390/390 KB`）；本地桌面端切换至 `runtime-studio-phase3`（三项补丁 + `dt-smoke.py` 14 项 11 通过 3 警告 0 失败 + 10 路由 HTTP 200 + 三视口 `overflowX=0` / `0 pageerror`）。

---

### Phase 4 · Web ↔ Electron 桌面原生壳一体化融合（P1–P2 · **2026-11-16 已完成代码、本地桌面端部署并已推入 `main`**）

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F4-1**<br>`✅ 已完成` | **打通 5 主题桌面原生窗口与启动/关闭全链路同色** | `【Web + 原生联动】` | `deeptutor-home/desktop/native/theme-palettes.mjs`<br>`deeptutor-home/desktop/native/attached.mjs`<br>`deeptutor-home/desktop/splash-server.py`<br>`deeptutor-home/desktop/splash-v2/{preroll,index}.html`<br>`deeptutor-home/desktop/native/close-panel.*` | 1. 抽出共享 5 主题调色盘 `theme-palettes.mjs`（完整支持 `snow` / `light` / `dark` / `glacier` / `study` 及 `system_light_theme` / `system_dark_theme` 配对），同步映射到 `BrowserWindow.backgroundColor`、`bootVeil`、`preroll.html`、`splash-v2` 与 `close-panel`；<br>2. 优化浅色/雪白/书斋/冰川底色下 `.spine` / `.panel` / 次按钮 `color-mix` 对比度，确保 `preroll` → `splash-v2` → `bootVeil` → Next.js 首帧平滑溶解过渡。 |
| **F4-2**<br>`✅ 已完成` | **补齐桌面开屏 `splash-v2` 真机四态截图闭环** | `【Web + 原生联动】` | `docs/DeepTutor-审查包/preview/splash-v2-*.png`<br>`docs/DeepTutor-UI改造-开发清单.md` | 在 live `splash-server.py` 与无头 Edge 上完成 P0-3 遗留的 **4 张验收截图**（`splash-v2-1440.png` `dark`、`splash-v2-390.png` `study`、`splash-v2-fail.png` `snow`、`splash-v2-reduced-motion.png` `glacier` 静帧）与五主题 `close-panel` 验证，并在 `DeepTutor-UI改造-开发清单.md` 将 `P0-3` 关闭为 `✅`。 |
| **F4-3**<br>`✅ 已完成` | **Windows 无边框融合标题栏 `titleBarOverlay`（IPC 实时随主题变色）** | `【Web + 原生联动】` | `deeptutor-home/desktop/native/attached.mjs`<br>`deeptutor-home/desktop/native/learning-browser-preload.cjs`<br>`dt-src/web/lib/studio-chrome.ts`<br>`dt-src/web/app/studio-shell.css`<br>`dt-src/web/features/co-writer/components/CoWriterWorkspace.tsx` | 1. 在 Windows 原生 `BrowserWindow` 启用 `titleBarStyle: 'hidden'` + `titleBarOverlay: { color, symbolColor, height: 44 }`；为 `.reading-v2 > header`、`.dt-studio-header`、`.dt-mobile-toolbar` 及 `CoWriterWorkspace` 顶栏在 `[data-desktop-overlay="true"]` 下预留右侧 `144px` 安全区并打通 `-webkit-app-region: drag` / `no-drag`；<br>2. 通过 `learning-browser-preload.cjs` 安全暴露 `window.deeptutorDesktop`（含主窗口源校验）与 `desktop-shell:set-title-bar-theme` IPC，由 `hydrateStudioChrome()` 订阅 `subscribeToThemeChanges` 实时更新原生控制栏颜色。 |

> **Phase 4 门禁与本地桌面交付快照（Round 36）**：Vitest（13 文件含 `phase4-desktop.spec.tsx`）`108 / 108` 通过、`test:node` **`1,386 / 1,386`**、`design:check` / `contracts:check` / `architecture:check`（1,308 模块 / 4,307 依赖 / 0 违规） / `i18n:check`（5408/5408 100.0%） / `build`（53 路由） / `perf:check`（**`10/10 OK`**，`root-app-shell` `390/390 KB`）；最终微调测试指令后实测 `typecheck`（0 err）、`lint`（0 err）、`phase4-desktop.spec.tsx`（3/3）、`design_lint.py`（**163/163 PASS**）、`dt-design-check.py --static-only`（**1/1 PASS**）；本地桌面端已部署并切换至 `runtime-studio-phase4`（同步更新 `desktop/*` 与三项补丁，`dt-smoke.py` 14 项 11 通过 3 警告 0 失败、10 路由 HTTP 200、三视口 6 路由 `overflowX=0` / `0 pageerror`）。

---

### Phase 5 · 自动化质量门禁、双 Agent 契约总表与全面验收闭环（**2026-11-16 `F5-1 ~ F5-3` + `V06` 已完成代码、验证与本地桌面部署**）

| 编号 | 任务名称 | 协作归属 | 涉及核心路径 | 具体改造动作与验收标准（DoD） |
| :--- | :--- | :--- | :--- | :--- |
| **F5-1**<br>`✅ 已完成` | **5 主题 × 3 视口 × 5 核心路由自动化视觉与布局回归** | `【前端独立】` | `dt-src/web/playwright.studio-phase5.config.ts`<br>`dt-src/web/tests/e2e/studio-phase5-regression.audit.ts`<br>`docs/DeepTutor-审查包/preview/phase5-*.png` | 1. 新增 `npm run test:studio:phase5`，基于 standalone 产物自动覆盖 `snow / light / dark / glacier / study` × `1280×720 / 1440×900 / 390×844` × `/chat /learning /settings/appearance /learning/reading/... /co-writer` 共 **75 组页面检查**；<br>2. 实测 75 组全部 `HTTP 200`、主题 root class 正确、`overflowX <= 1`、`0` 侧栏/主区遮挡、`0 pageerror`；同步修复 `/learning` 截图等待指标并复验 `phase5-{dark-chat-1440,study-reading-1440,glacier-settings-1280,snow-learning-390}.png`。 |
| **F5-2**<br>`✅ 已完成` | **WCAG 对比度、语义命名、键盘焦点与无障碍降级守卫** | `【前端独立】` | `dt-src/web/components/settings/Toggle.tsx`<br>`dt-src/web/features/settings/sections/{AppearanceSettingsSection,AboutSettingsSection}.tsx` | 1. 门禁实时捕获 `/settings/appearance` 中 **2 个无名 `role="switch"` 开关按钮** 及未带 `aria-label` 的语法主题 `<select>`；已扩展 `Toggle` 支持 `aria-label` / `aria-labelledby` 并在 `AppearanceSettingsSection` 与 `AboutSettingsSection` 补全语义标签（严守禁用按钮原生 `title` 属性）；<br>2. 实测 5 主题在 `prefers-reduced-motion: reduce` 下正文对比度 ≥ `4.5:1`、0 无名按钮/图片、`Tab` 首跳聚焦合法；同步在 `learning-topic-filter.mjs`（源码及桌面端镜像）放行政治学/公考课程关键字（**`V06`**）。 |
| **F5-3**<br>`✅ 已完成` | **Web Vitals（CLS/FCP/LCP）根因修复、路由预算与长切换稳定性** | `【前端独立】` | `dt-src/web/components/reading/workspace/useReadingPanelLayout.ts`<br>`dt-src/web/components/reading/workspace/ReadingWorkspace.tsx`<br>`dt-src/web/tests/phase5-gates.spec.tsx` | 1. `F5-3` 实测抓出 `/learning/reading/...` 因首次水合 `useEffect + rAF` 与网格首列默认宽度 `240px -> 210px` 不一致导致的 **`CLS = 0.0502`** 超限问题；改为 `useLayoutEffect` 同步读取存储并在 CSS Grid 预设对齐默认宽度 `210px / 380px`，将阅读工作区 `CLS` 压降至 **`0.0296`**（其余核心路由 `0–0.0029`）；<br>2. 全站 `FCP 156–304ms`、`LCP 168–508ms`、多次路由切换 DOM 节点严格 `< 5,000`，10 条路由 JS 预算 **`10/10 OK`**（`root-app-shell` `390/390 KB`）。 |

#### 5.1 需要 Codex（后端）协作的边界清单

| 编号 | 关联前端任务 | 状态 | 需要 Codex 提供的后端/契约改动 | 前端衔接方式 |
| :--- | :--- | :--- | :--- | :--- |
| **C-1** | **F3-2**（System 浅/深配对、正文排版偏好） | **✅ 已合并验收** | 在 `dt-src/deeptutor/api/routers/settings.py` 及 `interface.json` 增加可选字段（`system_light_theme`、`system_dark_theme`、`prose_font`）与合法性校验 | Codex 改完路由模型后，前端已执行契约检查通过 |
| **C-2** | **F1-3**（今日学习驾驶舱汇总） | **⏸ 本轮暂缓（沿用既有 API）** | 暂不新增 `/api/learning/cockpit`；由前端基于既有学习接口组装驾驶舱并保留独立错误提示 | 若后续实测首屏并发瓶颈再立项 |
| **C-3** | **F0-5 / F2-5**（章节已读 & PDF 阅读模式漫游） | **⏸ 本轮暂缓（仅前端本地保存）** | 暂不新增后端进度漫游接口；沿用 `localStorage` 按 `material_id` 存储章节已读与 `readerTheme` | 前端保持本地即时响应 |

#### 5.2 字幕校对交接与已有待办

1. **V10 逐句字幕校对已接入（2026-11-17 ✅ 已完成代码、单测、Edge 实机验证并并入 `main`）。** 对接 [后端交接与样本](DeepTutor-审查包/69-B04-V10-逐句字幕校对.md) 提供的单句 `GET` / `PATCH`、`?revision=` 历史快照、`start_seconds`/`end_seconds`/`end_source` 回听定位、`learning_policy.reading.allow_upload === false` 只读保护与 HTTP 403/409 草稿冲突解决，整轨导入继续沿用已有入口。
2. `learner-card-math.spec.tsx` 的冷启动时序已复核并修复。[第 39 轮验收](DeepTutor-审查包/70-Gemini39-引用跳页与视频联审.md)。跨学科 4 例 P2 沿用 [B07](DeepTutor-审查包/52-B07-教材证据与启动复核.md) 记录。[B08](DeepTutor-审查包/53-B08-安装与历史库升级.md) 已验证当时的独立包及旧库迁移，新一轮桌面引擎与安装包升级列入 B24。

#### 5.3 前端每轮合并前必跑门禁（在 `Sdeeptutor/` 内执行）

1. **Stage 1 · 源码与静态门禁**：
   ```bash
   cd dt-src/web
   npm run design:generate
   npm run design:check
   npm run contracts:check
   npm run architecture:check
   npm run i18n:check          # 严格校验 en/zh/de/ja/pl/pt/tr/vi 100% 不缺键（fr>=65%, uk>=75%, ko>=7%）
   npm run lint
   npm run typecheck           # 若全仓因缺失依赖存在基线错，报告中必须严分「改动文件 0 错 vs 既有基线」
   npm run test:node && npm run test:unit
   npm run build && npm run perf:check
   ```
   > 严守 `route_budgets.mjs`（`/chat <= 1,060 KB`、`/learning/reading/[workspaceId]/sessions/[sessionId] <= 1,220 KB`、`ROOT_SHELL_BUDGET_KB = 390`）；确实因功能大重构需重订基线时，必须由你明确审批。
2. **Stage 2 · 本地桌面构建部署验证**：
   - 将代码变更同步至本机运行目录（`C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home`）后执行 `tools/dt-web-deploy.py build` → `deploy --restart` → `dt-baseline.py --check` → `dt-smoke.py`。
3. **Stage 3 · 真实窗口多矩阵人工/CDP 复验**：
   - 核对 **5 主题（`snow`、`light`、`dark`、`glacier`、`study`）× 中/英双语 × `390×844` / `1440×900` × 普通与 `prefers-reduced-motion`**，留存截图与布局零溢出读数。

---

## 五、已拍板定稿决议（2026-11-16 逐条确认）

以下 6 项决议已在 2026-11-16 交互式确认拍板，作为本轮开发与 Codex 协同契约的锁定口径：

1. **全局导航架构（F1-1）**：**✅ 锁定方案 1** — 采用 `52px` 极简图标主导轨 + 可折/可拖上下文面板，将一级导航收敛为 **「对话辅导 / 精读与教材 / 刷题与冲刺 / 笔记与知识库」4 个核心学习域**；`/calendar` 与 `/kanban` 收归学习驾驶舱与侧栏上下文。
2. **Windows 桌面端原生融合（F4-1 / F4-3）**：**✅ 锁定方案 1** — Phase 4 升级 Electron 无边框融合标题栏（`titleBarOverlay`），与 44px Web 上下文顶栏合体，并通过 IPC 随 5 套皮肤实时变色。
3. **默认体验、纸张肌理与书斋高亮色（F0-1 / F3-3）**：**✅ 锁定方案 1** — 新装浅色默认保留 `snow`（跟系统暗色用 `dark`）；书斋 `study` 开启极淡纯 CSS `feTurbulence` SVG 纸纹；全站统一锁死亮黄引用高亮 `#FFDD00 @ 50%`（不改麦穗金）。
4. **对话工作台与阅读分栏形态（F2-1 / F2-4 / F2-6）**：**✅ 锁定方案 1** — `/chat` 宽屏支持右侧可停靠并排预览/产物栏（Dock）；阅读器提供「三栏 / 双栏 / 单键 `F` 专注模式」预设 + 问答与原文「引用双向悬停共振」。
5. **Codex 后端契约协同范围（C-1 ~ C-3）**：**✅ 锁定仅推进 `C-1`** — 请 Codex 在 `dt-src/deeptutor/api/routers/settings.py` 及 `interface.json` 扩展 `System` 浅/深自定义配对与全局正文排版偏好字段并重生成契约；`C-2`（驾驶舱聚合接口）与 `C-3`（已读/PDF 模式后端漫游）本轮暂缓，由前端沿用既有 API 与本地存储完成。
6. **实施节奏与路由预算纪律**：**✅ 锁定方案 1** — **先落地 Phase 0（底座清欠与未验闭合）**，同步推送本定稿清单到 GitHub 供 Codex 审阅；全阶段严格遵守 `dt-src/web/scripts/route_budgets.mjs` 既有基线，如拆包后仍超限必须先报批再动预算。

## B18 教材来源卡复核（**2026-11-16 ✅ 已完成代码、单测并推入 `main`**）

Gemini 负责修复，优先级 P2。主聊天的 [CitationSources](../dt-src/web/components/chat/home/CitationSources.tsx) 使用 [citedPages 和 partitionCitations](../dt-src/web/lib/citation-sources.ts) 识别正文页码。现用表达式能识别 “PDF page 27”，遗漏了真实中文答复中的“PDF物理页 27”，因此卡片可打开，收起时却显示“回答未标注页码”。

可用合成来源 `{ "source_digest": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "page_index": 26, "page": "7", "page_label": "7", "title": "教材 A" }` 复现。“PDF物理页 27”和“PDF 物理页 27”都应把这张卡列为实际引用，点击时跳到第 27 个物理页。“印刷页 7”也应保留现有定位能力。如果同本还有印刷页 27 的另一张卡，明确写了“物理页 27”时只匹配对应的物理页。多个引文分别匹配，未引用的候选保持可展开。用同一事件检查正在生成的会话和恢复后的历史，并保留英文和旧版印刷页的回归。

真实案例与页码见 [B18 联审记录](DeepTutor-审查包/63-B18-指定教材查证与来源卡复核.md)。

B19 提供单独的 `physical_page`。适用的来源带有该字段时，正整数表示可跳转的 PDF 物理页，`null` 表示当前来源缺可核验的页。字段缺失的历史事件沿用兼容逻辑。会计资产和负债的相邻两页可作为区分印刷页与物理页的对接用例。[来源样本与原页复核](DeepTutor-审查包/64-B19-教材物理页与跨页表格.md)。

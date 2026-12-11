# Lucern（澄灯）沙盒重构与全面优化 — Codex 完整可执行交接总规（2026-11-26）

> **文档性质**：零外部上下文依赖的独立工程交接总规（Self-Contained Execution Spec）。Codex 无需访问任何外部对话记录即可直接依据本文档在沙盒仓库按 **Phase 0 → Phase 1 → Phase 2 → Phase 3** 逐阶段完成代码实现、不变量测试、构建部署与本地提交。  
> **来源汇总**：整合全站主链路瘦身审计、核心学习/科研引擎源码穿透与数值仿真、四层 UI 设计评估、最新实机语料漏洞台账（`BUG-50 ~ BUG-57`）、独立红队审计（`R24-HIGH-01..02` / `R24-MED-01..06` / `R24-LOW-01..04`）以及项目负责人已拍板的全部 14 项架构与产品决策。

---

## §0 强制执行红线与沙盒运行环境契约（MANDATORY）

1. **严格仓库与分支隔离**：
   - **唯一允许读写的代码仓库**：`<repo-root>`
   - **唯一施工分支**：`ux-overhaul-sandbox`（起点基线已含本交接总规及此前全部 11 项已验收沙盒提交）
   - **严禁触碰**：
     - 严禁读取以外地修改主仓 `<repo-root>`；
     - 严禁操作生产端口 `8001` / `3782`；
     - 严禁读取或修改隔离语料 `D:\Lucern-Eval-Corpus-V3-*`；
     - 严禁执行 `git push`（全部提交仅限本地 `ux-overhaul-sandbox`）；
     - 严禁修改或将 `dt-src/web-v2/` 并入主构建（保持冻结作离线参考）；
     - 严禁在沙盒重做主仓 `scripts/colab_gpu/` 评测脚本（`BUG-45 ~ BUG-49` 留归主仓离线评测管线）。
2. **工具与运行环境命令**：
   - **Python（后端测试与脚本）**：
     ```powershell
     $env:PYTHONPATH = "<repo-root>\dt-src"
     $PY = "<repo-root>\dt-src\.venv\Scripts\python.exe"
     & $PY -m pytest tests/...
     & $PY scripts/build_router_index.py --check
     & $PY -m deeptutor.api.contracts.export --check
     ```
   - **Node / 前端门禁（目录 `<repo-root>\dt-src\web`）**：
     ```powershell
     npm run design:generate   # 仅在修改 dt-src/DESIGN.md 后运行，严禁手改生成产物
     npm run design:check
     npm run contracts:check
     npm run i18n:check        # i18n:parity + i18n:audit:strict
     npm run check:fast        # design + contracts + architecture + typecheck + test:node + test:unit + lint + i18n
     ```
   - **16 GB 内存构建纪律 & 沙盒部署**：
     - 运行 `npm run build` 前，**必须先释放 `13782` 端口（停前端进程）** 防止 OOM；
     - 构建完成后用 `robocopy` 将 `.next/standalone`（如存在 `dt-src/web/server.js` 子层则取该子层）、`.next/static`、`public` 同步至 `D:\lucern-workspace\runtime-web`，随后启动 `D:\lucern-workspace\run-frontend.cmd`（`http://127.0.0.1:13782/`）与 `D:\lucern-workspace\run-backend.cmd`（`http://127.0.0.1:18001/`）。
3. **强制分段止步汇报契约**：
   - 每次**只执行当前指定的 1 个 Phase**；
   - 每个 Phase 必须按「修类不修点」补齐全仓不变量测试（`dt-src/tests/invariants/` 或 `dt-src/web/tests/invariants/`），跑通该阶段全部测试、门禁、`npm run build` 与 `13782` 实机检查，并在 `ux-overhaul-sandbox` 做**清晰本地 Commit** 后停止并汇报结果，等待用户确认再进入下一 Phase。

### §0.1 沙盒分支已落实整改基线（严禁回退 / 严禁重复施工）

以下整改已在本沙盒分支 `ux-overhaul-sandbox` 上完成代码落地、构建与实机视觉验收；Codex 施工时必须**以此为基线继续推进，严禁回退、覆盖或重复造轮子**：

| 已落地 Commit | 已完成内容 | Codex 必须遵守的防回退边界 |
| :--- | :--- | :--- |
| `32f7e84` | 主色板已切换为**澄灯暖纸**（`#f7f5f0` / `#a84b18`）与**暖深暗色**（`#181614` / `#e0834f`）（`DESIGN.md`、`design-tokens.css`、`gemini.css`、`design-palettes.ts`） | `P1-F1` 无需重做主色板，仅收口剩余缺口（下线 Glacier、同步 `DESIGN.md` 散文与 `PRODUCT.md`、修 `growth-surfaces.css`/`study.css`/暗黑 PDF 护眼/全局 `::selection` 与 Electron 壳） |
| `89b9c7e` / `e2d0cbf` / `dec659b` | 首启英雄区重设计；独立**本地 Ollama 模型子页**；**静态不可点击 2×2 离线能力展示条**；1+4 体验与交互样书引擎（`SampleDemoChatView`、`sample-demo-engine.ts`、`InlineModelConnectModal`）；暖纸自定义下拉 `WarmSelect.tsx`；1949 因果推断体验包重写 | `P3-1` 拆解 `FirstRunModelWizard.tsx` 时**必须 100% 完整保留**独立本地模型子页、静态不可点击 2×2 展示条（严禁改回跳转卡片）、1+4 试用与 `WarmSelect` |
| `689bbd8` / `c3bd631` | 单焦点视觉层级与低价值冗余初轮瘦身（`ReviewHome`、`LearningCockpitHero`、`AmbientAutopilotStrip`、`AnnotationPopover`、`PdfDocumentView`、`StudioWorkspaceHeader`、`lib/kc-labels.ts`） | 保持已瘦身页面单焦点层级，不再恢复已移除的低价值卡片 |
| `910a9d4` | 已在 `AddMaterialsDialog.tsx`、`LearningBrowser.tsx`、`VideoLearningEntry.tsx`、`VideoLearningHub.tsx` 完成 **Web 端隐藏 `/learning/video-browser` 入口**并消除 B 站导航陷阱 | `P2-B4` 保留这 4 处 Web 端门禁（仅补直接访问 `/learning/video-browser` 的路由守卫），集中修复 Electron 端 5 项硬伤 |
| `7a77bdc` | 演示模式与真实阅读模式统一**隐藏系统自动发送的划词提示词气泡**（`ChatMessageList.tsx`、`useReadingAskActions.ts`、`video-task.ts`，仅用户手动追问显示气泡）；修正 `请拖选下方公式`；移除 `ReadingCompanion.tsx` 的 `ColdStartDiagnosticBanner` | `P3-2` 拆解 `ChatMessageList.tsx` 时**严禁恢复系统自动发送的用户对话框气泡** |
| `f7bb83b` / `3870833` | 同步零闪跳 `InlineMathText.tsx`；全 3 套体验包公式 LaTeX 化；**四级学术公式渲染系统**（`katex-config.ts`、`math-equation-refs.ts`、`MathErrorRescueCard.tsx`、`mathjax-fallback.ts`，6 套 78/78 测试全绿）；`WarmSelect.tsx` 国际化与 `i18n:audit:strict` **6477/6477 (100%)** 通过 | 严格遵循 **§3.4 双向适配契约**；所有新/改 UI 必须走四级公式管线且 78/78 数学测试零回退 |
| `5106837` | 已双端搭载 `.agents/rules/ui-design-guidance.md` 与 4 套 UI 技能包及两级 `AGENTS.md` 索引 | 全部前端/桌面 UI 改动必须按 `.agents/rules/ui-design-guidance.md` 四层分工执行 |

---

## §1 已锁定全量产品与架构决策（14 项不可推翻边界）

| # | 决策域 | 已拍板终审边界 |
| :-: | :--- | :--- |
| 1 | **代码基线** | 以沙盒 `ux-overhaul-sandbox` 当前最新提交（含 §0.1 全部 11 项已验收整改与四级公式系统）为唯一基准一步到位落地，不 cherry-pick 主仓过渡补丁。 |
| 2 | **排期模式** | 三路合一（瘦身 + 核心引擎优化 + 四层 UI 整改），按 Phase 0 → Phase 1 → Phase 2 → Phase 3 逐阶段同步交付后端与前端。 |
| 3 | **去伪存真与真 AI 重建** | 连根删除 `services/synergies/`（12,204 行）、`encoding_ladder.py` 全部 3 套硬编码 STEM 模板、Pocket 伪语音费曼、伪 KST 跳章、假真题拆解；真题导入收归修好后的 `question_harvester.py`；在 `services/practice/` 原生用真实 LLM（+ SymPy 验算 / 预览确认，无模型诚实返 `{"ok": False, "code": "model_required"}`）重建 **2 项**：① **错题同构变式**、② **两阶段难卡原子拆卡**。 |
| 4 | **`synergies` 关联前端面板取舍** | **保留并迁至原生端点**：① `GoalGradedRoadmapPanel` 精简版（仅确定性章节树 + L0–L4 考期目标，驱动 FSRS-6 考期封顶）、② `24h 闭卷重测提醒`（移入原生 `/api/practice/closed-book`）。**直接下线**：`ZeroKeyDocBriefDrawer`、`PaperSynthesisModal` 内的 `runCrossPaperConflictMatrix` 与 `buildMockGroupDefense` 按钮（保留证据矩阵主功能）。 |
| 5 | **桌面优先同步与 Pocket 收口** | 底层合为 **`lucern.sync.v2` 单一带墓碑同步引擎**（本地 AES-256-GCM 加密包 + WebDAV，完整覆盖题卡/墓碑/`undone_at`/`hint_level_used`/`answer_revealed`/`is_mistake=0` 守恒）；移动端仅留**极简 LAN 扫码拍题/草稿传回桌面**；物理删除 `apps/pocket-pwa/`、593 行 Python 拼接 HTML、孤岛 `/pocket/app` 挂载及 `PocketCaptureStudio` 重复刷卡/音频/假识别桩；保留已有且带测试的 `apps/browser-clipper/`。 |
| 6 | **插件与创作者工具** | 解除 `capability_registry.py`/`tool_registry.py` ~30 行耦合后物理删除插件商店基建（~4,200 行）；聊天栏 `VisualizeConfigPanel` 仅留内置 10 种可视化器、移除 `.zip` 导入/启停管理；保留 `creations.py` 收纳至高级模式。 |
| 7 | **网课伴学浏览器** | 明确为 **Electron 桌面端独占旗舰能力**（Web 端彻底隐藏入口）；Phase 2 集中修复安全隔离音频捕获、Windows `faster-whisper` 崩溃与单例缓存、KaTeX 与多轮对话、延迟建库 + 预览 `ungraded` 卡、国内站解耦 YouTube 探针。 |
| 8 | **学情写入洁癖** | 聊天中追问作答默认 `chat_followup_auto_enqueue_fsrs = False`：绝不静默写 `notebook_entries` 或 FSRS 队列，仅做错时写 `practice_staged_cards` 待用户确认；仅显式练习会话或开启开关后才更新 FSRS。 |
| 9 | **隐性成本与 Day-0** | `DEFAULT_ASK_HINT_ENABLED = False`；移除 1.2s `BrandSplashOverlay` 阻塞白屏；修复侧栏点击即导航；首启保留**一键配齐对话 + 视觉 + 向量模型**能力，辅助绑定（Vision/Embed/STT/Rerank）改为**后台非阻塞异步**。 |
| 10 | **极致双主题体系** | 全站（Web + Electron + `DESIGN.md` + `PRODUCT.md` + `/help`）正式收敛为 **2 套主题**：**暖纸日间（默认 `gemini` / `light`，暖纸 `#f7f5f0` + 赤陶 `#a84b18`）+ 暖深夜间（`dark`，`#181614` + `#e0834f` + 暗黑 PDF 默认护眼滤镜）**；**正式下线 Glacier 冰川玻璃**（`ThemeScript.tsx` 将历史 `glacier`/`snow`/`study`/`light` 平滑回落至暖纸日间）。 |
| 11 | **主聊天区表面积** | 输入栏默认露出核心 3 项上下文（资料库、论文选区、笔记/错题），其余 5 项低频选择器收纳进「更多上下文」折叠菜单；拆解核心巨石组件时同步执行四层 UI 精修。 |
| 12 | **四层 UI 指导与 GSAP 边界** | 严格遵循 `.agents/rules/ui-design-guidance.md`：Phase 0–2 100% 纯 CSS / `transitions-dev` + 既有 `LazyMotion`（瘦身为 `domAnimation`）；**仅在 Phase 3 按需懒加载 GSAP**（动态 `import("gsap")` + `@gsap/react` `useGSAP({ scope })` + `gsap.matchMedia()` 降敏）专门升级 Mastery 知识图谱解锁动效与交互式数学可视化实验室。 |
| 13 | **`dt-src/web-v2/`** | 保持冻结不动，不参与主应用打包或改动。 |
| 14 | **质量门禁** | 每 Phase 零失败通过相关 `pytest` + 新增不变量测试 + `vitest` + `tsc`/`typecheck` + `design:check` + `i18n:check` + `build` + `13782` 实机验证。 |

---

## §2 四层 UI 设计指导规范与工程审查基准

前端与桌面 UI 修改必须严格阅读并执行仓库内已落盘的四层指导体系：
- 总规则：`.agents/rules/ui-design-guidance.md`
- 项目事实源：`dt-src/DESIGN.md`、`dt-src/.agents/skills/deeptutor-ui/SKILL.md`
- 四套技能包：`.agents/skills/impeccable/SKILL.md`（设计语言与按需命令）、`.agents/skills/skills-for-design-engineers/SKILL.md`（判断原则）、`.agents/skills/gsap-skills/SKILL.md`（特定技术实现）、`.agents/skills/transitions-dev/SKILL.md`（小而准确的微交互）

### 2.1 `skills-for-design-engineers` 核实工程审查表（Before / After / Why）

| Before（源码实证现状） | After（目标整改） | Why |
| :--- | :--- | :--- |
| `dt-src/web/app/workspace-surfaces.css:260,264`：`Ctrl+K` 命令面板播放 `120ms`/`160ms` 入场动画 | 移除命令面板开合动画，改为 **0ms 即时显隐** | 100+ 次/日高频快捷键操作严禁动画（Raycast 原则） |
| `dt-src/web/app/liquid-overlays.css:124-141`：`@starting-style` + CSS `transition: opacity, transform` 作用在 `.dt-tray-popover`、`[data-liquid-surface="popover/dialog"]`，与 `ComposerTrayMenu.tsx:279` / `PickerShell.tsx:323` 的 Framer Motion 逐帧互搏，并强行让 `TooltipLayer.tsx:65` 上飘 | 将 `@starting-style` 限定于纯 CSS 浮层，排除 `.dt-tray-popover`、`[data-liquid-picker]`、`[role="tooltip"]` | CSS transition 截胡 JS inline transform 造成双阻尼抖动与方向错位 |
| 4 处粗暴全局 `prefers-reduced-motion` 清零：`globals.css:299-314`（`0.01ms !important`）、`globals.css:1433-1449`（`0.001ms !important`）、`workspace-surfaces.css:138`、`apps/desktop/src/shell.css:277` | 收口为单一温和降敏规则：停掉 `translate`/`scale`/`rotate` 位移与循环动画，保留 `opacity`/`color`/`background-color` `120ms` 反馈 | 减动效不等于抹除开关与错误状态感知 |
| `ComposerTrayMenu.tsx:150-171,307`：打开期间 60fps 空转 rAF 调 `getBoundingClientRect()`；退出用 `ease-in` `[0.4, 0, 1, 1]` | 改用已安装 `@floating-ui/dom` `autoUpdate` 按事件重算；退出改快速 `ease-out`（`[0.23, 1, 0.32, 1]`，`110ms`），保留 `workspace-surfaces.css:419-422` 4 象限 `transform-origin` | 消除静态菜单 60fps 同步布局回流；交互退场须 `ease-out` |
| `Modal.tsx:133,143`：使用未安装插件的死类名 `animate-in fade-in zoom-in-95`，L93 关闭即 `return null` 硬切 | 改为真实 CSS `06-modal` 过渡（居中 `scale(0.96)+opacity`，开 `200ms` / 关 `140ms`） | 消除死类名与对话框硬闪 |
| `DESIGN.md:382` `1.3` 过冲、`workspace-surfaces.css:302,402,458` `scale(0.4–0.6)` + `1.56` 过冲 + `340ms`、`mastery-theme.css:104` `scale(0.3)->1.5` + `1.4` 过冲 | 初始缩放统一 `>= 0.95` + `opacity: 0`；清零全部 `>1.0` 过冲曲线；`.dt-tray-reveal` 缩至 `200ms` | `<0.9` 缩放与弹跳过冲破坏学术工作台沉稳感；控件动效须 `<300ms` |
| 34 处 `transition-all`（含 `SpaceDashboard.tsx:240`）+ 361 处裸 `transition` | 替换为精确属性白名单 `transition-colors` / `transition-opacity` / `transition-transform`，在 `scripts/design-tokens.mjs` 加防回退棘轮 | 防止缩放与主题切换时对阴影/滤镜触发非预期重绘 |
| `globals.css:1111` `padding`、`workspace-surfaces.css:324` `top` + `ComposerTray.tsx:101` 改父级 `--dt-tray-reveal`、`TurnNavigator.tsx:311,320` `height`/`width` | 确认托盘无非 Portal 浮层后直驱子层 `transform: translate3d(...)`；`TurnNavigator` 改 `scaleX`/`scaleY` | 仅 `transform`/`opacity` 走 GPU 合成器；改父级变量触发子树重算样式 |
| `framer-motion@12.24.0` 8 处主线程 `x`/`y`/`scale` 简写 + 9 处 `layoutId`（`StarterSuggestions.tsx:355`、`LearningWays.tsx` 等） | 分段滑块改纯 CSS `translateX` 滑块，淘汰 `layoutId` 并把 `MotionProvider` 由 `domMax` 瘦身为 `domAnimation`；保留 FM 高频动画改完整 `transform` 字符串 | 避免 PDF 渲染期主线程 rAF 掉帧并减小包体积 |
| `globals.css:817` 与 `workspace-surfaces.css:244` 同名 `@keyframes dt-pop-in` 互相覆盖 | 拆分为方向语义 `dt-pop-up` / `dt-pop-down`（优先用可打断 CSS transition） | 消除后导入样式覆盖导致的弹层反向错位 |
| `shared/ui/Button.tsx:53` **已自带 `data-liquid-control`**（按压 `scale: 0.975`，**严禁**叠加 `active:scale` 致双重缩放到 `0.946`），但全仓仅 2 文件复用；`SpaceDashboard.tsx:240` & `apps/desktop/src/close-panel.css:89` 位移 hover 未门控 | 提升 `Button.tsx` / `data-liquid-control` 覆盖率；位移型 hover 一律包 `@media (hover: hover) and (pointer: fine)` | 统一触觉反馈且防止触屏设备悬停态卡死 |
| `Tooltip.tsx:48-85` 无共享热身组；`globals.css:934,998`、`PickerShell.tsx:340`、`note-workspace.css:519,537` 及死样式 `.dt-partner-*` 常驻 `will-change` | 增加模块级共享热身窗口（首延迟 `220ms`，350ms 内相邻切换 `0ms`）；移除静止态 `will-change` 与 `.dt-partner-*` | 消除连续扫过工具栏迟滞，释放多页 PDF GPU 显存 |

### 2.2 统一动效令牌与 `transitions-dev` 9 类落点
先在 `dt-src/DESIGN.md` 收敛令牌并执行 `npm run design:generate`：
- **时长 4 档**：`--dt-duration-press: 100ms`、`--dt-duration-short: 140ms`、`--dt-duration-medium: 200ms`、`--dt-duration-long: 280ms`（收敛 91 处硬编码 `duration-*`）。
- **缓动 2 档**：`--dt-ease-out: cubic-bezier(0.23, 1, 0.32, 1)`、`--dt-ease-standard: cubic-bezier(0.2, 0.8, 0.2, 1)`（废除过冲 `--dt-ease-spring` 与 `workspace-surfaces.css:10` 私有 `--dt-ease`）。
- **9 类微交互落点**：① `WarmSelect.tsx:199` / `StudioWorkspaceHeader.tsx:295` / `ReviewHome.tsx:451` → `05-menu-dropdown`；② `Modal.tsx:133,143` → `06-modal`；③ `Tooltip.tsx` / `TooltipLayer.tsx` → `17-tooltip`；④ 全仓 93 处 `<details>` 先补 `globals.css:287` `summary { list-style: none }` 再分批接入 `21-accordion`（优先 `LearningSupportPanel`、`PracticeSession:869`、`ReviewHome:630`、`ModelThinkingCard`）；⑤ `ReadingWorkspaceActions:259` / `ReadingLibrary:254` / `StarterSuggestions:355` → `16-tabs-sliding`；⑥ `ToastViewport.tsx` 全双主题开放 `22-toast`；⑦ `Toggle.tsx:31` 统一 `44×24px` + `--primary` 轨 → `27-toggle`；⑧ `SkeletonBlock.tsx` → `14-skeleton-reveal`、`FirstRunModelWizard.tsx` 校验失败 → `12-error-state-shake`；⑨ `TaskWaitStatus.tsx` → `28-thinking-states`（严禁计时器进 `aria-live`）、图标切换 `09-icon-swap`、到期数字 `36-number-subtle-change`。
- **绝对禁区**：严禁对流式 AI 正文加 `30-streaming-text`；严禁在工作台卡片加 `19-card-tilt` 或 `23-like-button`。

---

## §3 关键架构解体、算法校准与数据模型规范

### 3.1 `services/synergies/`（12,204 行）安全解体迁移矩阵
拆除 `dt-src/deeptutor/services/synergies/` 与 `api/routers/synergies.py` 前，必须按表完成 7 处后端内部导入迁移与 4 个前端面板收口：

| 原依赖方与精确位置 | 原调用符号 | 处置方案 |
| :--- | :--- | :--- |
| `deeptutor/services/practice/learner_model.py:1616` | `apply_closed_book_mastery_cap` | 内聚迁回 `learner_model.py`（带 ACL + 写物化表） |
| `deeptutor/reading/ink_lasso_ai.py:227` | `diagnose_ink_lasso_handwriting` | 迁入重构后的 `services/practice/step_verifier.py` |
| `deeptutor/services/practice/scheduler.py:310-369` & `storage.py` | `goal_graded_planner` 章节树 + `material_tiers` / `overview_only_material_ids` | 章节树（含 `BUG-53/55` 修复）迁入 `reading/headings.py`；轻量 `material_tiers` 与考期策略迁入 `services/practice/scheduler.py`；**物理删除伪 KST 跳章与伪报价（`goal_graded_planner.py:2844-3175`）** |
| `deeptutor/api/routers/co_writer.py:712,904,942` | `sync_note_outline_bilinks` | 迁入原生 `deeptutor/reading/bilinks.py` |
| `deeptutor/reading/refresh.py:114` | `diff_live_document_and_flag_stale_cards` | 内聚迁回 `deeptutor/reading/refresh.py` |
| `deeptutor/reading/video_subtitles.py:302` | `repair_subtitles_with_textbook_hotwords` | 内聚迁回 `deeptutor/reading/video_subtitles.py` |
| `deeptutor/services/llm/usage_ledger.py:78` | `record_completed_llm_call_to_routing_ledger` | 由 `usage_ledger.py` 自有账本汇总，解除耦合 |
| `deeptutor/api/routers/practice/core_routes.py:1213` | `run_post_attempt_autopilot` | 删除调用（该路径系 `R24-HIGH-01` 绕过源） |
| `web/.../GoalGradedRoadmapPanel.tsx` | 路线图与档位目标 | 剔除伪 KST 与伪报价，切至原生 `/api/reading/*` + `/api/practice/*` |
| `web/.../AmbientAutopilotStrip.tsx` | 24h 闭卷重测 & 伪自动驾驶 | 仅保留 24h 闭卷重测迁入原生 `/api/practice/closed-book`，删除其余自动驾驶卡 |
| `web/.../ZeroKeyDocBriefDrawer.tsx` | 零 Key 离线速览 | 整组件下线删除（同步帮阅读器顶栏减 1 按钮） |
| `web/.../PaperSynthesisModal.tsx:41-46` | `runCrossPaperConflictMatrix` / `buildMockGroupDefense` | 仅删这 2 个 0-LLM 按钮；保留原生 `services/research/paper_synthesis.py` 证据矩阵主功能 |
| `api/module_routes.py:74-76`、`api/routers/auth.py:818-830`、`web/lib/synergies-api.ts`、2 处直连 `apiFetch`（`PracticeExportModal.tsx:327` `/autopilot/match-scratchpad`、`/ink-lasso/diagnose`） | 路由挂载、权限表与客户端 | 全部连根清除（`PracticeExportModal` 删死调用） |

### 3.2 统一 SQLite 连接工厂与循环导入斩断
- **连接工厂**：新增 `dt-src/deeptutor/services/storage/sqlite_conn.py::open_sqlite(db_path, *, readonly=False, wal=True, timeout=15.0)`（内部 `try / with conn: yield conn / finally: conn.close()` + `WAL` + `busy_timeout=15000` + `foreign_keys=ON`），替换 `dt-src/deeptutor/` 25 个文件中全部 **73 处**裸 `with sqlite3.connect(...) as conn:`（含 `micro_checks.py` ×9、`question_harvester.py` ×8、`diagnostics.py` ×6、`fsrs_optimizer_local.py` ×6、`rubric_and_staging.py` ×5、`misconceptions.py` ×5、`encoding_ladder.py` ×4、`capture_and_remediation.py` ×3、`daily_session.py` ×3、`tutor_guard.py` ×2、`lecture_workbench.py` ×2、`closed_loop_routes.py:1531`、`reading/concept_map.py:151`、`reading/outcomes.py:65`、`ecosystem_sync.py:760`、`pocket_pwa.py:272`、`pocket_server.py:1006`、`retention_engine.py:88` 等）。
- **循环导入斩断**：将 `dt-src/deeptutor/reading/store.py:63` 导入的 `rendered_markdown_text` 抽离为无依赖叶模块 `dt-src/deeptutor/utils/markdown_text.py`（`selection_grounding.py` re-export 兼容）；`reading/__init__.py` 与 `tarn_core/__init__.py` 改为 PEP 562 `__getattr__` 懒导出。

### 3.3 核心数据表与算法规范
1. **物化认知表 `learner_knowledge_state`（位于 `chat_history.db`）**：
   ```sql
   CREATE TABLE IF NOT EXISTS learner_knowledge_state (
     kc_id TEXT PRIMARY KEY,
     label TEXT NOT NULL DEFAULT '',
     material_id TEXT NOT NULL DEFAULT '',
     p_mastery REAL NOT NULL DEFAULT 0.2,
     p_peak REAL NOT NULL DEFAULT 0.2,
     verified_attempts INTEGER NOT NULL DEFAULT 0,
     card_count INTEGER NOT NULL DEFAULT 0,
     due_count INTEGER NOT NULL DEFAULT 0,
     avg_retrievability REAL NOT NULL DEFAULT 0.0,
     status TEXT NOT NULL DEFAULT 'learning',
     closed_book_blocked INTEGER NOT NULL DEFAULT 0,
     bkt_params_json TEXT NOT NULL DEFAULT '{}',
     last_verified_at REAL,
     updated_at REAL NOT NULL
   );
   ```
   统一 `tarn_core/cognition.py:279` 与 `closed_loop_engine/pedagogy.py:282-309` 均读取 `(kc_id, label, p_mastery, verified_attempts)`，激活 Sweller 样例效应与 BKT 实时写穿更新。
2. **FSRS-6 唯一规范方程 `deeptutor/learning/scheduler.py::fsrs_step_dsr(stability_days, difficulty_d10, elapsed_days, grade, weights)`**：
   - 全仓（`practice/scheduler.py`、`learning/scheduler.py`、`fsrs_optimizer_local.py` PyTorch/CD/Holdout）直接操作原生 `d ∈ [1.0, 10.0]`，取消 `0.05 + 0.9*(d10-1)/9` 仿射偏移与 `max(elapsed, 0.25/0.3)` 假截断（仅防 `elapsed < 0`），**真正激活 FSRS-6 `w17/w18/w19` 当日短时公式**；
   - 为 7 处遗漏点（`practice/scheduler.py:168,611`、`practice/storage.py:518`、`learning/scheduler.py:950`、`tarn_core/cognition.py:384`、`learner_model.py:1430,1558`、`tutor_guard.py:1429`）补齐个性化 `w20` 权重透传。
3. **统一带墓碑同步引擎 `lucern.sync.v2`**：
   - 新增墓碑表 `sync_card_tombstones(sync_key TEXT PRIMARY KEY, material_id TEXT NOT NULL DEFAULT '', deleted_at REAL NOT NULL, sync_seq INTEGER)`（位于 `chat_history.db`），所有 `notebook_entries` 删除路径同事务落墓碑；
   - Revlog 导出/同步必含字段：`request_id, sync_key, rating, answer, reviewed_at, outcome_json, undone_at, sync_seq, hint_level_used, answer_revealed`；合并采用 `undone_at = COALESCE(undone_at, excluded.undone_at)`；
   - 修复 `webdav_sync.py:403,688`：`int(st["is_mistake"]) if st.get("is_mistake") is not None else 0`（严禁 `or 1` 篡改普通闪卡）；
   - 非 Windows 废弃 `_xor_stream`，改为安装期随机主密钥（`0600` 或 Keyring）+ `AESGCM`；配对码 `>= 6` 位；`push`/`pull` 走 `asyncio.to_thread()`；`sync_engine.py:450-491` 改为先完成全部 4 条流 ACL 预检再单事务落盘；`deterministic_sync.py:1064` 将 `allowed_material_ids` 下推至 SQL `WHERE`。

### 3.4 与四级学术公式渲染系统（`3870833`）的双向适配契约（MANDATORY）
沙盒分支已落盘四级学术公式系统（`katex-config.ts` Layer 1 `mhchem`/学术宏/环境归一化、`math-equation-refs.ts` Layer 2 `\label`/`\eqref`、`MathErrorRescueCard.tsx` Layer 3 暖纸源码卡、`mathjax-fallback.ts` Layer 4 离线 MathJax `physics` SVG 救场）。Phase 0–3（尤其 `BUG-56` 的 `step_verifier.py` + `json_parser.py` 及前端双主题/UI 整改）必须双向适配以下 5 条契约：
1. **后端审步解析器向前端 Layer 1/4 扩展宏对齐（`math_verifier.py` & `step_verifier.py`）**：
   - `math_verifier.py::latex_to_python_expr()`（`L64-125`）与 `step_verifier.py::split_derivation_steps()`（`L71-106`）目前仅认基础 `\frac`/`\sqrt`/`\sin`；必须在入口增加与前端 `katex-config.ts` 同构的预处理：
     - 剥离编号/排版宏（`\label{...}`、`\tag{...}`、`\nonumber`、`\notag`、`\displaystyle`、`\textstyle`、`\,`、`\;`、`\!`）；
     - 展平 `aligned`/`eqnarray`/`gathered` 环境（按 `\\` 拆步并清洗 `&` 对齐符，避免把多行推导误判为非法表达式）；
     - 归一化前端 Layer 1/4 支持的高频学术宏（`\bm{x}`/`\boldsymbol{x}`/`\mathbf{x}` → `x`、`\dd x` → `dx`、`\dv{y}{x}` → `dy/dx`、`\pdv{f}{x}` → `\frac{\partial f}{\partial x}`、`\abs{x}` → `abs(x)`、`\qty(...)` → `(...)`、`\mbox{...}` → `\text{...}`），并将 `\dv`/`\pdv` 加入 `step_verifier.py:31` `_UNEVALUATED_CALCULUS_RE`。
2. **`utils/json_parser.py::_sanitize_latex_json_escapes()` 状态机必须无损保留全部 Layer 1–4 宏**：
   - 严禁靠零散白名单硬编码，须在 JSON 字符串字面量内按词法判定：单个 `\` 后紧跟 **≥2 个英文字母**（覆盖所有会撞 `\b`/`\f`/`\n`/`\r`/`\t` 与非法 JSON 转义的命令：`\bm`, `\begin`, `\beta`, `\bra`, `\frac`, `\forall`, `\norm`, `\neq`, `\nabla`, `\nonumber`, `\right`, `\rho`, `\rank`, `\text`, `\tag`, `\theta`, `\times`, `\tr`, `\ce`, `\pu`, `\pdv`, `\dv`, `\dd`, `\comm`, `\qty`, `\eqref`, `\label`, `\argmax`, `\argmin`, `\indep`, `\iid`, `\KL`）或单字母黑板粗体宏（`\R`, `\N`, `\Z`, `\C`, `\Q`, `\E`）或 TeX 间隔/定界符（`\,`, `\;`, `\!`, `\:`, `\{`, `\}`, `\|`）时，自动双写为 `\\`；仅保留合法 JSON 转义（`\"`, `\\`, `\/`, `\uXXXX` 及非字母后继的真实换行/制表 `\n`/`\r`/`\t`）。
3. **新增/重构 UI 输出一律走四级渲染管线**：
   - `step_verifier` / `ink_lasso_ai` 的步骤与提示、Phase 1 重建的 `isomorphic_variant_service` / `leech_splitter_service` 卡片与预览弹窗、Phase 2 的 `BrowserStudySidecar` 问答区，多行正文必须走 `MarkdownRenderer` / `RichMarkdownRenderer`，单行步骤/题干/选项/符号标签必须走 `InlineMathText`（严禁裸 `<p>` 渲染公式或直接调裸 `katex.renderToString()` 绕过 `createKatexOptions()`）。
4. **`MathErrorRescueCard.tsx` 顺手对齐 Phase 1/2 UI 规范（双主题 + 无障碍 + `09-icon-swap`）**：
   - `globals.css:742-776` 已全语义令牌化、天然兼容暖纸日间/暖深夜间双主题；
   - Phase 1/2 扫全仓 `<11px` / `<24px` / 裸 `transition` 时，顺手将 `MathErrorRescueCard.tsx:124,130,152,159` 的 `text-[10px]`/`text-[10.5px]` 提至 `text-[11px]`、按钮加 `min-h-6`（`>=24px`）、裸 `transition` 改 `transition-colors`，并在复制按钮接 `09-icon-swap`。
5. **严守懒加载包预算与不变量红线**：
   - Phase 3 拆解 `ChatMessageList`/`PracticeSession`/`ReaderPane` 时，严禁静态导入 `mathjax-full`（必须仅在 `MathErrorRescueCard.tsx` 动态 `import("@/lib/mathjax-fallback")`，由 `npm run perf:check` 守住 `/chat <= 1060 KB`、`/learning/reading <= 1220 KB`）；
   - 流式输出期间严禁重建公式节点/卡片 React key（防重复拉起 MathJax）；
   - 每 Phase 验收必须保证现有 6 套数学回归测试（含 `tests/math-4layer-resilience.spec.tsx`，共 **78/78**）全绿。

---

## §4 分阶段精确施工清单（Phase 0 → Phase 3）

### Phase 0 · 信任、安全、成本与跨端体验紧急止血

#### 后端任务（`P0-B1` ~ `P0-B6`）
- **`P0-B1` (`tutor_guard.py` + `executor.py`)**：
  - `dt-src/deeptutor/services/practice/tutor_guard.py:355,404,423,451`（`6b` 行列式、`6c` 导数、`6d` 偏导、**Branch 7 ODE**）：全部补齐 `_is_clean_span()` 与求值点/附加变换守卫（含 `在...处`/`at x=`/`y(数字)`/`A^2`/`逆矩阵`/`切线`/`极值`/`证明` 时 `verified=False`）；
  - `tutor_guard.py:77,804-812`：将 `"f'(x) ="`、`"答案是"` 等弱标记改为要求右侧紧跟实质数值/表达式且排除问句（`?`/`？`）与条件回显（`令/设/当/if/let`）；
  - `tutor_guard.py:936-966`：`StreamingSpoilerGate.feed()` 改 `scan_cursor + 64` 字符重叠窗口（Layer 1）+ 边界字符触发提取（Layer 2），由 $O(N^2)$ 降至均摊 $O(N)$；
  - `executor.py:2118-2134`：`DONE` 后收尾显式传 `allow_llm_judge=False`；
  - `tutor_guard.py:1393-1493`：`evaluate_student_followup_attempt()` 接入配置 `chat_followup_auto_enqueue_fsrs = False`（默认跳过 `upsert_notebook_entries()` 与 FSRS 表写入，仅做错时写 `practice_staged_cards` 待确认；开启路径改为 `INSERT ... ON CONFLICT(entry_id) DO UPDATE` + 透传个性化权重/考期 + `closing()`）。
- **`P0-B2` (`starter_settings.py`)**：`dt-src/deeptutor/services/settings/starter_settings.py:34` 将 `DEFAULT_ASK_HINT_ENABLED = False`。
- **`P0-B3` (`question_harvester.py` + `PracticeImport.tsx`)**：
  - `dt-src/deeptutor/services/practice/question_harvester.py:641-679` 物理删除伪假卡兜底与 `L264` 广告语（任何传图且无可用 VLM / 无文字层均返回 `vision_required=True`）；
  - `L412-449` 尊重 `has_printed_answer=True`（跳过串行 30 次盲算 LLM、消除重复 SymPy、修复 `"原卷未附答案"` 误标），无卷面答案的量化题改 `asyncio.Semaphore(4)` 并发盲算；
  - `L167` 收窄 `global_answers` 正则仅扫文末答案区/纯答案行防英文 `"1. A ..."` 覆盖真答案；清理重复 import 并为批缓存加 24h TTL。
- **`P0-B4` (`BUG-52 + BUG-53` 原子联合去冲突)**：
  - `math_verifier.detect_pdf_formula_corruption` 统一收归 `dt-src/deeptutor/reading/formula_repair.py::classify_page_visual_need()`，修复 `dt-src/deeptutor/services/llm/vision_bridge.py:40-46` 错误导入路径；
  - `formula_repair.py` 先跑 Tier-0 `repair_type1_math_text()` 再判定；将 `U+FFFD`/PUA 与 `cmex10` 控制字节分离（仅控制字节 `>4%` 且缺乏可读词干判损坏）；垂直破碎流收紧为连续 `>=6` 行单字流且全页可读多字母 prose 词占比 `<0.55`（清零 6 本 `pdflatex` 教材 51%-87% 误报，保持 `Sunzi_Vol1` 100% 检出）；
  - `Extraction`/`MaterialManifest` 拆分三桶 `scan_empty_pages`、`garbled_text_pages`、`formula_review_pages`（`needs_vision_ocr_pages` 保留兼容只读合集；规划器仅按前两桶占比 `>=0.55` 触发 `ocr_needed`）；
  - `vision_ocr.py:45` 改为事件循环懒绑定 `get_vlm_page_semaphore()`，并同步更新 `vision_ocr.py`、`formula_repair.py:42`、`ink_lasso_ai.py:206`。
- **`P0-B5` (`R24-HIGH-01/02` 紧急止血)**：修复 `api/routers/auth.py:823` 路由前缀并立即为 `practice/staged-cards`、`practice/questions/{entry_id}`、`question-notebook/entries`、`autopilot/post-attempt`、`closed-book/register` 接入材料撤权校验（按 `entry_id` 反查 `notebook_entries.material_id`）。
- **`P0-B6` (即时停用前端伪 AI 入口)**：在 `PracticeSession.tsx:2805` 与 `ExamTriageAndLeechPanel.tsx` 临时停用硬编码 `sin(3x+2)` 假变式与 0-LLM 假拆卡/假真题拆解触发（Phase 1 切原生真 LLM）。

#### 前端与桌面 UI 任务（`P0-F1` ~ `P0-F4`）
- **`P0-F1` (裸键修复 + 门禁补洞)**：在 `dt-src/web/locales/{en,zh}/app.json` 补入 `language.english` / `language.chinese`（消除 `/settings/general` 裸键）；在 `dt-src/web/scripts/i18n_audit.mjs` 增加 `APP_LANGUAGES[].labelKey` 与 `STUDIO_DOMAINS[].labelKey` 静态校验。
- **`P0-F2` (`SettingsMain` 漏导 `studio-shell.css` + Electron 桌面壳双主题修复)**：
  - 将 `@import "./studio-shell.css";` 提升至 `dt-src/web/app/globals.css`（或在 `SettingsMain.tsx` 显式引入），修复 `/settings/general` 返回/前进按钮塌缩至 `14px`（确保 `>=28px`，粗指针 `44px`）与 Electron 设置页 `data-desktop-titlebar="true"` 拖拽及右侧 `144px` 按钮避让失效；
  - 修复 `dt-src/apps/desktop/src/close-panel.css:1-5` 变量名断链（改为 `--bg/#f7f5f0`, `--card/#ffffff`, `--ink/#1e1b18`, `--muted/#6e665d`, `--edge/#e3ddd1`, `--blue/#a84b18`, `--peach/#b83227`, `--kbd/#ece7dc`, `--glow: 12%`），同步 `dt-src/apps/desktop/src/theme-palettes.mjs:5-30` 与 `dt-src/apps/desktop/src/shell.css:14-26` 为统一双主题（暖纸日间 `#f7f5f0`/`#a84b18` + 暖深夜间 `#181614`/`#e0834f`）。
- **`P0-F3` (主路径体验与轮询止血)**：
  - 物理移除 `dt-src/web/components/common/BrandSplashOverlay.tsx` 及 `app/layout.tsx:7,86` 与旧测试引用；
  - 修复 `dt-src/web/components/common/BillingBudgetNotifier.tsx:13-40`：移除 `useEffect` 对 `path` 的依赖，当 `status === "no_budget"` 时停止 60s 定时器轮询（仅靠 `deeptutor:billing-policy-changed` 唤醒）；
  - 修复展开态侧栏点击域名只切面板不导航问题：修改 `dt-src/web/features/ui-layout/classic/ClassicSidebarShell.tsx:441-446`（目前仅 `if (collapsed)` 时调 `navigateTask(domain.href, router.push)`，改为展开态切换不同学习域时同样导航至 `domain.href`）；
  - 修复 `dt-src/web/features/chat/components/ChatWorkspace.tsx:2375-2385` 空消息检查漏检 `selectedAgentSessions.length`，以及 `L2429-2454` Quiz/Visualize/Research 覆盖丢失 `default_kb_dismissed: true`。
- **`P0-F4` (`R24-MED-04` 7 处残留 + `R24-MED-06` + `R24-LOW-02..04`)**：
  - `space-items.ts:47` & `feature-help-content.ts:187,197` 改指 `/learning/practice`；`feature-help-content.ts:290-295` 改写为“2 套主题”；删 `ChatSpaceMenu.tsx:149-156` `my_agents`、`studio-domains.ts:115` `"/agents"`、未用 `PartnerAvatar` 与 `locales/zh/{gongkao,kaoyan,learning-entry}.json`；清 `locales/{zh,en}/guide.json` 退场词条、**`en/app.json` 全部 37 处 `\bDito\b`（清零至 0）**、`zh/app.json` `"阅读好友"`/`"公考练习"`/`"已记加入复习"`（2 处）/`"暂存为 复习卡"` 及 `docs.deeptutor.info`（2 处）；
  - `PocketCaptureStudio.tsx:552-607,1186-1252` 下线虚假“公式 LaTeX 识别”静态桩按钮（Phase 2 彻底收口为极简 LAN 拍图）；
  - `lib/proxy-policy.ts:50` 加 `webmanifest`；`proxy.ts:138-153` 将 `isRetiredPagePath` 移到 `resolveProxyRedirect` 之前（`/partners/groups` 返 `404`）并删 `L198` `gongkao/import`。

#### Phase 0 不变量测试与 DoD
- 新增 `dt-src/tests/invariants/test_phase0_trust_and_cost_invariants.py`（断言 `DEFAULT_ASK_HINT_ENABLED is False`、`tutor_guard` 4 支带点求值不误短路、聊天追问默认零写 `notebook_entries`/`practice_review_events`、`question_harvester` 无假卡且英文题干不覆写真答案、`BUG-52/53` 三桶分流与非过敏）；扩展 `test_security_invariants.py` 与 `ux-security-invariants.spec.ts`（校验所有内部 `href` 与退场路由 `404`）。
- 全套测试 + `npm run check:fast` + `npm run build` + `runtime-web` 部署 + `13782` 实机验证 → 本地 Commit → 停步汇报。

---

### Phase 1 · 大手术去臃肿、核心检索/研读升级、双主题与无障碍骨架落地

#### 后端任务（`P1-B1` ~ `P1-B4`）
- **`P1-B1` (安全解体 `services/synergies/` + 拆除 `plugins/` 基建)**：
  - 按 §3.1 迁移矩阵迁回 6 项确定性小内核并删除 `services/synergies/`、`api/routers/synergies.py`、`auth.py:818-830`、`web/lib/synergies-api.ts`、`ZeroKeyDocBriefDrawer`、`PaperSynthesisModal` 2 个 0-LLM 按钮及 9 个未引用前端组件（含 5 个孤立 Vitest）；
  - 解除 `deeptutor/runtime/registry/capability_registry.py:128-215` 与 `tool_registry.py:79-215` 对 `PluginRegistry` 的 ~30 行耦合后，物理删除 `api/routers/plugins.py`、`deeptutor/plugins/` 商店/Worker/分发代码、`deeptutor_cli/plugin.py`；从 `VisualizeConfigPanel.tsx:169-252` 移除 `.zip` 导入/启停管理（保留 10 种内置可视化器），`creations.py` 收纳至高级模式。
- **`P1-B2` (原生重建 2 项真 AI 功能 + 清零 `encoding_ladder.py` 模板)**：
  - 新建 `dt-src/deeptutor/services/practice/isomorphic_variant_service.py`（Solve-First 真 LLM + 数理 SymPy 验算校验 `new_ans != orig_ans`，错则带反例重试 1 次；非数理选择题过独立 `temp=0` 盲算 + SAQUET，返 `verification_badge`，无模型返 `model_required`）；
  - 新建 `dt-src/deeptutor/services/practice/leech_splitter_service.py`（两阶段 `preview_leech_split` 只读拆 2–3 原子卡 + SAQUET/SymPy/指纹去重，绝不改原卡；`commit_leech_split` 经用户预览确认后单事务落库并可选挂起原卡）；
  - 物理删除 `encoding_ladder.py:130-243` 全部 **3 套**硬编码 STEM 模板（积分/导数/矩阵）、`micro_checks.py:781-835` 空壳兜底与 `card_inbox.py:509-586` 0-LLM 正则假拆卡。
- **`P1-B3` (底座清债：73 处 SQLite + 循环导入 + 164 路由 ACL)**：
  - 落地 §3.2 `open_sqlite()` 清零全仓 73 处句柄泄漏 + AST 不变量；
  - 抽离 `utils/markdown_text.py` 斩断 `reading/store.py:63` 循环导入 + 冷导入不变量；
  - 为 `api/routers/practice/`（148 路由）与 `api/routers/question_notebook.py`（16 路由）全面下沉 `allowed_material_ids` / `assert_entry_accessible` / `assert_draft_accessible` 材料撤权 ACL。
- **`P1-B4` (`BUG-50` + `BUG-51` + `BUG-54` + `BUG-55` + `BUG-56` + 防注入)**：
  - **`BUG-50` (`reading/fts_index.py:90-164, 592`)**：挂载 `fts5vocab(reading_units_fts, 'row')` + 60s TTL DF 缓存按 IDF 排序；剔除双语学术停用词；`max_terms` 升至 `24` 并以跨类别保底配额 + 交错入队替代 `("word:", "num:", "math:", "c2:")` 串行循环（根治混合查询 CJK `0` 存活）；新增 `diversity_mode="lookup"` 放开单书硬上限至 `min(safe_limit, 5)`；
  - **`BUG-51` (`services/rag/pipelines/llamaindex/rerank.py:967-1301`)**：合并 `lacks_source_support` 与 `lacks_hybrid_source_support` 为单一 `_evaluate_source_support(...)`；先在 `_lacks_grafted_target_support()` 双路径接入共享 `_supports_framed_explanation` 与高置信得分护栏，再泛化带显式来源特征的多词来源框架解析器；
  - **`BUG-54` (`reading/paper_workbench.py:76`)**：放宽 `_REF_HEADING_RE` 兼容 `"References and Notes"`、带括号页码范围与紧排编号文献；
  - **`BUG-55` (`reading/headings.py`)**：硬过滤 Markdown 表格行、引导点线与超密集非单调 TOC 页；大跨页启用字号聚类（`>=1.25×`）+ 泛化单调编号；规划视图顶层跨页 `>40p` 自动展开 L2、超上限改为连续页码窗口归并替代 `[::step]`；
  - **`BUG-56` (`reading/symbol_glossary.py`, `services/practice/step_verifier.py`, `services/practice/math_verifier.py`, `utils/json_parser.py`, `reading/ink_lasso_ai.py`)**：重写 `_PLAIN_SYM_RE`（`re.IGNORECASE` + 单字母/无下划线变量 + 数学上下文守卫）；按 **§3.4 四级公式系统双向适配契约**重构 `step_verifier.py` 三路审步器（入口先对齐剥离 `\label`/`\tag`/`\nonumber`、展平 `aligned`/`eqnarray` `&`/`\\` 并归一化 `\bm`/`\dd`/`\dv`/`\pdv`/`\abs`/`\qty`；Track A 非恒等方程同解链豁免 `y=`/`u=`/`du=`/`dy/dx=`/`det(A)=`；Track B 表达式恒等化简链相邻等价核验；Track C 微积分/代换/矩阵算子）；在 `utils/json_parser.py` 新增词法状态机版 `_sanitize_latex_json_escapes()`（完整无损保留全部 Layer 1–4 命令与 `\ce`/`\pu`/`\comm`/`\eqref`）供 `ink_lasso_ai.py:163-186` 共享并加截断字段兜底；
  - **`source_context.py:264-271`**：保留外层 `[Evidence id]...[End evidence id]` 契约，内部对 `{text}` 接入 `wrap_untrusted_document()`。

#### 前端双主题、壳层骨架与无障碍任务（`P1-F1` ~ `P1-F3`）
- **`P1-F1` (极致双主题收口：基于 `32f7e84` 既有澄灯暖纸/暖深主色板完成收口，正式下线 Glacier)**：
  - 更新 `dt-src/DESIGN.md`（保留 `32f7e84` 已落地的澄灯暖纸/暖深主色板，将品牌统一为 `Lucern`、散文与 YAML 严格收敛为 2 套主题 `gemini` 暖纸日间 + `dark` 暖深夜间、新增 §2.2 4 档无过冲动效令牌）与 `dt-src/PRODUCT.md`，运行 `npm run design:generate` + `npm run design:check`；
  - `ThemeScript.tsx` 与设置页主题选择器正式移除 Glacier，将历史存储的 `glacier`/`snow`/`study`/`light` 平滑回落至暖纸日间；清理 `growth-surfaces.css:33-49` 旧钴蓝与 `L96-110` 零偏移光晕；修复 `study.css:40` 纸纹选择器为 `:root[data-theme="gemini"] .dt-app-main`；`studio-chrome.ts:29,78` 在 Dark 主题未显式存储偏好时默认启用 `adaptive` 护眼 PDF；`globals.css` 补全局暖赤陶 `::selection` 并替换 `L1267` `.textLayer ::selection` 钴蓝。
- **`P1-F2` (壳层瘦身 + 移动端双顶栏与阅读器压缩)**：
  - `ClassicSidebarShell.tsx`：当前激活域 `visibleEntries.length <= 1` 且无近会话时自动收起 `240px` 二级面板仅留主铁轨（消除 95% 空板）；对齐 `/learning`、`/space` 域高亮与标题；
  - `AppShell.tsx:156-193`：将 `.dt-mobile-toolbar` 移入 `<PageChromeProvider>` 内挂接 `guideRef`，彻底消除全站 `44+45px` 双顶栏；
  - `ReadingLibrary.tsx:235-264` 加 `flex-wrap`/`whitespace-nowrap` 消 390px 排序按钮折碎；`ReadingWorkspace.tsx` + `ReadingWorkspaceActions.tsx` 桌面顶栏收拢为 `<=10` 主控件（其余入 `⋯`）、移除 `studio-shell.css:165` `!important`、移动端阅读器隐藏外层移动顶栏压至 `top <= 96px`、书名 `>=140px`、可见按钮 `>=44×44px`。
- **`P1-F3` (WCAG AA 对比度、触控目标与排版全线达标)**：
  - 清零全仓 **94 处** `text-muted-foreground/{40..70}`（含 `OrganizedSessionList.tsx:298,428`）与 `ReadingWorkspaceActions.tsx:242` `opacity-75`；调深 Settings 搜索框与向导占位符对比度 `>=4.5:1`；
  - 全站功能文字升至 `>=11px`（`.dt-studio-rail-label`、`CockpitResumeAttentionCards`、`ReadingLibrary` 13 处、`/help` 侧栏）；修 `/learning` 字阶倒挂（`h1 24-27 / h2 18 / h3 15 / body 14`）；`/help` 正文加 `max-w-[68ch]`；
  - 修复所有 `<24px` 控件（向导过滤按钮、阅读预设 `min-h-7 (28px)`、`Toggle.tsx:31` 统一 `h-6 w-11 (24×44px)` + `--primary` 激活轨）。

#### Phase 1 不变量测试与 DoD
- 新增全仓不变量：零 `services/synergies` 引用、AST 零裸 `sqlite3.connect`、冷导入隔离、164 路由撤权 `403`/零泄露、FTS5 混合查询 CJK 非空、RAG 双路径一致、双主题 `design:check` PASS；前端 `impeccable detect --json`（如可用）或实测 0 `low-contrast` / 0 `undersized-ui-text` / 0 `flat-type-hierarchy`；双主题 × 中英 × 1440/390 实机验收 → 本地 Commit → 停步汇报。

---

### Phase 2 · 认知物化、FSRS-6 校准、统一带墓碑同步、网课加固与 `transitions-dev` 精修

#### 后端任务（`P2-B1` ~ `P2-B4`）
- **`P2-B1` (Engine 3 统一学情记忆)**：
  - 按 §3.3 物化 `learner_knowledge_state` 表并写穿更新（修复 `learner_model.py:1399-1405` 漏选 `r.stability`/`r.suspended=0`、用 `stability` 替代 `interval_days` 衰减）；统一 `pedagogy.py:282-309` 与 `tarn_core/cognition.py:279` 列名激活 Sweller 样例效应；
  - 重构 `LearnerCognitionSnapshot`（`MemoryStore` 新增内部 `read_l3_structured()` 消除空占位与 `DeepTutor` 泄露；合并 `book_symbols` 消除 `executor.py:1091-1121` 重复解析；合并重复追问变轨、`practice_step_diagnoses` 与 `practice_blindspot_dismissals` 消除 `executor.py:1122` 盲点雷达互斥；全通道强制 `allowed_material_ids`）；
  - `learning/review_strategy.py:144` 改为调用 15s 缓存 `get_active_fsrs_weights(db_path)`，根除单次复习 **15× 全表扫 revlog**。
- **`P2-B2` (Engine 4 FSRS-6 数学校准 + `R24-MED-01`)**：
  - 落地 §3.3 原生 `d ∈ [1, 10]` `fsrs_step_dsr()` 统一核心（激活 `w17-w19` 当日分支，补齐 7 处 `w20` 透传）；
  - 修复 `services/practice/storage.py:511-553` `overview()` 按教材粒度过滤 `overview_only_material_ids`，不再吞没混合 `L2+L0` 下的活跃考试到期数。
- **`P2-B3` (单一带墓碑同步引擎 `lucern.sync.v2` + Pocket 桌面优先收口)**：
  - 按 §3.3 落地 `sync_card_tombstones`、完整保真 Revlog（`undone_at` 修 `R24-MED-02`、`hint_level_used`/`answer_revealed` 保 Q13 卫生、修 `webdav_sync.py:403,688` `is_mistake=0 -> 1` 篡改）、`AESGCM` + `>=6` 位配对码 + `asyncio.to_thread()`、`sync_engine.py:450-491` 两阶段预检 ACL 与 SQL `WHERE` 分页（修 `R24-LOW-01`）；
  - 物理删除 Ink/MindMap 同步死壳、`dt-src/apps/pocket-pwa/`、593 行 Python f-string 刷卡/音频/伪费曼 HTML、孤岛 `/pocket/app` 挂载及 `PocketCaptureStudio.tsx` 重复刷卡/音频 UI，仅保留**极简 LAN 扫码拍题/草稿传回桌面**（修好 HTTP `Content-Length`/chunked 与异步读盘）与 `apps/browser-clipper/`；瘦身 `MobileSyncAndRemindersSection.tsx`（1,094L → ≤350L）。
- **`P2-B4` (`BUG-57` + Obsidian/Zotero + Deep Research + Electron 独占网课加固)**：
  - `document_extractor.py` & `reading/extract.py` 剥离 Markdown frontmatter/`[//]: #` 并原生接入 `.vtt`/`.srt`；`ecosystem_sync.py:928` 兼容 `Path` 并复用单一 BibTeX 解析器，Obsidian 反向导入默认关 `include_highlights`、加预览、屏蔽行内代码/公式与 Dataview `Key :: Val`；`importing.py:334,372-377` 遍历所有可见非空表并补 `Concept`/`Definition`/`Front`/`Back` 别名；
  - `agents/research/` 补 4 处断点（`paper_search_tool.py` 接入 `_attach_retraction_status()` + `CitationManager` 禁撤稿文献作正面论据、挂载带 ACL 只读 `reading_fts_search`、外部输出过 `wrap_untrusted_document()`、Phase 4 后置 0-Token `academic_bridge` 审校）；
  - `BrowserStudySidecar` 保留 `910a9d4` 已在 4 处入口组件完成的 Web 端隐藏（仅补直接访问 `/learning/video-browser` 的 Web 端守卫）；Electron 端改造 `dt-src/apps/desktop/src/learning-browser.mjs:412-434,519-534`（取消主世界注入与 `setDisplayMediaRequestHandler` 整屏授权竞态，改隔离世界 `<video>.captureStream()` + 字幕提取）、修 `lecture_workbench.py:768-772`（`WhisperModel` 单例缓存 + `NamedTemporaryFile(delete=False)` 关闭句柄后再 `transcribe()` 并在 `finally` 删除）、`BrowserStudySidecar.tsx` 接 `MarkdownRenderer`/KaTeX 与多轮历史 + 延迟建库 + 预览 `ungraded` 卡删模板兜底、`browser_connection.py` 国内站解耦 YouTube 探针与消除双重探活及旧 `DeepTutor` 策略组名。

#### 前端动效、微交互与色板收口任务（`P2-F1` ~ `P2-F3`）
- **`P2-F1` (Layer 2 全部 12 项工程修补)**：按 §2.1 表格逐项落地（`Ctrl+K` 0ms、解开 CSS/FM 互搏、单一温和降敏、`ComposerTrayMenu` 换 `autoUpdate` + `ease-out 110ms`、`ComposerTray` 与 `TurnNavigator` 迁往 `transform`、拆 `dt-pop-in`、去过冲曲线与静止 `will-change`、位移 hover 加 `(hover: hover)` 门控）。
- **`P2-F2` (Layer 3 `transitions-dev` 9 类微交互)**：按 §2.2 逐项落地（含淘汰 9 处 `layoutId` 并将 `MotionProvider` 由 `domMax` 瘦身为 `domAnimation`、`globals.css:287` 补 `summary { list-style: none }` + `21-accordion`、`Modal` 删死类名换 `06-modal`、全双主题开放 `22-toast` 等）。
- **`P2-F3` (硬编码彩板 + `transition-all` + Craft-Floor 收口)**：
  - 清零前 10 重灾文件硬编码彩板（`PracticeSession` 107、`FirstRunModelWizard` 76、`QuizViewer` 68、`PaperSynthesisModal` 64、`ReadingConceptMapModal` 60、`QuestionCard` 59、`AcademicCitationBar` 57、`PocketCaptureStudio` 52、`GoalGradedRoadmapPanel` 51、`KbIndexVersionsSection` 50）与全仓 34 处 `transition-all`，在 `scripts/design-tokens.mjs` 加防回退棘轮；
  - 消除 `/help`/`/pocket`/`/chat` `nested-cards`、`gemini.css:28-32` 幽灵分割线、`co-writer/page.tsx:327` emoji `📓`、`PracticeSession.tsx:730` 原生 `<progress>` 与 `L2557-2573` 双“跳过”层次、冲突 `.dt-select` 重复箭头（`globals.css:335-341`）、翻译 `StudyPackPanel.tsx:231-234`。

#### Phase 2 不变量测试与 DoD
- 新增不变量：FSRS-6 Torch/Online/Replay `<1e-6` 零漂移、同步墓碑 + Undo 零复活 + `is_mistake=0` 守恒 + Q13 字段保留、混合 `L2+L0` `overview.due == len(queue)`、认知快照 ACL 零泄露、Windows 临时文件句柄释放；双主题 × 普通/减动效实机验收 → 本地 Commit → 停步汇报。

---

### Phase 3 · 核心巨石 UI 拆解与受控按需懒加载 GSAP 升级

- **`P3-1` (`FirstRunModelWizard.tsx` 3,655L → 6 模块)**：合并 3× `fetch-models`、3× `test/apply/409`、4 套重复目录，删死分支 `L2067` 与 `<TarnLogoMark>`；**100% 保留 §0.1 已验收的独立本地 Ollama 子页、静态不可点击 2×2 离线能力展示条、1+4 体验/样书触发与 `WarmSelect`**；**保留「一键配齐对话 + 视觉 + 向量模型」**，对话模型校验通过即秒进主工作台，Vision/Embed/STT/Rerank 后台非阻塞异步绑定并给轻量进度提示。
- **`P3-2` (`ChatWorkspace.tsx` 3,620L → 主壳 ≤500L + 6 域 Hook；联动拆解 `ChatComposer` 2,233L / `ChatMessageList` 3,192L 等)**：
  - **100% 保留 `7a77bdc` 已落地的「隐藏系统自动发送划词提示词气泡」契约**（仅用户手动追问显示用户对话框气泡）；
  - 输入栏默认仅露出「资料库/教材、论文选区、笔记/错题」3 项核心上下文，其余 5 项低频选择器收纳进「更多上下文」折叠菜单（使用 `05-menu-dropdown` 微过渡）；
  - 消除 `handleSend` 49 项依赖膨胀与内联回调击穿 `React.memo`，收拢 114 个 props 为结构化域对象；
  - 提升 `shared/ui/Button.tsx` 与 `WarmSelect.tsx` 复用率；对接 Phase 1 原生错题同构变式面板与两阶段难卡拆卡预览弹窗。
- **`P3-3` (受控按需懒加载 GSAP — 仅限 2 处高阶场景)**：
  - 严格遵守 `.agents/skills/gsap-skills/SKILL.md`：动态 `import("gsap")` + `@gsap/react` `useGSAP({ scope })` + `gsap.matchMedia()` 减动效回退，零主包膨胀；
  - 仅用于：① Mastery 知识图谱解锁时间线与 SVG 路径描边（`TopicAtlas.tsx`，替代 `mastery-theme.css` 脆性过冲 keyframes）；② 交互式数理教学可视化实验室（`ReadingConceptMapModal.tsx` / `InteractiveMathLab.tsx`）运行时 `pause/reverse/seek` 控制。
- **Phase 3 终审验收**：`npm run check`（全量零跳过）+ 全量后端 `pytest tests/invariants/` + 双主题（暖纸日间/暖深夜间）× 中英双语 × 4 宽度（`390/720/820/1440` + `200%` 缩放）× 普通/减动效 × Web/Electron 全矩阵实机验收（目标 `impeccable critique >= 32/40`、`audit >= 16/20`）→ 本地 Commit → 最终汇报。

---

## §5 开箱即用：直接粘贴给 Codex 的分阶段启动提示词

> **使用方式**：在 Codex 中打开工作目录 `<repo-root>`（确认位于分支 `ux-overhaul-sandbox`），按顺序每次复制 1 个 Phase 提示词即可（等上一阶段验收通过后再发下一段）：

### ▶ Phase 0 启动提示词（直接复制）
```text
请严格以仓库内 `docs/plans/2026-11-26-codex-master-execution-spec.md` 为唯一施工总规，在当前沙盒仓库 `<repo-root>`（分支 `ux-overhaul-sandbox`）中仅执行 **Phase 0（P0-B1 ~ P0-B6 与 P0-F1 ~ P0-F4）**。

强制遵守 §0 全部隔离红线及 §0.1 已落地沙盒基线防回退契约（严禁触碰主仓 Sdeeptutor、严禁触碰端口 8001/3782、严禁触碰 V3 语料、严禁 git push、严禁修改 dt-src/web-v2/、严禁回退已落地的澄灯暖纸色板/`WarmSelect`/静态 2×2 展示/隐藏自动气泡/四级公式系统、前端构建前必须停 13782）。

完成编码后必须：
1. 补齐 Phase 0 要求的全部全仓不变量测试（含 `test_phase0_trust_and_cost_invariants.py`、扩展 `test_security_invariants.py` 与 `ux-security-invariants.spec.ts`）；
2. 跑通相关 pytest、vitest、tsc/typecheck、`npm run design:check`、`npm run i18n:check`、`npm run build` 并同步部署至 `D:\lucern-workspace\runtime-web`，重启 `18001`/`13782` 实机检查无报错；
3. 在 `ux-overhaul-sandbox` 做清晰的本地提交，不要提前进入 Phase 1，提交后汇报改动清单、测试结果与残余风险等待确认。
```

### ▶ Phase 1 启动提示词（Phase 0 确认后复制）
```text
Phase 0 已确认通过。请继续依据 `docs/plans/2026-11-26-codex-master-execution-spec.md` 与 `.agents/rules/ui-design-guidance.md`，在沙盒分支 `ux-overhaul-sandbox` 执行 **Phase 1（P1-B1 ~ P1-B4 与 P1-F1 ~ P1-F3）**。

重点要求：
1. 严格按 §3.1 迁移矩阵安全解体 `services/synergies/`（保留精简版 `GoalGradedRoadmapPanel` 与 `24h 闭卷重测` 迁至原生端点，下线 `ZeroKeyDocBriefDrawer` 与 `PaperSynthesisModal` 2 个 0-LLM 按钮）并拆除零用户插件基建；
2. 原生用真实 LLM + SymPy/预览确认重建 `isomorphic_variant_service.py` 与两阶段 `leech_splitter_service.py`，清零 `encoding_ladder.py` 3 套硬编码模板；
3. 落地 `open_sqlite()` 清零 73 处句柄泄漏、斩断 `reading/store.py:63` 循环导入、164 路由全面下沉 ACL，并完成 `BUG-50/51/54/55/56`（`step_verifier`/`math_verifier`/`json_parser` 严格落实 §3.4 四级公式双向适配契约，且新卡片/步骤 UI 一律走 `MarkdownRenderer`/`InlineMathText`）；
4. 前端严格先改 `dt-src/DESIGN.md` 再跑 `npm run design:generate`，正式收敛为双主题（暖纸日间 + 暖深夜间，下线 Glacier），落地自适应单栏侧栏、消除移动端双顶栏、清零 94 处低对比度文字与 `<24px` 控件（含同步修整 `MathErrorRescueCard.tsx` 字号/按钮高度与 `transition-colors`）；
5. 补齐全仓不变量测试（含确保 6 套四级公式测试 78/78 全绿）、跑通前后端门禁与构建部署 `13782` 双主题实机核验，本地提交后止步汇报。
```

### ▶ Phase 2 启动提示词（Phase 1 确认后复制）
```text
Phase 1 已确认通过。请继续依据 `docs/plans/2026-11-26-codex-master-execution-spec.md` 与 `.agents/rules/ui-design-guidance.md`，在沙盒分支 `ux-overhaul-sandbox` 执行 **Phase 2（P2-B1 ~ P2-B4 与 P2-F1 ~ P2-F3）**。

重点要求：
1. 物化 `learner_knowledge_state` 激活 Sweller 样例效应，重构 `LearnerCognitionSnapshot` 并根除 `review_strategy.py` 15× 全表扫；
2. 落地 FSRS-6 原生 `d10` 唯一核心（激活 `w17-w19`、补 7 处 `w20`、修 `R24-MED-01`）；
3. 落地 `lucern.sync.v2` 单一带墓碑同步引擎（`deleted_sync_keys`、`undone_at`、`hint_level_used`/`answer_revealed`、修 `is_mistake=0` 篡改、`AESGCM`、`to_thread`、`R24-LOW-01`）并完成 Pocket 桌面优先收口（仅留极简 LAN 拍图与 `apps/browser-clipper/`）；
4. 完成 `BUG-57`、Obsidian/Zotero 加固、`agents/research/` 4 处断点合流与 Electron 独占 `BrowserStudySidecar` 5 项安全/Windows 修复；
5. 前端完成 §2.1 全部 12 项动效修补、§2.2 9 类 `transitions-dev` 微交互（淘汰 `layoutId`、`MotionProvider` 瘦身为 `domAnimation`）、前 10 重灾文件硬编码彩板清零与 `design-tokens.mjs` 防回退棘轮；
6. 补齐 FSRS-6 `<1e-6`、墓碑/Undo/`is_mistake=0`、Windows 句柄等不变量测试，构建部署并双主题+减动效实机核验，本地提交后止步汇报。
```

### ▶ Phase 3 启动提示词（Phase 2 确认后复制）
```text
Phase 2 已确认通过。请继续依据 `docs/plans/2026-11-26-codex-master-execution-spec.md` 与 `.agents/rules/ui-design-guidance.md`，在沙盒分支 `ux-overhaul-sandbox` 执行 **Phase 3（P3-1 ~ P3-3）**。

重点要求：
1. 拆解 `FirstRunModelWizard.tsx`（保留一键配齐对话+视觉+向量模型，但辅助绑定改为后台非阻塞异步）与 `ChatWorkspace.tsx` / `ChatComposer.tsx` / `ChatMessageList.tsx`（输入栏渐进收纳核心 3 项 + 「更多上下文」，消除 `handleSend` 49 依赖与 `React.memo` 穿透，对接原生同构变式与两阶段难卡拆卡弹窗）；
2. 严格按 `.agents/skills/gsap-skills/SKILL.md` 仅在 Mastery 知识图谱解锁与交互式数理可视化实验室按需动态懒加载 GSAP（`useGSAP` 清理 + `gsap.matchMedia()` 降敏回退）；
3. 跑通全量 `npm run check`（零跳过）、全量后端不变量 `pytest` 与双主题 × 中英 × 4 宽度/200% 缩放 × 普通/减动效实机验收，本地提交并产出全四阶段终结报告。
```

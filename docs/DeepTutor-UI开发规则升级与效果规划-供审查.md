# DeepTutor 前端 UI 开发规则升级与效果扩展规划（供多 Agent 审查稿）

> **编制日期**：2026-11-16  
> **适用对象**：`dt-src/`（Web 前端与 `DESIGN.md`）、`deeptutor-home/`（本地桌面原生壳、补丁与部署链）、`DeepTutor-审查包/`（工程与验收规范）  
> **综合输入**：
> 1. 桌面端外部主题方案：`C:\Users\gao\Desktop\UI_THEME_SYSTEM_SPEC.md`
> 2. 近期 UI 改造交接包：`DeepTutor-UI改造-交接包-20261115/`（含 `00`–`07`）及续更记录 `DeepTutor-UI改造-变更记录.md`（至第 28 轮）
> 3. 既有前端规则链路：`dt-src/AGENTS.md`、`dt-src/.agents/skills/deeptutor-ui/SKILL.md`、`dt-src/DESIGN.md`、`DeepTutor-审查包/05-开发与验收方法.md`、`DeepTutor-审查包/DESIGN.md`
> 4. 真实代码与工具链核查：`dt-src/web/`、`dt-src/deeptutor/`、`deeptutor-home/desktop/`、`deeptutor-home/tools/`

---

## 0. 给审查 Agent 的核验指引（必读）

本文件不是直接改代码的补丁，而是一份**规则重构与 UI 效果路线图提案（RFC）**。请其他审查 Agent（如 Codex / DSH）按以下原则审查，再进入任何代码修改：

1. **只认实证**：本文件中引用的每个既有文件路径、符号、门禁阈值均来自当前磁盘实读。审查时若发现某一路径在后续提交中变动，以仓库实时状态为准。
2. **先对齐，不重造**：优先检查本提案是否妥善收敛了「`dt-src` 上游规范」与「`DeepTutor-审查包` 本地规范」的分裂，是否避免了与既有 `ThemePreviewCard`、`useAnimatedNumber`、`liquid-overlays.css`、`reading-display-preferences.ts` 重复建设。
3. **重点裁决第 5 节的 6 个待拍板问题**：在用户或审查者未就那 6 个冲突点作出明确决定前，不得擅自更改 `DESIGN.md` 主色/引用色语义或删改主题 ID。

---

## 1. 现状测绘：当前并存的三条规则链与主要断层

目前工作区内同时存在**三套互相引用但已出现版本漂移的 UI 规则与工具链**，外加一份未对齐现状的外部主题方案：

| 链路 | 核心文件 | 当前实际状态 | 发现的问题 / 断层 |
| :--- | :--- | :--- | :--- |
| **A. 源码仓库链**（`dt-src`） | `dt-src/AGENTS.md`<br>`dt-src/.agents/skills/deeptutor-ui/SKILL.md`<br>`dt-src/DESIGN.md` (v2.0)<br>`dt-src/web/scripts/{design-tokens,route_budgets,i18n_audit,i18n_parity}.mjs` | 5 套主题（`light`/`dark`/`snow`/`glacier`/`study`）+ `system`；`npm run design:generate` 单向生成 `app/design-tokens.css` 和 `lib/design-motion.ts`；`check:fast` + `perf:check` 严格卡控。 | 1. 未覆盖 `deeptutor-home/desktop/` 原生壳主题联动；<br>2. 已有 20+ 处散落 `backdrop-blur` 与 `ThemePreviewCard.tsx` 手写色板未纳管；<br>3. `lib/theme.ts` 未写 `data-theme-mode`，导致 `thinking-orbs/theme.ts` 浅色误判。 |
| **B. 审查包与本地工具链**（`DeepTutor-审查包` & `deeptutor-home`） | `DeepTutor-审查包/05-开发与验收方法.md` (§6)<br>`DeepTutor-审查包/DESIGN.md` (v1.0)<br>`deeptutor-home/tools/{design_lint.py, dt-design-check.py, dt-web-deploy.py}` | 确立了「九步链路」「五段式 UI 规格」「8 条验收」与「构建不等于部署、只认真实窗口读数」铁律。 | 1. **`DESIGN.md` 已分裂**：`DeepTutor-审查包/DESIGN.md` 仍停留在 v1.0（单套浅/深 + `#D9F24A` 酸性青柠），与 `dt-src/DESIGN.md` v2.0（5 主题、`readingLayout`、`glacier`）直接冲突；<br>2. `design_lint.py` 与 `dt-design-check.py` 硬编码指向 `DeepTutor-审查包/DESIGN.md` 和 `globals.css`，未跟进 `design-tokens.css` 与 5 主题；<br>3. 未写入 `i18n_audit.mjs` 对 8 语种 100% 覆盖的约束。 |
| **C. 2026-11-15/16 UI 改造交接链** | `DeepTutor-UI改造-交接包-20261115/{00..07}`<br>`DeepTutor-UI改造-变更记录.md`（续至第 28 轮） | P0（`splash-v2` + `close-panel` + `bootVeil`）与 P1 审计已完成；P2（阅读进度线、章节已读、提示展开）+ P3-1 圆形揭示已写入 `dt-src/web`。 | 1. 3 项 Web 改动尚未经 `dt-web-deploy.py` 部署到 `deeptutor_web`，真机未验；<br>2. `01-开发清单.md` 的 P3 项尚未对照真实代码去重（如 `P3-2` 已存在、`P3-10/P3-12` 不合适）；<br>3. 变更记录第 27–28 轮（否决改主色、起草「书斋 v2」）尚未回流进交接包与 `DESIGN.md`。 |
| **D. 桌面外部主题方案** | `C:\Users\gao\Desktop\UI_THEME_SYSTEM_SPEC.md` | 提出重新定义 `--bg-canvas` 等变量、5+2 全新主题 ID、卡片预览、排版开关、`srcdoc` 暗色适配、PDF 纸墨模式。 | **直接执行会破坏既有体系**：绕开 `DESIGN.md` 与 `design-tokens.mjs`；重命名主题会打断后端 Pydantic 枚举、`release-ui-matrix.audit.ts` 和桌面原生壳；PDF 整页反色会毁掉标注层；但其中 `srcdoc` 适配、PDF 纸墨、Thinking Orb 基板同步、System Pair 属于真痛点。 |

---

## 2. 交接包与外部提案的逐项审计（先去重、再排雷）

### 2.1 对 `DeepTutor-UI改造-交接包-20261115/01-开发清单.md` 既有十二项与 P3 待办的审计

| 清单编号 | 效果/任务 | 代码现状核实 | 调整建议 |
| :--- | :--- | :--- | :--- |
| **P2-1** | 阅读进度线 (`ReadingProgressLine.tsx`) | 已写入 `dt-src/web/components/reading/ReadingProgressLine.tsx`，使用 `document.body` `MutationObserver` + JS `scroll` 监听 + `scaleX`，挂在 `ReadingWorkspace.tsx`。 | **保留并补真机验收**：重点核查深色/书斋下 `2px` 线宽可辨度、`z-index: 40` 与 `glacier.css` `.reading-v2 > header { z-index: 40 }` 是否打架、双栏对比视图滚动定位是否准确；后续可评估用 CSS Scroll-Driven Animations 渐进替换监听。 |
| **P2-2** | 目录已读勾选 (`chapter-read.ts` + `SourceNavigator.tsx`) | 已写入，按 `material_id` 存 `localStorage`，含 `aria-pressed` + `Check` 双编码。 | **保留并补真机验收**；如需在目录头部显示「已读 X/N」，`count` 已返回，成本极低。 |
| **P3-1** | 主题切换圆形揭示 (`theme.ts` + `globals.css`) | 已写入，但 `AppearanceSettingsSection` / `ThemePreviewCard` 调用链未传 `{ x, y }` `origin`，目前固定从屏幕中上展开。 | **补齐 `origin` 坐标透传**，让切换确实从被点击的主题卡片中心扩散；并测试切换瞬间与 View Transition 的兼容性。 |
| **P3-2** | 统计/费用数字滚动 | **`dt-src/web/lib/use-animated-number.ts` 已存在**！`TodayReviewCard.tsx` 已在用（含 `aria-hidden` 视觉层 + `prefers-reduced-motion` 直出）。 | **改为「复用既有 Hook」**，禁止另写第二个计数器 Hook；仅在练习统计卡片等低频汇总数字上按需接入。 |
| **P3-3** | 骨架屏与内容淡入 | `SkeletonBlock.tsx`、`QuietLoading`、`RouteLoading` 已存在。 | 维持「既有完成」状态，不新增。 |
| **P3-4** | 空状态插画（Lottie `<80KB` 或静态 SVG） | **`route_budgets.mjs` 显示 `/chat` 预算 `1060KB`（实测已用约 `1017KB`），阅读器预算 `1220KB`（已用 `1217KB`）**。 | **明确禁用 Lottie**：引入 `lottie-web` 会直接击穿路由 JS 预算且违背「不新增依赖」原则。统一规定使用**轻量内联静态 SVG（`<4KB`）**或 CSS 装饰。 |
| **P3-6** | 命令面板 / Toast 毛玻璃浮层 | `liquid-overlays.css` 在 `glacier` 下**已完整实现**（含 `prefers-reduced-transparency` 与 `forced-colors` 回退）；同时全仓已有 20+ 处散落的 `backdrop-blur` 工具类。 | **收口治理**：毛玻璃材质只在 `glacier`（及全局受控的浮层契约）下生效，先清理散落的 `backdrop-blur`，避免同屏超 2 层合成开销。 |
| **P3-8** | 空状态聚光灯 | `LearningEmptyState` 目前为纯边框虚线框；聊天空态已有大字欢迎区。 | **保留为低优先级 C 区**：仅在桌面精细指针（`hover: hover` and `pointer: fine`）下以极淡径向渐变（`α ≤ 0.06`）使用，`reduced-motion` 和触屏直接关闭。 |
| **P3-9** | 统计数字/版本号 Scramble | `splash-v2` 标题解码已验证；应用内暂无承载体。 | **降级为可选**：仅限非关键只读数字/版本号（纯拉丁/数字，不作用于中文、正文和交互标签），不作为重点投入。 |
| **P3-10** | 空状态主 CTA 磁吸按钮 | — | **建议正式撤回（不取）**：磁吸会让可点击按钮在指针接近时发生位移，违背 `DESIGN.md` 第 459 行「交互控件在指针交互期间保持原地不动」的可靠性原则，且对精细/辅助指针不友好。 |
| **P3-12** | 播放器控件新拟态 | `MediaReadingStage.tsx` 的音视频均使用浏览器原生 `<audio controls>` / `<video controls>`（无法在不自建播放器的前提下改内嵌按钮样式）。 | **建议正式撤回（不取）**：暗色主题下新拟态边界对比度难以满足 WCAG AA，且重构原生媒体控件会引入不必要的状态复杂度与包体积。 |

### 2.2 对 `UI_THEME_SYSTEM_SPEC.md` 关键冲突与技术盲区的处理结论

- **不可直接采纳的部分**：
  1. 绕开 `dt-src/DESIGN.md` 手写第二套 `--bg-canvas` / `--text-primary` / `--accent-primary` 变量；
  2. 将既有 5 主题重命名为 `parchment-sage` 等并把 `snow`/`light` 合并（会删掉纯白 `snow`，同时违背你在 `变更记录.md` 第 35–36 轮刚否决过的暗色琥珀主色与冰川暮山蓝）；
  3. 另建 `--nb-*`（与现有 `--folder-*` 重复）和 4 组写死英文的 `--persona-*`（与 `PARTNER_COLORS` 及自定义 Partner 冲突）；
  4. 假定 `Co-Writer` 已有 Diff 视图、假定代码已有 `:lang(zh-TW)` / `:lang(ja)` / `:lang(ko)` 规则。
- **必须吸收修复的真问题**：
  1. `lib/theme.ts` 同步设置 `data-theme-mode="light" | "dark"`，修复 `thinking-orbs/theme.ts` 在「OS 深色 + 应用浅色」时的误判；
  2. 修复 `render_mode=html` 与交互书 `srcdoc` `<iframe>` 在暗色模式下的刺眼白框；
  3. 为 `PdfDocumentView` 补上复用 `readerTheme` 的纸墨护眼阅读模式；
  4. 为 `System` 模式增加可选的浅/深主题配对，并打通 `deeptutor-home/desktop/` 原生壳全链路同色。

---

## 3. 检索与扩展：值得落入 DeepTutor 的高价值 UI 效果矩阵

结合现代浏览器原生能力（2025–2026 基线 CSS/Web API）与 AI 文档学习工作台交互研究，以下 **8 类效果**既契合 DeepTutor「文档优先、长文阅读、可核验 AI 辅导」的产品气质，又能严守 `route_budgets.mjs` JS 预算（多数接近 **0 KB JS 增量**）：

| 优先级 | 效果/能力名称 | 所属表面 | 解决的具体问题与教学/体验价值 | 推荐技术路径（零/低依赖） | 降级与约束 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **P0** | **沙箱 `srcdoc` Widget 实时主题桥接** | Surface A（Visualize HTML / 交互式教材块） | 解决暗色主题下互动图表/物理模拟闪出大白框、切主题状态重置的问题。 | 在 `lib/iframe-html.ts` 按当前主题模式注入 `<meta name="color-scheme">` 与 `--dt-bg/fg/accent/border`；因 `sandbox="allow-scripts"` 无同源权，**禁止重刷 `srcdoc`**，由 `VisualizationViewer.tsx` 监听主题变化发 `postMessage('dt:theme-change')` 给 `BRIDGE_SCRIPT` 原地更新样式（仅对未自定背景的页面兜底）。 | 若 Widget 自身声明了显式背景色或 `color-scheme`，尊重其作者样式，避免“暗字配暗底”。 |
| **P0** | **PDF 纸墨模式 + 画布隔离滤镜 + 智能标注叠色** | Surface A（Immersive Reading PDF） | Text/EPUB 已有 `readerTheme` (`auto/sepia/night`)，唯独 PDF 长期固定白纸，夜间看高数/会计教材刺眼。 | 复用 `reading-display-preferences.ts` 的 `readerTheme`；滤镜（`sepia` / `invert(0.9) hue-rotate(180deg)`）**仅挂载于 `<canvas>`**，外框底色同步切纸/墨色，`.textLayer` 与 `AnnotationLayer` 保持零坐标偏移；Night 模式下将标注从 `multiply` 切至 `screen` 降不透明度并重验 `.dt-reader-flash` 与错误遮罩对比度。 | 若开启高对比度模式（`forced-colors: active`）退回系统 `Canvas/CanvasText`。 |
| **P1** | **引用双向悬停共振（Citation Hover Resonance）** | Surface A↔B（对话引用芯片/来源卡 ↔ 阅读器原文） | `globals.css:1120` 规定**落页后的引用高亮必须静止可读**；但在伴学双栏已同时打开时，鼠标悬停在回答里的 `[p.57]` 或来源卡上，让阅读器同页对应的 `.dt-reader-flash` 或标注框产生极克制的 `150ms` 边框/阴影呼吸强调，可瞬间建立「回答 ↔ 原文」空间锚定。 | 仅在客户端内存态广播 `hoverCitationKey`；阅读器本身落页高亮仍保持 `rgba(255,221,0,0.5)` 静态铺底，仅在悬停联动瞬间加一层 `outline` 过渡（`duration-short`），离开即复原。 | `prefers-reduced-motion` 下直接切静态 `outline`，无过渡；跨页不自动强制滚动以免打断用户当前视口。 |
| **P1** | **阅读器「专注模式（Focus / Zen Mode）」** | Surface A（`ReadingWorkspace`） | 三栏阅读（目录 + PDF + 伴学聊天）在 1280×860 桌面窗口容易信息过载；按单键 `F`（非输入焦点时）或点顶栏按钮平滑收起侧栏与抽屉，让教材居中于最佳阅读宽。 | 复用 `useReadingPanelLayout`，**不覆盖用户手动拖拽保存的栏宽**（遵守 `SKILL.md:29`）；用 `transition` 配合 `duration-medium` 与 `--dt-ease-standard`。 | 小屏（`<1024px`）本就为抽屉布局，隐藏不适用触发；输入框聚焦时不响应单键 `F`。 |
| **P1** | **零 JS 现代 CSS 布局与稳定性三件套**<br>(`scrollbar-gutter` + `overscroll-behavior` + 暗色字重抗光晕) | Surface A/B（全局滚动区/弹窗/暗色正文） | 1. 列表筛选或流式输出出现滚动条时不再横向跳动 9px；<br>2. Electron/Edge 嵌套抽屉滑到底部不触发外层整页回弹（scroll-chaining）；<br>3. 暗色主题下浅字在深底上的光学膨胀（halation）会降低数学公式和长文清晰度。 | 1. 将 `.dt-fav-records` 已用的 `scrollbar-gutter: stable` 推广至阅读器、会话列表、抽屉容器；<br>2. 全局所有滚动面板统一 `overscroll-behavior: contain`；<br>3. 在 `.dark` 下为长文/标题微调 `-webkit-font-smoothing: antialiased` 与字重阶梯、禁止纯白 `#FFFFFF` 正文（保持 `#E8E4DE` 类暖白）。 | 纯 CSS 原生支持，**0 KB JS 增量**，对旧浏览器的回退完全无害。 |
| **P1** | **零 JS 原生 CSS 动效升级**<br>(`@starting-style` + `interpolate-size` + `scroll()` 进度/吸顶线) | Surface B（浮层/折叠面板/工具栏） | 替代容易漏掉的 JS 高度测量和 scroll listener，让弹窗入场、`<details>` 折叠、滚动后才出现的工具栏底线在合成线程上顺滑运行。 | 1. 弹出菜单/Tooltip 用 `@starting-style` + `transition-behavior: allow-discrete` 实现原生进出场；<br>2. 在 `@supports (interpolate-size: allow-keywords)` 下为 `<details>` / 推理过程折叠提供自然高度过渡，并保留 `.dt-reveal-block`（`0fr→1fr`）兼容；<br>3. 工具栏滚动后显隐分割线可用 `animation-timeline: scroll()` + `view-timeline`，作为 `ReadingProgressLine` 未来去 JS 化的渐进路径。 | 全部包在 `@media (prefers-reduced-motion: no-preference)` 内；不支持的新属性浏览器自动退回瞬时显隐。 |
| **P2** | **外观系统精修：预览卡与 `DESIGN.md` 单源构建 + Origin 扩散 + System 配对** | Surface B/C（Settings → Appearance） | 1. 消除 `ThemePreviewCard.tsx` 手写十六进制与 `DESIGN.md` 漂移；<br>2. 让 P3-1 圆形揭示真正从点击的那张卡扩散；<br>3. 支持 `System` 下自选浅/深配对（例如「经典白/黑」vs「书斋/夜读」）。 | 1. 扩展 `design-tokens.mjs` 输出预览卡片所需的轻量色板 JSON/TS 或让卡片直接复用作用域 CSS 变量；<br>2. `ThemePreviewCard` 点击传 `getBoundingClientRect()` 中心坐标至 `updateTheme(..., origin)`；<br>3. 增加 `system_light_theme` / `system_dark_theme` 可选配置。 | 不影响既有 `theme` 单字段读写；旧版 `interface.json` 无缝回落默认 `snow ↔ dark`。 |
| **P2** | **AI 流式交互状态微反馈**<br>（回底胶囊 + 原文/推导分带标 + 按键提示） | Surface A/B（Chat / Practice） | 当学习者向上回看前文导致 `useChatAutoScroll` 暂停跟随时，缺少明确「正在后台继续生成 + 一键回底」的静默胶囊；另外需要视觉上直观区分「教材原文」与「AI 推演」（对齐体验清单 I5）。 | 1. 在 `ChatMessageList` 滚离底部时浮现轻量「回到底部 / 新内容生成中」胶囊（随流结束收起）；<br>2. 深化 `learning-typography.css` 已有的 `.dt-answer-band` 左细线与微标签（不使用大面积色块或霓虹边框）。 | 胶囊固定在底栏上方安全区，不遮挡输入框和停止按钮；遵循 `05 §6` 不把计时器塞进持续朗读区域。 |

> **主动放弃的低价值/反效果项**：3D 翻书、WebGL/粒子背景、光标拖尾（⑩）、色散折射（⑤）、磁吸位移按钮（P3-10）、暗色新拟态控件（P3-12）、Lottie 重运行时（P3-4）。

---

## 4. 规划升级：DeepTutor 前端开发规则 v2.0（标准草案）

建议将分散在 `dt-src/AGENTS.md`、`dt-src/.agents/skills/deeptutor-ui/SKILL.md` 和 `DeepTutor-审查包/05-开发与验收方法.md` §6 的规则，按以下 **6 条正式契约** 进行分层升级（避免多处重复复制正文，由 `AGENTS.md` 和 `05 §6` 引用统一入口）：

### Rule 1 · 令牌唯一源收口与「三层颜色分类法」
- **唯一源收口**：正式将 `dt-src/DESIGN.md`（v2.0+）定为全项目（含 Web 与桌面原生壳）的**唯一视觉令牌源**；归档并停止维护已过时的 `DeepTutor-审查包/DESIGN.md`（v1.0 酸性青柠）。
- **单向生成流**：修改视觉令牌只能改 `dt-src/DESIGN.md` YAML → 运行 `cd dt-src/web && npm run design:generate` 生成 `app/design-tokens.css` 与 `lib/design-motion.ts` → 由 `npm run design:check` 与 `tests/design-token-parity.test.ts` 校验。**禁止手改生成文件或绕过 `DESIGN.md` 在 `globals.css` 另建第二套主题变量。**
- **三层颜色分类（结束“字面值拉锯战”）**：
  1. **界面语义色（UI Chrome）**：组件内**严禁**出现 `#hex`、`rgb()`、`rgba()` 或硬编码时长/贝塞尔，必须用 `var(--dt-*)`、`var(--background/--foreground/--primary/...)` 或对应 Tailwind 类；
  2. **结构域覆写色（Theme-Scoped Surface）**：仅允许主题级样式文件（如 `study.css` 的 `.dt-app-sidebar`、`glacier.css` 的 `--liquid-*`）在局部作用域重映射语义变量，但必须满足对应基板的对比度校验；
  3. **数据与用户色板（Data & User Palettes）**：`--folder-*`（收藏夹/笔记本分类）、`PARTNER_COLORS`（伙伴头像）、`svg-theme.css`（可视化 9 色阶）、`AnnotationLayer` 的 `COLOR_INK`（PDF 荧光笔）属于**数据色**，明确豁免“界面语义令牌”检查，但必须成对维护浅/暗两套可读值并严禁与 UI 报错/操作主色混意。
- **本地脚本升级**：将 `deeptutor-home/tools/design_lint.py` 与 `dt-design-check.py` 改为读取 `dt-src/DESIGN.md` + `app/design-tokens.css`，支持遍历全部主题及 `study` 侧栏、`glacier` 合成色对比度校验。

### Rule 2 · 主题契约与「Web + 桌面原生壳」跨端同色规范
- **DOM 双契约**：`ThemeScript.tsx` 与 `lib/theme.ts` 在切换主题时，必须同步维护：
  - 既有 class（`.dark`、`.theme-snow`、`.theme-glacier`、`.theme-study`，以及空 class 的 `light`）以保持与存量样式和 E2E 断言兼容；
  - 新增语义属性 `data-theme="<resolved-id>"` 与 `data-theme-mode="light" | "dark"`，供 `thinking-orbs/theme.ts`、可视化组件及调试工具可靠读取基板明暗，杜绝“系统深色下浅色主题误判”。
- **桌面原生壳联动硬规则**：`deeptutor-home/data/user/settings/interface.json` 是 Web 设置与桌面启动器的共享契约。**任何新增、改名主题 ID 或修改主题背景色的变更，必须在同一轮内同步修改**：
  - `deeptutor-home/desktop/splash-server.py`（`_theme()` 映射）
  - `deeptutor-home/desktop/native/attached.mjs`（窗口 `backgroundColor` 与 `bootVeil` 色值）
  - `deeptutor-home/desktop/native/close-panel.mjs` 与 `close-panel.css`（关闭面板背景与主色/危险色映射）
  - 后端 `deeptutor/api/routers/settings.py`（`ThemePreference` 与 `/api/settings/themes`）+ 重新生成 `npm run contracts:generate`。

### Rule 3 · 表面分级、动效预算与可访问性四态降级
- **Surface A / B / C 边界**：
  - **Surface A（阅读器、回答正文、公式、代码、引用标注）**：**零装饰动效、零 `backdrop-filter`、零悬停位移**；流式输出容器必须保留 `data-chat-scroll-root="true"`（`overflow-anchor: none` + `scroll-behavior: auto`）；引用落页高亮 `.dt-reader-flash` 必须静止可读（仅允许悬停联动时轻加边框提示）。
  - **Surface B（控件、菜单、弹窗、工具栏）**：动画只允许用于「解释状态变化」，时长严格收口至 `--dt-duration-short/medium/long`（`120/200/320ms`）；优先使用 `@starting-style`、`interpolate-size`、`scrollbar-gutter: stable` 等 0 KB JS 原生 CSS 能力；**所有交互点击靶必须保持空间稳定（严禁磁吸偏移、严禁把发送/停止按钮在悬停时移位）**。
  - **Surface C（开屏、空状态、全局主题揭示）**：每屏最多 1 处主氛围；严禁引入 Lottie/GSAP/Three.js 等重型动效运行时；每轮改动必须检查 `npm run perf:check` 路由体积预算。
- **材质与渲染预算**：同屏活跃 `backdrop-filter` 层数 `<= 2`（仅允许在 `glacier` 材质面或顶层模态遮罩使用，禁止随意在普通主题加 `backdrop-blur` 堆叠）；动效只允许操纵 `transform` / `opacity` / `clip-path`。
- **四态强制降级**：所有新 UI 特征与效果必须同时验证：
  1. `prefers-reduced-motion: reduce`（归零位移、缩放、循环呼吸，状态切换仍瞬时可见）；
  2. `prefers-reduced-transparency: reduce`（毛玻璃回退实色 `--surface-solid`）；
  3. `forced-colors: active`（回退 `Canvas` / `CanvasText` / `Highlight` 系统高对比色，边框显性）；
  4. `pointer: coarse`（触控下关闭精细悬停效果，保持至少 44×44px 触达热区）。

### Rule 4 · 异构表面规范（`iframe` / PDF `<canvas>` / Inline SVG）
- **沙箱 `iframe`（`sandbox="allow-scripts"`）**：严禁假定宿主可直接操作 `iframe.contentDocument`；统一通过 `iframe-html.ts` 初始注入 + `BRIDGE_SCRIPT` `postMessage` 双向通信更新主题与高度，**主题切换绝不允许重新赋值 `srcdoc` 破坏交互状态**。
- **PDF `<canvas>` 与标注叠加层解耦**：纸张/护眼滤镜只允许作用在渲染位图的 `<canvas>` 上，不得作用于包含 `.textLayer` 与 `AnnotationLayer` 的外层页盒；在夜间墨色纸面上，高亮叠层必须切换到暗底可读混合模式（如 `screen`），不得沿用 `multiply` 导致文字变黑遮挡。
- **Inline SVG 图表（`svg-theme.css`）**：所有模型生成的内联图继续走语义类（`.t/.th/.ts/.box/.arr/.c-*`），由宿主根据 `data-theme-mode="dark"` 与 `.dark` 自动反转 9 阶色板；禁止在生成提示词中硬编码死白背景。

### Rule 5 · 多语种 i18n 严格门禁与方向/CJK 安全
- **文案格式与全语种同步**：UI 内禁止硬编码可读文案，全部使用 `t("English source string")` 英文整句 Key；由于 `web/scripts/i18n_audit.mjs` 对 **`en`、`zh`、`de`、`ja`、`pl`、`pt`、`tr`、`vi` 共 8 个语言包执行 100% 缺键即失败的严校验**（且 `i18n_parity.mjs` 要求 `en` 与 `zh` 键完全对称），新增或修改任何 `t(...)` 必须一次同步所有必需语言包，不能只补 `en/zh`。
- **逻辑 CSS 与字体栈**：新增或重写的布局 CSS 优先采用逻辑属性（`margin-inline-*`、`padding-inline-*`、`border-inline-start`、`text-align: start`），不破坏 `dir="auto"`；若扩展语言专属排版，明确按 `:lang(zh-TW)` / `:lang(ja)` / `:lang(ko)` 补充字族回退，与简体默认栈隔离。

### Rule 6 · 验收闭环、存量隔离与桌面打包发布律令
1. **三段式验收才算完成**（升级 `05-开发与验收方法.md` §6）：
   - **Stage 1（源码静态门禁）**：`npm run design:check` + `npm run contracts:check` + `npm run architecture:check` + `npm run i18n:check` + 受影响的 `test:node` / `vitest` + `npm run build` + `npm run perf:check`。（注：在 `dt-src/web` 既有缺失依赖引起的全仓 `typecheck` 存量报错未清前，须在验收报告中**明确区分“本次改动文件 0 TS 错误”与“既有全仓基线错误”**，不得笼统报全绿或通过删断言绕过。）
   - **Stage 2（桌面端打包部署）**：在 `deeptutor-home/` 执行 `python tools/dt-web-deploy.py build` → `python tools/dt-web-deploy.py deploy --restart`（确认 `patches/` 内 5 个前端补丁重打完毕）→ `python tools/dt-baseline.py --check` → `python tools/dt-smoke.py`。
   - **Stage 3（真实窗口与多矩阵证据）**：通过真实 Edge/CDP 窗口检验 `390×844` 与 `1440×900`（或 `1000`）、中文与英文、浅/深/`glacier`/`study` 代表性主题、普通与 `prefers-reduced-motion` 下无横向溢出、对比度 `>= 4.5:1`、且记录真实读数/截图路径。
2. **禁止污染脏工作树**：鉴于 `dt-src/` 工作树存在并行线的既有未提交改动，所有交付报告必须只列出本轮明确修改的文件清单及 `git diff -- <files>` 边界。

---

## 5. 推荐落地路线与待拍板的 6 个关键问题

### 5.1 推荐三阶段路线（供后续排期）

1. **Phase A · 规则与工具底座对齐（先统一尺子）**
   - 明确以 `dt-src/DESIGN.md` (v2.0) 为唯一源，更新 `deeptutor-home/tools/design_lint.py` 与 `dt-design-check.py` 指向它；
   - 更新 `dt-src/.agents/skills/deeptutor-ui/SKILL.md` 与 `DeepTutor-审查包/05-开发与验收方法.md` §6，引用本规范的 6 条 Rule，划掉交接包 `01-开发清单.md` 中的 `P3-10` / `P3-12` 并把 `P3-2` / `P3-6` 标为复用收口。
   - **立即验证既有的 3 项未部署 Web 改动**：用 `dt-web-deploy.py` 把交接包 `20261115` 里的进度线、章节已读勾选、主题圆形揭示部署到桌面端并完成真机截图验收。
2. **Phase B · 主题核心修复与学习高痛点（性价比最高）**
   - 补齐 `data-theme` / `data-theme-mode` + 修 `thinking-orbs/theme.ts` 误判 + 透传 `ThemePreviewCard` 点击 `origin`；
   - 将已起草的「书斋 v2」暖纸参数写入 `dt-src/DESIGN.md`（若拍板通过），并同步升级 `deeptutor-home/desktop/` 原生壳全链路配色；
   - 落地 **HTML Widget (`srcdoc`) 暗色实时桥接** 与 **PDF 纸墨模式（`auto/sepia/night` 画布隔离滤镜）**。
3. **Phase C · 零 JS 质感与沉浸阅读升级**
   - 全局推广 `scrollbar-gutter: stable`、`overscroll-behavior: contain`、暗色防光晕细节、阅读器 `F` 专注模式、引用双向悬停共振、`@starting-style` / `interpolate-size` 渐进增强，以及 `System` 浅/深配对与对话区排版（Serif/Sans）开关。

### 5.2 需要你或审查 Agent 拍板的 6 个决策点

| # | 待决策问题 | 选项建议 |
| :--- | :--- | :--- |
| **Q1** | **`DeepTutor-审查包/DESIGN.md`（v1.0 青柠）的处理方式** | **建议**：正式归档为历史基线，修改 `design_lint.py` 和 `dt-design-check.py` 改以 `dt-src/DESIGN.md`（v2.0 五主题）为唯一源，结束双 `DESIGN.md` 分裂。 |
| **Q2** | **是否保留现有 5 主题 ID，只微调 `study` v2，还是需要再新增第 2 个暗色主题？** | **建议**：保留 `snow/light/dark/glacier/study` 5 个 ID 不改名、不合并；先写入「书斋 v2」；若确需护眼冷夜/夜雾暗色，仅增量增加 **1 个**新暗色 ID（如 `night-mist`），绝不强改现有暖炭黑 `dark` 的主色。 |
| **Q3** | **「书斋 v2」的引用高亮色是否允许主题化？** | 在 `变更记录.md` 第 36 轮提到书斋配麦穗色 `#E9D4A8`，但 `05 §6` 与 `design_lint.py` 铁律要求全站引用高亮锁死 `#FFDD00 @ 50%`。**需明确**：是继续全主题锁死亮黄 `#FFDD00` 以保语义跨主题绝对一致，还是在 `design_lint.py` 放行 `study` 麦穗色？ |
| **Q4** | **新增全局「阅读排版（Serif / Sans）」开关的覆盖范围** | **建议**：仅控制聊天回答与非阅读器学习正文（`.dt-learning-prose`）+ 设置页预览；`study` 主题默认倾向衬线、沉浸阅读器内工具栏的 `serif` 开关继续独立优先，互不粗暴覆盖。 |
| **Q5** | **Notebook 色板归并方式** | **建议**：把 `NotebookConsole` 的 7 色 `SWATCHES` 合并到 `globals.css` 既有的 9 色 `--folder-*`（自带浅/暗两套），不再新增 `--nb-*`；界面读取历史 hex 值时做向后兼容映射。 |
| **Q6** | **交接包清单裁剪** | 确认从 `DeepTutor-UI改造-开发清单.md` 正式移除 **P3-10（磁吸按钮）** 与 **P3-12（播放器新拟态）**，将 **P3-4** 明确限定为零依赖内联 SVG（禁止 Lottie）。 |

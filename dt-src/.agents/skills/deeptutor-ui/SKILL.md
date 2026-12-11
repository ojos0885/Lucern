---
name: deeptutor-ui
description: Lucern v3.0 interface contracts for chat, reading, whiteboard, courses, mathematics, desktop, settings, and keyboard or touch interaction.
version: 3.0
---

# Lucern UI (v3.0)

Use the warm day and night tokens in `dt-src/DESIGN.md`, the shared controls in `web/shared/ui`, and the canonical v3.0 guidance in `.agents/rules/ui-design-guidance.md`.

1. **AI-Native 流式与引文契约**：`data-chat-scroll-root="true"` + `overflow-anchor: none` 零 CLS；严禁逐词动画与 token 到达重建 `key`；暂停自动跟随显示非侵入式“回到底部”胶囊；阶段来自真实服务端事件、未知总量禁假百分比、计时器禁入 `aria-live`；五态（空/加载/失败/部分/成功）严分离，后端失败绝不伪装空态。引文证据高亮独占 `#FFDD00`（`--dt-color-citation-mark-wash` / `.dt-reader-flash`，0 阴影/0 动效）。
2. **学术长文 / CJK+Latin 混排 / 四级数学公式契约**：禁用 `<12px` 文字与 `text-muted-foreground/{0..75}`；保 `text-autospace` 与 `:lang(zh-TW|ja|ko)` 隔离；四级公式（`katex@0.16.27` + `remark-math` + `rehype-katex` + `mathjax-full` + `mathlive` + 本地 `/katex/`）同步首帧 KaTeX 零闪源码、长公式 `.katex-display` 局部横向滚动 + `tabIndex=0` + `:focus-visible`、复制控件换行不遮挡且触屏常显。白板公式解剖卡（`FormulaAnatomyCard`）、7 大声明式微图、Zen 练习舞台及 A4 Cheatsheet 必须统一走 `InlineMathText` / `MarkdownRenderer`（0 `.katex-error`，可见非代码正文 0 泄露 `\frac`/`\int`/`\sum`/`$$`）；口播字段 `spoken_narration_zh` 严格 0 raw LaTeX；纯 SVG（含 `SubjectCoverSvg` 与 Kit SVG）内部严格 0 裸 `$`，使用 `<tspan dy>` 与斜体衬线排版上下标。
3. **16 组语义色板（96/96 WCAG AA）与 v3.0 视觉工艺契约**：
   - 使用 `DESIGN.md` 定义的 10 科（`--dt-subj-*` / `-wash`）、5 掌握态（`--dt-state-*` / `-wash`）与跨科桥（`--dt-bridge-ochre` / `-wash`），全部 96 组对比度由 `design-tokens.mjs` 硬检 `>= 4.5:1`。禁止 `bg-[var(--*)]/20`、禁止 Tailwind 原始色板、禁止 `dark:` 前缀。
   - 统一 4 档动效 Token：`micro 80ms` / `short 120ms` / `medium 200ms` / `long 280ms`；主缓动 `--dt-ease-standard`，里程碑专用 `--dt-ease-spring`。**绝对禁止 GSAP**；严禁 `transition-all` 与 `.css` 中散落字面量 `...ms`。
   - `feTurbulence` 仅限默认 `light` 主画布 `<= 0.035` 极轻暖纸纹，**严格禁止**用于任何 SVG 插画、课程封面（`SubjectCoverSvg`）或 Kit 图解。
   - 交互控件全面采用暖纸陶瓷 **`.lk-slider`** 与 **`.lk-seg`**（`role="radiogroup"`），淘汰原生 `<select>` 与默认蓝滑块。
4. **Kit v2 双层图解与 500+ 页大 PDF 显存协同契约**：
   - **Kit v2 双层与自适应高度**：图解遵循「静态优先 + 折叠实验室」与 4 层深度（L0 微点阵 → L1 洗色 → L2 主线/箭头 → L3 不变量光环）；沙箱 `iframe srcdoc` 改用本地 `/katex/`、`postMessage('dt:visualize-height')` 自适应高度（宿主上限 720px，废弃固定 `max-height: 250px` 截断）、`postMessage('dt:theme-change')` 原地换肤，零死控件；模型生成 SVG 强制 `DOMPurify` SVG Profile + `svg-theme.css`。
   - **大 PDF 显存协同**：PDF 滤镜仅挂 `[data-reader-page-box] > canvas`（禁污染 `.textLayer`/`AnnotationLayer`），暗黑自适应限定 `[data-reader-theme="auto"]`，暗黑/夜间 `AnnotationLayer` 切 `mix-blend-screen`；非活跃页零 `<canvas>`、受 `PdfCanvasVramManager`（Desktop 128MB / WebKit 96MB / LowMem 64MB）准入、滚轮缩放采用“60fps CSS transform 预览 → 停手 140ms 精绘”两阶段。
5. **Electron 无边框桌面壳一致性契约**：`apps/desktop/src/{theme-palettes.mjs,close-panel.css,shell.css}` 纳入 `design-tokens.mjs` 硬校验；清 `close-panel.css` `--blue`/`--peach` 旧名与无门控 `.action:hover`；修 `shell.css` 暗色线条与降敏；顶栏 `drag`/`no-drag` 与 Windows `titleBarOverlay` `144px` 右侧安全避让全路由一致。
6. **统一书本引擎 IA 与中英双语韧性契约**：Settings 3+1 IA（清 `Save draft`）；**统一书本引擎（「一次上传、全站通吃」）**替代旧版“Reading 书架 vs KB 隔离”规则，同一上传资料跨阅读/对话/知识库/课程全局共享 `parse_cache` 与诚实就绪态；面向用户 UI 严格零 `L0/L1/L2/FSRS/BKT/KST` 内部算法黑话；中英双字典与弹性按钮宽度。
7. **四态环境与指针拖拽中断恢复契约**：`prefers-reduced-motion` / `prefers-reduced-transparency`（`backdrop-blur` 回退实色 `--surface-solid` + 1px 边框，同屏 `<= 2` 层）/ `forced-colors: active` / `pointer: coarse` & `hover: none`（44px 触控靶）+ 分栏/托盘/PDF 框选/Notes 拖拽 `touch-action` 与 `pointercancel`/`lostpointercapture`/`blur` 清理。

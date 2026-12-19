---
version: '2.0'
name: Lucern
description: Document-first learning workspace. Theme-aware actions, readable learning content, and distinct citation
  highlights.
colors:
  primary: '#a84b18'
  on-primary: '#ffffff'
  background: '#f7f5f0'
  surface: '#ffffff'
  ink: '#1e1b18'
  ink-2: '#4c463f'
  ink-3: '#6e665d'
  line: '#e3ddd1'
  danger: '#b83227'
  warning: '#9a5700'
  success: '#1e6f43'
  citation-mark: '#FFDD00'
  citation-mark-wash: rgba(255, 221, 0, 0.5)
  reader-sepia-paper: '#f4ecd8'
  reader-sepia-ink: '#473c2c'
  reader-night-paper: '#16181d'
  reader-night-ink: '#e8e5df'
typography:
  display:
    fontFamily: Geist
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
  title-1:
    fontFamily: Geist
    fontSize: 24px
    fontWeight: 600
    lineHeight: 32px
  title-2:
    fontFamily: Lora
    fontSize: 22px
    fontWeight: 600
    lineHeight: 30px
  title-3:
    fontFamily: Geist
    fontSize: 14px
    fontWeight: 600
    lineHeight: 22px
  body:
    fontFamily: Geist
    fontSize: 14px
    fontWeight: 400
    lineHeight: 22px
  body-sm:
    fontFamily: Geist
    fontSize: 13px
    fontWeight: 400
    lineHeight: 20px
  caption:
    fontFamily: Geist
    fontSize: 12.5px
    fontWeight: 400
    lineHeight: 18px
  micro:
    fontFamily: Geist
    fontSize: 12.5px
    fontWeight: 500
    lineHeight: 18px
  code:
    fontFamily: ui-monospace
    fontSize: 12.5px
    fontWeight: 400
    lineHeight: 18px
  reading:
    fontFamily: Geist
    fontSize: 17px
    fontWeight: 400
    lineHeight: '1.75'
  reading-serif:
    fontFamily: Lora
    fontSize: 18px
    fontWeight: 400
    lineHeight: '1.75'
  lesson-section:
    fontFamily: Geist
    fontSize: 20px
    fontWeight: 600
    lineHeight: 28px
  reading-h1:
    fontFamily: Geist
    fontSize: 1.28em
    fontWeight: 600
    lineHeight: '1.32'
  reading-h2:
    fontFamily: Geist
    fontSize: 1.24em
    fontWeight: 600
    lineHeight: '1.38'
  reading-h3:
    fontFamily: Geist
    fontSize: 1.08em
    fontWeight: 600
    lineHeight: '1.45'
readingLayout:
  measure: 68ch
  paragraph-gap: 1.1em
  section-gap: 1.9em
  heading-gap: 0.5em
  list-indent: 1.4em
  list-gap: 0.4em
rounded:
  xs: 3px
  sm: 6px
  md: 8px
  lg: 8px
  xl: 12px
  2xl: 12px
  full: 9999px
spacing:
  2xs: 2px
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  2xl: 32px
  3xl: 48px
components:
  app-background:
    backgroundColor: '{colors.background}'
    textColor: '{colors.ink}'
  button-primary:
    backgroundColor: '{colors.primary}'
    textColor: '{colors.on-primary}'
    rounded: '{rounded.md}'
    padding: 12px
  button-secondary:
    backgroundColor: '{colors.surface}'
    textColor: '{colors.ink}'
    rounded: '{rounded.md}'
    padding: 12px
  surface-card:
    backgroundColor: '{colors.surface}'
    textColor: '{colors.ink}'
    rounded: '{rounded.xl}'
    padding: 16px
  field-input:
    backgroundColor: '{colors.surface}'
    textColor: '{colors.ink}'
    rounded: '{rounded.md}'
    padding: 8px
  secondary-text:
    backgroundColor: '{colors.background}'
    textColor: '{colors.ink-2}'
  caption-text:
    backgroundColor: '{colors.background}'
    textColor: '{colors.ink-3}'
  divider-line:
    backgroundColor: '{colors.line}'
    textColor: '{colors.ink-2}'
  alert-danger:
    backgroundColor: '{colors.surface}'
    textColor: '{colors.danger}'
    rounded: '{rounded.sm}'
    padding: 12px
  alert-warning:
    backgroundColor: '{colors.surface}'
    textColor: '{colors.warning}'
    rounded: '{rounded.sm}'
    padding: 12px
  alert-success:
    backgroundColor: '{colors.surface}'
    textColor: '{colors.success}'
    rounded: '{rounded.sm}'
    padding: 12px
  reader-citation-mark:
    backgroundColor: '{colors.citation-mark-wash}'
    textColor: '{colors.ink}'
    rounded: '{rounded.xs}'
themes:
  light:
    --background: '#f7f5f0'
    --foreground: '#1e1b18'
    --card: '#ffffff'
    --card-foreground: '#1e1b18'
    --popover: '#ffffff'
    --popover-foreground: '#1e1b18'
    --primary: '#a84b18'
    --primary-foreground: '#ffffff'
    --secondary: '#f1ede4'
    --secondary-foreground: '#1e1b18'
    --muted: '#ece7dc'
    --muted-foreground: '#6e665d'
    --accent: '#f3e7dc'
    --accent-foreground: '#7c3410'
    --destructive: '#b83227'
    --destructive-foreground: '#ffffff'
    --border: '#e3ddd1'
    --input: '#d5cdc0'
    --ring: '#a84b18'
    --overlay: rgba(30, 27, 24, 0.40)
    --success: '#1e6f43'
    --success-dot: '#2ea866'
    --success-foreground: '#14532d'
    --success-surface: '#eaf6ef'
    --warning: '#9a5700'
    --warning-foreground: '#6b3b00'
    --warning-surface: '#fdf5e1'
    --info: '#1e4e79'
    --info-foreground: '#143554'
    --info-surface: '#ebf2f8'
    --surface-raised: '#ffffff'
    --shadow-raised: 0 14px 36px rgba(69, 49, 31, 0.10), 0 2px 8px rgba(30, 27, 24, 0.05)
    --foreground-secondary: '#4c463f'
    --surface-solid: '#ffffff'
    --danger-text: '#b83227'
    --paper-sidebar: '#efece4'
    --paper-sidebar-ink: '#1e1b18'
    --paper-tonal: '#eae5da'
    --dt-subj-j-math: '#1e4e79'
    --dt-subj-j-math-wash: '#eaf1f7'
    --dt-subj-h-math: '#244b7a'
    --dt-subj-h-math-wash: '#ebf0f8'
    --dt-subj-u-calc: '#1d4f6e'
    --dt-subj-u-calc-wash: '#e8f2f7'
    --dt-subj-u-linalg: '#4c3d75'
    --dt-subj-u-linalg-wash: '#f0edf7'
    --dt-subj-u-prob: '#2d5a52'
    --dt-subj-u-prob-wash: '#e9f3f1'
    --dt-subj-j-phys: '#8a4b16'
    --dt-subj-j-phys-wash: '#f7efe6'
    --dt-subj-h-phys: '#a84b18'
    --dt-subj-h-phys-wash: '#f3e7dc'
    --dt-subj-j-chem: '#1e6258'
    --dt-subj-j-chem-wash: '#e8f4f2'
    --dt-subj-h-chem: '#7d3b4c'
    --dt-subj-h-chem-wash: '#f6ebee'
    --dt-subj-h-bio: '#27623e'
    --dt-subj-h-bio-wash: '#eaf5ee'
    --dt-state-unseen: '#6e665d'
    --dt-state-unseen-wash: '#ece7dc'
    --dt-state-familiar: '#1e4e79'
    --dt-state-familiar-wash: '#ebf2f8'
    --dt-state-practicing: '#9a5700'
    --dt-state-practicing-wash: '#fdf5e1'
    --dt-state-verified: '#1e6f43'
    --dt-state-verified-wash: '#eaf6ef'
    --dt-state-decaying: '#b83227'
    --dt-state-decaying-wash: '#fbedeb'
    --dt-bridge-ochre: '#8f5b0a'
    --dt-bridge-ochre-wash: '#fbf3e0'
  dark:
    --background: '#181614'
    --foreground: '#ede9e2'
    --card: '#211e1b'
    --card-foreground: '#ede9e2'
    --popover: '#211e1b'
    --popover-foreground: '#ede9e2'
    --primary: '#e0834f'
    --primary-foreground: '#181614'
    --secondary: '#2b2723'
    --secondary-foreground: '#ede9e2'
    --muted: '#2b2723'
    --muted-foreground: '#a39b90'
    --accent: '#342419'
    --accent-foreground: '#f3b088'
    --destructive: '#d9534f'
    --destructive-foreground: '#181614'
    --border: '#342f2a'
    --input: '#3d3731'
    --ring: '#e0834f'
    --overlay: rgba(12, 10, 8, 0.62)
    --success: '#5ed08c'
    --success-dot: '#5ed08c'
    --success-foreground: '#bbf7d0'
    --success-surface: '#163223'
    --warning: '#f0b74a'
    --warning-foreground: '#fde68a'
    --warning-surface: '#382a14'
    --info: '#7ba7e0'
    --info-foreground: '#cce0f7'
    --info-surface: '#18263b'
    --surface-raised: '#282420'
    --shadow-raised: 0 16px 44px rgba(0, 0, 0, 0.36)
    --foreground-secondary: '#c8c1b7'
    --surface-solid: '#211e1b'
    --danger-text: '#f0736e'
    --paper-sidebar: '#141210'
    --paper-sidebar-ink: '#ede9e2'
    --dt-subj-j-math: '#7eb2e6'
    --dt-subj-j-math-wash: '#182636'
    --dt-subj-h-math: '#85b6eb'
    --dt-subj-h-math-wash: '#192538'
    --dt-subj-u-calc: '#7ab8dc'
    --dt-subj-u-calc-wash: '#162733'
    --dt-subj-u-linalg: '#b4a3e6'
    --dt-subj-u-linalg-wash: '#251f36'
    --dt-subj-u-prob: '#7bc4b6'
    --dt-subj-u-prob-wash: '#172b28'
    --dt-subj-j-phys: '#e09c60'
    --dt-subj-j-phys-wash: '#332214'
    --dt-subj-h-phys: '#e58d5a'
    --dt-subj-h-phys-wash: '#342218'
    --dt-subj-j-chem: '#6ec7b8'
    --dt-subj-j-chem-wash: '#162d29'
    --dt-subj-h-chem: '#e091a5'
    --dt-subj-h-chem-wash: '#321c22'
    --dt-subj-h-bio: '#73c994'
    --dt-subj-h-bio-wash: '#172d20'
    --dt-state-unseen: '#a39b90'
    --dt-state-unseen-wash: '#2b2723'
    --dt-state-familiar: '#7ba7e0'
    --dt-state-familiar-wash: '#18263b'
    --dt-state-practicing: '#f0b74a'
    --dt-state-practicing-wash: '#382a14'
    --dt-state-verified: '#5ed08c'
    --dt-state-verified-wash: '#163223'
    --dt-state-decaying: '#f0736e'
    --dt-state-decaying-wash: '#361c1b'
    --dt-bridge-ochre: '#e6b450'
    --dt-bridge-ochre-wash: '#332612'
colorAliases:
  primary: --primary
  on-primary: --primary-foreground
  background: --background
  surface: --surface-solid
  ink: --foreground
  ink-2: --foreground-secondary
  ink-3: --muted-foreground
  line: --border
  danger: --danger-text
  warning: --warning
  success: --success
motion:
  micro: 80ms
  short: 120ms
  medium: 200ms
  long: 280ms
  ease:
  - 0.22
  - 1
  - 0.36
  - 1
---

## Overview

澄灯是面向研读的学习工作台。资料、问题和解释构成主线，工具和执行记录按需展开。
本文件由既有审查包规范迁入，是双主题、语义颜色、排版、间距和动效的唯一机器可读来源。
front matter 的 themes/colorAliases/motion 是 DeepTutor 扩展字段，不直接交给通用 DESIGN.md CLI。
运行 `npm run design:generate` 生成 CSS 和 JS 动效；`npm run design:check` 检查生成漂移、引用和主题文字对比度。

## Colors

日间使用暖纸（light），夜间使用暖深色（dark）。选择跟随系统时，界面随设备切换。日间的赤陶色和夜间的浅赤陶色用于主操作，黄色高亮用于引文证据。
10 科低饱和出版语义色（`--dt-subj-*` / `-wash`）、5 掌握态色环（`--dt-state-*` / `-wash`）与 177 跨科桥金赭（`--dt-bridge-ochre` / `-wash`）共同组成 16 组语义 Ink/Wash 对，在 Light/Dark × `background`/`card`/`wash` 全部 96 组组合下均通过 WCAG AA `>= 4.5:1` 校验。
正文和辅助文字与背景的对比度至少为 4.5:1。键盘焦点使用 `--ring`，控件保留可读标签。

## Typography

沿用 Geist/Lora 与现有中文回退字体。界面正文14px/22px；辅助说明12px/18px；
学习内容17px/1.75，题型课选用衬线时以18px/1.75起排。阅读器已有字号、行宽和字体偏好，优先保留用户选择。
紧凑工具与长文使用不同语义字号；重要错误和阶段不能使用 micro 档。

长文统一使用 readingLayout 的行宽与纵向节奏；普通 Markdown 与数学富文本使用相同规则。
正文左对齐，默认最多72ch。标题相对正文字号缩放，开头标题不留额外空行；不把小标题统一大写。
段落按语义分隔，重点仅用于短语。引用保留原文/推导/补充标签，不把每段包成卡片。
表格正文使用主文字色，宽表格和长公式在局部滚动区内阅读，支持键盘聚焦；公式复制控件与公式分行。
阅读器的用户字号、字体、行宽和纸张颜色优先；紧凑测验与执行记录不强制放大到长文档位。
readingLayout 是本项目的排版扩展字段，由 design-tokens.mjs 生成 --dt-reading-* 变量。

## Layout

桌面复用可调分栏；阅读/讨论/专注预设改变可见面板，不覆盖用户保存的拖动宽度。
手机保持正文可见，讨论用抽屉。390、720、820、1440宽度检查溢出；200%缩放另做浏览器验证。
触控控件44px；键盘可调分隔条。用户向上阅读后停止自动跟随，引用返回保持上下文。
动效 micro/short/medium/long 分别 80/120/200/280ms（高频快捷键 0ms）。CSS 读取生成变量；JS 读取生成的 DESIGN_MOTION。
系统减少动态效果时省略位移、弹簧和循环，状态变化保持可见。沿用 Framer Motion LazyMotion。

## Elevation & Depth

画布、内容表面、浮层三层；仅浮层采用 raised shadow。重要性依靠排版、位置和语义颜色。
引用高亮保持原始50%亮黄覆盖，不加入阴影或进出场动效。
默认暖纸（`light`）主画布可叠加极轻量纯 CSS `feTurbulence` SVG 纸纹（透明度 `<= 0.035`，无外部图像资产），并在 `forced-colors: active` 与打印介质下自动关闭；**严禁将 `feTurbulence` 用于 SVG 插画、课程封面（`SubjectCoverSvg`）或交互图解的伪手绘涂鸦**，插画与封面一律保持纯净哑光暖纸与精密几何矢量。`.dark` 长文启用抗锯齿减弱白字光学光晕。
滚动容器统一 `overscroll-behavior: contain`（桌面指针环境配合 `scrollbar-gutter: stable`），菜单与浮层渐进增强 `@starting-style` / `transition-behavior: allow-discrete` / `interpolate-size: allow-keywords`，并严守减少动态、减少透明、强制高对比与粗指针（44px）四态降级。

## Shapes

克制学术出版风圆角收敛：外层容器统一 `12px`（`xl`/`2xl`），按钮与表单等交互控件统一 `8px`（`md`/`lg`，对齐 Tailwind `rounded-lg`），徽章胶囊使用 `full`；内层半径不大于外层，全站最多保留 1 层可见描边容器。

## Components

通知最多显示三条，其余可翻阅；失败常驻，同一任务重复错误合并但保留恢复操作。
错误放在失败对象附近：说明影响、保留的数据和可执行的下一步。只有已确认保留时才能声称“已保留”。
阶段来自实际服务端事件；未知总量不显示假百分比；计时器不进入持续朗读区域。
命令面板保留组合框语义、上下键、Enter、Esc、焦点限制和返回。最上层浮层独占关闭手势。
空、加载、失败、部分完成、完成分别设计；后端失败不能显示成空数据。

## Do's and Don'ts

- 先改本文件再生成；不直接修改生成的 CSS/TS。
- 在既有组件上修复，不建立重复通知、分栏或滚动状态系统。
- 文案写入中英双语字典；中文和英文都做真实布局验证。
- 检查普通和减少动态效果；代码检查不替代浏览器截图与真实键盘操作。
- `npm run check:fast`、构建与路由预算检查后，再运行针对本次改动的 Playwright 流程。
- 既有问题和新回归分开报告，不通过删除断言、放宽预算或将错误当空态使检查通过。

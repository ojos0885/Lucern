---
version: "1.0"
name: DeepTutor
description: "Agent-native learning companion. A quiet, document-first interface: near-black warm ink on a paper-white canvas, thin hairline geometry, and exactly one loud colour at a time. Interaction emphasis is acid lime; the only yellow on the reading surface is the citation mark."
colors:
  primary: "#D9F24A"
  on-primary: "#12140A"
  background: "#FFFFFF"
  surface: "#FFFFFF"
  ink: "#0D0D0D"
  ink-2: "#52525B"
  ink-3: "#6E6E6E"
  line: "#E5E5E5"
  danger: "#D92D20"
  warning: "#A15C00"
  success: "#16794B"
  citation-mark: "#FFDD00"
  citation-mark-wash: "rgba(255, 221, 0, 0.5)"
typography:
  display:
    fontFamily: Geist
    fontSize: 30px
    fontWeight: 600
    lineHeight: 38px
  title-1:
    fontFamily: Geist
    fontSize: 27px
    fontWeight: 600
    lineHeight: 34px
  title-2:
    fontFamily: Lora
    fontSize: 18px
    fontWeight: 600
    lineHeight: 26px
  title-3:
    fontFamily: Geist
    fontSize: 15px
    fontWeight: 600
    lineHeight: 22px
  body:
    fontFamily: Geist
    fontSize: 13px
    fontWeight: 400
    lineHeight: 20px
  body-sm:
    fontFamily: Geist
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
  caption:
    fontFamily: Geist
    fontSize: 11px
    fontWeight: 400
    lineHeight: 16px
  micro:
    fontFamily: Geist
    fontSize: 10px
    fontWeight: 500
    lineHeight: 14px
  code:
    fontFamily: ui-monospace
    fontSize: 12px
    fontWeight: 400
    lineHeight: 18px
rounded:
  xs: 3px
  sm: 6px
  md: 8px
  lg: 10px
  xl: 12px
  2xl: 16px
  full: 9999px
spacing:
  "2xs": 2px
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 24px
  "2xl": 32px
  "3xl": 48px
components:
  app-background:
    backgroundColor: "{colors.background}"
    textColor: "{colors.ink}"
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.md}"
    padding: 12px
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    padding: 12px
  surface-card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.xl}"
    padding: 16px
  field-input:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: 8px
  secondary-text:
    backgroundColor: "{colors.background}"
    textColor: "{colors.ink-2}"
  caption-text:
    backgroundColor: "{colors.background}"
    textColor: "{colors.ink-3}"
  divider-line:
    backgroundColor: "{colors.line}"
    textColor: "{colors.ink-2}"
  alert-danger:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.danger}"
    rounded: "{rounded.sm}"
    padding: 12px
  alert-warning:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.warning}"
    rounded: "{rounded.sm}"
    padding: 12px
  alert-success:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.success}"
    rounded: "{rounded.sm}"
    padding: 12px
  reader-citation-mark:
    backgroundColor: "{colors.citation-mark-wash}"
    textColor: "{colors.ink}"
    rounded: "{rounded.xs}"
---

> **[已归档 / Archived · 2026-11-16]**：本 v1.0 规范已停止维护。唯一生效的视觉令牌源已收口至 `dt-src/DESIGN.md`（v2.0 五主题：`light` / `dark` / `snow` / `glacier` / `study`），本地 `design_lint.py` 与 `dt-design-check.py` 均已切换以 `dt-src/DESIGN.md` 为唯一数据源。

## Overview

DeepTutor 是「文档优先」的学习工作台：一页纸（PDF / 教材页）是主角，界面只提供边缘的导航与工具。因此视觉身份建立在三件事上——**低噪音的画布**（近黑或纸白，不用渐变与大面积色块）、**极细的几何**（1px 分隔线、3–16px 的圆角，没有厚重的投影）、**一次只响一个颜色**（交互强调是酸性青柠；阅读面上唯一的黄色只属于引用高亮）。

这套设计系统的目标是**可被机器执行**：颜色、字号、间距、圆角、动效时长全部是命名令牌，组件只允许引用令牌。任何在组件里写 `#hex` / `rgba()` / `180ms` 的地方，都被视为对 DESIGN.md 的偏离（存量代码的迁移清单见 `design_lint.py` 的反向扫描输出）。

两个不可混淆的语义：

- `colors.primary`（酸性青柠 `#D9F24A`）是**操作强调**：按钮、选中态、进度、新交互的注意力锚点。
- `colors.citation-mark`（亮黄 `#FFDD00`，以 `citation-mark-wash` 的 50% 叠加形式出现）是**出处标记**：只用于「这句话来自第几页」的高亮，不参与任何操作语义。

## Colors

单一调色板，按语义角色命名。下表是浅色主题（`:root` / `.theme-snow`）；深色主题在 `.dark` / `.theme-glass` 上覆盖同样的角色（见「深色主题」小节），**角色名不变**。

| 令牌 | 值 | 语义 | 使用位置 |
| --- | --- | --- | --- |
| `primary` | `#D9F24A` | 酸性青柠强调（操作） | 主按钮填充、选中态、进度完成、新增交互的注意力锚点 |
| `on-primary` | `#12140A` | 青柠上的文字 | 与 `primary` 成对出现；对比度 14.8:1 |
| `background` | `#FFFFFF` | 画布 | app 背景、阅读器留白 |
| `surface` | `#FFFFFF` | 卡片 / 浮层表面 | 卡片、弹出层、输入框底 |
| `ink` | `#0D0D0D` | 正文 | 标题、正文、按钮文字 |
| `ink-2` | `#52525B` | 次级文字 | 摘要、说明、表头 |
| `ink-3` | `#6E6E6E` | 三级文字 | 时间戳、脚注、placeholder |
| `line` | `#E5E5E5` | 分隔线 / 描边 | 1px 边框、表格线、滚动条 |
| `danger` | `#D92D20` | 危险 / 删除 | 破坏性操作、错误状态 |
| `warning` | `#A15C00` | 警告 | 需要注意但不是错误的状态 |
| `success` | `#16794B` | 成功 / 完成 | 完成态、已保存 |
| `citation-mark` | `#FFDD00` | 引用高亮的色相（T3 专用） | 只作为 `citation-mark-wash` 的基色出现 |
| `citation-mark-wash` | `rgba(255, 221, 0, 0.5)` | 引用高亮的实际叠加值 | `.dt-reader-flash`、文本层命中、可视切片矩形 |

规则：

1. **青柠与亮黄不同义。** 青柠 = 操作；亮黄 = 出处。二者不得互换，不得同时出现在同一视野里（阅读器内的按钮用中性色，不使用青柠）。
2. **`citation-mark-wash` 是 50% 叠加**，不是不透明色：它要压住下面的黑色正文（黑字压黄底对比度 17.4:1）。改它的不透明度会同时改「可读性」与「视觉重量」，属于设计变更，必须走 DESIGN.md 版本升级。
3. **语义色只做前景 / 细描边**，不做大面积背景；错误块用 `surface` 底 + `danger` 文字。
4. 存量四主题（Cream `.theme-*` 缺省、`.theme-snow`、`.dark`、`.theme-glass`）的 `--primary` 是**主题主色**（赤陶 / 蓝 / 赤陶 / 紫），属于历史契约，暂不改动；新交互的强调一律走 `--dt-color-primary`（青柠）。迁移窗口内两者并存，见 `## Components`。

### 深色主题

深色把「纸」换成「暖近黑」，角色对应关系不变（实现见 `app/globals.css` 的 `.dark` 覆盖）：

| 令牌 | 深色值 | 说明 |
| --- | --- | --- |
| `background` | `#1A1918` | 暖近黑，不用纯黑（纯黑与暖色正文相撞） |
| `surface` | `#242220` | 卡片比画布亮一档 |
| `ink` | `#E8E4DE` | 暖白正文 |
| `ink-2` | `#C9C3BB` | 次级文字 |
| `ink-3` | `#9B9590` | 三级文字（5.4:1，仍满足正文门槛） |
| `line` | `#3A3634` | 分隔线 |
| `danger` | `#F07178` | 深色下提亮，保证 4.5:1 |
| `warning` | `#F2B84B` | 同上 |
| `success` | `#5FD08A` | 同上 |

`primary` / `on-primary` / `citation-mark` / `citation-mark-wash` 在深色下**不换值**：青柠与亮黄本身亮度足够，换值只会破坏「同一语义同一颜色」。

## Typography

字体：正文与 UI 用 **Geist**（`--font-sans`），阅读标题与引文用 **Lora**（`--font-serif`），代码与引用芯片用 `ui-monospace`（`--font-geist-mono` 未加载时回退）。中文按 `PingFang SC → Hiragino Sans GB → Microsoft YaHei → Noto Sans SC` 回退，避免不同系统落到不同字面。

| 令牌 | 字号 / 行高 / 字重 | 用途 |
| --- | --- | --- |
| `display` | 30 / 38 / 600 | 页面主标题（容器 ≥640px）；窄屏降到 `title-1` 的 27px |
| `title-1` | 27 / 34 / 600 | 页面标题默认档 |
| `title-2` | 18 / 26 / 600 | 区块标题、对话标题（Lora，仅限阅读语境） |
| `title-3` | 15 / 22 / 600 | 卡片标题、列表分组 |
| `body` | 13 / 20 / 400 | 界面正文主力（最大使用面） |
| `body-sm` | 12 / 18 / 400 | 表格单元格、密集列表 |
| `caption` | 11 / 16 / 400 | 元信息、页码、时间戳 |
| `micro` | 10 / 14 / 500 | 徽标、角标 |
| `code` | 12 / 18 / 400 | 行内代码、引用芯片 |

规则：

1. 界面字号只允许落在上表 9 档；`12.5px` 这类半像素值属于历史遗留，新代码不得引入。
2. 正文（`body` / `body-sm`）不得小于 12px；`caption` / `micro` 只用于非关键信息。
3. 行内强调用字重（600）或 `ink` 色阶，不用字号跳变。

## Layout

8px 基础网格，4px 为半步。间距只允许取 `spacing` 令牌：

| 令牌 | 值 | 典型用途 |
| --- | --- | --- |
| `2xs` | 2px | 图标与文字之间 |
| `xs` | 4px | 芯片内边距、行内空隙 |
| `sm` | 8px | 紧凑列表 gap、按钮纵向内边距 |
| `md` | 12px | 卡片内边距、网格 gap（页面主网格默认 12px） |
| `lg` | 16px | 卡片内边距、分区间距 |
| `xl` | 24px | 区块之间、页面外边距 |
| `2xl` | 32px | 大区块、空状态上下留白 |
| `3xl` | 48px | 首屏留白 |

布局约束（与 `dt-page-*` 的容器查询契约一致）：

- 内容宽度跟随 `container: feature-page / inline-size`，不写死像素宽度；页面主网格默认 1 列，≥520px 两列，≥800px 三列，≥1040px 四/五列。
- 390px（手机）与 1440px（桌面）都不得出现横向滚动：任何固定宽度元素都要有 `min-width: 0` 或 `max-width: 100%` 兜底。
- 触控目标最小 36×36px（窄屏 44×44px）。

### 动效令牌（Motion）

DESIGN.md v0.4 的 front matter 没有动效 namespace，因此动效令牌以如下 **机器可读块** 声明（`design_lint.py` 与 `dt-design-check.py` 都把它当第一类令牌解析）：

```yaml motion
short: 120ms
medium: 200ms
long: 320ms
ease-standard: cubic-bezier(.2,.8,.2,1)
ease-spring: cubic-bezier(.2,.9,.3,1.3)
```

- **三档时长**：`short` 120ms（hover / focus / 颜色切换）、`medium` 200ms（展开、进入、卡片浮起）、`long` 320ms（面板换位、跨区过渡）。超过 320ms 的只允许是**氛围循环**（呼吸点、流式指示），且必须可被 `prefers-reduced-motion` 关闭。
- **两条缓动**：`ease-standard` 用于所有常规位移与形变；`ease-spring` 只用于**小元件**（≤24px 的图标、徽标、开关滑块）的回弹，不用于大面板——大面板回弹会让人误以为布局不稳。
- **降低动态**：`prefers-reduced-motion: reduce` 时，`--dt-duration-*` 归零、循环动画 `animation: none`。状态变化仍要**可见**（改为瞬时切换），不得因为去掉动画而丢掉状态反馈。
- **实现约束**：新动效只能走既有的 `m as motion`（`LazyMotion strict`），不得引入 `framer-motion` 全量入口；新增动效必须过 `npm run perf:check`（`/chat` 预算 1020KB）。

## Elevation & Depth

不用阴影堆层级，用**描边 + 一档抬升**：

| 层级 | 表达 | 令牌 |
| --- | --- | --- |
| 0 画布 | 无边框，直接落在 `background` | — |
| 1 卡片 | 1px `line` 描边 + 极轻投影 | `rounded.xl` + `shadow-sm` |
| 2 抬升面 | 面板 / 悬浮卡，明显投影 | `.surface-raised`（`--shadow-raised`） |
| 3 遮罩 | 模态壳、选择器的 scrim | `--overlay`（浅色 `rgba(28,24,22,.42)`，深色 `rgba(0,0,0,.6)`） |

- 阴影只表达「浮在页面上」，不表达「重要」。要让某处重要，用青柠或 `ink` 字重，不要加大阴影。
- 深色主题下阴影几乎不可见，层级改由 `surface` 的亮度差表达（`#1A1918` → `#242220`）。
- 阅读器内的引用高亮**没有阴影、没有描边、没有渐变**：它必须像马克笔一样平铺在文字下面，任何额外效果都会削弱「这就是出处」的确定性。

## Shapes

| 令牌 | 值 | 用途 |
| --- | --- | --- |
| `xs` | 3px | 引用高亮块、极小徽标 |
| `sm` | 6px | 输入框、小按钮、代码块内片 |
| `md` | 8px | 按钮、列表项、工具按钮 |
| `lg` | 10px | 面板内的小卡片、工具栏 |
| `xl` | 12px | 卡片、浮层、下拉面板 |
| `2xl` | 16px | 大卡片、聊天消息容器 |
| `full` | 9999px | 芯片、头像、圆形按钮、滚动条 |

- 圆角随**尺寸**走：9 元素越大圆角越大（16px 卡片里放 8px 按钮），保持同心感。
- 不为「可爱」加圆角：正文段落、表格、阅读页本身保持 0 圆角。

## Components

组件只引用令牌，不写字面值。下表是必读的组件契约（值即 front matter 的 `components`）：

| 组件 | 关键令牌 | 说明 |
| --- | --- | --- |
| `app-background` | `{colors.background}` / `{colors.ink}` | 根画布与正文色，由 `body` 继承 |
| `button-primary` | `{colors.primary}` + `{colors.on-primary}` + `{rounded.md}` | 主操作。**青柠底 + 近黑字**，hover 只改亮度（≤8%），不改色相 |
| `button-secondary` | `{colors.surface}` + `{colors.ink}` + `{rounded.md}` | 次级操作：白底细描边，hover 用 `color-mix(in srgb, var(--foreground) 5%, transparent)` |
| `surface-card` | `{colors.surface}` + `{rounded.xl}` | 卡片：白底 + `line` 描边，不用阴影做层级 |
| `field-input` | `{colors.surface}` + `{rounded.sm}` | 输入框：1px `line`，focus 时描边换 `ring` |
| `secondary-text` / `caption-text` | `{colors.ink-2}` / `{colors.ink-3}` | 文字层级，不得用 opacity 模拟（会破坏对比度） |
| `divider-line` | `{colors.line}` | 1px 分隔；表格、侧栏、阅读器共享 |
| `alert-danger` / `alert-warning` / `alert-success` | `{colors.danger}` / `{colors.warning}` / `{colors.success}` | 语义色只做文字与细描边，底色仍是 `surface` |
| `reader-citation-mark` | `{colors.citation-mark-wash}` + `{colors.ink}` + `{rounded.xs}` | T3 引用高亮：**唯一**允许使用亮黄的位置；一跳即落、不淡出 |

存量主题桥接（迁移窗口内的唯一例外，已写进 `app/globals.css` 注释）：

- 现有组件读的是主题变量（`--primary`、`--muted`、`--border`…），它们由四套调色板注入，值不变。
- `--dt-color-*` 是本文件的镜像，新组件只能引用 `--dt-color-*`；老组件重写时才切换过去。
- 语义角色一一对应：`--dt-color-line` ↔ `--border`，`--dt-color-ink-3` ↔ `--muted-foreground`，`--dt-color-citation-mark-wash` ↔ `.dt-reader-flash` 的 `background-color`。

## Do's and Don'ts

**Do**

- 新组件从 `var(--dt-color-*)` / `var(--dt-spacing-*)` / `var(--dt-radius-*)` / `var(--dt-duration-*)` 取值；先查 DESIGN.md，再写 CSS。
- 动效先问「它解释了哪个状态变化」：没有状态变化的装饰性动画不写。
- 引用高亮保持 `citation-mark-wash`（50% 亮黄）平铺，文字仍是 `ink`，不反白。
- 对比度：正文 ≥ 4.5:1，大字（≥18px/600 或 ≥24px）≥ 3:1；深色主题同样成立。
- 降级路径显式：`prefers-reduced-motion` 下把时长归零，但状态变化要立刻可见。

**Don't**

- 不要在组件里写 `#hex`、`rgb()/rgba()`、`180ms` 或 `cubic-bezier(...)` 字面值——它们会绕过令牌，换成主题就错。
- 不要把青柠用在正文文本、大面积背景或阅读器内部按钮上；也不要把亮黄用成「操作强调」。
- 不要让 `citation-mark` 参与 hover/selected 状态：一旦它随交互变色，「出处」就不再是确定事实。
- 不要用透明度压低文字做层级（`text-ink opacity-60`），那会把 4.5:1 压到 3:1 以下。
- 不要引入新的缓动曲线或第 4 档时长；需要更长就说明该动画不该存在。
- 不要用阴影表达重要性，也不要在深色主题下加大阴影——深色靠 `surface` 亮度差。

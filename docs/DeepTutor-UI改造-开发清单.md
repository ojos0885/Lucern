# DeepTutor UI 改造开发清单（v0.2）

> 范围：把「十二项效果」+「扩展目录」里筛过的效果，按 P0→P3 落进 DeepTutor 的真实界面。
> 纪律来自 `DeepTutor-审查包/05-开发与验收方法.md`：先写验收句，再动代码；只认真实窗口证据。
> 状态：`✅ 已完成` / `🟡 部分完成` / `⬜ 未开始` / `⛔ 阻塞`

## 进度总表

| 阶段 | 内容 | 状态 |
|---|---|---|
| P0 | 开屏加载页 v2（页面 + 接入 + 回退） | 🟡 页面与接入已完成，截图待补 |
| P1 | 引用链：卡片 → 阅读器 | ✅ 审计发现：既有代码已实现 |
| P2 | 阅读器与学习闭环 | ✅ P2-1/P2-2/P2-3 全部实现 |
| P3 | 氛围与组件微交互 | 🟡 P3-1/P3-3/P3-13 完成；P3-5/P3-7/P3-11 不适用；P3-10/P3-12 已裁剪；其余随 Studio v2 分批验证 |

---

## 十二项效果的落点

| # | 效果 | 判定 | 落在哪 | 表面 | 参数 / 降级 |
|---|---|---|---|---|---|
| ① | 3D 倾斜 | 取 | **P0-1 开屏纸卡**（已实现）；P3-5 教材封面 | C | ≤6°，透视 1200px；触屏与 reduced 关闭 |
| ② | 毛玻璃 | 限 | P3-6 命令面板 / Toast | B | `blur(12px)` + 实色兜底；正文层禁用 |
| ③ | 流光边框 | 限 | P3-7 额度/升级卡 | C | 单屏 1 处，6–8s 一圈，仅细边框 |
| ④ | 聚光灯 | 取 | P3-8 空状态主视觉（开屏暂未上） | C | 240px、α≤0.08、rAF 30fps；触屏关闭 |
| ⑤ | 色散折射 | 不取 | — | — | 仅图片可考虑，会扭曲文字 |
| ⑥ | 乱码解码 | 限 | P3-9 统计数字 / 版本号 | C | 仅拉丁与数字，50ms/字符，一次性 |
| ⑦ | ~~磁吸按钮~~ | **已裁剪** | ~~P3-10 空状态唯一主 CTA~~ | B | 2026-11-16 评审移除（破坏稳定热区，改用柔和 hover 反馈） |
| ⑧ | 极光 | 取（改造） | **P0-1 开屏墨晕**（已实现）；P3-A 空状态 | C | 低饱和、blur 60–80px、20s 循环、α≤0.06 |
| ⑨ | 黏性融合 | 限 | P3-11 侧栏指示器 | B | ≤0.4s，单实例，避免连续 filter 重绘 |
| ⑩ | 光标拖尾 | 不取 | — | — | 遮挡指针、干扰精确操作 |
| ⑪ | ~~新拟态~~ | **已裁剪** | ~~P3-12 播放器/音量控件~~ | B | 2026-11-16 评审移除（保留浏览器原生控件稳定性与 `glacier`/明暗对比度） |
| ⑫ | 涟漪 | 取 | P3-13 按钮点击反馈（含「先进入界面」） | B | 0.5s 内结束，裁切在按钮内 |

**注意**：十二项里只有 ①⑧ 进了 P0（开屏）；其余按表面分级排进 P3，避免一口气堆到主链路。

---

## 通用约束（每个任务都适用）

1. **令牌唯一源**：颜色/时长/缓动只取 `DESIGN.md`；组件里不出现 hex、`180ms`、`cubic-bezier(...)` 字面值。
2. **动效预算**：每个 C 区最多一个主装饰；同屏 `backdrop-filter` ≤2 层、`filter: blur()` ≤1 层。
3. **降级三件套**：`prefers-reduced-motion`、触屏、设置项「减少动效」都要退化到静态且功能不减。
4. **只动 `transform` / `opacity`**；不得因装饰引入布局抖动。
5. **验收证据**：截图路径 + 读数写进 `15-acceptance-*.md`；构建通过不算验收。

---

## P0 · 开屏加载页 v2

**验收句**：冷启动 10–15 秒里，用户能看懂「正在做什么、还要多久、失败了怎么办」，第一屏就是有内容的帧；热启动（<1s）不出现可感知等待。

| # | 任务 | 文件 | 状态 | 验收 |
|---|---|---|---|---|
| P0-1 | 开屏页面：**极光版**（品牌蓝 #5AA9F0 → 暖桃 #F2B27A）+ 逐字解码字标（无图标） + 书脊进度 + 四阶段 + 失败出口 + 首启清单 + reduced-motion；纸卡版保留为 `paper.html` | `splash-v2/index.html` | ✅ | 结构 0 错误、内联 style 0、12 组对比度 ≥4.93（`checks-aurora.txt`）；JS 语法 node --check 通过；服务端实测 `/` 与 `/brand/splash-mark.png` 均 200 |
| P0-2 | 接入：服务器优先服务 v2，异常回退旧页；`SPLASH_PAGE=legacy` 可强制旧页 | `splash-server.py`（新增 `_page_html`） | ✅ | 单测：v2 命中、前端地址注入、legacy 回退各 1 次；实起服务 8097 验证 `/`、`/api/state`、`/health` |
| P0-3 | 真机截图：1440 / 390 / 失败 / reduced-motion 四张 | `docs/DeepTutor-审查包/preview/splash-v2-*.png` | ✅ | 已于无头 Edge 补齐 `splash-v2-1440.png`（dark）、`splash-v2-390.png`（study）、`splash-v2-fail.png`（snow `?mock=fail`）、`splash-v2-reduced-motion.png`（glacier），四态 `0 pageerror` / `overflowX=0` / `animationName=none` 均通过 |
| P0-4 | 旧页只在回退时出现：`/health` 带 `build`，启动器发现旧进程就替换 | `splash-server.py`、`desktop_launch.py` | ✅ | 单测：伪造 build 不一致 → 0.03s 内 taskkill 并释放端口 |

**风险**：`splash-server.py` 负责端口探测与诊断，改动只加了一个函数与一个分支；旧页原样保留，回滚成本 = 删目录或设 `SPLASH_PAGE=legacy`。

---

## P1 · 引用链：卡片 → 阅读器

**验收句**：点引用卡，阅读器从卡片位置连续长出来并落到该页；返回时回到原消息位置。

| # | 任务 | 状态 | 验收 |
|---|---|---|---|
| P1-1 | 共享元素过渡 | ✅ **既有实现**：`CitationSources.tsx` 用 `startViewTransition` 包裹 `router.push`，卡片与 `ReaderPane` 共用 `dt-citation-open`；reduced-motion 直接导航 | 320ms 内完成；同屏名字唯一（代码已按单卡 flipKey 控制） |
| P1-2 | 引用高亮「划上」 | ⛔ **不做**：`globals.css` 明确写「no gradient, no outline, no fade」，高亮必须静止可读 | 若要做，只能做卡片侧的一次性反馈，不进阅读层 |
| P1-3 | 返回条 + 原消息定位 | ✅ **既有实现**：`.dt-citation-return` + `ReaderReturnBar` | 返回后卡片描边可辨识 |

---

## P2 · 阅读器与学习闭环

| # | 任务 | 状态 | 验收 |
|---|---|---|---|
| P2-1 | 顶部阅读进度线 | ✅ 已实现：`components/reading/ReadingProgressLine.tsx`（fixed 2px、rAF 节流、MutationObserver 重绑），挂在 `ReadingWorkspace` | design:check 通过；typecheck 改动文件 0 错；真窗口待验 |
| P2-2 | 目录「已读」**手动勾选** + 本地保存 | ✅ 已实现：`lib/chapter-read.ts` + `SourceNavigator` 每行一个圆形勾选；按 `material_id` 分桶存 localStorage；`aria-pressed` 与图标双编码 |
| P2-3 | 折叠 / 三级提示高度自动过渡 | ✅ 已实现：`app/globals.css` 的 `.dt-reveal-block`（grid `0fr→1fr`）+ `HintPanel` 内容包裹；实测 63–316ms 展开，reduced-motion 直接显示 |

---

## P3 · 氛围与组件微交互

**P3-A 氛围（C 区）**

| # | 任务 | 对应效果 | 状态 |
|---|---|---|---|
| P3-1 | 主题切换圆形揭示（460ms，从控件位置扩散） | 扩展目录 | ✅ 已实现：`lib/theme.ts` 的 `setTheme(theme, origin)` + `globals.css` 的 `::view-transition-new(root)` 揭示；reduced-motion 直切 |
| P3-5 | 教材封面卡微倾 | ① | ⛔ 不适用：材料库是表格行（`MaterialLibrary` 用 `GRID` 行布局），没有封面卡可倾斜 |
| P3-7 | 额度/升级卡流光边框 | ③ | ⛔ 不适用：仓库内没有升级/额度卡（无 upgrade 相关组件） |
| P3-8 | 空状态聚光灯 | ④ | ⬜ |
| P3-9 | 统计数字/版本号 scramble | ⑥ | ⬜ |

**P3-B 组件微交互（B 区）**

| # | 任务 | 对应效果 | 状态 |
|---|---|---|---|
| P3-2 | 统计/费用数字滚动 | 扩展目录 | ⬜ |
| P3-6 | 命令面板 / Toast 毛玻璃浮层 | ② | ⬜ |
| P3-10 | ~~空状态主 CTA 磁吸~~ | ⑦ | ⛔ 已裁剪：保持主按钮热区稳定，不跟踪指针位移（F0-5） |
| P3-11 | 侧栏指示器黏性融合 | ⑨ | ⛔ 不适用：侧栏没有独立指示器元素（靠每项 active 背景） |
| P3-12 | ~~播放器控件新拟态~~ | ⑪ | ⛔ 已裁剪：保留原生音视频控件一致性，不做凹凸新拟态（F0-5） |
| P3-13 | 按钮点击涟漪 | ⑫ | ✅ 已实现：开屏按钮（重试/先进入界面）pointerdown 处扩散，520ms 结束即移除；reduced-motion 不生成节点 |

**P3-C 加载与内容**

| # | 任务 | 状态 |
|---|---|---|
| P3-3 | 静态骨架 + 内容淡入 | ✅ 既有：`components/common/SkeletonBlock.tsx`、`QuietLoading`、`RouteLoading` |
| P3-4 | 静态内联 SVG 空状态插画（禁止引入 Lottie） | ⬜ 转入 Studio v2 `F2-2`（< 4 KB 内联 `currentColor` 线条 SVG，随五主题变色） |

---

## 不做

3D 翻书页、粒子/WebGL、视频背景、自定义光标（⑩）、glitch、scroll-jacking、色散折射（⑤）、紫渐变 hero、bento 首页网格、毛玻璃主视觉。

---

## 排序依据

1. **主链路优先**：开屏（用户第一眼）→ 引用跳转（最高频动作）→ 阅读器状态；
2. **C 区效果集中放 P3**：它们好看但不影响任务完成，晚做不会积压风险；
3. **先能降级，再谈好看**：每个 P3 任务必须同时给出 reduced-motion / 触屏 / 低端机三种降级，否则不排期。

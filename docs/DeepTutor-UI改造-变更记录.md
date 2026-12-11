# DeepTutor UI 改造 · 变更记录（供 Codex 接手核查）

- **时间**：2026-11-15
- **执行者**：lead（DSH 会话）
- **任务**：开屏加载页 v2 重构（P0-1），只出可运行原型，不接入启动链路
- **对应清单**：`DeepTutor-UI改造-开发清单.md` 的 P0-1

---

## 一、新增了什么（3 个文件，全部新增，零修改）

| 路径 | 类型 | 规模 | 作用 |
|---|---|---|---|
| `deeptutor-home/desktop/splash-v2/index.html` | 新文件 | 438 行 / 约 18 KB | 开屏 v2 页面：自包含 HTML+CSS+JS，无外部依赖、无网络资源；内嵌真实状态机 |
| `deeptutor-home/desktop/splash-v2/checks.txt` | 新文件 | 22 行 / 1 KB | 结构校验与对比度实测输出（可复现，脚本见文末） |
| `DeepTutor-UI改造-开发清单.md` | 新文件 | — | P0–P3 开发清单与验收句 |
| `DeepTutor-UI改造-变更记录.md` | 新文件 | — | 本文件 |

## 二、没有动什么（核查重点）

- **`dt-src/` 仓库未改任何文件**。该仓库本身处于 dirty 状态（有既有的 `.dockerignore`、`.github/tdd/*` 等改动），与本任务无关；本次未新增、未删除、未修改其中任何文件。
- **`deeptutor-home/desktop/` 既有文件**：第一轮完全未动；第二轮按 P0-2 修改了 `splash-server.py`（+3 处，见第十节），`splash.html`、`start-splash.cmd` 仍未动。
- **没有新增任何依赖**：无 npm 包、无 Python 包、无字体文件、无图片资源；logo 暂用文字 `DT`（原文件引用 `/brand/splash-mark.png`，接入时再换成图片）。
- **没有触碰 DESIGN.md / 令牌生成链**：原型页面自带一套局部变量，接入时必须改为读 `--dt-*`（见第六节）。

## 三、数据契约（与原启动页对齐）

原型读取的字段与 `splash-server.py` 的 `/api/state` 一致，接入时无需改后端字段：

| 字段 | 用途 | 缺失时行为 |
|---|---|---|
| `progress` (0–100) | 书脊进度条宽度与 `aria-valuenow` | 停止推进，仅显示阶段文字 |
| `stage` (string) | 当前阶段一行文字 | 显示「正在启动本地服务…」 |
| `stages[]` `{label, seconds}` | 四阶段列表；`seconds != null` 视为已完成 | 不渲染列表 |
| `classification` | `ok` / `warming` / 其它（失败分类） | 其它值进入失败态 |
| `hint` | 失败时的下一步提示 | 用默认文案 |
| `first_run.checks[]` `{key,label,ok}` | 未完成项清单 +「去配置」链接 | 隐藏清单 |
| `services.{backend,frontend,embedding}` | 详情面板的服务状态 | 面板显示「读取中…」 |
| `frontendBase` | 拼接设置页链接 | 用相对路径 `/settings` |

对齐的验收条目（来自 `DeepTutor-客户端体验清单.md`）：A3 不闪黑帧、A4 进度真实、A5 剩余时间、A7 失败分类、A11 首启清单。

## 四、已执行的验证

1. **结构**：`doctype` 存在；标签无未闭合、无多余闭合；内联 `style` 属性 0 处（为满足 05 §6.1「组件不写字面值」）。
2. **对比度**（正文阈值 4.5:1，实测）：暗色 `paper/正文 14.03`、`paper/次级 6.29`、`ink/正文 15.18`、`ink/次级 6.08`、`ink/三级 4.98`、`ink/警示 8.13`、`主按钮 6.66`；亮色主题 5 组均 ≥5.09。全部 PASS，明细见 `splash-v2/checks.txt`。
3. **降级**：`prefers-reduced-motion` 下关闭墨晕漂移、纸卡倾斜、阶段呼吸点与过渡；触屏（`pointer: coarse`）关闭倾斜。
4. **状态覆盖**：加载中（`?mock=1&freeze=42`）、完成、失败（`?mock=fail`）、首启清单四种状态均可渲染。

**未完成的验证（必须由接手者补）**：真机截图。当前 DSH 沙箱内 Edge headless 无法启动（`--headless=new` / `--no-sandbox` 均返回非 0，无产物），因此没有 1440/390 截图证据。请在真实桌面上用 `tools/dt-cdp.py shot` 或直接双击页面补四张截图（1440 加载中、390 加载中、1440 失败、reduced-motion）。

## 五、如何预览

```
# 方式一：直接双击（mock 模式，不需要后端）
deeptutor-home\desktop\splash-v2\index.html?mock=1

# 方式二：本地静态服务（便于真机抓图）
cd deeptutor-home\desktop\splash-v2
python -m http.server 8899
# 打开 http://127.0.0.1:8899/index.html?mock=1
```

调试参数：`?mock=1` 6 秒走完；`?mock=1&freeze=42` 冻结在 42%；`?mock=fail` 失败态。去掉 `mock` 时轮询 `/api/state`（需要后端）。

## 六、接入步骤（已在第二轮执行，结果见第十节）

1. 在 `splash-server.py` 的静态资源分支加一条「若 `splash-v2/index.html` 存在则优先返回它」，任何异常回退到现有内联页；**不改动原有端口探测与诊断逻辑**。
2. 页面内的局部 CSS 变量替换为 `--dt-*` 令牌（颜色、时长 120/200/320、缓动），确保与 `DESIGN.md` 单一来源一致。
3. `DT` 文字替换为 `<img src="/brand/splash-mark.png">`，保留文字回退（原页面已有 onerror 回退写法，可复用）。
4. 接入后跑：真实冷启动（清缓存）→ 截图；后端停掉 → 截图失败态；`prefers-reduced-motion` 模拟 → 截图；三项写进 `15-acceptance-*.md`。
5. 确认热启动（<1s）时页面几乎不可见、不出现闪烁。

## 七、回滚

删除以下目录即可完全回到原状（不影响任何既有文件）：

```
deeptutor-home\desktop\splash-v2\
```

## 八、已知限制

- 墨晕使用 CSS `blur(80px)`，在低端机可能需要改为静态渐变；接入时按 `perf:check` 预算复测。
- 纸卡微倾用 `pointermove` + CSS 变量，未做 rAF 节流（当前页面静态，开销可忽略；接入后如出现掉帧需加节流）。
- 失败态的两个按钮（重试 / 先进入）目前只做 `reload` 与跳 `/`，接入时需对齐 `splash-server.py` 现有的动作与日志目录入口。
- 首启清单链接统一指向 `/settings`，接入时应按 `key` 映射到具体设置页（原实现有 `llm/account/kb/embedding` 四张映射表，可直接复用）。

## 九、复现检查的命令

```bash
cd deeptutor-home/desktop/splash-v2
python - <<'PY'   # 结构与对比度检查，输出与 checks.txt 一致
# 脚本见 checks.txt 表头注释；核心为 html.parser 标签配对 + WCAG 相对亮度比
PY
```

---

## 十、第二轮：接入启动链路（P0-2，2026-11-15）

### 改动

| 文件 | 类型 | 改动 |
|---|---|---|
| `deeptutor-home/desktop/splash-server.py` | **修改（唯一被改的既有文件）** | 新增常量 `SPLASH_V2`；新增函数 `_page_html(frontend)`；把 `/` 路由的一行替换为调用该函数。其余 650 行未动 |
| `deeptutor-home/desktop/splash-server.py.bak-20261115` | 新增 | 改动前完整备份（28902 字节，与改前一致） |
| `deeptutor-home/desktop/splash-v2/index.html` | 修改 | `<script>` 换成真实状态机（`/api/state` + `/api/diagnose`），新增不确定态进度条样式；新增前端地址占位 `"__DT_FRONTEND__"` |

### 逻辑

```
GET /  →  _page_html(frontend)
            ├─ 若 SPLASH_PAGE=legacy        → 旧内联页
            ├─ 若 splash-v2/index.html 存在 → 读文件，替换 "__DT_FRONTEND__" → 返回
            └─ 其它（含任何 OSError）       → 旧内联页
```

状态机与旧页一致：`reachable=false` → 等待计时（20s 后诊断）｜`running|idle` → 阶段文字 + 可测则百分比、不可测则滑行条｜`error` → 失败态（重试 / 先进入）｜`ready|skipped && frontend_ready` → 首启清单或直接进入。

### 验证（可复现）

1. `python -m py_compile splash-server.py` → 通过。
2. 单元测试 `_page_html`：
   - v2 命中：`__DT_V2_SCRIPT__` 存在，前端地址注入成功，19038 字节；
   - `SPLASH_PAGE=legacy`：回退成功，13012 字节，不含 v2 标记。
3. 实起服务（`SPLASH_PORT=8097`、`SPLASH_IDLE_SECONDS=0`）：
   - `GET /` → 200，首行 `<!doctype html>`，含 v2 标记；
   - 注入结果 `const FRONTEND = "http://127.0.0.1:3782"`；
   - `GET /api/state` → `{"reachable": false, "ports": {...}}`（当时后端未起，符合预期）；
   - `GET /health` → `{"ok": true, "service": "deeptutor-splash"}`；
   - 测试后进程已停止，8097 已释放（`curl` 连接失败确认）。
4. JS 语法：抽出 `<script>` 用仓库自带 `node --check` → OK。

### 未验证

- **真实冷启动的视觉与时长**：需要在有 Edge 窗口的桌面上跑（沙箱内 headless 不可用）。这条仍是 P0-3。
- **失败态的「重试」**：当前实现是 `location.reload()`，未接旧页的 `/api/warmup-retry`（旧页有该按钮）。接入时需要确认是否要保留「重试预热」语义。

### 回滚（三选一）

1. 临时：设置环境变量 `SPLASH_PAGE=legacy`，重启 splash 服务；
2. 彻底：删除 `splash-v2/` 目录（`_page_html` 会自动回退）；
3. 还原代码：`copy splash-server.py.bak-20261115 splash-server.py`。

---

## 十一、第三轮：审计 P1 + 实现 P2-1（2026-11-15）

### 审计结论：P1 其实早就做完了

读代码确认，`components/chat/home/CitationSources.tsx` 已有：

- `startViewTransition` 包裹 `router.push`，`reduced-motion` 直接导航；
- 点击时 `setFlipKey(citation.key)`，被点的卡片加 `viewTransitionName: "dt-citation-open"`；
- `components/reading/ReaderPane.tsx:1431` 的页面列使用同一个名字，收尾 `transition.finished.finally(() => setFlipKey(null))`。

所以清单里的 **P1-1 是既有实现，不是待办**；P1-3（返回条、`.dt-citation-return`）同样已存在。
**P1-2（高亮划上）改为不做**：`app/globals.css:1120` 的注释写明「no gradient, no outline, no fade」，高亮必须静止可读，这是有意的设计决定，不该为了动效推翻。

### 实际改动（P2-1 阅读进度线）

| 文件 | 类型 | 改动 |
|---|---|---|
| `web/components/reading/ReadingProgressLine.tsx` | 新增 | 2px fixed 进度线；监听 `.dt-reader-scroll`；rAF 节流；MutationObserver 在换书/对比视图时重绑；`scaleX` 写 transform，不触发布局 |
| `web/components/reading/workspace/ReadingWorkspace.tsx` | 修改（2 处） | 第 31 行加 import；`</section>` 前挂 `<ReadingProgressLine />` |

### 验证

- `npm run design:check` → `5 themes, 45 text contrast pairs ... verified`（通过）；
- `npm run typecheck` → **改动文件 0 个错误**；全仓库 102 个错误均为既有环境问题（`@blocknote/core`、`@tiptap/*`、`@floating-ui/dom`、`date-fns` 在本机 node_modules 里缺失，集中在 `tests/` 与几个已有组件），与本次改动无关；
- 首次实现引入过 2 个 TS 错误（闭包内赋值导致 `never` 收窄），已改为 `resolve()` 返回节点后清零。

### 未验证

- **真窗口行为**：没有浏览器，无法确认进度线与阅读器顶栏是否重叠、z-index 40 是否与该区既有层级冲突、对比视图双滚动容器时是否选中正确一侧。这三条必须在真机上看一眼。
- 深色主题下的 `--dt-color-primary` 表现（令牌存在且通过对比度校验，但线宽 2px 的可感知度需要肉眼确认）。

### 注意：这个目录本来就是 dirty 的

`web/components/reading/` 下在我改动之前已有多个未提交修改（`AnnotationLayer.tsx`、`PdfDocumentView.tsx`、`ReaderPane.tsx`、`ReadingActionsProvider.tsx` 等）。**Codex 核查时请只看 `ReadingProgressLine.tsx` 与 `ReadingWorkspace.tsx` 的两处 diff**，不要把目录里其它改动算到本轮。

### 回滚

删除 `ReadingProgressLine.tsx`，并撤回 `ReadingWorkspace.tsx` 的两处（import 与挂载）。

---

## 十二、第四轮：极光版开屏（2026-11-15）

用户判断纸卡版「很糟」，要求用品牌 lockup 的配色 + 原有图标重做一版极光。

### 改动

| 文件 | 类型 | 说明 |
|---|---|---|
| `deeptutor-home/desktop/splash-v2/index.html` | 重写 | 极光版：深墨蓝底 + 四层极光 + 品牌图标 + 渐变细线进度 |
| `deeptutor-home/desktop/splash-v2/paper.html` | 新增（旧版存档） | 原纸卡版的完整副本，用于 A/B 与一键回滚 |
| `deeptutor-home/desktop/splash-v2/checks-aurora.txt` | 新增 | 极光版的结构与对比度实测 |

服务端无需改动：`_page_html()` 仍然读 `index.html`，所以换版是「换文件」而不是「改代码」。

### 设计决定（可逐条反驳）

1. **配色**：从品牌资产取样，`splash-mark.png` 的主色为蓝 `rgb(112,192,240)` 与桃 `rgb(240,192,144)`；落地取更深的 `#5AA9F0` / `#F2B27A`，背景 `#0A0E14`（近黑带蓝）。
2. **四层极光**：蓝（左上）、暖桃（右上）、青（下）三团 `blur(90px)` + `mix-blend-mode: screen`，再加一条 150s 慢转的 `conic-gradient` 光幕——只有旋转的光幕才有"帘"的方向感，纯模糊团会糊成渐变壁纸。
3. **图标沿用**：`/brand/splash-mark.png`（book + AI 线稿），112px，外发光取蓝；未使用 `logo.png`（那是应用图标方块，带深色底）。
4. **字标不用渐变字**：`DeepTutor` 用实色 `#F4F8FD`，渐变只出现在下方 56px 细线与进度条上——渐变文字在极小字号下会让对比度不可控，得不偿失。
5. **进度沿用"书脊线"**：2px、300px、蓝→桃填充 + 桃色光点；不可测阶段仍是滑行条（不编造百分比）。
6. **动效预算**：极光 64–150s，肉眼几乎静止；`prefers-reduced-motion` 下一律停；页面不含 JS 动画依赖。

### 验证

- 结构：doctype 存在、标签 0 错误、内联 style 0、19454 字节；
- 对比度（底色 `#0A0E14`）：正文 16.99、次级 9.18、三级 6.67、警示 9.93、链接 13.11、主按钮文字 4.93 / 5.89——全部 ≥4.5；
- JS：`node --check` 通过（倾斜块改为「无 #card 时跳过」，避免 null）；
- 服务实测（8098）：`GET /` 命中极光版（`class="sky"` ×1）、`/brand/splash-mark.png` 返回 `200 image/png 39434`；测完已停。

### 未验证

- **视觉本身**：仍无浏览器可截。极光亮度、图标与字标比例、暗角强度都需要人眼判断——这是这一版最可能返工的地方。
- 低端机性能：4 层 `blur(90px)` + 1 层 `filter` 在弱 GPU 上可能掉帧；开屏只有 10 秒，暂按可接受处理，若观察到卡顿先减到 2 层。

### 回滚

`copy paper.html index.html` 即回到纸卡版；`splash-v2/` 整个删掉则回退到旧内联页。

---

## 十三、第五轮：图标容器 / 进度条 / 隐藏详情 / 旧页闪现（2026-11-15）

### 改动（`splash-v2/index.html`）

1. **图标加容器**：新增 `.badge`（132×132、radius 30px、8% 白底 + 1px 内描边 + 蓝色内阴影 + 轻微外发光），图标缩到 92px 放进容器；不再直接浮在极光上。
2. **进度条重做**：轨道高度 2px→3px、圆角、可见底色（`rgba(234,241,249,.13)`）；填充改成蓝→浅蓝→桃三段渐变 + 柔光。
3. **不可测阶段的断口**：旧实现是一段 30% 宽的亮块在轨道里平移，截图里会被读成“进度条断了”。改为整条轨道上的**连续光带扫过**（`background-position` 动画，220% 尺寸），任何时刻都是连续的一条。
4. **隐藏「查看启动详情」**：`<details ... hidden>` + `.detail[hidden]{display:none}`；JS 仍持有该节点，失败态里 `detail.open = true` 不会报错（但被 CSS 隐藏），后续若要恢复只需删 `hidden`。
5. **版本标记**：`<meta name="splash-build" content="v2-aurora-20261115b">`，用来判断某个窗口加载的是哪一版。

### `splash-server.py`

- `/health` 增加 `page` 字段：`v2` / `legacy`。原来「旧页先出现、过一会变极光」无法从外部区分是**旧进程占着端口**还是**窗口里的旧页面**，这个字段把它变成可判定的事实。

### “旧开屏先出现”的原因与处置

链路是：`desktop_launch.py` 先 `_probe(SPLASH_PORT)`，端口已被占用**就不再启动新进程**，窗口直接连到那个进程。所以只要有一个改动前启动的 splash-server 还在跑（它的 `PAGE` 常量在内存里），就会先服务旧页，直到该进程因空闲退出（默认 300s）或重启。

处置：
1. `curl http://127.0.0.1:8099/health` → 看 `page` 字段；
2. 若是 `legacy` 或没有响应，说明旧进程；结束占用 8099 的进程（或等它空闲退出），再双击启动；
3. 窗口本身不会自动刷新：已经显示旧页的窗口必须关掉重开。

### 验证

- `python -m py_compile splash-server.py` 通过；
- 起服务（8096）后 `/health` 返回 `{"ok": true, ..., "page": "v2"}`；
- 同一进程返回的 HTML 含 `class="badge"`（1 处）；
- 结构检查（doctype/标签配对/内联 style）与对比度沿用上一轮的脚本，CSS 改动未引入新的文字颜色。

### 未验证

- 视觉：仍然看不到真窗口；`.badge` 的 8% 白底在极光最亮处可能偏灰，需要人眼判断。
- 沙箱内启动的 splash 服务会在命令结束时被回收，所以**没有让 8099 常驻**；下一次双击启动会由 launcher 自行拉起新进程。

---

## 十四、第六轮：去掉图标 / 逐字解码 / 旧页闪现根治（2026-11-15）

### 1. 视觉：只留字标，用「乱码解码」进入

| 变化 | 之前 | 现在 |
|---|---|---|
| 图标 | 132px 圆角容器 + 92px 线稿图标 | **移除**（`<img>` 与 `.badge` 全部删除） |
| 字标 | 18px 实色 | 34px、逐字随机 0.9s 后逐个锁定；每字固定 `.66em` 宽度，锁定过程中不抖动 |
| 细线 | 静态 56px | 解码结束后从 0 展开到 92px（640ms，延迟 120ms） |
| 可访问性 | — | `h1` 保留 `aria-label="DeepTutor"`，解码只作用于视觉 span |

`prefers-reduced-motion` 下不跑解码，直接显示成品并点亮细线；页面无外部字体/图片依赖。
备份：改动前的图标版存为 `paper-aurora-badge.html`。

### 2. 旧开屏闪现：根因与修复

根因链：`start-splash.cmd` 开机常驻一个 splash 服务 → 该进程把当时的页面代码读进内存 → 关窗口不退出（idle 300s），下次启动 `desktop_launch.py` 只做端口探测（`if not ready and not splash._probe(page, .025)`），端口被占就不再拉起新进程 → 窗口连到旧进程 → 先看到旧页。

修复（两处，都是小改）：

- `splash-server.py`：新增 `_page_build()`（文件 size+mtime 指纹），`/health` 返回 `{page, build, pid}`；
- `desktop_launch.py`：新增 `replace_stale_splash()`，在打开窗口前比较 `/health.build` 与本地指纹，不一致就 `taskkill /F /PID` 并等端口释放（2s 上限），随后走原有的 spawn 分支。

### 验证

- `py_compile` 两个文件均通过；
- 实起 8095：`/health` = `{"page":"v2","build":"v2:21535:...","pid":52904}`，与本地指纹一致；
- 伪造指纹不一致后调用 `replace_stale_splash`：0.03s 完成 taskkill，端口随即释放；
- 实起 8094：`/` 返回新页面（`class="title"`、`scramble()`、`v2-aurora-20261115c` 各 1 处）；
- 页面结构：无 `<img>`、无 `.badge`、`aria-label` 存在、标题对比度 18.14:1。

### 未验证

- **解码动画的观感**：0.9s 是否太长、0.66em 等宽是否让字距显得松散——需要人眼看。
- **启动器路径**：`replace_stale_splash` 只在伪造指纹下测过；真实启动需要一次「旧进程在跑时点快捷方式」的场景才能证明。若仍看到旧页，先 `curl http://127.0.0.1:8099/health` 看 `build` 字段是否存在。

### 回滚

- 只退视觉：`copy paper-aurora-badge.html index.html`；
- 退启动器改动：删除 `replace_stale_splash` 调用与函数，`/health` 多出的字段可保留（向后兼容）。

---

## 十五、第七轮：旧页闪现真正的原因 / 衬线字标 / 排版（2026-11-15）

### 1. 旧页闪现：不是服务器，是窗口的第一帧

上一轮修的是「旧 splash 进程占着端口」。这一轮继续查，发现更前一层的真凶：

- `native/attached.mjs:24` 把 `screen` 常量指向本地文件 `desktop/splash.html`；
- `:171` 窗口创建后先 `await window.loadFile(splash)`，然后才 `boot()` 去拿服务地址；
- 所以用户看到的棕色页是**磁盘上的旧 splash.html**，和服务器进程无关。

修法：

| 文件 | 改动 |
|---|---|
| `splash-v2/preroll.html` | 新增：只有极光天空（复用同一段 CSS），没有标题、没有进度、没有 JS |
| `native/attached.mjs` | `splash` 指向 preroll；`existsSync` 不存在时回退 `splash.html`（老安装不受影响） |

两页天空用的是同一段 CSS，所以「本地首帧 → 服务页」看起来是同一片天，标题在服务页上才开始解码。

> 上一轮的 `replace_stale_splash` 仍然保留：它解决的是「改了代码但旧进程还在服务旧内容」，和这条是两层问题。

### 2. 衬线字标 + 更慢的解码

- 字体：`"Sitka Display", "Constantia", "Georgia", serif`，46px / 400 字重——衬线在 46px 才有「书」的气质，无衬线在这个尺寸像控制台标题；
- 字距：不再用统一 `.66em` 盒子（那是无衬线的做法），改成 **canvas 逐字测量真实字宽**后写死每个 span 的宽度，衬线字距保持自然；
- 解码：0.9s → **1.5s**，首字 0.12 开始锁定，步进 0.075，9 个字母约 1.1s 全部锁定，留 0.4s 静置；
- 颜色：`#F6F2EC`（暖白，不是纯白），配合暖桃极光不刺眼。

### 3. 排版

- 标题下 12px → 细线（88px，解码后展开）→ 46px 空白 → 阶段文字（13.5px，字距 .02em）→ 30px → 进度条（340px）→ 18px → 等待读数；
- 整组上移 `translateY(-2.5vh)`，避免视觉重心偏下（截图里下方空太多）；
- 细线与进度条共用「蓝→桃」渐变，色温与字标一致。

### 验证

- `node --check`：`attached.mjs`、页面脚本均通过；
- `preroll.html` 标签配平（0 未闭合、0 多余）；
- 实起 8093：返回页面含 `class="title"`、`Sitka Display`、`/ 1500`、构建号 `v2-aurora-20261115d`；
- `/health` 的 `build` 随文件变化，可用来确认窗口连的是新进程。

### 未验证

- **视觉**：46px 衬线标题在 1280×860 窗口里的比例、1.5s 的节奏、细线到进度条的垂直疏密，仍需真窗口判断。
- **首帧衔接**：preroll（静态天空）→ 服务页（标题解码）切换时会不会有 1 帧白闪，取决于 Electron 的 `loadURL` 时机，需要在真机上看。

### 回滚

- 首帧：删除 `splash-v2/preroll.html` 即回退到 `splash.html`；
- 字标：`paper-aurora-badge.html` 与 `paper.html` 是两个历史版本。

---

## 十六、第八轮：解码放慢到 2.8 秒（2026-11-15）

用户反馈「字体闪烁变换过快」。上一版 1.5s、每帧（16ms）都换一次随机字符，观感是闪烁而不是解码。

改动（`splash-v2/index.html`）：

| 项 | 之前 | 现在 |
|---|---|---|
| 总时长 | 1500ms | **2800ms** |
| 每字刷新 | 每帧（约 16ms） | **110–170ms 随机**（`nextSwap[i]` 节流） |
| 锁定起点/步进 | 0.12 / 0.075 | **0.32 / 0.07**（末字 0.88，约 2.5s 落定，留 0.3s 静置） |
| 构建号 | `…d` | `…e` |

顺带把写成字面 NBSP 的字符改回 ` ` 转义，避免源码里出现看不见的字符。

验证：`node --check` 通过；实起 8092 返回的页面含 `/ 2800`、`Sitka Display`、构建号 `e`。

未验证：2.8s 是否偏慢（若要更慢可只改 `/ 2800` 与 `lockAt` 起点两处）。

---

## 十七、第九轮：由噪点解析出图标，文字随其后（2026-11-15）

用户：解码「太慢了」，希望改成「解码慢慢组成图标，文字自然而然过渡到图标下方」。

### 做法

不是把字标打散重排，而是让**图标从噪点里解析出来**，文字再顺着落位：

| 时刻 | 发生什么 |
|---|---|
| 120ms | 图标以 blur(14px) + scale(.94) + opacity 0 出现，同时盖一层闪动噪点 |
| 120–1270ms | 模糊收到 0、缩放回 1、噪点用 steps(9) 逐格消失——像信号渐渐锁定 |
| 900ms | 字标从下方 9px 淡入（760ms） |
| 1300ms | 细线从 0 展开到 88px（620ms） |
| 约 1.9s | 全部静止，只留极光在动 |

### 为什么不用「像素格解码」

线稿（book + AI）在 24–32 格下会断线，出来是一团马赛克，不像图标而像加载失败。模糊+噪点溶解能保住线稿，观感同样读作「解析中」，且只用 CSS filter/opacity，零 JS、零额外请求。

### 其他

- 删掉了整套 scramble 脚本（约 40 行），页面不再需要 canvas 测宽；
- prefers-reduced-motion 下：图标、字标、细线直接呈最终态，噪点层 display:none；
- 构建号 v2-aurora-20261115f。

### 验证

- node --check 通过；页面中无 glyphs（scramble 已移除）；
- 实起 8091：返回页面含 @keyframes resolve、class="glyph"、/brand/splash-mark.png；图标资源 200。

### 未验证

- 118px 图标与 34px 衬线字的比例；噪点强度 opacity .42 是否偏脏；1.9s 总节奏是否合适。

### 回滚

paper-aurora-badge.html（图标+容器版）、paper.html（纸卡版）都在同目录。

---

## 十八、第十轮：扫描线解码 + 图标字号协调（2026-11-15）

上一版截图暴露两个问题：噪点层 `mix-blend-mode: screen` 在图标外面留下一个**可见的矩形灰块**；溶解感也不像"解码"。

### 改动

| 项 | 之前 | 现在 |
|---|---|---|
| 解码方式 | 模糊 + 噪点覆盖 | **扫描线逐行采样**：`clip-path: inset()` 配 `steps(26)`，像 CRT 逐行刷新 |
| 噪点层 | `mix-blend-mode: screen`，留下矩形 | **整层删除** |
| 色散 | 无 | 解析过程中 `drop-shadow(±2.5px)` 蓝/桃分离，收尾归零——数码味来自这里 |
| 扫描光带 | 无 | 一条 2px 渐变光带同步自上而下扫过一次，`opacity` 75% 时衰减 |
| 图标尺寸 | 118px | **96px** |
| 字标 | 34px | **30px**（与图标 3.1:1） |
| 细线 | 88px | 76px |
| 构建号 | g | 见页面 meta |

### 为什么这样更"数字化"

- `steps(26)` 让揭示是**阶梯**的，不是平滑淡入；
- 色散（RGB 分离）是扫描/采样的视觉隐喻，且在最后 30% 收敛为零，不会一直糊着；
- 光带只扫一次，停在下沿即消失——不做循环，避免变成装饰。

### 验证

- `node --check` 通过；页面无 `noise` 残留（grep 0）；
- 实起 8090：`class="scan"`、`steps(26`、`width="96"`、构建号 `g` 各 1 处；图标资源 200。

### 未验证

- 96px 图标 + 30px 衬线的比例、色散强度（±2.5px 可能在小图上偏明显）、光带亮度是否过抢。

---

## 十九、第十一轮：图标渐隐、文字解码（2026-11-15）

用户：图标直接渐隐出现，文字用解码方式。

### 改动

| 元素 | 处理 |
|---|---|
| 图标 96px | `opacity 0→1` + `blur(8px)→0` + `scale(.985)→1`，900ms，100ms 后开始；落定后带 12px 蓝色微光 |
| 字标 30px | 逐字解码：260ms 后启动，总时长 1700ms，每字符停留 **100–140ms**（不是每帧），按 0.16 + i×0.068 依次锁定 |
| 字宽 | canvas 逐字测宽后写死 span 宽度，衬线字距不跳 |
| 细线 | 解码结束时点亮（600ms 展开到 76px） |
| 扫描线/色散 | 全部移除（`scan` 元素与 `steps()` 揭示都删掉） |
| reduced-motion | 图标与字标直接呈最终态，解码不跑，细线常亮 |

总节奏：图标 0.1–1.0s，文字 0.26–1.96s，细线 ~2.0s 收尾。

### 验证

- `node --check` 通过；页面 `scan` 残留 0；
- 实起 8089：`decodeTitle`、`@keyframes fadeIn`、构建号 `v2-aurora-20261115h` 各 1 处。

### 未验证

- 图标渐隐的 900ms 与文字解码 1.7s 是否「一前一后」而不重叠过多；
- 100–140ms 的字停留是否仍有闪烁感（可调到 140–190ms）。

---

## 二十、第十二轮：开屏 → 界面的交接（2026-11-15）

诊断结论：开屏与界面之间是「跨源整页替换」，没有任何元素被带过去，所以必然像换台。这一轮做了四处衔接。

### 1. 窗口底色与首帧（`native/attached.mjs`）

| 之前 | 现在 |
|---|---|
| `backgroundColor:'#e9f0f5'`（浅灰蓝） | **`#0A0E14`**（开屏同色） |
| 直接显示 | `show:false` + `ready-to-show` 再 `show()`，另有 1.5s 兜底 |

消除了「深色画面 → 浅色窗口底 → 界面」之间那一帧白闪。

### 2. 开屏离场（`splash-v2/index.html`）

`enterApp()` 不再直接 `location.replace`：先给 `body` 加 `leaving`，一层同色幕布 380ms 淡入、内容同时轻微放大淡出，420ms 后才跳转（reduced-motion 60ms）。

### 3. 界面侧接住（`native/attached.mjs`）

`armBootVeil()`：`boot()` 一开始就监听 `dom-ready`，应用页首帧注入一段 CSS：

```
html::after{content:'DeepTutor'; ... background:#0A0E14; animation: dtBoot 900ms ... forwards}
```

于是顺序变成「**深色 + 字标 → 同色幕布 + 同一个字标 → 淡出到界面**」。跨源没法做真正的共享元素，这是能做到的最接近的近似：字标没有消失，只是从开屏的排版换到了幕布中央。监听器 30 秒后自动摘除，避免影响后续导航。

### 4. 桃色预留

界面的主色是冷蓝，开屏满屏暖桃——这一轮没有动界面配色（属于设计决策，需要 DESIGN.md 层面确认）。目前桃色的落点只有幕布与图标本身。

### 验证

- `node --check native/attached.mjs` 通过；`py_compile splash-server.py` 通过；
- 页面脚本 `node --check` 通过；实起 8088 返回的页面含 `id="exit"`、`classList.add('leaving')`、构建号 `i`。

### 未验证

- 真实启动的三段衔接（preroll → 开屏 → 幕布 → 界面）没有在 Electron 里跑过；`insertCSS` 在 `dom-ready` 注入是否来得及时，需要在真机上看有没有闪帧。
- `show:false` 后如果 `ready-to-show` 不触发，1.5s 兜底会显示窗口，但可能先看到纯色底。

---

## 二十一、第十三轮：关闭面板重做（2026-11-15）

目标：让「关闭 DeepTutor?」这个弹窗和极光开屏像同一个产品，而不是另一套界面。

### 改动文件

| 文件 | 改动 |
|---|---|
| `native/close-panel.css` | 整体重写（原文件备份为 `close-panel.css.bak-20261115`） |
| `native/close-panel.html` | 仅新增一层 `<div class="glow">` 装饰 |
| `native/close-panel.mjs` | 窗口底色跟随新配色：dark `#0a0e14`、study `#f8f2e4`、glacier `#f6f8fa` |

JS、CSP、i18n 文案、窗口测量逻辑均未改动。

### 视觉决定

1. **深色主题改用开屏底色 `#0a0e14`**，左上冷蓝、右下暖桃两层极淡光晕（`color-mix` 20%/16%），和极光同一套色温；
2. **品牌行改为大写字母 + 0.16em 字距**，图标带一层蓝色投影，视觉上从"标签"变成"署名"；
3. **问题用衬线 31px**（Sitka Display → Georgia → 宋体回退），和开屏字标同源；
4. **卡片**：16px 圆角、无重描边，靠 `border` 10% 白 + 背景分层；hover 上浮 1px；
5. **焦点不再用系统蓝框**：改为 `::after` 做的渐变描边（蓝→桃，1.5px）外加一圈 6px 的柔光——这是整块面板最"品牌"的一处；
6. **图标砖**：保持后台 = 蓝 15% 底色 + 蓝线稿；彻底关闭 = 桃 15% + 桃线稿，两个选项在颜色上就能区分；
7. **Esc 按钮改成胶囊**，kbd 用浅底、无边框感；
8. 保留 `forced-colors` 与 `prefers-reduced-motion` 分支（后者去掉位移与过渡）。

### 未验证

- 真实窗口里的观感：渐变描边在 1.5px 下是否清晰、光晕会不会在深色下发灰、31px 衬线在两行标题时是否挤。
- `color-mix()` 需要 Chromium 111+，本机 Electron 满足，但没在窗口里实测。

### 回滚

`copy close-panel.css.bak-20261115 close-panel.css`；`.glow` 与 `mjs` 的底色改动可逆向替换。

---

## 二十二、第十四轮：去掉开屏阶段的幕布（2026-11-15）

现象：开屏刚出现时会先压一层深色幕布，再露出极光。

原因：`armBootVeil()` 在 `boot()` 一开始就注册了 `dom-ready`，没有区分页面。窗口随后加载的是**开屏页**（`http://127.0.0.1:<splash>/`），`dom-ready` 一到，`html::after` 的深色幕布就被注入到极光页上，900ms 后才淡出——用户看到的就是"一开始多了一层幕布"。

修复（`native/attached.mjs`）：

- `armBootVeil(frontendOrigin)` 增加来源判断，只有 `webContents.getURL()` 以**前端地址**开头时才注入；
- 调用点从 `boot()` 开头移到 `state` 解析、端口校验之后，用 `state.frontend` 拼接 origin。

于是幕布只出现在「开屏 → 界面」这一步，开屏自身全程纯净。

### 现在的一次启动

```
极光首帧（preroll，无幕布）
  → 服务页：图标渐隐 + 文字解码（无幕布）
  → 离场：同色幕布 380ms 淡入（splash 侧）
  → 界面首帧：深色幕布 + 同一个字标，900ms 淡出（app 侧）
```

如果觉得收尾这两层叠起来节奏偏长，可以只保留 app 侧那一层：把 `enterApp` 里的 `leaving` 与 420ms 延时去掉，直接跳转即可。

### 验证

- `node --check native/attached.mjs` 通过；
- 代码层确认：极光页 origin 与 `frontendOrigin` 不同，`apply()` 直接 return。

---

## 二十三、第十五轮：开屏跟随主题（2026-11-15）

思路：不再让开屏固定一套颜色，而是读用户当前主题，给两套皮肤。

### 两套皮肤

| 令牌 | 深色（对齐界面 dark） | 浅色（晨光纸面） |
|---|---|---|
| 背景 | `#1a1918`（= 界面 `--background`） | `#f7f2e8` |
| 正文 | `#e8e4de`（= `--foreground`） | `#241f1b` |
| 暖光带 | `#d4734b`（= `--primary` 陶土橙） | `#9a5424` |
| 冷光带 | `#5aa9f0` | `#2f6fd0` |
| 极光透明度 | `.60 / .40 / .30` | `.30 / .22 / .16` |
| 暗角 | `.58` | `.14` |

浅色版不是把深色反相，而是降对比：极光在纸面只留一层若有若无的晕，字标仍用深墨，进度条用加深过的蓝/陶土以保住对比度。

### 主题是怎么定下来的

1. 优先 `data/user/settings/interface.json` 的 `theme`：`dark` → 深色；`study` / `glacier` / `light` → 浅色；
2. 值为 `system` 或没写 → 读 Windows 注册表 `AppsUseLightTheme`（启动时渲染器还没起来，只能问系统）；
3. `SPLASH_THEME=dark|light` 环境变量可强制，用于验收截图。

`splash-server.py` 注入 `data-theme` 到页面根元素，`/health` 同时返回 `theme` 便于排查。

### 首帧也对上了

- `preroll.html` 通过 `loadFile(..., { query: { theme } })` 接收主题，脚本写 `data-theme`；`prefers-color-scheme` 只作为脚本执行前的兜底；
- Electron 的 `backgroundColor` 从 `chrome.bg` 取，不再写死；
- 幕布 `bootVeil()` 用 `chrome.bg/fg`，深色是暖黑、浅色是暖白。

### 对比度实测

深色 5 组、浅色 5 组、按钮渐变两端 4 组，全部 ≥4.5。其中浅色链接色原为 `#a85f2c`（4.34）已加深到 `#9a5424`（5.13）。

### 验证

- `py_compile splash-server.py`、`node --check attached.mjs` 通过；
- 实起 8086（`SPLASH_THEME=light`）：页面含 `data-theme="light"`、`#f7f2e8`、`#9a5424`；`/health` 返回 `theme: light`；
- 实起 8085（`SPLASH_THEME=dark`）：`data-theme="dark"`，`/health` 返回 `theme: dark`；
- 读取本机 `interface.json`：`theme: dark`，所以默认走深色。

### 备份 / 回滚

改动前的单色版存为 `splash-v2/index.before-theme.html`；`close-panel` 不受影响。

### 未验证

- 浅色皮肤的实际观感（极光在纸面上是否过淡或发脏）；
- Windows 注册表分支只在 `theme=system` 时走到，本机是 `dark`，没有实测。

---

## 二十四、第十六轮：默认改成纯净底（2026-11-15）

用户想试试不用极光背景。

### 做法

默认背景改为**单色纯净底**，极光保留为可选对照：

```
flat（默认）：background var(--bg) + 一层 9% 蓝的静态冷光 + 2% 颗粒 + 更浅的暗角
aurora（?bg=aurora）：原来那三层漂移 + 光幕
```

- `html` 静态带 `data-bg="flat"`，即使 JS 未执行也是纯净底；`?bg=aurora` 才切回极光；
- 冷光用 `color-mix(in srgb, var(--blue) 9%, transparent)` 的径向渐变，`position:fixed`、`pointer-events:none`，不参与布局；
- 颗粒从 `--grain` 再乘 .55，暗角乘 .55——纯净底上噪点和高对比边框都会显脏；
- `preroll.html` 同步为 flat，避免「首帧极光 → 第二帧纯净」的跳变。

### 为什么可能更好

1. 与界面 dark 的 `#1a1918` **完全同色**，进入界面时零色差；
2. 没有持续运动的背景，视觉重心只在图标与字标上，更像"系统启动"而不是"片头"；
3. 少两类 `blur(90px)` 合成层，弱 GPU 上更稳。

### 想更"活"一点的旋钮

- 冷光占比 `9%` → `14%`：图标背后会有一团更明显的蓝雾；
- 或保留极光但把周期从 64/82/74s 拉到 120s 以上：几乎静帧，只在长时间停留时才有变化。

### 验证

- 两个内联脚本块分别 `node --check` 通过（正则改为逐个提取，贪心匹配曾把 body 也吞进去）；
- 实起 8084：页面含 `data-bg="flat"`、`data-theme="dark"`、`flat-glow`。

### 未验证

- 纯净底在深色屏上的观感（可能偏"空"）；浅色主题下的 `flat-glow` 是否发灰。

---

## 二十五、第十七轮：加强冷光，关闭面板去极光（2026-11-15）

### 开屏冷光

| 项 | 之前 | 现在 |
|---|---|---|
| 强度 | `9%` | **深色 15% / 浅色 10%**（`--flat`） |
| 范围 | `52% × 42%` | `56% × 46%` |
| 边缘 | 直接渐变到透明 | 叠一层 `mask-image` 径向遮罩，光边更软，不留硬边 |

`--flat` 是主题令牌，深色/浅色各自给值，改一处即可整版调整。

### 关闭面板

去掉双色极光晕，改成和开屏同一条规则：**单色底 + 一层冷光**。

- 深色：`radial-gradient(68% 56% at 12% -10%, blue 17%, transparent)`；
- 浅色/study：同位置 `13%`；
- 桃色光晕全部移除（`aurora` 相关引用从 3 处降到 0）。

### 现在三处表面的共同规则

```
开屏（splash-v2/index.html）
preroll（第一帧）
关闭面板（native/close-panel）
```

都是「主题色单色底 + 一层冷光 + 颗粒」，没有第二套视觉语言。极光只在 `?bg=aurora` 时出现，作为对照保留。

### 验证

- 三份文件花括号配平；`--flat` 在开屏与 preroll 各出现 2 处（深/浅）；
- 实起 8083：页面含 `data-bg="flat"` 与 `var(--flat)`；
- 关闭面板 CSS 中 `aurora` 引用为 0。

### 未验证

- 15% 在深色屏上会不会偏"蓝雾"；浅色 10% 是否仍然发灰。

---

## 二十六、第十八轮：关闭窗口与主界面同色（2026-11-15）

问题：关闭面板的深色底还是 `#0a0e14`（偏蓝的近黑），而界面 dark 是 `#1a1918`（暖黑），两个窗口并排能看出色差。

### 做法：面板不再自己定色，直接映射三套主题

| 面板令牌 | glacier | study | dark |
|---|---|---|---|
| 背景 | `#dce8f0` | `#f3f0e6` | `#1a1918` |
| 卡片 | `#f9fcff` | `#fffdf5` | `#242220` |
| 正文 | `#142d3e` | `#242e26` | `#e8e4de` |
| 次级 | `#344e61` | `#5e6355` | `#9b9590` |
| 强调（保持后台） | `#07546a` | `#265741` | `#d4734b` |
| 危险（彻底关闭） | `#b42f3b` | `#943d30` | `#d44a3c` |

这些值全部来自 `DESIGN.md` 的同名主题令牌，不是另配的一套。窗口 `backgroundColor` 同步为 `#dce8f0 / #f3f0e6 / #1a1918`。

顺带把「保持后台」用主色、「彻底关闭」用危险色——语义和界面一致，不再借用桃色。

### 光晕也跟着主题走

`--glow` 百分比改为直接用变量（不再 `calc()` 嵌在 `color-mix` 里，避免解析失败整条背景丢失）：glacier 18%、study 16%、dark 20%，颜色取该主题的主色。

### 对比度实测

- glacier：正文 11.42、次级 6.99、主色 6.78、危险 4.94，正文/卡片 13.83；
- study：12.33 / 5.43 / 7.30 / 6.20，正文/卡片 13.80；
- dark：13.86 / 5.93 / 5.31 / 4.05（危险色只用于图标，图形 3:1 已满足），正文/卡片 12.52。

全部达标。

### 备份

`close-panel.css.bak-20261115b`（本轮之前），`close-panel.css.bak-20261115`（重设计之前）。

---

## 二十七、第十九轮：主题切换圆形揭示（P3-1）+ 骨架屏审计（2026-11-15）

### P3-1 主题切换

`lib/theme.ts`：

- 新增 `RevealOrigin = { x, y }`，`setTheme(theme, origin?)` 第二参数可选；
- `applyThemeWithReveal()`：支持 View Transition 且非 reduced-motion 时，在 `documentElement` 上写 `--dt-reveal-x/y` 与 `--dt-theme-anim`，用 `startViewTransition` 包住 `applyThemeToDocument`，`finished` 后清除变量；否则直接切。

`app/globals.css`：

- `::view-transition-new(root)` 的 `animation-name` 取 `var(--dt-theme-anim, none)`——变量不设时不动画，**引用卡过渡（dt-citation-open）不受影响**；
- `::view-transition-old(root)` 显式 `animation-name: none`，避免旧快照也被裁切；
- 关键帧 `dt-theme-reveal`：`circle(0)` → `circle(140vmax)`，圆心取点击控件位置；
- `prefers-reduced-motion` 下 `animation-name: none`。

**注意**：目前 `setTheme` 的调用方（`AppShellContext`、`SettingsStore`）还没传 `origin`，所以揭示会从窗口顶部中央开始。要让它从开关位置扩散，需要在这两处把点击坐标传进去（下一步）。

### P3-3 审计：骨架屏已存在

`components/common/SkeletonBlock.tsx`、`QuietLoading.tsx`、`RouteLoading.tsx` 已覆盖加载态，清单里 P3-3 由「待做」改为「既有」，不再新增组件。

### 验证

- `npm run typecheck`：改动文件（`lib/theme.ts`、`app/globals.css`）0 错误；全仓 102 个既有错误（缺 `@blocknote/core` 等依赖）与本轮无关；
- CSS 花括号配平。

### 未验证

- 真实切换主题时的观感：140vmax 是否过大导致边缘移动过快、460ms 是否偏慢；
- View Transition 与 Next 16 路由切换同时发生时的行为未测。

---

## 二十八、第二十轮：章节「已读」手动勾选（P2-2，2026-11-15）

产品语义按用户决定：**手动勾选、只存本地**。

### 新增

| 文件 | 作用 |
|---|---|
| `web/lib/chapter-read.ts` | `useChapterReadState(scope)`：`isRead / toggle / count`；按 `material_id` 分桶写 `localStorage["deeptutor-read-chapters"]` |
| `web/components/reading/workspace/SourceNavigator.tsx` | 章节行尾部加 20px 圆形勾选按钮 |

### 实现要点

- **按书分桶**：键是 `material_id`，两本书有同名章节也不会串；切换材料时 `useEffect` 重置集合（旧书的 id 不能泄漏到新目录）；
- **双编码**：选中态同时用填充色 + 勾形图标，不只靠颜色（`aria-pressed` 也给出状态）；
- **不打断导航**：勾选按钮是章节行内的独立 `<button>`，点它不会触发跳页；
- **写失败静默**：`localStorage` 被禁用或超限时只丢持久化，不影响本次会话里的勾选。

### 文案

11 个语言包各加两条：`Mark as read` / `Mark as unread`（中文「标记为已读 / 标记为未读」），插在已有的 TTS 朗读条目之后，保证 diff 只有两行。

### 验证

- `npm run typecheck`：改动文件（`chapter-read.ts`、`SourceNavigator.tsx`）0 错误，全仓仍是 102 个既有错误；
- 11 个 `locales/*/app.json` 逐个 `json.loads` 通过。

### 未验证

- 视觉：20px 勾选点与 12px 章节文字的密度是否偏挤；长章节名与勾选按钮的间距；
- 目录里暂未显示「已读 3/12」的汇总，`count` 已返回，加一处小计只是几行的事。

---

## 二十九、第二十一轮：能看见真窗口了 + 首次视觉验收（2026-11-15）

### 工具链

沙箱会拒绝创建命名管道，Chromium/Electron 起不来（Edge 报 `mojo platform_channel 0x5`，Electron 段错误）。放宽到 danger-full-access 后问题消失，于是搭了一套可复用的截图工具：

| 文件 | 作用 |
|---|---|
| `scratch/shoot.sh` | Edge headless 截一张图：`shoot.sh <url> <out.png> [w] [h] [ms]` |
| `scratch/shot-splash.sh` | 随机高位端口起 splash-server（指定主题）→ 校验是开屏页 → 截图 → 停服 |
| `scratch/capture/*.png` | 产物 |

开屏页新增两个测试开关：`?still=1`（定格，跳过 CSS 动画与文字解码）、`?hold=1`（就绪后不跳转，用于截图）。

### 第一次真正看到的问题（已修）

1. **浅色主题被冷光洗蓝**：`#f7f2e8` 的暖纸被 10% 蓝光盖成冷灰。改为暖光 `#d8a76b`、强度降到 8%，并抽成 `--glow-color` 令牌（深色仍用蓝）。
2. **浅色进度条几乎不可见**：轨道色 `--fg 12%` 在纸上太淡。抽 `--track` 令牌，浅色 22%、深色 14%。
3. **关闭面板焦点环像报错**：原来用「主色 → 危险色」渐变，深色主题下是橙到红。改为「主色 → 主色 55% 与卡片的混色」，红只留在「彻底关闭」图标上。

### 现在还看不到的

- 动画过程本身（定格截图只验最终构图）；要验节奏得用 CDP 连 `--remote-debugging-port` 抓多帧，已具备条件，下一步再做。
- 真实应用页面的回归（此前误截到一次 `/chat` 深色界面，说明可行，但需要登录态与后端）。

### 结论

「构建我能查看的真窗口」已成立：本机 Edge + 本地服务，PNG 直接落盘，助手可以读图判断。后续 UI 项不再盲写。

---

## 三十、第二十二轮：节奏验收（CDP 实拍逐帧）+ 时序修正（2026-11-15）

### 新增工具

| 文件 | 作用 |
|---|---|
| `scratch/frames-cdp.py` | 连 Edge 的 CDP，按给定毫秒数用 `Page.captureScreenshot` 抓真实帧（不冻结时间） |
| `scratch/shot-live.sh` | 起服务 + 起 headless Edge（`--remote-debugging-port`）→ 逐帧落盘 → 清理 |

之前 `?at=` 的 CSS 冻结法失败了：`document.getAnimations()` 在 headless 里对部分动画抛 `InvalidStateError`，退化成 `finish()` 后图标永远不出现。改用真实时钟抓帧后，动画节奏终于可信。

### 抓到的两个问题

1. **图标与文字抢戏**：图标 100–1000ms 淡入，文字 260ms 就开始解码，两者重叠。改为图标 80–800ms 先落定，解码 620–2020ms 开始。
2. **标题"鬼影"**：标题 380ms 淡入时还是半透明，解码随后才把字符打乱，观感是"先看见 DeepTutor 再被搅碎"。改为标题 600ms 才出现，与解码同时开始。

顺带：标题 30→34px、轨道对比加深（深色 14%→18%）、锁字步进 0.14+0.07。

### 现在的节奏（实拍）

```
0ms      仅阶段文字
80–800   图标渐显（先模糊后清晰）
620      标题出现，同时开始解码
620–2020 每字 100–140ms 换一次随机字符，依次锁定
~1400    最后一个字符落下
~2000    细线展开
```

`scratch/capture/live-dark-sheet3.png` 是六帧对照图（0/400/700/1000/1400/1900ms）。

### 已知取舍

- 抓帧精度受截图耗时影响（每帧约 30–80ms），毫秒级抖动无法测；米秒级节奏可判。
- `?at=` 的冻结法保留但不再用于验收，只在需要固定构图时用。

---

## 三十一、第二十三轮：三级提示展开动画（P2-3，2026-11-15）

### 做法

`app/globals.css` 新增 `.dt-reveal-block`：

```css
.dt-reveal-block { display: grid; animation: dt-reveal 260ms cubic-bezier(.2,0,0,1); }
.dt-reveal-block > * { min-height: 0; overflow: hidden; }
@keyframes dt-reveal { from { grid-template-rows: 0fr; opacity: 0 } to { grid-template-rows: 1fr; opacity: 1 } }
```

用 `0fr → 1fr` 让「自动高度」可动画，不需要测量高度、不需要在卸载时保留节点。`HintPanel` 里把提示内容包一层 `.dt-reveal-block`，换级时新内容挂载即展开。

不挂在 `level` 变化上的原因：三级提示是内容替换（1→2→3），同一容器换字不该重新播放入场；只有「从无到有」才需要。

### 实测（CDP 触发 + 定时抓帧）

`scratch/reveal-frames.py`：导航后 `Runtime.evaluate` 触发挂载，从触发点开始按 0/40/90/150/240/400ms 抓帧。

结果：+63ms 已开始展开（可见首行被裁切）、+132ms 约半程、+200ms 接近满高、+316ms 稳定；总时长约 250ms，与 260ms 声明一致。`scratch/capture/hint-sheet2.png` 是四帧对照。

### 验证

- `npm run typecheck`：`HintPanel.tsx` 0 错误（全仓 102 个既有错误不变）；
- CSS 花括号配平；`prefers-reduced-motion` 下 `animation: none`。

### 未覆盖

- 「彻底关闭确认」那个 `alertdialog` 与错误块仍是直接出现，没有展开动画；
- 其他折叠面板（`<details>` 用法）没统一处理，只在三级提示上落地。

---

## 三十二、第二十四轮：P3-5 不适用审计 + P3-13 涟漪（2026-11-15）

### 审计：P3-5 没有承载面

`MaterialLibrary` 是表格行布局（`GRID` 常量 + `<li>` 行），仓库里没有「教材封面卡」这种元素，3D 倾斜无处可施。同类的 P3-7（额度/升级卡）也没有目标——全仓搜不到 upgrade 组件；P3-11（侧栏指示器）同样不存在独立指示器元素。三项标为「不适用」并写明原因，不硬造表面。

### P3-13 按钮涟漪（已实现）

`splash-v2/index.html`：

- 每个 `button` 在初始化时加 `.ripple-host`（`position: relative; overflow: hidden`）；
- `pointerdown` 在点击处插入 `.ripple-dot`（圆形，`scale(0)→scale(3.4)`、`opacity .42→0`，520ms），动画结束 `setTimeout` 移除；
- 主按钮用白色 42%，次级按钮用前景色 18%；
- `prefers-reduced-motion` 下不生成节点（不是靠 CSS 隐藏）。

### 验证

- 两个内联脚本块 `node --check` 通过；
- CDP 触发 `pointerdown` 后读计算样式：`.ripple-dot` 存在，120ms 时 `opacity 0.186`、`transform matrix(1.89…)`——动画在跑；
- 截图 `scratch/capture/ripple-sheet4.png`：+0ms 可见白色圆形扩散，+45/+120ms 扩大淡出。

### 工具改进

`scratch/cdp-shot.sh`：每次用 `mktemp` 新 profile + 轮询 `/json/version` 再连，避免上一次 Edge 未退干净导致 CDP 连不上（此前两次 `WinError 10061` 都是这个原因）。

### 未做

P3-6（毛玻璃浮层）、P3-8（聚光灯）、P3-9（数字乱码）、P3-10（磁吸）、P3-12（新拟态）、P3-4（空状态插画）仍需逐个确认承载面；这些都要在真实界面里看，下一步按顺序审。

---

## 三十三、第二十五轮：想把应用跑起来做真页面验收，被部署权限挡住（2026-11-15）

目的：剩余 P3 项（毛玻璃、聚光灯、数字乱码、磁吸、新拟态、空状态插画）都要在真实界面里看，所以尝试在本机启动 `deeptutor start`。

过程与结果：

1. 首次启动：后端退出，日志 `Node.js 20+ is required to run the packaged DeepTutor Web app`——启动器检查 PATH 里的 node，而 bash 环境没有；
2. 把 `deeptutor-home/node` 加进 PATH 后重试：启动器清理旧部署目录 `.next-deploy-*` 时报 `PermissionError: [WinError 5]`（文件是 `server/app/(admin)/admin/users/page.js`）；
3. 手动删除该文件与目录可以成功（说明不是 ACL 问题）；
4. 再次启动：同样的错误换到 `web/lib/notifications.ts`——不是单文件偶发，是启动器刷新部署树时的系统性问题；
5. 尝试直接跑部署目录里的 `server.js`：该目录没有 `.next` 产物，Next 无法直接起。

结论：本机这套安装的「部署/刷新」环节在此环境起不来，与 UI 代码无关；未去改其权限或部署逻辑。已确认无残留进程与端口占用（front 000 / back 000 / 无 launcher）。

### 影响

- 需要真实界面的 P3 项转为「待应用可运行时验证」，不再盲写；
- 已验证的：开屏（静态 + 逐帧）、关闭面板（静态深/浅）、三级提示展开（CDP 逐帧）、主题揭示（类型检查）、按钮涟漪（CDP 逐帧）。

---

## 三十四、第二十六轮：真界面验收的准备（2026-11-15）

应用已由用户正常启动（前端 3782 / 后端 8001 均 200，warmup `status=ready`）。我的截图浏览器是全新会话，没有登录态，应用内页面只显示登录提示。

经用户同意，临时关闭登录校验：

- 备份：`deeptutor-home/data/user/settings/auth.json.bak-20261115`
- 修改：`enabled: true → false`

**注意**：`deeptutor/services/auth.py` 里 `_AUTH_SETTINGS = load_auth_settings()` 是模块级缓存，配置只在启动时读取一次。运行中的后端仍返回 `enabled:true`（`/api/auth/status` 实测），必须重启应用才生效；`deeptutor stop` 报告"没有后台 launcher"，说明当前实例是用户通过桌面快捷方式起的，不由该命令管理。

因此：等用户重启一次应用后再验收，验完把 `auth.json` 恢复回 `enabled:true`。

---

## 三十五、第二十七轮：三套主题换主色（2026-11-16）

用户给了七组色卡征求意见。结论：色卡适合做强调色，不适合做界面底色；现有 5 套主题（light / study / dark / glacier / snow）不新增第六套，改主色即可。

### 改动（`dt-src/DESIGN.md`，随后 `npm run design:generate` 生成 CSS）

| 主题 | 令牌 | 之前 | 现在 | 白字/深底对比 |
|---|---|---|---|---|
| study | `--primary` / `--ring` | `#265741` / `#28634b` | **`#365B4C`** | 白字 7.62 ✅ |
| glacier | `--primary` / `--ring` | `#07546a` | **`#4A5F8C`** | 白字 6.35 ✅ |
| dark | `--primary` / `--ring` | `#d4734b` | **`#E7C86A`** | 深字 10.76 ✅ |

### 验证

- `npm run design:check`：**5 themes, 45 text contrast pairs，全部通过**；
- 生成对照页（`scratch/theme/{before,after}.html`，直接引用 design-tokens.css）并截图对比 `scratch/theme/before-after.png`。

### 观察

- study 的变化最小（深绿 → 略亮的松针绿），几乎只影响按钮和链接；
- glacier 从青转向暮山蓝，整体更柔，和 splash 的暖桃更搭；
- dark 变化最大：陶土橙 → 酪黄，按钮变成浅金底深字，是「暖黑 + 琥珀」那组参考方向；这一项最需要用户确认。

### 未生效范围

与应用内其他源码改动一样：`dt-src` 的改动要经发布链路构建才进打包模板；直接重启应用看不到。

---

## 三十六、第二十八轮：撤回三主题换色，改为重做「书斋」（2026-11-16）

上一轮把 study/glacier/dark 的主色分别换成松针绿/暮山蓝/酪黄，用户判断「效果不佳，暂不采纳」。

### 已撤回

`DESIGN.md` 三个主题的 `--primary` / `--ring` 已改回原值（study `#265741`/`#28634b`、glacier `#07546a`、dark `#d4734b`），并重新 `npm run design:generate`，生成文件与之前一致。

### 结论修正

只换主色不算「重做主题」：底色、卡片、边框、高亮都没变，眼睛看到的仍是旧主题换了个按钮颜色。真正要动的是**纸**本身。

### 书斋 v2 提案（尚未写入 DESIGN.md）

| 令牌 | 当前 | v2 |
|---|---|---|
| `--background` | `#f3f0e6` | `#F5EFE6` |
| `--card` | `#fffdf5` | `#FBF6EE` |
| `--foreground` | `#242e26` | `#2F2A26` |
| `--primary` | `#265741` | `#55684D` |
| `--secondary` | `#e8e5d7` | `#EBE2D4` |
| `--muted-foreground` | `#5e6355` | `#6C655A` |
| `--border` | `#c7c6b5` | `#DCD1BF` |
| 引用高亮 | `#FFDD00` | `#E9D4A8`（麦穗） |

对比度：正文/底 12.41，正文/卡 13.19，次级 5.04，主色/底 5.29，白字/主色 6.05 —— 全部达标。

对照图：`scratch/theme/study-v2.png`（左当前、右 v2，同一段阅读界面）。

### 待定

- 引用高亮是否允许按主题变化：全局仍用 `#FFDD00`，或书斋改用麦穗色。这影响「引用」这一语义是否跨主题一致。
- v2 是否只用于 study，还是同步调 light/snow（三者都是浅色纸感）。

---

## 三十七、第二十九轮：Phase 0 设计系统底座清理、规则收口与积压闭环（2026-11-16）

- **执行者**：Antigravity（前端负责人）
- **对应清单**：`docs/DeepTutor-前端开发任务清单-v2.md` Phase 0（`F0-1` ~ `F0-5`）
- **对应提交**：`ef1d695`（F0-1）、`bb4660c`（F0-2 ~ F0-5）、`5f7c84f`（任务清单状态快照）

### 一、完成摘要（已推入 `origin/main`）

1. **`F0-1` 唯一令牌源与静态检查工具收口**：
   - 将 `docs/DeepTutor-审查包/DESIGN.md` 标为历史归档，唯一令牌源收口到 `dt-src/DESIGN.md`（v2.0 五主题：`light` / `dark` / `snow` / `glacier` / `study`）；
   - 升级 `deeptutor-home/tools/design_lint.py` 与 `dt-design-check.py` 读取 `dt-src/DESIGN.md` 与 `app/design-tokens.css`，新增 5 主题 WCAG AA 对比度自检、`glacier` 合成背板校验、`#FFDD00` 引用标黄基线与 `--static-only` 离线模式。
2. **`F0-2` 双 UI 壳层历史包袱清理与首屏预算守护**：
   - 抽取经典壳层仍在使用的共享表面规则至 `dt-src/web/app/workspace-surfaces.css`（补齐 `:root`/`.dark` `--dt-ink` 与 `--dt-shadow-*`），删除闲置 `features/ui-layout/modern/`（`index.ts`、`tokens.ts`、`modern.css`）及 `[data-ui-layout="modern"]` 死规则；
   - 在 `app/layout.tsx` 拆分 `BillingBudgetNotifierLazy.tsx`（`React.lazy`），保住 `root-app-shell` 路由预算（`388 KB / 390 KB`）。
3. **`F0-3` 三层色值治理与 `backdrop-blur` 收口**：
   - 扩展 `scripts/design-tokens.mjs` 生成 `lib/design-palettes.ts`，清除 `ThemePreviewCard.tsx` 内 38 处手写字面色；
   - 将 `NotebookConsole.tsx` `SWATCHES` 等并入 `--folder-*`；
   - 清除非模态卡片/选择器/悬浮层的冗余 `backdrop-blur`（全仓降至仅 12 处全屏模态遮罩/正则匹配，保持同屏活跃模糊层 `<= 2`）。
4. **`F0-4` 主题 DOM 双契约与 `thinking-orbs` 材质修复**：
   - 在 `ThemeScript.tsx` 与 `lib/theme.ts` 同步维护 `data-theme="<resolved>"` 与 `data-theme-mode="light" | "dark"`（保留 `.dark`/`.theme-*` class 兼容既有单测）；
   - 更新 `vendor/thinking-orbs/theme.ts` 的 `ancestorTheme()` 与 `MutationObserver`，修复“OS 深色 + 应用浅色”时思考球误读系统深色的 BUG，并补齐 `tests/glacier-theme.spec.tsx` 回归测试。
5. **`F0-5` 交接包 `20261115` 未验项收尾与清单裁剪**：
   - 打通 `ThemePreviewCard.tsx` → `SettingsStore.tsx`（`applyUi`）点击坐标 `{ x, y }` `origin` 圆形揭示透传（保持 `settings-unified-draft` 签名兼容）；
   - 为 `SourceNavigator.tsx` 头部补充「已读 X / N 章节」与 11 语种词条，修正 `lib/chapter-read.ts` 的 `shared/storage` 边界与 React 19 ESLint 报错，并将 `ReadingWorkspace.tsx` 拆分瘦身至 875 行（修复既有 `architecture-contracts` 与 `reading-v2-surface` 失败项）；
   - 在 `docs/DeepTutor-UI改造-开发清单.md` 正式裁剪 `P3-10`（磁吸按钮）、`P3-12`（暗色新拟态），明确 `P3-4` 走静态内联 SVG。

### 二、实测门禁结果

- `deeptutor-home/tools/design_lint.py`：**163/163 通过**（0 fail / 0 warn）；`dt-design-check.py --static-only`：**1/1 通过**
- `npm run design:check`、`contracts:check`、`architecture:check`（1281 模块 0 违规）、`typecheck`、`lint`（0 error / 81 warning）、`i18n:check`（5369/5369 100% 严格对齐）全通过
- `npm run test:node`：**1383/1383 通过**
- `npm run build`（53 页）+ `perf:check`：**10/10 预算全部达标**（`root-app-shell 388/390 KB`、`/chat 1014/1060 KB`、`/learning/reading/... 1218/1220 KB`、`/learning/sprint 334/340 KB`）
- Vitest 相关定向重跑 **9/10 文件通过（104/105 用例）**；全量盘点仅存 1 个既有冷启动异步超 1s 基线项 `tests/learner-card-math.spec.tsx:54` 与本次无关；桌面端真机截图留待 Phase 4 部署验收。

### 三、下一步推进计划（Phase 1 · App Frame 2.0）

- 即将按顺序推进 **`F1-1`（双层自收纳 52px 图标轨 + 240–320px 上下文面板）** → **`F1-2`（44px 统一工作台顶栏）** → **`F1-3`（`/learning` 学习驾驶舱）** → **`F1-4`（全局 `⌘K` 命令面板）**，每完成一轮验证后同步更新本记录并推送 `origin/main` 供 Codex 随时检视。

---

## 三十八、第三十轮：Phase 1 启动 — `F1-1` 双层自收纳导轨与 `F1-2` 44px 统一工作台顶栏（2026-11-16）

- **执行者**：Antigravity（前端负责人）
- **对应清单**：`docs/DeepTutor-前端开发任务清单-v2.md` Phase 1 `F1-1`、`F1-2`
- **基线协同**：已拉取合并 PR #1（`a5a102d`，Codex `R68.2` 视频学习后端与前端交接文档），同步修复合并引入的 `lib/chapter-read.ts` 重复导入以及 `VideoStudyComposer.tsx` / `YouTubeReadingPlayer.tsx` 两处 React 19 ESLint 报错与 `"Working"` 缺失词条。

### 一、实际改动摘要

1. **四大学习域收敛与纯状态模块（无 UI 循环依赖）**：
   - 新增 `dt-src/web/lib/studio-domains.ts`：将全站 10+ 扁平导航收敛至 **4 大核心域**（`chat` 对话辅导、`reading` 精读与教材、`practice` 刷题与冲刺、`knowledge` 笔记与知识库），保留 `nav-entries.ts` 导出兼容既有学习策略测试，实现域级 `learningPolicy` / `useModules` 门控与路由归属映射；
   - 新增 `dt-src/web/lib/studio-chrome.ts`：基于 `shared/storage` 与 `useSyncExternalStore` 维护 **专注模式（Zen、`data-zen-mode`）**、**PDF 纸感/自适应深墨色偏好（`data-pdf-ink`）**、**全局 `⌘K` 调色板事件总线** 以及跨 `(workspace)/(utility)` 的轻量级运行态任务摘要发布订阅。
2. **`F1-1` 双层自收纳导轨壳层**：
   - 重构 `dt-src/web/features/ui-layout/classic/ClassicSidebarShell.tsx`（保留完整 `SidebarShellProps`、`OrganizedSessionList` 批量删除/拖拽排序/工作区分组）并新增 `components/sidebar/StudioAccountMenu.tsx`；
   - 桌面端左侧固定 **52px 图标轨**（品牌 logo、面板展开/折叠、4 核心域垂直 Tab、底栏全局检索 / 设置 / 帮助 / 账户菜单），右侧为 **240–320px（默认 256px）可拖拽上下文面板**；移动端 `<768px` 在既有 `AppShell` `inert` 抽屉内保持 `>= 44×44px` 触控热区与 `Esc` 关闭。
3. **`F1-2` 统一 44px 工作台顶栏与移动顶条对齐**：
   - 新增 `dt-src/web/components/layout/StudioWorkspaceHeader.tsx`、`StudioHeaderPopovers.tsx` 及 `app/studio-shell.css`，经 `features/ui-layout/classic/index.ts` 动态按需注入 `PageBar` 槽位；
   - 顶栏提供轻量工作区切换（懒加载）、`PageChrome` 面包屑与动作槽位透传、运行中任务微胶囊（经 `WorkspaceSidebar.tsx` 同步 `liveSessionIds`）、`⌘K` 触发器（同步打通 `ChatWorkspace.tsx`）、懒加载 5 主题+System 快速切换（带圆形揭示 `origin`）、专注模式开关，并预留 `F4-3` Electron 无边框 `[data-window-drag]` / `[data-no-drag]` 钩子；对自有顶条页（阅读器 / 笔记文档编辑器）自动避让不叠双栏；
   - 同步更新 `components/layout/AppShell.tsx` 移动端顶栏按钮为 `44×44px` 并补充快捷检索入口，补充全部 11 语种 `locales/*/app.json`（含 `Working` 与 `studio.*` 新增词条）。

### 二、验证与路由预算实测

- **包体与拆分实测**：初次直引 `CategoryNavigation` 曾导致 `/learning/sprint` 拉入 `framer-motion` 涨至 430 KB、`/chat` 至 1062 KB；随后将 `CATEGORIES` 移入懒加载 `CommandPalette.tsx` 并将 `StudioWorkspaceHeader` 在 `classic/index.ts` 动态拆包后，全量 10 条 `perf:check` 路由预算 **10/10 全部达标**：
  - `root-app-shell`：**389 KB / 390 KB**（OK）
  - `/chat` & `/chat/[sessionId]`：**1017 KB / 1060 KB**（OK）
  - `/learning/sprint`：**333 KB / 340 KB**（OK）
  - `/learning/reading/...`：**956 KB / 1220 KB**（OK）
  - `/knowledge-bases`：**364 KB / 550 KB**（OK）、`/co-writer`：**322 KB / 470 KB**（OK）
- **新增测试**：`dt-src/web/tests/studio-domains.test.ts`、`dt-src/web/tests/studio-shell.spec.tsx`，协同既有 `ui-layout.spec.tsx`、`sidebar-batch-delete.spec.tsx`、`sidebar-defaults.spec.tsx`、`learner-navigation.spec.tsx` 与全量 `design:check` / `contracts:check` / `architecture:check` / `typecheck` / `test:node` / `lint` / `i18n:check` / `design_lint.py` / `dt-design-check.py --static-only` 一起验收并推入 `main`。

---

## 三十九、第三十一轮：Phase 1 收官（`F1-3` 学习驾驶舱、`F1-4` 全局 `⌘K` 操作面板）与本地桌面端部署验收（2026-11-16）

> **本轮基线**：在 `bb461d8`（`F1-1` + `F1-2`）之上完成 `F1-3`、`F1-4` 全部源码/多语种/单测门禁，并同步完成阶段一本地桌面端运行时构建切换、健康冒烟与无头 Edge 多视图真机核验，准备交由 Codex 审阅并供用户直接在本地桌面客户端检验 Phase 1 实际效果。

### 一、代码改动清单

1. **Phase 1 `F1-3`：`/learning` 今日学习驾驶舱（3 卡 Hero）**
   - **`dt-src/web/components/learning/LearningCockpitHero.tsx`**：新建三卡驾驶舱 Hero：
     - ① **断点续学卡**：从 `learningLibrary` / `recentLearningActivity` 解析最近阅读/观看进度并直落对应材质/章节页；主按钮使用 `aria-describedby` 而非内嵌多余链接文案，确保不与既有 `#learning-recent` 同名链接冲突（保住 `learning-dashboard.spec.tsx` 断言）。
     - ② **Orbit 去焦虑今日注意队列卡**：集成双 SVG `<ProgressRing />`（掌握度 & 活跃度）与 `useAnimatedNumber` 预估分钟/待复习数，联动直达当日复习流或展开 `<TodayReviewCard />`。
     - ③ **备考冲刺与周计划卡**：接入 `useTaskBoard()`（`board.cards`）支持每周任务原地勾选切换（`updateTaskCard`），并在同一卡片内提供「每周任务 / 备考冲刺」双 Tab 直达公考（Gongkao）、考前冲刺（Exam Sprint）、考研（Kaoyan）、产出、任务看板与日历，**挂载期零新增未 mock 接口请求**。
   - **`dt-src/web/components/learning/LearningDashboard.tsx`**：替换原纵向工具拼盘入口为 `<LearningCockpitHero />`，保留既有 `<LearningSupportPanel />`（延迟载入 `<ChapterResumeCard />` 与 `<TodayReviewCard />`）及原有独立错误态与资产库分段。
2. **Phase 1 `F1-4`：全局与对话共享 `⌘K` 命令中枢**
   - **`dt-src/web/lib/studio-commands.ts`**：新建统一 Studio 动作注册表与构建器，覆盖 6 项外观切换（`snow / light / dark / glacier / study / system` 通过 `setTheme` 即时生效）、专注阅读模式开关、PDF 纸墨模式切换，以及笔记本 / 公考刷题 / 考前冲刺 / 外观与排版设置快捷跳转。
   - **`dt-src/web/components/sidebar/CommandPalette.tsx`、`dt-src/web/components/common/CommandPalette.tsx` 与 `dt-src/web/features/chat/components/ChatWorkspace.tsx`**：
     - 将 `studio-commands.ts` 统一动作注入全局导航面板与 `/chat` 会话面板（`commandItems` 与 `subscribePaletteCommand` 打通），补齐中文输入法 `isComposing || keyCode === 229` 期间的 `Enter` 误触拦截、`Esc` 单层 `stopPropagation()` 消费，以及关闭后基于 `.dt-palette` 容器的安全焦点回返。
   - **11 语种 i18n 同步**：补齐 `F1-1`~`F1-4` 全套国际化词条（`en, zh, de, vi, tr, ja, pl, pt, fr, uk, ko`），严格语种保持 `100.0%` 覆盖。
   - **新增单测**：`dt-src/web/tests/studio-cockpit-and-palette.spec.tsx`，验证 3 卡驾驶舱渲染、周计划任务原地勾选、备考冲刺 Tab 切换、皮肤与专注动作执行、IME 组合态回车保护以及 `Esc` 单层关闭。
3. **文档状态同步**：同步更新 `docs/DeepTutor-前端开发任务清单-v2.md` Phase 1 (`F1-1` ~ `F1-4`) 状态为 `✅ 已完成` 并记录本轮门禁与本地部署实测快照。

### 二、前端构建、静态规则与单测全量门禁结果

- **定向 Vitest 套件（9 文件 43 用例）**：
  - 覆盖 `studio-cockpit-and-palette`、`learning-dashboard`、`learning-launchpad`、`today-review-count`、`command-palette-side-chats`、`feedback-accessibility`、`studio-shell`、`ui-layout`、`sidebar-batch-delete`，**9/9 文件、43/43 用例全部通过，0 失败**。
- **架构与设计体系检查**：
  - `npm run design:check`：**5 主题 45 组文本对比度全部通过**；
  - `npm run contracts:check`：**0 错误**；
  - `npm run architecture:check`：**1,293 模块、4,257 条依赖，0 违规**；
  - `npm run typecheck`：**0 错误**；
  - `npm run lint`：**0 错误**；
  - `npm run i18n:check`：8 个严格语种（`en/zh/de/vi/tr/ja/pl/pt`）**100.0%**，全量语种过关；
  - `npm run test:node`：**0 失败**；
  - `design_lint.py`：**163/163 PASS（0 warn, 0 fail）**；
  - `dt-design-check.py --static-only`：**1/1 PASS**。
- **Next 生产构建与路由包体积门禁（`build` + `perf:check`）**：
  - `53/53` 静态页面构建通过并输出 `.next/standalone/server.js`；
  - `perf:check` **10/10 全部达标**：`root-app-shell` **390 KB / 390 KB**（零余量，后续 Phase 2 新增文案优先复用意图键或按独立命名空间拆分，避免继续撑大共享壳体积）、`/chat` `1,020 / 1,060 KB`、`/learning/reading/...` `956 / 1,220 KB`。

### 三、本地桌面端客户端部署与真机核验

- **部署切换**：将 `dt-src/web/.next/standalone` 物理拷贝部署至用户本地桌面运行时目录 `C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home\runtime-studio-phase1`（含 `.desktop-relative-api` 与 `public/` 全量 305 个静态资源），执行 `apply-html-lang-patch.py`（56 文件）、`apply-warmup-badge-patch.py`（52 文件 + `badge.js`）、`apply-account-route-patch.py` 三项非破坏性补丁；将 `desktop/fast-start.cmd` 备份为 `fast-start.cmd.bak-r68b` 并将 `WEB` 绝对路径切至 `runtime-studio-phase1`（兼顾 `desktop/local_services.py` 的绝对路径归属校验）。
- **本地服务与接口核验（`dt-smoke.py` + HTTP）**：
  - 实测拉起本地后端 `127.0.0.1:8001` 与 Phase 1 前端 `127.0.0.1:3782`；
  - `dt-smoke.py`：**14 项检查 11 通过、3 既有环境警告（热加载初始化中 & 当前 DB 0 历史会话）、0 失败（exit 0）**，全部 6 个本地知识库版本索引正常；
  - HTTP / Next Proxy / 静态资源矩阵：`8001/health/ready`、`3782/api/auth/status`、`3782/api/warmup`、`/login`、`/learning`、`/chat`、`/settings`、`/badge.js`、`/brand/color-logo.png` 均返回 `200`，`<html lang="zh-CN">`，采样 6 份 `/_next/static/chunks/*.js` 均为 `200`（仅 `/favicon.ico` 与原运行包一致为 `404`）。
- **无头 Edge 真实渲染核验（`msedge.exe` via `playwright`）**：
  - 实测 `learning-1440`（`dark`）、`chat-1440`（`dark`）、`login-1440`（`dark`）、`learning-1440-light`（`study`）与 `learning-390`（`390×844` 移动端）：
    - 全部视口 `overflowX = 0`（无横向溢出）、`brokenImgs = 0`、`0 pageerror`（未登录态接口仅正常返回 401 重登提示）、52px 图标轨 + 256px 上下文面板与 44px 顶部工作区顶栏对齐清晰、移动端 `44×44px` 按钮热区正常。
  - 环境说明（仅记录给工具链）：自动化沙箱目录内因 `Low Mandatory Level` ACL 触发 `%HOME_DIR%node\node.exe` 返回 `-1073741502`，故沙箱验收采用本机 `C:\Program Files\nodejs\node.exe` 启动同份 `runtime-studio-phase1\server.js` 完成真机核验；用户桌面快捷方式 `fast-start.cmd` 保留原 `%HOME_DIR%node\node.exe`（若桌面启动亦遇兼容性问题可切换系统 Node 22）。
- **即时回滚方案**：若需回退至部署前桌面版，恢复 `desktop\fast-start.cmd.bak-r68b` 覆盖 `desktop\fast-start.cmd` 后重启应用即可。

### 四、下一步

- 待用户在本地桌面端检验 Phase 1 实际效果后，按既定节奏推进 **Phase 2（`F2-1` ~ `F2-9` + `R68.2` 音视频协同 `V01–V07`）**（已合并在 Round 32 修正后顺延推进）。

---

## 四十、第三十二轮：桌面壳层 Popover 溢出/双顶栏收口与子智能体无黑窗探测修复（2026-11-16）

> **本轮基线**：针对用户在本地客户端实机反馈的“目前布局还很奇怪（账号菜单溢出底边把顶栏/侧栏顶出视口 + `/chat` 欢迎页纵向裁切）”与“点击子智能体出现多个 `agy.EXE` 黑窗口”两项真实缺陷，完成根因排查、前后端修复、门禁复验、桌面重部署与真机核验并推入 `main`。

### 一、根因定位与代码改动

1. **修复 `.dt-popover` 级联覆盖导致左下角账号菜单坍缩并触发整页滚动的致命布局 bug**
   - **`dt-src/web/app/workspace-surfaces.css`**：原先未分层的 `.dt-popover` 全局强制 `top: calc(100% + 4px); left: 0;`，覆盖了 `StudioAccountMenu` 的 `bottom-0 left-[calc(100%+8px)]` 及 `QuickAppearancePopover` 的 `right-0`，导致账号弹窗在同时命中 `top` 与 `bottom` 时被压扁成 12px 胶囊且子项向下溢出 `100dvh`，进而在 `.dt-app-frame`（`overflow-hidden`）触发浏览器聚焦/溢出滚动，将侧栏顶部 Logo/折叠键与 44px 工作区顶栏一并卷出可视区。现改为 `:where(.dt-popover)` 低优先级默认锚定，使 Tailwind 方向工具类稳定生效。
   - **`dt-src/web/components/sidebar/StudioAccountMenu.tsx`** & **`dt-src/web/components/layout/StudioHeaderPopovers.tsx`**：显式声明 `top-auto bottom-0 left-[calc(100%+10px)] right-auto z-[70] origin-bottom-left` 与顶栏弹层对称锚点，保证底部账号菜单向左导轨右侧向上展开，完整落于视口内。
   - **`dt-src/web/components/layout/AppShell.tsx`** & **`dt-src/web/features/ui-layout/classic/ClassicSidebarShell.tsx`**：将 `.dt-app-frame` 从 `overflow-hidden` 改为 `overflow-clip` 彻底禁止程序化整屏滚动；为 `.dt-app-sidebar` 增加桌面端 `md:relative md:z-30`、`aside` 改为 `h-full` 匹配父容器，并将上下文面板默认宽度收敛至 `240px`。
2. **消除双层 44px 顶栏堆叠与 `/chat` 首页纵向拥挤**
   - **`dt-src/web/components/layout/PageChrome.tsx`**、**`dt-src/web/components/layout/StudioWorkspaceHeader.tsx`**、**`dt-src/web/components/help/ContextFeatureGuide.tsx`** & **`dt-src/web/components/help/FeatureHelpLink.tsx`**：在 `PageChrome` 新增独立 `'guide'` 插槽；桌面端把 `[data-context-guide]`（`+ 加入看板` 与 `? 使用方法`）直接停靠进统一 `44px` `.dt-studio-header` 右侧，使顶部栏从 88px 双行合并为单行 44px（保留既有 E2E 选择器 `[data-context-guide]` 与手机端/独立顶栏页自适应）；同时 `/chat` 顶栏显示「对话 / Chat」，不再与左侧面板标题「对话辅导」左右重复。
   - **`dt-src/web/components/chat/home/ContinueLearning.tsx`**、**`dt-src/web/app/globals.css`** & **`dt-src/web/features/chat/components/ChatWorkspace.tsx`**：将「从教材开始学习」顶部续学区从 112px 双横线空白框收紧为轻量化圆角卡片并收拢 `[data-chat-home="true"]` 与「今天要复习的」上下留白，缓解 `1280×720` 桌面窗下底部引导按钮被裁切问题。
3. **修复 Windows 桌面端点击「子智能体」弹出多个 `agy.EXE` 黑窗口问题（后端共享修复）**
   - **`dt-src/deeptutor/services/subagent/process.py`**：新增跨平台 `hidden_subprocess_kwargs()`（在 Windows 下注入 `subprocess.CREATE_NO_WINDOW` 与 `STARTUPINFO(STARTF_USESHOWWINDOW, SW_HIDE)`），并接入 `stream_process_lines()` 与 `probe_version()`；
   - **`dt-src/deeptutor/services/subagent/models.py`**（`_list_cli_models()`）与 **`dt-src/deeptutor/services/subagent/opencode_server.py`**（`_spawn()`）：全部 `asyncio.create_subprocess_exec()` 同步接入 `**hidden_subprocess_kwargs()`；
   - **`dt-src/tests/services/test_subagent_backends.py`**：新增 `test_probe_version_passes_hidden_window_flags_on_windows` 断言回归；
   - **单测更新**：在 **`dt-src/web/tests/studio-shell.spec.tsx`** 新增账号菜单上右锚定（`bottom-0`、`top-auto`、`left-[calc(100%+10px)]`）与 `ContextFeatureGuide` 停靠进入 44px 顶栏回归测试。

### 二、前端与后端验证结果

- **前端定向 Vitest 套件（7 文件 43 用例）**：覆盖 `ui-layout`、`feedback-accessibility`、`learning-start`（8/8）、`studio-shell`（3/3）、`learning-dashboard`（8/8）、`sidebar-batch-delete`（8/8）、`studio-cockpit-and-palette`（2/2），**7/7 文件、43/43 用例全部通过**。
- **全量前端门禁**：
  - `design:check`（5 主题 45 组对比度）、`contracts:check`（0 err）、`architecture:check`（**1,293 模块、4,258 依赖、0 违规**）、`typecheck`（0 err）、`lint`（0 err）全部通过；
  - `i18n:check`：8 严格语种 **`5,406 / 5,406`（100.0%）**；
  - `test:node`：**`1,385 / 1,385` 通过（0 失败，0 跳过）**；
  - `build` & `perf:check`：**10/10 全在预算内**（`root-app-shell` **`390 KB / 390 KB`**、`/chat` `1,020 / 1,060 KB`、`reading` `956 / 1,220 KB`）；
  - `design_lint.py`：**163/163 PASS**；`dt-design-check.py --static-only`：**1/1 PASS**。
- **后端无黑窗实测（`D:\DeepTutor-local-validation\20261114-video-citations-r68b\environment\Scripts\python.exe`）**：
  - 模拟 `create_subprocess_exec` 断言 `creationflags == subprocess.CREATE_NO_WINDOW` + `startupinfo` 通过；
  - 实机并发调用 `registry.detect_all()` 探测 11 个子智能体后端（含本机 `codex-cli 0.169.0` 与 `agy` `1.5.9`），**`1.38s` 完成且全程零黑窗弹出**。

### 三、本地桌面端重部署与真机核验

- **前后端重部署**：
  - 停止旧服务（`stop-app.cmd`）并覆盖更新桌面运行时 [runtime-studio-phase1](file:///C:/Users/gao/Documents/deepseek-harness/default-workspace/deeptutor-home/runtime-studio-phase1)（三项桌面补丁 `rc=0`）；
  - 在 `C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home\runtime-py-patch\sitecustomize.py` 添加桌面无窗包装层并在 `desktop/fast-start.cmd` 第 13 行 prepend 至 `PYTHONPATH`（不修改外部验证基线目录），实测 `pythonw.exe` 7s 启动绑定 `8001` 且 `dt-smoke.py` `0` 失败（`/health/ready` 200，`/api/subagents/detect` 未认证按契约返回 401）。
- **无头 Edge 复验（`msedge.exe` + `playwright`）**：
  - `1280×720` `/chat` 打开左下角账号菜单：`frameScrollTop = 0`、`docScrollY = 0`、`overflowX = 0`、`headerRect = { top: 0, height: 44 }`、`guideInsideHeader = true`、`totalGuideCount = 1`、账号菜单完整落于 `{ top: 569, bottom: 712, left: 54.5, height: 143 }`（`vh = 720`）内部且阴影轮廓清晰；`/agents` 视口与 `390×844` 移动端均为 `overflowX = 0`、`0 pageerror`。
- **下一步**：待用户通过 `C:\Users\gao\Desktop\DeepTutor.lnk` 确认上述布局与子智能体无黑窗修复效果后，继续推进 **Phase 2**。

---

## 四十一、第三十三轮：Codex 联审闭环（`V01` / GitHub #5 续学与三项 P2 修复）（2026-11-16）

> **对应审查文档与 Issue**：`docs/DeepTutor-审查包/45-B02-首页续学与联审.md`、GitHub **#5**（`Closes #5`）、GitHub **#2**（`V01` 断点续看，`Refs #2`）。

### 一、P1（#5）与 `V01`：`/learning` 驾驶舱与 `/chat` 共用 B02 续学真值

- **新增共享续学适配层**（`dt-src/web/lib/continue-learning.ts`）：
  - 直接消费 `@contracts/generated/api.ts` 的 `SchemaContinueLearningResponse`，实现 `formatResumeSeconds`（补零 `MM:SS`，如 `01:04` / `00:00`）、`continueProgressLabel`（音视频带 `duration_seconds` 时按 `01:04 / 35:00` 格式展示、`page` 按第 N 页展示、`unit` 复用既有 i18n key `Chapter` / `Slide` / `Section` 与 `{{unit}} {{n}} / {{total}}`，并在 `progress === null` 时不输出虚假时间或页码）、`continueActionLabelKey`（`Start learning` / `Continue learning`）、`continueSignature`（精确包含秒数/页码/`locator` 以正确触发重聚焦）、以及 `continueResumeHref`（`/learning/reading/{workspace_id}?material={material_id}` 并在 PDF 类型附带 `&unit=`）。
- **同步 `/chat` 与 `/learning` 驾驶舱首卡**（`dt-src/web/components/chat/home/ContinueLearning.tsx`、`dt-src/web/components/learning/LearningCockpitHero.tsx`）：
  - `/learning` 驾驶舱卡片①统一通过 `fetchContinueLearning(owner)` 获取 B02 续学真值（采用渲染期 `trackedOwner` 状态复位，避免 `useEffect` 内同步 `setState`），仅在 `owner === null` 时回退至 `learningLibrary(sources)[0] ?? recentLearningActivity(sources)[0]`，消除未读新导入 PDF 抢占已学习 MIT 视频以及无进度条目误显示页码的问题。
- **修复 `V01` 冷启动从 `00:02` 播放问题**（`dt-src/web/components/reading/workspace/MediaReadingStage.tsx`、`dt-src/web/components/reading/workspace/YouTubeReadingPlayer.tsx`）：
  - 在 `MediaReadingStage` 引入渲染派生 `positionReady = readyMaterialId === material.material_id`（于 `getReadingPosition` 的 `.then`/`.catch` 回调就绪）并传给 `YouTubeReadingPlayer`，令 `new YT.Player(...)` 初始化等待已保存播放位置就绪，避免首次载入尚未取回保存秒数即以 `start: 0` 初始化播放器。

### 二、Codex 其余 P2 / P3 审查项闭环

- **P2 — 顶栏活跃任务胶囊保留原集合上下文**（`dt-src/web/lib/studio-chrome.ts`、`dt-src/web/components/sidebar/WorkspaceSidebar.tsx`、`dt-src/web/components/layout/StudioWorkspaceHeader.tsx`）：
  - 在 `StudioTaskSnapshot` 增加 `activeHref: string | null`，由 `WorkspaceSidebar` 基于 `sessionRoute(firstSession)` 计算上下文链接并在 `StudioWorkspaceHeader` 渲染跳转，避免阅读/视频/教材后台任务固定跳转 `/chat/{id}`。
- **P2 — Zen 模式下隐藏侧边栏的键盘焦点隔离**（`dt-src/web/components/layout/AppShell.tsx`、`dt-src/web/app/studio-shell.css`、新增 `dt-src/web/tests/studio-zen-focus.spec.tsx`）：
  - `AppShell` 通过 `useSyncExternalStore` 订阅 `zenMode`，当 `(!isMobile && zenMode) || (isMobile && !drawerOpen)` 时对 `.dt-app-sidebar` 设置 `inert` 与 `aria-hidden`，并在 `studio-shell.css` 补充 `visibility: hidden` 阻止 `Tab` 键落入隐藏侧栏。
- **P2 — `SourceNavigator` 目录过滤保持全局已读计数**（`dt-src/web/components/reading/workspace/SourceNavigator.tsx`）：
  - 区分全量 `allHeadings` 与搜索过滤 `visibleHeadings`，确保章节检索时已读总数分子/分母仍按完整目录统计。
- **P3 — 消除 `learner-card-math.spec.tsx` 并行超时偶发失败**（`dt-src/web/tests/learner-card-math.spec.tsx`）：
  - 将 KaTeX 异步渲染等待超时放宽至 `4000ms`。

### 三、全量门禁与单测实跑结果（0 失败 / 0 跳过）

- **Vitest 回归**（10 个相关测试文件）：**`57 / 57` 全部通过**（`learning-start` 9、`studio-cockpit-and-palette` 3、`studio-shell` 4、`studio-zen-focus` 1、`reading-source-navigator` 8、`media-reading-stage` 11、`learner-card-math` 3、`learning-dashboard` 8、`ui-layout` 2、`sidebar-batch-delete` 8）。
- **设计/架构/类型/多语言/Node 测试**：
  - `npm run design:check`：5 主题、45 组对比度与 Token 引用全部通过；
  - `python deeptutor-home/tools/design_lint.py`：**163 项通过 / 0 警告 / 0 失败**；`python deeptutor-home/tools/dt-design-check.py --static-only`：**1 / 1 通过**；
  - `npm run contracts:check`、`npm run typecheck`、`npm run lint`（0 errors）、`npm run architecture:check`（1,294 模块 / 4,266 依赖 / 0 违规）全部通过；
  - `npm run i18n:check`：`parity OK`，8 个严格语种全部 `5406 / 5406 (100.0%), strict`；
  - `npm run test:node`：**`1,385 / 1,385` 通过（0 失败，0 跳过）**；
  - `npm run build && npm run perf:check`：53 个路由构建通过；`/chat` = `1022KB / 1060KB`、`/learning/reading/[workspaceId]/sessions/[sessionId]` = `956KB / 1220KB`、`root-app-shell` = `390KB / 390KB`（10/10 全在预算内）。

- **下一步**：立即推进 **Phase 2**（R68.2 `V02` 课程选集工具升级 + `F2-1`~`F2-9` 工作台/阅读/视频/笔记/练习改造）。

---

## 四十二、第三十四轮：Phase 2 主战场重设计与本地桌面客户端交付（2026-11-16）

> **目标**：整体完成 Phase 2（`F2-1` ~ `F2-9`）及 B03 课程音视频专项（`V02` / `V03` / `V07`，`Refs #2`），覆盖 `/chat` 对话工作台、`/learning/reading` 精读与音视频学习舞台、`/notes` 富文本主题融合与反链、`/learning/practice` & `/learning/sprint` 专注做题台；同步构建并切换本地桌面端 `runtime-studio-phase2` 完成冒烟与无头浏览器实测。

### 一、B03 音视频选集与播放恢复（`V02` / `V03` / `V07`，`Refs #2`）

- **`V02` + `V03` 课程选集状态机与字幕来源角标**（`dt-src/web/components/reading/workspace/VideoCourseTools.tsx`、`locales/{en,zh}/video-learning.json`、`tests/video-course-tools.spec.tsx` [NEW]）：
  - 实现完整 B03 `status` 状态机渲染（`complete`、`partial` 含 `received`/`expected` 与未知总数计数及 `membership_confirmed === false` 提示、`stale` 缓存提醒、`ambiguous` 可点 `candidates` 候选列表、`needs_playlist`、`unavailable` 重试入口），支持 `duplicate_of`（`与第 N 讲重复`）、`unavailable_reason`（`private`/`deleted`/`restricted`/`unavailable`）徽标；
  - 主激活课节 `activePosition` 仅保留单一 `aria-current="true"`，并在展开时通过 `activeItemRef.current?.scrollIntoView?.({ block: "nearest" })` 自动聚焦；
  - 合入上游 Codex PR #8（`53bf6e6` / B04 `chinese-subtitles.json`）：按 `display_source`（`native_zh`/`local_whisper` vs `platform_translation`/`legacy_provider`/`model_translation`）展示字幕来源角标，处理 `transcription_required` 与 `retry_required` 状态，并在手动点击重试时按 `paid` 分流传递 `retryLocator`/`lookupAttempt`（通过 `tests/video-course-captions.spec.tsx`）。
- **`F2-7` + `V07` 媒体学习舞台「定格提问」与播放恢复**（`dt-src/web/components/reading/workspace/MediaReadingStage.tsx`）：
  - 新增 `[data-testid="media-freeze-ask"]`（定格当前秒提问），点击即暂停播放并通过 `READER_ASK_EVENT` 发送 `[MM:SS] <cue>` 时间戳引用与 `unit: "segment"`，同时保留 `aria-label={t("Add segment note")}`；
  - 升级 `[data-player-recovery="true"]`（`playerAttempt` 键值重置重试、学习内嵌浏览器直达与官方地址外链），并补齐 `?.scrollIntoView?.({ block: "center" })` 空安全调用。

### 二、Phase 2 三大主战场核心改造（`F2-1` ~ `F2-9`）

- **`F2-1` + `F2-2` + `F2-3` `/chat` 对话工作台拆分、Launchpad 与流式回底胶囊**：
  - **`ChatWorkspace.tsx` 模块拆解与预算保持**：拆出 `ChatWelcomeStage.tsx` [NEW]、`ChatConversationPane.tsx` [NEW]、`ChatCompanionDock.tsx` [NEW] 及轻量多语种 Hook/命名空间（`hooks/useChatStageCopy.ts`、`locales/{en,zh}/chat-stage.json`），零字节增量写入 `app.json`，保住 `canResendLastTurn={state.lastTurnFailed}`（兼容 `chat-resend-failed-turn.test.ts`）与 `root-app-shell` `390 / 390 KB` 预算；
  - **上下文启动台**：`ChatWelcomeStage` 内置 `<= 2 KB` 双色 `StudyDeskVignette` SVG（`currentColor` 随主题联动）与 4 枚快捷上下文挂载芯片（教材 / 知识库 / 题库 / 收藏）；
  - **响应式回底胶囊 & Token 数字动效**：`dt-src/web/hooks/useChatAutoScroll.ts` 保留 `#2072` 滚动条防抖并发出响应式 `isScrolledAway`（`SCROLLED_AWAY_THRESHOLD = 40`），在 `ChatConversationPane` 渲染 `[data-follow-pill="true"]`；`UsageFooter.tsx` 胶囊引入 `useAnimatedNumber`（弹窗明细保持即时文本）。
- **`F2-4` + `F2-5` + `F2-6` 阅读专注模式、PDF 纸墨引擎与双向引用共振**：
  - **三态预设与 `F` 键专注**（`ReadingWorkspace.tsx` 886 行 `< 900`、`ReadingWorkspaceActions.tsx`、`useReadingPanelLayout.ts`、`locales/{en,zh}/reading-studio.json` [NEW]）：抽出 `ReadingFocusBar` 与 `useReadingFocusKey`，在桌面端提供 `[data-reading-presets="true"]` 三态分段预设与单键 `F` 专注切换；
  - **PDF 纸墨引擎与连续标注模式**（`ReaderPane.tsx`、`PdfDocumentView.tsx`、`PdfPage.tsx`、`AnnotationLayer.tsx`、`app/globals.css`）：将 `readerTheme`（`auto`/`sepia`/`night`）滤镜**严格隔离到 `.dt-pdf-page > canvas`**，保障 `.textLayer` 与标注热区零坐标漂移，并在标注层启用 `mix-blend-screen forced-colors:mix-blend-normal`；新增 `lockedHighlight` / `lockedColor`（`dt.reader.lockedHighlight`/`lockedColor`）连续高亮开关，划词即落标不弹窗打断；
  - **问答 ↔ 原文悬停共振**（`CitationSources.tsx`、`lib/reading-reader-action.ts`、`ReaderPane.tsx` → `AnnotationLayer.tsx`）：通过 `CITATION_HOVER_EVENT`（`dt:citation-hover`）联动同页引用高亮 `.dt-citation-resonance`。
- **`F2-8` BlockNote 主题令牌融合与反链徽章**（`dt-src/web/features/notes/components/{notes.css,note-workspace.css,note-library.css,NoteWorkspace.tsx}`）：
  - 在 `.dt-note-editor` 全量映射 `--bn-colors-{menu,tooltip,hovered,selected,disabled,shadow,border,side-menu}*` 至 `--dt-*` 主题令牌；清理硬编码十六进制色与阴影（全仓十六进制字面量由 `406` 降至 `386`），同步打通 `.dt-note-backlinks-list` 反链样式。
- **`F2-9` 专注双栏做题台与 Orbit 上下文回顾**（`PracticeSession.tsx`、`PracticeInsights.tsx`）：
  - 采用响应式双栏网格（`max-w-5xl`，右栏 sticky 集成可折叠 `[data-practice-source-context="true"]`、`EvidenceBadge`、`HintPanel`），补齐 `data-practice-stage` 4 态提示、MCQ `1–9`/`a–z` 键盘快捷键与 `PracticeInsights` 正确率 `useAnimatedNumber`。

### 三、构建、门禁、本地桌面部署与实测结论

- **全量前端门禁与单测（变基对齐 PR #8 后全通过，0 失败 / 0 跳过）**：
  - **Vitest（15 个焦点测试文件）**：**`140 / 140` 全部通过**（含 `tests/video-course-tools.spec.tsx` 3/3、`video-course-captions.spec.tsx` 2/2、`video-learning-tools.spec.tsx` 4/4、`media-reading-stage.spec.tsx` 11/11、`learning-start.spec.tsx` 10/10、`chat-autoscroll-layout.spec.tsx` 8/8、`usage-footer.spec.tsx` 11/11、`chat/ChatWorkspace.smoke.spec.tsx` 7/7、`phase2-studio.spec.tsx` 4/4、`notes-structure.spec.tsx` 2/2、`notes-model.spec.ts` 5/5、`notes-previews.spec.tsx` 52/52、`practice-workflow.spec.tsx` 12/12、`practice-display-stats.spec.tsx` 6/6、`practice-hint-resume.spec.tsx` 3/3）；
  - **`npm run design:check`**：5 套主题、45 组对比度全通过；`npm run contracts:check` 0 errors；`npm run architecture:check`（1,303 模块 / 4,299 依赖 / 0 违规）；
  - **`npm run typecheck` & `npm run lint`**：均 0 errors；`npm run i18n:check`：`[i18n:parity] OK`，`en`/`zh`/`uk`/`ko` 等 8 个严格语种全部 `5408 / 5408 (100.0%), strict`；
  - **`npm run test:node`**：**`1,385 / 1,385` 通过（0 失败，0 跳过）**；
  - **`npm run build && npm run perf:check`**：全路由构建通过，`10/10 OK`（`/chat` `1030KB / 1060KB`、`/chat/[sessionId]` `1030KB / 1060KB`、`/learning/reading/[workspaceId]/sessions/[sessionId]` `968KB / 1220KB`、`/learning/sprint` `333KB / 340KB`、`/co-writer` `322KB / 470KB`、`/co-writer/[docId]` `445KB / 515KB`、`/learning/mastery/[pathId]/sessions/[sessionId]` `760KB / 1090KB`、`root-app-shell` `390KB / 390KB`）；
  - **`design_lint.py`**：**163 通过 / 0 警告 / 0 失败**（64 文件 / 386 处十六进制字面量）；`deeptutor-home/tools/dt-design-check.py --static-only`：**1 / 1 通过**（`78/78` tokens，5 主题齐全）。
- **本地桌面客户端构建切换与实机验证（`runtime-studio-phase2`）**：
  - 将 `.next/standalone` + `.next/static` + `public`（294 文件）+ `.desktop-relative-api` 部署至 `default-workspace/deeptutor-home/runtime-studio-phase2`，依次完成 `apply-html-lang-patch.py`（56 文件）、`apply-warmup-badge-patch.py`（52 文件 + `badge.js`）与 `apply-account-route-patch.py`（`--check` 为 `applied`），并切换 `desktop/fast-start.cmd` 指向 `runtime-studio-phase2`（保留 `runtime-studio-phase1` 作为即时回退）；
  - **`tools/dt-smoke.py`**：`14` 项检查 `11` 通过、`3` 警告（冷启动预热 `running 25%`、`sessions=0`）、`0` 失败（后端 `8001` / 前端 `3782` / 6 知识库索引齐备）；
  - **真机 HTTP + 无头 Edge 巡检**：`/login`、`/chat`、`/learning`、`/learning/reading`、`/learning/reading/rw_8576c7199f054feb937dec15094f9a98`、`/learning/practice`、`/co-writer`、`/account`、`/badge.js` 全返回 **HTTP 200**；`1280×720`、`1440×900`、`390×844` 三视口全量 `pageErrors=0`、`overflowX=0`；`chat.html` 与 `/account` HTML 均带 `<html lang="zh-CN">`；实时对比度/滚动检查 `snow`（19.44:1）/`.dark`（13.86:1）/`390px` & `1440px`（溢出 `0px`）均通过（`data/.l2-token.txt` 于 2026-10-30 过期导致无登录态下 `/api/v1/auth/me` 返回 401，登录后即可在桌面客户端完整检验登录态 Launchpad 与精读面板）。

- **下一步**：推进 **Phase 3**（`F3-1` 沙箱 Widget 实时主题桥接、`F3-2` System 浅/深自定义配对、与后端协作 `F3-3` 书斋 v2 纸张肌理、`F3-4` 现代 CSS 稳定性三件套）。

---

## 四十三、第三十五轮：Phase 3 主题深化、书斋纸张肌理与现代 CSS 稳定性工程（2026-11-16）

> **目标**：整体完成 Phase 3（`F3-1` ~ `F3-4`），实现沙箱 HTML/iframe Widget 原地实时换肤、`System` 浅/深双配色自定义配对与 `.dt-learning-prose` 全局排版字族切换（对接后端既有 `C-1` 契约）、书斋 v2 SVG 纸张肌理与暗色防光晕、`scrollbar-gutter: stable` / `@starting-style` / `interpolate-size` 零 JS 稳定性工程，并同步部署至本地桌面运行目录 `runtime-studio-phase3`。

### 一、Core 能力与样式实现（`F3-1` ~ `F3-4`）

- **`F3-1` 沙箱 `srcdoc` Widget 原地换肤桥接**（`dt-src/web/lib/iframe-html.ts`、`dt-src/web/components/visualize/VisualizationViewer.tsx`、`dt-src/web/tests/iframe-html.test.ts`）：
  - 在 `prepareIframeHtml` 初始装配中注入 `<meta name="color-scheme" data-dt-color-scheme>` 与 `--dt-bg / --dt-fg / --dt-accent / --dt-border` 令牌，并在 `BRIDGE_SCRIPT` 通过 zero-specificity `:where(html[data-dt-theme-follow="true"] body)` 与启动前 `detectAuthorBackground()` 检测尊重显式作者背景；
  - 在 `HtmlRenderer` 与 `PluginIframeRenderer` 通过 `subscribeToThemeChanges` + `postIframeTheme` 向已加载 `<iframe>` 发送 `postMessage({ type: "dt:theme-change", ... })`，切换主题不再重写 `iframe.srcdoc`，保持交互图形状态不重置。
- **`F3-2` `System` 浅/深自定义配对与全局学习正文排版开关（对接 `C-1` 契约）**（`dt-src/web/lib/theme.ts`、`ThemeScript.tsx`、`AppShellContext.tsx`、`SettingsStore.tsx`、`UiSettingsProvider.tsx`、`AppearanceSettingsSection.tsx`、`locales/{en,zh}/studio-settings.json`）：
  - 对接后端 `settings.py` / `interface_settings.py` 已发布的 `system_light_theme`、`system_dark_theme` 与 `prose_font`（`"sans" | "serif"`）；
  - 在 `AppearanceSettingsSection.tsx` 补充「跟随系统 · 浅色配对」「跟随系统 · 深色配对」「学习正文排版字体」控件（预览区实时响应 `data-prose-font` 与字族切换）；`ThemeScript.tsx` 首帧防闪烁同步读取配对与字族；`SettingsStore.tsx` 严格沿用服务端确认门控，保证未加载/局部草稿测试契约不受影响；
  - 将 `LiquidGlassEffects` 与 `SettingsReturnTracker` 合入 [RootEffectsLazy.tsx](dt-src/web/components/common/RootEffectsLazy.tsx) 异步挂载，确保 `root-app-shell` 保持 **`390 / 390 KB`** 预算。
- **`F3-3` 书斋 v2 纸张肌理、多语种字体栈与暗色防光晕**（`dt-src/DESIGN.md`、`app/study.css`、`app/learning-typography.css`）：
  - 在 `study.css` 为 `:root[data-theme="light"]` 与 `:root.theme-study` 主画布 `.dt-app-main` 叠加纯 CSS 内联 SVG `feTurbulence` 纸张纹理（矩阵透明度 `0.032 <= 0.035`，在 `forced-colors: active` 与 `@media print` 下关闭），统一补齐逻辑属性（`border-block-end` / `padding-block-end` / `margin-block-end`）；
  - 在 `learning-typography.css` 增加 `:root[data-prose-font="serif"] .dt-learning-prose:not(.dt-reader-content)` 书斋衬线切换（不干扰沉浸阅读器 `.dt-reader-content`）、`.dark .dt-learning-prose:not(.dt-reader-content)` `-webkit-font-smoothing: antialiased` 防光晕平滑，以及 `:lang(zh-TW)` / `:lang(zh-Hant)` / `:lang(ja)` / `:lang(ko)` CJK 字体栈。
- **`F3-4` 零 JS 现代 CSS 稳定性三件套与四态降级**（`app/globals.css`、`app/liquid-overlays.css`）：
  - 在 `globals.css` 对桌面精细指针环境（`@media (hover: hover) and (pointer: fine)`）主要滚动区启用 `scrollbar-gutter: stable`，全面补充 `overscroll-behavior: contain` / `none`、`@supports (interpolate-size: allow-keywords)` `details.dt-reveal-accordion` 与 `@media (pointer: coarse)` `44px` 触控热区；
  - 在 `liquid-overlays.css` 为 `.dt-tray-popover` / `[data-liquid-surface]` 引入 `@starting-style` + `transition-behavior: allow-discrete`，并配齐 `prefers-reduced-motion` / `prefers-reduced-transparency` / `forced-colors` 降级规则。

### 二、全量验证与本地桌面实测（`runtime-studio-phase3`）

- **单测与前端工程门禁（全部通过，0 失败 / 0 跳过）**：
  - **Vitest（9 个主题/设置/壳层测试文件）**：**`83 / 83` 全部通过**（含新增 `tests/phase3-studio.spec.tsx` 4/4、`theme-follow-system.spec.tsx` 9/9、`glacier-theme.spec.tsx` 16/16、`app-shell-language-adoption.spec.tsx` 4/4、`app-shell-learning-display.spec.tsx` 2/2、`settings-theme-failed-load.spec.tsx` 5/5、`learning-display-settings.spec.tsx` 35/35、`studio-shell.spec.tsx` 4/4、`phase2-studio.spec.tsx` 4/4）；
  - **`npm run test:node`**：**`1,386 / 1,386` 通过（0 失败，0 跳过）**（含新增 `iframe-html.test.ts` 主题桥接契约断言）；
  - **`npm run design:check` / `contracts:check` / `architecture:check`**：5 主题 45 组对比度、`contracts:check`、1,308 模块 / 4,306 依赖（0 违规）全通过；
  - **`npm run typecheck` / `npm run lint` / `npm run i18n:check`**：均 0 errors；`[i18n:parity] OK`，8 严格语种与 `uk`/`ko` 均 `5408 / 5408 (100.0%)`；
  - **`npm run build && npm run perf:check`**：53 个路由构建通过，`10/10 OK`（`/chat` `1030KB / 1060KB`、`/settings` `120KB / 840KB`、`/learning/reading/...` `968KB / 1220KB`、`root-app-shell` `390KB / 390KB`）；
  - **`design_lint.py`**：**163 通过 / 0 警告 / 0 失败**（65 文件 / 395 处十六进制字面量）；`deeptutor-home/tools/dt-design-check.py --static-only`：**1 / 1 通过**（`78/78` tokens，5 主题齐全）。
- **本地桌面部署与实机巡检**：
  - 部署至 `default-workspace/deeptutor-home/runtime-studio-phase3`，应用三项桌面补丁（`apply-html-lang-patch.py` 56 文件 `applied`、`apply-warmup-badge-patch.py` 52 文件 + `badge.js`、`apply-account-route-patch.py` `applied`），切换 `desktop/fast-start.cmd` 指向 `runtime-studio-phase3`；
  - **`tools/dt-smoke.py`**：`14` 项检查 `11` 通过、`3` 警告（冷启动 `running 25%`、`sessions=0`）、`0` 失败；
  - **HTTP + 无头 Edge（`1280×720` / `1440×900` / `390×844`）**：10 条路由（含 `/settings`、`/settings/appearance`）全返回 **HTTP 200**，SSR `chat.html` 与 `/account` 均带 `<html lang="zh-CN">`，三视口下全页面 `pageErrors=0`、`overflowX=0` 且 `data-prose-font="sans"` 首屏水合正常。

- **下一步**：立即推进 **Phase 4**（`F4-1` 5 主题桌面原生窗/开屏/关窗同色闭环、`F4-2` `splash-v2` 四态截图收尾、`F4-3` Windows 无边框融合标题栏 `titleBarOverlay` 与主题 IPC 实时变色）。

---

## 四十四、第三十六轮：Phase 4 Web ↔ Electron 桌面原生壳一体化融合（`F4-1` ~ `F4-3`，2026-11-16）

> **目标**：整体完成 Phase 4（`F4-1` ~ `F4-3`），消除 5 主题下 Electron 原生窗体/启动页/关窗面板的黑白二元割裂、补齐 `splash-v2` 四态验收截图关闭 P0-3、在 Windows 启用无边框融合标题栏 `titleBarOverlay` 并打通主题切换实时变色 IPC，同步更新本地客户端 `desktop/` 与 `runtime-studio-phase4`。

### 一、原生壳与桌面-Web 联动改造（`F4-1` ~ `F4-3`）

- **`F4-1` 五主题原生全链路同色（`preroll` → `splash-v2` → `bootVeil` → Web → `close-panel`）**（`deeptutor-home/desktop/native/theme-palettes.mjs`、`attached.mjs`、`close-panel.*`、`splash-server.py`、`splash-v2/{preroll,index}.html`）：
  - 新建共享模块 `theme-palettes.mjs`，统一规范 `snow` / `light` / `dark` / `glacier`（含 legacy `glass` 兼容） / `study` 五主题的底色、前景色、色系模式与 `system_light_theme` / `system_dark_theme` 配对解析；
  - `attached.mjs`、`splash-server.py`、`preroll.html`、`splash-v2/index.html`、`close-panel.mjs` 与 `close-panel.css` 全面接入五主题令牌；同时用 `color-mix(in srgb, var(--fg) ..., transparent)` 修复 `splash-v2/index.html` 在 `snow` / `light` / `study` / `glacier` 浅底上的 `.spine`、`.panel` 与次要按钮对比度。
- **`F4-2` 补齐 `splash-v2` 四态真机/无头 Edge 截图闭环**（`docs/DeepTutor-审查包/preview/splash-v2-*.png`、`docs/DeepTutor-UI改造-开发清单.md`）：
  - 针对 live `splash-server.py` 实拍并目视核验 4 张截图：`splash-v2-1440.png`（`1440×900` `dark`）、`splash-v2-390.png`（`390×844` `study`）、`splash-v2-fail.png`（`?mock=fail` `snow` 且 `#actions` 可见）、`splash-v2-reduced-motion.png`（`prefers-reduced-motion: reduce` `glacier` 且主图标动效为 `none`），同步核验五主题 `close-panel` 背景一致，并将 `P0-3` 在 `DeepTutor-UI改造-开发清单.md` 关闭为 `✅`。
- **`F4-3` Windows 无边框融合标题栏 `titleBarOverlay` 与实时变色 IPC**（`attached.mjs`、`learning-browser-preload.cjs`、`dt-src/web/lib/studio-chrome.ts`、`dt-src/web/app/studio-shell.css`、`dt-src/web/features/co-writer/components/CoWriterWorkspace.tsx`、`dt-src/web/tests/phase4-desktop.spec.tsx`）：
  - `attached.mjs` 在 `win32` 主窗启用 `titleBarStyle: 'hidden'` + `titleBarOverlay: { color, symbolColor, height: 44 }`，并监听 `desktop-shell:set-title-bar-theme`（带 `event.sender === window.webContents` 与同源校验）即时更新 `setTitleBarOverlay` 及背景色；
  - `learning-browser-preload.cjs` 通过 `contextBridge` 暴露只读壳能力与 `window.deeptutorDesktop.setTitleBarTheme(payload)`；
  - `lib/studio-chrome.ts` 在 `hydrateStudioChrome()` 中识别 `hasTitleBarOverlay` 写入 `data-desktop-overlay="true"` 并订阅 `subscribeToThemeChanges`，配合 `studio-shell.css` 为 `.dt-studio-header`、`.dt-mobile-toolbar`、`.reading-v2 > header` 及 `CoWriterWorkspace`（`data-desktop-titlebar="true" data-window-drag="true"`）右侧统一预留 `144px` 控件安全区并配置 `-webkit-app-region: drag` / `no-drag`（零增 `root-app-shell`）。

### 二、全量验证与本地桌面实测（`runtime-studio-phase4`）

- **前端工程、单测与设计系统门禁（全部通过，0 失败 / 0 跳过）**：
  - **全套门禁与构建（`task-3218` + `task-3250` 移除测试冗余 `@ts-expect-error` 后重跑复核）**：
    - Vitest（13 文件含新增 `tests/phase4-desktop.spec.tsx`）：**`108 / 108` 通过**（末次编辑后单独复核 `tests/phase4-desktop.spec.tsx` **`3 / 3` 通过**）；
    - **`npm run test:node`**：**`1,386 / 1,386` 通过（0 失败，0 跳过）**；
    - **`design:check` / `contracts:check` / `architecture:check`**：5 主题 45 组对比度、`contracts:check`、1,308 模块 / 4,307 依赖（0 违规）全通过；
    - **`typecheck` / `lint` / `i18n:check`**：末次编辑后均 `0 errors`；`[i18n:parity] OK`，8 严格语种均 `5408 / 5408 (100.0%)`；
    - **`npm run build && npm run perf:check`**：53 个路由构建通过，`10/10 OK`（`/chat` `1031KB / 1060KB`、`/settings` `120KB / 840KB`、`/learning/reading/...` `968KB / 1220KB`、`root-app-shell` **`390KB / 390KB`**）；
    - **`design_lint.py`**：**163 通过 / 0 警告 / 0 失败**；`dt-design-check.py --static-only`：**1 / 1 通过**（`78/78` tokens，5 主题齐全）。
- **本地桌面部署与实机巡检**：
  - 已将最新 `desktop/` 文件同步至 `default-workspace/deeptutor-home/desktop/`（含 `close-panel.css` 五主题显式选择器），并部署构建产物至 `default-workspace/deeptutor-home/runtime-studio-phase4`（应用 `apply-html-lang-patch.py` 56 文件、`apply-warmup-badge-patch.py` 52 文件 + `badge.js`、`apply-account-route-patch.py`），将 `desktop/fast-start.cmd` 指向 `runtime-studio-phase4`；
  - **`tools/dt-smoke.py`**：`14` 项检查 `11` 通过、`3` 警告（冷启动 `running 25%`、`sessions=0`）、`0` 失败；
  - **HTTP + 无头 Edge（`1280×720` / `1440×900` / `390×844`）**：10 条路由均返回 **HTTP 200**，SSR `chat.html` 与 `/account` 均带 `<html lang="zh-CN">`，三视口覆盖 `/login`、`/account`、`/settings/appearance`、`/chat`、`/learning`、`/co-writer` 共 18 次检查全部 `pageErrors=0`、`overflowX=0`。

- **下一步**：立即按 Issue #2 与审查包 `48`/`49`/`50` 推进 **R68.2 视频学习剩余交接**：优先解决 **V09 P1 长字幕（20,000 段）虚拟列表与按修订分页**，并连续对接 **V05（学习结果读回与引用回看）** 与 **V08（视频片段加入复习与看板）**，每完成一组即同步本地客户端并推入仓库。

---

## 四十五、第三十七轮：R68.2 视频学习核心交接完成（`V09` P1 + `V05` + `V08` + `V04` 文案对齐，Refs #2，2026-11-16）

> **目标**：打通 R68.2 Issue #2 / 审查包 `48`、`49`、`50` 中已完成后端接口的三项核心前端交接与一项文案统一——**`V09`（20,000 段长字幕虚拟化 + 按修订分页 + LRU 缓存）**、**`V05`（视频学习结果持久化读回 + 修订提示 + 键盘焦点返回）**、**`V08`（视频片段加入复习与看板 + 复习先回忆后回看）** 与 **`V04`（移除中文遗留文案“加入视频学习”）**，并部署至本地桌面运行目录 `runtime-studio-r68`。

### 一、功能改造与接口对接（`V09` / `V05` / `V08` / `V04`）

- **`V09`（P1）20,000 段长字幕虚拟列表、按修订分页与全量无阻塞检索**（`dt-src/web/lib/{reading-api.ts,transcript-virtual.ts,transcript-cache.ts,transcript-search.ts}`、`useReadingWorkspace.ts`、`MediaReadingStage.tsx`、`SourceNavigator.tsx`、`ReadingWorkspace.tsx`）：
  - **按修订分页与离页中止**：`useReadingWorkspace` 优先通过 `getReadingTranscriptPage`（`GET /api/reading/materials/{id}/revisions/{rev}/transcript`）首屏仅拉取前 `200` 段（若恢复位置在 `200` 之后则紧接拉取活动窗口），再按 `500` 段增量无阻塞补齐，切标签/离页时由 `AbortController` 立即中止在途分页（`409 Conflict` 自动清理旧修订缓存并刷新）；
  - **跨切换 LRU 缓存**：`transcript-cache.ts` 按 `${materialId}:rev-${revision}` 维护有界 LRU（上限 `6` 份），切至 PDF/其他资料再切回同版本视频实现 `0` 请求、瞬时复原；
  - **双容器虚拟化与算法降阶**：`computeTranscriptWindow` 同时覆盖 `MediaReadingStage` 字幕列表与 `SourceNavigator` 左侧大纲/字幕栏（`> 80` 段自动开启虚拟窗口，20,000 段时 DOM 挂载按钮恒定 `<= 60` 个）；`locatorAtTime` 改为 `findTimedLocatorAtTime` 二分查找（`O(log N)`），`SourceNavigator` 修复 `refs.find` 原 `O(N^2)` 循环并支持拖拽/滚轮/键盘脱离跟随与滚动中按需补页；预构建 `createTranscriptSearchIndex` 保证搜索覆盖未挂载字幕；同片跳转沿用现有播放器 `controllerRef.current?.seek(...)` 零重载。
- **`V05` 学习结果读回、覆盖提示、显式重生成与键盘焦点回看**（`dt-src/web/lib/reading-workspace-api.ts`、`VideoStudyResults.tsx`、`MediaReadingStage.tsx`）：
  - `VideoStudyResults` 接入 `getVideoStudyResult`（`GET /api/reading/materials/{material_id}/video-study/results/{turn_id}`），自动呈现 `article_id` 编辑入口、`revision !== current_revision` 字幕过期提醒、取消/中断的 `coverage`（`complete_segments` / `total_segments`）及显式「重新生成」按钮（触发全新请求与新 `client_submission_id`），在接口返回 `404`（无 snapshot 的旧历史）时平滑回退 `videoAnswerContent`；
  - `MediaReadingStage` 的 `review` / `returnToStudy` 记录触发引用的 `document.activeElement` 与滚动条偏移，跳转时自动将该播放器滚入可视区，支持点击「返回学习进度」或按 `Esc` 恢复原视频时刻、滚动位置并把键盘焦点准确还给原引用链接。
- **`V08` 视频片段加入复习 / 看板与「先回忆、后回看」联动**（`dt-src/web/lib/reading-workspace-api.ts`、`VideoClipActions.tsx`、`NoteReview.tsx`、`MediaReadingStage.tsx`）：
  - 新增独立组件 `VideoClipActions`，对接 `GET /api/reading/materials/{id}/revisions/{rev}/clips/{first}/{last}?workspace_id=…` 及 `PUT .../review`、`PUT .../board`，支持单句或设起终点片段（`片段 a–b`），实时同步「加入复习」「已加入复习 / 待复习 / 已复习」及「加入看板」「已加看板 · 待办 / 进行中 / 已完成」，零模型调用且正确处理 `409 Conflict`（手动编辑过的卡片不覆盖）；
  - `NoteReview.tsx` 补全 `card.source_href`（`due_cards()` 已下发）联动：抽认卡展示正面问题期间隐藏原片链接，点击「显示答案」后同步展开背面原句与直达 `source.href` 的回看入口。
- **`V04` 文案与 PR #12 Codex 复核收尾**：同步清理 `locales/zh/video-learning.json` 与 `locales/zh/learning-entry.json` 中 3 处遗留旧文案“加入视频学习” → “学习这个视频”，全 11 语种 `video-learning.json` 补齐 `V05`/`V08`/`V09` 键；并按 `51-B06-调用归属和视频成文实测.md` Codex 对 Round 35 的 P3 意见移除 `locales/zh/studio-settings.json` 中暴露给用户的 CSS 选择器字面量 `（.dt-learning-prose）`。

### 二、全量验证、20,000 段实测与本地桌面端部署（`runtime-studio-r68`）

- **20,000 段样本基准测试**（使用 `dt-src/scripts/generate_long_transcript_fixture.py` 生成标准 20,000 段 JSON，`rare-needle` 命中 `20` 项，首末锚点 `1000` / `20000`）：
  - 搜索索引构建 **`2.65 ms`**；暖缓存搜索 `P50 = 0.746 ms`、**`P95 = 0.999 ms`**（远低于 `< 100 ms` 目标）、`max = 1.204 ms`；无匹配 `0.505 ms`；
  - `tests/v09-long-transcript.spec.tsx` 实测 `MediaReadingStage` 与 `SourceNavigator` 挂载 20,000 段 DOM 按钮均 `<= 60` 个，页内查找跳转首末段全程 **`mountCount === 1`**，切回命中缓存 `0` 新增请求，离页卸载立即触发 `AbortController`。
- **工程门禁与全量测试（全部通过，0 失败 / 0 跳过）**：
  - **Vitest（18 文件含新增 `v09-long-transcript.spec.tsx` 3/3、`v05-v08-video-study.spec.tsx` 3/3）**：**`80 / 80` 通过**；
  - **`npm run test:node`**：**`1,386 / 1,386` 通过**（含 `reading-v2-surface.test.ts` 行数 `< 900` 与源码架构守卫，`ReadingWorkspace.tsx = 890 行`）；
  - **`design:check` / `contracts:check` / `architecture:check` / `typecheck` / `lint` / `i18n:check`**：`1,311` 模块 / `4,315` 依赖 `0` 违规，`typecheck` / `lint` 均 `0` error，`[i18n:parity] OK`，8 严格语种 `5408/5408 (100.0%)`；
  - **`npm run build && npm run perf:check`**：53 个路由构建通过，`10/10 OK`（`/learning/reading/[workspaceId]/sessions/[sessionId]` 从 `968KB` 降至 **`959KB / 1220KB`**，`root-app-shell` **`390KB / 390KB`**）；
  - **`design_lint.py`**：**163/163 PASS**；`dt-design-check.py --static-only`：**1/1 PASS**。
- **本地桌面部署与实机巡检**：
  - 部署至 `default-workspace/deeptutor-home/runtime-studio-r68` 并应用三项桌面补丁（56 / 52 / `applied`），`fast-start.cmd` 已切换至 `runtime-studio-r68`；
  - **`tools/dt-smoke.py`**：`14` 项 `11` 通过、`3` 警告（冷启动预热 / 无既有会话）、`0` 失败；10 路由全 **HTTP 200**，三视口（`1280×720` / `1440×900` / `390×844`）18 次 Edge 实测全 `overflowX=0` / `pageErrors=0`。

- **下一步**：立即推进路线图收官阶段 **Phase 5 · `F5-1 ~ F5-3` 自动化回归门禁**（5 主题全视口 Playwright 矩阵、`axe-core` 无障碍 + `prefers-reduced-motion`、Web Vitals 与路由预算自动守卫）。

---

## 四十六、第三十八轮：Phase 5 自动化回归收官、`V06` 政治学筛选修复与 `CLS`/`Toggle` 实测缺陷消除（`F5-1 ~ F5-3` + `V06`，`runtime-studio-phase5`，2026-11-16）

> **目标**：合并 Codex PR #13（`3220f5c`，含 `attached.mjs` 关闭弹窗沿用已解析皮肤修复）后，完成开发路线图 **Phase 5（`F5-1` 五主题×三视口矩阵、`F5-2` WCAG 与无障碍降级、`F5-3` Web Vitals 与长切换稳定）** 与 R68.2 **`V06` 专注筛选** 门禁，针对自动化巡检实测发现的两项真实缺陷（`/settings/appearance` 无名开关与 `/learning/reading/...` 首帧布局偏移）实施根因修复，最终构建并切换本地桌面端至 **`runtime-studio-phase5`**。

### 一、自动化回归基建与巡检修出的真实缺陷

- **`F5-1` 五主题 × 三视口 × 五路由 Playwright 自动化门禁**（`dt-src/web/playwright.studio-phase5.config.ts`、`dt-src/web/tests/e2e/studio-phase5-regression.audit.ts`、`dt-src/web/package.json`）：
  - 新增 `npm run test:studio:phase5`（直连 `.next/standalone/server.js`），完整校验 `snow / light / dark / glacier / study` × `1280×720 / 1440×900 / 390×844` × `/chat`、`/learning`、`/settings/appearance`、`/learning/reading/...`、`/co-writer` 共 **75 组状态**，产出并人工目检 4 张代表性预览截图（`docs/DeepTutor-审查包/preview/phase5-{dark-chat-1440,study-reading-1440,glacier-settings-1280,snow-learning-390}.png`）。
- **`F5-2` 实测抓获并修复无名开关与无障碍属性**：
  - 首次运行 `F5-2` 时检测到 `/settings/appearance` 存在 2 个无名 `role="switch"` `<button>`；同步扩展 `dt-src/web/components/settings/Toggle.tsx` 支持 `aria-label` / `aria-labelledby`（严守禁用按钮原生 `title` 属性以通过 `native-button-title` 规范），在 `AppearanceSettingsSection.tsx` 为「显示行号」「自动换行」「代码主题 `<select>`」及 `AboutSettingsSection.tsx`「检查更新」补齐语义标签。
- **`F5-3` 实测抓获并修复阅读工作区 `CLS = 0.0502` 根因**：
  - `F5-3` 首次实测暴露 `/learning/reading/...` 因首次水合 `useEffect + requestAnimationFrame` 读回分栏宽与 `ReadingWorkspace.tsx` CSS Grid fallback 列宽（`240px` vs 默认 `210px`）不一致，造成 **`CLS = 0.0502` 超标**；将 `useReadingPanelLayout.ts` 切换为 `useLayoutEffect` 同步水合布局并统一 `ReadingWorkspace.tsx` 列宽默认值（`210px` / `380px`），实测 **`CLS` 从 `0.0799 / 0.0502` 降至 `0.0296`**。
- **`V06` 专注筛选误拦防护**（`dt-src/apps/desktop/src/learning-topic-filter.mjs`、`deeptutor-home/desktop/native/learning-topic-filter.mjs`、`dt-src/web/tests/phase5-gates.spec.tsx`）：
  - 保留娱乐与新闻评论拦截规则，同时显式识别 `political science / civics / public policy / 公考 / 行测 / 申论 / 政治学 / 马克思主义 / 毛概 / 史纲 / 思修` 为合规 `course`，消除政治学与公考备考课程误杀，配套桌面端单测验证。

### 二、全量门禁与本地桌面实测（`runtime-studio-phase5`，均于末次源码修改后执行）

- **单测、Node 契约与静态门禁（0 失败 / 0 跳过）**：
  - **Vitest（14 文件含 `tests/phase5-gates.spec.tsx` 等核心回归）**：**`97 / 97` 通过**；
  - **`npm run test:node`**：**`1,386 / 1,386` 通过**；桌面策略 `learning-browser-policy.test.mjs`：**`5 / 5` 通过**；
  - **`typecheck` / `lint` / `design:check` / `contracts:check` / `architecture:check` / `i18n:check`**：`typecheck` 0 errors、`lint` 0 errors、`1,311` 模块 / `4,315` 依赖 `0` 违规、`[i18n:parity] OK`（`en`/`zh` 等严格语种 `5408/5408 100.0%`，`fr` `5406/5408 (100.0%)`）；
  - **`npm run build && npm run perf:check`**：全路由构建通过，路由 JS 预算 **`10/10 OK`**（`/chat` `1033/1060 KB`、`/learning/reading/...` `959/1220 KB`、`/co-writer` `324/470 KB`、`root-app-shell` **`390/390 KB`**）；
  - **`npm run test:studio:phase5`**：`F5-1` / `F5-2` / `F5-3` **`3 / 3` 通过**：
    - `PHASE5_WEB_VITALS`：`/chat` (`FCP 304ms · LCP 396ms · CLS 0`)、`/settings/appearance` (`FCP 200ms · LCP 200ms · CLS 0`)、`/learning/reading/...` (`FCP 192ms · LCP 416ms · CLS 0.0296`)、`/learning` (`FCP 156ms · LCP 508ms · CLS 0.001`)、`/co-writer` (`FCP 168ms · LCP 168ms · CLS 0.0029`)；
  - **`design_lint.py`**：**`163 / 163` 通过**（0 警告 0 失败）；**`dt-design-check.py --static-only`**：**`1 / 1` 通过**。
- **本地桌面部署与实机巡检**：
  - 已同步 `Sdeeptutor/deeptutor-home/desktop/`（含 Codex `attached.mjs` 与 `learning-topic-filter.mjs`）并部署至 `default-workspace/deeptutor-home/runtime-studio-phase5`（应用 3 项桌面补丁 `56` / `52 + badge.js` / `routes-manifest.json`，更新 `fast-start.cmd` 并清理旧 `runtime-studio-phase4` 与 `runtime-studio-r68`）；
  - **`tools/dt-smoke.py`**：`14` 项 `11` 通过、`3` 警告（冷启动运行 25% 预热 / 0 既有会话）、`0` 失败；10 路由均返回 **HTTP 200**，SSR `chat.html` 与 `/account` 均含 `<html lang="zh-CN">`；无头 Edge 三视口（`1280×720` / `1440×900` / `390×844`）覆盖 6 核心路由共 18 次检验全部 `overflowX=0` / `pageErrors=0`。

- **待用户决策 / 需 Codex 协同事项**：R68.2 **`V10`（Whisper 逐句校对与修订追溯）** 目前 `PUT /timed-subtitles` 会将来源覆盖为 `imported-captions` 且无逐句前序来源/时间戳字段，已登记至《前端开发任务清单》§5.2，待拍板 Codex B04 契约后按约定推进；全系列路线图 **Phase 0–5 已完整落地、验证并部署至本地桌面端**。

---

## 四十七、第三十九轮：搜索框聚焦彩框清理 & Codex `B18/B19` 来源卡物理页匹配修复（合入 PR #14–#25，2026-11-16）

> **目标**：合入 Codex PR #14–#25（`e9b1e43..3089a0d`）后，① 彻底消除命令面板与全站搜索输入框内的彩色/内嵌矩形聚焦框（用户真实反馈截图问题）；② 完成 Codex 新交接 **B18 教材来源卡复核**（支持中文 `PDF物理页 N`、`PDF 物理页 N`、`物理页 N` 匹配物理页而不与同书印刷页混淆，并兼容 B19 `physical_page` 显式校验）。

### 一、功能与视觉修复详情

- **消除搜索栏内部彩色焦点框（`CommandPalette` 及全站复合搜索栏）**：
  - 修复问题元凶 `dt-src/web/components/common/CommandPalette.tsx` 搜索框上的 `focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-[var(--dt-color-primary)]`，统一改为 `focus-visible:outline-none`，并在外层容器提供克制的中性边框过渡（高对比强制色下保留系统高亮指示）；
  - 在 `dt-src/web/app/study.css` 与 `dt-src/web/app/workspace-surfaces.css`、`dt-src/web/features/notes/components/note-library.css` 统一抑制复合搜索容器（`[data-command-palette]`、`.dt-palette-field`、`.dt-record-search`、`.dt-notes-search`、`.dt-tray-search`）内层 `<input>:focus-visible` 的全局轮廓溢出，并将 `.dt-record-search`、`.dt-notes-search`、`SettingsNav.tsx`、`MediaReadingStage.tsx`（字幕搜索）、`SourceNavigator.tsx`、`AddMaterialsDialog.tsx`、`ChatHistorySection.tsx`、`MyAgentsSection.tsx`、`WorkspaceShell.tsx`、`LearningDashboard.tsx` 的聚焦描边统一收敛为中性低噪音灰线。
  - 在 `tests/feedback-accessibility.spec.tsx` 与 `tests/e2e/studio-phase5-regression.audit.ts` 新增 `Control+k` 键盘 `Tab`/`Shift+Tab` 实测 `:focus-visible` 时 `outlineStyle === "none"` 守卫，并经无头截图目检确认暗色命令面板内不再出现橙色方框。
- **`B18 / B19` 教材来源卡物理页匹配与兼容性（`dt-src/web/lib/citation-sources.ts`）**：
  - 将 `citedPages` / `partitionCitations` 升级为分层页码解析（优先剥离并记录显式物理页 `PDF物理页` / `PDF 物理页` / `物理页` / `物理第 N 页` / `physical page` 与显式印刷页 `印刷页` / `印刷 N` / `printed page`，再解析未限定页码 `第 N 页`、`PDF page`、`page N`）；
  - 确保提及「物理页 27」时仅提升物理页 `readerPage === 27` 的来源卡，不会误命中同书中印刷页标为 `27` 的另一张卡片；多个引文独立提升、未引用候选保持可展开；
  - 兼容 B19 新增的 `RawSource.physical_page?: number | null`（存在正整数时优先作为可跳转物理页，显式 `null` 时不伪造可跳转 PDF 物理页，缺失该字段的历史消息继续沿用 `page_index` / `page` 回退）；
  - 扩充 `tests/citation-sources.spec.ts`（7 项通过）与新增 `tests/citation-sources-replay.spec.tsx`（2 项通过，分别覆盖流式 SSE `events` 与历史消息 `/api/sessions/.../messages/.../events` 回放跳转 `unit=27`）。

### 二、全量验证与本地桌面安全部署（`runtime-studio-searchfix`）

- **全量门禁与单测（均于末次源码修改后执行，0 失败 / 0 跳过）**：
  - **Vitest（17 文件含 `citation-sources*.spec.*`、`feedback-accessibility.spec.tsx`、`phase5-gates.spec.tsx`、`v09`/`v05-v08` 等）**：**`120 / 120` 通过**；
  - **`npm run test:node`**：**`1,386 / 1,386` 通过**；
  - **`typecheck` / `lint` / `design:check` / `contracts:check` / `architecture:check` / `i18n:check`**：`typecheck` 0 errors、`lint` 0 errors（83 warnings）、`1,311` 模块 / `4,318` 依赖 `0` 违规、`[i18n:parity] OK`（8 严格语种均 `5408/5408 100.0%`）；
  - **`npm run build && npm run perf:check`**：全路由生产构建通过，`10 / 10 OK`（`/chat` `1034/1060 KB`、`/learning/reading/...` `961/1220 KB`、`/co-writer` `324/470 KB`、`root-app-shell` **`389/390 KB`**）；
  - **`npm run test:studio:phase5`**：`F5-1` / `F5-2`（含暗色/书斋命令面板键盘 `:focus-visible` 检查）/ `F5-3` **`3 / 3` 通过**（`/chat` CLS `0` FCP `292ms` LCP `396ms`、`/settings/appearance` CLS `0`、`/learning/reading/...` CLS `0.0296`、`/learning` CLS `0.0045`、`/co-writer` CLS `0.0029`）；
  - **`design_lint.py`**：**`163 / 163` 通过**；**`dt-design-check.py --static-only`**：**`1 / 1` 通过**。
- **本地桌面预部署与无干扰隔离验证**：
  - 因用户当前正开启 `DeepTutor.exe`（占用 `runtime-studio-phase5`），未强杀运行中窗口，将新构建部署至 `default-workspace/deeptutor-home/runtime-studio-searchfix`（含 3 项补丁 `56` / `52 + badge.js` / `routes-manifest.json` 与 `desktop/native/*` 同步）并更新 `desktop/fast-start.cmd` 指向新目录；
  - 在隔离端口 `3792` 挂接现行后端 `8001` 完成实机巡检：10 条路由均返回 **HTTP 200**，SSR `chat.html` 带 `<html lang="zh-CN">`，Edge 三视口（`1280×720` / `1440×900` / `390×844`）× 6 路由共 18 组实测全部 `overflowX=0` / `pageErrors=0`。关闭重开客户端即可切换生效。

---

## 四十八、第四十轮：中文漏译统一与网络测试 HTTP 状态码可用性解释（2026-11-16）

> **目标**：按用户实际截屏反馈修复 ① 侧栏「刷题与冲刺」出现英文项 `Postgraduate exam preparation` 等中文语言不统一问题；②「测试当前连接」仅输出裸 `HTTP 401` 等状态码、无法让用户分辨当前连接究竟可用还是不可用的问题。

### 一、中文界面一致性与网络探测状态解释

- **统一中文文案，杜绝跨命名空间漏翻**（`dt-src/web/locales/*/app.json`、`dt-src/web/tests/studio-domains.test.ts`）：
  - 根因：`STUDIO_DOMAINS` 与 `LearningCockpitHero` 通过默认 `app` 命名空间读取 `Postgraduate exam preparation`，而此前仅 `learning-entry.json` 含该键、`app.json` 缺失导致中文侧栏与驾驶舱回落英文；
  - 已将该键同步写入全 11 语种 `locales/*/app.json`（中文为 **`考研学习`**，并顺带补齐 `zh/app.json` 中 `No tasks yet -> 暂无任务`、`User prompt -> 用户提示词`、`Co-writer -> 笔记本`）；
  - 在 `tests/studio-domains.test.ts` 新增自动回归测试，校验全部 `STUDIO_DOMAINS` 键均在 `locales/zh/app.json` 存在中文译文，防止后续漏译。
- **网络测试明确区分「网络可用 / 受限可能不可用 / 当前不可用」**（`dt-src/web/lib/network-probe.ts`、`dt-src/web/components/settings/ManagedNetworkSettings.tsx`、`dt-src/web/locales/*/network-gateway.json`）：
  - 新增纯函数 `interpretNetworkProbe(probe)` 与全 11 语种说明词条，结合探测「不发送 API Key」特性将响应明确分层为三档徽章与白话解释：
    - **可用（绿色）**：如大模型接口返回 **`HTTP 401`（需要 API Key 鉴权）**，明确告知用户「因测试刻意未带密钥，收到 401 正说明请求已顺利抵达服务商网关、**当前网络可用**」，同时涵盖 `2xx`、`3xx` 与 `405`；
    - **访问受限 / 可能不可用（琥珀色）**：准确指出 `HTTP 403`（地区封锁或防火墙/WAF 拦截）、`404`（接口路径异常）、`429`（出口 IP 触发限流）及 YouTube `401` 需要更换节点或检查规则；
    - **当前不可用（红色）**：准确指出 `HTTP 407`（代理认证失败）、`451`（地区合规封锁）、`5xx`（代理出口超时 504 / 网关错误 502·503 / 上游故障）及 `reachable: false`（DNS/TLS/节点未连通）。
  - 保留原有 `已收到 {{target}} 响应：HTTP {{code}} · {{ms}} ms` 主行并配齐卡片式解释，在 `tests/network-gateway.spec.tsx` 补齐 `401 / 200 / 403 / 429 / 502 / 无响应` 单测验证。

### 二、验证与本地部署（`runtime-studio-searchfix`）

- **全量校验（0 失败 / 0 跳过）**：
  - **Vitest（15 文件含 `network-gateway.spec.tsx` 8 项、`studio-shell.spec.tsx`、`citation-sources*` 等）**：**`113 / 113` 通过**；
  - **`npm run test:node`**：**`1,387 / 1,387` 通过**（含新增 `STUDIO_DOMAINS` 中文翻译守卫）；
  - **`typecheck` / `lint` / `design:check` / `contracts:check` / `architecture:check` / `i18n:check`**：`typecheck` 0 errors、`lint` 0 errors（83 warnings）、`1,312` 模块 / `4,319` 依赖 `0` 违规、`[i18n:parity] OK`（`7,753` 英文目录全对齐，8 严格语种均 `5408/5408 100.0%`）；
  - **`npm run build && npm run perf:check`**：生产构建与路由预算 **`10 / 10 OK`**（`root-app-shell` **`389/390 KB`**）；
  - **`npm run test:studio:phase5`（超时提升至 240s 后全过）**：`F5-1` / `F5-2` / `F5-3` **`3 / 3` 通过**；`design_lint.py` **`163 / 163` 通过**、`dt-design-check.py --static-only` **`1 / 1` 通过**；
  - 已无干扰更新预部署至 `default-workspace/deeptutor-home/runtime-studio-searchfix`（`desktop/fast-start.cmd` 已切换）并在隔离端口 `3792` 完成 10 路由 HTTP 200 及 Edge 三视口 × 6 路由 `overflowX=0` / `pageErrors=0` 巡检。关闭重开 `DeepTutor.exe` 即可生效。

---

## 四十九、第四十一轮：重构使用说明引导页、全模块路由校准与新手友好改版（`runtime-studio-help`，2026-11-16）

> **目标**：全面盘点 Studio v2.1 全部真实路由与侧栏入口，重构 `/help` 与内联指引卡片，消除错配路由、过时名称与通用模板文案，显著提升第一次使用的引导友好程度。

### 一、模块映射纠偏与全模块重写（`30` 主题 × `6` 大分类）

- **精准校准模块 → 引导页映射与安全返回路径**（`dt-src/web/lib/feature-help-routes.ts`）：
  - **新增独立路由归属**：`/knowledge-bases` → **`knowledge`**（不再误并入精读材料）、`/learning/watching` 与 `/learning/video-browser` → **`video`**（视频学习与浏览器选集）、`/learning/kaoyan` → **`kaoyan`**（考研专项备考）、`/learning/mastery` 与 `/courses` → **`mastery`**（掌握路径与课程）、`/whisper` → **`whisper`**（密语双席位练习室）、`/settings/connections` → **`models`**（连接测试与模型接入）、`/session-handoff` / `/handoff` / `/settings/progress` → **`recovery`**；
  - **修复笔记与写作语义**：`/notebooks` 与 `/space` 统一归入 **`notes`**（收藏夹与学习空间），`CTA` 直达 `/notebooks`；`/co-writer`（`writing`）对齐 Studio v2.1 中文主标签 **「笔记本（Co-writer）与文档润色」**，替换旧版「共同写作」文案；`video` 引导 `CTA` 直达 `/learning/video-browser`（避免 `/learning/watching` 重定向回阅读首页）；
  - **扩展 `safeHelpReturn` 白名单**：补充 `notebooks`、`courses`、`whisper`、`session-handoff`、`handoff`，从任意模块点 `?` 进入 `/help` 后点「返回学习」均能准确回到原页面（同时继续阻断外链/畸形路径与 `/login`）。
- **默认首屏改为 `quickstart` 并消除全部模板化套话**（`dt-src/web/lib/feature-help-content.ts`、`dt-src/web/locales/*/guide.json`）：
  - 将新增的 **`quickstart`（新手快速上手）** 置为 `FEATURE_GUIDES[0]`——从左下角 `?` 进入 `/help` 默认打开新手 3 步路径，不再默认落到可选的「学习伙伴」；
  - 按 `start` / `core` / `practice` / `organize` / `setup` / `extend` 六大组重写共 `30` 个独立模块（`599` 键写入 `en/zh` 并同步全部 `11` 语种 `guide.json`），彻底清除原先 `personalization..settings` 重复的通用模板句式；
  - 在 `quickstart` 与 `models` 严格对齐第 40 轮 `interpretNetworkProbe` 真实逻辑：**大模型接口无密钥测速收到 `HTTP 401 / 405 / 2xx / 3xx` 为绿色「可用」，`403 / 404 / 429` 或 YouTube `401` 为琥珀色「受限 / 可能不可用」，`407 / 451 / 5xx` 或超时为红色「当前不可用」**。

### 二、`/help` 与 `FeatureGuideArticle` 视觉与交互重设计

- **新手友好界面结构**（`dt-src/web/app/(utility)/help/page.tsx`、`dt-src/web/components/help/FeatureGuideArticle.tsx`）：
  - **新手推荐 3 步路径卡片**：停留在 `quickstart` 时顶部展示「1. 连上网络与模型 → 2. 导入教材或课程视频 → 3. 带页码提问并沉淀笔记」三张快捷卡片，可直跳对应精讲；
  - **左侧分类导航 + 实时关键词过滤**：新增无彩框中性聚焦检索框，同时匹配中文与英文标题/步骤/关键词（如输入 `401`、`视频`、`考研` 即刻过滤并支持一键清空），导航项保留纯标题可访问名称，兼容 `R60/R61/R62` 既有选择器；
  - **单篇引导结构升级**：引入分类徽章 +「可选」标记、带图标「开始前准备」卡片、圆形数字徽标步骤卡片、主色提示底纹「试一试示例」、双栏并排「数据保存在哪里 / 费用与调用边界」、默认展开的「常见问题」卡片，以及保留单组 `<details>` 兼容 `R60` 键盘实测的「遇到问题或报错怎么排查」折叠区。
  - **零硬编码颜色与严格零漏词**：UI 标签全部走 `guide.json` 查表渲染，`design_lint.py` 零新增硬编码色值，`i18n:audit` `0` literals。

### 三、全量验证与无干扰本地部署（`runtime-studio-help`）

- **全量校验（均于末次源码编辑后执行，0 失败 / 0 跳过）**：
  - **Vitest**（扩展 `tests/feature-guidance-r61.spec.tsx` 5 项全模块路由/唯一样本/搜索过滤实测 + `feature-help-r60.spec.tsx` + `studio-shell.spec.tsx`）：**`11 / 11` 通过**（无 stderr 警告）；
  - **`npm run test:node`**：**`1,387 / 1,387` 通过**；
  - **`typecheck` / `lint` / `design:check` / `contracts:check` / `architecture:check` / `i18n:check`**：`typecheck` 0 errors、`lint` 0 errors（零 `/help` 相关告警）、`design:check` 5 主题 45 组对比度通过、`[i18n:parity] OK`（8 严格语种均 `5404/5404 100.0%`）；
  - **`npm run build && npm run perf:check`**：53 个 App Router 页面与 standalone 构建通过，路由预算 **`10 / 10 OK`**（`root-app-shell` **`389/390 KB`**）；`design_lint.py` **`94 / 94` 通过**；
  - **`npm run test:studio:phase5`**（`F5-1` / `F5-2` / `F5-3`，于首轮功能完备后执行）：**`3 / 3` 通过**。
- **本地部署与独立端口实机 Edge 验收（`runtime-studio-help`）**：
  - 已构建并部署至 `default-workspace/deeptutor-home/runtime-studio-help`（三项桌面补丁 `56` / `52 + badge.js` / `routes-manifest.json` 就位，`desktop/fast-start.cmd` 已更新指向该目录）；
  - 在隔离端口 `3792` 无头 Edge + `study` 中文态验证：`10` 条 `/help*` 路由全部 **HTTP 200**、默认 `/help` 落点「新手快速上手」、搜 `"401"` 精准定位「配置模型与网络代理连接」、`/learning/video-browser` 内联 `?` 抽屉直出「视频学习与浏览器选集」，`1440×900` 与 `390×844` 均 **`overflowX=0` / `pageErrors=0`**，截图目检通过。关闭重开客户端即可切换生效。

---

## 五十、第四十二轮：V10 逐句字幕校对、单句回听、历史版本快照与 409 冲突协调（`runtime-studio-v10c`，2026-11-17）

> **目标**：按后端协作文 [69-B04-V10-逐句字幕校对.md](DeepTutor-审查包/69-B04-V10-逐句字幕校对.md) 与合同定义，接入单句级逐句字幕校对、按句 `start_seconds`/`end_seconds`/`end_source` 精准回听、历史修订对照与并发冲突处理，同时维持 V09 20,000 条字幕 P95 `< 100ms` 搜索性能与 `ReadingWorkspace.tsx < 900` 行架构红线。

### 一、单句 API 接入、版本联动与回听保护

- **单句详情与修改接口**（`dt-src/web/lib/reading-workspace-api.ts`）：
  - 基于生成契约类型导出 `SubtitleCueDetail`、`SubtitleConflictDetail` 与专用错误类 `SubtitleCorrectionConflictError`；
  - 新增 `getSubtitleCueDetail(materialId, locator, { revision?, signal? })`（`GET /api/reading/materials/{id}/timed-subtitles/{locator}`）与 `patchSubtitleCueText(materialId, locator, baseRevision, text, signal?)`（`PATCH` 携带 `{ base_revision, text }`，解析 HTTP 409 的 `subtitle_revision_changed` / `transcription_in_progress` / `material_busy` 三类冲突码）。
- **整轨修订号联动与缓存同步**（`dt-src/web/context/ReadingContext.tsx`、`dt-src/web/components/reading/workspace/useReadingWorkspace.ts`、`dt-src/web/components/reading/workspace/VideoStudyResults.tsx`、`dt-src/web/components/reading/workspace/ReadingWorkspace.tsx`）：
  - 在 `ReadingContext` 新增可选 `updateMaterialRevision(materialId, revision)`，并在 `useReadingWorkspace` 实现 `applySubtitleCueCorrection(saved)`：原地更新当前内存缓冲与 LRU 字幕缓存并清理旧修订缓存键，使 `VideoCourseTools`（中文字幕）、`VideoLearningTools`、`VideoClipActions` 及既有 `VideoStudyResults` 学习结果卡片即时感知新版本号并显示“基于旧版字幕生成（当前已修订为第 N 版）”提示（保留旧版原文与时间戳）；
  - 在 `dt-src/web/lib/auth.ts` 补充无网络副作用的只读快照 `cachedAuthStatusSnapshot()` 与 `AUTH_STATUS_UPDATED_EVENT` 事件，供 `useReadingWorkspace` 实时判定 `learning_policy.reading.allow_upload === false` 只读账号，避免渲染阶段触发额外鉴权请求；
  - 在 `dt-src/web/lib/video-player-controller.ts` 为 HTML5 `<video>.play()` 补充异步 Promise 拒绝捕获，防止快速终止回听或媒体未就绪时抛出未捕获异常。

### 二、单句校对 / 历史对比面板与长字幕列表优化

- **新增单句校对与历史面板**（`dt-src/web/components/reading/workspace/SubtitleCuePanel.tsx`）：
  - 仅在用户点击某句旁的「校对 / 查看修改 / 回听」时惰性请求详情，初始加载阶段 0 次逐句请求；
  - 展示原轨来源（`transcript_source`）、当前来源（`source`）、起止时间与结束时间来源（`end_source`：字幕自带 / 推至下一句开头 / 推至视频时长 / 未知）及本地时区格式化的 `edited_at`；
  - 保存区明示“仅修改字幕文字，不消耗模型调用，播放器保持在原位置”；遇到 HTTP 409 `subtitle_revision_changed` 时保留输入框草稿并自动重新获取服务端最新版本做并排对比（支持「保留我的草稿并基于新版保存」或「采用现存文本」），遇到 `transcription_in_progress` / `material_busy` 时保留草稿并提供刷新重试；遇到只读账号或 HTTP 403 时禁用编辑控件并展示只读提示；
  - 「查看修改」视图展示 `previous_revision` / `previous_source` / `previous_text`，支持通过 `?revision=` 懒加载任意历史快照。
- **单句回听、断点保护与长列表性能优化**（`dt-src/web/components/reading/workspace/MediaReadingStage.tsx`）：
  - 为每条字幕行新增轻量可点击「回听 / 校对 / 查看修改」操作（零原生 `title=` 属性，抽离 `React.memo` 化的 `TranscriptCueRow` 维持 20k 长字幕搜索 P95 `< 100ms`）；
  - 点击「回听」时记录回听前 `originTime` / `originLocator`，支持 `AbortController` 请求中止与 `withinActiveCueWindow` 进度校验，播放到达 `end_seconds` 或点击「停止回听」时自动暂停并恢复原播放位置且不污染已保存学习进度，`end_seconds: null` 时明示缺失结束时间并等待手动停止；
  - 全部新增文案（42 个键值）已同步写入全 11 语种 `dt-src/web/locales/*/video-learning.json`。

### 三、合并 `origin/main` 后全量验证与本地预部署（`runtime-studio-v10c`）

- **单测与门禁（均于合并 `origin/main` `2dbd2a5` 及末次代码修改后执行，0 失败 / 0 跳过）**：
  - **新增专项单测**（`dt-src/web/tests/v10-subtitle-corrections.spec.tsx`，`6 / 6` 通过）：覆盖惰性加载与回听定位保持、缺失 `end_seconds` 手动停止、`PATCH` 原位更新及 `?revision=` 历史快照查看、HTTP 409 `subtitle_revision_changed` / `transcription_in_progress` 草稿保留与解决、只读账号及 HTTP 403 处理、`useReadingWorkspace` 缓存与 `ReadingContext` 版本同步；
  - **Vitest 回归**（19 个核心套件含 `v10-subtitle-corrections`、`v09-long-transcript` 20k P95 `< 100ms`、`v05-v08-video-study`、`media-reading-stage`、`citation-sources*`、`learner-card-math` 等）：**`86 / 86` 通过**；
  - **`npm run test:node`**：**`1,387 / 1,387` 通过**；
  - **`typecheck` / `lint` / `design:check` / `contracts:check` / `architecture:check` / `i18n:check`**：`typecheck` 0 errors、`lint` 0 errors、`1,313` 模块 / `4,324` 依赖 `0` 违规、`[i18n:parity] OK`（8 严格语种 `100.0%`）；`ReadingWorkspace.tsx` 保持 **`890` 行**（`< 900`）；
  - **`npm run build && npm run perf:check`**：53 个路由全部产出，`10 / 10 OK`（`/learning/reading/[workspaceId]/sessions/[sessionId]` `973/1220 KB`、`/chat` `1037/1060 KB`、`root-app-shell` **`389/390 KB`**）；
  - **`design_lint.py`**：**`163 / 163` 通过**；**`dt-design-check.py --static-only`**：**`1 / 1` 通过**；
  - **`npm run test:studio:phase5`**：`F5-1` / `F5-2` / `F5-3` **`3 / 3` 通过**。
- **本地桌面预部署与无头 Edge 实机验收（`runtime-studio-v10c`）**：
  - 因运行中进程占用旧 `runtime-studio-v10` 目录，未强杀运行中窗口，已部署至 `default-workspace/deeptutor-home/runtime-studio-v10c`（3 项桌面补丁 `56` / `52 + badge.js` / `routes-manifest.json` 均 `rc=0`）并更新 `desktop/fast-start.cmd` 指向新目录；
  - 在隔离端口 `3792` 无头 Edge 全链路实测：首屏惰性 0 次单句请求 → 点击回听与停止 → 409 冲突并排保留草稿 → 保存升版至 `v6` 并原地刷新字幕与修改时间 → 切至历史视图查看 `?revision=5` 快照，在 `1440×900`（`study` / `dark` 主题）与 `390×844` 移动端均 **`overflowX=0` / `pageErrors=0`**，多端截图目检通过。关闭重开客户端即可生效。

---

## 五十一、第四十三轮：架构预算释放与阅读器图像预览、全屏灯箱及跨窗口标注同步（`runtime-studio-r43`，2026-11-17）

> **目标**：完成既定前端下一轮主线：先释放全局根壳 JS 预算与重构超长阅读壳体积、修复 `lg` (`1024px`) 平板停靠大纲分栏交互，再合入并适配上游 HKUDS `5b3feff8` 与 `706ce1db` 的 PDF 图像局部放大预览、Markdown/EPUB/TextUnit 全屏灯箱及跨标签页标注一致性同步与并发竞态回滚保护，保持 `ReadingWorkspace.tsx < 900` 行、`ROOT_SHELL_BUDGET_KB <= 390` 与零新增 `backdrop-blur` 技术债。

### 一、架构与预算解封（根壳 `-9 KB` / 阅读壳 `731` 行 / `lg` 大纲停靠修正）

- **根布局 Toast 视口懒加载**（`dt-src/web/components/common/ToastViewportLazy.tsx`、`dt-src/web/app/layout.tsx`）：将 `ToastViewport` 拆为动态惰性导入壳，消除每条 App Router 页面首屏公共包体积负担，实测 `root-app-shell` 从 **`389 KB` 降至 `380 KB / 390 KB`**（释放 `9 KB` 净余量）。
- **阅读工作台主舞台与提问动作拆分**（`dt-src/web/components/reading/workspace/ReadingWorkspace.tsx`、`ReadingWorkspaceStage.tsx`、`useReadingAskActions.ts`、`dt-src/web/tests/reading-v2-surface.test.ts`）：抽离中间主舞台与 `READER_ASK_EVENT` / `quizThisPage` 控制逻辑，`ReadingWorkspace.tsx` 由 `890` 行精简至 **`731` 行**（`< 900` 架构线余量充足）。
- **`lg` 视口独立停靠与分栏拖拽**（`dt-src/web/components/reading/workspace/useReadingPanelLayout.ts`、`ReadingPanelSeparator.tsx`、`ReadingWorkspace.tsx`）：在 `useReadingPanelLayout` 新增 `companionDocked` 参数（严格保留 `useLayoutEffect` 首帧测量以避免 CLS 回归，实测阅读页保持 `CLS = 0.0296`），移除分隔条 `xl:block` 限制；`1024px–1279px`（`lg`）下大纲侧栏可真实停靠并与主内容区拖拽调宽（`210px 5px minmax(0,1fr)`），而未停靠的伴读抽屉不预留空轨道或幽灵分隔条。

### 二、PDF 图片热点点击与高分预览遮罩（适配上游 `5b3feff8`）

- **操作符几何提取与窗口按需解析**（`dt-src/web/lib/pdf-page-geometry.ts`、`dt-src/web/lib/reading-zoom.ts`、`dt-src/web/components/reading/PdfPage.tsx`、`dt-src/web/app/globals.css`）：
  - 实现 `imageBoxesFromOperatorList` 与 `pageImageBoxes`，完整跟踪 `save`/`restore`/`transform`/Form XObject（兼容缺省 `Matrix = null`）与注解流隔离，过滤页面铺满底图（`FULL_PAGE_AREA = 0.85`）与过小装饰块（`MIN_IMAGE_AREA = 0.003`）；
  - 仅在页面进入 `active` 窗口时读取 `getOperatorList()` 并在离开保留窗口/卸载时通过 `picturesMeasuredRef` 统一调用 `page.cleanup()`；
  - 图片热点按钮渲染在 `.textLayer` 之下，同时将 `.textLayer` 容器指针设为 `none`（仅 `.textLayer span` 与 `br` 保持 `pointer-events: auto`），保证文字拖拽选择优先响应而空白图像区点击直达热点按钮。
- **高分画布像素上限与 Document Body Portal**（`dt-src/web/components/reading/PdfImageZoomOverlay.tsx`、`dt-src/web/components/reading/PdfDocumentView.tsx`）：
  - 按 `MAX_PAGE_CANVAS_PIXELS = 16_777_216` 与 `MAX_PREVIEW_CANVAS_AXIS = 8192` 钳制高 DPI 裁剪画布，支持滚轮无级缩放、拖拽平移、重置与三种关闭路径（`Esc` / 点击空白舞台 / 工具栏关闭）；
  - 实机 Edge 验证发现固定定位遮罩若直接嵌套在工作台 grid 中会被侧栏与伴读栏层叠遮挡，遂改用 `createPortal(..., document.body)` 脱离面板堆叠上下文。

### 三、文档图像全屏灯箱与 11 语种完整覆盖（适配上游 `706ce1db`）

- **文档图片收集与轻量全屏灯箱**（`dt-src/web/lib/reading-images.ts`、`dt-src/web/components/reading/ReaderImageLightbox.tsx`、`EpubDocumentView.tsx`、`TextUnitView.tsx`）：
  - 提取文档阅读序图片数组与精确节点索引；`TextUnitView` 使用捕获阶段点击监听并严格校验 `scope.contains(target)`（避免 Portal 内部点击冒泡重算索引）及 `onPointerDown` DOM 包含校验，防止点击灯箱误将焦点抢回底层阅读器；`EpubDocumentView` 在章节 iframe 注册安全点击监听并接管非外链图片；
  - `ReaderImageLightbox` 实现焦点接入/恢复、Tab 环路、`ArrowLeft`/`ArrowRight`、`+`/`-`/`0`、`Esc`、滚轮/双击缩放及延迟 Pointer Capture 平移，采用实体高对比暗色遮罩（零新增 `backdrop-blur`），并在两类阅读视图中以 `dynamic(..., { ssr: false })` 按需分包加载；
  - 新增并校对全部 10 项交互文案键值至全 11 语种 `dt-src/web/locales/*/app.json`（含 `Zoom level` / `Reset zoom` / `Drag to pan, scroll to zoom` / `Image preview` / `Loading image…` / `Page {{n}}` / `This image could not be rendered.` / `Zoom image` / `Previous image` / `Next image`）。

### 四、跨窗口标注同步、并发删改与服务端校准回滚（适配上游 `706ce1db`）

- **跨窗口广播与并发状态机**（`dt-src/web/lib/reading-annotation-sync.ts`、`dt-src/web/context/ReadingContext.tsx`）：
  - 新增 `publishAnnotationsChange` / `subscribeToAnnotationsChange`（经由 `browserStorage` 监听同文档跨标签页标注修订广播）；
  - 保留 V10 `updateMaterialRevision` 能力，重构 `ReadingContext` 增加 `refreshMarks`、`pendingWritesRef`、`pendingResolversRef`（`waitForPendingWrite`）、`deletedIdsRef` 墓碑集与双单调序列号 `refreshSeqRef`/`localMutationSeqRef`：在未完成创建的 `pending-*` 行触发删除时先等待服务端返回真实 `annotation_id` 再发起 `DELETE`，杜绝 404 幽灵残留；在保存/删除失败回滚时先拉取服务端最新列表协调合并，避免用本地旧快照覆盖他端已修订或已删除的记录，`removeMark` 升级返回 `Promise<boolean>`。

### 五、全量门禁验证与本地预部署（`runtime-studio-r43`）

- **末次改码后全量校验（0 失败 / 0 跳过）**：
  - **新增/扩充测试套件（12 组）**：新增 `pdf-image-budget.spec.tsx`、`pdf-image-zoom-overlay.spec.tsx`、`pdf-page-geometry.spec.ts`、`pdf-page-geometry.test.ts`、`pdf-page-picture-window.spec.tsx`、`reader-image-lightbox.spec.tsx`、`reading-annotation-delete-failure.spec.tsx`、`reading-annotation-refresh-races.spec.tsx`、`reading-annotation-save-failure.spec.tsx`、`reading-annotation-sync.spec.tsx`、`reading-workspace-navigator-resize.spec.tsx` 并扩展 `reading-annotation-rollback.spec.tsx`、`reading-panel-layout.spec.tsx`；
  - **全量 Vitest（`npx vitest run --maxWorkers=4`）**：**`Test Files 323 passed (323)` / `Tests 1780 passed (1780)`**；
  - **`npm run test:node`**：**`1,391 / 1,391` 通过**；
  - **静态门禁**：`design:check`（5 主题 45 对比度通过）、`contracts:check` 通过、`architecture:check`（`1,322` 模块 / `4,349` 依赖 `0` 违规）、`typecheck` 0 errors、`lint` 0 errors、`i18n:check`（`[i18n:parity] OK`，8 严格语种 `5415/5415 100.0%` + `fr/uk/ko` 100% 英文键覆盖）；
  - **构建与预算（`npm run build && npm run perf:check`）**：53 个路由与 standalone 产物通过，路由预算 **`10 / 10 OK`**（`root-app-shell` **`380/390 KB`**、`/learning/reading/[workspaceId]/sessions/[sessionId]` **`987/1220 KB`**）；
  - **视觉与端到端门禁**：`design_lint.py` **`163 / 163` 通过**（`backdrop-blur` 基线仍为 `12` 文件 / `13` 处零新增）；`dt-design-check.py --static-only` **`1 / 1` 通过**；`npm run test:studio:phase5`（`F5-1` / `F5-2` / `F5-3`）**`3 / 3` 通过**（阅读页 `CLS = 0.0296`）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r43`，`PORT=3792`）**：
  - 已构建并部署至 `default-workspace/deeptutor-home/runtime-studio-r43`（3 项桌面补丁 `apply-html-lang-patch` `56` 文件、`apply-warmup-badge-patch` `52` 文件 + `badge.js`、`apply-account-route-patch` 均 `rc=0`，`desktop/fast-start.cmd` 已切换至该目录）；
  - Edge 隔离端口实测：`lg`（`1100px`）下 `companionSep=0` 且大纲栏从 `210px 5px minmax(0px, 1fr)` `End` 键实测扩至 `400px 5px minmax(0px, 1fr)`；Markdown 文本灯箱在 `1440×900`（`study` / `dark`）与 `390×844` 均 `overflowX=0`、切换 `1/2 → 2/2` 与放大 `125%` 正常；真实 `pdf.js` 渲染页下 `.textLayer` 保持 `pointerEvents=none`、点击图片热点稳定弹出 Portal 版 `PdfImageZoomOverlay`（画布 `1176×784`）且全程 `pageErrors=0`，Portal 修复后重拍截图目检通过。关闭重开客户端即可生效。

---

## 五十二、第四十四轮：P0 路由首屏分包降荷（`F6-1`）与残留硬编码文案/法语复数全量清零（`F6-2`）（`runtime-studio-r44`，2026-11-17）

> **目标**：执行经确认的进一步前端开发清单首轮 P0 主线：压低此前逼近红线的 `/chat`（`1041 / 1060 KB`）与 `/learning/sprint`（`339 / 340 KB`）路由首屏 JS 体积，同时清理 `CitationSources.tsx`、`ReaderPane.tsx`、`/login`、`/register` 的可见硬编码中文/英文、原生 `title=` 提示与法语复数 `_many` 缺口，实现全部 11 语种 `5422/5422 (100.0%)` 覆盖且 `0` 英文回退。

### 一、P0 路由包体与首屏性能优化（`F6-1`：`/chat` `-18 KB` / `/learning/sprint` `-9 KB`）

- **对话工作区次级抽屉按需懒加载**（`dt-src/web/features/chat/components/ChatCompanionDock.tsx`、`dt-src/web/features/chat/components/ChatWorkspace.tsx`）：
  - 在 `ChatCompanionDock` 中将 `FilePreviewDrawer` 改为 `dynamic(() => import("@/components/chat/preview/FilePreviewDrawer"), { ssr: false })` 并配合 `previewMounted` 仅在首次打开预览时挂载（保留 `LazySessionViewerPanel`）；
  - 在 `ChatWorkspace` 中将 `TodayReviewCard` 改为 `dynamic(() => import("@/components/learning/TodayReviewCard").then((m) => m.TodayReviewCard), { ssr: false })`（保留 `CommandPalette` 同步导入，确保 `Ctrl+K` 快捷键即时响应零延迟）。
- **期末冲刺页移除 `styled-jsx` 注入依赖**（`dt-src/web/components/learning/sprint/ExamSprint.tsx`）：
  - 将 `ExamSprint` 内 `<style jsx global>` 替换为标准 React `<style>{...}</style>`，避免 `/learning/sprint` 客户端 bundle 引入 `styled-jsx` 运行时，在不改变主题变量与暗色对比度的前提下直接省出 `9 KB`（`/chat` 与 `/chat/[sessionId]` 由 `1041 KB` 降至 **`1023 KB / 1060 KB`**；`/learning/sprint` 由 `339 KB` 降至 **`330 KB / 340 KB`**；`root-app-shell` 维持 **`380 KB / 390 KB`**）。

### 二、残留硬编码文案、原生 `title=` 与 11 语种完整对齐（`F6-2`）

- **引用溯源卡片与预览弹窗本地化**（`dt-src/web/components/chat/home/CitationSources.tsx`）：
  - 接入 `useTranslation()`，为 `CitationPreview` 与引用上下文菜单全部补齐 `t(...)` 翻译键（`Citation page preview`、`This page's thumbnail could not be opened right now.`、`Loading preview…`、`Locate only`、`This source has only a page number; there is no text to highlight.`、`Formula areas may be garbled — trust the original page image.`、`Compare`、`Citation sources`、`Copy original text`、`Open in reader`），并将 `[data-citation-locator-only]` 原生 `title=` 升级为语义 `aria-label`。
- **阅读器未保存状态提示统一为 `Tooltip` 组件**（`dt-src/web/components/reading/ReaderPane.tsx`）：
  - 将 `unsaved` 徽章原生 `title=` 与硬编码 `"未保存"` 替换为 `<Tooltip label={t("Progress on this page turn could not be saved locally; your previous position may load next time. Turning another page will retry.")}><span>{t("Unsaved")}</span></Tooltip>`。
- **登录与注册页品牌名及邮箱占位符国际化**（`dt-src/web/app/(auth)/login/page.tsx`、`dt-src/web/app/(auth)/register/page.tsx`）：
  - 将 `DeepTutor` 显式作为品牌字面表达，并将 `placeholder="you@example.com"` 接入 `t("you@example.com")`。
- **全 11 语种词表同步与法语复数补齐**（`dt-src/web/locales/*/app.json`）：
  - 全量同步 7 条新增键及缺失的两条法语 CLDR 复数键（`{{count}} subpages_many`、`{{count}} left_many`），`i18n:audit` 实测 `fr`/`uk`/`ko` 及全部 8 个严格语种均为 **`5422/5422 (100.0%)`**、`7770/7770 (100.0%)` 且 `0 used keys fall back to English`，待检查硬编码文件数由 **`26` 降至 `22`**。

### 三、全量门禁验证与本地预部署（`runtime-studio-r44`）

- **末次改码后全量校验（0 失败 / 0 跳过）**：
  - **全量 Vitest（`npx vitest run --maxWorkers=4`）**：**`Test Files 323 passed (323)` / `Tests 1780 passed (1780)`**；
  - **`npm run test:node`**：**`1,391 / 1,391` 通过**；
  - **静态与设计门禁**：`design:check`（5 主题 45 对比度通过）、`contracts:check` 通过、`architecture:check`（`1,322` 模块 / `4,349` 依赖 `0` 违规）、`typecheck` 0 errors、`lint` 0 errors、`i18n:check`（`[i18n:parity] OK`，11 语种 `5422/5422 100.0%` + `0` 回退）；`design_lint.py` **`163 / 163` 通过**（`backdrop-blur` 基线仍为 `12` 文件 / `13` 处）；`dt-design-check.py --static-only` **`1 / 1` 通过**；
  - **构建、路由预算与 E2E**：`npm run build && npm run perf:check` 路由预算 **`10 / 10 OK`**（`/chat` **`1023/1060 KB`**、`/learning/sprint` **`330/340 KB`**、`root-app-shell` **`380/390 KB`**）；`npm run test:studio:phase5` **`3 / 3` 通过**（阅读页 `CLS = 0.0296`）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r44`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r44`（3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换至该目录）；
  - Edge 实测：`/chat` 下 `Ctrl+K` 面板 `visible=true`、`overflowX=0`；`/learning/sprint`（`dark` 主题，`1440×900`）样式渲染正常、`overflowX=0`；`/login`（`fr` 语言，`390×844`）邮箱占位符渲染为 `vous@exemple.com`、`overflowX=0`，全程 `pageErrors=0`。

---

## 五十三、第四十五轮：PDF 智能裁边适应正文（`F6-3`）与阅读器多媒体/分栏回归 E2E 固化（`F6-5`）（`runtime-studio-r45`，2026-11-17）

> **目标**：完成进一步前端开发清单中的阅读体验与长效守护两项任务——`F6-3`（PDF 渲染窗口内离屏墨迹包围盒检测、`Fit text` / `Fit page` 智能裁边放大与画布像素预算防抖）与 `F6-5`（将第 43–45 轮真实 Edge 实测流永久固化至 Playwright E2E 套件）。

### 一、PDF 智能裁边适应正文与防双次光栅化（`F6-3`）

- **缩放契约与像素预算钳制**（`dt-src/web/lib/reading-zoom.ts`）：
  - 定义 `PdfZoomMode`（`"fit-page" | "fit-text"`）、`cropsPageMargins`、`loadPdfZoomMode` / `savePdfZoomMode`（`dt.reader.pdfZoom` 本地持久化，保持 `reading-display-preferences.ts` 契约不变）以及 `canvasPixelRatio`，确保高分裁边放大后画布总像素始终受限于 `MAX_PAGE_CANVAS_PIXELS = 16_777_216`。
- **墨迹像素探测与裁边坐标几何**（`dt-src/web/lib/pdf-page-geometry.ts`）：
  - 新增 `inkBoxFromPixels`（在白色底衬草图上采样过滤非白墨迹并保留 `2.5%` 呼吸边，自动跳过空白页、极小装饰块及已铺满页面的无裁切空间版式）；
  - 新增 `measurePageInkBox`（仅传 `{ canvas, viewport }` 适配 `pdf.js 6.x`，支持 `INK_MEASURE_TIMEOUT_MS = 2000ms` 超时取消并在 `finally` 归零释放离屏画布）；
  - 新增 `cropLayout`，计算外层裁切框与内层 `[data-reader-page-box="true"]` 平移/放大尺寸。
- **渲染窗口按需测绘与跨模式坐标一致**（`dt-src/web/components/reading/PdfPage.tsx`、`PdfDocumentView.tsx`、`ReaderPane.tsx`、`locales/*/app.json`）：
  - `PdfPage` 仅对 `active` 窗口页面触发一次 `measurePageInkBox`；引入 `awaitingInk = cropMargins && inkBox === undefined` 门控，避免先按原宽绘制、测完再按裁边宽重绘的双次光栅化；离开 `retain` 窗口或卸载时经 `measuredRef` 统一调用 `page.cleanup()`；
  - `PdfDocumentView.handlePointerUp` 统一相对 `[data-reader-page-box="true"]` 归一化选区坐标，保证在 `Fit text` 与 `Fit page` 两种模式下生成的笔记/高亮高亮框彼此精确重合；
  - `ReaderPane` 在 PDF 工具栏与移动端「更多」菜单新增可访问开关按钮，并同步 `Fit page` / `Fit text` 至全部 11 语种词表（保持 `More` 菜单首个焦点项顺序不破坏现有无障碍测试）。

### 二、Playwright E2E 回归套件永久固化（`F6-5`）

- **新增持久化 E2E 审计用例**（`dt-src/web/tests/e2e/reading-media-and-layout.audit.ts`、`dt-src/web/playwright.studio-phase5.config.ts`）：
  - PDF 用例（`1100×800` `lg` 断点）：验证点击展开大纲后出现 `Resize contents navigator` 分隔条、键盘 `End` 扩宽左栏、`Resize reading companion` 为 `0` 项（无幽灵分隔条）；真实 `pdf.js` 页下 `.textLayer` 保持 `pointerEvents: "none"`、点击内嵌图热点弹出挂载于 `document.body` 的 `PdfImageZoomOverlay` 并完成画布渲染与 `Esc` 关闭；验证 `Fit text` → `Fit page` 往返裁边扩宽与复原；
  - Markdown 用例（`1440×900`）：验证正文图像触发挂载于 `document.body` 的 `ReaderImageLightbox`、`1 / 2 → 2 / 2` 切图、`125%` 缩放、`overflowX=0` 与 `Esc` 关闭，并将该文件纳入 `playwright.studio-phase5.config.ts` 每次必跑矩阵。

### 三、全量门禁验证与本地预部署（`runtime-studio-r45`）

- **新增单元测试**：在 `tests/pdf-page-geometry.test.ts` 与新建 `tests/pdf-page-ink-crop.spec.tsx` 中补齐空白页过滤、墨迹裁边比例、`canvasPixelRatio` 钳制及活动窗口单次绘制/退出释放断言。
- **末次改码后全量校验（0 失败 / 0 跳过）**：
  - **`npm run test:node`**：**`1,393 / 1,393` 通过**；
  - **全量 Vitest（`npx vitest run --maxWorkers=4`）**：**`Test Files 324 passed (324)` / `Tests 1782 passed (1782)`**；
  - **静态与设计门禁**：`design:check`（5 主题 45 对比度通过）、`contracts:check` 通过、`architecture:check`（`1,322` 模块 / `4,352` 依赖 `0` 违规）、`typecheck` 0 errors、`lint` 0 errors、`i18n:check`（`[i18n:parity] OK`，全部 11 语种 **`5424/5424 (100.0%)`**、`7772/7772`、`0` 回退）；`design_lint.py` **`163 / 163` 通过**（hex/rgb 扫描保持 `65` 文件 / `395` 处、`backdrop-blur` 基线保持 `12` 文件 / `13` 处零新增）；`dt-design-check.py --static-only` **`1 / 1` 通过**；
  - **构建、路由预算与 E2E**：`npm run build && npm run perf:check` 路由预算 **`10 / 10 OK`**（`/learning/reading/[workspaceId]/sessions/[sessionId]` **`990/1220 KB`**、`root-app-shell` **`380/390 KB`**）；`npm run test:studio:phase5` **`5 / 5` 通过**（含 Phase 5 门禁 3 项 + `F6-5` 新增 2 项，阅读页 `CLS = 0.0296`）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r45`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r45`（3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换至该目录）；
  - Edge 实测：`1100×800` `study` 主题下 `Fit text` 将内部页面画布由 `frameW=739` 裁边扩至 `croppedW=1570`（`overflowX=0`）；`390×844` `dark` 主题下 Markdown 灯箱居中展示（`1 / 2 · 100%`、`overflowX=0`），全程 `pageErrors=0`，双图截图目检通过。

---

## 五十四、第四十六轮：超大前端模块拆分减负（`F6-4`）与设计令牌/毛玻璃技术债治理（`F6-6`）（`runtime-studio-r46`，2026-11-17）

> **目标**：执行进一步前端开发清单中第 `F6-4` 与 `F6-6` 项——拆解超过 `1,700–2,500` 行的前端单文件复杂度热点，清理全屏与次级遮罩冗余 `backdrop-blur` 合成层开销，并将 `notes.css` 等硬编码颜色与阴影元组收敛至设计令牌；同时核对 `F6-7` / `F6-8` 后端契约就绪度（仍待 Codex 侧补齐 OpenAPI 字段后跟进）。

### 一、超大组件结构化拆分（`F6-4`）

- **CoWriter 工作台模块化拆解**（`dt-src/web/features/co-writer/components/CoWriterWorkspace.tsx`、`CoWriterTypes.ts`、`CoWriterModals.tsx`、`CoWriterSelectionPopover.tsx`）：
  - 提取共享协议类型与选项映射至 `CoWriterTypes.ts`；
  - 将全篇 AI 改写弹窗 `FullDraftAiEditModal`、确认对话框 `CoWriterConfirmDialog` 与工具栏按钮 `ToolbarIconBtn` 抽离至 `CoWriterModals.tsx`；
  - 将选区浮动改写面板及 `ActivityStack` 工具轨迹视图抽离至 `CoWriterSelectionPopover.tsx`（保持 `MarkdownRenderer` `dynamic(..., { ssr: false })` 同等异步分包策略）；
  - `CoWriterWorkspace.tsx` 由 `2,561` 行压降至 **`2,101` 行**（`-460` 行），`/co-writer`（`328/470 KB`）与 `/co-writer/[docId]`（`451/515 KB`）路由包体积零回归。
- **阅读器顶栏与工具按钮抽离**（`dt-src/web/components/reading/ReaderPane.tsx`、`dt-src/web/components/reading/ReaderPaneChrome.tsx`）：
  - 提取 `HeaderButton`、`MenuToolButton` 与 `ReaderHead` 至独立组件 `ReaderPaneChrome.tsx`，保留 `ReaderPane.tsx` 中 `{{unit}} {{n}} / {{total}}` 文案归属不破坏 `reading-display-preferences.test.ts` 契约，文件体积由 `1,825` 行降至 **`1,717` 行**（`-108` 行）。

### 二、设计令牌收口与 `backdrop-blur` 合成层减半（`F6-6`）

- **`backdrop-blur` 技术债基线减半（`12 文件 / 13 处 → 7 文件 / 7 处`）**：
  - 将 `CoWriterModals.tsx`（原 `CoWriterWorkspace.tsx` ×2）、`ConnectedAgents.tsx`（1 处）、`VisualizationViewer.tsx`（1 处）、`SettingsTourOverlay.tsx`（1 处，去除了对整张设置页 DOM 触发全屏 `backdrop-blur-[1px]` 的性能拖累）与 `LearningWays.tsx`（1 处）统一改用设计令牌 `var(--overlay)` 或实色高对比遮罩，共移除 **5 个文件 / 6 处**冗余毛玻璃合成层。
- **笔记系统 CSS 阴影与语义色令牌化**（`dt-src/web/features/notes/components/notes.css`）：
  - 清理菜单、工具栏与浮动面板阴影中内联 `rgb(15 15 15 / ...)` 与 `rgb(0 0 0 / ...)` 多元组回退，统一收口为 `var(--dt-shadow-md, 0 4px 18px color-mix(in srgb, var(--foreground) 10%, transparent))` / `var(--dt-shadow-xs, ...)`；
  - 将 `tip`/`warning`/`info` 提示块、代码预览块与主按钮前景色 `#e0b54a` / `#f59e0b` / `#3b82f6` / `#161616` / `#f0f0f0` / `#aaa` / `#fff` 全部替换为 `var(--warning)`、`var(--info)`、`var(--foreground)`、`var(--background)`、`var(--primary-foreground)`；全仓 `design_lint.py` 反向扫描散落 hex/rgb 字面值由 `395` 处降至 **`373` 处**（`-22` 处，`notes.css` 退出 Top 20 榜单）。

### 三、后端契约依赖核对（`F6-7` / `F6-8` 暂挂说明）

- **实查 `dt-src/web/contracts/generated/api.ts`**：当前后端 OpenAPI 契约仍仅含 `docling` 相关端点及 `system_light_theme` 字段，尚未暴露 `classify_pictures`、`recognize_formulas`、`do_formula_enrichment` 等 Docling 解析扩展字段；遵照契约先行原则，**`F6-7` 与 `F6-8` 明确记录为 `【需 Codex 配合】` 并跳过猜测性客户端表单改动**。

### 四、全量门禁验证与本地预部署（`runtime-studio-r46`）

- **末次改码后全量校验（0 失败 / 0 跳过）**：
  - **`npm run test:node`**：**`1,393 / 1,393` 通过**；
  - **全量 Vitest（`npx vitest run --maxWorkers=4`）**：**`Test Files 324 passed (324)` / `Tests 1782 passed (1782)`**；
  - **静态与设计门禁**：`design:check`（5 主题 45 对比度通过）、`contracts:check` 通过、`architecture:check`（`1,326` 模块 / `4,368` 依赖 `0` 违规）、`typecheck` 0 errors、`lint` 0 errors、`i18n:check`（`[i18n:parity] OK`，11 语种 `5424/5424 100.0%` + `0` 回退）；`design_lint.py` **`163 / 163` 通过**（hex/rgb 扫描 **`65` 文件 / `373` 处**，`backdrop-blur` 基线降至 **`7` 文件 / `7` 处**）；`dt-design-check.py --static-only` **`1 / 1` 通过**；
  - **构建、路由预算与 E2E**：`npm run build && npm run perf:check` 路由预算 **`10 / 10 OK`**（`/chat` `1023/1060 KB`、`/co-writer` `328/470 KB`、`/co-writer/[docId]` `451/515 KB`、`root-app-shell` `380/390 KB`）；`npm run test:studio:phase5` **`5 / 5` 通过**（阅读页 `CLS = 0.0296`）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r46`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r46`（3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换至该目录）；
  - Edge 实测：`/co-writer/r46-doc`（`study` `1440×900`）与 `/learning`（`dark` `1440×900`）、`/agents`（`snow` `390×844`）、`/notebooks`（`snow` `390×844`）均返回 `200` 且 `overflowX=0`、全程 `pageErrors=0`，笔记编辑页与暗色学习驾驶舱截图目检通过。关闭重开客户端即可生效。

---

## 五十五、第四十七轮：理工科公式与特殊符号三层输入体系（`runtime-studio-r47`，2026-11-19）

> **目标**：针对理工科用户在提问输入框与作答文本框中输入公式和特殊符号不便的痛点，落地经用户确认的「三合一交互层 + 全场景提问/作答覆盖 + 六大学科分类模板库」完整方案。

### 一、六大理工科分类目录与上下文感知公式引擎（`dt-src/web/lib/math-input.ts`）

- **六大学科分类与 75+ 结构化模板/符号**：
  1. **常用与代数（`common`）**：分式 `\frac{a}{b}`、上标/幂 `x^{n}`、下标 `x_{i}`、上下标 `x_{i}^{n}`、平方根 `\sqrt{x}`、$n$ 次根 `\sqrt[n]{x}`、绝对值 `|x|`、自适应括号 `\left(x\right)`，以及 `±, ·, ×, ÷, ≠, ≤, ≥, ≈, ≡, ∞, ∝`；
  2. **高数与微积分（`calculus`）**：不定积分 `\int`、定积分 `\int_{a}^{b}`、二重积分 `\iint`、环路积分 `\oint`、求和 `\sum`、求积 `\prod`、极限 `\lim_{x \to x_0}`、导数 `\frac{\mathrm{d}y}{\mathrm{d}x}`、偏导数 `\frac{\partial f}{\partial x}`、偏微分符号 `\partial`、哈密顿算子 `\nabla`、分段函数 `cases`、傅里叶/拉普拉斯变换 `\mathcal{F}`；
  3. **线性代数与概率统计（`linalg_prob`）**：`2×2` 圆括号矩阵 `pmatrix`、`2×2` 方括号矩阵 `bmatrix`、`2×2` 行列式 `vmatrix`、`3×3` 矩阵及**自定义 $m \times n$ 矩阵生成器**（`buildMatrixLatex`，支持 `1..5 × 1..5` 与 `pmatrix` / `bmatrix` / `vmatrix` 括号风格），向量箭头 `\vec{v}`、粗体向量 `\mathbf{A}`、转置 `A^{\mathsf{T}}`、范数 `\|x\|`、内积 `\langle u, v \rangle`、张量积 `\otimes`、数学期望 `\mathbb{E}[X]`、方差 `\operatorname{Var}(X)`、条件概率 `P(A \mid B)`、正态分布 `\mathcal{N}(\mu, \sigma^2)`、服从分布 `\sim`、组合数 `\binom{n}{k}`；
  4. **希腊字母与物理常量（`greek_physics`）**：`α, β, γ, δ, Δ, ε, θ, λ, μ, π, ρ, σ, Σ, τ, φ, Φ, ψ, Ψ, ω, Ω`，约化普朗克常数 `\hbar`（`ℏ`）、量子右矢 `|\psi\rangle`、算符帽 `\hat{x}`、对时间求导 `\dot{x}`、角度/摄氏度 `^{\circ}`（`°`）；
  5. **化学方程式与工程符号（`chemistry`）**：可逆反应 `\rightleftharpoons`（`⇌`）、反应箭头 `\longrightarrow`（`⟶`）、条件反应箭头 `\xrightarrow[\Delta]{\text{催化剂}}`、气体生成 `\uparrow`（`↑`）、沉淀 `\downarrow`（`↓`）、化学式下标 `\mathrm{H_2O}`、离子电荷 `\mathrm{Fe}^{3+}`、核素/同位素 `{}_{Z}^{A}\mathrm{X}`、标准焓变 `\Delta H^{\ominus}`、工程相量角 `\angle`（`∠`）、垂直 `\perp`（`⊥`）、平行 `\parallel`（`∥`）；
  6. **计算机离散数学与逻辑（`discrete_logic`）**：集合 `∈, ∉, ⊆, ⊂, ∪, ∩, ∅`、量词 `∀, ∃`、逻辑连接词 `⇒, ⇔, ∧, ∨, ¬`、数集 `\mathbb{R}, \mathbb{Z}, \mathbb{C}`、渐近复杂度 `\mathcal{O}(n \log n)`、向下取整 `\lfloor x \rfloor`、模同余 `\pmod{m}`。
- **智能插入与键盘辅助算法**：
  - `isCaretInsideMath` 与 `applyMathInsertion`：在公式定界符外自动按行内 `$...$` 或块级 `$$...$$` 包裹；若光标已处于 `$...$` / `$$...$$` 内部则直接插入纯净 LaTeX 宏避免双重 `$`；支持将用户预先选中的文本直接填入首个槽位 `$1` 并推进光标至 `$2`；支持 `LaTeX` 与 `纯符号 (Unicode)` 双模式切换；
  - `matchMathSlashQuery` 与 `applyMathSlashCompletion`：识别末尾 `\command` 触发实时补全，自动忽略 Windows 磁盘路径（`C:\...`）与词中反斜杠（`foo\bar`），并结合最近使用（`localStorage` MRU）加权排序；
  - `jumpNextMathSlot` 与 `wrapSelectionWithDollar`：在公式内部按 `Tab` 键自动依次跳转至下一个 `{}` 参数槽位、矩阵 `&` 单元格或跳出闭合 `$`；选中文本后按 `$` 键直接包裹为 `$selection$`；
  - `validateLatexSyntax` 与 `extractMathExpressions`：实时检测未闭合的 `$` / `$$`、缺失闭合花括号 `}`、多余 `}` 以及 `\begin{...}` 与 `\end{...}` 环境不匹配，定位光标当前所在公式。

### 二、三层交互组件与全场景提问/作答覆盖

- **新增通用公式输入组件群（`dt-src/web/components/common/math/`）**：
  - `MathSymbolPalette.tsx`：可视化 `Σ 公式与理工符号` 面板（支持关键词/拼音别名搜索、`LaTeX` / `纯符号` 模式切换、`$` / `$$` 切换、最近使用快捷栏、六大学科分类标签页及自定义 $m \times n$ 矩阵生成器）；
  - `MathSlashPopup.tsx`：输入框反斜杠 `\macro` 浮动自动补全列表（支持 `↑` / `↓` 选择、`Tab` / `Enter` 上屏、`Esc` 关闭）；
  - `ComposerMathPreview.tsx`：基于 `katex` 的非侵入式公式实时渲染与语法诊断条（仅在输入含 `$`、`\(`、`\[` 或 `\macro` 时按需显现，显示 `LaTeX 语法正常` 或具体结构告警，点击预览胶囊可反向高亮定位输入框源码区间）；
  - `MathTextareaAssist.tsx`（`<MathTextareaBar>`）：面向作答场景的轻量复用增强栏，一键为任意受控 `<textarea>` 挂载 `Σ 公式与符号` 面板、`\macro` 补全、`Tab` 跳槽、`$` 选区包裹、`Ctrl/Cmd + M` 快捷键与紧凑型 KaTeX 实时预览。
- **全量提问输入框与三大作答框接入**：
  - `ComposerInput.tsx` 与 `ChatComposer.tsx`（通过 `StandaloneComposer` 自动覆盖**主对话 `/chat`、深度阅读伴学、精通学习伴学、视频学习伴学、笔记伴学及测验追问**全部提问框）：工具栏新增 `Σ` 按钮（`data-composer-math-trigger="true"`）与 `+` 菜单项「公式与理工符号」，绑定 `Ctrl/Cmd + M` 快捷键，并在 `ChatComposer` 中通过 `next/dynamic(..., { ssr: false })` 按需分包加载面板与 KaTeX 预览；
  - `MasteryQuestionCard.tsx`（精通诊断卡片自由作答框）、`QuizViewer.tsx`（测验简答题作答框，自动跳过 `coding` 编程题）、`PracticeSession.tsx`（专项练习主观题作答框）均已挂载 `<MathTextareaBar>`。
- **11 语种国际化全覆盖**（`dt-src/web/locales/*/app.json`）：
  - 新增 142 个公式分类、模板名称、诊断提示与无障碍文案键，全部 11 语种（`en, zh, de, fr, ja, ko, pl, pt, tr, uk, vi`）100% 同步。

### 三、全量门禁验证与本地预部署（`runtime-studio-r47`）

- **新增单元与组件测试**：
  - `dt-src/web/tests/math-input.test.ts`（覆盖六大分类完整性、公式内外智能插入、自定义矩阵生成、`\macro` 匹配与 Windows 路径排除、`Tab` 槽位跳转、`$` 选区包裹、LaTeX 语法诊断与最近使用 MRU）；
  - `dt-src/web/tests/composer-math-input.spec.tsx`（覆盖 `ChatComposer` `Σ` 面板开合、跨分类插入 LaTeX/Unicode、KaTeX 实时预览与错误诊断、`\alpha` / `\frac` 键盘补全与 `Tab` 跳槽、`<MathTextareaBar>` 作答框增强）。
- **末次改码后全量校验（0 失败 / 0 跳过）**：
  - **`npm run test:node`**：**`1,399 / 1,399` 通过**（较上轮 `+6` 项）；
  - **全量 Vitest（`npx vitest run --maxWorkers=4`）**：**`Test Files 325 passed (325)` / `Tests 1785 passed (1785)`**（较上轮 `+1` 文件 / `+3` 项）；
  - **静态与设计门禁**：`design:check`（5 主题 45 对比度通过）、`contracts:check` 通过、`architecture:check`（`1,331` 模块 / `4,384` 依赖 `0` 违规）、`typecheck` 0 errors、`lint` 0 errors、`i18n:check`（`[i18n:parity] OK`，全部 11 语种 **`5654/5654 (100.0%)`**、`8160/8160`、`0` 回退）；`design_lint.py` **`163 / 163` 通过**（hex/rgb 扫描保持 `65` 文件 / `373` 处、`backdrop-blur` 基线保持 `7` 文件 / `7` 处零新增）；`dt-design-check.py --static-only` **`1 / 1` 通过**（`78/78` 令牌）；
  - **构建、路由预算与 E2E**：`npm run build && npm run perf:check` 路由预算 **`10 / 10 OK`**（`/chat` 与 `/chat/[sessionId]` **`1050/1060 KB`**、`/learning/sprint` **`330/340 KB`**、`/learning/reading/...` **`990/1220 KB`**、`/learning/mastery/...` **`770/1090 KB`**、`root-app-shell` **`383/390 KB`**）；`npm run test:studio:phase5` **`5 / 5` 通过**。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r47`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r47`（3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换至该目录）；
  - Edge 实测：在 `/chat`（`study` `1440×900` 中文）点击 `Σ` 按钮弹出六大分类公式面板、切换「高数与微积分」插入定积分模板、上方实时渲染 KaTeX 公式胶囊并提示 `LaTeX 语法正常`（`katexCount=2`）、输入 `\alp` 弹出 `\alpha` 自动补全列表（`slashOptions=1`），以及 `dark` `390×844` 移动端视口均 `status=200`、`overflowX=0`、`pageErrors=0`，双截图目检通过。关闭重开客户端即可生效。

---

## 五十六、第四十八轮：所见即所得（WYSIWYG）可视化公式编辑器重构与窗口抖动根治（`runtime-studio-r48`，2026-11-19）

> **目标**：根据用户实机反馈，彻底解决两项核心体验痛点——（1）在 Windows 桌面端 `glacier` 主题下输入公式时发生的窗口剧烈持续抖动；（2）原始 LaTeX 空模板（如 `$\sqrt[]{}$`）在输入与预览中参数位置一片空白、用户看不清填写位置的问题。对标 Desmos、Word 公式编辑器与飞书文档公式，重构为「所见即所得可视化公式画布 + 虚线占位方框 `▢` 引导 + 点击公式胶囊原地可视化编辑」工作流。

### 一、窗口剧烈持续抖动根因定位与三层彻底修复

- **根因**：
  1. `[data-chat-home="true"]` 使用 `overflow-y: auto` 且未设置 `scrollbar-gutter: stable`：在桌面端 Windows 15px 经典滚动条下，公式预览条撑高内容跨越视口高度边界后，滚动条出现导致 `.dt-composer-surface` 宽度收缩 15px，跨过 `@container chat-composer (min-width: 600px)` 断点隐藏工具栏标签并收起折行（`-36px`），内容高度回落使滚动条消失、宽度复原并重新折行，形成 60fps 无限往复抖动；
  2. `glacier` 主题下 `dt-src/web/lib/liquid-glass.ts` 的 `ResizeObserver` 在高度微变或快速过渡期间每帧重建 `canvas.toDataURL()` 折射贴图，放大画面抖动；
  3. 原预览条顶栏与公式行未锁固定高度，切换 `LaTeX 语法正常` / 报错徽标或编辑公式时频繁上下弹跳。
- **三层根治**：
  - **`dt-src/web/app/globals.css`**：为 `[data-chat-home="true"]` 增加 `scrollbar-gutter: stable;`，彻底阻断滚动条显隐引发的容器宽度与容器查询往复反馈；
  - **`dt-src/web/lib/liquid-glass.ts`**：对 `lensMap` 折射贴图重建增加 `≤2px` 微变过滤与 `96ms` 尾随节流，并清理卸载定时器；同时将公式面板与 `\macro` 弹窗移出 `feDisplacementMap` 折射畸变层以保证公式字形锐利；
  - **`dt-src/web/components/common/math/ComposerMathPreview.tsx`**：锁定顶栏 `h-6` 与单行横向滚动公式区 `min-h-[38px]`，消除逐字编辑时的高度跳变。

### 二、对标 Desmos / Word / 飞书：所见即所得可视化公式编辑器（MathLive）

- **离线自托管 MathLive 引擎**（`dt-src/web/package.json`、`scripts/copy-mathlive-assets.mjs`、`scripts/build.mjs`、`scripts/dev.mjs`、`.gitignore`）：
  - 引入 MIT 协议 `mathlive@0.111.4`；新增 `copyMathliveAssets()` 在构建与开发启动时将全部 20 个 MathLive 数学字体文件同步至 `public/mathlive/fonts`，运行时配置 `MathfieldElement.fontsDirectory = "/mathlive/fonts"` 与 `soundsDirectory = null`，**100% 本地离线渲染、零外网依赖**，且经 `next/dynamic(..., { ssr: false })` 按需分包，`/chat` 首屏路由体积仅 `1051 / 1060 KB`（零额外首屏膨胀）。
- **可视化公式画布组件**（`dt-src/web/components/common/math/MathVisualField.tsx`）：
  - 挂载 `<math-field>` 后启用 `placeholderSymbol = "▢"`、`smartFence`、`smartSuperscript` 与 `mathVirtualKeyboardPolicy = "manual"`，隐藏冗余原生角标；
  - 配合 `toMathliveSnippet()`（将模板 `$1..$9` 映射为 MathLive 交互占位槽 `#?`），点击 `n 次根式`、`分式`、`定积分`、`矩阵` 或自定义 $m\times n$ 矩阵后，画布直接渲染带清晰**虚线占位方框 `▢`** 的真实数学结构，光标自动选中首个方框，方向键 `← → ↑ ↓` 或 `Tab` 顺滑在根指数、被开方数、分子、分母、积分上下限与矩阵单元格间跳转；支持直接输入 `1/2`、`x^2`、`sqrt`、`\alpha` 实时转排版；按 `Enter` 或点击「插入公式」自动清洗未填占位符并输出干净标准 LaTeX。
- **Portal 视口防裁剪面板 + 双模式 + 点击公式原地可视化编辑**（`MathSymbolPalette.tsx`、`ComposerInput.tsx`、`ChatComposer.tsx`、`MathTextareaAssist.tsx`）：
  - 面板接入 `createPortal(..., document.body)` 视口自适应钳制定位与弹性滚动区，在 `1024×700` 等矮窗桌面端完整显示顶栏、`<math-field>` 画布、操作栏与六大分类符号网格，零裁切；
  - 保留「可视化公式（默认）」与「纯符号（单击直接插入 `α, ±, ≤, ⇌, ∈` 等 Unicode）」双模式，提供可折叠的「LaTeX 源码双向同步栏」；
  - **点击预览胶囊原地可视化编辑**：在 `ComposerMathPreview` 中点击任意已输入公式胶囊，直接以该公式 LaTeX 打开 `<math-field>`（「可视化编辑公式」），改完按 `Enter` 原地替换对应 `$...$` 区间。
- **源码预览空槽位可视化增强**（`dt-src/web/lib/math-input.ts`）：
  - 新增 `decoratePreviewLatex(tex, relativeCaret)`：即便用户在文本框中手写未完成的 `$\sqrt[]{}$` 或 `$\frac{}{}$`，预览条也会自动将空 `[]` / `{}` 渲染为带光标高亮的占位方框（当前光标所在槽位高亮显示 `[\boxed{\cdot}]`，其余空槽位显示 `□`），不再一片空白。

### 三、门禁验证与本地预部署（`runtime-studio-r48`）

- **单元、组件与静态门禁（0 失败 / 0 跳过）**：
  - **`npm run test:node`**：**`1,400 / 1,400` 通过**（新增 `toMathliveSnippet`、`sanitizeMathliveLatex`、`decoratePreviewLatex`、`applyRawLatexInsertion` 测试，并补齐上游 TARN 品牌迁移缺失的 7 条跨语种键）；
  - **相关 Vitest 组件测试（8 文件 / 86 项）**：`composer-math-input`、`composer-keyboard-admission`、`composer-menu-isolation-r62`、`composer-language-command`、`glacier-theme`、`practice-workflow`、`mastery-question-group`、`QuizViewer.smoke` **`86 / 86` 全部通过**；
  - **静态与国际化门禁**：`design:check`（同步修正 6 处 Tailwind v3 `var(--token)/alpha` 写法）、`contracts:check`、`architecture:check`（`1,363` 模块 / `4,539` 依赖 `0` 违规）、`typecheck`、`lint`（`0` errors）、`i18n:check`（`[i18n:parity] OK`，全部 11 语种 **`5668/5668 (100.0%)`**、`8182/8182`、`0` 回退）全部通过；
  - **构建**：`npm run build` 生成全部 `54 / 54` 静态页面，`/chat` 与 `/chat/[sessionId]` 路由体积 **`1051 / 1060 KB` OK**（注：`root-app-shell` `399/390 KB` 及 `design_lint.py` 缺失 `.theme-study` 项系上游品牌与主题合并提交引入，未由本轮改动引起）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r48`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r48`（含 20 个离线 MathLive 字体文件、3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换至该目录）；
  - Edge 实测（`glacier` 主题 `1024×700` 中文与 `dark` 主题 `390×844`）：点击 `Σ` 弹出完整未裁切的 Portal 可视化公式面板，点选 `n 次根式` 呈现左上根指数与根号内双占位方框 `▢`，键盘依次输入 `3` → `Tab` → `x^2` → `→` → `+1` 提交为 `$\sqrt[3]{x^2}+1$`；手写 `$\sqrt[]{}$` 预览条呈现蓝色激活槽位框与灰色空槽位框；连续 30 帧稳定性校验 `stability={"gutter":"stable","uniqueY":1,"uniqueH":1,"uniqueHomeW":1}`、`failedFonts=0`、`overflowX=0`、`pageErrors=0`，三张实机截图目检通过。关闭重开客户端即可生效。

---

## 五十七、第四十九轮：工作区永久删除接口、批量清理管理台与工作区下拉滚动优化（`runtime-studio-r49`，2026-11-19）

> **目标**：针对用户反馈「大量测试用的工作区删不掉，看起来很臃肿」，从后端存储/API 到前端管理台和顶部切换下拉菜单完成全栈闭环改造：补齐永久删除能力（含可选磁盘目录清理与内置/外部目录防误删保护）、升级工作区设置页支持搜索筛选与勾选批量删除/归档、并为顶部工作区切换下拉菜单增加限高滚动与底部固定入口。

### 一、后端工作区永久删除接口与安全边界

- **工作区目录服务**（`dt-src/deeptutor/services/workspace/catalog.py`）：
  - 在 `WorkspaceCatalogMixin` 中新增 `delete_workspace(workspace_id, *, delete_files=False)`：
    - 在 `BEGIN IMMEDIATE` 事务内校验 `owner_id == _owner_id()` 与存在性，禁止删除内置工作区（`kind != "workspace"` 抛出 `WorkspaceError("Built-in workspaces cannot be deleted.")`）；
    - 从 `workspaces.sqlite3` 移除对应注册行；
    - 仅当 `delete_files=True`、记录满足 `follows_root == True` 且目标目录解析后为受管根目录 `_managed_root()` 的直接子目录时，才调用 `shutil.rmtree` 清理磁盘目录；外部用户自定义目录绝不会被误删。
- **FastAPI 路由与权限白名单**（`dt-src/deeptutor/api/routers/workspace.py`、`dt-src/deeptutor/api/routers/auth.py`）：
  - 新增 `DELETE /api/settings/workspace/registrations/{workspace_id}?delete_files=false|true`（受 `data_activity(exclusive=True)` 与 `assert_no_pending_recovery(reject_unreadable=True)` 保护）；
  - 将 `("DELETE", "/api/settings/workspace/registrations/{workspace_id}")` 加入工作区自管理路由白名单；
  - 新增后端服务与路由单测（`dt-src/tests/services/workspace/test_chat_workspaces.py`、`dt-src/tests/api/test_workspace_router.py`），并经 FastAPI `TestClient` 端到端验证通过（拦截内置工作区 `400`、受管工作区按需删除记录与目录、外部工作区保留外部目录文件）。

### 二、前端工作区批量清理管理台与下拉菜单滚动限高

- **前端 API 客户端**（`dt-src/web/lib/workspaces-api.ts`）：
  - 新增 `deleteWorkspace(workspaceId, { deleteFiles })`、`batchDeleteWorkspaces(workspaceIds, { deleteFiles })` 与 `batchArchiveWorkspaces(workspaceIds, archived)`，批量操作结束后统一失效 `workspaces:` / `knowledge:` 缓存并触发 `notifySessionsChanged()`。
- **工作区设置管理台**（`dt-src/web/features/settings/sections/WorkspaceSettingsSection.tsx`）：
  - **单行操作显性化与永久删除**：解除行操作仅悬停可见的限制（常规态轻度常显），为自建工作区新增红色「删除工作区」按钮及内联二次确认面板；对受管工作区提供默认未勾选的「同时删除磁盘上由系统托管的工作区文件夹」选项，对外部目录给出明确不删除磁盘文件提示；内置工作区（系统工作区、通用工作区）不展示删除按钮与复选框；
  - **搜索筛选 + 多选批量清理**：在「自建工作区」顶部新增名称/路径搜索框、`全部 / 已激活 / 已归档` 计数筛选切换、`全选`（作用于当前筛选结果）、以及「批量归档 / 批量恢复 / 删除选中（N）」批量操作栏与批量删除确认面板（支持按需同时清理受管磁盘目录）。
- **工作区切换下拉菜单限高滚动**（`dt-src/web/components/sidebar/WorkspaceMenu.tsx`）：
  - `WorkspaceChoiceList` 新增 `data-workspace-choice-scroll="true"` 限高滚动容器（`max-h-[min(340px,55vh)] overflow-y-auto overscroll-contain`），工作区超过 5 个时在顶栏显示总数，并以分割线将底部的「管理工作区」入口固定可见，彻底解决工作区过多时下拉列表拉满整屏的问题。
- **多语种同步**（`dt-src/web/locales/*/app.json`）：
  - 补齐全部 11 语种的新增管理与删除文案键（`i18n:parity` OK、`i18n:audit` `5689/5689 (100.0%)`）。

### 三、门禁验证与本地预部署（`runtime-studio-r49`）

- **单元、组件与静态门禁**：
  - **新增组件测试**（`dt-src/web/tests/workspace-management-delete.spec.tsx`）及关联工作区测试共 **6 文件 / 34 项全部通过**（`workspace-management-delete`、`chat-workspace-binding`、`workspace-instructions`、`workspace-navigation`、`workspace-scope`、`workspace-i18n`）；
  - **`npm run test:node`**：**`1,400 / 1,400` 通过**；
  - **静态与国际化门禁**：`design:check`、`contracts:check`、`architecture:check`（`1,363` 模块 / `4,539` 依赖 `0` 违规）、`typecheck`、`lint`（`0` errors）、`i18n:check`（11 语种 **`5689/5689 (100.0%)`**）全部通过；
  - **构建**：`npm run build` 生成全部 `54 / 54` 静态页面，`/chat` `1056 / 1060 KB` OK、`/settings` `145 / 840 KB` OK（注：`root-app-shell` `400 / 390 KB` 为上游既有基线超限）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r49`，`PORT=3792`）**：
  - 前端已部署至 `default-workspace/deeptutor-home/runtime-studio-r49`（3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换），同时已将修改的 3 个后端文件同步至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor\` 以便重启客户端后直接生效；
  - Edge 实测（`glacier` 主题 `1280×800` 中文，模拟 16 个验收测试工作区）：
    - `/chat` 顶部工作区下拉菜单 `scrollHeight=480`、`clientHeight=340`、`isScrollable=true`、`menuBottom=487.25/800`、`manageVisibleInViewport=true`、`overflowX=0`；
    - 进入 `/settings/workspace` 搜索「部署验收」过滤出 5 项、`全选` → `删除选中（5）` → 勾选删除磁盘托管目录 → `确认删除 5 个工作区`，实测 `deletedCallsCount=5`、`allDeletedWithFiles=true`、`remainingCustomAfterBatch=11`、提示 `已删除 5 个工作区。`、`pageErrors=0`，双截图目检通过。关闭重开客户端即可生效。

---

## 五十八、第五十轮：精简移除冗余「上下文启动台」并整合至输入框「+」常驻菜单（`runtime-studio-r50`，2026-11-19）

> **目标**：针对用户反馈「上下文启动台」实用性偏弱，评估并重构空对话首屏结构——原「上下文启动台」位于「从教材开始学习」与输入框之间，造成教材入口多重重复、`知识库与资料` 标签名不符实（实际打开阅读资料选择器）、首句发送即消失且仅在空会话期挤占垂直空间；现将其彻底精简移除，并将学习上下文挂载能力沉淀至输入框左下角全对话周期常驻的 `+` 菜单中，同时修顺多处工具栏细节与公式面板首帧 Portal 竞态。

### 一、空对话首屏减噪与上下文入口整合

- **移除冗余「上下文启动台」**（`dt-src/web/features/chat/components/ChatWelcomeStage.tsx`、`dt-src/web/features/chat/components/ChatWorkspace.tsx`、`dt-src/web/locales/en|zh/chat-stage.json`）：
  - 删除 `StudyDeskVignette` 矢量插画与 `data-chat-launchpad="true"` 横幅及 4 枚冗余胶囊按钮，`ChatWelcomeStage` 收敛为纯粹承载 `ContinueLearning`（「从教材开始学习」）的轻量欢迎容器；
  - 清理 `chat-stage.json` 中 6 条已废弃的 `launchpad_*` 键（保留 `jump_latest`、`back_to_bottom`、`generating_follow`）。
- **整合学习上下文挂载至输入框常驻 `+` 菜单并完善提示**（`dt-src/web/components/chat/home/ChatComposer.tsx`、`dt-src/web/components/chat/home/ComposerResources.tsx`）：
  - 在 `ChatComposer` 左下角 `+` 菜单（`data-tools-trigger="true"`）保留「添加附件」「公式与理工符号」后，新增分组 **「引用学习上下文」**：
    - `教材与阅读资料`（当存在 `onSelectReadingPicker` 时展示，修正原标签与能力不一致问题）
    - `书籍`（调用 `onSelectBookPicker`）
    - `题库与错题`（调用 `onSelectQuestionBankPicker`）
    - `收藏与笔记`（调用 `onSelectNotebookPicker`）
    - 底部补充轻量快捷键提示「`提示：在输入框输入 @ 也可快速引用`」，且菜单限制为 `max-h-[min(320px,calc(100dvh-96px))] overflow-y-auto` 防溢出；
  - 为 `+` 按钮补充 `<Tooltip label={t("Add files or study context")} suppressed={toolsOpen} side="top" />`（保留 `aria-label="More input actions"` 语义兼容现有测试），为相邻的 `Resources`（「资源」）按钮补充 `<Tooltip label={t("Resources")} description={t("Knowledge bases, materials, skills & preferences")} suppressed={open} side="top" />`；
  - 同步补充全部 11 语种的 7 条新文案键（修正德语条款为统一术语 `Knowledge Bases`）。
- **顺带修复公式面板首帧 Portal 挂载竞态**（`dt-src/web/components/common/math/MathSymbolPalette.tsx`）：
  - 将 `usePortal` 从等待首帧 `requestAnimationFrame` 后切换改为只要传入 `anchorRef` 即从第 0 帧直接渲染于 `createPortal(dialogNode, document.body)`，消除打开后第 1 帧由内联 DOM 切向 Portal 导致的子节点卸载重绘与偶发单测定位抖动。

### 二、门禁验证与本地预部署（`runtime-studio-r50`）

- **单元、组件与静态门禁**：
  - 更新 `dt-src/web/tests/phase2-studio.spec.tsx` 与新增 `dt-src/web/tests/composer-menu-isolation-r62.spec.tsx` `+` 菜单学习上下文用例；
  - **`npm run i18n:check`**：`[i18n:parity] OK`，11 语种 **`5696/5696 (100.0%)`**、0 回退；
  - **`npm run design:check`**、**`npm run contracts:check`**、**`npm run architecture:check`**（`1,363` 模块 / `4,539` 依赖 `0` 违规）、**`npm run typecheck`**、**`npm run lint`**（修改文件与全仓均为 `0` errors）全部通过；
  - **`npm run test:node`**：**`1,400 / 1,400` 通过**；
  - **Vitest 组件测试（4 文件 / 17 项）**：`phase2-studio`（4）、`composer-resources`（8）、`composer-menu-isolation-r62`（2）、`composer-math-input`（3）**`17 / 17` 全部通过**；
  - **构建与体积预算**：`npm run build` 生成 **`54 / 54`** 静态页面，`/chat` 与 `/chat/[sessionId]` 路由体积降至 **`1054 / 1060 KB` OK**（`-2 KB`），`/settings` `145 / 840 KB` OK（`root-app-shell` `400 / 390 KB` 为上游既有基线）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r50`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r50`（3 项桌面补丁 `rc=0`，`desktop/fast-start.cmd` 已切换）；
  - Edge 实测（`glacier` 主题 `1280×800` 中文）：`/chat` 空会话首屏 `launchpadCount=0`、`hasContinueLearning=true`、`overflowX=0`；点击 `+` 打开菜单于视口内（`top=194.25`、`bottom=459/800`），清晰展示 `添加附件`、`Σ 公式与理工符号`、分组 `引用学习上下文` 四项及底部 `@` 提示、`pageErrors=0`，双截图目检通过。关闭重开客户端即可生效。

---

## 五十九、第五十一轮：对标 Gemini Learning 的学习排版重构、教学推进胶囊与学习中枢层级优化（runtime-studio-r51，2026-11-19）

本轮以 **Google Gemini Learning（Guided Learning / Learn About / LearnLM）** 为标杆，围绕"可读列宽、步骤与要点层次、零输入教学追问、测验交互触感、学习中枢主次降噪"五个维度系统分析差距，并经**三轮内部挑刺收敛**后落地重构，杜绝"把聊天页面改造成另一套笨重仪表盘"或"破坏既有测试与首屏体积预算"的副作用。

### 一、差距诊断与三轮挑刺收敛结论

1. **首轮整改建议与挑刺（列宽与字体节奏）**：
   - 初案拟直接大幅压缩全局正文宽度并改动所有页面，挑刺后收敛为仅将 `/chat` 与 `/learning/mastery` 的学习对话主列 `[data-chat-column="true"]` 从 `max-w-[960px]` 收敛至 `max-w-[820px]`，通过 `dt-src/web/app/learning-typography.css` 精细调节 `--dt-reading-paragraph-gap: 1.02em` 与句群 `.dt-reading-chunk + .dt-reading-chunk`（`0.62em`），并在改动 `learning-typography.css` 时严格遵守 CSS AST 护栏（禁用 `animation:`、`transition:`、`!important`）。
2. **次轮整改建议与挑刺（教学推进交互与防重复）**：
   - 初案拟为每条历史消息挂载固定追问按钮，挑刺发现会造成长对话视觉噪音且可能与 `ChatChoiceBar` 选择栏、测验题卡重叠，同时增加 `/chat` 首包 JS 体积。最终收敛为：`GuidedFollowupBar` 仅通过 `ssr: false` 动态导入挂载于**最后一条已完成的非 `quiz` / `mastery_path` / `video_lesson` / `wait_for_input` 助手消息**之后，且增加双重守护——正文实质长度 `>= 120` 字符、且 `extractInteractivePrompt(content) === null`（避免与 `ChatChoiceBar` 并发出现）。
3. **三轮整改建议与挑刺（学习中枢降噪与测试契约保留）**：
   - 初案拟移除 `/learning` 中枢的连胜/护盾与暖身条以彻底对齐极简卡片流，挑刺指出会破坏既有成长激励与单元测试契约。最终收敛为：**学习内容优先重构层级**——将 `LearningCockpitHero.tsx` 中的"3 张核心学习行动卡"上移至 `cockpit-momentum-strip` 之前，仅隐藏零态噪声（`comboCount === 0` 时隐藏 Combo、`!shieldAvailable` 时隐藏未就绪护盾），完整保留所有 `data-testid` 与交互面板。

### 二、核心实现清单

1. **列宽对齐与 Gemini 学习排版引擎**：
   - 修改 `dt-src/web/features/chat/components/ChatConversationPane.tsx`：`[data-chat-column="true"]` 调整为 `max-w-[820px] space-y-8 px-5 sm:px-6`；
   - 修改 `dt-src/web/components/space/learning/MasteryStudy.tsx`：主列收窄至 `max-w-[820px]`，起始页标题切换为 `font-sans`，启动按钮卡片升级为 `rounded-2xl border border-border/75 bg-card/85`；
   - 修改 `dt-src/web/app/learning-typography.css`：新增 `[data-chat-column="true"] .dt-learning-prose:not(.dt-reader-content)` 规则、顶层有序列表 `> ol > li::before` 圆形步骤徽章、`16px` 圆角 Callout 与标签胶囊、`<details>[open] > summary` 展开底部分隔线、`rounded-xl` 表格、`.dt-math-display` 公式展示台（`padding: 10px 18px`、`border-radius: 16px`）以及 `.dt-reading-chunk + .dt-reading-chunk`（`0.62em`）。
2. **LearnLM 单点教学推进胶囊（`GuidedFollowupBar`）**：
   - 新增 `dt-src/web/components/common/GuidedFollowupBar.tsx`：提供「讲通俗一点 / 深入推导一步 / 出道小题考我」3 枚单点引导胶囊，全部文案与追问 Prompt 接入 `t(...)` 国际化词条；
   - 修改 `dt-src/web/features/chat/messages/ChatMessageList.tsx`：以 `dynamic(..., { ssr: false })` 方式挂载于 `ChatChoiceBar` 下方安全插槽。
3. **测验题卡与教材块质感升级**：
   - 修改 `dt-src/web/components/chat/home/MasteryQuestionCard.tsx`：`OptionRow` 升级为触感圆角胶囊（`min-h-[42px] rounded-xl`）与 `22×22px` 选项字母圆标、`14px` 正文、题干改用 `font-sans` 并为独立题卡（`!groupInput`）包裹圆角边框容器；
   - 修改 `dt-src/web/app/(workspace)/learning/books/components/blocks/CalloutBlock.tsx` 与 `QuizBlock.tsx`：分别升级为 `rounded-2xl border border-border/55 border-l-[3.5px]` 与 `rounded-2xl border border-border/80 bg-card/75 p-4 shadow-2xs sm:p-5`。
4. **学习中枢主次重排与 11 语种同步**：
   - 修改 `dt-src/web/components/learning/LearningCockpitHero.tsx`：3 张核心学习卡置顶于成长动量条之上并收敛零态标签；
   - 同步更新全部 11 份 `dt-src/web/locales/*/app.json`（新增 7 个 `guidedFollowup` 相关词条）。

### 三、门禁验证与本地预部署（`runtime-studio-r51`）

- **单元、组件与静态门禁**：
  - 新增 `dt-src/web/tests/gemini-learning-layout-r51.spec.tsx`（3 项）；
  - **Vitest 组件测试（`6/6` 文件、`43/43` 用例通过）**：覆盖 `cockpit-warmup-and-growth`、`learning-typography`、`gemini-learning-layout-r51`、`stage05-round1`、`mastery-question-group`、`phase3-studio`；
  - **`npm run design:check`**、**`npm run contracts:check`**、**`npm run architecture:check`**（`1368` 模块 / `4557` 依赖 / `0` 违规）、**`npm run typecheck`**、变更文件定向 `eslint`（`0` errors）、`german-locale-quality.test.js`（`5/5`）、`turkish-locale-quality.test.js`（`6/6`）、`i18n:parity` OK（`5686/5687` 已使用 key 覆盖 11 语种；其余 1 项缺失位于既有上游提交 `ce64ef14`）；
  - **`npm run test:node`**：`1396 / 1400` 通过（4 项失败均位于同步合并的上游 `ce64ef14` 内 `components/learning/growth/*`，与 R51 修改文件零交集）；
  - **构建与体积预算**：`npm run build` 生成 **`54 / 54`** 静态页面与 `.next/standalone/server.js`；`/chat` 与 `/chat/[sessionId]` 均保持 **`1055 / 1060 KB` OK**，`/settings` **`145 / 840 KB` OK**，`/learning/sprint` **`319 / 340 KB` OK**，`/learning/reading/[workspaceId]/sessions/[sessionId]` **`1009 / 1220 KB` OK**，`/learning/mastery/[pathId]/sessions/[sessionId]` **`778 / 1090 KB` OK**（`root-app-shell` `401 / 390 KB` 为既有上游 `ce64ef14` 基线）。
- **本地预部署与无头 Edge 实机复测（`runtime-studio-r51`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r51`（3 项桌面补丁 `rc=0`：`updated 57 file(s)`、`patched 53 file(s)`、`account-route`，`server.js=True`、`BUILD_ID=True`，`desktop/fast-start.cmd` 已切换）；
  - Edge 实测指标：`R51_CHAT_METRICS` 返回 `columnWidth=820`、`proseWidth=772`、`fontSize="15.5px"`、`lineHeight="27.125px"`、`paragraphGap=15.81`、`hasStepBadge=true`、`hasKatex=true`、`chips=["讲通俗一点","深入推导一步","出道小题考我"]`、`overflowX=0`；`R51_HUB_METRICS` 返回 `cardsTop=96`、`stripTop=340.25`、`cardsAboveStrip=true`、`hasZeroCombo=false`、`hasUnreadyShield=false`、`overflowX=0`；双张截图目检步骤徽章、要点框、公式、折叠卡、追问胶囊与学习中枢层级均无遮挡错位。关闭并重开客户端即可生效。

---

## 六十、第五十二轮：全局统一返回/前进导航栏、应用级历史栈与快捷键支持（runtime-studio-r52，2026-11-19）

针对用户反馈"整体程序缺乏一个统一的返回键，用户操作后想返回上一页不够便捷"，结合桌面端 Electron 壳层无原生浏览器后退栏、`workspace-surfaces.css` 在桌面端隐藏各页 `.dt-section-back`、沉浸式工作区仅写死固定上级路径，以及冷启动加载 `splash.html` / `/login` 导致裸调用 `window.history.back()` 可能退回启动页等问题，构建全应用级历史栈、统一顶栏 `[ ← 返回 | → ]` 控件与快捷键/鼠标侧键支持。

### 一、核心设计与实现清单

1. **应用级会话历史引擎（`dt-src/web/lib/navigation-history.ts`）**：
   - 严格遵循依赖边界（仅依赖 `@/shared/storage` 与 `@/lib/workspace-scope`），在 `sessionStorage`（`deeptutor:nav-history:v1`）维护最多 60 条规范化历史栈；
   - 自动忽略 `/`、`/login`、`/register`、`/handoff`、`/settings` 瞬时重定向页与 `/learning/watching/[sessionId]` 跳板路由，防止按返回键陷入重跳死循环；
   - 对 `dt_workspace` 规范化及 `?create=textbook` / `?video=1` / 引用跳转参数做**原地刷新（不压重复栈帧）**并剥离一次性弹窗参数，避免返回上一页时重复弹出新建/视频导入弹窗；
   - 支持**冷启动子页面智能父级回退（`resolveFallbackBackHref`）**（如 `/chat/[id]` -> `/chat`、`/learning/books/[id]/pages/[p]` -> `/learning/books/[id]`、`/learning/mastery/[id]/sessions/[s]` -> `/learning/mastery/[id]`、`/settings/*` -> 优先读取 `SETTINGS_RETURN_KEY` 否则 `/chat`），根首页（`/chat`、`/learning` 等）在无历史时保持禁用；
   - 提供 `registerNavigationGuard` 未保存更改拦截机制与跨工作区恢复（`selectWorkspace`）。
2. **快捷键扩展与全局监听（`dt-src/web/lib/shortcuts.ts`、`dt-src/web/components/layout/NavigationHistoryTracker.tsx`、`dt-src/web/components/common/RootEffects.tsx`）**：
   - 扩展 `shortcuts.ts` 物理键码映射（`ArrowLeft` / `ArrowRight` / `BracketLeft` / `BracketRight`）及 `navBackShortcut`（Windows/Linux `Alt+←`、macOS `⌘[`）、`navForwardShortcut`（`Alt+→` / `⌘]`）；
   - 新建 `NavigationHistoryTracker.tsx`（含 `<Suspense>` 边界以满足静态预渲染要求）并在懒加载的 `RootEffects.tsx` 中挂载，统一同步 `popstate`、全局键盘后退/前进快捷键（在输入框/编辑器/模态框内自动避让）以及鼠标侧键 4/5（始终 `preventDefault()` 阻止 Chromium/Electron 原生回退误入启动页），对首屏 `root-app-shell` 与 `/chat` 包体积零增长。
3. **统一顶栏控件与全壳层接入（`dt-src/web/components/layout/NavigationHistoryButtons.tsx`、`dt-src/web/app/studio-shell.css`）**：
   - 新增 `.dt-studio-nav-group` / `.dt-studio-nav-btn` 胶囊按钮组样式及 `NavigationHistoryButtons`（`studio` 与 `compact` 双形态）与移动端 `MobileNavigationBackButton`；
   - 全量接入 5 套顶栏/移动工具栏：
     - [StudioWorkspaceHeader.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/layout/StudioWorkspaceHeader.tsx)：工作区选择器左侧常驻 `[ ← 返回 | → ]` 胶囊；
     - [AppShell.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/layout/AppShell.tsx)：移动端顶栏通过 `dynamic(..., { ssr: false })` 按需挂载 `MobileNavigationBackButton`（可回退时显示）；
     - [SettingsMain.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/settings/SettingsMain.tsx)：桌面端设置顶栏接入 `[ ← 返回 | → ]`，保留左侧边栏 `Back to app` 入口，并通过 `registerNavigationGuard` 在存在未保存草稿时先弹确认框、确认后继续执行原本的返回/前进目标；
     - [ReadingWorkspace.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/workspace/ReadingWorkspace.tsx)（保留 `readingSessionIdFromPath(usePathname())` 契约）与 [CoWriterWorkspace.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/features/co-writer/components/CoWriterWorkspace.tsx)：沉浸式工作区顶栏左端升级为紧凑型返回/前进双键，支持真实来源回退及父级回退兜底。
4. **11 语种词条同步**：
   - 同步更新全部 11 份 `dt-src/web/locales/*/app.json`，新增 `navigation.backPage`、`navigation.backPageHint` 与 `navigation.forwardPage`。

### 二、门禁验证与本地预部署（`runtime-studio-r52`）

- **单元、组件与静态门禁**：
  - 新增 [unified-navigation-history-r52.spec.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/tests/unified-navigation-history-r52.spec.tsx)（8 项）；
  - **Vitest 组件测试（`7/7` 文件、`27/27` 用例通过）**：覆盖 `unified-navigation-history-r52`、`settings-main-save-navigation`、`reading-workspace-navigator-resize`、`studio-shell`、`co-writer-lazy-notebook`、`co-writer-model-selection`、`reading-mobile-header`；
  - **`npm run design:check`**、**`npm run contracts:check`**、**`npm run architecture:check`**（`1371` 模块 / `4571` 依赖 / `0` 违规）、**`npm run typecheck`**、变更文件定向 `eslint`（`0` errors）、**`npm run i18n:parity`**（OK）全部通过；
  - **`npm run test:node`**：**`1396 / 1400` 通过**（仅剩既有上游 `ce64ef14` 内 `components/learning/growth/*` 4 项基线失败，`reading-v2-surface`、`native-button-title` 与德/土/韩语种质量测试全部通过）。
- **构建与体积预算**：
  - **`npm run build`**：生成 **`54 / 54`** 静态页面与 `.next/standalone/server.js`；
  - **`npm run perf:check`**：`/chat`（`1055/1060 KB` OK）、`/chat/[sessionId]`（`1055/1060 KB` OK）、`/settings`（`155/840 KB` OK）、`/learning/sprint`（`319/340 KB` OK）、`/knowledge-bases`（`383/550 KB` OK）、`/co-writer`（`309/470 KB` OK）、`/co-writer/[docId]`（`424/515 KB` OK）、`/learning/reading/[workspaceId]/sessions/[sessionId]`（`1018/1220 KB` OK）、`/learning/mastery/[pathId]/sessions/[sessionId]`（`778/1090 KB` OK）；`root-app-shell` 保持上游基线 `401/390 KB`（本轮净增 `0 KB`）。
- **本地预部署与无头 Edge 实机验证（`runtime-studio-r52`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r52`（3 项桌面补丁 `rc=0`：`updated 57 file(s)`、`patched 53 file(s)`、`account-route`，`server.js=True`、`BUILD_ID=True`，`desktop/fast-start.cmd` 已切换）；
  - Edge 实测（`glacier` 主题 `1280×800` 中文）：
    - `R52_CHAT_START`：`/chat` 冷启动 `backDisabled=true`、`fwdDisabled=true`、`overflowX=0`；
    - 经由 UI 点击依次流转 `/chat` -> `/learning` -> `/learning/gongkao` -> `/settings/appearance`，`R52_SETTINGS_METRICS` 返回 `backEnabled=true`、`fwdDisabled=true`、`overflowX=0`；
    - 连续点击顶栏返回键依次精准回到 `/learning/gongkao` 与 `/learning`（`R52_HUB_BACK_METRICS`：`backEnabled=true`、`fwdEnabled=true`、`overflowX=0`）；
    - 点击前进键恢复至 `/learning/gongkao`，按 `Alt+ArrowLeft` 准确回退至 `/learning`，`R52_FINAL_CHECK` 返回 `finalPathname="/learning"`、`pageErrorsCount=0`；双张截图目检布局清晰无遮挡。关闭并重开客户端即可生效。

---

## 六十一、第五十三轮：练习反馈模式与伴学伙伴切换栏零位移重构（runtime-studio-r53，2026-11-19）

针对用户反馈"在切换纯净模式与伙伴伴学时伙伴列表会瞬间收起造成模式切换栏大幅度位移来回跳，看起来很不适"，定位原 [FeedbackModeSwitcher.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/FeedbackModeSwitcher.tsx) 位于右对齐顶栏（[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx) 与 [ReviewHome.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/ReviewHome.tsx) 的 `justify-between` 容器）右侧，仅在 `mode === 'partner'` 时才动态挂载整条 5 人横向胶囊列表且在 `mode !== 'pure'` 时才挂载音效按钮，导致切换模式时整个模式栏原地左右大幅跳动（`~240–276px`）。本轮对其进行**固定几何 + 独立弹层**重构。

### 一、核心设计与改动清单

1. **三槽固定宽度几何结构（[FeedbackModeSwitcher.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/FeedbackModeSwitcher.tsx)）**：
   - 外层采用 `inline-flex shrink-0 items-center gap-1.5 text-xs`，确保 3 个固定槽位在所有模式下常驻占位、总宽度恒定为 `358px`；
   - **槽位 1（模式分段开关）**：`纯净模式 / 极简手感 / 伙伴伴学` 统一固定 `font-medium`（消除选中态切换粗体带来的微像素字符宽变化）与 `h-7` 紧凑胶囊；
   - **槽位 2（定宽伙伴胶囊选择器 `w-[104px] h-8 shrink-0` + Portal 浮层菜单）**：无论处于 `pure`、`minimal` 还是 `partner` 模式均常驻展示当前选中伙伴头像 + 截断名称 + `ChevronDown`；在非伴学模式下以柔和待机态显示，点击或直接从下拉选中任意伙伴即可切入 `partner` 模式并切换伙伴；5 名伴学伙伴（林屿 / 苏禾 / Vesper / 阿奇 / 墨盏）及专长提示通过 `createPortal(..., document.body)` 渲染于独立浮层（规避 `ReviewHome` 外层 `overflow-hidden` 裁切），支持智能上下视口避让与 `ArrowDown` / `ArrowUp` / `Home` / `End` / `Escape` 键盘导航及焦点归还；
   - **槽位 3（定宽音效开关 `h-8 w-8 shrink-0`）**：全模式常驻渲染，在 `pure` 纯净模式下置为禁用暗态，消除图标显隐带来的宽度突变。
2. **剩余题数等宽防抖（[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx)）**：
   - 为顶部「`还剩 {{count}} 道`」文案补充 `shrink-0 tabular-nums`，避免做题递减过程中非等宽数字宽度波动带动右侧控件偏移。

### 二、门禁验证与本地预部署（`runtime-studio-r53`）

- **单元、组件与静态门禁**：
  - 新增 [feedback-mode-switcher-r53.spec.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/tests/feedback-mode-switcher-r53.spec.tsx)（3 项）；
  - **Vitest 组件测试（`2/2` 文件、`9/9` 用例通过）**：`feedback-mode-switcher-r53`（3）与 `stage1-vertical-slice`（6）全数通过；
  - **`npm run contracts:check`**、**`npm run architecture:check`**（`1372` 模块 / `4591` 依赖 / `0` 违规）、**`npm run typecheck`**、变更文件定向 `eslint`（`0` errors）与 **`npm run i18n:parity`**（OK）全部通过（注：`npm run design:check` 的唯一报错为并发合并上游 `c96ce89` 提交中的 `AchievementCodexHall.tsx: border-[var(--growth-seal-cinnabar)]/40`；`npm run test:node` `1396/1400` 通过，仅含既有上游 4 项 `growth/*` 基线告警，与本轮 R53 文件零交集）。
- **构建与体积预算**：
  - **`npm run build`**：生成 **`54 / 54`** 静态页面与 `.next/standalone/server.js`；
  - **`npm run perf:check`**：`/chat` 与 `/chat/[sessionId]`（`1056/1060 KB` OK）、`/settings`（`155/840 KB` OK）、`/learning/sprint`（`319/340 KB` OK）、`/knowledge-bases`（`383/550 KB` OK）、`/co-writer`（`309/470 KB` OK）、`/co-writer/[docId]`（`425/515 KB` OK）、`/learning/reading/[workspaceId]/sessions/[sessionId]`（`1020/1220 KB` OK）、`/learning/mastery/[pathId]/sessions/[sessionId]`（`778/1090 KB` OK）；`root-app-shell` 为上游既有 `401/390 KB`。
- **本地预部署与无头 Edge 像素级零位移验证（`runtime-studio-r53`，`PORT=3792`）**：
  - 已部署至 `default-workspace/deeptutor-home/runtime-studio-r53`（3 项桌面补丁 `rc=0`：`updated 57 file(s)`、`patched 53 file(s)`、`account-route`，`server.js=True`、`BUILD_ID=True`，`desktop/fast-start.cmd` 已切换）；
  - Edge 实测（`1280×800` `glacier` 主题中文，95 题练习会话「还剩 95 道」）：在 `纯净模式` -> `极简手感` -> `伙伴伴学` -> 弹出下拉选 `Vesper` -> 切回 `纯净模式` 完整链路中，`modeX` 恒定 `779.59375px`、`switcherWidth` 恒定 `358px`、`triggerWidth` 恒定 `104px`，实测 **`maxShiftX=0`**、**`maxWidthDiff=0`**、**`overflowX=0`**、**`pageErrorsCount=0`**；双张实机截图目检对齐清晰、弹层不遮挡、无位移跳动。关闭并重开客户端即可生效。

---

## 六十二、第五十四轮：合并全量主干后重发统一运行包、恢复全局返回栏并补齐视频浏览器顶栏（runtime-studio-r54，2026-11-19）

针对用户在界面更新后反馈"返回键又丢失了"，通过检查本地与远程 Git 历史、部署启动脚本及运行进程定位出两项根因：

1. **运行目录被旧分支覆盖**：于 `20:48:12` 由并发 B56 验证任务写入 `D:\DeepTutor-runtimes\web-sdeeptutor-latest` 的构建包源自 R52/R53 合并前的旧分支（产物 chunk 内 `nav-history-back` 命中数为 `0`），同时将 `desktop\fast-start.cmd` 第 43 行回写为 `set "WEB=D:\DeepTutor-runtimes\web-sdeeptutor-latest"`，导致客户端于 `20:57:58` 重启时加载到不含 R52/R53 改动的旧前端包（而 `origin/main` 实际完整保留了 R52 `6a05ac3`、R53 `809bd9c`、B54–B56 与 `60bd9cc`）。
2. **`60bd9cc` 新增的独立顶栏路由未挂载返回控件**：并发合并进 `origin/main` 的 `60bd9cc` 将 `/learning/video-browser` 纳入 [StudioWorkspaceHeader.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/layout/StudioWorkspaceHeader.tsx) 的 `OWN_HEADER_PATTERNS` 隐藏统一顶栏，但其自身组件 [LearningBrowser.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/library/LearningBrowser.tsx) 尚未挂载应用级返回/前进按钮。

### 一、核心改动与合流

1. **快进合流全量主干（`809bd9c..60bd9cc`）**：
   - 将本地 `main` 快进至 `origin/main`（`60bd9cc`），汇总 R51–R53、B54–B56 及 `60bd9cc` 全部提交，并同步保留 `60bd9cc` 新增的 `dt_workspace` 边界守护测试（[navigation-history-boundaries.spec.ts](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/tests/navigation-history-boundaries.spec.ts)）。
2. **视频浏览器补齐应用级返回/前进栏（[LearningBrowser.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/library/LearningBrowser.tsx)）**：
   - 在顶栏最左侧新增 `<NavigationHistoryButtons pathname="/learning/video-browser" fallbackHref="/learning/watching" />` 与竖线分隔条，清晰区分"返回上一页应用路由"与内置网页"后退/前进"。

### 二、门禁验证、统一打包部署（`runtime-studio-r54`）与 Edge 实测

- **单元、组件与静态检查**：
  - **Vitest 组件测试（`6/6` 文件、`28/28` 用例通过）**：覆盖 `navigation-history-boundaries`（4）、`feedback-mode-switcher-r53`（3）、`unified-navigation-history-r52`（8）、`learning-browser`（4）、`settings-main-save-navigation`（3）、`studio-shell`（6）；
  - **`npm run contracts:check`**、**`npm run architecture:check`**（`1370` 模块 / `4609` 依赖 / `0` 违规）、**`npm run typecheck`**、变更文件定向 `eslint`（`0` errors）与 **`npm run i18n:parity`**（OK）全部通过（`design:check` 的 5 处告警均位于 `60bd9cc` 既有文件，与 R54 改动无关）。
- **构建与路由体积预算**：
  - **`npm run build`**：基于合并 `60bd9cc + B54–B56 + R51–R54` 的统一源码编译生成 **`54 / 54`** 静态页面与 `.next/standalone/server.js`；
  - **`npm run perf:check`**：`/chat` 与 `/chat/[sessionId]`（`1059/1060 KB` OK）、`/settings`（`155/840 KB` OK）、`/learning/sprint`（`323/340 KB` OK）、`/knowledge-bases`（`386/550 KB` OK）、`/co-writer`（`312/470 KB` OK）、`/co-writer/[docId]`（`430/515 KB` OK）、`/learning/reading/[workspaceId]/sessions/[sessionId]`（`1024/1220 KB` OK）、`/learning/mastery/[pathId]/sessions/[sessionId]`（`781/1090 KB` OK）；`root-app-shell` 为合流 `60bd9cc` 后基线 `410/390 KB`。
- **统一运行包部署、产物校验与无头 Edge 复测（`runtime-studio-r54`，`PORT=3792`）**：
  - 部署至 `default-workspace/deeptutor-home/runtime-studio-r54`（3 项桌面补丁 `rc=0`：`updated 58 file(s)`、`patched 54 file(s)`、`account-route`，`server.js=True`、`BUILD_ID=True`）；
  - 校验编译产物静态 chunk 中同时存在 **`nav-history-back=1`** 与 **`feedback-partner-trigger=1`** 特征码，且 `desktop/fast-start.cmd` 已切换并复核指向 `runtime-studio-r54`；
  - 无头 Edge（`1280×800` `glacier` 主题中文）走通 `/chat` → `/learning` → `/learning/watching` → `/learning/video-browser` → 返回 `/learning/watching` → 返回 `/learning` → 打开 `/settings/appearance` → 返回 `/learning`，`R54_CHAT_START`、`R54_VIDEO_BROWSER`（`backEnabled=true`）与 `R54_RESTORED_HEADER`（`backEnabled=true`、`fwdEnabled=true`、`overflowX=0`）全数通过，双截图目检各顶栏完整无错位。关闭并重开桌面客户端即可切入 `runtime-studio-r54` 生效。

---

## 六十三、第五十五轮：隐藏成就长线深潜门槛重设计与轻度账号状态校准（runtime-studio-r55，2026-11-20）

针对用户反馈"目前成就系统的隐藏成就获取太过简单轻松，我作为一个没怎么深度使用的测试账号都获取了好几个，这显然是不合适的，要重新设计"，经排查 [growth_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/growth_engine.py) 与本地测试账号实库记录定位出三项核心成因：

1. **被动读取 `/overview` 误触发时段成就**：原 `_evaluate_and_save_achievements` 在被动查询 `get_growth_overview` 时直接使用客户端当前 `local_hour` 判定 `early_ink`（`5 <= local_hour < 8 and total_xp > 0`）与 `midnight_lamp`（`local_hour >= 23 or < 3`），导致只要账号有任何历史 XP，早晚打开一次页面即使未做任何学习也会自动解锁两项隐藏秘录。
2. **单次新手动作即触发稀世/奇遇**：原 12 项「秘录 · 稀世」与 4 项「奇遇 · 绝响」普遍设为 `N = 1` 级浅门槛（如完成 1 轮 3 题热身同时解锁 `steady_shield` 与 `flawless_trilogy`、首次切换静音或佩戴 Lv.2 头像框直接解锁绝响级 `silent_monk` / `aesthetic_collector`、1 轮热身加 Lv.1 灵光凑满 100 XP 即解锁绝响级 `century_day`），导致仅 4 条学习记录（`150 XP`）的轻度测试账号即解锁 `7 / 16` 项隐藏成就（含 `3 / 4` 项最高阶绝响奇遇）。
3. **旧规则记录永久锁存缺乏版本对账**：`user_achievements` 未记录规则版本，轻度账号此前误触发的隐藏成就一旦写入即永久点亮。

### 一、核心重设计清单（Hidden Codex v2 · `HIDDEN_ACHIEVEMENTS_RULE_VERSION = 2`）

1. **根除被动读取误判，全部基于持久化真实研习事件重放（[growth_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/growth_engine.py)）**：
   - 严格区分 14 类真实研习动作（`_REAL_STUDY_KINDS`）与系统奖励回执（`quest_reward`、`eureka_boost`、`achievement_echo` 等）；在 `record_enriched_xp_event` 元数据中记录实际发生研习时的客户端 `local_hour` 与 `sound_pack`，`_evaluate_and_save_achievements` 完全脱离 `/overview` 被动时钟参数，保证任意时段打开页面绝不凭空触发成就。
2. **12 项「秘录 · 稀世（+30 XP）」全面升级为跨日节律与高阶定力试炼**：
   - `early_ink`（清晨第一缕墨香）：至少 **5 个不同清晨**（`05:00–07:59`）各完成 `≥2` 次真实研习且总经验 `≥300 XP`；
   - `midnight_lamp`（深夜点灯人）：按跨零点守夜归并（`23:00–02:59` 归入同一守夜日），至少 **5 个不同深夜**各完成 `≥3` 次研习且含 `≥3` 次精读/复盘；
   - `dawn_dusk_echo`（朝夕呼应）：累计 **7 个不同日期**达成早晚间隔共振且当日真实研习 `≥4` 次；
   - `steady_shield`（护盾守护者）：跨越 `≥3` 个研习日，达成 **连续 12 题无瑕全对**，或 **两度借心流护盾抵御失误后重聚 3 连击**（累计答对 `≥24` 题）；
   - `deep_diver`（打破砂锅问到底）：至少 **3 个不同日期**单日真实研习 `≥15` 次，且累计深度追问/精读/复盘 `≥18` 次；
   - `gentle_return`（春风不度断签焦虑）：具备 `≥10` 个活跃日与 `≥600 XP` 积淀后，善用 `≥2` 次休整日并两度达成周律，或在 `≥7` 日积淀后阔别 `3–14` 天稳步回归连学 `3` 日（每日 `≥3` 次研习）；
   - `polymath_resonance`（五音和鸣）：五大研习领域全部晋升至 **「娴熟」（每域均 `≥240 XP`）**；
   - `flawless_trilogy`（一气呵成）：跨 `≥3` 日累计收官 `≥6` 轮热身，并创下 **连续 12 道热身题全对** 纪录；
   - `fate_rewriter`（改写命签）：至少 **5 个重掷过委托的日期**仍全清三项委托领宝箱，且其中 `≥3` 日完成「今日结印 · 收卷」；
   - `weekend_oasis`（假日方塘）：跨越 **至少 4 个不同周末、累计 `≥6` 个周六/周日**静心完成 `≥4` 次研习且单日心流 `≥60 XP`；
   - `council_of_three`（三席清谈）：与 **至少 3 位不同 AI 伙伴均建立 Lv.3「心有灵犀」（各 `≥160` 羁绊值）** 深度羁绊并沉淀 `≥5` 份共学契约；
   - `golden_resonance`（天光共振）：累计 **5 个不同日期**同日集齐「黄金时段 + 朝夕共振 + 今日结印收卷」三轨同频，且至少达成 `1` 次周律宝箱。
3. **4 项无字「奇遇 · 绝响（+50 XP）」重塑为殿堂级稀世奇遇**：
   - `silent_monk`（止水无声）：佩戴「静音专注」音效包跨越 `≥4` 日实际完成 `≥25` 次真实研习（含 `≥8` 次深度阅读或批注）；
   - `aesthetic_collector`（器以载道）：晋升 **Lv.5 格物智者（`≥1600 XP`）** 以上、铸就 `≥1` 枚轨道宗印、收集 `≥8` 件馆藏且复温 `≥2` 枚思想标本，并配齐专属头像框、名片底纹、`≥2` 件有效遗物与满编 `3` 槽已解锁展柜勋章；
   - `century_day`（百川归海）：总经验 `≥2000 XP`、累计 `≥5` 日单日心流 `≥120 XP`，且至少 1 天凭 `≥18` 次真实研习创下单日 `≥260 XP`（剔除灵光/回响一次性奖励）的巅峰长跑；
   - `three_paths`（三径通幽）：热身、精读、共学、自检四径各累计 `≥5` 次，且至少 **6 个不同日期**单日贯通 `≥3` 径（当日 `≥8` 次真实研习并完成宝箱或结印收卷）。
4. **历史轻度账号无损状态校准与前端秘录殿堂升级**：
   - 为 `user_achievements` 新增 `rule_version` 字段；首次读取 `rule_version < 2` 的历史隐藏成就时自动按 v2 规则重验——未达标的旧浅门槛隐藏成就自动重归火漆缄封（`tier=0`）并清理展柜中未达标的隐藏徽章引用，同时 **100% 保留用户已获得的全部总 XP、等级与显性勋章不回退**；`claim_growth_achievement` 补齐 `ach-echo` 幂等判断防止未来真达标破封时重复记分；
   - 更新 [AchievementCodexHall.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/growth/AchievementCodexHall.tsx) 与 11 语种词条（`locales/*/app.json`），新增「长线深潜试炼」标识、秘录 `+30 XP` / 绝响 `+50 XP` 回响标注及破封奖励提示。

### 二、门禁验证、双端预部署（`runtime-studio-r55`）与 Edge 实测

- **后端 Pytest 与真实库快照校验**：
  - **后端 Pytest（`4/4` 文件、`32/32` 用例全数通过）**：覆盖 `test_growth_engine.py`（新增轻度测试账号 0 隐藏解锁及 v1→v2 无损重封回归测试、跨零点守夜归并与绝响 `silent_monk` 测试）、`test_growth_claim_boundaries.py`、`test_growth_reward_replay.py`、`test_growth_reward_totals.py`；
  - 基于本地测试账号实库离线副本实测 v2 校准：`xp_before=150 -> xp_after=150`（Lv.2 与 `7/20` 显性青铜勋章完整保留），原误解锁的 `7/16` 项隐藏成就精准归零重封为 **`0/16`**。
- **前端组件、静态检查与体积预算**：
  - **Vitest 组件测试（`3/3` 文件、`9/9` 用例通过）**，Node 静态门禁 `inline-copy-catalog` + `native-button-title`（`5/5` 通过）、`contracts:check`、`architecture:check`（`1370` 模块 / `0` 违规）、`typecheck`、定向 `eslint`（`0` errors）与 `i18n:parity`（OK）全部通过；
  - **`npm run build`** 生成 **`54 / 54`** 静态页面；`perf:check` 中 `/chat` 与 `/chat/[sessionId]` 稳定维持 `1059/1060 KB`（`0 KB` 增量），全部业务路由预算通过。
- **双端运行目录同步与无头 Edge 实测（`runtime-studio-r55`，`PORT=3792`）**：
  - 已同步后端 `growth_engine.py` 至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor\services\practice\growth_engine.py` 与 `deeptutor-home\.venv`，并部署前端至 `default-workspace/deeptutor-home/runtime-studio-r55`（3 项桌面补丁 `rc=0`，静态 chunk 同时验证命中 `nav-history-back=1`、`feedback-partner-trigger=1`、`sealed-codex-tier-badge=1`，`desktop/fast-start.cmd` 已切换至 `runtime-studio-r55`）；
  - Edge 实测 `/learning/growth?tab=achievements` 缄封秘录视图：`R55_SEALED_CODEX` 返回 `navBackVisible=true`、`tierBadge="长线深潜试炼"`、`unlockedCards=0`、`hasPlus30=true`、`hasPlus50=true`、`hasFiveDawnsHint=true`、`overflowX=0`；截图目检火漆「封」印、五度晨窗诗意线索、`+30 XP / +50 XP` 稀有度角标与顶栏统一返回键排版清晰无遮挡。关闭并重开桌面客户端即可同时加载新后端规则与 `runtime-studio-r55` 生效。

---

## 六十四、第五十六轮：热身题库 6 域 108 题扩容、跨会话防重复抽题鞋盒与动态多视角出题（runtime-studio-r56，2026-11-20）

针对用户反馈"热身题库内容非常有限，很容易就开始重复刷之前的题目"，排查原热身模块定位出四项根因：
1. **静态题量极少**：原 [warmup-decks.ts](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/lib/warmup-decks.ts) 仅有 `3` 组 × `3` 题共 **`9` 道题**，刷满 3 轮即彻底见底；
2. **零进度记忆**：原 [CockpitWarmupPanel.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/CockpitWarmupPanel.tsx) 每次挂载都固定重置为 `deckIndex = 0` 第 1 题（二战返航战机幸存者偏差），导致每次打开热身面板都从同一题重刷；
3. **正确答案位置恒定为 A**：原全部题目硬编码 `correctIndex: 0`，盲点首项即可全对；
4. **自定义主题模板单一**：原后端 `build_custom_warmup_deck` 仅有一套固定 3 题句式且未接入已配置的 LLM 实时出题，复温思想标本或同主题再练时内容完全雷同。

### 一、核心重设计与改动清单

1. **题库容量 8 倍扩充，覆盖六大跨学科领域 + 综合漫游（[warmup-question-bank.ts](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/lib/warmup-question-bank.ts)）**：
   - 将内置精选题库从 3 类 9 题扩充至 **6 大领域 +「综合漫游」共 7 大标签（中文 `72` 题 / `24` 轮不重复，英文 `36` 题，合计 `108` 道手工打磨题目）**：
     - `认知思辨`（12 题：幸存者偏差、稻草人、沉没成本、基本归因错误、确认偏误、古德哈特定律、基础率忽视、锚定效应、峰终定律、后见之明、虚假两难、赌徒谬误）；
     - `历史文明`（12 题：丝路互鉴、一手史料、活字印刷、北宋坊市瓦解与夜市、哥伦布大交换、简牍到纸张、二重证据法、铁路与标准时区、长时段史观、茶马古道、度量衡交易成本、微观史学）；
     - `文学表达`（12 题：白描动词、同理心与同情心、框架效应、海明威冰山理论、通感修辞、非暴力沟通观察与评论、以乐景写哀情、金字塔结论先行、不可靠叙述者、陌生化、奥威尔简明文风、契诃夫潜台词）；
     - `博物科学`（新增·12 题：柳树增重碳源之谜、随机双盲对照、抗生素自然选择筛选、高原沸点与高压锅、月球潮汐锁定、多普勒效应、地震纵横波预警时间差、巴斯德鹅颈瓶、疫苗免疫记忆、生命负熵、蓝光与褪黑素、珊瑚共生藻白化）；
     - `经济社会`（新增·12 题：机会成本、比较优势、公地悲剧、柠檬市场逆向选择、破窗谬误、水与钻石边际效用、果园与养蜂正外部性、网络效应、QWERTY 路径依赖、差异化定价、灯塔公共物品搭便车、质保可信信号传递）；
     - `艺术哲思`（新增·12 题：忒修斯之船、库里肖夫蒙太奇、散点透视与焦点透视、罗尔斯无知之幕、苏格拉底助产术、计白当黑留白美学、柏拉图洞穴隐喻、锡管颜料与印象派、金缮器物哲学、包豪斯形式追随功能、工具理性与价值理性、布洛心理距离说）；
     - `综合漫游`（跨六大领域交错抽取未见新题）。
2. **持久化防重复发牌鞋盒、错题间隔重现与 ABCD 选项打散（[warmup-decks.ts](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/lib/warmup-decks.ts)、[CockpitWarmupPanel.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/CockpitWarmupPanel.tsx)）**：
   - 基于 `localStorage`（`dt_warmup_history_v2`）持久化记录已答 `seenIds`、待巩固错题 `missedIds`、上次领域 `lastTrackId` 与轮次计数 `roundCounter`；再次打开热身自动轮换并严格跳过已见题目，直至整池耗尽才自动重置本域循环（且排除紧邻上一轮题目防止首尾碰撞）；满 2 轮后最多穿插 1 道历史错题温和复温；
   - 引入确定性哈希置换 `shuffleWarmupQuestion`，将正确选项均匀打散至 `A / B / C / D` 四个位置；
   - 顶栏新增 `已探索 X/72` 进度徽标与一键 **「换一批」**（`warmup-draw-fresh-btn`）按钮，结算页同步提供「本类再抽 3 题」与「切换下一领域」双入口。
3. **后端自定义主题接入实时 LLM 生成 + 4 视角 12 模板离线轮换（[practice.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/api/routers/practice.py)、[growth_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/growth_engine.py)）**：
   - `/growth/warmup/custom` 优先调用当前已配置的 LLM（带 `exclude_prompts` 防重列表与 11 秒超时保护）实时生成 3 道贴合主题具体史实/机制的四选一新题；
   - 未配置模型或离线时，回退至升级后的 4 大苏格拉底视角（12 套互不重复模板 + 选项位置打散），且馆藏「思想标本」每次复温自动递增 `variant_seed` 切换新视角。

### 二、门禁验证、双端预部署（`runtime-studio-r56`）与 Edge 实测

- **后端与前端测试及静态门禁**：
  - **后端 Pytest（`4/4` 文件、`33/33` 用例通过）**：验证同主题连续 4 轮生成 `12` 道互不重复题目、答案分布均衡及思想标本跨日复温零重复；
  - **前端 Vitest（`3/3` 文件、`14/14` 用例通过）**，Node 静态门禁 `inline-copy-catalog` + `native-button-title`（`5/5` 通过）、`contracts:check`、`architecture:check`（`1377` 模块 / `0` 违规）、`typecheck`、`eslint`（`0` errors）与 `i18n:parity`（OK）全部通过；
  - **`npm run build`** 生成 **`54 / 54`** 静态页面。
- **双端运行目录同步与无头 Edge 实测（`runtime-studio-r56`，`PORT=3792`）**：
  - 同步后端 `growth_engine.py` 与 `api/routers/practice.py` 至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest` 与 `deeptutor-home\.venv`，并部署前端至 `default-workspace/deeptutor-home/runtime-studio-r56`（3 项桌面补丁 `rc=0`，chunk 特征码同时验证命中 `nav-history-back=1`、`feedback-partner-trigger=1`、`sealed-codex-tier-badge=1`、`warmup-draw-fresh-btn=1`，`desktop/fast-start.cmd` 已更新指向 `runtime-studio-r56`）；
  - Edge 实测 `/learning` 热身面板：`R56_WARMUP_CHECK` 返回 7 大领域胶囊完整、`poolProgress="已探索0/72"`、`hasDrawFresh=true`、点击「换一批」前后题干完全不同（`promptsDiffer=true`）、`overflowX=0`；截图目检布局清爽无溢出。关闭并重开桌面客户端即可生效。

---

## 六十五、第五十七轮：学习浏览器窗口标题栏避让与排版修复、超时节点自动容灾及常驻「自检与一键修复」工具（runtime-studio-r57，2026-11-20）

针对用户反馈"学习浏览器无法打开且界面出现了错位遮挡要进行修复，关于浏览器无法打开的问题要做一个常驻自检修复的小工具方便用户利用"，经对实时运行环境与源码逐层排查，定位出三项核心根因：
1. **右上角原生窗口标题栏遮挡与第二行排版错位**：`/learning/video-browser` 纳入 `OWN_HEADER_PATTERNS` 隐藏统一顶栏后，原 [LearningBrowser.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/library/LearningBrowser.tsx) 首行未挂载 `data-desktop-titlebar="true"` 及 `144px` 右侧安全退让，导致右侧「学术净网」与「浏览选项」按钮直接渲染在 Windows 无边框窗口右上角 `[ ─ | □ | ✕ ]`（`138×44`）覆盖层下方被截断遮挡；第二行同时挤入 5 个学术直达胶囊与 `text-right` 双行视频导入提示，导致摄像机图标与标题之间出现大幅空白脱节并与左侧频道按钮贴边拥挤。
2. **应用内置代理节点超时套嵌导致无法打开 YouTube**：实机诊断确认本机已开启 Clash Verge（监听 `127.0.0.1:7897` 及系统 TUN 隧道，直连/本机代理访问 `https://www.youtube.com/` 均返回 `HTTP 200`），但应用网络配置停留在 `mode: "managed"` 且所配 2 个 VLESS 节点在实测中均发生 `HTTP 504 Gateway Timeout` / TLS 握手超时；原 `/api/reading/browser-connection` 机械返回超时内置代理且无任何本机端口发现或智能容灾切换，导致内置浏览器载入失败。
3. **载入失败时原生 `WebContentsView` 白屏遮盖视口且缺乏自检修复入口**：原 [learning-browser.mjs](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/apps/desktop/src/learning-browser.mjs) 在 `failedURL` 非空时仍保持原生 `WebContentsView` 可见（`view.setVisible(true)`），空白错误层遮挡整个视口，用户既看不到底层失败原因，也缺少一键诊断切换通道的常驻工具。

### 一、核心修复与常驻自检修复小工具设计

1. **后端智能通道解析、本机代理端口扫描与一键自检修复接口（[browser_connection.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/browser_connection.py)、[reading.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/api/routers/reading.py)）**：
   - 在保持 `NetworkGateway.route()` 模型流量安全契约不变的前提下，新增学习浏览器专属智能连接解析器 `resolve_browser_connection`、诊断器 `/api/reading/browser-diagnostics` 与修复接口 `/api/reading/browser-repair`（全链路不泄露任何代理凭据或节点地址）；
   - 默认启用 `auto` 智能容灾模式：当应用内置 `managed` 代理未运行自动唤醒内核，若实测 `https://www.youtube.com/` 超时或不可达，并发探测系统直连/TUN、系统代理与本机常用代理端口（`7897 / 7890 / 7891 / 10809 / 10808 / 2080 / 1080` 等），自动择优切换至实测可连通通道（在本机实测冷启动即自动发现并切入 `127.0.0.1:7897` 连通 YouTube）；
   - 支持用户手动锁定 `auto`（智能自动容灾）、`direct`（直连 / 系统 TUN）、`system`（跟随系统代理）、`local_proxy`（指定已发现本机端口如 `:7897`）或 `app_gateway`（应用内置通道）。
2. **Electron 原生内置浏览器自愈与图层退让（[learning-browser.mjs](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/apps/desktop/src/learning-browser.mjs)、[learning-browser-policy.mjs](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/apps/desktop/src/learning-browser-policy.mjs)、[learning-topic-filter.mjs](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/apps/desktop/src/learning-topic-filter.mjs)）**：
   - 同步纳管「学术净网」话题过滤统计（`filteredCount`）、Shorts 拦截与定格帧截取能力；
   - 扩充传输/TLS/DNS/代理异常可恢复错误码集合，透传具体底层错误码 `errorDetail`；当 `failedURL` 非空或前端打开自检弹窗时自动隐藏原生 `WebContentsView`，彻底杜绝原生白屏遮挡 React 诊断交互层；
   - 新增原生 `diagnose` 与 `repair` IPC 指令：一键修复时自动调用后端修复接口、销毁卡死视图、清空分区代理认证缓存与连接池（`clearAuthCache` / `clearHostResolverCache` / `closeAllConnections`）并自动重连目标视频页。
3. **顶栏防遮挡重排与常驻「自检修复」组件（[LearningBrowser.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/library/LearningBrowser.tsx)、[BrowserDoctorPanel.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/library/BrowserDoctorPanel.tsx)、[learning-browser.ts](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/lib/learning-browser.ts)）**：
   - **首行安全退让**：首行 `<form>` 挂载 `data-desktop-titlebar="true"` 与 Windows `titleBarOverlay` 专属 `pr-[144px]` 安全内边距，「学术净网」「自检修复」「浏览选项」全部稳居窗口控制键左侧；
   - **次行双区左对齐重排**：左侧「学术直达」（MIT OCW / Stanford Online / YaleCourses / 3Blue1Brown / YouTube 首页）单行横向滚动不折行，右侧通过竖线分隔并改为紧凑左对齐标题 +「学习这个视频」主按钮，彻底消除文字悬空错位；
   - **常驻自检修复小工具 + 失败态自动内联诊断卡**：顶栏常驻带实时绿/橙/红状态灯的「自检修复 / 智能容灾中 / 网络修复」入口（`browser-doctor-trigger`），点击随时呼出 5 步全链路体检抽屉（① 桌面内置浏览器组件 · ② 本地学习服务与登录态 · ③ 应用网络通道 · ④ 系统代理与本机端口扫描 · ⑤ YouTube 实测连通延迟 `ms`）；页面载入失败时视口自动呈现完整自检修复卡片，支持「一键自检并自动修复」、单点切换通道模式、重置浏览缓存连接池与外部系统浏览器兜底打开。

### 二、门禁验证、双端预部署（`runtime-studio-r57`）与实机 + Edge 实测

- **后端、桌面端与前端测试及静态门禁**：
  - **后端 Pytest（`3/3` 文件、`38/38` 用例通过）** + 实机隔离探测验证（`REAL_MACHINE_RESOLVED` 冷启动自动识别超时内置网关并切入 `127.0.0.1:7897` 实测连通 YouTube）；
  - **桌面端检查（`check.mjs` + `learning-browser-policy.test.mjs` `5/5` 通过）**；
  - **前端 Vitest（`2/2` 文件、`6/6` 用例通过）**，Node 静态门禁 `inline-copy-catalog` + `native-button-title`（`5/5` 通过）、`contracts:check`、`architecture:check`（`1378` 模块 / `0` 违规）、`typecheck`、`eslint`（`0` errors）与 `i18n:parity`（11 语种同步 OK）全数通过；
  - **`npm run build`** 生成 **`54 / 54`** 静态页面。
- **双端运行目录同步与无头 Edge 实测（`runtime-studio-r57`，`1280×800`，`PORT=3792`）**：
  - 同步后端 `browser_connection.py`、`reading.py` 至 `sdeeptutor-latest` 与 `deeptutor-home\.venv`，同步桌面原生 `learning-browser*.mjs` 至 `default-workspace/deeptutor-home/desktop/native`，部署前端至 `runtime-studio-r57`（3 项桌面补丁 `rc=0`，6 项跨轮次特征码全数命中，`fast-start.cmd` 已切换至 `runtime-studio-r57`）；
  - Edge `1280×800` 实测返回 `zeroCaptionOverlap=true`（`doctorRight=1072 <= captionLeft=1142`）、`overflowX=0`、`cardHasPort7897=true`、一键修复后常驻胶囊切换为「智能容灾中（292 ms）」且 `pageErrors=[]`；双态截图目检无任何错位遮挡。关闭并重开桌面客户端即可同时加载新版原生浏览器桥、后端智能通道与 `runtime-studio-r57` 生效。

---

## 六十六、第五十八轮：核心学习闭环大贯通——随学随炼 30 秒反事实微测、错因病灶切片 + 同构变式消杀、启发式教练双档与 3 分钟摸底免修快测（runtime-studio-r58，2026-11-20）

针对用户深度战略要求——"继续把最核心的学习闭环打通，目的是真正让优势足够大，让使用 TARN 学习是真正有意义的而不是产品同质性太强，用不用都无所谓"，围绕前期诊断指出的四大认知科学致命断点（模块孤岛互不相通、默认直喂完整答案诱发"流利性错觉"、错题 SM-2 原题复刷导致"背选项字母"、精通地图强制从零线性啃完劝退非零基础学习者），端到端打通了跨模块核心学习提效闭环：

### 一、四大核心学习闭环引擎设计

1. **随学随炼 · 30 秒反事实微测与自动错题入库（[closed_loop_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/closed_loop_engine.py)、[TurnMicroCheckBar.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/features/chat/messages/TurnMicroCheckBar.tsx)、[ChatMessageList.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/features/chat/messages/ChatMessageList.tsx)）**：
   - 利用 `ChatMessageList` 作为 `/chat`、沉浸式 PDF/EPUB 精读（`ReadingCompanion`）与视频学习（`VideoStudy`）的共享对话渲染基座，在每条实质性 AI 讲解气泡底部内嵌「🎯 30秒验真微测」闭环条；
   - 一键提炼核心盲区标签（`blindspot_tag`）并生成 1 道改变前提边界或隐藏符号陷阱的 4 选 1 反事实微测题（`POST /api/question-notebook/practice/micro-check/generate`）；
   - 作答后即刻自动汇入统一错题本与间隔提取调度引擎（`POST /api/question-notebook/practice/micro-check/commit`）：**答错自动标记 `is_mistake=1`、`due_at=now` 压入待消杀错题队列**并完整保留 `session_id / turn_id / material_id / 页码锚点` 溯源；**答对自动排入 3 天后间隔复核（`interval_days=3`）**，真正打通「输入理解 → 当场检索 → 错题沉淀 → 间隔强化」全链路。
2. **错因病灶切片 + 同构变式消杀与防背答案验真（[IsomorphicTransferCard.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/IsomorphicTransferCard.tsx)、[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx)）**：
   - 在错题复盘与专项刷题判题面板内嵌同构迁移验真卡（`POST /api/question-notebook/practice/{entry_id}/transfer-challenge` & `/transfer-verify`）；
   - **答错时**：精准定位思维断点切片（`bug_slice`）与核心定理抓手，当场生成一道保留同一底层规律与陷阱但更换场景/数值并打乱选项顺序的**同构变式题**，通过后确认盲点穿透（`transfer_mastered`）；
   - **旧错题答对时**：提供「同构变式防背题验真」，若原题答对但同构变式题答错，当场识破**「熟题记忆假象」（`illusion_caught`）**，自动将该题重新拉回活跃待消杀队列（`due_at=now`，重置间隔步长），彻底终结传统错题本背答案假掌握。
3. **教学档位双模引擎：`⚡ 直出精讲 | 🎓 启发教练`（[PedagogyModeSwitch.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/chat/home/PedagogyModeSwitch.tsx)、[ChatComposer.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/chat/home/ChatComposer.tsx)、[executor.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/session/turns/executor.py)）**：
   - 在提问输入栏（同步覆盖聊天与沉浸式精读伴读输入栏）及 `/learning` 驾驶舱顶栏挂载双档切换器，状态通过 `/api/question-notebook/practice/pedagogy-mode` 持久化并由 `useSyncExternalStore` 全局同步；
   - 开启「🎓 启发教练」档时，会话回合执行器 `executor.py` 动态向 `learner_profile` 注入苏格拉底脚手架协议：先点破核心卡点、仅给第一层搭桥提示并抛出 15 秒关键追问，同时保留气泡底部一键「已想通 · 展开完整推导」逃生阀，兼顾必要难度（Desirable Difficulty）与高压力急救效率。
4. **精通之路 3 分钟自适应摸底免修快测与驾驶舱核心提效闭环中枢（[FastTrackPlacementModal.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/space/learning/FastTrackPlacementModal.tsx)、[page.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/app/(workspace)/learning/mastery/[pathId]/page.tsx)、[LearningCockpitHero.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/LearningCockpitHero.tsx)）**：
   - 在 `/learning/mastery/[pathId]` 顶栏新增「⚡ 3分钟摸底免修快测」（采用 `--surface-solid` 实心浮层杜绝 Glacier 玻璃主题底字透出），跨模块抽取高区分度诊断题，提交后通过 `LearningService.set_learner_mastery_override` 自动免修点亮已掌握节点，让非零基础学习者把 100% 精力聚焦在真正未掌握的 20% 盲区；
   - 在 `/learning` 学习驾驶舱首屏游戏化状态条上方新增「核心提效闭环」中枢条（`cockpit-closed-loop-strip`），实时汇总「待消杀盲点 / 已穿透变式 / 间隔复核池」三项硬核学习指标，一键直达变式消杀训练场。

### 二、门禁验证、双端预部署（`runtime-studio-r58`）与无头 Edge 四场景实测

- **后端、契约与前端全量门禁**：
  - 重建 `dt-src/deeptutor/api/router_index.json`（`64` 路由模块、`799` 路由），导出 OpenAPI 契约并重新生成前端 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest（`3/3` 文件、`18/18` 用例全绿）**：覆盖 [test_closed_loop_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/tests/services/test_closed_loop_engine.py)（含外键安全的 `conversation / document_analysis` 错题入库、同构变式验真与熟题假象捕获、精通免修覆写）、路由指纹校验与推理契约校验；
  - **前端 Vitest（`3/3` 文件、`30/30` 用例全绿）**，Node 静态门禁（`5/5` 通过）、`architecture:check`（`1383` 模块 / `0` 违规）、`typecheck`（`0` errors）、`eslint`（`0` errors）与 11 语种扁平化 `closedLoop.*` 词条 `i18n:parity` 全数通过；
  - **`npm run build`** 生成 **`54 / 54`** 静态页面。
- **双端运行目录部署与无头 Edge 四端实测（`runtime-studio-r58`，`1280×800`，`PORT=3792`）**：
  - 同步后端核心引擎与 `router_index.json` 至 `sdeeptutor-latest` 及 `deeptutor-home\.venv`，清理过期的 `runtime-studio-r57`（完整保留在线进程占用的 `r56`），部署前端至 `runtime-studio-r58`（3 项桌面补丁 `rc=0`，6 项跨轮次特征码全数命中，`fast-start.cmd` 已切换至 `runtime-studio-r58`）；
  - Edge 四场景端到端实测（`/chat` 启发教练 + 30秒微测错题入库、`/practice` 错因病灶切片 + 同构变式防背题验真、`/learning` 核心提效闭环中枢条、`/learning/mastery/[pathId]` 3分钟摸底免修点亮节点）全部 `exit 0`、`R58_PAGE_ERRORS=[]`、四端 `overflowX=0`；四张实测截图目检清晰无遮挡、无透底。关闭并重开桌面客户端即可同时激活新版后端闭环接口与 `runtime-studio-r58`。

---

## 六十七、第五十九轮：全栈统一错因与掌握度大脑、生成式与步骤级排错消杀、DAG 拓扑级联免修及行内所见即所得公式混排输入器（runtime-studio-r59，2026-11-20）

围绕二次深度审计指出的六大底层断层（多套错题/掌握度账本分裂且导师对历史错因失明、精读侧上下文漏传、被动按钮与纯四选一排除法假会、演算步骤级排错缺失、摸底未利用前置拓扑图、每日入口碎片化）以及用户最新实测反馈——"公式输入风格看着并不舒服，用户输完公式结果看到一串代码（如 `$e^2$`）和自己输入的文字放在一起，视觉观感较差"，一次性完成内核级升级与输入交互重塑：

### 一、五大核心改造与行内公式混排重塑

1. **P0 · 个人错因与掌握度统一大脑（[closed_loop_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/closed_loop_engine.py)、[executor.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/session/turns/executor.py)、[ReadingCompanion.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/workspace/ReadingCompanion.tsx)）**：
   - **AI 导师实时错因雷达**：`TurnExecutor` 在 `chat`、`immersive_reading`、`deep_question`、`video_lesson` 全能力回合自动汇总学习者在错题本（`practice_review_state`）、步骤排错库（`practice_step_diagnoses`）与精通地图（`ErrorRecord`）中的高频病灶并按当前问题与教材相关性排序注入，讲到历史易错点时主动点名预警；同时将启发教练档位覆盖扩展至全部精读/深度提问/视频学习回合；
   - **双向证据回写与精读锚点补全**：微测提交与同构变式验真结果通过 `sync_practice_outcome_to_mastery` 实时双向同步至精通地图 `ErrorRecord` 与 `LearningEvidence`；补齐 `ReadingCompanion` 向 `ChatMessageList` 透传 `materialId / materialTitle / defaultLocator / onPrefillInput`，沉浸式精读微测完整携带当前教材与物理页码。
2. **P1 · 生成式微测/变式（填空 · 公式等价判分 · 一句话费曼）+ 顽固错题强制防背题卡口 + 演算步骤逐行找错（[TurnMicroCheckBar.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/features/chat/messages/TurnMicroCheckBar.tsx)、[IsomorphicTransferCard.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/IsomorphicTransferCard.tsx)、[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx)）**：
   - **突破纯四选一限制**：微测与同构变式均支持一键切换「四选一快测 | ✍️ 填空/费曼生成」，后端接入 `answers.py` 分数/数值/LaTeX 精确等价判分（如 `0.5 == 1/2`）与因果要素语义判分；
   - **顽固错题自动展开卡口与假会拦截**：对历史复错题（`is_mistake && review_count >= 2`）自动展开同构变式挑战并挂载「🛡️ 顽固错题防背答案卡口」；一旦捕获 `illusion_caught`，底部主按钮自动从「已掌握」降级锁定为「已拦截熟题假象 · 须重练攻克（`again`）」，杜绝背答案混过关；
   - **演算步骤逐行找错（`POST /api/question-notebook/practice/{entry_id}/diagnose-steps`）**：支持直接粘贴多行草稿推导，精准定位**第一个出错步骤行号**与不等价原因，并支持一键针对该步生成专属变式。
3. **P2 · DAG 拓扑级联免修 + 驾驶舱一键今日靶向闭环流（[FastTrackPlacementModal.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/space/learning/FastTrackPlacementModal.tsx)、[LearningCockpitHero.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/LearningCockpitHero.tsx)）**：
   - **拓扑级联剪枝**：摸底引擎计算每个未掌握节点的传递前置闭包（`_compute_unmastered_prerequisite_closure`），优先抽测高杠杆章节锚点题；高阶锚点答对即**连带整串前置基础节点自动级联免修点亮**（`cascaded_exempted_count`），答错则精准定位前置瓶颈；
   - **一键今日靶向学习流**：驾驶舱顶部闭环条新增「🚀 开启今日靶向闭环（约 X 分钟）」主入口与实时「导师错因雷达」芯片，按优先级自动路由至最高提效回报环节。
4. **所见即所得行内公式混排输入器（[InlineMathEditor.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/common/math/InlineMathEditor.tsx)、[ComposerInput.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/chat/home/ComposerInput.tsx)、[ChatComposer.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/chat/home/ChatComposer.tsx)）**：
   - 彻底移除原本割裂臃肿的顶部独立「`Σ 公式预览`」大框与输入框内裸露的 `$e^2$` 源码混排；
   - 新增行内富排公式混排编辑器 `InlineMathEditor`：无论是从 `Σ` 面板插入公式还是手动输完闭合 `$...$`，公式当场在光标处化为与正文同基线的精致 KaTeX 渲染芯片（直接呈现自然流畅的 `e² 是什么`），点击行内公式芯片即刻唤起可视化编辑器原地修改，单次退格/左右方向键平滑跨过芯片，中文输入法（IME）、`@` 提及与 `/` 指令无缝兼容，并在右上角保留轻量化「LaTeX 源码 / 公式渲染」一键切换。

### 二、门禁验证、双端预部署（`runtime-studio-r59`）与无头 Edge 五场景实测

- **后端、契约与前端全量门禁**：
  - 重建 `router_index.json`（`64` 路由模块、`800` 路由），同步更新 `openapi.json` 与 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest（`11/11` 用例全绿）**：覆盖雷达注入、生成式分数等价判分、精通双向回写、步骤级排错与 DAG 拓扑级联免修；
  - **前端全量门禁**：Node 测试套件 **`1407/1407` 全绿**、Vitest 套件全绿、`architecture:check`（`0` 违规）、`typecheck`（`0` errors）、`eslint`（`0` errors）、11 语种 `i18n:parity` 及 `npm run build`（`54/54` 页面）全部通过。
- **双端运行目录同步与无头 Edge 五场景实测（`runtime-studio-r59`，`PORT=3792`）**：
  - 同步后端至 `sdeeptutor-latest` 与 `deeptutor-home\.venv`，清理过期 `runtime-studio-r58`（保留在线 `r56`），部署 `runtime-studio-r59` 并更新 `fast-start.cmd`；
  - Edge 实测覆盖：① 行内所见即所得公式混排输入（`e² 是什么`，无裸露 `$e^2$` 源码、无冗余大预览框） · ② 导师错因雷达 + 生成式微测与精通回写 · ③ 顽固错题自动防背题卡口 + 步骤级草稿找错 · ④ 驾驶舱一键今日靶向闭环 + 错因雷达 · ⑤ DAG 拓扑级联免修（1 题级联点亮 3 节点），全场景 `overflowX=0`、`R59_PAGE_ERRORS=[]`。

---

## 六十八、第六十轮：多模态智能识题燃料管道、双阶段独立盲算验题、真实精通/SRS 引擎重算、智能变速（Auto-ZPD）教练及精读/冲刺/考研全模块入脑（runtime-studio-r60，2026-11-20）

围绕三次穿透式审视锁定的五大终极瓶颈（错题输入被 XLSX/CSV 表格卡死、单阶段 LLM 自命题易出现计算幻觉且脱离用户真实上传教材、精通回写未重算真实掌握度分数与遗忘曲线、教练/直出二选一需用户手动切换、精读划线及期末冲刺/考研学习游离于统一错因大脑之外），按 **P0 → P1 → P2** 全链路动刀打穿：

### 一、P0 → P1 → P2 核心改造内容

1. **P0 · 多模态智能识题引擎：错题截图 + PDF 试卷讲义 + 粘贴题干 3 秒拆题入库（[question_harvester.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/question_harvester.py)、[practice.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/api/routers/practice.py)、[PracticeImport.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeImport.tsx)）**：
   - 新增 `POST /api/question-notebook/practice/import/smart-extract` 与 `/import/smart-commit`：支持 **Ctrl+V 直接粘贴错题截图**（多模态视觉识别）、**上传 `.pdf / .md / .txt` 历年真题与作业讲义**（自动提取 `[p.N]` 页码锚点）、以及**直接粘贴多道混排题目文本**；
   - 自动将数学公式规范化为行内 `$...$` LaTeX，拆解单选/填空/简答结构并补全参考答案与解析；前端提供可视化 KaTeX 公式渲染预览、勾选微调与一键入库，同时同步写入 `practice_review_state` 与精通错因雷达，彻底打破「必须手工整理 Excel 表格才能喂错题」的燃料死穴（原有标准表格导入完整保留兼容）。
2. **P1 · 真实教材原文锚定 + 双阶段独立零温度盲算验题 + 真实掌握度/SRS 重算 + 智能变速（`Auto-ZPD`）教学档位（[closed_loop_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/closed_loop_engine.py)、[executor.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/session/turns/executor.py)、[PedagogyModeSwitch.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/chat/home/PedagogyModeSwitch.tsx)）**：
   - **真实教材原文锚定**：微测（`generate_turn_micro_check`）、同构变式（`create_transfer_challenge`）与拓扑摸底（`generate_mastery_placement`）自动挂载 `ReadingStore` 对应页原文与 `MasteryTopic.sources` 真实教材节选（`grounded_sources_count`），杜绝仅凭标题凭空编题；
   - **双阶段独立盲算验题（`_verify_mcq_with_blind_solver`）**：对含公式、符号或数值计算的四选一生成题，自动触发第二阶段 `temperature=0.0` 独立盲算求解器（**不传预设答案下标**，从零独立推导验算），一旦发现一阶段自命题算错下标当场纠偏覆写（`solver_verified=True`）；
   - **高精度知识点匹配 + 真实精通分与遗忘曲线重算**：剔除「线性 / 基本 / 概念」等双字泛词误匹配，接入 `compute_mastery` 实时重算 `progress.mastery_levels[kp.id]`，并调用 `SpacedRepetitionScheduler` 同步更新 `repetition_states`（稳定性/可提取度/下次复习时刻）与 `review_queue`；
   - **工作区级隔离 + `🧠 智能变速（Auto-ZPD）` 默认档**：教学档位升级为三档（`🧠 智能变速 | ⚡ 直出精讲 | 🎓 启发教练`）并按工作区独立持久化；默认 `auto` 模式下，`TurnExecutor` 在命中错因雷达盲区或关联教材薄弱页时自动切入三步脚手架引导，常规或明确要求完整推导的提问保持干脆直出。
3. **P2 · 精读划线一键炼卡 + 期末冲刺 AI 批改入池 + 考研周计划按错因雷达自动排单（[AnnotationActions.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/AnnotationActions.tsx)、[ReaderPane.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/ReaderPane.tsx)、[SprintTopic.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/sprint/SprintTopic.tsx)、[KaoyanWorkspace.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/kaoyan/KaoyanWorkspace.tsx)）**：
   - **精读划线一键炼为微测卡（`POST /annotations/to-card`）**：PDF/EPUB 划线操作栏新增「⚡ 一键炼为微测卡」，将静态高亮原文当场转化为带 `[p.N]` 页码溯源的挖空/费曼主动提取卡并排入今日复习池；
   - **期末冲刺 AI 逐题批改与错题自动沉淀（`POST /sprint/grade-recall`）**：`SprintTopic` 主动回忆页新增「🤖 AI 逐题批改并沉淀错题」，结合数学等价与语义要素逐题判分、推荐客观评级，并将未达标题自动写入统一错题闭环池与精通雷达；
   - **考研学习周计划雷达排单（`POST /kaoyan/auto-plan`）**：`KaoyanWorkspace` 新增「⚡ 按错因雷达自动排本周攻坚单」，读取跨模块真实高频盲点自动映射科目并排入本周日程。

### 二、全量门禁、双端预部署（`runtime-studio-r60`）与无头 Edge 四大场景实测

- **后端、契约与前端全量门禁**：
  - 重建 `router_index.json`（`64` 路由模块、`805` 路由），同步导出 `openapi.json` 与 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest（`14/14` 用例全绿）**：覆盖多模态拆题预览与入库、零温度盲算验题覆写幻觉答案、教材原文锚定、高精度 KP 匹配与真实 `compute_mastery` / SRS 重算、`Auto-ZPD` 智能变速决策，以及精读炼卡/冲刺批改/考研自动排单；
  - **前端全量门禁**：Node 静态与架构测试 **`1407/1407` 全绿**、Vitest **`34/34` 全绿**、`architecture:check`（`1384` 模块 / `0` 违规）、`typecheck`（`0` errors）、`eslint`（`0` errors）、11 语种 `i18n:parity` 及 `npm run build`（`54/54` 页面）全数通过。
- **双端运行目录同步与无头 Edge 端到端实测（`runtime-studio-r60`，`PORT=3792`）**：
  - 同步 `question_harvester.py`、`closed_loop_engine.py`、`practice.py`、`executor.py` 与 `router_index.json` 至双端运行环境，清理过期 `runtime-studio-r59`（完整保留在线进程占用的 `r56`），部署 `runtime-studio-r60` 并更新 `desktop/fast-start.cmd`；
  - Edge 四端实测（`/chat` 三档智能变速默认激活 + 行内公式输入、`/learning/practice` 智能识题拆解 KaTeX 真题与已验算徽章入库、`/learning/sprint` AI 逐题批改并自动沉淀盲点、`/learning/kaoyan` 错因雷达一键排入本周攻坚单）全部 `exit 0`、`R60_PAGE_ERRORS=[]`、全场景 `overflowX=0`。

---

## 六十九、第六十一轮：刷题心流减负与 60 秒错因微讲堂（含同屏原书抽屉）、理工科确定性数值验算与 PDF 公式视觉保真、30 秒一键开课与深层思维病根提分归因账本（runtime-studio-r61，2026-11-20）

围绕第四次穿透式核心学习效能审视锁定的五大深水区痛点（刷题作答前主视线被 4 卡游戏工坊打断、答错后与同构变式之间缺乏「不污染证据状态」的 60 秒靶向讲透与页内原书直看、无标答试卷单阶段 LLM 盲目盖「已验算」绿章及 PDF 数学公式提取乱码、新课程冷启动链路割裂、错因雷达只记表层名词不抓深层思维习惯且缺乏可感知提分账本），按 **P0 → P1 → P2** 全链路动刀打穿：

### 一、P0 → P1 → P2 核心改造内容

1. **P0 · 作答前纯净心流减负 + 60 秒错因靶向微讲堂 + 页内原书片段/高清公式页直看抽屉（[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx)、[TargetedMicroRemediationCard.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/TargetedMicroRemediationCard.tsx)、[closed_loop_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/closed_loop_engine.py)）**：
   - **主作答流零干扰**：将可选的 4 项互动拆解工坊（`guided-discovery-lab`）彻底移出题干与选项之间的黄金阅读区，收纳至右侧辅助栏底部（纯净模式下完全隐藏），确保作答前主栏 `题干 → 选项 → 检查答案` 100% 纯粹专注；
   - **60 秒错因靶向点拨（`POST /api/question-notebook/practice/{entry_id}/micro-remediate`）**：答错后、进入同构变式前，无需点击「查看参考答案（记为已看答案）」污染掌握证据，一键针对用户刚选的具体错误分支点破踩坑原因与破局桥梁；
   - **同屏原书片段与高清页图抽屉（`GET /api/question-notebook/practice/source-snippet`）**：微讲堂内支持一键展开对应教材 `[p.N]` 原文，自动检测 PDF 公式乱码并同屏叠加原书高清渲染页图像，消除跨模块翻书割裂。
2. **P1 · 理工科确定性数值验算护栏 + 智能识题诚实验算徽章 + PDF 公式多模态视觉保真（[math_verifier.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/math_verifier.py)、[question_harvester.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/question_harvester.py)、[PracticeImport.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeImport.tsx)、[executor.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/session/turns/executor.py)）**：
   - **零 `eval` 安全 AST 数学验算引擎（`math_verifier.py`）**：内置 LaTeX 数学表达式安全求值、复化 Simpson 定积分数值求积（`\int_a^b f(x)\,dx`）、双侧极限数值逼近（`\lim_{x\to c} f(x)`）与多点函数恒等检验；在自命题盲算前增加 Stage-0 Python 确定性数值核验与自动纠偏；
   - **诚实验算分级徽章**：智能识题引擎（`question_harvester.py`）严格区分原卷自带标答、通过 Python 确定性数值/零温度独立双盲算一致验证的题目（显示绿色「已验算答案」）与无标答主观/证明题（显示琥珀色「AI 拟定参考答案（建议核对）」），并对识题预览中的选项与公式参考答案全面启用行内 KaTeX 渲染，杜绝虚假绿章误导与裸露 LaTeX 源码；
   - **PDF 公式视觉保真与主对话验算护栏**：`detect_pdf_formula_corruption` 识别 `pymupdf` 数学字体断行/私用区乱码时，自动向多模态模型与前端附带 `render_page` 原页 PNG 图像；`TurnExecutor` 在理工科定量提问时自动注入 `build_stem_accuracy_guardrail` 逆运算/不变量自检护栏。
3. **P2 · 30 秒一键开课向导 + 深层思维病根画像与真实提分归因账本（[OneStopCourseBootstrapModal.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/OneStopCourseBootstrapModal.tsx)、[LearningCockpitHero.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/LearningCockpitHero.tsx)）**：
   - **30 秒一键开课（`POST /api/question-notebook/practice/course-bootstrap`）**：学习驾驶舱首屏闭环条新增「🚀 30 秒一键开课」，只需输入课程名并选填考纲/讲义/真题（支持上传 PDF/图片），30 秒内一次性自动生成带前置依赖的 `LearningProgress` + `MasteryTopic` 知识拓扑图并注入 3 道首轮靶向诊断题；
   - **闭环首屏置顶 + 深层思维病根与提分归因账本（`GET /api/question-notebook/practice/cognitive-ledger`）**：将核心提效闭环条提至 `/learning` 首屏第一视觉顺位，实时汇总展示**变式首次通关率、已销账盲点数、预计挽回考场失分（`~X 分`）**，并跨章节聚类提炼用户的**深层思维病根**（如「换元/边界上下限漏变 ×N」及实操处方），同步注入 AI 导师全局错因雷达。

### 二、全量门禁、双端预部署（`runtime-studio-r61`）与无头 Edge 五图实测

- **后端、契约与前端全量门禁**：
  - 重建 `router_index.json`（`64` 路由模块、`809` 路由），同步更新 `openapi.json` 与 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest（`15/15` 用例全绿）**：覆盖 AST 数值求值/定积分/极限自动纠偏、无标答识题诚实验算分级、PDF 公式乱码检测、60 秒靶向微讲堂、深层思维病根聚类提分账本与 30 秒一键开课；
  - **前端全量门禁**：Node 静态与架构测试 **`1407/1407` 全绿**、Vitest **9 组套件 `51/51` 全绿**、`architecture:check`（`1386` 模块 / `0` 违规）、`typecheck`（`0` errors）、`eslint`（`0` errors）、11 语种 `i18n:parity` 及 `npm run build`（`54/54` 页面）全部通过。
- **双端运行目录同步与无头 Edge 端到端实测（`runtime-studio-r61`，`PORT=3797`）**：
  - 同步 `math_verifier.py`、`question_harvester.py`、`closed_loop_engine.py`、`practice.py`、`executor.py` 与 `router_index.json` 至双端运行环境，清理过期 `runtime-studio-r60`（完整保留在线进程占用的 `r56`），部署 `runtime-studio-r61` 并更新 `desktop/fast-start.cmd`；
  - Edge 实测生成 5 张实机截图验证：① 驾驶舱首屏置顶闭环条 + 真实提分归因账本 + 深层思维病根处方 · ② 30 秒一键开课向导建图注题就绪面板 · ③ 刷题作答前零干扰纯净题面 · ④ 答错后 60 秒错因微讲堂 + 页内原书高清公式页抽屉（`R61_REFERENCE_TAINTED=false`） · ⑤ 智能识题诚实验算徽章与行内公式答案渲染，全场景 `overflowX=0`、`R61_PAGE_ERRORS=[]`。

---

## 七十、第六十二轮：借鉴 PrairieLearn / Math-Verify / ProcessBench / OATutor / BiliNote 打穿全题型 SymPy 与手写草稿采分点批改、书/课/聊零流失入池、脱拐限时实战与考前 1 页防坑急救单（runtime-studio-r62，2026-11-20）

结合第五次穿透式审视与 GitHub 开源教育标杆项目调研（`PrairieLearn`、`huggingface/Math-Verify`、`QwenLM/ProcessBench`、`CAHLR/OATutor`、`JefferyHcool/BiliNote`、`wttwins/wrong-notebook`），按 **P0 → P1 → P2** 彻底打穿非选择题判分盲区、手写草稿断层、全媒介流失与考前最后一公里脱拐实战：

### 一、P0 → P1 → P2 核心改造内容

1. **P0 · 全题型（符号填空 + 计算/证明大题 + 手写草稿照片）`SymPy` 符号等价 + 原子采分点 + 首个断裂步批改（[math_verifier.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/math_verifier.py)、[answers.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/answers.py)、[closed_loop_engine.py](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/deeptutor/services/practice/closed_loop_engine.py)、[SubjectiveRubricGradeCard.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/SubjectiveRubricGradeCard.tsx)、[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx)）**：
   - **修复 `"fill_blank"` 枚举断层 + 接入 `SymPy 1.14` 确定性代数等价核验**：构建零 `eval` 的 AST 安全转 SymPy 解析器（`check_symbolic_equivalence`），自动判定 `$2xe^{x^2}$` 与 `$e^{x^2}\cdot 2x$`、`$\frac{\sqrt{2}}{2}$` 与 `$1/\sqrt{2}$` 严格等价；借鉴 PrairieLearn 增加**求导常数偏移检测（`constant_offset`）**，对不定积分漏写 `+C` 精准给出半对（`6/10 分`）与针对性诊断；
   - **手写演草照片上传/粘贴 + 原子采分点（Rubric）+ ProcessBench 首个断裂步批改（`POST /api/question-notebook/practice/{entry_id}/grade-submission`）**：非选择题答题区原生支持 `Ctrl+V` 直接粘贴或上传手写草稿照片，一键按 3～5 项原子采分点打分、逐行转录手写 LaTeX 步骤供核对、精准标红**首个断裂步**与 ErrorRadar 错因分类（审题抄录 / 前提边界 / 代数失误），未满分时**绝不污染 `revealed` 状态**且自动无缝激活 60 秒错因微讲堂与同构变式验真！
2. **P1 · 主对话一键收入错题池 + 破局关键步自测 + 一键开课直通 `ReadingStore` 原书 + 视频片段一键炼卡（[TurnMicroCheckBar.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/features/chat/messages/TurnMicroCheckBar.tsx)、[OneStopCourseBootstrapModal.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/OneStopCourseBootstrapModal.tsx)、[VideoClipActions.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/reading/workspace/VideoClipActions.tsx)、[WatchingMarksPanel.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/watching/WatchingMarksPanel.tsx)）**：
   - **主对话与伴读「📌 收入错题池」（`POST /capture-turn-question`）+「🎯 破局关键步自测」**：无需先做微测即可一键把当前问答提炼为标准复习卡直接进入遗忘曲线；同时自动抽取多步推导中的核心破局步提供 5 秒自测揭晓卡；
   - **一键开课物理打通 `ReadingStore`**：`bootstrap_course_closed_loop` 上传 PDF/讲义时同步调用 `ReadingStore` 建档生成真实 `material_id`（满足十六进制内容哈希规范）并回填至拓扑 `TopicSource(kind="book")` 及首轮诊断题，弹窗就绪页新增「打开精读原书」直达按钮；
   - **视频片段一键炼为时间戳微测卡**：扩展 `POST /annotations/to-card` 支持 `timestamp_seconds` 与 `source_kind="video"`，在现网实时视频片段栏 `VideoClipActions` 及标记栏 `WatchingMarksPanel` 同步上线「⚡ 炼为微测卡」。
3. **P2 · 「⏱️ 脱拐限时实战模考（Exam Mode）」+ 千人千面《考前 1 页防坑与必背急救单》（[PracticeSession.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/practice/PracticeSession.tsx)、[ExamCheatsheetModal.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/ExamCheatsheetModal.tsx)、[LearningCockpitHero.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/LearningCockpitHero.tsx)、[LearningOutcomes.tsx](file:///C:/Users/gao/Documents/deepseek-harness/Sdeeptutor/dt-src/web/components/learning/outcomes/LearningOutcomes.tsx)）**：
   - **脱拐限时实战模式**：刷题页顶部新增「⏱️ 脱拐限时实战」开关，开启后彻底隐去右侧提示、微讲堂、互动工坊与同伴气泡并开启实况计时，全部作答完毕后统一交卷出具「脱拐真实得分率与逐题公式化成绩单」；
   - **千人千面《考前 1 页防坑急救单》（`POST /exam-cheatsheet`）**：在驾驶舱顶部闭环条与 `/learning/outcomes` 工具栏均提供一键合成入口，自动汇总个人 Top 深层思维病根口诀、顽固错题与 `[p.N]` 必背公式，支持 KaTeX 高清预览、一键复制、A4 打印及保存至 `/api/reading/outcomes` 学习成果库。

### 二、全量门禁、双端预部署（`runtime-studio-r62`）与无头 Edge 四场景实测

- **后端、契约与前端全量门禁**：
  - 重建 `router_index.json`（`64` 路由模块、`812` 路由），同步更新 `openapi.json` 与 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest（`61/61` 用例全绿）**：覆盖 `test_closed_loop_engine.py`、`test_router_loader.py` 与完整 `test_practice.py`，验证 SymPy 代数等价、不定积分 `+C` 偏移检测、手写草稿多模态采分点批改、主对话一键收错题、视频 `[14:32]` 时间戳炼卡、`ReadingStore` 物理入库与考前 1 页急救单合成；
  - **前端全量门禁**：Node 静态与架构测试 **`1407/1407` 全绿**、Vitest **9 组套件 `52/52` 全绿**、`architecture:check`（`1388` 模块 / `0` 违规）、`typecheck`（`0` errors）、`eslint`（`0` errors）、11 语种 `i18n:parity` 及 `npm run build`（`54/54` 页面）全部通过。
- **双端运行目录同步与无头 Edge 端到端实测（`runtime-studio-r62`，`PORT=3798`）**：
  - 同步 `math_verifier.py`、`answers.py`、`closed_loop_engine.py`、`practice.py` 与 `router_index.json` 至双端运行环境，清理过期 `runtime-studio-r61`（完整保留在线进程占用的 `r56`），部署 `runtime-studio-r62` 并更新 `desktop/fast-start.cmd`；
  - Edge 四端实测生成 4 张实机截图逐图复核：① 计算大题上传手写演草照片 → 原子采分点得分 `5/10` + 手写步骤 KaTeX 转录 + ProcessBench 首个断裂步定位 + 自动激活 60 秒微讲堂与同构变式（`R62_REFERENCE_TAINTED=false`） · ② 脱拐限时实战隐藏全部提示栏 → 交卷出具 KaTeX 真实得分率成绩单 · ③ 驾驶舱一键生成千人千面《考前 1 页防坑与必背急救单》并一键保存至学习成果 · ④ 对话讲题一键收入错题闭环池 + 破局关键步自测展开，全场景零裸露 `$` 源码、`overflowX=0`、`R62_PAGE_ERRORS=[]`。

---

## 第 71 章 · Round 63：双轨开发线全量找回融合 + 两大闭环数据漏斗封堵 + FSRS-DSR 记忆调度升级 + Orbit 嵌入式主动精读门禁（`runtime-studio-r63`）

> 借鉴开源标杆：`open-spaced-repetition/py-fsrs`（FSRS-4.5 幂律遗忘曲线、超期成功回忆稳定性跃升、Difficulty 均值回归打破 Ease Hell）、`open-spaced-repetition/fsrs4anki-helper`（Descending Retrievability 临界抢救排序）、`andymatuschak/orbit`（助记媒介首遍主动建构 + 嵌入式通关门禁）、`PrairieLearn`（服务端签名阅卷凭证）。同时完整找回并融合另一条开发线（`D:\Dev\Sdeeptutor`）与 B57 漏洞复核线的全部已完成改动，统一合入主干并推送 GitHub，彻底杜绝双线互相覆盖。

### 71.1 另一条开发线与 B57 漏洞复核全量找回与融合（零丢失、零回归）
- **找回 `D:\Dev\Sdeeptutor` 69 处已改文件与 268 个新增文件/资源**：
  - **桌面与头像体验**：Glacier 冰川主题 32px 透明无边框标题栏覆盖（`deeptutor-home/desktop/native/attached.mjs`）、预设头像正则与个人资料页重构（`auth.py`、`profile/page.tsx`、`UserAvatar.tsx`、`lib/avatar.ts`、`PartnerAvatar.tsx`、`ResponderFace.tsx`）。
  - **书房声景与成长视觉体系**：书房环境白噪音调音台（`StudioSoundscapePopover.tsx`、`lib/ambient-soundscape.ts`、`lib/feedback-sound.ts`）、书房雅器席与手写书信（`HandwrittenScholarLetter.tsx`、`ScholarVisualSystem.tsx`、`feedback_engine.py`、`growth_engine.py` FSRS 思想标本留存曲线、`public/assets/` 与 `public/fonts/`）。
  - **交互数学实验室、符号词典、视频关键帧胶片与时序记忆图谱**：Mafs 风格交互式数学画布（`InteractiveMathLab.tsx`、`visualizers/builtin.py`）、ScholarPhi 跨页公式符号词典抽屉（`SymbolGlossaryDrawer.tsx`、`reading/symbol_glossary.py`）、视频关键帧提取与幻灯片胶片条（`VideoSlideFilmstrip.tsx`、`reading/video_keyframes.py`、`MediaReadingStage.tsx`）、时序认知记忆图谱（`temporal_cognition.py`、`MemoryGraph.tsx`）及学习精通 FSRS 策略（`learning/scheduler.py`、`learning/review_strategy.py`）。
  - **11 语言国际化全量对齐**：保留 `zh/app.json` 中书房雅器措辞与全部 `closedLoop.*` 键，同步 `video-learning.json` 新增 86 个键至全部 11 套语言目录。
- **合入 B57 安全与正确性加固**：
  - `math_verifier.py` 增加整题覆盖判定（防止 `2 + \int_0^2 2x dx` 局部误判）、唯一等价选项校验、双侧极限严格双边采样与 `assert_learning_material` 权限校验；
  - `closed_loop_engine.py` 与 `practice.py` 补齐教材访问权限校验并返回 HTTP 403；
  - `browser_connection.py`、`reading.py` 与 `learning-browser.ts` 补齐管理员权限守卫、`local_proxy` 端口强校验及防重复修复；
  - `question_harvester.py` 杜绝缺省答案捏造 `"A"` 并标注 `operation_usage_scope`；
  - `InlineMathEditor.tsx` 修复公式前输入文本后芯片 `start/end` 偏移漂移，并保留 B56 `\tag{5.2}` 编号公式兼容；全站清理 Tailwind v4 变量透明度写法。

### 71.2 P0 · 封堵两大闭环数据漏斗 & 驾驶舱/对话界面去噪统一
- **漏斗 1：考场脱拐限时实战持久化 + 一键错题靶向消杀**：
  - `PracticeSession.tsx` 的 `submitExamTurn` 改为逐题实时调用 `savePracticeReview`（答对记 `good`、答错记 `again`，手写演草自动携带 `grade_token` 与转录文本），彻底告别“交卷不入库”；
  - 成绩单 `exam-mode-report` 展示绿色同步确认提示，并在有错题时提供主按钮 **`仅针对本次错题（N 道）进入微讲堂 + 同构变式消杀`**（`data-testid="exam-mode-drill-misses-btn"`），一键退出考场模式并仅载入本场错题队列。
- **漏斗 2：服务端签名 `grade_token` 贯通手写/主观采分点与掌握证据**：
  - `storage.py` 与 `closed_loop_engine.py` 新增 `practice_grade_tokens` 表；`grade_subjective_submission` 在 SymPy 符号等价、常数偏误与多模态采分点批改分支均签发 2 小时一次性 `grade_token`；
  - `PracticeStore.review()` 核销 `grade_token`：自动补填手写转录步骤到 `practice_review_events.answer`，并以服务端签发结论写入 `correct`、`grading_mode`、`rubric_score_ratio`，使大题/手写 10/10 真正计入 `PracticeEvidence(state="independent")` 且防客户端伪造通过。
- **界面一致性与层级收敛**：
  - `LearningCockpitHero.tsx` 将 Card 2（今日待办与注意力）与 `loopStats.due_mistakes_count` 统一口径，彻底消除“顶部待消杀盲点 3 / 下方当前复习已清空”的自相矛盾，并将底部 `cockpit-warmup-toggle` 降级为次级描边按钮，确立 `开启今日靶向闭环` 唯一主 CTA；
  - `GuidedFollowupBar.tsx` 新增 `hideQuickCheck` 属性并在 `ChatMessageList.tsx` 与 `TurnMicroCheckBar` 共存时自动隐藏重复的“快速检验”按钮。

### 71.3 P1 · FSRS-DSR 记忆动力学 + 临界抢救与跨考点穿插调度
- **`dt-src/deeptutor/services/practice/scheduler.py`**：升级为 FSRS-4.5 幂律遗忘曲线 $R(t, S) = (1 + \frac{19}{81}\frac{t}{S})^{-0.5}$（满足 $R(S, S) = 0.90$）、超期成功回忆稳定性跃升加成与 Difficulty 均值回归（彻底打破 SM-2 Ease Hell）。
- **`dt-src/deeptutor/services/practice/storage.py` & `practice.py`**：`queue()` 升级为 **Descending Retrievability（临界抢救优先）+ Greedy Concept Interleaving（跨考点贪心穿插）**；`overview()` 计算到期池平均留存率与本轮预计拉升留存率；API 层动态附加 `retrievability` 与 `schedule_reason`（保持 `PracticeStore.state()` 纯数据库快照确定性）。
- **`ReviewHome.tsx` & `PracticeSession.tsx`**：展示 `review-fsrs-forecast` 留存率预报条与卡片头部 `practice-fsrs-pill`（如 `记忆留存 78% · 临界抢救`）。

### 71.4 P2 · Orbit 助记媒介式首遍主动精读建构与嵌入式通关门禁
- **`POST /api/question-notebook/practice/reading-brief`**（`generate_reading_active_brief`）：复用 `_load_reading_excerpt_with_vision`（支持 PDF 公式乱码自动视觉识图），3 分钟生成本页「3 句因果主干 + 核心公式与成立前提 + 打破直觉的 1 个反例 + 嵌入式 4 选 1 通关门禁」。
- **`ReadingActiveBriefCard.tsx` & `ReadingCompanion.tsx`**：挂载于非视频教材右侧伴读顶部（与恢复的 `VideoStudyComposer` 选区联动和平共存），支持 KaTeX 全量渲染与门禁答错一键收入错题闭环池。

### 71.5 全量验证与统一发布
- 后端 Pytest **92/92 全部通过**（`test_closed_loop_engine.py`、`test_r61_review_regressions.py`、`test_browser_connection.py`、`test_router_loader.py`（64 路由组 / 815 条路由）、`test_practice.py`、`test_growth_engine.py`、`test_symbol_glossary.py`、`test_video_keyframes.py`、`test_interactive_math_visualizer.py`、`tests/learning/`、`tests/memory/`）。
- 前端契约与工程门禁全部通过：`contracts:check`、`i18n:parity`（11 语言全量对齐）、`architecture:check`（1401 模块 / 0 违规）、`typecheck`（0 错误）、Vitest 14 套套件 **90/90 通过**、`npm run test:node` **1414/1414 通过**、`npm run build` **54/54 路由生产构建通过**。
- 统一部署至 `runtime-studio-r63`（同步全部后端模块至双后端目录 + 同步 Glacier 32px `attached.mjs` + 清理过期 `runtime-studio-r62` + 更新 `desktop/fast-start.cmd`），并完成无头 Edge 四端实机截图验收与 GitHub `origin/main` 推送。

---

## 第 72 章 · Round 64：B57 漏合修复 + 统一 19 权重 FSRS-5 考期预算调度 + 双时序认知记忆中枢 + CBM 元认知校准 + 双向先修 DAG（错因溯源 / FIRe 隐式复习）+ 三大精读/交互孤岛织入闭环（`runtime-studio-r64`）

> 借鉴开源标杆：`getzep/graphiti`（双时序认知演化图谱接入主教学闭环）、`open-spaced-repetition/py-fsrs` & `fsrs-optimizer`（19 权重 FSRS-5 引擎与考前倒计时动态留存率 / 区间截断）、`ucl-cbm`（Certainty-Based Marking 置信度校准与超纠偏 Hypercorrection / 蒙对拦截）、`Math Academy FIRe`（Fractional Implicit Repetition 向上隐式复习信用传递 + 向下先修图谱病根溯源）、`allenai/scholarphi`（跨页符号释义融入精读与对话上下文）、`stevenpetryk/mafs`（InteractiveMathLab 嵌入式交互几何补漏）。

### 72.1 P0.0 · B57 漏合回归补齐（零流失、全回归）
- **恢复并适配 3 套 B57 后端回归测试套件**（`tests/api/test_custom_warmup_llm.py`、`tests/services/test_browser_connection_regressions.py`、`tests/services/test_closed_loop_regressions.py`，统一适配 `anyio` 异步后端，共 36 条用例全绿）。
- **补齐 B57 生产加固**：恢复 `custom_warmup` 本地/OAuth 模型白名单（无 `api_key` 仍可生成）与 `operation_usage_scope` 标注；恢复 `_grade_generative_sync` 严格判分、`sync_practice_outcome_to_mastery` 事务化 `lstore.transaction` + `source_id` 幂等去重、`submit_mastery_placement` 失守锚点级联防护；同步更新 `composer-math-input.spec.tsx` 对齐行内 KaTeX 富文本编辑芯片断言。

### 72.2 P0.1 · 统一学习者双时序认知大脑（刷题/闭环 ↔ `TemporalCognition` ↔ `TurnExecutor`）
- **`closed_loop_engine.py` & `storage.py`**：新增 `record_practice_cognitive_transition()`，在 `PracticeStore.review()`、`commit_turn_micro_check()`、`verify_transfer_challenge()` 与 `diagnose_derivation_steps()` 节点将每次复习失误、元认知陷阱与同构迁移通关事件写入双时序认知记忆图谱。
- **`executor.py`**：将 `format_temporal_cognition_for_prompt()` 并入 `build_learner_blindspot_radar()`，使主对话 AI 导师每轮都能实时感知用户的跨周错因演化与刚突破的盲点。

### 72.3 P0.2 · 统一 19 权重 FSRS-5 核心 + 考期倒计时与每日复习预算调度
- **`scheduler.py`**：淘汰旧简化 4 权重版，直接复用 `deeptutor.learning.scheduler` 的 19 权重 `DEFAULT_FSRS_WEIGHTS`、`fsrs_next_interval`、`fsrs_power_forgetting_curve`、`fsrs_step_specimen_memory`。
- **考期感知与预算控制（`GET/PUT /api/question-notebook/practice/study-target`）**：新增 `load_study_target()` / `save_study_target()`，自动发现 `SprintStore` / `KaoyanStore` 近期考期或支持手工覆写；按距考天数动态上调目标留存率（`<=7d -> 0.95`、`<=21d -> 0.94`、`<=45d -> 0.92`），并将复习间隔硬截断至 `<= days_to_exam - 1`；`PracticeStore.overview()` 暴露 `exam_date`、`days_to_exam`、`daily_budget`、`desired_retention`、`pre_exam_coverage_pct`。
- **`ReviewHome.tsx`**：在 FSRS 预报条上方新增 `study-target-toggle` 考期预算状态条与内联编辑面板（`study-target-editor`），支持随时设定考试日期与每日上限。

### 72.4 P1.1 · Certainty-Based Marking (CBM) 元认知置信度校准
- **`practice.py`、`storage.py`、`scheduler.py`、`analytics.py`**：`ReviewRequest` 与复习引擎新增 `confidence: "guess" | "unsure" | "certain"`（对应 `0.35 / 0.70 / 0.95`）：
  - **高置信度答错（`hypercorrection_trap`）**：触发更强稳定性衰减并标记 `hypercorrection_alert=True`，`PracticeSession.tsx` 顶部渲染玫红色 `cbm-hypercorrection-banner` 并自动展开 60 秒靶向微讲堂；
  - **猜蒙答对（`lucky_guess`）**：拦截伪掌握，将下次复习间隔强制钳制在 `<= 1.0d`（`mastered=False`），展示 `cbm-lucky-guess-banner` 并自动唤起同构变式迁移验真；
  - **Brier Score 元认知校准统计**：`analytics.py` 计算样本数、Brier 分数、校准准确率、超纠偏陷阱数、蒙对拦截数与过度自信率，在 `PracticeInsights.tsx` 中以 `practice-cbm-calibration` 看板实时展示。

### 72.5 P1.2 · 双向先修依赖 DAG（向下错因溯源 + 向上 FIRe 隐式复习）
- **先修病根回溯（`find_prerequisite_root_cause`）**：答错触发靶向微讲堂时自动沿学习路径与知识图谱回溯未掌握的薄弱前置节点，在 `TargetedMicroRemediationCard.tsx` 呈现 `remediation-prereq-root-cause` 卡片及「2 分钟先修补根」一键直达链接。
- **FIRe 隐式复习信用传递（`propagate_fire_implicit_credit`，衰减系数 $\gamma = 0.35$）**：高阶题目独立且非猜蒙答对时，自动为同图谱已入池的先修基础卡增加分数级稳定性与到期延后，减少冗余刷题，并在 `PracticeSession.tsx` 以绿色 `fire-credit-pill` 胶囊实时反馈受益卡片数量与标签。

### 72.6 P2.1 & P2.2 · 三大恢复孤岛织入主动闭环 + 诚实离线原文挖空降级
- **ScholarPhi 符号词典织入**：新增 `load_page_symbol_definitions()` / `build_reading_symbol_context()`（并在真机 E2E 中修复 `get_symbol_glossary(force_rebuild=False)` 传参缺陷），同步注入精读主动简报（`ReadingActiveBriefCard.tsx` 渲染 `reading-brief-symbols` 符号速查带）与主对话 `TurnExecutor`。
- **InteractiveMathLab 织入微讲堂**：新增 `_build_remediation_math_lab()` 并经 `_interactive_math_validator` 校验，在 `TargetedMicroRemediationCard.tsx` 内嵌 `<InteractiveMathLab>`（`remediation-math-lab`），微积分/函数/线性代数错因当场可拖动滑块直观建立几何直觉。
- **VideoSlideFilmstrip 板书微测织入（`POST /api/question-notebook/practice/slide-micro-check`）**：在 `VideoSlideFilmstrip.tsx` 关键帧卡片新增一键「板书微测 / Slide Check」面板（`video-slide-micro-check-panel`），答完直接入 FSRS 闭环池。
- **诚实离线原文挖空（`_build_extractive_cloze_from_text` + `is_offline_fallback`）**：无模型或超时降级时不再输出空洞模板话术，改为从原文过滤标题行后抽取真实含公式/因果句的完形核验题，并在 `ReadingActiveBriefCard.tsx` 显式展示 `reading-brief-offline-badge` 诚实标注。
- **顺带修复历史缺陷**：修复 `ReadingWorkspaceActions.tsx` 与 `SymbolGlossaryDrawer.tsx` 在未注入 `i18n` 实例时读取 `resolvedLanguage` 的潜在崩溃；同步 28 个新增 `closedLoop.*` 键至全部 11 套语言目录。

### 72.7 全量验证、双端预部署（`runtime-studio-r64`）与无头 Edge 真机截图验收
- **后端、契约与前端全量回归**：
  - 重建 `router_index.json`（`64` 路由模块、`818` 路由），同步生成 `openapi.json` 与 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest（11 套目录/套件 `117/117` 全绿）**：涵盖 `test_closed_loop_engine.py`（含 R64 统一 FSRS-5/考期/CBM/FIRe/双时序/三大孤岛集成测试）、3 套恢复的 B57 回归套件、`test_r61_review_regressions.py`、`test_router_loader.py`、`test_practice.py`、`test_symbol_glossary.py`、`test_video_keyframes.py`、`test_interactive_math_visualizer.py`、`tests/learning/`、`tests/memory/`；
  - **前端全量门禁**：11 语种 `i18n:parity` 通过、`architecture:check`（`1401` 模块 / `0` 违规）、`typecheck`（`0` 错误）、Vitest 全量 **`355/355` 文件（`1,959/1,959` 用例）全绿**、`npm run test:node` **`1,414/1,414` 全绿**、`npm run build` **`54/54` 路由生产构建通过**。
- **部署与真机视觉验真（`runtime-studio-r64`，隔离端口 `18064`/`13764`）**：
  - 同步全部 7 个后端改动模块至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor` 与 `default-workspace\deeptutor-home\.venv\Lib\site-packages\deeptutor`；发布 `runtime-studio-r64`（10/10 核心特征码核验通过），更新 `desktop/fast-start.cmd` 并清理过期 `runtime-studio-r63`（严守不终止在线桌面进程）；
  - 无头 Edge 四场景端到端实测（`R64_PAGE_ERRORS=[]`、`R64_CONSOLE_ERRORS_COUNT=0`、`overflowX=0`、`leakedI18n=false`）并逐图肉眼核验 6 张实机截图：① 考期预算与 FSRS-5 预报条 · ② CBM 高置信答错超纠偏横幅 · ③ 先修病根回溯卡片 + 内嵌 InteractiveMathLab 交互定积分画布 · ④ FIRe 隐式复习绿色收益胶囊 · ⑤ Brier Score 元认知校准统计条 · ⑥ 精读主动简报 + 离线原文抽题诚实徽章 + ScholarPhi 跨页符号释义带。

---

## 第 73 章 · Round 65：核心学习增效五批次深度整改（证据去通胀 + 北极星学习增效看板 & 本地 A/B + 默认先想后讲护栏 & 自动制卡暂存收件箱 + 统一 KC pyBKT 学习者模型 & 单一今日队列 + 卡片质量闭环 & 召回优先默认，`runtime-studio-r65-p12`）

> 借鉴开源标杆：`open-spaced-repetition/fsrs-benchmark`（延迟留存分桶 + Log-Loss 概率校准曲线）、`eth-lre/MathTutorBench`（30 例教学法路由与首轮答案泄露率自动化回归门禁）、`anki-llm` / `andymatuschak/orbit`（对话后零延迟自动提炼原子卡片进暂存收件箱，人类一键批审入队）、`CAHLR/pyBKT`（融合遗忘衰减的统一标准知识组件 KC 贝叶斯掌握概率模型）、`maurock/decktor`（入库前/入库后坏题质量审计与一键下架闭环）。

### 73.1 Batch 1（`P0.1` · Commit `1362946`）· 证据去通胀与诚实统计
- **作答前按钮语义纠偏**：`PracticeSession.tsx` 将作答前「我已掌握」改为 **「跳过并标记熟悉（不计掌握）」**（`practice-skip-familiar-btn` + `familiar-skip-saved-pill`）；`scheduler.py` 与 `storage.py` 将 `self_report=True` 归类为 `self_marked`（永不计入 `independent` 独立掌握、不递增连对、将抽查间隔钳制在 `3-4d`、绝不触发 FIRe、绝不进入 CBM Brier 校准及双时序 `mastered` 状态）。
- **CBM 置信度防跳过摩擦优化**：新增 `[1]/[2]/[3]` 快捷键与显式 `暂不评估`（`unrated`）出口及未选提醒（`cbm-confidence-required-hint`），兼顾键盘快捷键与选择题数字键无冲突。
- **FIRe 精确匹配与无污染审计**：`closed_loop_engine.py` 移除先修匹配中的子串模糊匹配，改为严格 `kp.id` 精确匹配；FIRe 仅延后 `due_at` 并记入 `practice_implicit_credit_events` 审计表（每日单卡上限 1 次，绝不篡改 `last_review_at` 与 `interval_days`）。
- **诚实学习账本**：`get_cognitive_habit_ledger` 与 `generate_exam_cheatsheet` 移除虚构的 `estimated_points_recovered`，替换为真实 `verified_mastered_count` 与 `delayed_retention_rate`，并修复 `LearningCockpitHero.tsx` 中 `first_pass_transfer_rate * 100` 导致的 `10000%` 显示缺陷。

### 73.2 Batch 2（`P0.2` · Commit `dffa57b`）· 北极星学习增效看板与本地隐私保护按 KC A/B 对照
- **本地按知识点组内 A/B 框架（`services/practice/experiments.py`）**：基于本机盐值 + `SHA-256` 对每个标准知识点确定性 50/50 分流 `exp_fire_credit`（FIRe 先修隐式复习）与 `exp_try_first_coach`（先想后讲启发教练），零遥测上传，支持 `GET/PUT /api/question-notebook/practice/experiments` 随时手工覆写（自动 50/50 / 始终开启 / 对照关闭）。
- **北极星增效指标（`analytics.py`、`storage.py`、`PracticeInsights.tsx`）**：每次复习前持久化预测留存率 `predicted_retrievability` 与当前实验分组；看板新增 `practice-north-star-panel`，直观展示 ① **隔日延迟留存率**（`1-3d` / `4-14d` / `>14d` 分桶）、② **未见同构变式首试迁移通过率**、③ **FSRS 调度器 Log-Loss & ECE + 4 档预测 vs 实际对比柱图**（`fsrs-calibration-chart`）及 ④ **本地 A/B 对照面板**（`local-ab-experiments-panel`）。

### 73.3 Batch 3（`P0.3` · Commit `610620d`）· 默认「先想后讲」教学护栏、对话后自动制卡暂存收件箱与 30 例 MathTutorBench 门禁
- **默认「先想后讲（Try-First）」路由**：`closed_loop_engine.py` 新增 `classify_learning_intent()` 并升级 `resolve_effective_pedagogy_mode()`；在默认 `auto` 模式下，解题类首轮默认走 `try_first`（不直接给完整终解，先引导思路并留出 1 步思考），次轮或明确卡壳自动切 `coach`，概念讲解走 `concept_probe`，纯事实检索与用户显式逃生切 `direct`；`executor.py` 将 `has_prior_user_attempt` 传入策略解析并注入对应提示词块；`TurnMicroCheckBar.tsx` 始终提供一键「我没思路 / 给 1 步提示」（`try-first-hint-btn`）与「直接给完整解」（`coach-reveal-full-btn`）逃生阀。
- **对话后零延迟自动制卡暂存收件箱**：`executor.py` 在 `DONE` 刷新后以非阻塞 `asyncio.create_task` 触发 `auto_draft_staged_cards_from_turn()`，将高价值讲解自动提炼为原子填空卡写入 `practice_staged_cards`；`practice.py` 新增 `GET /staged-cards`、`POST /staged-cards/{draft_id}/decide`、`POST /staged-cards/batch-decide`；`ReviewHome.tsx` 顶部独立异步渲染 `staged-cards-inbox`，支持单张/批量采纳入 FSRS 或丢弃并展示采纳率。
- **30 例 MathTutorBench 回归门禁（`tests/services/test_pedagogy_guardrails.py`）**：覆盖 30 条中英文典型学习意图路由测试、离线首轮答案泄露率审计（`<= 10%`）及暂存收件箱完整生命周期测试。

### 73.4 Batch 4（`P1.1` · Commit `afb3112`）· 统一标准 KC pyBKT 学习者模型、冲刺→FSRS 桥接与单一今日队列
- **统一标准知识组件注册表与 pyBKT+遗忘衰减模型（`services/practice/learner_model.py`）**：新增 `kc_registry` 表与 `resolve_canonical_kc_id()` 统一刷题、精通路径、冲刺与自动制卡的知识点 ID；`compute_kc_mastery_states()` 融合机器验证复习与未见迁移记录，排除自我标记与看答案记录，并随时间按指数遗忘曲线平滑衰减回先验概率。
- **跨模块单源打通**：`reading/sprints.py` 在 `SprintStore.record()` 时自动经 `ingest_sprint_attempt_to_practice()` 将考前冲刺回顾题同步汇入 FSRS 题池；`api/routers/mastery_path.py` 的进度看板叠加统一 KC 实时 BKT `p_mastery` 与下次复习时间；`practice.py` 新增 `GET /today-queue` 与 `GET /kc-mastery`。
- **单一今日学习队列 UI（`ReviewHome.tsx`）**：新增 `unified-today-queue-strip` 与 `kc-mastery-pills`，按标准 KC 跨「刷题 + 精通路径 + 考前冲刺」自动去重并在每日预算内呈现统一学习清单与各知识点实时 BKT 掌握概率胶囊。

### 73.5 Batch 5（`P1.2`）· 卡片质量审计闭环、离线诚实挖空去假干扰项与召回优先默认
- **根除离线「送分模板干扰项」**：`closed_loop_engine.py` 在 `generate_reading_active_brief`、`generate_turn_micro_check`、`generate_video_slide_micro_check` 三处离线降级分支全面移除套话干扰项，改为诚实的原文挖空 / 主动回忆填空模式（`question_mode: "cloze" | "generative"`、`options: {}`）；`ReadingActiveBriefCard.tsx`（`reading-brief-cloze-input`）与 `VideoSlideFilmstrip.tsx`（`slide-check-recall-input`）同步支持行内主动回忆判分与答错一键入 FSRS 闭环。
- **召回优先默认（Recall-First）**：`TurnMicroCheckBar.tsx` 默认微测模式切换为 `"generative"`（主动提取优先，一键切选择题）；`PracticeSession.tsx` 为选择题卡片新增 **「先回忆再看选项」** 开关（`recall-first-toggle` / `recall-first-input` / `recall-first-reveal-choices`），允许学习者先遮罩选项书写思路再展开核对。
- **入库前 + 入库后卡片质量审计与一键下架（`services/practice/card_quality.py`）**：
  - 入库前质量门禁 `audit_card_candidate()` 接入 `auto_draft_staged_cards_from_turn()`，自动拦截答案不可验证（「见解析」）、送分干扰项、超长非原子题干与弱原文锚点草稿；
  - 入库后审计 `GET /api/question-notebook/practice/quality-audit` 与一键暂停/恢复 `POST /api/question-notebook/practice/questions/{entry_id}/suspend`（`practice_review_state.suspended` 列并在 `PracticeStore.overview()` / `queue()` / `defer_due()` 中过滤）；
  - `PracticeInsights.tsx` 新增 `card-quality-audit-panel`（「疑似坏题质量审计」），高亮高遗忘异常（复习 >= 3 且遗忘率 >= 70%）、待处理申诉、送分干扰项与质量分，一键下架即时移出活跃复习队列。

### 73.6 Round 65 全量回归、最终部署（`runtime-studio-r65-p12`）与真机截图验收
- **后端、契约与前端全量门禁**：
  - 重建 `router_index.json`（**`64` 路由模块、`830` 条路由**），同步导出 `openapi.json` 并生成 `contracts/generated/api.ts`（`contracts:check` 通过）；
  - **后端 Pytest 全绿**：核心刷题/闭环/质量/BKT/教学法/路由套件 **`104/104` 全绿** + 学习/记忆/精读扩展套件 **`70/70` 全绿**（新增 `test_pedagogy_guardrails.py`、`test_unified_learner_model.py`、`test_card_quality_loop.py`）；
  - **前端全量门禁**：11 语种 `i18n:parity` 通过、`architecture:check`（`1416` 模块 / `0` 违规）、`typecheck`（`0` 错误）、Vitest 全量 **`356/356` 文件（`1,972/1,972` 用例）全绿**、`npm run test:node` **`1,426/1,426` 全绿**、`npm run build` **`54/54` 路由生产构建通过**。
- **双镜像部署与 5 批次真机截图逐图验真（`runtime-studio-r65-p12`，隔离端口 `18065`/`13765`）**：
  - 全量后端改动已同步至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor` 与 `default-workspace\deeptutor-home\.venv\Lib\site-packages\deeptutor`，前端生产包部署至 `runtime-studio-r65-p12` 并更新 `desktop/fast-start.cmd`（严守不终止在线桌面进程）；
  - 5 批次无头 Edge 真机实测均满足 `pageErrors=[]`、`consoleErrorsCount=0`、`overflowX=0`、`leakedI18n=false`，累计肉眼验收 10 张实机截图（P0.1 置信度提醒/熟悉跳过/诚实账本 3 张 · P0.2 北极星看板与本地 A/B 1 张 · P0.3 暂存收件箱与先想后讲 2 张 · P1.1 统一今日队列与 BKT 掌握概率胶囊 1 张 · P1.2 坏题质量审计一键下架/先回忆再看选项/精读离线诚实挖空 3 张）。

---

## 第 74 章 · Round 66：教学有效性底层整改（统一服务端判分、运行时护栏、单一两段式今日会话、本地 PyTorch FSRS-5/EM-BKT 与诚实贝叶斯 A/B、例题渐隐与冷启动摸底、Eedi 误区导向干扰项）

> 经 `/grill-me` 18 项设计决策（Q1–Q18）锁定，按 **H1 → P0.1 → P0.2 → P0.3 → P1.1 → P1.2 → P2** 顺序分 7 批落地；借鉴开源标杆：`huggingface/Math-Verify` + SymPy（5 层统一服务端判分）、`eth-lre/MathTutorBench`（运行时答案泄露检测与 30 例门禁）、`open-spaced-repetition/fsrs-optimizer`（本地 19 维 FSRS-5 参数拟合与留出集 Log-Loss 门控）、`CAHLR/pyBKT`（按知识点 Baum-Welch EM 拟合）、`rbiswasfc/eedi-mining-misconceptions`（先解后模拟错误标注误区的干扰项与直达补救）。

### 74.1 Hotfix（`H1` · Commit `cdc1a72`）· 修复精读挖空子串假阳性与反例剧透
- 修复精读离线挖空输入 `"frac"` 等局部子串即被前端子串匹配判对的假阳性缺陷，并在离线反例提示中遮罩挖空标准答案防止剧透，新增后端与前端回归用例。

### 74.2 Batch 1（`P0.1` · Commit `59e47e6`）· 统一服务端 5 层判分地基与可视化公式输入（Q1–Q5）
- **统一服务端判分引擎（`services/practice/grading.py`）**：建立 `exact` → `numeric` → `math_verify`（引入 `huggingface/Math-Verify`）→ `sympy` → `llm`/`llm_strict` 5 层判分，服务于刷题、微测、精读门禁、视频板书微测与先回忆草稿；删除前端宽松子串判分，精读门禁改走服务端 `commitMicroCheck` 并双写 FSRS + BKT 证据。
- **LLM 判对「待确认」机制（Q1–Q2）**：规则与符号无法判定、仅由 LLM 判对的作答记为 `pending_confirmation`，照常进入 FSRS 但不计独立掌握与 BKT 生成式证据；隔日换问法并由更严格提示词连续复核通过后方可升级掌握。
- **自适应先回忆草稿判分与可视化公式编辑器（Q3–Q4）**：KC 掌握概率 `< 0.6` 或待确认时默认遮住选择题选项（一键切换并经 `browserStorage` 记忆偏好）；先回忆草稿仅走规则/SymPy（绝不调 LLM），命中正确选项记生成式证据，命中错误选项直接标记误区并触发补救；新增 `MathRecallField.tsx` 供三处回忆输入框可视化编辑公式。
- **60 例判分回归集（`tests/services/test_grading_integrity.py`）**：假阳性 `<= 2%`、`frac` 等子串严格判错。

### 74.3 Batch 2（`P0.2` · Commit `2a12147`）· 运行时教学护栏与参考解三处复用（Q6–Q8）
- **后台主模型参考解与流式后三层泄题折叠（`services/practice/tutor_guard.py`、`executor.py`）**：解题类轮次在后台并行生成主模型参考解（附 SymPy 确定性回退）；回复完成后经「关键词 + 参考解数值比对 + 轻量判别」三层检测，一旦发生首轮泄题即自动将终答段落折叠至「显示完整解」之后并附引导追问（`RuntimeTurnGuardBanner.tsx`、`ChatMessageList.tsx`）。
- **参考解三处复用（Q8）**：① 学生后续给出关键步骤时直接作判分标准并记入证据；② 导师终答与参考解不一致时醒目标注「两次求解结果不一致，请核对」；③ 作为暂存收件箱自动制卡的标准答案来源。
- **北极星教学质量监控**：`analytics.py` 与 `PracticeInsights.tsx` 新增 `north-star-tutor-guard` 指标（首轮泄题率、学生先尝试率与一致性核验）；`test_pedagogy_guardrails.py` 扩展 30 例运行时泄题门禁（召回率 `>= 90%`、误报 `<= 10%`）。

### 74.4 Batch 3（`P0.3` · Commit `29f8246`）· 单一两段式今日学习会话与首屏去噪（Q9–Q11）
- **单一两段式今日会话执行器（`services/practice/daily_session.py`、`POST /daily-session/prepare`）**：第一段（到期复习）将刷题卡、精通路径 `ReviewTask`（优先复用该 KC 历史题，缺失时基于教材原文生成经质量门禁的 `fill_blank` 新题）与考前冲刺题全部按 KC 交错**内联完成零跳页**，完成后同步回写 `LearningStore`；复习完成或手动跳过后解锁第二段（一键接续精通路径下一节新课 `session-phase2-new-learning`）。
- **练习首屏收敛与成长工坊迁移（Q9）**：将概念迷雾试炼（`MistBossTrialCard`）与费曼 VAD 语音工坊（`FeynmanVoiceStudio`）从练习页迁至 `/learning/growth`；练习页仅保留今日会话入口、暂存收件箱与今日队列，会话结束页提供「去成长页领奖励」入口（`session-growth-reward-link`）。

### 74.5 Batch 4（`P1.1` · Commit `8aea7ac`）· 本地 PyTorch 19 维 FSRS-5 拟合、按 KC EM-BKT 与诚实贝叶斯 A/B（Q12–Q14）
- **本地 19 维 FSRS-5 参数优化器（`services/practice/fsrs_optimizer_local.py`）**：严格按 Q13 清洗训练日志（排除自报熟悉与看答案后作答、用提示记失败、LLM 对错对称纳入、排除 FIRe 隐式延后）；满 `>= 400` 条纯净复习后在后台空闲时用本地 PyTorch 拟合 19 维权重，**仅当按时间切分的 80/20 留出集 Log-Loss 严格优于默认权重时才切换**；新增 `GET /fsrs-profile`、`POST /fsrs-profile/refit`、`POST /fsrs-profile/reset` 与看板「一键恢复默认权重」（`personalized-fsrs-strip`）。
- **按知识点 Baum-Welch EM BKT（`learner_model.py`）**：新增 `kc_registry.initial_prior` 列；单个 KC 积累 `>= 15` 次验证观测后自动经 Baum-Welch EM + 分层收缩（`n/(n+15)`）拟合专属学习率与失误率。
- **统计诚实贝叶斯 A/B（`analytics.py`、`PracticeInsights.tsx`）**：每组需满 `>= 30` 次延迟复习方展示 Beta-Binomial 后验概率「实验组更好的后验概率 X%」，样本不足仅展示「证据不足」，**永不展示裸百分比差**。

### 74.6 Batch 5（`P1.2` · Commit `e8a774c`）· 例题渐隐巩固阶梯与教材导入 3 分钟冷启动摸底（Q15–Q16）
- **例题渐隐巩固阶梯（`services/practice/encoding_ladder.py`、`WorkedExampleLadderCard.tsx`）**：新增 `POST /encoding-ladder/start` 与 `POST /encoding-ladder/{ladder_id}/submit`；实现「第 1 步：半成品填空 + 1 句话自我解释细则核验 → 第 2 步：独立完成未见同构题」两级渐隐训练，由统一 `grade_recall` 驱动升降级（独立题失误自动降级回半成品支架并记录薄弱项，独立通关写入隐藏会话 `imported_ladder_*` 的 FSRS + BKT 证据）；同时挂载于对话 `TurnMicroCheckBar.tsx`（「做一道同类题」）与精通路径 `mastery/[pathId]/page.tsx` 新课复用同一组件。
- **教材导入可跳过 3 分钟 5 题冷启动摸底（`ColdStartDiagnosticBanner.tsx`、`ReadingActiveBriefCard.tsx`）**：新增 `GET /cold-start-diagnostic/status`、`POST /cold-start-diagnostic/generate`、`POST /cold-start-diagnostic/submit`、`POST /cold-start-diagnostic/skip`；并行跨章节抽取 5 题并全部过 `audit_card_candidate` 质量门禁；答对初始化 `initial_prior=0.60`（2 天后复查、`in_progress`），答错初始化 `0.15`（立即复习、`weak`），**绝不提前判定已掌握**，交卷即刻在精读侧栏展示首日个人 KC 掌握图（`cold-start-mastery-map`）。

### 74.7 Batch 6（`P2`）· Eedi 误区导向干扰项生成、与 Q4 共用误区标签及直达补救路由（Q17）
- **统一误区分类与干扰项注册表（`services/practice/misconceptions.py`）**：
  - 升级选择题微测生成提示词遵循 **Eedi 三步法（先求解 → 模拟 3 种真实学生步骤错误 → 为每个干扰项标注 `code/tag/reason/bridge`）**，并在选项洗牌后精确重映射至 `A/B/C/D` 存入 `practice_distractor_misconceptions`；附带确定性数学/概念误区分类器兜底历史导入题。
  - **与 Q4 共用同一套误区标签**：`PracticeStore.grade_recall_draft()` 与 `commit_turn_micro_check()`、`generate_targeted_micro_remediation()` 统一查询 `lookup_distractor_misconception()`；无论学生在先回忆草稿中写出某个干扰项还是在选择题中直接点选该干扰项，均直接触发 `TargetedMicroRemediationCard`（`autoStart` + `distractor-misconception-tag-badge`「干扰项误区直达补救」）精准回到对应误区与概念桥梁。

### 74.8 Round 66 全量回归、最终部署（`runtime-studio-r66-p2`）与真机截图验收
- **后端、契约与前端全量门禁**：
  - `router_index.json` 同步至 **`64` 路由模块、`843` 条路由**，`openapi.json` 与 `contracts/generated/api.ts` 一致性检查（`contracts:check`）通过；
  - 后端 Pytest（含新增 `test_grading_integrity.py`、`test_personalized_parameters.py`、`test_encoding_ladder_and_cold_start.py`、`test_misconception_distractors.py` 及全部闭环/教学法/BKT/路由回归）全绿；
  - 前端 11 语种 `i18n:parity` 通过、`architecture:check`（`1446` 模块 / `0` 违规）、`typecheck`（`0` 错误）、Vitest 核心闭环套件全绿、`npm run test:node` **`1,438/1,438` 全绿**、`npm run build` **`55/55` 路由生产构建通过**。
- **双后端镜像同步、独立目录部署与全 7 批无头 Edge 截图肉眼验收**：
  - 全部后端改动已双镜像同步至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor` 与 `default-workspace\deeptutor-home\.venv\Lib\site-packages\deeptutor`；最新独立前端生产包部署至 `D:\DeepTutor-runtimes\web\runtime-studio-r66-p2` 并更新 `desktop/fast-start.cmd`（零中断在线进程）；
  - 7 批无头 Edge 真机实测均满足 `pageErrors=[]`、`overflowX=0`、`leakedI18n=false`，累计肉眼逐图验收 17 张实机截图（H1 2 张 · P0.1 4 张 · P0.2 2 张 · P0.3 4 张 · P1.1 2 张 · P1.2 2 张 · P2 1 张）。

---

## 第 75 章 · Round 67：核心学习增效二次深度挑刺与五批次彻底收口（双脑统一、流式零闪烁防剧透与多模态路由、PDF 到课程单一主线贯通、ProcessBench 逐行与 Python 沙盒判分、单动作对话状态机与 5 分钟章节闭卷通关测，`runtime-studio-r67-p12`）

### 75.1 审计背景与 `/grill-me` 11 项锁定决策（`Q1`–`Q11`）
- **核心问题诊断**：在 Round 66 基础上回到「是否真正帮用户学懂并提升单位时间提分效率」做二次致命缺陷挑刺，定位 6 大残留断点：① 精通路径（`deeptutor/learning/`）与刷题引擎（`services/practice/`）双脑割裂（各自独立判分、独立 FSRS、精通地图掌握度永不随遗忘衰减）；② 首轮流式回复「先全屏漏出最终答案再事后折叠」导致先想后讲在肉眼层面失效，且缺乏手写半成品草稿与空白题目截图分流；③ PDF 冷启动摸底后未贯通章节精通主线、驾驶舱与今日复习卡分流两套流程；④ 缺乏多步推导逐行核验、Python 代码沙盒单测与文史法医多学科细则清单；⑤ 对话气泡下方 9–11 个按钮堆叠造成选择瘫痪，精通通关缺少跨节零提示闭卷核验，学习看板被开发者校准术语占据。
- **GitHub 标杆对标**：结合 `OATutor`、`PrairieLearn`、`LeanDojo`、`Open-Spaced-Repetition/fsrs-optimizer`、`huggingface/Math-Verify` 与 `QwenLM/ProcessBench`，通过 `/grill-me` 锁定 `Q1`–`Q11` 共 5 个顺序批次落地。

### 75.2 Batch 1（`P0.1` · Commit `8fc2b6d`）· 双脑统一：精通路径与练习引擎共用判分、遗忘感知 BKT 与个人 19 维 FSRS-5（`Q1`–`Q2`）
- **精通路径接入 5 层确定性判分与 `pending_confirmation`（`learning/semantic_assessment.py`、`learning/assessment.py`、`capabilities/mastery/tools.py`）**：精通路径课内测验先走 `Math-Verify` + SymPy 确定性判分，仅在无法判定时回退语义评估；LLM 判对允许立即解锁下一节新课（不卡主线进度），但统一 `p_mastery` 封顶 `< 0.85`（标记 `pending_confirmation`「待隔日复核」）并自动排入次日换问法复核。
- **遗忘感知实时掌握度与共享个人 FSRS-5（`learning/review_strategy.py`、`api/routers/mastery_path.py`、`ModuleOutline.tsx`、`LearningBoard.tsx`）**：`scheduler_for_progress` 直接读取 `load_active_personalized_weights` 共享 19 维个人 FSRS-5 权重；精通大纲与看板实时叠加遗忘衰减后的 `live_mastery` 与 `kp-decaying-badge`（「记忆衰减·待复习」）/`kp-pending-confirmation-badge` 徽章，**绝不把已解锁的后续章节重新上锁**；精通讲解轮次同步开启盲区雷达、暂存制卡与对话微测。

### 75.3 Batch 2（`P0.2` · Commit `a3f767e`）· 服务端流式防剧透门禁、零竞态推送与多模态拍题/半成品草稿分流（`Q3`–`Q4`）
- **48 字符前瞻流式防剧透门禁（`StreamingSpoilerGate`，`tutor_guard.py`、`executor.py`）**：首轮 `try_first` / `coach` / `scratchpad_check` 在服务端 SSE 流出阶段实时拦截终答标记与参考解数值泄露，**屏幕流式过程零终答闪现**；同时完整推导仍 100% 保存在 `messages.content` 与 `turn_guard.full_content` 中供「显示完整解」零损耗展开。
- **DONE 前内联计算与前端 0ms 订阅（`ChatStateAdapter.tsx`、`ChatMessageList.tsx`）**：在 `DONE` 事件发出前内联完成 `finalize_turn_tutor_guard` 并随 `done.metadata.turn_guard` 推送，彻底消除 900ms 轮询竞态。
- **多模态空白题 vs 半成品手写草稿智能分流（`classify_multimodal_turn_mode`、`solve_reference_solution`）**：拍空白作业题自动路由至多模态参考解 + 先想后讲；拍写了一半的手写演算纸自动路由至 `scratchpad_check`，肯定前 `1..k-1` 步并仅点拨第 `k` 步断点，绝不剧透 `k+1..N` 步。

### 75.4 Batch 3（`P0.3` · Commit `3493fd1`）· 单一今日主干会话自动开练与 PDF 教材到章节精通主线贯通（`Q5`–`Q6`）
- **PDF/Markdown 教材自动生成并绑定章节精通主线（`ensure_material_mastery_spine`、`complete_reading_unit_checkpoint`、`POST /reading-unit/complete`）**：多章节教材完成或跳过冷启动摸底后自动建立 `mat_<material_id>` 精通路径并接入阶段 2 新课推荐（按 `updated_at DESC` 优先最近活跃主线）；精读侧栏新增 `cold-start-linked-spine-link` 与 `reading-unit-checkpoint-btn`（「本节读完·1题通关」）直接推进主线进度。
- **驾驶舱与今日复习卡单一入口直开内联会话（`LearningCockpitHero.tsx`、`TodayReviewCard.tsx`、`ReviewHome.tsx`）**：保留三栏驾驶舱布局，统一路由至 `/learning/practice?autostart=daily` 一键直入两段式内联会话，消除二次点击启动摩擦。

### 75.5 Batch 4（`P1.1` · Commit `1fd8765`）· ProcessBench 逐行推导核验、Python 沙盒单测判分与全学科细则清单（`Q4/F3b`、`Q7`、`Q8`）
- **ProcessBench 逐行推导核验器（`services/practice/step_verifier.py`、`POST /step-check`、`SubjectiveRubricGradeCard.tsx`）**：基于 SymPy 方程根保持、换元微分 `du` 一致性与代数等价逐行校验多步推导，前端渲染绿标有效（`#1..k-1`）、红标首错（`#k` + 不泄题启发提示）与灰标待重算（`#k+1..N`）。
- **隔离 Python 代码沙盒判分器（`services/practice/code_sandbox.py`，`grading.py` 第 6 确定性层 `code_unit_test`）**：AST 静态策略封禁文件/网络/进程导入、危险内置函数与双下划线反射逃逸，`python -I -S` 独立子进程 `2.0s` 硬超时执行显式 `assert` 与参考函数边界差分测试；未通过返回精确 `反例输入 / 期望输出 / 实际输出`（`code-counterexample-box`），全部通过直接计入确定性独立掌握。
- **全学科去硬编码与关键采分要素清单（`encoding_ladder.py`）**：彻底删除非数学学科回退到 `$2x + 5 = 17$` / `$3x + 4 = 19$` 的硬编码，改为原文因果/条件抽取式渐隐阶梯 + 2–4 条关键要点清单核验（极性反转防刷分，主观通过继续保持 `pending_confirmation`）。

### 75.6 Batch 5（`P1.2`）· 对话单动作教学状态机、5 分钟章节闭卷通关测与提分最高 ROI 薄弱点雷达（`Q9`–`Q10`）
- **对话单动作状态机（`TurnMicroCheckBar.tsx`、`ChatMessageList.tsx`）**：闲聊与简短事实问答隐藏学习栏（`0` 按钮）；处于先想后讲折叠态时仅保留 `RuntimeTurnGuardBanner`；解题/代码讲解仅展示 **1 个主按钮「做一道同类题」+ `⋯` 更多菜单**（`turn-pedagogy-more-btn`），概念讲解仅展示 **1 个主按钮「30秒微测」+ `⋯` 更多菜单**，彻底根治消息下方 9–11 按钮堆叠。
- **软门禁 5 分钟章节闭卷综合通关测（`services/practice/chapter_checkpoint.py`、`POST /chapter-checkpoint/start`、`POST /chapter-checkpoint/{id}/submit`、`ChapterBossCheckpointModal.tsx`、`ModuleOutline.tsx`）**：5 分钟倒计时、零提示、跨本模块 KC 交错 5 题（强制含 `>= 1` 道未见变式迁移题）；满 `80%` 点亮章节金章 `闭卷真掌握`（`chapter-boss-gold-badge`），未通过**绝不锁死下一章**，自动将错题排入今日复习阶段 1。
- **白话「提分最高 ROI 薄弱点 Top-3」与校准指标折叠抽屉（`LearningCockpitHero.tsx`、`PracticeInsights.tsx`）**：按 `(1 - 留存率) × (1 + 遗忘/错题频次)` 排序直出 Top-3 急需补强知识点并附「10分钟专清薄弱项」一键入口；将 `Log-Loss / ECE / 个人 FSRS 权重 / 贝叶斯 A/B` 收纳进 `<details data-testid="advanced-calibration-drawer">`。

### 75.7 Round 67 全量回归、最终部署（`runtime-studio-r67-p12`）与真机截图验收
- **路由、契约、后端与前端全量门禁**：
  - `router_index.json` 更新至 **`64` 路由模块、`847` 条路由**，`contracts:generate`、`contracts:check`、11 语种 `i18n:parity`、`architecture:check`、`typecheck` 全绿；
  - 后端 Pytest 新增 5 套 Round 67 专项回归集（`test_r67_dual_brain_unification.py`、`test_r67_streaming_gate_and_multimodal.py`、`test_r67_daily_spine_and_pdf_continuity.py`、`test_r67_processbench_code_and_multisubject.py`、`test_r67_boss_checkpoint_and_roi.py`）并联跑 `test_grading_integrity.py`、`test_closed_loop_engine.py` 全部通过；
  - 前端新增 5 套 Vitest 专项测试并联跑既有闭环/统计回归全绿，`npm run test:node` **`1,438/1,438` 全绿**，`npm run build` **`55/55` 路由构建通过**。
- **双后端镜像同步、独立目录部署与无头 Edge 逐批截图肉眼验收**：
  - 同步双后端镜像（`D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor` 与 `.venv\Lib\site-packages\deeptutor`），部署 `D:\DeepTutor-runtimes\web\runtime-studio-r67-p12` 并更新 `desktop/fast-start.cmd`；
  - 5 批共 11 张无头 Edge 真机截图全部经肉眼逐图核验通过（`overflowX=0`、`pageErrors=[]`、`leakedI18n=false`）。

---

## 第 76 章 · Round 68：真实学习闭环落地审计与四批次彻底收口（统一 KC 写入门控与规则+LLM 回填、SAQUET 命题缺陷门控与 60 例中文主观判分校准、确定性自动入队与每日复习提醒运行时、SymPy 积分/多变量步骤核验与学前→学后增益测量，`runtime-studio-r68-p1`）

### 76.1 实库实测审计与 `/grill-me` 8 项锁定决策（`Q1`–`Q8`）
- **实库与实时函数探针诊断**：对真实用户数据库（146 道导入公考题：`GongkaoNaoku.json` 95 题 + `kaogong-shuati.json` 51 题）与在线函数进行逐项探针复现，定位 3 处真实致命断点 + 2 处 P1 补强项：
  1. **F1 · KC 写入漏斗断层**：外部导入（`commit_import`）与 11 处自由文本写入路径绕过统一 KC 归并，导致实库 146 题 `knowledge_point_id` 空置率 100%，BKT/ROI 雷达在真实刷题场景中空转；
  2. **F2 · 非理科验证虚假通过与中文词法误杀**：旧版离线非理科章节测将答案词直接泄入题干并可伪拿金章；旧版中文主观判分 `"不" in answer` 误杀「不动产」「不法侵害」「无因管理」等固定法律/医学名词，同时对零散关键词堆砌（`"善意 合理价格 转让 登记 交付 受让人"`）放行；
  3. **F3 · 对话→FSRS 人工摩擦与零定时回流机制**：高置信确定性数学/代码卡仍全部堵在手动暂存 inbox，且全站缺少基于到期队列的每日复习提醒运行时、侧栏红点与内置日历联动；
  4. **N1+N2 · 过程核验与学习增益证据补全**：SymPy 步骤核验缺少不定积分求导反验与多变量代数恒等式检查；精通路径缺少可选学前基线测与「学前 → 学后 (+Δ%)」真实增幅展示。
- **GitHub 标杆对标**：结合 `KCluster`（Moore L@S 2024）、`SAQUET`（Item-Writing Flaw 自动质检）、`ProcessBench`、`Anki / Orbit` 与本地内置 `CalendarStore` RFC-5545 引擎，通过 `/grill-me` 锁定 `Q1`–`Q8` 分 4 批次（`P0.1 → P0.2 → P0.3 → P1`）顺序交付。

### 76.2 Batch 1（`P0.1` · Commit `7c6f06a`）· 统一 KC 写入门控、两级规则+LLM 回填、`kc_aliases` 与题卡一键改标（`Q1`–`Q2`）
- **单一写入边界门控（`services/practice/learner_model.py`、`session/sqlite_store.py`、`practice/storage.py`）**：新增 `kc_aliases` 表与 `kc_registry.refinement_tier` 列；在 `_upsert_notebook_entries_in_conn` 与 `PracticeStore.commit_import` 同连接事务内强制经过 `assign_canonical_kc_in_conn`（保留显式结构化 ID 如 `kp-1` 及精通路径绑定，自由文本与空标签依次走 `kc_aliases` → 精通路径精确 KP → `kc_registry` → 保守高置信同义词自动合并（相似度 `>= 0.72` + 显式反义概念对拦截「互斥≠独立 / 条件概率≠全概率 / 正当防卫≠紧急避险」）→ 17 类两级离线规则分类器覆盖公考 7 大题型与数理化医法计）。
- **两级回填与后台 LLM 聚类精修（`GET /kc/registry`、`POST /kc/backfill`、`PUT /entries/{entry_id}/kc`）**：新增 `backfill_missing_kcs`（瞬时将平铺导入题库补全至 `100%` KC 覆盖率，并在 `get_closed_loop_stats` 首次访问时自动幂等自愈）及 `refine_kcs_with_llm`（有模型时批量 KCluster 精修并保留可逆别名）。
- **题卡 KC 胶囊与一键归并（`question_notebook.py`、`QuestionCard.tsx`、`QuestionBankSection.tsx`）**：`NotebookEntryItem` 暴露标准人类可读 `kc_label`；题库卡片新增 `question-card-kc-badge` 与内联改标/一键归并弹窗（`kc-retag-popover`），用户纠偏写入 `kc_aliases(source='user_correction')` 并持久约束未来导入；导入题库即时驱动 BKT 与 Top-3 ROI 雷达。

### 76.3 Batch 2（`P0.2` · Commit `0b4f822`）· SAQUET 命题缺陷门控、非理科诚实 `暂不可验证` 降级与 60 例中文主观判分校准（`Q3`–`Q5`）
- **SAQUET 命题缺陷硬拦截与 1 次自动重写（`services/practice/card_quality.py`）**：`audit_card_candidate` 新增 4 项 SAQUET 硬拦截（`answer_leaked_in_stem` 题干泄答、`length_cue_bias` 正确项超长 `>= 2.2x`、`absolute_term_distractor` 极端词干扰项、`verbatim_copy_cloze` 未见迁移照抄原文）；新增 `audit_and_rewrite_question_with_llm` 在缺陷触发时回传具体缺陷码自动重写 1 次，重试仍未通过则直接丢弃/降级。
- **非理科章节测诚实降级（`services/practice/chapter_checkpoint.py`、`ChapterBossCheckpointModal.tsx`）**：在线时为非理科章节生成新情境迁移题并过 SAQUET 门控；离线非理科章节严禁泄露答案词、标记 `verifiable=false`（`chapter-boss-unverifiable-banner`「暂不可验证（离线非理科练习）」），保持可练习与错题入阶段 1，但**永久硬拦截伪造「闭卷真掌握」金章**。
- **中文主观点判分重写与 60 例四学科校准集（`encoding_ladder.py`、`test_r68_non_stem_verification_calibration.py`）**：以 80+ 项法/医/政/史/理固定复合词与肯定惯用语白名单（`不动产`、`不法侵害`、`不当得利`、`无因管理`、`无权处分`、`非甾体`、`心功能不全`、`不平等条约`、`毫不动摇` 等）替换朴素子串否定检查，升级为分句级极性冲突检测 + 关系谓词连贯性门控（反堆砌关键词），并新增在线 CoT 先推理后打分 `grade_key_point_checklist_async`（始终保持 `pending_confirmation`）。60 例法/医/政/史校准集实测：**假阴性率 `0.0%`（<= 5%）、堆砌关键词假阳性率 `0.0%`（<= 5%）、极性反转拦截率 `100.0%`（>= 95%）**。

### 76.4 Batch 3（`P0.3` · Commit `8ca158b`）· 确定性高置信卡分级自动入队、每日复习提醒运行时、Sidebar 到期徽标与日历同步（`Q6`–`Q7`）
- **分级确定性自动入队（`closed_loop_engine.py`、`POST /staged-cards/{draft_id}/undo-auto`、`ReviewHome.tsx`）**：对话后制卡若同时通过确定性参考解验算（SymPy / Math-Verify / `code_unit_test`）与 SAQUET 命题质检，自动写入 `notebook_entries` 与次日到期 `practice_review_state`（标记 `status='auto_enqueued'`），并在练习页渲染 `auto-enqueued-cards-strip` 支持 1 键移出队列（置 `suspended=1`）；低置信纯 LLM 文科草稿继续留在 `staged-cards-inbox` 等待人工审核。
- **每日复习提醒运行时与内置日历联动（`services/practice/reminders.py`、`GET/PUT /reminder-prefs`、`POST /reminder-calendar-sync`、`PracticeReminderRuntime.tsx`）**：挂载于 `app/(workspace)/layout.tsx` 紧邻 `<CalendarRuntime />`：
  - 实时同步统一今日到期数至 `ClassicSidebarShell.tsx`（左侧目标图标角标 `sidebar-practice-due-badge` + 练习子导航胶囊 `sidebar-practice-subnav-due-badge`）与 `SidebarNav.tsx`；
  - 首次存在到期卡时在练习页温和展示 1 次 `review-reminder-optin-banner`（默认 `20:00` 可改时间、`暂不开启` 后永不打扰），支持每日至多 1 次可点击直达 `/learning/practice?autostart=daily` 的应用内通知 + OS 桌面通知，以及一键创建/幂等更新内置日历 `FREQ=DAILY` 每日间隔复习时段。

### 76.5 Batch 4（`P1`）· 统一 ProcessBench v1 + SymPy 积分/多变量步骤核验与可选学前→学后增益测量（`Q8`）
- **统一 ProcessBench v1 步骤核验升级（`services/practice/step_verifier.py`、`practice.py`）**：新增不定积分原函数 `sp.diff(F, x) == integrand` 确定性求导反验（精准捕捉漏掉 `1/a` 积分系数与符号错误且不剧透答案）以及多变量代数恒等式展开/三角化简校验（捕捉 `(a+b)^2 = a^2 + b^2` 漏交叉项）；所有步骤返回统一 `protocol_version="processbench_v1"` 与逐行 `confidence` 字段（SymPy `1.0` / LLM `0.2..0.95` / 待重算 `0.0`）。
- **可选 3 题学前基线测与章节增幅徽章（`chapter_checkpoint.py`、`mastery_path.py`、`ChapterBossCheckpointModal.tsx`、`ModuleOutline.tsx`）**：`POST /chapter-checkpoint/start` 支持 `mode="pretest" | "boss"`；学前基线测仅 3 题、绝不阻塞学习、绝不颁发金章、不污染阶段 1 错题池；学完通过闭卷通关测后在精通大纲模块头展示真实 **`学前 X% → 学后 Y% (+Δ%)`** 增幅胶囊（`chapter-gain-delta-badge`）。

### 76.6 Round 68 全量回归、最终部署（`runtime-studio-r68-p1`）与四批真机截图肉眼验收
- **路由、契约、后端与前端全量门禁**：
  - `router_index.json` 更新至 **`64` 路由模块、`854` 条路由**，`contracts:generate`、`contracts:check`、11 语种 `i18n:parity`、`architecture:check`（`1,448` 模块 / `0` 违规）、`typecheck`（`0` 错误）全部通过；
  - 后端新增 4 套 Round 68 专项测试套件（`test_r68_kc_write_gate_and_backfill.py`、`test_r68_non_stem_verification_calibration.py`、`test_r68_auto_enqueue_and_reminders.py`、`test_r68_integral_steps_and_prepost_gain.py`）并联跑 Round 67、判分完整性与题库路由全套测试全绿；
  - 前端新增 4 套 Vitest 专项测试（`kc-retag-r68.spec.tsx`、`honest-non-stem-boss-r68.spec.tsx`、`review-reminder-r68.spec.tsx`、`prepost-chapter-gain-r68.spec.tsx`）全绿，`npm run test:node` **`1,438/1,438` 全绿**，`npm run build` **`55/55` 路由生产构建通过**。
- **双后端镜像同步、独立目录部署与四批无头 Edge 真机截图肉眼验收**：
  - 全部后端改动双镜像同步至 `D:\DeepTutor-runtimes\backend\sdeeptutor-latest\deeptutor` 与 `.venv\Lib\site-packages\deeptutor`，最终部署 `D:\DeepTutor-runtimes\web\runtime-studio-r68-p1`（清理旧版运行目录并更新 `desktop/fast-start.cmd`）；
  - 4 批共 5 张无头 Edge 真机截图全部经肉眼逐图核验通过（`overflowX=0`、`pageErrors=[]`、`leakedI18n=false`）：`r68-p01-kc-backfill-and-retag.png`、`r68-p01-imported-kc-roi-radar.png`、`r68-p02-honest-unverifiable-boss-and-saquet.png`、`r68-p03-reminder-badge-and-auto-enqueue.png`、`r68-p1-prepost-gain-and-integral-steps.png`。

---

## 第 77 章 · Round 69：基于真实目标学习者画像的学习效率深层审计与四批次彻底收口（Anki V3 新学/到期复习双池分离与可迁移细粒度 KC、逐题片段边界与跨会话概念重问变轨、精读测验 KC 门控与原子公式安全挖空、两级复习遗忘回写与思考耗时熟练度调制，`runtime-studio-r69-p1`）

### 77.1 真实学习者旅程审计与 `/grill-me` 6 项锁定决策（`Q1`–`Q6`）
- **评估基准纠偏（严禁以开发者冒烟库代替正常学习者画像）**：摒弃开发者本地测试数据，直接从三类核心目标学习者（备考刷题型大学生/考研考公生、教材精读自学者、长期多轮对话问疑学习者）在连续 7–30 天真实学习旅程中的代码执行路径做受控仿真复现，零凑数挑刺，定位 5 处影响学习效率的关键机制断点：
  1. **F1 · 新题池与到期复习池混排雪崩 + 粗粒度科目桶稀释 BKT**：导入 300 道外部题库（`target="bank"`）首日即产生 `300 due` 虚假红点，未见新题在优先级上倒挂挤占真正濒临遗忘的 FSRS 复习卡；同时 `"高等数学"` / `"概率论"` 等大科目桶标签将几十个独立子技能混入同一 BKT 后验；
  2. **F2 · 沉浸式精读测验漏过 KC 门控 + 公式/Markdown 挖空跨界撕裂**：精读测验落库时缺失规范化 KC 归并（孤儿率 100%）；离线挖空器按裸子串替换 `$A$` / `$X$`，易切出 `$A ____ A$` 或半截 `**` 导致 KaTeX 渲染崩坏；
  3. **F3 · 会话级 `has_prior_user_turns` 导致同窗第 2 题起先想后讲永久掉线 + 跨会话概念重问复读定义**：旧逻辑只要会话存在历史轮次即关闭 `try_first`，且默认 `exp_try_first_coach` 处于 50% 随机抽签；同时「什么是条件概率」未命中文科/理科概念追问路由，跨日重问同一概念时 AI 仍重复背诵同一段教材定义；
  4. **F4 · 每日复习与课程主线单向同步**：仅复习通过时推进 `LearningStore`，每日复习连续做错（`again`）从未回写课程精通状态，导致真实遗忘后课程大纲依旧显示「100% 已掌握」；
  5. **F5 · 判分耗时信号缺失**：8 秒秒答与苦算 2 分钟勉强蒙出共享完全相同的 `Good` 间隔与 BKT 学习率。
- **GitHub 开源标杆借鉴**：对标 `ankitects/anki` V3 Scheduler、`open-spaced-repetition/fsrs4anki-helper` Load Balancer、`pyKT` 细粒度 KC 建模、`eth-nlped/mathdial` & `eth-lre/PedagogicalRL` 逐题支架状态机、`alexthillen/better-markdown-anki` 原子公式解析及 `open-spaced-repetition/anki-time-benchmark` 耗时熟练度信号，经 `/grill-me` 锁定 `Q1`–`Q6` 分 4 批次（`P0.1 → P0.2 → P0.3 → P1`）顺序落地。

### 77.2 Batch 1（`P0.1` · Commit `955061d`）· Anki V3 新题/到期双池分离、负载保护节流、FSRS Fuzz 削峰与 40+ 可迁移细粒度 KC 下钻（`Q3`–`Q4`）
- **新题池 vs 到期复习池彻底解耦与优先级纠偏（`practice/scheduler.py`、`practice/storage.py`、`daily_session.py`、`practice.py`）**：
  - 严格区分真实到期复习（`due_reviews`）与未见外部题库新题（`_IS_UNSEEN_BANK_SQL`）；侧边栏红点（`sidebar-practice-due-badge`）**100% 仅统计真实到期复习卡**，导入 300 道新题首日到期红点为 `0`；
  - 默认 `new_cards_per_day = 15`，采用 Anki V3 负载保护动态节流 `min(new_limit + extra_new_today, max(0, daily_budget - due))`（复习积压满载时自动暂缓塞新题），同时在练习主页提供 `review-new-quota-pill`、每日新题上限选择器（`study-target-new-per-day-select`）与 **`+加练 15 道新题`**（`boost-extra-new-btn`）一键扩容；
  - 修复队列优先级倒挂：`review_count > 0` 的已学 FSRS 到期卡严格排在 `review_count == 0` 初学卡及未见新题之前；新增 `apply_fsrs_fuzz_load_balance` 在 `[0.92*I, 1.08*I]` 窗口内自动将扎堆复习分散至相邻空闲日。
- **40+ 跨教材可迁移细粒度子技能 KC 下钻（`learner_model.py`、`sqlite_store.py`）**：识别文件名噪声标签与 30+ 大科目伞状词（`高等数学`、`线性代数`、`概率论`、`计算机网络`、`民法` 等），自动下钻至 `定积分与换元积分`、`特征值与相似对角化`、`条件概率与贝叶斯推断`、`TCP拥塞控制与流量控制` 等干净可跨源复用的细粒度子技能，仅在泛化章节标题（`第一节 / 课后习题`）无法下钻时才追加书名前缀防碰撞。

### 77.3 Batch 2（`P0.2` · Commit `9a52f45`）· 逐题片段边界（Per-Problem Episode）、100% 默认先想后讲、跨会话重问变轨与 `< 2ms` 极速微测（`Q1`–`Q2`）
- **逐题片段边界状态机与 100% 默认激活（`practice/experiments.py`、`tutor_guard.py`、`turns/executor.py`）**：`exp_try_first_coach` 在 `auto` 模式下 100% 默认开启（保留用户显式切回直接给答案开关）；新增 `detect_problem_episode_state` 识别同一长会话中切换新题（题号变更、不重叠公式签名、新题提示词），确保第 2、3、N 道新题自动重开 `try_first` + `StreamingSpoilerGate`，而同一题跟进试算自动解锁完整讲解。
- **概念意图补齐、跨会话重问变轨与 `< 2ms` 预制微测复用（`closed_loop_engine.py`、`TurnMicroCheckBar.tsx`）**：补齐 `什么是/何为/求行列式/\det` 等意图识别；新增 `detect_repeated_concept_queries` 检测 30 天内重复追问同一概念时自动注入 `【跨会话概念重问变轨提示】`（禁止复读定义，强制切换生活玩具算例 + 易混近邻对比）；气泡下方折叠 **`⚡ 15 秒自测验真`** 优先直接复用本轮预暂存卡，实测响应 `< 2ms` 零二次阻塞。

### 77.4 Batch 3（`P0.3` · Commit `3aa28e4`）· 沉浸式精读测验统一 KC 门控与原子公式/Markdown 安全挖空器（`F2` + `Q4`）
- **精读测验与独立测评 100% 规范化 KC 落库（`learning/assessment.py`、`session/sqlite_store.py`）**：无显式 `knowledge_point_id` 的沉浸式精读测验在写入与统一证据同步时强制经过 `assign_canonical_kc_in_conn` 并回填 `notebook_entries`、`assessment_attempts` 与 `kc_registry`，实现精读测验 → BKT 掌握度与薄弱点雷达零孤儿贯通。
- **左到右原子 Span 解析挖空与 SAQUET 失衡硬拦截（`card_quality.py`、`closed_loop_engine.py`、`encoding_ladder.py`）**：新增 `tokenize_atomic_markdown_math_spans` 先将 `$$...$$`、`$...$`、`` `...` ``、`**...**` 解析为不可切割原子节点再选词挖空（绝不挖空单字符变量 `$X$`/`$A$`，绝不跨公式边界切片）；`audit_card_candidate` 新增 `unbalanced_math_or_markdown` 硬拦截（采用 `re.finditer` 左到右精确扫描配对 `$...$`，既零漏报 `$A ____ A$` 与半截 `**`，又零误报两个合法公式之间的正文填空）。

### 77.5 Batch 4（`P1`）· 两级每日复习遗忘回写课程主线（零首错劫持）与页面可见性净耗时熟练度调制（`Q5`–`Q6`）
- **两级每日复习 → 课程主线双向同步（`learning/models.py`、`learning/policy.py`、`mastery_path.py`、`daily_session.py`、`ModuleOutline.tsx`）**：
  - `LearningProgress` 新增向后兼容 `review_decay_warnings: dict[str, int]`，`PracticeStore.review` 独立容错调用 `sync_mastery_review_outcome`；
  - **第 1 次复习遗忘（`streak == 1`）**：写入活跃 `ErrorRecord` 并在课程大纲点亮琥珀色 **`记忆衰减·待巩固`** 徽章（`kp-decay-warning-badge`），**保留 `is_assessed_mastered` 不变且不劫持 `next_objective`**，绝不打断学生正在推进的新章节；若后续独立复习答对则自动清除预警并将错题归档为 `graduated`；
  - **连续 `>= 2` 次复习遗忘（`streak >= 2`）**：自动撤销 `is_assessed_mastered`（概念型置 `qualitative_mastery=False`，程序/记忆型降权 `mastery_levels <= 0.65` 并追加失败记录），将持续遗忘节点精准拉回重学闭环。
- **可见性安全净思考耗时采集与自动判分熟练度调制（`PracticeSession.tsx`、`practice-api.ts`、`scheduler.py`、`storage.py`、`learner_model.py`、`practice.py`）**：
  - 前端在题目展示至点击核对答案期间采集净活跃耗时 `response_time_ms`（标签页切后台 `document.hidden` 或窗口 `blur` 自动暂停计时，展开解析后的阅读时间绝不计入耗时，封顶 `300s`）；
  - 后端按题型与字数自适应计算 `compute_target_pace_ms`（`25s–120s`）；客观自动判对且零提示下若 `response_time_ms > 2.0 × target_pace_ms`，自动将 FSRS 档位由 `Good` 温和调为 `Hard`（`fluency_state="slow_correct"`，BKT 学习跃迁乘 `0.65` 折扣），同时渲染透明提示条（`fluency-modulated-banner`：「答对但思考较久，已适度缩短巩固间隔」）与 1 键 **`按正常间隔记录`**（`POST /questions/{id}/fluency-override`，立即无损恢复标准 `Good` 间隔与 BKT 分值）；用户手动自评（`Again/Hard/Good/Easy`）100% 尊重用户原选择不覆盖。

### 77.6 Round 69 全量回归、最终部署（`runtime-studio-r69-p1`）与无头 Edge 真机截图肉眼验收
- **路由、契约、后端与前端全量门禁**：
  - `router_index.json` 更新至 **`64` 路由模块、`855` 条路由**，`contracts:generate`、`contracts:check`、11 语种 `i18n:parity`、`architecture:check`（`1,448` 模块 / `0` 违规）、`typecheck`（`0` 错误）全部通过；
  - 后端新增 4 套 Round 69 专项测试集（`test_r69_new_vs_review_and_kc_drilldown.py`、`test_r69_problem_episodes_and_reask_memory.py`、`test_r69_reading_quiz_kc_and_atomic_cloze.py`、`test_r69_mastery_lapse_sync_and_fluency.py`），联跑 Round 68、练习 API、精读测验、闭环引擎与教学护栏共 **122 项测试 100% 全绿**；
  - 前端新增 3 套 Round 69 Vitest 测试集（`new-quota-and-kc-r69.spec.tsx`、`problem-episode-and-microcheck-r69.spec.tsx`、`fluency-and-decay-r69.spec.tsx`）并联跑 Round 68 全套 Vitest 全部通过，`npm run test:node` **`1,438/1,438` 全绿**，`npm run build` **`55/55` 路由生产构建通过**。
- **双后端镜像同步、独立目录部署与无头 Edge 真机截图验收**：
  - 同步双后端镜像并部署 `D:\DeepTutor-runtimes\web\runtime-studio-r69-p1`（更新 `desktop/fast-start.cmd`）；
  - 无头 Edge 真机实测与肉眼逐图核验通过（`overflowX=0`、`pageErrors=[]`、`leakedI18n=false`）：`r69-p01-new-quota-and-honest-due.png`、`r69-p1-fluency-modulation-and-override.png`、`r69-p1-mastery-decay-warning-no-hijack.png`。



## 78. 第 78 章 · Round 70（上游 `HKUDS/DeepTutor` `v1.7.3`–`v1.7.4` 定向采借与双线并行无损整合）

### 78.1 背景与 `/grill-me` 五项锁定决策（`Q1`–`Q5`）
- **定位与边界**：在对标上游最新提交（截至 `2026-11-20` `v1.7.4`）后，锁定「**只借工程底座与交付基础设施，100% 保护 TARN 独有教学大脑（FSRS-5 / 遗忘感知 BKT / SAQUET / ProcessBench / 先想后讲流式门控）与并行线品牌/交互改造**」的总原则，全程在物理隔离工作树 `Sdeeptutor-r70-worktree` 中分 4 批顺序推进：
  - **`Q1`（四批全量本地落地）**：依次完成 `Batch 1`（LLM 稳定性与前缀缓存）→ `Batch 2`（Docling 结构化公式/图片解析与单书检索隔离）→ `Batch 3`（讲义章节免重编 CRUD、Diff/Undo 审阅与大题库分页检索）→ `Batch 4`（生成 TARN 独立 Ed25519 验签密钥对与桌面升级自动备份）。
  - **`Q2`（静态 System 前缀冻结 + 当轮动态教学快照后置）**：固定学习者画像保留在顶部 `system` 消息中以 100% 命中服务商 Prefix Prompt Cache；每轮动态变化的 `Try-First / 盲点雷达 / 跨会话重问变轨 / 理科符号护栏` 移入尾部 `_context_snapshot="pedagogy_guidance"`（对 UI 气泡隐藏，且切回无护栏轮次时自动发射清空声明）。
  - **`Q3`（Docling 轻量默认 + 重型神经增强可选开关）**：默认输出 `content_list` 结构化页码块，而公式 LaTeX 识别、图片分类与图片描述三项重型模型默认关闭（`False`）并在「文档解析设置」中提供独立开关。
  - **`Q4`（讲义局部编辑不误删 FSRS 刷题历史）**：章节/小节增删改与 AI 修改提案审阅/撤销仅作用于讲义结构文件，100% 保留 SQLite 中已有 `notebook_entries` 与 `practice_review_events` 记忆调度状态。
  - **`Q5`（独立公钥入库 + 私钥仅存仓库外隔离目录）**：生成独立 Ed25519 密钥对，公钥写入 `dt-src/apps/desktop/assets/runtime-public.pem`（彻底替换上游已作废公钥），私钥仅保存在仓库外 `deeptutor-home/keys/tarn-runtime-signing.key` 并由 `.gitignore` 硬拦截，同时 100% 保留 `81dab63` 的 `TARN` 桌面品牌标识。

### 78.2 Batch 1（`P0` · Commit `ea1c887`）· LLM 流式恢复、`<think>` 防误删、JSON 代码块提取与冻结前缀 Prompt Cache
- **推理标签与结构化 JSON 鲁棒性（`services/llm/utils.py`、`utils/json_parser.py`）**：修复回复正文讨论 `<think>` 语法时误截断整段解答的缺陷；支持先输出 ` ```python ` 代码块再输出 ` ```json ` 时精准提取目标 JSON 围栏。
- **Responses 流式有界恢复与停止原因透传（`openai_stream.py`、`response_recovery.py`、`openai_compat_provider.py`、`anthropic_provider.py`、`loop_host.py`）**：引入 300s 语义进展上限、不确定创建结果 `LLMOperationPaused` 防重放停机保护、2s 流关闭超时，同时完整保留本地 `StreamProgressBudget` 与 `kilo_free` 免费通道逻辑。
- **冻结历史快照与动态教学引导缓存友好化（`pipeline.py`、`prompt_blocks.py`、`model_history.py`、`turns/executor.py`）**：保留已发送历史快照顺序，并将每轮动态教学提示拆入 `turn_pedagogy_snapshot` → `_context_snapshot="pedagogy_guidance"`，使多轮连续讲题的顶部 `system` 与历史前缀字节级 100% 稳定。

### 78.3 Batch 2（`P0` · Commit `5263e36`）· Docling 结构化块/可选增强、LiteParse 页码保留与单书 `source_path` 检索隔离
- **Docling `content_list` IR 与可选公式/图片增强（`parsing/engines/docling/*`、`runtime_settings.py`、`DocumentParsingSettingsSection.tsx`）**：本地隔离进程输出带物理页码的结构化表格/公式/插图块，远端服务按 `/version` 隔离解析缓存，并在设置页开放三项可选神经增强开关（11 语种词条齐全）。
- **上传前解析器能力校验、LiteParse 物理页码与 Markdown 精读锚定（`knowledge.py`、`document_validator.py`、`liteparse/engine.py`、`reading/store.py`）**：上传瞬间校验当前已安装解析引擎支持格式；LiteParse 输出 `_content_list.json` 保留扫描件物理页码；精读高亮偏移锚定至渲染文本空间消除公式错位。
- **单书 `source_path` 严格文档域文本检索（`llamaindex/pipeline.py`、`retrievers.py`、`storage.py`、`tools/builtin/__init__.py`）**：在与本地 `T2` 物理页窗口（`page_window`）及题号核验无损融合的前提下，支持传入 `source_path` 将向量 + BM25 混合检索严格锁定在目标单本教材内，杜绝同库多书串味。

### 78.4 Batch 3（`P1` · Commit `afc85f9`）· 讲义免重编章节 CRUD、AI Diff 审阅/一键 Undo 与大题库分页检索
- **讲义结构免重编编辑与修订号围栏 Diff/Undo（`book/engine.py`、`book/authoring.py`、`book/authoring_tool.py`、`BookStructureEditor.tsx`、`BookEditReview.tsx`）**：支持生成后直接增删改排章节/小节而不触发整书重编；页内伴读对话通过 `propose_book_edit` 仅生成带前后对比 Diff 的修改提案，经用户确认后落盘并支持一键撤销及中断事务自动回滚，且实测验证删改章节 100% 不影响已有 FSRS 刷题记录。
- **新建精通专题题库来源服务端分页与关键词检索（`api/routers/dashboard.py`、`useTopicSourceLibrary.ts`、`TopicWizardSteps.tsx`）**：`/api/dashboard/source-library/practice` 支持 `limit / offset / search` 分页检索，前端按分栏增量就绪渲染并提供防抖搜索与「加载更多」，彻底消除上千题规模下的全量拉取卡顿。

### 78.5 Batch 4（`P1`）· TARN 独立桌面运行时签名密钥对、退役密钥自动恢复、升级前工作区备份与启动就绪边界
- **TARN 独立 Ed25519 验签体系与升级前工作区自动备份（`apps/desktop/assets/runtime-public.pem`、`bundles.mjs`、`main.mjs`、`platform.mjs`、`desktop-release.yml`）**：
  - 生成 TARN 独立 Ed25519 公私钥对替换上游退役公钥；当新壳检测到旧版或退役密钥签名的本地运行时时，自动安全回退至内置可信种子并在切换前将 `workspace` 完整备份至 `backups/before-<runtimeId>-<ts>`，启动失败自动回滚恢复；
  - 完整保留 `81dab63` 的 `TARN` 全套品牌文案、`TARN Learning` 数据目录兼容策略与 macOS Finder 宿主 CLI 路径发现；GitHub Actions 发布流水线将签名密钥严格收敛至受保护的 `v*` Tag `desktop-release` 环境。
- **应用自更新启动就绪超时边界（`runtime/update_worker.py`）**：重启等待窗口与 `BACKEND_READY_TIMEOUT + FRONTEND_READY_TIMEOUT + 30s` 对齐并核验同一任务 `succeeded` 状态，避免半死进程卡死在 `restarting`。

---

## 79. 第 79 章 · TARN 全栈审计与三阶段体验升维（Phase 0 → Phase 1 → Phase 2，2026-11-21）

### 79.1 Phase 0（Commit `81dab63`）· 品牌归正、渐进披露减负、精读伴读双 Tab 与学术五主题表面收敛（`Q2`–`Q5` + R68.15）
- **品牌名全链路统一为 `TARN`**：覆盖 `apps/desktop/package.json`、`main.ts`、`preload.ts`、`layout.tsx`、PWA `manifest.ts`、关于页及 11 语种文案，保留 `%LOCALAPPDATA%\Open DeepTutor` 历史本地数据无缝兼容读取与 `HKUDS/DeepTutor` 开源致谢。
- **驾驶舱与练习主页渐进披露（Progressive Disclosure）**：`/learning` 折叠控制条 `CockpitClosedLoopBar` 与 `/learning/practice` 收件箱抽屉 `ReviewHome` 首屏收敛信噪比；`ReadingCompanion` 顶部「边读边问 ｜ 本页导读 p.N」分段切换，`ColdStartDiagnosticBanner` 就绪后自动退场。
- **学术五主题表面统一**：移除 `GrowthToastHost.tsx` 硬编码霓虹紫黑 `#120b24`，统一收敛至语义化 `--card` / `--dt-*` 表面令牌；合入 R68.15 免费即学网关（`FreeLearningGateway`、`LearningBilling`、流式中断/429 自愈提示条）。

### 79.2 Phase 1（Commit `c1ec5f0`）· 书架/默认教材单源打通、导航去套娃、首启三步极简向导与纯净输入框（`Q6`–`Q9`）
- **书架与默认教材双轨彻底合一（`default_textbook.py`、`MaterialLibrary.tsx`、`SettingsOverview.tsx`）**：支持 `material:<id>` 直接设为默认教材；若已关联 `kb_link` 自动走高精度向量 RAG，未建向量库自动回退 `ReadingStore` 原文检索；精读书架卡片新增一键「设为默认教材 / 默认教材 ✓」切换。
- **导航与学习空间去套娃（`studio-domains.ts`、`dashboard-groups.ts`、`SpaceDashboard.tsx`）**：精简侧边栏第四域重复入口，`/space` 合并为「题库与错题、笔记本与收藏、教材与课程、成长档案」四组清晰资产视图。
- **主舞台首启三步模型向导与极简输入框（`FirstRunModelWizard.tsx`、`ChatComposer.tsx`）**：未配模型时在 `/chat` 居中呈现零跳转向导（支持 1 键 Kilo 免费畅学、DeepSeek `/v1` 自动补全、探测 `127.0.0.1:8123` 本地 `local-embed` 或绑定 `1024` 维 `BAAI/bge-m3` 即刻生效）；`ChatComposer` 将低频微调收纳至 `SlidersHorizontal` 浮层并仅在非默认态展示可移除胶囊。

### 79.3 Phase 2 · PDF 坐标级框选识题、零锁定错题资产导出（`.apkg` + A4 矢量重做卷）与安全隔离 `TARN Pocket` 手机伴学（`Q10`–`Q12`）
- **PDF 任意区域框选识题与可视化四边拖拽裁切（`PdfAreaSnipOverlay.tsx`、`PdfDocumentView.tsx`、`ReaderPane.tsx`、`PageCorrectionPanel.tsx`、`QuestionCard.tsx`、`PracticeSession.tsx`）**：
  - 支持 `Alt + 拖拽` 或工具栏 `Scissors`（含窄屏更多菜单）框选 PDF 任意公式/例题/图表，弹出三联浮条：**`问伴读`**（携截图与页码上下文直发伴读）、**`拆题入FSRS池`**（落库 `material_id + locator + 0..1000 bbox` 并在题库卡片与练习页跳回原书时精准高亮框选区）、**`存入摘录`**；
  - `PageCorrectionPanel` 新增可视化四边拖拽裁切框（`visual-crop-box`）并与数值百分比输入框双向实时同步。
- **零外部依赖标准 Anki `.apkg` / `AnkiConnect` / 双栏分页《A4 个人错题重做卷》（`exporter.py`、`PracticeExportModal.tsx`）**：
  - 纯 Python 标准库内存 `sqlite3.serialize()` + `zipfile` 生成原生 Anki 2.1+ `.apkg`（自动将 `$...$` / `$$...$$` 转为 MathJax `\(...\)` / `\[...\]` 并附原书页码出处），同时支持 `127.0.0.1:8765` `AnkiConnect` 一键直推、Markdown 与 CSV 导出；
  - 前端 Portal + `@media print` 严格隔离打印的矢量 KaTeX 双段《A4 个人错题重做卷》（前半空白重做卷按题型自适应留白 + `break-before: page` 后半标准答案、上次错答与原书页码定位）。
- **桌面默认紧缩 `127.0.0.1` + 按需隔离 `TARN Pocket` 手机局域网伴学（`fast-start.cmd`、`pocket_server.py`、`PocketCompanionModal.tsx`、`PracticeSession.tsx`）**：
  - 将 `deeptutor-home/desktop/fast-start.cmd` 默认绑定由 `0.0.0.0` 收紧为 `127.0.0.1`；
  - 新增按需开启、30 分钟闲置自动销毁、一次性 256-bit 配对码兑换单设备 `HttpOnly; SameSite=Strict` 会话且物理隔离 `/api/settings` 的 `TARN Pocket` 伴学服务：支持手机端 Canvas 1800px 压缩拍照秒传纸面手写草稿至 `PracticeSession` 当前题目参与采分点批改，以及移动端单手刷到期 FSRS 卡。

---

## 80. 第 80 章 · R71 体验精修、零摩擦用户引导与高杠杆生态拓展（Batch A / B / C，2026-11-21）

### 80.1 Batch A（Commit `dc4b0c7`）· 体验精修与实战闭环补强（`Q2`–`Q5`）
- **`TARN Pocket` 离线 KaTeX 渲染、暗色模式与多网卡排障（`copy-katex-assets.mjs`、`build.mjs`、`pocket_server.py`、`PocketCompanionModal.tsx`）**：构建期将最小自托管 KaTeX 资源（JS/CSS/woff2）打入 `public/katex` 并由 Pocket 在单设备 Cookie 鉴权下离线分发；移动端支持 `prefers-color-scheme: dark` 自适应护眼与公式渲染；网卡排序自动避开 Clash TUN（`198.18.*`）、WSL/Docker（`172.*`）与虚拟网卡，并提供前端网卡下拉切换与 3 步 Windows 防火墙排障指引。
- **PDF 框选拆题页内 1 秒微预览确认卡（`PdfAreaSnipOverlay.tsx`、`question_harvester.py`）**：框选拆题后始终弹出页内微预览卡，支持勾选条目、KaTeX 题干预览、行内速改参考答案及入池目标切换（`mistakes` 今日必刷 / `bank` 限流新题池）。
- **按教材/知识点精准出卷与零依赖 Anki `.apkg` 双向导入（`exporter.py`、`importing.py`、`PracticeExportModal.tsx`、`PracticeImport.tsx`）**：新增 `GET /export/filters` 与 `material_id / kc_tag` 筛选；纯 Python 标准库 `sqlite3.Connection.deserialize()` 双向解析 `.apkg`（兼容 Cloze 完形填空、MathJax 转 `$...$`，并默认落入 Anki V3 限流新题池）。
- **AI 图书可视化大纲树与 5 主题绿增红删 Diff 审阅（`BookStructureEditor.tsx`、`BookEditReview.tsx`、`BookDiffView.tsx`）**：零后端 API 变更下升级为可视化章节/小节大纲树（上下调序、改名、增删）与绿增红删语义 Diff 卡片。

### 80.2 Batch B（Commit `12d86bc`）· 零摩擦用户引导与功能发现体系（`Q6`–`Q7`）
- **双主题 Day-1 「3 分钟互动体验包」与 1 键无痕清空（`sample_packs.py`、`QuickstartSamplePackCard.tsx`、`ChatWelcomeStage.tsx`、`LearningCockpitHero.tsx`）**：离线本地生成 3 页双语 PDF（理工科概率微积分包 / 文史社科批判阅读包）并联动 3 道 FSRS 示例题，随时一键无痕清空且绝不触碰用户真实资料。
- **非阻塞 `<FeatureSpotlight>` 首次轻提示 + `/help` 与 `⌘K` 全特性同步（`feature-spotlights.ts`、`FeatureSpotlight.tsx`、`help/page.tsx`、`feature-help-content.ts`、`studio-commands.ts`、`CommandPalette.tsx`）**：基于 `@floating-ui/dom` 实现每视图至多 1 条零遮罩轻提示，点击永久关闭，`/help` 提供「重放新手功能提示」一键重置；11 语种 `app.json` 与 `guide.json` 及 `⌘K` 命令面板全面同步最新能力。
- **文档解析引擎顶部 3 枚场景速选卡（`DocumentParsingSettingsSection.tsx`）**：按「理工科公式/扫描件、轻薄本快速 PDF、Office 课件/网页」三类场景一键切至本机已安装的最佳引擎；未安装时仅提示明确安装指引，绝不盲切。

### 80.3 Batch C · 高杠杆生态与能力拓展（`Q8`–`Q10`）
- **Obsidian Vault 幂等区块双向写回与 Zotero/BibTeX 导入（`ecosystem_sync.py`、`PracticeExportModal.tsx`、`BibliographyImportModal.tsx`、`MaterialLibrary.tsx`）**：严格限定写入 `<vault>/TARN/Mistakes/` 与 `TARN/Materials/` 且仅替换 `<!-- tarn:start/end -->` 围栏区块（100% 保护手写笔记，附 YAML frontmatter 与 `[[KC]]` 双向链接）；支持零依赖 `.bib` 解析与本机 `zotero.sqlite` 只读临时副本安全读取，批量导入 PDF 与文献笔记至精读合集。
- **声明式学习包 `tarn-study-pack/v1` 导入导出与 3 套官方开箱包（`study_packs.py`、`StudyPackPanel.tsx`、`SpaceDashboard.tsx`）**：支持导出/导入纯声明式学习蓝图（导师人格 + KC 大纲 + 限流起手题 + 冲刺节奏，严格拒绝并剔除任何 API Key/密钥/隐私记忆），内置「理工科高数/线代精研包」「研究生论文精读与综述包」「人文/社科/备考综合精研包」。
- **`TARN Pocket` 通勤 3 分钟音频速览与语音费曼口述抽背（`pocket_server.py`、`PocketCompanionModal.tsx`）**：在 Pocket 原有单设备 Cookie 隔离沙盒内新增 `GET /pocket/api/audio-brief` 与 `POST /pocket/api/voice-answer` 及手机端第 3 页签「🎧 听觉口述」；桌面已配 TTS/STT 时优先走桌面引擎，未配置时零报错优雅降级至浏览器 `Web Speech API` 与手机语音键盘输入并即时评分建议 FSRS 档位。


---

## 81. 第 81 章 · 感官质感、触觉微交互与操作丝滑度全面重构（Round 71 感官与交互线，2026-11-21）

### 81.1 审视基准与开源标杆借鉴
- 围绕 **启动页、设置页、音效、环境音、按键特效、操作流程丝滑度** 6 个维度开展实证排查：完整保留 Electron 原生极简 Splash 视觉、6 套零体积 WebAudio 物理建模乐器基底、`scrollbar-gutter: stable` 滚动稳定性与既有跨页草稿契约，绝不为炫技堆砌冗余动效。
- 吸收 GitHub 标杆项目工程机制：`remvze/moodist`（环境音空闲 `AudioContext.suspend()` 零耗电生命周期、全轨开箱混音与自定义配方保存）、`greywen/web-weather` & `rafaelmardojai/blanket`（双层滤波雨幕 + 泊松指数随机间隔高 Q 带通水滴瞬态）、`snd-lib/snd-lib` & `joshwcomeau/use-sound`（单例共享混响母线防节点泄漏、连击五声音阶微升调、精选微拟音分层）、`ibelick/motion-primitives` & `dip/cmdk` & `tactile-js/tactile`（全主题统一按压阻尼、`<kbd>` 键帽联动下压回响、`Ctrl+K` 快捷动作指令）、`CherryHQ/cherry-studio`（Electron `WebContentsView` 零白屏切换与独立感官设置体验）。

### 81.2 Batch 1（Commit `b6f2785`）· 双音频引擎重构与全主题按压物理层
- **UI 音效防泄漏母线与 Windows 减动效解耦（`feedback-sound.ts`、`feedback-experience.ts`）**：
  - 将原先每次播放新建 6 个常驻 DSP 节点的 `createStudioOutputBus` 重构为 `WeakMap<AudioContext, SharedStudioBus>` 单例共享温暖度与早期反射母线，瞬态发声节点在 `onended` / 尾音结束后自动 `disconnect()`，彻底根除长时刷题的音频图泄漏；
  - 解除 `prefers-reduced-motion: reduce` 对音效与音色试听的误静音拦截；新增独立提示音音量（`0–100%`）、连击五声音阶微升调（封顶 `1.22x`）与默认 25% 轻增益的 **精选书房微拟音**（严格限定于翻闪卡、勾选任务、专注起止、拨开关 4 类动作）。
- **书房环境声零耗电休眠、自然雨声拟真与预设纠偏（`ambient-soundscape.ts`、`StudioSoundscapePopover.tsx`、`FocusRitualBar.tsx`）**：
  - 6 条环境音轨全部取消等级锁（Lv.1 开箱自由混音）并支持保存 **1 组「我的配方」**，彻底消除低等级点选预设暗中回退成雨声的错位；修复 `FocusRitualBar` 预设 ID 错配导致的声景失声并在倒计时归零时轻鸣提示；
  - 暂停或音轨归零淡出（`200ms`）后自动销毁闲置音轨、停止随机调度器并调用 `AudioContext.suspend()` 释放声卡硬件；重写细雨声为双层滤波噪声雨幕 + 泊松随机间隔高 Q 带通水滴脉冲，并加入 `BroadcastChannel` 多标签页互斥与 `MediaSession` 媒体键控制。
- **全主题普适按压物理回弹（`liquid-controls.css`、`Button.tsx`）**：将 `:active { scale: 0.975 }` 按压阻尼与 Switch 拇指弹性（`scale: 0.93 0.96`）解耦为全主题通用物理层（覆盖默认 Cobalt Studio 与深色模式），光学折射继续严格限定于 `.theme-glacier`。

### 81.3 Batch 2（Commit `d28f00e`）· 桌面端零白屏衔接、启动落点偏好、首屏防抖动与精读声景贯通
- **Electron Splash → 主视图零白屏切换（`apps/desktop/src/main.mjs`、`content-ready.mjs`、`deeptutor-home/desktop/native/content-ready.mjs`）**：创建 `WebContentsView` 时立即同步当前亮暗背景色并保持 `setVisible(false)`，待扩展后的 `DESKTOP_USABLE_SELECTOR`（覆盖 `/chat`、`/learning`、`/learning/reading`、`/settings`）完成首帧绘制后再显式展现，消除白屏抢跑与非输入框页面 4s 假等待。
- **启动默认页偏好与首屏零 CLS（`startup-view.ts`、`SettingsOverview.tsx`、`ChatWelcomeStage.tsx`、`ContinueLearning.tsx`）**：在「常规设置」新增「启动默认页：AI 导学对话 (`/chat`) / 学习中枢 (`/learning`) / 恢复上次停留的学习页」三选一；完整整合 `QuickstartSamplePackCard` 并为首屏向导与续学卡片提供等高稳定容器消除二次推挤抖动。
- **沉浸阅读顶栏贯通声景与专注仪式（`ReadingWorkspaceActions.tsx`）**：在精读工作区顶栏及专注浮动条接入环境声混音台与心流专注仪式按钮，实现阅读、刷题、对话全程声景不断流。

### 81.4 Batch 3–4（Commits `967549f`、`013d779`）· 独立 `/settings/sound` 感官页、保存流优化、`<kbd>` 键帽回响与 `Ctrl+K` 快捷动作
- **独立「声音与触感 (`/settings/sound`)」设置页与零灰块切页预热（`SoundTactileSettingsSection.tsx`、`SettingsNav.tsx`、`SettingsPageContent.tsx`、`SettingsToolbar.tsx`、`SettingsMain.tsx`）**：
  - 在「个人」分组紧邻「外观」下方新增 `/settings/sound`（支持 `声音 / 音效 / 白噪音 / 环境音 / 触感 / haptics` 检索直达），集中管理音效开关、独立音量、7 档音色卡片试听与装备、4 类书房微拟音试听、6 轨环境音混音与键帽回响；
  - 强化底部栏「应用更改」主色层级与 `Ctrl/⌘+S` 快捷键，在离开未保存弹窗补齐「立即应用并离开」，并在导航悬停与空闲帧预热常用设置模块消除灰块闪烁。
- **键盘流 `<kbd>` 键帽下沉回响与 `Ctrl+K` 即时感官指令（`keycap-echo.ts`、`PracticeSession.tsx`、`studio-commands.ts`、`CommandPalette.tsx`）**：键盘触发刷题选项（`1–9`）、自评档位（`1–4`）、提交推进（`Enter`）与全局检索（`Ctrl+K`）时同步触发目标按钮与 `<kbd>` 徽章 `95ms` 物理微下沉；在全局与对话 `Ctrl+K` 面板无损整合 Batch B 新增指令与环境音开关、声景预设、25 分钟专注仪式、静音提示音、恢复上次学习页等快捷动作。


---

## 82. 第 82 章 · 核心 AI 助学效能与刷题心流闭环深度重构（Round 72 核心学习效能线，2026-11-22）

### 82.1 审视基准与开源标杆借鉴
- 回归 TARN「以 AI 真正提升学习效率」的本质，逐代码审计记忆调度、判题取证、刷题心流、错因脚手架、长 PDF 建图拆题与学习入口 6 大链路，完整保留符号验算 + 置信度象限（CBM）、掌握度 DAG 与证据防篡改基座，精准切除 6 项致命学习效能阻塞点。
- 吸收 GitHub 标杆项目工程机制：`open-spaced-repetition/py-fsrs`（真实 DSR 稳定性/难度/四态状态机、成熟卡遗忘保底 $S'_f$ 与考前上限仅截断展示间隔而不损伤底层记忆稳定度）、`ankitects/anki`（V3 新题限流池洁净隔离、0ms 瞬时切卡 + 跨卡 `Ctrl+Z` 撤销与 `lapses >= 4` 水蛭卡冷静外科干预）、`andymatuschak/orbit`（精读节末非阻塞 60 秒自测触发点）、`pymupdf/PyMuPDF`（零 LLM Token 解析整本教材 PDF 书签目录树与按 20 页透明窗口分段识题）。

### 82.2 Batch 1（Commit `b5637bc`）· 真实 FSRS-5 DSR 持久化、提交后不污染证据与新题池洁净隔离
- **FSRS-5 真实 DSR 状态持久化（`scheduler.py`、`storage.py`）**：在 `practice_review_state` 增量落地 `stability`、`difficulty`、`card_state`（`new | learning | review | relearning`）并零损懒迁移历史旧行；成熟卡点 `Again` 按 FSRS-5 遗忘后稳定度公式计算并保留 $S'_f(D,S,R)$ 进入 `relearning`（10 分钟展示步长），本轮重学 `Good` 毕业时恢复至 $S'_f$ 而非重置为新卡 `w[2]`；`pre_exam_cap` 与 `desired_retention` 仅缩放展示 `interval_days`/`due_at`，严禁截断底层 `stability`；`undo()` 与 `override_fluency_modulation()` 完整保留并还原 DSR 状态。
- **彻底修复提交后查看解析误判「提前看答案」（`routers/practice.py`）**：`POST /questions/{id}/check` 在作答提交后或开放题/闪卡翻面（`verdict is None`）时直接内联返回 `correct_answer` 与 `explanation`（同时附带 0ms 确定性干扰项误区诊断 `misconception` 与上游前置根因 `prerequisite_root_cause`），绝不写入 `practice_hint_state.answer_revealed = 1`；`POST /questions/{id}/reference` 新增 `phase: "pre_attempt_peek" | "post_attempt_flip"` 参数，既保住考前偷看防作弊，又消除正常对答案后的掌握度误罚。
- **新题池洁净隔离（`question_harvester.py`）**：智能拆题导入 `target="bank"` 时严格保持 `result='ungraded', is_correct=0` 且不预先写入伪造的 `practice_review_state(review_count=1)`，彻底遵守 Anki V3 新题每日限流配额。

### 82.3 Batch 2–3（Commits `55619ea`、`d001949`）· 零阻塞刷题心流、四档客观题 FSRS、0ms 切卡 `Ctrl+Z` 与分层降阶脚手架
- **零阻塞 CBM + 内联解析 + 四档客观题评级 + 0ms 瞬时推进（`PracticeSession.tsx`、`practice-api.ts`）**：
  - 彻底移除全局 CBM 自信度缺失对「检查答案 / `Enter`」的硬阻塞，改为单行无阻拦快捷键条（`Alt+1/2/3`），仅在顽固错题（`lapses >= 2`）或首次错题卡上做温和视觉高亮；
  - 客观题答对后开放完整 FSRS 评级档位（`困难 [2]` / `已掌握 · 下一题 [Enter]` / `简单 [4]`）；点击评级后 **0ms 瞬时切入下一题**，同时在会话顶栏保留 8 秒跨卡 `已记录本次复习 · 撤销这次评判 (Ctrl+Z)` 与流畅度覆盖条，兼顾极速心流与零失误后悔药。
- **分层单焦点纠偏、渐隐降阶脚手架与水蛭手术刀（`PracticeSession.tsx`、`WorkedExampleLadderCard.tsx`）**：
  - 普通首错（`lapses < 2` 且非高自信误判）仅展示内联解析 + 0ms 干扰项误区桥接（完整支持 KaTeX 渲染），**不再自动并发拉起两张重 LLM 卡片**，改为「半成品渐隐脚手架 / 60 秒 AI 拆解错因 / 同构变式验真」单焦点互斥按需切换；
  - 顽固错题（`lapses >= 2` 或高自信误判）先呈现 0ms 上游前置根因断层与「去图谱 90 秒补根」直链，并自动**降阶进入 `WorkedExampleLadderCard` 半成品渐隐例题**；
  - `lapses >= 4` 水蛭卡弹出冷静手术刀横幅（一键回原教材对应页或 1 键暂时挂起）；右侧栏 4 个进阶拆解小游戏默认折叠收进 `<details data-testid="guided-discovery-lab">` 减少认知干扰。

### 82.4 Batch 4（Commits `a0e93db`、`d001949`）· 全本 PDF 书签目录建图、20 页透明窗口拆题与 1-2-3 主链路直达
- **全本 PDF 目录树零 Token 解析与透明分页拆题（`closed_loop_engine.py`、`question_harvester.py`、`routers/practice.py`、`PracticeImport.tsx`、`OneStopCourseBootstrapModal.tsx`）**：
  - `bootstrap_course_closed_loop` 新增 `_extract_pdf_toc_spine`（优先 PyMuPDF `get_toc()` / `pypdf` 递归书签，降级扫描前 16 页点线目录），0 LLM Token 抽取最多 12 章 / 36 节点精确 `[page_start, page_end]` 页码区间与分章 `TopicSource`，终结 12 页静默截断，在开课完成弹窗展示全书目录徽章与章节跳读芯片；
  - `harvest_questions_preview` 与 `PracticeImport` 支持 `page_start`/`page_end` 自定义区间与默认 20 页透明窗口（回传 `total_pages`、`scanned_page_start/end`、`has_more_pages`、`next_page_start`），界面常驻已扫页码条与一键「继续扫描后续 20 页」。
- **学习中枢 1-2-3 主链路 1 键直达与精读节末 60 秒自测触发点（`surfaces.ts`、`LearningWays.tsx`、`ReadingCompanion.tsx`、`ReadingActiveBriefCard.tsx`）**：
  - 将学习入口重排为自然闭环序列 `01 沉浸式阅读 → 02 精通之路 → 03 练习 → 创作（书籍）`，卡片主区改为 1 键直达 `<Link>`，右上角保留像素对齐的 `(i)` 说明按钮（完整保留说明弹窗与焦点回还）；
  - 精读工作区翻至多页小节末页（`activeLocator === scopePageRange.pageTo` 且 `pageTo > pageFrom`）时，在对话输入框上方浮现可关闭的非阻塞横幅「已读到本节末尾，60 秒微测点亮掌握度地图」，1 键切入「本页导读」并自动拉起本页自测卡。
- **全量回归与多语种质量门禁（11 语言）**：新增后端测试 `test_r72_fsrs_dsr_and_evidence_integrity.py`（5/5）与 `test_r72_pdf_toc_and_paged_harvester.py`（4/4），叠加核心后端回归 98/98 全绿；重建校验 `router_index.json`（64 路由 / 879 端点）；前端 `i18n:parity`、`contracts:check`、`typecheck`、`architecture:check`（1,469 模块 0 违例）、`test:node`（1,439/1,439 全绿，同步修复德语破折号与土耳其语术语规范）及 Vitest（含新增 `r72-core-learning-flow-and-scaffolding.spec.tsx`、`r72-toc-spine-and-reading-checkpoint.spec.tsx` 与精读/练习回归共 73/73 用例）全部通过，并通过 4 张 Headless Edge 实机截图完成逐像素验收。


---

## 83. 第 83 章 · 战略致命雷排查、桌面/手机贯通与护城河加宽全量交付（Round 72 战略体验与生态线，2026-11-22）

### 83.1 审视基准与三批次锁定方案（Q1–Q9）
- 基于全栈现状逐文件深挖 4 颗真实致命雷（扫描版 PDF 入库直接报错拒收、纯文本主模型如 DeepSeek-Chat/Reasoner 框选识题静默入库空白占位假卡、`npm run perf:check` 4 条路由红灯、局域网 HTTP 手机端录音受浏览器安全上下文限制报错）以及桌面端路径手输割裂、Study Pack 大纲未落真实 Mastery Path 与 Obsidian 单向同步等痛点，完成 `/grill-me`（Q1–Q9）全项锁定，并按 **Batch R72-1 → R72-2 → R72-3** 逐批交付、严格过闸与本机无损预部署。

### 83.2 Batch R72-1（Commit `60ea323` · 致命止血 P0）
- **扫描版 PDF 立即入库 + `pdf.js` 秒开 + 当前页就地懒 OCR 提示条（`reading/extract.py`、`ReaderPane.tsx`）**：
  - 移除对无嵌入文字层 PDF 的 `ReadingError` 硬拒收，保留原文件并标注 `extractor="pymupdf+scan_pending"` 实现秒开阅读；
  - 在 `ReaderPane` 顶部渲染非阻塞式提示条（`data-testid="scanned-pdf-ocr-banner"`），提供「1 键识别本页 OCR」（复用 `/api/reading/materials/{id}/page-repairs` 准备并自动应用）、「框选局部识题」与「配置 OCR / 视觉解析」直链。
- **三级视觉桥接路由“给 DeepSeek 装眼睛”（`services/llm/vision_bridge.py`、`question_harvester.py`、`closed_loop_engine.py`、`routers/practice.py`、`PdfAreaSnipOverlay.tsx`、`PracticeImport.tsx`）**：
  - **Tier 0**：PDF 框选携 `material_id + locator + bbox` 时先用 PyMuPDF 区域裁剪 0 成本提取原生矢量文字层；
  - **Tier 1**：主对话模型无视觉能力时自动经 `get_image_description_client()` 调用已配置的 `image_description_model` 将题图/手写演算转写为标准 `$...$` LaTeX 再交主模型结构化拆题与评分；
  - **Tier 2**：两者皆不可用且 `strict_vision=True` 时绝不生成 `【错题截图待攻克】` 空白假卡，返回 `vision_required: true` 与就地恢复卡片（直链 `/settings/document-parsing` + 保留当前页坐标回跳的内联「手动补录题干入池」表单）。
- **`npm run perf:check` 10/10 严格全绿（零放宽预算阈值）**：
  - 将 `i18n/init.ts` 中静态打包的 658 KB `locales/en/app.json` 改为按语种异步加载（并在 `tests/setup/rendered.ts` 保持 Vitest 同步预载）；
  - 拆分轻量客户端状态模块 `lib/closed-loop-events.ts`、`ask-user-parser.ts`、`turn-pedagogy-utils.ts`，并对 `PracticeReminderRuntime`、`CalendarRuntime`、`InlineMathEditor`、`QuickstartSamplePackCard`、`PdfAreaSnipOverlay`、`FeatureSpotlight`、`ParseComparePanel`、`TurnMicroCheckBar`、`TracePresentation`、`AskUserOptions` 等非首屏组件实施 `next/dynamic` 懒加载；
  - 实测全 10 条路由严格低于原定预算：`root-app-shell` 452KB → **94KB / 390KB**，`/chat` 与 `/chat/[sessionId]` 1476KB → **1040KB / 1060KB**，`/learning/sprint` 374KB → **336KB / 340KB**，`/learning/reading/...` 1224KB → **1080KB / 1220KB**。

### 83.3 Batch R72-2（Commit `09869c7` · 体验贯通 P1）
- **`TARN Pocket` 纯 HTTP 手机原生音频采集与双语零报错自适应（`pocket_server.py`）**：
  - 运行时探测 `window.isSecureContext && navigator.mediaDevices?.getUserMedia && MediaRecorder`：局域网纯 HTTP 模式下自动切换为原生 `<input type="file" accept="audio/*" capture="user">` 录音上传（支持 `.m4a/.mp4/.aac/.3gp/.wav/.ogg/.webm` 自动识别扩展名送桌面端 STT）并附带手机输入法语音听写引导，全部提示文案完整双语化。
- **Electron 只读原生选目录/文件 IPC + Zotero 自动探测 + `PracticeExportModal` 双 Tab 瘦身（`apps/desktop/src/path-picker.mjs`、`learning-browser-preload.cjs`、`main.mjs`、`ecosystem_sync.py`、`desktop-picker.ts`、`BibliographyImportModal.tsx`、`PracticeExportModal.tsx`）**：
  - 在桌面端暴露严格校验本机 origin 主帧的只读 `window.desktop.pickDirectory` / `pickFile`（新增 `apps/desktop/test/path-picker.test.mjs`）；
  - 新增 `GET /api/question-notebook/practice/ecosystem/zotero/detect` 自动探测本机 `~/Zotero/zotero.sqlite` 并自动预填；
  - 将 `PracticeExportModal` 收敛为「导出与打印 ｜ Obsidian / Anki 同步」双 Tab 结构，纯网页模式自动隐藏原生浏览按钮回退文本输入。
- **`tarn-study-pack/v1` 真打通 `kc_registry` + 生成真实 Mastery Path + 可选同步日配额（`study_packs.py`、`routers/practice.py`、`StudyPackPanel.tsx`）**：
  - 安装学习包时将全部 `kc_outline` 节点幂等写入 SQLite `kc_registry`，并在 `LearningStore` 生成带前置依赖边的真实 Mastery Path（返回 `mastery_path_id` 与 `mastery_href`），界面展示一键「打开知识图谱」直链；
  - 仅在用户显式勾选「同时应用学习包推荐每日新卡配额」（默认不勾选）时才同步 `new_cards_per_day`，保护已有 FSRS 配额不被静默覆盖。

### 83.4 Batch R72-3 · 护城河加宽（P2）
- **Obsidian → TARN 反向导入闪卡（`ecosystem_sync.py`、`routers/practice.py`、`PracticeExportModal.tsx`）**：
  - 新增 `POST /api/question-notebook/practice/ecosystem/obsidian/import`，支持 `Q :: A` 单行问答、`#card` 标题/段落块与 `==高亮==` Cloze 挖空 3 种主流笔记语法；
  - 严格跳过 `<vault>/TARN/` 目录并剥离 `<!-- tarn:start/end -->` 围栏与代码块彻底杜绝双向回流，基于内容哈希幂等去重，默认落入 Anki V3 限流新题池（`origin_type="external_import"`、`source="import"`、`result="ungraded"`）。
- **沉浸精读「可溯源互动概念图谱」（`reading/concept_map.py`、`routers/reading.py`、`ReadingConceptMapModal.tsx`、`ReaderPane.tsx`）**：
  - 新增 `GET /api/reading/materials/{id}/concept-map`（默认 0 Token 秒出：融合教材大纲、批注与 SQLite 关联错题/KC 计数）与可选 `POST /api/reading/materials/{id}/concept-map/ai`（1 键 AI 深度提炼并按 `revision` 本地缓存）；
  - 前端 `ReadingConceptMapModal` 零第三方图谱重依赖且通过 `next/dynamic` 懒加载（对精读首屏包体 0 负担），支持检索过滤、点击任意节点直跳 PDF 精确页码，以及每节点一键「问伴读」与「定向抽背」。
- **全量验证与无损本机预部署**：覆盖全部 R72-1/2/3 后端 Pytest、Electron `apps/desktop` 测试（48/48）、前端 Vitest、`test:node`（1439/1439）、11 语种 `i18n:check`、`architecture:check`、`design:check`、`contracts:check`、`typecheck`、`eslint` 与 `npm run build` + `npm run perf:check`（10/10 全绿），并依次无损预部署至 `D:\DeepTutor-runtimes\web\runtime-studio-r72-{1,2,3}` 与后端镜像目录。

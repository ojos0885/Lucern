# DeepTutor UI 改造 · 交接包（2026-11-15）

## 这是什么

一轮 UI 改造会话的交接材料：做了什么、改在哪些文件、验过什么、没验什么、下一步怎么验。
交给你（Codex）继续，重点是**第 4 节的三项未验收改动**和**第 5 节的环境陷阱**。

## 1. 目录

| 文件 | 内容 |
|---|---|
| `01-开发清单.md` | 任务清单与状态（P0–P3），带每项落点与参数 |
| `02-变更记录.md` | 逐轮改动记录（到第二十六轮），含决策理由与回滚方式 |
| `03-代码改动.md` | **本次会话**改过哪些文件、为什么、怎么验 |
| `04-未验证与验收方法.md` | 三项未验收的细节 + 环境陷阱 + 截图工具用法 |
| `05-工具链/` | 截图与逐帧工具（Edge headless / CDP） |
| `06-证据/` | 已验收项的截图与逐帧拼图 |

## 2. 一句话状态

开屏（splash）与关闭面板已经改完并**用真实渲染验过**；Web 应用内的三项（阅读进度线、章节已读勾选、主题圆形揭示）**代码完成、构建干净、但界面未验**——因为当前安装是打包版，`deeptutor start` 不会从 `dt-src` 构建（见第 5 节）。

## 3. 已验证（有图）

| 项 | 验证方式 | 证据 |
|---|---|---|
| 开屏 · 深/浅主题 | Edge 定格截图 | `06-证据/splash-dark.png`、`splash-light2.png` |
| 开屏节奏 | CDP 逐帧 | `06-证据/live-dark-sheet3.png` |
| 关闭面板 · 深/浅 | 定格截图 | `06-证据/close-dark.png`、`close-light.png` |
| 三级提示展开 | CDP 逐帧 | `06-证据/hint-sheet2.png` |
| 按钮涟漪 | CDP 逐帧 | `06-证据/ripple-sheet4.png` |
| 真实应用页面 | CDP 截图 | `06-证据/reveal-6000.png`（聊天首页）等 |
| 设计令牌 | `npm run design:check` | 5 主题 45 组对比度通过 |
| 类型 | `npm run typecheck` | 改动文件 0 错；全仓 102 个既有错误（缺 `@blocknote/core` 等依赖） |

## 4. 未验证（需要新构建）

1. **阅读进度线**（`ReadingProgressLine.tsx`）：2px 固定线，跟随 `.dt-reader-scroll` 的滚动比例；
2. **章节已读勾选**（`chapter-read.ts` + `SourceNavigator.tsx`）：每章一个 20px 圆点，localStorage 按 `material_id` 分桶；
3. **主题圆形揭示**（`theme.ts` + `globals.css`）：`startViewTransition` + `clip-path: circle()`，460ms。

验收方法见 `04-未验证与验收方法.md`。

## 5. 环境陷阱（最重要）

**这套安装是打包版，不是源码版。**

```
启动器 ──复制──> deeptutor-home/.venv/Lib/site-packages/deeptutor_web   （打包模板）
                         │
运行时  <──复制──  deeptutor-home/data/user/runtime/web
```

`deeptutor start` 只在「源码安装」时执行 `npm run build`；打包安装只把 site-packages 里的模板拷进运行缓存。因此改 `dt-src/web` 的源码后重启应用**看不到变化**——实测部署产物里搜不到 `deeptutor-read-chapters`、`layout paint` 这两个只属于新代码的标记。

要验证必须走发布链路：在 `dt-src/web` 构建后写入 `.venv/Lib/site-packages/deeptutor_web`，再重启。参考 `DeepTutor-审查包/tools/dt-web-deploy.py`（`build` / `deploy --restart` / `revert`）。

## 6. 建议的接手顺序

1. 先读 `03-代码改动.md`，把 8 个 web 文件与 5 个 desktop 文件的改动过一遍（都不大）；
2. 按 `04` 的方法把 web 改动构建进打包模板，跑三项未验收的界面检查；
3. 任何一项不通过，回到 `02-变更记录.md` 对应轮次看当时的取舍，不要直接推翻（例如引用高亮的「划上」动画是**有意否决**的，理由写在 `globals.css:1120`）。

## 7. 不要做的事

- 不要用 `git status` 判断本轮改动：仓库在会话开始前就已大量脏改动（80 个 locale 文件、多个 lib 文件）；
- 不要把 `dt-src` 的改动直接当成品：它们的验收标准是真实窗口，不是构建通过；
- 不要为了截图去改应用的登录配置而忘记恢复（`auth.json` 的备份与恢复步骤在 `04` 里）。

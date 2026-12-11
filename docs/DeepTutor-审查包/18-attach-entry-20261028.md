# 空状态「挂载教材」入口（2026-10-28）

需求（用户）：新对话空状态下，「资源 → 知识库」太隐蔽；要在输入框附近给一个常驻入口，一眼能看到、一次点击就能挑教材；选中后用既有 chip 表达；不得改变 L0/L1/L2 的任何判定。

## 1. 做了什么

| 位置 | 改动 |
|---|---|
| `dt-src/web/components/chat/home/ChatComposer.tsx` | 新增 `attachTextbookOpen` 状态（`~:495`）；在 `{inputHeader}` 与 `<SelectedResources>` 之间插入空状态入口行（`~:1179-1210`），仅 `!hasMessages` 渲染；`requestedKey` 改为 `attachTextbookOpen ? "knowledge" : personaSelectorOpen ? "persona" : undefined`（`:1398`），`onOpenChange`/`onBack` 复位该状态 |
| `dt-src/web/locales/{zh,en}/app.json` | 7 个键：教材 / 教材：未选择 / 教材：已选 / 选择教材 / 更换教材 / 挂一本教材后，回答会带页码引用，可点回原文 / 去教材库 |

入口行结构（`aria-label="教材"`）：

```
📖 教材：未选择   [选择教材]   挂一本教材后，回答会带页码引用，可点回原文   去教材库
   ↑ 状态           ↑ 按钮(aria-label=选择教材)  ↑ 说明                     ↑ <a href="/learning/books">
```

- 按钮不是新选择器：`onSetSpaceMenuOpen(true)` + `requestedKey="knowledge"` 打开的就是「资源」菜单里的既有 `KnowledgeSelector`（同一个 `ComposerResources` 面板），所以「每轮附带」开关、搜索、Admin workspace 归属等都原样复用。
- 选中后由既有 chip 表达，`kind` 仍是 `知识库`——与 L1 的 `本书（自动）`、L2 的 `默认` 天然区分（没有改旧文案，避免动既有 UI/测试）。
- 入口只是「手动选择知识库」的快捷方式：它不写偏好、不碰继承、不进 turn 逻辑；有消息后自动消失。

## 2. 验收（独立 Edge 实例 9334，自建 tab，未碰用户会话）

| case | 会话/消息 | 耗时 | 工具 | 结果 |
|---|---|---|---|---|
| A 空状态入口 | — | — | — | 入口文案 `教材：未选择 …去教材库`，按钮 aria `选择教材`，链接 `/learning/books`；一次点击列出 **4 个**库（MIT微积分-Strang / PageIndex小样-线性代数 / 线性代数-日常 / 解析验证-北大高数）；点 MIT → chip `知识库 · MIT微积分-Strang` |
| B 选中后问教材 | `…41ce2de5` / 253 | 37.14s | 6（rag×2、kb_files 等，无 exec/workspace_*） | 引 PDF 22 / 印刷 9–11，`mentions_no_textbook=false` |
| C 不选直接问 | `…cdf273ed` / 255 | 7.36s | 0 | 「本轮没有挂载教材，无法给出页码。」（L0 原样），无 chip |
| D 阅读器会话 | — | — | — | chip 仍是 `本书（自动） · MIT微积分-Strang`（L1 优先，入口不干扰） |

截图：`deeptutor-home/preview/l2-attach-empty.png`（空状态入口）、`l2-attach-picker.png`（一次点击后的 4 个库）、`l2-attach-b-answer.png`（带页码回答）、`l2-attach-c-answer.png`（L0 回答）。机读证据：`deeptutor-home/data/.attach-accept.json`。

## 3. 过程中修掉的问题（非产品缺陷，属验收环境）

1. 首次 A 跑出「暂无可用的知识库」：隔离 profile 里第一次用的是 `role=user` 的 token，`admin:kb:*` 授权被 ACL 过滤成空，客户端把空列表写进了 30s 内存缓存；换成 admin token 并在已加载的 tab 上重跑即恢复 4 个。产品侧不受影响（用户自己的 cookie 一直是 admin）。
2. 验收脚本 `tools/dt-t5d-accept.py` 两处自身 bug：选项匹配用了「整行文本全等」（行里还带 `Admin workspace` 后缀）→ 改为前缀匹配；新建 tab 时先取会话快照后导航（about:blank 上相对 fetch 报 `Failed to parse URL`）→ 改为先导航。另把固定 `sleep(1.5)` 改成轮询等待面板出现书名（冷 tab 实测要 ~4s）。

## 4. 收尾

- 构建：`tools/dt-web-deploy.py build` → ok 85s；`deploy` → 备份 `backups/web-20261028-042121`（回滚：`python tools/dt-web-deploy.py revert web-20261028-042121`）。
- 服务：`deeptutor.exe start --no-browser --detach`，warmup ready 28s，前端 307。
- `dt-smoke.py`：**11 项 11 通过，0 失败**。
- `dt-baseline.py --check`：`patches_applied 25/25`，`site_fingerprint ddbbab039b225d50`，`knowledge_bases 4`；本次只动前端，恢复清单未变（18 个后端文件）。

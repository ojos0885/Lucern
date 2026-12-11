# T1→T2→T3→T4 教材主线闭环验收（2026-10-27）

教材：MIT微积分-Strang（PDF 706 页，印刷页 = PDF 页 − 13）。真实窗口：Edge `--app` + CDP :9333；
后端 :8001、前端 :3782（构建 `20261027-195055` + 本轮后端改动）。

## 闭环四站

| 站 | 用户动作 | 期望 | 实测 | 结论 |
| --- | --- | --- | --- | --- |
| **T1 接着学** | 打开首页 | 出现「继续学习 · 书名 · 第 N 页 · 上次对话」 | `继续学习 Calculus 第 23 页 / 共 706 页 · 上次对话「Strang Derivative x^2 Page Citation」` | ✅ |
| **T1 续读** | 点卡片进阅读器 | 落到上次位置，不回到第 1 页 | `/learning/reading/rw_…` 可见页 `[data-reader-unit="23"]`，无高亮（续读非引用） | ✅ |
| **T2 范围** | 同一问题限定范围 | 命中页范围收窄；范围空时说明原因 | 本书 `[151,153,571,151,573]` → 本节 151–156 `[151,153,151]`；1–3 → `scope_empty` | ✅（数据路径） |
| **T3 引用** | 点引用卡片 | 落到该页并高亮原文 | 点 `第 165 页（印刷 p152）` → 可见页 165，`.dt-reader-flash` ×1，矩形 `[308,104,149,166]` | ✅ |
| **T4 题号** | 问不存在的题号 | 明确否定，相关材料另列且不代做 | 「教材中没有编号 99-99 的题目」+ 相关材料不展开；`1-9` → ambiguous 两处（85/97）；`66-66` → 真实两处（165/460） | ✅ |

## 唯一未闭环处

T2 的**输入区范围选择器**尚未接到前端：后端已支持 `scope` / `page_from` / `page_to` 并在真实检索上验证，
但聊天输入区还没有可视控件，也没有把 scope 随消息送进 turn config。缺这一步，T2 只能由调用方（或模型）显式传参。

交接要点（下一轮）：

1. `web/features/chat/**` 的发送链路：`ChatStateAdapter.sendMessage(content, attachments, config, …)`
   已经会把 `config` 里未识别的键原样转发（`finalTurnConfig`），所以前端只要在 config 里加
   `search_scope: { scope, page_from, page_to }`；
2. 后端 `deeptutor/core/turn_request.py`：在 `_LEGACY_RUNTIME_CONFIG_KEYS` 加 `"search_scope": "search_scope"`
   并在 `TurnRequest` 上加字段；
3. `deeptutor/services/session/turns/executor.py`：仿照 `selection_tutor_context`，把 scope 格式化成一条
   本回合系统提示（「本轮范围：仅本节 PDF 151–156；调用 rag 时必须传 scope=section,page_from,page_to」）；
4. 阅读器里取当前小节的页范围（ReaderPane 已有当前页与目录数据）。

## 收尾

- `dt-smoke.py`：11/11 通过
- `dt-baseline.py --check`：patches 25/25
- 探针：`data/.t4*.json` 已删；`data/.verify-token.txt` 仍在（验证用 JWT，24h 过期）

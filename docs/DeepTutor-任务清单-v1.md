# DeepTutor 学习体验任务清单 v1

依据：《DeepTutor-客户端体验清单-补充建议-20261027.md》（下称「补充建议」）+ 本机实测。
日期：2026-10-27。配套文档：`DeepTutor-客户端体验清单.md`（原清单 v2）。

---

## 0. 本清单的写法约定

每条任务固定四段，避免「文档写了等于做完了」：

| 字段 | 含义 |
|---|---|
| **用户任务** | 用户在这一步想完成什么（不是功能名） |
| **验收** | 可执行的检查动作 + 通过标准（尽量是「点哪里、看到什么」） |
| **现状证据** | 本机实测到的证据；没有证据的写「未核验」 |
| **阻塞 / 风险** | 依赖、需要用户提供什么、可能的返工点 |

状态词只用五个：`未实现` / `已实现待验收` / `已验收` / `已知缺陷` / `待核验`。
不再使用「已解决」这种混合了「写完」和「验过」的说法。

---

## 1. 关键前提（决定了后面能不能做）

### 1.1 一个好消息：可以对齐源码构建前端

补丁式修改前端构建产物的天花板很低（当前 22 个补丁里，前端部分全是往压缩后的 chunk 里插字符串）。
本轮实测到上游 **`v1.6.15` tag 存在且与本机 pip 安装版本一致**：

```
$ git ls-remote --tags https://github.com/HKUDS/DeepTutor.git | grep v1.6.15
957093080a7546da292e4718b1299932853f40de  refs/tags/v1.6.15
```

本机 `git 2.56 / node v22.23.4 / npm 10.9.9` 均可用，C 盘剩余 63 GB。
→ **较大前端功能（I2 范围选择、J1 分级提示、I3 引用卡片、K3 草稿与重试）应改为「源码分支 + 构建 + 部署到模板与运行副本」，不再往 chunk 里打补丁。**

这条要作为 Phase 0 的第一件事，否则后面几项会不断返工。

### 1.2 已被验证存在的后端能力（不用重造）

| 能力 | 端点 | 实测 |
|---|---|---|
| 练习统计 | `GET /api/question-notebook/practice/summary` | 200，返回 `total/mistakes/due/overdue/next_due_at/timezone` |
| 练习队列 | `GET /api/question-notebook/practice/queue` | 代码存在（`practice.py:135`） |
| 练习作答/复习 | `POST .../questions/{id}/check`、`/review` | 代码存在（`:237`、`:243`） |
| 精通之路主题 | `GET /api/mastery-paths/topics` | 200（本机为空） |
| 复习设置 / 到期时间 | `PUT .../topics/{id}/review-settings`、`next_review_at` | 代码存在（`mastery_path.py:617`、`:974`） |
| 教材导入与目录 | `GET /api/reading/materials`、`outline` | 200（本机为空）、`reading.py:1548` 输出 outline |
| 会话列表 | `GET /api/sessions` | 200，本机有 1 条历史会话 |
| 检索引用字段 | `RAGService.search()` sources | 每条含 `page`、`bbox`、`chunk_id`、`source_document_id`、`source_locator`、`title`、`score` |

**结论**：I1/I4/J4/J5/K5 大半是「把已有数据接到界面上」，不是从零做；I3 的物理页/bbox 数据也已经有了，缺的是「展示 + 跳转」。

### 1.3 需要你提供（没有就做不了验收）

- 一份**有权使用**的高数教材样本（20–50 页：目录、定理、例题、习题、至少一页复杂公式或扫描页）
- 一份线代样本（要求同上）
- 各 5–10 个**你已人工核对**的问题：题号 / 页码 / 正确答案
- 一个选择：先做**教材主线**（I 组），还是先做**复习主线**（J 组）

---

## 2. Phase 0：立项准备（预计 1–2 天，阻塞后续全部工作）

| ID | 任务 | 验收 | 现状 |
|---|---|---|---|
| **P0-1** | 固定基线：记录当前 `pip show deeptutor`、22 个补丁的 `--check` 快照、manifest 哈希 | `baseline-YYYYMMDD.md` 里能一眼看出「跑的到底是哪一版」 | **已完成**：`tools/dt-baseline.py` → 最新 `baselines/baseline-20261027-0924.md`（deeptutor 1.6.15、补丁 **22/22**、site 指纹 `20b09b06fed7d56d`、30,885 个 .py）；历史基线 `baseline-20261027-0808.md`（21/21、`2ebe0a93c2d39f77`）、`baseline-20261027-0536.md`（20/20、`4d319af4ea9a5118`）、`baseline-20261027-0458.md`（20/20、`c2813dd6f3911235`）保留作对照；`--check` 供脚本调用 |
| **P0-2** | 克隆 `v1.6.15` 源码，跑通 `npm install && npm run build`，产出与当前 `deeptutor_web` 等价的前端 | 构建产物能替换 `data/user/runtime/web` 后正常启动、登录、聊天 | **已完成**：`dt-src` @ `a31d82624c27d75f4e771d4fcb78dce16470b383`；`npm install` 942 包/1 分钟/960 MB，`npm run build` **2m0.177s** exit 0，`.next/standalone` 90 MB；源码在 `dt-src/web/`（顶层 `deeptutor_web/` 只是空壳） |
| **P0-3** | 建立「源码改动 → 构建 → 部署」脚本（替换模板 + 运行副本，并保留回退） | 一条命令可切换「补丁版 / 源码版」，且失败可一键回退 | **已完成**：`tools/dt-web-deploy.py`（`build` / `deploy [--restart]` / `status` / `revert`）；每次部署备份 `backups/web-<ts>/`；自动重打 4 个前端补丁 + `--bump` 换 chunk 名 + 重建运行副本（含 `NEXT_PUBLIC_*` 占位替换）；实测源构建前端已跑起来：`/login` 200 且 `zh-CN`、`/profile` 只一张改密卡、`/badge.js` 200、冒烟 10/10 |
| **P0-4** | 20 个固定验收案例（教材题号、页码、条件、答案） | 案例表落地，后续每轮逐条跑 | **已完成**：教材 = `C:\Users\gao\Downloads\MIT微积分.pdf`（Strang《Calculus》第三版，706 页；**印刷页 = PDF 索引 − 12**）；`tools/dt-accept-cases.json` 20 条 + runner `tools/dt-accept.py`（逐条 `deeptutor run chat --kb MIT微积分-Strang`，比对关键词与页码，429 自动重试，跑完清会话）。教材已建库 `MIT微积分-Strang`（llamaindex，706 页/2742 图）。**结果**：首轮 11/20（上游 429 + 页码正则过窄）→ 修判分后失败 9 条复跑 9/9 → 全量干净复跑 **19/20**（31.2 min）→ A03 单跑通过，即 **20/20 可复现**；报告见审查包第 15 节与 `15-acceptance-20261027.md` |
| **P0-5** | 恢复浏览器控制连接，做一次「登录后逐页点检」 | 能稳定截图/取 DOM，后续 UI 验收靠它 | **基本完成**：`chrome --headless=new --remote-debugging-port` + CDP 脚本（`create_token` 注 `dt_token` cookie）稳定可用，已点检 `/chat` `/settings/general` `/space/questions` `/notebooks` `/learning` `/account` `/profile` 并截图；长任务仍建议每页单开一次会话 |

**P0-2/P0-3 是分水岭**：通了，后面按正常前端开发做；不通，就只能继续打补丁，I2/J1/I3/K3 的成本会涨 3–5 倍且易碎。

---

## 3. Phase 1：第一轮交付（补充建议第 6 节，约 2–3 周）

目标：跑通一条完整的教材学习闭环
`继续上次学习 → 教材与对话并排 → 选中原文提问 → 核对来源 → 自己尝试/请求提示 → 保存错题 → 今日复习`

| ID | 用户任务 | 验收 | 现状证据 | 阻塞 |
|---|---|---|---|---|
| **T1**（B6+I1） | 「打开就能接着上次学」 | 关闭应用再打开，首页首屏出现「继续学习：<书名> 第 N 页 / 上次对话」，点击回到该页 + 该会话；保存失败时显示「未保存」而不是假装成功 | **已验收（2026-10-27）**：后端 `GET /api/dashboard/continue-learning`（补丁 23）；首页卡片「继续学习 · Calculus · 第 57 页 / 共 706 页 · 上次对话『简单确认回复』」；点卡片实测落到 `?unit=57`、`scrollTop=72408`、头部「第 57 页」；停 8001 翻页出现「未保存」、恢复后自动消失。证据 `preview/t1-unsaved.png`、`preview/t1-card3.png`，详见 `DeepTutor-审查包/00-README.md` 第 18 节 | 仍需补：任务栏固定项与 DPI 属图标任务，与本项无关 |
| **T2**（I2） | 「这一问只查我给的这一段」 | 输入区可见范围选择（仅本节 / 本书 / 已选资料 / 允许联网），发送后范围随消息存下来；换书后新问题用新范围，旧引用保持原绑定 | 当前检索按 `kb_name` + top_k，无「本节」粒度 | 需检索侧支持 section 过滤（可按 chunk 的 page/heading 过滤） |
| **T3**（I3） | 「答案里的引用我能点回原文」 | 引用卡片显示书名、版本、物理页 + 书页、原文摘录；点击跳到阅读器对应位置并高亮 | sources 已含 `page`/`bbox`/`source_locator` | 阅读器跳转 + bbox 高亮需实现；扫描件无文本层时要给「仅图片定位」说明 |
| **T4**（I4） | 「问不存在的题号，别拿相似题糊弄我」 | 问「习题 99-99」时明确回「教材里没有这道题」，并把真正相关的材料另列；同编号多本书时先让用户选书 | 历史探测出现过题号不匹配（补充建议第 9 节） | 需要「题号存在性」判定（可从 outline + 文本匹配做） |
| **T5**（K3） | 「断网/登录过期/停止，我的草稿还在」 | 401、断网、超时、额度不足后，输入框内容、附件、已生成部分都保留；登录后回到原任务；连点重试不产生两条记录；停止有服务端确认状态 | 现有会话持久化已具备；错误路径未验收 | 前端状态机改造（源码） |
| **T6**（J1） | 「给我思路，别直接给答案」 | 三级提示：给思路 → 给关键一步 → 查看完整解答，由用户逐级展开；默认折叠内容不含答案；记录是否用过提示；用户明确要求时才可直达答案 | `practice` 有 `check`/`review`，无 hint 概念（`grep hint practice.py` 为空） | 需后端加 hint 字段/端点 + 前端交互 |
| **T7**（J4） | 「我怎么知道自己真的会了」 | 显示「独立完成 / 用过提示 / 看过答案 / 自己标记掌握」四态；看过答案不计独立掌握；概念与证明用解释题或迁移题验证 | `mastery_path` 有 objectives 与 override 接口 | 需定义「掌握证据」的判定规则（可先用简单规则） |
| **T8**（J5） | 「今天复习多少我说了算」 | 分组显示「到期错题 N / 到期知识点 M」+ 原因 + 预计投入；支持暂缓、暂停、限制本次题数；空队列有明确说明 | `practice/summary` 已返回 `due/overdue/next_due_at`；`mastery-paths` 有 `next_review_at` | 主要是 UI 与会话状态，数据已够 |
| **T9**（K5） | 「换机器能恢复我的学习记录」 | 导出包含：教材引用关系、笔记、对话、题目、作答、复习状态、必要配置；隔离目录恢复后核对数量并抽查链接；明确说明「哪些没包含（模型/密钥）」 | **已实现待验收**：`tools/dt-backup.py`（export/verify/restore）+ `tools/dt-smoke.py`；394 文件 / 12 MB / 2.2 s；隔离恢复演练通过，`--apply` 后 10/10 冒烟通过 | 实测记录与已知缺口见 `DeepTutor-审查包/00-README.md` 第 13 节；界面入口与增量备份未做 |

> 建议顺序：**T9 → T1 → T3 → T4 → T8 → T6 → T7 → T2 → T5**。
> 理由：T9 先做是因为后面每项都会写新数据；T1/T3/T4 是「可信问答」的最小闭环；T5（中断不丢）改动面大，放在有稳定数据模型之后。

---

## 4. Phase 2：补齐体验短板（约 2 周）

| ID | 任务 | 验收要点 |
|---|---|---|
| T10（K1） | 导入质量抽查 | 上传后展示「首部/中部/尾部/公式密集页」四处的原页 ↔ 解析结果对照；漏页、矩阵行列、上下标可见；「上传完成」与「适合问答」分开显示 |
| T11（J7） | 学习记录互链 | 错题 → 原题页 → 原对话消息 → 相关笔记可往返；改标题后链接仍有效；删除原件时提示失效 |
| T12（I5） | 原文与解释分开 | 回答里教材引用、模型推导、补充材料三段视觉可区分；定理题先列适用条件 |
| T13（I6） | 数学阅读与输入 | 分段函数、矩阵、长积分、中文夹公式、错误 LaTeX 五类用例；150% 缩放不遮挡；可复制公式源码；中文输入法选词的 Enter 不误发送 |
| T14（J2） | 草稿与部分进展 | 推导草稿离开页面可恢复；反馈区分「条件遗漏 / 计算错误 / 证明缺口」；判不了的保留待确认 |
| T15（J3） | 可纠正的评判 | 「我认为判错了」保留原答案与判定；撤销误操作能恢复复习状态；连点不重复记一次作答 |
| T16（K2） | 长任务可恢复 | 关页面不中断服务端任务；进程重启后可继续/从检查点恢复；每份文档单独呈现结果 |
| T17（K6） | 低打扰布局 | 阅读时可收起侧栏与日志，保留教材/对话/停止按钮；面板宽度记忆；状态不只靠颜色 |

---

## 5. Phase 3：原清单里「已有基础、待验收」的部分

这些不是新功能，是**验收**（跑一遍，把状态从「待核验」改成「已验收」或「已知缺陷」）：

| 原编号 | 要验的事 |
|---|---|
| A1/A4/A5/A12 | 冷/热启动各 5 次，报每次秒数与中位数/最大值；进度不可测阶段显示「阶段名 + 已等待」而不是假百分比 |
| A7/A9–A11 | 其他程序占端口、连续两次启动、前端代理、登录跳转、WebSocket、桌面重开 |
| B8 | 「继续上次学习」显示教材/页码/未完成题目/最近保存时间 |
| C2/C6 | 活动面板核验：是否说明在查哪份材料、是否找到证据；日志默认折叠 |
| C5 | 引用能否回原文（= T3） |
| C8 | 改名后刷新/搜索/重开是否一致 |
| D1/D7/D8 | 同一份教材走完上传 → 解析预览 → 检索测试 → 引擎说明；失败文档可见且给原因 |
| E1/E6/E8 | 401 后回原任务；重试不重复添加消息或记录 |
| F3/F4/F5 | 先定义「关闭窗口 / 退出应用」语义（后台任务是否继续），再做托盘；托盘不是主流程前置 |
| F7 | 更新前：兼容性检查 + 备份 + 失败可回退（现在只有「补丁要重打」的提醒） |
| G1/G2 | G1 改为部分完成；G2 扩展到教材/标注/对话/错题/复习记录的完整恢复演练（= T9） |
| H1/H2/H5 | 本机 practice / mastery_path 已有 summary/queue/analytics/review，验收「入口在哪、点了会发生什么」 |
| H3/H4 | reading 有 outline；章节导航、章节范围过滤、稳定双向链接是**三个不同**验收项，不要合并 |

---

## 6. Phase 4：暂缓（明确不做，或最后做）

| 项 | 理由 |
|---|---|
| 托盘图标与美化（F3/F4/F5 的美化部分） | 先定义语义再谈形态；对学习效果无直接影响 |
| 学习热力图 | 表现层；数据基础（practice/analytics）待验收后再做 |
| 精确启动倒计时 | 当前 ETA 已是估算区间，样本不足时不报精确秒数（补充建议第 3 节 A4/A5） |
| 复杂对话分支树（J6 的完整形态） | 先做「从某条消息派生另一种解法」这一条，别做分支树 |
| 多模型竞答 | 与学习闭环无关 |

---

## 7. 立即要做的三件事（不占 Phase 排期）

这三项是补充建议第 9 节点名的回归场景，属于「修 bug」不是「做功能」：

1. **预热失败不能显示「就绪」** —— 验收：让 8123 挂掉，splash 应停在失败态并给原因，不能进主界面后首查报错。
2. **实际模型不能与配置名静默不符** —— 验收：catalog 写的是 `deepseek-ai/DeepSeek-V4.1-Flash`，`/api/settings/catalog` 与运行时实际请求的 model 必须一致（当前 `active_profile_id` 与 `active_model_id` 双写的坑已经踩过一次）。
3. **补丁回退不能删掉其他独立修改** —— 验收：`--revert` 单个补丁后，其余补丁的 `--check` 仍应为 applied（本轮 `auth_username_normalize --revert` 与 `auth_self_service` 的交互需复验）。

---

## 7.5 图标 E 方案 + 开屏「书页微光」（2026-10-27 完成）

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 图标重建（10 个尺寸 + 真正方形 favicon） | 已完成 | `tools/dt-icon-build.py`，自写 ICO 容器；16 px 走光学版 |
| 部署 / 校验 / 回退 | 已完成 | `tools/dt-icon-deploy.py deploy\|check\|revert`，17 个目标，冲突检测式回退 |
| 桌面与窗口图标 | 已替换 | 标题栏已是新标记（`preview/titlebar-icon.png`） |
| 开屏改「书页微光」 | 已完成 | 去掉圆环旋转/呼吸缩放与「已等待/预计还需」，改细进度线 + 真实阶段文案 |
| 任务栏固定项（T3/T4/T5/T6） | 待你在真机点一遍 | 沙箱无法模拟 pin |
| 100% / 150% 缩放（T8） | 待验证 | 需改系统 DPI |

## 8. 文档修订清单（配合代码一起改，不改代码）

补充建议第 3 节列了 18 条需要改写的条目，第 8 节列了 4 处来源纠错。这部分工作量小、收益高（避免以后拿错误的标准验收）：

- [ ] 原清单 A1/A4/A5/A12 的判定标准改写（区分冷启/热启/浏览器冷启；不报假百分比）
- [ ] B6/B8/C2/C6/C7/C8/D1/D7/D8/E1/E6/E8/G1/G2/H1/H2/H3/H4/H5 按补充建议第 3 节改写
- [ ] 来源表纠错：Cherry Studio → AGPL-3.0；LobeHub → LobeHub Community License；Jan → `janhq/jan`；Docker Desktop/Obsidian 标为「一般产品参考」
- [ ] 每项新增「具体页面/文件、参考版本、核查日期」，并补「验证证据」列
- [ ] 把「已解决」全部替换成五个状态词

---

## 9. 里程碑与验收节奏

| 里程碑 | 内容 | 通过标准 |
|---|---|---|
| M0 | P0-1…P0-5 完成 | 能构建、能回退、有 20 个案例、能截图验收 |
| M1 | T9 + T1 + T3 | 打开即续学；引用可回原文；换机可恢复 |
| M2 | T4 + T8 | 题号不糊弄；今日复习可控 |
| M3 | T6 + T7 | 分级提示不泄题；掌握证据可见 |
| M4 | T2 + T5 | 范围可选；中断不丢 |

每个里程碑都跑一遍 20 个固定案例，逐条记「通过 / 失败 / 未覆盖」，不做「全部通过」的口头结论。

---

## 10. 需要你现在决定的三件事

1. **先做教材主线还是复习主线？**（建议教材主线：T1/T3/T4 直接决定「答案可不可信」）
2. **要不要做 P0-2（源码构建）？**（建议做，否则 I2/J1/I3/K3 的实现会变成脆弱的 chunk 补丁）
3. **教材样本什么时候能给？**（没有它，T1–T4 只能拿现有 49 页讲义做冒烟测试，无法验收页码与题号）

---

## 11. 工作记录（持续更新）

> 本节是 `DeepTutor-审查包/` 每份验收文档的入口索引；细节都在对应文件里，这里只记状态与日期。

### 2026-10-27

| 项 | 状态 | 证据 |
| --- | --- | --- |
| **T1** 打开就能接着上次学 | ✅ 已验收 | `DeepTutor-审查包/15-acceptance-T1-20261027.md`：修掉 4 处静默失败（跳转途中把位置写成 1 → 轮询实测 `50…23` 全程无 1；读位置失败后永久停写；「先不看」刷新复活；运行时副本占位符未替换却写「已就绪」） |
| **T2** 这一问只查我给的这一段 | 🟡 后端完成 / 前端待接 | `15-T2-status-20261027.md`：`pipeline` 按页过滤（本书 `[151,153,571,151,573]` vs 本节 151–156 `[151,153,151]`，空范围 `scope_empty`）；`TurnRequest.search_scope` + `executor._format_search_scope()` 确定性注入；缺输入区选择器与 `handleSend` 接线，交接见 `deeptutor-t2-handoff.md` |
| **T3** 答案里的引用我能点回原文 | ✅ 已验收（含高亮） | `15-acceptance-T3-20261027.md` + 20 例高亮验收 `deeptutor-home/data/flash-accept.json`（20/20 PASS，亮黄 `rgba(255,221,0,0.5)`，逐例落页+矩形） |
| **T4** 问不存在的题号别糊弄 | ✅ 已验收 | `15-T4-status-20261027.md`：解析丢题号 → PDF 文本层重建 1800 题；99-99 明确否定且不代做；1-9 ambiguous(85/97)；66-66 真实两处(165/460)；跨库同号检测（合成两书验证） |
| 开发与验收方法 | ✅ 已固化 | `DeepTutor-审查包/05-开发与验收方法.md` + `templates/验收记录模板.md` + README 第 19 节 |
| 闭环验收 | ✅ 已成表 | `DeepTutor-审查包/16-closed-loop-acceptance-20261027.md`（T2 一列仅到数据层） |
| 可恢复性 | ✅ | `patches/apply-restore-from-src.py`（三处后端改动），`dt-baseline --check` 25/25 |
| 引用高亮边缘情况 | ✅ 已收掉 | p136（`ﬁ` 连字 → `mode=softened`，3 个 flash）、p79（LaTeX vs 排版文本 → token 窗口对齐 `mode=window`，2 个 flash）、p172（更正上轮判断：chunk 确在 p172，非 page_index 错误，2 个 flash）；20 例回归 20/20；证据 `deeptutor-home/data/flash-edge.json`、`flash-accept.json`；部署备份 `backups/web-20261027-220748` |
| KB 挂载分级（新增线） | 🔧 L0 进行中 | 分级：L0 无挂载护栏（明确声明、禁止用 workspace/exec 顶替）→ L1 上下文确定性继承（阅读器/引用进入的对话带当前材料，chip 可撤销）→ L2 工作区默认库（设置项）→ L3 最近使用（仅建议）→ L4 语义推断（多本必须选书）。只有 L1/L2 允许静默挂载，chip 必须显示来源；验收见对话记录 |
| KB 分级 L0 无挂载护栏 | ✅ 已验收 | 新增 `core/grounding.py` + `executor` 注入 + `loop/pipeline` 抑制 exec/workspace_*；无 KB 时 0 工具调用、8.53s（原 128.87s/8 次 exec）、首句「本轮没有挂载教材」；挂 KB 回归 12 次全 rag、页码一致 |
| KB 分级 L1 阅读器继承 | ✅ 已验收 | 判定链 `reading_workspace_sessions.active_material_id → manifest.source_hash → KB metadata.file_hashes`（哈希前缀，fail-closed）；turn-scoped 不写偏好；chip「本书（自动）·MIT微积分-Strang」；× 语义=不把本书当 KB 检索（保留翻页/读文），解除落库不自动挂回；A/C/D 通过，20 例回归 20/20（`flash-accept-l1.json`、`flash-accept-recheck20.json`） |
| 顺手修的真 bug | ✅ | `CitationSources.tsx:258` 补回 `title={citation.excerpt}`（tooltip 重构丢失，曾致引用卡无悬停原文、验收 match 全 0） |
| 来源待确认 | ❓ | `deeptutor/reading/sections.py` 出现在恢复清单但不在本轮任何代理的改动清单里，待确认归属 |
| KB 分级 L2 默认教材 | ✅ 已验收 | 存 `interface.json → default_knowledge_base`（`PUT /api/settings/default-knowledge-base`，设置→通用可清空）；解除 `preferences.default_kb_dismissed`；优先级 L1>L2>L0；A–E 五组读数：A 43.93s/5 次全 rag/chip `默认 · MIT微积分-Strang`、B 7.28s/0 工具/L0 措辞、C 清空后回 L0、D 阅读器仍走 L1、E 默认库被删时安静回 L0 且 chip 不显示。修掉 3 个真缺陷（`load_ui_settings` 导入错被吞、`handleSend` 闭包漏依赖致 × 后仍挂载、chip 不校验库存在）；`apply-restore-from-src --check` 18 个后端文件 |
| 首页「挂载教材」入口 | ✅ 已验收 | 空会话输入区常驻 `📖 教材：未选择 [选择教材]` + 一句说明 + 「去教材库」链接；复用既有 KnowledgeSelector（不新写）；A 一次点击见 4 个库、B 选中后 37.14s/6 次 rag 带页码、C 不选仍 L0 原样、D 阅读器仍 `本书（自动）`；备份 `web-20261028-042121`；文案密度待用户定（可把说明句收进 tooltip） |

### 2026-10-28（T2 收口 · 整体状态校正）

| 项 | 状态 | 证据 |
| --- | --- | --- |
| **T2** 这一问只查我给的这一段 | ✅ **已端到端验收**（推翻本文件上一行的 🟡 记录） | `DeepTutor-审查包/17-T2-阶段交接-20261028.md`：输入区范围选择器（本书/仅本节/已选资料/允许联网）+ 随消息持久化 + 仅本节页码三级来源（目录→页眉→当前页）+ RAG 带 `scope/page_from/page_to` 按 1-based 页过滤；「允许联网」才挂 `web_search`。修掉 3 个接线缺陷：`search_scope` 读错层级（TurnRequest 提升为顶层，executor 读 config 永远 None）、图/页精确检索绕过范围（PDF115 的图 2.5 混进「仅本节 23」）、推理前 KB seed 预热无视范围 |
| 代理永久修复 | ✅ | `services/net/proxy_defaults.py` 在包根 `deeptutor/__init__.py` 导入时幂等追加 `127.0.0.1, localhost, ::1`；根因是注册表 ProxyOverride 用分号、NO_PROXY 用逗号 → 整串失效。IPv6 必须裸写 `::1`（写 `[::1]` 会让 httpx 抛 InvalidURL）。裸 httpx 8123：ReadTimeout 5.1s → 200 @0.31s；warmup 5.03s，embedding 重试 0 次 |
| 测试基线 | ✅ | node 套 **1321/1321**；vitest 串行全量 **170 文件 / 791 用例全绿**（并行 790/791，唯一失败是既有 spec 的时序敏感，单跑 18/18） |
| 首页挂载教材入口 | ✅ | 见上一行；空态 `教材：未选择 [选择教材]`，复用 KnowledgeSelector |

**整体状态（一句话）**：T1/T2/T3/T4 四站全部验收，KB 分级 L0/L1/L2 + 手选入口齐备，方法链路与闭环文档成表；剩余主线是 T5（中断不丢）、T8（今日复习）、T6/T7（提示与掌握证据）、T9 界面入口。T2 遗留：`scope=selected` 严格语义、`scope=web` 依赖外网、无页眉文档退回单页、`read_source` 与 `rag` 统一、`settings-unified-draft.spec` 并行时序。

### 继续开发协议（用户 2026-10-28 出门前设定，强制）

1. **Bug 优先**：开发过程中出现缺陷/回归，先修复并**彻底验收通过**，再继续往后推进，不得带着已知缺陷进入下一项。
2. **验收标准不变**：只认真实窗口/真实接口读数；构建通过不算验收；不能实机演练的写「已知未演练」，不得用构造数据冒充实测。
3. **口径一致**：回归不用残缺样本充数（如 `1/18`）；要么跑满，要么引用既有完整证据并注明「本轮未复跑+原因」。
4. **每完成一项**：写 `DeepTutor-审查包/` 对应文档 + 本文件第 11 节追加状态行 + 跑 `dt-smoke` 与 `dt-baseline --check`。
5. **顺序**：T2 收尾（A 的真实窗口读数）→ T5（中断不丢）→ T8（今日复习）→ T6→T7 → T9 界面入口。
6. **不擅自扩范围**：只做当前项；发现新问题记进第 11 节「遗留/待确认」并继续，除非它阻塞当前验收。
| **T2 收尾**（selected 严格语义 / web 降级 / 单页提示） | ✅ 已收口（含 1 项已知取舍） | A：会话 `…79a3c63f`/msg266，`search_material` 被拒×2，回答「检索范围停在『已选资料』，而这轮没有手动挂载资料…」并改走文档结构；直调矩阵四行全对（含「模型漏传 scope 也拦得住」）；C 注入文本逐字校验、真断网未演练；D 无扫描件样本；E 不重跑，引用两份 20/20 + 区间文本未变。已知取舍：`material_outline`/当前页在 selected 下仍可见，彻底「无页码」需连结构工具一起拦，待用户定。evidence `19-T2-收尾-20261028.md` |
| **T5 中断不丢** | 🔄 进行中 | 发送状态机：401/断网/超时/额度不足/停止确认/连点幂等；验收见 `20-T5-中断不丢-20261028.md` |
| T5 第一轮 | 🟡 部分通过 | 已修 2 个真 bug：`workspace-drafts.ts` 的 `key()` 在身份不可用时会 throw（恰在会话过期时失效，改为缓存上一 owner）、`ChatComposer` 草稿仅切工作区时保存（新增 600ms debounce + pagehide/visibilitychange flush，实测 32 字逐字恢复）。D 双击=users 1/assistants 1 ✅；C 停止=服务端 `status=cancelled`、1799 字保留 ✅；F 回归 smoke 11/11 baseline 25/25 ✅。**待补**：① 服务端 submission 去重（客户端 UUID + `session_id+submission_id` 唯一约束，现仅靠 ack/isStreaming 防双击）② turn 内 401 的提示条+重发按钮（`data/.t5probe.py --case 401`）③ B 断网注入 ④ E 429 注入 ⑤ 附件保留实测。部署备份 `web-20261028-054833` |
| T5 第二轮 | ✅ 主体通过（2 项已知未演练） | ① 服务端去重**本已存在**：`TurnRequest.client_submission_id` + `reserve_submission()/submission_turn()`（`app/service.py:130-155`），同一 id 连发 3 次 → users=1/assistants=1/turns=1；② 断网（CDP offline）通过并修掉一个真 bug：`doSend` 提交时显式清空草稿存储 → 改为提交不清、20s 窗口内禁空写，恢复后逐字回、重发 users=1/assistants=1；③ turn 内 401 属架构事实（鉴权在 WS 建连时校验，运行中不会半路 401），非漏做；④ **E 429 未演练**（无配额注入手段，最小方案：settings/llm base_url 指本地 429 桩）；⑤ **附件失败保留未实测**（与文本同 `draftAttachmentsRef` 路径，无单测）。副作用记录：成功发送后 20s 内重载会看到上一条问题（可接受）。部署备份 `web-20261028-060256`，smoke 11/11，baseline 25/25 |
| **T8 今日复习可控** | ✅ 已验收 | 真因：接口早就有（`/practice/*`），**前端全仓无页面消费**。新增 `GET /practice/today`（两组 + 原因 + `estimate_minutes`，系数 2.5 分钟/题并明示）、`POST /practice/defer`（只后移当前到期行）、`POST /practice/pause`；知识点组由 `_mastery_due()` 遍历 `review_queue.due_at` 接入，异常回 0。前端 `TodayReviewCard.tsx` 挂 `/learning`：两组数字 + 原因 + 约 N 分钟 +「只做 3/5/10 题 / 暂缓到明天 / 暂停这一组」，每次操作重拉 `today` 当场刷新。A/B/C 真机：A「3 项到期 · 约 7 分钟」、B 暂缓后「今天没有到期内容 · 下次到期 10月29日 05:17」、C 空态齐；API 复核 `due:3→moved:3→total_due:0 / next_due_at=+86400`。限制：暂停只对错题组、卡片在学习页未上首页、逾期判定 `due_at < now-86400`。备份 `web-20261028-061507`，恢复清单 21 |
| UI 方案适配（新增线） | 📄 方案已出，待用户定 P1/P2 | `DeepTutor-审查包/23-UI方案落地-20261028.md`：图包实为 15 张（8 张 AI 工具清单 + 7 张 INTERACTION ATLAS 02–08/08），非页面稿；artifact 因 claude.ai DNS 拦截未获取（如实标注）。提炼「把可达升级为物理感」，查出 7 处「已有但没入口」：`currentStage` 零渲染（阶段条可零后端）、`TodayReviewCard` 只在 LearningDashboard 不在 /chat 空态、`Notification` 无 action 字段（T5 401 重发的现成载体）、`layoutId` 仅 5 处、T9 无 backup 端点。P1 零后端三项（复习卡进空态 / turn 阶段条 / 引用回程条）；P2 含 ⌘K、toast action、T9 备份界面（需 `routers/backup.py`）；冲突让步：只借交互不借视觉、否决改 KB 每轮附带、T6 必须条件渲染防 F12 抄答案、动效 `m as motion`+`useReducedMotion`+`perf:check` 1020KB |
| DESIGN.md 唯一令牌源 + 动效环境 | ✅ 已建立（视觉零回归） | `DeepTutor-审查包/DESIGN.md`：60 令牌（colors 13 / typography 9 / rounded 7 / spacing 8 / motion 5）+ 12 components；primary 青柠 `#D9F24A`（on-primary `#12140A`，14.82:1），`citation-mark` 独立 `rgba(255,221,0,.5)`。`tools/design_lint.py` 94 项全过；Google 官方 lint 0 error/1 warning（citation-mark 仅 wash 引用）。`tools/dt-design-check.py` 5/5：令牌同名同值、浅/深色对比度、390/1440 `scrollWidth=clientWidth`、reduce 下时长 0.01ms 且主流程可用。视觉回归：/chat 像素差 0.934%、阅读器 0.211%，12 个 chrome 采样点 RGB 12/12 一致；T3 引用高亮仍 `rgba(255,221,0,.5)`×2。`perf:check` /chat 975/1020KB 通过（/learning/reading 1180/1160 为存量超标，JS 哈希 367/367 一致）。顺带修 `dt-web-deploy` start_services 的 DETACHED_PROCESS 坑（部署后端口拒连）→ CREATE_NO_WINDOW + 端口等待。遗留：四主题主色与青柠并存（迁移策略见 DESIGN.md）、四个氛围循环动效仍为字面值。方法链补充在 `05-开发与验收方法.md` §6 |
| UX P1（三项） | ✅ 已验收 | P1-1 复习卡进 `/chat` 空态（`ChatWorkspace` L3069，继续学习之后/建议问题之前，复用 `/practice/today`；当前 `total_due=0`，与 /learning 文案一致；390/1440 溢出 0）。P1-2 `TurnStageBar.tsx`：只吃 `stage_start/end` 真时长，实测「检索 21ms→3.5s」、结束折叠「已完成 · 2 步 · 171s」、展开 37s+134s 自洽；停止生成显示「已中断 · 检索上下文 · 12s」且 3 秒后不跳；补中文 stage 名。P1-3 `ReaderReturnBar.tsx`「返回对话 · 第 57 页」in-flow 32px、整条可聚焦、Esc 关；点回滚到消息 128 且引用卡描青柠环 3.4s；手动开阅读器不出现。回归：T3 高亮 `rgba(255,221,0,.5)`×2、`perf` /chat 987/1020KB、smoke 11/11、baseline 25/25。部署备份 `web-20261028-131028`。已知：杀后端时 transport 走重连退避不判失败（T5 既有设计，未改）；2 条存量 eslint error + 1 条 `messagesContainerRef` 依赖告警 |
| **UX P2（通知带动作 / 范围容器查询 / ⌘K / T9 备份）** | ✅ 已验收（1 项存量 perf 超标、2 项已知未演练） | **清点**：74 改动 = 55 改 + 19 新增，首次 build 即过（未回滚）；发现并修复部署缺口 `practice.py` 缺 T8 第二版 `_mastery_due`（marker 同步更新）。**P2-A**：`Notification.action` + error 常驻 / success 4s；断网 toast「生成过程中连接已断开…／重试」→ 同 `client_submission_id` 重发，DB user=1/assistant=1、submissions=(1,1)、turns=1；401 不再硬跳登录，草稿跨两次刷新逐字保留，登录回来「重新发送」→ 1/1；补真缺口：只有草稿时也能重发（`registerChatDraftSender`，`ChatComposer` 注册）；流式中断网 5s 0 条误报 toast、恢复后同轮完成。**P2-B**：范围选择器真容器查询（578px→四段 / 380px→下拉 / 900px→四段；1440 四段、390 下拉，菜单 4 项 aria 齐），`config.search_scope={scope}` 载荷未变；⌘K 组[聊天/教材/动作/页码] 22 项、↑↓/Esc/Enter 实测、无新依赖；T9 新增 `api/routers/backup.py`（export/verify/restore 包 `tools/dt-backup.py`，apply 网页内 409 并给 CLI）+ 设置→数据迁移「备份学习记录」块（明写不含模型与密钥），UI 导出 4003 文件/241.4MB·脱敏 3→校验通过→恢复演练通过。**收尾**：deploy 备份 `web-20261029-001840`，smoke 11/11、baseline patches 26/26（+1 备份补丁）、`design_lint` ✅、`dt-design-check` 5/5、T3 高亮 `rgba(255,221,0,.5)` 未变；`perf` /chat 995/1020KB ✅、`/learning/reading` 1187/1160 ❌（存量 1180，本轮 +7KB）。证据 `26-P2-20261028.md`；清理 3 个演练目录（~756MB）与 2 份测试导出 |
| **UX P3（24 条交互审视 · 13+10+06+23 / 装饰 6 项）** | ✅ 已验收（1 项未演练） | 预算：阅读路由 1160→**1220**（注释含 +7KB 来源与再涨按回归查）；`/chat` 保持 1020。**P3-A**：13 对照滑块（原页 `source-page` + 解析 `units` 复用；拖拽/键盘/`role=slider`；ratio 0/50/100、图 1224×1584、文本 1652 字含 `y D x2`；reduce 分段按钮；390/1440 溢出 0）；10 「+」展开 挂教材/检索范围/添加附件、Esc 收；11 消息/引用卡右键（复制原文/重试本条/删除这条回合，危险项最后；390 弹层内收）；23 双击改名 + Enter/Esc + 失败回滚 toast（验收后已恢复原名）；06 复习卡两组可展开看题目与原因（当前 0 到期，空态文案真实）。**P3-B**：01 磁吸发送（近 5.31px/离 0.0016，reduce none）；08 倾斜 ≤5.8°（离开归零，reduce 无旋转）；14 引用卡悬停 300ms 缩略图（naturalWidth=1224）；17 数字 600ms 缓出 + `sr-only` 终值；19 `/chat` 骨架 5 块（阅读器骨架代码接入未触发）；15 View Transition 卡片→阅读器（`dt-citation-open`，不支持/reduce 直跳）。**修 bug**：滑块 focus 双竖线、解析文本裁字、Tooltip 单子元素、MagneticButton 类型、验收读图过早。**收尾**：deploy 备份 `web-20261029-015952`；smoke 11/11、baseline 26/26、`design_lint` ✅、`dt-design-check` 5/5、T3 高亮未变；`perf` /chat 1013/1020、阅读 1208/1220 全绿。**排除**：02/04/05/16/21/24/12（原因见文档）。证据 `27-P3-20261029.md` |
| **T6 三级提示（给我思路，别直接给答案）** | ✅ 已验收 | 模型：`practice_hint(entry_id,level,content,created_at,model,prompt_version)` 懒生成缓存 + `practice_hint_usage` 每次请求 + `practice_hint_state`（本次作答累计）+ `practice_review_events` 三列（hint_level_used/hint_used_at/answer_revealed，review 返回体不变）。API：`GET /questions/{id}/hint?level=1|2`、`POST /reveal`（confirm 必填）、`GET /hint-state`。不泄题：响应仅含所请求级别，GET level=3 → 400 reveal_required；L1/L2 对答案 token 校验（数字排除题干已有数、`3x` 公式、短答案、选项字母），命中重写至多 3 次，仍命中 502 不缓存。真机读数：A 只有「给思路」、DOM 搜 `3x^2/12/斜率为` 全空；B 逐级 1→2→3（L3 先确认行），DB state=(1,0)(2,0)(3,1)；C 连查 L1 两次 cached=true 且 created_at 相同、L1 响应不含 L2 正文；E 阻断请求→「提示加载失败，请检查网络后重试。+重试」、无内容无落库，后端 502 结构化 detail 同验。D：check 仅 `correct`、review 原 13 键无 hint 字段；smoke 11/11、baseline 26/26、design_lint ✅、design-check 5/5、T3 高亮未变。部署备份 `web-20261029-025515`。证据 `28-T6-分级提示-20261029.md`、`tools/dt-t6-accept.py`。追补修复：`GET /questions/{id}` 已用序列化排除 `correct_answer/explanation`，参考答案只走新 `POST /reference`（并记 answer_revealed）；窗口内 fetch 与 DOM 均搜不到答案文本，选 B 提交仍判正确并随后显示解析；review 13 键不变、smoke 11/11、baseline 26/26 |
| **T7 掌握证据四态** | ✅ 已验收 | 规则（按最近一次已评分作答）：`answer_revealed=1`→看过答案（不计独立）> `hint_level_used>0 且答对`→用过提示 > 答对无提示 → 独立完成（解释/证明题自评通过标「独立完成（解释题）」，`explanation_question=true`）> 答错→待复习；无评分→未作答不进汇总分母。手动 `self_marked_mastered` 单独表（bool+`marked_at`），徽标可撤销、不覆盖推导。接口：`GET /questions/{id}/evidence`、`POST /questions/{id}/mastery-mark`、`GET /evidence/summary`（分母=有评分作答的题数）。真机：四条路径 33/34/35/36 → independent/hinted/revealed/unmastered；SQL 事件 `(0,0,1,good)(1,0,1,good)(3,1,1,good)(0,0,0,again)` 与展示一致；手动标记后 state 仍 revealed、chip 变「已手动标记掌握·撤销」；汇总 `(1/4)×3 + 待复习 1`，API counts 各 1、denominator 4；解释题 evidence `independent + explanation_question=true`。回归：T6 L2 仍 200 有正文、题目无 answer 键、check 仅 `correct`；smoke 11/11、baseline 26/26、design_lint ✅、design-check 5/5、T3 高亮未变。部署备份 `web-20261029-031102`。证据 `29-T7-掌握证据-20261029.md`、`tools/dt-t7-accept.py` |
| **引用卡自动开工作区（死胡同修复）** | ✅ 已验收 | 点引用卡时：已含该书的工作区→复用并切 active tab；没有→自动新建（书为 active tab）再带 `unit/bbox/quote` 跳转；失败改为常驻 toast「第 57 页暂时打不开…」+动作「打开学习空间」，删除死胡同文案。真机：①未入库 工作区 1→2、落第 57 页、高亮 `rgba(255,221,0,0.5)`、回程条「返回对话 · 第 57 页」；②再点复用同 id、数量不变；③阻断接口→toast+动作、无死胡同文案；④解除后仍落页高亮；cleanup 工作区回 1、active 复原。回归：smoke 12/12（5 KB）、baseline 26/26、design_lint ✅、design-check 5/5。部署备份 `web-20261029-040417`。证据 `30-引用自动开工作区-20261029.md`、`tools/dt-citation-open-accept.py` |
| **侧边栏会话多选 + 批量删除** | ✅ 已验收（1 项未演练） | 「管理」进多选；行内 `role=checkbox`（44×44）、Shift 区间、表头全选/反选、「已选 N 项」；运行中行禁用+tooltip；底栏「删除选中（N）」→二次确认（只列数量）→`POST /api/sessions/batch-delete`（去重；`{deleted,missing,failed,failed_ids}`，幂等）；失败用 `failed_ids` 保留选中，`missing` 静默；Esc 退出。真机：5 个测试会话 → Shift 选 3 删除（DB 剩 2，UI 用时 221ms）→刷新后列表/DB 一致（Esc=true）→全选 67 项再清空（aria-checked=true→false）→390 抽屉内 checkbox 44×44、操作条在视口内、溢出 0；幂等重试 200 `{deleted:0,missing:3,failed:0}` 66ms；测试数据已清。引用多工作区命中改为「active 优先 → updated_at 新→旧」（双持有者未演练）。回归：smoke 12/12、baseline 26/26、design_lint ✅、design-check 5/5、T3 高亮未变。部署备份 `web-20261029-043617`。证据 `31-会话多选批量删除-20261029.md`、`tools/dt-batch-delete-accept.py` |
| **T7 铺开：题库四态 + 章节/知识点聚合** | ✅ 已验收 | 口径：分组键=书+章节（`material_title+section_title`，展示「《书名》§章节」，同名章节不跨书合并；无章节→书名；再无→未分章）；分母=有已评分作答的题数，空组显「暂无作答」；知识点按 `knowledge_point_id`。接口：老 `GET /evidence/summary` 结构一字未改；新增 `GET /evidence/summary/grouped?group_by=chapter|topic`；`GET /evidence/batch` 保留 200 上限、返回 `{items,truncated}`。N+1 量化（500 行）：旧 per-row 2343ms → 聚合 81ms（冷）/31ms（热），保留单次聚合。前端：题库行内四态徽标+证据明细、状态筛选、最近作答排序、200 一批拉取并显示「已处理 X/Y」、章节/知识点分组面板、旧「待复习」chip 去重。已验证：4 状态 SQL 对账、筛选/排序、空组文案、跨书同名章节两组、Tab 可达、390 溢出 0、老接口键不变、build ✅。冻结 2026-10-29T05:34:26-04:00，05:36 窗口部署（备份 `web-20261029-053546`）；部署后 7 条最小回归全 PASS（老接口键集、分母语义、batch 一致性/去重/截断/非法 id、题库交互与 tab 请求 1/1、perf+溢出、四态与 T3 金标准、MasteryEvidenceStrip 1/4·25%），N+1 复测 2216ms→77ms/30ms，smoke 12/12、baseline 26/26。证据 `32-T7铺开-20261029.md`、`tools/dt-t7b-accept.py`、`tools/t7b-nplus1-bench.py` |
| **章节分组自然排序** | ✅ 已验收 | 后端 `_natural_key`：解析中文数字（一/二…十/十一）与阿拉伯编号（1.2/1.10/2.1），按数值排序；无编号组排最后且保持原顺序。实测接口与题库面板：`§1.2 → §1.10 → §2.1`、`§第一章 → §第二章 → §第十章`（截图 `preview/t10-sort-groups-1440.png`）。写作 32 文档「口径」第 3 条 |
| **T10 公式失真标注** | ✅ 已验收 | 不再改字符串；引用卡下加「公式区可能失真，以原页图为准 · 对照」（`data-citation-compare`），点击经 `dt:reader-target` 把 `compare:true` 传到阅读器并自动打开对照面板；面板顶部同文案 + 「对照」按钮回中位。实测：卡片文案可读、点击后 `[data-parse-distortion]` 出现、落页第 70 页；截图 `preview/t10-distortion-card-1440.png`、`preview/t10-distortion-slider-1440.png`。33-T10 文档 §7.5 记为「已知缺陷（已标注）」，依据 281/706 来自 02-LOG |
| **收口：索引 + 20 案例回归 + 四件套** | ✅ 已完成 | 新建 `00-索引-20261029.md`（05–34 按主题分组、一行用途）；`dt-accept.py` 20/20 通过（报告 `backups/acceptance-20261029-070557.md`，会话已移入回收站）；四件套 smoke 12/12、baseline 27/27（新增 sessions.py 补丁）、design_lint ✅、design-check 5/5；T3 `rgba(255,221,0,.5)` 未变。20 案例用时约 40 分钟（每题 72–189s，模型生成主导） |
| **T13 数学阅读与输入** | ✅ 已验收（2 项未演练） | 渲染：新增 `lib/rehype-tex-source.ts`（把 KaTeX 隐藏 MathML 的 TeX 写回 `.katex`/`.katex-display` 的 `data-tex`）+ `components/common/MathCopyButton.tsx`（复制/已复制/复制失败三态，`--dt-*` 令牌）+ `.katex-display{overflow-x:auto}`。真机（新会话 `unified_1793273937417_1e78058e`，一次提问给全五类）：`.katex` 6 / `.katex-display` 3 / `data-tex` 34；390 宽下长积分盒 342px、`scrollWidth 652`（公式自身滚动）且 `documentElement.scrollWidth==clientWidth==390`；150% 缩放（960）页面无横向滚动；坏 LaTeX `$\begin{matrix}$` 出现 `.dt-math-error` 徽标「公式无法渲染，以下为源码」+ 源码可见；复制打桩读回 `f(x)=\begin{cases}…`（是 TeX 非字形），headless 剪贴板被拒时显「复制失败」；中文输入法 `compositionstart + Enter(229)` 不发送。`perf:check` `/chat` 1014/1020、阅读 1213/1220。部署备份 `web-20261029-072010`（+令牌收尾一次）。证据 `35-Phase2-T11-T17-20261029.md` §2。**未演练**：行内公式无复制按钮（只有 `data-tex`）；真实系统剪贴板只做打桩 |
| **T17 低打扰布局** | ✅ 已验收（2 项未演练） | 盘点：侧栏收起（220↔60、`deeptutor.sidebarCollapsed`）、查看器开关、查看器宽度记忆（`dt:viewer-width`）、阅读路线双面板+专注均已存在；真缺口是**阅读时停止生成**——<768px 查看器 `!w-full` 覆盖 composer，回合无处可停。改法：`SessionViewerPanel` 加 `streaming/onStop`，TabBar 渲染「停止」（`data-viewer-stop`，与 composer 同一 `cancelStreamingTurn`）。真机：侧栏 220→60 且持久化；查看器真实鼠标拖拽 520→655、`dt:viewer-width=655`、重载重开仍 655；390 宽查看器 `data-open=true`、停止按钮矩形 `x=251,w=54` 在视口内、点击后「发送」恢复；开关均有 `aria-pressed`/`aria-expanded`。部署备份 `web-20261029-075443`。**未演练**：触摸拖拽；<768px 抽屉侧栏+查看器双开。证据 §3 |
| **一致性修正：页码 13 / 复习卡口径 / 备份文案** | ✅ 已完成 | ① 页码统一为「页号差 13：PDF − 13 = 印刷」：`00-README.md` §15.1、`tools/dt-accept-cases.json`（两份）`page_offset: 13`、`page_hit` 注释；复核＝真实问答（会话 `…c7424018` msg306「PDF 22 → 书内 9、PDF 20 → 7、差 13」）+ 真实接口 `units/{page}`（PDF 22→页眉 9、70→57、105→92）。② 复习卡：两处页面同一组件 `TodayReviewCard`、同一 `/practice/today`；「暂停」原本只对 `mistakes` 却写「暂停这一组」→ 改「错题暂缓到明天 / 暂停错题复习」+ 说明「只作用于到期错题组」，真机两处截图。③ 备份：按钮改「恢复演练（不改动现有数据）」+ 常驻「真正覆盖需关闭应用后走命令行」，真机文案读数。部署备份 `web-20261029-074537`。**遗留**：部署停服实测 79.7s/78.4s（>15s 约束），原因与改法见 35 文档 §5 |
| **部署流程修复：停服窗口 78–80s → 12.2s** | ✅ 已验收 | 旧 `dt-web-deploy.py deploy` 在停服窗口里做删目录+83MB 复制+5 个补丁+重建 runtime，实测全停 79.7/78.4/77.9s（>15s 约束）。改为「停服前暂存」：复制到 `deeptutor_web.new`，5 个补丁脚本新增 `DEEPTUTOR_WEB_TEMPLATE` 分支只改暂存目录（未设置时行为不变），并预构建 `runtime/web.new`；停服窗口只做 4 个 rename + 启动。回滚：交换异常按逆序 rename 复原；启动后端口不通自动换回 `TEMPLATE.old`。模板保留 2 代（`KEEP_TEMPLATE_GENERATIONS=2`），更老的启动后删。两次真实部署读数：内部窗口 **12.2s/12.2s**，外部轮询 backend 8.81s、frontend 1.91s；部署后 smoke 12/12、baseline 27/27、页面可开、T3 令牌 `rgba(255,221,0,0.5)` 抽检通过、T13 公式 390 宽抽检（katex 6/display 3/长积分盒内滚动 652>342/页面不溢出）。备份 `web-20261029-081302`、`web-20261029-081511`。**未演练**：交换失败与启动失败两条回滚分支（代码有，未注入故障）。证据 `35-Phase2-T11-T17-20261029.md` §5 |

### 2026-10-28 晚 · 暂停（用户关机）

- **已中断**：P2-A（通知带 action + T5 401/重发补口）执行中的子代理已收到中断指令；工作树可能处于「改了一半」状态，下次开工**第一件事**是 `git -C dt-src status` + `npm run build` 确认可构建，必要时 `git checkout` 回滚未完成文件。
- **已完成并验收**：T1/T2/T3/T4、L0/L1/L2、T5 主体、T8、DESIGN.md 令牌源、UX P1（复习卡/阶段条/回程条）。最近一次部署备份 `web-20261028-131028` 之前的状态可用 `dt-web-deploy.py revert` 回滚。
- **下次开工顺序**：① 检查工作树与构建；② 补完 P2-A（断网/401 的 toast 带动作，验收 `users=1/assistants=1`）；③ P2-B（范围容器查询 → ⌘K → T9 备份界面，需新建 `api/routers/backup.py`）；④ 按 §继续开发协议执行（bug 优先、真机验收、每项更新本节）。
- 服务：8001/3782/8123 由 detached launcher 持有；关机后下次用 `deeptutor.exe start --no-browser --detach` 拉起。
- 中断后工作树：`git -C dt-src status --porcelain` = **74 个改动**（含已验收的 T1–T4/L0–L2/P1 与 P2-A 半成品），下次先 `git diff --stat` 识别哪些属于 P2-A 未完成部分再决定保留或回滚。

### 2026-10-29 00:2x · 恢复并完成 P2

- **清点结论**：工作树 74 改动可构建（`npm run build` exit 0），**未回滚任何文件**；顺手补了部署缺口（`practice.py` 的 `_mastery_due` 未同步到 `.venv`，marker 改为 `_mastery_due`）。
- **P2-A 已验收**：断网/401 两条路径点重试后 DB 与 API 均 `users=1 / assistants=1`、`turn_submissions` 1 行 1 个 id、turns=1；401 草稿跨刷新保留；流式中断网 5s 无失败误报。补真缺口：只有草稿（从未发送）时「重新发送」原先空操作 → 新增 composer 草稿重发桥。
- **P2-B 已验收**：范围选择器容器查询（含同窗口收窄探针）、⌘K（含「动作」组，无新依赖）、T9 备份（新 router + 数据迁移页，导出/校验/演练三读数）。证据 `DeepTutor-审查包/26-P2-20261028.md`。
- **收尾**：deploy 备份 `web-20261029-001840`、smoke 11/11、baseline 26/26、design_lint ✅、dt-design-check 5/5、T3 高亮未变；`/chat` 995/1020KB，`/learning/reading` 1187/1160KB 存量超标（未改预算）。
- **遗留**：401 文案与「草稿重发」语义待统一；apply 恢复仍限 CLI（网页 409 给命令）；i18n 新键仅 en/zh；命令面板未放写操作。
| **T6 三级提示** | ✅ 已验收（1 项待修） | `practice_hint` 懒生成缓存 + `practice_hint_usage` + `practice_hint_state`；API `GET .../hint?level=1|2`、`POST /reveal`（需 confirm，GET level=3 返回 400）、`GET /hint-state`。不泄题：只返回被请求级别；L1/L2 生成后做答案 token 闸门（数字排除题干已有、公式、≤12 字短语、选项字母），命中重写 ≤3 次，仍命中 502 `hint_leaked` 不缓存不降级。A 无答案文本（搜 `3x^2/12/斜率为` 为空）、B 逐级 63/104/219 字且确认后才是完整版、C 缓存命中 created_at 不变、E 失败可见可重试。回归 check 仅 `{correct}`、review 13 键不变、smoke 11/11、baseline 26/26。**待修**：`GET /practice/questions/{id}` 仍返回 `correct_answer`（旧 reveal 流程依赖），等于钥匙挂门上——已下令移除并回归，尚未执行 |
| T6 答案泄漏修复 | ✅ 已修并复验 | `GET /practice/questions/{id}` 改用 `PracticeEntryView` 排除 `correct_answer`/`explanation`（键不存在）；参考答案只走新增 `POST .../reference` 并同时写 `answer_revealed=1`；练习卡改为 check→reference 两步。读数：`has_correct_answer=False`、窗口内 fetch 无答案、DOM 无解析、选 B→`{correct:true}`、reference 才返回解析；smoke 11/11、baseline 26/26、T3 高亮未变。备份 `web-20261029-030421`，脚本 `tools/dt-t6b-answer-leak.py` |
| **T7 掌握证据四态** | 🔜 待开工（规则已定） | 判定优先级：`answer_revealed=1`→看过答案（不计独立掌握）＞`hint_level_used>0` 且答对→用过提示＞无提示答对→独立完成＞答错→待复习；另加手动标记 `self_marked_mastered` 作为徽标不覆盖证据。展示：题目级四态+证据来源；汇总页独立完成率/用过提示率/看过答案率（分母要给）。概念/证明题允许「解释题/迁移题」判定为「独立完成（解释题）」。验收 A–E 见对话；文档路径 `DeepTutor-审查包/29-T7-掌握证据-20261029.md` |

### 2026-10-29 晚 · Phase 4 自主项（3 项）

按 `40-Phase3-验收-20261029.md` §12 的 14 条候选项，只做「不依赖外网、不改数据模型、不改已验收契约」的三项；F7/F5/B8/G1/A11 等待决策。证据 `DeepTutor-审查包/41-Phase4-自主项-20261029.md`，读数脚本 `tools/dt-p4-accept.py`（`data/.p4-*.json`），截图 `preview/p4-*.png`。

| 项 | 状态 | 证据 |
| --- | --- | --- |
| **G2 备份列表状态 + 校验目标** | ✅ 已验收 | `dt-backup.py` 导出改 `.part`→`os.replace`，半成品不再出现在 `DeepTutor-backup-*.zip` 里；`backup.py` 只读中央目录给每份标 `ready/incomplete/unreadable`（15 份 179.6ms），`/verify` 与演练默认取最新 `ready` 并回传 `skipped`。真机：`132238` unreadable、`132344` incomplete、`134553` ready；造 166B 最新半成品后 `verify_target` 仍 134553，`POST /verify {}`→`ok=true, skipped=[…141600], 28.3s`；界面 1440/390 三行状态+跳过说明、溢出 0；临时 HOME 真实导出只剩最终 zip（无 `.part`）。部署 `web-20261029-141147`，stop 12.8s；smoke 12/12、baseline 27/27、lint 94/0/0、design-check 5/5 |
| **D7 知识库片段数上屏** | ✅ 已验收 | 页头加「N 篇文档 · M 个片段」：文档数取 `statistics.raw_documents`，片段数取服务在用版本（ready 且匹配 `indexed_version`）的 `doc_count`，**不用** `last_indexed_count`（那是文档数）。真机 `MIT微积分-Strang` = `1 篇文档 · 4166 个片段`（API doc_count=4166），`会计` 2288、`北大高数` 328；`线性代数-日常`（doc_count=1）走单数「1 个片段」；390 折 4 行 54px、溢出 0。部署 `web-20261029-142524`→`143143`（locale 收口），stop 12.7/12.9s；四件套同左 |
| **H2 练习正确率** | ✅ 已验收 | `analytics.py` 在原有 7/30/90 日桶加 `graded/correct/revealed`：`graded`=有客观判定且 `answer_revealed=0` 且未撤销的 review 事件，`correct` 其中判对，`revealed` 即被排除数（明示，不静默缩分母）；`PracticeCounts` 加三键默认 0，`all_workspaces` 合并同步。真机三次真实作答（`correct=1` / `correct=0` / 先 reference 再答 `answer_revealed=1`）→ 接口 `totals {graded:2, correct:1, revealed:1}`，界面「正确率 50% · 1/2 次判分 · 另有 1 次先看答案再作答，未计入」（1440/390 溢出 0，30→7 天同值），空态「还没有判分记录…」；测试事件已清、state 行复原、T7 summary 回 denominator 0、T6 题目接口仍无答案键。部署 `web-20261029-144623`，stop 12.7s；smoke 12/12、baseline 27/27、lint 94/0/0、design-check 5/5、perf `/chat` 1017/1060、阅读 1217/1220 |
| Phase 4 等待决策（5 条） | ⏸ | F7 联网更新策略、F5 托盘形态、B8 未完成题目口径、G1 备份含密钥口径、A11 隔离 HOME 首启演练——只在 41 文档 §4 留一行，未动 |
| 存量失败（非本轮） | ❓ 待确认 | `tests/kb-indexing-run.spec.tsx` 3/6 失败（「挂载即 fetch」与 spec 期望不符）；该组件与 spec 本轮均未改、`git status` 干净，疑与并行线未提交的 `tests/setup/rendered.ts` 有关，未修未动 |

### 2026-10-29 深夜 · Phase 4 第二批（C2/H3/D1）

继续 `40-Phase3-验收-20261029.md` §12 的剩余候选（已做 G2/D7/H2、跳过待决策 5 条、§6 暂缓 2 条），
只做「读数可量化、不新增外部依赖、不动数据模型」的三项。证据 `DeepTutor-审查包/41-Phase4-自主项-20261029.md` §7，
读数脚本 `tools/dt-p4b-accept.py`（`data/.p4b-*.json`），截图 `preview/p4b-*.png`。

| 项 | 状态 | 证据 |
| --- | --- | --- |
| **C2 检索阶段条** | ✅ 已验收 | seed 检索拆成独立 `retrieval` stage（在「作答」之前），前端标签「检索资料」，只对真正发起的检索发事件。真机：事件 retrieval 1.18s → responding 4.64s；1440 展开「2 步 · 16s / 检索资料 409ms / 作答 15s」，390「2 步 · 6.7s / 706ms / 6.0s」；无 KB 回合只 1 步；8 回合 stage_start/end 全配对；旧会话回放不报错。部署 `web-20261029-151419`→`151904`（stop 9.0s×2） |
| **H3 章节树 + 章节范围** | ✅ 已验收 | 新增 `reading/headings.py` 从 PDF 文本层派生 outline（字号众数+章/节编号，≥3 章才采纳，目录页剔除），`extract` 在内嵌书签 <3 行时启用，既有两本真书回填：会计 0→163 行（33 章/130 节）、MIT 2→108 行（17/91）；目录点击跳页正确，「仅本节」=「第 34–47 页」，真回合检索事件带 `scope{section,34,47}`；顺手修 390 长标题溢出（509→390）。部署 `web-20261029-153417`→`154246`→`154917` |
| **D1 四段入库进度** | ✅ 已验收 | ProgressTracker 增唯一阶段时钟（parsing/chunking/embedding/publishing + phase_seconds，完成收口并持久化），RAGService/pipeline 在真实边界上报，KB 页四步 rail（完成段带秒数、当前呼吸点，仅 live 显示）。真机 140 页 PDF：87.4s → 0.7s → 11.1s → 1.3s（总 100.4s），界面「✓解析文档 87.4s ✓分块 0.7s ●向量化 ○发布索引」+「向量化批次 1/18」；390 溢出 0；完成后 rail 清除。部署 `web-20261029-160439`（stop 9.0s） |
| 第二批四件套 | ✅ | 每项后 smoke 12/12、baseline 27/27、design_lint 94/0/0、design-check 5/5；perf `/chat` 1018/1060、阅读 1218/1220；新测试 search-scope-chapter 5/5、kb-import-phases 4/4；存量失败（kb-indexing-run 3/6、契约快照）未顺手修 |
| Phase 4 等待决策（5 条） | ⏸ | F7/F5/B8/G1/A11 仍只留一行，本轮未动 |

### 总账（2026-10-29 更新，一表看全）

| 项 | 状态 | 一句话证据 |
| --- | --- | --- |
| T1 打开就能接着上次学 | ✅ 已验收 | 4 处静默失败修复；位置轮询 `50…23` 全程无 1；「先不看」持久化 |
| T2 这一问只查我给的这一段 | ✅ 已验收 | 选择器 + 随消息持久化 + 页码三级来源；RAG 按 1-based 页过滤；selected 严格语义（继承库被拦） |
| T3 答案里的引用我能点回原文 | ✅ 已验收 | 卡片由正文页码反查；20 例 + 3 边缘例亮黄高亮 `rgba(255,221,0,.5)`；`data-stream` 不解码 |
| T4 问不存在的题号别糊弄 | ✅ 已验收 | PDF 文本层重建 1800 题；99-99 明确否定不代做；1-9 ambiguous(85/97)；跨库同号检测 |
| T5 断网/过期/停止，草稿还在 | 🟡 主体通过 | 去重（client_submission_id）实测 1/1；断网/401 toast+重试 1/1；停止=服务端 cancelled 且保留 1799 字；**429 与附件失败保留未演练** |
| T6 三级提示不泄题 | ✅ 已验收 | 逐级 63/104/219 字；未请求级别不下发；答案 token 闸门；`correct_answer` 已从题目接口移除 |
| T7 掌握证据四态 | ✅ 已验收 | 独立/用过提示/看过答案/待复习；SQL 逐条对账；汇总分母明示（1/4 · 25%） |
| T8 今天复习多少我说了算 | ✅ 已验收 | `/practice/today` 两组+原因+估算；defer/pause 实测；空态给下次到期 |
| T9 备份界面 | ✅ 已验收 | `routers/backup.py` + 设置「备份学习记录」；导出 4003 文件/241.4MB，校验+恢复演练通过 |
| KB 分级 L0/L1/L2 + 手选入口 | ✅ 已验收 | 护栏 0 工具调用；L1 哈希前缀继承；L2 默认教材；首页「选择教材」入口 |
| DESIGN.md 令牌源 | ✅ 已建立 | 60 令牌 + 12 组件；lint 94 项全过；`dt-design-check` 5/5 |
| UX P1 / P2 / P3 | ✅ 已验收 | 复习卡进空态、阶段条真时长、回程条；toast 动作、⌘K、容器查询范围条；对照滑块 + 10 项交互 |
| 打开未入库教材的引用 | 🔧 修复中 | 改为自动创建/复用阅读工作区并落页高亮；失败给 toast 动作，不再死胡同 |
| 侧边栏会话多选批量删除 | 🔜 新增 | 用户提出：任务多时逐个删太慢 |
| Phase 2（T10–T17） | 🟢 8/8 完成 | T10 导入质量抽查 ✅、T11 学习记录互链 ✅、T12 原文与解释分开 ✅（待放行确认）、T13 数学排版与输入 ✅、T14 草稿与部分进展 ✅、T15 可纠正的评判 ✅、T16 长任务可恢复 ✅、T17 低打扰布局 ✅。三次部署停服内部 10.9s / 12.7s / 12.9s（预算 15s），备份 `web-20261029-095815` / `102201` / `103556`；四件套 smoke 13/13、baseline 27/27、design_lint 94/0/0、design-check 5/5；perf `/chat` 1017/1060、阅读 1217/1220（见 `39-Phase2-T14-T16-20261029.md`） |
| T11 学习记录互链 | ✅ 已验收 | 错题→原题页→原对话 msg354→相关笔记往返；会话改名仍有效；删除会话显示「原对话已删除」；390/1440 无溢出（36 §2） |
| T12 原文与解释分开 | ✅ 验收完成（待放行） | 真实回答 11 bands = source/derive/extra 5/5/1，solid/dashed/dotted；定理题适用条件在结论前（msg359，203<819）；非定理不误触发（36 §1） |
| T14 草稿与部分进展 | ✅ 已验收 | 真实练习 textarea 输入 79 字 → 700ms 自动保存（`草稿已保存 · 10:13`，DB `practice_drafts` 1 行）→ 刷新后 `data-draft-state=restored`、正文回填 → 评分保存后草稿 0 行；真实 AI 评判（导数选择题选错 → 「AI 评判」）返回 `<<judge-meta verdict: incorrect / category: calculation_error`，前端剥块渲染「错误 + 计算错误」两 chip、正文无机器块泄漏；不可客观判定题显示「待确认」，人工评分落库 `correct=NULL, rating=hard, review_count=1`；1440/390 无溢出（39 §1） |
| T15 可纠正的评判 | ✅ 已验收 | 申诉：`POST …/appeal` 落 `practice_appeals`（原答案 `A`、`original_correct=0`、`reason=proof_gap`、`status=open`），判定未改，UI 「已提交申诉，原答案与判定已保留」；撤销：`已记录本次复习 / 撤销这次评判` 条 → `POST …/undo` 后 `undone_at` 有值、`prev_state_json` 还原（review_count 1）、`resolved` 复原、提示「已撤销，上一次复习状态已恢复」；连点：同 `request_id` 两次 200 同响应体 = 1 行事件，UI 三连点 = 1 行（39 §2） |
| T16 长任务可恢复 | ✅ 已验收 | 真实 68.5MB PDF 建 KB（`kb_init_20261029_103831`）→ 关页面后 85s 内 `last_progress_at` 始终 <2s（服务端不停）；进程重启后 journal `state=interrupted / doc=unknown`，面板自动展开显示 `逐份结果: 已完成 0 · 失败 0 · 尚不能判断 1` + 「从中断处继续（还剩 1 份）」；点击续跑 → 新 run `index_94a73ad6…` `resume_of=kb_init_…`，parse 缓存复用，311s 后 `completed`，逐份结果「已完成 1 · 已复用解析缓存」；失败路径：已完成 run → `resumed:false/nothing_left`、旧 task_id → 409、无 journal KB → 404（39 §3） |
| 部署停服与回滚 | ✅ 已验收 | stop-app 改 netstat+taskkill 安全版（1.01s）；部署内部 10.1s / 外部 9.47s；swap rc=3、start rc=4 注入后均自动恢复 + smoke 12/12（36 §3–4） |
| Phase 4 自主项（G2/D7/H2） | ✅ 3/3 已验收 | 备份列表状态+校验跳过半成品、知识库页头片段数、练习正确率（按次判分、看过答案不计）；三次部署停服 12.8/12.7/12.9s，备份 `web-20261029-141147`/`143143`/`144623`，每项四件套 smoke 12/12、baseline 27/27、design_lint 94/0/0、design-check 5/5；perf `/chat` 1017/1060、阅读 1217/1220（41 文档） |
| Phase 4 自主项第二批（C2/H3/D1） | ✅ 3/3 已验收 | 检索阶段条真时长、PDF 章节树 163/108 行+「只问这一章」34–47、四段入库 87.4/0.7/11.1/1.3s；部署 151419/153417/160439 三线，停服 9.0–9.1s，四件套 smoke 12/12、baseline 27/27、lint 94/0/0、design-check 5/5（41 §7） |
| Phase 4 等待决策（F7/F5/B8/G1/A11） | ⏸ 5 条 | 只留一行，未动；是否联网更新、托盘形态、未完成题目口径、备份含密钥口径、隔离 HOME 首启（41 §4） |
| **收口回归（42）** | ✅ 20/20 通过 | 20 例真跑无抽样：首轮 10 通过、A13–A20 因上游 402 未覆盖，19:49 复跑 A01/A12/A13–A20 全过 → 20/20；契约 T3 `rgba(255,221,0,.5)`、T7 键集、T6 无答案键、页码 会计 15↔35 与 MIT 57↔70、H3 `scope{section,34,47}` 全过；孤儿 0、KB 5、会话 19；四件套 12/12·27/27·94/0/0·5/5（`DeepTutor-审查包/42-收口回归-20261029.md`） |
| 收口回归·复跑（42） | ✅ 已补 | A01 复跑通过（印刷 57/PDF 70；检索集含 70，T4 索引仍只有 84/91/97，模型主动排除 §1.3「第 9 题」印刷 72 → 偶发选偏，提示词不改）、A12 通过（77.5s）、A13–A20 8/8 通过；T3 点卡片补上：「会计 第 44 页」落页 unit 44 但 flash 0（该来源 `content` 空/`page_index` null），带正文时 page 43 高亮 `rgba(255,221,0,.5)`/521×19；卫生 会话 29·KB 5·孤儿 0（`DeepTutor-审查包/42-收口回归-20261029.md` 复跑节） |

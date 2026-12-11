# TARN (Sdeeptutor) R74–R77 架构大扫除与内测突围总规

> **制定日期**：2026-11-22  
> **基准分支**：`refactor/r74-phase1-architecture-cleanup`（基于 `origin/main` `c786890`）  
> **上游依据**：完整产品/竞品/粘性审计（`sdeeptutor_product_audit.md`）与 10 轮 `/grill-me` 决策锁定。  
> **核心原则**：先清架构债再发内测包；以**真实学生 7 日 / 14 日主动留存**作为商业化与重基建（自建云同步、原生移动端 App）的硬前提。

---

## 1. 战略定位与锁定决策（Q1–Q10 + 双语强约束）

| 维度 | 锁定决策 | 工程红线 / 非目标 |
|---|---|---|
| **Q1 产品目标** | 独立面向**大学生期末 / 考研人群**公开产品；先做 **50–200 人小规模真实学生内测**，跑出 D7/D14 留存再考虑商业化。 | 内测期不做复杂订阅计费、不投入重运营。 |
| **Q2 学科边界** | **全学科通用考试/课程备考**（理工数理化 + 经管/法学/医学/人文并重）：任意 PDF 讲义 + 网课视频 → 沉浸式研读 + 主动检索卡片。 | 理工用确定性验算（Math-Verify / SymPy / 沙箱），文科/医法用证据锚定 + 反例/法条/病机辨析 + 检索卡。 |
| **Q3 移动闭环** | 两步走：内测期将 `TARN Pocket` 升级为**支持离线的 PWA**（Wi-Fi 下预缓存未来 3 天待复习卡片 + 音频，地铁/无网可刷，回网自动同步）+ **WebDAV（坚果云等）同步** + **飞书/Bark/微信轻量到期提醒**；留存跑通后再投入自建云端与原生 App。 | 内测期**不自建重云同步服务器**、**不提前开 React Native / Flutter / 原生客户端坑**。 |
| **Q4 首启体验与成本** | **内测期零服务器账单**：国内**单 Key 一键接入向导**（1 把硅基流动 SiliconFlow 或智谱 Zhipu Key 通吃 LLM + Vision + Embedding）+ **离线 3 分钟双学科体验包**（理工 + 经管/人文各一节）；彻底移除默认 `kilo_free` 依赖。 | 不做自费代理中转池；首次启动 3 分钟内必须跑通首张卡片复习闭环。 |
| **Q5 信息架构（IA）瘦身** | 默认侧栏从 19 个入口硬收敛为 **3 个学习主阶段**：`研读与答疑`、`复习与刷题`、`掌握图谱`；`公考`、`考研看板`、`Co-Writer`、`AI写书`、`My Agents`、`MCP/CLI`、`/learning/lab`、`Whisper` 全部移入默认关闭的「实验室 / 扩展」开关。 | 不再在默认主导航暴露工具箱/科研/垂直赛道入口；所有旧路由仍保留可直达兼容。 |
| **语言约束（强收敛）** | **语言完全收敛为中英双语（`en` / `zh`）**，其余 9 语种（`de/fr/ja/ko/pl/pt/tr/uk/vi`）全面下线删除。 | 任何新文案/设置项/响应语言/桌面菜单仅允许 `en` 与 `zh`，CI 严格门禁 100% 对齐。 |
| **Q6 视频网课工作台** | 重投入打造 BibiGPT 级多平台网课工作台，采用**混合架构**：① B 站 / YouTube / 本地 MP4 优先提取官方字幕或按需 `faster-whisper`/云 ASR 转写并切块入 RAG 索引；② 百度/夸克网盘、中国大学 MOOC 等登录态平台采用 **Electron 内嵌浏览器标签页音频实时转写 + 一键截黑板公式入库 + 概念图谱 + FSRS 卡片**。 | **不做**易失效且高风控的网盘/MOOC 逆向视频流爬取。 |
| **Q7 资产与游戏化收敛** | 240 张游戏化 PNG 全部无损感官压缩为 WebP 并按需加载；主线仅保留**胜任感驱动反馈**（4 态掌握证据、Pre→Post 增量、连击护盾、AI 伙伴田野笔记/反例本、1–2 个轻量微交互）；养池塘/明信片/开宝箱/护照等重娱乐模块移至默认关闭的「伙伴趣味模式」。 | 严禁主界面堆叠重度养成弹窗干扰学习心流；静态包体积持续受控。 |
| **Q8 架构清理优先级** | **先清理架构债，再打内测安装包**：彻底移除遗留 `deeptutor-home/` 壳与 30 个猴子补丁、拆解后端 4 大巨石文件、抽离 `deeptutor/tarn_core/` 边界。 | 未过架构与性能门禁前不发对外内测包。 |
| **Q9 留存度量** | **本地轻量漏斗埋点**（首启→导资料→首卡→次日/7日回访）+ **一键脱敏导出「内测体检包」**（仅统计事件与性能指标，严禁包含对话或文档正文）+ 深度跟踪 15–20 名种子用户。 | 默认零静默遥测上报，所有导出须用户手动触发且可预览。 |
| **Q10 推进节奏** | 按 R74 → R75 → R76 → R77 四个阶段滚动推进，R74（Phase 1 架构大扫除）优先落地并过全量门禁。 | 每阶段独立验收，不跨阶段堆未验证代码。 |

---

## 2. Phase 1（R74）：架构大扫除与双语收敛 — 已完成基线

分支：`refactor/r74-phase1-architecture-cleanup`

| 批次 | 提交内容 | 核心成果与验收数据 |
|---|---|---|
| **P1.1** | 彻底退役 `deeptutor-home/` 遗留壳并统一桌面端到 `dt-src/apps/desktop` | 删除 169 个历史文件（`-32,977` 行），清除 30 个猴子补丁；`dt-src/apps/desktop` 测试 45/45 通过，后端桌面守护与就绪探针测试 4/4 通过。 |
| **P1.2** | 全栈语言硬收敛为中英双语（`en` / `zh`） | 删除 9 个语种目录与冗余测试（`-100,718` 行）；统一前后端/桌面端 `en`/`zh` 枚举与回退逻辑，重建 `router_index.json`（64 routers / 910 routes）与 OpenAPI/TS 契约；`i18n:check` 6703/6703 100% 严格对齐。 |
| **P1.3** | 240 张游戏化 PNG 批量压缩为 WebP | 体积从 **276.22 MB → 6.92 MB（减少 269.30 MB / -97.5%）**；更新 `gamification-assets.ts`（优先 `.webp` 兼容回退 `.png`）与清单生成器；`test:node` 1424/1424 通过。 |
| **P1.4** | 建立 `deeptutor/tarn_core/` 内核边界 + 拆解 4 大后端巨石（21,343 行） | ① 新建 `deeptutor/tarn_core/`（`memory`/`pedagogy`/`verification`/`harvest`/`manifest`/`_facade`）并写入 `.importlinter` `no-api-backimports` 约束；② 拆解 `growth_engine`（4,663L→7 模块）、`closed_loop_engine`（7,156L→8 模块）、`api/routers/practice`（4,076L→6 模块）、`api/routers/knowledge`（5,448L→7 模块，并修复无 `data/` 目录冷启动导入报错），单文件上限 `<1,900` 行；③ `FacadeModule` 透传 monkeypatch 且 FastAPI `>=0.130` 路由扁平注册；④ 新增 `tests/services/test_tarn_core_boundary.py`，25 套后端测试 **438/438 全部通过**，`contracts:check` 零漂移。 |

---

## 3. Phase 2（R75）：3 分钟首启、3 阶段主导航与内测漏斗

> **目标**：让零技术背景的大学生下载安装包后，**3 分钟内完成「选国内 Key 或进 3 分钟离线体验包 → 研读首份资料/切卡片 → 完成首次检索反馈」**，并具备内测留存可观测性。

### 3.1 默认 3 阶段信息架构（IA Slim-down）
- **主导航收敛为 3 项**（桌面侧栏 + 移动底栏统一）：
  1. **研读与答疑**（`/knowledge` + 沉浸式阅读器/批注/视频工作台入口 + 伴读反剧透对话）
  2. **复习与刷题**（`/practice`：Anki V3 双池今日任务、3 秒微检、错题本、6 层验算/证据对照）
  3. **掌握图谱**（`/learning`：课程地图、4 态掌握度热图、Pre→Post 增量报告、薄弱点一键补漏）
- **实验室 / 扩展开关（默认 OFF）**：
  - 设置页提供「扩展工作台（Labs）」独立开关，开启后才在导航显示：`公考专区`、`考研看板`、`Co-Writer`、`AI 写书`、`My Agents`、`MCP / CLI`、`/learning/lab`、`Whisper 高级配置`。
  - 所有既有 URL 路由保持可访问（防老用户书签失效），但主导航零视觉噪声。
- **游戏化主副分离**：
  - **主线常驻**：4 态掌握证据徽章、Pre→Post 增益条、连击护盾、AI 伙伴田野笔记/反例本、完成单轮复习的轻量微动效。
  - **默认关闭（「伙伴趣味模式」开关）**：池塘养成、明信片收集、宝箱抽取、世界护照等娱乐化面板；仅在开启开关时才按需拉取对应 WebP 资产。

### 3.2 国内单 Key 一键接入与离线 3 分钟体验包
- **单 Key 向导（BYOK Zero-Server）**：
  - 默认首屏提供两个国内零门槛预设卡片：**硅基流动（SiliconFlow）** 与 **智谱清言开放平台（Zhipu BigModel）**，支持「一把 Key 自动填充 Chat + Vision + Embedding 三个槽位」并一键测活（附 15 秒图文获取 Key 指引）。
  - 彻底移除默认 `kilo_free` 依赖（保留在「自定义 OpenAI 兼容端点」高级选项内，不作为首启推荐项）。
- **离线 3 分钟双学科体验包（免 Key 立即可玩）**：
  - 内置 2 套本地预计算体验包（零网络、零 API 消耗）：
    - **理工样例**：《微积分 / 线代核心定理 3 分钟演练》（含 PDF 摘录、防剧透三步提示、SymPy 确定性验算、FSRS 复习卡）。
    - **通用/经管法样例**：《微观经济学 / 民法典核心辨析 3 分钟演练》（含原文证据高亮定位、反例辨析题、FSRS 主动检索卡）。

### 3.3 本地轻量漏斗埋点与「内测体检包」导出
- **本地 SQLite 事件表 `beta_funnel_events`**（严格仅记录事件类型、脱敏时间戳、耗时毫秒、错误码，**绝不落盘聊天文本、题目正文、PDF 内容或文件名**）：
  - `app_first_launch` → `onboarding_mode_selected (sample|byok)` → `key_verified` → `first_material_imported` → `first_card_created` → `first_review_completed` → `day_n_active (D1/D3/D7/D14)` → `pocket_sync_completed`。
- **一键脱敏导出**：设置页提供「导出内测体检包（JSON）」，导出前在弹窗完整明文展示脱敏 JSON 供用户审核，再保存到本地发给内测群。

### 3.4 Phase 2 验收门禁
- 新用户从冷启动到完成首张卡片复习耗时 `< 180 秒`（离线体验包模式 `< 60 秒`）。
- 默认侧栏顶级菜单项严格 `<= 3`（加底部设置入口）；`design:check`、`i18n:check`、`typecheck`、`test:node`、`build`、`perf:check` 全绿。

---

## 4. Phase 3（R76）：移动端留存闭环（离线 PWA Pocket + WebDAV + 提醒）

> **目标**：把 TARN 的核心壁垒（FSRS-5 记忆调度）从“仅限宿舍电脑前”解放到“地铁/食堂/睡前碎片时间”，零自建服务器成本跑通日活闭环。

### 4.1 离线优先 PWA 版 `TARN Pocket`
- 强化 `deeptutor/services/practice/pocket_server.py` 与前端 Pocket 视图：
  - 注册 **Service Worker**（静态资源 App Shell 缓存）+ **IndexedDB 本地复习库**。
  - **Wi-Fi 自动预拉取（3-Day Prefetch）**：在局域网或 WebDAV 连通时，自动拉取未来 72 小时到期卡片、关联题图（WebP）与可选语音朗读音频，支持完全无网刷卡与评分（Again/Hard/Good/Easy）。
  - **幂等冲突合并回写**：回到桌面 Wi-Fi 或触发 WebDAV 同步时，基于 `(card_id, review_log_uuid, reviewed_at_utc)` 幂等重放 FSRS 日志，保证手机/电脑交替复习零丢记录。

### 4.2 WebDAV（坚果云 / Alist / Nextcloud）轻量跨端同步
- 在 `deeptutor/services/practice/ecosystem_sync.py` 扩展标准 WebDAV 同步适配器：
  - 以紧凑加密/校验快照包（`tarn-sync-v1.json.gz` + 增量 review log）同步学习进度、卡片与错题本；大型 PDF 仅同步元信息与摘录卡片（可选同步原文件），兼容坚果云免费版流量额度。
  - 每次同步前本地保留最近 5 份滚动备份，失败一键回滚。

### 4.3 轻量外部到期提醒（飞书 / Bark / 微信 Webhook）
- 桌面常驻守护进程或系统定时任务在用户设定时段（如每天 08:30 / 21:00）检查 `due_count > 0`：
  - 支持 **Bark（iOS 原生推送）**、**飞书自定义机器人 Webhook**、**Server酱 / 企业微信 Webhook**；
  - 推送文案仅含「今日待复习 X 张（预计 Y 分钟）+ 打开 Pocket 链接」，零隐私泄露。

### 4.4 Phase 3 验收门禁
- 断网（飞行模式）下打开手机主屏 PWA 可连续完成 >= 20 张离线卡片复习；恢复网络后 10 秒内自动同步回桌面端且 FSRS Stability/Difficulty 数值完全一致。

---

## 5. Phase 4（R77）：BibiGPT 级多平台网课工作台（混合架构）

> **目标**：打通大学生第二大高频学习输入（网课视频），让看网课不再“看完就忘”，实现「看课 → 提炼概念图谱 → 截取黑板/公式 → 一键生成 FSRS 复习卡」。

### 5.1 通道 A：开放源与本地视频直入 RAG（B 站 / YouTube / 本地 MP4）
- 扩展 `deeptutor/video_learning/` 与 `tarn_core/harvest.py`：
  - **字幕优先**：B 站 / YouTube 优先拉取官方/CC 字幕并带精确时间戳对齐；无字幕或本地 MP4/MKV 走按需 `faster-whisper`（本地 CPU/GPU）或用户单 Key 对应的云端 ASR（硅基流动 SenseVoice / Whisper）。
  - **结构化章节与时间戳 RAG**：按语义段落切分，输出带 `[mm:ss]` 锚点的章节摘要、思维导图节点与可跳转原文块，直接纳入当前课程知识库参与问答检索。

### 5.2 通道 B：Electron 内嵌浏览器实时伴学（百度/夸克网盘、中国大学 MOOC 等登录态平台）
- 在 `dt-src/apps/desktop/` 增加受控学习浏览器面板（WebContentsView / BrowserView）：
  - **合法合规边界**：用户在内嵌窗口正常登录自己的网盘或 MOOC 账号播放视频，**完全不抓包、不破解、不下载加密视频流**。
  - **标签页音频实时捕获 + 流式转写**：通过 Electron DesktopCapturer / WebAudio 采集当前标签页音频流，按 15–30 秒滑动窗口送入本地或云端 ASR，右侧实时滚动双语/中文字幕与重点提炼。
  - **一键「截黑板入库」**：快捷键（如 `Ctrl+Shift+S`）捕获当前播放帧 + 当前 30 秒语音上下文 → 调 Vision 模型解析公式/板书/PPT 图表 → 挂载到当前章节笔记并一键生成 1–3 张带截图溯源的 FSRS 主动检索卡。

### 5.3 Phase 4 验收门禁
- 60 分钟 B 站课程视频在字幕模式下 `< 20 秒` 完成章节摘要 + 概念图谱 + 首轮 10 张高质量复习卡生成；
- 登录态网课（MOOC / 网盘）播放时可稳定实现标签页音频实时字幕、一键截黑板公式识别并无感写入 FSRS 复习队列。

---

## 6. 50–200 人内测验证与商业化决策闸门

| 指标 | 内测观察窗口 | 通过线（启动商业化与云同步） | 未达标处置 |
|---|---|---|---|
| **首启激活率**（安装 → 完成首张卡片复习） | 安装后 24 小时 | `>= 60%` | 优化单 Key 向导与离线体验包，不推新功能 |
| **D7 主动留存**（第 7 天完成至少 1 轮复习或研读） | 注册后第 7 天 | `>= 25%` | 重点回访 15–20 名种子用户排查遗忘/提醒断点 |
| **D14 主动留存** | 注册后第 14 天 | `>= 18%` | 若仅桌面留存低而移动端高，优先加码 Pocket 体验 |
| **跨学科均衡度**（非纯理工用户占比） | 内测全周期 | `>= 35%` | 强化文科/法医经管阅读批注→检索卡工作流 |
| **单用户月 API 成本（BYOK）** | 30 天估算 | `<= ¥15/月` | 调优分级模型路由（轻任务走小模型 + 缓存命中） |

---

## 7. 双 Agent 协同边界与强制验收门禁

为避免前后端互相踩踏，后续 R75–R77 开发严格遵守边界划分：

- **Core / Backend 域**（`dt-src/deeptutor/tarn_core/`、`dt-src/deeptutor/services/`、`dt-src/deeptutor/api/`、`dt-src/tests/`）：
  - 严禁向 `deeptutor/tarn_core/` 引入任何 `deeptutor.api` 反向依赖；
  - 新增模块单文件严格 `< 1,500` 行；
  - 每次修改路由必须执行 `python scripts/build_router_index.py`（并清理临时 `dt-src/data/`）与 `npm run contracts:check`。
- **Web / Desktop 域**（`dt-src/web/`、`dt-src/apps/desktop/`）：
  - 所有新文案仅维护 `en` 与 `zh` 两套键并过 `npm run i18n:check`（100% 严格对齐）；
  - 任何前端 PR 必过：`npm run check:fast` + `npm run build` + `npm run perf:check`；
  - 桌面端改动必过：`dt-src/apps/desktop` 下 `npm test`。
- **安全与仓库红线**：
  - 严禁提交 `data/`、`model_catalog.json`、`auth.json`、`users.json`、`.env`、`*.sqlite3`、`backups/` 等运行时或敏感数据；
  - 严禁向公开上游 `HKUDS/DeepTutor` 推送代码，仅允许操作私有仓库 `origin`（`ojos0885/Sdeeptutor`）。

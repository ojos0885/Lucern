---
name: deeptutor-milestone-audit
description: Mandatory post-milestone deep evaluation standard combining 4-track code-level red-team auditing, real user pain-point benchmarking, AI authenticity checks, UX/IA bloat triage, security/sync verification, and actionable remediation planning. Run after completing every major development phase or before starting the next milestone.
---

# Post-Milestone Deep Evaluation Standard（大阶段开发后极致深度评估规程）

本技能是仓库根规则 [post-milestone-audit.md](../../../../.agents/rules/post-milestone-audit.md) 的唯一标准执行手册。每当完成一个大阶段开发（Milestone / 多轮冲刺合入 / 新子系统上线 / 发布候选前），必须严格按本规程执行全面深度评估，防止功能堆砌、断链空转、安全回归与脱离真实用户痛点。

---

## 一、评估立场与总原则

1. **强制切换视角**：放下开发者滤镜，切换为 **“考前高压状态下的苛刻真实学习者 + 首席安全与架构红队审计官”**。
2. **源码是唯一真相**：严禁以 README、设计文档、注释、Commit 说明或“单测全绿”作为功能真正落地的证据。每一条正面优势与负面缺陷，必须给出**精确的仓库相对路径、符号名与行号**。
3. **先查真实痛点，再评技术价值**：所有评估必须结合当期外部竞品真实用户吐槽与学习科学实证（通过联网检索核实，不得凭过时印象闭门评价）。
4. **不怕暴露问题，只怕找不到问题**：把隐患、假落地、静默降级、概念冗余和自欺式 Benchmark 彻底扒干净，才是对产品极致负责。

---

## 二、四路并行源码审计规程（必须全覆盖）

执行大阶段评估时，须按以下 4 条独立审计线并行（或分阶段全量）穿透当前最新主干代码：

### Track 1：AI 智能化、RAG、记忆、FSRS 与 LLM 成本/延迟审计
逐行核查后端智能引擎与生产调用链（`deeptutor/tarn_core/`、`services/rag/`、`agents/`、`capabilities/`、`learning/`、`services/practice/`、`services/memory/`、`services/partners/`、`services/llm/`、`services/session/turns/executor.py`）：
- [ ] **A / B / C 级真伪分级**：将每项核心 AI 功能明确判级为：
  - **(A) 真算法/工程壁垒**（有实质算法/系统护城河且在默认主路径真实生效）；
  - **(B) 实用 LLM 封装**（有效但存在成本、延迟、提示词或边界短板）；
  - **(C) 空壳 / 断链 / 营销包装**（生产未传参、规则冒充智能、与主链路脱节或死代码）。
- [ ] **主链路断链排查**：核查 FSRS 权重维度与调度引擎默认值是否一致、记忆检索是否真实传入 embedding/reranker、FTS5/词法索引是否真正支持中文无空格分词、认识论隔离标签是否真正注入 LLM Prompt、Abstention 拒答是否仅硬编码支持单一旧模型。
- [ ] **隐藏调用风暴与延迟审计**：完整追踪单次普通问答与单次解题在 `executor.py` 中实际触发的**全部同步+异步 LLM 调用次数**（含参考解、改写、防剧透、自动制卡、标题生成、判题），核算 BYOK 真实月成本。
- [ ] **本地模型（Ollama / LM Studio）实况检查**：检查 `num_ctx` 是否在请求中真实发送、本地模型原生 tool calling 是否可用（不会导致 PageIndex/AgentLoop 崩溃）、后台并发任务是否会饿死单槽本地 GPU。
- [ ] **确定性验算覆盖度**：核查数学/代码判题是否优先走 SymPy / `math_verify` / 隔离沙箱，是否存在绕过确定性验算纯靠 LLM 心算的接口，或硬编码玩具答案的伪回退。
- [ ] **记忆孤岛计数**：盘点全仓独立记忆存储数量，检查阅读、刷题、掌握路径与对话是否真正共享统一学习者认知模型。

### Track 2：用户体验（UX）、信息架构（IA）、首日冷启动与品牌审计
逐行核查前端与多端交互源码（`dt-src/web/app/`、`components/sidebar/`、`components/layout/`、`components/reading/`、`components/chat/`、`features/settings/`、`locales/`、`dt-src/apps/`、`apps/`）：
- [ ] **规模与熵增定量盘点**：统计最新 Next.js 路由数（活跃 vs 重定向）、API 路由与端点数、`locales` 文案键数、核心设置分区数与容器概念数，与上一阶段基线对比。
- [ ] **分钟级首日冷启动与极简模型接入走查**：模拟全新用户清空本地存储后从安装/登录到接入云端 API Key 并发出第 1 条带溯源提问的全流程：
  - 验证初始接入 **≤ 3 步、≤ 30 秒**（选厂商或粘贴 Key 自动识别 → 填 Key → 一键测活生效并自动配齐对话/识图/向量）；
  - 验证 `Base URL / 模型覆写 / 分任务槽位 / 语音与生图` 默认折叠在高级选项，模型设置一级导航已收敛（禁止平铺 10+ 碎片子页），默认推荐模型为当期有效旗舰；
  - 检查弹窗竞态、首屏堆叠层数、重复卡片与设置草稿冲突（禁止出现 `409 pending_draft` 阻断首启）。
- [ ] **全设置页易用性与“人话度”走查（对标 Linear / Cursor / Raycast）**：逐页点开设置侧栏每一项实测：
  - 验证侧栏核心项严格 **名副其实**（例如点进“常规与外观”能直接切换深/浅主题与字体，点进“AI 模型与算力”能直接填 Key 与一键探测 Ollama，不再货不对板或让人在 20+ 个折叠子页里捉迷藏）；
  - 验证设置页 **0 伴侣风格切换弹窗（`partner`）、0 XP 等级锁音色包（`getCachedGrowthOverview`）、0 已剥离模块参数（如 `math_animator`）、0 残留考公/考研搜索词**；
  - 验证保存心智统一（消除“保存草稿却不生效”的三按钮割裂栏与 `409 pending_draft` 报错）；
  - 验证非开发者默认路径中不直抛后端底层黑话（如 `L2/L3 budget`、`overlap_ratio`、`Apache Tika container`、`CORS / cookie_samesite`、`stage_budgets` 等全部收敛进默认折叠的高级/开发者区）。
- [ ] **已剥离功能物理清零核查**：全仓扫描个人资料页（`profile/page.tsx`）、头像器（`UserAvatar.tsx`）、设置页（`Appearance/Sound/Capabilities`）、系统 Prompt（`agentic_chat.yaml` 等）及同步/路由文件，确认 **0 处已剥离伴学伙伴角色（苏禾/林屿/Vesper/阿奇/墨盏）、0 处萌宠/XP/成就/等级锁/`GROWTH_HOME` 成长残留、0 处面向用户的旧品牌名 `DeepTutor`、0 处回流的自由画布白板脑图及死字段**。
- [ ] **回答输出文字排版、字体栈与导师文风实机审查（对标 Claude / Perplexity / Craft）**：
  - **字体与语言标记**：核查 `<html lang>` 随界面语言动态同步（中文下为 `zh-CN`）；在 Windows 实机截图中检验中文正文与衬线模式**不退回发糊的 `Microsoft YaHei` 或锯齿 `SimSun`**，且具备中英混排呼吸感与数字表格 `tabular-nums`；
  - **黄金行宽与去装饰噪音**：核查聊天正文收束在 **`700–760px`（约 34–42 汉字）**；检查是否存在冗余 `h2` 顶线、彩色数字泡泡序号、沉重常驻公式外框与底部占位复制条、或暴力字符数拆段破坏语境；核查 **KaTeX 零首帧源码闪跳**与流式平滑输出；
  - **行内引用微胶囊与推理阶段清单**：验证教材/论文引用渲染为紧凑行内微标（hover 预览原文、点击直跳页码，而非长括号 `（书名，PDF物理页 N）` 打断正文）；验证长推理思考链自动呈现简约阶段进度清单且不泄露内部规则黑话；
  - **真模型输出文风盲测**：抽检真实活模型对教材精读、数理推导与概念解释的回答文本，评估是否达到「结论先行 → 直觉搭桥 → 严密推导 → 克制使用 `[!KEY]`/`[!TIP]`/`[!WARN]` 高亮」的出版级导师文风，严惩保留机械“法务/审计免责声明腔”。
- [ ] **桌面首启视觉与主题一致性审查**：核查 Windows 桌面端纯白无黑框启动卡、白色 Lucern 主图标一致性，以及主窗口标题栏是否随软件内深/浅主题实时同步。
- [ ] **概念图/脑图闭环真伪审查**：确认绝未复活重型自由手排画布（`SpatialMindMapStudio`）；若已升级轻量化「学情热力可溯源概念图」，实测自动布局、100% 页码回跳、真实 FSRS-6 保留率与错因热力染色（非静态 Mock）、薄弱节点一键定向抽背及 Mermaid/Obsidian 导出。
- [ ] **Split-Brain IA 核查**：核对左侧栏、顶栏面包屑、命令面板（`⌘K`）与账户菜单是否读取同一单一导航源，是否存在废弃双壳代码、隐藏功能泄漏或死链路由。
- [ ] **旗舰阅读/创作工作台体感审计**：统计顶栏与工具条直接暴露按钮总数、多列并发时的视口宽度分配（1440px / 1280px / 移动端），排查浮层遮挡输入框、自动弹窗抢屏、撞车图标、无 UI 开关的隐形快捷键。
- [ ] **全栈品牌与文案一致性审计**：全仓统计品牌字面量在 `locales/`、登录页、桌面安装器/闪屏/关闭窗、PWA 与插件中的一致性，排查向普通用户泄漏底层技术黑话（如 `HWM`/`Lamport`）的问题。

### Track 3：安全边界、多端同步可靠性、多平台完成度与工程债务审计
逐行核查安全中间件、认证、同步、导出、多端壳与工程配置（`api/local_origin_guard.py`、`routers/auth.py`、`services/auth.py`、`routers/sync_engine.py`、`services/deterministic_sync.py`、`webdav_sync.py`、`co_writer/`、`dt-src/apps/*`、`apps/*`、`pyproject.toml`）：
- [ ] **安全红线穿透**：
  - LAN 伴侣鉴权是否采用严格白名单而非易漏黑名单；`require_admin` 是否显式拒绝伴侣令牌；
  - 容器环境是否自动豁免鉴权；
  - 禁用/删除/改密用户是否立即失效旧登录与存量 JWT；登录限流与 `bcrypt` >72 字节密码校验是否完备；
  - 内联文件返回（attachments/outputs/workspace）是否全部带 `CSP: sandbox` + `X-Content-Type-Options: nosniff`；Markdown 渲染是否用 AST 级 sanitize；WASM/Pyodide 是否运行于独立不透明源沙箱而非同源 Worker；
  - 全部出站请求（WebDAV/外部包/Webhook/Cloudflare Proxy）是否执行 DNS 解析公网 IP 校验并禁用/重验重定向；OAuth 是否盲信 `X-Forwarded-*`；解压是否防 Gzip/ZIP 炸弹；桌面端录屏/权限授权是否作用域过宽；500 错误是否泄漏堆栈；是否仍残留停维护高危依赖（如 `python-jose`）。
- [ ] **同步引擎零丢数据审计**：检查导出与导入批上限是否自洽、分页游标是否为页尾单调序列而非全表 `MAX`、LWW 是否防 `0` 绕过与时钟投毒、FSRS revlog 是否按稳定 `sync_key` 重算状态且在 `commit` 后才 `ack`、WebDAV/PWA 双向同步是否在 Pull 失败时阻断 Push、是否含 `ETag/If-Match` 与删除墓碑、加密是否不阻塞事件循环。
- [ ] **多平台与导出真实可用性审计**：核实 Word OMML / Overleaf / Clipper / Pocket / Desktop / iPad / Obsidian / Zotero 所需依赖是否全部写入标准安装清单、端口发现是否兼容桌面动态端口、是否存在不可运行的原型壳或“静默降级却伪报成功”的假落地。
- [ ] **工程债务定量扫描**：统计 `except Exception` 总数与完全静默吞错数、>1,500 行巨石文件清单、重复架构与重复依赖、以及 `pyproject.toml` 中 Ruff/MyPy/Bandit 门禁是否被削弱。

### Track 4：演进守约核查与 Benchmark 真伪审计
- [ ] **对比历史总规与战略门禁**：核查本阶段是否违背前期立下的聚焦/瘦身/真实内测前置门禁。
- [ ] **揭穿一切虚假 Benchmark**：逐一打开本阶段新增或引用的全部 benchmark/eval 文件，核验输入数据集是否为真实文档/真实场景、是否调用真实 LLM、是否用硬编码 mock 或内存玩具数据换取绿灯。
- [ ] **Data-in 真实语料与 OOD 反过拟合核验**（完整规程见全局技能 `adversarial-eval-corpus`）：
  - 核查本阶段关键解析/检索/撤稿/安全修复是否经受了**全量未切片野生文档**、**规模阈值压测**（如 >40 条书目、>200k 字符、>20 MB 边界）、**硬阴性对照**（元研究/EoC/勘误/引用撤稿文献的干净论文）与**多态底层载体**（PDF `3 Tr`、DOCX 白字/批注、XLSX `veryHidden`、PPTX 画布外、多编码无 BOM、Fake-IP SSRF）的无 Mock 实机探针；
  - 核查回归集是否包含**零重叠 Holdout / OOD 偏移样本**，防止“换个措辞、出版商或编码就再次穿透”。
- [ ] **真实用户证据盘点**：核实当前仓库与交付物中是否拥有真实用户留存、激活、延迟、费用与学习效果证据。

---

## 三、外部竞品与学习科学强制检索规程

在给出最终评价与整改方案前，**必须检索当期最新外部资料**（严禁仅依赖历史记忆）：
1. **竞品真实用户痛点**：检索国内外核心竞品（如 NotebookLM、ChatGPT Study Mode、Claude、Anki FSRS、RemNote、Heptabase、MarginNote、LiquidText、SciSpace、Elicit、Zotero、腾讯 ima、Kimi、ReadPaper、豆包爱学等）在 Reddit、知乎、小红书、G2 等社区的最新真实吐槽与高赞工作流。
2. **学习科学最新实证**：检索必要难度（Desirable Difficulties）、能力幻觉（Illusion of Competence）、认知负荷理论（Cognitive Load Theory）、选择悖论、苏格拉底 AI 辅导效果与 FSRS 最新研究，作为产品取舍与整改方案的科学依据。

---

## 四、评估报告必答 9 大模块（缺一不可）

每次评估必须归档为 `docs/audits/YYYY-MM-DD-<milestone>-audit.md`，并严格覆盖以下 9 个必答模块：

1. **项目全景梳理**：体量指标、架构图、本阶段相对上阶段的净增/净减变化与演进偏差。
2. **竞品对比与优势校验**：对比竞品矩阵，回答 **“有什么真优势？站在真实用户痛点看，优势够不够大？哪些短板正在抵消优势？”**
3. **智能化真伪评估**：回答 **“功能够不够智能？”**——输出 A/B/C 级真伪表，点名全部断链、空转、隐藏调用风暴与本地模型瓶颈。
4. **用户体感与舒适度评估**：回答 **“用户用着舒不舒服？”**——完整还原真实用户前 15 分钟体验路径（安装 → 冷启 → 首屏 → 核心研读/复习），逐条列举摩擦点。
5. **全功能三维度红黄绿审计表**：回答 **“搭载的功能有没有必要、有没有用、好不好用？”**——对每个模块给出 1–5 星评分及明确处置决策：**【核心保留强化】 / 【重构瘦身合并】 / 【降级移入实验室】 / 【果断砍除/退役】**。
6. **代码级漏洞与隐患全集**：回答 **“漏洞是什么？”**——按 `Critical / High / Medium / Debt` 分级，全部给出精确文件路径、行号、攻击/触发机理与影响。
7. **扩展边界判断与「既有底座良性扩展（1+1>2）」独立研判**：回答 **“还有没有扩展？哪些该坚决拒斥，哪些可借现有完善底座串联出 1+1>2 的极致闭环？”**
   - **绝对红区（严禁扩张）**：列出高维护黑洞、违背学习科学或分散主线的方向（如重型自由排版白板脑图、社交/娱乐伴侣、一键代写论文、无内测支撑的横向新端）。
   - **高复利良性扩展审查（必须源码盘点 + 竞品对标）**：扫描全仓已有完善底座（≥70% 引擎就绪、仅差跨支柱连线、不新增一级主导航）的潜力模块，逐项独立核验其**真实底座完备度、当前断链位置、竞品不可替代壁垒与实现 ROI**，重点考察（但不限于）以下闭环乘数方向并给出「强烈推荐 / 延后观察 / 否决」独立裁决：
     - 学情热力可溯源概念图（`concept_map.py` × FSRS-6 保留率 × 错因热力，取代重画布）；
     - 错因画像 × 手写错步诊断 × SymPy 同构变式复现（`misconceptions.py` × `step_verifier.py` × `math_verifier.py` × FSRS-6）；
     - 论文证据矩阵 × 零幻觉 Co-Writer × 撤稿/断言守门 × Word OMML 导出（`paper_synthesis.py` × `academic_bridge.py` × `docx_omml_exporter.py`）；
     - 跨页符号实时词典注入导师推导与 SymPy 上下文（`symbol_glossary.py` × 对话/验算 × 符号速记卡）；
     - 3 分钟 Pimsleur 主动停顿错题通勤音频回写 FSRS-6（`audio_overview.py` × `misconceptions.py` × Pocket PWA）；
     - PDF 矢量/VLM 智能图像遮挡制卡 × FSRS-6 × Pocket PWA（`image_occlusion.py` × Pocket PWA × 阅读器错因高亮）。
8. **8 维量化成熟度打分与差距诊断**：回答 **“离做到极致还差多少？”**——按下表打分并给出放行裁决：

| 评估维度 | 满分 | 放行底线 | 核查核心 |
| :--- | :---: | :---: | :--- |
| 1. 核心技术深度（RAG/验算/FSRS 底座） | 10 | ≥ 8.0 | 算法真实生效、公式/溯源保真度、无断链 |
| 2. 产品定位清晰度与克制度 | 10 | ≥ 8.0 | 单一品牌 Lucern、0 已剥离伙伴/游戏化/重画布残留、无概念膨胀 |
| 3. 首日上手与冷启动体验 | 10 | ≥ 8.0 | 轻装快启、0 弹窗竞态、30 秒/≤3 步极简接入模型、无草稿冲突 |
| 4. 高频主路径体感与回答排版 | 10 | ≥ 8.0 | 顶栏克制、主画布 ≥55%、CJK 字体/740px 行宽/微胶囊引用/出版级导师文风、0 闪跳 |
| 5. 智能化真实闭环度 | 10 | ≥ 8.0 | 统一学情大脑、真拒答、Ollama 一等公民、调用节流 |
| 6. 安全边界与多端同步可靠性 | 10 | ≥ 8.5 | 0 Critical/High、断网并发混沌同步 0 丢数 |
| 7. 工程可维护性与门禁真实度 | 10 | ≥ 7.5 | 巨石受控、静默吞错清零、真门禁与真基准 |
| 8. 真实用户验证闭环（PMF） | 10 | ≥ 7.0（内测后） | 真实用户激活、D7/D14 留存、闭卷学习实证 |

- **防复发与客观封顶规则（Mandatory Anti-Loop Gate）**：
  - **施工与打分物理隔离**：严禁由完成整改的同一上下文自审并宣布 `GO`；复验须由冷启动独立红队基于干净源码 + 全量 CI + 5 条黑盒黄金链路执行。
  - **一类缺陷一条全仓不变量**：每个 P0/P1 修复必须沉淀进 `dt-src/tests/invariants/` 或 `dt-src/web/tests/invariants/`，扫描全仓而非仅测单个修补点；严禁以 Mock 假端点或手动注入遥测代替真实生产连线。
  - **客观硬封顶**：全量 `pytest` / `npm run check`（含 `i18n:audit:strict`）有任意失败 → 第 7 维 ≤ 5.0 且自动 `NO-GO`；任意 Critical/High 安全或同步缺陷 → 第 6 维 ≤ 5.0 且自动 `NO-GO`；任意空壳未接线或 5 条黄金黑盒链路未实跑 → 第 1/5 维 ≤ 5.5 且自动 `NO-GO`；存在可见的已剥离伙伴/游戏化/旧品牌残留或违规复活自由画布脑图 → 第 2 维 ≤ 6.0 且自动 `NO-GO`；空库模型 API 接入 >3 步/>30s 或触发草稿阻断 → 第 3 维 ≤ 6.0 且自动 `NO-GO`；回答排版/字体/引用/文风未达出版级门槛（Windows 雅黑/宋体退化、正文 >860px、公式闪跳、长括号引用或机械审计腔）→ 第 4 维 ≤ 6.5 且自动 `NO-GO`；0 真人内测 → 第 8 维 ≤ 3.0。
- **放行裁决规则**：
  - **`GO FOR BETA PILOT`**：命中 `0` 条工程红线（`RL-1`~`RL-5`）+ `0` Critical/High 漏洞 + **全量测试零失败 + 5 条黄金黑盒链路（含真实活模型）通过** + 前 7 维均分 `≥ 8.0` 且无单项 `< 7.0`（继续锁定 `RL-6`）。
  - **`GO`（商业 GA / 解锁扩张）**：满足 `GO FOR BETA PILOT` + 14 天真实用户队列达标 + 8 维综合均分 `≥ 8.0` 且无单项 `< 7.0`。
  - **`CONDITIONAL GO`**：命中 `0` 条红线、仅剩 Medium/Debt 项，允许带明确期限工单并行收敛。
  - **`NO-GO`**：命中任意 `1` 条工程红线、全量门禁标红、或存在任意未修复 Critical/High 安全/丢数据漏洞——**立即冻结新功能开发，先以“红灯不变量测试 → 修复转绿”执行 P0 整改，再交冷启动独立红队复验**。

9. **基于调研资料与学习科学的可执行整改方案（P0–P3）与下阶段高复利演进建议**：
   - 拆分为具体工作包（WP），明确前后端分工（后端 Codex / 前端与桌面 Antigravity）、精确改动文件与符号、以及不可作弊的自动化 DoD 验收指标；
   - 附 **「下阶段良性闭环扩展优先级排序表」**：将第 7 模块经无污染源码核验胜出的 `1+1>2` 扩展项，按「实施前置依赖 / 预计工作量 / 对四大护城河放大倍数 / 验收红线」编入下阶段演进建议，供产品决策者直接拍板。

---

## 五、收尾衔接

1. 评估完成后，将报告提交归档至 `docs/audits/YYYY-MM-DD-<milestone>-audit.md`；
2. 若裁决为 `NO-GO`，立即把 P0 清单转为下一批最高优先级整改工单；
3. 严格执行 [AGENTS.md](../../../AGENTS.md#post-round-cleanup--disk-hygiene-mandatory) 中的 `Post-Round Cleanup & Disk Hygiene`，清理一切临时测试数据、缓存与临时 worktree，确认 `git status` 干净。

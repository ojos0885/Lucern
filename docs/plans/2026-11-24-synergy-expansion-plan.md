# Lucern（澄灯）阶段二「1+1 > 2」良性扩展与 95+ 终审冲刺落地计划

- **制定日期**：2026-11-24
- **汇总来源**：完整整合阶段一全部 4 轮独立无污染红队审查报告（R1 `53.8` → R2 `66.9` → R3 `86.4` → **R4 `90.4 / 100` `GO FOR SEED BETA`**）中的全部 14 项去重「1+1 > 2」构想（`SYN-01`–`SYN-14`，详见 [synergy-ideas-registry.md](docs/audits/synergy-ideas-registry.md)）及 R4 遗留全部 3 Medium + 4 Low 细节项。
- **阶段二目标**：在严格坚守负向红区（零自由画布脑图、零伙伴/XP 游戏化、零新增一级导航、零论文代写）前提下，高质量落地 **Batch 2A（4 项高杠杆 P0/P1 闭环扩展 + `SYN-09` A4 二维码回流闭环 + R4 全部 3M/4L 清零）**，并经**全新无污染同智能等级子代理 R5+ 全中文终审达到 ≥ 95.0 / 100**。

---

## 一、Batch 2A 立即落地清单（本批次端到端交付）

### Track 0：R4 全部 3 项 Medium + 关键 Low 彻底清零（夯实 93+ 工程基座）
1. **`R4-MED-01` — 英文离线词法拒答盲区根治 + 双语基准扩容**：
   - 修复 [rerank.py](dt-src/deeptutor/services/rag/pipelines/llamaindex/rerank.py) `lacks_hybrid_source_support`：取消英文长问句单普通词无条件短路；对无 CJK 三元组的英文长问句要求至少命中 **2 个**非停用词且 `overlap_ratio >= 0.28`（仅允许真正的罕见长技术词 `>= 11` 字母或全大写专有缩写如 `CRISPR`/`PBFT`/`ANOVA` 单独豁免，且在 `real_eval.py` 与 `tests/invariants/` 新增 **6+ 道英文越界陷阱** 构成中英双语拒答门禁）。
   - **验收指标**：在 `D:\Lucern-Eval-Corpus` 5 本真实教材（含 706 页英文 Strang 微积分）上，中文 12/12 + 英文 ≥6/6 陷阱拒答率 **≥ 95%（目标 100%）**，中英全部正例误拒率 **`0.0%`**。
2. **`R4-MED-02` — 二级外发载体与 Subagent 设置页彻底 Lucern 化**：
   - 净化 [due_reminders.py](dt-src/deeptutor/services/practice/due_reminders.py)（提醒推送标题/正文与 ICS 日历 `PRODID` / 描述）、[exporter.py](dt-src/deeptutor/services/practice/exporter.py) & [ecosystem_routes.py](dt-src/deeptutor/api/routers/practice/ecosystem_routes.py)（A4 空白卷/Anki/MD 导出标题）、[paper_synthesis.py](dt-src/deeptutor/services/research/paper_synthesis.py)（LaTeX 导出注释）、[StudyPackPanel.tsx](dt-src/web/components/space/StudyPackPanel.tsx) 及 [SubagentSettingsEditor.tsx](dt-src/web/components/settings/SubagentSettingsEditor.tsx)（6 处 `tr({...})` 改为标准 `t()` + Lucern 文案）；
   - 更新 `deeptutor_cli/main.py` 顶部 `--help` 品牌文案（`Lucern CLI`），并将上述模块全部写入前后端净化不变式。
3. **`R4-MED-03` — Desktop `availablePort()` Windows `EACCES` 兜底与测试**：
   - 修复 [processes.mjs:106](dt-src/apps/desktop/src/processes.mjs#L106)：同时跳过 `EADDRINUSE` 与 `EACCES`（Windows Hyper-V / WinNAT 系统保留端口）；
   - 在 [runtime.test.mjs](dt-src/apps/desktop/test/runtime.test.mjs) 新增 `EACCES` 自动步进单测，并同步更新 `deeptutor-home\desktop\native\processes.mjs` 保持 15/15 SHA-256 一致。
4. **`R4-LOW-02` — 辅助存储全线统一服从 `DEEPTUTOR_DATA_DIR`**：
   - 统一 [clipper_tokens.py](dt-src/deeptutor/services/clipper_tokens.py)、[lan_pairing.py](dt-src/deeptutor/services/lan_pairing.py)、[backup.py](dt-src/deeptutor/api/routers/backup.py)、[loader.py](dt-src/deeptutor/services/config/loader.py) 改用 `get_runtime_data_root()`。

---

### Track 1：`SYN-01`（P0）— 考前倒计时 FSRS-6 风险透镜 × 概念热力图 × 一键 3 分钟突击听背
- **架构设计（0 LLM Token、0 新增一级导航）**：
  1. **后端概念图接口升级**：`GET /api/reading/materials/{material_id}/concept-map` 支持可选查询参数 `exam_date=YYYY-MM-DD`；[concept_map.py](dt-src/deeptutor/reading/concept_map.py) 复用 `exam_triage.py` 的 FSRS-6 幂律遗忘曲线 $R(t_{\text{exam}}) = (1 + \frac{19}{81}\cdot \frac{\Delta t}{S})^{-0.5}$ 预测每个节点在考试当天的保持率，返回 `exam_date`、`exam_days_left`、`exam_risk_summary`（`high_risk_nodes`、`at_risk_entry_ids`、`threshold=0.78`），按考前风险对节点重着色；
  2. **后端突击听背直通**：`audio_overview.py` (`build_daily_mistakes_pimsleur_script`) 与 `POST /api/question-notebook/practice/audio-overview` 支持可选 `exam_date` 与 `entry_ids` 参数，开启隔离 `cram_only=True` 模式严格锁定 $R(t_{\text{exam}}) < 0.78$ 的高危卡片生成 3 分钟 Pimsleur 主动停顿音频，绝不扭曲原 FSRS 稳定性；
  3. **前端概念图交互**：在 [ReadingConceptMapModal.tsx](dt-src/web/components/reading/workspace/ReadingConceptMapModal.tsx) 顶栏增加「考前风险透镜 / Exam-Day Risk Lens」日期选择器与「一键 3 分钟突击听背 / 3-Min Cram Audio」按钮，直连现有 `ActivePauseAudioModal` 播放高危章节突击队列。
- **验收标准**：0 LLM Token 耗时 `< 150ms`；隔离 SQLite 测试验证不同 `exam_date` 下节点热力实时变红并生成对应 `cram_only=True` 音频脚本；原卡 FSRS `stability` 不发生畸变。

---

### Track 2：`SYN-02`（P0）— 过程级分步验算（Step-k）× 误区分类库 × SymPy 同构变式自动清除闭环
- **架构设计**：
  1. 在 [step_verifier.py](dt-src/deeptutor/services/practice/step_verifier.py) 新增确定性 `classify_step_k_misconception(problem_text, failed_step_text, error_reason)`，将最早出错步骤 $k$ 精准映射至 `MISCONCEPTION_TAXONOMY` 8 类标准误区代码；
  2. 在 `POST /api/question-notebook/practice/step-verify`（[closed_loop_routes.py](dt-src/deeptutor/api/routers/practice/closed_loop_routes.py)）支持可选 `entry_id` 参数：一旦检出首个错误步骤 $k$，自动将误区写入 `practice_distractor_misconceptions`，并在响应中附带 `detected_misconception` 与 1 键可触发的 `recommended_isomorphic_variant` 预览；
  3. 用户完成推荐的 SymPy 同构变式并通过后，调用既有 `clear_entry_misconception()` 写入 `cleared_at`，同步将盲区雷达与概念图节点由红转绿。
- **验收标准**：端到端集成测试覆盖“分步推导第 $k$ 步出错 → 自动落盘 `practice_distractor_misconceptions` → 概念图变 `critical` → 同构变式 SymPy 答对 → `cleared_at` 持久化落盘 → 概念图恢复健康”完整闭环 100% 通过。

---

### Track 3：`SYN-03`（P0）— 独立 `/chat` 跨书引用胶囊浮层预览 × FTS5 原文定位 × 一键暂存 FSRS 卡片
- **架构设计（直接补齐 R3/R4 共同指出的 D3 扣分点！）**：
  1. 在独立 `/chat` 工作台（复用现有 [CitationPeekDrawer.tsx](dt-src/web/components/chat/home/CitationPeekDrawer.tsx) 与 `ChatWorkspace` / `ChatSessionView`）注册全局 `dt:citation-jump` 事件监听器；
  2. 当用户在独立 `/chat` 点击中英双语 `.dt-cite-pill`（`p.34`）时，根据 `detail.source` 模糊匹配书架 `GET /api/reading/materials` 的对应教材 `material_id`，拉取该物理页文本与图像预览，右侧滑出轻量级只读原页浮层；
  3. 浮层底部提供「在阅读器中打开」直达 `/learning/reading/...` 与「暂存为 FSRS 卡片」一键调用 `POST /api/question-notebook/practice/staged-cards`（或 `convertAnnotationToCard`）直通 Card Inbox！
- **验收标准**：Vitest 集成测试验证在独立 `/chat` 渲染含中英引用胶囊的回答 → 点击胶囊 → 自动匹配教材并弹出对应物理页原文浮层 → 点击「暂存为 FSRS 卡片」成功调用入箱接口。

---

### Track 4：`SYN-05`（P1）— PDF 公式坏页修补 × 增量 FTS5 索引回写 × 符号词表自动增量刷新
- **架构设计**：
  1. 在 [reading.py](dt-src/deeptutor/api/routers/reading.py) 的 `POST /materials/{id}/pages/{locator}/heal-formulas` 与 `POST /materials/{id}/pages/{locator}/vision-ocr` 完成页面干净 LaTeX 写回修订后，自动触发：
     - 增量更新该页在 `ReadingFtsIndex` 中的倒排索引（使修补后的公式关键词立刻可检索）；
     - 增量重建/刷新该教材的 `symbol_glossary`（`rebuild_symbol_glossary`），并把最新 `glossary_entry_count` 返回给前端，且保留修订缓存确保二次打开零重复 Vision Token 消耗！
- **验收标准**：在隔离环境下对真实 `D:\Lucern-Eval-Corpus\A_Math_STEM\A3_PKU_Calculus_Ch1_3_Limits_49p.pdf` 执行定向公式修补后，验证 FTS5 立刻检出新修补公式词项且符号词表自动刷新条目数、无重复模型调用。

---

### Track 5：`SYN-09` 核心底座（P0）— A4 空白自测卷二维码题号锚点 × 幂等批量手写回流批改写入 FSRS-6
- **架构设计**：
  1. 在 [exporter.py](dt-src/deeptutor/services/practice/exporter.py) `build_blank_self_test_html()` 页眉自动嵌入复用 `generate_qr_svg()` 生成的微型二维码（编码 `lucern-worksheet-v1` + 精确有序 `entry_ids`），同时在每道题作答框左上角印制机读锚标 `[#Q1]`–`[#QN]`；
  2. 新增后端接口 `POST /api/question-notebook/practice/worksheet/grade-return`（[closed_loop_routes.py](dt-src/deeptutor/api/routers/practice/closed_loop_routes.py)）：接收 `worksheet_id` + 逐题手写识别答案列表（`[{entry_id, transcribed_answer, request_id}]`），数学题直通 `math_verifier.check_symbolic_equivalence()` 确定性核验，并带 `request_id` 幂等批量回写 FSRS-6 复习状态（重复提交 0 重复扣分）！
- **验收标准**：单元测试验证 A4 导出 HTML 含 `<svg` 二维码与 `[#Q1]` 锚标且零 `"TARN"` 字样；批改回流接口完成 SymPy 符号等价自动判题 + FSRS-6 幂等落库（重复提交二次返回 `idempotent_replay=True`，复习次数不翻倍）。

---

## 二、后续阶段排期（Batch 2B / 2C，在 Seed Beta 真实数据回收后按需推进）
- **Batch 2B**：`SYN-04`（真实人类 ≥200 条日志触发本地 FSRS-6 21 参数自动拟合与 Pocket 同步）、`SYN-06`（网课 SSIM 关键帧→符号词表→时间戳图像遮罩）、`SYN-10`（考研/408/公考真题拆卷→跨教材定位→算术守卫仿写命题）、`SYN-11`（双时态认知演化边与记忆整合器双向溯源）、`SYN-12`（Obsidian/MarginNote4/Zotero/Clipper 统一指纹网格）。
- **Batch 2C**：`SYN-07`（Pass-3 Pyodide 小张量干跑 + Co-Writer 导出硬门禁）、`SYN-13`（论文引文滚雪球 + Mastery Path 先修微课插补）、`SYN-14`（双语教材章节对齐 + 校验型可视化 + `.lucernpack.json` 课程包）。

---

## 三、阶段二终审放行门禁（R5+ 无污染中文终审）
1. 全量多端 CI（Backend router/bandit/invariants/regressions、Web `npm run check` + `i18n:audit:strict` 100%、Desktop `48/48`、Pocket PWA `11/11`）全部退出码 `0`；
2. 严格基于 `D:\Lucern-Eval-Corpus` 重跑 `RealEval v2`（中英双语拒答 ≥95%、0% 误拒）与 5+ 条 Live-LLM Golden Journeys；
3. 蓝绿部署 `runtime-20261124-main-v7`、同步 `desktop\native\processes.mjs` 并完成冷启动冒烟与端口 0 占用校验；
4. 启动**全新无污染同智能等级子代理（R5）**全中文终审（含与上游 DeepTutor 深度对比 + 从 `SYN-15` 起零重合的全新「1+1 > 2」探索建议），达成 **综合评分 ≥ 95.0 / 100 · 0 Critical · 0 High · 5/5 RL PASS**！

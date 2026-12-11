# DeepTutor 游戏化即时反馈激励方案（草案 · 供多模型查验补充）

> **文档状态**：Draft v0.1（设计草案，待多模型交叉评审与补充）  
> **适用仓库**：`ojos0885/Sdeeptutor`  
> **协同边界**：遵循 [README.md](../README.md) —— 前端 `dt-src/web` ⇄ Antigravity，后端 `dt-src/deeptutor` ⇄ Codex  
> **设计约束**：遵循 [dt-src/DESIGN.md](../dt-src/DESIGN.md) 与 [mastery-theme.css](../dt-src/web/components/space/learning/mastery-theme.css) 的 Document-first 视觉原则

---

## 0. 给审查模型（Reviewers）的导读与核查重点

本文档旨在解决 **DeepTutor 如何让学习过程具备类似优质游戏的“即时反馈与长期留存激励”**，同时避免陷入传统教育产品常见的“廉价徽章/无脑刷分/过度合理化效应”陷阱。

请参与查验的模型重点审视以下维度并补充漏洞或替代方案：
1. **心理学与防异化边界**：数值与连击机制是否会诱导用户“刷水题保连胜”（Overjustification Effect）？
2. **与现有教育算法的一致性**：`3 格破盾` 与 `compute_mastery`（`_CONFIDENCE_CAP`）、`RetentionScheduler` 是否存在语义冲突？
3. **LLM 判定延迟与成本**：对话流式 `Insight Hit`（认知妙手）如何做到低延迟、低幻觉、不额外显著增加 Token 消耗？
4. **事务一致性与幂等性**：`FeedbackRewardEngine` 在撤回（`undo`）、申诉（`appeal`）、作废（`voided=True`）及多端并发场景下的数据一致性如何保证？
5. **桌面端与无障碍体验**：视听动效如何兼顾深度学习专注度、`prefers-reduced-motion` 与一键静音？

---

## 1. 理论基石：从 28 款跨时代经典游戏中提炼的 6 大内核

本方案并非凭空堆砌积分与排行榜，而是基于对 **1980s–2020s 跨越 45 年、15+ 品类的 28 款代表性游戏**（包括 *Pac-Man*、*Tetris*、*Super Mario Bros.*、*Zelda (1986 & BotW)*、*Civilization*、*Doom*、*Pokémon*、*StarCraft*、*Diablo II*、*World of Warcraft*、*Portal*、*Plants vs. Zombies*、*League of Legends*、*Minecraft*、*Dark Souls*、*Candy Crush Saga*、*The Witcher 3*、*Stardew Valley*、*Celeste*、*Beat Saber*、*Slay the Spire*、*Factorio*、*Hades*、*Genshin Impact*、*Vampire Survivors*、*Baldur's Gate 3*、*Balatro*，以及学习产品对标 *Duolingo*、*Chess.com*）的机制拆解，收敛出以下 **6 大内核与 3 组边界张力**：

| 游戏性内核 | 典型标杆游戏 | 对 DeepTutor 的核心启示 |
| :--- | :--- | :--- |
| **1. 毫秒级感官回响 (Juice & Micro-Feedback)** | *Pac-Man*、*Tetris*、*Diablo II*、*Beat Saber*、*Balatro* | 动作后 100ms 内必须有声、数、形微反馈，不能让用户操作“静音落地”。 |
| **2. 失败无痛化与生产力化 (Productive Failure)** | *Super Mario 1-1*、*Celeste*、*Hades*、*Baldur's Gate 3* | 压缩重试等待（0.3s 级重来），把“做错”重塑为**解锁诊断线索与高收益翻盘悬赏**，消灭“刚才白学了”的挫败感。 |
| **3. 公平透明的归因与自主权 (Fairness & Agency)** | *Slay the Spire*、*Portal*、*BotW*、*Minecraft* | 规则与进度算法必须透明（如明牌还差几步通关），让用户确信进步来自自己的思考而非系统黑箱。 |
| **4. 错峰嵌套循环 (Nested Loops & Zeigarnik)** | *Civilization*、*Stardew Valley*、*Factorio*、*LoL* | 构建 **10秒微反馈 → 3–8分钟小局 → 跨天长线** 嵌套结构，永远让下一个节点处于“完成 70% / 差一步”的可触及状态。 |
| **5. 规则简洁下的惊喜高光 (Emergence & Brilliant!!)** | *Balatro*、*Genshin*、*Chess.com (`!!`)* | 用高光事件奖赏**真实认知突破**（独立解出难题、费曼讲透因果、自我纠偏），而非奖励机械重复。 |
| **6. 身份沉淀与陪伴关系 (Identity & Relatedness)** | *World of Warcraft*、*Pokémon* | 结合 AI 学伴（`partners/`）提供轻量有温度的即时反应，把工具变为“有回应的学习空间”。 |

### 必须守住的 3 组张力（反模式红线）
1. **反馈密度 vs. 认知干扰**：禁止全屏遮挡式烟花打断解题思路（仅知识点彻底通关才触发 `LevelUpCelebration`）；日常微反馈必须在 **150ms–450ms** 内快速退场。
2. **外部激励 vs. 内在好奇心**：禁止纯粹靠“连续登录打卡”和“刷最简单水题拿满分”来留存；激励权重必须绑定真实思考证据等级。
3. **视觉克制 vs. 多巴胺表达**：遵循 `mastery-theme.css` 规定——*不使用硬编码卡通皮肤*，所有反馈严格基于主题 Token（`--primary`、`--success`、`--warning`）。

---

## 2. Sdeeptutor 现状诊断与可复用底座

### 2.1 仓库现有可复用资产
1. **掌握度与间隔调度底座**：
   - `dt-src/deeptutor/learning/models.py`：`LearningStage`（`diagnostic -> explain -> feynman_check -> practice -> error_diagnosis -> review -> completed`）、`QuizAttempt`（含 `result: "correct" | "partial" | "incorrect"`、`independent: bool`、`voided: bool`）、`ErrorType`（`structural / deviation / application / metacognitive`）。
   - `dt-src/deeptutor/learning/mastery.py`：`compute_mastery` 采用近因加权正确率，并对前 2 次作答设置 `_CONFIDENCE_CAP = {1: 0.5, 2: 0.8}`。
   - `dt-src/deeptutor/learning/scheduler.py`：`RetentionScheduler` 与 `INTERVAL_SEQUENCES`，已具备科学遗忘间隔计算能力。
2. **事件与实时推送通道**：
   - `dt-src/deeptutor/events/event_bus.py`：异步 `EventBus`（目前含 `SOLVE_COMPLETE`、`QUESTION_COMPLETE`、`CAPABILITY_COMPLETE`）。
   - `dt-src/deeptutor/learning/event_hub.py`：`MasteryTopicEventHub`（SQLite 作为重放权威，线程安全唤醒 WebSocket）。
   - `dt-src/deeptutor/api/routers/unified_ws.py`：统一 `/ws` 协议（`StartTurnCommand`、`PROTOCOL_VERSION`）。
3. **前端现有交互与微动画**：
   - `dt-src/web/components/space/learning/LevelUpCelebration.tsx`：知识点达标时的 2D Canvas 礼花炮（已支持 `prefers-reduced-motion`）。
   - `dt-src/web/components/space/learning/mastery-theme.css`：`.mastery-just-mastered-dot` 与 `.mastery-just-mastered-halo` 三层过关微动画。
   - `dt-src/web/components/learning/practice/PracticeSession.tsx`：渐进提示（`HintPanel.tsx`）、证据标签（`EvidenceBadge`：`independent / hinted / revealed / unmastered`）、FSRS 自评（`again / hard / good / easy`）、撤回与申诉（`undo / appeal`）。
   - `dt-src/web/components/learning/TodayReviewCard.tsx`：今日复习卡，已支持 `QUEUE_SIZES = [3, 5, 10]` 与 `useAnimatedNumber`。
   - `dt-src/web/components/learning/LearningCockpitHero.tsx`、`TopicAtlas.tsx`、`ExamSprint.tsx`、`VideoLessonViewer.tsx`、`reading/`、`partners/`、`deeptutor-home/desktop/`。

### 2.2 当前体验的 4 个核心断点
1. **反馈颗粒度过粗**：除了知识点彻底通关那一瞬间的 `LevelUpCelebration`，中间 10–30 分钟的做题、阅读、看视频、对话过程几乎是“静音且静态”的。
2. **算法透明度不足导致挫败**：`compute_mastery` 的 `_CONFIDENCE_CAP` 让前两次答对的分数停在 `0.5` 和 `0.8`，用户未理解其“防蒙对”意图时，容易产生“答对了进度条也不怎么动”的负反馈。
3. **错题与卡壳缺乏“转化收益”**：做错只留下静态错误记录，没有转化为“线索”或“高价值翻盘任务”。
4. **跨模式割裂 & 缺少短局结算**：`TodayReviewCard` 的 `[3, 5, 10]` 题库、`Reading`、`VideoLearning` 与 `MasteryStudy` 之间缺少统一的即时激励反馈和局后“认知/时间收益战报”。

---

## 3. 总方案设计：五大核心子系统

### 子系统 A：100ms 感官“打击感”引擎（Frontend Micro-Juice）

**目标**：让每一次有效认知动作在 100–450ms 内获得干净、克制、不打断思考的多感官确认。

1. **Web Audio 零资源合成音效（`lib/feedback-sound.ts`）**
   - 不引入外部音频文件体积，纯用 `AudioContext` + 增益包络（ADSR）合成 5 类短促微音色（设置页支持总开关、音量、或仅通关发声）：
     - `tap`（~40ms）：提交/切换动作的清脆触感；
     - `hit_step(combo)`（~140ms）：答对或要点命中时的双音和弦，**音高随当前 `combo` 阶梯上扬（上限 8 阶）**，制造 *Balatro* 式连续得分期待；
     - `hit_hint`（~110ms）：借助 `HintPanel` 后答对的柔和木琴单音，正向肯定“会求助并想通”；
     - `soft_miss`（~130ms）：低频柔和阻尼音，绝不使用刺耳警报；
     - `gate_clear`（~380ms）：知识点彻底通关时配合 `LevelUpCelebration` 的共鸣三和弦。
2. **统一视觉微反馈层（`components/common/RewardPulseOverlay.tsx`）**
   - **Floating Delta Pill**：在提交按钮或消息气泡锚点上方浮现轻量标签（如 `+25 动能`、`独立首杀`、`护盾 -1`），380ms 上浮淡出，不遮挡题干与解析。
   - **弹簧进度条与阈值波纹**：升级 `ProgressRing` 与进度条动效——数值增加时先端部高光闪烁 120ms，再以弹性曲线推进；每跨越阶段边界（50% / 80% / 100%）触发一次简化版 `.mastery-just-mastered-halo` 波纹。

---

### 子系统 B：规则透明的“3 格破盾”与“认知妙手（Insight Hit）”

**目标**：把隐蔽的教育学严谨机制，翻译成玩家一眼看懂、越打越想破关的规则。

1. **将 `_CONFIDENCE_CAP` 可视化为“3 格破盾（Mastery Gate）”**
   - 直接对应 [mastery.py](../dt-src/deeptutor/learning/mastery.py) 的分值阶段，在 `StudyOutline` / `PracticeSession` / `ObjectiveDetail` 展示每个知识点的 **3 格护盾状态**：
     - **第 1 格（0 → 0.50 · `建立初识`）**：首次独立/提示后答对，或完成 `explain` 关键理解；
     - **第 2 格（0.50 → 0.80 · `稳固辨析`）**：二次答对（建议优先为同源变式题）；
     - **第 3 格（0.80 → 1.00 · `彻底破关`）**：三次验证或通过 `feynman_check` → 触发破盾碎裂动画 + `LevelUpCelebration`。
   - **文案反馈明确提示下一步**：例如答对第 1 题后提示“破除第 1 层认知盾（50%）· 再独立攻克 1 题可破第 2 层”，消除对置信上限的困惑。

2. **对话流式“认知妙手（Insight Hit / Brilliant!!）”鉴定**
   - 借鉴 *Chess.com* 的 `!! Brilliant Move` 机制，在 `MasteryStudy` / `feynman_check` / 主观题批改中，不只输出整段文字评价，而是提炼 **4 类高光标签**：
     - `CAUSAL_GRASP`（讲透底层因果机制）
     - `SELF_CORRECTION`（主动发现并纠正先前误区）
     - `ZERO_HINT_BREAKTHROUGH`（无提示一次攻克高错率/变式题）
     - `CROSS_CONCEPT_LINK`（主动建立跨章节/前置概念联系）
   - **流式优先推送**：后端在语义评估（`semantic_assessment.py`）或批改首阶段判定命中后，第一时间通过 `/ws` 下发 `insight_hit` 结构化信号，气泡角标立即亮起主题色徽标（如 **`!! 讲透本质 +35`**），让用户“不等 AI 长文打完字就先收到肯定”。

---

### 子系统 C：生产力失败与“错题翻盘悬赏”（*Hades* + *Celeste*）

**目标**：把学习中最劝退的“答错”转化为“发现线索 + 触发高收益任务 + 无痛再战”。

1. **做错不羞辱，0 等待进入下一步（*Celeste* 原则）**
   - 答错后界面不使用大面积警示红，而是立即给出基于 `ErrorType` 的轻量归因卡（如“属于`理解偏差`而非知识缺失”）+ 两个零摩擦动作按钮：
     - `看第 1 层提示再试`（无缝接入 `HintPanel`）；
     - `换一道同源变式题立刻复仇`（0.3 秒平滑切题重试）。
2. **失败产出“排雷线索（Diagnostic Clue）”（*Hades* 原则）**
   - 每次错误分析后，自动在当前知识点档案记入一条可勾选的“已排查盲区线索”（例如“已定位易混淆点：A 与 B 的适用条件”），并给予少量`探索/排雷动能`（即使做错，努力排查边界也算前进）。
3. **“思考护盾”取代粗暴断连**
   - 连续 `independent` 答对 2 次，自动充能 **1 枚思考护盾**（上限 1 枚，不囤积成资源膨胀）。
   - 使用 `HintPanel` 提示后答对：**保住当前 Combo 不断**（仅本步不叠加倍率），鼓励合理求助而非盲猜。
   - 首次答错：若持有护盾则**消耗护盾保住 Combo**，避免玩家因一题失误心情瞬间跌落谷底。
4. **历史错题 = “翻盘悬赏（Comeback Bounty）”**
   - 存在未修复 `ErrorRecord` 的题目或知识点自动标记为 **`悬赏目标`**。
   - 重做成功时触发 **1.5x–2x 翻盘激励**（`✦ 错题翻盘 +45` + 护盾直接充能），并在列表中使用划除动效清除悬赏标签，让用户主动追着错题打。

---

### 子系统 D：3–8 分钟“微局闯关”与“记忆延寿战报”

**目标**：建立与 *Stardew Valley*“14 分钟一天”或 *Slay the Spire*“打完一层”相当的碎片化心流单位。

1. **改造 `TodayReviewCard` 的 `[3, 5, 10]` 为标准化“微局（Sprint Run）”**
   - 开局顶部显示节点轨道（例如 `● ● ◉ ○ ○`，区分普通节点与`悬赏节点`）。
   - 局中保持极简节奏感，不跳出复习上下文。
2. **“记忆延寿（Retention Days Gained）”战报替代空洞积分**
   - 依托 `scheduler.py` 的间隔调度前后对比，小局结束时展示一张克制卡片，核心指标包括：
     - 本局 `独立解题率` & `最高 Combo` & `Insight Hit` 数；
     - **遗忘曲线延寿总计**（核心成就感来源）：例如 *“本局巩固使 5 道题的下次遗忘临界点共向后推迟了 +19 天”*，并展示最显著跃迁的一题（如 `1天 → 7天`）。
3. **Reading / Video 学习嵌入“微检查点”**
   - 在长文档阅读（`reading/`）每读完一个小节、或视频教学（`VideoLessonViewer.tsx`）关键节点暂停时，提供可选的 **15 秒 1 题“随堂即时验证”**（不强制阻断阅读，但完成即触发微反馈并同步推进关联知识点的第 1 层认知盾）。
4. **驾驶舱“差一步完成”牵引卡（Zeigarnik Hook）**
   - 在 `LearningCockpitHero.tsx` 智能展示 1–2 个距离突破阈值最近的条目（优先选取“已破 2/3 盾”或“仅剩 1 道悬赏错题”的目标），注明预估耗时（如`约 2 分钟`），降低启动阻力。

---

### 子系统 E：全栈统一事件总线、AI 学伴与桌面原生联动

1. **后端统一激励引擎（`FeedbackRewardEngine`）**
   - 挂载在 `dt-src/deeptutor/events/event_bus.py` 之上，统一消费来自 `practice`、`mastery_path`、`quiz_judge`、`reading`、`video_learning` 的学习行为事件。
   - 通过 `MasteryTopicEventHub` / `unified_ws.py` (`/ws`) 推送轻量 `RewardPulse` 载荷，REST 响应体同步可选返回以确保单次请求即刻可得（不依赖 WS 才显示）。
2. **AI 学伴即时微气泡（`partners/`）**
   - 当触发 `Combo >= 3`、`ERROR_REDEEMED`、`Insight Hit` 或 `GATE_CLEAR` 时，选定的 AI 学伴在界面角落弹出 **1.8 秒自动淡出的短促气泡**（不抢焦点、不重绘主区）。
   - 建议采用**“本地人设高光语料池 + 关键里程碑 LLM 附带生成”**的混合策略，保证 0ms 响应且零额外延迟/成本。
3. **Electron 桌面端联动（`deeptutor-home/desktop/`）**
   - 在进行 `[3, 5, 10]` 微局或 `ExamSprint` 冲刺期间，通过 IPC 更新 Windows 任务栏进度条（`win.setProgressBar(done / total)`）；单局结束时重置并在窗口失焦时给予极轻量的桌面通知（可关闭）。

---

## 4. 数值模型、契约草案与防刷边界（待审定）

### 4.1 动作激励权重矩阵（建议基线）

| 事件类型 (`action_type`) | 认知证据 (`evidence`) | 基础动能 (`momentum_xp`) | 破盾推进 | Combo 规则 |
| :--- | :--- | :--- | :--- | :--- |
| `practice_correct` | `independent` | `+25` | 正常计入 `compute_mastery` | `combo + 1`（每 2 连击充能护盾） |
| `practice_correct` | `hinted` | `+15` (60%) | 按现有带提示逻辑计入 | **保持 `combo` 不变** |
| `practice_correct` | `revealed` | `+3` (曝光分) | 不计独立掌握 | 暂停倍率（重置 `combo=0`，不扣已有分） |
| `error_redeemed` | `independent` | `+40` (1.6x 翻盘) | 消除 `ErrorRecord` 悬赏 | `combo + 1` + 恢复 1 枚护盾 |
| `practice_miss` | — | `+5` (排雷探索) | 生成 1 条诊断线索 | 若有护盾则消耗护盾保连击，否则 `combo=0` |
| `feynman_insight` | `causal / self_correct` | `+35` | 直接助攻第 3 格通关 | `combo + 1` + 触发 `!!` 徽标 |
| `reading_checkpoint` | `passed` | `+15` | 助攻关联点第 1 格 | `combo + 1` |
| `video_checkpoint` | `passed` | `+15` | 助攻关联点第 1 格 | `combo + 1` |

### 4.2 防刷分与数据一致性约束（Hard Guardrails）
1. **同日同目标边际衰减**：同一 `user_id` 在同一自然日对同一 `question_id` 或同一 `knowledge_point_id`（非 FSRS 到期复习场景）重复刷取正确提交时，动能按 **`100% -> 40% -> 10% -> 0%`** 衰减，防止在单一简单题上刷分。
2. **严格幂等与精确回滚**：
   - 每条奖励流水绑定唯一 `source_event_id`（防止网络重试/前端双击重复加分）。
   - 当发生 `PracticeSession` 的 **`undo`（撤回）**、**`appeal`（申诉成功改判）** 或 `QuizAttempt.voided = True` 时，必须按 `source_event_id` **原子化冲正/重算**对应动能与连击状态，不能只加不减。
3. **多用户隔离**：数据持久化随现有 `multi_user` 的 scope/owner 隔离存储，绝不跨用户混用。

### 4.3 核心契约草案（Pydantic / TypeScript 同步结构示意）

```typescript
// 拟通过 npm run contracts:generate 同步的前端契约草案
export type FeedbackTone = "hit" | "hint" | "miss" | "bounty" | "insight" | "gate_clear";

export interface InsightHighlight {
  kind: "causal_grasp" | "self_correction" | "zero_hint_breakthrough" | "cross_concept_link";
  label: string;        // 例："讲透本质"
  detail?: string;      // 简短一句话原因
}

export interface ShieldProgress {
  knowledgePointId: string;
  prevStage: 0 | 1 | 2 | 3;
  newStage: 0 | 1 | 2 | 3;
  masteryScore: number; // 0..1
  nextHint: string;     // 例："再独立攻克 1 道变式题即可破除第 2 层护盾"
}

export interface RewardPulse {
  eventId: string;
  tone: FeedbackTone;
  momentumDelta: number;
  comboCount: number;
  shieldAvailable: boolean;      // 是否持有思考护盾
  shieldConsumed: boolean;       // 本次是否消耗护盾保住了连击
  bountyRedeemed: boolean;       // 是否完成了错题翻盘
  retentionDaysGained?: number;  // FSRS 下次复习推迟天数增量
  insight?: InsightHighlight;
  shieldProgress?: ShieldProgress;
  gateCleared?: boolean;         // true 时前端触发 LevelUpCelebration
}
```

### 4.4 建议持久化表结构草案（SQLite，供 Codex 审定）
1. `learning_feedback_events`（幂等流水表）：
   - `id`, `owner_id`, `source_event_id` (UNIQUE), `action_type`, `target_id`, `evidence_level`, `momentum_delta`, `bounty_redeemed`, `retention_days_gained`, `voided` (0/1), `created_at`
2. `learning_momentum_state`（当前用户聚合态快照）：
   - `owner_id` (PK), `total_momentum`, `today_momentum`, `today_date`, `current_combo`, `best_combo`, `shield_charges`, `streak_days`, `grace_tokens`, `updated_at`

---

## 5. 双 Agent 分阶段落地计划

### Phase 1：纯前端先行 · 立即获得“打击感”（低侵入、可快速验证）
- **前端（Antigravity）**：
  1. 实现 `lib/feedback-sound.ts`（Web Audio 合成器 + 设置项开关）。
  2. 实现 `components/common/RewardPulseOverlay.tsx`（飘字胶囊 + Combo 指示器）。
  3. 在 `PracticeSession.tsx` 接入 3 格破盾展示、做错 `ErrorType` 0 等待再战条、以及基于当前响应即可计算的局部 Combo/飘字体验。
  4. 在 `TodayReviewCard.tsx` 接入局内进度轨道与基础完成小结。
- **后端（Codex）**：本阶段可零改动，或仅在 `practice` 响应中透出 `shield_stage` 辅助字段。

### Phase 2：全栈统一事件、延寿战报与翻盘悬赏（架构完整闭环）
- **后端（Codex）**：
  1. 落地 `learning/feedback_engine.py` 与 SQLite 流水/状态表（含幂等、`undo/appeal/voided` 冲正、同日衰减）。
  2. 接入 `scheduler.py` 计算单次/单局 `retention_days_gained`。
  3. 在 `practice.py`、`mastery_path.py`、`dashboard.py` 返回 `RewardPulse` / `RunSummary` / `NearCompletionHook`，并运行契约导出。
- **前端（Antigravity）**：
  1. 运行 `npm run contracts:generate && npm run contracts:check` 对齐类型。
  2. 在 `LearningCockpitHero.tsx` 落地“今日动能”与“差一步通关”蔡格尼克牵引卡。
  3. 落地完整 `RunSummaryCard`（含遗忘曲线延寿战报）与错题`悬赏标`。

### Phase 3：对话流式妙手、跨模式扩展与 AI 学伴/桌面端联动
- **后端（Codex）**：在 `semantic_assessment.py` + `unified_ws.py` 增加 `insight_hit` 流式推送；补全 `reading/` 与 `video_learning/` 检查点上报。
- **前端（Antigravity）**：对话气泡实时 `!!` 徽标、阅读/视频随堂微验证条、`partners/` 角落微气泡、`deeptutor-home/desktop/` Electron 任务栏进度同步。

---

## 6. 建议提交给其他模型查验的具体问题清单

你可以把本文档连同下面 6 个问题一并发给其他模型（如 Codex / Claude / GPT）进行交叉评审：

1. **防异化与防刷审查**：第 4.1 节的动能权重与 4.2 节同日衰减规则，是否存在用户可以通过“故意先看提示再重刷”或“反复切换模块”套利刷分的漏洞？如何设计得更简洁稳健？
2. **教育测量严谨性**：把 `compute_mastery` 的 `_CONFIDENCE_CAP ({1: 0.5, 2: 0.8})` 映射为“3 格破盾”，当出现用户先做对 2 题又做错 1 题导致分数回落时，“破盾回退”会不会打击信心？应该设计为“护盾回退”还是“需要先修复裂痕”？
3. **LLM 判定延迟与成本**：在 `MasteryStudy` 中如何低成本判定 `insight_hit`（`causal_grasp / self_correction`）？是用轻量前置分类器、结构化 Tool Call，还是首句标签流式输出（Structured Output Prefix）更合适？
4. **事务与撤回一致性**：`TodayReviewCard` / `PracticeSession` 允许 `undo` 和 `appeal`，如果某次做题当时触发了 `Combo` 甚至`充能了护盾`或`清除了错题悬赏`，撤回时是做“全量事件重算（Event Sourcing Replay）”还是“局部逆操作”更可靠？
5. **跨端契约与测试策略**：针对 `Sdeeptutor` 现有的 `contracts:check` 与 `tests/learning/` 测试体系，Phase 2 的后端和前端分别应该补哪些最小充分的自动化测试（尤其是 `voided` 和 `multi_user` 隔离测试）？
6. **听觉与注意力保护**：在长时间连续刷题或阅读场景下，Web Audio 合成音效的频率上限和防疲劳策略应该怎么定（例如连续多少次后降噪/静音阈值）？

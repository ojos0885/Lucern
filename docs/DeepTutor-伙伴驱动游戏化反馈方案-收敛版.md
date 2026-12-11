# DeepTutor 伙伴驱动游戏化即时反馈方案（收敛版 v1.5）

> **文档定位**：整合跨代 35+ 款经典游戏机制研究、Stage 0.5 前置教学排版与交互底座打磨、伙伴系统（4D 灵魂卡 + 三层关系记忆 + 书刊极简视觉形象）大改造、7 种高阶学习微玩法扩展库、系统防崩坏与长远扩展蓝图、外部 AI 陪伴竞品（《鹅次元》）实证对照，以及 Codex 源码级审校意见后的**统一收敛可执行方案**。  
> **适用仓库**：`ojos0885/Sdeeptutor`  
> **协同边界**：遵循 [README.md](../README.md) —— 前端 `dt-src/web` ⇄ Antigravity，后端 `dt-src/deeptutor` ⇄ Codex  
> **视觉约束**：遵循 [dt-src/DESIGN.md](../dt-src/DESIGN.md) 与 [mastery-theme.css](../dt-src/web/components/space/learning/mastery-theme.css) 的 Document-first 令牌体系

---

## 0. 核心决策总览：取舍与收敛原则

### 0.1 战略取舍：三档分层，以「伙伴」为核心差异化抓手
为了保护严肃研读型用户不被打扰，同时让喜欢游戏化陪伴的用户获得完整体验，底层只建**一套统一事件反馈引擎**，前端提供**三档自由切换**：

| 模式档位 | 目标人群 | 体验形态 |
| :--- | :--- | :--- |
| **Mode 0 · 纯净研读（默认）** | 科研/考公/讨厌任何干扰的用户 | 完全保持 `Sdeeptutor` 现有界面，零音效、零飘字、零伙伴跟随。 |
| **Mode 1 · 极简机制手感（Track A）** | 喜欢 *Tetris / Chess.com* 精密工具感的效率党 | 仅开启**机制反馈层**：真实证据阶段条、微音效（可选静音）、轻量飘字、连击与护盾、认知妙手 `!!` 标注、短局结算战报。无任何拟人台词。 |
| **Mode 2 · 伙伴共学闯关（Track B，主推抓手）** | 主动启用 `Partners`、追求活人感与陪伴激励的用户 | 选定 1 位伙伴作为“随行领航员”，Mode 1 的所有机制反馈由该伙伴**用自己的性格、观察小蓝本、共学编年史来演绎**，并解锁专属玩法（如赌约局、`请你审这一步`、反向费曼、小组圆桌复盘）。 |

### 0.2 对 Codex 源码级评审的吸收与否决清单
本方案已融合源码事实校验，明确**吸收 6 项工程防线与玩法创意**，并**否决 2 项过度保守的删减**：

- **吸收（必须落地）**：
  1. **修复短局入口断点**：[TodayReviewCard.tsx](../dt-src/web/components/learning/TodayReviewCard.tsx) 选择 `3/5/10` 题后，[ReviewHome.tsx](../dt-src/web/components/learning/practice/ReviewHome.tsx) 的 `getPracticeQueue` 未接住 `limit` 且 `again` 会塞回队尾——Phase 1 必须先固定本局清单，保证“选 3 题就只打这 3 题”。
  2. **修复数值套利漏洞**：禁止“先答错拿探索分 + 翻盘拿高分 > 首次独立答对”的数值倒挂（第 4.1 节已重新配平）。
  3. **不混算两套调度器天数**：`services/practice/scheduler.py`（SM-2 风格）与 `learning/scheduler.py` 各自独立，结算页**逐题实事求是展示下次复习日 + 一句具体进步对比**，不伪造“延寿 +19 天”汇总数。
  4. **证据锚定后端真实字段**：不硬造脱离源码的“固定三关进度条”，直接透出并可视化 `mastery.py` 的真实规则（最近 5 次加权、`_CONFIDENCE_CAP` 解除状态、`assessed_mastered`、`mastery_source` 与缺口证据）。
  5. **事务一致性 & `Verdict` 边界**：`EventBus` 是内存队列不能当重放权威，奖励账本与事件须绑定来源库同事务，并在 `undo / appeal / voided` 时从快照顺序重放；开放题妙手标注需复用 `semantic_assessment.py` 的 `Verdict` 严格模式与原句引用校验。
  6. **吸收两大高频互动玩法**：**「请你审这一步」**（*大逆转裁判* + *Baba Is You*）与 **「我们的反例册」**（*死亡搁浅* 跨天留存）。
- **否决（坚持保留的游戏性与活人感核心）**：
  1. **不砍掉感官节奏与激励闭环**：保留轻量化 Web Audio 递增音阶、飘字、思考护盾、Combo 韵律与伙伴微气泡（默认可一键静音且限制单题至多 1 声，但不阉割成纯静态文字报告）。
  2. **不做碎片化单点拆分试验，先做完整“垂直切片（Vertical Slice）”**：声、画、节奏、人格与记忆需要共振才能验出真实好玩度，优先交付一个端到端可玩的 3 题完整闭环。

---

## 一、全站机制引擎（Mode 1 & Mode 2 共享底座）

### 1.1 100ms 感官“打击感”引擎（Frontend Micro-Juice）
- **点击瞬态确认（P95 < 100ms）**：提交按钮原位切为“核对中”，保持键盘焦点与读屏单次播报，严格沿用 [DESIGN.md](../dt-src/DESIGN.md) 动效时长（120 / 200 / 320 ms）与 `prefers-reduced-motion`。
- **Web Audio 零资源合成音效（`lib/feedback-sound.ts`）**：
  - 5 类短促音色：`tap`（~40ms 触感）、`hit_step(combo)`（~140ms 双音和弦，随连击阶梯升调，上限 8 阶）、`hit_hint`（~110ms 柔和木琴单音）、`soft_miss`（~130ms 低频阻尼音，无刺耳警报）、`gate_clear`（~380ms 通关共鸣）。
  - **防疲劳保护**：支持全局静音/仅单局结束发声；阅读 PDF、看视频及窗口失焦时自动静音；同局内高频快速操作加节流阀（每题至多 1 声）。
- **轻量视觉层（`RewardPulseOverlay`）**：
  - 按钮/气泡上方 380ms 飘字胶囊（不遮挡题干与解析，关键结论常驻保留可重读）；
  - 进度条先高亮蓄能再弹性推进，跨过真实掌握阈值时触发 `.mastery-just-mastered-halo` 波纹与 `LevelUpCelebration`。

### 1.2 透明掌握证据与“认知妙手（Insight Hit）”
1. **将 `compute_mastery` 规则显性化（*Slay the Spire* 全明牌原则）**
   - 直接读取并解释后端状态，而不是黑箱进度条：
     - 第 1 次独立答对 → 显示 **`已建初识（上限 50% · 证据尚不足）`**；
     - 第 2 次独立答对 → 显示 **`二次巩固（上限 80% · 再过 1 次未见验证即可解锁全额）`**；
     - 若先对 2 次后错 1 次（`0.50 → 0.80 → 0.643`）→ 保留前两次成功证据，明牌提示 **`条件变化导致回落，定位到新盲区`**，不隐藏也不羞辱。
     - 区分显示不同证据来源：**`独立答对`** / **`借助提示完成`** / **`已看答案`** / **`自主评估`**，以及概念/设计类知识点还缺哪项费曼或视觉证据。
2. **“认知妙手（Insight Hit · `!!`）”低成本实现**
   - **客观题**：由服务端依据“历史曾错 + 本次零提示独立攻克同概念新变式”直接规则触发，**零额外 LLM 调用**。
   - **开放题 / 费曼对话**：在原有 `semantic_assessment.py` 批改请求中试加可选的 `highlight_quote`（评分要点 + 学生回答中的原句引用），服务端校验该引文确实存在于本次用户输入中才生效（防模型幻觉瞎夸），先于长篇讲解弹出 **`!! 抓住本质`** 徽标。

### 1.3 生产力失败与防套利数值配平（*Hades* + *Celeste*）
- **防套利数值矩阵（彻底消除“先错再改对”比“一次做对”分更高的漏洞）**：

| 行为类型 | 认知证据 | 基础动能 (`momentum`) | Combo 与护盾规则 | 特殊印记 |
| :--- | :--- | :--- | :--- | :--- |
| **新题 / 到期复习一次答对** | `independent` | **`+25`**（全场最高） | `combo + 1`（每 2 连击充能 1 枚思考护盾，上限 1 枚） | 命中跨日变式可触发 `!! 迁移突破` |
| **借助提示后答对** | `hinted` | `+15` | **保持 `combo` 不中断**（不加倍） | 记录 `在帮助下做对` |
| **查看答案** | `revealed` | `+3` | 暂停倍率（`combo` 归 0，不扣已有分） | 引导随后点“做一道同源变式夺回手感” |
| **答错并定位原因** | `miss` | **`+0` 动能**（只给 1 条可信线索） | 若持有思考护盾则**消耗护盾保住连击**，否则 `combo = 0` | 生成 `ErrorRecord` 线索并保留草稿 0 秒重改 |
| **原题当场订正** | `corrected_same` | `+8` | 不加 Combo | 仅记“原题已订正” |
| **未见变式翻盘成功** | `bounty_redeemed` | **`+20`**（仍低于首破 `25`） | `combo + 1` + **直接恢复 1 枚思考护盾** | 触发 **`✦ 错题翻盘`** 专属高亮并结业该误区 |

> **关键设计**：即使“先错(+0) → 原题订正(+8) → 变式翻盘(+20)”总计分看似接近，但耗费 3 倍步骤且单题最高分永远低于一次独立破题（`25`），同时**同日同题/同知识点非到期重复刷分按 `100% → 40% → 10% → 0%` 衰减**，从数学上封死刷分套利。

### 1.4 固定清单短局与诚实战报
- 修复 `TodayReviewCard` → `ReviewHome` 传参，进入即锁定 `3 / 5 / 10` 道具体题目（到期不足则按实际题数开局），随时可中途保存退出，选 `again` 单独标记“待会儿再试”而不是无限往队列尾巴塞题。
- **局末结算卡**：
  - 展示本局 `独立完成数 / 用提示数 / 待复盘数`、`最高 Combo`；
  - 逐题展示后端真实计算的**下次复习日期**；
  - 用 1 句基于真实历史对比的**具象进步金句**收尾（例如：*“上次看了提示才找对分母，这次换了一张表，你自己找对了。”*）。

---

## 二、伙伴系统大改造：4D 活人感灵魂卡 + 三层关系记忆

彻底替换 `dt-src/deeptutor/services/partners/manager.py` 中千篇一律的“工种说明书”模板，并把 `PreferenceStore` 升级为真正的活体关系记忆。

### 2.1 四维活体灵魂卡（4D Character Card）规范
保留 `SOUL.md` 文件载体与 [workspace.py](../dt-src/deeptutor/services/partners/workspace.py) 的 `strip_frontmatter` 兼容机制，升级结构如下：
1. **身份锚点与性格短板（Identity & Flaw）**：具体姓名、背景定位、一个鲜明的性格怪癖/执念（如强迫症、爱打赌、讨厌跳步），以及它自己的“平行生活切片”（看论文/喝黑咖啡/整理错题册）。
2. **四态情绪带宽（Dynamic Stance）**：明确规定在 `日常切磋`、`连击/妙手喝彩`、`重复犯老毛病吐槽`、`深夜/受挫托底` 四种场景下的不同说话分寸。
3. **关系进化阶梯（Sync Rank Lv.1 → Lv.4）**：随共学积累解锁称呼变化、内部梗调用权限与实用助攻技能。
4. **零延迟微场剧本库（`voice_hooks`）**：在 Frontmatter 预置 15 字以内的短句池（`on_combo_3`、`on_bounty_clear`、`on_shield_used`、`on_late_night`、`on_return`），保证做题过程 0ms 响应且零额外 Token 消耗。

### 2.2 四款全新高辨识度种子角色原型（各自改变玩法流派）

| 角色原型 | 人设与反差魅力 | 在 Mode 2 中如何**改变学习玩法**？ |
| :--- | :--- | :--- |
| **1. 林屿**（嘴硬心软的卷王同桌） | 借鉴 *Disco Elysium* 金·曷城：随身拿小本记你的低级失误，嘴上嫌你跳步，心里极其护短。 | **风控赌约流**：开局从你的弱项中挑 1 题下赌约；你一旦避坑翻盘，他当场认输并记入小蓝本。 |
| **2. Vesper**（冷静锐利的审稿人） | 借鉴 *Portal* 冷静理性与 *Chess.com*：极少廉价夸奖，基础题只给冷淡的 `✓`。 | **`!!` 妙手猎手流**：专门盯着你的高含金量推导，只有零提示破变式或写出严密反驳时才亮出高规格认可。 |
| **3. 苏禾**（深夜自习室学姐） | 借鉴 *Spirit City: Lofi Sessions*：松弛、善用生活画面类比，专治畏难和考前焦虑。 | **无痛起步流**：面对积压错题自动帮你拆成“3 题无痛热身局”；做错时用最小直观类比接住情绪。 |
| **4. 阿奇 (Archie)**（带着错误直觉的笨同桌） | **颠覆式角色**：好奇心强但常犯典型误解，“不是他教你，而是你教他”。 | **反向费曼 Boss 流**：接管 `feynman_check`，自带 2–3 条“迷惑进度条”用典型错觉反问你，直到被你讲服。 |

> *注*：原有的 `coding-assistant` 和 `research-helper` 保留为“纯工具极简档”供纯查资料用户使用。

### 2.3 三层活体关系记忆（升级 `PreferenceStore`）
保留 [preference_store.py](../dt-src/deeptutor/services/partners/preference_store.py) 现有的 **owner 隔离、SQLite 事务锁、版本校验与可审计/删除权**，扩展为三轨：

1. **Track 1 · `Prefs`（沟通说明书，现有保留）**：管语言、公式风格、回答长短。
2. **Track 2 · `FieldNotes`（TA 的观察小蓝本 · 盘活原 `pending` 审阅流）**：
   - 订阅学习事件总线（高频 `ErrorType`、提示依赖度、画图/类比偏好的转化率），以**伙伴第一人称观察口吻**生成待确认便签（例：*“林屿记了一笔：一到条件概率分母就容易直接用总样本，但只要先列四格表就全对。”*）。
   - 在局末结算或 [PartnerMemoryPanel.tsx](../dt-src/web/components/partners/PartnerMemoryPanel.tsx) 中展示为**「偷看 TA 的观察小蓝本」**，用户可点 `确实如此 ✓`、`其实我改了` 或 `撕掉这页`。
3. **Track 3 · `Chronicle`（共学编年史 & 我们的反例册）**：
   - 自动沉淀高浓度里程碑（首次 5 连击、跨周错题翻盘、未完约定）与用户亲手写下的**边界反例句**（例：`“等时间时可以直接平均速度；等路程时必须算总路程÷总时间”`）。
   - 对话或开局时仅按**“当前考点匹配 + 最近 1 条未完悬念”**精确召回 **2–3 条（< 300 chars）** 注入上下文，绝不全量堆砌浪费 Token。

### 2.4 角色形象与视觉规范（书刊极简版画风 · Editorial Ink & Warm Flat）
针对现有 [PartnerAvatar.tsx](../dt-src/web/components/partners/PartnerAvatar.tsx)（圆盘 + Emoji/首字母）缺乏情绪表达的问题，同时避免二次元立绘/Live2D 与 `DESIGN.md` 文档工作区割裂，角色形象采用 **「书刊极简版画风」**（参考《纽约客》杂志插画、Notion 人物头像与 *Spirit City* 静谧质感）：

1. **三项视觉硬规范**：
   - **剪影 + 1 个标志物**：在 `36px–56px` 伴随头像尺寸下靠轮廓与标志物件区分角色，不堆砌五官细节。
   - **色板对齐 `PARTNER_COLORS`**：直接复用现成的低饱和学术色板（湖蓝 `#3d6b8a`、梅紫 `#6d5a8c`、苔绿 `#4f7a5b`、琥珀 `#a8763e` 等）及主题语义色，天然兼容浅色/深色/Glacier 多主题。
   - **模块化 SVG 四态微表情**：利用 [FaceEditor.tsx](../dt-src/web/components/partners/FaceEditor.tsx) 原生支持的 SVG 能力，为预设角色提供 4 态轻量切换（严格遵循 120ms/200ms 过渡与 `prefers-reduced-motion`）：
     - `idle`（平行伴读：垂眼看书/捧茶）；`alert`（战前预警：抬眼/推镜）；`delight`（破盾/翻盘/`!!`：嘴角微扬/眼神亮起）；`sigh`（重复粗心：微微扶额，替代冰冷红叉）。
2. **预设角色视觉规划 + 非人“器物精灵”备选**：
   - **林屿**（湖蓝 `#3d6b8a`）：半框眼镜 + 单边耳机 + 领口夹笔；
   - **Vesper**（梅紫 `#6d5a8c`）：极简半侧脸剪影 + 高领 + 钢笔尖/单片镜反光；
   - **苏禾**（苔绿 `#4f7a5b`）：低挽发髻 + 针织开衫 + 冒微热气的陶瓷杯；
   - **阿奇 Archie**（琥珀 `#a8763e`）：翘起的呆毛 + 抱厚本子/放大镜（触发 `delight` 时头顶亮小灯泡）；
   - **非人“器物精灵”模板**（青黛 `#5b8a8a`）：面向不想与“虚拟人类”对话的用户，提供如*眨眼小台灯 / 几何猫头鹰*等抽象器物形象，保留陪伴感而零社交尴尬；同时完整保留自定义上传/Emoji。

---

## 三、伙伴 × 游戏化的四大核心融合玩法

1. **Anti-Clippy“平行共学”侧栏状态（*Spirit City* + *风之旅人*）**
   - 平时安静待在角落显示当前伴读状态（如 `正在看书 · 记笔记中` / `陪你刷第 2 题`），**绝不主动弹窗打断思考**；只在你停顿超时提示“可向我求助”、或达到 `Combo >= 3` / 翻盘 / 破盾时冒泡 1.8 秒即淡出。
2. **「请你审这一步」微互动题型（*大逆转裁判* + *Baba Is You*）**
   - 伙伴主动交出一份包含常见直觉陷阱的“解题草稿”（含正确草稿混排，防盲猜），学生**圈出可疑步骤 + 改一个题目条件观察新结果（例如把“各 12 千米”改成“各走 1 小时”）**，再保存一句自己的辨析规则进《我们的反例册》。几天后遇到同源新题时，伙伴先让你做，再翻出你当年写的这句话对照验证！
3. **战前“小蓝本弱点雷达”与伊丽莎白式“紧急补给”**
   - 依托 **Sync Rank 1 → 5** 默契成长解锁实用助攻：
     - **Lv.1**：做错后生成人设口吻的错题本批注；
     - **Lv.2**：遇到命中 `FieldNotes` 老毛病的题时，战前轻闪预警提示避坑；
     - **Lv.3**：连续卡壳时主动投喂 1 张不扣独立分的直觉类比提示卡；
     - **Lv.4**：解锁伙伴定制的 3 题弱点突击局；
     - **Lv.5**：解锁 **`PartnerGroup` 圆桌联合复盘**（一键把本局战报和难题发往多伙伴小组，让严师、搭档同台争论并 `Pin` 到组内白板 `whiteboard`）。
4. **温和的重逢与异步陪伴（*动物森友会* 原则）**
   - 隔几天回来**绝不学 *Duolingo* 道德谴责断签**，而是由伙伴从 `Chronicle` 翻出一条温暖线索：*“你上次留了一句关于‘等时间平均’的反例，今天顺手花 2 分钟用一道新题验一下？”*

### 3.5 高阶微玩法扩展库（7 种跨品类交互机制，按成本分级接入）

除基础做题/对话与「请你审这一步」之外，从 *Return of the Obra Dinn*、*Papers, Please*、*The Case of the Golden Idol*、*Keep Talking and Nobody Explodes*、*Stacklands*、*Ghost Trick*、*Into the Breach*、*Gorogoa* 与 *Opus Magnum* 中提炼出 **7 种不靠廉价积分、纯靠智力机制取胜的学习微玩法**，直接绑定给不同性格伙伴与学习场景：

| 优先级 | 微玩法名称 | 灵感来源 | 核心交互与防盲猜机制 | 适配场景与主理伙伴 |
| :--- | :--- | :--- | :--- | :--- |
| **P0** | **红绿章审案官**（Contradiction Spotter） | *Papers, Please* | 左侧固定知识库前置条件/准则，右侧连续递来 5 份带隐蔽漏洞的结论或案例申请，学生用 **`[合规·放行]`** / **`[越界·驳回并圈出矛盾前提]`** 快速拍章。 | 考公行测/法条边界、公式前提条件、Code Review · **Vesper** |
| **P0** | **定格现场词块重构**（Causal Tableau） | *The Case of the Golden Idol* | 读完 PDF 或视频关键节后，给 1 张机制图 + 3 句留空因果总结；候选词块取自正文高亮术语，拖拽填满后**只提示整体有几处矛盾、不单格泄题**。 | `Reading` 论文精读、`VideoLessonViewer` 节点检验 · **苏禾 / Vesper** |
| **P1** | **三联锁定**（Triplet Lock-in） | *Return of the Obra Dinn* | 把 3 个易混概念 × 3 个适用条件 × 3 个典型反例打乱；只有当 3 组全部推理严丝合缝匹配对，才“咔哒”三联永久锁定并奏响确认弦乐，彻底消灭排除法蒙题。 | 易混概念辨析、物理/概率模型对比 · **林屿** |
| **P1** | **盲盒拆弹指挥**（Asymmetric Co-op） | *Keep Talking and Nobody Explodes* | **信息不对称反转**：你手握教材/笔记“拆弹手册”，伙伴假装看不见原文、面前摆着一道变形题“炸弹”；你必须用精确边界条件指挥它选路，说含糊了它会按字面点错当场“炸出反例”。 | 读后实战转化、反向费曼表达 · **阿奇 (Archie)** |
| **P2** | **概念炼金术**（Concept Alchemy） | *Stacklands* | 桌面给出 5–6 张原子概念/条件卡，用户不打字，直接拖拽两张卡叠合“炼金”合成中间结论（如 `[系统无外力] + [动量守恒] → [总动量不变方程]`）；漏掉前提卡会弹开提示缺催化剂。 | 跨章综合推导（可复用 [models.py](../dt-src/deeptutor/learning/models.py#L89) `prerequisite_ids`） · **苏禾** |
| **P2** | **因果时间线沙盘**（Causal Rewind Sandbox） | *Ghost Trick* + *Into the Breach* | 展示 4–5 步报错代码/错误推导/失败实验时间线，学生点击其中 1 个节点改写 1 个条件，下游每一步推演**即时重演预览新结局**。 | 算法 Debug、数学证明链、实验排障 · **林屿 / Vesper** |
| **P2** | **视界叠合 & 帕累托解谱** | *Gorogoa* + *Opus Magnum* | ① 将“代数公式项”与“几何图形变化”两层拖拽对齐共振；② 做对难题后额外展示解法的“步骤精简度 / 通用性”标尺，激发自发优化欲。 | `visualize` / `geogebra`（可复用 `required_visual_tasks`） · **Vesper** |

---

## 四、后端事务与跨端契约规范（工程落点）

### 4.1 事务与一致性铁律
1. **幂等与同事务记录**：在来源库（`practice` 或 `learning`）写入作答/评估的同一 SQLite 事务内写入待处理事件，按 `(owner_id, workspace_id, source, attempt_id, revision)` 幂等消费，保证 REST 回执与 `/ws` 推送共享同一 `eventId`。
2. **撤回/申诉/作废严格重放**：当发生 `PracticeSession` 的 `undo`、`appeal` 正式改判（`open` 状态待定期间不提前改分）或 `Mastery` 的 `assessment.voided` 时，**从受影响事件前的快照按持久化顺序重放后续有效事件**，精确还原 `Combo`、护盾与错题结业状态。
3. **多用户隔离**：所有新增 SQLite 表（`learning_feedback_events`、`learning_momentum_state`、`partner_field_notes`、`partner_chronicles`）严格绑定 `owner_id` 与 `content_workspace_id`。

### 4.2 核心跨端契约草案（需运行 `npm run contracts:generate` 同步）

```typescript
export type FeedbackExperienceMode = "pure" | "minimal" | "partner";
export type FeedbackTone = "hit" | "hint" | "miss" | "bounty" | "insight" | "gate_clear";

export interface MasteryEvidenceView {
  knowledgePointId: string;
  masteryScore: number;            // 0..1，真实 compute_mastery 结果
  confidenceCap: 0.5 | 0.8 | 1.0;  // 显性暴露当前置信上限
  assessedMastered: boolean;
  masterySource: string;           // 区分 independent / self_report / assessed
  missingRequirements: string[];   // 如 ["需 1 次未见独立验证", "需完成视觉关系任务"]
}

export type PartnerMood = "idle" | "alert" | "delight" | "sigh";

export interface RewardPulse {
  eventId: string;
  tone: FeedbackTone;
  momentumDelta: number;
  comboCount: number;
  shieldAvailable: boolean;
  shieldConsumed: boolean;
  bountyRedeemed: boolean;
  insight?: {
    kind: "causal_grasp" | "self_correction" | "zero_hint_breakthrough" | "cross_concept_link";
    label: string;
    evidenceQuote?: string;        // 经服务端校验存在于原文的用户原句
  };
  evidenceView?: MasteryEvidenceView;
  partnerReaction?: {
    partnerId: string;
    mood: PartnerMood;             // 驱动角落头像四态微表情切换
    hookKey: string;
    utterance: string;             // 本地模板或记忆关联短句
    fieldNoteDraft?: { id: string; text: string }; // 本轮新记入小蓝本的待确认条目
  };
  gateCleared?: boolean;           // 仅服务端确认首次达标时为 true
}
```

---

## 五、分阶段落地路线图：先夯实 Stage 0.5 底座，再跑通 Stage 1 Vertical Slice

游戏化是放大器而不是遮羞布：必须先解决阅读排版扁平、输入阻力、快捷键流与判分信任等前置摩擦，再叠加上伙伴与激励闭环。

### Stage 0.5：前置体验底座与 Gemini 级教学排版打磨（当前优先启动）
1. **教学排版与视觉层级升级（前端 `dt-src/web/`）**：
   - 修正 `blockquote` 强制中文斜体与灰字弱对比度问题（[RichMarkdownRenderer.tsx](../dt-src/web/components/common/RichMarkdownRenderer.tsx)、[globals.css](../dt-src/web/app/globals.css)）；
   - 激活 `[原文]` / `[推导]` / `[补充]` 分区视觉辨识度（恢复 `[推导]` 左侧步骤引导轨与标签微标），并新增语义 Callout（`[!KEY]` / `[!TIP]` / `[!WARN]`）；
   - 给 `.dt-math-display` 增加轻量公式舞台底板，桌面端将 `MathCopyButton` 移至右上角悬停/聚焦显隐（触屏保留独立触控条），消除公式下方冗余 `44px` 断层；
   - 修复 `MarkdownTypography.tsx` 中 `variant="compact"` 强制使用小字号 `font-serif` 导致中文解析发糊的问题，与 `dt-learning-prose` 体系对齐。
2. **输入、快捷键与短局流打通（前端 `dt-src/web/`）**：
   - 为 [PracticeSession.tsx](../dt-src/web/components/learning/practice/PracticeSession.tsx) 接入全键盘闭环（`1–4` 选选项/自评、`Enter` 提交、`H` 提示、`Space/N` 切下一题）、切题自动复位滚动与焦点；
   - 修复 [ReviewHome.tsx](../dt-src/web/components/learning/practice/ReviewHome.tsx) 丢弃首页 `limit` 的断点，支持固定 `3/5/10` 题清单；
   - 答题框/伙伴输入区增加学科常用符号快捷条（`∫ ∑ ∂ √ ≠ ⇒ ≈ ∈`）与剪贴板公式草稿直贴预览；流式未闭合 `$$`/` ``` ` 防闪烁兜底；执行轨迹 `AssistantActivity` 默认降噪折叠。
3. **教学结构化 Prompt 与判分公平性（后端 `dt-src/deeptutor/` · Codex 协同）**：
   - 放开 `executor.py` 第 1815 行教学分段与独立公式规则到常规问答/解析场景（先给直觉结论 → 短段与粗体锚点 → 对比表 → 步进公式+人话注释 → 轻量检验钩子）；
   - 增加数值/表达式等价容错判分与 `ungraded` 友好追问降级；后续补足全站带上下文原地召唤入口与 1 分钟零配置试学沙盒。

### Stage 1：Vertical Slice（最小完整好玩闭环）
- **Codex（后端 `dt-src/deeptutor/`）**：
  1. 在 `practice` 队列与结业接口补全固定 `limit` 清单支持，透出逐题真实下次复习日与真实进步对照摘要；
  2. 上线 1–2 个新版 4D 种子灵魂卡（建议先上 **「林屿」** + **「苏禾」**），并预置可校验的「请你审这一步」及 P0 级 **「红绿章审案官」** 结构化样题；
  3. 落地轻量 `FieldNotes`（支持局末生成 1 条待确认观察）与 `Chronicle` 反例句存储，支持按快照重放保障 `undo/voided`。
- **Antigravity（前端 `dt-src/web/`）**：
  1. 打通 `TodayReviewCard` 3/5/10 题固定小局与诚实结算页；
  2. 落地三档体验开关（纯净 / 极简手感 / 伙伴伴学）、`lib/feedback-sound.ts` 合成音与 `RewardPulseOverlay` 飘字/连击护盾；
  3. 为「林屿」「苏禾」与 1 个非人“器物精灵”上线书刊风 SVG 四态头像（拓展 `PartnerAvatar.tsx`），并在 [PracticeSession.tsx](../dt-src/web/components/learning/practice/PracticeSession.tsx) 接入真实掌握证据条、「请你审这一步」&「红绿章审案官」交互卡片、以及角落伴随伙伴微气泡（含小蓝本新观察一键确认）。

### Stage 2：完整 4 角色体系、P1 微玩法与 `MasteryStudy` 融合
- 补齐 **Vesper**（`!!` 妙手流，接入 `semantic_assessment.py` 的引文校验）与 **阿奇**（反向费曼 Boss 流，接管 `feynman_check`）；
- 上线 P0/P1 级微玩法：**定格现场词块重构**（接 `Reading` / 视频节点）、**三联锁定**（防蒙题概念辨析）与 **盲盒拆弹指挥**（阿奇专属反向表达）；
- 在 `LearningCockpitHero.tsx` 上线基于 `Chronicle` 的“差一步/未完反例”牵引卡，在 `PartnerMemoryPanel.tsx` 完成“TA 的观察小蓝本”全量 UI 改版。

### Stage 3：P2 沙盘/炼金玩法、多伙伴圆桌与桌面原生联动
- 接入 `PartnerGroup` 战后圆桌复盘剧场（自动总结并 `Pin` 到共享 `whiteboard`）；
- 依托 `prerequisite_ids`、`required_visual_tasks` 与 `visualize` 画布试水 P2 级 **概念炼金术**、**因果时间线沙盘** 与 **视界叠合/帕累托解谱**；
- 完善 `reading/` 与 [VideoLessonViewer.tsx](../dt-src/web/components/video-lesson/VideoLessonViewer.tsx) 的可选微检查点；
- 打通 `deeptutor-home/desktop/` Electron 任务栏进度条联动，并执行完整前端门禁（`npm run design:check && npm run contracts:check && npm run check:fast && npm run build`）与后端隔离/重放测试。

---

## 六、必要扩展与系统防崩坏保护（Must-Have Extensions）

若缺少以下 5 项配套机制，上述体验在长期使用或用户自定义场景中容易出现断层：

### 6.1 微玩法“自动弹药流水线”（Content Generation & Validation）
- **解决问题**：若「请你审这一步」「红绿章审案官」「定格词块」「三联锁定」全靠人工预置样题，内容很快消耗殆尽。
- **方案**：依托现有的出题引擎（`question/`、`reading/`、`topic_generation.py`）建立**“错题/原文自动变异管线”**：
  - 用户产生 `ErrorRecord` 后，后台异步派生“仅在关键一步埋入该常见错因的草稿题”或“边界审案单”；阅读完 PDF 节选时抽取机制句挖空术语生成「定格词块」。
  - **严格门禁**：自动派生题入局前必须通过程序规则/答案锚定校验，校验未通过不进入微玩法队列，降级为普通练习题。

### 6.2 记忆归属权分层与“旧缺陷划除仪式”（Memory Hygiene）
- **跨伙伴记忆归属**：明确区分两类记忆资产：
  - **伙伴私有记忆**（内部梗、赌约输赢、特定人设称呼）→ 绑定 `(owner_id, partner_id)`；
  - **用户客观认知资产**（已确认的 `FieldNotes` 认知癖好、《我们的反例册》）→ 绑定 `owner_id` 跨伙伴共享，切换伙伴时不丢失过往学习积累。
- **旧标签退场（划除仪式）**：若小蓝本记录某项老毛病，但后续同类题连续 N 次独立全对，系统触发一次轻量**“已克服归档”**仪式，让伙伴当面划掉这条旧观察，避免用户长期背负过时缺点标签。

### 6.3 情绪误判兜底与“降噪节流阀”（De-escalation & Cooldown）
- **高频节流（Cooldown）**：同一短局内非关键节点的角落微气泡设有冷却上限（每局最多 2–3 次），防止连对刷题时弹窗频繁跳动分散注意。
- **连错护主降刺协议**：当检测到用户连续答错 ≥ 2 题或同一题多次 `again` 时，即便是“林屿 / Vesper”这类冷峻/毒舌型伙伴，也必须强制切入**“托底温柔态”**——停止调侃吐槽，直接给出最小台阶线索，防止负面情绪叠加导致放弃。

### 6.4 自定义角色（Custom `SOUL.md`）兼容脚手架
- 面向在 [SoulPicker.tsx](../dt-src/web/components/partners/SoulPicker.tsx) / [SoulEditor.tsx](../dt-src/web/components/partners/SoulEditor.tsx) 自建或修改 `SOUL.md` 的用户：
  - **能力标签与反应包解耦**：把 4 种玩法流派（风控赌约 / `!!` 猎手 / 无痛热身 / 反向费曼）和 4 态 SVG 头像（含器物精灵）做成可独立选配的属性，自定义角色不会退化成哑巴；
  - **一句话捏魂向导**：用户输入一段人设描述，由服务端一键生成包含 4D 设定与 `voice_hooks` 的规范 `SOUL.md` 草案供审阅保存。

### 6.5 跨周 / 主题通关“节点仪式感”（Milestone Recap）
- 每当清空一个完整 `MasteryTopic`（或每周日复盘），由随行伙伴生成一页可收藏回看的**「共学战绩卷轴」**：汇总本周期攻克最久的一道翻盘题、新增的反例金句、以及观察小蓝本的前后对比变化，为长周期学习提供正式的高潮收官。

---

## 七、高价值可选扩展方向（Future Multipliers · 盘活既有模块）

以下方向可在 Stage 1–3 主线跑通后按优先级逐步接入，充分联动仓库里已有的成熟模块：

1. **联动 `Co-Writer` & `Notebook`：自动沉淀“战利品攻略手册”（*Minecraft* 创造物留存）**
   - 每当攻克完一个章节/主题，伙伴自动把该阶段写下的《反例册》、红绿章避坑条文与小蓝本核心提醒，编排成一篇结构清晰的 **`《个人避坑速查卡》`** 存入 `Notebook`，让用户既有内在掌握，又实实在在留下一份可复用的知识作品。
2. **联动 `voice/`：克制的“高光短语音播报”（*Persona 5* 听觉临场感）**
   - 依托仓库现有的 [voice.py](../dt-src/deeptutor/api/routers/voice.py) 与 `web/components/voice/`，后续可为 4 位角色配置极轻量的本地缓存短语音（仅在 `!! 妙手`、错题翻盘或结算页触发 1–2 秒短句，默认关闭、按需开启）。
3. **联动桌面壳 `deeptutor-home/desktop/`：极简“桌面伴读小窗（Mini Focus Widget）”**
   - 借鉴 *Spirit City: Lofi Sessions*，在 Electron 桌面壳增加一个可置顶/缩到屏幕边角的窄条伴读窗：内嵌 4 态 SVG 伙伴伴读状态、环境白噪音与番茄/3 题冲刺入口，成为低摩擦的日常启动器。
4. **联动 `channels/`（微信/IM）：碎片“1 分钟轻副本”**
   - 利用伙伴已有的微信/IM 通道，在用户主动订阅的通勤/午休时段推送 1 道纯文本版 **「请你审这一步」** 或 **「盲盒拆弹」**，回复拆坑后直接回写桌面端 `Chronicle` 与复习进度。
5. **联动 `multi_user/`：熟人小圈子的“陷阱题互考”（*Mario Maker 2* 延伸）**
   - 依托现有的 `multi_user/` 多用户体系，未来支持学习小组/好友之间把自己《反例册》里的坑打包成 1 道挑战题互相试玩（比拼谁能零提示避坑），用熟人趣味切磋替代全服排行榜内卷。

---

## 八、外部 AI 陪伴竞品实证对照：《鹅次元》的借鉴与避坑锚点

结合腾讯近期测试的 PC 端 AI 游戏陪伴 Agent **《鹅次元》** 的公开架构与测试用户真实反馈，本方案进一步确立以下 4 项实证参考与工程红线：

### 8.1 直接借鉴项（验证有效的体验方向）
1. **“有真实瑕疵 + 分领域偏科”的人设**：如《鹅次元》中自称“青铜大高手”的夏夏与分游戏擅长的多角色设定，印证了“林屿 / Vesper / 苏禾 / 阿奇”必须具备各自鲜明的弱点与擅长题型分工。
2. **PC ⇄ 移动 IM 的同记忆跨端连接**：《鹅次元》通过“PC 陪伴 + 手机 QQ 好友记忆互通”显著提升留存；`Sdeeptutor` 已内置 `partners/channels/`（微信等 IM 通道），后续可直接打通 `Chronicle` 与碎片轻副本（对应第 7 章第 4 条）。
3. **“时刻”纪念品化**：《鹅次元》支持把陪伴瞬间定格为“时刻”留存；对应到本方案，在 `Chronicle` 完成跨周错题翻盘或写下经典反例时生成可收藏的「高光记忆卡片 / 战绩卷轴」。

### 8.2 必须规避的 4 个深坑（实证红线）
1. **规避“只陪看、不干活”的噪音挂件**：测试玩家吐槽外部陪看 AI 无法参与实际机制、专注时反而变成干扰噪音。因此 DeepTutor 伙伴**必须拥有机制改变权（Ludic Utility）**——通过递线索、发起「请你审这一步」、小蓝本战前预警与反向费曼实质介入解题。
2. **规避“嘴硬人设没有情绪熔断”**：玩家连败受挫时，夏夏继续“嘴硬指责决策问题”会直接引发逆反。这直接锁定了本方案第 6.3 节 **“连错 ≥ 2 题强制切换托底温柔态”** 为不可妥协的红线。
3. **规避全桌面截屏的隐私焦虑**：外部陪看需捕获整个桌面，导致用户必须提前藏起隐私窗口；`Sdeeptutor` 应充分发挥**应用内原生结构化共享视域**的优势（只读取当前题目、PDF 页码与作答状态），零桌面窥探感、零准备摩擦。
4. **规避持续多模态视觉/语音轮询的高算力成本**：《鹅次元》依赖持续截屏视觉推理与语音流导致“星币能量”消耗压力；本方案坚持**高频微反馈走事件驱动 + 四态 SVG + 本地 `voice_hooks`（零额外 LLM 成本）**，仅在认知拐点与复盘时按需调用模型。

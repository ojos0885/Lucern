# TARN R80–R81 活人伙伴与双向记忆引擎总规

> **制定日期**：2026-11-22  
> **前置基线**：`main` `0003c24`（R74–R79 全部合并）  
> **决策依据**：五轮红队深挖（V1→V5）+ 7 项 `/grill-me` 锁定决策

---

## 一、 7 项锁定设计决策（D1–D7）

1. **D1 · 角色阵容与无感升级**：彻底下线 `zhouchi`（周迟，老实例保留只读历史并温和降级头像至 `classic`）；锁定重铸后的 **5 位非工具人素颜活人伙伴**（林屿 / 苏禾 / Vesper / 阿奇 / 墨盏）；对仍使用旧版官方默认模板的种子伙伴自动无感升级至新版活人灵魂，用户手改过的 `SOUL.md` 保持不动。
2. **D2 · 学习隔离帘（Study Curtain）与同一灵魂递工具**：日常朋友态（`companion_life`）默认完全拉上隔离帘（0 注入任何学习进度/FSRS 逾期数/教学排版/学习工具）；提供默认关闭的「生活里程碑见证」开关（仅祝贺正向大节点，永不催学）；用户显式提问学科题或切入「共学态（`study_coop`）」时保留同一好友口吻，仅按需递出知识工具与微调温度。
3. **D3 · 微信级交互节奏与多气泡**：默认开启自适应入站连发合并（短碎片 `1.6s` / 完整句 `300ms` + 思考期软合并）+ 出站安全 `\n<msg/>\n` 渐进短气泡（1–3 条）+ `STICKER_ONLY`（0 字纯表情包气泡）与 `TEXT_THEN_STICKER`（先字后图错峰弹出），均提供单条/多条偏好开关。
4. **D4 · 野生表情包偷图隐私门禁**：混合安全策略——表情包面板上传/发送自动入库（动态 WebP 保活 + 首尾帧拼图单次 VLM 标注 + SHA-256 去重 + 100 张 LRU + 12 轮单图冷却）；日常聊天图片默认需手动点「收进 TA 的表情包」，可选开启「自动识别梗图偷图（含 VLM PII/人脸拦截门禁）」。
5. **D5 · BYOK O(1) 预算与弹性扩容**：默认「标准均衡模式」——`companion_life` 自动关闭 DeepSeek-R1/Qwen3 思考链（`study_coop` 自动恢复）+ 16 轮三合一批量提炼（优先独立副模型或硅基流动低价模型，无则安全复用主模型）+ 灰区按需 `bge-m3`/Rerank + 后台月度 50 万 Token 硬熔断；常态 O(1)、10% 深聊与显式回忆自动弹性扩容、原始情景记忆永不删细节；支持一键切换「零后台费纯本地模式」与「高精模式」。
6. **D6 · 极克制低频朋友留信**：R81 实现且默认开启——仅在存在到期 `Open Loop` 惦记或沉默 4–7 天时于聊天窗静留 1 条极短未读好友消息；每周硬上限 `≤ 1` 次、23:00–08:30 静默、零学习催促、可一键关闭。
7. **D7 · 严格伙伴记忆隔离与酒馆无损导入**：严格按 `(partner_id, user_id)` 完全隔离记忆与关系阶段；SillyTavern V2/V3 角色卡无损导入（彻底摘除 `sanitize_romance_or_rp_soul` 催学强塞，直接将内嵌 `character_book` 导进该伙伴 Layer 3 `Shared Lore`）。

---

## 二、 分阶段实施蓝图

### 阶段一：R80 · 活人灵魂重铸、五维语体引擎与微信级交互（分支 `feat/r80-living-companion-voice-and-ux`）

1. **Batch 80.1 · 删周迟 + 5 角色重铸 + 彻底解绑学习闭环 + 阶梯分桶缓存**
   - 移除 `zhouchi`（周迟）种子卡片与前端推荐位，老实例只读与温和头像降级。
   - 重铸 `souls_catalog.py` 5 位素颜棱角活人伙伴（林屿 / 苏禾 / Vesper / 阿奇 / 墨盏），完整编译 4D 字段至 `SOUL.md v2`，新增旧官方模板哈希比对自动无感升级（绝不覆盖用户手改内容）。
   - `LoopPromptAssembler` + `ChatCapability` + `AgenticChatPipeline` + `PartnerRunner`：
     - `companion_life` 彻底跳过 `runtime_policy`、`loop.system`、`evidence_reasoning_policy`、`partner_turn_policy` 与学习工具挂载，自动透传 `reasoning_effort="none"` 关闭思考链；
     - `study_coop` 保留同一静态 `SOUL.md v2` 口吻，仅按需挂载知识工具并恢复推理（温度 `0.45`）；
     - 彻底移除 `len >= 140` 和 `has_image` 强切解题、彻底移除闲聊 2/5 轮强制催学与 `sanitize_romance_or_rp_soul` 催学劫持；
     - 尾部瞬态块 `companion_ephemeral_tail` 附着在单轮请求载荷（不写历史、兼容多步 Tool Loop、保 `messages[0]` 100% KV Cache）；
     - `sessions.py` 升级为水位线门控的 `30→18` 逻辑回合阶梯分桶截断（保 90%+ 历史前缀 KV Cache）。

2. **Batch 80.2 · 活人语体 × 动作规划 × 表情/表情包双轨引擎 + 20 场景评测**
   - 新增 `deeptutor/services/partners/companion_voice.py`（注册至 `tarn_core/manifest.py`）：
     - **引擎 A**：7 动作概率规划器 + 5 角色差异化权重矩阵 + 主模型隐性悲伤绝对否决权；
     - **引擎 B**：每角色 50+ 条双语声纹语料池（`<voice_cadence_only do_not_copy_events="true">` 防内容串味）+ 8 轮冷却抽样（与贴纸候选错峰注入防指令诅咒）；
     - **引擎 C**：四层词库 + 四类反套话黑名单 + 落盘前安全去孤立句号（仅 `drop` 角色纯文本，跳过代码块/公式/深聊）+ 生活看图朋友视角提示。
   - 升级 `stickers.py` & `live_desk.py`：24 内置贴纸切分 `daily(16)` / `study_coop(8)`、5 角色专属 Emoji/贴纸人格矩阵与单图 12 轮冷却、严禁营销号 Emoji 与中文误用 `🙂`、支持 `STICKER_ONLY`（0 字纯发图）与先字后图解耦。
   - 新增 `tests/services/test_companion_realism_eval.py`（20 场景自动化活人感回归评测）。

3. **Batch 80.3 · 前端微信级交互与去工具人 UI 重塑**
   - `PartnerChat.tsx`：移除输入框上方常驻学习督促条、日常气泡隐藏「存笔记/记坑点/考考我」三连按钮（收进更多菜单或仅共学态展示）；支持自适应入站连发合并（`1.6s` 短碎片 / `300ms` 完整句 + 思考期软取消重合并）、安全 `\n<msg/>\n` 渐进短气泡、`0字纯表情包` 与先字后图错峰气泡渲染、单条/多条与「生活里程碑见证」开关。
   - `QuickPartnerSetup.tsx`、`partner-study-presets.ts`、`PartnerIcebreaker.tsx`、`EditorialPartnerAvatar.tsx`：清理英文教学覆写与“15 秒共学契约”，升级为活人第一句自然破冰与去周迟清理。
   - 严格双语 `en` / `zh`（100.0% `i18n:check`）+ 全量前后端门禁。

### 阶段二：R81 · 双向四层向量记忆引擎、野生偷图与透明记忆本（分支 `feat/r81-bidirectional-vector-memory-and-stickers`）

1. **Batch 81.1**：维度隔离异步 `companion.sqlite3`（Living Ledger ≤320 tokens + 10 版本快照回滚 + 双时态事实 + Open Loops + Partner Self-Memory & 平行生活线 + 原始 Episode 永不删细节 + `FTS5` / 硅基流动 `bge-m3` / 灰区按需 `bge-reranker-v2-m3` + **MMR `λ=0.65` 去扎堆多样性重排** + Sticky/Cooldown + 深聊/显式回忆弹性扩容）+ `last_consolidated_seq` 水位线门控与启动补提。
2. **Batch 81.2**：16 轮三合一后台串行提炼队列（跨轮证据锚定 + `owner` 三分类 + 玩笑过滤 + 短期琐事滤网 + `learned_expressions` 习得）+ 野生表情包偷图库（PII/人脸门禁 + 动态 WebP 保活 + 首尾帧 VLM 标注 + SHA-256 去重 + 100 张 LRU + 12 轮冷却）+ 酒馆 V2/V3 `character_book` 无损导入 `Shared Lore` + 3 档 BYOK 预算模式与月度 50 万 Token 硬熔断 + 低频朋友留信。
3. **Batch 81.3**：升级前端「TA 记住的我们」四页签透明管理面板（近期活页 & 一键回滚 / 共同回忆搜索与钉选 / 私密暗号与世界书 / 表情包收藏夹与偷图授权）+ 伙伴预算设置面板 + 全量前后端门禁。

---

## 三、 严格门禁
- 仅保留 `en` / `zh` 严格双语（`npm run i18n:check` 100.0% strict）。
- `tarn_core` 零反向导入 `deeptutor.api`。
- 零秘密与运行期数据入库；每阶段全部单测、构建与体积预算全绿后经确认推送并合并至 `origin/main`（`ojos0885/Sdeeptutor`）。

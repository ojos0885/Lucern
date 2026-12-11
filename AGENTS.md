# Sdeeptutor (`Lucern · 澄灯`) Monorepo Agent Rules

本仓库由根级协作总规与子目录工程规范共同约束：
- 后端/前端/桌面核心架构与工程技能索引见 [dt-src/AGENTS.md](dt-src/AGENTS.md)。
- 跨层工程术语见 [dt-src/CONTEXT.md](dt-src/CONTEXT.md)，视觉与交互规范见 [dt-src/DESIGN.md](dt-src/DESIGN.md)。
- 前端 UI/UX v3.0 唯一权威守则与分工规则见 [.agents/rules/ui-design-guidance.md](.agents/rules/ui-design-guidance.md)（合并 v1.0 视觉工艺宪法 + Batch E 抛光 + 16 组 96/96 语义色 + 4 档动效 `micro/short/medium/long` + 统一书本引擎 IA + 全栈四级 KaTeX 红线；严禁引入 GSAP）：
  - **设计语言与按需命令**：[impeccable](.agents/skills/impeccable/SKILL.md)
  - **判断原则**：[skills-for-design-engineers](.agents/skills/skills-for-design-engineers/SKILL.md)
  - **小而准确的交互优化**：[transitions-dev](.agents/skills/transitions-dev/SKILL.md)
  - **Lucern 前端工程契约（v3.0）**：[deeptutor-ui](dt-src/.agents/skills/deeptutor-ui/SKILL.md)

## 大阶段开发后强制深度评估门禁（Mandatory）

每当完成一个**大阶段开发**（Milestone、多批次功能合入、新子系统上线、跨端同步/安全变更或发布候选前），**禁止直接宣布阶段完工或直接开启下一大阶段开发**，必须先执行强制深度评估门禁：

1. **必须读取并执行规则与规程**：
   - 门禁规则：[.agents/rules/post-milestone-audit.md](.agents/rules/post-milestone-audit.md)
   - 完整执行规程：[dt-src/.agents/skills/deeptutor-milestone-audit/SKILL.md](dt-src/.agents/skills/deeptutor-milestone-audit/SKILL.md)
2. **必须切换红队与苛刻真实用户视角**：以真实用户痛点、最新竞品与学习科学检索资料、以及**源码级逐行核查**（而非仅读 README/注释/自造测试）为唯一依据，严禁顺着开发叙事报喜不报忧。
3. **6 项红线一票否决 + 客观硬封顶防虚高**：安全边界漏洞、同步/数据丢失、真智能断链或隐式调用风暴、首屏/旗舰场景 UX 严重退化或品牌分裂、合成玩具/Mock 假基准或全量测试标红、违背真实用户验证门禁——命中任意一项即判 **`NO-GO`** 并触发客观分数封顶。
4. **修类不修点 & 零挑拣门禁**：每个 P0/P1 修复必须沉淀为全仓扫描型不变量测试（`dt-src/tests/invariants/`、`dt-src/web/tests/invariants/`），并通过全量 `pytest tests/`、`npm run check`（零跳过）与 5 条真实进程黄金黑盒链路验证；施工与放行打分必须物理隔离，严禁同上下文自审通关。
5. **必须沉淀可追溯审计文档**：将评估结论、8 维量化打分与可执行整改方案归档至 `docs/audits/YYYY-MM-DD-<milestone>-audit.md`，随后执行 [dt-src/AGENTS.md](dt-src/AGENTS.md#post-round-cleanup--disk-hygiene-mandatory) 的清理与磁盘卫生要求。

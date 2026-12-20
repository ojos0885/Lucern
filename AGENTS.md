# Sdeeptutor (`Lucern · 澄灯`) Monorepo Agent Rules

本仓库由根级协作总规与子目录工程规范共同约束：
- 后端/前端/桌面核心架构与工程技能索引见 [dt-src/AGENTS.md](dt-src/AGENTS.md)。
- 跨层工程术语见 [dt-src/CONTEXT.md](dt-src/CONTEXT.md)，视觉与交互规范见 [dt-src/DESIGN.md](dt-src/DESIGN.md)。
- 前端沿用 [DESIGN.md](dt-src/DESIGN.md) 和 [deeptutor-ui](dt-src/.agents/skills/deeptutor-ui/SKILL.md)。保留双主题、可访问性、公式、引文与现有动效栈，禁止 GSAP。按具体视觉问题选用可用的设计技能。
- 同名历史工作树不自动继承。引用缺失时核实版本、记录差异，继续执行可核实的约束。

## 大阶段开发后强制深度评估门禁（Mandatory）

每当完成一个**大阶段开发**（Milestone、多批次功能合入、新子系统上线、跨端同步/安全变更或发布候选前），**禁止直接宣布阶段完工或直接开启下一大阶段开发**，必须先执行强制深度评估门禁：

1. **必须读取并执行规则与规程**：
   - 本文件列出门禁。若有同版本的补充规则，核实其来源后采用，不能以缺失引用免除验证。
   - 完整执行规程：[dt-src/.agents/skills/deeptutor-milestone-audit/SKILL.md](dt-src/.agents/skills/deeptutor-milestone-audit/SKILL.md)
2. **必须切换红队与苛刻真实用户视角**：以真实用户痛点、最新竞品与学习科学检索资料、以及**源码级逐行核查**（而非仅读 README/注释/自造测试）为唯一依据，严禁顺着开发叙事报喜不报忧。
3. **6 项红线一票否决 + 客观硬封顶防虚高**：安全边界漏洞、同步/数据丢失、真智能断链或隐式调用风暴、首屏/旗舰场景 UX 严重退化或品牌分裂、合成玩具/Mock 假基准或全量测试标红、违背真实用户验证门禁——命中任意一项即判 **`NO-GO`** 并触发客观分数封顶。
4. **修类不修点 & 零挑拣门禁**：每个 P0/P1 修复必须沉淀为全仓扫描型不变量测试（`dt-src/tests/invariants/`、`dt-src/web/tests/invariants/`），并通过全量 `pytest tests/`、`npm run check`（零跳过）与 5 条真实进程黄金黑盒链路验证；施工与放行打分必须物理隔离，严禁同上下文自审通关。
5. **必须沉淀可追溯审计文档**：将评估结论、8 维量化打分与可执行整改方案归档至 `docs/audits/YYYY-MM-DD-<milestone>-audit.md`，随后执行 [dt-src/AGENTS.md](dt-src/AGENTS.md#post-round-cleanup--disk-hygiene-mandatory) 的清理与磁盘卫生要求。

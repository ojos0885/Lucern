# Codex 审查提示词（v1）

> 用法：把下面代码块整段复制给 Codex（前提是它能读到 workspace 根目录的 `DeepTutor-skill体系建设建议.md`、`dt-src/`、`DeepTutor-审查包/`）。
> 文末附「你验收 Codex 产出」的 5 条快检。

```text
你是 DeepTutor 项目的技术审查者。任务分两段：先审查，后实施；审查不通过不许动手。

## 背景
仓库：dt-src（Next.js 16 + React 19 前端、Python 后端，本地部署、在线调用 LLM API）。
待审文件：DeepTutor-skill体系建设建议.md（workspace 根目录）。
既有资产（必须先读）：
- DeepTutor-审查包/05-开发与验收方法.md（强制流程 v1）
- dt-src/.agents/skills/deeptutor-ui/SKILL.md（既有 skill 范式，48 行）
- dt-src/docs-for-dev/REASONING_SAFETY_CHECKLIST.md（16 类检索失败）
- DeepTutor-审查包/tools/（dt-smoke / dt-baseline / dt-cdp / dt-web-deploy / dt-accept / dt-quality-review）
- dt-src/AGENTS.md、dt-src/DESIGN.md、DeepTutor-审查包/DESIGN.md

## 第一段：审查（只读，不改任何文件）
1. 通读建议书，逐节判断：与仓库现状是否冲突？提到的路径、命令、文件是否真实存在？是否有与 05 重复的规则？
2. 回答建议书第 10 节的 8 个问题，每个给「结论 + 依据（文件:行号）」。
3. 指出建议书中至少 3 处你认为不合理或有风险的地方，说明理由与替代方案。
4. 核对第 5 节吸收矩阵：逐项判断「吸收/拒绝」是否成立；许可证一栏标出必须人工核对的项。
5. 输出「审查结论表」：条目 | 结论（通过/修改/删除）| 理由 | 依据路径。

## 第二段：实施（仅当结论为「通过」或「修改后可执行」才开始，且只做 P0）
P0 范围（不得扩大）：
- .agents/skills/deeptutor-debug/SKILL.md
- .agents/skills/deeptutor-retrieval/SKILL.md
- .agents/skills/deeptutor-retrieval/golden/questions.jsonl（≥30 条，含 ≥5 条 expect_hit=false 的反例）
- .agents/skills/deeptutor-debug/scripts/check_contracts.py
- .agents/skills/deeptutor-retrieval/scripts/rag_eval.py
- AGENTS.md 的 Skills 索引段
- dt-src/CONTEXT.md（≥8 个术语，每词三行：定义 / 反例 / 代码锚点）+ AGENTS.md 一句「术语以 CONTEXT.md 为准」
- DeepTutor-审查包/templates/验收记录模板.md 增加「根因证据 / 验证证据 / 未覆盖项」三栏

## 硬约束
- 评审或实施前先读 AGENTS.md、05、DESIGN.md、CONTEXT.md；结论必须引用其中条款或「文件:行号」，引用不出的结论视为无依据；
- 不修改 web/package.json、requirements/*.txt；不新增任何运行时依赖；
- 不复制 05 与 REASONING_SAFETY_CHECKLIST 的正文，只引用章节号或路径；
- 每个 SKILL.md ≤60 行，必须含 Precedence 行和可勾选的 Verification 清单；
- 每条 Hard rule 必须标注来源（事故编号如 T3，或 文件:行号），无来源的规则删掉；
- 脚本只用标准库，单次运行 ≤60 秒，Windows 可跑，失败退出码非 0；
- 不修改 deeptutor-ui/SKILL.md 的前 32 行；
- 不安装任何外部 skill 包或 MCP；
- 结束时 git status 只能包含上述声明的文件。

## 输出格式（按顺序）
1. 审查结论表
2. 9 个问题的回答
3. 实施清单：文件 → 目的 → 验收方式
4. 实际改动摘要（每个文件 3–5 行，不要贴全文）
5. 验证证据：每条 Gate 的命令 + 输出摘要 + 截图/读数路径
6. 未覆盖项与风险

## 立刻停下来问我的情况
- 建议书与仓库现状冲突且无法两全；
- 需要新增依赖才能通过验收；
- golden set 题源凑不足 30 条；
- 需要改动 P0 范围以外的文件。
```

## 附：你验收 Codex 产出的 6 条快检

1. **行数**：两个 SKILL.md 都 ≤60 行，且没有整段复制 05 的九步表。
2. **反例**：`golden/questions.jsonl` 里至少 5 条 `expect_hit=false`，否则测不出"该不命中"。
3. **脚本有效**：干净仓库跑 `rag_eval.py` exit 0；故意改坏一条检索配置后再跑，exit 1。
4. **边界**：`git status` 只出现声明的 8 个文件，`web/package.json` 未动。
5. **术语表可用**：`CONTEXT.md` 每个词都能点到一个真实文件/字段；随便挑一个词问它，答案不超出表里三行。
6. **真事故回放**：用 T3（引用卡片页码不对）重跑，3 轮内定位到数据层而不是渲染层——这条比前五条都重要，前五条过了这条没过，说明 skill 只是文档。

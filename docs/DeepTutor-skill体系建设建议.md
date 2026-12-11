# DeepTutor Skill 体系建设建议（v0.1 · 交 Codex 审查）

> 目的：把散落在 `AGENTS.md`、审查包 05、`REASONING_SAFETY_CHECKLIST`、`deeptutor-ui` 以及一批外部项目里的规则，收成一套**可触发、可脚本化、可验收**的 skill 体系。
> 本文件只给方案与验收标准，不含实现代码。审查通过后再落地。
> 阅读顺序：0 → 4 → 5（外部项目吸收是重点）→ 9（Codex 执行清单）。

---

## 0. 一页摘要

**目标**：6 个 skill + 1 个索引 + 4 个新脚本。覆盖调试验收、检索质量、阅读器坐标、网络韧性、供应链安全、UI 审查。

**不做什么**：
- 不做一个大而全的 skill（规则必然稀释）；
- 不并列两套同义规则（05 与 skill 只能有一个 owner）；
- 不引入任何产品运行时依赖（skill 只是给 AI 读的指令，脚本只做检查）；
- 不整包安装外部 skill 仓库（只吸收结构与清单，见 §5）。

**成功标准**（3 个月后对比基线）：
1. 同类 bug 复发率（T1/T3 那类静默失败再次出现的次数）；
2. 首轮定位命中率（一次诊断就指到正确层的比例）；
3. 验收证据缺失率（交付时缺截图/缺读数的比例）。

**交付物**：`.agents/skills/` 下 5 个新 SKILL.md + 1 个扩展、5 个脚本、`AGENTS.md` 索引段、验收模板修订、`THIRD_PARTY_NOTICES.md` 增补。

---

## 1. 现状盘点（必须复用，不要重写）

| 资产 | 位置 | 现在的角色 | 在体系中的位置 |
|---|---|---|---|
| `AGENTS.md` | 仓库根 | 总纲；第一段已显式指向 `deeptutor-ui/SKILL.md` | **索引层**：只放「任务 → 读哪个 skill」+ 3 条铁律 |
| `deeptutor-ui/SKILL.md` | `.agents/skills/` | 48 行的既有范式：硬规则 + 点名真实文件 + Review 段 | **范式基准**：新 skill 照此形状写 |
| 开发与验收方法 v1 | `DeepTutor-审查包/05-开发与验收方法.md` | 三条铁律、九步链路、反模式清单、现场工具、收尾三件套、UI 附加规范 | **流程唯一源**：`deeptutor-debug` 正文是它的可触发封装，不另写一套 |
| 推理与安全检查清单 | `dt-src/docs-for-dev/REASONING_SAFETY_CHECKLIST.md` | 4 类失败模式、16 类检索失败、证据收集、issue 模板 | **知识库**：作为 `deeptutor-retrieval` / `deeptutor-debug` 的 `references/` |
| 现场工具 | `DeepTutor-审查包/tools/`：`dt-smoke.py`、`dt-baseline.py`、`dt-cdp.py`、`dt-web-deploy.py`、`dt-accept.py`、`dt-quality-review.py`、`dt-model-check.py` | 冒烟、基线、CDP 读数、部署、20 个固定题号验收 | **机器层**：skill 的验证步骤直接调用它们 |
| 设计令牌 | `DeepTutor-审查包/DESIGN.md` → `design_lint.py` → `globals.css` | 颜色/字号/动效的唯一来源，反向同步禁止 | 视觉唯一源；`deeptutor-ui` 已覆盖 |
| 验收模板 | `DeepTutor-审查包/templates/验收记录模板.md` | 发现→改法→读数→反例→收尾五段 | 证据格式；所有 skill 的 Verification 都引用它 |
| 固定验收用例 | `DeepTutor-审查包/tools/dt-accept-cases.json` | 20 个固定题号 | **golden set 的起手素材**，不必从零造 |

结论：**这套体系 70% 的内容已经存在，只是没有「触发机制」和「脚本化」**。本方案不新增知识，只做分层、绑定与验收。

---

## 2. 设计原则

- **P1 单一 owner**：一个主题只有一个 skill 写死规则，其它地方只引用链接。
- **P2 三层结构**：索引层（AGENTS.md）/ 能力层（SKILL.md）/ 机器层（scripts），缺一层就会退化成散文。
- **P3 渐进披露**：SKILL.md 正文 ≤ 60 行；细节进 `references/*.md`，正文用一张表指过去。
- **P4 可追溯**：每条 Hard rule 必须能对应一次真实事故（T1/T3/T4/补丁丢失…），写不出来就删。
- **P5 只引用不复述**：DESIGN.md、05、安全清单的内容一律链接引用，不复制段落。
- **P6 外部只吸收结构**：见 §5，注明来源，不复制原文，许可证逐仓库核对。

---

## 3. 目标结构

```
REPO: dt-src/
├── AGENTS.md                      # 加「Skills」索引段（§11.A）
├── CONTEXT.md                     # 共享术语表（§4.7，P0 交付物）
└── .agents/skills/
    ├── deeptutor-ui/              # 已有，只扩 Review 矩阵
    ├── deeptutor-debug/
    │   ├── SKILL.md
    │   ├── references/repro.md
    │   └── scripts/check_contracts.py
    ├── deeptutor-retrieval/
    │   ├── SKILL.md
    │   ├── golden/questions.jsonl
    │   ├── references/failure-patterns.md   # 指向 docs-for-dev 的 16 类
    │   └── scripts/rag_eval.py
    ├── deeptutor-reader/
    │   ├── SKILL.md
    │   └── scripts/check_page_offset.py
    ├── deeptutor-network/
    │   ├── SKILL.md
    │   └── scripts/check_retry_matrix.py
    └── deeptutor-security/
        ├── SKILL.md
        └── scripts/scan_egress.py

WORKSPACE:
DeepTutor-审查包/
└── templates/验收记录模板.md      # 加「根因证据 / 验证证据 / 未覆盖项」三栏
```

**发现机制**：沿用现状——`AGENTS.md` 显式写「read `.agents/skills/xxx/SKILL.md`」，不依赖自动发现（`deeptutor-ui` 就是这么生效的）。§11.A 给索引段草案。

---

## 4. 六个 skill 的规格

通用前端格式（照抄 `deeptutor-ui`）：

```yaml
---
name: deeptutor-debug
description: 一句话说清「什么时候触发、做什么、不做什么」，含具体触发词。
---
```

正文骨架（六个 skill 统一）：

```
## When to use / When not to use
## Hard rules（3–6 条，祈使句，不带解释）
## Procedure（编号步骤，每步有产物）
## Verification（可勾选清单 + 必须留下的证据）
## Escalate（什么情况下停下来问人）
```

### 4.1 `deeptutor-debug`

- **触发**：报 bug、回归、静默失败、"改完没效果"、任何 UI 读数与预期不符。
- **不触发**：纯新增功能（走 retrieval/ui 的 skill）。
- **Hard rules**（吸收 05 三条铁律 + superpowers 结构）：
  1. 先有末端读数，再谈哪一跳；没有真实窗口/接口证据不动代码；
  2. 每个 `filter/guard/catch` 必须有可见失败路径；
  3. 不猜坐标系与单位，契约要落到代码与读数；
  4. 最小改动，先数据后渲染；
  5. 复验「第二次进入 / 刷新 / 返回」。
- **Procedure**：05 的九步链路（直接引用，不重写），每步给产物与合格证据。
- **外部来源**：superpowers 的 `systematic-debugging`（四阶段）、`root-cause-tracing`、`verification-before-completion`、`defense-in-depth`——**只吸收步骤结构**。
- **脚本**：`check_contracts.py`——检查页号基数与偏移、bbox 坐标空间、矩形形状（`[x0,y0,x1,y1]` vs `[x,y,w,h]`），并用越界值反证必须被拒绝。
- **DoD**：用历史 T3 事故回放一次，能在 3 轮内定位到「数据层」而非「渲染层」；脚本在干净仓库上 exit 0，注入错误后 exit≠0。

### 4.2 `deeptutor-retrieval`

- **触发**：改切分/embedding/重排/检索范围（本书/仅本节/已选资料/允许联网），或回答"引用了不相干段落"。
- **Hard rules**：
  1. 改检索必须跑 golden set，没有基线数字不算完成；
  2. 两条轨分开评：本地检索（本书/本节/已选）与联网检索（允许联网），指标不同；
  3. "没命中"与"命中但没用"必须能区分（分层诊断）；
  4. 引文页码必须能由 chunk 反查到「印刷页 / PDF 页」，两者差 13 页是契约不是 bug。
- **references**：指向 `docs-for-dev/REASONING_SAFETY_CHECKLIST.md` 的 16 类失败（不复制）。
- **脚本**：`rag_eval.py`——读 `golden/questions.jsonl`，输出 recall@k、page-hit、citation precision；与基线比，退化则 exit≠0。
- **外部来源**：rag-eval-workflow 的 golden set / 回归门禁 / 分层诊断（ingestion→chunk→retrieval→rerank→generation）。
- **DoD**：`golden/questions.jsonl` ≥ 30 条，含 ≥5 条"应明确不命中"的反例；跑一次能出基线 json。

### 4.3 `deeptutor-reader`

- **触发**：阅读器、引用跳转、高亮、扫描件、页码显示。
- **Hard rules**：
  1. 双页码契约：`PDF 页 = 印刷页 + 前置页数`，任何显示都必须标明是哪一种；
  2. 高亮只走「chunk 原文 → 文本层匹配」，bbox 仅在坐标校验通过时使用；
  3. 扫描件必须给退化提示，不能假装有文本层；
  4. 返回对话要带回定位上下文。
- **脚本**：`check_page_offset.py`——单测页码换算与越界（0 页、超出总页数、前置页为负）。
- **外部来源**：anthropics/skills 的 pdf skill（坐标空间、旋转、无文本层退化）。
- **DoD**：前置页数变化时测试跟着变；越界输入被拒绝而不是显示"第 1 页"。

### 4.4 `deeptutor-network`

- **触发**：动 provider、stream、重试、超时、缓存、账本，或用户报"卡住/一直转圈/重复扣费"。
- **Hard rules**：
  1. 六类故障各有可见出口：429（读 Retry-After）、超时（三段分开）、5xx、4xx 不重试、半流中断、证书/代理；
  2. 重试计入账本；
  3. 模型不可用时阅读器/题本/已缓存会话仍可用；
  4. 外发字段有清单，日志不落原文。
- **脚本**：`check_retry_matrix.py`——注入 429/500/超时/半流，断言状态机与用户可见提示。
- **外部来源**：无直接对应，自建；结构参考 spec-kit 的"记录验证"。
- **DoD**：六类故障各一条截图；`usage_ledger` 里能看到重试消耗。

### 4.5 `deeptutor-security`

- **触发**：装第三方 skill/MCP、改凭据、新增外发字段、发布前。
- **Hard rules**：
  1. 任何社区包先扫后装（网络/文件/命令/依赖四类风险）；
  2. API key 只在配置层，日志与错误信息不得带出；
  3. 教材正文、学生信息、本机路径的发送要有字段表；
  4. 自动化脚本（启动器、自启、端口避让）按"爆炸半径"评审。
- **脚本**：`scan_egress.py`——静态列出所有外发调用点（requests/openai/http）及其字段，人工确认。
- **外部来源**：skill-security-scan（扫描维度）、security-review-skill（双通道评审）、natolitech/security-skill（威胁建模清单）。
- **DoD**：`scan_egress.py` 输出可作为发布前 review 附件；`THIRD_PARTY_NOTICES.md` 有新增条目。

### 4.6 `deeptutor-ui`（扩展，不新建）

在现有 48 行基础上只做两件事：
1. Review 段扩成矩阵：5 主题 × 中/英 × 390/1440 × 两种动效，标明必跑的 8 个组合；
2. 吸收 Vercel Web Interface Guidelines 的审查项（焦点可见、aria、对比度、表单错误、`prefers-reduced-motion`），与 05 §6.3 的验收 8 条对齐，不重复。

**明确拒绝**：ui-ux-pro-max 的"生成设计系统"能力，会和 DESIGN.md 打架。

### 4.7 `CONTEXT.md`（共享术语表，非 skill，P0 交付物）

来源：mattpocock/skills 的 `grill-with-docs`（只取「建共享语言」这一条做法，不装它的 53 个 skill）。

DeepTutor 的黑话密度高，同一个词在代码、UI、文档里含义还不完全一致：

| 术语 | 一句话定义 | 避免说法 | 代码锚点 |
|---|---|---|---|
| capability | 接管整轮的多阶段能力（如 math_animator） | "插件""功能" | `deeptutor/core/capability_protocol.py` |
| tool | 单次调用、由 LLM 选择的能力 | "接口" | `ToolRegistry` |
| turn / session / branch | 一轮 / 一次会话 / 会话分叉 | 混用"对话" | `TurnApplicationService` |
| scope | 本次提问允许检索的范围（本书/仅本节/已选资料/允许联网） | "模式""权限" | 前端 ScopePicker |
| chunk | 检索的最小文本单元 | "段落""切片"（可能指不同粒度） | `deeptutor/services/rag/` |
| printed page / PDF page | 书印页码 / 文件页码（差前置页数） | "页码"（必须二选一） | `check_page_offset.py` |
| citation locator | 引用定位（页 + 偏移 + 文本层匹配） | "链接" | reader 组件 |
| warmup / baseline / probe | 预热阶段 / 补丁基线 / 临时探针 | — | `dt-smoke.py` / `dt-baseline.py` |

规则：**每个词三行——定义、反例、代码锚点**；`AGENTS.md` 加一句「术语以 `CONTEXT.md` 为准」；新增术语必须同时加进表里，否则评审不通过。

为什么值：它比任何 skill 都直接地解决「模型每轮重新猜词」的问题，成本却只有一张表。

---

## 5. 外部项目吸收矩阵（重点）

原则：**只吸收结构与清单，不整包安装、不复制原文**。许可证逐仓库核对后登记 `dt-src/THIRD_PARTY_NOTICES.md`。

| 项目 | 类型 | 吸收什么 | 明确不吸收 | 落到 | 许可（待核对） |
|---|---|---|---|---|---|
| superpowers（debugging 四件套） | 行为步骤 | 四阶段根因、末端回追、完成前验证、多层校验 | 全套 skill 包、其它 workflow | debug | MIT 系 |
| rag-eval-workflow | RAG 评测 | golden set、回归门禁、五层诊断 | jubensha 领域内容、其脚本 | retrieval | 待核对 |
| anthropics/skills（pdf） | 领域知识 | 坐标空间、旋转、无文本层退化、裁切 | docx/pptx/xlsx、其运行包 | reader | 待核对 |
| vercel-labs/web-interface-guidelines | 审查清单 | 焦点/aria/对比度/表单/动效偏好 | 其 CLI 与站点 | ui | 待核对 |
| pbakaus/impeccable | 设计审查 | P0–P3 分级、audit 维度、"只审不改" | 62 条检测器、CLI、DESIGN.md 生成命令 | ui | Apache-2.0 |
| ui-ux-pro-max | 设计生成 | 图表选型表、反模式清单 | **设计系统生成器** | ui（清单） | 待核对 |
| skill-security-scan | 供应链 | 网络/文件/命令/依赖四类检查项 | 其扫描器运行依赖 | security | 待核对 |
| security-review-skill | 安全评审 | 双通道（初审+独立复核）、爆炸半径、级联失败 | 其安装脚本 | security | 待核对 |
| natolitech/security-skill | 威胁建模 | `threat-model` 的提问清单 | 其命令结构 | security | 待核对 |
| qualiow-playwright-skills | E2E | 失败归因结构（页面映射/失败索引） | 多 agent 编排 | debug/reader | 待核对 |
| skills-autotest | E2E/API | `/test`、`/api-test` 的思路 | Playwright 初始化脚本 | debug | 待核对 |
| GitHub Spec Kit | 流程 | "assessed cause → scoped fix → recorded verification" 的产物结构 | 全套 CLI 与模板 | debug（产物） | 待核对 |
| andrej-karpathy-skills（含 3 个 fork） | 行为准则 | 只取 2 条：假设清单、最小实现优先 → 写进 `AGENTS.md` | 不单独建 skill、不并列三份 | AGENTS.md | MIT（codex 包装声明） |
| mattpocock/skills（Skills For Real Engineers） | 行为/工程习惯 | ① `grill-with-docs` 的共享术语表做法 → `CONTEXT.md`；② `code-review` 的「评审前先抓仓库标准文件交给独立评审」 | 其余 50 个 skill（TDD、Bug 复现、ADR、wayfinder 等与 superpowers/05 重复） | CONTEXT.md + debug 的 Verification | 待核对 |
| affaan-m/ECC（Everything Claude Code） | 全流程 OS | 只借三个命令形态：会话保存/恢复（handoff）、fresh-context review、可审计的安全扫描 | **整包**：68 agents + 293 skills + hooks + continuous learning，与 05 正面重复且 hooks 在 Windows/本地桌面风险高 | 不落地，仅作对照 | MIT |
| awesome-claude-skills / skillshare | 索引/工具 | 检索线索 | 榜单整包 | — | — |
| Playwright MCP / Context7 / Chrome DevTools MCP | MCP | 开发期证据采集与文档检索 | 不进产品运行时 | 开发流程 | — |

### 5.1 上一轮讨论中的 8 个运行时库（不属于 skill 体系，但归类要一致）

| 项 | 结论 | 归属 |
|---|---|---|
| Manim | 已集成（`deeptutor/agents/math_animator`） | 产品能力，不是 skill |
| Motion | 已是依赖（`framer-motion`） | `deeptutor-ui` 已覆盖动效规则 |
| Paper.js / Two.js | 走 `deeptutor/visualizers` 的 iframe 协议 | 产品能力 |
| ZRender | 不直接用；需要图表则局部引入 ECharts | 产品能力 |
| GrapesJS | 不接入（与 BlockNote 双模型冲突） | 拒绝 |
| PS Editor | 不收；改为"扫描页增强"管线 | 拒绝 |
| Noto Emoji | 取子集做图标一致性（导出保真） | 前端资产 |

**注意**：这些是**运行时库**，不要写成 skill。skill 只描述"什么情况下用它们、验收标准是什么"。

---

## 6. 脚本规格

通用约定：Python 3.13、无新增第三方依赖（用标准库 + 仓库已有）、Windows 路径兼容、输出为 `text + json` 双格式、失败必须打印**可复制的下一步命令**。

| 脚本 | 输入 | 输出 | 退出码 | 复用 |
|---|---|---|---|---|
| `check_contracts.py` | 仓库路径、契约清单 | 违规项 + 行号 | 0/1 | 05 §6 单位契约 |
| `rag_eval.py` | `golden/questions.jsonl`、基线 json | 指标表 + 差异 | 0/1（退化=1） | `dt-accept.py`、`dt-quality-review.py` |
| `check_page_offset.py` | 前置页数、页数范围 | 边界用例结果 | 0/1 | `deeptutor-reader` |
| `check_retry_matrix.py` | provider 桩、故障类型 | 状态机轨迹 | 0/1 | `error_mapping.py`、`traffic_control.py` |
| `scan_egress.py` | 源码根 | 外发调用点清单 | 0（仅报告）/1（发现明文 key） | — |
| 既有 | `design_lint.py`、`dt-design-check.py`、`dt-smoke.py`、`dt-baseline.py`、`dt-accept.py`、`npm run perf:check` | — | — | 直接调用，不复制 |

**禁止**：脚本里出现网络请求、交互式输入、无限循环；单脚本运行 ≤ 60s。

---

## 7. 治理（防稀释）

1. **优先级一行**，写进每个 SKILL.md 头部：
   `Precedence: DESIGN.md（视觉） > 05 开发与验收方法（流程） > 本 skill（任务细节） > 临时指令。冲突时停下并报告。`
2. **单一事实源表**（写进 `AGENTS.md`）：视觉→DESIGN.md；流程→05；检索指标→retrieval/golden；网络口径→network；其余 skill 只链接。
3. **每季回放 10 个真实 bug**：拦不住的补规则，连续两季没用的合并或删除。
4. **变更记录**：每个 SKILL.md 底部 3 行 changelog（日期 / 改了什么 / 触发它的事故）。
5. **语言**：正文沿用仓库英文风格（与 `deeptutor-ui` 一致），中文仅在事故引用里出现。

---

## 8. 落地阶段与 Gate

| 阶段 | 内容 | Gate（必须全部满足才进下一阶段） |
|---|---|---|
| P0（1 周） | `deeptutor-debug` + `deeptutor-retrieval` + `check_contracts.py` + `rag_eval.py` + `golden/questions.jsonl`（≥30 条）+ `CONTEXT.md`（≥8 个术语）+ AGENTS.md 索引段 | T3 事故回放 3 轮内定位；golden 跑出基线 json；脚本在干净仓库 exit 0；CONTEXT.md 每个词都有代码锚点 |
| P1（1–2 周） | `deeptutor-reader`、`deeptutor-network` + 两个脚本 | 六类故障各一条截图；页码越界用例被拒 |
| P2（2–3 周） | `deeptutor-security` + `deeptutor-ui` 扩展 + 验收模板三栏 | 发布前 review 附件齐；UI 矩阵 8 个组合有截图 |
| P3（持续） | 季度回放、删除机制 | 三个数字有月度记录 |

---

## 9. Codex 执行清单（逐条可验证）

- [ ] R1 `AGENTS.md` 新增「Skills」索引表：任务 → skill 路径 → 一行触发词；不复制 skill 正文。
- [ ] R2 新增 5 个 `SKILL.md`，每个 ≤60 行，frontmatter 含 `name` + `description`（触发词写全）。
- [ ] R3 每个 skill 的 Hard rules 3–6 条，每条标注对应事故编号或文件行号；无来源的规则删除。
- [ ] R4 每个 skill 的 Verification 段为可勾选清单，且明确"必须留下的证据"（截图路径/命令输出/读数）。
- [ ] R5 每个 skill 头部有 Precedence 行。
- [ ] R6 `05-开发与验收方法.md` 不在 skill 里被复制；debug skill 只引用章节号。
- [ ] R7 `REASONING_SAFETY_CHECKLIST.md` 只被引用，不复制 16 类清单。
- [ ] R8 `golden/questions.jsonl` ≥30 条，含 ≥5 条反例（应不命中），字段与 `dt-accept-cases.json` 对齐。
- [ ] R9 `rag_eval.py` 输出 json 与人类可读表各一份，退化时 exit 1。
- [ ] R10 `check_contracts.py` 至少覆盖：页号基数、+13 偏移、bbox 空间、矩形形状。
- [ ] R11 `check_page_offset.py` 覆盖 0 页/越界/负数前置页。
- [ ] R12 `check_retry_matrix.py` 覆盖 429/500/超时/半流四类，断言用户可见提示。
- [ ] R13 `scan_egress.py` 输出可直接贴进 review 记录（含文件:行号）。
- [ ] R14 所有脚本无新增第三方依赖；单次运行 ≤60s；Windows 下可跑。
- [ ] R15 `templates/验收记录模板.md` 增加「根因证据 / 验证证据 / 未覆盖项」三栏。
- [ ] R16 `THIRD_PARTY_NOTICES.md` 增加本轮吸收项目的条目（逐仓库核对 LICENSE 后再写）。
- [ ] R17 不修改 `deeptutor-ui/SKILL.md` 的前 32 行（产品与动效硬规则），只扩 Review 段。
- [ ] R18 不引入任何运行时依赖；不动 `web/package.json`、`requirements/*.txt`。
- [ ] R19 运行 `npm run check:fast` 不受影响；`git status` 只包含本方案声明的文件。
- [ ] R20 交一份 `落地记录.md`：改了哪些文件、每个 Gate 的证据路径、已知未覆盖项。
- [ ] R21 新增 `dt-src/CONTEXT.md`（≥8 个术语，每词三行：定义 / 反例 / 代码锚点），`AGENTS.md` 加一句「术语以 CONTEXT.md 为准」。
- [ ] R22 `deeptutor-debug` 的 Verification 增加一条：评审前先读 `AGENTS.md`、05、`DESIGN.md`、`CONTEXT.md`，结论必须引用其中条款或「文件:行号」，否则视为无依据。

---

## 10. 请 Codex 评审时回答的问题

1. `.agents/skills` 的发现机制是自动扫描还是只靠 `AGENTS.md` 显式引用？现在 `deeptutor-ui` 是显式引用，新 skill 沿用是否足够？
2. 脚本放 `.agents/skills/<name>/scripts/` 还是统一进 `DeepTutor-审查包/tools/`？两处已有工具，重复风险如何避免？
3. SKILL.md 正文语言：沿用英文（与仓库一致）是否影响中文事故引用的可读性？
4. golden set 是否直接用 `dt-accept-cases.json` 的 20 个题号扩展？现有 20 条覆盖哪些范围，缺口是什么？
5. 05 与新 skill 的边界：05 是否退化为"只有索引 + 铁律"，细节全部下沉到 skill？还是保持现状只加引用？
6. 三个数字（复发率/首轮命中率/证据缺失率）由谁统计、从哪取数？
7. `deeptutor-network` 的故障注入需要 provider 桩，放在测试层还是脚本层？
8. 是否需要在 CI 里跑 `rag_eval.py` 与 `check_contracts.py`？跑哪个 CI（仓库有 `.github/`）？
9. `CONTEXT.md` 的归属：放在仓库根（所有人都读）还是 `docs-for-dev/`？谁负责在术语漂移时更新它，靠人还是靠一条检查（例如「新增术语未入表 → review 不通过」）？

---

## 11. 附录

### 11.A `AGENTS.md` 索引段草案

```markdown
## Skills

| 任务 | 读这个 | 触发词 |
|---|---|---|
| 改前端/动效/主题 | `.agents/skills/deeptutor-ui/SKILL.md` | UI、布局、主题、动效、无障碍 |
| 查 bug / 回归 / 静默失败 | `.agents/skills/deeptutor-debug/SKILL.md` | 不生效、空白、跳错页、构建通过但不对 |
| 改检索/切分/重排/范围 | `.agents/skills/deeptutor-retrieval/SKILL.md` | 命中率、引用不准、换 embedding、允许联网 |
| 阅读器/高亮/页码 | `.agents/skills/deeptutor-reader/SKILL.md` | 高亮偏移、页码不对、扫描件 |
| provider/流式/重试/费用 | `.agents/skills/deeptutor-network/SKILL.md` | 超时、429、卡住、重复扣费 |
| 装第三方包/改凭据 | `.agents/skills/deeptutor-security/SKILL.md` | 新 skill、MCP、API key、外发字段 |

Precedence: DESIGN.md（视觉） > 05 开发与验收方法（流程） > skill（任务细节） > 临时指令。
```

### 11.B SKILL.md 骨架

```markdown
---
name: deeptutor-xxx
description: Use when <触发场景>; not for <不触发场景>.
---
Precedence: DESIGN.md > 05 开发与验收方法 > 本 skill > 临时指令。

# 标题

## When to use
## When not to use
## Hard rules
1. …（对应事故：T3 / 05 §2 第 1 条）
## Procedure
1. …（产物：…）
## Verification
- [ ] …（证据：截图路径 / 命令输出 / 读数）
## Escalate
```

### 11.C `golden/questions.jsonl` 字段

```json
{"id":"g001","question":"…","scope":"book","expect_hit":true,"expect_pages":["printed:57"],"expect_chunk_contains":"…","note":"T3 回归"}
```

### 11.D 验收记录新增字段

```
## 根因证据
（哪一跳、哪一行、什么读数）
## 验证证据
（命令 + 输出 + 截图路径）
## 未覆盖项
（明确没验的部分与原因）
```

### 11.E 许可证核对清单（逐仓库填写后再写 NOTICES）

```
项目 | LICENSE 文件路径 | SPDX | 是否允许商用 | 是否要求署名 | 我们引用了什么（应为"结构/清单"）
```

---

## 12. 明确不做

- 不做 `deeptutor-all` 这种大而全 skill；
- 不把 05 改写成 skill 后再删 05（05 是给人看的流程，skill 是给模型看的触发）；
- 不引入 ui-ux-pro-max 的生成器、GrapesJS、PS Editor；
- 不在 skill 里放运行时代码；
- 不为每个外部项目建一个 skill（只按 DeepTutor 自己的主题建）。

# 给 Codex 的一站式交接提示词：先清零 R24 全部缺陷（冲 `v21.6 GO`）+ 再跑路线 A 云端 GPU Debug 闭环

> **使用方式**：直接把下面整个 ` ```markdown ` 代码块完整粘贴给 Codex 即可。
> - **Part A** 让 Codex 直接读取刚出炉的 R24 零污染独立审计报告，一次性清零全部 `2 High + 6 Medium + 5 Low` 并补齐回归测试、重建 `runtime-20261125-main-v21.6`；
> - **Part B** 在 Part A 验收通过后，接着在 WSL Ubuntu 下安装官方 `google-colab-cli`，合法按需调用你的 Colab L4/A100 云端 GPU 跑检索/OCR/教学回归闭环（跑 Part B 前只需先在管理员 PowerShell 执行过 `wsl --install -d Ubuntu`）。

```markdown
# 任务目标：先清零 Lucern R24 审计全部 13 项缺陷（v21.6），再搭建并运行路线 A 云端 GPU 评测与 Debug 闭环

你是负责 **Lucern（代码库 `<repo-root>`）** 的全栈修复与云端 GPU 评测工程师。
本任务分为严格顺序执行的两个部分：
- **Part A（优先完成，纯本地）**：依据刚完成的零污染独立对抗审计报告 **`docs/audits/2026-11-25-cleanroom-audit-r24-v21-5.md`**（针对 `v21.5` @ `7b5b755`，裁定 `NO-GO`，`7.6 / 10`，`0 Critical | 2 High | 6 Medium | 5 Low`），彻底修复全部 13 项缺陷、补齐对抗回归不变量测试、全门禁跑绿并发布 `runtime-20261125-main-v21.6`（本地提交，严禁 `git push`）。
- **Part B（Part A 完成后推进，WSL + 官方 `google-colab-cli`）**：合法、按需、零浪费地利用用户闲置的 Google Colab 付费云端 GPU（L4 / A100）额度，对 Lucern 的核心算法与教学管线跑大规模真实语料压测、定位根因 bug、把经盲测验证的调优结论写回本地代码库并补齐离线回归测试（不训练/不微调大模型权重）。

---

## 零、全局硬性红线（Part A & Part B 均绝对禁止违反）

1. **合规与配额红线**：
   - Part B 仅使用官方 `google-colab-cli`（`https://github.com/googlecolab/google-colab-cli`）与用户本人官方 Google OAuth 登录；
   - **严禁**任何绕过身份认证、绕过配额限制、伪造心跳保活、自动点验证码或非官方私有接口的行为；
   - 遇 WSL 未安装、Google OAuth 浏览器授权、配额耗尽或 GPU 抢占失败时，立即暂停并清晰告知用户。
2. **算力防泄漏红线**：
   - 所有 Colab 运行脚本必须用 `try ... finally` 包裹，**任务结束或异常退出时必须立即 `colab stop` / 释放运行时**，严禁 L4/A100 闲置扣费；
   - 先用 `--gpu l4` 跑 5~10 文件烟测，确认 0 报错后再跑全量或按需升级 `--gpu a100`。
3. **数据集防污染与防过拟合红线（极端重要）**：
   - **开发与调参集**：
     - V1 Main：`D:\Lucern-Eval-Corpus`（162 files / 390.72 MB）
     - V2 Main：`D:\Lucern-Eval-Corpus-V2-Main`（190 files / 189.79 MB，280 prompts / 40 abstention traps / 25 multiturn）
   - **盲测留出集（仅用于改完后的单次冷启动验证，严禁对着 Holdout 调参或写特判）**：
     - V1 Holdout：`D:\Lucern-Eval-Corpus-Holdout`（84 files / 73.64 MB）
     - V2 Holdout：`D:\Lucern-Eval-Corpus-V2-Holdout`（164 files / 129.46 MB）
   - **V3 绝对隔离禁区**：
     - **严禁**列出、读取、上传或引用任何 `D:\Lucern-Eval-Corpus-V3-*` 目录，除非用户在本对话中明确书面解锁。
4. **本地工作区与生产安全红线**：
   - **严禁**停止、杀死或重启用户本地正在运行的 Lucern 端口（`127.0.0.1:8001` 与 `127.0.0.1:3782`）；
   - **严禁**修改或删除用户真实桌面数据目录 `%LOCALAPPDATA%\Lucern\workspace\data`；
   - **严禁**打印或提交任何 API Key、OAuth Token、Cookie 或哈希；
   - **严禁**执行 `git push`；所有改动仅本地提交到 `main`，且保持用户已有的 `.agents/` 修改原样未暂存；
   - 本机内存为 16 GB：所有重型测试/构建/探针命令必须**严格串行**执行，绝不并发拉起多个重进程。

---

## 一、仓库关键路径地图（已核实）

- 仓库根：`<repo-root>`（WSL 中 `/path/to/Lucern`）
- R24 完整审计报告：`<repo-root>\docs\audits\2026-11-25-cleanroom-audit-r24-v21-5.md`
- Python 核心包：`dt-src/deeptutor/`（虚拟环境 `dt-src/.venv`）
- Web 前端：`dt-src/web/`；随身端 PWA：`dt-src/apps/pocket-pwa/`
- 桌面启动脚本：`%LOCALAPPDATA%\Lucern\workspace\desktop\fast-start.cmd`（第 42 行指向当前发布的 standalone web runtime，例如 `D:\DeepTutor-runtimes\web\runtime-20261125-main-v21.5`）

---

## 二、Part A：清零 R24 审计全部 13 项缺陷（发布 `v21.6`）

请先完整阅读 `docs/audits/2026-11-25-cleanroom-audit-r24-v21-5.md`，然后按以下清单逐项根治（顺带举一反三排查同类旁路）：

### A1. P0 发布阻塞项（2 High + 1 门禁红灯）
1. **`R24-HIGH-01`（材料撤权 ACL 绕过与已撤权题库原文外泄）**：
   - `dt-src/deeptutor/api/routers/synergies.py:705-725`（`POST /api/synergies/autopilot/post-attempt`）与 `dt-src/deeptutor/services/synergies/ambient_autopilot.py:358-392`：禁止通过传 `material_id=""` + 已撤权 `entry_id` 绕过 `_assert_material_access`。必须按 `entry_id` 反查 `notebook_entries.material_id`（含 `origin_ref` 兜底）并做材料权限校验，同时把 `allowed_material_ids` 透传进 `run_post_attempt_autopilot` → `heal_leech_with_fading_ladder` / `register_hint_assisted_solve` / `trace_bitemporal_breakthrough_lineage`。
   - `dt-src/deeptutor/api/routers/synergies.py:317-332`（`POST /api/synergies/closed-book/register`）与 `dt-src/deeptutor/services/synergies/learning_memory_loops.py:390-458`：同样按 `entry_id` 反查所属教材并校验 ACL，并在入库时回填真实 `material_id`，禁止写空串绕过后续读过滤。
   - `dt-src/deeptutor/api/routers/practice/core_routes.py:634-642`（`GET /api/question-notebook/practice/staged-cards`、`/decide`、`/batch-decide`）、`690-701`（`GET /api/question-notebook/practice/questions/{entry_id}` 及同文件其余按 `entry_id` 读/写的接口）与 `dt-src/deeptutor/api/routers/question_notebook.py`（`GET /entries`、`GET/PATCH/DELETE /entries/{entry_id}`、`POST /entries/links`、`GET /entries/lookup/by-question`、`/stats`、`/materials`）：统一接入 `assigned_reading_material_ids()` 过滤（对已撤权 `entry_id` 返回 `403`，列表接口剔除已撤权教材条目）。
2. **`R24-HIGH-02`（路由前缀拼写错误导致 `/api/synergies/books/cross-compare` 绕过 `"reading"` Surface 撤权）**：
   - 修正 `dt-src/deeptutor/api/routers/auth.py:823`：`("/api/synergies/cross-book", "reading")` → `("/api/synergies/books/cross-compare", "reading")`（或 `("/api/synergies/books", "reading")`），并逐条核对 `synergies.py` 所有路由与 `auth.py` 前缀映射无任何错拼或漏配。
3. **`R24-MED-05`（`npm run design:check` 红灯）**：
   - 修复 `dt-src/web/components/pocket/PocketCaptureStudio.tsx:1228` 非法 Tailwind v3 语法 `bg-[var(--muted)]/60`（替换为合法 token 类），确保 `npm run design:check` 退出码 `0`。

### A2. P1 核心一致性、数据耐久与前端清理（5 Medium）
4. **`R24-MED-01`（混合 `L2` + `L0` 多书共存时吞没活跃 `L2` 备考书到期计数）**：
   - 修改 `dt-src/deeptutor/services/practice/storage.py:511-553`（`PracticeStore.overview()`）、`dt-src/deeptutor/api/routers/practice/core_routes.py`（`summary` all_workspaces 分支）、`dt-src/deeptutor/services/synergies/ambient_autopilot.py:159-169,760-776`（`compute_next_best_study_action()` 与 `build_pass60_rescue_and_antiprocrastination_plan()`），对齐 `PracticeStore.queue()` 的按教材粒度过滤逻辑（`overview_only_material_ids` / `active_exam_material_ids`），保证 `overview.due == len(queue) == autopilot.overdue == pass60.due_backlog`。
5. **`R24-MED-02`（WebDAV 快照同步复活已撤销复习记录）**：
   - `dt-src/deeptutor/services/practice/webdav_sync.py:422-445,708-745`：导出携带 `undone_at`，合并时单调保留非空 `undone_at`（既有行若收到远端 `undone_at` 也要更新并加入 `affected_entry_ids` 重算状态），绝不把已撤销记录复活；
   - `dt-src/apps/pocket-pwa/public/fsrs-core.js`：在 `mergeSnapshots` 中合并保留 `undone_at` 墓碑，且重放时跳过 `undone_at != null` 事件。
6. **`R24-MED-03`（`POST /api/synergies/ecosystem/mesh-sync` 缺材料撤权校验）**：
   - `dt-src/deeptutor/api/routers/synergies.py:892-903`：对 `obsidian_items` / `marginnote_items` / `zotero_items` / `clipper_items` 中所有非空 `material_id` 强制 `_assert_material_access`。
7. **`R24-MED-04`（真实 404 死链 `/settings/labs` 与已退场模块残留）**：
   - 清理 `dt-src/web/lib/space-items.ts:40-45`、`dt-src/web/lib/feature-help-content.ts`、`dt-src/web/locales/{en,zh}/guide.json`、`dt-src/web/components/chat/space/ChatSpaceMenu.tsx` 中的 `/settings/labs` 死链及已退场入口（`kaoyan`/`gongkao`/`sprint`/`kanban`/`calendar`/`agents`/`mcp`/`cli`/`books`/`partners`/`memory/graph`）；在 `proxy.ts` 补 `/settings/labs` → `/settings` 兜底重定向；检查清理 `PartnerAvatar.tsx` / `EditorialPartnerAvatar.tsx` / 残留 locale 文案。
8. **`R24-MED-06`（`/pocket` 拍照收件箱“公式 LaTeX 识别”假按钮）**：
   - 修改 `dt-src/web/components/pocket/PocketCaptureStudio.tsx:550-605,1167-1195` 及对应 i18n：若未接移动端视觉 OCR，请诚实调整交互——有文字解题步骤时提供真实的离线 SymPy 审步按钮，纯照片提供清晰的「前往桌面端识图与公式解析」单入口并携带 `capture_id` 跳 `/chat`，绝不挂名“公式 LaTeX 识别”却弹静态文案。

### A3. P2 稳健性与细节（5 Low）
9. **`R24-LOW-01`**：`dt-src/deeptutor/api/routers/sync_engine.py:450-491` 导入加密同步包前先对全部 4 条流（captures / revlog / paper_meta 等）做完 ACL 预校验，拒绝时 0 落盘 0 脏写；`dt-src/deeptutor/services/deterministic_sync.py:1064` 移除 `eff_limit * 4` 固定上限，改为 SQL 条件过滤或游标分批推进直至凑齐 `eff_limit` 条合法记录。
10. **`R24-LOW-02`**：`dt-src/web/lib/proxy-policy.ts:50` 的 `STATIC_ASSET` 正则补入 `webmanifest`。
11. **`R24-LOW-03`**：`dt-src/web/proxy.ts:138,151,198` 修正 `isRetiredPagePath()` 与 `resolveProxyRedirect()` 顺序（注意同步核对既有代理测试期望）并移除 matcher 中已下线的 `api/question-notebook/practice/gongkao/import`。
12. **`R24-LOW-04`**：修正 `dt-src/web/locales/zh/app.json` 错别字 `"已记加入复习"` → `"已加入复习"`、多余空格 `"暂存为 复习卡"` → `"暂存为复习卡"`；替换 `locales/{en,zh}/app.json` 旧域名 `https://docs.deeptutor.info/`；清除 `feature-help-content.ts` 与 `guide.json` 中的 `FSRS`/`FSRS-6`/`Solo`/`Partner` 残留术语。
13. **`R24-LOW-05` + 回归不变量补强**：
    - 给 `dt-src/tests/invariants/test_v21_goal_graded_planner.py:1212` 的 `test_v21_1_real_v1_and_v2_wild_corpus_invariants` 加上 `@pytest.mark.slow`（并在 `pyproject.toml` 注册 `slow` marker），同时新增混合 `L2 + L0` 全链路一致性断言；
    - 在 `dt-src/tests/invariants/test_security_invariants.py` 新增 `R24-HIGH-01`、`R24-HIGH-02`（含 `auth.py` 前缀全匹配实体路由断言）、`R24-MED-03`、`R24-LOW-01` 回归测试；
    - 在 `dt-src/tests/invariants/test_sync_and_ai_invariants.py` 与 `dt-src/apps/pocket-pwa/test/pocket-pwa.test.mjs` 新增 WebDAV Undo 防复活测试；
    - 在 `dt-src/web/tests/invariants/ux-security-invariants.spec.ts` 新增扫描 `lib/space-items.ts` 与 `lib/feature-help-content.ts` 内部 `href` 的死链/退场路由门禁。

### A4. Part A 串行验收与发布（发布 `v21.6`）
串行运行并通过：
- `python scripts/build_router_index.py --check`
- `npm run design:check`、`npm run contracts:check`、`npm run typecheck`、`npm run i18n:check`、`npm run lint`、`npm run test:node`、`npm run build`、`npm run perf:check`
- `node --test dt-src/apps/pocket-pwa/test/pocket-pwa.test.mjs`
- `vitest` 不变量套件 + 改动相关 `pytest`（`tests/invariants/`、`tests/multi_user/`、`tests/ -k "webdav or sync or practice or question_notebook"`）
- 发布 standalone 运行时到 `D:\DeepTutor-runtimes\web\runtime-20261125-main-v21.6`（写 `.desktop-relative-api` = `1`），更新 `fast-start.cmd` 指向 `v21.6`，起临时端口跑通 live HTTP 冒烟验证后清理临时进程/目录；
- 本地 `git commit`（一并提交 `docs/audits/2026-11-25-cleanroom-audit-r24-v21-5.md` 与 `v21.6` 修复，严禁 `git push`）。

---

## 三、Part B：路线 A 云端 GPU 评测与 Debug 闭环（WSL + 官方 `google-colab-cli`）

Part A 完成后，继续推进云端 GPU 压测与算法调优闭环（四大核心代码路径见下方）：
- **检索 / RRF / 双语 / 拒答**：`dt-src/deeptutor/reading/{search.py,fts_index.py,bilingual_query.py,epistemic_guard.py}`、`dt-src/deeptutor/services/rag/{smart_retriever.py,query_rewrite.py,file_routing.py}`、`dt-src/deeptutor/services/embedding/local_retrieval_protocol.py`
- **解析 / OCR / 公式表格 / 符号表**：`dt-src/deeptutor/reading/{extract.py,vision_ocr.py,cached_ocr.py,formula_repair.py,page_repair.py,symbol_glossary.py}`、`dt-src/deeptutor/services/parsing/{service.py,page_tables.py}`
- **错步诊断 / 多轮教学 / 拒答**：`dt-src/deeptutor/eval/real_eval.py`、`dt-src/deeptutor/reading/ink_lasso_ai.py`、`dt-src/deeptutor/services/practice/{step_verifier.py,math_verifier.py,tutor_guard.py,misconceptions.py}`
- **视频字幕纠偏 / 关键帧 / 遮挡卡**：`dt-src/deeptutor/reading/{media_transcript.py,video_keyframes.py,subtitle_corrections.py,image_occlusion.py}`

### Phase B0：WSL & 官方 `google-colab-cli` 验收与烟测
1. 检查 `wsl -l -v` 确认 Ubuntu 已安装；在 WSL 内安装 `uv` 与官方 `google-colab-cli`（`uv tool install google-colab-cli`）。
2. 检查 Google OAuth 登录状态；未登录时调用官方登录流程并暂停指引用户在浏览器授权。
3. 编写 `dt-src/scripts/colab_gpu/runner.py`：支持 `--gpu l4` / `--gpu a100`，最小样本打包上传，拉回 JSON 报告，**`finally` 中强制 `colab stop` 释放运行时**并记录耗时。跑 1 次 30 秒 L4 烟测。

### Phase B1（P0）：混合检索与防幻觉拒答调优（BGE-M3 + BGE-Reranker-v2-m3 · L4）
1. 在 V1 Main + V2 Main（含 `eval_questions_v2_scorable.json`、V2 Main `280 prompts` 与 `40 abstention traps`）上本地部署 `BAAI/bge-m3` + `BAAI/bge-reranker-v2-m3`，对切块长度、重叠率、FTS5 vs Dense RRF 权重、双语查询扩展与 `epistemic_guard` 阈值做网格搜索。
2. 衡量 `Recall@5`、`MRR@10`、`Page-Exact Hit@3`、`Abstention Precision/Recall` 与跨语种召回；解剖 Top-20 失败样本修复真实 bug 并将通用最优默认参数回写代码库。
3. 在 **V1 Holdout + V2 Holdout** 做**单次冷启动盲测**验证泛化提升。

### Phase B2（P0）：扫描件 / 古籍 / 公式表格解析基准（MinerU GPU 真值对照 · L4）
1. 从 V1 Main + V2 Main 抽取约 80~120 张代表页（扫描件如 `A2_ZJU_Probability_Scanned_424p.pdf`、竖排古籍如 `I13_Classical_Chinese_Vertical_Lunyu_30p.pdf`、双栏论文、密集公式、复杂跨页表格）。
2. 在 L4 上用 MinerU（magic-pdf）GPU 版跑出高精度参考基准，对照 Lucern 本地管线衡量 CER、双栏栏序错误率、公式 SymPy 可解析率、OCR 自动触发查准/查全率、`SymbolGlossary` 符号召回率。
3. 修复暴露出的真实解析/乱码检测/双栏/公式 bug，补充脱敏本地单测并在 Holdout 抽样页冷测验证。

### Phase B3（P1）：零 API 费大规模教学与多模态回归（vLLM `Qwen2.5-VL` / `Qwen2.5-72B-AWQ` · L4/A100）
1. 跑 `G_Exams_RealPhotos/wrong_step_scratchpads/`（`SP01..SP05` + `wrong_step_ground_truth.json`）验证首错步骤定位与 SymPy 二次兜底；
2. 跑 `multiturn_25_scenarios.json`、`tier2_weakness_eval_50.json` 与 V2 Main `25 multiturn`（经 `real_eval.py`）检验 `tutor_guard` 防剧透率、撤稿论文预警、拒答率与 Prompt Injection 0 泄漏；
3. 修复发现的问题并在 Holdout 做单次冷测。

### Phase B4（P2）：视频学习管线压测（Faster-Whisper `large-v3` + 关键帧遮挡 · L4）
1. 对课程音视频跑 `faster-whisper` 对照检验 `subtitle_corrections.py` 术语纠偏；
2. 压测 `video_keyframes.py` + `image_occlusion.py` 去重与遮挡阈值并回写单测。

### Part B 交付物
- 输出对比报告 `docs/audits/YYYY-MM-DD-colab-gpu-debug-loop-report.md`（包含 Dev vs Blind Holdout Before/After 量化对比、每个已修 Bug 清单与新增单测、GPU 算力耗时与确认 `STOPPED` 明细）；
- 本地按 Phase 分批 `git commit`（严禁 `git push`）。

现在请直接从 **Part A（阅读 `docs/audits/2026-11-25-cleanroom-audit-r24-v21-5.md` 并一次性清零全部 13 项缺陷）** 开始执行。
```

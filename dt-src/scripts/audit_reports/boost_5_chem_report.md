# Lucern 精通之路 · Boost 5 化学终验报告

**适用范围**　高中化学 `h_chem` 与九年级化学 `j_chem`，L1–L11

**本地分支**　`feat/atlas-chem`　　**验收日期**　2026-12-16 至 2026-12-17（北京时间）

**工作树**　`D:\Lucern-Worktrees\atlas-chem`　　**起点**　`bc8ecf4a11b5f3352d463b3f1b505ba0a958e09c`

## 1. 结论与交付范围

两科原有的 **2,415 条工单已全部清零**。高中 2,129 → 0，初中 286 → 0。其余 8 科的工单数组与起点逐项、逐字段、按顺序相同。两科保留 696 个子知识点、832 条高中变体、180 道 Boss 和全部原有题目 ID。数据重建后，58,228 个参数组合全部有效，较起点多出 4,013 个有效组合。

| 验收项 | 最终结果 | 核验口径 |
| --- | --- | --- |
| 十科审计 | 高中 0，初中 0 | 另 8 科仍有 4,835 条既有工单，明细未变 |
| 严格符号门禁 | 2 科均通过 | 各 20 个种子，含 QG-3b，零豁免、零错误、零警告 |
| 真实 Node 渲染 | `hardCount=0`，`strictCount=0` | KaTeX 0.16.27 与 mhchem，共 553,663 处，去重 2,987 种 |
| 独立学科规则 | 60 条全部通过 | 每条都用错误样句和正确改写作双向测试，含高中适用 38 条、初中适用 28 条、共用 6 条 |
| 方程式 | 411 种学科素材中的写法全部通过 | 两科合并去重。另核对共享诊断中未重复的 10 种参考答案，详见第 5 节 |
| 实际判题 | 85,400 次常规取题及 5,124 次迁移题洗牌无差异 | 题目、末步、答案、错因和示范提示按语义对应 |
| 用户指定的 9 个测试文件 | 原命令 369 项通过、1 项失败、1 项跳过。用起点提交的基准补跑 371 项全部通过 | 两轮均包含本线专属测试 102 项，全部通过 |
| Git 变更范围 | 两科内容 65 个文件，另增测试、报告各 1 个 | 冻结文件无差异，未推送、打标签或改写历史 |

**指定 pytest 原命令仍依赖两份工作树外的 S2B 文件，当前环境缺失，不能标记为全绿。** 两个受影响的原测试在 12 月 13 日读取外部输入时均通过。本次使用起点提交中独立维护的旗舰清单和错因表补跑，通过情况与复现方法见第 7、8 节。

跨学科扩展检查另有 13 项失败。12 项出自共用 HTML 外壳的正则锚点，1 项出自大学线性代数的重复选项集。共享诊断模板、静态图和切片覆盖的已知限制见第 9 节。发布清单仍由 Boost 7 串行更新。

### 本地提交

| 提交 | 内容 | 文件数 |
| --- | --- | ---: |
| `8117675` | 高中 13 单元、题库、变体、辅导包、场景与交互 | 37 |
| `d7825f5` | 初中 10 单元、题库、辅导包与交互 | 28 |
| `test(atlas): lock chemistry calibration gates and record Boost 5 acceptance` | 常驻测试、本报告、高中 L4 分片压缩、u04 浓硫酸实验绑定及高中模板换行。提交号见第 8 节查询命令 | 5 |

第 3 笔中的三个高中文件也在第 1 笔出现，三笔合计涉及 67 个不同文件。起点工作树干净。使用本工作树的虚拟环境，`deeptutor.__file__` 指向本工作树的 `dt-src/deeptutor/__init__.py`。只读使用指定主仓的 Node 依赖，未安装新依赖。高中 L4 在原文件 `offline_packs/variants/h_chem_part01.jsonl.gz` 上更新，保留原分片、行序、题目归属和变体家族。另更新了高中 `scenes_v1`。两科 `source_slices` 经核对均无需改写。

## 2. 审计前后

### 2.1 工单与有效参数

| 对象 | L3 题库 | L4 变体 | L5 Boss | 总工单 | 有效组合 / 遍历组合 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 高中 · 起点 | 402 | 1,699 | 28 | 2,129 | 40,206 / 41,443 |
| 高中 · 终验 | 0 | 0 | 0 | **0** | **43,267 / 43,267** |
| 初中 · 起点 | 271 | 无独立分片 | 15 | 286 | 14,009 / 24,652 |
| 初中 · 终验 | 0 | 无独立分片 | 0 | **0** | **14,961 / 14,961** |
| 十科 · 起点 | 2,060 | 4,940 | 118 | 7,250 | 639,192 / 850,075 |
| 十科 · 终验 | 1,387 | 3,241 | 75 | 4,835 | 643,205 / 842,208 |

十科终验脚本耗时 199.41 秒。十科合计另含 L7 的 2 条和 L10 的 130 条，均在其他学科。两轮均遍历 8,283 份规格，高中 1,366 份、初中 342 份。两科合计的无效组合由 11,880 个降至 0 个。重建时重新设定各题的参数范围，剔除会导致选项相撞或无法计算的取值，补入符合题设的有效取值，因此枚举总量下降、有效供题量上升。未通过删除题目或过滤审计输出清零。

### 2.2 原始工单代码

| 工单代码 | 高中起点 | 初中起点 | 高中终验 | 初中终验 |
| --- | ---: | ---: | ---: | ---: |
| `unseen_transfer_bare_letter` | 1,195 | 218 | 0 | 0 |
| `bare_letter_final_answer` | 832 | 10 | 0 | 0 |
| `step1_boilerplate_repetition` | 32 | 23 | 0 | 0 |
| `duplicate_scenario_across_items` | 24 | 8 | 0 | 0 |
| `cross_unit_keyword_leak` | 25 | 0 | 0 | 0 |
| `duplicate_scenario_within_spec` | 5 | 6 | 0 | 0 |
| `option_collision_wi_wj` | 5 | 2 | 0 | 0 |
| `degenerate_short_scenario` | 3 | 2 | 0 | 0 |
| `derived_non_gcd_floordiv` | 2 | 3 | 0 | 0 |
| `unresolved_placeholder` | 3 | 1 | 0 | 0 |
| `vague_or_empty_stem` | 0 | 4 | 0 | 0 |
| `derived_latex_backslash` | 1 | 2 | 0 | 0 |
| `duplicate_unit` | 1 | 1 | 0 | 0 |
| `caoh2_cooling_crystallization` | 0 | 1 | 0 | 0 |
| `derived_cartesian_crash` | 0 | 1 | 0 | 0 |
| `derived_syntax_error` | 0 | 1 | 0 | 0 |
| `option_collision_ok_wi` | 0 | 1 | 0 | 0 |
| `single_char_quote_slice_corruption` | 0 | 1 | 0 | 0 |
| `stray_period_digit` | 1 | 0 | 0 | 0 |
| `zero_valid_cartesian_combos` | 0 | 1 | 0 | 0 |
| `blind_regex_garble_artifact` | 0 | 0 | 0 | 0 |
| **合计** | **2,129** | **286** | **0** | **0** |

起点的 1,413 道裸字母迁移答案全部是 A。终验时 1,708 道迁移题均存完整结论或数值。判断选项仍有内部键，用于重排和判分。选择型迁移题在原始数据中的正解键分布如下。

| 科目与层 | A | B | C | D | 数值型终答 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 高中 L3 | 72 | 79 | 87 | 69 | 117 |
| 高中 L4 | 197 | 221 | 209 | 205 | 0 |
| 高中 L5 | 34 | 25 | 25 | 26 | 0 |
| 初中 L3 | 51 | 59 | 43 | 58 | 61 |
| 初中 L5 | 16 | 13 | 19 | 22 | 0 |

### 2.3 其他学科的回归核对

| 学科 | 起点 | 终验 | 工单明细 |
| --- | ---: | ---: | --- |
| `j_math` | 450 | 450 | 完全一致 |
| `j_phys` | 0 | 0 | 完全一致 |
| `h_math` | 2,240 | 2,240 | 完全一致 |
| `h_phys` | 0 | 0 | 完全一致 |
| `h_bio` | 2,126 | 2,126 | 完全一致 |
| `u_calc` | 19 | 19 | 完全一致 |
| `u_linalg` | 0 | 0 | 完全一致 |
| `u_prob` | 0 | 0 | 完全一致 |

比较 `tickets_<学科>.json` 的 `tickets` 数组，保留顺序和全部字段。8 科各自的参数遍历统计也相同。将 8 份数组按学科 ID 组成对象，用 Python 的 `json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'))` 编码为 UTF-8，起点与终验的 SHA-256 均为 `51667fb80938b899ed9e51e838a1325e1418fab0fb37316dd6e8a9a6b36812fc`。生成时间和耗时不参与比较。

`audit_mastery_all10.py` 实际覆盖 L3、L4、L5、L6、L7、L8、L10。L1、L2、L9、L11 及应用显示、判题行为另由专属测试和真实 Node 执行覆盖。

## 3. 教材与题源校准

### 3.1 课程边界

高中按[教育部《普通高中课程方案和学科课程标准》修订通知](https://www.moe.gov.cn/srcsite/A26/s8001/202006/t20200603_462199.html)与[人教版普通高中化学教材培训资料](https://www.pep.com.cn/xw/zt/px/2019/huaxue/)核对课程层次。必修的实验活动跨册连续编号，选择性必修按册核对。全国卷常见的定量、流程、推断与实验题按其所需前提组织，不将模拟情境标为真题。

| 分册 | 工作树对应单元 | 核对内容 |
| --- | --- | --- |
| [必修第一册](https://r3-ndr.ykt.cbern.com.cn/edu_product/esp/assets_document/5cd19072-e40d-4a73-8580-7b7ada5d4005.pkg/pdf.pdf#page=5) | 高中 u01–u03 | 分类、离子与氧化还原、钠氯铁、物质的量、元素周期律，实验活动 1–3 |
| [必修第二册](https://moodle.scnu.edu.cn/pluginfile.php/1332827/mod_folder/content/0/02%20%E5%8C%96%E5%AD%A6%E4%BA%BA%E6%95%99%E7%89%88%E5%BF%85%E4%BF%AE%E4%BA%8C.pdf?forcedownload=1#page=4) | 高中 u04–u05 | 非金属及化合物、能量、速率、有机物与可持续发展，实验活动 4–9 |
| [化学反应原理](https://r1-ndr.ykt.cbern.com.cn/edu_product/esp/assets_document/3502fe81-b23e-4f68-aa3d-7921e7932ec9.pkg/pdf.pdf#page=4) | 高中 u06–u08 | 焓变、平衡、溶液与电化学，实验活动 1–5 |
| [物质结构与性质](https://r2-ndr.ykt.cbern.com.cn/edu_product/esp/assets_document/b82cefe7-d631-4bde-baf9-352ca033cba4.pkg/pdf.pdf#page=4) | 高中 u09–u10 | 原子、分子、晶体、配合物，单项实验活动 |
| [有机化学基础](https://r2-ndr.ykt.cbern.com.cn/edu_product/esp/assets_document/c561d8ee-7c06-4cb1-9a4d-e34036f02d53.pkg/pdf.pdf#page=4) | 高中 u11–u12 | 结构、官能团、合成与高分子，实验活动 1–3 |
| 综合训练 | 高中 u13 | 实验、滴定、物质制备和工艺流程，沿用项目的综合单元 |

初中按[义务教育化学课程标准（2022 年版）](https://www.moe.gov.cn/srcsite/A26/s8001/202204/W020230605524875861384.pdf)和[人教社九年级化学教材修订说明](https://www.pep.com.cn/rjdt/rjdt/202405/t20240517_1992181.shtml)核对内容，辅以[上册目录](https://www.renjiaoshe.com/jiaocai/3449.html)和[下册目录](https://www.renjiaoshe.com/jiaocai/3450.html)校验活动顺序。上册内容主要落在 u01–u06，下册主要落在 u07–u10。保留项目已有单元和知识点编号，区分 8 项教材实验、10 项跨学科实践、5 项教学补充。方程式计算以微粒数、相对质量和质量比为主，未将高中物质的量算法强加给初中生。

本次核对的是教材目录、活动归属、化学原理及题面边界。题干、追问和白板讲解按本项目重新编写。以上链接不代表逐页复刻或人教社审定。

### 3.2 分层变更与覆盖

| 层 | 高中 | 初中 | 处理与验证 |
| --- | --- | --- | --- |
| L1 课程与子知识点 | 13 单元、127 专题、424 点 | 10 单元、84 专题、272 点 | 课程计划、课次、题库、讲解卡和白板同步。每点 3 个主错因，120 / 90 种标签均覆盖，无前置指针越过当前知识点 |
| L2 知识点模板 | 91 个，含 46 个旧版入口 | 42 个 | 原题和迁移题各取 100 个种子，中英文选项、步骤和解释均经扫描。另对 696 个实际诊断入口各取 20 个种子 |
| L3 主库 | 424 份、15,557 个有效组合 | 272 份、13,211 个有效组合 | 数值题给出输入、单位、精度与独立参考解，概念题使用多条件判断。含方程式输入步骤的知识点由 0 / 6 增至 44 / 19 |
| L4 高中变体 | 832 份、24,960 个有效组合 | 无独立包 | 421 个情境迁移、411 个概念陷阱与考试变式，每份 30 个情境，保留 422 个原有覆盖点和各行 `craft_pattern_id` |
| L5 Boss | 110 道、2,750 个有效组合 | 70 道、1,750 个有效组合 | 各题 25 个情境。128 道关联 3 点，52 道关联 4 点，逐题核实融合目标和迁移题 |
| L6 费曼讲解 | 424 张 | 272 张 | 每点配直观解释、使用理由、适用边界和 3 项易错提醒。696 条边界反例均不同，长度 41–77 字符 |
| L7 追问树 | 953 个步骤、2,843 个错因 | 615 个步骤、1,724 个错因 | 重建分支及两份查找索引，保留原有错因入口，验证题库、融合题及白板错因 |
| L8 引用切片 | 796 条、347 点有引用 | 626 条、244 点有引用 | 验证书号、块号、页码、排序、相似度与实际查询，污染工单 0，保留原包 |
| L9 白板 | 127 套、508 帧 | 84 套、336 帧 | 帧序、讲述、反例、图表、快问快答和编译后结果共同核验 |
| L10 图示与场景 | 静态图 42 张、三维场景 14 个 | 静态图 17 张 | 静态包只读。更新高中场景的标题、读数、反例和单位，使用实际几何求解器复核 |
| L11 交互实验 | 修改 3 个模块 | 修改 2 个模块 | 共 22 个学科交互模板。两科还复用共用组件，全部绑定都经过参数校验与实际生成 |

### 3.3 出题、迁移与判分

- 把题设、正确结论和迷惑项作为一个整体修改。主库为 696 个知识点组织 4,176 个不同的小问题，另为 52 个概念锚点补齐普通与迁移的首步四选题。Boss 的普通题和迁移题分别给出中间判断，避免用一句固定开场覆盖不同知识点。
- 普通题的 `final_answer_template` 以及迁移题的 `final_answer`、`expected_answer` 存完整答案。选择题末步保留内部键，按该键取出的文本必须与终答及正确选项一致。`worked_step` 与步骤详解一致，分级提示中的辅助题独立判定。数值题不挂虚构的末题选项。
- 逐一展开 58,228 个普通题参数组合并读取 1,708 道迁移题。直接检查 `detect_option_spoiler_leak`、未展开占位符、重复选项、乱码及 `blind_regex_garble_artifact`，两科命中均为 0。未修改共享正则或诊断规则。
- 另用真实 `_prepare_problem_spec` 与 `_grade_step_answer` 检验每份规格的 50 次常规取题和 3 次迁移题洗牌。按选项正文和重排映射校验原键、正确项与错因，分别执行 656,880 次选择判定、21,740 次数值判定和 126 次方程式判定，未发现判分差异。这些次数按去重缓存后的实际调用统计。
- 复用已有标识。两个原先缺少独立迁移题标识的高中主库条目和 180 个 Boss 迁移题补入可解析的标识。L4 的迁移标识沿用原有按知识点复用的约定，追踪具体变体时应同时使用外层题目 ID 和变体家族。

### 3.4 高中变体的单分片交付

`scripts/sync_cloud_assets.py` 将单个压缩分片限制在 2,097,152 字节。第一笔高中提交中的变体包已修正内容，但体积为 3,580,845 字节。第三笔提交将重复的判断、解释、错因和追问放入已有的 `variant_pool.params`，按情境索引取值。每个情境保留完整题干和正解，错项及映射由 `derived` 生成。一次试验中，派生表达式中直接列举的内部选项名触发 `raw_w_slot_leak`。终稿统一从选项列表按位置取值，保留检查规则。

- 终稿 **1,564,409 字节**，比第一笔减小 **56.31%**，比限制少 532,743 字节。仍为同一分片，保留了 832 条记录和 24,960 个情境的原有次序，校验脚本见第 8.5 节。
- 用十科审计的枚举函数展开每个新参数池。按第一笔提交的字段顺序逐一取回每个情境的 29 个原始值，比较显示参数和原始参数，两者均逐值相同。按原字段顺序写成 UTF-8 紧凑 JSON，每个情境后加一个 LF，压缩前后 723,840 个字段的 SHA-256 均为 `327cea54d9cea896e5ae9ed25cfe006e47edd342f971eb9305700748a2715c43`。
- 外层元数据、规格中除参数池外的全部字段和迁移题保持不变。按每条记录的种子 0、1、2、49 生成 3,328 个实例，排除参数池与内部参数表后，模型全部字段相同。常驻测试另逐情境验证正确项、错项和错因标签。每份规格的 30 个情境中，四个正确键各出现 7 或 8 次。
- 将 L3、L4、L5 的普通及迁移组合题按小问拆开，比较相同问句在不同题目中的正确答案与反例。高中 90,122 次判断涉及 2,544 种问法，初中 16,952 次涉及 1,511 种。同一问句有多个相互冲突的标准答案或正反例颠倒的数量均为 0。此项只比较组合题，未将数值题计入。

## 4. 数值硬伤与独立复算

原有 `symbolic_proof_mode` 逐题保留。高中 307 道按评价量规验收、88 道走 SymPy、29 道走学科插件。初中对应为 211、40、21 道。“全符号”表示使用质量门禁的完整模式，各题仍按原类型接受验证。

在常驻测试中，178 个数值知识点的参考求解器只读取题目输入 `qty` 和必要的 `aux`，不得读取已算出的答案。对 33 组化学计量问题另从配平方程式解析系数和相对质量，再对温度、限量、溶度积、分阶段电解和混合金属等 9 个知识点独立列式。

本轮还逐题从显示给学生的题干提取数量，以分数或指定舍入规则重新计算终答与中间结果。该次专项复算覆盖 23 单元，包含 1,139 个要求保留两位小数的结果。

| 复算对象 | 高中 | 初中 | 总计 |
| --- | ---: | ---: | ---: |
| 数值知识点 | 117 | 61 | 178 |
| 普通题终答 | 7,882 | 7,936 | 15,818 |
| 迁移题终答 | 117 | 61 | 178 |
| 普通题数值中间步 | 4,735 | 7,033 | 11,768 |
| 迁移题数值中间步 | 72 | 41 | 113 |
| 核验总数 | 12,806 | 15,071 | **27,877** |
| 单位、精度或结果不符 | 0 | 0 | **0** |

### 可独立复算的典型修复

| 知识点 | 旧问题 | 新题或迁移题的计算依据 |
| --- | --- | --- |
| `h_chem.u01.t10.s3` | 连续氧化还原的自证与错项可能相撞 | 14 mmol Fe 先全部变成 Fe²⁺，再与另加的 10 mmol Fe²⁺ 一起氧化为 Fe³⁺。失电子量为 2×14＋14＋10＝52 mmol |
| `h_chem.u07.t10.s2` | 把排版指令写进派生式，不区分溶解度与溶度积 | 在纯水中忽略副反应，AB₂ 型盐有 Ksp＝s(2s)²。若 Ksp＝5324×10⁻¹²，s＝11×10⁻⁴ mol/L，回代成立 |
| `h_chem.u08.t04.s3` | `v // 2` 会截去半份产物 | 按理想分段电解，10 mmol CuCl₂ 先用 20 mmol 电子。共通过 43 mmol 电子，后段析氢 (43−20)/2＝11.5 mmol |
| `h_chem.u10.t04.s3` | 用整除做填隙比，掩盖非整数物质的量 | 最密堆积中四面体、八面体空隙数分别为主体原子数的 2 倍、1 倍。各填一半，24 mol 主体对应 36 mol 填隙原子 |
| `j_chem.u03.t07.s3` | 单字切片使答复退化为同义反复 | 分开宏观的元素、微观的原子与离子，依据核内质子数判定元素归属 |
| `j_chem.u05.t07.s2/s3` | 质量换算与剩余量使用非公约数整除 | 100 g 纯 CaCO₃ 完全分解给出 44 g CO₂。氢氧混合时按两者各自能生成的水量取较小值 |
| `j_chem.u08.t03.s3` | 把氢氧化钙当作降温析晶的典型物质，并出现重复单位 | 以硝酸钾降温、氯化钠蒸发对照，氢氧化钙在所示温区随升温溶解度降低 |
| `j_chem.u08.t04.s4` | 直接将溶液质量当溶剂量，并截去小数 | 315 g 饱和溶液、初始溶解度 50 g/100 g 水，对应 210 g 水。降至 45 g/100 g 水后析晶 10.5 g |
| `j_chem.u09.t07.s2` | 将 `Cu(NO3)2` 当可执行表达式，16 组参数全失效 | 改为氯化钠和硝酸银反应的实量计算。24 组全部有效。迁移题中 14.625×143.5/58.5＝35.875 g AgCl |

## 5. 化学方程式与学科红线

### 5.1 扫描口径

抽取行内与独立数学表达式、`\ce`、化学式纯文本、编译后的白板，以及 Node 执行交互脚本后可见的读数和方程式。解析括号、配离子、下标、显式电荷、电子、物态、条件及产物符号。按元素和净电荷分别列账，核对最简整数比、旁观离子、可逆性及适用的反应条件。反应条件有时写在题设或紧邻公式的说明里，核对时保留上下文。热化学方程式、平衡模型和实际制取条件分别处理。

| 口径 | 高中 | 初中 | 两科合并去重 |
| --- | ---: | ---: | ---: |
| 学科素材和交互输出中的反应式写法 | 338 | 103 | **411** |
| 共用诊断中单独校验的参考答案 | 7 | 4 | **10 种额外写法** |

“写法”按显示表达式去重，同一反应的中文、英文、TeX 和 Unicode 形式可能分别计数。独立抽取还从纯文本路径识别了 39 种 L1 写法、91 种 L11 写法。判错题中的故意错项保留为反例，不作为正确化学结论统计。所有选项均接受语法、渲染和剧透检查。对共用诊断的边界单列于第 9 节。

### 5.2 配平、条件、箭头与离子拆写清单

下表是能直接定位的代表性断言。每个算例按题设的介质、计量和物态判断。`⇌` 对应 mhchem 的 `<=>`，不可逆反应用 `->` 或带条件的方向箭头。

| 定位 | 校准后的反应或关系 | 检验点 |
| --- | --- | --- |
| 高中 u01.t06.s2 | Ca²⁺ ＋ HCO₃⁻ ＋ OH⁻ → CaCO₃↓ ＋ H₂O | 向碳酸氢钙溶液加少量强碱。过量时还需考虑滤液中的碳酸根 |
| 高中 u01.t10.s1 | MnO₄⁻ ＋ 5Fe²⁺ ＋ 8H⁺ → Mn²⁺ ＋ 5Fe³⁺ ＋ 4H₂O | 酸性条件，两边净电荷均为 +17，电子只计 5 份 |
| 高中 u02.t02.s2/s3 | 2Na₂O₂ ＋ 2H₂O → 4NaOH ＋ O₂↑。2Na₂O₂ ＋ 2CO₂ → 2Na₂CO₃ ＋ O₂ | 过氧化物中氧为 −1 价。后一反应已有气体参与，不再给氧气加 ↑ |
| 高中 u03.t03.s1/s2 | Al³⁺ ＋ 3NH₃·H₂O → Al(OH)₃↓ ＋ 3NH₄⁺。Al(OH)₃ ＋ OH⁻ → [Al(OH)₄]⁻ | 氨水按弱电解质保留。过量氨水与过量强碱的效果分开 |
| 高中 u04.t02.s1–s3 | C ＋ 2H₂SO₄（浓）→ CO₂↑ ＋ 2SO₂↑ ＋ 2H₂O。Cu ＋ 2H₂SO₄（浓）→ CuSO₄ ＋ SO₂↑ ＋ 2H₂O | 两式均须加热。用碳时两份硫都被还原，用铜时仅一份被还原。常温下铁遇浓硫酸钝化 |
| 高中 u04.t05.s1/s2 | Cu ＋ 4HNO₃（浓）→ Cu(NO₃)₂ ＋ 2NO₂↑ ＋ 2H₂O。3Cu ＋ 8HNO₃（稀）→ 3Cu(NO₃)₂ ＋ 2NO↑ ＋ 4H₂O | 主要还原产物与接触空气后的颜色分开 |
| 高中 u05.t07.s2 | 2CH₃CH₂OH ＋ O₂ → 2CH₃CHO ＋ 2H₂O | 注明铜催化、加热。区分催化氧化与燃烧 |
| 高中 u06.t04.s2 | 2SO₂ ＋ O₂ ⇌ 2SO₃ | 加热、催化剂。催化剂不改变给定反应的平衡常数和焓变 |
| 高中 u07.t06.s1/s2/s4 | CH₃COO⁻ ＋ H₂O ⇌ CH₃COOH ＋ OH⁻。CO₃²⁻ ＋ H₂O ⇌ HCO₃⁻ ＋ OH⁻ | 普通水解用平衡符号，碳酸根分步水解，保留弱酸分子 |
| 高中 u07.t06.s3 | Al³⁺ ＋ 3HCO₃⁻ → Al(OH)₃↓ ＋ 3CO₂↑ | 两者相互促进，按沉淀、逸气的实际方向处理 |
| 高中 u08.t03.s1/s2 | O₂ ＋ 4H⁺ ＋ 4e⁻ → 2H₂O。H₂ ＋ 2OH⁻ → 2H₂O ＋ 2e⁻ | 前者为酸性氧电极，后者为碱性氢电极，分属不同介质 |
| 高中 u08.t06.s1 | 2NaCl ＋ 2H₂O → 2NaOH ＋ H₂↑ ＋ Cl₂↑ | 在氯碱工业模型中标通电和两种气体，钠离子从阳极室向阴极室迁移 |
| 高中 u11.t06 | 溴乙烷与氢氧化钠水溶液共热生成乙醇，与其乙醇溶液共热发生消去生成乙烯 | 区分溶剂、取代和消去。检验溴离子前排除残碱干扰 |
| 高中 u12.t02–t03 | CH₃COOH ＋ C₂H₅OH ⇌ CH₃COOC₂H₅ ＋ H₂O。CH₃COOC₆H₅ ＋ 2NaOH → CH₃COONa ＋ C₆H₅ONa ＋ H₂O | 酯化为浓硫酸催化并加热。酸性水解为逆过程。酚酯在足量强碱中共热还要计酚羟基耗碱 |
| 高中 u13.t05.s1 | I₂ ＋ 2S₂O₃²⁻ → 2I⁻ ＋ S₄O₆²⁻ | 物质的量比 1∶2，净电荷同为 −4 |
| 初中 u04.t03 | 2H₂O → 2H₂↑ ＋ O₂↑。2H₂ ＋ O₂ → 2H₂O | 前者通电、后者点燃。相同条件下氢氧气体体积比约 2∶1，质量比约 1∶8 |
| 初中 u05.t03.s2 | CaCO₃ → CaO ＋ CO₂↑ | 煅烧标高温，产物二氧化碳逸出 |
| 初中 u06.t02.s2/s3 | C ＋ 2CuO → 2Cu ＋ CO₂↑。C ＋ CO₂ → 2CO | 同为高温，后一反应已有气体参与 |
| 初中 u07.t04 | Fe ＋ CuSO₄ → FeSO₄ ＋ Cu | 写亚铁盐。K、Ca、Na 遇盐的水溶液先考虑水的反应 |
| 初中 u09.t07 | NaCl ＋ AgNO₃ → NaNO₃ ＋ AgCl↓ | 复分解按沉淀、气体或水等生成条件判断，氯化银难溶于稀硝酸 |

### 5.3 专项判据和反例

- **氧化还原与电化学**　用元素化合价的总变化复算电子数。黄铁矿每个 FeS₂ 单位的铁和硫均贡献电子，4 个单位合计 44 份。铁生成 Fe₃O₄ 时按二价和三价分别计，合计 8 份。原电池放电时电子沿外电路由负极到正极，盐桥由离子迁移维持电中性。电解池阳极接电源正极，阴极接负极。分开检验充电、放电、燃料电池、氯碱与双极膜。
- **标准状况**　中学近似值限定在 0 °C、101 kPa 下的气体。水、四氯化碳、三氧化硫在这一条件下不能直接用 22.4 L/mol 换算。对常温近似值和液相另设分支。常温题中若用 24.5 L/mol，还要看给定温度、压强及近似条件。
- **平衡与焓变**　给定反应的平衡常数由温度决定。对 2A(g) ⇌ A₂(g)，恒温恒容充入惰性气体，反应物和产物分压不变。恒温恒压令体积加倍，各分压减半，Qp 变为原来的两倍。用放热反应的 500 K → 510 K 算例复核升温对 K 的影响。催化示意图两条路径的焓变均为 −30，能垒为 60 和 25，转化率终点相同。
- **水溶液**　仅在题设 25 °C 的近似下使用 Kw＝10⁻¹⁴。Kw＝10⁻¹² 时中性 pH＝6。对仅含 NaHA 的二元弱酸酸式盐溶液，物料守恒为 `c(Na⁺) = c(H₂A) + c(HA⁻) + c(A²⁻)`，电荷守恒为 `c(Na⁺) + c(H⁺) = c(OH⁻) + c(HA⁻) + 2c(A²⁻)`，消元得 `c(H⁺) + c(H₂A) = c(OH⁻) + c(A²⁻)`。有外加酸碱时重新列账。碳酸体系按表观 H₂CO₃* 处理。常数取值参照[酸的解离与 pH](https://www.bu.edu/aldolase/biochemistry/html_docs/2ab_WaterMolecForcespH25.pdf#page=26)及[草酸分步电离数据](https://slunik.slu.se/kursfiler/MV0218/20103.1920/Essington_1st_edition.pdf#page=224)。
- **选择性沉淀**　交互例题给定 lg Ksp 分别为 −37.4、−16.4、−19.6。以三价铁残余浓度不高于 10⁻⁵ mol/L、铜初始浓度 0.1 mol/L 且未饱和为准，25 °C 的模型区间为 3.2 ≤ pH < 4.7。4.7 标为铜刚达饱和。数值取决于题设常数、浓度与允许残留。
- **有机与材料**　核对丙酮还原、卤代烃消去、苯酚取代、醛酮鉴别、酯耗碱、保护基、肽键与缩聚计数。正丁烷的一氯代物有 2 种。二氯甲烷只有 1 种连接结构。对“2-乙基丁烷”按最长链重选母体，得到 3-甲基戊烷，按 [IUPAC 母体选择规则](https://iupac.qmul.ac.uk/BlueBook/P4.html)复核。除杂同时检查目标物是否被消耗、试剂带入的离子及其去除顺序。
- **物质结构**　区分离子化合物内部的共价键、分子间氢键与化学键。区分电子域和分子实际构型。乙烯平面结构有 5 个 σ 键与 1 个 π 键。复核第一电离能的周期趋势及 Mg/Al、P/S 等例外，参照[数据表一](https://ibchemistry.sg/wp-content/uploads/2024/09/2025-IB-Data-Booklet.pdf#page=14)和[数据表二](https://www.sqa.org.uk/files_ccc/SQA%20Databook%20for%20HN%20Chemistry.pdf#page=12)。

### 5.4 常驻红线清单

`test_atlas_chem_calibration_invariants.py` 在学科测试文件内维护 `SUBJECT_REDLINE_RULES`，每条包括代码、适用学科、编译后的模式及纠正建议。每条有一个应拒绝的错误样句和一个应接受的正例。另设 16 个方程式错误用例，确认漏配平、未约简、缺条件、净电荷不符、错误箭头、错误产物和未知元素确实会失败。

| 规则代码 | 适用 | 判据 |
| --- | --- | --- |
| `chem_oxidant` | 共用 | 氧化剂得到电子，被还原。 |
| `chem_reductant` | 共用 | 还原剂失去电子，所含元素的化合价升高。 |
| `h_chem_chlorine_iron` | 高中 | 铁在氯气中燃烧生成氯化铁。 |
| `chem_reactive_metal` | 共用 | 钾、钙、钠遇盐溶液要先考虑与水反应。 |
| `j_chem_iron_acid` | 初中 | 铁与稀盐酸生成二价铁盐。 |
| `chem_cu_hcl` | 共用 | 铜不能从稀盐酸中置换出氢。 |
| `h_chem_anode` | 高中 | 阳极发生氧化反应。 |
| `h_chem_cathode` | 高中 | 阴极发生还原反应。 |
| `h_chem_wire` | 高中 | 原电池放电时电子沿外电路从负极流向正极。 |
| `h_chem_salt_bridge` | 高中 | 盐桥内由离子迁移维持电中性。 |
| `h_chem_salt_ions` | 高中 | 盐桥中阳离子向正极一侧迁移，阴离子向负极一侧迁移。 |
| `h_chem_electrolyser` | 高中 | 外电源正极接阳极，负极接阴极。 |
| `h_chem_iron_passivity` | 高中 | 钝化形成保护膜，涉及化学变化。 |
| `h_chem_hno3` | 高中 | 铜遇浓硝酸主要生成二氧化氮，遇稀硝酸主要生成一氧化氮。 |
| `h_chem_stp_phase` | 高中 | 先确认是气体。标准状况下不能对水、四氯化碳或三氧化硫直接用气体摩尔体积。 |
| `h_chem_any_gas` | 高中 | 气体摩尔体积与温度和压强有关。 |
| `chem_catalyst_output` | 共用 | 催化剂改变速率，给定反应的平衡限度不变。 |
| `h_chem_catalyst_enthalpy` | 高中 | 催化剂改变历程和活化能，不改变反应焓或平衡常数。 |
| `h_chem_k_temperature` | 高中 | 给定反应的平衡常数由温度决定。 |
| `h_chem_dynamic_eq` | 高中 | 平衡是正逆反应速率相等的动态平衡。 |
| `h_chem_water_kw` | 高中 | 水的离子积随温度变化，须注明温度。 |
| `h_chem_neutral_ph` | 高中 | 中性是氢离子与氢氧根浓度相等。 |
| `h_chem_weak_acid` | 高中 | 弱电解质只部分电离，离子方程式保留分子形式。 |
| `h_chem_hydrolysis` | 高中 | 铵根水解使溶液呈酸性，醋酸根或碳酸根水解使溶液呈碱性。 |
| `h_chem_solubility_product` | 高中 | 纯固体不写入溶度积表达式。 |
| `h_chem_vsepr` | 高中 | 氨分子呈三角锥形，水分子呈折线形。 |
| `h_chem_hybrid` | 高中 | 乙烯的碳采用 sp² 杂化，乙炔的碳采用 sp 杂化，甲烷的碳采用 sp³ 杂化。 |
| `h_chem_crystals` | 高中 | 干冰是分子晶体，金刚石是共价晶体。 |
| `h_chem_coordination` | 高中 | 氯化钠型离子的配位数为六，氯化铯型为八。 |
| `h_chem_sigma_pi` | 高中 | 一个碳碳双键含一个σ键和一个π键。 |
| `h_chem_benzene` | 高中 | 苯环的六个碳碳键等同，π电子离域。 |
| `h_chem_ester` | 高中 | 足量强碱时，酚酯还要计入酚羟基的反应。 |
| `h_chem_isomers` | 高中 | 按等效氢分组，正丁烷有两种一氯代物，二氯甲烷只有一种连接结构。 |
| `h_chem_naming` | 高中 | 饱和烷烃先找最长碳链，“2-乙基丁烷”所指结构应命名为 3-甲基戊烷。 |
| `chem_impurity` | 共用 | 除去氯化钠中的碳酸钠时，适量稀盐酸可除杂，稀硫酸会引入硫酸钠。 |
| `j_chem_air_volume` | 初中 | 干燥空气中氧气约占体积的21%。 |
| `j_chem_water_poles` | 初中 | 电解水时负极得到氢气，正极得到氧气。 |
| `j_chem_water_ratio` | 初中 | 同温同压下氢气与氧气体积约为二比一，质量约为一比八。 |
| `j_chem_mass` | 初中 | 化学反应前后各类原子数目不变，分子总数可能改变。 |
| `j_chem_catalyst` | 初中 | 在给定反应前后催化剂的质量和化学性质保持不变。 |
| `j_chem_filter` | 初中 | 普通过滤可除去难溶性颗粒。 |
| `j_chem_solution_mass` | 初中 | 分母应为溶液质量，不能只算溶剂质量。 |
| `j_chem_saturated` | 初中 | 比较浓度还要限定温度和溶质种类。 |
| `j_chem_indicator` | 初中 | 酚酞无色也可能是酸性溶液。 |
| `j_chem_extinguish` | 初中 | 水吸热使温度降到着火点以下。 |
| `j_chem_boiling` | 初中 | 沸腾只改变水的状态。 |
| `j_chem_oxygen` | 初中 | 通常用氧气支持燃烧。 |
| `j_chem_element` | 初中 | 元素由质子数确定，同位素中子数不同。 |
| `j_chem_rust` | 初中 | 铁在潮湿空气中生锈通常要同时接触氧气和水。 |
| `j_chem_cylinder` | 初中 | 量筒的刻度向上增大，仰视使读数偏小。 |
| `j_chem_co2` | 初中 | 木条熄灭不能单独确认二氧化碳，氮气也不支持通常的燃烧。 |
| `j_chem_ph_paper` | 初中 | 测普通水溶液的pH时，用干燥试纸以免稀释试样。 |
| `j_chem_silver_chloride` | 初中 | 氯化银难溶于稀硝酸。 |
| `j_chem_oxide` | 初中 | 氧化物由两种元素组成且其中一种是氧。 |
| `j_chem_simple_substance` | 初中 | 单质还必须是纯净物，氧气和臭氧可以组成混合物。 |
| `j_chem_organic` | 初中 | 二氧化碳和碳酸盐等含碳物质按无机物处理。 |
| `h_chem_titration` | 高中 | 滴定管零刻度在上部，读数向下增大。 |
| `h_chem_conservation` | 高中 | 电荷守恒中各离子浓度按所带电荷数加权。 |
| `h_chem_stereo` | 高中 | 乙烯分子的六个原子共面。 |
| `h_chem_ionic` | 高中 | 某些离子化合物的多原子离子内还含有共价键。 |

## 6. 离线辅导、白板与交互

### 6.1 L6–L9 内容和路由

| 指标 | 高中起点 → 终验 | 初中起点 → 终验 |
| --- | ---: | ---: |
| L7 步骤索引条目 | 848 → 953 | 548 → 615 |
| L7 错因索引条目 | 1,272 → 2,843 | 816 → 1,724 |
| 帧序异常专题 | 9 → 0 | 3 → 0 |
| 帧号与顺序不符 | 15 → 0 | 4 → 0 |
| 白板帧数 | 508 → 508 | 335 → 336 |
| 口播字符数 | 17,932 → 38,010 | 13,034 → 23,395 |
| 口播长度范围 | 14–79 → 61–90 | 13–158 → 61–81 |
| 随堂短答 | 182 → 256 | 116 → 169 |
| 可接受答案写法 | 233 → 844 | 142 → 548 |

全部 211 个专题均为整数帧号 1–4，逐套调用白板编译器。844 条口播各不重复，2,340 条字幕首尾衔接，拼回文本与口播相同。逐帧核对讲述与对应板书、公式、符号说明及反例。清除把随机选择题和答案拼在口播尾部的内容。盖斯定律使用 `\Delta H_{(1)}`、`\Delta H_{(2)}`，避免化学式规范化过程把第二步焓变处理成氢气标记。

全部 211 张公式卡的易错点和反例在编译后逐字段核对。每个专题的主错因在该专题的每个子知识点都能查到追问，修复了仅核对首个子知识点时漏掉的分支。例如淀粉水解后的还原糖检验先追问残酸的影响，测定金属产氢量则要求区分曲线斜率与平台高度。

用实际离线接口检查 6,445 次高中查询、4,042 次初中查询，合计 10,487 次。计数为 696×4 个讲解入口、1,568×2 个步骤入口、4,567 个错因入口。每个返回值比对知识点、步骤、错因、类型和正文。新索引保留了原有的错因查找键。

使用 `grade_short_answer_pure` 跑完 1,392 个接受写法与 425 个定向反例。正例全部判对，负例中 115 个标为错因、310 个返回“不确定”，**错误答案被直接判对为 0 个**。“不确定”仅表示离线层未直接判对，未验证在线追问结果。

### 6.2 图表和三维场景

- 白板有 96 张对比卡、60 棵因果或分类树、43 张柱状图、12 张曲线图。核对编译前后的标签、连边、层次、符号和值。43 张柱状图按物种和单位绑定数值。12 张曲线按计量关系、端点、平台或计算模型验算。
- 初中酸碱图是等浓度 0.01 mol/L、起始 10 mL 的双向滴定，逐一检验每条曲线的 37 个点。等量点两方向均为 pH 7。另一个交互实验的起始液为 15 mL，分别按各自体积验算。两组等量稀盐酸与足量金属的示意曲线有相同的 100 mg 氢气平台。
- 14 个高中空间场景均通过结构校验和几何求解。由原子坐标复算甲烷约 109.47°、氨约 107°、水约 104.5°、BF₃ 约 120°。另核验乙烯平面、乳酸手性碳、三个 p 轨道取向，以及铜配合物四个赤道配体和两个较远轴向配体。
- 对晶胞用边界权重及相邻晶胞平移重新求最近邻。NaCl 图上的 14 个 Cl⁻ 位置和 13 个 Na⁺ 位置均摊后各为 4，配位数 6。CsCl 中两种离子各 1，配位数 8。体心、面心与金刚石常规晶胞的均摊数为 2、4、8，配位数为 8、12、4。另覆盖 125 组分数坐标和 3 种边长。

### 6.3 L11 学生可见输出

在现有 Node/V8 DOM 测试环境中运行实际 JavaScript。22 个模板的默认参数加 696 套知识点绑定共 718 个入口，展开 7,763 个状态。补充 2,430 组参数组合、3,485 个交互状态，对照独立算式检查读数及关键控件。另对 1,708 份规格各取普通与迁移实例，3,416 次显示投影均能生成内容。这里的覆盖是 DOM、SVG 属性与文本层，未做实体设备上的逐像素验收。

| 模块 | 检验内容 |
| --- | --- |
| `h_chem_a.py` | 温度与惰性气体、电子守恒、价态、酸碱分布和三守恒、电池与膜、分子及晶体模型 |
| `h_chem_b.py` | 气体性质与净化、选择性沉淀、周期性质和铝的两性、有机官能团与异构 |
| `h_chem_g6.py` | 逆合成、离子共存与标况、离子检验、浓稀酸及温度条件 |
| `j_chem.py` | 最简整数配平、溶解度、气体制取与收集、中和与复分解、金属活动性及多盐分段置换、微粒表示和过滤操作 |
| `j_chem_g6.py` | 电解水极性、气体体积与质量比、量筒读数和液柱高度联动 |

高中 u04.t02.s1–s3 依次打开热浓硫酸与碳、热浓硫酸与铜、常温浓硫酸与铁的专用实验。按实际课程绑定加载，分别断言硫进入二氧化硫和硫酸盐的份额。常温铁钝化时不显示持续产气的计量结果。

溶解度示例统一按每 100 g 水计。20 °C 下示例读数为 KNO₃ 31.6 g、NaCl 36 g、Ca(OH)₂ 约 0.165 g。未溶物不计入溶液质量。参照[硝酸钾与氯化钠数据](https://www.lut.edu.cn/__local/9/D0/68/5E06EBAAD5677DA4232798AA9FA_EE6B7E79_194FD49.pdf#page=107)和[氢氧化钙温度关系](https://enfijournals.enfi.com.cn/lskyen/article/pdf/20220116#page=3)。实验安全措辞参考 [ACS 教学实验室安全资料](https://www.acs.org/content/dam/pldp/center/lab-safety/publications/safety-in-academic-chemistry-laboratories-students.pdf)与 [CDC 氯气风险说明](https://www.cdc.gov/chemical-emergencies/chemical-fact-sheets/chlorine.html)。

## 7. 终验记录

### 7.1 两科质量门禁

本工作树的 `run_quality_gate` 接收“按种子加载题目的函数序列”。常驻用例使用每个知识点的实际加载器及完整原始题库，显式开启 `seed_count=20`、`full_symbolic=True`、`require_independent_solver=True`、`respect_baseline_exemptions=False`。不改共享默认配置。表中错误数为门禁记录数，不能与十科审计工单相加。

| 阶段 | 高中检查数 | 高中错误 起点 → 终验 | 初中检查数 | 初中错误 起点 → 终验 | 两科终验警告 |
| --- | ---: | ---: | ---: | ---: | ---: |
| QG-1 | 8,480 | 0 → 0 | 5,440 | 0 → 0 | 0 |
| QG-2 | 8,480 | 0 → 0 | 5,440 | 0 → 0 | 0 |
| QG-3 | 13,160 | 4 → 0 | 7,900 | 0 → 0 | 0 |
| QG-3b | 8,904 | 8 → 0 | 5,712 | 14 → 0 | 0 |
| QG-4 | 8,480 | 0 → 0 | 5,440 | 0 → 0 | 0 |
| QG-5 | 8,580 | 0 → 0 | 5,540 | 0 → 0 | 0 |
| QG-6 | 1 | 0 → 0 | 1 | 0 → 0 | 0 |
| QG-7 | 8,481 | 203 → 0 | 5,441 | 346 → 0 | 0 |

高中和初中各通过全部 8 个阶段。独立调用时高中耗时 41.59 秒，初中耗时 27.27 秒。QG-1 分别覆盖 424×20 与 272×20 次。质量门禁检查每个阶段的实际计数为正，并逐阶段断言错误和警告列表为空。

### 7.2 Node 与公式渲染

使用 Node v22.23.5，从只读 `dist/katex.mjs` 加载 KaTeX，再加载同一目录的 `contrib/mhchem.mjs`。每种表达式实际传给 `renderToString`，参数为 `{throwOnError:true, strict:"error", trust:false}`。若有异常才以宽松模式复测区分错误类别，两类任一非空均失败。相同字符串只渲染一次，同时按来源累计出现次数。

| 路径 | 出现次数 | 路径内去重 | 说明 |
| --- | ---: | ---: | --- |
| 高中原始及展开内容 | 276,741 | 2,226 | 含白板源与编译结果、模板和诊断 |
| 初中原始及展开内容 | 68,973 | 692 | 同上 |
| 两科原始及展开合计 | 345,714 | 2,812 | 已去除两科相同表达式的重复种类 |
| 高中应用显示转换 | 173,268 | 376 | 经过 `_format_step_display_text` |
| 初中应用显示转换 | 34,681 | 137 | 同上 |
| 两科显示合计 | 207,949 | 498 | 相对原始集合多出 175 种写法 |
| 合并 | **553,663** | **2,987** | 其中 418,369 处含 `\ce` 或 `\pu` |

```json
{"katex":"0.16.27","count":553663,"unique":2987,"ceOrPu":418369,"hardCount":0,"strictCount":0,"failures":[]}
```

L4 的重复文字改为按情境索引取值后，原始及展开内容的公式计数由 351,992 处降为 345,714 处。减少的 6,278 处是重复存储，应用显示仍有 207,949 处表达式，两科合并去重后仍为 2,987 种。

起点的初筛发现未定义的 `\pH`、损坏的宏名和被放入数学环境的中文标点等问题。初筛包括脚本的源代码片段，提取口径与终验不同，不把两次总量直接换算为修复率。终验另检查了学生可见的 HTML、SVG 和交互文本，源码正则锚点不计为化学公式。

### 7.3 指定 pytest 文件

| 文件 | 12 月 13 日原命令通过数 | 本轮原命令通过数 | 本轮起点基准补跑通过数 |
| --- | ---: | ---: | ---: |
| `test_atlas_chem_calibration_invariants.py` | 100 | 102 | 102 |
| `test_h_chem_verifiers.py` | 21 | 19 | 21 |
| `test_hs_chem_bio_flagship_32_full_symbolic.py` | 8 | 8 | 8 |
| `test_hs_chem_bio_kit_v2_templates.py` | 52 | 52 | 52 |
| `test_junior_iron_triangle_verifiers.py` | 12 | 12 | 12 |
| `test_junior_flagship_48_full_symbolic.py` | 5 | 5 | 5 |
| `test_junior_kit_v2_templates.py` | 102 | 102 | 102 |
| `test_stem_atlas_invariants.py` | 49 | 49 | 49 |
| `test_stem_atlas_integrity.py` | 20 | 20 | 20 |
| **通过 / 收集** | **369 / 369** | **369 / 371** | **371 / 371** |

均使用本工作树 `.venv` 的 Python 3.12.13 与 pytest 9.2.0。上表所列三轮独立计数。

- 12 月 13 日原命令为 `369 passed in 406.56s (0:06:46)`。此后新增浓硫酸场景与同步分片两项测试，改动高中 u04 的两个实验绑定，对高中模板换行，调整 L4 存储结构。已比对原有高中验证器读取的知识点 ID、锚点和名称，内容一致。
- 本轮原命令为 `1 failed, 369 passed, 1 skipped in 765.53s (0:12:45)`。`test_h_chem_verifiers.py` 第 36–37 行指定了工作树外的固定路径 `D:\Lucern-Dev-Forge\gpu_runs\s2b_content_factory`。`test_kc_templates_hchem_46_v1_plus_45_v2_union` 在第 419 行读取 `ten_subject_exemplars_160.json` 时出现 `FileNotFoundError`。`test_all_120_hc_misconception_codes_covered_and_routable` 因第 50–51 行找不到 `ten_subject_misconceptions_v2.json` 而跳过。
- 起点基准补跑为 `371 passed in 733.15s (0:12:13)`。仅在该进程中把上述两个缺失文件的路径变量改指向独立基准导出的临时文件。不改测试文件、断言、判题代码或选取范围，收集的 371 个用例 ID 完全相同。四份原有旗舰测试给出十科 160 个 ID，原有错因表给出 1,114 个键。两项测试实际取其中的 16 个高中化学旗舰 ID 和 120 个 `hc_` 键。均来自 `bc8ecf4`，没有从待测题库、模板或检查器反推参考结果。补跑可验证这些断言，不能证明导出物与缺失的 S2B 原件逐字节一致。

8 个新增或修改的 Python 文件使用 Ruff 0.8.4 通过 `ruff check` 和 `ruff format --check`。第三笔提交另含高中模板一个选项列表的换行整理，整理前后 Python 抽象语法树相同。

## 8. 复跑方法与变更边界

在 PowerShell 中进入本工作树 `dt-src`。下例将临时数据限制在学科目录中，`--katex-dist` 使用只读路径。复跑时应在普通 Python 模式下启用断言。

```powershell
Set-Location -LiteralPath 'D:\Lucern-Worktrees\atlas-chem\dt-src'
$python = (Resolve-Path -LiteralPath '.venv\Scripts\python.exe').Path
$dist = 'D:\Lucern-Release-Repo\dt-src\web\node_modules\katex\dist'
$run = Join-Path (Get-Location) ('deeptutor\learning\atlas\subjects\h_chem\_verify_' + [guid]::NewGuid().ToString('N'))
New-Item -Path $run -ItemType Directory | Out-Null
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTHONUTF8 = '1'
$env:PYTEST_ADDOPTS = '-p no:cacheprovider'
$env:PYTHONPATH = (Get-Location).Path
$env:TEMP = $run
$env:TMP = $run
$env:TMPDIR = $run
$env:OPEN_DEEPTUTOR_TEST_HOME = Join-Path $run 'home'
$env:DEEPTUTOR_DATA_DIR = Join-Path $run 'data'
& $python -B -c 'import sys, deeptutor; print(sys.executable, deeptutor.__file__)'
& $python -B scripts/audit_mastery_all10.py --output-dir (Join-Path $run 'audit')
if ($LASTEXITCODE -ne 0) { throw 'all10 execution failed' }
foreach ($subject in 'h_chem','j_chem') {
    $file = Join-Path $run ('audit\tickets_' + $subject + '.json')
    $result = Get-Content -LiteralPath $file -Encoding UTF8 -Raw | ConvertFrom-Json
    if ($result.total_tickets -ne 0 -or $result.tickets.Count -ne 0) { throw $subject }
}
& $python -B -m tests.learning.test_atlas_chem_calibration_invariants --katex-dist $dist
if ($LASTEXITCODE -ne 0) { throw 'chemistry rendering failed' }
$tests = @(
    'tests/learning/test_atlas_chem_calibration_invariants.py'
    'tests/learning/test_h_chem_verifiers.py'
    'tests/learning/test_hs_chem_bio_flagship_32_full_symbolic.py'
    'tests/learning/test_hs_chem_bio_kit_v2_templates.py'
    'tests/learning/test_junior_iron_triangle_verifiers.py'
    'tests/learning/test_junior_flagship_48_full_symbolic.py'
    'tests/learning/test_junior_kit_v2_templates.py'
    'tests/learning/test_stem_atlas_invariants.py'
    'tests/learning/test_stem_atlas_integrity.py'
)
& $python -B -m pytest -v @tests
if ($LASTEXITCODE -ne 0) { throw 'chemistry regression failed' }
```

专属文件中的 `test_twenty_seed_full_symbolic_no_exemptions` 同时执行两科严格质量门禁。审计文件和临时数据保存在 `$run` 内，核对后可清理该次专属目录。在独立工作树根目录核查提交范围。

```powershell
Set-Location -LiteralPath 'D:\Lucern-Worktrees\atlas-chem'
git status -uall -s
git diff --check bc8ecf4..HEAD
git diff --name-only bc8ecf4..HEAD
git log --oneline bc8ecf4..HEAD
git log -1 --format=%h -- dt-src/scripts/audit_reports/boost_5_chem_report.md
```

### 8.1 缺少外部 S2B 文件时的独立复核

本节与原命令分开执行。回到工作树的 `dt-src` 目录，沿用上文的 `$python`、`$run` 和 `$tests`。先核对数据来源，再仅对原路径缺失的输入重新指定路径。导出时只取两项断言依赖的 ID 和键。下列命令与本次补跑采用相同的基准和测试选择，路径变量仅在该 Python 进程有效。

| 临时输入 | 来自起点提交的内容 | 导出文件 SHA-256 |
| --- | --- | --- |
| `baseline_flagship_ids.json` | 四个学科组各自维护的 `FLAGSHIP_32_IDS` 与 `FLAGSHIP_48_IDS` | `a41a6deee1898306247d4aad5d75d28dc3acf1fe24b5185c7e3b5d3a4e24429c` |
| `baseline_taxonomy_keys.json` | `MISCONCEPTION_TAXONOMY` 的全部键 | `b9950f552bd861cf13ec31774db6121f51f1aacc19c6f2e89a5a7f560232b7ee` |

```powershell
Set-Location -LiteralPath 'D:\Lucern-Worktrees\atlas-chem\dt-src'
$check = Join-Path $run 'pinned_check.py'
$source = @'
import ast, json, os, subprocess, sys
from collections import Counter
from pathlib import Path
import pytest

def pinned(path):
    data = subprocess.check_output(["git", "show", "bc8ecf4:dt-src/" + path.as_posix()])
    assert path.read_bytes() == data, path
    return data

root = Path(os.environ["TEMP"])
assert root.resolve().is_relative_to(Path("deeptutor/learning/atlas/subjects/h_chem").resolve())
files = sorted(Path("tests/learning").glob("test_*flagship_*_full_symbolic.py"))
assert len(files) == 4
ids = []
for path in files:
    for node in ast.parse(pinned(path)).body:
        if isinstance(node, ast.AnnAssign) and node.target.id in ("FLAGSHIP_32_IDS", "FLAGSHIP_48_IDS"):
            ids.extend(ast.literal_eval(node.value))
counts = Counter(k.split(".")[0] for k in ids)
assert len(set(ids)) == len(ids) == 160 and len(counts) == 10 and set(counts.values()) == {16}
pinned(Path("deeptutor/services/practice/misconceptions.py"))
pinned(Path("tests/learning/test_h_chem_verifiers.py"))
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY

codes = sorted(MISCONCEPTION_TAXONOMY)
assert len([k for k in codes if k.startswith("hc_")]) == 120
exemplars = root / "baseline_flagship_ids.json"
taxonomy = root / "baseline_taxonomy_keys.json"
exemplars.write_text(json.dumps([{"sub_kc_id": k} for k in ids]), encoding="utf-8")
taxonomy.write_text(json.dumps(codes), encoding="utf-8")
print("Using bc8ecf4 reference exports", len(ids), len(codes), flush=True)

class ReferencePaths:
    def pytest_collection_modifyitems(self, items):
        modules = {item.module for item in items if item.path.name == "test_h_chem_verifiers.py"}
        assert len(modules) == 1
        module = modules.pop()
        if not module.S2B_EXEMPLARS.exists():
            module.S2B_EXEMPLARS = exemplars
        if not module.S2B_MISC_V2.exists():
            module.S2B_MISC_V2 = taxonomy

sys.exit(pytest.main(["-v", *sys.argv[1:]], plugins=[ReferencePaths()]))
'@
[IO.File]::WriteAllText($check, $source, [Text.UTF8Encoding]::new($false))
& $python -B $check @tests
if ($LASTEXITCODE -ne 0) { throw 'baseline reference regression failed' }
```

扩展检查另行复跑。下列命令会报告第 9 节列出的 13 个问题。

```powershell
$extra = @(
    'tests/learning/test_hs_chem_bio_kit_v2_templates.py'
    'tests/learning/test_kit_v2_visual_integrity.py'
    'tests/learning/test_v1_1_g6_12_new_templates.py'
    'tests/learning/test_v1_1_g1_kit_and_diagram_fixes.py::test_all_79_templates_execute_in_node_v8_zero_nan_zero_unclipped_overflow'
    'tests/learning/test_v1_1_g1_kit_and_diagram_fixes.py::test_g20_g21_g24_science_and_math_template_fixes'
    'tests/learning/test_junior_kit_v2_templates.py'
    'tests/learning/test_html_templates_no_raw_dollar.py'
    'tests/learning/test_v1_1_g6_domestic_splits_and_uprob_scenes.py::test_g6_oversized_splits_zero_orphans_and_valid_default_params'
    'tests/learning/test_v1_1_g6_domestic_splits_and_uprob_scenes.py::test_g6_coverage_closures_and_u_prob_sibling_pairs_preserved'
    'tests/learning/test_wave_b_e2_static_gates.py'
)
& $python -B -m pytest -q --tb=short @extra
```

### 8.2 冻结文件核对

以下 Git blob 在 `bc8ecf4` 与终验内容中相同。其余 8 科、`api/`、`web/`、`apps/` 无改动。

| 路径，均相对 `dt-src` | Git blob |
| --- | --- |
| `deeptutor/learning/atlas/invariants.py` | `0667a9673b48c986787ac41cc5ff7a0b072a9123` |
| `deeptutor/learning/atlas/offline_packs/asset_sync_manifest.json` | `72235aa0dbe4c9b2a65d2f0a4381038fd1d0a079` |
| `tests/learning/test_stem_atlas_invariants.py` | `fe3ddce467ef48fa3d02a5c2188e726f329d77de` |
| `deeptutor/learning/atlas/diagnostic_templates.py` | `abd34c522d139bc22f828bd2485711e7bd33065c` |
| `deeptutor/learning/atlas/kit_v2/shell.py` | `9866707c01d09f99be29d878d27540d724ea0cb2` |
| `deeptutor/learning/atlas/offline_packs/source_slices/h_chem.jsonl.gz` | `b5ae07f165ac16f7e87c255f94ed0114f4bf4f09` |
| `deeptutor/learning/atlas/offline_packs/source_slices/j_chem.jsonl.gz` | `741b77042704504f1add406d0a6ee0d631331ff6` |
| `deeptutor/learning/atlas/offline_packs/diagrams_v2/h_chem.jsonl.gz` | `590d13af0fd0ae8499e1dd3abd4c95709be8bc4c` |
| `deeptutor/learning/atlas/offline_packs/diagrams_v2/j_chem.jsonl.gz` | `0169b3dee802acf6605ca791562f4e774a82bb6c` |
| `tests/learning/test_h_chem_verifiers.py` | `11e1fce87367fa39c4e09245271d4132dd0284d7` |
| `deeptutor/services/practice/misconceptions.py` | `5fb5ed12d577d317f9c096b0a1a7dba859669a0d` |
| `tests/learning/test_hs_chem_bio_flagship_32_full_symbolic.py` | `7cdbbd93726b7b706cedfb4623c7a37a7ce7e46a` |
| `tests/learning/test_hs_math_phys_flagship_32_full_symbolic.py` | `f42ecf4469e73782a45e11df533c709c8350112f` |
| `tests/learning/test_junior_flagship_48_full_symbolic.py` | `2e662e196b13e579605ea46d2ff06d88b5ed0ec4` |
| `tests/learning/test_univ_flagship_48_full_symbolic.py` | `b0f5a9c5f1f42b8830a30dd0c754574fe4d527cb` |

### 8.3 修改过的离线包

下表提供实际压缩文件的 SHA-256，方便 Boost 7 合并时复核。`asset_sync_manifest.json` 保持起点内容，这些新包的摘要尚未同步到发布清单。

| `offline_packs/` 下的相对路径 | 行数 | 压缩字节 | SHA-256 |
| --- | ---: | ---: | --- |
| `boss/h_chem.jsonl.gz` | 110 | 528,724 | `b198393de4a070ba4dcd5c401c626974e9e95227d7a08ad1759c21b21673bae6` |
| `feynman/h_chem.jsonl.gz` | 424 | 148,283 | `9a6b9fd30947fc67470ceda0eb61aac917fe3cac08e96baa014da8a5c96614c8` |
| `trees/h_chem.jsonl.gz` | 424 | 214,104 | `b7c7dc2c89f549253333ab768dd46a2df736c1e4c6417239436e8f2124cfeaf8` |
| `whiteboard_frames/h_chem.jsonl.gz` | 127 | 173,744 | `e945e3e0cb3f110dddc4e3be67f17d518e1a7ebe40e27fa20a6003958a98697e` |
| `variants/h_chem_part01.jsonl.gz` | 832 | 1,564,409 | `7e52f062a2ccc5c9b899f6e35f54588c3eedb6657af878425ee81517ac6c620c` |
| `scenes_v1/h_chem.jsonl.gz` | 14 | 2,728 | `1bd2282d82d10e719222e0d65180193f5e3f3ec3b5c5e286f7c30283a922715f` |
| `boss/j_chem.jsonl.gz` | 70 | 335,923 | `5c40a2504955a0fd7fc3ad0ea9c1005498c7a559384d1d6b485a6a29baae4536` |
| `feynman/j_chem.jsonl.gz` | 272 | 96,108 | `c5c50bfe543568adffdacfabec5060ccd43c1dbcee621cb2cc170610995d4ef7` |
| `trees/j_chem.jsonl.gz` | 272 | 146,364 | `b1aa115772c0a01ebe79069dd43649df13734fe536d7ef15cb84671388576f00` |
| `whiteboard_frames/j_chem.jsonl.gz` | 84 | 113,067 | `964dfdefb196b3c2be0631ca44214f21f47d162684a4c4d4f75e5714cdec0c30` |

### 8.4 Boost 7 合并核对

冻结清单为本次变更涉及的两个目录记录了汇总摘要。按同步脚本的 `_verify_repo_directory_shards` 检查整个目录的大小、gzip、JSONL 与内容格式，两个目录均通过。核对时将新算的摘要与冻结值另行比较，二者有差异，**尚未通过发布清单的一致性验收**。表中为本分支状态。其他学科合并后要按最终目录重新计算。

| 目录 | 冻结清单字节 | 本分支字节 | 行数 | 本分支目录摘要 |
| --- | ---: | ---: | ---: | --- |
| `variants` | 5,081,142 | 5,354,296 | 3,291 | `3636ba07b0367da2998fa34c8f79516ebf2497f1693c02fa14a472d71cf0d1a7` |
| `whiteboard_frames` | 805,486 | 945,962 | 1,212 | `e747085cf5a669efb4cc19c9e622b3743028318c26c82082667282f0ba8a639f` |

### 8.5 在本地复核 24,960 个高中变体情境

在 `dt-src` 下沿用第 8 节的 Python 环境。比较对象为首次校准后的第 1 笔提交与本次最终分片，工单的起点仍为 `bc8ecf4`。以下脚本直接读取 Git 对象和当前文件，校验原有字段、记录顺序、迁移题和每条判断。

```powershell
@'
import gzip, hashlib, json, subprocess
from pathlib import Path
from scripts.audit_mastery_all10 import _enumerate_full_variant_envs
from scripts.sync_cloud_assets import MAX_SHARD_BYTES

path = Path("deeptutor/learning/atlas/offline_packs/variants/h_chem_part01.jsonl.gz")
first = subprocess.check_output(["git", "show", "8117675:dt-src/" + path.as_posix()])
def rows(blob):
    return [json.loads(line) for line in gzip.decompress(blob).splitlines()]

before, after = rows(first), rows(path.read_bytes())
assert len(before) == len(after) == 832 and path.stat().st_size <= MAX_SHARD_BYTES
digest = hashlib.sha256()
count = 0
for old, new in zip(before, after, strict=True):
    pool0 = old["spec"].pop("variant_pool")
    pool1 = new["spec"].pop("variant_pool")
    assert old == new
    envs, checked, valid, errors = _enumerate_full_variant_envs(pool1)
    assert len(envs) == checked == valid == 30 and not errors
    for source, (params, raw, ok, error) in zip(pool0["scenarios"], envs, strict=True):
        assert ok and not error and len(source) == 29
        expanded = {k: params[k] for k in source}
        assert expanded == source == {k: raw[k] for k in source}
        line = json.dumps(expanded, ensure_ascii=False, separators=(",", ":"))
        digest.update((line + "\n").encode("utf-8"))
        count += len(expanded)
assert count == 723840
assert digest.hexdigest() == "327cea54d9cea896e5ae9ed25cfe006e47edd342f971eb9305700748a2715c43"
print(count, digest.hexdigest())
'@ | & $python -B -
if ($LASTEXITCODE -ne 0) { throw 'L4 equivalence check failed' }
```

## 9. 验收边界和后续集成事项

1. **共享诊断模板**　`diagnostic_templates.py` 属于冻结范围。其配平诊断有故意未配平、未约简的错误选项，部分参考式只列系数，省略反应条件或用等号代替反应符号。参考答案核验原子、电荷和最简比，所有选项均实际渲染。共享标况题仍有题干询问“分子数”、选项使用 mol 的量纲表述，另有通用题落到蔗糖溶液情境。现有注册表下高中诊断标为专用 / 通用的入口为 403 / 21，初中为 144 / 128。后续宜在共享生成器统一修订，保持同一诊断入口在各端一致。
2. **切片与静态图**　L8 存放排序后的引用元数据。高中 77 点、初中 28 点没有切片，现有检索包未提供这些点的可靠候选。两科共有 105 个知识点暂缺引用，未虚构页码或补入无关材料。59 张冻结静态图的空审计、损坏 SVG 与残留占位符计数均为 0，部分沿用旧标题或通用示意。静态图没有全部重新绘制。
3. **扩展检查**　另用一组包含通用可视化和跨学科静态检查的测试补查，其中 2 个文件与指定套件重合，结果为 267 项通过、13 项失败。其中 12 个模板触发 `test_v1_1_g6_12_new_templates.py:161` 的整页 `"^" not in html_none` 断言，涉及 3 个化学模板和 9 个其他学科模板。三个化学模板分别为有机逆合成、离子共存与气体摩尔体积、水的电解。共用 `kit_v2/shell.py` 第 186、188、203 行含 JavaScript 正则起始锚点，12 页各有 3 处，全部位于脚本内。另对 3 个化学模板执行可视化审计，硬错误和软警告均为 0。53 个非空 SVG 文本标签的最大宽度为 30 列，低于 34 列的限制。另 1 项为 `test_wave_b_e2_static_gates.py:160`，线性代数 `u03.t09.s2`、`u03.t10.s3`、`u07.t07.s2` 共用 `0, 1, 2, 3` 选项集。以上为首条触发断言的选项组。复核全部 3,992 个规格产生的原始选项、实例选项、步骤选项和迁移选项四类分组后，涉及高中化学或初中化学的跨知识点重复组均为 0。相关共用代码、测试和其他学科题库均保持原样。扩展结果不与指定套件相加。
4. **复核方式**　独立复算指从化学关系、可见题面、实际几何坐标或交互读数重新推导。人工语义复核与程序断言互补。结果不代表第三方教材审定、逐句形式化证明、在线模型实测或整版发布批准。

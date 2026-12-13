# Boost 4 数学线终验报告

**范围**　Lucern 精通之路 · 人教 A 版高中数学 `h_math` 与人教版初中数学 `j_math` · L1–L11

**核验日期**　2026-12-13（北京时间）　**分支**　`feat/atlas-math`　**起点**　`bc8ecf4a11b5f3352d463b3f1b505ba0a958e09c`

## 1. 结论和交付边界

两科 L3–L8 的工单从 **2,631 条降至 0**。高中数学全层工单为 0。初中数学保留原有的 **59 项 L10 `diagram_null_vlm_audit`**，缺失的视觉审核结论仍为空。两科使用全部主库题、每题 20 个种子运行全符号门禁，所有阶段均为 0 错误、0 警告。真实 Node KaTeX 依指定口径加扫 L4，共 1,299,318 个片段，`hardCount = 0`、`strictCount = 0`。指定的九文件 pytest 结果见第 7 节。

本次结论限于数学线的本地验收。其他八科的 **4,560** 条工单未变。同步清单仍记录合并前状态，须由 Boost 7 串行更新。本文不作全产品发布判定，也没有给未审图片打分。

| 本地提交 | 文件数 | 范围 |
|---|---:|---|
| `6a1a2fd` | 37 | 高中 14 个单元、课程计划、14 份主库、L2 和 Kit 代码、6 个压缩包，含原地修复的 `variants/h_math_part01.jsonl.gz` |
| `da55906` | 36 | 初中 14 个单元、课程计划、14 份主库、L2 和 Kit 代码、5 个压缩包 |
| 本报告所在提交 | 2 | `tests/learning/test_atlas_math_calibration_invariants.py` 与 `scripts/audit_reports/boost_4_math_report.md` |

在 `D:\Lucern-Worktrees\atlas-math` 核对起始 HEAD、分支与空工作树。下文相对路径基于 `dt-src`。两个 `scenes_v1` 包需改正拖动与退化情形，使用了追加授权。两个 `source_slices` 保持原字节。没有安装依赖、改共享门禁、更新清单、改写历史或发布到远端。

### 1.1 教材与考试口径

- 高中按人教 A 版 2019 教材必修第一、二册和选择性必修第一至三册组织。对照[普通高中数学课程标准](https://www.pep.com.cn/xw/zt/rjwy/gzkb2020/202205/P020220517519489596282.pdf)、[人教社高中教材说明](https://www.pep.com.cn/xw/zt/rjwy/rjsd11tgzjksjs/)与[中国教育考试网数学试卷专家点评](https://www.neea.edu.cn/html1/report/2401/431-1.htm)，重点区分定义、必要与充分条件、参数边界以及多步推理。原图谱含二阶导数等拓展点，保留并说明适用范围。
- 初中对照[义务教育数学课程标准（2022 年版）](https://www.moe.gov.cn/srcsite/A26/s8001/202204/W020220420582346895190.pdf)、[人教社七至九年级教材介绍](https://www.pep.com.cn/xw/zt/hd/12/xjcjs/cz/202408/t20240826_1994351.html)与[上海市教育考试院数学试卷评析](https://www.shmeea.edu.cn/page/03500/20240619/18596.html)。按原式定义域、几何条件、运算与推理给出可复核的过程。地方试卷仅用作中考题型参照。梯形中位线等保留拓展标识。
- 公开资料用于核对课程范围和题型。具体答案用数学推导、独立求解或反例检验。L8 现有讲义索引并非人教教材逐页证明，不能据此声称已完成教材逐页核对。

## 2. 十科审计前后对照

同一份 `scripts/audit_mastery_all10.py` 分别读取起点和终态。计数依脚本输出，保留其对 L3、L4、L5、L6、L7、L8、L10 的分层定义。L1、L2、L9、L11 有单独校验。

| 层级 | 高中修复前 | 高中修复后 | 初中修复前 | 初中修复后 |
|---|---:|---:|---:|---:|
| L3 主库 | 414 | 0 | 366 | 0 |
| L4 变体 | 1,794 | 0 | 0 | 0 |
| L5 Boss | 31 | 0 | 24 | 0 |
| L6 费曼卡 | 0 | 0 | 0 | 0 |
| L7 辅导树 | 1 | 0 | 1 | 0 |
| L8 来源污染 | 0 | 0 | 0 | 0 |
| **L3–L8 合计** | **2,240** | **0** | **391** | **0** |
| L10 缺 VLM 记录 | 0 | 0 | 59 | 59 |
| **脚本返回工单总数** | **2,240** | **0** | **450** | **59** |

| 遍历对象 | 规格数前 → 后 | 参数组合前 → 后 | 有效组合前 → 后 | 工单数前 → 后 |
|---|---:|---:|---:|---:|
| 高中数学 | 1,466 → 1,466 | 42,449 → 44,817 | 38,753 → 41,649 | 2,240 → 0 |
| 初中数学 | 558 → 558 | 678,588 → 638,678 | 487,448 → 474,703 | 450 → 59 |
| 十科 | 8,283 → 8,283 | 850,075 → 812,533 | 639,192 → 629,343 | 7,250 → 4,619 |

起点与终态审计分别耗时 144.37 秒和 121.53 秒。两笔数据提交后再次运行，用时 115.00 秒。排除生成时间和耗时，11 份 JSON 与终态逐字段一致。分层重算有效组合，结果如下。

| 学科 | L3 主库前 → 后 | L4 变体前 → 后 | L5 Boss 前 → 后 | 净变动 |
|---|---:|---:|---:|---:|
| 高中 | 9,036 → 10,183 | 26,677 → 26,760 | 3,040 → 4,706 | +2,896 |
| 初中 | 464,655 → 470,303 | — | 22,793 → 4,400 | −12,745 |

**初中减少的 12,745 个有效组合来自 Boss 池的取舍。** 主库净增 5,648 个，Boss 净减 18,393 个。原 Boss 每题有 5 条情景模板，再与参数网格组合。新包为每题直接保存 40 个带完整三步解答的情景，未保留原网格的全部数字排列。按包内原始情景文本去重，初中从 532 种到 4,400 种，高中从 574 种到 4,706 种。该数字受展开方式影响，不能据此断言题型多样性同比增加。

保留原有 28 个单元和全部 2,024 个主规格，各规格均有有效实例。两科子知识点、Boss 和场景 ID 集合与起点逐一相同。2,024 个主规格 ID 和 2,024 个迁移题 ID 均唯一，两组无交集。没有删除模板、隔离题目或减少遍历种子来消除工单。有效组合数描述可实例化的参数单元，不能直接当作不同知识点的数目。

### 2.1 全部数学 L3–L8 问题码

| 问题码 | 高中前 | 初中前 | 高中后 | 初中后 |
|---|---:|---:|---:|---:|
| `unseen_transfer_bare_letter` | 1249 | 294 | 0 | 0 |
| `bare_letter_final_answer` | 890 | 15 | 0 | 0 |
| `step1_boilerplate_repetition` | 37 | 9 | 0 | 0 |
| `duplicate_scenario_within_spec` | 15 | 6 | 0 | 0 |
| `duplicate_scenario_across_items` | 13 | 3 | 0 | 0 |
| `degenerate_short_scenario` | 2 | 13 | 0 | 0 |
| `option_collision_wi_wj` | 11 | 3 | 0 | 0 |
| `derived_cartesian_crash` | 4 | 8 | 0 | 0 |
| `derived_latex_backslash` | 1 | 10 | 0 | 0 |
| `vague_or_empty_stem` | 1 | 10 | 0 | 0 |
| `option_collision_ok_wi` | 5 | 3 | 0 | 0 |
| `cross_unit_keyword_leak` | 6 | 1 | 0 | 0 |
| `derived_eval_crash` | 0 | 6 | 0 | 0 |
| `derived_non_gcd_floordiv` | 1 | 2 | 0 | 0 |
| `option_collision` | 0 | 3 | 0 | 0 |
| `unresolved_placeholder` | 0 | 3 | 0 | 0 |
| `latex_vec_hat_numeric_leak` | 2 | 0 | 0 | 0 |
| `math_reversed_ellipsis_set` | 1 | 0 | 0 | 0 |
| `blind_regex_garble_artifact` | 1 | 0 | 0 | 0 |
| `prob_out_of_bounds` | 1 | 0 | 0 | 0 |
| `constraint_eval_crash` | 0 | 1 | 0 | 0 |
| `zero_valid_cartesian_combos` | 0 | 1 | 0 | 0 |

### 2.2 冻结数据与索引

将另外八份 `tickets_*.json` 去掉生成时间后逐字段比较，内容完全一致。`h_bio` 2,126、`h_chem` 2,129、`j_chem` 286、`u_calc` 19，`h_phys`、`j_phys`、`u_linalg`、`u_prob` 各 0。两科 L10 原包均未变，高中 138 条、初中 228 条。过滤初中原有 L10 工单，只忽略审计器重新编号的 `ticket_id`，其余字段与顺序 59/59 相同。两科无新增无效 SVG。

L8 通过 `check_inv7_source_slices`，两科可读切片为 1,144 / 1,142，分别对应 427 / 424 个子知识点。高中 27 个、初中 24 个子知识点仍无指针。记录引用的是现有开放讲义，部分跨年段，未按教材原文补造页码或定位置信度。无污染工单不代表来源覆盖率为 100%。

| 保持不变的文件 | Git blob 前 12 位 |
|---|---|
| `deeptutor/learning/atlas/invariants.py` | `0667a9673b48` |
| `offline_packs/asset_sync_manifest.json` | `72235aa0dbe4` |
| `tests/learning/test_stem_atlas_invariants.py` | `fe3ddce467ef` |
| `scripts/audit_mastery_all10.py` | `7f89eaae2fac` |
| 高中、初中 `source_slices` | `ed7f4c0c6c5e`、`2d375655d7e5` |
| 高中、初中 `diagrams_v2` | `38c5f1bccd88`、`56198ae2c66e` |

## 3. 从定义到可判定答案

### 3.1 L1 知识点与 L2 双语检查题

高中、初中保留 454、448 个子知识点。分别改写 161、110 个知识点标题，核对课程计划、单元、主库、变体、费曼卡和白板引用。L2 对每个模板的 `choice` / `randint` 有限路径逐个展开，覆盖常规题和迁移题，实际调用两种语言的 `render_checkpoint_mcq`。

| L2 指标 | 高中 | 初中 |
|---|---:|---:|
| 注册模板 | 101 | 99 |
| 常规 / 迁移路径 | 430 / 461 | 603 / 938 |
| 模板内去重的完整卡片，前 → 后 | 812 → 852 | 1,113 → 1,121 |
| 两组中文题干集合完全相同的模板，前 → 后 | 49 → 0 | 0 → 0 |
| 两组中文题干有部分交集的模板，前 → 后 | 2 → 0 | 0 → 0 |

覆盖 2,432 条分支路径。1,973 张不同卡片各查中英文，累计 15,784 个选项。能解析的代数式按数学形式约简，其余保留原文并检查题意。最终未发现等价选项、剧透或残缺占位符。以下举例均可从对应学科的 `units` 或 `kc_templates` 定位。

| 学科与位置 | 修订与可复核理由 |
|---|---|
| 高中 `u01.t02.s2` | n 元集有 2ⁿ 个子集，去掉全集后有 2ⁿ−1 个真子集。非空真子集的个数在 n=0 时为 0，在 n>0 时为 2ⁿ−2。 |
| 高中 `u09.t05.s2` | 直线方向向量与平面法向量共线可证线面垂直。点积为零还要区分线在面内或平行。两平面法向量共线时还可能重合。 |
| 高中 `u11.t02.s2` | 若焦点三角形在动点处为直角，两焦半径 u、v 满足 u+v=2a，u²+v²=4c²。取 b>c 的旧数据时动点不存在。修正迁移参数后，a=5、b=3、c=4 给出面积 uv/2=9。 |
| 高中 `u11.t10.s1` | 点差法只给候选直线。回代确认有两个不同交点，另验其中点，双曲线区分同支与异支。 |
| 高中 `u13.t05.s3` | 对 `x³+ax²+k²x+1`，k>0，全实轴递增需要 `4a²−12k²≤0`。导数至多在一点为零，两个端点均可取，正确区间是 `[−k√3,k√3]`。 |
| 高中 `u13.t09.s3`、`u13.t11.s2` | 若函数在左端点取零且右邻域非负，存在的右导数必非负。`−x²` 在零点右导数为零却不满足右侧非负。另题区分函数与导函数的零点，`eˣ−2ln x` 的驻点满足 `x₀·exp(x₀)=2`。 |
| 高中 `m7.k2` | 正方体中 AD₁ 与 BC₁ 平行。DC₁ 可平移至 AB₁，AD₁ 与 DC₁ 所成角为 60°。另修正空间向量题中指数与坐标粘连。 |
| 初中 `u06.t07.s3`、`u13.t07.s1` | 内心由三条内角平分线确定，旁心用一内两外。两边及非夹角一般不能保证全等。斜边和直角边条件以直角三角形为前提。 |
| 初中 `u08.t01.s1` | √A 要求 A≥0。若分母就是 √A，还要除去零。`1/(√A+1)` 在 A=0 处有意义。 |
| 初中 `u09.t07.s2` | 梯形中位线平分高，通常不平分面积。上下底取 2、6，高取 4，中位线长 4，两块面积分别是 6 与 10。 |
| 初中 `u12.t07.s2` | 区分已知圆上点与未给切点。前者过该点连半径证垂直，后者作垂线证圆心距等于半径。修正由否定句中的“有”误入另一分支的问题。 |
| 初中 `u11.t04.s1`、`m4.k6`、`m5.k6` | 因式分解保留零因子对应的根。平移抛物线保留二次项系数，先替换自变量。相似多边形按面积比开方还原周长比，重设不可能同时实现的面积与周长。 |

### 3.2 L3 主库和 L4 离线变体

保留原主库分片与知识点 ID。高中 454 份主库由 400 份列表、31 份笛卡尔积、23 份情景笛卡尔积组成。初中 448 份分别为 227、165、56 份。高中 L4 **直接写回原分片**，仍为 892 条，包含 `context_transfer` 452 条和 `conceptual_trap_exam_twist` 440 条。每条 30 个情景并带一份独立迁移题。修复 `u06.t02.s2` 和 `u13.t06.s3` 两组变体沿用母题标识的冲突，L3+L4 唯一题号从 1,342 个恢复到 1,346 个。初中没有新增变体分片。

1. 将结论、选项、已选键和讲解分开。`final_answer` 与迁移题的 `expected_answer` 使用完整答案。选择题内部保留判定键，选中的 `steps[-1].options` 文本、`final_options` 的唯一正确文本与末级 `worked_step` 一致。开放作答直接核对答案值。Eedi 正项也与结论比对。
2. 对具体情景编写题干、首步理由、反例和错因。只在对应题项内变更内容，避免对所有正确项、干扰项和反例做无差别文字替换。检查 INV-5 病句、悬空占位符、非法数学标记与 `detect_option_spoiler_leak`。错误命题可用于干扰项或反例，不作为正确的教学断言放行。
3. 数值生成保留有理数和必要的整除约束。`derived` 只负责实例化，独立解算只读取题设参数。求解器不读取 `ok`、`w1–w3`、`reason` 或由 `derived` 算出的中间答案。无法用数值等式表达的概念判断保留 `rubric_and_audit`，不伪造符号证明。
4. 校验原始 gzip 与主库 JSON，经 `StepScaffoldProblemSpec` 验证，再通过实际离线读取、变体实例化、选项清理、洗牌和判分检查。同一题的学生端选项按运行时新旧键映射回查，避免只看未打乱的键。

### 3.3 独立复算与二次复查

下表以有效情景或单份迁移题为单位。UT 指 `unseen_transfer`。每行“独立求解”与“概念判定”之和等于实例数。主库与变体的计算型题全部有独立验算，所有数值或符号末步都要求存在求解器。

| 学科、层级 | 规格 | 实例 | 独立求解 | 概念判定 | 步骤及子提示选项组 |
|---|---:|---:|---:|---:|---:|
| 高中 L3 | 454 | 10,183 | 9,359 | 824 | 36,306 |
| 高中 L3 UT | 454 | 454 | 398 | 56 | 1,722 |
| 高中 L4 | 892 | 26,760 | 22,860 | 3,900 | 106,920 |
| 高中 L4 UT | 892 | 892 | 767 | 125 | 3,562 |
| 初中 L3 | 448 | 470,303 | 468,752 | 1,551 | 1,460,735 |
| 初中 L3 UT | 448 | 448 | 378 | 70 | 1,642 |
| **合计** | **3,588** | **509,040** | **502,514** | **6,526** | **1,610,887** |

按学科记录题干集合，高中 38,289、初中 470,751，与上表对应实例总数相同。另对概念判定中的 188 类、4,365 个实例做补充核验，高中 3,514 个，初中 851 个。针对问“几个”“哪一支”“是否成立”的题，使用多项式不同实根数、向量秩、距离、三角形可行性、列举样本点或统计量检查中文结论。补充检查属于上表子集，未重复计入独立求解列。自然语言部分仍需学科判断。

| 核验对象 | 交叉验证方法 |
|---|---|
| 初中 `u01.t07.s1`，40,824 组 | 将交换字母次序的项一起展开，逐次取 x、y 对应幂的系数。只保留题设所需的互异幂次组合。 |
| 初中 `u01.t07.s2`，20,480 组 | 将负数代入原带括号的多项式，再与展开后代入的生成结果核对。 |
| 初中 `u05.t02.s2`，262,144 组 | 出题侧用消元式，复算侧以两行原始系数构造矩阵并解方程组，使用精确有理数核对。 |
| 初中 `u09.t02.s3`，129,594 组 | 检查非共线与坐标约束。按已给顶点次序用向量 `D=A+(C−B)` 复算。未指定顺序的情形另按三种对角线分类。 |
| 初中 `u11.t12.s2` | 两种开口共 16 组。用原始五个系数重建抛物线减直线，解严格不等式。根不属于解集，开口向下取两根之间，向上取两侧。 |
| 初中 `u07.t11.s1`、`u08.t04.s1` | 去分母要验原分母。曾有两个错误方程的解同为 −1，现逐个求解检查四个解不同。选择同类根式时，先排除照抄原题，再验证 √75 与 √12 之比为 5/2。 |
| 初中 `u02.t04.s1` | ∠OAB 与 ∠BAO 指同一个角。加入独立射线 OC，并说明 OA 与 OC 垂直，用 ∠AOC 替换重复干扰项。常驻测试固定中间顶点后将两个端字母排序。 |
| 高中 `u03.t04.s1`、`u05.t03.s1`、`u02.t04.s1` | 换底用对数商推导。基底选项逐个验行列式。检验反比例型函数时比较反例两点的实际函数值，区分每一支递减和跨断点比较。 |
| 高中 `u05.t08.s1/s3` | 由余弦定理解第三边，对正根、三角形不等式与相同根逐一筛选。A=30°，a=b/2 时只有一种，a/b=2/3 时有两种。常驻测试分别覆盖 31 题。 |
| 高中 `u13.t10.s3`、`u14.t11.s1` | 对三次多项式取无平方因子部分再计不同实根。用中心化向量计算相关系数，覆盖完全正相关、完全负相关与有二次关系但相关系数为零的情形。 |

另按表达式、集合、坐标、区间与可解析的方程解集核对 330,833 组选项，去重后 48,199 组。四个大网格在这项附加检查中各取 20 个生产种子，小网格和迁移题全部检查。无法解析的自然语言保留原文。几何复核另比对 244 组不同的角、边等标记。原始主库与变体全量校验仍按上表执行。

### 3.4 L5 Boss

高中 120 题、初中 110 题，均覆盖 14 个单元。每题把三个步骤分开，逐步核对四个选项、正确键、错因映射与 `worked_step`。以 `step_reference_solvers` 核对过程，以 `reference_solver` 核对终值。保留展示用题干，生成时使用对应情景。原包内缺失的 `spec.problem_id` 分别补全为 120 / 110 个唯一 ID。

| 指标 | 高中 | 初中 |
|---|---:|---:|
| 主情景 + 迁移题 | 4,706 + 120 | 4,400 + 110 |
| 三步独立核对 | 14,478 | 13,530 |
| 涉及不同子知识点 | 371 | 361 |
| 每题融合 3 / 4 个知识点 | 67 / 53 | 50 / 60 |
| 原末步正确键 A/B/C/D | 120/0/0/0 | 110/0/0/0 |
| 现主情景正确键 A/B/C/D，按模板 | 30/30/30/30 | 28/27/28/27 |
| 现迁移题正确键 A/B/C/D | 30/30/30/30 | 28/28/27/27 |
| 单独全池验算用时 | 63.81 秒 | 34.05 秒 |

按实际情景数加权，末步 A/B/C/D 分别为高中 1,189/1,178/1,170/1,169，初中 1,120/1,080/1,120/1,080。另查三个步骤的每一步，按模板计数的键频次最大差为高中 0、初中 1。全部 230 道展示题干分别与各自首个情景一致。

`j_math.u01.boss01` 原有一个情景误称 1 既非正数也非负数。现以水位为例，从 −9 上升到 14 的变化量是 23，从 −9 再向下移动 14 的读数是 −23，区分读数、方向与距离。

例题 `h_math.u08.boss05` 用两个社团的交集区分至少一个与恰好一个。全班 48 人，两个社团有 20、28 人，交集 10 人，恰好参加一个社团的概率是 (20+28−20)/48=7/12。`j_math.u14.boss01` 根据两幅满高为 3 的视图求最少方块。宽度为 2、4 时至少要 4 根高为 3 的柱，分配到两列并覆盖四行即可达到 12 块。

## 4. 辅导、白板与交互内容

### 4.1 L6 费曼卡、L7 辅导树

| 项目 | 高中 | 初中 |
|---|---:|---:|
| 费曼卡 / 树，逐知识点配对 | 454 / 454 | 448 / 448 |
| 每卡 3 条错因提示，共计 | 1,362 | 1,344 |
| 不同错因代码 | 124 | 112 |
| 步骤分支，前 → 后 | 908 → 909 | 903 → 903 |
| 纠错分支数 | 1,362 | 1,344 |
| 缺卡、无索引或索引内容不一致 | 0 | 0 |

每张卡核对直观解释、知识产生的动机、边界或反例，`tip_zh` 使用学生可以执行的判断和代入方法。提示按错因复用，去重后高中 160 种、初中 216 种。高中的 `u05.t05.s1` 去掉了向量符号套数字的 `\vec{1}`，初中 `u11.t10.s1` 消除了残留的 `{c}`。重新按步骤 ID 与错因代码建立两个索引，比较完整对象，并逐个调用离线仓库读取接口检查返回值。包含额外步骤的题仍有对应的引导分支。

### 4.2 L9 白板

| 项目 | 高中 | 初中 |
|---|---:|---:|
| 专题数 | 143 | 141 |
| 原帧数 → 新帧数 | 568 → 597 | 564 → 589 |
| 帧号有问题的专题 | 1 → 0 | 6 → 0 |
| 原随堂检查数 → 新检查数 | 186 → 286 | 183 → 282 |
| 4 帧 / 5 帧专题 | 118 / 25 | 116 / 25 |

每个专题一张总览和每个子知识点一帧，用 `type(frame_index) is int` 与从 1 开始的位置逐个比较。高中 `u13.t04` 的 `入2` 已还原。初中 `u02.t02`、`u06.t01`、`u07.t09`、`u12.t01`、`u12.t05`、`u14.t05` 的列表型帧号、重复号和回退已修正。

按生产 `compile_whiteboard_deck` 编译 284 个专题的 **1,186 帧**，逐帧核对板书、口播、主公式与反例。口播不含 LaTeX 控制字，数值随堂题与判断题分开，检查答案和提示。每个专题有两个随堂检查。编译后包括 284 张公式卡，另有函数图 125 个、向量图 16 个、推理树 70 个、对比条形图 50 个、对照卡 23 个。编译后公式另做真实 KaTeX 扫描，5,054 次、2,625 种，0 错误。

- `h_math.u07.t04` 用长方体同一面上的对边说明不相交还可能是平行。`u08.t10` 用两次正面区分观测频率与下次独立抛掷的概率。`u14.t01` 用两条直达路线和 3×4 条转乘方案区分分类相加、分步相乘。
- `h_math.u13.t04` 过 (0,−1) 的两条抛物线切线是 y=2x−1 与 y=−2x−1，所给点并非切点。`j_math.u07.t07` 用 (x−1)/(x−1) 在 x=1 处无意义说明原式的限制不能丢。
- `j_math.u13.t03` 用 (−2,3) 区分系数 −6、矩形面积 6 与三角形面积 3。`u14.t07` 用 5×3×2 的长方体分别给出三幅视图的两维长度。

### 4.3 L11 交互模板、几何场景与可见结果

两科各 8 个 Kit 模板。逐一检查可调参数、图元、结论和极端输入。按需修复 `scenes_v1` 的高中 63 条、初中 50 条记录，保留 114 / 90 条原有场景。高中包含 24 个空间场景。主库另有高中 31、初中 54 个内嵌 SVG，经 XML 解析与生产清理后均可读。这些图与 L10 冻结分片分开管理。

| 检查 | 高中 | 初中 |
|---|---:|---:|
| 原扩展网格失败场景 / 采样点 | 4 / 5,666 | 3 / 8,613 |
| 当前默认网格点 | 427 | 405 |
| 当前扩展网格点 | 6,072 | 8,793 |
| 当前失败场景 | 0 | 0 |
| 最大残差 | 4.27×10⁻¹⁴ 以下 | 1.14×10⁻¹³ 以下 |
| 中英文 HTML 检查的最长输出长度 | 65,431 | 60,841 |

扩展网格包括默认位置、范围端点、步长和特殊角等边界值。小网格取笛卡尔积，大网格补单参数扫描及边界组合。这是可重复的离散核验，未覆盖连续取值的每个实数。对分母为零、无实根、竖直斜率等未定义情形，按模型核对显示状态，不将其强行写成零。

- **高中**　相位位移按 −φ/ω，指数与对数的底数排除 1。以焦点和准线关系处理圆锥曲线，分开 e=0 与 e=1 的情况。二面角保留半平面方向，区分法向量夹角及其补角。区分同心、重合与相切，公比为零时不当作通常定义的等比数列。
- **初中**　位似图按实际比例缩放，开区间在下界不小于上界时为空。修订 SSA、旋转、最短路径和切线演示。箱线图以排序后数据求中位数、四分位距，方差单独计算。对正方体 11 种不同展开图做邻接折叠，检查六个互异面法向与三组相对面。
- **场景回归**　高中覆盖含参二次不等式、幂函数点越界、二分区间次序以及中点弦竖直方向。初中覆盖幂运算、判别式和韦达关系，以及分式分母限制、增根、赵爽弦图的退化条件。SSA 按有效交点个数计解，排除顶点自身。空间截面有六条边不能直接判断为正六边形。
- **执行环境**　只读现有 Node 依赖。Kit 输出在 jsdom 内驱动 5,476 个状态。场景另用 jsdom 和 Canvas 运行 204 个场景、809 个状态，比较 1,290 个读数，差异 0。另在其中 13 个场景触发 41 次拖动、预设或挑战操作，核对 36 个动态读数，差异 0。未做真人课堂试用，未以此替代 L10 的视觉审核。

## 5. 常驻学科红线

规则与共享 `SUBJECT_REDLINE_RULES` 相同，均为“规则 ID、适用学科集合、已编译正则、纠正说明”四元组。仅在本线测试中使用，未向共享表注册。高中 30 条、初中 30 条，每条测试错误断言与修正表述，另测反问、否定、反例语境和相邻分句，避免把已纠正的误解重新判为教学结论。正则用于发现已知错型，不能证明任意自然语言命题为真。

| 序号 | 规则 ID | 判定依据 |
|---:|---|---|
| 1 | `h_math_empty_proper` | 空集是任意集合的子集。当且仅当集合非空时，空集是它的真子集。 |
| 2 | `h_math_proper_count` | 含 n 个元素的有限集有 2ⁿ−1 个真子集。 |
| 3 | `h_math_quantifier` | 否定全称命题要改变量词并否定结论。 |
| 4 | `h_math_parity_domain` | 判定奇偶性要先检查定义域是否关于原点对称。 |
| 5 | `h_math_log_argument` | 实对数的真数须严格大于零。 |
| 6 | `h_math_log_base` | 实对数的底数是正数且不等于 1。 |
| 7 | `h_math_sine_period` | 基本正弦及余弦函数的最小正周期为 2π。 |
| 8 | `h_math_tangent_pole` | 余弦为零时正切无定义。 |
| 9 | `h_math_zero_direction` | 规定零向量的方向是任意的。 |
| 10 | `h_math_parallel_transitivity` | 以零向量作中介时共线关系不具传递性。 |
| 11 | `h_math_acute_dot` | 数量积为正时还须排除同向的情形才能断定夹角为锐角。 |
| 12 | `h_math_imaginary_part` | 虚部是实数，即虚数单位的系数。 |
| 13 | `h_math_pure_imaginary` | 纯虚数的实部为零且虚部非零。 |
| 14 | `h_math_three_points` | 三个不共线的点唯一确定一个平面。 |
| 15 | `h_math_line_plane_angle` | 直线与平面所成角的范围是 0° 到 90°，含两端。 |
| 16 | `h_math_dihedral_acute` | 二面角的平面角可为钝角。 |
| 17 | `h_math_plane_normals` | 两平面的法向量互相垂直时两平面垂直。 |
| 18 | `h_math_vertical_slope` | 竖直直线的斜率不存在。 |
| 19 | `h_math_ellipse_e` | 非退化椭圆的离心率小于 1。 |
| 20 | `h_math_hyperbola_foci` | 双曲线满足 c²=a²+b²。 |
| 21 | `h_math_geometric_zero_ratio` | 中学定义下，等比数列的各项及公比均非零。 |
| 22 | `h_math_stationary_extremum` | 导数为零的点还要检查两侧的变化趋势。 |
| 23 | `h_math_stationary_strict` | 可导且递增只能推出导数非负，个别点可为零。 |
| 24 | `h_math_derivative_count` | 导函数零点个数不能直接决定原函数零点个数。 |
| 25 | `h_math_independence` | 概率为正的互斥事件不独立。 |
| 26 | `h_math_normal_variance` | N(μ,σ²) 的第二个参数是方差。 |
| 27 | `h_math_uncorrelated` | 相关系数为零只说明不存在线性相关，通常仍可有非线性关系。 |
| 28 | `h_math_log_decreasing` | 底数介于 0 和 1 之间时，对数函数在正半轴上递减。 |
| 29 | `h_math_subset_notation` | 空集是任意集合的子集，只有被收作成员时才是集合的元素。 |
| 30 | `h_math_binomial_independence` | 二项试验要求次数固定、各次独立且成功概率相同。 |
| 31 | `j_math_rational` | 无限不循环小数是无理数。 |
| 32 | `j_math_abs_sign` | 负数的绝对值为正。 |
| 33 | `j_math_reciprocal` | 零没有倒数。 |
| 34 | `j_math_like_terms` | 同类项所含字母相同，且相同字母的指数分别相同。 |
| 35 | `j_math_sqrt_principal` | 算术平方根唯一且非负。 |
| 36 | `j_math_sqrt_square` | 实数 x 满足 √(x²)=\|x\|。 |
| 37 | `j_math_cube_root` | 每个实数都恰有一个实立方根。 |
| 38 | `j_math_inequality_direction` | 不等式两边同乘或同除以一个负数时要反向。 |
| 39 | `j_math_zero_power` | 非零数的零次幂等于 1。 |
| 40 | `j_math_fraction_zero` | 分式值为零要求分子为零且分母不为零。 |
| 41 | `j_math_extraneous` | 去分母得到的候选解必须满足原方程的定义域。 |
| 42 | `j_math_quadratic_zero` | 二次项系数为零时必须按降次后的式子分类。 |
| 43 | `j_math_delta_zero` | 实系数一元二次方程判别式为零时有两个相等的实根。 |
| 44 | `j_math_inverse_zero` | 反比例函数 y=k/x 的图像不含原点。 |
| 45 | `j_math_inverse_monotonicity` | 反比例函数的单调性需在两个分支分别讨论。 |
| 46 | `j_math_ssa` | 一般三角形仅有两边和其中一边的对角分别相等，不能保证全等。 |
| 47 | `j_math_aaa` | 三组对应角分别相等只能保证相似。 |
| 48 | `j_math_hl` | 斜边、直角边判定用于直角三角形。 |
| 49 | `j_math_triangle_degenerate` | 非退化三角形任意两边之和大于第三边。 |
| 50 | `j_math_similar_area` | 相似图形的面积比是相似比的平方。 |
| 51 | `j_math_trapezoid_area` | 梯形中位线平分高，上下两部分的面积通常不同。 |
| 52 | `j_math_rhombus_diagonals` | 菱形的对角线互相垂直平分，长度可以不同。 |
| 53 | `j_math_tangent_secant` | 圆心到直线的距离等于半径时相切。 |
| 54 | `j_math_incenter` | 内心到三边距离相等，外心到三个顶点距离相等。 |
| 55 | `j_math_median` | 偶数个数据按大小排序后，取中间两数的平均数。 |
| 56 | `j_math_variance` | 同量纲、同尺度下，方差越大表示数据越分散。 |
| 57 | `j_math_probability` | 事件的概率在闭区间 [0,1] 内。 |
| 58 | `j_math_polynomial_square` | 两数和的平方展开后，交叉项是两数乘积的两倍。 |
| 59 | `j_math_parallel_angles` | 两直线平行时，同位角相等。 |
| 60 | `j_math_frequency` | 有限次试验的频率可以估计概率，仍会有随机波动。 |

## 6. 门禁与生产链路实测

### 6.1 全符号质量门禁

当前 `run_quality_gate` 首参是实例或工厂的可迭代对象，单传学科字符串将按字符迭代。测试以学科筛出全部原始规格，再以 `get_sub_kc_bank_spec(kc_id, seed)` 工厂和对应 `raw_bank_specs` 调用真实门禁。`seed_count=20`、`full_symbolic=True`、`require_independent_solver=True`、`respect_baseline_exemptions=False`。固定检查数量，防止空跑或只检少量样例。

| 阶段 | 高中检查数 | 高中秒 | 初中检查数 | 初中秒 | 高中错误 / 警告 | 初中错误 / 警告 |
|---|---:|---:|---:|---:|---:|---:|
| QG-1 | 9,080 | 1.53 | 8,960 | 0.89 | 0 / 0 | 0 / 0 |
| QG-2 | 9,080 | 0.03 | 8,960 | 0.03 | 0 / 0 | 0 / 0 |
| QG-3 | 25,220 | 76.32 | 24,520 | 37.91 | 0 / 0 | 0 / 0 |
| QG-3b | 9,534 | 138.75 | 9,408 | 135.12 | 0 / 0 | 0 / 0 |
| QG-4 | 9,080 | 0.81 | 8,960 | 0.74 | 0 / 0 | 0 / 0 |
| QG-5 | 9,180 | 0.61 | 9,060 | 0.6 | 0 / 0 | 0 / 0 |
| QG-6 | 1 | 5.59 | 1 | 5.49 | 0 / 0 | 0 / 0 |
| QG-7 | 9,081 | 2.43 | 8,961 | 2.21 | 0 / 0 | 0 / 0 |
| 单科实测总耗时 | — | 229.88 | — | 187.39 | 0 / 0 | 0 / 0 |

这些阶段使用不同计数单位，不能相加当作题量。QG-1 数量分别等于 454×20、448×20，QG-3b 分别核对 454×21、448×21。两份结果均为 `passed=True` 且模式为 `full_symbolic`。Boss、L4、白板和可视化的额外全量核验另计。

### 6.2 加载、洗牌和判分

按 0–49 种子实测。主库走注册表，L4 走 `get_variant_specs` 和 `_materialize_variant_row_spec`，Boss 按其原始参数池逐种子生成。比较题干、终值、迁移题不重复及记录的 50 种子独特题干数，均匹配。

| 类别 | 高中生成次数 | 高中不同题干数之和 | 初中生成次数 | 初中不同题干数之和 |
|---|---:|---:|---:|---:|
| L3 | 22,700 | 8,195 | 22,400 | 11,331 |
| L4 | 44,600 | 21,693 | — | — |
| L5 | 6,000 | 3,395 | 5,500 | 3,127 |

合计 101,200 次生成。另对每份主规格与其显式迁移题各走一次准备和判分，共 **4,048** 份实例。按真实选择键、选项文字、误区映射、开放答案及二级子提示累计调用 `_grade_step_answer` **74,905 次**，未发现判错、漏判或清洗后选项合并。迁移题经显式加载校验，不假定所有运行时 L2 请求都优先取静态迁移题。

### 6.3 真实 Node KaTeX

Node `22.23.5` 读取 `D:\Lucern-Release-Repo\dt-src\web\node_modules\katex\dist\katex.mjs`，版本 `0.16.27`。先以 `{throwOnError: true, strict: "error"}` 渲染每个不同片段，统计按出现次数加权。仅对报错片段以 `strict: "ignore"` 复查以区分硬错误与严格模式错误，两类都阻断通过。

| 扫描范围 | 片段次数 | 去重片段 | hardCount | strictCount |
|---|---:|---:|---:|---:|
| 基线 L1、L5 含 UT、L6、L7、L9 | 906,460 | 6,929 | 7 | 1,788 |
| 终态相同层级 | 405,575 | 23,788 | 0 | 0 |
| 指定 L1、L3 每题 4 种子、UT、L5、L6、L7、L9 | 516,285 | 31,337 | 0 | 0 |
| 指定范围再加 L4 全池与 L4 UT | **1,299,318** | **66,267** | **0** | **0** |
| 另查 L2 全部分支去重卡片 | 45,070 | 10,274 | 0 | 0 |
| 另查编译后白板 | 5,054 | 2,625 | 0 | 0 |
| 另查 L3 所有有效参数组合和 UT | 16,600,492 | 分 18 批去重 | 0 | 0 |

L3 的 4 个生产种子为 0、1、2、3。含 L4 的主扫描明细为 L1 886、L3 86,300、L3 UT 24,410、L4 757,980、L4 UT 25,053、L5 381,843、L5 UT 8,045、L6 4,727、L7 4,588、L9 5,486。未闭合分隔符、生产加载失败和未收集的反斜线宏均为 0。最后一行将 L3 按原模板字段重新实例化，高中 10,183 个、初中 470,303 个有效实例，分别加上 454、448 个迁移题。该行与主扫描有重叠，不能重复相加。

## 7. 测试记录与可复验命令

### 7.1 指定九文件套件

**340 项全部通过，0 失败、0 跳过，用时 1,003.98 秒**。本轮使用工作树解释器 `.venv\Scripts\python.exe`，Python 3.12.13、pytest 9.2.0。实测 `deeptutor.__file__` 为 `D:\Lucern-Worktrees\atlas-math\dt-src\deeptutor\__init__.py`。没有改共享测试、加载豁免或给这组测试设置 Node 解析钩子。

| 测试文件，均在 `tests/learning` | 通过数 |
|---|---:|
| `test_atlas_math_calibration_invariants.py` | 95 |
| `test_hs_math_phys_verifiers.py` | 17 |
| `test_hs_math_phys_flagship_32_full_symbolic.py` | 8 |
| `test_hs_math_phys_kit_v2_templates.py` | 32 |
| `test_junior_iron_triangle_verifiers.py` | 12 |
| `test_junior_flagship_48_full_symbolic.py` | 5 |
| `test_junior_kit_v2_templates.py` | 102 |
| `test_stem_atlas_invariants.py` | 49 |
| `test_stem_atlas_integrity.py` | 20 |
| **合计** | **340** |

新增常驻测试常规模式覆盖所有小池与全部迁移题，四个大笛卡尔网格各取 20 个生产种子。主库和变体的常规测试检查每个规格的首个有效实例的求解器，Boss 逐情景、逐步复算。**另跑 `ATLAS_MATH_EXHAUSTIVE=1`**，在同组主库及变体测试中取消大池采样并逐实例调用全部已有独立求解器。两项对应回归均通过。高中 377.51 秒、初中 1,113.50 秒，含启动收集共 1,498.84 秒。该复验完成 509,040 个实例的检查，未发现重复题干、求解失败或答案与末步不一致。

Ruff 0.8.4 对两份 `kc_templates`、两份 `kit_v2/subjects` 及新增测试共 5 个 Python 文件执行 `check --no-cache` 与 `format --check --no-cache`，均通过。新增测试以外没有改动共享测试文件。

### 7.2 附加诊断及限制

- 初次完整性回归发现本地临时制作脚本使用了 `eval`。已改为限定的表达式树计算，并在正式九文件复验前清除全部临时 Python 脚本。`test_zero_eval_in_atlas_and_verifiers` 原样执行通过。
- 额外运行 G3、G4、G5、G7 的几何、空间、编排和运行时测试（`-k "not wave1"`），23 通过、3 未选中，用时 19.35 秒。该工作树缺少 TypeScript 依赖，仅在此次额外测试的 Node 进程使用临时 `NODE_OPTIONS` 解析钩子，把缺失的编译器路径指向主仓已有的只读 `web/node_modules/typescript`。没有替换测试源码、在工作树创建依赖链接或安装依赖。
- 另一次跨学科 Kit 和历史修复项筛查共 90 通过、1 失败、109 未选中，用时 16.26 秒。唯一失败为 `test_v1_1_polish_waveB_e2_fixes.py::test_e2_05_sub_scaffold_katex_thin_space_and_chem_typos_multi_seed[j_chem.u09.t04.s2]`。种子 3 命中冻结题库 `banks/j_chem/u09.json` 第 3833 行的 `NaCO3`。该文件的起点、HEAD 和工作树 blob 同为 `ba66ec37f603…`，本线未修改。此项属于额外跨科检查，九文件结果不包含它。
- 本报告记录本地数据、渲染和运行时证据。不据此推断全仓测试、桌面安装包、线上学习效果、人工 VLM 或同步资产发布已通过。

### 7.3 PowerShell 复验入口

下列命令从本工作树 `dt-src` 运行。`-B` 与 `no:cacheprovider` 用于避免在源码树生成字节码和 pytest 缓存。全量开关只增加主库和变体验算范围，不影响独立的 20 种子全符号门禁。

```powershell
Set-Location -LiteralPath 'D:\Lucern-Worktrees\atlas-math\dt-src'
$p = 'D:\Lucern-Worktrees\atlas-math\dt-src\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PYTEST_ADDOPTS = '-p no:cacheprovider'
& $p -B -c "import deeptutor, sys; print(sys.executable, deeptutor.__file__)"
$a = 'deeptutor/learning/atlas'
$out = Join-Path $a ('subjects/h_math/_audit_' + [guid]::NewGuid().ToString('N'))
& $p -B scripts/audit_mastery_all10.py --output-dir $out
foreach ($s in 'h_math', 'j_math') {
    $obj = Get-Content -LiteralPath "$out/tickets_$s.json" -Raw -Encoding utf8 | ConvertFrom-Json
    $obj | Select-Object subject_id, total_tickets, by_layer, by_issue_code
}
$suite = @(
    'tests/learning/test_atlas_math_calibration_invariants.py'
    'tests/learning/test_hs_math_phys_verifiers.py'
    'tests/learning/test_hs_math_phys_flagship_32_full_symbolic.py'
    'tests/learning/test_hs_math_phys_kit_v2_templates.py'
    'tests/learning/test_junior_iron_triangle_verifiers.py'
    'tests/learning/test_junior_flagship_48_full_symbolic.py'
    'tests/learning/test_junior_kit_v2_templates.py'
    'tests/learning/test_stem_atlas_invariants.py'
    'tests/learning/test_stem_atlas_integrity.py'
)
& $p -B -m pytest -v @suite
& $p -B -m pytest -v $suite[0] -k math_quality_gate_full_symbolic_without_exemptions
$oldMode = $env:ATLAS_MATH_EXHAUSTIVE
try {
    $env:ATLAS_MATH_EXHAUSTIVE = '1'
    & $p -B -m pytest -v --durations=2 $suite[0] -k l3_l4_all_templates_transfers_and_choice_groups
} finally {
    $env:ATLAS_MATH_EXHAUSTIVE = $oldMode
}
$files = @(
    "$a/kc_templates/h_math.py", "$a/kc_templates/j_math.py",
    "$a/kit_v2/subjects/h_math.py", "$a/kit_v2/subjects/j_math.py", $suite[0]
)
ruff check --no-cache @files
ruff format --check --no-cache @files
git diff --check bc8ecf4..HEAD
git log -3 --oneline
```

复验审计会在 `$out` 留下一份新结果，核对后仅清理本次新建的目录。本次制作和审计使用的临时文件没有纳入提交。

### 7.4 可直接复跑的 KaTeX 主扫描

以下片段与上面的 PowerShell 在相同目录运行。只把用户可见的数学片段送给 Node，求解代码和 SVG 字段不当作数学公式。该复验脚本单独运行得到与第 6.3 节主扫描一致的总数、去重数与错误数。去掉追加 L4 分片的两行后重跑，即复现指定的 516,285 次扫描。

```powershell
@'
from collections import Counter
from pathlib import Path
import gzip, json, re, subprocess
from deeptutor.learning.atlas.loader import AtlasRegistry as R, get_atlas_registry
from scripts.audit_mastery_all10 import _enumerate_full_variant_envs

root = Path("deeptutor/learning/atlas")
reg, freq, layers = get_atlas_registry(), Counter(), Counter()
math = re.compile(r"(?<!\\)(\${1,2})(.+?)(?<!\\)\1|\\\((.+?)\\\)|\\\[(.+?)\\\]", re.S)
macro = re.compile(r"\\(?:[a-zA-Z]+|[{}])")

def scan(label, obj, field=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k not in {"diagram_svg", "reference_solver", "step_reference_solvers", "sympy_expr"}:
                scan(label, v, k)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            scan(label, v, field)
    elif isinstance(obj, str):
        assert obj.count("$") % 2 == 0 or r"\$" in obj, (label, obj)
        bare = math.sub("", obj)
        if field.endswith(("_latex", "latex", "_tex")) and "$" not in obj:
            parts = [obj]
        elif macro.search(bare):
            assert "$" not in obj and not re.search("[一-鿿]", obj), (label, obj)
            parts = [obj]
        else:
            parts = [next(g for g in m.groups()[1:] if g) for m in math.finditer(obj)]
        for part in parts:
            if part.strip() and part != "null":
                freq[part.strip()] += 1
                layers[label] += 1

fields = ("steps", "concept_rubric", "final_options", "eedi_choices",
          "stem_zh_template", "final_answer_template")
for s in ("h_math", "j_math"):
    subject = root / "subjects" / s
    for path in [subject / "curriculum_plan.json", *sorted((subject / "units").glob("u*.json"))]:
        scan("L1", json.loads(path.read_text(encoding="utf8")))
    for path in sorted((root / "banks" / s).glob("u*.json")):
        for spec in json.loads(path.read_text(encoding="utf8"))["specs"]:
            kc = spec["sub_kc_id"]
            for seed in range(4):
                live = reg.get_sub_kc_bank_spec(kc, seed=seed)
                doc = live.model_dump(exclude={"instantiated_params"})
                p, e = R._instantiate_variant_pool(kc, spec["variant_pool"], seed=seed)
                doc["eedi_choices"] = R._format_bank_nested(spec["eedi_choices"], p, e)
                scan("L3", doc)
            scan("L3UT", spec["unseen_transfer"])
    files = [("L5","boss",s), ("L6","feynman",s), ("L7","trees",s), ("L9","whiteboard_frames",s)]
    if s == "h_math":
        files.append(("L4","variants","h_math_part01"))
    for label, folder, name in files:
        with gzip.open(root / "offline_packs" / folder / (name + ".jsonl.gz"), "rt", encoding="utf8") as pack:
            for line in pack:
                raw = json.loads(line)
                if label not in ("L4", "L5"):
                    scan(label, raw)
                    continue
                spec = raw["spec"]
                data = {k: spec.get(k) for k in fields}
                rows, _, n, errors = _enumerate_full_variant_envs(spec["variant_pool"])
                assert not errors and n == spec["variants_count"] > 0
                for p, e, ok, msg in rows:
                    assert ok, msg
                    scan(label, R._format_bank_nested(data, p, e))
                scan(label + "UT", spec["unseen_transfer"])

js = """
import katex from 'file:///D:/Lucern-Release-Repo/dt-src/web/node_modules/katex/dist/katex.mjs'
let input='', hardCount=0, strictCount=0, total=0
process.stdin.setEncoding('utf8')
for await (const chunk of process.stdin) input+=chunk
const pairs=Object.entries(JSON.parse(input))
for (const [tex,n] of pairs) {
  total+=n
  try { katex.renderToString(tex,{throwOnError:true,strict:'error'}) }
  catch(e) {
    console.error(tex,e.message)
    try { katex.renderToString(tex,{throwOnError:true,strict:'ignore'}); strictCount+=n }
    catch { hardCount+=n }
  }
}
console.log(JSON.stringify({version:katex.version,total,unique:pairs.length,hardCount,strictCount}))
if(hardCount||strictCount) process.exitCode=1
"""
print(layers, flush=True)
subprocess.run(["node","--input-type=module","-e",js],input=json.dumps(freq).encode(),check=True)
'@ | & $p -B -
```

## 8. 交付核对

变更的 11 个离线压缩包共 3,414 行。下表采用已提交 gzip 字节的 SHA-256 前 16 个十六进制字符，路径相对 `deeptutor/learning/atlas/offline_packs`。逐一比较 Git 内容和工作树字节，验证 gzip 可解压、时间戳为零、UTF-8 JSONL 每行可解析。

| 分片 | 行数 | 压缩字节数 | SHA-256 前缀 |
|---|---:|---:|---|
| `boss/h_math.jsonl.gz` | 120 | 543,688 | `ccab949cddf41412` |
| `feynman/h_math.jsonl.gz` | 454 | 117,755 | `4d178bd0cc2ab4c1` |
| `trees/h_math.jsonl.gz` | 454 | 118,954 | `a37415ebf3d947c8` |
| `whiteboard_frames/h_math.jsonl.gz` | 143 | 220,514 | `d39fda24acf3ec88` |
| `scenes_v1/h_math.jsonl.gz` | 114 | 28,726 | `ee7cf9cdc37f1889` |
| `variants/h_math_part01.jsonl.gz` | 892 | 1,376,305 | `84cb8a83bf5a70bb` |
| `boss/j_math.jsonl.gz` | 110 | 498,760 | `bab274d3fa56455d` |
| `feynman/j_math.jsonl.gz` | 448 | 114,149 | `423d795ffcb3d759` |
| `trees/j_math.jsonl.gz` | 448 | 120,644 | `e335a9ef1e6b9864` |
| `whiteboard_frames/j_math.jsonl.gz` | 141 | 173,990 | `05c5870569cc5f69` |
| `scenes_v1/j_math.jsonl.gz` | 90 | 25,057 | `a1e58e62c9cedffc` |

数学数据两笔本地提交共 73 个路径，加上专属测试和本报告共 **75** 个路径。文件清单按每科 14 个单元和授权分片逐项核对。提交前按目标文件逐项核验暂存区。提交后以 `git diff --check bc8ecf4..HEAD` 和 `git status -uall -s` 均无输出为完成条件。同步清单与 59 条待人工视觉审核记录继续保持冻结。

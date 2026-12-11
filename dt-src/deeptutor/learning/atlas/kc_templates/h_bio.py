"""Per-KC parameterized STEM templates for ``h_bio``."""

from __future__ import annotations

from fractions import Fraction
import random

from deeptutor.services.practice.stem_verifiers.biology import (
    solve_division_counts,
    solve_epistasis_testcross,
    solve_hardy_weinberg_carrier,
    solve_mark_recapture,
    solve_microbe_count,
    solve_pcr_and_primer,
    solve_pedigree_cond_prob,
    solve_peptide_stoich,
    solve_punnett_fractions,
    solve_selfing_vs_random,
    solve_trophic_energy,
    transcribe_dna_to_mrna,
)

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _hb_m1_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='当冬季气温骤降、植物进入越冬休眠状态以增强抗寒抗逆能力时，细胞内自由水与结合水的比值变化趋势是：', stem_en='As plants enter winter dormancy to boost cold tolerance, how does the ratio of free water to bound water change?', correct_zh='自由水比例下降，自由水/结合水比值变小，代谢减弱、抗逆性增强', correct_en='Free water drops, lowering the free/bound water ratio and increasing stress tolerance', distractors_zh=['自由水比例上升，自由水/结合水比值变大，抗逆性增强', '结合水大量转化为自由水以维持高速呼吸代谢', '细胞内自由水与结合水的总量和比例完全保持恒定'], distractors_en=['Free water rises, raising the free/bound ratio', 'Bound water converts into free water to speed metabolism', 'The free/bound water ratio stays completely fixed'], explanation_zh='自由水占比高时细胞代谢旺盛但抗逆性弱；结合水比例升高、自由水/结合水比值降低可防止细胞结冰受损。', explanation_en='Lower free-to-bound water ratio slows metabolism and prevents intracellular ice damage.', misc_codes=('hb_water_salt_func_mix', 'hb_osmosis_conc_dir_err', 'hb_peptide_bond_water_err'))


def _hb_m1_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_aa = rng.choice([120, 150, 200])
    chains = rng.choice([2, 3])
    bonds = n_aa - chains
    return kc_spec(stem_zh=f'某蛋白质分子由 ${n_aa}$ 个氨基酸脱水缩合形成，共含有 ${chains}$ 条多肽链，则该蛋白质分子中的肽键数目及至少含有的游离氨基数分别是：', stem_en=f'A protein consists of ${n_aa}$ amino acids arranged in ${chains}$ polypeptide chains. Number of peptide bonds and minimum free amino groups:', correct_zh=f'${bonds}$ 个肽键，至少 ${chains}$ 个氨基', correct_en=f'${bonds}$ peptide bonds, at least ${chains}$ amino groups', distractors_zh=[f'${n_aa - 1}$ 个肽键，至少 ${chains}$ 个氨基', f'${bonds}$ 个肽键，至少 $1$ 个氨基', f'${n_aa + chains}$ 个肽键，至少 ${chains}$ 个氨基'], distractors_en=[f'${n_aa - 1}$ peptide bonds, at least ${chains}$ amino groups', f'${bonds}$ peptide bonds, at least $1$ amino group', f'${n_aa + chains}$ peptide bonds, at least ${chains}$ amino groups'], explanation_zh=f'肽键数 $= \\text{{氨基酸数}} - \\text{{肽链数}} = {n_aa} - {chains} = {bonds}$；每条肽链末端至少含 $1$ 个游离氨基，共至少 ${chains}$ 个。', explanation_en=f'Peptide bonds $= {n_aa} - {chains} = {bonds}$, and each chain has at least $1$ free $-\\\\text{{NH}}_2$ terminus.', misc_codes=('hb_peptide_bond_water_err', 'hb_water_salt_func_mix', 'hb_organelle_membrane_err'))


def _hb_m1_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在真核细胞中，比较 DNA 与 RNA 的化学组成，DNA 特有的五碳糖与含氮碱基分别是：', stem_en='Comparing DNA and RNA chemistry, which pentose sugar and nitrogenous base are unique to DNA?', correct_zh='脱氧核糖与胸腺嘧啶（T）', correct_en='Deoxyribose and thymine (T)', distractors_zh=['核糖与尿嘧啶（U）', '脱氧核糖与尿嘧啶（U）', '核糖与胸腺嘧啶（T）'], distractors_en=['Ribose and uracil (U)', 'Deoxyribose and uracil (U)', 'Ribose and thymine (T)'], explanation_zh='DNA 含脱氧核糖和碱基 A/T/G/C；RNA 含核糖和碱基 A/U/G/C。', explanation_en='DNA uses deoxyribose and thymine (T), whereas RNA uses ribose and uracil (U).', misc_codes=('hb_dna_base_pair_swap', 'hb_organelle_membrane_err', 'hb_water_salt_func_mix'))


def _hb_m1_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='细胞膜流动镶嵌模型认为，构成细胞膜基本支架的结构以及体现细胞膜功能复杂程度的关键成分分别是：', stem_en='In the fluid mosaic model of membranes, what forms the basic scaffold and what determines functional complexity?', correct_zh='磷脂双分子层构成基本支架；膜蛋白的种类和数量决定功能复杂程度', correct_en='Phospholipid bilayer scaffold; diversity and abundance of membrane proteins', distractors_zh=['蛋白质双分子层构成支架；糖类含量决定功能复杂程度', '磷脂单分子层构成支架；胆固醇数量决定功能复杂程度', '纤维素与果胶构成基本支架；核酸种类决定功能复杂程度'], distractors_en=['Protein bilayer scaffold; carbohydrate content', 'Phospholipid monolayer; cholesterol abundance', 'Cellulose network; nucleic acid content'], explanation_zh='磷脂双分子层具有流动性构成膜支架，嵌插或贯穿其中的蛋白质承担运输、识别、催化等功能。', explanation_en='The fluid phospholipid bilayer provides structure while embedded proteins carry out transport and signaling.', misc_codes=('hb_organelle_membrane_err', 'hb_transport_energy_carrier', 'hb_water_salt_func_mix'))


def _hb_m1_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在分泌蛋白（如胰岛素）的合成、加工与胞吐分泌全过程中，依次直接参与的具膜与无膜细胞器顺序是：', stem_en='In the synthesis and secretion of insulin, which organelle sequence is followed?', correct_zh='核糖体 → 内质网 → 高尔基体 → 细胞膜', correct_en='Ribosome → ER → Golgi apparatus → Plasma membrane', distractors_zh=['高尔基体 → 内质网 → 核糖体 → 细胞膜', '核糖体 → 高尔基体 → 中心体 → 细胞膜', '溶酶体 → 内质网 → 高尔基体 → 细胞膜'], distractors_en=['Golgi → ER → Ribosome → Plasma membrane', 'Ribosome → Golgi → Centrosome → Plasma membrane', 'Lysosome → ER → Golgi → Plasma membrane'], explanation_zh='核糖体（无膜）合成肽链 → 粗面内质网初步加工 → 高尔基体进一步修饰分类包装 → 囊泡融合细胞膜胞吐。', explanation_en='Polypeptides are synthesized on ribosomes, folded in ER, sorted in Golgi, and secreted via vesicles.', misc_codes=('hb_organelle_membrane_err', 'hb_aerobic_resp_stage_loc', 'hb_water_salt_func_mix'))


def _hb_m2_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='将成熟紫色洋葱鳞片叶外表皮细胞置于 $0.3\\text{ g/mL}$ 蔗糖溶液中发生质壁分离的过程中，液泡变化及渗透压关系是：', stem_en='When mature plant epidermal cells are placed in $0.3\\text{ g/mL}$ sucrose and undergo plasmolysis, what happens?', correct_zh='细胞失水、液泡体积变小且紫色加深、细胞液渗透压增大', correct_en='Cells lose water, vacuole shrinks and darkens, cell sap osmolarity rises', distractors_zh=['细胞吸水膨胀、液泡体积变大且紫色变浅', '蔗糖分子快速自由扩散进入液泡使质壁自动复原', '细胞壁与原生质层以相同比例收缩导致无法分离'], distractors_en=['Cells absorb water and the vacuole expands', 'Sucrose freely diffuses into the vacuole for rapid recovery', 'The cell wall shrinks faster than the protoplast'], explanation_zh='外界蔗糖浓度高于细胞液浓度时细胞失水，液泡缩小颜色变深、吸水能力增强；蔗糖不能透过原生质层。', explanation_en='Water exits down its potential gradient, shrinking the vacuole and concentrating its pigment.', misc_codes=('hb_osmosis_conc_dir_err', 'hb_transport_energy_carrier', 'hb_enzyme_temp_ph_denat'))


def _hb_m2_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='将哺乳动物成熟红细胞置于不同浓度 $\\text{K}^+$ 溶液中，测得细胞内 $\\text{K}^+$ 浓度远高于细胞外，且呼吸抑制剂会显著降低 $\\text{K}^+$ 吸收速率。该运输方式为：', stem_en='Red blood cells accumulate $\\text{K}^+$ against its concentration gradient, and a metabolic inhibitor blocks uptake. Transport mode:', correct_zh='主动运输', correct_en='Active transport', distractors_zh=['自由扩散', '协助扩散', '胞吞作用'], distractors_en=['Simple diffusion', 'Facilitated diffusion', 'Endocytosis'], explanation_zh='逆浓度梯度且受呼吸抑制剂（阻断 ATP 供应）抑制，是主动运输的典型双判据。', explanation_en='Uphill transport inhibited by blocking ATP synthesis defines active transport.', misc_codes=('hb_transport_energy_carrier', 'hb_osmosis_conc_dir_err', 'hb_enzyme_temp_ph_denat'))


def _hb_m2_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于生物催化剂「酶」的作用机制及温度影响，下列说法正确的是：', stem_en='Which statement about enzyme catalysis and temperature effects is correct?', correct_zh='酶通过显著降低化学反应的活化能加速反应，高温会破坏空间结构使酶永久失活', correct_en='Enzymes lower activation energy; excessive heat denatures their 3D structure irreversibly', distractors_zh=['酶能为反应物提供额外能量，并提高化学反应的最终平衡转化率', '低温与高温都会破坏肽键使酶永久失活', '所有酶的化学本质都是蛋白质，不含任何 RNA 分子'], distractors_en=['Enzymes supply energy and shift reaction equilibrium', 'Both freezing and boiling permanently denature enzymes', 'All enzymes are strictly proteins without exception'], explanation_zh='酶只降低活化能加快到达平衡的速度，不改变平衡点；低温仅抑制活性、升温可恢复，高温才变性失活；少数酶为 RNA。', explanation_en='Enzymes lower activation energy without shifting equilibrium; cold inhibits reversibly while heat denatures.', misc_codes=('hb_enzyme_temp_ph_denat', 'hb_peptide_bond_water_err', 'hb_osmosis_conc_dir_err'))


def _hb_m2_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='将最适 pH 为 $2.0$ 的胃蛋白酶溶液置于 pH 为 $8.0$ 的缓冲液中充分混合后，再将 pH 调回 $2.0$ 并加入蛋白质底物，预测反应结果：', stem_en='Pepsin (optimal pH $2.0$) is incubated at pH $8.0$, then returned to pH $2.0$ with protein substrate. Expected outcome:', correct_zh='蛋白质几乎不水解', correct_en='Almost no hydrolysis', distractors_zh=['酶活性迅速完全恢复，蛋白质被快速水解', '酶活性恢复至原来的一半，缓慢水解蛋白质', '酶的最适 pH 永久性适应并偏移至 $8.0$'], distractors_en=['Enzyme activity fully recovers and digests protein rapidly', 'Half activity recovers', 'Optimal pH permanently shifts to $8.0$'], explanation_zh='过酸、过碱与高温一样会破坏酶的三维空间结构导致「永久性变性失活」，调回最适 pH 也无法恢复。', explanation_en="Extreme pH irreversibly unfolds pepsin's active conformation, so returning to pH $2.0$ cannot restore catalysis.", misc_codes=('hb_enzyme_temp_ph_denat', 'hb_light_comp_sat_shift', 'hb_osmosis_conc_dir_err'))


def _hb_m2_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于细胞内直接能源物质 ATP（$\\text{A-P}\\sim\\text{P}\\sim\\text{P}$）的结构与能量代谢，正确的是：', stem_en='Which statement about cellular ATP ($\\text{A-P}\\sim\\text{P}\\sim\\text{P}$) is biologically accurate?', correct_zh='腺苷 A 由腺嘌呤与核糖组成，远离 A 的高能磷酸键最易断裂供能', correct_en='Adenosine (A) is adenine + ribose; the terminal phosphoanhydride bond hydrolyzes readily', distractors_zh=['一分子 ATP 彻底水解脱去所有磷酸后可作为 DNA 合成原料', '剧烈运动时细胞内大量储存 ATP 以维持长时间供能', 'ATP 与 ADP 相互转化过程中所需的酶完全相同'], distractors_en=['Hydrolyzing ATP yields deoxyribonucleotide monomers for DNA', 'Cells store large reserves of ATP for hours of exercise', 'The exact same enzyme catalyzes both ATP synthesis and hydrolysis'], explanation_zh='ATP 含核糖而非脱氧核糖（脱掉 2 个磷酸为腺嘌呤核糖核苷酸即 RNA 原料）；细胞内 ATP 含量极少但转化极快。', explanation_en='ATP contains ribose (not deoxyribose) and turns over rapidly rather than being stored in bulk.', misc_codes=('hb_aerobic_resp_stage_loc', 'hb_transport_energy_carrier', 'hb_osmosis_conc_dir_err'))


def _hb_m3_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='真核细胞有氧呼吸的三个阶段中，产生 $\\text{CO}_2$ 的场所以及消耗 $\\text{O}_2$ 并产生大量 ATP 的场所分别是：', stem_en='In eukaryotic aerobic respiration, where is $\\text{CO}_2$ produced and where is $\\text{O}_2$ consumed to make most ATP?', correct_zh='线粒体基质产生 $\\text{CO}_2$；线粒体内膜消耗 $\\text{O}_2$ 产生大量 ATP', correct_en='$\\text{CO}_2$ in mitochondrial matrix; $\\text{O}_2$ consumed on inner mitochondrial membrane', distractors_zh=['细胞质基质产生 $\\text{CO}_2$；线粒体基质消耗 $\\text{O}_2$', '线粒体内膜产生 $\\text{CO}_2$；线粒体基质消耗 $\\text{O}_2$', '细胞质基质产生大量 ATP 与 $\\text{CO}_2$'], distractors_en=['$\\text{CO}_2$ in cytosol; $\\text{O}_2$ in mitochondrial matrix', '$\\text{CO}_2$ on inner membrane; $\\text{O}_2$ in matrix', 'Most ATP and $\\text{CO}_2$ both come from cytosol'], explanation_zh='第一阶段在细胞质基质生成丙酮酸；第二阶段在线粒体基质释放 $\\text{CO}_2$；第三阶段在线粒体内膜 $[\\text{H}]$ 与 $\\text{O}_2$ 结合生成水并产大量 ATP。', explanation_en='Citric acid cycle in the matrix releases $\\text{CO}_2$; oxidative phosphorylation on the inner membrane uses $\\text{O}_2$.', misc_codes=('hb_aerobic_resp_stage_loc', 'hb_resp_co2_o2_ratio', 'hb_net_vs_gross_photo'))


def _hb_m3_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='酵母菌在有氧与酒精无氧呼吸并存的条件下，若两种呼吸消耗了等摩尔的葡萄糖，则释放的 $\\text{CO}_2$ 与吸收的 $\\text{O}_2$ 物质的量之比为：', stem_en='Yeast performs aerobic respiration and alcoholic fermentation consuming equal moles of glucose. Ratio of $\\text{CO}_2$ released to $\\text{O}_2$ consumed:', correct_zh='$4 : 3$', correct_en='$4 : 3$', distractors_zh=['$1 : 1$', '$3 : 4$', '$2 : 1$'], distractors_en=['$1 : 1$', '$3 : 4$', '$2 : 1$'], explanation_zh='等摩尔（各 $1\\text{ mol}$）葡萄糖：有氧呼吸耗 $6\\text{ mol O}_2$ 产 $6\\text{ mol CO}_2$，无氧呼吸产 $2\\text{ mol CO}_2$，总计 $8:6 = 4:3$。', explanation_en='$1\\text{ mol}$ aerobic uses $6\\text{ O}_2$ and makes $6\\text{ CO}_2$; $1\\text{ mol}$ anaerobic makes $2\\text{ CO}_2$; ratio $(6+2):6 = 4:3$.', misc_codes=('hb_resp_co2_o2_ratio', 'hb_aerobic_resp_stage_loc', 'hb_net_vs_gross_photo'))


def _hb_m3_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='植物光合作用正常进行时，若突然停止光照（$\\text{CO}_2$ 供应充足），短时间内叶绿体基质中 $\\text{C}_3$ 与 $\\text{C}_5$ 化合物含量的瞬时变化是：', stem_en='If illumination suddenly stops while $\\text{CO}_2$ remains plentiful, how do chloroplast $\\text{C}_3$ and $\\text{C}_5$ levels shift initially?', correct_zh='$\\text{C}_3$ 含量上升，$\\text{C}_5$ 含量下降', correct_en='$\\text{C}_3$ increases, $\\text{C}_5$ decreases', distractors_zh=['$\\text{C}_3$ 含量下降，$\\text{C}_5$ 含量上升', '$\\text{C}_3$ 与 $\\text{C}_5$ 含量同时上升', '$\\text{C}_3$ 与 $\\text{C}_5$ 含量同时下降'], distractors_en=['$\\text{C}_3$ decreases, $\\text{C}_5$ increases', 'Both $\\text{C}_3$ and $\\text{C}_5$ increase', 'Both $\\text{C}_3$ and $\\text{C}_5$ decrease'], explanation_zh='突然停光导致光反应提供的 $[\\text{H}]$ 和 ATP 减少，$\\text{C}_3$ 还原受阻但 $\\text{CO}_2$ 固定仍继续，故 $\\text{C}_3$ 积累增多、$\\text{C}_5$ 消耗减少。', explanation_en='Darkness halts ATP/NADPH supply for $\\text{C}_3$ reduction while $\\text{CO}_2$ fixation continues, raising $\\text{C}_3$ and depleting $\\text{C}_5$.', misc_codes=('hb_photo_c3_c5_shift_err', 'hb_net_vs_gross_photo', 'hb_resp_co2_o2_ratio'))


def _hb_m3_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    r_val = rng.choice([2, 3, 4])
    net_val = rng.choice([7, 9, 11])
    gross = net_val + r_val
    return kc_spec(stem_zh=f'某绿色植物在适宜光照下测得净光合速率（$\\text{{CO}}_2$ 吸收速率）为 ${net_val}\\text{{ mg/h}}$，黑暗中测得呼吸速率（$\\text{{CO}}_2$ 释放速率）为 ${r_val}\\text{{ mg/h}}$，则总光合速率为：', stem_en=f'A plant has net photosynthesis ${net_val}\\text{{ mg/h}}$ in light and dark respiration ${r_val}\\text{{ mg/h}}$. Gross photosynthesis:', correct_zh=f'${gross}\\text{{ mg/h}}$', correct_en=f'${gross}\\text{{ mg/h}}$', distractors_zh=[f'${net_val - r_val}\\text{{ mg/h}}$', f'${net_val}\\text{{ mg/h}}$', f'${r_val}\\text{{ mg/h}}$'], distractors_en=[f'${net_val - r_val}\\text{{ mg/h}}$', f'${net_val}\\text{{ mg/h}}$', f'${r_val}\\text{{ mg/h}}$'], explanation_zh=f'总光合速率（真正光合）$= \\text{{净光合速率}} + \\text{{呼吸速率}} = {net_val} + {r_val} = {gross}\\text{{ mg/h}}$。', explanation_en=f'Gross photosynthesis $=$ net photosynthesis $+$ respiration $= {net_val} + {r_val} = {gross}\\text{{ mg/h}}$.', misc_codes=('hb_net_vs_gross_photo', 'hb_resp_co2_o2_ratio', 'hb_aerobic_resp_stage_loc'))


def _hb_m3_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='若某植物在缺镁（$\\text{Mg}$）培养液中培养导致叶绿素合成减少（呼吸速率不变），则其光合曲线上的「光补偿点」与「光饱和点」移动方向是：', stem_en='Magnesium deficiency lowers chlorophyll content while respiration stays constant. How do light compensation and saturation points shift?', correct_zh='光补偿点右移，光饱和点左下移', correct_en='Compensation point shifts right; saturation point shifts down-left', distractors_zh=['光补偿点左移，光饱和点右上移', '光补偿点右移，光饱和点右上移', '光补偿点左移，光饱和点左下移'], distractors_en=['Compensation shifts left; saturation shifts up-right', 'Compensation shifts right; saturation shifts up-right', 'Both shift left'], explanation_zh='叶绿素减少降低光能吸收，需更强光照才能让光合等于呼吸（光补偿点右移），且最大光合能力下降（光饱和点左下移）。', explanation_en='Lower chlorophyll demands higher light to match respiration (compensation right) and lowers peak photosynthesis.', misc_codes=('hb_light_comp_sat_shift', 'hb_net_vs_gross_photo', 'hb_resp_co2_o2_ratio'))


def _hb_m4_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在观察洋葱根尖分生区细胞有丝分裂装片时，观察染色体形态和数目最清晰的时期以及着丝粒分裂导致染色体数目加倍的时期分别是：', stem_en='In plant mitosis, which phase shows clearest chromosome morphology, and which phase doubles chromosome count via centromere splitting?', correct_zh='中期形态最清晰；后期着丝粒分裂使染色体数目加倍', correct_en='Metaphase for clearest morphology; anaphase for centromere splitting', distractors_zh=['前期形态最清晰；末期染色体数目加倍', '后期形态最清晰；中期着丝粒分裂加倍', '间期形态最清晰；前期染色体数目加倍'], distractors_en=['Prophase clearest; telophase doubles chromosomes', 'Anaphase clearest; metaphase splits centromeres', 'Interphase clearest; prophase doubles chromosomes'], explanation_zh='有丝分裂中期染色体高度螺旋化且排列在赤道板上最清晰；后期着丝粒一分为二、姐妹染色单体分开，染色体数目瞬间加倍。', explanation_en='Metaphase aligns condensed chromosomes at the metaphase plate; anaphase splits centromeres, doubling chromosome count.', misc_codes=('hb_mitosis_meiosis_count', 'hb_cell_diff_totipotency', 'hb_synapsis_crossover_err'))


def _hb_m4_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_tet = rng.choice([4, 8, 12])
    return kc_spec(stem_zh=f'某二倍体动物初级精母细胞在减数第一次分裂前期联会形成了 ${n_tet}$ 个四分体，则该细胞此时含有的染色单体数与该动物体细胞染色体数分别为：', stem_en=f'A primary spermatocyte forms ${n_tet}$ tetrads during prophase I. Number of chromatids in this cell and somatic chromosome count $2n$:', correct_zh=f'染色单体 ${4 * n_tet}$ 条，体细胞染色体 ${2 * n_tet}$ 条', correct_en=f'${4 * n_tet}$ chromatids, somatic $2n = {2 * n_tet}$', distractors_zh=[f'染色单体 ${2 * n_tet}$ 条，体细胞染色体 ${2 * n_tet}$ 条', f'染色单体 ${4 * n_tet}$ 条，体细胞染色体 ${4 * n_tet}$ 条', f'染色单体 ${2 * n_tet}$ 条，体细胞染色体 ${n_tet}$ 条'], distractors_en=[f'${2 * n_tet}$ chromatids, somatic $2n = {2 * n_tet}$', f'${4 * n_tet}$ chromatids, somatic $2n = {4 * n_tet}$', f'${2 * n_tet}$ chromatids, somatic $2n = {n_tet}$'], explanation_zh=f'$1$ 个四分体 $= 1$ 对同源染色体 $= 2$ 条染色体 $= 4$ 条染色单体，故 ${n_tet}$ 个四分体含 ${4 * n_tet}$ 条染色单体、$2n = {2 * n_tet}$ 条染色体。', explanation_en=f'Each tetrad equals $2$ homologous chromosomes and $4$ chromatids, giving ${4 * n_tet}$ chromatids and $2n={2 * n_tet}$.', misc_codes=('hb_synapsis_crossover_err', 'hb_mitosis_meiosis_count', 'hb_meiosis_non_disjunct'))


def _hb_m4_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n2 = rng.choice([8, 16, 24])
    return kc_spec(stem_zh=f'某二倍体生物体细胞染色体数为 $2n = {n2}$，处于减数第一次分裂后期的初级精母细胞内，染色体数与核 DNA 分子数分别是：', stem_en=f'In a diploid organism ($2n = {n2}$), how many chromosomes and nuclear DNA molecules are in an anaphase I primary spermatocyte?', correct_zh=f'染色体 ${n2}$ 条，核 DNA ${2 * n2}$ 个', correct_en=f'${n2}$ chromosomes, ${2 * n2}$ nuclear DNA molecules', distractors_zh=[f'染色体 ${2 * n2}$ 条，核 DNA ${2 * n2}$ 个', f'染色体 ${n2 // 2}$ 条，核 DNA ${n2}$ 个', f'染色体 ${n2}$ 条，核 DNA ${n2}$ 个'], distractors_en=[f'${2 * n2}$ chromosomes, ${2 * n2}$ nuclear DNA molecules', f'${n2 // 2}$ chromosomes, ${n2}$ nuclear DNA molecules', f'${n2}$ chromosomes, ${n2}$ nuclear DNA molecules'], explanation_zh=f'减 I 后期同源染色体分离但着丝粒尚未分裂，故染色体数仍为 $2n = {n2}$，每条含 2 条染色单体即核 DNA 为 ${2 * n2}$。', explanation_en=f'In anaphase I homologs separate while centromeres stay intact: ${n2}$ chromosomes and ${2 * n2}$ DNA molecules.', misc_codes=('hb_synapsis_crossover_err', 'hb_mitosis_meiosis_count', 'hb_meiosis_non_disjunct'))


def _hb_m4_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='基因型为 $X^B Y$ 的正常男性与 $X^B X^b$ 红绿色盲基因携带者女性结婚，生下一个性染色体组成为 $X^B X^B Y$ 的色觉正常男孩，最可能发生在哪一方的哪次分裂异常？', stem_en='A normal father ($X^B Y$) and carrier mother ($X^B X^b$) have an $X^B X^B Y$ son. Which meiotic nondisjunction explains the $X^B X^B$ egg?', correct_zh='母方减数第二次分裂（MII）中 $X^B$ 姐妹染色单体未分离', correct_en='Maternal meiosis II nondisjunction of $X^B$ sister chromatids', distractors_zh=['母方减数第一次分裂（MI）中同源染色体未分离', '父方减数第一次分裂（MI）中 $X^B$ 与 $Y$ 未分离', '父方减数第二次分裂（MII）中 $Y$ 姐妹染色单体未分离'], distractors_en=['Maternal meiosis I nondisjunction of homologs', 'Paternal meiosis I nondisjunction of $X^B$ and $Y$', 'Paternal meiosis II nondisjunction of $Y$ chromatids'], explanation_zh='两条相同 $X^B$ 只能来自同一条染色体的姐妹染色单体，故为母方减 II 后期着丝粒分裂后两条 $X^B$ 移向同一极（受精父方提供 $Y$）。', explanation_en='Two identical $X^B$ alleles from an $X^B X^b$ mother require meiosis II sister-chromatid nondisjunction.', misc_codes=('hb_meiosis_non_disjunct', 'hb_sex_linked_pedigree', 'hb_mitosis_meiosis_count'))


def _hb_m4_k7(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于多细胞生物个体发育过程中的细胞分化、衰老与凋亡，下列说法正确的是：', stem_en='Which statement accurately describes cell differentiation and apoptosis in multicellular organisms?', correct_zh='细胞分化的本质是基因的选择性表达，遗传物质一般不发生改变', correct_en='Differentiation arises from selective gene expression without altering genomic DNA', distractors_zh=['分化后的体细胞丢失了部分不需要表达的基因', '蝌蚪尾部的自然消失属于细胞坏死而非细胞凋亡', '细胞衰老过程中所有酶的活性都会同时升高'], distractors_en=['Differentiated cells permanently delete unused genes', 'Tadpole tail resorption is necrosis rather than apoptosis', 'All enzyme activities increase simultaneously in senescent cells'], explanation_zh='细胞分化时核基因组不变，仅不同细胞选择性表达不同基因；蝌蚪尾消失、指间蹼消失均为基因控制的细胞凋亡。', explanation_en='Differentiation reflects differential gene expression; tadpole tail resorption is programmed apoptosis.', misc_codes=('hb_cell_diff_totipotency', 'hb_mutation_vs_recomb_err', 'hb_mitosis_meiosis_count'))


def _hb_m5_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    ask_random = rng.choice([True, False])
    if ask_random:
        return kc_spec(stem_zh='某植物种群中 $AA$ 占 $1/3$、$Aa$ 占 $2/3$，让该群体自由交配（随机传粉），子代中隐性纯合 $aa$ 所占比例为：', stem_en='A plant population has $1/3\\,AA$ and $2/3\\,Aa$. Under random mating, fraction of $aa$ offspring:', correct_zh='$1/9$', correct_en='$1/9$', distractors_zh=['$1/6$', '$1/4$', '$2/9$'], distractors_en=['$1/6$', '$1/4$', '$2/9$'], explanation_zh='先求配子基因频率：$a$ 配子频率 $q = \\frac{2}{3}\\times\\frac{1}{2} = \\frac{1}{3}$，自由交配子代 $aa = q^2 = 1/9$。', explanation_en='Allele frequency $q(a) = (2/3)(1/2) = 1/3$, so under random mating $aa = q^2 = 1/9$.', misc_codes=('hb_selfing_vs_random', 'hb_hw_carrier_denom', 'hb_lethal_not_renorm'))
    return kc_spec(stem_zh='某植物群体中 $AA$ 占 $1/3$、$Aa$ 占 $2/3$，让全部植株自交，子代中 $aa$ 所占比例为：', stem_en='A plant population has $1/3\\,AA$ and $2/3\\,Aa$. Under selfing, fraction of $aa$ offspring:', correct_zh='$1/6$', correct_en='$1/6$', distractors_zh=['$1/9$', '$1/3$', '$1/4$'], distractors_en=['$1/9$', '$1/3$', '$1/4$'], explanation_zh='自交时只有 $Aa$ 能产生 $aa$（比例 $1/4$），故子代 $aa = \\frac{2}{3}\\times\\frac{1}{4} = 1/6$。', explanation_en='Only $Aa$ produces $aa$ ($1/4$) upon selfing, giving $(2/3)(1/4) = 1/6$.', misc_codes=('hb_selfing_vs_random', 'hb_hw_carrier_denom', 'hb_lethal_not_renorm'))


def _hb_m5_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='两对独立遗传的等位基因 $(A/a, B/b)$ 控制某植物花色，双杂合 $AaBb$ 自交后代出现 $9:7$（紫花:白花）的变形比。若对 $AaBb$ 进行测交（$\\times aabb$），后代紫花与白花之比为：', stem_en='Two independent genes yield a $9:7$ (purple:white) ratio in $AaBb$ selfing. Testcrossing $AaBb \\times aabb$ produces purple:white ratio:', correct_zh='$1 : 3$', correct_en='$1 : 3$', distractors_zh=['$3 : 1$', '$1 : 1$', '$9 : 7$'], distractors_en=['$3 : 1$', '$1 : 1$', '$9 : 7$'], explanation_zh='$9:7$ 说明同时含 $A\\_B\\_$ 才显紫花，其余 $A\\_bb, aaB\\_, aabb$ 均白花；测交产生 $1AaBb:1Aabb:1aaBb:1aabb$，故紫:白 $= 1:3$。', explanation_en='$9:7$ means $A\\_B\\_$ is purple; testcross yields $1AaBb$ (purple) to $3$ other genotypes (white).', misc_codes=('hb_two_trait_cond_prob', 'hb_selfing_vs_random', 'hb_lethal_not_renorm'))


def _hb_m5_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='已知显性纯合 $AA$ 胚胎致死，现将杂合亲本 $Aa \\times Aa$ 杂交，所得存活子代中杂合子 $Aa$ 占比为：', stem_en='If homozygous $AA$ is embryonic lethal, what fraction of surviving offspring from $Aa \\times Aa$ are $Aa$?', correct_zh='$2/3$', correct_en='$2/3$', distractors_zh=['$1/2$', '$1/3$', '$3/4$'], distractors_en=['$1/2$', '$1/3$', '$3/4$'], explanation_zh='理论比例 $AA:Aa:aa = 1:2:1$，$AA$ 致死剔除后存活者仅剩 $2Aa:1aa$，重新归一化得 $Aa$ 占 $2/3$。', explanation_en='Removing lethal $AA$ leaves $2Aa:1aa$, so $Aa$ comprises $2/3$ of survivors.', misc_codes=('hb_lethal_not_renorm', 'hb_two_trait_cond_prob', 'hb_selfing_vs_random'))


def _hb_m5_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在遗传系谱图中观察到「双亲表现型均正常，却生出一个患病的女儿」，则该单基因遗传病的遗传方式必定是：', stem_en='In a pedigree, two unaffected parents have an affected daughter. The mode of inheritance must be:', correct_zh='常染色体隐性遗传', correct_en='Autosomal recessive', distractors_zh=['伴 X 染色体隐性遗传', '伴 X 染色体显性遗传', '常染色体显性遗传'], distractors_en=['X-linked recessive', 'X-linked dominant', 'Autosomal dominant'], explanation_zh='“无中生有为隐性”；若是伴 X 隐性则患病女儿父亲必患病，现父亲正常故必为常染色体隐性遗传。', explanation_en='Unaffected parents with an affected child indicates recessive; an affected daughter with an unaffected father rules out X-linkage.', misc_codes=('hb_sex_linked_pedigree', 'hb_meiosis_non_disjunct', 'hb_selfing_vs_random'))


def _hb_m5_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    q_den = rng.choice([5, 10, 20])
    ans = Fraction(2, q_den + 1)
    wrong_2pq = Fraction(2 * (q_den - 1), q_den * q_den)
    return kc_spec(stem_zh=f'人群中某常染色体隐性遗传病致病基因频率 $q = 1/{q_den}$，在表型正常人群中携带者 $Aa$ 的条件概率为：', stem_en=f'A recessive allele has frequency $q=1/{q_den}$ in Hardy-Weinberg equilibrium. Carrier ($Aa$) probability among phenotypically normal individuals:', correct_zh=f'${fmt_frac(ans)}$', correct_en=f'${fmt_frac(ans)}$', distractors_zh=[f'${fmt_frac(wrong_2pq)}$', f'$1/{q_den}$', f'$1/{q_den + 1}$'], distractors_en=[f'${fmt_frac(wrong_2pq)}$', f'$1/{q_den}$', f'$1/{q_den + 1}$'], explanation_zh=f'正常人群分母为 $p^2 + 2pq = 1 - q^2$，故条件概率 $\\frac{{2pq}}{{p^2+2pq}} = \\frac{{2q}}{{1+q}} = \\frac{{2}}{{{q_den}+1}} = {fmt_frac(ans)}$。', explanation_en=f'Among normal individuals ($p^2+2pq$), carrier probability is $\\frac{{2pq}}{{p^2+2pq}} = \\frac{{2q}}{{1+q}} = {fmt_frac(ans)}$.', misc_codes=('hb_hw_carrier_denom', 'hb_selfing_vs_random', 'hb_lethal_not_renorm'))


def _hb_m6_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='赫尔希和蔡斯利用同位素标记的 T2 噬菌体侵染大肠杆菌实验中，用 $^{32}\\text{P}$ 标记噬菌体后搅拌离心，放射性主要分布的部位及该实验证明的结论是：', stem_en='In Hershey-Chase experiments with $^{32}\\text{P}$-labeled T2 phage, where is radioactivity concentrated after blending/centrifugation?', correct_zh='沉淀物中；证明 DNA 是噬菌体的遗传物质', correct_en='In the pellet; proves DNA is the genetic material', distractors_zh=['上清液中；证明蛋白质是遗传物质', '上清液中；证明 DNA 与蛋白质共同进入宿主细胞', '沉淀物中；证明 RNA 是 T2 噬菌体的主要遗传物质'], distractors_en=['In the supernatant; proves protein is genetic material', 'In the supernatant; both DNA and protein enter the host', 'In the pellet; proves RNA is the genetic material'], explanation_zh='$^{32}\\text{P}$ 特异性标记噬菌体 DNA，侵染时 DNA 注入细菌内并随细菌离心沉于底部沉淀物中。', explanation_en='$^{32}\\text{P}$ labels phage DNA, which enters host cells and sediments in the bacterial pellet.', misc_codes=('hb_semiconserv_ratio', 'hb_dna_base_pair_swap', 'hb_strand_dir_unreversed'))


def _hb_m6_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh="已知 DNA 模板链碱基序列为 $3'\\text{-TAC GGA-}5'$，其转录生成的 mRNA 序列及方向为：", stem_en="A DNA template strand reads $3'\\text{-TAC GGA-}5'$. What is the transcribed mRNA sequence with polarity?", correct_zh="$5'\\text{-AUG CCU-}3'$", correct_en="$5'\\text{-AUG CCU-}3'$", distractors_zh=["$5'\\text{-ATG CCT-}3'$", "$3'\\text{-AUG CCU-}5'$", "$5'\\text{-UAC GGA-}3'$"], distractors_en=["$5'\\text{-ATG CCT-}3'$", "$3'\\text{-AUG CCU-}5'$", "$5'\\text{-UAC GGA-}3'$"], explanation_zh="转录遵循碱基互补配对（A-U, T-A, C-G）及反向平行原则（模板 $3'\\to 5'$ 对应 mRNA $5'\\to 3'$），得 $5'\\text{-AUG CCU-}3'$。", explanation_en="Antiparallel base pairing ($\\text{A}\\to\\text{U}, \\text{T}\\to\\text{A}, \\text{C}\\leftrightarrow\\text{G}$) gives $5'\\text{-AUG CCU-}3'$.", misc_codes=('hb_dna_base_pair_swap', 'hb_strand_dir_unreversed', 'hb_semiconserv_ratio'))


def _hb_m6_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n = rng.choice([2, 3, 4])
    denom = 2 ** n
    ratio = Fraction(2, denom)
    return kc_spec(stem_zh=f'一个被 $^{{15}}\\text{{N}}$ 充分标记的 DNA 分子在 $^{{14}}\\text{{N}}$ 培养基中连续半保留复制 ${n}$ 次后，含 $^{{15}}\\text{{N}}$ 链的 DNA 分子占子代总分子数的：', stem_en=f'One $^{{15}}\\text{{N}}$-labeled DNA molecule replicates semiconservatively ${n}$ times in $^{{14}}\\text{{N}}$ medium. Fraction of DNA molecules containing $^{{15}}\\text{{N}}$:', correct_zh=f'${ratio.numerator}/{ratio.denominator}$', correct_en=f'${ratio.numerator}/{ratio.denominator}$', distractors_zh=[f'$1/{denom}$', f'$1/{2 * denom}$', f'${denom - 1}/{denom}$'], distractors_en=[f'$1/{denom}$', f'$1/{2 * denom}$', f'${denom - 1}/{denom}$'], explanation_zh=f'半保留复制 ${n}$ 次得 $2^{{{n}}}={denom}$ 个 DNA 分子，原有 $2$ 条 $^{{15}}\\text{{N}}$ 母链分别进入 $2$ 个杂合分子，占比 $2/{denom} = {fmt_frac(ratio)}$。', explanation_en=f'After ${n}$ rounds there are ${denom}$ DNA molecules, and the $2$ original $^{{15}}\\text{{N}}$ strands sit in $2$ molecules: $2/{denom} = {fmt_frac(ratio)}$.', misc_codes=('hb_semiconserv_ratio', 'hb_free_dntp_formula', 'hb_dna_base_pair_swap'))


def _hb_m6_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于遗传信息表达过程中的密码子与反密码子，下列说法符合中心法则的是：', stem_en='Which statement about codons and anticodons during translation is accurate?', correct_zh='密码子位于 mRNA 上决定氨基酸序列，反密码子位于 tRNA 上与之互补配对', correct_en='Codons reside on mRNA; complementary anticodons reside on tRNA', distractors_zh=['每种氨基酸都严格只对应唯一一种密码子', '全部 $64$ 种密码子在核糖体上都能编码相应的氨基酸', '密码子与反密码子之间的碱基配对遵循 A-T 原则'], distractors_en=['Every amino acid is encoded by exactly one unique codon', 'All $64$ codons specify amino acids during elongation', 'Codon-anticodon pairing uses thymine (T) instead of uracil (U)'], explanation_zh='mRNA 上 $64$ 种密码子中有 $3$ 种终止密码子不编码氨基酸；存在简并性（多种密码子对应同种氨基酸）；RNA 配对用 A-U。', explanation_en='61 of 64 codons encode amino acids (3 are stop codons), degeneracy maps multiple codons to one amino acid, and RNA uses A-U.', misc_codes=('hb_transcription_codon_mix', 'hb_strand_dir_unreversed', 'hb_dna_base_pair_swap'))


def _hb_m6_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='欲利用纯合高秆抗病（$DDTT$）与矮秆感病（$ddtt$）小麦在最短时间内培育出稳定遗传的矮秆抗病（$ddTT$）纯合新品种，最核心的育种技术是：', stem_en='To obtain true-breeding dwarf resistant wheat ($ddTT$) from $DDTT \\times ddtt$ in the shortest time, which breeding method is best?', correct_zh='单倍体育种', correct_en='Haploid breeding', distractors_zh=['连续自交多代的常规杂交育种', '人工诱变育种提高基因突变频率', '多倍体育种直接获得四倍体植株'], distractors_en=['Conventional cross-breeding with multi-generation selfing', 'Induced mutagenesis using gamma rays', 'Polyploid breeding to produce tetraploids'], explanation_zh='单倍体育种取 $F_1$（$DdTt$）花药离体培养得单倍体幼苗，经秋水仙素处理染色体加倍即直接获得纯合二倍体，明显缩短育种年限。', explanation_en='Anther culture of $F_1$ plus colchicine produces homozygous diploids in a single step, drastically shortening breeding time.', misc_codes=('hb_breeding_ploidy_step', 'hb_mutation_vs_recomb_err', 'hb_dna_base_pair_swap'))


def _hb_m7_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='正常人体内环境中，下列物质或成分属于内环境组成成分的是：', stem_en='Which component normally resides in the human internal environment (extracellular fluid)?', correct_zh='血浆蛋白、葡萄糖、胰岛素与组织液中的 $\\text{O}_2$', correct_en='Plasma proteins, glucose, insulin, and interstitial $\\text{O}_2$', distractors_zh=['红细胞内的血红蛋白与线粒体呼吸酶', '胃腔中的胃蛋白酶与小肠腔内的胰液', '肺泡腔内的空气与汗腺导管内的汗液'], distractors_en=['Intracellular hemoglobin and mitochondrial enzymes', 'Gastric pepsin inside the stomach lumen', 'Air in lung alveoli and sweat in sweat ducts'], explanation_zh='内环境仅指细胞外液（血浆、组织液、淋巴）；细胞内成分（血红蛋白、胞内酶）与外通腔道（消化道、肺泡）均不属于内环境。', explanation_en='The internal environment comprises plasma, interstitial fluid, and lymph—excluding intracellular spaces and GI/airway lumens.', misc_codes=('hb_hormone_feedback_err', 'hb_osmosis_conc_dir_err', 'hb_action_potential_ion'))


def _hb_m7_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于神经纤维上静息电位与动作电位产生的离子跨膜机制，下列叙述正确的是：', stem_en='Which ionic mechanism produces the resting potential and the rising phase of an action potential?', correct_zh='静息电位主要由 $\\text{K}^+$ 外流维持，动作电位上升支主要由 $\\text{Na}^+$ 内流引起', correct_en='Resting potential is driven by $\\text{K}^+$ efflux; action potential depolarization by $\\text{Na}^+$ influx', distractors_zh=['静息电位主要由 $\\text{Na}^+$ 内流维持，动作电位由 $\\text{K}^+$ 外流引起', '动作电位产生时 $\\text{Na}^+$ 通过主动运输快速逆浓度内流', '增大细胞外液 $\\text{Na}^+$ 浓度会使动作电位峰值显著降低'], distractors_en=['Resting potential is driven by $\\text{Na}^+$ influx; action potential by $\\text{K}^+$ efflux', 'Action potential $\\text{Na}^+$ influx occurs via active transport', 'Higher extracellular $\\text{Na}^+$ lowers action potential peak amplitude'], explanation_zh='静息时 $\\text{K}^+$ 通道开放外流形成内负外正；受刺激时 $\\text{Na}^+$ 通道开放，顺浓度梯度协助扩散大量内流形成内正外负动作电位。', explanation_en='$\\text{K}^+$ efflux establishes the negative resting potential; $\\text{Na}^+$ influx via voltage-gated channels depolarizes the membrane.', misc_codes=('hb_action_potential_ion', 'hb_synapse_one_way_err', 'hb_hormone_feedback_err'))


def _hb_m7_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='兴奋在两个神经元之间的突触处只能单向传递（只能从突触前膜传向突触后膜），其根本结构原因是：', stem_en='Why is synaptic transmission between neurons unidirectional?', correct_zh='神经递质只存在于突触小泡中，只能由突触前膜释放并作用于突触后膜受体', correct_en='Neurotransmitter is stored only in presynaptic vesicles and binds postsynaptic receptors', distractors_zh=['电信号无法穿过突触间隙中的组织液进行传导', '突触后膜上的钠离子通道只能单向打开一次', '突触小体位于树突末端而受体位于轴突膜上'], distractors_en=['Electrical impulses cannot cross fluid in the cleft', 'Postsynaptic sodium channels open in one direction only', 'Vesicles reside in dendrites while receptors sit on axons'], explanation_zh='化学突触中递质仅由轴突末梢突触前膜胞吐释放，特异性结合突触后膜受体，因此传递单向。', explanation_en='Vesicles release transmitter exclusively from the presynaptic membrane to act on postsynaptic receptors.', misc_codes=('hb_synapse_one_way_err', 'hb_action_potential_ion', 'hb_hormone_feedback_err'))


def _hb_m7_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='人体血糖浓度升高时，能促进组织细胞加速摄取、利用和储存葡萄糖从而降低血糖的唯一激素是：', stem_en='Which hormone lowers blood glucose by promoting cellular uptake, utilization, and glycogen storage?', correct_zh='胰岛 B 细胞分泌的胰岛素', correct_en='Insulin secreted by pancreatic $\\beta$-cells', distractors_zh=['胰岛 A 细胞分泌的胰高血糖素', '肾上腺髓质分泌的肾上腺素', '垂体分泌的促甲状腺激素'], distractors_en=['Glucagon secreted by pancreatic $\\alpha$-cells', 'Epinephrine from the adrenal medulla', 'Thyroid-stimulating hormone from the pituitary'], explanation_zh='胰岛素是体内唯一降血糖的激素（胰岛 B 细胞分泌）；胰高血糖素与肾上腺素均升高血糖。', explanation_en='Insulin (from $\\beta$-cells) is the sole blood-glucose-lowering hormone, while glucagon raises glucose.', misc_codes=('hb_hormone_feedback_err', 'hb_immune_humoral_cell', 'hb_action_potential_ion'))


def _hb_m7_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='机体再次接触同种抗原发生二次免疫应答时，相比初次免疫，抗体产生迅速且峰值大幅提高，主要依赖于：', stem_en='During a secondary immune response, antibody production is much faster and stronger primarily due to:', correct_zh='初次免疫保留的记忆 B 细胞迅速增殖分化为大量浆细胞', correct_en='Memory B cells rapidly proliferating and differentiating into plasma cells', distractors_zh=['浆细胞直接分裂增殖并吞噬入侵抗原', '吞噬细胞特异性识别抗原并直接分泌大量抗体', '骨髓造血干细胞临时突变出全新的抗体基因'], distractors_en=['Plasma cells dividing rapidly and phagocytosing antigen', 'Macrophages secreting antibodies directly', 'Bone marrow stem cells mutating new genes on demand'], explanation_zh='记忆细胞在二次刺激下快速增殖分化为效应细胞（浆细胞），浆细胞不具备分裂和识别能力但专职分泌抗体。', explanation_en='Memory B cells quickly expand into antibody-secreting plasma cells upon re-exposure.', misc_codes=('hb_immune_humoral_cell', 'hb_cell_diff_totipotency', 'hb_action_potential_ion'))


def _hb_m8_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    m_cap, n_recap, m_marked = rng.choice([
        (40, 30, 10),
        (50, 30, 10),
        (60, 30, 10),
        (40, 30, 12),
        (60, 30, 12),
        (60, 40, 12),
        (60, 30, 15),
        (60, 40, 15),
        (45, 40, 15),
        (50, 36, 12),
    ])
    res = solve_mark_recapture(m_cap, n_recap, m_marked, bias_event="trap_happy" if unseen else "tag_loss")
    est = int(res["estimate"])
    wrong_inv = int(Fraction(m_cap * m_marked, n_recap))
    if unseen:
        return kc_spec(
            stem_zh=f'用标记重捕法调查某湿地野兔种群数量：首次捕获并标记 ${m_cap}$ 只放回，重捕 ${n_recap}$ 只中发现带标记的有 ${m_marked}$ 只。若被标记过的野兔对诱饵产生记忆变得更容易再次被捕获，则种群数量估算值与实际值相比：',
            stem_en=f'Mark-recapture on rabbits: ${m_cap}$ marked, ${n_recap}$ recaptured with ${m_marked}$ marked. Estimate $N$ and bias if marked rabbits are trap-happy:',
            correct_zh=f'估算 ${est}$ 只；易重捕使估算值偏小',
            correct_en=f'Estimate ${est}$; trap-happiness causes underestimation',
            distractors_zh=[
                f'估算 ${est}$ 只；易重捕使估算值偏大',
                f'估算 ${wrong_inv + 1}$ 只；易重捕使估算值偏小',
                f'估算 ${est}$ 只；易重捕不影响估算精度',
            ],
            distractors_en=[
                f'Estimate ${est}$; trap-happiness causes overestimation',
                f'Estimate ${wrong_inv + 1}$; trap-happiness causes underestimation',
                f'Estimate ${est}$; trap-happiness has no effect',
            ],
            explanation_zh=f'由 $N = \\frac{{M\\cdot n}}{{m}} = \\frac{{{m_cap}\\times {n_recap}}}{{{m_marked}}} = {est}$；易重捕导致重捕带标记数 $m$ 偏大，分母增大使估算值 $N$ 偏小。',
            explanation_en=f'$N = Mn/m = {est}$; trap-happiness inflates denominator $m$, underestimating $N$.',
            misc_codes=('hb_mark_recapture_bias', 'hb_s_curve_k_half_rate', 'hb_energy_flow_10_20_pct'),
        )
    return kc_spec(
        stem_zh=f'用标志重捕法调查某池塘草鱼种群数量：首次捕获 ${m_cap}$ 条标记放回，重捕 ${n_recap}$ 条中发现带标记的有 ${m_marked}$ 条。若实际过程中部分鱼身上的标记物脱落，则估算值与实际值相比：',
        stem_en=f'Mark-recapture: ${m_cap}$ fish marked, ${n_recap}$ recaptured with ${m_marked}$ marked. Estimated population $N$ and effect if some tags fell off:',
        correct_zh=f'估算 ${est}$ 条；标记脱落使估算值偏大',
        correct_en=f'Estimate ${est}$; tag loss causes overestimation',
        distractors_zh=[
            f'估算 ${est}$ 条；标记脱落使估算值偏小',
            f'估算 ${wrong_inv + 1}$ 条；标记脱落使估算值偏大',
            f'估算 ${est}$ 条；标记脱落不影响估算精度',
        ],
        distractors_en=[
            f'Estimate ${est}$; tag loss causes underestimation',
            f'Estimate ${wrong_inv + 1}$; tag loss causes overestimation',
            f'Estimate ${est}$; tag loss has no effect',
        ],
        explanation_zh=f'由 $N = \\frac{{M\\cdot n}}{{m}} = \\frac{{{m_cap}\\times {n_recap}}}{{{m_marked}}} = {est}$；标记脱落导致分母 $m$ 偏小，故估算值 $N$ 偏大。',
        explanation_en=f'$N = Mn/m = {est}$; losing tags shrinks $m$ in the denominator, inflating $N$.',
        misc_codes=('hb_mark_recapture_bias', 'hb_s_curve_k_half_rate', 'hb_energy_flow_10_20_pct'),
    )


def _hb_m8_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    k_cap = rng.choice([800, 1000, 1200])
    return kc_spec(stem_zh=f'某鱼塘对该鱼类的环境容纳量 $K = {k_cap}$ 尾，呈 S 型增长。为实现持续最大捕捞量，捕捞后应使种群数量保持在：', stem_en=f'A fishery has carrying capacity $K = {k_cap}$ under logistic growth. For maximum sustainable yield, maintain population after harvest at:', correct_zh=f'${k_cap // 2}$ 尾', correct_en=f'${k_cap // 2}$ ($K/2$)', distractors_zh=[f'${k_cap}$ 尾', f'${k_cap // 4}$ 尾', f'${3 * k_cap // 4}$ 尾'], distractors_en=[f'${k_cap}$ ($K$)', f'${k_cap // 4}$ ($K/4$)', f'${3 * k_cap // 4}$ ($3K/4$)'], explanation_zh=f'S 型曲线在 $K/2 = {k_cap // 2}$ 时种群增长速率最大，捕捞后维持在此处恢复最快、可持续产量最高。', explanation_en=f'Logistic growth rate peaks at $K/2 = {k_cap // 2}$, maximizing sustainable yield.', misc_codes=('hb_s_curve_k_half_rate', 'hb_mark_recapture_bias', 'hb_energy_flow_10_20_pct'))


def _hb_m8_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='火灾过后的森林草原或弃耕农田上逐渐恢复植被、形成新群落的演替类型，以及判断两种生物构成「捕食」关系的曲线特征是：', stem_en='Succession on abandoned farmland or burned forest is ______, and a predator-prey curve shows:', correct_zh='次生演替；被捕食者先增先减、捕食者后增后减', correct_en='Secondary succession; prey peaks precede predator peaks asynchronously', distractors_zh=['初生演替；捕食者先增先减、被捕食者后增后减', '次生演替；两者同时同幅度增加并最终趋同', '初生演替；两者呈“你死我活”的同步竞争淘汰曲线'], distractors_en=['Primary succession; predator peaks precede prey peaks', 'Secondary succession; both rise and fall identically in phase', 'Primary succession; one competitor drives the other to extinction'], explanation_zh='保留了原有土壤条件及植物种子/繁殖体的是次生演替；捕食关系表现为被捕食者先升先降、捕食者随后波动。', explanation_en='Existing soil and seed banks define secondary succession; predator cycles lag behind prey cycles.', misc_codes=('hb_s_curve_k_half_rate', 'hb_mark_recapture_bias', 'hb_energy_flow_10_20_pct'))


def _hb_m8_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    e_p = rng.choice([500, 1000, 2000])
    max_sec = e_p // 25
    return kc_spec(stem_zh=f'某食物链「植物 $\\to$ 虫 $\\to$ 鸟」中，植物固定的太阳能总量为 ${e_p}\\text{{ kJ}}$，按能量传递效率 $10\\%\\sim 20\\%$ 计算，鸟最多能获得的能量为：', stem_en=f'In food chain plant $\\to$ insect $\\to$ bird, plants fix ${e_p}\\text{{ kJ}}$. With $10\\%\\text{{--}}20\\%$ transfer efficiency, max energy reaching the bird:', correct_zh=f'${max_sec}\\text{{ kJ}}$', correct_en=f'${max_sec}\\text{{ kJ}}$', distractors_zh=[f'${e_p // 100}\\text{{ kJ}}$', f'${e_p // 5}\\text{{ kJ}}$', f'${e_p // 10}\\text{{ kJ}}$'], distractors_en=[f'${e_p // 100}\\text{{ kJ}}$', f'${e_p // 5}\\text{{ kJ}}$', f'${e_p // 10}\\text{{ kJ}}$'], explanation_zh=f'要求“最多获得”需取最高传递效率 $20\\%$ 经过两个营养级传递：${e_p}\\times 20\\%\\times 20\\% = {max_sec}\\text{{ kJ}}$。', explanation_en=f'Maximum transfer across two links uses $20\\%$ twice: ${e_p}\\times 0.2^2 = {max_sec}\\text{{ kJ}}$.', misc_codes=('hb_energy_flow_10_20_pct', 'hb_resp_co2_o2_ratio', 'hb_s_curve_k_half_rate'))


def _hb_m8_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于生态系统中的物质循环（如碳循环）、能量流动与信息传递，三者对比正确的是：', stem_en='Compare energy flow, carbon cycling, and information transfer in ecosystems:', correct_zh='碳在生物群落与无机环境间以 $\\text{CO}_2$ 形式往复循环，能量单向流动逐级递减，信息传递常为双向', correct_en='Carbon cycles; energy flows one-way; info is bidirectional', distractors_zh=['碳循环仅在单个森林局部完成，能量可在食物链中循环利用', '信息传递在捕食者与被捕食者间只能单向由被捕食者传给捕食者', '生态系统不需要外界持续输入太阳能即可长期维持能量稳定'], distractors_en=['Energy recycles through decomposers back to producers', 'Information transfer is strictly one-way up the food chain', 'Ecosystems sustain energy indefinitely without solar input'], explanation_zh='物质（碳）全球循环可复用；能量单向流动不可逆；信息传递往往是双向的以调节种间关系。', explanation_en='Matter cycles globally, energy flows one-way with heat loss, and ecological signaling acts bidirectionally.', misc_codes=('hb_energy_flow_10_20_pct', 'hb_net_vs_gross_photo', 'hb_s_curve_k_half_rate'))


TEMPLATES: dict[str, KcSpecFn] = {
    "h_bio.m1.k1": _hb_m1_k1,
    "h_bio.m1.k3": _hb_m1_k3,
    "h_bio.m1.k4": _hb_m1_k4,
    "h_bio.m1.k5": _hb_m1_k5,
    "h_bio.m1.k6": _hb_m1_k6,
    "h_bio.m2.k1": _hb_m2_k1,
    "h_bio.m2.k2": _hb_m2_k2,
    "h_bio.m2.k4": _hb_m2_k4,
    "h_bio.m2.k5": _hb_m2_k5,
    "h_bio.m2.k6": _hb_m2_k6,
    "h_bio.m3.k1": _hb_m3_k1,
    "h_bio.m3.k2": _hb_m3_k2,
    "h_bio.m3.k4": _hb_m3_k4,
    "h_bio.m3.k5": _hb_m3_k5,
    "h_bio.m3.k6": _hb_m3_k6,
    "h_bio.m4.k1": _hb_m4_k1,
    "h_bio.m4.k2": _hb_m4_k2,
    "h_bio.m4.k3": _hb_m4_k3,
    "h_bio.m4.k6": _hb_m4_k6,
    "h_bio.m4.k7": _hb_m4_k7,
    "h_bio.m5.k2": _hb_m5_k2,
    "h_bio.m5.k3": _hb_m5_k3,
    "h_bio.m5.k4": _hb_m5_k4,
    "h_bio.m5.k5": _hb_m5_k5,
    "h_bio.m5.k6": _hb_m5_k6,
    "h_bio.m6.k1": _hb_m6_k1,
    "h_bio.m6.k2": _hb_m6_k2,
    "h_bio.m6.k3": _hb_m6_k3,
    "h_bio.m6.k4": _hb_m6_k4,
    "h_bio.m6.k6": _hb_m6_k6,
    "h_bio.m7.k1": _hb_m7_k1,
    "h_bio.m7.k2": _hb_m7_k2,
    "h_bio.m7.k3": _hb_m7_k3,
    "h_bio.m7.k4": _hb_m7_k4,
    "h_bio.m7.k6": _hb_m7_k6,
    "h_bio.m8.k1": _hb_m8_k1,
    "h_bio.m8.k2": _hb_m8_k2,
    "h_bio.m8.k3": _hb_m8_k3,
    "h_bio.m8.k5": _hb_m8_k5,
    "h_bio.m8.k6": _hb_m8_k6,
}


# ---------------------------------------------------------------------------
# Phase 3 v2 Union Templates (16 h_bio.u06 flagships + 30 remaining anchors)
# ---------------------------------------------------------------------------


def _hb_u01_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    crop, season = rng.choice([("冬小麦", "入冬越冬"), ("油菜苗", "寒潮来袭"), ("仙人掌", "持续干旱")])
    if unseen:
        state = rng.choice(["刚收获晾晒干燥", "浸泡吸胀准备萌发"])
        if "干燥" in state:
            corr_z, corr_e = "自由水大量散失，自由水与结合水比值下降，呼吸代谢减弱以利长期贮藏", "Free water drops, lowering free/bound ratio and respiration for storage"
            d1_z, d1_e = "结合水大量散失而自由水升高，加速呼吸消耗有机物", "Bound water drops while free water rises"
        else:
            corr_z, corr_e = "自由水显著增多，自由水与结合水比值升高，细胞代谢旺盛利萌发", "Free water rises, raising free/bound ratio and metabolic rate for germination"
            d1_z, d1_e = "自由水与结合水比值降低，细胞进入完全休眠停止代谢", "Free/bound ratio decreases, halting metabolism"
        return kc_spec(
            stem_zh=f"将{crop}种子进行「{state}」处理后，细胞内自由水与结合水相互转化及比值对代谢强度的调控结果是：",
            stem_en=f"When {crop} seeds undergo '{state}', how do free/bound water conversion and ratio shift metabolism?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[d1_z, "自由水与结合水的绝对含量和比值保持恒定不变", "无机盐直接水解释放大量能量驱动种子代谢"],
            distractors_en=[d1_e, "Free and bound water levels stay completely unchanged", "Mineral salts hydrolyze to supply metabolic ATP"],
            misc_codes=("hb_water_salt_func_mix", "hb_osmosis_conc_dir_err", "hb_concept_wording_causal_gap"),
            explanation_zh="自由水/结合水比值升高时细胞代谢旺盛但抗逆性下降；干燥储藏降低自由水比值，吸胀萌发则增大自由水比值。",
            explanation_en="Higher free/bound water ratio accelerates metabolism; lower ratio promotes dormancy and stress tolerance.",
            steps_zh=(
                "第1步（定自由水/结合水比值变化）：晒干降自由水，吸胀升自由水。",
                "第2步（联结代谢与抗逆方向）：比值高→代谢旺；比值低→代谢弱、抗逆强。",
                "第3步（排无机盐供能误区）：水与无机盐均不提供能量。",
            ),
        )
    return kc_spec(
        stem_zh=f"在{season}期间，{crop}细胞内部分自由水转化为结合水，则自由水与结合水比值及植物代谢、抗逆性变化是：",
        stem_en=f"During {season} in {crop}, free water converts to bound water. How do free/bound ratio, metabolism, and stress tolerance change?",
        correct_zh="自由水与结合水比值变小，细胞代谢减弱，抗寒抗旱等抗逆性增强",
        correct_en="Free/bound water ratio drops, metabolism slows, and cold/drought tolerance increases",
        distractors_zh=[
            "自由水与结合水比值变大，细胞代谢减弱，抗逆性增强",
            "自由水与结合水比值变小，细胞代谢增强，抗逆性减弱",
            "结合水转化为自由水可防止细胞结冰并增强抗逆性",
        ],
        distractors_en=[
            "Free/bound ratio rises while metabolism slows and tolerance increases",
            "Free/bound ratio drops while metabolism accelerates and tolerance weakens",
            "Converting bound water to free water prevents freezing damage",
        ],
        misc_codes=("hb_water_salt_func_mix", "hb_osmosis_conc_dir_err", "hb_concept_wording_causal_gap"),
        explanation_zh="入冬或干旱时部分自由水转为结合水，自由水/结合水比值减小，代谢减慢且不易结冰，抗逆性显著增强。",
        explanation_en="Converting free water into bound water lowers the ratio, slowing metabolism and preventing ice crystal injury.",
        steps_zh=(
            "第1步（判水分转化方向）：自由水转为结合水使自由水比例下降。",
            "第2步（定代谢与抗逆效应）：自由水/结合水比值越小，代谢越弱、抗逆性越强。",
            "第3步（排除错项）：高自由水易结冰且抗逆性弱。",
        ),
    )


def _hb_u01_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_aa = rng.choice([80, 100, 120, 150])
    chains = rng.choice([2, 3, 4])
    avg_mw = rng.choice([110, 120, 128])
    res = solve_peptide_stoich(n_aa, chains, cyclic=False, disulfide=0, avg_mw=avg_mw)
    bonds = res["bonds"]
    mw = res["mw"]
    if unseen:
        # Ask for minimum free amino groups and molecular weight with 1 disulfide bond vs cyclic peptide
        res_cyc = solve_peptide_stoich(n_aa, chains=1, cyclic=True, disulfide=0, avg_mw=avg_mw)
        return kc_spec(
            stem_zh=f"若上述由 ${n_aa}$ 个氨基酸（平均相对分子质量 ${avg_mw}$）脱水缩合而成的分子改为一条首尾相连的环状多肽，则其含有的肽键数及至少含有的游离氨基数分别为：",
            stem_en=f"If ${n_aa}$ amino acids (avg MW ${avg_mw}$) form a single cyclic polypeptide, find peptide bonds and minimum free amino groups:",
            correct_zh=f"${res_cyc['bonds']}$ 个肽键，至少 $0$ 个游离氨基",
            correct_en=f"${res_cyc['bonds']}$ peptide bonds, at least $0$ free amino groups",
            distractors_zh=[
                f"${n_aa - 1}$ 个肽键，至少 $1$ 个游离氨基",
                f"${res_cyc['bonds']}$ 个肽键，至少 $1$ 个游离氨基",
                f"${n_aa - chains}$ 个肽键，至少 $0$ 个游离氨基",
            ],
            distractors_en=[
                f"${n_aa - 1}$ peptide bonds, min $1$ free amino",
                f"${res_cyc['bonds']}$ peptide bonds, min $1$ free amino",
                f"${n_aa - chains}$ peptide bonds, min $0$ free amino",
            ],
            misc_codes=("hb_peptide_bond_water_err", "hb_amino_r_group_atom_omit", "hb_protein_denat_peptide_break"),
            explanation_zh=f"环状多肽首尾氨基酸的氨基与羧基也脱水成键，故肽键数 $=$ 脱去水分子数 $= {n_aa}$，主链无游离氨基（至少 $0$ 个），分子量 $= {n_aa}\\times {avg_mw} - 18\\times {n_aa} = {res_cyc['mw']}$。",
            explanation_en=f"Cyclic polypeptides close the terminal ends, yielding ${n_aa}$ peptide bonds, $0$ backbone free amino groups, and MW ${res_cyc['mw']}$.",
            steps_zh=(
                "第1步（定环肽肽键数）：环肽首尾相连，肽键数 = 氨基酸数。",
                "第2步（定游离氨基下限）：主链两端成键消失，至少含 0 个游离氨基（全看 R 基）。",
                "第3步（算分子量）：总氨基酸质量减去脱去水的质量 18n。",
            ),
        )
    return kc_spec(
        stem_zh=f"某直链蛋白质由 ${n_aa}$ 个氨基酸（平均相对分子质量为 ${avg_mw}$）脱水缩合形成，共含有 ${chains}$ 条肽链（不含二硫键）。则该直链多肽的肽键数、至少含有的游离氨基数及相对分子质量分别为：",
        stem_en=f"A linear protein has ${n_aa}$ amino acids (avg MW ${avg_mw}$) in ${chains}$ chains (no disulfide bonds). Find peptide bonds, minimum free amino groups, and MW:",
        correct_zh=f"${bonds}$ 个肽键，至少 ${chains}$ 个游离氨基，分子量 ${mw}$",
        correct_en=f"${bonds}$ peptide bonds, min ${chains}$ free amino groups, MW ${mw}$",
        distractors_zh=[
            f"${n_aa - 1}$ 个肽键，至少 ${chains}$ 个游离氨基，分子量 ${n_aa * avg_mw - 18 * (n_aa - 1)}$",
            f"${bonds}$ 个肽键，至少 $1$ 个游离氨基，分子量 ${mw}$",
            f"${bonds}$ 个肽键，至少 ${chains}$ 个游离氨基，分子量 ${n_aa * avg_mw}$",
        ],
        distractors_en=[
            f"${n_aa - 1}$ peptide bonds, min ${chains}$ free amino, MW ${n_aa * avg_mw - 18 * (n_aa - 1)}$",
            f"${bonds}$ peptide bonds, min $1$ free amino, MW ${mw}$",
            f"${bonds}$ peptide bonds, min ${chains}$ free amino, MW ${n_aa * avg_mw}$",
        ],
        misc_codes=("hb_peptide_bond_water_err", "hb_amino_r_group_atom_omit", "hb_protein_denat_peptide_break"),
        explanation_zh=f"直链多肽肽键数 $=$ 脱去水分子数 $= {n_aa} - {chains} = {bonds}$；每条肽链至少含 $1$ 个游离氨基共 ${chains}$ 个；分子量 $= {n_aa}\\times {avg_mw} - 18\\times {bonds} = {mw}$。",
        explanation_en=f"Linear chains have ${n_aa}-{chains}={bonds}$ peptide bonds, at least ${chains}$ free amino termini, and MW ${mw}$.",
        steps_zh=(
            f"第1步（算肽键数与脱水量）：直链多肽肽键数 = {n_aa} - {chains} = {bonds}。",
            f"第2步（算游离氨基下限）：每条肽链至少含 1 个游离氨基，共至少 {chains} 个。",
            f"第3步（算分子量）：{n_aa} × {avg_mw} - 18 × {bonds} = {mw}。",
        ),
    )


def _hb_u02_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    pair = rng.choice([("核糖体和中心体", "无膜结构"), ("线粒体和叶绿体", "双层膜且含 DNA"), ("高尔基体和内质网", "单层膜结构")])
    if unseen:
        cell_type = rng.choice(["低等植物（如衣藻）", "高等植物根尖分生区", "动物心肌细胞"])
        if "低等植物" in cell_type:
            corr_z = "同时含有细胞壁、叶绿体与中心体，且含维持细胞形态的细胞骨架"
            corr_e = "Has cell wall, chloroplast, centrosome, and cytoskeleton"
            d1_z = "不含中心体，因所有植物细胞均没有中心体"
        elif "根尖" in cell_type:
            corr_z = "不含叶绿体与中心体，依靠线粒体和细胞骨架完成分裂与供能"
            corr_e = "Lacks chloroplasts and centrosomes; relies on mitochondria and cytoskeleton"
            d1_z = "含有大量叶绿体进行光合作用并含中心体发出星射线"
        else:
            corr_z = "不含细胞壁与叶绿体，含有丰富线粒体、中心体与蛋白质纤维细胞骨架"
            corr_e = "Lacks cell wall and chloroplasts; rich in mitochondria, centrosomes, and cytoskeleton"
            d1_z = "含有双层膜的核糖体与中央大液泡"
        return kc_spec(
            stem_zh=f"按膜层数及动植物分布对比八大细胞器与细胞骨架，{cell_type}的细胞结构特征正确的是：",
            stem_en=f"Comparing organelle membrane layers and distributions, which structure profile fits {cell_type}?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                "细胞骨架由纤维素和果胶构成，仅存在于植物细胞壁外侧",
                "蓝细菌依靠叶绿体和线粒体分别完成光合与有氧呼吸",
            ],
            distractors_en=[
                "Lacks centrosomes or contains mismatched plastids",
                "Cytoskeleton is built from cellulose outside the wall",
                "Cyanobacteria use chloroplasts and mitochondria for metabolism",
            ],
            misc_codes=("hb_organelle_membrane_err", "hb_prokaryote_virus_mix", "hb_secretory_membrane_area_err"),
            explanation_zh="核糖体、中心体无膜（动物与低等植物含中心体，高等植物无）；细胞骨架是由蛋白质纤维构成的网架结构，锚定支撑细胞器。",
            explanation_en="Ribosomes and centrosomes lack membranes; higher plants lack centrosomes; the protein cytoskeleton supports organelles.",
            steps_zh=(
                "第1步（判膜层数）：双膜线/叶、无膜核糖体/中心体，其余单膜。",
                "第2步（判动植物分布）：中心体见于动物与低等植物；根尖无叶绿体。",
                "第3步（认细胞骨架）：蛋白质纤维网架结构锚定并支撑细胞器。",
            ),
        )
    return kc_spec(
        stem_zh=f"将真核细胞八大细胞器按膜层数与结构功能分类，下列关于「{pair[0]}」及细胞骨架的叙述正确的是：",
        stem_en=f"Classifying eukaryotic organelles by membrane layers, which statement about '{pair[0]}' and the cytoskeleton is accurate?",
        correct_zh=f"「{pair[0]}」均属于{pair[1]}；细胞骨架是由蛋白质纤维组成的网架结构",
        correct_en=f"'{pair[0]}' are {pair[1]}; the cytoskeleton is a protein-fiber network",
        distractors_zh=[
            "核糖体与中心体均具有单层生物膜且含有少量核酸",
            "细胞骨架的主要化学成分是磷脂双分子层，负责控制物质进出",
            "原核细胞虽无核膜但含有线粒体和高尔基体等膜性细胞器",
        ],
        distractors_en=[
            "Ribosomes and centrosomes each have a single membrane and nucleic acids",
            "Cytoskeleton consists of a phospholipid bilayer controlling transport",
            "Prokaryotes contain mitochondria and Golgi despite lacking a nucleus",
        ],
        misc_codes=("hb_organelle_membrane_err", "hb_prokaryote_virus_mix", "hb_secretory_membrane_area_err"),
        explanation_zh="双层膜细胞器为线粒体和叶绿体，无膜为核糖体和中心体，单层膜为内质网、高尔基体、溶酶体、液泡；细胞骨架为蛋白质纤维网架。",
        explanation_en="Mitochondria/chloroplasts are double-membrane, ribosomes/centrosomes non-membranous, and the cytoskeleton is made of protein fibers.",
        steps_zh=(
            "第1步（按膜归类）：线粒体叶绿体双膜，核糖体中心体无膜，余单膜。",
            "第2步（辨核酸色素）：线叶含 DNA，液泡叶绿体含色素。",
            "第3步（定细胞骨架）：蛋白质纤维网架参与细胞运动、分裂与信息传递。",
        ),
    )


def _hb_u02_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    solute = rng.choice(["蔗糖", "麦芽糖", "葡聚糖"])
    if unseen:
        # Dynamic equilibrium with hydrostatic pressure difference
        h_cm = rng.choice([4, 6, 8])
        return kc_spec(
            stem_zh=f"渗透装置中长颈漏斗内装有较高浓度{solute}溶液（半透膜只允许水分子通过），烧杯中为清水。当漏斗液面上升至高于烧杯液面 ${h_cm}\\text{{ cm}}$ 并稳定不再上升时，水分子扩散及内外浓度关系是：",
            stem_en=f"In an osmometer with {solute} inside and pure water outside, the column stabilizes ${h_cm}\\text{{ cm}}$ higher. At equilibrium:",
            correct_zh="半透膜两侧水分子仍双向移动且速率相等，此时漏斗内溶液浓度仍高于烧杯",
            correct_en="Water molecules move equally in both directions; internal solute concentration remains higher",
            distractors_zh=[
                "水分子完全停止穿过半透膜，且漏斗内外溶质浓度已完全相等",
                "漏斗内浓度已低于烧杯，水分子主要从漏斗向烧杯净移动",
                f"若向漏斗内加入更多{solute}分子，则漏斗液面高度会立即下降",
            ],
            distractors_en=[
                "Water stops crossing the membrane and concentrations are equal",
                "Internal concentration is lower than the beaker",
                f"Adding more {solute} causes the column height to drop",
            ],
            misc_codes=("hb_osmosis_conc_dir_err", "hb_membrane_fluid_vs_select", "hb_plasmolysis_auto_recover_err"),
            explanation_zh="液面稳定时水分子进出达到动态平衡，但漏斗上方多出一段水柱产生静水压抵消了渗透压差，故漏斗内溶质浓度仍大于烧杯。",
            explanation_en="At steady state, inward and outward water fluxes match, while hydrostatic head balances the still-higher internal concentration.",
            steps_zh=(
                "第1步（判动态平衡）：液面不再上升说明单位时间进出水分子数相等。",
                "第2步（查静水压差）：高于烧杯的水柱产生向下静水压。",
                "第3步（定浓度大小）：必须维持漏斗内高浓度才能抵消水柱压力。",
            ),
        )
    return kc_spec(
        stem_zh=f"将半透膜（不允许{solute}分子通过）两侧分别注入 $10\\%$ {solute}溶液（甲侧）与 $30\\%$ {solute}溶液（乙侧），初始液面相平。关于渗透作用条件及水分子净移动方向正确的是：",
        stem_en=f"A semipermeable membrane (impermeable to {solute}) separates 10% (Side A) and 30% (Side B) {solute} solutions at equal heights. Net water flow:",
        correct_zh="渗透作用需半透膜与浓度差两条件；水分子总体从甲侧向乙侧净移动",
        correct_en="Osmosis needs a semipermeable membrane and concentration gradient; water moves net from Side A to Side B",
        distractors_zh=[
            "水分子总体从溶质浓度高的乙侧向溶质浓度低的甲侧净移动",
            f"乙侧液面上升停止稳定时，甲乙两侧{solute}的质量分数必定完全相等",
            "只有活细胞的原生质层才能发生渗透作用，玻璃纸等人工半透膜不能",
        ],
        distractors_en=[
            "Water moves net from higher solute concentration (B) to lower (A)",
            "When liquid levels stabilize, solute concentrations on both sides are equal",
            "Only living protoplasts support osmosis, not artificial membranes",
        ],
        misc_codes=("hb_osmosis_conc_dir_err", "hb_membrane_fluid_vs_select", "hb_plasmolysis_auto_recover_err"),
        explanation_zh="渗透作用具备半透膜和膜两侧浓度差即可发生，水分子总体由单位体积水分子数较多（低溶质浓度）一侧向高溶质浓度一侧净移动。",
        explanation_en="Osmosis requires a semipermeable membrane and gradient; net water flow goes from low solute (high water potential) to high solute.",
        steps_zh=(
            "第1步（核对两条件）：具备半透膜且膜两侧存在浓度差。",
            "第2步（定水流方向）：水分子从低溶质浓度（甲）向高溶质浓度（乙）净移动。",
            "第3步（排平衡误区）：稳定后液面差存在，浓度仍不相等。",
        ),
    )


def _hb_u02_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    enz, opt_ph, bad_ph = rng.choice([("胃蛋白酶", "1.5", "8.5"), ("胰蛋白酶", "8.0", "1.5"), ("唾液淀粉酶", "6.8", "1.5")])
    if unseen:
        t_low, t_high = rng.choice([(0, 95), (4, 100)])
        return kc_spec(
            stem_zh=f"某同学将两支装有{enz}的试管甲、乙分别置于 ${t_low}^\\circ\\text{{C}}$ 和 ${t_high}^\\circ\\text{{C}}$ 水浴保温后，再共同转入该酶最适温度下加入底物。两试管酶活性恢复情况为：",
            stem_en=f"Tube A and Tube B containing {enz} are pre-incubated at ${t_low}^\\circ\\text{{C}}$ and ${t_high}^\\circ\\text{{C}}$, then moved to optimal temperature with substrate. Activity:",
            correct_zh=f"甲（${t_low}^\\circ\\text{{C}}$）酶活性可完全恢复；乙（${t_high}^\\circ\\text{{C}}$）空间结构破坏不可逆失活",
            correct_en=f"Tube A (${t_low}^\\circ\\text{{C}}$) recovers fully; Tube B (${t_high}^\\circ\\text{{C}}$) is irreversibly denatured",
            distractors_zh=[
                "甲与乙均因破坏空间结构而永久失活，无法恢复",
                "甲与乙转回最适温度后均能完全恢复原有催化活性",
                f"乙在 ${t_high}^\\circ\\text{{C}}$ 下肽键全部断裂导致失活，但仍可缓慢恢复",
            ],
            distractors_en=[
                "Both Tube A and Tube B are permanently denatured",
                "Both Tube A and Tube B fully recover activity",
                f"Peptide bonds break at ${t_high}^\\circ\\text{{C}}$ yet activity slowly recovers",
            ],
            misc_codes=("hb_enzyme_temp_ph_denat", "hb_protein_denat_peptide_break", "hb_enzyme_eq_shift_vs_rate"),
            explanation_zh=f"低温（${t_low}^\\circ\\text{{C}}$）仅抑制酶活性而不破坏空间结构，升温后活性恢复；高温（${t_high}^\\circ\\text{{C}}$）破坏空间结构使酶永久变性失活（肽键不断）。",
            explanation_en=f"Cold (${t_low}^\\circ\\text{{C}}$) reversibly slows catalysis; high heat (${t_high}^\\circ\\text{{C}}$) unfolds 3D structure irreversibly.",
            steps_zh=(
                f"第1步（辨低温效应）：{t_low}°C 只抑制活性，未破坏三维构象，适合保藏。",
                f"第2步（辨高温效应）：{t_high}°C 破坏空间结构致永久失活。",
                "第3步（定回调结果）：甲恢复催化，乙无法恢复。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知{enz}的最适 pH 约为 ${opt_ph}$。若先将该酶溶液置于 pH $= {bad_ph}$ 的缓冲液中处理数分钟，再将 pH 调回 ${opt_ph}$ 并加入底物，则该酶的催化活性：",
        stem_en=f"{enz} has an optimal pH of ${opt_ph}$. After incubation at pH $= {bad_ph}$, it is returned to pH ${opt_ph}$ with substrate. Activity:",
        correct_zh="几乎完全丧失，因过酸/过碱已不可逆破坏酶的空间结构使其永久失活",
        correct_en="Nearly zero, because extreme pH irreversibly destroys the enzyme's 3D conformation",
        distractors_zh=[
            "迅速完全恢复至最大活性，因空间结构未受影响",
            "恢复至原有活性的一半，呈现可逆抑制特征",
            "通过破坏肽键使酶分解为氨基酸，仅可逆抑制",
        ],
        distractors_en=[
            "Fully recovers immediately because 3D structure stayed intact",
            "Recovers to half maximal activity",
            "Breaks peptide bonds reversibly",
        ],
        misc_codes=("hb_enzyme_temp_ph_denat", "hb_protein_denat_peptide_break", "hb_enzyme_eq_shift_vs_rate"),
        explanation_zh=f"过酸、过碱与高温一样会破坏蛋白质酶的空间结构，导致酶永久变性失活，即使回调至最适 pH $= {opt_ph}$ 也无法恢复。",
        explanation_en=f"Extreme pH (${bad_ph}$) permanently denatures the enzyme's active site; returning to pH ${opt_ph}$ cannot restore activity.",
        steps_zh=(
            f"第1步（判环境极端性）：pH {bad_ph} 远偏离最适 pH {opt_ph}。",
            "第2步（定结构变化）：过酸/过碱破坏酶空间结构（非低温可逆抑制）。",
            "第3步（判回调结果）：永久失活，调回最适 pH 亦无活性。",
        ),
    )


def _hb_u03_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    stage_idx = rng.choice([1, 2, 3])
    if unseen:
        # Compare eukaryotic aerobic respiration vs aerobic bacteria lacking mitochondria
        bact = rng.choice(["硝化细菌", "醋酸菌", "蓝细菌"])
        return kc_spec(
            stem_zh=f"与真核细胞有氧呼吸一、二、三阶段场所对照，{bact}等好氧原核生物无线粒体却能进行有氧呼吸，其完成有氧呼吸第三阶段（消耗 $\\text{{O}}_2$ 产大量 ATP）的场所是：",
            stem_en=f"Unlike eukaryotes, aerobic prokaryotes such as {bact} lack mitochondria yet perform aerobic respiration. Where does Stage 3 ($\\text{{O}}_2$ consumption & bulk ATP) occur?",
            correct_zh="细胞膜，而非线粒体内膜",
            correct_en="Plasma membrane, instead of mitochondrial inner membrane",
            distractors_zh=[
                "拟核 DNA 上直接发生氧化磷酸化",
                "无膜核糖体表面消耗氧气产生大量 ATP",
                "高尔基体囊泡膜上完成 NADH 与氧结合",
            ],
            distractors_en=[
                "Directly on nucleoid DNA",
                "On non-membranous ribosomes",
                "On Golgi vesicle membranes",
            ],
            misc_codes=("hb_aerobic_resp_stage_loc", "hb_organelle_membrane_err", "hb_prokaryote_virus_mix"),
            explanation_zh="真核细胞有氧呼吸第三阶段在线粒体内膜进行；原核生物无线粒体，其细胞膜内侧嵌有与有氧呼吸相关的酶系。",
            explanation_en="Prokaryotes lack mitochondria and localize respiratory electron-transport enzymes on their plasma membrane.",
            steps_zh=(
                "第1步（定原核结构）：好氧细菌无具膜线粒体。",
                "第2步（找等价膜结构）：唯一膜系统细胞膜附着呼吸酶系。",
                "第3步（对阶段功能）：在细胞膜完成耗 O2 产水与大量 ATP。",
            ),
        )
    stage_data = {
        1: ("第一阶段", "细胞质基质", "葡萄糖分解为丙酮酸与少量 NADH，产少量 ATP"),
        2: ("第二阶段", "线粒体基质", "丙酮酸与水反应生成 CO2 与大量 NADH，产少量 ATP"),
        3: ("第三阶段", "线粒体内膜", "NADH 与 O2 结合生成水，释放大量能量合成大量 ATP"),
    }
    st_name, loc, prod = stage_data[stage_idx]
    others = [v for k, v in stage_data.items() if k != stage_idx]
    return kc_spec(
        stem_zh=f"真核细胞有氧呼吸全过程可分为三个阶段。关于有氧呼吸「{st_name}」的场所、底物产物及 ATP 生成量描述正确的是：",
        stem_en=f"In eukaryotic aerobic respiration, which location, products, and ATP yield match {st_name}?",
        correct_zh=f"{loc}：{prod}",
        correct_en=f"{loc}: {prod}",
        distractors_zh=[
            f"{others[0][1]}：{prod}",
            f"{loc}：{others[1][2]}",
            f"{others[1][1]}：{others[0][2]}",
        ],
        distractors_en=[
            f"{others[0][1]}: {prod}",
            f"{loc}: {others[1][2]}",
            f"{others[1][1]}: {others[0][2]}",
        ],
        misc_codes=("hb_aerobic_resp_stage_loc", "hb_organelle_membrane_err", "hb_anaerobic_atp_stage_err"),
        explanation_zh="有氧呼吸一阶在细胞质基质产丙酮酸；二阶在线粒体基质产 CO2；三阶在线粒体内膜耗 O2 产水并产生大量 ATP。",
        explanation_en="Stage 1 (cytosol) yields pyruvate; Stage 2 (matrix) releases CO2; Stage 3 (inner membrane) consumes O2 for bulk ATP.",
        steps_zh=(
            "第1步（定位三场所）：一阶胞质基质、二阶线粒体基质、三阶线粒体内膜。",
            "第2步（对产物与气体）：二阶耗水放 CO2，三阶耗 O2 产水。",
            "第3步（判 ATP 量级）：仅三阶产大量 ATP，一二阶均少量。",
        ),
    )


def _hb_u03_t07_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        event = rng.choice(["co2_drop", "light_on"])
        if event == "co2_drop":
            return kc_spec(
                stem_zh="正常进行光合作用的某植物，因午后气孔突然关闭导致叶绿体基质中 $\\text{CO}_2$ 供应骤降（光照强度不变）。短时间内 $\\text{C}_3$、$\\text{C}_5$ 与 $\\text{ATP}$ 含量的瞬时变化顺序为：",
                stem_en="Stomatal closure abruptly drops $\\text{CO}_2$ supply under constant light. Instantaneous shifts in $\\text{C}_3$, $\\text{C}_5$, and $\\text{ATP}$:",
                correct_zh="$\\text{C}_3$ 下降、$\\text{C}_5$ 上升、$\\text{ATP}$ 上升",
                correct_en="$\\text{C}_3$ decreases, $\\text{C}_5$ increases, $\\text{ATP}$ increases",
                distractors_zh=[
                    "$\\text{C}_3$ 上升、$\\text{C}_5$ 下降、$\\text{ATP}$ 下降",
                    "$\\text{C}_3$ 下降、$\\text{C}_5$ 下降、$\\text{ATP}$ 下降",
                    "$\\text{C}_3$ 上升、$\\text{C}_5$ 上升、$\\text{ATP}$ 保持不变",
                ],
                distractors_en=[
                    "$\\text{C}_3$ rises, $\\text{C}_5$ drops, $\\text{ATP}$ drops",
                    "$\\text{C}_3$ drops, $\\text{C}_5$ drops, $\\text{ATP}$ drops",
                    "$\\text{C}_3$ rises, $\\text{C}_5$ rises, $\\text{ATP}$ unchanged",
                ],
                misc_codes=("hb_photo_c3_c5_shift_err", "hb_concept_wording_causal_gap", "hb_net_vs_gross_photo"),
                explanation_zh="$\\text{CO}_2$ 骤降使 $\\text{CO}_2$ 固定受阻（$\\text{C}_5$ 消耗减少而 $\\text{C}_3$ 生成减少），短时还原照常导致 $\\text{C}_3$ 降、$\\text{C}_5$ 升，消耗减少使 $\\text{ATP/NADPH}$ 积累上升。",
                explanation_en="Dropping $\\text{CO}_2$ halts $\\text{C}_5$ fixation into $\\text{C}_3$ while reduction continues briefly, so $\\text{C}_3$ falls and $\\text{C}_5$/ATP accumulate.",
                steps_zh=(
                    "第1步（定受阻步骤）：CO2 骤降首先阻断暗反应 CO2 固定（C5 + CO2 → 2C3）。",
                    "第2步（算收支差）：C3 生成↓、还原消耗照常→C3↓；C5 消耗↓、生成照常→C5↑。",
                    "第3步（判 ATP/NADPH）：暗反应消耗↓、光反应生成照常→ATP 与 NADPH↑。",
                ),
            )
        return kc_spec(
            stem_zh="植物从较弱光照突然移至强光下（$\\text{CO}_2$ 供应充足），短时间内叶绿体中 $\\text{C}_3$、$\\text{C}_5$ 与 $\\text{NADPH}$ 的瞬时变化为：",
            stem_en="Illumination abruptly increases while $\\text{CO}_2$ is abundant. Instantaneous shifts in $\\text{C}_3$, $\\text{C}_5$, and $\\text{NADPH}$:",
            correct_zh="$\\text{C}_3$ 下降、$\\text{C}_5$ 上升、$\\text{NADPH}$ 上升",
            correct_en="$\\text{C}_3$ decreases, $\\text{C}_5$ increases, $\\text{NADPH}$ increases",
            distractors_zh=[
                "$\\text{C}_3$ 上升、$\\text{C}_5$ 下降、$\\text{NADPH}$ 下降",
                "$\\text{C}_3$ 上升、$\\text{C}_5$ 上升、$\\text{NADPH}$ 下降",
                "$\\text{C}_3$ 下降、$\\text{C}_5$ 下降、$\\text{NADPH}$ 上升",
            ],
            distractors_en=[
                "$\\text{C}_3$ rises, $\\text{C}_5$ drops, $\\text{NADPH}$ drops",
                "$\\text{C}_3$ rises, $\\text{C}_5$ rises, $\\text{NADPH}$ drops",
                "$\\text{C}_3$ drops, $\\text{C}_5$ drops, $\\text{NADPH}$ rises",
            ],
            misc_codes=("hb_photo_c3_c5_shift_err", "hb_concept_wording_causal_gap", "hb_net_vs_gross_photo"),
            explanation_zh="光照骤强使光反应产生的 $\\text{ATP}$ 与 $\\text{NADPH}$ 猛增，加速 $\\text{C}_3$ 还原生成 $\\text{C}_5$，故短时 $\\text{C}_3$ 下降、$\\text{C}_5$ 与 $\\text{NADPH}$ 均上升。",
            explanation_en="Stronger light boosts ATP/NADPH synthesis, accelerating $\\text{C}_3$ reduction to $\\text{C}_5$: $\\text{C}_3$ falls while $\\text{C}_5$ and NADPH rise.",
            steps_zh=(
                "第1步（定光反应变化）：强光使 ATP 与 NADPH 生成量骤升。",
                "第2步（推 C3 消耗）：C3 还原速率加快（消耗↑），故短时 C3↓。",
                "第3步（推 C5 生成）：C5 再生速率加快（生成↑），故短时 C5↑。",
            ),
        )
    factor = rng.choice(["用黑布完全遮光（骤停光照）", "将光照由强光突然降至极弱光"])
    return kc_spec(
        stem_zh=f"在 $\\text{{CO}}_2$ 供应充足条件下对正常光合叶片{factor}，短时间内叶绿体基质中 $\\text{{C}}_3$、$\\text{{C}}_5$ 与 $\\text{{ATP}}$ 含量的瞬时变化是：",
        stem_en=f"Under ample $\\text{{CO}}_2$, light is abruptly cut off ({factor}). Instantaneous changes in $\\text{{C}}_3$, $\\text{{C}}_5$, and $\\text{{ATP}}$:",
        correct_zh="$\\text{C}_3$ 上升、$\\text{C}_5$ 下降、$\\text{ATP}$ 下降",
        correct_en="$\\text{C}_3$ increases, $\\text{C}_5$ decreases, $\\text{ATP}$ decreases",
        distractors_zh=[
            "$\\text{C}_3$ 下降、$\\text{C}_5$ 上升、$\\text{ATP}$ 上升",
            "$\\text{C}_3$ 上升、$\\text{C}_5$ 上升、$\\text{ATP}$ 下降",
            "$\\text{C}_3$ 下降、$\\text{C}_5$ 下降、$\\text{ATP}$ 下降",
        ],
        distractors_en=[
            "$\\text{C}_3$ drops, $\\text{C}_5$ rises, $\\text{ATP}$ rises",
            "$\\text{C}_3$ rises, $\\text{C}_5$ rises, $\\text{ATP}$ drops",
            "$\\text{C}_3$ drops, $\\text{C}_5$ drops, $\\text{ATP}$ drops",
        ],
        misc_codes=("hb_photo_c3_c5_shift_err", "hb_concept_wording_causal_gap", "hb_net_vs_gross_photo"),
        explanation_zh="骤停光照使光反应提供的 $\\text{ATP}$ 和 $\\text{NADPH}$ 减少，$\\text{C}_3$ 还原受阻但 $\\text{CO}_2$ 固定仍继续消耗 $\\text{C}_5$ 生成 $\\text{C}_3$，故 $\\text{C}_3$ 积累上升、$\\text{C}_5$ 与 $\\text{ATP}$ 均下降。",
        explanation_en="Darkness cuts ATP/NADPH supply, halting $\\text{C}_3$ reduction while $\\text{CO}_2$ fixation still consumes $\\text{C}_5$, so $\\text{C}_3$ rises and $\\text{C}_5$/ATP drop.",
        steps_zh=(
            "第1步（定光反应中断）：ATP 与 NADPH 生成锐减，含量下降。",
            "第2步（推 C3 收支）：C3 还原受阻（消耗↓），固定照常（生成照常）→C3↑。",
            "第3步（推 C5 收支）：C5 再生受阻（生成↓），固定照常（消耗照常）→C5↓。",
        ),
    )


def _hb_u03_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    r_co2 = rng.choice([2, 3, 4, 5])
    net_co2 = rng.choice([7, 8, 10, 11])
    gross_co2 = net_co2 + r_co2
    if unseen:
        # Black-and-white bottle method: gross = white - black (mg O2)
        init_o2 = rng.choice([6, 8, 10])
        black_o2 = init_o2 - r_co2
        white_o2 = init_o2 + net_co2
        return kc_spec(
            stem_zh=f"采用黑白瓶法测定水生植物光合与呼吸速率：初始溶氧量为 ${init_o2}\\text{{ mg}}$，光照培养后白瓶溶氧量为 ${white_o2}\\text{{ mg}}$，同期黑瓶溶氧量为 ${black_o2}\\text{{ mg}}$。则该水生植物的总光合产氧量与呼吸耗氧量分别为：",
            stem_en=f"Black-and-white bottle test: initial $\\text{{O}}_2 = {init_o2}\\text{{ mg}}$, white bottle $= {white_o2}\\text{{ mg}}$, black bottle $= {black_o2}\\text{{ mg}}$. Gross $\\text{{O}}_2$ production and respiration:",
            correct_zh=f"总光合 ${gross_co2}\\text{{ mg}}$，呼吸 ${r_co2}\\text{{ mg}}$",
            correct_en=f"Gross ${gross_co2}\\text{{ mg}}$, respiration ${r_co2}\\text{{ mg}}$",
            distractors_zh=[
                f"总光合 ${net_co2}\\text{{ mg}}$，呼吸 ${r_co2}\\text{{ mg}}$",
                f"总光合 ${net_co2 - r_co2}\\text{{ mg}}$，呼吸 ${r_co2}\\text{{ mg}}$",
                f"总光合 ${white_o2 - black_o2 + r_co2}\\text{{ mg}}$，呼吸 ${init_o2 + black_o2}\\text{{ mg}}$",
            ],
            distractors_en=[
                f"Gross ${net_co2}\\text{{ mg}}$, respiration ${r_co2}\\text{{ mg}}$",
                f"Gross ${net_co2 - r_co2}\\text{{ mg}}$, respiration ${r_co2}\\text{{ mg}}$",
                f"Gross ${white_o2 - black_o2 + r_co2}\\text{{ mg}}$, respiration ${init_o2 + black_o2}\\text{{ mg}}$",
            ],
            misc_codes=("hb_net_vs_gross_photo", "hb_half_leaf_dark_light_calc", "hb_resp_co2_o2_ratio"),
            explanation_zh=f"净光合 $=$ 白瓶 $-$ 初始 $= {white_o2} - {init_o2} = {net_co2}\\text{{ mg}}$；呼吸 $=$ 初始 $-$ 黑瓶 $= {init_o2} - {black_o2} = {r_co2}\\text{{ mg}}$；总光合 $=$ 白瓶 $-$ 黑瓶 $= {gross_co2}\\text{{ mg}}$。",
            explanation_en=f"Net $=$ white $-$ init $= {net_co2}\\text{{ mg}}$; respiration $=$ init $-$ black $= {r_co2}\\text{{ mg}}$; gross $=$ white $-$ black $= {gross_co2}\\text{{ mg}}$.",
            steps_zh=(
                f"第1步（算净光合）：白瓶 - 初始 = {white_o2} - {init_o2} = {net_co2} mg。",
                f"第2步（算呼吸耗氧）：初始 - 黑瓶 = {init_o2} - {black_o2} = {r_co2} mg。",
                f"第3步（求总光合）：净光合 + 呼吸 = 白瓶 - 黑瓶 = {gross_co2} mg。",
            ),
        )
    # Also compute glucose synthesized via exact Fraction: 6 CO2 (264 g) -> 1 glucose (180 g) => 180/264 = 15/22
    glucose_frac = Fraction(gross_co2 * 180, 264)
    return kc_spec(
        stem_zh=f"某绿色植物光下从外界吸收 $\\text{{CO}}_2$ 速率（净光合）为 ${net_co2}\\text{{ mg/h}}$，黑暗中释放 $\\text{{CO}}_2$ 速率（呼吸）为 ${r_co2}\\text{{ mg/h}}$。该植物总光合固定 $\\text{{CO}}_2$ 速率及每小时合成葡萄糖质量分别为：",
        stem_en=f"A plant absorbs ${net_co2}\\text{{ mg/h}}$ $\\text{{CO}}_2$ in light and releases ${r_co2}\\text{{ mg/h}}$ in darkness. Find gross $\\text{{CO}}_2$ fixation rate and glucose synthesized per hour:",
        correct_zh=f"总光合 ${gross_co2}\\text{{ mg/h}}$，合成葡萄糖 ${fmt_frac(glucose_frac)}\\text{{ mg/h}}$",
        correct_en=f"Gross ${gross_co2}\\text{{ mg/h}}$, glucose ${fmt_frac(glucose_frac)}\\text{{ mg/h}}$",
        distractors_zh=[
            f"总光合 ${net_co2 - r_co2}\\text{{ mg/h}}$，合成葡萄糖 ${fmt_frac(Fraction((net_co2 - r_co2) * 180, 264))}\\text{{ mg/h}}$",
            f"总光合 ${net_co2}\\text{{ mg/h}}$，合成葡萄糖 ${fmt_frac(Fraction(net_co2 * 180, 264))}\\text{{ mg/h}}$",
            f"总光合 ${gross_co2}\\text{{ mg/h}}$，合成葡萄糖 ${fmt_frac(Fraction(gross_co2 * 264, 180))}\\text{{ mg/h}}$",
        ],
        distractors_en=[
            f"Gross ${net_co2 - r_co2}\\text{{ mg/h}}$, glucose ${fmt_frac(Fraction((net_co2 - r_co2) * 180, 264))}\\text{{ mg/h}}$",
            f"Gross ${net_co2}\\text{{ mg/h}}$, glucose ${fmt_frac(Fraction(net_co2 * 180, 264))}\\text{{ mg/h}}$",
            f"Gross ${gross_co2}\\text{{ mg/h}}$, glucose ${fmt_frac(Fraction(gross_co2 * 264, 180))}\\text{{ mg/h}}$",
        ],
        misc_codes=("hb_net_vs_gross_photo", "hb_resp_co2_o2_ratio", "hb_half_leaf_dark_light_calc"),
        explanation_zh=f"总光合 $=$ 净光合 $+$ 呼吸 $= {net_co2} + {r_co2} = {gross_co2}\\text{{ mg/h}}$；由 $6\\text{{CO}}_2(264)\\to\\text{{C}}_6\\text{{H}}_{{12}}\\text{{O}}_6(180)$ 得葡萄糖 $= {gross_co2}\\times\\frac{{180}}{{264}} = {fmt_frac(glucose_frac)}\\text{{ mg/h}}$。",
        explanation_en=f"Gross $=$ {net_co2} + {r_co2} $=$ {gross_co2} mg/h; stoichiometry ($180/264 = 15/22$) yields ${fmt_frac(glucose_frac)}\\text{{ mg/h}}$ glucose.",
        steps_zh=(
            f"第1步（求总光合）：总光合 = 净光合 + 呼吸 = {net_co2} + {r_co2} = {gross_co2} mg/h。",
            "第2步（列摩尔质量比）：6 CO2 (264 g) 对应 1 分子葡萄糖 (180 g)。",
            f"第3步（精确换算）：{gross_co2} × (180 / 264) = {fmt_frac(glucose_frac)} mg/h。",
        ),
    )


def _hb_u04_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    species = rng.choice(["洋葱根尖分生区", "蚕豆根尖细胞", "果蝇体细胞"])
    if unseen:
        drug = rng.choice(["秋水仙素（抑制纺锤体形成）", "细胞松弛素 B（抑制胞质分裂微丝环）"])
        if "秋水仙素" in drug:
            corr_z = "着丝粒仍能正常分裂使染色体数目加倍，但无法拉向两极形成多倍体细胞"
            corr_e = "Centromeres still split to double chromosomes, but fail to separate, yielding polyploidy"
            d1_z = "抑制间期 DNA 复制使染色体永远停留在 2n 不加倍"
        else:
            corr_z = "核分裂正常完成，但细胞质不分裂导致形成含有两个完整细胞核的双核细胞"
            corr_e = "Mitosis completes nuclear division without cytokinesis, yielding a binucleate cell"
            d1_z = "抑制着丝粒分裂导致姐妹染色单体无法分离"
        return kc_spec(
            stem_zh=f"若在{species}有丝分裂过程中加入{drug}，则前/中/后/末四期核心事件受到的直接影响及结果是：",
            stem_en=f"Adding {drug} during mitosis in {species} directly alters mitotic events to produce:",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                "中期赤道板位置真实存在一层膜结构被药物溶解",
                "导致同源染色体在有丝分裂前期发生联会与交叉互换",
            ],
            distractors_en=[
                "Blocks DNA replication or centromere splitting directly",
                "Dissolves a physical metaphase plate membrane",
                "Triggers homologous synapsis during mitotic prophase",
            ],
            misc_codes=("hb_mitosis_meiosis_count", "hb_cell_cycle_order_and_g0", "hb_root_tip_squash_step_err"),
            explanation_zh="秋水仙素抑制纺锤体形成而不抑制着丝粒分裂；赤道板仅是空间位置而非真实结构；有丝分裂无同源联会。",
            explanation_en="Colchicine blocks spindle assembly without stopping centromere splitting; the metaphase plate is a geometric plane.",
            steps_zh=(
                "第1步（审药物靶点）：秋水仙素抑制纺锤体，细胞松弛素抑制胞质分裂。",
                "第2步（判着丝粒行为）：着丝粒分裂由内部酶调控，不依赖纺锤丝牵引。",
                "第3步（定细胞结局）：得出染色体加倍或双核细胞结论。",
            ),
        )
    phase = rng.choice(["中期", "后期"])
    if phase == "中期":
        corr_z = "染色体高度螺旋化且着丝粒整齐排列在赤道板上，是观察染色体形态和数目的最佳时期"
        corr_e = "Chromosomes are maximally condensed and aligned at the metaphase plate, clearest for counting"
        d1_z = "着丝粒分裂使染色体数目瞬间加倍，核 DNA 数也同步加倍"
    else:
        corr_z = "着丝粒一分为二、姐妹染色单体分开移向两极，染色体数目瞬间加倍而核 DNA 数不变"
        corr_e = "Centromeres split, separating sister chromatids; chromosome count doubles while nuclear DNA stays constant"
        d1_z = "同源染色体在纺锤丝牵引下分离移向两极，染色体数减半"
    return kc_spec(
        stem_zh=f"在{species}有丝分裂前/中/后/末四期核心事件中，下列关于有丝分裂「{phase}」特征与意义的叙述正确的是：",
        stem_en=f"In {species} mitosis, which statement accurately describes the key event and significance of {phase}?",
        correct_zh=corr_z,
        correct_en=corr_e,
        distractors_zh=[
            d1_z,
            "细胞板在细胞中央向四周扩展形成新的核膜与核仁",
            "间期完成中心体复制后在末期发出星射线牵引染色体",
        ],
        distractors_en=[
            "Misidentified chromosome/DNA change or homologous separation",
            "Cell plate forms new nuclear envelopes at the equator",
            "Astral rays pull chromosomes during telophase",
        ],
        misc_codes=("hb_mitosis_meiosis_count", "hb_cell_cycle_order_and_g0", "hb_root_tip_squash_step_err"),
        explanation_zh="有丝分裂中期染色体形态最清晰且排在赤道板；后期着丝粒分裂使染色体加倍但核 DNA 总数不变，末期才均分到两子细胞。",
        explanation_en="Metaphase maximizes chromosome condensation at the equator; anaphase splits centromeres, doubling chromosome count without changing total DNA.",
        steps_zh=(
            "第1步（定四期标志）：前（膜仁消两体现）、中（赤道板最清晰）、后（着丝粒裂加倍）、末（重建膜仁）。",
            "第2步（辨加倍原因）：后期染色体加倍源于着丝粒分裂，核 DNA 未加倍。",
            "第3步（防植物/减数混）：有丝分裂不发生同源染色体分离。",
        ),
    )


def _hb_u04_t05_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    cell_a, cell_b, prot_a, prot_b = rng.choice([
        ("胰岛 B 细胞", "浆细胞", "胰岛素", "抗体"),
        ("红细胞前体", "唾液腺细胞", "血红蛋白", "唾液淀粉酶"),
    ])
    if unseen:
        return kc_spec(
            stem_zh=f"比较人体内的{cell_a}与{cell_b}，检测两类细胞中与「ATP 合成酶（管家基因）」及「{prot_a}（奢侈基因）」相关的 DNA 与 mRNA 存在情况，正确的是：",
            stem_en=f"Comparing human {cell_a} and {cell_b} for housekeeping ATP synthase vs luxury {prot_a} DNA and mRNA:",
            correct_zh=f"两细胞均含两者的核 DNA；两者均含 ATP 合成酶 mRNA，但仅{cell_a}含{prot_a} mRNA",
            correct_en=f"Both have DNA for both genes and ATP synthase mRNA, while only {cell_a} has {prot_a} mRNA",
            distractors_zh=[
                f"{cell_b}在分化过程中丢失了编码{prot_a}的核基因",
                "两细胞表达出的所有蛋白质种类与 mRNA 完全相同",
                f"仅{cell_a}含有 ATP 合成酶基因与相应的核糖体",
            ],
            distractors_en=[
                f"{cell_b} deleted the {prot_a} gene during differentiation",
                "Both cells express identical mRNA and protein sets",
                f"Only {cell_a} retains the ATP synthase gene",
            ],
            misc_codes=("hb_cell_diff_totipotency", "hb_concept_wording_causal_gap", "hb_apoptosis_autophagy_cancer_err"),
            explanation_zh="细胞分化核基因组不变（均源自同一受精卵有丝分裂），只是基因选择性表达：管家基因在所有细胞都表达，奢侈基因只在特定细胞表达。",
            explanation_en="Differentiation preserves genomic DNA across all somatic cells; housekeeping genes express ubiquitously while luxury genes express selectively.",
            steps_zh=(
                "第1步（定 DNA 不变）：同一人体体细胞均含全套相同核基因。",
                "第2步（辨管家与奢侈）：管家基因（呼吸/ATP酶）全表达；奢侈基因（胰岛素/抗体）特异表达。",
                "第3步（落点 mRNA 差异）：分化实质是基因选择性表达产生不同 mRNA 与特异蛋白。",
            ),
        )
    return kc_spec(
        stem_zh=f"人体同一受精卵经分裂分化形成形态功能迥异的{cell_a}（分泌{prot_a}）和{cell_b}（分泌{prot_b}）。细胞分化的实质及管家/奢侈基因表达规律是：",
        stem_en=f"A single zygote differentiates into {cell_a} (secreting {prot_a}) and {cell_b} (secreting {prot_b}). Essence of differentiation:",
        correct_zh="基因的选择性表达：两细胞核 DNA 相同，但转录出的 mRNA 与特异蛋白不完全相同",
        correct_en="Selective gene expression: nuclear DNA stays identical while mRNA and luxury proteins differ",
        distractors_zh=[
            "基因发生定向突变或部分基因丢失，导致核遗传物质发生改变",
            "细胞分化仅发生在胚胎发育期，成年个体体内不再发生细胞分化",
            "所有细胞中呼吸酶等管家基因也仅在特定组织才选择性表达",
        ],
        distractors_en=[
            "Directed gene loss or mutation alters nuclear DNA",
            "Differentiation occurs only in embryos and stops in adults",
            "Housekeeping respiratory genes express selectively in one tissue only",
        ],
        misc_codes=("hb_cell_diff_totipotency", "hb_concept_wording_causal_gap", "hb_apoptosis_autophagy_cancer_err"),
        explanation_zh="细胞分化贯穿生物体整个生命历程，实质是基因的选择性表达：核 DNA 不变，mRNA 和蛋白质种类发生稳定差异（管家基因均表达，奢侈基因专一表达）。",
        explanation_en="Cell differentiation reflects selective gene expression: DNA remains constant while mRNA/protein profiles diverge.",
        steps_zh=(
            "第1步（明实质）：细胞分化实质是基因的选择性表达（核 DNA 不变）。",
            "第2步（分基因型）：管家基因维持基本生命活动均表达；奢侈基因决定专一功能。",
            "第3步（判终身性）：细胞分化发生在整个生命进程中，胚胎期最旺盛。",
        ),
    )


def _hb_u05_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n2 = rng.choice([4, 8, 12, 16])
    if unseen:
        return kc_spec(
            stem_zh=f"某二倍体生物（$2n={n2}$）基因型为 $AaBb$（两对基因位于两对同源染色体上）。若一个初级精母细胞减数分裂产生了一个基因型为 $AB$ 的精细胞（无互换），由减 I 后期同源分离+非同源自由组合及减 II 后期着丝粒分裂推知，同时产生的另外 3 个精细胞基因型是：",
            stem_en=f"In a diploid $AaBb$ ($2n={n2}$, independent assortment, no crossover), one primary spermatocyte yields an $AB$ spermatid. The other 3 spermatids are:",
            correct_zh="1 个 $AB$、2 个 $ab$",
            correct_en="1 $AB$, 2 $ab$",
            distractors_zh=[
                "$Ab$、$aB$、$ab$ 各 1 个",
                "$Aa$、$Bb$、$ab$ 各 1 个",
                "3 个均为 $AB$",
            ],
            distractors_en=[
                "1 $Ab$, 1 $aB$, 1 $ab$",
                "1 $Aa$, 1 $Bb$, 1 $ab$",
                "3 $AB$",
            ],
            misc_codes=("hb_mitosis_meiosis_count", "hb_synapsis_crossover_err", "hb_meiosis_non_disjunct"),
            explanation_zh="无互换时，一个初级精母细胞经减 I 同源分离、非同源自由组合形成 2 种次级精母细胞（$AABB$ 与 $aabb$），再经减 II 着丝粒分裂产生 4 个共 2 种精细胞：$AB, AB, ab, ab$。",
            explanation_en="Without crossover, MI yields two complementary secondary spermatocytes ($AABB$ & $aabb$), and MII splits sister chromatids into $AB, AB, ab, ab$.",
            steps_zh=(
                "第1步（定减 I 结局）：同源染色体分离+非同源自由组合→产生 2 种互补次级精母细胞。",
                "第2步（定减 II 结局）：着丝粒分裂、姐妹染色单体分开→同一极产 2 个完全相同精细胞。",
                "第3步（汇总 4 子细胞）：必为两两相同的 2 种（AB, AB, ab, ab）。",
            ),
        )
    return kc_spec(
        stem_zh=f"某二倍体动物体细胞染色体数为 $2n={n2}$，对比其减数第一次分裂后期（减 I 后）与减数第二次分裂后期（减 II 后）核心染色体行为及着丝粒状态，正确的是：",
        stem_en=f"In a diploid animal ($2n={n2}$), compare chromosome behavior and centromere state between Meiosis I anaphase and Meiosis II anaphase:",
        correct_zh=f"减 I 后期同源染色体分离+非同源自由组合；减 II 后期着丝粒分裂、姐妹单体分离",
        correct_en=f"MI anaphase separates homologs with intact centromeres; MII anaphase splits centromeres",
        distractors_zh=[
            f"减 I 后期着丝粒分裂使染色体加倍至 ${2 * n2}$；减 II 后期同源染色体分离",
            f"减 I 后期非同源染色体自由组合的同时着丝粒分裂；减 II 后期染色体为 ${n2 // 2}$",
            f"减 I 后期与减 II 后期细胞中均含有 ${n2 // 2}$ 对同源染色体",
        ],
        distractors_en=[
            f"MI splits centromeres to ${2 * n2}$; MII separates homologs",
            f"MI splits centromeres during assortment; MII has ${n2 // 2}$ chromosomes",
            f"Both MI and MII anaphase retain ${n2 // 2}$ homologous pairs",
        ],
        misc_codes=("hb_mitosis_meiosis_count", "hb_synapsis_crossover_err", "hb_meiosis_non_disjunct"),
        explanation_zh=f"减 I 后期同源染色体分离同时非同源自由组合，着丝粒不分裂（染色体 ${n2}$ 条）；减 II 后期已无同源染色体，着丝粒分裂使染色体短暂恢复为 ${n2}$ 条。",
        explanation_en=f"Anaphase I separates homologs (centromeres intact, ${n2}$ chromosomes); Anaphase II splits centromeres (no homologs, ${n2}$ chromosomes).",
        steps_zh=(
            "第1步（定减 I 后核心）：同源分离 + 非同源自由组合，着丝粒不裂。",
            "第2步（定减 II 后核心）：无同源染色体，着丝粒分裂致姐妹单体分开。",
            f"第3步（比对染色体数）：减 I 后与减 II 后染色体数均为 2n = {n2}。",
        ),
    )


def _hb_u05_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    two_n = rng.choice([8, 12, 16, 24])
    if unseen:
        # Compare Mitosis anaphase vs Meiosis I anaphase vs Meiosis II anaphase
        m_ana = solve_division_counts(two_n, "mitosis", "anaphase")
        mi_ana = solve_division_counts(two_n, "meiosis_I", "anaphase")
        mii_ana = solve_division_counts(two_n, "meiosis_II", "anaphase")
        return kc_spec(
            stem_zh=f"某二倍体动物体细胞 $2n = {two_n}$。分别处于有丝分裂后期、减数第一次分裂后期与减数第二次分裂后期的单个细胞内，同源染色体对数及染色体组数依次为：",
            stem_en=f"For $2n = {two_n}$, find homologous chromosome pairs in mitosis anaphase, meiosis I anaphase, and meiosis II anaphase:",
            correct_zh=f"同源对数 ${m_ana['homolog_pairs']}$、${mi_ana['homolog_pairs']}$、${mii_ana['homolog_pairs']}$",
            correct_en=f"Homologous pairs ${m_ana['homolog_pairs']}$, ${mi_ana['homolog_pairs']}$, ${mii_ana['homolog_pairs']}$",
            distractors_zh=[
                f"同源对数 ${two_n // 2}$、${two_n // 2}$、${two_n // 2}$",
                f"同源对数 ${two_n}$、${two_n // 2}$、$0$",
                f"同源对数 ${two_n // 2}$、$0$、$0$",
            ],
            distractors_en=[
                f"Pairs ${two_n // 2}$, ${two_n // 2}$, ${two_n // 2}$",
                f"Pairs ${two_n}$, ${two_n // 2}$, $0$",
                f"Pairs ${two_n // 2}$, $0$, $0$",
            ],
            misc_codes=("hb_mitosis_meiosis_count", "hb_dna_per_chrom_ratio_curve", "hb_synapsis_crossover_err"),
            explanation_zh=f"有丝后期着丝粒分裂含 ${two_n}$ 对同源（$4$ 组）；减 I 后期含 ${two_n // 2}$ 对同源（$2$ 组）；减 II 后期无同源（$0$ 对），但着丝粒分裂使染色体组数仍为 $2$ 组。",
            explanation_en=f"Mitotic anaphase has ${m_ana['homolog_pairs']}$ pairs (4 sets); MI anaphase has ${mi_ana['homolog_pairs']}$ pairs (2 sets); MII anaphase has 0 pairs (2 sets).",
            steps_zh=(
                f"第1步（算有丝后期）：染色体 {2 * two_n} 条 = {two_n} 对同源 = 4 个染色体组。",
                f"第2步（算减 I 后期）：同源尚未分开移入子细胞，仍 {two_n // 2} 对同源、2 个染色体组。",
                "第3步（算减 II 后期）：已无同源 (0 对)，着丝粒分裂使染色体组暂恢复 2 组。",
            ),
        )
    div_type, div_zh, stage, st_zh = rng.choice([
        ("meiosis_I", "减数第一次分裂", "metaphase", "中期"),
        ("meiosis_II", "减数第二次分裂", "metaphase", "中期"),
        ("mitosis", "有丝分裂", "anaphase", "后期"),
        ("meiosis_II", "减数第二次分裂", "anaphase", "后期"),
    ])
    counts = solve_division_counts(two_n, div_type, stage)
    c, cm, d = counts["chromosomes"], counts["chromatids"], counts["nuclear_dna"]
    return kc_spec(
        stem_zh=f"某二倍体生物体细胞染色体数为 $2n = {two_n}$。处于「{div_zh}{st_zh}」的细胞内，染色体数、染色单体数与核 DNA 分子数依次为：",
        stem_en=f"In a diploid ($2n = {two_n}$), find chromosomes, chromatids, and nuclear DNA molecules during {div_type} {stage}:",
        correct_zh=f"染色体 ${c}$、染色单体 ${cm}$、核 DNA ${d}$",
        correct_en=f"${c}$ chromosomes, ${cm}$ chromatids, ${d}$ nuclear DNA",
        distractors_zh=[
            f"染色体 ${c * 2 if c < two_n else two_n // 2}$、染色单体 ${cm}$、核 DNA ${d}$",
            f"染色体 ${c}$、染色单体 ${d if cm == 0 else 0}$、核 DNA ${d}$",
            f"染色体 ${c}$、染色单体 ${cm}$、核 DNA ${d * 2}$",
        ],
        distractors_en=[
            f"${c * 2 if c < two_n else two_n // 2}$ chromosomes, ${cm}$ chromatids, ${d}$ DNA",
            f"${c}$ chromosomes, ${d if cm == 0 else 0}$ chromatids, ${d}$ DNA",
            f"${c}$ chromosomes, ${cm}$ chromatids, ${d * 2}$ DNA",
        ],
        misc_codes=("hb_mitosis_meiosis_count", "hb_dna_per_chrom_ratio_curve", "hb_synapsis_crossover_err"),
        explanation_zh=f"在{div_zh}{st_zh}，以着丝粒数定染色体数为 ${c}$，染色单体数为 ${cm}$，核 DNA 分子数为 ${d}$。",
        explanation_en=f"At {div_type} {stage} for $2n={two_n}$, counts are {c} chromosomes, {cm} chromatids, and {d} DNA molecules.",
        steps_zh=(
            f"第1步（数着丝粒定染色体）：{div_zh}{st_zh}染色体数 = {c}。",
            f"第2步（看单体是否分开）：染色单体数 = {cm}。",
            f"第3步（核算核 DNA）：核 DNA 分子数 = {d}。",
        ),
    )


def _hb_u06_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        plant, advantage = rng.choice([
            ("玉米（雌雄同株异花单性花）", "雌花本身无雄蕊故可省去去雄步骤，但雌花套袋与授粉后再套袋均不可省"),
            ("水稻（两性花自花传粉）", "与豌豆同样需在花蕾期去雄并两次套袋防外来花粉干扰"),
        ])
        return kc_spec(
            stem_zh=f"若改用「{plant}」替代豌豆进行人工异花传粉杂交实验，与豌豆操作流程对比，关于去雄与套袋的正确判断是：",
            stem_en=f"When crossing '{plant}' instead of peas via artificial cross-pollination, which step adjustment is accurate?",
            correct_zh=advantage,
            correct_en="Adjust emasculation only if unisexual; pre- and post-pollination bagging remain mandatory",
            distractors_zh=[
                "玉米和水稻均为单性花，因此两次套袋都可以完全省略",
                "须同时对父本和母本进行去雄后再套袋隔离",
                "只需在人工授粉后套袋一次，去雄后无需套袋",
            ],
            distractors_en=[
                "Both bagging steps can be omitted completely",
                "Both male and female parents must be emasculated",
                "Bagging is needed only after pollination",
            ],
            misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_control_var_multi_change", "hb_segregation_gamete_vs_zygote"),
            explanation_zh="人工异花传粉去雄仅针对两性花母本；无论单性还是两性花，为防止风媒或虫媒外来花粉干扰，授粉前与授粉后均必须套袋。",
            explanation_en="Bagging before and after pollination blocks stray pollen regardless of whether emasculation is needed.",
            steps_zh=(
                "第1步（查花型）：两性花母本需去雄，单性雌花无雄蕊可免去雄。",
                "第2步（查两次套袋）：授粉前套袋防自花/外来花粉，授粉后套袋防外来花粉。",
                "第3步（定唯一目标）：确保受精卵全部来自目标父本花粉。",
            ),
        )
    trait_a, trait_b = rng.choice([("纯合高茎（母本）", "纯合矮茎（父本）"), ("纯合紫花（母本）", "纯合白花（父本）")])
    return kc_spec(
        stem_zh=f"欲用豌豆{trait_a}与{trait_b}进行人工异花传粉实验（利用豌豆闭花受粉纯合优势），正确的“去雄→套袋→授粉→再套袋”操作规范是：",
        stem_en=f"To cross pea {trait_a} with {trait_b} manually, which emasculation and bagging procedure prevents selfing and stray pollen?",
        correct_zh="花蕾期（未开花前）对母本去雄→套袋→成熟后采集父本花粉授粉→再套袋防外来花粉干扰",
        correct_en="Emasculate female at bud stage -> bag -> pollinate -> re-bag to block foreign pollen",
        distractors_zh=[
            "盛花期花瓣打开后对母本去雄，授粉后套袋一次即可",
            "花蕾期同时对父本和母本去雄后套袋隔离",
            "豌豆在自然状态下常发生杂交，因此可省去去雄后套袋步骤",
        ],
        distractors_en=[
            "Emasculate at full bloom and bag only after pollination",
            "Emasculate both parents at the bud stage",
            "Skip initial bagging because peas naturally outcross",
        ],
        misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_control_var_multi_change", "hb_segregation_gamete_vs_zygote"),
        explanation_zh="豌豆为闭花受粉植物，自然状态下一般为纯种；人工杂交必须在花粉未散落的花蕾期对母本去雄，并在去雄后与授粉后各套袋一次防止外来花粉干扰。",
        explanation_en="Peas self-pollinate before opening; emasculate the female bud early and bag both before and after pollination.",
        steps_zh=(
            "第1步（定去雄对象与时期）：花蕾期对母本去雄（防闭花自花受粉）。",
            "第2步（明两次套袋目的）：均用于隔离外来无关花粉干扰。",
            "第3步（串四步铁序）：去雄→套袋→人工授粉→再套袋。",
        ),
    )


def _hb_u06_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice([
            ("摩尔根假设白眼基因只位于 X 染色体上、Y 上无等位基因", "提出假说"),
            ("孟德尔根据 F1 产相等 D/d 配子，纸面预测测交后代应为 1:1", "演绎推理"),
        ])
        return kc_spec(
            stem_zh=f"在遗传学经典假说-演绎法实践中，科学家陈述：「{case[0]}」。若某同学把这步归类为「实验验证」，请给出准确的界定与更正理由：",
            stem_en=f"In the hypothetico-deductive method, a student labeled '{case[0]}' as 'experimental testing'. Correct classification:",
            correct_zh=f"实为「{case[1]}」；实验验证必须真正下田杂交并统计实测子代性状比",
            correct_en=f"It is '{case[1]}'; experimental testing requires conducting the actual cross and counting progeny",
            distractors_zh=[
                "归类正确，凡涉及具体基因型或预期比例的表述皆属实验验证",
                "实为「观察现象」，因这是对亲本表现型的直接描述",
                "归类为「统计规律归纳」，因类比推理得出的结论具有必然性",
            ],
            distractors_en=[
                "Correctly classified as experimental testing",
                "It is pure observation of parental phenotypes",
                "It is analogical reasoning with logical certainty",
            ],
            misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_exp_conclusion_overreach", "hb_concept_wording_causal_gap"),
            explanation_zh="提出假说是针对现象做出机制假设；演绎推理是由假说在纸面逻辑推导出可检验的测交预期结果；真正实施测交实验并统计实测数据才是实验验证。",
            explanation_en="Formulating mechanisms is hypothesis; predicting testcross outcomes on paper is deduction; running the cross is testing.",
            steps_zh=(
                "第1步（分清纸面 vs 田间）：纸面推导预期比属演绎推理，下地实验才属验证。",
                "第2步（定位题干语句）：判断其属于假说还是逻辑演绎预期。",
                "第3步（排除错类）：严格按四步边界界定。",
            ),
        )
    stmt, stage = rng.choice([
        ("若 F1(Dd) 产生数量相等的 D 和 d 两种配子，则与矮茎 dd 测交后代理论上应为 1:1", "演绎推理"),
        ("孟德尔真正实施 F1 与矮茎测交实验，实测统计出高茎 87 株、矮茎 79 株（约 1:1）", "实验验证"),
        ("孟德尔假定生物性状由成对遗传因子控制，形成配子时成对因子彼此分离", "提出假说"),
    ])
    return kc_spec(
        stem_zh=f"按照假说-演绎法「观察现象→提出假说→测交演绎推理→测交实验验证」四步界定，孟德尔研究中的操作「{stmt}」精准归属于：",
        stem_en=f"Under Mendel's 4-step hypothetico-deductive method, '{stmt}' belongs to:",
        correct_zh=f"{stage}",
        correct_en=f"{stage}",
        distractors_zh=[
            f"{'实验验证' if stage != '实验验证' else '演绎推理'}",
            f"{'提出假说' if stage != '提出假说' else '观察现象'}",
            "类比推理",
        ],
        distractors_en=[
            f"{'Experimental testing' if stage != '实验验证' else 'Deduction'}",
            f"{'Hypothesis' if stage != '提出假说' else 'Observation'}",
            "Analogical reasoning needing no experiment",
        ],
        misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_exp_conclusion_overreach", "hb_segregation_gamete_vs_zygote"),
        explanation_zh=f"「{stmt}」属于{stage}阶段；测交选择隐性纯合 dd 只产生隐性 d 配子，使子代表型比直接反映待测 F1 的配子种类与比例。",
        explanation_en=f"'{stmt}' is {stage}; a testcross with homozygous recessive dd exposes F1 gamete ratios directly.",
        steps_zh=(
            "第1步（回溯四步链）：观察现象→提出假说→演绎推理→实验验证。",
            f"第2步（对号题干事件）：判定该句对应「{stage}」。",
            "第3步（明测交原理）：隐性纯合 dd 只产一种 d 配子不掩盖待测配子。",
        ),
    )


def _hb_u06_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice(["紫茉莉叶绿体花斑遗传", "人类线粒体遗传病母亲传给全部子女", "大肠杆菌质粒抗药基因传递"])
        return kc_spec(
            stem_zh=f"已知「{case}」在世代传递中子代并不呈现孟德尔分离比。从分离定律适用前提与细胞学实质出发，其根本原因在于：",
            stem_en=f"'{case}' does not obey Mendel's Law of Segregation because:",
            correct_zh="不满足「真核生物有性生殖的细胞核基因」前提，基因不位于染色体上，减 I 后期不随同源染色体分离",
            correct_en="It violates the eukaryotic sexual nuclear-gene requirement; genes are not on chromosomes separating in anaphase I",
            distractors_zh=[
                "受精作用时雌雄配子未能随机结合导致分离定律失效",
                "细胞质基因也在减数第一次分裂后期随同源染色体精确均分",
                "大肠杆菌进行减数分裂时等位基因未分离而是自由组合",
            ],
            distractors_en=[
                "Random fertilization failed during syngamy",
                "Cytoplasmic genes segregate equally on homologous chromosomes in MI",
                "Prokaryotes undergo meiosis without allele segregation",
            ],
            misc_codes=("hb_segregation_gamete_vs_zygote", "hb_fertilization_recomb_miscon", "hb_prokaryote_virus_mix"),
            explanation_zh="基因分离定律发生在减数第一次分裂后期（等位基因随同源染色体分离），仅适用于进行有性生殖的真核生物细胞核基因。",
            explanation_en="Segregation occurs at anaphase I when homologs part, applying strictly to nuclear genes in sexually reproducing eukaryotes.",
            steps_zh=(
                "第1步（定细胞学实质）：减 I 后期等位基因随同源染色体分开而分离。",
                "第2步（核对三大前提）：真核生物 + 有性生殖 + 细胞核基因。",
                "第3步（判反例归因）：胞质基因/原核/无性生殖均不位于核染色体行减数分裂。",
            ),
        )
    ex_valid = rng.choice(["杂合高茎豌豆（Dd）自交", "杂合红眼果蝇（X^WX^w）测交"])
    return kc_spec(
        stem_zh=f"下列关于基因分离定律细胞学实质与适用前提的判断，能严格遵循该定律的现象（如{ex_valid}）对应的时间与前提是：",
        stem_en=f"When does the Law of Segregation occur cytologically (e.g. in {ex_valid}), and what are its preconditions?",
        correct_zh="减数第一次分裂后期等位基因随同源染色体分开而分离；适用于真核有性生殖细胞核基因",
        correct_en="Anaphase I separation of alleles on homologous chromosomes; nuclear genes in sexual eukaryotes",
        distractors_zh=[
            "受精作用时含 D 与 d 的配子随机结合产生 1:2:1 基因型比，即分离定律实质",
            "有丝分裂后期着丝粒分裂使姐妹染色单体上的基因分离，遵循分离定律",
            "减数第二次分裂后期同源染色体分离，适用于一切原核与真核生物",
        ],
        distractors_en=[
            "Random gamete fusion at fertilization is the essence of segregation",
            "Sister chromatid splitting in mitotic anaphase obeys Mendel's Law",
            "Homologs separate in anaphase II across all prokaryotes and eukaryotes",
        ],
        misc_codes=("hb_segregation_gamete_vs_zygote", "hb_fertilization_recomb_miscon", "hb_mitosis_meiosis_count"),
        explanation_zh="分离定律的实质是在减数第一次分裂后期等位基因随同源染色体分离而进入不同配子，前提为真核生物、有性生殖、细胞核基因（含细胞质基因或原核生物均不遵循）。",
        explanation_en="Alleles on homologous chromosomes segregate during Meiosis I anaphase in sexually reproducing eukaryotes.",
        steps_zh=(
            "第1步（抓实质时期）：减数第一次分裂后期，同源染色体分开。",
            "第2步（划三项前提）：真核生物、有性生殖、细胞核染色体基因。",
            "第3步（除受精/有丝陷阱）：受精配子随机结合与有丝分裂均非分离定律实质。",
        ),
    )


def _hb_u06_t02_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        animal, dom_t, rec_t = rng.choice([("卷毛公羊", "卷毛", "直毛"), ("黑毛公牛", "黑毛", "褐毛")])
        return kc_spec(
            stem_zh=f"牧场中有一只显性{animal}（基因型 $B\\_$），仅让它与 $1$ 只隐性{rec_t}母畜交配，产下 $1$ 只{dom_t}后代。牧场主据此断言该公畜必为纯合子 $BB$。对该设计及结论评估正确的是：",
            stem_en=f"A dominant {animal} ($B\\_$) mates with 1 recessive {rec_t} female and yields 1 {dom_t} offspring. Assessing the owner's claim that it is $BB$:",
            correct_zh=f"结论不可靠，因子代样本量过小；应让该{animal}与多只隐性{rec_t}母畜测交以消除偶然性",
            correct_en=f"Unreliable due to tiny sample size; testcross with multiple recessive {rec_t} females",
            distractors_zh=[
                "结论可靠，只要出现 1 个显性后代即可 100% 证明为纯合子 $BB$",
                f"动物最简便鉴定方法应改用该{animal}直接自交",
                f"应让该{animal}与纯合显性母畜交配一次即可鉴定纯杂合",
            ],
            distractors_en=[
                "Reliable: one dominant offspring proves $BB$",
                "Animal should be self-crossed instead",
                "Cross with a homozygous dominant female instead",
            ],
            misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_exp_conclusion_overreach", "hb_blank_vs_mutual_control_err"),
            explanation_zh="动物无法自交，鉴定纯杂合应首选测交；但单胎动物只生 1 只时 $Bb\\times bb$ 也有 $1/2$ 概率出显性，必须与多只隐性纯合异性交配获得足够大子代样本量。",
            explanation_en="Animals require testcrosses with multiple recessive mates so statistical sample size is large enough to catch $Bb$.",
            steps_zh=(
                "第1步（选动物方法）：动物不能自交，用隐性纯合异性测交。",
                "第2步（防小样本陷阱）：Bb × bb 单胎有 1/2 概率呈现显性，1 只子代不能定纯合。",
                "第3步（定改进方案）：与多只隐性纯合母畜测交观察足够多后代。",
            ),
        )
    plant, dom_t, rec_t = rng.choice([("高茎豌豆", "高茎", "矮茎"), ("抗病水稻", "抗病", "感病")])
    return kc_spec(
        stem_zh=f"已知{plant}的{dom_t}（$D$）对{rec_t}（$d$）为显性。在生产实践中，分别判断未知性状显隐性与鉴定一株{dom_t}植株（$D\\_$）纯杂合最简便可靠的方法是：",
        stem_en=f"For self-pollinating {plant} ({dom_t} $D$ dominant over {rec_t} $d$), best methods to determine dominance and test purity of a {dom_t} plant:",
        correct_zh=f"具相对性状纯合杂交（或杂合自交性状分离）判显隐性；植物用自交鉴定纯杂合",
        correct_en="Cross pure contrasting lines for dominance; self-pollinate plant to test purity",
        distractors_zh=[
            f"植物必须人工去雄后与{rec_t}测交才最简便，植物不能用自交鉴定纯杂合",
            f"让两株{dom_t}植株杂交，若后代全{dom_t}则两亲本必全为纯合子",
            "动物鉴定显性个体纯杂合最简便方法也是让其直接自交",
        ],
        distractors_en=[
            "Plants must be manually emasculated and testcrossed; selfing cannot test purity",
            "Crossing two dominant plants with all-dominant progeny proves both are homozygous",
            "Animals are also best tested by selfing",
        ],
        misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_blank_vs_mutual_control_err", "hb_exp_conclusion_overreach"),
        explanation_zh="判断显隐性可用具有相对性状的纯合亲本杂交（子一代表现的性状为显性）或自交看性状分离；鉴定植物显性个体纯杂合首选自交（省去人工去雄套袋），动物首选测交。",
        explanation_en="Selfing is simplest for self-fertile plants (segregation reveals $Dd$), whereas animals require testcrosses.",
        steps_zh=(
            "第1步（定显隐判据）：纯合亲本杂交只显一性（显性）或自交性状分离（新现为隐）。",
            "第2步（分动植物鉴定法）：可自花传粉植物首选自交；动物首选测交。",
            "第3步（推双向预期）：自交全显性→纯合 DD；出现隐性→杂合 Dd。",
        ),
    )


def _hb_u06_t03_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    p_aa, p_het = rng.choice([
        (Fraction(1, 3), Fraction(2, 3)),
        (Fraction(1, 4), Fraction(3, 4)),
        (Fraction(1, 2), Fraction(1, 2)),
        (Fraction(2, 5), Fraction(3, 5)),
    ])
    pop = {"AA": p_aa, "Aa": p_het}
    self_dist, rand_dist = solve_selfing_vs_random(pop)
    if unseen:
        # Compare selfing vs random difference (self_aa - rand_aa)
        diff = self_dist["aa"] - rand_dist["aa"]
        u_distractors: list[Fraction] = []
        for cand in (self_dist["aa"], rand_dist["aa"], p_het, Fraction(1, 3), Fraction(0)):
            if cand != diff and cand not in u_distractors:
                u_distractors.append(cand)
            if len(u_distractors) == 3:
                break
        return kc_spec(
            stem_zh=f"某可自花传粉植物显性群体中，纯合子 $AA$ 占 ${fmt_frac(p_aa)}$，杂合子 $Aa$ 占 ${fmt_frac(p_het)}$。若农民误以为该植物按自由交配繁殖一代，与实际全部自交繁殖一代相比，子代中隐性纯合子 $aa$ 占比的差值（自交减去自由交配）为：",
            stem_en=f"A dominant plant population has ${fmt_frac(p_aa)}\\,AA$ and ${fmt_frac(p_het)}\\,Aa$. Find the difference in $aa$ offspring fraction (selfing minus random mating):",
            correct_zh=f"${fmt_frac(diff)}$",
            correct_en=f"${fmt_frac(diff)}$",
            distractors_zh=[f"${fmt_frac(x)}$" for x in u_distractors],
            distractors_en=[f"${fmt_frac(x)}$" for x in u_distractors],
            misc_codes=("hb_selfing_vs_random", "hb_hw_carrier_denom", "hb_lethal_not_renorm"),
            explanation_zh=f"自交得 $aa = {fmt_frac(p_het)}\\times\\frac{{1}}{{4}} = {fmt_frac(self_dist['aa'])}$；自由交配 $q(a)={fmt_frac(p_het * Fraction(1, 2))}$，$aa = q^2 = {fmt_frac(rand_dist['aa'])}$；差值 $= {fmt_frac(self_dist['aa'])} - {fmt_frac(rand_dist['aa'])} = {fmt_frac(diff)}$。",
            explanation_en=f"Selfing $aa = {fmt_frac(self_dist['aa'])}$ vs random $aa = {fmt_frac(rand_dist['aa'])}$; difference $= {fmt_frac(diff)}$.",
            steps_zh=(
                f"第1步（算自交 aa）：仅 Aa 自交产 1/4 aa，得 {fmt_frac(self_dist['aa'])}。",
                f"第2步（算自由交配 aa）：先求配子 q(a) = {fmt_frac(p_het * Fraction(1, 2))}，平方 q^2 = {fmt_frac(rand_dist['aa'])}。",
                f"第3步（求差值）：{fmt_frac(self_dist['aa'])} - {fmt_frac(rand_dist['aa'])} = {fmt_frac(diff)}。",
            ),
        )
    ask_random = rng.choice([True, False])
    mode_zh = "自由交配（随机传粉）" if ask_random else "全部自交"
    mode_en = "random mating" if ask_random else "selfing"
    ans = rand_dist["aa"] if ask_random else self_dist["aa"]
    other = self_dist["aa"] if ask_random else rand_dist["aa"]
    q_freq = p_het * Fraction(1, 2)
    cand_distractors: list[Fraction] = []
    for cand in (other, q_freq, Fraction(1, 4), Fraction(1, 3), p_het, 1 - ans):
        if cand != ans and cand not in cand_distractors:
            cand_distractors.append(cand)
        if len(cand_distractors) == 3:
            break
    return kc_spec(
        stem_zh=f"某植物种群中 $AA$ 占 ${fmt_frac(p_aa)}$、$Aa$ 占 ${fmt_frac(p_het)}$（无 $aa$）。让该群体进行{mode_zh}，子代中隐性纯合子 $aa$ 所占的精确比例为：",
        stem_en=f"A plant population has ${fmt_frac(p_aa)}\\,AA$ and ${fmt_frac(p_het)}\\,Aa$. Under {mode_en}, exact fraction of $aa$ offspring:",
        correct_zh=f"${fmt_frac(ans)}$",
        correct_en=f"${fmt_frac(ans)}$",
        distractors_zh=[f"${fmt_frac(x)}$" for x in cand_distractors],
        distractors_en=[f"${fmt_frac(x)}$" for x in cand_distractors],
        misc_codes=("hb_selfing_vs_random", "hb_hw_carrier_denom", "hb_lethal_not_renorm"),
        explanation_zh=f"自交时 $aa = {fmt_frac(p_het)}\\times\\frac{{1}}{{4}} = {fmt_frac(self_dist['aa'])}$；自由交配先求配子频率 $q(a) = {fmt_frac(q_freq)}$，再得 $aa = q^2 = {fmt_frac(rand_dist['aa'])}$。",
        explanation_en=f"Selfing gives ${fmt_frac(self_dist['aa'])}$ while random mating ($q={fmt_frac(q_freq)}$) gives $q^2 = {fmt_frac(rand_dist['aa'])}$.",
        steps_zh=(
            "第1步（定交配规则）：自交按基因型加权汇总；自由交配先求配子频率再展开 (p+q)^2。",
            f"第2步（代入计算）：q(a) = {fmt_frac(q_freq)}；Aa 自交出 1/4 aa。",
            f"第3步（得精确分数）：{mode_zh}子代 aa = {fmt_frac(ans)}。",
        ),
    )


def _hb_u06_t03_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n_gen = rng.choice([2, 3, 4, 5])
    # Exact recurrence for continuous selfing of Aa with aa culled every generation:
    # After F_n culling: Aa = 2 / (2^n + 1), AA = (2^n - 1) / (2^n + 1)
    # Before F_n culling (i.e. offspring of F_{n-1} survivors):
    # F_{n-1} survivors had Aa = 2/(2^{n-1}+1), AA = (2^{n-1}-1)/(2^{n-1}+1).
    # Unculled aa in F_n = (1/4) * 2/(2^{n-1}+1) = 1 / (2^n + 2)
    het_after = Fraction(2, (2 ** n_gen) + 1)
    aa_before = Fraction(1, (2 ** n_gen) + 2)
    het_no_cull = Fraction(1, 2 ** n_gen)
    if unseen:
        return kc_spec(
            stem_zh=f"以杂合子 $Aa$ 为亲本每代连续自交并淘汰所有隐性纯合子 $aa$。求第 ${n_gen}$ 代（$F_{{{n_gen}}}$）淘汰 $aa$ 之前，所有后代中刚刚新分离出的隐性纯合子 $aa$ 占比为：",
            stem_en=f"Starting from $Aa$, selfing each generation while culling all $aa$ after scoring. Before culling in $F_{{{n_gen}}}$, what fraction of $F_{{{n_gen}}}$ progeny are $aa$?",
            correct_zh=f"${fmt_frac(aa_before)}$",
            correct_en=f"${fmt_frac(aa_before)}$",
            distractors_zh=[
                f"${fmt_frac(het_after)}$",
                f"${fmt_frac(Fraction(1, 4))}$",
                f"${fmt_frac(Fraction(1, 2 ** (n_gen + 1)))}$",
            ],
            distractors_en=[
                f"${fmt_frac(het_after)}$",
                f"${fmt_frac(Fraction(1, 4))}$",
                f"${fmt_frac(Fraction(1, 2 ** (n_gen + 1)))}$",
            ],
            misc_codes=("hb_selfing_vs_random", "hb_lethal_not_renorm", "hb_hw_carrier_denom"),
            explanation_zh=f"$F_{{{n_gen - 1}}}$ 淘汰后存活 $Aa = \\frac{{2}}{{2^{{{n_gen - 1}}}+1}}$，各自自交产 $1/4\\,aa$，故 $F_{{{n_gen}}}$ 淘汰前 $aa = \\frac{{1}}{{4}}\\times\\frac{{2}}{{2^{{{n_gen - 1}}}+1}} = \\frac{{1}}{{2^{{{n_gen}}}+2}} = {fmt_frac(aa_before)}$。",
            explanation_en=f"$F_{{{n_gen - 1}}}$ survivors have $Aa = 2/(2^{{{n_gen - 1}}}+1)$, yielding $(1/4)Aa = {fmt_frac(aa_before)}$ $aa$ in $F_{{{n_gen}}}$.",
            steps_zh=(
                f"第1步（求上代存活 Aa）：F_{n_gen - 1} 淘汰后 Aa = 2/(2^{n_gen - 1} + 1)。",
                "第2步（自交生 aa）：仅 Aa 自交产生 1/4 的 aa。",
                f"第3步（化简最简分数）：(1/4) × [2/(2^{n_gen - 1} + 1)] = {fmt_frac(aa_before)}。",
            ),
        )
    return kc_spec(
        stem_zh=f"以基因型为 $Aa$ 的豌豆作为亲代，每代均连续自交并在结实后淘汰所有隐性纯合子 $aa$。求自交至第 ${n_gen}$ 代（$F_{{{n_gen}}}$）淘汰 $aa$ 后，存活显性植株中杂合子 $Aa$ 的精确比例：",
        stem_en=f"Pea $Aa$ is continuously selfed with all $aa$ culled every generation. In surviving $F_{{{n_gen}}}$ plants, exact fraction of $Aa$:",
        correct_zh=f"${fmt_frac(het_after)}$",
        correct_en=f"${fmt_frac(het_after)}$",
        distractors_zh=[
            f"${fmt_frac(het_no_cull)}$",
            f"${fmt_frac(aa_before)}$",
            f"${fmt_frac(Fraction(1, (2 ** n_gen) + 1))}$",
        ],
        distractors_en=[
            f"${fmt_frac(het_no_cull)}$",
            f"${fmt_frac(aa_before)}$",
            f"${fmt_frac(Fraction(1, (2 ** n_gen) + 1))}$",
        ],
        misc_codes=("hb_selfing_vs_random", "hb_lethal_not_renorm", "hb_hw_carrier_denom"),
        explanation_zh=f"连续自交逐代淘汰 $aa$ 时，每一代剔除 $aa$ 后必须以存活份数重新归一化，通项 $F_n$ 存活杂合子 $Aa = \\frac{{2}}{{2^n + 1}} = \\frac{{2}}{{{2 ** n_gen}+1}} = {fmt_frac(het_after)}$。",
        explanation_en=f"Sequential culling and renormalization yields $Aa = 2/(2^n+1) = {fmt_frac(het_after)}$ in surviving $F_{{{n_gen}}}$.",
        steps_zh=(
            "第1步（明归一化递推）：每代淘汰 aa 后，重算存活 AA:Aa 为新亲本自交。",
            f"第2步（代入通项验证）：F_{n_gen} 淘汰后 Aa = 2 / (2^{n_gen} + 1)。",
            f"第3步（化简输出）：得最简分数 {fmt_frac(het_after)}。",
        ),
    )


def _hb_u06_t05_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    f2_ratio, trait_zh, trait_en = rng.choice([
        ((9, 6, 1), "紫花 : 红花 : 白花", "purple : red : white"),
        ((9, 7), "紫花 : 白花", "purple : white"),
        ((12, 3, 1), "白果 : 黄果 : 绿果", "white : yellow : green"),
        ((15, 1), "有芒 : 无芒", "awned : awnless"),
        ((9, 3, 4), "黑毛 : 褐毛 : 白毛", "black : brown : white"),
    ])
    res = solve_epistasis_testcross(f2_ratio)
    tc_str = res["testcross_ratio"]
    f2_str = ":".join(str(x) for x in f2_ratio)
    if unseen:
        # Reverse inference: given testcross ratio, infer F2 ratio and true-breeding fraction in F2
        return kc_spec(
            stem_zh=f"某两对独立遗传基因控制{trait_zh}，双杂合 $AaBb$ 测交（$\\times aabb$）后代呈现 ${tc_str}$ 的分离比。请逆向推导 $AaBb$ 自交 $F_2$ 的表型分离比及 $F_2$ 中纯合子总占比：",
            stem_en=f"Testcrossing $AaBb \\times aabb$ for {trait_en} yields ${tc_str}$. Infer the $F_2$ selfing ratio and total homozygote fraction in $F_2$:",
            correct_zh=f"$F_2$ 为 ${f2_str}$；$F_2$ 纯合子总占 $\\frac{{1}}{{4}}$",
            correct_en=f"$F_2$ ratio ${f2_str}$; total homozygotes $\\frac{{1}}{{4}}$",
            distractors_zh=[
                "$F_2$ 为 $9:3:3:1$；$F_2$ 纯合子总占 $\\frac{1}{4}$",
                f"$F_2$ 为 ${f2_str}$；$F_2$ 纯合子总占 $\\frac{{1}}{{16}}$",
                f"$F_2$ 为 ${tc_str}$；$F_2$ 纯合子总占 $\\frac{{1}}{{2}}$",
            ],
            distractors_en=[
                "$F_2$ is $9:3:3:1$; homozygotes $\\frac{1}{4}$",
                f"$F_2$ is ${f2_str}$; homozygotes $\\frac{{1}}{{16}}$",
                f"$F_2$ is ${tc_str}$; homozygotes $\\frac{{1}}{{2}}$",
            ],
            misc_codes=("hb_epistasis_9331_testcross_err", "hb_two_trait_cond_prob", "hb_selfing_vs_random"),
            explanation_zh=f"测交 ${tc_str}$ 对应将 $(1AaBb:1Aabb:1aaBb:1aabb)$ 按相同归并模式映射回 $(9:3:3:1)$ 得 $F_2 = {f2_str}$；自由组合中双纯合子 $AABB,AAbb,aaBB,aabb$ 各占 $1/16$，共 $4/16 = 1/4$。",
            explanation_en=f"Mapping testcross ${tc_str}$ back onto $(9:3:3:1)$ yields $F_2 = {f2_str}$; the four double homozygotes invariably sum to $4/16 = 1/4$.",
            steps_zh=(
                "第1步（对齐测交 4 项）：1AaBb, 1Aabb, 1aaBb, 1aabb 对应 9, 3, 3, 1。",
                f"第2步（合并算 F2 比）：按对应合并组还原得 F2 = {f2_str}。",
                "第3步（算 F2 纯合子）：无论表型如何合并，基因型纯合子恒占 4/16 = 1/4。",
            ),
        )
    return kc_spec(
        stem_zh=f"某植物{trait_zh}受两对独立遗传基因（$A/a, B/b$）控制。双杂合 $AaBb$ 自交 $F_2$ 出现 ${f2_str}$ 的变式比。若对 $AaBb$ 进行测交（$\\times aabb$），则测交后代的表型分离比为：",
        stem_en=f"In {trait_en}, $AaBb$ selfing yields $F_2 = {f2_str}$. What is the phenotypic ratio of testcross $AaBb \\times aabb$?",
        correct_zh=f"${tc_str}$",
        correct_en=f"${tc_str}$",
        distractors_zh=[
            f"${f2_str}$",
            "$1:1:1:1$",
            "$3:1$" if tc_str != "3:1" else "$1:2:1$",
        ],
        distractors_en=[
            f"${f2_str}$",
            "$1:1:1:1$",
            "$3:1$" if tc_str != "3:1" else "$1:2:1$",
        ],
        misc_codes=("hb_epistasis_9331_testcross_err", "hb_two_trait_cond_prob", "hb_selfing_vs_random"),
        explanation_zh=f"将 ${f2_str}$ 拆解为 $9(A\\_B\\_):3(A\\_bb):3(aaB\\_):1(aabb)$ 的整数块组合，再将测交 $1AaBb:1Aabb:1aaBb:1aabb$ 按相同块归并，立得测交比为 ${tc_str}$。",
        explanation_en=f"Decomposing ${f2_str}$ into $(9,3,3,1)$ blocks and merging testcross $(1,1,1,1)$ identically gives ${tc_str}$.",
        steps_zh=(
            f"第1步（验证总份数）：{f2_str} 各数相加等于 16，符合自由组合定律。",
            "第2步（拆解归并块）：确定 9(A_B_), 3(A_bb), 3(aaB_), 1(aabb) 的归并分组。",
            f"第3步（套用测交 1:1:1:1）：按同组相加直接得出 {tc_str}。",
        ),
    )


def _hb_u06_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Double homozygous lethal AA and BB in AaBb x AaBb
        f_ab = solve_punnett_fractions("AaBb", "AaBb", lethal_genotypes={"AA", "BB"})
        return kc_spec(
            stem_zh="某种果蝇中纯合 $AA$ 与 $BB$ 均在胚胎期致死（两对基因独立遗传）。让双杂合果蝇 $AaBb$ 雌雄个体相互交配，求存活子代中双杂合子 $AaBb$ 的精确占比：",
            stem_en="In fruit flies, homozygous $AA$ and $BB$ are both embryonic lethal (independent loci). In $AaBb \\times AaBb$, exact fraction of $AaBb$ among survivors:",
            correct_zh=f"${fmt_frac(f_ab['AaBb'])}$",
            correct_en=f"${fmt_frac(f_ab['AaBb'])}$",
            distractors_zh=[
                "$1/4$",
                "$9/16$",
                "$1/2$",
            ],
            distractors_en=[
                "$1/4$",
                "$9/16$",
                "$1/2$",
            ],
            misc_codes=("hb_lethal_not_renorm", "hb_selfing_vs_random", "hb_hw_carrier_denom"),
            explanation_zh="$Aa\\times Aa$ 存活为 $2/3\\,Aa:1/3\\,aa$，$Bb\\times Bb$ 存活为 $2/3\\,Bb:1/3\\,bb$，独立相乘得存活 $AaBb = \\frac{2}{3}\\times\\frac{2}{3} = \\frac{4}{9}$。",
            explanation_en="Survivors per locus are $2/3$ heterozygotes and $1/3$ recessive homozygotes, giving $AaBb = (2/3)(2/3) = 4/9$.",
            steps_zh=(
                "第1步（单基因先归一化）：A/a 存活 2/3 Aa : 1/3 aa；B/b 存活 2/3 Bb : 1/3 bb。",
                "第2步（独立自由组合相乘）：P(AaBb) = (2/3) × (2/3)。",
                "第3步（验证总份数）：4AaBb : 2Aabb : 2aaBb : 1aabb 共 9 份，AaBb 占 4/9。",
            ),
        )
    # Single-locus lethal: F1 survivors of Aa x Aa -> random mating vs selfing -> F2 surviving Aa
    lethal_g = rng.choice(["AA", "aa"])
    f1_surv = solve_punnett_fractions("Aa", "Aa", lethal_genotypes={lethal_g})
    f2_self_raw, f2_rand_raw = solve_selfing_vs_random(f1_surv)
    ask_rand = rng.choice([True, False])
    raw_dist = f2_rand_raw if ask_rand else f2_self_raw
    surv_f2 = {g: p for g, p in raw_dist.items() if g != lethal_g}
    tot_f2 = sum(surv_f2.values(), Fraction(0))
    norm_f2 = {g: p / tot_f2 for g, p in surv_f2.items()}
    ans_aa = norm_f2["Aa"]
    wrong_no_renorm = raw_dist["Aa"]
    mate_zh = "自由交配" if ask_rand else "全部自交"
    mate_en = "random mating" if ask_rand else "selfing"
    return kc_spec(
        stem_zh=f"已知纯合子 ${lethal_g}$ 在胚胎期致死。现将杂合亲本 $Aa \\times Aa$ 杂交得到存活的 $F_1$ 群体，再让 $F_1$ 全部存活个体进行{mate_zh}，求 $F_2$ 存活群体中杂合子 $Aa$ 的精确占比：",
        stem_en=f"Homozygote ${lethal_g}$ is embryonic lethal. $Aa \\times Aa$ yields surviving $F_1$, which then undergo {mate_en}. Exact fraction of $Aa$ in surviving $F_2$:",
        correct_zh=f"${fmt_frac(ans_aa)}$",
        correct_en=f"${fmt_frac(ans_aa)}$",
        distractors_zh=[
            f"${fmt_frac(wrong_no_renorm)}$",
            "$2/3$",
            "$1/4$",
        ],
        distractors_en=[
            f"${fmt_frac(wrong_no_renorm)}$",
            "$2/3$",
            "$1/4$",
        ],
        misc_codes=("hb_lethal_not_renorm", "hb_selfing_vs_random", "hb_hw_carrier_denom"),
        explanation_zh=f"$F_1$ 存活剔除 ${lethal_g}$ 后为 $2/3\\,Aa$ 与 $1/3$ 另一纯合子；$F_1$ {mate_zh}得 $F_2$ 受精卵中 $Aa$ 为 ${fmt_frac(wrong_no_renorm)}$，再次剔除 $F_2$ 致死 ${lethal_g}$ 后重新归一化得存活 $Aa = {fmt_frac(ans_aa)}$。",
        explanation_en=f"$F_1$ survivors ($2/3\\,Aa$) undergo {mate_en}, giving raw $Aa={fmt_frac(wrong_no_renorm)}$, and second-generation culling renormalizes $Aa$ to ${fmt_frac(ans_aa)}$.",
        steps_zh=(
            f"第1步（F1 第一次归一化）：剔除 {lethal_g} 后 Aa 占 2/3，存活纯合子占 1/3。",
            f"第2步（算 F2 受精卵分布）：{mate_zh}得 F2 原始 Aa = {fmt_frac(wrong_no_renorm)}。",
            f"第3步（F2 第二次归一化）：再次剔除 F2 致死的 {lethal_g} 后重新归一化得 {fmt_frac(ans_aa)}。",
        ),
    )


def _hb_u06_t06_s4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    plant = rng.choice(["玉米", "番茄", "拟南芥"])
    if unseen:
        return kc_spec(
            stem_zh=f"某{plant}杂合子 $Aa$ 自交 $F_1$ 显性 : 隐性 $= 2:1$。假说一为「$AA$ 受精卵胚胎致死」，假说二为「含 $A$ 基因的雄配子（花粉）$50\\%$ 致死」。用 $Aa(♂)\\times aa(♀)$ 一次测交区分两假说的精准预期比是：",
            stem_en=f"In {plant}, $Aa$ selfing gives $2:1$. Hypothesis 1: $AA$ zygote lethal; Hypothesis 2: 50% of $A$ pollen lethal. Expected ratios from $Aa(♂)\\times aa(♀)$:",
            correct_zh="假说一测交显:隐 $= 1:1$；假说二雄配子 $A:a = 1:2$，测交显:隐 $= 1:2$",
            correct_en="H1 gives $1:1$; H2 pollen $A:a=1:2$ gives $1:2$",
            distractors_zh=[
                "两假说测交后代均严格呈现 $2:1$",
                "假说一测交 $1:2$；假说二测交 $1:1$",
                "必须用 $Aa(♀)\\times aa(♂)$ 才能检验雄配子致死",
            ],
            distractors_en=[
                "Both hypotheses give $2:1$ in the testcross",
                "H1 gives $1:2$ and H2 gives $1:1$",
                "Must use $Aa(♀)\\times aa(♂)$ to test pollen lethality",
            ],
            misc_codes=("hb_lethal_not_renorm", "hb_blank_vs_mutual_control_err", "hb_segregation_gamete_vs_zygote"),
            explanation_zh="$Aa(♂)\\times aa(♀)$ 中 $aa$ 只产 $a$ 卵细胞，直接检验父本花粉池：合子致死不影响花粉 $A:a=1:1$；$A$ 花粉半致死则存活花粉 $A:a=1:2$，测交即为 $1:2$。",
            explanation_en="Crossing $Aa(♂)\\times aa(♀)$ exposes pollen ratios: zygote lethality yields $1:1$, whereas 50% $A$-pollen loss yields $1:2$.",
            steps_zh=(
                "第1步（定测交母本）：aa 母本只提供 a 卵细胞，不发生 AA 纯合合子致死。",
                "第2步（推两假说配子比）：合子致死花粉 A:a=1:1；A 花粉半败育则 A:a=1:2。",
                "第3步（对应测交表型比）：分别得 1:1 与 1:2，一次区分。",
            ),
        )
    return kc_spec(
        stem_zh=f"某雌雄同株{plant}杂合子 $Aa$ 自交后代出现显性 : 隐性 $= 1:1$。甲猜想「含 $A$ 的雄配子完全致死」，乙猜想「含 $A$ 的雌配子完全致死」。设计正反交实验区分两猜想的亲本组合与预期是：",
        stem_en=f"In {plant}, $Aa$ selfing yields $1:1$. H1: $A$ pollen 100% lethal; H2: $A$ ovules 100% lethal. Reciprocal testcross design and outcomes:",
        correct_zh="正交 $Aa(♂)\\times aa(♀)$ 全隐且反交 $Aa(♀)\\times aa(♂)$ 为 $1:1$ 则 $A$ 雄配子致死；反之则 $A$ 雌配子致死",
        correct_en="$Aa(♂)\\times aa(♀)$ all recessive & reciprocal $1:1$ proves $A$ pollen lethality; vice versa for $A$ ovule lethality",
        distractors_zh=[
            "只做 $Aa(♂)\\times aa(♀)$ 单组测交即可，无需设置反交对照",
            "正交 $1:1$ 且反交全隐性支持甲猜想",
            "让 $Aa$ 再次连续自交两代即可区分是雄配子还是雌配子致死",
        ],
        distractors_en=[
            "Only one cross $Aa(♂)\\times aa(♀)$ is needed without reciprocal control",
            "H1 gives $1:1$ in $Aa(♂)\\times aa(♀)$ and all recessive in reciprocal",
            "Repeated selfing of $Aa$ distinguishes male vs female gamete lethality",
        ],
        misc_codes=("hb_lethal_not_renorm", "hb_blank_vs_mutual_control_err", "hb_segregation_gamete_vs_zygote"),
        explanation_zh="用隐性纯合 $aa$ 与 $Aa$ 正反交：当 $Aa$ 作父本子代全隐而作母本子代 $1:1$ 时，说明 $Aa$ 的雄配子缺乏 $A$（甲正确）；结果镜像相反则说明雌配子致死（乙正确）。",
        explanation_en="Reciprocal testcrosses with $aa$ isolate male vs female gamete pools cleanly.",
        steps_zh=(
            "第1步（定实验组合）：以 Aa 分别作父本和母本与隐性纯合 aa 正反交。",
            "第2步（设镜像预期）：缺失 A 的一方作亲本时后代全为 aa 隐性。",
            "第3步（逻辑闭合）：正交全隐反交 1:1 → A 雄配子致死；反之 → A 雌配子致死。",
        ),
    )


def _hb_u06_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        # Human baldness sex-influenced inheritance
        return kc_spec(
            stem_zh="人类早秃受常染色体一对基因控制（$B$ 对 $b$ 在男性为显性、在女性为隐性；$BB$ 男女均秃、$bb$ 均不秃）。一对均不秃顶的夫妇（妻子的父亲为纯合早秃），生出秃顶女儿和秃顶儿子的概率分别是：",
            stem_en="Human pattern baldness is autosomal sex-influenced ($Bb$ bald in males, non-bald in females). Two non-bald parents (wife's father is $BB$ bald) have probability of a bald daughter and a bald son:",
            correct_zh="秃顶女儿 $0$；秃顶儿子 $\\frac{1}{4}$",
            correct_en="Bald daughter $0$; bald son $\\frac{1}{4}$",
            distractors_zh=[
                "秃顶女儿 $\\frac{1}{4}$；秃顶儿子 $\\frac{1}{4}$",
                "秃顶女儿 $0$；秃顶儿子 $\\frac{1}{2}$",
                "因男女患病率不同，该基因一定位于 X 染色体上",
            ],
            distractors_en=[
                "Bald daughter $\\frac{1}{4}$; bald son $\\frac{1}{4}$",
                "Bald daughter $0$; bald son $\\frac{1}{2}$",
                "The gene must reside on the X chromosome",
            ],
            misc_codes=("hb_sex_limited_vs_influenced_err", "hb_sex_linked_pedigree", "hb_xy_zw_homolog_region_err"),
            explanation_zh="父不秃必为 $bb$；母不秃但父为 $BB$ 故母必为 $Bb$。后代基因型为 $1/2\\,Bb, 1/2\\,bb$，女儿均不秃（$0$），生秃顶儿子（$Bb$ 男孩）概率 $= \\frac{1}{2}\\times\\frac{1}{2} = \\frac{1}{4}$。",
            explanation_en="Father is $bb$ and mother is $Bb$; daughters ($Bb/bb$) are never bald ($0$), while bald son ($Bb$ male) is $1/2 \\times 1/2 = 1/4$.",
            steps_zh=(
                "第1步（定双亲基因型）：男不秃为 bb，女不秃且父 BB 为 Bb。",
                "第2步（查女儿表型）：Bb 与 bb 女性均为非秃顶，故概率为 0。",
                "第3步（算秃顶儿子）：子代 Bb (1/2) 且为男孩 (1/2) = 1/4。",
            ),
        )
    trait_m, dom, rec = rng.choice([("绵羊有角与无角", "有角", "无角"), ("某种蝴蝶翅色", "深斑", "浅斑")])
    return kc_spec(
        stem_zh=f"{trait_m}受常染色体等位基因 $H/h$ 控制（从性遗传：$HH$ 雌雄均{dom}，$hh$ 均{rec}，$Hh$ 雄性{dom}、雌性{rec}）。纯合正反交 $F_1$ 及 $F_1$ 互交 $F_2$ 的表型比特点是：",
        stem_en=f"{trait_m} shows autosomal sex-influenced inheritance ($Hh$ is {dom} in males, {rec} in females). Reciprocal $F_1$ and $F_2$ ratios:",
        correct_zh=f"纯合正反交 $F_1$ 均为 $Hh$ 结果相同；$F_2$ 雄{dom}:{rec} $=3:1$、雌 $=1:3$",
        correct_en=f"Reciprocal $F_1$ are both $Hh$; $F_2$ is $3:1$ in males and $1:3$ in females",
        distractors_zh=[
            f"正反交 $F_1$ 结果不同，反交雄性子代必随父本表现为全{rec}",
            "只要雌雄表型比出现 $3:1$ 与 $1:3$ 差异，该基因必位于 X 染色体上",
            f"$F_2$ 雄性与雌性子代中{dom}:{rec} 均应为 $3:1$",
        ],
        distractors_en=[
            "Reciprocal $F_1$ crosses produce opposite male phenotypes",
            "Any male-female ratio difference proves X-linkage",
            "Both males and females show $3:1$ in $F_2$",
        ],
        misc_codes=("hb_sex_limited_vs_influenced_err", "hb_sex_linked_pedigree", "hb_xy_zw_homolog_region_err"),
        explanation_zh="从性遗传基因位于常染色体，纯合正反交 $F_1$ 基因型皆为 $Hh$ 故结果完全一致；性激素调控 $Hh$ 表达导致 $F_2$（$1HH:2Hh:1hh$）中雄 $3:1$、雌 $1:3$。",
        explanation_en="Sex-influenced genes are autosomal (identical reciprocal $F_1$ $Hh$), with hormones shifting heterozygote expression.",
        steps_zh=(
            "第1步（判染色体位置）：基因在常染色体上，正反交 F1 均为 Hh。",
            "第2步（定正反交结果）：正反交结果完全一致（雄全显、雌全隐），区别于伴 X 遗传。",
            "第3步（数 F2 雌雄比）：1HH:2Hh:1hh 中 2Hh 在雄归显 (3:1)、在雌归隐 (1:3)。",
        ),
    )


def _hb_u06_t08_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        err_claim = rng.choice([
            "萨顿通过类比推理法以实验直接证明了基因在染色体上",
            "类比推理依据四条平行关系得出的结论天然具有 100% 逻辑必然性，无需实验检验",
        ])
        return kc_spec(
            stem_zh=f"某复习资料总结：「{err_claim}，且生物体内的全部基因都位于细胞核染色体上。」请精准指出并修正其中的科学史与概念错误：",
            stem_en=f"A study note claims: '{err_claim}, and all genes reside on nuclear chromosomes.' Identify the errors:",
            correct_zh="萨顿用类比推理；摩尔根用假说-演绎法首次实验证实；线粒体/叶绿体也含基因",
            correct_en="Sutton used analogy; Morgan proved it via hypothetico-deductive method; organelles also hold genes",
            distractors_zh=[
                "萨顿与摩尔根均用假说-演绎法证明，仅线粒体不含任何基因",
                "萨顿的结论天然具有 100% 必然性，一条染色体上只含一个基因",
                "摩尔根使用类比推理证明了基因在染色体上呈环形排列",
            ],
            distractors_en=[
                "Both Sutton and Morgan used hypothetico-deduction and mitochondria lack genes",
                "Sutton's analogy is 100% logically certain; one gene per chromosome",
                "Morgan used analogy to show circular gene arrangement",
            ],
            misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_exp_conclusion_overreach", "hb_concept_wording_causal_gap"),
            explanation_zh="萨顿运用类比推理提出假说（缺逻辑必然性）；摩尔根运用假说-演绎法以果蝇白眼实验首次证实基因位于染色体上且呈线性排列；真核细胞质及原核亦有基因。",
            explanation_en="Sutton proposed the hypothesis by analogy; Morgan proved it via Drosophila crosses; genes also exist in mitochondria/chloroplasts.",
            steps_zh=(
                "第1步（纠萨顿方法）：类比推理不具逻辑必然性，不能替代实验证明。",
                "第2步（正摩尔根贡献）：假说-演绎法证实基因在染色体上呈线性排列。",
                "第3步（补胞质基因）：线粒体与叶绿体中同样存在少量基因。",
            ),
        )
    scientist, method, status = rng.choice([
        ("萨顿", "类比推理法", "依据基因与染色体四条平行关系提出假说，不具有逻辑必然性"),
        ("摩尔根", "假说-演绎法", "通过果蝇红白眼杂交与测交实验首次证实基因在染色体上"),
    ])
    return kc_spec(
        stem_zh=f"在「基因在染色体上」学说建立过程中，科学家「{scientist}」采用的科学研究方法及证据效力准确对应为：",
        stem_en=f"In establishing the chromosomal theory of inheritance, {scientist}'s scientific method and validity are:",
        correct_zh=f"{method}：{status}",
        correct_en=f"{method}: {status}",
        distractors_zh=[
            f"{'假说-演绎法' if method == '类比推理法' else '类比推理法'}：直接以实验证明了基因在染色体上",
            f"{method}：证明了一条染色体上只含有一个遗传基因",
            "完全归纳法：结论天然具有 100% 逻辑必然性而无需实验检验",
        ],
        distractors_en=[
            f"{'Hypothetico-deductive' if method == '类比推理法' else 'Analogy'}: proved the theorem directly",
            f"{method}: showed each chromosome carries only one gene",
            "Complete induction needing zero empirical validation",
        ],
        misc_codes=("hb_mendel_hypo_deduct_step_err", "hb_exp_conclusion_overreach", "hb_concept_wording_causal_gap"),
        explanation_zh="萨顿利用基因与染色体行为的四条平行关系提出假说（类比推理）；摩尔根采用假说-演绎法（果蝇实验）首次证实基因位于染色体上并呈线性排列。",
        explanation_en="Sutton used analogy (four parallel behaviors); Morgan used the hypothetico-deductive method in Drosophila.",
        steps_zh=(
            "第1步（区分两位科学家）：萨顿提出假说，摩尔根实验证实。",
            "第2步（明方法差异）：类比推理无必然性，假说-演绎需实验检验。",
            "第3步（定排列特点）：基因在染色体上呈线性排列。",
        ),
    )


def _hb_u06_t08_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        bird = rng.choice(["芦花鸡（ZW 型，芦花 B 对非芦花 b 为显性）", "家蚕（ZW 型，黑斑 B 对白斑 b 为显性）"])
        return kc_spec(
            stem_zh=f"已知{bird}基因仅位于 Z 染色体非同源区段。鸡场欲在孵化出壳当天仅凭子代体表性状自动分拣雌雏与雄雏，应选用的黄金亲本组合及子代对应关系是：",
            stem_en=f"For ZW sex determination ({bird}, Z-linked), which cross allows sorting male vs female chicks at hatching by phenotype?",
            correct_zh="隐性雄性 $Z^bZ^b \\times$ 显性雌性 $Z^BW$ $\\to$ 显性全为雄雏（$Z^BZ^b$）、隐性全为雌雏（$Z^bW$）",
            correct_en="Recessive male $Z^bZ^b \\times$ dominant female $Z^BW$ -> dominant males ($Z^BZ^b$), recessive females ($Z^bW$)",
            distractors_zh=[
                "显性雄性 $Z^BZ^B \\times$ 隐性雌性 $Z^bW$ $\\to$ 雌雄后代均全为显性",
                "隐性雌性 $Z^bW \\times$ 杂合显性雄性 $Z^BZ^b$ $\\to$ 雌雄各出现 1:1 无法分拣",
                "ZW 型生物中雄性为 ZW 异配、雌性为 ZZ 同配",
            ],
            distractors_en=[
                "Dominant male $Z^BZ^B \\times$ recessive female $Z^bW$",
                "Recessive female $Z^bW \\times$ heterozygous male $Z^BZ^b$",
                "Males are ZW and females are ZZ in ZW systems",
            ],
            misc_codes=("hb_xy_zw_homolog_region_err", "hb_sex_linked_pedigree", "hb_blank_vs_mutual_control_err"),
            explanation_zh="ZW 型生物雄为 ZZ、雌为 ZW，欲一次杂交分雌雄需遵循「隐性同配 $\\times$ 显性异配」，即非芦花雄 $Z^bZ^b \\times$ 芦花雌 $Z^BW$。",
            explanation_en="In ZW systems (ZZ male, ZW female), cross recessive ZZ male with dominant ZW female for 100% sex-specific offspring phenotypes.",
            steps_zh=(
                "第1步（定 ZW 性别）：雄性为 ZZ（同配），雌性为 ZW（异配）。",
                "第2步（用口诀选亲本）：同配隐性 × 异配显性 → Z^bZ^b × Z^BW。",
                "第3步（判子代性别）：Z^BZ^b 显性全雄雏，Z^bW 隐性全雌雏。",
            ),
        )
    trait_dom, trait_rec = rng.choice([("刚毛", "截毛"), ("红眼", "白眼"), ("灰身", "黑身")])
    return kc_spec(
        stem_zh=f"已知果蝇的{trait_dom}（$B$）对{trait_rec}（$b$）为显性。现有纯合品系若干，设计一次杂交区分 $B/b$ 位于常染色体、仅在 X 非同源区段或 XY 同源区段的黄金亲本组合及后续分离策略是：",
        stem_en=f"In Drosophila ({trait_dom} $B$ dominant over {trait_rec} $b$), which cross separates autosomal, X-non-homologous, and XY-homologous locations?",
        correct_zh=f"用隐性雌$\\times$ 纯合显性雄：雌显雄隐在 X 非同源；若全显再让 $F_1$ 互交，$F_2$ 雄全显雌 $1:1$ 在 XY 同源",
        correct_en="Recessive female $\\times$ dominant male: females dominant/males recessive = X-only; all dominant -> $F_1$ intercross",
        distractors_zh=[
            f"用纯合显性雌$\\times$ 隐性雄一次杂交即可直接区分全部三种位置",
            "只要隐性雌 $\\times$ 纯合显性雄后代雌雄全为显性，即可唯一判定基因位于常染色体上",
            "位于 XY 同源区段的基因遗传后代在 $F_2$ 也与性别完全无关",
        ],
        distractors_en=[
            "Dominant female x recessive male distinguishes all three in one cross",
            "All-dominant $F_1$ uniquely proves autosomal inheritance",
            "XY-homologous genes show zero sex difference in $F_2$",
        ],
        misc_codes=("hb_xy_zw_homolog_region_err", "hb_sex_linked_pedigree", "hb_blank_vs_mutual_control_err"),
        explanation_zh="XY 型首选「雌隐 $\\times$ 雄显」：若子代雌显雄隐则在 X 非同源；若雌雄全显则可能为常染色体或 XY 同源（$X^bX^b\\times X^BY^B$），再让 $F_1$ 互交（$X^BX^b\\times X^bY^B$ 得雄全显雌 $1:1$）即可彻底分离。",
        explanation_en="Cross recessive XX female with dominant male; if all $F_1$ are dominant, intercross $F_1$ so $Y^B$ separates XY-homologous from autosomal.",
        steps_zh=(
            "第1步（首选黄金亲本）：XY 型选隐性雌 × 纯合显性雄。",
            "第2步（判 F1 结果）：雌显雄隐→X 非同源；雌雄全显→常染色体或 XY 同源双解。",
            "第3步（F1 互交分离）：F2 均 3:1 为常染色体；F2 雄全显雌 1:1 为 XY 同源。",
        ),
    )



def _hb_u06_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        mode = rng.choice(["伴 X 显性（如抗维生素 D 佝偻病）", "伴 Y 遗传（如外耳道多毛症）"])
        if "伴 X 显性" in mode:
            corr_z = "患者女性多于男性，具有连续遗传特点，且男性患者的母亲和女儿一定患病"
            corr_e = "More affected females than males, continuous vertical transmission, and an affected male's mother and daughters are all affected"
            d1_z = "男性患者多于女性，且女性患者的父亲和儿子一定患病"
            d2_z = "表现为明显的隔代交叉遗传，且男女发病率完全相等"
        else:
            corr_z = "致病基因随 Y 染色体由父亲直接传给全部儿子，女儿绝不患病也非携带者"
            corr_e = "Passed strictly from father to all sons on the Y chromosome; females neither express nor carry it"
            d1_z = "致病基因可随 Y 染色体传递给儿子与女儿，呈现交叉遗传"
            d2_z = "女性患者比例高于男性，且常表现隔代遗传现象"
        return kc_spec(
            stem_zh=f"关于人类遗传病中「{mode}」的系谱分布特征与亲子代传递规律，下列叙述准确的是：",
            stem_en=f"Which pedigree pattern and transmission rule characterizes {mode} in human genetics?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                d2_z,
                "致病基因位于 X 与 Y 同源区段，因此男女性状表现比例必然毫无差异",
            ],
            distractors_en=[
                "More affected males than females with father-son transmission from mothers",
                "Equal sex incidence with obligate skipping of generations",
                "Located in XY-homologous region so sex ratios never differ",
            ],
            misc_codes=("hb_sex_linked_pedigree", "hb_xy_zw_homolog_region_err", "hb_pedigree_cond_joint_swap"),
            explanation_zh="伴 X 显性遗传女多男少且「男病母女必病」；伴 X 隐性遗传男多女少且「女病父子必病」；伴 Y 遗传仅限男性父传子。",
            explanation_en="X-linked dominant affects more females and transmits from affected males to all daughters and mothers; Y-linked is strictly patrilineal.",
            steps_zh=(
                "第1步（定性染色体特点）：X 显看母女，X 隐看父子，Y 传男不传女。",
                "第2步（比男女比例）：X 显女多男少，X 隐男多女少。",
                "第3步（排伪命题）：区分同源与非同源区段规律。",
            ),
        )
    disease = rng.choice(["红绿色盲（伴 X 隐性）", "血友病（伴 X 隐性）"])
    return kc_spec(
        stem_zh=f"已知人类{disease}为伴 X 染色体隐性遗传病（致病基因为 $X^b$）。下列关于其遗传特点与家系传递规律的判断，正确的是：",
        stem_en=f"Human {disease} is X-linked recessive ($X^b$). Which family transmission rule holds true?",
        correct_zh="人群中男性患者明显多于女性患者；女性患者的父亲和儿子必定患病",
        correct_en="Affected males outnumber females; both father and all sons of an affected female must be affected",
        distractors_zh=[
            "人群中女性患者明显多于男性患者；男性患者的母亲和女儿必定患病",
            "男性患者的致病基因既可来自父亲，也可传给亲生儿子",
            "女性携带者（$X^BX^b$）与正常男性婚配，所生女儿有一半概率患病",
        ],
        distractors_en=[
            "Females outnumber males; affected male's mother and daughters are all affected",
            "An affected male inherits $X^b$ from his father and passes it to his sons",
            "A carrier female ($X^BX^b$) with a normal male has $1/2$ affected daughters",
        ],
        misc_codes=("hb_sex_linked_pedigree", "hb_xy_zw_homolog_region_err", "hb_pedigree_cond_joint_swap"),
        explanation_zh="伴 X 隐性遗传中，男性只需 1 个 $X^b$ 即患病而女性需 $X^bX^b$，故男多女少；女性患者两条 X 分别传给所有儿子并必有一条来自父亲。",
        explanation_en="Males need one $X^b$ allele while females need two; affected females ($X^bX^b$) mandate an affected father and affected sons.",
        steps_zh=(
            "第1步（判发病概率）：男含一条 X 即发病，男多于女。",
            "第2步（推交叉遗传）：X^bX^b 女性必有一条 X^b 来自父亲且必传一条给儿子。",
            "第3步（排除错项）：父亲的 X 绝不传给儿子。",
        ),
    )


def _hb_u06_t10_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        scenario = rng.choice([
            ("双亲正常但生出一个患病女儿", "常染色体隐性遗传", "Autosomal recessive"),
            ("双亲均患病但生出一个正常女儿", "常染色体显性遗传", "Autosomal dominant"),
        ])
        cond_zh, ans_zh, ans_en = scenario
        other_zh = "常染色体显性遗传" if "隐性" in ans_zh else "常染色体隐性遗传"
        return kc_spec(
            stem_zh=f"在遗传系谱图判型四步口诀分析中，若观察到「{cond_zh}」，则可立即直接锁定的遗传方式是：",
            stem_en=f"In pedigree analysis, if {cond_zh} is observed, which inheritance mode is uniquely confirmed?",
            correct_zh=ans_zh,
            correct_en=ans_en,
            distractors_zh=[
                other_zh,
                "伴 X 染色体隐性遗传",
                "伴 X 染色体显性遗传",
            ],
            distractors_en=[
                "Opposite dominance autosomal mode",
                "X-linked recessive inheritance",
                "X-linked dominant inheritance",
            ],
            misc_codes=("hb_sex_linked_pedigree", "hb_exp_conclusion_overreach", "hb_pedigree_cond_joint_swap"),
            explanation_zh="「无中生有为隐性，隐性遗传看女病，父正非伴 X」锁常隐；「有中生无为显性，显性遗传看男病，母正非伴 X」锁常显。",
            explanation_en="Affected daughter of normal parents excludes X-linked recessive; normal daughter of affected parents excludes X-linked dominant.",
            steps_zh=(
                "第1步（无/有中生定显隐）：双亲同表型生出异表型子代即可定显隐。",
                "第2步（用反证法排伴 X）：若伴 X 隐性，女病父必病；若伴 X 显性，男病母女必病。",
                "第3步（唯一锁定）：直接锁定常染色体遗传。",
            ),
        )
    case_zh = rng.choice([
        ("系谱中无「无中生有」或「有中生无」，但存在「男病而其母亲正常、女儿正常」", "排除伴 X 显性遗传与伴 Y 遗传"),
        ("系谱中存在「女病而其父亲正常」，但所有男性后代均为正常", "排除伴 X 隐性遗传与伴 Y 遗传"),
    ])
    clue, elim = case_zh
    return kc_spec(
        stem_zh=f"运用系谱判型四步口诀（排伴 Y → 定显隐 → 排伴 X → 可能度优先）分析某单基因遗传病家系，若发现「{clue}」，则由此可严格排除的遗传方式是：",
        stem_en=f"Applying the 4-step pedigree rule when '{clue}', which inheritance modes are strictly excluded?",
        correct_zh=elim,
        correct_en="Excludes the matching X-linked dominance mode and Y-linked inheritance",
        distractors_zh=[
            "唯一确定该病为常染色体隐性遗传",
            "仅能排除常染色体显性遗传",
            "证明该病属于多基因遗传或线粒体母系遗传",
        ],
        distractors_en=[
            "Uniquely proves autosomal recessive inheritance",
            "Only excludes autosomal dominant inheritance",
            "Proves polygenic or mitochondrial inheritance",
        ],
        misc_codes=("hb_sex_linked_pedigree", "hb_exp_conclusion_overreach", "hb_pedigree_cond_joint_swap"),
        explanation_zh="伴 Y 要求传男不传女（且连续男病）；男病母正/女正排伴 X 显性，女病父正/子正排伴 X 隐性；排斥后按出现频率选「可能度优先」。",
        explanation_en="Affected males with normal daughters/mothers disprove X-linked dominant; affected females with normal fathers disprove X-linked recessive.",
        steps_zh=(
            "第1步（步1排伴 Y）：出现女患者或男父正常即排除伴 Y。",
            "第2步（步3排伴 X）：对照「女病父子」「男病母女」铁律验证是否矛盾。",
            "第3步（守边界不越界）：排除不等于直接唯一肯定另一单解，须再验可能度。",
        ),
    )


def _hb_u06_t10_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Conditional vs joint sex-disease probability using solve_pedigree_cond_prob
    if unseen:
        # Both parents heterozygous X-linked recessive? Carrier mother X^AX^a x normal father X^AY
        p_boy_affected = solve_pedigree_cond_prob({"X^AX^a": Fraction(1)}, {"X^AY": Fraction(1)}, "x_rec", "boy_affected")
        p_affected_boy = solve_pedigree_cond_prob({"X^AX^a": Fraction(1)}, {"X^AY": Fraction(1)}, "x_rec", "affected_boy")
        return kc_spec(
            stem_zh="已知某伴 X 隐性遗传病家系中，母亲为携带者（$X^AX^a$），父亲表现正常（$X^AY$）。则这对夫妇所生「男孩患病」的概率与再生一个「患病男孩」的概率分别是：",
            stem_en="In an X-linked recessive family ($X^AX^a$ mother, $X^AY$ father), find $P(\\text{affected}\\mid\\text{boy})$ and $P(\\text{affected boy})$:",
            correct_zh=f"男孩患病为 ${fmt_frac(p_boy_affected)}$，患病男孩为 ${fmt_frac(p_affected_boy)}$",
            correct_en=f"Boy affected: ${fmt_frac(p_boy_affected)}$; affected boy: ${fmt_frac(p_affected_boy)}$",
            distractors_zh=[
                f"男孩患病为 ${fmt_frac(p_affected_boy)}$，患病男孩为 ${fmt_frac(p_boy_affected)}$",
                f"两者均相等，均为 ${fmt_frac(p_affected_boy)}$",
                f"男孩患病为 ${fmt_frac(p_boy_affected)}$，患病男孩为 $1/8$",
            ],
            distractors_en=[
                f"Boy affected: ${fmt_frac(p_affected_boy)}$; affected boy: ${fmt_frac(p_boy_affected)}$",
                f"Both equal ${fmt_frac(p_affected_boy)}$",
                f"Boy affected: ${fmt_frac(p_boy_affected)}$; affected boy: $1/8$",
            ],
            misc_codes=("hb_pedigree_cond_joint_swap", "hb_sex_linked_pedigree", "hb_two_trait_cond_prob"),
            explanation_zh="伴 X 隐性遗传中，「男孩」的 X 必来自母亲（$1/2$ 得 $X^aY$），不需再乘 $1/2$ 性别概率；「患病男孩」须同时满足生男孩（$1/2$）且患病（$1/2$），即 $1/2\\times 1/2 = 1/4$。",
            explanation_en="Given a son, his sole X comes from his mother ($1/2$ risk); for an unborn child to be both male and affected, multiply $1/2 \\times 1/2 = 1/4$.",
            steps_zh=(
                "第1步（定语境分母）：「男孩患病」样本空间限定为男孩，$Y$ 已知必来自父亲。",
                "第2步（算条件概率）：男孩得母亲 $X^a$ 概率为 1/2。",
                "第3步（算联合概率）：「患病男孩」需乘生男生女 1/2，得 1/2 × 1/2 = 1/4。",
            ),
        )
    # Autosomal recessive: both Aa x Aa -> sick_child = 1/4; boy_affected = 1/4; affected_boy = 1/8
    dist = {"Aa": Fraction(1)}
    p_boy_aff = solve_pedigree_cond_prob(dist, dist, "autosomal_rec", "boy_affected")
    p_aff_boy = solve_pedigree_cond_prob(dist, dist, "autosomal_rec", "affected_boy")
    trait_name = rng.choice(["白化病（常染色体隐性）", "苯丙酮尿症（常染色体隐性）"])
    return kc_spec(
        stem_zh=f"已知{trait_name}由常染色体隐性基因 $a$ 控制，一对表型正常但均为携带者（$Aa\\times Aa$）的夫妇，生育一个「患病男孩」的概率与若已确定怀的是男孩则该「男孩患病」的概率分别为：",
        stem_en=f"For autosomal recessive {trait_name} ($Aa \\times Aa$), compare $P(\\text{{affected boy}})$ and $P(\\text{{affected}}\\mid\\text{{boy}})$:",
        correct_zh=f"患病男孩为 ${fmt_frac(p_aff_boy)}$，男孩患病为 ${fmt_frac(p_boy_aff)}$",
        correct_en=f"Affected boy: ${fmt_frac(p_aff_boy)}$; boy affected: ${fmt_frac(p_boy_aff)}$",
        distractors_zh=[
            f"患病男孩为 ${fmt_frac(p_boy_aff)}$，男孩患病为 ${fmt_frac(p_aff_boy)}$",
            f"两者均为 ${fmt_frac(p_boy_aff)}$",
            f"患病男孩为 ${fmt_frac(p_aff_boy)}$，男孩患病为 $1/2$",
        ],
        distractors_en=[
            f"Affected boy: ${fmt_frac(p_boy_aff)}$; boy affected: ${fmt_frac(p_aff_boy)}$",
            f"Both equal ${fmt_frac(p_boy_aff)}$",
            f"Affected boy: ${fmt_frac(p_aff_boy)}$; boy affected: $1/2$",
        ],
        misc_codes=("hb_pedigree_cond_joint_swap", "hb_sex_linked_pedigree", "hb_two_trait_cond_prob"),
        explanation_zh="常染色体遗传病患病率 $P(aa)=1/4$ 独立于性别，「患病男孩」为联合事件 $1/4\\times 1/2=1/8$；「男孩患病」条件在男孩中，不乘 $1/2$ 仍为 $1/4$。",
        explanation_en="Autosomal risk $P(aa)=1/4$ is sex-independent; joint 'affected boy' multiplies by $1/2$ ($1/8$), whereas conditional 'boy affected' stays $1/4$.",
        steps_zh=(
            "第1步（算常染色体患病率）：Aa × Aa 子代患病 aa = 1/4。",
            "第2步（区分「患病男孩」）：联合概率 = 1/4 × 1/2 = 1/8。",
            "第3步（区分「男孩患病」）：男孩条件已定不乘 1/2，概率为 1/4。",
        ),
    )


def _hb_u06_t11_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    pa, pb = rng.choice([(Fraction(1, 3), Fraction(1, 4)), (Fraction(1, 4), Fraction(1, 5)), (Fraction(2, 5), Fraction(1, 4))])
    only_a = pa * (1 - pb)
    only_one = pa * (1 - pb) + (1 - pa) * pb
    at_least_one = 1 - (1 - pa) * (1 - pb)
    neither = (1 - pa) * (1 - pb)
    if unseen:
        return kc_spec(
            stem_zh=f"已知某夫妇生育孩子患甲病的独立概率为 $a = {fmt_frac(pa)}$，患乙病的独立概率为 $b = {fmt_frac(pb)}$（两病独立遗传）。利用互斥拆项法求该孩子「两病都不患」与「至少患一病」的概率分别是：",
            stem_en=f"Independent disease risks are $a = {fmt_frac(pa)}$ and $b = {fmt_frac(pb)}$. Find $P(\\text{{neither}})$ and $P(\\text{{at least one}})$:",
            correct_zh=f"都不患为 ${fmt_frac(neither)}$，至少患一病为 ${fmt_frac(at_least_one)}$",
            correct_en=f"Neither: ${fmt_frac(neither)}$; at least one: ${fmt_frac(at_least_one)}$",
            distractors_zh=[
                f"都不患为 ${fmt_frac(neither)}$，至少患一病为 ${fmt_frac(pa + pb)}$",
                f"都不患为 ${fmt_frac(1 - pa - pb)}$，至少患一病为 ${fmt_frac(only_one)}$",
                f"都不患为 ${fmt_frac(pa * pb)}$，至少患一病为 ${fmt_frac(1 - pa * pb)}$",
            ],
            distractors_en=[
                f"Neither: ${fmt_frac(neither)}$; at least one: ${fmt_frac(pa + pb)}$",
                f"Neither: ${fmt_frac(1 - pa - pb)}$; at least one: ${fmt_frac(only_one)}$",
                f"Neither: ${fmt_frac(pa * pb)}$; at least one: ${fmt_frac(1 - pa * pb)}$",
            ],
            misc_codes=("hb_two_trait_cond_prob", "hb_pedigree_cond_joint_swap", "hb_epistasis_9331_testcross_err"),
            explanation_zh="拆成独立不患概率相乘得 $P(\\text{均不患})=(1-a)(1-b)={fmt_frac(neither)}$；「至少患一病」用补集 $1-(1-a)(1-b)={fmt_frac(at_least_one)}$，严禁直接 $a+b$ 重复计入双病。",
            explanation_en="$P(\\text{neither})=(1-a)(1-b)$; $P(\\text{at least one}) = 1 - P(\\text{neither})$, avoiding double-counting both diseases.",
            steps_zh=(
                f"第1步（先算单病不患）：不患甲 {fmt_frac(1 - pa)}，不患乙 {fmt_frac(1 - pb)}。",
                f"第2步（算均不患）：({fmt_frac(1 - pa)})×({fmt_frac(1 - pb)}) = {fmt_frac(neither)}。",
                f"第3步（补集求至少一病）：1 - {fmt_frac(neither)} = {fmt_frac(at_least_one)}。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知某婚配组合后代患甲病的概率为 ${fmt_frac(pa)}$，患乙病的概率为 ${fmt_frac(pb)}$（自由组合）。分别计算子代「只患甲病」与「只患一种病」的概率：",
        stem_en=f"Offspring risk is $a = {fmt_frac(pa)}$ for disease A and $b = {fmt_frac(pb)}$ for disease B (independent). Compute $P(\\text{{only A}})$ and $P(\\text{{exactly one}})$:",
        correct_zh=f"只患甲病为 ${fmt_frac(only_a)}$，只患一病为 ${fmt_frac(only_one)}$",
        correct_en=f"Only A: ${fmt_frac(only_a)}$; exactly one: ${fmt_frac(only_one)}$",
        distractors_zh=[
            f"只患甲病为 ${fmt_frac(pa)}$，只患一病为 ${fmt_frac(pa + pb)}$",
            f"只患甲病为 ${fmt_frac(only_a)}$，只患一病为 ${fmt_frac(at_least_one)}$",
            f"只患甲病为 ${fmt_frac(pa * pb)}$，只患一病为 ${fmt_frac(neither)}$",
        ],
        distractors_en=[
            f"Only A: ${fmt_frac(pa)}$; exactly one: ${fmt_frac(pa + pb)}$",
            f"Only A: ${fmt_frac(only_a)}$; exactly one: ${fmt_frac(at_least_one)}$",
            f"Only A: ${fmt_frac(pa * pb)}$; exactly one: ${fmt_frac(neither)}$",
        ],
        misc_codes=("hb_two_trait_cond_prob", "hb_pedigree_cond_joint_swap", "hb_epistasis_9331_testcross_err"),
        explanation_zh="互斥拆项：「只患甲病」$=a(1-b)={fmt_frac(only_a)}$；「只患一种病」$=$ 只患甲 $+$ 只患乙 $=a(1-b)+(1-a)b={fmt_frac(only_one)}$。",
        explanation_en="Exclusive outcomes: only A is $a(1-b)$; exactly one disease is $a(1-b)+(1-a)b$.",
        steps_zh=(
            f"第1步（算只患甲病）：a(1-b) = {fmt_frac(pa)} × {fmt_frac(1 - pb)} = {fmt_frac(only_a)}。",
            f"第2步（算只患乙病）：(1-a)b = {fmt_frac(1 - pa)} × {fmt_frac(pb)} = {fmt_frac((1 - pa) * pb)}。",
            f"第3步（互斥相加）：只患一病 = {fmt_frac(only_one)}。",
        ),
    )


def _hb_u06_t12_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Hardy-Weinberg carrier in normal phenotype: P(Aa | normal) = 2q / (1 + q)
    q = rng.choice([Fraction(1, 5), Fraction(1, 9), Fraction(1, 10), Fraction(1, 4)])
    p = 1 - q
    carrier_cond = solve_hardy_weinberg_carrier(q)
    two_pq = 2 * p * q
    q_sq = q * q
    if unseen:
        # Cross normal person from population (with carrier_cond of Aa) with affected aa -> child aa = carrier_cond * 1/2
        child_aa = carrier_cond * Fraction(1, 2)
        return kc_spec(
            stem_zh=f"某随机交配且遗传平衡的较大种群中，常染色体隐性遗传病（$aa$）患者占群体总数的 ${fmt_frac(q_sq)}$（即 $q = {fmt_frac(q)}$）。若该群体中一名表现正常的个体与一名患者（$aa$）结婚，他们生育患病孩子的概率是：",
            stem_en=f"In a Hardy-Weinberg population, autosomal recessive $aa$ incidence is ${fmt_frac(q_sq)}$ ($q = {fmt_frac(q)}$). A normal individual marries an affected ($aa$) partner; child risk:",
            correct_zh=f"${fmt_frac(child_aa)}$",
            correct_en=f"${fmt_frac(child_aa)}$",
            distractors_zh=[
                f"${fmt_frac(two_pq * Fraction(1, 2))}$",
                f"${fmt_frac(carrier_cond)}$",
                f"${fmt_frac(q)}$",
            ],
            distractors_en=[
                f"${fmt_frac(two_pq * Fraction(1, 2))}$",
                f"${fmt_frac(carrier_cond)}$",
                f"${fmt_frac(q)}$",
            ],
            misc_codes=("hb_hw_carrier_denom", "hb_pedigree_cond_joint_swap", "hb_selfing_vs_random"),
            explanation_zh=f"正常人中杂合携带者条件概率 $P(Aa\\mid\\text{{正常}})=\\frac{{2pq}}{{p^2+2pq}}=\\frac{{2q}}{{1+q}}={fmt_frac(carrier_cond)}$，与 $aa$ 婚配后代患病 $=\\frac{{1}}{{2}}\\times {fmt_frac(carrier_cond)}={fmt_frac(child_aa)}$。",
            explanation_en=f"$P(Aa\\mid\\text{{normal}}) = \\frac{{2q}}{{1+q}} = {fmt_frac(carrier_cond)}$; crossing with $aa$ gives $1/2 \\times {fmt_frac(carrier_cond)} = {fmt_frac(child_aa)}$.",
            steps_zh=(
                f"第1步（定人群基因频率）：aa = {fmt_frac(q_sq)} → q = {fmt_frac(q)}。",
                f"第2步（换正常分母）：P(Aa|正常) = 2q/(1+q) = {fmt_frac(carrier_cond)}。",
                f"第3步（乘子代 aa 率）：{fmt_frac(carrier_cond)} × 1/2 = {fmt_frac(child_aa)}。",
            ),
        )
    return kc_spec(
        stem_zh=f"某随机交配的平衡人群中，常染色体隐性基因 $a$ 的基因频率为 $q = {fmt_frac(q)}$。则在该人群的所有「正常表现型个体」中，杂合携带者（$Aa$）所占的条件概率 $P(Aa\\mid\\text{{正常}})$ 为：",
        stem_en=f"In a Hardy-Weinberg population with recessive allele frequency $q = {fmt_frac(q)}$, what is $P(Aa\\mid\\text{{normal phenotype}})$?",
        correct_zh=f"${fmt_frac(carrier_cond)}$",
        correct_en=f"${fmt_frac(carrier_cond)}$",
        distractors_zh=[
            f"${fmt_frac(two_pq)}$",
            f"${fmt_frac(q)}$",
            f"${fmt_frac(Fraction(2, 3))}$",
        ],
        distractors_en=[
            f"${fmt_frac(two_pq)}$",
            f"${fmt_frac(q)}$",
            f"${fmt_frac(Fraction(2, 3))}$",
        ],
        misc_codes=("hb_hw_carrier_denom", "hb_pedigree_cond_joint_swap", "hb_selfing_vs_random"),
        explanation_zh=f"全人群 $Aa$ 为 $2pq={fmt_frac(two_pq)}$，但「正常人群」分母为 $AA+Aa = p^2+2pq = 1-q^2$，约去 $p$ 得 $\\frac{{2q}}{{1+q}} = {fmt_frac(carrier_cond)}$。",
        explanation_en=f"Restricting denominator to normal individuals ($p^2+2pq$) yields $\\frac{{2pq}}{{p^2+2pq}} = \\frac{{2q}}{{1+q}} = {fmt_frac(carrier_cond)}$.",
        steps_zh=(
            f"第1步（写全群基因型）：p = 1 - q = {fmt_frac(p)}。",
            "第2步（缩窄分母至正常）：分母为 AA + Aa = p^2 + 2pq = p(p + 2q) = p(1 + q)。",
            f"第3步（化简分式）：2q/(1+q) = {fmt_frac(carrier_cond)}。",
        ),
    )


def _hb_u07_t01_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        case = rng.choice([
            ("标记了 $^{32}\\text{P}$ 的噬菌体侵染实验若保温时间过短或过长", "无论保温过短还是过长，上清液放射性均会偏高"),
            ("标记了 $^{35}\\text{S}$ 的噬菌体侵染实验若搅拌不够充分", "吸附在细菌表面的蛋白质外壳未完全脱落，导致沉淀物放射性明显偏高"),
        ])
        cond, ans_z = case
        return kc_spec(
            stem_zh=f"在赫尔希-蔡斯 $T_2$ 噬菌体侵染大肠杆菌实验中，若出现「{cond}」的操作偏差，则离心后放射性分布异常的原因是：",
            stem_en=f"In the Hershey-Chase $T_2$ phage experiment, what happens if '{cond}' occurs before centrifugation?",
            correct_zh=ans_z,
            correct_en="Deviated timing or incomplete blending alters radioactivity between supernatant and pellet predictably",
            distractors_zh=[
                "可以用同时含 $^{32}\\text{P}$ 与 $^{35}\\text{S}$ 的普通培养基直接培养噬菌体完成单组标记",
                "离心后放射性异常会证明噬菌体的蛋白质外壳也进入了大肠杆菌内部",
                "搅拌的目的是将大肠杆菌细胞壁击碎并使子代噬菌体提前释放",
            ],
            distractors_en=[
                "Phages can be labeled directly in cell-free isotope broth",
                "Abnormal pellet counts prove phage protein coats entered E. coli",
                "Blending lyses host E. coli cells to release progeny early",
            ],
            misc_codes=("hb_phage_32p_35s_centrifuge_err", "hb_prokaryote_virus_mix", "hb_blank_vs_mutual_control_err"),
            explanation_zh="病毒无独立代谢，须先标大肠杆菌再用其培养噬菌体；$^{32}\\text{P}$ 组上清高因保温过短/过长，$^{35}\\text{S}$ 组沉淀高因搅拌不充分。",
            explanation_en="Phages require pre-labeled E. coli; poor blending keeps $^{35}\\text{S}$ coats in pellet, while too short/long incubation leaves $^{32}\\text{P}$ DNA in supernatant.",
            steps_zh=(
                "第1步（明病毒寄生性）：必须先用同位素标记宿主大肠杆菌。",
                "第2步（分步判搅拌/保温）：搅拌分离外壳与细菌，离心让细菌沉底。",
                "第3步（溯源放射性异常）：分别对应保温时长与搅拌充分度误差。",
            ),
        )
    return kc_spec(
        stem_zh="赫尔希-蔡斯利用 $^{32}\\text{P}$ 和 $^{35}\\text{S}$ 分别标记 $T_2$ 噬菌体侵染大肠杆菌实验，关于标记步骤及正常离心结果的表述正确的是：",
        stem_en="In the Hershey-Chase $^{32}\\text{P}$/$^{35}\\text{S}$ phage experiment, which labeling method and centrifugation result are accurate?",
        correct_zh="先分别用含 $^{32}\\text{P}$、$^{35}\\text{S}$ 的培养基培养大肠杆菌再培养噬菌体；正常离心后 $^{32}\\text{P}$ 组主要在沉淀物、$^{35}\\text{S}$ 组主要在上清液",
        correct_en="Label E. coli first then grow phages; $^{32}\\text{P}$ localizes mainly in pellet, $^{35}\\text{S}$ in supernatant",
        distractors_zh=[
            "用含 $^{32}\\text{P}$ 与 $^{35}\\text{S}$ 的合成培养基直接分别培养噬菌体；两组放射性均主要在沉淀物",
            "搅拌的目的是促进噬菌体 DNA 加速注入宿主菌；$^{35}\\text{S}$ 组证明蛋白质不是遗传物质且被彻底排除了遗传作用",
            "该实验证明了大肠杆菌和 $T_2$ 噬菌体都是以 DNA 作为主要遗传物质",
        ],
        distractors_en=[
            "Culture $T_2$ phage directly in isotopic liquid medium; both isotopes settle in pellet",
            "Blending drives DNA injection; $^{35}\\text{S}$ directly proved proteins have zero genetic role",
            "Proves DNA is the main genetic material in $T_2$ phage",
        ],
        misc_codes=("hb_phage_32p_35s_centrifuge_err", "hb_prokaryote_virus_mix", "hb_exp_conclusion_overreach"),
        explanation_zh="噬菌体为病毒必须寄生大肠杆菌标记；DNA 含 P 注入菌体随沉淀沉降，蛋白含 S 留体外随上清分离；该实验只证明 DNA 是遗传物质，不能说「主要」。",
        explanation_en="$^{32}\\text{P}$-DNA enters host bacteria (pellet), whereas $^{35}\\text{S}$-protein coat stays outside (supernatant).",
        steps_zh=(
            "第1步（确定标记法）：病毒无细胞结构，先标细菌后标噬菌体。",
            "第2步（定位 P 与 S）：P 在 DNA（进细菌沉淀），S 在蛋白（留上清）。",
            "第3步（严谨下结论）：直接证明 DNA 是噬菌体的遗传物质。",
        ),
    )


def _hb_u07_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Strictly antiparallel DNA complement & transcribed mRNA using transcribe_dna_to_mrna
    template_35 = rng.choice(["TACGGCAAT", "TACATGCTA", "TACGGAACT", "TACCGTGCA"])
    template_dir = f"3'-{template_35}-5'"
    mrna_raw = transcribe_dna_to_mrna(template_35)
    mrna_53 = f"5'-{mrna_raw}-3'"
    dna_comp_map = {"A": "T", "T": "A", "G": "C", "C": "G"}
    dna_coding_53 = f"5'-{''.join(dna_comp_map[b] for b in template_35)}-3'"
    wrong_no_rev_mrna = f"5'-{mrna_raw[::-1]}-3'"
    wrong_t_in_mrna = dna_coding_53
    if unseen:
        # Ask 5'->3' mRNA from 5'->3' coding strand
        mrna_from_coding = f"5'-{dna_coding_53[3:-3].replace('T', 'U')}-3'"
        return kc_spec(
            stem_zh=f"已知双链 DNA 某基因片段的非模板链（编码链）序列为 ${dna_coding_53}$。则以另一条互补模板链严格反向平行转录形成的 mRNA 序列（标明 $5'\\to 3'$ 方向）应为：",
            stem_en=f"Given the DNA coding (non-template) strand ${dna_coding_53}$, write the transcribed mRNA strand with explicit polarity:",
            correct_zh=f"${mrna_from_coding}$",
            correct_en=f"${mrna_from_coding}$",
            distractors_zh=[
                f"${wrong_no_rev_mrna}$",
                f"${dna_coding_53}$",
                f"$5'-{template_35.replace('T', 'U')}-3'$",
            ],
            distractors_en=[
                f"${wrong_no_rev_mrna}$",
                f"${dna_coding_53}$",
                f"$5'-{template_35.replace('T', 'U')}-3'$",
            ],
            misc_codes=("hb_dna_base_pair_swap", "hb_strand_dir_unreversed", "hb_transcription_codon_mix"),
            explanation_zh="mRNA 与非模板链（编码链）碱基序列几乎一致且方向同为 $5'\\to 3'$，只需将 DNA 中的 T 替换为 U 即可（注意模板链 $3'\\to 5'$ 与产物反向平行）。",
            explanation_en=f"The $5'\\to 3'$ mRNA shares the same sequence and polarity as the coding strand with T replaced by U: ${mrna_from_coding}$.",
            steps_zh=(
                "第1步（定非模板链关系）：mRNA 与编码链均沿 5'→3' 方向。",
                "第2步（防方向反写）：勿把 3'→5' 模板链直接当正向读取。",
                f"第3步（规范 T 换 U）：得 {mrna_from_coding}。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知某基因的模板链碱基序列为 ${template_dir}$，据此严格按照反向平行原则写出的互补 DNA 链及转录产生的 mRNA 序列分别是：",
        stem_en=f"From DNA template strand ${template_dir}$, give the antiparallel complementary DNA strand and transcribed mRNA:",
        correct_zh=f"互补 DNA 链为 ${dna_coding_53}$，mRNA 为 ${mrna_53}$",
        correct_en=f"Complementary DNA: ${dna_coding_53}$; mRNA: ${mrna_53}$",
        distractors_zh=[
            f"互补 DNA 链为 ${dna_coding_53}$，mRNA 为 ${wrong_t_in_mrna}$",
            f"互补 DNA 链为 $3'-{dna_coding_53[3:-3][::-1]}-5'$，mRNA 为 ${wrong_no_rev_mrna}$",
            f"互补 DNA 链为 $3'-{template_35[::-1]}-5'$，mRNA 为 ${mrna_53}$",
        ],
        distractors_en=[
            f"DNA: ${dna_coding_53}$; mRNA: ${wrong_t_in_mrna}$",
            f"DNA: $3'-{dna_coding_53[3:-3][::-1]}-5'$; mRNA: ${wrong_no_rev_mrna}$",
            f"DNA: $3'-{template_35[::-1]}-5'$; mRNA: ${mrna_53}$",
        ],
        misc_codes=("hb_dna_base_pair_swap", "hb_strand_dir_unreversed", "hb_transcription_codon_mix"),
        explanation_zh="模板链为 $3'\\to 5'$，与之反向平行配对的互补 DNA 链与 mRNA 均为 $5'\\to 3'$；DNA 含 T 不含 U，RNA 含 U 不含 T（A 配 U）。",
        explanation_en=f"Antiparallel synthesis reads template $3'\\to 5'$ to build $5'\\to 3'$ DNA (${dna_coding_53}$) and mRNA (${mrna_53}$).",
        steps_zh=(
            "第1步（锁反向平行）：3'→5' 模板链对应 5'→3' 产物链。",
            "第2步（严守 T/U 界线）：DNA 用 A-T、G-C，RNA 用 A-U、G-C。",
            f"第3步（逐位配对核验）：写出 {dna_coding_53} 与 {mrna_53}。",
        ),
    )


def _hb_u07_t09_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        mut_item = rng.choice(["基因突变（DNA 碱基对的替换、增添或缺失）", "染色体结构变异中的易位（非同源染色体间片段交换）"])
        if "基因突变" in mut_item:
            corr_z = "能产生新的等位基因，是生物变异的根本来源和进化的原材料"
            corr_e = "Creates new alleles and serves as the ultimate source of heritable variation"
            d1_z = "仅能改变原有基因的重新组合方式，绝不会产生新基因"
        else:
            corr_z = "发生在非同源染色体之间，属于染色体结构变异且在光学显微镜下可见"
            corr_e = "Occurs between non-homologous chromosomes as a microscopically visible structural aberration"
            d1_z = "发生在同源染色体非姐妹染色单体之间，属于基因重组"
        return kc_spec(
            stem_zh=f"从分子机制与细胞遗传学角度对比「{mut_item}」与基因重组，下列判断准确的是：",
            stem_en=f"Comparing {mut_item} against genetic recombination, which statement is accurate?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                "只能发生在有性生殖减数分裂过程中，体细胞有丝分裂绝不会发生",
                "光学显微镜下均无法观察到任何变异特征",
            ],
            distractors_en=[
                "Cannot generate new alleles / confuses homologous crossing over with translocation",
                "Restricted strictly to meiosis, zero occurrence in mitosis",
                "Identically invisible under light microscopy",
            ],
            misc_codes=("hb_mutation_vs_recomb_err", "hb_synapsis_crossover_err", "hb_fertilization_recomb_miscon"),
            explanation_zh="基因突变产生新基因，是生物变异根本来源；易位发生在非同源染色体之间（染色体变异），互换发生在同源非姐妹染色单体之间（基因重组）。",
            explanation_en="Mutation creates new alleles; translocation swaps non-homologous segments (chromosomal), whereas crossing over swaps homologous chromatids (recombination).",
            steps_zh=(
                "第1步（判新基因产生能力）：唯独基因突变产生新基因。",
                "第2步（辨同源/非同源）：互换在同源染色体间（重组），易位在非同源间（染色体变异）。",
                "第3步（验显微可见性）：基因层面不可见，染色体层面可见。",
            ),
        )
    return kc_spec(
        stem_zh="关于「基因重组」的两种自然发生途径及其与「基因突变」的本质对比，下列说法正确的是：",
        stem_en="Comparing the two natural routes of genetic recombination with gene mutation, which statement is correct?",
        correct_zh="基因重组主要发生在减数分裂 I 前期与后期，产生新基因型而不产生新基因；唯一产生新基因的是基因突变",
        correct_en="Recombination occurs in meiosis I prophase and anaphase, making new genotypes without new alleles; only mutation makes new alleles",
        distractors_zh=[
            "减数分裂 I 后期非同源染色体自由组合属于染色体数目变异",
            "同源染色体非姐妹染色单体互换与非同源染色体易位均属于基因重组",
            "受精作用过程中雌雄配子的随机结合属于最主要的基因重组方式",
        ],
        distractors_en=[
            "Meiosis I independent assortment is chromosomal number variation",
            "Both homologous crossing over and non-homologous translocation are gene recombination",
            "Random fusion of gametes during fertilization is the main mechanism of gene recombination",
        ],
        misc_codes=("hb_mutation_vs_recomb_err", "hb_synapsis_crossover_err", "hb_fertilization_recomb_miscon"),
        explanation_zh="基因重组发生在减 I 前期（互换）与减 I 后期（自由组合）以及基因工程，不产生新基因；受精随机结合不是基因重组。",
        explanation_en="Recombination shuffles existing alleles in meiosis I prophase/anaphase; fertilization reshuffles zygotes without molecular recombination.",
        steps_zh=(
            "第1步（定重组两时期）：减 I 前期互换 + 减 I 后期自由组合（另加转基因）。",
            "第2步（排非重组事件）：受精随机结合不属基因重组，易位属染色体变异。",
            "第3步（扣本质差异）：重组只创生新基因型，突变才产新基因。",
        ),
    )


def _hb_u08_t01_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        item, inside = rng.choice([
            ("消化酶（如胰蛋白酶）、血红蛋白、呼吸酶", "均不属于内环境成分"),
            ("血浆蛋白、葡萄糖、胰岛素与尿素", "均属于细胞外液的正常组成成分"),
        ])
        return kc_spec(
            stem_zh=f"严格界定人体内环境（细胞外液）组成成分时，下列关于「{item}」归属的判断准确的是：",
            stem_en=f"Strictly classifying human internal environment (extracellular fluid), how are '{item}' categorized?",
            correct_zh=inside,
            correct_en="Correctly distinguishes extracellular internal-environment solutes from intracellular or lumen contents",
            distractors_zh=[
                "凡是存在于人体体腔或细胞内的液体及其溶解物都属于内环境",
                "血红蛋白存在于血浆中，因此属于内环境的重要缓冲成分",
                "唾液、汗液、胃液与组织液一样都属于内环境细胞外液",
            ],
            distractors_en=[
                "All fluids inside the body or inside cells belong to the internal environment",
                "Hemoglobin dissolves in plasma as a core internal-environment buffer",
                "Saliva, sweat, and gastric juice are components of the internal environment",
            ],
            misc_codes=("hb_internal_env_component_err", "hb_osmosis_conc_dir_err", "hb_organelle_membrane_err"),
            explanation_zh="内环境仅指细胞外液（血浆、组织液、淋巴液），不包含细胞内液（呼吸酶、血红蛋白）及直接与外界相通的管腔液（消化道、肺泡、尿液、汗液）。",
            explanation_en="Internal environment strictly equals plasma, interstitial fluid, and lymph, excluding intracellular proteins and lumenal secretions.",
            steps_zh=(
                "第1步（划边界）：内环境 = 血浆 + 组织液 + 淋巴液。",
                "第2步（排胞内）：呼吸酶、血红蛋白在细胞内，排除。",
                "第3步（排外通腔）：消化道、呼吸道管腔与外界相通，排除。",
            ),
        )
    return kc_spec(
        stem_zh="关于人体内环境三大组分（血浆、组织液、淋巴液）之间的单向与双向物质渗透箭头关系，下列描述完全正确的是：",
        stem_en="Which directional transfer network among plasma, interstitial fluid, and lymph is physiologically accurate?",
        correct_zh="血浆与组织液双向渗透；组织液单向渗入毛细淋巴管形成淋巴液；淋巴液经淋巴循环单向回流汇入血浆",
        correct_en="Bidirectional exchange between plasma and interstitial fluid; unidirectional interstitial fluid -> lymph -> plasma",
        distractors_zh=[
            "淋巴液与组织液之间可以双向自由渗入渗出",
            "血浆可直接单向渗入淋巴管后再双向进入组织液",
            "组织液、血浆与淋巴液三者之间均存在完全对称的双向转化箭头",
        ],
        distractors_en=[
            "Lymph and interstitial fluid exchange bidirectionally",
            "Plasma enters lymph vessels directly before entering interstitial fluid",
            "All three fluids convert freely in bidirectional pairs",
        ],
        misc_codes=("hb_internal_env_component_err", "hb_osmosis_conc_dir_err", "hb_organelle_membrane_err"),
        explanation_zh="记忆模型：血浆 ⇄ 组织液 → 淋巴液 → 血浆。毛细淋巴管盲端瓣膜使组织液只能单向入淋巴，最终经左右锁骨下静脉汇入血浆。",
        explanation_en="Lymphatic capillaries have one-way valves allowing interstitial fluid entry only, returning lymph unidirectionally to venous plasma.",
        steps_zh=(
            "第1步（定双向）：血浆与组织液隔毛细血管壁双向交换。",
            "第2步（定两单向）：组织液单向进入淋巴管，淋巴经锁骨下静脉回流血浆。",
            "第3步（排查成分）：区分内环境与消化道、胞内液。",
        ),
    )


def _hb_u08_t04_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        phase = rng.choice(["静息电位（外正内负）", "动作电位上升支（内正外负）"])
        if "静息电位" in phase:
            corr_z = "主要依赖膜内高浓度 $\\text{K}^+$ 通过钾离子通道顺浓度梯度「协助扩散」外流"
            corr_e = "Driven mainly by facilitated diffusion efflux of intracellular $\\text{K}^+$ down its gradient without direct ATP hydrolysis"
            d1_z = "依赖钠钾泵主动运输将 $\\text{K}^+$ 排出膜外直接形成"
        else:
            corr_z = "依赖膜外高浓度 $\\text{Na}^+$ 通过钠离子通道顺浓度梯度「协助扩散」大量内流"
            corr_e = "Driven by facilitated diffusion influx of extracellular $\\text{Na}^+$ through voltage-gated channels without ATP hydrolysis"
            d1_z = "细胞外 $\\text{Na}^+$ 通过主动运输消耗大量 ATP 内流形成"
        return kc_spec(
            stem_zh=f"在神经纤维膜电位变化过程中，形成「{phase}」的直接离子跨膜运输方式及能量需求为：",
            stem_en=f"On an axonal membrane, which transport mechanism and energy profile generate {phase}?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                "离子以自由扩散方式直接穿过磷脂双分子层形成电位反转",
                "动作电位峰值时膜内 $\\text{Na}^+$ 浓度已经超过膜外 $\\text{Na}^+$ 浓度",
            ],
            distractors_en=[
                "Driven directly by ATP-consuming active transport",
                "Simple diffusion of ions across the lipid bilayer",
                "Intracellular $\\text{Na}^+$ concentration exceeds extracellular $\\text{Na}^+$ at peak spike",
            ],
            misc_codes=("hb_action_potential_ion", "hb_transport_energy_carrier", "hb_synapse_one_way_err"),
            explanation_zh="静息时 $\\text{K}^+$ 外流与受刺激时 $\\text{Na}^+$ 内流均顺电化学梯度经通道蛋白进行，属「协助扩散」不耗 ATP；恢复浓度差才需 $\\text{Na}^+-\\text{K}^+$ 泵主动运输。",
            explanation_en="Both resting $\\text{K}^+$ efflux and depolarization $\\text{Na}^+$ influx go down gradients via channels (facilitated diffusion); active $\\text{Na}^+-\\text{K}^+$ pumping restores baseline.",
            steps_zh=(
                "第1步（定内外浓度差）：细胞内高 K+、细胞外高 Na+。",
                "第2步（判跨膜方式）：静息 K+ 外流、兴奋 Na+ 内流均顺浓度走通道，属协助扩散。",
                "第3步（定恢复机制）：钠钾泵主动耗能吸 K+ 排 Na+ 恢复原始梯度。",
            ),
        )
    return kc_spec(
        stem_zh="若人为提高神经元细胞外液的 $\\text{K}^+$ 浓度（或降低细胞外液 $\\text{Na}^+$ 浓度），对神经纤维静息电位绝对值及动作电位峰值的影响分别是：",
        stem_en="Raising extracellular $\\text{K}^+$ or lowering extracellular $\\text{Na}^+$ shifts resting potential magnitude and action potential peak respectively by:",
        correct_zh="高外 $\\text{K}^+$ 使静息电位绝对值变小；低外 $\\text{Na}^+$ 使动作电位峰值降低",
        correct_en="High external $\\text{K}^+$ shrinks resting potential magnitude; low external $\\text{Na}^+$ lowers action potential peak",
        distractors_zh=[
            "高外 $\\text{K}^+$ 使静息电位绝对值增大；低外 $\\text{Na}^+$ 使动作电位峰值升高",
            "高外 $\\text{K}^+$ 仅降低动作电位峰值；静息电位完全不受膜外离子浓度影响",
            "低外 $\\text{Na}^+$ 会导致 $\\text{Na}^+$ 无法内流而使静息电位绝对值翻倍",
        ],
        distractors_en=[
            "High external $\\text{K}^+$ increases resting potential magnitude; low external $\\text{Na}^+$ raises peak",
            "Resting potential is completely independent of extracellular $\\text{K}^+$",
            "Low external $\\text{Na}^+$ doubles resting potential magnitude",
        ],
        misc_codes=("hb_action_potential_ion", "hb_transport_energy_carrier", "hb_osmosis_conc_dir_err"),
        explanation_zh="膜内外 $\\text{K}^+$ 浓度差决定静息电位（外 $\\text{K}^+$ 升高→浓度差减小→$\\text{K}^+$ 外流减少→静息电位绝对值变小）；外 $\\text{Na}^+$ 浓度决定动作电位峰值。",
        explanation_en="Higher extracellular $\\text{K}^+$ narrows the $\\text{K}^+$ gradient (smaller resting magnitude); lower extracellular $\\text{Na}^+$ narrows $\\text{Na}^+$ driving force (lower spike peak).",
        steps_zh=(
            "第1步（查静息主因）：静息电位靠 K+ 外流，高外 K+ 缩窄浓度差，绝对值变小。",
            "第2步（查峰值主因）：动作电位上升支靠 Na+ 内流，低外 Na+ 缩窄浓度差，峰值降低。",
            "第3步（验协助扩散本质）：浓度差决定平衡电位与流幅。",
        ),
    )


def _hb_u08_t09_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        abnormality = rng.choice([
            ("长期摄入严重缺碘饮食导致甲状腺激素（TH）合成受阻", "对下丘脑与垂体负反馈抑制减弱，TSH 升高促甲状腺代偿性增生肿大"),
            ("垂体肿瘤导致促甲状腺激素（TSH）过度持续分泌", "TRH 因 TH 负反馈增强而下降，TH 显著升高导致甲亢症状"),
        ])
        cond, ans_z = abnormality
        return kc_spec(
            stem_zh=f"在下丘脑—垂体—甲状腺分级调节与反馈调节轴中，若机体发生「{cond}」，则 TRH、TSH 与 TH 三者的动态变化趋势是：",
            stem_en=f"In the hypothalamus-pituitary-thyroid axis, how do TRH, TSH, and TH shift under '{cond}'?",
            correct_zh=ans_z,
            correct_en="Negative feedback adjusts upstream TRH/TSH secretion inversely to circulating TH levels",
            distractors_zh=[
                "分级调节只单向放大信号，TH 永远无法对下丘脑与垂体产生反馈抑制",
                "缺碘会导致 TRH 与 TSH 同步大幅下降而使甲状腺逐渐萎缩",
                "下丘脑分泌的 TRH 可直接作用于甲状腺细胞促进 TH 合成",
            ],
            distractors_en=[
                "Hierarchical amplification lacks negative feedback from TH to hypothalamus/pituitary",
                "Iodine deficiency suppresses both TRH and TSH secretions",
                "TRH acts directly on thyroid follicular cells",
            ],
            misc_codes=("hb_hormone_feedback_err", "hb_graded_vs_feedback_axis_err", "hb_concept_wording_causal_gap"),
            explanation_zh="分级放大轴为下丘脑(TRH)→垂体(TSH)→靶腺(TH)；TH 浓度过高时负反馈抑制下丘脑与垂体，过低时抑制减弱导致 TRH/TSH 升高。",
            explanation_en="HPT axis amplifies signals downward (TRH -> TSH -> TH) while circulating TH exerts negative feedback upward on both hypothalamus and pituitary.",
            steps_zh=(
                "第1步（写分级方向）：下丘脑(TRH) → 垂体(TSH) → 甲状腺(TH)。",
                "第2步（看反馈箭头）：TH 升则抑 TRH/TSH；TH 降则反馈减弱使上游升高。",
                "第3步（验靶器官受体）：TRH 靶器官是垂体，并非甲状腺。",
            ),
        )
    axis = rng.choice(["下丘脑—垂体—甲状腺轴", "下丘脑—垂体—性腺轴"])
    return kc_spec(
        stem_zh=f"关于人体「{axis}」中「分级调节」与「负反馈调节」的分工及生理意义，下列说法正确的是：",
        stem_en=f"Within the {axis}, what distinguishes hierarchical regulation from negative feedback?",
        correct_zh="下丘脑→垂体→靶腺属于分级调节，可放大激素调控效应并实现精细调控；靶腺激素抑制下丘脑与垂体分泌属于负反馈调节，维持激素水平稳态",
        correct_en="Hypothalamus -> pituitary -> target gland is hierarchical amplification; target hormone inhibition of upstream glands is negative feedback maintaining homeostasis",
        distractors_zh=[
            "下丘脑、垂体与靶腺之间的双向调控均属于正反馈调节",
            "血糖调节中胰岛 B 细胞分泌胰岛素降血糖也经过「垂体」的分级调节",
            "注射外源过量甲状腺激素后，自身垂体分泌 TSH 的速率会显著上升",
        ],
        distractors_en=[
            "All interactions across the three levels represent positive feedback",
            "Insulin secretion by pancreatic B cells requires pituitary TSH-style hierarchical control",
            "Exogenous thyroid hormone excess stimulates pituitary TSH secretion",
        ],
        misc_codes=("hb_hormone_feedback_err", "hb_graded_vs_feedback_axis_err", "hb_concept_wording_causal_gap"),
        explanation_zh="分级调节放大效应形成多级调控（如甲状腺、性腺、肾上腺皮质轴，注意胰岛不受垂体分级调控）；负反馈使激素水平保持动态稳定。",
        explanation_en="Hierarchical cascades amplify and fine-tune output (thyroid, gonads, adrenal cortex); negative feedback prevents overshoot.",
        steps_zh=(
            "第1步（区分两条路径）：下→垂→靶腺叫分级调节；靶腺反抑下/垂叫负反馈。",
            "第2步（防概念混淆）：胰岛素/胰高血糖素无「垂体」分级轴。",
            "第3步（定生理意义）：分级放大效应，反馈维持稳态。",
        ),
    )


def _hb_u09_t02_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        pathway = rng.choice(["二次免疫（记忆 B 细胞再次接触相同抗原）", "体液免疫中辅助性 T 细胞的作用"])
        if "二次免疫" in pathway:
            corr_z = "记忆 B 细胞迅速增殖分化出大量浆细胞，产生抗体的速度更快、峰值浓度更高"
            corr_e = "Memory B cells rapidly proliferate into plasma cells, producing faster and stronger antibody titers"
            d1_z = "记忆 B 细胞直接合成并大量分泌特异性抗体"
        else:
            corr_z = "接受抗原呈递细胞信息后，其表面特定分子变化并与 B 细胞结合，同时分泌细胞因子促进 B 细胞分裂分化"
            corr_e = "Presents surface co-stimulatory signal to B cells and secretes cytokines driving clonal expansion and differentiation"
            d1_z = "直接裂解被病原体感染的靶细胞并在胞内制造抗体"
        return kc_spec(
            stem_zh=f"在人体特异性体液免疫应答过程中，关于「{pathway}」的细胞机制与特点叙述准确的是：",
            stem_en=f"In human adaptive humoral immunity, which statement accurately describes '{pathway}'?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                "浆细胞具有高度特异性识别抗原的能力并可持续分裂增殖",
                "初次免疫与二次免疫相比，二次免疫中产生抗体的唯一来源仍是初始 B 细胞",
            ],
            distractors_en=[
                "Memory B cells secrete antibodies directly / helper T cells lyse infected cells directly",
                "Plasma cells recognize antigens specifically and proliferate continuously",
                "Antibodies in secondary response originate solely from naive B cells",
            ],
            misc_codes=("hb_immune_humoral_cell", "hb_t_helper_cytotoxic_role_err", "hb_exp_conclusion_overreach"),
            explanation_zh="唯一能分泌抗体的是浆细胞（无识别抗原能力且高度分化不再分裂）；辅助性 T 细胞提供双信号之一及细胞因子；二次免疫主力是记忆细胞。",
            explanation_en="Only plasma cells secrete antibodies (no antigen receptor, terminally differentiated); memory B cells drive rapid secondary bursts.",
            steps_zh=(
                "第1步（锁唯一抗体细胞）：唯独浆细胞产抗体，记忆细胞/B细胞不直接大量分泌。",
                "第2步（判识别能力）：浆细胞表面无抗原受体，不能识别抗原。",
                "第3步（抓二次特征）：更快更强源自记忆细胞快速增殖分化。",
            ),
        )
    return kc_spec(
        stem_zh="按照高中生物学最新规范，B 细胞在体液免疫中被完全激活增殖分化为浆细胞与记忆 B 细胞，需要的「双信号」刺激及辅助物质分别是：",
        stem_en="Which dual activation signals and cytokine cue are required to fully activate B cells into plasma and memory B cells?",
        correct_zh="第一信号为抗原与 B 细胞直接接触；第二信号为辅助性 T 细胞表面特定分子与 B 细胞结合；此外还需辅助性 T 细胞分泌的细胞因子促进",
        correct_en="Signal 1: direct antigen binding to B cell; Signal 2: surface molecules on helper T cells; plus cytokines from helper T cells",
        distractors_zh=[
            "只需辅助性 T 细胞分泌细胞因子即可独立激活 B 细胞，B 细胞无需接触抗原",
            "细胞毒性 T 细胞直接裂解病原体后释放抗体激活 B 细胞",
            "浆细胞直接分裂产生记忆 B 细胞并参与细胞免疫",
        ],
        distractors_en=[
            "Cytokines alone activate B cells without antigen binding",
            "Cytotoxic T cells secrete antibodies to activate B cells",
            "Plasma cells divide to produce memory B cells",
        ],
        misc_codes=("hb_immune_humoral_cell", "hb_t_helper_cytotoxic_role_err", "hb_concept_wording_causal_gap"),
        explanation_zh="人教版新教材明确：激活 B 细胞需要两信号（病原体接触 + 辅助性 T 表面分子变化结合），再在辅助性 T 分泌的细胞因子作用下增殖分化为浆细胞和记忆 B 细胞。",
        explanation_en="B-cell activation requires antigen contact (Signal 1), helper T-cell surface co-stimulation (Signal 2), and helper T cytokines.",
        steps_zh=(
            "第1步（认第一信号）：病原体/抗原与 B 细胞直接接触。",
            "第2步（认第二信号）：辅助性 T 细胞表面特定分子与 B 细胞结合。",
            "第3步（加细胞因子）：辅助性 T 分泌细胞因子助其增殖分化为浆与记忆 B。",
        ),
    )


def _hb_u09_t05_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        setup = rng.choice([
            ("云母片纵向插入胚芽鞘尖端正中，右侧单侧光照", "直立生长"),
            ("锡箔帽罩住胚芽鞘尖端，下部暴露于单侧光照，但尖端下方左侧放置琼脂片、右侧未放", "直立生长"),
        ])
        cond, ans_z = setup
        return kc_spec(
            stem_zh=f"对燕麦胚芽鞘进行如下组合处理：「{cond}」。预测一段时间后该胚芽鞘的生长弯曲方向是：",
            stem_en=f"An oat coleoptile receives treatment: '{cond}'. How will it grow?",
            correct_zh=ans_z,
            correct_en="Grows straight upward because lateral auxin redistribution is prevented or not triggered",
            distractors_zh=[
                "向光弯曲生长",
                "完全停止生长既不伸长也不弯曲",
                "背光弯曲生长",
            ],
            distractors_en=[
                "Bends toward light due to sub-apical light sensing",
                "Stops growing completely",
                "Bends away from light",
            ],
            misc_codes=("hb_auxin_polar_transport", "hb_control_var_multi_change", "hb_blank_vs_mutual_control_err"),
            explanation_zh="胚芽鞘感光部位和横向运输均只在「尖端」；云母片/玻璃片阻断生长素通过，琼脂块可透过，锡箔仅挡光不阻化学物质。",
            explanation_en="Both photoreception and lateral auxin transport occur strictly in the tip; mica blocks auxin passage while foil only blocks light.",
            steps_zh=(
                "第1步（定感光部位）：只有尖端感光；遮尖端等同无单侧光。",
                "第2步（判材料透性）：琼脂可透生长素，云母/玻璃片不透。",
                "第3步（判下部浓度）：两侧浓度均等则直立，背光侧高则弯向对侧。",
            ),
        )
    case = rng.choice([
        ("切除尖端后，在切口右侧放置含适宜浓度生长素的琼脂块（置于完全黑暗中）", "向左弯曲生长"),
        ("将完整胚芽鞘置于以均匀速度连续旋转的暗箱转盘中心，一侧开小窗持续给光", "弯向暗箱小窗方向生长"),
    ])
    cond, ans_z = case
    return kc_spec(
        stem_zh=f"在植物生长素向性实验中，进行「{cond}」处理。判断该胚芽鞘的生长弯曲情况及原因：",
        stem_en=f"Under experimental setup '{cond}', how does the coleoptile grow and why?",
        correct_zh=ans_z,
        correct_en="Bends toward the side with lower auxin",
        distractors_zh=[
            "直立生长",
            "向右弯曲生长",
            "不生长也不弯曲",
        ],
        distractors_en=[
            "Grows strictly upright without curvature",
            "Bends toward the auxin agar block side due to inhibition",
            "Fails to elongate entirely",
        ],
        misc_codes=("hb_auxin_polar_transport", "hb_control_var_multi_change", "hb_auxin_high_inhib_vs_low_prom"),
        explanation_zh="看清谁转与何处高浓：暗箱连同幼苗一起转则幼苗各面受光均匀（直立），若只转暗箱或只转盘而小窗固定不动，随幼苗转每转一次同侧受光或均匀受光，注意辨别「转盘中心小窗随箱转=直立」vs「花盆转箱不动=受光均匀直立」，本例明确小窗方向固定相对于幼苗侧则弯向小窗；右侧放琼脂块右侧高浓促进伸长快，故向左弯。",
        explanation_en="Faster elongation on the higher-auxin side bends the stem toward the opposite side; rotating relative light exposure determines whether one side stays illuminated.",
        steps_zh=(
            "第1步（查有无生长素）：看尖端或含生长素琼脂块是否提供来源。",
            "第2步（比左右分布）：暗中偏置琼脂块导致一侧高浓一侧缺。",
            "第3步（判快慢向弯曲）：茎对生长素促伸长，高侧快→向低侧弯。",
        ),
    )


def _hb_u09_t06_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        phenom = rng.choice([
            ("植物茎的向光性与背地性", "仅体现生长素促进生长"),
            ("植物的根向地性与顶端优势", "既体现低浓度促进又体现高浓度抑制"),
        ])
        name, ans_z = phenom
        return kc_spec(
            stem_zh=f"对照根、芽、茎对生长素敏感度曲线（根 > 芽 > 茎），下列关于「{name}」是否体现高浓度抑制低浓度促进的判断正确的是：",
            stem_en=f"Given auxin sensitivity order (root > shoot bud > stem), how does '{name}' relate to high-concentration inhibition vs low-concentration promotion?",
            correct_zh=ans_z,
            correct_en="Correctly distinguishes biphasic inhibition-promotion from pure promotion",
            distractors_zh=[
                "茎的向光性是因为背光侧生长素浓度过高抑制了细胞伸长",
                "根比茎对生长素的敏感程度更低，所以近地侧高浓度生长素促进根更快生长",
                "植物顶芽产生的生长素通过自由扩散向侧芽运输并促进侧芽发育",
            ],
            distractors_en=[
                "Phototropism occurs because shaded side auxin inhibits stem elongation",
                "Roots are less sensitive than stems, so gravity stimulates bottom root cells faster",
                "Apical auxin moves by simple diffusion to stimulate lateral buds",
            ],
            misc_codes=("hb_auxin_high_inhib_vs_low_prom", "hb_auxin_polar_transport", "hb_graph_axis_unit_misread"),
            explanation_zh="敏感度：根 > 芽 > 茎。判断「抑制」看与对照组(0浓度)相比是否生长更慢：根向地性近地侧受抑、顶端优势侧芽受抑（体现两重性）；茎背光/近地侧均比对侧促得更快（只体现促进）。",
            explanation_en="Inhibition means slower growth than the zero-auxin control (root bottom side, lateral buds); stem shaded/bottom sides are strictly promoted.",
            steps_zh=(
                "第1步（排敏感度）：根 > 芽 > 茎。",
                "第2步（定“抑制”基准）：必须跟无生长素对照(浓度0)比更慢才叫抑制。",
                "第3步（对号入座）：根向地与顶端优势有抑制；茎向光与背地只有促进。",
            ),
        )
    return kc_spec(
        stem_zh="植物根、芽、茎三种器官对同一浓度生长素的反应曲线如图所示（最适浓度约为 $10^{-10}, 10^{-8}, 10^{-4}\\text{ mol/L}$）。若将植物水平放置，根与茎的生长方向及其根本原因是：",
        stem_en="A plant is laid horizontally. With optimal auxin concentrations of $10^{-10}$ (root), $10^{-8}$ (bud), and $10^{-4}\\text{ mol/L}$ (stem), how do root and stem respond?",
        correct_zh="根向地、茎背地生长；重力使近地侧生长素浓度高于远地侧，根近地侧因高浓度抑制而慢、茎近地侧因促进更强而快",
        correct_en="Root bends down and stem bends up; gravity accumulates auxin on the bottom side, inhibiting sensitive root cells while strongly promoting less-sensitive stem cells",
        distractors_zh=[
            "根与茎均向地生长，因近地侧生长素均发挥强促进作用",
            "根背地、茎向地生长，因茎比根对生长素浓度更敏感",
            "根的远地侧生长素浓度高于近地侧从而导致根向下弯曲",
        ],
        distractors_en=[
            "Both bend downward as bottom auxin promotes both",
            "Root bends upward because stems are more sensitive",
            "Gravity drives auxin to the upper side of roots",
        ],
        misc_codes=("hb_auxin_high_inhib_vs_low_prom", "hb_auxin_polar_transport", "hb_graph_axis_unit_misread"),
        explanation_zh="重力使近地侧生长素浓度 > 远地侧（对根和茎都一样！）。由于敏感度 根 > 芽 > 茎，相同较高浓度抑制根近地侧、却强力促进茎近地侧。",
        explanation_en="Gravity increases bottom-side auxin in both organs; roots (high sensitivity) are inhibited there, whereas stems (low sensitivity) elongate faster.",
        steps_zh=(
            "第1步（定重力分布）：横放时近地侧浓度高于远地侧。",
            "第2步（套敏感度差）：根极敏感→近地侧受抑（向下弯）。",
            "第3步（判茎方向）：茎不敏感→近地侧更促（向上弯）。",
        ),
    )


def _hb_u10_t01_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Mark-recapture N = M * n / m exact integers + bias direction
    m_cap, n_recap, m_marked = rng.choice([(40, 50, 10), (60, 45, 15), (50, 48, 12), (80, 45, 18)])
    res = solve_mark_recapture(m_cap, n_recap, m_marked, bias_event="tag_loss")
    n_est = res["estimate"]
    if unseen:
        bias_evt, bias_dir, reason = rng.choice([
            ("标记物在重捕前部分脱落", "偏大", "分母重捕标记数 m 偏小，导致 N = M×n/m 估算值偏大"),
            ("被标记过的动物对捕笼产生记忆而更难被重捕", "偏大", "重捕中标记个体比例降低使 m 偏小，导致 N 估算值偏大"),
            ("鲜艳的标记物导致标记个体更易被天敌捕食（或捕获前死亡）", "偏大", "存活的标记个体减少导致重捕中 m 偏小，N 估算值偏大"),
        ])
        return kc_spec(
            stem_zh=f"调查某保护区某种活动能力强、活动范围大的兽类种群密度时采用标记重捕法（初捕标记 $M={m_cap}$ 只，重捕 $n={n_recap}$ 只）。若发生「{bias_evt}」，则直接按公式算得的估算结果 ${n_est}$ 与真实种群数量相比会：",
            stem_en=f"In mark-recapture ($M={m_cap}$, $n={n_recap}$, naive $N={n_est}$), if '{bias_evt}' occurs, how does estimated $N$ compare to the true population?",
            correct_zh=f"比真实值{bias_dir}",
            correct_en=f"Overestimates true population",
            distractors_zh=[
                "比真实值偏小",
                "对估算结果无系统误差",
                "仅可用样方法逐株计数以完全替代动物种群调查",
            ],
            distractors_en=[
                "Underestimates true population due to inflated $m$",
                "Unbiased because numerator and denominator cancel",
                "Requires replacing mark-recapture with plant quadrat sampling",
            ],
            misc_codes=("hb_mark_recapture_bias", "hb_quadrat_sampling_edge_err", "hb_exp_conclusion_overreach"),
            explanation_zh="公式 $N = \\frac{M\\cdot n}{m}$ 中，无论是标记脱落、动物躲避捕具还是标记后更易死亡，都会导致实际重捕到的标记数 $m$ 偏小，使分母变小从而估算 $N$ 偏大。",
            explanation_en="In $N = M\\cdot n / m$, tag loss, trap-shyness, or higher mortality of marked animals lowers $m$, inflating $N$.",
            steps_zh=(
                "第1步（列核心公式）：N = (M × n) / m。",
                "第2步（判 m 升降）：该事件导致重捕中抓到的标记个体 m 偏小。",
                "第3步（定 N 偏差）：分母 m 变小 → 估算总数 N 偏大。",
            ),
        )
    return kc_spec(
        stem_zh=f"科研人员采用标记重捕法调查某农田黑线姬鼠种群数量：首次捕获并标记 $M = {m_cap}$ 只放回；混匀后第二次捕获 $n = {n_recap}$ 只，其中带标记的为 $m = {m_marked}$ 只。估算种群总数及若标记过重使小鼠更易被捕获会导致偏差分别为：",
        stem_en=f"In a mark-recapture survey, $M = {m_cap}$ mice are marked; later $n = {n_recap}$ are caught with $m = {m_marked}$ marked. Estimated $N$, and bias if heavy tags make marked mice easier to trap:",
        correct_zh=f"估算总数为 ${n_est}$ 只；若标记个体更易被重捕，估算结果偏小",
        correct_en=f"Estimate $N = {n_est}$; easier recapture of marked mice underestimates true $N$",
        distractors_zh=[
            f"估算总数为 ${n_est}$ 只；若标记个体更易被重捕，估算结果偏大",
            f"估算总数为 ${m_cap + n_recap - m_marked}$ 只；估算结果偏小",
            f"估算总数为 ${Fraction(m_cap * m_marked, n_recap)}$ 只；估算结果偏大",
        ],
        distractors_en=[
            f"Estimate $N = {n_est}$; bias is overestimate",
            f"Estimate $N = {m_cap + n_recap - m_marked}$; bias is underestimate",
            f"Estimate $N = {Fraction(m_cap * m_marked, n_recap)}$; overestimate",
        ],
        misc_codes=("hb_mark_recapture_bias", "hb_quadrat_sampling_edge_err", "hb_exp_conclusion_overreach"),
        explanation_zh=f"$N = \\frac{{M\\cdot n}}{{m}} = \\frac{{{m_cap}\\times {n_recap}}}{{{m_marked}}} = {n_est}$ 只；若标记个体更易被重捕，则 $m$ 偏大，分母变大使估算 $N$ 偏小。",
        explanation_en=f"$N = ({m_cap}\\times {n_recap})/{m_marked} = {n_est}$. Trap-happy marked mice inflate $m$, yielding an underestimate.",
        steps_zh=(
            f"第1步（代入公式）：N = ({m_cap} × {n_recap}) / {m_marked} = {n_est}。",
            "第2步（分析重捕倾向）：更易被重捕导致带标记数 m 偏高。",
            "第3步（反向推偏差）：分母偏大 → 估算值偏小。",
        ),
    )


def _hb_u10_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    k_val = rng.choice([400, 600, 800, 1000])
    k_half = k_val // 2
    if unseen:
        target = rng.choice(["害虫（如东亚飞蝗）的有害生物防治", "渔业经济鱼类的可持续最大捕捞"])
        if "害虫" in target:
            corr_z = f"必须在种群数量远低于 $K/2$时尽早防除，避免其跨入增长速率最高的 $K/2$ 暴发点"
            corr_e = f"Control pests well below $K/2$ ($<{k_half}$) before reaching peak growth rate"
            d1_z = f"等害虫数量达到 $K/2$（${k_half}$）后再开始治理，此时治虫效率最高"
        else:
            corr_z = f"捕捞后应使鱼群剩余数量严格维持在 $K/2$（${k_half}$）左右，此时种群增长速率最快、恢复力最强"
            corr_e = f"Maintain post-harvest stock at $K/2$ (${k_half}$) for maximum population regeneration rate"
            d1_z = f"应等鱼群数量达到环境容纳量 $K$（${k_val}$）后一次捕捞到接近 0"
        return kc_spec(
            stem_zh=f"已知某生物种群呈「S」型逻辑斯蒂增长，环境容纳量 $K = {k_val}$。在「{target}」实践应用中，对 $K/2$（即 ${k_half}$）增长速率峰值拐点的正确管理策略是：",
            stem_en=f"A population follows logistic ('S'-shaped) growth with $K = {k_val}$. For {target}, what is the optimal strategy relative to $K/2 = {k_half}$?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                f"种群数量达到 $K$（${k_val}$）时增长速率 $dN/dt$ 达到最大值",
                "S 型曲线中的环境容纳量 $K$ 值是物种固定不变的遗传常数，不受气候与食物影响",
            ],
            distractors_en=[
                "Wait until K/2 to suppress pests / harvest down to near zero from K",
                "Population growth rate peaks at $N = K$",
                "Carrying capacity $K$ is a fixed genetic constant independent of environment",
            ],
            misc_codes=("hb_s_curve_k_half_rate", "hb_graph_axis_unit_misread", "hb_mark_recapture_bias"),
            explanation_zh=f"S 型增长速率 $dN/dt$ 先增后减并在 $N = K/2 = {k_half}$ 时达峰、在 $N = K = {k_val}$ 时降为 0：渔业留至 $K/2$ 可持续高产，害虫则严禁放任升至 $K/2$。",
            explanation_en=f"Growth rate $dN/dt$ peaks at $N = K/2 = {k_half}$ and reaches 0 at $K = {k_val}$. Fisheries leave $K/2$; pest control suppresses well below $K/2$.",
            steps_zh=(
                f"第1步（定拐点数值）：K = {k_val}，速率峰值拐点 K/2 = {k_half}。",
                "第2步（区分增长率与增长速率）：增长速率在 K/2 最大、在 K 为 0。",
                "第3步（套管理目标）：渔业留 K/2，治虫严控在 K/2 之前。",
            ),
        )
    return kc_spec(
        stem_zh=f"某种群在有限环境中呈「S」型增长，其环境容纳量为 $K = {k_val}$。关于其种群数量（$N$）、增长速率（$dN/dt$）与「增长率」变化规律的描述，正确的是：",
        stem_en=f"For a logistic population with carrying capacity $K = {k_val}$, which statement about $N$, growth rate ($dN/dt$), and per-capita growth rate is true?",
        correct_zh=f"增长速率 $dN/dt$ 在 $N = {k_half}$时达到最大，随后逐渐下降并在 $N = {k_val}$ 时降为 $0$；而 J 型增长率恒定且无 $K$ 值",
        correct_en=f"Growth rate $dN/dt$ peaks at $N = {k_half}$ ($K/2$) and drops to $0$ at $K = {k_val}$, whereas J-shaped exponential growth has a constant per-capita rate",
        distractors_zh=[
            f"种群增长速率 $dN/dt$ 与「增长率」同义，均在 $N = {k_half}$ 时最大且此前一直上升",
            f"当 $N = {k_val}$ 时种群出生率为 $0$、死亡率为 $0$，种群个体完全不再繁殖",
            "J 型增长与 S 型增长在到达 $K/2$ 之前的增长速率变化曲线完全重合",
        ],
        distractors_en=[
            "Growth rate and per-capita growth rate are synonymous and both peak at $K/2$",
            "At $N = K$, both birth rate and death rate become zero",
            "Exponential J-curve and logistic S-curve overlap identically up to $K/2$",
        ],
        misc_codes=("hb_s_curve_k_half_rate", "hb_graph_axis_unit_misread", "hb_mark_recapture_bias"),
        explanation_zh="S 型曲线：纵轴增长速率呈先升后降倒 U 型（$K/2$ 峰值，$K$ 点为 $0$）；「增长率」即单位时间净增比例，在 S 型中持续下降至 0；$K$ 点出生率等于死亡率（并非为 0）。",
        explanation_en="Logistic $dN/dt$ peaks at $K/2$ and hits 0 at $K$ (where birth rate = death rate, not 0); per-capita growth rate declines monotonically.",
        steps_zh=(
            "第1步（分清“增长率”与“增长速率”）：速率看斜率(先升后降，K/2 最大)，率看比值(持续降)。",
            f"第2步（读 K 点状态）：N = {k_val} 时出生率 = 死亡率，非 0。",
            "第3步（比 J 与 S）：环境阻力从一开始就存在（两条曲线始终有阴影差）。",
        ),
    )


def _hb_u10_t07_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Assimilation = ingestion - feces; growth = assimilation - resp
    ingestion, feces, resp = rng.choice([(200, 50, 90), (240, 60, 100), (180, 40, 80), (300, 90, 120)])
    assim = Fraction(ingestion) - Fraction(feces)
    growth = assim - Fraction(resp)
    _ = solve_trophic_energy(Fraction(ingestion), Fraction(feces), Fraction(resp), chain_links=1, direction="up", mode="max")
    if unseen:
        return kc_spec(
            stem_zh=f"在某草原生态系统中，第二营养级（兔）摄入植物同化量之外的有机物总能量为 ${ingestion}\\text{{ kJ}}$，排出粪便中的能量为 ${feces}\\text{{ kJ}}$，呼吸作用以热能散失 ${resp}\\text{{ kJ}}$。该营养级「用于自身生长、发育和繁殖的能量」及粪便中能量的正确归属分别是：",
            stem_en=f"Herbivores ingest ${ingestion}\\text{{ kJ}}$, lose ${feces}\\text{{ kJ}}$ in feces, and respire ${resp}\\text{{ kJ}}$. Find growth/reproduction energy and origin of fecal energy:",
            correct_zh=f"生长发育繁殖能量为 ${fmt_frac(growth)}\\text{{ kJ}}$；粪便中 ${feces}\\text{{ kJ}}$ 属于上一营养级流向分解者的能量",
            correct_en=f"Growth/reproduction = ${fmt_frac(growth)}\\text{{ kJ}}$; fecal energy (${feces}\\text{{ kJ}}$) belongs to producers",
            distractors_zh=[
                f"生长发育繁殖能量为 ${ingestion - resp}\\text{{ kJ}}$；粪便能量属于兔自身的同化量",
                f"生长发育繁殖能量为 ${fmt_frac(assim)}\\text{{ kJ}}$；粪便能量属于兔同化量流向分解者的部分",
                f"生长发育繁殖能量为 ${fmt_frac(growth)}\\text{{ kJ}}$；兔散失的热能 ${resp}\\text{{ kJ}}$ 可被生产者重新吸收固定",
            ],
            distractors_en=[
                f"Growth = ${ingestion - resp}\\text{{ kJ}}$; feces belongs to herbivore assimilation",
                f"Growth = ${fmt_frac(assim)}\\text{{ kJ}}$; feces flows from herbivore to decomposers",
                f"Growth = ${fmt_frac(growth)}\\text{{ kJ}}$; heat can be reused by producers",
            ],
            misc_codes=("hb_assimilation_vs_ingestion_err", "hb_net_vs_gross_photo", "hb_energy_flow_10_20_pct"),
            explanation_zh=f"同化量 $=$ 摄入量 $-$ 粪便量 $= {ingestion} - {feces} = {fmt_frac(assim)}\\text{{ kJ}}$；生长发育繁殖 $=$ 同化量 $-$ 呼吸散失 $= {fmt_frac(assim)} - {resp} = {fmt_frac(growth)}\\text{{ kJ}}$。粪便未消化吸收，属上一营养级。",
            explanation_en=f"Assimilation $= {ingestion} - {feces} = {fmt_frac(assim)}\\text{{ kJ}}$; growth/reproduction $= {fmt_frac(assim)} - {resp} = {fmt_frac(growth)}\\text{{ kJ}}$. Feces are unassimilated food from the prior level.",
            steps_zh=(
                f"第1步（扣粪便得同化量）：{ingestion} - {feces} = {fmt_frac(assim)} kJ。",
                f"第2步（扣呼吸得生长繁殖）：{fmt_frac(assim)} - {resp} = {fmt_frac(growth)} kJ。",
                "第3步（判粪便归属）：未吸收进细胞，属于上一营养级。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知某初级消费者的摄入量为 ${ingestion}\\text{{ kJ}}$，粪便量为 ${feces}\\text{{ kJ}}$，呼吸散失热能为 ${resp}\\text{{ kJ}}$。该营养级的「同化量」大小及其两大去向分别为：",
        stem_en=f"A primary consumer has ingestion ${ingestion}\\text{{ kJ}}$, feces ${feces}\\text{{ kJ}}$, and respiration ${resp}\\text{{ kJ}}$. Find assimilation and its two fates:",
        correct_zh=f"同化量为 ${fmt_frac(assim)}\\text{{ kJ}}$，两大去向为「呼吸散失热能（${resp}\\text{{ kJ}}$）」与「用于生长、发育和繁殖（${fmt_frac(growth)}\\text{{ kJ}}$）」",
        correct_en=f"Assimilation = ${fmt_frac(assim)}\\text{{ kJ}}$, partitioned into respiration (${resp}\\text{{ kJ}}$) and growth/reproduction (${fmt_frac(growth)}\\text{{ kJ}}$)",
        distractors_zh=[
            f"同化量为 ${ingestion}\\text{{ kJ}}$，两大去向为粪便量与呼吸散失热能",
            f"同化量为 ${fmt_frac(assim)}\\text{{ kJ}}$，两大去向为呼吸散失与直接全部分配给下一营养级",
            f"同化量为 ${ingestion - resp}\\text{{ kJ}}$，粪便量由初级消费者自身流向分解者",
        ],
        distractors_en=[
            f"Assimilation = ${ingestion}\\text{{ kJ}}$, split into feces and respiration",
            f"Assimilation = ${fmt_frac(assim)}\\text{{ kJ}}$, flowing only to respiration and next consumer",
            f"Assimilation = ${ingestion - resp}\\text{{ kJ}}$, with feces from consumer",
        ],
        misc_codes=("hb_assimilation_vs_ingestion_err", "hb_net_vs_gross_photo", "hb_energy_flow_10_20_pct"),
        explanation_zh=f"同化量 $= {ingestion}-{feces}={fmt_frac(assim)}\\text{{ kJ}}$，分为呼吸消耗（${resp}$）与生长发育繁殖（${fmt_frac(growth)}$）两分支；后者再分流至下一营养级、分解者遗体及未利用。",
        explanation_en=f"Assimilation = ${fmt_frac(assim)}\\text{{ kJ}}$, dividing into respiration heat and growth/reproduction.",
        steps_zh=(
            f"第1步（区分摄入与同化）：同化 = 摄入 - 粪便 = {fmt_frac(assim)} kJ。",
            "第2步（写两分法去向）：1. 呼吸作用以热能散失；2. 用于生长发育和繁殖。",
            "第3步（再细分流）：生长繁殖能量去往下一营养级、分解者及未利用。",
        ),
    )


def _hb_u11_t03_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Microbe dilution plating N = (C / V) * M with valid 30-300 plates vs invalid (<30 or >300)
    counts = rng.choice([(140, 150, 160), (110, 120, 130), (170, 180, 190)])
    dil_exp = rng.choice([4, 5])
    dil_factor = 10 ** dil_exp
    vol = Fraction(1, 10)  # 0.1 mL spread
    res = solve_microbe_count(list(counts), vol, dil_factor)
    mean_c = Fraction(sum(counts), len(counts))
    cfu_ml = res["cfu_per_ml"]
    if unseen:
        # Include an out-of-range plate (e.g., 21 or 385) alongside two valid 30-300 plates to test plate-selection discipline
        c1, c2 = counts[0], counts[1]
        bad_c = rng.choice([18, 360])
        res2 = solve_microbe_count([c1, c2], vol, dil_factor)
        valid_avg = Fraction(c1 + c2, 2)
        valid_cfu = res2["cfu_per_ml"]
        wrong_all_cfu = (Fraction(c1 + c2 + bad_c, 3) / vol) * dil_factor
        return kc_spec(
            stem_zh=f"采用稀释涂布平板法测定土壤样品中活菌数：取稀释倍数为 $10^{{{dil_exp}}}$ 的菌液各 $0.1\\text{{ mL}}$ 分别涂布三个平板，培养后测得菌落数分别为 ${c1}$、${c2}$ 和 ${bad_c}$ 个。若同时在另一组 $10^{{{dil_exp}-1}}$ 稀释度下三个平板均长成片（>300），则应选用的数据及活菌数结果为：",
            stem_en=f"Dilution plating at $10^{{{dil_exp}}}$ ($0.1\\text{{ mL}}$ plated) yields colony counts ${c1}, {c2}, {bad_c}$ (while $10^{{{dil_exp}-1}}$ has $>300$). Choosing valid $30\\text{{--}}300$ plates, find CFU/mL:",
            correct_zh=f"剔除超界平板 ${bad_c}$ 后取 ${c1}$、${c2}$ 均值 ${fmt_frac(valid_avg)}$，得 ${int(valid_cfu)}\\text{{ 个/mL}}$",
            correct_en=f"Exclude out-of-range plate (${bad_c}$), average ${c1}$ & ${c2}$ ($={fmt_frac(valid_avg)}$) -> ${int(valid_cfu)}\\text{{ CFU/mL}}$",
            distractors_zh=[
                f"三个平板全部取均值算出约 ${round(float(wrong_all_cfu))}\\text{{ 个/mL}}$",
                f"未除以涂布体积 $0.1\\text{{ mL}}$，直接按 $C \\times M$ 算出 ${int(valid_avg * dil_factor)}\\text{{ 个/mL}}$",
                "统计结果即为土壤中所有的活菌与死菌总数",
            ],
            distractors_en=[
                f"Average all 3 plates including ${bad_c}$",
                f"Forget dividing by $0.1\\text{{ mL}}$",
                "Measures total live plus dead bacteria",
            ],
            misc_codes=("hb_microbe_culture_dilution_err", "hb_selective_vs_diff_medium_err", "hb_quadrat_sampling_edge_err"),
            explanation_zh=f"稀释涂布平板法严选菌落数在 $30\\text{{--}}300$ 之间的平板取均值（剔除 ${bad_c}$ 后均值 ${fmt_frac(valid_avg)}$），代入 $N = \\frac{{C}}{{V}}\\times M = \\frac{{{fmt_frac(valid_avg)}}}{{0.1}}\\times 10^{{{dil_exp}}} = {int(valid_cfu)}$ 个/mL；死菌不长菌落且两菌紧邻会记为 1 个，故常比真实活菌数偏小。",
            explanation_en=f"Only $30\\text{{--}}300$ CFU plates are averaged (${fmt_frac(valid_avg)}$); $N = (C/V)\\times M = {int(valid_cfu)}$ CFU/mL.",
            steps_zh=(
                f"第1步（选 30-300 平板）：剔除 {bad_c}，均值 C = {fmt_frac(valid_avg)}。",
                "第2步（代入公式）：N = (C / V) × M，注意除以 V = 0.1 mL。",
                f"第3步（定偏差规律）：得 {int(valid_cfu)} 个/mL，常因两菌连生偏小。",
            ),
        )
    return kc_spec(
        stem_zh=f"用梯度稀释法将 $1\\text{{ mL}}$ 菌液稀释 $M = 10^{{{dil_exp}}}$ 倍后，每次吸取 $V = 0.1\\text{{ mL}}$ 涂布 3 个平板，菌落数分别为 ${counts[0]}$、${counts[1]}$、${counts[2]}$。利用活菌数公式 $N = \\frac{{C}}{{V}}\\times M$ 计算每毫升原菌液活菌数为：",
        stem_en=f"At $10^{{{dil_exp}}}$ dilution, $0.1\\text{{ mL}}$ plated onto 3 plates yields ${counts[0]}, {counts[1]}, {counts[2]}$ colonies. Using $N = (C/V)\\times M$, find live bacteria per mL:",
        correct_zh=f"${int(cfu_ml)}\\text{{ 个/mL}}$",
        correct_en=f"${int(cfu_ml)}\\text{{ CFU/mL}}$",
        distractors_zh=[
            f"${int(mean_c * dil_factor)}\\text{{ 个/mL}}$",
            f"${int(mean_c * vol * dil_factor)}\\text{{ 个/mL}}$",
            f"${int(sum(counts) / 0.1 * dil_factor)}\\text{{ 个/mL}}$",
        ],
        distractors_en=[
            f"${int(mean_c * dil_factor)}\\text{{ CFU/mL}}$",
            f"${int(mean_c * vol * dil_factor)}\\text{{ CFU/mL}}$",
            f"${int(sum(counts) / 0.1 * dil_factor)}\\text{{ CFU/mL}}$",
        ],
        misc_codes=("hb_microbe_culture_dilution_err", "hb_selective_vs_diff_medium_err", "hb_quadrat_sampling_edge_err"),
        explanation_zh=f"均值 $C = \\frac{{{counts[0]}+{counts[1]}+{counts[2]}}}{{3}} = {fmt_frac(mean_c)}$，代入 $N = \\frac{{{fmt_frac(mean_c)}}}{{0.1}}\\times 10^{{{dil_exp}}} = {int(cfu_ml)}\\text{{ 个/mL}}$。",
        explanation_en=f"Mean $C = {fmt_frac(mean_c)}$; $N = ({fmt_frac(mean_c)} / 0.1) \\times 10^{{{dil_exp}}} = {int(cfu_ml)}\\text{{ CFU/mL}}$.",
        steps_zh=(
            f"第1步（算 3 板均值）：C = {fmt_frac(mean_c)}（均在 30-300 内）。",
            "第2步（别漏除以涂布体积）：V = 0.1 mL 需作分母，即再乘 10。",
            f"第3步（乘稀释倍数）：{fmt_frac(mean_c)} × 10 × 10^{dil_exp} = {int(cfu_ml)} 个/mL。",
        ),
    )


def _hb_u11_t08_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        screen = rng.choice(["第一次筛选（利用 HAT 特定选择培养基）", "第二次筛选（经克隆化培养后进行专一抗体阳性检测）"])
        if "第一次" in screen:
            corr_z = "淘汰未融合的亲本细胞和同种细胞两两融合体，仅保留 B 淋巴细胞与骨髓瘤细胞融合形成的杂交瘤细胞"
            corr_e = "Eliminates unfused parental cells and homotypic fusions, retaining only B-myeloma hybridomas"
            d1_z = "直接一步筛选出既能无限增殖又能分泌特定单一目标抗体的杂交瘤细胞"
        else:
            corr_z = "从多种杂交瘤细胞中筛选出「只针对目标特定抗原分泌高纯度专一抗体」的目标杂交瘤细胞株"
            corr_e = "Identifies hybridoma clones producing the specific desired antibody via antigen-antibody assay"
            d1_z = "淘汰所有未融合的骨髓瘤细胞和脾脏 B 淋巴细胞"
        return kc_spec(
            stem_zh=f"在单克隆抗体制备工程流程中，针对「{screen}」的具体筛选对象与实验目的表述准确的是：",
            stem_en=f"During monoclonal antibody production, what is the exact target and purpose of '{screen}'?",
            correct_zh=corr_z,
            correct_en=corr_e,
            distractors_zh=[
                d1_z,
                "通过加入聚乙二醇（PEG）或灭活病毒完成全部筛选过程",
                "所得单克隆抗体仍属于血清提取物，特异性低于传统多克隆抗体",
            ],
            distractors_en=[
                "Selects specific antibody-secreting clones in a single HAT step / merely removes unfused parental cells",
                "PEG or inactivated virus accomplishes both screening stages",
                "Monoclonal antibodies have lower specificity than polyclonal antiserum",
            ],
            misc_codes=("hb_animal_cell_mab_screen_err", "hb_immune_humoral_cell", "hb_selective_vs_diff_medium_err"),
            explanation_zh="两次筛选严分：第一次用特定选择培养基（HAT）仅筛出「杂交瘤细胞」（暂不区分具体抗体特异性）；第二次用克隆化培养+专一抗体检测才锁定产特定抗体的目标株。",
            explanation_en="Screen 1 (selective HAT medium) isolates hybridomas from parentals/homofusions; Screen 2 (cloning + ELISA) isolates the specific antibody-producing clone.",
            steps_zh=(
                "第1步（辨第一次筛选）：HAT 选择培养基去未融合及同种融合，留杂交瘤。",
                "第2步（辨第二次筛选）：克隆化培养 + 抗原抗体阳性检测，定专一抗体株。",
                "第3步（抓两重优势）：既能迅速大量增殖，又只分泌单一特定抗体。",
            ),
        )
    return kc_spec(
        stem_zh="将经特定抗原免疫后的小鼠 B 淋巴细胞与骨髓瘤细胞诱导融合制备单克隆抗体，关于两次筛选及其先后逻辑的完整排序，正确的是：",
        stem_en="After fusing immunized mouse B lymphocytes with myeloma cells, which two-stage screening sequence yields monoclonal antibodies?",
        correct_zh="先用选择培养基筛出杂交瘤细胞，再进行克隆化培养和抗体阳性检测以筛出能产生所需抗体的杂交瘤细胞",
        correct_en="First select hybridomas in selective medium, then perform clonal culture and antibody-positivity screening for the target specificity",
        distractors_zh=[
            "先做抗体阳性检测筛选出目标 B 细胞，再放入选择培养基诱导自发融合",
            "融合后只出现 B-骨髓瘤杂交瘤细胞一种类型，只需一次筛选即可直接大量培养",
            "直接从免疫小鼠血清中用一次选择培养基即可纯化获得单克隆抗体",
        ],
        distractors_en=[
            "Perform antibody screening first, then selective medium fusion",
            "Only B-myeloma hybridomas form after PEG fusion, requiring one screen",
            "Purify directly from immunized mouse serum with one selective plate",
        ],
        misc_codes=("hb_animal_cell_mab_screen_err", "hb_immune_humoral_cell", "hb_selective_vs_diff_medium_err"),
        explanation_zh="融合后体系存在 5 类细胞（B、骨髓瘤、B-B、瘤-瘤、B-瘤）：第一次选择培养基淘汰前 4 类留下 B-瘤；因体内产生多种 B 细胞，须第二次克隆化+抗体检测锁定专一目标。",
        explanation_en="Fusion yields 5 cell classes; Screen 1 isolates B-myeloma hybridomas, and Screen 2 selects the clone reactive to the immunizing antigen.",
        steps_zh=(
            "第1步（盘融合后 5 类细胞）：B、瘤、B-B、瘤-瘤、杂交瘤。",
            "第2步（第 1 筛：选择培养基）：只留 B-瘤杂交瘤细胞。",
            "第3步（第 2 筛：克隆化+抗体检测）：只留分泌特定抗体的单株。",
        ),
    )


def _hb_u12_t02_s2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Double digestion enzyme selection avoiding ori / all markers / target gene, producing distinct sticky ends
    from deeptutor.services.practice.stem_verifiers.biology import solve_plasmid_digest_and_gel

    plasmid_len = 4000
    ori_range = (0, 600)
    sites = {"EcoRI": [1200], "BamHI": [1800], "HindIII": [1500], "PstI": [200], "SalI": [2800]}
    markers = {"AmpR": (1000, 1450), "TetR": (1650, 2200), "KanR": (2500, 3200)}
    overhangs = {"EcoRI": "AATT", "BamHI": "GATC", "HindIII": "AGCT", "PstI": "TGCA", "SalI": "TCGA"}
    res_good = solve_plasmid_digest_and_gel(
        plasmid_len, sites, 900, ["BamHI", "HindIII"], markers,
        enzyme_overhangs=overhangs, ori_range=ori_range,
    )
    if unseen:
        # Ask why single-enzyme cut or cutting ori / all markers fails
        bad_pair, bad_reason = rng.choice([
            ("PstI + BamHI", "PstI 切点位于复制原点内，会破坏质粒自主复制能力"),
            ("EcoRI + BamHI + SalI", "同时破坏 AmpR、TetR 与 KanR 全部三个标记基因，导致无法筛选"),
            ("仅用 EcoRI 单酶切", "目的基因与质粒均会产生相同黏性末端，易发生自身环化及反向连接"),
        ])
        return kc_spec(
            stem_zh=f"已知环状质粒长 $4000\\text{{ bp}}$，复制原点在 $0\\text{{--}}600\\text{{ bp}}$，含 $\\text{{Amp}}^\\text{{R}}(1000\\text{{--}}1450)$、$\\text{{Tet}}^\\text{{R}}(1650\\text{{--}}2200)$、$\\text{{Kan}}^\\text{{R}}(2500\\text{{--}}3200)$，酶切位点为 PstI($200$)、EcoRI($1200$)、HindIII($1500$)、BamHI($1800$)、SalI($2800$)。若拟采用「{bad_pair}」切割质粒，该方案存在的关键缺陷是：",
            stem_en=f"On a $4000\\text{{ bp}}$ plasmid (ori $0\\text{{--}}600$, $\\text{{Amp}}^\\text{{R}}$ $1000\\text{{--}}1450$, $\\text{{Tet}}^\\text{{R}}$ $1650\\text{{--}}2200$, $\\text{{Kan}}^\\text{{R}}$ $2500\\text{{--}}3200$; sites PstI $200$, EcoRI $1200$, HindIII $1500$, BamHI $1800$, SalI $2800$), why does '{bad_pair}' fail?",
            correct_zh=bad_reason,
            correct_en="Violates dual-digest selection rules",
            distractors_zh=[
                "该方案产生的黏性末端均无法被 DNA 连接酶识别",
                "质粒越短越不利于导入大肠杆菌，故不能切除任何片段",
                "DNA 连接酶只连接平末端而不能连接不同限制酶切出的末端",
            ],
            distractors_en=[
                "DNA ligase cannot join sticky ends from these enzymes",
                "Plasmids must retain 100% length without fragment excision",
                "DNA ligase joins only blunt ends",
            ],
            misc_codes=("hb_restrict_enzyme_rev_cut", "hb_antibiotic_screen_invert", "hb_pcr_cycle_count_electro_err"),
            explanation_zh="完美双酶切 4 原则：1. 不破复制原点与启动/终止子；2. 不破坏目的基因自身内部；3. 至少保留 1 个完整标记基因供筛选；4. 用两种不同黏性末端的酶防自连和反接。",
            explanation_en="Valid double digest preserves ori, preserves at least one selection marker, avoids internal gene cleavage, and generates distinct sticky ends.",
            steps_zh=(
                "第1步（查复制原点）：切点避开 ori (0-600 bp)。",
                "第2步（查标记基因）：不可同时切毁全部抗生素抗性基因。",
                "第3步（查单/双末端）：单酶切易自身环化及反向插入。",
            ),
        )
    # Good double digest using BamHI (1800, cuts TetR) + HindIII (1500, intergenic), keeping AmpR & KanR intact -> recombinant bands!
    # Wait: BamHI (1800) + HindIII (1500) leaves vector backbone = 4000 - 300 = 3700 bp, plus 900 bp insert = 4600 bp total recombinant plasmid!
    recomb_size = res_good["recomb_bands_desc"][0]
    assert res_good["valid_double_digest"] and res_good["surviving_markers"].get("AmpR")
    return kc_spec(
        stem_zh="某环状质粒（$4000\\text{ bp}$，复制原点 $0\\text{--}600$）含 $\\text{Amp}^\\text{R}(1000\\text{--}1450)$ 与 $\\text{Tet}^\\text{R}(1650\\text{--}2200)$，酶切位点为 PstI($200$)、EcoRI($1200$)、HindIII($1500$)、BamHI($1800$)。现欲定向插入 $900\\text{ bp}$ 目的基因且防止载体自身环化并保留至少一个筛选标记，应选用的最佳双酶组合及重组质粒总长度为：",
        stem_en="On a $4000\\text{ bp}$ plasmid (ori $0\\text{--}600$, $\\text{Amp}^\\text{R}$ $1000\\text{--}1450$, $\\text{Tet}^\\text{R}$ $1650\\text{--}2200$; sites PstI $200$, EcoRI $1200$, HindIII $1500$, BamHI $1800$), choose the optimal double-digest pair for directional $900\\text{ bp}$ insertion and compute recombinant size:",
        correct_zh=f"选用 HindIII + BamHI 双酶切，重组质粒总长为 ${recomb_size}\\text{{ bp}}$",
        correct_en=f"HindIII + BamHI, giving a ${recomb_size}\\text{{ bp}}$ recombinant plasmid",
        distractors_zh=[
            f"选用 EcoRI + BamHI 双酶切，重组质粒总长为 ${4000 - 600 + 900}\\text{{ bp}}$",
            "选用 PstI + HindIII 双酶切",
            f"选用 HindIII + BamHI 双酶切，重组质粒总长为 ${4000 + 900}\\text{{ bp}}$",
        ],
        distractors_en=[
            f"EcoRI + BamHI yielding ${4000 - 600 + 900}\\text{{ bp}}$ with both markers intact",
            "PstI + HindIII keeping both antibiotic markers intact",
            f"HindIII + BamHI yielding ${4000 + 900}\\text{{ bp}}$ with no excised backbone fragment",
        ],
        misc_codes=("hb_restrict_enzyme_rev_cut", "hb_antibiotic_screen_invert", "hb_pcr_cycle_count_electro_err"),
        explanation_zh=f"PstI(200)破坏 ori 淘汰；EcoRI(1200)破坏 $\\text{{Amp}}^\\text{{R}}$ 且 BamHI(1800)破坏 $\\text{{Tet}}^\\text{{R}}$，双用会全毁抗性基因淘汰；唯独 HindIII(1500)+BamHI(1800) 保留 $\\text{{Amp}}^\\text{{R}}$ 与 ori，切去 $1800-1500=300\\text{{ bp}}$ 并插入 $900\\text{{ bp}}$，总长 $4000-300+900={recomb_size}\\text{{ bp}}$。",
        explanation_en=f"PstI cuts ori; EcoRI+BamHI destroys both markers. HindIII+BamHI keeps $\\text{{Amp}}^\\text{{R}}$, removes $300\\text{{ bp}}$, and inserts $900\\text{{ bp}}$ -> ${recomb_size}\\text{{ bp}}$.",
        steps_zh=(
            "第1步（逐位排禁区）：PstI 毁 ori；EcoRI+BamHI 同毁两抗性。",
            "第2步（定双酶组）：选 HindIII(1500) + BamHI(1800)，留 AmpR 毁 TetR。",
            f"第3步（算重组总长）：4000 - (1800 - 1500) + 900 = {recomb_size} bp。",
        ),
    )


def _hb_u12_t06_s3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # PCR exponential formula: total 2^n, exact target 2^n - 2n, primers 2^(n+1) - 2
    n_cyc = rng.choice([3, 4, 5])
    res = solve_pcr_and_primer(n_cyc, n0=1, template_mode="long_genomic")
    total_dna = res["total_dna"]
    exact_dna = res["target_len"]
    primers_used = res["cum_primers"]
    if unseen:
        # When starting directly with purified exact-length fragment (exact_target), ALL 2^n copies are exact length!
        n_cyc_u = rng.choice([4, 5])
        res_u = solve_pcr_and_primer(n_cyc_u, n0=1, template_mode="exact_target")
        return kc_spec(
            stem_zh=f"若以 1 个「已经切下且两端齐平的纯目的基因片段」作为初始模板（而非长基因组 DNA）进行 ${n_cyc_u}$ 轮 PCR 扩增，则扩增结束后所得总双链 DNA 数与等长目标片段数分别为：",
            stem_en=f"Starting PCR with 1 already-isolated exact-length target DNA fragment (not long genomic DNA) for ${n_cyc_u}$ cycles, find total dsDNA copies and exact-length target copies:",
            correct_zh=f"总 DNA 为 ${res_u['total_dna']}$ 个，等长目标片段也为 ${res_u['target_len']}$ 个",
            correct_en=f"Total dsDNA: ${res_u['total_dna']}$; exact-length target: ${res_u['target_len']}$",
            distractors_zh=[
                f"总 DNA 为 ${res_u['total_dna']}$ 个，等长目标片段为 ${res_u['total_dna'] - 2 * n_cyc_u}$ 个",
                f"总 DNA 为 ${res_u['total_dna']}$ 个，共消耗引物 ${res_u['total_dna']}$ 个",
                f"需要等到第 3 轮才能首次出现 ${res_u['target_len']}$ 个等长片段",
            ],
            distractors_en=[
                f"Total ${res_u['total_dna']}$; exact-length ${res_u['total_dna'] - 2 * n_cyc_u}$",
                f"Total ${res_u['total_dna']}$; primers consumed ${res_u['total_dna']}$",
                "Exact-length copies appear only starting at cycle 3",
            ],
            misc_codes=("hb_pcr_cycle_count_electro_err", "hb_free_dntp_formula", "hb_pcr_primer_dir_err"),
            explanation_zh=f"当初始模板本身就是纯目的基因短片段时，每轮延伸都精准止于末端，第 {n_cyc_u} 轮所有 $2^{{{n_cyc_u}}}={res_u['total_dna']}$ 条均为等长片段，套 $2^n-2n$ 仅适用于长基因组模板。",
            explanation_en=f"Starting with an already-excised exact fragment yields $2^{{{n_cyc_u}}}={res_u['total_dna']}$ exact copies directly ($2^n-2n$ applies only to long genomic templates).",
            steps_zh=(
                "第1步（审初始模板类型）：题目给的是已切平的纯目的片段，非长基因组。",
                f"第2步（判等长比例）：每轮产物均等长，第 {n_cyc_u} 轮共 2^{n_cyc_u} = {res_u['total_dna']} 个。",
                f"第3步（算引物）：每多 1 个双链分子需 2 条新引物，耗 2({res_u['total_dna']}-1) = {res_u['cum_primers']} 个。",
            ),
        )
    return kc_spec(
        stem_zh=f"以 1 个含目的基因的长双链基因组 DNA 分子为初始模板进行 ${n_cyc}$ 轮 PCR 扩增，利用 PCR 指数定量公式，第 ${n_cyc}$ 轮结束后所得等长目标片段数及累计消耗的引物总数分别为：",
        stem_en=f"Starting from 1 long genomic dsDNA template over ${n_cyc}$ PCR cycles, calculate the exact-length target dsDNA copies and cumulative primers consumed:",
        correct_zh=f"等长目标片段数为 ${exact_dna}$ 个（$2^{{{n_cyc}}}-2\\times {n_cyc}$），累计消耗引物 ${primers_used}$ 个（$2^{{{n_cyc}+1}}-2$）",
        correct_en=f"Exact-length copies: ${exact_dna}$ ($2^{{{n_cyc}}}-2\\times {n_cyc}$); total primers: ${primers_used}$ ($2^{{{n_cyc}+1}}-2$)",
        distractors_zh=[
            f"等长目标片段数为 ${total_dna}$ 个，累计消耗引物 ${total_dna * 2}$ 个",
            f"等长目标片段数为 ${total_dna - 2}$ 个，累计消耗引物 ${total_dna - 1}$ 个",
            f"等长目标片段数为 ${exact_dna}$ 个，累计消耗引物 ${exact_dna * 2}$ 个",
        ],
        distractors_en=[
            f"Exact-length: ${total_dna}$; primers: ${total_dna * 2}$",
            f"Exact-length: ${total_dna - 2}$; primers: ${total_dna - 1}$",
            f"Exact-length: ${exact_dna}$; primers: ${exact_dna * 2}$",
        ],
        misc_codes=("hb_pcr_cycle_count_electro_err", "hb_free_dntp_formula", "hb_pcr_primer_dir_err"),
        explanation_zh=f"长基因组模板经 ${n_cyc}$ 轮共得 $2^{{{n_cyc}}}={total_dna}$ 个 DNA，除去 2 个含原模板长链及 $2({n_cyc}-1)$ 个半不等长片段（共 $2n={2*n_cyc}$），等长片段 $=2^n-2n={exact_dna}$ 个（第 3 轮首现 2 个）；新合成单链均由引物引导，耗 $2^{{n+1}}-2={primers_used}$ 个。",
        explanation_en=f"Total dsDNA is $2^{{{n_cyc}}}={total_dna}$; subtracting $2n={2*n_cyc}$ long/overhang duplexes leaves ${exact_dna}$ exact copies. Cumulative primers = $2(2^n-1)={primers_used}$.",
        steps_zh=(
            f"第1步（算总 DNA 数）：2^{n_cyc} = {total_dna} 个。",
            f"第2步（扣非等长链）：等长目标片段 = 2^{n_cyc} - 2×{n_cyc} = {exact_dna} 个。",
            f"第3步（算累计引物）：每条新单链 1 条引物 → 2^{n_cyc+1} - 2 = {primers_used} 个。",
        ),
    )


def _hb_u12_t07_s1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Select upstream & downstream PCR primers reading 5'->3' from flanking duplex ends
    up_top, down_top = rng.choice([("ATGACC", "TGGCTA"), ("ATGGTG", "GACTAG"), ("ATGCCA", "CGATTG")])
    comp = {"A": "T", "T": "A", "G": "C", "C": "G"}
    # Top strand: 5' - [up_top] ... [down_top] - 3'
    # Bottom strand: 3' - [comp(up_top)] ... [comp(down_top)] - 5'
    # Upstream primer binds 3' end of bottom strand (near left) -> extends rightward 5'->3' => identical to up_top (5'-up_top-3')!
    # Downstream primer binds 3' end of top strand (near right, i.e., down_top) -> extends leftward 5'->3' => reverse complement of down_top!
    primer_up = f"5'-{up_top}-3'"
    primer_down = f"5'-{''.join(comp[b] for b in reversed(down_top))}-3'"
    wrong_down_no_rev = f"5'-{''.join(comp[b] for b in down_top)}-3'"
    wrong_up_comp = f"5'-{''.join(comp[b] for b in reversed(up_top))}-3'"
    if unseen:
        site_left = "GAATTC"
        return kc_spec(
            stem_zh=f"若欲在 PCR 扩增目的基因时为产物上游端人为引入 EcoRI 酶切位点（$5'-\\text{{{site_left}}}-3'$），则设计含酶切位点的上游引物时，该保护碱基与识别序列必须连接在引物的哪一端，并解释原因：",
            stem_en=f"To engineer an EcoRI site ($5'-\\text{{{site_left}}}-3'$) at the 5' end of a PCR amplicon, where on the primer must the restriction site be placed and why?",
            correct_zh="必须连在引物的 $5'$ 端，以保证引物 $3'$ 端仍能与目的基因模板严格碱基互补配对并作为延伸起点",
            correct_en="Must be added to the primer's $5'$ end so the $3'$ end remains perfectly complementary to the template for Taq extension",
            distractors_zh=[
                "必须连在引物的 $3'$ 端，因为 Taq 酶只能从游离的 $5'$ 端向 $3'$ 端延伸",
                "可随意连接在引物 $3'$ 端或 $5'$ 端，只要两种引物能互相配对即可",
                "必须与下游引物之间保持高度碱基互补配对以便形成双链环状结构",
            ],
            distractors_en=[
                "Must be added to the $3'$ end because Taq extends $5'\\to 3'$ from the $5'$ end",
                "Either $3'$ or $5'$ end works identically as long as primers self-dimerize",
                "Upstream and downstream primers should be complementary to each other",
            ],
            misc_codes=("hb_pcr_primer_dir_err", "hb_strand_dir_unreversed", "hb_dna_base_pair_swap"),
            explanation_zh="Taq DNA 聚合酶只能从引物游离的 $3'-\\text{OH}$ 端向下游延伸，因此引物 $3'$ 端必须严密匹配模板；酶切位点等悬垂修饰序列只能加在 $5'$ 端。",
            explanation_en="Taq polymerase extends from the primer's $3'$-OH; non-homologous tags like restriction sites must reside at the $5'$ end.",
            steps_zh=(
                "第1步（定延伸起点）：Taq 聚合酶从引物的 3'-OH 端加脱氧核苷酸。",
                "第2步（护 3' 端配对）：3' 端悬垂失配会导致无法有效延伸。",
                "第3步（放修饰端在 5'）：酶切位点+保护碱基一律加在引物 5' 端。",
            ),
        )
    return kc_spec(
        stem_zh=f"已知某双链 DNA 目的基因上链（$5'\\to 3'$）左端序列为 ${up_top}$、右端序列为 ${down_top}$。现用 PCR 完整扩增该基因两端之间序列，按 $5'\\to 3'$ 方向写出上游引物与下游引物的碱基序列：",
        stem_en=f"A dsDNA gene's top strand ($5'\\to 3'$) starts with ${up_top}$ and ends with ${down_top}$. Give the $5'\\to 3'$ upstream and downstream PCR primers:",
        correct_zh=f"上游引物 ${primer_up}$，下游引物 ${primer_down}$",
        correct_en=f"Upstream ${primer_up}$, downstream ${primer_down}$",
        distractors_zh=[
            f"上游引物 ${primer_up}$，下游引物 ${wrong_down_no_rev}$",
            f"上游引物 ${wrong_up_comp}$，下游引物 $5'-{down_top}-3'$",
            f"上游引物 $3'-{''.join(comp[b] for b in up_top)}-5'$，下游引物 ${wrong_down_no_rev}$",
        ],
        distractors_en=[
            f"Upstream ${primer_up}$, downstream ${wrong_down_no_rev}$",
            f"Upstream ${wrong_up_comp}$, downstream $5'-{down_top}-3'$",
            f"Upstream $3'-{''.join(comp[b] for b in up_top)}-5'$, downstream ${wrong_down_no_rev}$",
        ],
        misc_codes=("hb_pcr_primer_dir_err", "hb_strand_dir_unreversed", "hb_dna_base_pair_swap"),
        explanation_zh=f"引物均从 $5'\\to 3'$ 延伸至目标内部：左端上游引物与下链 $3'$ 端互补即同上链 ${primer_up}$；右端下游引物与上链右端 ${down_top}$ 反向互补即 ${primer_down}$。",
        explanation_en=f"Both primers extend $5'\\to 3'$ inward: upstream matches top left (${primer_up}$); downstream is reverse-complement of top right (${primer_down}$).",
        steps_zh=(
            "第1步（定延伸方向）：引物 3' 端必须朝向目的基因内部延伸。",
            f"第2步（定上游引物）：与下链左端配对，序列同上链左端 {primer_up}。",
            f"第3步（定下游引物）：与上链右端 {down_top} 反向互补得 {primer_down}。",
        ),
    )


TEMPLATES.update({
    "h_bio.u01.t03.s2": _hb_u01_t03_s2,
    "h_bio.u01.t06.s2": _hb_u01_t06_s2,
    "h_bio.u02.t02.s1": _hb_u02_t02_s1,
    "h_bio.u02.t05.s1": _hb_u02_t05_s1,
    "h_bio.u02.t09.s1": _hb_u02_t09_s1,
    "h_bio.u03.t02.s1": _hb_u03_t02_s1,
    "h_bio.u03.t07.s3": _hb_u03_t07_s3,
    "h_bio.u03.t08.s2": _hb_u03_t08_s2,
    "h_bio.u04.t02.s1": _hb_u04_t02_s1,
    "h_bio.u04.t05.s1": _hb_u04_t05_s1,
    "h_bio.u05.t02.s1": _hb_u05_t02_s1,
    "h_bio.u05.t03.s1": _hb_u05_t03_s1,
    "h_bio.u06.t01.s1": _hb_u06_t01_s1,
    "h_bio.u06.t01.s2": _hb_u06_t01_s2,
    "h_bio.u06.t02.s1": _hb_u06_t02_s1,
    "h_bio.u06.t02.s3": _hb_u06_t02_s3,
    "h_bio.u06.t03.s1": _hb_u06_t03_s1,
    "h_bio.u06.t03.s3": _hb_u06_t03_s3,
    "h_bio.u06.t05.s2": _hb_u06_t05_s2,
    "h_bio.u06.t06.s2": _hb_u06_t06_s2,
    "h_bio.u06.t06.s4": _hb_u06_t06_s4,
    "h_bio.u06.t07.s2": _hb_u06_t07_s2,
    "h_bio.u06.t08.s1": _hb_u06_t08_s1,
    "h_bio.u06.t08.s3": _hb_u06_t08_s3,
    "h_bio.u06.t09.s1": _hb_u06_t09_s1,
    "h_bio.u06.t10.s1": _hb_u06_t10_s1,
    "h_bio.u06.t10.s3": _hb_u06_t10_s3,
    "h_bio.u06.t11.s2": _hb_u06_t11_s2,
    "h_bio.u06.t12.s2": _hb_u06_t12_s2,
    "h_bio.u07.t01.s2": _hb_u07_t01_s2,
    "h_bio.u07.t02.s2": _hb_u07_t02_s2,
    "h_bio.u07.t09.s3": _hb_u07_t09_s3,
    "h_bio.u08.t01.s1": _hb_u08_t01_s1,
    "h_bio.u08.t04.s1": _hb_u08_t04_s1,
    "h_bio.u08.t09.s1": _hb_u08_t09_s1,
    "h_bio.u09.t02.s1": _hb_u09_t02_s1,
    "h_bio.u09.t05.s3": _hb_u09_t05_s3,
    "h_bio.u09.t06.s2": _hb_u09_t06_s2,
    "h_bio.u10.t01.s3": _hb_u10_t01_s3,
    "h_bio.u10.t02.s2": _hb_u10_t02_s2,
    "h_bio.u10.t07.s2": _hb_u10_t07_s2,
    "h_bio.u11.t03.s2": _hb_u11_t03_s2,
    "h_bio.u11.t08.s2": _hb_u11_t08_s2,
    "h_bio.u12.t02.s2": _hb_u12_t02_s2,
    "h_bio.u12.t06.s3": _hb_u12_t06_s3,
    "h_bio.u12.t07.s1": _hb_u12_t07_s1,
})

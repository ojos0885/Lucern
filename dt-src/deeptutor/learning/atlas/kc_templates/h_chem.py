"""Per-KC parameterized STEM templates for ``h_chem``."""

from __future__ import annotations

from fractions import Fraction
import random

from . import KcSpecFn, KcTemplateSpec, fmt_frac, kc_spec


def _hc_m1_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_mol = rng.choice([2, 3])
    mass = 44 * n_mol
    return kc_spec(stem_zh=f'标准状况或任意状态下，${mass}\\text{{ g}}$ 二氧化碳（$\\text{{CO}}_2$，$M=44\\text{{ g/mol}}$）中含有的氧原子物质的量为：', stem_en=f'How many moles of oxygen atoms are in ${mass}\\text{{ g}}$ of $\\text{{CO}}_2$ ($M=44\\text{{ g/mol}}$)?', correct_zh=f'${2 * n_mol}\\text{{ mol}}$', correct_en=f'${2 * n_mol}\\text{{ mol}}$', distractors_zh=[f'${n_mol}\\text{{ mol}}$', f'${3 * n_mol}\\text{{ mol}}$', f'${4 * n_mol}\\text{{ mol}}$'], distractors_en=[f'${n_mol}\\text{{ mol}}$', f'${3 * n_mol}\\text{{ mol}}$', f'${4 * n_mol}\\text{{ mol}}$'], explanation_zh=f'$n(\\text{{CO}}_2) = \\frac{{{mass}}}{{44}} = {n_mol}\\text{{ mol}}$，每个 $\\text{{CO}}_2$ 分子含 $2$ 个 $\\text{{O}}$ 原子，故 $n(\\text{{O}}) = {2 * n_mol}\\text{{ mol}}$。', explanation_en=f'$n(\\text{{CO}}_2) = {mass}/44 = {n_mol}\\text{{ mol}}$, and each molecule has $2$ O atoms, giving ${2 * n_mol}\\text{{ mol}}$.', misc_codes=('hc_molar_mass_na_unit', 'hc_stp_224_non_gas', 'hc_atom_not_balanced'))


def _hc_m1_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c1 = rng.choice([2, 4, 5])
    v1 = rng.choice([50, 100])
    v_tot = rng.choice([250, 500])
    c2 = Fraction(c1 * v1, v_tot)
    return kc_spec(stem_zh=f'将 ${v1}\\text{{ mL}}\\; {c1}\\text{{ mol/L}}$ 的 $\\text{{NaCl}}$ 溶液加水定容至 ${v_tot}\\text{{ mL}}$，稀释后溶液的物质的量浓度为：', stem_en=f'Dilute ${v1}\\text{{ mL}}$ of ${c1}\\text{{ mol/L}}\\;\\text{{NaCl}}$ to ${v_tot}\\text{{ mL}}$. Final molarity:', correct_zh=f'${float(c2):g}\\text{{ mol/L}}$', correct_en=f'${float(c2):g}\\text{{ mol/L}}$', distractors_zh=[f'${float(c2 * 2):g}\\text{{ mol/L}}$', f'${float(Fraction(c1 * v_tot, v1)):g}\\text{{ mol/L}}$', f'${float(c2 / 2):g}\\text{{ mol/L}}$'], distractors_en=[f'${float(c2 * 2):g}\\text{{ mol/L}}$', f'${float(Fraction(c1 * v_tot, v1)):g}\\text{{ mol/L}}$', f'${float(c2 / 2):g}\\text{{ mol/L}}$'], explanation_zh=f'稀释前后溶质物质的量守恒：$c_1 V_1 = c_2 V_2 \\implies c_2 = \\frac{{{c1}\\times {v1}}}{{{v_tot}}} = {float(c2):g}\\text{{ mol/L}}$。', explanation_en=f'$c_1 V_1 = c_2 V_2$ gives $c_2 = ({c1}\\times {v1})/{v_tot} = {float(c2):g}\\text{{ mol/L}}$.', misc_codes=('hc_conc_dilute_vol_mix', 'hc_molar_mass_na_unit', 'hc_atom_not_balanced'))


def _hc_m1_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    sub = rng.choice(['$\\text{H}_2\\text{O}$', '$\\text{CCl}_4$', '$\\text{SO}_3$'])
    return kc_spec(stem_zh=f'标准状况（$0^\\circ\\text{{C}}, 101\\text{{ kPa}}$）下，$22.4\\text{{ L}}$ 的 {sub} 所含有的分子数：', stem_en=f'At STP ($0^\\circ\\text{{C}}, 101\\text{{ kPa}}$), $22.4\\text{{ L}}$ of {sub} contains:', correct_zh='远大于 $N_A$', correct_en='Much greater than $N_A$', distractors_zh=['恰好等于 $1\\,N_A$ 个分子', '恰好等于 $0.5\\,N_A$ 个分子', '恰好等于 $2\\,N_A$ 个分子'], distractors_en=['Exactly $1\\,N_A$ molecules', 'Exactly $0.5\\,N_A$ molecules', 'Exactly $2\\,N_A$ molecules'], explanation_zh=f'摩尔体积 $22.4\\text{{ L/mol}}$ 仅适用于「标况下的气体」；{sub} 在标况下为液态或固态，密度远大于气体，分子数远超 $N_A$。', explanation_en=f'$22.4\\text{{ L/mol}}$ applies only to gases at STP; {sub} is condensed at STP so $n \\gg 1\\text{{ mol}}$.', misc_codes=('hc_stp_224_non_gas', 'hc_avogadro_tp_cond_miss', 'hc_atom_not_balanced'))


def _hc_m1_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列化学方程式满足原子守恒且计量数为最简整数比的是：', stem_en='Which chemical equation is properly balanced with coprime integer coefficients?', correct_zh='$2\\text{Fe} + 3\\text{Cl}_2 \\stackrel{\\text{点燃}}{=} 2\\text{FeCl}_3$', correct_en='$2\\text{Fe} + 3\\text{Cl}_2 \\to 2\\text{FeCl}_3$', distractors_zh=['$\\text{Fe} + \\text{Cl}_2 \\stackrel{\\text{点燃}}{=} \\text{FeCl}_3$', '$4\\text{Fe} + 6\\text{Cl}_2 \\stackrel{\\text{点燃}}{=} 4\\text{FeCl}_3$', '$2\\text{Fe} + 2\\text{Cl}_2 \\stackrel{\\text{点燃}}{=} 2\\text{FeCl}_2$'], distractors_en=['$\\text{Fe} + \\text{Cl}_2 \\to \\text{FeCl}_3$', '$4\\text{Fe} + 6\\text{Cl}_2 \\to 4\\text{FeCl}_3$', '$2\\text{Fe} + 2\\text{Cl}_2 \\to 2\\text{FeCl}_2$'], explanation_zh='Fe 与强氧化剂 $\\text{Cl}_2$ 反应生成 $\\text{FeCl}_3$，配平后最小整数比为 $2:3:2$。', explanation_en='Iron reacts with $\\text{Cl}_2$ to give $\\text{FeCl}_3$ with coprime coefficients $2:3:2$.', misc_codes=('hc_atom_not_balanced', 'hc_limiting_reagent_miss', 'hc_stp_224_non_gas'))


def _hc_m1_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_h2 = rng.choice([2, 3, 4])
    n_o2 = rng.choice([2, 3])
    if Fraction(n_h2, 2) <= Fraction(n_o2, 1):
        n_h2o = n_h2
        wrong_other = 2 * n_o2
    else:
        n_h2o = 2 * n_o2
        wrong_other = n_h2
    if wrong_other == n_h2o:
        wrong_other = n_h2o + 1
    d_cand = [wrong_other, n_h2 + n_o2, n_h2o + 2, n_h2o + 1, max(1, n_h2o - 1)]
    d_vals: list[int] = []
    for v in d_cand:
        if v != n_h2o and v not in d_vals:
            d_vals.append(v)
        if len(d_vals) == 3:
            break
    return kc_spec(stem_zh=f'在密闭容器中将 ${n_h2}\\text{{ mol}}\\;\\text{{H}}_2$ 与 ${n_o2}\\text{{ mol}}\\;\\text{{O}}_2$ 点燃充分反应（$2\\text{{H}}_2 + \\text{{O}}_2 \\stackrel{{\\text{{点燃}}}}{{=}} 2\\text{{H}}_2\\text{{O}}$），生成 $\\text{{H}}_2\\text{{O}}$ 的物质的量为：', stem_en=f'React ${n_h2}\\text{{ mol}}\\;\\text{{H}}_2$ with ${n_o2}\\text{{ mol}}\\;\\text{{O}}_2$ ($2\\text{{H}}_2 + \\text{{O}}_2 \\to 2\\text{{H}}_2\\text{{O}}$). Moles of $\\text{{H}}_2\\text{{O}}$ formed:', correct_zh=f'${n_h2o}\\text{{ mol}}$', correct_en=f'${n_h2o}\\text{{ mol}}$', distractors_zh=[f'${v}\\text{{ mol}}$' for v in d_vals], distractors_en=[f'${v}\\text{{ mol}}$' for v in d_vals], explanation_zh=f'先比 $n/\\nu$：$\\text{{H}}_2$ 为 ${n_h2}/2$、$\\text{{O}}_2$ 为 ${n_o2}/1$，取较小者为限量反应物计算，生成 ${n_h2o}\\text{{ mol}}\\;\\text{{H}}_2\\text{{O}}$。', explanation_en=f'Compare $n/\\nu$ (${n_h2}/2$ vs ${n_o2}/1$); the smaller ratio limits product to ${n_h2o}\\text{{ mol}}$.', misc_codes=('hc_limiting_reagent_miss', 'hc_atom_not_balanced', 'hc_stp_224_non_gas'))


def _hc_m2_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列物质中属于电解质（本身在水中或熔融态能电离出自由移动离子）的是：', stem_en='Which substance is a true electrolyte?', correct_zh='熔融 $\\text{NaCl}$ 与纯醋酸', correct_en='Molten $\\text{NaCl}$ and pure $\\text{CH}_3\\text{COOH}$', distractors_zh=['氨水混合物与金属铜导线', '$\\text{CO}_2$ 气体与 $\\text{SO}_3$ 气体', '稀盐酸溶液与纯蔗糖晶体'], distractors_en=['Aqueous ammonia mixture and metallic copper', '$\\text{CO}_2$ gas and $\\text{SO}_3$', 'Dilute HCl solution and sucrose'], explanation_zh='电解质必须是化合物且自身能电离；金属单质与溶液（混合物）既非电解质也非非电解质；$\\text{CO}_2$ 水溶液导电是因为生成碳酸，本身是非电解质。', explanation_en='Electrolytes must be pure compounds that self-ionize; solutions/metals are neither, and $\\text{CO}_2$ is a non-electrolyte.', misc_codes=('hc_electrolyte_self_ion', 'hc_weak_electrolyte_split', 'hc_charge_not_balanced'))


def _hc_m2_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列离子方程式书写规范且同时满足原子守恒与电荷守恒的是：', stem_en='Which net ionic equation is properly written and balanced for both atoms and charge?', correct_zh='$\\text{CaCO}_3 + 2\\text{H}^+ = \\text{Ca}^{2+} + \\text{CO}_2\\uparrow + \\text{H}_2\\text{O}$', correct_en='$\\text{CaCO}_3 + 2\\text{H}^+ = \\text{Ca}^{2+} + \\text{CO}_2\\uparrow + \\text{H}_2\\text{O}$', distractors_zh=['$\\text{Fe} + \\text{Fe}^{3+} = 2\\text{Fe}^{2+}$', '$\\text{CO}_3^{2-} + 2\\text{H}^+ = \\text{CO}_2\\uparrow + \\text{H}_2\\text{O}$', '$\\text{CH}_3\\text{COOH} + \\text{OH}^- = \\text{CH}_3\\text{COO}^- + \\text{H}_2\\text{O}$ 错误应拆 $\\text{H}^+$'], distractors_en=['$\\text{Fe} + \\text{Fe}^{3+} = 2\\text{Fe}^{2+}$', '$\\text{CO}_3^{2-} + 2\\text{H}^+ = \\text{CO}_2\\uparrow + \\text{H}_2\\text{O}$', '$\\text{H}^+ + \\text{OH}^- = \\text{H}_2\\text{O}$'], explanation_zh='$\\text{CaCO}_3$ 为难溶物不可拆，且左右电荷均为 $+2$；$\\text{Fe}+2\\text{Fe}^{3+}=3\\text{Fe}^{2+}$ 才满足电荷守恒。', explanation_en='$\\text{CaCO}_3$ is insoluble so stays un-dissociated, and net charge $+2$ balances on both sides.', misc_codes=('hc_weak_electrolyte_split', 'hc_charge_not_balanced', 'hc_electrolyte_self_ion'))


def _hc_m2_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='配平酸性条件下离子反应 $\\_\\text{Fe}^{2+} + \\text{Cl}_2 = \\_\\text{Fe}^{3+} + 2\\text{Cl}^-$，前后 $\\text{Fe}^{2+}$ 与 $\\text{Fe}^{3+}$ 的系数应为：', stem_en='Balance $\\_\\text{Fe}^{2+} + \\text{Cl}_2 \\to \\_\\text{Fe}^{3+} + 2\\text{Cl}^-$ for both atoms and charge. Coefficient of Fe:', correct_zh='$2$', correct_en='$2$', distractors_zh=['$1$', '$3$', '$4$'], distractors_en=['$1$', '$3$', '$4$ (non-coprime)'], explanation_zh='若系数写 $1$，左边电荷 $+2$ 而右边 $+3-2=+1$ 不守恒；取系数 $2$ 时左右电荷均为 $+4$ 且原子守恒。', explanation_en='Coefficient $2$ gives $2(+2) = 2(+3) + 2(-1) = +4$ on both sides.', misc_codes=('hc_charge_not_balanced', 'hc_atom_not_balanced', 'hc_weak_electrolyte_split'))


def _hc_m2_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='向澄清石灰水（含 $\\text{Ca}^{2+}, \\text{OH}^-$）中滴入少量 $\\text{NaHCO}_3$ 溶液（“以少定多”原则），正确的离子方程式为：', stem_en='When a small amount of $\\text{NaHCO}_3$ is added to excess limewater ($\\text{Ca}^{2+}, \\text{OH}^-$), the net ionic equation is:', correct_zh='$\\text{Ca}^{2+} + \\text{OH}^- + \\text{HCO}_3^- = \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$', correct_en='$\\text{Ca}^{2+} + \\text{OH}^- + \\text{HCO}_3^- \\to \\text{CaCO}_3\\downarrow + \\text{H}_2\\text{O}$', distractors_zh=['$\\text{Ca}^{2+} + 2\\text{OH}^- + 2\\text{HCO}_3^- = \\text{CaCO}_3\\downarrow + \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$', '$\\text{OH}^- + \\text{HCO}_3^- = \\text{CO}_3^{2-} + \\text{H}_2\\text{O}$', '$\\text{Ca}^{2+} + 2\\text{HCO}_3^- = \\text{CaCO}_3\\downarrow + \\text{CO}_2\\uparrow + \\text{H}_2\\text{O}$'], distractors_en=['$\\text{Ca}^{2+} + 2\\text{OH}^- + 2\\text{HCO}_3^- \\to \\text{CaCO}_3\\downarrow + \\text{CO}_3^{2-} + 2\\text{H}_2\\text{O}$', '$\\text{OH}^- + \\text{HCO}_3^- \\to \\text{CO}_3^{2-} + \\text{H}_2\\text{O}$', '$\\text{Ca}^{2+} + 2\\text{HCO}_3^- \\to \\text{CaCO}_3\\downarrow + \\text{CO}_2\\uparrow + \\text{H}_2\\text{O}$'], explanation_zh='$\\text{NaHCO}_3$ 少量时设为 $1\\text{ mol}$，只需 $1\\text{ mol OH}^-$ 中和为 $\\text{CO}_3^{2-}$ 并立即与过量 $\\text{Ca}^{2+}$ 沉淀为 $\\text{CaCO}_3$。', explanation_en='Limiting $\\text{HCO}_3^-$ ($1$ eq) reacts $1:1$ with $\\text{OH}^-$ and precipitates completely with excess $\\text{Ca}^{2+}$.', misc_codes=('hc_acid_salt_ratio_err', 'hc_charge_not_balanced', 'hc_weak_electrolyte_split'))


def _hc_m2_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在无色强酸性（含大量 $\\text{H}^+$）水溶液中，下列各组离子能够大量共存的是：', stem_en='In a colorless strongly acidic solution (excess $\\text{H}^+$), which ion set can coexist?', correct_zh='$\\text{Na}^+、\\text{K}^+、\\text{SO}_4^{2-}、\\text{Cl}^-$', correct_en='$\\text{Na}^+, \\text{K}^+, \\text{SO}_4^{2-}, \\text{Cl}^-$', distractors_zh=['$\\text{Na}^+、\\text{CO}_3^{2-}、\\text{Cl}^-、\\text{K}^+$', '$\\text{Cu}^{2+}、\\text{Mg}^{2+}、\\text{NO}_3^-、\\text{SO}_4^{2-}$', '$\\text{Fe}^{2+}、\\text{NO}_3^-、\\text{Na}^+、\\text{Cl}^-$'], distractors_en=['$\\text{Na}^+, \\text{CO}_3^{2-}, \\text{Cl}^-, \\text{K}^+$', '$\\text{Cu}^{2+}, \\text{Mg}^{2+}, \\text{NO}_3^-, \\text{SO}_4^{2-}$', '$\\text{Fe}^{2+}, \\text{NO}_3^-, \\text{Na}^+, \\text{Cl}^-$'], explanation_zh='酸性下 $\\text{CO}_3^{2-}$ 反应放气，$\\text{Fe}^{2+}$ 与 $\\text{H}^++\\text{NO}_3^-$ 发生氧化还原，$\\text{Cu}^{2+}$ 显蓝色违反无色条件。', explanation_en='$\\text{CO}_3^{2-}$ reacts with $\\text{H}^+$, $\\text{Fe}^{2+}$ is oxidized by $\\text{H}^+/\\text{NO}_3^-$, and $\\text{Cu}^{2+}$ is blue.', misc_codes=('hc_ion_coexist_hidden_err', 'hc_weak_electrolyte_split', 'hc_charge_not_balanced'))


def _hc_m3_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在 $\\text{Na}_2\\text{FeO}_4$（高铁酸钠，常用高效水处理剂）中，铁元素 $\\text{Fe}$ 的化合价为：', stem_en='What is the oxidation state of iron in sodium ferrate $\\text{Na}_2\\text{FeO}_4$?', correct_zh='$+6$ 价', correct_en='$+6$', distractors_zh=['$+3$ 价', '$+4$ 价', '$+2$ 价'], distractors_en=['$+3$', '$+4$', '$+2$'], explanation_zh='设 $\\text{Fe}$ 化合价为 $x$，由化合价代数和为零：$2(+1) + x + 4(-2) = 0 \\implies x = +6$。', explanation_en='$2(+1) + x + 4(-2) = 0 \\implies x = +6$.', misc_codes=('hc_ox_state_assign_err', 'hc_oxidant_reductant_swap', 'hc_redox_e_not_balanced'))


def _hc_m3_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在反应 $\\text{Cu} + 4\\text{HNO}_3(\\text{浓}) = \\text{Cu(NO}_3)_2 + 2\\text{NO}_2\\uparrow + 2\\text{H}_2\\text{O}$ 中，被还原的硝酸占全部参加反应硝酸的：', stem_en='In $\\text{Cu} + 4\\text{HNO}_3 \\to \\text{Cu(NO}_3)_2 + 2\\text{NO}_2\\uparrow + 2\\text{H}_2\\text{O}$, what fraction of reacted $\\text{HNO}_3$ acts as oxidizing agent?', correct_zh='$1/2$', correct_en='$1/2$', distractors_zh=['$1/4$', '$1$', '$3/4$'], distractors_en=['$1/4$', '$1$', '$3/4$'], explanation_zh='$4\\text{ mol HNO}_3$ 中有 $2\\text{ mol}$ 化合价不变生成硝酸盐起酸性作用，另 $2\\text{ mol}$ 降为 $+4$ 价 $\\text{NO}_2$ 起氧化作用，占比 $2/4=1/2$。', explanation_en='2 of 4 moles $\\text{HNO}_3$ reduce to $\\text{NO}_2$ (oxidant), while 2 form nitrate salt (acidic): $2/4 = 1/2$.', misc_codes=('hc_oxidant_reductant_swap', 'hc_ox_state_assign_err', 'hc_redox_e_not_balanced'))


def _hc_m3_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_mno4 = rng.choice([1, 2, 3])
    n_fe = 5 * n_mno4
    return kc_spec(stem_zh=f'在酸性条件下用 $\\text{{MnO}}_4^-$ 氧化 $\\text{{Fe}}^{{2+}}$（还原产物为 $\\text{{Mn}}^{{2+}}$，氧化产物为 $\\text{{Fe}}^{{3+}}$），${n_mno4}\\text{{ mol}}\\;\\text{{MnO}}_4^-$ 恰好完全氧化 $\\text{{Fe}}^{{2+}}$ 的物质的量为：', stem_en=f'In acidic solution, $\\text{{MnO}}_4^-$ is reduced to $\\text{{Mn}}^{{2+}}$ while oxidizing $\\text{{Fe}}^{{2+}}$ to $\\text{{Fe}}^{{3+}}$. Moles of $\\text{{Fe}}^{{2+}}$ oxidized by ${n_mno4}\\text{{ mol}}\\;\\text{{MnO}}_4^-$:', correct_zh=f'${n_fe}\\text{{ mol}}$', correct_en=f'${n_fe}\\text{{ mol}}$', distractors_zh=[f'${n_mno4 * 2}\\text{{ mol}}$', f'${n_mno4 * 3}\\text{{ mol}}$', f'${n_mno4 * 7}\\text{{ mol}}$'], distractors_en=[f'${n_mno4 * 2}\\text{{ mol}}$', f'${n_mno4 * 3}\\text{{ mol}}$', f'${n_mno4 * 7}\\text{{ mol}}$'], explanation_zh=f'$\\text{{Mn}}$ 从 $+7\\to+2$ 每摩尔得 $5\\text{{ mol}}\\,e^-$，$\\text{{Fe}}$ 从 $+2\\to+3$ 失 $1\\text{{ mol}}\\,e^-$，由电子守恒需 ${n_mno4}\\times 5 = {n_fe}\\text{{ mol}}\\;\\text{{Fe}}^{{2+}}$。', explanation_en=f'$\\text{{Mn}}(+7\\to +2)$ gains $5e^-$ while $\\text{{Fe}}(+2\\to +3)$ loses $1e^-$, so ${n_mno4}\\times 5 = {n_fe}\\text{{ mol}}$.', misc_codes=('hc_redox_e_not_balanced', 'hc_charge_not_balanced', 'hc_ox_state_assign_err'))


def _hc_m3_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='已知氧化性强弱顺序为 $\\text{Cl}_2 > \\text{Br}_2 > \\text{Fe}^{3+} > \\text{I}_2$。向含等物质的量 $\\text{Fe}^{2+}$ 与 $\\text{I}^-$ 的混合溶液中缓缓通入少量 $\\text{Cl}_2$，最先被氧化的是：', stem_en='Given oxidizing strengths $\\text{Cl}_2 > \\text{Br}_2 > \\text{Fe}^{3+} > \\text{I}_2$, adding a small amount of $\\text{Cl}_2$ to a $\\text{Fe}^{2+}/\\text{I}^-$ mixture oxidizes which species first?', correct_zh='$\\text{I}^-$', correct_en='$\\text{I}^-$', distractors_zh=['$\\text{Fe}^{2+}$', '$\\text{Cl}_2$', '$\\text{Fe}^{2+}$ 与 $\\text{I}^-$ 均等速率同时被氧化'], distractors_en=['$\\text{Fe}^{2+}$', '$\\text{Cl}^-$', 'Both equally'], explanation_zh='氧化性 $\\text{Fe}^{3+} > \\text{I}_2$ 推出还原性 $\\text{I}^- > \\text{Fe}^{2+}$，依据“强者优先”规律，$\\text{I}^-$ 先被 $\\text{Cl}_2$ 氧化为 $\\text{I}_2$。', explanation_en='Since $\\text{Fe}^{3+}$ oxidizes $\\text{I}^-$, $\\text{I}^-$ is the stronger reductant and reacts first with $\\text{Cl}_2$.', misc_codes=('hc_oxidant_reductant_swap', 'hc_ion_coexist_hidden_err', 'hc_redox_e_not_balanced'))


def _hc_m3_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_cl2 = rng.choice([1, 2, 3])
    return kc_spec(stem_zh=f'在歧化反应 $\\text{{Cl}}_2 + 2\\text{{NaOH}} = \\text{{NaCl}} + \\text{{NaClO}} + \\text{{H}}_2\\text{{O}}$ 中，每消耗 ${n_cl2}\\text{{ mol}}\\;\\text{{Cl}}_2$ 转移电子的物质的量为：', stem_en=f'In disproportionation $\\text{{Cl}}_2 + 2\\text{{NaOH}} \\to \\text{{NaCl}} + \\text{{NaClO}} + \\text{{H}}_2\\text{{O}}$, electrons transferred per ${n_cl2}\\text{{ mol}}\\;\\text{{Cl}}_2$:', correct_zh=f'${n_cl2}\\text{{ mol}}$', correct_en=f'${n_cl2}\\text{{ mol}}$', distractors_zh=[f'${2 * n_cl2}\\text{{ mol}}$', f'${fmt_frac(Fraction(n_cl2, 2))}\\text{{ mol}}$', f'${3 * n_cl2}\\text{{ mol}}$'], distractors_en=[f'${2 * n_cl2}\\text{{ mol}}$', f'${fmt_frac(Fraction(n_cl2, 2))}\\text{{ mol}}$', f'${3 * n_cl2}\\text{{ mol}}$'], explanation_zh=f'$1\\text{{ mol}}\\;\\text{{Cl}}_2$ 中一半 $\\text{{Cl}}$ 原子从 $0\\to -1$、另一半从 $0\\to +1$，故每摩尔 $\\text{{Cl}}_2$ 仅转移 $1\\text{{ mol}}\\,e^-$，共 ${n_cl2}\\text{{ mol}}$。', explanation_en='Half the Cl atoms go $0\\to -1$ and half $0\\to +1$, transferring $1\\text{ mol}\\,e^-$ per mole $\\text{Cl}_2$.', misc_codes=('hc_disprop_e_count_err', 'hc_redox_e_not_balanced', 'hc_ox_state_assign_err'))


def _hc_m4_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    z = rng.choice([6, 8, 17])
    n = z + rng.choice([2, 1]) if z != 17 else 20
    a = z + n
    return kc_spec(stem_zh=f'某核素符号记为 $^{{{a}}}_{{{z}}}\\text{{X}}$，则该原子的中子数与核外电子数分别是：', stem_en=f'Find the number of neutrons and electrons in a neutral atom $^{{{a}}}_{{{z}}}\\text{{X}}$:', correct_zh=f'中子数 ${n}$，电子数 ${z}$', correct_en=f'${n}$ neutrons, ${z}$ electrons', distractors_zh=[f'中子数 ${z}$，电子数 ${n}$', f'中子数 ${a}$，电子数 ${z}$', f'中子数 ${n}$，电子数 ${a}$'], distractors_en=[f'${z}$ neutrons, ${n}$ electrons', f'${a}$ neutrons, ${z}$ electrons', f'${n}$ neutrons, ${a}$ electrons'], explanation_zh=f'左下角质子数 $Z={z}$（中性原子电子数等于质子数 ${z}$），质量数 $A={a}$，中子数 $N = A - Z = {a}-{z}={n}$。', explanation_en=f'Atomic number $Z={z}$ gives ${z}$ electrons; neutrons $N = A - Z = {a} - {z} = {n}$.', misc_codes=('hc_molar_mass_na_unit', 'hc_periodic_radius_trend', 'hc_lewis_bond_type_err'))


def _hc_m4_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='同一短周期主族元素从左到右（原子序数递增），其原子半径与最高价氧化物对应水化物的酸性/碱性递变规律是：', stem_en='Across a main-group period from left to right, how do atomic radius and nonmetallic character change?', correct_zh='原子半径逐渐减小，非金属性逐渐增强、最高价含氧酸酸性增强', correct_en='Atomic radius decreases while nonmetallic character and oxyacid acidity increase', distractors_zh=['原子半径逐渐增大，金属性逐渐增强', '原子半径逐渐减小，金属性逐渐增强', '原子半径与最高价含氧酸酸性保持周期内不变'], distractors_en=['Atomic radius increases and metallic character increases', 'Atomic radius decreases and metallic character increases', 'Both properties remain constant across a period'], explanation_zh='同周期电子层数相同，从左到右核电荷数增多对核外电子吸引增强，半径减小、得电子（非金属）能力增强。', explanation_en='Increased nuclear charge within the same shell pulls electrons closer, shrinking radius and boosting nonmetallicity.', misc_codes=('hc_periodic_radius_trend', 'hc_ox_state_assign_err', 'hc_lewis_bond_type_err'))


def _hc_m4_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='比较常见微粒 $\\text{O}^{2-}、\\text{Na}^+、\\text{Mg}^{2+}、\\text{Al}^{3+}$ 的离子半径大小，正确的排序是：', stem_en='Rank ionic radii for isoelectronic ions $\\text{O}^{2-}, \\text{Na}^+, \\text{Mg}^{2+}, \\text{Al}^{3+}$:', correct_zh='$r(\\text{O}^{2-}) > r(\\text{Na}^+) > r(\\text{Mg}^{2+}) > r(\\text{Al}^{3+})$', correct_en='$r(\\text{O}^{2-}) > r(\\text{Na}^+) > r(\\text{Mg}^{2+}) > r(\\text{Al}^{3+})$', distractors_zh=['$r(\\text{Al}^{3+}) > r(\\text{Mg}^{2+}) > r(\\text{Na}^+) > r(\\text{O}^{2-})$', '$r(\\text{Na}^+) > r(\\text{Mg}^{2+}) > r(\\text{Al}^{3+}) > r(\\text{O}^{2-})$', '$r(\\text{O}^{2-}) > r(\\text{Al}^{3+}) > r(\\text{Mg}^{2+}) > r(\\text{Na}^+)$'], distractors_en=['$r(\\text{Al}^{3+}) > r(\\text{Mg}^{2+}) > r(\\text{Na}^+) > r(\\text{O}^{2-})$', '$r(\\text{Na}^+) > r(\\text{Mg}^{2+}) > r(\\text{Al}^{3+}) > r(\\text{O}^{2-})$', '$r(\\text{O}^{2-}) > r(\\text{Al}^{3+}) > r(\\text{Mg}^{2+}) > r(\\text{Na}^+)$'], explanation_zh='四者均为 $10$ 电子结构（电子层数相同），核电荷数越大对核外电子吸引越强、半径越小（序大径小）。', explanation_en='All four are 10-electron isoelectronic ions; higher nuclear charge pulls electrons tighter, reducing radius.', misc_codes=('hc_periodic_radius_trend', 'hc_lewis_bond_type_err', 'hc_atom_not_balanced'))


def _hc_m4_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列化合物中，既含有离子键又含有非极性共价键的离子化合物是：', stem_en='Which ionic compound contains BOTH ionic bonds and a nonpolar covalent bond?', correct_zh='$\\text{Na}_2\\text{O}_2$', correct_en='$\\text{Na}_2\\text{O}_2$', distractors_zh=['$\\text{NaOH}$', '$\\text{MgCl}_2$', '$\\text{H}_2\\text{O}_2$'], distractors_en=['$\\text{NaOH}$', '$\\text{MgCl}_2$', '$\\text{H}_2\\text{O}_2$'], explanation_zh='$\\text{Na}_2\\text{O}_2$ 由 $\\text{Na}^+$ 和过氧根 $\\text{O}_2^{2-}$ 构成离子键，过氧根内部两个氧原子间为非极性共价键。', explanation_en='$\\text{Na}_2\\text{O}_2$ pairs $\\text{Na}^+$ with $\\text{O}_2^{2-}$, which has a nonpolar $\\text{O-O}$ single bond.', misc_codes=('hc_lewis_bond_type_err', 'hc_electrolyte_self_ion', 'hc_periodic_radius_trend'))


def _hc_m4_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='第 VIA 族氢化物 $\\text{H}_2\\text{O}、\\text{H}_2\\text{S}、\\text{H}_2\\text{Se}$ 中，$\\text{H}_2\\text{O}$ 沸点远高于 $\\text{H}_2\\text{S}$ 的根本原因是：', stem_en='Why does $\\text{H}_2\\text{O}$ have a much higher boiling point than $\\text{H}_2\\text{S}$ and $\\text{H}_2\\text{Se}$?', correct_zh='$\\text{H}_2\\text{O}$ 分子间存在较强的氢键', correct_en='Strong intermolecular hydrogen bonding between $\\text{H}_2\\text{O}$ molecules', distractors_zh=['$\\text{O-H}$ 共价键键能比 $\\text{S-H}$ 键更强', '$\\text{H}_2\\text{O}$ 相对分子质量大于 $\\text{H}_2\\text{S}$', '$\\text{H}_2\\text{O}$ 分子内的共价键在汽化时断裂'], distractors_en=['$\\text{O-H}$ covalent bond is stronger than $\\text{S-H}$', '$\\text{H}_2\\text{O}$ has a larger molar mass than $\\text{H}_2\\text{S}$', 'Intramolecular $\\text{O-H}$ bonds break upon boiling'], explanation_zh='沸点取决于分子间作用力；$\\text{H}_2\\text{O}$ 分子间存在氢键使汽化需克服额外能量（共价键键能决定热稳定性而非沸点）。', explanation_en='Boiling depends on intermolecular forces: $\\text{H}_2\\text{O}$ forms strong intermolecular hydrogen bonds.', misc_codes=('hc_lewis_bond_type_err', 'hc_periodic_radius_trend', 'hc_atom_not_balanced'))


def _hc_m5_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    dh1 = rng.choice([-110, -280])
    dh2 = rng.choice([-283, -113])
    dh_tot = dh1 + dh2
    return kc_spec(stem_zh=f'已知热化学反应① $\\text{{A}}(g)\\to \\text{{B}}(g)\\;\\Delta H_1 = {dh1}\\text{{ kJ/mol}}$，② $\\text{{B}}(g)\\to \\text{{C}}(g)\\;\\Delta H_2 = {dh2}\\text{{ kJ/mol}}$。由盖斯定律，反应 $\\text{{A}}(g)\\to \\text{{C}}(g)$ 的 $\\Delta H$ 为：', stem_en=f'Given $\\text{{A}}\\to\\text{{B}}$ ($\\Delta H_1={dh1}\\text{{ kJ/mol}}$) and $\\text{{B}}\\to\\text{{C}}$ ($\\Delta H_2={dh2}\\text{{ kJ/mol}}$), find $\\Delta H$ for $\\text{{A}}\\to\\text{{C}}$:', correct_zh=f'${dh_tot}\\text{{ kJ/mol}}$', correct_en=f'${dh_tot}\\text{{ kJ/mol}}$', distractors_zh=[f'${dh1 - dh2}\\text{{ kJ/mol}}$', f'${-dh_tot}\\text{{ kJ/mol}}$', f'${dh2 - dh1}\\text{{ kJ/mol}}$'], distractors_en=[f'${dh1 - dh2}\\text{{ kJ/mol}}$', f'${-dh_tot}\\text{{ kJ/mol}}$', f'${dh2 - dh1}\\text{{ kJ/mol}}$'], explanation_zh=f'由盖斯定律，两步反应相加消去中间产物 $\\text{{B}}$：$\\Delta H = \\Delta H_1 + \\Delta H_2 = {dh1} + ({dh2}) = {dh_tot}\\text{{ kJ/mol}}$。', explanation_en=f"By Hess's law, adding the two steps gives $\\Delta H = {dh1} + ({dh2}) = {dh_tot}\\text{{ kJ/mol}}$.", misc_codes=('hc_hess_law_rev_sign', 'hc_thermochem_state_coef', 'hc_eq_solid_in_k_expr'))


def _hc_m5_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    v_n2 = rng.choice([0.2, 0.3, 0.4])
    v_nh3 = round(2 * v_n2, 2)
    return kc_spec(stem_zh=f'在合成氨反应 $\\text{{N}}_2(g) + 3\\text{{H}}_2(g) \\rightleftharpoons 2\\text{{NH}}_3(g)$ 中，测得某段时间内 $v(\\text{{N}}_2) = {v_n2:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$，则用 $\\text{{NH}}_3$ 表示的平均反应速率 $v(\\text{{NH}}_3)$ 为：', stem_en=f'For $\\text{{N}}_2 + 3\\text{{H}}_2 \\rightleftharpoons 2\\text{{NH}}_3$, if $v(\\text{{N}}_2) = {v_n2:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$, find $v(\\text{{NH}}_3)$:', correct_zh=f'${v_nh3:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$', correct_en=f'${v_nh3:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$', distractors_zh=[f'${v_n2:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$', f'${round(3 * v_n2, 2):g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$', f'${round(v_n2 / 2, 2):g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$'], distractors_en=[f'${v_n2:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$', f'${round(3 * v_n2, 2):g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$', f'${round(v_n2 / 2, 2):g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$'], explanation_zh=f'同一反应中各物质速率之比等于化学计量数之比：$v(\\text{{NH}}_3) = 2v(\\text{{N}}_2) = {v_nh3:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$。', explanation_en=f'Rates scale with stoichiometric coefficients: $v(\\text{{NH}}_3) = 2v(\\text{{N}}_2) = {v_nh3:g}\\text{{ mol/(L}}\\cdot\\text{{min)}}$.', misc_codes=('hc_rate_inert_gas_err', 'hc_lechatelier_temp_dir', 'hc_eq_solid_in_k_expr'))


def _hc_m5_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='对于可逆反应 $\\text{C}(s) + \\text{H}_2\\text{O}(g) \\rightleftharpoons \\text{CO}(g) + \\text{H}_2(g)$，其化学平衡常数 $K$ 的正确表达式为：', stem_en='Write the equilibrium constant $K$ for $\\text{C}(s) + \\text{H}_2\\text{O}(g) \\rightleftharpoons \\text{CO}(g) + \\text{H}_2(g)$:', correct_zh='$K = \\frac{c(\\text{CO})\\cdot c(\\text{H}_2)}{c(\\text{H}_2\\text{O})}$', correct_en='$K = \\frac{[\\text{CO}][\\text{H}_2]}{[\\text{H}_2\\text{O}]}$', distractors_zh=['$K = \\frac{c(\\text{CO})\\cdot c(\\text{H}_2)}{c(\\text{C})\\cdot c(\\text{H}_2\\text{O})}$', '$K = \\frac{c(\\text{H}_2\\text{O})}{c(\\text{CO})\\cdot c(\\text{H}_2)}$', '$K = \\frac{c(\\text{CO}) + c(\\text{H}_2)}{c(\\text{H}_2\\text{O})}$'], distractors_en=['$K = \\frac{[\\text{CO}][\\text{H}_2]}{[\\text{C}][\\text{H}_2\\text{O}]}$', '$K = \\frac{[\\text{H}_2\\text{O}]}{[\\text{CO}][\\text{H}_2]}$', '$K = \\frac{[\\text{CO}] + [\\text{H}_2]}{[\\text{H}_2\\text{O}]}$'], explanation_zh='化学平衡常数表达式中必须剔除纯固体（$\\text{C}(s)$）与纯液体，仅写入气相/溶液组分浓度幂之积。', explanation_en='Pure solids like $\\text{C}(s)$ have unit activity and are omitted from $K$.', misc_codes=('hc_eq_solid_in_k_expr', 'hc_lechatelier_temp_dir', 'hc_thermochem_state_coef'))


def _hc_m5_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='对于合成氨平衡 $\\text{N}_2(g) + 3\\text{H}_2(g) \\rightleftharpoons 2\\text{NH}_3(g)\\;(\\Delta H < 0)$，下列条件改变能使平衡向正反应方向移动的是：', stem_en='For $\\text{N}_2(g) + 3\\text{H}_2(g) \\rightleftharpoons 2\\text{NH}_3(g)\\;(\\Delta H < 0)$, which change shifts equilibrium forward?', correct_zh='增大体系压强或降低反应温度', correct_en='Increasing pressure or lowering temperature', distractors_zh=['加入高效铁触媒催化剂', '升高反应温度同时减小压强', '恒温恒容下通入惰性气体氦气'], distractors_en=['Adding an iron catalyst', 'Raising temperature and lowering pressure', 'Injecting inert helium at constant volume'], explanation_zh='正反应气体分子数减少（$4\\to 2$）且放热（$\\Delta H < 0$），故加压或降温均使平衡正向移动；催化剂和恒容惰气不改平衡。', explanation_en='Forward reaction reduces gas moles ($4\\to 2$) and is exothermic, so higher $P$ or lower $T$ shifts forward.', misc_codes=('hc_lechatelier_temp_dir', 'hc_eq_solid_in_k_expr', 'hc_thermochem_state_coef'))


def _hc_m5_k7(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在可逆反应时间—转化率曲线中，温度 $T_2$ 对应的曲线比 $T_1$ 更早达到水平拐点（“先拐先平”），且平衡时产物百分含量更低。由此可推断该反应的正反应：', stem_en='In a conversion-vs-time plot, curve $T_2$ plateaus earlier than $T_1$ but at a lower product fraction. What can be deduced?', correct_zh='$T_2 > T_1$，且正反应为放热反应（$\\Delta H < 0$）', correct_en='$T_2 > T_1$, and the forward reaction is exothermic ($\\Delta H < 0$)', distractors_zh=['$T_2 > T_1$，且正反应为吸热反应（$\\Delta H > 0$）', '$T_2 < T_1$，且正反应为放热反应（$\\Delta H < 0$）', '$T_2$ 只是加入了正催化剂而温度与 $T_1$ 相同'], distractors_en=['$T_2 > T_1$, forward reaction endothermic', '$T_2 < T_1$, forward reaction exothermic', '$T_2$ simply uses a catalyst at the same temperature'], explanation_zh='“先拐先平数值大”表明 $T_2$ 速率更快即 $T_2 > T_1$；高温下产物变少说明升温平衡逆移，故正反应放热。', explanation_en='Earlier plateau means higher temperature ($T_2 > T_1$); lower equilibrium yield at higher $T$ implies exothermic forward reaction.', misc_codes=('hc_lechatelier_temp_dir', 'hc_rate_inert_gas_err', 'hc_eq_solid_in_k_expr'))


def _hc_m6_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='常温（$25^\\circ\\text{C}$，$K_w=10^{-14}$）下，将 $\\text{pH}=2$ 的盐酸与等体积 $\\text{pH}=12$ 的 $\\text{NaOH}$ 溶液充分混合，混合液的 $\\text{pH}$ 为：', stem_en='At $25^\\circ\\text{C}$, equal volumes of $\\text{pH}=2$ HCl and $\\text{pH}=12$ NaOH are mixed. Final pH:', correct_zh='$7$', correct_en='$7$', distractors_zh=['$6$', '$10$', '$2$'], distractors_en=['$6$', '$10$', '$2$'], explanation_zh='$c(\\text{H}^+)=10^{-2}\\text{ mol/L}$ 与 $c(\\text{OH}^-)=10^{-2}\\text{ mol/L}$ 等体积恰好完全中和呈中性，$\\text{pH}=7$。', explanation_en='$[\\text{H}^+]=10^{-2}\\text{ M}$ exactly neutralizes $[\\text{OH}^-]=10^{-2}\\text{ M}$, giving $\\text{pH}=7$.', misc_codes=('hc_ph_mix_no_neutralize', 'hc_weak_elec_dilute_ka', 'hc_electrochem_pole_swap'))


def _hc_m6_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='常温下 $\\text{Na}_2\\text{CO}_3$ 水溶液显碱性，下列关于该溶液中离子浓度关系（电荷守恒）表达式正确的是：', stem_en='Which charge-balance equation holds for aqueous $\\text{Na}_2\\text{CO}_3$?', correct_zh='$c(\\text{Na}^+) + c(\\text{H}^+) = 2c(\\text{CO}_3^{2-}) + c(\\text{HCO}_3^-) + c(\\text{OH}^-)$', correct_en='$[\\text{Na}^+] + [\\text{H}^+] = 2[\\text{CO}_3^{2-}] + [\\text{HCO}_3^-] + [\\text{OH}^-]$', distractors_zh=['$c(\\text{Na}^+) + c(\\text{H}^+) = c(\\text{CO}_3^{2-}) + c(\\text{HCO}_3^-) + c(\\text{OH}^-)$', '$c(\\text{Na}^+) = 2[c(\\text{CO}_3^{2-}) + c(\\text{HCO}_3^-) + c(\\text{H}_2\\text{CO}_3)] + c(\\text{OH}^-)$', '$c(\\text{OH}^-) = c(\\text{H}^+) + c(\\text{HCO}_3^-) + c(\\text{H}_2\\text{CO}_3)$'], distractors_en=['$[\\text{Na}^+] + [\\text{H}^+] = [\\text{CO}_3^{2-}] + [\\text{HCO}_3^-] + [\\text{OH}^-]$', '$[\\text{Na}^+] = 2([\\text{CO}_3^{2-}] + [\\text{HCO}_3^-]) + [\\text{OH}^-]$', '$[\\text{OH}^-] = [\\text{H}^+] + [\\text{HCO}_3^-] + [\\text{H}_2\\text{CO}_3]$'], explanation_zh='电荷守恒中每个二价阴离子 $\\text{CO}_3^{2-}$ 携带 $2$ 个单位负电荷，其浓度前必须乘以系数 $2$。', explanation_en='Each $\\text{CO}_3^{2-}$ carries a $-2$ charge, requiring a factor of $2$ in the charge balance.', misc_codes=('hc_hydrolysis_ion_order', 'hc_charge_not_balanced', 'hc_ph_mix_no_neutralize'))


def _hc_m6_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='已知常温下 $K_{sp}(\\text{AgCl}) = 1.8\\times 10^{-10}$，$K_{sp}(\\text{AgI}) = 8.5\\times 10^{-17}$。向白色 $\\text{AgCl}$ 悬浊液中滴加 $\\text{KI}$ 溶液后产生黄色沉淀，该沉淀转化规律是：', stem_en='Given $K_{sp}(\\text{AgCl})=1.8\\times 10^{-10}$ and $K_{sp}(\\text{AgI})=8.5\\times 10^{-17}$, adding $\\text{KI}$ to $\\text{AgCl}$ suspension turns it yellow because:', correct_zh='向溶度积更小、更难溶的 $\\text{AgI}$ 方向自发转化', correct_en='Precipitation converts toward the less soluble $\\text{AgI}$', distractors_zh=['$\\text{AgCl}$ 的溶解度小于 $\\text{AgI}$ 故被还原析出', '加入 $\\text{KI}$ 后 $\\text{Cl}^-$ 与 $\\text{K}^+$ 结合为沉淀', '只要温度足够高，任何难溶物都能向 $K_{sp}$ 更大的方向定量转化'], distractors_en=['$\\text{AgCl}$ is less soluble than $\\text{AgI}$', '$\\text{K}^+$ precipitates with $\\text{Cl}^-$', 'Higher $K_{sp}$ salts precipitate preferentially over lower $K_{sp}$ salts'], explanation_zh='同类型沉淀（$\\text{AB}$ 型）向 $K_{sp}$ 更小（更难溶）的方向容易发生沉淀转化。', explanation_en='Same-stoichiometry precipitates convert readily toward the salt with smaller $K_{sp}$.', misc_codes=('hc_ksp_precip_conv_err', 'hc_hydrolysis_ion_order', 'hc_ph_mix_no_neutralize'))


def _hc_m6_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在铜—锌—稀硫酸原电池工作过程中，关于电极名称与电极反应判断正确的是：', stem_en='In a $\\text{Zn}-\\text{Cu}$ galvanic cell with dilute $\\text{H}_2\\text{SO}_4$, which electrode reaction is correct?', correct_zh='锌为负极发生氧化反应：$\\text{Zn} - 2e^- = \\text{Zn}^{2+}$', correct_en='Zinc is the anode (oxidation): $\\text{Zn} \\to \\text{Zn}^{2+} + 2e^-$', distractors_zh=['铜为负极发生氧化反应：$\\text{Cu} - 2e^- = \\text{Cu}^{2+}$', '锌为正极发生还原反应：$2\\text{H}^+ + 2e^- = \\text{H}_2\\uparrow$', '电子由铜片经外电路导线流向锌片'], distractors_en=['Copper is the anode: $\\text{Cu} \\to \\text{Cu}^{2+} + 2e^-$', 'Zinc is the cathode: $2\\text{H}^+ + 2e^- \\to \\text{H}_2\\uparrow$', 'Electrons flow from copper to zinc in the external wire'], explanation_zh='较活泼金属 $\\text{Zn}$ 作负极失电子被氧化，电子经外电路流向正极 $\\text{Cu}$，$\\text{H}^+$ 在正极得电子析氢。', explanation_en='More active Zn is the anode (oxidized), sending electrons through the wire to Cu where $\\text{H}^+$ is reduced.', misc_codes=('hc_electrochem_pole_swap', 'hc_redox_e_not_balanced', 'hc_ph_mix_no_neutralize'))


def _hc_m6_k7(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='为防止地下钢铁输油管道被腐蚀，工程上常将钢管道用导线与一块锌块（$\\text{Zn}$）相连埋入潮湿土壤中。该防护方法名称及原理是：', stem_en='Connecting a buried steel pipe to a zinc ($\\text{Zn}$) block prevents corrosion via which mechanism?', correct_zh='牺牲阳极的阴极保护法：$\\text{Zn}$ 更活泼作负极失电子，钢铁作正极被保护', correct_en='Sacrificial anode protection: $\\text{Zn}$ oxidizes as anode while steel acts as protected cathode', distractors_zh=['外加电流阴极保护法：$\\text{Zn}$ 作阴极持续提供直流电', '牺牲阴极的阳极保护法：钢铁作负极优先氧化生成致密膜', '物理涂覆隔离法：锌块融化包裹钢铁管道隔绝氧气'], distractors_en=['Impressed-current method with external DC source', 'Sacrificial cathode method where steel oxidizes preferentially', 'Physical barrier coating of melted zinc'], explanation_zh='原电池中较活泼金属 $\\text{Zn}$ 作负极（阳极）优先被腐蚀，从而保护正极（阴极）钢铁管道。', explanation_en='More active $\\text{Zn}$ corrodes preferentially as the sacrificial anode, keeping the steel cathodic.', misc_codes=('hc_metal_corrode_cathode', 'hc_electrochem_pole_swap', 'hc_ph_mix_no_neutralize'))


def _hc_m7_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    n_na2o2 = rng.choice([1, 2])
    n_o2 = Fraction(n_na2o2, 2)
    return kc_spec(stem_zh=f'${n_na2o2}\\text{{ mol}}$ 过氧化钠 $\\text{{Na}}_2\\text{{O}}_2$ 与足量 $\\text{{CO}}_2$ 充分反应（$2\\text{{Na}}_2\\text{{O}}_2 + 2\\text{{CO}}_2 = 2\\text{{Na}}_2\\text{{CO}}_3 + \\text{{O}}_2$），生成 $\\text{{O}}_2$ 与转移电子数分别为：', stem_en=f'${n_na2o2}\\text{{ mol}}\\;\\text{{Na}}_2\\text{{O}}_2$ reacts completely with excess $\\text{{CO}}_2$. Moles of $\\text{{O}}_2$ produced and electrons transferred:', correct_zh=f'${fmt_frac(n_o2)}\\text{{ mol}}\\;\\text{{O}}_2$，转移 ${n_na2o2}\\text{{ mol}}\\,e^-$', correct_en=f'${fmt_frac(n_o2)}\\text{{ mol}}\\;\\text{{O}}_2$, ${n_na2o2}\\text{{ mol}}\\,e^-$', distractors_zh=[f'${n_na2o2}\\text{{ mol}}\\;\\text{{O}}_2$，转移 ${2 * n_na2o2}\\text{{ mol}}\\,e^-$', f'${fmt_frac(n_o2)}\\text{{ mol}}\\;\\text{{O}}_2$，转移 ${2 * n_na2o2}\\text{{ mol}}\\,e^-$', f'${2 * n_na2o2}\\text{{ mol}}\\;\\text{{O}}_2$，转移 ${n_na2o2}\\text{{ mol}}\\,e^-$'], distractors_en=[f'${n_na2o2}\\text{{ mol}}\\;\\text{{O}}_2$, ${2 * n_na2o2}\\text{{ mol}}\\,e^-$', f'${fmt_frac(n_o2)}\\text{{ mol}}\\;\\text{{O}}_2$, ${2 * n_na2o2}\\text{{ mol}}\\,e^-$', f'${2 * n_na2o2}\\text{{ mol}}\\;\\text{{O}}_2$, ${n_na2o2}\\text{{ mol}}\\,e^-$'], explanation_zh='$\\text{Na}_2\\text{O}_2$ 中 $-1$ 价氧发生自身歧化（一半变 $-2$ 价、一半变 $0$ 价），每摩尔 $\\text{Na}_2\\text{O}_2$ 生成 $0.5\\text{ mol}\\;\\text{O}_2$ 并转移 $1\\text{ mol}\\,e^-$。', explanation_en='Peroxide oxygen ($-1$) disproportionates to $-2$ and $0$, yielding $0.5\\text{ mol}\\;\\text{O}_2$ and $1\\text{ mol}\\,e^-$ per mole $\\text{Na}_2\\text{O}_2$.', misc_codes=('hc_na2o2_fe_al_stoich', 'hc_disprop_e_count_err', 'hc_n_s_cl_redox_prod'))


def _hc_m7_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='实验室检验某无色或浅色待测液中是否同时存在 $\\text{Fe}^{3+}$ 离子，最灵敏的特征试剂及现象是：', stem_en='Which reagent provides the most sensitive selective test for aqueous $\\text{Fe}^{3+}$?', correct_zh='滴加 $\\text{KSCN}$ 溶液，溶液立即变为血红色', correct_en='Add $\\text{KSCN}$ solution; solution turns blood-red', distractors_zh=['滴加 $\\text{KSCN}$ 溶液，立即产生白色沉淀', '加入稀盐酸酸化，立即生成砖红色沉淀', '通入氯气后再加碱，立即生成红褐色沉淀'], distractors_en=['Add $\\text{KSCN}$ solution to get a white precipitate', 'Acidify with HCl to yield a brick-red precipitate', 'Add $\\text{BaCl}_2$ to form a blood-red precipitate'], explanation_zh='$\\text{Fe}^{3+} + 3\\text{SCN}^- \\rightleftharpoons \\text{Fe(SCN)}_3$ 呈特征血红色，而 $\\text{Fe}^{2+}$ 与 $\\text{KSCN}$ 不显色。', explanation_en='$\\text{Fe}^{3+}$ forms the blood-red complex $\\text{Fe(SCN)}_3$ with thiocyanate.', misc_codes=('hc_na2o2_fe_al_stoich', 'hc_ion_coexist_hidden_err', 'hc_n_s_cl_redox_prod'))


def _hc_m7_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='向 $1\\text{ mol}$ $\\text{AlCl}_3$ 溶液中逐滴加入过量 $\\text{NaOH}$ 溶液直至沉淀完全溶解，生成偏铝酸钠（$\\text{AlO}_2^-$）一共消耗 $\\text{NaOH}$ 的物质的量为：', stem_en='Excess $\\text{NaOH}$ is added to $1\\text{ mol}$ $\\text{AlCl}_3$ until the $\\text{Al(OH)}_3$ precipitate redissolves completely. Total moles of $\\text{NaOH}$ consumed:', correct_zh='$4\\text{ mol}$', correct_en='$4\\text{ mol}$', distractors_zh=['$3\\text{ mol}$', '$1\\text{ mol}$', '$6\\text{ mol}$'], distractors_en=['$3\\text{ mol}$', '$1\\text{ mol}$', '$6\\text{ mol}$'], explanation_zh='两步反应：$\\text{Al}^{3+}+3\\text{OH}^-=\\text{Al(OH)}_3\\downarrow$（耗 $3\\text{ mol}$）与 $\\text{Al(OH)}_3+\\text{OH}^-=\\text{AlO}_2^-+2\\text{H}_2\\text{O}$（耗 $1\\text{ mol}$），共 $4\\text{ mol}$。', explanation_en='3 eq $\\text{OH}^-$ precipitates $\\text{Al(OH)}_3$ and 1 eq redissolves it to $\\text{Al(OH)}_4^-$: $4\\text{ mol}$ total.', misc_codes=('hc_na2o2_fe_al_stoich', 'hc_acid_salt_ratio_err', 'hc_n_s_cl_redox_prod'))


def _hc_m7_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='向蔗糖中加入浓硫酸后，观察到蔗糖迅速变黑、体积膨胀成疏松海绵状“黑面包”，并有刺激性气味气体放出。这依次体现了浓硫酸的：', stem_en='Adding concentrated $\\text{H}_2\\text{SO}_4$ to sucrose chars it black and foams with pungent gas. Which properties of conc. $\\text{H}_2\\text{SO}_4$ are shown?', correct_zh='脱水性与强氧化性', correct_en='Dehydration and strong oxidation', distractors_zh=['吸水性与难挥发性', '强酸性与漂白性', '仅体现了浓硫酸的强吸水性与强酸性'], distractors_en=['Hygroscopic drying and non-volatility', 'Strong acidity and permanent bleaching', 'Hygroscopic drying only'], explanation_zh='把有机物中 H、O 按 $2:1$ 水的组成比脱去炭化属于「脱水性」；随后浓硫酸氧化单质碳放热产生 $\\text{CO}_2$ 和 $\\text{SO}_2$ 体现强氧化性。', explanation_en='Removing H and O in a $2:1$ ratio from sucrose is dehydration; oxidizing carbon to $\\text{CO}_2/\\text{SO}_2$ shows strong oxidizing power.', misc_codes=('hc_n_s_cl_redox_prod', 'hc_thermochem_state_coef', 'hc_na2o2_fe_al_stoich'))


def _hc_m7_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列气体在常温常压下，通入水中最容易引发“喷泉实验”（且烧瓶几乎被液体完全充满）的是：', stem_en='Which gas readily produces a classic fountain experiment in water, nearly filling the flask?', correct_zh='干燥的 $\\text{NH}_3$ 或 $\\text{HCl}$ 气体', correct_en='Dry $\\text{NH}_3$ or $\\text{HCl}$ gas', distractors_zh=['干燥的 $\\text{NO}$ 气体', '干燥的 $\\text{N}_2$ 气体', '干燥的 $\\text{CH}_4$ 气体'], distractors_en=['Dry $\\text{NO}$ gas', 'Dry $\\text{N}_2$ gas', 'Dry $\\text{CH}_4$ gas (insoluble)'], explanation_zh='$\\text{NH}_3$（约 $1:700$）与 $\\text{HCl}$（约 $1:500$）极易溶于水，瞬间形成巨大负压差产生喷泉；$\\text{NO}_2$ 溶于水会剩余 $1/3$ 体积 $\\text{NO}$。', explanation_en='$\\text{NH}_3$ and $\\text{HCl}$ dissolve rapidly in water to create a strong pressure drop.', misc_codes=('hc_n_s_cl_redox_prod', 'hc_limiting_reagent_miss', 'hc_na2o2_fe_al_stoich'))


def _hc_m8_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    alkane = rng.choice([('戊烷 $\\text{C}_5\\text{H}_{12}$', '$3$ 种', 'Pentane $\\text{C}_5\\text{H}_{12}$', '$3$ isomers', ['$2$ 种', '$4$ 种', '$5$ 种'], ['$2$', '$4$', '$5$']), ('丁烷 $\\text{C}_4\\text{H}_{10}$', '$2$ 种', 'Butane $\\text{C}_4\\text{H}_{10}$', '$2$ isomers', ['$1$ 种', '$3$ 种', '$4$ 种'], ['$1$', '$3$', '$4$'])])
    return kc_spec(stem_zh=f'烷烃 {alkane[0]} 共有多少种不同碳链结构的同分异构体？', stem_en=f'How many constitutional isomers exist for {alkane[2]}?', correct_zh=alkane[1], correct_en=alkane[3], distractors_zh=alkane[4], distractors_en=alkane[5], explanation_zh=f'{alkane[0]} 的碳链异构体共有 {alkane[1]}（直链、单支链等）。', explanation_en=f'{alkane[2]} has {alkane[3]} constitutional carbon-skeleton isomers.', misc_codes=('hc_organic_isomer_count', 'hc_organic_valence_over', 'hc_func_group_hydrolysis'))


def _hc_m8_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    c_num = rng.choice([4, 5, 6])
    h_num = rng.choice([6, 8])
    omega = c_num + 1 - h_num // 2
    return kc_spec(stem_zh=f'某烃的分子式为 $\\text{{C}}_{{{c_num}}}\\text{{H}}_{{{h_num}}}$，其不饱和度（$\\Omega$）为：', stem_en=f'Calculate the degree of unsaturation ($\\Omega$) of hydrocarbon $\\text{{C}}_{{{c_num}}}\\text{{H}}_{{{h_num}}}$:', correct_zh=f'${omega}$', correct_en=f'${omega}$', distractors_zh=[f'${omega + 1}$', f'${max(0, omega - 1)}$', f'${omega + 2}$'], distractors_en=[f'${omega + 1}$', f'${max(0, omega - 1)}$', f'${omega + 2}$'], explanation_zh=f'不饱和度公式 $\\Omega = C + 1 - \\frac{{H}}{{2}} = {c_num} + 1 - \\frac{{{h_num}}}{{2}} = {omega}$。', explanation_en=f'$\\Omega = C + 1 - H/2 = {c_num} + 1 - {h_num // 2} = {omega}$.', misc_codes=('hc_organic_valence_over', 'hc_organic_isomer_count', 'hc_func_group_hydrolysis'))


def _hc_m8_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='下列有机反应中，属于加成反应而非取代反应的是：', stem_en='Which organic reaction is an addition reaction rather than a substitution?', correct_zh='乙烯使溴的四氯化碳溶液褪色', correct_en='Ethene reacting with $\\text{Br}_2/\\text{CCl}_4$ to form $1,2$-dibromoethane', distractors_zh=['甲烷与氯气在光照条件下生成一氯甲烷与氯化氢', '苯与液溴在铁粉催化下生成溴苯与溴化氢', '乙酸与乙醇在浓硫酸加热下生成乙酸乙酯'], distractors_en=['Methane + $\\text{Cl}_2$ under UV light giving $\\text{CH}_3\\text{Cl}$', 'Benzene + $\\text{Br}_2$ with $\\text{FeBr}_3$ giving bromobenzene', 'Acetic acid + ethanol esterification'], explanation_zh='烯烃双键 $\\pi$ 键断裂直接加合 $\\text{Br}_2$ 属于加成反应；光照烷烃卤代、苯环溴代及酯化均为取代反应。', explanation_en='Breaking a $\\text{C=C}$ $\\pi$ bond to add $\\text{Br}_2$ across both carbons is electrophilic addition.', misc_codes=('hc_organic_valence_over', 'hc_func_group_hydrolysis', 'hc_organic_isomer_count'))


def _hc_m8_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='在浓硫酸催化并加热条件下，乙酸（$\\text{CH}_3\\text{COOH}$）与乙醇（$\\text{CH}_3\\text{CH}_2\\text{OH}$）发生酯化反应的断键规律及逆反应名称是：', stem_en='In acid-catalyzed esterification of acetic acid and ethanol, which bond breaks on the acid and what is the reverse reaction?', correct_zh='酸脱羟基（$-\\text{OH}$）、醇脱氢，逆反应为酯的水解', correct_en='Acid loses $-\\text{OH}$ and alcohol loses $-\\text{H}$; reverse is hydrolysis', distractors_zh=['醇脱羟基（$-\\text{OH}$）、酸脱氢，逆反应为皂化', '酸脱整个羧基，醇脱碳氧键，逆反应为加成', '乙酸直接脱水成酸酐，与乙醇发生取代反应'], distractors_en=['Alcohol loses $-\\text{OH}$ and acid loses $-\\text{H}$; reverse is addition', 'Both lose $-\\text{OH}$ to form a peroxide', 'Acetic acid loses its methyl hydrogen'], explanation_zh='同位素 $^{18}\\text{O}$ 示踪实验证明酯化反应遵循“酸脱羟基醇脱氢”，属于可逆取代反应，逆反应为水解。', explanation_en='$^{18}\\text{O}$ labeling proves the carboxylic acid loses $-\\text{OH}$ and alcohol loses $-\\text{H}$.', misc_codes=('hc_func_group_hydrolysis', 'hc_organic_valence_over', 'hc_organic_isomer_count'))


def _hc_m8_k6(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='关于糖类、油脂与蛋白质的基本组成及水解反应，下列说法正确的是：', stem_en='Which statement regarding carbohydrates, fats, and proteins is accurate?', correct_zh='淀粉与纤维素最终水解产物都是葡萄糖，蛋白质最终水解为氨基酸', correct_en='Starch and cellulose hydrolyze to glucose; proteins hydrolyze to amino acids', distractors_zh=['淀粉与纤维素分子式均含 $(C_6H_{10}O_5)_n$ 故互为同分异构体', '植物油与动物脂肪均为高分子化合物，水解仅得高级脂肪酸', '蔗糖与麦芽糖均属于还原性二糖，都能发生银镜反应'], distractors_en=['Starch and cellulose are isomers because both write $(C_6H_{10}O_5)_n$', 'Fats are high-molecular-weight synthetic polymers', 'Sucrose is a reducing sugar that gives a positive silver-mirror test'], explanation_zh='淀粉与纤维素聚合度 $n$ 不同，不互为同分异构体；油脂不是高分子；蔗糖无醛基是非还原糖。', explanation_en='Starch and cellulose differ in degree of polymerization $n$; fats are not polymers; sucrose is non-reducing.', misc_codes=('hc_func_group_hydrolysis', 'hc_weak_electrolyte_split', 'hc_organic_valence_over'))


def _hc_m9_k1(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    vol = rng.choice([100, 250, 500])
    return kc_spec(stem_zh=f'使用 ${vol}\\text{{ mL}}$ 容量瓶配制一定物质的量浓度溶液时，下列实验操作规范且不会导致结果偏低的是：', stem_en=f'When preparing a standard solution in a ${vol}\\text{{ mL}}$ volumetric flask, which operation is correct?', correct_zh='溶解冷却至室温后再转移并用蒸馏水洗涤烧杯内壁 $2\\sim 3$ 次', correct_en='Cool solution to room temperature before transferring and rinsing the beaker', distractors_zh=['定容时俯视容量瓶刻度线使液面高于刻度', '转移溶液后忘记洗涤玻璃棒与烧杯内壁', '定容摇匀后发现液面低于刻度线，再补加水至刻度线'], distractors_en=['Overfill above the calibration mark by reading parallax', 'Skip rinsing the beaker and stirring rod after transfer', 'Add extra water after mixing if meniscus drops slightly'], explanation_zh='未洗涤烧杯或摇匀后再加水均使浓度偏低；热溶液未冷却直接定容冷却后体积偏小导致浓度偏高，正确做法是冷却后转移并洗涤。', explanation_en='Cool before transfer and rinse the beaker; adding water after mixing lowers concentration.', misc_codes=('hc_exp_gas_purify_order', 'hc_titration_vol_dir_err', 'hc_atom_not_balanced'))


def _hc_m9_k2(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='实验室用 $\\text{MnO}_2$ 与浓盐酸共热制取纯净且干燥的 $\\text{Cl}_2$ 时，净化气体的洗气瓶排列顺序应当是：', stem_en='To purify and dry $\\text{Cl}_2$ prepared from $\\text{MnO}_2$ + conc. HCl, what is the correct wash-bottle order?', correct_zh='先通过饱和食盐水除去 $\\text{HCl}$，再通过浓硫酸干燥除水', correct_en='First saturated $\\text{NaCl}$(aq) to remove $\\text{HCl}$, then conc. $\\text{H}_2\\text{SO}_4$ to dry', distractors_zh=['先通过浓硫酸干燥，再通过饱和食盐水除 $\\text{HCl}$', '先通过饱和 $\\text{NaOH}$ 溶液除 $\\text{HCl}$，再通过碱石灰干燥', '先通过蒸馏水除 $\\text{HCl}$，再通过无水硫酸铜干燥'], distractors_en=['First conc. $\\text{H}_2\\text{SO}_4$, then saturated $\\text{NaCl}$(aq)', 'First $\\text{NaOH}$(aq), then soda lime', 'First pure water, then conc. $\\text{NaOH}$'], explanation_zh='气体净化遵循“先除杂、后干燥”（否则通过水溶液会再次带入水蒸气）；饱和食盐水抑制 $\\text{Cl}_2$ 溶解同时高效吸收 $\\text{HCl}$。', explanation_en='Remove impurities before drying; saturated brine absorbs $\\text{HCl}$ while suppressing $\\text{Cl}_2$ dissolution.', misc_codes=('hc_exp_gas_purify_order', 'hc_avogadro_tp_cond_miss', 'hc_titration_vol_dir_err'))


def _hc_m9_k3(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='实验室进行“用 $\\text{CCl}_4$ 萃取碘水中的碘”以及“分离互溶沸点不同的酒精与水”操作时，分别选用的主要方法是：', stem_en='Which methods separate aqueous $\\text{I}_2$ using $\\text{CCl}_4$, and ethanol from water, respectively?', correct_zh='萃取分液；蒸馏', correct_en='Liquid-liquid extraction; distillation', distractors_zh=['萃取分液；过滤', '分液；蒸发结晶', '蒸馏；萃取分液'], distractors_en=['Extraction; filtration', 'Decanting; crystallization', 'Distillation; liquid-liquid extraction'], explanation_zh='$\\text{CCl}_4$ 密度大于水（$1.59>1$）故在下层；分离互溶液体用蒸馏，温度计水银球位于蒸馏烧瓶支管口处测馏分温度。', explanation_en='$\\text{CCl}_4$ is denser than water (bottom layer); distillation places the thermometer bulb at the side-arm.', misc_codes=('hc_exp_gas_purify_order', 'hc_conc_dilute_vol_mix', 'hc_titration_vol_dir_err'))


def _hc_m9_k4(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='用已知浓度的标准 $\\text{NaOH}$ 溶液滴定未知浓度的待测盐酸时，下列操作会导致所测盐酸浓度偏高的是：', stem_en='When titrating unknown HCl with standard NaOH, which error causes the calculated HCl molarity to be too high?', correct_zh='滴定前碱式滴定管尖嘴有气泡，滴定结束后气泡消失', correct_en='An air bubble in the NaOH burette tip disappears during titration', distractors_zh=['用蒸馏水洗净锥形瓶后未用待测盐酸润洗', '滴定终点读数时俯视碱式滴定管液面刻度', '向盛有待测盐酸的锥形瓶中额外加入少量蒸馏水稀释'], distractors_en=['Rinsing the Erlenmeyer flask with distilled water only', 'Reading the final burette volume from above', 'Adding a little extra distilled water to the Erlenmeyer flask after pipetting HCl'], explanation_zh='由 $c(\\text{HCl}) = \\frac{c(\\text{NaOH})\\cdot V(\\text{NaOH})}{V(\\text{HCl})}$，气泡消失使读出的消耗体积 $V(\\text{NaOH})$ 偏大，故测得浓度偏高。', explanation_en='Air bubble disappearing inflates the apparent NaOH volume $V_{\\text{base}}$, inflating calculated $[\\text{HCl}]$.', misc_codes=('hc_titration_vol_dir_err', 'hc_ph_mix_no_neutralize', 'hc_exp_gas_purify_order'))


def _hc_m9_k5(rng: random.Random, *, unseen: bool=False) -> KcTemplateSpec:
    return kc_spec(stem_zh='为严谨检验某未知溶液中是否含有 $\\text{SO}_4^{2-}$（排除 $\\text{Ag}^+、\\text{CO}_3^{2-}、\\text{SO}_3^{2-}$ 干扰），规范的试剂加入顺序是：', stem_en='To test reliably for $\\text{SO}_4^{2-}$ while ruling out $\\text{Ag}^+$ and $\\text{CO}_3^{2-}$, what is the proper reagent sequence?', correct_zh='先加足量稀盐酸无明显现象，再加 $\\text{BaCl}_2$ 溶液产生白色沉淀', correct_en='Add excess dilute HCl, then $\\text{BaCl}_2$ to form white $\\text{BaSO}_4$', distractors_zh=['直接加入 $\\text{BaCl}_2$ 溶液产生白色沉淀即可确认', '先加稀硝酸酸化，再加 $\\text{BaCl}_2$ 溶液', '先加 $\\text{Ba(NO}_3)_2$ 溶液，再加足量稀硝酸'], distractors_en=['Add $\\text{BaCl}_2$ directly and check for white precipitate', 'Acidify with $\\text{HNO}_3$ first, then add $\\text{BaCl}_2$', 'Add $\\text{AgNO}_3$ first, then add dilute $\\text{H}_2\\text{SO}_4$'], explanation_zh='先加稀盐酸可排除 $\\text{Ag}^+$（生成 $\\text{AgCl}$）和 $\\text{CO}_3^{2-}/\\text{SO}_3^{2-}$；不可用硝酸以防把 $\\text{SO}_3^{2-}$ 氧化为 $\\text{SO}_4^{2-}$。', explanation_en='Dilute HCl removes $\\text{Ag}^+$ and $\\text{CO}_3^{2-}$ without oxidizing $\\text{SO}_3^{2-}$ like $\\text{HNO}_3$ would.', misc_codes=('hc_ion_coexist_hidden_err', 'hc_n_s_cl_redox_prod', 'hc_titration_vol_dir_err'))


def _hc_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    # Fe2O3 + 3CO -> 2Fe + 3CO2 (6e-); or 2Al + Fe2O3 -> 2Fe + Al2O3 (6e-); or Zn + 2HCl -> ZnCl2 + H2 (2e-)
    rxn = rng.choice([
        (
            r"$\text{Fe}_2\text{O}_3 + 3\text{CO} \xrightarrow{\text{高温}} 2\text{Fe} + 3\text{CO}_2$",
            r"$\text{Fe}_2\text{O}_3 + 3\text{CO} \to 2\text{Fe} + 3\text{CO}_2$",
            r"箭头从 $\text{C}$ 指向 $\text{Fe}$，转移 $6e^-$",
            r"Arrow from $\text{C}$ to $\text{Fe}$ transferring $6e^-$",
            [
                r"箭头从 $\text{Fe}$ 指向 $\text{C}$，转移 $6e^-$",
                r"箭头从 $\text{C}$ 指向 $\text{Fe}$，转移 $12e^-$",
                r"箭头从 $\text{C}$ 指向 $\text{Fe}$，转移 $3e^-$",
            ],
            [
                r"Arrow from $\text{Fe}$ to $\text{C}$ transferring $6e^-$",
                r"Arrow from $\text{C}$ to $\text{Fe}$ transferring $12e^-$",
                r"Arrow from $\text{C}$ to $\text{Fe}$ transferring $3e^-$",
            ],
            r"$\text{C}$ 由 $+2 \to +4$（失 $3\times 2e^- = 6e^-$），$\text{Fe}$ 由 $+3 \to 0$（得 $2\times 3e^- = 6e^-$）。单线桥法箭头严格从失电子的还原剂（$\text{C}$）指向得电子的氧化剂（$\text{Fe}$），桥上只标转移电子总数 $6e^-$。",
            r"C loses $6e^-$ ($+2\to +4$) and Fe gains $6e^-$ ($+3\to 0$). Single-bridge arrow points from reductant C to oxidant Fe with $6e^-$.",
        ),
        (
            r"$2\text{Al} + 6\text{HCl} = 2\text{AlCl}_3 + 3\text{H}_2\uparrow$",
            r"$2\text{Al} + 6\text{HCl} \to 2\text{AlCl}_3 + 3\text{H}_2\uparrow$",
            r"箭头从 $\text{Al}$ 指向 $\text{H}$，转移 $6e^-$",
            r"Arrow from $\text{Al}$ to $\text{H}$ transferring $6e^-$",
            [
                r"箭头从 $\text{H}$ 指向 $\text{Al}$，转移 $6e^-$",
                r"箭头从 $\text{Al}$ 指向 $\text{H}$，转移 $12e^-$",
                r"箭头从 $\text{Al}$ 指向 $\text{H}$，转移 $3e^-$",
            ],
            [
                r"Arrow from $\text{H}$ to $\text{Al}$ transferring $6e^-$",
                r"Arrow from $\text{Al}$ to $\text{H}$ transferring $12e^-$",
                r"Arrow from $\text{Al}$ to $\text{H}$ transferring $3e^-$",
            ],
            r"$\text{Al}$ 由 $0 \to +3$ 共 $2\text{ mol}$ 失 $6e^-$，$\text{H}$ 由 $+1 \to 0$ 共 $6\text{ mol}$ 得 $6e^-$。单线桥由还原剂 $\text{Al}$ 指向氧化剂 $\text{H}$，标转移总数 $6e^-$。",
            r"$2\text{Al}$ loses $6e^-$ and $6\text{H}^+$ gains $6e^-$; single-bridge arrow goes from Al to H labeled $6e^-$.",
        ),
    ])
    return kc_spec(
        stem_zh=rf"用单线桥法表示氧化还原反应 {rxn[0]} 的电子转移方向与总数，规范标注应为：",
        stem_en=rf"Represent electron transfer in {rxn[1]} using the single-bridge method:",
        correct_zh=rxn[2],
        correct_en=rxn[3],
        distractors_zh=rxn[4],
        distractors_en=rxn[5],
        misc_codes=("hc_redox_e_not_balanced", "hc_oxidant_reductant_swap", "hc_disprop_e_count_err"),
        explanation_zh=rxn[6],
        explanation_en=rxn[7],
        steps_zh=(
            r"第1步（标化合价定升降）：标出变价元素反应前后的化合价，升价者失电子、降价者得电子。",
            r"第2步（定单线桥方向）：单线桥箭头从失电子元素（还原剂）直接指向得电子元素（氧化剂）。",
            r"第3步（算净转移电子数）：单线桥上标的是单向转移电子总数（得电子数 $=$ 失电子数），绝不将得失数相加。",
        ),
    )


def _hc_u01_t03_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 电解质与非电解质定义边界（单质/混合物/CO2/NH3）
    pool = [
        (r"下列物质中，属于电解质且在该状态下能直接导电的是：", r"Which substance is an electrolyte that conducts electricity directly in the given state?",
         r"熔融 $\text{NaCl}$", r"Molten $\text{NaCl}$",
         [r"$\text{CO}_2$ 气体", r"稀盐酸", r"金属铜"],
         [r"$\text{CO}_2$ gas", r"Dilute hydrochloric acid (mixture)", r"Metallic copper"],
         r"熔融 $\text{NaCl}$ 是化合物，在熔融状态下自身电离出自由移动的 $\text{Na}^+$ 和 $\text{Cl}^-$ 而导电，属于电解质。",
         r"Molten $\text{NaCl}$ is a compound that self-ionizes into mobile $\text{Na}^+$ and $\text{Cl}^-$."),
        (r"下列各组物质中，在给出状态下属于电解质且能直接导电的是：", r"Which material is an electrolyte that directly conducts in the stated form?",
         r"熔融 $\text{KNO}_3$", r"Molten $\text{KNO}_3$",
         [r"$\text{SO}_2$ 气体", r"$\text{NaOH}$ 溶液", r"石墨棒"],
         [r"$\text{SO}_2$ gas", r"Aqueous $\text{NaOH}$ solution (mixture)", r"Graphite rod"],
         r"$\text{KNO}_3$ 是离子化合物，熔融时自身电离出 $\text{K}^+$ 和 $\text{NO}_3^-$；$\text{SO}_2$ 为非电解质，溶液是混合物，石墨是单质。",
         r"Molten $\text{KNO}_3$ self-ionizes into mobile ions; $\text{SO}_2$ is a non-electrolyte and graphite is an element."),
        (r"从纯净物与自身电离角度判断，下列选项中既是电解质又能直接导电的是：", r"From pure compound and self-ionization criteria, which option is both an electrolyte and directly conductive?",
         r"熔融 $\text{KOH}$", r"Molten $\text{KOH}$",
         [r"$\text{NH}_3$ 气体", r"稀硫酸", r"金属铝"],
         [r"$\text{NH}_3$ gas", r"Dilute $\text{H}_2\text{SO}_4$", r"Aluminum metal"],
         r"熔融 $\text{KOH}$ 为化合物且自身电离出自由移动的 $\text{K}^+$ 与 $\text{OH}^-$；$\text{NH}_3$ 自身不电离为非电解质，稀硫酸和铝分别属于混合物和单质。",
         r"Molten $\text{KOH}$ is a pure compound yielding mobile $\text{K}^+$ and $\text{OH}^-$ ions by self-ionization."),
    ] if not unseen else [
        (r"下列关于电解质与非电解质定义边界的说法，正确的是：", r"Which statement about the boundary between electrolytes and non-electrolytes is correct?",
         r"$\text{BaSO}_4$ 虽难溶于水，但熔融时能完全电离，属于强电解质", r"$\text{BaSO}_4$ is barely soluble in water, yet completely ionizes when molten, making it a strong electrolyte",
         [r"$\text{NH}_3$ 溶于水能导电，因此 $\text{NH}_3$ 本身属于电解质", r"液态 $\text{HCl}$ 不导电，因此 $\text{HCl}$ 是非电解质", r"稀硫酸能导电，所以稀硫酸是电解质"],
         [r"Aqueous $\text{NH}_3$ conducts electricity, so $\text{NH}_3$ itself is an electrolyte", r"Liquid $\text{HCl}$ does not conduct, so $\text{HCl}$ is a non-electrolyte", r"Dilute $\text{H}_2\text{SO}_4$ conducts, so it is an electrolyte"],
         r"电解质必须是化合物，且自身在水溶液或熔融状态下电离；$\text{NH}_3/\text{CO}_2$ 与水反应生成的新物质电离，自身为非电解质；稀硫酸是混合物，均非电解质。",
         r"Electrolytes must be compounds that self-ionize; $\text{BaSO}_4$ fully ionizes when molten."),
        (r"依据电解质自电离与纯净物前提，下列判断完全准确的是：", r"Based on self-ionization and pure-compound rules, which statement is accurate?",
         r"$\text{AgCl}$ 虽难溶于水，但其溶解部分与熔融态均完全电离，属于强电解质", r"Although $\text{AgCl}$ is sparingly soluble, its dissolved and molten portions ionize completely as a strong electrolyte",
         [r"$\text{SO}_2$ 溶于水生成亚硫酸并导电，故 $\text{SO}_2$ 是电解质", r"氨水能导电，因此氨水是弱电解质", r"铜丝导电能力强，属于强电解质"],
         [r"$\text{SO}_2$ dissolves in water to conduct, so $\text{SO}_2$ is an electrolyte", r"Ammonia water conducts, so ammonia water is a weak electrolyte", r"Copper wire conducts strongly, so it is a strong electrolyte"],
         r"强弱电解质看电离程度而非溶解度，$\text{AgCl}$ 属强电解质；$\text{SO}_2$ 本身不电离为非电解质；氨水为混合物、铜丝为单质。",
         r"$\text{AgCl}$ ionizes completely in molten/dissolved states; $\text{SO}_2$ is a non-electrolyte and mixtures/elements are excluded."),
        (r"辨析下列物质的电解质类别与导电性关系，描述正确的是：", r"Which statement accurately distinguishes electrolyte classification and conductivity?",
         r"$\text{CH}_3\text{COOH}$ 液态时不导电，但溶于水能自身部分电离，属于弱电解质", r"Pure liquid $\text{CH}_3\text{COOH}$ does not conduct, yet partially self-ionizes in water as a weak electrolyte",
         [r"$\text{CO}_2$ 溶于水导电，故 $\text{CO}_2$ 属于弱电解质", r"$\text{NaCl}$ 溶液能导电，所以 $\text{NaCl}$ 溶液属于电解质", r"蔗糖与酒精溶于水不导电，且两者均属于混合物"],
         [r"$\text{CO}_2$ conducts in water, so $\text{CO}_2$ is a weak electrolyte", r"Aqueous $\text{NaCl}$ conducts, so the solution is an electrolyte", r"Sucrose and ethanol do not conduct and are mixtures"],
         r"$\text{CH}_3\text{COOH}$ 在水溶液中能自身部分电离出 $\text{H}^+$ 和 $\text{CH}_3\text{COO}^-$，属于弱电解质；$\text{CO}_2$ 是非电解质，溶液是混合物。",
         r"Acetic acid self-ionizes partially in water (weak electrolyte), while $\text{CO}_2$ does not self-ionize."),
    ]
    q = rng.choice(pool)
    return kc_spec(
        stem_zh=q[0], stem_en=q[1], correct_zh=q[2], correct_en=q[3],
        distractors_zh=q[4], distractors_en=q[5],
        misc_codes=("hc_electrolyte_self_ion", "hc_pure_mixture_allotrope_err", "hc_oxide_class_cross_err"),
        explanation_zh=q[6], explanation_en=q[7],
        steps_zh=(
            r"第1步（排单质与混合物）：电解质和非电解质的前提必须是纯净物中的化合物，先排除金属单质与溶液。",
            r"第2步（辨自身电离）：判断导电离子是否由该物质自身电离产生（排除 $\text{CO}_2/\text{NH}_3/\text{SO}_2$ 等反应生离子者）。",
            r"第3步（分强弱与溶解度）：强电解质看“在熔融或水溶液中能否完全电离”，与溶解度大小无关（如 $\text{BaSO}_4$）。",
        ),
    )


def _hc_u01_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 离子方程式原子守恒与净电荷双守恒校验
    pool = [
        (r"检验离子方程式正误时，必须同时满足原子守恒与净电荷双守恒。下列书写完全正确的是：",
         r"Which ionic equation satisfies both atom balance and net charge balance?",
         r"$2\text{Fe}^{3+} + \text{Fe} = 3\text{Fe}^{2+}$", r"$2\text{Fe}^{3+} + \text{Fe} = 3\text{Fe}^{2+}$",
         [r"$\text{Fe}^{3+} + \text{Fe} = 2\text{Fe}^{2+}$", r"$\text{Fe} + 2\text{H}^+ = \text{Fe}^{3+} + \text{H}_2\uparrow$", r"$\text{Cu} + \text{Ag}^+ = \text{Cu}^{2+} + \text{Ag}$"],
         [r"$\text{Fe}^{3+} + \text{Fe} = 2\text{Fe}^{2+}$", r"$\text{Fe} + 2\text{H}^+ = \text{Fe}^{3+} + \text{H}_2\uparrow$", r"$\text{Cu} + \text{Ag}^+ = \text{Cu}^{2+} + \text{Ag}$"],
         r"$2\text{Fe}^{3+} + \text{Fe} = 3\text{Fe}^{2+}$ 左右 Fe 原子均为 3 个，左端电荷 $+6$ 与右端 $+6$ 相等，符合双守恒。",
         r"Both Fe atoms (3) and total charge (+6) balance on both sides."),
        (r"下列满足原子守恒、净电荷守恒及反应事实的离子方程式是：",
         r"Which ionic equation obeys atom balance, charge balance, and chemical facts?",
         r"$2\text{Al} + 6\text{H}^+ = 2\text{Al}^{3+} + 3\text{H}_2\uparrow$", r"$2\text{Al} + 6\text{H}^+ = 2\text{Al}^{3+} + 3\text{H}_2\uparrow$",
         [r"$\text{Al} + 2\text{H}^+ = \text{Al}^{3+} + \text{H}_2\uparrow$", r"$\text{Fe} + 2\text{H}^+ = \text{Fe}^{3+} + \text{H}_2\uparrow$", r"$\text{Na} + \text{H}_2\text{O} = \text{Na}^+ + \text{OH}^- + \text{H}_2\uparrow$"],
         [r"$\text{Al} + 2\text{H}^+ = \text{Al}^{3+} + \text{H}_2\uparrow$", r"$\text{Fe} + 2\text{H}^+ = \text{Fe}^{3+} + \text{H}_2\uparrow$", r"$\text{Na} + \text{H}_2\text{O} = \text{Na}^+ + \text{OH}^- + \text{H}_2\uparrow$"],
         r"$2\text{Al} + 6\text{H}^+ = 2\text{Al}^{3+} + 3\text{H}_2\uparrow$ 中 Al、H 原子数分别为 2、6，左右净电荷均为 $+6$。",
         r"Al (2), H (6), and net charge (+6) match on both sides."),
        (r"判断下列离子方程式是否同时符合原子与电荷双守恒，书写正确的是：",
         r"Identify the ionic equation that satisfies both atom and net charge conservation:",
         r"$\text{Cl}_2 + 2\text{I}^- = 2\text{Cl}^- + \text{I}_2$", r"$\text{Cl}_2 + 2\text{I}^- = 2\text{Cl}^- + \text{I}_2$",
         [r"$\text{Cl}_2 + \text{I}^- = 2\text{Cl}^- + \text{I}_2$", r"$\text{Fe}^{2+} + \text{Cl}_2 = \text{Fe}^{3+} + 2\text{Cl}^-$", r"$\text{Ba}^{2+} + \text{OH}^- + \text{H}^+ + \text{SO}_4^{2-} = \text{BaSO}_4\downarrow + \text{H}_2\text{O}$"],
         [r"$\text{Cl}_2 + \text{I}^- = 2\text{Cl}^- + \text{I}_2$", r"$\text{Fe}^{2+} + \text{Cl}_2 = \text{Fe}^{3+} + 2\text{Cl}^-$", r"$\text{Ba}^{2+} + \text{OH}^- + \text{H}^+ + \text{SO}_4^{2-} = \text{BaSO}_4\downarrow + \text{H}_2\text{O}$"],
         r"$\text{Cl}_2 + 2\text{I}^- = 2\text{Cl}^- + \text{I}_2$ 两端 Cl 为 2、I 为 2，净电荷均为 $-2$。",
         r"Both sides contain 2 Cl, 2 I, and a net charge of -2."),
    ] if not unseen else [
        (r"依据离子方程式原子守恒与净电荷双守恒校验原则，下列离子方程式书写正确的是：",
         r"According to atom and net charge conservation, which ionic equation is written correctly?",
         r"$\text{Cu} + 2\text{Ag}^+ = \text{Cu}^{2+} + 2\text{Ag}$", r"$\text{Cu} + 2\text{Ag}^+ = \text{Cu}^{2+} + 2\text{Ag}$",
         [r"$\text{Al} + 2\text{H}^+ = \text{Al}^{3+} + \text{H}_2\uparrow$", r"$\text{CaCO}_3 + 2\text{H}^+ = \text{CO}_2\uparrow + \text{H}_2\text{O}$", r"$\text{Fe}^{3+} + \text{Cu} = \text{Fe}^{2+} + \text{Cu}^{2+}$"],
         [r"$\text{Al} + 2\text{H}^+ = \text{Al}^{3+} + \text{H}_2\uparrow$", r"$\text{CaCO}_3 + 2\text{H}^+ = \text{CO}_2\uparrow + \text{H}_2\text{O}$", r"$\text{Fe}^{3+} + \text{Cu} = \text{Fe}^{2+} + \text{Cu}^{2+}$"],
         r"$\text{Cu} + 2\text{Ag}^+ = \text{Cu}^{2+} + 2\text{Ag}$ 中 Cu、Ag 原子守恒，左右净电荷均为 $+2$。",
         r"Atoms (1 Cu, 2 Ag) and net charge (+2) balance."),
        (r"在下列备选离子方程式中，物种拆分、原子个数与净电荷均无误的是：",
         r"Which candidate ionic equation has proper splitting, atom balance, and charge balance?",
         r"$\text{MnO}_2 + 4\text{H}^+ + 2\text{Cl}^- \xlongequal{\Delta} \text{Mn}^{2+} + \text{Cl}_2\uparrow + 2\text{H}_2\text{O}$", r"$\text{MnO}_2 + 4\text{H}^+ + 2\text{Cl}^- \xrightarrow{\Delta} \text{Mn}^{2+} + \text{Cl}_2\uparrow + 2\text{H}_2\text{O}$",
         [r"$\text{MnO}_2 + 2\text{H}^+ + 2\text{Cl}^- \xlongequal{\Delta} \text{Mn}^{2+} + \text{Cl}_2\uparrow + \text{H}_2\text{O}$", r"$\text{CaCO}_3 + 2\text{H}^+ = \text{CO}_2\uparrow + \text{H}_2\text{O}$", r"$\text{Fe}_2\text{O}_3 + 6\text{H}^+ = 2\text{Fe}^{2+} + 3\text{H}_2\text{O}$"],
         [r"$\text{MnO}_2 + 2\text{H}^+ + 2\text{Cl}^- \xrightarrow{\Delta} \text{Mn}^{2+} + \text{Cl}_2\uparrow + \text{H}_2\text{O}$", r"$\text{CaCO}_3 + 2\text{H}^+ = \text{CO}_2\uparrow + \text{H}_2\text{O}$", r"$\text{Fe}_2\text{O}_3 + 6\text{H}^+ = 2\text{Fe}^{2+} + 3\text{H}_2\text{O}$"],
         r"$\text{MnO}_2 + 4\text{H}^+ + 2\text{Cl}^- \xlongequal{\Delta} \text{Mn}^{2+} + \text{Cl}_2\uparrow + 2\text{H}_2\text{O}$ 两端 Mn、O、H、Cl 守恒，净电荷均为 $+2$。",
         r"All atoms (Mn, O, H, Cl) and net charge (+2) balance cleanly."),
        (r"下列离子方程式经原子守恒与电荷守恒双重检验后完全正确的是：",
         r"Which ionic equation passes both atom balance and net charge balance verification?",
         r"$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$", r"$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$",
         [r"$\text{Fe}^{2+} + \text{Cl}_2 = \text{Fe}^{3+} + 2\text{Cl}^-$", r"$\text{Fe} + 2\text{H}^+ = \text{Fe}^{3+} + \text{H}_2\uparrow$", r"$\text{Cu} + \text{Ag}^+ = \text{Cu}^{2+} + \text{Ag}$"],
         [r"$\text{Fe}^{2+} + \text{Cl}_2 = \text{Fe}^{3+} + 2\text{Cl}^-$", r"$\text{Fe} + 2\text{H}^+ = \text{Fe}^{3+} + \text{H}_2\uparrow$", r"$\text{Cu} + \text{Ag}^+ = \text{Cu}^{2+} + \text{Ag}$"],
         r"$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$ 左右各有 2 Fe、2 Cl，电荷均为 $+4$。",
         r"Each side has 2 Fe, 2 Cl, and +4 net charge."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_charge_not_balanced", "hc_atom_not_balanced", "hc_weak_electrolyte_split"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（查物种拆分）：确认强酸、强碱、可溶性盐拆写为离子，沉淀、弱电解质、气体保留化学式。",
            r"第2步（查原子守恒）：逐一核对等号两侧每一种元素的原子个数是否相等。",
            r"第3步（查电荷守恒）：计算等号左右两侧所有离子的带电代数和是否完全一致。",
        ),
    )


def _hc_u01_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 氧化剂、还原剂、氧化产物与还原产物四概念配对
    pool = [
        (r"反应 $\text{MnO}_2 + 4\text{HCl(浓)} \xlongequal{\Delta} \text{MnCl}_2 + \text{Cl}_2\uparrow + 2\text{H}_2\text{O}$ 中，氧化剂与氧化产物的配对分别是：",
         r"In $\text{MnO}_2 + 4\text{HCl(conc.)} \xrightarrow{\Delta} \text{MnCl}_2 + \text{Cl}_2\uparrow + 2\text{H}_2\text{O}$, identify the oxidant and oxidation product:",
         r"氧化剂为 $\text{MnO}_2$，氧化产物为 $\text{Cl}_2$", r"Oxidant: $\text{MnO}_2$; oxidation product: $\text{Cl}_2$",
         [r"氧化剂为 $\text{HCl}$，氧化产物为 $\text{MnCl}_2$", r"氧化剂为 $\text{MnO}_2$，氧化产物为 $\text{MnCl}_2$", r"氧化剂为 $\text{Cl}_2$，氧化产物为 $\text{HCl}$"],
         [r"Oxidant: $\text{HCl}$; oxidation product: $\text{MnCl}_2$", r"Oxidant: $\text{MnO}_2$; oxidation product: $\text{MnCl}_2$", r"Oxidant: $\text{Cl}_2$; oxidation product: $\text{HCl}$"],
         r"$\text{Mn}$ 由 $+4 \to +2$ 降价得电子，故 $\text{MnO}_2$ 为氧化剂；$\text{Cl}$ 由 $-1 \to 0$ 升价失电子，故 $\text{Cl}_2$ 为氧化产物。",
         r"Mn drops from +4 to +2 ($\text{MnO}_2$ is oxidant); Cl rises from -1 to 0 ($\text{Cl}_2$ is oxidation product)."),
        (r"反应 $\text{Cu} + 2\text{H}_2\text{SO}_4(\text{浓}) \xlongequal{\Delta} \text{CuSO}_4 + \text{SO}_2\uparrow + 2\text{H}_2\text{O}$ 中，氧化剂与氧化产物分别是：",
         r"In $\text{Cu} + 2\text{H}_2\text{SO}_4(\text{conc.}) \xrightarrow{\Delta} \text{CuSO}_4 + \text{SO}_2\uparrow + 2\text{H}_2\text{O}$, identify the oxidant and oxidation product:",
         r"氧化剂为 $\text{H}_2\text{SO}_4$，氧化产物为 $\text{CuSO}_4$", r"Oxidant: $\text{H}_2\text{SO}_4$; oxidation product: $\text{CuSO}_4$",
         [r"氧化剂为 $\text{Cu}$，氧化产物为 $\text{SO}_2$", r"氧化剂为 $\text{H}_2\text{SO}_4$，氧化产物为 $\text{SO}_2$", r"氧化剂为 $\text{SO}_2$，氧化产物为 $\text{H}_2\text{O}$"],
         [r"Oxidant: $\text{Cu}$; oxidation product: $\text{SO}_2$", r"Oxidant: $\text{H}_2\text{SO}_4$; oxidation product: $\text{SO}_2$", r"Oxidant: $\text{SO}_2$; oxidation product: $\text{H}_2\text{O}$"],
         r"$\text{S}$ 由 $+6 \to +4$ 降价，故 $\text{H}_2\text{SO}_4$ 作氧化剂；$\text{Cu}$ 由 $0 \to +2$ 升价，故 $\text{CuSO}_4$ 为氧化产物。",
         r"S(+6 -> +4) makes $\text{H}_2\text{SO}_4$ the oxidant; Cu(0 -> +2) gives $\text{CuSO}_4$ as oxidation product."),
        (r"反应 $2\text{H}_2\text{S} + \text{SO}_2 = 3\text{S}\downarrow + 2\text{H}_2\text{O}$ 中，氧化剂与还原剂的配对及对应产物描述正确的是：",
         r"In $2\text{H}_2\text{S} + \text{SO}_2 = 3\text{S}\downarrow + 2\text{H}_2\text{O}$, identify the oxidant and reductant:",
         r"氧化剂为 $\text{SO}_2$，还原剂为 $\text{H}_2\text{S}$", r"Oxidant: $\text{SO}_2$; reductant: $\text{H}_2\text{S}$",
         [r"氧化剂为 $\text{H}_2\text{S}$，还原剂为 $\text{SO}_2$", r"氧化剂为 $\text{S}$，还原剂为 $\text{H}_2\text{O}$", r"氧化产物与还原产物的物质的量之比为 $1:2$"],
         [r"Oxidant: $\text{H}_2\text{S}$; reductant: $\text{SO}_2$", r"Oxidant: $\text{S}$; reductant: $\text{H}_2\text{O}$", r"Oxidation product to reduction product ratio is $1:2$"],
         r"$\text{SO}_2$ 中 $\text{S}(+4 \to 0)$ 降价作氧化剂，$\text{H}_2\text{S}$ 中 $\text{S}(-2 \to 0)$ 升价作还原剂，氧化产物与还原产物均为 $\text{S}$ 且比例为 $2:1$。",
         r"S(+4 -> 0) in $\text{SO}_2$ is oxidant; S(-2 -> 0) in $\text{H}_2\text{S}$ is reductant."),
    ] if not unseen else [
        (r"反应 $2\text{KMnO}_4 + 16\text{HCl(浓)} = 2\text{KCl} + 2\text{MnCl}_2 + 5\text{Cl}_2\uparrow + 8\text{H}_2\text{O}$ 中，还原剂与还原产物对应正确的是：",
         r"In $2\text{KMnO}_4 + 16\text{HCl(conc.)} = 2\text{KCl} + 2\text{MnCl}_2 + 5\text{Cl}_2\uparrow + 8\text{H}_2\text{O}$, identify the reductant and reduction product:",
         r"还原剂为 $\text{HCl}$，还原产物为 $\text{MnCl}_2$", r"Reductant: $\text{HCl}$; reduction product: $\text{MnCl}_2$",
         [r"还原剂为 $\text{KMnO}_4$，还原产物为 $\text{Cl}_2$", r"还原剂为 $\text{HCl}$，还原产物为 $\text{Cl}_2$", r"还原剂为 $\text{MnCl}_2$，还原产物为 $\text{KCl}$"],
         [r"Reductant: $\text{KMnO}_4$; reduction product: $\text{Cl}_2$", r"Reductant: $\text{HCl}$; reduction product: $\text{Cl}_2$", r"Reductant: $\text{MnCl}_2$; reduction product: $\text{KCl}$"],
         r"部分 $\text{Cl}^-$ 由 $-1 \to 0$ 升价，故 $\text{HCl}$ 是还原剂；$\text{Mn}$ 由 $+7 \to +2$ 降价得电子，故 $\text{MnCl}_2$ 是还原产物。",
         r"Cl(-1) is oxidized to $\text{Cl}_2$ ($\text{HCl}$ is reductant); Mn(+7) is reduced to $\text{MnCl}_2$."),
        (r"反应 $3\text{Cu} + 8\text{HNO}_3(\text{稀}) = 3\text{Cu(NO}_3)_2 + 2\text{NO}\uparrow + 4\text{H}_2\text{O}$ 中，还原剂与还原产物分别是：",
         r"In $3\text{Cu} + 8\text{HNO}_3(\text{dil.}) = 3\text{Cu(NO}_3)_2 + 2\text{NO}\uparrow + 4\text{H}_2\text{O}$, identify the reductant and reduction product:",
         r"还原剂为 $\text{Cu}$，还原产物为 $\text{NO}$", r"Reductant: $\text{Cu}$; reduction product: $\text{NO}$",
         [r"还原剂为 $\text{HNO}_3$，还原产物为 $\text{Cu(NO}_3)_2$", r"还原剂为 $\text{Cu}$，还原产物为 $\text{Cu(NO}_3)_2$", r"还原剂为 $\text{NO}$，还原产物为 $\text{HNO}_3$"],
         [r"Reductant: $\text{HNO}_3$; reduction product: $\text{Cu(NO}_3)_2$", r"Reductant: $\text{Cu}$; reduction product: $\text{Cu(NO}_3)_2$", r"Reductant: $\text{NO}$; reduction product: $\text{HNO}_3$"],
         r"$\text{Cu}$ 由 $0 \to +2$ 失电子作还原剂；部分 $\text{N}$ 由 $+5 \to +2$ 得电子生成还原产物 $\text{NO}$。",
         r"Cu(0 -> +2) is the reductant; N(+5 -> +2) yields reduction product $\text{NO}$."),
        (r"在自身氧化还原反应 $\text{Cl}_2 + 2\text{NaOH} = \text{NaCl} + \text{NaClO} + \text{H}_2\text{O}$ 中，还原剂与还原产物对应正确的是：",
         r"In disproportionation $\text{Cl}_2 + 2\text{NaOH} = \text{NaCl} + \text{NaClO} + \text{H}_2\text{O}$, identify the reductant and reduction product:",
         r"还原剂为 $\text{Cl}_2$，还原产物为 $\text{NaCl}$", r"Reductant: $\text{Cl}_2$; reduction product: $\text{NaCl}$",
         [r"还原剂为 $\text{NaOH}$，还原产物为 $\text{NaClO}$", r"还原剂为 $\text{Cl}_2$，还原产物为 $\text{NaClO}$", r"还原剂为 $\text{NaCl}$，还原产物为 $\text{H}_2\text{O}$"],
         [r"Reductant: $\text{NaOH}$; reduction product: $\text{NaClO}$", r"Reductant: $\text{Cl}_2$; reduction product: $\text{NaClO}$", r"Reductant: $\text{NaCl}$; reduction product: $\text{H}_2\text{O}$"],
         r"$\text{Cl}_2$ 发生歧化：部分 $\text{Cl}(0 \to +1)$ 失电子体现还原性，另一部分 $\text{Cl}(0 \to -1)$ 得电子生成还原产物 $\text{NaCl}$。",
         r"$\text{Cl}_2$ acts as both oxidant and reductant; Cl(0 -> -1) gives reduction product $\text{NaCl}$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_oxidant_reductant_swap", "hc_ox_state_assign_err", "hc_redox_e_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（标价态变化）：标出反应前后变价元素的化合价，区分升价元素与降价元素。",
            r"第2步（定剂看反应物）：升价失电子者为还原剂，降价得电子者为氧化剂（四概念配对口诀：升失氧还原剂，降得还氧化剂）。",
            r"第3步（定产物看生成物）：还原剂对应生成氧化产物，氧化剂对应生成还原产物。",
        ),
    )


def _hc_u02_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Na2O2 与 H2O/CO2 自身歧化方程式与电子转移计量
    if not unseen:
        n_na2o2 = rng.choice([1, 2, 3, 4])
        e_ans = n_na2o2
        s_zh = rf"在反应 $2\text{{Na}}_2\text{{O}}_2 + 2\text{{CO}}_2 = 2\text{{Na}}_2\text{{CO}}_3 + \text{{O}}_2$ 中，若有 ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ 完全反应，则转移的电子数为："
        s_en = rf"In $2\text{{Na}}_2\text{{O}}_2 + 2\text{{CO}}_2 = 2\text{{Na}}_2\text{{CO}}_3 + \text{{O}}_2$, how many electrons transfer when ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ reacts?"
        c_zh, c_en = rf"${e_ans}N_A$", rf"${e_ans}N_A$"
        d_zh = [rf"${2*e_ans}N_A$", rf"${4*e_ans}N_A$", rf"${0.5*e_ans:g}N_A$"]
        d_en = [rf"${2*e_ans}N_A$", rf"${4*e_ans}N_A$", rf"${0.5*e_ans:g}N_A$"]
        ex_zh = rf"$\text{{Na}}_2\text{{O}}_2$ 中氧为 $-1$ 价，发生自身歧化：一半升至 $0$ 价生成 $\text{{O}}_2$，一半降至 $-2$ 价进入 $\text{{Na}}_2\text{{CO}}_3$，故 $1\text{{ mol Na}}_2\text{{O}}_2$ 转移 $1\text{{ mol}}$ 电子，${n_na2o2}\text{{ mol}}$ 转移 ${e_ans}N_A$。"
        ex_en = r"Peroxide oxygens (-1) disproportionate to 0 and -2; each mol of $\text{Na}_2\text{O}_2$ transfers 1 mol $e^-$."
    else:
        n_na2o2 = rng.choice([1, 2, 4])
        n_o2 = 0.5 * n_na2o2
        s_zh = rf"向足量水（含滴加酚酞）中加入 ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ 充分反应，关于其自身歧化方程式与电子转移计量的说法正确的是："
        s_en = rf"When ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ reacts completely with excess water, which statement on disproportionation and electron transfer is true?"
        c_zh, c_en = rf"生成 ${n_o2:g}\text{{ mol O}}_2$，转移电子数为 ${n_na2o2}N_A$", rf"Produces ${n_o2:g}\text{{ mol O}}_2$ and transfers ${n_na2o2}N_A$ electrons"
        d_zh = [rf"生成 ${n_o2:g}\text{{ mol O}}_2$，转移电子数为 ${2*n_na2o2}N_A$", rf"生成 ${n_na2o2}\text{{ mol O}}_2$，转移电子数为 ${2*n_na2o2}N_A$", rf"生成 ${n_o2:g}\text{{ mol O}}_2$，其中水作还原剂"]
        d_en = [rf"Produces ${n_o2:g}\text{{ mol O}}_2$ and transfers ${2*n_na2o2}N_A$ electrons", rf"Produces ${n_na2o2}\text{{ mol O}}_2$ and transfers ${2*n_na2o2}N_A$ electrons", r"Water acts as the reductant"]
        ex_zh = rf"$2\text{{Na}}_2\text{{O}}_2 + 2\text{{H}}_2\text{{O}} = 4\text{{NaOH}} + \text{{O}}_2\uparrow$ 中，$\text{{Na}}_2\text{{O}}_2$ 既是氧化剂又是还原剂，每生成 $1\text{{ mol O}}_2$ 转移 $2\text{{ mol}}$ 电子，${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ 生成 ${n_o2:g}\text{{ mol O}}_2$ 并转移 ${n_na2o2}N_A$。"
        ex_en = rf"Both $\text{{O}}$ atoms in $\text{{O}}_2$ come from $\text{{Na}}_2\text{{O}}_2$ (-1 to 0), transferring ${n_na2o2}N_A$ electrons."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_na2o2_fe_al_stoich", "hc_disprop_e_count_err", "hc_redox_e_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（判氧价态）：确定 $\text{Na}_2\text{O}_2$ 中过氧根 $\text{O}_2^{2-}$ 的氧元素平均为 $-1$ 价。",
            r"第2步（写歧化关系）：$\text{H}_2\text{O}$ 与 $\text{CO}_2$ 中的氧价态不变，$\text{Na}_2\text{O}_2$ 自身发生 $-1 \to 0$ 与 $-1 \to -2$ 歧化。",
            r"第3步（计电子转移）：按单向转移电子总数计算：$2\text{ mol Na}_2\text{O}_2 \sim 1\text{ mol O}_2 \sim 2\text{ mol }e^-$。",
        ),
    )


def _hc_u02_t06_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 物质的量 n、摩尔质量 M（g/mol）与 N=nN_A 基本换算
    if not unseen:
        mass, m_val, name, form = rng.choice([(8.8, 44, "二氧化碳", r"\text{CO}_2"), (3.4, 17, "氨气", r"\text{NH}_3"), (9.0, 18, "水", r"\text{H}_2\text{O}")])
        n_val = round(mass / m_val, 2)
        s_zh = rf"已知 ${mass}\text{{ g}}$ {name}（${form}$，摩尔质量 $M={m_val}\text{{ g/mol}}$），其物质的量 $n$ 与分子数 $N$ 分别为："
        s_en = rf"For ${mass}\text{{ g}}$ of ${form}$ ($M={m_val}\text{{ g/mol}}$), calculate amount $n$ and molecule count $N$:"
        c_zh, c_en = rf"$n = {n_val}\text{{ mol}}$，$N = {n_val}N_A$", rf"$n = {n_val}\text{{ mol}}$, $N = {n_val}N_A$"
        d_zh = [rf"$n = {n_val*10:g}\text{{ mol}}$，$N = {n_val*10:g}N_A$", rf"$n = {mass}\text{{ mol}}$，$N = {mass}N_A$", rf"$n = {n_val}\text{{ mol}}$，$N = {n_val*2:g}N_A$"]
        d_en = [rf"$n = {n_val*10:g}\text{{ mol}}$, $N = {n_val*10:g}N_A$", rf"$n = {mass}\text{{ mol}}$, $N = {mass}N_A$", rf"$n = {n_val}\text{{ mol}}$, $N = {n_val*2:g}N_A$"]
        ex_zh = rf"由 $n = \frac{{m}}{{M}} = \frac{{{mass}}}{{{m_val}}} = {n_val}\text{{ mol}}$，再由 $N = nN_A$ 得分子数为 ${n_val}N_A$。"
        ex_en = rf"$n = m/M = {mass}/{m_val} = {n_val}\text{{ mol}}$ and $N = nN_A = {n_val}N_A$."
    else:
        m_o = rng.choice([16, 32, 48])
        n_o = m_o // 16
        s_zh = rf"关于 ${m_o}\text{{ g}}$ 氧元素组成的物质、摩尔质量 $M$（单位 $\text{{g/mol}}$）与微观粒子数 $N=nN_A$ 的判断，正确的是："
        s_en = rf"Which statement on ${m_o}\text{{ g}}$ oxygen species, molar mass $M$ ($\text{{g/mol}}$), and $N=nN_A$ is correct?"
        c_zh, c_en = rf"${m_o}\text{{ g O}}_2$ 与 ${m_o}\text{{ g O}}_3$ 所含氧原子总数均为 ${n_o}N_A$", rf"Both ${m_o}\text{{ g O}}_2$ and ${m_o}\text{{ g O}}_3$ contain ${n_o}N_A$ oxygen atoms"
        d_zh = [r"$\text{H}_2\text{SO}_4$ 的摩尔质量等于 $98\text{ g}$", r"$1\text{ mol CH}_4$ 分子所含质子数为 $6N_A$", r"$0.5\text{ mol Na}_2\text{SO}_4$ 中含有的 $\text{Na}^+$ 数目为 $0.5N_A$"]
        d_en = [r"The molar mass of $\text{H}_2\text{SO}_4$ is $98\text{ g}$", r"$1\text{ mol CH}_4$ contains $6N_A$ protons", r"$0.5\text{ mol Na}_2\text{SO}_4$ contains $0.5N_A$ $\text{Na}^+$"]
        ex_zh = rf"${m_o}\text{{ g}}$ 无论组成 $\text{{O}}_2$ 还是 $\text{{O}}_3$，氧原子物质的量均为 $\frac{{{m_o}\text{{ g}}}}{{16\text{{ g/mol}}}}={n_o}\text{{ mol}}$，故均含 ${n_o}N_A$ 个氧原子；摩尔质量单位应为 $\text{{g/mol}}$。"
        ex_en = rf"${m_o}\text{{ g}}$ of pure O atoms equals ${n_o}\text{{ mol}}$ (${n_o}N_A$ O atoms) regardless of allotrope."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_molar_mass_na_unit", "hc_mole_micro_scope_err", "hc_stp_224_non_gas"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定摩尔质量）：摩尔质量在数值上等于相对分子（或原子）质量，单位为 $\text{g/mol}$。",
            r"第2步（求物质的量）：利用公式 $n = m/M$ 计算物质（或指定原子）的物质的量。",
            r"第3步（换算微观数）：结合粒子组成与 $N = nN_A$ 计算微粒数或原子/电子总数。",
        ),
    )


def _hc_u02_t09_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 过量计算先比较 n/ν 判定限量反应物并求产物与剩余量
    if not unseen:
        n_fe = rng.choice([0.2, 0.3, 0.4])
        n_cl2 = 0.6
        # 2Fe + 3Cl2 = 2FeCl3 -> Fe/2 vs Cl2/3
        fe_ratio = n_fe / 2
        cl_ratio = n_cl2 / 3
        prod = round(min(fe_ratio, cl_ratio) * 2, 2)
        rem_cl = round(n_cl2 - prod * 1.5, 2)
        s_zh = rf"在点燃条件下将 ${n_fe}\text{{ mol Fe}}$ 与 ${n_cl2}\text{{ mol Cl}}_2$ 充分反应（$2\text{{Fe}} + 3\text{{Cl}}_2 \xlongequal{{\text{{点燃}}}} 2\text{{FeCl}}_3$），先比较 $n/\nu$ 判定限量反应物后，生成 $\text{{FeCl}}_3$ 与剩余反应物的物质的量分别为："
        s_en = rf"When ${n_fe}\text{{ mol Fe}}$ reacts with ${n_cl2}\text{{ mol Cl}}_2$ ($2\text{{Fe}} + 3\text{{Cl}}_2 = 2\text{{FeCl}}_3$), find $\text{{FeCl}}_3$ formed and excess remaining:"
        c_zh, c_en = rf"${prod}\text{{ mol FeCl}}_3$，剩余 ${rem_cl}\text{{ mol Cl}}_2$", rf"${prod}\text{{ mol FeCl}}_3$, ${rem_cl}\text{{ mol Cl}}_2$ left"
        wrong_prod = round(cl_ratio * 2, 2)
        d_zh = [rf"${wrong_prod}\text{{ mol FeCl}}_3$，无剩余", rf"${round(n_fe + n_cl2, 2)}\text{{ mol FeCl}}_3$", rf"${prod}\text{{ mol FeCl}}_3$，剩余 ${round(n_cl2 - n_fe, 2)}\text{{ mol Cl}}_2$"]
        d_en = [rf"${wrong_prod}\text{{ mol FeCl}}_3$, none left", rf"${round(n_fe + n_cl2, 2)}\text{{ mol FeCl}}_3$", rf"${prod}\text{{ mol FeCl}}_3$, ${round(n_cl2 - n_fe, 2)}\text{{ mol Cl}}_2$ left"]
        ex_zh = rf"$n(\text{{Fe}})/\nu = {n_fe}/2 = {fe_ratio:.2f} \le n(\text{{Cl}}_2)/\nu = {n_cl2}/3 = {cl_ratio:.2f}$，故 $\text{{Fe}}$ 为限量反应物，生成 ${prod}\text{{ mol FeCl}}_3$，消耗 $\text{{Cl}}_2$ 为 ${prod*1.5:.2f}\text{{ mol}}$，剩余 ${rem_cl}\text{{ mol}}$。"
        ex_en = rf"Compare $n/\nu$: Fe ({fe_ratio:.2f}) <= $\text{{Cl}}_2$ ({cl_ratio:.2f}), so Fe is limiting."
    else:
        n_na = rng.choice([0.2, 0.4, 0.6])
        n_acid = round(n_na / 2, 2)
        n_h2 = round(n_na / 2, 2)
        s_zh = rf"将 ${n_na}\text{{ mol Na}}$ 投入含 ${n_acid}\text{{ mol H}}_2\text{{SO}}_4$ 的稀硫酸中充分反应，比较 $n/\nu$ 判定限量反应物并求产生 $\text{{H}}_2$ 的总物质的量为："
        s_en = rf"Add ${n_na}\text{{ mol Na}}$ into dilute solution containing ${n_acid}\text{{ mol H}}_2\text{{SO}}_4$; find total $\text{{H}}_2$ produced:"
        c_zh, c_en = rf"${n_h2}\text{{ mol}}$", rf"${n_h2}\text{{ mol}}$"
        d_zh = [rf"${n_na}\text{{ mol}}$", rf"${round(n_h2/2, 2)}\text{{ mol}}$", rf"${round(n_na + n_acid, 2)}\text{{ mol}}$"]
        d_en = [rf"${n_na}\text{{ mol}}$", rf"${round(n_h2/2, 2)}\text{{ mol}}$", rf"${round(n_na + n_acid, 2)}\text{{ mol}}$"]
        ex_zh = rf"$\text{{Na}}$ 与 $\text{{H}}^+$（共 ${n_na}\text{{ mol}}$）按 $2\text{{Na}} + 2\text{{H}}^+ = 2\text{{Na}}^+ + \text{{H}}_2\uparrow$ 恰好完全反应，产生 ${n_h2}\text{{ mol H}}_2$。"
        ex_en = rf"${n_na}\text{{ mol Na}}$ reacts completely with ${n_na}\text{{ mol H}}^+$ to release ${n_h2}\text{{ mol H}}_2$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_limiting_reagent_miss", "hc_atom_not_balanced", "hc_n_s_cl_redox_prod"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（配平列比）：写出配平化学方程式并确定各反应物的化学计量数 $\nu$。",
            r"第2步（比值判限量）：分别计算 $n_A/\nu_A$ 与 $n_B/\nu_B$，商值较小者为限量反应物。",
            r"第3步（依限量求量）：严格用限量反应物的消耗量推算生成物产量及过量反应物的剩余量。",
        ),
    )


def _hc_u03_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 必修必做实验 #2：“铁三角” Fe/Fe2+/Fe3+ 相互转化及覆铜板刻蚀离子式
    pool = [
        (r"在制作印刷电路板（覆铜板刻蚀）时，利用“铁三角”转化原理，常用 $\text{FeCl}_3$ 溶液蚀刻铜箔，其离子方程式为：",
         r"Write the ionic equation for etching copper foil on circuit boards using $\text{FeCl}_3$ solution:",
         r"$2\text{Fe}^{3+} + \text{Cu} = 2\text{Fe}^{2+} + \text{Cu}^{2+}$", r"$2\text{Fe}^{3+} + \text{Cu} = 2\text{Fe}^{2+} + \text{Cu}^{2+}$",
         [r"$\text{Fe}^{3+} + \text{Cu} = \text{Fe}^{2+} + \text{Cu}^{2+}$", r"$2\text{Fe}^{3+} + 3\text{Cu} = 2\text{Fe} + 3\text{Cu}^{2+}$", r"$2\text{FeCl}_3 + \text{Cu} = 2\text{FeCl}_2 + \text{CuCl}_2$"],
         [r"$\text{Fe}^{3+} + \text{Cu} = \text{Fe}^{2+} + \text{Cu}^{2+}$", r"$2\text{Fe}^{3+} + 3\text{Cu} = 2\text{Fe} + 3\text{Cu}^{2+}$", r"$2\text{FeCl}_3 + \text{Cu} = 2\text{FeCl}_2 + \text{CuCl}_2$"],
         r"$\text{Fe}^{3+}$ 将 $\text{Cu}$ 氧化为 $\text{Cu}^{2+}$ 而自身被还原为 $\text{Fe}^{2+}$，离子式为 $2\text{Fe}^{3+} + \text{Cu} = 2\text{Fe}^{2+} + \text{Cu}^{2+}$。",
         r"$\text{Fe}^{3+}$ oxidizes $\text{Cu}$ to $\text{Cu}^{2+}$ and is reduced to $\text{Fe}^{2+}$."),
        (r"在“铁三角”转化中，欲除去 $\text{FeCl}_2$ 溶液中混有的少量 $\text{FeCl}_3$ 杂质而不引入新杂质，应加入的试剂及离子方程式是：",
         r"To remove trace $\text{FeCl}_3$ impurity from $\text{FeCl}_2$ solution without introducing new impurities, select the reagent and ionic equation:",
         r"加入过量铁粉：$2\text{Fe}^{3+} + \text{Fe} = 3\text{Fe}^{2+}$", r"Excess Fe powder: $2\text{Fe}^{3+} + \text{Fe} = 3\text{Fe}^{2+}$",
         [r"加入过量铜粉：$2\text{Fe}^{3+} + \text{Cu} = 2\text{Fe}^{2+} + \text{Cu}^{2+}$", r"通入氯气：$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$", r"加入过量铁粉：$\text{Fe}^{3+} + \text{Fe} = 2\text{Fe}^{2+}$"],
         [r"Excess Cu powder: introduces $\text{Cu}^{2+}$", r"Bubble $\text{Cl}_2$: oxidizes $\text{Fe}^{2+}$", r"$\text{Fe}^{3+} + \text{Fe} = 2\text{Fe}^{2+}$"],
         r"过量铁粉可将 $\text{Fe}^{3+}$ 还原为 $\text{Fe}^{2+}$ 且过滤即可除尽多余铁粉；铜粉会引入 $\text{Cu}^{2+}$ 新杂质。",
         r"Excess Fe reduces $\text{Fe}^{3+}$ to $\text{Fe}^{2+}$ cleanly without introducing foreign ions."),
        (r"向新制 $\text{FeCl}_2$ 溶液中通入 $\text{Cl}_2$ 实现“铁三角” $\text{Fe}^{2+} \to \text{Fe}^{3+}$ 转化，下列离子方程式与实验现象均正确的是：",
         r"Bubble $\text{Cl}_2$ into freshly prepared $\text{FeCl}_2$ solution. Which ionic equation and observation are correct?",
         r"$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$，溶液由浅绿色变为棕黄色", r"$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$, light green turns brownish yellow",
         [r"$\text{Fe}^{2+} + \text{Cl}_2 = \text{Fe}^{3+} + 2\text{Cl}^-$，溶液呈血红色", r"$2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$，产生红褐色沉淀", r"$\text{Fe}^{2+}$ 遇 $\text{Cl}_2$ 不发生氧化还原反应"],
         [r"$\text{Fe}^{2+} + \text{Cl}_2 = \text{Fe}^{3+} + 2\text{Cl}^-$", r"Forms reddish-brown precipitate directly", r"No redox reaction occurs"],
         r"$\text{Cl}_2$ 将浅绿色的 $\text{Fe}^{2+}$ 氧化为棕黄色的 $\text{Fe}^{3+}$，配平得 $2\text{Fe}^{2+} + \text{Cl}_2 = 2\text{Fe}^{3+} + 2\text{Cl}^-$。",
         r"$\text{Cl}_2$ oxidizes pale-green $\text{Fe}^{2+}$ to yellow-brown $\text{Fe}^{3+}$."),
    ] if not unseen else [
        (r"在“铁三角” $\text{Fe}/\text{Fe}^{2+}/\text{Fe}^{3+}$ 检验与转化实验中，若要检验某 $\text{FeCl}_2$ 溶液中是否同时混有少量 $\text{Fe}^{3+}$，应选用的最佳试剂组合及现象判断为：",
         r"To detect trace $\text{Fe}^{3+}$ impurity inside a $\text{FeCl}_2$ solution, which reagent gives the unambiguous test?",
         r"先滴加 $\text{KSCN}$ 溶液立即变红说明含 $\text{Fe}^{3+}$；另取液加 $\text{K}_3[\text{Fe(CN)}_6]$ 产生蓝色沉淀确认含 $\text{Fe}^{2+}$", r"$\text{KSCN}$ turns red for $\text{Fe}^{3+}$; separate $\text{K}_3[\text{Fe(CN)}_6]$ gives blue precipitate for $\text{Fe}^{2+}$",
         [r"直接向溶液中通入 $\text{Cl}_2$ 后再加 $\text{KSCN}$ 溶液变红即可证明原溶液含 $\text{Fe}^{3+}$", r"直接滴加 $\text{NaOH}$ 溶液观察白色沉淀即可证明不含 $\text{Fe}^{3+}$", r"向溶液中滴加酸性 $\text{KMnO}_4$ 溶液褪色证明含 $\text{Fe}^{3+}$"],
         [r"Bubble $\text{Cl}_2$ then add $\text{KSCN}$ to confirm original $\text{Fe}^{3+}$", r"Add $\text{NaOH}$ directly for white precipitate", r"Decolorization of acidic $\text{KMnO}_4$ proves $\text{Fe}^{3+}$"],
         r"$\text{KSCN}$ 专一检验 $\text{Fe}^{3+}$（血红色）而不受 $\text{Fe}^{2+}$ 干扰；$\text{K}_3[\text{Fe(CN)}_6]$（铁氰化钾）专一检验 $\text{Fe}^{2+}$（蓝色沉淀），若先通 $\text{Cl}_2$ 会把原 $\text{Fe}^{2+}$ 氧化造成误判。",
         r"$\text{KSCN}$ selectively detects $\text{Fe}^{3+}$; $\text{K}_3[\text{Fe(CN)}_6]$ selectively detects $\text{Fe}^{2+}$."),
        (r"检验工业刻蚀废液中是否同时存在 $\text{Fe}^{3+}$ 与未反应完的 $\text{Fe}^{2+}$（含 $\text{Cu}^{2+}$、$\text{Cl}^-$ 干扰）时，利用“铁三角”检验原理最可靠的方案是：",
         r"Which protocol reliably detects both $\text{Fe}^{3+}$ and $\text{Fe}^{2+}$ in spent etching solution containing $\text{Cu}^{2+}$ and $\text{Cl}^-$?",
         r"一份加 $\text{KSCN}$ 变红证含 $\text{Fe}^{3+}$；另一份加 $\text{K}_3[\text{Fe(CN)}_6]$ 生成蓝色沉淀证含 $\text{Fe}^{2+}$", r"One aliquot with $\text{KSCN}$ turns red ($\text{Fe}^{3+}$); another with $\text{K}_3[\text{Fe(CN)}_6]$ forms blue precipitate ($\text{Fe}^{2+}$)",
         [r"直接用酸性 $\text{KMnO}_4$ 溶液褪色检验 $\text{Fe}^{2+}$", r"先加入新制氯水后再滴加 $\text{KSCN}$ 变红证原溶液含 $\text{Fe}^{2+}$", r"加入足量 $\text{NaOH}$ 溶液，若只见灰绿色沉淀则不含 $\text{Fe}^{3+}$"],
         [r"Use acidic $\text{KMnO}_4$ despite high $\text{Cl}^-$", r"Add chlorine water then $\text{KSCN}$ directly", r"NaOH gray-green precipitate excludes $\text{Fe}^{3+}$"],
         r"溶液中含大量 $\text{Cl}^-$ 会还原酸性 $\text{KMnO}_4$ 造成干扰，因此检验 $\text{Fe}^{2+}$ 应选特征试剂 $\text{K}_3[\text{Fe(CN)}_6]$；$\text{Fe}^{3+}$ 用 $\text{KSCN}$ 检验。",
         r"High $\text{Cl}^-$ interferes with $\text{KMnO}_4$; $\text{K}_3[\text{Fe(CN)}_6]$ specifically detects $\text{Fe}^{2+}$ without $\text{Cl}^-$ interference."),
        (r"关于“铁三角” $\text{Fe}/\text{Fe}^{2+}/\text{Fe}^{3+}$ 互相转化的离子方程式与检验方法，下列判断正确的是：",
         r"Which statement on interconversion and testing in the iron triangle ($\text{Fe}/\text{Fe}^{2+}/\text{Fe}^{3+}$) is correct?",
         r"$\text{Fe}^{3+}$ 与 $\text{I}^-$ 发生反应 $2\text{Fe}^{3+} + 2\text{I}^- = 2\text{Fe}^{2+} + \text{I}_2$，故检验含 $\text{I}^-$ 废液中的 $\text{Fe}^{2+}$ 仍需用 $\text{K}_3[\text{Fe(CN)}_6]$", r"$\text{Fe}^{3+}$ oxidizes $\text{I}^-$ ($2\text{Fe}^{3+} + 2\text{I}^- = 2\text{Fe}^{2+} + \text{I}_2$); $\text{K}_3[\text{Fe(CN)}_6]$ tests $\text{Fe}^{2+}$",
         [r"$\text{Fe}^{3+}$ 可将 $\text{Cu}$ 直接氧化为 $\text{Cu}^{2+}$ 而自身被还原为单质 $\text{Fe}$", r"$\text{FeCl}_3$ 溶液能用铜粉除去其中混有的少量 $\text{FeCl}_2$", r"用过量 $\text{KSCN}$ 与 $\text{Fe}^{2+}$ 反应可产生特征红色沉淀"],
         [r"$\text{Fe}^{3+}$ is reduced by Cu to metallic Fe", r"Copper powder purifies $\text{FeCl}_3$ from $\text{FeCl}_2$", r"$\text{KSCN}$ gives red color directly with $\text{Fe}^{2+}$"],
         r"$\text{Fe}^{3+}$ 氧化性强于 $\text{I}_2$ 与 $\text{Cu}^{2+}$，能将 $\text{I}^-$ 氧化为 $\text{I}_2$、将 $\text{Cu}$ 氧化为 $\text{Cu}^{2+}$ 自身均降为 $\text{Fe}^{2+}$；$\text{K}_3[\text{Fe(CN)}_6]$ 专一检验 $\text{Fe}^{2+}$。",
         r"$\text{Fe}^{3+}$ oxidizes $\text{I}^-$ to $\text{I}_2$ and Cu to $\text{Cu}^{2+}$ while reducing to $\text{Fe}^{2+}$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_fe2_fe3_test_mix", "hc_charge_not_balanced", "hc_redox_e_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定铁三角转化）：$\text{Fe}^{3+}$ 遇较强还原剂（如 $\text{Cu}$、$\text{I}^-$、$\text{Fe}$）被还原为 $\text{Fe}^{2+}$；$\text{Fe}^{2+}$ 遇强氧化剂（$\text{Cl}_2$、$\text{H}_2\text{O}_2$）氧化为 $\text{Fe}^{3+}$。",
            r"第2步（防检验串扰）：检验原溶液是否含 $\text{Fe}^{3+}$ 必须先直接加 $\text{KSCN}$，不能先加氧化剂。",
            r"第3步（查电荷平衡）：书写离子方程式时核对两侧总电荷与得失电子守恒。",
        ),
    )


def _hc_u03_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 原子半径与等电子层离子半径“三看”规则（序大径小）
    pool = [
        (r"依据原子半径与等电子层离子半径“三看”规则（序大径小），下列粒子半径大小顺序正确的是：",
         r"Applying the radius rules for isoelectronic ions, which order of ionic radii is correct?",
         r"$r(\text{O}^{2-}) > r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$", r"$r(\text{O}^{2-}) > r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
         [r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-) > r(\text{O}^{2-})$", r"$r(\text{Na}^+) > r(\text{Mg}^{2+}) > r(\text{O}^{2-}) > r(\text{F}^-)$", r"$r(\text{F}^-) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Mg}^{2+})$"],
         [r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-) > r(\text{O}^{2-})$", r"$r(\text{Na}^+) > r(\text{Mg}^{2+}) > r(\text{O}^{2-}) > r(\text{F}^-)$", r"$r(\text{F}^-) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Mg}^{2+})$"],
         r"$\text{O}^{2-}、\text{F}^-、\text{Na}^+、\text{Mg}^{2+}$ 核外均为 10 电子（2 个电子层），电子层数相同时核电荷数越多对核外电子吸引越强，即“序大径小”。",
         r"All four ions have 10 electrons (2 shells); larger nuclear charge Z pulls electrons closer, decreasing radius."),
        (r"下列具有 10 电子或 18 电子结构的微粒中，按等电子层离子序大径小规则排序正确的是：",
         r"Using the isoelectronic 'larger Z, smaller radius' rule, which radius ranking is correct?",
         r"$r(\text{N}^{3-}) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$", r"$r(\text{N}^{3-}) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$",
         [r"$r(\text{Al}^{3+}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{N}^{3-})$", r"$r(\text{O}^{2-}) > r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$", r"$r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{Al}^{3+})$"],
         [r"$r(\text{Al}^{3+}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{N}^{3-})$", r"$r(\text{O}^{2-}) > r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$", r"$r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{Al}^{3+})$"],
         r"四者均为 10 电子微粒（2 个电子层），质子数 $\text{N}(7)<\text{O}(8)<\text{Na}(11)<\text{Al}(13)$，故半径依次减小。",
         r"All four have 10 electrons; nuclear charge increases from N(7) to Al(13), shrinking the ionic radius."),
        (r"针对同周期金属与非金属原子及 18 电子离子半径比较，符合三看规则的是：",
         r"Which ranking obeys the three-step atomic and ionic radius rules?",
         r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Ca}^{2+})$", r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Ca}^{2+})$",
         [r"$r(\text{Ca}^{2+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$", r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{Ca}^{2+}) > r(\text{K}^+)$", r"$r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{Ca}^{2+})$"],
         [r"$r(\text{Ca}^{2+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$", r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{Ca}^{2+}) > r(\text{K}^+)$", r"$r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{Ca}^{2+})$"],
         r"四者核外均为 18 电子（3 个电子层），按原子序数增大（$16 < 17 < 19 < 20$）半径依次减小。",
         r"All four are 18-electron (3-shell) ions; radius decreases as atomic number increases from 16 to 20."),
    ] if not unseen else [
        (r"比较 $\text{S}^{2-}、\text{Cl}^-、\text{K}^+、\text{Al}^{3+}$ 微粒半径，依据一看层数、二看核电荷（序大径小）、三看电子数规则，下列排序正确的是：",
         r"Using the three-step atomic/ionic radius rules for $\text{S}^{2-}, \text{Cl}^-, \text{K}^+, \text{Al}^{3+}$, which ranking is correct?",
         r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Al}^{3+})$", r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Al}^{3+})$",
         [r"$r(\text{Al}^{3+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$", r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Al}^{3+})$", r"$r(\text{K}^+) > r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{Al}^{3+})$"],
         [r"$r(\text{Al}^{3+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$", r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Al}^{3+})$", r"$r(\text{K}^+) > r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{Al}^{3+})$"],
         r"$\text{S}^{2-}、\text{Cl}^-、\text{K}^+$ 均为 3 个电子层（18 电子），序大径小故 $\text{S}^{2-}>\text{Cl}^->\text{K}^+$；$\text{Al}^{3+}$ 仅有 2 个电子层（10 电子），半径最小。",
         r"$\text{S}^{2-}, \text{Cl}^-, \text{K}^+$ have 3 shells (ordered by Z), while 2-shell $\text{Al}^{3+}$ is smallest."),
        (r"比较不同电子层及同元素微粒（$\text{Cl}^-、\text{O}^{2-}、\text{Na}^+、\text{Fe}^{2+}、\text{Fe}^{3+}$）半径时，依三看规则判断正确的是：",
         r"Comparing shells and charge in $\text{Cl}^-, \text{O}^{2-}, \text{Na}^+, \text{Fe}^{2+}, \text{Fe}^{3+}$, which radius relation is true?",
         r"$r(\text{Cl}^-) > r(\text{O}^{2-}) > r(\text{Na}^+)$ 且 $r(\text{Fe}^{2+}) > r(\text{Fe}^{3+})$", r"$r(\text{Cl}^-) > r(\text{O}^{2-}) > r(\text{Na}^+)$ and $r(\text{Fe}^{2+}) > r(\text{Fe}^{3+})$",
         [r"$r(\text{O}^{2-}) > r(\text{Cl}^-) > r(\text{Na}^+)$", r"$r(\text{Fe}^{3+}) > r(\text{Fe}^{2+}) > r(\text{Fe})$", r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{Cl}^-)$"],
         [r"$r(\text{O}^{2-}) > r(\text{Cl}^-) > r(\text{Na}^+)$", r"$r(\text{Fe}^{3+}) > r(\text{Fe}^{2+}) > r(\text{Fe})$", r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{Cl}^-)$"],
         r"$\text{Cl}^-$ 有 3 个电子层故大于 2 个电子层的 $\text{O}^{2-}$ 与 $\text{Na}^+$；同元素粒子电子数越多半径越大，故 $r(\text{Fe}^{2+}) > r(\text{Fe}^{3+})$。",
         r"3-shell $\text{Cl}^-$ exceeds 2-shell $\text{O}^{2-}$ and $\text{Na}^+$; for the same element, more electrons give larger radius."),
        (r"结合短周期主族元素原子半径与离子半径变化规律，下列微粒半径大小比较正确的是：",
         r"Combining atomic and ionic radius trends of main-group elements, which comparison is correct?",
         r"$r(\text{Na}) > r(\text{Mg}) > r(\text{Al})$ 且 $r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$", r"$r(\text{Na}) > r(\text{Mg}) > r(\text{Al})$ and $r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
         [r"$r(\text{Al}) > r(\text{Mg}) > r(\text{Na})$", r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-)$", r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{F}^-)$"],
         [r"$r(\text{Al}) > r(\text{Mg}) > r(\text{Na})$", r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-)$", r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{F}^-)$"],
         r"同周期主族元素从左到右核电荷数增大，原子半径逐渐减小（$\text{Na}>\text{Mg}>\text{Al}$）；10 电子离子同样满足序大径小。",
         r"Across a period, atomic radius decreases from Na to Al; 10-electron ions also shrink as Z increases."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_periodic_radius_trend", "hc_nuclide_mass_num_err", "hc_ie1_anomaly_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先看电子层数）：电子层数越多，微粒半径一般越大（如 18 电子离子大于 10 电子离子）。",
            r"第2步（同层看核电荷）：电子层数相同时，核电荷数（原子序数）越大，原子核引力越强，半径越小（序大径小）。",
            r"第3步（同核看电子数）：同一元素不同微粒，阴离子 $>$ 原子 $>$ 阳离子（如 $r(\text{Cl}^-) > r(\text{Cl})$）。",
        ),
    )


def _hc_u03_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 典型物质电子式规范书写
    pool = [
        (r"规范书写典型物质电子式时必须区分离子化合物与共价化合物及原子连接顺序。下列电子式表述正确的是：",
         r"Which description of Lewis electron-dot formulas is correct?",
         r"$\text{Na}_2\text{O}_2$ 电子式需标出 $\text{Na}^+$ 与带方括号的过氧根 $[\text{：}\ddot{\text{O}}\text{：}\ddot{\text{O}}\text{：}]^{2-}$", r"$\text{Na}_2\text{O}_2$ shows two $\text{Na}^+$ ions and bracketed peroxide $[\text{:}\ddot{\text{O}}\text{:}\ddot{\text{O}}\text{:}]^{2-}$",
         [r"$\text{Na}_2\text{O}_2$ 电子式中两个 $\text{Na}^+$ 合并写成 $2\text{Na}^+$ 并放在同一侧", r"$\text{HClO}$ 的电子式为 $\text{H}\text{：}\text{Cl}\text{：}\text{O}$", r"$\text{CO}_2$ 电子式为 $\text{O}\text{：}\text{C}\text{：}\text{O}$"],
         [r"Combine two $\text{Na}^+$ as $2\text{Na}^+$ on one side in $\text{Na}_2\text{O}_2$", r"$\text{HClO}$ has Cl as central atom", r"$\text{CO}_2$ has single bonds without lone pairs"],
         r"$\text{Na}_2\text{O}_2$ 是离子化合物，阳离子 $\text{Na}^+$ 分写于过氧根两侧；$\text{HClO}$ 真实结构为 $\text{H}-\text{O}-\text{Cl}$（氧为中心）；$\text{CO}_2$ 为 $\text{O}=\text{C}=\text{O}$ 且需补全氧原子孤对电子。",
         r"$\text{Na}_2\text{O}_2$ places $\text{Na}^+$ on both sides of the bracketed $\text{O}_2^{2-}$ anion."),
        (r"下列常见共价分子的电子式与原子连接顺序判断正确的是：",
         r"Which statement on Lewis electron-dot formulas and connectivity of covalent molecules is correct?",
         r"$\text{HClO}$ 的结构与电子式均体现氧原子居中连接 $\text{H}$ 和 $\text{Cl}$，共有 2 对共用电子对", r"$\text{HClO}$ places oxygen in the center bonded to H and Cl with 2 shared pairs",
         [r"$\text{HClO}$ 中氯原子居中且与 $\text{O}$ 形成双键", r"$\text{H}_2\text{O}$ 的电子式中氧原子周围没有孤电子对", r"$\text{HCl}$ 是离子化合物，电子式中的 $\text{Cl}^-$ 需加方括号"],
         [r"Cl is central in $\text{HClO}$ with a double bond to O", r"Oxygen in $\text{H}_2\text{O}$ has no lone pairs", r"$\text{HCl}$ is ionic with bracketed $\text{Cl}^-$"],
         r"$\text{HClO}$ 是共价化合物且结构式为 $\text{H}-\text{O}-\text{Cl}$；$\text{H}_2\text{O}$ 氧原子有 2 对孤对电子；$\text{HCl}$ 为共价分子不加方括号和电荷。",
         r"$\text{HClO}$ has H-O-Cl connectivity; covalent molecules like HCl never take ionic brackets or charges."),
        (r"关于 $\text{MgCl}_2$、$\text{NaOH}$、$\text{CO}_2$ 电子式规范书写规则的判断，正确的是：",
         r"Which statement about standard electron-dot formulas of $\text{MgCl}_2, \text{NaOH}, \text{CO}_2$ is accurate?",
         r"$\text{MgCl}_2$ 电子式中两个 $[\text{：}\ddot{\text{Cl}}\text{：}]^-$ 分别位于 $\text{Mg}^{2+}$ 两侧，不得合并写作 $2[\text{：}\ddot{\text{Cl}}\text{：}]^-$", r"In $\text{MgCl}_2$, two bracketed $\text{Cl}^-$ anions flank $\text{Mg}^{2+}$ on opposite sides rather than merging as $2\text{Cl}^-$",
         [r"$\text{MgCl}_2$ 电子式可简写为 $[\text{：}\ddot{\text{Cl}}\text{：}]_2^-\text{Mg}^{2+}$", r"$\text{CO}_2$ 电子式中碳原子与每个氧原子只共用 1 对电子", r"$\text{NaOH}$ 电子式中的 $\text{Na}^+$ 必须加方括号"],
         [r"$\text{MgCl}_2$ can be written as $[\text{Cl}]_2^-\text{Mg}^{2+}$", r"$\text{CO}_2$ shares only 1 pair per C-O bond", r"Simple $\text{Na}^+$ cation requires brackets in $\text{NaOH}$"],
         r"离子化合物电子式中相同离子必须分写而不能合并加脚标；简单阳离子不加方括号；$\text{CO}_2$ 含两对碳氧双键（各共用 2 对电子）。",
         r"Identical ions in ionic electron-dot formulas must flank the counter-ion without subscripts; simple cations omit brackets."),
    ] if not unseen else [
        (r"下列关于 $\text{NH}_4\text{Cl}、\text{NaOH}、\text{N}_2$ 电子式规范书写与化学键类型的判断，正确的是：",
         r"Which statement about the electron-dot formulas and bonding of $\text{NH}_4\text{Cl}, \text{NaOH}, \text{N}_2$ is correct?",
         r"$\text{NH}_4\text{Cl}$ 的电子式中，$[\text{NH}_4]^+$ 与 $\text{Cl}^-$ 均需加方括号并标明电荷，且内部含共价键、微粒间为离子键", r"Both $[\text{NH}_4]^+$ and $\text{Cl}^-$ in $\text{NH}_4\text{Cl}$ require brackets and charges; internal covalent + ionic bonds",
         [r"$\text{NH}_4\text{Cl}$ 是全由非金属组成的共价化合物，电子式中不带方括号和电荷", r"$\text{N}_2$ 电子式中两个 $\text{N}$ 原子间仅共用 2 对电子", r"$\text{NaOH}$ 电子式中 $[\text{OH}]^-$ 的氧原子不需要标出 8 电子稳定结构"],
         [r"$\text{NH}_4\text{Cl}$ is purely covalent without brackets", r"$\text{N}_2$ shares only 2 electron pairs", r"Oxygen in $\text{NaOH}$ omits octet lone pairs"],
         r"铵盐（如 $\text{NH}_4\text{Cl}$）是离子化合物，复杂阳离子 $[\text{NH}_4]^+$ 与简单阴离子 $\text{Cl}^-$ 均需用方括号及电荷；$\text{N}_2$ 为三键（共用 3 对电子）。",
         r"$\text{NH}_4\text{Cl}$ is ionic with polyatomic $[\text{NH}_4]^+$ and $\text{Cl}^-$ both bracketed."),
        (r"考察典型物质电子式中孤电子对与成键方式，下列判断正确的是：",
         r"Examining lone pairs and bonding in Lewis electron-dot formulas, which statement is true?",
         r"$\text{N}_2$ 分子电子式中两个氮原子间共有 3 对共用电子对，且每个氮原子还各保留 1 对孤电子对", r"In $\text{N}_2$, two N atoms share 3 electron pairs and each retains 1 lone pair",
         [r"$\text{NH}_3$ 电子式中氮原子最外层仅有 6 个电子而无孤电子对", r"$\text{CCl}_4$ 电子式中每个 $\text{Cl}$ 原子只需满足 2 电子稳定结构", r"$\text{Na}_2\text{S}$ 电子式中 $\text{S}^{2-}$ 不需要加方括号和电荷"],
         [r"Nitrogen in $\text{NH}_3$ has 6 valence electrons and no lone pair", r"Each Cl in $\text{CCl}_4$ needs only a duet", r"$\text{S}^{2-}$ in $\text{Na}_2\text{S}$ omits brackets and charge"],
         r"$\text{N}_2$ 含三键（3 对共用电子对）且各氮原子有 1 对孤对电子满足 $8e^-$；$\text{NH}_3$ 中 N 有 1 对孤对电子；$\text{CCl}_4$ 中各 Cl 均有 3 对孤对电子；简单阴离子必须加方括号。",
         r"$\text{N}_2$ forms a triple bond (3 shared pairs) with 1 lone pair per N to complete both octets."),
        (r"下列用电子式解释化学键及离子化合物/共价化合物结构的表述，正确的是：",
         r"Which explanation of chemical bonding via Lewis electron-dot formulas is correct?",
         r"$\text{Na}_2\text{O}$ 电子式中两个 $\text{Na}^+$ 不加方括号分列两侧，中间为 $[\text{：}\ddot{\text{O}}\text{：}]^{2-}$", r"In $\text{Na}_2\text{O}$, two unbracketed $\text{Na}^+$ ions flank the bracketed $[\text{:}\ddot{\text{O}}\text{:}]^{2-}$ oxide ion",
         [r"用电子式表示 $\text{HCl}$ 形成过程时，箭头右侧需标出 $\text{H}^+$ 和 $[\text{：}\ddot{\text{Cl}}\text{：}]^-$", r"$\text{CaCl}_2$ 是由 $\text{Ca}^{2+}$ 与 $\text{Cl}_2^{2-}$ 构成的离子化合物", r"$\text{H}_2\text{O}_2$ 是离子化合物，氧原子间形成离子键"],
         [r"HCl formation shows $\text{H}^+$ and $\text{Cl}^-$ ions on the right", r"$\text{CaCl}_2$ contains a $\text{Cl}_2^{2-}$ dimer ion", r"$\text{H}_2\text{O}_2$ is ionic with an O-O ionic bond"],
         r"$\text{Na}_2\text{O}$ 为离子化合物，$\text{Na}^+$ 分列 $\text{O}^{2-}$ 两侧；$\text{HCl}$ 与 $\text{H}_2\text{O}_2$ 均为共价化合物；$\text{CaCl}_2$ 中两个 $\text{Cl}^-$ 各自独立。",
         r"$\text{Na}_2\text{O}$ is ionic ($\text{Na}^+$ flanking $[\text{O}]^{2-}$); HCl and $\text{H}_2\text{O}_2$ are purely covalent."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_lewis_bond_type_err", "hc_ox_state_assign_err", "hc_electroneg_polarity_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定化合物类型）：离子化合物标出阴、阳离子电荷，简单阳离子直接写离子符号，阴离子及复杂阳离子加方括号。",
            r"第2步（定原子连接）：明确中心原子（如 $\text{H}-\text{O}-\text{Cl}$ 中 $\text{O}$ 居中）及单、双、三键共用电子对数。",
            r"第3步（补齐孤电子对）：确保各原子满足 $8e^-$（$\text{H}$ 为 $2e^-$）稳定结构且不可合并相同离子。",
        ),
    )


def _hc_u04_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 必修必做实验 #3：-2/0/+4/+6 价含硫物质氧化还原转化及 Cu/C + 浓 H2SO4
    pool = [
        (r"在含硫物质氧化还原转化实验中，将铜片与浓硫酸共热反应（$\text{Cu} + 2\text{H}_2\text{SO}_4(\text{浓}) \xlongequal{\Delta} \text{CuSO}_4 + \text{SO}_2\uparrow + 2\text{H}_2\text{O}$），下列说法正确的是：",
         r"When copper reacts with hot concentrated $\text{H}_2\text{SO}_4$, which statement is correct?",
         r"浓硫酸既表现强氧化性又表现酸性，且反应随硫酸变稀会自动停止，足量 $\text{Cu}$ 不能耗尽全部 $\text{H}_2\text{SO}_4$", r"Concentrated $\text{H}_2\text{SO}_4$ acts as both oxidant and acid; reaction stops once diluted",
         [r"反应只体现浓硫酸的强氧化性，全部 $\text{H}_2\text{SO}_4$ 均被还原为 $\text{SO}_2$", r"该反应生成的 $\text{SO}_2$ 使品红褪色体现其强氧化性", r"浓硫酸变稀后继续与 $\text{Cu}$ 反应生成 $\text{H}_2$"],
         [r"All $\text{H}_2\text{SO}_4$ is reduced to $\text{SO}_2$", r"$\text{SO}_2$ bleaches fuchsin via strong oxidation", r"Dilute acid keeps reacting with Cu to give $\text{H}_2$"],
         r"$2\text{ mol}$ 参加反应的 $\text{H}_2\text{SO}_4$ 中 $1\text{ mol}$ 显酸性（生成 $\text{CuSO}_4$）、$1\text{ mol}$ 显氧化性（生成 $\text{SO}_2$）；稀硫酸不与 $\text{Cu}$ 反应。",
         r"Half of reacted $\text{H}_2\text{SO}_4$ acts as acid ($\text{CuSO}_4$) and half as oxidant ($\text{SO}_2$); dilute $\text{H}_2\text{SO}_4$ does not oxidize Cu."),
        (r"在实验室用 $\text{H}_2\text{S}$ 气体与浓硫酸研究 $-2$ 价和 $+6$ 价含硫物质转化时，遵循“邻位价态不交叉”规律，其主要产物是：",
         r"When $\text{H}_2\text{S}$ reacts with concentrated $\text{H}_2\text{SO}_4$ following the non-crossing oxidation-state rule, the main sulfur products are:",
         r"单质 $\text{S}$ 与 $\text{SO}_2$", r"Elemental $\text{S}$ and $\text{SO}_2$",
         [r"只有 $\text{SO}_2$，无单质硫生成", r"$\text{H}_2\text{S}$ 与浓硫酸不发生氧化还原反应", r"$\text{S}^{2-}$ 升高到 $+6$ 价而 $+6$ 价硫降为 $-2$ 价"],
         [r"Only $\text{SO}_2$ without elemental S", r"No redox reaction occurs", r"S(-2) rises to +6 while S(+6) drops to -2"],
         r"$\text{H}_2\text{S}$ 中 $\text{S}(-2)$ 升为 $0$ 价单质 $\text{S}$，浓 $\text{H}_2\text{SO}_4$ 中 $\text{S}(+6)$ 降为 $+4$ 价 $\text{SO}_2$，不会交叉反应，故不能用浓硫酸干燥 $\text{H}_2\text{S}$。",
         r"S(-2) oxidizes to S(0) and S(+6) reduces to $\text{SO}_2$(+4) without crossing."),
        (r"将 $\text{Cu}$ 与浓硫酸共热产生的 $\text{SO}_2$ 分别通入下列试剂中，关于含硫物质还原性与漂白性的现象判断正确的是：",
         r"Pass $\text{SO}_2$ from hot $\text{Cu}/\text{conc. }\text{H}_2\text{SO}_4$ into test reagents; which observation matches its reducing and bleaching properties?",
         r"通入品红溶液褪色且加热恢复原色，通入酸性 $\text{KMnO}_4$ 溶液褪色", r"Bleaches fuchsin reversibly on heating; decolorizes acidic $\text{KMnO}_4$ via S(+4) reduction",
         [r"通入品红溶液和石蕊试液均使溶液完全褪色", r"通入 $\text{BaCl}_2$ 溶液中立即生成大量白色 $\text{BaSO}_3$ 沉淀", r"$\text{SO}_2$ 使氯水褪色体现了其强漂白性"],
         [r"Bleaches both fuchsin and litmus completely", r"Immediately precipitates $\text{BaSO}_3$ in $\text{BaCl}_2$", r"Decolorizing chlorine water shows bleaching rather than reduction"],
         r"$\text{SO}_2$ 漂白品红为暂时性可逆漂白，使酸性 $\text{KMnO}_4$ 与氯水褪色均是 $+4$ 价硫被氧化为 $\text{SO}_4^{2-}$ 的还原性体现；$\text{H}_2\text{SO}_3$ 弱于 $\text{HCl}$，不与 $\text{BaCl}_2$ 反应。",
         r"$\text{SO}_2$ bleaches fuchsin reversibly and reduces acidic $\text{KMnO}_4$ or $\text{Cl}_2$ to $\text{SO}_4^{2-}$."),
    ] if not unseen else [
        (r"写出炽热的木炭与浓硫酸共热实现 $-2/0/+4/+6$ 价含硫物质转化的化学方程式，正确的是：",
         r"Write the balanced equation for hot carbon reacting with concentrated $\text{H}_2\text{SO}_4$:",
         r"$\text{C} + 2\text{H}_2\text{SO}_4(\text{浓}) \xlongequal{\Delta} \text{CO}_2\uparrow + 2\text{SO}_2\uparrow + 2\text{H}_2\text{O}$", r"$\text{C} + 2\text{H}_2\text{SO}_4(\text{conc.}) \xrightarrow{\Delta} \text{CO}_2\uparrow + 2\text{SO}_2\uparrow + 2\text{H}_2\text{O}$",
         [r"$\text{C} + 2\text{H}_2\text{SO}_4(\text{浓}) \xlongequal{\Delta} \text{CO}\uparrow + 2\text{SO}_2\uparrow + 2\text{H}_2\text{O}$", r"$\text{C} + \text{H}_2\text{SO}_4(\text{浓}) \xlongequal{\Delta} \text{CO}_2\uparrow + \text{SO}_2\uparrow + \text{H}_2\text{O}$", r"$\text{C} + \text{H}_2\text{SO}_4(\text{浓}) = \text{CO}_2\uparrow + \text{H}_2\text{S}\uparrow$"],
         [r"Forms CO instead of $\text{CO}_2$", r"Unbalanced 1:1 stoichiometry", r"Forms $\text{H}_2\text{S}$ instead of $\text{SO}_2$"],
         r"$\text{C}$ 由 $0 \to +4$ 失 $4e^-$，每个 $\text{S}(+6) \to +4$ 得 $2e^-$，故 $\text{C}:\text{H}_2\text{SO}_4 = 1:2$，产物为 $\text{CO}_2$ 与 $\text{SO}_2$；该反应中浓硫酸只显强氧化性。",
         r"C(0 -> +4, -4e-) requires 2 S(+6 -> +4, +2e- each), giving 1:2 stoichiometry."),
        (r"在检验木炭与浓硫酸共热产物（$\text{H}_2\text{O}、\text{SO}_2、\text{CO}_2$）的含硫物质实验流程中，正确的试剂先后检验顺序是：",
         r"In verifying all products ($\text{H}_2\text{O}, \text{SO}_2, \text{CO}_2$) from hot C + conc. $\text{H}_2\text{SO}_4$, what is the correct reagent sequence?",
         r"无水 $\text{CuSO}_4$ 验水 $\to$ 品红验 $\text{SO}_2$ $\to$ 酸性 $\text{KMnO}_4$ 除 $\text{SO}_2$ $\to$ 品红验除尽 $\to$ 澄清石灰水验 $\text{CO}_2$", r"Anhydrous $\text{CuSO}_4$ ($\text{H}_2\text{O}$) -> fuchsin ($\text{SO}_2$) -> $\text{KMnO}_4$ -> fuchsin -> limewater ($\text{CO}_2$)",
         [r"先通入澄清石灰水验 $\text{CO}_2$，再用无水 $\text{CuSO}_4$ 验水", r"先用浓硫酸干燥水蒸气，再检验 $\text{H}_2\text{O}$", r"品红溶液验 $\text{SO}_2$ 后直接通入澄清石灰水，无需除尽 $\text{SO}_2$"],
         [r"Limewater before anhydrous $\text{CuSO}_4$", r"Dry with conc. $\text{H}_2\text{SO}_4$ before testing water", r"Pass directly into limewater without removing $\text{SO}_2$"],
         r"气体经过水溶液会带出水蒸气，故必须先用无水 $\text{CuSO}_4$ 验水；$\text{SO}_2$ 也会使澄清石灰水变浑浊，必须先检出并除尽且复验后再用石灰水验 $\text{CO}_2$。",
         r"Test $\text{H}_2\text{O}$ first before aqueous traps, and verify complete $\text{SO}_2$ removal before testing $\text{CO}_2$ with limewater."),
        (r"通过反应 $\text{Na}_2\text{SO}_3 + \text{H}_2\text{SO}_4(\text{浓}) = \text{Na}_2\text{SO}_4 + \text{SO}_2\uparrow + \text{H}_2\text{O}$ 制备 $\text{SO}_2$ 时，关于含硫物质价态转化的判断正确的是：",
         r"In preparing $\text{SO}_2$ via $\text{Na}_2\text{SO}_3 + \text{H}_2\text{SO}_4(\text{conc.}) = \text{Na}_2\text{SO}_4 + \text{SO}_2\uparrow + \text{H}_2\text{O}$, which statement on sulfur states is true?",
         r"$+4$ 与 $+6$ 为邻位价态，该反应未发生氧化还原，属强酸制弱酸", r"+4 and +6 are adjacent oxidation states; no redox occurs, only strong-acid displacement",
         [r"$\text{Na}_2\text{SO}_3$ 作还原剂将 $\text{H}_2\text{SO}_4$ 还原为 $\text{SO}_2$", r"浓硫酸表现强氧化性生成 $\text{H}_2\text{S}$", r"反应中 $\text{S}$ 元素化合价由 $+4$ 升至 $+6$"],
         [r"$\text{Na}_2\text{SO}_3$ reduces $\text{H}_2\text{SO}_4$ to $\text{SO}_2$", r"Conc. $\text{H}_2\text{SO}_4$ oxidizes to $\text{H}_2\text{S}$", r"S in $\text{SO}_3^{2-}$ is oxidized from +4 to +6"],
         r"$\text{S}$ 的 $+4$ 与 $+6$ 价相邻不发生歧化或归中氧化还原，因此可用浓硫酸与亚硫酸钠反应制取较干燥的 $\text{SO}_2$。",
         r"Adjacent S(+4) and S(+6) do not undergo redox, so this is a pure acid-base displacement."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_n_s_cl_redox_prod", "hc_redox_e_not_balanced", "hc_limiting_reagent_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定氧化还原产物）：$\text{Cu}/\text{C}$ 与浓 $\text{H}_2\text{SO}_4$ 加热时，硫的还原产物为 $\text{SO}_2$。",
            r"第2步（区分浓度变化）：$\text{Cu}$ 反应消耗 $\text{H}^+$ 使硫酸变稀，反应停止，实际产气量少于按总酸计算的理论值。",
            r"第3步（电子原子配平）：依据电子得失守恒配平变价物种，再用氢氧原子配平 $\text{H}_2\text{O}$。",
        ),
    )


def _hc_u04_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Cu/Fe 与浓稀硝酸反应方程式及原子守恒/电子守恒求耗酸量与产气量
    if not unseen:
        n_cu = rng.choice([0.3, 0.6, 0.9])
        n_no = round(n_cu * 2 / 3, 2)
        n_hno3 = round(n_cu * 8 / 3, 2)
        s_zh = rf"将 ${n_cu}\text{{ mol Cu}}$ 完全溶于足量稀硝酸中（$3\text{{Cu}} + 8\text{{HNO}}_3(\text{{稀}}) = 3\text{{Cu(NO}}_3)_2 + 2\text{{NO}}\uparrow + 4\text{{H}}_2\text{{O}}$），依据电子守恒与氮原子守恒，消耗 $\text{{HNO}}_3$ 的总物质的量与产生 $\text{{NO}}$ 的物质的量分别为："
        s_en = rf"Dissolve ${n_cu}\text{{ mol Cu}}$ in excess dilute $\text{{HNO}}_3$. Using electron and N atom conservation, find $\text{{HNO}}_3$ consumed and $\text{{NO}}$ formed:"
        c_zh, c_en = rf"${n_hno3}\text{{ mol HNO}}_3$，${n_no}\text{{ mol NO}}$", rf"${n_hno3}\text{{ mol HNO}}_3$, ${n_no}\text{{ mol NO}}$"
        d_zh = [rf"${round(n_cu*2, 2)}\text{{ mol HNO}}_3$，${round(n_cu*2, 2)}\text{{ mol NO}}$", rf"${n_no}\text{{ mol HNO}}_3$，${n_no}\text{{ mol NO}}$", rf"${round(n_cu*4, 2)}\text{{ mol HNO}}_3$，${round(n_cu*2, 2)}\text{{ mol NO}}$"]
        d_en = [rf"${round(n_cu*2, 2)}\text{{ mol HNO}}_3$, ${round(n_cu*2, 2)}\text{{ mol NO}}$", rf"${n_no}\text{{ mol HNO}}_3$, ${n_no}\text{{ mol NO}}$", rf"${round(n_cu*4, 2)}\text{{ mol HNO}}_3$, ${round(n_cu*2, 2)}\text{{ mol NO}}$"]
        ex_zh = rf"电子守恒：$2n(\text{{Cu}}) = 3n(\text{{NO}}) \Rightarrow n(\text{{NO}})={n_no}\text{{ mol}}$；氮原子守恒：$n(\text{{HNO}}_3)=2n(\text{{Cu(NO}}_3)_2)+n(\text{{NO}})=2\times{n_cu}+{n_no}={n_hno3}\text{{ mol}}$。"
        ex_en = rf"$2n(\text{{Cu}})=3n(\text{{NO}})$ gives ${n_no}\text{{ mol NO}}$; N conservation gives ${n_hno3}\text{{ mol HNO}}_3$."
    else:
        n_fe_init, n_hno3, n_no = rng.choice([(4, 8, 2), (7, 16, 4), (10, 24, 6)])
        wrong_no = round(n_hno3 / 3, 2)
        s_zh = rf"将 ${n_fe_init}\text{{ mol Fe}}$ 粉加入含 ${n_hno3}\text{{ mol HNO}}_3$ 的稀硝酸中充分反应（$3\text{{Fe(过量)}} + 8\text{{HNO}}_3(\text{{稀}}) = 3\text{{Fe(NO}}_3)_2 + 2\text{{NO}}\uparrow + 4\text{{H}}_2\text{{O}}$），当 $\text{{Fe}}$ 粉有剩余时，溶液中主要含铁阳离子与生成 $\text{{NO}}$ 的物质的量为："
        s_en = rf"React ${n_fe_init}\text{{ mol Fe}}$ with ${n_hno3}\text{{ mol}}$ dilute $\text{{HNO}}_3$. When Fe remains in excess, identify the main iron cation and moles of NO:"
        c_zh, c_en = rf"$\text{{Fe}}^{{2+}}$，生成 ${n_no}\text{{ mol NO}}$", rf"$\text{{Fe}}^{{2+}}$, producing ${n_no}\text{{ mol NO}}$"
        d_zh = [rf"$\text{{Fe}}^{{3+}}$，生成 ${n_no}\text{{ mol NO}}$", rf"$\text{{Fe}}^{{2+}}$，生成 ${wrong_no:g}\text{{ mol NO}}$", rf"$\text{{Fe}}^{{3+}}$，生成 ${n_no}\text{{ mol NO}}_2$"]
        d_en = [rf"$\text{{Fe}}^{{3+}}$, ${n_no}\text{{ mol NO}}$", rf"$\text{{Fe}}^{{2+}}$, ${wrong_no:g}\text{{ mol NO}}$", rf"$\text{{Fe}}^{{3+}}$, ${n_no}\text{{ mol NO}}_2$"]
        ex_zh = rf"稀硝酸还原产物为 $\text{{NO}}$；因 $\text{{Fe}}$ 粉过量，$\text{{Fe}} + 2\text{{Fe}}^{{3+}} = 3\text{{Fe}}^{{2+}}$ 将 $\text{{Fe}}^{{3+}}$ 全部还原为 $\text{{Fe}}^{{2+}}$，按 ${n_hno3}\text{{ mol HNO}}_3$ 完全消耗恰好生成 ${n_no}\text{{ mol NO}}$。"
        ex_en = rf"Excess Fe reduces $\text{{Fe}}^{{3+}}$ to $\text{{Fe}}^{{2+}}$; ${n_hno3}\text{{ mol}}$ dilute $\text{{HNO}}_3$ produces ${n_no}\text{{ mol NO}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_n_s_cl_redox_prod", "hc_redox_e_not_balanced", "hc_limiting_reagent_miss"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（辨浓稀产物）：浓硝酸被还原为 $\text{NO}_2$，稀硝酸被还原为 $\text{NO}$；铁过量最终产物为 $\text{Fe}^{2+}$。",
            r"第2步（用电子守恒）：由金属失电子总数 $=$ 硝酸得电子总数直接求出氮氧化物产气量。",
            r"第3步（用氮守恒算酸）：消耗总 $\text{HNO}_3$ 等于显酸性的盐中 $\text{NO}_3^-$ 与作氧化剂的气体中 N 之和。",
        ),
    )


def _hc_u05_t03_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 必修必做实验 #6：控制单一变量探究温度、浓度、催化剂对速率影响
    pool = [
        (r"某同学欲采用控制单一变量法探究温度和浓度对 $\text{Na}_2\text{S}_2\text{O}_3$ 与 $\text{H}_2\text{SO}_4$ 反应速率的影响（生成 S 浑浊），下列实验设计合理的是：",
         r"To apply single-variable control in studying temperature and concentration effects on reaction rate, which design is valid?",
         r"探究浓度影响时保持反应温度与溶液总体积相同，通过改变 $\text{Na}_2\text{S}_2\text{O}_3$ 体积并加水补齐总体积", r"Fix temperature and total volume while varying $\text{Na}_2\text{S}_2\text{O}_3$ volume topped up with water",
         [r"同时升高温度并增大 $\text{H}_2\text{SO}_4$ 浓度，对比浑浊出现时间", r"改变 $\text{Na}_2\text{S}_2\text{O}_3$ 溶液用量时不加水补齐总体积", r"对比 $\text{H}_2\text{O}_2$ 分解速率时，一组用 $\text{MnO}_2$ 催化、另一组加热并加 $\text{FeCl}_3$"],
         [r"Change both temperature and acid concentration simultaneously", r"Do not top up total volume with water when changing concentration", r"Change both catalyst and heating temperature together"],
         r"控制单一变量要求除待研究因素（温度、浓度或催化剂）外，其余条件（溶液总体积、温度等）必须完全一致，因此改变某一溶液体积时需用蒸馏水补齐总体积。",
         r"Only one variable may change; topping up total volume keeps other concentrations strictly constant."),
        (r"采用控制单一变量法探究盐酸浓度或固体接触面积对 $\text{CaCO}_3$ 与稀盐酸反应速率的影响时，做法正确的是：",
         r"Using single-variable control to study HCl concentration or $\text{CaCO}_3$ surface area on reaction rate, which design is valid?",
         r"探究接触面积影响时，取等质量块状与粉末状 $\text{CaCO}_3$，在同温下分别与等体积、同浓度稀盐酸反应", r"Keep temperature and acid volume/concentration identical while comparing equal masses of marble lumps vs powder",
         [r"一组用块状大理石加 $1\text{ mol/L}$ 盐酸，另一组用粉末状加 $2\text{ mol/L}$ 盐酸", r"探究温度影响时，一组冷水浴配稀盐酸，另一组热水浴并改用浓盐酸", r"用稀硫酸替代稀盐酸与块状石灰石对比浓度影响"],
         [r"Vary both marble particle size and HCl concentration", r"Vary both temperature and acid concentration", r"Replace HCl with $\text{H}_2\text{SO}_4$ when comparing concentration"],
         r"探究接触面积时必须保证温度及盐酸浓度、体积完全相同；用稀硫酸会生成微溶 $\text{CaSO}_4$ 覆盖表面引入额外干扰。",
         r"Only solid surface area should vary while temperature and acid concentration remain identical."),
        (r"用锌粒与稀硫酸反应探究温度、浓度或催化剂对反应速率影响的对照实验设计中，符合单一变量原则的是：",
         r"In studying rate factors for Zn + dilute $\text{H}_2\text{SO}_4$, which comparison obeys single-variable control?",
         r"同温、同规格锌粒、等体积同浓度稀硫酸中，一组滴加几滴 $\text{CuSO}_4$ 溶液构成原电池，另一组滴加等体积蒸馏水", r"Keep T, Zn size, and $\text{H}_2\text{SO}_4$ identical; add drops of $\text{CuSO}_4$ to one and equal water to the control",
         [r"将等质量锌片与锌粉分别投入不同温度、不同浓度的硫酸中", r"滴加 $\text{CuSO}_4$ 一组用 $1\text{ mol/L}$ 硫酸，对照组用 $4\text{ mol/L}$ 硫酸", r"滴加 $\text{CuSO}_4$ 一组不补齐对照组液体体积且改变加热温度"],
         [r"Vary particle size, temperature, and concentration together", r"Use different $\text{H}_2\text{SO}_4$ concentrations across groups", r"Omit volume control and heat only one tube"],
         r"对照组加入等体积蒸馏水确保溶液总体积与 $c(\text{H}^+)$ 不被稀释差影响，除原电池促进因素外其余变量完全一致。",
         r"Adding equal water keeps acid concentration and total volume strictly identical between test and control."),
    ] if not unseen else [
        (r"探究催化剂与浓度对 $\text{H}_2\text{O}_2$ 分解速率的影响，采用控制单一变量原则设计如下对比实验，能得出正确结论的是：",
         r"Which comparison uses single-variable control to isolate catalyst or concentration effect on $\text{H}_2\text{O}_2$ decomposition?",
         r"同温下，取两份等体积、同浓度的 $\text{H}_2\text{O}_2$ 溶液，仅向其中一份加入 $2\text{ mL } 0.1\text{ mol/L FeCl}_3$，另一份加 $2\text{ mL}$ 蒸馏水", r"At fixed T, equal $\text{H}_2\text{O}_2$ samples get either $2\text{ mL } \text{FeCl}_3$ or $2\text{ mL}$ water",
         [r"同温下，将 $5\text{ mL } 5\%\text{ H}_2\text{O}_2$ 加 $\text{MnO}_2$ 与 $5\text{ mL } 10\%\text{ H}_2\text{O}_2$ 不加催化剂对比", r"将 $5\text{ mL } 5\%\text{ H}_2\text{O}_2$ 在 $20^\circ\text{C}$ 与 $5\text{ mL } 10\%\text{ H}_2\text{O}_2$ 在 $40^\circ\text{C}$ 对比", r"向一份加 $1\text{ mL FeCl}_3$ 另一份什么都不加，总体积不相等"],
         [r"Vary both concentration and catalyst", r"Vary both concentration and temperature", r"Different total volumes without water control"],
         r"两组加入等体积试剂与蒸馏水保证了反应初始总体积与 $\text{H}_2\text{O}_2$ 浓度相同、温度相同，仅催化剂（有/无 $\text{FeCl}_3$）为唯一变量。",
         r"Adding equal water volume preserves exact initial concentration and total volume, isolating catalyst presence."),
        (r"利用酸性 $\text{KMnO}_4$ 与 $\text{H}_2\text{C}_2\text{O}_4$（草酸）褪色反应探究温度与浓度对速率影响，遵循单一变量控制的是：",
         r"Using decolorization of acidic $\text{KMnO}_4$ by oxalic acid, which experiment enforces single-variable control?",
         r"探究浓度影响时保持温度与 $\text{KMnO}_4$ 用量、总体积相同，改变草酸溶液体积并用蒸馏水补齐总体积", r"Fix temperature, $\text{KMnO}_4$, and total volume while varying oxalic acid volume topped up with water",
         [r"只改变 $\text{KMnO}_4$ 浓度，草酸浓度与反应温度也同时改变", r"直接改变溶液体积而不加水补齐总体积", r"将草酸溶液改为 $\text{KMnO}_4$ 过量使其无法完全褪色后再记录褪色时间"],
         [r"Change $\text{KMnO}_4$ concentration, oxalic acid, and temperature simultaneously", r"Skip water dilution when changing volume", r"Keep $\text{KMnO}_4$ in excess while timing complete decolorization"],
         r"控制单一变量时需保持其他所有初始浓度（靠加水补齐总体积）及温度一致，且只有 $\text{H}_2\text{C}_2\text{O}_4$ 过量才能使 $\text{KMnO}_4$ 完全褪色。",
         r"Topping up volume with water preserves $\text{KMnO}_4$ initial concentration, isolating oxalic acid concentration."),
        (r"在 $20^\circ\text{C}$ 与 $40^\circ\text{C}$ 水浴中对比 $\text{Na}_2\text{S}_2\text{O}_3$ 与 $\text{H}_2\text{SO}_4$ 反应速率时，控制单一变量的关键操作是：",
         r"When comparing $\text{Na}_2\text{S}_2\text{O}_3 + \text{H}_2\text{SO}_4$ rates at $20^\circ\text{C}$ vs $40^\circ\text{C}$, what maintains single-variable control?",
         r"两支试管内两溶液体积与初始浓度均完全相同，且先分别水浴恒温后再混合计时", r"Use identical volumes and concentrations in both tubes, pre-equilibrate at each temperature, then mix",
         [r"直接室温混合后再把其中一管放入 $40^\circ\text{C}$ 热水浴，同时减小硫酸体积", r"室温混合时两管硫酸浓度不同，仅温度不同", r"将其中一管多加 $2\text{ mL}$ 水而未同步调整另一管"],
         [r"Mix at room temperature and vary acid volume", r"Use different acid concentrations at the two temperatures", r"Add extra water to only one tube"],
         r"先各自恒温再混合能确保反应全程在目标温度下进行，且两管各组分的体积、浓度完全一致。",
         r"Pre-equilibrating identical reagent volumes isolates temperature as the sole experimental variable."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_rate_stoich_var_err", "hc_endo_exo_cond_mix", "hc_catalyst_shift_yield_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（锁定自变量）：明确该组对照实验唯一允许改变的条件（浓度、温度或催化剂）。",
            r"第2步（保持总体积一致）：改变溶液浓度时，必须用蒸馏水补齐混合后溶液总体积，防止其他反应物浓度被动改变。",
            r"第3步（排除双变量干扰）：检查各对比组之间是否存在两个或以上条件同时变化。",
        ),
    )


def _hc_u05_t07_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 必修必做实验 #9：乙醇与 Na 反应、铜丝催化氧化为乙醛及乙酸酸性强于碳酸
    pool = [
        (r"关于乙醇催化氧化实验（灼热铜丝变黑后伸入乙醇中），所发生主要有机反应的化学方程式配平正确的是：",
         r"Write the balanced chemical equation for the Cu-catalyzed oxidation of ethanol to acetaldehyde:",
         r"$2\text{CH}_3\text{CH}_2\text{OH} + \text{O}_2 \xrightarrow[\Delta]{\text{Cu}} 2\text{CH}_3\text{CHO} + 2\text{H}_2\text{O}$", r"$2\text{CH}_3\text{CH}_2\text{OH} + \text{O}_2 \xrightarrow[\Delta]{\text{Cu}} 2\text{CH}_3\text{CHO} + 2\text{H}_2\text{O}$",
         [r"$\text{CH}_3\text{CH}_2\text{OH} + \text{O}_2 \xrightarrow[\Delta]{\text{Cu}} \text{CH}_3\text{CHO} + \text{H}_2\text{O}$", r"$2\text{CH}_3\text{CH}_2\text{OH} + \text{O}_2 \xrightarrow[\Delta]{\text{Cu}} 2\text{CH}_3\text{COOH} + 2\text{H}_2\text{O}$", r"$\text{CH}_3\text{CH}_2\text{OH} + \text{CuO} \xrightarrow{\Delta} \text{CH}_3\text{CHO} + \text{Cu} + 2\text{H}_2\text{O}$"],
         [r"1:1 $\text{O}_2$ stoichiometry", r"Directly forms acetic acid instead of acetaldehyde", r"Unbalanced H atoms with CuO"],
         r"乙醇在 $\text{Cu}$ 催化下氧化脱去羟基氢和 $\alpha\text{-C}$ 上一个氢生成乙醛和水，配平得 $2\text{CH}_3\text{CH}_2\text{OH} + \text{O}_2 \xrightarrow[\Delta]{\text{Cu}} 2\text{CH}_3\text{CHO} + 2\text{H}_2\text{O}$。",
         r"Two ethanol molecules require 1 $\text{O}_2$ to produce 2 acetaldehyde and 2 water molecules."),
        (r"在乙醇与金属钠反应的实验中，有关反应化学方程式及断裂化学键位置判断正确的是：",
         r"In the reaction of ethanol with metallic Na, identify the balanced equation and bond broken:",
         r"$2\text{CH}_3\text{CH}_2\text{OH} + 2\text{Na} \to 2\text{CH}_3\text{CH}_2\text{ONa} + \text{H}_2\uparrow$，仅断裂羟基中的 $\text{O}-\text{H}$ 键", r"$2\text{CH}_3\text{CH}_2\text{OH} + 2\text{Na} \to 2\text{CH}_3\text{CH}_2\text{ONa} + \text{H}_2\uparrow$, breaking only the $\text{O}-\text{H}$ bond",
         [r"$\text{CH}_3\text{CH}_2\text{OH} + 2\text{Na} \to \text{CH}_3\text{CH}_2\text{ONa} + \text{H}_2\uparrow$", r"乙醇分子中 6 个氢原子均可被 $\text{Na}$ 置换，共断裂 $\text{C}-\text{H}$ 与 $\text{O}-\text{H}$ 键", r"乙醇与 $\text{Na}$ 反应剧烈程度大于水与 $\text{Na}$ 反应"],
         [r"1:2 stoichiometry producing 1 $\text{H}_2$", r"All 6 H atoms react with Na", r"Ethanol reacts more vigorously than water with Na"],
         r"$1\text{ mol}$ 乙醇中只有 $1\text{ mol}$ 羟基 $\text{O}-\text{H}$ 键上的氢能被钠置换生成 $0.5\text{ mol H}_2$，且反应比水缓和。",
         r"Only the hydroxyl O-H bond reacts with Na, releasing 0.5 mol $\text{H}_2$ per mol ethanol."),
        (r"将光亮铜丝在酒精灯外焰灼烧至变黑，再迅速插入盛有无水乙醇的试管中，重复多次后观察到的现象及原理是：",
         r"When a flame-blackened copper wire is dipped repeatedly into anhydrous ethanol, which observation and mechanism occur?",
         r"黑色 $\text{CuO}$ 被还原为亮红色 $\text{Cu}$ 并闻到刺激性气味，铜丝在反应前后总质量不变", r"Black $\text{CuO}$ turns bright red $\text{Cu}$ with pungent acetaldehyde odor; total Cu mass stays unchanged",
         [r"铜丝表面持续变黑并生成大量红棕色 $\text{Cu}_2\text{O}$ 沉淀且质量增加", r"反应生成乙酸乙酯而散发浓郁果香味", r"铜丝直接与乙醇发生置换反应生成 $\text{H}_2$"],
         [r"Cu wire gains mass as permanent black oxide", r"Produces fruity ethyl acetate aroma", r"Cu displaces $\text{H}_2$ directly from ethanol"],
         r"两步分步反应为 $2\text{Cu}+\text{O}_2\xrightarrow{\Delta}2\text{CuO}$ 与 $\text{CH}_3\text{CH}_2\text{OH}+\text{CuO}\xrightarrow{\Delta}\text{CH}_3\text{CHO}+\text{Cu}+\text{H}_2\text{O}$，铜起催化作用故质量不变。",
         r"Cu oxidizes to CuO and is reduced back to Cu by ethanol, acting as a true catalyst with conserved mass."),
    ] if not unseen else [
        (r"下列关于乙醇与 $\text{Na}$ 反应、铜催化氧化及乙酸酸性强于碳酸的实验现象与方程式判断，正确的是：",
         r"Which statement on ethanol+Na reaction, Cu oxidation, and acetic acid vs carbonic acid strength is true?",
         r"乙酸与 $\text{Na}_2\text{CO}_3$ 反应放出 $\text{CO}_2$ 气体（$2\text{CH}_3\text{COOH} + \text{CO}_3^{2-} = 2\text{CH}_3\text{COO}^- + \text{CO}_2\uparrow + \text{H}_2\text{O}$），证明乙酸酸性强于碳酸", r"Acetic acid reacts with $\text{Na}_2\text{CO}_3$ to release $\text{CO}_2$, proving $\text{CH}_3\text{COOH}$ is stronger than $\text{H}_2\text{CO}_3$",
         [r"钠投入无水乙醇中浮在液面上迅速熔成小球四处游动", r"$1\text{ mol}$ 乙醇与足量 $\text{Na}$ 反应生成 $3\text{ mol H}_2$", r"乙酸乙酯制备实验中，酯化反应时乙酸断 $\text{O}-\text{H}$ 键、乙醇断 $\text{C}-\text{O}$ 键"],
         [r"Na floats and melts into a fast-moving sphere on anhydrous ethanol", r"1 mol ethanol gives 3 mol $\text{H}_2$", r"Acetic acid breaks O-H while ethanol breaks C-O in esterification"],
         r"强酸制弱酸可证乙酸酸性强于碳酸；钠密度大于乙醇故沉于底部缓慢反应，且 $1\text{ mol}$ 乙醇仅羟基 H 反应生成 $0.5\text{ mol H}_2$。",
         r"Releasing $\text{CO}_2$ from carbonate proves acetic acid is stronger than carbonic acid."),
        (r"比较等物质的量的乙醇、乙酸、水分别与足量金属钠反应，下列现象及产气量判断正确的是：",
         r"Comparing equal moles of ethanol, acetic acid, and water reacting with excess Na, which statement is true?",
         r"钠沉于无水乙醇底部缓慢放出气泡；三者各 $1\text{ mol}$ 与足量钠反应生成 $\text{H}_2$ 的物质的量均为 $0.5\text{ mol}$", r"Na sinks in ethanol with gentle bubbling; 1 mol of each yields $0.5\text{ mol H}_2$",
         [r"反应剧烈程度排序：乙醇 $>$ 水 $>$ 乙酸", r"$1\text{ mol}$ 乙酸产生 $2\text{ mol H}_2$，$1\text{ mol}$ 乙醇产生 $3\text{ mol H}_2$", r"钠投入无水乙醇和水中均浮在液面四处游动"],
         [r"Reactivity order: ethanol > water > acetic acid", r"1 mol acetic acid gives 2 mol $\text{H}_2$", r"Na floats on both ethanol and water"],
         r"羟基氢活泼性：$\text{CH}_3\text{COOH} > \text{H}_2\text{O} > \text{CH}_3\text{CH}_2\text{OH}$，故反应剧烈程度同此序；三者每摩尔均仅含 $1\text{ mol}$ 活泼氢，故均产 $0.5\text{ mol H}_2$。",
         r"Acidity and reaction vigor decrease as acetic acid > water > ethanol, each yielding 0.5 mol $\text{H}_2$/mol."),
        (r"用实验装置同时验证乙酸、碳酸和苯酚（或硅酸）酸性强弱顺序时，利用“强酸制弱酸”原理设计正确的是：",
         r"To verify acidity order acetic acid > carbonic acid using 'stronger acid displaces weaker acid', which setup is valid?",
         r"将 $\text{CH}_3\text{COOH}$ 滴入 $\text{NaHCO}_3$ 溶液中迅速产生无色 $\text{CO}_2$ 气体（$\text{CH}_3\text{COOH}+\text{HCO}_3^-=\text{CH}_3\text{COO}^-+\text{CO}_2\uparrow+\text{H}_2\text{O}$）", r"Add $\text{CH}_3\text{COOH}$ to $\text{NaHCO}_3$ solution to release $\text{CO}_2$ ($\text{CH}_3\text{COOH}+\text{HCO}_3^-=\text{CH}_3\text{COO}^-+\text{CO}_2\uparrow+\text{H}_2\text{O}$)",
         [r"将 $\text{CO}_2$ 通入 $\text{CH}_3\text{COONa}$ 溶液中可析出大量 $\text{CH}_3\text{COOH}$ 晶体", r"$\text{CH}_3\text{COOH}$ 与 $\text{Na}_2\text{CO}_3$ 不发生反应，说明碳酸更强", r"乙醇也能与 $\text{NaHCO}_3$ 反应放出 $\text{CO}_2$ 气体"],
         [r"Bubbling $\text{CO}_2$ into $\text{CH}_3\text{COONa}$ precipitates acetic acid", r"$\text{CH}_3\text{COOH}$ does not react with $\text{Na}_2\text{CO}_3$", r"Ethanol also releases $\text{CO}_2$ from $\text{NaHCO}_3$"],
         r"$\text{CH}_3\text{COOH}$ 酸性强于 $\text{H}_2\text{CO}_3$，能与 $\text{CO}_3^{2-}$ 或 $\text{HCO}_3^-$ 反应放出 $\text{CO}_2$；乙醇为非电解质，不能与碳酸盐或碳酸氢盐反应。",
         r"Acetic acid displaces $\text{CO}_2$ from $\text{HCO}_3^-$, whereas neutral ethanol cannot."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_ethanol_ester_bond_err", "hc_redox_e_not_balanced", "hc_atom_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（乙醇与钠反应）：钠沉于乙醇底部，$2\text{CH}_3\text{CH}_2\text{OH} + 2\text{Na} \to 2\text{CH}_3\text{CH}_2\text{ONa} + \text{H}_2\uparrow$（仅羟基 H 参与）。",
            r"第2步（催化氧化配平）：每分子乙醇去 2 个 H 结合 $\frac{1}{2}\text{O}_2$ 生成 1 分子 $\text{H}_2\text{O}$ 和乙醛。",
            r"第3步（验证酸性强弱）：利用“强酸制弱酸”由 $\text{CH}_3\text{COOH}$ 与碳酸盐产气泡验证酸性 $\text{CH}_3\text{COOH} > \text{H}_2\text{CO}_3$。",
        ),
    )


def _hc_u05_t10_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 金属冶炼通法（热分解/热还原/电解法）与金属活动性顺序对应
    pool = [
        (r"根据金属冶炼通法与金属活动性顺序的对应关系，工业上冶炼金属铝、铁、汞依次采用的方法及反应原理匹配正确的是：",
         r"Match Al, Fe, and Hg to their industrial smelting methods based on the metal activity series:",
         r"铝用电解熔融 $\text{Al}_2\text{O}_3$ 法、铁用热还原法（$\text{Fe}_2\text{O}_3+3\text{CO}$）、汞用热分解法（$2\text{HgO}\xlongequal{\Delta}2\text{Hg}+\text{O}_2\uparrow$）", r"Al: electrolysis of molten $\text{Al}_2\text{O}_3$; Fe: thermal reduction; Hg: thermal decomposition",
         [r"铝用热还原法（$\text{Al}_2\text{O}_3+3\text{CO}$）、铁用电解熔融氧化铁、汞用铝热法", r"铝用电解熔融 $\text{AlCl}_3$ 法、铁用热分解法、汞用热还原法", r"镁、铝均用电解其熔融氯化物的方法冶炼"],
         [r"Al by CO reduction, Fe by electrolysis", r"Al by molten $\text{AlCl}_3$ electrolysis", r"Both Mg and Al by molten chloride electrolysis"],
         r"活泼金属（$\text{K}\sim\text{Al}$）用电解法（铝为熔融 $\text{Al}_2\text{O}_3$，因 $\text{AlCl}_3$ 为共价化合物熔融不导电）；中活泼金属（$\text{Zn}\sim\text{Cu}$）用热还原法；不活泼金属（$\text{Hg}、\text{Ag}$）用热分解法。",
         r"Active metals up to Al use electrolysis (molten $\text{Al}_2\text{O}_3$, not covalent $\text{AlCl}_3$); Zn-Cu use reduction; Hg/Ag use thermal decomposition."),
        (r"结合金属冶炼通法与金属活动性顺序，工业冶炼金属钠、铜、银的方法依次对应正确的是：",
         r"Match Na, Cu, and Ag to their industrial extraction methods according to the activity series:",
         r"钠用电解熔融 $\text{NaCl}$ 法、铜用热还原法、银用热分解 $\text{Ag}_2\text{O}$ 法", r"Na: electrolysis of molten $\text{NaCl}$; Cu: thermal reduction; Ag: thermal decomposition of $\text{Ag}_2\text{O}$",
         [r"钠用电解饱和食盐水法、铜用热分解法、银用电解法", r"钠用 $\text{CO}$ 高温热还原 $\text{Na}_2\text{O}$ 法", r"银活泼性很弱，因此只能用钠置换溶液中的 $\text{Ag}^+$ 来冶炼"],
         [r"Na by brine electrolysis, Cu by thermal decomposition", r"Na by CO thermal reduction of $\text{Na}_2\text{O}$", r"Ag can only be displaced by Na in aqueous solution"],
         r"电解饱和食盐水得到的是 $\text{NaOH}$ 与 $\text{H}_2$ 而非金属钠，制钠须电解熔融 $\text{NaCl}$；不活泼金属 $\text{Ag}$ 加热 $\text{Ag}_2\text{O}$ 即可分解出银单质。",
         r"Electrolyzing brine gives NaOH instead of Na; metallic Na requires molten NaCl electrolysis."),
        (r"按金属冶炼通法与原料特征分析，冶炼镁、锌、汞时工业首选方法完全正确的是：",
         r"Following general metal smelting principles, match Mg, Zn, and Hg to their industrial methods:",
         r"镁用电解熔融 $\text{MgCl}_2$ 法、锌用热还原法、汞用热分解法", r"Mg: electrolysis of molten $\text{MgCl}_2$; Zn: thermal reduction; Hg: thermal decomposition",
         [r"镁用电解熔融 $\text{MgO}$ 法", r"锌用电解熔融 $\text{ZnCl}_2$ 法、汞用 $\text{H}_2$ 高温热还原法", r"镁、铁均使用铝热反应进行大规模工业冶炼"],
         [r"Mg by molten MgO electrolysis", r"Zn by electrolysis and Hg by high-temp $\text{H}_2$ reduction", r"Both Mg and Fe by large-scale thermite reaction"],
         r"$\text{MgO}$ 熔点极高（$>2800^\circ\text{C}$）耗能过大，工业电解熔融 $\text{MgCl}_2$ 制镁；铝则电解熔融 $\text{Al}_2\text{O}_3$（加冰晶石）。",
         r"Industrial Mg uses molten $\text{MgCl}_2$ (lower melting point than MgO), while Zn uses thermal reduction and Hg uses thermal decomposition."),
    ] if not unseen else [
        (r"依据金属冶炼通法与配平要求，下列工业冶炼反应的化学方程式书写完全正确的是：",
         r"Which industrial metal smelting equation matches both activity-series method and atom balance?",
         r"$2\text{Al}_2\text{O}_3(\text{熔融}) \xlongequal[\text{冰晶石}]{\text{通电}} 4\text{Al} + 3\text{O}_2\uparrow$", r"$2\text{Al}_2\text{O}_3(\text{molten}) \xrightarrow{\text{electrolysis}} 4\text{Al} + 3\text{O}_2\uparrow$",
         [r"$2\text{AlCl}_3(\text{熔融}) \xlongequal{\text{通电}} 2\text{Al} + 3\text{Cl}_2\uparrow$", r"$\text{MgO} + \text{C} \xlongequal{\text{高温}} \text{Mg} + \text{CO}\uparrow$", r"$2\text{Fe}_2\text{O}_3 + 3\text{C} \xlongequal{\text{高温}} 4\text{Fe} + 3\text{CO}_2$"],
         [r"Electrolysis of molten $\text{AlCl}_3$", r"Carbon reduction of MgO", r"High-temp C reduction yielding $\text{CO}_2$ without CO"],
         r"电解熔融氧化铝（加冰晶石降低熔点）制备金属铝，化学计量数为 $2:4:3$，原子完全守恒。",
         r"Molten $\text{Al}_2\text{O}_3$ with cryolite electrolyzes cleanly as $2\text{Al}_2\text{O}_3 \to 4\text{Al} + 3\text{O}_2\uparrow$."),
        (r"下列符合金属冶炼通法且配平与反应条件均无误的工业或经典冶炼反应方程式是：",
         r"Which equation represents a chemically valid, balanced metal smelting reaction?",
         r"$\text{Fe}_2\text{O}_3 + 3\text{CO} \xlongequal{\text{高温}} 2\text{Fe} + 3\text{CO}_2$", r"$\text{Fe}_2\text{O}_3 + 3\text{CO} \xrightarrow{\text{high T}} 2\text{Fe} + 3\text{CO}_2$",
         [r"$\text{Fe}_2\text{O}_3 + 2\text{CO} \xlongequal{\text{高温}} 2\text{Fe} + 2\text{CO}_2$", r"$2\text{NaCl}(\text{溶液}) \xlongequal{\text{通电}} 2\text{Na} + \text{Cl}_2\uparrow$", r"$\text{Al}_2\text{O}_3 + 3\text{H}_2 \xlongequal{\Delta} 2\text{Al} + 3\text{H}_2\text{O}$"],
         [r"Unbalanced 1:2 stoichiometry with CO", r"Electrolyzing aqueous NaCl to yield metallic Na", r"Reducing $\text{Al}_2\text{O}_3$ with $\text{H}_2$"],
         r"高炉炼铁采用 $\text{CO}$ 高温热还原 $\text{Fe}_2\text{O}_3$（$1:3:2:3$）；水溶液中无法电解得 $\text{Na}$；$\text{H}_2$ 无法还原 $\text{Al}_2\text{O}_3$。",
         r"Blast-furnace reduction of $\text{Fe}_2\text{O}_3$ uses CO with 1:3:2:3 stoichiometry."),
        (r"关于下列金属冶炼原理方程式的正误判断，依据金属活动性与冶炼通法完全正确的是：",
         r"Evaluating metal smelting equations by activity series and stoichiometry, which one is correct?",
         r"$\text{MgCl}_2(\text{熔融}) \xlongequal{\text{通电}} \text{Mg} + \text{Cl}_2\uparrow$ 且 $2\text{Ag}_2\text{O} \xlongequal{\Delta} 4\text{Ag} + \text{O}_2\uparrow$", r"$\text{MgCl}_2(\text{molten}) \xrightarrow{\text{elec.}} \text{Mg} + \text{Cl}_2\uparrow$ and $2\text{Ag}_2\text{O} \xrightarrow{\Delta} 4\text{Ag} + \text{O}_2\uparrow$",
         [r"$\text{MgCl}_2(\text{溶液}) \xlongequal{\text{通电}} \text{Mg} + \text{Cl}_2\uparrow$", r"$\text{Ag}_2\text{O} + \text{CO} \xlongequal{\Delta} 2\text{Ag} + \text{CO}_2$ 为工业首选热分解法", r"$2\text{Al} + \text{Fe}_2\text{O}_3 \xlongequal{\text{常温}} 2\text{Fe} + \text{Al}_2\text{O}_3$"],
         [r"Electrolyzing aqueous $\text{MgCl}_2$ yields Mg", r"CO reduction of $\text{Ag}_2\text{O}$ is thermal decomposition", r"Thermite reaction occurs spontaneously at room temperature"],
         r"制镁电解熔融 $\text{MgCl}_2$（溶液中 $\text{H}^+$ 先放电得 $\text{H}_2$）；制银热分解 $\text{Ag}_2\text{O}$；铝热反应需高温引发。",
         r"Active Mg requires molten $\text{MgCl}_2$ electrolysis while noble Ag forms by heating $\text{Ag}_2\text{O}$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_atom_not_balanced", "hc_oxidant_reductant_swap", "hc_electrolyte_self_ion"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（按活动性分区）：$\text{K}\sim\text{Al}$ 电解法，$\text{Zn}\sim\text{Cu}$ 热还原法，$\text{Hg}、\text{Ag}$ 热分解法。",
            r"第2步（避开特例陷阱）：制 $\text{Mg}$ 电解熔融 $\text{MgCl}_2$（熔点低），制 $\text{Al}$ 电解熔融 $\text{Al}_2\text{O}_3$（$\text{AlCl}_3$ 不导电）。",
            r"第3步（核对配平守恒）：确认氧化还原计量数及产物价态（如还原氧化铁得 $\text{Fe}$）。",
        ),
    )


def _hc_u06_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 多热化学方程式加减乘除与反写变号求目标 ΔH
    if not unseen:
        dh1 = rng.choice([-110.5, -111.0, -110.0])
        dh2 = -283.0
        target_dh = round(dh1 + dh2, 1)
        s_zh = rf"已知热化学方程式：① $\text{{C(s)}} + \frac{{1}}{{2}}\text{{O}}_2(\text{{g}}) = \text{{CO(g)}}\ \Delta H_1 = {dh1}\text{{ kJ/mol}}$；② $\text{{CO(g)}} + \frac{{1}}{{2}}\text{{O}}_2(\text{{g}}) = \text{{CO}}_2(\text{{g}})\ \Delta H_2 = {dh2}\text{{ kJ/mol}}$。通过热化学方程式加减与反写变号，反应 $\text{{C(s)}} + \text{{O}}_2(\text{{g}}) = \text{{CO}}_2(\text{{g}})$ 的目标 $\Delta H$ 为："
        s_en = rf"Given (1) $\text{{C(s)}}+\frac{{1}}{{2}}\text{{O}}_2(\text{{g}})=\text{{CO(g)}},\ \Delta H_1={dh1}\text{{ kJ/mol}}$ and (2) $\text{{CO(g)}}+\frac{{1}}{{2}}\text{{O}}_2(\text{{g}})=\text{{CO}}_2(\text{{g}}),\ \Delta H_2={dh2}\text{{ kJ/mol}}$, find target $\Delta H$ for $\text{{C(s)}}+\text{{O}}_2(\text{{g}})=\text{{CO}}_2(\text{{g}})$:"
        c_zh, c_en = rf"${target_dh}\text{{ kJ/mol}}$", rf"${target_dh}\text{{ kJ/mol}}$"
        d_zh = [rf"$+{-target_dh}\text{{ kJ/mol}}$", rf"${round(dh1 - dh2, 1)}\text{{ kJ/mol}}$", rf"${round(target_dh / 2, 1)}\text{{ kJ/mol}}$"]
        d_en = [rf"$+{-target_dh}\text{{ kJ/mol}}$", rf"${round(dh1 - dh2, 1)}\text{{ kJ/mol}}$", rf"${round(target_dh / 2, 1)}\text{{ kJ/mol}}$"]
        ex_zh = rf"将① + ②直接相加消去中间产物 $\text{{CO(g)}}$，由盖斯定律得 $\Delta H = \Delta H_1 + \Delta H_2 = {dh1} + ({dh2}) = {target_dh}\text{{ kJ/mol}}$。"
        ex_en = rf"Adding (1) + (2) cancels $\text{{CO(g)}}$, giving $\Delta H = {dh1} + ({dh2}) = {target_dh}\text{{ kJ/mol}}$."
    else:
        dh_a, dh_b = rng.choice([(180.0, -566.0), (180.6, -566.0), (182.0, -564.0)])
        ans = round(dh_b - dh_a, 1)
        wrong_no_flip = round(dh_b + dh_a, 1)
        s_zh = rf"已知：① $\text{{N}}_2(\text{{g}}) + \text{{O}}_2(\text{{g}}) = 2\text{{NO(g)}}\ \Delta H_1 = +{dh_a}\text{{ kJ/mol}}$；② $2\text{{CO(g)}} + \text{{O}}_2(\text{{g}}) = 2\text{{CO}}_2(\text{{g}})\ \Delta H_2 = {dh_b}\text{{ kJ/mol}}$。通过反写变号与相加消去 $\text{{O}}_2(\text{{g}})$，目标反应 $2\text{{NO(g)}} + 2\text{{CO(g)}} = \text{{N}}_2(\text{{g}}) + 2\text{{CO}}_2(\text{{g}})$ 的 $\Delta H$ 为："
        s_en = rf"Given (1) $\text{{N}}_2+\text{{O}}_2=2\text{{NO}},\ \Delta H_1=+{dh_a}\text{{ kJ/mol}}$ and (2) $2\text{{CO}}+\text{{O}}_2=2\text{{CO}}_2,\ \Delta H_2={dh_b}\text{{ kJ/mol}}$, find $\Delta H$ for $2\text{{NO}}+2\text{{CO}}=\text{{N}}_2+2\text{{CO}}_2$:"
        c_zh, c_en = rf"${ans}\text{{ kJ/mol}}$", rf"${ans}\text{{ kJ/mol}}$"
        d_zh = [rf"$+{-ans}\text{{ kJ/mol}}$", rf"${wrong_no_flip}\text{{ kJ/mol}}$", rf"$+{-wrong_no_flip}\text{{ kJ/mol}}$"]
        d_en = [rf"$+{-ans}\text{{ kJ/mol}}$", rf"${wrong_no_flip}\text{{ kJ/mol}}$", rf"$+{-wrong_no_flip}\text{{ kJ/mol}}$"]
        ex_zh = rf"目标方程式 $=$ ② $-$ ①，即反写①使其 $\Delta H$ 变号为 $-{dh_a}\text{{ kJ/mol}}$，再加②得 $\Delta H = {dh_b} - {dh_a} = {ans}\text{{ kJ/mol}}$。"
        ex_en = rf"Target equals (2) - (1): reversing (1) flips $+{dh_a}$ to $-{dh_a}$, so $\Delta H = {dh_b} - {dh_a} = {ans}\text{{ kJ/mol}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_hess_law_rev_sign", "hc_thermochem_state_coef", "hc_bond_energy_sign_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（锚定独有物种）：从目标方程式中只出现在一个已知热化学方程式里的物质入手，确定各式的乘除系数。",
            r"第2步（反写必须变号）：若已知物种与目标方向相反，将该式反写并将对应 $\Delta H$ 乘以 $-1$。",
            r"第3步（叠加核验状态）：将变形后的热化学方程式叠加，检查聚集状态完全消去中间体后求代数和。",
        ),
    )


def _hc_u06_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 浓度商 Q 与平衡常数 K 比较判定反应进行方向
    if not unseen:
        k_val = 4.0
        c_co, c_h2o, c_co2, c_h2, q_val, rel, dir_zh, dir_en, d_opts_zh, d_opts_en = rng.choice([
            (1.0, 0.5, 2.0, 2.0, 8.0, ">", "反应逆向进行", "proceeds in reverse",
             [r"$Q = 8.0 > K$，反应正向进行", r"$Q = 0.125 < K$，反应正向进行", r"$Q = 4.0 = K$，处于化学平衡状态"],
             [r"$Q = 8.0 > K$, proceeds forward", r"$Q = 0.125 < K$, proceeds forward", r"$Q = 4.0 = K$, at equilibrium"]),
            (1.0, 2.0, 1.0, 2.0, 1.0, "<", "反应正向进行", "proceeds forward",
             [r"$Q = 1.0 < K$，反应逆向进行", r"$Q = 1.0 < K$，已达平衡状态", r"$Q = 4.0 = K$，处于化学平衡状态"],
             [r"$Q = 1.0 < K$, proceeds reverse", r"$Q = 1.0 < K$, at equilibrium", r"$Q = 4.0 = K$, at equilibrium"]),
            (0.5, 1.0, 1.0, 2.0, 4.0, "=", "处于化学平衡状态", "is at equilibrium",
             [r"$Q = 4.0 = K$，反应正向进行", r"$Q = 0.25 < K$，反应正向进行", r"$Q = 8.0 > K$，反应逆向进行"],
             [r"$Q = 4.0 = K$, proceeds forward", r"$Q = 0.25 < K$, proceeds forward", r"$Q = 8.0 > K$, proceeds reverse"]),
        ])
        s_zh = rf"某温度下反应 $\text{{CO(g)}} + \text{{H}}_2\text{{O(g)}} \rightleftharpoons \text{{CO}}_2(\text{{g}}) + \text{{H}}_2(\text{{g}})$ 的平衡常数 $K={k_val}$。某时刻测得各物质浓度：$c(\text{{CO}})={c_co}$、$c(\text{{H}}_2\text{{O}})={c_h2o}$、$c(\text{{CO}}_2)={c_co2}$、$c(\text{{H}}_2)={c_h2}\text{{ mol/L}}$，比较浓度商 $Q$ 与平衡常数 $K$，反应进行方向为："
        s_en = rf"For $\text{{CO(g)}}+\text{{H}}_2\text{{O(g)}}\rightleftharpoons \text{{CO}}_2(\text{{g}})+\text{{H}}_2(\text{{g}})$ ($K={k_val}$), given $[\text{{CO}}]={c_co}, [\text{{H}}_2\text{{O}}]={c_h2o}, [\text{{CO}}_2]={c_co2}, [\text{{H}}_2]={c_h2}$, compare $Q$ and $K$:"
        c_zh, c_en = rf"$Q = {q_val} {rel} K$，{dir_zh}", rf"$Q = {q_val} {rel} K$, {dir_en}"
        d_zh, d_en = d_opts_zh, d_opts_en
        ex_zh = rf"浓度商 $Q = \frac{{c(\text{{CO}}_2)c(\text{{H}}_2)}}{{c(\text{{CO}})c(\text{{H}}_2\text{{O}})}} = \frac{{{c_co2}\times {c_h2}}}{{{c_co}\times {c_h2o}}} = {q_val} {rel} K({k_val})$，故{dir_zh}。"
        ex_en = rf"$Q = ({c_co2}\times {c_h2})/({c_co}\times {c_h2o}) = {q_val} {rel} K({k_val})$, so it {dir_en}."
    else:
        k_val = 2.0
        c_co2, c_co, q_val, rel, dir_zh, dir_en, d_zh, d_en = rng.choice([
            (1.0, 1.0, 1.0, "<", "反应正向进行", "proceeds forward",
             [r"需先测出固体 $\text{C(s)}$ 的浓度才能计算 $Q$", r"$Q = 1.0 < K$，反应逆向进行", r"$Q = 2.0 = K$，反应已达平衡"],
             [r"Cannot compute $Q$ without concentration of solid C", r"$Q = 1.0 < K$, proceeds reverse", r"$Q = 2.0 = K$, at equilibrium"]),
            (1.0, 2.0, 4.0, ">", "反应逆向进行", "proceeds reverse",
             [r"需先测出固体 $\text{C(s)}$ 的浓度才能计算 $Q$", r"$Q = 4.0 > K$，反应正向进行", r"$Q = 2.0 = K$，反应已达平衡"],
             [r"Cannot compute $Q$ without solid C concentration", r"$Q = 4.0 > K$, proceeds forward", r"$Q = 2.0 = K$, at equilibrium"]),
            (0.5, 1.0, 2.0, "=", "处于化学平衡状态", "is at equilibrium",
             [r"需先测出固体 $\text{C(s)}$ 的浓度才能计算 $Q$", r"$Q = 2.0 = K$，反应正向进行", r"$Q = 1.0 < K$，反应正向进行"],
             [r"Cannot compute $Q$ without solid C concentration", r"$Q = 2.0 = K$, proceeds forward", r"$Q = 1.0 < K$, proceeds forward"]),
        ])
        s_zh = rf"对于反应 $\text{{C(s)}} + \text{{CO}}_2(\text{{g}}) \rightleftharpoons 2\text{{CO(g)}}$（某温度下 $K={k_val}$），某时刻测得气体浓度 $c(\text{{CO}}_2)={c_co2}\text{{ mol/L}}$、$c(\text{{CO}})={c_co}\text{{ mol/L}}$ 且容器中有足量 $\text{{C(s)}}$，则浓度商 $Q$ 与平衡常数 $K$ 比较及反应方向判断正确的是："
        s_en = rf"For $\text{{C(s)}}+\text{{CO}}_2(\text{{g}})\rightleftharpoons 2\text{{CO(g)}}$ ($K={k_val}$) with $[\text{{CO}}_2]={c_co2}, [\text{{CO}}]={c_co}$ and solid C present, compare $Q$ and $K$:"
        c_zh, c_en = rf"$Q = {q_val} {rel} K$，{dir_zh}", rf"$Q = {q_val} {rel} K$, {dir_en}"
        ex_zh = rf"纯固体 $\text{{C(s)}}$ 不写入平衡常数与浓度商表达式，$Q = \frac{{c^2(\text{{CO}})}}{{c(\text{{CO}}_2)}} = \frac{{{c_co}^2}}{{{c_co2}}} = {q_val} {rel} K({k_val})$，因此{dir_zh}。"
        ex_en = rf"Pure solid C is omitted: $Q = [\text{{CO}}]^2/[\text{{CO}}_2] = {q_val} {rel} {k_val}$, so it {dir_en}."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_eq_solid_in_k_expr", "hc_rate_inert_gas_err", "hc_catalyst_shift_yield_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（写浓度商式）：生成物浓度幂之积除以反应物浓度幂之积，纯固体与纯液体不写入表达式。",
            r"第2步（代入算 Q 值）：将某时刻各气体或溶质浓度代入求出当前 $Q$。",
            r"第3步（比 K 定方向）：$Q < K$ 正移，$Q = K$ 平衡，$Q > K$ 逆移。",
        ),
    )


def _hc_u06_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #10：浓度（Fe(SCN)3）、温度（NO2/N2O4）与加压实验现象解释
    pool = [
        (r"对于平衡体系 $2\text{NO}_2(\text{g}) \rightleftharpoons \text{N}_2\text{O}_4(\text{g})\ \Delta H < 0$（红棕色 $\rightleftharpoons$ 无色），将其装入注射器中迅速压缩活塞加压与置于热水中升高温度，观察到的实验现象解释正确的是：",
         r"For $2\text{NO}_2(\text{g})\rightleftharpoons \text{N}_2\text{O}_4(\text{g})\ (\Delta H<0)$ in a syringe, what happens on rapid compression vs heating?",
         r"加压瞬间红棕色先变深后变浅，置入热水中体系红棕色加深", r"Compression darkens then partially lightens color; heating deepens reddish-brown color",
         [r"加压使平衡正移，气体颜色直接变浅至比加压前更浅", r"升高温度正逆速率均增大，因 $\Delta H < 0$ 平衡正移颜色变浅", r"向恒容密闭容器中充入惰性气体 Ar 加压，平衡正移颜色变浅"],
         [r"Compression makes color lighter than before compression", r"Heating shifts equilibrium forward to lighten color", r"Inert Ar at constant V shifts equilibrium forward"],
         r"加压体积减小使 $[\text{NO}_2]$ 骤增颜色先变深，随后平衡向气体系数减小方向正移减弱变化（颜色变浅但仍比原平衡深）；$\Delta H < 0$ 升温平衡逆移，红棕色加深。",
         r"Compression first raises $[\text{NO}_2]$ then partially shifts forward; heating favors the endothermic reverse direction."),
        (r"将装有 $2\text{NO}_2(\text{g}) \rightleftharpoons \text{N}_2\text{O}_4(\text{g})\ \Delta H < 0$ 平衡混合气的注射器迅速外拉活塞减压并随后放入冰水中冷却，实验现象与解释正确的是：",
         r"When a syringe containing $2\text{NO}_2(\text{g}) \rightleftharpoons \text{N}_2\text{O}_4(\text{g})\ (\Delta H<0)$ is rapidly expanded and then cooled in ice water, what happens?",
         r"减压瞬间红棕色先变浅后略变深；置于冰水中体系红棕色明显变浅", r"Expansion lightens then slightly darkens color; cooling in ice water noticeably lightens color",
         [r"减压平衡逆移，因此最终颜色比原平衡更深", r"冰水降温使平衡逆向移动，红棕色加深", r"减压过程中容器内气体总质量增大"],
         [r"Final expanded color is darker than original equilibrium", r"Cooling shifts equilibrium reverse to deepen color", r"Total gas mass increases upon expansion"],
         r"外拉减压瞬间 $[\text{NO}_2]$ 降而变浅，随后逆移仅减弱变化故仍浅于原平衡；放热反应降温平衡正移，$\text{NO}_2$ 减少，颜色变浅。",
         r"Expansion lowers $[\text{NO}_2]$; partial reverse shift cannot exceed original depth, while cooling drives the exothermic forward reaction."),
        (r"对于可逆平衡 $2\text{NO}_2(\text{g}) \rightleftharpoons \text{N}_2\text{O}_4(\text{g})\ \Delta H < 0$，下列充入气体对平衡移动与温度实验现象影响判断正确的是：",
         r"For $2\text{NO}_2(\text{g}) \rightleftharpoons \text{N}_2\text{O}_4(\text{g})\ (\Delta H<0)$, which statement on gas addition and temperature change is accurate?",
         r"恒容密闭容器中充入惰性气体 $\text{He}$，各物质浓度不变故平衡不移动；升高温度 $K$ 减小且颜色加深", r"Adding inert He at constant volume leaves equilibrium unchanged; heating lowers $K$ and deepens color",
         [r"恒容充入 $\text{He}$ 使容器压强增大，平衡向正向移动", r"升高温度仅加快正反应速率，平衡正向移动", r"向平衡体系中加入正催化剂可增大 $\text{N}_2\text{O}_4$ 的平衡产率"],
         [r"Adding He at constant V shifts equilibrium forward", r"Heating speeds up only the forward rate", r"Catalyst increases equilibrium yield of $\text{N}_2\text{O}_4$"],
         r"恒容充入不参与反应的 $\text{He}$ 不改变 $\text{NO}_2$、$\text{N}_2\text{O}_4$ 浓度，平衡不移动；放热反应升温使 $K$ 减小且平衡逆移。",
         r"Constant-volume inert He leaves partial pressures unchanged; heating an exothermic equilibrium decreases $K$."),
    ] if not unseen else [
        (r"针对 $\text{Fe}^{3+} + 3\text{SCN}^- \rightleftharpoons \text{Fe(SCN)}_3$（红色）平衡实验，下列操作及现象解释符合勒夏特列原理的是：",
         r"For $\text{Fe}^{3+}+3\text{SCN}^-\rightleftharpoons \text{Fe(SCN)}_3$ (red), which operation and explanation match Le Chatelier's principle?",
         r"向溶液中加入少量 $\text{FeCl}_3$ 固体，平衡正向移动，溶液红色明显加深", r"Adding solid $\text{FeCl}_3$ shifts equilibrium forward and deepens the red color",
         [r"向溶液中加入 $\text{KCl}$ 固体，溶液颜色立刻变浅", r"加入铁粉后溶液红色加深", r"只加催化剂即可使该络合平衡向红色更深的方向移动"],
         [r"Adding solid KCl lightens the red color via equilibrium shift", r"Adding Fe powder deepens red color", r"Adding a catalyst deepens the red color"],
         r"加入 $\text{FeCl}_3$ 增大反应物 $c(\text{Fe}^{3+})$ 使平衡正移、红色加深；$\text{K}^+$ 与 $\text{Cl}^-$ 是旁观离子不参与平衡；铁粉会消耗 $\text{Fe}^{3+}$ 使平衡逆移褪色。",
         r"Increasing $[\text{Fe}^{3+}]$ drives forward shift; $\text{K}^+$ and $\text{Cl}^-$ are spectators."),
        (r"向 $\text{Fe}^{3+} + 3\text{SCN}^- \rightleftharpoons \text{Fe(SCN)}_3$（红色）平衡溶液中加入少量铁粉或氢氧化钠时，平衡移动方向与现象解释正确的是：",
         r"When adding Fe powder or NaOH to the red $\text{Fe}^{3+} + 3\text{SCN}^- \rightleftharpoons \text{Fe(SCN)}_3$ equilibrium, what occurs?",
         r"加入铁粉还原 $\text{Fe}^{3+}$ 或加 $\text{NaOH}$ 沉淀 $\text{Fe}^{3+}$，均使 $c(\text{Fe}^{3+})$ 减小，平衡逆移且红色变浅", r"Fe powder reduces $\text{Fe}^{3+}$ and NaOH precipitates $\text{Fe}^{3+}$, both lowering $[\text{Fe}^{3+}]$ and fading red color",
         [r"加入铁粉后生成更多 $\text{Fe}^{3+}$ 使红色变得更深", r"加入 $\text{KCl}$ 晶体使溶液体积几乎不变但颜色立刻褪成无色", r"增大溶液外部压强可使该液相平衡明显向右移动"],
         [r"Fe powder increases $\text{Fe}^{3+}$ and deepens red color", r"Solid KCl immediately turns the solution colorless", r"Increasing external pressure shifts this aqueous equilibrium strongly right"],
         r"铁粉（$2\text{Fe}^{3+}+\text{Fe}=3\text{Fe}^{2+}$）与 $\text{OH}^-$ 均降低 $c(\text{Fe}^{3+})$，促使络合平衡逆向移动，红色变浅；压强改变几乎不影响纯液相平衡。",
         r"Both Fe powder and $\text{OH}^-$ deplete free $\text{Fe}^{3+}$, shifting the complexation equilibrium backward."),
        (r"对于重铬酸钾水溶液平衡 $\text{Cr}_2\text{O}_7^{2-}$（橙色）$+ \text{H}_2\text{O} \rightleftharpoons 2\text{CrO}_4^{2-}$（黄色）$+ 2\text{H}^+$，利用浓度对平衡影响的实验判断正确的是：",
         r"For $\text{Cr}_2\text{O}_7^{2-}$ (orange) $+ \text{H}_2\text{O} \rightleftharpoons 2\text{CrO}_4^{2-}$ (yellow) $+ 2\text{H}^+$, which shift prediction is correct?",
         r"向橙色溶液中滴加稀硫酸增大 $c(\text{H}^+)$，平衡逆移橙色加深；滴加 $\text{NaOH}$ 溶液则平衡正移呈黄色", r"Adding $\text{H}_2\text{SO}_4$ shifts reverse; adding NaOH shifts forward (yellow)",
         [r"滴加 $\text{NaOH}$ 溶液消耗 $\text{H}^+$，使平衡逆向移动变成更深的橙色", r"滴加稀硫酸后，平衡正向移动，溶液迅速变为纯黄色", r"加水稀释时平衡移动方向与温度改变相同，平衡常数 $K$ 改变"],
         [r"NaOH drives reverse shift to deeper orange", r"$\text{H}_2\text{SO}_4$ drives forward shift to yellow", r"Dilution changes equilibrium constant $K$"],
         r"增大生成物 $\text{H}^+$ 浓度平衡逆向移动（橙色加深）；$\text{OH}^-$ 中和 $\text{H}^+$ 使平衡正向移动（黄色）；温度不变时 $K$ 不变。",
         r"Adding $\text{H}^+$ shifts reverse toward orange $\text{Cr}_2\text{O}_7^{2-}$; consuming $\text{H}^+$ with $\text{OH}^-$ shifts forward toward yellow $\text{CrO}_4^{2-}$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_lechatelier_temp_dir", "hc_rate_inert_gas_err", "hc_catalyst_shift_yield_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（辨实际浓度变）：只有反应物或生成物的真实浓度发生改变（恒容充惰性气体无效），平衡才会移动。",
            r"第2步（用热效应定温）：升温向吸热方向（$\Delta H > 0$）移动，降温向放热方向移动。",
            r"第3步（遵循减弱原则）：勒夏特列原理仅“减弱”外界条件改变而不能“完全抵消”。",
        ),
    )


def _hc_u07_t01_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 电离常数 Ka/Kb 表达式（温度唯一性）、电离度 α 与强弱酸比较
    pool = [
        (r"在 $25^\circ\text{C}$ 下，已知 $\text{CH}_3\text{COOH}$ 的电离常数 $K_a = 1.8\times 10^{-5}$、$\text{HCN}$ 的 $K_a = 6.2\times 10^{-10}$。关于电离常数 $K_a$、电离度 $\alpha$ 与强弱酸比较，下列说法正确的是：",
         r"At $25^\circ\text{C}$ ($K_a(\text{CH}_3\text{COOH})=1.8\times 10^{-5}$, $K_a(\text{HCN})=6.2\times 10^{-10}$), which statement on $K_a$, ionization degree $\alpha$, and acid strength is true?",
         r"酸性 $\text{CH}_3\text{COOH} > \text{HCN}$；向稀醋酸溶液中加水稀释时，电离度 $\alpha$ 增大但 $K_a$ 不变", r"$\text{CH}_3\text{COOH}$ is stronger; diluting with water increases $\alpha$ while $K_a$ remains unchanged",
         [r"向稀醋酸中加水稀释，电离平衡正移，因此 $K_a$ 增大且 $c(\text{H}^+)$ 增大", r"电离常数 $K_a(\text{CH}_3\text{COOH}) = \frac{c(\text{CH}_3\text{COO}^-)\cdot c(\text{H}^+)}{c(\text{CH}_3\text{COOH})\cdot c(\text{H}_2\text{O})}$", r"同浓度时，若 $\text{HCN}$ 溶液体积更大则其酸性强于 $\text{CH}_3\text{COOH}$"],
         [r"Dilution increases both $K_a$ and $[\text{H}^+]$", r"$K_a$ includes $[\text{H}_2\text{O}]$ in the denominator", r"Acid strength depends on solution volume"],
         r"$K_a$ 仅由电解质本性和温度决定，加水稀释温度不变则 $K_a$ 不变，稀释促进电离使 $\alpha$ 增大但 $c(\text{H}^+)$ 减小；$K_a$ 表达式不写入纯水 $c(\text{H}_2\text{O})$。",
         r"$K_a$ depends solely on temperature and acid identity; dilution raises $\alpha$ without changing $K_a$."),
        (r"$25^\circ\text{C}$ 时，$\text{HF}$ 的 $K_a = 6.3\times 10^{-4}$、$\text{CH}_3\text{COOH}$ 的 $K_a = 1.8\times 10^{-5}$。关于电离常数 $K_a$、电离度 $\alpha$ 与电离平衡，下列说法正确的是：",
         r"At $25^\circ\text{C}$ ($K_a(\text{HF})=6.3\times 10^{-4}$, $K_a(\text{CH}_3\text{COOH})=1.8\times 10^{-5}$), which statement on $K_a$ and $\alpha$ holds?",
         r"同浓度的 $\text{HF}$ 与 $\text{CH}_3\text{COOH}$ 溶液，前者电离度 $\alpha$ 更大、酸性更强，且升高温度两者 $K_a$ 均增大", r"At equal molarity, $\text{HF}$ has larger $\alpha$ and acidity; heating raises $K_a$ for both",
         [r"向 $\text{HF}$ 溶液中加少量 $\text{NaF}$ 固体抑制电离，会使 $K_a(\text{HF})$ 显著变小", r"常温下稀释 $0.1\text{ mol/L HF}$ 溶液，电离度 $\alpha$ 减小且 $K_a$ 减小", r"$\text{HF}$ 的电离常数表达式分母需乘以 $c(\text{H}_2\text{O})$"],
         [r"Adding solid NaF lowers $K_a(\text{HF})$", r"Dilution lowers both $\alpha$ and $K_a$", r"$K_a(\text{HF})$ denominator includes $[\text{H}_2\text{O}]$"],
         r"弱电解质电离是吸热过程，升温使 $K_a$ 增大；加同离子盐（$\text{NaF}$）只抑制电离而不改变温度，故 $K_a$ 不变。",
         r"Weak-acid ionization is endothermic so $K_a$ increases with T; common-ion $\text{NaF}$ leaves $K_a$ constant."),
        (r"在 $25^\circ\text{C}$ 下，甲酸（$\text{HCOOH}$）的 $K_a = 1.8\times 10^{-4}$，次氯酸（$\text{HClO}$）的 $K_a = 4.0\times 10^{-8}$。关于电离常数与弱酸比较判断正确的是：",
         r"At $25^\circ\text{C}$ ($K_a(\text{HCOOH})=1.8\times 10^{-4}$, $K_a(\text{HClO})=4.0\times 10^{-8}$), which statement is correct?",
         r"$\text{HCOOH}$ 酸性强于 $\text{HClO}$；向 $\text{HCOOH}$ 溶液加水稀释，溶液中 $\frac{c(\text{HCOO}^-)}{c(\text{HCOOH})}$ 增大而 $K_a$ 不变", r"$\text{HCOOH}$ is stronger than $\text{HClO}$; dilution raises $[\text{HCOO}^-]/[\text{HCOOH}]$ while $K_a$ stays constant",
         [r"加水稀释 $\text{HCOOH}$ 溶液时，溶液中 $c(\text{H}^+)$ 和 $c(\text{OH}^-)$ 均减小", r"因 $\text{HCOOH}$ 的 $K_a$ 较大，故向 $\text{NaClO}$ 溶液中加 $\text{HCOOH}$ 会使 $\text{HCOOH}$ 的 $K_a$ 改变", r"电离常数 $K_a$ 越大，说明该弱酸溶液的 $\text{pH}$ 一定越小"],
         [r"Dilution lowers both $[\text{H}^+]$ and $[\text{OH}^-]$", r"Mixing changes $K_a(\text{HCOOH})$", r"Larger $K_a$ guarantees lower pH regardless of molarity"],
         r"由 $K_a = c(\text{H}^+)\frac{c(\text{HCOO}^-)}{c(\text{HCOOH})}$，稀释时温度不变 $K_a$ 不变而 $c(\text{H}^+)$ 减小，故 $\frac{c(\text{HCOO}^-)}{c(\text{HCOOH})}$ 必然增大。",
         r"Since $K_a$ is constant and $[\text{H}^+]$ drops on dilution, the ratio $[\text{HCOO}^-]/[\text{HCOOH}]$ must increase."),
    ] if not unseen else [
        (r"$25^\circ\text{C}$ 时，$\text{H}_2\text{CO}_3$ 的 $K_{a1}=4.5\times 10^{-7}$、$K_{a2}=4.7\times 10^{-11}$，$\text{HClO}$ 的 $K_a=4.0\times 10^{-8}$。关于电离常数表达式、温度唯一性与强弱酸比较，说法正确的是：",
         r"Given $K_{a1}(\text{H}_2\text{CO}_3)=4.5\times 10^{-7}$, $K_{a2}=4.7\times 10^{-11}$, $K_a(\text{HClO})=4.0\times 10^{-8}$, which statement holds?",
         r"酸性顺序 $\text{H}_2\text{CO}_3 > \text{HClO} > \text{HCO}_3^-$，故向 $\text{NaClO}$ 溶液中通少量 $\text{CO}_2$ 生成 $\text{HClO}$ 和 $\text{NaHCO}_3$", r"Acid order $\text{H}_2\text{CO}_3 > \text{HClO} > \text{HCO}_3^-$, so $\text{CO}_2$ + $\text{NaClO}$ yields $\text{HClO}$ + $\text{NaHCO}_3$",
         [r"向 $\text{NaClO}$ 溶液中通少量 $\text{CO}_2$ 生成 $\text{HClO}$ 和 $\text{Na}_2\text{CO}_3$", r"加入少量 $\text{CH}_3\text{COONa}$ 固体抑制醋酸电离并使醋酸的 $K_a$ 减小", r"弱酸的电离均为放热过程，升温必定使 $K_a$ 减小"],
         [r"Forms $\text{Na}_2\text{CO}_3$ instead of $\text{NaHCO}_3$", r"Adding acetate lowers $K_a(\text{CH}_3\text{COOH})$", r"Weak acid ionization is exothermic so heating lowers $K_a$"],
         r"比较 $K_a$ 得酸性 $\text{H}_2\text{CO}_3 > \text{HClO} > \text{HCO}_3^-$，由强酸制弱酸原理只能生成 $\text{NaHCO}_3$；电离吸热，只有温度改变才会改变 $K_a$。",
         r"Because $K_a(\text{HClO}) > K_{a2}(\text{H}_2\text{CO}_3)$, $\text{NaHCO}_3$ is formed."),
        (r"$25^\circ\text{C}$ 时，$\text{H}_2\text{SO}_3$ 的 $K_{a1}=1.4\times 10^{-2}$、$K_{a2}=6.0\times 10^{-8}$，$\text{H}_2\text{CO}_3$ 的 $K_{a1}=4.5\times 10^{-7}$、$K_{a2}=4.7\times 10^{-11}$。据此推理正确的是：",
         r"At $25^\circ\text{C}$ ($K_{a1}(\text{H}_2\text{SO}_3)=1.4\times 10^{-2}, K_{a2}=6.0\times 10^{-8}$; $K_{a1}(\text{H}_2\text{CO}_3)=4.5\times 10^{-7}$), which deduction holds?",
         r"酸性 $\text{H}_2\text{SO}_3 > \text{H}_2\text{CO}_3 > \text{HSO}_3^-$，故少量 $\text{SO}_2$ 通入足量 $\text{Na}_2\text{CO}_3$ 溶液主要生成 $\text{SO}_3^{2-}$ 与 $\text{HCO}_3^-$", r"Order $\text{H}_2\text{SO}_3 > \text{H}_2\text{CO}_3 > \text{HSO}_3^-$, so excess $\text{Na}_2\text{CO}_3$ + trace $\text{SO}_2$ yields $\text{SO}_3^{2-}$ and $\text{HCO}_3^-$",
         [r"将 $\text{SO}_2$ 通入 $\text{NaHCO}_3$ 溶液中不会产生 $\text{CO}_2$ 气体", r"$\text{H}_2\text{SO}_3$ 的一级与二级电离常数相等，与温度无关", r"向 $\text{H}_2\text{SO}_3$ 溶液加水稀释会减小其 $K_{a1}$"],
         [r"$\text{SO}_2$ cannot release $\text{CO}_2$ from $\text{NaHCO}_3$", r"$K_{a1} = K_{a2}$ regardless of T", r"Dilution lowers $K_{a1}(\text{H}_2\text{SO}_3)$"],
         r"因 $K_{a1}(\text{H}_2\text{SO}_3) > K_{a1}(\text{H}_2\text{CO}_3) > K_{a2}(\text{H}_2\text{SO}_3) > K_{a2}(\text{H}_2\text{CO}_3)$，少量 $\text{SO}_2$ 遇足量 $\text{CO}_3^{2-}$ 遵循强酸制弱酸生成 $\text{SO}_3^{2-}$ 和 $\text{HCO}_3^-$。",
         r"Comparing $K_{a1}$ and $K_{a2}$ values shows trace $\text{SO}_2$ with excess $\text{CO}_3^{2-}$ yields $\text{SO}_3^{2-}$ and $\text{HCO}_3^-$."),
        (r"已知 $25^\circ\text{C}$ 时 $\text{NH}_3\cdot\text{H}_2\text{O}$ 的 $K_b = 1.8\times 10^{-5}$，下列关于弱碱电离常数 $K_b$ 与电离平衡的表述正确的是：",
         r"Given $K_b(\text{NH}_3\cdot\text{H}_2\text{O})=1.8\times 10^{-5}$ at $25^\circ\text{C}$, which statement on weak base $K_b$ and ionization equilibrium is true?",
         r"$K_b = \frac{c(\text{NH}_4^+)\cdot c(\text{OH}^-)}{c(\text{NH}_3\cdot\text{H}_2\text{O})}$，只随温度改变；同温加水稀释使电离度 $\alpha$ 增大但 $K_b$ 不变", r"$K_b = [\text{NH}_4^+][\text{OH}^-]/[\text{NH}_3\cdot\text{H}_2\text{O}]$ depends only on T; dilution increases $\alpha$ at constant $K_b$",
         [r"$K_b$ 表达式分母必须乘以 $c(\text{H}_2\text{O})$", r"向氨水中加入 $\text{NH}_4\text{Cl}$ 固体，使 $\text{NH}_3\cdot\text{H}_2\text{O}$ 的 $K_b$ 减小", r"稀释氨水时溶液中 $c(\text{OH}^-)$ 与 $c(\text{NH}_4^+)$ 均增大"],
         [r"$K_b$ includes $[\text{H}_2\text{O}]$ in the denominator", r"Adding $\text{NH}_4\text{Cl}$ decreases $K_b$", r"Dilution increases $[\text{OH}^-]$ and $[\text{NH}_4^+]$"],
         r"$K_b$ 仅与温度有关，不列入纯溶剂水浓度；稀释虽促进电离（$\alpha$ 增大），但体积增幅更大，故 $c(\text{OH}^-)$ 减小。",
         r"$K_b$ omits pure water concentration and stays invariant under isothermal dilution or $\text{NH}_4\text{Cl}$ addition."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_weak_elec_dilute_ka", "hc_eq_solid_in_k_expr", "hc_lechatelier_temp_dir"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（记温度唯一性）：电离常数 $K_a/K_b$ 只随温度变化（电离吸热，升温增大），与浓度或加酸碱盐无关。",
            r"第2步（排纯溶剂）：电离常数表达式分母只含弱电解质分子浓度，不计纯水 $c(\text{H}_2\text{O})$。",
            r"第3步（比 K_a 定强弱）：多元弱酸以各级 $K_a$ 对应比较酸性，遵循强酸制弱酸。",
        ),
    )


def _hc_u07_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 不同温度下溶液酸碱性唯一判据（c(H+) vs c(OH-)，非 pH=7）
    if not unseen:
        kw_exp, temp_c, ph_neu = rng.choice([(12, 100, 6), (13, 60, 6.5), (13.6, 37, 6.8)])
        s_zh = rf"在 ${temp_c}^\circ\text{{C}}$ 时，水的离子积常数 $K_w = 1.0\times 10^{{-{kw_exp}}}$。关于不同温度下溶液酸碱性唯一判据的说法，正确的是："
        s_en = rf"At ${temp_c}^\circ\text{{C}}$ where $K_w = 1.0\times 10^{{-{kw_exp}}}$, which statement on acid-base neutrality criterion is correct?"
        c_zh, c_en = rf"该温度下纯水及中性溶液的 $\text{{pH}} = {ph_neu}$，判断酸碱性的唯一判据是 $c(\text{{H}}^+)$ 与 $c(\text{{OH}}^-)$ 的相对大小", rf"Neutral solution has $\text{{pH}} = {ph_neu}$; acidity is determined solely by comparing $[\text{{H}}^+]$ vs $[\text{{OH}}^-]$"
        d_zh = [r"只要某溶液 $\text{pH} = 7$，无论在任何温度下都一定呈中性", rf"该温度下 $\text{{pH}} = {ph_neu}$ 的溶液呈酸性", r"该温度下 $c(\text{H}^+) = 10^{-7}\text{ mol/L}$ 的溶液呈中性"]
        d_en = [r"$\text{pH} = 7$ means neutral at any temperature", rf"$\text{{pH}} = {ph_neu}$ is acidic at ${temp_c}^\circ\text{{C}}$", rf"$[\text{{H}}^+]=10^{{-7}}$ is neutral at ${temp_c}^\circ\text{{C}}$"]
        ex_zh = rf"溶液呈酸、碱、中性的本质判据是 $c(\text{{H}}^+)$ 与 $c(\text{{OH}}^-)$ 的比较；${temp_c}^\circ\text{{C}}$ 时中性满足 $c(\text{{H}}^+) = c(\text{{OH}}^-) = \sqrt{{K_w}} = 10^{{-{ph_neu}}}\text{{ mol/L}}$，即 $\text{{pH}} = {ph_neu}$。该温度下 $\text{{pH}}=7$ 时 $c(\text{{OH}}^-) > c(\text{{H}}^+)$ 反而呈碱性。"
        ex_en = rf"Neutrality means $[\text{{H}}^+] = [\text{{OH}}^-] = \sqrt{{K_w}}$, giving $\text{{pH}} = {ph_neu}$ at ${temp_c}^\circ\text{{C}}$."
    else:
        kw_exp, temp_c, ph_neu = rng.choice([(12, 100, 6), (13, 60, 6.5), (12.4, 85, 6.2)])
        s_zh = rf"在 ${temp_c}^\circ\text{{C}}$ 时（$K_w = 1.0\times 10^{{-{kw_exp}}}$），测得某待测溶液的 $\text{{pH}} = 7$。依据溶液酸碱性本质判据，该溶液的酸碱性为："
        s_en = rf"At ${temp_c}^\circ\text{{C}}$ ($K_w = 1.0\times 10^{{-{kw_exp}}}$), a solution measures $\text{{pH}} = 7$. Using the fundamental neutrality criterion, it is:"
        c_zh, c_en = rf"碱性", rf"Basic (neutral $\text{{pH}}={ph_neu}$ at ${temp_c}^\circ\text{{C}}$, so $[\text{{OH}}^-] > [\text{{H}}^+]$)"
        d_zh = [r"中性", rf"酸性", r"无法比较 $c(\text{H}^+)$ 与 $c(\text{OH}^-)$ 大小"]
        d_en = [r"Neutral", r"Acidic", r"Cannot compare $[\text{H}^+]$ and $[\text{OH}^-]$"]
        ex_zh = rf"${temp_c}^\circ\text{{C}}$ 时中性溶液 $\text{{pH}} = {ph_neu}$，当 $\text{{pH}} = 7$ 时 $c(\text{{H}}^+) = 10^{{-7}} < c(\text{{OH}}^-) = 10^{{-({kw_exp}-7)}}$，故溶液显碱性。"
        ex_en = rf"At ${temp_c}^\circ\text{{C}}$, neutral $\text{{pH}}$ is ${ph_neu}$, so $\text{{pH}}=7$ implies $[\text{{OH}}^-] > [\text{{H}}^+]$ (basic)."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_kw_temp_neutral_ph7", "hc_lechatelier_temp_dir", "hc_water_ion_suppress_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（明确本质判据）：$c(\text{H}^+) > c(\text{OH}^-)$ 为酸性，相等为中性，小于为碱性。",
            r"第2步（用 Kw 算中性 pH）：中性时 $\text{pH} = -\frac{1}{2}\lg K_w$，升温 $K_w$ 增大导致中性 pH 小于 7。",
            r"第3步（排除 pH=7 误区）：绝不脱离温度直接以 $\text{pH}=7$ 作为中性标志。",
        ),
    )


def _hc_u07_t03_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 强酸强碱混合“先中和算过量 n(H+)/n(OH-) 再除以总体积算 pH”
    if not unseen:
        v1, v2, ph1, ph2, ph_ans, n_h, n_oh, ex_n, c_h, ph_rev, ph_nodiv = rng.choice([
            (60, 40, 1, 13, "1.7", "6", "4", "2", "0.02", "12.3", "2.0"),
            (60, 40, 2, 12, "2.7", "0.6", "0.4", "0.2", "0.002", "11.3", "3.0"),
            (75, 25, 1, 13, "1.3", "7.5", "2.5", "5", "0.05", "12.7", "2.0"),
        ])
        s_zh = rf"$25^\circ\text{{C}}$ 时，将 ${v1}\text{{ mL pH}}={ph1}$ 的盐酸与 ${v2}\text{{ mL pH}}={ph2}$ 的 $\text{{NaOH}}$ 溶液混合（忽略混合体积变化，已知 $\lg 2 \approx 0.3$），先中和算过量再除以总体积求混合液 $\text{{pH}}$ 为："
        s_en = rf"At $25^\circ\text{{C}}$, mix ${v1}\text{{ mL}}$ $\text{{pH}}={ph1}$ $\text{{HCl}}$ with ${v2}\text{{ mL}}$ $\text{{pH}}={ph2}$ $\text{{NaOH}}$ ($\lg 2 \approx 0.3$). Compute the resulting $\text{{pH}}$:"
        c_zh, c_en = ph_ans, ph_ans
        d_zh = ["7.0", f"{ph_rev}", f"{ph_nodiv}"]
        d_en = ["7.0", f"{ph_rev}", f"{ph_nodiv}"]
        ex_zh = rf"混合前 $n(\text{{H}}^+)={n_h}\text{{ mmol}}$，$n(\text{{OH}}^-)={n_oh}\text{{ mmol}}$；中和后过量 $n(\text{{H}}^+)={ex_n}\text{{ mmol}}$，故 $c(\text{{H}}^+)=\frac{{{ex_n}\text{{ mmol}}}}{{100\text{{ mL}}}}={c_h}\text{{ mol/L}}$，$\text{{pH}}={ph_ans}$。"
        ex_en = rf"Excess $\text{{H}}^+ = {ex_n}\text{{ mmol}}$ in $100\text{{ mL}}$ gives $[\text{{H}}^+] = {c_h}\text{{ M}}$, so $\text{{pH}} = {ph_ans}$."
    else:
        v1, v2, ph1, ph2, ph_ans, poh_ans, ex_n, c_oh = rng.choice([
            (40, 60, 2, 12, "11.3", "2.7", "0.2", r"2\times 10^{-3}"),
            (40, 60, 1, 13, "12.3", "1.7", "2.0", r"2\times 10^{-2}"),
            (25, 75, 2, 12, "11.7", "2.3", "0.5", r"5\times 10^{-3}"),
        ])
        s_zh = rf"$25^\circ\text{{C}}$ 时，将 ${v1}\text{{ mL pH}}={ph1}$ 的盐酸与 ${v2}\text{{ mL pH}}={ph2}$ 的 $\text{{NaOH}}$ 溶液混合（$\lg 2 \approx 0.3$），混合后溶液 $\text{{pH}}$ 为："
        s_en = rf"At $25^\circ\text{{C}}$, mix ${v1}\text{{ mL}}$ $\text{{pH}}={ph1}$ $\text{{HCl}}$ with ${v2}\text{{ mL}}$ $\text{{pH}}={ph2}$ $\text{{NaOH}}$ ($\lg 2 \approx 0.3$). Find the mixture $\text{{pH}}$:"
        c_zh, c_en = ph_ans, ph_ans
        d_zh = ["7.0", f"{poh_ans}", "12.0" if ph_ans != "12.0" else "13.0"]
        d_en = ["7.0", poh_ans, "12.0" if ph_ans != "12.0" else "13.0"]
        ex_zh = rf"过量 $n(\text{{OH}}^-)={ex_n}\text{{ mmol}}$，总体积 $100\text{{ mL}}$，故 $c(\text{{OH}}^-)={c_oh}\text{{ mol/L}}$，$\text{{pOH}}={poh_ans}$，$\text{{pH}}=14-{poh_ans}={ph_ans}$。"
        ex_en = rf"Excess $[\text{{OH}}^-]={c_oh}\text{{ M}}$, $\text{{pOH}}={poh_ans}$, $\text{{pH}}={ph_ans}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_ph_mix_no_neutralize", "hc_kw_temp_neutral_ph7", "hc_ph_dilute_cross_7"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（分别求物质的量）：酸求 $n(\text{H}^+)=c(\text{H}^+)V_{\text{酸}}$，碱求 $n(\text{OH}^-)=c(\text{OH}^-)V_{\text{碱}}$。",
            r"第2步（先中和求过量）：用较大值减去较小值，判定混合液呈酸性还是碱性，绝不能直接平均 pH。",
            r"第3步（除以总体积算 pH）：用过量微粒数除以总体积得浓度；若 $\text{OH}^-$ 过量先求 $c(\text{H}^+)=K_w/c(\text{OH}^-)$ 再求 pH。",
        ),
    )


def _hc_u07_t04_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #11：酸式/碱式滴定管构造差异、检漏、润洗与排气泡规范
    pool = [
        (r"在中和滴定实验中，关于酸式与碱式滴定管的构造差异、检漏、润洗与排气泡规范，下列说法正确的是：",
         r"Which operation regarding acid vs base burettes, leak check, rinsing, and bubble removal is correct?",
         r"高锰酸钾等强氧化性溶液必须用酸式滴定管；碱式滴定管排气泡时将橡胶管向上弯曲并轻挤玻璃珠", r"Strong oxidants like $\text{KMnO}_4$ use acid burettes; remove bubbles from base burette by bending tubing upward and squeezing the glass bead",
         [r"用 $\text{NaOH}$ 标准液润洗碱式滴定管后，还需用同浓度标准液润洗锥形瓶", r"酸性 $\text{KMnO}_4$ 溶液可用带橡胶管的碱式滴定管盛装", r"酸式滴定管玻璃活塞涂凡士林越多越能防漏，检漏时只需检查一次正立状态"],
         [r"Rinse conical flask with standard NaOH after rinsing burette", r"Acidic $\text{KMnO}_4$ can be placed in a base burette", r"Grease stopcock heavily and inspect only once"],
         r"强氧化剂（$\text{KMnO}_4$、$\text{Br}_2$ 水）和酸性溶液会腐蚀橡胶管故必用酸式滴定管；碱式滴定管尖嘴向上弯曲挤珠排气泡；锥形瓶严禁润洗。",
         r"Acidic/oxidizing solutions corrode rubber tubing; bend base burette upward to expel tip bubbles."),
        (r"下列关于酸式/碱式滴定管装液及锥形瓶、指示剂选择与洗涤的操作，完全规范的是：",
         r"Which procedure for burette choice, flask rinsing, and indicator selection is completely standard?",
         r"盛装 $\text{Na}_2\text{CO}_3$ 碱性溶液应选用碱式滴定管；锥形瓶只能用蒸馏水洗净而不能用待测液润洗", r"Use a base burette for $\text{Na}_2\text{CO}_3$; wash the conical flask only with distilled water, never analyte",
         [r"盛装溴水或稀硝酸均应选用碱式滴定管以防止玻璃腐蚀", r"滴定前锥形瓶内留有少量蒸馏水会使待测液溶质减少而产生误差", r"向酸式滴定管中排气泡时直接倒置打开活塞放气即可"],
         [r"Use base burettes for bromine water or dilute $\text{HNO}_3$", r"Residual water in the conical flask decreases analyte moles", r"Invert the acid burette to purge tip bubbles"],
         r"碱性溶液（$\text{NaOH}、\text{Na}_2\text{CO}_3$）会粘连玻璃活塞故用碱式滴定管；锥形瓶留水不改变溶质物质的量，故无需烘干也不得润洗。",
         r"Basic solutions use base burettes to prevent stopcock seizing; residual water in the flask leaves analyte moles intact."),
        (r"用酸式滴定管进行强氧化剂（或酸）溶液滴定时，下列排气泡与读数规范正确的是：",
         r"Which procedure for purging bubbles and reading an acid burette is correct?",
         r"将活塞快速旋转放液，利用液流冲出尖嘴气泡；读数时视线与凹液面最低处相平，读至小数点后两位", r"Open the stopcock briefly to flush out tip bubbles; read bottom of meniscus at eye level to 0.01 mL",
         [r"滴定管 0 刻度线在最下端，精确度为 $0.1\text{ mL}$", r"读数时为了清晰可将滴定管从铁架台取下倾斜观察", r"滴定过程中左手控制滴定管活塞、右手摇瓶的同时眼睛死盯滴定管液面刻度"],
         [r"Zero mark is at the bottom with 0.1 mL precision", r"Tilt the burette off the stand to read", r"Watch the burette meniscus continuously instead of the flask color"],
         r"酸式滴定管 0 刻度在上，最小分度 $0.1\text{ mL}$ 故估读至 $0.01\text{ mL}$；滴定时眼睛注视锥形瓶内颜色变化而非管内液面。",
         r"Burettes have zero at the top, are read to 0.01 mL vertically, and eyes watch the flask color during titration."),
    ] if not unseen else [
        (r"关于酸碱滴定前滴定管检漏、水洗、润洗与装液排气泡的规范操作顺序，正确的是：",
         r"Which sequence of leak checking, washing, rinsing, and bubble removal for a burette is correct?",
         r"检漏 $\to$ 蒸馏水洗涤 $\to$ 待装液润洗 2–3 次 $\to$ 装液排气泡调零刻度", r"Leak test $\to$ deionized water wash $\to$ rinse 2-3 times with titrant $\to$ fill, purge bubbles, zero",
         [r"蒸馏水洗涤 $\to$ 检漏 $\to$ 装液后用标准液润洗", r"检漏 $\to$ 直接用标准液润洗 $\to$ 不必排尖嘴气泡即可读初始刻度", r"酸式滴定管使用前未用标准液润洗直接装液，对滴定结果无影响"],
         [r"Wash $\to$ leak test $\to$ rinse after filling", r"Leave tip bubbles unpurged before initial reading", r"Skipping titrant rinse causes zero error"],
         r"滴定管规范操作流程为：先查漏（检漏）$\to$ 水洗 $\to$ 用待装液润洗 2–3 次（防稀释）$\to$ 装液排尽尖嘴气泡并使液面调至零刻度或以下。",
         r"Check leaks first, wash with water, rinse with titrant to avoid dilution, then purge tip air bubbles."),
        (r"检验酸式滴定管是否漏水（检漏）及玻璃活塞涂凡士林的正确规范操作是：",
         r"How should you properly leak-test an acid burette and grease its glass stopcock?",
         r"关闭活塞装水直立观察 2 min 不渗漏，将活塞旋转 $180^\circ$ 后再直立观察 2 min 仍不渗漏", r"Fill with water and check 2 min upright, rotate stopcock $180^\circ$ and recheck 2 min upright",
         [r"只在活塞小孔内部大量涂满凡士林以防漏水", r"检漏合格后直接倒入 $\text{NaOH}$ 标准溶液进行碱液滴定", r"若水洗后未用标准液润洗直接装液，可用多次读数抵消误差"],
         [r"Pack stopcock bore thickly with grease", r"Fill checked acid burette with standard NaOH", r"Multiple readings cancel omitting the titrant rinse"],
         r"检漏须正立及旋转活塞 $180^\circ$ 两次静置确认不漏；涂凡士林应薄而均匀并避开小孔；酸式管严禁长时间盛放强碱液。",
         r"Test upright both before and after a $180^\circ$ stopcock turn; never pack the stopcock bore with grease."),
        (r"在用标准盐酸滴定未知 $\text{NaOH}$ 溶液（酚酞作指示剂）的实验准备阶段，符合滴定管构造与润洗规范的是：",
         r"Preparing to titrate unknown $\text{NaOH}$ with standard $\text{HCl}$ (phenolphthalein), which burette and rinsing setup is right?",
         r"酸式滴定管用标准 $\text{HCl}$ 润洗后装入 $\text{HCl}$；移取待测 $\text{NaOH}$ 用碱式滴定管，锥形瓶仅水洗", r"Rinse acid burette with $\text{HCl}$, base burette with $\text{NaOH}$ analyte, and wash conical flask with water only",
         [r"用酸式滴定管移取 $\text{NaOH}$ 待测液，用碱式滴定管盛装 $\text{HCl}$ 标准液", r"酸式滴定管装好 $\text{HCl}$ 后再用蒸馏水润洗一次尖嘴", r"将锥形瓶用待测 $\text{NaOH}$ 润洗后再加入 $25.00\text{ mL}$ 待测液"],
         [r"Put $\text{NaOH}$ in acid burette and $\text{HCl}$ in base burette", r"Rinse filled acid burette tip with water", r"Rinse conical flask with $\text{NaOH}$ analyte"],
         r"酸用酸管、碱用碱管；盛装溶液的两支滴定管必须用对应待装液润洗，而锥形瓶只能蒸馏水洗净。",
         r"Acid goes in acid burette, base in base burette; rinse burettes with their solutions and flask with water only."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_titration_indicator_err", "hc_volumetric_flask_err", "hc_titration_vol_dir_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（区分酸碱管）：酸式管用玻璃活塞（装酸、强氧化剂），碱式管用橡胶管+玻璃珠（装碱液）。",
            r"第2步（严守润洗规则）：滴定管必用待装液润洗；锥形瓶只能水洗，严禁用待测液润洗。",
            r"第3步（彻底排气泡）：排尽尖嘴处空气泡后再读取初始体积刻度，确保读数真实。",
        ),
    )


def _hc_u07_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #11：润洗不当、尖嘴气泡、锥形瓶润洗与终点过滴对 c_待 误差判定
    pool = [
        (r"用已知浓度的盐酸标准液滴定未知浓度的 $\text{NaOH}$ 待测液（$c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$）。若滴定前酸式滴定管尖嘴有气泡而滴定终点后气泡消失，对测得 $c_{\text{待}}$ 的误差判定是：",
         r"Titrating unknown $\text{NaOH}$ with standard $\text{HCl}$ ($c_x = c_s V_s / V_x$): if an air bubble in the burette tip disappears during titration, what is the error in $c_x$?",
         r"偏高", r"Too high (overestimated)",
         [r"偏低", r"无影响", r"无法确定误差方向"],
         [r"Too low", r"No effect", r"Indeterminate"],
         r"气泡在滴定过程中逸出占据了体积，使读取的标准液体积 $V_{\text{标}} = V_{\text{终}} - V_{\text{初}}$ 虚大，由 $c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$ 可知结果偏高。",
         r"The escaped bubble inflates the apparent volume $V_s$ consumed, causing $c_x$ to be overestimated."),
        (r"用标准盐酸滴定未知浓度 $\text{NaOH}$ 溶液（$c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$），若盛装待测液前锥形瓶先用蒸馏水洗净并用待测 $\text{NaOH}$ 溶液润洗，则测得 $c_{\text{待}}$ 的结果：",
         r"When titrating $\text{NaOH}$ with standard $\text{HCl}$, if the conical flask is rinsed with the analyte $\text{NaOH}$ before transfer, the measured $c_x$ will be:",
         r"偏高", r"Too high (overestimated)",
         [r"偏低", r"无影响", r"偏高或偏低取决于所选指示剂"],
         [r"Too low", r"No effect", r"Depends on indicator"],
         r"锥形瓶内壁残留的待测液增加了实际被滴定的 $\text{NaOH}$ 物质的量，消耗更多标准液使 $V_{\text{标}}$ 偏大，从而测得 $c_{\text{待}}$ 偏高。",
         r"Extra analyte clinging to the rinsed flask consumes more standard HCl ($V_s$ increases), overestimating $c_x$."),
        (r"用标准盐酸滴定未知 $\text{NaOH}$ 溶液时，若滴定前平视读数，滴定终点时俯视滴定管液面读数（0 刻度在上方），对测定结果 $c_{\text{待}}$ 的误差判定是：",
         r"Reading initial volume at eye level and final volume from above (zero mark at top), the measured $c_x$ is:",
         r"偏低", r"Too low (underestimated)",
         [r"偏高", r"无影响", r"偏低或偏高无法判断"],
         [r"Too high", r"No effect", r"Indeterminate"],
         r"滴定管 0 刻度在上，终点俯视使终读数 $V_{\text{终}}$ 偏小，故读取消耗体积 $V_{\text{标}}=V_{\text{终}}-V_{\text{初}}$ 偏小，导致 $c_{\text{待}}$ 偏低。",
         r"Because burette 0 is at the top, looking down under-reads $V_{\text{final}}$, making $V_s$ and thus $c_x$ too low."),
    ] if not unseen else [
        (r"用标准 $\text{NaOH}$ 溶液滴定未知浓度的稀醋酸，下列错误操作中会使测定结果 $c_{\text{待}}$ 偏低的是：",
         r"When titrating acetic acid with standard $\text{NaOH}$, which error causes the measured $c_{\text{acid}}$ to be too low?",
         r"滴定前仰视碱式滴定管读数、滴定终点时俯视读数", r"Reading initial volume from below and final volume from above",
         [r"未用标准 $\text{NaOH}$ 溶液润洗碱式滴定管", r"盛装待测醋酸前先用待测醋酸润洗锥形瓶", r"选用甲基橙作指示剂并滴至溶液由红色变橙色"],
         [r"Did not rinse burette with standard NaOH", r"Rinsed conical flask with acetic acid", r"Over-titrated past endpoint"],
         r"仰视初读偏大、俯视终读偏小，导致差值 $V_{\text{标}} = V_{\text{终}} - V_{\text{初}}$ 偏小，因而测得 $c_{\text{待}}$ 偏低；不润洗滴定管或润洗锥形瓶均会使 $V_{\text{标}}$ 偏大而偏高。",
         r"Initial reading too high minus final reading too low shrinks $V_s$, making $c_x$ too low."),
        (r"用标准 $\text{NaOH}$ 溶液滴定未知浓度的稀盐酸时，下列操作中对所测盐酸浓度 $c_{\text{待}}$ 无影响的是：",
         r"When titrating unknown $\text{HCl}$ with standard $\text{NaOH}$, which operation has no effect on measured $c_{\text{HCl}}$?",
         r"移取待测液前，锥形瓶用蒸馏水洗净后未烘干即直接加入 $25.00\text{ mL}$ 待测液", r"Adding $25.00\text{ mL}$ analyte to a water-rinsed, still-wet conical flask",
         [r"酸式滴定管未用待测盐酸润洗", r"碱式滴定管水洗后未用标准 $\text{NaOH}$ 润洗", r"滴定过程中剧烈振荡锥形瓶时部分液体溅出瓶外"],
         [r"Did not rinse analyte pipette/burette with HCl", r"Did not rinse standard burette with NaOH", r"Splashed analyte liquid out during swirling"],
         r"锥形瓶中的少量蒸馏水不改变所移取待测 $\text{HCl}$ 的总物质的量 $n(\text{HCl})$，因此消耗标准液 $V_{\text{标}}$ 不变，对结果无影响。",
         r"Residual pure water in the conical flask leaves the moles of $\text{HCl}$ unchanged, so $V_s$ and $c_x$ are unaffected."),
        (r"用已知浓度 $\text{HCl}$ 滴定未知 $\text{NaOH}$ 溶液时，若碱式滴定管（盛标准液或待测液）未用对应溶液润洗或滴定过头，判断导致测定 $c_{\text{待}}$ 偏高的组合是：",
         r"In acid-base titration, which error combination causes the measured unknown concentration $c_x$ to be too high?",
         r"盛标准液的滴定管水洗后未用标准液润洗，且终点时滴定管尖嘴悬有一滴液体未滴下", r"Standard burette unrinsed with titrant, and a drop remains hanging at tip at endpoint",
         [r"盛待测液的锥形瓶水洗后未烘干直接使用", r"滴定前仰视标准液初始读数，终点时平视读数", r"锥形瓶中待测液振荡时溅出几滴"],
         [r"Wet conical flask after water rinse", r"Initial reading from below, final reading at eye level", r"Splashed several drops of analyte out"],
         r"未用标准液润洗导致标准液被稀释（消耗 $V_{\text{标}}$ 偏大），尖嘴悬液未入瓶却已计入读数（$V_{\text{标}}$ 偏大），均使 $c_{\text{待}}$ 偏高。",
         r"Diluted standard titrant and uncounted hanging drop both inflate $V_s$, overestimating $c_x$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_titration_vol_dir_err", "hc_titration_indicator_err", "hc_volumetric_flask_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（列定标公式）：写出 $c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$，全部误差最终归结为 $V_{\text{标}}$ 偏大还是偏小。",
            r"第2步（判刻度走势）：滴定管 0 刻度在上方，俯视读数偏小、仰视读数偏大。",
            r"第3步（定误差方向）：一切使 $V_{\text{标}}$ 增大的操作（未润洗管、润洗锥形瓶、气泡消失）均导致 $c_{\text{待}}$ 偏高。",
        ),
    )


def _hc_u07_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 一般盐单水解与多元弱酸根分步水解离子方程式规范书写（用 ⇌ 禁 ↑/↓）
    pool = [
        (r"规范书写碳酸钠（$\text{Na}_2\text{CO}_3$）水溶液第一步水解的离子方程式，正确的是：",
         r"Write the first-step hydrolysis ionic equation for aqueous $\text{Na}_2\text{CO}_3$:",
         r"$\text{CO}_3^{2-} + \text{H}_2\text{O} \rightleftharpoons \text{HCO}_3^- + \text{OH}^-$", r"$\text{CO}_3^{2-} + \text{H}_2\text{O} \rightleftharpoons \text{HCO}_3^- + \text{OH}^-$",
         [r"$\text{CO}_3^{2-} + 2\text{H}_2\text{O} \rightleftharpoons \text{H}_2\text{CO}_3 + 2\text{OH}^-$", r"$\text{CO}_3^{2-} + \text{H}_2\text{O} = \text{HCO}_3^- + \text{OH}^-$", r"$\text{CO}_3^{2-} + 2\text{H}_2\text{O} = \text{CO}_2\uparrow + \text{H}_2\text{O} + 2\text{OH}^-$"],
         [r"$\text{CO}_3^{2-} + 2\text{H}_2\text{O} \rightleftharpoons \text{H}_2\text{CO}_3 + 2\text{OH}^-$", r"$\text{CO}_3^{2-} + \text{H}_2\text{O} = \text{HCO}_3^- + \text{OH}^-$", r"Includes $\text{CO}_2\uparrow$ gas arrow"],
         r"一般盐水解程度很微弱，必须用可逆符号 $\rightleftharpoons$ 且禁标 $\uparrow/\downarrow$；多元弱酸根分步水解以第一步为主，不能合并一步写出。",
         r"Salt hydrolysis is weak and reversible ($\rightleftharpoons$), proceeds stepwise ($\text{CO}_3^{2-} \to \text{HCO}_3^-$ first), and omits gas/precipitate arrows."),
        (r"规范书写硫化钠（$\text{Na}_2\text{S}$）水溶液以第一步为主的水解离子方程式，正确的是：",
         r"Write the primary first-step hydrolysis ionic equation for aqueous $\text{Na}_2\text{S}$:",
         r"$\text{S}^{2-} + \text{H}_2\text{O} \rightleftharpoons \text{HS}^- + \text{OH}^-$", r"$\text{S}^{2-} + \text{H}_2\text{O} \rightleftharpoons \text{HS}^- + \text{OH}^-$",
         [r"$\text{S}^{2-} + 2\text{H}_2\text{O} \rightleftharpoons \text{H}_2\text{S}\uparrow + 2\text{OH}^-$", r"$\text{S}^{2-} + \text{H}_2\text{O} = \text{HS}^- + \text{OH}^-$", r"$\text{S}^{2-} + 2\text{H}_2\text{O} = \text{H}_2\text{S} + 2\text{OH}^-$"],
         [r"Includes $\text{H}_2\text{S}\uparrow$ and combines two steps", r"Uses $=$ instead of $\rightleftharpoons$", r"One-step complete hydrolysis"],
         r"$\text{S}^{2-}$ 为二元弱酸根，分步水解以第一步 $\text{S}^{2-}+\text{H}_2\text{O} \rightleftharpoons \text{HS}^-+\text{OH}^-$ 为主，且必须写可逆符号。",
         r"$\text{S}^{2-}$ hydrolyzes stepwise; the first step dominates and must use $\rightleftharpoons$ without $\uparrow$."),
        (r"下列关于$\text{NaHCO}_3$ 溶液中 $\text{HCO}_3^-$ 水解离子方程式的规范书写，正确的是：",
         r"Which is the properly written hydrolysis ionic equation of $\text{HCO}_3^-$ in aqueous $\text{NaHCO}_3$?",
         r"$\text{HCO}_3^- + \text{H}_2\text{O} \rightleftharpoons \text{H}_2\text{CO}_3 + \text{OH}^-$", r"$\text{HCO}_3^- + \text{H}_2\text{O} \rightleftharpoons \text{H}_2\text{CO}_3 + \text{OH}^-$",
         [r"$\text{HCO}_3^- + \text{H}_2\text{O} \rightleftharpoons \text{CO}_2\uparrow + \text{H}_2\text{O} + \text{OH}^-$", r"$\text{HCO}_3^- + \text{H}_2\text{O} \rightleftharpoons \text{CO}_3^{2-} + \text{H}_3\text{O}^+$", r"$\text{HCO}_3^- + \text{H}_2\text{O} = \text{H}_2\text{CO}_3 + \text{OH}^-$"],
         [r"Writes $\text{CO}_2\uparrow$ in single-salt hydrolysis", r"Mistakes ionization ($\text{CO}_3^{2-}$) for hydrolysis", r"Uses $=$ instead of $\rightleftharpoons$"],
         r"$\text{HCO}_3^-$ 水解是结合水电离出的 $\text{H}^+$ 生成弱酸 $\text{H}_2\text{CO}_3$ 与 $\text{OH}^-$，用 $\rightleftharpoons$ 且不拆为 $\text{CO}_2\uparrow$。",
         r"$\text{HCO}_3^-$ accepts $\text{H}^+$ from water reversibly ($\rightleftharpoons$) to form $\text{H}_2\text{CO}_3$ and $\text{OH}^-$."),
    ] if not unseen else [
        (r"规范书写常温下 $\text{FeCl}_3$ 稀溶液水解及 $\text{NH}_4\text{Cl}$ 稀溶液水解的离子方程式，下列正确的是：",
         r"Which hydrolysis ionic equation for dilute $\text{FeCl}_3$ or $\text{NH}_4\text{Cl}$ follows reversible arrow rules?",
         r"$\text{Fe}^{3+} + 3\text{H}_2\text{O} \rightleftharpoons \text{Fe(OH)}_3 + 3\text{H}^+$（或 $\text{NH}_4^+ + \text{H}_2\text{O} \rightleftharpoons \text{NH}_3\cdot\text{H}_2\text{O} + \text{H}^+$）", r"$\text{Fe}^{3+} + 3\text{H}_2\text{O} \rightleftharpoons \text{Fe(OH)}_3 + 3\text{H}^+$",
         [r"$\text{Fe}^{3+} + 3\text{H}_2\text{O} \rightleftharpoons \text{Fe(OH)}_3\downarrow + 3\text{H}^+$", r"$\text{NH}_4^+ + \text{H}_2\text{O} \rightleftharpoons \text{NH}_3\uparrow + \text{H}_3\text{O}^+$", r"$\text{NH}_4^+ + \text{H}_2\text{O} = \text{NH}_3\cdot\text{H}_2\text{O} + \text{H}^+$"],
         [r"Includes $\downarrow$ on $\text{Fe(OH)}_3$", r"Includes $\text{NH}_3\uparrow$ gas arrow", r"Uses $=$ instead of $\rightleftharpoons$"],
         r"单盐水解微弱，产物 $\text{Fe(OH)}_3$（胶体态）、$\text{NH}_3\cdot\text{H}_2\text{O}$ 不达沉淀或逸出程度，因此必须用 $\rightleftharpoons$ 且严禁标注 $\uparrow$ 或 $\downarrow$。",
         r"Ordinary single-salt hydrolysis uses $\rightleftharpoons$ without $\uparrow$ or $\downarrow$ arrows."),
        (r"常温下在 $\text{CH}_3\text{COONa}$ 与 $\text{CuSO}_4$ 稀溶液中发生单水解反应，下列水解离子方程式规范书写完全正确的是：",
         r"Which single-salt hydrolysis ionic equation for dilute $\text{CH}_3\text{COONa}$ or $\text{CuSO}_4$ is properly written?",
         r"$\text{Cu}^{2+} + 2\text{H}_2\text{O} \rightleftharpoons \text{Cu(OH)}_2 + 2\text{H}^+$", r"$\text{Cu}^{2+} + 2\text{H}_2\text{O} \rightleftharpoons \text{Cu(OH)}_2 + 2\text{H}^+$",
         [r"$\text{Cu}^{2+} + 2\text{H}_2\text{O} \rightleftharpoons \text{Cu(OH)}_2\downarrow + 2\text{H}^+$", r"$\text{CH}_3\text{COO}^- + \text{H}_2\text{O} = \text{CH}_3\text{COOH} + \text{OH}^-$", r"$\text{Cu}^{2+} + \text{H}_2\text{O} \rightleftharpoons \text{Cu(OH)}^+ + \text{H}^+$"],
         [r"Marks $\text{Cu(OH)}_2\downarrow$ arrow", r"Uses $=$ instead of $\rightleftharpoons$ for acetate", r"Writes stepwise hydrolysis for $\text{Cu}^{2+}$"],
         r"中学阶段多元弱碱阳离子（$\text{Cu}^{2+}、\text{Fe}^{3+}、\text{Al}^{3+}$）单水解一般一步写完，且必须使用可逆号 $\rightleftharpoons$ 并禁止加 $\downarrow$。",
         r"Multivalent weak-base cations write hydrolysis in one reversible ($\rightleftharpoons$) step without a precipitate arrow."),
        (r"对比单盐微弱水解与彻底双水解离子方程式的书写差异，下列完全符合规范的是：",
         r"Comparing weak single-salt hydrolysis vs complete double hydrolysis, which ionic equation obeys convention?",
         r"$\text{Al}^{3+} + 3\text{HCO}_3^- = \text{Al(OH)}_3\downarrow + 3\text{CO}_2\uparrow$", r"$\text{Al}^{3+} + 3\text{HCO}_3^- = \text{Al(OH)}_3\downarrow + 3\text{CO}_2\uparrow$",
         [r"$\text{Al}^{3+} + 3\text{H}_2\text{O} = \text{Al(OH)}_3\downarrow + 3\text{H}^+$", r"$\text{CO}_3^{2-} + 2\text{H}_2\text{O} \rightleftharpoons \text{H}_2\text{CO}_3 + 2\text{OH}^-$", r"$\text{Fe}^{3+} + 3\text{H}_2\text{O} \rightleftharpoons \text{Fe(OH)}_3\downarrow + 3\text{H}^+$"],
         [r"Single hydrolysis of $\text{Al}^{3+}$ uses $=$ and $\downarrow$", r"One-step hydrolysis of $\text{CO}_3^{2-}$", r"Marks $\downarrow$ on single hydrolysis of $\text{Fe}^{3+}$"],
         r"互相促进的彻底双水解用 $=$ 且标出 $\uparrow/\downarrow$；而普通单盐水解必须用 $\rightleftharpoons$ 且禁标 $\uparrow/\downarrow$。",
         r"Complete mutual double hydrolysis uses $=$ with $\uparrow/\downarrow$, unlike weak single-salt hydrolysis ($\rightleftharpoons$, no arrows)."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_hydrolysis_eq_arrow_err", "hc_weak_electrolyte_split", "hc_charge_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（分步不合并）：多元弱酸根水解分步书写（以第一步为主），多元弱碱阳离子一步写出。",
            r"第2步（可逆禁箭头）：单水解程度极小，一律使用可逆号 $\rightleftharpoons$，严禁标注 $\uparrow$ 或 $\downarrow$（双水解彻底反应除外）。",
            r"第3步（双守恒复核）：核对两边原子个数与电荷代数和完全相等。",
        ),
    )


def _hc_u07_t07_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #12：盐类水解应用
    pool = [
        (r"结合盐类水解应用原理，解释实验室配制 $\text{FeCl}_3$ 溶液防浑浊与泡沫灭火器迅速喷出 $\text{CO}_2$ 泡沫的原理，正确的是：",
         r"Which explanation for salt hydrolysis applications ($\text{FeCl}_3$ preparation and foam fire extinguisher) is correct?",
         r"配制 $\text{FeCl}_3$ 时先溶于浓盐酸再稀释以增大 $c(\text{H}^+)$ 抑制水解；泡沫灭火器利用 $\text{Al}^{3+}$ 与 $\text{HCO}_3^-$ 发生彻底双水解", r"Dissolve $\text{FeCl}_3$ in conc. HCl to suppress hydrolysis; foam extinguisher uses complete double hydrolysis of $\text{Al}^{3+}$ and $\text{HCO}_3^-$",
         [r"将 $\text{FeCl}_3$ 固体溶于沸水中再加少量 $\text{NaOH}$ 抑制水解", r"泡沫灭火器内筒装 $\text{Na}_2\text{CO}_3$ 溶液比装 $\text{NaHCO}_3$ 溶液产气更快", r"热纯碱去油污是因为高温降低了 $\text{CO}_3^{2-}$ 的水解常数 $K_h$"],
         [r"Dissolve $\text{FeCl}_3$ in boiling water and add NaOH", r"$\text{Na}_2\text{CO}_3$ produces $\text{CO}_2$ faster than $\text{NaHCO}_3$ with $\text{Al}^{3+}$", r"Hot $\text{Na}_2\text{CO}_3$ decreases $K_h$"],
         r"水解吸热，加热会促进而非抑制水解；$\text{Al}^{3+}$ 与 $\text{HCO}_3^-$ 发生双水解直接一步生成 $\text{CO}_2\uparrow$（比需先转化为 $\text{HCO}_3^-$ 的 $\text{CO}_3^{2-}$ 更快）；浓盐酸提供 $\text{H}^+$ 抑制 $\text{Fe}^{3+}$ 水解。",
         r"Added $\text{HCl}$ suppresses $\text{Fe}^{3+}$ hydrolysis; $\text{Al}^{3+} + 3\text{HCO}_3^- = \text{Al(OH)}_3\downarrow + 3\text{CO}_2\uparrow$ gives rapid foam."),
        (r"以下关于生产生活中盐类水解应用（除锈、净水、配液、蒸干）的做法与原理解释正确的是：",
         r"Which salt hydrolysis application (rust removal, water purification, preparation, evaporation) is explained accurately?",
         r"用浓 $\text{NH}_4\text{Cl}$ 溶液除铁锈利用 $\text{NH}_4^+$ 水解显酸性溶解 $\text{Fe}_2\text{O}_3$；加热纯碱去油污利用升温促进 $\text{CO}_3^{2-}$ 水解碱性增强", r"$\text{NH}_4\text{Cl}$ hydrolyzes acidically to dissolve rust; heating $\text{Na}_2\text{CO}_3$ boosts hydrolysis and alkalinity",
         [r"配制 $\text{Na}_2\text{S}$ 溶液时加入少量稀盐酸抑制 $\text{S}^{2-}$ 水解", r"将 $\text{AlCl}_3$ 溶液在空气中直接加热蒸干即可制得无水 $\text{AlCl}_3$", r"明矾净水能有效杀灭水中的病毒并同时淡化海水"],
         [r"Add HCl to suppress $\text{S}^{2-}$ hydrolysis in $\text{Na}_2\text{S}$", r"Evaporate $\text{AlCl}_3$ in air for anhydrous $\text{AlCl}_3$", r"Alum disinfects bacteria and desalinates seawater"],
         r"$\text{NH}_4^++\text{H}_2\text{O}\rightleftharpoons\text{NH}_3\cdot\text{H}_2\text{O}+\text{H}^+$ 显酸性可溶铁锈；配 $\text{Na}_2\text{S}$ 应加 $\text{NaOH}$（加酸放 $\text{H}_2\text{S}$）；$\text{AlCl}_3$ 蒸干会水解得 $\text{Al(OH)}_3$。",
         r"Acidic $\text{NH}_4^+$ hydrolysis dissolves oxide rust; hot carbonate enhances saponification via endothermic hydrolysis."),
        (r"为除去酸性 $\text{MgCl}_2$ 溶液中混有的少量 $\text{FeCl}_3$ 杂质，利用盐类水解应用调节 $\text{pH}$ 且不引入新杂质，最佳方案是：",
         r"Using salt hydrolysis control, how can trace $\text{Fe}^{3+}$ be removed from acidic $\text{MgCl}_2$ without introducing foreign ions?",
         r"加入足量 $\text{MgO}$、$\text{Mg(OH)}_2$ 或 $\text{MgCO}_3$ 消耗 $\text{H}^+$，促使 $\text{Fe}^{3+}$ 水解平衡正移生成 $\text{Fe(OH)}_3$ 沉淀后过滤", r"Add $\text{MgO}$, $\text{Mg(OH)}_2$, or $\text{MgCO}_3$ to consume $\text{H}^+$, driving $\text{Fe}^{3+}$ hydrolysis to $\text{Fe(OH)}_3\downarrow$",
         [r"直接加入足量 $\text{NaOH}$ 溶液使 $\text{Fe}^{3+}$ 沉淀", r"向溶液中通入氨水至中性后过滤", r"将混合溶液直接加热蒸干并灼烧再加水溶解"],
         [r"Add excess NaOH directly", r"Add aqueous $\text{NH}_3$ until neutral", r"Evaporate and ignite to dryness"],
         r"$\text{MgO}$ 等难溶镁化合物只消耗促进 $\text{Fe}^{3+}$ 水解的 $\text{H}^+$ 使 $\text{Fe(OH)}_3$ 沉淀，且不引入 $\text{Na}^+/\text{NH}_4^+$ 杂质。",
         r"Adding $\text{MgO}$/$\text{MgCO}_3$ consumes $\text{H}^+$ to precipitate $\text{Fe(OH)}_3$ while introducing only native $\text{Mg}^{2+}$."),
    ] if not unseen else [
        (r"下列生产或生活中的盐类水解应用，解释错误的是（即找出不合理的说法）：",
         r"Which statement explaining salt hydrolysis in practice is incorrect?",
         r"把 $\text{FeCl}_3$ 溶液直接加热蒸干并灼烧，可获得纯净的无水 $\text{FeCl}_3$ 晶体", r"Evaporating and igniting aqueous $\text{FeCl}_3$ directly in air yields pure anhydrous $\text{FeCl}_3$",
         [r"热的纯碱溶液去油污能力强，因升温促进 $\text{CO}_3^{2-}$ 水解使碱性增强", r"明矾 $[\text{KAl(SO}_4)_2\cdot 12\text{H}_2\text{O}]$ 净水是利用 $\text{Al}^{3+}$ 水解生成 $\text{Al(OH)}_3$ 胶体吸附悬浮物", r"草木灰不能与铵态氮肥混用，因 $\text{CO}_3^{2-}$ 显碱性与 $\text{NH}_4^+$ 促进氨气挥发造成肥效损失"],
         [r"Hot soda ash boosts hydrolysis and alkalinity to remove grease", r"Alum hydrolyzes to $\text{Al(OH)}_3$ colloid for adsorption", r"Potash should not mix with ammonium fertilizers"],
         r"加热促进 $\text{FeCl}_3$ 水解且生成的 $\text{HCl}$ 挥发，蒸干得 $\text{Fe(OH)}_3$，灼烧后最终得到 $\text{Fe}_2\text{O}_3$ 而非无水 $\text{FeCl}_3$。",
         r"Heating $\text{FeCl}_3$ solution volatilizes HCl and hydrolyzes $\text{Fe}^{3+}$, yielding $\text{Fe}_2\text{O}_3$ on ignition."),
        (r"关于下列盐溶液加热蒸干灼烧产物的盐类水解应用判断，错误的是（找出不正确项）：",
         r"Which prediction about evaporating and igniting salt solutions via hydrolysis is incorrect?",
         r"将 $\text{CuSO}_4$ 溶液加热蒸干并低温结晶，最终只能得到黑色 $\text{CuO}$ 而无法得到含水硫酸铜或无水硫酸铜", r"Evaporating $\text{CuSO}_4$ solution decomposes completely to black $\text{CuO}$ due to hydrolysis",
         [r"将 $\text{AlCl}_3$ 溶液在干燥 $\text{HCl}$ 气流中加热蒸干，可抑制水解制得无水 $\text{AlCl}_3$", r"将 $\text{Na}_2\text{SO}_3$ 溶液在空气中加热蒸干易被氧化生成 $\text{Na}_2\text{SO}_4$", r"将 $\text{FeCl}_3$ 溶液直接蒸干灼烧最终得到红棕色 $\text{Fe}_2\text{O}_3$"],
         [r"$\text{AlCl}_3$ dried in HCl stream gives anhydrous $\text{AlCl}_3$", r"$\text{Na}_2\text{SO}_3$ oxidizes to $\text{Na}_2\text{SO}_4$ when heated in air", r"$\text{FeCl}_3$ evaporated in air ignites to $\text{Fe}_2\text{O}_3$"],
         r"$\text{H}_2\text{SO}_4$ 为高沸点难挥发性酸，故 $\text{CuSO}_4$ 溶液水解产生的酸不挥发，蒸干仍得硫酸铜而非氧化铜。",
         r"Because $\text{H}_2\text{SO}_4$ is non-volatile, evaporating $\text{CuSO}_4$ returns $\text{CuSO}_4$ rather than CuO."),
        (r"在下列利用盐类水解调控溶液或化肥施用的判断中，存在科学错误（不正确）的是：",
         r"Which judgment regarding salt hydrolysis in reagent storage or fertilizers is incorrect?",
         r"过磷酸钙 $[\text{Ca(H}_2\text{PO}_4)_2]$ 或铵态氮肥可与草木灰（$\text{K}_2\text{CO}_3$）混合施用以同时补充氮磷钾肥效", r"Ammonium fertilizers can be mixed directly with alkaline wood ash ($\text{K}_2\text{CO}_3$) to combine N and K nutrition",
         [r"盛装 $\text{Na}_2\text{CO}_3$ 溶液的试剂瓶不能用磨口玻璃塞而应配橡胶塞", r"向沸水中逐滴加入饱和 $\text{FeCl}_3$ 溶液并继续煮沸至红褐色，可制得 $\text{Fe(OH)}_3$ 胶体", r"实验室配制 $\text{SnCl}_2$ 溶液常加稀盐酸并放锡粒，分别用于抑制水解与防止 $\text{Sn}^{2+}$ 氧化"],
         [r"Store $\text{Na}_2\text{CO}_3$ with a rubber stopper instead of a glass stopper", r"Drop saturated $\text{FeCl}_3$ into boiling water for $\text{Fe(OH)}_3$ colloid", r"$\text{SnCl}_2$ solution needs HCl and Sn metal"],
         r"草木灰水解呈较强碱性（$\text{CO}_3^{2-}+\text{H}_2\text{O}\rightleftharpoons\text{HCO}_3^-+\text{OH}^-$），会与 $\text{NH}_4^+$ 反应逸出 $\text{NH}_3$ 降低氮肥肥效，也会使水溶性磷转化为难溶磷酸钙。",
         r"Alkaline $\text{K}_2\text{CO}_3$ drives $\text{NH}_3$ volatilization from ammonium salts and precipitates soluble phosphate."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_hydrolysis_eq_arrow_err", "hc_lechatelier_temp_dir", "hc_anhydrous_hydrolysis_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（利用升温促水解）：水解反应皆吸热（$\Delta H > 0$），升温促进水解（热纯碱去油污、制 $\text{Fe(OH)}_3$ 胶体）。",
            r"第2步（防挥发性酸蒸干）：$\text{FeCl}_3/\text{AlCl}_3$ 溶液需在 $\text{HCl}$ 气流中加热蒸干才可得无水盐。",
            r"第3步（判双水解促进）：阴、阳离子互相促进水解可生成沉淀或气体（如明矾净水与泡沫灭火器）。",
        ),
    )


def _hc_u07_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 物料守恒与质子守恒标准构建
    pool = [
        (r"在 $0.1\text{ mol/L Na}_2\text{CO}_3$ 溶液中，依据物料守恒与质子守恒推导，下列守恒式完全正确的是：",
         r"In $0.1\text{ mol/L Na}_2\text{CO}_3$ solution, which material balance or proton balance equation is exact?",
         r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + 2c(\text{H}_2\text{CO}_3)$", r"Proton balance: $[\text{OH}^-] = [\text{H}^+] + [\text{HCO}_3^-] + 2[\text{H}_2\text{CO}_3]$",
         [r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$", r"物料守恒：$2c(\text{Na}^+) = c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$", r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$"],
         [r"Proton balance missing factor of 2 on $\text{H}_2\text{CO}_3$", r"Material balance swaps 2:1 Na:C ratio", r"Charge balance omits factor 2 on $\text{CO}_3^{2-}$"],
         r"$\text{Na}_2\text{CO}_3$ 电荷守恒 $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + 2c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$，物料守恒 $c(\text{Na}^+) = 2[c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)]$，两式消去 $c(\text{Na}^+)$ 即得质子守恒 $c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + 2c(\text{H}_2\text{CO}_3)$。",
         r"Eliminating $[\text{Na}^+]$ between charge and material balances gives $[\text{OH}^-] = [\text{H}^+] + [\text{HCO}_3^-] + 2[\text{H}_2\text{CO}_3]$."),
        (r"在 $0.1\text{ mol/L CH}_3\text{COONa}$ 溶液中，通过电荷守恒消元构造物料守恒与质子守恒，下列关系式正确的是：",
         r"In $0.1\text{ mol/L CH}_3\text{COONa}$ solution, which material or proton balance relation is exact?",
         r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{CH}_3\text{COOH})$；物料守恒：$c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$", r"Proton balance: $[\text{OH}^-] = [\text{H}^+] + [\text{CH}_3\text{COOH}]$; Material: $[\text{Na}^+] = [\text{CH}_3\text{COO}^-] + [\text{CH}_3\text{COOH}]$",
         [r"质子守恒：$c(\text{OH}^-) + c(\text{CH}_3\text{COOH}) = c(\text{H}^+)$", r"物料守恒：$c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) = 0.1\text{ mol/L}$", r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CH}_3\text{COOH})$"],
         [r"$[\text{OH}^-] + [\text{CH}_3\text{COOH}] = [\text{H}^+]$", r"$[\text{Na}^+] = [\text{CH}_3\text{COO}^-]$", r"Charge balance replaces $\text{CH}_3\text{COO}^-$ with $\text{CH}_3\text{COOH}$"],
         r"由电荷守恒 $c(\text{Na}^+)+c(\text{H}^+)=c(\text{OH}^-)+c(\text{CH}_3\text{COO}^-)$ 与物料守恒 $c(\text{Na}^+)=c(\text{CH}_3\text{COO}^-)+c(\text{CH}_3\text{COOH})$ 联立相减即得 $c(\text{OH}^-)=c(\text{H}^+)+c(\text{CH}_3\text{COOH})$。",
         r"Substituting $[\text{Na}^+] = [\text{CH}_3\text{COO}^-] + [\text{CH}_3\text{COOH}]$ into charge balance gives $[\text{OH}^-] = [\text{H}^+] + [\text{CH}_3\text{COOH}]$."),
        (r"在 $0.1\text{ mol/L Na}_2\text{S}$ 溶液中，应用物料守恒与质子守恒推导出的严格等式是：",
         r"In $0.1\text{ mol/L Na}_2\text{S}$ solution, which material or proton balance identity is strictly true?",
         r"物料守恒：$c(\text{Na}^+) = 2[c(\text{S}^{2-}) + c(\text{HS}^-) + c(\text{H}_2\text{S})]$；质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HS}^-) + 2c(\text{H}_2\text{S})$", r"Material: $[\text{Na}^+]=2([\text{S}^{2-}]+[\text{HS}^-]+[\text{H}_2\text{S}])$; Proton: $[\text{OH}^-]=[\text{H}^+]+[\text{HS}^-]+2[\text{H}_2\text{S}]$",
         [r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HS}^-) + c(\text{H}_2\text{S})$", r"物料守恒：$2c(\text{Na}^+) = c(\text{S}^{2-}) + c(\text{HS}^-) + c(\text{H}_2\text{S})$", r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{S}^{2-}) + c(\text{HS}^-)$"],
         [r"Proton balance misses coefficient 2 before $[\text{H}_2\text{S}]$", r"Material balance inverts 2:1 Na:S ratio", r"Charge balance omits factor 2 on $\text{S}^{2-}$"],
         r"1 分子 $\text{S}^{2-}$ 结合 2 个水分子质子才能变为 $\text{H}_2\text{S}$，且 $\text{Na}$ 与总硫原子比为 $2:1$，故消去 $c(\text{Na}^+)$ 得质子守恒中 $\text{H}_2\text{S}$ 系数必为 $2$。",
         r"Each $\text{H}_2\text{S}$ gained 2 protons from water, giving factor 2 in proton balance and 2:1 Na:S in material balance."),
    ] if not unseen else [
        (r"在 $0.1\text{ mol/L NaHCO}_3$ 溶液中，由电荷守恒消去 $\text{Na}^+$ 推导物料守恒与质子守恒，下列表达式正确的是：",
         r"In $0.1\text{ mol/L NaHCO}_3$, which material balance or proton balance is correct?",
         r"质子守恒：$c(\text{H}^+) + c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$", r"Proton balance: $[\text{H}^+] + [\text{H}_2\text{CO}_3] = [\text{OH}^-] + [\text{CO}_3^{2-}]$",
         [r"质子守恒：$c(\text{H}^+) + 2c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$", r"物料守恒：$c(\text{Na}^+) = 2[c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)]$", r"质子守恒：$c(\text{H}^+) + c(\text{Na}^+) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$"],
         [r"Extra factor of 2 on $\text{H}_2\text{CO}_3$", r"Factor of 2 on material balance for 1:1 $\text{NaHCO}_3$", r"Incorrectly includes spectator $\text{Na}^+$"],
         r"$\text{NaHCO}_3$ 中电荷守恒 $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + 2c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$，物料守恒 $c(\text{Na}^+) = c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$，相减消元得 $c(\text{H}^+) + c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$。",
         r"Subtracting material balance from charge balance yields $[\text{H}^+] + [\text{H}_2\text{CO}_3] = [\text{OH}^-] + [\text{CO}_3^{2-}]$."),
        (r"在 $0.1\text{ mol/L NH}_4\text{Cl}$ 溶液中，通过消去旁观离子 $\text{Cl}^-$ 构建物料守恒与质子守恒，下列等式完全正确的是：",
         r"In $0.1\text{ mol/L NH}_4\text{Cl}$ solution, eliminating $\text{Cl}^-$, which material and proton balance equation holds?",
         r"物料守恒：$c(\text{Cl}^-) = c(\text{NH}_4^+) + c(\text{NH}_3\cdot\text{H}_2\text{O})$；质子守恒：$c(\text{H}^+) = c(\text{OH}^-) + c(\text{NH}_3\cdot\text{H}_2\text{O})$", r"Material: $[\text{Cl}^-]=[\text{NH}_4^+]+[\text{NH}_3\cdot\text{H}_2\text{O}]$; Proton: $[\text{H}^+]=[\text{OH}^-]+[\text{NH}_3\cdot\text{H}_2\text{O}]$",
         [r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{NH}_3\cdot\text{H}_2\text{O})$", r"物料守恒：$c(\text{Cl}^-) = c(\text{NH}_4^+) = 0.1\text{ mol/L}$", r"质子守恒：$c(\text{H}^+) + c(\text{NH}_4^+) = c(\text{OH}^-) + c(\text{Cl}^-)$"],
         [r"$[\text{OH}^-] = [\text{H}^+] + [\text{NH}_3\cdot\text{H}_2\text{O}]$", r"$[\text{Cl}^-] = [\text{NH}_4^+]$", r"Includes spectator $\text{Cl}^-$ in proton balance"],
         r"将 $c(\text{Cl}^-)=c(\text{NH}_4^+)+c(\text{NH}_3\cdot\text{H}_2\text{O})$ 代入电荷守恒 $c(\text{NH}_4^+)+c(\text{H}^+)=c(\text{OH}^-)+c(\text{Cl}^-)$，消去 $\text{NH}_4^+$ 即得 $c(\text{H}^+)=c(\text{OH}^-)+c(\text{NH}_3\cdot\text{H}_2\text{O})$。",
         r"Substituting $[\text{Cl}^-]$ into charge balance cancels $[\text{NH}_4^+]$, yielding $[\text{H}^+] = [\text{OH}^-] + [\text{NH}_3\cdot\text{H}_2\text{O}]$."),
        (r"在等物质的量浓度混合的 $\text{CH}_3\text{COOH}$ 与 $\text{CH}_3\text{COONa}$ 缓冲溶液中（各 $0.1\text{ mol/L}$），物料守恒与质子守恒联合关系正确的是：",
         r"In an equimolar ($0.1\text{ M}$ each) $\text{CH}_3\text{COOH} + \text{CH}_3\text{COONa}$ buffer, which material and proton balance equation is exact?",
         r"物料守恒：$2c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$；结合电荷守恒得 $c(\text{CH}_3\text{COO}^-) - c(\text{CH}_3\text{COOH}) = 2[c(\text{H}^+) - c(\text{OH}^-)]$", r"Material: $2[\text{Na}^+]=[\text{CH}_3\text{COO}^-]+[\text{CH}_3\text{COOH}]$; combined: $[\text{CH}_3\text{COO}^-]-[\text{CH}_3\text{COOH}]=2([\text{H}^+]-[\text{OH}^-])$",
         [r"物料守恒：$c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$", r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$", r"混合液中 $c(\text{CH}_3\text{COO}^-) + c(\text{OH}^-) = c(\text{CH}_3\text{COOH}) + c(\text{H}^+)$"],
         [r"$[\text{Na}^+] = [\text{CH}_3\text{COO}^-]+[\text{CH}_3\text{COOH}]$", r"Includes neutral $\text{CH}_3\text{COOH}$ in charge balance", r"Missing factor 2 in combined balance"],
         r"等浓度混合使总醋酸根微粒浓度是 $\text{Na}^+$ 的 2 倍（$2c(\text{Na}^+)=c(\text{CH}_3\text{COO}^-)+c(\text{CH}_3\text{COOH})$），将其 2 倍代入电荷守恒消去 $\text{Na}^+$ 即得精准关系式。",
         r"With equal moles of acid and salt, total acetate is $2[\text{Na}^+]$; substituting into charge balance cancels $[\text{Na}^+]$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_material_proton_bal_err", "hc_hydrolysis_ion_order", "hc_charge_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先写电荷守恒）：所有阳离子电荷浓度的和 $=$ 所有阴离子电荷浓度的和（高价离子乘电荷数）。",
            r"第2步（再写物料守恒）：找出盐中阳离子与酸根总碳/硫/氮元素的原子比，写出原始物料比例式。",
            r"第3步（消去旁观离子）：将电荷守恒与物料守恒联立消去不水解的碱金属离子（如 $\text{Na}^+$），直接得到质子守恒。",
        ),
    )


def _hc_u07_t09_s3(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 滴定双对数曲线（lg(c(A-)/c(HA))-pH 或 -lg c-pH）斜率截距定量解析与守恒检验
    if not unseen:
        pka = rng.choice([3.75, 4.75, 5.0])
        s_zh = rf"$25^\circ\text{{C}}$ 下向一元弱酸 $\text{{HA}}$（$\text{{p}}K_a = {pka}$）溶液中滴加 $\text{{NaOH}}$，测定混合液的 $\lg\frac{{c(\text{{A}}^-)}}{{c(\text{{HA}})}}$ 随 $\text{{pH}}$ 变化的滴定双对数曲线。关于该曲线斜率截距定量解析，正确的是："
        s_en = rf"Titrating monoprotic weak acid $\text{{HA}}$ ($\text{{p}}K_a={pka}$) with $\text{{NaOH}}$, analyze the log-ratio curve $\lg([\text{{A}}^-]/[\text{{HA}}])$ vs $\text{{pH}}$:"
        c_zh, c_en = rf"曲线斜率为 $1$，当纵坐标 $\lg\frac{{c(\text{{A}}^-)}}{{c(\text{{HA}})}} = 0$ 时横坐标 $\text{{pH}} = {pka}$", rf"Slope is $1$, and when $\lg([\text{{A}}^-]/[\text{{HA}}])=0$, $\text{{pH}} = {pka}$"
        d_zh = [rf"曲线斜率为 $-1$，纵坐标为 $0$ 时 $\text{{pH}} = {round(14 - pka, 2)}$", rf"当 $\text{{pH}} = {round(pka + 1, 2)}$ 时，溶液中 $c(\text{{HA}}) = 10c(\text{{A}}^-)$", r"随着 $\text{NaOH}$ 不断滴入，弱酸电离常数 $K_a$ 沿直线同步增大"]
        d_en = [rf"Slope $-1$, intercept at $\text{{pH}}={round(14-pka, 2)}$", rf"At $\text{{pH}}={round(pka+1, 2)}$, $[\text{{HA}}]=10[\text{{A}}^-]$", r"$K_a$ increases along the line"]
        ex_zh = rf"由 $K_a = \frac{{c(\text{{H}}^+)c(\text{{A}}^-)}}{{c(\text{{HA}})}}$ 两边取负对数得 $\lg\frac{{c(\text{{A}}^-)}}{{c(\text{{HA}})}} = \text{{pH}} - \text{{p}}K_a$，斜率为 $+1$，且 $\lg = 0$（即 $c(\text{{A}}^-)=c(\text{{HA}})$）时 $\text{{pH}}=\text{{p}}K_a={pka}$。"
        ex_en = rf"Henderson-Hasselbalch gives $\lg([\text{{A}}^-]/[\text{{HA}}]) = \text{{pH}} - \text{{p}}K_a$, so slope is $1$ and zero-crossing equals $\text{{p}}K_a={pka}$."
    else:
        pka1, pka2 = rng.choice([(2.0, 6.0), (1.9, 6.2), (4.2, 6.4)])
        ph_mid = round((pka1 + pka2) / 2, 2)
        s_zh = rf"$25^\circ\text{{C}}$ 时向二元弱酸 $\text{{H}}_2\text{{A}}$ 中滴加 $\text{{NaOH}}$，绘制 $-\lg\frac{{c(\text{{H}}_2\text{{A}})}}{{c(\text{{HA}}^-)}}$ 与 $-\lg\frac{{c(\text{{HA}}^-)}}{{c(\text{{A}}^{{2-}})}}$ 随 $\text{{pH}}$ 变化的曲线，已知两条直线分别在 $\text{{pH}}={pka1}$ 与 $\text{{pH}}={pka2}$ 处纵坐标为 $0$，则该酸的 $K_{{a1}}$、$K_{{a2}}$ 及 $\text{{NaHA}}$ 溶液酸碱性为："
        s_en = rf"For diprotic $\text{{H}}_2\text{{A}}$, $-\lg([\text{{H}}_2\text{{A}}]/[\text{{HA}}^-])$ and $-\lg([\text{{HA}}^-]/[\text{{A}}^{{2-}}])$ cross zero at $\text{{pH}}={pka1}$ and ${pka2}$. Find $K_{{a1}}, K_{{a2}}$ and acidity of $\text{{NaHA}}$:"
        c_zh, c_en = rf"$K_{{a1}}=10^{{-{pka1}}}$、$K_{{a2}}=10^{{-{pka2}}}$；$\text{{NaHA}}$ 溶液显酸性", rf"$K_{{a1}}=10^{{-{pka1}}}, K_{{a2}}=10^{{-{pka2}}}$; $\text{{NaHA}}$ solution is acidic"
        d_zh = [rf"$K_{{a1}}=10^{{-{pka2}}}$、$K_{{a2}}=10^{{-{pka1}}}$", rf"$K_{{a1}}=10^{{-{pka1}}}$、$K_{{a2}}=10^{{-{pka2}}}$；$\text{{NaHA}}$ 溶液显碱性", rf"交点 $\text{{pH}}={ph_mid}$ 时溶液中 $c(\text{{H}}_2\text{{A}}) = c(\text{{A}}^{{2-}})$ 且呈中性"]
        d_en = [r"Swaps $K_{a1}$ and $K_{a2}$", r"$\text{NaHA}$ is basic", rf"Neutral at $\text{{pH}}={ph_mid}$"]
        ex_zh = rf"由 $-\lg\frac{{c(\text{{H}}_2\text{{A}})}}{{c(\text{{HA}}^-)}}=\text{{pH}}-\text{{p}}K_{{a1}}$ 知 $\text{{p}}K_{{a1}}={pka1}$、$\text{{p}}K_{{a2}}={pka2}$；对于 $\text{{NaHA}}$，$K_{{a2}}=10^{{-{pka2}}} > K_h = \frac{{K_w}}{{K_{{a1}}}}=10^{{-{round(14-pka1, 1)}}}$，电离占主导故显酸性。"
        ex_en = rf"Zero crossings give $\text{{p}}K_{{a1}}={pka1}$ and $\text{{p}}K_{{a2}}={pka2}$; $K_{{a2}} > K_w/K_{{a1}}$ makes $\text{{NaHA}}$ acidic."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_delta_ph_pka_read_err", "hc_material_proton_bal_err", "hc_weak_elec_dilute_ka"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（转化对数关系）：将电离常数式 $K_a = \frac{c(\text{H}^+)c(\text{A}^-)}{c(\text{HA})}$ 两边取常用对数，化为直线方程。",
            r"第2步（读斜率与截距）：比值等于 $1$（对数为 $0$）对应的 $\text{pH}$ 即 $\text{p}K_a$；正负号决定斜率 $+1$ 或 $-1$。",
            r"第3步（判电离与水解）：利用 $K_{a2}$ 与 $K_h = K_w/K_{a1}$ 的大小判断酸式盐溶液的酸碱性及守恒关系。",
        ),
    )


def _hc_u07_t10_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 同类型 vs 不同类型（AB 型 s=sqrt(Ksp) 与 A2B/AB2 型 s=(Ksp/4)^(1/3)）溶解度换算比较
    if not unseen:
        pool = [
            (r"某温度下，难溶电解质 $\text{AgCl}$ 的 $K_{sp}=1.8\times 10^{-10}$，$\text{Ag}_2\text{CrO}_4$ 的 $K_{sp}=1.1\times 10^{-12}$。关于二者溶解度换算比较及饱和溶液中 $c(\text{Ag}^+)$ 大小，正确的是：",
             r"Given $K_{sp}(\text{AgCl})=1.8\times 10^{-10}$ and $K_{sp}(\text{Ag}_2\text{CrO}_4)=1.1\times 10^{-12}$, compare their molar solubilities and $[\text{Ag}^+]$:",
             r"二者属于不同化学计量型，不能直接用 $K_{sp}$ 大小比较溶解度，实际溶解度 $s(\text{Ag}_2\text{CrO}_4) > s(\text{AgCl})$", r"Different stoichiometry types cannot compare $K_{sp}$ directly; actual solubility $s(\text{Ag}_2\text{CrO}_4) > s(\text{AgCl})$",
             [r"因 $K_{sp}(\text{Ag}_2\text{CrO}_4) < K_{sp}(\text{AgCl})$，故溶解度 $s(\text{Ag}_2\text{CrO}_4) < s(\text{AgCl})$", r"$\text{Ag}_2\text{CrO}_4$ 饱和溶液溶解度公式为 $s = \sqrt{K_{sp}}$", r"向 $\text{AgCl}$ 浊液中滴加少量 $\text{Na}_2\text{CrO}_4$ 无法发生沉淀转化"],
             [r"Smaller $K_{sp}$ means smaller solubility", r"$s(\text{Ag}_2\text{CrO}_4) = \sqrt{K_{sp}}$", r"Cannot convert $\text{AgCl}$ precipitate"],
             r"$\text{AgCl}$ 为 $AB$ 型：$s_1 = \sqrt{K_{sp}} \approx 1.3\times 10^{-5}\text{ mol/L}$；$\text{Ag}_2\text{CrO}_4$ 为 $A_2B$ 型：$K_{sp}=4s_2^3 \Rightarrow s_2=\sqrt[3]{K_{sp}/4}\approx 6.5\times 10^{-5}\text{ mol/L} > s_1$。",
             r"$s(\text{AgCl})=\sqrt{1.8\times 10^{-10}}\approx 1.3\times 10^{-5}$ vs $s(\text{Ag}_2\text{CrO}_4)=(1.1\times 10^{-12}/4)^{1/3}\approx 6.5\times 10^{-5}\text{ M}$."),
            (r"某温度下，难溶电解质 $\text{BaSO}_4$（$AB$ 型）的 $K_{sp}=1.1\times 10^{-10}$，$\text{CaF}_2$（$AB_2$ 型）的 $K_{sp}=3.2\times 10^{-11}$。关于二者溶解度换算比较正确的是：",
             r"Given $K_{sp}(\text{BaSO}_4)=1.1\times 10^{-10}$ ($AB$) and $K_{sp}(\text{CaF}_2)=3.2\times 10^{-11}$ ($AB_2$), compare their molar solubilities:",
             r"两物质类型不同需分别换算：$s(\text{BaSO}_4)=\sqrt{K_{sp}}\approx 1.05\times 10^{-5}\text{ mol/L} < s(\text{CaF}_2)=\sqrt[3]{K_{sp}/4}=2.0\times 10^{-4}\text{ mol/L}$", r"Convert separately: $s(\text{BaSO}_4)=\sqrt{K_{sp}}\approx 1.05\times 10^{-5}\text{ M} < s(\text{CaF}_2)=(K_{sp}/4)^{1/3}=2.0\times 10^{-4}\text{ M}$",
             [r"因为 $K_{sp}(\text{BaSO}_4) > K_{sp}(\text{CaF}_2)$，所以溶解度 $s(\text{BaSO}_4) > s(\text{CaF}_2)$", r"$\text{CaF}_2$ 饱和溶液溶解度应按 $s = \sqrt[3]{K_{sp}}$ 计算", r"$\text{BaSO}_4$ 与 $\text{CaF}_2$ 属于同类型沉淀，可以直接比较 $K_{sp}$"],
             [r"Larger $K_{sp}$ directly guarantees $s(\text{BaSO}_4) > s(\text{CaF}_2)$", r"$s(\text{CaF}_2) = (K_{sp})^{1/3}$", r"Both belong to the same stoichiometric type"],
             r"$AB$ 型用 $s=\sqrt{K_{sp}}$，$AB_2$ 型用 $K_{sp}=4s^3$ 换算得 $s(\text{CaF}_2)=2.0\times 10^{-4}\text{ mol/L}$，远大于 $s(\text{BaSO}_4)$。",
             r"Converting by type ($s=\sqrt{K_{sp}}$ vs $K_{sp}=4s^3$) reveals $\text{CaF}_2$ is more soluble despite smaller $K_{sp}$."),
            (r"已知 $25^\circ\text{C}$ 下 $\text{AgCl}$、$\text{AgBr}$、$\text{AgI}$ 的 $K_{sp}$ 依次为 $1.8\times 10^{-10}$、$5.4\times 10^{-13}$、$8.5\times 10^{-17}$。关于同类型沉淀溶解度比较及转化判断正确的是：",
             r"Given $K_{sp}(\text{AgCl})=1.8\times 10^{-10}$, $K_{sp}(\text{AgBr})=5.4\times 10^{-13}$, $K_{sp}(\text{AgI})=8.5\times 10^{-17}$, which statement on same-type solubility is true?",
             r"三者同为 $AB$ 型（$s=\sqrt{K_{sp}}$），可直接由 $K_{sp}$ 得溶解度 $s(\text{AgCl}) > s(\text{AgBr}) > s(\text{AgI})$，故 $\text{AgCl}$ 浊液加 $\text{KI}$ 可转化为黄色 $\text{AgI}$", r"All three are $AB$ type ($s=\sqrt{K_{sp}}$), so $s(\text{AgCl}) > s(\text{AgBr}) > s(\text{AgI})$ and $\text{AgCl}$ converts to $\text{AgI}$ with $\text{KI}$",
             [r"卤化银溶解度与 $K_{sp}$ 无关，实际顺序为 $s(\text{AgI}) > s(\text{AgBr}) > s(\text{AgCl})$", r"三者的饱和溶解度必须按 $K_{sp}=4s^3$ 换算", r"用浓氨水可使 $\text{AgI}$ 沉淀比 $\text{AgCl}$ 更容易溶解"],
             [r"Solubility order is $\text{AgI} > \text{AgBr} > \text{AgCl}$", r"Use $K_{sp}=4s^3$ for silver halides", r"$\text{AgI}$ dissolves more easily in ammonia than $\text{AgCl}$"],
             r"同属于 $AB$ 型的沉淀均适用 $s=\sqrt{K_{sp}}$，$K_{sp}$ 越小溶解度越小，且溶解度小的沉淀更容易由较大者转化生成。",
             r"Same-type $AB$ precipitates obey $s=\sqrt{K_{sp}}$, so smaller $K_{sp}$ directly implies lower solubility."),
        ]
        s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    else:
        form, ksp_str, ans_str, wrong_sqrt, wrong_no4, wrong_half, s3_str = rng.choice([
            (r"\text{Mg(OH)}_2", r"3.2\times 10^{-11}", r"2.0\times 10^{-4}", r"5.66\times 10^{-6}", r"3.17\times 10^{-4}", r"1.6\times 10^{-5}", r"8.0\times 10^{-12}"),
            (r"\text{CaF}_2", r"4.0\times 10^{-12}", r"1.0\times 10^{-4}", r"2.0\times 10^{-6}", r"1.59\times 10^{-4}", r"2.0\times 10^{-4}", r"1.0\times 10^{-12}"),
            (r"\text{Fe(OH)}_2", r"1.08\times 10^{-10}", r"3.0\times 10^{-4}", r"1.04\times 10^{-5}", r"4.76\times 10^{-4}", r"2.7\times 10^{-5}", r"2.7\times 10^{-11}"),
        ])
        s_zh = rf"已知某温度下 ${form}$ 的溶度积 $K_{{sp}} = {ksp_str}$，则其饱和水溶液中 ${form}$ 的物质的量浓度溶解度 $s$ 为："
        s_en = rf"If $K_{{sp}}({form}) = {ksp_str}$, calculate the molar solubility $s$ of ${form}$:"
        c_zh, c_en = rf"${ans_str}\text{{ mol/L}}$", rf"${ans_str}\text{{ mol/L}}$"
        d_zh = [rf"${wrong_sqrt}\text{{ mol/L}}$", rf"${wrong_no4}\text{{ mol/L}}$", rf"${wrong_half}\text{{ mol/L}}$"]
        d_en = [rf"${wrong_sqrt}\text{{ mol/L}}$", rf"${wrong_no4}\text{{ mol/L}}$", rf"${wrong_half}\text{{ mol/L}}$"]
        ex_zh = rf"${form}$ 属于 $AB_2$ 型：$K_{{sp}} = s(2s)^2 = 4s^3 = {ksp_str}$，故 $s^3 = {s3_str}$，解得 $s = {ans_str}\text{{ mol/L}}$。"
        ex_en = rf"$K_{{sp}} = s(2s)^2 = 4s^3 = {ksp_str} \Rightarrow s = {ans_str}\text{{ mol/L}}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_ksp_precip_conv_err", "hc_eq_solid_in_k_expr", "hc_ksp_step_precip_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（写溶度积式）：依据电离方程式 $\text{A}_m\text{B}_n(\text{s}) \rightleftharpoons m\text{A}^{n+}+n\text{B}^{m-}$ 列出 $K_{sp}=c^m(\text{A}^{n+})c^n(\text{B}^{m-})$。",
            r"第2步（代溶解度 s）：设饱和溶解度为 $s$，将 $c(\text{A}) = ms$、$c(\text{B}) = ns$ 代入，得 $AB$ 型 $K_{sp}=s^2$，$AB_2/A_2B$ 型 $K_{sp}=4s^3$。",
            r"第3步（严格作比较）：同类型才可直接用 $K_{sp}$ 比较溶解度；不同类型必须先换算为 $s$ 再比较。",
        ),
    )


def _hc_u08_t01_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 双液原电池减少自发副反应优势及盐桥离子迁移“阳向正、阴向负”
    pool = [
        (r"在带盐桥（含饱和 $\text{KCl}$ 琼脂）的锌铜双液原电池工作过程中，关于其设计优势与盐桥离子迁移方向，说法正确的是：",
         r"In a Zn-Cu two-compartment galvanic cell with a $\text{KCl}$ salt bridge, which statement on efficiency and ion migration is true?",
         r"盐桥避免 $\text{Zn}$ 与 $\text{Cu}^{2+}$ 直接接触发生副反应，工作时盐桥中 $\text{K}^+$ 移向正极、$\text{Cl}^-$ 移向负极", r"Prevents direct $\text{Zn}-\text{Cu}^{2+}$ side reaction; $\text{K}^+$ migrates to the cathode/positive pool and $\text{Cl}^-$ to the negative pool",
         [r"工作时电子通过盐桥和电解质溶液由负极流向正极", r"盐桥中 $\text{Cl}^-$ 移向正极、$\text{K}^+$ 移向负极", r"撤去盐桥仅用铜导线连接两烧杯，电流计指针仍能持续稳定偏转"],
         [r"Electrons flow through the salt bridge and solution", r"$\text{Cl}^-$ moves to positive compartment and $\text{K}^+$ to negative", r"Replacing salt bridge with copper wire keeps steady current"],
         r"双液原电池将氧化剂与还原剂隔开，减少直接接触导致的自发副反应与能量损耗；闭合回路中“电子走外电路、离子走内电路（阳向正、阴向负）”。",
         r"Separating half-cells eliminates direct self-discharge; cations move to positive half-cell and anions to negative."),
        (r"在带饱和 $\text{KNO}_3$ 盐桥的铜银双液原电池（$\text{Cu}$ 浸入 $\text{Cu(NO}_3)_2$， $\text{Ag}$ 浸入 $\text{AgNO}_3$）中，下列说法正确的是：",
         r"In a Cu-Ag two-compartment galvanic cell with a $\text{KNO}_3$ salt bridge, which statement is accurate?",
         r"$\text{Cu}$ 作负极，$\text{Ag}$ 极质量增大；盐桥中 $\text{K}^+$ 移向 $\text{AgNO}_3$ 溶液， $\text{NO}_3^-$ 移向 $\text{Cu(NO}_3)_2$ 溶液", r"Cu is anode, Ag gains mass; $\text{K}^+$ moves to $\text{AgNO}_3$ and $\text{NO}_3^-$ to $\text{Cu(NO}_3)_2$",
         [r"$\text{Ag}$ 电极作负极并不断溶解", r"电子经盐桥由 $\text{Cu}$ 极流向 $\text{Ag}$ 极", r"盐桥中的 $\text{NO}_3^-$ 向正极 $\text{AgNO}_3$ 池迁移"],
         [r"Ag acts as anode and dissolves", r"Electrons travel across the salt bridge", r"$\text{NO}_3^-$ migrates to the positive $\text{AgNO}_3$ compartment"],
         r"$\text{Cu}$ 比 $\text{Ag}$ 活泼作负极，$\text{Ag}^+$ 在正极析出使银棒增重；内电路遵循阳离子向正极、阴离子向负极迁移。",
         r"Cu oxidizes at the negative electrode; cations ($\text{K}^+$) move to positive $\text{AgNO}_3$ while $\text{NO}_3^-$ moves to negative $\text{Cu(NO}_3)_2$."),
        (r"将铁片浸入 $\text{FeSO}_4$ 溶液、铜片浸入 $\text{CuSO}_4$ 溶液，并用饱和 $\text{KCl}$ 琼脂盐桥连接构成双液原电池，下列分析正确的是：",
         r"A Fe-Cu two-compartment cell uses $\text{Fe}$ in $\text{FeSO}_4$ and $\text{Cu}$ in $\text{CuSO}_4$ with a $\text{KCl}$ salt bridge. Which statement holds?",
         r"较单液直接将铁插入 $\text{CuSO}_4$ 溶液相比电流更持久，且盐桥中 $\text{Cl}^-$ 移向 $\text{FeSO}_4$ 池、$\text{K}^+$ 移向 $\text{CuSO}_4$ 池", r"Provides steadier current than a single-beaker cell; $\text{Cl}^-$ moves to $\text{FeSO}_4$ and $\text{K}^+$ to $\text{CuSO}_4$",
         [r"若改用单液法将铁直接浸入 $\text{CuSO}_4$ 溶液，化学能转化率更高", r"盐桥中 $\text{K}^+$ 移向 $\text{FeSO}_4$ 池以平衡电荷", r"$\text{Cu}^{2+}$ 透过盐桥进入负极池与铁直接反应"],
         [r"Single-beaker immersion has higher electrical conversion efficiency", r"$\text{K}^+$ moves into $\text{FeSO}_4$", r"$\text{Cu}^{2+}$ migrates rapidly across salt bridge to react directly with Fe"],
         r"单液原电池中 $\text{Fe}$ 直接与 $\text{Cu}^{2+}$ 置换造成能量以热能散失；双液盐桥隔开反应物提升效率并由 $\text{K}^+$ 向正极、$\text{Cl}^-$ 向负极导电。",
         r"Single-beaker cells waste energy as heat via direct $\text{Fe}-\text{Cu}^{2+}$ reaction; the salt bridge prevents self-discharge."),
    ] if not unseen else [
        (r"某原电池反应为 $\text{Fe} + 2\text{Fe}^{3+} = 3\text{Fe}^{2+}$ 并采用盐桥（内含 $\text{KNO}_3$）构建双液原电池，下列设计及盐桥离子迁移分析正确的是：",
         r"For a two-compartment cell based on $\text{Fe} + 2\text{Fe}^{3+} = 3\text{Fe}^{2+}$ with a $\text{KNO}_3$ salt bridge, which statement is right?",
         r"$\text{Fe}$ 作负极置于 $\text{FeCl}_2$ 池，石墨（或 $\text{Pt}$）作正极置于 $\text{FeCl}_3$ 池；盐桥中 $\text{K}^+$ 移向正极池、$\text{NO}_3^-$ 移向负极池", r"Fe anode in $\text{FeCl}_2$, graphite cathode in $\text{FeCl}_3$; $\text{K}^+$ moves to positive pool, $\text{NO}_3^-$ to negative pool",
         [r"正极池中的 $\text{Fe}^{3+}$ 可以通过盐桥进入负极池，同时电子沿溶液进入正极池", r"盐桥中 $\text{NO}_3^-$ 向正极池迁移以中和积累的正电荷", r"双液原电池把反应物分开后电流强度和反应效率明显降低"],
         [r"Electrons travel across the electrolyte solution", r"$\text{NO}_3^-$ migrates to positive pool", r"Efficiency decreases when separating reactants"],
         r"电子绝不进入电解质溶液或盐桥；负极 $\text{Fe}$ 失电子生成 $\text{Fe}^{2+}$ 需盐桥中阴离子 $\text{NO}_3^-$ 移向负极池保持电中性，阳离子 $\text{K}^+$ 移向正极池。",
         r"Electrons stay in the external wire; $\text{NO}_3^-$ balances newly formed $\text{Fe}^{2+}$ at the negative pole."),
        (r"利用反应 $\text{Cu} + 2\text{Fe}^{3+} = \text{Cu}^{2+} + 2\text{Fe}^{2+}$ 设计带盐桥（含 $\text{KCl}$）的双液原电池，以下组装与离子迁移方向判断正确的是：",
         r"Designing a two-compartment galvanic cell for $\text{Cu} + 2\text{Fe}^{3+} = \text{Cu}^{2+} + 2\text{Fe}^{2+}$ with a $\text{KCl}$ salt bridge, which setup is valid?",
         r"$\text{Cu}$ 棒置于 $\text{CuSO}_4$ 池作负极，碳棒置于 $\text{FeCl}_3$ 池作正极；盐桥中 $\text{K}^+$ 移向 $\text{FeCl}_3$ 池、$\text{Cl}^-$ 移向 $\text{CuSO}_4$ 池", r"Cu rod in $\text{CuSO}_4$ as anode, carbon in $\text{FeCl}_3$ as cathode; $\text{K}^+$ moves to $\text{FeCl}_3$, $\text{Cl}^-$ to $\text{CuSO}_4$",
         [r"将 $\text{Cu}$ 棒直接插入 $\text{FeCl}_3$ 溶液中才能构成双液原电池", r"外电路电子从碳棒流向铜棒", r"盐桥中 $\text{Cl}^-$ 移向正极 $\text{FeCl}_3$ 池"],
         [r"Insert Cu directly into $\text{FeCl}_3$ for a two-compartment cell", r"External electrons flow from carbon to Cu", r"$\text{Cl}^-$ moves into the $\text{FeCl}_3$ pool"],
         r"双液电池需使电极与对应氧化/还原介质分池以防铜与 $\text{Fe}^{3+}$ 直接反应；电子经外电路由负极 $\text{Cu}$ 流向正极碳棒，盐桥中阳离子向正极迁移。",
         r"Keep Cu in $\text{CuSO}_4$ separate from $\text{FeCl}_3$; cations migrate toward the positive $\text{FeCl}_3$ compartment."),
        (r"用 $\text{Zn}$、$\text{H}_2\text{SO}_4$ 与 $\text{Cu}$ 构筑含饱和 $\text{K}_2\text{SO}_4$ 盐桥的双液原电池（$\text{Zn}|\text{ZnSO}_4||\text{H}_2\text{SO}_4|\text{Pt}$），工作时下列判断正确的是：",
         r"In a two-compartment cell $\text{Zn}|\text{ZnSO}_4||\text{H}_2\text{SO}_4|\text{Pt}$ with a $\text{K}_2\text{SO}_4$ salt bridge, which statement is true?",
         r"$\text{Pt}$ 极上有无色气泡产生，盐桥中 $\text{K}^+$ 移向 $\text{H}_2\text{SO}_4$ 正极池、$\text{SO}_4^{2-}$ 移向 $\text{ZnSO}_4$ 负极池", r"Colorless gas evolves at Pt; $\text{K}^+$ moves to $\text{H}_2\text{SO}_4$ and $\text{SO}_4^{2-}$ to $\text{ZnSO}_4$",
         [r"$\text{Zn}$ 极表面直接冒出大量氢气且电子进入 $\text{ZnSO}_4$ 溶液", r"盐桥中 $\text{SO}_4^{2-}$ 移向 $\text{H}_2\text{SO}_4$ 正极池", r"工作一段时间后正极池 $\text{pH}$ 逐渐减小"],
         [r"$\text{H}_2$ evolves directly on Zn and electrons enter solution", r"$\text{SO}_4^{2-}$ moves toward positive $\text{H}_2\text{SO}_4$", r"Positive-compartment pH decreases over time"],
         r"分隔使 $\text{Zn}$ 不直接接触稀硫酸而在负极氧化，正极 $\text{Pt}$ 上 $\text{H}^+$ 得电子产 $\text{H}_2$（$\text{pH}$ 增大），盐桥中阳离子移向正极。",
         r"$\text{H}_2$ evolves on the Pt cathode while $\text{K}^+$ migrates into the positive compartment and $\text{SO}_4^{2-}$ into $\text{ZnSO}_4$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_salt_bridge_dir_err", "hc_electron_in_solution_err", "hc_electrochem_pole_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（分池隔反应物）：负极（还原剂）与正极电解液分开装池，避免不经外电路的自发氧化还原副反应。",
            r"第2步（严守电子路线）：电子仅沿外电路导线从负极流向正极，绝不进入溶液或盐桥。",
            r"第3步（判内电路迁移）：内电路（溶液及盐桥）依靠阴阳离子定向移动导电，规律为“阳离子向正极、阴离子向负极”。",
        ),
    )


def _hc_u08_t01_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 陌生氧化还原总反应拆写为双液原电池正负极半反应（含介质补项）
    pool = [
        (r"将反应 $\text{Cu} + 2\text{Fe}^{3+} = \text{Cu}^{2+} + 2\text{Fe}^{2+}$ 拆写为双液原电池正负极半反应，其正极半反应式为：",
         r"Split $\text{Cu} + 2\text{Fe}^{3+} = \text{Cu}^{2+} + 2\text{Fe}^{2+}$ into half-cell reactions. Write the positive-electrode (cathode) half-reaction:",
         r"$\text{Fe}^{3+} + e^- = \text{Fe}^{2+}$", r"$\text{Fe}^{3+} + e^- = \text{Fe}^{2+}$",
         [r"$\text{Cu} - 2e^- = \text{Cu}^{2+}$", r"$\text{Fe}^{3+} + 3e^- = \text{Fe}$", r"$\text{Fe}^{2+} - e^- = \text{Fe}^{3+}$"],
         [r"$\text{Cu} - 2e^- = \text{Cu}^{2+}$", r"$\text{Fe}^{3+} + 3e^- = \text{Fe}$", r"$\text{Fe}^{2+} - e^- = \text{Fe}^{3+}$"],
         r"原电池正极发生还原反应（得电子），总反应中 $\text{Fe}^{3+}$ 得电子被还原为 $\text{Fe}^{2+}$，故正极半反应为 $\text{Fe}^{3+} + e^- = \text{Fe}^{2+}$（或 $2\text{Fe}^{3+} + 2e^- = 2\text{Fe}^{2+}$）。",
         r"The positive electrode undergoes reduction: $\text{Fe}^{3+} + e^- = \text{Fe}^{2+}$."),
        (r"把自发反应 $\text{Zn} + 2\text{Ag}^+ = \text{Zn}^{2+} + 2\text{Ag}$ 设计为双液原电池，其负极半反应式正确的是：",
         r"Split $\text{Zn} + 2\text{Ag}^+ = \text{Zn}^{2+} + 2\text{Ag}$ into half-reactions. Write the negative-electrode (anode) half-reaction:",
         r"$\text{Zn} - 2e^- = \text{Zn}^{2+}$", r"$\text{Zn} - 2e^- = \text{Zn}^{2+}$",
         [r"$\text{Ag}^+ + e^- = \text{Ag}$", r"$\text{Zn}^{2+} + 2e^- = \text{Zn}$", r"$\text{Zn} + 2e^- = \text{Zn}^{2+}$"],
         [r"$\text{Ag}^+ + e^- = \text{Ag}$", r"$\text{Zn}^{2+} + 2e^- = \text{Zn}$", r"$\text{Zn} + 2e^- = \text{Zn}^{2+}$"],
         r"负极发生失电子的氧化反应，$\text{Zn}$ 失 $2e^-$ 变为 $\text{Zn}^{2+}$。",
         r"Oxidation occurs at the negative electrode: $\text{Zn} - 2e^- = \text{Zn}^{2+}$."),
        (r"已知酸性条件下的自发反应为 $\text{Cu} + 2\text{NO}_3^- + 4\text{H}^+ = \text{Cu}^{2+} + 2\text{NO}_2\uparrow + 2\text{H}_2\text{O}$，拆写其正极半反应式（含介质补项）正确的是：",
         r"For the acidic spontaneous reaction $\text{Cu} + 2\text{NO}_3^- + 4\text{H}^+ = \text{Cu}^{2+} + 2\text{NO}_2\uparrow + 2\text{H}_2\text{O}$, write the positive-electrode half-reaction:",
         r"$\text{NO}_3^- + e^- + 2\text{H}^+ = \text{NO}_2\uparrow + \text{H}_2\text{O}$", r"$\text{NO}_3^- + e^- + 2\text{H}^+ = \text{NO}_2\uparrow + \text{H}_2\text{O}$",
         [r"$\text{NO}_3^- + e^- + \text{H}_2\text{O} = \text{NO}_2\uparrow + 2\text{OH}^-$", r"$\text{Cu} - 2e^- = \text{Cu}^{2+}$", r"$\text{NO}_3^- + 2e^- + 4\text{H}^+ = \text{NO}_2\uparrow + 2\text{H}_2\text{O}$"],
         [r"Uses $\text{OH}^-$ in acidic medium", r"Gives negative-electrode oxidation", r"Wrong electron count"],
         r"酸性介质中 $\text{NO}_3^-$（$+5 \to +4$）得 $1e^-$ 生成 $\text{NO}_2$，须用 $\text{H}^+$ 和 $\text{H}_2\text{O}$ 配平氧与电荷。",
         r"In acidic medium, $\text{NO}_3^-$ gains $1e^-$ with $2\text{H}^+$ to form $\text{NO}_2$ and $\text{H}_2\text{O}$."),
    ] if not unseen else [
        (r"将总反应 $2\text{Al} + 2\text{OH}^- + 6\text{H}_2\text{O} = 2[\text{Al(OH)}_4]^- + 3\text{H}_2\uparrow$ 设计为碱性双液原电池，拆写其负极半反应式（含介质补项），正确的是：",
         r"For the alkaline cell $2\text{Al} + 2\text{OH}^- + 6\text{H}_2\text{O} = 2[\text{Al(OH)}_4]^- + 3\text{H}_2\uparrow$, write the negative-electrode (anode) half-reaction:",
         r"$\text{Al} - 3e^- + 4\text{OH}^- = [\text{Al(OH)}_4]^-$", r"$\text{Al} - 3e^- + 4\text{OH}^- = [\text{Al(OH)}_4]^-$",
         [r"$\text{Al} - 3e^- = \text{Al}^{3+}$", r"$\text{Al} + 3e^- + 4\text{OH}^- = [\text{Al(OH)}_4]^-$", r"$2\text{H}_2\text{O} + 2e^- = \text{H}_2\uparrow + 2\text{OH}^-$"],
         [r"$\text{Al} - 3e^- = \text{Al}^{3+}$", r"$\text{Al} + 3e^- + 4\text{OH}^- = [\text{Al(OH)}_4]^-$", r"$2\text{H}_2\text{O} + 2e^- = \text{H}_2\uparrow + 2\text{OH}^-$"],
         r"$\text{Al}$ 在负极失 $3e^-$，在碱性介质中与 $4\text{OH}^-$ 结合生成 $[\text{Al(OH)}_4]^-$，等号两边电荷与原子均守恒。",
         r"Al loses $3e^-$ in alkaline medium with $4\text{OH}^-$ to form $[\text{Al(OH)}_4]^-$, balancing both atoms and charge."),
        (r"根据酸性氧化还原总反应 $2\text{MnO}_4^- + 5\text{H}_2\text{O}_2 + 6\text{H}^+ = 2\text{Mn}^{2+} + 5\text{O}_2\uparrow + 8\text{H}_2\text{O}$ 构筑原电池，其正极半反应式（含介质补项）是：",
         r"For the acidic galvanic cell $2\text{MnO}_4^- + 5\text{H}_2\text{O}_2 + 6\text{H}^+ = 2\text{Mn}^{2+} + 5\text{O}_2\uparrow + 8\text{H}_2\text{O}$, write the cathode half-reaction:",
         r"$\text{MnO}_4^- + 5e^- + 8\text{H}^+ = \text{Mn}^{2+} + 4\text{H}_2\text{O}$", r"$\text{MnO}_4^- + 5e^- + 8\text{H}^+ = \text{Mn}^{2+} + 4\text{H}_2\text{O}$",
         [r"$\text{MnO}_4^- + 5e^- + 4\text{H}_2\text{O} = \text{Mn}^{2+} + 8\text{OH}^-$", r"$\text{H}_2\text{O}_2 - 2e^- = \text{O}_2\uparrow + 2\text{H}^+$", r"$\text{MnO}_4^- + 3e^- + 4\text{H}^+ = \text{Mn}^{2+} + 2\text{H}_2\text{O}$"],
         [r"Uses $\text{OH}^-$ in acidic medium", r"Gives anode reaction", r"Incorrect electron count ($3e^-$)"],
         r"正极 $\text{MnO}_4^-$ 中 $\text{Mn}(+7 \to +2)$ 得 $5e^-$，在酸性条件下结合 $8\text{H}^+$ 生成 $\text{Mn}^{2+}$ 和 $4\text{H}_2\text{O}$。",
         r"$\text{MnO}_4^-$ gains $5e^-$ with $8\text{H}^+$ in acid to form $\text{Mn}^{2+}$ and $4\text{H}_2\text{O}$."),
        (r"将反应 $2\text{I}^- + \text{H}_2\text{O}_2 + 2\text{H}^+ = \text{I}_2 + 2\text{H}_2\text{O}$ 拆分为酸性双液原电池半反应，正极反应式正确的是：",
         r"For the acidic cell $2\text{I}^- + \text{H}_2\text{O}_2 + 2\text{H}^+ = \text{I}_2 + 2\text{H}_2\text{O}$, identify the positive-electrode half-reaction:",
         r"$\text{H}_2\text{O}_2 + 2e^- + 2\text{H}^+ = 2\text{H}_2\text{O}$", r"$\text{H}_2\text{O}_2 + 2e^- + 2\text{H}^+ = 2\text{H}_2\text{O}$",
         [r"$\text{H}_2\text{O}_2 + 2e^- = 2\text{OH}^-$", r"$2\text{I}^- - 2e^- = \text{I}_2$", r"$\text{H}_2\text{O}_2 - 2e^- = \text{O}_2\uparrow + 2\text{H}^+$"],
         [r"Produces free $\text{OH}^-$ in acidic medium", r"Anode reaction instead of cathode", r"Oxidizes $\text{H}_2\text{O}_2$ to $\text{O}_2$"],
         r"总反应中 $\text{H}_2\text{O}_2$ 中氧从 $-1 \to -2$ 得电子在正极发生还原反应，酸性条件下需加 $2\text{H}^+$ 生成 $2\text{H}_2\text{O}$。",
         r"In acid, $\text{H}_2\text{O}_2$ reduces by gaining $2e^-$ and $2\text{H}^+$ to yield $2\text{H}_2\text{O}$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_electrochem_pole_swap", "hc_redox_medium_pad_err", "hc_charge_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（辨极性反应）：负极失电子发生氧化反应，正极得电子发生还原反应（总反应 $-$ 一极反应 $=$ 另一极反应）。",
            r"第2步（按介质补项）：酸性介质只能用 $\text{H}^+/\text{H}_2\text{O}$ 配平电荷与氧氢，碱性介质只能用 $\text{OH}^-/\text{H}_2\text{O}$。",
            r"第3步（验电荷守恒）：确认每条半反应中转移电子与离子所带电荷总和在等号两边相等。",
        ),
    )


def _hc_u08_t03_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #14：制作氢氧燃料电池及酸性/碱性介质半反应配平
    pool = [
        (r"在实验室制作碱性（$\text{KOH}$ 溶液）氢氧燃料电池时，通入氢气一极（负极）与通入氧气一极（正极）的电极半反应式配平正确的是：",
         r"In an alkaline ($\text{KOH}$) hydrogen-oxygen fuel cell, identify the balanced negative and positive half-reactions:",
         r"负极：$\text{H}_2 - 2e^- + 2\text{OH}^- = 2\text{H}_2\text{O}$；正极：$\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$", r"Anode (-): $\text{H}_2 - 2e^- + 2\text{OH}^- = 2\text{H}_2\text{O}$; Cathode (+): $\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$",
         [r"负极：$\text{H}_2 - 2e^- = 2\text{H}^+$；正极：$\text{O}_2 + 4e^- + 4\text{H}^+ = 2\text{H}_2\text{O}$", r"负极：$\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$；正极：$\text{H}_2 - 2e^- + 2\text{OH}^- = 2\text{H}_2\text{O}$", r"正极：$\text{O}_2 + 4e^- + 4\text{H}_2\text{O} = 4\text{OH}^- + 2\text{H}_2$"],
         [r"Uses $\text{H}^+$ in alkaline medium", r"Swaps positive and negative poles", r"Incorrectly generates $\text{H}_2$ at cathode"],
         r"碱性 $\text{KOH}$ 燃料电池中不可能稳定存在大量 $\text{H}^+$，必须用 $\text{OH}^-$ 与 $\text{H}_2\text{O}$ 补项配平；$\text{H}_2$ 在负极失电子氧化，$\text{O}_2$ 在正极得电子还原。",
         r"Alkaline fuel cells exclude free $\text{H}^+$ and balance oxygen/hydrogen with $\text{OH}^-$ and $\text{H}_2\text{O}$."),
        (r"若将氢氧燃料电池改为以甲烷和氧气为原料、$\text{KOH}$ 为电解液的碱性燃料电池，其负极半反应式配平正确的是：",
         r"For an alkaline ($\text{KOH}$) $\text{CH}_4-\text{O}_2$ fuel cell, identify the balanced anode half-reaction:",
         r"$\text{CH}_4 - 8e^- + 10\text{OH}^- = \text{CO}_3^{2-} + 7\text{H}_2\text{O}$", r"$\text{CH}_4 - 8e^- + 10\text{OH}^- = \text{CO}_3^{2-} + 7\text{H}_2\text{O}$",
         [r"$\text{CH}_4 - 8e^- + 2\text{H}_2\text{O} = \text{CO}_2 + 8\text{H}^+$", r"$\text{CH}_4 - 8e^- + 8\text{OH}^- = \text{CO}_2 + 6\text{H}_2\text{O}$", r"$\text{CH}_4 + 8e^- + 10\text{OH}^- = \text{CO}_3^{2-} + 7\text{H}_2\text{O}$"],
         [r"Generates $\text{CO}_2$ and $\text{H}^+$ in KOH", r"Carbon product left as $\text{CO}_2$ instead of $\text{CO}_3^{2-}$", r"Wrong electron sign"],
         r"在强碱性 $\text{KOH}$ 介质中 $\text{CH}_4$ 氧化生成的碳最终必转化为 $\text{CO}_3^{2-}$，再用 $\text{OH}^-$ 和 $\text{H}_2\text{O}$ 配平电荷（$-8\to -2$ 差 $+6$，需 $10\text{OH}^-$）与氢氧原子。",
         r"In strong alkali, $\text{CH}_4$ oxidizes to $\text{CO}_3^{2-}$ rather than free $\text{CO}_2$ or $\text{H}^+$."),
        (r"在制作碱式 $\text{KOH}$ 氢氧燃料电池实验并接通外电路负载时，关于电池工作过程中的现象与离子变化分析正确的是：",
         r"During operation of an alkaline ($\text{KOH}$) $\text{H}_2-\text{O}_2$ fuel cell, which statement on ion movement and pH is true?",
         r"溶液中 $\text{OH}^-$ 向通入 $\text{H}_2$ 的负极移动；随着 $\text{H}_2\text{O}$ 不断生成，电解液整体 $c(\text{KOH})$ 降低、$\text{pH}$ 减小", r"$\text{OH}^-$ migrates toward the $\text{H}_2$ anode; water formation dilutes $\text{KOH}$ and lowers overall pH",
         [r"$\text{OH}^-$ 向通入 $\text{O}_2$ 的正极移动，且电解液 $\text{pH}$ 不断增大", r"通入 $\text{H}_2$ 的一极是原电池的正极，发生还原反应", r"该电池的总反应与氢气在空气中燃烧产物不同"],
         [r"$\text{OH}^-$ moves toward the $\text{O}_2$ cathode and pH increases", r"$\text{H}_2$ enters the cathode for reduction", r"Overall product differs from $\text{H}_2$ combustion"],
         r"原电池内电路中阴离子 $\text{OH}^-$ 移向负极（消耗 $\text{OH}^-$ 产水），总反应 $2\text{H}_2+\text{O}_2=2\text{H}_2\text{O}$ 生成水稀释了 $\text{KOH}$，故溶液整体 $\text{pH}$ 减小。",
         r"$\text{OH}^-$ migrates to the $\text{H}_2$ anode; net water formation dilutes KOH so pH decreases slightly."),
    ] if not unseen else [
        (r"将氢氧燃料电池电解液更换为酸性（稀 $\text{H}_2\text{SO}_4$）介质时，其正、负极半反应式配平正确的是：",
         r"In an acidic ($\text{H}_2\text{SO}_4$) hydrogen-oxygen fuel cell, which electrode half-reaction pair is balanced?",
         r"负极：$\text{H}_2 - 2e^- = 2\text{H}^+$；正极：$\text{O}_2 + 4e^- + 4\text{H}^+ = 2\text{H}_2\text{O}$", r"Anode (-): $\text{H}_2 - 2e^- = 2\text{H}^+$; Cathode (+): $\text{O}_2 + 4e^- + 4\text{H}^+ = 2\text{H}_2\text{O}$",
         [r"负极：$\text{H}_2 - 2e^- + 2\text{OH}^- = 2\text{H}_2\text{O}$；正极：$\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$", r"正极：$\text{O}_2 + 4e^- + 2\text{H}^+ = 2\text{OH}^-$", r"正极：$\text{O}_2 + 2e^- + 2\text{H}^+ = \text{H}_2\text{O}$"],
         [r"Uses $\text{OH}^-$ in acidic medium", r"Forms $\text{OH}^-$ in acid", r"Only 2 electrons per $\text{O}_2$"],
         r"酸性介质中用 $\text{H}^+$ 和 $\text{H}_2\text{O}$ 配平电荷与氧原子：正极 $1\text{ mol O}_2$ 得 $4e^-$ 结合 $4\text{H}^+$ 生成 $2\text{H}_2\text{O}$。",
         r"Acidic medium uses $\text{H}^+$ and $\text{H}_2\text{O}$, avoiding free $\text{OH}^-$."),
        (r"将氢氧燃料电池电解质更换为熔融碳酸盐（如 $\text{Li}_2\text{CO}_3-\text{K}_2\text{CO}_3$）介质，通入 $\text{H}_2$ 与 $\text{O}_2/\text{CO}_2$ 混合气时，正、负极半反应式正确的是：",
         r"In a molten carbonate ($\text{CO}_3^{2-}$) $\text{H}_2-\text{O}_2$ fuel cell ($\text{CO}_2$ fed to cathode), which half-reactions are balanced?",
         r"负极：$\text{H}_2 - 2e^- + \text{CO}_3^{2-} = \text{H}_2\text{O} + \text{CO}_2$；正极：$\text{O}_2 + 4e^- + 2\text{CO}_2 = 2\text{CO}_3^{2-}$", r"Anode: $\text{H}_2 - 2e^- + \text{CO}_3^{2-} = \text{H}_2\text{O} + \text{CO}_2$; Cathode: $\text{O}_2 + 4e^- + 2\text{CO}_2 = 2\text{CO}_3^{2-}$",
         [r"负极：$\text{H}_2 - 2e^- + 2\text{OH}^- = 2\text{H}_2\text{O}$", r"正极：$\text{O}_2 + 4e^- + 4\text{H}^+ = 2\text{H}_2\text{O}$", r"正极：$\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$"],
         [r"Uses aqueous $\text{OH}^-$ in molten carbonate", r"Uses aqueous $\text{H}^+$", r"Produces aqueous $\text{OH}^-$"],
         r"熔融碳酸盐电解质中传导电荷的是 $\text{CO}_3^{2-}$，因此需用 $\text{CO}_3^{2-}$ 与 $\text{CO}_2$ 配平两极反应，不可出现 $\text{H}^+$ 或 $\text{OH}^-$。",
         r"Molten carbonate electrolyte uses $\text{CO}_3^{2-}$ and $\text{CO}_2$ for charge balance without aqueous $\text{H}^+$ or $\text{OH}^-$."),
        (r"将氢氧燃料电池改为以固体氧化物（传导 $\text{O}^{2-}$）作电解质，通入 $\text{H}_2$ 与 $\text{O}_2$ 时，其正、负极半反应式正确的是：",
         r"In a solid oxide ($\text{O}^{2-}$-conducting) $\text{H}_2-\text{O}_2$ fuel cell, identify the balanced half-reactions:",
         r"负极：$\text{H}_2 - 2e^- + \text{O}^{2-} = \text{H}_2\text{O}$；正极：$\text{O}_2 + 4e^- = 2\text{O}^{2-}$", r"Anode: $\text{H}_2 - 2e^- + \text{O}^{2-} = \text{H}_2\text{O}$; Cathode: $\text{O}_2 + 4e^- = 2\text{O}^{2-}$",
         [r"负极：$\text{H}_2 - 2e^- = 2\text{H}^+$；正极：$\text{O}_2 + 4e^- + 4\text{H}^+ = 2\text{H}_2\text{O}$", r"正极：$\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$", r"负极：$\text{O}_2 + 4e^- = 2\text{O}^{2-}$"],
         [r"Uses aqueous $\text{H}^+$", r"Produces aqueous $\text{OH}^-$", r"Swaps anode and cathode"],
         r"固体氧化物电解质中导电离子为 $\text{O}^{2-}$，正极 $\text{O}_2$ 得 $4e^-$ 直接生成 $\text{O}^{2-}$ 迁向负极与 $\text{H}_2$ 反应生成 $\text{H}_2\text{O}$。",
         r"Mobile $\text{O}^{2-}$ ions balance both poles cleanly: $\text{O}_2 + 4e^- = 2\text{O}^{2-}$ and $\text{H}_2 - 2e^- + \text{O}^{2-} = \text{H}_2\text{O}$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_fuel_cell_medium_err", "hc_charge_not_balanced", "hc_electrochem_pole_swap"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定燃料正负极）：可燃物（$\text{H}_2$）通入负极发生氧化反应，$\text{O}_2$ 通入正极发生还原反应。",
            r"第2步（看电解液介质）：酸性用 $\text{H}^+/\text{H}_2\text{O}$，碱性用 $\text{OH}^-/\text{H}_2\text{O}$，熔融碳酸盐用 $\text{CO}_3^{2-}/\text{CO}_2$。",
            r"第3步（验总式守恒）：两半反应电子数配等相加，必须正好还原为 $2\text{H}_2 + \text{O}_2 = 2\text{H}_2\text{O}$。",
        ),
    )


def _hc_u08_t04_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 活性阳极（Cu/Fe/Ag 优先失电子）vs 惰性阳极阴离子与阳离子放电顺序
    pool = [
        (r"用铜棒作阳极、铁棒作阴极电解 $\text{CuSO}_4$ 水溶液，关于活性阳极与电解产物的正确判断是：",
         r"Electrolyzing aqueous $\text{CuSO}_4$ using a copper anode and iron cathode, what happens at the electrodes?",
         r"阳极 $\text{Cu}$ 优先失电子溶解：$\text{Cu} - 2e^- = \text{Cu}^{2+}$；阴极 $\text{Cu}^{2+}$ 得电子析出铜：$\text{Cu}^{2+} + 2e^- = \text{Cu}$", r"Copper anode dissolves ($\text{Cu} - 2e^- = \text{Cu}^{2+}$); cathode deposits copper ($\text{Cu}^{2+} + 2e^- = \text{Cu}$)",
         [r"阳极发生水电离的 $\text{OH}^-$ 放电生成 $\text{O}_2\uparrow$", r"电解过程中溶液中 $c(\text{Cu}^{2+})$ 明显减小并伴随大量 $\text{H}_2$ 析出", r"铁棒作阳极接入电源负极，铜棒接正极"],
         [r"$\text{OH}^-$ discharges at Cu anode to evolve $\text{O}_2$", r"$[\text{Cu}^{2+}]$ drops significantly", r"Anode connects to negative terminal"],
         r"除 $\text{Pt}、\text{Au}$ 和石墨外，金属（如 $\text{Cu}、\text{Fe}、\text{Ag}$）作电解池阳极时作为活性阳极优先自身失电子被氧化，溶液中的阴离子不放电。",
         r"Active metal anodes ($\text{Cu}, \text{Fe}, \text{Ag}$) oxidize directly before aqueous anions."),
        (r"在铁件表面电镀银时，以银片作阳极、待镀铁件作阴极电解 $\text{AgNO}_3$ 溶液，关于活性阳极与离子放电判断正确的是：",
         r"Electroplating silver onto iron with an Ag anode and Fe cathode in $\text{AgNO}_3$, what occurs?",
         r"阳极活性银棒失电子溶解（$\text{Ag} - e^- = \text{Ag}^+$），阴极析出银（$\text{Ag}^+ + e^- = \text{Ag}$），电镀液 $c(\text{Ag}^+)$ 基本不变", r"Ag anode dissolves ($\text{Ag} - e^- = \text{Ag}^+$); Ag plates onto Fe cathode ($\text{Ag}^+ + e^- = \text{Ag}$); $[\text{Ag}^+]$ stays constant",
         [r"阳极上溶液中的 $\text{OH}^-$ 优先放电产生 $\text{O}_2$", r"待镀铁件作阳极连接电源正极", r"电镀过程中溶液中 $c(\text{Ag}^+)$ 迅速减小至零"],
         [r"$\text{OH}^-$ discharges at the Ag anode to give $\text{O}_2$", r"Iron part serves as anode", r"$[\text{Ag}^+]$ drops rapidly to zero"],
         r"电镀时镀层金属 $\text{Ag}$ 作活性阳极不断补充电解液损失的 $\text{Ag}^+$，因此电镀液浓度基本保持恒定。",
         r"Active plating-metal anodes dissolve at the same rate cations deposit, keeping $[\text{Ag}^+]$ steady."),
        (r"用铁棒作阳极、石墨作阴极电解饱和食盐水（$\text{NaCl}$ 溶液），关于活性阳极与产物的正确判断是：",
         r"Electrolyzing saturated aqueous $\text{NaCl}$ with an iron anode and graphite cathode, what happens?",
         r"阳极铁棒优先氧化溶解：$\text{Fe} - 2e^- = \text{Fe}^{2+}$，阴极产生 $\text{H}_2$ 和 $\text{OH}^-$ 并最终出现沉淀", r"Fe anode oxidizes; cathode yields $\text{H}_2$ and $\text{OH}^-$",
         [r"阳极产生黄绿色 $\text{Cl}_2$，阴极产生 $\text{H}_2$ 和 $\text{NaOH}$", r"阳极铁被直接氧化生成 $\text{Fe}^{3+}$", r"阴极上是 $\text{Na}^+$ 优先得电子生成金属钠"],
         [r"$\text{Cl}_2$ evolves at the Fe anode", r"Fe oxidizes directly to $\text{Fe}^{3+}$", r"$\text{Na}^+$ discharges to metallic Na"],
         r"铁作活性阳极时会优先于 $\text{Cl}^-$ 自身失电子生成 $\text{Fe}^{2+}$，而阴极 $\text{H}^+$ 放电留下 $\text{OH}^-$ 与 $\text{Fe}^{2+}$ 结合生成 $\text{Fe(OH)}_2$ 白色沉淀（进而被氧化）。",
         r"Active Fe anodes oxidize to $\text{Fe}^{2+}$ before $\text{Cl}^-$ can discharge."),
    ] if not unseen else [
        (r"用惰性（石墨）电极电解含等物质的量 $\text{Ag}^+、\text{Cu}^{2+}、\text{H}^+$ 和 $\text{Cl}^-、\text{OH}^-$ 的混合水溶液，依据阴、阳极放电顺序，最先在阳极和阴极放电的离子分别是：",
         r"With inert graphite electrodes in a solution containing $\text{Ag}^+, \text{Cu}^{2+}, \text{H}^+, \text{Cl}^-, \text{OH}^-$, which ions discharge first at the anode and cathode?",
         r"阳极最先是 $\text{Cl}^-$ 放电，阴极最先是 $\text{Ag}^+$ 放电", r"Anode first: $\text{Cl}^-$; Cathode first: $\text{Ag}^+$",
         [r"阳极最先是 $\text{OH}^-$ 放电，阴极最先是 $\text{H}^+$ 放电", r"阳极最先是 $\text{Ag}^+$ 放电，阴极最先是 $\text{Cl}^-$ 放电", r"阳极最先是 $\text{Cl}^-$ 放电，阴极最先是 $\text{Cu}^{2+}$ 放电"],
         [r"Anode $\text{OH}^-$, Cathode $\text{H}^+$", r"Anode $\text{Ag}^+$, Cathode $\text{Cl}^-$", r"Anode $\text{Cl}^-$, Cathode $\text{Cu}^{2+}$"],
         r"惰性阳极阴离子放电顺序：$\text{S}^{2-} > \text{I}^- > \text{Br}^- > \text{Cl}^- > \text{OH}^- >$ 含氧酸根；阴极阳离子放电顺序：$\text{Ag}^+ > \text{Fe}^{3+} > \text{Cu}^{2+} > \text{H}^+(\text{酸})$。",
         r"At inert electrodes, $\text{Cl}^-$ oxidizes before $\text{OH}^-$ at the anode, and $\text{Ag}^+$ reduces before $\text{Cu}^{2+}$ at the cathode."),
        (r"用惰性电极电解 $\text{CuSO}_4$ 水溶液时，依据阴、阳极离子放电顺序，阳极产物、阴极产物与溶液 $\text{pH}$ 变化正确的是：",
         r"Electrolyzing aqueous $\text{CuSO}_4$ with inert electrodes, identify the anode/cathode products and solution pH change:",
         r"阳极 $\text{OH}^-$ 放电生成 $\text{O}_2\uparrow$，阴极 $\text{Cu}^{2+}$ 放电析出 $\text{Cu}$，溶液 $\text{pH}$ 减小且加 $\text{CuO}$ 可复原", r"Anode: $\text{O}_2\uparrow$ ($\text{OH}^-$); Cathode: $\text{Cu}$; pH decreases and $\text{CuO}$ restores the solution",
         [r"阳极 $\text{SO}_4^{2-}$ 放电生成 $\text{SO}_2$，阴极生成 $\text{H}_2$", r"电解过程中溶液 $\text{pH}$ 不断升高", r"电解后只需向溶液中加入适量 $\text{CuSO}_4$ 晶体即可完全复原"],
         [r"$\text{SO}_4^{2-}$ oxidizes to $\text{SO}_2$", r"Solution pH steadily rises", r"Add $\text{CuSO}_4$ to restore original electrolyte"],
         r"阳极水电离出的 $\text{OH}^-$ 优先于含氧酸根 $\text{SO}_4^{2-}$ 放电产生 $\text{O}_2$ 并留下 $\text{H}^+$（$\text{pH}$ 减小），出 $\text{Cu}$ 和 $\text{O}_2$ 故加 $\text{CuO}$ 或 $\text{CuCO}_3$ 复原。",
         r"$\text{OH}^-$ oxidizes ahead of $\text{SO}_4^{2-}$ to $\text{O}_2$, generating $\text{H}^+$ (pH drops); adding CuO restores Cu and O."),
        (r"用惰性电极电解含等浓度的 $\text{I}^-、\text{Cl}^-、\text{SO}_4^{2-}$ 与 $\text{Cu}^{2+}、\text{H}^+、\text{Na}^+$ 混合液，按阴阳极放电顺序，首先在两极发生反应的分别是：",
         r"Using inert electrodes in a mixture of $\text{I}^-, \text{Cl}^-, \text{SO}_4^{2-}, \text{Cu}^{2+}, \text{H}^+, \text{Na}^+$, which species discharge first?",
         r"阳极先 $\text{I}^-$ 失电子生成 $\text{I}_2$；阴极先 $\text{Cu}^{2+}$ 得电子析出 $\text{Cu}$", r"Anode first: $\text{I}^- \to \text{I}_2$; Cathode first: $\text{Cu}^{2+} \to \text{Cu}$",
         [r"阳极先 $\text{Cl}^-$ 失电子，阴极先 $\text{H}^+$ 得电子", r"阳极先 $\text{SO}_4^{2-}$ 失电子，阴极先 $\text{Na}^+$ 得电子", r"阳极先 $\text{Cu}^{2+}$ 得电子，阴极先 $\text{I}^-$ 失电子"],
         [r"Anode $\text{Cl}^-$, Cathode $\text{H}^+$", r"Anode $\text{SO}_4^{2-}$, Cathode $\text{Na}^+$", r"Swaps anode and cathode"],
         r"还原性 $\text{I}^- > \text{Cl}^- > \text{OH}^- > \text{SO}_4^{2-}$，故阳极 $\text{I}^-$ 最先氧化；氧化性 $\text{Cu}^{2+} > \text{H}^+ > \text{Na}^+$，故阴极 $\text{Cu}^{2+}$ 最先还原。",
         r"Reducing power $\text{I}^- > \text{Cl}^-$ gives $\text{I}_2$ first at anode; $\text{Cu}^{2+} > \text{H}^+$ gives Cu first at cathode."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_active_anode_discharge_err", "hc_electrochem_pole_swap", "hc_charge_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（先查阳极材质）：阳极若为活性金属（除 $\text{Pt、Au}$ 及碳棒），直接金属本身失电子；若为惰性电极再看阴离子。",
            r"第2步（阴离子排顺序）：惰性阳极按 $\text{I}^- > \text{Br}^- > \text{Cl}^- > \text{OH}^- >$ 含氧酸根顺序失电子。",
            r"第3步（阳离子排顺序）：阴极无论何种电极材料，均按氧化性强弱（$\text{Ag}^+ > \text{Fe}^{3+} > \text{Cu}^{2+} > \text{H}^+ > \text{Na}^+$）得电子。",
        ),
    )


def _hc_u08_t07_s3(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 双极膜（解离水产 H+/OH-）与多室电渗析制备酸碱工艺定量核算
    if not unseen:
        n_e = rng.choice([0.2, 0.4, 0.6])
        s_zh = rf"采用双极膜（中间层解离水产 $\text{{H}}^+$ 与 $\text{{OH}}^-$）电渗析装置制备 $\text{{NaOH}}$ 与 $\text{{HCl}}$，若外电路共转移 ${n_e}\text{{ mol}}$ 电子，理论上双极膜内解离水的物质的量及在碱室得到的 $\text{{NaOH}}$ 物质的量分别为："
        s_en = rf"In a bipolar membrane electrodialysis cell producing $\text{{NaOH}}$ and $\text{{HCl}}$, if ${n_e}\text{{ mol}}$ electrons pass externally, find moles of water dissociated in the bipolar membrane and $\text{{NaOH}}$ formed:"
        c_zh, c_en = rf"解离 ${n_e}\text{{ mol H}}_2\text{{O}}$，得到 ${n_e}\text{{ mol NaOH}}$", rf"${n_e}\text{{ mol H}}_2\text{{O}}$ dissociated, ${n_e}\text{{ mol NaOH}}$ formed"
        d_zh = [rf"解离 ${round(n_e/2, 2)}\text{{ mol H}}_2\text{{O}}$，得到 ${round(n_e*2, 2)}\text{{ mol NaOH}}$", rf"解离 ${n_e}\text{{ mol H}}_2\text{{O}}$，但双极膜中 $\text{{H}}^+$ 移向阴极、$\text{{OH}}^-$ 移向阳极并得到 ${round(n_e/2, 2)}\text{{ mol NaOH}}$", r"双极膜本身发生了电解水生成 $\text{H}_2$ 与 $\text{O}_2$"]
        d_en = [rf"${round(n_e/2, 2)}\text{{ mol H}}_2\text{{O}}$, ${round(n_e*2, 2)}\text{{ mol NaOH}}$", rf"Wrong ion migration yielding ${round(n_e/2, 2)}\text{{ mol NaOH}}$", r"Bipolar membrane evolves $\text{H}_2$ and $\text{O}_2$"]
        ex_zh = rf"双极膜解离 $\text{{H}}_2\text{{O}} \rightleftharpoons \text{{H}}^+ + \text{{OH}}^-$ 并非电极反应，而是在电场下使 $\text{{H}}^+$ 移向阴极侧（进入酸室）、$\text{{OH}}^-$ 移向阳极侧（进入碱室）；转移 ${n_e}\text{{ mol}}$ 电子对应 $1:1$ 的离子电荷迁移，故解离 ${n_e}\text{{ mol H}}_2\text{{O}}$ 并获得 ${n_e}\text{{ mol NaOH}}$。"
        ex_en = r"Each mol of electron transfer migrates $1\text{ mol H}^+$ and $1\text{ mol OH}^-$ from $1\text{ mol H}_2\text{O}$ dissociation."
    else:
        n_e = rng.choice([2, 4, 6])
        n_acid = n_e // 2
        s_zh = rf"在“阳离子交换膜 + 阴离子交换膜 + 双极膜”组成的多室电渗析制备 $\text{{H}}_2\text{{SO}}_4$ 和 $\text{{NaOH}}$ 工艺中，若外电路转移 ${n_e}\text{{ mol}}$ 电子，下列膜迁移与产量分析正确的是："
        s_en = rf"In multi-chamber electrodialysis with cation, anion, and bipolar membranes preparing $\text{{H}}_2\text{{SO}}_4$ and $\text{{NaOH}}$ when ${n_e}\text{{ mol}}$ electrons pass, which statement holds?"
        c_zh, c_en = rf"双极膜解离出的 $\text{{OH}}^-$ 移向阳极方向并与穿过阳膜的 $\text{{Na}}^+$ 汇合制得 ${n_e}\text{{ mol NaOH}}$，酸室制得 ${n_acid}\text{{ mol H}}_2\text{{SO}}_4$", rf"$\text{{OH}}^-$ moves toward anode to form ${n_e}\text{{ mol NaOH}}$, while acid chamber yields ${n_acid}\text{{ mol H}}_2\text{{SO}}_4$"
        d_zh = [r"双极膜解离出的 $\text{H}^+$ 移向阳极侧，与 $\text{SO}_4^{2-}$ 汇合", rf"每转移 ${n_e}\text{{ mol}}$ 电子只能生成 ${n_acid}\text{{ mol NaOH}}$", r"阳离子交换膜允许 $\text{SO}_4^{2-}$ 和 $\text{Na}^+$ 自由通过"]
        d_en = [r"$\text{H}^+$ moves toward anode", rf"${n_e}$ mol electrons produce only ${n_acid}$ mol NaOH", r"Cation membrane passes $\text{SO}_4^{2-}$"]
        ex_zh = rf"电解池内电路中阳离子（$\text{{Na}}^+、\text{{H}}^+$）向阴极迁移，阴离子（$\text{{OH}}^-、\text{{SO}}_4^{{2-}}$）向阳极迁移；每转移 ${n_e}\text{{ mol }}e^-$ 迁移 ${n_e}\text{{ mol}}$ 电荷，对应生成 ${n_e}\text{{ mol NaOH}}$ 与 ${n_acid}\text{{ mol H}}_2\text{{SO}}_4$。"
        ex_en = rf"Anions ($\text{{OH}}^-$) migrate toward the anode and cations ($\text{{Na}}^+$, $\text{{H}}^+$) toward the cathode; ${n_e}$ mol charge gives ${n_e}\text{{ mol NaOH}}$ and ${n_acid}\text{{ mol H}}_2\text{{SO}}_4$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_ion_membrane_migrate_err", "hc_water_ion_suppress_err", "hc_charge_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（判膜的功能）：阳离子膜只准阳离子通过，阴离子膜只准阴离子通过，双极膜将水非电解解离为 $\text{H}^+$ 和 $\text{OH}^-$。",
            r"第2步（定迁移方向）：在电解池电场下，所有阳离子向阴极室移动，所有阴离子向阳极室移动。",
            r"第3步（依电荷定量）：穿过任一截面的离子所带总电荷量必等于外电路转移电子的物质的量。",
        ),
    )


def _hc_u08_t08_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 化学腐蚀 vs 电化学腐蚀区分，及钢铁析氢与吸氧腐蚀条件
    pool = [
        (r"潮湿空气或中性食盐水环境中，钢铁生锈主要发生的是电化学吸氧腐蚀，其正极反应式及与化学腐蚀的本质区别分别是：",
         r"In moist air or neutral brine, steel undergoes electrochemical oxygen-absorption corrosion. Identify its cathode reaction and how it differs from chemical corrosion:",
         r"正极反应为 $\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$；电化学腐蚀存在原电池电流而纯化学腐蚀无电流", r"Cathode: $\text{O}_2 + 4e^- + 2\text{H}_2\text{O} = 4\text{OH}^-$; electrochemical corrosion involves galvanic current",
         [r"正极反应为 $2\text{H}^+ + 2e^- = \text{H}_2\uparrow$", r"负极反应为 $\text{Fe} - 3e^- = \text{Fe}^{3+}$", r"电化学腐蚀比纯化学腐蚀速率更慢，且需要高温条件"],
         [r"Cathode: $2\text{H}^+ + 2e^- = \text{H}_2\uparrow$", r"Anode: $\text{Fe} - 3e^- = \text{Fe}^{3+}$", r"Electrochemical corrosion is slower without current"],
         r"弱酸性、中性或碱性条件下钢铁发生吸氧腐蚀：负极 $\text{Fe}-2e^-=\text{Fe}^{2+}$，正极 $\text{O}_2+4e^-+2\text{H}_2\text{O}=4\text{OH}^-$；电化学腐蚀因构成微电池产生电流而速率远快于化学腐蚀。",
         r"Neutral/weakly acidic/alkaline moisture causes $\text{O}_2$ reduction at the cathode while $\text{Fe} \to \text{Fe}^{2+}$ at the anode."),
        (r"比较生铁在干燥空气中高温氧化与在潮湿海边发生电化学腐蚀的过程，下列说法正确的是：",
         r"Comparing high-T dry air oxidation vs marine electrochemical corrosion of cast iron, which statement is true?",
         r"前者属于纯化学腐蚀，后者构成无数微原电池产生微电流且以吸氧腐蚀为主", r"Dry oxidation is pure chemical corrosion; marine rusting forms galvanic micro-cells with Fe anode ($\text{Fe}-2e^-=\text{Fe}^{2+}$)",
         [r"两者均通过原电池反应进行，均有微小电流产生", r"含碳量越高的纯铁越不容易发生电化学腐蚀", r"生铁中杂质碳作负极被优先腐蚀"],
         [r"Both generate galvanic current", r"Higher carbon impurity resists electrochemical corrosion", r"Carbon impurity acts as anode and corrodes first"],
         r"纯化学腐蚀无电子经导线/微电池转移电流；生铁中 $\text{Fe}$ 较碳活泼作负极失电子生成 $\text{Fe}^{2+}$，碳作正极上发生吸氧还原。",
         r"Pure chemical corrosion produces no galvanic current; in moist brine, Fe acts as anode ($\text{Fe}^{2+}$) and carbon as cathode."),
        (r"在铁粉与炭粉混合后用稀盐酸（或中性 $\text{NaCl}$ 溶液）润湿进行析氢与吸氧腐蚀对比实验时，判断正确的是：",
         r"Comparing iron-carbon mixtures moistened with dilute HCl vs neutral $\text{NaCl}$ for $\text{H}_2$-evolution vs $\text{O}_2$-absorption corrosion, which observation is right?",
         r"用 $\text{NaCl}$ 润湿时导管内水柱上升；用稀盐酸润湿时正极产生 $\text{H}_2$ 使气压增大", r"Neutral $\text{NaCl}$ draws water up the tube; dilute HCl evolves $\text{H}_2$ increasing gas pressure",
         [r"中性 $\text{NaCl}$ 体系中铁粉同样发生析氢腐蚀放出大量气泡", r"两种情况下负极反应式分别为 $\text{Fe}-2e^-=\text{Fe}^{2+}$ 和 $\text{Fe}-3e^-=\text{Fe}^{3+}$", r"吸氧腐蚀过程中炭粉作负极发生氧化反应"],
         [r"Neutral brine mainly evolves $\text{H}_2$ gas", r"Anode produces $\text{Fe}^{3+}$ in oxygen corrosion", r"Carbon acts as anode in oxygen corrosion"],
         r"吸氧腐蚀消耗 $\text{O}_2$ 使具支试管内气压下降（水柱上升），而强酸水膜析氢腐蚀产生 $\text{H}_2$ 气体；两者的负极均只产生 $\text{Fe}^{2+}$。",
         r"$\text{O}_2$ absorption reduces gas pressure (water rises), whereas HCl acid film evolves $\text{H}_2$ at the carbon cathode."),
    ] if not unseen else [
        (r"下列关于钢铁析氢腐蚀与吸氧腐蚀条件及金属电化学防护的说法，正确的是：",
         r"Which statement on hydrogen-evolution vs oxygen-absorption corrosion and electrochemical protection is right?",
         r"水膜酸性较强时发生析氢腐蚀；在轮船船底镶嵌锌块属于牺牲阳极法", r"Strong acid film gives $\text{H}_2$ evolution; attaching Zn blocks to a steel hull protects steel as the galvanic cathode",
         [r"中性潮湿空气中铁主要发生析氢腐蚀，正极生成 $\text{H}_2$", r"牺牲阳极法保护轮船外壳时，铁作为原电池的阴极连接外部直流电源负极", r"外加电流保护法将被保护钢铁连接在直流电源的正极上"],
         [r"Neutral air causes $\text{H}_2$-evolution corrosion", r"Sacrificial anode uses external DC power", r"Impressed current connects protected steel to positive terminal"],
         r"强酸性水膜发生析氢腐蚀；中性/弱酸/碱性发生吸氧腐蚀；无论牺牲阳极法（原电池正极受保护）还是外加电流法（电解池阴极受保护），都是让被保护金属得电子富集而免于氧化。",
         r"Strong acid causes $\text{H}_2$ evolution; sacrificial Zn makes steel the protected positive electrode of a galvanic cell."),
        (r"将铁钉分别用铜丝和锌条缠绕后暴露在中性潮湿空气中，下列关于电化学腐蚀与防护的对比判断正确的是：",
         r"Wrapping iron nails separately with Cu wire vs Zn strip in moist neutral air, which statement on corrosion and protection holds?",
         r"铁铜接触时铁作负极加速发生吸氧腐蚀；铁锌接触时锌作负极被腐蚀，铁作正极受到保护", r"Cu accelerates Fe anode corrosion; Zn acts as sacrificial anode to protect Fe as cathode",
         [r"铜丝缠绕可使铁钉作正极免遭腐蚀", r"两种情况下的主要正极反应均为 $2\text{H}^+ + 2e^- = \text{H}_2\uparrow$", r"铁锌接触时铁钉失去电子转化为 $\text{Fe}^{3+}$"],
         [r"Cu wire protects iron as the cathode", r"Both primarily evolve $\text{H}_2$ at the cathode", r"Iron loses electrons to $\text{Fe}^{3+}$ when paired with Zn"],
         r"中性潮湿空气均发生吸氧腐蚀；活动性 $\text{Zn} > \text{Fe} > \text{Cu}$，故铜加速铁腐蚀，而锌牺牲自身保护铁。",
         r"In neutral air ($\text{O}_2$ absorption), $\text{Zn} > \text{Fe} > \text{Cu}$ means Zn sacrifices itself to protect Fe while Cu accelerates Fe oxidation."),
        (r"采用外加电流阴极保护法保护地下输油钢铁管道防止电化学腐蚀时，正确的电路连接及原理判断是：",
         r"Using impressed-current cathodic protection for an underground steel pipeline, which connection and mechanism is valid?",
         r"将钢铁管道连接外加直流电源负极作阴极，辅助电极接正极构成电解池，抑制铁失电子氧化", r"Connect steel pipeline to the negative terminal (cathode) of a DC source and auxiliary electrode to positive terminal",
         [r"将钢铁管道连接直流电源正极作阳极受到保护", r"将管道直接连接金属铜块构成牺牲阳极法保护管道", r"在干燥的沙土中管道的电化学腐蚀速率最快"],
         [r"Connect steel pipeline to the positive terminal", r"Attach Cu blocks for sacrificial anode protection", r"Electrochemical corrosion is fastest in completely dry soil"],
         r"外加电流法利用电解原理使被保护金属强制成为阴极（接直流电源负极），被迫接收电子从而防止 $\text{Fe}\to\text{Fe}^{2+}$ 腐蚀。",
         r"Connecting steel to the DC negative terminal forces it to serve as a protected cathode."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_metal_corrode_cathode", "hc_electrochem_pole_swap", "hc_redox_e_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（区分化学与电化学）：是否形成原电池（存在微电流且金属与杂质接触电解质水膜）是核心判据。",
            r"第2步（看水膜 pH 定类型）：较强酸性发生析氢腐蚀（正极析 $\text{H}_2$），弱酸、中性及碱性发生吸氧腐蚀（正极 $\text{O}_2$ 得电子）。",
            r"第3步（记负极价态与防护）：铁腐蚀负极产物必为 $\text{Fe}^{2+}$；防护使铁作原电池正极或电解池阴极。",
        ),
    )


def _hc_u09_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 1–36 号基态原子电子排布式、简化排布式、价层电子与 Cr/Cu 洪特特例
    if not unseen:
        elem, z_num, ask_kind, cfg_ok, cfg_bad, alt_bad1, alt_bad2 = rng.choice([
            ("Cr（24号铬）", 24, "简化电子排布式", r"$[\text{Ar}]3\text{d}^54\text{s}^1$", r"$[\text{Ar}]3\text{d}^44\text{s}^2$", r"$[\text{Ar}]3\text{d}^64\text{s}^0$", r"$[\text{Ne}]3\text{s}^23\text{p}^63\text{d}^54\text{s}^2$"),
            ("Cu（29号铜）", 29, "简化电子排布式", r"$[\text{Ar}]3\text{d}^{10}4\text{s}^1$", r"$[\text{Ar}]3\text{d}^94\text{s}^2$", r"$[\text{Ar}]3\text{d}^{10}4\text{s}^2$", r"$[\text{Ne}]3\text{s}^23\text{p}^63\text{d}^{10}4\text{s}^1$"),
            ("Cu（29号铜）", 29, "价层电子排布式", r"$3\text{d}^{10}4\text{s}^1$", r"$3\text{d}^94\text{s}^2$", r"$3\text{d}^{10}4\text{s}^2$", r"$4\text{s}^1$"),
        ])
        s_zh = rf"受洪特规则特例（半充满或全充满较稳定）影响，基态 {elem} 原子的{ask_kind}正确的是："
        s_en = rf"Accounting for Hund's rule exceptions (half- or full-filled 3d subshell), write the ground-state {ask_kind} of {elem} ($Z={z_num}$):"
        c_zh, c_en = cfg_ok, cfg_ok
        d_zh = [cfg_bad, alt_bad1, alt_bad2]
        d_en = [cfg_bad.split("（")[0], alt_bad1, alt_bad2.split("（")[0]]
        ex_zh = rf"基态 {elem} 因 $3\text{{d}}$ 轨道半充满（$3\text{{d}}^5$）或全充满（$3\text{{d}}^{{10}}$）能量更低，故从 $4\text{{s}}$ 移入 1 个电子至 $3\text{{d}}$，写作 {cfg_ok}。"
        ex_en = rf"Promoting one $4\text{{s}}$ electron to achieve a half-filled ($3\text{{d}}^5$) or filled ($3\text{{d}}^{{10}}$) subshell lowers total energy: {cfg_ok}."
    else:
        ion_sym, z_num, c_ok, n_unp, d1, d2, d3, atom_cfg = rng.choice([
            (r"\text{Fe}^{3+}", 26, r"$[\text{Ar}]3\text{d}^5$，未成对电子数为 $5$", 5,
             r"$[\text{Ar}]3\text{d}^34\text{s}^2$，未成对电子数为 $3$",
             r"$[\text{Ar}]3\text{d}^6$，未成对电子数为 $4$",
             r"$[\text{Ar}]3\text{d}^44\text{s}^1$，未成对电子数为 $5$", r"[\text{Ar}]3\text{d}^64\text{s}^2"),
            (r"\text{Cu}^{2+}", 29, r"$[\text{Ar}]3\text{d}^9$，未成对电子数为 $1$", 1,
             r"$[\text{Ar}]3\text{d}^84\text{s}^1$，未成对电子数为 $3$",
             r"$[\text{Ar}]3\text{d}^{10}$，未成对电子数为 $0$",
             r"$[\text{Ar}]3\text{d}^74\text{s}^2$，未成对电子数为 $3$", r"[\text{Ar}]3\text{d}^{10}4\text{s}^1"),
            (r"\text{Cr}^{3+}", 24, r"$[\text{Ar}]3\text{d}^3$，未成对电子数为 $3$", 3,
             r"$[\text{Ar}]3\text{d}^24\text{s}^1$，未成对电子数为 $3$",
             r"$[\text{Ar}]3\text{d}^5$，未成对电子数为 $5$",
             r"$[\text{Ar}]3\text{d}^14\text{s}^2$，未成对电子数为 $1$", r"[\text{Ar}]3\text{d}^54\text{s}^1"),
        ])
        s_zh = rf"依据 1–36 号基态原子及离子电子排布规则，基态 ${ion_sym}$（$Z={z_num}$）的简化电子排布式与未成对电子数分别是："
        s_en = rf"For ground-state ${ion_sym}$ ($Z={z_num}$), determine its condensed electron configuration and number of unpaired electrons:"
        c_zh, c_en = c_ok, c_ok.replace("，未成对电子数为 ", ", unpaired electrons: ")
        d_zh = [d1, d2, d3]
        d_en = [x.split("（")[0].replace("，未成对电子数为 ", ", unpaired: ") for x in d_zh]
        ex_zh = rf"对应基态原子排布为 ${atom_cfg}$，失电子形成阳离子时先失最外层 $4\text{{s}}$ 再失 $3\text{{d}}$，故 ${ion_sym}$ 有 ${n_unp}$ 个未成对电子。"
        ex_en = rf"Neutral atom (${atom_cfg}$) loses outermost $4\text{{s}}$ electrons before $3\text{{d}}$, leaving {n_unp} unpaired electron(s)."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_cr_cu_hund_exception", "hc_unpaired_e_count_err", "hc_periodic_radius_trend"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（按能级填充）：遵循能量最低原理（$1\text{s} 2\text{s} 2\text{p} 3\text{s} 3\text{p} 4\text{s} 3\text{d} 4\text{p}$）排布原子总电子。",
            r"第2步（特例与电离）：Cr($3\text{d}^54\text{s}^1$) 与 Cu($3\text{d}^{10}4\text{s}^1$) 满足半/全满特例；成离子先去最外层 $4\text{s}$ 电子。",
            r"第3步（数未成对电子）：同一能级等价轨道尽可能分占且自旋平行，统计单电子数。",
        ),
    )


def _hc_u09_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 复杂有机分子与配离子中 σ 键和 π 键精准计数
    pool = [
        (r"丙烯腈（结构简式为 $\text{CH}_2=\text{CH}-\text{C}\equiv\text{N}$）分子中含有的 $\sigma$ 键与 $\pi$ 键 数目分别为（提示：单键 $=1\sigma$、双键 $=1\sigma 1\pi$、三键 $=1\sigma 2\pi$）：",
         r"Count the exact numbers of $\sigma$ bonds and $\pi$ bonds in acrylonitrile ($\text{CH}_2=\text{CH}-\text{C}\equiv\text{N}$):",
         r"$6$ 个 $\sigma$ 键、$3$ 个 $\pi$ 键", r"$6$ $\sigma$ bonds and $3$ $\pi$ bonds",
         [r"$3$ 个 $\sigma$ 键、$3$ 个 $\pi$ 键", r"$5$ 个 $\sigma$ 键、$4$ 个 $\pi$ 键", r"$9$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键"],
         [r"$3\sigma, 3\pi$", r"$5\sigma, 4\pi$", r"$9\sigma, 0\pi$"],
         r"分子中有 3 个 $\text{C}-\text{H}$ 键、1 个 $\text{C}=\text{C}$ 键、1 个 $\text{C}-\text{C}$ 键、1 个 $\text{C}\equiv\text{N}$ 键，共 6 根共价键骨架即 $6$ 个 $\sigma$ 键；$\pi$ 键来自分子中 1 个双键（$1\pi$）和 1 个三键（$2\pi$），共 $3$ 个 $\pi$ 键。",
         r"Six single-bond frameworks give $6\sigma$, plus $1\pi$ from $\text{C}=\text{C}$ and $2\pi$ from $\text{C}\equiv\text{N}$ = $3\pi$."),
        (r"乙醛（结构简式为 $\text{CH}_3\text{CHO}$）分子中含有的 $\sigma$ 键与 $\pi$ 键 总数分别为（单键 $=1\sigma$、双键 $=1\sigma 1\pi$）：",
         r"Count the total $\sigma$ and $\pi$ bonds in acetaldehyde ($\text{CH}_3\text{CHO}$):",
         r"$6$ 个 $\sigma$ 键、$1$ 个 $\pi$ 键", r"$6$ $\sigma$ bonds and $1$ $\pi$ bond",
         [r"$2$ 个 $\sigma$ 键、$1$ 个 $\pi$ 键", r"$7$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键", r"$5$ 个 $\sigma$ 键、$2$ 个 $\pi$ 键"],
         [r"$2\sigma, 1\pi$", r"$7\sigma, 0\pi$", r"$5\sigma, 2\pi$"],
         r"展开所有单键：4 个 $\text{C}-\text{H}$、1 个 $\text{C}-\text{C}$、1 个 $\text{C}=\text{O}$，共有 $4+1+1=6$ 个 $\sigma$ 键；$\text{C}=\text{O}$ 双键中含 $1$ 个 $\pi$ 键。",
         r"Expanding all bonds (4 C-H, 1 C-C, 1 C=O) gives $6\sigma$ and $1\pi$."),
        (r"丙酮（结构简式为 $\text{CH}_3\text{COCH}_3$）或丙炔（$\text{CH}_3\text{C}\equiv\text{CH}$）中，丙炔分子含有的 $\sigma$ 键与 $\pi$ 键 数目分别是：",
         r"Count the $\sigma$ bonds and $\pi$ bonds in a propyne ($\text{CH}_3\text{C}\equiv\text{CH}$) molecule:",
         r"$6$ 个 $\sigma$ 键、$2$ 个 $\pi$ 键", r"$6$ $\sigma$ bonds and $2$ $\pi$ bonds",
         [r"$2$ 个 $\sigma$ 键、$2$ 个 $\pi$ 键", r"$4$ 个 $\sigma$ 键、$4$ 个 $\pi$ 键", r"$8$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键"],
         [r"$2\sigma, 2\pi$", r"$4\sigma, 4\pi$", r"$8\sigma, 0\pi$"],
         r"$\text{CH}_3-\text{C}\equiv\text{C}-\text{H}$ 有 4 个 $\text{C}-\text{H}$、1 个 $\text{C}-\text{C}$ 与 1 个 $\text{C}\equiv\text{C}$ 骨架，共 $6$ 个 $\sigma$ 键，三键含 $2$ 个 $\pi$ 键。",
         r"Propyne has 4 C-H, 1 C-C, and 1 C≡C framework ($6\sigma$) plus $2\pi$ in the triple bond."),
    ] if not unseen else [
        (r"配离子 $[\text{Cu(NH}_3)_4]^{2+}$ 中含有的 $\sigma$ 键与 $\pi$ 键 数目分别是（已知每个配位键计为 $1$ 个 $\sigma$ 键）：",
         r"Count the total $\sigma$ and $\pi$ bonds in complex ion $[\text{Cu(NH}_3)_4]^{2+}$:",
         r"$16$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键", r"$16$ $\sigma$ bonds and $0$ $\pi$ bonds",
         [r"$4$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键", r"$12$ 个 $\sigma$ 键、$4$ 个 $\pi$ 键", r"$16$ 个 $\sigma$ 键、$4$ 个 $\pi$ 键"],
         [r"$4\sigma, 0\pi$", r"$12\sigma, 4\pi$", r"$16\sigma, 4\pi$"],
         r"中心 $\text{Cu}^{2+}$ 与 4 个 $\text{NH}_3$ 形成 4 个配位 $\sigma$ 键，每个 $\text{NH}_3$ 内部含 3 个 $\text{N}-\text{H}$ $\sigma$ 键，总计 $4 + 4\times 3 = 16$ 个 $\sigma$ 键，全为单键故 $0$ 个 $\pi$ 键。",
         r"Four $\text{Cu}-\text{N}$ coordinate $\sigma$ bonds plus $4 \times 3 = 12$ $\text{N}-\text{H}$ $\sigma$ bonds total $16\sigma$ and $0\pi$."),
        (r"银氨配离子 $[\text{Ag(NH}_3)_2]^+$ 中含有的 $\sigma$ 键与 $\pi$ 键 总数分别为（每个配位键均计作 $1$ 个 $\sigma$ 键）：",
         r"Count the total $\sigma$ and $\pi$ bonds in complex ion $[\text{Ag(NH}_3)_2]^+$:",
         r"$8$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键", r"$8$ $\sigma$ bonds and $0$ $\pi$ bonds",
         [r"$2$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键", r"$6$ 个 $\sigma$ 键、$2$ 个 $\pi$ 键", r"$10$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键"],
         [r"$2\sigma, 0\pi$", r"$6\sigma, 2\pi$", r"$10\sigma, 0\pi$"],
         r"中心 $\text{Ag}^+$ 与 2 个 $\text{NH}_3$ 形成 2 个配位 $\sigma$ 键，2 个 $\text{NH}_3$ 内共有 $2\times 3=6$ 个 $\text{N}-\text{H}$ $\sigma$ 键，共 $2+6=8$ 个 $\sigma$ 键、$0$ 个 $\pi$ 键。",
         r"Two coordinate $\text{Ag}-\text{N}$ $\sigma$ bonds plus six $\text{N}-\text{H}$ $\sigma$ bonds total $8\sigma$ and $0\pi$."),
        (r"六氰合铁(II)酸根配离子 $[\text{Fe(CN)}_6]^{4-}$ 中（已知 $\text{CN}^-$ 内部为 $\text{C}\equiv\text{N}$ 三键），共含有 $\sigma$ 键与 $\pi$ 键 的数目分别是：",
         r"In complex ion $[\text{Fe(CN)}_6]^{4-}$ (each $\text{CN}^-$ contains a $\text{C}\equiv\text{N}$ triple bond), count $\sigma$ and $\pi$ bonds:",
         r"$12$ 个 $\sigma$ 键、$12$ 个 $\pi$ 键", r"$12$ $\sigma$ bonds and $12$ $\pi$ bonds",
         [r"$6$ 个 $\sigma$ 键、$12$ 个 $\pi$ 键", r"$12$ 个 $\sigma$ 键、$6$ 个 $\pi$ 键", r"$18$ 个 $\sigma$ 键、$6$ 个 $\pi$ 键"],
         [r"$6\sigma, 12\pi$", r"$12\sigma, 6\pi$", r"$18\sigma, 6\pi$"],
         r"6 个 $\text{Fe}-\text{C}$ 配位 $\sigma$ 键加 6 个 $\text{C}\equiv\text{N}$ 中的 $6$ 个 $\sigma$ 键共 $12\sigma$；每个三键含 $2\pi$，共 $6\times 2=12\pi$。",
         r"Six $\text{Fe}-\text{C}$ coordinate $\sigma$ bonds + six $\text{C}\equiv\text{N}$ $\sigma$ bonds = $12\sigma$; six triple bonds give $12\pi$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_sigma_pi_count_err", "hc_organic_valence_over", "hc_electroneg_polarity_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（展开全部氢键）：不要遗漏结构简式中省略的 $\text{C}-\text{H}$、$\text{N}-\text{H}$ 或 $\text{O}-\text{H}$ 单键。",
            r"第2步（统计所有 σ 键）：任意两原子间的化学键（单键、双键、三键及配位键）都恰好包含且仅包含 $1$ 个 $\sigma$ 键。",
            r"第3步（统计所有 π 键）：仅双键各含 $1$ 个 $\pi$ 键、三键各含 $2$ 个 $\pi$ 键、苯环大 $\pi$ 键按需单独说明。",
        ),
    )


def _hc_u09_t07_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 严格区分 VSEPR 模型（含孤对）与分子/离子真实空间构型（略去孤对）
    if not unseen:
        spec_name, vp_model, real_shape, real_en, lp_cnt = rng.choice([
            (r"$\text{NH}_3$ 分子", r"四面体形", r"三角锥形", "trigonal pyramidal", 1),
            (r"$\text{H}_2\text{O}$ 分子", r"四面体形", r"V 形", "V-shaped (bent)", 2),
            (r"$\text{SO}_3^{2-}$ 离子", r"四面体形", r"三角锥形", "trigonal pyramidal", 1),
        ])
        s_zh = rf"严格区分 VSEPR 模型（含孤对电子）与分子/离子真实空间构型（略去孤对），{spec_name}的 VSEPR 模型与真实空间构型依次为："
        s_en = rf"Distinguish the VSEPR electron-domain model (including lone pairs) from the real spatial geometry (omitting lone pairs) for {spec_name}:"
        c_zh, c_en = rf"VSEPR 模型为{vp_model}，真实空间构型为{real_shape}", rf"VSEPR model: tetrahedral; real shape: {real_en}"
        d_zh = [rf"VSEPR 模型为{real_shape}，真实空间构型也为{real_shape}", rf"VSEPR 模型为{vp_model}，真实空间构型也为{vp_model}", r"VSEPR 模型为平面三角形，真实空间构型为直线形"]
        d_en = [r"Both are real shape", r"Both are tetrahedral", r"Trigonal planar and linear"]
        ex_zh = rf"{spec_name}中心原子价层电子对数均等于 $4$（含 ${lp_cnt}$ 对孤电子对），故 VSEPR 模型均为{vp_model}；判定真实空间构型时必须略去孤电子对，故为{real_shape}。"
        ex_en = rf"{spec_name} has 4 valence electron pairs (${lp_cnt}$ lone pair(s)), so the VSEPR model is tetrahedral while the real shape is {real_en}."
    else:
        pool = [
            (r"严格区分 VSEPR 模型与真实空间构型，判断 $\text{SO}_2$ 分子与 $\text{CO}_3^{2-}$ 离子的中心原子杂化类型及真实空间构型，完全正确的是：",
             r"Determine the hybridization and real spatial geometry of $\text{SO}_2$ and $\text{CO}_3^{2-}$:",
             r"两者中心原子均采用 $\text{sp}^2$ 杂化，$\text{SO}_2$ 真实构型为 V 形，$\text{CO}_3^{2-}$ 为平面三角形", r"Both are $\text{sp}^2$; $\text{SO}_2$ is V-shaped while $\text{CO}_3^{2-}$ is trigonal planar",
             [r"$\text{SO}_2$ 中心 $\text{S}$ 原子无孤电子对，故 $\text{SO}_2$ 与 $\text{CO}_2$ 一样均为直线形", r"$\text{SO}_2$ 为平面三角形，与它的 VSEPR 模型一致", r"$\text{CO}_3^{2-}$ 中 $\text{C}$ 原子有一对孤电子对，真实构型为三角锥形"],
             [r"$\text{SO}_2$ is linear like $\text{CO}_2$", r"$\text{SO}_2$ is trigonal planar", r"$\text{CO}_3^{2-}$ is trigonal pyramidal"],
             r"$\text{SO}_2$ 中 $\text{S}$ 有 $(6-2\times 2)/2 = 1$ 对孤电子对、价层电子对数 $2+1=3$（$\text{sp}^2$ 杂化），VSEPR 模型为平面三角形，略去 1 对孤电子对后真实构型为 V 形；$\text{CO}_3^{2-}$ 无孤电子对，故同为平面三角形。",
             r"$\text{SO}_2$ has 1 lone pair and 2 $\sigma$ bonds (3 pairs, $\text{sp}^2$), giving a bent shape; $\text{CO}_3^{2-}$ has 0 lone pairs."),
            (r"对比 $\text{BF}_3$ 与 $\text{NF}_3$ 分子的中心原子杂化方式及 VSEPR 模型与真实空间构型，下列结论正确的是：",
             r"Comparing $\text{BF}_3$ and $\text{NF}_3$ in VSEPR model vs real molecular geometry, which conclusion holds?",
             r"$\text{BF}_3$ 为 $\text{sp}^2$ 杂化、平面三角形；$\text{NF}_3$ 为 $\text{sp}^3$ 杂化，VSEPR 模型为四面体形而真实构型为三角锥形", r"$\text{BF}_3$ is $\text{sp}^2$ trigonal planar; $\text{NF}_3$ is $\text{sp}^3$ with tetrahedral VSEPR model and trigonal pyramidal real shape",
             [r"$\text{BF}_3$ 与 $\text{NF}_3$ 中心原子均无孤电子对，因此两者均为平面三角形", r"$\text{NF}_3$ 的 VSEPR 模型和真实空间构型均为四面体形", r"$\text{BF}_3$ 中心硼原子有 1 对孤电子对，真实构型为三角锥形"],
             [r"Both $\text{BF}_3$ and $\text{NF}_3$ are trigonal planar", r"$\text{NF}_3$ has tetrahedral real shape", r"$\text{BF}_3$ is trigonal pyramidal"],
             r"$\text{BF}_3$ 中心 B 价电子数 3 全成键（3 对，$\text{sp}^2$ 平面三角形）；$\text{NF}_3$ 中心 N 有 $(5-3)/2=1$ 对孤电子对，价层电子对数 $3+1=4$（$\text{sp}^3$），略去孤对后真实构型为三角锥形。",
             r"Boron in $\text{BF}_3$ has 3 bond pairs (0 lone pairs), whereas nitrogen in $\text{NF}_3$ has 3 bond pairs + 1 lone pair."),
            (r"关于 $\text{CO}_2$ 与 $\text{H}_2\text{S}$ 分子中心原子杂化方式及 VSEPR 模型与真实空间构型 辨析，正确的是：",
             r"Distinguish hybridization, VSEPR model, and real geometry for $\text{CO}_2$ and $\text{H}_2\text{S}$:",
             r"$\text{CO}_2$ 为 $\text{sp}$ 杂化直线形；$\text{H}_2\text{S}$ 为 $\text{sp}^3$ 杂化，VSEPR 模型为四面体形，略去 2 对孤电子对后真实构型为 V 形", r"$\text{CO}_2$ is $\text{sp}$ linear; $\text{H}_2\text{S}$ is $\text{sp}^3$ with tetrahedral VSEPR model and V-shaped real geometry",
             [r"$\text{CO}_2$ 与 $\text{H}_2\text{S}$ 均为三原子分子，因此两者的真实空间构型均为直线形", r"$\text{H}_2\text{S}$ 中心 S 原子为 $\text{sp}^2$ 杂化，VSEPR 模型为平面三角形", r"$\text{H}_2\text{S}$ 的真实空间构型与 VSEPR 模型一致均为四面体形"],
             [r"Both $\text{CO}_2$ and $\text{H}_2\text{S}$ are linear", r"$\text{H}_2\text{S}$ is $\text{sp}^2$ hybridized", r"$\text{H}_2\text{S}$ real shape equals tetrahedral VSEPR model"],
             r"$\text{CO}_2$ 中 C 无孤电子对（$2+0=2$，$\text{sp}$ 直线形）；$\text{H}_2\text{S}$ 中 S 有 2 对孤电子对（$2+2=4$，$\text{sp}^3$），略去 2 对孤对后呈 V 形。",
             r"C in $\text{CO}_2$ has 0 lone pairs ($\text{sp}$ linear), while S in $\text{H}_2\text{S}$ has 2 lone pairs ($\text{sp}^3$ bent)."),
        ]
        s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_vsepr_model_vs_shape", "hc_vsepr_lp_omit_err", "hc_electroneg_polarity_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算孤电子对）：用中心原子价电子数（离子需加减电荷）减去配位原子成键所需电子后除以 $2$。",
            r"第2步（定 VSEPR 模型）：价层电子对数 $= \sigma$ 键数 $+$ 孤电子对数，由此决定杂化方式与 VSEPR 模型。",
            r"第3步（略孤对得构型）：观察分子真实空间构型时将孤电子对隐藏，只看成键原子的排布形状。",
        ),
    )


def _hc_u10_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 用均摊法求二元/三元立方晶胞化学式与 Z
    pool = [
        (r"某钙钛矿型三元立方晶胞中，$\text{Ca}^{2+}$ 位于立方体 8 个顶点，$\text{Ti}^{4+}$ 位于体心，$\text{O}^{2-}$ 位于 6 个面心。用均摊法计算该晶体的化学式与每个晶胞含有的化学式单元数 $Z$ 分别为：",
         r"In a perovskite cubic unit cell, $\text{Ca}^{2+}$ occupies 8 vertices, $\text{Ti}^{4+}$ the body center, and $\text{O}^{2-}$ 6 face centers. Find its empirical formula and $Z$:",
         r"$\text{CaTiO}_3$，$Z = 1$", r"$\text{CaTiO}_3$, $Z = 1$",
         [r"$\text{Ca}_8\text{TiO}_6$，$Z = 1$", r"$\text{CaTiO}_6$，$Z = 1$", r"$\text{Ca}_2\text{TiO}_3$，$Z = 2$"],
         [r"$\text{Ca}_8\text{TiO}_6$", r"$\text{CaTiO}_6$", r"$\text{Ca}_2\text{TiO}_3$, $Z=2$"],
         r"立方晶胞均摊：顶点 $\times 1/8$，体心 $\times 1$，面心 $\times 1/2$。故 $\text{Ca}: 8\times \frac{1}{8}=1$，$\text{Ti}: 1$，$\text{O}: 6\times \frac{1}{2}=3$，化学式为 $\text{CaTiO}_3$，且 $Z = 1$。",
         r"Vertex ($8\times 1/8=1$), body center ($1$), and face center ($6\times 1/2=3$) give $\text{CaTiO}_3$ with $Z=1$."),
        (r"在经典的 $\text{NaCl}$ 型立方晶胞中，$\text{Cl}^-$ 位于 8 个顶点和 6 个面心，$\text{Na}^+$ 位于 12 条棱的棱心和 1 个体心。用均摊法计算化学式与每个晶胞含有的单元数 $Z$ 为：",
         r"In an $\text{NaCl}$ cubic unit cell, $\text{Cl}^-$ sits at 8 vertices and 6 faces, while $\text{Na}^+$ sits at 12 edge centers and 1 body center. Find the formula and $Z$:",
         r"$\text{NaCl}$，$Z = 4$", r"$\text{NaCl}$, $Z = 4$",
         [r"$\text{Na}_4\text{Cl}_4$，$Z = 1$", r"$\text{NaCl}$，$Z = 1$", r"$\text{Na}_{13}\text{Cl}_{14}$，$Z = 1$"],
         [r"$\text{Na}_4\text{Cl}_4$, $Z=1$", r"$\text{NaCl}$, $Z=1$", r"$\text{Na}_{13}\text{Cl}_{14}$, $Z=1$"],
         r"$\text{Cl}^-: 8\times\frac{1}{8}+6\times\frac{1}{2}=4$；$\text{Na}^+: 12\times\frac{1}{4}+1=4$。约简比得化学式 $\text{NaCl}$，且每个晶胞含 $Z=4$ 个 $\text{NaCl}$ 单元。",
         r"Sharing gives 4 $\text{Cl}^-$ and 4 $\text{Na}^+$ per unit cell, so the empirical formula is $\text{NaCl}$ with $Z=4$."),
        (r"某新型超导晶体立方晶胞中，$\text{Mg}$ 位于 8 个顶点，$\text{Ni}$ 位于 6 个面心，$\text{C}$ 位于体心。用均摊法计算其化学式与 $Z$ 分别为：",
         r"In a cubic superconducting crystal with $\text{Mg}$ at 8 vertices, $\text{Ni}$ at 6 face centers, and $\text{C}$ at the body center, find the formula and $Z$:",
         r"$\text{MgNi}_3\text{C}$，$Z = 1$", r"$\text{MgNi}_3\text{C}$, $Z = 1$",
         [r"$\text{Mg}_8\text{Ni}_6\text{C}$，$Z = 1$", r"$\text{MgNi}_6\text{C}$，$Z = 1$", r"$\text{MgNi}_3\text{C}$，$Z = 4$"],
         [r"$\text{Mg}_8\text{Ni}_6\text{C}$, $Z=1$", r"$\text{MgNi}_6\text{C}$, $Z=1$", r"$\text{MgNi}_3\text{C}$, $Z=4$"],
         r"$\text{Mg}: 8\times\frac{1}{8}=1$，$\text{Ni}: 6\times\frac{1}{2}=3$，$\text{C}: 1\times 1=1$，最简整数比即为 $\text{MgNi}_3\text{C}$，晶胞含单元数 $Z=1$。",
         r"Vertex Mg ($1$), face Ni ($3$), and body-center C ($1$) give $\text{MgNi}_3\text{C}$ with $Z=1$."),
    ] if not unseen else [
        (r"某金属铜金合金立方晶胞中，$\text{Au}$ 原子位于 8 个顶点，$\text{Cu}$ 原子位于 6 个面心；而 $\text{ZnS}$ 立方晶胞中 $\text{S}^{2-}$ 位于顶点和面心，$\text{Zn}^{2+}$ 位于晶胞内部 4 个四面体空隙。用均摊法求两者化学式与 $Z$ 分别是：",
         r"Using the unit-cell sharing method, find formulas and $Z$ for the $\text{Cu-Au}$ alloy (Au vertices, Cu faces) and $\text{ZnS}$ (4 internal $\text{Zn}^{2+}$, $\text{S}^{2-}$ FCC):",
         r"$\text{Cu}_3\text{Au}$（$Z=1$）与 $\text{ZnS}$（$Z=4$）", r"$\text{Cu}_3\text{Au}$ ($Z=1$) and $\text{ZnS}$ ($Z=4$)",
         [r"$\text{Cu}_6\text{Au}_8$ 与 $\text{ZnS}$（$Z=1$）", r"$\text{Cu}_3\text{Au}$（$Z=1$）与 $\text{Zn}_4\text{S}_4$", r"$\text{CuAu}_3$（$Z=1$）与 $\text{ZnS}$（$Z=2$）"],
         [r"$\text{Cu}_6\text{Au}_8$ and $\text{ZnS}$ ($Z=1$)", r"Confuses formula $\text{ZnS}$ ($Z=4$) with $\text{Zn}_4\text{S}_4$", r"$\text{CuAu}_3$ and $Z=2$"],
         r"合金中 $\text{Au}=8\times\frac{1}{8}=1$、$\text{Cu}=6\times\frac{1}{2}=3$，得 $\text{Cu}_3\text{Au}$($Z=1$)；$\text{ZnS}$ 中 $\text{S}=8\times\frac{1}{8}+6\times\frac{1}{2}=4$、$\text{Zn}=4$，故最简化学式为 $\text{ZnS}$ 且 $Z=4$。",
         r"FCC $\text{S}^{2-}$ gives $8\times 1/8 + 6\times 1/2 = 4$, matching 4 internal $\text{Zn}^{2+}$, so formula is $\text{ZnS}$ with $Z=4$."),
        (r"在萤石（$\text{CaF}_2$）型立方晶胞中，$\text{Ca}^{2+}$ 位于 8 个顶点和 6 个面心，$\text{F}^-$ 填充在晶胞内部全部 8 个小立方体的体心（四面体空隙）。用均摊法计算化学式与 $Z$ 为：",
         r"In a fluorite ($\text{CaF}_2$) cubic unit cell, $\text{Ca}^{2+}$ sits at 8 vertices and 6 face centers while $\text{F}^-$ fills all 8 internal sites. Find the formula and $Z$:",
         r"$\text{CaF}_2$，$Z = 4$", r"$\text{CaF}_2$, $Z = 4$",
         [r"$\text{Ca}_4\text{F}_8$，$Z = 1$", r"$\text{CaF}_2$，$Z = 8$", r"$\text{Ca}_2\text{F}$，$Z = 4$"],
         [r"$\text{Ca}_4\text{F}_8$, $Z=1$", r"$\text{CaF}_2$, $Z=8$", r"$\text{Ca}_2\text{F}$, $Z=4$"],
         r"$\text{Ca}^{2+}: 8\times\frac{1}{8}+6\times\frac{1}{2}=4$，内部 $\text{F}^-$ 全归该晶胞有 $8$ 个，$4:8$ 约简得最简化学式 $\text{CaF}_2$ 且 $Z=4$。",
         r"4 $\text{Ca}^{2+}$ and 8 internal $\text{F}^-$ per cell simplify to $\text{CaF}_2$ with $Z=4$."),
        (r"某$\text{Cu}_2\text{O}$ 型立方晶胞中，$\text{O}^{2-}$ 位于立方体的 8 个顶点和 1 个体心，$\text{Cu}^+$ 全部位于晶胞内部 4 个互不相邻的小立方体体心。用均摊法验证该晶胞化学式与 $Z$ 为：",
         r"In a $\text{Cu}_2\text{O}$ cubic cell, $\text{O}^{2-}$ occupies 8 vertices and 1 body center while 4 $\text{Cu}^+$ sit inside the cell. Find its formula and $Z$:",
         r"$\text{Cu}_2\text{O}$，$Z = 2$", r"$\text{Cu}_2\text{O}$, $Z = 2$",
         [r"$\text{Cu}_4\text{O}_2$，$Z = 1$", r"$\text{Cu}_2\text{O}$，$Z = 4$", r"$\text{CuO}_2$，$Z = 2$"],
         [r"$\text{Cu}_4\text{O}_2$, $Z=1$", r"$\text{Cu}_2\text{O}$, $Z=4$", r"$\text{CuO}_2$, $Z=2$"],
         r"$\text{O}^{2-}: 8\times\frac{1}{8}+1=2$，$\text{Cu}^+: 4\times 1=4$，原子比为 $4:2=2:1$ 即化学式 $\text{Cu}_2\text{O}$，提取公约数 $Z=2$。",
         r"2 $\text{O}^{2-}$ ($8\times 1/8 + 1$) and 4 internal $\text{Cu}^+$ yield empirical formula $\text{Cu}_2\text{O}$ with $Z=2$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_unit_cell_share_err", "hc_crystal_type_mp_err", "hc_atom_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（记立方均摊系数）：顶点 $\frac{1}{8}$、棱心 $\frac{1}{4}$、面心 $\frac{1}{2}$、体心或内部 $1$（六方晶胞顶点为 $\frac{1}{6}$）。",
            r"第2步（分元素求净数）：分别统计晶胞内各元素含有的真实微粒总数。",
            r"第3步（约简比得化学式与 Z）：化为最简整数比即为化学式，提取的最大公约数即 $Z$。",
        ),
    )


def _hc_u10_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 立方/长方/六方晶胞密度、棱长 a、N_A 及摩尔质量 M 双向代数表达式求解
    if not unseen:
        z_val = rng.choice([4, 2, 1])
        s_zh = rf"某立方晶胞每个晶胞含有 $Z={z_val}$ 个化学式单元，化学式摩尔质量为 $M\text{{ g/mol}}$，晶胞边长为 $a\text{{ pm}}$，阿伏伽德罗常数为 $N_A$。则该晶体密度 $\rho$（$\text{{g/cm}}^3$） 的代数表达式为："
        s_en = rf"A cubic crystal has $Z={z_val}$ formula units per cell, molar mass $M\text{{ g/mol}}$, edge length $a\text{{ pm}}$, and Avogadro constant $N_A$. Express crystal density $\rho$ ($\text{{g/cm}}^3$):"
        c_zh, c_en = rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-30}}}}$", rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-30}}}}$"
        d_zh = [rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-10}}}}$", rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-21}}}}$", rf"$\frac{{{z_val}M}}{{a^3 \times 10^{{-30}}}}$"]
        d_en = [r"Missing cube on $10^{-10}$", r"Uses nm factor $10^{-21}$", r"Missing $N_A$"]
        ex_zh = rf"晶胞质量 $m = \frac{{ZM}}{{N_A}}\text{{ g}}$，体积 $V = (a\times 10^{{-10}}\text{{ cm}})^3 = a^3\times 10^{{-30}}\text{{ cm}}^3$，故 $\rho = \frac{{m}}{{V}} = \frac{{{z_val}M}}{{N_A a^3\times 10^{{-30}}}}$。"
        ex_en = rf"Cell mass ${z_val}M/N_A$ divided by volume $(a\times 10^{{-10}})^3 = a^3\times 10^{{-30}}\text{{ cm}}^3$ gives the exact density."
    else:
        z_val, unit_name, conv_exp, wrong_exp = rng.choice([
            (4, r"\text{nm}", 7, 10),
            (2, r"\text{pm}", 10, 7),
            (8, r"\text{pm}", 10, 7),
        ])
        s_zh = rf"已知某立方晶体（每个晶胞含 $Z={z_val}$ 个化学式单元）的密度为 $\rho\text{{ g/cm}}^3$，摩尔质量为 $M\text{{ g/mol}}$，阿伏伽德罗常数为 $N_A$，则其晶胞棱长 $a$（单位为 ${unit_name}$） 的双向代数表达式为："
        s_en = rf"Given density $\rho\text{{ g/cm}}^3$, molar mass $M\text{{ g/mol}}$, and $Z={z_val}$ for a cubic crystal, express edge length $a$ in ${unit_name}$:"
        c_zh, c_en = rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{{conv_exp}}}$", rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{{conv_exp}}}$"
        d_zh = [rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{{wrong_exp}}}$", rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{-{conv_exp}}}$", rf"$\sqrt[3]{{\frac{{M}}{{\rho N_A}}}} \times 10^{{{conv_exp}}}$"]
        d_en = [rf"Uses wrong power $10^{{{wrong_exp}}}$", rf"Uses $10^{{-{conv_exp}}}$", rf"Misses $Z={z_val}$"]
        ex_zh = rf"先由 $\rho = \frac{{{z_val}M}}{{N_A V}}$ 得棱长（$\text{{cm}}$）为 $\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}}$，再乘以 $10^{{{conv_exp}}}$ 换算为 ${unit_name}$。"
        ex_en = rf"Edge length in cm is $({z_val}M/(\rho N_A))^{{1/3}}$, multiplied by $10^{{{conv_exp}}}$ to convert cm to ${unit_name}$."
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_cell_density_unit_pm", "hc_unit_cell_share_err", "hc_molar_mass_na_unit"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（算晶胞质量）：晶胞总质量 $m = \frac{ZM}{N_A}\text{ g}$，务必乘以真实含有的化学式单元数 $Z$。",
            r"第2步（统一体积单位）：$1\text{ pm}=10^{-10}\text{ cm} \Rightarrow V=a^3\times 10^{-30}\text{ cm}^3$；$1\text{ nm}=10^{-7}\text{ cm} \Rightarrow V=a^3\times 10^{-21}\text{ cm}^3$。",
            r"第3步（双向代换求解）：根据 $\rho = m/V$ 变形，求解 $a$ 时注意对换算幂次同步开立方。",
        ),
    )


def _hc_u11_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 等效氢对称性法、“基元法（丙基2/丁基4/戊基8）”与“定一移二”系统计数同分异构体
    if not unseen:
        formula, ans_cnt, group_name = rng.choice([
            (r"\text{C}_3\text{H}_7\text{Cl}", 2, "丙基"),
            (r"\text{C}_4\text{H}_9\text{Cl}", 4, "丁基"),
            (r"\text{C}_5\text{H}_{11}\text{Cl}", 8, "戊基"),
        ])
        s_zh = rf"运用“基元法（丙基2、丁基4、戊基8）”，不考虑立体异构，分子式为 ${formula}$ 的同分异构体共有："
        s_en = rf"Using the alkyl-group counting method, how many constitutional isomers does ${formula}$ have?"
        c_zh, c_en = f"{ans_cnt} 种", f"{ans_cnt}"
        d_zh = [f"{ans_cnt//2} 种", f"{ans_cnt+2} 种", f"{ans_cnt+1} 种"]
        d_en = [f"{ans_cnt//2}", f"{ans_cnt+2}", f"{ans_cnt+1}"]
        ex_zh = rf"${formula}$ 可看作 {group_name} 连接 $-\text{{Cl}}$，因为{group_name}有 {ans_cnt} 种结构，故其同分异构体共 {ans_cnt} 种。"
        ex_en = rf"There are {ans_cnt} structural alkyl isomers, giving {ans_cnt} monochloro isomers."
    else:
        pool = [
            (r"运用“定一移二”系统计数同分异构体：不考虑立体异构，分子式为 $\text{C}_3\text{H}_6\text{Cl}_2$（丙烷二氯代物）的同分异构体数目为：",
             r"Using the fix-one-move-second counting method, how many structural isomers does $\text{C}_3\text{H}_6\text{Cl}_2$ have?",
             "4 种", "4",
             ["3 种", "5 种", "2 种"],
             ["3", "5", "2"],
             r"丙烷（$\text{C}-\text{C}-\text{C}$）分子定 1 个 $\text{Cl}$ 在 1 号碳得 $\text{C}-\text{C}-\text{C}-\text{Cl}$，此时移第 2 个 $\text{Cl}$ 有 3 种位置（1,1-；1,2-；1,3-）；再定第 1 个 $\text{Cl}$ 在 2 号碳，避免重复只取同碳位置（2,2-）得 1 种，共 $3+1=4$ 种。",
             r"Propane dichlorides are 1,1-, 1,2-, 1,3-, and 2,2-dichloropropane: 4 isomers in total."),
            (r"运用“定一移二”与对称性法计数：不考虑立体异构，新戊烷（$2,2$-二甲基丙烷）的二氯代物（$\text{C}_5\text{H}_{10}\text{Cl}_2$）共有同分异构体：",
             r"Using symmetry and fix-one-move-second counting, how many dichloro-substituted isomers does neopentane ($2,2$-dimethylpropane) have?",
             "2 种", "2",
             ["1 种", "3 种", "4 种"],
             ["1", "3", "4"],
             r"新戊烷中心碳无氢、4 个甲基完全等效；定 1 个 $\text{Cl}$ 在任一甲基上，移第 2 个 $\text{Cl}$ 只有同碳（$1,1$-二氯）与异碳（$1,3$-二氯）共 $2$ 种结构。",
             r"All 4 methyls in neopentane are equivalent: fixing one Cl leaves geminal ($1,1$-) and vicinal ($1,3$-) sites (2 isomers)."),
            (r"运用“定一移二”与对称性法计数：不考虑立体异构，某二取代苯 $\text{C}_6\text{H}_4\text{Cl}_2$ 进而再引入第 1 个 $-\text{CH}_3$ 形成三取代物时，而原二氯苯（$\text{C}_6\text{H}_4\text{Cl}_2$）本身的同分异构体数目为：",
             r"Using fix-one-move-second on a benzene ring, how many constitutional isomers exist for dichlorobenzene ($\text{C}_6\text{H}_4\text{Cl}_2$)?",
             "3 种", "3",
             ["2 种", "4 种", "5 种"],
             ["2", "4", "5"],
             r"苯环 6 个碳完全等效，定第 1 个 $\text{Cl}$ 在 1 号碳后有 3 类不等效氢（邻、间、对位），共 $3$ 种同分异构体。",
             r"Fixing one Cl on benzene leaves 3 distinct positions (ortho, meta, para): 3 isomers."),
        ]
        s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_organic_isomer_count", "hc_chiral_cis_trans_err", "hc_organic_valence_over"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定碳链骨架）：按主链由长到短写出全部碳链异构，并标出对称中心。",
            r"第2步（用基元/等效氢）：一元取代直接数等效氢或套用基元数（丙2、丁4、戊8）。",
            r"第3步（定一移二防重漏）：二元取代先固定一个取代基遍历非对称位置，移动第二个时避免反向重复编号。",
        ),
    )


def _hc_u11_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 卤代烃 NaOH 醇溶液加热消去（得烯烃）条件与双条件辨析
    pool = [
        (r"下列卤代烃在 $\text{NaOH}$ 醇溶液、加热 条件下，能够发生消去反应生成烯烃的是：",
         r"Which haloalkane undergoes elimination to form an alkene upon heating with $\text{NaOH}$ in ethanol?",
         r"$(\text{CH}_3)_2\text{CHBr}$", r"$(\text{CH}_3)_2\text{CHBr}$",
         [r"$\text{CH}_3\text{Cl}$", r"$(\text{CH}_3)_3\text{C}-\text{CH}_2\text{Cl}$", r"$\text{C}_6\text{H}_5-\text{Br}$"],
         [r"$\text{CH}_3\text{Cl}$", r"$(\text{CH}_3)_3\text{C}-\text{CH}_2\text{Cl}$", r"$\text{C}_6\text{H}_5\text{Br}$"],
         r"卤代烃在 $\text{NaOH}$ 醇溶液加热下发生消去反应必须满足“与卤素相连碳（$\alpha$-C）的相邻碳（$\beta$-C）上至少有 1 个 $\beta\text{-H}$”；$(\text{CH}_3)_3\text{CCH}_2\text{Cl}$ 与 $\text{CH}_3\text{Cl}$ 均无 $\beta\text{-H}$，不能消去。",
         r"Elimination requires at least one $\beta$-hydrogen on a carbon adjacent to the $\alpha$-carbon bearing halogen."),
        (r"下列卤代烃在 $\text{NaOH}$ 醇溶液、加热 条件下，不能发生消去反应（缺少 $\beta\text{-H}$）的是：",
         r"Which haloalkane cannot undergo elimination to an alkene in ethanolic $\text{NaOH}$, heat (lacks $\beta$-H)?",
         r"$(\text{CH}_3)_3\text{C}-\text{CH}_2\text{Br}$", r"$(\text{CH}_3)_3\text{C}-\text{CH}_2\text{Br}$",
         [r"$\text{CH}_3\text{CH}_2\text{Br}$", r"$(\text{CH}_3)_3\text{C}-\text{Br}$", r"$\text{CH}_3\text{CH}_2\text{CH}_2\text{Cl}$"],
         [r"$\text{CH}_3\text{CH}_2\text{Br}$", r"$(\text{CH}_3)_3\text{C}-\text{Br}$", r"$\text{CH}_3\text{CH}_2\text{CH}_2\text{Cl}$"],
         r"与 $-\text{CH}_2\text{Br}$ 相连的 $\beta\text{-C}$ 为季碳原子（连接 3 个甲基和 1 个亚甲基），没有氢原子故无法消去；而 $(\text{CH}_3)_3\text{C}-\text{Br}$ 有 9 个 $\beta\text{-H}$ 可消去。",
         r"The $\beta$-carbon adjacent to $-\text{CH}_2\text{Br}$ is quaternary and bears no hydrogen, preventing elimination."),
        (r"某卤代烃分子式为 $\text{C}_4\text{H}_9\text{Cl}$，它在 $\text{NaOH}$ 醇溶液加热 下消去只能得到一种烯烃，且在 $\text{NaOH}$ 水溶液中可发生水解（取代），该卤代烃是：",
         r"A haloalkane $\text{C}_4\text{H}_9\text{Cl}$ yields only one alkene upon elimination in ethanolic $\text{NaOH}$ and hydrolyzes in aqueous $\text{NaOH}$. Identify it:",
         r"$(\text{CH}_3)_3\text{CCl}$ 或 $\text{CH}_3\text{CH}_2\text{CH}_2\text{CH}_2\text{Cl}$", r"$(\text{CH}_3)_3\text{CCl}$ or $1$-chlorobutane",
         [r"$\text{CH}_3\text{CHClCH}_2\text{CH}_3$", r"$(\text{CH}_3)_3\text{C}-\text{CH}_2\text{Cl}$", r"$\text{CH}_3\text{Cl}$"],
         [r"2-chlorobutane", r"Neopentyl chloride", r"Chloromethane"],
         r"$(\text{CH}_3)_3\text{CCl}$ 三个甲基 $\beta\text{-H}$ 完全对称，消去只得 2-甲基丙烯一种烯烃；而 $\text{CH}_3\text{CHClCH}_2\text{CH}_3$ 两侧 $\beta\text{-H}$ 不等效，会生成两种烯烃。",
         r"$(\text{CH}_3)_3\text{CCl}$ has 3 equivalent methyl groups, giving only 2-methylpropene on elimination."),
    ] if not unseen else [
        (r"严格辨析卤代烃反应的双条件（水浴/水溶液 vs 醇溶液），以 $2$-溴丁烷（$\text{CH}_3\text{CHBrCH}_2\text{CH}_3$）为原料在不同条件下反应，说法正确的是：",
         r"Distinguishing aqueous $\text{NaOH}$ vs ethanolic $\text{NaOH}$ conditions for 2-bromobutane ($\text{CH}_3\text{CHBrCH}_2\text{CH}_3$), which is true?",
         r"$\text{NaOH}$ 水溶液加热发生取代得 2-丁醇；$\text{NaOH}$ 醇溶液加热发生消去得 1-丁烯和 2-丁烯两种烯烃", r"Aqueous $\text{NaOH}$ substitutes to 2-butanol; ethanolic $\text{NaOH}$ eliminates to 1-butene and 2-butene",
         [r"$\text{NaOH}$ 水溶液加热发生消去得烯烃，$\text{NaOH}$ 醇溶液加热发生水解得醇", r"$\text{NaOH}$ 醇溶液加热仅能得到 1-丁烯一种烯烃", r"检验溴乙烷水解后溶液中的 $\text{Br}^-$ 时，可直接向反应液滴加 $\text{AgNO}_3$ 溶液"],
         [r"Aqueous NaOH gives elimination; ethanolic NaOH gives hydrolysis", r"Only 1-butene is produced", r"Add $\text{AgNO}_3$ directly without acidifying excess $\text{NaOH}$"],
         r"“无醇成醇（水溶液水解取代），有醇成烯（醇溶液消去）”；2-溴丁烷有两类不同 $\beta\text{-H}$，消去可得 1-丁烯与 2-丁烯；检验 $\text{Br}^-$ 须先加稀 $\text{HNO}_3$ 中和过量 $\text{OH}^-$。",
         r"Aqueous NaOH gives substitution to alcohol; ethanolic NaOH gives elimination to alkenes (both 1- and 2-butene)."),
        (r"辨析溴乙烷（$\text{CH}_3\text{CH}_2\text{Br}$）与 $\text{NaOH}$ 水溶液及 $\text{NaOH}$ 醇溶液 反应及卤素原子检验，下列说法正确的是：",
         r"Compare aqueous vs ethanolic $\text{NaOH}$ reactions of bromoethane ($\text{CH}_3\text{CH}_2\text{Br}$) and $\text{Br}^-$ detection:",
         r"水溶液中取代生成乙醇；醇溶液中消去生成乙烯；若要检验产物中的 $\text{Br}^-$，必须先加足量稀 $\text{HNO}_3$ 酸化再滴 $\text{AgNO}_3$", r"Aqueous gives ethanol (substitution); ethanolic gives ethene (elimination); acidify with $\text{HNO}_3$ before adding $\text{AgNO}_3$",
         [r"醇溶液中发生水解反应生成乙醇，$\text{H}_2\text{O}$ 作溶剂时发生消去反应", r"溴乙烷在 $\text{NaOH}$ 水溶液中直接加入 $\text{AgNO}_3$ 产生纯白 $\text{AgBr}$ 沉淀", r"乙醇挥发不会使酸性 $\text{KMnO}_4$ 溶液褪色，故无需水洗除乙醇"],
         [r"Ethanolic NaOH gives hydrolysis to ethanol", r"Direct $\text{AgNO}_3$ yields pure white AgBr without acid", r"Ethanol vapor never decolorizes acidic $\text{KMnO}_4$"],
         r"未中和过量 $\text{OH}^-$ 直接加 $\text{AgNO}_3$ 会生成棕褐色 $\text{Ag}_2\text{O}$ 沉淀干扰检验；此外乙醇也能使酸性 $\text{KMnO}_4$ 褪色，检验乙烯前需先水洗除去挥发的乙醇。",
         r"Acidifying with $\text{HNO}_3$ prevents $\text{Ag}_2\text{O}$ interference; aqueous water trap removes ethanol before $\text{KMnO}_4$ test."),
        (r"以 1-溴丙烷（$\text{CH}_3\text{CH}_2\text{CH}_2\text{Br}$）为原料分别与 $\text{NaOH}$ 水溶液共热和 $\text{NaOH}$ 醇溶液共热，关于产物及反应类型的判断正确的是：",
         r"Heating 1-bromopropane ($\text{CH}_3\text{CH}_2\text{CH}_2\text{Br}$) separately with aqueous vs ethanolic $\text{NaOH}$, identify the products and reaction types:",
         r"前者为取代反应得 1-丙醇；后者为消去反应得丙烯（$\text{CH}_3\text{CH}=\text{CH}_2$）", r"Aqueous undergoes substitution to 1-propanol; ethanolic undergoes elimination to propene ($\text{CH}_3\text{CH}=\text{CH}_2$)",
         [r"前者得 2-丙醇，后者得丙炔", r"前者属于消去反应，后者属于加成反应", r"两条件下主要有机产物完全相同"],
         [r"Aqueous yields 2-propanol; ethanolic yields propyne", r"First is elimination; second is addition", r"Both conditions give the same organic product"],
         r"无醇成醇（C-Br 水解为 C-OH 属取代），有醇成烯（脱去 $\text{HBr}$ 生成 $\text{C}=\text{C}$ 属消去反应），碳骨架连接位置与官能团转变清晰。",
         r"Aqueous NaOH substitutes Br with OH (1-propanol); ethanolic NaOH eliminates HBr (propene)."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_haloalkane_sub_elim_swap", "hc_add_vs_sub_mech_err", "hc_organic_valence_over"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（辨水醇双条件）：口诀“无醇成醇（$\text{NaOH}$ 水溶液水解取代）、有醇成烯（$\text{NaOH}$ 醇溶液加热消去）”。",
            r"第2步（查邻碳 β-H）：卤代烃消去时必须找到 $\alpha$-C 相邻的 $\beta$-C，确认其上存在可脱去的 $\beta$-H。",
            r"第3步（防检验漏中和）：检验卤离子需在反应液冷却后加过量稀 $\text{HNO}_3$ 酸化再滴 $\text{AgNO}_3$。",
        ),
    )


def _hc_u11_t09_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 复杂药物/天然产物分子与足量 H2、Br2 定量计量
    pool = [
        (r"某天然分子邻羟基苯乙烯的结构为 $\text{HO}-\text{C}_6\text{H}_4-\text{CH}=\text{CH}_2$（$-\text{OH}$ 与 $-\text{CH}=\text{CH}_2$ 处于邻位）。$1\text{ mol}$ 该物质分别与足量 $\text{H}_2$（催化加成）和浓溴水中的 $\text{Br}_2$ 完全反应，最多消耗 $\text{H}_2$ 与 $\text{Br}_2$ 的定量计量分别为：",
         r"$1\text{ mol}$ 2-hydroxystyrene (ortho-$\text{HO}-\text{C}_6\text{H}_4-\text{CH}=\text{CH}_2$) reacts with excess $\text{H}_2$ and aqueous $\text{Br}_2$. Find max moles of $\text{H}_2$ and $\text{Br}_2$ consumed:",
         r"$4\text{ mol H}_2$，$3\text{ mol Br}_2$", r"$4\text{ mol H}_2$, $3\text{ mol Br}_2$",
         [r"$4\text{ mol H}_2$，$1\text{ mol Br}_2$", r"$4\text{ mol H}_2$，$4\text{ mol Br}_2$", r"$3\text{ mol H}_2$，$3\text{ mol Br}_2$"],
         [r"$4\text{ H}_2, 1\text{ Br}_2$", r"$4\text{ H}_2, 4\text{ Br}_2$", r"$3\text{ H}_2, 3\text{ Br}_2$"],
         r"苯环消耗 $3\text{ mol H}_2$、碳碳双键消耗 $1\text{ mol H}_2$，共 $4\text{ mol H}_2$；浓溴水中双键加成消耗 $1\text{ mol Br}_2$，酚羟基只剩 1 个邻位与 1 个对位氢发生取代消耗 $2\text{ mol Br}_2$，共 $3\text{ mol Br}_2$。",
         r"Benzene (3) + alkene (1) = $4\text{ mol H}_2$; alkene $\text{Br}_2$ addition (1) + 2 free ortho/para positions on phenol (2) = $3\text{ mol Br}_2$."),
        (r"天然产物肉桂醛的结构简式为 $\text{C}_6\text{H}_5-\text{CH}=\text{CH}-\text{CHO}$。$1\text{ mol}$ 该物质分别与足量 $\text{H}_2$（催化加成）和溴水中的 $\text{Br}_2$（常温不与苯环和醛基取代）反应，最多消耗 $\text{H}_2$ 与发生加成的 $\text{Br}_2$ 分别为：",
         r"For $1\text{ mol}$ cinnamaldehyde ($\text{C}_6\text{H}_5-\text{CH}=\text{CH}-\text{CHO}$), find max moles of $\text{H}_2$ added and $\text{Br}_2$ added across $\text{C}=\text{C}$:",
         r"$5\text{ mol H}_2$，$1\text{ mol Br}_2$", r"$5\text{ mol H}_2$, $1\text{ mol Br}_2$",
         [r"$4\text{ mol H}_2$，$1\text{ mol Br}_2$", r"$5\text{ mol H}_2$，$4\text{ mol Br}_2$", r"$3\text{ mol H}_2$，$1\text{ mol Br}_2$"],
         [r"$4\text{ H}_2, 1\text{ Br}_2$", r"$5\text{ H}_2, 4\text{ Br}_2$", r"$3\text{ H}_2, 1\text{ Br}_2$"],
         r"催化加氢中苯环消耗 $3\text{ mol H}_2$、碳碳双键消耗 $1\text{ mol H}_2$、醛基（$-\text{CHO}$）消耗 $1\text{ mol H}_2$，共 $5\text{ mol H}_2$；分子无酚羟基且仅碳碳双键与 $\text{Br}_2$ 发生加成反应消耗 $1\text{ mol Br}_2$。",
         r"Benzene (3) + $\text{C}=\text{C}$ (1) + $-\text{CHO}$ (1) = $5\text{ mol H}_2$; only $\text{C}=\text{C}$ undergoes $\text{Br}_2$ addition ($1\text{ mol}$)."),
        (r"某药物中间体结构为邻羟基苯乙炔（$\text{HO}-\text{C}_6\text{H}_4-\text{C}\equiv\text{CH}$，两基团处于邻位）。$1\text{ mol}$ 该物质分别与足量 $\text{H}_2$（催化加成）和足量浓溴水（$\text{Br}_2$）完全反应，最多消耗 $\text{H}_2$ 与 $\text{Br}_2$ 分别为：",
         r"For $1\text{ mol}$ *o*-hydroxyphenylacetylene ($\text{HO}-\text{C}_6\text{H}_4-\text{C}\equiv\text{CH}$), find max moles of $\text{H}_2$ and aqueous $\text{Br}_2$ consumed:",
         r"$5\text{ mol H}_2$，$4\text{ mol Br}_2$", r"$5\text{ mol H}_2$, $4\text{ mol Br}_2$",
         [r"$4\text{ mol H}_2$，$4\text{ mol Br}_2$", r"$5\text{ mol H}_2$，$5\text{ mol Br}_2$", r"$5\text{ mol H}_2$，$2\text{ mol Br}_2$"],
         [r"$4\text{ H}_2, 4\text{ Br}_2$", r"$5\text{ H}_2, 5\text{ Br}_2$", r"$5\text{ H}_2, 2\text{ Br}_2$"],
         r"苯环（$3$）＋碳碳三键（$2$）共消耗 $5\text{ mol H}_2$；浓溴水中三键加成消耗 $2\text{ mol Br}_2$，酚羟基只余 1 个邻位与 1 个对位 H 发生取代消耗 $2\text{ mol Br}_2$，总计 $4\text{ mol Br}_2$。",
         r"Benzene (3) + alkyne (2) = $5\text{ mol H}_2$; alkyne $\text{Br}_2$ addition (2) + 2 open o/p phenol sites (2) = $4\text{ mol Br}_2$."),
    ] if not unseen else [
        (r"防腐剂尼泊金乙酯结构为对羟基苯甲酸乙酯（$\text{HO}-\text{C}_6\text{H}_4-\text{COOCH}_2\text{CH}_3$）。$1\text{ mol}$ 该分子分别与足量 $\text{H}_2$、浓溴水（$\text{Br}_2$）充分反应，最多消耗的 $\text{H}_2$ 与 $\text{Br}_2$ 物质的量分别为：",
         r"For $1\text{ mol}$ ethyl paraben ($p\text{-HO}-\text{C}_6\text{H}_4-\text{COOCH}_2\text{CH}_3$), find max moles of $\text{H}_2$ and $\text{Br}_2$ consumed:",
         r"$3\text{ mol H}_2$，$2\text{ mol Br}_2$", r"$3\text{ mol H}_2$, $2\text{ mol Br}_2$",
         [r"$4\text{ mol H}_2$，$2\text{ mol Br}_2$", r"$3\text{ mol H}_2$，$3\text{ mol Br}_2$", r"$4\text{ mol H}_2$，$3\text{ mol Br}_2$"],
         [r"$4\text{ H}_2, 2\text{ Br}_2$", r"$3\text{ H}_2, 3\text{ Br}_2$", r"$4\text{ H}_2, 3\text{ Br}_2$"],
         r"羧基与酯基中的碳氧双键不与 $\text{H}_2$ 加成，故仅苯环消耗 $3\text{ mol H}_2$；酚羟基对位已被 $-\text{COOCH}_2\text{CH}_3$ 占据，仅 2 个邻位发生溴代取代消耗 $2\text{ mol Br}_2$。",
         r"Ester carbonyl does not hydrogenate ($3\text{ mol H}_2$ for benzene only); phenol has 2 open ortho sites ($2\text{ mol Br}_2$)."),
        (r"对羟基肉桂酸（结构简式为对位 $\text{HO}-\text{C}_6\text{H}_4-\text{CH}=\text{CH}-\text{COOH}$）$1\text{ mol}$ 分别与足量 $\text{H}_2$ 和浓溴水中的 $\text{Br}_2$ 充分反应，最多消耗 $\text{H}_2$ 与 $\text{Br}_2$ 的定量计量分别为：",
         r"For $1\text{ mol}$ *p*-coumaric acid ($p\text{-HO}-\text{C}_6\text{H}_4-\text{CH}=\text{CH}-\text{COOH}$), find max moles of $\text{H}_2$ and $\text{Br}_2$ consumed:",
         r"$4\text{ mol H}_2$，$3\text{ mol Br}_2$", r"$4\text{ mol H}_2$, $3\text{ mol Br}_2$",
         [r"$5\text{ mol H}_2$，$3\text{ mol Br}_2$", r"$4\text{ mol H}_2$，$4\text{ mol Br}_2$", r"$4\text{ mol H}_2$，$1\text{ mol Br}_2$"],
         [r"$5\text{ H}_2, 3\text{ Br}_2$", r"$4\text{ H}_2, 4\text{ Br}_2$", r"$4\text{ H}_2, 1\text{ Br}_2$"],
         r"羧基（$-\text{COOH}$）不与 $\text{H}_2$ 加成，故苯环（$3$）＋ $\text{C}=\text{C}$（$1$）共耗 $4\text{ mol H}_2$；双键加成耗 $1\text{ mol Br}_2$ ＋ 酚羟基 2 个空闲邻位取代耗 $2\text{ mol Br}_2$，共 $3\text{ mol Br}_2$。",
         r"Carboxyl group resists hydrogenation ($3+1=4\text{ mol H}_2$); $\text{C}=\text{C}$ addition (1) + 2 ortho phenol substitutions (2) = $3\text{ mol Br}_2$."),
        (r"对羟基苯乙酮（结构简式为对位 $\text{HO}-\text{C}_6\text{H}_4-\text{COCH}_3$）$1\text{ mol}$ 分别与足量 $\text{H}_2$ 和浓溴水中的 $\text{Br}_2$ 充分反应，最多消耗 $\text{H}_2$ 与 $\text{Br}_2$ 分别为：",
         r"For $1\text{ mol}$ *p*-hydroxyacetophenone ($p\text{-HO}-\text{C}_6\text{H}_4-\text{COCH}_3$), find max moles of $\text{H}_2$ and $\text{Br}_2$ consumed:",
         r"$4\text{ mol H}_2$，$2\text{ mol Br}_2$", r"$4\text{ mol H}_2$, $2\text{ mol Br}_2$",
         [r"$3\text{ mol H}_2$，$2\text{ mol Br}_2$", r"$4\text{ mol H}_2$，$3\text{ mol Br}_2$", r"$5\text{ mol H}_2$，$3\text{ mol Br}_2$"],
         [r"$3\text{ H}_2, 2\text{ Br}_2$", r"$4\text{ H}_2, 3\text{ Br}_2$", r"$5\text{ H}_2, 3\text{ Br}_2$"],
         r"苯环（$3$）＋酮羰基 $-\text{CO}-$（$1$）共消耗 $4\text{ mol H}_2$；酚羟基对位已被乙酰基占据，仅剩 2 个邻位与浓溴水取代消耗 $2\text{ mol Br}_2$。",
         r"Benzene (3) + ketone carbonyl (1) = $4\text{ mol H}_2$; only 2 free ortho positions on the phenol ring take $2\text{ mol Br}_2$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_add_vs_sub_mech_err", "hc_phenol_co2_product_err", "hc_organic_valence_over"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（筛 H2 加成基）：苯环($3$)、$\text{C}=\text{C}$($1$)、$\text{C}\equiv\text{C}$($2$)、醛/酮羰基($1$)可加成；羧基和酯基不与 $\text{H}_2$ 加成。",
            r"第2步（分 Br2 双路径）：碳碳不饱和键与 $\text{Br}_2$ 发生加成；酚羟基邻、对位上有 $\text{H}$ 时才与浓溴水发生取代。",
            r"第3步（逐一数空余位）：务必看清酚羟基的邻、对位是否已被其他取代基占据，避免多算或漏算。",
        ),
    )


def _hc_u12_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #16：乙酸乙酯制备机理（18O 示踪）、加料顺序与饱和 Na2CO3 作用
    pool = [
        (r"实验室制备乙酸乙酯时，若用 $^{18}\text{O}$ 标记乙醇中的氧原子（$\text{CH}_3\text{CH}_2{}^{18}\text{OH}$）与普通乙酸反应，关于制备机理、加料顺序与饱和 $\text{Na}_2\text{CO}_3$ 作用，正确的是：",
         r"In Fischer esterification using $\text{CH}_3\text{CH}_2{}^{18}\text{OH}$, identify the $^{18}\text{O}$ location, reagent mixing order, and saturated $\text{Na}_2\text{CO}_3$ function:",
         r"$^{18}\text{O}$ 全部存在于乙酸乙酯中；加料顺序为先加乙醇再边摇边加浓硫酸，最后加乙酸；饱和 $\text{Na}_2\text{CO}_3$ 吸收乙醇、中和乙酸、降低酯溶解度", r"$^{18}\text{O}$ is in ethyl acetate; add ethanol then conc. $\text{H}_2\text{SO}_4$ then acetic acid; $\text{Na}_2\text{CO}_3$ absorbs ethanol, neutralizes acetic acid, and lowers ester solubility",
         [r"$^{18}\text{O}$ 存在于水分子中；加料时先加浓硫酸再倒入乙醇", r"$^{18}\text{O}$ 存在于乙酸乙酯中；可用 $\text{NaOH}$ 溶液代替饱和 $\text{Na}_2\text{CO}_3$ 溶液", r"导管末端应深入饱和 $\text{Na}_2\text{CO}_3$ 溶液液面以下以充分吸收乙酸乙酯"],
         [r"$^{18}\text{O}$ ends up in water; add ethanol into conc. $\text{H}_2\text{SO}_4$", r"Replace $\text{Na}_2\text{CO}_3$ with strong NaOH", r"Submerge delivery tube below $\text{Na}_2\text{CO}_3$ surface"],
         r"酯化反应机理为“酸脱羟基醇脱氢”，故乙醇中的 $^{18}\text{O}$ 进入酯中；稀酸原则为密度大的浓硫酸慢加进乙醇中防飞溅；不能用强碱 $\text{NaOH}$ 防止酯水解；导管不可伸入液面以下防倒吸。",
         r"Acetic acid loses $-\text{OH}$ while ethanol loses $-\text{H}$, retaining $^{18}\text{O}$ in ethyl acetate."),
        (r"在乙酸乙酯制备实验中，若用 $^{18}\text{O}$ 标记乙酸羧基羟基氧（$\text{CH}_3\text{CO}^{18}\text{OH}$）与普通乙醇反应，关于断键机理及试剂加料顺序判断正确的是：",
         r"Using $^{18}\text{O}$-labeled acetic acid ($\text{CH}_3\text{CO}^{18}\text{OH}$) in Fischer esterification, identify the $^{18}\text{O}$ product and mixing order:",
         r"$^{18}\text{O}$ 进入生成的 $\text{H}_2{}^{18}\text{O}$ 水分子中；先在大试管中加入乙醇，边振荡边缓慢加入浓硫酸并冷却，再加入乙酸和碎瓷片", r"$^{18}\text{O}$ enters $\text{H}_2{}^{18}\text{O}$; add ethanol first, slowly add conc. $\text{H}_2\text{SO}_4$ with cooling, then add acetic acid",
         [r"$^{18}\text{O}$ 保留在乙酸乙酯中，因为乙酸只脱氢原子", r"先向试管加入浓硫酸，再逐滴加入无水乙醇和乙酸", r"乙酸和乙醇按 $1:1$ 恰好反应，无需加入浓硫酸即可快速完成"],
         [r"$^{18}\text{O}$ stays in ethyl acetate", r"Add conc. $\text{H}_2\text{SO}_4$ first then ethanol", r"Esterification finishes rapidly without $\text{H}_2\text{SO}_4$"],
         r"酸脱羟基（$-^{18}\text{OH}$）与醇羟基氢结合生成 $\text{H}_2{}^{18}\text{O}$；浓硫酸密度大且稀释强放热，必须将其缓缓注入乙醇中。",
         r"The acid loses its $-\text{OH}$ group into $\text{H}_2{}^{18}\text{O}$; add dense conc. $\text{H}_2\text{SO}_4$ slowly into ethanol."),
        (r"在乙酸乙酯实验后处理中，收集试管内使用饱和 $\text{Na}_2\text{CO}_3$ 溶液的三大核心作用及分液操作判断正确的是：",
         r"Which description of saturated $\text{Na}_2\text{CO}_3$ functions and phase separation in ethyl acetate prep is completely accurate?",
         r"溶解挥发出的乙醇、中和乙酸转化为乙酸钠溶液、降低乙酸乙酯溶解度使其在最上层油状分层，可用分液漏斗分出上层液体", r"Dissolves ethanol, neutralizes acetic acid, lowers ester solubility so ethyl acetate forms the upper oil layer for separatory funnel",
         [r"饱和 $\text{Na}_2\text{CO}_3$ 与乙酸乙酯反应生成沉淀以便过滤分离", r"乙酸乙酯密度大于水，应从分液漏斗下口放出收集", r"用饱和食盐水代替饱和 $\text{Na}_2\text{CO}_3$ 也能高效中和挥发出的乙酸"],
         [r"Forms a solid ester precipitate", r"Ethyl acetate sinks below aqueous layer", r"Brine neutralizes acetic acid equally well"],
         r"乙酸乙酯密度小于水（上层油状液体），饱和 $\text{Na}_2\text{CO}_3$ 具有溶乙醇、除乙酸、降酯溶三重作用，分离时上层液体应从分液漏斗上口倒出。",
         r"Ethyl acetate floats on top of saturated $\text{Na}_2\text{CO}_3$, which removes ethanol/acetic acid and salts out the ester."),
    ] if not unseen else [
        (r"在实验室制备并提纯乙酸乙酯的操作细节中，下列关于防暴沸、温度与饱和 $\text{Na}_2\text{CO}_3$ 作用的说法错误的是（找出错误项）：",
         r"Which statement about boiling chips, setup, and saturated $\text{Na}_2\text{CO}_3$ in ethyl acetate prep is incorrect?",
         r"饱和 $\text{Na}_2\text{CO}_3$ 溶液可以与乙酸乙酯反应并将其转化为易溶的乙酸钠盐", r"Saturated $\text{Na}_2\text{CO}_3$ reacts with ethyl acetate to hydrolyze it into soluble sodium acetate",
         [r"反应试管中加入碎瓷片以防止加热时液体暴沸，浓硫酸既作催化剂又作吸水剂", r"反应需采用小火缓慢加热以减少乙醇和乙酸挥发，提高产率", r"长导管末端置于饱和 $\text{Na}_2\text{CO}_3$ 溶液液面上方以防止倒吸"],
         [r"Add boiling chips to prevent bumping; conc. $\text{H}_2\text{SO}_4$ acts as catalyst and dehydrating agent", r"Gentle heating minimizes reactant volatilization", r"Keep tube tip above $\text{Na}_2\text{CO}_3$ surface to avoid suck-back"],
         r"饱和 $\text{Na}_2\text{CO}_3$ 碱性温和，仅中和挥发出的乙酸并溶解乙醇、降低乙酸乙酯溶解度以利于分层，不会像强碱 $\text{NaOH}$ 那样导致乙酸乙酯大量水解。",
         r"Mild $\text{Na}_2\text{CO}_3$ neutralizes acetic acid and salts out the ester rather than hydrolyzing it like NaOH."),
        (r"关于乙酸乙酯制备与分离过程中试剂作用及实验安全操作的说法，存在科学错误（不正确）的是：",
         r"Which statement on reagent roles and lab safety in preparing and isolating ethyl acetate is incorrect?",
         r"配制混合液时应先向大试管倒入乙酸与浓硫酸，最后再加入无水乙醇", r"Add acetic acid and conc. $\text{H}_2\text{SO}_4$ to the tube first, then pour in anhydrous ethanol last",
         [r"酯化反应是可逆反应，适当增大乙醇的用量可提高乙酸的平衡转化率", r"浓硫酸既作催化剂加快反应速率，又吸收生成的水促使平衡正移", r"用饱和 $\text{Na}_2\text{CO}_3$ 溶液吸收产物时导管口不能插入液面下，以防倒吸"],
         [r"Excess ethanol boosts equilibrium conversion of acetic acid", r"Conc. $\text{H}_2\text{SO}_4$ acts as catalyst and dehydrating agent", r"Keep delivery tube tip above $\text{Na}_2\text{CO}_3$ surface"],
         r"浓硫酸密度远大于乙醇且溶于水/醇大量放热，正确加料顺序为先加乙醇（或乙醇和乙酸后），再沿壁缓慢加浓硫酸并摇匀，不可先放浓硫酸。",
         r"Add dense conc. $\text{H}_2\text{SO}_4$ slowly into ethanol/acetic acid rather than pouring ethanol onto conc. acid."),
        (r"下列关于乙酸乙酯制备机理（$^{18}\text{O}$ 示踪）及产物提纯的陈述中，错误的是（找出错误项）：",
         r"Which claim regarding $^{18}\text{O}$ isotope tracing and purification in ethyl acetate synthesis is incorrect?",
         r"将反应液改为先加入过量 $\text{NaOH}$ 溶液洗涤再分液，可比饱和 $\text{Na}_2\text{CO}_3$ 溶液获得更高产率的乙酸乙酯", r"Washing the distillate with excess strong $\text{NaOH}$ gives higher ethyl acetate yield than saturated $\text{Na}_2\text{CO}_3$",
         [r"使用 $\text{CH}_3\text{CH}_2{}^{18}\text{OH}$ 进行酯化时，产物水分子中不含 $^{18}\text{O}$", r"加入沸石的目的是防止混合液受热剧烈暴沸", r"用分液漏斗分离上层乙酸乙酯时，下层水相从下口放出，上层油相从上口倒出"],
         [r"$\text{H}_2\text{O}$ contains no $^{18}\text{O}$ when starting from $\text{CH}_3\text{CH}_2{}^{18}\text{OH}$", r"Boiling chips prevent violent bumping", r"Drain aqueous bottom layer and pour ester from top"],
         r"$\text{NaOH}$ 碱性强会催化乙酸乙酯发生彻底水解反应（生成乙酸钠和乙醇），导致酯几乎全部损失，因此只能使用温和的饱和 $\text{Na}_2\text{CO}_3$ 溶液。",
         r"Strong $\text{NaOH}$ hydrolyzes ethyl acetate irreversibly, destroying product yield."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_ethanol_ester_bond_err", "hc_exp_gas_purify_order", "hc_atom_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（记断键机理）：乙酸脱去 $-\text{OH}$、乙醇脱去 $-\text{H}$（即醇的氧原子保留在生成的酯分子中）。",
            r"第2步（严控加料序）：先加乙醇 $\to$ 慢慢加入浓 $\text{H}_2\text{SO}_4$ 并冷却混匀 $\to$ 再加乙酸与碎瓷片。",
            r"第3步（析饱和碳酸钠）：吸收乙醇、中和乙酸、降低酯溶解度利于分层，且导管不插入液面防倒吸。",
        ),
    )


def _hc_u12_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 逆合成分析法（目标分子拆键反推原料）设计 3–5 步常规有机合成路线
    pool = [
        (r"以乙烯（$\text{CH}_2=\text{CH}_2$）为唯一有机原料，运用逆合成分析法合成乙二酸乙二酯（环酯），最合理的合成路线顺序是：",
         r"Using retrosynthesis from ethene ($\text{CH}_2=\text{CH}_2$) to ethylene oxalate (cyclic ester), which synthetic route is correct?",
         r"$\text{CH}_2=\text{CH}_2 \xrightarrow{\text{Br}_2} \text{CH}_2\text{BrCH}_2\text{Br} \xrightarrow{\text{NaOH/H}_2\text{O},\Delta} \text{HOCH}_2\text{CH}_2\text{OH} \xrightarrow[\text{O}_2/\text{Cu}\to\text{O}_2]{\text{分步氧化}} \text{HOOC}-\text{COOH} \xrightarrow[\text{浓}\text{H}_2\text{SO}_4,\Delta]{\text{乙二醇}}$ 乙二酸乙二酯", r"$\text{C}_2\text{H}_4 \xrightarrow{\text{Br}_2} \text{CH}_2\text{BrCH}_2\text{Br} \xrightarrow{\text{aq. NaOH}} \text{HOCH}_2\text{CH}_2\text{OH} \xrightarrow{\text{oxidize}} \text{HOOC}-\text{COOH} \xrightarrow{\text{esterify}}$ cyclic ester",
         [r"$\text{CH}_2=\text{CH}_2 \xrightarrow{\text{Br}_2} \text{CH}_2\text{BrCH}_2\text{Br} \xrightarrow{\text{NaOH醇溶液},\Delta} \text{HOCH}_2\text{CH}_2\text{OH}$", r"直接用乙烯催化氧化生成乙二酸后与乙醇酯化", r"$\text{CH}_2\text{BrCH}_2\text{Br}$ 水解后直接与稀硫酸混合酯化"],
         [r"Uses ethanolic NaOH instead of aqueous NaOH for hydrolysis", r"Direct oxidation of ethene to oxalic acid then ethanol", r"Uses dilute $\text{H}_2\text{SO}_4$ for esterification"],
         r"逆合成拆解目标环酯为乙二醇与乙二酸；乙二醇可连续催化氧化为乙二醛进而氧化为乙二酸，而 1,2-二溴乙烷必须在 $\text{NaOH}$ 水溶液（而非醇溶液）中水解得乙二醇。",
         r"Cleaving the cyclic ester gives ethylene glycol + oxalic acid; dibromoethane requires aqueous NaOH to hydrolyze into the diol."),
        (r"以乙烯（$\text{CH}_2=\text{CH}_2$）为唯一有机原料，运用逆合成分析法合成乙酸乙酯（$\text{CH}_3\text{COOCH}_2\text{CH}_3$），下列步骤及反应条件完全合理的是：",
         r"Using retrosynthesis from ethene ($\text{CH}_2=\text{CH}_2$) as the sole organic feedstock to ethyl acetate, which 3-step route is valid?",
         r"$\text{CH}_2=\text{CH}_2 \xrightarrow[\text{催化剂},\Delta]{\text{H}_2\text{O}} \text{CH}_3\text{CH}_2\text{OH} \xrightarrow[\text{O}_2]{\text{分步氧化}} \text{CH}_3\text{COOH} \xrightarrow[\text{浓}\text{H}_2\text{SO}_4,\Delta]{\text{CH}_3\text{CH}_2\text{OH}} \text{CH}_3\text{COOCH}_2\text{CH}_3$", r"$\text{C}_2\text{H}_4 \xrightarrow{\text{H}_2\text{O}} \text{EtOH} \xrightarrow{\text{oxidize}} \text{AcOH} \xrightarrow[\text{conc. H}_2\text{SO}_4]{\text{EtOH}} \text{AcOEt}$",
         [r"乙烯与 $\text{Br}_2$ 加成后再与 $\text{NaOH}$ 醇溶液反应直接得到乙醇", r"乙醇一步与 $\text{Na}_2\text{CO}_3$ 混合即可酯化生成乙酸乙酯", r"乙烯直接与水在稀硫酸催化下常温加成一步生成乙酸"],
         [r"Dibromoethane + ethanolic NaOH yields ethanol", r"Ethanol esterifies directly with $\text{Na}_2\text{CO}_3$", r"Hydration of ethene gives acetic acid directly"],
         r"逆合成反推乙酸乙酯需乙酸和乙醇：乙烯水化得乙醇，部分乙醇氧化为乙醛进而氧化为乙酸，最后在浓硫酸加热下酯化。",
         r"Retrosynthesis splits ethyl acetate into ethanol + acetic acid; ethene hydrates to ethanol, part oxidizes to acetic acid, then esterifies."),
        (r"以 1-溴丙烷（$\text{CH}_3\text{CH}_2\text{CH}_2\text{Br}$）为原料，运用逆合成分析法实现官能团转位合成 $2$-溴丙烷（$\text{CH}_3\text{CHBrCH}_3$），最简捷可靠的路线是：",
         r"Using retrosynthesis to convert 1-bromopropane into 2-bromopropane, which short route is chemically sound?",
         r"$\text{CH}_3\text{CH}_2\text{CH}_2\text{Br} \xrightarrow{\text{NaOH醇溶液},\Delta} \text{CH}_3\text{CH}=\text{CH}_2 \xrightarrow{\text{HBr},\text{马氏规则加成}} \text{CH}_3\text{CHBrCH}_3$", r"$\text{CH}_3\text{CH}_2\text{CH}_2\text{Br} \xrightarrow{\text{ethanolic NaOH, }\Delta} \text{propene} \xrightarrow{\text{HBr}} 2\text{-bromopropane}$",
         [r"$\text{CH}_3\text{CH}_2\text{CH}_2\text{Br} \xrightarrow{\text{NaOH水溶液},\Delta} \text{CH}_3\text{CH}=\text{CH}_2 \xrightarrow{\text{Br}_2} \text{CH}_3\text{CHBrCH}_3$", r"直接用 $\text{NaOH}$ 水溶液加热即可使溴原子从 1 号碳重排到 2 号碳", r"先用浓硫酸直接消去再与 $\text{Br}_2$ 加成得 2-溴丙烷"],
         [r"Uses aqueous NaOH to form propene and $\text{Br}_2$ for HBr", r"Direct bromo migration in aqueous NaOH", r"Adds $\text{Br}_2$ instead of HBr"],
         r"先用 $\text{NaOH}$ 醇溶液加热消去得丙烯，再按马氏规则（H 加在含 H 较多的端碳上）与 $\text{HBr}$ 加成即可将 $-\text{Br}$ 定位引入 2 号碳。",
         r"Ethanolic NaOH eliminates to propene, followed by Markovnikov addition of HBr to place Br at C-2."),
    ] if not unseen else [
        (r"以甲苯（$\text{C}_6\text{H}_5-\text{CH}_3$）为原料合成对氨基苯甲酸（$\text{H}_2\text{N}-\text{C}_6\text{H}_4-\text{COOH}$），运用逆合成分析法避免 $-\text{NH}_2$ 在氧化步骤被破坏，最优顺序为：",
         r"Synthesize *p*-aminobenzoic acid ($\text{H}_2\text{N}-\text{C}_6\text{H}_4-\text{COOH}$) from toluene without destroying $-\text{NH}_2$ during oxidation:",
         r"甲苯先硝化引入对位 $-\text{NO}_2$ $\to$ 酸性 $\text{KMnO}_4$ 氧化 $-\text{CH}_3$ 为 $-\text{COOH}$ $\to$ 还原 $-\text{NO}_2$ 为 $-\text{NH}_2$", r"Nitrate toluene $\to$ oxidize $-\text{CH}_3$ with $\text{KMnO}_4$ $\to$ reduce $-\text{NO}_2$ to $-\text{NH}_2$",
         [r"甲苯先硝化 $\to$ 立即将 $-\text{NO}_2$ 还原为 $-\text{NH}_2$ $\to$ 再用酸性 $\text{KMnO}_4$ 氧化 $-\text{CH}_3$", r"甲苯先氧化为苯甲酸 $\to$ 再直接硝化引入对位取代基", r"先用 $\text{NaOH}$ 醇溶液处理甲苯再硝化"],
         [r"Reduce $-\text{NO}_2$ to $-\text{NH}_2$ before $\text{KMnO}_4$ oxidation", r"Oxidize first then nitrate", r"Treat toluene with ethanolic NaOH"],
         r"$-\text{CH}_3$ 是邻对位定位基故先硝化得对硝基甲苯；先保留耐氧化的 $-\text{NO}_2$ 再氧化 $-\text{CH}_3$ 为 $-\text{COOH}$，最后把 $-\text{NO}_2$ 还原为易被氧化的 $-\text{NH}_2$。",
         r"Nitration first puts $-\text{NO}_2$ para; oxidizing $-\text{CH}_3$ before reducing $-\text{NO}_2$ avoids oxidizing the sensitive $-\text{NH}_2$ group."),
        (r"以苯酚（$\text{C}_6\text{H}_5\text{OH}$）合成水杨酸甲酯（冬青油，邻羟基苯甲酸甲酯），已知 $-\text{OH}$ 易被氧化、引入羧基需先羧基化或衍生，而在逆合成分析法中由水杨酸制水杨酸甲酯且避免酚羟基酯化（保护/选择性酯化）的最合理条件是：",
         r"In retrosynthesis converting salicylic acid ($o\text{-HO}-\text{C}_6\text{H}_4-\text{COOH}$) cleanly to methyl salicylate ($o\text{-HO}-\text{C}_6\text{H}_4-\text{COOCH}_3$), which esterification step is right?",
         r"水杨酸与过量甲醇（$\text{CH}_3\text{OH}$）在浓 $\text{H}_2\text{SO}_4$ 催化、加热条件下发生酯化反应", r"Heat salicylic acid with excess $\text{CH}_3\text{OH}$ and conc. $\text{H}_2\text{SO}_4$",
         [r"水杨酸与 $\text{CH}_3\text{OH}$ 反应同时使酚羟基与甲醇生成醚和水杨酸甲酯混合物无法反应", r"用 $\text{NaOH}$ 水溶液催化水杨酸与甲醇共热酯化", r"必须先将 $-\text{COOH}$ 还原为 $-\text{CH}_2\text{OH}$ 再与乙酸反应"],
         [r"Phenolic OH esterifies directly with methanol faster than COOH", r"Use aqueous NaOH to catalyze esterification", r"Reduce COOH before esterifying"],
         r"只有羧酸能与醇（$\text{CH}_3\text{OH}$）发生浓硫酸催化酯化反应，酚羟基不与醇发生酯化，因此反应专一生成水杨酸甲酯。",
         r"Carboxylic acids esterify with methanol under acid catalysis, whereas phenolic $-\text{OH}$ does not esterify with alcohols."),
        (r"以丙酮（$\text{CH}_3\text{COCH}_3$）与必要无机试剂为原料，运用逆合成分析法合成聚丙烯（$-(\text{CH}_2-\text{CH(CH}_3))_n-$），最可靠的合成路径是：",
         r"Using retrosynthesis from acetone ($\text{CH}_3\text{COCH}_3$) to polypropylene, which route is chemically sound?",
         r"丙酮 $\xrightarrow[\text{催化剂},\Delta]{\text{H}_2} \text{CH}_3\text{CH(OH)CH}_3 \xrightarrow[\text{浓}\text{H}_2\text{SO}_4,\Delta]{\text{消去}} \text{CH}_3\text{CH}=\text{CH}_2 \xrightarrow{\text{催化剂加聚}}$ 聚丙烯", r"Acetone $\xrightarrow{\text{H}_2}$ 2-propanol $\xrightarrow{\text{conc. H}_2\text{SO}_4, \Delta}$ propene $\xrightarrow{\text{polymerize}}$ polypropylene",
         [r"丙酮 $\xrightarrow{\text{NaOH醇溶液},\Delta}$ 丙烯 $\to$ 聚丙烯", r"丙酮直接用酸性 $\text{KMnO}_4$ 氧化得丙烯再缩聚", r"2-丙醇在 $\text{NaOH}$ 水溶液加热下发生消去得丙烯"],
         [r"Acetone undergoes direct elimination in ethanolic NaOH", r"Oxidize acetone to propene", r"2-Propanol eliminates in aqueous NaOH"],
         r"酮羰基加 $\text{H}_2$ 还原得仲醇（2-丙醇），再经浓硫酸加热醇消去得丙烯单体，最后发生碳碳双键加聚反应制得聚丙烯。",
         r"Hydrogenating acetone gives 2-propanol, which dehydrates in hot conc. $\text{H}_2\text{SO}_4$ to propene for addition polymerization."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_haloalkane_sub_elim_swap", "hc_amide_hydrolysis_medium", "hc_phenol_co2_product_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（目标拆键逆推）：从目标分子的酯键、肽键或官能团反向切开，确定直接前体原料。",
            r"第2步（选准转换条件）：严格区分卤代烃水碱水解（得醇）与醇碱消去（得烯），及浓硫酸酯化条件。",
            r"第3步（排好官能团序）：易被氧化基团（如氨基、酚羟基）须放在强氧化步骤之后引入或加以保护。",
        ),
    )


def _hc_u13_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # “先除杂后干燥”与酸碱/氧化还原干燥剂匹配
    pool = [
        (r"实验室制备并收集纯净干燥的 $\text{Cl}_2$（含少量 $\text{HCl}$ 气体与水蒸气），遵循“先除杂后干燥”原则及干燥剂匹配规则，气体依次通过的两个洗气瓶所盛试剂应为：",
         r"To obtain pure dry $\text{Cl}_2$ (contaminated with $\text{HCl}$ and $\text{H}_2\text{O}$), what is the correct reagent order following purify before drying?",
         r"先通过饱和食盐水，再通过浓硫酸", r"Saturated $\text{NaCl}$ solution first, then concentrated $\text{H}_2\text{SO}_4$ (dries)",
         [r"先通过浓硫酸，再通过饱和食盐水", r"先通过饱和 $\text{NaHCO}_3$ 溶液，再通过碱石灰干燥", r"先通过饱和食盐水，再通过无水 $\text{CaCl}_2$ 和碱石灰混装管"],
         [r"Conc. $\text{H}_2\text{SO}_4$ first then saturated brine", r"Saturated $\text{NaHCO}_3$ then soda lime", r"Saturated brine then soda lime"],
         r"若先干燥再通过水溶液洗气会重新混入水蒸气，故必须“先除杂后干燥”；$\text{Cl}_2$ 呈酸性不能用碱性干燥剂碱石灰，应用浓硫酸；饱和食盐水抑制 $\text{Cl}_2$ 溶解并吸收极易溶的 $\text{HCl}$。",
         r"Drying last prevents re-introducing water vapor; $\text{Cl}_2$ is acidic so conc. $\text{H}_2\text{SO}_4$ is used instead of soda lime."),
        (r"实验室用大理石与稀盐酸制取纯净干燥的 $\text{CO}_2$（含少量 $\text{HCl}$ 与水蒸气），依据“先除杂后干燥”与干燥剂兼容原则，试剂先后顺序正确的是：",
         r"To purify and dry $\text{CO}_2$ (containing $\text{HCl}$ and $\text{H}_2\text{O}$) following purify before drying, select the reagent sequence:",
         r"先通过饱和 $\text{NaHCO}_3$ 溶液，再通过浓 $\text{H}_2\text{SO}_4$", r"Saturated $\text{NaHCO}_3$ solution first, then conc. $\text{H}_2\text{SO}_4$ (dries)",
         [r"先通过浓 $\text{H}_2\text{SO}_4$ 干燥，再通过饱和 $\text{NaHCO}_3$ 溶液", r"先通过饱和 $\text{Na}_2\text{CO}_3$ 溶液除 $\text{HCl}$，再用碱石灰干燥", r"先通过 $\text{NaOH}$ 溶液除 $\text{HCl}$，再通过无水 $\text{CaCl}_2$ 干燥"],
         [r"Conc. $\text{H}_2\text{SO}_4$ first then saturated $\text{NaHCO}_3$", r"Use $\text{Na}_2\text{CO}_3$ and soda lime", r"Use NaOH solution to remove HCl"],
         r"$\text{Na}_2\text{CO}_3$ 与 $\text{NaOH}$ 均会吸收 $\text{CO}_2$，应选饱和 $\text{NaHCO}_3$ 除 $\text{HCl}$；且必须在干燥（浓 $\text{H}_2\text{SO}_4$，不能用碱石灰）前完成水溶液除杂。",
         r"Saturated $\text{NaHCO}_3$ traps HCl without absorbing $\text{CO}_2$, and drying with conc. $\text{H}_2\text{SO}_4$ must follow aqueous washing."),
        (r"用锌粒与稀盐酸制取并收集纯净干燥的 $\text{H}_2$（混有 $\text{HCl}$ 和水蒸气），遵循“先除杂后干燥”原则，合理的试剂组合顺序是：",
         r"To collect pure dry $\text{H}_2$ from Zn + HCl (contaminated with $\text{HCl}$ and $\text{H}_2\text{O}$) following purify before drying, select the sequence:",
         r"先通过水或 $\text{NaOH}$ 溶液，再通过浓硫酸或碱石灰", r"Pass through $\text{NaOH}$ solution first to trap $\text{HCl}$, then conc. $\text{H}_2\text{SO}_4$ or soda lime to dry",
         [r"先通过浓硫酸干燥，再通过水吸收 $\text{HCl}$", r"直接通入无水 $\text{CaCl}_2$ 干燥，无需除去 $\text{HCl}$", r"先通过酸性 $\text{KMnO}_4$ 溶液，再通过碱石灰"],
         [r"Conc. $\text{H}_2\text{SO}_4$ first then water trap", r"Dry directly without removing HCl", r"Acidic $\text{KMnO}_4$ first without drying order"],
         r"先湿法除杂 $\text{HCl}$ 再干燥，可防止干燥后的气体重新带出水蒸气；$\text{H}_2$ 为中性还原性气体但不与浓硫酸或碱石灰在常温下反应。",
         r"Wash out HCl first in aqueous trap, then dry with conc. $\text{H}_2\text{SO}_4$ or soda lime."),
    ] if not unseen else [
        (r"下列气体净化干燥方案中，遵循“先除杂后干燥”与干燥剂选择禁区且完全可行的是：",
         r"Which gas purification & drying plan correctly respects purify before drying and drying-agent incompatibilities?",
         r"$\text{NH}_3$：用碱石灰（$\text{NaOH}/\text{CaO}$）干燥；$\text{CO}_2$：先过饱和 $\text{NaHCO}_3$ 溶液，再过浓 $\text{H}_2\text{SO}_4$", r"$\text{NH}_3$: soda lime; $\text{CO}_2$: saturated $\text{NaHCO}_3$ first, then conc. $\text{H}_2\text{SO}_4$",
         [r"$\text{NH}_3$：直接用无水 $\text{CaCl}_2$ 或浓硫酸干燥", r"$\text{H}_2\text{S}$：直接通入浓硫酸中干燥", r"$\text{SO}_2$：先过浓硫酸干燥，再过饱和 $\text{NaHSO}_3$ 溶液除杂"],
         [r"Dry $\text{NH}_3$ with anhydrous $\text{CaCl}_2$ or conc. $\text{H}_2\text{SO}_4$", r"Dry $\text{H}_2\text{S}$ with conc. $\text{H}_2\text{SO}_4$", r"Dry $\text{SO}_2$ first then pass through $\text{NaHSO}_3$ solution"],
         r"无水 $\text{CaCl}_2$ 会与 $\text{NH}_3$ 生成 $\text{CaCl}_2\cdot 8\text{NH}_3$，浓 $\text{H}_2\text{SO}_4$ 会吸收 $\text{NH}_3$ 且能氧化还原性气体 $\text{H}_2\text{S}/\text{HI}$，均属干燥剂禁区；必须先用溶液除杂再干燥。",
         r"$\text{CaCl}_2$ complexes $\text{NH}_3$, and conc. $\text{H}_2\text{SO}_4$ oxidizes $\text{H}_2\text{S}$. Purify in aqueous trap before drying."),
        (r"电石（含杂质 $\text{CaS}、\text{Ca}_3\text{P}_2$）与水制取乙炔（$\text{C}_2\text{H}_2$）时混有 $\text{H}_2\text{S}、\text{PH}_3$ 及水蒸气。按“先除杂后干燥”制备纯净干燥乙炔，应选：",
         r"Acetylene from calcium carbide contains $\text{H}_2\text{S}$, $\text{PH}_3$, and $\text{H}_2\text{O}$. Following purify before drying, select the valid reagent sequence:",
         r"先通过足量 $\text{CuSO}_4$ 溶液除去 $\text{H}_2\text{S}$ 与 $\text{PH}_3$，再通过碱石灰干燥", r"Pass through aqueous $\text{CuSO}_4$ first, then dry over soda lime",
         [r"先通过碱石灰干燥，再通过 $\text{CuSO}_4$ 溶液除杂", r"先通过酸性 $\text{KMnO}_4$ 溶液除 $\text{H}_2\text{S}$，再通过浓硫酸干燥", r"直接通入溴水中既除杂又干燥"],
         [r"Soda lime first then $\text{CuSO}_4$ solution", r"Wash with acidic $\text{KMnO}_4$ then dry", r"Pass through bromine water to purify and dry"],
         r"$\text{CuSO}_4$ 溶液能沉淀 $\text{H}_2\text{S}$（$\text{CuS}\downarrow$）和吸收 $\text{PH}_3$ 且不与乙炔反应（酸性 $\text{KMnO}_4$ 和溴水会氧化或加成消耗乙炔），洗气后需再经干燥。",
         r"Aqueous $\text{CuSO}_4$ removes $\text{H}_2\text{S}$ and $\text{PH}_3$ without attacking acetylene, followed by drying."),
        (r"欲除去 $\text{SO}_2$ 气体中混有的少量 $\text{HCl}$ 与水蒸气，下列遵守“先除杂后干燥”及干燥剂禁区原则的正确操作是：",
         r"To obtain pure dry $\text{SO}_2$ contaminated with $\text{HCl}$ and $\text{H}_2\text{O}$, which setup follows purify before drying and compatibility rules?",
         r"先通过饱和 $\text{NaHSO}_3$ 溶液除去 $\text{HCl}$，再通过浓 $\text{H}_2\text{SO}_4$（或 $\text{P}_4\text{O}_{10}$）干燥", r"Pass through saturated $\text{NaHSO}_3$ solution first, then dry with conc. $\text{H}_2\text{SO}_4$",
         [r"先通过浓 $\text{H}_2\text{SO}_4$ 干燥，再通过饱和 $\text{NaHSO}_3$ 溶液", r"先通过饱和 $\text{Na}_2\text{SO}_3$ 溶液，再用碱石灰干燥", r"先通过饱和 $\text{NaHCO}_3$ 溶液，再过浓硫酸"],
         [r"Conc. $\text{H}_2\text{SO}_4$ first then $\text{NaHSO}_3$ solution", r"Saturated $\text{Na}_2\text{SO}_3$ then soda lime", r"$\text{NaHCO}_3$ solution"],
         r"饱和 $\text{NaHSO}_3$ 抑制 $\text{SO}_2$ 溶解且将 $\text{HCl}$ 转为 $\text{SO}_2$（用 $\text{Na}_2\text{SO}_3$ 会吸收 $\text{SO}_2$，用 $\text{NaHCO}_3$ 会放出 $\text{CO}_2$）；干燥 $\text{SO}_2$ 用浓硫酸（与 $+6$ 价 S 不反应）且排在洗气之后。",
         r"Saturated $\text{NaHSO}_3$ traps HCl without absorbing $\text{SO}_2$ or releasing $\text{CO}_2$; dry afterward with conc. $\text{H}_2\text{SO}_4$."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_exp_gas_purify_order", "hc_cl2_water_bleach_err", "hc_airtight_check_err"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定先湿后干序）：只要用溶液洗气除杂，就必须排在干燥步骤之前（固体加热除杂则视产物决定）。",
            r"第2步（避酸碱反应禁区）：酸性干燥剂（浓 $\text{H}_2\text{SO}_4$、$\text{P}_4\text{O}_{10}$）不干 $\text{NH}_3$；碱性干燥剂（碱石灰）不干 $\text{Cl}_2/\text{SO}_2/\text{CO}_2$。",
            r"第3步（避氧化还原与络合）：浓 $\text{H}_2\text{SO}_4$ 不干 $\text{H}_2\text{S}/\text{HI}/\text{HBr}$，无水 $\text{CaCl}_2$ 不干 $\text{NH}_3$。",
        ),
    )


def _hc_u13_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 酸浸/碱浸/氧化焙烧离子方程式书写及影响浸出率因素
    pool = [
        (r"化工流程题中常用稀硫酸与双氧水（$\text{H}_2\text{O}_2$）协同酸浸废铜渣，并在较高浸出率前提下严格控制反应温度不宜过高，正确的离子方程式及控温原因分别是：",
         r"In acid leaching of Cu scrap using dilute $\text{H}_2\text{SO}_4$ and $\text{H}_2\text{O}_2$, identify the balanced ionic equation and reason for limiting temperature:",
         r"$\text{Cu} + \text{H}_2\text{O}_2 + 2\text{H}^+ = \text{Cu}^{2+} + 2\text{H}_2\text{O}$；温度过高会导致 $\text{H}_2\text{O}_2$ 剧烈受热分解而降低浸出率", r"$\text{Cu} + \text{H}_2\text{O}_2 + 2\text{H}^+ = \text{Cu}^{2+} + 2\text{H}_2\text{O}$; high temperature decomposes $\text{H}_2\text{O}_2$, lowering leaching yield",
         [r"$\text{Cu} + \text{H}_2\text{O}_2 + 2\text{H}^+ = \text{Cu}^{2+} + \text{H}_2\uparrow + \text{O}_2\uparrow$；温度越高反应速率越快所以浸出率一定一直升高", r"$\text{Cu} + \text{H}_2\text{O}_2 = \text{Cu}^{2+} + 2\text{OH}^-$；酸性条件下 $\text{H}_2\text{O}_2$ 不会分解", r"$\text{Cu} + \text{H}_2\text{O}_2 + \text{H}^+ = \text{Cu}^{2+} + 2\text{H}_2\text{O}$"],
         [r"Evolves $\text{H}_2$ and $\text{O}_2$; raising T continuously increases leaching", r"Forms $\text{OH}^-$ in acidic leaching", r"Unbalanced charges"],
         r"酸性 $\text{H}_2\text{O}_2$ 氧化 $\text{Cu}$ 生成 $\text{Cu}^{2+}$ 与 $\text{H}_2\text{O}$，电荷守恒（$+2=+2$）；酸浸需在升温提速与“高温导致 $\text{H}_2\text{O}_2$ 分解/$\text{HCl}$ 挥发”之间取最优温度窗口。",
         r"Acidic $\text{H}_2\text{O}_2$ oxidizes Cu cleanly to $\text{Cu}^{2+}$ and $\text{H}_2\text{O}$, but overheating decomposes $\text{H}_2\text{O}_2$."),
        (r"在工业酸浸软锰矿（主含 $\text{MnO}_2$）时常加入 $\text{H}_2\text{C}_2\text{O}_4$（或 $\text{FeSO}_4$）协同稀硫酸将锰元素浸出为 $\text{Mn}^{2+}$，关于酸浸离子方程式与提高浸出率措施正确的是：",
         r"In reductive acid leaching of pyrolusite ($\text{MnO}_2$) using $\text{FeSO}_4$ and dilute $\text{H}_2\text{SO}_4$, identify the balanced equation and leaching optimization:",
         r"$\text{MnO}_2 + 2\text{Fe}^{2+} + 4\text{H}^+ = \text{Mn}^{2+} + 2\text{Fe}^{3+} + 2\text{H}_2\text{O}$；将软锰矿粉碎、充分搅拌可增大接触面积提高浸出速率与浸出率", r"$\text{MnO}_2 + 2\text{Fe}^{2+} + 4\text{H}^+ = \text{Mn}^{2+} + 2\text{Fe}^{3+} + 2\text{H}_2\text{O}$; grinding ore and stirring raise leaching rate",
         [r"$\text{MnO}_2 + \text{Fe}^{2+} + 4\text{H}^+ = \text{Mn}^{2+} + \text{Fe}^{3+} + 2\text{H}_2\text{O}$", r"仅靠使用大块矿石并静置浸泡可最快提高浸出率", r"$\text{MnO}_2 + 2\text{Fe}^{2+} + 2\text{H}_2\text{O} = \text{Mn}^{2+} + 2\text{Fe}^{3+} + 4\text{OH}^-$"],
         [r"Unbalanced 1:1 $\text{MnO}_2:\text{Fe}^{2+}$ ratio", r"Coarse lumps without stirring maximize leaching", r"Forms $\text{OH}^-$ in acidic leaching"],
         r"$\text{Mn}(+4 \to +2)$ 得 $2e^-$ 需氧化 $2\text{Fe}^{2+}$（$+2 \to +3$），酸性介质用 $4\text{H}^+$ 补平电荷生成 $2\text{H}_2\text{O}$；粉碎矿石、搅拌可加快固液反应。",
         r"$\text{MnO}_2$ oxidizes 2 $\text{Fe}^{2+}$ in acid ($4\text{H}^+$); grinding and stirring expand solid-liquid contact."),
        (r"化工流程中用稀硫酸与 $\text{H}_2\text{O}_2$ 协同酸浸 $\text{Co}_2\text{O}_3$（$+3$ 价钴氧化物，难溶于单一稀酸）转化为 $\text{Co}^{2+}$，下列书写正确的离子方程式及提高浸出率操作是：",
         r"In reductive acid leaching of $\text{Co}_2\text{O}_3$ to $\text{Co}^{2+}$ with $\text{H}_2\text{SO}_4$ and $\text{H}_2\text{O}_2$, identify the balanced equation and valid condition:",
         r"$\text{Co}_2\text{O}_3 + \text{H}_2\text{O}_2 + 4\text{H}^+ = 2\text{Co}^{2+} + \text{O}_2\uparrow + 3\text{H}_2\text{O}$；适当增大硫酸浓度并控制 $40\text{–}60^\circ\text{C}$ 适度温度，避免 $\text{H}_2\text{O}_2$ 过热分解", r"$\text{Co}_2\text{O}_3 + \text{H}_2\text{O}_2 + 4\text{H}^+ = 2\text{Co}^{2+} + \text{O}_2\uparrow + 3\text{H}_2\text{O}$; moderate T avoids $\text{H}_2\text{O}_2$ decomposition",
         [r"$\text{Co}_2\text{O}_3 + \text{H}_2\text{O}_2 + 6\text{H}^+ = 2\text{Co}^{2+} + \text{O}_2\uparrow + 4\text{H}_2\text{O}$", r"升温至 $100^\circ\text{C}$ 沸腾一定最利于提高 $\text{Co}$ 的浸出率", r"$\text{H}_2\text{O}_2$ 在该反应中作氧化剂将 $\text{Co}_2\text{O}_3$ 氧化"],
         [r"Unbalanced $6\text{H}^+$ on LHS (+6 vs +4)", r"Boiling at $100^\circ\text{C}$ guarantees highest yield", r"$\text{H}_2\text{O}_2$ acts as oxidant here"],
         r"$\text{Co}(+3 \to +2)$ 被还原，故 $\text{H}_2\text{O}_2$ 作还原剂被氧化产 $\text{O}_2$；两侧电荷均为 $+4$；温度过高会使 $\text{H}_2\text{O}_2$ 自身分解反而降低浸出率。",
         r"$\text{H}_2\text{O}_2$ reduces $\text{Co}(+3)$ to $\text{Co}^{2+}$ while evolving $\text{O}_2$; overheating decomposes $\text{H}_2\text{O}_2$."),
    ] if not unseen else [
        (r"在高铁铝土矿碱浸除铝及高价钒铬矿氧化焙烧工业流程中，关于离子方程式及提高浸出率调控措施，说法正确的是：",
         r"Which statement on alkaline leaching, oxidative roasting, and improving leaching rate in industrial flowcharts is correct?",
         r"将矿石粉碎增大接触面积、适当升温搅拌均可加快浸出；氧化铝碱浸离子方程式为 $\text{Al}_2\text{O}_3 + 2\text{OH}^- + 3\text{H}_2\text{O} = 2[\text{Al(OH)}_4]^-$（或 $2\text{AlO}_2^- + \text{H}_2\text{O}$）", r"Grinding ore and stirring raise leaching rate; $\text{Al}_2\text{O}_3 + 2\text{OH}^- + 3\text{H}_2\text{O} = 2[\text{Al(OH)}_4]^-$",
         [r"用浓盐酸酸浸时，将反应温度升至 $100^\circ\text{C}$ 沸腾最有利于提高浸出率", r"氧化铁（$\text{Fe}_2\text{O}_3$）与 $\text{Al}_2\text{O}_3$ 均能与 $\text{NaOH}$ 溶液发生碱浸反应溶解", r"为提高“浸出率”必须无限延长浸出时间至 24 小时以上"],
         [r"Boiling at $100^\circ\text{C}$ maximizes HCl leaching", r"$\text{Fe}_2\text{O}_3$ also dissolves in NaOH", r"Extending time indefinitely avoids side reactions"],
         r"粉碎固矿、适当浓度、搅拌均可提高固液浸出率；若用 $\text{HCl}$ 或氨水，温度过高会引起试剂挥发反而使浸出率下降；$\text{Al}_2\text{O}_3$ 两性溶于碱而 $\text{Fe}_2\text{O}_3$ 不溶于碱。",
         r"Grinding/stirring accelerate solid-liquid leaching; overheating volatilizes HCl or decomposes $\text{H}_2\text{O}_2$."),
        (r"工业上常将铬铁矿 $[\text{Fe(CrO}_2)_2]$ 与 $\text{Na}_2\text{CO}_3$ 混合在空气中高温氧化焙烧制备可溶性 $\text{Na}_2\text{CrO}_4$ 和 $\text{Fe}_2\text{O}_3$，关于该氧化焙烧方程式配平与条件控制正确的是：",
         r"In oxidative roasting of chromite $[\text{Fe(CrO}_2)_2]$ with $\text{Na}_2\text{CO}_3$ and air to form $\text{Na}_2\text{CrO}_4$ and $\text{Fe}_2\text{O}_3$, identify the balanced equation and condition:",
         r"$4\text{Fe(CrO}_2)_2 + 8\text{Na}_2\text{CO}_3 + 7\text{O}_2 \xlongequal{\text{高温}} 2\text{Fe}_2\text{O}_3 + 8\text{Na}_2\text{CrO}_4 + 8\text{CO}_2$；焙烧时鼓入过量空气并不断搅拌可提高转化率与浸出率", r"$4\text{Fe(CrO}_2)_2 + 8\text{Na}_2\text{CO}_3 + 7\text{O}_2 \xrightarrow{\text{high T}} 2\text{Fe}_2\text{O}_3 + 8\text{Na}_2\text{CrO}_4 + 8\text{CO}_2$; excess air and fine grinding raise yield",
         [r"$4\text{Fe(CrO}_2)_2 + 8\text{Na}_2\text{CO}_3 + 5\text{O}_2 \xlongequal{\text{高温}} 2\text{Fe}_2\text{O}_3 + 8\text{Na}_2\text{CrO}_4 + 8\text{CO}_2$", r"高温氧化焙烧反应只能在普通的玻璃仪器中进行以防杂质混入", r"用氮气替代空气焙烧也能顺利将 $+3$ 价铬氧化为 $+6$ 价"],
         [r"Unbalanced $5\text{O}_2$ instead of $7\text{O}_2$", r"Roast in glassware", r"Nitrogen replaces air for oxidation"],
         r"每个 $\text{Fe(CrO}_2)_2$ 中 $\text{Fe}(+2 \to +3)$ 失 $1e^-$、$2\text{Cr}(+3 \to +6)$ 失 $6e^-$，共失 $7e^-$；故 $4$ 份共失 $28e^-$ 需 $7\text{ mol O}_2$。粉碎矿石并鼓足空气增加气固接触面积提高浸出率。",
         r"Each $\text{Fe(CrO}_2)_2$ loses $1 + 2\times 3 = 7e^-$; 4 units require $7\text{ O}_2$ ($28e^-$). Grinding and excess air boost conversion."),
        (r"用碱浸法从含硅锌矿渣（主含 $\text{ZnO}、\text{SiO}_2、\text{Fe}_2\text{O}_3$）中提取锌并研究影响浸出率因素，已知 $\text{ZnO}$ 两性生成 $[\text{Zn(OH)}_4]^{2-}$，下列说法正确的是：",
         r"When alkaline leaching $\text{ZnO}$ scrap (with $\text{SiO}_2$ and $\text{Fe}_2\text{O}_3$) in hot NaOH to form $[\text{Zn(OH)}_4]^{2-}$, which statement on equations and leaching yield holds?",
         r"$\text{ZnO} + 2\text{OH}^- + \text{H}_2\text{O} = [\text{Zn(OH)}_4]^{2-}$；矿渣研磨越细、适当增大液固比与搅拌，均有利于提高锌的浸出率", r"$\text{ZnO} + 2\text{OH}^- + \text{H}_2\text{O} = [\text{Zn(OH)}_4]^{2-}$; fine grinding, stirring, and proper liquid/solid ratio raise Zn leaching yield",
         [r"$\text{Fe}_2\text{O}_3$ 也能与 $\text{NaOH}$ 碱浸溶解进入浸出液", r"用稀氨水浸出时大幅加热至 $95^\circ\text{C}$ 可消除挥发损失使浸出率最大", r"$\text{ZnO} + \text{OH}^- = [\text{Zn(OH)}_4]^{2-}$"],
         [r"$\text{Fe}_2\text{O}_3$ also dissolves in NaOH", r"Heating ammonia leach to $95^\circ\text{C}$ avoids volatilization", r"Unbalanced stoichiometry"],
         r"$\text{ZnO}$ 为两性氧化物可溶于强碱，$\text{Fe}_2\text{O}_3$ 不溶滤除；细磨、搅拌与适当液固比促进浸出，而挥发性氨浸不宜高温煮沸。",
         r"Amphoteric ZnO dissolves cleanly while $\text{Fe}_2\text{O}_3$ stays in the residue; fine grinding and stirring boost yield."),
    ]
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh, stem_en=s_en, correct_zh=c_zh, correct_en=c_en,
        distractors_zh=d_zh, distractors_en=d_en,
        misc_codes=("hc_flow_leach_rate_err", "hc_redox_medium_pad_err", "hc_charge_not_balanced"),
        explanation_zh=ex_zh, explanation_en=ex_en,
        steps_zh=(
            r"第1步（定酸碱与氧化浸）：明确酸性/碱性介质及氧化剂（$\text{O}_2/\text{H}_2\text{O}_2/\text{MnO}_2$）转化后的最终稳定离子形式。",
            r"第2步（用介质补项配平）：依据电子得失与溶液酸碱性用 $\text{H}^+/\text{OH}^-/\text{H}_2\text{O}$ 配平原子和电荷。",
            r"第3步（析温度双面性）：升温虽加快浸出速率，但超过阈值会促使 $\text{H}_2\text{O}_2$ 分解或 $\text{HCl}/\text{NH}_3$ 挥发导致浸出率反降。",
        ),
    )


TEMPLATES: dict[str, KcSpecFn] = {
    "h_chem.m1.k1": _hc_m1_k1,
    "h_chem.m1.k2": _hc_m1_k2,
    "h_chem.m1.k3": _hc_m1_k3,
    "h_chem.m1.k5": _hc_m1_k5,
    "h_chem.m1.k6": _hc_m1_k6,
    "h_chem.m2.k1": _hc_m2_k1,
    "h_chem.m2.k3": _hc_m2_k3,
    "h_chem.m2.k4": _hc_m2_k4,
    "h_chem.m2.k5": _hc_m2_k5,
    "h_chem.m2.k6": _hc_m2_k6,
    "h_chem.m3.k1": _hc_m3_k1,
    "h_chem.m3.k2": _hc_m3_k2,
    "h_chem.m3.k3": _hc_m3_k3,
    "h_chem.m3.k4": _hc_m3_k4,
    "h_chem.m3.k5": _hc_m3_k5,
    "h_chem.m3.k6": _hc_m3_k6,
    "h_chem.m4.k1": _hc_m4_k1,
    "h_chem.m4.k2": _hc_m4_k2,
    "h_chem.m4.k3": _hc_m4_k3,
    "h_chem.m4.k4": _hc_m4_k4,
    "h_chem.m4.k5": _hc_m4_k5,
    "h_chem.m5.k2": _hc_m5_k2,
    "h_chem.m5.k3": _hc_m5_k3,
    "h_chem.m5.k4": _hc_m5_k4,
    "h_chem.m5.k5": _hc_m5_k5,
    "h_chem.m5.k7": _hc_m5_k7,
    "h_chem.m6.k2": _hc_m6_k2,
    "h_chem.m6.k3": _hc_m6_k3,
    "h_chem.m6.k4": _hc_m6_k4,
    "h_chem.m6.k5": _hc_m6_k5,
    "h_chem.m6.k7": _hc_m6_k7,
    "h_chem.m7.k1": _hc_m7_k1,
    "h_chem.m7.k2": _hc_m7_k2,
    "h_chem.m7.k3": _hc_m7_k3,
    "h_chem.m7.k5": _hc_m7_k5,
    "h_chem.m7.k6": _hc_m7_k6,
    "h_chem.m8.k1": _hc_m8_k1,
    "h_chem.m8.k2": _hc_m8_k2,
    "h_chem.m8.k3": _hc_m8_k3,
    "h_chem.m8.k4": _hc_m8_k4,
    "h_chem.m8.k6": _hc_m8_k6,
    "h_chem.m9.k1": _hc_m9_k1,
    "h_chem.m9.k2": _hc_m9_k2,
    "h_chem.m9.k3": _hc_m9_k3,
    "h_chem.m9.k4": _hc_m9_k4,
    "h_chem.m9.k5": _hc_m9_k5,
    # v2 Union (16 flagships ∪ 35 A-tier anchors = 45 Sub-KCs)
    "h_chem.u01.t03.s1": _hc_u01_t03_s1,
    "h_chem.u01.t05.s2": _hc_u01_t05_s2,
    "h_chem.u01.t08.s2": _hc_u01_t08_s2,
    "h_chem.u02.t02.s2": _hc_u02_t02_s2,
    "h_chem.u02.t06.s1": _hc_u02_t06_s1,
    "h_chem.u02.t09.s2": _hc_u02_t09_s2,
    "h_chem.u03.t02.s2": _hc_u03_t02_s2,
    "h_chem.u03.t06.s2": _hc_u03_t06_s2,
    "h_chem.u03.t08.s2": _hc_u03_t08_s2,
    "h_chem.u04.t02.s2": _hc_u04_t02_s2,
    "h_chem.u04.t05.s2": _hc_u04_t05_s2,
    "h_chem.u05.t03.s2": _hc_u05_t03_s2,
    "h_chem.u05.t07.s2": _hc_u05_t07_s2,
    "h_chem.u05.t10.s1": _hc_u05_t10_s1,
    "h_chem.u06.t02.s2": _hc_u06_t02_s2,
    "h_chem.u06.t06.s2": _hc_u06_t06_s2,
    "h_chem.u06.t08.s2": _hc_u06_t08_s2,
    "h_chem.u07.t01.s2": _hc_u07_t01_s2,
    "h_chem.u07.t02.s2": _hc_u07_t02_s2,
    "h_chem.u07.t03.s2": _hc_u07_t03_s2,
    "h_chem.u07.t04.s1": _hc_u07_t04_s1,
    "h_chem.u07.t05.s2": _hc_u07_t05_s2,
    "h_chem.u07.t06.s2": _hc_u07_t06_s2,
    "h_chem.u07.t07.s2": _hc_u07_t07_s2,
    "h_chem.u07.t08.s2": _hc_u07_t08_s2,
    "h_chem.u07.t09.s3": _hc_u07_t09_s3,
    "h_chem.u07.t10.s2": _hc_u07_t10_s2,
    "h_chem.u08.t01.s1": _hc_u08_t01_s1,
    "h_chem.u08.t01.s2": _hc_u08_t01_s2,
    "h_chem.u08.t03.s2": _hc_u08_t03_s2,
    "h_chem.u08.t04.s2": _hc_u08_t04_s2,
    "h_chem.u08.t07.s3": _hc_u08_t07_s3,
    "h_chem.u08.t08.s1": _hc_u08_t08_s1,
    "h_chem.u09.t02.s2": _hc_u09_t02_s2,
    "h_chem.u09.t05.s2": _hc_u09_t05_s2,
    "h_chem.u09.t07.s2": _hc_u09_t07_s2,
    "h_chem.u10.t02.s2": _hc_u10_t02_s2,
    "h_chem.u10.t06.s2": _hc_u10_t06_s2,
    "h_chem.u11.t02.s2": _hc_u11_t02_s2,
    "h_chem.u11.t06.s2": _hc_u11_t06_s2,
    "h_chem.u11.t09.s2": _hc_u11_t09_s2,
    "h_chem.u12.t02.s2": _hc_u12_t02_s2,
    "h_chem.u12.t05.s2": _hc_u12_t05_s2,
    "h_chem.u13.t02.s2": _hc_u13_t02_s2,
    "h_chem.u13.t06.s2": _hc_u13_t06_s2,
}

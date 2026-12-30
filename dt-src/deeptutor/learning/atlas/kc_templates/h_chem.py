"""Bilingual diagnostics and checkpoints for high school chemistry."""

from __future__ import annotations

from collections.abc import Sequence
import random

from . import KcSpecFn, KcTemplateSpec, kc_spec

_Pair = tuple[str, str]


def _question(
    stem: _Pair,
    choices: Sequence[str | _Pair],
    why: _Pair,
    codes: tuple[str, str, str],
    steps: tuple[str, ...] = (),
    *,
    answer: int = 0,
) -> KcTemplateSpec:
    """Keep translations, chemical notation and the scoring key together.

    Strings are shared notation. Pairs give the Chinese and English wording.
    Codes follow the three remaining choices in order before shuffling.
    """
    pairs = [(x, x) if isinstance(x, str) else x for x in choices]
    zh, en = pairs.pop(answer)
    return kc_spec(
        stem_zh=stem[0],
        stem_en=stem[1],
        correct_zh=zh,
        correct_en=en,
        distractors_zh=[z for z, _ in pairs],
        distractors_en=[e for _, e in pairs],
        explanation_zh=why[0],
        explanation_en=why[1],
        misc_codes=codes,
        steps_zh=steps,
    )


def _amounts(*values: float, unit: str = "mol") -> list[str]:
    return [rf"${v:g}\,\mathrm{{{unit}}}$" for v in values]


def _hc_m1_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([0.5, 1.5, 2, 3])
    sub, mass, atoms = (r"$\ce{ SO3 }$", 80, 3) if unseen else (r"$\ce{ CO2 }$", 44, 2)
    return _question(
        (
            f"纯净的 {sub} 样品质量为 {mass * n:g} g，摩尔质量为 {mass} g/mol。氧原子的物质的量是多少？",
            f"Find the amount of oxygen atoms in {mass * n:g} g of pure {sub} (molar mass {mass} g/mol).",
        ),
        _amounts(atoms * n, n, (atoms + 1) * n, 2 * atoms * n),
        (
            rf"由 $n=m/M$ 得样品为 {n:g} mol，按氧的下标换算，氧原子为 ${n:g}\times {atoms}={n * atoms:g}$ mol。",
            f"The sample contains {n:g} mol. The oxygen subscript is {atoms}, giving {n * atoms:g} mol of O atoms.",
        ),
        ("hc_mole_micro_scope_err", "hc_atom_not_balanced", "hc_molar_mass_na_unit"),
    )


def _hc_m1_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    stock = rng.choice([2, 4, 5])
    aliquot, total = rng.choice([50, 100]), rng.choice([250, 500])
    c = stock * aliquot / total
    if unseen:
        stem = (
            f"用 {stock} mol/L 的氯化钠母液配制 {total} mL 浓度为 {c:g} mol/L 的溶液。要取多少母液？",
            f"How much {stock} mol/L NaCl stock makes {total} mL of a {c:g} mol/L solution?",
        )
        choices = _amounts(aliquot, total - aliquot, total, aliquot / 2, unit="mL")
    else:
        stem = (
            f"将 {aliquot} mL 浓度为 {stock} mol/L 的氯化钠溶液加水定容至 {total} mL。稀释后的浓度是多少？",
            f"Dilute {aliquot} mL of {stock} mol/L NaCl to {total} mL. Find the final concentration.",
        )
        choices = _amounts(c, 2 * c, stock * total / aliquot, c / 2, unit="mol/L")
    calc = rf"${stock}\times {aliquot}={c:g}\times {total}$"
    return _question(
        stem,
        choices,
        (
            f"稀释前后溶质的物质的量守恒，两边体积都用毫升表示时，{calc}。定容体积包括原溶液。",
            f"The solute amount is unchanged. Using mL on both sides gives {calc}. The final volume includes the stock.",
        ),
        ("hc_conc_dilute_vol_mix", "hc_volumetric_flask_err", "hc_molar_mass_na_unit"),
    )


def _hc_m1_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    sub = rng.choice([r"$\ce{ H2O }$", r"$\ce{ CCl4 }$", r"$\ce{ SO3 }$"])
    gas = rng.choice([r"$\ce{ N2 }$", r"$\ce{ O2 }$", r"$\ce{ H2 }$"])
    stp = r"$0^\circ\text{C},\ 1\text{ atm}$"
    if unseen:
        return _question(
            (
                f"在标准状况（{stp}）下，哪种纯物质的 11.2 L 样品可按理想气体近似估算为 0.500 mol？",
                f"At {stp}, which pure substance can be treated as an ideal gas with about 0.500 mol in 11.2 L?",
            ),
            [gas, r"$\ce{ H2O }$", r"$\ce{ CCl4 }$", r"$\ce{ SO3 }$"],
            (
                f"只有 {gas} 在该条件下是气体。用 11.2 L 除以约 22.4 L/mol，得 0.500 mol。其余三种是凝聚态样品。",
                f"Only {gas} is gaseous here. Dividing 11.2 L by approximately 22.4 L/mol gives 0.500 mol.",
            ),
            ("hc_stp_224_non_gas", "hc_avogadro_tp_cond_miss", "hc_molar_mass_na_unit"),
        )
    return _question(
        (
            f"标准状况（{stp}）下，有人把 22.4 L 纯 {sub} 直接换算为 1 mol。怎样审核这一步？",
            f"At {stp}, a student reports that 22.4 L of pure {sub} is 1 mol. How should this be checked?",
        ),
        [
            (
                "先查物态，再用样品密度和摩尔质量换算",
                "Check the phase, then use the sample density and molar mass",
            ),
            ("用标况气体摩尔体积直接相除", "Divide by the gas molar volume at STP"),
            ("将体积数值直接当作样品的克数", "Take the number of litres as the number of grams"),
            ("先除以化学式中的原子总数", "First divide by the atom count in the formula"),
        ],
        (
            rf"{sub} 在该条件下不是气体。约 22.4 L/mol 是标况气体的近似值，凝聚态样品应按 $n=\rho V/M$ 换算。",
            rf"{sub} is not gaseous here. The value 22.4 L/mol assumes an ideal gas at {stp}. For a condensed sample use $n=\rho V/M$.",
        ),
        ("hc_stp_224_non_gas", "hc_molar_mass_na_unit", "hc_mole_micro_scope_err"),
    )


def _hc_m1_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    metal = "Al" if unseen else rng.choice(["Al", "Fe"])
    element = r"$\ce{ O2 }$" if unseen else r"$\ce{ Cl2 }$"
    product = rf"$\ce{{ {metal}2O3 }}$" if unseen else rf"$\ce{{ {metal}Cl3 }}$"
    ratio = "4:3:2" if unseen else "2:3:2"
    return _question(
        (
            f"配平金属 {metal} 与 {element} 只生成 {product} 的反应。按上述顺序，最简整数系数比是多少？",
            f"Balance the formation of {product} from {metal} and {element} only. Find the smallest integer ratio in reactant–reactant–product order.",
        ),
        [
            f"${ratio}$",
            "$1:1:1$",
            "$8:6:4$" if unseen else "$4:6:4$",
            "$2:3:2$" if unseen else "$4:3:2$",
        ],
        (
            f"非金属原子数取 2 和 3 的最小公倍数 6，需 3 份单质分子和 2 份产物。再由金属守恒得 ${ratio}$。",
            f"Balance six nonmetal atoms using three diatomic molecules and two product formula units. Counting metal atoms gives ${ratio}$.",
        ),
        ("hc_atom_not_balanced", "hc_mole_micro_scope_err", "hc_ox_state_assign_err"),
    )


def _hc_m1_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    oxygen = rng.choice([2, 3, 4])
    h = 2 * oxygen + rng.choice([1, 2, 3]) if unseen else rng.choice([1, 2, 3])
    limit = min(h, 2 * oxygen)
    eq = r"$\ce{2H2 + O2} \xrightarrow{\text{点燃}} \ce{2H2O}$"
    return _question(
        (
            f"按 {eq} 作理论计算，{h} mol 氢气和 {oxygen} mol 氧气至多生成多少水？",
            f"Calculate the maximum amount of water formed on ignition of {h} mol of hydrogen and {oxygen} mol of oxygen.",
        ),
        _amounts(limit, max(h, 2 * oxygen), limit / 2, h + 2 * oxygen),
        (
            f"氢气和氧气分别允许生成 {h} mol、{2 * oxygen} mol 水。先耗尽的反应物决定上限，故为 {limit} mol。",
            f"Hydrogen allows {h} mol of water and oxygen allows {2 * oxygen} mol. The smaller value, {limit} mol, is the upper limit.",
        ),
        ("hc_limiting_reagent_miss", "hc_atom_not_balanced", "hc_mole_micro_scope_err"),
    )


def _hc_m2_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        stem = ("哪组物质都是非电解质？", "Which pair consists of two nonelectrolytes?")
    else:
        stem = ("哪组物质都是电解质？", "Which pair consists of two electrolytes?")
    return _question(
        stem,
        [
            (r"氯化钠和纯醋酸", "Sodium chloride and pure acetic acid"),
            (r"蔗糖和二氧化碳", "Sucrose and carbon dioxide"),
            ("氨水和铜丝", "Aqueous ammonia and copper wire"),
            ("氯化钠溶液和乙醇", "Aqueous sodium chloride and ethanol"),
        ],
        (
            "限于化合物。氯化钠和醋酸在水中分别完全电离、部分电离。蔗糖不电离，二氧化碳溶于水后产生的离子来自反应产物。",
            "Only compounds qualify. NaCl dissociates in water and acetic acid ionizes partly. Sucrose does not ionize. Dissolved carbon dioxide forms an acid that can ionize.",
        ),
        ("hc_electrolyte_self_ion", "hc_pure_mixture_allotrope_err", "hc_weak_electrolyte_split"),
        answer=int(unseen),
    )


def _hc_m2_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    salts = [
        (
            "大理石的主要成分碳酸钙",
            "solid calcium carbonate",
            r"$\ce{ CaCO3 + 2H+ -> Ca^2+ + H2O + CO2 }\uparrow$",
        ),
        ("碳酸钠溶液", "aqueous sodium carbonate", r"$\ce{ CO3^2- + 2H+ -> H2O + CO2 }\uparrow$"),
        ("碳酸氢钠溶液", "aqueous sodium bicarbonate", r"$\ce{ HCO3- + H+ -> H2O + CO2 }\uparrow$"),
        ("氢氧化钠溶液", "aqueous sodium hydroxide", r"$\ce{ H+ + OH- -> H2O }$"),
    ]
    i = rng.choice([1, 2]) if unseen else 0
    zh, en, equation = salts[i]
    return _question(
        (
            f"{zh}与足量稀盐酸反应，哪条离子方程式描述这个过程？",
            f"Which net ionic equation describes {en} reacting with excess dilute hydrochloric acid?",
        ),
        [r[2] for r in salts],
        (
            f"碳酸钙难溶，应保留化学式。两种可溶钠盐分别提供碳酸根和碳酸氢根。题中的反应为 {equation}。",
            f"Keep sparingly soluble calcium carbonate intact. The two soluble salts supply different anions. Here the reaction is {equation}.",
        ),
        ("hc_weak_electrolyte_split", "hc_acid_salt_ratio_err", "hc_ion_coexist_hidden_err"),
        answer=i,
    )


def _hc_m2_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    hal = "Br" if unseen else "Cl"
    molecule, ion = rf"$\ce{{ {hal}2 }}$", rf"$\ce{{{hal}-}}$"
    eq = rf"$\ce{{ 2Fe^2+ + {hal}2 -> 2Fe^3+ + 2{hal}- }}$"
    return _question(
        (
            rf"{molecule} 在水溶液中被 $\ce{{Fe^2+}}$ 还原为 {ion}，铁升至 +3 价。{molecule} 的系数为 1 时，亚铁离子的系数是多少？",
            rf"{molecule} oxidizes $\ce{{Fe^2+}}$ to $\ce{{Fe^3+}}$ and forms {ion}. What coefficient of iron(II) is needed per molecule of halogen?",
        ),
        ["$2$", "$1$", "$3$", "$4$"],
        (
            f"一个卤素分子得两个电子，每个亚铁离子只失一个电子。配平得 {eq}，两侧总电荷均为 +4。",
            f"Each halogen molecule gains two electrons. Each iron(II) ion loses one. Both sides of {eq} have net charge +4.",
        ),
        ("hc_redox_e_not_balanced", "hc_ox_state_assign_err", "hc_charge_not_balanced"),
    )


def _hc_m2_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    stem = (
        (
            "向过量碳酸氢钠溶液中滴入少量澄清石灰水，充分反应后，净离子方程式是哪一条？",
            "Add a little limewater to excess sodium bicarbonate solution. Which net ionic equation applies?",
        )
        if unseen
        else (
            "向过量澄清石灰水中滴入少量碳酸氢钠溶液，充分反应后，净离子方程式是哪一条？",
            "Add a little sodium bicarbonate solution to excess limewater. Which net ionic equation applies?",
        )
    )
    return _question(
        stem,
        [
            r"$\ce{ Ca^2+ + OH- + HCO3- -> H2O + CaCO3 }\downarrow$",
            r"$\ce{ Ca^2+ + 2OH- + 2HCO3- -> CO3^2- + 2H2O + CaCO3 }\downarrow$",
            r"$\ce{ OH- + HCO3- -> CO3^2- + H2O }$",
            r"$\ce{ Ca^2+ + CO3^2- -> CaCO3 }\downarrow$",
        ],
        (
            r"每个 $\ce{HCO3-}$ 消耗一个 $\ce{OH-}$。石灰水过量时碳酸根均沉淀，石灰水少量时每份钙离子对应两份碳酸根，剩一份在溶液中。",
            "Each bicarbonate consumes one hydroxide. Excess limewater precipitates all the carbonate. Limiting limewater supplies two hydroxides per calcium ion, leaving half the carbonate in solution.",
        ),
        ("hc_acid_salt_ratio_err", "hc_ion_coexist_hidden_err", "hc_charge_not_balanced"),
        answer=int(unseen),
    )


def _hc_m2_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    stem = (
        (
            "强碱性、无色的水溶液中，哪组离子可大量共存？",
            "Which ions can coexist at high concentration in a colourless, strongly alkaline solution?",
        )
        if unseen
        else (
            "强酸性、无色的水溶液中，哪组离子可大量共存？",
            "Which ions can coexist at high concentration in a colourless, strongly acidic solution?",
        )
    )
    return _question(
        stem,
        [
            r"$\ce{Na+},\ \ce{K+},\ \ce{Cl-},\ \ce{NH4+}$",
            r"$\ce{Na+},\ \ce{K+},\ \ce{Cl-},\ \ce{CO3^2-}$",
            r"$\ce{Cu^2+},\ \ce{Mg^2+},\ \ce{NO3-},\ \ce{SO4^2-}$",
            r"$\ce{Ba^2+},\ \ce{K+},\ \ce{SO4^2-},\ \ce{NO3-}$",
        ],
        (
            "碳酸根遇强酸放气，铵根遇强碱反应。大量铜离子使水溶液显蓝色，钡离子与硫酸根会生成沉淀。",
            "Strong acid consumes carbonate. Strong base consumes ammonium. Copper(II) gives a blue solution, and barium sulfate precipitates.",
        ),
        ("hc_ion_coexist_hidden_err", "hc_ion_test_order_interfere", "hc_ksp_precip_conv_err"),
        answer=int(unseen),
    )


def _hc_m3_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        sub, atom, number, proof = r"$\ce{ K2Cr2O7 }$", "Cr", "+6", "$2+2x-14=0$"
    else:
        sub, atom, number, proof = rng.choice(
            [
                (r"$\ce{ Na2FeO4 }$", "Fe", "+6", "$2+x-8=0$"),
                (r"$\ce{ KMnO4 }$", "Mn", "+7", "$1+x-8=0$"),
            ]
        )
    return _question(
        (
            f"在 {sub} 中，元素 {atom} 的化合价是多少？",
            f"What is the oxidation state of {atom} in {sub}?",
        ),
        [f"${number}$", "$+3$", "$+4$", "$+2$"],
        (
            f"设其化合价为 x。碱金属为 +1 价，氧为 −2 价。由化合价代数和为零得 {proof}，解得 {number}。",
            f"Use +1 for the alkali metal and −2 for oxygen. Charge neutrality gives {proof}, hence {number}.",
        ),
        ("hc_ox_state_assign_err", "hc_atom_not_balanced", "hc_charge_not_balanced"),
    )


def _hc_m3_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        acid, en, equation = (
            "稀硝酸",
            "dilute nitric acid",
            r"$\ce{ 3Cu + 8HNO3 -> 3Cu(NO3)2 + 4H2O + 2NO }\uparrow$",
        )
        changed, total = 2, 8
    else:
        acid, en, equation = (
            "浓硝酸",
            "concentrated nitric acid",
            r"$\ce{ Cu + 4HNO3 -> Cu(NO3)2 + 2H2O + 2NO2 }\uparrow$",
        )
        changed, total = 2, 4
    return _question(
        (
            f"铜与{acid}按 {equation} 反应。被还原的硝酸占参加反应的硝酸的几分之几？",
            f"Copper reacts with {en} as shown in {equation}. What fraction of the consumed nitric acid is reduced?",
        ),
        [r"$\frac12$", r"$\frac14$", "$1$", r"$\frac34$"],
        (
            f"气态产物中的氮化合价降低，硝酸铜中氮仍为 +5 价。参加反应的 {total} mol 硝酸中有 {changed} mol 被还原。",
            f"Nitrogen in the gaseous product is reduced. Nitrate in the salt retains N at +5, so {changed} of {total} mol are reduced.",
        ),
        ("hc_oxidant_reductant_swap", "hc_ox_state_assign_err", "hc_redox_e_not_balanced"),
        answer=int(unseen),
    )


def _hc_m3_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        equation, donor, acceptor, n, count, delta = rng.choice(
            [
                (r"$\ce{ Zn + Cu^2+ -> Zn^2+ + Cu }$", "Zn", "Cu", 2, 1, 2),
                (r"$\ce{ 2Fe^2+ + Cl2 -> 2Fe^3+ + 2Cl- }$", "Fe", "Cl", 2, 2, 1),
            ]
        )
    else:
        equation, donor, acceptor, n, count, delta = rng.choice(
            [
                (
                    r"$\ce{Fe2O3 + 3CO} \xrightarrow{\text{高温}} \ce{2Fe + 3CO2}$",
                    "C",
                    "Fe",
                    6,
                    3,
                    2,
                ),
                (r"$\ce{ 2Al + 6HCl -> 2AlCl3 + 3H2 }\uparrow$", "Al", "H", 6, 2, 3),
            ]
        )
    reaction_en = equation.replace("高温", "high temperature")

    def arrow(a: str, b: str, e: int) -> str:
        return rf"$\mathrm{{{a}}}\longrightarrow\mathrm{{{b}}},\quad {e}e^-$"

    return _question(
        (
            f"用单线桥法标出 {equation} 中的电子转移。箭头指向哪个元素，桥上标多少电子？",
            f"Which single-bridge arrow gives the direction and number of transferred electrons in {reaction_en}?",
        ),
        [
            arrow(donor, acceptor, n),
            arrow(acceptor, donor, n),
            arrow(donor, acceptor, 2 * n),
            arrow(donor, acceptor, n // 2),
        ],
        (
            f"箭头从失电子的 {donor} 指向得电子的 {acceptor}。反应式中 {count} 个 {donor} 原子各升高 {delta} 价，共转移 {n} 个电子。",
            f"The arrow points from {donor} to {acceptor}. Each of {count} donor atoms loses {delta} electron(s), giving {n} in total.",
        ),
        ("hc_oxidant_reductant_swap", "hc_redox_e_not_balanced", "hc_atom_not_balanced"),
        (
            "标出化合价有变化的元素。",
            "从化合价升高的一方向降低的一方画单线桥。",
            "用原子个数乘每个原子化合价的变化量，只计一次。",
        ),
    )


def _hc_m3_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([1, 2, 3])
    if unseen:
        ox, red, e = r"$\ce{Cr2O7^2-}$", r"$\ce{Cr^3+}$", 6
    else:
        ox, red, e = r"$\ce{MnO4-}$", r"$\ce{Mn^2+}$", 5
    return _question(
        (
            rf"硫酸酸化后 {n} mol {ox} 全部转化为 {red}，能将多少 $\ce{{Fe^2+}}$ 氧化为 $\ce{{Fe^3+}}$？",
            rf"In sulfuric acid, {n} mol of {ox} is reduced to {red}. How much $\ce{{Fe^2+}}$ can it oxidize to $\ce{{Fe^3+}}$?",
        ),
        _amounts(n * e, 2 * n, 3 * n, 7 * n),
        (
            f"每摩尔 {ox} 得 {e} mol 电子，每摩尔亚铁离子失 1 mol 电子。按电子守恒，需 {n * e} mol 亚铁离子。",
            f"One mole of {ox} accepts {e} mol of electrons. Each iron(II) ion loses one electron, so {n * e} mol of iron(II) are oxidized.",
        ),
        ("hc_charge_not_balanced", "hc_atom_not_balanced", "hc_ox_state_assign_err"),
    )


def _hc_m3_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    anion = r"$\ce{Br-}$" if unseen else r"$\ce{I-}$"
    order = r"$\ce{ Cl2 }>\ce{ Br2 }>\ce{Fe^3+}>\ce{ I2 }$"
    return _question(
        (
            rf"已知氧化性 {order}。含等物质的量 $\ce{{Fe^2+}}$ 和 {anion} 的溶液中通入少量氯气，按氧化还原先后顺序，哪种离子优先被氧化？",
            rf"Given oxidizing strength {order}, which ion is preferentially oxidized when a little chlorine enters a solution with equal amounts of $\ce{{Fe^2+}}$ and {anion}?",
        ),
        [
            anion,
            r"$\ce{Fe^2+}$",
            r"$\ce{Cl-}$",
            ("两者按等物质的量反应", "Both react in equal amounts"),
        ],
        (
            r"比较对应还原剂，得还原性 $\ce{I-}>\ce{Fe^2+}>\ce{Br-}>\ce{Cl-}$。少量氯气优先氧化较强的还原剂。",
            r"The corresponding reducing strengths are $\ce{I-}>\ce{Fe^2+}>\ce{Br-}>\ce{Cl-}$. The stronger reductant reacts first.",
        ),
        ("hc_oxidant_reductant_swap", "hc_ox_state_assign_err", "hc_limiting_reagent_miss"),
        answer=int(unseen),
    )


def _hc_m3_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([1, 2, 3])
    if unseen:
        eq = r"$\ce{ 2H2O2 } \xrightarrow{\mathrm{MnO_2}} \ce{ 2H2O + O2 }\uparrow$"
        z, en = "过氧化氢", "hydrogen peroxide"
        change = ("氧从 −1 价分别变为 0 价和 −2 价", "O changes from −1 to 0 and −2")
    else:
        eq = r"$\ce{ Cl2 + 2NaOH -> NaCl + NaClO + H2O }$"
        z, en = "氯气", "chlorine"
        change = ("氯从 0 价分别变为 +1 价和 −1 价", "Cl changes from 0 to +1 and −1")
    return _question(
        (
            f"在歧化反应 {eq} 中消耗 {n} mol {z}，转移电子的物质的量为多少？",
            f"How much electron transfer accompanies consumption of {n} mol of {en} in {eq}?",
        ),
        _amounts(n, 2 * n, n / 2, 3 * n),
        (
            f"{change[0]}。每个分子平均有一个原子失去一个电子，得失电子不能相加，故转移 {n} mol 电子。",
            f"{change[1]}. One electron is lost per reactant molecule on average. Count the loss once to get {n} mol of electrons.",
        ),
        ("hc_disprop_e_count_err", "hc_redox_e_not_balanced", "hc_ox_state_assign_err"),
    )


def _hc_m4_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    symbol, z, a = rng.choice(
        [("O", 8, 18), ("Cl", 17, 35), ("K", 19, 39), ("C", 6, 14), ("Na", 11, 23)]
    )
    ion = {"O": -2, "Cl": -1, "K": 1, "Na": 1, "C": 0}[symbol] if unseen else 0
    if unseen and not ion:
        symbol, z, a, ion = "Mg", 12, 26, 2
    suffix = {0: "", -2: "^{2-}", -1: "^-", 1: "^+", 2: "^{2+}"}[ion]
    particle = rf"$^{{{a}}}_{{{z}}}\mathrm{{{symbol}}}{suffix}$"
    neutrons, electrons = a - z, z - ion
    return _question(
        (
            f"微粒 {particle} 的中子数、核外电子数依次是多少？",
            f"Find the neutron and electron counts, in that order, for {particle}.",
        ),
        [
            f"$({neutrons}, {electrons})$",
            f"$({a}, {electrons})$",
            f"$({z}, {neutrons})$",
            f"$({neutrons}, {z if ion else a})$",
        ],
        (
            f"中子数为质量数减质子数，即 {a}−{z}={neutrons}。由质子数减带符号的电荷数得电子数 {electrons}。",
            f"Subtract {z} from {a} for {neutrons} neutrons. Proton count minus signed charge gives {electrons} electrons.",
        ),
        ("hc_nuclide_mass_num_err", "hc_isotope_nuclide_mix", "hc_ion_lose_4s_first_err"),
    )


def _hc_m4_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b, c = ("Cl", "S", "P") if unseen else ("P", "S", "Cl")
    return _question(
        (
            f"依次考察 {a}、{b}、{c}。原子半径和最高价含氧酸的酸性如何变化？",
            f"For {a}, {b}, {c} in that order, how do atomic radius and the acidity of the highest oxoacid change?",
        ),
        [
            ("半径减小，酸性增强", "Radius decreases, acidity increases"),
            ("半径增大，酸性减弱", "Radius increases, acidity decreases"),
            ("半径减小，酸性减弱", "Both decrease"),
            ("半径增大，酸性增强", "Both increase"),
        ],
        (
            r"按 P、S、Cl 的顺序，核电荷数增大，原子半径减小，非金属性增强。酸性为 $\ce{ H3PO4 }<\ce{ H2SO4 }<\ce{ HClO4 }$。",
            r"From P to S to Cl the atomic radius falls and nonmetallic character increases. Acidity follows $\ce{ H3PO4 }<\ce{ H2SO4 }<\ce{ HClO4 }$.",
        ),
        ("hc_periodic_radius_trend", "hc_nonmetal_acidity_err", "hc_electroneg_polarity_err"),
        answer=int(unseen),
    )


def _hc_m4_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    ions = ("S^2-", "Cl-", "K+", "Ca^2+") if unseen else ("O^2-", "Na+", "Mg^2+", "Al^3+")
    n = 18 if unseen else 10

    def sequence(order: str) -> str:
        return "$" + ">".join(rf"r(\ce{{{ions[int(i)]}}})" for i in order) + "$"

    return _question(
        (
            f"四种离子都有 {n} 个核外电子。哪一项按半径由大到小排列？",
            f"Each ion has {n} electrons. Which sequence gives decreasing ionic radius?",
        ),
        [sequence(order) for order in ("0123", "3210", "1230", "0321")],
        (
            f"等电子结构的离子，核电荷数越大，半径越小。故 {sequence('0123')}。",
            f"For isoelectronic ions, greater nuclear charge gives a smaller radius. Thus {sequence('0123')}.",
        ),
        ("hc_periodic_radius_trend", "hc_nuclide_mass_num_err", "hc_ox_state_assign_err"),
    )


def _hc_m4_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    kind = (
        ("极性共价键", "polar covalent bonds")
        if unseen
        else ("非极性共价键", "nonpolar covalent bonds")
    )
    return _question(
        (
            f"下列物质中，哪一种晶体既有离子键又有{kind[0]}？",
            f"Which crystalline solid contains both ionic bonds and {kind[1]}?",
        ),
        [r"$\ce{ Na2O2 }$", r"$\ce{ NaOH }$", r"$\ce{ MgCl2 }$", r"$\ce{ H2O2 }$"],
        (
            "过氧化钠中，钠离子和过氧根以离子键结合，过氧根内的 O—O 键为非极性共价键。氢氧化钠中氢氧根内的 O—H 键有极性。",
            "In sodium peroxide the O–O bond inside the peroxide ion is nonpolar. In sodium hydroxide the O–H bond is polar. Both salts are ionic.",
        ),
        ("hc_electroneg_polarity_err", "hc_lewis_bond_type_err", "hc_crystal_type_mp_err"),
        answer=int(unseen),
    )


def _hc_m4_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    a, b = ("HF", "HCl") if unseen else ("H2O", "H2S")
    pair = rf"$\ce{{ {a} }}$", rf"$\ce{{ {b} }}$"
    return _question(
        (
            f"同压下，{pair[0]} 的相对分子质量较小，沸点却比 {pair[1]} 高得多。主要原因是什么？",
            f"At the same pressure, why does the lighter {pair[0]} boil much higher than {pair[1]}?",
        ),
        [
            (f"{pair[0]} 分子间形成氢键", f"Hydrogen bonds form between {pair[0]} molecules"),
            (
                f"{pair[0]} 分子内的共价键更强",
                f"Stronger covalent bonds within {pair[0]} molecules",
            ),
            (f"{pair[0]} 为离子晶体", f"{pair[0]} forms an ionic solid"),
            (f"{pair[1]} 分子间没有作用力", f"No intermolecular attractions exist in {pair[1]}"),
        ],
        (
            f"汽化时要克服分子间作用力，{pair[0]} 分子间的氢键使汽化需要更多能量。分子内的共价键通常保持完整。",
            f"Vaporization must overcome intermolecular attractions, including hydrogen bonding in {pair[0]}. Covalent bonds in the molecules remain intact.",
        ),
        ("hc_hbond_stability_mix", "hc_crystal_type_mp_err", "hc_intramol_hbond_bp_err"),
    )


def _hc_m5_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([1, 2, 3, 4])
    liquid = r"$\ce{ 2H2(g) + O2(g) -> 2H2O(l) }$" + r" $\Delta H_1=-571.6\,\mathrm{kJ/mol}$"
    vapour = r"$\ce{ 2H2(g) + O2(g) -> 2H2O(g) }$" + r" $\Delta H_2=-483.6\,\mathrm{kJ/mol}$"
    if unseen:
        zh, en = "水蒸气凝结为液态水", "water vapour condensing to liquid"
        formula, h = r"$(\Delta H_1-\Delta H_2)/2$", -44
    else:
        zh, en = "液态水转化成水蒸气", "liquid water turning to vapour"
        formula, h = r"$(\Delta H_2-\Delta H_1)/2$", 44
    return _question(
        (
            f"25 ℃ 下给出两条热化学方程式 {liquid} 和 {vapour}。求同温下 {n} mol {zh}的总焓变。",
            f"At 25 °C, consider {liquid} and {vapour}. Find the total enthalpy change for {n} mol of {en} at this temperature.",
        ),
        _amounts(n * h, -n * h, n * 2 * h, -527.6 * n, unit="kJ"),
        (
            f"按盖斯定律，用生成终态水的反应减去生成初态水的反应，消去氢气和氧气。系数均对应 2 mol 水，故取 {formula} 得 {h:g} kJ/mol，再乘 {n} mol。",
            f"By Hess's law, subtract formation of the initial state from formation of the final state to cancel hydrogen and oxygen. Both equations give 2 mol of water. Hence {formula} gives {h:g} kJ/mol. Multiply by {n} mol.",
        ),
        ("hc_hess_law_rev_sign", "hc_thermochem_state_coef", "hc_endo_exo_cond_mix"),
    )


def _hc_m5_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    unit = r"$\mathrm{mol/(L\cdot min)}$"
    eq = r"$\ce{ N2(g) + 3H2(g) <=> 2NH3(g) }$"
    rate = rng.choice([0.1, 0.2, 0.3, 0.4])
    a, b, u, v = ("H2", "N2", 3, 1) if unseen else ("N2", "NH3", 1, 2)
    return _question(
        (
            rf"在恒容合成氨反应 {eq} 中，一段时间内 $\ce{{ {a} }}$ 的平均消耗速率为 {rate * u:g} {unit}。用 $\ce{{ {b} }}$ 表示的平均速率是多少？",
            rf"In {eq} at fixed volume, the average consumption rate of $\ce{{ {a} }}$ is {rate * u:g} {unit}. Find the corresponding average rate for $\ce{{ {b} }}$.",
        ),
        [f"${rate * x:g}$ {unit}" for x in (v, u, 6, 0.5)],
        (
            f"同一时段各物质的浓度变化量绝对值之比等于系数比。已知速率除以 {u} 再乘 {v}，得到 {rate * v:g} {unit}。",
            f"Rates for individual species scale with stoichiometric coefficients. Divide by {u} and multiply by {v} to obtain {rate * v:g} {unit}.",
        ),
        ("hc_rate_stoich_var_err", "hc_atom_not_balanced", "hc_eq_flag_const_var_err"),
    )


def _hc_m5_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        eq, a, b = r"$\ce{ C(s) + CO2(g) <=> 2CO(g) }$", r"c(\ce{ CO })^2", r"c(\ce{ CO2 })"
    else:
        eq, a, b = (
            r"$\ce{ C(s) + H2O(g) <=> CO(g) + H2(g) }$",
            r"c(\ce{ CO })c(\ce{ H2 })",
            r"c(\ce{ H2O })",
        )
    return _question(
        (
            f"高温下 {eq} 达到平衡，仍有纯固体碳。浓度平衡常数怎样表示？",
            f"At high temperature {eq} reaches equilibrium with solid carbon present. Which expression gives the concentration equilibrium constant?",
        ),
        [
            rf"$\frac{{{a}}}{{{b}}}$",
            rf"$\frac{{{a}}}{{c(\ce{{C}}){b}}}$",
            rf"$\frac{{{b}}}{{{a}}}$",
            rf"${a}{b}$",
        ],
        (
            "纯固体碳不写入平衡常数表达式。用生成物浓度幂的乘积除以反应物浓度幂的乘积，指数取计量数。",
            "Omit pure solid carbon. Divide the product concentration terms by the reactant terms, using stoichiometric coefficients as powers.",
        ),
        ("hc_eq_solid_in_k_expr", "hc_hess_law_rev_sign", "hc_kp_mole_frac_err"),
    )


def _hc_m5_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    eq = r"$\ce{ N2(g) + 3H2(g) <=> 2NH3(g) },\ \Delta H<0$"
    condition = (
        ("平衡右移而 K 不变", "shift equilibrium right with K unchanged")
        if unseen
        else ("K 增大", "increase K")
    )
    return _question(
        (
            f"合成氨平衡 {eq} 中，气体视为理想气体。哪项单独改变能使{condition[0]}？",
            f"For the ideal-gas equilibrium {eq}, which single change will {condition[1]}?",
        ),
        [
            ("恒压降温", "Cool at constant pressure"),
            ("恒温压缩", "Compress isothermally"),
            ("恒温下加催化剂", "Add a catalyst at fixed temperature"),
            ("恒温恒容下充入氦气", "Add helium at fixed temperature and volume"),
        ],
        (
            "给定反应的 K 只随温度改变。正反应放热，降温使 K 增大。恒温压缩使平衡向气体较少的一侧移动。催化剂不改变 K 或反应焓。",
            "Only temperature changes K for this reaction. Cooling favours exothermic ammonia formation. Compression favours fewer gas molecules. Catalysis affects neither K nor reaction enthalpy.",
        ),
        ("hc_lechatelier_temp_dir", "hc_catalyst_shift_yield_err", "hc_rate_inert_gas_err"),
        answer=int(unseen),
    )


def _hc_m5_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    end = rng.choice([65, 70, 75]) if unseen else rng.choice([25, 30, 35])
    return _question(
        (
            f"仅改变温度，恒压下同一可逆气相反应从相同组成开始。升温后转化率曲线更早达到平台，平台值从 50% 变为 {end}%。正反应有何热效应？",
            f"At fixed pressure and initial composition, heating brings an equilibrium conversion curve to its plateau sooner. Conversion changes from 50% to {end}%. What is the forward heat effect?",
        ),
        [
            ("放热", "Exothermic"),
            ("吸热", "Endothermic"),
            ("焓变为零", "Zero enthalpy change"),
            ("只能判断反应速率", "Only a rate change can be inferred"),
        ],
        (
            "看平台高度判断平衡移动方向。升温有利于吸热方向，转化率升高对应正反应吸热，降低对应正反应放热。到达平台的时间反映快慢。",
            "Plateau height indicates the equilibrium shift. Heating favours the endothermic direction. A higher plateau means the forward reaction is endothermic. Time to plateau concerns rate.",
        ),
        ("hc_lechatelier_temp_dir", "hc_endo_exo_cond_mix", "hc_eq_flag_const_var_err"),
        answer=int(unseen),
    )


def _hc_m6_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    x = rng.choice([1, 2, 3])
    y = 14 - x
    if unseen:
        v, answer = 3, y - 0.301
        reason = (
            r"碱过量，混合后氢氧根浓度为原来的一半，pOH 增加约 0.30。",
            "Base is in excess. The remaining hydroxide concentration is halved, increasing pOH by about 0.30.",
        )
    else:
        v, answer = 1, 7
        reason = (
            "酸碱等体积，恰好中和，25 °C 时呈中性，pH 为 7。",
            "Equal volumes neutralize exactly. The resulting neutral solution has pH 7 at 25 °C.",
        )
    return _question(
        (
            rf"25 °C、$K_w=10^{{-14}}$ 时，将 10 mL pH 为 {x} 的盐酸和 {10 * v} mL pH 为 {y} 的氢氧化钠溶液混合。体积可加，混合后 pH 约为多少？",
            rf"At 25 °C ($K_w=10^{{-14}}$), mix 10 mL of hydrochloric acid at pH {x} with {10 * v} mL of NaOH at pH {y}. Assuming additive volumes, find the approximate pH.",
        ),
        [f"${answer:.2f}$", f"${y}.00$", "$7.00$" if unseen else "$6.00$", f"${x}.00$"],
        (
            rf"混合前，酸中氢离子与碱中氢氧根的浓度都是 $10^{{-{x}}}$ mol/L。{reason[0]}",
            rf"The initial acid and base concentrations are both $10^{{-{x}}}$ mol/L. {reason[1]}",
        ),
        ("hc_ph_mix_no_neutralize", "hc_kw_temp_neutral_ph7", "hc_ph_dilute_cross_7"),
    )


def _hc_m6_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    relation = ("质子守恒", "proton balance") if unseen else ("电荷守恒", "charge balance")
    na, h, oh, c, b, a = (
        rf"c(\ce{{ {x} }})" for x in ("Na+", "H+", "OH-", "CO3^2-", "HCO3-", "H2CO3")
    )
    return _question(
        (
            f"向纯水加入碳酸钠，忽略与空气的气体交换，按两级水解处理。哪一式直接表示{relation[0]}？",
            f"For a closed sodium carbonate solution with two stages of hydrolysis, which equation directly expresses the {relation[1]}?",
        ),
        [
            f"${na}+{h}=2{c}+{b}+{oh}$",
            f"${oh}={h}+{b}+2{a}$",
            f"${na}+{h}={c}+{b}+{oh}$",
            f"${oh}={h}+{b}+{a}$",
        ],
        (
            rf"电荷守恒中碳酸根的系数为 2。再用物料守恒 ${na}=2({c}+{b}+{a})$ 消去钠离子和碳酸根，得质子守恒式，碳酸的系数为 2。",
            "Carbonate counts twice in charge balance. Eliminate sodium and carbonate using total carbon to obtain proton balance. Carbonic acid has accepted two protons.",
        ),
        ("hc_hydrolysis_ion_order", "hc_charge_not_balanced", "hc_material_proton_bal_err"),
        answer=int(unseen),
    )


def _hc_m6_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    salt = "AgI" if unseen else "AgCl"
    other = "AgCl" if unseen else "AgI"
    data = r"$K_{\mathrm{sp}}(\ce{ AgCl })=1.8\times10^{-10}$，$K_{\mathrm{sp}}(\ce{ AgI })=8.5\times10^{-17}$"
    product = r"$\ce{Ag+}$"
    return _question(
        (
            f"25 °C 下 {data}。{salt} 在纯水中的饱和溶液与 {other} 的相比，{product} 浓度怎样？忽略络合。",
            f"At 25 °C, {data.replace('，', ', ')}. Compare {product} in separate saturated solutions of {salt} and {other} in pure water. Ignore complexes.",
        ),
        [
            ("前者较大", "Higher in the first"),
            ("前者较小", "Lower in the first"),
            ("两者相等", "Equal"),
            ("还需知道剩余固体质量", "The mass of excess solid is needed"),
        ],
        (
            r"两种盐均为 1∶1 型，纯水中 $c(\ce{Ag+})=\sqrt{K_{\mathrm{sp}}}$。氯化银对应的银离子浓度较大。",
            r"For either 1:1 salt, $c(\ce{Ag+})=\sqrt{K_{\mathrm{sp}}}$. Silver chloride gives the higher concentration.",
        ),
        ("hc_ksp_precip_conv_err", "hc_ksp_step_precip_err", "hc_eq_solid_in_k_expr"),
        answer=int(unseen),
    )


def _hc_m6_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    pole = ("正极", "positive electrode") if unseen else ("负极", "negative electrode")
    return _question(
        (
            f"锌、铜两片金属浸入稀硫酸并用导线连接，忽略溶解氧。原电池的{pole[0]}及对应电极反应是哪一项？",
            f"Zinc and copper are connected by a wire in dilute sulfuric acid. Ignoring dissolved oxygen, identify the {pole[1]} and its half-reaction.",
        ),
        [
            r"$\ce{ Zn }$, $\ce{ Zn -> Zn^2+ + 2e- }$",
            r"$\ce{ Cu }$, $\ce{ 2H+ + 2e- -> H2 }\uparrow$",
            r"$\ce{ Cu }$, $\ce{ Cu -> Cu^2+ + 2e- }$",
            r"$\ce{ Zn }$, $\ce{ Zn^2+ + 2e- -> Zn }$",
        ],
        (
            "锌是负极，发生氧化。电子经外电路到达正极铜片，氢离子在铜片上得电子析出氢气。溶液中由离子迁移导电。",
            "Zinc is oxidized at the negative electrode. Electrons travel through the wire to copper, where hydrogen ions are reduced. Ions carry current in the solution.",
        ),
        ("hc_electrochem_pole_swap", "hc_oxidant_reductant_swap", "hc_redox_e_not_balanced"),
        answer=int(unseen),
    )


def _hc_m6_k7(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    context = (
        (
            "钢管接直流电源负极，辅助阳极接正极",
            "The pipe is connected to the negative terminal of a DC supply and an auxiliary anode to the positive terminal",
        )
        if unseen
        else ("钢管接一块锌，未接外电源", "The pipe is wired to zinc with no external power supply")
    )
    return _question(
        (
            f"潮湿土壤中的{context[0]}。采用了哪种防腐方法？",
            f"A steel pipe lies in damp soil. {context[1]}. Identify the protection method.",
        ),
        [
            ("牺牲阳极的阴极保护", "Sacrificial-anode cathodic protection"),
            ("外加电流的阴极保护", "Impressed-current cathodic protection"),
            ("隔绝空气的涂层保护", "An air-excluding coating"),
            ("钢管作阳极钝化", "Passivation of the pipe as anode"),
        ],
        (
            "两种阴极保护都使钢管作阴极。锌作牺牲阳极时优先失电子。外加电流法由直流电源负极向钢管供电子。",
            "Both methods make steel the cathode. In one case zinc is oxidized. In the other, a DC supply delivers electrons to the pipe.",
        ),
        ("hc_metal_corrode_cathode", "hc_electrochem_pole_swap", "hc_active_anode_discharge_err"),
        answer=int(unseen),
    )


def _hc_m7_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([1, 2, 3, 4])
    eq = (
        r"$\ce{ 2Na2O2 + 2H2O -> 4NaOH + O2 }\uparrow$"
        if unseen
        else r"$\ce{ 2Na2O2 + 2CO2 -> 2Na2CO3 + O2 }$"
    )
    pairs = [(n / 2, n), (n, 2 * n), (n / 2, 2 * n), (n, n / 2)]
    return _question(
        (
            f"{n} mol 过氧化钠按 {eq} 完全反应。生成氧气和转移电子的物质的量依次是多少？",
            f"{n} mol of sodium peroxide reacts fully by {eq}. Give the amounts of oxygen gas and electrons transferred, respectively.",
        ),
        [f"$({a:g}, {b:g})$ mol" for a, b in pairs],
        (
            f"每消耗 2 mol 过氧化钠生成 1 mol 氧气。由 −1 价升到 0 价的两个氧原子共失两个电子，因此生成 {n / 2:g} mol 氧气，转移 {n} mol 电子。",
            f"Two moles of peroxide give one mole of oxygen gas. The two oxygen atoms oxidized from −1 to 0 lose two electrons. The amounts are {n / 2:g} and {n} mol.",
        ),
        ("hc_na2o2_fe_al_stoich", "hc_disprop_e_count_err", "hc_redox_e_not_balanced"),
    )


def _hc_m7_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    obs = (
        (
            "先不变红，再加少量过氧化氢溶液后变红",
            "Red develops only after adding a little hydrogen peroxide",
        )
        if unseen
        else ("立即变红", "The solution immediately turns red")
    )
    return _question(
        (
            f"稀酸性溶液可能含有亚铁离子或铁离子，无其他干扰。滴加硫氰化钾溶液，{obs[0]}。能得出什么结论？",
            f"A dilute acidic sample may contain iron(II) or iron(III), without interferences. Add potassium thiocyanate. {obs[1]}. What follows?",
        ),
        [
            (r"原液中有 $\ce{Fe^3+}$", "Iron(III) was present initially"),
            (
                r"原液中检出 $\ce{Fe^2+}$，未检出 $\ce{Fe^3+}$",
                "Iron(II) was detected and iron(III) was not detected initially",
            ),
            ("原液中两者都没有", "Neither ion was present"),
            ("原液中两者都有", "Both were present initially"),
        ],
        (
            "硫氰酸根与铁离子形成红色配合物。先滴加显色试剂，再氧化。立即显红只能确认原有铁离子，不能据此排除亚铁离子。",
            "Iron(III) forms a red complex with thiocyanate. Red only after oxidation indicates iron(II). Immediate red does not rule out iron(II).",
        ),
        ("hc_fe2_fe3_test_mix", "hc_ion_test_order_interfere", "hc_ox_state_assign_err"),
        answer=int(unseen),
    )


def _hc_m7_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    n = rng.choice([0.1, 0.2, 0.5, 1])
    end = (
        ("沉淀刚好完全溶解", "the precipitate has just redissolved")
        if unseen
        else ("沉淀量恰好达到最大", "the amount of precipitate first reaches its maximum")
    )
    return _question(
        (
            f"向含 {n:g} mol 氯化铝的溶液中逐滴加入氢氧化钠溶液。按计量关系，{end[0]}时共消耗多少氢氧化钠？",
            f"NaOH solution is added gradually to a solution containing {n:g} mol of aluminium chloride. How much NaOH has reacted when {end[1]}?",
        ),
        _amounts(3 * n, 4 * n, n, 6 * n),
        (
            r"每摩尔铝离子先消耗 3 mol 氢氧根形成沉淀。沉淀再按 $\ce{ Al(OH)3 + OH- -> [Al(OH)4]- }$ 溶解，共需 4 mol 氢氧根。",
            "Each mole of aluminium ions consumes 3 mol of hydroxide to precipitate. Redissolution as tetrahydroxoaluminate consumes another mole, making 4 mol in total.",
        ),
        ("hc_al_amphoteric_curve_err", "hc_na2o2_fe_al_stoich", "hc_charge_not_balanced"),
        answer=int(unseen),
    )


def _hc_m7_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    case = (
        (
            "观察浓硫酸干燥湿润氢气的原理，再分析热浓硫酸与铜反应生成二氧化硫的原因",
            "Consider the drying of hydrogen by concentrated sulfuric acid and the formation of sulfur dioxide when hot concentrated sulfuric acid reacts with copper",
        )
        if unseen
        else (
            "蔗糖遇浓硫酸先炭化，随后部分碳被浓硫酸氧化并有二氧化硫生成",
            "Concentrated sulfuric acid first chars sucrose and then oxidizes some of the carbon, forming sulfur dioxide",
        )
    )
    return _question(
        (
            f"{case[0]}。这两步依次体现浓硫酸的什么性质？",
            f"{case[1]}. Which properties of the acid are involved, in order?",
        ),
        [
            ("脱水性、强氧化性", "Dehydration, strong oxidizing power"),
            ("吸水性、强氧化性", "Water absorption, strong oxidizing power"),
            ("脱水性、难挥发性", "Dehydration, low volatility"),
            ("吸水性、漂白性", "Water absorption, bleaching"),
        ],
        (
            "吸水性针对已有的水。脱水性使有机物中的氢、氧按水的组成比脱去。硫由 +6 价降到 +4 价，说明浓硫酸作氧化剂。",
            "Absorption removes existing water. Dehydration removes H and O from an organic compound in a 2:1 ratio. Reduction of sulfur from +6 to +4 shows oxidizing action.",
        ),
        ("hc_n_s_cl_redox_prod", "hc_oxidant_reductant_swap", "hc_so2_bleach_vs_redox"),
        answer=int(unseen),
    )


def _hc_m7_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    colour = ("蓝", "blue") if unseen else ("红", "red")
    return _question(
        (
            f"烧瓶中充满单一气体。用紫色石蕊试液做喷泉实验，液体几乎充满烧瓶并变{colour[0]}，原气体可能是什么？",
            f"A flask contains a pure gas. In a fountain demonstration, purple litmus solution nearly fills the flask and turns {colour[1]}. Which gas fits?",
        ),
        [r"$\ce{ HCl }$", r"$\ce{ NH3 }$", r"$\ce{ N2 }$", r"$\ce{ CH4 }$"],
        (
            "氯化氢、氨都极易溶于水，使瓶内压强下降。氯化氢水溶液使石蕊变红，氨水使石蕊变蓝。",
            "Hydrogen chloride and ammonia dissolve readily and lower the pressure. The acidic solution turns litmus red, the alkaline one blue.",
        ),
        ("hc_fountain_no2_vol_err", "hc_weak_elec_dilute_ka", "hc_n_s_cl_redox_prod"),
        answer=int(unseen),
    )


def _hc_m8_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    formula, count, lengths = rng.choice(
        [
            (r"$\ce{ C4H10 }$", 2, "4, 3"),
            (r"$\ce{ C5H12 }$", 3, "5, 4, 3"),
        ]
    )
    if unseen:
        stem = (
            f"把 {formula} 的直链烷烃排除后，还剩多少种不同的碳骨架？",
            f"How many carbon skeletons of {formula} remain after excluding the straight-chain alkane?",
        )
    else:
        stem = (
            f"分子式为 {formula} 的烷烃共有多少种碳链异构体？",
            f"How many distinct carbon skeletons are possible for {formula}?",
        )
    return _question(
        stem,
        ["$1$", "$2$", "$3$", "$4$"],
        (
            f"按最长碳链所含碳原子数分类，依次为 {lengths}，本题中每类各有一种骨架。共 {count} 种，其中直链 1 种。",
            f"Group by longest chain length: {lengths}. Each group here contains one skeleton. Of {count} structures, one is unbranched.",
        ),
        ("hc_organic_isomer_count", "hc_organic_valence_over", "hc_ch4_planar_isomer_err"),
        answer=count - 1 - int(unseen),
    )


def _hc_m8_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    c, degree = rng.choice([4, 5, 6]), rng.choice([1, 2, 3])
    h = 2 * c + 2 - 2 * degree
    formula = rf"$\ce{{ C{c}H{h} }}$"
    if unseen:
        stem = (
            f"某烃含 {c} 个碳原子，不饱和度为 {degree}。每个分子有多少个氢原子？",
            f"A hydrocarbon has {c} carbons and {degree} degree(s) of unsaturation. Find the hydrogen count.",
        )
        choices = [h, h + 1, 2 * c + 2, h - 1]
    else:
        stem = (
            f"分子式为 {formula} 的烃，不饱和度是多少？",
            f"Find the degree of unsaturation of {formula}.",
        )
        choices = [degree, 0, degree * 2, degree + 4]
    return _question(
        stem,
        [f"${a}$" for a in choices],
        (
            f"含 {c} 个碳原子的烷烃有 {2 * c + 2} 个氢原子。每少 2 个氢，不饱和度增大 1。{formula} 少 {2 * degree} 个氢。",
            f"The acyclic saturated hydrocarbon has {2 * c + 2} H atoms. Each missing pair adds one unit of unsaturation. {formula} lacks {2 * degree} H atoms.",
        ),
        ("hc_organic_valence_over", "hc_organic_isomer_count", "hc_sigma_pi_count_err"),
    )


def _hc_m8_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    kind = ("消去反应", "elimination") if unseen else ("加成反应", "addition")
    return _question(
        (
            f"下列生成指定产物的反应中，哪一个属于{kind[0]}？",
            f"Which process is an {kind[1]} reaction?",
        ),
        [
            (
                "乙烯与溴反应生成 1,2-二溴乙烷",
                "Ethene reacts with bromine to form 1,2-dibromoethane",
            ),
            (
                "溴乙烷与氢氧化钠乙醇溶液共热生成乙烯",
                "Bromoethane heated with ethanolic NaOH gives ethene",
            ),
            (
                "甲烷与氯气光照生成一氯甲烷和氯化氢",
                "Methane and chlorine under light give chloromethane and hydrogen chloride",
            ),
            (
                "苯与液溴在溴化铁催化下生成溴苯",
                "Benzene reacts with bromine under iron(III) bromide catalysis to give bromobenzene",
            ),
        ],
        (
            "乙烯与溴加成，双键变成单键。溴乙烷发生消去，形成碳碳双键。甲烷氯代和苯环溴代都是取代。",
            "Ethene adds bromine across its double bond. Eliminating H and Br from bromoethane forms a double bond. Chlorination of methane and bromination of benzene are substitutions.",
        ),
        ("hc_add_vs_sub_mech_err", "hc_haloalkane_sub_elim_swap", "hc_sigma_pi_count_err"),
        answer=int(unseen),
    )


def _hc_m8_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    origin = (
        ("乙酸羧基中的羟基", "the hydroxyl group of the acid")
        if unseen
        else ("乙醇的羟基", "the alcohol group")
    )
    return _question(
        (
            rf"乙酸与乙醇在浓硫酸催化、加热条件下酯化。用 $^{{18}}\mathrm{{O}}$ 只标记{origin[0]}中的氧，忽略氧交换，标记主要出现在哪里？",
            rf"Ethanoic acid and ethanol are heated with a sulfuric acid catalyst. Only the oxygen in {origin[1]} is labelled $^{{18}}\mathrm{{O}}$. Ignoring exchange, where does the label go in the products?",
        ),
        [
            ("酯中与乙基相连的氧", "Ester oxygen bonded to the ethyl group"),
            ("生成的水", "Water formed"),
            ("酯的羰基氧", "Carbonyl oxygen of the ester"),
            ("酯的两个氧各占一半", "Equally on both ester oxygens"),
        ],
        (
            "按酸脱羟基、醇脱氢分析，乙醇中的氧留在酯中，乙酸羟基的氧进入水中。逆反应是酯的水解。",
            "The acid loses OH and the alcohol loses H. The alcohol oxygen remains in the ester, and the acid hydroxyl oxygen enters water. Hydrolysis reverses esterification.",
        ),
        ("hc_ethanol_ester_bond_err", "hc_func_group_hydrolysis", "hc_organic_func_interfere"),
        answer=int(unseen),
    )


def _hc_m8_k6(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    target = ("氨基酸", "amino acids") if unseen else ("葡萄糖", "glucose")
    return _question(
        (
            f"哪一组中的两种物质完全水解后都只得到{target[0]}这一类产物？",
            f"Which pair yields only {target[1]} on complete hydrolysis?",
        ),
        [
            ("淀粉和纤维素", "Starch and cellulose"),
            ("蚕丝蛋白和软骨胶原蛋白", "Silk protein and cartilage collagen"),
            ("蔗糖和麦芽糖", "Sucrose and maltose"),
            ("花生油和牛脂", "Peanut oil and beef tallow"),
        ],
        (
            "淀粉和纤维素完全水解只生成葡萄糖，蛋白质完全水解得到氨基酸。蔗糖水解还产生果糖，油脂酸性水解得到甘油和高级脂肪酸。",
            "Starch and cellulose yield only glucose. Proteins yield amino acids. Sucrose gives fructose as well as glucose. Acidic hydrolysis of fats gives glycerol and fatty acids.",
        ),
        ("hc_func_group_hydrolysis", "hc_sugar_polymer_isomer_err", "hc_sugar_hydrolysis_no_base"),
        answer=int(unseen),
    )


def _hc_m9_k1(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    size = rng.choice([100, 250, 500])
    effect = ("偏高", "too high") if unseen else ("偏低", "too low")
    return _question(
        (
            f"称取氯化钠，用 {size} mL 容量瓶配制溶液。其他操作正确，哪一项会使实际浓度{effect[0]}？",
            f"Prepare NaCl solution from solid in a {size} mL volumetric flask. Which action alone makes the actual concentration {effect[1]}?",
        ),
        [
            ("转移后未洗涤有残液的烧杯", "Leave some solution in the beaker without rinsing it"),
            ("定容时俯视刻度线", "View the mark from above while filling"),
            ("转移前容量瓶中有少量蒸馏水", "Leave a little distilled water in the clean flask"),
            ("溶液冷却至室温后才转移", "Cool to room temperature before transferring"),
        ],
        (
            "烧杯中残留溶液使转入的溶质减少，浓度偏低。定容时俯视会使实际体积偏小，浓度偏高。容量瓶中少量蒸馏水不影响最终体积。",
            "Solute lost in the beaker lowers concentration. Viewing the mark from above causes underfilling, raising concentration. Residual distilled water has no effect after filling to the mark.",
        ),
        ("hc_volumetric_flask_err", "hc_conc_dilute_vol_mix", "hc_molar_mass_na_unit"),
        answer=int(unseen),
    )


def _hc_m9_k2(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    gas = r"$\ce{ CO2 }$" if unseen else r"$\ce{ Cl2 }$"
    return _question(
        (
            f"分析洗气装置图。{gas} 中混有少量氯化氢和水蒸气，要求尽量保留目标气体，最后得到干燥气体。洗气瓶应如何排列？",
            f"In a gas-treatment diagram, {gas} contains traces of hydrogen chloride and water vapour. Which sequence minimizes loss of the target gas and leaves it dry?",
        ),
        [
            (
                ("碳酸钠溶液、浓硫酸", "Sodium carbonate, then concentrated sulfuric acid")
                if unseen
                else ("饱和食盐水、浓硫酸", "Saturated brine, then concentrated sulfuric acid")
            ),
            (
                (
                    "饱和碳酸氢钠溶液、浓硫酸",
                    "Saturated sodium bicarbonate, then concentrated sulfuric acid",
                )
                if unseen
                else (
                    "亚硫酸钠溶液、浓硫酸",
                    "Sodium sulfite solution, then concentrated sulfuric acid",
                )
            ),
            ("浓硫酸、饱和食盐水", "Concentrated sulfuric acid, then saturated brine"),
            ("氢氧化钠溶液、浓硫酸", "Sodium hydroxide solution, then concentrated sulfuric acid"),
        ],
        (
            "氯气用饱和食盐水洗涤可减少损失。二氧化碳用饱和碳酸氢钠溶液除去氯化氢，还能补充二氧化碳。水溶液洗气后再干燥。",
            "Brine limits chlorine loss. Bicarbonate removes hydrogen chloride while releasing more carbon dioxide. Dry the gas after the aqueous wash.",
        ),
        ("hc_n_s_cl_redox_prod", "hc_exp_gas_purify_order", "hc_ion_test_order_interfere"),
        answer=int(unseen),
    )


def _hc_m9_k3(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    solvent, en, rho = (
        ("环己烷", "cyclohexane", 0.78) if unseen else ("四氯化碳", "carbon tetrachloride", 1.59)
    )
    return _question(
        (
            f"在萃取示意图中，用与水不互溶的{solvent}从稀碘水中萃取碘。已知该溶剂密度约 {rho} g/mL，碘在其中更易溶。静置后哪层为富碘层，如何分离？",
            f"Iodine is extracted from dilute iodine water with immiscible {en} (density {rho} g/mL). Iodine dissolves better in this solvent. Which layer is iodine-rich, and how is it separated?",
        ),
        [
            ("下层，分液", "Lower, separating funnel"),
            ("上层，分液", "Upper, separating funnel"),
            ("下层，过滤", "Lower, filtration"),
            ("上层，过滤", "Upper, filtration"),
        ],
        (
            f"富碘层是有机层。将 {rho} g/mL 与水的密度约 1.00 g/mL 比较即可定位。两种互不相溶的液体用分液漏斗分离。",
            f"The organic layer is rich in iodine. Compare {rho} g/mL with about 1.00 g/mL for water. Use a separating funnel for immiscible liquids.",
        ),
        ("hc_extract_distill_op_err", "hc_organic_func_interfere", "hc_conc_dilute_vol_mix"),
        answer=int(unseen),
    )


def _hc_m9_k4(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    effect = ("偏低", "too low") if unseen else ("偏高", "too high")
    return _question(
        (
            f"用氢氧化钠标准溶液滴定定量移取的盐酸，其他操作正确。哪项操作会使测得的盐酸浓度{effect[0]}？",
            f"Standard sodium hydroxide titrates a measured aliquot of hydrochloric acid. Which single action makes the calculated acid concentration {effect[1]}?",
        ),
        [
            (
                "滴定管尖嘴起初有气泡，终点时气泡消失",
                "A tip bubble initially present disappears during titration",
            ),
            ("仅在终点俯视滴定管刻度读数", "Read the burette from above only at the endpoint"),
            ("锥形瓶洗净后有少量蒸馏水", "Leave a little distilled water in the clean flask"),
            (
                "用少量蒸馏水冲洗锥形瓶内壁",
                "Wash down the flask walls with a little distilled water",
            ),
        ],
        (
            "气泡消失时部分碱液填充尖嘴，使读出的用量偏大。滴定管刻度向下增大，终读数俯视会使读出的用量偏小。盐酸测定值与碱液读出用量成正比。",
            "Filling a tip bubble overstates the volume delivered. Burette readings increase downwards, so viewing the final level from above understates it. The acid result scales with the recorded volume.",
        ),
        ("hc_titration_vol_dir_err", "hc_conc_dilute_vol_mix", "hc_ph_mix_no_neutralize"),
        answer=int(unseen),
    )


def _hc_m9_k5(rng: random.Random, *, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        return _question(
            (
                r"检验硫酸根时，若样品还可能含 $\ce{SO3^2-}$，用稀硝酸代替稀盐酸酸化的主要风险是什么？",
                r"A sample tested for sulfate may contain $\ce{SO3^2-}$. Why is acidifying with dilute nitric acid instead of hydrochloric acid a problem?",
            ),
            [
                (
                    "亚硫酸根被氧化为硫酸根，造成假阳性",
                    "Sulfite may oxidize to sulfate, giving a false positive",
                ),
                ("硝酸根与钡离子形成白色沉淀", "Nitrate precipitates with barium"),
                (
                    "硫酸钡在稀硝酸中大量溶解",
                    "Barium sulfate dissolves readily in dilute nitric acid",
                ),
                ("硝酸根被氧化为硫酸根", "Nitrate is oxidized to sulfate"),
            ],
            (
                "硝酸具有氧化性，能将 +4 价硫氧化到 +6 价，产生样品中原本可能没有的硫酸根。",
                "Nitric acid can oxidize sulfur from +4 to +6, creating sulfate that may have been absent initially.",
            ),
            ("hc_ion_coexist_hidden_err", "hc_ksp_precip_conv_err", "hc_atom_not_balanced"),
        )
    return _question(
        (
            r"样品中可能含 $\ce{Ag+}$、$\ce{CO3^2-}$ 或 $\ce{SO3^2-}$ 等干扰离子。以下哪项结果可作为检出硫酸根的依据？",
            "Silver, carbonate or sulfite ions may interfere. Which result supports the presence of sulfate?",
        ),
        [
            (
                "足量稀盐酸酸化无明显现象，再加氯化钡溶液有白色沉淀",
                "No visible change with excess dilute HCl, then a white precipitate with barium chloride",
            ),
            ("直接加氯化钡溶液出现白色沉淀", "A white precipitate with barium chloride alone"),
            (
                "稀硝酸酸化后加氯化钡溶液有白色沉淀",
                "A white precipitate with barium chloride after dilute nitric acid",
            ),
            ("加稀盐酸就出现白色沉淀", "A white precipitate with dilute HCl alone"),
        ],
        (
            "先加稀盐酸排查氯化银并消除碳酸根和亚硫酸根的干扰。再加氯化钡，白色硫酸钡沉淀可作为证据。",
            "Dilute hydrochloric acid first checks for silver and removes carbonate and sulfite. A subsequent white barium sulfate precipitate supports sulfate.",
        ),
        ("hc_ion_test_order_interfere", "hc_n_s_cl_redox_prod", "hc_ion_coexist_hidden_err"),
    )


def _hc_u01_t03_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 电解质与非电解质定义边界（单质/混合物/CO2/NH3）
    pool = (
        [
            (
                r"下列物质中，属于电解质且在该状态下能直接导电的是：",
                r"Which substance is an electrolyte that conducts electricity directly in the given state?",
                r"熔融 $\text{NaCl}$",
                r"Molten $\text{NaCl}$",
                [r"$\text{CO}_2$ 气体", r"稀盐酸", r"金属铜"],
                [r"$\text{CO}_2$ gas", r"Dilute hydrochloric acid (mixture)", r"Metallic copper"],
                r"熔融 $\text{NaCl}$ 是化合物，在熔融状态下自身电离出自由移动的 $\text{Na}^+$ 和 $\text{Cl}^-$ 而导电，属于电解质。",
                r"Molten $\text{NaCl}$ is a compound that self-ionizes into mobile $\text{Na}^+$ and $\text{Cl}^-$.",
            ),
            (
                r"下列物质中，在给出状态下属于电解质且能直接导电的是：",
                r"Which material is an electrolyte that directly conducts in the stated form?",
                r"熔融 $\text{KNO}_3$",
                r"Molten $\text{KNO}_3$",
                [r"$\text{SO}_2$ 气体", r"$\text{NaOH}$ 溶液", r"石墨棒"],
                [
                    r"$\text{SO}_2$ gas",
                    r"Aqueous $\text{NaOH}$ solution (mixture)",
                    r"Graphite rod",
                ],
                r"$\text{KNO}_3$ 是离子化合物，熔融时自身电离出 $\text{K}^+$ 和 $\text{NO}_3^-$；$\text{SO}_2$ 为非电解质，溶液是混合物，石墨是单质。",
                r"Molten $\text{KNO}_3$ contains mobile ions; $\text{SO}_2$ is a non-electrolyte and graphite is an element.",
            ),
            (
                r"从纯净物与自身电离角度判断，下列选项中既是电解质又能直接导电的是：",
                r"From pure compound and self-ionization criteria, which option is both an electrolyte and directly conductive?",
                r"熔融 $\text{KOH}$",
                r"Molten $\text{KOH}$",
                [r"$\text{NH}_3$ 气体", r"稀硫酸", r"金属铝"],
                [r"$\text{NH}_3$ gas", r"Dilute $\text{H}_2\text{SO}_4$", r"Aluminum metal"],
                r"熔融 $\text{KOH}$ 为化合物且自身电离出自由移动的 $\text{K}^+$ 与 $\text{OH}^-$；$\text{NH}_3$ 自身不电离为非电解质，稀硫酸和铝分别属于混合物和单质。",
                r"Molten $\text{KOH}$ is a pure compound yielding mobile $\text{K}^+$ and $\text{OH}^-$ ions in the melt.",
            ),
        ]
        if not unseen
        else [
            (
                r"下列关于电解质与非电解质定义边界的说法，正确的是：",
                r"Which statement about the boundary between electrolytes and non-electrolytes is correct?",
                r"$\text{BaSO}_4$ 难溶于水，但溶解的部分在水中完全电离，属于强电解质",
                r"$\text{BaSO}_4$ is sparingly soluble, but the dissolved fraction dissociates fully, making it a strong electrolyte",
                [
                    r"$\text{NH}_3$ 溶于水能导电，因此 $\text{NH}_3$ 本身属于电解质",
                    r"液态 $\text{HCl}$ 不导电，因此 $\text{HCl}$ 是非电解质",
                    r"稀硫酸能导电，所以稀硫酸是电解质",
                ],
                [
                    r"Aqueous $\text{NH}_3$ conducts electricity, so $\text{NH}_3$ itself is an electrolyte",
                    r"Liquid $\text{HCl}$ does not conduct, so $\text{HCl}$ is a non-electrolyte",
                    r"Dilute $\text{H}_2\text{SO}_4$ conducts, so it is an electrolyte",
                ],
                r"电解质必须是化合物，且自身在水溶液或熔融状态下电离；$\text{NH}_3/\text{CO}_2$ 与水反应生成的新物质电离，自身为非电解质；稀硫酸是混合物，不属于电解质或非电解质。",
                r"Electrolytes must be compounds. The dissolved portion of $\text{BaSO}_4$ dissociates in water.",
            ),
            (
                r"依据电解质的定义，下列判断完全准确的是：",
                r"Based on self-ionization and pure-compound rules, which statement is accurate?",
                r"$\text{AgCl}$ 虽难溶于水，但其溶解部分与熔融态均完全电离，属于强电解质",
                r"Although $\text{AgCl}$ is sparingly soluble, its dissolved and molten portions ionize completely as a strong electrolyte",
                [
                    r"$\text{SO}_2$ 溶于水生成亚硫酸并导电，故 $\text{SO}_2$ 是电解质",
                    r"氨水能导电，因此氨水是弱电解质",
                    r"铜丝导电能力强，属于强电解质",
                ],
                [
                    r"$\text{SO}_2$ dissolves in water to conduct, so $\text{SO}_2$ is an electrolyte",
                    r"Ammonia water conducts, so ammonia water is a weak electrolyte",
                    r"Copper wire conducts strongly, so it is a strong electrolyte",
                ],
                r"强弱电解质看电离程度而非溶解度，$\text{AgCl}$ 属强电解质；$\text{SO}_2$ 本身不电离为非电解质；氨水为混合物、铜丝为单质。",
                r"$\text{AgCl}$ ionizes completely in molten/dissolved states; $\text{SO}_2$ is a non-electrolyte and mixtures/elements are excluded.",
            ),
            (
                r"辨析下列物质的电解质类别与导电性关系，描述正确的是：",
                r"Which statement accurately distinguishes electrolyte classification and conductivity?",
                r"$\text{CH}_3\text{COOH}$ 溶于水只部分电离，属于弱电解质",
                r"$\text{CH}_3\text{COOH}$ ionizes only partially in water and is a weak electrolyte",
                [
                    r"$\text{CO}_2$ 溶于水导电，故 $\text{CO}_2$ 属于弱电解质",
                    r"$\text{NaCl}$ 溶液能导电，所以 $\text{NaCl}$ 溶液属于电解质",
                    r"蔗糖与酒精溶于水不导电，且两者均属于混合物",
                ],
                [
                    r"$\text{CO}_2$ conducts in water, so $\text{CO}_2$ is a weak electrolyte",
                    r"Aqueous $\text{NaCl}$ conducts, so the solution is an electrolyte",
                    r"Sucrose and ethanol do not conduct and are mixtures",
                ],
                r"$\text{CH}_3\text{COOH}$ 在水溶液中能自身部分电离出 $\text{H}^+$ 和 $\text{CH}_3\text{COO}^-$，属于弱电解质；$\text{CO}_2$ 是非电解质，溶液是混合物。",
                r"Acetic acid ionizes partially in water (weak electrolyte), while $\text{CO}_2$ does not self-ionize.",
            ),
        ]
    )
    q = rng.choice(pool)
    return kc_spec(
        stem_zh=q[0],
        stem_en=q[1],
        correct_zh=q[2],
        correct_en=q[3],
        distractors_zh=q[4],
        distractors_en=q[5],
        misc_codes=(
            "hc_electrolyte_self_ion",
            "hc_pure_mixture_allotrope_err",
            "hc_oxide_class_cross_err",
        ),
        explanation_zh=q[6],
        explanation_en=q[7],
        steps_zh=(
            r"第1步（排单质与混合物）：电解质和非电解质的前提必须是纯净物中的化合物，先排除金属单质与溶液。",
            r"第2步（辨自身电离）：判断导电离子是否由该物质自身电离产生（排除 $\text{CO}_2/\text{NH}_3/\text{SO}_2$ 等反应生离子者）。",
            r"第3步（分强弱与溶解度）：判断强电解质要看溶于水的部分能否完全电离，不能只看溶解度（如 $\text{BaSO}_4$）。",
        ),
    )


def _hc_u01_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Instead of presenting invalid equations, ask for a missing coefficient and a charge check.
    samples = [
        (
            "铁粉与氯化铁溶液反应",
            "Iron reacts with iron(III) chloride",
            r"$\ce{Fe^3+}$",
            r"$\ce{ Fe + 2Fe^3+ -> 3Fe^2+ }$",
            2,
            6,
        ),
        (
            "铝与足量稀盐酸反应",
            "Aluminium reacts with excess dilute hydrochloric acid",
            r"$\ce{H+}$",
            r"$\ce{ 2Al + 6H+ -> 2Al^3+ + 3H2 }\uparrow$",
            6,
            6,
        ),
        (
            "氯气将碘离子氧化为碘单质",
            "Chlorine oxidizes iodide to iodine",
            r"$\ce{I-}$",
            r"$\ce{ Cl2 + 2I- -> 2Cl- + I2 }$",
            2,
            -2,
        ),
        (
            "铜片浸入硝酸银溶液",
            "Copper reacts with silver nitrate",
            r"$\ce{Ag+}$",
            r"$\ce{ Cu + 2Ag+ -> Cu^2+ + 2Ag }$",
            2,
            2,
        ),
        (
            "稀盐酸和碳酸钙反应放出二氧化碳",
            "Dilute hydrochloric acid reacts with calcium carbonate",
            r"$\ce{H+}$",
            r"$\ce{ CaCO3 + 2H+ -> Ca^2+ + H2O + CO2 }\uparrow$",
            2,
            2,
        ),
        (
            "氯气将亚铁离子氧化为铁离子",
            "Chlorine oxidizes iron(II) to iron(III)",
            r"$\ce{Fe^2+}$",
            r"$\ce{ 2Fe^2+ + Cl2 -> 2Fe^3+ + 2Cl- }$",
            2,
            4,
        ),
    ]
    desc, en, ion, eq, coeff, charge = rng.choice(samples[3:] if unseen else samples[:3])
    pairs = [(coeff, charge), (coeff - 1, charge), (coeff, -charge), (2 * coeff, 2 * charge)]
    return _question(
        (
            f"{desc}。用最简整数系数配平离子方程式，{ion} 的系数、反应物侧净电荷依次是多少？",
            f"{en}. Balance the net ionic equation with least whole numbers. Give the coefficient of {ion} and the net charge on the reactant side.",
        ),
        [f"$({a}, {b:+d})$" for a, b in pairs],
        (
            f"由原子守恒与电荷守恒得 {eq}。{ion} 的系数为 {coeff}，两侧净电荷都是 {charge:+d}。",
            f"Balancing atoms and charge gives {eq}. The coefficient of {ion} is {coeff}, and each side has net charge {charge:+d}.",
        ),
        ("hc_atom_not_balanced", "hc_charge_not_balanced", "hc_redox_e_not_balanced"),
        (
            "先按实际存在形式写出参加反应的微粒。",
            "逐种核对反应前后的原子个数，再把系数约到最简。",
            "将每个离子的电荷数乘以系数，分侧求代数和。",
        ),
    )


def _hc_u01_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    cases = [
        (
            "二氧化锰和浓盐酸",
            "Manganese dioxide and concentrated hydrochloric acid",
            r"$\ce{MnO2 + 4HCl} \xrightarrow{\text{加热}} \ce{MnCl2 + 2H2O + Cl2}\uparrow$",
            "MnO2",
            "HCl",
            "Cl2",
            "MnCl2",
            "Cl",
            "Mn",
        ),
        (
            "铜和浓硫酸",
            "Copper and concentrated sulfuric acid",
            r"$\ce{Cu + 2H2SO4} \xrightarrow{\text{加热}} \ce{CuSO4 + 2H2O + SO2}\uparrow$",
            "H2SO4",
            "Cu",
            "CuSO4",
            "SO2",
            "Cu",
            "S",
        ),
        (
            "铁和氯化铜溶液",
            "Iron and copper(II) chloride solution",
            r"$\ce{ Fe + CuCl2 -> FeCl2 + Cu }$",
            "CuCl2",
            "Fe",
            "FeCl2",
            "Cu",
            "Fe",
            "Cu",
        ),
        (
            "高锰酸钾和浓盐酸",
            "Potassium permanganate and concentrated hydrochloric acid",
            r"$\ce{ 2KMnO4 + 16HCl -> 2KCl + 2MnCl2 + 8H2O + 5Cl2 }\uparrow$",
            "KMnO4",
            "HCl",
            "Cl2",
            "MnCl2",
            "Cl",
            "Mn",
        ),
        (
            "铜和稀硝酸",
            "Copper and dilute nitric acid",
            r"$\ce{ 3Cu + 8HNO3 -> 3Cu(NO3)2 + 4H2O + 2NO }\uparrow$",
            "HNO3",
            "Cu",
            "Cu(NO3)2",
            "NO",
            "Cu",
            "N",
        ),
        (
            "氯气和冷的稀氢氧化钠溶液",
            "Chlorine and cold dilute sodium hydroxide",
            r"$\ce{ Cl2 + 2NaOH -> NaCl + NaClO + H2O }$",
            "Cl2",
            "Cl2",
            "NaClO",
            "NaCl",
            "Cl",
            "Cl",
        ),
    ]
    zh, en, eq, ox, red, po, pr, up, down = rng.choice(cases[3:] if unseen else cases[:3])
    label, label_en = (
        ("还原剂和还原产物", "reductant and reduction product")
        if unseen
        else ("氧化剂和氧化产物", "oxidant and oxidation product")
    )
    pairs = (
        [(red, pr), (ox, po), (red, po), (pr, ox)]
        if unseen
        else [(ox, po), (red, pr), (ox, pr), (po, red)]
    )
    if ox == red:
        pairs[2] = ("NaOH", po)
    eq_en = eq.replace("加热", "heat")
    return _question(
        (
            f"{zh}发生反应 {eq}。其中的{label}依次是什么？",
            f"{en} react as follows. {eq_en} Identify the {label_en}, in order.",
        ),
        [rf"$\ce{{ {a} }},\ \ce{{ {b} }}$" for a, b in pairs],
        (
            rf"由 {up} 升价知 $\ce{{ {red} }}$ 为还原剂，氧化产物为 $\ce{{ {po} }}$。由 {down} 降价知 $\ce{{ {ox} }}$ 为氧化剂，还原产物为 $\ce{{ {pr} }}$。",
            rf"{up} is oxidized, so $\ce{{ {red} }}$ is the reductant and $\ce{{ {po} }}$ the oxidation product. {down} is reduced, so $\ce{{ {ox} }}$ is the oxidant and $\ce{{ {pr} }}$ the reduction product.",
        ),
        ("hc_oxidant_reductant_swap", "hc_ox_state_assign_err", "hc_disprop_e_count_err"),
        (
            "标出发生价态变化的原子。",
            "在反应物中找失电子的还原剂和得电子的氧化剂。",
            "追踪变价原子的去向，区分氧化产物和还原产物。",
        ),
    )


def _hc_u02_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Na2O2 与 H2O/CO2 自身歧化方程式与电子转移计量
    if not unseen:
        n_na2o2 = rng.choice([1, 2, 3, 4])
        e_ans = n_na2o2
        s_zh = rf"在反应 $\ce{{ 2Na2O2 + 2CO2 -> 2Na2CO3 + O2 }}$ 中，若有 ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ 完全反应，则转移的电子数为："
        s_en = rf"In $\ce{{ 2Na2O2 + 2CO2 -> 2Na2CO3 + O2 }}$, how many electrons transfer when ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ reacts?"
        c_zh, c_en = rf"${e_ans}N_A$", rf"${e_ans}N_A$"
        d_zh = [rf"${2 * e_ans}N_A$", rf"${4 * e_ans}N_A$", rf"${0.5 * e_ans:g}N_A$"]
        d_en = [rf"${2 * e_ans}N_A$", rf"${4 * e_ans}N_A$", rf"${0.5 * e_ans:g}N_A$"]
        ex_zh = rf"$\text{{Na}}_2\text{{O}}_2$ 中氧为 $-1$ 价，发生自身歧化：一半升至 $0$ 价生成 $\text{{O}}_2$，一半降至 $-2$ 价进入 $\text{{Na}}_2\text{{CO}}_3$，故 $1\text{{ mol Na}}_2\text{{O}}_2$ 转移 $1\text{{ mol}}$ 电子，${n_na2o2}\text{{ mol}}$ 转移 ${e_ans}N_A$。"
        ex_en = r"Peroxide oxygens (-1) disproportionate to 0 and -2; each mol of $\text{Na}_2\text{O}_2$ transfers 1 mol $e^-$."
    else:
        n_na2o2 = rng.choice([1, 2, 4])
        n_o2 = 0.5 * n_na2o2
        s_zh = rf"设过氧化钠与足量水反应，消耗 ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ ，关于其自身歧化方程式与电子转移计量的说法正确的是："
        s_en = rf"When ${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ reacts completely with excess water, which statement on disproportionation and electron transfer is true?"
        c_zh, c_en = (
            rf"生成 ${n_o2:g}\text{{ mol O}}_2$，转移电子数为 ${n_na2o2}N_A$",
            rf"Produces ${n_o2:g}\text{{ mol O}}_2$ and transfers ${n_na2o2}N_A$ electrons",
        )
        d_zh = [
            rf"生成 ${n_o2:g}\text{{ mol O}}_2$，转移电子数为 ${2 * n_na2o2}N_A$",
            rf"生成 ${n_na2o2}\text{{ mol O}}_2$，转移电子数为 ${2 * n_na2o2}N_A$",
            rf"生成 ${n_o2:g}\text{{ mol O}}_2$，其中水作还原剂",
        ]
        d_en = [
            rf"Produces ${n_o2:g}\text{{ mol O}}_2$ and transfers ${2 * n_na2o2}N_A$ electrons",
            rf"Produces ${n_na2o2}\text{{ mol O}}_2$ and transfers ${2 * n_na2o2}N_A$ electrons",
            rf"Produces ${n_o2:g}\text{{ mol O}}_2$ with water acting as the reductant",
        ]
        ex_zh = rf"$\ce{{ 2Na2O2 + 2H2O -> 4NaOH + O2 }}\uparrow$ 中，$\text{{Na}}_2\text{{O}}_2$ 既是氧化剂又是还原剂，每生成 $1\text{{ mol O}}_2$ 转移 $2\text{{ mol}}$ 电子，${n_na2o2}\text{{ mol Na}}_2\text{{O}}_2$ 生成 ${n_o2:g}\text{{ mol O}}_2$ 并转移 ${n_na2o2}N_A$。"
        ex_en = rf"Both $\text{{O}}$ atoms in $\text{{O}}_2$ come from $\text{{Na}}_2\text{{O}}_2$ (-1 to 0), transferring ${n_na2o2}N_A$ electrons."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_na2o2_fe_al_stoich", "hc_disprop_e_count_err", "hc_redox_e_not_balanced"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（判氧价态）：确定 $\text{Na}_2\text{O}_2$ 中过氧根 $\text{O}_2^{2-}$ 的氧元素平均为 $-1$ 价。",
            r"第2步（写歧化关系）：$\text{H}_2\text{O}$ 与 $\text{CO}_2$ 中的氧价态不变，$\text{Na}_2\text{O}_2$ 自身发生 $-1 \to 0$ 与 $-1 \to -2$ 歧化。",
            r"第3步（计电子转移）：按单向转移电子总数计算：$2\text{ mol Na}_2\text{O}_2 \sim 1\text{ mol O}_2 \sim 2\text{ mol }e^-$。",
        ),
    )


def _hc_u02_t06_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 物质的量 n、摩尔质量 M（g/mol）与 N=nN_A 基本换算
    if not unseen:
        mass, m_val, name, form = rng.choice(
            [
                (8.8, 44, "二氧化碳", r"\text{CO}_2"),
                (3.4, 17, "氨气", r"\text{NH}_3"),
                (9.0, 18, "水", r"\text{H}_2\text{O}"),
            ]
        )
        n_val = round(mass / m_val, 2)
        s_zh = rf"已知 ${mass}\text{{ g}}$ {name}（${form}$，摩尔质量 $M={m_val}\text{{ g/mol}}$），其物质的量 $n$ 与分子数 $N$ 分别为："
        s_en = rf"For ${mass}\text{{ g}}$ of ${form}$ ($M={m_val}\text{{ g/mol}}$), calculate amount $n$ and molecule count $N$:"
        c_zh, c_en = (
            rf"$n = {n_val}\text{{ mol}}$，$N = {n_val}N_A$",
            rf"$n = {n_val}\text{{ mol}}$, $N = {n_val}N_A$",
        )
        d_zh = [
            rf"$n = {n_val * 10:g}\text{{ mol}}$，$N = {n_val * 10:g}N_A$",
            rf"$n = {mass}\text{{ mol}}$，$N = {mass}N_A$",
            rf"$n = {n_val}\text{{ mol}}$，$N = {n_val * 2:g}N_A$",
        ]
        d_en = [
            rf"$n = {n_val * 10:g}\text{{ mol}}$, $N = {n_val * 10:g}N_A$",
            rf"$n = {mass}\text{{ mol}}$, $N = {mass}N_A$",
            rf"$n = {n_val}\text{{ mol}}$, $N = {n_val * 2:g}N_A$",
        ]
        ex_zh = rf"由 $n = \frac{{m}}{{M}} = \frac{{{mass}}}{{{m_val}}} = {n_val}\text{{ mol}}$，再由 $N = nN_A$ 得分子数为 ${n_val}N_A$。"
        ex_en = rf"$n = m/M = {mass}/{m_val} = {n_val}\text{{ mol}}$ and $N = nN_A = {n_val}N_A$."
    else:
        m_o = rng.choice([16, 32, 48])
        n_o = m_o // 16
        s_zh = rf"关于 ${m_o}\text{{ g}}$ 氧元素组成的物质、摩尔质量 $M$（单位 $\text{{g/mol}}$）与微观粒子数 $N=nN_A$ 的判断，正确的是："
        s_en = rf"Which statement on ${m_o}\text{{ g}}$ oxygen species, molar mass $M$ ($\text{{g/mol}}$), and $N=nN_A$ is correct?"
        c_zh, c_en = (
            rf"${m_o}\text{{ g O}}_2$ 与 ${m_o}\text{{ g O}}_3$ 所含氧原子总数均为 ${n_o}N_A$",
            rf"Both ${m_o}\text{{ g O}}_2$ and ${m_o}\text{{ g O}}_3$ contain ${n_o}N_A$ oxygen atoms",
        )
        d_zh = [
            r"$\text{H}_2\text{SO}_4$ 的摩尔质量等于 $98\text{ g}$",
            r"$1\text{ mol CH}_4$ 分子所含质子数为 $6N_A$",
            r"$0.5\text{ mol Na}_2\text{SO}_4$ 中含有的 $\text{Na}^+$ 数目为 $0.5N_A$",
        ]
        d_en = [
            r"The molar mass of $\text{H}_2\text{SO}_4$ is $98\text{ g}$",
            r"$1\text{ mol CH}_4$ contains $6N_A$ protons",
            r"$0.5\text{ mol Na}_2\text{SO}_4$ contains $0.5N_A$ $\text{Na}^+$",
        ]
        ex_zh = rf"${m_o}\text{{ g}}$ 无论组成 $\text{{O}}_2$ 还是 $\text{{O}}_3$，氧原子物质的量均为 $\frac{{{m_o}\text{{ g}}}}{{16\text{{ g/mol}}}}={n_o}\text{{ mol}}$，故均含 ${n_o}N_A$ 个氧原子；摩尔质量单位应为 $\text{{g/mol}}$。"
        ex_en = rf"${m_o}\text{{ g}}$ of pure O atoms equals ${n_o}\text{{ mol}}$ (${n_o}N_A$ O atoms) regardless of allotrope."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_molar_mass_na_unit", "hc_mole_micro_scope_err", "hc_stp_224_non_gas"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定摩尔质量）：摩尔质量在数值上等于相对分子（或原子）质量，单位为 $\text{g/mol}$。",
            r"第2步（求物质的量）：利用公式 $n = m/M$ 计算物质（或指定原子）的物质的量。",
            r"第3步（换算微观数）：结合粒子组成与 $N = nN_A$ 计算微粒数或原子/电子总数。",
        ),
    )


def _hc_u02_t09_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Use integer mmol throughout so an exact ratio cannot produce a spurious negative remainder.
    if unseen:
        metal, gas, product = "Al", r"$\ce{ O2 }$", r"$\ce{ Al2O3 }$"
        a, b, c = 4, 3, 2
        left, right = rng.choice([120, 160, 200]), 60
    else:
        metal, gas, product = "Fe", r"$\ce{ Cl2 }$", r"$\ce{ FeCl3 }$"
        a, b, c = 2, 3, 2
        left, right = rng.choice([20, 40, 60]), 120
    extent = min(left / a, right / b)
    remaining = left - a * extent if unseen else right - b * extent
    formed = c * extent
    other = max(left / a, right / b) * c
    surplus = metal if unseen else gas
    reactant = gas if unseen else metal
    return _question(
        (
            f"点燃条件下，设 {left} mmol {metal} 和 {right} mmol {gas} 充分反应且只生成 {product}。产物与过量反应物的剩余量依次为多少？",
            f"On ignition, {left} mmol of {metal} and {right} mmol of {gas} react fully to produce only {product}. Give the amount formed and the amount of excess reagent left.",
        ),
        [
            f"$({p:g}, {r:g})$ mmol"
            for p, r in [(formed, remaining), (other, 0), (formed, 0), (formed * 2, remaining)]
        ],
        (
            rf"系数比为 ${a}:{b}:{c}$。比较 $n/\nu$，{reactant} 为限量反应物。生成 {formed:g} mmol {product}，剩余 {remaining:g} mmol {surplus}。",
            f"The ratio is {a}:{b}:{c}. The limiting reagent is {reactant}. There are {formed:g} mmol of product and {remaining:g} mmol of {surplus} left.",
        ),
        ("hc_limiting_reagent_miss", "hc_mole_micro_scope_err", "hc_atom_not_balanced"),
        (
            "先按原子守恒配平。",
            "把两种反应物的量分别除以相应的化学计量数，比较两个商。",
            "以较小的商求生成量，再从过量反应物的初始量扣去消耗量。",
        ),
    )


def _hc_u03_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "找出铁元素的初态和末态。",
        "检验原有价态须先取样，避免用氧化剂改变原液。",
        "若发生氧化还原反应，复核得失电子数与离子方程式净电荷。",
    )
    if unseen:
        obs, en, i = rng.choice(
            [
                (
                    "加硫氰化钾溶液立即显红色",
                    "Potassium thiocyanate immediately gives a red solution",
                    0,
                ),
                (
                    "分别取样，加硫氰化钾不变红，加铁氰化钾有蓝色沉淀",
                    "Separate portions give no red with thiocyanate but a blue precipitate with ferricyanide",
                    1,
                ),
                (
                    "分别取样，加硫氰化钾变红，加铁氰化钾有蓝色沉淀",
                    "Separate portions give red with thiocyanate and a blue precipitate with ferricyanide",
                    2,
                ),
            ]
        )
        return _question(
            (
                f"铁三角转化实验中，溶液可能含亚铁离子和铁离子，无其他干扰。{obs}。下列结论哪项最准确？",
                f"A sample may contain iron(II) and iron(III) without interference. {en}. What can be concluded?",
            ),
            [
                ("检出铁离子，亚铁离子尚未判断", "Iron(III) detected, iron(II) undecided"),
                ("检出亚铁离子，未检出铁离子", "Iron(II) detected, iron(III) not detected"),
                ("两种离子都检出", "Both ions detected"),
                ("两种离子均未检出", "Neither ion detected"),
            ],
            (
                "铁离子与硫氰酸根形成红色配合物，亚铁离子遇铁氰化钾生成蓝色沉淀。单项检验不能排除另一种离子。",
                "Iron(III) forms a red thiocyanate complex. Iron(II) gives a blue precipitate with ferricyanide. A single test cannot exclude the other ion.",
            ),
            ("hc_fe2_fe3_test_mix", "hc_ion_test_order_interfere", "hc_ion_coexist_hidden_err"),
            steps,
            answer=i,
        )
    desc, en, i, why, reason = rng.choice(
        [
            (
                "用氯化铁溶液刻蚀覆铜板",
                "etching copper with iron(III) chloride",
                0,
                "铜失两个电子，两个铁离子各得一个电子。",
                "Copper loses two electrons. Two iron(III) ions each accept one.",
            ),
            (
                "用铁粉除去氯化亚铁溶液中的氯化铁杂质，随后过滤",
                "removing iron(III) from iron(II) chloride with iron powder, then filtering",
                1,
                "铁粉将铁离子还原成亚铁离子，不引入新的金属离子。",
                "Iron powder reduces iron(III) without adding a different metal ion.",
            ),
            (
                "用氯气将亚铁离子氧化为铁离子",
                "oxidizing iron(II) to iron(III) with chlorine",
                2,
                "一个氯气分子得到两个电子，两个亚铁离子各失一个电子。",
                "One chlorine molecule accepts two electrons from two iron(II) ions.",
            ),
        ]
    )
    return _question(
        (f"在铁三角转化中，{desc}，对应哪条离子方程式？", f"Which ionic equation describes {en}?"),
        [
            r"$\ce{ 2Fe^3+ + Cu -> 2Fe^2+ + Cu^2+ }$",
            r"$\ce{ Fe + 2Fe^3+ -> 3Fe^2+ }$",
            r"$\ce{ 2Fe^2+ + Cl2 -> 2Fe^3+ + 2Cl- }$",
            r"$\ce{ Fe + Cu^2+ -> Fe^2+ + Cu }$",
        ],
        (why, reason),
        ("hc_fe2_fe3_test_mix", "hc_oxidant_reductant_swap", "hc_redox_e_not_balanced"),
        steps,
        answer=i,
    )


def _hc_u03_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 原子半径与等电子离子半径“三看”规则（序大径小）
    pool = (
        [
            (
                r"依据原子半径与等电子离子半径“三看”规则（序大径小），下列粒子半径大小顺序正确的是：",
                r"Applying the radius rules for isoelectronic ions, which order of ionic radii is correct?",
                r"$r(\text{O}^{2-}) > r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
                r"$r(\text{O}^{2-}) > r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
                [
                    r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-) > r(\text{O}^{2-})$",
                    r"$r(\text{Na}^+) > r(\text{Mg}^{2+}) > r(\text{O}^{2-}) > r(\text{F}^-)$",
                    r"$r(\text{F}^-) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
                ],
                [
                    r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-) > r(\text{O}^{2-})$",
                    r"$r(\text{Na}^+) > r(\text{Mg}^{2+}) > r(\text{O}^{2-}) > r(\text{F}^-)$",
                    r"$r(\text{F}^-) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
                ],
                r"$\text{O}^{2-}$、$\text{F}^-$、$\text{Na}^+$、$\text{Mg}^{2+}$ 核外均为 10 电子（2 个电子层），对电子排布相同的离子核电荷数越多对核外电子吸引越强，即“序大径小”。",
                r"All four ions have 10 electrons (2 shells); larger nuclear charge Z pulls electrons closer, decreasing radius.",
            ),
            (
                r"下列具有 10 电子或 18 电子结构的微粒中，按等电子离子序大径小规则排序正确的是：",
                r"Using the isoelectronic 'larger Z, smaller radius' rule, which radius ranking is correct?",
                r"$r(\text{N}^{3-}) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$",
                r"$r(\text{N}^{3-}) > r(\text{O}^{2-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$",
                [
                    r"$r(\text{Al}^{3+}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{N}^{3-})$",
                    r"$r(\text{O}^{2-}) > r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$",
                    r"$r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{Al}^{3+})$",
                ],
                [
                    r"$r(\text{Al}^{3+}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{N}^{3-})$",
                    r"$r(\text{O}^{2-}) > r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{Al}^{3+})$",
                    r"$r(\text{N}^{3-}) > r(\text{Na}^+) > r(\text{O}^{2-}) > r(\text{Al}^{3+})$",
                ],
                r"四者均为 10 电子微粒（2 个电子层），质子数 $\text{N}(7)<\text{O}(8)<\text{Na}(11)<\text{Al}(13)$，故半径依次减小。",
                r"All four have 10 electrons; nuclear charge increases from N(7) to Al(13), shrinking the ionic radius.",
            ),
            (
                r"针对同周期金属与非金属原子及 18 电子离子半径比较，符合三看规则的是：",
                r"Which ranking obeys the three-step atomic and ionic radius rules?",
                r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Ca}^{2+})$",
                r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Ca}^{2+})$",
                [
                    r"$r(\text{Ca}^{2+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$",
                    r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{Ca}^{2+}) > r(\text{K}^+)$",
                    r"$r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{Ca}^{2+})$",
                ],
                [
                    r"$r(\text{Ca}^{2+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$",
                    r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{Ca}^{2+}) > r(\text{K}^+)$",
                    r"$r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{Ca}^{2+})$",
                ],
                r"四者核外均为 18 电子（3 个电子层），按原子序数增大（$16 < 17 < 19 < 20$）半径依次减小。",
                r"All four are 18-electron (3-shell) ions; radius decreases as atomic number increases from 16 to 20.",
            ),
        ]
        if not unseen
        else [
            (
                r"比较 $\text{S}^{2-}$、$\text{Cl}^-$、$\text{K}^+$、$\text{Al}^{3+}$ 微粒半径，依据一看层数、二看核电荷（序大径小）、三看电子数规则，下列排序正确的是：",
                r"Using the three-step atomic/ionic radius rules for $\text{S}^{2-}, \text{Cl}^-, \text{K}^+, \text{Al}^{3+}$, which ranking is correct?",
                r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Al}^{3+})$",
                r"$r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{K}^+) > r(\text{Al}^{3+})$",
                [
                    r"$r(\text{Al}^{3+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$",
                    r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Al}^{3+})$",
                    r"$r(\text{K}^+) > r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{Al}^{3+})$",
                ],
                [
                    r"$r(\text{Al}^{3+}) > r(\text{K}^+) > r(\text{Cl}^-) > r(\text{S}^{2-})$",
                    r"$r(\text{Cl}^-) > r(\text{S}^{2-}) > r(\text{K}^+) > r(\text{Al}^{3+})$",
                    r"$r(\text{K}^+) > r(\text{S}^{2-}) > r(\text{Cl}^-) > r(\text{Al}^{3+})$",
                ],
                r"$\text{S}^{2-}$、$\text{Cl}^-$、$\text{K}^+$ 均为 3 个电子层（18 电子），序大径小故 $\text{S}^{2-}>\text{Cl}^->\text{K}^+$；$\text{Al}^{3+}$ 仅有 2 个电子层（10 电子），半径最小。",
                r"$\text{S}^{2-}, \text{Cl}^-, \text{K}^+$ have 3 shells (ordered by Z), while 2-shell $\text{Al}^{3+}$ is smallest.",
            ),
            (
                r"比较不同电子层及同元素微粒（$\text{Cl}^-$、$\text{O}^{2-}$、$\text{Na}^+$、$\text{Fe}^{2+}$、$\text{Fe}^{3+}$）半径时，依三看规则判断正确的是：",
                r"Comparing shells and charge in $\text{Cl}^-, \text{O}^{2-}, \text{Na}^+, \text{Fe}^{2+}, \text{Fe}^{3+}$, which radius relation is true?",
                r"$r(\text{Cl}^-) > r(\text{O}^{2-}) > r(\text{Na}^+)$ 且 $r(\text{Fe}^{2+}) > r(\text{Fe}^{3+})$",
                r"$r(\text{Cl}^-) > r(\text{O}^{2-}) > r(\text{Na}^+)$ and $r(\text{Fe}^{2+}) > r(\text{Fe}^{3+})$",
                [
                    r"$r(\text{O}^{2-}) > r(\text{Cl}^-) > r(\text{Na}^+)$",
                    r"$r(\text{Fe}^{3+}) > r(\text{Fe}^{2+}) > r(\text{Fe})$",
                    r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{Cl}^-)$",
                ],
                [
                    r"$r(\text{O}^{2-}) > r(\text{Cl}^-) > r(\text{Na}^+)$",
                    r"$r(\text{Fe}^{3+}) > r(\text{Fe}^{2+}) > r(\text{Fe})$",
                    r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{Cl}^-)$",
                ],
                r"$\text{Cl}^-$ 有 3 个电子层故大于 2 个电子层的 $\text{O}^{2-}$ 与 $\text{Na}^+$；同元素粒子电子数越多半径越大，故 $r(\text{Fe}^{2+}) > r(\text{Fe}^{3+})$。",
                r"3-shell $\text{Cl}^-$ exceeds 2-shell $\text{O}^{2-}$ and $\text{Na}^+$; for the same element, more electrons give larger radius.",
            ),
            (
                r"结合短周期主族元素原子半径与离子半径变化规律，下列微粒半径大小比较正确的是：",
                r"Combining atomic and ionic radius trends of main-group elements, which comparison is correct?",
                r"$r(\text{Na}) > r(\text{Mg}) > r(\text{Al})$ 且 $r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
                r"$r(\text{Na}) > r(\text{Mg}) > r(\text{Al})$ and $r(\text{F}^-) > r(\text{Na}^+) > r(\text{Mg}^{2+})$",
                [
                    r"$r(\text{Al}) > r(\text{Mg}) > r(\text{Na})$",
                    r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-)$",
                    r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{F}^-)$",
                ],
                [
                    r"$r(\text{Al}) > r(\text{Mg}) > r(\text{Na})$",
                    r"$r(\text{Mg}^{2+}) > r(\text{Na}^+) > r(\text{F}^-)$",
                    r"$r(\text{Na}^+) > r(\text{Na}) > r(\text{F}^-)$",
                ],
                r"同周期主族元素从左到右核电荷数增大，原子半径逐渐减小（$\text{Na}>\text{Mg}>\text{Al}$）；10 电子离子同样满足序大径小。",
                r"Across a period, atomic radius decreases from Na to Al; 10-electron ions also shrink as Z increases.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_periodic_radius_trend", "hc_nuclide_mass_num_err", "hc_ie1_anomaly_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先看电子层数）：电子层数越多，微粒半径一般越大（如 18 电子离子大于 10 电子离子）。",
            r"第2步（等电子看核电荷）：对电子排布相同的离子，核电荷数（原子序数）越大，原子核引力越强，半径越小（序大径小）。",
            r"第3步（同核看电子数）：同一元素不同微粒，阴离子 $>$ 原子 $>$ 阳离子（如 $r(\text{Cl}^-) > r(\text{Cl})$）。",
        ),
    )


def _hc_u03_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Count lone pairs around one specified atom, including those in a polyatomic ion.
    examples = [
        ("HClO", "O", "H—O—Cl", 2, 2),
        ("CO2", "C", "O=C=O", 4, 0),
        ("N2", "N", "N≡N", 3, 1),
        ("Na2O2", "O", r"$\ce{O2^2-}$", 1, 3),
        ("NaOH", "O", r"$\ce{OH-}$", 1, 3),
        ("NH4Cl", "N", r"$\ce{NH4+}$", 4, 0),
    ]
    sub, atom, group, shared, lone = rng.choice(examples[3:] if unseen else examples[:3])
    substance = rf"$\ce{{ {sub} }}$"
    location, location_en = (
        ("离子内部", "in the polyatomic ion") if unseen else ("分子内部", "in the molecule")
    )
    return _question(
        (
            f"书写 {substance} 的电子式。{location}一个 {atom} 原子周围的共用电子对、孤电子对各有几对？",
            f"In the Lewis structure of {substance}, how many shared pairs and lone pairs surround one {atom} atom {location_en}, respectively?",
        ),
        [f"$({v}, {4 - v})$" for v in range(1, 5)],
        (
            f"看 {group} 的连接方式。每个 {atom} 原子由 {shared} 对共用电子和 {lone} 对孤电子满足八电子结构。",
            f"Consider {group}. Each {atom} has {shared} shared pair(s) and {lone} lone pair(s), completing an octet.",
        ),
        ("hc_lewis_bond_type_err", "hc_vsepr_lp_omit_err", "hc_sigma_pi_count_err"),
        (
            "先区分分子和离子。书写离子化合物的电子式时，原子团离子要加方括号并标出电荷。",
            "单键、双键和三键分别对应一对、两对和三对共用电子。",
            "围绕指定原子数电子，还要加上未参与成键的孤电子对。",
        ),
        answer=shared - 1,
    )


def _hc_u04_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "确定反应物和生成物中硫元素的化合价。",
        "按化合价升降判断含硫物质的作用。",
        "回到具体条件，区分气体的还原性与漂白性。",
    )
    if unseen:
        eq = r"$\ce{ C + 2H2SO4 } \xrightarrow{\text{加热}} \ce{ 2H2O + CO2↑ + 2SO2↑ }$"
        n = rng.choice([0.1, 0.2, 0.3, 0.5])
        return _question(
            (
                f"含硫物质转化中，{n:g} mol 碳被足量热浓硫酸完全氧化为二氧化碳，硫酸只还原为二氧化硫。生成二氧化硫和转移电子的物质的量依次是多少？",
                f"Hot concentrated sulfuric acid oxidizes {n:g} mol of carbon fully to carbon dioxide. The only reduction product is sulfur dioxide. Find the amounts of sulfur dioxide and electrons transferred.",
            ),
            [f"$({a * n:g}, {b * n:g})$ mol" for a, b in [(2, 4), (1, 4), (2, 8), (4, 2)]],
            (
                f"反应为 {eq}。碳从 0 价升至 +4 价，硫从 +6 价降至 +4 价。故生成 {2 * n:g} mol 二氧化硫，转移 {4 * n:g} mol 电子。",
                "Carbon goes from 0 to +4 and sulfur from +6 to +4. Each mole of carbon therefore gives two moles of sulfur dioxide and transfers four moles of electrons.",
            ),
            ("hc_n_s_cl_redox_prod", "hc_redox_e_not_balanced", "hc_ox_state_assign_err"),
            steps,
        )
    zh, en, answer, proof, reason = rng.choice(
        [
            (
                "二氧化硫使酸性高锰酸钾溶液褪色",
                "Sulfur dioxide decolorizes acidified permanganate",
                0,
                "二氧化硫中的硫从 +4 价升到 +6 价，还原高锰酸根。",
                "Sulfur rises from +4 to +6 and permanganate is reduced.",
            ),
            (
                "二氧化硫与硫化氢在溶液中反应生成硫",
                "Sulfur dioxide reacts with hydrogen sulfide in water to form sulfur",
                1,
                r"反应为 $\ce{ SO2 + 2H2S -> 2H2O + 3S }\downarrow$。二氧化硫中硫的化合价由 +4 降到 0。",
                "Sulfur from sulfur dioxide is reduced from +4 to 0.",
            ),
            (
                "二氧化硫使品红溶液褪色，加热后又恢复红色",
                "Sulfur dioxide decolorizes fuchsin and the colour returns on heating",
                2,
                "品红与二氧化硫结合形成不稳定的无色物质，受热又分解。",
                "Fuchsin gives an unstable colourless addition product that decomposes on heating.",
            ),
            (
                "二氧化硫与足量氢氧化钠反应生成亚硫酸钠",
                "Sulfur dioxide reacts with excess sodium hydroxide to form sodium sulfite",
                3,
                "酸性氧化物与碱反应，硫的化合价保持 +4。",
                "The acidic oxide reacts with a base. Sulfur stays at +4.",
            ),
        ]
    )
    return _question(
        (
            f"分析含硫物质的转化。{zh}，主要体现二氧化硫的哪种性质？",
            f"{en}. Which property of sulfur dioxide does this illustrate?",
        ),
        [
            ("还原性", "Reducing power"),
            ("氧化性", "Oxidizing power"),
            ("可逆漂白性", "Reversible bleaching"),
            ("酸性氧化物的通性", "Acidic oxide behaviour"),
        ],
        (proof, reason),
        ("hc_oxidant_reductant_swap", "hc_so2_bleach_vs_redox", "hc_oxide_class_cross_err"),
        steps,
        answer=answer,
    )


def _hc_u04_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Cu/Fe 与浓稀硝酸反应方程式及原子守恒/电子守恒求耗酸量与产气量
    if not unseen:
        n_cu = rng.choice([0.3, 0.6, 0.9])
        n_no = round(n_cu * 2 / 3, 2)
        n_hno3 = round(n_cu * 8 / 3, 2)
        s_zh = rf"将 ${n_cu}\text{{ mol Cu}}$ 完全溶于足量稀硝酸中（$\ce{{ 3Cu + 8HNO3 -> 3Cu(NO3)2 + 4H2O + 2NO }}\uparrow$），依据电子守恒与氮原子守恒，消耗 $\text{{HNO}}_3$ 的总物质的量与产生 $\text{{NO}}$ 的物质的量分别为："
        s_en = rf"Dissolve ${n_cu}\text{{ mol Cu}}$ in excess dilute $\text{{HNO}}_3$. Using electron and N atom conservation, find $\text{{HNO}}_3$ consumed and $\text{{NO}}$ formed:"
        c_zh, c_en = (
            rf"${n_hno3}\text{{ mol HNO}}_3$，${n_no}\text{{ mol NO}}$",
            rf"${n_hno3}\text{{ mol HNO}}_3$, ${n_no}\text{{ mol NO}}$",
        )
        d_zh = [
            rf"${round(n_cu * 2, 2)}\text{{ mol HNO}}_3$，${round(n_cu * 2, 2)}\text{{ mol NO}}$",
            rf"${n_no}\text{{ mol HNO}}_3$，${n_no}\text{{ mol NO}}$",
            rf"${round(n_cu * 4, 2)}\text{{ mol HNO}}_3$，${round(n_cu * 2, 2)}\text{{ mol NO}}$",
        ]
        d_en = [
            rf"${round(n_cu * 2, 2)}\text{{ mol HNO}}_3$, ${round(n_cu * 2, 2)}\text{{ mol NO}}$",
            rf"${n_no}\text{{ mol HNO}}_3$, ${n_no}\text{{ mol NO}}$",
            rf"${round(n_cu * 4, 2)}\text{{ mol HNO}}_3$, ${round(n_cu * 2, 2)}\text{{ mol NO}}$",
        ]
        ex_zh = rf"电子守恒：$2n(\text{{Cu}}) = 3n(\text{{NO}}) \Rightarrow n(\text{{NO}})={n_no}\text{{ mol}}$；氮原子守恒：$n(\text{{HNO}}_3)=2n(\text{{Cu(NO}}_3)_2)+n(\text{{NO}})=2\times{n_cu}+{n_no}={n_hno3}\text{{ mol}}$。"
        ex_en = rf"$2n(\text{{Cu}})=3n(\text{{NO}})$ gives ${n_no}\text{{ mol NO}}$; N conservation gives ${n_hno3}\text{{ mol HNO}}_3$."
    else:
        n_fe_init, n_hno3, n_no = rng.choice([(4, 8, 2), (7, 16, 4), (10, 24, 6)])
        wrong_no = round(n_hno3 / 3, 2)
        s_zh = rf"将 ${n_fe_init}\text{{ mol Fe}}$ 粉加入含 ${n_hno3}\text{{ mol HNO}}_3$ 的稀硝酸中充分反应（设还原产物只有 $\ce{{ NO }}$），当 $\text{{Fe}}$ 粉有剩余时，溶液中主要含铁阳离子与生成 $\text{{NO}}$ 的物质的量为："
        s_en = rf"React ${n_fe_init}\text{{ mol Fe}}$ with ${n_hno3}\text{{ mol}}$ dilute $\text{{HNO}}_3$. Assuming NO is the only reduction product of the acid and Fe remains in excess, identify the main iron cation and moles of NO:"
        c_zh, c_en = (
            rf"$\text{{Fe}}^{{2+}}$，生成 ${n_no}\text{{ mol NO}}$",
            rf"$\text{{Fe}}^{{2+}}$, producing ${n_no}\text{{ mol NO}}$",
        )
        d_zh = [
            rf"$\text{{Fe}}^{{3+}}$，生成 ${n_no}\text{{ mol NO}}$",
            rf"$\text{{Fe}}^{{2+}}$，生成 ${wrong_no:g}\text{{ mol NO}}$",
            rf"$\text{{Fe}}^{{3+}}$，生成 ${n_no}\text{{ mol NO}}_2$",
        ]
        d_en = [
            rf"$\text{{Fe}}^{{3+}}$, ${n_no}\text{{ mol NO}}$",
            rf"$\text{{Fe}}^{{2+}}$, ${wrong_no:g}\text{{ mol NO}}$",
            rf"$\text{{Fe}}^{{3+}}$, ${n_no}\text{{ mol NO}}_2$",
        ]
        ex_zh = rf"稀硝酸还原产物为 $\text{{NO}}$；因 $\text{{Fe}}$ 粉过量，$\ce{{ Fe + 2Fe^3+ -> 3Fe^2+ }}$ 将 $\text{{Fe}}^{{3+}}$ 全部还原为 $\text{{Fe}}^{{2+}}$，总反应为 $\ce{{ 3Fe + 8HNO3 -> 3Fe(NO3)2 + 4H2O + 2NO }}\uparrow$。消耗 ${n_hno3}\text{{ mol HNO}}_3$ 恰好生成 ${n_no}\text{{ mol NO}}$。"
        ex_en = rf"Excess Fe reduces $\text{{Fe}}^{{3+}}$ to $\text{{Fe}}^{{2+}}$; ${n_hno3}\text{{ mol}}$ dilute $\text{{HNO}}_3$ produces ${n_no}\text{{ mol NO}}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_n_s_cl_redox_prod", "hc_redox_e_not_balanced", "hc_limiting_reagent_miss"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（辨浓稀产物）：本题按稀硝酸只还原为 $\ce{ NO }$ 处理，铁过量时含铁产物主要为 $\ce{Fe^2+}$。",
            r"第2步（用电子守恒）：由金属失电子总数 $=$ 硝酸得电子总数直接求出氮氧化物产气量。",
            r"第3步（用氮守恒算酸）：消耗总 $\text{HNO}_3$ 等于显酸性的盐中 $\text{NO}_3^-$ 与作氧化剂的气体中 N 之和。",
        ),
    )


def _hc_u05_t03_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 必修必做实验 #6：控制单一变量探究温度、浓度、催化剂对速率影响
    pool = (
        [
            (
                r"某同学欲采用控制单一变量法探究温度和浓度对 $\text{Na}_2\text{S}_2\text{O}_3$ 与 $\text{H}_2\text{SO}_4$ 反应速率的影响（生成 S 浑浊），下列实验设计合理的是：",
                r"To apply single-variable control in studying temperature and concentration effects on reaction rate, which design is valid?",
                r"探究浓度影响时保持反应温度与溶液总体积相同，通过改变 $\text{Na}_2\text{S}_2\text{O}_3$ 体积并加水补齐总体积",
                r"Fix temperature and total volume while varying $\text{Na}_2\text{S}_2\text{O}_3$ volume topped up with water",
                [
                    r"同时升高温度并增大 $\text{H}_2\text{SO}_4$ 浓度，对比浑浊出现时间",
                    r"改变 $\text{Na}_2\text{S}_2\text{O}_3$ 溶液用量时不加水补齐总体积",
                    r"对比 $\text{H}_2\text{O}_2$ 分解速率时，一组用 $\text{MnO}_2$ 催化、另一组加热并加 $\text{FeCl}_3$",
                ],
                [
                    r"Change both temperature and acid concentration simultaneously",
                    r"Do not top up total volume with water when changing concentration",
                    r"Change both catalyst and heating temperature together",
                ],
                r"控制单一变量要求除待研究因素（温度、浓度或催化剂）外，其余条件（溶液总体积、温度等）必须完全一致，因此改变某一溶液体积时需用蒸馏水补齐总体积。",
                r"Only one variable may change; topping up total volume keeps other concentrations strictly constant.",
            ),
            (
                r"采用控制单一变量法探究盐酸浓度或固体接触面积对 $\text{CaCO}_3$ 与稀盐酸反应速率的影响时，做法正确的是：",
                r"Using single-variable control to study HCl concentration or $\text{CaCO}_3$ surface area on reaction rate, which design is valid?",
                r"探究接触面积影响时，取等质量块状与粉末状 $\text{CaCO}_3$，在同温下分别与等体积、同浓度稀盐酸反应",
                r"Keep temperature and acid volume/concentration identical while comparing equal masses of marble lumps vs powder",
                [
                    r"一组用块状大理石加 $1\text{ mol/L}$ 盐酸，另一组用粉末状加 $2\text{ mol/L}$ 盐酸",
                    r"探究温度影响时，一组冷水浴配稀盐酸，另一组热水浴并改用浓盐酸",
                    r"用稀硫酸替代稀盐酸与块状石灰石对比浓度影响",
                ],
                [
                    r"Vary both marble particle size and HCl concentration",
                    r"Vary both temperature and acid concentration",
                    r"Replace HCl with $\text{H}_2\text{SO}_4$ when comparing concentration",
                ],
                r"探究接触面积时必须保证温度及盐酸浓度、体积完全相同；用稀硫酸会生成微溶 $\text{CaSO}_4$ 覆盖表面引入额外干扰。",
                r"Only solid surface area should vary while temperature and acid concentration remain identical.",
            ),
            (
                r"用锌粒与稀硫酸反应探究加入硫酸铜溶液对反应速率的影响时，符合单一变量原则的是：",
                r"In studying rate factors for Zn + dilute $\text{H}_2\text{SO}_4$, which comparison obeys single-variable control?",
                r"同温、同规格锌粒、等体积同浓度稀硫酸中，一组滴加几滴 $\text{CuSO}_4$ 溶液构成原电池，另一组滴加等体积蒸馏水",
                r"Keep T, Zn size, and $\text{H}_2\text{SO}_4$ identical; add drops of $\text{CuSO}_4$ to one and equal water to the control",
                [
                    r"将等质量锌片与锌粉分别投入不同温度、不同浓度的硫酸中",
                    r"滴加 $\text{CuSO}_4$ 一组用 $1\text{ mol/L}$ 硫酸，对照组用 $4\text{ mol/L}$ 硫酸",
                    r"滴加 $\text{CuSO}_4$ 一组不补齐对照组液体体积且改变加热温度",
                ],
                [
                    r"Vary particle size, temperature, and concentration together",
                    r"Use different $\text{H}_2\text{SO}_4$ concentrations across groups",
                    r"Omit volume control and heat only one tube",
                ],
                r"对照组加入等体积蒸馏水确保溶液总体积与 $c(\text{H}^+)$ 不被稀释差影响，除原电池促进因素外其余变量完全一致。",
                r"Adding equal water keeps acid concentration and total volume strictly identical between test and control.",
            ),
        ]
        if not unseen
        else [
            (
                r"探究催化剂与浓度对 $\text{H}_2\text{O}_2$ 分解速率的影响，采用控制单一变量原则设计如下对比实验，能得出正确结论的是：",
                r"Which comparison uses single-variable control to isolate catalyst or concentration effect on $\text{H}_2\text{O}_2$ decomposition?",
                r"同温下，取两份等体积、同浓度的 $\text{H}_2\text{O}_2$ 溶液，仅向其中一份加入 $2\text{ mL } 0.1\text{ mol/L FeCl}_3$，另一份加 $2\text{ mL}$ 蒸馏水",
                r"At fixed T, equal $\text{H}_2\text{O}_2$ samples get either $2\text{ mL } \text{FeCl}_3$ or $2\text{ mL}$ water",
                [
                    r"同温下，将 $5\text{ mL } 5\%\text{ H}_2\text{O}_2$ 加 $\text{MnO}_2$ 与 $5\text{ mL } 10\%\text{ H}_2\text{O}_2$ 不加催化剂对比",
                    r"将 $5\text{ mL } 5\%\text{ H}_2\text{O}_2$ 在 $20^\circ\text{C}$ 与 $5\text{ mL } 10\%\text{ H}_2\text{O}_2$ 在 $40^\circ\text{C}$ 对比",
                    r"向一份加 $1\text{ mL FeCl}_3$ 另一份什么都不加，总体积不相等",
                ],
                [
                    r"Vary both concentration and catalyst",
                    r"Vary both concentration and temperature",
                    r"Different total volumes without water control",
                ],
                r"两组加入等体积试剂与蒸馏水保证了反应初始总体积与 $\text{H}_2\text{O}_2$ 浓度相同、温度相同，仅催化剂（有/无 $\text{FeCl}_3$）为唯一变量。",
                r"Adding equal water volume preserves exact initial concentration and total volume, isolating catalyst presence.",
            ),
            (
                r"利用酸性 $\text{KMnO}_4$ 与 $\text{H}_2\text{C}_2\text{O}_4$（草酸）褪色反应探究温度与浓度对速率影响，遵循单一变量控制的是：",
                r"Using decolorization of acidic $\text{KMnO}_4$ by oxalic acid, which experiment enforces single-variable control?",
                r"探究浓度影响时保持温度与 $\text{KMnO}_4$ 用量、总体积相同，改变草酸溶液体积并用蒸馏水补齐总体积",
                r"Fix temperature, $\text{KMnO}_4$, and total volume while varying oxalic acid volume topped up with water",
                [
                    r"改变 $\text{KMnO}_4$ 浓度，草酸浓度与反应温度也同时改变",
                    r"直接改变溶液体积而不加水补齐总体积",
                    r"将草酸溶液改为 $\text{KMnO}_4$ 过量使其无法完全褪色后再记录褪色时间",
                ],
                [
                    r"Change $\text{KMnO}_4$ concentration, oxalic acid, and temperature simultaneously",
                    r"Skip water dilution when changing volume",
                    r"Keep $\text{KMnO}_4$ in excess while timing complete decolorization",
                ],
                r"控制单一变量时需保持其他所有初始浓度（靠加水补齐总体积）及温度一致。记录完全褪色时间时，各组草酸都应足量。",
                r"Topping up volume with water preserves $\text{KMnO}_4$ initial concentration, isolating oxalic acid concentration.",
            ),
            (
                r"在 $20^\circ\text{C}$ 与 $40^\circ\text{C}$ 水浴中对比 $\text{Na}_2\text{S}_2\text{O}_3$ 与 $\text{H}_2\text{SO}_4$ 反应速率时，控制单一变量的关键操作是：",
                r"When comparing $\text{Na}_2\text{S}_2\text{O}_3 + \text{H}_2\text{SO}_4$ rates at $20^\circ\text{C}$ vs $40^\circ\text{C}$, what maintains single-variable control?",
                r"两支试管内两溶液体积与初始浓度均完全相同，且先分别水浴恒温后再混合计时",
                r"Use identical volumes and concentrations in both tubes, pre-equilibrate at each temperature, then mix",
                [
                    r"直接室温混合后再把其中一管放入 $40^\circ\text{C}$ 热水浴，同时减小硫酸体积",
                    r"室温混合时两管硫酸浓度不同，仅温度不同",
                    r"将其中一管多加 $2\text{ mL}$ 水而未同步调整另一管",
                ],
                [
                    r"Mix at room temperature and vary acid volume",
                    r"Use different acid concentrations at the two temperatures",
                    r"Add extra water to only one tube",
                ],
                r"先各自恒温再混合能确保反应全程在目标温度下进行，且两管各组分的体积、浓度完全一致。",
                r"Pre-equilibrating identical reagent volumes isolates temperature as the sole experimental variable.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_rate_stoich_var_err",
            "hc_endo_exo_cond_mix",
            "hc_catalyst_shift_yield_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（锁定自变量）：明确该组对照实验唯一允许改变的条件（浓度、温度或催化剂）。",
            r"第2步（保持总体积一致）：改变溶液浓度时，必须用蒸馏水补齐混合后溶液总体积，防止其他反应物浓度被动改变。",
            r"第3步（排除双变量干扰）：检查各对比组之间是否存在两个或以上条件同时变化。",
        ),
    )


def _hc_u05_t07_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "确定羟基、羧基和相邻碳原子上的氢。",
        "根据试剂与条件，判断发生氧化反应、置换反应还是酸与盐的反应。",
        "核对产物与气体的物质的量，检查每种原子是否守恒。",
    )
    if unseen:
        n = rng.choice([0.1, 0.2, 0.4])
        return _question(
            (
                f"分别取 {n:g} mol 乙酸和 {n:g} mol 乙醇与足量碳酸氢钠溶液混合。按计量关系，两份样品生成二氧化碳的物质的量依次是多少？",
                f"Mix {n:g} mol of ethanoic acid and {n:g} mol of ethanol separately with excess sodium bicarbonate solution. How much carbon dioxide forms in each case?",
            ),
            [f"$({a:g}, {b:g})$ mol" for a, b in [(n, 0), (n / 2, 0), (n, n), (0, n)]],
            (
                r"乙酸的酸性强于碳酸，发生 $\ce{ CH3COOH + HCO3- -> CH3COO- + H2O + CO2 }\uparrow$。乙醇不能使碳酸氢盐放出二氧化碳。",
                "One mole of ethanoic acid reacts with one mole of bicarbonate to release one mole of carbon dioxide. Ethanol is too weakly acidic to do so.",
            ),
            ("hc_acid_salt_ratio_err", "hc_organic_func_interfere", "hc_ethanol_ester_bond_err"),
            steps,
        )
    desc, en, eq, ans, why, reason = rng.choice(
        [
            (
                "无水乙醇与钠反应",
                "Ethanol reacting with sodium",
                r"$\ce{ 2CH3CH2OH + 2Na -> 2CH3CH2ONa + H2 }\uparrow$",
                0,
                "乙醇的羟基氢被置换放出氢气，碳骨架保持不变。",
                "Only the hydroxyl hydrogen is displaced.",
            ),
            (
                "乙醇在铜催化下被氧气氧化为乙醛",
                "Ethanol oxidized to ethanal over copper",
                r"$\ce{ 2CH3CH2OH + O2 } \xrightarrow{\text{铜、加热}} \ce{ 2CH3CHO + 2H2O }$",
                1,
                "乙醇脱去羟基氢和与羟基相连的碳上的一个氢，生成乙醛，铜在催化循环中再生。",
                "One hydrogen leaves the OH group and one leaves the adjacent carbon. Copper is regenerated.",
            ),
            (
                "乙醇与灼热的黑色氧化铜反应",
                "Ethanol reacting with hot black copper(II) oxide",
                r"$\ce{ CH3CH2OH + CuO } \xrightarrow{\text{加热}} \ce{ CH3CHO + Cu + H2O }$",
                2,
                "乙醇氧化成乙醛，黑色氧化铜还原成红色铜。",
                "Ethanol is oxidized to ethanal while black copper(II) oxide is reduced to red copper.",
            ),
        ]
    )
    return _question(
        (
            f"{desc}时，下列哪一组描述同时符合乙醇的变化和另一种物质的变化？",
            f"{en}. Which pair correctly describes the organic change and the other observation?",
        ),
        [
            ("羟基氢被置换，放出氢气", "Hydroxyl hydrogen is displaced and hydrogen gas evolves"),
            ("形成醛基，氧气被消耗", "An aldehyde group forms and oxygen gas is consumed"),
            ("形成醛基，黑色固体转为红色", "An aldehyde group forms and a black solid turns red"),
            ("生成羧酸，放出二氧化碳", "A carboxylic acid forms and carbon dioxide evolves"),
        ],
        (f"{why}对应方程式为 {eq}。", reason),
        ("hc_alcohol_ox_alpha_h_err", "hc_oxidant_reductant_swap", "hc_organic_func_interfere"),
        steps,
        answer=ans,
    )


def _hc_u05_t10_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    processes = [
        (
            "熔融氯化钠制钠",
            "sodium from molten sodium chloride",
            0,
            "水溶液电解时阴极有水参与放电，得不到金属钠。",
            "Water competes at the cathode in aqueous solution, so sodium metal is not obtained.",
        ),
        (
            "高炉中用一氧化碳还原氧化铁",
            "iron from iron(III) oxide with carbon monoxide in a blast furnace",
            1,
            r"反应为 $\ce{ Fe2O3 + 3CO } \xrightarrow{\text{高温}} \ce{ 2Fe + 3CO2 }$。",
            "Carbon monoxide is the reducing agent at high temperature.",
        ),
        (
            "加热氧化银得到银和氧气",
            "silver and oxygen from heating silver oxide",
            2,
            r"反应为 $\ce{ 2Ag2O } \xrightarrow{\text{加热}} \ce{ 4Ag + O2 }\uparrow$。",
            "Silver oxide decomposes on heating.",
        ),
        (
            "在熔融冰晶石中溶解氧化铝制铝",
            "aluminium from alumina dissolved in molten cryolite",
            0,
            "冰晶石使电解能在低于氧化铝熔点的温度下进行，铝离子在阴极得到电子。",
            "Cryolite lowers the operating temperature. Aluminium ions gain electrons at the cathode.",
        ),
        (
            "铝粉和氧化铁在高温下反应得到铁",
            "iron by reacting aluminium with iron(III) oxide at high temperature",
            1,
            "铝比铁活泼，在高温下可从氧化铁中置换出铁。",
            "Aluminium is more reactive than iron and reduces its oxide at high temperature.",
        ),
        (
            "用铁从硫酸铜水溶液中回收铜",
            "copper recovery from aqueous copper(II) sulfate with iron",
            3,
            r"铁比铜活泼，发生 $\ce{ Fe + Cu^2+ -> Fe^2+ + Cu }$。",
            "Iron displaces copper from the aqueous salt.",
        ),
    ]
    z, e, method, why, reason = rng.choice(processes[3:] if unseen else processes[:3])
    return _question(
        (
            f"结合金属活动性辨认冶炼原理。{z}，采用的是哪种方法？",
            f"Which metal extraction principle applies to {e}?",
        ),
        [
            ("熔盐电解", "Molten salt electrolysis"),
            ("热还原", "High-temperature reduction"),
            ("热分解", "Thermal decomposition"),
            ("水溶液中置换", "Displacement in aqueous solution"),
        ],
        (why, reason),
        ("hc_oxidant_reductant_swap", "hc_active_anode_discharge_err", "hc_endo_exo_cond_mix"),
        (
            "先看金属在活动性顺序中的位置。",
            "区分熔融盐和盐的水溶液，留意水是否参与反应。",
            "检查是否消耗还原剂或需要外电源，区分还原、分解与电解。",
        ),
        answer=method,
    )


def _hc_u06_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Fixed molar enthalpies, varied target stoichiometry and direction.
    n = rng.choice([1, 2, 3, 4])
    co = r"$\ce{ 2CO(g) + O2(g) -> 2CO2(g) }$"
    other = r"$\ce{ N2(g) + O2(g) -> 2NO(g) }$" if unseen else r"$\ce{ C(s) + O2(g) -> CO2(g) }$"
    h = 180.6 if unseen else -393.5
    data = rf"① {other} $\Delta H_1={h:+g}\,\mathrm{{kJ/mol}}$ ② {co} $\Delta H_2=-566.0\,\mathrm{{kJ/mol}}$"
    if unseen:
        target = f"用 {2 * n} mol 一氧化碳恰好将一氧化氮还原成氮气，自身转化为二氧化碳"
        en = f"{2 * n} mol of CO reacts stoichiometrically with NO to give nitrogen and carbon dioxide"
        calc, ans, wrong = r"$\Delta H_2-\Delta H_1$", -746.6, -385.4
    else:
        target = f"石墨与氧气只生成 {n} mol 一氧化碳气体"
        en = f"graphite and oxygen form {n} mol of gaseous carbon monoxide only"
        calc, ans, wrong = r"$\Delta H_1-\Delta H_2/2$", -110.5, -676.5
    return _question(
        (
            f"已知同温同压的热化学方程式（固体碳均指石墨）{data}。{target}，该过程的焓变是多少？",
            f"Use these thermochemical equations at the same temperature and pressure, with graphite as solid carbon. {data}. Find the enthalpy change when {en}.",
        ),
        _amounts(n * ans, -n * ans, n * wrong, -n * wrong, unit="kJ"),
        (
            f"按盖斯定律，对热化学方程式反写时焓变变号。先由 {calc} 得 {ans:g} kJ/mol，再乘 {n} mol，得到 {n * ans:g} kJ。",
            f"Reversing a thermochemical equation changes the sign of its enthalpy. {calc} gives {ans:g} kJ/mol. Scaling gives {n * ans:g} kJ.",
        ),
        ("hc_hess_law_rev_sign", "hc_thermochem_state_coef", "hc_endo_exo_cond_mix"),
        (
            "先确定目标反应的反应物、生成物和物态。",
            "按需要反写或缩放已知方程式，消去中间物质。",
            "用相同的系数组合焓变，再按反应进度计算热量。",
        ),
    )


def _hc_u06_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 浓度商 Q 与平衡常数 K 比较判定反应进行方向
    if not unseen:
        k_val = 4.0
        c_co, c_h2o, c_co2, c_h2, q_val, rel, dir_zh, dir_en, d_opts_zh, d_opts_en = rng.choice(
            [
                (
                    1.0,
                    0.5,
                    2.0,
                    2.0,
                    8.0,
                    ">",
                    "反应逆向进行",
                    "proceeds in reverse",
                    [
                        r"$Q = 8.0 > K$，反应正向进行",
                        r"$Q = 0.125 < K$，反应正向进行",
                        r"$Q = 4.0 = K$，处于化学平衡状态",
                    ],
                    [
                        r"$Q = 8.0 > K$, proceeds forward",
                        r"$Q = 0.125 < K$, proceeds forward",
                        r"$Q = 4.0 = K$, at equilibrium",
                    ],
                ),
                (
                    1.0,
                    2.0,
                    1.0,
                    2.0,
                    1.0,
                    "<",
                    "反应正向进行",
                    "proceeds forward",
                    [
                        r"$Q = 1.0 < K$，反应逆向进行",
                        r"$Q = 1.0 < K$，已达平衡状态",
                        r"$Q = 4.0 = K$，处于化学平衡状态",
                    ],
                    [
                        r"$Q = 1.0 < K$, proceeds reverse",
                        r"$Q = 1.0 < K$, at equilibrium",
                        r"$Q = 4.0 = K$, at equilibrium",
                    ],
                ),
                (
                    0.5,
                    1.0,
                    1.0,
                    2.0,
                    4.0,
                    "=",
                    "处于化学平衡状态",
                    "is at equilibrium",
                    [
                        r"$Q = 4.0 = K$，反应正向进行",
                        r"$Q = 0.25 < K$，反应正向进行",
                        r"$Q = 8.0 > K$，反应逆向进行",
                    ],
                    [
                        r"$Q = 4.0 = K$, proceeds forward",
                        r"$Q = 0.25 < K$, proceeds forward",
                        r"$Q = 8.0 > K$, proceeds reverse",
                    ],
                ),
            ]
        )
        s_zh = rf"某温度下反应 $\text{{CO(g)}} + \text{{H}}_2\text{{O(g)}} \rightleftharpoons \text{{CO}}_2(\text{{g}}) + \text{{H}}_2(\text{{g}})$ 的平衡常数 $K={k_val}$。某时刻测得各物质浓度：$c(\text{{CO}})={c_co}$、$c(\text{{H}}_2\text{{O}})={c_h2o}$、$c(\text{{CO}}_2)={c_co2}$、$c(\text{{H}}_2)={c_h2}\text{{ mol/L}}$，比较浓度商 $Q$ 与平衡常数 $K$，反应进行方向为："
        s_en = rf"For $\text{{CO(g)}}+\text{{H}}_2\text{{O(g)}}\rightleftharpoons \text{{CO}}_2(\text{{g}})+\text{{H}}_2(\text{{g}})$ ($K={k_val}$), given $[\text{{CO}}]={c_co}, [\text{{H}}_2\text{{O}}]={c_h2o}, [\text{{CO}}_2]={c_co2}, [\text{{H}}_2]={c_h2}$, compare $Q$ and $K$:"
        c_zh, c_en = rf"$Q = {q_val} {rel} K$，{dir_zh}", rf"$Q = {q_val} {rel} K$, {dir_en}"
        d_zh, d_en = d_opts_zh, d_opts_en
        ex_zh = rf"浓度商 $Q = \frac{{c(\text{{CO}}_2)c(\text{{H}}_2)}}{{c(\text{{CO}})c(\text{{H}}_2\text{{O}})}} = \frac{{{c_co2}\times {c_h2}}}{{{c_co}\times {c_h2o}}} = {q_val} {rel} K({k_val})$，故{dir_zh}。"
        ex_en = rf"$Q = ({c_co2}\times {c_h2})/({c_co}\times {c_h2o}) = {q_val} {rel} K({k_val})$, so it {dir_en}."
    else:
        k_val = 2.0
        c_co2, c_co, q_val, rel, dir_zh, dir_en, d_zh, d_en = rng.choice(
            [
                (
                    1.0,
                    1.0,
                    1.0,
                    "<",
                    "反应正向进行",
                    "proceeds forward",
                    [
                        r"需先测出固体 $\text{C(s)}$ 的浓度才能计算 $Q$",
                        r"$Q = 1.0 < K$，反应逆向进行",
                        r"$Q = 2.0 = K$，反应已达平衡",
                    ],
                    [
                        r"Cannot compute $Q$ without concentration of solid C",
                        r"$Q = 1.0 < K$, proceeds reverse",
                        r"$Q = 2.0 = K$, at equilibrium",
                    ],
                ),
                (
                    1.0,
                    2.0,
                    4.0,
                    ">",
                    "反应逆向进行",
                    "proceeds reverse",
                    [
                        r"需先测出固体 $\text{C(s)}$ 的浓度才能计算 $Q$",
                        r"$Q = 4.0 > K$，反应正向进行",
                        r"$Q = 2.0 = K$，反应已达平衡",
                    ],
                    [
                        r"Cannot compute $Q$ without solid C concentration",
                        r"$Q = 4.0 > K$, proceeds forward",
                        r"$Q = 2.0 = K$, at equilibrium",
                    ],
                ),
                (
                    0.5,
                    1.0,
                    2.0,
                    "=",
                    "处于化学平衡状态",
                    "is at equilibrium",
                    [
                        r"需先测出固体 $\text{C(s)}$ 的浓度才能计算 $Q$",
                        r"$Q = 2.0 = K$，反应正向进行",
                        r"$Q = 1.0 < K$，反应正向进行",
                    ],
                    [
                        r"Cannot compute $Q$ without solid C concentration",
                        r"$Q = 2.0 = K$, proceeds forward",
                        r"$Q = 1.0 < K$, proceeds forward",
                    ],
                ),
            ]
        )
        s_zh = rf"对于反应 $\text{{C(s)}} + \text{{CO}}_2(\text{{g}}) \rightleftharpoons 2\text{{CO(g)}}$（某温度下 $K={k_val}$），某时刻测得气体浓度 $c(\text{{CO}}_2)={c_co2}\text{{ mol/L}}$、$c(\text{{CO}})={c_co}\text{{ mol/L}}$ 且容器中有足量 $\text{{C(s)}}$，则浓度商 $Q$ 与平衡常数 $K$ 比较及反应方向判断正确的是："
        s_en = rf"For $\text{{C(s)}}+\text{{CO}}_2(\text{{g}})\rightleftharpoons 2\text{{CO(g)}}$ ($K={k_val}$) with $[\text{{CO}}_2]={c_co2}, [\text{{CO}}]={c_co}$ and solid C present, compare $Q$ and $K$:"
        c_zh, c_en = rf"$Q = {q_val} {rel} K$，{dir_zh}", rf"$Q = {q_val} {rel} K$, {dir_en}"
        ex_zh = rf"纯固体 $\text{{C(s)}}$ 不写入平衡常数与浓度商表达式，$Q = \frac{{c^2(\text{{CO}})}}{{c(\text{{CO}}_2)}} = \frac{{{c_co}^2}}{{{c_co2}}} = {q_val} {rel} K({k_val})$，因此{dir_zh}。"
        ex_en = rf"Pure solid C is omitted: $Q = [\text{{CO}}]^2/[\text{{CO}}_2] = {q_val} {rel} {k_val}$, so it {dir_en}."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_eq_solid_in_k_expr",
            "hc_rate_inert_gas_err",
            "hc_catalyst_shift_yield_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（写浓度商式）：生成物浓度幂之积除以反应物浓度幂之积，纯固体与纯液体不写入表达式。",
            r"第2步（代入算 Q 值）：将某时刻各气体或溶质浓度代入求出当前 $Q$。",
            r"第3步（比 K 定方向）：$Q < K$ 正移，$Q = K$ 平衡，$Q > K$ 逆移。",
        ),
    )


def _hc_u06_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "写出化学平衡，辨认显色的微粒。",
        "区分改变条件瞬间的变化与重新达到平衡的变化。",
        "判断温度是否改变，再判断平衡常数是否改变。",
    )
    if unseen:
        eq = r"$\ce{ Fe^3+ + SCN- <=> [Fe(SCN)]^2+ }$"
        op, op_en, answer = rng.choice(
            [
                ("增加铁离子浓度", "increase the iron(III) concentration", 0),
                ("增加硫氰酸根浓度", "increase the thiocyanate concentration", 0),
                ("用铁粉消耗部分铁离子", "consume some iron(III) with iron powder", 1),
            ]
        )
        return _question(
            (
                f"稀溶液中只考虑铁离子与硫氰酸根的一级配位平衡 {eq}。恒温下{op}，忽略体积变化，红色配离子浓度与 K 如何改变？",
                f"Consider only the first complexation equilibrium {eq} in dilute solution. At fixed temperature and volume, {op_en}. How do the red complex concentration and K change?",
            ),
            [
                ("浓度增大，K 不变", "Concentration rises, K unchanged"),
                ("浓度减小，K 不变", "Concentration falls, K unchanged"),
                ("浓度增大，K 增大", "Both rise"),
                ("浓度减小，K 减小", "Both fall"),
            ],
            (
                "恒温下 K 不变。增加任一反应物浓度会使平衡正移，消耗铁离子则使平衡逆移，红色变浅。",
                "K is fixed at constant temperature. Increasing either reactant favours complex formation. Removing iron(III) favours dissociation.",
            ),
            ("hc_lechatelier_temp_dir", "hc_eq_flag_const_var_err", "hc_complex_coord_num_err"),
            steps,
            answer=answer,
        )
    eq = r"$\ce{ 2NO2(g) <=> N2O4(g) },\ \Delta H<0$"
    change, en, ans, proof, reason = rng.choice(
        [
            (
                "恒温快速压缩后固定体积",
                "Rapid isothermal compression followed by holding the volume fixed",
                0,
                "瞬间二氧化氮浓度增大，随后平衡正移，抵消部分增幅。",
                "Compression raises the nitrogen dioxide concentration before dimerization partly offsets the increase.",
            ),
            (
                "恒温快速膨胀后固定体积",
                "Rapid isothermal expansion followed by holding the volume fixed",
                1,
                "瞬间二氧化氮浓度减小，随后平衡逆移，抵消部分降幅。",
                "Expansion lowers the concentration before dissociation partly offsets the decrease.",
            ),
            (
                "恒温恒容下通入氦气",
                "Adding helium at constant temperature and volume",
                2,
                "两种反应气体的浓度都不变，平衡不移动。",
                "Neither reacting gas changes concentration. There is no shift.",
            ),
        ]
    )
    return _question(
        (
            f"对二氧化氮二聚平衡 {eq}，{change}，从相同光程观察红棕色会怎样变化？假设气体理想。",
            f"Consider {eq} for ideal gases. {en}. How does the brown colour change at a fixed optical path length?",
        ),
        [
            ("先加深，再稍变浅", "Darker, then partly lighter"),
            ("先变浅，再稍加深", "Lighter, then partly darker"),
            ("颜色不变", "Unchanged"),
            ("先变浅，随后继续变浅", "Lighter, then even lighter"),
        ],
        (proof, reason),
        ("hc_rate_inert_gas_err", "hc_eq_flag_const_var_err", "hc_lechatelier_temp_dir"),
        steps,
        answer=ans,
    )


def _hc_u07_t01_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "同温比较酸性时，先找出对应的电离常数。",
        "电离度表示已电离的比例，改变浓度可以改变这个比例。",
        "给定弱酸和溶剂，在稀溶液近似下，恒温操作不改变电离常数。",
    )
    if unseen:
        first = r"$K_{a1}(\ce{ H2CO3 })=4.5\times10^{-7}$"
        second = r"$K_{a2}(\ce{ H2CO3 })=4.7\times10^{-11}$"
        acid, value, anion = rng.choice(
            [
                ("HClO", r"3.0\times10^{-8}", "ClO-"),
                ("CH3COOH", r"1.8\times10^{-5}", "CH3COO-"),
                ("HCN", r"4.9\times10^{-10}", "CN-"),
                ("HCOOH", r"1.8\times10^{-4}", "HCOO-"),
            ]
        )
        stronger = acid in ("CH3COOH", "HCOOH")
        a, b, c = rf"$\ce{{ {acid} }}$", r"$\ce{ H2CO3 }$", r"$\ce{HCO3-}$"

        def order(x: str, y: str, z: str) -> str:
            return " > ".join((x, y, z))

        desc = order(a, b, c) if stronger else order(b, a, c)
        return _question(
            (
                rf"25 °C 下，{first}，{second}，$K_a(\ce{{ {acid} }})={value}$。依据电离常数，哪项是酸性由强到弱的顺序？",
                rf"At 25 °C, {first}, {second}, and $K_a(\ce{{ {acid} }})={value}$. Rank the acids from strongest to weakest.",
            ),
            [order(a, b, c), order(b, a, c), order(c, b, a), order(a, c, b)],
            (
                rf"碳酸氢根作为酸时对应第二级电离常数。{a} 电离生成 $\ce{{{anion}}}$，比较三个电离常数得 {desc}。",
                f"Bicarbonate as an acid corresponds to the second dissociation of carbonic acid. Comparing the three constants gives {desc}.",
            ),
            ("hc_weak_elec_dilute_ka", "hc_hydrolysis_ion_order", "hc_kh_ka_relation_err"),
            steps,
            answer=0 if stronger else 1,
        )
    acid, value = rng.choice(
        [
            ("CH3COOH", r"1.8\times10^{-5}"),
            ("HCOOH", r"1.8\times10^{-4}"),
            ("HF", r"6.3\times10^{-4}"),
        ]
    )
    dilute = rng.choice([True, False])
    op = (
        ("加水稀释到原体积的两倍", "diluted to twice its volume")
        if dilute
        else ("加入少量对应的可溶性钠盐固体", "treated with a little of its soluble sodium salt")
    )
    return _question(
        (
            rf"25 °C 时，$\ce{{ {acid} }}$ 的 $K_a={value}$。将该弱酸的 0.010 mol/L 溶液恒温{op[0]}，电离度和电离常数如何变化？",
            rf"At 25 °C, $K_a={value}$ for $\ce{{ {acid} }}$. The 0.010 mol/L acid is {op[1]} at constant temperature. How do the ionized fraction and acid constant change?",
        ),
        [
            ("电离度增大，电离常数不变", "Fraction rises, constant unchanged"),
            ("电离度减小，电离常数不变", "Fraction falls, constant unchanged"),
            ("两者均增大", "Both rise"),
            ("两者均减小", "Both fall"),
        ],
        (
            "稀释有利于弱酸电离，加入含相同酸根的盐会抑制电离。温度不变时，给定弱酸的电离常数不变。",
            "Dilution increases the ionized fraction. A common ion suppresses ionization. Neither changes the acid constant at fixed temperature.",
        ),
        ("hc_weak_elec_dilute_ka", "hc_lechatelier_temp_dir", "hc_hydrolysis_eq_arrow_err"),
        steps,
        answer=0 if dilute else 1,
    )


def _hc_u07_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    pkw = rng.choice([12.4, 13.0, 13.6, 14.4])
    neutral = pkw / 2
    kw = rf"$K_w=10^{{-{pkw:.1f}}}$"
    steps = (
        "中性时氢离子与氢氧根浓度相等。",
        "由给定温度下的水的离子积求出中性 pH。",
        "实测 pH 低于该值时显酸性，高于该值时显碱性。",
    )
    if unseen:
        ph = rng.choice([neutral, neutral + 0.5, neutral - 0.5, 7.0])
        idx = 0 if ph < neutral else 1 if ph == neutral else 2
        return _question(
            (
                f"某温度下 {kw}。在该温度测得稀溶液的 pH 为 {ph:.1f}，酸碱性如何？",
                f"At a temperature where {kw}, a dilute solution has pH {ph:.1f}. Classify the solution.",
            ),
            [
                ("酸性", "Acidic"),
                ("中性", "Neutral"),
                ("碱性", "Alkaline"),
                ("无法判断", "Insufficient data"),
            ],
            (
                f"该温度下的中性 pH 为 {pkw:.1f}/2 = {neutral:.1f}。将 {ph:.1f} 与 {neutral:.1f} 比较即可判断，不能固定用 7 作分界。",
                f"Neutral pH at this temperature is {neutral:.1f}. Compare the measured value {ph:.1f} with that threshold.",
            ),
            ("hc_kw_temp_neutral_ph7", "hc_ph_dilute_cross_7", "hc_water_ion_suppress_err"),
            steps,
            answer=idx,
        )
    return _question(
        (
            f"某温度下水的离子积 {kw}。取纯水保持这一温度，中性 pH 是多少？",
            f"The ion product of water is {kw} at a given temperature. Find the neutral pH at that temperature.",
        ),
        [f"${v:.1f}$" for v in (neutral, 7.0, pkw, 14 - neutral)],
        (
            rf"中性时 $c(\ce{{H+}})=c(\ce{{OH-}})=\sqrt{{K_w}}$，所以该温度下的中性 pH 为 {neutral:.1f}。",
            rf"At neutrality $[\ce{{H+}}]=[\ce{{OH-}}]=\sqrt{{K_w}}$, giving pH {neutral:.1f}.",
        ),
        ("hc_kw_temp_neutral_ph7", "hc_water_ion_suppress_err", "hc_ph_mix_no_neutralize"),
        steps,
    )


def _hc_u07_t03_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 强酸强碱混合“先中和算过量 n(H+)/n(OH-) 再除以总体积算 pH”
    if not unseen:
        v1, v2, ph1, ph2, ph_ans, n_h, n_oh, ex_n, c_h, ph_rev, ph_nodiv = rng.choice(
            [
                (60, 40, 1, 13, "1.7", "6", "4", "2", "0.02", "12.3", "2.0"),
                (60, 40, 2, 12, "2.7", "0.6", "0.4", "0.2", "0.002", "11.3", "3.0"),
                (75, 25, 1, 13, "1.3", "7.5", "2.5", "5", "0.05", "12.7", "2.0"),
            ]
        )
        s_zh = rf"$25^\circ\text{{C}}$ 时，将 ${v1}\text{{ mL pH}}={ph1}$ 的盐酸与 ${v2}\text{{ mL pH}}={ph2}$ 的 $\text{{NaOH}}$ 溶液混合（忽略混合体积变化，已知 $\lg 2 \approx 0.3$），先中和算过量再除以总体积求混合液 $\text{{pH}}$ 为："
        s_en = rf"At $25^\circ\text{{C}}$, mix ${v1}\text{{ mL}}$ $\text{{pH}}={ph1}$ $\text{{HCl}}$ with ${v2}\text{{ mL}}$ $\text{{pH}}={ph2}$ $\text{{NaOH}}$ ($\lg 2 \approx 0.3$). Compute the resulting $\text{{pH}}$:"
        c_zh, c_en = ph_ans, ph_ans
        d_zh = ["7.0", f"{ph_rev}", f"{ph_nodiv}"]
        d_en = ["7.0", f"{ph_rev}", f"{ph_nodiv}"]
        ex_zh = rf"混合前 $n(\text{{H}}^+)={n_h}\text{{ mmol}}$，$n(\text{{OH}}^-)={n_oh}\text{{ mmol}}$；中和后过量 $n(\text{{H}}^+)={ex_n}\text{{ mmol}}$，故 $c(\text{{H}}^+)=\frac{{{ex_n}\text{{ mmol}}}}{{100\text{{ mL}}}}={c_h}\text{{ mol/L}}$，$\text{{pH}}={ph_ans}$。"
        ex_en = rf"Excess $\text{{H}}^+ = {ex_n}\text{{ mmol}}$ in $100\text{{ mL}}$ gives $[\text{{H}}^+] = {c_h}\text{{ M}}$, so $\text{{pH}} = {ph_ans}$."
    else:
        v1, v2, ph1, ph2, ph_ans, poh_ans, ex_n, c_oh = rng.choice(
            [
                (40, 60, 2, 12, "11.3", "2.7", "0.2", r"2\times 10^{-3}"),
                (40, 60, 1, 13, "12.3", "1.7", "2.0", r"2\times 10^{-2}"),
                (25, 75, 2, 12, "11.7", "2.3", "0.5", r"5\times 10^{-3}"),
            ]
        )
        s_zh = rf"$25^\circ\text{{C}}$ 时，将 ${v1}\text{{ mL pH}}={ph1}$ 的盐酸与 ${v2}\text{{ mL pH}}={ph2}$ 的 $\text{{NaOH}}$ 溶液混合（$\lg 2 \approx 0.3$），混合后溶液 $\text{{pH}}$ 为："
        s_en = rf"At $25^\circ\text{{C}}$, mix ${v1}\text{{ mL}}$ $\text{{pH}}={ph1}$ $\text{{HCl}}$ with ${v2}\text{{ mL}}$ $\text{{pH}}={ph2}$ $\text{{NaOH}}$ ($\lg 2 \approx 0.3$). Find the mixture $\text{{pH}}$:"
        c_zh, c_en = ph_ans, ph_ans
        d_zh = ["7.0", f"{poh_ans}", "12.0" if ph_ans != "12.0" else "13.0"]
        d_en = ["7.0", poh_ans, "12.0" if ph_ans != "12.0" else "13.0"]
        ex_zh = rf"过量 $n(\text{{OH}}^-)={ex_n}\text{{ mmol}}$，总体积 $100\text{{ mL}}$，故 $c(\text{{OH}}^-)={c_oh}\text{{ mol/L}}$，$\text{{pOH}}={poh_ans}$，$\text{{pH}}=14-{poh_ans}={ph_ans}$。"
        ex_en = rf"Excess $[\text{{OH}}^-]={c_oh}\text{{ M}}$, $\text{{pOH}}={poh_ans}$, $\text{{pH}}={ph_ans}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_ph_mix_no_neutralize", "hc_kw_temp_neutral_ph7", "hc_ph_dilute_cross_7"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（分别求物质的量）：酸求 $n(\text{H}^+)=c(\text{H}^+)V_{\text{酸}}$，碱求 $n(\text{OH}^-)=c(\text{OH}^-)V_{\text{碱}}$。",
            r"第2步（先中和求过量）：用较大值减去较小值，判定混合液呈酸性还是碱性，绝不能直接平均 pH。",
            r"第3步（除以总体积算 pH）：用过量微粒数除以总体积得浓度；若 $\text{OH}^-$ 过量先求 $c(\text{H}^+)=K_w/c(\text{OH}^-)$ 再求 pH。",
        ),
    )


def _hc_u07_t04_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #11：酸式/碱式滴定管构造差异、检漏、润洗与排气泡规范
    pool = (
        [
            (
                r"在中和滴定实验中，关于酸式与碱式滴定管的构造差异、检漏、润洗与排气泡规范，下列说法正确的是：",
                r"Which operation regarding acid vs base burettes, leak check, rinsing, and bubble removal is correct?",
                r"高锰酸钾等强氧化性溶液必须用酸式滴定管；碱式滴定管排气泡时将橡胶管向上弯曲并轻挤玻璃珠",
                r"Strong oxidants like $\text{KMnO}_4$ use acid burettes; remove bubbles from base burette by bending tubing upward and squeezing the glass bead",
                [
                    r"用 $\text{NaOH}$ 标准液润洗碱式滴定管后，还需用同浓度标准液润洗锥形瓶",
                    r"酸性 $\text{KMnO}_4$ 溶液可用带橡胶管的碱式滴定管盛装",
                    r"酸式滴定管玻璃活塞涂凡士林越多越能防漏，检漏时只需检查一次正立状态",
                ],
                [
                    r"Rinse conical flask with standard NaOH after rinsing burette",
                    r"Acidic $\text{KMnO}_4$ can be placed in a base burette",
                    r"Grease stopcock heavily and inspect only once",
                ],
                r"强氧化剂（$\text{KMnO}_4$、$\text{Br}_2$ 水）和酸性溶液会腐蚀橡胶管故必用酸式滴定管；碱式滴定管尖嘴向上弯曲挤珠排气泡；锥形瓶严禁润洗。",
                r"Acidic/oxidizing solutions corrode rubber tubing; bend base burette upward to expel tip bubbles.",
            ),
            (
                r"下列关于酸式/碱式滴定管装液及锥形瓶、指示剂选择与洗涤的操作，完全规范的是：",
                r"Which procedure for burette choice, flask rinsing, and indicator selection is completely standard?",
                r"盛装 $\text{Na}_2\text{CO}_3$ 碱性溶液应选用碱式滴定管；锥形瓶只能用蒸馏水洗净而不能用待测液润洗",
                r"Use a base burette for $\text{Na}_2\text{CO}_3$; wash the conical flask only with distilled water, never analyte",
                [
                    r"盛装溴水或稀硝酸均应选用碱式滴定管以防止玻璃腐蚀",
                    r"滴定前锥形瓶内留有少量蒸馏水会使待测液溶质减少而产生误差",
                    r"向酸式滴定管中排气泡时直接倒置打开活塞放气即可",
                ],
                [
                    r"Use base burettes for bromine water or dilute $\text{HNO}_3$",
                    r"Residual water in the conical flask decreases analyte moles",
                    r"Invert the acid burette to purge tip bubbles",
                ],
                r"碱性溶液（$\text{NaOH}$、$\text{Na}_2\text{CO}_3$）会粘连玻璃活塞故用碱式滴定管；锥形瓶留水不改变溶质物质的量，故无需烘干也不得润洗。",
                r"Basic solutions use base burettes to prevent stopcock seizing; residual water in the flask leaves analyte moles intact.",
            ),
            (
                r"用分度值为 0.1 mL 的酸式滴定管盛装无色盐酸时，下列排气泡与读数规范正确的是：",
                r"Which procedure for purging bubbles and reading a glass-stopcock burette with 0.1 mL graduations filled with colourless hydrochloric acid is correct?",
                r"打开活塞使液体较快流出，利用液流冲出尖嘴气泡；读数时视线与凹液面最低处相平，读至小数点后两位",
                r"Open the stopcock briefly to flush out tip bubbles; read bottom of meniscus at eye level to 0.01 mL",
                [
                    r"滴定管 0 刻度线在最下端，精确度为 $0.1\text{ mL}$",
                    r"读数时为了清晰可将滴定管从铁架台取下倾斜观察",
                    r"滴定过程中左手控制滴定管活塞、右手摇瓶的同时眼睛死盯滴定管液面刻度",
                ],
                [
                    r"Zero mark is at the bottom with 0.1 mL precision",
                    r"Tilt the burette off the stand to read",
                    r"Watch the burette meniscus continuously instead of the flask color",
                ],
                r"酸式滴定管 0 刻度在上，最小分度 $0.1\text{ mL}$ 故估读至 $0.01\text{ mL}$；滴定时眼睛注视锥形瓶内颜色变化而非管内液面。",
                r"Burettes have zero at the top, are read to 0.01 mL vertically, and eyes watch the flask color during titration.",
            ),
        ]
        if not unseen
        else [
            (
                r"关于酸碱滴定前滴定管检漏、水洗、润洗与装液排气泡的规范操作顺序，正确的是：",
                r"Which sequence of leak checking, washing, rinsing, and bubble removal for a burette is correct?",
                r"检漏 $\to$ 蒸馏水洗涤 $\to$ 待装液润洗 2–3 次 $\to$ 装液排气泡并记录初读数",
                r"Leak test $\to$ deionized water wash $\to$ rinse 2-3 times with titrant $\to$ fill, purge bubbles, record the initial reading",
                [
                    r"蒸馏水洗涤 $\to$ 检漏 $\to$ 装液后用标准液润洗",
                    r"检漏 $\to$ 直接用标准液润洗 $\to$ 不必排尖嘴气泡即可读初始刻度",
                    r"酸式滴定管使用前未用标准液润洗直接装液，对滴定结果无影响",
                ],
                [
                    r"Wash $\to$ leak test $\to$ rinse after filling",
                    r"Leave tip bubbles unpurged before initial reading",
                    r"Skipping titrant rinse causes zero error",
                ],
                r"滴定管规范操作流程为：先查漏（检漏）$\to$ 水洗 $\to$ 用待装液润洗 2–3 次（防稀释）$\to$ 装液排尽尖嘴气泡并使液面调至零刻度或以下。",
                r"Check leaks first, wash with water, rinse with titrant to avoid dilution, then purge tip air bubbles.",
            ),
            (
                r"酸式滴定管的玻璃活塞涂好薄层凡士林后，哪项操作能确认滴定管不漏水：",
                r"How should you properly leak-test an acid burette and grease its glass stopcock?",
                r"关闭活塞装水直立观察 2 min 不渗漏，将活塞旋转 $180^\circ$ 后再直立观察 2 min 仍不渗漏",
                r"Fill with water and check 2 min upright, rotate stopcock $180^\circ$ and recheck 2 min upright",
                [
                    r"只在活塞小孔内部大量涂满凡士林以防漏水",
                    r"检漏合格后直接倒入 $\text{NaOH}$ 标准溶液进行碱液滴定",
                    r"若水洗后未用标准液润洗直接装液，可用多次读数抵消误差",
                ],
                [
                    r"Pack stopcock bore thickly with grease",
                    r"Fill checked acid burette with standard NaOH",
                    r"Multiple readings cancel omitting the titrant rinse",
                ],
                r"检漏须正立及旋转活塞 $180^\circ$ 两次静置确认不漏；涂凡士林应薄而均匀并避开小孔；酸式管严禁长时间盛放强碱液。",
                r"Test upright both before and after a $180^\circ$ stopcock turn; never pack the stopcock bore with grease.",
            ),
            (
                r"在用标准盐酸滴定未知 $\text{NaOH}$ 溶液（酚酞作指示剂）的实验准备阶段，符合滴定管构造与润洗规范的是：",
                r"Preparing to titrate unknown $\text{NaOH}$ with standard $\text{HCl}$ (phenolphthalein), which burette and rinsing setup is right?",
                r"酸式滴定管用标准 $\text{HCl}$ 润洗后装入 $\text{HCl}$；移取待测 $\text{NaOH}$ 用碱式滴定管，锥形瓶仅水洗",
                r"Rinse acid burette with $\text{HCl}$, base burette with $\text{NaOH}$ analyte, and wash conical flask with water only",
                [
                    r"用酸式滴定管移取 $\text{NaOH}$ 待测液，用碱式滴定管盛装 $\text{HCl}$ 标准液",
                    r"酸式滴定管装好 $\text{HCl}$ 后再用蒸馏水润洗一次尖嘴",
                    r"将锥形瓶用待测 $\text{NaOH}$ 润洗后再加入 $25.00\text{ mL}$ 待测液",
                ],
                [
                    r"Put $\text{NaOH}$ in acid burette and $\text{HCl}$ in base burette",
                    r"Rinse filled acid burette tip with water",
                    r"Rinse conical flask with $\text{NaOH}$ analyte",
                ],
                r"酸用酸管、碱用碱管；盛装溶液的两支滴定管必须用对应待装液润洗，而锥形瓶只能蒸馏水洗净。",
                r"Acid goes in acid burette, base in base burette; rinse burettes with their solutions and flask with water only.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_titration_indicator_err",
            "hc_volumetric_flask_err",
            "hc_titration_vol_dir_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（区分酸碱管）：酸式管用玻璃活塞（装酸、强氧化剂），碱式管用橡胶管+玻璃珠（装碱液）。",
            r"第2步（严守润洗规则）：滴定管必用待装液润洗；锥形瓶只能水洗，严禁用待测液润洗。",
            r"第3步（彻底排气泡）：排尽尖嘴处空气泡后再读取初始体积刻度，确保读数真实。",
        ),
    )


def _hc_u07_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 选必必做实验 #11：润洗不当、尖嘴气泡、锥形瓶润洗与终点过滴对 c_待 误差判定
    pool = (
        [
            (
                r"用已知浓度的盐酸标准液滴定未知浓度的 $\text{NaOH}$ 待测液（$c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$）。若滴定前酸式滴定管尖嘴有气泡而滴定终点后气泡消失，对测得 $c_{\text{待}}$ 的误差判定是：",
                r"Titrating unknown $\text{NaOH}$ with standard $\text{HCl}$ ($c_x = c_s V_s / V_x$): if an air bubble in the burette tip disappears during titration, what is the error in $c_x$?",
                r"偏高",
                r"Too high (overestimated)",
                [r"偏低", r"无影响", r"无法确定误差方向"],
                [r"Too low", r"No effect", r"Indeterminate"],
                r"部分标准液填充了尖嘴中气泡原占的空间，使读取的标准液体积 $V_{\text{标}} = V_{\text{终}} - V_{\text{初}}$ 虚大，由 $c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$ 可知结果偏高。",
                r"The escaped bubble inflates the apparent volume $V_s$ consumed, causing $c_x$ to be overestimated.",
            ),
            (
                r"用标准盐酸滴定未知浓度 $\text{NaOH}$ 溶液（$c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$），若盛装待测液前锥形瓶先用蒸馏水洗净并用待测 $\text{NaOH}$ 溶液润洗，则测得 $c_{\text{待}}$ 的结果：",
                r"When titrating $\text{NaOH}$ with standard $\text{HCl}$, if the conical flask is rinsed with the analyte $\text{NaOH}$ before transfer, the measured $c_x$ will be:",
                r"偏高",
                r"Too high (overestimated)",
                [r"偏低", r"无影响", r"偏高或偏低取决于所选指示剂"],
                [r"Too low", r"No effect", r"Depends on indicator"],
                r"锥形瓶内壁残留的待测液增加了实际被滴定的 $\text{NaOH}$ 物质的量，消耗更多标准液使 $V_{\text{标}}$ 偏大，从而测得 $c_{\text{待}}$ 偏高。",
                r"Extra analyte clinging to the rinsed flask consumes more standard HCl ($V_s$ increases), overestimating $c_x$.",
            ),
            (
                r"用标准盐酸滴定未知 $\text{NaOH}$ 溶液时，若滴定前平视读数，滴定终点时俯视滴定管液面读数（0 刻度在上方），对测定结果 $c_{\text{待}}$ 的误差判定是：",
                r"Reading initial volume at eye level and final volume from above (zero mark at top), the measured $c_x$ is:",
                r"偏低",
                r"Too low (underestimated)",
                [r"偏高", r"无影响", r"偏低或偏高无法判断"],
                [r"Too high", r"No effect", r"Indeterminate"],
                r"滴定管 0 刻度在上，终点俯视使终读数 $V_{\text{终}}$ 偏小，故读取消耗体积 $V_{\text{标}}=V_{\text{终}}-V_{\text{初}}$ 偏小，导致 $c_{\text{待}}$ 偏低。",
                r"Because burette 0 is at the top, looking down under-reads $V_{\text{final}}$, making $V_s$ and thus $c_x$ too low.",
            ),
        ]
        if not unseen
        else [
            (
                r"用标准 $\text{NaOH}$ 溶液滴定未知浓度的稀醋酸，下列错误操作中会使测定结果 $c_{\text{待}}$ 偏低的是：",
                r"When titrating acetic acid with standard $\text{NaOH}$, which error causes the measured $c_{\text{acid}}$ to be too low?",
                r"滴定前仰视碱式滴定管读数、滴定终点时俯视读数",
                r"Reading initial volume from below and final volume from above",
                [
                    r"未用标准 $\text{NaOH}$ 溶液润洗碱式滴定管",
                    r"盛装待测醋酸前先用待测醋酸润洗锥形瓶",
                    r"到达滴定终点后，又多滴了几滴标准碱液",
                ],
                [
                    r"Did not rinse burette with standard NaOH",
                    r"Rinsed conical flask with acetic acid",
                    r"Over-titrated past endpoint",
                ],
                r"仰视初读偏大、俯视终读偏小，导致差值 $V_{\text{标}} = V_{\text{终}} - V_{\text{初}}$ 偏小，因而测得 $c_{\text{待}}$ 偏低；不润洗滴定管或润洗锥形瓶均会使 $V_{\text{标}}$ 偏大而偏高。",
                r"The low final reading minus the high initial reading understates $V_s$, making $c_x$ too low.",
            ),
            (
                r"用标准 $\text{NaOH}$ 溶液滴定未知浓度的稀盐酸时，下列操作中对所测盐酸浓度 $c_{\text{待}}$ 无影响的是：",
                r"When titrating unknown $\text{HCl}$ with standard $\text{NaOH}$, which operation has no effect on measured $c_{\text{HCl}}$?",
                r"移取待测液前，锥形瓶用蒸馏水洗净后未烘干即直接加入 $25.00\text{ mL}$ 待测液",
                r"Adding $25.00\text{ mL}$ analyte to a water-rinsed, still-wet conical flask",
                [
                    r"酸式滴定管未用待测盐酸润洗",
                    r"碱式滴定管水洗后未用标准 $\text{NaOH}$ 润洗",
                    r"滴定过程中剧烈振荡锥形瓶时部分液体溅出瓶外",
                ],
                [
                    r"Did not rinse analyte pipette/burette with HCl",
                    r"Did not rinse standard burette with NaOH",
                    r"Splashed analyte liquid out during swirling",
                ],
                r"锥形瓶中的少量蒸馏水不改变所移取待测 $\text{HCl}$ 的总物质的量 $n(\text{HCl})$，因此消耗标准液 $V_{\text{标}}$ 不变，对结果无影响。",
                r"Residual pure water in the conical flask leaves the moles of $\text{HCl}$ unchanged, so $V_s$ and $c_x$ are unaffected.",
            ),
            (
                r"用已知浓度 $\text{HCl}$ 滴定未知 $\text{NaOH}$ 溶液时，其他条件相同，导致测定 $c_{\text{待}}$ 偏高的组合是：",
                r"When standard HCl is used to titrate NaOH, which error combination causes the measured unknown concentration $c_x$ to be too high?",
                r"盛标准液的滴定管水洗后未用标准液润洗，且终点时滴定管尖嘴悬有一滴液体未滴下",
                r"Standard burette unrinsed with titrant, and a drop remains hanging at tip at endpoint",
                [
                    r"盛待测液的锥形瓶水洗后未烘干直接使用",
                    r"滴定前仰视标准液初始读数，终点时平视读数",
                    r"锥形瓶中待测液振荡时溅出几滴",
                ],
                [
                    r"Wet conical flask after water rinse",
                    r"Initial reading from below, final reading at eye level",
                    r"Splashed several drops of analyte out",
                ],
                r"未用标准液润洗导致标准液被稀释（消耗 $V_{\text{标}}$ 偏大），尖嘴悬液未入瓶却已计入读数（$V_{\text{标}}$ 偏大），均使 $c_{\text{待}}$ 偏高。",
                r"Diluted standard titrant and a hanging drop counted but not delivered both inflate $V_s$, overestimating $c_x$.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_titration_vol_dir_err",
            "hc_titration_indicator_err",
            "hc_volumetric_flask_err",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（列定标公式）：写出 $c_{\text{待}} = \frac{c_{\text{标}} V_{\text{标}}}{V_{\text{待}}}$，全部误差最终归结为 $V_{\text{标}}$ 偏大还是偏小。",
            r"第2步（判刻度走势）：滴定管 0 刻度在上方，俯视读数偏小、仰视读数偏大。",
            r"第3步（定误差方向）：一切使 $V_{\text{标}}$ 增大的操作（未用标准液润洗盛标准液的管、用待测液润洗锥形瓶、尖嘴气泡消失）均导致 $c_{\text{待}}$ 偏高。",
        ),
    )


def _hc_u07_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    contexts = [
        (
            "碳酸钠的第一级水解",
            "first stage of sodium carbonate hydrolysis",
            r"$\ce{ CO3^2- + H2O <=> HCO3- + OH- }$",
        ),
        (
            "硫化钠的第一级水解",
            "first stage of sodium sulfide hydrolysis",
            r"$\ce{ S^2- + H2O <=> HS- + OH- }$",
        ),
        (
            "碳酸氢钠中碳酸氢根的水解",
            "hydrolysis of bicarbonate in sodium bicarbonate",
            r"$\ce{ HCO3- + H2O <=> H2CO3 + OH- }$",
        ),
        (
            "氯化铵中铵根的水解",
            "hydrolysis of ammonium in ammonium chloride",
            r"$\ce{ NH4+ + H2O <=> NH3 * H2O + H+ }$",
        ),
        (
            "醋酸钠中醋酸根的水解",
            "hydrolysis of acetate in sodium acetate",
            r"$\ce{ CH3COO- + H2O <=> CH3COOH + OH- }$",
        ),
        (
            "氯化铁中铁离子的水解总过程",
            "overall hydrolysis of iron(III) in iron(III) chloride",
            r"$\ce{ Fe^3+ + 3H2O <=> Fe(OH)3 + 3H+ }$",
        ),
    ]
    i = rng.choice([3, 4, 5] if unseen else [0, 1, 2])
    subject, en, eq = contexts[i]
    others = [r[2] for j, r in enumerate(contexts) if j != i]
    return _question(
        (
            f"常温下，按教材的单盐微弱水解模型，表示稀溶液中{subject}的离子方程式是哪一条？",
            f"Using the textbook model for slight hydrolysis of a single salt in dilute solution, which equation describes the {en}?",
        ),
        [eq, *rng.sample(others, 3)],
        (
            f"题目指定的是{subject}，对应 {eq}。微弱水解用可逆符号，通常不标气体或沉淀箭头。多元弱酸根接受质子时要分步考虑。",
            f"The {en} is represented by {eq}. Use an equilibrium arrow for slight hydrolysis. Polyprotic species accept protons in stages.",
        ),
        ("hc_hydrolysis_eq_arrow_err", "hc_hydrolysis_ion_order", "hc_weak_electrolyte_split"),
        (
            "先找出发生水解的离子。",
            "弱酸根结合质子，弱碱阳离子水解通常使溶液显酸性。",
            "核对所问级次、原子数、电荷与可逆符号。",
        ),
    )


def _hc_u07_t07_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    cases = [
        (
            "配制氯化铁溶液时加入适量盐酸以防浑浊",
            "Adding some hydrochloric acid when preparing iron(III) chloride solution prevents cloudiness",
            0,
            "盐酸增加氢离子浓度，使铁离子的水解平衡逆向移动。",
            "The added acid suppresses hydrolysis of iron(III).",
        ),
        (
            "向沸水中滴入饱和氯化铁溶液至出现红褐色，制得胶体",
            "Adding saturated iron(III) chloride to boiling water produces a reddish brown sol",
            1,
            "稀释和加热有利于铁离子水解形成氢氧化铁胶粒。",
            "Dilution and heating favour formation of colloidal iron(III) hydroxide.",
        ),
        (
            "用热纯碱溶液清洗油脂",
            "Washing greasy surfaces with warm sodium carbonate solution",
            2,
            "碳酸根水解使溶液显碱性，碱性条件和加热有利于油脂水解。",
            "Carbonate hydrolysis supplies hydroxide. Warm alkaline solution assists ester hydrolysis.",
        ),
        (
            "明矾能使水中悬浮物聚集沉降",
            "Alum promotes flocculation of suspended particles",
            1,
            "铝离子水解生成氢氧化铝胶体，能吸附水中的悬浮杂质。",
            "Colloidal aluminium hydroxide formed by hydrolysis adsorbs suspended particles.",
        ),
        (
            "硫酸铝溶液与碳酸氢钠溶液混合时既有气体又有沉淀生成",
            "A mixture of aluminium sulfate and sodium bicarbonate solutions produces both gas and a precipitate",
            3,
            r"两种离子的水解相互促进，总反应为 $\ce{ Al^3+ + 3HCO3- -> Al(OH)3↓ + 3CO2 }\uparrow$。",
            "The ions promote each other's hydrolysis, giving aluminium hydroxide and carbon dioxide.",
        ),
        (
            "酸性氯化镁溶液中加适量氧化镁，控制 pH 除去铁离子",
            "Adding magnesium oxide to acidic magnesium chloride solution removes iron(III) at controlled pH",
            4,
            "氧化镁消耗氢离子，控制 pH 使铁离子沉淀而镁离子保留，过滤除去沉淀。",
            "Magnesium oxide consumes acid. At a suitable pH, iron(III) precipitates while magnesium remains in solution.",
        ),
    ]
    z, e, ans, why, reason = rng.choice(cases[3:] if unseen else cases[:3])
    methods = [
        ("加酸抑制金属离子水解", "Acid suppresses metal ion hydrolysis"),
        (
            "水解生成胶体并保持分散或吸附悬浮物",
            "Hydrolysis forms a dispersed sol or adsorbs suspended particles",
        ),
        (
            "利用弱酸根水解提供的碱性分解油脂",
            "Hydrolysis of an anion gives an alkaline degreasing solution",
        ),
        ("两种离子相互促进水解，放出气体", "Mutually promoted hydrolysis with gas release"),
        ("消耗酸，控制不同离子的沉淀顺序", "Consume acid to control selective precipitation"),
    ]
    return _question(
        (
            f"盐类水解能解释许多现象。{z}，直接利用了哪一条原理？",
            f"{e}. Which application of salt hydrolysis accounts for this?",
        ),
        [methods[ans], *rng.sample([v for i, v in enumerate(methods) if i != ans], 3)],
        (why, reason),
        ("hc_hydrolysis_ion_order", "hc_ksp_step_precip_err", "hc_hydrolysis_eq_arrow_err"),
        (
            "找出盐中能发生水解的离子。",
            "判断题中操作改变了哪一种微粒的浓度。",
            "把平衡移动方向与浑浊、放气或酸碱性等实际现象联系起来。",
        ),
    )


def _hc_u07_t08_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 物料守恒与质子守恒标准构建
    pool = (
        [
            (
                r"在 $0.1\text{ mol/L Na}_2\text{CO}_3$ 溶液中，依据物料守恒与质子守恒推导，下列守恒式完全正确的是：",
                r"In $0.1\text{ mol/L Na}_2\text{CO}_3$ solution, which material balance or proton balance equation is exact?",
                r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + 2c(\text{H}_2\text{CO}_3)$",
                r"Proton balance: $[\text{OH}^-] = [\text{H}^+] + [\text{HCO}_3^-] + 2[\text{H}_2\text{CO}_3]$",
                [
                    r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$",
                    r"物料守恒：$2c(\text{Na}^+) = c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$",
                    r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$",
                ],
                [
                    r"Proton balance: $c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$",
                    r"Material balance: $2c(\text{Na}^+) = c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$",
                    r"Charge balance: $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$",
                ],
                r"$\text{Na}_2\text{CO}_3$ 电荷守恒 $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + 2c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$，物料守恒 $c(\text{Na}^+) = 2[c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)]$，两式消去 $c(\text{Na}^+)$ 即得质子守恒 $c(\text{OH}^-) = c(\text{H}^+) + c(\text{HCO}_3^-) + 2c(\text{H}_2\text{CO}_3)$。",
                r"Eliminating $[\text{Na}^+]$ between charge and material balances gives $[\text{OH}^-] = [\text{H}^+] + [\text{HCO}_3^-] + 2[\text{H}_2\text{CO}_3]$.",
            ),
            (
                r"在 $0.1\text{ mol/L CH}_3\text{COONa}$ 溶液中，通过电荷守恒消元构造物料守恒与质子守恒，下列关系式正确的是：",
                r"In $0.1\text{ mol/L CH}_3\text{COONa}$ solution, which material or proton balance relation is exact?",
                r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{CH}_3\text{COOH})$；物料守恒：$c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$",
                r"Proton balance: $[\text{OH}^-] = [\text{H}^+] + [\text{CH}_3\text{COOH}]$; Material: $[\text{Na}^+] = [\text{CH}_3\text{COO}^-] + [\text{CH}_3\text{COOH}]$",
                [
                    r"质子守恒：$c(\text{OH}^-) + c(\text{CH}_3\text{COOH}) = c(\text{H}^+)$",
                    r"物料守恒：$c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) = 0.1\text{ mol/L}$",
                    r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CH}_3\text{COOH})$",
                ],
                [
                    r"Proton balance: $c(\text{OH}^-) + c(\text{CH}_3\text{COOH}) = c(\text{H}^+)$",
                    r"Material balance: $c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) = 0.1\text{ mol/L}$",
                    r"Charge balance: $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CH}_3\text{COOH})$",
                ],
                r"由电荷守恒 $c(\text{Na}^+)+c(\text{H}^+)=c(\text{OH}^-)+c(\text{CH}_3\text{COO}^-)$ 与物料守恒 $c(\text{Na}^+)=c(\text{CH}_3\text{COO}^-)+c(\text{CH}_3\text{COOH})$ 联立相减即得 $c(\text{OH}^-)=c(\text{H}^+)+c(\text{CH}_3\text{COOH})$。",
                r"Substituting $[\text{Na}^+] = [\text{CH}_3\text{COO}^-] + [\text{CH}_3\text{COOH}]$ into charge balance gives $[\text{OH}^-] = [\text{H}^+] + [\text{CH}_3\text{COOH}]$.",
            ),
            (
                r"在 $0.1\text{ mol/L Na}_2\text{S}$ 溶液中，应用物料守恒与质子守恒推导出的严格等式是：",
                r"In $0.1\text{ mol/L Na}_2\text{S}$ solution, which material or proton balance identity is strictly true?",
                r"物料守恒：$c(\text{Na}^+) = 2[c(\text{S}^{2-}) + c(\text{HS}^-) + c(\text{H}_2\text{S})]$；质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HS}^-) + 2c(\text{H}_2\text{S})$",
                r"Material: $[\text{Na}^+]=2([\text{S}^{2-}]+[\text{HS}^-]+[\text{H}_2\text{S}])$; Proton: $[\text{OH}^-]=[\text{H}^+]+[\text{HS}^-]+2[\text{H}_2\text{S}]$",
                [
                    r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{HS}^-) + c(\text{H}_2\text{S})$",
                    r"物料守恒：$2c(\text{Na}^+) = c(\text{S}^{2-}) + c(\text{HS}^-) + c(\text{H}_2\text{S})$",
                    r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{S}^{2-}) + c(\text{HS}^-)$",
                ],
                [
                    r"Proton balance: $c(\text{OH}^-) = c(\text{H}^+) + c(\text{HS}^-) + c(\text{H}_2\text{S})$",
                    r"Material balance: $2c(\text{Na}^+) = c(\text{S}^{2-}) + c(\text{HS}^-) + c(\text{H}_2\text{S})$",
                    r"Charge balance: $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{S}^{2-}) + c(\text{HS}^-)$",
                ],
                r"每个 $\text{S}^{2-}$ 结合两个来自水的质子才能变为 $\text{H}_2\text{S}$，且 $\text{Na}$ 与总硫原子比为 $2:1$，故消去 $c(\text{Na}^+)$ 得质子守恒中 $\text{H}_2\text{S}$ 系数必为 $2$。",
                r"Each $\text{H}_2\text{S}$ gained 2 protons from water, giving factor 2 in proton balance and 2:1 Na:S in material balance.",
            ),
        ]
        if not unseen
        else [
            (
                r"在 $0.1\text{ mol/L NaHCO}_3$ 溶液中，由电荷守恒消去 $\text{Na}^+$ 推导物料守恒与质子守恒，下列表达式正确的是：",
                r"In $0.1\text{ mol/L NaHCO}_3$, which material balance or proton balance is correct?",
                r"质子守恒：$c(\text{H}^+) + c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$",
                r"Proton balance: $[\text{H}^+] + [\text{H}_2\text{CO}_3] = [\text{OH}^-] + [\text{CO}_3^{2-}]$",
                [
                    r"质子守恒：$c(\text{H}^+) + 2c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$",
                    r"物料守恒：$c(\text{Na}^+) = 2[c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)]$",
                    r"质子守恒：$c(\text{H}^+) + c(\text{Na}^+) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$",
                ],
                [
                    r"Proton balance: $c(\text{H}^+) + 2c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$",
                    r"Material balance: $c(\text{Na}^+) = 2[c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)]$",
                    r"Proton balance: $c(\text{H}^+) + c(\text{Na}^+) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$",
                ],
                r"$\text{NaHCO}_3$ 中电荷守恒 $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + 2c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-)$，物料守恒 $c(\text{Na}^+) = c(\text{CO}_3^{2-}) + c(\text{HCO}_3^-) + c(\text{H}_2\text{CO}_3)$，相减消元得 $c(\text{H}^+) + c(\text{H}_2\text{CO}_3) = c(\text{OH}^-) + c(\text{CO}_3^{2-})$。",
                r"Subtracting material balance from charge balance yields $[\text{H}^+] + [\text{H}_2\text{CO}_3] = [\text{OH}^-] + [\text{CO}_3^{2-}]$.",
            ),
            (
                r"在 $0.1\text{ mol/L NH}_4\text{Cl}$ 溶液中，通过消去旁观离子 $\text{Cl}^-$ 构建物料守恒与质子守恒，下列等式完全正确的是：",
                r"In $0.1\text{ mol/L NH}_4\text{Cl}$ solution, eliminating $\text{Cl}^-$, which material and proton balance equation holds?",
                r"物料守恒：$c(\text{Cl}^-) = c(\text{NH}_4^+) + c(\text{NH}_3\cdot\text{H}_2\text{O})$；质子守恒：$c(\text{H}^+) = c(\text{OH}^-) + c(\text{NH}_3\cdot\text{H}_2\text{O})$",
                r"Material: $[\text{Cl}^-]=[\text{NH}_4^+]+[\text{NH}_3\cdot\text{H}_2\text{O}]$; Proton: $[\text{H}^+]=[\text{OH}^-]+[\text{NH}_3\cdot\text{H}_2\text{O}]$",
                [
                    r"质子守恒：$c(\text{OH}^-) = c(\text{H}^+) + c(\text{NH}_3\cdot\text{H}_2\text{O})$",
                    r"物料守恒：$c(\text{Cl}^-) = c(\text{NH}_4^+) = 0.1\text{ mol/L}$",
                    r"电荷守恒：$c(\text{H}^+) + c(\text{NH}_4^+) = c(\text{OH}^-) + 2c(\text{Cl}^-)$",
                ],
                [
                    r"Proton balance: $c(\text{OH}^-) = c(\text{H}^+) + c(\text{NH}_3\cdot\text{H}_2\text{O})$",
                    r"Material balance: $c(\text{Cl}^-) = c(\text{NH}_4^+) = 0.1\text{ mol/L}$",
                    r"Charge balance: $c(\text{H}^+) + c(\text{NH}_4^+) = c(\text{OH}^-) + 2c(\text{Cl}^-)$",
                ],
                r"将 $c(\text{Cl}^-)=c(\text{NH}_4^+)+c(\text{NH}_3\cdot\text{H}_2\text{O})$ 代入电荷守恒 $c(\text{NH}_4^+)+c(\text{H}^+)=c(\text{OH}^-)+c(\text{Cl}^-)$，消去 $\text{NH}_4^+$ 即得 $c(\text{H}^+)=c(\text{OH}^-)+c(\text{NH}_3\cdot\text{H}_2\text{O})$。",
                r"Substituting $[\text{Cl}^-]$ into charge balance cancels $[\text{NH}_4^+]$, yielding $[\text{H}^+] = [\text{OH}^-] + [\text{NH}_3\cdot\text{H}_2\text{O}]$.",
            ),
            (
                r"在等物质的量混合的 $\text{CH}_3\text{COOH}$ 与 $\text{CH}_3\text{COONa}$ 缓冲溶液中（混合后两者的分析浓度各为 $0.1\text{ mol/L}$），物料守恒与质子守恒联合关系正确的是：",
                r"In an equimolar ($0.1\text{ M}$ each) $\text{CH}_3\text{COOH} + \text{CH}_3\text{COONa}$ buffer, which material and proton balance equation is exact?",
                r"物料守恒：$2c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$；结合电荷守恒得 $c(\text{CH}_3\text{COO}^-) - c(\text{CH}_3\text{COOH}) = 2[c(\text{H}^+) - c(\text{OH}^-)]$",
                r"Material: $2[\text{Na}^+]=[\text{CH}_3\text{COO}^-]+[\text{CH}_3\text{COOH}]$; combined: $[\text{CH}_3\text{COO}^-]-[\text{CH}_3\text{COOH}]=2([\text{H}^+]-[\text{OH}^-])$",
                [
                    r"物料守恒：$c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$",
                    r"电荷守恒：$c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$",
                    r"混合液中 $c(\text{CH}_3\text{COO}^-) + c(\text{OH}^-) = c(\text{CH}_3\text{COOH}) + c(\text{H}^+)$",
                ],
                [
                    r"Material balance: $c(\text{Na}^+) = c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$",
                    r"Charge balance: $c(\text{Na}^+) + c(\text{H}^+) = c(\text{OH}^-) + c(\text{CH}_3\text{COO}^-) + c(\text{CH}_3\text{COOH})$",
                    r"In the mixture, $c(\text{CH}_3\text{COO}^-) + c(\text{OH}^-) = c(\text{CH}_3\text{COOH}) + c(\text{H}^+)$",
                ],
                r"等物质的量混合后，总乙酸基团浓度是 $\text{Na}^+$ 的 2 倍（$2c(\text{Na}^+)=c(\text{CH}_3\text{COO}^-)+c(\text{CH}_3\text{COOH})$），将电荷守恒式两边同乘 2 后消去 $\text{Na}^+$ 即得精准关系式。",
                r"With equal moles of acid and salt, total acetate is $2[\text{Na}^+]$; substituting into charge balance cancels $[\text{Na}^+]$.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_material_proton_bal_err",
            "hc_hydrolysis_ion_order",
            "hc_charge_not_balanced",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（先写电荷守恒）：所有阳离子电荷浓度的和 $=$ 所有阴离子电荷浓度的和（高价离子乘电荷数）。",
            r"第2步（再写物料守恒）：找出盐中阳离子与酸根总碳/硫/氮元素的原子比，写出原始物料比例式。",
            r"第3步（消去旁观离子）：将电荷守恒与物料守恒联立消去不参与水解的旁观离子（如 $\text{Na}^+$），直接得到质子守恒。",
        ),
    )


def _hc_u07_t09_s3(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 滴定双对数曲线（lg(c(A-)/c(HA))-pH 或 -lg c-pH）斜率截距定量解析与守恒检验
    if not unseen:
        pka = rng.choice([3.75, 4.75, 5.0])
        s_zh = rf"$25^\circ\text{{C}}$ 下向一元弱酸 $\text{{HA}}$（$\text{{p}}K_a = {pka}$）溶液中滴加 $\text{{NaOH}}$，测定混合液的 $\lg\frac{{c(\text{{A}}^-)}}{{c(\text{{HA}})}}$ 随 $\text{{pH}}$ 变化的滴定双对数曲线。关于该曲线斜率截距定量解析，正确的是："
        s_en = rf"Titrating monoprotic weak acid $\text{{HA}}$ ($\text{{p}}K_a={pka}$) with $\text{{NaOH}}$, analyze the log-ratio curve $\lg([\text{{A}}^-]/[\text{{HA}}])$ vs $\text{{pH}}$:"
        c_zh, c_en = (
            rf"曲线斜率为 $1$，当纵坐标 $\lg\frac{{c(\text{{A}}^-)}}{{c(\text{{HA}})}} = 0$ 时横坐标 $\text{{pH}} = {pka}$",
            rf"Slope is $1$, and when $\lg([\text{{A}}^-]/[\text{{HA}}])=0$, $\text{{pH}} = {pka}$",
        )
        d_zh = [
            rf"曲线斜率为 $-1$，纵坐标为 $0$ 时 $\text{{pH}} = {round(14 - pka, 2)}$",
            rf"当 $\text{{pH}} = {round(pka + 1, 2)}$ 时，溶液中 $c(\text{{HA}}) = 10c(\text{{A}}^-)$",
            r"随着 $\text{NaOH}$ 不断滴入，弱酸电离常数 $K_a$ 沿直线同步增大",
        ]
        d_en = [
            rf"Slope $-1$, intercept at $\text{{pH}}={round(14 - pka, 2)}$",
            rf"At $\text{{pH}}={round(pka + 1, 2)}$, $[\text{{HA}}]=10[\text{{A}}^-]$",
            r"$K_a$ increases along the line",
        ]
        ex_zh = rf"由 $K_a = \frac{{c(\text{{H}}^+)c(\text{{A}}^-)}}{{c(\text{{HA}})}}$ 两边取负对数得 $\lg\frac{{c(\text{{A}}^-)}}{{c(\text{{HA}})}} = \text{{pH}} - \text{{p}}K_a$，斜率为 $+1$，且 $\lg = 0$（即 $c(\text{{A}}^-)=c(\text{{HA}})$）时 $\text{{pH}}=\text{{p}}K_a={pka}$。"
        ex_en = rf"Henderson-Hasselbalch gives $\lg([\text{{A}}^-]/[\text{{HA}}]) = \text{{pH}} - \text{{p}}K_a$, so slope is $1$ and zero-crossing equals $\text{{p}}K_a={pka}$."
    else:
        pka1, pka2 = rng.choice([(2.0, 6.0), (1.9, 6.2), (4.2, 6.4)])
        ph_mid = round((pka1 + pka2) / 2, 2)
        s_zh = rf"$25^\circ\text{{C}}$ 时向二元弱酸 $\text{{H}}_2\text{{A}}$ 中滴加 $\text{{NaOH}}$，绘制 $-\lg\frac{{c(\text{{H}}_2\text{{A}})}}{{c(\text{{HA}}^-)}}$ 与 $-\lg\frac{{c(\text{{HA}}^-)}}{{c(\text{{A}}^{{2-}})}}$ 随 $\text{{pH}}$ 变化的曲线，已知两条直线分别在 $\text{{pH}}={pka1}$ 与 $\text{{pH}}={pka2}$ 处纵坐标为 $0$，则该酸的 $K_{{a1}}$、$K_{{a2}}$ 及 $\text{{NaHA}}$ 溶液酸碱性为："
        s_en = rf"For diprotic $\text{{H}}_2\text{{A}}$, $-\lg([\text{{H}}_2\text{{A}}]/[\text{{HA}}^-])$ and $-\lg([\text{{HA}}^-]/[\text{{A}}^{{2-}}])$ cross zero at $\text{{pH}}={pka1}$ and ${pka2}$. Find $K_{{a1}}, K_{{a2}}$ and acidity of $\text{{NaHA}}$:"
        c_zh, c_en = (
            rf"$K_{{a1}}=10^{{-{pka1}}}$、$K_{{a2}}=10^{{-{pka2}}}$；$\text{{NaHA}}$ 溶液显酸性",
            rf"$K_{{a1}}=10^{{-{pka1}}}, K_{{a2}}=10^{{-{pka2}}}$; $\text{{NaHA}}$ solution is acidic",
        )
        d_zh = [
            rf"$K_{{a1}}=10^{{-{pka2}}}$、$K_{{a2}}=10^{{-{pka1}}}$",
            rf"$K_{{a1}}=10^{{-{pka1}}}$、$K_{{a2}}=10^{{-{pka2}}}$；$\text{{NaHA}}$ 溶液显碱性",
            rf"交点 $\text{{pH}}={ph_mid}$ 时溶液中 $c(\text{{H}}_2\text{{A}}) = c(\text{{A}}^{{2-}})$ 且呈中性",
        ]
        d_en = [
            r"Swaps $K_{a1}$ and $K_{a2}$",
            r"$\text{NaHA}$ is basic",
            rf"Neutral at $\text{{pH}}={ph_mid}$",
        ]
        ex_zh = rf"由 $-\lg\frac{{c(\text{{H}}_2\text{{A}})}}{{c(\text{{HA}}^-)}}=\text{{pH}}-\text{{p}}K_{{a1}}$ 知 $\text{{p}}K_{{a1}}={pka1}$、$\text{{p}}K_{{a2}}={pka2}$；对于 $\text{{NaHA}}$，$K_{{a2}}=10^{{-{pka2}}} > K_h = \frac{{K_w}}{{K_{{a1}}}}=10^{{-{round(14 - pka1, 1)}}}$，电离占主导故显酸性。"
        ex_en = rf"Zero crossings give $\text{{p}}K_{{a1}}={pka1}$ and $\text{{p}}K_{{a2}}={pka2}$; $K_{{a2}} > K_w/K_{{a1}}$ makes $\text{{NaHA}}$ acidic."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_delta_ph_pka_read_err",
            "hc_material_proton_bal_err",
            "hc_weak_elec_dilute_ka",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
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
            (
                r"某温度下，难溶电解质 $\text{AgCl}$ 的 $K_{sp}=1.8\times 10^{-10}$，$\text{Ag}_2\text{CrO}_4$ 的 $K_{sp}=1.1\times 10^{-12}$。关于二者溶解度换算比较及饱和溶液中 $c(\text{Ag}^+)$ 大小，正确的是：",
                r"Given $K_{sp}(\text{AgCl})=1.8\times 10^{-10}$ and $K_{sp}(\text{Ag}_2\text{CrO}_4)=1.1\times 10^{-12}$, compare their molar solubilities and $[\text{Ag}^+]$:",
                r"二者属于不同化学计量型，不能直接用 $K_{sp}$ 大小比较溶解度，实际溶解度 $s(\text{Ag}_2\text{CrO}_4) > s(\text{AgCl})$",
                r"Different stoichiometry types cannot compare $K_{sp}$ directly; actual solubility $s(\text{Ag}_2\text{CrO}_4) > s(\text{AgCl})$",
                [
                    r"因 $K_{sp}(\text{Ag}_2\text{CrO}_4) < K_{sp}(\text{AgCl})$，故溶解度 $s(\text{Ag}_2\text{CrO}_4) < s(\text{AgCl})$",
                    r"$\text{Ag}_2\text{CrO}_4$ 饱和溶液溶解度公式为 $s = \sqrt{K_{sp}}$",
                    r"向 $\text{AgCl}$ 浊液中滴加少量 $\text{Na}_2\text{CrO}_4$ 无法发生沉淀转化",
                ],
                [
                    r"Smaller $K_{sp}$ means smaller solubility",
                    r"$s(\text{Ag}_2\text{CrO}_4) = \sqrt{K_{sp}}$",
                    r"Cannot convert $\text{AgCl}$ precipitate",
                ],
                r"$\text{AgCl}$ 为 $AB$ 型：$s_1 = \sqrt{K_{sp}} \approx 1.3\times 10^{-5}\text{ mol/L}$；$\text{Ag}_2\text{CrO}_4$ 为 $A_2B$ 型：$K_{sp}=4s_2^3 \Rightarrow s_2=\sqrt[3]{K_{sp}/4}\approx 6.5\times 10^{-5}\text{ mol/L} > s_1$。",
                r"$s(\text{AgCl})=\sqrt{1.8\times 10^{-10}}\approx 1.3\times 10^{-5}$ vs $s(\text{Ag}_2\text{CrO}_4)=(1.1\times 10^{-12}/4)^{1/3}\approx 6.5\times 10^{-5}\text{ M}$.",
            ),
            (
                r"某温度下，难溶电解质 $\text{BaSO}_4$（$AB$ 型）的 $K_{sp}=1.1\times 10^{-10}$，$\text{CaF}_2$（$AB_2$ 型）的 $K_{sp}=3.2\times 10^{-11}$。关于二者溶解度换算比较正确的是：",
                r"Given $K_{sp}(\text{BaSO}_4)=1.1\times 10^{-10}$ ($AB$) and $K_{sp}(\text{CaF}_2)=3.2\times 10^{-11}$ ($AB_2$), compare their molar solubilities:",
                r"两物质类型不同需分别换算：$s(\text{BaSO}_4)=\sqrt{K_{sp}}\approx 1.05\times 10^{-5}\text{ mol/L} < s(\text{CaF}_2)=\sqrt[3]{K_{sp}/4}=2.0\times 10^{-4}\text{ mol/L}$",
                r"Convert separately: $s(\text{BaSO}_4)=\sqrt{K_{sp}}\approx 1.05\times 10^{-5}\text{ M} < s(\text{CaF}_2)=(K_{sp}/4)^{1/3}=2.0\times 10^{-4}\text{ M}$",
                [
                    r"因为 $K_{sp}(\text{BaSO}_4) > K_{sp}(\text{CaF}_2)$，所以溶解度 $s(\text{BaSO}_4) > s(\text{CaF}_2)$",
                    r"$\text{CaF}_2$ 饱和溶液溶解度应按 $s = \sqrt[3]{K_{sp}}$ 计算",
                    r"$\text{BaSO}_4$ 与 $\text{CaF}_2$ 属于同类型沉淀，可以直接比较 $K_{sp}$",
                ],
                [
                    r"Larger $K_{sp}$ directly guarantees $s(\text{BaSO}_4) > s(\text{CaF}_2)$",
                    r"$s(\text{CaF}_2) = (K_{sp})^{1/3}$",
                    r"Both belong to the same stoichiometric type",
                ],
                r"$AB$ 型用 $s=\sqrt{K_{sp}}$，$AB_2$ 型用 $K_{sp}=4s^3$ 换算得 $s(\text{CaF}_2)=2.0\times 10^{-4}\text{ mol/L}$，远大于 $s(\text{BaSO}_4)$。",
                r"Converting by type ($s=\sqrt{K_{sp}}$ vs $K_{sp}=4s^3$) reveals $\text{CaF}_2$ is more soluble despite smaller $K_{sp}$.",
            ),
            (
                r"已知 $25^\circ\text{C}$ 下 $\text{AgCl}$、$\text{AgBr}$、$\text{AgI}$ 的 $K_{sp}$ 依次为 $1.8\times 10^{-10}$、$5.4\times 10^{-13}$、$8.5\times 10^{-17}$。关于同类型沉淀溶解度比较及转化判断正确的是：",
                r"Given $K_{sp}(\text{AgCl})=1.8\times 10^{-10}$, $K_{sp}(\text{AgBr})=5.4\times 10^{-13}$, $K_{sp}(\text{AgI})=8.5\times 10^{-17}$, which statement on same-type solubility is true?",
                r"三者同为 $AB$ 型（$s=\sqrt{K_{sp}}$），可直接由 $K_{sp}$ 得溶解度 $s(\text{AgCl}) > s(\text{AgBr}) > s(\text{AgI})$，故 $\text{AgCl}$ 浊液加 $\text{KI}$ 可转化为黄色 $\text{AgI}$",
                r"All three are $AB$ type ($s=\sqrt{K_{sp}}$), so $s(\text{AgCl}) > s(\text{AgBr}) > s(\text{AgI})$ and $\text{AgCl}$ converts to $\text{AgI}$ with $\text{KI}$",
                [
                    r"卤化银溶解度与 $K_{sp}$ 无关，实际顺序为 $s(\text{AgI}) > s(\text{AgBr}) > s(\text{AgCl})$",
                    r"三者的饱和溶解度必须按 $K_{sp}=4s^3$ 换算",
                    r"用浓氨水可使 $\text{AgI}$ 沉淀比 $\text{AgCl}$ 更容易溶解",
                ],
                [
                    r"Solubility order is $\text{AgI} > \text{AgBr} > \text{AgCl}$",
                    r"Use $K_{sp}=4s^3$ for silver halides",
                    r"$\text{AgI}$ dissolves more easily in ammonia than $\text{AgCl}$",
                ],
                r"同属于 $AB$ 型的沉淀均适用 $s=\sqrt{K_{sp}}$，$K_{sp}$ 越小溶解度越小，且溶解度小的沉淀更容易由较大者转化生成。",
                r"Same-type $AB$ precipitates obey $s=\sqrt{K_{sp}}$, so smaller $K_{sp}$ directly implies lower solubility.",
            ),
        ]
        s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    else:
        form, ksp_str, ans_str, wrong_sqrt, wrong_no4, wrong_half, s3_str = rng.choice(
            [
                (
                    r"\mathrm{MX}_2",
                    r"3.2\times 10^{-11}",
                    r"2.0\times 10^{-4}",
                    r"5.66\times 10^{-6}",
                    r"3.17\times 10^{-4}",
                    r"1.6\times 10^{-5}",
                    r"8.0\times 10^{-12}",
                ),
                (
                    r"\mathrm{NX}_2",
                    r"4.0\times 10^{-12}",
                    r"1.0\times 10^{-4}",
                    r"2.0\times 10^{-6}",
                    r"1.59\times 10^{-4}",
                    r"2.0\times 10^{-4}",
                    r"1.0\times 10^{-12}",
                ),
                (
                    r"\mathrm{PX}_2",
                    r"1.08\times 10^{-10}",
                    r"3.0\times 10^{-4}",
                    r"1.04\times 10^{-5}",
                    r"4.76\times 10^{-4}",
                    r"2.7\times 10^{-5}",
                    r"2.7\times 10^{-11}",
                ),
            ]
        )
        s_zh = rf"已知某温度下假想难溶盐 ${form}$ 的溶度积 $K_{{sp}} = {ksp_str}$。忽略副反应，求该盐在纯水中的摩尔溶解度 $s$ 为："
        s_en = rf"For a hypothetical salt with $K_{{sp}}({form}) = {ksp_str}$, neglect side reactions and calculate the molar solubility in pure water $s$ of ${form}$:"
        c_zh, c_en = rf"${ans_str}\text{{ mol/L}}$", rf"${ans_str}\text{{ mol/L}}$"
        d_zh = [
            rf"${wrong_sqrt}\text{{ mol/L}}$",
            rf"${wrong_no4}\text{{ mol/L}}$",
            rf"${wrong_half}\text{{ mol/L}}$",
        ]
        d_en = [
            rf"${wrong_sqrt}\text{{ mol/L}}$",
            rf"${wrong_no4}\text{{ mol/L}}$",
            rf"${wrong_half}\text{{ mol/L}}$",
        ]
        ex_zh = rf"${form}$ 属于 $AB_2$ 型：$K_{{sp}} = s(2s)^2 = 4s^3 = {ksp_str}$，故 $s^3 = {s3_str}$，解得 $s = {ans_str}\text{{ mol/L}}$。"
        ex_en = (
            rf"$K_{{sp}} = s(2s)^2 = 4s^3 = {ksp_str} \Rightarrow s = {ans_str}\text{{ mol/L}}$."
        )
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_ksp_precip_conv_err", "hc_eq_solid_in_k_expr", "hc_ksp_step_precip_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（写溶度积式）：按盐中阴、阳离子的计量数 $n$ 和 $m$，在纯水中忽略副反应，列出 $K_{sp}=c^m(\text{A}^{n+})c^n(\text{B}^{m-})$。",
            r"第2步（代溶解度 s）：设饱和溶解度为 $s$，将 $c(\text{A}) = ms$、$c(\text{B}) = ns$ 代入，得 $AB$ 型 $K_{sp}=s^2$，$AB_2/A_2B$ 型 $K_{sp}=4s^3$。",
            r"第3步（严格作比较）：同类型才可直接用 $K_{sp}$ 比较溶解度；不同类型必须先换算为 $s$ 再比较。",
        ),
    )


def _hc_u08_t01_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    cells = [
        ("Zn", "Cu", "ZnSO4", "CuSO4", r"$\ce{ Zn + Cu^2+ -> Zn^2+ + Cu }$"),
        ("Cu", "Ag", "Cu(NO3)2", "AgNO3", r"$\ce{ Cu + 2Ag+ -> Cu^2+ + 2Ag }$"),
        ("Fe", "Cu", "FeSO4", "CuSO4", r"$\ce{ Fe + Cu^2+ -> Fe^2+ + Cu }$"),
        ("Fe", "Pt", "FeCl2", "FeCl3", r"$\ce{ Fe + 2Fe^3+ -> 3Fe^2+ }$"),
        ("Cu", "Pt", "CuSO4", "FeCl3", r"$\ce{ Cu + 2Fe^3+ -> Cu^2+ + 2Fe^2+ }$"),
        ("Zn", "Ag", "Zn(NO3)2", "AgNO3", r"$\ce{ Zn + 2Ag+ -> Zn^2+ + 2Ag }$"),
    ]
    an, ca, left, right, eq = rng.choice(cells[3:] if unseen else cells[:3])
    ion = r"$\ce{NO3-}$" if unseen else r"$\ce{K+}$"
    target = an if unseen else ca
    other = ca if unseen else an
    setup = rf"$\ce{{ {an} }}$ / $\ce{{ {left} }}$, $\ce{{ {ca} }}$ / $\ce{{ {right} }}$"
    options = [(an, target), (ca, target), (an, other), (ca, other)]
    return _question(
        (
            f"硝酸钾盐桥连通两半池（电极 / 溶液）{setup}。双液原电池总反应为 {eq}。外电路电子从哪一极流出，盐桥中的 {ion} 向哪一极所在半池迁移？",
            f"A potassium nitrate bridge connects two half-cells (electrode / solution) {setup}. For {eq}, identify the electrode releasing electrons and the half-cell toward which {ion} migrates, in order.",
        ),
        [rf"$\ce{{ {a} }},\ \ce{{ {b} }}$" for a, b in options],
        (
            f"分池减少反应物直接接触。负极 {an} 氧化，电子经外电路到正极 {ca}。盐桥靠离子迁移维持电中性，阴离子移向负极池，阳离子移向正极池。",
            f"Separation limits direct reaction. Electrons flow from {an} to {ca} through the wire. Bridge anions enter the anode compartment and cations enter the cathode compartment to maintain electroneutrality.",
        ),
        ("hc_electrochem_pole_swap", "hc_salt_bridge_dir_err", "hc_electron_in_solution_err"),
        (
            "辨认被氧化的金属，确定负极。",
            "电子从负极沿导线流向正极。",
            "看两池溶液电荷的变化趋势，用盐桥离子的迁移补偿。",
        ),
    )


def _hc_u08_t01_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    cases = [
        (r"$\ce{ Cu + 2Fe^3+ -> Cu^2+ + 2Fe^2+ }$", True, r"$\ce{ Fe^3+ + e- -> Fe^2+ }$", 1),
        (r"$\ce{ Zn + 2Ag+ -> Zn^2+ + 2Ag }$", False, r"$\ce{ Zn -> Zn^2+ + 2e- }$", 2),
        (
            r"$\ce{ Cu + 2NO3- + 4H+ -> Cu^2+ + 2H2O + 2NO2 }\uparrow$",
            True,
            r"$\ce{ NO3- + 2H+ + e- -> H2O + NO2 }\uparrow$",
            1,
        ),
        (
            r"$\ce{ 2Al + 2OH- + 6H2O -> 2[Al(OH)4]- + 3H2 }\uparrow$",
            False,
            r"$\ce{ Al + 4OH- -> [Al(OH)4]- + 3e- }$",
            3,
        ),
        (
            r"$\ce{ 2MnO4- + 5H2O2 + 6H+ -> 2Mn^2+ + 8H2O + 5O2 }\uparrow$",
            True,
            r"$\ce{ MnO4- + 8H+ + 5e- -> Mn^2+ + 4H2O }$",
            5,
        ),
        (r"$\ce{ 2I- + H2O2 + 2H+ -> I2 + 2H2O }$", True, r"$\ce{ H2O2 + 2H+ + 2e- -> 2H2O }$", 2),
    ]
    net, positive, half, e = rng.choice(cases[3:] if unseen else cases[:3])
    pole, name = ("正极", "positive electrode") if positive else ("负极", "negative electrode")
    change, action = ("得", "consumes") if positive else ("失", "releases")
    wrong = [r[2] for r in cases if r[2] != half]
    return _question(
        (
            f"根据原电池总反应 {net} 拆写半反应。下列哪一条对应{pole}？",
            f"For a galvanic cell with net reaction {net}, which half-reaction occurs at the {name}?",
        ),
        [half, *rng.sample(wrong, 3)],
        (
            f"{pole}发生{change}电子的反应。按最简整数系数配平得 {half}，该半反应{change} {e} 个电子。",
            f"The {name} {action} {e} electron(s) in the balanced half-reaction {half}.",
        ),
        ("hc_redox_medium_pad_err", "hc_electrochem_pole_swap", "hc_redox_e_not_balanced"),
        (
            "从总反应中找出升价和降价的元素。",
            "负极失电子，正极得电子。选出题目所问的反应物与产物。",
            "根据介质补氢、氧，再用电子配平电荷，检查两极相加能否还原总反应。",
        ),
    )


def _hc_u08_t03_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Both half-reactions are charge balanced in the specified medium.
    media = [
        (
            "氢氧化钾溶液",
            "aqueous KOH",
            r"$\ce{OH-}$",
            r"$\ce{ H2 + 2OH- -> 2H2O + 2e- }$",
            r"$\ce{ O2 + 2H2O + 4e- -> 4OH- }$",
        ),
        (
            "稀硫酸",
            "dilute sulfuric acid",
            r"$\ce{H+}$",
            r"$\ce{ H2 -> 2H+ + 2e- }$",
            r"$\ce{ O2 + 4H+ + 4e- -> 2H2O }$",
        ),
        (
            "传导氧离子的固体氧化物",
            "oxide-ion conducting solid",
            r"$\ce{O^2-}$",
            r"$\ce{ H2 + O^2- -> H2O + 2e- }$",
            r"$\ce{ O2 + 4e- -> 2O^2- }$",
        ),
        (
            "熔融碳酸盐",
            "molten carbonate",
            r"$\ce{CO3^2-}$",
            r"$\ce{ H2 + CO3^2- -> H2O + CO2 + 2e- }$",
            r"$\ce{ O2 + 2CO2 + 4e- -> 2CO3^2- }$",
        ),
    ]
    idx = rng.choice([2, 3] if unseen else [0, 1])
    pole = rng.choice([3, 4])
    z, e, ion, anode, cathode = media[idx]
    label, en = (
        ("氢气负极", "negative hydrogen electrode")
        if pole == 3
        else ("氧气正极", "positive oxygen electrode")
    )
    return _question(
        (
            f"以{z}为电解质的氢氧燃料电池放电，电极反应涉及 {ion}。哪一项是{label}的半反应？",
            f"A hydrogen–oxygen fuel cell uses {e} and involves {ion}. Which half-reaction describes the {en}?",
        ),
        [x[pole] for x in media],
        (
            f"氢气在负极氧化，{anode}。氧气在正极还原，{cathode}。把负极式乘 2 后相加，电子与中间离子正好消去。",
            f"Hydrogen is oxidized at the negative electrode, {anode}. Oxygen is reduced at the positive electrode, {cathode}. Double the first reaction to cancel the electrons and ions.",
        ),
        ("hc_fuel_cell_medium_err", "hc_redox_medium_pad_err", "hc_charge_not_balanced"),
        (
            "判断题目所问的电极是氧化还是还原。",
            "选取介质中实际存在的载流离子。",
            "电子数配平后把两极相加，检验总反应能否得到水。",
        ),
        answer=idx,
    )


def _hc_u08_t04_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    examples = [
        ("硫酸铜溶液，铜阳极和铜阴极", "copper sulfate with two copper electrodes", 0),
        ("硝酸银溶液，银阳极和银阴极", "silver nitrate with two silver electrodes", 1),
        (
            "饱和食盐水，铁阳极和石墨阴极",
            "saturated brine with an iron anode and graphite cathode",
            2,
        ),
        ("硫酸铜溶液，铂电极", "copper sulfate with platinum electrodes", 3),
        (
            "足够浓的氯化铜溶液，石墨电极",
            "concentrated copper(II) chloride with graphite electrodes",
            4,
        ),
        (
            "分隔两极的饱和食盐水，惰性电极",
            "saturated brine in a divided cell with inert electrodes",
            5,
        ),
    ]
    pairs = [
        (r"$\ce{ Cu -> Cu^2+ + 2e- }$", r"$\ce{ Cu^2+ + 2e- -> Cu }$"),
        (r"$\ce{ Ag -> Ag+ + e- }$", r"$\ce{ Ag+ + e- -> Ag }$"),
        (r"$\ce{ Fe -> Fe^2+ + 2e- }$", r"$\ce{ 2H2O + 2e- -> 2OH- + H2 }\uparrow$"),
        (r"$\ce{ 2H2O -> 4H+ + 4e- + O2 }\uparrow$", r"$\ce{ Cu^2+ + 2e- -> Cu }$"),
        (r"$\ce{ 2Cl- -> 2e- + Cl2 }\uparrow$", r"$\ce{ Cu^2+ + 2e- -> Cu }$"),
        (r"$\ce{ 2Cl- -> 2e- + Cl2 }\uparrow$", r"$\ce{ 2H2O + 2e- -> 2OH- + H2 }\uparrow$"),
    ]
    setup, en, idx = rng.choice(examples[3:] if unseen else examples[:3])
    an, ca = pairs[idx]
    order = [idx, *rng.sample([i for i in range(len(pairs)) if i != idx], 3)]
    return _question(
        (
            f"电解装置采用{setup}。按教材常见放电条件，忽略副反应、钝化和电极与溶液的直接反应。开始电解时，阳极、阴极反应依次是哪一组？",
            f"Electrolyse {en}. Use the textbook discharge model and neglect side reactions, passivation and direct chemical displacement. Which initial reactions occur at the anode and cathode, in order?",
        ),
        [f"{pairs[i][0]} / {pairs[i][1]}" for i in order],
        (
            f"阳极发生氧化，{an}。阴极发生还原，{ca}。先看阳极材料，再看溶液中能放电的离子及其浓度。",
            f"Oxidation occurs at the anode, {an}. Reduction occurs at the cathode, {ca}. Consider the anode material and the available ions.",
        ),
        ("hc_active_anode_discharge_err", "hc_electrochem_pole_swap", "hc_redox_medium_pad_err"),
        (
            "电源正极连接阳极，负极连接阴极。",
            "判断阳极能否自身失电子，再比较水和溶液中其他物种的放电条件。",
            "两极转移电子数要一致，按此合并半反应。",
        ),
    )


def _hc_u08_t07_s3(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "双极膜中水解离为氢离子和氢氧根，膜本身不产生氢气和氧气。",
        "电场中阳离子向阴极方向迁移，阴离子向阳极方向迁移，能否过膜还取决于膜的选择性。",
        "按通过单个膜单元的电荷计算一价和二价离子的物质的量。",
    )
    if unseen:
        acid = rng.choice([1, 2, 3, 4])
        n = 2 * acid
        return _question(
            (
                f"用双极膜电渗析将硫酸钠转化为硫酸和氢氧化钠。一个重复单元的电流效率为 100%，外电路转移 {n} mol 电子。氢氧根的迁移方向、该单元产碱量和产酸量依次是什么？",
                f"Bipolar membrane electrodialysis converts sodium sulfate to sulfuric acid and sodium hydroxide at 100% current efficiency. For {n} mol of electrons, give hydroxide migration direction, base and acid amounts for one repeating unit.",
            ),
            [
                (f"向阳极，{n} mol，{acid} mol", f"To anode, {n} mol, {acid} mol"),
                (f"向阴极，{n} mol，{acid} mol", f"To cathode, {n} mol, {acid} mol"),
                (f"向阳极，{acid} mol，{n} mol", f"To anode, {acid} mol, {n} mol"),
                (f"向阳极，{n} mol，{n} mol", f"To anode, {n} mol, {n} mol"),
            ],
            (
                f"氢氧根是阴离子，从双极膜向阳极方向进入碱室。通过的电荷对应 {n} mol 氢氧根和 {acid} mol 硫酸根，分别得到 {n} mol 碱和 {acid} mol 酸。",
                f"Hydroxide migrates toward the anode into the base chamber. The charge corresponds to {n} mol of hydroxide and {acid} mol of sulfate.",
            ),
            ("hc_ion_membrane_migrate_err", "hc_electrochem_pole_swap", "hc_charge_not_balanced"),
            steps,
        )
    n = rng.choice([0.1, 0.2, 0.4, 0.6])
    return _question(
        (
            f"用双极膜电渗析将氯化钠转化为盐酸和氢氧化钠。按单个重复单元和 100% 电流效率计，转移 {n} mol 电子时，双极膜解离的水和碱室得到的氢氧化钠依次为多少？",
            f"A bipolar membrane unit splits sodium chloride into hydrochloric acid and sodium hydroxide at 100% current efficiency. For {n} mol of electrons, find the water dissociated and NaOH formed per unit.",
        ),
        [f"$({x * n:g}, {y * n:g})$ mol" for x, y in [(1, 1), (0.5, 1), (1, 0.5), (2, 2)]],
        (
            f"每通过 1 mol 电子对应的电荷，一个单元有 1 mol 水解离，向碱室提供 1 mol 氢氧根。因此两者各为 {n} mol。",
            f"Each unit dissociates one water molecule per elementary charge, supplying one hydroxide ion. Both amounts are {n} mol.",
        ),
        ("hc_charge_not_balanced", "hc_ion_membrane_migrate_err", "hc_redox_e_not_balanced"),
        steps,
    )


def _hc_u08_t08_s1(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先看金属表面是否存在电解质水膜，能否形成原电池。",
        "根据水膜的酸碱性与溶解氧判断主要阴极反应。",
        "保护钢铁时，让钢铁成为原电池的正极或外加电流装置的阴极。",
    )
    if unseen:
        situation, en, key = rng.choice(
            [
                (
                    "铁与铜相连，同处含氧中性盐水中",
                    "Iron connected to copper in aerated neutral brine",
                    0,
                ),
                (
                    "铁与锌相连，同处含氧中性盐水中",
                    "Iron connected to zinc in aerated neutral brine",
                    1,
                ),
                (
                    "钢管采用外加直流电流实施阴极保护",
                    "A steel pipe with impressed-current cathodic protection",
                    2,
                ),
            ]
        )
        return _question(
            (
                f"研究钢铁的电化学腐蚀与防护。{situation}，哪一项正确描述铁的角色？",
                f"{en}. Which statement describes the role of the iron?",
            ),
            [
                (
                    "铁作原电池负极，腐蚀加快",
                    "Negative electrode of a galvanic cell, accelerated corrosion",
                ),
                ("铁作原电池正极，受到保护", "Positive electrode of a galvanic cell, protected"),
                (
                    "铁接直流电源负极，作阴极",
                    "Cathode connected to the negative terminal of a DC supply",
                ),
                (
                    "铁接直流电源正极，作阳极",
                    "Anode connected to the positive terminal of a DC supply",
                ),
            ],
            (
                "锌比铁活泼，铁比铜活泼。相连的两种金属构成原电池时，较活泼的金属优先氧化。外加电流保护时由电源负极向钢铁供电子。",
                "In these galvanic pairs zinc oxidizes before iron, and iron before copper. In impressed-current protection the negative terminal supplies electrons to steel.",
            ),
            (
                "hc_metal_corrode_cathode",
                "hc_electrochem_pole_swap",
                "hc_recharge_pole_connect_err",
            ),
            steps,
            answer=key,
        )
    situation, en, idx = rng.choice(
        [
            ("钢铁表面覆盖中性含氧水膜", "Steel covered by a neutral oxygenated water film", 0),
            ("钢铁处于充分除氧的稀盐酸中", "Steel in deoxygenated dilute hydrochloric acid", 1),
            (
                "钢铁在干燥氧气中高温氧化，无电解质层",
                "Steel oxidizing in hot dry oxygen without an electrolyte layer",
                2,
            ),
        ]
    )
    return _question(
        (
            f"按高中钢铁腐蚀模型，{situation}。主要腐蚀类型及其特征是什么？",
            f"{en}. Identify the main corrosion process using the school model.",
        ),
        [
            ("吸氧腐蚀，正极消耗氧气", "Oxygen corrosion with cathodic oxygen reduction"),
            ("析氢腐蚀，正极产生氢气", "Hydrogen evolution at the cathode"),
            ("化学腐蚀，金属直接被氧化", "Chemical corrosion by direct oxidation"),
            ("吸氧腐蚀，氧气在负极被还原", "Oxygen reduction at the negative pole"),
        ],
        (
            r"直接氧化属于化学腐蚀。有水膜形成微电池时，负极反应为 $\ce{ Fe -> Fe^2+ + 2e- }$。中性含氧条件下正极发生 $\ce{ O2 + 2H2O + 4e- -> 4OH- }$，强酸缺氧时则以析氢为主。",
            "Dry direct oxidation is chemical corrosion. In a corrosion cell iron is oxidized. Oxygen is reduced in aerated neutral water, while hydrogen evolves in deoxygenated acid.",
        ),
        ("hc_metal_corrode_cathode", "hc_electrochem_pole_swap", "hc_redox_medium_pad_err"),
        steps,
        answer=idx,
    )


def _hc_u09_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先按核电荷数确定基态原子的电子总数。",
        "铬、铜的基态分别有半满和全满的 3d 亚层。",
        "形成阳离子时先移去 4s 电子，按洪特规则在五个 3d 轨道中排布。",
    )
    if unseen:
        ion, count = rng.choice([("Fe^3+", 5), ("Cu^2+", 9), ("Cr^3+", 3), ("Fe^2+", 6)])
        singles = min(count, 10 - count)
        return _question(
            (
                rf"对孤立的基态 $\ce{{ {ion} }}$，根据电子排布判断 3d 电子数与未成对电子数，依次是多少？",
                rf"How many 3d electrons and unpaired electrons are in the isolated ground-state ion $\ce{{ {ion} }}$?",
            ),
            ["$(5, 5)$", "$(9, 1)$", "$(3, 3)$", "$(6, 4)$"],
            (
                rf"形成阳离子先失去 4s 电子。基态电子排布为 $[\mathrm{{Ar}}]3d^{{{count}}}$，按洪特规则，未成对电子有 {singles} 个。",
                f"Remove 4s electrons first. Place the {count} remaining 3d electrons in five orbitals according to Hund's rule, leaving {singles} unpaired.",
            ),
            ("hc_ion_lose_4s_first_err", "hc_unpaired_e_count_err", "hc_cr_cu_hund_exception"),
            steps,
            answer=[5, 9, 3, 6].index(count),
        )
    sym, z, d, s = rng.choice(
        [("Cu", 29, 10, 1), ("Cr", 24, 5, 1), ("Fe", 26, 6, 2), ("Mn", 25, 5, 2)]
    )

    def config(nd: int, ns: int) -> str:
        return rf"$[\mathrm{{Ar}}]3d^{{{nd}}}4s^{{{ns}}}$"

    return _question(
        (
            f"元素 {sym} 的原子序数为 {z}。基态原子的简化电子排布式是哪一个？",
            f"Which is the condensed electron configuration of a ground-state {sym} atom (atomic number {z})?",
        ),
        [config(d, s), config(d + s - (3 - s), 3 - s), config(d - 1, s), config(d, 3 - s)],
        (
            f"氩内核代表 18 个电子。{sym} 的其余 {z - 18} 个电子分布在 3d 和 4s 亚层，基态排布为 {config(d, s)}。",
            f"The argon core accounts for 18 electrons. The remaining {z - 18} electrons give {config(d, s)} in the ground state.",
        ),
        ("hc_cr_cu_hund_exception", "hc_unpaired_e_count_err", "hc_ion_lose_4s_first_err"),
        steps,
    )


def _hc_u09_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    if unseen:
        sub, donors, inner, pi = rng.choice(
            [
                ("[Ag(NH3)2]+", 2, 3, 0),
                ("[Cu(NH3)4]^2+", 4, 3, 0),
                ("[Fe(CN)6]^4-", 6, 1, 12),
                ("[Co(NH3)6]^3+", 6, 3, 0),
            ]
        )
        sigma = donors * (inner + 1)
        why = (
            f"{donors} 个配体各含 {inner} 个内部 σ 键，与中心离子又各形成一个配位 σ 键。π 键只按配体内的多重键统计。",
            f"Each of the {donors} ligands has {inner} internal sigma bond(s) and one coordinate sigma bond to the metal. Count pi bonds within ligands only.",
        )
    else:
        sub, h, heavy, double, triple = rng.choice(
            [
                ("CH3CHO", 4, 2, 1, 0),
                ("CH2=CH-C#N", 3, 3, 1, 1),
                ("CH3C#CH", 4, 2, 0, 1),
                ("CH3COCH3", 6, 3, 1, 0),
            ]
        )
        sigma = h + heavy
        pi = double + 2 * triple
        why = (
            f"有 {h} 个碳氢 σ 键和 {heavy} 个非氢原子间的 σ 键。另有 {double} 个双键和 {triple} 个三键贡献 π 键。",
            f"There are {h} C–H sigma bonds and {heavy} other sigma bonds. Count one pi bond per double bond and two per triple bond.",
        )
    return _question(
        (
            rf"采用局域成键模型，配位单键按一个 $\sigma$ 键计算，忽略反馈键。$\ce{{ {sub} }}$ 中 $\sigma$ 键、$\pi$ 键依次有几个？",
            rf"In the localized bonding model, count a coordinate bond as one sigma bond and ignore back-bonding. How many sigma and pi bonds are in $\ce{{ {sub} }}$, respectively?",
        ),
        [
            f"$({a},{b})$"
            for a, b in [(sigma, pi), (sigma - 1, pi), (sigma, pi + 1), (sigma + 1, pi + 2)]
        ],
        (
            why[0] + f"合计 {sigma} 个 σ 键、{pi} 个 π 键。",
            why[1] + f" The totals are {sigma} sigma and {pi} pi bonds.",
        ),
        ("hc_complex_coord_num_err", "hc_sigma_pi_count_err", "hc_lewis_bond_type_err"),
        (
            "画出原子连接关系，补全省略的氢。",
            "每对相连的原子之间计一个 σ 键，配位单键也要计入。",
            "再对双键和三键分别计一个、两个 π 键。",
        ),
    )


def _hc_u09_t07_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    examples = [
        ("NH3", 3, 1, 0),
        ("H2O", 2, 2, 1),
        ("CH4", 4, 0, 2),
        ("CO2", 2, 0, 3),
        ("BF3", 3, 0, 4),
        ("SO2", 2, 1, 5),
        ("NF3", 3, 1, 0),
    ]
    shapes = [
        ("四面体形、三角锥形", "Tetrahedral, trigonal pyramidal"),
        ("四面体形、V 形", "Tetrahedral, bent"),
        ("四面体形、四面体形", "Tetrahedral, tetrahedral"),
        ("直线形、直线形", "Linear, linear"),
        ("平面三角形、平面三角形", "Trigonal planar, trigonal planar"),
        ("平面三角形、V 形", "Trigonal planar, bent"),
    ]
    sub, bonds, lp, idx = rng.choice(examples[3:] if unseen else examples[:3])
    hybrid = {2: r"$\mathrm{sp}$", 3: r"$\mathrm{sp}^2$", 4: r"$\mathrm{sp}^3$"}[bonds + lp]
    return _question(
        (
            rf"$\ce{{ {sub} }}$ 中心原子的 VSEPR 模型、分子的空间构型依次是什么？",
            rf"For $\ce{{ {sub} }}$, give the central atom's electron-domain geometry and molecular shape, in order.",
        ),
        [shapes[idx], *rng.sample([v for i, v in enumerate(shapes) if i != idx], 3)],
        (
            f"中心原子有 {bonds} 个成键电子域、{lp} 对孤电子，按教材模型对应 {hybrid} 杂化。计入孤电子对得到电子域排布，只看原子位置得到空间构型，依次为{shapes[idx][0]}。",
            f"With {bonds} bonding domains and {lp} lone pair(s), the school model gives {hybrid} hybridization. Counting all domains, then only atomic positions, gives {shapes[idx][1].lower()}.",
        ),
        ("hc_vsepr_model_vs_shape", "hc_vsepr_lp_omit_err", "hc_hybrid_bond_angle_err"),
        (
            "由电子式数出中心原子上的孤电子对。",
            "每个单键、双键或三键各算一个电子域，加上孤电子对确定 VSEPR 模型。",
            "保留原子的位置，略去孤电子对，判断分子的空间构型。",
        ),
    )


def _hc_u10_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 用均摊法求二元/三元立方晶胞化学式与 Z
    pool = (
        [
            (
                r"某钙钛矿型三元立方晶胞中，$\text{Ca}^{2+}$ 位于立方体 8 个顶点，$\text{Ti}^{4+}$ 位于体心，$\text{O}^{2-}$ 位于 6 个面心。用均摊法计算该晶体的化学式与每个晶胞含有的化学式单元数 $Z$ 分别为：",
                r"In a perovskite cubic unit cell, $\text{Ca}^{2+}$ occupies 8 vertices, $\text{Ti}^{4+}$ the body center, and $\text{O}^{2-}$ 6 face centers. Find its empirical formula and $Z$:",
                r"$\text{CaTiO}_3$，$Z = 1$",
                r"$\text{CaTiO}_3$, $Z = 1$",
                [
                    r"$\text{Ca}_8\text{TiO}_6$，$Z = 1$",
                    r"$\text{CaTiO}_6$，$Z = 1$",
                    r"$\text{Ca}_2\text{TiO}_3$，$Z = 2$",
                ],
                [
                    r"$\text{Ca}_8\text{TiO}_6$",
                    r"$\text{CaTiO}_6$",
                    r"$\text{Ca}_2\text{TiO}_3$, $Z=2$",
                ],
                r"立方晶胞均摊：顶点 $\times 1/8$，体心 $\times 1$，面心 $\times 1/2$。故 $\text{Ca}: 8\times \frac{1}{8}=1$，$\text{Ti}: 1$，$\text{O}: 6\times \frac{1}{2}=3$，化学式为 $\text{CaTiO}_3$，且 $Z = 1$。",
                r"Vertex ($8\times 1/8=1$), body center ($1$), and face center ($6\times 1/2=3$) give $\text{CaTiO}_3$ with $Z=1$.",
            ),
            (
                r"在经典的 $\text{NaCl}$ 型立方晶胞中，$\text{Cl}^-$ 位于 8 个顶点和 6 个面心，$\text{Na}^+$ 位于 12 条棱的棱心和 1 个体心。用均摊法计算化学式与每个晶胞含有的单元数 $Z$ 为：",
                r"In an $\text{NaCl}$ cubic unit cell, $\text{Cl}^-$ sits at 8 vertices and 6 faces, while $\text{Na}^+$ sits at 12 edge centers and 1 body center. Find the formula and $Z$:",
                r"$\text{NaCl}$，$Z = 4$",
                r"$\text{NaCl}$, $Z = 4$",
                [
                    r"$\text{Na}_4\text{Cl}_4$，$Z = 1$",
                    r"$\text{NaCl}$，$Z = 1$",
                    r"$\text{Na}_{13}\text{Cl}_{14}$，$Z = 1$",
                ],
                [
                    r"$\text{Na}_4\text{Cl}_4$, $Z=1$",
                    r"$\text{NaCl}$, $Z=1$",
                    r"$\text{Na}_{13}\text{Cl}_{14}$, $Z=1$",
                ],
                r"$\text{Cl}^-: 8\times\frac{1}{8}+6\times\frac{1}{2}=4$；$\text{Na}^+: 12\times\frac{1}{4}+1=4$。约简比得化学式 $\text{NaCl}$，且每个晶胞含 $Z=4$ 个 $\text{NaCl}$ 单元。",
                r"Sharing gives 4 $\text{Cl}^-$ and 4 $\text{Na}^+$ per unit cell, so the empirical formula is $\text{NaCl}$ with $Z=4$.",
            ),
            (
                r"某三元晶体的立方晶胞中，$\text{Mg}$ 位于 8 个顶点，$\text{Ni}$ 位于 6 个面心，$\text{C}$ 位于体心。用均摊法计算其化学式与 $Z$ 分别为：",
                r"In a ternary cubic crystal with $\text{Mg}$ at 8 vertices, $\text{Ni}$ at 6 face centers, and $\text{C}$ at the body center, find the formula and $Z$:",
                r"$\text{MgCNi}_3$，$Z = 1$",
                r"$\text{MgCNi}_3$, $Z = 1$",
                [
                    r"$\text{Mg}_8\text{Ni}_6\text{C}$，$Z = 1$",
                    r"$\text{MgNi}_6\text{C}$，$Z = 1$",
                    r"$\text{MgCNi}_3$，$Z = 4$",
                ],
                [
                    r"$\text{Mg}_8\text{Ni}_6\text{C}$, $Z=1$",
                    r"$\text{MgNi}_6\text{C}$, $Z=1$",
                    r"$\text{MgCNi}_3$, $Z=4$",
                ],
                r"$\text{Mg}: 8\times\frac{1}{8}=1$，$\text{Ni}: 6\times\frac{1}{2}=3$，$\text{C}: 1\times 1=1$，最简整数比即为 $\text{MgCNi}_3$，晶胞含单元数 $Z=1$。",
                r"Vertex Mg ($1$), face Ni ($3$), and body-center C ($1$) give $\text{MgCNi}_3$ with $Z=1$.",
            ),
        ]
        if not unseen
        else [
            (
                r"某金属铜金合金立方晶胞中，$\text{Au}$ 原子位于 8 个顶点，$\text{Cu}$ 原子位于 6 个面心；而 $\text{ZnS}$ 立方晶胞中 $\text{S}^{2-}$ 位于顶点和面心，$\text{Zn}^{2+}$ 位于晶胞内部 4 个四面体空隙。用均摊法求两者化学式与 $Z$ 分别是：",
                r"Using the unit-cell sharing method, find formulas and $Z$ for the $\text{Cu-Au}$ alloy (Au vertices, Cu faces) and $\text{ZnS}$ (4 internal $\text{Zn}^{2+}$, $\text{S}^{2-}$ FCC):",
                r"$\text{Cu}_3\text{Au}$（$Z=1$）与 $\text{ZnS}$（$Z=4$）",
                r"$\text{Cu}_3\text{Au}$ ($Z=1$) and $\text{ZnS}$ ($Z=4$)",
                [
                    r"$\text{Cu}_6\text{Au}_8$ 与 $\text{ZnS}$（$Z=1$）",
                    r"$\text{Cu}_3\text{Au}$（$Z=1$）与 $\text{Zn}_4\text{S}_4$",
                    r"$\text{CuAu}_3$（$Z=1$）与 $\text{ZnS}$（$Z=2$）",
                ],
                [
                    r"$\text{Cu}_6\text{Au}_8$ and $\text{ZnS}$ ($Z=1$)",
                    r"$\text{Cu}_3\text{Au}$ ($Z=1$) and $\text{Zn}_4\text{S}_4$",
                    r"$\text{CuAu}_3$ ($Z=1$) and $\text{ZnS}$ ($Z=2$)",
                ],
                r"合金中 $\text{Au}=8\times\frac{1}{8}=1$、$\text{Cu}=6\times\frac{1}{2}=3$，得 $\text{Cu}_3\text{Au}$($Z=1$)；$\text{ZnS}$ 中 $\text{S}=8\times\frac{1}{8}+6\times\frac{1}{2}=4$、$\text{Zn}=4$，故最简化学式为 $\text{ZnS}$ 且 $Z=4$。",
                r"FCC $\text{S}^{2-}$ gives $8\times 1/8 + 6\times 1/2 = 4$, matching 4 internal $\text{Zn}^{2+}$, so formula is $\text{ZnS}$ with $Z=4$.",
            ),
            (
                r"在萤石（$\text{CaF}_2$）型立方晶胞中，$\text{Ca}^{2+}$ 位于 8 个顶点和 6 个面心，$\text{F}^-$ 填充在晶胞内部全部 8 个小立方体的体心（四面体空隙）。用均摊法计算化学式与 $Z$ 为：",
                r"In a fluorite ($\text{CaF}_2$) cubic unit cell, $\text{Ca}^{2+}$ sits at 8 vertices and 6 face centers while $\text{F}^-$ fills all 8 internal sites. Find the formula and $Z$:",
                r"$\text{CaF}_2$，$Z = 4$",
                r"$\text{CaF}_2$, $Z = 4$",
                [
                    r"$\text{Ca}_4\text{F}_8$，$Z = 1$",
                    r"$\text{CaF}_2$，$Z = 8$",
                    r"$\text{Ca}_2\text{F}$，$Z = 4$",
                ],
                [
                    r"$\text{Ca}_4\text{F}_8$, $Z=1$",
                    r"$\text{CaF}_2$, $Z=8$",
                    r"$\text{Ca}_2\text{F}$, $Z=4$",
                ],
                r"$\text{Ca}^{2+}: 8\times\frac{1}{8}+6\times\frac{1}{2}=4$，内部 $\text{F}^-$ 全归该晶胞有 $8$ 个，$4:8$ 约简得最简化学式 $\text{CaF}_2$ 且 $Z=4$。",
                r"4 $\text{Ca}^{2+}$ and 8 internal $\text{F}^-$ per cell simplify to $\text{CaF}_2$ with $Z=4$.",
            ),
            (
                r"某$\text{Cu}_2\text{O}$ 型立方晶胞中，$\text{O}^{2-}$ 位于立方体的 8 个顶点和 1 个体心，$\text{Cu}^+$ 全部位于晶胞内部 4 个互不相邻的小立方体体心。用均摊法验证该晶胞化学式与 $Z$ 为：",
                r"In a $\text{Cu}_2\text{O}$ cubic cell, $\text{O}^{2-}$ occupies 8 vertices and 1 body center while 4 $\text{Cu}^+$ sit inside the cell. Find its formula and $Z$:",
                r"$\text{Cu}_2\text{O}$，$Z = 2$",
                r"$\text{Cu}_2\text{O}$, $Z = 2$",
                [
                    r"$\text{Cu}_4\text{O}_2$，$Z = 1$",
                    r"$\text{Cu}_2\text{O}$，$Z = 4$",
                    r"$\text{CuO}_2$，$Z = 2$",
                ],
                [
                    r"$\text{Cu}_4\text{O}_2$, $Z=1$",
                    r"$\text{Cu}_2\text{O}$, $Z=4$",
                    r"$\text{CuO}_2$, $Z=2$",
                ],
                r"$\text{O}^{2-}: 8\times\frac{1}{8}+1=2$，$\text{Cu}^+: 4\times 1=4$，原子比为 $4:2=2:1$ 即化学式 $\text{Cu}_2\text{O}$，提取公约数 $Z=2$。",
                r"2 $\text{O}^{2-}$ ($8\times 1/8 + 1$) and 4 internal $\text{Cu}^+$ yield empirical formula $\text{Cu}_2\text{O}$ with $Z=2$.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_unit_cell_share_err", "hc_crystal_type_mp_err", "hc_atom_not_balanced"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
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
        c_zh, c_en = (
            rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-30}}}}$",
            rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-30}}}}$",
        )
        d_zh = [
            rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-10}}}}$",
            rf"$\frac{{{z_val}M}}{{N_A a^3 \times 10^{{-21}}}}$",
            rf"$\frac{{{z_val}M}}{{a^3 \times 10^{{-30}}}}$",
        ]
        d_en = list(d_zh)
        ex_zh = rf"晶胞质量 $m = \frac{{ZM}}{{N_A}}\text{{ g}}$，体积 $V = (a\times 10^{{-10}}\text{{ cm}})^3 = a^3\times 10^{{-30}}\text{{ cm}}^3$，故 $\rho = \frac{{m}}{{V}} = \frac{{{z_val}M}}{{N_A a^3\times 10^{{-30}}}}$。"
        ex_en = rf"Cell mass ${z_val}M/N_A$ divided by volume $(a\times 10^{{-10}})^3 = a^3\times 10^{{-30}}\text{{ cm}}^3$ gives the exact density."
    else:
        z_val, unit_name, conv_exp, wrong_exp = rng.choice(
            [
                (4, r"\text{nm}", 7, 10),
                (2, r"\text{pm}", 10, 7),
                (8, r"\text{pm}", 10, 7),
            ]
        )
        s_zh = rf"已知某立方晶体（每个晶胞含 $Z={z_val}$ 个化学式单元）的密度为 $\rho\text{{ g/cm}}^3$，摩尔质量为 $M\text{{ g/mol}}$，阿伏伽德罗常数为 $N_A$，则其晶胞棱长 $a$（单位为 ${unit_name}$）的表达式为："
        s_en = rf"Given density $\rho\text{{ g/cm}}^3$, molar mass $M\text{{ g/mol}}$, and $Z={z_val}$ for a cubic crystal, express edge length $a$ in ${unit_name}$:"
        c_zh, c_en = (
            rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{{conv_exp}}}$",
            rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{{conv_exp}}}$",
        )
        d_zh = [
            rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{{wrong_exp}}}$",
            rf"$\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}} \times 10^{{-{conv_exp}}}$",
            rf"$\sqrt[3]{{\frac{{M}}{{\rho N_A}}}} \times 10^{{{conv_exp}}}$",
        ]
        d_en = list(d_zh)
        ex_zh = rf"先由 $\rho = \frac{{{z_val}M}}{{N_A V}}$ 得棱长（$\text{{cm}}$）为 $\sqrt[3]{{\frac{{{z_val}M}}{{\rho N_A}}}}$，再乘以 $10^{{{conv_exp}}}$ 换算为 ${unit_name}$。"
        ex_en = rf"Edge length in cm is $({z_val}M/(\rho N_A))^{{1/3}}$, multiplied by $10^{{{conv_exp}}}$ to convert cm to ${unit_name}$."
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_cell_density_unit_pm", "hc_unit_cell_share_err", "hc_molar_mass_na_unit"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（算晶胞质量）：晶胞总质量 $m = \frac{ZM}{N_A}\text{ g}$，务必乘以真实含有的化学式单元数 $Z$。",
            r"第2步（统一体积单位）：$1\text{ pm}=10^{-10}\text{ cm} \Rightarrow V=a^3\times 10^{-30}\text{ cm}^3$；$1\text{ nm}=10^{-7}\text{ cm} \Rightarrow V=a^3\times 10^{-21}\text{ cm}^3$。",
            r"第3步（双向代换求解）：根据 $\rho = m/V$ 变形，求解 $a$ 时注意对换算幂次同步开立方。",
        ),
    )


def _hc_u11_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # 等效氢对称性法、“基元法（丙基2/丁基4/戊基8）”与“定一移二”系统计数同分异构体
    if not unseen:
        formula, ans_cnt, group_name = rng.choice(
            [
                (r"\text{C}_3\text{H}_7\text{Cl}", 2, "丙基"),
                (r"\text{C}_4\text{H}_9\text{Cl}", 4, "丁基"),
                (r"\text{C}_5\text{H}_{11}\text{Cl}", 8, "戊基"),
            ]
        )
        positions = {2: "2", 4: "2 + 2", 8: "3 + 4 + 1"}[ans_cnt]
        s_zh = rf"运用等效氢法，不考虑立体异构，分子式为 ${formula}$ 的同分异构体共有："
        s_en = rf"Using the alkyl-group counting method, how many constitutional isomers does ${formula}$ have?"
        c_zh, c_en = f"{ans_cnt} 种", f"{ans_cnt}"
        d_zh = [f"{ans_cnt // 2} 种", f"{ans_cnt + 2} 种", f"{ans_cnt + 1} 种"]
        d_en = [f"{ans_cnt // 2}", f"{ans_cnt + 2}", f"{ans_cnt + 1}"]
        ex_zh = rf"把不同碳骨架上的等效氢分组。{group_name}在各碳骨架上的连接位置数为 {positions}，共 {ans_cnt} 种，每种接一个氯原子。"
        ex_en = rf"Distinct sites on the carbon skeletons give {positions}, a total of {ans_cnt} monochloro isomers."
    else:
        pool = [
            (
                r"运用“定一移二”系统计数同分异构体：不考虑立体异构，分子式为 $\text{C}_3\text{H}_6\text{Cl}_2$（丙烷二氯代物）的同分异构体数目为：",
                r"Using the fix-one-move-second counting method, how many structural isomers does $\text{C}_3\text{H}_6\text{Cl}_2$ have?",
                "4 种",
                "4",
                ["3 种", "5 种", "2 种"],
                ["3", "5", "2"],
                r"丙烷（$\text{C}-\text{C}-\text{C}$）分子定 1 个 $\text{Cl}$ 在 1 号碳得 $\text{C}-\text{C}-\text{C}-\text{Cl}$，此时移第 2 个 $\text{Cl}$ 有 3 种位置（1,1-；1,2-；1,3-）；再定第 1 个 $\text{Cl}$ 在 2 号碳，避免重复只取同碳位置（2,2-）得 1 种，共 $3+1=4$ 种。",
                r"Propane dichlorides are 1,1-, 1,2-, 1,3-, and 2,2-dichloropropane: 4 isomers in total.",
            ),
            (
                r"运用“定一移二”与对称性法计数：不考虑立体异构，新戊烷（$2,2$-二甲基丙烷）的二氯代物（$\text{C}_5\text{H}_{10}\text{Cl}_2$）共有同分异构体：",
                r"Using symmetry and fix-one-move-second counting, how many dichloro-substituted isomers does neopentane ($2,2$-dimethylpropane) have?",
                "2 种",
                "2",
                ["1 种", "3 种", "4 种"],
                ["1", "3", "4"],
                r"新戊烷中心碳无氢、4 个甲基完全等效；定 1 个 $\text{Cl}$ 在任一甲基上，移第 2 个 $\text{Cl}$ 只有同碳（$1,1$-二氯）与异碳（$1,3$-二氯）共 $2$ 种结构。",
                r"All 4 methyls in neopentane are equivalent: fixing one Cl leaves geminal ($1,1$-) and vicinal ($1,3$-) sites (2 isomers).",
            ),
            (
                r"运用“定一移二”与对称性法计数：不考虑立体异构，某二取代苯 $\text{C}_6\text{H}_4\text{Cl}_2$ 进而再引入第 1 个 $-\text{CH}_3$ 形成三取代物时，而原二氯苯（$\text{C}_6\text{H}_4\text{Cl}_2$）本身的同分异构体数目为：",
                r"Using fix-one-move-second on a benzene ring, how many constitutional isomers exist for dichlorobenzene ($\text{C}_6\text{H}_4\text{Cl}_2$)?",
                "3 种",
                "3",
                ["2 种", "4 种", "5 种"],
                ["2", "4", "5"],
                r"苯环 6 个碳完全等效，定第 1 个 $\text{Cl}$ 在 1 号碳后有 3 类不等效氢（邻、间、对位），共 $3$ 种同分异构体。",
                r"Fixing one Cl on benzene leaves 3 distinct positions (ortho, meta, para): 3 isomers.",
            ),
        ]
        s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=(
            "hc_organic_isomer_count",
            "hc_chiral_cis_trans_err",
            "hc_organic_valence_over",
        ),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定碳链骨架）：按主链由长到短写出全部碳链异构，并标出对称中心。",
            r"第2步（用基元/等效氢）：一元取代直接数等效氢或套用基元数（丙2、丁4、戊8）。",
            r"第3步（定一移二防重漏）：二元取代先固定一个取代基遍历非对称位置，移动第二个时避免反向重复编号。",
        ),
    )


def _hc_u11_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "标出连卤素的碳原子和它相邻的碳原子。",
        "按题设的消去模型，只有带氢的邻碳才能与连卤素的碳形成双键。",
        "加热时比较碱的水溶液与醇溶液的作用，数产物时合并对称等效的位置。",
    )
    if unseen:
        name, en, alcohol, alkene = rng.choice(
            [
                ("溴乙烷", "Bromoethane", "CH3CH2OH", "CH2=CH2"),
                ("1-溴丙烷", "1-Bromopropane", "CH3CH2CH2OH", "CH3CH=CH2"),
                ("2-溴丙烷", "2-Bromopropane", "CH3CH(OH)CH3", "CH3CH=CH2"),
            ]
        )
        a, b = rf"$\ce{{ {alcohol} }}$", rf"$\ce{{ {alkene} }}$"
        return _question(
            (
                f"{name}分别与氢氧化钠水溶液、醇溶液共热。按教材的取代、消去模型，预期有机产物依次是什么？",
                f"{en} is heated separately with aqueous and ethanolic NaOH. Using the substitution and elimination models, identify the organic products in order.",
            ),
            [f"{a}, {b}", f"{b}, {a}", f"{a}, {a}", f"{b}, {b}"],
            (
                f"水溶液中按取代反应分析，溴被羟基取代得到 {a}。醇溶液中按消去反应分析，脱去溴和邻碳上的氢得到 {b}。",
                f"Aqueous substitution replaces bromine with OH to give {a}. Elimination removes bromine and a neighbouring hydrogen to give {b}.",
            ),
            ("hc_haloalkane_sub_elim_swap", "hc_ethanol_ester_bond_err", "hc_organic_valence_over"),
            steps,
        )
    sub, count, reason, en = rng.choice(
        [
            (
                "(CH3)3C-CH2Br",
                0,
                "相邻碳原子连有四个碳原子，没有氢。",
                "The adjacent carbon has four carbon neighbours and no hydrogen.",
            ),
            (
                "CH3CHBrCH2CH3",
                2,
                "两边的邻碳不等效，分别形成 1-丁烯和 2-丁烯。",
                "The two different neighbouring carbons give but-1-ene and but-2-ene.",
            ),
            (
                "(CH3)3CBr",
                1,
                "三个相邻甲基等效，消去只形成 2-甲基丙烯。",
                "The three methyl groups are equivalent, giving only 2-methylpropene.",
            ),
            (
                "CH3CH2CH2CH2Br",
                1,
                "带溴的末端碳只有一个邻碳，消去形成 1-丁烯。",
                "Only one adjacent carbon is available, giving but-1-ene.",
            ),
        ]
    )
    return _question(
        (
            rf"卤代烷 $\ce{{ {sub} }}$ 与氢氧化钠醇溶液共热。只考虑相邻碳原子间的消去反应，不考虑重排与立体异构，可得到几种烯烃？",
            rf"Heat $\ce{{ {sub} }}$ with ethanolic NaOH. Counting only direct beta elimination and ignoring stereochemistry and rearrangements, how many alkenes are possible?",
        ),
        ["$0$", "$1$", "$2$", "$3$"],
        (reason, en),
        ("hc_haloalkane_sub_elim_swap", "hc_organic_isomer_count", "hc_chiral_cis_trans_err"),
        steps,
        answer=count,
    )


def _hc_u11_t09_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # Count the named reactions on separate samples. Exclude oxidative bromination of an aldehyde.
    cases = [
        ("肉桂醛", "cinnamaldehyde", "C6H5-CH=CH-CHO", 1, 1, 0),
        ("邻羟基苯乙烯", "2-vinylphenol", "HO-C6H4-CH=CH2", 1, 0, 2),
        ("邻羟基苯乙炔", "2-ethynylphenol", "HO-C6H4-C#CH", 2, 0, 2),
        ("对羟基肉桂酸", "4-hydroxycinnamic acid", "HO-C6H4-CH=CH-COOH", 1, 0, 2),
        ("对羟基苯甲酸乙酯", "ethyl 4-hydroxybenzoate", "HO-C6H4-COOCH2CH3", 0, 0, 2),
        ("对羟基苯乙酮", "4-hydroxyacetophenone", "HO-C6H4-COCH3", 0, 1, 2),
    ]
    title, en, formula, side, carbonyl, aromatic = rng.choice(cases[3:] if unseen else cases[:3])
    h, b = 3 + side + carbonyl, side + aromatic
    return _question(
        (
            rf"取两份各 1 mol 的{title}（$\ce{{ {formula} }}$）。第一份催化加氢，计苯环、侧链碳碳不饱和键及醛酮羰基。第二份与溴反应，只计侧链碳碳不饱和键加成和酚羟基邻对位取代。两份各消耗多少氢气和溴？",
            rf"Take two separate 1 mol samples of {en} ($\ce{{ {formula} }}$). For hydrogenation count the ring, side-chain carbon–carbon multiple bonds and aldehyde or ketone carbonyls. For bromination count only addition to those side-chain bonds and free phenolic ortho/para sites. Find the amounts of hydrogen and bromine.",
        ),
        [f"$({x}, {y})$ mol" for x, y in [(h, b), (h + 1, b), (h, b + 1), (h - 1, b + 1)]],
        (
            f"苯环、侧链碳碳不饱和键、醛酮羰基依次消耗 3、{side}、{carbonyl} mol 氢气，共 {h} mol。侧链加成和酚环取代各耗 {side}、{aromatic} mol 溴，共 {b} mol。题设不计醛基被溴水氧化。",
            f"Hydrogen demand is 3 + {side} + {carbonyl} = {h} mol. Bromine demand is {side} + {aromatic} = {b} mol. Oxidation of aldehydes by bromine water is outside this count.",
        ),
        ("hc_organic_func_interfere", "hc_add_vs_sub_mech_err", "hc_sigma_pi_count_err"),
        (
            "先标出苯环、碳碳双键或三键以及可计入的羰基。",
            "题设氢化模型不计酯基和羧基。",
            "计算溴的消耗量时，先数加成位点，再数酚羟基邻、对位仍有氢的位置。",
        ),
    )


def _hc_u12_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "在乙酸乙酯中标出来自乙酸和乙醇的部分。",
        "区分浓硫酸的催化、吸水作用和饱和碳酸钠溶液的洗涤作用。",
        "从沸腾、气体冷却和液层密度三个角度检查装置及分离方法。",
    )
    if unseen:
        question, en, ans = rng.choice(
            [
                (
                    "洗涤粗乙酸乙酯时，哪项操作既能除去乙酸又能减少酯溶于水的损失？",
                    "Which wash removes ethanoic acid while limiting loss of ethyl ethanoate to water?",
                    0,
                ),
                (
                    "乙酸乙酯制备装置中，导管怎样放置能防止接收液倒吸？",
                    "How should the outlet tube be placed to prevent suck-back during ethyl ethanoate preparation?",
                    1,
                ),
                (
                    "乙酸乙酯制备时，怎样减少反应液暴沸？",
                    "Which step helps prevent bumping when preparing ethyl ethanoate?",
                    2,
                ),
            ]
        )
        return _question(
            (question, en),
            [
                ("用饱和碳酸钠溶液洗涤", "Wash with saturated sodium carbonate solution"),
                (
                    "让导管末端靠近接收液液面但不浸入",
                    "Keep the outlet near but above the receiving liquid",
                ),
                (
                    "加热前在反应液中加入碎瓷片",
                    "Add boiling chips to the reaction mixture before heating",
                ),
                ("用过量热氢氧化钠溶液洗涤", "Wash with excess hot sodium hydroxide"),
            ],
            (
                "碳酸钠中和乙酸并降低酯的溶解度，强碱会促进酯水解。导管不伸入液面下可防倒吸，预先加入碎瓷片能减少暴沸。",
                "Carbonate neutralizes acid and salts out the ester. Strong base promotes ester hydrolysis. An outlet above the liquid prevents suck-back. Boiling chips supply nucleation sites.",
            ),
            ("hc_exp_gas_purify_order", "hc_extract_distill_op_err", "hc_func_group_hydrolysis"),
            steps,
            answer=ans,
        )
    position, en, ans = rng.choice(
        [
            ("乙醇的羟基氧", "the hydroxyl oxygen of ethanol", 0),
            ("乙酸的羟基氧", "the hydroxyl oxygen of ethanoic acid", 1),
            ("乙酸的羰基氧", "the carbonyl oxygen of ethanoic acid", 2),
        ]
    )
    return _question(
        (
            rf"制备乙酸乙酯时，只用 $^{{18}}\mathrm{{O}}$ 标记{position}。按教材酯化模型，忽略氧交换，只追踪已反应分子，标记氧进入哪个位置？",
            rf"During esterification to ethyl ethanoate, only {en} is labelled with $^{{18}}\mathrm{{O}}$. Ignore oxygen exchange and track only reacted molecules. Where is the label?",
        ),
        [
            ("酯中与乙基相连的氧", "Ester oxygen bonded to ethyl"),
            ("生成的水", "Water produced"),
            ("酯中的羰基氧", "Ester carbonyl oxygen"),
            ("两个酯氧均匀分配", "Equally distributed over both ester oxygens"),
        ],
        (
            "酯化时按酸脱羟基、醇脱氢处理。乙酸的羟基氧进入水，羰基氧保留，乙醇的氧与乙基仍相连。只追踪已反应的分子，因为酯化可逆。",
            "The acid loses OH and ethanol loses H. The acid hydroxyl oxygen goes into water. The carbonyl oxygen stays in place, and the alcohol oxygen remains bonded to ethyl.",
        ),
        ("hc_ethanol_ester_bond_err", "hc_func_group_hydrolysis", "hc_organic_func_interfere"),
        steps,
        answer=ans,
    )


def _hc_u12_t05_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "先找目标产物中可由熟悉反应形成的键。",
        "逆推最后一步的底物，按碳骨架和官能团继续倒推。",
        "正向核查每一步的反应条件、原料来源和可能的副反应。",
    )
    if unseen:
        target, target_en, route, en, answer = rng.choice(
            [
                (
                    "聚丙烯",
                    "polypropylene",
                    "丙酮先催化加氢，所得醇再消去，最后加聚",
                    "hydrogenate acetone, dehydrate the alcohol, then polymerize",
                    0,
                ),
                (
                    "乙酸乙酯",
                    "ethyl ethanoate",
                    "乙烯水合，所得醇一部分分步氧化为酸，一部分保留用于酯化",
                    "hydrate ethene, oxidize some alcohol to its acid, then esterify with the rest",
                    1,
                ),
                (
                    "乙二醇二乙酸酯",
                    "ethylene glycol diacetate",
                    "乙烯与溴加成，水解后用足量乙酸酯化",
                    "add bromine to ethene, hydrolyse, then esterify with excess ethanoic acid",
                    2,
                ),
            ]
        )
        return _question(
            (
                f"逆合成分析的目标为{target}。拟定路线为{route}。从产物反推，这条路线中必须经过哪一种醇？",
                f"Target {target_en}. The proposed route is to {en}. Which alcohol is the intermediate?",
            ),
            [
                r"$\ce{CH3CH(OH)CH3}$",
                r"$\ce{ CH3CH2OH }$",
                r"$\ce{ HOCH2CH2OH }$",
                r"$\ce{ CH3OH }$",
            ],
            (
                "丙酮还原保留三碳骨架，羟基在中间碳上。乙烯水合得到乙醇。乙烯与溴加成后，两个溴原子经水解被羟基取代，得到乙二醇。",
                "Acetone reduction gives propan-2-ol. Hydration of ethene gives ethanol. Hydrolysis of 1,2-dibromoethane gives ethane-1,2-diol.",
            ),
            ("hc_alcohol_ox_alpha_h_err", "hc_add_vs_sub_mech_err", "hc_polymer_monomer_rev_err"),
            steps,
            answer=answer,
        )
    target, label, starting, en, pair, proof, reason = rng.choice(
        [
            (
                "乙酸乙酯",
                "ethyl ethanoate",
                "乙烯",
                "ethene",
                0,
                "乙烯水合生成乙醇，分出一部分氧化为乙醛，再氧化为乙酸，最后与保留的乙醇酯化。",
                "Hydrate ethene. Oxidize part of the ethanol via ethanal to ethanoic acid and esterify with the remaining ethanol.",
            ),
            (
                "丙酸丙酯",
                "propyl propanoate",
                "1-溴丙烷",
                "1-bromopropane",
                1,
                "先水解得到 1-丙醇，把一部分经丙醛氧化到丙酸，最后与 1-丙醇酯化。",
                "Hydrolyse to propan-1-ol, oxidize part via propanal to propanoic acid and esterify with the remaining alcohol.",
            ),
            (
                "乙酸甲酯",
                "methyl ethanoate",
                "乙醇和甲醇",
                "ethanol and methanol",
                2,
                "乙醇逐步氧化得到乙醛、乙酸。最后由乙酸和甲醇酯化，甲氧基来自甲醇。",
                "Oxidize ethanol via ethanal to ethanoic acid, then esterify with methanol. Methanol supplies the methoxy group.",
            ),
        ]
    )
    return _question(
        (
            f"以{starting}为有机原料，通过逆合成分析设计合成{target}的路线，无机试剂任选。最后一步采用羧酸与醇直接酯化，应选哪一对？",
            f"Start with {en} and any inorganic reagents. In a retrosynthesis of {label}, which acid and alcohol are needed for direct esterification in the last step?",
        ),
        [
            ("乙酸、乙醇", "Ethanoic acid and ethanol"),
            ("丙酸、1-丙醇", "Propanoic acid and propan-1-ol"),
            ("乙酸、甲醇", "Ethanoic acid and methanol"),
            ("甲酸、乙醇", "Methanoic acid and ethanol"),
        ],
        (proof, reason),
        ("hc_ethanol_ester_bond_err", "hc_organic_isomer_count", "hc_alcohol_ox_alpha_h_err"),
        steps,
        answer=pair,
    )


def _hc_u13_t02_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    # “先除杂后干燥”与酸碱/氧化还原干燥剂匹配
    pool = (
        [
            (
                r"实验室制备并收集纯净干燥的 $\text{Cl}_2$（含少量 $\text{HCl}$ 气体与水蒸气），遵循“先除杂后干燥”原则及干燥剂匹配规则，气体依次通过的两个洗气瓶所盛试剂应为：",
                r"To obtain pure dry $\text{Cl}_2$ (contaminated with $\text{HCl}$ and $\text{H}_2\text{O}$), what is the correct reagent order following purify before drying?",
                r"先通过饱和食盐水，再通过浓硫酸",
                r"Saturated $\text{NaCl}$ solution first, then concentrated $\text{H}_2\text{SO}_4$ (dries)",
                [
                    r"先通过浓硫酸，再通过饱和食盐水",
                    r"先通过饱和 $\text{NaHCO}_3$ 溶液，再通过碱石灰干燥",
                    r"先通过饱和食盐水，再通过无水 $\text{CaCl}_2$ 和碱石灰混装管",
                ],
                [
                    r"Conc. $\text{H}_2\text{SO}_4$ first then saturated brine",
                    r"Saturated $\text{NaHCO}_3$ then soda lime",
                    r"Saturated brine then soda lime",
                ],
                r"若先干燥再通过水溶液洗气会重新混入水蒸气，故必须“先除杂后干燥”；$\text{Cl}_2$ 会与碱反应，不能用碱石灰干燥，应用浓硫酸；饱和食盐水抑制 $\text{Cl}_2$ 溶解并吸收极易溶的 $\text{HCl}$。",
                r"Drying last prevents re-introducing water vapor; $\text{Cl}_2$ reacts with bases, so conc. $\text{H}_2\text{SO}_4$ is used instead of soda lime.",
            ),
            (
                r"实验室用大理石与稀盐酸制取纯净干燥的 $\text{CO}_2$（含少量 $\text{HCl}$ 与水蒸气），依据“先除杂后干燥”与干燥剂兼容原则，试剂先后顺序正确的是：",
                r"To purify and dry $\text{CO}_2$ (containing $\text{HCl}$ and $\text{H}_2\text{O}$) following purify before drying, select the reagent sequence:",
                r"先通过饱和 $\text{NaHCO}_3$ 溶液，再通过浓 $\text{H}_2\text{SO}_4$",
                r"Saturated $\text{NaHCO}_3$ solution first, then conc. $\text{H}_2\text{SO}_4$ (dries)",
                [
                    r"先通过浓 $\text{H}_2\text{SO}_4$ 干燥，再通过饱和 $\text{NaHCO}_3$ 溶液",
                    r"先通过饱和 $\text{Na}_2\text{CO}_3$ 溶液除 $\text{HCl}$，再用碱石灰干燥",
                    r"先通过 $\text{NaOH}$ 溶液除 $\text{HCl}$，再通过无水 $\text{CaCl}_2$ 干燥",
                ],
                [
                    r"Conc. $\text{H}_2\text{SO}_4$ first then saturated $\text{NaHCO}_3$",
                    r"Use $\text{Na}_2\text{CO}_3$ and soda lime",
                    r"Use NaOH solution to remove HCl",
                ],
                r"$\text{Na}_2\text{CO}_3$ 与 $\text{NaOH}$ 均会吸收 $\text{CO}_2$，应选饱和 $\text{NaHCO}_3$ 除 $\text{HCl}$；且必须在干燥（浓 $\text{H}_2\text{SO}_4$，不能用碱石灰）前完成水溶液除杂。",
                r"Saturated $\text{NaHCO}_3$ removes HCl while limiting the loss of $\text{CO}_2$, and drying with conc. $\text{H}_2\text{SO}_4$ must follow aqueous washing.",
            ),
            (
                r"用锌粒与稀盐酸制取并收集纯净干燥的 $\text{H}_2$（混有 $\text{HCl}$ 和水蒸气），遵循“先除杂后干燥”原则，合理的试剂组合顺序是：",
                r"To collect pure dry $\text{H}_2$ from Zn + HCl (contaminated with $\text{HCl}$ and $\text{H}_2\text{O}$) following purify before drying, select the sequence:",
                r"先通过 $\text{NaOH}$ 溶液，再通过浓硫酸或碱石灰",
                r"Pass through $\text{NaOH}$ solution first to trap $\text{HCl}$, then conc. $\text{H}_2\text{SO}_4$ or soda lime to dry",
                [
                    r"先通过浓硫酸干燥，再通过水吸收 $\text{HCl}$",
                    r"直接通入无水 $\text{CaCl}_2$ 干燥，无需除去 $\text{HCl}$",
                    r"先通过碱石灰，再通过氢氧化钠溶液",
                ],
                [
                    r"Conc. $\text{H}_2\text{SO}_4$ first then water trap",
                    r"Dry directly without removing HCl",
                    r"Soda lime followed by aqueous sodium hydroxide",
                ],
                r"先湿法除杂 $\text{HCl}$ 再干燥，可防止干燥后的气体重新带出水蒸气；$\text{H}_2$ 为中性还原性气体但不与浓硫酸或碱石灰在常温下反应。",
                r"Wash out HCl first in aqueous trap, then dry with conc. $\text{H}_2\text{SO}_4$ or soda lime.",
            ),
        ]
        if not unseen
        else [
            (
                r"下列气体净化干燥方案中，遵循“先除杂后干燥”与干燥剂选择禁区且完全可行的是：",
                r"Which gas purification & drying plan correctly respects purify before drying and drying-agent incompatibilities?",
                r"$\text{NH}_3$：用碱石灰（$\text{NaOH}/\text{CaO}$）干燥；$\text{CO}_2$：先过饱和 $\text{NaHCO}_3$ 溶液，再过浓 $\text{H}_2\text{SO}_4$",
                r"$\text{NH}_3$: soda lime; $\text{CO}_2$: saturated $\text{NaHCO}_3$ first, then conc. $\text{H}_2\text{SO}_4$",
                [
                    r"$\text{NH}_3$：直接用无水 $\text{CaCl}_2$ 或浓硫酸干燥",
                    r"$\text{H}_2\text{S}$：直接通入浓硫酸中干燥",
                    r"$\text{SO}_2$：先过浓硫酸干燥，再过饱和 $\text{NaHSO}_3$ 溶液除杂",
                ],
                [
                    r"Dry $\text{NH}_3$ with anhydrous $\text{CaCl}_2$ or conc. $\text{H}_2\text{SO}_4$",
                    r"Dry $\text{H}_2\text{S}$ with conc. $\text{H}_2\text{SO}_4$",
                    r"Dry $\text{SO}_2$ first then pass through $\text{NaHSO}_3$ solution",
                ],
                r"无水 $\text{CaCl}_2$ 会与 $\text{NH}_3$ 生成 $\text{CaCl}_2\cdot 8\text{NH}_3$，浓 $\text{H}_2\text{SO}_4$ 会吸收 $\text{NH}_3$ 且能氧化还原性气体 $\text{H}_2\text{S}/\text{HI}$，均属干燥剂禁区；必须先用溶液除杂再干燥。",
                r"$\text{CaCl}_2$ complexes $\text{NH}_3$, and conc. $\text{H}_2\text{SO}_4$ oxidizes $\text{H}_2\text{S}$. Purify in aqueous trap before drying.",
            ),
            (
                r"电石（含杂质 $\text{CaS}$、$\text{Ca}_3\text{P}_2$）与水制取乙炔（$\text{C}_2\text{H}_2$）时混有 $\text{H}_2\text{S}$、$\text{PH}_3$ 及水蒸气。按“先除杂后干燥”制备纯净干燥乙炔，应选：",
                r"Acetylene from calcium carbide contains $\text{H}_2\text{S}$, $\text{PH}_3$, and $\text{H}_2\text{O}$. Following purify before drying, select the valid reagent sequence:",
                r"先通过足量 $\text{CuSO}_4$ 溶液除去 $\text{H}_2\text{S}$ 与 $\text{PH}_3$，再通过碱石灰干燥",
                r"Pass through aqueous $\text{CuSO}_4$ first, then dry over soda lime",
                [
                    r"先通过碱石灰干燥，再通过 $\text{CuSO}_4$ 溶液除杂",
                    r"先通过酸性 $\text{KMnO}_4$ 溶液除 $\text{H}_2\text{S}$，再通过浓硫酸干燥",
                    r"直接通入溴水中既除杂又干燥",
                ],
                [
                    r"Soda lime first then $\text{CuSO}_4$ solution",
                    r"Wash with acidic $\text{KMnO}_4$ then dry",
                    r"Pass through bromine water to purify and dry",
                ],
                r"$\text{CuSO}_4$ 溶液能沉淀 $\text{H}_2\text{S}$（$\text{CuS}\downarrow$）和吸收 $\text{PH}_3$ 且不与乙炔反应（酸性 $\text{KMnO}_4$ 和溴水会氧化或加成消耗乙炔），洗气后需再经干燥。",
                r"Aqueous $\text{CuSO}_4$ removes $\text{H}_2\text{S}$ and $\text{PH}_3$ without attacking acetylene, followed by drying.",
            ),
            (
                r"欲除去 $\text{SO}_2$ 气体中混有的少量 $\text{HCl}$ 与水蒸气，下列遵守“先除杂后干燥”及干燥剂禁区原则的正确操作是：",
                r"To obtain pure dry $\text{SO}_2$ contaminated with $\text{HCl}$ and $\text{H}_2\text{O}$, which setup follows purify before drying and compatibility rules?",
                r"先通过饱和 $\text{NaHSO}_3$ 溶液除去 $\text{HCl}$，再通过浓 $\text{H}_2\text{SO}_4$（或 $\text{P}_4\text{O}_{10}$）干燥",
                r"Pass through saturated $\text{NaHSO}_3$ solution first, then dry with conc. $\text{H}_2\text{SO}_4$",
                [
                    r"先通过浓 $\text{H}_2\text{SO}_4$ 干燥，再通过饱和 $\text{NaHSO}_3$ 溶液",
                    r"先通过饱和 $\text{Na}_2\text{SO}_3$ 溶液，再用碱石灰干燥",
                    r"先通过饱和 $\text{NaHCO}_3$ 溶液，再过浓硫酸",
                ],
                [
                    r"Conc. $\text{H}_2\text{SO}_4$ first then $\text{NaHSO}_3$ solution",
                    r"Saturated $\text{Na}_2\text{SO}_3$ then soda lime",
                    r"$\text{NaHCO}_3$ solution",
                ],
                r"饱和 $\text{NaHSO}_3$ 有利于减少 $\text{SO}_2$ 损失，亚硫酸氢根与混入的 $\text{HCl}$ 反应放出 $\text{SO}_2$（用 $\text{Na}_2\text{SO}_3$ 会吸收 $\text{SO}_2$，用 $\text{NaHCO}_3$ 会放出 $\text{CO}_2$）。洗气后再用浓硫酸干燥二氧化硫。",
                r"Saturated $\text{NaHSO}_3$ removes HCl while limiting the loss of $\text{SO}_2$ and does not add $\text{CO}_2$; dry afterward with conc. $\text{H}_2\text{SO}_4$.",
            ),
        ]
    )
    s_zh, s_en, c_zh, c_en, d_zh, d_en, ex_zh, ex_en = rng.choice(pool)
    return kc_spec(
        stem_zh=s_zh,
        stem_en=s_en,
        correct_zh=c_zh,
        correct_en=c_en,
        distractors_zh=d_zh,
        distractors_en=d_en,
        misc_codes=("hc_exp_gas_purify_order", "hc_cl2_water_bleach_err", "hc_airtight_check_err"),
        explanation_zh=ex_zh,
        explanation_en=ex_en,
        steps_zh=(
            r"第1步（定先湿后干序）：只要用溶液洗气除杂，就必须排在干燥步骤之前（固体加热除杂则视产物决定）。",
            r"第2步（避酸碱反应禁区）：酸性干燥剂（浓 $\text{H}_2\text{SO}_4$、$\text{P}_4\text{O}_{10}$）不干 $\text{NH}_3$；碱性干燥剂（碱石灰）不干 $\text{Cl}_2/\text{SO}_2/\text{CO}_2$。",
            r"第3步（避氧化还原与络合）：浓 $\text{H}_2\text{SO}_4$ 不干 $\text{H}_2\text{S}/\text{HI}/\text{HBr}$，无水 $\text{CaCl}_2$ 不干 $\text{NH}_3$。",
        ),
    )


def _hc_u13_t06_s2(rng: random.Random, unseen: bool = False) -> KcTemplateSpec:
    steps = (
        "把浸出剂、待浸物质和生成的可溶性离子列出。",
        "按氧化数变化配平电子，用介质中的离子和水补齐原子与电荷。",
        "区分反应速率与最终浸出率，检查高温下的分解或挥发损失。",
    )
    if unseen:
        condition, en, idx = rng.choice(
            [
                (
                    "含铜原料在硫酸和过氧化氢中浸出，温度过高时出现大量氧气",
                    "Acid leaching of copper with hydrogen peroxide evolves oxygen on overheating",
                    0,
                ),
                (
                    "用盐酸浸出金属氧化物，升温后尾气中氯化氢增多",
                    "Hydrochloric acid leaching of a metal oxide gives more hydrogen chloride in the exhaust as temperature rises",
                    1,
                ),
                (
                    "用碱液浸取铝土矿中的氧化铝，等温等时下研磨后的固体浸出更快",
                    "Alumina is leached in alkali. Milling increases the rate at fixed temperature",
                    2,
                ),
                (
                    "硫化物矿粉在空气中氧化焙烧，颗粒结块时内层转化不足",
                    "In oxidative roasting, the cores of agglomerated sulfide particles react incompletely",
                    3,
                ),
            ]
        )
        return _question(
            (
                f"某工艺中，{condition}。哪一项最能解释这一变化？",
                f"{en}. Which explanation best fits?",
            ),
            [
                (
                    "过氧化氢分解，氧化剂利用率降低",
                    "Peroxide decomposition reduces oxidant utilization",
                ),
                ("氯化氢挥发，酸的有效用量降低", "Volatile hydrogen chloride is lost"),
                ("研磨增大固液接触面积", "Grinding increases the solid–liquid contact area"),
                ("氧气难以到达固体内部", "Oxygen transport into the particles is limited"),
            ],
            (
                "过氧化氢受热易分解，盐酸升温会加剧氯化氢挥发。浸出和焙烧还受接触面积与传质影响，不能只看温度。",
                "Heating can decompose peroxide or drive off hydrogen chloride. Contact area and mass transfer also govern leaching and roasting.",
            ),
            ("hc_activation_rds_err", "hc_exp_gas_purify_order", "hc_atom_economy_yield_mix"),
            steps,
            answer=idx,
        )
    desc, en, ans, why, reason = rng.choice(
        [
            (
                "用过氧化氢把金属铜转为铜离子",
                "oxidizing copper metal to copper(II) with peroxide",
                0,
                "铜失电子，过氧化氢作氧化剂被还原为水。",
                "Copper loses electrons and peroxide is reduced to water.",
            ),
            (
                "用亚铁离子把二氧化锰中的锰还原为二价",
                "reducing manganese dioxide to manganese(II) with iron(II)",
                1,
                "锰从 +4 价降至 +2 价，每个二氧化锰需要两个亚铁离子。",
                "Mn falls from +4 to +2, requiring two iron(II) ions per formula unit.",
            ),
            (
                "用过氧化氢把三氧化二钴中的钴还原为二价",
                "reducing cobalt(III) oxide to cobalt(II) with peroxide",
                2,
                "两个三价钴共得两个电子，过氧化氢作还原剂，氧化产物为氧气。",
                "Two cobalt(III) ions gain two electrons in total. Peroxide is oxidized to oxygen.",
            ),
        ]
    )
    return _question(
        (
            f"用稀硫酸浸出原料时，{desc}。哪条离子方程式表示所述反应？",
            f"During leaching with dilute sulfuric acid, which ionic equation describes {en}?",
        ),
        [
            r"$\ce{ Cu + H2O2 + 2H+ -> Cu^2+ + 2H2O }$",
            r"$\ce{ MnO2 + 2Fe^2+ + 4H+ -> Mn^2+ + 2Fe^3+ + 2H2O }$",
            r"$\ce{ Co2O3 + H2O2 + 4H+ -> 2Co^2+ + 3H2O + O2 }\uparrow$",
            r"$\ce{ CuO + 2H+ -> Cu^2+ + H2O }$",
        ],
        (why, reason),
        ("hc_oxidant_reductant_swap", "hc_redox_medium_pad_err", "hc_redox_e_not_balanced"),
        steps,
        answer=ans,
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

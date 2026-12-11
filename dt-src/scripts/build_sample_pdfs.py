"""Build the six bilingual workbooks using the web workspace's local Chromium and KaTeX."""

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unicodedata

_PAGE_CSS = """
body {
  font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif;
  color: #1f2937;
  font-size: 11pt;
  line-height: 1.85;
}
.eyebrow {
  font-size: 8.5pt;
  color: #64748b;
  letter-spacing: 0.06em;
  margin-bottom: 10pt;
}
h1 {
  font-size: 17.5pt;
  color: #0f172a;
  font-weight: bold;
  margin: 0 0 18pt 0;
  padding-bottom: 10pt;
  border-bottom: 0.8pt solid #e2e8f0;
  line-height: 1.4;
}
h2 {
  font-size: 12pt;
  color: #0f172a;
  font-weight: bold;
  margin: 22pt 0 8pt 0;
  line-height: 1.45;
}
p {
  margin: 0 0 13pt 0;
}
.pause-quote {
  margin: 22pt 0 18pt 0;
  padding: 12pt 16pt;
  border-left: 2.5pt solid #334155;
  background: #f8fafc;
  color: #0f172a;
}
.pause-label {
  font-size: 9pt;
  font-weight: bold;
  color: #475569;
  margin-bottom: 4pt;
}
.formula-block {
  margin: 20pt 0 18pt 0;
  padding: 18pt 16pt 14pt 16pt;
  background: #f8fafc;
  border: 0.8pt solid #cbd5e1;
  border-radius: 4pt;
  text-align: center;
}
.formula-block img {
  display: inline-block;
  max-width: 100%;
  height: auto;
}
.formula-caption {
  font-size: 8.8pt;
  color: #64748b;
  margin-top: 8pt;
}
.tool-guide {
  margin: 18pt 0 12pt 0;
  padding: 12pt 15pt;
  border: 0.8pt solid #cbd5e1;
  border-left: 2.5pt solid #1e3a5f;
  background: #ffffff;
  font-size: 10pt;
  line-height: 1.75;
  color: #334155;
}
.tool-guide-title {
  font-weight: bold;
  color: #0f172a;
  margin-bottom: 4pt;
}
.point-list {
  margin: 8pt 0 16pt 0;
  padding-left: 16pt;
}
.point-list li {
  margin-bottom: 9pt;
}
.next-cue {
  margin-top: 26pt;
  font-size: 9.5pt;
  color: #475569;
  text-align: right;
}
.footer {
  font-size: 8.2pt;
  color: #94a3b8;
  margin-top: 22pt;
  border-top: 0.6pt solid #e2e8f0;
  padding-top: 8pt;
}
"""


def _build_formula_html(
    latex: str, fallback_html: str, caption: str, *, fontsize: int = 15, height_pt: int = 44
) -> str:
    # The print helper rasterizes KaTeX at 280 DPI and replaces this span with its image.
    formula = (
        f'<span data-latex="{escape(latex, quote=True)}" data-height="{height_pt}" '
        f'style="display:inline-block;font-size:{fontsize}pt">{fallback_html}</span>'
    )
    return f'<div class="formula-block">{formula}<div class="formula-caption">{caption}</div></div>'


def _stem_math_pages(zh: bool) -> list[str]:
    if zh:
        eq_bayes = _build_formula_html(
            r"P(D \mid +) = \frac{P(+ \mid D)\,P(D)}{P(+ \mid D)\,P(D) + P(+ \mid \neg D)\,P(\neg D)}",
            "P(D | +) = [ P(+ | D) · P(D) ] ÷ [ P(+ | D) · P(D) + P(+ | ¬D) · P(¬D) ]",
            "式 (1)  贝叶斯后验概率展开式（含全概率分母）",
            fontsize=15,
            height_pt=46,
        )
        return [
            (
                "<div class='eyebrow'>导读示例 · 概率直觉与贝叶斯推断 · 第 1 页 / 共 3 页</div>"
                "<h1>1978 年，60 位哈佛顶尖医生一起答错的一张化验单</h1>"
                "<p>1978 年春，波士顿哈佛医学院的阶梯教室里，三位研究者向 60 位经验老到的临床医生与高年级医学生发下一张单页病例：一种罕见病在普通人群中发病率为<b>千分之一（0.1%）</b>，现有筛查技术的准确率高达 <b>99%</b>（真正患病者 99% 测出阳性，健康人 99% 测出阴性，仅 1% 误报）。</p>"
                "<p>此刻，一位参加常规体检的普通人刚拿到「阳性」报告单，焦急地坐在诊室对面。研究者请大家用三分钟写下：这位受检者真正患病的概率有多大？</p>"
                "<p>收卷结果令在场所有人震惊——近半数一线医生毫不犹豫写下了 <b>95%</b>，还有人直接写了 <b>99%</b>。直到研究者转身在黑板上写下真正的数字：<b>不到 10%</b>，整间教室瞬间安静下来。</p>"
                "<div class='pause-quote'>"
                "<div class='pause-label'>教室里的悬念</div>"
                "每天都在看化验单的顶尖临床医生，为什么会被「99% 准确」四个字集体晃晕？把右侧伴读里的直觉测一测点开，或者翻至第 2 页把 1,000 张化验单摊在桌面。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 概率直觉与贝叶斯推断 · 第 1 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 概率直觉与贝叶斯推断 · 第 2 页 / 共 3 页</div>"
                "<h1>把 1,000 张化验单摊在桌面上：贝叶斯公式的真相</h1>"
                "<p>跳出抽象百分比，把 1,000 位走进体检中心的普通人排成一排：其中大约只有 <b>1 位</b> 真正的患者（他几乎肯定测出阳性）；但在另外 <b>999 位</b> 健康人里，哪怕误报率只有 1%，也会错标出约 <b>10 位</b> 健康假阳性。11 份阳性报告里只有 1 份是真的——真实患病率仅约 <b>1 / 11 ≈ 9.0%</b>。</p>"
                "<p>在正式的概率论教材中，哈佛教室里这一幕被凝练成下面这条经典公式：</p>"
                f"{eq_bayes}"
                "<div class='tool-guide'>"
                "<div class='tool-guide-title'>遇到陌生符号？用 Lucern 当场拆解</div>"
                "很多同学读外版教材或论文时，正是在这类条件概率与全概率公式前卡壳。<br/>"
                "<b>试一试：</b>点击上方工具栏的<b>「框选」</b>图标，直接拖选上方灰底公式并点击<b>「问 AI 讲懂」</b>——系统会把每个符号逐一对应回 1978 年哈佛教室里的 1,000 人体检场景。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 概率直觉与贝叶斯推断 · 第 2 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 概率直觉与贝叶斯推断 · 第 3 页 / 共 3 页</div>"
                "<h1>框架提炼：基率效应与贝叶斯更新</h1>"
                "<p>连顶尖医生都容易高估患病概率，是因为大脑天然会被醒目的局部数字（99% 准确率）吸走注意力，却忽略了背景里的隐形基准——<b>先验基率（Base Rate）</b>。当健康基数远大于患病基数时，哪怕极低的误报率也会制造出压倒真患者的虚惊。</p>"
                "<h2>这一思维框架在现实中的两次关键迁移</h2>"
                "<ul class='point-list'>"
                "<li><b>临床二次复检：</b>第一次阳性把你的患病概率从 0.1% 更新到了 9.0%（新的先验）。如果换用一项独立复检再次测出阳性，9.0% 会立刻跃升至 <b>90.8%</b>——这正是医院总是先做初筛、再做确诊的原因。</li>"
                "<li><b>垃圾邮件过滤与异常检测：</b>现代算法同样以历史基率为起点，每读到一个新词或新特征，就用同一套贝叶斯结构迭代更新后验判断。</li>"
                "</ul>"
                "<p>至此，你已经走完「真实故事 → 公式拆解 → 框架迁移」的完整闭环，随时可以做 3 道配套自测检验直觉。</p>"
                "<div class='footer'>Lucern 导读示例 · 概率直觉与贝叶斯推断 · 第 3 页（共 3 页）</div>"
            ),
        ]

    eq_bayes_en = _build_formula_html(
        r"P(D \mid +) = \frac{P(+ \mid D)\,P(D)}{P(+ \mid D)\,P(D) + P(+ \mid \neg D)\,P(\neg D)}",
        "P(D | +) = [ P(+ | D) · P(D) ] ÷ [ P(+ | D) · P(D) + P(+ | ¬D) · P(¬D) ]",
        "Eq. (1)  Bayes' Theorem with Law of Total Probability",
        fontsize=15,
        height_pt=46,
    )
    return [
        (
            "<div class='eyebrow'>Guided Sample · Probability &amp; Bayesian Inference · Page 1 of 3</div>"
            "<h1>Why a 99%-Accurate Test Can Still Be Mostly False Alarms</h1>"
            "<p>Consider a rare condition affecting <b>1 in 1,000</b> people in the general population. A well-validated screening test is <b>99% accurate</b>: it catches 99% of true cases and correctly clears 99% of healthy individuals (a 1% false-positive rate).</p>"
            "<p>Suppose you take the test during a routine checkup and receive a positive result. In a famous Harvard Medical School survey, nearly 80% of practicing physicians estimated the chance of actually having the condition at 95%–99%.</p>"
            "<p>Yet the true probability is <b>under 10%</b>.</p>"
            "<div class='pause-quote'>"
            "<div class='pause-label'>Pause for 5 seconds before turning the page</div>"
            "Skip the formulas for now. Picture <b>1,000 ordinary people</b> taking this test: roughly how many actually have the condition, and how many healthy people receive a false positive?"
            "</div>"
            "<div class='next-cue'>Hold your estimate and turn to Page 2 →</div>"
            "<div class='footer'>Lucern Guided Sample · Probability &amp; Bayesian Inference · Page 1</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Probability &amp; Bayesian Inference · Page 2 of 3</div>"
            "<h1>From Natural Frequencies to Bayes' Theorem</h1>"
            "<p>Out of 1,000 people, roughly <b>1</b> truly has the condition (and tests positive). Among the remaining <b>999</b> healthy individuals, a 1% false-positive rate produces about <b>10</b> false alarms. That leaves 11 positive results in total — only 1 of them real (<b>1 / 11 ≈ 9.0%</b>).</p>"
            "<p>In probability textbooks, this exact reasoning is compressed into the formal expression below:</p>"
            f"{eq_bayes_en}"
            "<div class='tool-guide'>"
            "<div class='tool-guide-title'>Unfamiliar symbols? Unpack them directly inside Lucern</div>"
            "Dense notation is where most readers stall when working through textbooks or papers.<br/>"
            "<b>Try it now:</b> click the <b>Snip</b> tool in the top bar (or the guided button above), drag a box over the equation, and choose <b>Ask AI</b> — Lucern maps each symbol straight back to the 1,000-person case on Page 1 without switching tabs or retyping LaTeX."
            "</div>"
            "<div class='next-cue'>After trying the formula snip, turn to Page 3 →</div>"
            "<div class='footer'>Lucern Guided Sample · Probability &amp; Bayesian Inference · Page 2</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Probability &amp; Bayesian Inference · Page 3 of 3</div>"
            "<h1>Framework: Base-Rate Neglect &amp; Bayesian Updating</h1>"
            "<p>Human intuition naturally locks onto salient test accuracy (99%) while ignoring the background <b>base rate</b>. Whenever healthy cases vastly outnumber true cases, even a small false-alarm rate multiplies across a huge pool and overwhelms real positives.</p>"
            "<h2>Two real-world applications</h2>"
            "<ul class='point-list'>"
            "<li><b>Confirmatory re-testing:</b> The first positive updates your prior from 0.1% to 9.0%. A second independent positive test immediately lifts the posterior from 9.0% to <b>90.8%</b> — explaining why medicine separates screening from confirmation.</li>"
            "<li><b>Spam filters &amp; anomaly detection:</b> Classifiers start from historical priors and apply the same Bayesian update rule as each new signal arrives.</li>"
            "</ul>"
            "<p>You have moved cleanly from case intuition to formal notation to transferable principle. Use the 3 paired drills below to lock it in.</p>"
            "<div class='footer'>Lucern Guided Sample · Probability &amp; Bayesian Inference · Page 3 of 3</div>"
        ),
    ]


def _humanities_pages(zh: bool) -> list[str]:
    if zh:
        eq_backdoor = _build_formula_html(
            r"P(Y \mid \operatorname{do}(X)) = \sum_{z} P(Y \mid X, Z = z)\,P(Z = z)",
            "P(Y | do(X)) = Σ<sub>z</sub> P(Y | X, Z = z) · P(Z = z)",
            "式 (1)  因果推断后门调整公式（Judea Pearl）",
            fontsize=15,
            height_pt=44,
        )
        return [
            (
                "<div class='eyebrow'>导读示例 · 因果推断与实证思辨 · 第 1 页 / 共 3 页</div>"
                "<h1>1949 年全美疯传「吃冰淇淋致小儿麻痹」：数据曲线几乎重合，真相却藏在别处</h1>"
                "<p>1949 年盛夏，全美爆发严重的小儿麻痹症（脊髓灰质炎）疫情。纽约卫生部门公布的一张统计图让无数家长毛骨悚然：每当全城冰淇淋销量飙升，儿童新增住院人数就同步冲顶，两条曲线几乎严丝合缝，相关系数高达 <b>r = 0.89</b>。</p>"
                "<p>一时间，「吃冷饮会诱发小儿麻痹」的说法在报纸和社区里迅速发酵。不少家长严令孩子远离冷饮，部分街区甚至施压撤掉了街角冰淇淋摊，指望靠禁售冷饮压下疫情。</p>"
                "<p>然而几周后新一批医院报表送回，所有人都愣住了——冷饮销量大幅回落，病房里的新增患儿曲线却<b>丝毫没有下降</b>。</p>"
                "<div class='pause-quote'>"
                "<div class='pause-label'>统计墙后的谜题</div>"
                "两条几乎严丝合缝贴在一起的真实统计曲线，为什么强行压低其中一条，另一条却纹丝不动？在右侧伴读里亲自做一次「禁售干预实验」，再翻到第 2 页看因果科学如何拆穿假象。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 因果推断与实证思辨 · 第 1 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 因果推断与实证思辨 · 第 2 页 / 共 3 页</div>"
                "<h1>禁售无效的幕后真凶：用因果公式切开「伪相关」</h1>"
                "<p>真正的推手其实是 <b>1949 年那场酷暑</b>：夏季高温一方面让人们大买冰淇淋消暑，另一方面促使大批儿童涌入拥挤的公共泳池与纳凉场所，大幅增加了病毒传播机会。冰淇淋与疫情之间根本没有因果关系，只是同一个幕后因素催生出的「双胞胎伪相关」。把气温固定在同一区间内对比，两者的关联立刻归零。</p>"
                "<p>为了把「被动观察到的相关」与「主动干预后的真实因果」彻底分开，图灵奖得主 Judea Pearl 提出了著名的后门调整公式：</p>"
                f"{eq_backdoor}"
                "<div class='tool-guide'>"
                "<div class='tool-guide-title'>第一次见 do(X) 这样的记号？用 Lucern 当场拆解</div>"
                "跨学科阅读论文或专著时，最耗时间的往往是查清一个陌生符号的确切含义。<br/>"
                "<b>试一试：</b>点击上方工具栏的<b>「框选」</b>图标，直接拖选上方公式并点击<b>「问 AI 讲懂」</b>——系统会把 X、Y、Z 与 do(X) 逐一对应回 1949 年「冰淇淋与小儿麻痹」案例。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 因果推断与实证思辨 · 第 2 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 因果推断与实证思辨 · 第 3 页 / 共 3 页</div>"
                "<h1>框架提炼：混杂变量与控制对照</h1>"
                "<p>像「气温」这样同时影响原因候选（X）与结果（Y）的第三方因素，称为<b>混杂变量（Confounder）</b>。现实舆论和商业报告里最常见的逻辑滑坡，就是把观察数据里的「伴随发生」直接当成「干预有效」。</p>"
                "<h2>阅读实证文章时的两个检验问题</h2>"
                "<ul class='point-list'>"
                "<li><b>是否存在共同上游原因？</b>例如「家里藏书越多、孩子成绩越好」，背后的家庭教育投入与阅读环境往往是更关键的混杂变量。</li>"
                "<li><b>是否做过分层控制或随机对照？</b>只有在控制混杂变量 Z（或通过随机分组切断 Z 对 X 的影响）之后，数据才能真正支持因果结论。</li>"
                "</ul>"
                "<p>现在你已经走完「历史悬案 → 因果公式拆解 → 实证辨析框架」三步，随时可以用 3 道自测题检验掌握程度。</p>"
                "<div class='footer'>Lucern 导读示例 · 因果推断与实证思辨 · 第 3 页（共 3 页）</div>"
            ),
        ]

    eq_backdoor_en = _build_formula_html(
        r"P(Y \mid \operatorname{do}(X)) = \sum_{z} P(Y \mid X, Z = z)\,P(Z = z)",
        "P(Y | do(X)) = Σ<sub>z</sub> P(Y | X, Z = z) · P(Z = z)",
        "Eq. (1)  Pearl's Backdoor Adjustment Formula",
        fontsize=15,
        height_pt=44,
    )
    return [
        (
            "<div class='eyebrow'>Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 1 of 3</div>"
            "<h1>When Ice Cream Sales Track Drownings: What Went Wrong?</h1>"
            "<p>A coastal city audits ten years of monthly municipal records and uncovers a remarkably tight statistical pattern: whenever ice cream sales spike, beach drowning rescues climb in lockstep, with a correlation of <b>r = 0.89</b>.</p>"
            "<p>The numbers are accurate and the sample spans a decade. Yet if someone waved this chart at a city council hearing and proposed restricting beachside ice cream stands to save lives, you would immediately sense a flaw.</p>"
            "<p>The data are real and the correlation is strong — so why does the policy conclusion collapse?</p>"
            "<div class='pause-quote'>"
            "<div class='pause-label'>Pause for 5 seconds before turning the page</div>"
            "Before naming any statistical term, ask what hidden third factor in the real world pushes up both ice cream consumption and swimming at the exact same time."
            "</div>"
            "<div class='next-cue'>Hold your answer and turn to Page 2 →</div>"
            "<div class='footer'>Lucern Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 1</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 2 of 3</div>"
            "<h1>From Summer Heat to Causal Adjustment</h1>"
            "<p>The hidden driver is <b>ambient temperature</b>. Hot summer days push up both ice cream demand and beach attendance. Once you compare only days with the same temperature (say, 30°C), the link between ice cream and drownings disappears.</p>"
            "<p>In modern causal inference, Judea Pearl formalized this separation between passive observation and active intervention with the backdoor adjustment formula:</p>"
            f"{eq_backdoor_en}"
            "<div class='tool-guide'>"
            "<div class='tool-guide-title'>First time seeing do(X) notation? Unpack it in place</div>"
            "Cross-disciplinary reading slows down most when unfamiliar notation interrupts your flow.<br/>"
            "<b>Try it now:</b> click <b>Snip</b> in the top bar, drag over the formula above, and click <b>Ask AI</b> — Lucern maps X, Y, Z, and do(X) straight back to the Page 1 ice-cream case without leaving the page."
            "</div>"
            "<div class='next-cue'>After trying the formula snip, turn to Page 3 →</div>"
            "<div class='footer'>Lucern Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 2</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 3 of 3</div>"
            "<h1>Framework: Confounders &amp; Controlled Comparison</h1>"
            "<p>A third factor like temperature that influences both the candidate cause (X) and the outcome (Y) is a <b>confounder</b>. Treating raw correlation as causal leverage is one of the most common errors in media headlines and business reports.</p>"
            "<h2>Two checkpoints when reading empirical claims</h2>"
            "<ul class='point-list'>"
            "<li><b>Ask what sits upstream:</b> When studies link home library size to exam scores, family resources and habits often drive both.</li>"
            "<li><b>Look for stratification or randomization:</b> Only after adjusting for Z (or randomizing X) does an observed gap measure real causal impact.</li>"
            "</ul>"
            "<p>Use the 3 paired self-check drills below to test your causal reasoning right away.</p>"
            "<div class='footer'>Lucern Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 3 of 3</div>"
        ),
    ]


def _exam_cert_pages(zh: bool) -> list[str]:
    if zh:
        eq_marginal = _build_formula_html(
            r"\Delta \Pi = (MR - MC) \cdot \Delta Q - \Delta FC > 0",
            "ΔΠ = (MR − MC) · ΔQ − ΔFC > 0",
            "式 (1)  增量利润与边际贡献判据（ΔΠ：净利变化，MR：单座新增收入，MC：单座新增成本，ΔFC：固定成本变化）",
            fontsize=15,
            height_pt=38,
        )
        return [
            (
                "<div class='eyebrow'>导读示例 · 边际决策与商业逻辑 · 第 1 页 / 共 3 页</div>"
                "<h1>1962 年，一家航司靠「每张倒贴 601 元的票」反超全美同行</h1>"
                "<p>1962 年冬，丹佛总部会议室里爆发了一场激烈的争吵。美国大陆航空（Continental Airlines）半数夜间红眼航班空着大片座位，总裁罗伯特·西克斯决定在起飞前一小时，把最后 12 个空位按 <b>199 元/张</b> 的极低价放给候补乘客。</p>"
                "<p>财务总监当场拍桌反对，摊开厚厚的总成本表：一架 200 座客机执飞单程，航油、机组、起降费与折旧固定高达 <b>16 万元</b>——折算每个座位均摊成本 <b>800 元</b>。「放 199 元的票，岂不是每卖一张就倒贴 601 元，越飞越亏？」</p>"
                "<p>西克斯盯着停机坪上即将滑行的波音 707，只确认了一个数字：多载一位乘客，实际新增的配餐与微量航油只有 <b>50 元</b>。他力排众议签了字——次年全美同行大面积亏损，大陆航空却凭这批「账面必亏的机票」多挣出数百万美元利润，震惊华尔街。</p>"
                "<div class='pause-quote'>"
                "<div class='pause-label'>会议室里的分歧</div>"
                "财务总监的成本表算得一分不差，为什么现实账本却狠狠打了他的脸？在右侧伴读里先替西克斯拍一次板、拖一拖票价滑块，再翻到第 2 页看那条改写航空史的增量方程。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 边际决策与商业逻辑 · 第 1 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 边际决策与商业逻辑 · 第 2 页 / 共 3 页</div>"
                "<h1>财务总监算错的那一步：拆解边际决策公式</h1>"
                "<p>那晚起飞前，16 万元的航油与机组费用已经板上钉钉，空着飞去芝加哥也不会少花一分钱。而每多放出一张 199 元特价票，只额外支出 50 元配餐与油耗，反而让整趟航班<b>多净赚 149 元</b>——12 个空位合计多带回 <b>1,788 元</b> 纯现金结余。</p>"
                "<p>在微观经济学与管理会计中，西克斯当晚的直觉被写成下面这条增量利润判据：</p>"
                f"{eq_marginal}"
                "<div class='tool-guide'>"
                "<div class='tool-guide-title'>对着积分与缩写符号有点晕？用 Lucern 当场拆解</div>"
                "经济、金融与财会教材里常把简单直觉写成紧凑公式，一眼看过去容易发怵。<br/>"
                "<b>试一试：</b>点击上方工具栏的<b>「框选」</b>图标，直接拖选上方公式并点击<b>「问 AI 讲懂」</b>——系统会把 ΔΠ、MR、MC、ΔFC 逐一对应回 1962 年大陆航空的真实数字。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 边际决策与商业逻辑 · 第 2 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 边际决策与商业逻辑 · 第 3 页 / 共 3 页</div>"
                "<h1>框架提炼：沉没成本无关性与现实边界</h1>"
                "<p>理性商业决策只面向未来变化：已经发生且无法收回的固定开支属于<b>沉没成本（Sunk Cost）</b>，在公式中对应 ΔFC = 0，因此不该用来捆绑眼前的增量选择；真正决定盈亏的，是<b>边际收益是否大于边际成本</b>。</p>"
                "<h2>把模型放回真实商业世界时的两道边界</h2>"
                "<ul class='point-list'>"
                "<li><b>价格锚点与渠道隔离：</b>航空公司之所以只在临起飞或通过不透明渠道放出特价票，是为了防止原本愿付 1,200 元的商旅客户集体等待甩卖，导致整体平均票价塌方。</li>"
                "<li><b>长期固定成本仍须覆盖：</b>边际定价适用于消化「闲置产能」，但长期经营仍必须靠主力客群的贡献毛利覆盖全部 16 万元固定支出。</li>"
                "</ul>"
                "<p>至此，你已完成「历史商业悬案 → 增量公式拆解 → 现实边界提炼」的完整闭环，随时可以做 3 道实战自测检验理解。</p>"
                "<div class='footer'>Lucern 导读示例 · 边际决策与商业逻辑 · 第 3 页（共 3 页）</div>"
            ),
        ]

    eq_marginal_en = _build_formula_html(
        r"\Delta \Pi = (MR - MC) \cdot \Delta Q - \Delta FC > 0",
        "ΔΠ = (MR − MC) · ΔQ − ΔFC > 0",
        "Eq. (1)  Incremental Profit Condition (ΔΠ: net profit change, MR: marginal revenue, MC: marginal cost, ΔFC: fixed cost change)",
        fontsize=15,
        height_pt=38,
    )
    return [
        (
            "<div class='eyebrow'>Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 1 of 3</div>"
            "<h1>Why Airlines Sell $800-Average Seats for $199 Before Takeoff</h1>"
            "<p>A 200-seat commercial flight costs <b>$160,000</b> to operate in fuel, crew, landing fees, and aircraft depreciation — an average cost of <b>$800 per seat</b>.</p>"
            "<p>One hour before boarding, 12 seats remain empty. A standby channel offers to fill all 12 seats at <b>$199 each</b>. Carrying one additional passenger adds only <b>$50</b> in catering, handling, and marginal fuel burn.</p>"
            "<p>Everyday intuition says selling below $800 loses $601 per ticket — yet airlines routinely accept the offer.</p>"
            "<div class='pause-quote'>"
            "<div class='pause-label'>Pause for 5 seconds before turning the page</div>"
            "If those 12 seats depart empty, does the $160,000 operating bill shrink by a single dollar? Does selling the 12 tickets raise or lower the flight's total net profit?"
            "</div>"
            "<div class='next-cue'>Hold your judgment and turn to Page 2 →</div>"
            "<div class='footer'>Lucern Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 1</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 2 of 3</div>"
            "<h1>From Empty Seats to the Incremental Profit Equation</h1>"
            "<p>Before takeoff, the $160,000 flight cost is already committed whether those seats are occupied or not. Accepting $199 against $50 of extra cost adds <b>+$149 net profit per seat</b> — $1,788 more cash on the bottom line.</p>"
            "<p>In microeconomics and managerial accounting, incremental go/no-go decisions follow the formal condition below:</p>"
            f"{eq_marginal_en}"
            "<div class='tool-guide'>"
            "<div class='tool-guide-title'>Compact economics notation? Unpack it right on the page</div>"
            "Textbooks often compress simple commercial intuition into dense integrals and shorthand.<br/>"
            "<b>Try it now:</b> click <b>Snip</b> in the top bar, drag over the equation above, and click <b>Ask AI</b> — Lucern links ΔΠ, MR, MC, and ΔFC directly back to the flight numbers on Page 1."
            "</div>"
            "<div class='next-cue'>After trying the formula snip, turn to Page 3 →</div>"
            "<div class='footer'>Lucern Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 2</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 3 of 3</div>"
            "<h1>Framework: Sunk-Cost Irrelevance &amp; Real-World Limits</h1>"
            "<p>Sound decisions look strictly at incremental change: committed fixed costs are <b>sunk</b> (ΔFC = 0) and should not block profitable spare-capacity sales whenever marginal revenue exceeds marginal cost.</p>"
            "<h2>Two commercial boundaries to keep in mind</h2>"
            "<ul class='point-list'>"
            "<li><b>Fence against cannibalization:</b> Airlines restrict discounts to last-minute or opaque channels so full-fare business travelers do not wait for fire-sale prices.</li>"
            "<li><b>Long-run cost recovery:</b> Marginal pricing maximizes spare capacity, while core demand must still cover total fixed operating costs over time.</li>"
            "</ul>"
            "<p>Use the 3 paired drills below to lock in the distinction between average, fixed, and marginal cost.</p>"
            "<div class='footer'>Lucern Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 3 of 3</div>"
        ),
    ]


BUILDERS = {
    "stem_math": _stem_math_pages,
    "humanities_reading": _humanities_pages,
    "exam_cert": _exam_cert_pages,
}


def build_workbooks(directory: Path, previews_path: Path) -> None:
    from pypdf import PdfReader, PdfWriter

    from deeptutor.services.practice.sample_packs import SAMPLE_PACK_SPECS

    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sample-workbooks-", dir=directory) as temp:
        stage = Path(temp)
        jobs = []
        for name, builder in BUILDERS.items():
            for language in ("en", "zh"):
                jobs.append({
                    "name": name,
                    "language": language,
                    "pages": builder(language == "zh"),
                    "highlight": SAMPLE_PACK_SPECS[name][f"starter_highlight_{language}"][0],
                    "printed": str(stage / f"{name}-{language}.printed.pdf"),
                })

        helper = Path(__file__).with_name("render_sample_workbooks.cjs")
        rendered = subprocess.run(
            ["node", str(helper)], input=json.dumps({"css": _PAGE_CSS, "jobs": jobs}),
            encoding="utf-8", stdout=subprocess.PIPE, check=True,
        )
        layouts = json.loads(rendered.stdout)
        previews = {}
        products = []
        for job, layout in zip(jobs, layouts, strict=True):
            name, language = job["name"], job["language"]
            pdf = stage / f"{name}-{language}.pdf"
            # Copy the pages to omit Chromium's varying print timestamps. Each
            # authored page has the historical 595 x 842 pt box and an outline entry.
            writer = PdfWriter()
            try:
                with Path(job["printed"]).open("rb") as src:
                    reader = PdfReader(src)
                    if len(reader.pages) != 3 or len(layout["headings"]) != 3:
                        raise ValueError(f"{pdf.name}: expected three authored pages")
                    for index, page in enumerate(reader.pages):
                        writer.add_page(page).scale_to(595, 842)
                        writer.add_outline_item(layout["headings"][index], index)
                    writer.write(pdf)
            finally:
                writer.close()
            write_prepared_assets(stage, name, language, layout, previews)
            products.extend([pdf, pdf.with_suffix(".pages.json")])

        preview = stage / "sample-workbooks.json"
        preview.write_text(json.dumps(previews, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        for product in products:
            product.replace(directory / product.name)
        previews_path.parent.mkdir(parents=True, exist_ok=True)
        preview.replace(previews_path)


def _anchor_quote(page_text: str, quote: str, filename: str) -> str:
    """Keep authored spacing where separate printed glyph runs form the starter quote."""
    if quote in page_text:
        return page_text
    offsets = [i for i, char in enumerate(page_text) if not char.isspace()]
    glyphs = "".join(page_text[i] for i in offsets)
    wanted = "".join(quote.split())
    start = glyphs.find(wanted)
    if start < 0 or glyphs.find(wanted, start + 1) >= 0:
        raise ValueError(
            f"{filename}: cannot locate the starter quote {quote!r} in page-one text "
            f"({len(page_text)} characters): {page_text[:1400]!r}"
        )
    return page_text[:offsets[start]] + quote + page_text[offsets[start+len(wanted)-1] + 1:]


def write_prepared_assets(directory, name, language, layout, previews):
    from deeptutor.reading.extract import extract_material
    from deeptutor.services.practice.sample_packs import SAMPLE_PACK_SPECS

    pdf = directory / f"{name}-{language}.pdf"
    digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
    extracted = extract_material(pdf)
    for index, (heading, text) in enumerate(zip(layout["headings"], extracted.units, strict=True), 1):
        native = "".join(unicodedata.normalize("NFKC", text).split())
        if "".join(unicodedata.normalize("NFKC", heading).split()) not in native:
            raise ValueError(f"{pdf.name}: printed heading is missing from native text on page {index}")
    spec = SAMPLE_PACK_SPECS[name]
    quote = spec[f"starter_highlight_{language}"][0]
    paragraphs = layout["paragraphs"]
    if not any(quote in p for p in paragraphs):
        raise ValueError(f"{pdf.name}: the starter highlight is missing from the source HTML")
    units = [_anchor_quote(extracted.units[0], quote, pdf.name), *extracted.units[1:]]
    data = {
        "sha256": digest,
        "units": units,
        "title": extracted.title,
        "extractor": extracted.extractor,
        "outline": [row.to_dict() for row in extracted.outline],
        "unit_refs": [row.to_dict() for row in extracted.unit_refs],
        "scan_empty_pages": extracted.scan_empty_pages,
        "garbled_text_pages": extracted.garbled_text_pages,
        "formula_review_pages": extracted.formula_review_pages,
    }
    pdf.with_suffix(".pages.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    previews.setdefault(name, {})[language] = {
        "title": spec[f"title_{language}"].removeprefix("【体验包】").removeprefix("[Sample] "),
        "heading": layout["headings"][0],
        "paragraphs": paragraphs,
        "highlight": quote,
        "reflection": layout["reflection"],
        "sha256": digest,
    }


def main():
    source_root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(source_root))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, help="Keep PDFs, page profiles and the preview index together.")
    output = parser.parse_args().output_dir
    if output is not None:
        output = output.resolve()
        build_workbooks(output, output / "sample-workbooks.json")
    else:
        build_workbooks(
            source_root / "deeptutor/services/practice/assets",
            source_root / "web/lib/sample-workbooks.json",
        )


if __name__ == "__main__":
    main()

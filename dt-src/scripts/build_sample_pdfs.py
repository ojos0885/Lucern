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
                "<h1>筛查呈阳性，该看哪一群人？</h1>"
                "<p>这是一道用假设数据做的概率题。每 1,000 人中有 1 人患有某种疾病。</p>"
                "<p>筛查有两种表现。患病的人中，99% 会检出阳性。未患病的人中，也有 1% 会被误报为阳性。</p>"
                "<p>随机抽出一张化验单，翻开看到阳性。这位受检者真正患病的概率有多大？</p>"
                "<div class='pause-quote'>"
                "<div class='pause-label'>先估一估</div>"
                "在纸上画一个圈，代表所有阳性报告。哪些人会进入这个圈？先记下你的猜想，再翻页核对。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 概率直觉与贝叶斯推断 · 第 1 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 概率直觉与贝叶斯推断 · 第 2 页 / 共 3 页</div>"
                "<h1>用人数看清分母</h1>"
                "<p>想象 100,000 人参加筛查。按题设，100 人患病，其中约 <b>99</b> 人检出阳性。另有 99,900 人未患病，其中约 <b>999</b> 人也会拿到阳性报告。</p>"
                "<p>现在只看圈里的 1,098 人。真正患病的占 99 ÷ 1,098 ≈ <b>9.0%</b>。那个醒目的 99% 用的是另一个分母，即所有患病的人。</p>"
                f"{eq_bayes}"
                "<div class='tool-guide'>"
                "<div class='tool-guide-title'>把人数放回公式</div>"
                "D 表示患病，+ 表示阳性。分母里相加的两项，分别对应真阳性和假阳性在全体受检者中的比例。<br/>"
                "如果把 1% 的误报率降到一半，哪一项会变小？可以框选公式，逐项核对。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 概率直觉与贝叶斯推断 · 第 2 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 概率直觉与贝叶斯推断 · 第 3 页 / 共 3 页</div>"
                "<h1>再测一次，答案还一样吗？</h1>"
                "<p>第一次筛查前，患病比例是 0.1%。第一次阳性后，接下来关心的是这 1,098 人。第二次计算就从这群人出发。</p>"
                "<h2>把一个假设说清楚</h2>"
                "<ul class='point-list'>"
                "<li><b>误差彼此独立时。</b> 假设在患病和未患病两组内，两次结果分别条件独立，且两次检出率、误报率相同。两次均阳性时，所求比例约为 98.01 ÷ (98.01 + 9.99) ≈ 90.8%。这里用的是期望人数。</li>"
                "<li><b>误差有共同来源时。</b> 若两次都受同一干扰，第一次误报的人更容易再次误报。上面的乘法就没有了依据。</li>"
                "</ul>"
                "<p>换个场景，邮件过滤器连续发出两次警告。你会先查两次警告用了哪些证据？</p>"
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
            "<h1>Which group does a positive result put you in?</h1>"
            "<p>In this hypothetical screening exercise, 1 person in 1,000 has a condition.</p>"
            "<p>The test flags 99% of people who have the condition. It also flags 1% of people who do not have it.</p>"
            "<p>Choose one report at random. It is positive. How likely is a true case?</p>"
            "<div class='pause-quote'>"
            "<div class='pause-label'>Make a prediction</div>"
            "Draw a circle for all the positive reports. Who gets into the circle? Write down your estimate before turning the page."
            "</div>"
            "<div class='next-cue'>Hold your estimate and turn to Page 2 →</div>"
            "<div class='footer'>Lucern Guided Sample · Probability &amp; Bayesian Inference · Page 1</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Probability &amp; Bayesian Inference · Page 2 of 3</div>"
            "<h1>Count the positive reports</h1>"
            "<p>Picture 100,000 people. Of the 100 who have the condition, about <b>99</b> test positive. Of the 99,900 who do not, about <b>999</b> also test positive.</p>"
            "<p>Of the 1,098 positive reports, 99 are true positives. That gives 99 ÷ 1,098 ≈ <b>9.0%</b>. The original 99% used a different denominator, the people who have the condition.</p>"
            f"{eq_bayes_en}"
            "<div class='tool-guide'>"
            "<div class='tool-guide-title'>Read the denominator</div>"
            "D stands for the condition and + for a positive result. The two terms below the line correspond to true and false positives as shares of the whole group.<br/>"
            "Which term would shrink if the false-positive rate fell by half? Select the formula to check."
            "</div>"
            "<div class='next-cue'>Test the assumptions on Page 3 →</div>"
            "<div class='footer'>Lucern Guided Sample · Probability &amp; Bayesian Inference · Page 2</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Probability &amp; Bayesian Inference · Page 3 of 3</div>"
            "<h1>What changes after a second test?</h1>"
            "<p>The first positive puts us in a group of 1,098 people. That group is the starting point for another calculation.</p>"
            "<h2>Check the assumption before multiplying</h2>"
            "<ul class='point-list'>"
            "<li><b>Independent errors.</b> Suppose the rates stay the same and results are independent within each of the two groups. Among those positive twice, the expected counts give 98.01 ÷ (98.01 + 9.99) ≈ 90.8%.</li>"
            "<li><b>Shared errors.</b> If the same interference can trigger both false alarms, a second positive provides less new evidence. The calculation above no longer applies.</li>"
            "</ul>"
            "<p>Think of a spam filter that flags the same email twice. What would you check before trusting the second warning?</p>"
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
                "<h1>冰淇淋卖得多，海滩救援也多？</h1>"
                "<p>假设一座海滨小城记录了每天的冰淇淋销量和海滩救援次数。把两列数字画出来，两条曲线常在同一天抬头。</p>"
                "<p>样本里，两者的相关系数为 r = 0.89。有人据此提议暂停销售冰淇淋，看看能不能减少救援。</p>"
                "<p>如果明天暂停销售，只凭这份表格，能判断救援次数会怎样变化吗？</p>"
                "<div class='pause-quote'>"
                "<div class='pause-label'>给表格加一列</div>"
                "想一想，什么情况会让人既想买冰淇淋，又想下海游泳？把这个因素写在第三列。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 因果推断与实证思辨 · 第 1 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 因果推断与实证思辨 · 第 2 页 / 共 3 页</div>"
                "<h1>把相似的日子放在一起比较</h1>"
                "<p>假设天气越热，买冰淇淋和下海的人都越多。就算冰淇淋对救援次数没有直接影响，这两列数字也会一起升高。气温是一个可能的<b>混杂变量</b>。</p>"
                "<p>可以先按气温分组，在组内比较不同销量下的救援情况，再按各组在全部日子中的占比加权。若气温足以控制混杂、各组有可比数据且干预定义明确，下面的调整才有因果解释。</p>"
                f"{eq_backdoor}"
                "<div class='tool-guide'>"
                "<div class='tool-guide-title'>读懂 do(X)</div>"
                "X 代表销量，Y 代表救援次数，Z 代表气温。观察没有销量的日子，可能恰好选中了冷天。<br/>"
                "主动把销量设为零，却不会自动把天气变冷。框选公式，找出保留原有气温分布的那一项。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 因果推断与实证思辨 · 第 2 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 因果推断与实证思辨 · 第 3 页 / 共 3 页</div>"
                "<h1>怎样判断一条因果主张？</h1>"
                "<p>在互动模型里，气温决定两组数字，销量并不影响救援。保持气温不变，切换售卖状态，救援次数就不会变。这是模型的设定，现实资料可能支持其他解释。</p>"
                "<h2>再问两个问题</h2>"
                "<ul class='point-list'>"
                "<li><b>还有共同原因吗？</b> 节假日可能既带来更多顾客，也带来更多游泳者。只比较同温度的日子，仍然可能混入客流差别。</li>"
                "<li><b>有可比的日子吗？</b> 如果高温天从未停卖过，现有表格就缺少高温下的对照。公式无法补出未观察到的数据。</li>"
                "</ul>"
                "<p>换成一个学习问题，家里藏书多的学生平均成绩更高。你想给这张表加哪一列？</p>"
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
            "<h1>Can ice cream sales predict beach rescues?</h1>"
            "<p>Imagine a seaside town recording daily ice cream sales and beach rescues. The two lines on its chart often rise together.</p>"
            "<p>In these fictional data, the correlation is r = 0.89. Someone suggests closing the ice cream stands to reduce rescues.</p>"
            "<p>If the stands close tomorrow, what can the chart alone tell us about the number of rescues?</p>"
            "<div class='pause-quote'>"
            "<div class='pause-label'>Add one column</div>"
            "What might make people want both an ice cream and a swim? Add that factor as a third column."
            "</div>"
            "<div class='next-cue'>Hold your answer and turn to Page 2 →</div>"
            "<div class='footer'>Lucern Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 1</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 2 of 3</div>"
            "<h1>Compare similar days</h1>"
            "<p>Suppose heat draws people to the stands and into the sea. The two counts can rise together even if sales have no direct effect on rescues. Temperature is a possible <b>confounder</b>.</p>"
            "<p>Group days by temperature. Compare sales levels within each group, then weight the groups by their original frequencies. A causal reading requires adequate control of confounding, comparable observations and a well-defined intervention.</p>"
            f"{eq_backdoor_en}"
            "<div class='tool-guide'>"
            "<div class='tool-guide-title'>Read do(X)</div>"
            "X is sales, Y is rescues and Z is temperature. Selecting days with no sales might select mostly cold days.<br/>"
            "Setting sales to zero does not change the weather. Which term in the formula keeps the original distribution of temperatures?"
            "</div>"
            "<div class='next-cue'>Test the assumptions on Page 3 →</div>"
            "<div class='footer'>Lucern Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 2</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Causal Inference &amp; Empirical Reasoning · Page 3 of 3</div>"
            "<h1>What would make the comparison convincing?</h1>"
            "<p>In the simulation, temperature drives both totals and there is no link from sales to rescues. Closing the stands leaves rescues unchanged. That is an assumption of the simulation. The chart alone cannot establish it.</p>"
            "<h2>Look for two gaps</h2>"
            "<ul class='point-list'>"
            "<li><b>Other common causes.</b> Holidays can increase the number of shoppers and swimmers. Matching days on temperature alone may leave a difference in crowd size.</li>"
            "<li><b>Missing comparisons.</b> If the stands were open on every hot day, the records have no hot days with closed stands for comparison.</li>"
            "</ul>"
            "<p>Try a new example. Students with more books at home have higher average scores. Which extra column would you ask for?</p>"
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
                "<h1>还有 12 个空座，要卖 199 元的候补票吗？</h1>"
                "<p>假设一架 200 座客机已经确定起飞。这趟航班原有的支出为 16 万元，折算每个座位均摊成本 800 元。</p>"
                "<p>离登机还有一小时，剩下 12 个座位无人预订。现在有 12 位乘客愿意各付 199 元候补。多载一人会多花 50 元，用于配餐和额外航油。</p>"
                "<p>假定不会再有人买全价票，候补也不影响已售票价。和让座位空着相比，接下这笔订单会让这趟航班多赚还是少赚？</p>"
                "<div class='pause-quote'>"
                "<div class='pause-label'>试着记两笔账</div>"
                "先写下空着飞时要付的钱，再写下坐满时要付的钱。哪些数字两边都有？"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 边际决策与商业逻辑 · 第 1 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 边际决策与商业逻辑 · 第 2 页 / 共 3 页</div>"
                "<h1>两张账单，只看差额</h1>"
                "<p>不卖候补票，航班仍然要飞。卖出 12 张后，票款多收 12 × 199 = 2,388 元，配餐和航油多花 12 × 50 = 600 元。原有的 16 万元在两张账上相同。</p>"
                "<p>两者相减，利润增加 <b>1,788 元</b>。这是两种方案的差额。要判断整趟航班是否盈利，还要知道已售机票的收入。</p>"
                f"{eq_marginal}"
                "<div class='tool-guide'>"
                "<div class='tool-guide-title'>把数字代入公式</div>"
                "每个空座带来的新增收入 MR 为 199 元，新增成本 MC 为 50 元。售出数量 ΔQ 为 12，固定支出的变化 ΔFC 为 0。<br/>"
                "把票价调到 50 元，两张账单的利润相差多少？再向下调一点，看看差额的符号。"
                "</div>"
                "<div class='footer'>Lucern 导读示例 · 边际决策与商业逻辑 · 第 2 页</div>"
            ),
            (
                "<div class='eyebrow'>导读示例 · 边际决策与商业逻辑 · 第 3 页 / 共 3 页</div>"
                "<h1>如果明天有人愿意买全价票呢？</h1>"
                "<p>刚才的结论依赖一个条件，空座没有别的买主。若有一位乘客愿意稍后付 1,200 元买最后一个座位，今天就卖掉它，还会放弃另一笔收入。</p>"
                "<h2>两种容易混淆的成本</h2>"
                "<ul class='point-list'>"
                "<li><b>沉没成本。</b> 已付且无法收回的支出不会因眼前的选择改变。固定费用未必都已沉没，能退的订金仍值得比较。</li>"
                "<li><b>机会成本。</b> 卖掉最后一个空座，就失去了把这个座位卖给另一位乘客的机会。这项代价取决于其他选择。</li>"
                "</ul>"
                "<p>换到航季开始前，航班还可以取消。此时，两张账单上的 16 万元还会相同吗？</p>"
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
            "<h1>Would you sell the last 12 seats for $199 each?</h1>"
            "<p>Imagine a 200-seat plane that will fly as scheduled. The original operating bill is $160,000. That averages $800 per seat.</p>"
            "<p>An hour before boarding, 12 seats are empty. Twelve standby passengers will pay $199 each. Meals and extra fuel cost $50 per additional passenger.</p>"
            "<p>Assume no more full-fare customers will arrive and existing fares are unaffected. How would taking this offer change profit compared with leaving those seats empty?</p>"
            "<div class='pause-quote'>"
            "<div class='pause-label'>Write two bills</div>"
            "List the costs if the seats stay empty. Now list them if the plane fills up. Which numbers appear on both bills?"
            "</div>"
            "<div class='next-cue'>Hold your judgment and turn to Page 2 →</div>"
            "<div class='footer'>Lucern Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 1</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 2 of 3</div>"
            "<h1>Subtract one bill from the other</h1>"
            "<p>Selling the seats adds 12 × $199 = $2,388 in revenue and 12 × $50 = $600 in costs. Both bills include the original $160,000.</p>"
            "<p>The difference is <b>$1,788 more profit</b>. We still need the revenue from the other tickets to know whether the flight as a whole made money.</p>"
            f"{eq_marginal_en}"
            "<div class='tool-guide'>"
            "<div class='tool-guide-title'>Put the figures into the formula</div>"
            "Each ticket adds $199 in revenue (MR) and $50 in cost (MC). The change in quantity is 12 and the change in fixed costs is zero.<br/>"
            "Move the fare to $50. What happens to the difference? Try a slightly lower fare."
            "</div>"
            "<div class='next-cue'>Test the assumptions on Page 3 →</div>"
            "<div class='footer'>Lucern Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 2</div>"
        ),
        (
            "<div class='eyebrow'>Guided Sample · Marginal Decisions &amp; Commercial Logic · Page 3 of 3</div>"
            "<h1>What if a full-fare customer arrives later?</h1>"
            "<p>Our calculation assumed no other buyers. If someone would pay $1,200 for the last seat later, selling it now gives up that alternative.</p>"
            "<h2>Two costs worth distinguishing</h2>"
            "<ul class='point-list'>"
            "<li><b>Sunk cost.</b> A past payment that cannot be recovered is the same under either decision. A fixed cost might still be avoidable, such as a refundable deposit.</li>"
            "<li><b>Opportunity cost.</b> Giving up another buyer has a cost that depends on what that buyer would have paid and what it would cost to serve them.</li>"
            "</ul>"
            "<p>Move the decision back to the start of the season, when the flight could be cancelled. Would both bills still include the same $160,000?</p>"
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

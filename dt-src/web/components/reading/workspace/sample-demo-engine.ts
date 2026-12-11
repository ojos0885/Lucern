"use client";

import type { SampleKind } from "./sample-material-helpers";
import {
  SAMPLE_DEMO_ASK_EVENT,
  consumeRecentSampleDemoAsk,
  publishSampleDemoAsk,
  useHasConfiguredModel,
  type DemoActionKind,
  type SampleDemoAskDetail,
} from "./sample-demo-events";

export {
  SAMPLE_DEMO_ASK_EVENT,
  consumeRecentSampleDemoAsk,
  publishSampleDemoAsk,
  useHasConfiguredModel,
  type DemoActionKind,
  type SampleDemoAskDetail,
};

export interface SampleDemoQuiz {
  prompt: string;
  options: string[];
  correctIndex: number;
  explanation: string;
}

export interface SampleDemoTurn {
  id: string;
  role: "user" | "assistant";
  quote?: string;
  locator?: number;
  actionLabel?: string;
  text: string;
  citations?: number[];
  cardPayload?: { question: string; answer: string };
  offTopicHint?: boolean;
  quiz?: SampleDemoQuiz;
}

export function detectDemoActionKind(prompt: string, explicit?: DemoActionKind): DemoActionKind {
  if (explicit) return explicit;
  const lower = (prompt || "").toLowerCase();
  if (/翻译|translate/.test(lower)) return "translate";
  if (/引导|一步步|step by step|guide me|不直接给答案/.test(lower)) return "guide";
  if (/出题|自测|quiz/.test(lower)) return "quiz";
  if (/解释|explain/.test(lower)) return "explain";
  return "ask";
}

export function getSampleDemoStarters(
  kind: SampleKind,
  lang: "zh" | "en",
): Array<{ label: string; prompt: string; locator: number; action: DemoActionKind }> {
  if (kind === "stem") {
    return lang === "zh"
      ? [
          {
            label: "为什么 99% 准确率还会不到 10%？",
            prompt: "为什么 99% 准确的体检报告，测出阳性后真正患病的概率还不到 10%？",
            locator: 1,
            action: "explain",
          },
          {
            label: "用苏格拉底方式带我推一遍二次复检",
            prompt: "用引导式提问带我一步步推导：第二次独立复检阳性后，概率怎么跃升到 90.8%？",
            locator: 3,
            action: "guide",
          },
          {
            label: "给我出 1 道本页即时微测",
            prompt: "围绕贝叶斯基率效应，给我出 1 道即时自测题",
            locator: 2,
            action: "quiz",
          },
        ]
      : [
          {
            label: "Why is a 99%-accurate positive under 10%?",
            prompt: "Explain why a 99%-accurate screening test still yields under 10% true disease probability.",
            locator: 1,
            action: "explain",
          },
          {
            label: "Guide me through the second-test update",
            prompt: "Guide me step by step through how an independent second positive updates 9.0% to 90.8%.",
            locator: 3,
            action: "guide",
          },
          {
            label: "Quiz me on base-rate neglect",
            prompt: "Quiz me on this page about base-rate neglect.",
            locator: 2,
            action: "quiz",
          },
        ];
  }

  if (kind === "humanities") {
    return lang === "zh"
      ? [
          {
            label: "为什么冰淇淋销量和病例强相关却不是因果？",
            prompt: "请解释为什么 1949 年冰淇淋销量和小儿麻痹病例同步上涨，禁售却毫无效果？",
            locator: 1,
            action: "explain",
          },
          {
            label: "do(X) 和条件概率 P(Y|X) 到底差在哪？",
            prompt: "请对比干预算子 P(Y | do(X)) 和观测概率 P(Y | X) 的本质区别",
            locator: 2,
            action: "explain",
          },
          {
            label: "给我出 1 道混杂因子辨析题",
            prompt: "围绕混杂因子与后门调整，给我出 1 道自测题",
            locator: 3,
            action: "quiz",
          },
        ]
      : [
          {
            label: "Why aren't ice cream sales causing drownings?",
            prompt: "Explain why ice cream sales correlate strongly with drownings without causing them.",
            locator: 1,
            action: "explain",
          },
          {
            label: "How does P(Y | do(X)) differ from P(Y | X)?",
            prompt: "Explain the difference between intervention P(Y | do(X)) and observational P(Y | X).",
            locator: 2,
            action: "explain",
          },
          {
            label: "Quiz me on confounders",
            prompt: "Quiz me on identifying confounders in empirical claims.",
            locator: 3,
            action: "quiz",
          },
        ];
  }

  return lang === "zh"
    ? [
        {
          label: "为什么亏本价卖临起飞空座反而更赚？",
          prompt: "为什么航空公司在起飞前以低于平均成本的价格卖空座，反而能提升利润？",
          locator: 1,
          action: "explain",
        },
        {
          label: "带我分清「固定成本」和「边际成本」",
          prompt: "一步步引导我区分沉没固定成本与边际成本，别直接抛结论",
          locator: 2,
          action: "guide",
        },
        {
          label: "给我出 1 道边际决策微测题",
          prompt: "围绕边际利润与沉没成本，给我出 1 道自测题",
          locator: 3,
          action: "quiz",
        },
      ]
    : [
        {
          label: "Why sell last-minute seats below average cost?",
          prompt: "Explain why selling an empty seat below average cost still raises total profit.",
          locator: 1,
          action: "explain",
        },
        {
          label: "Guide me on fixed vs. marginal cost",
          prompt: "Guide me step by step to separate sunk fixed costs from marginal cost.",
          locator: 2,
          action: "guide",
        },
        {
          label: "Quiz me on marginal profit",
          prompt: "Quiz me on marginal decision making from this page.",
          locator: 3,
          action: "quiz",
        },
      ];
}

function matchesAny(text: string, re: RegExp): boolean {
  return re.test(text);
}

export function buildSampleDemoReply({
  kind,
  action,
  quote,
  prompt,
  locator,
  lang,
}: {
  kind: SampleKind;
  action: DemoActionKind;
  quote: string;
  prompt: string;
  locator: number;
  lang: "zh" | "en";
}): Omit<SampleDemoTurn, "id" | "role"> {
  const combined = `${quote}\n${prompt}`.trim();
  const page = Math.max(1, Math.min(3, Math.floor(locator || 1)));
  const snippet = quote.trim().slice(0, 48);

  if (action === "quiz") {
    if (kind === "stem") {
      return lang === "zh"
        ? {
            text: "基于当前样书的「基率效应与贝叶斯更新」，先用 1 道微测检验直觉：",
            citations: [1, 2],
            quiz: {
              prompt: "某罕见病在人群中基率仅为 0.1%，筛查准确率为 99%。若首次检测为阳性，换用另一项独立且同样 99% 准确的复检再次测出阳性，此时患病概率最接近？",
              options: ["仍不到 10%", "约 50%", "约 90.8%", "100% 确诊"],
              correctIndex: 2,
              explanation: "首次阳性已把先验基率从 0.1% 更新到约 9.0%。以 9.0% 为新先验再乘 99% 独立复检，后验概率跃升至 90.8%（见第 3 页）。",
            },
            cardPayload: {
              question: "为什么医院对罕见病总是「初筛阳性后再做独立复检」？",
              answer: "初筛阳性先将极低的先验基率（如 0.1%）更新为较高的新先验（约 9.0%）；再经独立复检迭代更新后，后验概率会跃升至 90% 以上。",
            },
          }
        : {
            text: "Quick micro-check grounded in this sample's Bayesian updating arc:",
            citations: [1, 2],
            quiz: {
              prompt: "With a 0.1% base rate and a 99%-accurate test, a first positive updates the probability to ~9.0%. After a second independent 99%-accurate positive, the probability is closest to:",
              options: ["Still under 10%", "About 50%", "About 90.8%", "100% certain"],
              correctIndex: 2,
              explanation: "Using ~9.0% as the updated prior for an independent second test raises the posterior probability to ~90.8% (Page 3).",
            },
            cardPayload: {
              question: "Why do clinics follow a positive rare-disease screen with an independent confirmatory test?",
              answer: "The first positive raises the prior from ~0.1% to ~9.0%, allowing an independent second test to push the posterior above 90%.",
            },
          };
    }
    if (kind === "humanities") {
      return lang === "zh"
        ? {
            text: "基于样书的「混杂因子与干预推断」，检验一下判别能力：",
            citations: [1, 2],
            quiz: {
              prompt: "观测数据显示「高档小区周边私立诊所越多，居民平均寿命越长」。若要判断是否应靠多建诊所延长寿命，最需要警惕哪项隐蔽变量？",
              options: ["样本量不够大", "居民收入与医疗可及性等混杂因子 $Z$", "时间顺序写反了", "数据没有取对数"],
              correctIndex: 1,
              explanation: "收入与健康条件 $Z$ 同时驱动「高档小区聚集诊所」和「居民长寿」，直接看观测相关会严重高估建诊所的真实干预效应 $\\operatorname{do}(X)$。",
            },
            cardPayload: {
              question: "观测概率 $P(Y \\mid X)$ 与干预概率 $P(Y \\mid \\operatorname{do}(X))$ 的核心区别是什么？",
              answer: "$P(Y \\mid X)$ 仅反映被动观察到的相关性（可能混入共同原因 $Z$）；$P(Y \\mid \\operatorname{do}(X))$ 表示主动切断混杂路径、人为改变 $X$ 后的真实因果结果。",
            },
          }
        : {
            text: "Quick micro-check on confounders and causal intervention:",
            citations: [1, 2],
            quiz: {
              prompt: "Neighborhoods with more private clinics show higher life expectancy. What threatens a naive causal claim that building clinics lengthens life?",
              options: ["Small sample size", "A confounder $Z$ such as household income & baseline health", "Rounding errors", "Lack of log scaling"],
              correctIndex: 1,
              explanation: "Income/baseline health $Z$ drives both clinic placement and longevity, distorting observational $P(Y \\mid X)$ away from interventional $P(Y \\mid \\operatorname{do}(X))$.",
            },
            cardPayload: {
              question: "What separates observational $P(Y \\mid X)$ from interventional $P(Y \\mid \\operatorname{do}(X))$?",
              answer: "$P(Y \\mid X)$ mixes causal effects with shared confounders $Z$, whereas $\\operatorname{do}(X)$ isolates the effect of actively setting $X$ while holding confounders fixed.",
            },
          };
    }
    return lang === "zh"
      ? {
          text: "基于样书的「边际决策与沉没成本」，试做这 1 题：",
          citations: [1, 2],
          quiz: {
            prompt: "某航班固定起飞成本 12 万元，均摊每座成本 800 元；临起飞还剩 5 个空座，多载 1 人仅增餐食与燃油 60 元。若有人愿出 300 元买票，是否值得卖？",
            options: ["不值得，低于 800 元平均成本会亏 500 元", "值得，边际收益 300 元 > 边际成本 60 元，净增利润 240 元", "只有在满座时才值得", "无法判断，需先摊薄折旧"],
            correctIndex: 1,
            explanation: "12 万元起飞固定成本已成沉没成本（$\\Delta FC = 0$）。只要新增票价 300 元高于边际成本 60 元，就能让总利润净增 240 元。",
          },
          cardPayload: {
            question: "临起飞空座定价时，为什么应比较「票价 vs 边际成本 $MC$」而非「票价 vs 平均总成本」？",
            answer: "起飞固定成本已沉没（$\\Delta FC = 0$），只要新增订单的边际收益 $MR$ 大于边际成本 $MC$，每多卖一单都在净增总利润 $\\Delta \\Pi$。",
          },
        }
      : {
          text: "Quick micro-check on marginal profit and sunk costs:",
          citations: [1, 2],
          quiz: {
            prompt: "A flight's average cost is $800/seat, yet one extra passenger adds only $60 in fuel and meal cost. If empty seats remain before boarding, should the airline accept a $300 fare?",
            options: ["No — $300 is below the $800 average cost", "Yes — marginal revenue ($300) exceeds marginal cost ($60), adding $240 profit", "Only if all seats sell out", "Cannot decide without allocating depreciation"],
            correctIndex: 1,
            explanation: "Fixed flight costs are sunk ($\\Delta FC = 0$). Accepting $300 over $60 marginal cost increases net profit by $240.",
          },
          cardPayload: {
            question: "Why compare price against marginal cost ($MC$) instead of average total cost for idle capacity?",
            answer: "Fixed costs do not change with the extra unit ($\\Delta FC = 0$); any revenue above $MC$ adds directly to total profit $\\Delta \\Pi$.",
          },
        };
  }

  if (action === "translate") {
    const hasChinese = /[\u4e00-\u9fff]/.test(quote || prompt);
    if (kind === "stem") {
      return hasChinese
        ? {
            text:
              `**English Rendering:** Even with a 99%-accurate diagnostic screening, a positive result still implies a posterior disease probability under 10% whenever the population base rate $P(D)$ is rare (0.1%), because false alarms from the vast healthy cohort ($P(+ \\mid \\neg D) \\cdot P(\\neg D)$) outnumber true positives.\n\n` +
              `**关键术语对照：** 先验基率 = *base rate / prior probability* · 假阳性 = *false positive* · 后验概率 = *posterior probability*。`,
            citations: [page, 2],
            cardPayload: {
              question: "贝叶斯推断中「先验基率」「假阳性」「后验概率」对应的标准英文术语是什么？",
              answer: "prior / base rate；false positive；posterior probability。",
            },
          }
        : {
            text:
              `**中文释义：** 即使医学筛查准确率达到 99%，当疾病在人群中的先验基率 $P(D)$ 极低（0.1%）时，单次阳性后的真实患病后验概率仍不足 10%——原因在于庞大健康群体产生的假阳性数量远超真实患者。\n\n` +
              `**术语对应：** *base rate* = 先验基率 · *false positive* = 假阳性 · *posterior* = 后验概率。`,
            citations: [page, 2],
          };
    }
    if (kind === "humanities") {
      return hasChinese
        ? {
            text:
              `**English Rendering:** Observational association $P(Y \\mid X)$ conflates causal impact with shared confounders $Z$. To isolate true causal effect, we must evaluate the interventional distribution $P(Y \\mid \\mathrm{do}(X))$ via back-door adjustment or randomized controlled trials.\n\n` +
              `**关键术语对照：** 混杂因子 = *confounder* · 干预算子 = *do-operator* · 后门调整 = *back-door adjustment*。`,
            citations: [page, 2],
          }
        : {
            text:
              `**中文释义：** 观测相关性 $P(Y \\mid X)$ 往往夹杂了共同混杂变量 $Z$ 的影响；只有通过随机对照或后门调整估算干预分布 $P(Y \\mid \\mathrm{do}(X))$，才能分离出真正的因果效应。`,
            citations: [page, 2],
          };
    }
    return hasChinese
      ? {
          text:
            `**English Rendering:** Rational incremental decisions depend on marginal profit $\\Delta \\Pi = (P - MC) \\cdot \\Delta Q$ rather than sunk average costs, since fixed overhead remains unchanged ($\\Delta FC = 0$) at the decision margin.\n\n` +
            `**关键术语对照：** 边际收益 = *marginal revenue (MR)* · 边际成本 = *marginal cost (MC)* · 沉没成本 = *sunk cost*。`,
          citations: [page, 2],
        }
      : {
          text:
            `**中文释义：** 理性的增量决策应看边际利润 $\\Delta \\Pi = (P - MC) \\cdot \\Delta Q$，而非均摊后的平均总成本，因为在决策边际上固定成本不再变动（$\\Delta FC = 0$）。`,
          citations: [page, 2],
        };
  }

  if (action === "guide") {
    if (kind === "stem") {
      return lang === "zh"
        ? {
            text:
              `我们不急着套公式，分 2 步一起把直觉推出来：\n\n` +
              `**第 1 步（先看人数，不看百分比）：** 回到第 1 页的 1,000 人体检队列。按 0.1% 发病率，队列里大约有 **1 名真实患者** 和 **999 名健康人**。\n\n` +
              `**第 2 步（追问你一步）：** 1% 误报率作用在 999 名健康人身上会产生约 10 个假阳性——现在请你试想：如果对这 **11 个初筛阳性者** 再做一次完全独立的 99% 复检，那 10 名健康人里大概还会剩下几个误报？真患者和假阳性的比例会变成多少？\n\n` +
              `想好后可以翻到第 3 页核对「9.0% → 90.8%」的跃迁。`,
            citations: [1, 3],
            cardPayload: {
              question: "用「1,000 人自然频数法」如何一句话算清 0.1% 基率 + 99% 准确率的阳性后验概率？",
              answer: "1 个真患者必阳性，999 个健康人出 ~10 个假阳性；11 份阳性报告里只有 1 份为真，故真实患病率仅约 1/11 ≈ 9.0%。",
            },
          }
        : {
            text:
              `Let's build the intuition in 2 steps without jumping straight to the answer:\n\n` +
              `**Step 1 (Natural frequencies):** In 1,000 people, 0.1% base rate gives ~**1 true case** and **999 healthy people**.\n\n` +
              `**Step 2 (Your turn):** The 1% false-alarm rate creates ~10 false positives among the 999 healthy people. Now suppose those 11 positive individuals take a *second* independent 99%-accurate test — roughly how many of the 10 healthy people will falsely test positive *again*?\n\n` +
              `Check Page 3 once you have your estimate to see why the probability jumps from 9.0% to 90.8%.`,
            citations: [1, 3],
          };
    }
    if (kind === "humanities") {
      return lang === "zh"
        ? {
            text:
              `按因果推断的「反事实思维」分 2 步检验这段论述：\n\n` +
              `**第 1 步（找共同源头）：** 先问自己：有没有一个隐藏变量 $Z$，既让 $X$ 变大、又让 $Y$ 变大？（在 1949 年案例里，$Z$ 是夏季高温。）\n\n` +
              `**第 2 步（做思想实验）：** 如果你人为强制把街角冷饮摊全部撤空（也就是执行 $\\mathrm{do}(X=0)$），病房里的新增病例会真的下降吗？为什么？\n\n` +
              `把这 2 步套进任何新闻头条，你就能瞬间区分「相关」与「因果」。`,
            citations: [1, 2],
            cardPayload: {
              question: "遇到「$A$ 与 $B$ 高度相关」的新闻结论时，快速检验是否伪因果的 2 步自查法是什么？",
              answer: "① 寻找同时驱动 $A$ 和 $B$ 的混杂变量 $Z$；② 做干预思想实验：若人为强行改变 $A$（$\\operatorname{do}(A)$），$B$ 是否真会随之变动。",
            },
          }
        : {
            text:
              `Test this claim in 2 counterfactual steps:\n\n` +
              `**Step 1 (Hunt the shared cause):** Could a hidden variable $Z$ drive *both* $X$ and $Y$ simultaneously?\n\n` +
              `**Step 2 (Intervention thought experiment):** If you forcibly banned ice cream sales tomorrow ($\\mathrm{do}(X=0)$), would beach drownings actually fall? Why or why not?`,
            citations: [1, 2],
          };
    }
    return lang === "zh"
      ? {
          text:
            `用「边际视角」分 2 步自己判断，不直接抛结论：\n\n` +
            `**第 1 步（剥离沉没成本）：** 无论接不接这笔新订单，已经签字或必须支付的固定支出（如航班起飞成本、已建成的研发团队）会发生变化吗？如果不变，它就是 $\\Delta FC = 0$。\n\n` +
            `**第 2 步（只比新增项）：** 只看这一单带来的「新增收入 $MR$」减去「新增变动成本 $MC$」——只要 $MR > MC$，总利润是在变多还是变少？顺着这个思路，你就能一眼看懂第 3 页的定价策略。`,
          citations: [2, 3],
          cardPayload: {
            question: "做增量决策时，剥离沉没成本后的唯一核心判据是什么？",
            answer: "固定成本变化 $\\Delta FC = 0$，只需比较新增边际收益 $MR$ 与新增边际成本 $MC$：只要 $MR > MC$，该决策即提升总利润。",
          },
        }
      : {
          text:
            `Work through this in 2 steps at the margin:\n\n` +
            `**Step 1 (Strip sunk costs):** Does overhead that you already committed to change whether you accept this extra unit? If not, $\\Delta FC = 0$.\n\n` +
            `**Step 2 (Compare only the increment):** Subtract the extra variable cost ($MC$) from the extra revenue ($MR$). Whenever $MR > MC$, what happens to total profit?`,
          citations: [2, 3],
        };
  }

  // Explain or Ask — check if user asked an obviously unrelated freeform question outside the sample pack
  const isStemTopic = matchesAny(
    combined,
    /贝叶斯|概率|阳性|阴性|体检|基率|误报|假阳性|1000|1,000|99%|复检|先验|后验|公式|症状|患病|垃圾邮件|bayes|base.?rate|positive|prior|posterior|test|formula|screen/i,
  );
  const isHumanitiesTopic = matchesAny(
    combined,
    /因果|相关|混杂|冰淇淋|溺水|温度|高温|干预|do\(|随机|对照|后门|实证|论文|公式|causal|correlat|confound|ice.?cream|drown|rct|back.?door|intervention/i,
  );
  const isBusinessTopic = matchesAny(
    combined,
    /边际|沉没|固定成本|航空|空座|机票|定价|利润|商业|saas|mr|mc|fc|公式|marginal|sunk|fixed|airline|seat|profit|pricing|cost/i,
  );
  const onTopic =
    action === "explain" ||
    Boolean(quote.trim()) ||
    (kind === "stem" && isStemTopic) ||
    (kind === "humanities" && isHumanitiesTopic) ||
    (kind === "business" && isBusinessTopic);

  if (!onTopic && prompt.trim().length > 0) {
    return lang === "zh"
      ? {
          text:
            `你问的「${prompt.trim().slice(0, 42)}${prompt.trim().length > 42 ? "…" : ""}」超出了当前 3 页演练样书的预置知识范围。\n\n` +
            `目前处于**样书演示模式（未挂载模型）**，只能对本样书里的核心概念、公式与习题提供高保真演示回复。点击上方或下方的**「0 元挂载真模型」**（支持免费云端额度或本机 Ollama），60 秒后即可对任意问题和自己的 PDF 无限自由追问。`,
          citations: [page],
          offTopicHint: true,
        }
      : {
          text:
            `Your question ("${prompt.trim().slice(0, 48)}${prompt.trim().length > 48 ? "…" : ""}") goes beyond this 3-page interactive sample pack.\n\n` +
            `You are currently in **Interactive Demo Mode (no live model mounted)**. Click **Mount a Free Model (60s)** above to connect a free-tier cloud key or local model and ask anything across your own PDFs.`,
          citations: [page],
          offTopicHint: true,
        };
  }

  // Contextual high-craft Explain / Ask answer grounded in exact pack & page
  if (kind === "stem") {
    return lang === "zh"
      ? {
          text:
            `**核心直觉：** 绝大多数人之所以误判，是因为把「患病条件下测出阳性」$P(+ \\mid D) = 99\\%$ 混同成了「测出阳性后真正患病」$P(D \\mid +)$。\n\n` +
            `- **先看基数差：** 健康人（999 人）是患者（1 人）的近 **1,000 倍**。\n` +
            `- **误报被基数放大：** 999 位健康人 × 1% 误报 ≈ 10 份假阳性，直接淹没了那 1 份真阳性，所以 $P(D \\mid +) \\approx 1 / 11 \\approx 9.0\\%$。\n` +
            `- **如何逆转：** 第 1 次阳性把先验从 0.1% 抬升到 9.0%，再做第 2 次独立复检，后验立刻跃升至 **90.8%**。`,
          citations: [1, 2, 3],
          cardPayload: {
            question: "为什么不能把 $P(+ \\mid D) = 99\\%$ 直接当成 $P(D \\mid +) = 99\\%$？",
            answer: "忽略了先验基率 $P(D)$。当健康基数远大于患病基数时，极小的假阳性率乘以庞大健康基数会产生大量误报，显著拉低后验概率 $P(D \\mid +)$。",
          },
        }
      : {
          text:
            `**Core intuition:** Most readers confuse test sensitivity $P(+ \\mid D) = 99\\%$ with posterior disease risk $P(D \\mid +)$.\n\n` +
            `- **Base-rate skew:** Healthy individuals (999) outnumber true cases (1) by nearly **1,000 to 1**.\n` +
            `- **False alarms dominate:** 1% of 999 healthy people yields ~10 false positives against 1 true positive, leaving $P(D \\mid +) \\approx 1/11 \\approx 9.0\\%$.\n` +
            `- **Updating with evidence:** Once 9.0% becomes the new prior, an independent second positive lifts the probability to **90.8%**.`,
          citations: [1, 2, 3],
          cardPayload: {
            question: "Why does $P(+ \\mid D) = 99\\%$ not imply $P(D \\mid +) = 99\\%$?",
            answer: "Base-rate neglect: when healthy people vastly outnumber true cases, even a 1% false-positive rate generates far more false alarms than true positives.",
          },
        };
  }

  if (kind === "humanities") {
    return lang === "zh"
      ? {
          text:
            `**核心拆解：** 观测数据里的强相关 $P(Y \\mid X)$，往往只是因为存在一个「同时推高 $X$ 和 $Y$ 的共同原因（混杂因子 $Z$）」。\n\n` +
            `- **观测 vs 干预：** $P(Y \\mid X)$ 描述“看到 $X$ 发生时 $Y$ 多常见”；$P(Y \\mid \\mathrm{do}(X))$ 描述“人为强行改变 $X$ 后 $Y$ 会怎样变”。\n` +
            `- **识别办法：** 固定混杂因子 $Z$ 分层比较（后门调整公式），或做随机对照实验（RCT），切断 $Z \\to X$ 的后门路径。`,
          citations: [1, 2, 3],
          cardPayload: {
            question: "在因果推断中，后门调整公式 $\\sum_{z} P(Y \\mid X, Z = z)\\,P(Z = z)$ 的作用是什么？",
            answer: "通过在混杂因子 $Z$ 的每一层内部单独比较 $X$ 对 $Y$ 的影响再加权汇总，消除共同原因 $Z$ 带来的虚假相关。",
          },
        }
      : {
          text:
            `**Core breakdown:** Observational correlation $P(Y \\mid X)$ frequently reflects a shared confounder $Z$ driving both $X$ and $Y$.\n\n` +
            `- **Seeing vs. Doing:** $P(Y \\mid X)$ asks what we observe passively; $P(Y \\mid \\mathrm{do}(X))$ asks what changes when we actively intervene on $X$.\n` +
            `- **Fixing the bias:** Stratify on $Z$ (back-door adjustment) or randomize assignment (RCT) to sever the $Z \\to X$ back-door path.`,
          citations: [1, 2, 3],
          cardPayload: {
            question: "What does the back-door adjustment formula accomplish?",
            answer: "It compares $Y$ across levels of $X$ within each stratum of confounder $Z$ and re-weights by $P(Z = z)$, removing spurious confounding.",
          },
        };
  }

  return lang === "zh"
    ? {
        text:
          `**核心逻辑：** 理性商业决策看的是**「边际变化量」**而不是「历史均摊成本」。\n\n` +
          `- **沉没成本不参与未来决策：** 航班一旦确定起飞，折旧、机组和燃油主成本已经锁定（$\\Delta FC = 0$）。\n` +
          `- **边际盈利条件：** 只要新增票价（边际收益 $MR$）高于多载 1 人的变动支出（边际成本 $MC$），哪怕远低于均摊成本，总利润 $\\Delta \\Pi = (MR - MC)\\cdot \\Delta Q$ 依然严格为正。`,
        citations: [1, 2, 3],
        cardPayload: {
          question: "边际决策公式 $\\Delta \\Pi = (MR - MC)\\cdot \\Delta Q$ 成立的前提为什么隐含 $\\Delta FC = 0$？",
          answer: "在当前决策节点上固定成本已沉没，不随增量 $\\Delta Q$ 改变，因此只需衡量边际收益 $MR$ 是否覆盖新增边际成本 $MC$。",
        },
      }
    : {
        text:
          `**Core logic:** Sound incremental decisions compare **marginal revenue vs. marginal cost**, not historical average cost.\n\n` +
          `- **Sunk costs stay sunk:** Once a flight operates, fixed overhead does not vary with one more passenger ($\\Delta FC = 0$).\n` +
          `- **Positive margin rule:** Whenever $MR > MC$, each incremental unit raises total profit by $\\Delta \\Pi = (MR - MC) \\cdot \\Delta Q$.`,
        citations: [1, 2, 3],
        cardPayload: {
          question: "Why does $\\Delta \\Pi = (MR - MC) \\cdot \\Delta Q$ ignore fixed overhead?",
          answer: "At the decision margin fixed costs are sunk ($\\Delta FC = 0$), so any marginal revenue above marginal cost contributes net profit.",
        },
      };
}

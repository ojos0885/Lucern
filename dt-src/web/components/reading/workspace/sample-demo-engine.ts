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
            label: "阳性报告里有多少真阳性？",
            prompt: "请用第 2 页的两组人数，解释为什么检出率和阳性报告中的真阳性比例不同。",
            locator: 1,
            action: "explain",
          },
          {
            label: "用苏格拉底方式带我推一遍二次复检",
            prompt: "请一步步引导我，看看第二次阳性提供了多少新信息。什么条件下能把两次概率相乘？",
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
            label: "What fraction of positives are true cases?",
            prompt: "Use the counts on page 2 to explain the difference between detection and the share of true cases among positive reports.",
            locator: 1,
            action: "explain",
          },
          {
            label: "Guide me through the second-test update",
            prompt: "Walk me through the second positive. What assumption lets us multiply the two rates?",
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
            label: "销量和救援次数为什么会一起变？",
            prompt: "小城的冰淇淋销量和海滩救援次数一起升高。怎样区分共同原因和直接影响？",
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
            label: "Why might sales and rescues rise together?",
            prompt: "How could we distinguish a common cause from a direct effect of ice cream sales on beach rescues?",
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
          label: "卖掉空座，多收和多花的各是多少？",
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
              prompt: "在这道假设题中，患病比例为 0.1%。两次筛查在患病、未患病两组内分别独立，检出率均为 99%，误报率均为 1%。两次都呈阳性时，患病的概率约是多少？",
              options: ["仍不到 10%", "约 50%", "约 90.8%", "100% 确诊"],
              correctIndex: 2,
              explanation: "跟踪第 2 页的两组人。第二次阳性中，预计真阳性有 99 × 99% = 98.01 人，误报有 999 × 1% = 9.99 人。前者占 98.01 ÷ 108 ≈ 90.8%。",
            },
            cardPayload: {
              question: "为什么要检查两次筛查的误差是否独立？",
              answer: "如果同一干扰会导致两次误报，就不能直接把两次误报率相乘。第 3 页的计算需要两组内分别满足条件独立。",
            },
          }
        : {
            text: "Quick micro-check grounded in this sample's Bayesian updating arc:",
            citations: [1, 2],
            quiz: {
              prompt: "Assume a 0.1% base rate. Each test detects 99% of cases with 1% false alarms. Results are independent within each group. What proportion of those positive twice are true cases?",
              options: ["Still under 10%", "About 50%", "About 90.8%", "100% certain"],
              correctIndex: 2,
              explanation: "The expected counts are 99 × 0.99 = 98.01 true positives and 999 × 0.01 = 9.99 false positives. The share is 98.01 ÷ 108, about 90.8%.",
            },
            cardPayload: {
              question: "Why does the example require independence within each group?",
              answer: "A shared error can cause both false alarms. Multiplying the two rates would then understate the chance of two false alarms.",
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
              `**English:** In this example, 99 of the 1,098 positive reports are true positives. A 99% detection rate uses all true cases as its denominator.\n\n` +
              `**关键术语对照：** 先验基率 = *base rate / prior probability* · 假阳性 = *false positive* · 后验概率 = *posterior probability*。`,
            citations: [page, 2],
            cardPayload: {
              question: "贝叶斯推断中「先验基率」「假阳性」「后验概率」对应的标准英文术语是什么？",
              answer: "prior / base rate；false positive；posterior probability。",
            },
          }
        : {
            text:
              `**中文释义**　1,098 份阳性报告中约有 99 份来自患病者。检出率 99% 用的是另一个分母，即所有患病者。\n\n` +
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
              `第 2 页给了我们两组人。\n\n` +
              `99 人患病且第一次阳性，另有 999 人未患病却也收到了阳性报告。\n\n` +
              `假设两次筛查在各组内独立，对这两组分别应用 99% 和 1%。预计各有多少人会再次拿到阳性报告？\n\n` +
              `先把两组预计人数加起来，得到新的分母，再翻到第 3 页核对。`,
            citations: [2, 3],
            cardPayload: {
              question: "第 2 页中，为什么要把 99 和 999 相加？",
              answer: "这两组都拿到了阳性报告。1,098 份阳性报告中，真阳性占 99 ÷ 1,098，约 9%。",
            },
          }
        : {
            text:
              `Start with the two groups on page 2.\n\n` +
              `Of those who tested positive, 99 have the condition and 999 do not.\n\n` +
              `Assume independence within each group. Apply 99% to the first group and 1% to the second. How many positive results would you expect in each?\n\n` +
              `Add those counts for the new denominator. Check your estimate on page 3.`,
            citations: [2, 3],
          };
    }
    if (kind === "humanities") {
      return lang === "zh"
        ? {
            text:
              `先把观察和干预分开看。\n\n` +
              `**找一个共同原因。** 天热时，买冰淇淋和下海的人都可能增多。还有哪些因素也能同时影响这两件事？\n\n` +
              `**只改一个条件。** 假设气温和游客数量不变，只暂停销售冰淇淋。海滩救援次数就一定会下降吗？\n\n` +
              `用第 2 页的分组思路想一想，需要哪些对照数据才能判断。`,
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
              `**Change one thing.** If the stands close while temperature and attendance stay the same, must rescue counts fall? What comparisons would help you decide?`,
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
    /因果|相关|混杂|冰淇淋|溺水|救援|温度|高温|干预|do\(|随机|对照|后门|实证|论文|公式|causal|correlat|confound|ice.?cream|drown|rescue|rct|back.?door|intervention/i,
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
            `先看这两个问题分别在数谁。\n\n` +
            `- **检出率**从患病的 100 人开始数，99 人检出阳性。\n` +
            `- **阳性报告中的真阳性比例**从全部 1,098 份阳性报告开始数。加上 999 份误报，真阳性占 $99/1098 \\approx 9.0\\%$。\n` +
            `两次结果在各组内分别独立、检出率和误报率不变时，两次均阳性后的比例约为 **90.8%**。`,
          citations: [1, 2, 3],
          cardPayload: {
            question: "为什么不能把 $P(+ \\mid D) = 99\\%$ 直接当成 $P(D \\mid +) = 99\\%$？",
            answer: "忽略了先验基率 $P(D)$。当健康基数远大于患病基数时，极小的假阳性率乘以庞大健康基数会产生大量误报，显著拉低后验概率 $P(D \\mid +)$。",
          },
        }
      : {
          text:
            `The two questions use different denominators.\n\n` +
            `- **Detection** starts with the 100 people who have the condition. Of these, 99 test positive.\n` +
            `- **The share of true positives** starts with all 1,098 positive reports, including 999 false alarms. That gives $99/1098 \\approx 9.0\\%$.\n` +
            `With the same rates and independent results within each group, the share after two positive results is about **90.8%**.`,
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

export interface WarmupQuestion {
  id: string;
  category: string;
  prompt: string;
  options: [string, string, string, string];
  correctIndex: 0 | 1 | 2 | 3;
  explanation: string;
  partnerFollowUp: string;
}

export interface WarmupTrackBank {
  id: string;
  labelZh: string;
  labelEn: string;
  titleZh: string;
  titleEn: string;
  subtitleZh: string;
  subtitleEn: string;
  zhQuestions: readonly WarmupQuestion[];
  enQuestions: readonly WarmupQuestion[];
}

export const WARMUP_TRACK_BANKS: readonly WarmupTrackBank[] = [
  {
    id: "humanities-thinking",
    labelZh: "认知思辨",
    labelEn: "Thinking",
    titleZh: "认知思辨 · 逻辑直觉",
    titleEn: "Critical Thinking & Cognitive Biases",
    subtitleZh: "识别思维盲区、因果陷阱与日常论证谬误，快速唤醒清醒判断力",
    subtitleEn: "Spot cognitive blind spots, causal traps, and everyday fallacies",
    zhQuestions: [
      {
        id: "zh-survivorship",
        category: "认知心理",
        prompt:
          "二战时期，统计学家发现返航战机的机翼中弹最多、引擎几乎没弹孔，于是建议重点加固引擎而非机翼。他识破的是哪种思维偏差？",
        options: [
          "幸存者偏差：只看到了成功返航的样本，忽略了引擎中弹后坠毁的战机",
          "锚定效应：被第一组统计数字先入为主地限制了判断",
          "破窗效应：局部受损会连锁引发整架飞机的结构失效",
          "从众效应：飞行员习惯性地汇报大家最常提及的部位",
        ],
        correctIndex: 0,
        explanation:
          "引擎中弹的飞机大多没能飞回来，因此「看不到弹孔」恰恰说明引擎最致命。只看可见赢家而忽略沉默失败者，正是典型的幸存者偏差。",
        partnerFollowUp:
          "我刚在热身题里重温了「幸存者偏差」，你能再举一个职场或读书方法里容易踩坑的例子吗？",
      },
      {
        id: "zh-strawman",
        category: "逻辑通识",
        prompt:
          "甲说：「我们应该把公园草坪的维护预算提高一点。」乙反驳：「你竟然想把整座城市的教育经费全砍掉去种草！」乙犯了哪种逻辑谬误？",
        options: [
          "稻草人谬误：先把对方观点歪曲成极端假靶子，再发起攻击",
          "循环论证：用结论本身来重复证明前提",
          "诉诸权威：借专家头衔替代事实推理",
          "合成谬误：把局部成立的性质直接推演到整体",
        ],
        correctIndex: 0,
        explanation:
          "乙把「适度提高草坪预算」歪曲成「砍光教育经费」，竖起一个更容易打倒的假靶子。核对对方反驳的是否为原话，就能立刻识破稻草人。",
        partnerFollowUp:
          "如果日常讨论遇到这种偷换靶子的「稻草人反驳」，有哪些温和又有力量的回应句式？",
      },
      {
        id: "zh-sunk-cost",
        category: "行为决策",
        prompt:
          "你买票看电影，二十分钟后发现极其无聊，却心想「票钱都花了，硬着头皮看完才不亏」。这种心理最符合哪项概念？",
        options: [
          "沉没成本效应：被已经无法收回的投入绑架，继续追加时间成本",
          "首因效应：因为开头印象不好而否定了整部作品",
          "边际递减：看电影的快乐感随着时长自然衰减",
          "晕轮效应：因为票价高低影响了你对剧情质量的评价",
        ],
        correctIndex: 0,
        explanation:
          "无论是否离场，票钱都已无法收回；理性决策只应比较「继续坐着」与「离开去做更有价值的事」哪项未来收益更高。",
        partnerFollowUp:
          "在啃一本不适合自己的书或推进学习计划时，怎么判断该坚持还是及时止损？",
      },
      {
        id: "zh-fundamental-attribution",
        category: "社会心理",
        prompt:
          "别人开会迟到时，我们常想「这人太不守时了」；自己迟到时，却觉得「今天路口罕见堵车纯属意外」。这种双标归因叫什么？",
        options: [
          "基本归因错误：解释他人行为时高估性格本性，解释自己时更看重外部处境",
          "巴纳姆效应：把笼统模糊的人格描述当成专为自己量身定制",
          "蔡格尼克效应：对未完成的事项比已完成的事印象更深",
          "皮格马利翁效应：他人的高期待促使个体表现得更好",
        ],
        correctIndex: 0,
        explanation:
          "我们对自己的处境阻力一清二楚，看别人时却只看得见行为结果。先多问一句「他当时遇到了什么约束」，能大幅减少误判。",
        partnerFollowUp:
          "在阅读历史人物评价或新闻事件时，「基本归因错误」会怎样误导我们的判断？",
      },
      {
        id: "zh-confirmation-bias",
        category: "科学思维",
        prompt:
          "如果你怀疑「周二更容易下雨」，于是只把下雨的周二记在备忘录里，对晴朗的周二和下雨的周四视而不见。这违背了哪条求真原则？",
        options: [
          "克服确认偏误：检验假设不能只攒支持证据，必须同时统计反例与基准概率",
          "奥卡姆剃刀：在多个等价解释中优先选择假设最少的那一个",
          "帕累托法则：百分之八十的结果往往源于百分之二十的关键原因",
          "墨菲定律：凡是有可能出错的环节迟早会出错",
        ],
        correctIndex: 0,
        explanation:
          "大脑天生偏爱搜集「证明自己没想错」的例子。真正可靠的检验恰恰要主动寻找「什么证据一旦出现，就能推翻我的猜想」（可证伪性）。",
        partnerFollowUp:
          "做读书笔记或课题研究时，有哪些具体小习惯能帮自己主动对抗确认偏误？",
      },
      {
        id: "zh-goodhart-law",
        category: "系统思维",
        prompt:
          "殖民时期某地政府为消灭眼镜蛇而按「上交蛇尾数量」发奖金，结果民众纷纷办起养蛇场专门刷奖金。这一现象完美印证了哪条规律？",
        options: [
          "古德哈特定律：当一个测量指标变成考核目标本身，它就不再是好指标",
          "邓巴数字：人类能维持稳定社交关系的人数存在认知上限",
          "林迪效应：经典思想存续的时间越长，未来继续存续的预期越久",
          "霍桑效应：被观察者因为意识到自己在受关注而短暂改变行为",
        ],
        correctIndex: 0,
        explanation:
          "指标原本只是目标的影子；一旦只奖励影子，人们就会绕开真实目标去刷数字。自我学习中「只凑打卡时长却不检验理解度」也是同理。",
        partnerFollowUp:
          "在个人学习管理里，怎么设定目标才能避免陷入「为了刷指标而假装努力」的古德哈特陷阱？",
      },
      {
        id: "zh-base-rate",
        category: "概率直觉",
        prompt:
          "某种罕见病在人群中发病率仅为 1/10000，某筛查试剂准确率为 99%（健康人有 1% 误报阳性）。若一人随机初筛呈阳性，他真患病的概率大约是多少？",
        options: [
          "不到 1%：因为健康基数极大，误报的假阳性人数远多于真正的患者",
          "高达 99%：因为试剂准确率直接等于患病概率",
          "正好 50%：要么患病要么没患病，对半开",
          "约 90%：减去十倍罕见度后依然极高",
        ],
        correctIndex: 0,
        explanation:
          "每 10000 人中约有 1 名真患者测出阳性，但其余 9999 名健康人里会有约 100 人误报阳性，因此真患者仅占阳性总数的约 1/101。忽略先验基数正是「基础率谬误」。",
        partnerFollowUp:
          "「基础率忽视」好反直觉！你能用一张直观的人数小账单带我彻底记牢贝叶斯思维吗？",
      },
      {
        id: "zh-anchoring",
        category: "认知心理",
        prompt:
          "商场里一件风衣标出「原价 2999 元，今日特惠 699 元」，哪怕你原本觉得它只值 400 元，此刻也会觉得格划算。商家利用了什么机制？",
        options: [
          "锚定效应：先抛出一个高数值充当心理参照点，让后续数字显得极具吸引力",
          "禀赋效应：一旦拥有某件物品，对它的估价就会高于买入前",
          "损失厌恶：丢掉一百元的痛苦大于捡到一百元的快乐",
          "宜家效应：自己亲手参与拼装的物品会觉得格外珍贵",
        ],
        correctIndex: 0,
        explanation:
          "第一眼看到的数字会像船锚一样拽住大脑的估价区间。破解锚定效应的办法是遮住原价，先独立问自己：「如果没有任何标牌，我愿意为它付多少？」",
        partnerFollowUp:
          "在谈判、预估任务耗时或阅读统计报告时，怎么防止被别人抛出的第一个数字「锚定」？",
      },
      {
        id: "zh-peak-end",
        category: "体验心理",
        prompt:
          "心理学家卡尼曼发现，人们对一段旅行或一次课程的整体记忆评价，并不取决于每分钟体验的平均值，而主要取决于哪两个时刻？",
        options: [
          "峰终定律：情绪体验最强烈的「峰值时刻」与收尾时的「结束时刻」",
          "首尾定律：完全取决于第一分钟和最后一分钟",
          "时长定律：体验持续的时间越长，事后评价一定越高",
          "随机定律：只取决于回忆当下那天的天气好坏",
        ],
        correctIndex: 0,
        explanation:
          "记忆不是录像机，而是剪辑师——高光突破与干净利落的收尾会定义整段记忆的底色。每天学习结束前用 1 分钟总结收获，就能点亮正向「终值」。",
        partnerFollowUp:
          "怎样把「峰终定律」用在每天的自学收尾和演讲结构设计上？",
      },
      {
        id: "zh-hindsight",
        category: "决策复盘",
        prompt:
          "比赛结果揭晓后，很多人会拍着大腿说「我早就知道这支队伍肯定赢！」，尽管赛前他们的预测完全摇摆不定。这种现象被称为？",
        options: [
          "后见之明偏差：得知结果后，大脑会自动篡改记忆，以为结果原本就显而易见",
          "达克效应：能力欠缺者往往高估自己的水平",
          "聚光灯效应：高估周围人对自己的关注程度",
          "自利性偏差：把成功归功于自己，把失败推给运气",
        ],
        correctIndex: 0,
        explanation:
          "一旦结果发生，其他可能性就从视野里消失了，让人误以为历史只有唯一剧本。写「事前预测笔记」再对照复盘，是校准判断力的最佳工具。",
        partnerFollowUp:
          "做错题复盘时，「看答案觉得自己全懂了」是不是也是一种后见之明偏差？该怎么破？",
      },
      {
        id: "zh-false-dilemma",
        category: "逻辑辨析",
        prompt:
          "「你如果不每天苦学十四小时，就干脆彻底放弃算了！」这种让人倍感窒息的论断犯了哪类逻辑谬误？",
        options: [
          "虚假两难（非黑即白）：人为抹杀中间丰富的可行方案，只留两个极端选项逼人站队",
          "滑坡谬误：未经论证地断言迈出第一步就必然跌入灾难深渊",
          "诉诸人身：不回应论据本身，转而攻击提出者的个人背景",
          "偷换概念：在同一推理链条中暗中改变核心词汇的定义",
        ],
        correctIndex: 0,
        explanation:
          "真实世界绝大多数选择都是连续光谱而非二选一开关。在「透支蛮干」和「彻底躺平」之间，恰恰存在着可持续的规律节奏。",
        partnerFollowUp:
          "日常阅读评论文章时，还有哪些伪装得很隐蔽的「非黑即白」话术值得警惕？",
      },
      {
        id: "zh-gambler-fallacy",
        category: "理性直觉",
        prompt:
          "一枚质地均匀的硬币已经连续抛出 6 次正面，有人笃定地说：「第 7 次抛出反面的概率肯定远大于 50%，该轮到反面补回来了！」错在哪里？",
        options: [
          "赌徒谬误：硬币没有记忆，每次独立抛掷正反面的概率依然严格各占 50%",
          "小数定律：大样本才会偏离均值，小样本一定绝对平均",
          "热手谬误：连续正面说明硬币进入了发热连胜状态，下次更可能是正面",
          "辛普森悖论：分组概率相加后方向发生了反转",
        ],
        correctIndex: 0,
        explanation:
          "大数定律靠的是海量样本稀释初始波动，而不是靠未来某几次「反向补偿」。每一次独立事件都不会记得之前发生过什么。",
        partnerFollowUp:
          "「赌徒谬误」和篮球场上的「热手效应」有什么本质区别？什么时候事件真的不独立？",
      },
    ],
    enQuestions: [
      {
        id: "en-survivorship",
        category: "Cognitive Psychology",
        prompt:
          "During WWII, statisticians saw returning planes riddled with wing holes but almost none on engines—and advised armoring the engines. Which bias did they defeat?",
        options: [
          "Survivorship bias: counting only returning planes while overlooking those downed by engine hits",
          "Anchoring bias: relying too heavily on the first number reported",
          "Bandwagon effect: copying the majority view of the ground crew",
          "Halo effect: assuming sturdy wings implied sturdy engines",
        ],
        correctIndex: 0,
        explanation:
          "Planes hit in the engine rarely returned to be counted. Looking only at visible winners while ignoring silent failures is classic survivorship bias.",
        partnerFollowUp:
          "Share one vivid everyday example of survivorship bias and how to spot the missing denominator.",
      },
      {
        id: "en-strawman",
        category: "Everyday Logic",
        prompt:
          "Person A says, 'Let's add modest funding for park benches.' Person B replies, 'So you want to defund every school just for benches!' Which fallacy is this?",
        options: [
          "Straw man fallacy: distorting a modest claim into an extreme caricature that is easy to attack",
          "Circular reasoning: assuming the conclusion inside the premise",
          "Appeal to authority: substituting prestige for evidence",
          "False cause: confusing sequence with causation",
        ],
        correctIndex: 0,
        explanation:
          "Instead of addressing what was actually proposed, Person B attacks an invented extreme version.",
        partnerFollowUp:
          "What are two calm phrases to bring a discussion back when someone uses a straw man?",
      },
      {
        id: "en-sunk-cost",
        category: "Behavioral Decisions",
        prompt:
          "Twenty minutes into a dull movie, you stay only because 'I already paid for the ticket.' Which bias drives that choice?",
        options: [
          "Sunk cost fallacy: letting unrecoverable past spending dictate future time choices",
          "Recency effect: over-weighting the most recent scene",
          "Confirmation bias: noticing only details that fit a prior belief",
          "Spotlight effect: assuming strangers are watching your exit",
        ],
        correctIndex: 0,
        explanation:
          "The ticket money is gone either way; rational choices compare only future alternatives for the next 90 minutes.",
        partnerFollowUp:
          "How can I apply sunk-cost thinking cleanly when deciding whether to pivot a study plan?",
      },
      {
        id: "en-goodhart",
        category: "Systems Thinking",
        prompt:
          "When an organization rewards call-center staff solely for 'shortest call duration,' agents start hanging up before solving issues. Which principle explains this?",
        options: [
          "Goodhart's Law: when a proxy measure becomes a target, it ceases to be a good measure",
          "Occam's Razor: simpler explanations require fewer assumptions",
          "Parkinson's Law: work expands to fill the time allotted",
          "Hick's Law: more choices slow down decision time",
        ],
        correctIndex: 0,
        explanation:
          "Optimizing narrowly for a metric often decouples it from the real goal it was meant to track.",
        partnerFollowUp:
          "How do I track study progress without falling into Goodhart's Law?",
      },
      {
        id: "en-base-rate",
        category: "Probabilistic Reasoning",
        prompt:
          "A rare condition affects 1 in 10,000 people. A test is 99% accurate (1% false-positive rate). If a random person tests positive, how likely is it they truly have it?",
        options: [
          "Under 1%: false positives from 9,999 healthy people vastly outnumber the 1 true case",
          "About 99%: test accuracy equals post-test probability",
          "Exactly 50%: either positive or negative",
          "Roughly 90%: high sensitivity guarantees certainty",
        ],
        correctIndex: 0,
        explanation:
          "Roughly 100 healthy people test falsely positive alongside ~1 true positive, making true probability ~1/101. Ignoring prior prevalence is base-rate neglect.",
        partnerFollowUp:
          "Walk me through natural frequencies so Bayes' rule feels effortless.",
      },
      {
        id: "en-attribution",
        category: "Social Psychology",
        prompt:
          "Blaming a stranger's lateness on laziness while excusing your own lateness on traffic illustrates which classic bias?",
        options: [
          "Fundamental attribution error: over-crediting personality for others while citing circumstances for yourself",
          "Hindsight bias: feeling an outcome was predictable all along",
          "Endowment effect: valuing items more once you own them",
          "Gambler's fallacy: expecting independent random events to self-correct",
        ],
        correctIndex: 0,
        explanation:
          "Our own situational constraints are vivid to us, while others' constraints are invisible unless we look for them.",
        partnerFollowUp:
          "How does the fundamental attribution error affect how historians judge past decisions?",
      },
    ],
  },
  {
    id: "history-culture",
    labelZh: "历史文明",
    labelEn: "History",
    titleZh: "历史脉络 · 文明互鉴",
    titleEn: "History & Cultural Exchange",
    subtitleZh: "从史料考据、制度变迁到跨陆交流，读懂日常背后的长时段逻辑",
    subtitleEn: "Primary sources, institutional shifts, and cross-cultural networks",
    zhQuestions: [
      {
        id: "zh-silk-road",
        category: "历史通识",
        prompt:
          "历史学家常说「丝绸之路的意义远不止丝绸贸易」，以下哪项最能体现它对欧亚文明最深远的影响？",
        options: [
          "它成为造纸术、农作物、宗教思想与艺术风格的双向传播网络",
          "它只由单一朝代铺设并保持了一千年完全中断的单一官道",
          "它主要服务于皇室礼仪，对民间饮食与日常生活毫无影响",
          "它在海上航线出现后立刻彻底失去了全部历史记录价值",
        ],
        correctIndex: 0,
        explanation:
          "丝绸之路是一张绵延数千年的多线路交流网：葡萄、苜蓿、胡琴东传，造纸术、丝织与瓷器西去，深刻重塑了东西方日常。",
        partnerFollowUp:
          "挑一件今天餐桌上常见的食材，讲讲它沿丝绸之路传入并融入中式饮食的故事吧！",
      },
      {
        id: "zh-primary-source",
        category: "史料思辨",
        prompt:
          "研究 19 世纪末某座城市的市民生活时，以下哪项最属于「第一手史料（原始史料）」？",
        options: [
          "当年当地居民亲笔写下的日记与市集账本",
          "今年出版的《近代城市发展通史》教材章节",
          "现代纪录片导演根据史书改编的解说词",
          "百科网站上综合多篇论文整理的词条摘要",
        ],
        correctIndex: 0,
        explanation:
          "第一手史料是在事件发生当下直接留存的记录（日记、账本、书信、碑刻）；后人的综合研究属于二手资料。",
        partnerFollowUp:
          "面对一篇历史或社科长文，怎么快速培养「区分一手证据与二手转述」的阅读眼力？",
      },
      {
        id: "zh-printing",
        category: "媒介史",
        prompt:
          "印刷术从雕版走向活字与规模化印刷，为什么常被视为近代知识普及的关键拐点？",
        options: [
          "显著降低了复制成本与错抄率，让普通读者也能低门槛接触经典与新知",
          "因为印刷书彻底取代了口语交流与书信往来",
          "因为活字印刷让当时所有书籍在一夜之间统一了全球语言",
          "因为印刷术只用来印制官方律法，不涉及文学与科学著作",
        ],
        correctIndex: 0,
        explanation:
          "知识复制成本大幅下降后，文本得以跨地域勘误与积累，公共阅读与跨代际思想对话才迎来真正爆发。",
        partnerFollowUp:
          "从竹简、雕版印刷到今天的 AI 辅助阅读，媒介演变怎样改变了人类做笔记的方式？",
      },
      {
        id: "zh-song-fangshi",
        category: "城市生活史",
        prompt:
          "唐代长安实行严格的里坊墙与宵禁，而北宋东京汴梁却出现了通宵达旦的州桥夜市与瓦舍勾栏。背后最关键的城市制度演变是什么？",
        options: [
          "坊市分离制度瓦解：坊墙推倒、临街设铺获准，商业空间与居住街巷深度交融",
          "北宋彻底废除了全国一切商税与市场监管机构",
          "汴梁城完全不设城门，成为无城墙的港口聚落",
          "夜市仅限除夕一夜向官员开放，平民不得入内",
        ],
        correctIndex: 0,
        explanation:
          "从唐代封闭「坊市制」到北宋开放「街市制」，时间（取消宵禁）与空间（破墙临街开店）双重松绑，催生了鲜活的市民烟火气。",
        partnerFollowUp:
          "如果我们穿越回北宋汴梁逛一晚州桥夜市，能吃到哪些当时新流行的点心与饮品？",
      },
      {
        id: "zh-columbian-exchange",
        category: "全球史",
        prompt:
          "明清时期中国人口从一亿余跃升至四亿以上，除了税制变化外，哪组来自美洲的「哥伦布大交换」作物发挥了关键支撑作用？",
        options: [
          "番薯、玉米与马铃薯：耐旱耐瘠薄，盘活了原本难以种稻麦的丘陵山地",
          "葡萄、石榴与核桃：西汉张骞通西域时才首次从美洲引进",
          "占城稻与棉花：均原产于北美洲并在清末才传入江南",
          "小麦与大麦：直到 17 世纪才随大帆船首次进入东亚",
        ],
        correctIndex: 0,
        explanation:
          "美洲高产耐旱作物在明代中叶后经海陆多路传入，让大量山地丘陵得以养活人口，同时也重塑了土地开发与生态环境。",
        partnerFollowUp:
          "餐桌上的辣椒也是明代才传入中国的，在没有辣椒之前，川湘黔地区靠什么食材调味辛香？",
      },
      {
        id: "zh-bamboo-to-paper",
        category: "知识物质史",
        prompt:
          "先秦典籍（如《老子》《论语》）往往言简意赅、字字如金，而后世著述篇幅浩繁。除了文体演进，哪项物质条件变化对此影响极大？",
        options: [
          "书写载体从沉重昂贵的竹木简牍转向轻便廉价的纸张，大幅解放了记录容量",
          "先秦学者普遍规定每篇文章不得超过五十字的法律上限",
          "汉代以后汉语词汇量缩减，只能靠拉长句子表达原意",
          "造纸术发明后毛笔立即被淘汰，书写速度提高了百倍",
        ],
        correctIndex: 0,
        explanation:
          "「学富五车」在竹简时代其实装不了多少万字；刻写、编联与搬运的高昂成本倒逼古人极度凝练，而纸张普及让长篇注疏与叙事成为可能。",
        partnerFollowUp:
          "物质载体怎样塑造文风？今天短视频与碎片化屏幕又在怎样改变现代人的表达结构？",
      },
      {
        id: "zh-dual-evidence",
        category: "史学方法",
        prompt:
          "王国维提出著名的「二重证据法」，成功印证了《史记·殷本纪》中商王世系的高度可信。他所说的「二重」指的是哪两类证据互证？",
        options: [
          "「纸上之材料」（传世文献）与「地下之新材料」（殷墟甲骨金文等考古发现）相互印证",
          "本国正史记载与同时期欧洲旅行家游记相互印证",
          "官方修撰的实录与民间流传的神话传说直接相加",
          "两位不同朝代史学家的主观议论投票表决",
        ],
        correctIndex: 0,
        explanation:
          "单靠传世古籍难免经历代传抄改动，单靠出土器物又往往零散无上下文；两者碰撞互证，正是现代考据学的基石。",
        partnerFollowUp:
          "除了殷墟甲骨，近年像睡虎地秦简或海昏侯墓还改写了哪些我们对古代日常的认知？",
      },
      {
        id: "zh-rail-timezone",
        category: "现代性变迁",
        prompt:
          "在 19 世纪以前，世界各地城镇大多按各自头顶的「正午日影」校准本地时间；是什么技术网络的普及直接倒逼出了全球标准时区？",
        options: [
          "跨区域铁路网与电报调度：若沿途各站各用本地太阳时，单线错车与时刻表将陷入混乱",
          "机械摆钟的发明：摆钟只能在格林尼治经线上正常走时",
          "远洋帆船贸易：帆船需要每小时与陆地广播实时对表",
          "工厂照明煤气灯：统一开关灯时间需要跨国条约约束",
        ],
        correctIndex: 0,
        explanation:
          "当火车速度第一次让十几分钟的经度时差变成撞车风险，铁路公司率先统一了「铁路时间」，进而推动了 1884 年国际标准时区体系。",
        partnerFollowUp:
          "人类对「时间精度」的感知从看日晷、听晨钟暮鼓到看精确到秒的列车时刻表，生活节奏发生了什么变化？",
      },
      {
        id: "zh-annales-longue",
        category: "史学视野",
        prompt:
          "法国年鉴学派大师布罗代尔在《地中海》中提出「长时段（Longue durée）」视角，主张除了王侯将相的政治事件外，更应关注什么？",
        options: [
          "地理气候、农耕商路与日常生活结构等历经数百年缓慢演变的深层基底",
          "只记录单场战役中精确到分钟的传令兵路线",
          "完全舍弃一切经济与人口数据，只做文学修辞分析",
          "仅研究最近五年内发生的突发外交新闻",
        ],
        correctIndex: 0,
        explanation:
          "政治事件犹如海面翻腾的浪花，而地理环境、气候周期与社会经济结构才是托起浪花的深海暗流。",
        partnerFollowUp:
          "如果用布罗代尔的「三层时间尺度」来观察江南水乡或西北绿洲，会看到怎样不同的历史层次？",
      },
      {
        id: "zh-tea-horse",
        category: "边疆与贸易",
        prompt:
          "宋明时期绵延西南的「茶马古道」历经数百年不衰，为什么边疆游牧与高原族群对中原砖茶有着刚性需求？",
        options: [
          "高寒牧区饮食以牛羊肉奶为主、蔬菜匮乏，茶叶中的多酚与维生素能助消化解油腻并补充微量元素",
          "因为茶叶在高原地区被当作唯一的金属货币替代品铸成钱币",
          "因为当时的战马必须每天饮用浓茶才能适应平原气候",
          "纯粹出于宫廷礼仪规定，民间牧民从不饮用砖茶",
        ],
        correctIndex: 0,
        explanation:
          "农耕区缺良马、高寒牧区缺果蔬解腻，「茶马互市」本质上是不同生态圈在地理与物产上的深度互补。",
        partnerFollowUp:
          "像茶马古道这样由「生态互补」驱动的历史贸易路线，世界上还有哪些经典例子？",
      },
      {
        id: "zh-qin-standard",
        category: "制度经济史",
        prompt:
          "从制度经济学视角看，「书同文、车同轨、统一度量衡与货币」除了政治象征外，对古代社会运行最实在的作用是什么？",
        options: [
          "大幅降低跨区域契约沟通、道路运输与称量换算的交易成本",
          "彻底消除了各地的方言口音差异，让全国口语瞬间一致",
          "让所有农具都由咸阳同一家工坊手工锻造",
          "使水路漕运完全不再需要修建运河",
        ],
        correctIndex: 0,
        explanation:
          "当每过一地都要重新换算尺斗、改装车轴、辨认异体字，跨地区贸易与政令传递就会寸步难行；标准化是规模协作的隐形底座。",
        partnerFollowUp:
          "现代世界里的集装箱标准尺寸或互联网 TCP/IP 协议，是不是也扮演着「车同轨」的角色？",
      },
      {
        id: "zh-microhistory",
        category: "微观史学",
        prompt:
          "传统宏大叙事常聚焦帝王诏令与朝代更替，而当代「微观史学」喜欢深挖一份乡村磨坊主的审讯笔录或一户徽商的家庭账簿。其独特价值在于？",
        options: [
          "透过普通个体在制度缝隙中的真实抉择与观念世界，照见宏大概括难以捕捉的历史肌理",
          "用单个传奇故事直接推翻所有宏观人口与经济统计",
          "证明重大历史制度对普通人的生活没有任何影响",
          "把严肃史学完全改写成虚构武侠小说",
        ],
        correctIndex: 0,
        explanation:
          "宏观史像高空俯瞰地图，微观史像走进巷弄听人说话；把两者结合，历史才既有骨架又有体温。",
        partnerFollowUp:
          "如果我想入门好读又经典的微观史学著作，有哪些适合周末精读的代表作推荐？",
      },
    ],
    enQuestions: [
      {
        id: "en-silk-road",
        category: "World History",
        prompt:
          "Why do historians emphasize that the Silk Road mattered far beyond silk commerce?",
        options: [
          "It acted as a two-way network transmitting papermaking, crops, philosophies, and artistic styles",
          "It was a single paved highway run continuously by one empire for a thousand years",
          "It carried only royal gifts and never touched everyday diet or craft",
          "It lost all historical relevance the day sea routes opened",
        ],
        correctIndex: 0,
        explanation:
          "Shifting caravan routes carried technologies, crops, and ideas in both directions across Eurasia.",
        partnerFollowUp:
          "Tell me the story of one everyday food or craft that traveled along the Silk Road.",
      },
      {
        id: "en-primary-source",
        category: "Historical Method",
        prompt:
          "When studying daily life in a 19th-century port city, which item is a primary source?",
        options: [
          "A dockworker's handwritten diary and market ledger from that decade",
          "A modern university textbook chapter on industrialization",
          "A recent podcast episode summarizing three biographies",
          "An encyclopedia overview compiled last year",
        ],
        correctIndex: 0,
        explanation:
          "Primary sources are created directly within the period studied, whereas secondary sources interpret them later.",
        partnerFollowUp:
          "How do historians cross-check bias when even a primary diary reflects one person's viewpoint?",
      },
      {
        id: "en-printing",
        category: "Media History",
        prompt:
          "Why did movable-type printing mark an inflection point in intellectual history?",
        options: [
          "It slashed reproduction costs and scribal drift, opening texts to broad public verification and debate",
          "It instantly abolished letter-writing and oral debate",
          "It unified every spoken tongue into a single alphabet overnight",
          "It printed only royal tax rolls rather than science or literature",
        ],
        correctIndex: 0,
        explanation:
          "Cheaper, reproducible editions let scholars compare findings and widened literacy dramatically.",
        partnerFollowUp:
          "How does shifting from print pages to searchable digital text change deep reading?",
      },
      {
        id: "en-rail-time",
        category: "Modernity",
        prompt:
          "Before the late 19th century, most towns set clocks by local solar noon. What network forced the adoption of standardized time zones?",
        options: [
          "Intercity railways and telegraphs, where conflicting local times made scheduling dangerous and chaotic",
          "Sundial guilds seeking international patent protection",
          "Agricultural harvests requiring synchronized global planting",
          "Medieval cathedral bells coordinating across continents",
        ],
        correctIndex: 0,
        explanation:
          "High-speed rail schedules could not tolerate dozens of local solar times along one track, catalyzing standard time zones.",
        partnerFollowUp:
          "What other everyday conventions were quietly invented to coordinate industrial networks?",
      },
      {
        id: "en-columbian-crops",
        category: "Global History",
        prompt:
          "How did American crops such as potatoes, sweet potatoes, and maize reshape Old World demographics after 1500?",
        options: [
          "Their high caloric yield and resilience on upland or poor soils fueled major population growth across Eurasia",
          "They replaced rice and wheat completely within ten years",
          "They grew only in tropical greenhouses for royal banquets",
          "They reduced agricultural output wherever planted",
        ],
        correctIndex: 0,
        explanation:
          "Calorie-dense New World tubers thrived where traditional grains struggled, transforming diets and population ceilings.",
        partnerFollowUp:
          "How did the Columbian Exchange reshape regional cuisines we now think of as 'ancient traditions'?",
      },
      {
        id: "en-longue-duree",
        category: "Historiography",
        prompt:
          "Fernand Braudel's concept of the 'longue durée' urged historians to look beneath battles and treaties toward what?",
        options: [
          "Slow-moving structures like geography, climate, trade routes, and everyday material life",
          "Minute-by-minute court gossip exclusively",
          "Purely fictional legends detached from archives",
          "Only events lasting less than twenty-four hours",
        ],
        correctIndex: 0,
        explanation:
          "Events are surface crests; geography, ecology, and material routines shape the deep currents beneath.",
        partnerFollowUp:
          "Give me an example of a modern issue that looks completely different through a 'longue durée' lens.",
      },
    ],
  },
  {
    id: "literature-expression",
    labelZh: "文学表达",
    labelEn: "Expression",
    titleZh: "文学表达 · 沟通共情",
    titleEn: "Literature & Clear Expression",
    subtitleZh: "推敲字句肌理、叙事留白与沟通分寸，练出精准而有温度的表达",
    subtitleEn: "Word craft, narrative subtext, empathy, and persuasive clarity",
    zhQuestions: [
      {
        id: "zh-luxun-detail",
        category: "文学赏析",
        prompt:
          "鲁迅写孔乙己早年买酒用「排出九文大钱」，后来落魄时改用「摸出四文大钱」。一字之差最精妙的作用是什么？",
        options: [
          "通过细微动作对比，无须直白议论便立住了人物处境与自尊心理的跌落",
          "只是为了避免两个自然段重复使用同一个动词",
          "纯粹记录当时酒馆结账的两种不同货币面额",
          "用来暗示酒馆掌柜悄悄提高了黄酒的售价",
        ],
        correctIndex: 0,
        explanation:
          "「排」里带着尚存的体面与矜持，「摸」里透着囊中羞涩与局促。好文字靠具体动作「呈现」而非空泛形容词「告知」。",
        partnerFollowUp:
          "带我做一个 1 分钟改写练习：把一句平淡的心理描写改成有画面感的动作白描吧！",
      },
      {
        id: "zh-empathy",
        category: "人文沟通",
        prompt:
          "日常沟通里常把「同理心（Empathy）」和「同情心（Sympathy）」混用，两者的核心区别更接近哪一项？",
        options: [
          "同理心是走进对方视角理解处境与感受，同情心则偏重旁观视角下的怜悯与惋惜",
          "同理心只能用于熟人之间，同情心只能用于陌生人",
          "同情心比同理心更能直接解决对方的问题",
          "两者含义完全相同，只是翻译习惯不同",
        ],
        correctIndex: 0,
        explanation:
          "同情心常停留在「真可怜」的距离感；同理心则是先接住对方的真实处境与逻辑，建立真正的理解连接。",
        partnerFollowUp:
          "当朋友倾诉焦虑时，怎样回应既能体现同理心，又不会变成生硬的说教给建议？",
      },
      {
        id: "zh-framing",
        category: "修辞心理",
        prompt:
          "同一项方案，写成「成功率高达 90%」往往比写成「有 10% 的失败风险」更容易获得支持。这种现象叫什么？",
        options: [
          "框架效应：同一事实采用收获或损失的不同叙事框架，会显著改变受众的情绪与抉择",
          "蝴蝶效应：极小的信息误差最终演变为不可控后果",
          "近因效应：人们只记得句子里最后出现的那个数字",
          "墨菲定律：只要有失败可能就一定会发生",
        ],
        correctIndex: 0,
        explanation:
          "数字完全等价，但「强调所得」与「强调所失」会唤醒截然不同的风险直觉。识破框架，才能在阅读与写作中收放自如。",
        partnerFollowUp:
          "给我两句常见的商业广告或新闻标题，考考我能不能把它们还原成零滤镜的中立事实！",
      },
      {
        id: "zh-hemingway-iceberg",
        category: "叙事艺术",
        prompt:
          "海明威提出著名的「冰山理论」：冰山在海面移动之所以庄严宏伟，是因为它只有八分之一露出水面。这对写作最大的启发是？",
        options: [
          "作者自己必须胸有全貌，但落笔时克制留白，让读者从精炼对话与细节中读出言外之意",
          "写文章应该把八分之七的关键论据彻底删掉让读者猜谜",
          "学术论文和实验报告也绝对不能写出明确的结论句",
          "篇幅越短的句子就一定比长句更有文学深度",
        ],
        correctIndex: 0,
        explanation:
          "「留白」不等于「腹中空空」；只有作者真正吃透了水下的八分之七，水面上露出的那八分之一才会有千钧张力。",
        partnerFollowUp:
          "中国古典诗词里的「不着一字，尽得风流」和海明威的冰山理论有哪些异曲同工之处？",
      },
      {
        id: "zh-synaesthesia",
        category: "修辞品味",
        prompt:
          "朱自清《荷塘月色》写道：「微风过处，送来缕缕清香，仿佛远处高楼上渺茫的歌声似的。」这里打通了哪两种感官体验？",
        options: [
          "通感（移觉）：将嗅觉上时断时续、若有若无的荷香，转化为听觉上渺茫悠远的歌声",
          "夸张：把微弱的花香放大成震耳欲聋的音乐会",
          "借代：用高楼直接代替荷塘周围的柳树",
          "拟人：赋予荷花主动开口唱歌的人类人格",
        ],
        correctIndex: 0,
        explanation:
          "「清香」与「远处歌声」在轻柔、断续、缥缈的心理感受上相通；跨越感官边界的比拟能瞬间唤醒读者立体的通感记忆。",
        partnerFollowUp:
          "白居易写琵琶声「大珠小珠落玉盘」、钱钟书《围城》里的通感名句还有哪些值得细品？",
      },
      {
        id: "zh-nvc-observation",
        category: "高效沟通",
        prompt:
          "马歇尔·卢森堡在《非暴力沟通》中强调，减少沟通对抗的第一步是「区分观察与评论」。以下哪句话属于纯粹的「观察」而非贴标签式的「评论」？",
        options: [
          "「这周的三次晨会，你有两次在九点十分之后到场。」",
          "「你最近工作态度太散漫了，根本不把团队放在心上。」",
          "「你总是习惯性拖延，从来没有一点时间观念。」",
          "「大家都觉得你是个不靠谱的合作伙伴。」",
        ],
        correctIndex: 0,
        explanation:
          "一旦使用「总是、从不、散漫」这类定性评价，对方本能就会竖起防御盾牌；陈述可核对的具体事实，才能打开对话空间。",
        partnerFollowUp:
          "除了「观察」，非暴力沟通的后三步（感受、需要、请求）怎么自然地串成一句不生硬的话？",
      },
      {
        id: "zh-joy-for-sorrow",
        category: "古典诗学",
        prompt:
          "《诗经·采薇》名句「昔我往矣，杨柳依依；今我来思，雨雪霏霏」，王夫之赞叹其「以乐景写哀，一倍增其哀」。其艺术张力源于？",
        options: [
          "春日明媚柔美的杨柳与出征离愁形成强烈反衬，比单纯堆砌悲苦字眼更刺痛人心",
          "古人认为杨柳是悲伤的植物，而大雪代表欢庆丰年",
          "诗人在出征时其实非常快乐，返乡时才开始难过",
          "纯粹为了凑齐四言诗的押韵与对仗工整",
        ],
        correctIndex: 0,
        explanation:
          "景物愈是明丽热闹，愈显出局中人的孤寂与苍凉；正反张力的错位对比，往往比顺向直述更有回响。",
        partnerFollowUp:
          "影视镜头或现代小说里，有没有类似「以热闹明快场景反衬人物孤独」的经典片段？",
      },
      {
        id: "zh-pyramid-opening",
        category: "结构化表达",
        prompt:
          "写工作汇报、学术摘要或向他人请教复杂问题时，「金字塔原理」主张的「结论先行、以上统下」主要解决什么痛点？",
        options: [
          "降低读者在海量背景细节中猜测主旨的认知负荷，先立主干再按需展开分论据",
          "禁止在文章里出现任何具体数据与案例细节",
          "要求所有文学小说也必须在第一句话剧透大结局",
          "用华丽排比句把简单结论包装得高深莫测",
        ],
        correctIndex: 0,
        explanation:
          "文学重在营造审美体验，而实用沟通重在高效对齐认知；先把核心判断托出，对方才能带着清晰的坐标系理解你的论据。",
        partnerFollowUp:
          "如果我要向导师或伙伴请教一个卡住的难题，怎么用 3 句话搭出最清晰的提问结构？",
      },
      {
        id: "zh-unreliable-narrator",
        category: "叙事视角",
        prompt:
          "在《狂人日记》或石黑一雄《长日将尽》中，作者故意采用「不可靠叙述者（Unreliable Narrator）」第一人称讲述故事，妙处何在？",
        options: [
          "叙述者的自我辩解、盲区与客观事实之间产生微妙裂缝，邀请读者主动做侦探去拼出真相",
          "因为作者自己也没想清楚人物的真实动机",
          "第一人称一定比第三人称更容易写心理活动",
          "为了证明小说里的所有细节都不必讲逻辑自洽",
        ],
        correctIndex: 0,
        explanation:
          "当讲述者自身带着偏见、执念或时代局限，读者在字里行间读懂「他隐瞒了什么、自欺了什么」的那一刻，会产生极强的审美品味。",
        partnerFollowUp:
          "阅读带「不可靠叙述者」的作品时，有哪些文本蛛丝马迹能帮读者识破叙述者的自欺？",
      },
      {
        id: "zh-defamiliarization",
        category: "文艺理论",
        prompt:
          "俄国形式主义学者什克洛夫斯基提出文学的使命是「陌生化（Defamiliarization）」——例如托尔斯泰故意从一匹马的视角去描写人类的「私有财产」概念。这样写是为了？",
        options: [
          "打破日常习以为常的麻木惯性，迫使读者像第一次看见那样重新审视熟悉的事物",
          "故意使用生僻古字让普通读者完全看不懂文章",
          "把所有社会学问题都简化成动物寓言",
          "证明动物比人类更懂得法律契约",
        ],
        correctIndex: 0,
        explanation:
          "人一旦对日常词汇习以为常，感知就会钝化；换一个陌生视角剥去习惯外壳，事物的荒诞或本真才会重新浮现。",
        partnerFollowUp:
          "能不能选一件现代人天天离不开的东西（比如闹钟或电梯），试着用「陌生化」视角写两句？",
      },
      {
        id: "zh-orwell-clarity",
        category: "写作锤炼",
        prompt:
          "乔治·奥威尔在《政治与英语》中提出六条写作戒律，其中强调「能用短词就不选长词，能删掉的词坚决删掉」。这背后的核心写作观是？",
        options: [
          "好文风像一块干净的玻璃窗：精准的动词与名词让思想清晰透出，而浮肿套话往往在掩饰思考的含混",
          "所有学术专有名词都应该一律废除不用",
          "句子越短就代表思想越深刻，超过十个字就是败笔",
          "写作完全不需要考虑节奏感与修辞美感",
        ],
        correctIndex: 0,
        explanation:
          "当一个人还没想透问题时，最容易下意识堆砌「赋能、抓手、极其、全方位」等虚词；删掉赘余，逻辑骨架自然水落石出。",
        partnerFollowUp:
          "在修改自己的论文或随笔初稿时，有哪些最好用的「消肿删词清单」？",
      },
      {
        id: "zh-subtext",
        category: "戏剧与对话",
        prompt:
          "契诃夫戏剧里，人物明明内心面临离别剧痛，嘴上却只在闲聊「今天天气真冷啊，地图挂歪了」。这种对话写作技巧被称为？",
        options: [
          "潜台词（Subtext）：冰面上是克制琐碎的日常对白，冰面下涌动着真正的情感暗流",
          "跑题赘笔：作者忘记了本场戏的核心冲突",
          "戏剧独白：让角色直接对着观众大声喊出中心思想",
          "背景交代：纯粹为了给舞美道具组提示布景位置",
        ],
        correctIndex: 0,
        explanation:
          "真实生活里人们极少把内心最痛处直白喊出来；表面越克制顾左右而言他，观众感受到的潜台词张力反而越震撼。",
        partnerFollowUp:
          "日常阅读小说或看电影时，怎么训练自己捕捉对话背后的「潜台词」？",
      },
    ],
    enQuestions: [
      {
        id: "en-show-dont-tell",
        category: "Writing Craft",
        prompt:
          "Writing 'He counted four worn coins with trembling fingers' instead of 'He was very poor' demonstrates which principle?",
        options: [
          "Show, don't just tell: concrete observable actions let readers feel reality directly",
          "Redundancy: padding word count with extra clauses",
          "Passive detachment: hiding the subject of the sentence",
          "Jargon signaling: proving authority through technical terms",
        ],
        correctIndex: 0,
        explanation:
          "One vivid sensory detail carries far more credibility and resonance than an abstract adjective.",
        partnerFollowUp:
          "Give me one flat sentence and help me rewrite it with crisp action detail.",
      },
      {
        id: "en-empathy",
        category: "Communication",
        prompt:
          "How does empathy differ most meaningfully from sympathy in conversation?",
        options: [
          "Empathy steps inside another's perspective to understand; sympathy observes from a safe distance feeling sorry",
          "Empathy applies only to family, while sympathy applies to colleagues",
          "Sympathy resolves practical problems faster than empathy",
          "They are identical synonyms in rhetoric",
        ],
        correctIndex: 0,
        explanation:
          "Empathy connects with lived experience first, creating trust before jumping to advice.",
        partnerFollowUp:
          "Show a 2-column contrast between sympathetic clichés and genuinely empathetic responses.",
      },
      {
        id: "en-framing",
        category: "Rhetoric",
        prompt:
          "Why does '90% survival rate' win far wider approval than '10% mortality rate' for the exact same procedure?",
        options: [
          "Framing effect: gain-framed vs. loss-framed wording triggers asymmetric emotional weights",
          "Butterfly effect: tiny rounding errors compounding over time",
          "Recency bias: recalling only the final word in a sentence",
          "Dunning-Kruger effect: overestimating expertise in medicine",
        ],
        correctIndex: 0,
        explanation:
          "Logically equivalent numbers feel drastically different depending on whether gains or losses are highlighted.",
        partnerFollowUp:
          "Give me two framed headlines to practice rewriting into neutral statements.",
      },
      {
        id: "en-iceberg-theory",
        category: "Narrative Craft",
        prompt:
          "What is the core lesson of Hemingway's 'Iceberg Theory' of prose?",
        options: [
          "When a writer truly knows the deeper story, omitting explicit explanation gives the visible details quiet power",
          "Writers should withhold random plot facts so nobody can follow the story",
          "Technical manuals should avoid stating clear conclusions",
          "Adjectives are more powerful than concrete nouns and verbs",
        ],
        correctIndex: 0,
        explanation:
          "Restraint works when the underlying structure is solid—readers feel the weight beneath the surface.",
        partnerFollowUp:
          "How does literary restraint compare with structured clarity in analytical essays?",
      },
      {
        id: "en-nvc-observation",
        category: "Constructive Dialogue",
        prompt:
          "In Nonviolent Communication, which statement is a clean 'observation' rather than an evaluative label?",
        options: [
          "'In our last three drafts, two arrived after the Friday noon deadline.'",
          "'You never take team deadlines seriously anymore.'",
          "'You are a chronically disorganized writer.'",
          "'Everyone can tell you don't care about this project.'",
        ],
        correctIndex: 0,
        explanation:
          "Specific, verifiable observations invite problem-solving, whereas character labels trigger defensiveness.",
        partnerFollowUp:
          "Help me turn a frustrating team complaint into a clear observation + request.",
      },
      {
        id: "en-orwell-prose",
        category: "Clear Style",
        prompt:
          "Why did George Orwell advise cutting every unnecessary word and preferring concrete verbs over vague abstractions?",
        options: [
          "Clean prose acts like a clear windowpane, whereas inflated jargon often masks fuzzy thinking",
          "Complex ideas cannot be expressed in English",
          "Every sentence over eight words is grammatically incorrect",
          "Metaphors should never appear in essays",
        ],
        correctIndex: 0,
        explanation:
          "Trimming filler words forces hidden logical gaps into the open where you can sharpen them.",
        partnerFollowUp:
          "What are three quick self-editing checks to tighten an academic paragraph?",
      },
    ],
  },
  {
    id: "science-curiosity",
    labelZh: "博物科学",
    labelEn: "Science",
    titleZh: "博物科学 · 万物机理",
    titleEn: "Everyday Science & Natural Inquiry",
    subtitleZh: "用实证对照与第一性原理解开自然现象与日常万物背后的精巧机制",
    subtitleEn: "Controlled experiments, physics in daily life, and biological mechanisms",
    zhQuestions: [
      {
        id: "zh-tree-mass-co2",
        category: "生命科学",
        prompt:
          "一棵小柳树苗种在木桶里五年长重了 70 多公斤，但桶里的干土重量只减少了不到 100 克。柳树新长出的几十公斤木质干重，绝大部分究竟来自哪里？",
        options: [
          "空气中的二氧化碳（CO₂）：叶片通过光合作用把气态碳固定转化为纤维素与有机物（水亦参与供氢）",
          "全靠树根偷偷把木桶外壁吸收转化成了树皮",
          "百分之百来自土壤里的矿物质微量元素膨胀",
          "阳光本身具有重量，直接凝结成了固态木头",
        ],
        correctIndex: 0,
        explanation:
          "这曾困扰人类数百年！大树参天的躯干并非「吃土长大的」，绝大部分碳骨架其实是从看不见的空气里一分子一分子「编织」出来的。",
        partnerFollowUp:
          "从海尔蒙特种柳树到后来科学家发现光合作用真相，这段科学侦探史经历了哪几次反转？",
      },
      {
        id: "zh-double-blind",
        category: "实验方法",
        prompt:
          "测试一种新药是否真正有效时，为什么现代医学黄金标准要求采用「随机双盲对照试验」（连发药医生和受试者都不知道谁分到了真药或安慰剂）？",
        options: [
          "同时排除受试者的「安慰剂心理暗示」与医护人员在观察打分时的潜意识偏见",
          "纯粹为了替制药公司保密配方防止竞争对手模仿",
          "因为如果病人知道药名，药物的化学分子结构就会失效",
          "为了减少参与试验所需的总样本人数",
        ],
        correctIndex: 0,
        explanation:
          "单盲只能防病人的心理期待；若医生知道谁吃了真药，语气神态和症状评估都会不自觉倾斜。「双盲 + 随机对照」才能剥离出纯粹的药理效应。",
        partnerFollowUp:
          "在无法做严格「双盲实验」的社会科学或教育研究里，学者们怎么尽量控制干扰变量？",
      },
      {
        id: "zh-antibiotic-selection",
        category: "演化生物学",
        prompt:
          "人们常说「滥用抗生素会让细菌产生耐药性」，从达尔文自然选择视角看，更准确的微观过程是怎样的？",
        options: [
          "细菌群落原本就存在随机突变出的极少数耐药个体；抗生素杀光了敏感菌，把生存空间全留给了耐药菌繁殖",
          "每一只普通细菌闻到抗生素后，当场开会学习研究出了防毒面具",
          "抗生素把人体细胞改造成了细菌的保护壳",
          "耐药性只会在病毒身上发生，细菌根本没有遗传物质",
        ],
        correctIndex: 0,
        explanation:
          "变异是随机在先的，环境（抗生素）扮演的是「筛子」角色而非「教练」角色。半途停药最容易留下半死不活的耐药幸存菌卷土重来。",
        partnerFollowUp:
          "「随机变异 + 自然选择」和拉马克的「用进废退」在解释长颈鹿脖子变长时有什么核心差别？",
      },
      {
        id: "zh-plateau-boiling",
        category: "日常物理",
        prompt:
          "在海拔四千米的高原上用敞口锅煮米饭，水明明已经咕嘟沸腾了，米饭却很容易夹生；改用高压锅就能煮熟。核心物理原因是什么？",
        options: [
          "高原气压低导致水的沸点跌破 90℃，温度不够使淀粉充分糊化；高压锅密封增压重新抬高了沸点",
          "高原氧气稀薄，水分子缺乏氧气助燃所以没有热量",
          "高原重力变大，米粒内部结构被压得水进不去",
          "高压锅能发出超声波直接把米粒震熟，与温度无关",
        ],
        correctIndex: 0,
        explanation:
          "「沸腾」不等于「一定到了 100℃」！沸点随气压升降而变化，煮熟食物靠的是实打实的温度而非水泡翻滚的样子。",
        partnerFollowUp:
          "反过来想：利用「减压能降低沸点」的原理，食品工业是怎么制作冻干咖啡或低温浓缩果汁的？",
      },
      {
        id: "zh-tidal-locking",
        category: "天文直觉",
        prompt:
          "千百年来，地球上的人抬头看月亮，看到的永远是同一幅「月面纹路」（正面），从来没在地面直接见过月球背面。这背后的天体力学机制是？",
        options: [
          "潮汐锁定：地球引力长期拉扯使月球自转周期与绕地公转周期严格相等（都是约 27.3 天）",
          "月球根本不自转，像一颗钉死在天幕上的静止灯泡",
          "月球背面永远没有太阳光照射，所以一片漆黑看不见",
          "地球大气层折射刚好把月球背面的光线全部挡住了",
        ],
        correctIndex: 0,
        explanation:
          "月球其实一直在自转，只是「转一圈」刚好等于「绕地球走一圈」，就像一个人围着篝火侧身走始终面向火堆；而且月球背面同样有昼夜交替，并非永远黑暗！",
        partnerFollowUp:
          "为什么很多人误以为「月球背面（Far side）」是「永远照不到阳光的暗面（Dark side）」？",
      },
      {
        id: "zh-doppler-siren",
        category: "波动物理",
        prompt:
          "救护车鸣着警笛迎面疾驰而来时声音尖锐高亢，从你身边擦肩而过飞驰远去的那一瞬间，音调突然变低沉了。这种现象源于？",
        options: [
          "多普勒效应：声源迎面靠近时声波被压缩、频率升高，远离时声波被拉长、频率降低",
          "救护车司机在经过行人身边时按规定手动切换了低音喇叭",
          "声音越远传播速度越慢，导致声波能量变成了次声波",
          "人耳鼓膜在受惊后会短暂失去对高音的听觉",
        ],
        correctIndex: 0,
        explanation:
          "不仅声波如此，光波也遵循多普勒效应——天文学家正是靠遥远星系光谱向红端移动（红移），发现了宇宙正在膨胀！",
        partnerFollowUp:
          "警察测速雷达和医院里的「彩超（彩色多普勒超声）」也是用同一个多普勒原理吗？",
      },
      {
        id: "zh-seismic-pwaves",
        category: "地球科学",
        prompt:
          "手机地震预警往往能在剧烈摇晃到达前几秒至几十秒弹出倒计时，但并非「提前预测地震发生」，它抢出黄金时间差的原理是什么？",
        options: [
          "地震发生后，破坏力小的纵波（P 波）跑得比破坏力强的横波（S 波）快，而电磁波传讯息更是接近光速",
          "气象卫星提前半小时拍到了地壳深处岩浆发光",
          "利用动物异常行为大数据在震前一天自动触发警报",
          "地震波在遇到城市高楼群时会自动减速停顿半分钟",
        ],
        correctIndex: 0,
        explanation:
          "震中附近的监测仪一旦捕捉到跑在前面的纵波，立刻用每秒 30 万公里的电磁波向周边发出警报，跑赢每秒仅几公里的破坏性横波。",
        partnerFollowUp:
          "科学家当年是怎么仅凭地震波在地球内部的折射与「阴影区」，推断出地球有液态外核的？",
      },
      {
        id: "zh-pasteur-swan",
        category: "科学史",
        prompt:
          "19 世纪巴斯德设计了精妙的「鹅颈瓶实验」：把煮沸的肉汤装在细长弯曲开口的玻璃瓶里，空气能自由进出，肉汤却几年不腐败；一旦打断瓶颈很快长满微生物。这证明了什么？",
        options: [
          "腐败源于空气中飘浮并被弯管截留的微生物，而非肉汤接触空气就能「无中生有自然发生」",
          "弯曲的玻璃管能把进入瓶内的氧气转化为臭氧杀菌",
          "微生物害怕光线折射，不敢穿过弯曲透明的玻璃管",
          "煮沸后的肉汤永久失去了任何生物所需的营养成分",
        ],
        correctIndex: 0,
        explanation:
          "支持「自然发生说」的人曾质疑密封瓶是因为缺氧才不长菌；鹅颈瓶既让空气流通、又靠重力把尘埃微生物挡在弯管底部，一举给出了无懈可击的对照证明。",
        partnerFollowUp:
          "科学史上还有哪些像「鹅颈瓶」一样极简却一锤定音的天才实验设计？",
      },
      {
        id: "zh-vaccine-memory",
        category: "免疫机理",
        prompt:
          "接种疫苗并不能像涂消毒水那样把进入体内的病原体直接烫死，它保护人体的真正核心机制是什么？",
        options: [
          "用无害或减毒的抗原提前完成「实战演习」，让免疫系统留下特异性记忆细胞，真遇强敌时迅速精准反击",
          "疫苗药液会在血液里停留几十年直接充当抗生素",
          "疫苗能永久升高人体基础体温让病毒无法存活",
          "疫苗会把呼吸道黏膜封闭起来阻止空气中一切颗粒进入",
        ],
        correctIndex: 0,
        explanation:
          "初次免疫应答往往慢半拍，容易让病原体抢占先机；疫苗相当于提前发下「通缉令图像」，二次响应速度和抗体浓度会呈数量级跃升。",
        partnerFollowUp:
          "为什么有些疫苗打一次能管几十年，而流感疫苗却往往需要每年更新接种？",
      },
      {
        id: "zh-entropy-life",
        category: "跨学科科学",
        prompt:
          "热力学第二定律指出孤立系统的总熵（无序度）总是趋向增加，那为什么生物体却能维持高度精密有序的细胞与组织结构？",
        options: [
          "生命是开放系统而非孤立系统：通过不断摄取低熵能量并向环境排出热量与代谢废物来维持自身局部有序",
          "生物体内存在神秘力量直接推翻了热力学物理定律",
          "细胞结构其实比一团散乱气体更加无序混乱",
          "只有植物遵守热力学定律，动物完全不受熵增影响",
        ],
        correctIndex: 0,
        explanation:
          "薛定谔在《生命是什么》中将其概括为「生命以负熵为食」——局部的秩序井然，是以整个大环境总熵增加为代价换来的。",
        partnerFollowUp:
          "把「开放系统对抗熵增」借用到个人知识管理上，为什么只收藏不整理会让收藏夹越来越乱？",
      },
      {
        id: "zh-circadian-blue",
        category: "神经科学",
        prompt:
          "睡前长时间紧盯高亮度冷白光屏幕往往让人迟迟难以入睡，除了内容让人兴奋外，最直接的生理通路是什么？",
        options: [
          "视网膜上的内在光敏神经节细胞对短波蓝光高度敏感，向大脑发出「仍是白昼」信号并抑制褪黑素分泌",
          "屏幕蓝光会直接加热眼球晶状体导致体温骤升两度",
          "蓝光会把血液里的葡萄糖瞬间转化为咖啡因分子",
          "只有黑白电子墨水屏才会抑制褪黑素，彩色屏反而助眠",
        ],
        correctIndex: 0,
        explanation:
          "演化史上短波蓝光主要来自晴朗白昼的天空；晨间接触自然天光有助于校准清醒节律，夜间调暖调暗光源则是在顺应生理时钟。",
        partnerFollowUp:
          "科学安排早晚用眼与睡眠节律，对海马体把白天所学「巩固进长期记忆」有多大影响？",
      },
      {
        id: "zh-coral-bleaching",
        category: "生态科学",
        prompt:
          "海洋热浪来袭时常出现大面积「珊瑚白化」，色彩斑斓的珊瑚礁变成惨白色骨骼。珊瑚原本的缤纷色彩和主要能量来自哪里？",
        options: [
          "珊瑚虫体内共生的虫黄藻：海水过热迫使共生藻逃离，失去营养来源的珊瑚露出透明组织下的白色碳酸钙骨骼",
          "海水里的彩色塑料微粒附着在白色石头表面",
          "高温把海水里的盐分结晶成了白色糖霜盖在珊瑚上",
          "珊瑚属于深海开花植物，冬天落叶后自然变成白色树枝",
        ],
        correctIndex: 0,
        explanation:
          "珊瑚其实是动物（珊瑚虫）与微藻精妙共生的典范；白化初期珊瑚尚未立刻死亡，若水温及时回落，共生藻仍有机会回归复苏。",
        partnerFollowUp:
          "自然界里除了珊瑚与虫黄藻，地衣或豆科植物根瘤菌又是怎样实现跨界共生的？",
      },
    ],
    enQuestions: [
      {
        id: "en-tree-mass",
        category: "Biology",
        prompt:
          "When a sapling grows into a massive oak weighing tons, while the dry soil in its pot loses only ounces, where does most of the tree's dry carbon mass come from?",
        options: [
          "Carbon dioxide (CO₂) from the air, woven into cellulose and sugars via photosynthesis",
          "Solid soil minerals expanding inside the trunk",
          "Sunlight turning directly into heavy matter",
          "Nitrogen gas absorbed straight through tree bark",
        ],
        correctIndex: 0,
        explanation:
          "Trees are built largely out of thin air—leaves fix atmospheric carbon dioxide with hydrogen from water.",
        partnerFollowUp:
          "How did early scientists piece together the puzzle of photosynthesis step by step?",
      },
      {
        id: "en-double-blind",
        category: "Scientific Method",
        prompt:
          "Why are clinical trials 'double-blind' rather than only hiding group assignment from patients?",
        options: [
          "To prevent both patient placebo expectations and clinicians' unconscious scoring or cueing bias",
          "To keep competitors from reading the trial protocol",
          "Because knowing a drug's name alters its molecular structure",
          "To cut the required sample size in half",
        ],
        correctIndex: 0,
        explanation:
          "Clinicians who know who received the active treatment can subtly influence outcomes and evaluations without realizing it.",
        partnerFollowUp:
          "How do researchers test causal claims when randomized double-blind trials aren't ethical or feasible?",
      },
      {
        id: "en-antibiotic-selection",
        category: "Evolution",
        prompt:
          "What actually happens at the population level when antibiotic overuse breeds drug-resistant bacteria?",
        options: [
          "Pre-existing random mutants survive the drug while susceptible bacteria die off, leaving resistant strains to multiply",
          "Individual bacteria intentionally design resistance genes on demand",
          "Antibiotics mutate human cells into bacterial shields",
          "Viruses convert into bacteria under medication",
        ],
        correctIndex: 0,
        explanation:
          "Mutation is random; the antibiotic acts as an environmental filter selecting rare resistant variants.",
        partnerFollowUp:
          "Why does stopping an antibiotic course halfway make resistance worse?",
      },
      {
        id: "en-tidal-locking",
        category: "Astronomy",
        prompt:
          "Why do observers on Earth always see the same face of the Moon?",
        options: [
          "Tidal locking synchronized the Moon's rotation period with its ~27.3-day orbit around Earth",
          "The Moon does not rotate on its axis at all",
          "The far side of the Moon never receives sunlight",
          "Earth's atmosphere bends light away from the lunar far side",
        ],
        correctIndex: 0,
        explanation:
          "The Moon rotates once per orbit, keeping one hemisphere facing Earth while both sides experience day and night.",
        partnerFollowUp:
          "Does the 'far side of the Moon' get just as much sunlight as the near side?",
      },
      {
        id: "en-plateau-boiling",
        category: "Everyday Physics",
        prompt:
          "Why do potatoes take much longer to boil in an open pot on a high mountain peak?",
        options: [
          "Lower atmospheric pressure drops water's boiling point well below 100°C, so boiling water is less hot",
          "Thin mountain air lacks oxygen to heat the water",
          "Stronger mountain gravity compresses the potatoes",
          "Water molecules evaporate slower at high altitude",
        ],
        correctIndex: 0,
        explanation:
          "Cooking speed depends on temperature, not bubbles; pressure cookers seal steam to raise the boiling point back up.",
        partnerFollowUp:
          "How does vacuum freeze-drying use phase changes to preserve food flavor?",
      },
      {
        id: "en-pasteur-flask",
        category: "History of Science",
        prompt:
          "Why was Pasteur's curved swan-neck flask so decisive against 'spontaneous generation'?",
        options: [
          "Air flowed freely into the boiled broth while dust and microbes settled in the curved neck, keeping the broth sterile",
          "Curved glass converted oxygen into sterilizing ozone",
          "Microbes could not see around transparent corners",
          "Boiling permanently destroyed water's ability to host life",
        ],
        correctIndex: 0,
        explanation:
          "Critics claimed sealed flasks lacked 'vital air'; the open S-curve let air in while trapping airborne microbes.",
        partnerFollowUp:
          "What other classic experiments settled centuries-old debates with a simple control?",
      },
    ],
  },
  {
    id: "society-economics",
    labelZh: "经济社会",
    labelEn: "Economics",
    titleZh: "经济社会 · 协作博弈",
    titleEn: "Economics & Social Incentives",
    subtitleZh: "看懂稀缺权衡、信息不对称与公共协作背后的激励逻辑",
    subtitleEn: "Trade-offs, incentives, asymmetric information, and collective action",
    zhQuestions: [
      {
        id: "zh-opportunity-cost",
        category: "经济学直觉",
        prompt:
          "周六下午有一场不收门票的「免费讲座」，但听完需要花三小时，而你原本可以用这三小时完成一份稿酬 300 元的兼职或好好补一觉。经济学怎么看这场免费讲座的成本？",
        options: [
          "免费不等于零成本：真正的机会成本是你为了听讲座而放弃的最高价值选项",
          "既然门票零元，它的经济成本就严格等于零",
          "机会成本等于所有其他十几种可能安排的价值总和",
          "只有付出现金纸币的行为才算产生成本",
        ],
        correctIndex: 0,
        explanation:
          "时间不可再生，选择做一件事就意味着同时放弃了用这段时间做另一件事。看清机会成本，能帮我们戒掉「因为免费所以盲目囤积」的习惯。",
        partnerFollowUp:
          "把「机会成本」思维用在电子书囤积和订阅信息流上，怎么给自己的注意力做减法？",
      },
      {
        id: "zh-comparative-advantage",
        category: "分工与协作",
        prompt:
          "一位知名外科专家不仅做手术全院顶尖，连敲键盘整理病历的速度也比助理快一倍。按李嘉图「比较优势原理」，他该自己整理病历吗？",
        options: [
          "不该：专家把时间集中在相对优势最大的手术上、病历交给助理协作，双方总产出反而更高",
          "应该全部亲力亲为，因为他在每件事上都具有绝对优势",
          "应该抽签决定每天谁做手术谁写病历",
          "比较优势只在两个实力完全相等的人之间才成立",
        ],
        correctIndex: 0,
        explanation:
          "分工的依据不是「绝对谁更快」，而是「谁做哪件事的机会成本更低」。哪怕全能高手，精力有限时专注核心长板才能释放最大价值。",
        partnerFollowUp:
          "在人机协作（我 + AI 学习伙伴）的场景里，怎样运用「比较优势」划分各自最擅长的环节？",
      },
      {
        id: "zh-tragedy-commons",
        category: "公共治理",
        prompt:
          "一片向所有牧民免费开放的公共草场，每位牧民多放一只羊都能独享卖羊收益，而草场退化的损失由大家平摊，最终导致草场彻底沙化。这叫什么？",
        options: [
          "公地悲剧：个体边际收益与社会边际成本错位，缺乏规则协调时容易导致公共资源枯竭",
          "搭便车效应：没人愿意来草场放羊导致牧草疯长荒废",
          "规模经济：羊群数量越多，每平方米草场的产草量越高",
          "棘轮效应：牧民的消费习惯一旦提高就无法降低",
        ],
        correctIndex: 0,
        explanation:
          "诺奖得主奥斯特罗姆进一步发现：除了私有化或行政强管，当地社区通过清晰边界、共同议定配额与互相监督，同样能成功守护公地。",
        partnerFollowUp:
          "奥斯特罗姆总结的「自主治理公共池塘资源」有哪些让人眼前一亮的真实案例？",
      },
      {
        id: "zh-lemons-asymmetry",
        category: "信息经济学",
        prompt:
          "二手车市场里，卖家清楚车况底细而买家难以分辨好车与暗病车（「柠檬」），买家只肯出平均低价，结果好车车主纷纷惜售退出，市场里只剩差车。这是？",
        options: [
          "逆向选择（柠檬市场）：信息不对称导致劣质品驱逐优质品，市场信任萎缩",
          "道德风险：车主在买完车险之后开车变得比以前更粗心",
          "凡勃伦效应：商品价格定得越高，炫耀性需求反而越旺盛",
          "羊群效应：买家盲目跟随排在最前面的顾客做决定",
        ],
        correctIndex: 0,
        explanation:
          "事前信息不对称引发「逆向选择」，事后行为难监督引发「道德风险」。第三方检测认证与官方延保正是为了修复信息鸿沟而诞生的制度创新。",
        partnerFollowUp:
          "「逆向选择」和「道德风险」在保险或求职招聘市场里分别长什么样？帮我对比一下！",
      },
      {
        id: "zh-broken-window",
        category: "经济思辨",
        prompt:
          "顽童砸碎了面包店玻璃，围观者安慰店主：「别难过，修窗户让玻璃匠挣了 200 元，玻璃匠再去买鞋，这不拉动了经济增长吗？」经济学家巴斯夏如何反驳？",
        options: [
          "破窗谬误：只看见了修窗匠「看得见的收益」，却忽略了店主原本可用这 200 元去买新衣或添烤箱的「看不见的损失」",
          "应该鼓励每天砸碎更多窗户才能实现全社会充分就业",
          "玻璃匠挣到钱后一定会把钱藏在地窖里永不消费",
          "修补旧物的劳动在国民核算里属于负值",
        ],
        correctIndex: 0,
        explanation:
          "社会总财富并没有因为玻璃碎掉而增加，只是把原本用于创造新价值的支出被迫挪去弥补损毁。优秀的经济思维永远同时追问「看得见的」与「看不见的」。",
        partnerFollowUp:
          "巴斯夏《看得见的与看不见的》里还有哪些一针见血的日常经济学寓言？",
      },
      {
        id: "zh-marginal-utility",
        category: "微观经济",
        prompt:
          "为什么人类生存一刻也离不开的水极其便宜，而对维持生命毫无用处的钻石却昂贵得多（亚当·斯密「水与钻石悖论」）？",
        options: [
          "价格取决于「边际效用」而非总效用：水总量充沛，多一杯水的边际效用很低；钻石稀缺，多一颗的边际评价高",
          "因为开采一吨自来水的劳动耗时比开采一克拉钻石更长",
          "因为在沙漠绝境中，一克拉钻石依然比一桶水更有价值",
          "水的总使用价值其实远远低于钻石的总使用价值",
        ],
        correctIndex: 0,
        explanation:
          "一旦到了干渴荒漠，第一杯救命水的边际效用瞬间超越万金。「边际思维」提醒我们：做决策要看「再多加一单位」带来的增量变化。",
        partnerFollowUp:
          "备考复习时，怎么用「边际效用递减」决定把最后三天花在优势科目还是薄弱模块？",
      },
      {
        id: "zh-positive-externality",
        category: "公共经济",
        prompt:
          "养蜂人在果园旁边放蜂箱采蜜，蜜蜂顺便帮果树完成了授粉使果园增产，而果农并未为此付费。经济学把这种溢出效应称作？",
        options: [
          "正外部性：某项活动给第三方带来了未计入市场价格的额外收益",
          "负外部性：工厂排污把治理成本转嫁给下游居民",
          "自然垄断：单一管网供水比多家重复铺设管道更节省成本",
          "零和博弈：一方所得严格等于另一方所失",
        ],
        correctIndex: 0,
        explanation:
          "基础科研、公共图书馆、植树造林与疫苗接种都具有极强的正外部性；若完全只看短期私人回报往往供给不足，因此需要制度激励与契约互惠。",
        partnerFollowUp:
          "经济学家张五常当年实地调研华盛顿州果园与养蜂人，发现了怎样有趣的真实市场合约？",
      },
      {
        id: "zh-network-effect",
        category: "数字经济",
        prompt:
          "世界上第一部传真机如果只有一个人拥有，它几乎就是块废铁；但当拥有传真机的人从一万增至一百万，每台机器的实用价值便成倍跃升。这体现了？",
        options: [
          "网络效应：产品对单个用户的价值随着其他使用者数量的增加而显著提升",
          "长尾效应：冷门小众商品汇聚起来也能占据可观份额",
          "棘轮效应：技术标准一旦升级就永远不会降级",
          "吉芬商品：价格上涨时需求量反而反常增加的特殊必需品",
        ],
        correctIndex: 0,
        explanation:
          "语言文字、即时通讯、开源生态与学术引用规范都具备典型的网络效应——连接节点越多，整张网的协同价值呈超线性增长。",
        partnerFollowUp:
          "网络效应什么时候会反转成「拥挤负效应」？平台和社区通常怎么平衡？",
      },
      {
        id: "zh-path-dependence",
        category: "制度与技术史",
        prompt:
          "今天手机虚拟键盘早已没有老式机械打字机「相邻字锤高速连击易卡住」的物理烦恼，但全世界依然沿用当年的 QWERTY 键位布局。这最能说明？",
        options: [
          "路径依赖：早期历史条件锁定的标准，因庞大的肌肉记忆与转换成本而长期自我强化延续",
          "QWERTY 被数学严格证明是人类手指运动速度的唯一极限最优解",
          "现代操作系统在硬件底层无法支持任何其他字母排列",
          "国际法强制规定更改键位布局属于违法行为",
        ],
        correctIndex: 0,
        explanation:
          "历史不仅有惯性，还有生态配套（教程、习惯、设备兼容）；当全社会协调切换的成本高于新方案的边际提升，旧路径就会稳固留存。",
        partnerFollowUp:
          "个人学习习惯里如果形成了低效的「路径依赖」（比如只会反复划重点），怎样低阻力地切换新习惯？",
      },
      {
        id: "zh-price-discrimination",
        category: "市场机制",
        prompt:
          "同一趟航班或同一家剧院，往往对提前一个月预订的旅客、在校学生或工作日下午场给出显著折扣，而临行商务舱价格高昂。背后的核心逻辑是？",
        options: [
          "差异化定价：根据不同群体对时间灵活性与价格敏感度（需求弹性）的差异，兼顾上座率与收益",
          "航空公司周二下午飞行的燃油消耗只有周五的一半",
          "剧院纯粹随机摇号决定每个座位的票价",
          "提前买票的乘客体重普遍更轻",
        ],
        correctIndex: 0,
        explanation:
          "商务客时间紧、对价格不敏感；学生与闲暇客时间灵活、对价格敏感。分层定价既填满了原本空置的座位，也让预算有限的人得以出行看戏。",
        partnerFollowUp:
          "超市发优惠券（需要花心思收集裁剪）为什么也被经济学家视为一种聪明的自筛选定价？",
      },
      {
        id: "zh-free-rider",
        category: "集体行动",
        prompt:
          "海边高塔点亮灯塔，过往船只无论交没交灯塔维护费都能看到灯光避开暗礁，且多一艘船看灯也不会把光看暗。这类兼具「非排他性」与「非竞争性」的事物属于？",
        options: [
          "公共物品：因难以把未付费者排除在外，容易面临「搭便车」难题，常需公共筹资或捆绑机制供给",
          "俱乐部物品：像加密电视频道一样极易排除未付费者",
          "纯私人物品：像一碗面条一样你吃了别人就吃不到",
          "寻租资产：纯粹靠人为制造稀缺牌照获利",
        ],
        correctIndex: 0,
        explanation:
          "国防、城市防洪堤、开源基础库都具有公共物品属性；科斯还曾考证英国早期灯塔如何通过港口停泊费代收巧妙解决筹资问题。",
        partnerFollowUp:
          "小组合作写报告时常见的「有人搭便车摸鱼」，有哪些温和又有效的机制设计可以化解？",
      },
      {
        id: "zh-signaling-warranty",
        category: "博弈与信任",
        prompt:
          "一家名不见经传的新家电品牌如果只喊口号「我们质量绝对一流」，消费者往往将信将疑；但如果它敢签下「十年免费包修包换」契约，信任度便大增。为什么？",
        options: [
          "可信信号传递：劣质品若敢承诺十年包换会赔得倾家荡产，只有真正耐用的产品才付得起这笔「模仿成本」",
          "因为消费者从来不看产品价格只看保修卡字数",
          "十年后所有家电公司都会自动注销不存在",
          "广告法禁止任何老牌企业提供三年以上保修",
        ],
        correctIndex: 0,
        explanation:
          "博弈论中，「廉价空谈（Cheap Talk）」无法建立信任；只有当发信号的代价对造假者极高、对真实优质者可控时，信号才具备区分真伪的力量。",
        partnerFollowUp:
          "迈克尔·斯宾塞获得诺奖的「教育文凭信号模型」是怎么解释学历与职场筛选的？",
      },
    ],
    enQuestions: [
      {
        id: "en-opportunity-cost",
        category: "Microeconomics",
        prompt:
          "You attend a 'free' 3-hour seminar instead of taking a $60 tutoring shift or resting before an exam. What is the seminar's opportunity cost?",
        options: [
          "The value of the single best alternative use of those three hours that you gave up",
          "Strictly zero dollars because admission was free",
          "The sum of every possible activity in the city",
          "Only bus fare paid in cash",
        ],
        correctIndex: 0,
        explanation:
          "Zero price never means zero cost when scarce time or attention could have created value elsewhere.",
        partnerFollowUp:
          "How does opportunity-cost thinking help trim an overloaded reading list?",
      },
      {
        id: "en-comparative-advantage",
        category: "Trade & Teamwork",
        prompt:
          "A top surgeon types medical notes twice as fast as an assistant and performs surgery far better. Should the surgeon type all notes personally?",
        options: [
          "No: specializing where the surgeon's relative advantage is greatest raises total clinic care",
          "Yes: absolute advantage in every task means delegation always wastes time",
          "Only on alternate days chosen by coin flip",
          "Comparative advantage applies only to international shipping",
        ],
        correctIndex: 0,
        explanation:
          "Every hour the surgeon spends typing sacrifices high-value surgery; delegating lower-opportunity-cost work benefits everyone.",
        partnerFollowUp:
          "How should I apply comparative advantage when collaborating with an AI study partner?",
      },
      {
        id: "en-lemons-market",
        category: "Information Economics",
        prompt:
          "In Akerlof's 'Market for Lemons,' why do high-quality used cars vanish when buyers cannot tell good cars from defective ones?",
        options: [
          "Buyers offer only an average price, driving owners of great cars out and leaving mostly lemons (adverse selection)",
          "Drivers become careless after buying insurance (moral hazard)",
          "Luxury goods sell better at inflated prices (Veblen effect)",
          "Dealers collude to ban inspections",
        ],
        correctIndex: 0,
        explanation:
          "Hidden pre-sale quality gaps trigger adverse selection unless credible warranties or inspections bridge trust.",
        partnerFollowUp:
          "Contrast adverse selection vs. moral hazard with two crisp real-world examples.",
      },
      {
        id: "en-tragedy-commons",
        category: "Public Goods",
        prompt:
          "Why do open-access pastures or fisheries often suffer depletion without shared rules?",
        options: [
          "Each user captures 100% of the gain from adding one more unit while sharing the depletion cost across everyone",
          "Users refuse to harvest anything when access is free",
          "Natural resources never regenerate under any management",
          "Small communities can never enforce cooperative norms",
        ],
        correctIndex: 0,
        explanation:
          "Misaligned individual vs. collective incentives drive overuse unless community rules, quotas, or stewardship align them.",
        partnerFollowUp:
          "How did Elinor Ostrom show communities can govern commons without top-down privatization?",
      },
      {
        id: "en-broken-window",
        category: "Economic Fallacies",
        prompt:
          "Why did Bastiat call 'breaking windows boosts the economy by employing glaziers' a fallacy?",
        options: [
          "It counts the visible payment to the glazier while ignoring the unseen goods the shopkeeper would have bought instead",
          "Glaziers never spend the money they earn",
          "Glass manufacturing adds nothing to GDP",
          "Repairs always cost less than new goods",
        ],
        correctIndex: 0,
        explanation:
          "Destruction diverts wealth from new value creation to mere replacement—sound economics tracks unseen counterfactuals.",
        partnerFollowUp:
          "Where else does 'what is seen vs. what is unseen' clarify public policy debates?",
      },
      {
        id: "en-path-dependence",
        category: "Institutions & Tech",
        prompt:
          "Why does the 19th-century QWERTY keyboard layout persist on glass smartphones that have no mechanical typebars to jam?",
        options: [
          "Path dependence: shared muscle memory and coordination switching costs lock in early standards",
          "QWERTY is the only layout physically renderable on touchscreens",
          "International treaties forbid alternative virtual keyboards",
          "Every other layout slows typing by 90%",
        ],
        correctIndex: 0,
        explanation:
          "Once millions coordinate around a convention, switching costs keep historical designs alive long after the original constraint fades.",
        partnerFollowUp:
          "What study habits persist out of path dependence even when better active-recall methods exist?",
      },
    ],
  },
  {
    id: "art-philosophy",
    labelZh: "艺术哲思",
    labelEn: "Philosophy & Art",
    titleZh: "艺术审美 · 哲思叩问",
    titleEn: "Philosophy & Aesthetic Vision",
    subtitleZh: "在思想实验、东西方美学与视觉蒙太奇中拓宽审视世界的维度",
    subtitleEn: "Thought experiments, East-West aesthetics, and visual perception",
    zhQuestions: [
      {
        id: "zh-ship-theseus",
        category: "哲学思想实验",
        prompt:
          "古希腊传说中，忒修斯乘过的木船在雅典保存了数百年，腐朽的木板被一块块换成新木头，直到整艘船没有任何一块原始木料。哲学家追问「它还是原来那艘忒修斯之船吗」，核心是在探讨什么？",
        options: [
          "同一性与延续性之谜：决定一个事物「仍是它自己」的，究竟是物质材料还是结构、记忆与功能连续性",
          "古希腊造船工匠如何给松木做防腐桐油处理",
          "旧木头在二手木材市场上的折旧计价公式",
          "雅典海军舰队的年度维修预算分配",
        ],
        correctIndex: 0,
        explanation:
          "人体细胞也在不断新陈代谢更替，但「昨天的你」与「十年前的你」依然拥有连续的自我认同——追问边界能帮我们厘清概念的本质。",
        partnerFollowUp:
          "如果有人把换下来的旧木板全收集起来在隔壁重新拼成一艘船，两艘船谁更有资格叫「忒修斯之船」？",
      },
      {
        id: "zh-kuleshov-effect",
        category: "电影美学",
        prompt:
          "苏联导演库里肖夫做过一个经典实验：把同一段演员面无表情的特写镜头，分别剪辑在一碗热汤、一口棺材和玩耍孩童的镜头后面。观众纷纷夸赞演员分别演活了「饥饿、悲痛与慈爱」。这揭示了？",
        options: [
          "蒙太奇（库里肖夫效应）：电影的意义不仅在单个镜头内部，更在镜头与镜头的并置碰撞中由观众大脑共同生成",
          "这位演员在三次放映时偷偷微调了眉毛弧度",
          "黑白胶片的颗粒感会自动扭曲人脸嘴角方向",
          "电影配乐完全决定了观众能否看懂银幕画面",
        ],
        correctIndex: 0,
        explanation:
          "上下文本身就是意义的雕刻刀！不仅电影剪辑如此，文章段落的先后排布同样会彻底改变读者对同一句话的感受。",
        partnerFollowUp:
          "希区柯克后来是怎样用「库里肖夫效应」向记者生动解释纯电影剪辑魔力的？",
      },
      {
        id: "zh-cavalier-perspective",
        category: "中西艺术",
        prompt:
          "达·芬奇《最后的晚餐》采用严格的「焦点透视」（视线汇聚于一点），而张择端《清明上河图》长达五米却移步换景、处处皆可驻足平视。中国长卷画的这种空间法则被称为？",
        options: [
          "散点透视（游目骋怀）：视点随画卷徐徐展开而流动，呈现「可行、可望、可游、可居」的全景时空",
          "鱼眼畸变：模仿真人站在一处用超广角镜头一次拍完",
          "立体主义拆解：把同一个人的正脸和侧脸叠画在一起",
          "尚未发现近大远小现象，因此把远处船只画得比近处更大",
        ],
        correctIndex: 0,
        explanation:
          "焦点透视定格的是「某一秒站在固定窗前看到的光学切片」，散点透视记录的则是「漫步山水街巷一路走来的心眼综合体验」。",
        partnerFollowUp:
          "展阅《千里江山图》或《韩熙载夜宴图》时，「散点透视 + 时间流动」还藏着哪些巧思？",
      },
      {
        id: "zh-veil-ignorance",
        category: "伦理与正义",
        prompt:
          "哲学家罗尔斯提出「无知之幕」思想实验：假设在制定社会分配规则时，你暂时完全不知道自己揭开帷幕后会生在富家还是寒门、健康还是体弱、天赋异禀还是资质平平。这一设定的目的是？",
        options: [
          "剥离个人既得利益偏私，引导人们关注并兜底「最不利处境者」的基本尊严与机会公平",
          "鼓励人们放弃一切知识学习回到原始蒙昧状态",
          "证明所有人的收入数字在任何情况下都必须分毫不差",
          "主张抽签抓阄是决定一切社会分工的唯一方式",
        ],
        correctIndex: 0,
        explanation:
          "就像两人分蛋糕「一人切、另一人先挑」——当你不知道自己会拿到哪一块时，你切下去的那一刀才最接近公允。",
        partnerFollowUp:
          "除了切蛋糕，日常生活或团队规则设计里怎样巧用「无知之幕」思维化解分歧？",
      },
      {
        id: "zh-socratic-midwifery",
        category: "哲学方法",
        prompt:
          "苏格拉底从不自称「智者导师」，反而把自己的对话方式比作母亲的职业——「精神助产术（Maieutics）」。这一比喻最贴切的内涵是？",
        options: [
          "不把现成教条塞进学生脑中，而是通过层层追问帮对方自己察觉矛盾、分娩出原本潜藏的清晰认识",
          "主张一切自然科学知识都是婴儿出生前背诵好的，无需做任何观察实验",
          "只要不停反问对方就能在任何辩论赛里赢得奖杯",
          "哲学讨论必须严格限制在医院产房的安静环境里进行",
        ],
        correctIndex: 0,
        explanation:
          "别人喂到嘴边的结论最容易遗忘；被一句好问题「问住」、再亲手想通的那一刻，知识才真正长在自己的思维骨架上。",
        partnerFollowUp:
          "如果我想用「苏格拉底式自我提问」检验刚读完的一章教材，最核心的 3 个追问模板是什么？",
      },
      {
        id: "zh-negative-space",
        category: "东方美学",
        prompt:
          "南宋马远画《寒江独钓图》，整幅绢本绝大部分空无一物，只画一叶扁舟与老翁垂钓，观者却觉烟波浩渺、满幅皆水。这体现了中国书画哪条核心美学？",
        options: [
          "计白当黑（留白生境）：空白并非未完成的缺失，而是与笔墨互生、激发观者想象的有机意境空间",
          "南宋宫廷画院颜料紧缺，画师为节省青绿矿物颜料故意少画",
          "写实主义摄影构图：严格复制阴天江面看不见波纹的光学效果",
          "抽象表现主义：用泼洒留白抗议传统具象人物画",
        ],
        correctIndex: 0,
        explanation:
          "画满则气塞，留白则神驰。不画一笔水波，舟尾微漾与钓丝轻垂便已让整片空白化作了无垠寒江。",
        partnerFollowUp:
          "排版设计、PPT 留白以及音乐里的「休止符」，和《寒江独钓图》的计白当黑有什么相通之处？",
      },
      {
        id: "zh-plato-cave",
        category: "认识论",
        prompt:
          "柏拉图《理想国》中的「洞穴隐喻」描绘了一群自幼被锁在洞底的人，只能看见身后火光投在石壁上的木偶影子，并把影子当成世间唯一的真实。这个隐喻最想提醒我们？",
        options: [
          "警惕感官偏见与信息茧房：敢于转身走出舒适洞穴直面刺眼阳光，是理性求真的必经阵痛",
          "人类应该永久关闭所有电影院与皮影戏演出",
          "地洞里的温度比地面更恒定，更适合沉思冥想",
          "影子比实体更容易测量几何面积",
        ],
        correctIndex: 0,
        explanation:
          "刚走出洞穴看真太阳时眼睛会刺痛眩晕，因此许多人宁可退回熟悉的阴影里；求知不仅需要智力，更需要直面认知重塑的勇气。",
        partnerFollowUp:
          "在算法推荐的信息流时代，现代人的「数字洞穴石壁」有哪些新特征？",
      },
      {
        id: "zh-impressionism-light",
        category: "艺术史",
        prompt:
          "19 世纪莫奈等印象派画家毅然走出古典画室，对着同一座鲁昂大教堂或干草堆在清晨、正午、黄昏反复作画数十幅。哪项工业小发明直接帮他们实现了户外即时写生？",
        options: [
          "可密封锡管装油画颜料的发明：画家不必再守在画室现磨干粉调猪膀胱袋，得以背起画箱追逐瞬息光影",
          "彩色胶卷相机的普及让莫奈可以直接对着照片临摹",
          "电灯探照灯被搬进了麦田照亮夜晚的干草堆",
          "法国铁路局免费为印象派画家定制了玻璃画室专列",
        ],
        correctIndex: 0,
        explanation:
          "雷诺阿曾感叹：「没有锡管颜料，就不会有塞尚、莫奈和印象派。」不起眼的工具革新，常常是艺术观念破局的隐形支点。",
        partnerFollowUp:
          "为什么印象派刚展出《日出·印象》时被学院派嘲笑「像没画完的草稿」，后来却改变了整个现代艺术史？",
      },
      {
        id: "zh-kintsugi-wabisabi",
        category: "器物哲学",
        prompt:
          "东方传统「金缮（Kintsugi）」工艺在修补摔裂的青瓷茶碗时，并不试图把裂纹隐藏得看不见，而是以天然大漆黏合后敷上金粉，留下一道道金色闪电纹路。其背后的审美哲思是？",
        options: [
          "接纳无常与破碎：伤痕与修复本身也是器物生命史的一部分，坦然呈现反而生出独一无二的气韵",
          "黄金导热速度比陶瓷慢，能防止端茶碗时烫伤手指",
          "古代工匠找不到与原瓷器颜色接近的矿物釉料",
          "敷上金粉后瓷碗就能变成摔不碎的金属碗",
        ],
        correctIndex: 0,
        explanation:
          "不求虚假的「完好如初」，而重真实的「历劫重生」——在学习里，错题本上修正过的折痕恰恰也是我们认知的金色焊缝。",
        partnerFollowUp:
          "把「金缮」视角用在看待自己的错题本和走过的弯路上，挺治愈的！我们聊聊怎么做一个高价值错题志吧。",
      },
      {
        id: "zh-bauhaus-form",
        category: "现代设计",
        prompt:
          "20 世纪初包豪斯学派推动了现代建筑与日用设计革命，主张告别繁复雕花堆砌，倡导「形式追随功能」与几何简洁之美。其核心人文关怀在于？",
        options: [
          "让高品质、好用的设计走出少数贵族沙龙，借现代工艺普惠千家万户的日常生活",
          "把所有家具都刷成纯黑色并取消一切坐垫软包",
          "禁止设计师使用木材、布料等任何天然温暖材质",
          "只设计纪念碑而不设计台灯、水壶等日常器物",
        ],
        correctIndex: 0,
        explanation:
          "今天我们习以为常的极简台灯、钢管椅与清晰无衬线导视排版，背后都流淌着包豪斯「诚实对待材料、以人为本」的现代设计基因。",
        partnerFollowUp:
          "包豪斯的极简理念后来是如何一路深刻影响了博朗（迪特·拉姆斯）与现代数码产品界面设计的？",
      },
      {
        id: "zh-instrumental-value",
        category: "社会哲学",
        prompt:
          "社会学家马克斯·韦伯区分了「工具理性」（精确计算怎样用最高效手段达成给定目标）与「价值理性」（审视目标本身是否值得追求）。若只有工具理性膨胀而价值理性缺位，容易陷入什么困境？",
        options: [
          "手段极致精密高效，却在忙碌奔跑中迷失了方向与意义（沦为韦伯所说的「铁笼」）",
          "科技研发速度彻底停滞，回到纯手工农耕时代",
          "人们只谈理想口号而完全丧失执行任何具体计划的能力",
          "所有商业组织瞬间变成慈善基金会",
        ],
        correctIndex: 0,
        explanation:
          "把车开得更快是「工具理性」，抬头看清自己究竟想去哪儿是「价值理性」；两者兼备，效率才真正服务于人的丰盈。",
        partnerFollowUp:
          "在制定季度学习规划时，怎么平衡「执行效率（工具）」与「内在好奇心（价值）」？",
      },
      {
        id: "zh-aesthetic-distance",
        category: "审美心理",
        prompt:
          "美学家布洛举例：轮船在海上遭遇大雾，乘客若只惦记触礁危险与耽误行程，心里只有焦虑；若暂时抽离功利得失，静看乳白海雾如轻纱漫卷，却能生出惊心动魄的美感。这叫？",
        options: [
          "心理距离说：审美需要与对象保持恰当距离——太近则被实用利害淹没，太远则冷漠隔膜无从共鸣",
          "移情说：海雾本身具有悲喜情绪并传染给了船长",
          "模仿说：只有把海雾画在油画布上才算产生美感",
          "快感直觉：只要身体感到寒冷紧张就会自动产生美感",
        ],
        correctIndex: 0,
        explanation:
          "「不识庐山真面目」有时是因为贴在功利焦虑上太近；给自己留出半步审视距离，困局与日常都能显出别样风景。",
        partnerFollowUp:
          "看悲剧电影时我们明明知道是假的却依然流泪感动，用「心理距离说」怎么解释那个微妙的度？",
      },
    ],
    enQuestions: [
      {
        id: "en-ship-theseus",
        category: "Philosophy",
        prompt:
          "If every wooden plank of Theseus's ship is gradually replaced over centuries until no original timber remains, what core philosophical puzzle does this raise?",
        options: [
          "Identity over time: whether sameness rests on physical matter or continuous form, function, and history",
          "How ancient shipwrights priced replacement cedar planks",
          "Whether wooden hulls float better in salt water",
          "How Athens taxed maritime museum exhibits",
        ],
        correctIndex: 0,
        explanation:
          "Testing extreme cases forces us to clarify what criteria define identity across change.",
        partnerFollowUp:
          "If someone reassembles all the discarded old planks into a second ship, which one is Theseus's?",
      },
      {
        id: "en-kuleshov",
        category: "Visual Art & Film",
        prompt:
          "In the Kuleshov experiment, pairing the exact same neutral close-up of an actor's face with a bowl of soup vs. a child's coffin made viewers praise his 'hunger' and 'grief.' Why?",
        options: [
          "Montage: viewers actively construct emotional meaning from the juxtaposition between sequential shots",
          "The actor subtly reshot each take with different lighting",
          "Film grain distorted facial muscles differently each reel",
          "Orchestral music dictated every viewer's reaction",
        ],
        correctIndex: 0,
        explanation:
          "Context shapes perception—meaning emerges in the gap between two images or paragraphs.",
        partnerFollowUp:
          "How can I use juxtaposition like film montage when structuring an essay?",
      },
      {
        id: "en-veil-ignorance",
        category: "Ethics",
        prompt:
          "In John Rawls's 'Veil of Ignorance,' why are you asked to design society's rules without knowing what status, wealth, or talents you will have?",
        options: [
          "Stripping away self-serving bias nudges designers toward fair rules that protect the worst-off position",
          "To prove randomness is better than law",
          "To abolish all specialized professions",
          "Because historical facts are irrelevant to governance",
        ],
        correctIndex: 0,
        explanation:
          "Like 'one person cuts the cake, the other chooses first,' impartiality emerges when you might occupy any seat.",
        partnerFollowUp:
          "Where can 'veil of ignorance' thinking improve everyday team norms?",
      },
      {
        id: "en-socratic-method",
        category: "Epistemology",
        prompt:
          "Why did Socrates compare philosophical dialogue to 'midwifery' rather than lecturing?",
        options: [
          "Careful questioning helps learners uncover contradictions and give birth to genuine understanding themselves",
          "He believed empirical observation was useless",
          "Debates were aimed solely at humiliating opponents",
          "Definitions should never be tested against examples",
        ],
        correctIndex: 0,
        explanation:
          "Handed-down answers fade fast; insights you wrestle through via probing questions stick deeply.",
        partnerFollowUp:
          "Give me 3 Socratic questions I can ask myself after reading a dense chapter.",
      },
      {
        id: "en-negative-space",
        category: "Aesthetics",
        prompt:
          "In Song Dynasty ink landscapes like Ma Yuan's 'Angler on a Wintry River,' why is most of the silk left unpainted?",
        options: [
          "Active negative space: emptiness evokes vast mist and water through the viewer's imagination",
          "Court painters ran short of mineral pigments",
          "Unfinished sketches were accidentally mounted early",
          "Brushwork was forbidden below the horizon line",
        ],
        correctIndex: 0,
        explanation:
          "What is left unsaid or unpainted gives breath and vastness to every deliberate stroke.",
        partnerFollowUp:
          "How does negative space apply to slide design, typography, and musical rests?",
      },
      {
        id: "en-kintsugi",
        category: "Craft Philosophy",
        prompt:
          "What philosophical view underlies Kintsugi—repairing broken ceramics with lacquer dusted in gold rather than hiding the cracks?",
        options: [
          "Honoring fragility and repair as part of an object's lived history rather than disguising imperfection",
          "Gold conducts heat slower than porcelain",
          "Translucent glazes had not yet been discovered",
          "Gold-dusted bowls become unbreakable metal",
        ],
        correctIndex: 0,
        explanation:
          "Visible mend lines turn a fracture into a story of resilience—much like mistakes refined in a study notebook.",
        partnerFollowUp:
          "How can treating mistakes like Kintsugi seams change how I review wrong answers?",
      },
    ],
  },
];

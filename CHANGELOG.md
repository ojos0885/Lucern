# Changelog

All notable milestones and releases for **Lucern · 澄灯** are documented in this file.

---

## [v1.4.13] — 2027-01-01

### 6 路专项续校大收口：阅读拆题与框选全链路修复、符号判分与桌面后端韧性再升级、全站无障碍补齐及课程包 `v1.2.16`
- **阅读器拆题与分步脚手架全链路修复**：修复 PDF 阅读器内触发「拆题」时停留在快问视图导致拆题卡片被折叠隐藏的问题，自动切入「深度推演」并理顺伴读区滚动归属；修复 PDF 框选模式（`Alt+拖拽`）与底层文字层选中冲突并补齐页边距起笔容错；将 20 条原始 ASCII/截断的错因标签升级为规范行内 KaTeX 渲染，并将交互图示调整至作答选项下方减少做题焦点干扰。
- **SymPy 符号判分、考研计算 300 关与测量/几何引擎深度加固（57 项修复）**：强化物理/化学带单位幂次与词头换算、显式方程定义域与有效数字边界、矩阵非交换乘积/共轭转置/步进定义与多项式计算预算控制、无专用 checker 下的显式区间与不等式集合判分及几何求解器输入隔离，补齐公开接口 5 题会话回放与随机对抗模糊测试。
- **拆题判分边界、微课推导与白板计时器对抗精修（10 项修复）**：严格区分货币价格与数学公式定界符、拦截残缺数学定界符及以不等号/排除条件冒充求解值，并保证等式型步骤剥离公共左端后同步匹配自定义干扰项错因码；微课导数/驻点与多分支采样严格要求实数内点且不跨越间断点，修复白板快检倒计时数字与答案相同时被误脱敏的问题。
- **Windows 桌面壳、后端流式断连与资源回收韧性再升级（32 项修复）**：打通缓冲 HTTP 流与工作进程管道的客户端取消信号透传，修复代理工具重试取消、SQLite 连接池目录中断句柄关闭及缺失桌面字节码缓存时的冗余 ZIP 扫描，加固回退页启动器排空与停机切换竞态防护；桌面端单测扩展至 **665 项全绿**。
- **全站键盘无障碍与阅读器交互精修（14 项修复）**：系统补齐阅读器、资料库、笔记、对话搜索/重命名、练习/复习作答、白板、设置行控件及互动实验室切线滑块的可见标签与当前值语义名称；修复 PDF 高亮态 `Escape` 退出键与切换教材后的初始视口上报保持，全仓保持 ESLint `0 errors / 0 warnings`。
- **K12 数学、化学与高中生物图谱持续深校（139 项提交，配套课程包 `atlas-packs-v1.2.16`）**：初高中数学（`j_math` 448 KC + `h_math` 454 KC）完成 62 项斜投影/立体截面/指数与多教材版本目录精校并外置双语实验配置 `kit_en.json`；初高中化学（`j_chem` 272 KC + `h_chem` 424 KC）与高中生物（`h_bio` 379 KC）完成 77 项科学模型边界、化学数值错因路由及遗传/稳态推理提示校准，同步刷新全部 10 科离线包与 `asset_sync_manifest.json` Merkle 校验。

## [v1.4.12] — 2026-12-30

### 6 路专项深度打磨大收口：阅读/精通瘦身 31%–42%、桌面/后端韧性翻倍、SymPy/Calc300 与 K12 数化生全面精校（课程包 `v1.2.15`）
- **前端包体大幅瘦身、ESLint 168 条警告清零与无障碍加固**：按需懒加载公式渲染、已存练习卡、实验伴学面板与全局阅读弹窗，并拆出轻量 `latex-compact.ts` 消除跨页冗余打包，将阅读页生产 JS 由 `1203KB` 骤降至 **`824KB`（-31.5%）**、精通课由 `911KB` 降至 **`530KB`（-41.8%）**；真实清零全部 **168 条 ESLint 警告**（`0 errors / 0 warnings`），补齐强制高对比度焦点框、原生链接导航、空图安全跳过与锚定弹窗焦点回收。
- **Windows 桌面壳与后端异常韧性全面加固（+218 项桌面单测与 18 套后端断连测试）**：系统排查并修复全量 WebSocket / SSE 流式端点的客户端断连与停机清理；加固研究窗口 OOM 后陈旧重试取消、原主帧绑定、原生子窗体销毁 IPC 解绑、休眠/唤醒与 SQLite 连接池/升级暂存区断电恢复；桌面单测由 387 项跃升至 **605 项全绿**。
- **拆题引导、定制白板与数学公式清洗对抗加固（46 项修复）**：增强无花括号分式/根式、JSON 误转义控制字符、嵌套参数与半开区间逗号、幂后二元符号与离子电荷区分、中英混排微分保护及朗读/字幕数值脱敏，杜绝白板苏格拉底停顿与等价分数/百分比提前泄底。
- **考研计算 300 关（Calc300）与 SymPy 符号判分引擎模糊测试强化（82 项修复）**：全量随机种子排查奇点与退化参数，修复含绝对值分段积分断点、偏移极点定位、无序根与命名解坐标区分、显式变量区间、收敛/无穷标签及特征值/概率高精度容错，沉淀 60+ 套正反对照单测。
- **K12 数学、化学与高中生物图谱深度校准（配套课程包 `atlas-packs-v1.2.15`）**：初中数学（`j_math` 448 KC）与高中数学（`h_math` 454 KC）完成 52 项精校（根式符号/缩放、指数换元漏根、扇形单位与面积上界、折线有向转角等）；初高中化学（`j_chem` 272 KC + `h_chem` 424 KC）与高中生物（`h_bio` 379 KC）完成 37 项科学严谨性校准（燃烧产物、呼吸链与糖酵解定位、端粒因果区分、有效数字保留与溶剂对照），并将三科互动实验英文文案外置至 `kit_en.json`，同步更新全部 10 科离线包与 Merkle 清单。

## [v1.4.11] — 2026-12-29

### 全景实测 P1/P2 全项收口、桌面冷启内存保护加固及课程包 `v1.2.14` 深度校准
- **白板快检、公式解析与实验台稳定性彻底收口**：消除定制白板第 4 幕快检 4 次重复提交与并发竞态；修复 `dfrac13` 等无花括号分数与 `<details>` 折叠标签在对话流式与复习场景中的残留漏译；修正互动实验室 Pyodide 引擎冷启动 `cachedReadyPromise` 并发复用与释放内存后 `CRITICAL` 状态锁定；修复精通路径 WebSocket 断连后的服务端资源清理；Bayes 概率交互实验对齐课程真实筛查人数与重置状态，并支持窄屏侧栏自动折叠要点说明与上下堆叠面板不越界。
- **Windows 桌面冷启首帧、SQLite 预检与工作集保活加固**：修复首启引导期间取消首屏排队读取与启动状态抖动；在仅宿主机内存承压时主动保留 Windows API 工作集避免误触异常回收；强化存储预检守卫与阅读器伴读定位、键盘切换与页面同步体验，全面收口 `v1.4.10` 全景实机测试 6 项 P1 与 6 项 P2 改进项。
- **大学数学三科 59 项精校（课程包 `v1.2.14`）**：高等数学（`u_calc`）、线性代数（`u_linalg`）与概率论与数理统计（`u_prob`）全面完成 33 单元深度校准——消除数学等价干扰项、对齐错因诊断与具体误算结果、统一变量记号与费曼卡片条件、扩展 34 题三步精细脚手架、将线代与概率互动实验英文文案独立抽离至 `kit_en.json` 并改进 DOM 状态快照重置，同步保留已安装 `1.2.13` 课程包只读热修兼容层。
- **初高中物理 40 项精校与模拟电路故障交互（课程包 `v1.2.14`）**：初中物理（`j_phys`）与高中物理（`h_phys`）全面核校 25 单元学习标题、窄版教材章节引用、必选单位换算、跨学科前置关联、电学四类模拟故障交互与暗色模式 SVG 文本对比度，同步更新全部 10 科离线包、辅导树与 Merkle 校验清单。

## [v1.4.10] — 2026-12-28

### Windows 首启首帧与 MSIX 升级根治、全景审计 P1 核心缺陷收口及课程包 `v1.2.13` 深度校准
- **彻底根治 Windows 首启 `No usable desktop frame during first paint` 与 MSIX 误回滚隔离**：将 `prepareDesktopPage` 生命周期与后端启动信号绑定（消除 15 秒硬超时提前放跑 `ECONNREFUSED`），并为 `handoffDesktopPage` 增加中止/脏页检测与强制重载机制（禁用同路由短路复用）；为 `afterDesktopContentPaint` 补齐 Windows 透明/遮挡子视图挂起 `rAF` 时的像素帧兜底校验并修正 `main.dt-app-main` 选择器；扩展桌面端 `useModules` 启动容错退避与 `online` 自动恢复；修复 MSIX 分层升级提交时正确覆盖旧回滚事务记录；重建 `router_index.json` 并将 `build_router_index.py --check` 写死进 `build-runtime.mjs` 与 `desktop-release.yml` 发版前置门禁，彻底杜绝过期路由索引带入正式版。
- **互动实验室、记忆账本、剪藏与白板防剧透体验全面收口**：严格隔离互动实验室 Python/SymPy 引擎冷启动下载计时与代码执行计时（消除冷拉取误触 15 秒执行超时），释放内存后主动重检内存水位以解锁 `CRITICAL`；`/memory` 偏好与档案账本剥离原始内部脚注锚点 `[^m_...]` 并保持编辑后源 ID 绑定；对话收藏夹自动将完整数学表达式清洗为可读标题并补齐保存回执；定制白板第 4 幕快检在批改前向板书、播报与离线导出隐藏同题推导与答案，同时将公式「解剖」按钮并入图表操作行消除与导出按钮重叠、增强长字幕独立滚动与单侧极限/导数前提校验。
- **阅读器、助教流式引导与孤立备份修复**：阅读器拆题与位置标签对齐实际页面/章节并支持限定范围内的全文检索跳转；流式提示与文档追问全程保留目标表达式且单次聚焦一步操作，修复转义换行后的显示指数与失败轮次重试态；修复独立打包 Python 环境下便携备份入口加载及对话文档导入按钮进度反馈。
- **大学数学三科与初高中物理课程图谱再校准（课程包 `v1.2.13`）**：高等数学（`u_calc`）、线性代数（`u_linalg`）与概率论（`u_prob`）全面校对边界/端点检验、有向通量与中值诊断、乘积歧义消除、迁移脚手架区分，并将高数互动实验英文文案独立抽离至 `kit_en.json`；初高中物理（`j_phys` + `h_phys`）持续精校实验测量、沸腾温差、读图分步判断、光电/交流电/电磁/热力学临界条件与 7 类经典错因追问路径，同步更新全量离线包与 Merkle 清单。

## [v1.4.9] — 2026-12-28

### 全景实测 P0/P1/P2 全面收口、白板/阅读/实验台交互打磨及课程包 `v1.2.12` 深度校准
- **后端首启、运行状态与阅读朗读稳定性修复**：补全 `practice_transfer_challenges` 建表缺列并兼容旧库迁移前直接查询 `today-queue`，消除首次初始化工作区 HTTP 500；单进程内存协调模式下的 `/settings/status` 正确区分为正常健康态，消除桌面端恒定误报「对话运行时 降级」；修复 PDF 阅读器「朗读本页」超时/无可用音色/切页时的状态卡死问题，并补齐服务端响应与浏览器语音清晰回退提示。
- **白板讲题、精通学习与 `1280×800` 窄屏全面治理**：`/chat` 白板弹窗改为公式安全标题截断、保留多行块级公式并将「课后巩固」后置至最后一幕且剥离对话元指令，彻底消除画布被压扁裁切；精通课白板悬浮控制胶囊与底部字幕保留独立安全区且窄屏下自动互斥折叠侧栏/助教抽屉；自动会话标题按当前激活章节更新（前置章节名并规范公式展示），修复大纲吸底复习栏遮挡 M0 末项及底部输入框裁切；对话消息新增单条回复收藏至「灵感剪藏」且修复笔记详情页侧栏「搜索」与 `/search` 路由。
- **PDF 阅读器、实验台与设置页细节精修**：深色模式下 PDF「纸墨模式：跟随主题」启用自适应暗墨主题并补齐未绘页暗色底色；修复底部导读完成横幅遮挡正文、右侧伴读页码同步、`更多` 菜单超屏滚动、`Ctrl+F` 层级遮挡、`ResizeObserver` 抖动与「关联知识点」按教材自动推断学科；修复互动实验室草稿恢复后的预设标签错位及公式参数映射；修整「选择学习起点」按钮独立 loading 态、设置页文案/加载占位、单 `<main>` 地标与复习 Tab 同步变色，同步优化桌面壳依赖去重与冷加载体验。
- **大学数学三科与初高中物理课程图谱持续精校（课程包 `v1.2.12`）**：全面校准概率论与数理统计（`u_prob`）11 单元课程、可视化互动实验、诊断评估及 85 处新增分步离线辅导树；高等数学（`u_calc`）与线性代数（`u_linalg`）收口渐进提示与终态设问并强化微积分极限起手式防剧透护栏；初高中物理（`j_phys` + `h_phys`）25 单元系统精校单位、有效数字、控制变量、错因选项与表头示例数值对齐。

## [v1.4.8] — 2026-12-27

### 桌面端后端自愈稳定性加固、高数拆题与阅读框选全链路修复及课程包 `v1.2.11` 再校准
- **桌面端后端自愈序列化与瞬时内存压力防护**：消除健康探针触发重启时 `_monitorServices` 与 `_watchChild` 的双重恢复竞态；将后端熔断退避放宽至 `[2s, 5s, 12s]` 与连续 3 次快速退出阈值以跨过 Windows 瞬时虚拟内存峰值，新增托盘/前台切回冷却自动重试恢复；后端自愈经所有权校验后自动续接托管 Vault KEK 解锁并补全带时间戳、阶段与退出码的安全诊断日志；`host-metrics` 定时器增加防重入与休眠/锁屏暂停守卫，后端 `desktop_maintenance` 静默吸收 `ClientDisconnect`（HTTP 499）消除 500 刷屏。
- **高数拆题、阅读框选与助教连续性全面修通**：学习会话首次发问改用无重建 URL 更新，彻底修复分步脚手架卡片重置与底部助教流式回复卡死问题，同步修复展开侧栏时的面包屑重叠与课程/步骤可读性；内置高数体验样书 PDF 原地修复受损页面并恢复 `Alt+拖拽` 框选与上传/资料库/选区多入口拆题；修复 `today-queue` 迁移期缺列 500、分步错因诊断与一题多解串题、`/chat` 首轮起手式+易错点+追问保护、公式直点解剖与白板首点懒加载保活；课程页顶栏直出考前急救单、教材版本与数一/二/三切换，修复急救单公式与打印裁剪，并为计算 300 关补齐选区感知数学符号栏与 `\pi` 判分。
- **初高中物理与大学高数/线代课程图谱深度校准（课程包 `v1.2.11`）**：全面校准高中物理 13 单元与初中物理 12 单元的物理模型、迁移题、Boss 关阈值/选项去重与非剧透苏格拉底追问树；高等数学（`u_calc`）与线性代数（`u_linalg`）独立考研真题补齐隐含条件并分散参数分布；同步修复电表外接/内接接线视图与实验台切线显示精度、白板首次播报音色绑定及旧版示范步兼容。

## [v1.4.7] — 2026-12-27

### 微软商店 MSIX 启动 `EXDEV` 根治、课程包 `v1.2.10` 校准与多端体验加固
- **彻底修复微软商店版首次启动 `EXDEV` 跨设备目录重命名失败**：为桌面端统一引入 MSIX 安全的 `moveDirectory` 迁移机制（优先尝试 Windows 瞬时锁重试原子重命名 → `EXDEV` 时解析原生 NTFS 物理路径直迁 → 仍跨设备则自动回退为“最后写入 `installed.json` 完成标记”的崩溃安全复制兜底，并在重试时自动清理未封口残余目录），同步加固 `bundles.mjs`、`backup-maintenance.mjs` 与 `upgrade-rollback.mjs`；修正启动失败弹窗文案，不再将本地文件/权限异常误导为“防火墙拦截”。
- **课程包版本自对齐与初物/高数/线代继续精校（课程包 `v1.2.10`）**：`pack_manager.py`、`pack_manifest.py` 与构建脚本统一读取内置 `atlas_catalog.json` 作为默认回退版本，避免旧版本残留；初中物理（`j_phys`）12 单元全面核校已知条件、替代模型、反馈文案与可达参数（含 Boss 关、追问树与 Python 3.11 模板语法兼容），高等数学（`u_calc`）与线性代数（`u_linalg`）同步对齐批改提示词与修订后的双路线分步提示。
- **阅读续读、视频合集、本地语音侧车与安装向导打磨**：样本教材恢复上次阅读页码时不再覆盖引证定位；视频合集刷新在时间戳重合时仍可靠重试；Whisper 语音侧车确立单一临时 WAV 清理归属并重试 Windows 瞬时读取锁；优化 Windows 独立安装向导的示例教学与云端模型隐私说明，补全全部数学 Markdown 渲染器的转义价格符号覆盖。

## [v1.4.6] — 2026-12-26

### 物理与高数/线代课程图谱深度校准（课程包 v1.2.9）及全端交互与稳定性加固
- **初高中物理双学段全链路校准（`j_phys` + `h_phys`）**：系统修订初中物理 12 单元与高中物理 13 单元的诊断题库、物理干扰项、概念错因、白板微图与互动实验模板，补强高中物理专属函数/对比/矢量微图及分支因果树，对齐人教版、沪科版与鲁科版教材视图。
- **大学数学两科深度校准（`u_calc` 高等数学 + `u_linalg` 线性代数）**：线性代数 10 个单元、题库、三大教材视图（同济七版、Strang 五版、考研线代）、交互实验与 7 类离线辅导包全面校准并接入通用错因体系；高等数学进一步拆清考研题型的中间步骤与终态设问并丰富参数情形覆盖。课程包同步升级并固定至 `atlas-packs-v1.2.9`（概率论 `u_prob` 保持现有稳定版本，将在后续版本专项校准）。
- **公式流式渲染、阅读溯源与实验台精磨**：修复转义美元符（`\$`）误触发数学解析的问题，流式回复期间暂缓渲染未闭合行内公式以消除闪烁与断式；阅读台支持追问锚定已验证前序页码与内链证据、选中页可见同时保持侧栏大纲固定，大纲复习卡保留章节主题与可核验摘录；实验台明确区分原始示例与实时滑块结果，完善 RLC 电路、sinc 边界与 Python 控制台输出处理。
- **辅导连续性、复习状态与 Windows 桌面稳定性**：保护学习者已提交单位与原文引证，将单次提示聚焦到一步操作；区分未学卡片、错题记录与实测回忆状态并完善评级撤销回执；修复 Windows 文件锁首字节 I/O 竞态、SQLite 连接池析构、独立数学沙箱字节码隔离与本地语音侧车关闭时的临时文件释放，改善 Windows 缩放可见性、模型商恢复引导与任务实时日志顺序。

## [v1.4.5] — 2026-12-25

### 外部实测前阻断项清零：商店更新闭环、首启无死胡同与纯文本 PDF 智能目录
- **Microsoft Store 更新体验闭环与上游致谢修正**：商店分发版在「设置 → 关于与更新」自动隐藏 GitHub 源码同步/一键安装误导文案，新增受信任 IPC 按钮直达 Microsoft Store「下载与更新」（`ms-windows-store://downloadsandupdates`）；侧栏版本指示灯在商店托管模式下抑制误报红点；修正中英文开源致谢文案为 `HKUDS/DeepTutor`。
- **首次启动与模型配置零死胡同**：本地引擎引导在模型包未下载前将「下载模型包」设为唯一主操作并禁用提前启动，消除必发 `pack_not_installed` 报错；云端密钥粘贴验证后不再强行自动跳出，允许用户从实时拉取的模型列表自由选型再确认进入，同时去重本机 Ollama 重复绿条；对齐 3 份零配置样本微课预览引导文案并收敛预览高度，让互动卡与「进入阅读器继续」按钮首屏可见。
- **空模型商快启引导与 429/402 自愈动作**：模型与服务商空状态不再只显示「尚未选择」，直接展示 5 张主流服务商快启卡（DeepSeek、硅基流动、通义千问 DashScope、OpenRouter、Ollama），一键进入预选配置；对话错误自愈条新增 HTTP 429 限流 / 402 余额不足识别，提供重试与 Next `<Link>` 切换备用模型直达入口。
- **纯文本 PDF 智能目录免视觉模型提取**：针对无内嵌书签的数字文本型 PDF（即便含数学公式标记），智能目录识别优先从文本层确定性提取章节/小节树（`toc_source="parse_cache"`），无需配置视觉模型即可完成目录结构化，同时保留扫描版 PDF 的 `vision_required` 守卫。
- **设置交互与细节微调**：修复命令面板（`Ctrl+K`）在设置页中按 `Escape` 未关闭问题并统一六栏模块详情标注；修复早期点击深色模式可能被忽略的问题并缩短过渡时长；修复互动实验台 `+ 添加单元` 按钮在 `1280×800` 下折行与副标题溢出，补齐知识维基教材总览页 `① 教材章节目录` 序号衔接。

## [v1.4.4] — 2026-12-25

### 智能目录即时刷新、互动实验室重构与全站体验精磨
- **扫描版教材智能目录即时刷新**：修复导入教材后执行「AI 智能识别目录」提示成功却需退出重进才显示目录的问题；识别完成后自动无刷新同步最新章节树并直达导航栏，并保留原阅读位置与分栏状态。
- **互动实验室三模式视觉重构与微交互打磨**：升级数学实验台、物理与实验及 Python / SymPy 三大模式的暖纸双栏工作台布局，统一单行底线预设标签与右侧参数监测轨；新增画布滚轮以鼠标为锚点平滑缩放与平移重置、参数自动演示开关、切点坐标胶囊与主题语义色对齐，同步修复切线函数索引、平移后切点范围、单位公式渲染与参数重置状态。
- **核心操作安全防误触与阅读/复习体验升级**：快问钻取清空、批注删除及资料删除升级为两步防误触确认，个人知识笔记支持跨页自动保留未保存草稿与 `Ctrl+S` 快捷保存；复习底栏打通原子撤销上一题、真实本轮错题计数与延后回队；阅读台支持页码失焦智能跳转（含罗马页码）、伴读流式自动跟随不抢夺向上翻阅、暗色模式 OCR 语义色与全站模型配置一键启用推荐模型。
- **全站导航命名统一、首页续学与核心页降噪**：统一左侧导航、命令面板与页头六栏命名，消除折叠页头幽灵分割线与 68px 收起轨道截断，设置页全面接入 `Ctrl+K` 命令面板并受未保存改动守卫保护；首页升级续学入口与底栏拖柄留白，课程、复习、资料库、笔记与设置页按需渐进展开次要工具并清零工程腔文案。

## [v1.4.3] — 2026-12-24

### Microsoft Store MSIX 升级启动与沙箱路径兼容性热修
- **修复商店版跨版本升级无法启动（`Unexpected upgrade snapshot identity`）**：统一 Windows 桌面端 `targetKey()` 路径规范化逻辑，对无符号链接的常规路径始终经由 `realpathSync.native()`（`GetFinalPathNameByHandleW`）解析，使微软商店 MSIX AppContainer 虚拟路径（`%LOCALAPPDATA%\Lucern`）与 Python 升级快照返回的物理重定向路径（`Packages\Lucern.Lucern_*\LocalCache\Local\Lucern`）完全一致，同时保留严格的符号链接/目录联接防护。
- **同步补齐商店版 4 处同源路径校验**：修复升级快照 pin 保护比对、手动备份导出捕获目录校验（`backup-host.mjs`）、安全模式 SQLite 自愈隔离目录与回写确认（`main.mjs` + `sqlite_preflight.py`），以及工作区文件安全守卫（`workspace-file-guard.mjs`）在 MSIX VFS 下的路径对齐，彻底消除商店版升级、备份导出与打开本地文件的误拦截。
- **完整继承 `v1.4.2` 全站改版**：包含书桌式极简首启与审美降噪、Chat 讲人话与人文关怀升级、研读溯源与课程包 `1.2.8`、Solid LZMA2 瘦身与续传更新。

## [v1.4.2] — 2026-12-23

### 全站极简书桌审美重塑与文案排毒
- **首启书桌化与全站降噪**：首启引导收敛为克制的书桌式双入口（拖入 PDF/真题或零配置先玩 1 份样本微课），左侧主导航统一收口为唯一六栏，精通详情页由 7 层压缩为 2 层焦点，去除冗余嵌套卡片与装饰性标签。
- **深色模式零撕裂与全站文案排毒**：修复暗色主题切换闪白与对比度失衡，优化小澄鸮伴学防遮挡、长公式折行与命令面板键盘焦点；全站清洗 396 条工程腔/内部术语并清零原生浏览器 `window.confirm` 弹窗，同步内置离线可变字体包。

### Chat 极致讲人话、人文关怀与研读体验升级
- **首轮情绪与尊严优先闸门**：对话讲解在学习者卡壳或挫败时优先安抚与直觉拆解，强化生活化类比讲人话；精准识别「只检查这一步」「先别出题」及指定回复语言等意图，清零内部 SOP 模板腔与裸 HTML 泄露，校准同伴（`peer`）人设层级并避免简单算术滥调代码执行器；首次生成、重新生成与历史恢复共用答案折叠规则，保留家长严格引导设置。
- **研读溯源、白板与课程包 1.2.8**：研读支持按页追问并回溯原文，区分材料数据与条件估算，重试保留原资料与阅读位置；课程包升级至 `1.2.8`（零基础入口与摸底测验分开呈现，已安装课程优先走本地目录）；白板按讲解动态显示公式卡并支持收起实验区；改进微积分分步提示、错因反馈与中英文排版，修正部分理科图示、题干与评分依据。

### Windows 安装包瘦身 42.4%、续传更新与稳定性加固
- **Solid LZMA2 极致瘦身与签名差分续传**：精简桌面打包内容并升级 Solid LZMA2 安装包与分段断点续传，实测 Windows `Setup.exe` 体积由 `350.6 MiB` 降至 `202.0 MiB`（瘦身 **42.4%**），核心运行时降至 `145.7 MiB`（-27.4%）；增量更新严格校验基包与目标签名并在不满足时自动回退完整包（从 `1.4.1` 升级桌面壳请使用完整安装包）。
- **冷启动并发与桌面交互修复**：修复首次启动后台迁移锁竞争导致的偶发工作区繁忙 404，改进冷启动模型选择、断线重连与窗口缩放体验。本次同步发布 Windows x64 安装包、便携 ZIP 及 Microsoft Store MSIX（macOS 因暂未配置签名与公证本次跳过）。

## [v1.4.1] — 2026-12-19

### 扫描版 PDF 教材阅读与知识库核心修复
- **彻底修复扫描版教材「向量不匹配 / 需重建索引」误报**：为按需多模态直读（Document-IR / PageIndex）构建的扫描版知识库隔离纯向量库校验逻辑，不再因嵌入模型切换或未配置 Embedding 密钥误标异常；既有受影响的旧知识库在启动加载时自动自愈，同步在资料库列表与阅读台展示清晰的「视觉检索就绪」状态标识。
- **扫描版教材智能目录提取（Smart TOC）一键落地**：为无内嵌书签的扫描版教材打通 `POST /api/reading/books/{book_id}/smart-toc`（兼容 `unified_book` 摘要字段与多模态视觉目录提取），在阅读台左侧源导航栏与资料库提供清晰的「AI 视觉提取目录」引导与进度反馈，告别“找不到章节目录”的死胡同。

### 微软商店 MSIX 提速、64 KiB 块级差分更新与全渠道瘦身
- **激活微软商店 64 KiB 块级差分更新**：将商店 MSIX 内置运行时从单体版本化 `.tar.gz` 重构为固定命名的确定性分层流 `runtime-base.dat`（Python 基础依赖）与 `app-payload.dat`（核心代码与前端，按稳定度分桶），交由 `makeappx.exe` 执行原生 64 KiB 块级压缩并保持 Ed25519 签名校验。后续小版本经微软商店更新时，实际增量下载体积实测从 `~384 MiB` 骤降至 `~15.25 MiB`（节省 **95%+**）。
- **首装包全面瘦身（-17.1%）与运行时精简**：微软商店版复用 Electron 内置 Node 运行时（`ELECTRON_RUN_AS_NODE=1`）省去冗余 `node.exe`；全渠道清理零引用 `litellm` 冗余桥接/Swagger 资产与非运行时文档图片，并优化 `_desktop_startup.zip` 确定性字节码排布，实测 MSIX 首装体积由 `384.06 MiB` 降至 `318.33 MiB`。
- **官网国内高速下载兜底提示**：在 `lucern.cc` 微软商店下载入口旁新增国内高速直链（Cloudflare R2）兜底提示，微软商店访问受限或偏慢时可一键切换官方高速安装包。

---

## [v1.4.0] — 2026-12-18

### 动态演示引擎、纸感白板与三阶离线导出（Boost #7A）
- **Motion Scene DSL v2 与 OpenMAIC 五维质检**：新增 2D 自动避碰动态板书编译与五维确定性教学质检引擎（`POST /api/whiteboard/motion-compile`、`POST /api/whiteboard/rubric-score`），支持词级卡拉 OK 高亮、镜头关键帧、SVG 描边显现与公式符号双向联动。
- **暖纸三质感画布、防误触胶囊与一键遮答案**：白板与通用精讲剧场新增「暖羊皮纸 / 细方格本 / 护眼深蓝灰网格」纸面切换、画布内悬浮控制胶囊（缩放重置、居中、`Space+拖拽` 平移与防误触锁定），以及「一键遮答案」主动回忆自测层（同步覆盖公式解剖卡释义、高频易错陷阱与自测反馈）。
- **零联网三阶离线交互导出**：新增 `POST /api/whiteboard/export-offline-html` 与三阶导出器，支持将互动白板课一键导出为严格 CSP 加固、零外部 CDN 依赖、自带暖纸底纹与答案遮罩开关的单文件离线 HTML 课件（内置 SVG DOM 净化与零内部 ID 泄露防护）。

### 本地时光机零丢稿、桌面差分更新与 12 科扩科基座（Boost #7B）
- **本地 SQLite 时光机（自动守护最近 7 份快照）**：新增在线热备份滚动快照引擎（`POST /api/settings/backup/time-machine/{snapshot,restore}`），写作与刷题零锁表；每次一键恢复前强制先打 `pre-restore` 应急快照并做 SHA-256 与 `PRAGMA integrity_check` 双重校验，设置页「隐私与数据备份」直观展示守护状态与一键回滚。
- **桌面端轻量差分更新引擎**：新增 SHA-256 分块增量补丁引擎与符号链接逃逸防护（`stageDeltaRuntimeUpdate`），大幅压缩后续桌面小版本升级下载体积并复用既有租约事务安全回滚。
- **学术链接一键解析、图文证据卡与 12 科国标雷达**：新增支持 arXiv / DOI / PubMed / Wikipedia 的零 SSRF 学术链接解析接口（`POST /api/scholar/resolve`）、错题导出 A4 重做卷空白草稿区预设；扩展挂接初中生物（`j_bio`）与离散数学（`u_discrete`）图谱元数据，全库 12 科 4,064 知识点通过国标覆盖与图谱健康雷达零孤立/零环检。

### 心流复习体验、零剧透微轮引导与平静省币护航（Boost #7C）
- **断更零羞耻积压重启与信纸风学习回执**：复习工作台新增 0-API 积压评估与温和重启计划（`POST /api/study-flow/backlog-recovery/{evaluate,plan}`），严格锁死 FSRS-6 记忆稳定性参数不被清零；收尾呈现信纸风学习回执卡（`LetterpressStudyReceiptCard`），并严格保持单视口连续横幅 ≤ 1 条。
- **Turn 1 零剧透苏格拉底微轮引导与平静省币信誉条**：新增微轮启发规划接口（`POST /api/study-flow/socratic/micro-turn`）与前缀缓存省币估算接口（`POST /api/study-flow/token-savings/estimate`），在白板与精讲顶部提供无焦虑的平静省币信誉胶囊（如「本地 SymPy 零消耗」「前缀缓存命中」）。
- **图片遮挡复习与全链路手感打磨**：优化图片遮挡卡重试态重置逻辑、内嵌随手草稿板高对比墨色与快速评分无感闭环，同步完成三路独立对抗审计 6 项 P1 修复及实机复验 4 项缺陷闭环（134 条中英双语词条全量对齐，15/15 首屏体积预算全部达标）。

---

## [v1.3.5] — 2026-12-18

### 通用互动白板精讲剧场（Boost #6A / #6B / #6C）
- **零漂移语音同步、3 档教学节奏与 5 档倍速播放（#6A）**：新增分句级低延迟 TTS（`POST /api/voice/tts/cue`）与批量时间轴实测对表（`POST /api/voice/tts/cues/timeline`），以 MP3 帧长实测消除字幕漂移（实测 `max_drift_ms = 0.0`），并完整暴露跨域 `X-Lucern-*` 响应头；剧场底栏集成 5 档倍速（`0.85x / 1.0x / 1.25x / 1.5x / 2.0x`）、可拖拽分句章节进度条（`ChapterScrubberBar`）与真人音色/Web Speech/静默优雅降级。
- **任意题目的 SymPy 先算后讲编排与三入口直达（#6B）**：新增通用白板编译器 `CustomLectureCompiler` 与 SSE 流式接口（`POST /api/whiteboard/custom-lecture/stream`），先在隔离子进程完成 SymPy 符号验算再交由大模型编排 3–5 帧互动板书，并支持 `45秒速通 / 标准推导 / 苏格拉底引导` 实时切换；全栈打通聊天助手操作栏、题库/错题评卷、PDF 阅读器划词三大入口与左右分栏原书 PDF 对照侧栏（`WhiteboardPdfReferenceRail`）。
- **SymPy 数值函数曲线通道、FSRS-6 片尾闭环与十科确定性验算徽章（#6C）**：新增安全表达式曲线采样与精确极值/零点/定积分接口（`POST /api/lab/numeric-curve`）、片尾「收进错题本 + 做 1 道同构变式」闭环（`POST /api/whiteboard/lecture-closure`，严格不计虚假掌握并支持含分母/括号的一元一次方程微扰变式），以及可展开查看 KaTeX 关键量与验算步骤的十科确定性验算徽章（`DeterministicVerificationBadge`）。

### K12 真实试卷拆解加固、Windows 便携包修复与内容更新
- **K12 真实试卷链路 Track A P0 加固**：强化手写/扫描试卷 OCR 与 DOCX 上下标（`vertAlign`）/ 矢量图（WMF）防护，补齐多图拍照合成 PDF 上传与 `/btw` 追问截断自救。
- **彻底根除 Windows 便携包解压 `0x80004005` 错误**：改用非流式标准 ZIP 打包、`Lucern/` 顶层目录收敛、运行时瘦身与 `zipimport` SDK 打包，并新增 CI 90 字符深路径 `Expand-Archive` 冒烟门禁。
- **初高中化学全量校准包与主界面快捷反馈入口**：合入校准版高中化学与初中化学离线包（0/2,415 工单）并恢复主工作区顶栏一键反馈直达按钮。

### 真 API 实机验收与 9 项缺陷闭环
- 完成硅基流动 `DeepSeek-V4.1-Flash` + `CosyVoice2-0.5B` 真 API 接口与 3 入口浏览器走查，闭环修复推理模型 `max_tokens` 预算截断（7/7 编排场景 0 降级）、Unicode 上标整式拆裂、分数一元一次方程变式回落、PDF 对照侧栏 `< 1024px` 视口压盖白板、字幕栏帧号 +1 偏移、顶/底栏重复节奏控件脱节、板书 Markdown 表格与分镜标签页公式渲染、验算徽章展开区公式溢出及 PDF 划词页码传值等 9 项实机缺陷。

---

## [v1.3.2] — 2026-12-17

### Windows 桌面端操作系统级融合与微软商店分发
- **全局截屏悬浮框、子窗口弹出与系统托盘快复**：新增多屏 DPI 感知全局截屏提问覆层、沉浸式阅读/笔记独立弹出子窗口（单调焦点防抢占）、托盘每日速复入口与外观设置页桌面端专属快捷键卡片；完善桌面端工作区迁移防护（`#3652`）与魔数/混合 UNC 路径校验。
- **Microsoft Store MSIX 打包与原生 `.pdf` 文件关联**：新增正式商店 MSIX 打包管线（含 `Assets` PRI 索引、`<uap:FileTypeAssociation Name="pdf">` 与 WPF 安装器原生 `.pdf` 关联），彻底退役旧版 NSIS 脚本，并在发布工作流新增安装包体积预算硬门禁（Setup/Portable ≤ 480 MiB、MSIX ≤ 460 MiB、Runtime ≤ 340 MiB）。

### Wave 2 多格式教材文档、问答引用与 8GB 内存/导出闭环
- **EPUB / DOCX / 多级课程 ZIP 全面支持**：支持 `.epub` 电子书直传与双栏配对、`.docx` 笔记一键结构化导入（防 XXE 攻击）、知识库多级课程 `.zip` 批量上传与同名覆盖开关（防 Zip Slip 目录穿越），同步对接 MinerU 3.x 与分页目录/折叠面包屑（`#3587`）。
- **Chat 引用回复条与货币安全数学渲染**：新增助手回答「引用回复」预览条（含来源标注与发送失败草稿保护）；支持用户气泡按需渲染 LaTeX 数学公式并保护 `$5-$10` 货币区间不被误解析（同步加固编辑态实时公式芯片）；接入精通之路陈述句判题增强与 `#3638` 含集合干扰文本的稳健 JSON 提取。
- **8GB 轻薄本低内存回收、高频 20 题 A4 重做卷与零泄露脱敏**：SymPy 求解与重型 PDF 解析隔离至短生命周期子进程并配合 Windows `EmptyWorkingSet` 瞬时回吐 RSS；错题导出新增「高频 20 题 A4 重做卷」一键预设与 `.apkg`/A4 全链路隐私脱敏（清零本机路径、邮箱、密钥、回环 URL 与账号 ID，精准保留 CJK 标点、货币与公式）；新增 `/btw` 502 瞬断重试与弱模型降级矩阵、FSRS-6 成本感知目标留存推荐。

### 十科内容校准、实机审计修复与 UI 审美精修
- **初中物理（380 知识点）与高等数学（469 知识点）深度校准**：合入 Codex 校准版初中物理（含多步题设问澄清、浮力干扰项完善与 32 条分支因果树升级）及高等数学全量 12 单元题库、费曼讲解、白板分叉因果树、考研包与 14 套交互式 Kit v2 实验台；两科共 2,395 道实渲染选择题通过 Boost #5B 判题交叉审计零误判，同步刷新 `asset_sync_manifest.json` 校验哈希。
- **实机全链路验收修复与审美精修**：修复知识库进度接口缺 `status` 触发 500、全局 Pydantic `ValueError` 校验误崩 500、阅读路由首屏 JS 体积超标（`-104 KB` 降至 `1189 KB / 1220 KB`）及知识库嵌套中文文件名截断；完成全局窄导航栏零截断、暗色模式分段控件暖琥珀浮起态与浏览器主题状态同步、暗色黑曜石 Tooltip、练习页单一主 CTA 焦点与导出弹窗两级分层精修。

---

## [v1.3.1] — 2026-12-17

### 核心教学与阅读体验全面升级
- **费曼百分制验真（100-Point Feynman Rubric）与 FSRS-6 严格晋升闸**：在精通之路知识点、阅读器章节检查点、钻取追问树与错题回炉四大入口统一挂载费曼百分制验真弹窗；支持文字与语音口述输入、自动草稿保护与增量补丁复测，后台实时输出 0–100 结构化评分、双栏「答到了什么 / 遗漏前提与错误点」、熟悉领域类比反失真点评与定向追问；严格遵守仅在 `llm_rubric` 实评 ≥ 80 分时晋升 FSRS-6 掌握度，离线降级诚实锁顶 ≤ 75 分且禁止虚假晋升。
- **Zotero 级双视口 PDF 独立拆屏与原生阅读增强**：沉浸式阅读台支持一键开启 A / B 独立双视口（独立页码、独立缩放、互不干扰的高清 2x Retina 渲染），补齐 PDF `/PageLabels` 原书逻辑页码映射、内部跳转链接、语义高亮配色，并修复视频学习卡片时间戳透剧等 4 项问题。
- **历史回溯、本地分步精读与学习全景大纲**：向全部历史消息与长概念段落开放「步级支线追问（`StepBranchDrawer`）」且不污染主线；新增 Photomath 风格 0-LLM 本地「分步精读（`StepwiseDisclosureCard`）」折叠步骤卡并修复标题行内 KaTeX 渲染；左侧新增可按 `Alt+O` 开关的动态「学习全景大纲（`The big picture`）」。

### 认知引擎、复习池统一与界面精简
- **十科知识图谱数据清零与本地类比迁移闭环**：清零十科 L2 泛化题与跨章泄漏、重写清洗 L6 讲解卡、消除全部 592 条 L9 线性因果树并补全矩阵多空步与 3,992 个知识点 `p1_hook`；落地本地 SQLite 四信号类比迁移闭环与负迁移降权哨兵。
- **复习池统一与 6 区高缓存提示词架构**：`course_study` 正式接入 `/today` 与 `/today-queue` 全局复习池并打通 FIRe 隐式学分与真题权重融合；将系统提示词从 25 块收拢至 ≤ 6 个缓存安全分区，实机多轮 Prompt 缓存命中率突破 90%。
- **界面去噪与三岛收敛**：精简合并冗余页面（`page.tsx` 从 50 降至 42，锁死左侧 5+2 导航）、将设置页重构为 8 个核心分组（极客/高级默认折叠）、统一复习顶栏（≤ 1 条横幅）与 FIRe 反馈，彻底移除剪贴板静默监听。

### 多端容灾、安全与实机稳定性加固
- **多供应商 429 自动故障转移与 SSRF 护盾**：支持输出前遇 429/瞬断无感切流至备用模型并严格保留 `reasoning_effort >= medium`；设置页新增透明代理 Fake-IP / LAN 放行开关，同时永久硬锁 AWS/阿里云/GCP 云元数据地址（IPv4/IPv6/NAT64/域名）；新增 500 轮长对话输入框隔离、`RagSourceFigures` 与知识库/STT 加固。
- **实机零 Mock 验收修复**：修复阅读台 `rw_*` 工作区 ID 误入费曼 `dt_workspace` 导致的 404 问题；修复高内存占用触发 `ResourceGuard` 暂停后台时 `local_background_slot` 持有会话租约阻塞标题生成导致续轮对话永久报「上一轮清理未完成」的 P0 死锁。

---

## [v1.3.0] — 2026-12-16

### 四大核心教学能力全面落地
- **SymPy 单公式交互解剖卡**：框选原版教材、对话或白板里的任意公式即可在毫秒级完成 SymPy 符号结构解析，生成单公式交互解剖卡；点选任一符号在原公式中暖琥珀高亮联动，同步展开物理/几何直觉、量纲与作用域、常见误解，并提供「一句话本质 / 几何图像 / 成立前提与反例 / 0-LLM 跨页溯源」四象限及手推遮罩自测。
- **原版教材原地钻取追问树**：阅读器「边读边问」升级为有向多层钻取追问树，支持从主问题一路下钻前置概念与多分支切换（`< 分支 1/2 >`），流式渲染内置公式边界与货币符号保护、单飞防竞态与网络异常原地保留，并支持时间线总览、双向回链 `.md` 导出与一键存笔记。
- **一题一图 SymPy 验算与 3D 交互引擎**：升级确定性理工科制图引擎，覆盖 6 大物理原语（斜面受力、滑轮绳组、电磁场洛伦兹圆周运动、凸透镜成像光路、闭合并联直流电路等）与 3D 立体几何隐线虚化（HLR）及五视角切换；所有坐标与读数先经本地 SymPy 确定性验真再经审美 Linter 纠偏，以无边框交互画布直嵌对话，支持滑块调参并回传追问上下文。
- **考纲破题手册与 3 秒认题型盲测**：导入期末/考研真题卷自动提取各章分值权重分布，支持自然语言微调冲刺天数与每日预算；新增「破题手册」三栏工作台（原卷 PDF 联动高亮、`看到 X → 立刻做 Y` 题型识别与防坑表、极速导师四步拆解）与「3 秒认题型盲测」快练。

### 认知支架升级与全新 Windows 暖纸安装器
- **认知类比黄金骨架与多轮压力策略**：扩充理工科 Top-50 高频难点类比骨架与 Turn 1–5 教学压力门控策略，补齐 EduGraph 生产图谱投影与核心 UI 交互闭环。
- **全新 Windows 桌面端暖纸圆角安装器（方案 B）**：推出单进程原生 WPF 暖纸圆角一键安装器与配套卸载器（零临时 Dropper、Authenticode 安全 PE 对齐封装），安装过程内置 3 张真实功能轮播画廊；完整保留原子事务同盘发布与逆序回滚、`--quit-if-running` 优雅退出、`lucern://` 协议注册及卸载默认保护全部学习数据与离线模型等工程契约。

---

## [v1.2.10] — 2026-12-16

### 渲染、排版与交互体验深度加固
- **公式、Markdown 与交互卡片引擎升级**：全面增强 LaTeX 归一化与多反引号/波浪线围栏代码块解析（支持跨行公式、嵌套代码块、自定义语言高亮与阅读器引用精准定位）；交互式 HTML iframe 的 KaTeX/主题注入升级为词法级（Tokenizer）标签剥离，杜绝误改 `<script>`/`<style>` 字面量与引号内 `>` 属性。
- **聊天队列、会话切换与渲染性能修复**：修复异步发送前切换会话导致消息错投或草稿丢失的问题，补齐预检防重入锁、删除轮次刷新与失败提交精准恢复；修复模型选择器视口越界裁切；优化 `ThinkingOrb` 思考光球动画帧率与降耗控制。

### 后端模型容错、上下文稳定与桌面端加固
- **工具调用 JSON/LaTeX 自愈与流式容错**：新增 `tool_arguments` 严格 JSON + 单反斜杠 LaTeX（如 `\frac`、`\theta`、`\to`）双通道救援解析，杜绝模型输出含公式工具参数时解析崩溃；增强流式超时检测、断流恢复与多供应商（含 GLM 强制思考模型、MiniMax、OpenAI Responses）推理参数适配；修复 `WAIT_FOR_INPUT` 用户回复竞态与长对话历史预算溢出压缩。
- **读图 Prompt Cache 稳定与掌握判分增强**：读图/工具返回图片轮次保留上下文前缀，提升多轮缓存命中率；补强选择题语义兜底判分与陈述型解答评估，统一子进程安全路径隔离（`PYTHONSAFEPATH`）。
- **Windows 桌面端缩放持久化与运行时自愈**：新增 Windows 独立缩放模式（`Ctrl+=/-/0` 与滚轮缩放）并持久化至 `content-zoom.json`；当本地运行时元数据损坏且存在已签名包时自动隔离并重验重装，否则严格 fail-closed 保护。

---

## [v1.2.9] — 2026-12-15

### 认知类比桥 1.0（Cognitive Analogy Bridge）
- **多领域认知类比与三维门控引擎**：引导页与偏好设置新增熟悉领域选择（编程工程、日常机制、物理直觉、财经统计等），讲解与顺便问（`/btw/stream`）可根据上下文通过三维门控精确触发受控类比，并提供防失真边界声明，避免强行比喻或概念漂移。
- **零 API 消耗即时预览与反馈闭环**：配置页内置 0-API 实时示例预览，对话与阅读回答尾部挂载单行类比反馈条，支持持久化兼容与并发安全存储。

### 开源教材精读试玩与极速随问（Reader Speed UX）
- **10 秒零思考开源教材体验章节**：内置 3 份原版排版开源教材节选（Dale Hoffman《Contemporary Calculus》§3.2 拉格朗日中值定理、Ken Kuttler《A First Course in Linear Algebra》Ch.7 特征值与对角化、Nathan Favero《Statistics Minus The Math》§6.2 中心极限定理），自带原书页码大纲、原文高亮定位与免打字追问钩子。
- **极速 SSE 随问与思考模型兜底**：新增 `/btw/stream` 流式随问通道与 `FastAskThread` 无阻塞追问，完善截图视觉透传、自动滚动锚点与推理模型 `4096/8192` token 额度自愈重试；精简阅读器顶栏与 chrome 视觉噪声。

### 复习闭环、当天变式与全链路止血修复
- **学习—复习闭环与当天同源变式**：打通 `course_study` 桥接与 FSRS 复习日志，支持今日复习中一键触发同源变式练习与微积分 300 题窗口化刷题；修复今日复习剩余提示折行与人文提示语细节，下线已移除国际课程对应的冗余离线语音包。
- **Prompt Cache 前缀稳定化与 8+ 项实机缺陷修复**：取消首轮正常学术提问对 `inspect_setup` 的误挂载，消除首轮发送与次轮可选工具列表的异步水合竞态，保证首轮与多轮工具集字节一致；同步修复全景挂图分支拖拽浏览、A3/分册 PDF 导出保护、禁止回答反猜用户意图、无边框 SVG、双向链接、流式公式渲染及推理模型 `16k` 输出上限保护。

---

## [v1.2.8] — 2026-12-15

### 全景知识挂图引擎重构与跨学科排版升级
- **流式生成引擎重构与断点续跑**：重构全景知识挂图提取管线，支持流式节点收割、推理模型充足输出额度与 SSE 长连接防超时；针对未完成分支支持零浪费断点续跑与旧 `rebuild_deck_id` 安全回退，2 页核心窗口提速约 4 倍，消除超时空分支。
- **全学科原型与排版深度加固**：补齐 6 大排版原型（弹性大括号、双向推导、对比矩阵、决策路由、转化路径、时空因果泳道）及跨学科渲染支持（化学 `\ce{...}` 反应式、人文历史 BCE/CE 非公式时间轴、经济货币与科学量纲混排）；修复人文历史 10 纪元 A4 打印裁切、英文硬断字与孤立箭头，新增 Stage 1 Architect 单反斜杠 LaTeX 清洗与分支扩写槽位归一化保护。

### Windows 纯数学离线验算、DSML 解析与精读 / 练习闭环修复
- **Windows 默认零配置启用 SymPy 纯数学沙箱**：在 Windows 默认安全模式下放行经 AST 严格校验的纯数学 Python/SymPy 验算通道（同时对 Shell、C/C++ 与不安全代码保持 fail-closed 拦截），恢复「SymPy 验算 · 已通过」徽章；同步中文化离线验算卡片原因说明，新增逐步 ✓/✗ 图标与高亮定位。
- **DeepSeek DSML 调用与精读/白板/刷题细节修缮**：修复 DeepSeek DSML 工具调用带空格标签及中英边界泄露；同步白板课堂知识点计数与 120s/95s 超时顶部轻提示；支持多页教材引用徽章 `[p.64,66]`、中英混排空格检索（如 `定义5.1` 匹配 `定义 5.1`）、副标题希腊字母渲染与交互实验室滑块防跳动；修复微积分 300 题错因归属覆盖并在判题后实时刷新薄弱点雷达。

### 人文进度清单、右键粘贴菜单、桌面跨环境隔离与页面体验打磨
- **人文关怀实时进度清单与陪伴小灯灵**：重构对话与工具执行时的实时进度清单（阶段化文案、耗时节奏与柔和展开），并升级输入框陪伴小灯灵的 12 种情境表情与深夜暖灯细节。
- **桌面端原生右键菜单与跨环境 Python 隔离加固**：在桌面端输入框（含 API 密钥粘贴）支持原生右键复制/粘贴/剪切/全选菜单；新增统一 Python 隔离环境构建器（`PYTHONNOUSERSITE=1`、UTF-8、回环 `NO_PROXY` 并隔离宿主机 `CONDA`/`VIRTUAL_ENV`/`PYTHONUSERBASE` 污染），并在 Windows 安装冒烟脚本中加入脏环境与中文路径验证。
- **桌面端更新与安装器可靠性根治**：修复更新热切换期间窗口最小化或切至后台时因 `document.hidden` / 暂停 `rAF` 导致的首帧检测误判回退与隔离问题；修复旧壳遗留的 `upgrade.json` 隔离记录拦截新安装包 `Setup.exe` 内置运行时、导致装完新版本仍启动旧版本的缺陷；安装器提交后自动清理过期暂存指针，并将 `MIN_SHELL_VERSION` 提升至 `1.2.8` 以确保旧壳用户自动走完整安装器获取全部桌面壳层修复。
- **掌握路径排版与折叠优化**：修复 Chromium 自定义下拉框长标题折行排版（如「考研数学（数一/二/三大纲模块）」单行完整展示），为「复习计划」面板新增可持久化的折叠/展开开关，释放上方大纲阅读空间。

---

## [v1.2.7] — 2026-12-15

### Panorama Knowledge Sheet Scope, Front-Matter Skip & Resume (`P0-A`, `P1-E`)
- **Front-Matter Filtering & 4-Mode Scope Selector**: Automatically skips non-body front matter (preface, acknowledgments, table of contents, user guide, symbol list) when generating Panorama Knowledge Sheets; added a 4-mode scope selector (Current Chapter, Multi-Chapter Picker, Explicit Page Range, Full Body with opt-in front matter) so single-chapter sheets render high-density posters fast without burning budget on front matter (`knowledge_sheet_extractor.py`, `reading_knowledge_sheet.py`, `ScopeSelectorPanel.tsx`, `scopeUtils.ts`).
- **Incremental Partial Resume & Typography/Layout Fixes**: Added "Resume unfinished branches" (`resume_partial=true`) for timed-out or reopened partial decks without regenerating completed branches; hardened math-safe clause truncation, prevented vertical sidebar header clipping, forced single-line citation badges, and matched `ExamCheatsheetModal` default reading materials to the active subject instead of the most recently opened unrelated book (`KnowledgeSheetWorkbench.tsx`, `knowledge-sheet.css`, `ExamCheatsheetModal.tsx`).

### 10-Subject Offline Whiteboard Truth Audit, KaTeX Diagrams & Subtitle/TTS Split (`P0-B`)
- **10-Subject STEM Truth Audit & `v1.2.7` R2 Pack Refresh**: Audited all 1,212 offline whiteboard decks across 10 subjects and updated 7 subject packs (`u_calc`, `u_linalg`, `u_prob`, `h_phys`, `h_chem`, `j_phys`, `j_chem`, published to `https://packs.lucern.cc` & `atlas-packs-v1.2.7`), including correcting Lagrange Mean Value Theorem vs. Rolle's Theorem endpoint hypotheses (`whiteboard_compiler.py`, `whiteboard_frames/*.jsonl.gz`, `atlas_catalog.json`, `asset_sync_manifest.json`).
- **KaTeX Diagram Nodes, Subtitle vs. TTS Separation & `1440×900` Lab Polish**: Rendered mixed prose + LaTeX diagram nodes without slicing raw `$` / `\xi`, separated display subtitles (`narration_subtitle_zh`, rendered with KaTeX) from TTS speech strings (`spoken_narration_zh`), rendered CJK/Greek subscripts cleanly inside Kit labs (`k_割`), and resolved bottom clipping at `1440×900` (`CausalDependencyTree.tsx`, `WhiteboardSubtitleBar.tsx`, `kitLabHtml.ts`, `WhiteboardLectureStage.tsx`, `exportSvgAsset.ts`).

### Turn-1 Reading Grounding, False-Positive Banner Fix & Layout / Updater Closure (`P0-C`, `P1-A`–`P1-E`)
- **Newly Uploaded PDF Turn-1 Grounding & `quick_check` Preservation (`P1-A`)**: Added synchronous physical-page / chapter-span text fallback when a newly uploaded PDF is still indexing (suppressing contradictory mid-index KB `no_match` degradation), preserved interactive `lucern-card` quick-check blocks through review, and bypassed `feynman_invite` when a user explicitly asks for an interactive quiz (`reading/capability.py`, `agent_loop.py`, `answer_review.py`, `executor.py`, `request_preparer.py`, `microcard_gating.py`, `agentic_chat.yaml`).
- **Viewport Page Whitelist & Clean Verification Copy (`P1-B`)**: Added active `reading_viewport.page` / `locator` to the allowed physical-page whitelist to eliminate false-positive grounding alerts on the open page (e.g., `p.61`), and sanitized internal auditor jargon and raw `[p.XX]` tokens into friendly localized notices (`answer_review.py`, `ChatMessageList.tsx`).
- **Residual Cross-Subject M0 Closure (`P0-C`)**: Closed remaining `h_math` M0 leaks in `/learning/practice` Today's Review Act 1 (including auto-regenerating stale persisted `planned` plans) and excluded `M0` / `*.m0` modules from uninstalled atlas fallback knowledge maps while preserving legitimate `order=0` custom PDF chapters (`pacing.py`, `session_director.py`, `mastery_path.py`).
- **Non-Overlapping Reader Controls, Header Subject Sync & Sticky Practice Rail (`P1-C`, `P1-D`, `P1-E`)**: Raised `↓ Back to latest` scroll threshold to `>160px` and docked it in-flow above the composer (`useChatAutoScroll.ts`, `ChatFollowPill.tsx`); moved `Open in new tab` out of the iframe overlay into the outer card / top bar (`InlineVisualCard.tsx`, `VisualizationViewer.tsx`); synced the global header subject selector when entering Mastery/Whiteboard, hot-mounting packs, or switching Practice subjects; made `/learning/practice` left subject rail sticky on scroll (`ReviewScopeTree.tsx`).
- **Desktop Updater Hardening**: Auto-pruned expired `.exe` / `.tar.gz` / `.manifest.json` downloads before and after staging to prevent C: drive bloat (`app_update.py`), and surfaced explicit disk-space / permission (`disk_or_permission` / `ENOSPC`) and archive integrity (`integrity_failed`) messages in Settings -> About (`AboutSettingsSection.tsx`).

---

## [v1.2.6] — 2026-12-15

### Interactive Visual Self-Heal & Tutor Pedagogy Anchoring
- **Canvas 2D Static Sanitizer & Error-Focused Self-Heal (`P0-1`)**: Added a JS-lexer-aware static sanitizer and inline-script safety precheck (`agents/visualize/utils.py`) that auto-repairs single-argument `ctx.moveTo`/`lineTo` point calls, semicolon typos, method case typos, missing `beginPath()`, and lowercase SVG `viewbox` before render, paired with line/column/stack capture, error-focused script slicing, bounded validation-feedback retry, and offline deterministic rescue in `/api/chat/btw` (`iframe-html.ts`, `visual-self-heal.ts`, `VisualizationViewer.tsx`, `btw_service.py`) while preserving the `>= medium` reasoning floor.
- **Compound Request Direct-Pass & 「直接讲」 Topic Anchoring (`P0-5`)**: Allowed explicit thorough/textbook-grounded/visual/quiz compound requests to bypass `feynman_invite` warm-up on Turn 1, anchored 「直接讲」 (`skip_direct`) to the prior question and last reading viewport across reading lookup, inline visual gating, and `quick_check` microcards, and stripped heavy tools / full-book one-hop injection on warm-up turns (`pedagogy.py`, `executor.py`, `request_preparer.py`, `TurnPostActionBar.tsx`).

### 300-Page Knowledge Sheet Streaming & Reader Integration
- **300-Page SSE Unblocking & Live Stage Progress (`P0-2`)**: Switched Stage 0 on large textbooks (`> 24` pages) to lazy page hydration (`<= 21` sampled pages for instant `< 50ms` skeleton), added per-stage hard timeouts with clean budget-halt partial saves, added `Cache-Control: no-cache, no-transform` and `accept-encoding: identity` SSE proxy bypass (`reading_knowledge_sheet.py`, `backend-forward.ts`), and surfaced live stage badges plus client header/first-event/idle timeout guards (`KnowledgeSheetWorkbench.tsx`, `knowledge-sheet-client.ts`).
- **Reader Top-Bar Entry, Nested Modal Height & Wiki Route (`P0-2`, `P0-6`)**: Added a direct Panorama Knowledge Sheet trigger in the Reader top bar and menu (`ReadingWorkspaceActions.tsx`, `ReadingWorkspaceDialogs.tsx`), fixed nested Knowledge Sheet modal 40px flex collapse (`Dialog.tsx`, `ExamCheatsheetModal.tsx`, `ReadingConceptMapModal.tsx`), and repointed `/learning/wiki` to `/notebooks?tab=wiki`.

### Dual-Pane Reading, Cross-Subject M0 Isolation & Desktop Polish
- **In-Place Dual-Pane Citation Jumps & Inline `[p.N]` Pills (`P0-3`, `P1-3`)**: Clicking citation cards in dual-pane reading now jumps the left PDF in-place without leaving `/sessions/<id>` or wiping the right-hand chat (`useCitationNavigation.ts`, `CitationSources.tsx`); inline `[p.N]` / `[第N页]` mentions link directly to `#dt-material-...` with cross-book tab-switch guards and consistent citation/trust-posture footers (`reading-citations.ts`, `AssistantResponse.tsx`, `TrustPostureRibbon.tsx`).
- **Cross-Subject M0 Isolation (`P0-4`)**: Prevented `h_math` M0 prerequisites from leaking into `u_calc` / `h_chem` mastery next-objective recommendations, Act 1 session warmups, untouched fast-start frontier gaps, and exam cheatsheet formulas (`policy.py`, `stem_placement.py`, `pacing.py`, `session_director.py`, `rubric_and_staging.py`).
- **Layout, Search & UX Polish (`P1-1`, `P1-2`, `P1-4`, `P1-5`, `P1-6`, `P1-7`)**: Fixed 1440px heatmap matrix right-edge clipping (`ChapterYearHeatmapMatrix.tsx`), eliminated `/learning/practice` top-tab double brown active pill compositor residue (`ReviewWorkbenchShell.tsx`), fixed right-pane book attachment pill squishing (`ChatComposer.module.css`), added desktop pixel-owl bottom scroll clearance (`globals.css`), added warm-paper PDF initial-load skeletons (`PdfDocumentView.tsx`, `PdfPage.tsx`), fixed desktop `<Tooltip>` dismissal on click/blur (`Tooltip.tsx`), improved Atlas pack connecting/streaming progress & unified university subject Chinese titles (`pack_manager.py`, `stem-atlas-catalog.ts`), floated left TOC as an overlay drawer at `<= 1440px` without ejecting from `阅读与讨论` (`useReadingPanelLayout.ts`, `SourceNavigator.tsx`), and added 48 bilingual Chinese↔English STEM theorem/scientist aliases to full-book FTS & in-reader `Ctrl+F` search (`fts_index.py`, `reading.py`).

---

## [v1.2.5] — 2026-12-14

### On-Demand 10-Subject Curriculum Packs (`packs.lucern.cc`) & Slim Desktop Runtime
- **On-Demand `.tar.zst` Curriculum Packs & Zero-Restart Hot-Mount**: Split all 10 STEM subject atlases (96.8 MB raw -> 22.7 MB `.tar.zst`) into on-demand curriculum packs served from Cloudflare R2 (`https://packs.lucern.cc`) with automatic GitHub Releases failover (`atlas-packs-v1.2.5`), HTTP `Range` resumable downloads, fail-closed archive/SHA256SUMS/XSS/anti-`.py` verification, atomic `.prev` rollback, zero-restart `AtlasRegistry` hot-mount/unmount, and non-destructive uninstall preserving SQLite FSRS/error history (`pack_manager.py`, `mastery_packs.py`, `AtlasPackManagerDrawer.tsx`).
- **Slim Desktop Runtime & Cross-Subject Skeleton**: Added `--strip-atlas-packs` to `prune-runtime.mjs` saving 70+ MB in the Windows installer while keeping a compact `< 80 KB` `cross_subject_skeleton.json` so EduGraph prerequisite bridges degrade cleanly with download hints instead of 404s, plus backup/restore awareness for missing packs (`backup/engine.py`).

### Course Study Workspace Closure & Knowledge Sheet Engine V1–V3
- **Course Study Closed Loop**: Unified course reading, scoped textbook consultation, paper review, step-by-step practice, deterministic math/discrete/linear-system checking, and FSRS review scheduling (`course_study`, `/learning/study/[courseId]`), with 21 autograding hardening fixes, PDF neighbour `priority <= 1` recovery, and `/settings/general` bundle headroom.
- **Knowledge Sheet Engine (V1–V3) & Vector PDF Export**: Added all 6 knowledge-sheet archetypes, multi-source fusion, SymPy verification, A4 print partitioning, and Electron vector PDF export IPC (`reading_knowledge_sheet.py`, `sheet-pdf-export.mjs`, `KnowledgeSheetWorkbench.tsx`).

### Watercolor Bookplate Avatar Studio, Scholar Greeting & `/profile` Desk Redesign
- **3-in-1 Avatar Studio**: Shipped 8 museum-grade warm-paper watercolor bookplate avatars (`public/avatars/watercolor/*.webp`, 120 KB total), 6 mineral-ink serif monogram seals, unlocked local photo upload with XSS sanitization, and live `<UserAvatar>` sync in the sidebar account rail.
- **Personalized Home Greeting & Restrained Tutor Addressing**: Added persistent `preferred_name`, `use_name_in_tutor`, `study_goal`, and `local_avatar` fields with 6-period time-of-day home greetings, KV-cache-safe `<learner_identity>` prompt injection (natural opening/breakthrough/wrap-up only), and a balanced 2-column `/profile` desk redesign.

### Custom `lucern.cc` Infrastructure & Live `v1.2.2` UX Fixes
- **R2 Primary Release Mirror (`releases.lucern.cc`) & Feedback Relay (`feedback.lucern.cc`)**: Added `releases.lucern.cc` as a trusted R2-first update mirror with automatic GitHub Releases failover in `app_update.py`, added automated Windows CI artifact & `latest.json` sync (`sync_release_to_r2.py`, `desktop-release.yml`), and cut over feedback intake to `https://feedback.lucern.cc`.
- **Live `v1.2.2` Fixes**: Restored Gemini 4+ cache hit-rate accounting & 1M context window (`usage_meter`, `context_window`), eliminated diagnosis/bento hover jitter, suppressed overlapping dark tooltips on the textbook picker (`TextbookEntry.tsx`, `Tooltip.tsx`), added luminous `--success-dot` (`#2ea866` / `#5ed08c`) for crisp version status dots, and added 7–30d FSRS retention guards.

---

## [v1.2.2] — 2026-12-14

### Windows Desktop Release Packaging Fix
- **Fix `smoke.mjs` Post-PASS Windows `EPERM` Cleanup Race**: Added retry backoff (`maxRetries: 10, retryDelay: 250`) and non-fatal cleanup warning to `dt-src/apps/desktop/scripts/smoke.mjs` when removing temporary smoke-test directories immediately after `KILL_ON_JOB_CLOSE` tears down the bundled `node.exe` grandchild on Windows CI runners. Carries all `v1.2.1` runtime, FSRS, ZPD, `/branch`, BYOK data-saver, `.apkg`, and sandbox CSP upgrades with zero desktop shell changes (`minShellVersion` remains `1.1.1`).

---

## [v1.2.1] — 2026-12-14

### Cloud Streaming Latency, BYOK Data-Saver Mode & Lossless `.apkg` Export
- **Eliminate Cloud Streaming Blackout & Unblock Cold Startup**: Fixed streaming token flush stalling during reasoning-model replies (`agent_loop.py`, `think_stream.py`), moved cold-start LLM client initialization off the blocking path (`pipeline.py`, `local_runtime_probe.py`), tightened `feynman_invite` single-bite warmup gating (`pedagogy_policy.py`), and added TOC-matched scanned-PDF page prefetching with compact JPEG compression (`source_visuals.py`, `adaptive_vision.py`).
- **BYOK Data-Saver Mode (`data_saver_mode`) & On-Demand Usage Metering**: Wired `data_saver_mode` end-to-end across chat turns, snapshots, `AnswerModeMenu`, and `UsageSettingsSection` (`shared/storage/data-saver.ts`), suppressing raw scanned PDF page images and VLM OCR during both `data_saver_mode` and `feynman_invite` (including Round-2 `kb_files` calls and explicit `False` regenerate overrides) while keeping today's token usage fetch strictly on-demand.
- **Lossless `.apkg` Media/Occlusion Export & Host-Path Privacy Scrubbing**: Bundled inline media and image-occlusion cards cleanly into `.apkg` exports (`exporter.py`), scrubbed host absolute/UNC/`file://`/`\\?\C:\...` paths from `deck_name`, `tags`, `sfld`, `origin_ref`, `source`, and metadata across all export formats, filtered `__lucern_image_occlusion__` dict entries out of choice renderers (`PracticeImport`, `WorksheetPreview`, `QuestionCard`, `QuestionAttemptDrawer`), and eliminated stale mask-peek flashes across consecutive occlusion cards (`ImageOcclusionReviewCard`).

### FSRS Advanced Scheduling Suite, Hard-Misuse Remedy & FIRe 2.0
- **FSRS Scheduling Suite & Collapsed Advanced Drawer**: Added Easy Days weekday load weights (with strictly read-only `dry_run` preview via `preview_easy_days_config`), Schedule Break advance/postpone spreading, Sibling Dispersal, Hard-Misuse Drift detection with reversible Undo batches (persisting `latest_undoable_batch_id` across reloads), bounded overdue difficulty protection, and FIRe 2.0 prerequisite decay rules (`scheduler.py`, `fsrs_optimizer_local.py`, `closed_loop_routes.py`), exposed through a collapsed-by-default `FsrsAdvancedSchedulingPanel` inside `PracticeInsights` and `ReviewSubjectDiagnosisPanel`.

### ZPD Mastery Honesty, `/branch` Step Drawer & 3-Variant Exam Previews
- **Dual-Track ZPD Honesty & Independent-Pass Guards**: Enforced dual-track mastery honesty (`mastery.py`, `lesson_phase.py`, `pacing.py`) blocking cued/echoed answers from inflating independent mastery, paired with `IntuitionHookMicroCard` presets and `CognitiveBandOnboardingStrip`.
- **In-Place `/branch` Step Drawer & 3-Variant Exam Previews**: Added isolated side-branch Q&A anchored to active scaffold steps (`StepBranchDrawer`, `btw.py`, `btw_service.py`) with anti-spoiler firewalls and top-layer overlay hotkey guards (`isTopLayerOverlayActive` across `CbmConfidenceBar`, `MasteryStudy`, and practice hotkeys), plus 3-variant exam transfer previews (`exam_variants.py`, `ExamVariantPreviewCard`) triggered upon independent L2 completion.

### Tactile Onboarding, Embedded Math/Matrix Scaffolds & Sandbox CSP Hardening
- **2-Step Onboarding, Tactile Controls & Keyboard Flow**: Streamlined `OnboardingLaunchpad` with mini previews and async PDF race guards, unified practice keyboard shortcuts (`practice-keyboard.ts`, `usePracticeHotkeys.ts`), added floating collision handling (`floating-collision.ts`, `AnchoredMenu`), and upgraded `MathSymbolPalette` / `FastTrackPlacementModal`.
- **Embedded Formula & Matrix Blank Scaffolds**: Added `EmbeddedMathBlankScaffold` and `parseMatrixBlankTemplate` (`embedded-math-blank.ts`), preserving `{{slotId}}` blank keys through `_prepare_problem_spec`, safeguarding pipe-containing math (`P(B|A)`, `|x|`, `\{x|...\}`), and grading formula LHS unwraps and `\\[4pt]` matrix rows end-to-end (`step_scaffold_runtime.py`).
- **Offline Sandbox CSP & Local Admin Auth Hardening**: Enforced strict `NON_KIT_SANDBOX_CSP` (`connect-src 'none'; form-action 'none'; base-uri 'none'`) ahead of `<head>` while stripping attacker `<meta http-equiv="content-security-policy">` tags in `iframe-html.ts`, and recognized `local:<id>` single-user principals strictly when `!auth.enabled` (`auth.ts`, `useModelSetupAccess.ts`).

---

## [v1.2.0] — 2026-12-14

### Interactive Teaching Microcards & Visual Self-Heal Loop
- **On-Demand Teaching Microcards (`lucern-card`)**: Added model-tier & intent-gated inline teaching microcards (`misconception`, `stop_think`, `quick_check`) delivered via Zone-B runtime snapshots (preserving Zone-A KV-cache stability), paired with LaTeX/JSON-safe dual Python/TypeScript parsers (`microcard_gating.py`, `teaching-microcards.ts`), interactive `TeachingMicrocard` UI, and `TurnPostActionBar` duplicate-bar suppression.
- **Passive Slider State & Sandbox Blank-Canvas Self-Heal**: Added passive observed visual parameter state streaming (`ObservedVisualStateChip`, `visual-state-store.ts`), early sandbox runtime/blank-canvas health probing (`dt:visualize-health`), single-attempt silent self-heal via `/api/chat/btw` (`__lucern_visual_repair__`, `visual-self-heal.ts`), and unified deterministic HTML boilerplate & legacy CJK font sanitization (`normalize_html_boilerplate`).
- **Whiteboard In-Place Interrupt Q&A & 2D Geometry Deconflict**: Added collapsible inline `/btw` Q&A cards anchored under active whiteboard frames (`WhiteboardInlineQaCard`, `WhiteboardLectureStage`) and a pure-Python deterministic 2D geometric conflict detector (`whiteboard_conflicts.py`) covering bounding-box overlap, Liang-Barsky segment-box crossing, and viewBox edge clipping.

### 30 Textbook Edition Views & Mastery Path Switcher
- **30 Clean-Room Textbook Edition Routes & Projection**: Exposed `/api/v1/stem-atlas/editions`, `/api/v1/stem-atlas/subjects/{subject_id}/editions`, and `/api/v1/stem-atlas/subjects/{subject_id}/editions/{edition_id}/outline` across all 10 STEM subjects (30 textbook editions), with `include_units=false` outline payload trimming (-56.5% on `h_math`) and strict alias/progress isolation.
- **Mastery & Catalog Edition Switcher UI**: Added `TextbookEditionOutlinePanel`, per-subject persisted edition preferences (`edition-preference.ts`), and cross-workspace `?edition=` handoff between Catalog and Mastery topic pages.

### Deterministic UX Polish & Multi-Model Cloud Hardening
- **KaTeX `%` Escaping, Code Verification Badges & Review Polish**: Added idempotent literal `%` escaping in math spans (`katex-config.ts`), `CodeVerificationBadge` presentation for Python-verified derivations, adaptive turn micro-check capsules, and FSRS review workbench polish.
- **2026 Reasoning-Model Headroom (`>= medium` Floor) & Negated Redraw Gating**: Recognized `gemini-4-*` (`TIER_FRONTIER`) and `deepseek-v4*` in `model_tier.py` and `reasoning_params.py` with a strict `>= medium` reasoning intensity floor (preventing HTTP 400 from `"minimal"` and avoiding silent `"low"` downgrades), expanded `/btw` and visual self-heal token/timeout headroom with budget-expansion rescue, and hardened `inline_gating.py` against multi-modifier Chinese visual negations (e.g. `不用重新画图`).

---

## [v1.1.1] — 2026-12-13

### Desktop Hot-Switch & First-Paint Hotfix
- **Eliminate `WebContentsView.setVisible(false)` First-Paint Deadlock**: Revealed the active `WebContentsView` and applied window bounds immediately after navigation completes inside `openContent` `paint()` (`dt-src/apps/desktop/src/main.mjs`), eliminating the 24-second `No usable desktop frame during first paint` timeout caused by Chromium reporting `innerWidth = 0` and parking `requestAnimationFrame` on hidden views during in-process runtime hot-switches, auto-rollbacks, retries, backup restores, and non-splash launches.
- **Stop Rollback Self-Quarantine Loop**: Prevented `boot()` from creating redundant self-backups or self-quarantining transactions (`previous === candidate`) when rolling back to the already-active `builtIn` runtime after a failed staged update.
- **Force Installer Upgrade from Older Shells (`minShellVersion: 1.1.1`)**: Raised `MIN_SHELL_VERSION` to `1.1.1` (`runtime-compatibility.mjs`) so existing `v1.0.3`–`v1.1.0` shells automatically upgrade via the Windows NSIS `/UPDATE` installer instead of entering the legacy shell's hot-switch deadlock.

---

## [v1.1.0] — 2026-12-13

### Human Tutor Voice & Inline Interactive Visuals
- **Natural Tutor Voice Reshaping**: Retired bureaucratic templates, forced 75-character openers, `[原文]/[推导]/[补充]` mechanical prefixes, and interrogative boundary drills across `agentic_chat.yaml`, `reading.yaml`, `pedagogy_policy.py`, and `explanation_router.py`; elevated `persona_style` above `pedagogy_policy_base` while preserving KV-cache Zone A prefix stability, `[p.N]` PDF citation fidelity, prompt-injection immunity, and explicit Guardian `strict_lock` enforcement (`tutor_voice_visuals_eval` 20/20).
- **Inline Interactive Visuals in Ordinary Chat**: Added on-demand two-step `visualize_guide` + `show_inline_visual` tools with Model-Tier Gating (`inline_gating.py`, protecting local 7B–14B models and blocking text-only/overdraw turns), lifted prose-vs-visual mutual exclusion with SQLite persistence (`InlineVisualCard.tsx`), added streaming loading skeletons (`inline_visual_drafts.py`), right-pane `visual_artifact` pinning (`SessionViewerPanel.tsx`), and sanitized `window.sendPrompt(text, state?)` live-parameter follow-up bridging across Chat, Reading, Video Study, and Mastery workspaces.

### UX Pruning, Study Loop Polish & Progressive Step Reveal
- **UX Pruning Wave 1 & `/co-writer*` Retirement**: Hoisted overdue (`>= 30`) rescue actions above Today's Review (`TodayReviewTab.tsx`), moved secondary reminder/staged strips below primary hero controls, folded developer parser knobs into `<details>` (`DocumentParsingSettingsSection.tsx`), removed 1-second clipboard polling (`OnboardingLaunchpad.tsx`), and cleanly redirected legacy `/co-writer*` routes to `/notebooks`.
- **Photomath-Style Progressive Step Reveal & Same-Day Drill Recovery**: Added progressive step-by-step reveal in `StepScaffoldCard.tsx` (both L0 Worked Demo and Zero-Shame worked example panels), hoisted one-click wrong-answer isomorphic transfer above collapsed diagnosis details (`ReviewFeedback.tsx`), added `motion-reduce:animate-none` guards (`TurnMicroCheckBar.tsx`), and fixed `socratic_drill.py` `ON CONFLICT DO UPDATE` so reading-drill mistakes are due the same day.

### STEM Mastery Atlas Calibration & Curriculum Reliability
- **L2 Diagnostic Bank Bridge & Biology Verifier Hardening**: Bridged calibrated STEM bank items into `diagnostic_templates.py` and `stem_placement.py` (reducing 8 calibrated subjects' generic fallback to `0/3,296`), and hardened `biology.py::_check_calvin_answer` so numbered multi-clause compound options (`①…②…③…`) cannot falsely pass on a single shared shift keyword (20-seed QG-1..QG-7 36/36 PASS).
- **Clean-Room Multi-Edition Textbook Chapter Views**: Added Apache-2.0 clean-room `edition_views/` covering 30 textbook editions across all 10 STEM subjects (12,231 projections with 100% bijective coverage of all 3,992 canonical `sub_kc_id`s, zero heavy cold-start imports).
- **Uncalibrated AP/MIT Course Removal**: Removed the 4 uncalibrated international open courses (`intl_ap_calc_bc`, `intl_ap_phys_c`, `intl_mit_linalg`, `intl_mit_prob`), deleted `intl_bindings.json` and `generate_g6_intl_bindings.py`, hid the Mastery Course Hub international tab (`-430` lines) and Playground `Intl` filter (`10` calibrated CN flagship units), updated `asset_sync_manifest.json` (`8/8` verified) and `intl-open-core-v1` (Apache-2.0 Master Craft Pattern shell preserved, `--distribution-profile open-core` `errors=0`), and kept empty/404 OpenAPI compatibility shells with refreshed `router_index.json` and `openapi.json`.

---

## [v1.0.4] — 2026-12-13

### All 9 Engineering Audits Closed — Final P1 & Tier-1 P2 Hardening
- **Document Hub, Vector Indexing & Web-Source Integrity (Audit #9 Pack 4B — Final 4 P1s + 4 P2s)**: Serialized unified book publication and resumed verified vector slab batches & imports safely (`doc_hub/ingest.py`, `doc_hub/unified_book.py`, `rag/vector_slab.py`, `web_source/sync.py`), while eliminating 4 pre-existing `numpy` cold-start leaks across ingestion/RAG modules.
- **Agent Loop, Multi-Provider Protocols & Structured Retries (Audit #7 & #3 Pack P2-A)**: Hardened structured retry validation, reply language enforcement (`core/response_languages.py`), unified turn error mapping (`services/llm/turn_errors.py`), provider protocol parsing across OpenAI/Anthropic/Azure/Responses, and streaming session recovery.
- **Async Reliability, Export & Workspace Safety (Audit #6 Pack P2-C)**: Added interrupted-answer recovery and draft/course-link preservation in Web UI (`en`/`zh` symmetric locale coverage), APKG hierarchical deck identity preservation, streaming page-by-page PDF extraction budgets, and safe short physical attachment filenames with legacy path backward compatibility.
- **Frontend Visual Polish & PDF VRAM Bounds (Audit #1 P2-01..P2-05)**: Lowered all `ui-debt-ratchet.json` debt caps with zero violations, bounded PDF page VRAM/paints (`pdf-vram-manager.ts`, `PdfPage.tsx`), unified desktop titlebar overlay capabilities (`shell-tokens.css`, `titlebar-overlay-capability.test.mjs`), and tightened reading/video filmstrip typography and KaTeX styling.

### Mastery Path Calibration — High/Junior Mathematics & High School Biology (Boost 4 & Boost 6)
- **8/10 Subjects Certified at L3–L8 = 0**: Completed full L1–L11 calibration for High School Mathematics (`h_math`, 2,240 → 0 tickets), Junior Mathematics (`j_math`, 391 → 0 L3–L8 tickets), and High School Biology (`h_bio`, 2,074 → 0 L3–L8 tickets) — bringing 8 of 10 STEM Atlas subjects (`h_phys`, `j_phys`, `u_calc`, `u_linalg`, `u_prob`, `h_bio`, `h_math`, `j_math`) under zero-exemption hard-blocking invariants (`invariants.py`), backed by 132 new permanent discipline redlines (`test_atlas_bio_calibration_invariants.py`, `test_atlas_math_calibration_invariants.py`).
- **Offline Asset Hygiene**: Deterministically sharded `variants/h_bio_part01/02.jsonl.gz` within the 2.0 MiB repo-hygiene ceiling, tightened spaced inline math spans, and refreshed `asset_sync_manifest.json` (`sync_cloud_assets.py --tier 1,2 --check` 9/9 verified).

### Windows In-App Updater UX & Release CI Hygiene
- **Visible Progress & Instant Relaunch on Windows Updates**: Added `/UPDATE` mode in `installer.nsi` (auto-skipping wizard Directory/Finish pages directly to a live native progress bar with `SetAutoClose true`), launched the newly committed `Lucern.exe` **before** deleting the old backup tree in `$BackupDir` (eliminating the 40–60s post-upgrade pause), and switched `update-handoff.mjs` from silent `/S` to visible `/UPDATE /AUTOSTART` while preserving headless `/S` CI smoke behavior.
- **CI Trigger Hygiene**: Removed duplicate `push: branches: [main]` trigger from `.github/workflows/desktop-release.yml` so desktop builds trigger cleanly on releases, PRs, and manual `workflow_dispatch`.

---

## [v1.0.3] — 2026-12-12

### Desktop Updater, Windows Installer & Embedded Learning Browser (Audit #9)
- **Fail-Closed Desktop Update & NSIS Hardening**: Sealed `minShellVersion` inside signed runtime manifests, verified downloaded assets against exact confirmed release metadata, replaced silent fallback with explicit quarantine/rollback diagnostics, and fixed Windows NSIS installer upgrade handoff so existing installations upgrade cleanly without destroying the installed binary or desktop shortcut.
- **Embedded Learning Browser & Sidecar Isolation**: Isolated per-episode sidecar sessions (`BrowserStudySidecar.tsx`), fixed subtitle/transcript cursor paging and deduping, guarded automatic keyframe capture against stale navigation/board generations, bounded sidecar draft quotas, and preserved pending drafts across transient load failures.
- **Clipper, Lab Snapshots & Ingestion Pipeline**: Added atomic idempotency guards for web clipper captures (`clipper_idempotency.py`), surfaced corrupted/over-quota interactive lab snapshots with explicit blank-lab recovery, and hardened web-source ingestion, file-library deduplication, and parse-cache artifact validation.

### Backup, Migration, Sync, Family Profiles & Access Control (Audit #8)
- **Upgrade Backup & Restore Integrity**: Bound upgrade rollback transactions to verified `core-state-v2` snapshot identities (`backup-maintenance.mjs`, `main.mjs`), unified upgrade backup retention with `disk-gc.mjs` under shared restore/GC leases, and prevented partial or stale snapshot reuse.
- **WebDAV Sync & Offline Pocket Queue**: Introduced monotonic SQLite review-clock triggers across all practice/assessment/migration writers, guarded offline Pocket queues against silent overflow/ownership ambiguity, and added explicit incomplete-sync recovery telemetry.
- **Family Profiles & Workspace Grant Isolation**: Enforced fail-closed profile history detection and principal-generation fencing across chat drafts and OIDC/session handoffs, protected shared/assigned reading materials from destructive state deletes (`material_copies.py`), and added revision-conflict checks for grant updates.

### Pedagogy, Cognition & Honest Mastery Engine (Audit #5)
- **FSRS, SymPy Verifiers & Exam Evidence**: Hardened FSRS-6 parameter fitting and retest gating across multi-textbook materials, verified official exam paper/page locators before opening source PDFs, and isolated mistake triage, matrix loads, and prefetching by active scope.
- **Scoped Learner Profiles & Recording Safety**: Replayed strictly scoped verified evidence for learner cognition/memory projections, enforced fail-closed recording error handling, and eliminated stale cross-scope preference leakage while maintaining zero heavy cold-start imports.

### Cold-Start, Async Task Lifecycle & Export Reliability (Audit #6)
- **Bounded Navigation & Lazy Voice/ASR**: Added bounded paginated sidebar session queries (`useSidebarSessions.ts`) and lazy local voice/ONNX probes (`voice/probes.py`), eliminating eager cold-start imports and unbounded initial loads.
- **Async Media & Export Integrity**: Hardened local ASR job lifecycle cancellation/polling, live WAV transcription deduping (`persist` fencing on material-bound cues), GitHub source path containment, partial Anki/practice import coverage disclosures, and SQLite write-integrity checks.

### Agent Loop, Multi-Provider Protocols & Vision OCR Pipeline (Audit #7)
- **Provider Protocol & Agent Loop Resilience**: Hardened multi-provider tool/streaming protocol normalization, error classification, and agent turn recovery across OpenAI/Anthropic/Gemini/local endpoints.
- **Reading Vision & Region Patch Pipeline**: Preserved page-local OCR text and region decisions across reloads, isolated region patch failures, and tightened scanned PDF vision fallback boundaries.

### Mastery Path Calibration — University Mathematics (Boost 3)
- **Full L1–L11 Authoritative Calibration**: Completed full calibration across Calculus (`u_calc`, 12 units), Linear Algebra (`u_linalg`, 10 units), and Probability & Statistics (`u_prob`, 11 units), upgraded deterministic STEM Atlas invariants (`invariants.py`, `test_stem_atlas_invariants.py`), and verified `asset_sync_manifest.json` integrity with zero regressions across the remaining 7 subjects.

---

## [v1.0.2] — 2026-12-12

### Security, Update Pipeline & Data Integrity
- **Plan 2 Parallel Runtime Hot-Switch & Atomic Staging**: Eliminated archive extraction TOCTOU via single-FD double-hash verification (`runtime-archive.mjs`), added typed staging error codes (`SIGNATURE_FAILED`, `HASH_MISMATCH`, `MANIFEST_INVALID`, etc.), and bound transaction commits strictly to positive first-paint health proofs (`X-Lucern-Health-Proof`).
- **Explicit Onboarding Clipboard Consent**: Removed bare UUID auto-discovery and silent clipboard transmission during onboarding; API keys detected from clipboard now require an explicit trusted-click confirmation banner (`HMAC` fingerprint + preload `event.isTrusted` verification) before any external probe or persistence.
- **SQLite Main-Data Reliability & Windows Process Ownership**: Added restore/GC exclusive lease and streaming SHA-256 stage manifests (`backup-orchestrator.mjs`), separated busy SQLite locks from true corruption in preflight diagnostics (`sqlite_preflight.py`), bound Windows child process ownership to the desktop supervisor via Win32 parent handle + creation time (`owned_process.py`), and fixed the `doc_hub` layering cycle via `deeptutor/core/book_contracts.py`.
- **Wiki First-Time Sync Protection (`C01`)**: Protected handwritten user notes during initial bidirectional/pull Obsidian mirror syncs when no common baseline exists (`obsidian_mirror.py`) — divergent notes or missing user fences now emit unique `.conflict-*.md` snapshots without silently overwriting either copy.
- **Release Compliance & Supply-Chain Polish**: Fixed `scan_optional_video` `NameError` and out-of-loop `av` codec inspection in `dt-src/scripts/check_licenses.py`, tightened default permissions in `.github/workflows/repository-hygiene.yml` and `.github/workflows/desktop-release.yml`, and updated `pypdfium2` CC-BY-4.0 disclosure in `THIRD_PARTY_NOTICES.md`.

### RAG, Scanned Textbooks & Streaming Reliability
- **Scanned PDF & Citation Precision (`B-01`..`B-10`)**: Hardened turn cache keys, separated section locators from 1-based physical PDF pages (eliminating false 422 page image fetches on chapter-level citations), isolated page-level OCR failures, bounded per-turn web search fan-out, and aligned abstention calibrator features.
- **LLM Streaming & Terminal Accounting**: Blocked post-output replay retries, enforced single terminal usage-frame accounting, and hardened cancellation and local `llama` supervisor cleanup.

### Frontend UX, Reading Ergonomics & Accessibility
- **Modal Focus, Subject Focus & Settings Safety (`P0-01`..`P0-04`)**: Unified upload flows onto the shared focus-trapped `Dialog`, converted the top-bar subject selector to a pure in-place filter with an explicit course navigation action and race guard, added rollback + exact retry on default textbook save failures, and unified the 1200px docked reader breakpoint.
- **Reading Studio, Library, Lab & Contrast Overhaul (`P1-01`..`P1-16`)**: Slimmed the reading companion composer (150–180px), enlarged the resizable split-pane touch target, achieved WCAG AA alpha-composited citation contrast in both light (`14.52:1`) and dark (`12.75:1`) themes, lifted library first-fold visibility, kept interactive math lab plots unobstructed while editing expressions, and unified block math rendering.

### Mastery Path Calibration (Boost 1 + Boost 2)
- **Foundation Gates & Dual-Stage Physics Calibration**: Introduced deterministic STEM Atlas invariants (`deeptutor/learning/atlas/invariants.py`, `audit_mastery_all10.py`), cleared 2,717 polluted L8 entries across all 10 subjects, repaired L11 interactive labs and L1 bindings, and completed full L3–L8 authoritative calibration across High School Physics (`h_phys`: 2,547 -> 0 findings) and Junior High Physics (`j_phys`: 386 -> 0 findings) with 98,840 KaTeX strings verified clean.

---

## [v1.0.1] — 2026-12-06

### Fixed (Stability, Cold-Start & UX Polish)
- **Mastery Pipeline P0 Fix**: Fixed `find_knowledge_point` tuple unpacking in `deeptutor/capabilities/mastery/pipeline.py` so STEM Atlas review and dialogue turns no longer crash with `'str' object has no attribute 'id'`.
- **Settings Response Tolerance**: Updated nullable legacy snapshot fields in `billing` and `study_duration` response schemas (`T | None = None`) to eliminate 500 `ResponseValidationError` logs on legacy databases.
- **Cross-Workspace Course Deduplication**: Added `atlas_subject_id` idempotency in `from-atlas` / placement commit and non-destructive deduplication in course list aggregation (always preserving paths with `completed_kps > 0`).
- **Sub-120 ms Review & Diagnosis Cold Path**: Added lightweight `get_subject_module_summaries()` in `AtlasRegistry` (reading only index + curriculum plans without parsing 121 unit JSON files), bounded concurrent workspace aggregation (`Semaphore(4)`), memoized SQLite schema init, WAL-signature caching (`60s` TTL) on `get_subject_diagnosis_multi`, and non-blocking SWR hydration in `ReviewSubjectDiagnosisPanel.tsx`.
- **Faster Desktop Cold Start**: Removed redundant serial `netstat` calls in `fast-start.cmd`, added stepped `waitForBackendHealth` polling (`20ms -> 40ms -> 70ms`) in `attached.mjs`, added low-priority warmup in `/health/desktop-home-ready`, and persisted non-sensitive `llm-options` SWR snapshots so `/chat` renders the composer immediately on first frame.
- **KitLabIframe Auto-Resize**: Replaced capped `max-h-[720px]` iframes in `WhiteboardLectureStage.tsx` with controlled `KitLabIframe` listening for `lucern-kit-height` (`340px–2400px`) and syncing `lucern-theme` without clipping expanded takeaways.
- **Airy 3-Column Prerequisite Tree & Outline Sync**: Reduced top header stacking (`+90~120px` lift), auto-collapsed generic `focus.reason_zh`, added `pb-10` bottom buffer and collision-free card metadata rows in `ThreeColPrerequisiteTree.tsx`, and cleaned outline math escapes in `MasteryStudy.tsx`.

### Added (Visual Quality Gate & Full Asset Activation)
- **Deterministic `diagrams_v2` Visual Quality Gate**: Added `validate_diagram_v2_visual_quality()` and `require_visual_quality=True` default filtering in `offline_tutor_store.py` (blocking XML errors, unresolved `{param}` / raw LaTeX leaks, `< 4` primitives, open non-closed scatter lines, parallel ghost lines, and `<text>` collisions), paired with 3-tier whiteboard priority (**Kit v2 Lab > Quality-Gated SVG > Declarative React Micro-Chart**).
- **Zero Empty-Shell Cloud Asset Activation**:
  - Exposed 6 typed enrichment & international endpoints under `dt-src/deeptutor/api/routers/learning/mastery_enrichment_routes.py` (KP enrichment, unit boss & textbook slices, 177 bridge micro-lessons, 4 Apache-2.0 international courses & English whiteboards, and traversal-guarded `.opus` whiteboard audio).
  - Wired `kaoyan_enrichment`, quality-gated `diagram_svg` fallback, and 3,291 multi-context `variants` into `StepScaffoldRuntime` and `StepScaffoldCard.tsx`.
  - Added international catalog browsing in `learning/mastery/page.tsx`, bridge/boss drawers in `ThreeColPrerequisiteTree.tsx` / `MasteryStarMap.tsx`, and `.opus` playback rate controls (`0.85x / 1.0x / 1.25x`) in `WhiteboardSubtitleBar.tsx`.
  - Locked zero empty shells with `dt-src/tests/invariants/test_offline_packs_zero_empty_shells.py`.
- **Audit & Docs Overhaul**: Added `dt-src/scripts/audit_diagrams_v2_quality.py`, `docs/audits/2026-12-06-diagrams-v2-quality-report.json`, and `docs/audits/2026-12-06-v1.0-milestone-audit.md`; rewrote `README.md` and `README_EN.md` with zero legacy residues.

---

## [v1.0] — 2026-12-05 (`87c89546`, `LUCERN_V1_0_COMPLETE_SEALED`)

### Added
- **Batch 5 (Local-First Polish & Multimodal Delivery)**:
  - Tier-3 asset path resolver (`asset_path_resolver.py`), local pack installation hooks, and Tier-2 offline pack hydration (`asset_sync_manifest.json` + `sync_cloud_assets.py`).
  - MinerU line OCR cache, `< 50 ms` cheatsheet rendering, VLM L1–L4 fallback, and 1,000-page textbook PDF benchmark.
  - 2x infographic export, Pocket FSRS flashcards, local vision drawer, and 5 desktop UX hotfixes (whiteboard scroll, formula fit, PDF OCR, minimal `/chat`, SWR cheatsheet).
- **Batch 4B (Interactive Lab Overhaul)**:
  - Upgraded 64 + 15 = **79 Ciechanowski-grade Kit v2 interactive labs** (`html_templates.py` + `html_templates_extra15.py`) with 158-view light/dark visual QA.
- **Batch 4A & Batch 3 (Pedagogy, Whiteboard & Honest Mastery)**:
  - Pure-React dot-grid whiteboard stage (`WhiteboardLectureStage.tsx`), 7 declarative micro-charts, and 1,212 offline whiteboard decks.
  - Three-column prerequisite tree (`ThreeColPrerequisiteTree.tsx`), Sugiyama prerequisite star map (`MasteryStarMap.tsx`), 4-in-1 study schedule, FSRS-6 + BKT honest mastery & diagnosis workbench.
- **Batch 2B (Unified IA & Zen Reading)**:
  - Single-source 5-item navigation, split-first `/chat`, zen practice stage, 3-tier Socratic guidance, and A4 printable cheatsheets.

---

## [v0.95] — 2026-11-26 (Post-Phase-0 Waves 0.5–6 & Cloud Asset Hydration)

### Added & Hardened
- **Headless Core & Typed Contracts**: Separated zero-dependency headless learning core, generated strict OpenAPI / TypeScript contracts across browser/admin/internal surfaces, and added deterministic 3-split holdout evaluation gates (`deeptutor.eval.holdout_gate`).
- **10-Subject STEM Atlas v2**: Scaled from legacy V1 nodes to 10 subjects, 121 units, 1,212 topics, and 3,992 atomic KCs with 257+ deterministic STEM verifiers (`SymPy`, `math_verify`, `stem_verifiers`).
- **Large Textbook & Academic Writing**: Added range-paged 700–1,000p PDF reader, editable Word OMML formula export, bilingual lexical + vector hybrid retrieval, and Electron 45 official desktop packaging (`dt-src/apps/desktop/`).
- **Tier-1 Calibrators & Cloud Hydration Prep**: Hydrated `ocr_bucket_calibrator.json`, `offloading_guard_calibrator.json`, and `model_hub_capabilities.json` (14 benchmarked local/edge models including `Lucern-Tutor` and `Lucern-VL`).

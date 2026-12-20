# Lucern · 澄灯 工程术语

跨层排查时先明确当前对象。来源、检索、持久化与计费字段由数据层维护，界面层维护面向用户的称谓。两者变更时交叉验证。以下锚点均相对应用源码。

**资料身份 · material / revision**
- 定义：资料 ID 指向一份保存的资料；修订号区分同一份资料的不同解析结果。
- 反例：两个同名视频、两次打开同一 URL，都不能单凭标题判断是否同一份学习内容。
- 实现：[阅读目录](deeptutor/reading/catalog_store.py)、[视频身份与来源版本](deeptutor/reading/video_citations.py)。

**合集与会话 · workspace / session**
- 定义：合集组织资料，学习会话保存对话，多个合集可引用同一份资料。
- 反例：导入已有视频就新建一个学习会话，会丢掉“继续上次学习”的入口。
- 实现：[阅读目录](deeptutor/reading/catalog_store.py)、[工作区接口](web/lib/reading-workspace-api.ts)。

**检索范围 · scope**
- 定义：对当前书、章节、所选资料或网络等来源的选择，可有明确页码范围。
- 反例：未提供页界的章节请求不能假定为任意完整章节。
- 实现：[SearchScopePayload](web/lib/search-scope.ts)。

**物理页与印刷标签 · page index / physical page / printed label**
- 定义：PDF 索引从零开始，阅读器物理页从一开始；印刷标签可重复、缺失或为罗马数字。
- 反例：把某一本教材的前置页数直接作为所有书的偏移。
- 实现：[SourceRef 与原始页](deeptutor/services/rag/source_pages.py)、[引用卡投影](web/lib/citation-sources.ts)。

**证据矩形 · bbox / coordinate space**
- 定义：矩形必须带坐标空间和形状。视觉切片使用 0–1000 坐标，PDF 点坐标以实际视口为准。
- 反例：在未知单位时直接用 697 和纸张宽 612 比较；把右下角当成宽高。
- 实现：[bboxRects / fitsGrid](web/components/reading/PdfDocumentView.tsx)。

**候选、最终排名与发表引用 · candidates / ranking / citation**
- 定义：检索取得候选，排序和上下文选择决定哪些证据送给模型，最终答案可引用其中一部分。
- 反例：召回了正确页就认定模型发表的每条解释都有依据。
- 实现：[证据最终排序](deeptutor/services/rag/pipelines/llamaindex/evidence_runtime.py)、[检索评测](deeptutor/services/rag/eval/metrics.py)。

**视频定位与学习进度 · source anchor / saved position**
- 定义：时间引用定位一段证据；保存的观看位置表示用户继续学习的起点。
- 反例：回看引用时把短暂跳转无条件覆盖为最近学习位置，或把第 3 条字幕显示成第 3 页。
- 实现：[视频引用](deeptutor/reading/video_citations.py)、[播放器控制](web/lib/video-player-controller.ts)。

**已确认用量 · provider usage / unresolved call**
- 定义：调用启动、服务商报告 token 用量和按价格快照估算的钱数是三项记录。缺失用量可保留未确认状态。
- 反例：取消了请求就记零费用，或同一调用收到两次用量就记两笔。
- 实现：[UsageLedger](deeptutor/services/llm/usage_ledger.py)、[流结束计费测试](tests/services/llm/test_stream_terminal_accounting.py)。

**系统配色与正文 · system palette / prose font**
- 定义：系统浅/深模式各选择一个具体主题，学习正文另有字体偏好。公开登录页设置只读取基础主题、界面语言及回答语言。
- 反例：把“跟随系统”配给系统浅色槽会形成递归，或把个人字体偏好送入公开启动配置。
- 实现：[偏好解析](deeptutor/services/settings/interface_settings.py)、[设置路由](deeptutor/api/routers/settings.py)。

**开发技能与产品技能 · repository skill / learner capability**
- 定义：项目内 .agents/skills 服务于开发审查。学习者调用的能力由应用的能力协议和注册表管理。
- 反例：把工程调试、故障试验或外发点盘点直接作为学习客户端功能发布。
- 实现：[工程技能索引](AGENTS.md)、[应用能力协议](deeptutor/core/capability_protocol.py)。

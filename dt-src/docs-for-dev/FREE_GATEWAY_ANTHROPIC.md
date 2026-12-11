# 本机免费网关的 Anthropic Messages 接口（B38）

已启用的本机免费网关支持 `POST /v1/messages` 的文本和客户端函数工具子集。
它仍使用已授权的 Kilo 免费模型及同一 Chat transport，**不提供 Claude 模型**。
请求中的 model 必须是当前官方免费目录中已核价、能力匹配且允许使用的实际 ID。
不会将 `claude-*` 名称偷偷映射到其他模型，也不会回退付费模型。

## 连接与范围

使用设置页生成的本机密钥。旧客户端可用 `x-api-key`，当前官方 Python SDK
2.3.0 使用 `Authorization: Bearer`；每次只允许一种凭据头，重复或同时发送两种
会被拒绝。两者都只在本机校验，绝不转发上游。API version 接受 `2023-06-01`
和 `2026-10-21` 的此处列出的共同子集，其他版本和 beta 特性明确拒绝。

Anthropic SDK 的 `base_url` 应是本机 listener 根地址，**去掉设置页 OpenAI
base URL 末尾的 `/v1`**，SDK 自己添加 `/v1/messages`。`/v1/models` 仍为原有
OpenAI 格式/Bearer 接口，不宣称兼容 Anthropic Models API。

| 能力 | 行为 |
| --- | --- |
| 文本与多轮 | system 字符串/纯文本块；user、assistant 文本；相邻同角色合并；可回传 SDK `Message.to_param()` |
| 客户端工具 | 自定义 name/input_schema/description/strict；tool_use 与完整匹配的 tool_result；不执行工具、不开放应用工具 |
| 错误工具结果 | `is_error: true` 转为 Chat tool content 中显式 JSON 错误标记，保留原文 |
| 工具选择 | auto / any / tool / none；disable_parallel_tool_use 转为真实 Chat 参数，模型必须声明支持，不能为了通过而丢掉约束 |
| 流式文本 | message_start、content_block_start/delta/stop、message_delta、message_stop；文本逐片输出 |
| 流式工具 | 复用 B37 有界累积，工具 id/name/arguments 可分片；身份完整且终态后再发 tool_use/input_json_delta，文本块排在工具块之前 |
| 终止 | stop→end_turn，tool_calls→tool_use，length→max_tokens，content_filter→refusal；断流发送 error，不发送伪成功 message_stop |
| 取消/撤销 | 关闭客户端流释放上游连接；轮换密钥/禁用网关取消活跃任务；和 Chat/Responses 共用并发限制 |
| 请求选项 | max_tokens 必填；兼容层可映射 temperature/top_p（SDK 2.3.0 已不提供对应普通参数），均继续做模型能力检查 |

明确拒绝：assistant 末尾 prefill（Chat 无等价续写保证）、非空 stop_sequences
（Chat 不保证返回具体命中的序列）、图片/音频/文档、思考签名、缓存控制、服务端
工具、非空引用、持久化和未知选项。工具历史缺项、重复 id 或未完成组插入新回合
会在外发前返回 Anthropic 形状的 400 错误，不会悄悄删掉这些字段。

## 计量来源

网关只有一条逐次物理请求账本。计数来自实际免费上游，不是 Anthropic 分词器：

- 非流响应的 `deeptutor_usage_source` 为 `provider_reported` 或 `estimated`。
- SSE 的 message_start usage 为零占位，事件扩展明确 `pending`；不要将其当最终值。
- 最后的 message_delta 含累计 input_tokens/output_tokens 及同名来源扩展；缺上游
  usage 时使用现有账本估算并标记 `estimated`，不新增模型请求。
- 官方 SDK 2.3.0 已实测 get_final_message 更新非零累计输入/输出，但不会把未知
  扩展从 delta 合并到 Message。其 Message 扩展固定提示 `see_final_message_delta`，
  客户端须从最后 delta 读取来源，不能仅凭整数就宣称是上游报告的计数。
- 上游给出可靠 cache-read 细分时，普通 input_tokens 扣掉该项，另列
  cache_read_input_tokens，避免按 Anthropic 的合计规则重复计算；不编造缓存创建量。

`POST /v1/messages/count_tokens` 返回明确 400：
`official_token_counting_unavailable_no_model_request_made`。没有调用官方分词器、
额外模型或隐形付费服务；该端点也不返回未经标注的估算值。

## Python SDK 示例

```python
import os
from anthropic import Anthropic

client = Anthropic(
    base_url=os.environ["DEEPTUTOR_LOCAL_GATEWAY_URL"].rstrip("/").removesuffix("/v1"),
    api_key=os.environ["DEEPTUTOR_LOCAL_GATEWAY_KEY"],
    max_retries=0,
)
with client.messages.stream(
    model=os.environ["DEEPTUTOR_FREE_MODEL"],
    max_tokens=512,
    messages=[{"role": "user", "content": "Explain a simple concept."}],
) as stream:
    source = "pending"
    for event in stream:
        if event.type == "text":
            print(event.text, end="")
        elif event.type == "message_delta":
            source = event.deeptutor_usage_source
    final = stream.get_final_message()
    print(final.usage.input_tokens, final.usage.output_tokens, source)
```

`max_retries=0` 防止 SDK 自行重发；默认 SDK 重试属于客户端行为。网关仍只按已有
显式选择在输出前最多切换一次，不因 429 或部分输出重发。

网关相关的 341 项回归和另行运行的 54 项网络回归通过。官方 SDK 2.3.0 与
httpx2 2.16.0 在本机回环连接中完成同步、异步和流式验证，故障场景使用可控上游。

2026 年 11 月 18 日实测了一个完整教材工具回合。官方 Anthropic Python SDK 连到本机
Messages 接口，实际回答来自 Kilo 免费目录的 `baidu/ernie-5.5-flash-preview:free`。
先由模型请求公开概率讲义第 37 页，客户端读取真实 PDF 并原样回传，随后流式回答给出
取到红球的概率 7/18、已知取到红球时来自甲盒的概率 4/7，并引用第 37 页。
两次调用共 7.04 秒，模型分别报告 176 和 758 token，当时的价格快照合计 0 美元。
第二次的最终消息含 324 个输入和 434 个输出 token，末尾的 `message_delta` 标明
`provider_reported`。关闭网关后重新打开隔离账本，两笔合计 934 token，待结算为 0。

协议依据：

- https://platform.claude.com/docs/en/api/messages
- https://platform.claude.com/docs/en/build-with-claude/streaming
- https://github.com/anthropics/anthropic-sdk-python

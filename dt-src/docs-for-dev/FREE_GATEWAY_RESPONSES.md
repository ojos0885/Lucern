# 本机免费网关的 Responses 接口（B37）

已显式启用的本机免费网关增加 `POST /v1/responses`。它将请求转换为同一条
Chat Completions 上游请求，复用本机 Bearer key、管理员所有者校验、模型零价及
能力筛选、并发限制、撤销、取消和逐次 usage 账本。没有新付费回退，也不执行客户
端声明的函数。网关不会读取教材、会话或应用模型凭据来补全客户端输入。

## 支持范围

| 能力 | 行为 |
| --- | --- |
| 文本输入 | 字符串；user / assistant / system / developer 消息；input_text；已返回的 output_text 历史 |
| 文本输出 | Response 对象、assistant message、output_text；Python SDK 的 `response.output_text` 可用 |
| 函数工具 | Responses 扁平 function 定义转换为 Chat tools；auto / none / required / 指定函数；返回 call_id、name、arguments |
| 工具结果 | 客户端携带完整 function_call 和匹配的 function_call_output；支持同轮多个函数；不接受孤立结果或重复 call_id |
| 流式 | 文本逐片输出；函数元数据和参数有界缓冲至上游终态后发事件；created / in_progress、output_item、content_part、output_text、function_call_arguments、completed / incomplete / failed 与递增 sequence_number |
| 终态 | length / content_filter 映射为 incomplete；断流保留已出文本并给出 failed，不伪造 completed |
| 计量 | 上游 usage 转换为 input/output tokens；缺失时 wire usage 为 null，原账本单独标记估算，不凭空返回真实计数 |
| 选项 | instructions、temperature、top_p、max_output_tokens、parallel_tool_calls、text.format、reasoning.effort；仍须当前免费模型目录声明支持 |
| metadata | 只在本次响应回显，不转发上游、不持久化；最多 16 项 |

默认无状态，响应明确 `store: false`。允许省略 store 或显式传 false；显式 true
返回 400。`previous_response_id` / conversation、后台任务、自动截断、托管工具
（web/file search、MCP 等）、item_reference、图片/音频/文件等非文本输入均返回
OpenAI 错误信封，不会静默忽略或发送上游。首版不提供检索、删除、取消已存响应的
API；取消正在读取的请求请关闭 HTTP 流。输入中的函数结果必须带上对应函数调用。

上游 Chat 的工具 id、name、arguments 均可分片，Responses 没有 name.delta 事件。
因此首版将工具片段有界缓冲，在上游终态后给出完整身份和参数事件；文本仍实时
输出，Response 输出数组中先文本、后按 Chat index 排列的函数，不声称保留两者的
逐片时间交错顺序。未知上游 finish_reason、旧 function_call 字段、音频或 refusal
输出不作有损成功转换。未上报的缓存/推理细分 token 数按兼容格式置 0；这仅是
格式默认值，不能作为上游确实报告了零的证据，总量账本仍保留原 usage/估算区别。

## Python SDK 示例

```python
import os
from openai import OpenAI

client = OpenAI(
    base_url=os.environ["DEEPTUTOR_LOCAL_GATEWAY_URL"],  # 设置页显示的 /v1 地址
    api_key=os.environ["DEEPTUTOR_LOCAL_GATEWAY_KEY"],  # 仅本机网关 key
    max_retries=0,
)
model = os.environ["DEEPTUTOR_FREE_MODEL"]
response = client.responses.create(model=model, input="Explain a simple concept.", store=False)
print(response.output_text)

with client.responses.stream(model=model, input="Give a short example.") as stream:
    for event in stream:
        if event.type == "response.output_text.delta":
            print(event.delta, end="")
    final = stream.get_final_response()
```

`max_retries=0` 禁止客户端自行重发；SDK 的默认自动重试属于客户端行为，网关不能
将它误认作原请求的重试。网关仍只按已授权策略在首个输出之前最多切换一次，429
不在网关内重发。`responses.stream().get_final_response()` 在 SDK 2.54.0 中要求
completed 事件；遇到 incomplete/failed，应读取相应事件并处理，不应当作完整答案。

工具回合应将原始 input、`response.output`（可 `model_dump(exclude_none=True)`）
和 `{type: "function_call_output", call_id: ..., output: ...}` 一并作为下一次 input，
不要使用 previous_response_id。工具执行由客户端负责，务必按自己的权限验证调用。

## 验证边界

217 项网关回归覆盖同步和异步 OpenAI Python SDK 2.54.0、真实本机回环连接、
函数历史、交错参数片段、UTF-8 跨块、用量缺失、服务错误、授权、跨协议并发、断开及撤销。
另有 54 项网络故障回归通过。故障由可控上游模拟。

2026 年 11 月 18 日，标准 SDK 通过本机网关调用了 Kilo 目录中的免费模型
`baidu/ernie-5.5-flash-preview:free`。第一次请求返回函数调用，要求读取公开概率讲义
第 37 页。客户端从实际 PDF 读取该页，把原文和函数调用历史带入第二次请求。
模型流式给出取到红球的概率 7/18、已知取到红球时来自甲盒的概率 4/7，并引用了第 37 页。
SDK 收到 7 个文本增量和完成事件。两次请求共耗时 8.29 秒，包括本次目录查询和本机处理，
模型分别报告 289、831 token，当时的价格快照合计 0 美元。

网关关闭后，独立进程重新打开隔离账本，仍有两笔已完成、0 笔待结算，合计 1,120 token。
这次外部客户端调用没有创建学习会话。试验使用自拟 CC0 讲义，公开验收只记录模型、
页码、答案和汇总数字。实测覆盖上述模型和函数学习流程。其他模型随服务商目录变化。

协议依据：

- https://developers.openai.com/api/reference/resources/responses/methods/create
- https://developers.openai.com/api/reference/resources/responses/streaming-events
- https://github.com/openai/openai-python/blob/main/src/openai/lib/streaming/responses/_responses.py

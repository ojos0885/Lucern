# B44：已配置 Ollama 模型的学习准备情况

本批基于 `b971c8e21f57cfc9d598faaa2510a9828b673f66`，补充一个只读元数据入口。它不安装 Ollama、不下载或加载权重、不生成回答、不修改模型选择，也不把本机地址当成离线学习已经可用的证明。已有 Settings → Models 的连接与模型配置继续使用。

## Gemini 接线

管理员在已有 Ollama 模型详情中主动点击“检查本机准备情况”后调用：

```http
GET /api/settings/local-learning/readiness?profile_id=<已保存配置ID>&model_id=<已保存模型ID>
```

使用现有认证与设置 API 客户端。这里的 `model_id` 是目录记录的 `id`，不是服务商模型名称。接口只读已保存的配置，不读取未提交的表单或草稿；未保存时先沿用现有保存流程。不要在启动、自动预取或轮询中调用。

权限沿用现有 `/fetch-models`：仅管理员能探测本机连接。普通账号即使获得了该模型的使用授权，仍返回 403；本批没有新增本机连接管理或探测权限。此处“本机”是 **DeepTutor 后端所在机器**，不是远程浏览器所在机器。

响应有 `Cache-Control: no-store`。等待中禁用重复按钮；切换所选配置或模型后丢弃旧响应，用返回的 `profile_id`、`model_id` 对齐当前选择。技术错误不得显示为“未安装”，`service_unavailable` 只表示本次有界连接失败或超时。

| 字段 | 含义与展示边界 |
|---|---|
| `scope=backend_host`、`checked_at` | 观察位置及本次检查开始时间 |
| `status` | 见下表；不是学习验收结果 |
| `metadata.installed_entry` | 选中模型是否存在于该服务的目录；没有读到目录则为 `null` |
| `metadata.weights` | `declared_local`、`remote` 或 `unknown`；`declared_local` 仅表示服务声明了 GGUF、摘要和正大小，不是对权重文件的独立核验 |
| `metadata.model_kind` | 明确的 `completion` 声明为 `generation`；仅 embedding 为 `embedding`；语音声明为 `non_text`；其他为 `unknown`。不靠模型名称或共同的 causal 架构猜用途 |
| `metadata.digest`、`size_bytes` | 当前选中条目的合法摘要及逻辑大小；无效或缺失为 `null`，不等于 VRAM 占用 |
| `metadata.parameter_size`、`quantization` | 选中模型元数据中的简短声明，缺失为 `null` |
| `metadata.advertised_capabilities`、`advertised_tools` | `/api/show` 的目录声明；缺失为 `null`，明确没有 tools 为 `false`。不能据此启用工具 |
| `metadata.configured_tools_override` | 现有模型记录手工配置的 tools 布尔值；无覆盖为 `null`。接口不写此值，也不把它当成实测 |
| `metadata.advertised_context_length` | `model_info` 中一致的模型上下文声明；多值冲突为 `null` |
| `metadata.configured_context_length` | `/api/show` parameters 的一致 `num_ctx` 声明；不是当前分配证明 |
| `metadata.allocated_context_length` | 本批固定 `null`；没有加载模型或调用运行时占用探针 |
| `learning_readiness=not_verified` | 本批所有响应都未通过真实学习验收，不存在可显示“已就绪”的成功分支 |
| `tool_roundtrip=not_run`、`textbook_learning=not_run` | 没有运行工具回环或教材问答 |
| `offline_status=unknown` | localhost 可能转发云端，元数据不能证明无外发 |
| `reason_codes` | 安全机器码，不包含原始响应、服务地址、私钥、系统提示或模板 |

| `status` | 建议文案含义 |
|---|---|
| `service_unavailable` | 本次无法连接本机服务，或连接超时；不证明软件未安装 |
| `metadata_unavailable` | 服务返回错误、重定向、超限或无效元数据；不得当作空目录 |
| `model_missing` | 服务目录可读，但没有选中的模型；不自动拉取 |
| `cloud_model` | 发现远端元数据或显式 cloud 标识；不得显示离线可用 |
| `embedding_only` | 目录仅声明向量用途，不能当作对话模型 |
| `non_text_model` | 目录只声明语音等非文本生成用途 |
| `metadata_only` | 元数据已读，仍需独立工具与教材验收 |

非法/非 Ollama/非回环的选择为 422；选择不存在为 404；目录文件不可读取为 503。不要在界面展示服务端原始异常。新增类型已由现有 OpenAPI/TypeScript 生成器生成。

## 请求及保密边界

从现有 `ModelCatalogService` 的路径只读 JSON，不调用会迁移并保存默认值的 `load()`。先复用纯内存的旧连接继承，再按实际选中模型调用运行时的 `resolve_profile_provider(catalog, "llm", profile, model)`：模型级 `provider_ref` 优先于配置级引用，随后应用有效来源的服务覆盖。旧配置未指定地址时也沿用运行时提供方池的有效地址，不能擅自改读默认 11434。只有最终有效提供方为 Ollama 且地址满足回环约束才请求；被更高优先级引用覆盖的旧父连接不作选择依据。实际使用的引用丢失、重复或不受支持时明确返回不可用，并在联网前停止。

初稿独立审查发现过一处 P2：只看父配置的绑定与地址会检查错误服务，或拒绝模型级引用实际指向本机 Ollama 的选择。两种反例先以真实 `resolve_llm_runtime_config` 为对照，在原稿得到 2 项失败；修复后连同服务覆盖、配置级引用、引用断开/歧义及旧提供方池回归一起通过。原初稿、失败日志与修订证据保留，本轮没有据此发起外网推理或追加真实探测。

只接受已保存的 Ollama 选择，默认地址复用提供方注册表。地址限定为 HTTP(S) 的字面回环 IP，或直接固定为 `127.0.0.1` 的 `localhost`；路径只允许根路径或 `/v1`。拒绝远端主机、其他路径、userinfo、查询串及片段，不作 DNS 探测或端口扫描。

只执行 `GET /api/tags`，以及条目存在时对 **该模型** 执行只读 `POST /api/show`。不会调用 `/generate`、`/chat`、`/pull`、`/create` 或任何模型加载入口。采用直接连接、禁环境代理与重定向、每请求 2 秒和总计 6 秒时限，响应限 1 MiB。声明压缩的元数据被拒绝，避免依赖解压后才检查大小。服务设置的 Cookie 不会转发到下一次请求。

不发送已保存的 API Key、额外请求头或 Cookie，也不返回地址、远端主机、完整目录、系统提示、模板或 license 正文。依赖认证代理才能读取的本地服务可能返回元数据不可用，本批不扩展其凭据转发能力。模型省略 tag 时按 Ollama 的 `latest` 别名匹配，仍用原配置的模型字符串读取详情，不替用户换模型。

## 验证与下一小批

本批覆盖空服务、混合本地/云条目、远端别名、向量与语音用途、未知能力、工具声明与手工覆盖分离、上下文冲突、非法地址、重定向、凭据不外发、超时、取消、畸形/超大元数据、账号拒绝和配置字节不变。既有提供方发现、能力配置与免费向导回归一并运行。

本机实际只读检查使用独立合成管理员和配置，经产品 ASGI 入口对 `127.0.0.1:11434/api/tags` 尝试 **1 次 GET**，观察为 `service_unavailable`；配置 SHA 前后相同，未创建用量账本。该观察不等于扫描全机证明没有便携版程序。没有安装、启动服务、下载权重或发起推理。

后续需用户明确选择并授权：在独立环境安装/选择模型；验证当前分配上下文与资源；走实际教材取材工具回环；验证中文回答、引用、取消、重启及受控断网行为。本批不新增免费向导计划，不自动修改 `capabilities.tools`，也不在 Kilo 限流时自动改走本机或重新发送当前问题。

官方元数据参考：[Ollama tags](https://docs.ollama.com/api/tags)、[show](https://docs.ollama.com/api/show)、[本机与云端认证](https://docs.ollama.com/api/authentication)、[工具调用](https://docs.ollama.com/capabilities/tool-calling)。官方能力声明与本机实际运行结果应继续分开记录。

# B48 · OpenRouter 免费请求与美元限额

OpenRouter 同时返回密钥的美元消费限额和当日免费模型请求次数。旧向导遇到美元限额为零便提示「没有可用额度」。按官方结构回放时，一把消费上限为 0 美元、当日尚有 43 次免费请求的测试密钥因此无法完成接入。现在向导分别读取这两项数据。用户可以保存免费方案，实际发送时仍由服务商按账号、地区和当时容量处理请求。[额度定义](https://openrouter.ai/docs/api_reference/limits) · [免费模型说明](https://openrouter.ai/collections/free-models/)

## Gemini 如何展示

管理员在接入向导选好 OpenRouter 后，读取 `POST /api/settings/model-onboarding/apply` 返回的可选字段 `free_model_daily_requests`。例如资料为 `used=7, limit=50, remaining=43` 时，可显示「今日免费请求剩余 43 次，共 50 次」，并在详情显示最近核验时间。这个例子来自隔离测试。普通学员的免密钥接入继续读取 Kilo。

在提供方设置中，用户主动点击刷新时，现有的 `POST /api/settings/provider-funds/refresh` 读取服务商账号资料。再次打开设置时，`GET /api/settings/provider-funds` 从本地读取上次的 `official.free_model_daily_requests`。两个字段共用生成类型 `SchemaFreeDailyRequestObservation`。

| 服务商返回的状态 | 界面呈现 |
| --- | --- |
| 有当日观测 | 展示服务商返回的 `remaining` 与 `limit`，按用户所在时区显示 `observed_at` 和下一次 UTC 零点 `resets_at`。时间字段采用 Unix 秒。 |
| 剩余为 0 | 显示「这次查询显示，今日免费请求已用完」。用户仍可保存配置。账号及端点可能获服务商豁免，实际请求以服务商返回为准。 |
| 没有该字段 | 显示「服务商暂未提供今日免费次数」，或收起该行。美元限额、免费账户标记和其他账号的计数均不能代填。 |
| 已过 `expires_at`，或提供方页的 `official.stale` 为真 | 作为上次记录显示日期和刷新入口。正常观测最多有效五分钟，到 UTC 零点即过期。 |

美元消费限额仍在 `official.amounts`，沿用密钥或组织限额各自的单位和名称。同一账号在其他应用中的使用也会影响免费请求数。该接口没有提供本分钟剩余次数。OpenRouter 托管的免费路由还可能选到不同的上游模型。用户在其控制台另绑的第三方服务商密钥有独立的路由和计费规则。[免费路由说明](https://openrouter.ai/openrouter/free) · [外部服务商密钥](https://openrouter.ai/docs/guides/overview/auth/byok)

## 验证证据

- 2026 年 11 月 18 日核对官方额度文档，并匿名读取完整公开目录。目录共 478 条，唯一的 `openrouter/free` 记录同时列出输入和输出价格为零。这次公开查询没有使用密钥或生成模型回答。[公开目录](https://openrouter.ai/api/v1/models)
- 隔离账号通过正常设置 HTTP 入口验证零美元限额、当日次数用完、旧格式、数字缺失或自相矛盾、跨 UTC 零点、密钥更换和非管理员访问。服务商明确返回 401、402、403 或 429 时，接入停止，原有配置保留。资金记录只保存经过校验的三个计数、来源和时间。
- 上述账号计数和错误由固定样本回放。实际账号当日剩余次数要由用户在提供方设置中主动刷新。公开目录核验和这组回放产生的真实模型请求均为零。[回归用例](../../dt-src/tests/services/test_openrouter_free_quota.py)

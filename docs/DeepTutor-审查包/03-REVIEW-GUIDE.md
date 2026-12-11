# 审查指南：每条结论的证据与复现方式

格式：**声称** → 证据 → 如何自行验证 → 风险 / 待商榷点。
凡是「数据」都给了命令，没有一条是「我觉得快了」。

---

## A. 上游 bug 修复

### A1. DashScope（aliyun）模型发现永远返回 HTTP 400

**声称**：`deeptutor/services/settings/provider_probe.py:88` 的 `elif binding == "dashscope"` 是精确匹配，而 embedding 目录里这家 provider 的 binding 叫 `aliyun`（别名 `bailian` 也没覆盖），于是请求落到 else 分支，把 `/models` 拼在推理端点后面，必然 400。

**证据**
- 复现前：`GET https://dashscope.aliyuncs.com/api/v1/models` 单独请求是 **200，`output.total = 359`**（Key 有效），但 UI 点「获取模型列表」报 400。
- 补丁后：进程内 `probe_provider("aliyun", ...)` → `connected`，359 个模型；HTTP `POST /api/settings/test-provider` → 200。

**验证**
```powershell
.venv\Scripts\python.exe patches\apply-aliyun-models-patch.py --check   # applied
```
再在 UI：设置 → 嵌入模型 → 获取模型列表。

**风险**：补丁只认 `.aliyuncs.com` 结尾的 host 并覆盖 `dashscope/aliyun/bailian` 三个名字；如果上游新增别名（比如 `aliyun-intl`）仍需补。

---

### A2. 每次 embedding 请求重建 httpx SSL 上下文（~0.8 s）

**声称**：`openai_compatible.py` 每次调用都 `httpx.AsyncClient(...)`；Windows 上 `ssl.create_default_context` 会重新加载 CA bundle（3 次 `load_verify_locations`，合计 0.816 s），与 payload 无关。

**证据**
| 形态 | 耗时 |
|---|---|
| `AsyncClient()` 创建 | 0.801–0.940 s |
| `AsyncClient(verify=False)` | 0.001 s |
| `AsyncClient(verify=<缓存 ctx>)` | 0.000 s |
| `client.embed()`（补丁前） | 0.848 s |
| `client.embed()`（补丁后） | 0.063 s |
| 裸 HTTP 打 8123 | 0.058 s |

**验证**
```powershell
.venv\Scripts\python.exe tests\bench_search.py
```
看 `EmbeddingClient.embed:` 这一行 —— 若 ~0.8 s 说明补丁丢了；应接近「bare HTTP embedding」。

**风险 / 待商榷**
- 非 https endpoint 直接 `verify=False`：语义上只影响本地/内网 HTTP，但请确认这是否会掩盖某些配置错误（例如本该 https 却被写成 http）。
- `disable_ssl_verify_enabled()` 的行为未改变，只是把「每次新建 context」换成「复用同一个」。

---

### A3. 本地 embedding 服务显存膨胀 → OOM / 慢 20 倍

**声称**：长跑后 PyTorch 缓存分配器持有约 12.67 GiB（模型本身只 ~1.2 GB；报错原文区分了
「allocated by PyTorch 12.67 GiB」与「reserved but unallocated 1.77 GiB」），叠加 4 并发批次
直接把 8 GB 卡打满；Windows WDDM 换页后吞吐从稳态 11 片/s 掉到 0.3 片/s（约 35 倍，
不是早期报告里估的 20 倍），最终返回 500。

**证据**
- `torch.OutOfMemoryError ... Of the allocated memory 12.67 GiB is allocated by PyTorch, and 1.77 GiB is reserved by PyTorch but unallocated`
- 停服务：`nvidia-smi` 7425 MiB → 434 MiB
- 修复后：显存 2.0–2.1 GB 稳定；96 片 11.2 / 11.1 片/s（连测两次）

**验证**
```powershell
.venv\Scripts\python.exe tests\bench_embed.py        # 吞吐
nvidia-smi --query-gpu=memory.used --format=csv      # 跑完看显存
```

**风险 / 待商榷**
- `_gpu_lock` 把 forward 串行化：单卡上是对的，但会让「多用户同时入库」排队；如果将来换大显存卡，应改成按显存预算限流。
- 3 GB 阈值是拍脑袋的（模型 1.2 GB + 余量）；请评估是否该按 `total_memory` 比例算。

---

## B. 架构与选型

### B1. embedding 从云端换到本地 GPU 服务

**声称**：DashScope 多模态 embedding 是入库瓶颈（550 s / 646 s），本地 Qwen3-Embedding-0.6B 把查询延迟从 1630 ms 降到 41–79 ms、入库吞吐从 1.7 片/s 提到 11–15 片/s。

**证据**
| 指标 | DashScope qwen3-vl-embedding | 本地 0.6B |
|---|---|---|
| 单条查询 | 1630 ms | 41–79 ms |
| 入库吞吐 | 1.7 片/s（并发 4） | 11.2–15.6 片/s |
| 49 页入库 | 646 s | 103 s（含解析 76 s） |
| 维度 | 2560 | 1024 |
| 成本 | 按 token 计费 | 0 |

**验证**：`tests/bench_embed.py`（吞吐）、`tests/bench_search.py`（查询）。

**风险 / 待商榷**
- 0.6B 的能力弱于 8B/2560 维模型；目前只在中文数学教材上验证过检索命中
  （rerank 后 top-1 余弦相似度 0.9948、命中第 36 页——**这是相似度不是准确率**，
  样本是 14 条手写查询），**没有跑过通用 benchmark**。要推广到别的语料前应补评测。
- 换 embedding 必须重建全部知识库（维度变化），这是硬成本。

### B2. reranker 从 bge-reranker-v2-m3 换成 bge-reranker-base

**声称**：重排快 3×、首查加载快 9×、显存少一半，质量轻微下降但仍远好于不重排。

**证据**
| 指标 | v2-m3 | base | 不重排 |
|---|---|---|---|
| 12 候选重排 | 195 ms | 65 ms | — |
| 首查加载 | 19.5–20.1 s | 2.2 s | — |
| 完整检索中位 | 2.95–3.02 s | 2.45–2.48 s | 0.98 s |
| hit@1 / hit@3 / MRR（14 问） | 79% / 79% / 0.800 | 71% / 79% / 0.752 | 29% / 64% / 0.502 |
| 显存 / 磁盘 | 2.59 GB / 2.2 GB | 1.39 GB / 1.1 GB | — |

**验证**：`patches/apply-reranker-gpu-patch.py` 与 `apply-reranker-truncation-patch.py` 合入后，
改 `config/llamaindex.json` 的 `reranker_model` 指向 base 或留空，再跑 `tests/bench_search.py` 对比。

**风险**：14 条查询的样本量小，hit@1 差 8 个百分点在统计上不显著；如果你们更看重精度，v2-m3 仍然是正确选择（只是慢）。

### B3. MinerU 保持 3.4.5，不升 4.0

**声称**：4.0 是破坏性重构，且 `mineru[torch]` 要求 `transformers>=5.10.1`，与本地 embedding 的 `sentence-transformers 5.7.0 + transformers 4.57.6` 冲突。

**证据**：迁移文档的 CLI/输出/配置差异见 `issues/04-design-mineru-4-migration.md`；
本机 3.4.5 实测 49 页 121 s、公式保真。

**验证**：`pip index versions mineru`（或 PyPI）确认 4.0.12；读上面的迁移文档。

**风险**：这是「现在不升」，不是「永远不升」；`issues/04` 里给了适配器方案。

---

## C. 可用性改动

### C1. 自助注册 + 自助改密

**声称**：上游只允许「第一个用户」注册，且全仓没有改密码接口。补丁加了三样东西：
`allow_registration` 配置、`ALLOW_REGISTRATION` 常量、`set_password()` + 两个端点。

**证据（实测）**
```
POST /api/auth/register            → 201
POST /api/auth/login               → 200
PUT  /api/auth/password            → 200
旧密码登录                          → 401   （新密码 → 200）
错当前密码改密                      → 400 {"detail":"Current password is incorrect"}
新密码 <8 位                        → 422 string_too_short
```

**验证**：`curl` 或 UI：`http://127.0.0.1:3782/register`（注册）、`/account`（改密）。

**风险**
- `allow_registration: true` 意味着**任何能访问 8001/3782 的人都能注册账号**。这台机器监听的是 `0.0.0.0`，如果接入公司/校园网，应改回 false 或只监听 127.0.0.1。
- `set_password` 直接覆盖 bcrypt hash，没有「旧密码不可与新的相同」之类策略。

### C2. 改密页只能由后端提供，不能放 Next public/

**声称**：Next 对 `.html` 的请求一律交给应用外壳（13956 字节），所以往 `public/` 放页面无效；改为 FastAPI `GET /account` + `routes-manifest.json` rewrite。

**证据**：`GET /account.html` → 13956 字节外壳；`GET /account`（rewrite 后）→ 4412 字节真页面。

**风险**：改写 `routes-manifest.json` 依赖 Next 内部结构，升级 Rust/Next 侧可能失效；更正规的做法是加一个真实的 Next 路由（需要构建）。

### C3. 个人资料页「修改密码」卡片与 immutable 缓存

**声称**：Next 静态 chunk 带 `max-age=31536000, immutable`，改内容不改名 → 浏览器永远看不到新代码。

**证据**：改内容后 `/profile` HTML 仍引用旧 chunk；改名为 `.v3.js` 并重写 10 处引用后，chunk 大小 15639 → 16156 且含「修改密码」。

**验证**：无头 Chrome + `dt_token` 截图（`preview/profile-final.png`，本包未含图片）。

**风险**：直接改构建产物，DeepTutor 前端升级后补丁会失效（`--check` 会报 not applied）。

### C4. 桌面图标

**声称**：真正的坑不是 ico 损坏（虽然第一版确实是损坏的），而是 **Windows shell 拒绝解析位于 `default-workspace` 下的 `.ico`**。

**证据**
| 图标位置 | iIcon | 结果 |
|---|---|---|
| `C:\Users\gao\dt.ico` | 50 | 正常 |
| `...\Documents\dt2.ico` | 50 | 正常 |
| `...\AppData\Local\DeepTutor\deeptutor.ico` | 50 | 正常 |
| `...\deepseek-harness\t1.ico` | 50 | 正常 |
| `...\default-workspace\deeptutor-home\t3.ico` | 0 | 白页 |

**风险 / 待商榷**：这只是**观测结论**，没有找到官方文档解释为什么 workspace 目录不行（目录不是 reparse point，NTFS 正常）。推测与 DSH 沙箱写入的 ACL 有关，但**未证实**。请当作「本机现象」看待。

---

## D. 数据可信度自检（请抽查）

1. **搜索 8.3 s → 0.21–0.23 s** 是否被索引缓存混淆？
   —— `tests/bench_search.py` 先做一次预热（载 reranker）再做 5 次测量，取中位数；`llamaindex/storage.py` 的 `_INDEX_CACHE` 保留 10 分钟，测试是连续跑的，所以缓存确实命中。**建议你们清空缓存后重测一次**，看冷路径是否仍在 20 s 内（载模型）。
2. **11.2 片/s** 是 96 条真实切片（平均 880 字符）的稳态；短文本会更高、超长文本会更低。
3. **超 768 token 的切片 20/328（6.1%）→ 超 1024 token 的 0/328** 用 `transformers` tokenizer
   统计 docstore 文本，与切片器同一 tokenizer；median 111、p90 700、p99 854、max 909 都写进了 `02-LOG.md`。
   这只是**这一批切片**的分布：`chunk_size=1024` 是字符/近似 token 预算，不保证永不超模型上限。
4. **reranker 质量数字**来自 14 条手写查询、固定候选池，样本小，只适合做 A/B 方向判断。

---

## E. 包内没有的证据（如需我补）

- `/account`、`/profile` 的浏览器截图（本包为文本包，图片未附）。
- 全量 `pip freeze` 之外的 wheel 校验和。
- 长跑（24 h）显存曲线 —— 目前只验证了「连续两次 96 片」，没有验证「跑一天」。

---

## F. 审查意见（第一轮）的处理记录

第一轮 26 项定向回归：**8 通过 / 18 失败 → 现 26 通过 / 0 失败**。
完整对照表见 `00-README.md` 第 8 节；这里只列**改动性质**，便于复查 diff：

| 类别 | 改动文件 | 关键点 |
|---|---|---|
| 补丁契约 | `patches/apply-*.py`（13 个） | `--check` 一律只读；`--revert` 一律逆向替换（不是整文件恢复）；缺目标/无安装一律非零退出；备份名带补丁名（`.orig-<patch>`），互不覆盖 |
| 自检 | `tests/verify_patches.py` | 以退出码为准；未知输出 = 失败；对 `site-packages` 做前后 SHA-256 快照，`--check` 若写盘立即失败 |
| 健康检查 | `tests/health_check.py` | `loaded=true` + 真实编码 + 鉴权状态 + preflight + `/login` 200；需要会话时用 `--password`/`--token`/环境变量，缺凭据即失败 |
| 重建脚本 | `local-embed/reindex-kbs.py` | 列表非 200、超时（含 `--timeout 0`）、非 ready 终态、签名不符 → 非零退出 |
| embedding 服务 | `local-embed/server.py` | 未知 `model` / `dimensions` / `encoding_format` → 400；响应 `model` 恒为真实名 |
| 并发 | `patches/apply-parallel-embedding-patch.py` | 失败即取消未完成任务；进度回调在校验之后 |
| SSL | `patches/apply-httpx-shared-ssl-patch.py` | 优先 `SSL_CERT_FILE` / `SSL_CERT_DIR`，回退 certifi |
| reranker | `patches/apply-reranker-gpu-patch.py` | 回退显式 `device="cpu"` |
| 路由 | `patches/apply-account-route-patch.py` | `has_rewrite()` 校验 destination |
| 文档 | `00-README.md`、本文件 | 数字与措辞按实测更正（见上） |

新增 `scripts/update-manifest.py` 与 `scripts/` 下若干补丁的 `DEEPTUTOR_HOME` 支持
（补丁默认仍按「脚本上一级目录 = 安装根」定位，审查夹具的行为不变）。

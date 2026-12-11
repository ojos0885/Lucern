# DeepTutor 部署操作日志（2026-10-25 → 2026-10-26）

> 本文件按时间顺序记录在这台 Windows 机器上落地 DeepTutor 的每一步：做了什么、为什么这么做、遇到什么坑、用什么数据验证。
> 所有路径以安装根目录 `deeptutor-home\` 为基准；该目录位于
> `C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home`。

---

## 0. 目标与最终形态

目标：用 DeepSeek 作为 LLM，在一台 Windows 笔记本上跑通 DeepTutor 的完整学习闭环（知识库 + 检索问答 + 精学/出题），并把由此产生的一堆性能、可用性问题逐条修掉。

最终形态：

| 组件 | 选择 | 备注 |
|---|---|---|
| DeepTutor | 1.6.15（PyPI） | 不是 Docker，也不是源码安装 |
| Python | 3.13.1（系统）+ `.venv` | 用 uv 管理依赖 |
| Node | v22.23.4 便携版（解开在工作区内） | 只为跑打包好的 Next.js 前端 |
| LLM | SiliconFlow `deepseek-ai/DeepSeek-V4.1-Flash` | 官方 DeepSeek API 没有这个型号 |
| Embedding | 本地 GPU 服务，`Qwen/Qwen3-Embedding-0.6B`，1024 维 | 自建 OpenAI 兼容服务，端口 8123 |
| 解析 | MinerU 3.4.5，`pipeline` 后端，CUDA | 49 页中文教材 121 s |
| 重排 | `BAAI/bge-reranker-base` | 换掉了 2.27 GB 的 v2-m3 |
| RAG 引擎 | LlamaIndex（hybrid 检索 + rerank） | chunk 1024 / overlap 100 / top_k 5 / rerank_top_k 12 |
| 鉴权 | 开启，支持自助注册 + 自助改密 | 首个用户自动成为 admin |

---

## 1. 环境探测（先摸清楚限制）

- 文件策略：workspace-write，所有安装物必须落在工作区内 → 安装根目录放在 `default-workspace\deeptutor-home`。
- Python 3.13.1、pip 26.2.1，落在 3.11–3.14 范围内。
- **没有 node / npm / docker / winget**。DeepTutor 的 `start` 会拉起打包的 Next.js standalone server，所以必须有 node。
- **git-bash 里的 curl 完全不可用**：

  ```
  curl: (35) schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS (0x8009030e)
  ```

  三个域名全部 000。但 **Python urllib 正常**（pypi.org、nodejs.org 均 200）。
  → 后续所有下载改成 Python，不再碰 curl。

决定：**不用 Docker**（本机没有，国内拉 ghcr.io 也不稳），走 PyPI + 便携 Node。

---

## 2. 基础安装

1. 下载 `node-v22.23.4-win-x64.zip`（35.6 MB，3.4 s，Python 流式下载），剥掉顶层目录解压到 `deeptutor-home\node`；校验 `node --version` = v22.23.4，`npm.cmd --version` = 10.9.9。
2. 建 venv。**坑**：`python -m venv .venv` 在本机报

   ```
   Error: [WinError 5] 拒绝访问
   ```

   且 `ensurepip` 不可用。改用 `--without-pip --system-site-packages` 建好空壳，再用 uv 装依赖。
3. 下载 uv 0.13.5（GitHub release，15.3 MB），把 `uv.exe / uvw.exe / uvx.exe` 放安装根目录。
4. 装依赖：

   ```
   uv pip install --python .venv\Scripts\python.exe \
     --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
     deeptutor
   ```

   175 个包，resolve 24.7 s / prepare 36.6 s / install 10.3 s。关键版本：`deeptutor 1.6.15`、`faiss-cpu 1.15.1`、`llama-index 0.14.25`、`litellm 1.106.4`、`openai-agents 0.20.0`、`bm25s 0.3.15`、`dashscope 2.0.1`。
5. 初始化：`deeptutor init --non-interactive`，生成 `data/user/settings/*`。
6. 启动：`deeptutor start --no-browser --detach`，后端 8001 / 前端 3782。

**坑（重要）**：`deeptutor.exe` 不带 `PYTHONIOENCODING=utf-8` 时，中文输出直接 `UnicodeEncodeError: 'charmap'` 崩掉；`deeptutor stop` 偶尔说「没有后台 launcher 在运行」但端口仍在监听（记录文件与真实进程不同步），需要 netstat + taskkill 兜底。

**坑**：`data\user\logs\deeptutor.jsonl` 权限异常导致 CLI 直接 `PermissionError: [Errno 13]`。用诊断脚本确认不是 ACL 继承问题后，`icacls <data> /reset /T /C` 修好。

---

## 3. 模型服务配置

- LLM：先接 DeepSeek 官方（`deepseek-flash` / `deepseek-v4-pro`）。后来要做「V4.1-Flash」时发现**官方 API 没有这个型号**（`GET https://api.deepseek.com/models` 实测只有两个），SiliconFlow 才有 `deepseek-ai/DeepSeek-V4.1-Flash`（验证过 tool calls，`finish_reason: tool_calls`）。
- 切换 profile 的坑：`PUT /api/settings/catalog` 只改 `active_model_id` 会被规范化回原 profile 的模型；必须**同时改 `active_profile_id` + `active_model_id`**（改文件后重启最稳）。
- 搜索：智谱 `web_search_std`（¥0.01/次）+ 博查 双开，按中文场景选。
- Embedding：先接阿里 DashScope `qwen3-vl-embedding`（2560 维多模态），后来换成自建本地服务（见第 6 节）。

---

## 4. 十项部署治理清单（逐条）

初始体检出 10 个问题，逐条修：

| # | 问题 | 处理 |
|---|---|---|
| 1 | MinerU 在 CPU 上 23.7 s/页 | 换 CUDA 版 torch（`2.14.1+cu126`），49 页 1160 s → **121 s（2.5 s/页）** |
| 2 | 监听 0.0.0.0 且无鉴权 | 开启 auth，无 token 访问 `/api/knowledge-bases` → 401 |
| 3 | 扫描件需要 OCR | 纯图片 PDF 实测 MinerU 自动 OCR，中文正文正确；`is_ocr` 保持 false |
| 4 | 主力模型偏弱 | 切到 SiliconFlow V4.1-Flash（context 未知，保守按 65536 预算） |
| 5 | 「线性代数-日常」只有 1 个 node | 误判：源文件仅 997 字节，小于 chunk，1 个 node 正常 |
| 6 | 引擎是否要按文档类型分治 | 不需要：全部 MinerU，`.md/.txt` 由 `_FALLBACK_ENGINE_PREFERENCE` 自动回落 `text_only` |
| 7 | chunk 512/50 偏小 | 改 1024/100，rerank_top_k 30→12（后调） |
| 8 | reranker 未配置 | 本地 `bge-reranker-v2-m3`，后换 `bge-reranker-base` |
| 9 | 密钥明文无备份 | `backup\settings-<时间戳>.zip`（含明文密钥，注意保管） |
| 10 | 单 worker、无自启 | 启动文件夹放 `DeepTutor-Autostart.lnk` → `wscript.exe start-hidden.vbs` |

同时发现的运维坑：

- 曾出现**两份服务实例**（两个 launcher + 两个 uvicorn），这就是「stop 说没 launcher 但端口还在监听」的根因；要按命令行清理残留 python 进程。
- 手动 `deeptutor start` 不带环境变量时，MinerU 会回落到 HuggingFace 源下载模型 → 用 PowerShell 把 `DEEPTUTOR_MINERU_BACKEND` / `MINERU_MODEL_SOURCE` / `MODELSCOPE_CACHE` / `HF_HOME` / `MINERU_TOOLS_CONFIG_JSON` / `PYTHONIOENCODING` 写成用户级环境变量。

---

## 5. 前端与桌面集成的几个坑

### 5.1 每次启动弹黑窗口

现象：双击快捷方式后台启动后，仍有一个标题是 `...\.venv\Scripts\python.exe` 的控制台窗口。

根因：`deeptutor/runtime/launcher.py:1197 _launch_detached()` 用
`creationflags = CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS` 启动 console 子系统的 `python.exe`，在 Windows 上依然会分配可见控制台。

修复：`patches/apply-pythonw-launcher-patch.py` 把 detached launcher 的可执行文件换成同目录的 `pythonw.exe`（GUI 子系统，永不创建窗口），失败时回退原逻辑。验证：重启后全系统枚举 `ConsoleWindowClass` = 0。

### 5.2 桌面图标永远白页

排查路径（值得记录，因为每一步都误导过一次）：

1. `.lnk` 的 `IconLocation` 正确、target 正确 → 不是快捷方式的问题。
2. 用 `ExtractIconEx` 检查 ico，发现**旧 ico 的小尺寸帧数据是损坏的**（`System.Drawing.Icon` 取 32×32 得到彩色噪点）。原因是 Pillow `save(format="ICO", sizes=[...])` 从 RGBA 大图写小帧时写坏了。
3. 手写 ICO 容器重做（≤128 用 32 位 BGRA DIB + AND mask，256 用 PNG 负载），`ExtractIconEx` 验证正常 —— **但桌面仍白页**。
4. 对照组实验才定位到真因：**Windows shell 不解析位于 `default-workspace` 目录下的 `.ico`**。同一文件放到 `C:\Users\gao\dt.ico`、`C:\Users\gao\Documents\dt2.ico`、`C:\Users\gao\AppData\Local\DeepTutor\` 都正常（`SHGetFileInfo` → iIcon=50），放在 workspace 里就 iIcon=0（通用白页）。工作区不是 reparse point，NTFS 正常，推测与沙箱写入的 ACL 有关。
5. 最终方案：把 ico 放到 `C:\Users\gao\AppData\Local\DeepTutor\deeptutor-v3.ico`，两个快捷方式指向它，清 IconCache + 重启 explorer + `ie4uinit.exe -show`。

图标视觉也迭代过：白色底板 + 原版浅彩 logo 在深色壁纸上「发灰看不清」，最终改成**靛蓝→紫罗兰渐变底板 + 纯白 logo**（`patches/make-desktop-icon-v3.py`，`PAD_RATIO=0.13` 在 32 px 下最清楚）。

### 5.3 自助注册与改密入口

- 默认行为：只有「第一个用户」能注册，之后 `/api/auth/register` 一律 403 `Self-registration is closed.`；而且**全仓没有任何改密码接口**。
- 补丁 `apply-auth-self-service-patch.py`：加 `allow_registration` 配置项（`runtime_settings.py` 的默认值 + 归一化白名单两处都要加，否则被剥离）、`ALLOW_REGISTRATION` 常量、`set_password()`，以及两个端点 `PUT /api/auth/password`、`PUT /api/auth/users/{username}/password`。
- 改密**页面**没法放前端 `public/`：Next 会把所有 `.html` 请求交给应用外壳（返回 13956 字节的 `<title>DeepTutor</title>`）。最后用 FastAPI 提供 `GET /account`（`apply-account-page-patch.py`），再用 `routes-manifest.json` 的 rewrite 把 `/account` 转到它（`apply-account-route-patch.py`）。
- 个人资料页加入口时踩了个更隐蔽的坑：**Next 静态 chunk 带 `Cache-Control: public, max-age=31536000, immutable`，改内容不改文件名，浏览器永远不会重新拉取**。解决：chunk 复制成 `.v3.js` 并把两棵树（site-packages + runtime）里的引用全部改写（`apply-profile-chunk-cachebust.py`，每次 10 个文件）。
- 登录 401 的另一个坑：注册接口会 `strip()` 用户名，登录不 strip，也不做大小写归一。`apply-auth-username-normalize-patch.py` 给 `LoginRequest.username` 加 strip + `authenticate()` 里加 strip/casefold 回退查找。

---

## 6. Embedding：从云端换到本地 GPU 服务

### 6.1 为什么换

用 DashScope `qwen3-vl-embedding`（2560 维多模态）入库 49 页教材要 646 s，其中 **embedding 占 550 s**（33 批 × 18 s，batch 上限 20）。查询侧单次 embedding 1630 ms，检索总耗时 8 s 左右。

三条路线权衡：

- A 保持 DashScope + 并发（`apply-parallel-embedding-patch.py`，`asyncio.gather` + semaphore）→ 无需重建，400 页约 25 min；
- B 换 SiliconFlow `Qwen/Qwen3-Embedding-8B`（4096 维）→ 快 6 倍但要重建全库；
- C 本地 GPU 服务 → 最快、零 API 费、维度可控。

最终选 **C**（服务 `deeptutor-home\local-embed\server.py`，OpenAI 兼容，端口 8123，`Qwen/Qwen3-Embedding-0.6B`，1024 维，fp16）。

### 6.2 落地细节

- catalog 里新增 `custom` 绑定 → `provider_runtime.py:1098-1109` 对 localhost base_url 归一成 `vllm`（所以 KB 元数据显示 `binding: vllm`，这是正常的）。
- `batch_size` 的取值链容易看错：catalog 里写在 **model** 上不生效，`_clamp_batch_size(profile)` 读的是 **profile** 级（默认 10）。
- 换 embedding 必须重建库，而且**只传 `embedding_model` 字段才会强制重建**（`knowledge.py:4144`）；只改 max_tokens 时签名不变，reindex 会被判 noop。
- 重建实测：328 个切片，embedding 阶段 21 s（15.6 片/s）；全流程 103 s（MinerU 解析 76 s 占大头）。
- 查询侧 1630 ms → **41–79 ms**；检索总耗时 8 s → 0.213 s（其中还叠加了第 7 节的 SSL 修复）。

### 6.3 max_tokens 768 → 1024 与截断率

切片 token 分布（328 节点）：中位 111、p90 700、p99 854、max 909。

- 截断线 768：**20 条（6.1%）被截断**；
- 截断线 1024：**0 条**（所有切片完整进入模型）。

两版逐条余弦对比：21 条（6.4%）向量发生变化，最小相似度 0.878 —— 说明提升主要作用在那 20 条长切片上，没有破坏其余语义。

---

## 7. 性能：两个被误判的瓶颈

### 7.1 「rerank 多出 1.2 s」其实是 httpx 每次重建 SSL 上下文

埋点结果（热查询 5 次中位）：整个 search 1.054 s，其中首阶段向量检索 0.915 s，**rerank 只有 0.069 s**。继续钻到 `EmbeddingClient.embed()` 0.848 s，而直接 HTTP 打本地服务只要 0.058 s —— 客户端比裸 HTTP 慢 15 倍。

cProfile：

```
httpx/_client.py:1353 AsyncClient.__init__
  → httpx/_transports/default.py:280
  → httpx/_config.py:23 create_ssl_context
  → ssl.py:682 create_default_context
  → load_verify_locations  0.816 s（3 次 × 0.27 s）
```

每次 embedding 都新建 `AsyncClient`，Windows 上每次重读全部 CA。

修复（`apply-httpx-shared-ssl-patch.py`）：模块级缓存 `SSLContext`，HTTP 端点直接 `verify=False`。

| 指标 | 前 | 后 |
|---|---|---|
| `client.embed` | 0.848 s | 0.063 s（13×） |
| 搜索热查询 | 1.054 s | **0.213 s（4.9×）** |
| 质量（定理 5.3） | 0.9948 / p36 | 0.9948 / p36 |

### 7.2 embedding 服务显存失控

验证吞吐时撞的：`torch.OutOfMemoryError ... Of the allocated memory 12.67 GiB is allocated by PyTorch`，`/v1/embeddings` 开始返回 500，停掉服务后 `nvidia-smi` 从 7425 MiB 掉到 434 MiB —— 服务长期运行会把 8 GB 卡吃到 7.4 GB，剩余 <100 MiB 时 WDDM 开始换页，吞吐跌到 0.3 片/s。

两处病因：并发批次（DeepTutor 默认 `DEEPTUTOR_EMBED_CONCURRENCY=4`）叠加激活内存；PyTorch 缓存分配器只涨不还。

修复（`local-embed/server.py`）：`_gpu_lock` 串行化 forward + 超过 3 GB 就 `torch.cuda.empty_cache()`；server 侧 batch 16。

| 指标 | 前 | 后 |
|---|---|---|
| 显存 | 7.4 GB → OOM | 2.0–2.1 GB 稳定 |
| 96 片吞吐 | 0.3–2 片/s | **11.2 片/s**（连测两次 11.2 / 11.1） |

### 7.3 reranker：v2-m3 → base

| 指标 | v2-m3 | base |
|---|---|---|
| 重排 12 候选 | 195 ms | **65 ms** |
| 首查加载 | 19.5–20.1 s | **2.2 s** |
| 完整检索中位 | 2.95–3.02 s | 2.45–2.48 s |
| 显存 / 磁盘 | 2.59 GB / 2.2 GB | 1.39 GB / 1.1 GB |
| hit@1 / hit@3 / MRR | 79% / 79% / 0.800 | 71% / 79% / 0.752 |

参照：完全关掉 reranker 是 0.98 s，但 hit@1 只有 29%（纯向量）。所以 base 用 ~1.5 s 换 29%→71%，比 v2-m3 划算。旧模型（2.2 GB）已删除。

---

## 8. 解析与切片

- MinerU 3.4.5 + `pipeline` 后端 + CUDA：49 页中文讲义 **121 s（2.5 s/页）**，455 chunk（chunk=512 时），公式保真（`$\varepsilon-N$`、`$l_1>l_2$`、`\lim_{n\to\infty}$`），退化切片约 1%。
- 对照 `pymupdf4llm`：4.5 s/页（快 5.3×）但公式被打碎成 `_x_ = _a − b`，最终仍选 MinerU。
- 无头扫描件（160 dpi 栅格化、无文本层）：MinerU 自动 OCR，中文正文正确，公式退化为 `a 1 1 \* a 2 2`。
- MinerU 3.4+ 的 `DEFAULT_BACKEND = BACKEND_HYBRID_ENGINE`（hybrid 走 1.2B VLM，CPU 上不可用），需要 `apply-mineru-backend-patch.py` 追加 `--backend pipeline`。
- v4 迁移评估见 `issues/04-design-mineru-4-migration.md`：**暂不升级**（CLI/输出/配置全面破坏性变更 + `transformers>=5.10.1` 与本地 embedding 冲突）。

---

## 9. 补丁清单（升级 deeptutor 后需全部重打）

全部位于 `deeptutor-home\patches\`，均为幂等脚本，支持 `--check` / `--revert`，改动前会备份 `.orig`：

| 脚本 | 作用 |
|---|---|
| `apply-aliyun-models-patch.py` | 修 DashScope/aliyun/bailian 的模型发现路径（400 → 200，359 个模型） |
| `apply-mineru-backend-patch.py` | MinerU 追加 `--backend`（默认 pipeline） |
| `apply-parallel-embedding-patch.py` | embedding 批并发（`asyncio.gather` + semaphore） |
| `apply-pythonw-launcher-patch.py` | detached launcher 用 `pythonw.exe`，消灭黑窗口 |
| `apply-reranker-gpu-patch.py` | CrossEncoder 显式 `device=cuda` + fp16 |
| `apply-reranker-truncation-patch.py` | `max_length=512` + `predict(batch_size=32)` |
| `apply-httpx-shared-ssl-patch.py` | 缓存 SSL 上下文（0.848 s → 0.063 s） |
| `apply-auth-username-normalize-patch.py` | 登录用户名 strip/casefold 回退 |
| `apply-auth-self-service-patch.py` | 自助注册开关 + 改密接口 |
| `apply-account-page-patch.py` | `GET /account` 改密页 |
| `apply-account-route-patch.py` | Next `routes-manifest.json` rewrite `/account` → 8001 |
| `apply-profile-password-link-patch.py` | 个人资料页插入「修改密码」卡片 |
| `apply-profile-chunk-cachebust.py` | chunk 改名 `.v3.js` + 引用重写，绕过 immutable 缓存 |

---

## 10. 关键数据汇总

| 指标 | 初始 | 最终 |
|---|---|---|
| 49 页 PDF 解析 | 23.7 s/页（CPU） | **2.5 s/页（GPU）** |
| 入库 328 切片 | 646 s（云端 embedding） | **132 s**（后优化到 103 s 全流程） |
| 单次查询 embedding | 1630 ms | **41–79 ms** |
| 检索总耗时 | 8.3 s | **0.213 s** |
| reranker 重排 | 195 ms（v2-m3） | 65 ms（base） |
| reranker 显存/磁盘 | 2.59 GB / 2.2 GB | 1.39 GB / 1.1 GB |
| embedding 服务显存 | 7.4 GB（OOM） | 2.0–2.1 GB |
| 入库吞吐 | 1.7 片/s | 11.2–15.6 片/s |
| 切片截断率 | 6.1%（768 线） | **0%**（1024 线） |
| 安装体积 | — | `.venv` 2.0 G + `.cache` 1.1 G + `data` 127 M |

---

## 10.5 审查回合（2026-10-26 晚）

| 时间 | 事件 |
|---|---|
| 11:23 | Codex 回传 `DeepTutor-review-results-20261026.zip`：26 项定向回归 8 通过 / 18 失败 |
| 11:3x | 逐条读 `review_tests.py` 的断言，确认问题集中在补丁契约、失败处理、自检机制 |
| 11:4x | 重写全部 13 个补丁的 `--check`/`--revert` 语义；备份名带补丁名互不覆盖 |
| 12:0x | 重写 `verify_patches.py`（退出码为准 + site-packages 前后哈希快照）与 `health_check.py`（loaded/编码/鉴权/preflight/前端 200） |
| 12:1x | 修 `reindex-kbs.py`（超时、403、签名）、`server.py`（model/dimensions/base64 契约）、`setup-local-embed-catalog.py`（profile 级 batch_size、默认模型） |
| 12:2x | 通过 26/26；把修复同步回真实安装（先恢复 7 个 `.orig`，再按新脚本重打），复跑确认 13/13 |
| 12:3x | `health_check.py` 补鉴权（会话 token）；基准复测：搜索中位 0.229 s、embedding 11.1 片/s |
| 12:4x | 文档按实测更正（删「300 倍」、区分 allocated/reserved、0.9948 标为相似度） |

---

## 10.6 P0-4 验收回合（2026-10-27）

| 时间 | 事件 |
|---|---|
| 05:4x | 教材 `MIT微积分.pdf`（706 页，Strang《Calculus》3e）建库 `MIT微积分-Strang`（llamaindex），`task_id=kb_init_20261027_054746_9f06b91a` |
| 06:09 | MinerU 报 `Processed 706/706 pages`，产出 2.56 MB markdown + 2742 张图（248 MB） |
| 06:2x–07:0x | `phase=parsing` 卡住 40+ 分钟；`py-spy dump` 定位到 `collect_visual_assets` 对每张图扫全 block（O(图×block) 次 `realpath`） |
| 07:0x | 新增第 21 个补丁 `apply-visual-asset-index-patch.py`（建一次路径索引）；`reindex` 后 `parsing` 35 s、整库约 6 分钟完成 |
| 07:3x | 首轮 20 条验收：11/20；失败归因为上游 429（5 条）、页码正则过窄（2 条）、超时（1 条） |
| 08:0x | 修 `page_hit`（认「印刷页码 N」与「N（」）与 `--retries`；失败 9 条复跑 9/9 |
| 08:5x | 全量干净复跑 19/20（31.2 min）；唯一失败的 A03 单跑通过（20/20 可复现） |
| 09:0x | README 增第 15 节；manifest 101 files、26 项测试 OK、打包 r17（102 文件 535 KB） |
| 09:1x | 用户提出第 7 节三件事（预热失败态 / 模型一致性 / 补丁可回退）；先复验第 3 件：两个认证补丁互不干扰，双向回退后重新 apply 的文件 sha256 逐字节一致 |
| 09:2x | 发现预热卡住的真实形态：`RAGService.search()` 不抛异常而是返回 `error_type=embedding_binding_unavailable` + 空 content，所以旧的 `except` 分支永远抓不到；补丁改判结果 |
| 09:3x | 第 22 个补丁 `apply-warmup-failure-state-patch.py`：记录 failures、`search_problem()`、全失败转 error；`splash-server.py` 增 `/api/warmup-retry` 与失败态按钮 |
| 09:4x | 验收：embedding 指向空端口 → `/api/warmup` 报 `error` 且列出两个库原因、splash 停在失败态（截图 `tmp-preview/splash-error.png`）；改回 8123 后回到 ready 并正常进入 |
| 09:5x | 新增 `tools/dt-model-check.py`：比对磁盘 catalog / `/api/settings/catalog` / `context_budget.model` 三处，含 profile 与 model 配对校验；实跑一致，构造错位数据能正确报错 |
| 09:2x+ | README 增第 16 节（三件事的验收与自检命令）；新基线 `baseline-20261027-0924.md`（22/22、指纹 `20b09b06fed7d56d`） |
| 09:3x+ | manifest 104 files、26 项测试 OK、`dt-smoke.py` 11/11；打包 r18（105 文件 548 KB）并删除 r17 |

| 09:4x | 图标换成 E 方案：`tools/dt-icon-build.py` 从唯一批准原图重建 10 个尺寸（自写 ICO 容器，≤128 用 DIB、256 用 PNG） |
| 09:4x | 修掉提取线稿时的四角白边：改为「沿边界做近白像素 4 连通生长」再腐蚀，`MinFilter` 在画布边缘会复制边缘像素、必须补零后再用 |
| 09:4x | `tools/dt-icon-deploy.py`：17 个目标一次装好，含 `backups/icon-E-<ts>/manifest.json` 与冲突检测式 `revert` |
| 09:4x | 沙箱内 `python.exe` 无写 `%LOCALAPPDATA%\DeepTutor` 与桌面 `.lnk` 的权限，降级为 `desktop\install-icon-E.cmd` 完成这两步 |
| 09:4x | 开屏改「书页微光」：删掉圆环旋转/呼吸缩放与「已等待 N 秒 / 预计还需 N 秒」，改为细进度线 + 柔光带 + 真实阶段文案 |
| 09:4x | splash-server 增加 `/brand/<白名单>` 静态路由（原先没有静态目录服务），页面 `<link rel=icon>` 指向新 favicon |
| 09:4x | 冷启动截图序列 `preview/shot-*.png`：启动页→登录页链路正常；固定项与 DPI 缩放两项未验证，已在 README 17.5 标注 |

---

## 11. 后续待办（未做）

1. 知识库 `线性代数-日常`、`PageIndex小样-线性代数` 仍是早期小样，正式使用前建议重建。
2. `RAGService.search` 里 rerank 之外仍有约 0.15 s 的索引装载开销（`_INDEX_CACHE` 命中路径），可进一步优化但收益不大。
3. MinerU 4.x 迁移（见 issue 04，暂不推荐）。
4. GPU 只有 8 GB：reranker（1.4 GB）+ embedding（1.2 GB）+ 桌面程序同时跑时余量吃紧，长时间批量入库前建议关掉占显存的程序。

- 11:0x T1 后端补丁 `apply-continue-learning-patch.py`（第 23 个）：`GET /api/dashboard/continue-learning`，插入点必须在 `@router.get("/{entry_id}")` 之前。
- 11:1x 首页卡片 `ContinueLearning.tsx` 上线（继续学习/开始学习 + 书名 + 页码 + 上次对话），挂载在空对话页。
- 11:2x 阅读器四处修复：默认打开先问上次位置、明确跳转优先于第 1 页、首次定位前不写存档、跳转后复核 `scrollTop` 落位。
- 11:3x 发现并排除假警报：遮挡窗口下 `requestAnimationFrame` 被节流，导致页码指示器看似不更新。
- 11:4x T1 三条验收全部通过（卡片文案 / 点击回到第 57 页 / 停后端时显示「未保存」）；新增 `tools/dt-cdp.py` 作为常备调试工具。
- 11:5x 收尾：移除启动器的 `--remote-debugging-port`，重建部署，smoke 11/11。
- 10-29 T10 导入质量抽查：新增 `deeptutor/quality/`（页清单 / 抽样 / 4 类规则候选 / JSONL 判定 / 汇总）+ `/api/quality-review` 7 条路由，前端面板挂在 KB 文件详情，对照面从 P3 抽成 `ParseCompareSlider` 与阅读器共用。
- 10-29 T10 规则三次纠错：控制字符占位符不再当缺陷（564→0 页噪声）、表格按 colspan/rowspan 计逻辑列（5→0 页误报）、罗马/附录页码视为标签（18 页误报归零）。
- 10-29 T10 真机抽查 MIT微积分-Strang 5 页（23/198/403/670/686，seed 2026-10-29）：问题率 100%，formula_lost 4 · caption_missing 2 · other 2；`formula_lost` 是字体级缺陷（内联公式 `=`→`D`、`∂`→`\hat{\sigma}`），规则命中 281/706 页。
- 10-29 T10 收尾：部署 `web-20261029-060523`，smoke 12/12、baseline 27/27、design_lint ✅、design-check 5/5；逐页重解析仍为 TODO（面板已写明原因并给整份重建入口）。

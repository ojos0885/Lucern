# DeepTutor 本地部署审查包

这是一个在 Windows 11 笔记本上落地 **DeepTutor 1.6.15** 的完整现场快照，包含：
我做的所有代码改动（补丁）、自建组件（本地 GPU embedding 服务）、最终配置（脱敏）、
性能数据、踩过的坑，以及可以直接跑的验证脚本。

面向的读者是 Codex（或任何审查者）：请把这里当作「一份可验证的工程记录」来审，
而不是一份产品交付物。

---

## 1. 一分钟看懂

| 项 | 值 |
|---|---|
| DeepTutor | 1.6.15（PyPI 安装，非 Docker） |
| 运行形态 | 后端 FastAPI `:8001` + 前端 Next.js standalone `:3782` + 本地 embedding 服务 `:8123` |
| LLM | SiliconFlow `deepseek-ai/DeepSeek-V4.1-Flash` |
| Embedding | 自建服务 `Qwen/Qwen3-Embedding-0.6B`（1024 维，fp16，CUDA） |
| 解析 | MinerU 3.4.5 + `pipeline` 后端（CUDA） |
| 重排 | `BAAI/bge-reranker-base` |
| RAG | LlamaIndex，hybrid 检索，chunk 1024 / overlap 100 / top_k 5 / rerank_top_k 12 |
| 鉴权 | 开启；支持自助注册、自助改密；首个用户为 admin |
| 客户端 | Electron 38（`desktop/`，预热进度驱动的 splash）；起不来时回退 Edge app 模式 |
| 主机 | Ryzen 9 7945HX / RTX 4060 Laptop 8 GB / 15.7 GB RAM / Windows 11 26200 |

关键性能（都有对应的验证脚本，见 `tests/`）：

- 49 页中文教材解析：**2.5 s/页**（CUDA），CPU 版是 23.7 s/页
- 328 切片的库重建：全流程 103 s，其中 embedding 21 s
- 检索热查询：**0.21–0.23 s**（修复前 8.3 s；5 次测量见 `tests/last-run.txt`）
- 切片超长率：328 片里 **20 片（6.1%）超过 768 token**，截断线提到 1024 后 **0 片超过**
  （注意：这是「当前这批切片的实测分布」，`chunk_size=1024` 本身**不保证**永不超限）

---

## 2. 包内有什么

```
00-README.md          本文件
01-MANIFEST.md        版本清单、文件哈希、未包含项、如何完整复现
02-LOG.md             完整操作日志（时间线 + 每一步的坑与验证数据）
03-REVIEW-GUIDE.md    逐条声称 → 证据 → 如何自行验证（审查者从这里开始）

issues/               4 份 issue / 设计记录（可直接提给上游）
  01-aliyun-model-discovery.md     DashScope 模型发现 400（已有补丁）
  02-httpx-ssl-context-per-request.md   每次 embedding 重建 SSL 上下文（0.8 s）
  03-local-embedding-vram-growth.md     本地 embedding 服务显存膨胀 → OOM
  04-design-mineru-4-migration.md       MinerU 4.x 迁移评估（结论：暂不升）

patches/              15 个幂等补丁脚本（--check / --revert），作用于 site-packages
local-embed/          自建 embedding 服务（server.py + 启停 + catalog 注册 + 重建脚本）
desktop/              Electron 桌面客户端（main.js / preload.js / splash.html / launch-desktop.cmd）
scripts/              启动/停止/自启的 cmd + vbs + 图标
config/               最终配置快照（API Key、密码已脱敏）
env/                  版本清单、pip freeze、nvidia-smi、用户级环境变量
tests/                可直接运行的验证脚本
```

---

## 3. 建议的审查顺序

1. **`03-REVIEW-GUIDE.md`** —— 我把每条结论写成了「声称 / 证据 / 复现命令 / 风险」，
   建议逐条挑刺，尤其关注「补丁是否会误伤其他 provider」「并发与串行化的取舍」。
2. **`issues/02`、`issues/03`** —— 这两个是性能问题的根因分析，也是我改动的动机，
   如果这两条分析错了，patch 就没有必要。
3. **`patches/*.py`** —— 看改的是什么、怎么保证幂等与可回滚、`--check` 的判据是否可靠。
4. **`local-embed/server.py`** —— 自建服务，重点看 `_gpu_lock` 串行化与缓存回收是否会影响多用户并发。
5. **`02-LOG.md`** —— 全局时间线，包含所有踩坑（其中几条是「先误判、后纠正」，我保留了过程）。

---

## 4. 现场限制（会影响复现）

- **只在这台机器上验证过**：Windows 11、单卡 8 GB、PyPI/中文源可达、`git-bash` 的 curl 不可用（schannel 凭据问题），所以所有下载都改用 Python。
- **依赖 `site-packages` 内部实现**：补丁都打在 `deeptutor` 包的具体文件上，**每次 `pip install -U deeptutor` 后必须重打**（`tests/verify_patches.py` 会报告哪些丢了）。
- **本包不含大文件**：`.venv`（2.0 GB）、模型权重（`.cache` 1.1 GB）、node（100 MB）、知识库向量库都不在这里。`01-MANIFEST.md` 写了完整复现步骤。
- **配置里的密钥已脱敏**：`config/model_catalog.json` 里 `api_key` 只保留前 6 位 + 长度。

---

## 5. 想跑起来最省事的三步

前提：这台机器上服务已经在跑（3782 / 8001 / 8123 在监听）。

```powershell
cd <安装根>\deeptutor-home

# 1. 环境是否健康
.venv\Scripts\python.exe ..\DeepTutor-审查包\tests\health_check.py

# 2. 补丁是否都在（升级 deeptutor 后会有缺失）
.venv\Scripts\python.exe ..\DeepTutor-审查包\tests\verify_patches.py

# 3. 检索延迟 + 质量（cores the SSL patch and the reranker）
.venv\Scripts\python.exe ..\DeepTutor-审查包\tests\bench_search.py
```

期望输出：

```
[PASS] embedding service — model=qwen3-embedding-0.6b device=cuda dim=1024 loaded=True
[PASS] embedding encode — status=200 dim=1024 finite=True
[PASS] backend auth status — enabled=True (expected True)
[PASS] llamaindex preflight — {"ok": true, ...}
[PASS] frontend — status=200
[PASS] resolved embedding config — binding=vllm model=qwen3-embedding-0.6b dim=1024 batch=16
RESULT: OK

warm search: 0.238 0.224 0.212 0.229 0.241 median 0.229s
bare HTTP embedding: median 54 ms
EmbeddingClient.embed: 0.055s
top-1 score=0.9948 page=36          # 这是 rerank 后的 top-1 相似度，不是准确率

96 chunks in 8.62s -> 11.1 chunks/s
applied: 13/13
```

---

## 6. 我希望你重点看什么

1. **`patches/apply-parallel-embedding-patch.py` + `local-embed/server.py` 的并发模型**：
   我们把 embedding 请求批并发调成 4，但在服务端又把 forward 串行化了（`_gpu_lock`）。
   这两个决定是否矛盾？在单卡 8 GB 上这是正确的取舍吗？会不会在多用户场景下退化成排队？
2. **`apply-httpx-shared-ssl-patch.py` 的 SSL 处理**：非 https 端点直接 `verify=False` 是否可接受？
   `disable_ssl_verify_enabled()` 的语义有没有被改变？
3. **`apply-profile-chunk-cachebust.py`**：改写 Next 构建产物里的 chunk 文件名与引用，
   风险手法（依赖 `.next` 内部结构）。有没有更稳的做法（比如自建 Next 路由页面）？
4. **`apply-account-route-patch.py`**：通过 `routes-manifest.json` rewrite 把 `/account`
   转到 8001，是否会破坏 Next 的其他路由或缓存语义？
5. **数值是否可信**：`03-REVIEW-GUIDE.md` 里每条数字都给了复现命令，请抽查，
   尤其「搜索 8.3 s → 0.21–0.23 s」是否被别的因素（索引缓存、模型预热）混淆。

---

## 7. 一句话总结

这是一台 **8 GB 显卡的 Windows 笔记本**上把 DeepTutor 从「能跑」推到「每天用」的记录：
换了本地 embedding（查询侧 1630 ms → 41 ms，约 40 倍；端到端检索 8.3 s → 0.21 s，
其中后一段还叠加了 SSL 上下文补丁与 reranker 换小模型）、修了两个上游性能 bug、
补了鉴权与自启动、并在 MinerU 与 reranker 上做了有数据支撑的取舍。

**Codex 审查后的修订（v2）**：第一轮审查 26 项回归里 18 项失败，问题集中在
「补丁管理 / 失败处理 / 验证机制」而不是方案本身。我们已按意见逐条修完，
现在 `review_tests.py` **26/26 通过**；修复内容见本文件第 8 节与 `03-REVIEW-GUIDE.md` 的 F 节。

---

## 8. Codex 审查后的修订记录（v2）

第一轮审查的 26 项定向回归由 8 通过 / 18 失败 → 现在 **26 通过 / 0 失败**
（`python -B review_tests.py DeepTutor-审查包`）。

| 审查意见 | 处理 |
|---|---|
| P1-1 缓存补丁 `--check` 会覆写已存在的 `.v2.js` | `--check` 纯只读；已存在的 `.vN.js` 永不覆盖；两个根都不存在时非零退出 |
| P1-2 缺安装时补丁仍退出 0 | 所有脚本缺目标 → 非零退出；`verify_patches.py` 以退出码为准 |
| P1-3 `--revert` 会「应用」补丁 / 恢复整个文件撤销别的补丁 | 全部改成**逆向替换**（rerank 的两条补丁互不影响）；阿里云、MinerU 明确拒绝 revert 并返回非零 |
| P2-4 `verify_patches.py` 把未知输出当成功 | 未知输出 = unclear = 失败；运行前后对 `site-packages` 做 SHA-256 快照，检测到写入即失败 |
| P2-5 `health_check.py` 在服务未加载模型、鉴权关闭、前端 404 时通过 | 现在要求 `loaded=true` + 真实编码 + `auth.enabled=true` + preflight + `/login` 200；会话 token 缺失时直接失败 |
| P2-6 reindex 超时 / 列表 403 仍成功 | 超时、非 200 列表、非 `ready` 终态、签名不符都算失败；`--timeout 0` 必定失败 |
| P2-7 embedding 服务的 `model` / `dimensions` / `base64` 被静默忽略 | 未知 `model`、`dimensions`、非 float 的 `encoding_format` 都返回 400；响应 `model` 恒为真实模型名 |
| P2-8 SSL 补丁忽略 `SSL_CERT_FILE` | 先读 `SSL_CERT_FILE`/`SSL_CERT_DIR`，没有再回退 certifi |
| P2-9 reranker 回退可能仍落回 CUDA | 回退显式 `device="cpu"` |
| P2-10 `/account` rewrite 不校验 destination | `has_rewrite()` 现在比对 destination |
| P2-11 并发批次失败后其余批次继续跑 | `asyncio` 任务化，失败即取消未完成任务并排空；进度回调移到校验通过之后 |
| P2-12 回滚规范化补丁会撤销改密功能 | 两条鉴权补丁的常量与逆向替换解耦，t26 覆盖 |
| 文档：数字与措辞 | 删掉「300 倍」；0.213 → 0.214–0.229 s；0.9948 标为相似度而非准确率；区分 allocated/reserved；`chunk_size=1024` 不保证永不截断 |

新增 `scripts/update-manifest.py`：任何文件改动后重新生成 `01-MANIFEST.md` 的哈希表
（审查者与 `review_tests.py` 都按这张表校验，因此它本身不入表）。

其余待办（本包内已标注，不做隐瞒）：长跑 24 h 的显存曲线、通用语料上的 embedding 评测、
以及 `patches/` 全部依赖 `deeptutor 1.6.15` 内部实现这一前提。

## 9. 启动慢的根因与 warm-up / splash（v3）

冷启动时后端进程**不导入** torch / sentence_transformers / llama_index（`import deeptutor.api.main` 只要 3.5 s），
所以第一次检索才一次性付清全部代价：

| 阶段 | 实测 |
|---|---|
| `import llama_index` 检索管线 | 4.2 s |
| `import torch` | 3.6–3.9 s |
| `import transformers` | 4.5 s（累计 8.1 s） |
| `import sentence_transformers` | 再 6.7 s（累计 14.8 s） |
| `CrossEncoder` 载入 `bge-reranker-base` | 2.4 s |
| 首次 `predict`（CUDA 预热） | 0.46 s |
| **冷查询合计** | **20.4 s** |

这不是「模型缓存慢」，而是**加载发生在错误的时刻**：用户点进页面时，重活一次全压在那一次查询上。

`patches/apply-warmup-patch.py` + `patches/warmup_module.py` 增加了一个后台预热线程，
挂在 `main.py` 的 lifespan **末尾**（`app.state.ready = True` 之后、`yield` 之前启动），
另加 `GET /starting`（启动进度页）与 `GET /api/warmup`（只读探针）。

三种挂载位置的实测对比（同一台机器、冷启动、干净进程）：

| 启动点 | 后端可用 | 前端可用 | 完全就绪 |
|---|---|---|---|
| 不预热（基线） | 39.4 s | 41.5 s | 首查另付 20 s |
| `import` 时启动 | 61–62 s | — | 63–65 s |
| lifespan 开始处 | 63.5 s | — | 67.0 s |
| **lifespan 末尾（采用）** | **31.5 s** | **33.7 s** | **61.7–91.0 s**（随磁盘缓存波动） |

预热内容：先用 2.4 s 载入 reranker，再对**索引最大的两个本地知识库**各跑一次检索
（实测 `解析验证-北大高数` 2.77 s、`线性代数-日常` 0.19 s），因为 LlamaIndex 的 `_INDEX_CACHE` 最多留两个。
预热失败只记日志，不影响服务可用（`status=error`，splash 会照常放行）。

`DEEPTUTOR_WARMUP=0` 可整体关闭。

启动器 `scripts/launch-deeptutor.vbs` 相应改成：后端一就绪（约 31.5 s）就打开
`http://127.0.0.1:8001/starting`，由该页轮询 `/api/warmup` 显示进度，预热完成后自动跳到 3782 的 `/chat`。
这样用户看到的是分段进度（加载检索依赖 → 加载重排模型 → 预热索引 1/2 → 就绪），不是一张白屏。

---

## 10. 启动还剩 27 秒花在插件扫描上（v4）

warm-up 之后，后端从 39.4 s 降到 31.5 s 可用，但「31.5 s」本身仍然很慢。逐阶段插桩
（临时给 `main.py` 加 `_t(label)`，测完还原）定位到唯一的异常项：

| lifespan 阶段 | 耗时 |
|---|---|
| `lifespan start` | 1.50 s |
| **`validate_tool_consistency`** | **27.01 s** |
| 其余（路径、设置、模型目录、健康检查等） | 合计 < 0.3 s |

调用链：`validate_tool_consistency()`（`api/main.py:46`）→ `get_tool_registry()` → `load_plugins`
→ `plugins/registry.py:276 _installed_records` → `registry.py:597 _manifest_files(dist)` → `dist.files`。
cProfile 显示 `_manifest_files` 占 13.3 s，其中 `importlib.metadata.skip_missing_files` 13.2 s，
最终是 **`nt.stat` 被调用 56,377 次（10.4 s）**——对 239 个已安装 distribution 逐个 stat 全部文件。

`patches/apply-plugin-scan-patch.py` 的改法：先读每个 dist 的 `RECORD`，只挑文件名以
`manifest.json`（`MANIFEST_FILENAME`）结尾的成员，再 `dist.locate_file()` 去读；没有 RECORD 的
（可编辑安装 / egg）退回原来的 `dist.files` 全量扫描。

- 等价性验证（`tmp-test-scan.py`）：239 个 dist，慢路径 11.78 s / 快路径 0.21 s，两边命中的
  插件清单集合完全一致。
- 结果：`get_tool_registry()` **14.4 s → 0.62 s**，工具数仍为 101 个；
  **后端可用 31.5 s → 13.2 s，完全就绪 61.7 s → 30.3 s**。

---

## 11. 桌面客户端（Electron，v4）

浏览器标签页里没有「启动过程」的位置，所以最后做了一层真正的窗口外壳：`desktop/`。

| 文件 | 作用 |
|---|---|
| `main.js` | 启动 splash（520×400）→ 轮询 `:8001/api/warmup` + 探测 3782 端口 → 就绪后放大到 1280×860 并 `loadURL(:3782/chat)`；服务没起时自动跑 `silent-start.cmd`；单实例锁、无菜单栏、外链走系统浏览器、导航只允许 8001/3782 |
| `preload.js` | 用 `contextBridge` 只暴露 `boot.onProgress`，渲染进程拿不到 Node |
| `splash.html` | 暗色渐变 + conic-gradient 进度环（读真实 `progress`）+ 阶段文案 + 不确定态流动条 + 错误提示 + Esc 关闭 |
| `launch-desktop.cmd` | 清掉 `ELECTRON_RUN_AS_NODE` 后启动 Electron；起不来则回退 Edge app 模式（`--app=:8001/starting`），再不行才丢给默认浏览器 |

动画与预热是对齐的：进度条读的是 `/api/warmup` 的 `progress`（5 → 12 → 25 → 35+ → 100），
`enterApp()` 另外保证 splash 至少显示 1.2 s，避免一闪而过；预热失败（`status=error`）也照常放行。

**未验证项（如实标注）**：Electron 的 GUI 进程在本机的沙箱会话里无法启动——渲染进程创建前
就以 `0xC0000005` 崩溃，`--no-sandbox / --disable-gpu / --in-process-gpu / --single-process /
--use-angle=swiftshader` 五种组合结果相同，而同一台机器上 headless Chrome 正常，因此判断是
沙箱限制 GUI Chromium。**结论：代码与依赖已就位，能否弹出窗口需要在实际桌面上双击验证**；
`splash.html` 的视觉已用 headless 渲染确认（`preview/client-splash.png`），`launch-desktop.cmd`
里的 Edge app 模式是后备路径。

---

## 12. v5：双击链路修复 + 预热压到 13 s

### 12.1 双击打不开的真正原因

旧 `launch-desktop.cmd` 只负责拉起 Electron，后端由 Electron 主进程负责启动。Electron 在沙箱里
必然崩溃，于是**没有任何进程去启动后端**，回退分支又把 Edge 指向 `:8001/starting`（服务没起＝空白页）。

新启动器的顺序：

1. 用 `TcpClient` 探 `127.0.0.1:8001`；不通就先 `start "" /b wscript.exe start-hidden.vbs` 静默拉起后端；
2. `start "" /b electron.exe`，5 次 ×1 s 用 `tasklist` 判断存活；
3. 不存活就等 8001 通（最多 90 s），再 `msedge --app=http://127.0.0.1:8001/starting --window-size=1280,860`。

全程写 `data/launch-desktop.log`。实测日志（本机）：

```
launcher start → backend not listening, starting silently → launching electron
→ electron exited, using fallback → opening edge app window
```

约 **15.4 s** 后 `/api/warmup` 变 ready，Edge 窗口自动从 splash 跳到 `/chat`。

### 12.2 预热：61.7 s → 30.3 s → 13.3 s

两个改动都指向「不要在用户等待时做重活」：

| 改动 | 做法 | 收益 |
|---|---|---|
| reranker 搬到常驻服务 | `local-embed/server.py` 新增 `POST /v1/rerank`（`AutoTokenizer` + `AutoModelForSequenceClassification`，fp16），应用侧 `patches/apply-rerank-remote-patch.py` 让 `rerank_nodes` 走 HTTP，失败回退本地 | 应用进程彻底不再 import torch / transformers / sentence-transformers（约 14.8 s） |
| embedding 模型在服务启动时就加载 | `LOCAL_EMBED_PRELOAD=1`（默认开），后台线程加载；`start-embed.cmd` 由登录启动项拉起 | 14 s 的模型加载与后端 12 s 的启动**并行**，不再落在预热里 |

两个模型并发加载会撞上 `NotImplementedError: Cannot copy out of meta tensor`（同一进程里两次 HF
加载抢 `low_cpu_mem_usage` 路径）。修法：加 `_LOAD_LOCK` 串行化加载，并且 embedding 先在 CPU 上
构造再 `.to(cuda).half()`。

实测里程碑（干净进程）：

| 场景 | 后端可用 | 预热完成 | 首查 |
|---|---|---|---|
| v3（仅 warm-up） | 31.5 s | 61.7 s | 20.4 s |
| v4（插件扫描补丁） | 13.2 s | 30.3 s | ~5 s |
| v5（服务常驻 + 预加载） | 11.8 s | **13.3 s** | **1.0 s** |

预热阶段计时（`/api/warmup` 的 `stages`）：import 检索依赖 2.46 s、探测远程重排 0.03 s、
首次检索大库 1.57 s、小库 0.19 s，合计 4.25 s（其余是等后端起来与模型加载）。

常驻服务由 `desktop/install-embed-autostart.ps1` 写入登录启动项
（`...\Startup\DeepTutor-Embedding.lnk`，窗口样式 7，静默）。

### 12.3 启动时的黑框

双击后先闪一个黑色控制台窗口，来源有两个，分别处理：

1. **控制台窗口**：`launch-desktop.cmd` 里有 `powershell` 探活与 `tasklist` 轮询，直接双击必然先起一个控制台帧。
   改法是把快捷方式指向 `desktop/launch-desktop.vbs`（`sh.Run cmd /c ...hidden, 0`），
   并在 `.cmd` 开头加守卫：`if /i not "%~1"=="hidden"` 就重新经 VBS 以隐藏方式启动自己再退出。
   实测：修完后 5 秒、15 秒两次截屏都**没有**任何控制台窗口。
2. **Electron 窗口早于首帧显示**：`ready-to-show` 在某些 GPU 上会早于第一次绘制触发，于是先看到一个黑矩形。
   改成在 `did-finish-load` 之后才 `win.show()`（仍保留 4 秒兜底），并新增 `data/electron.log`
   记录 `app ready / loading splash.html / did-finish-load / did-fail-load / render-process-gone`，
   以后窗口异常可以直接看日志判断是加载失败还是绘制问题。

### 12.4 首页三条推荐语：可轮换 + 能独立读懂

两个问题都出在 `deeptutor/services/suggestions.py`：

1. **刷新页面推荐语不变**。缓存 TTL 是 6 小时，且素材指纹不变就不重新生成，
   于是 F5 只是把同一批三条再发一次。补丁 `apply-starter-rotation-patch.py`
   把生成数从 3 提到 9（`_POOL_COUNT`），缓存保存整池，
   每次读取用 `starters.spin` 计数器取下一个三条窗口——刷新就是换一批，
   不额外调用模型。手动「换一批」按钮仍会真正重新生成。
2. **第一条看不懂**（如「定理5.3里l1和l2大小关系的作用」）。提示词原本只说
   「点出具体概念」，没要求脱离上下文可读。补丁在 ZH/EN 提示词里加了硬规则：
   指向编号（定理 5.3、第 3 章、第 7 题）时必须同时点明所属课程或材料，
   例如「《高等数学》定理 5.3 为什么要求 $l_1>l_2$」。

### 12.5 只靠提示词不够：代码里也要守住这两条

第一版只改了提示词，结果仍然出现「定理 5.3 中 l1 与 l2 的大小讲究」，
而且「换一批」按钮返回整个池子、首页一次刷出 9 条。补丁
`apply-starter-label-guard-patch.py` 把两条约束放进代码：

1. `_sanitize()` 里加 `_self_contained(label)`：命中裸编号引用
   （`定理 5.3`、`第 3 章`、`习题 12`…）且整行没有《》、也没有课程名
   （高等数学/线性代数/数学分析/概率论/…）的一律丢弃 —— 少一条好过一条读不懂。
2. `refresh_suggestions()` 返回前过 `_sliced()`，只给下一窗三条；
   之前它把 9 条整池返回，正是「同时刷出过多条目」的原因。

实测：`_sanitize` 对 5 条样本保留 3 条（丢掉「定理 5.3…」与「第 3 章…」）；
`GET` 连续三次各给 3 条且互不相同；`POST /suggestions/refresh` 也返回 3 条。

实测（重新生成后）：一次生成 9 条，连续三次加载分别给出三组不同的三条，
示例：「行列式为零为什么不一定无解」「克拉默法则的适用前提是什么」
「交换两行为什么让行列式变号」。

### 12.6 启动链重排（v6）：窗口 0.2 s、后端 19 s、可用 26 s

三处改动，目标都是「别让用户盯着黑屏/空窗等」：

1. **新增 `desktop/splash-server.py`（端口 8099）** —— 一个 ~200 行的 `http.server`，启动即绑定（实测 0.15 s），
   页面与 `/api/state` 同源，代理后端 `/api/warmup`。登录时由 `DeepTutor-Splash.lnk` 预热常驻，
   所以双击时窗口只需打开、无需等待端口。
2. **启动器改成「先窗口、后服务」** —— `launch-desktop.cmd` 的顺序是：拉起 splash 服务 → 立刻开 Edge app 窗口
   → 再在后台起后端。端口探测从 `powershell TcpClient`（每次 ~0.9 s）换成 `netstat`（~0.1 s），
   三个探测以前白花 ~3 s。
3. **新增 `desktop/fast-start.cmd`** —— 绕过 `deeptutor.exe start` 的 Python CLI 包装
   （它要先 import 整个应用 ~3.5 s、再 spawn 一次 detached worker、再 spawn uvicorn，
   合计比直接起 uvicorn 多 ~10–14 s），并**并行**启动后端与 Next 前端（原来要等后端就绪才起前端）。

登录自启（`start-hidden.vbs`）也改走 `fast-start.cmd`，因此开机后服务在 ~20 s 内就绪，
用户双击时通常已经是热启动。

实测（本机，冷启）：

| 阶段 | 改前 | 改后 |
|---|---|---|
| 窗口出现 | 12–14 s（先起服务再开窗） | **0.2–0.3 s**（splash 已常驻）/ 约 2 s（Edge 冷启） |
| 后端可服务 | 25–26 s（走 CLI） | **19 s**（直接 uvicorn） |
| 前端可访问 | 后端就绪 + 3–4 s | **7–10 s**（并行启动） |
| 完全可用（预热完成） | 30–32 s | **25–26 s** |
| 登录后热启动双击 | 15 s（等后端） | **约 3 s**（直接进界面） |

剩余瓶颈（如实标注，未优化）：`import deeptutor.api.main` 本身 **6.1 s**（`importtime` 实测：
`services.llm` 1.24 s、`model_selection.tasks` 1.25 s、`fastapi` 1.03 s），
以及预热时 `import 检索依赖` 4.8–5.1 s。这两块要再快，只能拆分子模块做惰性导入，属于侵入式改动，暂不做。

### 12.7 单实例：只允许一个 DeepTutor 窗口

Edge `--app=` 模式本身没有单实例行为，点几次图标就开几个窗口，全都写同一个本地后端。
现在的做法是在启动器里前置一次「找窗口」：

- `desktop/focus-app.ps1` 用 `EnumWindows` 找标题含 `DeepTutor` 的可见窗口（同时匹配 `msedge` / `electron` / `ApplicationFrameHost` 进程），
  找到就 `ShowWindow(SW_RESTORE)` + `SetForegroundWindow` 并返回 0；找不到返回 1。
- `launch-desktop.cmd` 在开窗口之前先跑它，返回 0 就直接退出；**但退出前还会检查 8001**——
  窗口在、后端却死了（手动停了服务、崩溃、重启后窗口被还原）时，仍然会把服务拉起来，只是不再开第二个窗口。
- 结果通过 `data/focus-result.txt` 回传而不是只靠 `%ERRORLEVEL%`：重定向失败时命令根本不执行，errorlevel 会保留上一次的值，
  曾经因此误判成「已有窗口」而静默退出。

实测三种情形：

| 情形 | 行为 | 实测 |
|---|---|---|
| 无窗口 | 开一个窗口 | 窗口 3.3 s 出现 |
| 已有窗口 + 后端在跑 | 只聚焦 | 窗口数 1→1，日志 `existing window focused` |
| 已有窗口 + 后端已死 | 聚焦 + 拉服务 | 10 s 后 8001 恢复，窗口数仍为 1 |

顺带修掉的第二个问题：Edge 的「翻译此页面？」气泡会盖住侧栏，启动参数加了
`--disable-features=Translate,TranslateUI --lang=zh-CN --no-first-run`。

### 12.8 翻译气泡："翻译 英语 页面？"

页面明明全中文，Edge 却弹「翻译 英语 页面？」，气泡正压在侧栏上。原因不在语言设置，而在页面声明：
所有预渲染页面都写着 `<html lang="en">`，根布局也编译成了 `lang:"en"`（`server/chunks/5976.js`）。
Edge 据此判定「英文页面里有中文」→ 建议翻译。

`patches/apply-html-lang-patch.py` 把两棵前端树里的 `lang="en"` / `lang:"en"` 统一改成 `zh-CN`：

- 静态预渲染页：`.next/server/app/**/*.html`（42 个）
- 根布局 chunk：`.next/server/chunks/5976.js`（动态路由 `login` / `chat` 等走的这一份）

改完需要重启前端（`node server.js`）才生效；验证：`curl /login` 应返回 `<html lang="zh-CN" …>`。
补丁同样是幂等的，支持 `--check` / `--revert` / `--home`。

### 12.9 A 部分收尾：失败分类 / 可展开详情 / 端口避让 / 首启清单 / 预热徽标

对应《DeepTutor-客户端体验清单》A7、A9、A10、A11、A12 五项，一次改完。

| 项 | 做法 | 实测 |
|---|---|---|
| A7 启动失败分类 | 新增 `desktop/splash-server.py` 的 `GET /api/diagnose`，返回 `classification`：`backend-down`（日志有 Traceback 时提示“刚退出、日志有报错”；`BACKEND_STATE=blocked` 时提示端口被占）、`frontend-down`、`embedding-down`、`warmup-error`、`ok`。页面在等待 ≥20 s 且分类非 ok 时进入失败态，给「重试」「打开日志文件夹」 | 杀后端 → `backend-down`；杀 node → `frontend-down`（提示“接口已就绪，但前端 3782 没有监听”） |
| A9 启动过程可展开 | splash 上 `查看启动详情` 折叠面板：三行服务状态（端口/是否就绪）+ 预热各阶段耗时 + 日志末尾（自动滤掉 uvicorn 的例行三行） | 截图 `preview/splash-detail.png` |
| A10 端口占用避让 | 新增 `desktop/pick-ports.py`：先 `connect_ex` 判活再 bind（Windows 上 `SO_REUSEADDR` 会让 bind 对已占端口也成功，早期版本因此全判 free），自家进程（`/api/warmup`、`/health`、页面含 `DeepTutor`）不挪；结果写 `data/ports.env`，`fast-start.cmd` / `start-splash.cmd` / `launch-desktop.cmd` 都读它 | 占住 8001+3782 → `backend=8002 frontend=3783`，`3783/login` 200、`3783/api/courses` 401（代理指向 8002 正确） |
| A11 首启准备清单 | `/api/diagnose` 的 `first_run.checks`：LLM 已配置 / 账号已创建 / 知识库数量 / embedding 8123；未齐时 splash 列缺项 + 「去配置 →」，**不自动跳转**，另给「先进入界面」 | 单元测试：空目录 → 3 项 False；补齐后 complete=True |
| A12 预热常驻可见 | 新增 `patches/apply-warmup-badge-patch.py`：写 `public/badge.js` 并注入根布局 chunk（`5976.js`）与 43 个预渲染 html；右下角胶囊「正在预热检索 · 阶段 NN%」，ready 自动消失 | `--check` → layout=applied、html=43/43（两棵树）；`/login` 含 `/badge.js` |

新增/改动文件：`desktop/pick-ports.py`（新）、`desktop/splash-server.py`（重写）、`desktop/badge.js`、`patches/apply-warmup-badge-patch.py`（新）、`desktop/{launch-desktop.cmd,fast-start.cmd,start-splash.cmd}`（改）。

### 12.10 个人资料页出现两个「修改密码」：根因与修复

现象：`/profile` 底部出现**两个**「修改密码」卡片。

根因：`apply-profile-password-link-patch.py` 的幂等判定用的是卡片里的英文副标题
（`MARKER = "Change your account password"`）。后来副标题被改成中文文案
（`设置一个新的登录密码`），脚本再跑时找不到旧 MARKER → 判定「未打补丁」→ 又插了一张。
`--check` 也沿用同一判定，所以一直报 applied，掩盖了重复。

修复（两层）：

1. **判定改用链接而不是文案**：`CARD_MARK = 'href:"/account"'`。
   任何指向 `/account` 的卡片都算「我们的卡片」，与措辞无关。
2. **脚本能自愈**：`apply()` 发现多张卡片时会保留第一张、删除其余并打印
   `removed N duplicate card(s)`；`--revert` 现在删除**全部**卡片，不再只删一张。

同时给 `apply-profile-chunk-cachebust.py` 加了 `--bump`：卡片内容变了就得换文件名（Next 的
`immutable` 缓存会一直喂旧字节），`--bump` 把当前最新 chunk 复制成下一个版本号并重写所有引用。
本次从 `.v3.js` → `.v4.js`，浏览器重新拉取后只剩一张。

**同类问题排查结果**：对其余 20 个补丁的插入点做了重复计数（`DEEPTUTOR_PATCH` 标记、
`href:"/account"`、`/badge.js`、`app.include_router(...)`、`lang="zh-CN"`），
只有 `auth_self_service`（6）、`parallel_embedding`（2）、`rerank_truncation`（2）等
出现在**不同文件/不同锚点**上，属预期；同一锚点重复插入的只有本次这一个。

---

## 13. T9 / K5：真正能恢复的备份

在此之前，"备份"只覆盖 `data/user/settings/`（`backups/settings-*.zip`）—— 设置回来了，
但对话、错题、复习状态、教材引用关系全都没了。T9 把这条链路补完整。

### 13.1 备份里到底有什么

`tools/dt-backup.py export` 打包的是**学习数据**，不含可重建的东西：

| 进备份 | 说明 |
|---|---|
| `user/settings/` | 模型与服务配置、解析设置、界面设置（含 API Key 与账号哈希） |
| `user/workspace/` | 教材与阅读材料、笔记本、草稿、建议缓存 |
| `knowledge_bases/` | 每个库的 `version-N/`（docstore + 向量 + bm25 + meta）与原文 |
| `system/auth/`、`users/` | 账号（bcrypt 哈希，不是明文） |
| `memory/`、`partners/`、`cron/` | 伙伴、记忆、定时任务 |
| `user/chat_history.db` | 会话、消息、题目、作答、复习状态（`practice_review_*`） |
| `user/usage.sqlite3` | 用量统计 |
| `system/web-source-sync.sqlite` | 网页来源同步记录 |

**不进备份**（写进 manifest 的 `excluded`，恢复时也不会覆盖）：

- `user/runtime/`（前端运行副本，105 MB，安装包可重建）
- `parse_cache/`（23 MB 解析缓存，可重建）
- `user/logs/`、`electron-profile/`
- 模型权重（`.cache/modelscope`，3.2 GB，可重新下载）

数据库不是直接复制文件：`sqlite3.Connection.backup()` 做一致性快照，避免服务运行时
拿到半写状态。

### 13.2 三个命令

```powershell
# 打包（默认写到 backups/，约 12 MB / 2 秒）
.venv\Scripts\python.exe tools\dt-backup.py export

# 打包但不含密钥（分享给别人复现问题时用，3 个含密钥文件被替换为 ***REDACTED***）
.venv\Scripts\python.exe tools\dt-backup.py export --no-secrets

# 校验：解压到临时目录，逐文件比对 sha256 + 每张表行数 + 学习数据清点
.venv\Scripts\python.exe tools\dt-backup.py verify backups\DeepTutor-backup-2026xxxx-xxxxxx.zip

# 恢复到隔离目录（演练，不碰正式数据）
.venv\Scripts\python.exe tools\dt-backup.py restore backups\xxx.zip --into D:\tmp\dt-restore
```

桌面上的 `desktop\backup-now.cmd` 是「打包 + 立刻校验」的一键版本（双击可用）。

### 13.3 恢复为什么要"演练"和"改写路径"

备份里的路径是**绝对路径**：`data/knowledge_bases/kb_config.json` 里 18 处
`C:\...\deeptutor-home\...`、`llamaindex.json` 里的 reranker 模型路径。换机器或换目录
直接解开，应用会指向不存在的文件 —— 表现为"库还在但检索不到"。

`restore` 会把这些路径改写成目标位置（`rewrite_paths()`，只处理 `.json/.yaml/.yml/.txt`），
然后跑一遍数量核对：

- 每个数据库的每张表行数必须与 manifest 一致
- 每个知识库必须有 `version-*` 目录且 `metadata.json` 存在
- 学习数据清点（会话 / 消息 / 笔记本 / 复习项 / 教材 / 设置）逐项一致

默认恢复到隔离目录。确认没问题后再 `--apply` 覆盖正式数据：

```powershell
# 覆盖前会自动把现有数据打包到 backups\pre-restore-<时间>，可回滚
.venv\Scripts\python.exe tools\dt-backup.py restore backups\xxx.zip --apply     # 需输入 RESTORE 确认
```

`--apply` 会拒绝在服务运行时执行（先 `desktop\stop-app.cmd`）—— 否则数据库正被写，
恢复出来的文件互相对不上。运行时的 `user/runtime`、`parse_cache`、`user/logs` 与根目录
`*.log` 会被保留，不需要为了恢复而重新复制 105 MB 的前端。

### 13.4 恢复后怎么确认"真的能用"

```powershell
.venv\Scripts\python.exe tools\dt-smoke.py
```

10 项只读检查：

```
[ok]   后端端口在监听 — 8001
[ok]   预热状态 — ready（12.0s，已预热 2 个知识库）
[ok]   前端端口在监听 — 3782
[ok]   设置里的端口与实际一致 — 8001/3782
[ok]   对话数据 — sessions=1 messages=2 review_items=0
[ok]   最近会话标题 — 行列式两行成比例等于零
[ok]   知识库数量 — 3
[ok]   知识库索引：解析验证-北大高数 — 4 个版本，最新 version-4（1024d, qwen3-embedding-0.6b）
...
10 项检查：10 通过，0 警告，0 失败
```

可以带期望值做回归：`--expect-sessions 1 --expect-kbs 3`。

### 13.5 实测记录（2026-10-27）

- `export`：394 文件、23.8 MB 原始、**12.0 MB zip、2.2 秒**
- `verify`：394 个 sha256 全部一致，表行数与学习数据清点全绿
- `restore --into`（隔离目录）：8 个文件的绝对路径被改写，`kb_config.json` 里旧路径残留 0 处，
  3 个知识库的 version 目录齐全，会话标题可读
- `restore --apply`：自动快照 → 覆盖 → 重启 → `dt-smoke.py` **10/10 通过**
- 演练中发现并修掉两个真问题：
  1. `--apply` 原实现会把 `data/user/runtime/` 一起删掉（只按顶层目录名判断"保留"，
     而 runtime 在 `user/` 下面）→ 改为逐层遍历的 `clear_preserving()`，只删"不是保留子树"的节点。
  2. `desktop/*.cmd` 里用 `netstat | find` 判端口，在 Git Bash/MSYS 环境下 `find` 可能是
     Unix 版本（报 `find: ':8001 ': No such file or directory`，端口判断永远失败）→
     统一改用 `%SystemRoot%\System32\findstr.exe`。

### 13.6 还没做的

- **托盘/界面入口**：目前是命令行与桌面快捷方式，应用内还没有"导出/恢复"面板。
- **增量备份**：每次全量 12 MB，没有做差异备份。
- **加密**：`export` 默认包含 API Key 与账号哈希，文件本身不加密；分享请用 `--no-secrets`。
- **跨版本迁移**：备份里记了 `app.deeptutor` 版本，但没有做"低版本恢复到高版本"的自动迁移。

## 14. Phase 0：立项准备（P0-1 / P0-2 / P0-3 / P0-5）

### 14.1 P0-1 固定基线

`tools/dt-baseline.py` 现场采集、不靠手写：版本表、站点包指纹（`.py` 数量 + 逐文件 sha256 汇总）、
每个 `apply-*.py --check` 的分类结果（applied / missing / unclear / error）、数据侧计数、运行时端口与自启项。

```
python tools/dt-baseline.py            # 写 baselines/baseline-<ts>.md
python tools/dt-baseline.py --check    # 只打印 JSON 摘要，未全 applied 时退出码 1
```

当前基线：`baselines/baseline-20261027-0924.md` —— deeptutor 1.6.15、补丁 **22/22**、
站点包 30,885 个 `.py`、指纹 `20b09b06fed7d56d`、torch 2.14.1+cu126、node v22.23.4。
（上一份 `baseline-20261027-0808.md` 是 21/21、指纹 `2ebe0a93c2d39f77`；再往前
`baseline-20261027-0536.md` 20/20、`4d319af4ea9a5118`，`baseline-20261027-0458.md`
20/20、`c2813dd6f3911235` —— 相邻两份一比就能看出每一轮改了什么。）

### 14.2 P0-2 源码构建

```
git clone --depth 1 --branch v1.6.15 https://github.com/HKUDS/DeepTutor.git dt-src
cd dt-src/web && npm install && npm run build
```

- 源码在前端的 `web/`，顶层 `deeptutor_web/` 只是发布时的空壳（`__init__.py` 里写明）。
- 实测：`npm install` 942 包 / 1 分钟 / 960 MB；`npm run build`（`NODE_OPTIONS=--max-old-space-size=6144`）**2m0.177s**，产出 `.next/standalone` 90 MB。
- `scripts/build.mjs` 先 `copyPdfjsAssets()`，再 `next build --webpack`，成功后把 `.next/static` 与 `public` 复制进 standalone。

### 14.3 P0-3 构建 → 部署 → 回退（这一步是分水岭）

```
python tools/dt-web-deploy.py build            # 只构建
python tools/dt-web-deploy.py deploy --restart # 部署 + 重打前端补丁 + 重建运行副本 + 重启
python tools/dt-web-deploy.py status
python tools/dt-web-deploy.py revert [web-<ts>]
```

`deploy` 做五件事：

1. 备份当前模板到 `backups/web-<ts>/`；
2. 停服务 → 清空 `.venv/.../deeptutor_web`（保留 `__init__.py`）→ 拷入新的 standalone + `.next/static` + `public`；
3. 重打 4 个前端补丁（语言、徽标、`/account` rewrite、个人资料页改密卡），再 `--bump` 给 profile chunk 换文件名；
4. 重建 `data/user/runtime/web`（`fast-start.cmd` 直接跑运行副本、不走 launcher，所以占位符替换要在这里做）；
5. 重启服务，并用 `dt-baseline.py --check` 复核补丁状态。

部署后实测：`/login` 200 且 `lang="zh-CN"`、`/profile` 只有一张「修改密码」卡（chunk 已到 `.v1.js`）、`/badge.js` 200、`dt-smoke.py` **10/10**。

### 14.4 P0-5 浏览器控制

`chrome --headless=new --remote-debugging-port=<port> --remote-allow-origins=*` + CDP 脚本，
用 `deeptutor.services.auth.create_token(...)` 生成管理员 `dt_token` 写进 cookie，再逐页导航截图。
已点检 `/chat` `/settings/general` `/space/questions` `/notebooks` `/learning` `/account` `/profile`。
长任务建议每页单开一次会话（同一进程连续导航偶发挂起）。

### 14.5 仍未做

- **P0-4** 20 个固定验收案例：**已完成**，见第 15 节。
- 源码版与补丁版目前是「同一套补丁、不同前端来源」；同一个功能若在源码里实现，应同时删掉对应补丁，避免双份逻辑。

### 14.6 切到源码构建时踩到的两个坑

**（一）补丁里写死的 chunk 文件名，源码一构建就失效。**

`apply-warmup-badge-patch.py` 原来把目标写死成 `.next/server/chunks/5976.js`，源码构建后编号变成 `3896.js`，
`--check` 直接报 `layout=not applied`；`apply-profile-chunk-cachebust.py` 原来写死 `page-da01eaf347d7f0bf`，
构建后是 `page-8a9603b0eb352f5e`，`--bump` 只会打印 `warning: no chunk to bump`。

两个补丁都改成「按内容/正则发现」：

- 徽标：遍历 `CHUNK_DIR`，找含 `LAYOUT_OLD`（或已含 `/badge.js`）的那一块；
- 改名：`BASE_PATTERN = re.compile(r"^(page-[0-9a-f]{6,})(\.v\d+)?\.js$")` + `discover_base()`。

结论写在 `patches/` 的注释里：**补丁不能认文件名**，构建产物文件名每次构建都可能变。

**（二）端口自检把「自己」认成了「别人」。**

现象：双击后 Edge 窗口停在「127.0.0.1 拒绝连接」，`data/ports.env` 里 `FRONTEND_PORT=3783 FRONTEND_STATE=shifted`，
但 3782 上明明跑着自家的 node。

根因在 `desktop/pick-ports.py` 的 `_ours()`：它用 `timeout=0.6` 请求 `/` 再找 `"DeepTutor"` 字样，而实测首页 HTML
**前 3 KB 里没有这个词**（服务端渲染，正文在后面），于是「我们」被判成「外人」，端口 +1，splash 页指着没人监听的 3783。

修复：超时 0.6 → **2.0 s**，读取 2000 → **4000** 字节，并把前端探测路径从 `/` 换成 **`/api/warmup`**
（Next 的代理会回后端的 JSON，`'"status"' in body` 是稳定的「这是我们的服务」信号）。修完重跑：

```
backend=8001(ours) frontend=3782(ours) splash=8099(ours)
```

三个端口都判成 `ours`，双击后窗口直接落到正在跑的前端，不再出现拒绝连接。

---

## 15. P0-4：20 个固定验收案例

固定的问题 + 固定的教材 + 固定的判分方式，用来回答一个诚实的问题：**改完之后，它是不是还答得对、还找得到原文那一页。**

### 15.1 教材与页码规则

- 教材：`C:\Users\gao\Downloads\MIT微积分.pdf` —— Gilbert Strang《Calculus》Third Edition（Wellesley-Cambridge Press），706 页，PDF 自带文本层（不需要 OCR）。
- **页号差 = 13：PDF 页号 − 13 = 印刷页号**（印刷 57 = PDF 70，印刷 92 = PDF 105，20 例验收一致）。
  早期写的「索引差 12」是 0-based 的 PDF 索引差（PDF 索引 69 = 印刷 57），**不是页号差**；
  判分/引用必须用页号 13。PDF 第 14 页 = 印刷第 1 页（§0.1 首页，PDF 页号）。
  PDF 书签只有两条（封面、整本），不可用；可用的是正文目录（PDF 第 6–9 页）。
- 习题排版：**每节的习题集中在节末 1–2 页，并在本节内从 1 连续编号**（例如 §2.1 的习题在印刷页 92–93，编号 1–25）。页面上没有「第几题在第几页」这种标注，页码必须自己数。
- 抽取出来的正文里 `=` 常变成 `D`、`+` 变成 `C`、负号丢失 —— **题面不能照抄**。案例表里的 `condition` 全部按原文手写回 LaTeX，`expected` 是自己算过的答案。

### 15.2 案例表 `tools/dt-accept-cases.json`

```
textbook: { file, pages: 706, kb: "MIT微积分-Strang", page_offset: 12, page_rule: "印刷页码 = PDF 索引 − 12" }
cases[]:  { id, section, page(印刷页), problem(教材题号), condition(题面 LaTeX), expected(答案要点),
            keywords(判分必须出现的片段), page_must_hit }
```

20 条覆盖 12 节：§1.1 §2.1 §2.2 §2.5 §2.6 §3.2 §4.1 §5.2 §6.4 §10.1 §11.1 §13.2，题型包括分段速度/差商、多项式与幂函数求导、乘积法则、几何级数、极值、换元积分、两个重要极限、循环小数、点积与夹角、偏导数。

挑选标准只有两条：**答案唯一且短**（能肉眼看对错）、**题面在本课程大纲内**。每条都要求「先给印刷页码，再复述原题，最后解答」。

### 15.3 runner `tools/dt-accept.py`

```bash
# 全跑（约 30 分钟）
.venv/Scripts/python.exe -u tools/dt-accept.py

# 只跑失败的那几条
.venv/Scripts/python.exe -u tools/dt-accept.py --only A03,A16

# 换一个知识库 / 保留会话 / 调超时与重试
.venv/Scripts/python.exe -u tools/dt-accept.py --kb 线性代数-日常 --keep-sessions --timeout 600 --retries 2
```

- 每条调用一次 `python -m deeptutor run chat <问题> --kb MIT微积分-Strang --language zh --format json`，从 NDJSON 里取 `type=result` 的 `metadata.response` 作为答案、`type=session` 的 `session_id` 记账。
- 判分两件事：**关键词命中**（`normalize()` 抹平 LaTeX/全角/空格差异，`\frac{a}{b}`→`a/b`、`\sqrt{x}`→`sqrtx`、`−`→`-`、`π`→`pi`）与**页码命中**（认 `p.57`/`57 页`/`第 57 页`/`page 57`/`p57`，且印刷页与 PDF 页任一命中即可）。
- 跑完默认把 20 个会话软删除（进回收站，`--keep-sessions` 保留），报告写到 `backups/acceptance-<ts>.md` 与同名 `.json`；全通过退出码 0。
- 遇到上游 429（`RATE_LIMIT_HINTS = ("429", "rate limit", "System is too busy")`）会等 25 s 重试，默认 `--retries 2`。

### 15.4 结果

| 轮次 | 结果 | 说明 |
|---|---|---|
| 首轮 | **11/20** | A16–A20 五条 11 s 内返回空答案：上游 429（SiliconFlow `code 50609`「System is too busy」）；A04/A11 关键词对但页码判负（模型写「印刷页码 99」「下一页，即印刷页 209」，旧正则只认 `第 99 页`）；A06 撞 300 s 超时 |
| 修判分后复跑失败 9 条 | **9/9** | 只改了页码正则与超时/重试，产品侧没动 |
| 全量干净复跑 | **19/20**（31.2 min，min 55.3 s / 中位 89.8 s / max 167.1 s） | 只有 A03 未过：模型这次断言「本 PDF 里 §2.1 没有编号习题区」，拒绝给页码 |
| A03 单跑 | **通过**（55.2 s） | 同一题重问即答对，属「页码定位偶发失败」，不是确定性缺陷 |

- 案例表本身经 pymupdf 复核：§2.1 的 #7–#25 确实在印刷页 92–93，§6.4 的 #51/#52 确实在印刷页 316 —— 不是案例写错。
- 报告原件在包内：`15-acceptance-20261027.md/.json`（全量）、`15-acceptance-A03-rerun.json`（单跑）。

### 15.5 单条为什么要一分钟到几分钟

按 `chat_history.db` 的 `turn_events` 拆一条 94 s 的回合：

```
rag_retrieval  (首查)                       3.2s
agent_loop_round #1  16.4s  (思考 677 段)
  tool_planning: kb_files, rag              0.5+0.5s
agent_loop_round #2  27.7s  (思考 1119 段)
  tool_planning: rag ×3                     1.0s
agent_loop_round #3   7.5s  (思考 204 段)
  tool_planning: rag ×2                     0.6s
agent_loop_round #4   9.7s  (思考 284 段)
  tool_planning: rag ×2                     0.6s
agent_loop_round #5  29.5s  (思考 1222 段, 输出 835 段)
```

- **慢在模型自己**：一条回合 4–5 轮 agent loop，每轮 8–30 s，且每轮产出上千段 thinking；检索本身每次 0.3–3 s，工具调用 0.3–1.0 s。
- 轮数上限 `max_rounds` 默认 8（`deeptutor/agents/loop/pipeline.py:106 DEFAULT_MAX_ROUNDS`，可用设置里的 `chat.max_rounds` 覆盖），本次没打满。
- 所以「20 条 ≈ 30 分钟」是这条链路的正常成本，不是卡死；要压缩时间只有两条路：降轮数（会掉页）
或换更快的模型。

### 15.6 入库时踩到的平方级坑（`apply-visual-asset-index-patch.py`）

教材第一次入库卡在 `phase=parsing` 40 多分钟，MinerU 早就报 `Processed 706/706 pages`。`py-spy dump` 抓到：

```
realpath → resolve → _block_details (services/rag/visual_assets.py:116)
        → collect_visual_assets (:199/:234) → _parse_document (pipelines/llamaindex/document_loader.py:266)
```

`collect_visual_assets()` 对 2742 张图逐张调用 `_block_details()`，而后者对**每一个 block** 做两次 `Path(...).resolve()` —— O(图片数 × block 数) 次磁盘路径解析。改成先建一次 `{路径: block 下标}` 索引后，`parsing` 阶段从 40 分钟以上降到 35 秒（parse 复用），整库入库约 6 分钟。

### 15.7 仍未做

- 页码定位的稳定性：20 条里有 1 条需要重问才答对，说明「翻到哪一页」这一步还依赖模型自觉；后续可以考虑在检索结果里直接带上页码提示。
- 案例只覆盖第 1–13 章，第 14–16 章（多重积分、向量微积分）没有案例；扩充时按同样格式加行即可。
- 目前没有把这条验收接进 CI/定时任务，是手动跑的脚本。

---

## 16. 第 7 节三件事：预热失败态 / 模型一致性 / 补丁可回退

这三件事都是「会静默出错、但出错了看不出来」的类型，所以每条都写成了可执行的自检，
而不是只改代码。

### 16.1 预热失败不再显示「就绪」

**原来的行为**：`deeptutor/api/warmup.py` 的 `_warm()` 对每个知识库 `except Exception:
continue`（注释写着 "one bad KB must not abort the rest"），循环结束后**无条件**把状态写成
`ready / 就绪 / 100%`。于是「检索栈整个挂掉」和「全部预热成功」在界面上是同一个样子：
splash 显示就绪并自动进入，用户问第一句才报错。

**更麻烦的是**：`RAGService.search()` 对这类故障**不抛异常**。embedding 服务不在时它返回

```json
{"query": "行列式", "answer": "The bound embedding model configuration changed. Re-index this knowledge base before using it.",
 "content": "", "error_type": "embedding_binding_unavailable"}
```

所以只看 `except` 永远抓不到问题。补丁第 22 号 `apply-warmup-failure-state-patch.py`：

1. `_STATE` 增加 `failures: []`，`get_state()` 带出来；
2. 每个知识库失败时记录 `{kb, error}`；
3. 新增 `search_problem(result)`：`error_type` 非空或 `content` 为空即视为这次预热无效
   （它同时覆盖「服务挂了」和「索引与当前 embedding 绑定不一致」两种情况）；
4. 「所有候选库都没预热成功」改成 `status="error"`、`stage="检索预热失败"`、
   `error="N 个知识库都没能预热：<kb: 原因; …>"`，并 `return`，不再报 ready；
5. `/starting` 页面遇 `error` 时停止轮询、显示原因与两个按钮（「重试预热」「仍要进入」），
   而不是自动跳进主界面；
6. `desktop/splash-server.py` 同步：新增 `GET /api/warmup-retry`（转发到后端
   `POST /api/warmup`），`tick()` 把 `error` 从「ready/skipped 自动进入」里拆出来，
   `_diagnose()` 的提示按 embedding 是否在线给出不同日志。

**验收（两种状态都实测过）**

| 场景 | 做法 | 结果 |
| --- | --- | --- |
| 检索栈不可用 | 把 embedding 的 `base_url` 指到一个空端口（`8124`）后重启后端 | `/api/warmup` → `status=error`、`stage=检索预热失败`，`error` 里逐条列出两个库的 `embedding_binding_unavailable`；splash 停在失败态，显示原因与「重试预热 / 仍要进入」，**没有**自动进入 |
| 恢复正常 | 改回 `8123`、拉起本地 embedding、重启后端 | `/api/warmup` → `status=ready`、`failures=[]`；splash 正常进入界面 |

### 16.2 配置里的模型名必须等于实际调用的模型

`model_catalog.json` 把「激活哪个模型」拆成 `active_profile_id` 与 `active_model_id` 两个字段。
只改其中一个（切到 DeepSeek-V4.1-Flash 时踩过一次）不会报错：界面上显示的是 catalog 里的名字，
实际请求可能还是旧模型。

新增 `tools/dt-model-check.py`，比对三个独立来源：

1. 磁盘上的 `data/user/settings/model_catalog.json`；
2. UI 读的 `GET /api/settings/catalog`；
3. 真跑一轮 chat，取 `result` 事件里的 `metadata.metadata.context_budget.model`
   —— 这是交给 provider 的那个名字。

它还会单独校验「`active_model_id` 是否真的在那个 profile 里」，因为双写错位最常见的形式就是
模型挂在 A profile 下、激活的却是 B profile。

```powershell
cd C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home
.\.venv\Scripts\python.exe tools\dt-model-check.py              # 全量（含一次 chat）
.\.venv\Scripts\python.exe tools\dt-model-check.py --skip-runtime  # 只查文件+API，秒级
```

实测输出：

```
配置的模型：deepseek-ai/DeepSeek-V4.1-Flash  （SiliconFlow / siliconflow）
API 报告的模型：deepseek-ai/DeepSeek-V4.1-Flash
运行时实际使用：deepseek-ai/DeepSeek-V4.1-Flash
[ok] settings 文件：profile 与 model 配对
[ok] settings API：profile 与 model 配对
[ok] API 与文件一致
[ok] 运行时实际请求与配置一致
结论：一致 ✅
```

反向验证（构造错位的数据喂给脚本的 `describe()`）：`active_model_id` 指向另一个 profile 的模型
→ 报 `active_profile_id 与 active_model_id 不匹配：m2 不在 profile p1 里`；
`active_profile_id` 指向不存在的 profile → 报 `active_profile_id 指向的 profile 不存在`。

### 16.3 回退一个补丁不能带走别的补丁

两个认证相关补丁会改同一批文件（`api/routers/auth.py`、`services/auth.py`、
`services/config/runtime_settings.py`），所以做了双向验证：

| 操作 | 结果 |
| --- | --- |
| `apply-auth-username-normalize-patch.py --revert` | `auth_self_service` 仍 `--check` = applied（exit 0）；重新 apply 后两个文件 sha256 与回退前逐字节一致（router `be6d997a27e05c49`、service `dbc5405050e6362e`） |
| `apply-auth-self-service-patch.py --revert`（反向） | 输出 9 条子改动并全部逆替换；`auth_username_normalize` 仍 applied；重新 apply 后三个文件 sha256 一致（router `be6d997a27e05c49`、service `dbc5405050e6362e`、runtime_settings `b6e6fde1071d5eae`） |

结论：两个补丁的锚点不重叠，选择性回退安全（这也是所有补丁都按「整块原文 → 整块新文」替换、
而不是按行号或模糊匹配的原因）。

### 16.4 三条自检命令

```powershell
cd C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home

# 1) 预热状态与失败原因（status 应为 ready；不是就说明检索栈有问题）
(Invoke-RestMethod http://127.0.0.1:8001/api/warmup) | Format-List status,stage,error

# 2) 配置的模型 = 实际调用的模型
.\.venv\Scripts\python.exe tools\dt-model-check.py --skip-runtime

# 3) 补丁互不干扰：随便回退一个，别的仍应 applied
.\.venv\Scripts\python.exe patches\apply-auth-username-normalize-patch.py --revert
.\.venv\Scripts\python.exe patches\apply-auth-self-service-patch.py --check
.\.venv\Scripts\python.exe patches\apply-auth-username-normalize-patch.py
```

---

## 17. 图标 E 方案与「书页微光」开屏

### 17.1 为什么要重做

旧图标是蓝紫渐变底 + 白线，图标本身没问题，但：

1. 16–24 px 时线稿糊成一团，任务栏里只剩一块发灰的方块；
2. 开屏页用圆环旋转 + 整体呼吸缩放，进度线又带「已等待 N 秒 / 预计还需 N 秒」，
   未知阶段却在猜数字，读起来像在骗人。

新方案来自 `Desktop\DeepTutor-icon-E-handoff-20261027.zip`（唯一批准原图
`source/deeptutor-E-approved.png`，SHA-256 `81F6987773572E621D5CEA21C611E8FEE610B75234A0E4F1FBCFC3E024C13C46`），
本仓库只做「从原图重建全部尺寸」和「部署」，不再画第二版图标。

### 17.2 生成（`tools/dt-icon-build.py`）

原图是 1254×1254 的 RGB 截图：暖炭灰卡片 `(41,37,34)` 放在近白页面 `(246,245,243)` 上，
卡片 bbox `73,81–1180,1172`（1108×1092），圆角约 185。

脚本做三件事：

1. **拆层**：按亮度 `100..142` 把线稿提成 alpha，再用「卡片色反预乘」还原每条线的颜色，
   于是得到一张只有线稿、没有卡片和页面白底的透明图（`brand/deeptutor-E-mark-1024.png`）。
2. **去掉白边**：原图卡片外面有 1–2 px 亮边，直接按阈值提取会把它当成笔画，四角出现白色 L 形残边。
   现在用「从图片边界沿近白像素做 4 连通生长」得到页面背景区域，把它整体挖掉
   （`_page_region()`），再向内腐蚀 4 px。
   > 走过的弯路：先试过拟合圆角矩形遮罩，参数差几像素时四角仍露白；
   > 还试过 `ImageFilter.MinFilter`，但它在画布边缘会复制边缘像素、等于没腐蚀，必须先 `ImageOps.expand` 补零。
3. **合成**：卡片不再从原图裁，而是用同一颜色 `(41,37,34)` 现画一张圆角卡片（4× 超采样），
   再把线稿按 0.92–0.98 的比例叠上去。好处是任意尺寸都锐利，边缘没有截图带来的亮边。

小尺寸另走「光学版」：≤20 px 把线稿放大到 0.98、几乎不加粗（16 px 加粗会糊成一团，
反而把两半之间的空隙填死）；21–32 px 用 0.94 并轻微 `dilate`。

ICO 是自己写的容器（`ico_container()`）：≤128 px 用 32 位 BGRA DIB，256 px 用 PNG，
共 10 个尺寸（16/20/24/32/40/48/64/96/128/256）。

> 坑：PIL 的 `save(format="ICO", sizes=[...])` 是对**单张图**重采样，不会用你传进去的多帧；
> 直接用它产出的 ico 只有 948 字节，装上后系统只会显示 16 px 被放大的糊图。

产物（`brand/`）：

| 文件 | 用途 |
| --- | --- |
| `deeptutor-E-master-1024.png` (RGBA) | 母版，用于再生成其它尺寸 |
| `deeptutor-E-512.png` / `-256.png` | 应用图标备用尺寸 |
| `deeptutor-E-mark-1024.png` | 无卡片透明线稿（开屏页用） |
| `deeptutor-e-v1.ico` (187 KB, 10 尺寸) | 桌面快捷方式、窗口图标、启动项 |
| `favicon-16x16.png` / `favicon-32x32.png` / `favicon.ico` | 网页图标（原文件分别是 16×15、32×31 的非正方形） |
| `apple-touch-icon.png` (180², 不透明) | iOS / Edge 固定项 |
| `icon-192.png` / `icon-512.png` | PWA 清单尺寸 |
| `logo.png` | 侧栏 20 px 位置（改成无卡片线稿，暗色侧栏里更清楚） |
| `taskbar-size-preview.png` | 16–48 px 浅底/深底对照，用来验收小尺寸 |

### 17.3 部署（`tools/dt-icon-deploy.py`）

```powershell
.env\Scripts\python.exe tools\dt-icon-build.py          # 从原图重建 brand/
.env\Scripts\python.exe tools\dt-icon-deploy.py deploy  # 安装（可重复执行）
.env\Scripts\python.exe tools\dt-icon-deploy.py check   # 只读校验，有偏差退出码 1
.env\Scripts\python.exe tools\dt-icon-deploy.py revert  # 回退到上一次 deploy 之前
```

`deploy` 覆盖 17 个目标：`ROOT\deeptutor-e-v1.ico`、`%LOCALAPPDATA%\DeepTutor\deeptutor-e-v1.ico`、
两棵前端（`site-packages/deeptutor_web/public`、`data/user/runtime/web/public`）的 5 个图标文件、
`desktop/main.js` 与三个维护 ps1 里的旧 ICO 引用、桌面 `.lnk` 的 `IconLocation`。

每次 `deploy` 会在 `backups/icon-E-<时间戳>/` 下存一份原件 + `manifest.json`
（每个文件的 `sha_before`/`sha_after`）。`revert` 会先比对 `sha_after`，
**发现别的改动就拒绝回退并列出冲突文件**，不会整文件覆盖。

> 本机限制：这个沙箱里 `python.exe` 无法写 `%LOCALAPPDATA%\DeepTutor`（连 `probe.bin` 都 PermissionError），
> 也不允许改桌面 `.lnk`。脚本因此把这两步降级为「打印提示」，
> 由 `desktop\install-icon-E.cmd` 在普通 cmd 里完成（copy + WScript.Shell 改 IconLocation），
> 跑完再自动执行一次 `check`。这是环境限制，不是方案复杂。

### 17.4 开屏「书页微光」

- 背景：暖炭灰 `#161311` 打底，左上很淡的雾蓝、右下很淡的暖杏，各 10% 透明度；
- 主体：`brand/splash-mark.png` 原尺寸 120 px，0.9 s 淡入 + 极轻的 0.985→1 缩放，**之后不再动**；
  外围有一圈暖杏光晕，1.8 s 淡入到 13% 后静止；
- 进度：原本的圆环旋转与整体呼吸缩放全部删掉，改成图标下方一条 2 px 细线；
  进度未知时用一条 38% 宽的柔光带缓慢流过（2.6 s 一次），已知时改为按 `progress` 填充；
- 文案：只显示后端真实阶段（`正在启动本地服务…`、`正在准备教材检索…` 等），
  **去掉了「已等待 N 秒」「预计还需 N 秒」和百分比**；
- 快速路径：`status=ready` 立即跳转，不等动画播完；
- 异常：预热失败时停掉流动动画，红字说明「N 个知识库都没能预热：<逐库原因>」，
  给「重试预热」和「仍要进入」两个入口（对应第 14 节 A1/A2 的验收）。

截图：`preview/shot-08.png`（新开屏，冷启动第 8 帧）。

### 17.5 验收情况（如实标注）

| 项 | 结论 | 依据 |
| --- | --- | --- |
| 桌面快捷方式图标 | ✅ 已替换 | `.lnk` 的 `IconLocation` 指向 `%LOCALAPPDATA%\DeepTutor\deeptutor-e-v1.ico,0` |
| 窗口图标 / Alt-Tab | ✅ 已替换 | `shot-08.png` 标题栏左侧已是新标记 |
| 启动页 → 登录 | ✅ | 冷启动截图序列（`preview/shot-*.png`） |
| 冷启动不出现长时间黑框 | ⚠️ 未完全消除 | 窗口创建到首帧仍有 0.5–1 s 深色过渡，属 Edge 进程启动开销 |
| 未固定运行态 / 固定后关闭 / 从固定项冷启动 / 重复点击聚焦 | ❓ 未验证 | 需要人工在任务栏固定后再点，沙箱里无法模拟真实 pin |
| 100% / 150% 缩放 | ❓ 未验证 | 需改系统 DPI 后逐项看 |
| 回退 | ✅ | `revert` 已在 `backups/icon-E-*` 上演练，冲突检测生效 |

未验证项没有当作已完成；固定项与缩放需要你在真实桌面上点一遍。

---

## 18. T1「打开就能接着上次学」（2026-10-27 验收）

### 18.1 做了什么

| 层 | 改动 | 文件 |
|---|---|---|
| 后端 | 新增 `GET /api/dashboard/continue-learning`：返回上次教材（id/书名/页/总页/百分比）、工作区 id、上次对话；无记录时 `resume: null` | `patches/apply-continue-learning-patch.py`（第 23 个补丁） |
| 前端 | 新组件 `ContinueLearning`，挂在空对话页 `StarterSuggestions` 之前；点击主体 → `/learning/reading/{workspace}?unit={page}` | `components/chat/home/ContinueLearning.tsx`、`ChatWorkspace.tsx` |
| 阅读器 | ① 打开书不再默认回第 1 页，先问服务端上次读到哪；② 明确的跳转目标优先于「从第 1 页开始」；③ 首次定位完成前不写位置；④ 跳转后复核 `scrollTop` 是否真的落位，不落位就重跳 | `components/reading/ReaderPane.tsx`、`PdfDocumentView.tsx`、`workspace/ReadingWorkspace.tsx` |
| 失败提示 | 位置保存失败时头部出现「未保存」pill，恢复后自动消失 | `ReaderPane.tsx` |

### 18.2 三个真 bug（都不是「本来就该这样」）

1. **跳转假成功**：`scrollToLocator()` 在页面尚未排版时用 `getBoundingClientRect()` 算出 `top≈0`，赋值后仍 `return true`，于是「已成功、不再重试」，书原地不动。修法是赋值后下一帧复核 `scrollTop`，不落位就重跳（最多 60 次）。
2. **位置被第 1 页覆盖**：阅读器挂载时第一次「可见页 = 1」的回报会抢先写回存档，把真正的位置冲掉。加 `placementPendingRef` 闸门，首次定位完成前不写。
3. **恢复被复位清掉**：`historyReady` 异步翻真后，一条无条件的 `setJump(null); setCurrentLocator(1)` 会取消已发出的跳转。改成「明确的跳转目标（引用/标题/首页卡片）优先于从第 1 页开始」，并用材料 id 限定作用域，换书时自动失效。

### 18.3 一个假警报（值得记下来）

调试时看到「翻到第 57 页、头部仍显示第 1 页」，一度以为是 `visibleLocator` 追踪坏了。实际是窗口被遮挡时 `requestAnimationFrame` 被浏览器节流，量测回调根本没跑。用 CDP 的 `Emulation.setFocusEmulationEnabled` 复测后一切正常——**差点为不存在的 bug 改代码**。判据：`scrollTop` 已变、DOM 里目标页 `rect.top` 在视口内，只有指示器不动，先怀疑节流而不是逻辑。

### 18.4 验收记录

| 验收项 | 做法 | 结果 |
|---|---|---|
| 首屏出现「继续学习：书名 第 N 页 / 上次对话」 | 关闭客户端重开 | ✅「继续学习 · Calculus · 第 57 页 / 共 706 页 · 上次对话「简单确认回复」· 2 小时前」；页面 1 时显示「开始学习」 |
| 点击回到该页 | CDP 对卡片派发真实 click | ✅ 落到 `?unit=57`，`scrollTop=72408`，头部「第 57 页」 |
| 保存失败显示「未保存」 | 停 8001 → 翻页 → 恢复 → 再翻页 | ✅ 出现红色「未保存」pill（`preview/t1-unsaved.png`）；恢复后自动消失 |

### 18.5 交付的调试工具

`deeptutor-home/tools/dt-cdp.py`：`eval / goto / shot / cookie / pre / front / url`。桌面客户端是 Edge `--app=` 窗口，没有它就只能靠截图猜状态；用它直接读 React fiber props、`scrollTop`、DOM 文本，比盲改快一个数量级。**注意**：需要启动器临时加 `--remote-debugging-port=9333`，验收后已移除，需要时再加。

### 18.6 已知未做

- 「继续学习」卡片的「先不看」只在本次会话内生效，刷新后会回来（没有持久化 dismiss）。
- 多本教材时只取最近打开的一本，没有让用户选。
- 上次对话只给「继续对话」入口，没有把该会话的最后一条消息摘出来显示。

## 19. 开发与验收方法（强制流程，v1）

从 T1 / T3 / T4 的返工里提炼出来的一套固定链路，**后续所有任务都按它走**，全文见
[`05-开发与验收方法.md`](./05-开发与验收方法.md)，新建验收记录时复制
[`templates/验收记录模板.md`](./templates/验收记录模板.md)。

九步链路一句话版：

1. 先写「用户视角验收句 + 可观测证据」，再动代码；
2. 测绘数据链路（数据源 → 每一跳 → 像素）；
3. 诊断从**末端**开始（先看用户看到什么）；
4. 审查所有 `filter / guard / catch`：静默失败必须有可见出口；
5. 一次性事件 + 异步依赖 = 必查（复验「第二次进入 / 刷新 / 返回」）；
6. 单位与形状契约逐个核对（0-based vs 1-based、PDF 页 vs 印刷页、bbox 坐标空间）；
7. 最小改动，先数据后渲染；
8. 只认真实窗口 / 真实接口读数，构建通过不算；
9. 收尾三件套：删探针、`dt-smoke` + `dt-baseline --check`、写验收记录。

配套记录：

- T3 引用卡片：`15-acceptance-T3-20261027.md`
- T1 接手上次学：`15-acceptance-T1-20261027.md`

本轮新增的两条硬教训：

- **改 `site-packages` 前先查 `patches/`**。手工覆盖 `runtime/launcher.py` 会把
  `apply-pythonw-launcher-patch.py`（去黑窗）一起抹掉，`dt-baseline` 立刻报 `missing`；改完必须重跑全部补丁脚本。
- **别拿对话历史当证据**。同一会话第二次问同一个不存在的题号，模型会复用上一轮关于相似题的内容；
  验收要用新会话或历史里没出现过的输入。

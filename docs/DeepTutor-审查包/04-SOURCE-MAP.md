# 04 — 修改后的源代码在哪里

审查包（`DeepTutor-审查包/`）里放的是**脚本与文档**，不是被修改的源文件本身：
源文件在 `.venv` 里，属于「可由 pip 重新安装」的产物，塞进包只会让体积从 400 KB 涨到 3 GB。

Codex 要逐行看「改完之后长什么样」，请直接读下面这份路径映射。

## 根目录

```
C:\Users\gao\Documents\deepseek-harness\default-workspace\deeptutor-home
```

| 子目录 | 内容 | 是否被本项目修改 |
|---|---|---|
| `.venv\Lib\site-packages\deeptutor\` | 后端源码（Python） | **是** — 13 个补丁改的就是这里的文件 |
| `.venv\Lib\site-packages\deeptutor_web\` | 前端构建产物（Next standalone） | **是** — routes-manifest 与 profile 页 chunk |
| `local-embed\` | 自建 GPU embedding / rerank 微服务 | 是（全新目录） |
| `desktop\` | Electron 客户端外壳 + 启动脚本 | 是（全新目录） |
| `patches\` | 18 个幂等补丁（`--check` / `--revert`） | 是 |
| `data\user\settings\` | 运行期配置（模型、检索、解析、鉴权） | 是 |
| `data\user\runtime\web\` | 前端运行副本（launcher 每次启动从 `deeptutor_web` 复制） | 是（与上面的构建产物同源） |
| `.venv\Lib\site-packages\` 其余部分 | 第三方依赖 | 否 |

> 注意：前端存在两份等价副本（`deeptutor_web` 是模板，`data\user\runtime\web` 是运行副本）。
> `runtime/launcher.py` 的 `_copy_packaged_web_if_needed` 会在启动时按需覆盖运行副本，
> 所以前端补丁必须同时打两处，否则重启后失效。

## 补丁 → 被修改的文件

| 补丁 | 目标文件（相对 `deeptutor-home\.venv\Lib\site-packages\`） |
|---|---|
| `apply-plugin-scan-patch.py` | `deeptutor/plugins/registry.py` |
| `apply-pythonw-launcher-patch.py` | `deeptutor/runtime/launcher.py` |
| `apply-warmup-patch.py` | `deeptutor/api/main.py` + **新增** `deeptutor/api/warmup.py` |
| `apply-account-page-patch.py` | `deeptutor/api/main.py` + **新增** `deeptutor/api/account_page.py` |
| `apply-auth-self-service-patch.py` | `deeptutor/services/config/runtime_settings.py`、`deeptutor/services/auth.py`、`deeptutor/api/routers/auth.py` |
| `apply-auth-username-normalize-patch.py` | `deeptutor/api/routers/auth.py`、`deeptutor/services/auth.py` |
| `apply-httpx-shared-ssl-patch.py` | `deeptutor/services/embedding/adapters/openai_compatible.py` |
| `apply-parallel-embedding-patch.py` | `deeptutor/services/embedding/client.py` |
| `apply-reranker-gpu-patch.py` | `deeptutor/services/rag/pipelines/llamaindex/rerank.py` |
| `apply-reranker-truncation-patch.py` | 同上 |
| `apply-rerank-remote-patch.py` | 同上（文件末尾追加，不碰上面的锚点） |
| `apply-starter-rotation-patch.py` | `deeptutor/services/suggestions.py` |
| `apply-starter-label-guard-patch.py` | 同上（依赖 rotation 补丁先落地） |
| `apply-aliyun-models-patch.py` | `deeptutor/services/settings/provider_probe.py` |
| `apply-mineru-backend-patch.py` | `deeptutor/services/parsing/engines/mineru/local.py` |
| `apply-account-route-patch.py` | `deeptutor_web/.next/routes-manifest.json`（+ `data/user/runtime/web/` 同名文件） |
| `apply-profile-password-link-patch.py` | `deeptutor_web/.next/static/chunks/app/(utility)/profile/page-*.js`（+ 运行副本） |
| `apply-profile-chunk-cachebust.py` | 上面前端 chunk 的改名与引用重写（+ 运行副本） |

每个补丁都在目标文件里留一行 `# DEEPTUTOR_PATCH: <名称>`（前端是注释标志），
`grep -rn "DEEPTUTOR_PATCH"` 可以一次列出所有被改过的位置。

## 不复用 .venv 时的等价还原路径

想从干净上游复现同一份代码：

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -i https://pypi.tuna.tsinghua.edu.cn/simple deeptutor==1.6.15
# 然后按 README 的顺序跑 18 个补丁（scripts/ 里有示例），再复制 local-embed/、desktop/
```

补丁全部是按文本锚点替换的，**绑定 `deeptutor 1.6.15`**；升级后锚点可能失配，
`tests/verify_patches.py` 会直接报 `missing`。

## 体积参考

| 部分 | 大小 |
|---|---|
| 审查包（本 zip） | ≈ 400 KB |
| `.venv`（含 torch+cu126） | ≈ 5.6 GB |
| 模型权重 `.cache/modelscope` | ≈ 3.2 GB |
| 前端 `deeptutor_web` | ≈ 90 MB |

要连源码带依赖一起给，可用 `scripts/make-full-snapshot.ps1`（会提示体积与耗时）。

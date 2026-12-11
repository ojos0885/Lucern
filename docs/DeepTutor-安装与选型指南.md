# DeepTutor 安装与模型选型指南（可直接交给本机 Agent 执行）

> 适用对象：想在学习中把「AI 家教」跑在自己电脑上的学生/自学者。
> 本文分两部分：**前半部分给 Agent 照着装**，**后半部分给人做选型决策**。
> 核实时间：2026-10。价格与模型名会变，文中标了「以官网为准」的地方请现场确认。

---

## 一、项目速览

| 项目 | 内容 |
|---|---|
| 仓库 | https://github.com/HKUDS/DeepTutor |
| 出品 | HKUDS（香港大学数据智能实验室），Apache-2.0，无付费版 |
| 规模 | 约 4.3 万 Star（2026-10） |
| 版本 | 安装当时 PyPI 最新为 `1.6.15` |
| 论文 | arXiv:2604.26962 |
| 文档 | https://deeptutor.info （中文：https://docs.deeptutor.info/zh-cn/ ） |
| 技术栈 | 后端 Python 3.11–3.14（FastAPI）+ 前端 Next.js（打包好的 standalone，靠 Node 20+ 启动） |

**它能干什么**：上传教材/论文/课件建知识库 → 基于自己的资料问答 → 自动出题与批改 → 「精通之路」按掌握度推下一步学什么 → 沉浸阅读（边读边问）→ 记忆（跨会话记住你的薄弱点）。本质是「把 RAG + 出题 + 学习路径」串成一条流水线，数据全在本机。

**三个硬前提**（缺一个就跑不起来，也是新手最容易踩的）：
1. 一个 LLM 的 Key（推荐 DeepSeek，便宜且国内直连）；
2. 一个 Embedding 的 Key（**DeepSeek 官方没有 embedding 接口，必须另配**）；
3. Node 20+ 在 PATH 上（前端是预构建的 Next.js，Python 装完还要 Node 才能把界面拉起来）。

---

## 二、交给本机 Agent 的任务书（整段复制即可）

```text
任务：在本机安装并跑通 DeepTutor（https://github.com/HKUDS/DeepTutor），让用户在浏览器打开 http://127.0.0.1:3782 能使用。

【环境要求】
- Python 3.11–3.14（3.13 已验证可用），pip 可用；
- Node 20+ 必须在 PATH（本项目前端靠 node 启动）。若系统没有 node：
  * Windows：下载 https://nodejs.org/dist/v22.23.4/node-v22.23.4-win-x64.zip 解压到安装目录的 node/ 子目录，运行时把该目录临时加入 PATH（免管理员）；
  * macOS/Linux：brew install node@22 或 asdf/nvm 装 22 LTS；
- 所有产物放在同一个安装目录，例如 ~/deeptutor-home/（下文记为 $HOME_DIR）。

【安装步骤】
1. 建虚拟环境
   python -m venv $HOME_DIR/.venv
   （Windows 若报 [WinError 5] 拒绝访问 或 ensurepip 失败，改用：
    python -m venv --without-pip --system-site-packages $HOME_DIR/.venv，
    然后下载 uv 单文件二进制放到 $HOME_DIR，用
    uv pip install --python $HOME_DIR/.venv/Scripts/python.exe ... 完成安装。
    macOS/Linux 对应路径是 .venv/bin/python。）
2. 装 DeepTutor
   国内网络加镜像：-i https://pypi.tuna.tsinghua.edu.cn/simple
   pip install -U deeptutor
   （约 175 个依赖、1GB 左右磁盘，5–15 分钟。装完确认：deeptutor --version）
3. 初始化（非交互）
   cd $HOME_DIR && deeptutor init --non-interactive
   生成 $HOME_DIR/data/ 下的配置；注意项目根目录的 .env 不会被读取，配置走 data/ 与网页端。
4. 自检
   deeptutor doctor
   会提示「LLM 未配置」属正常，装完配 Key 再跑一次应全 PASS。
5. 启动（后台、不自动开浏览器）
   deeptutor start --no-browser --detach
   默认端口：后端 8001，前端 3782。等待 10–30 秒后访问 http://127.0.0.1:3782。
6. 验证：HTTP 200 或浏览器能打开设置页即成功；否则看 data/user/runtime/launcher.log。

【已知坑（务必先读）】
- Windows 沙箱/受限账户下，若报 PermissionError: [Errno 13] Permission denied: '...data\\user\\logs\\deeptutor.jsonl'，
  说明 data 目录 ACL 异常；用 icacls "<data路径>" /reset /T /C 修复后重试。
- 某些终端环境里 curl 会报 schannel/SEC_E_NO_CREDENTIALS，别重试 curl，改用 Python 的 urllib 或浏览器下载。
- 端口占用：deeptutor 支持 --port 指定后端端口，前端端口见文档；被占用就先关掉占用进程。
- 不要用 Docker 作为首选（国内拉 ghcr.io 不稳）；官方镜像 ghcr.io/hkuds/deeptutor:latest 仅作备选。
- 装完不要替用户填 API Key：把 Key 的获取地址交给用户，由用户自己在「设置 → 模型与服务 → 提供方」粘贴。

【交付物】
- 可用的 http://127.0.0.1:3782 服务；
- 一条「启动/停止」的快捷方式或脚本（Windows: 启动DeepTutor.cmd / 停止DeepTutor.cmd）；
- 一句「模型还没配」的说明 + 三个 Key 的注册地址（见文末《API Key 注册地址总表》）。

【模型配置（装完提示用户，或在页面里帮他选）】
- LLM：provider=deepseek，Base URL=https://api.deepseek.com，模型 deepseek-flash（日常够用、便宜）；
  遇到难题切 deepseek-v4-pro。
- Embedding：provider=siliconflow，Base URL=https://api.siliconflow.cn/v1，
  模型 BAAI/bge-m3，维度 1024（免费档，最适合学生）。
- 搜索：不配则用内置 DuckDuckGo（免费、质量一般）；推荐 provider=zhipu（智谱 web_search_std，0.01 元/次）。
- 关键：换了 embedding 模型必须重建知识库（维度/向量空间不兼容）。
```

---

## 三、手动安装（不用 Agent 的话）

### Windows（PowerShell）
```powershell
# 1. 准备：Python 3.11–3.14（装时勾 Add to PATH）、Node 20+（没有就用上面的便携 zip）
mkdir $HOME\deeptutor-home; cd $HOME\deeptutor-home
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -U deeptutor -i https://pypi.tuna.tsinghua.edu.cn/simple
deeptutor init --non-interactive
$env:PATH = "$PWD\node;$env:PATH"   # 便携 Node
deeptutor start
```
### macOS / Linux
```bash
mkdir -p ~/deeptutor-home && cd ~/deeptutor-home
python3 -m venv .venv && source .venv/bin/activate
pip install -U deeptutor
deeptutor init --non-interactive
deeptutor start
```
### 备选：Docker
```bash
docker run -d --name deeptutor -p 3782:3782 -p 8001:8001 -v deeptutor-data:/app/data ghcr.io/hkuds/deeptutor:latest
```
（镜像名/端口以官方 README 为准；国内拉取慢是主要缺点。）

---

## 四、模型与服务选型分析（给人看）

### 4.1 LLM（对话+推理）：几乎没得选，就用 DeepSeek

| 模型 | 定位 | 价格（每百万 tokens，flash 档） | 建议 |
|---|---|---|---|
| `deepseek-flash` | 日常问答、出题、读教材 | 输入 cache 未命中：谷时 $0.15 / 峰时 $0.3；输出：谷时 $0.6 / 峰时 $1.2 | **默认就用它** |
| `deepseek-v4-pro` | 难题、长逻辑、代码 | 明显更贵 | 只在 flash 答得不好时切 |

峰时为北京时间工作日 09:00–12:00、14:00–18:00，其余时段五折——**想省钱就错峰跑大任务**。
Key：https://platform.deepseek.com/api_keys

### 4.2 Embedding（向量模型）：DeepSeek 没有，这是必须自己选的一项

| 平台 / 模型 | 维度 | 价格 | 免费额度 | 适合谁 |
|---|---|---|---|---|
| **硅基流动 `BAAI/bge-m3`** | 1024 | **免费**（Pro 版才 ¥0.07/百万） | 实名即用 | **首选，学生零成本** |
| 硅基流动 `Qwen/Qwen3-Embedding-8B` | 4096 | 收费（控制台实时价） | 新用户赠金 | 想要更强语义、不介意小额付费 |
| **阿里百炼 `text-embedding-v4`** | 1024 默认（可 2048/1536/…） | **$0.072/百万 tokens** ≈ ¥0.5 | 有试用额度 | 想用大厂稳定服务 |
| 阿里百炼 `qwen3-vl-embedding` | 2560 | 文本 $0.1/百万，图/视频 $0.258/百万 | 同上 | **要看带图教材、网课截图** |
| **智谱 `embedding-3`** | 2048/1024/512/256 可选 | **0.5 元/百万**（Batch 半价） | 新用户额度 | 想和搜索用同一把 Key |

**成本直觉**：一本 30 万字教材 ≈ 20–30 万 tokens，付费模型入库一次约 **¥0.1**；免费模型是 0。所以别在 embedding 上省钱纠结，重点选**维度能不能对上 + 要不要图文混合**。

> ⚠️ 三个坑：① DeepTutor 的硅基流动 provider 默认是 `Qwen3-Embedding-8B`（4096 维），换成免费 bge-m3 必须手动把维度改成 **1024**；② 阿里 provider 默认 2560 维；③ 换 embedding 模型后**旧知识库必须重建**，否则检索报维度不匹配。

### 4.3 搜索（联网）：按「每千次成本」比

| 平台 | 单价 | 免费额度 | 适合谁 |
|---|---|---|---|
| **智谱 `web_search_std`** | **¥0.01/次**（¥10/1000） | 注册赠送 | **国内个人首选** |
| 智谱 pro / sogou / quark | ¥0.03 / ¥0.05 / ¥0.05 每次 | — | 要更好结果或特定索引 |
| 博查 | ¥36/1000 | 试用 1000 次/3 个月 | 中文结果质量口碑好 |
| 百度千帆 AI 搜索 | ¥36/1000 | **100 次/天免费** | 用量大、想长期白嫖 |
| 腾讯云 联网搜索 | ¥30/1000（高级 ¥46） | — | 已在用腾讯云 |
| 阿里 IQS | ¥42/1000 | 试用 1000 次/15 天 | 已在用阿里云 |
| **Brave Search API** | **$5/1000** ≈ ¥0.036/次 | 每月 $5（≈1000 次） | 英文/外网资料 |
| **Tavily** | $0.008/credit（基础搜索 1 credit） | **1000 credits/月** | Agent 场景友好 |
| SerpAPI | $25/1000 | 250 次/月 | 要 Google 结果 |
| DuckDuckGo | 免费 | 无限，无需 Key | 默认兜底，质量一般 |

---

## 五、API Key 注册地址总表

| 用途 | 平台 | 注册 / 取 Key 地址 | 配置进 DeepTutor 的位置 |
|---|---|---|---|
| LLM | DeepSeek | https://platform.deepseek.com/api_keys | 设置 → 模型与服务 → 提供方 → deepseek（Base URL `https://api.deepseek.com`，模型 `deepseek-flash`） |
| Embedding | 硅基流动（免费 bge-m3） | https://cloud.siliconflow.cn/me/account/ak | 提供方 → siliconflow，Base URL `https://api.siliconflow.cn/v1`，模型 `BAAI/bge-m3`，维度 **1024** |
| Embedding | 阿里百炼 | https://bailian.console.aliyun.com/ | 提供方 → aliyun，Base URL `https://dashscope.aliyuncs.com/compatible-mode/v1`，模型 `text-embedding-v4`（1024）或 `qwen3-vl-embedding`（2560） |
| Embedding | 智谱 | https://bigmodel.cn/ | 提供方 → zhipu / 自定义 OpenAI 兼容，`https://open.bigmodel.cn/api/paas/v4`，模型 `embedding-3` |
| 搜索 | 智谱 | https://bigmodel.cn/ | 设置 → 搜索 → zhipu，模型 `web_search_std` |
| 搜索 | 博查 | https://open.bochaai.com/ | 搜索 → bocha |
| 搜索 | 百度千帆 | https://console.bce.baidu.com/qianfan/ | 搜索 → qianfan |
| 搜索 | Brave | https://api-dashboard.search.brave.com/app/keys | 搜索 → brave |
| 搜索 | Tavily | https://app.tavily.com/home | 搜索 → tavily |

Key 会存进 `data/user/settings/model_catalog.json`，别把这个文件发给别人。

---

## 六、三档预算组合（照着选就行）

| 档位 | LLM | Embedding | 搜索 | 月成本（正常学习强度） |
|---|---|---|---|---|
| **零成本档**（推荐） | deepseek-flash | 硅基流动 `BAAI/bge-m3` 免费 | DuckDuckGo 或智谱免费额度 | **≈ 0 元** |
| **图文档** | deepseek-flash | 阿里 `qwen3-vl-embedding` 2560 维 | 智谱 std | 几元 |
| **质量档** | deepseek-flash + 难题切 v4-pro | 硅基流动 `Qwen3-Embedding-8B` | 智谱 pro / Brave | 十几元 |

判断标准很简单：**只有 PDF 里大量公式图、截图讲义才需要图文 embedding**；纯文字教材用免费 bge-m3 完全够。

---

## 七、真实安装踩坑清单（都是在 Windows 上实际撞到的）

1. **系统没 Node**：`pip install` 成功但打开 3782 空白/失败——前端是 Next.js，必须有 node 20+。装便携 zip 最省事。
2. **venv 创建报 `[WinError 5] 拒绝访问`**：常见于受限账户或被安全软件拦；用 `--without-pip --system-site-packages` + `uv` 兜底。
3. **`PermissionError: ... data\user\logs\deeptutor.jsonl`**：data 目录 ACL 残留导致；`icacls "<data>" /reset /T /C` 后可恢复。
4. **`curl: (35) schannel: SEC_E_NO_CREDENTIALS`**：沙箱/受限网络里 curl 失效，换 Python `urllib` 或浏览器下载。
5. **API Key 401**：Base URL 多写/少写 `/v1`；DeepSeek 是 `https://api.deepseek.com`，硅基流动是 `https://api.siliconflow.cn/v1`。
6. **换了 embedding 后检索报错**：维度不匹配，重建知识库。
7. **`.env` 不生效**：项目根 `.env` 不会被加载，配置只认 `data/` 和网页端。
8. **端口冲突**：8001/3782 被占；先 `deeptutor stop` 或换端口。
9. **峰谷价**：大任务放晚上跑，省一半。

---

## 八、装完之后怎么用（学习路径）

1. **建知识库**：上传课本 PDF / 课堂讲义 → 等向量化完成（免费模型也很快）。
2. **Chat**：只在自己的资料里问，答案可溯源。
3. **Quiz**：让它按章节出题、批改、讲错因。
4. **精通之路**：看它对每个知识点的掌握度评估，按提示补短板。
5. **沉浸阅读**：读长文档时随时侧边问。
6. **记忆**：跨天使用后，它会记住你的薄弱点，反馈越来越贴。
7. **升级**：`pip install -U deeptutor`；升级后如果配置结构变了，跑一次 `deeptutor doctor`。

常用命令：
```bash
deeptutor start            # 前台启动
deeptutor start --detach   # 后台启动
deeptutor stop             # 停止
deeptutor doctor           # 自检
deeptutor config show      # 看当前配置
deeptutor run <capability> "问题" --format json   # 命令行跑单次能力
```

---

## 九、给对方的一句话

> 这是个「本地私有的 AI 家教」：模型 Key 用 DeepSeek（几分钱一天），向量和搜索各注册一个免费额度就够，全部数据留在自己电脑。装上之后先建一个课本知识库，再让它按章节出题——比直接问 ChatGPT 有用得多，因为它只根据你的教材回答。

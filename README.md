# Lucern · 澄灯

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%E2%80%933.14-3776AB.svg)](dt-src/pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000.svg)](dt-src/web)
[![Electron](https://img.shields.io/badge/Desktop-Electron%2045-47848F.svg)](dt-src/apps/desktop)
[![Latest Release](https://img.shields.io/github/v/release/ojos0885/Lucern?color=10B981&label=Release)](https://github.com/ojos0885/Lucern/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/ojos0885/Lucern/total?color=B45309&label=Downloads)](https://github.com/ojos0885/Lucern/releases/latest)

[English](README_EN.md) | **简体中文**

> **Lucern · 澄灯** 是一款**本地优先（Local-First）、开源的全能 STEM 认知学习导师**。围绕「**教材精读溯源 × 确定性验算教学 × 统一学情大脑 × FSRS-6 抗遗忘**」四大核心支柱构建，在纯离线与低成本 BYOK / 端侧模型环境下提供零幻觉、可交互、诚实掌握的数理化生全栈学习体验。

### 下载 Windows 桌面客户端（推荐）

- **最新正式版**：[前往 GitHub Releases 查看全部版本](https://github.com/ojos0885/Lucern/releases/latest)
- **安装向导版（推荐）**：[直接下载 `Lucern-Windows-Setup.exe`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Setup.exe)（内置完整 Python / Next.js / Electron 运行时，支持自动保留本地数据无缝覆盖升级，并内置应用内 SHA-256 校验自动更新）
- **便携免安装版**：[直接下载 `Lucern-Windows-Portable.zip`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Portable.zip)（解压即用）
- **完整性与溯源**：每个云端 Release 均附带 `SHA256SUMS.txt`、CycloneDX 1.5 SBOM、Ed25519 运行时封签与 GitHub Sigstore 构建溯源证明；详见 [`SECURITY.md`](SECURITY.md#code-signing-policy) 与 [`PRIVACY.md`](PRIVACY.md)

---

## 核心能力矩阵（v1.0）

| 能力维度 | 量化规模与工程事实 | 核心价值 |
| :--- | :--- | :--- |
| **10 科 STEM 知识图谱** | **10 门学科 · 121 个单元 · 1,212 个专题 · 3,992 个原子技能（KC）** | 覆盖初中数理化、高中数理化生、大学微积分 / 线性代数 / 概率论与数理统计 |
| **Ciechanowski 级交互实验室** | **79 套纯原生交互实验室（Kit v2）** | 零外部 CDN，自适应亮/暗双主题与动态高度，直接拖动参数观察物理几何与数理规律 |
| **0-API 离线白板课程** | **1,212 课时离线分帧白板 + 可选 `whiteboard-audio-1212` 语音包** | 无需调用云端大模型即可完成分段讲解、公式解剖、微图表与语音同步演示 |
| **Apache-2.0 国际开源课** | **4 门国际课程 · 249 个原子技能 · 279 节英文白板课** | 收录 `AP Calculus BC`、`MIT 18.06 Linear Algebra`、`AP Physics C`、`MIT Probability`，全双语元数据 |
| **确定性 STEM 验算底座** | **257+ 确定性验算器 + SymPy / `math_verify` 符号校验** | 数学、物理、化学、生物与大学高数判题优先走确定性引擎，杜绝大模型“心算判错” |
| **FSRS-6 × BKT 诚实掌握引擎** | **统一学习者认知大脑 + 错因画像 + 考研/拔高双语包** | 实证调度复习间隔；支持 3,213 条一题多解 / Step-0 破题决策树 / 660 易错陷阱、1,000 道单元压轴 Boss 与 177 条跨科过渡微课 |
| **端侧微调模型原生支持** | **`Lucern-Tutor`（4B / 8B / 14B / 32B）与 `Lucern-VL`（8B v1）** | 基于 `model_hub_capabilities.json` 自动挂载防剧透门控、精简工具 Schema 与尾部语言锚点 |
| **本地优先与隐私保护** | **全量学习记录本地 SQLite WAL + 可验证离线导出恢复** | 支持零密钥冷启动体验、BYOK 云端厂商一键测活与 Ollama / 本地推理引擎 |

---

## 系统架构概览

Lucern 采用**无头核心引擎（Headless Core SDK）与多端壳严格分离**的分层架构：

```text
+-------------------------------------------------------------------------+
|                           Client & Runtime Shells                        |
|   Next.js Web (dt-src/web)   |   Electron Desktop (dt-src/apps/desktop)  |
|   Lucern CLI (lucern)        |   Python Headless SDK                     |
+------------------------------------+------------------------------------+
                                     | Typed OpenAPI / WebSocket Contracts
                                     v
+-------------------------------------------------------------------------+
|                    FastAPI Application Layer (dt-src/deeptutor/api)      |
|   TurnApplicationService  |  Mastery & Enrichment Routes  |  Review API |
+------------------------------------+------------------------------------+
                                     |
        +----------------------------+----------------------------+
        v                            v                            v
+-------------------+   +-------------------------+   +-------------------+
| Cognitive & FSRS  |   |  STEM Atlas & Offline   |   |  Deterministic    |
|  Mastery Engine   |   |   Whiteboard Engine     |   | Verifiers & RAG   |
+-------------------+   +-------------------------+   +-------------------+
| - FSRS-6 + BKT    |   | - 10 Subjects / 3,992KC |   | - 257+ Verifiers  |
| - 3-Col Prereq    |   | - 79 Kit v2 Labs        |   | - SymPy / AST     |
| - Sugiyama StarMap|   | - 1,212 Whiteboard Decks|   | - Hybrid Vector + |
| - Misconceptions  |   | - 4 Intl Apache-2.0     |   |   Lexical + Page  |
+-------------------+   +-------------------------+   +-------------------+
```

### 核心设计原则
1. **视觉与几何质量硬闸门**：`diagrams_v2` 离线几何图经过 XML 校验、占位符泄露拦截、最小几何原语数量、闭合图形完整性、平行重影伪线与 `<text>` 碰撞检测；白板渲染严格遵循「**79 套手工 Kit v2 实验室 > 过闸矢量图 > 声明式 React 微图**」三层优先级。
2. **零空壳资产交付**：11,976 条开源教材切片指针、3,291 条多情境变式、3,213 条考研一题多解与 Step-0 破题树、1,000 道单元 Boss 压轴题、177 条跨科桥梁微课、528 条国际双语课程资产与可选 `.opus` 离线语音均直连生产链路。
3. **无头零污染边界**：`deeptutor/learning/*` 与 `asset_path_resolver.py` 保持纯标准库/核心计算依赖，严禁反向依赖 `fastapi` 或 `electron`。

---

## 本地安装与启动指南

### 环境前置要求
- **Python**：`3.11 – 3.14`（推荐 3.12）
- **Node.js**：`20+` 与 `npm`
- **系统**：Windows 10/11、macOS 或 Linux

### 1. 克隆仓库并安装后端依赖

```bash
git clone https://github.com/ojos0885/Lucern.git
cd Lucern/dt-src

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -e ".[full,dev]"
```

### 2. 安装前端依赖

```bash
cd web
npm install
```

### 3. 启动本地全栈工作台

- **一键启动（推荐）**：
  ```bash
  # 在 dt-src/ 目录下运行（支持 --dev 开启前端热更新）
  python scripts/start_web.py
  # 或通过 CLI 入口：
  lucern --help
  ```
- **前后端分离开发模式**：
  ```bash
  # 终端 1：启动后端 API（dt-src/）
  uvicorn deeptutor.api.main:app --host 127.0.0.1 --port 8001 --reload

  # 终端 2：启动前端 Next.js（dt-src/web/）
  npm run dev
  ```
- **桌面端（Electron 45）**：
  桌面版壳与打包链路位于 `dt-src/apps/desktop/`；Windows 本地同步部署可使用根目录 `scripts/deploy-local-desktop.ps1`（自动校验运行时一致性与冷启动预算）。

### 4. 模型与离线资产配置（可选）
- **零密钥 / 本地模型**：安装 [Ollama](https://ollama.com/) 并拉取本地模型（如 `Lucern-Tutor`、`Lucern-VL` 或 `Qwen2.5/Qwen3` 系列），在设置页一键探测即可使用。
- **BYOK 云端模型**：在设置页输入对应厂商 API Key 并一键测活，即可同时补齐对话、识图与向量能力。
- **可选音频/模型离线包校验**：
  ```bash
  cd dt-src
  python scripts/sync_cloud_assets.py --source-root "<your_forge_root>" --tier 1,2 --check
  ```

---

## 仓库目录结构

| 目录 | 职责说明 |
| :--- | :--- |
| `dt-src/deeptutor/` | Python 后端核心（FastAPI 路由、学习引擎、STEM Atlas、确定性验算器、RAG 与认知模型） |
| `dt-src/web/` | Next.js 16 前端（中英双语界面、点阵白板工作台、三列先修树、Sugiyama 星图、FSRS 复习与诊断面板） |
| `dt-src/apps/desktop/` | 官方 Electron 45 桌面发行壳与多平台运行时启动器 |
| `dt-src/scripts/` | 契约导出、路由索引生成、冷启动基准测试、仓库卫生与视觉质量审查脚本 |
| `dt-src/tests/` | 后端单元、集成与全仓不变量回归测试套件 |
| `docs/` | 架构总规、设计规范与历史里程碑深度审计归档（`docs/audits/`） |

---

## 工程验证与质量门禁

```bash
# 1. 后端路由索引、卫生检查与冷启动预算（dt-src/）
python scripts/build_router_index.py --check
python scripts/check_repo_hygiene.py
python scripts/bench_cold_start_and_ttft.py --report-only
python scripts/audit_diagrams_v2_quality.py

# 2. 后端自动化测试与确定性评测门禁（dt-src/）
pytest tests/

# 3. 前端全量快速门禁与路由体积预算（dt-src/web/）
npm run check:fast
npm run build:perf
```

---

## 贡献、代码签名与开源许可

- **开源代码许可（Apache-2.0）**：Lucern 公开仓库的全部代码与发布产物采用 OSI 认证的 **Apache License 2.0** 开源协议，详见 [`LICENSE`](LICENSE)、[`NOTICE`](NOTICE) 与 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
- **代码签名与溯源验证**：官方 Windows 发布包的免费开源代码签名计划由 [SignPath.io](https://about.signpath.io/) 与 [SignPath Foundation](https://signpath.org/) 提供支持，发布产物同步附带 Ed25519 运行时封签、CycloneDX SBOM、`SHA256SUMS.txt` 与 GitHub Sigstore 构建溯源证明，详见 [`SECURITY.md`](SECURITY.md#code-signing-policy)。
- **隐私与反馈**：Lucern 默认纯本地运行、零后台埋点，详见 [`PRIVACY.md`](PRIVACY.md)；应用内右上角支持带截图的一键反馈，直通 [`feedback` 分支](https://github.com/ojos0885/Lucern/tree/feedback)，也欢迎前往 [GitHub Discussions](https://github.com/ojos0885/Lucern/discussions) 交流学习方案。
- **贡献规范**：
  1. 严禁提交运行态数据或凭据文件（`data/`、`*.sqlite3`、`.env`、`auth.json`、`*.gguf`、`*.opus`、`*.bin`、`*.safetensors`）。
  2. 修改 FastAPI 路由或 Pydantic 模型后，必须同步执行 `python scripts/build_router_index.py`、`python scripts/export_frontend_contracts.py` 与 `npm run contracts:generate`。
  3. 界面文案需保持 `zh` / `en` 100% 对称并通过 `npm run i18n:check`。
  4. 大阶段里程碑交付前须执行 [`post-milestone-audit.md`](.agents/rules/post-milestone-audit.md) 深度红队审计并归档至 `docs/audits/`。

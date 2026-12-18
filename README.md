# Lucern · 澄灯

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%E2%80%933.14-3776AB.svg)](dt-src/pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000.svg)](dt-src/web)
[![Electron](https://img.shields.io/badge/Desktop-Electron%2045-47848F.svg)](dt-src/apps/desktop)
[![Latest Release](https://img.shields.io/github/v/release/ojos0885/Lucern?color=10B981&label=Release)](https://github.com/ojos0885/Lucern/releases/latest)
[![Microsoft Store](https://img.shields.io/badge/Microsoft%20Store-9N7ZX955WHC1-0078D4?logo=windows11&logoColor=white)](https://apps.microsoft.com/detail/9N7ZX955WHC1)
[![Downloads](https://img.shields.io/github/downloads/ojos0885/Lucern/total?color=B45309&label=Downloads)](https://github.com/ojos0885/Lucern/releases/latest)

[English](README_EN.md) | **简体中文**

> **Lucern · 澄灯** 是一款**本地优先（Local-First）、开源的全能 STEM 认知学习导师**。围绕「**教材精读溯源 × 确定性验算教学 × 统一学情大脑 × FSRS-6 抗遗忘**」四大核心支柱构建，集成按需十科课程包、课程研读工作台、知识图纸引擎与交互可视化实验，在纯离线、BYOK 云端或端侧模型环境下提供零幻觉、诚实掌握的数理化生全栈学习体验。

### 下载 Windows 桌面客户端（推荐）

- **Microsoft Store 官方商店版（首推 · 微软官方签名免蓝窗）**：
  - 商店直达：[前往 Microsoft Store 免费安装 Lucern](https://apps.microsoft.com/detail/9N7ZX955WHC1)（Store ID：`9N7ZX955WHC1`）
  - 由微软官方根证书签名，安装全程无 Windows SmartScreen 蓝屏拦截，支持微软商店统一静默自动更新，并自动注册 `.pdf` 文件关联。
- **最新正式版与更新日志**：[查看 GitHub Releases](https://github.com/ojos0885/Lucern/releases/latest) · [完整更新日志 (`CHANGELOG.md`)](CHANGELOG.md)
- **独立安装向导版（免商店 / 离线部署备选）**：
  - GitHub 官方源：[下载 `Lucern-Windows-Setup.exe`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Setup.exe)
  - Cloudflare R2 镜像（国内加速）：[下载 `Lucern-Windows-Setup.exe`](https://releases.lucern.cc/latest/Lucern-Windows-Setup.exe)
  - 内置完整 Python / Next.js / Electron 运行时，支持无缝覆盖升级并保留本地全部学习记录；应用内支持 **R2 优先、失败自动回退 GitHub** 的 SHA-256 + Ed25519 校验更新。
- **便携免安装版**：
  - GitHub 官方源：[下载 `Lucern-Windows-Portable.zip`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Portable.zip) · Cloudflare R2 镜像：[下载 `Lucern-Windows-Portable.zip`](https://releases.lucern.cc/latest/Lucern-Windows-Portable.zip)
  - 解压提示：建议使用 **7-Zip / WinRAR / Bandizip** 或解压至短路径（如 `D:\Lucern`）；若旧版便携包在 Windows 自带解压器中解压到“下载”目录时出现 `0x80004005`，请取消并改用短路径解压（或改用 `Setup.exe`）。
- **完整性与溯源**：每个正式 Release 均附带 `SHA256SUMS.txt`、CycloneDX 1.5 SBOM、Ed25519 运行时封签与 GitHub Sigstore 构建溯源证明；详见 [`SECURITY.md`](SECURITY.md#code-signing-policy) 与 [`PRIVACY.md`](PRIVACY.md)。

---

## 核心能力矩阵（v1.2.5）

| 能力维度 | 量化规模与工程事实 | 核心价值 |
| :--- | :--- | :--- |
| **10 科 STEM 图谱与 30 套教材视图** | **10 门学科 · 121 单元 · 1,212 专题 · 3,992 原子技能（KC） · 30 套教材版本视图** | 覆盖初中数理化、高中数理化生、大学微积分 / 线性代数 / 概率论与数理统计，支持按主流教材版本切换目录大纲 |
| **按需课程包与瘦身安装包** | **96.8 MB → 22.7 MB `.tar.zst` · `packs.lucern.cc`（R2 主源 + GitHub 回退）** | 桌面端安装包瘦身 70+ MB；支持 HTTP `Range` 断点续传、SHA-256 / XSS / 防 `.py` 零信任校验、零重启热挂载与无损卸载；内置 77 KB 跨科骨架（189 条跨科先修边 · 332 核心概念）实现未安装学科零 404 引导 |
| **原生交互实验室 & 对话内联可视化** | **100 套纯原生 Kit v2 交互实验室 + 对话按需交互微实验 & 教学微卡** | 零外部 CDN、亮/暗主题自适应；普通对话支持按需生成可调参交互实验（含离线沙箱严格 CSP 与空画布自愈）、教学微卡与白板原位 `/btw` 追问 |
| **0-API 离线白板与精编资产** | **1,212 课时离线分帧白板 · 1,137 过闸矢量图 · 3,992 费曼卡与破题树** | 无需云端 API 即可离线演练；直连 8,087 条教材切片指针、3,291 条情境变式、3,213 条考研一题多解与易错陷阱、1,000 道单元压轴 Boss 与 177 条跨科过渡微课 |
| **课程研读工作台 & 知识图纸引擎** | **Course Study 全闭环 + Knowledge Sheet V1–V3（6 大图纸模板）** | 单课程工作台串联教材精读、限定来源问答、真题批阅、分步刷题与复习排期；知识图纸支持多源教材融合、SymPy 符号验算、A4 排版分页与 Electron 原生矢量 PDF 导出 |
| **确定性 STEM 验算与防剧透 `/branch`** | **SymPy / `math_verify` + 嵌入式公式/矩阵填空 + 121 单元确定性判题** | 数学、物理、化学、生物及离散/线性方程组优先走确定性引擎验算，杜绝大模型“心算判错”；支持锚定当前步骤的防剧透 `/branch` 侧枝追问与 3 变式迁移预览 |
| **FSRS-6 进阶调度 × ZPD 诚实掌握** | **Easy Days · 假期排期 · 同源打散 · Hard 误用可撤销修正 · FIRe 2.0** | 统一学习者认知大脑与双轨诚实掌握守卫（提示作答绝不虚增独立掌握度），支持只读负载预览、先修链记忆衰减与错因画像 |
| **端侧校准、BYOK 省流与无损导出** | **`model_hub_capabilities.json` 端侧校准 + BYOK 省流 + 无损 `.apkg`** | 适配 Ollama 端侧模型与主流云端推理模型（强制 `>= medium` 推理强度不降级）；省流模式抑制扫描 PDF 整页大图消耗；支持含图片遮挡的无损 Anki `.apkg` 导出并剥离本机路径 |
| **本地优先、隐私保护与人文书桌** | **SQLite WAL 全量本地存储 + 暖纸水彩头像工坊 + 个性化称呼问候** | 零后台埋点、支持可验证离线备份恢复；内置 8 枚暖纸水彩藏书票头像、6 色矿物墨首字藏书印与本地照片上传，支持分时段称呼问候与克制型导师称呼 |

---

## 系统架构概览

Lucern 采用**无头核心引擎（Headless Core）与多端壳严格分离**的分层架构：

```text
+-------------------------------------------------------------------------------+
|                            Client & Runtime Shells                            |
|   Next.js 16 Web (dt-src/web)       |  Electron 45 Desktop (dt-src/apps/desktop)
|   Lucern CLI (lucern)               |  Vector PDF Export & Ed25519 Runtime Host
+---------------------------------------+---------------------------------------+
                                        | Typed OpenAPI / WebSocket Contracts
                                        v
+-------------------------------------------------------------------------------+
|               FastAPI Application Layer (dt-src/deeptutor/api, 74 routers)    |
|  Turn Pipeline | Course Study | Knowledge Sheet | Atlas Packs | Review & Auth |
+---------------------------------------+---------------------------------------+
                                        |
         +------------------------------+------------------------------+
         v                              v                              v
+---------------------+  +-----------------------------+  +---------------------+
| Cognition & FSRS-6  |  | STEM Atlas & Pack Manager   |  | Verifiers, RAG & KS |
+---------------------+  +-----------------------------+  +---------------------+
| - FSRS-6 + FIRe 2.0 |  | - On-Demand .tar.zst Packs  |  | - SymPy / math_verify
| - Easy Days / Break |  |   (packs.lucern.cc -> GH)   |  | - Step & Course     |
| - ZPD Honesty Guard |  | - 10 Subjects / 30 Editions |  |   Study Checkers    |
| - /branch & /btw    |  | - 100 Kit v2 Interactive Lab|  | - Hybrid PDF RAG    |
| - Learner Profile   |  | - 77KB EduGraph Skeleton    |  | - 6-Archetype Sheet |
+---------------------+  +-----------------------------+  +---------------------+
```

### 基础设施与自定义域名（`lucern.cc`）

| 服务 | 默认地址 | 容灾与安全机制 |
| :--- | :--- | :--- |
| **桌面端发布与自动更新** | `https://releases.lucern.cc` | Cloudflare R2 主源，失败自动回退 GitHub Releases；全链路 SHA-256 + Ed25519 签名校验 |
| **十科按需课程包** | `https://packs.lucern.cc` | Cloudflare R2 主源，失败自动回退 `atlas-packs-v1.2.5` Release；支持 `Range` 断点续传与原子回滚 |
| **应用内快捷反馈中转** | `https://feedback.lucern.cc` | Cloudflare Worker（源码见 [`infra/feedback-relay/`](infra/feedback-relay)），客户端脱敏密钥后直传 `feedback` 分支 |

### 核心工程原则
1. **视觉与沙箱安全硬闸门**：`diagrams_v2` 离线矢量图经过 XML 校验、占位符泄露拦截与几何碰撞检测；白板严格遵循「**100 套 Kit v2 实验室 > 过闸矢量图 > 声明式微图**」三层优先级；离线交互卡片与内联 HTML 沙箱强制注入 `connect-src 'none'` 严格 CSP。
2. **零重启按需包闭环**：所有课程包为纯数据压缩包（零 `.py` 文件、拒绝软硬链接与路径穿越），挂载后即刻打通 KST 摸底、30 套教材目录投影、题库脚手架、离线白板与 EduGraph 跨科查询；卸载仅释放静态资产，绝不触碰本地 SQLite 学习进度。
3. **无头零污染边界**：`deeptutor/learning/*` 保持核心计算与数据层独立，严禁反向依赖 `fastapi` 或 `electron`。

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
  桌面版壳与打包脚本位于 `dt-src/apps/desktop/`；Windows 本地同步部署可使用 [`scripts/deploy-local-desktop.ps1`](scripts/deploy-local-desktop.ps1)。

### 4. 模型与课程包管理（可选）
- **零密钥 / 本地模型**：安装 [Ollama](https://ollama.com/) 并拉取本地模型（如 `Qwen2.5` / `Qwen3` 或微调端侧模型），在设置页一键探测即可使用。
- **BYOK 云端模型**：在设置页输入对应厂商 API Key 并一键测活，即可同时补齐对话、识图与向量能力；支持一键开启 **BYOK 省流模式**。
- **构建十科按需课程包**：
  ```bash
  cd dt-src
  python scripts/build_atlas_packs.py --output-dir dist/atlas-packs --version 1.2.5
  ```

---

## 仓库目录结构

| 目录 | 职责说明 |
| :--- | :--- |
| `dt-src/deeptutor/` | Python 后端核心（FastAPI 路由、学习引擎、STEM Atlas、按需包管理、Course Study、Knowledge Sheet、确定性验算器与 RAG） |
| `dt-src/web/` | Next.js 16 前端（中英双语界面、研读与知识图纸工作台、白板与交互实验室、按需课程包抽屉、FSRS 复习与学习者档案） |
| `dt-src/apps/desktop/` | 官方 Electron 45 桌面发行壳、Ed25519 运行时热切换、矢量 PDF 导出与瘦身打包器 |
| `dt-src/scripts/` | 契约导出、路由索引、课程包构建（`build_atlas_packs.py`）、R2 发布同步（`sync_release_to_r2.py`）与质量审查脚本 |
| `dt-src/tests/` | 后端单元、端到端与全仓不变量回归测试套件 |
| `infra/feedback-relay/` | Cloudflare Workers 快捷反馈脱敏中转服务源码与部署说明 |
| `docs/` | 架构规划、功能设计与工程规范文档 |

---

## 工程验证与质量门禁

```bash
# 1. 后端路由索引、卫生检查、冷启动预算与矢量图质量审查（dt-src/）
python scripts/build_router_index.py --check
python scripts/check_repo_hygiene.py
python scripts/bench_cold_start_and_ttft.py --report-only
python scripts/audit_diagrams_v2_quality.py

# 2. 后端自动化测试（dt-src/）
pytest tests/

# 3. 桌面端壳校验与单测（dt-src/apps/desktop/）
npm run check && npm test

# 4. 前端全量快速门禁与路由体积预算（dt-src/web/）
npm run check:fast
npm run build:perf
```

---

## 贡献、代码签名与开源许可

- **开源代码许可（Apache-2.0）**：Lucern 公开仓库的全部代码与发布产物采用 OSI 认证的 **Apache License 2.0** 开源协议，详见 [`LICENSE`](LICENSE)、[`NOTICE`](NOTICE) 与 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
- **代码签名与溯源验证**：官方 Windows 发布包的免费开源代码签名计划由 [SignPath.io](https://about.signpath.io/) 与 [SignPath Foundation](https://signpath.org/) 提供支持，发布产物同步附带 Ed25519 运行时封签、CycloneDX 1.5 SBOM、`SHA256SUMS.txt` 与 GitHub Sigstore 构建溯源证明，详见 [`SECURITY.md`](SECURITY.md#code-signing-policy)。
- **隐私与反馈**：Lucern 默认纯本地运行、零后台埋点，详见 [`PRIVACY.md`](PRIVACY.md)；应用内右上角支持带截图的一键脱敏反馈（经 `https://feedback.lucern.cc` 直通 [`feedback` 分支](https://github.com/ojos0885/Lucern/tree/feedback)），也欢迎前往 [GitHub Discussions](https://github.com/ojos0885/Lucern/discussions) 交流。
- **贡献规范**：
  1. 严禁提交运行态数据或凭据文件（`data/`、`*.sqlite3`、`.env`、`auth.json`、`*.gguf`、`*.opus`、`*.bin`、`*.safetensors`）。
  2. 修改 FastAPI 路由或 Pydantic 模型后，必须同步执行 `python scripts/build_router_index.py`、`python scripts/export_frontend_contracts.py` 与 `npm run contracts:generate`。
  3. 界面文案需保持 `zh` / `en` 100% 对称并通过 `npm run i18n:check`，页面路由体积须通过 `npm run perf:check`。

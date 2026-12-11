# Lucern · 澄灯

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%E2%80%933.14-3776AB.svg)](dt-src/pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000.svg)](dt-src/web)
[![Electron](https://img.shields.io/badge/Desktop-Electron%2045-47848F.svg)](dt-src/apps/desktop)
[![Latest Release](https://img.shields.io/github/v/release/ojos0885/Lucern?color=10B981&label=Release)](https://github.com/ojos0885/Lucern/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/ojos0885/Lucern/total?color=B45309&label=Downloads)](https://github.com/ojos0885/Lucern/releases/latest)

**English** | [简体中文](README.md)

> **Lucern** is a **local-first, open-source STEM cognitive tutor** built around four integrated pillars: **source-grounded textbook reading, deterministic verified tutoring, a unified learner cognition model, and FSRS-6 spaced repetition** — delivering interactive, zero-hallucination STEM mastery offline or with your own local/cloud models.

### Download Windows Desktop App (Recommended)

- **Latest Release**: [View Releases on GitHub](https://github.com/ojos0885/Lucern/releases/latest)
- **Windows Installer (Recommended)**: [Download `Lucern-Windows-Setup.exe`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Setup.exe) (bundles Python / Next.js / Electron, supports in-place upgrades preserving all local study data, and includes SHA-256-verified in-app auto-updates)
- **Portable Archive**: [Download `Lucern-Windows-Portable.zip`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Portable.zip) (extract and run)
- **Verification & Provenance**: Official cloud releases include `SHA256SUMS.txt`, CycloneDX 1.5 SBOMs, Ed25519 runtime sealing, and GitHub Sigstore attestations — see [`SECURITY.md`](SECURITY.md#code-signing-policy) and [`PRIVACY.md`](PRIVACY.md)

---

## Core Capabilities (v1.0)

| Capability | Scale & Verified Metrics | Learner Value |
| :--- | :--- | :--- |
| **10-Subject STEM Atlas** | **10 subjects · 121 units · 1,212 topics · 3,992 atomic KCs** | Covers Junior High Math/Physics/Chemistry, High School Math/Physics/Chemistry/Biology, and University Calculus / Linear Algebra / Probability |
| **Ciechanowski-Grade Interactive Labs** | **79 native interactive Kit v2 labs** | Zero external CDNs, adaptive light/dark theme sync, dynamic auto-height iframe, direct parameter manipulation |
| **0-API Offline Whiteboards** | **1,212 pre-compiled whiteboard lessons + optional `whiteboard-audio-1212` pack** | Step-by-step explanations, formula anatomy cards, declarative micro-charts, and optional local `.opus` narration with zero LLM calls |
| **Apache-2.0 International Courses** | **4 open courses · 249 KCs · 279 English whiteboards** | Includes `AP Calculus BC`, `MIT 18.06 Linear Algebra`, `AP Physics C`, and `MIT Probability` with bilingual metadata |
| **Deterministic STEM Verifiers** | **257+ domain verifiers + SymPy / `math_verify` symbolic checking** | Math, physics, chemistry, biology, and university problem grading executes deterministically instead of relying on LLM mental math |
| **FSRS-6 × BKT Honest Mastery** | **Unified cognitive state + misconception profiling + enrichment packs** | Honest mastery gating backed by 3,213 multi-method / Step-0 / trap cards, 1,000 unit capstone boss problems, and 177 cross-subject bridge micro-lessons |
| **On-Device Model Hub Support** | **`Lucern-Tutor` (4B / 8B / 14B / 32B) & `Lucern-VL` (8B v1/v2)** | Automatic spoiler guards, trimmed tool schemas, and tail language anchors calibrated in `model_hub_capabilities.json` |
| **Local-First & Privacy** | **Local SQLite WAL storage + verifiable offline backup/restore** | Zero-key cold start, 3-step BYOK provider onboarding, and first-class Ollama / local inference support |

---

## Architecture Overview

Lucern separates its **headless core SDK** from transport adapters and client shells:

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

### Engineering Guarantees
1. **Strict Visual Quality Gate**: Offline `diagrams_v2` SVGs pass deterministic XML validation, placeholder/LaTeX leak detection, minimum geometric primitive checks, closed-shape enforcement, parallel ghost-line filtering, and `<text>` collision checks. Whiteboards enforce a 3-tier visual hierarchy: **79 handcrafted Kit v2 labs > quality-gated vector diagrams > declarative React micro-charts**.
2. **Zero Empty Shells**: Every hydrated offline pack — 11,976 textbook slice pointers, 3,291 multi-context variants, 3,213 Kaoyan multi-method/Step-0/trap rows, 1,000 unit capstone boss problems, 177 bridge micro-lessons, 528 international course rows, and optional `.opus` audio clips — is wired end-to-end into production routes and verified by repository-wide invariant tests.
3. **Headless Isolation**: `deeptutor/learning/*` and `asset_path_resolver.py` have zero imports of `fastapi`, `deeptutor.api`, or `electron`.

---

## Local Installation & Quick Start

### Prerequisites
- **Python**: `3.11 – 3.14` (3.12 recommended)
- **Node.js**: `20+` with `npm`
- **OS**: Windows 10/11, macOS, or Linux

### 1. Clone & Install Backend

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

### 2. Install Frontend Dependencies

```bash
cd web
npm install
```

### 3. Run Locally

- **Single-Command Launch**:
  ```bash
  # From dt-src/ (pass --dev for Next.js hot reload)
  python scripts/start_web.py
  # Or via CLI:
  lucern --help
  ```
- **Split Dev Servers**:
  ```bash
  # Terminal 1 — Backend API (dt-src/)
  uvicorn deeptutor.api.main:app --host 127.0.0.1 --port 8001 --reload

  # Terminal 2 — Next.js Frontend (dt-src/web/)
  npm run dev
  ```
- **Desktop Client (Electron 45)**:
  The official desktop shell and packaging scripts live in `dt-src/apps/desktop/`. On Windows, `scripts/deploy-local-desktop.ps1` syncs local backend/frontend artifacts and validates startup parity.

### 4. Models & Optional Asset Packs
- **Local / Zero-Key Inference**: Install [Ollama](https://ollama.com/) with local models (`Lucern-Tutor`, `Lucern-VL`, or `Qwen2.5/Qwen3`) and probe them directly from Settings.
- **BYOK Cloud Providers**: Paste your provider API key in Settings to configure chat, vision, and embeddings in one step.
- **Verify Synced Offline Packs**:
  ```bash
  cd dt-src
  python scripts/sync_cloud_assets.py --source-root "<your_forge_root>" --tier 1,2 --check
  ```

---

## Repository Layout

| Directory | Purpose |
| :--- | :--- |
| `dt-src/deeptutor/` | Python backend (FastAPI routers, learning engine, STEM Atlas, deterministic verifiers, RAG, cognition model) |
| `dt-src/web/` | Next.js 16 frontend (zh/en UI, dot-grid whiteboard stage, 3-col prerequisite tree, Sugiyama star map, FSRS review & diagnosis) |
| `dt-src/apps/desktop/` | Official Electron 45 desktop shell and multi-platform runtime launchers |
| `dt-src/scripts/` | Contract export, router index generator, cold-start benchmark, repo hygiene & diagram quality audit scripts |
| `dt-src/tests/` | Backend unit, integration, and repository-wide invariant test suites |
| `docs/` | Architecture specs, design system rules, and post-milestone audit archives (`docs/audits/`) |

---

## Verification & Quality Gates

```bash
# 1. Router index, hygiene, cold-start budget, and diagram quality audit (dt-src/)
python scripts/build_router_index.py --check
python scripts/check_repo_hygiene.py
python scripts/bench_cold_start_and_ttft.py --report-only
python scripts/audit_diagrams_v2_quality.py

# 2. Backend test suites & deterministic eval gate (dt-src/)
pytest tests/

# 3. Frontend quality gates & route size budgets (dt-src/web/)
npm run check:fast
npm run build:perf
```

---

## License, Code Signing & Contributing

- **Open-Source License (`Apache-2.0`)**: Lucern and its official release packages are open-source under the OSI-approved **Apache License 2.0** — see [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
- **Code Signing & Provenance**: Free code signing for official Windows builds is provided via [SignPath.io](https://about.signpath.io/) (certificate by [SignPath Foundation](https://signpath.org/)), alongside Ed25519 runtime sealing, CycloneDX SBOMs, `SHA256SUMS.txt`, and GitHub Sigstore attestations — see [`SECURITY.md`](SECURITY.md#code-signing-policy).
- **Privacy & Feedback**: Lucern runs local-first with zero background telemetry — see [`PRIVACY.md`](PRIVACY.md). Submit in-app screenshot feedback to the [`feedback` branch](https://github.com/ojos0885/Lucern/tree/feedback) or join [GitHub Discussions](https://github.com/ojos0885/Lucern/discussions).
- **Contribution Rules**:
  1. Never commit runtime state, credentials, or large binary artifacts (`data/`, `*.sqlite3`, `.env`, `auth.json`, `*.gguf`, `*.opus`, `*.bin`, `*.safetensors`).
  2. When changing FastAPI routes or Pydantic response schemas, regenerate and verify contracts (`build_router_index.py`, `export_frontend_contracts.py`, `npm run contracts:generate`).
  3. Keep `zh` / `en` locale keys 100% symmetric (`npm run i18n:check`).
  4. Archive a source-grounded red-team evaluation under `docs/audits/` per [`post-milestone-audit.md`](.agents/rules/post-milestone-audit.md) before closing major milestones.

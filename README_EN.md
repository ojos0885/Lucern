# Lucern · 澄灯

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11%E2%80%933.14-3776AB.svg)](dt-src/pyproject.toml)
[![Next.js](https://img.shields.io/badge/Next.js-16-000000.svg)](dt-src/web)
[![Electron](https://img.shields.io/badge/Desktop-Electron%2045-47848F.svg)](dt-src/apps/desktop)
[![Latest Release](https://img.shields.io/github/v/release/ojos0885/Lucern?color=10B981&label=Release)](https://github.com/ojos0885/Lucern/releases/latest)
[![Microsoft Store](https://img.shields.io/badge/Microsoft%20Store-9N7ZX955WHC1-0078D4?logo=windows11&logoColor=white)](https://apps.microsoft.com/detail/9N7ZX955WHC1)
[![Downloads](https://img.shields.io/github/downloads/ojos0885/Lucern/total?color=B45309&label=Downloads)](https://github.com/ojos0885/Lucern/releases/latest)

**English** | [简体中文](README.md)

> **Lucern** is a **local-first, open-source STEM cognitive tutor** built around four integrated pillars: **source-grounded textbook reading, deterministic verified tutoring, a unified learner cognition model, and FSRS-6 spaced repetition** — combining on-demand 10-subject curriculum packs, a closed-loop Course Study workspace, a 6-archetype Knowledge Sheet engine, and interactive visuals offline or with your own local/cloud models.

### Download Windows Desktop App (Recommended)

- **Microsoft Store Official Build (Recommended · Microsoft-Signed, Zero SmartScreen Warning)**:
  - Direct Store Link: [Install Lucern from Microsoft Store](https://apps.microsoft.com/detail/9N7ZX955WHC1) (Store ID: `9N7ZX955WHC1`)
  - Signed by Microsoft Store's official root certificate (no SmartScreen unknown-publisher prompt), with automatic Store updates and native `.pdf` file association.
- **Latest Release & Changelog**: [View Releases on GitHub](https://github.com/ojos0885/Lucern/releases/latest) · [Full Changelog (`CHANGELOG.md`)](CHANGELOG.md)
- **Standalone Windows Installer (Offline / Non-Store Alternative)**:
  - GitHub Releases: [Download `Lucern-Windows-Setup.exe`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Setup.exe)
  - Cloudflare R2 Mirror (CDN Accelerated): [Download `Lucern-Windows-Setup.exe`](https://releases.lucern.cc/latest/Lucern-Windows-Setup.exe)
  - Bundles Python / Next.js / Electron, preserves all local study data across in-place upgrades, and supports SHA-256 + Ed25519 verified in-app updates (**Cloudflare R2 primary with automatic GitHub Releases fallback**).
- **Portable Archive**:
  - GitHub Releases: [Download `Lucern-Windows-Portable.zip`](https://github.com/ojos0885/Lucern/releases/latest/download/Lucern-Windows-Portable.zip) · Cloudflare R2 Mirror: [Download `Lucern-Windows-Portable.zip`](https://releases.lucern.cc/latest/Lucern-Windows-Portable.zip)
  - Extraction tip: Extract to a short path (e.g. `D:\Lucern`) or use **7-Zip / WinRAR**; if an older portable archive hits Windows Explorer `0x80004005` under `Downloads`, cancel and extract to a shorter path (or use `Setup.exe`).
- **Verification & Provenance**: Official releases include `SHA256SUMS.txt`, CycloneDX 1.5 SBOMs, Ed25519 runtime sealing, and GitHub Sigstore attestations — see [`SECURITY.md`](SECURITY.md#code-signing-policy) and [`PRIVACY.md`](PRIVACY.md).

---

## Core Capabilities (v1.2.5)

| Capability | Scale & Verified Metrics | Learner Value |
| :--- | :--- | :--- |
| **10-Subject STEM Atlas & 30 Textbook Views** | **10 subjects · 121 units · 1,212 topics · 3,992 atomic KCs · 30 textbook edition views** | Covers Junior High Math/Physics/Chemistry, High School Math/Physics/Chemistry/Biology, and University Calculus / Linear Algebra / Probability with clean-room edition projections |
| **On-Demand Curriculum Packs & Slim Installer** | **96.8 MB → 22.7 MB `.tar.zst` · `packs.lucern.cc` (R2 primary + GitHub fallback)** | Cuts 70+ MB from the desktop installer; supports HTTP `Range` resume, zero-trust SHA-256 / XSS / anti-`.py` checks, zero-restart hot-mount & lossless uninstall, plus a 77 KB built-in cross-subject skeleton (189 edges · 332 concepts) |
| **Native Interactive Labs & Inline Chat Visuals** | **100 handcrafted Kit v2 interactive labs + on-demand inline visuals & teaching microcards** | Zero external CDNs with light/dark theme sync; ordinary chats generate interactive visual cards on demand (strict offline sandbox CSP + blank-canvas self-heal), microcards, and inline whiteboard `/btw` Q&A |
| **0-API Offline Whiteboards & Enriched Banks** | **1,212 offline whiteboard decks · 1,137 gated `diagrams_v2` SVGs · 3,992 Feynman & decision trees** | Works fully offline with 8,087 textbook slice pointers, 3,291 context variants, 3,213 Kaoyan multi-method/trap rows, 1,000 unit capstone boss problems, and 177 bridge micro-lessons |
| **Course Study Workspace & Knowledge Sheet Engine** | **Closed-loop Course Study + Knowledge Sheet V1–V3 (6 layout archetypes)** | Unifies course reading, scoped textbook Q&A, paper review, step practice, and FSRS scheduling; Knowledge Sheets support multi-source fusion, SymPy verification, A4 print partitioning, and native Electron vector PDF export |
| **Deterministic Verifiers & Anti-Spoiler `/branch`** | **SymPy / `math_verify` + embedded math/matrix blanks + 121-unit deterministic checkers** | Executes symbolic, numeric, discrete, linear-system, and science grading deterministically instead of LLM mental math; pairs with step-anchored `/branch` Q&A and 3-variant exam transfer previews |
| **FSRS-6 Advanced Scheduling × ZPD Honesty** | **Easy Days · Schedule Break · Sibling Dispersal · Undoable Hard-Drift Fix · FIRe 2.0** | Unified cognitive state with dual-track mastery honesty (cued answers never inflate independent mastery), read-only load previews, prerequisite decay, and misconception profiling |
| **Edge Calibration, BYOK Data-Saver & `.apkg`** | **`model_hub_capabilities.json` + BYOK Data-Saver + lossless `.apkg` export** | Supports local Ollama models and cloud reasoning models (`>= medium` reasoning floor preserved); Data-Saver suppresses raw scanned PDF page images; `.apkg` exports preserve inline media & image-occlusion masks while scrubbing host paths |
| **Local-First Privacy & Scholar Desk** | **Local SQLite WAL storage + Watercolor Avatar Studio + time-of-day scholar greetings** | Zero hidden telemetry with verifiable offline backup/restore; includes 8 warm-paper watercolor bookplate avatars, 6 mineral-ink monogram seals, local photo upload, and restrained tutor addressing |

---

## Architecture Overview

Lucern strictly separates its **headless core** from transport adapters and client shells:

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

### Hosted Mirrors & Custom Domains (`lucern.cc`)

| Service | Primary Endpoint | Failover & Integrity |
| :--- | :--- | :--- |
| **Desktop Releases & Auto-Update** | `https://releases.lucern.cc` | Cloudflare R2 primary with automatic GitHub Releases fallback; SHA-256 + Ed25519 signed runtime verification |
| **On-Demand Curriculum Packs** | `https://packs.lucern.cc` | Cloudflare R2 primary with automatic `atlas-packs-v1.2.5` GitHub Release fallback; HTTP `Range` resume & atomic rollback |
| **Redacted Feedback Relay** | `https://feedback.lucern.cc` | Cloudflare Worker ([`infra/feedback-relay/`](infra/feedback-relay)); strips secrets client-side before committing to `feedback` branch |

### Engineering Guarantees
1. **Visual & Sandbox Security Gates**: Offline `diagrams_v2` SVGs pass deterministic XML, placeholder-leak, and geometry collision checks; whiteboards enforce a 3-tier hierarchy (**100 handcrafted Kit v2 labs > quality-gated vector diagrams > declarative micro-charts**); offline sandboxed HTML cards enforce strict `connect-src 'none'` CSP.
2. **Zero-Restart On-Demand Pack Loop**: Curriculum packs contain pure data only (zero `.py` files, symlinks, hardlinks, or path traversal), hot-mounting live into KST placement, 30 textbook edition outlines, L1–L2 problem banks, offline whiteboards, and EduGraph queries; uninstalling frees static disk space while leaving SQLite study history intact.
3. **Headless Isolation**: `deeptutor/learning/*` stays decoupled from `fastapi` and `electron`.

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
  The desktop shell and packaging pipeline live in `dt-src/apps/desktop/`. On Windows, [`scripts/deploy-local-desktop.ps1`](scripts/deploy-local-desktop.ps1) syncs local artifacts and validates startup parity.

### 4. Models & On-Demand Curriculum Packs (Optional)
- **Local / Zero-Key Inference**: Install [Ollama](https://ollama.com/) with local models (`Qwen2.5`, `Qwen3`, or tuned edge models) and probe them directly from Settings.
- **BYOK Cloud Providers**: Paste your provider API key in Settings to configure chat, vision, and embeddings in one step, with optional **BYOK Data-Saver Mode**.
- **Build On-Demand `.tar.zst` Curriculum Packs**:
  ```bash
  cd dt-src
  python scripts/build_atlas_packs.py --output-dir dist/atlas-packs --version 1.2.5
  ```

---

## Repository Layout

| Directory | Purpose |
| :--- | :--- |
| `dt-src/deeptutor/` | Python backend (FastAPI routers, learning engine, STEM Atlas, on-demand pack manager, Course Study, Knowledge Sheet, deterministic verifiers & RAG) |
| `dt-src/web/` | Next.js 16 frontend (zh/en UI, Course Study & Knowledge Sheet workbenches, whiteboards & interactive labs, pack manager drawer, FSRS review & scholar profile) |
| `dt-src/apps/desktop/` | Official Electron 45 desktop shell, Ed25519 runtime hot-switch host, vector PDF export & slim runtime packager |
| `dt-src/scripts/` | Contract export, router index, curriculum pack builder (`build_atlas_packs.py`), R2 release sync (`sync_release_to_r2.py`) & quality audit scripts |
| `dt-src/tests/` | Backend unit, end-to-end, and repository-wide invariant test suites |
| `infra/feedback-relay/` | Cloudflare Worker source and deployment guide for redacted user feedback intake |
| `docs/` | Architecture plans, design docs, and engineering guidelines |

---

## Verification & Quality Gates

```bash
# 1. Router index, hygiene, cold-start budget, and diagram quality audit (dt-src/)
python scripts/build_router_index.py --check
python scripts/check_repo_hygiene.py
python scripts/bench_cold_start_and_ttft.py --report-only
python scripts/audit_diagrams_v2_quality.py

# 2. Backend test suites (dt-src/)
pytest tests/

# 3. Desktop shell check & unit tests (dt-src/apps/desktop/)
npm run check && npm test

# 4. Frontend quality gates & route size budgets (dt-src/web/)
npm run check:fast
npm run build:perf
```

---

## License, Code Signing & Contributing

- **Open-Source License (`Apache-2.0`)**: Lucern and its official release packages are open-source under the OSI-approved **Apache License 2.0** — see [`LICENSE`](LICENSE), [`NOTICE`](NOTICE), and [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
- **Code Signing & Provenance**: Free code signing for official Windows release binaries of **Lucern** is provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/), alongside Ed25519 runtime sealing, CycloneDX 1.5 SBOMs, `SHA256SUMS.txt`, and GitHub Sigstore attestations — see [`SECURITY.md`](SECURITY.md#code-signing-policy).
- **Privacy & Feedback**: Lucern runs local-first with zero background telemetry — see [`PRIVACY.md`](PRIVACY.md). Submit in-app screenshot feedback via `https://feedback.lucern.cc` to the [`feedback` branch](https://github.com/ojos0885/Lucern/tree/feedback), or join [GitHub Discussions](https://github.com/ojos0885/Lucern/discussions).
- **Contribution Rules**:
  1. Never commit runtime state, credentials, or large binary artifacts (`data/`, `*.sqlite3`, `.env`, `auth.json`, `*.gguf`, `*.opus`, `*.bin`, `*.safetensors`).
  2. When changing FastAPI routes or Pydantic response schemas, regenerate and verify contracts (`build_router_index.py`, `export_frontend_contracts.py`, `npm run contracts:generate`).
  3. Keep `zh` / `en` locale keys 100% symmetric (`npm run i18n:check`) and keep every page bundle within budget (`npm run perf:check`).

# Lucern Open-Core & Commercial Licensing Policy (Draft)

> **Draft Notice**: This document defines the Open-Core / Dual-License boundary for **Lucern · 澄灯** (`Sdeeptutor`) and accompanies the Apache License 2.0 in [`LICENSE`](LICENSE). For commercial licensing inquiries, contact the Lucern project maintainers.

---

## 1. Two-Tier Open-Core Architecture

Lucern uses a clear **Open-Core / Dual-License** split between its open-source software runtime and its curated curriculum/weight assets:

### Tier A — Open-Source Core Engine & Personal Desktop Client (`Apache-2.0`)
The following components are licensed under the **Apache License, Version 2.0** (see [`LICENSE`](LICENSE)):
- **Headless Core Engine SDK** (`dt-src/deeptutor/learning/`, `dt-src/deeptutor/services/practice/`, `dt-src/deeptutor/services/cognition/`, `dt-src/deeptutor/core/`, ~172k LOC — zero FastAPI / Electron dependencies; see [`docs/architecture/HEADLESS_CORE_SDK.md`](docs/architecture/HEADLESS_CORE_SDK.md));
- **Application Runtime, API Adapters & Web/Desktop Shells** (`dt-src/deeptutor/api/`, `dt-src/web/`, `dt-src/apps/desktop/`);
- **General-Purpose Tooling, Verifier Protocols & Interactive Kit v2 Renderer Framework**.

Under Apache-2.0, individuals, researchers, and organizations may inspect, modify, self-host, and redistribute the software code subject to Apache-2.0 notice and attribution terms (and third-party notices in `NOTICE` and `THIRD_PARTY_NOTICES.md`).

### Tier B — Curated 10-Subject Chinese Curriculum Assets & On-Device Model Weights (`Dual-License`)
The following assets are **NOT** granted unrestricted commercial redistribution rights under Apache-2.0 and are governed by this Dual-License boundary:
1. **10-Subject Curated Chinese STEM Curriculum Assets** (the split v2 syllabus graphs, 3,992 sub-knowledge components, curated misconception banks, worked-example ladders, problem-specific diagrams, and prebaked offline tutor banks across junior high, senior high, and university STEM subjects);
2. **Fine-Tuned On-Device Model Weights & Adapters** (domain-specialized SFT/DPO/GRPO LoRA adapters and quantized local inference weights distributed for Lucern).

---

## 2. Permitted Free Use vs. Commercial License Requirement

| Deployment / Use Case | Apache-2.0 Software Runtime & Headless Core | 10-Subject Curriculum Assets & On-Device Weights |
|---|---|---|
| **Individual Non-Commercial Self-Study** (personal desktop app, self-study, personal research) | **Free & Open-Source** (Apache-2.0) | **Free** for individual, non-commercial personal study |
| **Academic / Open-Source Evaluation** (reproducing benchmarks, non-commercial research) | **Free & Open-Source** (Apache-2.0) | **Free** for non-commercial academic research with attribution |
| **OEM Hardware Bundling** (pre-installing on study tablets, e-ink devices, laptops, learning machines) | Apache-2.0 (with attribution) | **Commercial License Required** |
| **Tutoring & EdTech Institutions** (commercial cram schools, SaaS tutoring platforms, paid student portals) | Apache-2.0 (with attribution) | **Commercial License Required** |
| **University & Enterprise Deployments** (institutional multi-seat deployments, campus/corporate LMS integration) | Apache-2.0 (with attribution) | **Commercial License Required** |

---

## 3. Clean Separation Guarantees

1. **No Copyleft Contagion on Core Engine**: Embedding the Apache-2.0 Headless Core Engine with your own curriculum graphs, question banks, or third-party LLM endpoints does **not** require a commercial curriculum license.
2. **Zero Telemetry / Local-First Respect**: Individual desktop learners running Lucern locally retain full offline ownership of their study logs, annotations, and personal memory files.
3. **Reservation of Rights**: Except for the Apache-2.0 grant covering the software source code and the non-commercial personal study grant above, all rights in the curated curriculum assets, model weights, and Lucern / 澄灯 trademarks are reserved by the copyright holders.

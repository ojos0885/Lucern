# Lucern Headless Core Engine SDK Boundary

**Status**: Phase 4.5 (`v1.0-Slim & Polish`) Architecture Contract  
**License**: Apache License 2.0 (see [`LICENSE`](../../LICENSE) and [`LICENSE-COMMERCIAL.md`](../../LICENSE-COMMERCIAL.md) for curriculum assets & model weights)

---

## 1. Overview & Motivation

Lucern separates its **Headless Learning & Verification Core Engine** (~171.6k LOC across 159 Python modules) from transport adapters (`deeptutor.api`, FastAPI HTTP/WebSocket handlers) and desktop/web shells (`dt-src/web`, `dt-src/apps/desktop` Electron shell).

The Headless Core Engine can be embedded directly in Python CLI tools, offline evaluation harnesses, batch grading pipelines, or server workers **without** importing FastAPI, Starlette, uvicorn, Next.js, or Electron.

---

## 2. Exact Subsystem Inventory & Measured LOC

Measured on `dt-src/deeptutor/` after Batch E.1 test extraction (`deeptutor/learning/tests/` migrated to `dt-src/tests/learning/legacy_unit/`):

| Subsystem Path | Python Files | Measured LOC | Core Responsibilities |
|---|---:|---:|---|
| `deeptutor/learning/` (incl. `learning/atlas/` & `learning/atlas/kc_templates/`) | 50 | 65,733 | Split v2 10-subject STEM knowledge atlas (`stem_atlas_index.json` + lazy per-subject loader + `legacy_v1_alias_map.json` + `default_symbol_bridges.json`), BKT/KST mastery belief state, FSRS-6 memory scheduling, step scaffold runtime, 64 Kit v2 offline interactive visualizers, and diagnostic templates. |
| `deeptutor/services/practice/` (incl. `stem_verifiers/` & `closed_loop_engine/`) | 71 | 96,780 | 257+ symbolic/numeric STEM verifiers (`sympy`/AST/domain validators across math, physics, chemistry, biology, university calculus/linalg/prob), 9-layer tutor/offloading/anti-gaming guardrails (`tutor_guard.py`, `offloading_guard.py`, `concept_rubric_antigaming.py`, `step_verifier.py`), FSRS-6 local optimizer, closed-loop remediation, and chapter checkpoints. |
| `deeptutor/services/cognition/` | 19 | 5,313 | Transparent Markdown memory ledger (`memory_claims.py`, `memory_documents.py`, `memory_edges.py`), learner preferences, pedagogy policy, topic mastery projections, and explanation routing. |
| `deeptutor/core/` | 19 | 3,806 | Dependency-free domain contracts, errors, capability/tool protocols, grounding & untrusted-content boundaries, pure math sandbox, and stream/trace value objects. |
| **Total Headless Core** | **159** | **171,632** | Zero FastAPI, HTTP/WebSocket adapter, or Electron dependencies. |

---

## 3. Architectural Isolation & Dependency Rules

### 3.1 `.importlinter` Contracts (`dt-src/.importlinter`)
1. **`core-purity`**: `deeptutor.core` MUST NOT import `deeptutor.app`, `deeptutor.api`, `deeptutor.runtime`, or `deeptutor.services`.
2. **`no-api-backimports`**: `deeptutor.learning`, `deeptutor.services`, `deeptutor.tarn_core`, `deeptutor.knowledge`, `deeptutor.multi_user`, `deeptutor.capabilities`, `deeptutor.agents`, and `deeptutor.runtime` MUST NOT import `deeptutor.api` (0 `ignore_imports` exceptions).
3. **`app-adapter-direction`**: `deeptutor.app` MUST NOT import `deeptutor.api`.

### 3.2 AST-Enforced Runtime & Framework Gates
- `dt-src/scripts/check_architecture.py` enforces layer purity, zero `deeptutor.eval` imports in production code, and acyclic layer dependencies across all `deeptutor/` modules (inspecting function-local imports as well as module-level imports).
- `dt-src/tests/learning/test_headless_core_boundary.py` strictly verifies via Python `ast.parse` that all 159 modules across `deeptutor/learning/`, `deeptutor/services/practice/`, `deeptutor/services/cognition/`, and `deeptutor/core/` contain **0** imports (module-level or nested) of:
  - `deeptutor.api` (and any submodule)
  - `fastapi` (and any submodule)
  - `electron` (and any submodule)

---

## 4. Embedding Entry Points (Adapter-Free)

| Capability | Module | Primary Entry Points |
|---|---|---|
| Knowledge Atlas (lazy per-subject) | `deeptutor.learning.atlas.loader` | `get_atlas_registry()`, `AtlasRegistry.get_subject(sid)`, `AtlasRegistry.get_kc_or_alias(kc_id)`, `AtlasRegistry.resolve_kc_id(legacy_id)` |
| Mastery & Pacing Engine | `deeptutor.learning.mastery`, `deeptutor.learning.service`, `deeptutor.learning.pacing` | `compute_mastery()`, `evaluate_dual_verification()`, `LearningService`, pacing & burnout state models |
| Step Scaffold & Visualizers | `deeptutor.services.practice.step_scaffold_runtime`, `deeptutor.learning.atlas.html_templates` | Step scaffold session state & offline Kit v2 HTML template builder |
| STEM Verifiers & Guardrails | `deeptutor.services.practice.stem_verifiers`, `deeptutor.services.practice.tutor_guard`, `deeptutor.services.practice.offloading_guard` | Symbolic/numeric answer grading and 9-layer pedagogical safety checks |
| Spaced Review & Retention | `deeptutor.services.practice.retention_engine`, `deeptutor.services.practice.fsrs_optimizer_local` | FSRS-6 scheduling, local parameter fitting, and exam triage |
| Cognition & Memory Ledger | `deeptutor.services.cognition.store`, `deeptutor.services.cognition.pedagogy_policy` | Markdown-backed learner memory claims, mastery state, and pedagogy routing |

---

## 5. Verification Commands

Run from `dt-src/`:

```powershell
.\.venv\Scripts\python.exe scripts/check_architecture.py
.\.venv\Scripts\pytest.exe tests/learning/test_headless_core_boundary.py -v
```

# Changelog

All notable milestones and releases for **Lucern · 澄灯** are documented in this file.

---

## [v1.0.1] — 2026-12-06

### Fixed (Stability, Cold-Start & UX Polish)
- **Mastery Pipeline P0 Fix**: Fixed `find_knowledge_point` tuple unpacking in `deeptutor/capabilities/mastery/pipeline.py` so STEM Atlas review and dialogue turns no longer crash with `'str' object has no attribute 'id'`.
- **Settings Response Tolerance**: Updated nullable legacy snapshot fields in `billing` and `study_duration` response schemas (`T | None = None`) to eliminate 500 `ResponseValidationError` logs on legacy databases.
- **Cross-Workspace Course Deduplication**: Added `atlas_subject_id` idempotency in `from-atlas` / placement commit and non-destructive deduplication in course list aggregation (always preserving paths with `completed_kps > 0`).
- **Sub-120 ms Review & Diagnosis Cold Path**: Added lightweight `get_subject_module_summaries()` in `AtlasRegistry` (reading only index + curriculum plans without parsing 121 unit JSON files), bounded concurrent workspace aggregation (`Semaphore(4)`), memoized SQLite schema init, WAL-signature caching (`60s` TTL) on `get_subject_diagnosis_multi`, and non-blocking SWR hydration in `ReviewSubjectDiagnosisPanel.tsx`.
- **Faster Desktop Cold Start**: Removed redundant serial `netstat` calls in `fast-start.cmd`, added stepped `waitForBackendHealth` polling (`20ms -> 40ms -> 70ms`) in `attached.mjs`, added low-priority warmup in `/health/desktop-home-ready`, and persisted non-sensitive `llm-options` SWR snapshots so `/chat` renders the composer immediately on first frame.
- **KitLabIframe Auto-Resize**: Replaced capped `max-h-[720px]` iframes in `WhiteboardLectureStage.tsx` with controlled `KitLabIframe` listening for `lucern-kit-height` (`340px–2400px`) and syncing `lucern-theme` without clipping expanded takeaways.
- **Airy 3-Column Prerequisite Tree & Outline Sync**: Reduced top header stacking (`+90~120px` lift), auto-collapsed generic `focus.reason_zh`, added `pb-10` bottom buffer and collision-free card metadata rows in `ThreeColPrerequisiteTree.tsx`, and cleaned outline math escapes in `MasteryStudy.tsx`.

### Added (Visual Quality Gate & Full Asset Activation)
- **Deterministic `diagrams_v2` Visual Quality Gate**: Added `validate_diagram_v2_visual_quality()` and `require_visual_quality=True` default filtering in `offline_tutor_store.py` (blocking XML errors, unresolved `{param}` / raw LaTeX leaks, `< 4` primitives, open non-closed scatter lines, parallel ghost lines, and `<text>` collisions), paired with 3-tier whiteboard priority (**Kit v2 Lab > Quality-Gated SVG > Declarative React Micro-Chart**).
- **Zero Empty-Shell Cloud Asset Activation**:
  - Exposed 6 typed enrichment & international endpoints under `dt-src/deeptutor/api/routers/learning/mastery_enrichment_routes.py` (KP enrichment, unit boss & textbook slices, 177 bridge micro-lessons, 4 Apache-2.0 international courses & English whiteboards, and traversal-guarded `.opus` whiteboard audio).
  - Wired `kaoyan_enrichment`, quality-gated `diagram_svg` fallback, and 3,291 multi-context `variants` into `StepScaffoldRuntime` and `StepScaffoldCard.tsx`.
  - Added international catalog browsing in `learning/mastery/page.tsx`, bridge/boss drawers in `ThreeColPrerequisiteTree.tsx` / `MasteryStarMap.tsx`, and `.opus` playback rate controls (`0.85x / 1.0x / 1.25x`) in `WhiteboardSubtitleBar.tsx`.
  - Locked zero empty shells with `dt-src/tests/invariants/test_offline_packs_zero_empty_shells.py`.
- **Audit & Docs Overhaul**: Added `dt-src/scripts/audit_diagrams_v2_quality.py`, `docs/audits/2026-12-06-diagrams-v2-quality-report.json`, and `docs/audits/2026-12-06-v1.0-milestone-audit.md`; rewrote `README.md` and `README_EN.md` with zero legacy residues.

---

## [v1.0] — 2026-12-05 (`87c89546`, `LUCERN_V1_0_COMPLETE_SEALED`)

### Added
- **Batch 5 (Local-First Polish & Multimodal Delivery)**:
  - Tier-3 asset path resolver (`asset_path_resolver.py`), local pack installation hooks, and Tier-2 offline pack hydration (`asset_sync_manifest.json` + `sync_cloud_assets.py`).
  - MinerU line OCR cache, `< 50 ms` cheatsheet rendering, VLM L1–L4 fallback, and 1,000-page textbook PDF benchmark.
  - 2x infographic export, Pocket FSRS flashcards, local vision drawer, and 5 desktop UX hotfixes (whiteboard scroll, formula fit, PDF OCR, minimal `/chat`, SWR cheatsheet).
- **Batch 4B (Interactive Lab Overhaul)**:
  - Upgraded 64 + 15 = **79 Ciechanowski-grade Kit v2 interactive labs** (`html_templates.py` + `html_templates_extra15.py`) with 158-view light/dark visual QA.
- **Batch 4A & Batch 3 (Pedagogy, Whiteboard & Honest Mastery)**:
  - Pure-React dot-grid whiteboard stage (`WhiteboardLectureStage.tsx`), 7 declarative micro-charts, and 1,212 offline whiteboard decks.
  - Three-column prerequisite tree (`ThreeColPrerequisiteTree.tsx`), Sugiyama prerequisite star map (`MasteryStarMap.tsx`), 4-in-1 study schedule, FSRS-6 + BKT honest mastery & diagnosis workbench.
- **Batch 2B (Unified IA & Zen Reading)**:
  - Single-source 5-item navigation, split-first `/chat`, zen practice stage, 3-tier Socratic guidance, and A4 printable cheatsheets.

---

## [v0.95] — 2026-11-26 (Post-Phase-0 Waves 0.5–6 & Cloud Asset Hydration)

### Added & Hardened
- **Headless Core & Typed Contracts**: Separated zero-dependency headless learning core, generated strict OpenAPI / TypeScript contracts across browser/admin/internal surfaces, and added deterministic 3-split holdout evaluation gates (`deeptutor.eval.holdout_gate`).
- **10-Subject STEM Atlas v2**: Scaled from legacy V1 nodes to 10 subjects, 121 units, 1,212 topics, and 3,992 atomic KCs with 257+ deterministic STEM verifiers (`SymPy`, `math_verify`, `stem_verifiers`).
- **Large Textbook & Academic Writing**: Added range-paged 700–1,000p PDF reader, editable Word OMML formula export, bilingual lexical + vector hybrid retrieval, and Electron 45 official desktop packaging (`dt-src/apps/desktop/`).
- **Tier-1 Calibrators & Cloud Hydration Prep**: Hydrated `ocr_bucket_calibrator.json`, `offloading_guard_calibrator.json`, and `model_hub_capabilities.json` (14 benchmarked local/edge models including `Lucern-Tutor` and `Lucern-VL`).

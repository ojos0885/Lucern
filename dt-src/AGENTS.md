# DeepTutor — Agent-Native Architecture

## Frontend design and UX

For learning-workspace UI changes, read `.agents/skills/deeptutor-ui/SKILL.md` and
the repository `DESIGN.md`, and follow the 4-layer UI design guidance rule in
`../.agents/rules/ui-design-guidance.md` (`impeccable` for design language & commands,
`skills-for-design-engineers` for judgment principles, `gsap-skills` for targeted
complex implementations, `transitions-dev` for small, precise micro-interaction polish).
Run `npm run design:generate` after editing its tokens;
`npm run design:check` verifies generated CSS/JS, references and theme text contrast.
Preserve existing reading preferences, durable turn events and user scroll/citation context.

## Engineering skills

From the monorepo root use these explicit entries. Codex started in `dt-src` or a
descendant can also discover its repository skills. Gemini can open the same index.
For shared terms use [CONTEXT.md](CONTEXT.md). Pick the entry that matches the failure.

| Work | Entry | Owner |
| --- | --- | --- |
| End-to-end regression, wrong resource or upgrade | [Debug](.agents/skills/deeptutor-debug/SKILL.md) | Codex, Gemini for the observed UI |
| Textbook retrieval, support and final ranking | [Retrieval](.agents/skills/deeptutor-retrieval/SKILL.md) | Codex |
| PDF page, highlight or return context | [Reader](.agents/skills/deeptutor-reader/SKILL.md) | Codex + Gemini |
| Provider retry, cancellation and usage | [Network](.agents/skills/deeptutor-network/SKILL.md) | Codex |
| Outbound payload and credential review | [Security](.agents/skills/deeptutor-security/SKILL.md) | Codex |
| Layout, theme and accessible interaction | [UI](.agents/skills/deeptutor-ui/SKILL.md) | Gemini, reviewed by Codex |
| Post-milestone deep user, AI, UX, security & sync evaluation | [Milestone Audit](.agents/skills/deeptutor-milestone-audit/SKILL.md) | Codex + Gemini / Antigravity |

Use the [existing acceptance record](../docs/DeepTutor-审查包/templates/验收记录模板.md)
for applicable evidence. Release gates and residual defects follow the user's current priorities.

## Overview

DeepTutor is an **agent-native** intelligent learning companion organized
around a two-layer plugin model — single-shot **Tools** invoked by the
LLM, and multi-stage **Capabilities** that take over a turn — exposed
through three entry points: CLI, WebSocket API, and Python SDK. All three
enter the durable turn application service before the shared turn engine
routes a normalized context to the selected capability.

## Architecture

```
Entry Points:  CLI (Typer)  |  WebSocket /ws  |  Python SDK
                    ↓                   ↓                   ↓
              ┌─────────────────────────────────────────────────┐
              │          TurnApplicationService                 │
              │   persists, coordinates, and replays turns      │
              └──────────────────────┬──────────────────────────┘
                                     ↓
              ┌─────────────────────────────────────────────────┐
              │       TurnEngine → ChatOrchestrator              │
              │   routes UnifiedContext → selected Capability    │
              │   (defaults to `chat`)                           │
              └──────────┬──────────────┬───────────────────────┘
                         │              │
              ┌──────────▼──┐  ┌────────▼──────────┐
              │ ToolRegistry │  │ CapabilityRegistry │
              │  (Level 1)   │  │   (Level 2)        │
              └──────────────┘  └────────────────────┘
```

`TurnApplicationService` owns durable turn state and replay through the
session store and runtime coordinator. Each execution uses a per-turn
`StreamBus`; the orchestrator emits events, the turn runtime persists them,
and adapters replay them to consumers. Runtime settings live in
`data/user/settings/*.json` — project-root `.env` files are intentionally
ignored.

### Level 1 — Tools

Single-function tools the LLM picks on demand. Eight user-toggleable tools
surface in `/settings/tools`:

| Tool                 | Description                                   |
| -------------------- | --------------------------------------------- |
| `brainstorm`         | Breadth-first idea exploration with rationale |
| `web_search`         | Web search with citations                     |
| `paper_search`       | arXiv preprint search                         |
| `zotero_search`      | Search a configured Zotero library            |
| `reason`             | Dedicated deep-reasoning LLM call             |
| `geogebra_analysis`  | Analyze math images into GeoGebra commands    |
| `imagegen`           | Generate images                               |
| `videogen`           | Generate videos                               |

`USER_TOGGLEABLE_TOOL_NAMES` in `deeptutor/tools/builtin/__init__.py` is the
authoritative toggle list. Other built-ins are **context-gated** or
capability-owned: `CONFIGURABLE_BUILTIN_TOOL_NAMES` declares the context-gated
surface, while `deeptutor/agents/_shared/tool_composition.py` owns the mount
rules (`ToolMountFlags`) and the always-available workspace tools. Examples
include `rag`, memory and notebook tools, `read_skill`, deferred MCP/CLI tools,
`exec`, `ask_user`, and mastery navigation. `--tool` selects from the
user-toggleable whitelist; it does not bypass context or capability gates.

### Level 2 — Capabilities

Multi-stage pipelines that own the turn:

| Capability       | Stages                                                |
| ---------------- | ----------------------------------------------------- |
| `chat`           | exploring → responding (single agentic loop, default) |
| `ask_questions`  | responding (chat loop forced through `ask_user`)      |
| `deep_solve`     | responding (chat loop + solve planning tools)         |
| `deep_question`  | ideation → generation                                 |
| `deep_research`  | rephrasing → decomposing → researching → reporting    |
| `visualize`      | analyzing → generating → reviewing (SVG / Chart.js / Mermaid / HTML; or routes to Manim sub-stages via `render_type`) |
| `math_animator`  | concept_analysis → concept_design → code_generation → code_retry → summary → render_output |
| `mastery_path`   | responding (Guided Learning — chat loop + mastery tools, gated per topic type) |
| `immersive_reading` | responding (document- or timestamp-grounded media reading loop) |
| `video_lesson`   | code_generation → render_check → render_output (Remotion lesson played live in the browser, with TTS narration) |

All capabilities converge on `emit_capability_result()` in
`deeptutor/agents/_shared/capability_result.py` so every turn emits the same envelope
(response payload + `cost_summary` from `UsageTracker`). Status copy and
prompts are i18n'd via `capabilities/prompts/{en,zh}/<name>.yaml`.

## CLI Usage

```bash
# Install from the current dev source checkout
python -m pip install -r requirements/full.txt
python -m pip install -e . --no-deps

# Alternative in 1.7.0: choose one in a separate wheel environment
python -m pip install "deeptutor[full]"  # Full app, CLI + Web/API
python -m pip install deeptutor         # Core CLI/SDK (chat + ask_questions)
python -m pip install deeptutor-cli     # Compatibility alias for core

# Run any capability
deeptutor run chat "Explain Fourier transform"
deeptutor run deep_solve "Solve x^2=4" --kb my-kb
deeptutor run visualize "Animate sine wave" --config render_mode=manim_video

# Interactive REPL
deeptutor chat
# (inside the REPL: /regenerate or /retry re-runs the last user message)

# Partners (IM-connected companions)
deeptutor partner list

# Knowledge bases, memory, server
deeptutor kb list
deeptutor kb create my-kb --doc textbook.pdf
deeptutor memory show
deeptutor serve --port 8001       # API server only
deeptutor start                   # backend + frontend together
```

Examples beyond core require their owning modules; use `deeptutor module list`
to inspect installed/enabled/ready states and `deeptutor plugin list` to discover
registered capabilities and tools. Source Web startup also needs Node.js 22 LTS
and `npm ci --legacy-peer-deps` in `web/`. CLI-only source users can skip frontend
setup, but still need the full Python dependencies. Follow
[Agent Setup](docs-for-dev/AGENT_SETUP.md) for credentials and verification.

## Key Files

| Path                                       | Purpose                              |
| ------------------------------------------ | ------------------------------------ |
| `deeptutor/runtime/orchestrator.py`        | `ChatOrchestrator` — unified entry   |
| `deeptutor/runtime/launcher.py`            | Backend + frontend lifecycle / port discovery |
| `deeptutor/runtime/registry/`              | Tool + Capability registries         |
| `deeptutor/runtime/bootstrap/builtin_capabilities.py` | Built-in capability class paths |
| `deeptutor/services/config/runtime_settings.py` | JSON settings + process-env overrides |
| `deeptutor/services/subagent/`             | Local/remote agent connectors; register each backend in `registry.py` and its model options in `models.py` (Grok CLI uses native `streaming-json`) |
| `deeptutor/core/stream.py`, `deeptutor/runtime/stream_bus.py` | StreamEvent protocol + async fan-out |
| `deeptutor/core/tool_protocol.py`          | `BaseTool` + `ToolDefinition`         |
| `deeptutor/core/capability_protocol.py`    | `TurnCapability` + `CapabilityManifest` |
| `deeptutor/core/context.py`                | `UnifiedContext` dataclass            |
| `deeptutor/tools/builtin/__init__.py`      | All built-in tool wrappers           |
| `deeptutor/capabilities/`                  | Built-in capability implementations  |
| `deeptutor/app/`                           | `DeepTutorApp` SDK facade + durable application service |
| `deeptutor_cli/main.py`                    | Typer CLI entry point                |
| `deeptutor/api/routers/unified_ws.py`      | Unified WebSocket endpoint           |
| `apps/desktop/`                            | Open DeepTutor desktop apps for MacOS and Windows (Electron shell + bundled core; per-target builds in `platforms/`) |

## Dependency Layers

The 1.7.0 layout is modular; 1.6.15 and earlier packages use the
previous layout. Core owns the CLI, SDK and shared runtime; feature wheels must
match its version. `deeptutor-cli` is a metadata-only compatibility alias.
For development, use source or [local wheels](docs-for-dev/MODULES.md).

Module manifests own dependency groups; generated requirements files support
source, Docker and CI installs. `pyproject.toml` stores extra templates under
`tool.deeptutor.optional-dependencies`; `build_metadata.py` resolves same-version
wheel pins. Source checkouts expose all modules and install external dependencies
through `requirements/full.txt`, followed by `pip install -e . --no-deps`.
Use the source helper for optional extras rather than installing feature wheels
over the checkout:

```bash
python scripts/install_extras.py partners       # Partner channel SDKs
python scripts/install_extras.py matrix         # Matrix channel without E2EE/libolm
python scripts/install_extras.py matrix-e2e     # Matrix with end-to-end encryption
python scripts/install_extras.py math-animator  # Manim; also needs system LaTeX/ffmpeg
python scripts/install_extras.py dev            # Test / lint tooling
python scripts/install_extras.py all            # Full + Manim + dev dependencies
```

Stop DeepTutor before module changes. Source supports `module enable/disable`;
wheel environments also support `module install/uninstall`. Upgrading a legacy
`deeptutor-cli` installation requires uninstalling it before installing the new
packages, preserving the same `DEEPTUTOR_HOME`; see the setup guide. Validate
with `python -m pip check`, `deeptutor module list`, and the setup readiness checks.

## Post-Milestone Deep Evaluation Gate (Mandatory)

After completing any **major development phase** (Milestone, multi-round feature sprint, new subsystem rollout, sync/security overhaul, or release candidate) and **before declaring completion or starting the next major phase**, agents MUST execute the repository's post-milestone evaluation gate:

1. **Follow the full rule and skill**:
   - Mandatory rule & 6 red-line vetoes: [../.agents/rules/post-milestone-audit.md](../.agents/rules/post-milestone-audit.md)
   - Execution playbook & 8-dimension rubric: [.agents/skills/deeptutor-milestone-audit/SKILL.md](.agents/skills/deeptutor-milestone-audit/SKILL.md)
2. **Evidence-first, zero-synthetic-lies discipline**:
   - Audit actual production call paths across all 4 tracks (AI/RAG/FSRS authenticity & LLM call fan-out; UX/IA/brand/cold-start friction; security perimeter/sync integrity/multi-platform completeness/code debt; evolution & benchmark truthfulness) — never trust README claims, comments, or synthetic toy/mock benchmarks.
   - Cross-check current external competitors and learning-science evidence to answer user-pain-point value, feature necessity/utility/usability triage, and expansion boundaries.
3. **Six Red-Line Vetoes (`NO-GO` on any hit)**:
   - Any Critical/High security or auth/SSRF/XSS/sandbox flaw (`RL-1`), sync/export data-loss or silent degradation (`RL-2`), silent AI/FSRS/Ollama/FTS5 disconnection or ≥3x hidden LLM call storm (`RL-3`), brand split / cold-start race / broken links / reader overlay collision (`RL-4`), synthetic/mock benchmark masquerade or weakened quality gates (`RL-5`), or heavy platform sprawl bypassing real-user retention gates (`RL-6`).
4. **Deliverable & Release Gate**:
   - Archive the report and P0–P3 remediation plan under `docs/audits/YYYY-MM-DD-<milestone>-audit.md`.
   - Do not advance to the next major phase until all red-line hits and Critical/High issues are remediated and re-verified (`GO`: 0 red-line hits, 0 Critical/High issues, 8-dimension average ≥ 8.0 with no single dimension < 7.0).

## Post-Round Cleanup & Disk Hygiene (Mandatory)

After completing every development round (and after all CI gates, red-team self-audits, and live/desktop verifications pass), **clean up temporary files and disposable build/test debris before handing off**:

1. **Remove disposable caches & ephemeral artifacts created during the round**:
   - Ephemeral test databases, isolated temporary `DEEPTUTOR_DATA_DIR` / `OPEN_DEEPTUTOR_TEST_HOME` / Electron `userData` folders, `tmp-*` logs/scripts, and scratch fixtures outside user data.
   - Disposable build/test caches when no longer needed for active verification: `.pytest_cache/`, `__pycache__/`, `dt-src/web/.next/cache/`, `dt-src/web/dist/node-tests/`, and stale `dt-backup-*` / `dt-restore-*` drill directories.
2. **Never delete**: tracked source files, user runtime data (`data/user/`), installed dependencies needed for ongoing work, or final user-facing acceptance reports/screenshots.
3. **Verify before finishing**: confirm `git status` is clean, zero orphaned background test daemons remain running, and report reclaimed disk space in the round summary.

## Desktop Release Requirement

Starting with the release after v1.7.1, publish the Intel Mac (`macos-x64`)
DMG together with the Apple Silicon (`macos-arm64`) DMG and Windows installer
and portable ZIP for every version. Wait for the Desktop Release workflow,
including `verify-release`, and verify the downloads on the actual GitHub
Release before reporting completion. If any platform fails, fix and rerun it;
do not silently omit Intel Mac or treat a partial desktop release as complete.
See `apps/desktop/README.md` for the build and publication flow.

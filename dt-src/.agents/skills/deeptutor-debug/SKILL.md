---
name: deeptutor-debug
description: Debug DeepTutor regressions across ingestion, API and UI. Use for 跳错页、界面空白、静默失败、升级后恢复失败 or a passing check that opened the wrong object.
---

# Trace a failing learning action

1. Capture the material revision, expected result and the first visible failure. Open the affected account or an isolated copy of its catalog. A 200 response with an error view is a failed scenario.
2. Walk backward from the view to its API response, stored record and original input. Record the first differing field, the owning layer and a counterexample. For upgrade bugs retain both the schema marker and actual columns/indexes.
3. Use [the existing acceptance method](../../../../docs/DeepTutor-审查包/05-开发与验收方法.md) and its [evidence template](../../../../docs/DeepTutor-审查包/templates/验收记录模板.md). Read [CONTEXT](../../../CONTEXT.md) for cross-layer terms.

Run `python .agents/skills/deeptutor-debug/scripts/check_contracts.py` from `dt-src`. The built-in T3 example compares the same rectangle as PDF points and as a declared 0–1000 grid. A supplied `--input trace.json --json` reports the first identity, page or geometry mismatch and exits 1. A trace contains `source: {digest,page_index,total}`, three observed layers `retrieval/api/reader: {digest,physical_page}`, and an optional `box: {shape,space,rect,viewport}`.

- [ ] Bind each result to the resource that actually opened and one business interaction.
- [ ] Record a failing input before fixing it, then replay it through the normal entry.
- [ ] Grade the observed impact. P0/P1 block the affected release; record P2/P3 with an owner and a repeatable check.

Codex owns data boundaries. Gemini verifies visible state. Source anchors include [answer contract](../../../tools/dt_accept_contracts.py) and [reading catalog migrations](../../../deeptutor/reading/catalog_store.py).

---
name: deeptutor-retrieval
description: Evaluate DeepTutor textbook retrieval, Chinese keyword ranking and evidence coverage. Use for 检索漏召回、最终排序退化、页码命中或引用缺证.
---

# Evaluate retrieval at each boundary

Start with the source version, book scope, query, candidate cutoff and final cutoff. Compare the retrieved chunks to the pages cited in the published answer. Missing evidence, a ranking miss and a correct retrieval omitted by the writer need separate findings.

From `dt-src` run `python .agents/skills/deeptutor-retrieval/scripts/rag_eval.py`. The default scores a recorded production BM25 ranking. Add `--live` in the project environment to build the synthetic index and call [LexicalBM25Retriever](../../../deeptutor/services/rag/pipelines/llamaindex/lexical_sidecar.py). The live test uses no API or embedding model.

[Questions and corpus](golden/questions.jsonl) contain 25 original passages, 26 supported queries and seven controls across three books. [Recorded rankings](golden/lexical-baseline.json) are bound to the corpus hash. A fresh CLI install needs just Python to score them. Data are development fixtures. Independent subject review and private textbook holdouts have separate status.

- `--json` returns candidates, top-k, macro recall, physical-page hits and unsupported-query results. Citation precision is unmeasured until a separately captured answer has claim-to-source labels.
- `--predictions file.json` compares an alternative ranking with the reviewed snapshot. Missing or foreign identities produce a data error.
- `--strict` requires every fixture to pass. The reviewed corpus currently passes all 26 supported queries and seven unsupported controls. The regression gate checks both replay and newly recorded rankings against the same reference; any new failing case returns 1.
- `--live --candidate-k 1` should fail the two-page comparison. To investigate a fixed list, remove a known gold passage and rerun the scoring path. These tests exercise different failure modes.
- Record a replacement with `--live --write-snapshot NEW.json` and review changed rows before replacing the tracked baseline.

Codex owns evaluation. Use the [existing metrics](../../../deeptutor/services/rag/eval/metrics.py) and [reasoning checklist](../../../docs-for-dev/REASONING_SAFETY_CHECKLIST.md) for larger, labeled answer runs. Report dense retrieval, reranking and generation coverage individually.

For paired textbook runs, compare the source PDFs, parser artifacts, indexes and visual manifests by digest. Score the one-based verified PDF position and the returned passage. When a table spans pages, open both original pages and check the row supporting each claim.

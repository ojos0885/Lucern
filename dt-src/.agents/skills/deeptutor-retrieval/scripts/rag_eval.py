"""Score a shareable corpus or query the application's lexical retrieval path offline."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import sys

SKILL = Path(__file__).resolve().parents[1]
PROJECT = SKILL.parents[2]
DEFAULT_CASES = SKILL / "golden/questions.jsonl"
BASELINE = SKILL / "golden/lexical-baseline.json"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def dataset(path):
    passages, cases = {}, {}
    for n, line in enumerate(path.read_text("utf8").splitlines(), 1):
        record = json.loads(line)
        kind = record["type"]
        target = {"passage": passages, "case": cases}[kind]
        key = record["id"]
        if key in target or not key or not record["book"]:
            raise ValueError(f"Duplicate or empty identity on line {n}")
        target[key] = record
    for case in cases.values():
        gold = case["gold"]
        if (len(set(gold)) != len(gold) or
                any(passages[item]["book"] != case["book"] for item in gold) or
                {passages[item]["page"] for item in gold} != set(case["pages"])):
            raise ValueError(f"Invalid reference labels for {case['id']}")
    if len(cases) < 30 or sum(not case["gold"] for case in cases.values()) < 5:
        raise ValueError("Need at least 30 labeled cases including five unsupported queries")
    return passages, cases


def live_predictions(passages, cases, candidate_k):
    sys.path.insert(0, str(PROJECT))
    from llama_index.core.schema import TextNode
    from deeptutor.services.rag.pipelines.llamaindex.lexical_sidecar import LEXICAL_QUERY_POLICY, LexicalBM25Retriever
    from deeptutor.services.rag.pipelines.llamaindex.lexical_tokenizer import TOKENIZER_POLICY

    retrievers = {}
    for book in sorted({p["book"] for p in passages.values()}):
        nodes = [TextNode(id_=p["id"], text=p["text"]) for p in passages.values() if p["book"] == book]
        retrievers[book] = LexicalBM25Retriever.from_defaults(nodes=nodes, similarity_top_k=candidate_k)
    rows = {}
    for key, case in cases.items():
        hits = retrievers[case["book"]].retrieve(case["query"])
        rows[key] = [hit.node.node_id for hit in hits]
    return {"policy": TOKENIZER_POLICY + "/" + LEXICAL_QUERY_POLICY, "candidate_k": candidate_k, "rankings": rows}


def score(passages, cases, trace, k):
    ranks = trace["rankings"]
    if set(ranks) != set(cases):
        raise ValueError("Predictions must cover each case exactly once")
    recalls, page_hits, negatives, details = [], [], [], []
    for key, case in cases.items():
        ranking = ranks[key]
        if not isinstance(ranking, list) or len(ranking) != len(set(ranking)):
            raise ValueError(f"Malformed ranking for {key}")
        if any(node not in passages or passages[node]["book"] != case["book"] for node in ranking):
            raise ValueError(f"Unknown or out-of-scope result for {key}")
        top = ranking[:k]
        if case["gold"]:
            recall = len(set(top).intersection(case["gold"])) / len(case["gold"])
            pages = {passages[node]["page"] for node in top}
            page_hits.append(bool(pages.intersection(case["pages"])))
            recalls.append(recall)
            passed = recall == 1
        else:
            passed = not top
            negatives.append(passed)
        details.append({"id": key, "book": case["book"], "gold": case["gold"],
                        "candidates": ranking, "top_k": top, "passed": passed})
    return {"status": "PASS" if all(item["passed"] for item in details) else "FAIL",
            "k": k, "positive": len(recalls), "negative": len(negatives),
            "macro_recall": statistics.mean(recalls), "page_hit_rate": statistics.mean(page_hits),
            "unsupported_empty_rate": statistics.mean(negatives),
            "citation_precision": None, "citation_reason": "No generated answers in this fixture",
            "details": details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--candidate-k", type=int, default=5)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true", help="Run installed project BM25 on the synthetic corpus")
    mode.add_argument("--predictions", type=Path, help="Score an independently recorded ranking")
    parser.add_argument("--write-snapshot", type=Path, help="Save a passing live ranking")
    parser.add_argument("--strict", action="store_true", help="Require every case to meet its target, including documented lexical false positives")
    parser.add_argument("--json", action="store_true", help="Print metrics and per-case evidence")
    args = parser.parse_args()
    if min(args.k, args.candidate_k) < 1 or args.write_snapshot and not args.live:
        parser.error("Positive cutoffs required; recording requires --live")
    try:
        passages, cases = dataset(args.cases)
        fingerprint = digest(args.cases)
        if args.live:
            trace = live_predictions(passages, cases, args.candidate_k)
            trace.update(schema=1, dataset_sha256=fingerprint)
        else:
            trace = json.loads((args.predictions or BASELINE).read_text("utf8"))
            if trace["schema"] != 1 or trace["dataset_sha256"] != fingerprint:
                raise ValueError("Ranking and dataset revisions differ")
        result = score(passages, cases, trace, args.k)
        result.update(dataset_sha256=fingerprint, policy=trace["policy"], candidate_k=trace["candidate_k"],
                      mode="live_lexical" if args.live else "recorded_ranking")
        current_gaps = {row["id"] for row in result["details"] if not row["passed"]}
        if args.write_snapshot and args.write_snapshot.exists():
            raise ValueError("Choose a new snapshot path and review its diff")
        baseline = json.loads(BASELINE.read_text("utf8"))
        if baseline["dataset_sha256"] != fingerprint:
            raise ValueError("No reviewed reference for this dataset revision")
        expected = score(passages, cases, baseline, args.k)
        allowed = {row["id"] for row in expected["details"] if not row["passed"]}
        result["quality_status"] = result["status"]
        result["known_gaps"] = sorted(current_gaps & allowed)
        result["regressions"] = sorted(current_gaps - allowed)
        if not args.strict:
            result["status"] = "FAIL" if result["regressions"] else "PASS"
        if args.write_snapshot and result["status"] == "PASS":
            args.write_snapshot.write_text(json.dumps(trace, ensure_ascii=False, indent=2) + "\n", "utf8")
    except (OSError, ValueError, KeyError, TypeError, ImportError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False))
        return 2
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"{result['status']}  {result['mode']}  positive={result['positive']} negative={result['negative']}")
        for metric in ("macro_recall", "page_hit_rate", "unsupported_empty_rate"):
            print(f"{metric:24} {result[metric]:.3f}")
        for row in result["details"]:
            if not row["passed"]:
                print(f"  {row['id']}: expected {row['gold']} got {row['top_k']}")
        print(f"Quality: {result['quality_status']}; known gaps: {result['known_gaps']}; regressions: {result['regressions']}")
        print("Generated citation precision: N/A")
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

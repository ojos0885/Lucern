"""Locate the first inconsistent boundary in a captured PDF citation trace."""
import argparse
import json
import math
from pathlib import Path
import sys

PROJECT = Path(__file__).resolve().parents[4]


def first_mismatch(trace):
    source = trace["source"]
    if not isinstance(source["digest"], str) or not source["digest"]:
        return "source.identity"
    index, total = source["page_index"], source["total"]
    if type(index) is not int or type(total) is not int or not 0 <= index < total:
        return "source.page_index"
    for layer in ("retrieval", "api", "reader"):
        result = trace[layer]
        if result["digest"] != source["digest"]:
            return f"{layer}.identity"
        if type(result["physical_page"]) is not int or result["physical_page"] != index + 1:
            return f"{layer}.physical_page"
    if "box" not in trace:
        return None
    box = trace["box"]
    bounds, rect = box["viewport"], box["rect"]
    if len(bounds) != 2 or len(rect) != 4 or any(
        type(v) not in (float, int) or not math.isfinite(v) for v in [*bounds, *rect]
    ) or min(bounds) <= 0:
        return "box.geometry"
    x0, y0, x1, y1 = rect
    if box["shape"] == "xywh":
        x1, y1 = x0 + x1, y0 + y1
    elif box["shape"] != "xyxy":
        return "box.shape"
    if box["space"] == "normalised":
        width, height = 1000, 1000
    elif box["space"] == "page":
        width, height = bounds
    else:
        return "box.space"
    # Contract for source records: unambiguous bounds before the renderer's tolerance and cropping.
    if not (0 <= x0 < x1 <= width and 0 <= y0 < y1 <= height):
        return "box.bounds"
    return None


def reference_trace():
    source = {"digest": "synthetic-pdf-A", "page_index": 22, "total": 706}
    observed = {"digest": source["digest"], "physical_page": 23}
    return {"source": source, **{layer: dict(observed) for layer in ("retrieval", "api", "reader")}}


def examples():
    from dt_accept_contracts import fixed_check
    trace = reference_trace()
    tests = []
    for layer in ("retrieval", "api", "reader"):
        changed = reference_trace()
        changed[layer]["physical_page"] = 10
        tests.append((layer, first_mismatch(changed), f"{layer}.physical_page"))
    tests.append(("matching trace", first_mismatch(trace), None))
    rect = {"shape": "xyxy", "space": "page", "rect": [217, 171, 697, 227], "viewport": [612, 792]}
    for name, box, expected in [
        ("T3 as page points", rect, "box.bounds"),
        ("T3 as declared MinerU grid", {**rect, "space": "normalised"}, None),
        ("missing source units", {**rect, "space": "unknown"}, "box.space"),
        ("XYWH on rotated viewport", {**rect, "rect": [10, 30, 20, 35], "shape": "xywh", "viewport": [792, 612]}, None),
        ("grid overflow", {**rect, "rect": [600, 300, 1800, 500], "space": "normalised"}, "box.bounds")]:
        tests.append((name, first_mismatch({**trace, "box": box}), expected))
    fixture = {"gold": {"fixed_answer_spec": {"value": {"accepted": ["1"]}}},
               "source": {"physical_page": 23, "printed_page": 10}}
    for basis, number, expected in [("pdf", 23, "PASS"), ("printed", 10, "PASS"), ("pdf", 10, "FAIL")]:
        answer = json.dumps({"page": {"basis": basis, "number": number}, "answers": {"value": "1"}})
        outcome = fixed_check(fixture, "Final answer: " + answer)
        tests.append((f"published {basis} {number}", outcome["status"], expected))
    return [{"case": name, "observed": value, "expected": expected, "passed": value == expected}
            for name, value, expected in tests]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="A captured trace with source/retrieval/api/reader and optional box")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(PROJECT / "tools"))
    try:
        if args.input:
            finding = first_mismatch(json.loads(args.input.read_text("utf8")))
            report = {"status": "FAIL" if finding else "PASS", "first_mismatch": finding}
        else:
            rows = examples()
            report = {"status": "PASS" if all(row["passed"] for row in rows) else "FAIL", "rows": rows}
    except (ValueError, TypeError, KeyError, ImportError, OSError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False) if args.json or args.input
          else f"{report['status']}  {len(report['rows'])} trace checks")
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

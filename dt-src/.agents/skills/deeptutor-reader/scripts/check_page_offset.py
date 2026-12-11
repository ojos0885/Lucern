"""Replay page data through the same TypeScript projection used by citation cards."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

PROJECT = Path(__file__).resolve().parents[4]
DIGEST = "3ba31abebcc7422c9282fc40a8d6292f"
PROBE = """
import fs from 'node:fs';
import { pathToFileURL } from 'node:url';
const { toCitations } = await import(pathToFileURL(process.argv[1]).href);
const batches = JSON.parse(fs.readFileSync(0, 'utf8'));
const results = batches.map(sources => {
  const cards = toCitations([{type: 'sources', metadata: {sources}}]);
  return cards.map(({readerPage, page, printedPage}) => [readerPage, page, printedPage]);
});
console.log(JSON.stringify(results));
"""


def fixture(name, sources, expected, *, total=100):
    return {"id": name, "total": total, "sources": [
        {"source_digest": DIGEST, **source} for source in sources], "expected": expected}


CASES = [
    fixture("zero-based first page", [{"page_index": 0}], [[1, 1, None]]),
    fixture("explicit printed label", [{"page_index": 56, "page": "37", "page_label": "37"}], [[57, 37, None]]),
    fixture("unlabelled different book", [{"page_index": 69, "kb_name": "代数"}], [[70, 70, None]]),
    fixture("legacy Strang only", [{"page_index": 69, "kb_name": "MIT微积分-Strang"}], [[70, 70, 57]]),
    fixture("front matter", [{"page_index": 1, "page_label": "ii", "kb_name": "MIT微积分-Strang"}], [[2, 2, None]]),
    fixture("same label on different physical pages", [{"page_index": 0, "page": 1}, {"page_index": 8, "page": 1}],
            [[1, 1, None], [9, 1, None]]),
    fixture("invalid negative page index", [{"page_index": -1}], []),
    fixture("zero physical page", [{"page": 0}], []),
    fixture("outside document", [{"page_index": 100}], [], total=100),
]


def inspect(cases, project=PROJECT):
    if not isinstance(cases, list) or not cases:
        raise ValueError("Provide at least one labeled page trace")
    node = os.environ.get("NODE_BINARY", "node")
    results = []
    # Call the production module once; preserve event grouping for duplicate-label cases.
    completed = subprocess.run([node, "--experimental-strip-types", "--input-type=module", "-e", PROBE,
                                str(project / "web/lib/citation-sources.ts")],
                               input=json.dumps([item["sources"] for item in cases]), text=True, encoding="utf8",
                               capture_output=True, timeout=12, check=True)
    batches = json.loads(completed.stdout)
    for case, cards in zip(cases, batches, strict=True):
        total = case["total"]
        if type(total) is not int or total < 1:
            raise ValueError("Missing positive PDF page count")
        # The card projects identity before loading a PDF. Check its bounds against the actual document.
        legal = [card for card in cards if 1 <= card[0] <= total]
        results.append({"id": case["id"], "projected": cards, "within_document": legal,
                        "expected": case["expected"], "passed": legal == case["expected"]})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="JSON array of id, sources, total, expected")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        rows = inspect(json.loads(args.input.read_text("utf8")) if args.input else CASES)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
        print(json.dumps({"status": "ERROR", "reason": str(exc)}, ensure_ascii=False))
        return 2
    passed = all(row["passed"] for row in rows)
    print(json.dumps({"status": "PASS" if passed else "FAIL", "rows": rows}, ensure_ascii=False)
          if args.json else f"{sum(row['passed'] for row in rows)}/{len(rows)} page traces passed")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

"""Generate the deterministic V09 transcript used by the API and renderer benchmarks."""

import argparse
import json
from pathlib import Path


def make_fixture(count: int = 20_000) -> dict:
    if not 1 <= count <= 20_000:
        raise ValueError("Choose between 1 and 20,000 captions")
    return {
        "material_id": "0606000000000001",
        "revision": 1,
        "unit_count": count,
        "truncated": False,
        "segments": [
            {
                "locator": i,
                "text": f"Practice cue {i:05d} — "
                + ("rare-needle" if i % 1000 == 0 else "time series"),
                "title": f"Cue {i}",
                "source_href": f"#t={2 * i}",
            }
            for i in range(1, count + 1)
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--count", type=int, default=20_000)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(make_fixture(args.count), ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    print(f"Wrote {args.count} captions to {args.output}")

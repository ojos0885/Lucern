import json
from pathlib import Path
import subprocess
import sys


def test_missing_second_page_in_recorded_rankings_fails_scoring(tmp_path):
    skill = Path(__file__).resolve().parents[3] / ".agents/skills/deeptutor-retrieval"
    trace = json.loads((skill / "golden/lexical-baseline.json").read_text(encoding="utf-8"))
    trace["rankings"]["q-multi"] = []
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(trace), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, str(skill / "scripts/rag_eval.py"), "--predictions", str(path), "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 1
    assert "q-multi" in json.loads(run.stdout)["regressions"]

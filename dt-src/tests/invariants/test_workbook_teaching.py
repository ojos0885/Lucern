"""The same pre-question must work in the preview, offline reader and coach."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("locale", ["zh", "en"])
@pytest.mark.parametrize("pack", ["stem_math", "humanities_reading", "exam_cert"])
def test_previews_invite_a_prediction_without_claiming_historical_evidence(pack, locale):
    from deeptutor.services.practice.sample_packs import SAMPLE_PACK_SPECS

    path = ROOT / "web/lib/sample-workbooks.json"
    row = json.loads(path.read_text(encoding="utf-8"))[pack][locale]
    lead = " ".join([row["heading"], *row["paragraphs"]])
    assert row["highlight"] == SAMPLE_PACK_SPECS[pack][f"starter_highlight_{locale}"][0]
    assert lead.count(row["highlight"]) == 1
    assert ("？" if locale == "zh" else "?") in lead
    assert not any(
        marker in lead
        for marker in ("Harvard", "哈佛", "1949", "1962", "1978", "真实统计", "The data are real")
    )
    spoilers = {
        "stem_math": ["under 10%", "不到 10%", "9.0%", "mostly false alarms"],
        "humanities_reading": ["did not fall", "丝毫没有下降", "不变", "no effect"],
        "exam_cert": ["1,788", "149 元", "$149", "反超", "震惊华尔街"],
    }
    assert not any(value in lead.lower() for value in spoilers[pack])
    pages = ROOT / f"deeptutor/services/practice/assets/{pack}-{locale}.pages.json"
    units = json.loads(pages.read_text(encoding="utf-8"))["units"]
    assert len(units) == 3
    assert "".join(row["highlight"].split()) in "".join(units[0].split())
    if pack == "stem_math":
        assert "999" in units[1] and "99" in units[1] and "1,098" in units[1]
    if pack == "exam_cert":
        assert "1,788" in units[1]
    if pack == "humanities_reading":
        assert ("救援" if locale == "zh" else "rescue") in lead.lower()
        assert "0.89" in lead

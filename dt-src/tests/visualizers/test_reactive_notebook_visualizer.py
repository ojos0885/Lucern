from __future__ import annotations

import json

from deeptutor.visualizers.builtin import core_visualizers


def _get_plugin():
    for plugin in core_visualizers():
        if plugin.manifest.id == "reactive_notebook":
            return plugin
    raise AssertionError("reactive_notebook plugin not registered")


def test_reactive_notebook_validator_accepts_valid_dag_and_series():
    plugin = _get_plugin()
    payload = {
        "title": "大数定律与标准误",
        "controls": [
            {"name": "sigma", "label": "总体标准差", "min": 1, "max": 20, "step": 1, "initial": 10},
            {"name": "n", "label": "样本量", "min": 10, "max": 400, "step": 10, "initial": 100},
        ],
        "cells": [
            {
                "id": "c1",
                "title": "标准误 SE",
                "code": "se = sigma / sqrt(n)",
                "outputVar": "se",
                "expr": "sigma / sqrt(n)",
            },
            {
                "id": "c2",
                "title": "95% 置信半宽",
                "code": "margin = 1.96 * se",
                "outputVar": "margin",
                "expr": "1.96 * se",
                "series": {
                    "varName": "x",
                    "xMin": 10,
                    "xMax": 400,
                    "steps": 24,
                    "expr": "1.96 * sigma / sqrt(x)",
                    "label": "CI half-width vs n",
                },
            },
        ],
    }
    ok, parsed, err = plugin.validator(json.dumps(payload))
    assert ok is True, err
    assert len(parsed["cells"]) == 2
    assert parsed["cells"][1]["series"]["steps"] == 24


def test_reactive_notebook_validator_rejects_cycles_and_unsafe_code():
    plugin = _get_plugin()
    cyclic = {
        "controls": [{"name": "a", "label": "a", "min": 1, "max": 5, "step": 1, "initial": 2}],
        "cells": [
            {"id": "c1", "title": "A", "outputVar": "u", "expr": "v + a"},
            {"id": "c2", "title": "B", "outputVar": "v", "expr": "u + 1"},
        ],
    }
    ok, _, err = plugin.validator(json.dumps(cyclic))
    assert ok is False
    assert "cycle" in err.lower()

    unsafe = {
        "controls": [{"name": "a", "label": "a", "min": 1, "max": 5, "step": 1, "initial": 2}],
        "cells": [{"id": "c1", "title": "Bad", "outputVar": "u", "expr": "__import__('os').system('echo 1')"}],
    }
    ok2, _, _ = plugin.validator(json.dumps(unsafe))
    assert ok2 is False

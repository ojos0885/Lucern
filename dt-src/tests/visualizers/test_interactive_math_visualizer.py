"""Unit tests for the declarative Mafs-inspired Interactive Math Lab visualizer."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from deeptutor.core.context import UnifiedContext
from deeptutor.visualizers.protocol import VISUALIZATION_RESULT_KEY
from deeptutor.visualizers.registry import VisualizerRegistry
from deeptutor.visualizers.store import VisualizerStore
from deeptutor.visualizers.tool import SubmitVisualizationTool


class TestInteractiveMathVisualizer(unittest.TestCase):
    def test_validates_safe_math_payload_and_rejects_unsafe_ast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            reg = VisualizerRegistry(
                store=VisualizerStore(
                    root=root / "vis",
                    state_file=root / "settings" / "vis.json",
                )
            )
            plugin = reg.get("interactive_math")
            self.assertIsNotNone(plugin)
            assert plugin is not None

            # Reject code injection / attribute access / undeclared symbols
            ok_bad, _, err_bad = plugin.validate_payload(
                json.dumps(
                    {
                        "view": {"x_min": -5, "x_max": 5, "y_min": -5, "y_max": 5},
                        "functions": [{"expr": "__import__('os').system('echo hi')"}],
                    }
                )
            )
            self.assertFalse(ok_bad)
            self.assertTrue("disallowed" in err_bad or "undeclared" in err_bad)

            # Accept rich calculus + linear-algebra payload with implicit multiplication
            valid_payload = json.dumps(
                {
                    "view": {"x_min": -4, "x_max": 4, "y_min": -3, "y_max": 4},
                    "params": [
                        {"name": "a", "label": "曲率 a", "min": -2, "max": 2, "step": 0.1, "initial": 0.5}
                    ],
                    "functions": [
                        {"expr": "a * x^2 - 1", "label": "f(x) = ax² - 1", "color": "cobalt"}
                    ],
                    "tangent": {"enabled": True, "func_index": 0, "initial_x": 1.2},
                    "integral": {"enabled": True, "func_index": 0, "from": -1, "to": 2},
                    "vectors": [{"x": "1", "y": "2a", "label": "梯度方向", "color": "amber"}],
                }
            )
            ok, data, err = plugin.validate_payload(valid_payload)
            self.assertTrue(ok, err)
            self.assertEqual(data["functions"][0]["color"], "cobalt")
            self.assertTrue(data["tangent"]["enabled"])
            self.assertTrue(data["integral"]["enabled"])

            # Verify full SubmitVisualizationTool envelope generation
            ctx = UnifiedContext(user_message="Visualize parabola tangent and area")
            tool = SubmitVisualizationTool()
            res = asyncio.run(
                tool.execute(
                    _visualize_context=ctx,
                    _visualizer_registry=reg,
                    _requested_visualizer="interactive_math",
                    visualizer="interactive_math",
                    payload=valid_payload,
                    title="二次函数切线与定积分实验室",
                    description="拖动控制点观察导数斜率变化。",
                )
            )
            self.assertTrue(res.success)
            env = ctx.metadata[VISUALIZATION_RESULT_KEY]
            self.assertEqual(env["renderer"]["native_renderer"], "interactive_math")
            self.assertEqual(env["payload"]["format"], "application/vnd.deeptutor.mathlab+json")


if __name__ == "__main__":
    unittest.main()

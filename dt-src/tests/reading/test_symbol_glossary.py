"""Unit tests for ScholarPhi-inspired cross-page symbol & term glossary."""

from __future__ import annotations

from pathlib import Path
import unittest

from deeptutor.reading.models import UnitReference
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.symbol_glossary import (
    extract_symbol_glossary_from_units,
    get_symbol_glossary,
    normalize_math_symbol,
)
from deeptutor.services.storage.sqlite_conn import temporary_sqlite_directory


class SymbolGlossaryTests(unittest.TestCase):
    def test_normalize_math_symbol_converts_latex_and_wrappers(self) -> None:
        latex, plain = normalize_math_symbol(r"$\mathbf{\alpha}_t = 0.01$")
        self.assertEqual(latex, r"\mathbf{\alpha}_t")
        self.assertEqual(plain, "α_t")

        latex2, plain2 = normalize_math_symbol(r"\(\mathcal{L}(\theta)\)")
        self.assertEqual(latex2, r"\mathcal{L}(\theta)")
        self.assertEqual(plain2, "L(θ)")

    def test_extracts_chinese_and_english_symbols_terms_and_cross_page_occurrences(self) -> None:
        units = [
            (
                1,
                "第 1 章 注意力机制导论\n"
                "在缩放点积注意力中，其中 $d_k$ 表示键向量的特征维度，$\\alpha_{ij}$ 定义为归一化注意力权重。\n"
                "定义 1.1（自注意力）：自注意力是将同一序列在不同位置的特征进行关联聚合的机制。",
            ),
            (
                2,
                "In optimization, where $\\eta$ denotes the learning rate step size and "
                "**Cross-Entropy Loss** is defined as the negative log-likelihood of the target class.",
            ),
            (
                5,
                "在第 5 页推导梯度缩放时，我们再次除以 $\\sqrt{d_k}$ 并更新权重 $\\alpha_{ij}$ 与步长 $\\eta$。",
            ),
        ]

        entries = extract_symbol_glossary_from_units(units, unit_kind="page")
        by_plain = {item["plain_symbol"]: item for item in entries}

        self.assertIn("d_k", by_plain)
        self.assertEqual(by_plain["d_k"]["first_locator"], 1)
        self.assertIn("键向量的特征维度", by_plain["d_k"]["definition"])
        self.assertEqual(by_plain["d_k"]["occurrences"], [1, 5])

        self.assertIn("α_ij", by_plain)
        self.assertEqual(by_plain["α_ij"]["occurrences"], [1, 5])

        self.assertIn("η", by_plain)
        self.assertEqual(by_plain["η"]["first_locator"], 2)
        self.assertIn("learning rate step size", by_plain["η"]["definition"])
        self.assertEqual(by_plain["η"]["occurrences"], [2, 5])

        self.assertIn("自注意力", by_plain)
        self.assertEqual(by_plain["自注意力"]["kind"], "term")
        self.assertEqual(by_plain["自注意力"]["first_locator"], 1)

        self.assertIn("Cross-Entropy Loss", by_plain)
        self.assertEqual(by_plain["Cross-Entropy Loss"]["kind"], "term")

    def test_store_caching_and_rebuild(self) -> None:
        with temporary_sqlite_directory() as tmp:
            store = ReadingStore(Path(tmp))
            manifest = store.ingest_units(
                "abcdef0123456789",
                filename="attention_notes.md",
                units=[
                    "设 $\\lambda$ 表示正则化系数，用于约束参数范数。",
                    "第二页计算损失项 $\\lambda \\|w\\|_2^2$。",
                ],
                unit="page",
                title="Attention Notes",
                extractor="markdown",
                render_mode="text",
                unit_refs=[
                    UnitReference(locator=1, title="Page 1", source_href="#p1"),
                    UnitReference(locator=2, title="Page 2", source_href="#p2"),
                ],
            )
            result = get_symbol_glossary(store, manifest.material_id)
            self.assertEqual(result["symbol_count"], 1)
            self.assertEqual(result["entries"][0]["plain_symbol"], "λ")
            self.assertEqual(result["entries"][0]["occurrences"], [1, 2])

            # Second call hits revision-keyed JSON cache cleanly
            cached = get_symbol_glossary(store, manifest.material_id)
            self.assertEqual(cached["updated_at"], result["updated_at"])


if __name__ == "__main__":
    unittest.main()

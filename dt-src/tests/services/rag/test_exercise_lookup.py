"""Synthetic numbered-exercise parsing, source scope and retrieval regressions."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deeptutor.services import pdf_backend
from deeptutor.services.rag.pipelines.native.exercise_lookup import (
    _source_hash,
    _text_layer_exercises,
    collect_exercises,
    lookup_exercises,
    requested_exercises,
)
from tests._pdf_fixtures import PdfFixture


def text(s, page=1, **kwargs):
    return {"type": "text", "text": s, "original_page": page, **kwargs}


class ExerciseLookupTests(unittest.TestCase):
    def test_number_styles_create_one_complete_exercise_per_question(self):
        cases = [
            ("第二章 测量", "习题", ["2-13 求数值", "2-14 下一题"], [(2, 13), (2, 14)]),
            ("第二章 测量", "习题", ["13. 求数值\n14. 下一题"], [(2, 13), (2, 14)]),
            ("第一章 Calculus", "1.1 EXERCISES", ["1 Find x", "2 Find y"], [(1, 1), (1, 2)]),
        ]
        for chapter, heading, items, expected in cases:
            with self.subTest(items=items):
                found = collect_exercises(
                    [text(chapter), text(heading), *(text(item, page=7) for item in items)]
                )
                self.assertEqual([(item.chapter, item.number) for item in found], expected)
                for item in found:
                    self.assertTrue("\n".join(item.parts).strip())
                    self.assertEqual(item.pages, {7})

    def test_spaced_body_number_does_not_open_a_duplicate_or_unknown_chapter(self):
        found = collect_exercises(
            [
                text("第一章 Calculus"),
                text("1.1 EXERCISES"),
                text("1 Find x", page=7),
                text("1 (continued explanation)", page=8),
                text("2 Find y", page=8),
            ]
        )
        self.assertEqual([(item.chapter, item.number) for item in found], [(1, 1), (1, 2)])
        self.assertEqual(found[0].parts, ["1 Find x", "1 (continued explanation)"])
        self.assertEqual(found[0].pages, {7, 8})
        self.assertEqual(collect_exercises([text("Exercises"), text("1 Find x")]), [])
        self.assertEqual(collect_exercises([text("第一章 Calculus"), text("1 Find x")]), [])

    def test_number_intent_and_exclusions(self):
        self.assertEqual(requested_exercises("2-13 2－14")[0], [(2, 13), (2, 14)])
        self.assertEqual(requested_exercises("帮我找第二章第13题")[0], [(2, 13)])
        self.assertEqual(requested_exercises("习题 9.1")[0], [(9, 1)])
        self.assertEqual(requested_exercises("帮我找2-13")[0], [(2, 13)])
        self.assertEqual(requested_exercises("习题2-13至2-15")[0], [(2, 13), (2, 14), (2, 15)])
        for query in [
            "解释公式2-13",
            "图2-13是什么意思",
            "第2.13节讲什么",
            "计算 2-3",
            "重力加速度9.8",
            "解释随机误差",
        ]:
            self.assertEqual(requested_exercises(query)[0], [], query)

    def test_join_cross_page_table_and_stop_at_next_problem(self):
        blocks = [
            text("第二章 测量"),
            text("习题"),
            text("2-14 测得值如下："),
            {"type": "equation", "text": "甲 = 20", "original_page": 1},
            text("56", type="page_number"),
            {"type": "header", "text": "第二章 测量", "original_page": 2},
            {"type": "table", "table_body": "<table>乙 = 25</table>", "original_page": 2},
            text("试求测量结果。", 2),
            text("2-15 下一题", 2),
        ]
        found = collect_exercises(blocks)
        self.assertEqual(len(found), 2)
        self.assertEqual(found[0].pages, {1, 2})
        self.assertEqual(len(found[0].parts), 4)
        self.assertNotIn("56", "\n".join(found[0].parts))

    def test_chapter_only_numbers_multiple_questions_and_footer(self):
        found = collect_exercises(
            [
                text("目录\n第二章 解析函数……13"),
                text("第二章 解析函数"),
                text("习题"),
                text("13. 第一题\n14. 第二题"),
                {"type": "header", "text": "习题"},
                text("续文"),
                text("第三章 复变积分"),
                text("13. 不属于习题"),
            ]
        )
        self.assertEqual([(x.chapter, x.number) for x in found], [(2, 13), (2, 14)])
        self.assertIn("续文", found[1].parts)

    def test_figure_equation_and_section_numbers_are_not_questions(self):
        found = collect_exercises(
            [
                text("第二章 测量"),
                text("2.13 正文小节", text_level=2),
                text("图2-13"),
                text("习题"),
                text("2-13 求数值"),
                text("图2-14"),
                {"type": "equation", "text": "公式2-16"},
                text("50.82, 50.83;"),
                text("2-14 下一题"),
            ]
        )
        self.assertEqual([(x.chapter, x.number) for x in found], [(2, 13), (2, 14)])
        self.assertIn("公式2-16", found[0].parts)
        self.assertIn("50.82, 50.83;", found[0].parts)

    def test_problem_types_and_images_are_preserved(self):
        found = collect_exercises(
            [
                text("第二章 磁场"),
                text("思 考 题"),
                text("2-13 电子"),
                {"type": "image", "image_caption": ["思考题2-13"], "original_page": 2},
                text("续文"),
                text("习 题"),
                text("2-13 球面"),
            ]
        )
        self.assertEqual([x.kind for x in found], ["思考题", "习题"])
        self.assertTrue(found[0].images)
        self.assertFalse(found[1].images)

    def test_missing_chapter_title_and_body_cross_reference(self):
        found = collect_exercises(
            [
                text("第一章 绪论"),
                text("习题"),
                text("1.1 第一题"),
                text("第二章 磁场", text_level=2),
                text("第一章4.6节已证明，当条件满足时成立。"),
                text("习题"),
                text("2-13 球面"),
                text("9.1 线性化", text_level=2),
                text("习题"),
                text("9.1 扰动"),
            ]
        )
        self.assertEqual([(x.chapter, x.number) for x in found], [(1, 1), (2, 13), (9, 1)])

    def test_missing_next_label_does_not_merge_distinct_question(self):
        found = collect_exercises(
            [
                text("第二章 磁场"),
                text("习题"),
                text("2-18 本题内容"),
                text("习题2-19"),
                text("另一道题的残缺后半段"),
                text("2-20 下一题"),
            ]
        )
        self.assertEqual(found[0].parts, ["2-18 本题内容"])

    def test_cache_scope_incomplete_parse_and_missing_items(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            kb = root / "knowledge_bases" / "one"
            raw = kb / "raw"
            raw.mkdir(parents=True)
            source = raw / "book.pdf"
            source.write_bytes(b"fake pdf for hash")
            st = source.stat()
            digest = _source_hash(str(source), st.st_mtime_ns, st.st_size)
            cache = root / "parse_cache"
            folder = cache / digest[:2] / digest / "sig"
            folder.mkdir(parents=True)
            (folder / "full_content_list.json").write_text(
                json.dumps(
                    [
                        text("第二章 磁场"),
                        text("思考题"),
                        text("2-13 电子"),
                        text("习题"),
                        text("2-13 球面"),
                    ]
                )
            )
            self.assertIsNone(lookup_exercises("习题2-13", kb, cache))
            (folder / "manifest.json").write_text(json.dumps({"source_hash": digest}))
            result = lookup_exercises("2-13", kb, cache)
            self.assertEqual(result["exercise_status"][0]["status"], "ambiguous")
            self.assertEqual(len(result["sources"]), 2)
            result = lookup_exercises("习题2-13 2-14", kb, cache)
            self.assertEqual(
                [x["status"] for x in result["exercise_status"]], ["found", "not_found"]
            )
            self.assertIn("球面", result["content"])
            self.assertNotIn("电子", result["content"])
            other = root / "knowledge_bases" / "two"
            (other / "raw").mkdir(parents=True)
            self.assertIsNone(lookup_exercises("习题2-13", other, cache))
            self.assertIsNone(lookup_exercises("图2-13", kb, cache))


class EmbeddedExerciseFallbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.kb = self.root / "knowledge_bases" / "selected"
        self.raw = self.kb / "raw"
        self.raw.mkdir(parents=True)
        self.cache = self.root / "parse_cache"
        _text_layer_exercises.cache_clear()

    def pdf(self, name="book.pdf", pages=None):
        path = self.raw / name
        with PdfFixture() as doc:
            for lines in pages or [[]]:
                page = doc.add_page(width=612, height=792)
                for x, y, value in lines:
                    page.text((x, y), value, fontsize=10)
            doc.save(path)
        return path

    def completed_parse(self, source, blocks):
        stat = source.stat()
        digest = _source_hash(str(source), stat.st_mtime_ns, stat.st_size)
        folder = self.cache / digest[:2] / digest / "ready"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "manifest.json").write_text(json.dumps({"source_hash": digest}))
        (folder / "full_content_list.json").write_text(json.dumps(blocks))

    def lookup(self, query="4.1 Exercises problem 15"):
        return lookup_exercises(query, self.kb, self.cache)

    def test_explicit_section_problem_and_section_only_queries(self):
        for query in ("4.1 Exercises problem 15 find dz/dx", "§4.1 第15题", "第4.1节第15题", "section 4.1 problem 15", "4.1#15"):
            with self.subTest(query=query):
                self.assertEqual(requested_exercises(query), ([(4, 15)], "习题"))
        self.assertEqual(requested_exercises("4.1 exercises 15 through 17")[0], [(4, 15), (4, 16), (4, 17)])
        for query in ("介绍§4.1", "4.1 EXERCISES read-through questions", "解释第4.1节第15页"):
            self.assertEqual(requested_exercises(query)[0], [], query)
        self.assertEqual(requested_exercises("§4.1 思考题第15题"), ([(4, 15)], "思考题"))
        self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n15 an exercise, not a thinking question")]])
        thinking = self.lookup("§4.1 思考题第15题")
        self.assertEqual(thinking["sources"], [])
        self.assertEqual(thinking["exercise_status"][0]["status"], "not_found")
        result = self.lookup("4.1 problems 1 through 99")
        self.assertEqual(result["sources"], [])
        self.assertIn("分批", result["content"])

    def test_partial_parse_fills_only_missing_item_from_multicolumn_pdf(self):
        source = self.pdf(pages=[
            [(230, 530, "4.1\nEXERCISES"), (50, 580, "1 first exercise")],
            [(250, 40, "4.1\nThe Chain Rule\n209"), (50, 110, "In 11-16 write down dz/dx."),
             (50, 140, "11 left eleven"), (50, 160, "13 left thirteen"), (50, 180, "15 z = x^2 sin x"),
             (180, 140, "12 right twelve"), (180, 160, "14 right fourteen"), (180, 180, "16 right sixteen")],
        ])
        self.completed_parse(source, [text("4.1 EXERCISES"), text("14 parsed fourteen", page=2), text("16 parsed sixteen", page=2)])
        result = self.lookup()
        self.assertEqual(result["exercise_status"], [{"question": "4.1#15", "status": "found", "matches": 1}])
        hit = result["sources"][0]
        self.assertEqual((hit["page"], hit["page_basis"], hit["section"], hit["source_basis"]), ("2", "pdf", "4.1", "pdf_text_layer"))
        self.assertIn("In 11-16 write down dz/dx.", hit["content"])
        self.assertIn("15 z = x^2 sin x", hit["content"])
        self.assertNotIn("right twelve", result["content"])
        self.assertNotIn("right fourteen", result["content"])
        for number, expected in ((12, "right twelve"), (13, "left thirteen")):
            self.assertIn(expected, self.lookup(f"§4.1 第{number}题")["content"])
        with patch("deeptutor.services.rag.pipelines.native.exercise_lookup._text_layer_exercises", side_effect=AssertionError("Existing parse hit must be retained")):
            parsed = self.lookup("§4.1 第14题")
        self.assertEqual(parsed["sources"][0]["source_basis"], "parsed_blocks")

    def test_same_number_in_other_section_is_not_a_substitute(self):
        source = self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n14 only adjacent item")], [(50, 60, "4.2\nEXERCISES\n15 other section problem")]])
        self.completed_parse(source, [text("4.2 EXERCISES"), text("15 other section problem", page=2)])
        missing = self.lookup()
        self.assertEqual(missing["exercise_status"][0]["status"], "not_found")
        self.assertEqual(missing["sources"], [])
        self.assertIn("不证明原书没有", missing["content"])
        self.assertNotIn("教材中没有编号", missing["content"])
        found = self.lookup("§4.2 第15题")
        self.assertEqual(found["sources"][0]["section"], "4.2")

    def test_distinct_sections_in_one_request_preserve_both_locations(self):
        self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n15 first section")], [(50, 60, "4.2\nEXERCISES\n15 second section")]])
        result = self.lookup("§4.1 第15题；§4.2 第15题")
        self.assertEqual([row["question"] for row in result["exercise_status"]], ["4.1#15", "4.2#15"])
        self.assertEqual([row["page"] for row in result["sources"]], ["1", "2"])
        ambiguous = self.lookup("习题4-15")
        self.assertEqual(ambiguous["exercise_status"][0]["status"], "ambiguous")

    def test_same_kb_multiple_books_are_ambiguous_and_sibling_is_not_read(self):
        self.pdf("one.pdf", [[(50, 60, "4.1\nEXERCISES\n15 first book")]])
        self.pdf("two.pdf", [[(50, 60, "4.1\nEXERCISES\n15 second book")]])
        sibling = self.kb.parent / "unselected" / "raw"
        sibling.mkdir(parents=True)
        (sibling / "private.pdf").write_bytes(b"not an authorized source")
        with patch.object(pdf_backend, "open_pdf", wraps=pdf_backend.open_pdf) as opened:
            result = self.lookup()
        self.assertEqual(result["exercise_status"][0]["status"], "ambiguous")
        self.assertEqual(result["exercise_status"][0]["matches"], 2)
        self.assertTrue(all(Path(call.args[0]).is_relative_to(self.raw) for call in opened.call_args_list))
        self.assertNotIn("unselected", result["content"])

    def test_unknown_question_and_pdf_without_embedded_text_do_not_guess(self):
        blank = self.pdf()
        with patch("deeptutor.reading.vision_ocr.ocr_pdf_page", side_effect=AssertionError("No vision OCR")), patch("deeptutor.reading.vision_ocr._get_rapidocr_engine", side_effect=AssertionError("No local OCR")):
            self.assertIsNone(self.lookup())
        self.completed_parse(blank, [text("4.1 EXERCISES"), text("14 adjacent")])
        result = self.lookup("§4.1 第199题")
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["exercise_status"][0]["status"], "not_found")

    def test_embedded_body_without_exercise_heading_is_not_a_problem(self):
        self.pdf(pages=[[(50, 60, "4.1\nThe Chain Rule\n15 example calculations, not an exercise")]])
        self.assertIsNone(self.lookup())

    def test_unqualified_heading_does_not_inherit_an_earlier_section(self):
        self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n14 earlier section")],
                        [(50, 60, "4.2\nAnother Section\nEXERCISES\n15 different section")]])
        result = self.lookup()
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["exercise_status"][0]["status"], "not_found")

    def test_text_layer_cache_is_invalidated_by_source_stat(self):
        source = self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n15 original condition")]])
        with patch.object(pdf_backend, "open_pdf", wraps=pdf_backend.open_pdf) as opened:
            self.assertIn("original condition", self.lookup()["content"])
            self.lookup()
            self.assertEqual(opened.call_count, 1)
        self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n15 different and longer condition")]])
        with patch.object(pdf_backend, "open_pdf", wraps=pdf_backend.open_pdf) as opened:
            self.assertIn("different and longer", self.lookup()["content"])
            self.assertEqual(opened.call_count, 1)
        self.assertTrue(source.is_file())

    def test_file_size_page_count_and_source_count_are_bounded(self):
        self.pdf("one.pdf", [[(50, 60, "4.1\nEXERCISES\n15 present")], []])
        module = "deeptutor.services.rag.pipelines.native.exercise_lookup"
        with patch(module + ".MAX_SOURCE_BYTES", 1), patch(module + "._text_layer_exercises", side_effect=AssertionError("Do not read oversized PDF text")):
            self.assertIsNone(self.lookup())
        with patch(module + ".MAX_TEXT_LAYER_PAGES", 1), patch("deeptutor.utils.document_extractor.safe_pdf_text", side_effect=AssertionError("Do not read beyond page budget")):
            self.assertIsNone(self.lookup())
        _text_layer_exercises.cache_clear()
        self.pdf("two.pdf", [[(50, 60, "4.1\nEXERCISES\n15 another book")]])
        with patch(module + ".MAX_TEXT_LAYER_PDFS", 1):
            result = self.lookup()
        self.assertTrue(result["lookup_incomplete"])
        self.assertEqual(result["exercise_status"][0]["status"], "needs_source_review")

    def test_unchecked_over_page_budget_book_prevents_unique_found_claim(self):
        self.pdf("one.pdf", [[(50, 60, "4.1\nEXERCISES\n15 first book")]])
        self.pdf("two.pdf", [[(50, 60, "4.1\nEXERCISES\n15 another book")], []])
        with patch("deeptutor.services.rag.pipelines.native.exercise_lookup.MAX_TEXT_LAYER_PAGES", 1):
            result = self.lookup()
        self.assertTrue(result["lookup_incomplete"])
        self.assertEqual(len(result["sources"]), 1)
        self.assertEqual(result["exercise_status"][0]["status"], "needs_source_review")
        self.assertEqual(result["lookup_skips"], [{"source": "two.pdf", "reason": "page_count_limit"}])

    def test_unreadable_other_book_prevents_unique_found_claim(self):
        self.pdf("one.pdf", [[(50, 60, "4.1\nEXERCISES\n15 first book")]])
        (self.raw / "two.pdf").write_bytes(b"Unreadable PDF")
        result = self.lookup()
        self.assertTrue(result["lookup_incomplete"])
        self.assertEqual(result["exercise_status"][0]["status"], "needs_source_review")
        self.assertEqual(result["lookup_skips"], [{"source": "two.pdf", "reason": "unreadable_pdf"}])

    def test_textless_other_book_prevents_unique_found_claim(self):
        self.pdf("one.pdf", [[(50, 60, "4.1\nEXERCISES\n15 first book")]])
        self.pdf("two.pdf")
        result = self.lookup()
        self.assertTrue(result["lookup_incomplete"])
        self.assertEqual(result["exercise_status"][0]["status"], "needs_source_review")
        self.assertEqual(result["lookup_skips"], [{"source": "two.pdf", "reason": "no_embedded_text"}])

    def test_existing_parsed_books_are_not_limited_by_new_fallback_budgets(self):
        for name, condition in (("one.pdf", "first book"), ("two.pdf", "second book")):
            source = self.pdf(name, [[(50, 60, "4.1\nEXERCISES\n15 " + condition)]])
            self.completed_parse(source, [text("4.1 EXERCISES"), text("15 " + condition)])
        module = "deeptutor.services.rag.pipelines.native.exercise_lookup"
        with patch(module + ".MAX_SOURCE_BYTES", 1), patch(module + ".MAX_TEXT_LAYER_PDFS", 0), patch(module + "._text_layer_exercises", side_effect=AssertionError("Do not reread existing parsed hits")):
            result = self.lookup()
        self.assertFalse(result["lookup_incomplete"])
        self.assertEqual(result["exercise_status"][0]["status"], "ambiguous")
        self.assertEqual(len(result["sources"]), 2)
        self.assertTrue(all(row["source_basis"] == "parsed_blocks" for row in result["sources"]))

    def test_resolved_file_or_raw_directory_cannot_escape_selected_kb(self):
        source = self.pdf(pages=[[(50, 60, "4.1\nEXERCISES\n15 local")]])
        foreign = self.root / "outside"
        foreign.mkdir()
        resolve = Path.resolve
        # Model a junction/symlink target without requiring Windows link privilege.
        for alias, target in ((source, foreign / "secret.pdf"), (self.raw, foreign)):
            def resolved(path, *args, **kwargs):
                return target if path == alias else resolve(path, *args, **kwargs)
            with patch.object(Path, "resolve", resolved), patch("deeptutor.services.rag.pipelines.native.exercise_lookup._parse_for", side_effect=AssertionError("Out-of-scope file must not be read")):
                self.assertIsNone(self.lookup())


class PipelineRoutingTests(unittest.IsolatedAsyncioTestCase):
    async def test_missing_parse_keeps_existing_retrieval(self) -> None:
        from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline

        with tempfile.TemporaryDirectory() as tmp:
            pipeline = LlamaIndexPipeline(kb_base_dir=tmp)
            with patch.object(
                pipeline, "_configure_settings", side_effect=RuntimeError("normal retrieval")
            ):
                with self.assertRaisesRegex(RuntimeError, "normal retrieval"):
                    await pipeline.search("习题2-13", "no-parsed-source")

    async def test_lookup_error_keeps_existing_retrieval(self) -> None:
        from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline

        with tempfile.TemporaryDirectory() as tmp:
            pipeline = LlamaIndexPipeline(kb_base_dir=tmp)
            with (
                patch.object(
                    pipeline, "_configure_settings", side_effect=RuntimeError("normal retrieval")
                ),
                patch(
                    "deeptutor.services.rag.pipelines.native.exercise_lookup.lookup_exercises",
                    side_effect=OSError("unreadable cache"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "normal retrieval"):
                    await pipeline.search("习题2-13", "kb")

    async def test_exact_lookup_precedes_embedding_and_topk(self):
        from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline

        expected = {
            "content": "all eight questions",
            "sources": list(range(8)),
            "retrieval_method": "exercise_exact",
        }
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "kb").mkdir()
            p = LlamaIndexPipeline(kb_base_dir=tmp)
            with patch.object(
                p, "_configure_settings", side_effect=AssertionError("No embedding allowed")
            ):
                with patch(
                    "deeptutor.services.rag.pipelines.native.exercise_lookup.lookup_exercises",
                    return_value=expected,
                ):
                    result = await p.search("习题2-13", "kb", top_k=1)
            self.assertEqual(result, expected)

    async def test_concept_queries_keep_existing_retrieval(self):
        from deeptutor.services.rag.pipelines.native.pipeline import LlamaIndexPipeline

        p = LlamaIndexPipeline(kb_base_dir="/tmp")
        with patch.object(p, "_configure_settings", side_effect=RuntimeError("original path")):
            with self.assertRaisesRegex(RuntimeError, "original path"):
                await p.search("解释高斯定理", "kb")


if __name__ == "__main__":
    unittest.main(verbosity=2)

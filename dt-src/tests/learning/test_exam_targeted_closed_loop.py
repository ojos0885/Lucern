"""End-to-end adversarial acceptance tests for Lucern v1.0 targeted exam retrieval & deterministic weighting.

Covers all 4 waves:
- Wave 1: 0-LLM document role inference, PUT /files/role override & DocumentHub sync,
          dual-pool physical isolation (anti-dilution against a 400-page noisy textbook),
          graceful fallback, explicit pool lock, and kb_files role/pool summary.
- Wave 2: Custom syllabus PDF anchor tree (non-built-in Data Structures & CPA subjects),
          textbook TOC fallback, deterministic Largest-Remainder 100.0% normalization,
          traceable question ledger, UTF-8 BOM CSV export (tool + HTTP endpoint),
          and LlmKcDisambigOutput physical anti-fabrication boundary.
- Wave 3: Chat tool ``exam_weight_analyzer`` (analyze_weights -> build_action_chains ->
          export_csv), strict reference-pool-only textbook slicing, tool mounting & prompt hints.
- Wave 4: All 3 honest boundary guardrails (small-sample < 3 papers/years, scanned PDF
          OCR review flagging, Kaoyan/competition preserve_derivations=True vs standard mode).
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from deeptutor.agents._shared.tool_composition import (
    AUTO_MOUNTED_TOOLS,
    ToolMountFlags,
    compose_enabled_tools,
)
from deeptutor.knowledge.doc_roles import (
    EXAM_TARGET_ROLES,
    REFERENCE_ROLES,
    infer_document_role,
    load_stored_document_roles,
    resolve_doc_role_filter,
    resolve_kb_document_roles,
    set_kb_document_role,
    summarize_kb_pools,
)
from deeptutor.knowledge.manager import KnowledgeBaseManager
from deeptutor.reading.extract import Extraction
from deeptutor.reading.models import OutlineEntry
from deeptutor.services.doc_hub.catalog import DocumentHub
from deeptutor.services.exam_heatmap.exam_weight_analyzer import (
    CSV_COLUMNS,
    analyze_kb_exam_weights,
    compute_exam_guardrails,
    normalize_share_pct_100,
    render_exam_ledger_csv,
)
from deeptutor.services.exam_heatmap.kc_mapper import LlmKcDisambigOutput
from deeptutor.services.exam_heatmap.roi_engine import compute_exam_overlay
from deeptutor.services.exam_heatmap.store import ExamHeatmapStore
from deeptutor.services.exam_heatmap.syllabus_anchor import build_syllabus_anchor_tree
from deeptutor.services.rag.doc_fts import DocumentFtsIndex
from deeptutor.services.rag.document_primitives import RetrievalScope, scoped_documents
from deeptutor.services.rag.native_search import search_registered
from deeptutor.tools.builtin import (
    BUILTIN_TOOL_NAMES,
    CONFIGURABLE_BUILTIN_TOOL_NAMES,
    ExamWeightAnalyzerTool,
    KbFilesTool,
    RAGTool,
)
from deeptutor.tools.prompting import load_prompt_hints
from tests._pdf_fixtures import PdfFixture


def _make_zh_pdf(path: Path, pages_lines: list[list[str]], *, outline: list[tuple[int, str, int]] | None = None) -> Path:
    """Create a real multi-page Chinese/ASCII PDF via PdfFixture (STSong-Light)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with PdfFixture() as pdf:
        for lines in pages_lines:
            page = pdf.add_page()
            y = 60
            for line in lines:
                page.text((50, y), line, fontsize=11, fontname="STSong-Light")
                y += 18
        if outline:
            for level, title, page_1based in outline:
                pdf.outline.append((level, title, page_1based))
        pdf.save(path)
    return path


def _make_scanned_blank_pdf(path: Path, *, text_page_lines: list[str] | None = None) -> Path:
    """Create a real PDF containing a scanned/image-only blank page (0 extractable text)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with PdfFixture() as pdf:
        if text_page_lines:
            p1 = pdf.add_page()
            y = 60
            for line in text_page_lines:
                p1.text((50, y), line, fontsize=11, fontname="STSong-Light")
                y += 18
        # Scanned page: rectangle drawing only, zero text layer (<30 chars triggers low_text_density)
        p_scan = pdf.add_page()
        p_scan.draw_rect((40, 40, 550, 780), width=2)
        pdf.save(path)
    return path


# ---------------------------------------------------------------------------
# Wave 1: Document Roles, PUT /files/role & Anti-Dilution Physical Isolation
# ---------------------------------------------------------------------------


def test_doc_role_zero_llm_inference_signals(tmp_path: Path) -> None:
    # Filename & extension signals
    assert infer_document_role(filename="2024数据结构考试大纲.pdf") == "syllabus"
    assert infer_document_role(filename="2023数据结构期末真题.pdf") == "past_exam"
    assert infer_document_role(filename="第03讲_二叉树课件.pptx") == "slides"
    assert infer_document_role(filename="数据结构第2版教材.pdf") == "textbook"

    # First-page text signals (neutral filenames!)
    exam_pdf = _make_zh_pdf(
        tmp_path / "doc_a.pdf",
        [["大学课程测验", "满分100分 考试时间120分钟", "一、选择题（每题5分）", "1. 求时间复杂度"]],
    )
    assert infer_document_role(exam_pdf, filename="doc_a.pdf") == "past_exam"

    syl_pdf = _make_zh_pdf(
        tmp_path / "doc_b.pdf",
        [["课程考核说明", "考核目标：掌握数据结构基本原理", "考试范围：熟悉线性表、树与图，了解外部排序"]],
    )
    assert infer_document_role(syl_pdf, filename="doc_b.pdf") == "syllabus"

    # Page threshold (>=80 pages without exam header) -> textbook
    assert infer_document_role(None, filename="neutral.pdf", page_count=120, first_page_text="Chapter 1 Intro") == "textbook"

    # Role filter semantics: explicit textbook locks textbook + slides reference pool
    assert resolve_doc_role_filter("exam_target") == EXAM_TARGET_ROLES
    assert resolve_doc_role_filter("textbook") == REFERENCE_ROLES
    assert resolve_doc_role_filter("syllabus") == frozenset({"syllabus"})
    assert resolve_doc_role_filter("past_exam") == frozenset({"past_exam"})
    assert resolve_doc_role_filter("slides") == frozenset({"slides"})
    assert resolve_doc_role_filter("all") is None


def test_put_file_role_api_persists_metadata_and_syncs_doc_hub(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers.knowledge import files as kb_files_router
    from deeptutor.api.routers.knowledge import shared as kb_shared

    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "ds_prep"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    f_neutral = raw_dir / "neutral_doc.md"
    f_neutral.write_text("# 数据结构复习资料\n二叉树与排序。\n", encoding="utf-8")
    f_book = raw_dir / "数据结构教材.md"
    f_book.write_text("# 第一章 绪论\n教材正文。\n", encoding="utf-8")

    mgr = KnowledgeBaseManager(base_dir=str(base_dir))
    mgr.register_knowledge_base("ds_prep")

    # Populate DocumentHub so we also verify ir_source_meta sync
    hub = DocumentHub.for_kb(kb_dir)
    doc_id = hub.register(
        f_neutral,
        filename="neutral_doc.md",
        extraction=Extraction(units=("二叉树与排序",), unit="page", extractor="fixture"),
    )
    hub.mount_kb(doc_id, "ds_prep")

    monkeypatch.setattr(kb_shared, "kb_manager", mgr)
    monkeypatch.setattr(kb_files_router, "get_kb_manager", lambda: mgr)

    app = FastAPI()
    app.include_router(kb_files_router.router, prefix="/api")
    client = TestClient(app)

    # Initial listing reports inferred roles + pool summary
    res_list = client.get("/api/knowledge-bases/ds_prep/files")
    assert res_list.status_code == 200
    body = res_list.json()
    by_name = {item["name"]: item for item in body["files"]}
    assert by_name["neutral_doc.md"]["doc_role"] == "textbook"
    assert body["pool_summary"]["dual_pool_active"] is False

    # Override neutral_doc.md -> syllabus via PUT /files/role
    res_put = client.put(
        "/api/knowledge-bases/ds_prep/files/role",
        json={"filename": "neutral_doc.md", "doc_role": "syllabus"},
    )
    assert res_put.status_code == 200
    put_body = res_put.json()
    assert put_body["doc_role"] == "syllabus"
    assert put_body["doc_role_source"] == "manual"
    assert put_body["pool_summary"]["dual_pool_active"] is True
    assert put_body["pool_summary"]["exam_target_count"] == 1
    assert put_body["pool_summary"]["reference_count"] == 1

    # Verify metadata.json persisted
    roles, sources = load_stored_document_roles(kb_dir)
    assert roles["neutral_doc.md"] == "syllabus"
    assert sources["neutral_doc.md"] == "manual"

    # Verify DocumentHub ir_source_meta.metadata_json["doc_role"] synced
    with hub.connect(read_only=True) as conn:
        raw_meta = conn.execute(
            "SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (doc_id,)
        ).fetchone()[0]
    assert json.loads(raw_meta)["doc_role"] == "syllabus"

    # Path traversal rejected
    bad_path = client.put(
        "/api/knowledge-bases/ds_prep/files/role",
        json={"filename": "../escape.md", "doc_role": "syllabus"},
    )
    assert bad_path.status_code in {403, 404}

    # Invalid role rejected with 422
    bad_role = client.put(
        "/api/knowledge-bases/ds_prep/files/role",
        json={"filename": "neutral_doc.md", "doc_role": "not_a_role"},
    )
    assert bad_role.status_code == 422


def test_anti_dilution_400_page_noisy_textbook_zero_slices_on_exam_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Anti-dilution adversarial gate: 3-page syllabus + 3 past exams + 400-page high-noise textbook."""
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "ds_anti_dilution"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    hub = DocumentHub.for_kb(kb_dir)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    published_ids: list[str] = []

    def _register_doc(filename: str, role: str, pages: tuple[str, ...]) -> str:
        fp = raw_dir / filename
        fp.write_text("\n".join(pages[:2]), encoding="utf-8")
        doc_id = hub.register(
            fp,
            filename=filename,
            extraction=Extraction(
                units=pages,
                unit="page",
                extractor="fixture",
                outline=(OutlineEntry(1, filename),),
            ),
        )
        hub.mount_kb(doc_id, "ds_anti_dilution")
        set_kb_document_role(kb_dir, filename, role, manual=True, doc_id=doc_id)
        fts.replace_chunks(
            kb_id="ds_anti_dilution",
            doc_id=doc_id,
            revision="1",
            chunks=((r["chunk_id"], r["locator"], r["text"]) for r in hub.iter_chunks(doc_id)),
        )
        published_ids.append(doc_id)
        return doc_id

    # 3-page syllabus
    syl_id = _register_doc(
        "数据结构考试大纲.pdf",
        "syllabus",
        (
            "数据结构考试大纲 第1章 线性表与栈队列 考核目标：掌握单链表逆置。",
            "数据结构考试大纲 第2章 树与二叉树 考核重点：掌握二叉树遍历、线索化、哈夫曼树带权路径长度WPL。",
            "数据结构考试大纲 第3章 图与最短路径 考核重点：掌握Dijkstra最短路径与拓扑排序，熟悉快速排序与堆排序。",
        ),
    )
    # 3 past exam papers
    exam_ids = set()
    for yr in (2022, 2023, 2024):
        eid = _register_doc(
            f"{yr}年数据结构真题.pdf",
            "past_exam",
            (
                f"{yr}年数据结构期末真题 满分100分 每题10分 第1题 构造哈夫曼树并计算带权路径长度WPL。",
                f"{yr}年数据结构期末真题 第2题 使用Dijkstra算法求有向网单源最短路径。",
            ),
        )
        exam_ids.add(eid)
    # 400-page noisy textbook stuffed with repeated exam keywords!
    noisy_pages = tuple(
        f"厚教材第{p}页：本章详述考纲重点、二叉树遍历、哈夫曼树、Dijkstra最短路径与拓扑排序的历史背景与扩展讨论（噪声页{p}）。"
        for p in range(1, 401)
    )
    book_id = _register_doc("数据结构400页厚教材.pdf", "textbook", noisy_pages)
    # Textbook-only unique theorem page (for fallback & explicit textbook query verification)
    slides_id = _register_doc(
        "数据结构重点讲义.pptx",
        "slides",
        (
            "教师讲义：Dijkstra算法适用前提是所有边权必须非负；若存在负权边须改用Bellman-Ford。另附独有专题：斐波那契堆摊还分析。",
        ),
    )

    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": published_ids}),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        "deeptutor.services.rag.native_search.assigned_reading_material_ids",
        lambda: None,
    )

    # 1. Verify scoped_documents physical isolation directly
    scope_target = RetrievalScope(
        kb_ids=frozenset({"ds_anti_dilution"}),
        allowed_doc_ids=None,
        published_doc_ids=frozenset(published_ids),
        doc_roles=EXAM_TARGET_ROLES,
    )
    target_docs = scoped_documents(hub, scope_target)
    assert set(target_docs.keys()) == {syl_id, *exam_ids}
    assert book_id not in target_docs and slides_id not in target_docs

    # 2. Exam-scope query WITHOUT explicit doc_role -> 100% from exam_target pool (0 textbook slices!)
    res_exam = asyncio.run(
        search_registered(
            base_dir,
            "ds_anti_dilution",
            "考纲重点里哈夫曼树和Dijkstra最短路径怎么考？",
            "llamaindex",
            {"top_k": 5, "lexical_only": True},
        )
    )
    assert res_exam is not None
    assert res_exam["sources"], "Exam target query must return grounded syllabus/exam hits"
    assert res_exam["pool_isolation"]["mode"] == "auto_exam_target"
    assert res_exam["pool_isolation"]["fallback_used"] is False
    for src in res_exam["sources"]:
        assert src["doc_id"] in {syl_id, *exam_ids}, f"Textbook leaked into exam-target query: {src}"
        assert src["doc_role"] in EXAM_TARGET_ROLES

    # 3. Graceful fallback when exam_target pool has 0 matches (term exists only in slides/textbook)
    res_fallback = asyncio.run(
        search_registered(
            base_dir,
            "ds_anti_dilution",
            "考纲高频考点里有没有斐波那契堆摊还分析？",
            "llamaindex",
            {"top_k": 5, "lexical_only": True},
        )
    )
    assert res_fallback is not None
    assert res_fallback["pool_isolation"]["mode"] == "auto_exam_target_fallback_all"
    assert res_fallback["pool_isolation"]["fallback_used"] is True
    assert any(s["doc_id"] == slides_id for s in res_fallback["sources"])

    # 4. Explicit doc_role="textbook" locks STRICTLY to textbook + slides (0 syllabus / past_exam!)
    res_book = asyncio.run(
        search_registered(
            base_dir,
            "ds_anti_dilution",
            "Dijkstra算法适用前提",
            "llamaindex",
            {"top_k": 5, "lexical_only": True, "doc_role": "textbook"},
        )
    )
    assert res_book is not None
    assert res_book["sources"]
    assert res_book["pool_isolation"]["mode"] == "explicit"
    for src in res_book["sources"]:
        assert src["doc_id"] in {book_id, slides_id}
        assert src["doc_role"] in REFERENCE_ROLES

    # 5. kb_files(action="list") displays role labels & dual-pool summary
    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _name: SimpleNamespace(base_dir=base_dir, name="ds_anti_dilution"),
    )
    kb_list = asyncio.run(KbFilesTool().execute(kb_name="ds_anti_dilution", action="list", language="zh"))
    assert "双池隔离已启用" in kb_list.content
    assert "[考纲]" in kb_list.content
    assert "[真题]" in kb_list.content
    assert "[教材]" in kb_list.content
    assert kb_list.metadata["pool_summary"]["dual_pool_active"] is True


# ---------------------------------------------------------------------------
# Wave 2 & Wave 3: Non-Built-In Subject, Exact 100.0% Shares, CSV & Action Chains
# ---------------------------------------------------------------------------


def test_largest_remainder_normalization_exact_100_percent() -> None:
    for case in (
        [1, 1, 1],
        [1, 1, 1, 1, 1, 1, 1],
        [7, 13, 19, 23, 29, 31],
        [0.01, 99.99],
        [15, 25, 35, 45, 55, 65],
        [3.33, 3.33, 3.34],
    ):
        shares = normalize_share_pct_100(case)
        assert len(shares) == len(case)
        assert all(s >= 0.0 for s in shares)
        assert round(sum(shares), 1) == 100.0, f"Drift on {case}: {shares}"
    assert normalize_share_pct_100([0, 0, 0]) == [0.0, 0.0, 0.0]


def test_llm_disambig_schema_forbids_fabricated_numbers() -> None:
    valid = LlmKcDisambigOutput(selected_kc_id="syl.001", rationale_zh="匹配哈夫曼树")
    assert valid.selected_kc_id == "syl.001"
    for forbidden_field, val in (("points", 15), ("exam_year", 2024), ("freq", 9)):
        with pytest.raises(ValidationError):
            LlmKcDisambigOutput.model_validate(
                {"selected_kc_id": "syl.001", forbidden_field: val}
            )


def _build_data_structures_kb(tmp_path: Path, *, include_syllabus: bool = True, num_papers: int = 3) -> Path:
    kb_dir = tmp_path / "knowledge_bases" / "data_structures_final"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    if include_syllabus:
        _make_zh_pdf(
            raw_dir / "数据结构期末考试大纲.pdf",
            [
                [
                    "数据结构课程考试大纲",
                    "第1章 线性表与栈队列",
                    "1.1 链表逆置与括号匹配栈",
                    "掌握：单链表逆置、顺序栈、循环队列判空判满。",
                    "第2章 树与二叉树",
                    "2.1 二叉树遍历与哈夫曼树",
                    "重点掌握：先序中序后序遍历、线索二叉树、哈夫曼树与带权路径长度WPL。",
                    "第3章 图论与最短路径",
                    "3.1 Dijkstra最短路径与拓扑排序",
                    "掌握：有向网Dijkstra单源最短路径、AOV网拓扑排序与关键路径。",
                    "第4章 内部排序与查找",
                    "4.1 快速排序、堆排序与哈希表",
                    "熟悉：快速排序划分过程、大顶堆调整、散列表线性探测冲突解决。",
                ]
            ],
        )

    papers = [
        (
            "2022数据结构期末真题.pdf",
            [
                [
                    "2022年数据结构期末试卷 满分100分 考试时间120分钟",
                    "一、选择题（每题5分）",
                    "1. 已知二叉树先序遍历和中序遍历序列，确定后序遍历与哈夫曼树WPL。（5分）",
                    "2. 快速排序在最坏情况下的时间复杂度与堆排序建堆复杂度比较。（5分）",
                    "二、解答题（每题15分）",
                    "3. 给出有向带权图，用Dijkstra算法求顶点v0到各顶点的最短路径过程。（15分）",
                    "4. 对给定权值集合构造哈夫曼树并计算带权路径长度WPL。（15分）",
                ]
            ],
        ),
        (
            "2023数据结构期末真题.pdf",
            [
                [
                    "2023年数据结构期末试卷 满分100分 考试时间120分钟",
                    "一、选择题（每题5分）",
                    "1. 单链表原地逆置与循环队列队满判断条件。（5分）",
                    "2. 散列表哈希表线性探测法平均查找长度计算。（5分）",
                    "二、解答题（每题15分）",
                    "3. 已知二叉树中序遍历与后序遍历，还原二叉树并画出线索二叉树。（15分）",
                    "4. 对有向无环图进行拓扑排序并求解Dijkstra单源最短路径。（15分）",
                ]
            ],
        ),
        (
            "2024数据结构期末真题.pdf",
            [
                [
                    "2024年数据结构期末试卷 满分100分 考试时间120分钟",
                    "一、选择题（每题5分）",
                    "1. 给定关键词序列构造大顶堆，写出堆排序第一趟调整与快速排序划分结果。（5分）",
                    "二、解答题（每题15分）",
                    "2. 构造哈夫曼树编码并计算带权路径长度WPL。（15分）",
                    "3. 使用Dijkstra最短路径算法求源点到目标节点的最短路径长度。（15分）",
                ]
            ],
        ),
    ]
    for fname, pages in papers[:num_papers]:
        _make_zh_pdf(raw_dir / fname, pages)

    _make_zh_pdf(
        raw_dir / "数据结构标准教材.pdf",
        [
            [
                "第1章 线性表与栈队列",
                "单链表原地逆置适用前提：链表无环且头指针非空。",
                "标准步骤：维护prev、curr、next三指针逐节点翻转。",
            ],
            [
                "第2章 树与二叉树",
                "哈夫曼树构造适用前提：所有叶节点权值均为正实数。",
                "标准步骤：1. 将权值放入小顶堆；2. 每次取出两个最小权值合并为新节点；3. 重复直至仅剩根节点，计算WPL。",
                "证明：由贪心选择性质与最优子结构引理，最小两权值必位于最深层兄弟位置，由此数学归纳推导WPL最小。",
            ],
            [
                "第3章 图论与最短路径",
                "Dijkstra单源最短路径适用前提：有向网所有边权必须非负，若含负权边算法失效。",
                "标准步骤：1. 初始化dist数组与已确定集合S；2. 每次选未确定顶点中dist最小者加入S；3. 松弛其所有出边。",
                "证明：假设首次加入S的顶点u距离非最优，由非负边权推导必然产生矛盾，引理得证。",
            ],
            [
                "第4章 内部排序与查找",
                "快速排序适用前提：待排序列支持随机访问顺序存储。",
                "标准步骤：选定枢轴pivot执行双向划分，递归排序左右子区间；堆排序通过向下筛选维持大顶堆。",
            ],
        ],
        outline=[
            (1, "第1章 线性表与栈队列", 1),
            (1, "第2章 树与二叉树", 2),
            (1, "第3章 图论与最短路径", 3),
            (1, "第4章 内部排序与查找", 4),
        ],
    )
    return kb_dir


@pytest.mark.asyncio
async def test_custom_syllabus_non_builtin_subject_end_to_end_closed_loop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-built-in Data Structures KB: custom syllabus -> 100.0% weights -> reference-only action chains -> BOM CSV."""
    kb_dir = _build_data_structures_kb(tmp_path, include_syllabus=True, num_papers=3)
    base_dir = kb_dir.parent

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _name: SimpleNamespace(base_dir=base_dir, name=kb_dir.name),
    )

    tool = ExamWeightAnalyzerTool()

    # Step 1: Deterministic analyze_weights
    w_res = await tool.execute(kb_name=kb_dir.name, action="analyze_weights", study_mode="standard")
    assert w_res.success is True
    meta = w_res.metadata
    assert meta["anchor_source"] == "custom_syllabus"
    assert meta["total_papers"] == 3
    assert meta["total_questions"] == 11
    assert meta["total_points"] == pytest.approx(115.0)
    assert meta["share_pct_sum"] == 100.0
    assert round(sum(row["share_pct"] for row in meta["weight_table"]), 1) == 100.0
    assert meta["guardrails"]["small_sample_warning"] is False
    assert meta["guardrails"]["ocr_review_required"] is False
    assert meta["guardrails"]["preserve_derivations"] is False
    # Every ledger entry has exact provenance
    for row in meta["ledger"]:
        assert row["exam_year"] in {2022, 2023, 2024}
        assert row["paper"].endswith(".pdf")
        assert row["question_no"]
        assert row["page_1based"] >= 1
        assert row["points"] > 0

    # Step 2: Dual-pool textbook slicing (build_action_chains) — standard vs kaoyan_competition
    c_std = await tool.execute(
        kb_name=kb_dir.name, action="build_action_chains", top_n=3, study_mode="standard"
    )
    assert c_std.success is True
    assert c_std.metadata["reference_pool_only"] is True
    assert c_std.metadata["preserve_derivations"] is False
    assert len(c_std.metadata["action_chains"]) == 3
    for chain in c_std.metadata["action_chains"]:
        assert chain["boundary_preconditions_mandatory"] is True
        assert chain["boundary_preconditions"]
        assert chain["derivation_trimmed"] is True
        assert chain["derivation_notes"] == []
        assert chain["reference_citations"], f"Expected textbook citations for {chain['target']}"
        for cite in chain["reference_citations"]:
            assert cite["doc_role"] in REFERENCE_ROLES
            assert "真题" not in cite["source"] and "考试大纲" not in cite["source"]

    # Kaoyan / Competition redline forces preserve_derivations=True and retains proofs!
    c_ky = await tool.execute(
        kb_name=kb_dir.name,
        action="build_action_chains",
        top_n=2,
        kaoyan_track="M1",
        query_hint="考研压轴证明",
    )
    assert c_ky.success is True
    assert c_ky.metadata["preserve_derivations"] is True
    assert c_ky.metadata["guardrails"]["study_mode"] == "kaoyan_competition"
    assert any(chain["derivation_notes"] for chain in c_ky.metadata["action_chains"])
    assert all(chain["derivation_trimmed"] is False for chain in c_ky.metadata["action_chains"])

    # Step 3: Export UTF-8 BOM CSV and verify lossless parsing
    csv_res = await tool.execute(kb_name=kb_dir.name, action="export_csv")
    assert csv_res.success is True
    csv_path = Path(csv_res.metadata["file_path"])
    assert csv_path.is_file()
    raw_bytes = csv_path.read_bytes()
    assert raw_bytes.startswith(b"\xef\xbb\xbf"), "CSV must start with UTF-8 BOM for Excel"
    decoded = raw_bytes.decode("utf-8-sig")
    parsed_rows = list(csv.reader(io.StringIO(decoded)))
    assert tuple(parsed_rows[0]) == CSV_COLUMNS
    # 11 question rows + 1 header + 1 checksum summary row
    assert len(parsed_rows) == 13
    assert parsed_rows[-1][0] == "校验汇总"
    assert "100.0%" in parsed_rows[-1][6]


def test_textbook_toc_fallback_when_no_syllabus_exists(tmp_path: Path) -> None:
    kb_dir = _build_data_structures_kb(tmp_path, include_syllabus=False, num_papers=3)
    tree = build_syllabus_anchor_tree(kb_dir)
    assert tree.anchor_source == "textbook_toc"
    assert len(tree.items) >= 4
    analysis = analyze_kb_exam_weights(kb_dir)
    assert analysis["anchor_source"] == "textbook_toc"
    assert analysis["share_pct_sum"] == 100.0


# ---------------------------------------------------------------------------
# Wave 4: Three Honest Boundary Guardrail Redlines + Heatmap CSV Endpoint
# ---------------------------------------------------------------------------


def test_three_honest_guardrails_small_sample_ocr_and_kaoyan(tmp_path: Path) -> None:
    # 1. Small sample (< 3 papers) -> small_sample_warning = True
    kb_small = _build_data_structures_kb(tmp_path / "small", include_syllabus=True, num_papers=2)
    res_small = analyze_kb_exam_weights(kb_small)
    assert res_small["total_papers"] == 2
    assert res_small["guardrails"]["small_sample_warning"] is True
    assert "2 套真题" in res_small["guardrails"]["small_sample_message"]

    # 2. Scanned PDF exam -> ocr_review_required = True in guardrails, ledger & CSV
    kb_scan = tmp_path / "scan" / "knowledge_bases" / "scanned_exam_kb"
    raw_scan = kb_scan / "raw"
    raw_scan.mkdir(parents=True)
    _make_scanned_blank_pdf(
        raw_scan / "2024电路真题扫描卷.pdf",
        text_page_lines=[
            "2024年电路分析期末真题 满分100分",
            "一、计算题（每题10分）",
            "1. 求RC一阶电路暂态响应电压。（10分）",
        ],
    )
    _make_zh_pdf(
        raw_scan / "电路考试大纲.pdf",
        [["第1章 暂态分析", "1.1 RC一阶电路暂态响应与时间常数"]],
    )
    res_scan = analyze_kb_exam_weights(kb_scan)
    assert res_scan["guardrails"]["ocr_review_required"] is True
    assert res_scan["guardrails"]["ocr_needed_pages"] == 1
    assert res_scan["guardrails"]["ocr_question_count"] >= 1
    assert any(row["ocr_review_required"] for row in res_scan["ledger"])
    csv_bytes = render_exam_ledger_csv(
        res_scan["ledger"],
        total_points=res_scan["total_points"],
        share_pct_sum=res_scan["share_pct_sum"],
        guardrails=res_scan["guardrails"],
    )
    parsed = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    assert any(row[8] == "是" for row in parsed[1:-1])

    # 3. Kaoyan / competition mode triggers preserve_derivations=True
    gr_ky = compute_exam_guardrails(paper_count=5, distinct_years=[2021, 2022, 2023, 2024, 2025], kaoyan_track="M1")
    assert gr_ky["small_sample_warning"] is False
    assert gr_ky["study_mode"] == "kaoyan_competition"
    assert gr_ky["preserve_derivations"] is True

    gr_std = compute_exam_guardrails(paper_count=5, distinct_years=[2021, 2022, 2023, 2024, 2025], study_mode="standard")
    assert gr_std["study_mode"] == "standard"
    assert gr_std["preserve_derivations"] is False
    assert "适用边界前提" in gr_std["derivation_guardrail_message"]


def test_exam_heatmap_overlay_guardrails_and_csv_export_endpoint(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from deeptutor.api.routers.learning import exam_heatmap as eh_router

    store = ExamHeatmapStore(db_path=tmp_path / "exam_heatmap.sqlite3")
    created = store.create_set(
        name="高数2套小样本真题",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
        kaoyan_track="M1",
        members=[
            {"material_id": "mat_2023", "exam_year": 2023, "paper_label": "2023真题.pdf"},
            {"material_id": "mat_2024", "exam_year": 2024, "paper_label": "2024真题.pdf"},
        ],
    )
    set_id = created["set_id"]
    job = store.create_parse_job(set_id, total_pages=2)
    store.save_page_checkpoint(
        job_id=job["job_id"],
        material_id="mat_2024",
        page_1based=2,
        page_status="needs_ocr",
        open_question_json=json.dumps({"ocr_reason": "full_page_image_flag"}),
    )
    store.upsert_parsed_evidence(
        set_id,
        [
            {
                "source_doc_id": "mat_2023",
                "filename": "2023真题.pdf",
                "exam_year": 2023,
                "question_no": "1",
                "question_type": "essay",
                "page_1based": 1,
                "points": 10.0,
                "points_source": "explicit",
                "mapped_kc_id": "u_calc.u01.t01.s1",
                "mapping_confidence": 0.9,
                "confidence_tier": "high",
                "mapping_source": "deterministic_bm25",
                "quote_snippet": "求极限 lim x->0",
            },
            {
                "source_doc_id": "mat_2024",
                "filename": "2024真题.pdf",
                "exam_year": 2024,
                "question_no": "2",
                "question_type": "essay",
                "page_1based": 2,
                "points": 12.0,
                "points_source": "explicit",
                "mapped_kc_id": "u_calc.u01.t01.s1",
                "mapping_confidence": 0.88,
                "confidence_tier": "high",
                "mapping_source": "deterministic_bm25",
                "quote_snippet": "积分计算（扫描页）",
            },
        ],
    )

    overlay = compute_exam_overlay(
        scope_kind="atlas_subject",
        scope_id="u_calc",
        track="M1",
        set_id=set_id,
        mode="user_set_only",
        store=store,
    )
    gr = overlay["guardrails"]
    assert gr["small_sample_warning"] is True
    assert gr["paper_count"] == 2
    assert gr["ocr_review_required"] is True
    assert gr["ocr_needed_pages"] == 1
    assert gr["preserve_derivations"] is True

    # Verify user_evidence carries ocr_review_required=True on page 2 item
    kc_ev = overlay["kc_heat"]["u_calc.u01.t01.s1"]["user_evidence"]
    by_q = {ev["question_no"]: ev for ev in kc_ev}
    assert by_q["1"]["ocr_review_required"] is False
    assert by_q["2"]["ocr_review_required"] is True

    # Official 5-year mode should NOT trigger small_sample_warning
    overlay_off = compute_exam_overlay(
        scope_kind="atlas_subject",
        scope_id="u_calc",
        track="M1",
        mode="official_only",
        store=store,
    )
    assert overlay_off["guardrails"]["small_sample_warning"] is False
    assert overlay_off["guardrails"]["paper_count"] == 5

    # Verify GET /sets/{set_id}/export.csv HTTP route
    monkeypatch.setattr(eh_router, "ExamHeatmapStore", lambda: store)
    app = FastAPI()
    app.include_router(eh_router.router, prefix="/api/mastery-paths/exam-heatmap")
    client = TestClient(app)

    resp = client.get(f"/api/mastery-paths/exam-heatmap/sets/{set_id}/export.csv")
    assert resp.status_code == 200
    assert "text/csv" in resp.headers["content-type"]
    assert resp.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(resp.content.decode("utf-8-sig"))))
    assert tuple(rows[0]) == CSV_COLUMNS
    assert any(r[2] == "1" and r[8] == "否" for r in rows[1:-1])
    assert any(r[2] == "2" and r[8] == "是" for r in rows[1:-1])
    assert rows[-1][0] == "校验汇总"

    # Non-existent set returns 404
    assert client.get("/api/mastery-paths/exam-heatmap/sets/eps_missing/export.csv").status_code == 404


# ---------------------------------------------------------------------------
# Tool Registration, Composition & Prompt Hint Guardrail Tests
# ---------------------------------------------------------------------------


def test_tool_registration_auto_mount_and_prompt_hints() -> None:
    assert "exam_weight_analyzer" in BUILTIN_TOOL_NAMES
    assert "exam_weight_analyzer" in CONFIGURABLE_BUILTIN_TOOL_NAMES
    assert "exam_weight_analyzer" in AUTO_MOUNTED_TOOLS

    class _EmptyRegistry:
        @staticmethod
        def get_enabled(_selected):
            return []

    with_kb = compose_enabled_tools(
        registry=_EmptyRegistry(),
        requested_tools=[],
        optional_whitelist=[],
        mount_flags=ToolMountFlags(has_kb=True),
    )
    assert "exam_weight_analyzer" in with_kb
    assert "rag" in with_kb and "kb_files" in with_kb

    without_kb = compose_enabled_tools(
        registry=_EmptyRegistry(),
        requested_tools=[],
        optional_whitelist=[],
        mount_flags=ToolMountFlags(has_kb=False),
    )
    assert "exam_weight_analyzer" not in without_kb

    # RAG schema includes nullable doc_role enum
    rag_schema = RAGTool().get_definition().to_openai_schema()["function"]["parameters"]
    assert "doc_role" in rag_schema["properties"]
    assert rag_schema["properties"]["doc_role"]["type"] == ["string", "null"]
    assert set(rag_schema["properties"]["doc_role"]["enum"]) == {
        "syllabus",
        "past_exam",
        "slides",
        "textbook",
        "exam_target",
        "all",
        None,
    }

    # ExamWeightAnalyzerTool kaoyan_track schema must include None in enum for strict JSON Schema
    ew_schema = ExamWeightAnalyzerTool().get_definition().to_openai_schema()["function"]["parameters"]
    assert ew_schema["properties"]["kaoyan_track"]["type"] == ["string", "null"]
    assert set(ew_schema["properties"]["kaoyan_track"]["enum"]) == {"M1", "M2", "M3", None}

    # Prompt hints loaded in both zh and en with anti-estimation rule
    for lang in ("zh", "en"):
        rag_hint = load_prompt_hints("rag", language=lang)
        ew_hint = load_prompt_hints("exam_weight_analyzer", language=lang)
        assert rag_hint is not None and "exam_weight_analyzer" in rag_hint.note
        assert ew_hint is not None and "100.0%" in ew_hint.guideline


# ---------------------------------------------------------------------------
# Adversarial Regression Tests (Review Hardening)
# ---------------------------------------------------------------------------


def test_doc_role_no_false_positives_and_same_basename_hub_isolation(tmp_path: Path) -> None:
    from deeptutor.knowledge.doc_roles import remove_kb_document_role

    # Thick Kaoyan textbooks and exam-review slides must NOT be misclassified as past_exam/syllabus
    assert infer_document_role(None, filename="2025年考研数学复习全书.pdf", page_count=420, first_page_text="第一章 函数与极限") == "textbook"
    assert infer_document_role(None, filename="2024考研数据结构教材.pdf", page_count=350, first_page_text="第一章 绪论") == "textbook"
    assert infer_document_role(None, filename="2024年考研高数讲义.pdf", page_count=45, first_page_text="第1讲 极限计算") == "slides"
    assert infer_document_role(None, filename="2024_exam_review_slides.pdf", page_count=30, first_page_text="Lecture 1") == "slides"
    assert infer_document_role(None, filename="2024数据结构考试大纲与全书教材.pdf", page_count=320, first_page_text="第一章 绪论") == "textbook"

    # Same-basename files in different subfolders must not clobber each other in DocumentHub
    kb_dir = tmp_path / "dup_base_kb"
    (kb_dir / "raw" / "a").mkdir(parents=True)
    (kb_dir / "raw" / "b").mkdir(parents=True)
    fa = kb_dir / "raw" / "a" / "notes.md"
    fb = kb_dir / "raw" / "b" / "notes.md"
    fa.write_text("file A slides", encoding="utf-8")
    fb.write_text("file B past exam", encoding="utf-8")

    hub = DocumentHub.for_kb(kb_dir)
    da = hub.register(fa, filename="a/notes.md", extraction=Extraction(units=("file A",), unit="page", extractor="fixture"))
    db = hub.register(fb, filename="b/notes.md", extraction=Extraction(units=("file B",), unit="page", extractor="fixture"))
    hub.mount_kb(da, kb_dir.name)
    hub.mount_kb(db, kb_dir.name)

    set_kb_document_role(kb_dir, "a/notes.md", "slides", manual=True)
    set_kb_document_role(kb_dir, "b/notes.md", "past_exam", manual=True)
    with hub.connect(read_only=True) as conn:
        ma = json.loads(conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (da,)).fetchone()[0])
        mb = json.loads(conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id=?", (db,)).fetchone()[0])
    assert ma["doc_role"] == "slides"
    assert mb["doc_role"] == "past_exam"

    # Folder-level role cleanup removes nested entries
    remove_kb_document_role(kb_dir, "a")
    stored_roles, _ = load_stored_document_roles(kb_dir)
    assert "a/notes.md" not in stored_roles
    assert stored_roles["b/notes.md"] == "past_exam"


def test_broad_syllabus_overview_queries_never_leak_textbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "broad_scope_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    hub = DocumentHub.for_kb(kb_dir)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    pub: list[str] = []

    def _reg(filename: str, role: str, pages: tuple[str, ...]) -> str:
        fp = raw_dir / filename
        fp.write_text(pages[0], encoding="utf-8")
        did = hub.register(
            fp,
            filename=filename,
            extraction=Extraction(units=pages, unit="page", extractor="fixture", outline=(OutlineEntry(1, filename),)),
        )
        hub.mount_kb(did, kb_dir.name)
        set_kb_document_role(kb_dir, filename, role, manual=True, doc_id=did)
        fts.replace_chunks(
            kb_id=kb_dir.name,
            doc_id=did,
            revision="1",
            chunks=((r["chunk_id"], r["locator"], r["text"]) for r in hub.iter_chunks(did)),
        )
        pub.append(did)
        return did

    syl_id = _reg(
        "数据结构大纲.pdf",
        "syllabus",
        (
            "第一章 线性表：顺序表、单链表逆置、栈和队列。",
            "第二章 树与二叉树：二叉树遍历、哈夫曼树与WPL。",
        ),
    )
    _reg("2024真题.pdf", "past_exam", ("1. 构造哈夫曼树计算WPL。（15分）",))
    _reg(
        "厚教材.pdf",
        "textbook",
        tuple(f"第{i}页：本教材系统介绍全部核心内容与考试范围重点知识回顾，涵盖所有必考内容。" for i in range(1, 31)),
    )
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": pub}),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeptutor.services.rag.native_search.assigned_reading_material_ids", lambda: None)

    for query in ("考试范围有哪些？", "考纲重点内容是什么？", "What is the exam scope?"):
        res = asyncio.run(search_registered(base_dir, kb_dir.name, query, "llamaindex", {"top_k": 5, "lexical_only": True}))
        assert res is not None
        assert res["pool_isolation"]["mode"] == "auto_exam_target"
        assert res["pool_isolation"]["fallback_used"] is False
        assert res["sources"]
        assert all(src["doc_role"] in EXAM_TARGET_ROLES for src in res["sources"])
        assert any(src["doc_id"] == syl_id for src in res["sources"])


def test_syllabus_boilerplate_filtering_nospace_numbering_multibook_toc_and_cpa_sections(tmp_path: Path) -> None:
    from deeptutor.services.exam_heatmap.exam_weight_analyzer import _segment_text_exam
    from deeptutor.services.exam_heatmap.syllabus_anchor import (
        _hub_outline_for_kb_files,
        _parse_structured_lines,
    )

    syl_text = "\n".join(
        [
            "CPA会计课程考试大纲",
            "一、课程性质与考试说明",
            "1. 考试形式：闭卷机考",
            "2. 考试时间：180分钟",
            "3. 试卷满分：100分",
            "二、试卷结构与题型比例",
            "(1) 单项选择题 26%",
            "(2) 计算分析题 20%",
            "(3) 综合题 36%",
            "三、考核内容与考核要点",
            "第一章 金融资产",
            "1.1金融资产分类与重分类（掌握）",
            "第二章 长期股权投资",
            "2.1成本法与权益法核算（重点掌握）",
        ]
    )
    items = _parse_structured_lines([(1, syl_text)], source_file="cpa_syl.pdf")
    assert len(items) == 2
    assert "1.1 金融资产分类与重分类" in items[0].title
    assert "2.1 成本法与权益法核算" in items[1].title

    # Multi-book hub outline must emit unique anchor_ids (no toc.001 collisions)
    kb_dir = tmp_path / "two_books_kb"
    (kb_dir / "raw").mkdir(parents=True)
    hub = DocumentHub.for_kb(kb_dir)
    for idx, topic in enumerate(("线性代数", "概率论"), start=1):
        fp = kb_dir / "raw" / f"book{idx}.pdf"
        fp.write_text(topic, encoding="utf-8")
        did = hub.register(
            fp,
            filename=fp.name,
            extraction=Extraction(
                units=(topic, topic),
                unit="page",
                extractor="fixture",
                outline=(OutlineEntry(1, f"第1章 {topic}基础", 1), OutlineEntry(2, f"第2章 {topic}进阶", 1)),
            ),
        )
        hub.mount_kb(did, kb_dir.name)
    hub_items = _hub_outline_for_kb_files(kb_dir, ["book1.pdf", "book2.pdf"])
    anchor_ids = [item.anchor_id for item in hub_items]
    assert len(anchor_ids) == 4 and len(set(anchor_ids)) == 4

    # CPA section headers (简答题 / 综合应用题) must close previous questions and reset section points
    cpa_exam = "\n".join(
        [
            "2024年CPA会计真题",
            "一、单项选择题（本题型共2小题，每小题2分，共4分）",
            "1. 金融资产分类判断。",
            "2. 长期股权投资初始计量。",
            "二、简答题（本题型共1小题，每小题8分）",
            "3. 简述收入确认五步法核心步骤。",
            "三、综合应用题（共18分）",
            "4. 编制合并报表内部交易抵销分录。（18分）",
            "5. 编制权益法后续计量调整分录。",
        ]
    )
    qs = _segment_text_exam(cpa_exam)
    assert len(qs) == 5
    assert (qs[2].question_type, qs[2].points, qs[2].points_source) == ("essay", 8.0, "section_header")
    assert "综合应用题" not in qs[2].text
    assert (qs[3].question_type, qs[3].points, qs[3].points_source) == ("essay", 18.0, "explicit")
    assert (qs[4].question_type, qs[4].points, qs[4].points_source) == ("essay", 10.0, "inferred_default")


@pytest.mark.asyncio
async def test_chapter_mismatch_slicing_kaoyan_autodetect_short_targets_and_pptx_slides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zipfile

    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "neutral_study_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    _make_zh_pdf(raw_dir / "考试大纲.pdf", [["第2章 树与二叉树", "2.1 哈夫曼树与WPL", "掌握：哈夫曼树构造与带权路径长度WPL"]])
    _make_zh_pdf(raw_dir / "2024考研408真题.pdf", [["2024年真题 满分100分", "一、解答题（每题15分）", "1. 构造哈夫曼树并计算WPL。（15分）"]])
    book_p = _make_zh_pdf(
        raw_dir / "标准教材.pdf",
        [
            ["第2章 线性表", "线性表顺序存储适用前提：连续内存。", "标准步骤：数组下标随机访问。"],
            ["第5章 树与二叉树", "哈夫曼树适用前提：所有叶节点权值为正。", "标准步骤：每次选两个最小权值节点合并。"],
        ],
        outline=[(1, "第2章 线性表", 1), (1, "第5章 树与二叉树", 2)],
    )
    hub = DocumentHub.for_kb(kb_dir)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    did = hub.register(
        book_p,
        filename="标准教材.pdf",
        extraction=Extraction(
            units=(
                "第2章 线性表\n线性表顺序存储适用前提：连续内存。\n标准步骤：数组下标随机访问。",
                "第5章 树与二叉树\n哈夫曼树适用前提：所有叶节点权值为正。\n标准步骤：每次选两个最小权值节点合并。",
            ),
            unit="page",
            extractor="fixture",
            outline=(OutlineEntry(1, "第2章 线性表", 1), OutlineEntry(2, "第5章 树与二叉树", 1)),
        ),
    )
    hub.mount_kb(did, kb_dir.name)
    set_kb_document_role(kb_dir, "标准教材.pdf", "textbook", manual=True, doc_id=did)
    fts.replace_chunks(
        kb_id=kb_dir.name,
        doc_id=did,
        revision="1",
        chunks=((r["chunk_id"], r["locator"], r["text"]) for r in hub.iter_chunks(did)),
    )
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": [did]}),
        encoding="utf-8",
    )

    monkeypatch.setattr(
        "deeptutor.multi_user.knowledge_access.resolve_for_rag",
        lambda _name: SimpleNamespace(base_dir=base_dir, name=kb_dir.name),
    )
    monkeypatch.setattr("deeptutor.services.rag.native_search.assigned_reading_material_ids", lambda: None)

    tool = ExamWeightAnalyzerTool()
    # Neutral KB name must still auto-detect Kaoyan mode from past-exam filename
    w_res = await tool.execute(kb_name=kb_dir.name, action="analyze_weights")
    assert w_res.metadata["guardrails"]["study_mode"] == "kaoyan_competition"
    assert w_res.metadata["guardrails"]["preserve_derivations"] is True

    # Chapter mismatch (syllabus ch.2 vs textbook ch.5) must slice page 2 (Huffman), NOT page 1 (Linear List)!
    c_res = await tool.execute(kb_name=kb_dir.name, action="build_action_chains", top_n=1)
    ch0 = c_res.metadata["action_chains"][0]
    assert ch0["preserve_derivations"] is True
    assert ch0["reference_citations"][0]["page"] == 2
    assert "哈夫曼树" in ch0["reference_citations"][0]["excerpt"]

    # Explicit short target fuzzy-matches weight table provenance
    c_short = await tool.execute(kb_name=kb_dir.name, action="build_action_chains", targets=["哈夫曼树"])
    ch_s = c_short.metadata["action_chains"][0]
    assert ch_s["share_pct"] == 100.0
    assert len(ch_s["question_refs"]) == 1

    # .pptx slide fallback works when DocumentHub is absent
    pptx_kb = tmp_path / "pptx_only_kb"
    (pptx_kb / "raw").mkdir(parents=True)
    pptx_path = pptx_kb / "raw" / "lec01.pptx"
    with zipfile.ZipFile(pptx_path, "w") as zf:
        zf.writestr(
            "ppt/slides/slide1.xml",
            '<?xml version="1.0"?><p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"><p:cSld><p:spTree><p:sp>'
            '<p:txBody><a:p><a:r><a:t>Dijkstra最短路径适用前提：边权非负。标准步骤：松弛出边。</a:t></a:r></a:p>'
            '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>',
        )
    from deeptutor.tools.exam_weight_tool import _scan_reference_files_fallback

    slide_hits = _scan_reference_files_fallback(pptx_kb, {"lec01.pptx": "slides"}, "Dijkstra最短路径")
    assert len(slide_hits) == 1
    assert slide_hits[0]["doc_role"] == "slides"
    assert slide_hits[0]["page"] == 1


def test_overlay_and_csv_export_agree_on_years_and_unparsed_ocr_counts(tmp_path: Path) -> None:
    from deeptutor.services.exam_heatmap.exam_weight_analyzer import render_exam_set_csv

    store = ExamHeatmapStore(db_path=tmp_path / "eh_parity.sqlite3")
    created = store.create_set(
        name="3-year mixed scanned set",
        target_scope_kind="atlas_subject",
        target_scope_id="u_calc",
        members=[
            {"material_id": "m22", "exam_year": 2022, "paper_label": "2022.pdf"},
            {"material_id": "m23", "exam_year": 2023, "paper_label": "2023.pdf"},
            {"material_id": "m24", "exam_year": 2024, "paper_label": "2024_scan.pdf"},
        ],
    )
    sid = created["set_id"]
    job = store.create_parse_job(sid, total_pages=3)
    store.save_page_checkpoint(job_id=job["job_id"], material_id="m24", page_1based=1, page_status="needs_ocr", open_question_json='{"ocr_reason":"low_text_density"}')
    store.save_page_checkpoint(job_id=job["job_id"], material_id="m24", page_1based=2, page_status="needs_ocr", open_question_json='{"ocr_reason":"low_text_density"}')
    store.save_page_checkpoint(job_id=job["job_id"], material_id="m23", page_1based=1, page_status="needs_ocr", open_question_json='{"ocr_reason":"garbled"}')
    store.upsert_parsed_evidence(
        sid,
        [
            {"source_doc_id": "m22", "filename": "2022.pdf", "exam_year": 2022, "question_no": "1", "question_type": "essay", "page_1based": 1, "points": 10.0, "points_source": "explicit", "mapped_kc_id": "u_calc.u01.t01.s1", "mapping_confidence": 0.9, "confidence_tier": "high", "mapping_source": "deterministic_bm25", "quote_snippet": "lim"},
            {"source_doc_id": "m23", "filename": "2023.pdf", "exam_year": 2023, "question_no": "1", "question_type": "essay", "page_1based": 1, "points": 10.0, "points_source": "explicit", "mapped_kc_id": "u_calc.u01.t01.s1", "mapping_confidence": 0.9, "confidence_tier": "high", "mapping_source": "deterministic_bm25", "quote_snippet": "int"},
        ],
    )
    ov = compute_exam_overlay(scope_kind="atlas_subject", scope_id="u_calc", set_id=sid, mode="user_set_only", store=store)
    csv_bytes = render_exam_set_csv(
        store.get_set_summary(sid),
        store.list_all_set_evidence(sid),
        store.get_ocr_needed_pages_for_set(sid),
        members=store.get_set_members(sid),
    )
    rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    assert ov["guardrails"]["small_sample_warning"] is False
    assert ov["guardrails"]["ocr_question_count"] == 3
    assert "小样本警示" not in rows[-1][-1]
    assert "OCR复核=3" in rows[-1][8]


@pytest.mark.asyncio
async def test_rag_tool_rejects_invalid_doc_role_and_handles_none_extra_kwargs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rag = RAGTool()
    bad = await rag.execute(query="test", kb_name="any_kb", doc_role="bogus_pool")
    assert bad.success is False
    assert bad.metadata["error_type"] == "invalid_doc_role"

    kb_dir = tmp_path / "kb_scoped"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "doc.md").write_text("hello world", encoding="utf-8")

    async def _fake_rag_search(**_kwargs):
        return {
            "query": "hello",
            "sources": [{"source": "doc.md", "document_key": "doc.md", "content": "hello world", "evidence_text": "hello world"}],
            "content": "hello world",
            "answer": "hello world",
            "provider": "document_ir",
        }

    monkeypatch.setattr("deeptutor.tools.rag_tool.rag_search", _fake_rag_search)
    res = await rag._scoped_text_search(
        query="hello",
        kb_name="kb_scoped",
        kb_dir=kb_dir,
        selectors={"source_path": "doc.md"},
        event_sink=None,
        vision_supported=False,
        extra_kwargs=None,
    )
    assert res.success is True


@pytest.mark.asyncio
async def test_native_kb_files_and_scope_prevent_same_basename_role_collision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exact relpath -> ir_source_meta.doc_role -> unambiguous basename only."""
    from deeptutor.services.rag.document_tools import native_kb_files

    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "basename_collision_kb"
    raw_dir = kb_dir / "raw"
    (raw_dir / "sub").mkdir(parents=True)
    (raw_dir / "a").mkdir(parents=True)
    (raw_dir / "b").mkdir(parents=True)

    hub = DocumentHub.for_kb(kb_dir)
    pub: list[str] = []

    def _add(rel: str, text: str, *, hub_role: str | None = None) -> str:
        fp = raw_dir / rel
        fp.write_text(text, encoding="utf-8")
        did = hub.register(
            fp,
            filename=rel,
            extraction=Extraction(units=(text,), unit="page", extractor="fixture"),
        )
        hub.mount_kb(did, kb_dir.name)
        if hub_role is not None:
            with hub.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "INSERT OR REPLACE INTO ir_source_meta VALUES(?, ?)",
                    (did, json.dumps({"doc_role": hub_role})),
                )
        pub.append(did)
        return did

    # Root notes.md is syllabus in metadata.json; sub/notes.md is past_exam in hub meta only.
    _add("notes.md", "root notes")
    d_sub_notes = _add("sub/notes.md", "sub exam paper", hub_role="past_exam")
    # Root readme.md is syllabus in metadata.json; sub/readme.md has no stored or hub role -> textbook.
    _add("readme.md", "root readme")
    _add("sub/readme.md", "sub readme")
    # Sibling subfolder same basename with distinct stored roles.
    _add("a/handout.md", "folder a handout")
    _add("b/handout.md", "folder b exam")
    # Unambiguous legacy basename-only hub entry matched against metadata.json relpath.
    _add("legacy_only.md", "legacy single file")

    (kb_dir / "metadata.json").write_text(
        json.dumps(
            {
                "document_roles": {
                    "notes.md": "syllabus",
                    "readme.md": "syllabus",
                    "a/handout.md": "slides",
                    "b/handout.md": "past_exam",
                    "archived/legacy_only.md": "syllabus",
                },
                "document_role_sources": {
                    "notes.md": "manual",
                    "readme.md": "manual",
                    "a/handout.md": "manual",
                    "b/handout.md": "manual",
                    "archived/legacy_only.md": "manual",
                },
            }
        ),
        encoding="utf-8",
    )
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": pub}),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeptutor.services.rag.native_search.assigned_reading_material_ids", lambda: None)

    resource = SimpleNamespace(base_dir=base_dir, name=kb_dir.name)
    res = await native_kb_files(resource, "list", {"language": "en"})
    assert res is not None
    roles = res.metadata["document_roles"]
    assert roles["notes.md"] == "syllabus"
    assert roles["sub/notes.md"] == "past_exam"
    assert roles["readme.md"] == "syllabus"
    assert roles["sub/readme.md"] == "textbook"
    assert roles["a/handout.md"] == "slides"
    assert roles["b/handout.md"] == "past_exam"
    assert roles["legacy_only.md"] == "syllabus"

    # Verify RetrievalScope physical filtering agrees (sub/notes.md is past_exam, NOT syllabus)
    from deeptutor.services.rag.native_search import registered_scope

    reg = registered_scope(base_dir, kb_dir.name, "llamaindex", {"doc_role": "past_exam"})
    assert reg is not None
    r_hub, r_scope, _ = reg
    past_docs = scoped_documents(r_hub, r_scope)
    assert d_sub_notes in past_docs
    assert {info["filename"] for info in past_docs.values()} == {"sub/notes.md", "b/handout.md"}


def test_course_named_and_demonstrative_broad_exam_queries_anti_dilution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Course-named & demonstrative broad queries must stay 100% in exam_target (0 textbook slices)."""
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "course_named_anti_dilution"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)

    hub = DocumentHub.for_kb(kb_dir)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    pub: list[str] = []

    def _reg(filename: str, role: str, pages: tuple[str, ...]) -> str:
        fp = raw_dir / filename
        fp.write_text(pages[0], encoding="utf-8")
        did = hub.register(
            fp,
            filename=filename,
            extraction=Extraction(
                units=pages,
                unit="page",
                extractor="fixture",
                outline=(OutlineEntry(1, "第一章 线性表", 1),),
            ),
        )
        hub.mount_kb(did, kb_dir.name)
        set_kb_document_role(kb_dir, filename, role, manual=True, doc_id=did)
        fts.replace_chunks(
            kb_id=kb_dir.name,
            doc_id=did,
            revision="1",
            chunks=((r["chunk_id"], r["locator"], r["text"]) for r in hub.iter_chunks(did)),
        )
        pub.append(did)
        return did

    # Notice: syllabus body intentionally does NOT repeat the course name "数据结构" or "这门课"!
    ds_syl_id = _reg(
        "数据结构考试大纲.pdf",
        "syllabus",
        (
            "第一章 线性表：单链表逆置、顺序栈与循环队列。",
            "第二章 树与二叉树：哈夫曼树与带权路径长度WPL。",
        ),
    )
    _reg(
        "操作系统考试大纲.pdf",
        "syllabus",
        ("第一章 进程调度：时间片轮转与死锁避免。",),
    )
    _reg("2024期末真题.pdf", "past_exam", ("1. 构造哈夫曼树并计算WPL。（15分）",))
    # 400-page textbook stuffed with the course name & framing terms to maximize dilution pressure
    book_pages = tuple(
        f"数据结构厚教材第{p}页：这门课本课程数据结构考试范围与考纲重点全景背景介绍（噪声页{p}）。"
        for p in range(1, 401)
    )
    book_id = _reg("数据结构400页厚教材.pdf", "textbook", book_pages)
    slides_id = _reg(
        "数据结构讲义.pptx",
        "slides",
        ("扩展专题：斐波那契堆的摊还分析与势能函数证明。",),
    )

    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": pub}),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeptutor.services.rag.native_search.assigned_reading_material_ids", lambda: None)

    # 1. Course-named query -> prioritizes filename-matched syllabus, 0 textbook slices
    for query in ("数据结构考试范围有哪些？", "数据结构课程的考纲重点是什么？"):
        res = asyncio.run(
            search_registered(base_dir, kb_dir.name, query, "llamaindex", {"top_k": 5, "lexical_only": True})
        )
        assert res is not None
        assert res["pool_isolation"]["mode"] == "auto_exam_target"
        assert res["pool_isolation"]["fallback_used"] is False
        assert res["sources"]
        assert res["sources"][0]["doc_id"] == ds_syl_id
        assert all(src["doc_role"] in EXAM_TARGET_ROLES for src in res["sources"])
        assert all(src["doc_id"] != book_id for src in res["sources"])

    # 2. Demonstrative broad queries -> stripped cleanly to overview, 0 textbook slices
    for query in (
        "这门课考纲重点是什么？",
        "本课程的考试范围有哪些？",
        "该课程考什么？",
        "本科目考试重点有哪些？",
        "这科考纲范围是什么？",
        "What is covered in this course syllabus?",
    ):
        res = asyncio.run(
            search_registered(base_dir, kb_dir.name, query, "llamaindex", {"top_k": 5, "lexical_only": True})
        )
        assert res is not None
        assert res["pool_isolation"]["mode"] == "auto_exam_target", f"Failed isolation for {query!r}"
        assert res["pool_isolation"]["fallback_used"] is False
        assert res["sources"]
        assert all(src["doc_role"] in EXAM_TARGET_ROLES for src in res["sources"])
        assert all(src["doc_id"] != book_id for src in res["sources"])

    # 3. Genuine out-of-target topic queries (even when prefixed by course name) STILL gracefully fall back
    for query in ("考纲里有没有斐波那契堆？", "数据结构考纲里有没有斐波那契堆？"):
        res = asyncio.run(
            search_registered(base_dir, kb_dir.name, query, "llamaindex", {"top_k": 5, "lexical_only": True})
        )
        assert res is not None
        assert res["pool_isolation"]["mode"] == "auto_exam_target_fallback_all"
        assert res["pool_isolation"]["fallback_used"] is True
        assert any(src["doc_id"] == slides_id for src in res["sources"])


def test_csv_small_sample_year_note_and_english_exam_parsing(tmp_path: Path) -> None:
    """Verify CSV small-sample note reports paper+year counts and English exams parse deterministically."""
    from deeptutor.services.exam_heatmap.exam_weight_analyzer import _segment_text_exam

    # 1. CSV summary note explicitly states paper count + distinct year count (e.g. 3套/1年)
    gr_same_year = compute_exam_guardrails(paper_count=3, distinct_years=[2024])
    assert gr_same_year["small_sample_warning"] is True
    csv_bytes = render_exam_ledger_csv(
        [
            {
                "exam_year": 2024,
                "paper": "2024_a.pdf",
                "question_no": "1",
                "question_type": "essay",
                "points": 10.0,
                "points_source": "explicit",
                "anchor_title": "Graphs",
                "confidence": 0.9,
                "ocr_review_required": False,
                "page_1based": 1,
                "quote_snippet": "Dijkstra",
            }
        ],
        total_points=10.0,
        share_pct_sum=100.0,
        guardrails=gr_same_year,
    )
    parsed_csv = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
    assert "小样本警示(3套/1年)" in parsed_csv[-1][-1]

    # 2. English exam paper segmentation: Part/Section headers, Question/Problem/Q prefixes, pts/points/marks
    en_exam = "\n".join(
        [
            "CS201 Final Exam 2024 (Total Score: 100 points, Time Allowed: 120 minutes)",
            "Part I: Multiple Choice (5 pts each)",
            "1. What is the worst-case time complexity of quicksort? A. O(n) B. O(n^2)",
            "Q2. Which structure uses FIFO ordering? A. Stack B. Queue",
            "Section II: Short Answer (10 points per question)",
            "Question 3: Explain the non-negative edge weight precondition of Dijkstra's algorithm.",
            "Part III: Free Response",
            "Problem 4 (15 points): Prove that every connected graph has a spanning tree.",
            "Part 1 of the proof uses mathematical induction on the number of vertices.",
            "5. Compute the shortest path tree from vertex s. [12 marks]",
            "6. Given 5 points in the plane, compute the convex hull.",
        ]
    )
    qs = _segment_text_exam(en_exam)
    assert len(qs) == 6
    assert (qs[0].question_no, qs[0].question_type, qs[0].points, qs[0].points_source) == (
        "1",
        "choice",
        5.0,
        "section_header",
    )
    assert (qs[1].question_no, qs[1].question_type, qs[1].points, qs[1].points_source) == (
        "2",
        "choice",
        5.0,
        "section_header",
    )
    assert (qs[2].question_no, qs[2].question_type, qs[2].points, qs[2].points_source) == (
        "3",
        "essay",
        10.0,
        "section_header",
    )
    assert (qs[3].question_no, qs[3].question_type, qs[3].points, qs[3].points_source) == (
        "4",
        "essay",
        15.0,
        "explicit",
    )
    # Prose starting with "Part 1 of the proof" must stay attached to Problem 4, NOT split as a section!
    assert "Part 1 of the proof" in qs[3].text
    assert (qs[4].question_no, qs[4].question_type, qs[4].points, qs[4].points_source) == (
        "5",
        "essay",
        12.0,
        "explicit",
    )
    # "Given 5 points in the plane" must NOT be misread as 5.0 explicit points!
    assert (qs[5].question_no, qs[5].question_type, qs[5].points, qs[5].points_source) == (
        "6",
        "essay",
        10.0,
        "inferred_default",
    )

    # 3. End-to-end analyze_kb_exam_weights on English syllabus + English past exams
    kb_dir = tmp_path / "en_algorithms_kb"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    (raw_dir / "Algorithms_Syllabus.md").write_text(
        "\n".join(
            [
                "# Algorithms Course Syllabus",
                "Chapter 1 Sorting and Order Statistics",
                "1.1 Quicksort and Heapsort",
                "Chapter 2 Shortest Paths",
                "2.1 Dijkstra Algorithm and Spanning Trees",
            ]
        ),
        encoding="utf-8",
    )
    for yr in (2022, 2023, 2024):
        (raw_dir / f"{yr}_Algorithms_Final_Exam.md").write_text(
            "\n".join(
                [
                    f"Algorithms Final Exam {yr}",
                    "Part I: Multiple Choice (5 pts each)",
                    "1. What is the worst-case time complexity of Quicksort and Heapsort?",
                    "Part II: Proofs (15 points each)",
                    "Question 2: Prove correctness of Dijkstra algorithm on graphs with non-negative weights.",
                ]
            ),
            encoding="utf-8",
        )

    en_analysis = analyze_kb_exam_weights(kb_dir)
    assert en_analysis["anchor_source"] == "custom_syllabus"
    assert en_analysis["total_papers"] == 3
    assert en_analysis["total_questions"] == 6
    assert en_analysis["total_points"] == pytest.approx(60.0)
    assert en_analysis["share_pct_sum"] == 100.0
    assert en_analysis["guardrails"]["small_sample_warning"] is False


@pytest.mark.asyncio
async def test_sub_basename_role_never_hijacks_root_sibling_hub_sync_or_toc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Subfolder roles must never hijack root/sibling-folder docs, hub sync, or TOC fallback; concurrent writes must not drop."""
    from concurrent.futures import ThreadPoolExecutor

    from deeptutor.knowledge.doc_roles import sync_doc_role_to_hub
    from deeptutor.services.rag.document_tools import native_kb_files
    from deeptutor.services.rag.native_search import registered_scope

    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "strict_basename_kb"
    raw_dir = kb_dir / "raw"
    (raw_dir / "sub").mkdir(parents=True)
    (raw_dir / "b").mkdir(parents=True)

    hub = DocumentHub.for_kb(kb_dir)
    pub: list[str] = []

    def _add(rel: str, text: str, *, hub_role: str | None = None) -> str:
        fp = raw_dir / rel
        fp.write_text(text, encoding="utf-8")
        did = hub.register(
            fp,
            filename=rel,
            extraction=Extraction(units=(text,), unit="page", extractor="fixture"),
        )
        hub.mount_kb(did, kb_dir.name)
        if hub_role is not None:
            with hub.connect() as conn:
                conn.execute("BEGIN IMMEDIATE")
                conn.execute(
                    "INSERT OR REPLACE INTO ir_source_meta VALUES(?, ?)",
                    (did, json.dumps({"doc_role": hub_role})),
                )
        pub.append(did)
        return did

    # Root notes.md is textbook in hub meta (NOT in metadata.json); only sub/notes.md is syllabus in metadata.json.
    _add("notes.md", "root textbook notes", hub_role="textbook")
    _add("sub/notes.md", "sub syllabus notes", hub_role="syllabus")
    # b/other.md has no stored role; metadata.json only has a/other.md -> past_exam (different directory!).
    d_b_other = _add("b/other.md", "folder b textbook")

    (kb_dir / "metadata.json").write_text(
        json.dumps(
            {
                "document_roles": {
                    "sub/notes.md": "syllabus",
                    "a/other.md": "past_exam",
                },
                "document_role_sources": {
                    "sub/notes.md": "manual",
                    "a/other.md": "manual",
                },
            }
        ),
        encoding="utf-8",
    )
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": pub}),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeptutor.services.rag.native_search.assigned_reading_material_ids", lambda: None)

    # 1. scoped_documents must NOT hijack root notes.md into syllabus or b/other.md into past_exam
    reg_syl = registered_scope(base_dir, kb_dir.name, "native", {"doc_role": "syllabus"})
    assert reg_syl is not None
    syl_docs = scoped_documents(reg_syl[0], reg_syl[1])
    assert {info["filename"] for info in syl_docs.values()} == {"sub/notes.md"}

    reg_pe = registered_scope(base_dir, kb_dir.name, "native", {"doc_role": "past_exam"})
    assert reg_pe is not None
    assert scoped_documents(reg_pe[0], reg_pe[1]) == {}

    # 2. native_kb_files agrees identically
    res_list = await native_kb_files(SimpleNamespace(base_dir=base_dir, name=kb_dir.name), "list", {"language": "en"})
    assert res_list is not None
    assert res_list.metadata["document_roles"] == {
        "notes.md": "textbook",
        "sub/notes.md": "syllabus",
        "b/other.md": "textbook",
    }

    # 3. sync_doc_role_to_hub must NOT overwrite b/other.md when syncing a/other.md
    assert sync_doc_role_to_hub(kb_dir, "a/other.md", "past_exam") == 0
    with hub.connect(read_only=True) as conn:
        row = conn.execute("SELECT metadata_json FROM ir_source_meta WHERE doc_id = ?", (d_b_other,)).fetchone()
    parsed_b_meta = json.loads(row["metadata_json"]) if row is not None and row["metadata_json"] else {}
    assert parsed_b_meta.get("doc_role") is None

    # 4. syllabus_anchor hub outline fallback must NOT leak exams/ch1.pdf outline into books/ch1.pdf,
    #    and corrupt PDFs must degrade gracefully without crashing analysis.
    toc_kb = tmp_path / "toc_isolation_kb"
    (toc_kb / "raw" / "exams").mkdir(parents=True)
    (toc_kb / "raw" / "books").mkdir(parents=True)
    (toc_kb / "raw" / "exams" / "ch1.pdf").write_bytes(b"corrupt-exam-pdf")
    (toc_kb / "raw" / "books" / "ch1.pdf").write_bytes(b"corrupt-book-pdf")
    hub2 = DocumentHub.for_kb(toc_kb)
    did_ex = hub2.register(
        toc_kb / "raw" / "exams" / "ch1.pdf",
        filename="exams/ch1.pdf",
        extraction=Extraction(units=("exam q",), unit="page", extractor="fixture"),
    )
    hub2.mount_kb(did_ex, toc_kb.name)
    with hub2.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            "INSERT OR REPLACE INTO ir_source_meta VALUES(?, ?)",
            (
                did_ex,
                json.dumps(
                    {
                        "doc_role": "past_exam",
                        "outline": [
                            {"level": 1, "title": "PAST EXAM OUTLINE LEAK 1", "locator": 1},
                            {"level": 1, "title": "PAST EXAM OUTLINE LEAK 2", "locator": 2},
                        ],
                    }
                ),
            ),
        )
    tree = build_syllabus_anchor_tree(
        toc_kb,
        roles_by_file={"exams/ch1.pdf": "past_exam", "books/ch1.pdf": "textbook"},
    )
    assert all("PAST EXAM OUTLINE LEAK" not in item.title for item in tree.items)
    corrupt_analysis = analyze_kb_exam_weights(
        toc_kb,
        roles_by_file={"exams/ch1.pdf": "past_exam", "books/ch1.pdf": "textbook"},
    )
    assert corrupt_analysis["guardrails"]["ocr_review_required"] is True

    # 5. Concurrent set_kb_document_role updates on same-basename nested files lose 0 writes
    conc_kb = tmp_path / "concurrent_roles_kb"
    (conc_kb / "raw").mkdir(parents=True)
    nested_files = [f"dir_{i}/notes.md" for i in range(12)]
    for rel in nested_files:
        p = conc_kb / "raw" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(rel, encoding="utf-8")
    cycle = ["syllabus", "past_exam", "slides", "textbook"]
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = [pool.submit(set_kb_document_role, conc_kb, rel, cycle[i % 4]) for i, rel in enumerate(nested_files)]
        for fut in futs:
            fut.result()
    stored_r, stored_s = load_stored_document_roles(conc_kb)
    assert len(stored_r) == 12
    for i, rel in enumerate(nested_files):
        assert stored_r[rel] == cycle[i % 4]
        assert stored_s[rel] == "manual"


def test_cjk_terms_course_prefixed_topics_and_english_midterm_anti_dilution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CJK terms containing 里/中 stay intact; course-prefixed in-syllabus topics & English midterm queries stay in exam_target."""
    from deeptutor.knowledge.doc_roles import is_exam_target_query, strip_exam_intent_framing

    # 1. CJK terms with 里/中 must never be mangled by framing stripping
    for query, expected in [
        ("拉格朗日中值定理是考纲重点吗？", "拉格朗日中值定理"),
        ("傅里叶变换考纲要求是什么？", "傅里叶变换"),
        ("二叉树中序遍历考纲里有没有？", "二叉树中序遍历"),
        ("中心极限定理考频高吗？", "中心极限定理"),
        ("考纲里有没有中断处理？", "中断处理"),
        ("欧几里得算法在考纲范围吗？", "欧几里得算法"),
        ("Data Structures midterm guide scope", "Data Structures"),
        ("Data Structures midterm scope", "Data Structures"),
    ]:
        assert is_exam_target_query(query) is True, f"Missed exam intent on {query!r}"
        assert strip_exam_intent_framing(query) == expected

    # 2. Live search_registered isolation against a noisy textbook
    base_dir = tmp_path / "knowledge_bases"
    kb_dir = base_dir / "cjk_bilingual_anti_dilution"
    raw_dir = kb_dir / "raw"
    raw_dir.mkdir(parents=True)
    hub = DocumentHub.for_kb(kb_dir)
    fts = DocumentFtsIndex(hub.reading_dir / "doc_fts.sqlite3")
    pub: list[str] = []

    def _reg(filename: str, role: str, pages: tuple[str, ...]) -> str:
        fp = raw_dir / filename
        fp.write_text(pages[0], encoding="utf-8")
        did = hub.register(
            fp,
            filename=filename,
            extraction=Extraction(
                units=pages,
                unit="page",
                extractor="fixture",
                outline=(OutlineEntry(1, "Ch1", 1),),
            ),
        )
        hub.mount_kb(did, kb_dir.name)
        set_kb_document_role(kb_dir, filename, role, manual=True, doc_id=did)
        fts.replace_chunks(
            kb_id=kb_dir.name,
            doc_id=did,
            revision="1",
            chunks=((r["chunk_id"], r["locator"], r["text"]) for r in hub.iter_chunks(did)),
        )
        pub.append(did)
        return did

    ds_syl = _reg(
        "数据结构考试大纲.pdf",
        "syllabus",
        (
            "第一章 树与二叉树：二叉树中序遍历、哈夫曼树与带权路径长度WPL。",
            "第二章 数学基础：傅里叶变换、拉格朗日中值定理与中心极限定理。",
        ),
    )
    en_syl = _reg(
        "Data_Structures_Syllabus.pdf",
        "syllabus",
        ("Unit 1: Sorting and Quicksort.", "Unit 2: Shortest Paths and Dijkstra Algorithm."),
    )
    book = _reg(
        "数据结构400页厚教材.pdf",
        "textbook",
        tuple(
            f"厚教材第{p}页：CS201 数据结构 哈夫曼树 傅里叶变换 拉格朗日中值定理 Data Structures 噪声{p}。"
            for p in range(1, 61)
        ),
    )
    slides = _reg("拓展讲义.pptx", "slides", ("斐波那契堆摊还分析与势能函数。",))
    (kb_dir / "doc-ir-index.json").write_text(
        json.dumps({"schema": "lucern.doc-ir.v1", "ready": True, "documents": pub}),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeptutor.services.rag.native_search.assigned_reading_material_ids", lambda: None)

    for q, expected_doc in [
        ("数据结构考纲里有没有哈夫曼树？", ds_syl),
        ("CS201 数据结构考试范围", ds_syl),
        ("傅里叶变换考纲要求是什么？", ds_syl),
        ("拉格朗日中值定理是考纲重点吗？", ds_syl),
        ("Data Structures 考纲重点", en_syl),
        ("Data Structures midterm guide scope", en_syl),
        ("Data Structures midterm scope", en_syl),
    ]:
        res = asyncio.run(
            search_registered(base_dir, kb_dir.name, q, "native", {"top_k": 5, "lexical_only": True})
        )
        assert res is not None
        assert res["pool_isolation"]["mode"] == "auto_exam_target", f"Failed isolation for {q!r}"
        assert res["pool_isolation"]["fallback_used"] is False
        assert res["sources"]
        assert res["sources"][0]["doc_id"] == expected_doc
        assert all(src["doc_role"] in EXAM_TARGET_ROLES for src in res["sources"])
        assert all(src["doc_id"] != book for src in res["sources"])

    # Out-of-target course-prefixed topic STILL falls back gracefully
    fb = asyncio.run(
        search_registered(
            base_dir,
            kb_dir.name,
            "数据结构考纲里有没有斐波那契堆？",
            "native",
            {"top_k": 5, "lexical_only": True},
        )
    )
    assert fb is not None
    assert fb["pool_isolation"]["mode"] == "auto_exam_target_fallback_all"
    assert fb["pool_isolation"]["fallback_used"] is True
    assert any(src["doc_id"] == slides for src in fb["sources"])


def test_english_roman_subparts_two_column_pdf_and_multiline_mcq_segmentation() -> None:
    """Roman subparts (i)/ii)), imperative Part 1: subparts, 2-col English PDFs, and multi-line MCQs parse cleanly."""
    from deeptutor.services.exam_heatmap.exam_weight_analyzer import _segment_text_exam
    from deeptutor.services.exam_heatmap.pdf_segmenter import (
        PdfExamSegmenter,
        flush_open_question_state,
    )
    from deeptutor.services.pdf_backend.types import PdfRect, TextBlock

    # 1. Roman subparts & imperative Part N: subparts stay attached to their parent questions
    subparts_exam = "\n".join(
        [
            "Part I: Free Response (20 points each)",
            "Question 2 (20 points): Consider the function f(x) = x^3 - 3x.",
            "i) Prove that f has a local minimum at x = 1.",
            "ii) Compute the integral from 0 to 2 of f(x) dx.",
            "Problem 3 (15 points): Let G be a directed graph.",
            "Part 1: Prove that BFS finds shortest paths in unweighted graphs.",
            "Part 2: Analyze the runtime complexity.",
        ]
    )
    qs = _segment_text_exam(subparts_exam)
    assert len(qs) == 2
    assert qs[0].question_no == "2" and qs[0].question_type == "essay" and qs[0].points == 20.0
    assert "i) Prove that f has a local minimum" in qs[0].text
    assert "ii) Compute the integral" in qs[0].text
    assert qs[1].question_no == "3" and qs[1].question_type == "essay" and qs[1].points == 15.0
    assert "Part 1: Prove that BFS" in qs[1].text
    assert "Part 2: Analyze the runtime complexity" in qs[1].text

    # 2. Multi-line MCQ choices A./B. and (a)/(b)/(c) infer choice type
    mcq_ab = _segment_text_exam("1. Consider the following options:\nA. O(n)\nB. O(n^2)\n")
    assert len(mcq_ab) == 1 and mcq_ab[0].question_type == "choice"
    mcq_abc = _segment_text_exam("1. Which sort is stable?\n(a) Quicksort\n(b) Merge sort\n(c) Heapsort\n")
    assert len(mcq_abc) == 1 and mcq_abc[0].question_type == "choice"

    # 3. Two-column English PDF via PdfExamSegmenter.process_page preserves cross-column Roman subparts
    class _TwoColEnglishPage:
        rect = PdfRect(0.0, 0.0, 600.0, 800.0)

        def __init__(self, blks: list[TextBlock]) -> None:
            self._blocks = blks

        def extract_text(self) -> str:
            return "\n".join(b.text for b in self._blocks)

        def ocr_signals(self) -> dict[str, float]:
            return {
                "full_page_image_flag": 0.0,
                "image_area_ratio": 0.0,
                "missing_tounicode_font_ratio": 0.0,
            }

        def text_blocks(self) -> list[TextBlock]:
            return self._blocks

    blocks = [
        TextBlock(text="Part I: Multiple Choice (5 pts each)", bbox=PdfRect(40, 80, 270, 110)),
        TextBlock(
            text="1. Complexity of binary search?\n(a) O(1)\n(b) O(log n)\n(c) O(n)",
            bbox=PdfRect(40, 120, 270, 200),
        ),
        TextBlock(
            text="2. Which implements LIFO?\nA) Queue  B) Stack  C) Heap",
            bbox=PdfRect(40, 220, 270, 300),
        ),
        TextBlock(
            text="Question 3 (12 points): Let G be a graph.\ni) Prove that every tree has n-1 edges.",
            bbox=PdfRect(40, 320, 270, 420),
        ),
        TextBlock(
            text="ii) Compute the minimum spanning tree weight.",
            bbox=PdfRect(330, 80, 560, 130),
        ),
        TextBlock(
            text="Part II: Short Answer (10 marks per question)",
            bbox=PdfRect(330, 150, 560, 190),
        ),
        TextBlock(
            text="4. Explain why Dijkstra requires non-negative edge weights.",
            bbox=PdfRect(330, 210, 560, 290),
        ),
        TextBlock(
            text="5. [15 pts] Design a dynamic programming algorithm for knapsack.",
            bbox=PdfRect(330, 310, 560, 400),
        ),
    ]
    seg = PdfExamSegmenter(reading_store=None, use_offline_ocr_if_available=False)
    state: dict[str, object] = {}
    outcome, flushed = seg.process_page(
        _TwoColEnglishPage(blocks),
        page_1based=1,
        material_id=None,
        manifest=None,
        state=state,
    )
    last = flush_open_question_state(state)
    if last is not None:
        flushed.append(last)
    assert outcome.page_status == "done"
    assert len(flushed) == 5
    assert flushed[2].question_no == "3"
    assert "i) Prove that every tree has n-1 edges." in flushed[2].text
    assert "ii) Compute the minimum spanning tree weight." in flushed[2].text
    assert (flushed[3].question_no, flushed[3].points, flushed[3].points_source) == ("4", 10.0, "section_header")
    assert (flushed[4].question_no, flushed[4].points, flushed[4].points_source) == ("5", 15.0, "explicit")

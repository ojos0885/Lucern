"""Batch F2 Track D regression tests for Personal Wiki compiler & router."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import wiki as wiki_router
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.wiki.compiler import (
    _truncate_latex_safe,
    compile_page_deterministic,
    get_wiki_page_detail,
    get_wiki_tree,
)
from deeptutor.services.wiki.paths import book_folder_slug
from deeptutor.services.wiki.sanitizer import check_latex_delimiters_balanced
from deeptutor.services.wiki.schema import ensure_wiki_schema


def _create_notebook_entries_table(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS notebook_entries (
               id TEXT PRIMARY KEY,
               question TEXT NOT NULL,
               knowledge_point_id TEXT DEFAULT '',
               material_id TEXT DEFAULT '',
               material_title TEXT DEFAULT '',
               section_title TEXT DEFAULT '',
               confidence REAL DEFAULT 0.5,
               is_correct INTEGER DEFAULT 0,
               updated_at REAL DEFAULT 0.0
           )"""
    )


def _create_cognition_kcs_table(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS cognitive_kcs (
               kc_id TEXT PRIMARY KEY,
               workspace_id TEXT NOT NULL,
               user_id TEXT NOT NULL,
               display_name TEXT NOT NULL
           )"""
    )


class _FakeReadingStore:
    def __init__(self, manifests, outlines=None, kc_links=None) -> None:
        self._manifests = manifests
        self._outlines = outlines or {}
        self._kc_links = kc_links or {}

    def list_materials(self):
        return list(self._manifests)

    def outline(self, material_id: str):
        return list(self._outlines.get(material_id, ()))

    def _state_path(self, material_id: str, kind: str) -> Path:
        return self._kc_links.get((material_id, kind), Path("__missing__"))


def test_truncate_latex_safe_preserves_delimiters() -> None:
    sample_inline = (
        "计算极限并验证其在零点处的连续性："
        + "这是一段前置说明文字用于把公式推到截断边界附近，" * 2
        + "$\\lim_{x \\to 0} \\frac{\\sin(ax)}{x} = a$，然后继续讨论边界情形与反例。"
    )
    truncated = _truncate_latex_safe(sample_inline, max_len=90)
    ok, reason = check_latex_delimiters_balanced(truncated)
    assert ok, f"Unbalanced inline math after truncation: {reason} -> {truncated!r}"
    assert truncated.endswith("…")

    sample_display = (
        "请推导下列定积分公式的收敛区间与误差估计："
        "前置文字补充说明" * 4
        + "$$\\int_{0}^{\\infty} e^{-x^2} \\cos(tx)\\,dx = \\frac{\\sqrt{\\pi}}{2} e^{-t^2/4}$$"
        + " 后续说明文字。"
    )
    truncated_disp = _truncate_latex_safe(sample_display, max_len=90)
    ok_d, reason_d = check_latex_delimiters_balanced(truncated_disp)
    assert ok_d, f"Unbalanced display math after truncation: {reason_d} -> {truncated_disp!r}"

    sample_paren = (
        "证明如下不等式对任意正整数均成立，"
        "详细背景条件如下所述：" * 3
        + "\\(\\sum_{k=1}^{n} \\frac{1}{k^2} < 2 - \\frac{1}{n}\\) 并给出几何解释。"
    )
    truncated_p = _truncate_latex_safe(sample_paren, max_len=90)
    assert truncated_p.count("\\(") == truncated_p.count("\\)")

    # Short (<= max_len) malformed stems with unclosed or stray delimiters must also heal cleanly
    for bad_short in (
        "计算极限 $x \\to 0",
        "$x^2 + 1",
        "积分 $$\\int_0^1 x\\,dx",
        "公式 \\(a+b 和 \\) 混乱",
    ):
        healed = _truncate_latex_safe(bad_short, max_len=90)
        ok_s, reason_s = check_latex_delimiters_balanced(healed)
        assert ok_s, f"Short malformed stem remained unbalanced: {bad_short!r} -> {healed!r} ({reason_s})"


def test_errors_index_validates_allowlist_and_links_textbook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "wiki.db"
    wiki_root = tmp_path / "wiki"

    manifest = SimpleNamespace(
        material_id="mat_thomas_01",
        title="Thomas Calculus 14th",
        filename="Thomas_Calculus.pdf",
        unit_count=120,
        unit="page",
        source_hash="sha_thomas",
    )
    monkeypatch.setattr(
        "deeptutor.reading.store.ReadingStore",
        lambda: _FakeReadingStore([manifest]),
    )

    folder = book_folder_slug("Thomas Calculus 14th", "mat_thomas_01")
    long_math_q = (
        "设函数满足如下条件且在闭区间上连续可微，试求解极值并化简表达式 "
        "$$\\frac{d}{dx}\\int_{0}^{x^2} \\sin(t^2)\\,dt + \\lim_{h\\to 0}\\frac{f(x+h)-f(x)}{h}$$"
        " 并说明二阶导数符号。"
    )

    with open_sqlite(db_path, row_factory=None) as conn:
        ensure_wiki_schema(conn)
        _create_notebook_entries_table(conn)
        _create_cognition_kcs_table(conn)
        conn.execute(
            "INSERT INTO cognitive_kcs VALUES (?, 'default', 'local', ?)",
            ("kc_custom_99", "拉格朗日中值定理应用"),
        )
        conn.execute(
            """INSERT INTO notebook_entries
               (id, question, knowledge_point_id, material_id, material_title, section_title, is_correct, updated_at)
               VALUES ('e1', ?, 'u_calc.limit_def', 'mat_thomas_01', 'Thomas Calculus 14th', '', 0, 30.0)""",
            (long_math_q,),
        )
        conn.execute(
            """INSERT INTO notebook_entries
               (id, question, knowledge_point_id, material_id, material_title, section_title, is_correct, updated_at)
               VALUES ('e2', '求极限 $\\lim_{x\\to 0}\\frac{\\tan x}{x}$', 'sample.calculus.limit', 'mat_thomas_01', 'Thomas Calculus 14th', '', 0, 20.0)"""
        )
        conn.execute(
            """INSERT INTO notebook_entries
               (id, question, knowledge_point_id, material_id, material_title, section_title, is_correct, updated_at)
               VALUES ('e3', '验证中值点存在性', 'kc_custom_99', 'mat_thomas_01', 'Thomas Calculus 14th', '', 0, 10.0)"""
        )

        detail = compile_page_deterministic(
            conn, "errors/index", wiki_root=wiki_root
        )
        md = detail["compiled_md"]

        # Valid atlas KC emits canonical subjects/{sid}/{kc} wikilink
        assert "[[subjects/u_calc/u_calc.limit_def|" in md
        # Non-atlas sample.* and kc_* must NEVER emit raw [[sample.*]] or [[kc_*]]
        assert "[[sample." not in md
        assert "[[kc_" not in md
        assert "[[u_calc.limit_def]]" not in md
        # Readable Chinese names + owning authorized textbook wikilink
        assert "示例知识点（微积分 · 极限）" in md
        assert "拉格朗日中值定理应用" in md
        assert f"[[books/{folder}/_book|Thomas Calculus 14th]]" in md
        # Balanced LaTeX after truncation
        ok, reason = check_latex_delimiters_balanced(md)
        assert ok, f"Compiled errors/index has unbalanced LaTeX: {reason}"


def test_book_root_emits_wikilinks_exposes_level_and_recompiles_legacy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "wiki.db"
    wiki_root = tmp_path / "wiki"

    manifest = SimpleNamespace(
        material_id="mat_book_1",
        title="Linear Algebra Done Right",
        filename="ladr.pdf",
        unit_count=20,
        unit="page",
        source_hash="sha_ladr",
    )
    outlines = {
        "mat_book_1": [
            SimpleNamespace(locator=1, title="Chapter 1 Vector Spaces", level=1),
            SimpleNamespace(locator=1, title="1.1 Complex Numbers", level=2),
            SimpleNamespace(locator=4, title="1.1.1 Definition of Vector Space", level=3),
        ]
    }
    monkeypatch.setattr(
        "deeptutor.reading.store.ReadingStore",
        lambda: _FakeReadingStore([manifest], outlines=outlines),
    )

    folder = book_folder_slug("Linear Algebra Done Right", "mat_book_1")
    root_key = f"books/{folder}/_book"

    with open_sqlite(db_path, row_factory=None) as conn:
        ensure_wiki_schema(conn)
        detail = compile_page_deterministic(conn, root_key, wiki_root=wiki_root)
        md = detail["compiled_md"]
        assert "](books/" not in md
        assert f"[[books/{folder}/001_chapter-1-vector-spaces|Chapter 1 Vector Spaces]]" in md
        assert f"[[books/{folder}/002_1-1-complex-numbers|1.1 Complex Numbers]]" in md
        # Single-page range collapses p.1-1 -> p.1, multi-page uses en-dash p.1–3
        assert "`p.1-1`" not in md
        assert "(`p.1`)" in md
        assert "(`p.1–3`)" in md

        tree = get_wiki_tree(conn)
        assert len(tree["books"]) == 1
        secs = tree["books"][0]["sections"]
        assert [s["level"] for s in secs] == [1, 2, 3]
        assert secs[0]["locator_from"] == 1
        assert secs[1]["locator_to"] == 3

        # Legacy book_root file on disk containing "](books/" triggers auto-recompile on get_wiki_page_detail
        disk_path = wiki_root / "books" / folder / "_book.md"
        legacy_text = disk_path.read_text(encoding="utf-8").replace(
            f"[[books/{folder}/001_chapter-1-vector-spaces|Chapter 1 Vector Spaces]]",
            f"[Chapter 1 Vector Spaces](books/{folder}/001_chapter-1-vector-spaces)",
        )
        assert "](books/" in legacy_text
        disk_path.write_text(legacy_text, encoding="utf-8")

        recompiled = get_wiki_page_detail(conn, root_key, wiki_root=wiki_root)
        assert "](books/" not in recompiled["compiled_md"]
        assert (
            f"[[books/{folder}/001_chapter-1-vector-spaces|Chapter 1 Vector Spaces]]"
            in recompiled["compiled_md"]
        )


def test_wiki_tree_lazy_subject_id_hydration_and_router_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_path = tmp_path / "wiki.db"

    monkeypatch.setattr(
        "deeptutor.reading.store.ReadingStore",
        lambda: _FakeReadingStore([]),
    )

    with open_sqlite(db_path, row_factory=None) as conn:
        ensure_wiki_schema(conn)
        # Default cold-start tree keeps uncompiled subjects lightweight (pages == [])
        cold_tree = get_wiki_tree(conn)
        u_calc_cold = next(
            s for s in cold_tree["subjects"] if s["subject_id"] == "u_calc"
        )
        assert u_calc_cold["kc_count"] > 0
        assert u_calc_cold["pages"] == []

        # On-demand subject_id hydration loads ONLY that subject's unit/KC nodes
        lazy_tree = get_wiki_tree(conn, subject_id="u_calc")
        assert len(lazy_tree["subjects"]) == 1
        subj = lazy_tree["subjects"][0]
        assert subj["subject_id"] == "u_calc"
        assert len(subj["pages"]) == subj["kc_count"]
        assert subj["pages"][0]["page_key"].startswith("subjects/u_calc/")
        assert subj["pages"][0]["section_key"] != ""
        assert lazy_tree["books"] == []

        # International course also hydrates on demand
        intl_tree = get_wiki_tree(conn, subject_id="intl_ap_calc_bc")
        assert len(intl_tree["subjects"]) == 1
        assert intl_tree["subjects"][0]["subject_id"] == "intl_ap_calc_bc"
        assert len(intl_tree["subjects"][0]["pages"]) > 0

        # Non-allowlisted subject_id rejected
        with pytest.raises(ValueError, match="allowlist"):
            get_wiki_tree(conn, subject_id="sample")

    # Router integration check
    app = FastAPI()
    app.include_router(wiki_router.router, prefix="/api/wiki")
    monkeypatch.setattr(
        "deeptutor.services.wiki.schema.open_wiki_db",
        lambda *_a, **_kw: open_sqlite(db_path, row_factory=None),
    )
    monkeypatch.setattr(wiki_router, "_allowed_material_ids", lambda: None)

    client = TestClient(app)
    resp_ok = client.get("/api/wiki/tree", params={"subject_id": "u_calc"})
    assert resp_ok.status_code == 200
    payload = resp_ok.json()
    assert len(payload["subjects"]) == 1
    assert len(payload["subjects"][0]["pages"]) > 0

    resp_bad = client.get("/api/wiki/tree", params={"subject_id": "sample"})
    assert resp_bad.status_code == 400
    assert "allowlist" in json.dumps(resp_bad.json())

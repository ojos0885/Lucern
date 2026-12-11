from __future__ import annotations

import json
from pathlib import Path

import pytest

from deeptutor.eval.real_eval import _load_real_revlog_histories_with_meta
from deeptutor.reading.bilinks import (
    extract_outline_links_and_cards,
    query_unified_bilinks,
    stage_note_inline_outline_cards,
    stage_outline_node_to_fsrs_card,
    sync_note_outline_bilinks,
)
from deeptutor.reading.fts_index import ReadingFtsIndex
from deeptutor.reading.store import ReadingStore
from deeptutor.services.path_service import get_path_service
from deeptutor.services.session import get_sqlite_session_store


def _reset_path_service_for_tmp(monkeypatch: pytest.MonkeyPatch, tmp_dir: Path) -> None:
    data_root = tmp_dir / "data"
    data_root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("DEEPTUTOR_DATA_DIR", str(data_root))
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_dir))
    from deeptutor.multi_user import paths as mu_paths
    from deeptutor.services import session as sess_mod
    from deeptutor.services.path_service import PathService

    monkeypatch.setattr(mu_paths, "PROJECT_ROOT", tmp_dir, raising=False)
    monkeypatch.setattr(mu_paths, "ADMIN_WORKSPACE_ROOT", data_root, raising=False)
    monkeypatch.setattr(mu_paths, "USERS_ROOT", data_root / "users", raising=False)
    monkeypatch.setattr(mu_paths, "SYSTEM_ROOT", data_root / "system", raising=False)
    monkeypatch.setattr(mu_paths, "_path_services", {}, raising=False)
    monkeypatch.setattr(
        PathService, "_instance", PathService(workspace_root=data_root), raising=False
    )
    monkeypatch.setattr(sess_mod, "_sqlite_store", None, raising=False)


def test_codex_h03_and_r13_low04_cross_book_bilink_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """H03: [[BookA#p7]] MUST NEVER leak into BookB p.7; bare [p.7] stays in unbound_page_notes."""
    _reset_path_service_for_tmp(monkeypatch, tmp_path)
    ps = get_path_service()
    store = ReadingStore(ps.get_reading_dir())

    book_a_src = tmp_path / "prob_book.md"
    book_a_src.write_text(
        "# Probability\n\n" + "\n\n".join(f"Page {i} bayes" for i in range(1, 10)), encoding="utf-8"
    )
    book_b_src = tmp_path / "calc_book.md"
    book_b_src.write_text(
        "# Calculus\n\n" + "\n\n".join(f"Page {i} integral" for i in range(1, 10)), encoding="utf-8"
    )
    mat_a = store.ingest(book_a_src)
    mat_b = store.ingest(book_b_src)

    db_path = Path(get_sqlite_session_store().db_path)
    # Sync note linking explicitly to prob_book p.7 AND another note with bare [p.7]
    sync_note_outline_bilinks(
        db_path,
        doc_id="note_prob",
        title="Prob Study Notes",
        content="Important theorem from [[prob_book#p7]] about conditional expectation.",
    )
    sync_note_outline_bilinks(
        db_path,
        doc_id="note_bare",
        title="Unscoped Scratch Note",
        content="Re-read equation on [p.7] before midterm.",
    )

    res_a = query_unified_bilinks(
        db_path,
        material_id=mat_a.material_id,
        material_title=mat_a.title,
        locator=7,
    )
    res_b = query_unified_bilinks(
        db_path,
        material_id=mat_b.material_id,
        material_title=mat_b.title,
        locator=7,
    )

    # Book A MUST see note_prob in incoming_notes; Book B MUST NOT see note_prob!
    assert any(b["doc_id"] == "note_prob" for b in res_a["incoming_notes"])
    assert not any(b["doc_id"] == "note_prob" for b in res_b["incoming_notes"])
    # Bare [p.7] belongs in unbound_page_notes (not falsely bound to Book B)
    assert any(u["doc_id"] == "note_bare" for u in res_b["unbound_page_notes"])
    assert not any(b["doc_id"] == "note_bare" for b in res_b["incoming_notes"])


def test_v20_bilinks_scope_isolation_and_fsrs_revlog_validation(tmp_path: Path):
    db = tmp_path / "bi.sqlite3"
    sync_note_outline_bilinks(db, doc_id="b11", title="B11", content="See [[Acoustics#p11]]")
    sync_note_outline_bilinks(
        db, doc_id="b39", title="B39", content="See [[Acoustics#p39]] and [[Resonance]]"
    )
    sync_note_outline_bilinks(
        db, doc_id="a11", title="A11", content="See [[Optics#p11]] and [[Resonance]]"
    )
    sync_note_outline_bilinks(db, doc_id="loose", title="Loose", content="Check [p.11]")

    q = query_unified_bilinks(
        db, material_id="m_ac", material_title="Acoustics", locator=11, concept_query="Resonance"
    )
    assert [n["doc_id"] for n in q["incoming_notes"]] == ["b11"]
    assert [n["doc_id"] for n in q["book_wide_notes"]] == ["b39"]
    assert "a11" in [n["doc_id"] for n in q["concept_echo_notes"]]
    assert [n["doc_id"] for n in q["unbound_page_notes"]] == ["loose"]

    fp = tmp_path / "rev.json"
    fp.write_text(
        json.dumps(
            {
                "events": [
                    {"card_id": "c1", "ts": 1700000000, "rating": "1"},
                    {"card_id": "c1", "ts": 1700086400, "rating": "1"},
                    {"card_id": "c2", "ts": 1700000000, "rating": "ungraded"},
                    {"card_id": "c2", "ts": 1700086400, "rating": "99"},
                ]
            }
        ),
        encoding="utf-8",
    )
    hists, valid_cnt, rej_cnt, _rej = _load_real_revlog_histories_with_meta(fp)
    assert valid_cnt == 2
    assert rej_cnt == 2
    assert hists[0][0][1:] == (1, 0)


def test_outline_links_and_staged_note_cards(tmp_path: Path) -> None:
    md_book = tmp_path / "probability_guide.md"
    md_book.write_text(
        "# 第一章 条件概率与贝叶斯定理\n\n"
        "定理：贝叶斯定理描述了在观测到新证据后如何更新先验概率得到后验概率。"
        "贝叶斯定理广泛应用于统计推断与机器学习。贝叶斯定理是条件概率的核心推论。\n\n"
        "# 第二章 随机变量与方差\n\n"
        "定义：方差衡量随机变量偏离期望值的离散程度。方差越大表示波动越剧烈。方差满足线性缩放平方性质。\n",
        encoding="utf-8",
    )
    r_store = ReadingStore(tmp_path / "reading_store")
    mat = r_store.ingest(md_book)
    db = tmp_path / "bilinks.db"
    fts = ReadingFtsIndex(db_path=tmp_path / "fts.sqlite3")
    fts.sync_from_reading_store(r_store)

    note_a_body = (
        "# 概率论主干大纲\n"
        "- 贝叶斯定理 :: 后验概率等于似然乘以先验除以全概率 [p.1]\n"
        "- 参考深度推导见 [[方差性质]] 与 [[条件概率#p.1]]\n"
    )
    parsed = extract_outline_links_and_cards(note_a_body)
    assert any(link["target_raw"] == "方差性质" for link in parsed["links"])
    assert any(link["target_locator"] == 1 for link in parsed["links"])
    assert len(parsed["inline_cards"]) == 1

    sync_res = sync_note_outline_bilinks(
        db, doc_id="doc_bayes", title="贝叶斯定理", content=note_a_body
    )
    assert sync_res["links_indexed"] >= 2
    assert sync_res["inline_cards_detected"] == 1

    # Query from target note "方差性质": MUST discover incoming backlink from doc_bayes!
    incoming = query_unified_bilinks(
        db,
        doc_id="doc_var",
        doc_title="方差性质",
        content="见 [[贝叶斯定理]] [p.1]",
        fts_index=fts,
    )
    assert any(n["doc_id"] == "doc_bayes" for n in incoming["incoming_notes"])
    assert len(incoming["linked_passages"]) >= 1
    assert incoming["zero_llm_tokens"] is True

    # 3. RemNote-style 1-click Outline Node -> FSRS Card & Batch :: Note Cards -> CardInbox
    node_card = stage_outline_node_to_fsrs_card(
        db,
        heading="第一章 条件概率与贝叶斯定理",
        summary="后验概率由先验与似然共同更新",
        material_id=mat.material_id,
        material_title="概率论指南",
        locator=1,
    )
    assert node_card["draft_id"] != ""
    assert node_card["zero_llm_tokens"] is True

    batch_cards = stage_note_inline_outline_cards(
        db,
        doc_id="doc_bayes",
        doc_title="概率论主干大纲",
        content=note_a_body,
    )
    assert batch_cards["detected_count"] == 1
    assert batch_cards["created_count"] == 1

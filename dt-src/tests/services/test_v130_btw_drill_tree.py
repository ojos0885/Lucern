"""Comprehensive pytest suite for v1.3.0 Boost #2: In-Place Drill-Down Tree & Bidirectional Markdown Export.

Covers:
1. SQLite schema creation, CRUD, recursive subtree deletion, and session/workspace isolation.
2. 3-layer (and deeper) root->parent ancestor context assembly, sibling exclusion, math-safe truncation,
   strict char budget guard, depth advisory & hard depth cap.
3. Concurrent / duplicate node creation idempotency (explicit idempotency_key & natural sibling dedupe
   under ThreadPoolExecutor & asyncio.gather).
4. MathSafeStreamBuffer zero-bare-dollar streaming across split tokens + unclosed delimiter rescue.
5. Zero-LLM + metadata prerequisite concept extraction (2-4 KaTeX-safe pills).
6. Obsidian/Logseq bidirectional Markdown export (YAML frontmatter, page anchors `> [p.N] ...`,
   `[[Concept]]` wikilinks, subtree export, strict absolute path redaction, one-click Lucern Notebook save).
7. FastAPI router endpoints under /api/chat/btw/drill-tree/*.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.btw import router as btw_router
from deeptutor.services import btw_drill_tree as drill_svc
from deeptutor.services.notebook.service import NotebookManager
from deeptutor.services.session import btw_service


def _parse_sse(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines: list[str] = []
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                data_lines.append(line.split(":", 1)[1].strip())
        if data_lines:
            events.append((event_name, json.loads("\n".join(data_lines))))
    return events


def test_sqlite_schema_and_full_crud_with_subtree_cascade(tmp_path: Path) -> None:
    db = tmp_path / "drill.sqlite3"
    resolved = drill_svc.ensure_drill_tree_schema(db)
    assert resolved.is_file()

    # Create L0 root -> L1 child -> L2 grandchild + sibling L1
    root, created_root = drill_svc.create_drill_node(
        session_id="sess-1",
        workspace_id="ws-1",
        material_id="mat-calc",
        anchor_quote="在闭区间 [a, b] 上连续，在开区间 (a, b) 内可导",
        page_number=2,
        question="为什么拉格朗日中值定理要求闭区间连续、开区间可导？",
        answer_markdown="闭区间 $[a,b]$ 连续锁死端点不跳变，开区间 $(a,b)$ 可导确保内部处处有切线 $f'(\\xi)$。",
        action_kind="root",
        db_path=db,
    )
    assert created_root is True
    assert root.depth == 0
    assert root.page_number == 2
    assert 2 <= len(root.prereq_concepts) <= 4

    c1, created_c1 = drill_svc.create_drill_node(
        session_id="sess-1",
        workspace_id="ws-1",
        parent_id=root.node_id,
        anchor_quote="罗尔定理",
        question="什么是罗尔定理？",
        answer_markdown="当 $f(a)=f(b)$ 时，必存在 $\\xi\\in(a,b)$ 使 $f'(\\xi)=0$。",
        action_kind="prereq",
        db_path=db,
    )
    assert created_c1 is True
    assert c1.depth == 1
    assert c1.page_number == 2  # inherited from parent
    assert c1.material_id == "mat-calc"  # inherited from parent

    c1_1, created_c1_1 = drill_svc.create_drill_node(
        session_id="sess-1",
        workspace_id="ws-1",
        parent_id=c1.node_id,
        anchor_quote="f'(ξ)=0",
        question="举个罗尔定理失效的反例",
        answer_markdown="函数 $f(x)=|x|$ 在 $[-1,1]$ 上端点相等但在 $x=0$ 有尖点不可导。",
        action_kind="counterexample",
        db_path=db,
    )
    assert created_c1_1 is True
    assert c1_1.depth == 2

    c2, _ = drill_svc.create_drill_node(
        session_id="sess-1",
        workspace_id="ws-1",
        parent_id=root.node_id,
        anchor_quote="切线斜率",
        question="用更白话讲切线斜率",
        answer_markdown="就像汽车瞬时速度表在某一刻刚好指向全程平均速度。",
        action_kind="plain",
        db_path=db,
    )
    assert c2.depth == 1

    # Read & nested tree build
    listed = drill_svc.list_drill_nodes("sess-1", workspace_id="ws-1", db_path=db)
    assert [n.node_id for n in listed] == [root.node_id, c1.node_id, c1_1.node_id, c2.node_id]
    nested = drill_svc.build_nested_tree(listed)
    assert len(nested) == 1
    assert len(nested[0]["children"]) == 2
    assert len(nested[0]["children"][0]["children"]) == 1

    # Update node
    updated = drill_svc.update_drill_node(
        c2.node_id,
        answer_markdown="更新后的白话解释：全程平均 $60\\,\\text{km/h}$，途中必有瞬间表盘指向 $60$。",
        status="ok",
        db_path=db,
    )
    assert updated is not None
    assert "60" in updated.answer_markdown

    # Cross-session parent rejection
    with pytest.raises(ValueError, match="session/workspace"):
        drill_svc.create_drill_node(
            session_id="sess-other",
            workspace_id="ws-1",
            parent_id=root.node_id,
            question="cross session attempt",
            db_path=db,
        )

    # Delete subtree c1 removes c1 and c1_1, leaves root and c2 intact
    deleted = drill_svc.delete_drill_node(c1.node_id, session_id="sess-1", workspace_id="ws-1", db_path=db)
    assert deleted == 2
    remaining = drill_svc.list_drill_nodes("sess-1", workspace_id="ws-1", db_path=db)
    assert [n.node_id for n in remaining] == [root.node_id, c2.node_id]

    # Clear session
    cleared = drill_svc.clear_session_drill_tree("sess-1", workspace_id="ws-1", db_path=db)
    assert cleared == 2
    assert drill_svc.list_drill_nodes("sess-1", workspace_id="ws-1", db_path=db) == []


def test_three_layer_ancestor_context_assembly_budget_guard_and_sibling_isolation(tmp_path: Path) -> None:
    db = tmp_path / "drill-ctx.sqlite3"
    # Root (L0)
    n0, _ = drill_svc.create_drill_node(
        session_id="sess-ctx",
        workspace_id="ws-ctx",
        page_number=3,
        question="L0 根问题：特征值分解为何能简化 $A^{100}$？",
        answer_markdown="如果 $A=P\\Lambda P^{-1}$，那么 $A^{100}=P\\Lambda^{100}P^{-1}$。" + ("详细推导背景 " * 120),
        action_kind="root",
        db_path=db,
    )
    # Unrelated sibling under L0 (MUST NOT appear in L3 context!)
    drill_svc.create_drill_node(
        session_id="sess-ctx",
        workspace_id="ws-ctx",
        parent_id=n0.node_id,
        question="SIBLING_SECRET_QUESTION_DO_NOT_LEAK",
        answer_markdown="SIBLING_SECRET_ANSWER_DO_NOT_LEAK",
        action_kind="drill",
        db_path=db,
    )
    # L1
    n1, _ = drill_svc.create_drill_node(
        session_id="sess-ctx",
        workspace_id="ws-ctx",
        parent_id=n0.node_id,
        question="L1 子追问：特征方程 $\\det(A-\\lambda I)=0$ 的几何意义？",
        answer_markdown="它寻找让空间降维坍缩的临界标量 $\\lambda$。" + ("额外展开内容 " * 140),
        action_kind="prereq",
        db_path=db,
    )
    # L2
    n2, _ = drill_svc.create_drill_node(
        session_id="sess-ctx",
        workspace_id="ws-ctx",
        parent_id=n1.node_id,
        question="L2 孙追问：什么时候矩阵不能对角化？",
        answer_markdown="当几何重数小于代数重数时，例如剪切矩阵 $\\begin{pmatrix}1&1\\\\0&1\\end{pmatrix}$。" + ("补充说明 " * 160),
        action_kind="counterexample",
        db_path=db,
    )

    # Assemble context for L3 drill under n2 with a tight budget
    ctx = drill_svc.assemble_ancestor_context(
        parent_id=n2.node_id,
        session_id="sess-ctx",
        workspace_id="ws-ctx",
        max_total_chars=650,
        language="zh",
        db_path=db,
    )
    assert ctx.depth == 3
    assert ctx.ancestor_count == 3
    assert ctx.ancestor_ids == (n0.node_id, n1.node_id, n2.node_id)
    assert ctx.total_chars <= 650
    assert len(ctx.context_text) <= 650
    assert ctx.depth_advisory_triggered is True
    assert "第 3 层" in ctx.depth_advisory_note
    # Strict sibling isolation
    assert "SIBLING_SECRET_QUESTION_DO_NOT_LEAK" not in ctx.context_text
    assert "SIBLING_SECRET_ANSWER_DO_NOT_LEAK" not in ctx.context_text
    # Zero broken math delimiters introduced by truncation
    assert drill_svc.count_unclosed_math_delimiters(ctx.context_text) == 0

    # Verify hard depth cap (> MAX_DRILL_DEPTH rejected)
    parent = n2
    for level in range(3, drill_svc.MAX_DRILL_DEPTH + 1):
        parent, _ = drill_svc.create_drill_node(
            session_id="sess-ctx",
            workspace_id="ws-ctx",
            parent_id=parent.node_id,
            question=f"L{level} deep question",
            answer_markdown=f"L{level} answer",
            db_path=db,
        )
    assert parent.depth == drill_svc.MAX_DRILL_DEPTH
    with pytest.raises(ValueError, match="maximum drill depth"):
        drill_svc.assemble_ancestor_context(
            parent_id=parent.node_id,
            session_id="sess-ctx",
            workspace_id="ws-ctx",
            db_path=db,
        )


def test_concurrent_and_duplicate_node_creation_idempotency(tmp_path: Path) -> None:
    db = tmp_path / "drill-idemp.sqlite3"
    root, _ = drill_svc.create_drill_node(
        session_id="sess-race",
        workspace_id="ws-race",
        question="中心极限定理为何出现 $\\sqrt{n}$？",
        answer_markdown="因为方差线性相加为 $n\\sigma^2$。",
        action_kind="root",
        db_path=db,
    )

    # 1. Explicit idempotency_key under concurrent threads
    def _worker_explicit(_i: int) -> tuple[str, bool]:
        node, created = drill_svc.create_drill_node(
            session_id="sess-race",
            workspace_id="ws-race",
            parent_id=root.node_id,
            anchor_quote="样本均值方差",
            question="为什么独立同分布时方差可相加？",
            action_kind="prereq",
            client_key="idem-req-001",
            db_path=db,
        )
        return node.node_id, created

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_worker_explicit, range(12)))

    node_ids = {nid for nid, _ in results}
    created_flags = [flag for _, flag in results]
    assert len(node_ids) == 1
    assert sum(created_flags) == 1

    # 2. Natural sibling dedupe without explicit client_key (e.g. double-click)
    def _worker_natural(_i: int) -> tuple[str, bool]:
        node, created = drill_svc.create_drill_node(
            session_id="sess-race",
            workspace_id="ws-race",
            parent_id=root.node_id,
            anchor_quote="大数定律",
            question="大数定律和中心极限定理的区别？",
            action_kind="drill",
            db_path=db,
        )
        return node.node_id, created

    with ThreadPoolExecutor(max_workers=6) as pool:
        nat_results = list(pool.map(_worker_natural, range(10)))

    assert len({nid for nid, _ in nat_results}) == 1
    assert sum(flag for _, flag in nat_results) == 1

    all_nodes = drill_svc.list_drill_nodes("sess-race", workspace_id="ws-race", db_path=db)
    assert len(all_nodes) == 3  # root + 2 unique children


def test_math_safe_stream_buffer_zero_bare_dollar_flicker() -> None:
    buf = drill_svc.MathSafeStreamBuffer()
    chunks = [
        "<thi",
        "nk>scratchpad $unclosed</thi",
        "nk>切线斜率 $f'(",
        "\\xi)$ 与割线斜率 $$\\frac{f(b)-",
        "f(a)}{b-a}$$ 相等，票价 $100 元，且 \\(x^2+",
        "1\\) 恒正。",
        "\n[[PREREQ]] 罗尔定理 | 导数斜率 $f'(\\xi)$ | 最值定理",
    ]
    emitted: list[str] = []
    for ch in chunks:
        delta = buf.feed(ch)
        if delta:
            # Every single streamed delta MUST have 0 unclosed bare math delimiters!
            assert drill_svc.count_unclosed_math_delimiters(delta) == 0, f"Bare delimiter leaked in delta: {delta!r}"
            emitted.append(delta)
    tail = buf.flush()
    if tail:
        assert drill_svc.count_unclosed_math_delimiters(tail) == 0
        emitted.append(tail)

    joined = "".join(emitted)
    assert "<think>" not in joined
    assert "scratchpad" not in joined
    assert "[[PREREQ]]" not in joined
    assert "$f'(\\xi)$" in joined
    assert "$$\\frac{f(b)-f(a)}{b-a}$$" in joined
    assert "$100" in joined
    assert "$x^2+1$" in joined
    assert drill_svc.count_unclosed_math_delimiters(joined) == 0

    # Trailing dangling unclosed $ is safely closed on flush
    buf2 = drill_svc.MathSafeStreamBuffer()
    out2 = buf2.feed("导数记作 $f'(x)") + buf2.flush()
    assert drill_svc.count_unclosed_math_delimiters(out2) == 0

    # Regression: multiple inline math spans separated by prose spaces MUST preserve parity & spaces
    multi_math = (
        "最经典的反例是 $f(x)=|x|$ 在 $[-1,1]$ 上：在 $x=0$ 处不可导，"
        "斜率为 $0$，左右导数分别是 $-1$ 和 $+1$，另记 $ f'(\\xi) $。"
    )
    balanced_multi = drill_svc.balance_math_delimiters(multi_math)
    assert drill_svc.count_unclosed_math_delimiters(balanced_multi) == 0
    assert "$f(x)=|x|$ 在 $[-1,1]$ 上" in balanced_multi
    assert "$f'(\\xi)$" in balanced_multi
    assert not balanced_multi.endswith("$")


def test_bidirectional_markdown_export_structure_no_abs_path_leak_and_notebook_save(tmp_path: Path) -> None:
    db = tmp_path / "drill-export.sqlite3"
    nb_dir = tmp_path / "notebooks"

    # Deliberately inject Windows, UNC, and POSIX absolute paths into title/quote/answer to verify redaction
    n0, _ = drill_svc.create_drill_node(
        session_id="sess-exp",
        workspace_id="ws-exp",
        material_id="mat-mvt",
        page_number=2,
        anchor_quote=r"参考文件 C:\Users\gao\secret\calc.pdf 中的闭区间连续条件",
        question="为什么必须闭区间连续、开区间可导？",
        answer_markdown=(
            "闭区间 $[a,b]$ 连续锁死端点；另见 /Users/alice/private/notes.md "
            "和 \\\\fileserver\\dept\\secret.txt 的反例 $f(x)=|x|$。"
        ),
        action_kind="root",
        db_path=db,
    )
    n1, _ = drill_svc.create_drill_node(
        session_id="sess-exp",
        workspace_id="ws-exp",
        parent_id=n0.node_id,
        page_number=2,
        anchor_quote="罗尔定理",
        question="什么是罗尔定理？",
        answer_markdown="若 $f(a)=f(b)$ 且内部可导，必存在水平切线 $f'(\\xi)=0$。",
        action_kind="prereq",
        db_path=db,
    )
    n2, _ = drill_svc.create_drill_node(
        session_id="sess-exp",
        workspace_id="ws-exp",
        parent_id=n1.node_id,
        page_number=3,
        anchor_quote="水平切线",
        question="举个不满足内部可导的反例",
        answer_markdown="例如 $f(x)=|x|$ 在 $[-1,1]$ 上，路径 D:/Work/Private/test.tex 不应出现。",
        action_kind="counterexample",
        db_path=db,
    )

    exported = drill_svc.export_drill_tree_markdown(
        session_id="sess-exp",
        workspace_id="ws-exp",
        title=r"拉格朗日钻取笔记 C:\Users\gao\Desktop\leak.md",
        language="zh",
        save_to_notebook=True,
        notebook_base_dir=nb_dir,
        db_path=db,
    )

    md = exported.markdown
    assert exported.node_count == 3
    assert exported.max_depth == 2
    assert exported.filename.endswith(".md")

    # YAML frontmatter
    assert md.startswith("---\n")
    assert "\ntype: drill-tree-note\n" in md
    assert "node_count: 3\n" in md
    assert "max_depth: 2\n" in md
    assert "tags:\n  - lucern/drill-tree\n" in md

    # Page citation anchors `> [p.N] ...`
    assert "> [p.2] " in md
    assert "> [p.3] " in md

    # Bidirectional wikilinks `[[...]]`
    assert re.search(r"\[\[[^\[\]]+\]\]", md) is not None
    assert len(exported.concepts) >= 2

    # Hierarchical numbering & indentation
    assert "## 1. " in md
    assert "  - **1.1 " in md
    assert "    - **1.1.1 " in md

    # ZERO unclosed bare math delimiters
    assert drill_svc.count_unclosed_math_delimiters(md) == 0

    # STRICT zero absolute local path leakage
    assert r"C:\Users\gao" not in md
    assert "/Users/alice" not in md
    assert "D:/Work/Private" not in md
    assert r"\\fileserver\dept" not in md
    assert str(tmp_path) not in md
    assert str(db) not in md

    # One-click Lucern Notebook save verification
    assert exported.notebook_save is not None
    nb_id = exported.notebook_save["notebook_id"]
    rec_id = exported.notebook_save["record_id"]
    mgr = NotebookManager(base_dir=str(nb_dir))
    saved_rec = mgr.get_record(nb_id, rec_id)
    assert saved_rec is not None
    assert saved_rec["type"] == "reading"
    assert saved_rec["output"] == md
    assert r"C:\Users\gao" not in json.dumps(saved_rec, ensure_ascii=False)

    # Subtree export (only n1 + n2)
    sub = drill_svc.export_drill_tree_markdown(
        session_id="sess-exp",
        workspace_id="ws-exp",
        root_node_id=n1.node_id,
        language="zh",
        db_path=db,
    )
    assert sub.node_count == 2
    assert sub.max_depth == 1
    assert "什么是罗尔定理" in sub.markdown
    assert "不满足内部可导的反例" in sub.markdown
    assert "为什么必须闭区间连续" not in sub.markdown


def test_fastapi_drill_tree_router_stream_crud_and_export(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = tmp_path / "router-drill.sqlite3"
    nb_dir = tmp_path / "router-nb"
    monkeypatch.setattr(drill_svc, "default_drill_tree_db_path", lambda: db)
    monkeypatch.setattr(
        drill_svc,
        "get_notebook_manager",
        lambda: NotebookManager(base_dir=str(nb_dir)),
    )
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    call_prompts: list[str] = []

    async def fake_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        call_prompts.append(prompt)
        chunks = [
            "直观来看，条件 $f'(",
            "\\xi)=0$ 意味着曲线顶部切线水平 [p.2]。",
            "\n[[PREREQ]] 费马引理 | 闭区间连续性 | 极值点",
        ]
        for ch in chunks:
            await asyncio.sleep(0)
            yield ch

    monkeypatch.setattr(drill_svc, "stream", fake_stream)

    app = FastAPI()
    app.include_router(btw_router, prefix="/api/chat")
    client = TestClient(app)

    # 1. Create root node via CRUD endpoint
    r_root = client.post(
        "/api/chat/btw/drill-tree/nodes",
        json={
            "session_id": "sess-api",
            "workspace_id": "ws-api",
            "page_number": 2,
            "anchor_quote": "拉格朗日中值定理",
            "question": "为什么闭区间连续？",
            "answer_markdown": "保证端点连续不跳变。",
            "action_kind": "root",
            "idempotency_key": "root-key-1",
        },
    )
    assert r_root.status_code == 200
    root_data = r_root.json()
    assert root_data["created"] is True
    root_id = root_data["node"]["node_id"]

    # Duplicate POST with same idempotency_key returns same node with created=False
    r_dup = client.post(
        "/api/chat/btw/drill-tree/nodes",
        json={
            "session_id": "sess-api",
            "workspace_id": "ws-api",
            "page_number": 2,
            "question": "为什么闭区间连续？",
            "idempotency_key": "root-key-1",
        },
    )
    assert r_dup.status_code == 200
    assert r_dup.json()["created"] is False
    assert r_dup.json()["node"]["node_id"] == root_id

    # 2. Stream a child drill node via SSE
    r_stream = client.post(
        "/api/chat/btw/drill-tree/stream",
        json={
            "session_id": "sess-api",
            "workspace_id": "ws-api",
            "parent_id": root_id,
            "anchor_quote": "端点连续",
            "page_number": 2,
            "question": "讲清罗尔定理的直觉",
            "action_kind": "prereq",
            "language": "zh",
        },
    )
    assert r_stream.status_code == 200
    assert "text/event-stream" in r_stream.headers["content-type"]
    events = _parse_sse(r_stream.text)
    assert events[0][0] == "meta"
    assert events[0][1]["depth"] == 1
    assert events[-1][0] == "done"
    done = events[-1][1]
    assert done["status"] == "ok"
    assert 2 <= len(done["prereq_concepts"]) <= 4
    assert drill_svc.count_unclosed_math_delimiters(done["node"]["answer_markdown"]) == 0
    assert len(call_prompts) == 1
    assert "为什么闭区间连续" in call_prompts[0]

    # 3. GET tree returns 2 nodes with nested hierarchy
    r_list = client.get(
        "/api/chat/btw/drill-tree",
        params={"session_id": "sess-api", "workspace_id": "ws-api"},
    )
    assert r_list.status_code == 200
    body = r_list.json()
    assert body["total_count"] == 2
    assert body["max_depth"] == 1
    assert len(body["roots"]) == 1
    assert len(body["roots"][0]["children"]) == 1

    # 4. Export Markdown + save to notebook
    r_exp = client.post(
        "/api/chat/btw/drill-tree/export-markdown",
        json={
            "session_id": "sess-api",
            "workspace_id": "ws-api",
            "save_to_notebook": True,
            "language": "zh",
        },
    )
    assert r_exp.status_code == 200
    exp_body = r_exp.json()
    assert exp_body["node_count"] == 2
    assert "> [p.2] " in exp_body["markdown"]
    assert "[[" in exp_body["markdown"]
    assert exp_body["notebook_save"] is not None

    # 5. Invalid parent_id returns 404
    r_missing = client.post(
        "/api/chat/btw/drill-tree/stream",
        json={
            "session_id": "sess-api",
            "workspace_id": "ws-api",
            "parent_id": "dn_nonexistent",
            "question": "test",
        },
    )
    assert r_missing.status_code == 404

    # 6. Delete child node
    child_id = done["node"]["node_id"]
    r_del = client.delete(
        f"/api/chat/btw/drill-tree/nodes/{child_id}",
        params={"session_id": "sess-api", "workspace_id": "ws-api"},
    )
    assert r_del.status_code == 200
    assert r_del.json()["deleted_count"] == 1


def test_math_stream_buffer_numeric_split_code_spans_and_matrix_linebreaks() -> None:
    # 1. Numeric inline math `$0$` / `$1$` split across BPE token boundaries
    buf = drill_svc.MathSafeStreamBuffer()
    deltas: list[str] = []
    for ch in ["斜率为 $0", "$，在 $1", "$ 处连续"]:
        d = buf.feed(ch)
        if d:
            assert drill_svc.count_unclosed_math_delimiters(d) == 0, f"Bare $ leaked: {d!r}"
            deltas.append(d)
    tail = buf.flush()
    if tail:
        assert drill_svc.count_unclosed_math_delimiters(tail) == 0
        deltas.append(tail)
    joined = "".join(deltas)
    assert joined == "斜率为 $0$，在 $1$ 处连续"
    assert drill_svc.count_unclosed_math_delimiters(joined) == 0

    # 2. Single-char `$`, `0`, `$` and spaced `$0 $`
    buf_char = drill_svc.MathSafeStreamBuffer()
    out_char = "".join(buf_char.feed(c) for c in ["值=", "$", "0", "$", " 且 ", "$0", " ", "$"]) + buf_char.flush()
    assert out_char == "值=$0$ 且 $0$"
    assert drill_svc.balance_math_delimiters("斜率为 $0 $ 处") == "斜率为 $0$ 处"

    # 3. Code spans and fenced blocks preserve `$HOME` / `$PATH` verbatim
    buf_code = drill_svc.MathSafeStreamBuffer()
    out_code = (
        buf_code.feed("Run `echo $HOME` now\n```sh\necho $PATH\n```\nDone")
        + buf_code.flush()
    )
    assert "`echo $HOME`" in out_code
    assert "echo $PATH" in out_code

    # 4. Currency streamed char-by-char stays intact without corrupting math
    buf_curr = drill_svc.MathSafeStreamBuffer()
    out_curr = (
        "".join(buf_curr.feed(c) for c in ["票价 $", "100", " 元，折扣 $", "9.99", "。"])
        + buf_curr.flush()
    )
    assert out_curr == "票价 $100 元，折扣 $9.99。"

    # 5. Matrix linebreak `\\)` inside `\(...\)` never closes early
    buf_mat = drill_svc.MathSafeStreamBuffer()
    out_mat = buf_mat.feed(r"\( (a \\) + b \)") + buf_mat.flush()
    assert out_mat == r"$(a \\) + b$"
    assert drill_svc.balance_math_delimiters(r"\( (a \\) + b \)") == r"$(a \\) + b$"


def test_concurrent_sse_stream_single_flight_and_inplace_error_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db = tmp_path / "single-flight.sqlite3"
    root, _ = drill_svc.create_drill_node(
        session_id="sess-sf",
        workspace_id="ws-sf",
        question="L0 root",
        answer_markdown="Root explanation.",
        action_kind="root",
        db_path=db,
    )
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    llm_calls = 0

    async def slow_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        nonlocal llm_calls
        llm_calls += 1
        for tok in ["第一段 ", "$f'(\\xi)=0$", " 第二段"]:
            await asyncio.sleep(0.03)
            yield tok

    monkeypatch.setattr(drill_svc, "stream", slow_stream)

    async def _run_concurrent() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        async def _consume() -> list[dict[str, Any]]:
            events: list[dict[str, Any]] = []
            async for evt in drill_svc.stream_drill_node(
                session_id="sess-sf",
                workspace_id="ws-sf",
                parent_id=root.node_id,
                question="并发同一追问",
                idempotency_key="sf-key-1",
                db_path=db,
            ):
                events.append(evt)
            return events

        return await asyncio.gather(_consume(), _consume())

    r1, r2 = asyncio.run(_run_concurrent())
    assert llm_calls == 1
    assert r1[0]["data"]["node_id"] == r2[0]["data"]["node_id"]
    assert r1[-1]["event"] == "done"
    assert r2[-1]["event"] == "done"
    assert r1[-1]["data"]["node"]["answer_markdown"] == "第一段 $f'(\\xi)=0$ 第二段"
    assert r2[-1]["data"]["node"]["answer_markdown"] == "第一段 $f'(\\xi)=0$ 第二段"

    # Error node retried with same natural key updates IN-PLACE (zero zombie row)
    fail_once = True

    async def flaky_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        nonlocal fail_once
        if fail_once:
            fail_once = False
            raise RuntimeError("transient upstream failure")
        yield "重试恢复成功 $x=0$。"

    monkeypatch.setattr(drill_svc, "stream", flaky_stream)

    async def _consume_retry() -> list[dict[str, Any]]:
        return [
            evt
            async for evt in drill_svc.stream_drill_node(
                session_id="sess-sf",
                workspace_id="ws-sf",
                parent_id=root.node_id,
                question="失败后原地重试",
                db_path=db,
            )
        ]

    failed_evts = asyncio.run(_consume_retry())
    assert failed_evts[-1]["event"] == "error"
    failed_id = failed_evts[0]["data"]["node_id"]

    recovered_evts = asyncio.run(_consume_retry())
    assert recovered_evts[-1]["event"] == "done"
    assert recovered_evts[0]["data"]["node_id"] == failed_id
    all_nodes = drill_svc.list_drill_nodes("sess-sf", workspace_id="ws-sf", db_path=db)
    assert len(all_nodes) == 3  # root + sf-key-1 + single in-place retried node


def test_provisional_session_rebind_and_strict_concrete_isolation(tmp_path: Path) -> None:
    db = tmp_path / "rebind.sqlite3"
    root, _ = drill_svc.create_drill_node(
        session_id="reading-drill:mat-1",
        workspace_id="ws-r",
        material_id="mat-1",
        node_id="fast-turn-1",
        question="什么是罗尔定理？",
        answer_markdown="端点相等则内部存在水平切线。",
        action_kind="root",
        db_path=db,
    )
    child, _ = drill_svc.create_drill_node(
        session_id="reading-drill:mat-1",
        workspace_id="ws-r",
        parent_id=root.node_id,
        question="为什么内部必须可导？",
        answer_markdown="防止尖点。",
        db_path=db,
    )

    # Binding provisional reading-drill:mat-1 -> concrete sess-bound-1 atomically migrates full tree
    ctx = drill_svc.assemble_ancestor_context(
        parent_id=child.node_id,
        session_id="sess-bound-1",
        workspace_id="ws-r",
        db_path=db,
    )
    assert ctx.depth == 2
    assert ctx.ancestor_ids == (root.node_id, child.node_id)
    assert drill_svc.list_drill_nodes("reading-drill:mat-1", workspace_id="ws-r", db_path=db) == []
    bound_nodes = drill_svc.list_drill_nodes("sess-bound-1", workspace_id="ws-r", db_path=db)
    assert [n.node_id for n in bound_nodes] == [root.node_id, child.node_id]

    # Concrete-to-concrete cross-session reuse MUST remain strictly forbidden
    with pytest.raises(ValueError, match="different session or workspace"):
        drill_svc.create_drill_node(
            session_id="sess-other-concrete",
            workspace_id="ws-r",
            node_id="fast-turn-1",
            question="hijack",
            db_path=db,
        )


def test_advisory_note_preservation_prereq_no_self_loop_and_hardened_export(tmp_path: Path) -> None:
    db = tmp_path / "hardened.sqlite3"
    n0, _ = drill_svc.create_drill_node(
        session_id="sess-h",
        workspace_id="ws-h",
        page_number=2,
        question="Q0 " + "A" * 40,
        answer_markdown="Ans0 " + "B" * 80,
        action_kind="root",
        db_path=db,
    )
    n1, _ = drill_svc.create_drill_node(
        session_id="sess-h",
        workspace_id="ws-h",
        parent_id=n0.node_id,
        page_number=2,
        question="Q1 " + "C" * 40,
        answer_markdown=(
            "第一行：见 file:///Users/alice/secret/doc.pdf 与 C:\\Users\\John Doe\\Documents\\secret.pdf "
            "和 C:\\Program Files\\Lucern\\vault\\kek.json。\n"
            "- 子要点 1\n"
            "- 子要点 2"
        ),
        db_path=db,
    )
    n2, _ = drill_svc.create_drill_node(
        session_id="sess-h",
        workspace_id="ws-h",
        parent_id=n1.node_id,
        page_number=3,
        question="Q2 " + "E" * 40,
        answer_markdown="Ans2 " + "F" * 80,
        db_path=db,
    )
    # Add an empty error leaf node that should be excluded from Markdown export
    drill_svc.create_drill_node(
        session_id="sess-h",
        workspace_id="ws-h",
        parent_id=n2.node_id,
        question="Failed leaf",
        answer_markdown="",
        status="error",
        db_path=db,
    )

    # Tight budgets MUST preserve depth advisory note intact and obey strict cap
    for bud in (180, 220, 280, 360, 440):
        res = drill_svc.assemble_ancestor_context(
            parent_id=n2.node_id,
            session_id="sess-h",
            workspace_id="ws-h",
            max_total_chars=bud,
            db_path=db,
        )
        assert len(res.context_text) <= bud
        assert res.depth_advisory_note in res.context_text
        assert drill_svc.count_unclosed_math_delimiters(res.context_text) == 0

    # Prereq extractor never loops on the current node's own concept or generic words like input/value
    pills_rolle = drill_svc.extract_prereq_concepts(
        question="请用大白话快速讲清前置概念「罗尔定理」，以及它和当前节点的直接联系。",
        anchor_quote="罗尔定理",
        answer_markdown="当 $f(a)=f(b)$ 时，罗尔定理保证内部存在水平切线 $f'(\\xi)=0$。",
        language="zh",
    )
    assert 2 <= len(pills_rolle) <= 4
    assert all("罗尔定理" not in p.label for p in pills_rolle)

    pills_generic = drill_svc.extract_prereq_concepts(
        question="How does the input map to the output value?",
        answer_markdown="Every input gives a deterministic output value.",
        language="en",
    )
    assert all("Optimal substructure" not in p.label for p in pills_generic)
    assert all("Softmax" not in p.label for p in pills_generic)

    # Export strictly redacts file:// & spaced Windows paths, preserves multiline list indentation, omits empty error leaf
    exported = drill_svc.export_drill_tree_markdown(
        session_id="sess-h",
        workspace_id="ws-h",
        language="zh",
        db_path=db,
    )
    assert exported.node_count == 3
    assert "Failed leaf" not in exported.markdown
    assert "/Users/alice" not in exported.markdown
    assert "John Doe" not in exported.markdown
    assert "Program Files" not in exported.markdown
    assert "kek.json" not in exported.markdown
    assert "      - 子要点 1" in exported.markdown
    assert "      - 子要点 2" in exported.markdown


def test_drill_generation_budget_and_prose_clause_prereq_hygiene(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Hybrid fast thinking-toggle models disable hidden thinking for low-TTFT drills;
    mandatory reasoning models keep >= medium headroom; prose-extracted clauses are rejected."""
    from types import SimpleNamespace

    # 1. Hybrid flash model with default effort -> native thinking-off ("none", never "low")
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            provider_name="openai",
            binding="openai",
            effective_url="https://api.example.invalid/v1",
            base_url="https://api.example.invalid/v1",
            reasoning_effort=None,
        ),
    )
    max_tok, timeout_s, effort, is_r = drill_svc._resolve_drill_generation_budget()
    assert effort == "none"
    assert max_tok == drill_svc._DRILL_STREAM_MAX_TOKENS
    assert timeout_s == drill_svc._DRILL_STREAM_TIMEOUT_SEC
    assert is_r is False

    # 2. Explicit elevated user reasoning effort on hybrid flash is respected (>= medium)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            provider_name="openai",
            binding="openai",
            effective_url="https://api.example.invalid/v1",
            base_url="https://api.example.invalid/v1",
            reasoning_effort="high",
        ),
    )
    max_tok_h, timeout_h, effort_h, is_r_h = drill_svc._resolve_drill_generation_budget()
    assert is_r_h is True
    assert max_tok_h >= drill_svc._DRILL_REASONING_MAX_TOKENS
    assert timeout_h >= drill_svc._DRILL_REASONING_TIMEOUT_SEC
    assert effort_h is None  # preserves user's configured "high"

    # 3. Mandatory reasoning model (Gemini 4 / DeepSeek-R1) retains >= medium floor and headroom
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="gemini-4-flash",
            provider_name="gemini",
            binding="gemini",
            effective_url=None,
            base_url=None,
            reasoning_effort="low",
        ),
    )
    max_tok_g, timeout_g, effort_g, is_r_g = drill_svc._resolve_drill_generation_budget()
    assert is_r_g is True
    assert effort_g == "medium"
    assert max_tok_g >= drill_svc._DRILL_REASONING_MAX_TOKENS
    assert timeout_g >= drill_svc._DRILL_REASONING_TIMEOUT_SEC

    # 4. Quoted prose clauses with punctuation/excess length must NOT leak into prereq pills
    pills = drill_svc.extract_prereq_concepts(
        question="为什么在尖点处费马引理失效？",
        answer_markdown=(
            "它靠「两侧差商符号相反、极限必须同时等于同一个数」逼出 $f'(c)=0$，"
            "并且涉及**单侧导数**与「左右极限」。"
        ),
        language="zh",
    )
    labels = [p.label for p in pills]
    assert all("两侧差商符号相反" not in lbl for lbl in labels)
    assert "单侧导数" in labels or "左右极限" in labels


@pytest.mark.asyncio
async def test_disconnect_generator_exit_math_currency_l0_guard_and_clean_bullets(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Regression: aclose() GeneratorExit persists partial answer + prereqs (never stuck streaming),
    $30 mph$/$1, 2$ stay balanced math while $10 to $20 stays currency, L0 /btw/stream router wraps
    deltas with MathSafeStreamBuffer while drill-tree uses hybrid-flash thinking-off, and
    bullet-started child answers never emit '- - '."""
    from types import SimpleNamespace
    from deeptutor.services.session import btw_service

    db = tmp_path / "r2_regressions.sqlite3"

    # 1. GeneratorExit via gen.aclose() (exact btw.py disconnect path) with partial answer
    async def slow_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        yield "罗尔定理要求函数在 $[a,b]$ 上连续，"
        await asyncio.sleep(5)
        yield "后续未到达内容。"

    monkeypatch.setattr(drill_svc, "stream", slow_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    gen = drill_svc.stream_drill_node(
        session_id="sess-close",
        workspace_id="ws-close",
        question="为什么需要闭区间连续？",
        db_path=db,
    )
    meta_evt = await gen.__anext__()
    delta_evt = await gen.__anext__()
    node_id = meta_evt["data"]["node_id"]
    assert "罗尔定理" in delta_evt["data"]["text"]
    await gen.aclose()

    persisted = drill_svc.get_drill_node(node_id, db_path=db)
    assert persisted is not None
    assert persisted.status == "ok"
    assert "罗尔定理" in persisted.answer_markdown
    assert len(persisted.prereq_concepts) >= 2

    # 1b. GeneratorExit before any delta marks node as error (never stuck streaming)
    async def hang_before_delta(prompt: str, system_prompt: str = "", **kwargs: Any):
        if False:
            yield ""
        await asyncio.sleep(5)

    monkeypatch.setattr(drill_svc, "stream", hang_before_delta)
    gen_empty = drill_svc.stream_drill_node(
        session_id="sess-close",
        workspace_id="ws-close",
        question="未吐字前取消",
        allow_duplicate=True,
        db_path=db,
    )
    meta_empty = await gen_empty.__anext__()
    empty_id = meta_empty["data"]["node_id"]
    task_next = asyncio.create_task(gen_empty.__anext__())
    await asyncio.sleep(0.02)
    task_next.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task_next
    await gen_empty.aclose()
    persisted_empty = drill_svc.get_drill_node(empty_id, db_path=db)
    assert persisted_empty is not None
    assert persisted_empty.status == "error"

    # 2. Numeric-started math ($30 mph$, $1, 2$) vs genuine currency ($10 to $20)
    for math_sample in ("平均速度是 $30 mph$。", "区间端点为 $1, 2$ 两点。"):
        assert drill_svc.count_unclosed_math_delimiters(math_sample) == 0
        assert drill_svc.balance_math_delimiters(math_sample) == math_sample
        buf = drill_svc.MathSafeStreamBuffer()
        streamed = "".join(buf.feed(ch) for ch in math_sample) + buf.flush()
        assert streamed == math_sample
        assert drill_svc.count_unclosed_math_delimiters(streamed) == 0

    for currency_sample in ("花费 $10 到 $20 元。", "Price is $10 to $20 today."):
        assert drill_svc.count_unclosed_math_delimiters(currency_sample) == 0
        assert drill_svc.balance_math_delimiters(currency_sample) == currency_sample
        buf = drill_svc.MathSafeStreamBuffer()
        streamed = "".join(buf.feed(ch) for ch in currency_sample) + buf.flush()
        assert streamed == currency_sample

    # 3. L0 /btw/stream router wraps SSE deltas with MathSafeStreamBuffer (0 bare '$' mid-stream)
    #    AND drill-tree stream_drill_node uses hybrid-flash thinking-off ("none") + 0 bare '$' mid-stream.
    async def fake_l0_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        for ch in ("斜率 $f'(", "c)=0$ 成立。", "\n[[PREREQ]] 罗尔定理 | 导数"):
            yield ch

    monkeypatch.setattr(btw_service, "stream", fake_l0_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)
    app_l0 = FastAPI()
    app_l0.include_router(btw_router, prefix="/api/chat")
    client_l0 = TestClient(app_l0)
    resp_l0 = client_l0.post(
        "/api/chat/btw/stream",
        json={"question": "解释中值定理", "language": "zh"},
    )
    assert resp_l0.status_code == 200
    l0_events = _parse_sse(resp_l0.text)
    l0_deltas = [data["text"] for name, data in l0_events if name == "delta"]
    assert l0_deltas
    for d in l0_deltas:
        assert drill_svc.count_unclosed_math_delimiters(d) == 0, f"Bare $ leaked in /btw/stream delta: {d!r}"
    assert "$f'(c)=0$" in "".join(l0_deltas)
    l0_done = [data for name, data in l0_events if name == "done"][-1]
    assert drill_svc.count_unclosed_math_delimiters(l0_done["answer"]) == 0

    seen_drill_kwargs: dict[str, Any] = {}

    async def fake_hybrid_drill_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        seen_drill_kwargs.update(kwargs)
        for ch in ("切线 $f'(", "\\xi)=0$ 成立。", "\n[[PREREQ]] 罗尔定理 | 导数"):
            yield ch

    monkeypatch.setattr(drill_svc, "stream", fake_hybrid_drill_stream)
    monkeypatch.setattr(
        "deeptutor.services.llm.config.get_llm_config",
        lambda: SimpleNamespace(
            model="deepseek-ai/DeepSeek-V4.1-Flash",
            provider_name="openai",
            binding="openai",
            effective_url="https://api.example.invalid/v1",
            base_url="https://api.example.invalid/v1",
            reasoning_effort=None,
        ),
    )
    drill_deltas: list[str] = []
    async for ev in drill_svc.stream_drill_node(
        session_id="sess-hybrid",
        workspace_id="ws-hybrid",
        question="解释中值定理",
        language="zh",
        db_path=db,
    ):
        if ev["event"] == "delta":
            drill_deltas.append(ev["data"]["text"])
            assert drill_svc.count_unclosed_math_delimiters(ev["data"]["text"]) == 0
    assert seen_drill_kwargs.get("reasoning_effort") == "none"
    assert "$f'(\\xi)=0$" in "".join(drill_deltas)

    # 4. Bullet-started child answer exports cleanly without double '- - '
    r0, _ = drill_svc.create_drill_node(
        session_id="sess-bullet",
        question="Root",
        answer_markdown="Root answer",
        action_kind="root",
        db_path=db,
    )
    drill_svc.create_drill_node(
        session_id="sess-bullet",
        parent_id=r0.node_id,
        question="Child",
        answer_markdown="- 要点一\n- 要点二",
        db_path=db,
    )
    exp = drill_svc.export_drill_tree_markdown(session_id="sess-bullet", db_path=db)
    assert "- - " not in exp.markdown
    assert "    - 要点一" in exp.markdown
    assert "    - 要点二" in exp.markdown

    # 5. Pure-LaTeX prereq labels convert to readable wikilinks (no garbled 'lim_xto' / 'fracf')
    lim_wiki = drill_svc._to_wikilink_title(r"$\lim_{x\to c}f(x)=L$")
    assert "xto" not in lim_wiki and "lim" in lim_wiki and "→" in lim_wiki
    frac_wiki = drill_svc._to_wikilink_title(r"$\frac{f(b)-f(a)}{b-a}$")
    assert "frac" not in frac_wiki and "÷" in frac_wiki


@pytest.mark.asyncio
async def test_currency_punctuation_math_safe_truncate_latex_path_redaction_and_retry_reset(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Regression: parenthesized/slash/range/magnitude/spaced currency stays intact char-by-char;
    _math_safe_truncate never bisects $$/\\(/\\$; sanitize_no_absolute_paths preserves LaTeX
    function signatures like $f:\\mathbb{R}$ while redacting spaced POSIX & file:// paths;
    \\dfrac/\\tfrac convert to readable wikilinks; EN tight budget=160 preserves advisory_note;
    and retrying a partially-failed node clears stale partial answer_markdown."""
    db = tmp_path / "r3_hardening.sqlite3"

    # 1. Currency + math edge cases (non-streaming, balanced, and 1-char streaming)
    samples = [
        ("Budget ($100) is fixed.", "Budget ($100) is fixed."),
        ("门票($100)且 $x=1$", "门票($100)且 $x=1$"),
        ("Cost is $10-$20 and $x=1$.", "Cost is $10-$20 and $x=1$."),
        ("Subscription is $50/month for $n$ users.", "Subscription is $50/month for $n$ users."),
        ("Cost is $100 and $ x+1 $.", "Cost is $100 and $x+1$."),
        ("Price $50+ for $n$ items.", "Price $50+ for $n$ items."),
        ("Revenue $50k and profit $x^2$.", "Revenue $50k and profit $x^2$."),
        ("Budget is $100 + $200 today.", "Budget is $100 + $200 today."),
        ("Speed $30 mph$, endpoints $1, 2$, $2x$, $1/2$, $10-2$.", "Speed $30 mph$, endpoints $1, 2$, $2x$, $1/2$, $10-2$."),
    ]
    for raw, expected in samples:
        assert drill_svc.count_unclosed_math_delimiters(raw) == 0, f"Unclosed count failed: {raw!r}"
        assert drill_svc.balance_math_delimiters(raw) == expected
        buf = drill_svc.MathSafeStreamBuffer()
        deltas: list[str] = []
        for ch in raw:
            piece = buf.feed(ch)
            if piece:
                assert drill_svc.count_unclosed_math_delimiters(piece) == 0, f"Bare $ leaked in {piece!r}"
                deltas.append(piece)
        tail = buf.flush()
        if tail:
            assert drill_svc.count_unclosed_math_delimiters(tail) == 0
            deltas.append(tail)
        assert "".join(deltas) == expected

    # 2. _math_safe_truncate never bisects $$, \(, or \$
    for raw_text, limit in (
        ("公式 $$\\frac{a+b}{c+d}$$ 是核心", 15),
        ("若 $a=1$ 则 \\(f(x)=x^2+1\\)", 18),
        ("公式 $a + \\$ + b$ 结束", 14),
        ("前缀 $$x^2 + y^2$$ 后缀", 7),
    ):
        truncated = drill_svc._math_safe_truncate(raw_text, limit)
        assert len(truncated) <= limit
        assert drill_svc.count_unclosed_math_delimiters(truncated) == 0, f"Broken truncation: {truncated!r}"

    # 3. sanitize_no_absolute_paths preserves LaTeX colon signatures while redacting spaced POSIX & file://
    latex_preserved = drill_svc.sanitize_no_absolute_paths(
        r"映射 $f:\mathbb{R} \to \mathbb{R}$、算子 $T:\mathcal{H} \to \mathcal{H}$ 与概率 $p:\Omega \to [0,1]$"
    )
    assert r"$f:\mathbb{R} \to \mathbb{R}$" in latex_preserved
    assert r"$T:\mathcal{H} \to \mathcal{H}$" in latex_preserved
    assert r"$p:\Omega \to [0,1]$" in latex_preserved
    assert "[local-path]" not in latex_preserved

    redacted = drill_svc.sanitize_no_absolute_paths(
        r"见 /Users/John Doe/My Documents/notes.md、file:///Users/alice/My Notes/doc.pdf 与 C:\Users\gao\secret.pdf 结束"
    )
    for forbidden in ("John", "Documents", "notes.md", "alice", "Notes", "doc.pdf", "secret.pdf"):
        assert forbidden not in redacted
    assert "结束" in redacted

    # 4. \dfrac / \tfrac wikilink conversion
    assert drill_svc._to_wikilink_title(r"$\dfrac{f(b)-f(a)}{b-a}$") == "(f(b)-f(a))÷(b-a)"
    assert drill_svc._to_wikilink_title(r"$\tfrac{1}{2}$") == "(1)÷(2)"

    # 5. English tight budget=160 preserves depth_advisory_note intact
    e0, _ = drill_svc.create_drill_node(
        session_id="sess-en-160",
        question="Root " * 15,
        answer_markdown="Ans0 " * 20,
        action_kind="root",
        language="en",
        db_path=db,
    )
    e1, _ = drill_svc.create_drill_node(
        session_id="sess-en-160",
        parent_id=e0.node_id,
        question="Mid " * 15,
        answer_markdown="Ans1 " * 20,
        language="en",
        db_path=db,
    )
    e2, _ = drill_svc.create_drill_node(
        session_id="sess-en-160",
        parent_id=e1.node_id,
        question="Leaf " * 15,
        answer_markdown="Ans2 " * 20,
        language="en",
        db_path=db,
    )
    ctx_160 = drill_svc.assemble_ancestor_context(
        parent_id=e2.node_id,
        session_id="sess-en-160",
        language="en",
        max_total_chars=160,
        db_path=db,
    )
    assert len(ctx_160.context_text) <= 160
    assert ctx_160.depth_advisory_note in ctx_160.context_text

    # 6. Retrying a partially-failed node clears stale partial answer_markdown if retry fails early
    attempt = 0

    async def flaky_stream(prompt: str, system_prompt: str = "", **kwargs: Any):
        nonlocal attempt
        attempt += 1
        if attempt == 1:
            yield "陈旧半截回答 "
            raise RuntimeError("mid-stream boom")
        if False:
            yield ""
        raise RuntimeError("immediate boom before delta")

    monkeypatch.setattr(drill_svc, "stream", flaky_stream)
    monkeypatch.setattr(btw_service, "_has_configured_llm", lambda: True)

    ev1 = [
        ev
        async for ev in drill_svc.stream_drill_node(
            session_id="sess-retry-clear",
            question="测试半截失败重试",
            db_path=db,
        )
    ]
    nid = ev1[0]["data"]["node_id"]
    first_state = drill_svc.get_drill_node(nid, db_path=db)
    assert first_state is not None and first_state.status == "error" and "陈旧半截回答" in first_state.answer_markdown

    ev2 = [
        ev
        async for ev in drill_svc.stream_drill_node(
            session_id="sess-retry-clear",
            question="测试半截失败重试",
            db_path=db,
        )
    ]
    assert ev2[0]["data"]["node_id"] == nid and ev2[0]["data"]["reused"] is True
    second_state = drill_svc.get_drill_node(nid, db_path=db)
    assert second_state is not None and second_state.status == "error"
    assert second_state.answer_markdown == ""


def test_live_ood_regressions_latex_matrix_unc_streaming_rate_and_cjk_prereq(tmp_path: Path) -> None:
    """Permanent regression suite for OOD bugs uncovered by real textbook live-API probing."""
    # 1. LaTeX matrix row breaks (`\\y\end{pmatrix}`, `\\0\end{pmatrix}`, `\\x\le 0`) MUST NOT be
    # corrupted by UNC path redaction, while real UNC paths MUST still be scrubbed.
    latex_with_unc = (
        r"代回：$(A-I)v=\begin{pmatrix}0&1\\0&0\end{pmatrix}\begin{pmatrix}x\\y\end{pmatrix}"
        r"=\begin{pmatrix}y\\0\end{pmatrix}=0$，分段 $\begin{cases}a \\x\le 0\end{cases}$，"
        r"与 \\fileserver\share\hidden_key.txt 以及（\\nas01\homework）无关。"
    )
    sanitized = drill_svc.sanitize_no_absolute_paths(latex_with_unc)
    assert r"\begin{pmatrix}x\\y\end{pmatrix}" in sanitized
    assert r"\begin{pmatrix}y\\0\end{pmatrix}" in sanitized
    assert r"\\x\le 0" in sanitized
    assert r"\\fileserver" not in sanitized
    assert r"\\nas01" not in sanitized
    assert sanitized.count("[local-path]") == 2

    # 2. Streaming currency-vs-unit-math: `$15/month$` split across chunks MUST NOT desync
    # subsequent `$|E_d|>1$` delimiters or emit any unclosed `$` during streaming.
    buf = drill_svc.MathSafeStreamBuffer()
    chunks = ["订阅制 ", "$15", "/month", "$", " 又提供替代锚点，需先验证 ", "$|E_d|>1$", " 再降。"]
    accum = ""
    for ch in chunks:
        out = buf.feed(ch)
        if out:
            accum += out
            assert drill_svc.count_unclosed_math_delimiters(accum) == 0, f"Bare $ during stream: {accum!r}"
    accum += buf.flush()
    final = drill_svc.balance_math_delimiters(accum)
    assert drill_svc.count_unclosed_math_delimiters(final) == 0
    assert "$|E_d|>1$" in final
    assert "再降。$" not in final

    # Plain currency `$15/month 又...` (without closing `$`) still stays literal currency.
    buf_curr = drill_svc.MathSafeStreamBuffer()
    accum_curr = ""
    for ch in ["订阅制 ", "$15", "/month", " 又提供替代锚点，需先验证 ", "$|E_d|>1$", " 再降。"]:
        out = buf_curr.feed(ch)
        if out:
            accum_curr += out
            assert drill_svc.count_unclosed_math_delimiters(accum_curr) == 0
    accum_curr += buf_curr.flush()
    assert "$15/month" in accum_curr
    assert "$|E_d|>1$" in accum_curr

    # 3. CJK substring guard: "需先验证" MUST NOT false-match Bayesian "先验" -> "先验概率与基率".
    prereqs = drill_svc.extract_prereq_concepts(
        answer_markdown="订阅制 $15/month 又提供替代锚点，实际弹性可能被压低，需先验证 $|E_d|>1$ 再降价。",
        question="单价从 $100 降到 $80 时如何结合需求价格弹性判断？",
        language="zh",
    )
    labels = [p.label for p in prereqs]
    assert not any("先验概率" in lbl for lbl in labels), f"False-positive Bayesian prereq: {labels}"

    # Genuine Bayesian "先验概率" still triggers Bayesian prerequisites.
    bayes_prereqs = drill_svc.extract_prereq_concepts(
        answer_markdown="更新后验前需要先确定先验分布与似然函数。",
        question="如何理解先验和后验的关系？",
        language="zh",
    )
    assert any("先验" in p.label or "条件概率" in p.label for p in bayes_prereqs)

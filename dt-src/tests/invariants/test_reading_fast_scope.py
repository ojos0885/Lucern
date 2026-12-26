"""Page provenance for the desktop reader's read-only quick answers."""

from __future__ import annotations

import json

import pytest

from deeptutor.services.session import btw_service

MID = "abcdef1234567890"


def _book(root, count=3):
    book = root / MID
    pages = book / "units"
    pages.mkdir(parents=True)
    for i, text in enumerate(["INTRODUCTION", "石桥站水位从 38 到 56", "渡口站水位从 42 到 48"], 1):
        (pages / f"{i:04d}.txt").write_text(text, encoding="utf-8")
    (book / "manifest.json").write_text(
        json.dumps(
            {
                "material_id": MID,
                "filename": "river.pdf",
                "unit": "page",
                "unit_count": count,
            }
        ),
        encoding="utf-8",
    )
    return pages


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "question",
    [
        "根据本书，比较石桥站与渡口站的水位变化。",
        "请比较第 2、3 页",
        "Compare pages 2 and 3",
    ],
)
async def test_scope_reaches_prompt_and_links_to_both_sources(tmp_path, monkeypatch, question):
    _book(tmp_path)
    captured = []

    async def reply(prompt, **kwargs):
        captured.append((prompt, kwargs["system_prompt"]))
        yield "石桥站多涨 12 厘米 [p.2] [p.3]。"

    monkeypatch.setattr(btw_service, "stream", reply)
    events = [
        e
        async for e in btw_service.stream_btw_question(
            question=question,
            material_id=MID,
            locator=1,
            reading_root=tmp_path,
            search_scope={"scope": "book"},
        )
    ]
    assert len(captured) == 1
    assert events[0]["data"]["locator"] == 2
    assert events[0]["data"]["reference_locators"][:2] == [2, 3]
    prompt, system = captured[0]
    assert "石桥站水位从 38" in prompt and "渡口站水位从 42" in prompt
    assert "[p.2]" in prompt and "[p.3]" in prompt
    assert "[p.1]" not in system
    assert not list(tmp_path.glob("*.sqlite3*"))


@pytest.mark.asyncio
async def test_section_without_bounds_never_guesses_or_calls_provider(tmp_path, monkeypatch):
    _book(tmp_path)

    async def forbidden(*a, **kw):
        pytest.fail("No model call before the requested section is determined")
        yield ""

    monkeypatch.setattr(btw_service, "stream", forbidden)
    events = [
        e
        async for e in btw_service.stream_btw_question(
            question="这一节讲什么？",
            material_id=MID,
            locator=1,
            reading_root=tmp_path,
            search_scope={"scope": "section"},
        )
    ]
    assert events[0]["data"]["reference_locators"] == []
    assert events[-1]["event"] == "done" and "页" in events[-1]["data"]["answer"]


@pytest.mark.asyncio
async def test_section_never_reads_the_other_station_or_uses_stale_fts(tmp_path, monkeypatch):
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex

    _book(tmp_path)
    index = DocumentFtsIndex(tmp_path / "doc_fts.sqlite3")
    index.index_material_units(
        material_id=MID,
        title="River",
        revision="1",
        units=[
            (2, "石桥站水位 STALE_INDEX"),
            (3, "渡口站水位"),
        ],
    )
    captured = []

    async def reply(prompt, **kwargs):
        captured.append(prompt)
        yield "石桥站 [p.2]。"

    monkeypatch.setattr(btw_service, "stream", reply)
    events = [
        e
        async for e in btw_service.stream_btw_question(
            question="比较石桥站和渡口站的水位",
            material_id=MID,
            locator=2,
            reading_root=tmp_path,
            search_scope={"scope": "section", "page_from": 1, "page_to": 2},
        )
    ]
    assert "石桥站水位从 38" in captured[0]
    assert "渡口站水位从" not in captured[0] and "STALE_INDEX" not in captured[0]
    assert 3 not in events[0]["data"]["reference_locators"]


@pytest.mark.asyncio
async def test_index_hits_are_only_candidates_and_can_reach_a_late_page(tmp_path, monkeypatch):
    from deeptutor.services.rag.doc_fts import DocumentFtsIndex

    units = _book(tmp_path, 450)
    (units / "0401.txt").write_text("Oceanography FRESH_UNIT", encoding="utf-8")
    index = DocumentFtsIndex(tmp_path / "doc_fts.sqlite3")
    index.index_material_units(
        material_id=MID,
        title="River",
        revision="1",
        units=[
            (401, "Oceanography STALE_INDEX"),
        ],
    )
    captured = []

    async def reply(prompt, **kwargs):
        captured.append(prompt)
        yield "Oceanography [p.401]."

    monkeypatch.setattr(btw_service, "stream", reply)
    events = [
        e
        async for e in btw_service.stream_btw_question(
            question="Oceanography",
            material_id=MID,
            locator=2,
            reading_root=tmp_path,
            search_scope={"scope": "book"},
            language="en",
        )
    ]
    assert "FRESH_UNIT" in captured[0] and "STALE_INDEX" not in captured[0]
    assert events[0]["data"]["locator"] == 401
    monkeypatch.setattr(
        "deeptutor.multi_user.learning_access.learning_material_allowed", lambda mid: False
    )
    restricted = [
        e
        async for e in btw_service.stream_btw_question(
            question="Oceanography",
            material_id=MID,
            locator=2,
            reading_root=tmp_path,
            search_scope={"scope": "book"},
            language="en",
        )
    ]
    assert restricted[0]["data"]["reference_locators"] == []
    assert all("FRESH_UNIT" not in c for c in captured[1:])


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("language", "question", "judgment"),
    [
        ("zh", "能从这两组记录断定哪个站第六分钟更高吗？简要说明。", True),
        ("zh", "这两站能确定吗？如果不能请假设匀速并分别估算。", False),
        ("zh", "平均每分钟变化多少？列出算式。", False),
        ("en", "Can we tell which was higher at the midpoint?", True),
        ("en", "Can you determine the midpoint assuming a steady rate?", False),
    ],
)
async def test_sufficiency_check_does_not_replace_estimation(
    tmp_path, monkeypatch, language, question, judgment
):
    _book(tmp_path)
    captured = []

    async def reply(prompt, **kwargs):
        captured.append((prompt, kwargs["system_prompt"]))
        yield "Observation [p.2]."

    monkeypatch.setattr(btw_service, "stream", reply)
    _ = [
        e
        async for e in btw_service.stream_btw_question(
            question=question,
            material_id=MID,
            locator=2,
            reading_root=tmp_path,
            search_scope={"scope": "book"},
            language=language,
        )
    ]
    prompt, instruction = captured[0]
    assert question in prompt
    # Require a verdict and a sourced reason. Estimation questions must
    # remain free to use the learner's explicit modeling assumption.
    cues = (
        (
            "only whether the evidence",
            "missing observation",
            "page citation",
            "Omit hypothetical values",
        )
        if language == "en"
        else ("先判断能否确定", "缺少的观测", "标注页码", "保留实际过程的各种可能")
    )
    assert all((cue in instruction) is judgment for cue in cues)


@pytest.mark.parametrize(
    "question", ["这两组记录能说明什么？", "What can we infer from these two observations?"]
)
def test_followup_rereads_cited_pages_within_the_active_scope(tmp_path, question):
    from deeptutor.api.contracts.responses.btw import BtwReadingScope
    from deeptutor.services.session.btw_pages import read_pages

    _book(tmp_path)
    prior = {"scope": "book", "recent_pages": [2, 3]}
    result = read_pages(tmp_path, MID, 2, question, prior)
    assert "石桥站水位" in result.text and "渡口站水位" in result.text
    assert set(result.references) >= {2, 3}
    assert BtwReadingScope.model_validate(prior).recent_pages == [2, 3]
    section = {**prior, "scope": "section", "page_from": 1, "page_to": 2}
    for result in (
        read_pages(tmp_path, MID, 2, question, section),
        read_pages(tmp_path, MID, 2, question, prior, anchored=True),
        read_pages(tmp_path, MID, 2, "第 2 页的情况？", prior),
        read_pages(tmp_path, MID, 2, "What about this page?", prior),
    ):
        assert 3 not in result.references and "渡口" not in result.text
    for bad in ([1, 2, 3, 4, 5], [-1], [True], ["2"], [100000]):
        with pytest.raises(ValueError):
            BtwReadingScope.model_validate({**prior, "recent_pages": bad})


@pytest.mark.asyncio
async def test_lookup_gap_on_multiple_pages_does_not_license_a_claim_about_the_whole_book(
    tmp_path, monkeypatch
):
    _book(tmp_path)
    prompts = []

    async def reply(prompt, **kwargs):
        prompts.append(kwargs["system_prompt"])
        yield "这两页没有给出中午的读数。"

    monkeypatch.setattr(btw_service, "stream", reply)
    events = [
        event
        async for event in btw_service.stream_btw_question(
            question="比较第 2、3 页，中午的读数是多少？不要猜。",
            material_id=MID,
            locator=1,
            reading_root=tmp_path,
            search_scope={"scope": "book"},
        )
    ]
    assert events[0]["data"]["reference_locators"] == [2, 3]
    assert len(prompts) == 1
    assert "[p.N]" in prompts[0] and "全书" in prompts[0] and "一句话" in prompts[0]


@pytest.mark.parametrize(
    "question,subject,absent,unrelated",
    [
        (
            "请问晚上七点的风速是多少？不要猜。",
            "风速",
            "没有记录晚间风速。",
            "没有记录风向。",
        ),
        (
            "Evening pressure? Do not guess.",
            "Pressure",
            "Pressure was never measured at night.",
            "Humidity was never measured at night.",
        ),
    ],
)
def test_source_lookup_prefers_a_matching_measurement_gap_only_among_equal_matches(
    tmp_path, question, subject, absent, unrelated
):
    from deeptutor.services.session.btw_pages import read_pages

    pages = _book(tmp_path, 6)
    for n, text in enumerate([subject] * 4 + [f"{subject}.\n{unrelated}", absent], 1):
        (pages / f"{n:04d}.txt").write_text(text, encoding="utf-8")
    result = read_pages(tmp_path, MID, 2, question, {"scope": "book"})
    assert len(result.references) == 4
    assert 6 in result.references and absent in result.text
    assert 5 not in result.references
    assert result.references[0] == 2
    plain = read_pages(tmp_path, MID, 2, subject, {"scope": "book"})
    assert 6 not in plain.references
    local = {"scope": "section", "page_from": 1, "page_to": 5}
    assert 6 not in read_pages(tmp_path, MID, 2, question, local).references
    assert read_pages(tmp_path, MID, 2, question, local, anchored=True).references == (2,)

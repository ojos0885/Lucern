"""Cross-entry invariants for step evidence and issued whiteboard lessons."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import copy
import json
import sqlite3

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import mastery_path as routes
from deeptutor.learning import whiteboard_compiler as board
from deeptutor.learning.storage import LearningStore
from deeptutor.services.practice import quick_check_grader as grader
from deeptutor.services.practice.learner_model import compute_kc_mastery_states
from deeptutor.services.practice.step_scaffold_runtime import StepScaffoldRuntime
from tests.learning.test_step_scaffold_fire_wiring import (
    _build_prereq_progress,
    _init_cognition_and_practice_db,
    _single_step_l2_spec,
)

NOW = 1_700_200_000.0
PATH = "path_evidence"
KP = "kp.target"
BASE = f"/topics/{PATH}"
GET = f"{BASE}/whiteboard-frames/{KP}"
POST = f"{BASE}/quick-check/grade"


@pytest.fixture
def store(tmp_path):
    storage = LearningStore(tmp_path / "learning")
    storage.save(_build_prereq_progress(PATH, NOW))
    return storage


def _start(tmp_path, store, *, count=1, mode="L2"):
    db = tmp_path / "cognition.db"
    _init_cognition_and_practice_db(db, with_notebook_rows=True)
    runtime = StepScaffoldRuntime(learning_store=store, cognition_db_path=db)
    spec = _single_step_l2_spec()
    spec.steps = [
        spec.steps[0].model_copy(update={"step_index": i, "step_id": f"s{i}"})
        for i in range(1, count + 1)
    ]
    created = runtime.start_session(
        path_id=PATH, atlas_kc_id="kc.target", mode=mode, problem_spec=spec, seed=1,
    )
    return runtime, created["session_id"], db


def _submit(rt, sid, step="s1", answer="2", **extra):
    return rt.submit_step(
        session_id=sid, path_id=PATH, step_id=step, answer=answer,
        confidence="certain", now=NOW, **extra,
    )


def _evidence(store, db):
    with closing(sqlite3.connect(db)) as conn:
        rows = [
            conn.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
            for table in ("cognitive_evidence_log", "practice_implicit_credit_events", "learner_kc_state")
        ]
        kc = conn.execute(
            "SELECT kc_id FROM cognitive_evidence_log WHERE source_ref_id LIKE 'prob.fire.l2:%' LIMIT 1"
        ).fetchone()
    states = compute_kc_mastery_states(db, now=NOW + 1)
    return store.load(PATH).model_dump(), states[kc[0]] if kc else {}, rows


def test_order_double_click_reconnect_and_wrong_replay_do_not_mint_evidence(tmp_path, store):
    rt, sid, db = _start(tmp_path, store, count=3)
    before = _evidence(store, db)
    with pytest.raises(ValueError, match="first unfinished"):
        _submit(rt, sid, "s3")
    assert _evidence(store, db) == before
    session = store.load(PATH).step_scaffold_sessions[sid]
    assert session.current_step_index == 0 and session.completed_step_ids == []

    first = _submit(rt, sid)
    before = _evidence(store, db)
    assert _submit(rt, sid, answer="99") == first
    assert _evidence(store, db) == before
    assert before[1]["verified_attempts"] == 1
    assert _submit(rt, sid, "s2")["next_step_index"] == 2
    # Both requests pass the same external validation. Only the transaction can
    # decide which request performs the completion transition.
    with ThreadPoolExecutor(max_workers=2) as pool:
        receipts = list(pool.map(lambda _: _submit(rt, sid, "s3"), range(2)))
    assert receipts[0] == receipts[1]
    assert receipts[0]["independent_pass"] and not receipts[0]["assisted"]
    assert set(receipts[0]["fire_credited_kp_ids"]) == {"kp.hop1", "kp.hop2"}
    after = _evidence(store, db)
    assert after[1]["verified_attempts"] == 3
    assert len(after[2][1]) == 2
    assert len(after[0]["quiz_attempts"]) == 3
    assert after[0]["step_scaffold_sessions"][sid]["completed"]
    assert after[0]["repetition_states"]["kp.hop1"]["consecutive_implicit_count"] == 1
    fresh = StepScaffoldRuntime(learning_store=store, cognition_db_path=db)
    assert _submit(fresh, sid, "s3") == receipts[0]
    assert _submit(fresh, sid, "s1", "99") == first
    assert _evidence(store, db) == after


def test_submit_route_rejects_gaps_and_replays_a_committed_receipt(client, store, tmp_path, monkeypatch):
    rt, sid, db = _start(tmp_path, store, count=3)
    monkeypatch.setattr(routes, "_get_step_scaffold_runtime", lambda: rt)
    url = f"/step-scaffold/{sid}/submit"
    body = {"session_id": sid, "step_id": "s3", "answer": "2", "confidence": "certain"}
    before = store.load(PATH)
    assert client.post(url, json=body).status_code == 422
    assert store.load(PATH) == before
    body["step_id"] = "s1"
    receipt = client.post(url, json=body)
    assert receipt.status_code == 200 and receipt.json()["assisted"] is False
    saved = _evidence(store, db)
    monkeypatch.setattr(routes, "_get_step_scaffold_runtime", lambda: StepScaffoldRuntime(
        learning_store=store, cognition_db_path=db,
    ))
    body["answer"] = "99"
    assert client.post(url, json=body).json() == receipt.json()
    assert _evidence(store, db) == saved
    with pytest.raises(ValueError, match="new session"):
        rt.start_session(
            path_id=PATH, atlas_kc_id="kc.target", mode="L2", seed=1,
            session_id=sid, problem_spec=_single_step_l2_spec(),
        )


@pytest.mark.parametrize("help_used", ["reveal", "hint", "branch", "correction"])
def test_assistance_is_shared_by_runtime_storage_and_fire(tmp_path, store, monkeypatch, help_used):
    rt, sid, db = _start(tmp_path, store, mode="L1" if help_used == "hint" else "L2")
    if help_used == "reveal":
        monkeypatch.setattr(
            "deeptutor.services.settings.interface_settings.get_guidance_policy", lambda: {},
        )
        rt.reveal_worked_example(sid, path_id=PATH, now=NOW - 1)
        # Even an obsolete in-memory copy must not bypass the persisted assistance.
        rt._sessions[sid][0].worked_example_revealed = False
    elif help_used == "hint":
        rt.request_hint(session_id=sid, step_id="s1", path_id=PATH, level=1)
    elif help_used == "correction":
        assert not _submit(rt, sid, answer="99")["is_correct"]
    # The cognition ledger also counts an independently verified wrong observation.
    prior_verified = _evidence(store, db)[1].get("verified_attempts", 0)
    prior = store.load(PATH).mastery_levels.copy()
    extra = {"sub_scaffold_answer": "2"} if help_used == "branch" else {}
    result = _submit(rt, sid, **extra)
    assert result["session_completed"] and result["assisted"]
    assert not result["independent_pass"] and not result["verified_attempts_incremented"]
    assert not result["mastery_updated"] and result["mastery_tier"] != "provisional_mastered"
    assert not result["fire_credited_kp_ids"]
    progress = store.load(PATH)
    assert progress.mastery_levels == prior and not progress.quiz_attempts[-1].independent
    assert progress.step_scaffold_sessions[sid].attempts[-1].assisted
    assert not any(ev.source == "fire_implicit" for ev in progress.learning_evidence)
    before = _evidence(store, db)
    assert before[1]["verified_attempts"] == prior_verified
    assert before[1]["assisted_attempts"] == 1
    assert _submit(rt, sid) == result
    assert _evidence(store, db) == before


PHASES = ["p1_hook", "p2_build", "p2_build", "p3_l0_demo"]


def _deck(*, ai=False):
    prefix = "ai_" if ai else ""
    frames = []
    for i, phase in enumerate(PHASES, 1):
        fid = f"{prefix}f{i}"
        frames.append(board.WhiteboardLessonFrame(
            frame_id=fid, frame_index=i, lesson_phase=phase, keypoint_zh=f"标题{i}",
            blocks=[board.DiagramSvgBlock(id=f"vis{i}", svg="<svg/>")],
            narration=board.WhiteboardNarration(spoken_narration_zh=f"讲述{i}", duration_ms=2000),
            quick_check=board.WhiteboardQuickCheckSpec(
                check_id=f"c{i}", kc_id=KP, question_zh="求值",
                expected_answer_canonical="0" if ai else "2",
                anchor_frame_id=fid, anchor_block_id=f"{fid}_board",
            ) if i < 3 else None,
        ))
    return board.WhiteboardLessonDeck(
        deck_id="ai" if ai else "base", path_id=PATH, kp_id=KP, frames=frames,
        source_mode="cloud_llm_stream" if ai else "offline_compiled",
        estimated_minutes=1, total_frames=4,
    )


@pytest.fixture
def client(monkeypatch, store):
    async def upgrade(*args, **kwargs):
        return _deck(ai=True)

    monkeypatch.setattr(routes, "LearningStore", lambda: store)
    monkeypatch.setattr(routes, "_DEFAULT_LEARNING_STORE_CLS", lambda: store)
    monkeypatch.setattr(board, "compile_whiteboard_deck", lambda *a, **kw: _deck())
    monkeypatch.setattr(board, "compile_ai_whiteboard_deck", upgrade)
    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as api:
        yield api


def _grade(client, frame="f1", check="c1", answer="2", deck=None):
    data = dict(kp_id=KP, frame_id=frame, check_id=check, learner_answer=answer)
    if deck is not None:
        data["deck_id"] = deck
    return client.post(POST, json=data)


def test_only_exact_issued_pairs_can_write_and_expiry_requires_reload(client, store, monkeypatch):
    before = store.load(PATH)
    assert _grade(client).status_code == 409
    assert client.get(GET).json()["deck_id"] == "base"
    for frame, check in [("f1", "c2"), ("f2", "c1"), ("f3", "c1"), ("missing", "bad")]:
        for version in (None, "base"):
            assert _grade(client, frame, check, deck=version).status_code == 409
    assert _grade(client, deck="ai").status_code == 409
    assert client.get(GET, params={"ai_live": True}).json()["deck_id"] == "ai"
    assert _grade(client).status_code == 409
    assert _grade(client, "ai_f1", deck="base").status_code == 409
    assert _grade(client, "f1", deck="ai").status_code == 409
    duplicate = _deck()
    duplicate.frames[1].quick_check.check_id = "c1"
    grader.remember_whiteboard_deck(store, duplicate)
    assert _grade(client).status_code == 409
    empty = _deck()
    empty.frames[0].quick_check.expected_answer_canonical = ""
    grader.remember_whiteboard_deck(store, empty)
    assert _grade(client).status_code == 409
    for frame in empty.frames:
        frame.quick_check = None
    grader.remember_whiteboard_deck(store, empty)
    assert _grade(client).status_code == 409
    monkeypatch.setattr(grader, "_SNAPSHOT_TTL", -1)
    client.get(GET)
    assert _grade(client, deck="base").status_code == 409
    assert store.load(PATH) == before


@pytest.mark.asyncio
async def test_workspace_eviction_and_change_during_grade_fail_closed(monkeypatch, tmp_path, store):
    other = LearningStore(tmp_path / "other")
    other.save(_build_prereq_progress(PATH, NOW))
    before = store.load(PATH)
    monkeypatch.setattr(grader, "_SNAPSHOT_LIMIT", 1)
    monkeypatch.setattr(grader, "_snapshots", OrderedDict())
    grader.remember_whiteboard_deck(store, _deck())

    async def grade(target, version=None):
        return await grader.grade_quick_check(
            path_id=PATH, kp_id=KP, deck_id=version, frame_id="f1", check_id="c1",
            learner_answer="", guidance_policy="strict_lock", learning_store=target,
        )

    with pytest.raises(grader.WhiteboardReloadRequired):
        await grade(other, "base")

    async def change_deck(**kwargs):
        grader.remember_whiteboard_deck(store, _deck(ai=True))
        return "correct", "ok", "ok"

    monkeypatch.setattr(grader, "_tier3_tutor_fallback", change_deck)
    with pytest.raises(grader.WhiteboardReloadRequired):
        await grade(store)
    with pytest.raises(grader.WhiteboardReloadRequired):
        await grade(store, "base")
    assert store.load(PATH) == before
    assert other.load(PATH).version == before.version


def test_progress_is_deduplicated_versioned_and_never_promotes_mastery(client, store):
    with store.transaction(PATH) as tx:
        tx.progress.quick_check_passed_ids[KP] = ["stale", "stale"]
        tx.progress.whiteboard_last_frame[KP] = "retired"
        tx.progress.familiar_progress[KP] = 0.1
        tx.touch()
    before = store.load(PATH)
    deck = client.get(GET).json()
    assert deck["last_frame_id"] is None and deck["familiar_progress"] == 0.1
    wrong = _grade(client, answer="7").json()
    assert wrong["verdict"] != "correct" and wrong["familiar_progress"] == 0.1
    assert store.load(PATH).lesson_phase_states == before.lesson_phase_states
    correct = _grade(client).json()  # legacy client, exact and unique in current deck
    assert correct["verdict"] == "correct" and correct["familiar_progress"] == 0.7
    state = store.load(PATH)
    assert _grade(client, deck="base").json()["familiar_progress"] == 0.7
    assert store.load(PATH) == state
    with store.transaction(PATH) as tx:
        tx.progress.quick_check_passed_ids[KP] += ["c1", "junk"]
        tx.touch()
    assert _grade(client, "f2", "c2", "7").json()["familiar_progress"] == 0.7
    resumed = client.get(GET).json()
    assert resumed["last_frame_id"] == "f2" and resumed["familiar_progress"] == 0.7
    assert client.get(GET, params={"ai_live": True}).json()["last_frame_id"] is None
    assert _grade(client, "f1", deck="base").json()["verdict"] == "correct"
    ai = _grade(client, "ai_f2", "c2", "0", "ai").json()
    assert ai["verdict"] == "correct" and ai["familiar_progress"] == 0.7
    assert not ai["mutates_verified_mastered"] and not ai["mutates_fsrs"]
    assert store.load(PATH).quick_check_passed_ids[KP] == ["c2"]
    assert _grade(client, "ai_f1", "c1", "0").json()["familiar_progress"] == 1
    final = store.load(PATH)
    for key in ("repetition_states", "mastery_levels", "delayed_recall_verified_kps",
                "learning_evidence", "quiz_attempts"):
        assert getattr(final, key) == getattr(before, key)


def _ai_payload():
    return [
        dict(
            frame_index=i, lesson_phase=phase, keypoint=f"概念{i}",
            board_markdown=f"板书{i}", spoken_narration=f"讲述内容{i}",
            quick_check={"question": "零减零是多少？", "expected_answer": 0},
        )
        for i, phase in enumerate(PHASES, start=1)
    ]


async def _compile(monkeypatch, base, frames):
    class Client:
        async def complete_messages(self, *_args, **_kwargs):
            return json.dumps({"frames": frames}, ensure_ascii=False)

    monkeypatch.setattr(board, "compile_whiteboard_deck", lambda *args, **kw: base)
    monkeypatch.setattr("deeptutor.services.llm.client.get_llm_client", Client)
    return await board.compile_ai_whiteboard_deck(KP, path_id=PATH)


@pytest.mark.asyncio
@pytest.mark.parametrize("slot", [0, 1, 2, 3])
@pytest.mark.parametrize("defect", ["absent", "blank", "object", "index", "phase", "bad_check", "unlabelled"])
async def test_invalid_ai_slot_aborts_whole_upgrade(monkeypatch, slot, defect):
    base, frames = _deck(), _ai_payload()
    base.last_frame_id = "f3"
    if defect == "absent":
        frames.pop(slot)
    elif defect == "unlabelled":
        del frames[slot]["frame_index"]
    else:
        frames[slot].update({
            "blank": {"board_markdown": "  "},
            "object": {"keypoint": {"title": "heading"}},
            "index": {"frame_index": True},
            "phase": {"lesson_phase": "p5_l2_transfer"},
            "bad_check": {"quick_check": {"question": "?", "expected_answer": False}},
        }[defect])
    assert await _compile(monkeypatch, base, frames) is base
    assert base.last_frame_id == "f3"


@pytest.mark.asyncio
@pytest.mark.parametrize("left,right", [("$", "$"), ("$$", "$$"), (r"\(", r"\)"), (r"\[", r"\]")])
async def test_ai_slots_formula_boundaries_zero_and_deck_identity(monkeypatch, left, right):
    base, frames = _deck(), _ai_payload()
    formula = left + "x+y+z+u+v+w" + right
    frames[0]["keypoint"] = "示" * 20 + formula + "尾"
    frames[1]["board_markdown"] = "示" * 1998 + formula + "尾"
    frames[2]["board_markdown"] = "示例" + formula
    upgraded = await _compile(monkeypatch, base, frames)
    assert upgraded.source_mode == "cloud_llm_stream" and upgraded.total_frames == 4
    assert upgraded.deck_id != base.deck_id and upgraded.last_frame_id is None
    assert upgraded.frames[0].keypoint_zh == "示" * 20 + "…"
    assert upgraded.frames[1].blocks[1].markdown == "示" * 1998 + "…"
    assert "x+y+z+u+v+w" in upgraded.frames[2].blocks[1].markdown
    for idx, frame in enumerate(upgraded.frames, 1):
        assert frame.frame_index == idx and frame.lesson_phase == PHASES[idx - 1]
        assert frame.blocks[2].id == f"vis{idx}"
        assert frame.quick_check.expected_answer_canonical == "0"
        assert frame.quick_check.anchor_frame_id == frame.frame_id
        assert frame.quick_check.anchor_block_id == frame.blocks[1].id
        assert frame.narration.spoken_narration_zh == f"讲述内容{idx}"
        assert frame.narration.captions[0].block_id == frame.blocks[1].id
    assert (await _compile(monkeypatch, base, frames)).deck_id == upgraded.deck_id
    frames[0]["quick_check"]["expected_answer"] = "1"
    assert (await _compile(monkeypatch, base, frames)).deck_id != upgraded.deck_id
    for field in ["keypoint", "board_markdown"]:
        invalid = copy.deepcopy(frames)
        invalid[1][field] = "示" * 25 + left + "x"
        assert await _compile(monkeypatch, base, invalid) is base


@pytest.mark.asyncio
async def test_rewritten_lesson_keeps_topic_card_with_its_explanation(monkeypatch):
    base, frames = _deck(), _ai_payload()
    base.frames[0].keypoint_zh = "同素异形体"
    base.frames[1].keypoint_zh = "看分散质粒径"
    base.frames[0].blocks.append(
        board.MicroChartBlock(
            id="f1_anatomy",
            title_zh="看分散质粒径",
            chart_type="formula_anatomy_card",
            normalized_spec=board.FormulaAnatomyCardSpec(title_zh="看分散质粒径"),
        )
    )
    frames[1]["keypoint"] = "微粒大小告诉我们什么"
    upgraded = await _compile(monkeypatch, base, frames)
    slots = [f.frame_index for f in upgraded.frames if any(b.id == "f1_anatomy" for b in f.blocks)]
    assert slots == [2]
    assert base.frames[0].blocks[-1].id == "f1_anatomy"
    for index, frame in enumerate(upgraded.frames, 1):
        assert any(b.id == f"vis{index}" for b in frame.blocks)
        assert frame.quick_check.anchor_frame_id == frame.frame_id
        assert frame.narration.captions[0].block_id == frame.blocks[1].id

"""Malformed Calc300 submissions must not leak answers or break the next grade."""

import os
import random
from time import monotonic

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.calc_drill import CalcGradeResponse, CalcSessionResponse
from deeptutor.api.routers import calc_drill
from deeptutor.services.practice.calc_drill import generate_problem, load_curriculum
from deeptutor.services.practice.misconceptions import MISCONCEPTION_TAXONOMY
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry
from tests.practice._sympy_timing import collect_pending_cycles
from tests.practice.test_calc300_answer_formats import _typed_answers


@pytest.fixture()
def grade_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DEEPTUTOR_HOME", str(tmp_path))
    SQLiteStoreRegistry.reset_all(runtime_home=True)
    app = FastAPI()
    app.include_router(calc_drill.router)
    try:
        with TestClient(app) as client:
            yield client
    finally:
        SQLiteStoreRegistry.reset_all(runtime_home=True)


@pytest.mark.parametrize(
    ("level", "seed", "bad"),
    [
        (1, 0, "9**9**9"),
        (25, 10, r"\\frac{1}{"),
        (51, 6, "(" * 900 + "1" + ")" * 900),
        (92, 50, "a+" * 960 + "1"),
        (104, 768107526, "错×算！" * 450),
        (145, 0, r"\ln{(-3)}+C"),
        (179, 0, "1/(1/0)"),
        (181, 2133718740, "0/0"),
        (209, 1, "C*exp(9999999)"),
        (217, 5, "C1*(sin(x))**(9**9)+C2"),
        (232, 5, r"\begin{pmatrix}1&2\\3\end{bmatrix}"),
        (249, 1, "[[1,2],[3,1/0]]"),
        (266, 3, "(1, 2, 9**9**9)"),
        (274, 2, "NAN"),
        (300, 2_147_483_647, "1e-9999999"),
    ],
)
def test_invalid_then_valid_grade(grade_client, level, seed, bad):
    problem = generate_problem(level, seed)
    uri = f"/levels/{level}/grade"
    start = monotonic()
    response = grade_client.post(uri, json={"answer": bad, "seed": seed})
    assert response.status_code == 200
    result = CalcGradeResponse.model_validate(response.json())
    assert not result.passed
    assert result.level_no == level and result.seed == seed
    assert not result.expected_latex
    assert result.misconception_code and not result.mutates_learner_kc_state
    assert monotonic() - start < 5
    response = grade_client.post(uri, json={"answer": problem.expected_answer, "seed": seed})
    assert response.status_code == 200
    corrected = CalcGradeResponse.model_validate(response.json())
    assert corrected.passed
    assert corrected.expected_latex == problem.expected_latex
    assert not corrected.mutates_learner_kc_state


def test_grading_contract_stops_oversized_requests_and_invalid_seeds(grade_client):
    for raw, seed in (("x" * 2001, 0), ("0", -1), ("1", 2**31), ("1", 2**63)):
        response = grade_client.post("/levels/1/grade", json={"seed": seed, "answer": raw})
        assert response.status_code == 422
    assert grade_client.get("/weakness-radar?track=M1").json()["total_attempts"] == 0


# Seven representative levels in the ordinary gate, or all 300 in a full sweep.
_LEVELS = (
    range(1, 301)
    if os.getenv("LUCERN_CALC300_HTTP_ALL") == "1"
    else (1, 92, 145, 188, 214, 249, 300)
)


@pytest.mark.parametrize("level", _LEVELS)
def test_session_replays_seeds_and_grades_only_complete_defined_answers(grade_client, level):
    spec = load_curriculum()[level - 1]
    rng = random.Random(31873 * level + 871245)
    # Include batches that wrap around the signed 32-bit seed range.
    seed = 2_147_483_647 - rng.randrange(7900) if level % 2 else rng.randrange(2**31)
    body = {"seed": seed, "track": rng.choice(spec.kaoyan_tracks), "count": 5}
    path = f"/levels/{level}"
    first = grade_client.post(path + "/session", json=body)
    replay = grade_client.post(path + "/session", json=body)
    assert first.status_code == replay.status_code == 200
    assert first.json() == replay.json()
    session = CalcSessionResponse.model_validate(first.json())
    assert session.level_no == level and session.track == body["track"]
    assert session.generator_id == spec.generator_id and session.domain_id == spec.domain_id
    assert len({item.seed for item in session.items}) == len(session.items) == 5

    for i, item in enumerate(session.items):
        collect_pending_cycles()
        assert item.item_index == i and 0 <= item.seed <= 2**31 - 1
        assert (
            not {"expected_latex", "expected_answer", "distractor_misconceptions"}
            & first.json()["items"][i].keys()
        )
        problem = generate_problem(level, item.seed)
        assert item.prompt_latex == problem.prompt_latex and item.input_kind == problem.input_kind
        valid, poisoned, wrong = _typed_answers(problem, level + i)
        for j, (answer, ok) in enumerate(
            ((poisoned, False), (wrong, False), (valid, True)), start=1
        ):
            response = grade_client.post(
                path + "/grade", json={"track": body["track"], "seed": item.seed, "answer": answer}
            )
            assert response.status_code == 200, (level, item.seed, j)
            grade = CalcGradeResponse.model_validate(response.json())
            assert grade.seed == item.seed and grade.level_no == level
            assert not grade.mutates_learner_kc_state
            assert grade.passed is ok, (level, item.seed, problem.expected_answer, answer)
            assert grade.expected_latex == (problem.expected_latex if ok else "")
            if ok:
                assert grade.misconception_code is None
            else:
                assert grade.misconception_code in MISCONCEPTION_TAXONOMY
            assert grade.level_progress.attempts_count == i * 3 + j
            assert grade.level_progress.pass_count == i + int(ok)

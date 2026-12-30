"""Malformed Calc300 submissions must not leak answers or break the next grade."""

from time import monotonic

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.contracts.responses.calc_drill import CalcGradeResponse
from deeptutor.api.routers import calc_drill
from deeptutor.services.practice.calc_drill import generate_problem
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry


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

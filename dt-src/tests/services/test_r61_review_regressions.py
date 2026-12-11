from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from deeptutor.api.routers import practice
from deeptutor.multi_user import learning_access
from deeptutor.reading import page_repair, service, store
from deeptutor.services.practice import closed_loop_engine as cle, math_verifier as mv


@pytest.mark.parametrize("question", [
    r"计算 $2 + \int_0^2 2x dx$ 的值",
    r"计算 $\int_0^2 2x dx + 2$ 的值",
    r"已知 $\int_0^2 2x dx=4$，求它的两倍",
])
def test_partial_expression_cannot_overwrite_a_correct_answer(question):
    answer, verified, _ = mv.verify_question_answer_deterministically(question, options=None, proposed_answer="6")
    assert not verified
    assert answer == "6"


def test_duplicate_equivalent_options_do_not_become_a_unique_verified_answer():
    answer, verified, _ = mv.verify_question_answer_deterministically(
        r"计算 $\int_0^2 2x dx$", options={"A": "4", "B": "8/2", "C": "2", "D": "0"}, proposed_answer="B",
    )
    assert not verified
    assert answer == "B"


def test_two_sided_limit_needs_valid_samples_on_both_sides():
    assert mv.compute_stem_numerical_answer(r"求极限 $\lim_{x->0} sqrt(x)/10$") is None


@pytest.fixture
def forbidden_material(monkeypatch):
    def deny(*args, **kwargs):
        raise PermissionError("This material is not assigned")

    monkeypatch.setattr(learning_access, "assert_learning_material", deny)
    monkeypatch.setattr(store, "ReadingStore", lambda: SimpleNamespace(manifest=lambda mid: SimpleNamespace(unit_count=2, title="Restricted", render_mode="pdf")))
    monkeypatch.setattr(service, "render_units", lambda *args, **kwargs: SimpleNamespace(text="restricted textbook excerpt"))
    monkeypatch.setattr(page_repair, "render_page", lambda *args: b"restricted page image")


def test_inline_source_denial_is_403_and_does_not_return_text(forbidden_material):
    app = FastAPI()
    app.include_router(practice.router, prefix="/practice")
    with TestClient(app) as client:
        result = client.get("/practice/source-snippet", params={"material_id": "restricted"})
    assert result.status_code == 403
    assert "restricted textbook excerpt" not in result.text


def test_model_context_excludes_unassigned_text_and_images(forbidden_material):
    assert cle._load_reading_excerpt("restricted", 1) == ""
    assert mv.load_pdf_page_data_url("restricted", 1) == ""

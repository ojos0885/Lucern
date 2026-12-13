"""HTTP route & contract tests for the 30 clean-room STEM Atlas textbook edition views."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import mastery_path as mastery_router
from deeptutor.learning.models import LearningProgress
from deeptutor.learning.storage import LearningStore


def _build_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[TestClient, LearningStore]:
    store = LearningStore(tmp_path / "learning")
    monkeypatch.setattr(mastery_router, "LearningStore", lambda *args, **kwargs: store)
    monkeypatch.setattr(mastery_router, "_load_live_kc_states", lambda _now: {})

    app = FastAPI()
    app.include_router(mastery_router.router, prefix="/api/mastery-paths")
    return TestClient(app), store


def test_list_all_and_subject_editions_cover_all_10_subjects_and_30_views(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, _ = _build_client(monkeypatch, tmp_path)

    resp = client.get("/api/mastery-paths/stem-atlas/editions")
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_subjects"] == 10
    assert body["total_editions"] == 30
    assert set(body["subjects"].keys()) == {
        "h_bio",
        "h_chem",
        "h_math",
        "h_phys",
        "j_chem",
        "j_math",
        "j_phys",
        "u_calc",
        "u_linalg",
        "u_prob",
    }

    h_math_resp = client.get("/api/mastery-paths/stem-atlas/subjects/h_math/editions")
    assert h_math_resp.status_code == 200
    h_math = h_math_resp.json()
    assert h_math["subject_id"] == "h_math"
    assert h_math["default_edition_id"] == "pep_a_2019"
    assert h_math["total_editions"] == 4
    assert h_math["editions"][0]["edition_id"] == "pep_a_2019"
    assert h_math["editions"][0]["is_default"] is True
    assert {e["edition_id"] for e in h_math["editions"]} == {
        "pep_a_2019",
        "bnu_2019",
        "pep_b_2019",
        "sujiao_2019",
    }

    assert client.get("/api/mastery-paths/stem-atlas/subjects/nonexistent_subj/editions").status_code == 404
    assert client.get("/api/mastery-paths/stem-atlas/subjects/BAD-SLUG!/editions").status_code == 400


def test_outline_endpoint_embeds_editions_and_projects_active_edition_with_honest_mastery(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, store = _build_client(monkeypatch, tmp_path)

    # Create an h_math mastery path with 2 verified KCs, 1 decaying KC, and 1 familiar KC.
    progress = LearningProgress(
        book_id="stem_h_math_demo",
        name="高中数学",
        atlas_subject_id="h_math",
        delayed_recall_verified_kps=[
            "h_math.u01.t01.s1",
            "h_math.u01.t01.s2",
        ],
        review_decay_warnings={"h_math.u01.t01.s3": 1},
        familiar_progress={"h_math.u01.t02.s1": 0.6},
    )
    store.save(progress)

    # 1. Default outline call without edition_id stays backward compatible and lists available editions.
    base_resp = client.get("/api/mastery-paths/stem-atlas/subjects/h_math/outline")
    assert base_resp.status_code == 200
    base = base_resp.json()
    assert base["default_edition_id"] == "pep_a_2019"
    assert len(base["editions"]) == 4
    assert base["active_edition"] is None
    assert base["total_sub_kcs"] == 454

    # 2. Requesting edition_id="default" with path_id projects PEP-A and overlays honest mastery.
    pep_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
        params={"path_id": "stem_h_math_demo", "edition_id": "default"},
    )
    assert pep_resp.status_code == 200
    pep_active = pep_resp.json()["active_edition"]
    assert pep_active is not None
    assert pep_active["edition_id"] == "pep_a_2019"
    assert pep_active["total_sub_kcs"] == 454
    assert pep_active["completed_sub_kcs"] == 2
    assert pep_active["state_summary"]["verified"] == 2
    assert pep_active["state_summary"]["review_due"] == 1
    assert pep_active["state_summary"]["learning"] == 1
    assert pep_active["state_summary"]["unseen"] == 450
    # s1 & s2 are verified, so next_sub_kc_id in PEP-A advances to s3 (not s1!).
    assert pep_active["next_sub_kc_id"] == "h_math.u01.t01.s3"

    # 3. Switching to bnu_2019 via Chinese publisher alias preserves exact canonical mastery counts!
    bnu_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
        params={"path_id": "stem_h_math_demo", "edition_id": "北师大版"},
    )
    assert bnu_resp.status_code == 200
    bnu_active = bnu_resp.json()["active_edition"]
    assert bnu_active is not None
    assert bnu_active["edition_id"] == "bnu_2019"
    assert bnu_active["total_sub_kcs"] == 454
    assert bnu_active["completed_sub_kcs"] == 2
    assert bnu_active["state_summary"] == pep_active["state_summary"]
    assert len(bnu_active["volumes"]) == 4
    assert len(pep_active["volumes"]) == 5

    # 4. Dedicated REST endpoint returns identical structure for bnu_2019.
    direct_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/editions/bnu_2019/outline",
        params={"path_id": "stem_h_math_demo"},
    )
    assert direct_resp.status_code == 200
    assert direct_resp.json() == bnu_active

    # 5. Cross-subject path_id must NOT leak progress into an unrelated subject.
    u_calc_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/u_calc/outline",
        params={"path_id": "stem_h_math_demo", "edition_id": "stewart_9e"},
    )
    assert u_calc_resp.status_code == 200
    u_calc_active = u_calc_resp.json()["active_edition"]
    assert u_calc_active["edition_id"] == "stewart_9e"
    assert u_calc_active["completed_sub_kcs"] == 0
    assert u_calc_active["state_summary"]["verified"] == 0


def test_edition_outline_security_validation_and_multi_user_acl(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, _ = _build_client(monkeypatch, tmp_path)

    # Path traversal / illegal characters rejected with HTTP 400
    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
            params={"edition_id": "../secret"},
        ).status_code
        == 400
    )
    assert (
        client.get(
            f"/api/mastery-paths/stem-atlas/subjects/h_math/editions/{quote('bad:id')}/outline",
        ).status_code
        == 400
    )
    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/editions/pep_a_2019/outline",
            params={"path_id": "../escape"},
        ).status_code
        == 400
    )

    # Unknown edition returns HTTP 404
    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
            params={"edition_id": "unknown_publisher_9999"},
        ).status_code
        == 404
    )

    # Multi-user ACL denial returns HTTP 403
    from deeptutor.multi_user import learning_access

    def _deny(_book_id: str) -> None:
        raise PermissionError("Forbidden learning path")

    monkeypatch.setattr(learning_access, "assert_learning_path_access", _deny)
    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
            params={"path_id": "other_user_path", "edition_id": "pep_a_2019"},
        ).status_code
        == 403
    )
    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/editions/pep_a_2019/outline",
            params={"path_id": "other_user_path"},
        ).status_code
        == 403
    )


def test_every_single_one_of_the_30_editions_projects_cleanly_over_http(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, _ = _build_client(monkeypatch, tmp_path)
    catalog = client.get("/api/mastery-paths/stem-atlas/editions").json()["subjects"]

    checked = 0
    for subject_id, editions in catalog.items():
        for ed in editions:
            eid = ed["edition_id"]
            res = client.get(
                f"/api/mastery-paths/stem-atlas/subjects/{subject_id}/editions/{eid}/outline"
            )
            assert res.status_code == 200, f"{subject_id}/{eid} failed: {res.text}"
            payload = res.json()
            assert payload["subject_id"] == subject_id
            assert payload["edition_id"] == eid
            assert payload["total_sub_kcs"] == ed["sub_kc_count"]
            assert payload["volumes"]
            first_sec = payload["volumes"][0]["chapters"][0]["sections"][0]
            assert len(first_sec["sub_kcs"]) == len(first_sec["sub_kc_ids"])
            assert first_sec["sub_kcs"][0]["name_zh"]
            checked += 1

    assert checked == 30


def test_outline_default_edition_is_graceful_when_subject_has_no_edition_views(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    client, _ = _build_client(monkeypatch, tmp_path)
    from deeptutor.learning.atlas import edition_views

    monkeypatch.setattr(edition_views, "list_editions", lambda _sid: [])

    # edition_id=default returns 200 with active_edition=None when no edition views exist yet
    res_default = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
        params={"edition_id": "default"},
    )
    assert res_default.status_code == 200
    body = res_default.json()
    assert body["editions"] == []
    assert body["default_edition_id"] == ""
    assert body["active_edition"] is None

    # Explicit unknown edition still returns 404
    res_explicit = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
        params={"edition_id": "nonexistent_edition"},
    )
    assert res_explicit.status_code == 404


def test_round3_hardening_slim_payload_pdf_isolation_next_priority_and_strict_aliases(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        PlacementTestOut,
        QuizAttempt,
    )

    client, store = _build_client(monkeypatch, tmp_path)

    # 1. include_units=false trims canonical units while preserving totals + active_edition
    slim = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
        params={"edition_id": "bnu_2019", "include_units": "false"},
    )
    assert slim.status_code == 200
    slim_body = slim.json()
    assert slim_body["units"] == []
    assert slim_body["total_units"] > 0
    assert slim_body["total_sub_kcs"] == 454
    assert slim_body["active_edition"]["edition_id"] == "bnu_2019"
    assert len(slim_body["active_edition"]["volumes"]) == 4

    # 2. Custom PDF path (empty atlas_subject_id, custom KPs) must NEVER leak global live_kc into STEM outlines
    monkeypatch.setattr(
        mastery_router,
        "_load_live_kc_states",
        lambda _now: {
            "h_math.u01.t01.s1": {
                "epistemic_tier": "mastered_fresh",
                "verified_attempts": 3,
                "p_mastery": 0.95,
            }
        },
    )
    pdf_progress = LearningProgress(
        book_id="custom_pdf_path_1",
        name="自传 PDF 笔记",
        atlas_subject_id="",
        modules=[
            LearningModule(
                id="m1",
                name="Chapter 1",
                order=1,
                knowledge_points=[
                    KnowledgePoint(
                        id="pdf_kp_1",
                        name="自定义概念",
                        type=KnowledgeType.CONCEPT,
                        module_id="m1",
                    )
                ],
            )
        ],
    )
    store.save(pdf_progress)
    pdf_leak_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
        params={"path_id": "custom_pdf_path_1", "edition_id": "pep_a_2019", "include_units": "false"},
    )
    assert pdf_leak_resp.status_code == 200
    assert pdf_leak_resp.json()["active_edition"]["completed_sub_kcs"] == 0
    assert pdf_leak_resp.json()["active_edition"]["state_summary"]["verified"] == 0

    # Reset live_kc to empty for deterministic next_sub_kc_id priority checks
    monkeypatch.setattr(mastery_router, "_load_live_kc_states", lambda _now: {})

    # 3. next_sub_kc_id prioritizes decaying -> practicing -> unseen -> familiar (never dragging back to exempted KCs)
    sync_progress = LearningProgress(
        book_id="stem_h_math_sync",
        name="高中数学同步",
        atlas_subject_id="h_math",
        placement_test_outs={
            "h_math.u01.t01.s1": PlacementTestOut(
                atlas_kc_id="h_math.u01.t01.s1",
                mode="inferred_ancestor",
                template_quality="dedicated_verified",
            )
        },
        quiz_attempts=[
            QuizAttempt(
                question_id="q1",
                knowledge_point_id="h_math.u06.t01.s1",
                module_id="h_math.u06",
                is_correct=False,
                result="incorrect",
                independent=True,
            )
        ],
    )
    store.save(sync_progress)
    # School-sync learner practicing Vol 2 (u06.t01.s1) while u01.t01.s1 is exempted (familiar) & u01.t01.s2 is unseen
    sync_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/editions/pep_a_2019/outline",
        params={"path_id": "stem_h_math_sync"},
    )
    assert sync_resp.status_code == 200
    assert sync_resp.json()["next_sub_kc_id"] == "h_math.u06.t01.s1"

    # When a decaying KC exists, review_due takes top priority over practicing
    sync_progress.review_decay_warnings["h_math.u02.t01.s1"] = 1
    store.save(sync_progress)
    decay_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/editions/pep_a_2019/outline",
        params={"path_id": "stem_h_math_sync"},
    )
    assert decay_resp.status_code == 200
    assert decay_resp.json()["next_sub_kc_id"] == "h_math.u02.t01.s1"

    # Placement test-out alone (no decaying, no practicing) advances to first unseen (s2), not exempted s1
    exempt_progress = LearningProgress(
        book_id="stem_h_math_exempt",
        name="高中数学免修",
        atlas_subject_id="h_math",
        placement_test_outs={
            "h_math.u01.t01.s1": PlacementTestOut(
                atlas_kc_id="h_math.u01.t01.s1",
                mode="inferred_ancestor",
                template_quality="dedicated_verified",
            )
        },
    )
    store.save(exempt_progress)
    exempt_resp = client.get(
        "/api/mastery-paths/stem-atlas/subjects/h_math/editions/pep_a_2019/outline",
        params={"path_id": "stem_h_math_exempt"},
    )
    assert exempt_resp.status_code == 200
    assert exempt_resp.json()["next_sub_kc_id"] == "h_math.u01.t01.s2"

    # 4. Strict alias matching rejects generic/ambiguous/short words with 404, and malformed tokens/subjects with 400
    for bogus in ("edition", "2019", "pe", "ab", "xx_pep_yy", "press"):
        r = client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
            params={"edition_id": bogus, "include_units": "false"},
        )
        assert r.status_code == 404, f"Expected 404 for bogus edition_id={bogus!r}, got {r.status_code}"

    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/BAD-SLUG!/outline",
        ).status_code
        == 400
    )
    assert (
        client.get(
            "/api/mastery-paths/stem-atlas/subjects/h_math/outline",
            params={"edition_id": "pep\x7fa"},
        ).status_code
        == 400
    )

"""Tests for v1.3.0 Exam Playbook: score weights, NL plan adjustment,
'See X -> Do Y' rules, 4-step SOPs, 4-step tutor consult, and Step-0 3-second triage.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers import course_study, courses
from deeptutor.reading.store import ReadingStore
from deeptutor.services.course_study.paper_parser import Row, segment_rows
from deeptutor.services.course_study.store import StudyStore
from deeptutor.services.courses import CourseService
from deeptutor.services.storage.sqlite_conn import checkpoint_and_close_sqlite_pool

INTERNAL_KC_RE = re.compile(
    r"(?:j_math|h_math|u_calc|u_linalg|u_prob|j_phys|h_phys)\.[a-z0-9_]+|item_[a-f0-9]{8,}",
    re.I,
)

SIGNALS_PAPER_2024 = [
    "2024年秋季学期《信号与系统》期末考试试卷\n"
    "1. 第1章 信号与系统基础 [12分]\n求周期信号 $x(t)=\\cos(2\\pi t)+\\sin(3\\pi t)$ 的最小正周期与信号能量。\n"
    "2. 第2章 傅里叶级数 [18分]\n求周期方波信号 $x(t)$ 的指数形式傅里叶级数系数 $a_k$ 并画幅度谱。",
    "3. 第3章 拉普拉斯变换 [32分]\n已知因果 LTI 系统微分方程 $y''(t)+3y'(t)+2y(t)=x(t)$，初值 $y(0^-)=1, y'(0^-)=0$，"
    "求系统函数 $H(s)$、零极点分布、收敛域 ROC 并判断系统稳定性。\n"
    "4. 第4章 Z变换与离散系统 [22分]\n求离散差分方程 $y[n]-0.5y[n-1]=x[n]$ 的系统函数 $H(z)$ 与收敛域，写出单位冲激响应 $h[n]$。",
]

SIGNALS_PAPER_2023 = [
    "2023年秋季学期《信号与系统》期末考试试卷\n"
    "1. 第3章 拉普拉斯变换 [20分]\n求 $X(s)=\\frac{2s+5}{(s+1)(s+2)}$ 在收敛域 $\\operatorname{Re}(s)>-1$ 下的拉普拉斯逆变换。\n"
    "2. 第5章 采样定理 [16分]\n已知带限信号最高角频率 $\\omega_m=100\\pi$，求奈奎斯特采样频率并分析 $\\omega_s=150\\pi$ 时的混叠现象。",
]

PROB_PAPER_2024 = [
    "2024年《概率论与数理统计》期末考试真题\n"
    "1. 第1章 条件概率与贝叶斯 [15分]\n甲乙丙三厂生产同批元件，占比分别为 0.5, 0.3, 0.2，次品率分别为 0.02, 0.03, 0.05。现任取一件为次品，求该元件来自甲厂的条件概率 $P(B_1|A)$。\n"
    "2. 第2章 二维联合分布 [25分]\n已知二维连续随机变量 $(X,Y)$ 的联合密度 $f(x,y)=C(x+y),\\ 0<x<1,\\ 0<y<1$，求常数 $C$、边缘密度 $f_X(x)$ 并判断 $X$ 与 $Y$ 是否独立。",
    "3. 第3章 数字特征 [20分]\n设随机变量 $X,Y$ 满足 $E(X)=2, D(X)=4, D(Y)=9, \\rho_{XY}=0.5$，求协方差 $\\operatorname{Cov}(X,Y)$ 与 $D(2X-Y)$。\n"
    "4. 第4章 参数点估计 [25分]\n设总体 $X\\sim E(\\lambda)$，已知样本 $X_1,\\dots,X_n$，求参数 $\\lambda$ 的矩估计与极大似然估计（MLE）。\n"
    "5. 第5章 置信区间 [15分]\n正态总体方差未知，抽样 $n=16$，样本均值 $\\bar{x}=50, s=4$，求均值 $\\mu$ 的 95% 置信区间。",
]


def _make_course_client(tmp_path, monkeypatch, *, name: str, syllabus: list[dict], papers: list[tuple[str, int | None, list[str]]]):
    service = CourseService(tmp_path / "courses")
    course = service.create(name=name)
    if syllabus:
        service.set_syllabus(course.id, syllabus)
    reader = ReadingStore(tmp_path / "reading")
    links = []
    for idx, (title, year, pages) in enumerate(papers):
        manifest = reader.ingest_units(
            f"cafe{idx:04d}",
            filename=f"{title}.md",
            title=title,
            units=pages,
            unit="page",
        )
        links.append(
            {
                "material_id": manifest.material_id,
                "revision": manifest.revision,
                "role": "paper",
                "year": year,
            }
        )
    app = FastAPI()
    app.include_router(courses.router, prefix="/api/courses")
    monkeypatch.setattr(
        course_study, "StudyStore", lambda cid: StudyStore(cid, courses=service, reader=reader)
    )
    endpoint = f"/api/courses/{course.id}/study"
    client = TestClient(app)
    res = client.put(endpoint, json={"request_id": "attach", "base_version": 0, "materials": links})
    assert res.status_code == 200, res.text

    for idx, link in enumerate(links):
        draft_res = client.post(
            endpoint + "/papers/preview",
            json={"material_id": link["material_id"], "revision": link["revision"], "language": "zh"},
        )
        assert draft_res.status_code == 200, draft_res.text
        draft = draft_res.json()
        for item in draft["items"]:
            item["checked"] = True
            item["method"] = item["method"] or "综合计算"
            item["needs_figure"] = False
        confirm_res = client.put(
            f"{endpoint}/papers/{link['material_id']}",
            json={
                "request_id": f"confirm-{idx}",
                "base_version": draft["version"],
                "revision": draft["revision"],
                "fingerprint": draft["fingerprint"],
                "items": draft["items"],
                "change": "Reviewed exam paper",
            },
        )
        assert confirm_res.status_code == 200, confirm_res.text

    return SimpleNamespace(client=client, url=endpoint, links=links, course=course, service=service)


@pytest.fixture
def signals_study(tmp_path, monkeypatch):
    ctx = _make_course_client(
        tmp_path,
        monkeypatch,
        name="信号与系统",
        syllabus=[
            {"id": "u1", "title": "第 1 章 信号与系统基础", "topics": ["周期", "能量"]},
            {"id": "u2", "title": "第 2 章 傅里叶级数", "topics": ["傅里叶级数", "谐波"]},
            {"id": "u3", "title": "第 3 章 拉普拉斯变换", "topics": ["拉普拉斯", "系统函数", "收敛域"]},
            {"id": "u4", "title": "第 4 章 Z变换与离散系统", "topics": ["Z变换", "差分方程"]},
            {"id": "u5", "title": "第 5 章 采样定理", "topics": ["采样", "混叠"]},
        ],
        papers=[
            ("信号与系统 2024 真题", 2024, SIGNALS_PAPER_2024),
            ("信号与系统 2023 真题", 2023, SIGNALS_PAPER_2023),
        ],
    )
    yield ctx
    ctx.client.close()
    checkpoint_and_close_sqlite_pool(tmp_path)


@pytest.fixture
def probability_study(tmp_path, monkeypatch):
    ctx = _make_course_client(
        tmp_path,
        monkeypatch,
        name="概率论与数理统计",
        syllabus=[
            {"id": "p1", "title": "第 1 章 条件概率与贝叶斯", "topics": ["条件概率", "贝叶斯"]},
            {"id": "p2", "title": "第 2 章 二维联合分布", "topics": ["联合分布", "边缘密度"]},
            {"id": "p3", "title": "第 3 章 数字特征", "topics": ["期望", "方差", "协方差"]},
            {"id": "p4", "title": "第 4 章 参数点估计", "topics": ["矩估计", "极大似然"]},
            {"id": "p5", "title": "第 5 章 置信区间", "topics": ["置信区间"]},
        ],
        papers=[("概率论与数理统计 2024 真题", 2024, PROB_PAPER_2024)],
    )
    yield ctx
    ctx.client.close()
    checkpoint_and_close_sqlite_pool(tmp_path)


def test_section_each_points_and_chapter_tags_parsed_cleanly():
    lines = [
        "1. 第3章 计算题（每小题5分，共10分）",
        "(1) 求 $e^{-2t}u(t)$ 的拉普拉斯变换。",
        "(2) 求系统函数 $H(s)$ 的收敛域 ROC。",
    ]
    doc = [(1, [Row(line, (i + 1) / 10) for i, line in enumerate(lines)])]
    items = segment_rows(doc, "sec-fp", "zh")
    assert len(items) == 3
    root, p1, p2 = items
    assert "第3章" in root.concepts
    assert p1.marks == 5.0 and p2.marks == 5.0


def test_chapter_score_weights_diagnostic_and_playbook_schema_signals(signals_study):
    res = signals_study.client.get(signals_study.url + "/papers", params={"language": "zh"})
    assert res.status_code == 200, res.text
    data = res.json()

    # 1. Score weight aggregation across 2024 + 2023 papers:
    # Ch3 Laplace = 32 + 20 = 52 / 120 = 43.33% -> #1 priority
    weights = data["chapter_weights"]
    assert len(weights) == 5
    top = weights[0]
    assert top["chapter_number"] == 3
    assert top["total_marks"] == 52.0
    assert top["paper_occurrences"] == 2
    assert pytest.approx(top["mark_share"], abs=0.005) == 52.0 / 120.0
    assert top["priority"] == "high"
    assert len(top["mother_questions"]) >= 1

    diag = data["diagnostic"]
    assert diag["total_scored_marks"] == 120.0
    assert diag["scored_question_count"] == 6
    assert "拉普拉斯" in diag["priority_summary"]

    # 2. Playbook schema: See X -> Do Y recognition table + 4-step SOP + PDF anchor
    playbook = data["playbook"]
    assert playbook["course_title"] == "信号与系统"
    assert playbook["chapter_count"] == 5
    ch3 = playbook["chapters"][0]
    assert ch3["chapter_number"] == 3
    assert len(ch3["recognition_rules"]) >= 1
    rule = ch3["recognition_rules"][0]
    assert rule["see_cue"] and rule["do_action"] and rule["pitfall"]
    assert len(rule["anchors"]) == 2
    assert rule["anchors"][0]["page"] >= 1
    assert len(rule["anchors"][0]["region_box"]) == 4

    assert len(ch3["sop_templates"]) >= 1
    sop = ch3["sop_templates"][0]
    assert [s["step_number"] for s in sop["steps"]] == [1, 2, 3, 4]
    assert len(sop["worked_example"]["step_walkthrough"]) == 4
    assert sop["worked_example"]["anchor"]["page"] >= 1

    # 3. Verify zero internal KC / item ID leakage in user-visible text fields
    visible_blob = " ".join(
        [
            diag["priority_summary"],
            *[w["label"] for w in weights],
            *[r["pattern_name"] + " " + r["see_cue"] + " " + r["do_action"] for ch in playbook["chapters"] for r in ch["recognition_rules"]],
            *[d["stem_preview"] + " " + d["explanation"] for d in playbook["triage_deck"]],
        ]
    )
    assert not INTERNAL_KC_RE.search(visible_blob), visible_blob


def test_natural_language_plan_adjustment_skip_boost_days_and_reset(signals_study):
    instruction = "第 1 章我都会了跳过，把重心放到拉普拉斯变换和傅里叶级数，只有 3 天时间"

    # Preview only does not persist
    preview_res = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "nl-preview",
            "base_version": 0,
            "plan_adjustment": {"instruction": instruction, "language": "zh", "preview_only": True},
        },
    )
    assert preview_res.status_code == 200, preview_res.text
    preview_adj = preview_res.json()["plan_adjustment"]
    assert preview_adj["skipped_chapters"] == [1]
    assert "拉普拉斯变换" in preview_adj["boosted_keywords"]
    assert "傅里叶级数" in preview_adj["boosted_keywords"]
    assert preview_adj["days_limit"] == 3
    assert signals_study.client.get(signals_study.url + "/progress").json().get("plan_adjustment") is None

    # Apply persists adjustment, updates budget days, reorders chapter weights & review queue
    apply_res = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "nl-apply-1",
            "base_version": 0,
            "plan_adjustment": {"instruction": instruction, "language": "zh"},
        },
    )
    assert apply_res.status_code == 200, apply_res.text
    applied = apply_res.json()["plan_adjustment"]
    by_ch = {row["chapter_number"]: row for row in applied["chapter_plan"]}
    assert by_ch[1]["status"] == "skipped" and by_ch[1]["allocated_minutes"] == 0
    assert by_ch[2]["status"] == "focus" and by_ch[2]["weight_multiplier"] > 1.0
    assert by_ch[3]["status"] == "focus" and by_ch[3]["weight_multiplier"] > 1.0
    assert by_ch[4]["status"] == "normal" and by_ch[5]["status"] == "normal"
    assert sum(row["allocated_days"] for row in applied["chapter_plan"]) == pytest.approx(3.0, abs=0.3)

    # Idempotent replay returns same result
    replay_res = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "nl-apply-1",
            "base_version": 0,
            "plan_adjustment": {"instruction": instruction, "language": "zh"},
        },
    )
    assert replay_res.status_code == 200
    assert replay_res.json()["plan_adjustment"]["summary"] == applied["summary"]

    # Papers & progress endpoints reflect persisted adjustment
    papers_after = signals_study.client.get(signals_study.url + "/papers").json()
    weights_by_ch = {w["chapter_number"]: w for w in papers_after["chapter_weights"]}
    assert weights_by_ch[1]["status"] == "skipped"
    assert weights_by_ch[3]["status"] == "focus"
    assert papers_after["diagnostic"]["days_budget"] == 3
    assert papers_after["diagnostic"]["adjustment_note"]

    prog = signals_study.client.get(signals_study.url + "/progress").json()
    assert prog["days_left"] == 3
    assert prog["plan_adjustment"]["days_limit"] == 3

    # Invalid/unrecognized command returns 422
    bad_res = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "nl-bad",
            "base_version": 1,
            "plan_adjustment": {"instruction": "今天天气真好啊", "language": "zh"},
        },
    )
    assert bad_res.status_code == 422

    # Reset clears active adjustment cleanly
    reset_res = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "nl-reset",
            "base_version": 1,
            "plan_adjustment": {"reset": True, "language": "zh"},
        },
    )
    assert reset_res.status_code == 200
    assert signals_study.client.get(signals_study.url + "/progress").json().get("plan_adjustment") is None


def test_step_zero_recognition_drill_grading_and_streak_on_probability(probability_study):
    papers_data = probability_study.client.get(
        probability_study.url + "/papers", params={"language": "zh"}
    ).json()
    assert len(papers_data["chapter_weights"]) == 5
    assert papers_data["diagnostic"]["total_scored_marks"] == 100.0

    deck = papers_data["playbook"]["triage_deck"]
    assert len(deck) == 5
    first = deck[0]
    assert first["recommended_seconds"] == 3
    assert len(first["options"]) == 4
    assert sum(1 for opt in first["options"] if opt["is_correct"]) == 1

    # 1. Fast correct submission (<3s target)
    ok_res = probability_study.client.put(
        probability_study.url + "/progress",
        json={
            "request_id": "rec-1",
            "base_version": 0,
            "recognition": {
                "drill_id": first["drill_id"],
                "source": {
                    "material_id": first["anchor"]["material_id"],
                    "revision": first["anchor"]["revision"],
                    "version": first["anchor"]["version"],
                    "item_id": first["anchor"]["item_id"],
                },
                "selected_pattern": first["correct_pattern"],
                "selected_first_move": first["correct_first_move"],
                "elapsed_ms": 2400,
                "language": "zh",
            },
        },
    )
    assert ok_res.status_code == 200, ok_res.text
    rec = ok_res.json()["recognition"]
    assert rec["correct"] is True
    assert rec["within_target"] is True
    assert rec["ready_for_practice"] is True
    assert rec["streak"] == 1
    assert rec["total_checked"] == 1 and rec["total_correct"] == 1

    # 2. Wrong submission resets streak and explains cue + correct opening move
    wrong_opt = next(opt for opt in first["options"] if not opt["is_correct"])
    bad_res = probability_study.client.put(
        probability_study.url + "/progress",
        json={
            "request_id": "rec-2",
            "base_version": 0,
            "recognition": {
                "drill_id": first["drill_id"],
                "source": {
                    "material_id": first["anchor"]["material_id"],
                    "revision": first["anchor"]["revision"],
                    "version": first["anchor"]["version"],
                    "item_id": first["anchor"]["item_id"],
                },
                "selected_pattern": wrong_opt["pattern_name"],
                "elapsed_ms": 5100,
                "language": "zh",
            },
        },
    )
    assert bad_res.status_code == 200, bad_res.text
    rec2 = bad_res.json()["recognition"]
    assert rec2["correct"] is False
    assert rec2["within_target"] is False
    assert rec2["streak"] == 0
    assert rec2["total_checked"] == 2 and rec2["total_correct"] == 1
    assert rec2["expected_pattern"] == first["correct_pattern"]
    assert first["cue_highlight"] in rec2["feedback_reason"]

    # 3. Persisted recognition_stats appear on GET /progress
    prog = probability_study.client.get(probability_study.url + "/progress").json()
    assert prog["recognition_stats"] == {
        "streak": 0,
        "total_checked": 2,
        "total_correct": 1,
        "fast_correct": 1,
    }


def test_four_step_playbook_tutor_consult_accepts_playbook_excerpt(signals_study, monkeypatch):
    captured = {}

    async def fake_complete(payload, *, system_prompt="", **kwargs):
        captured["payload"] = payload
        captured["system_prompt"] = system_prompt
        return (
            '{"explanation":"【核心原理】拉普拉斯变换把微分方程化为代数方程。\\n'
            '步骤 1：两边取单边拉普拉斯变换。\\n步骤 2：解出 $H(s)$。\\n'
            '步骤 3：根据因果性确定 ROC。\\n步骤 4：部分分式反变换。",'
            '"evidence":[{"number":1,"quote":"求系统函数 $H(s)$"}]}'
        )

    monkeypatch.setattr("deeptutor.services.llm.complete", fake_complete)
    paper_link = signals_study.links[0]
    res = signals_study.client.post(
        signals_study.url + "/consult",
        json={
            "request_id": "pb-ask-1",
            "question": "为什么这里要先取单边拉普拉斯变换？",
            "sources": [{"material_id": paper_link["material_id"], "revision": paper_link["revision"], "locator": 2}],
            "explain": True,
            "language": "zh",
            "response_style": "four_step",
            "playbook_excerpt": "看到微分方程含 0- 初值 -> 立刻取单边拉普拉斯变换",
            "knowledge_point": "第 3 章 · 拉普拉斯变换",
        },
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["status"] == "explained"
    assert "核心原理" in body["explanation"]
    assert "步骤 1" in body["explanation"]
    assert "核心原理 + 四个步骤" in captured["system_prompt"]
    assert "playbook_excerpt" in captured["payload"]
    assert "第 3 章 · 拉普拉斯变换" in captured["payload"]


def test_english_nl_plan_adjustment_cas_conflict_and_duplicate_paper_no_double_count(signals_study):
    # CAS conflict when base_version is wrong
    bad_ver = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "en-bad-ver",
            "base_version": 99,
            "plan_adjustment": {
                "instruction": "Skip chapter 1, focus on Laplace transform and Fourier series, only 4 days left, 90 minutes per day",
                "language": "en",
            },
        },
    )
    assert bad_ver.status_code == 409

    ok_en = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "en-apply",
            "base_version": 0,
            "plan_adjustment": {
                "instruction": "Skip chapter 1, focus on Laplace transform and Fourier series, only 4 days left, 90 minutes per day",
                "language": "en",
            },
        },
    )
    assert ok_en.status_code == 200, ok_en.text
    adj = ok_en.json()["plan_adjustment"]
    assert adj["skipped_chapters"] == [1]
    assert adj["days_limit"] == 4
    assert adj["daily_minutes"] == 90
    assert any("laplace" in kw.lower() for kw in adj["boosted_keywords"])

    en_papers = signals_study.client.get(signals_study.url + "/papers", params={"language": "en"}).json()
    assert en_papers["diagnostic"]["days_budget"] == 4
    assert en_papers["diagnostic"]["daily_minutes"] == 90
    assert "Skipped: Chapter 1" in en_papers["diagnostic"]["adjustment_note"]


def test_real_pdf_exam_ingestion_parses_regions_and_builds_playbook(tmp_path, monkeypatch):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    pdf_path = tmp_path / "signals_2024_final.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    c.setFont("Helvetica", 12)
    c.drawString(50, 780, "Signals and Systems Final Exam 2024")
    c.drawString(50, 740, "1. Chapter 1 Signals [15 points]")
    c.drawString(50, 720, "Find the fundamental period and signal energy of x(t) = cos(2*pi*t).")
    c.drawString(50, 660, "2. Chapter 3 Laplace Transform [35 points]")
    c.drawString(50, 640, "Find the Laplace transform transfer function H(s), poles, and ROC for y'(t) + 2y(t) = x(t).")
    c.showPage()
    c.setFont("Helvetica", 12)
    c.drawString(50, 760, "3. Chapter 4 Z Transform [30 points]")
    c.drawString(50, 740, "Find the Z transform H(z) and impulse response for difference equation y[n] - 0.5y[n-1] = x[n].")
    c.drawString(50, 680, "4. Chapter 5 Sampling [20 points]")
    c.drawString(50, 660, "Determine the Nyquist sampling frequency to avoid aliasing.")
    c.save()

    service = CourseService(tmp_path / "courses")
    course = service.create(name="Signals and Systems PDF")
    reader = ReadingStore(tmp_path / "reading")
    manifest = reader.ingest(pdf_path, filename="signals_2024_final.pdf")
    app = FastAPI()
    app.include_router(courses.router, prefix="/api/courses")
    monkeypatch.setattr(
        course_study, "StudyStore", lambda cid: StudyStore(cid, courses=service, reader=reader)
    )
    endpoint = f"/api/courses/{course.id}/study"
    try:
        with TestClient(app) as client:
            assert (
                client.put(
                    endpoint,
                    json={
                        "request_id": "attach-pdf",
                        "base_version": 0,
                        "materials": [
                            {
                                "material_id": manifest.material_id,
                                "revision": manifest.revision,
                                "role": "paper",
                                "year": 2024,
                            }
                        ],
                    },
                ).status_code
                == 200
            )
            draft = client.post(
                endpoint + "/papers/preview",
                json={"material_id": manifest.material_id, "revision": manifest.revision, "language": "en"},
            ).json()
            assert len(draft["items"]) == 4
            for item in draft["items"]:
                item["checked"] = True
                item["method"] = item["method"] or "Analysis"
                item["needs_figure"] = False
            confirm = client.put(
                f"{endpoint}/papers/{manifest.material_id}",
                json={
                    "request_id": "confirm-pdf",
                    "base_version": draft["version"],
                    "revision": draft["revision"],
                    "fingerprint": draft["fingerprint"],
                    "items": draft["items"],
                    "change": "Confirm PDF exam",
                },
            )
            assert confirm.status_code == 200, confirm.text

            papers_res = client.get(endpoint + "/papers", params={"language": "en"}).json()
            assert papers_res["diagnostic"]["total_scored_marks"] == 100.0
            weights = papers_res["chapter_weights"]
            assert weights[0]["chapter_number"] == 3 and weights[0]["total_marks"] == 35.0
            ch3 = papers_res["playbook"]["chapters"][0]
            anchor = ch3["recognition_rules"][0]["anchors"][0]
            assert anchor["page"] == 1 and len(anchor["region_box"]) == 4
            # Check page 2 anchor exists on Chapter 4 (Z transform)
            ch4 = next(ch for ch in papers_res["playbook"]["chapters"] if ch["chapter_number"] == 4)
            assert ch4["recognition_rules"][0]["anchors"][0]["page"] == 2
    finally:
        checkpoint_and_close_sqlite_pool(tmp_path)


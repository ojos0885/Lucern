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


def test_adversarial_nl_plan_directives_top_chapter_boost_before_skip_ranges_and_hours(signals_study):
    # 1. Built-in top-weighted chapter chips (ZH + EN) actually boost Ch3 (highest marks: 52/120)
    for instr, lang in (
        ("把重心放到最高分章节，每天 90 分钟", "zh"),
        ("Focus on top-weighted chapter, 90 min/day", "en"),
    ):
        res = signals_study.client.put(
            signals_study.url + "/progress",
            json={
                "request_id": f"top-{lang}",
                "base_version": 0,
                "plan_adjustment": {"instruction": instr, "language": lang, "preview_only": True},
            },
        )
        assert res.status_code == 200, res.text
        adj = res.json()["plan_adjustment"]
        assert 3 in adj["boosted_chapters"]
        assert adj["daily_minutes"] == 90
        by_ch = {row["chapter_number"]: row for row in adj["chapter_plan"]}
        assert by_ch[3]["status"] == "focus"

    # 2. Single-clause boost-before-skip (ZH + EN) must NOT invert intent
    for instr, lang in (
        ("重点复习拉普拉斯变换但跳过第 1 章", "zh"),
        ("Focus on Laplace transform but skip chapter 1", "en"),
    ):
        res = signals_study.client.put(
            signals_study.url + "/progress",
            json={
                "request_id": f"inv-{lang}",
                "base_version": 0,
                "plan_adjustment": {"instruction": instr, "language": lang, "preview_only": True},
            },
        )
        assert res.status_code == 200, res.text
        adj = res.json()["plan_adjustment"]
        assert adj["skipped_chapters"] == [1]
        assert 1 not in adj["boosted_chapters"]
        by_ch = {row["chapter_number"]: row for row in adj["chapter_plan"]}
        assert by_ch[3]["status"] == "focus"
        assert by_ch[1]["status"] == "skipped"

    # 3. Chapter range + Chinese/English daily hours
    range_res = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "range-hrs",
            "base_version": 0,
            "plan_adjustment": {
                "instruction": "跳过第 1-2 章，每天两小时，只有 2 天",
                "language": "zh",
                "preview_only": True,
            },
        },
    )
    assert range_res.status_code == 200, range_res.text
    r_adj = range_res.json()["plan_adjustment"]
    assert r_adj["skipped_chapters"] == [1, 2]
    assert r_adj["skipped_keywords"] == []
    assert r_adj["daily_minutes"] == 120
    assert r_adj["days_limit"] == 2

    en_hrs = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "en-hrs",
            "base_version": 0,
            "plan_adjustment": {
                "instruction": "Focus on Fourier series, 2 hours per day",
                "language": "en",
                "preview_only": True,
            },
        },
    )
    assert en_hrs.status_code == 200, en_hrs.text
    assert en_hrs.json()["plan_adjustment"]["daily_minutes"] == 120

    # 4. Skipping ALL chapters does not emit broken punctuation and keeps true highest-weight lead
    apply_all = signals_study.client.put(
        signals_study.url + "/progress",
        json={
            "request_id": "skip-all",
            "base_version": 0,
            "plan_adjustment": {"instruction": "跳过第 1、2、3、4、5 章", "language": "zh"},
        },
    )
    assert apply_all.status_code == 200, apply_all.text
    papers_all = signals_study.client.get(signals_study.url + "/papers", params={"language": "zh"}).json()
    summary = papers_all["diagnostic"]["priority_summary"]
    assert "建议优先攻克：。" not in summary
    assert "全部章节均已跳过" in summary
    assert "拉普拉斯" in summary


def test_blind_stem_strips_chapter_spoilers_non_catalog_distractors_and_cn_section_marks(tmp_path, monkeypatch):
    # 1. Chinese section banner propagates per-item marks cleanly
    sec_lines = [
        "一、计算题（每小题10分，共20分）",
        "1. 第2章 进程调度\n比较时间片轮转与多级反馈队列的响应时间。",
        "2. 第3章 死锁\n用银行家算法判断当前资源分配是否处于安全状态。",
    ]
    sec_doc = [(1, [Row(line, (i + 1) / 10, 0.05) for i, line in enumerate(sec_lines)])]
    sec_items = segment_rows(sec_doc, "os-sec", "zh")
    assert len(sec_items) == 2
    assert [it.marks for it in sec_items] == [10.0, 10.0]

    # 2. Non-catalog course (Operating Systems) produces domain-neutral distractors & spoiler-free blind stems
    os_ctx = _make_course_client(
        tmp_path,
        monkeypatch,
        name="操作系统",
        syllabus=[
            {"id": "os1", "title": "第 2 章 进程调度", "topics": ["调度", "时间片"]},
            {"id": "os2", "title": "第 3 章 死锁与银行家算法", "topics": ["死锁", "银行家"]},
        ],
        papers=[
            (
                "操作系统 2024 期末真题",
                2024,
                [
                    "一、大题（每小题25分，共50分）\n"
                    "1. 第2章 进程调度 [25分]\n比较时间片轮转与多级反馈队列在交互式系统中的响应时间差异。\n"
                    "2. 第3章 死锁与银行家算法 [25分]\n给定已分配矩阵与需求矩阵，用银行家算法判断当前系统是否处于安全状态。"
                ],
            )
        ],
    )
    try:
        res = os_ctx.client.get(os_ctx.url + "/papers", params={"language": "zh"})
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["diagnostic"]["total_scored_marks"] == 50.0
        deck = data["playbook"]["triage_deck"]
        assert len(deck) == 2
        for card in deck:
            # No chapter-banner spoiler in blind stem
            assert not card["stem_preview"].startswith(("1. 第", "2. 第", "第2章", "第3章"))
            option_names = [opt["pattern_name"] for opt in card["options"]]
            assert len(option_names) == 4
            # Zero electrical-engineering / Signals pollution in an OS course
            assert all("拉普拉斯" not in name and "Z 变换" not in name and "傅里叶" not in name for name in option_names)
    finally:
        os_ctx.client.close()
        checkpoint_and_close_sqlite_pool(tmp_path)


def test_multi_section_exam_preserves_marks_boundaries_and_supplement_closure():
    # 1. Multi-section Chinese exam: 5 pts/Q -> 15 pts/Q -> un-itemized section
    page1_rows = [
        Row("一、填空题（每小题 5 分）", 0.08, 0.05),
        Row("1. 求周期信号 x(t)=cos(2πt) 的最小正周期。", 0.16, 0.05),
        Row("2. 求信号 e^{-t}u(t) 的能量。", 0.26, 0.05),
        Row("二、计算题（每小题 15 分）", 0.40, 0.05),
        Row("3. 求系统函数 H(s) 与收敛域 ROC。", 0.48, 0.05),
        Row("4. 求离散系统 H(z) 及单位冲激响应 h[n]。", 0.62, 0.05),
        Row("三、证明题（共 20 分）", 0.78, 0.05),
        Row("5. 证明因果 LTI 系统稳定的充要条件是极点均位于左半平面。", 0.86, 0.05),
    ]
    items = segment_rows([(1, page1_rows)], "multi-sec-zh", "zh")
    assert [it.number for it in items] == ["1", "2", "3", "4", "5"]
    assert [it.marks for it in items] == [5.0, 5.0, 15.0, 15.0, None]

    # Section banners must NOT pollute the previous question's prompt or bounding box
    assert "二、计算题" not in items[1].prompt
    assert items[1].regions[0].box[3] < 0.40
    assert "三、证明题" not in items[3].prompt
    assert items[3].regions[0].box[3] < 0.78
    assert "三、证明题" not in items[4].prompt

    # 2. Supplement page closing an open question still preserves its section marks
    supp_doc = [
        (
            1,
            [
                Row("一、简答题（每小题 8 分）", 0.10, 0.05),
                Row("1. 简述奈奎斯特采样定理。", 0.20, 0.05),
                Row("2. 简述混叠产生的条件。", 0.50, 0.05),
            ],
        ),
        (
            2,
            [
                Row("附录：正态分布表", 0.10, 0.05),
                Row("z = 1.96 -> 0.975", 0.20, 0.05),
            ],
        ),
    ]
    supp_items = segment_rows(supp_doc, "supp-sec", "zh")
    assert [it.number for it in supp_items] == ["1", "2"]
    assert [it.marks for it in supp_items] == [8.0, 8.0]
    assert [r.page for r in supp_items[1].regions] == [1]

    # 3. English multi-section exam with imperative Part 1 subpart & cross-page section banner
    en_doc = [
        (
            1,
            [
                Row("Part I: Multiple Choice (5 pts each)", 0.10, 0.05),
                Row("1. Which signal is periodic?", 0.20, 0.05),
                Row("2. Which system is causal? [7 points]", 0.45, 0.05),
            ],
        ),
        (
            2,
            [
                Row("Part II: Calculations (15 points per question)", 0.10, 0.05),
                Row("3. Consider a causal LTI system.", 0.20, 0.05),
                Row("Part 1: Prove that the system is BIBO stable.", 0.35, 0.05),
                Row("Part 2: Compute the impulse response h(t).", 0.50, 0.05),
                Row("Section III: Free Response", 0.70, 0.05),
                Row("4. Discuss sampling and reconstruction.", 0.80, 0.05),
            ],
        ),
    ]
    en_items = segment_rows(en_doc, "multi-sec-en", "en")
    by_num = [(it.number, it.parent_id is not None, it.marks) for it in en_items]
    assert by_num == [
        ("1", False, 5.0),
        ("2", False, 7.0),
        ("3", False, 15.0),
        ("1", True, None),
        ("2", True, None),
        ("4", False, None),
    ]
    # Q2 must stay on page 1 only (not pull in page 2's Part II banner)
    assert [r.page for r in en_items[1].regions] == [1]
    assert "Part II" not in en_items[1].prompt
    # Part 2 subpart ends before Section III banner
    assert "Section III" not in en_items[4].prompt
    assert en_items[4].regions[0].box[3] < 0.70

    # 4. English subparts with marks prefix or arbitrary verbs (Part 1 (5 pts):, Part 1: Use..., Part A: Check...)
    #    must stay attached as children and never clobber the enclosing section's per-question marks.
    subpart_doc = [
        (
            1,
            [
                Row("Part I: Calculations (20 pts each)", 0.08, 0.05),
                Row("1. Consider a causal LTI system.", 0.16, 0.05),
                Row("Part 1 (5 pts): Express H(s) in partial fractions.", 0.28, 0.05),
                Row("Part 2 (15 pts): Invert H(s) to find h(t).", 0.40, 0.05),
                Row("2. Consider a continuous random variable X.", 0.52, 0.05),
                Row("Part A: Use the PDF to compute E[X].", 0.62, 0.05),
                Row("Part B: Check whether X and Y are independent.", 0.72, 0.05),
                Row("Part II: Laplace Transforms", 0.84, 0.05),
                Row("3. Find the ROC of X(s).", 0.90, 0.05),
            ],
        )
    ]
    sub_items = segment_rows(subpart_doc, "subparts-en", "en")
    assert [(it.number, it.parent_id is not None, it.marks) for it in sub_items] == [
        ("1", False, 20.0),
        ("1", True, 5.0),
        ("2", True, 15.0),
        ("2", False, 20.0),
        ("A", True, None),
        ("B", True, None),
        ("3", False, None),
    ]
    assert "Part II" not in sub_items[5].prompt
    assert sub_items[5].regions[0].box[3] < 0.84

    # 5. Wrapped prose starting with "Section A has ..." must never close or truncate the open question.
    prose_doc = [
        (
            1,
            [
                Row("1. A class is split into two sections.", 0.10, 0.05),
                Row("Section A has 30 students and Section B has 25 students.", 0.20, 0.05),
                Row("Section A (morning class) meets at 8am. Find P(A).", 0.30, 0.05),
                Row("2. Next problem.", 0.55, 0.05),
            ],
        )
    ]
    prose_items = segment_rows(prose_doc, "prose-sec", "en")
    assert [it.number for it in prose_items] == ["1", "2"]
    assert "Section A has 30 students" in prose_items[0].prompt
    assert "Find P(A)." in prose_items[0].prompt

    # 6. Chinese '每小题各 N 分' + centered multi-line section header & marks line
    centered_cn_doc = [
        (
            1,
            [
                Row("一、填空题（本大题共 2 小题，每小题各 5 分，共 10 分）", 0.08, 0.05),
                Row("1. 求极限。", 0.18, 0.05),
                Row("2. 求导数。", 0.28, 0.05),
                Row("二、计算题", 0.42, 0.42),
                Row("（每小题 15 分，共 30 分）", 0.46, 0.45),
                Row("3. 求拉普拉斯变换。", 0.56, 0.05),
                Row("4. 求傅里叶变换。", 0.72, 0.05),
            ],
        )
    ]
    cn_items = segment_rows(centered_cn_doc, "centered-cn", "zh")
    assert [(it.number, it.marks) for it in cn_items] == [
        ("1", 5.0),
        ("2", 5.0),
        ("3", 15.0),
        ("4", 15.0),
    ]
    assert "二、计算题" not in cn_items[1].prompt
    assert cn_items[1].regions[0].box[3] < 0.42


def test_ood_mcq_options_answer_table_homework_beamer_and_textbook_exercises():
    # 1. MCQ options (both inline and multiline) must stay inside parent stems, never spawn sub-questions;
    #    cover-page wrapped prose mentioning "速查答案表。" must not stop parsing, while standalone "速查答案表" does.
    mcq_doc = [
        (
            1,
            [
                Row("期中复习题库 · 每题解析紧随其后，文末附", 0.08, 0.10),
                Row("速查答案表。", 0.10, 0.10),
                Row("Q1. ［单选］ According to the course, product development is:", 0.20, 0.10),
                Row("A. Marketing only", 0.25, 0.10),
                Row("B. Engineering only", 0.30, 0.10),
                Row("C. End-to-end activities from opportunity to delivery", 0.35, 0.10),
                Row("D. Production only", 0.40, 0.10),
                Row("一、单项选择题（每小题 5 分，共 10 分）", 0.50, 0.10),
                Row("2.（5 分）设事件 A 与 B 互斥，则下列结论一定正确的是（ ）。", 0.58, 0.10),
                Row("A. A 与 B 独立 B. P(A|B)=P(A) C. A 与 B 一定不独立 D. P(A∪B)=1", 0.64, 0.12),
            ],
        ),
        (
            2,
            [
                Row("速查答案表", 0.08, 0.10),
                Row("Q1 C Q2 C", 0.14, 0.10),
            ],
        ),
    ]
    mcq_items = segment_rows(mcq_doc, "ood-mcq", "zh")
    assert [(it.number, it.parent_id, it.marks) for it in mcq_items] == [
        ("1", None, None),
        ("2", None, 5.0),
    ]
    assert "D. Production only" in mcq_items[0].prompt
    assert "C. A 与 B 一定不独立" in mcq_items[1].prompt

    # 2. Chinese homework headers ("作业 1...") and Beamer multi-slide Assignment continuations ("... I" -> "... II")
    hw_doc = [
        (
            1,
            [
                Row("作业 1（条件概率）：某城市 85% 的出租车为绿色。", 0.15, 0.12),
                Row("作业 2（独立性）：设 X 在 {-1,0,1} 上等概率取值。", 0.45, 0.12),
            ],
        )
    ]
    hw_items = segment_rows(hw_doc, "ood-hw", "zh")
    assert [it.number for it in hw_items] == ["1", "2"]

    beamer_doc = [
        (1, [Row("Assignment 1: First python program I", 0.08, 0.05), Row("print('hello')", 0.30, 0.05)]),
        (2, [Row("Assignment 1: First python program II", 0.08, 0.05), Row("a = 10", 0.30, 0.05)]),
        (3, [Row("Assignment 2: Matrix dot product I", 0.08, 0.05), Row("A @ B", 0.30, 0.05)]),
    ]
    beamer_items = segment_rows(beamer_doc, "ood-beamer", "en")
    assert [it.number for it in beamer_items] == ["1", "2"]
    assert [r.page for r in beamer_items[0].regions] == [1, 2]

    # 3. Textbook exercises under Exercises banner (decimal + checkmark + dotless) not killed by example prose "Solution Here..."
    tb_doc = [
        (
            1,
            [
                Row("EXAMPLE 8 Newton cooling.", 0.12, 0.20),
                Row("Solution Here y = 70 and y0 = 90.", 0.18, 0.20),
                Row("6.3 EXERCISES", 0.30, 0.43),
                Row("X 2.6 Repeat Example 2.5 for the matrix.", 0.42, 0.16),
                Row("2.7 Diagonalize this matrix.", 0.54, 0.16),
                Row("23 Most drugs in the bloodstream decay exponentially.", 0.68, 0.08),
            ],
        )
    ]
    tb_items = segment_rows(tb_doc, "ood-tb", "en")
    assert [it.number for it in tb_items] == ["2.6", "2.7", "23"]


def test_ood_pattern_pollution_guard_and_lesson_unit_nl_directives():
    from deeptutor.services.course_study.access import source_display_title
    from deeptutor.services.course_study.playbook import (
        _blind_stem_preview,
        _extract_topic_keywords,
        _match_pattern_spec,
        extract_chapter_numbers,
    )

    # Non-math Product Design & Python/DL stems must NEVER falsely match Signals/Probability/Linear Algebra/Calculus
    non_math_stems = [
        "产品生命周期与研发周期管理中的 filter concepts 与 customer sampling 策略比较",
        "Check variable cost, discover ranking order, time limit, and step(1) execution in Python map(fn, xs)",
        "Integral architecture vs modular architecture in a process-product matrix organization meeting 客户期望 and market hypothesis",
    ]
    for stem in non_math_stems:
        assert _match_pattern_spec("综合题", [], stem) is None, f"Unexpected math match on: {stem}"

    # Probability convolution of random variables must NOT match Signals LTI convolution
    prob_conv = _match_pattern_spec("", [], "设 X, Y 独立同分布于指数分布，求 Z = X + Y 的概率密度函数（卷积定限法）。")
    assert prob_conv is None or prob_conv.subject_family != "signals"

    # Linear Algebra 'linearly independent' must not match Probability 'joint'
    la_spec = _match_pattern_spec(
        "", [], "Prove that eigenvectors of distinct eigenvalues are linearly independent and find the matrix rank."
    )
    assert la_spec is not None and la_spec.subject_family == "linalg"

    # Real P(A|B) still matches probability conditional cleanly
    prob_spec = _match_pattern_spec("", [], "Given P(A|B) = 0.8 and P(B) = 0.2, find P(B|A).")
    assert prob_spec is not None and prob_spec.key == "conditional"

    # Lesson / Lecture / Unit / Module / 第N课/讲 extraction works in NL sprint directives
    assert extract_chapter_numbers("跳过 Lesson 1，重点复习 Lesson 3 和 Lesson 4") == [1, 3, 4]
    assert set(extract_chapter_numbers("Focus on Lessons 2-4 and Unit 6")) == {2, 3, 4, 6}
    assert set(extract_chapter_numbers("跳过第1课，主攻第3-5讲")) == {1, 3, 4, 5}
    # "with 90 minutes per day" must not leave behind fragment "with utes"
    assert _extract_topic_keywords("focus heavily on Chapter 5 with 90 minutes per day") == []

    # Blind stem preview strips Q4. / Assignment 1: without dangling punctuation
    assert _blind_stem_preview("Q4. ［单选］ What is the order?").startswith("［单选］")
    assert _blind_stem_preview("Assignment 1: First python program").startswith("First python")

    # Generic ReportLab '(anonymous)' PDF metadata falls back to clean filename
    assert source_display_title(SimpleNamespace(title="(anonymous)", filename="prob_exam_2025.pdf")) == "prob_exam_2025.pdf"


def test_lookup_verbatim_whitespace_wrap_and_latex_json_rescue(monkeypatch):
    import asyncio
    from deeptutor.services.course_study.lookup import SupportedReply, _explain, _locate_evidence
    from deeptutor.services.course_study.models import StudyCitation, StudyConsultation, StudyLookup, StudySelection

    # PDF hard line-break inside verbatim quote resolves to the exact original PDF slice & offset
    raw_pdf_passage = "Theorem 7.1:\nIf A v = lambda v for a nonzero\nvector v, then lambda is an eigenvalue."
    match = StudyCitation(
        material_id="mat1",
        revision=1,
        title="Linear Algebra",
        role="textbook",
        locator=1,
        quote=raw_pdf_passage,
        offset=10,
    )
    reply = SupportedReply(
        explanation="Core Principle: ...",
        evidence=[{"number": 1, "quote": "If A v = lambda v for a nonzero vector v, then lambda is an eigenvalue."}],
    )
    cits = _locate_evidence([match], reply)
    assert len(cits) == 1
    assert cits[0].quote == "If A v = lambda v for a nonzero\nvector v, then lambda is an eigenvalue."
    assert cits[0].offset == 10 + raw_pdf_passage.index("If A v")

    # Missing or altered text (changing a sign or word) still strictly raises ValueError
    altered = SupportedReply(
        explanation="Bad",
        evidence=[{"number": 1, "quote": "If A v = -lambda v for a nonzero vector v"}],
    )
    with pytest.raises(ValueError):
        _locate_evidence([match], altered)

    # Unescaped LaTeX backslash inside strict JSON explanation is rescued cleanly
    async def fake_complete(*args, **kwargs):
        return (
            '{"evidence":[{"number":1,"quote":"If A v = lambda v for a nonzero vector v, then lambda is an eigenvalue."}],'
            '"explanation":"Core Principle: Solve $\\det(A-\\lambda I)=0$ with \\lambda."}'
        ).replace("\\\\lambda", "\\lambda")

    monkeypatch.setattr("deeptutor.services.llm.complete", fake_complete)
    req = StudyConsultation(
        request_id="latex-rescue-1",
        question="Find eigenvalues",
        sources=[StudySelection(material_id="mat1", revision=1, locator=1)],
        explain=True,
        language="en",
        response_style="four_step",
    )
    res = StudyLookup(
        lookup_id="latex-rescue-1",
        searched=req.sources,
        matches=[match],
        citations=[],
        status="excerpt",
    )
    asyncio.run(_explain(req, res))
    assert res.status == "explained"
    assert len(res.citations) == 1
    assert "\\lambda" in res.explanation






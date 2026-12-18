"""Unit & HTTP router tests for Lucern v1.4.0 Boost #7C backend services.

Covers:
1. FSRS-6 gentle backlog recovery (streak gap >= 3d, overdue > 40, daily_cap=15,
   5-day smooth spread, 100% S/D integrity, immutability, edge cases).
2. Pre-exam pause new cards & slip-proof single-card interval micro-adjustment.
3. Micro-Turn Socratic 3-stage FSM (diagnostic -> nudge -> unlock, no Turn-1
   spoiler, <= 2 sentences & <= 90 chars guard) & deterministic TokenSavingsSummary.
4. Standalone FastAPI router (`deeptutor.api.routers.study_flow.router`).
"""

from __future__ import annotations

import copy
import math
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from deeptutor.api.routers.study_flow import router as study_flow_router
from deeptutor.services.cognition.micro_turn_socratic import (
    MAX_MICRO_TURN_CHARS,
    MAX_MICRO_TURN_SENTENCES,
    advance_micro_turn_stage,
    build_micro_turn_prompt,
    compute_token_savings_summary,
    enforce_micro_turn_constraints,
    run_micro_turn_step,
)
from deeptutor.services.practice.backlog_recovery import (
    apply_pause_new_cards_preference,
    build_gentle_recovery_plan,
    build_pause_new_cards_config,
    evaluate_backlog_trigger,
    nudge_card_interval,
)

DAY = 86400


def _make_overdue_cards(count: int, now_ts: float) -> list[dict]:
    cards = []
    for i in range(count):
        stability = round(2.5 + (i % 9) * 1.75, 3)
        difficulty = round(3.2 + (i % 7) * 0.85, 3)
        overdue_days = 1.0 + (i % 14) * 1.5
        due_at = now_ts - overdue_days * DAY
        last_review_at = due_at - stability * DAY
        cards.append(
            {
                "entry_id": 1000 + i,
                "stability": stability,
                "difficulty": difficulty,
                "interval_days": stability,
                "due_at": due_at,
                "last_review_at": last_review_at,
                "review_count": 3 + (i % 5),
                "lapses": i % 4,
            }
        )
    return cards


class TestBacklogRecovery:
    def test_trigger_thresholds_streak_gap_and_overdue_pileup(self):
        # Below both thresholds: 2d gap and exactly 40 overdue -> no trigger
        calm = evaluate_backlog_trigger(days_since_last_review=2, overdue_count=40)
        assert calm["should_trigger"] is False
        assert calm["reasons"] == []
        assert calm["tone"] == "warm_gentle"
        assert calm["zero_token"] is True

        # Streak gap >= 3 days triggers even with small overdue count
        gap = evaluate_backlog_trigger(days_since_last_review=3, overdue_count=12)
        assert gap["should_trigger"] is True
        assert gap["reasons"] == ["streak_gap"]
        assert gap["today_target_count"] == 12
        assert gap["deferred_count"] == 0

        # Overdue > 40 triggers even with 0 gap
        pileup = evaluate_backlog_trigger(days_since_last_review=0, overdue_count=41)
        assert pileup["should_trigger"] is True
        assert pileup["reasons"] == ["overdue_pileup"]
        assert pileup["today_target_count"] == 15
        assert pileup["deferred_count"] == 26

        # Both thresholds triggered together
        both = evaluate_backlog_trigger(days_since_last_review=6, overdue_count=65)
        assert both["should_trigger"] is True
        assert both["reasons"] == ["streak_gap", "overdue_pileup"]
        assert "15" in both["message_zh"]

        # Streak gap >= 3 with 0 overdue -> natural copy without awkward "0 张"
        zero_due = evaluate_backlog_trigger(days_since_last_review=4, overdue_count=0)
        assert zero_due["should_trigger"] is True
        assert zero_due["today_target_count"] == 0
        assert "0 张" not in zero_due["message_zh"]

    def test_gentle_recovery_plan_caps_today_at_15_spreads_evenly_and_preserves_fsrs_sd(self):
        now_ts = 1_770_000_000.0
        cards = _make_overdue_cards(65, now_ts)
        snapshot_before = copy.deepcopy(cards)
        expected_sd = {c["entry_id"]: (c["stability"], c["difficulty"]) for c in cards}

        plan = build_gentle_recovery_plan(
            cards,
            daily_cap=15,
            spread_days=5,
            days_since_last_review=4,
            now=now_ts,
            timezone_name="Asia/Shanghai",
        )

        # Caller inputs must never be mutated
        assert cards == snapshot_before

        assert plan["triggered"] is True
        assert plan["fsrs_parameters_preserved"] is True
        assert plan["zero_token"] is True
        assert plan["kept_today"] == 15
        assert len(plan["today_cards"]) == 15
        assert plan["deferred_count"] == 50
        assert plan["total_overdue"] == 65

        # Smooth 5-day distribution: 50 / 5 == 10 cards per day
        spread_counts = [len(plan["deferred_schedule"][d]) for d in range(1, 6)]
        assert spread_counts == [10, 10, 10, 10, 10]
        assert max(spread_counts) - min(spread_counts) <= 1

        # Highest forgetting-risk (lowest retrievability) cards scheduled today
        max_today_r = max(c["retrievability"] for c in plan["today_cards"])
        min_deferred_r = min(
            c["retrievability"]
            for d in range(1, 6)
            for c in plan["deferred_schedule"][d]
        )
        assert max_today_r <= min_deferred_r + 1e-9

        # 100% preservation of original FSRS-6 S and D on every single card
        seen_ids = set()
        for planned in plan["all_planned_cards"]:
            cid = planned["entry_id"]
            seen_ids.add(cid)
            orig_s, orig_d = expected_sd[cid]
            assert planned["stability"] == orig_s
            assert planned["difficulty"] == orig_d
            assert planned["fsrs_parameters_preserved"] is True
        assert len(seen_ids) == 65

    def test_gentle_recovery_plan_edge_cases_empty_future_and_shorthand_sd_keys(self):
        now_ts = 1_770_000_000.0

        # Empty input
        empty = build_gentle_recovery_plan([], daily_cap=15, spread_days=5, now=now_ts)
        assert empty["total_overdue"] == 0
        assert empty["kept_today"] == 0
        assert empty["deferred_count"] == 0
        assert empty["today_cards"] == []
        assert empty["fsrs_parameters_preserved"] is True

        # Mixed overdue + future + S/D shorthand keys
        mixed = [
            {"id": "c_overdue_1", "S": 4.25, "D": 6.8, "due_at": now_ts - 5 * DAY, "retrievability": 0.41},
            {"id": "c_overdue_2", "S": 12.0, "D": 4.1, "due_at": now_ts - 2 * DAY, "retrievability": 0.72},
            {"id": "c_future", "S": 30.0, "D": 3.5, "due_at": now_ts + 10 * DAY, "retrievability": 0.96},
        ]
        plan = build_gentle_recovery_plan(
            mixed,
            daily_cap=1,
            spread_days=3,
            now=now_ts,
            timezone_name="Invalid/Zone",
        )
        assert plan["total_overdue"] == 2
        assert plan["untouched_future_count"] == 1
        assert plan["today_cards"][0]["id"] == "c_overdue_1"
        assert plan["today_cards"][0]["S"] == 4.25
        assert plan["today_cards"][0]["D"] == 6.8
        assert plan["deferred_schedule"][1][0]["id"] == "c_overdue_2"
        assert plan["deferred_schedule"][1][0]["S"] == 12.0
        assert plan["deferred_schedule"][1][0]["D"] == 4.1
        assert plan["untouched_future_cards"][0]["id"] == "c_future"

    def test_pause_new_cards_and_safe_interval_nudge_clamping(self):
        paused = build_pause_new_cards_config(
            True, previous_new_cards_per_day=20, desired_retention=0.95
        )
        assert paused["pause_new_cards"] is True
        assert paused["new_cards_per_day"] == 0
        assert paused["restore_new_cards_per_day"] == 20
        assert paused["desired_retention"] == 0.90  # clamped to safe upper bound

        resumed = build_pause_new_cards_config(False, previous_new_cards_per_day=20)
        assert resumed["pause_new_cards"] is False
        assert resumed["new_cards_per_day"] == 20

        # Single-card interval nudge with safety bounds & S/D preservation
        now_ts = 1_770_000_000.0
        card = {"entry_id": 42, "interval_days": 10.0, "stability": 11.4, "difficulty": 5.3}
        card_before = copy.deepcopy(card)

        # Normal in-bounds nudge
        ok = nudge_card_interval(card, 18.0, now=now_ts)
        assert ok["clamped"] is False
        assert ok["applied_interval_days"] == 18.0
        assert ok["stability"] == 11.4
        assert ok["difficulty"] == 5.3
        assert ok["fsrs_parameters_preserved"] is True
        assert ok["new_due_at"] == pytest.approx(now_ts + 18.0 * DAY)
        assert card == card_before

        # Downward hand-slip (negative / zero) -> clamped to 1.0 day
        low = nudge_card_interval(card, -7.5, now=now_ts)
        assert low["clamped"] is True
        assert low["clamp_reason"] == "below_safe_min"
        assert low["applied_interval_days"] == 1.0
        assert low["stability"] == 11.4
        assert low["difficulty"] == 5.3

        # Upward hand-slip (9999 days on 10d card) -> clamped to 3x = 30.0 days
        high = nudge_card_interval(card, 9999.0, now=now_ts)
        assert high["clamped"] is True
        assert high["clamp_reason"] == "above_safe_max"
        assert high["applied_interval_days"] == 30.0
        assert high["safe_max_days"] == 30.0
        assert high["stability"] == 11.4
        assert high["difficulty"] == 5.3

        # Mature card absolute ceiling (365d)
        mature = {"entry_id": 99, "interval_days": 200.0, "stability": 210.0, "difficulty": 2.9}
        capped = nudge_card_interval(mature, float("inf"), now=now_ts)
        assert capped["clamped"] is True
        assert capped["applied_interval_days"] == 365.0
        assert capped["stability"] == 210.0
        assert capped["difficulty"] == 2.9

        # NaN rejected cleanly
        with pytest.raises(ValueError):
            nudge_card_interval(card, math.nan, now=now_ts)

        # Inverted min/max bounds rejected cleanly
        with pytest.raises(ValueError):
            nudge_card_interval(card, 10.0, now=now_ts, min_days=50.0, max_days=20.0)

        # Malformed card interval_days falls back gracefully without crashing
        malformed_res = nudge_card_interval({"id": "bad", "interval_days": "oops"}, 10.0, now=now_ts)
        assert malformed_res["applied_interval_days"] == 10.0
        assert malformed_res["fsrs_parameters_preserved"] is True

    def test_large_backlog_day_window_and_pause_preference_persistence(self, monkeypatch):
        now_ts = 1_770_000_000.0
        huge_cards = [
            {"id": f"c_{i}", "due_at": now_ts - (i % 20 + 1) * DAY, "interval_days": "bad" if i == 0 else 4.0}
            for i in range(1500)
        ]
        plan = build_gentle_recovery_plan(huge_cards, daily_cap=15, spread_days=1, now=now_ts)
        day1 = plan["deferred_schedule"][1]
        assert len(day1) == 1485
        # All deferred Day-1 cards must remain strictly within Day 1's 12h daytime window
        span_seconds = day1[-1]["planned_due_at"] - day1[0]["planned_due_at"]
        assert 0 <= span_seconds <= 12 * 3600

        # Persistence round-trip via scheduler target hooks (isolated monkeypatch)
        saved_calls: list[dict] = []

        def fake_load(*, timezone: str = "UTC", **_kwargs):
            assert timezone == "Asia/Shanghai"
            return {"new_cards_per_day": 22, "desired_retention": 0.94}

        def fake_save(**kwargs):
            saved_calls.append(kwargs)
            return kwargs

        import deeptutor.services.practice.backlog_recovery as br_mod

        monkeypatch.setattr(br_mod, "load_study_target", fake_load)
        monkeypatch.setattr(br_mod, "save_study_target", fake_save)

        res = apply_pause_new_cards_preference(True, timezone_name="Asia/Shanghai")
        assert res["pause_new_cards"] is True
        assert res["new_cards_per_day"] == 0
        assert res["restore_new_cards_per_day"] == 22
        assert res["desired_retention"] == 0.90
        assert saved_calls == [
            {"new_cards_per_day": 0, "desired_retention": 0.90, "timezone": "Asia/Shanghai"}
        ]


class TestMicroTurnSocraticAndTokenSavings:
    def test_three_stage_flow_no_first_turn_spoiler_and_strict_length_caps(self):
        # Stage 1: diagnostic (Turn 1) — never spoils answer even if candidate tries to leak
        step1 = run_micro_turn_step(
            current_stage=None,
            turn_index=1,
            topic="拉格朗日中值定理",
            reference_answer="f'(xi) = (f(b)-f(a))/(b-a)",
            candidate_reply=(
                "答案是 f'(xi) = (f(b)-f(a))/(b-a)。"
                "我们现在从头讲起，拉格朗日中值定理要求函数在闭区间连续且在开区间可导。"
                + "这是一段超长讲义废话。" * 40
            ),
            language="zh",
        )
        assert step1.stage == "diagnostic"
        assert step1.allow_answer_reveal is False
        assert step1.spoiler_redacted is True
        assert "f'(xi)" not in step1.reply
        assert len(step1.reply) >= 6
        assert step1.reply.strip(" 。.!?！？") != ""
        assert step1.char_count <= MAX_MICRO_TURN_CHARS
        assert step1.sentence_count <= MAX_MICRO_TURN_SENTENCES

        # Stage 2: nudge (Turn 2, incomplete answer) — <= 2 sentences & <= 90 chars, no spoiler
        long_essay = (
            "你已经注意到了连续性。"
            "接下来想想端点连线的斜率代表什么？"
            "第三句不应该出现。"
            "第四句更不应该出现。"
            + "额外长文填充内容。" * 60
        )
        step2 = run_micro_turn_step(
            current_stage="diagnostic",
            turn_index=2,
            topic="拉格朗日中值定理",
            student_response="函数好像要连续",
            reference_answer="f'(xi) = (f(b)-f(a))/(b-a)",
            key_step_keywords=["割线斜率", "开区间可导"],
            candidate_reply=long_essay,
            language="zh",
        )
        assert step2.stage == "nudge"
        assert step2.allow_answer_reveal is False
        assert step2.truncated_to_budget is True
        assert step2.sentence_count <= MAX_MICRO_TURN_SENTENCES
        assert step2.char_count <= MAX_MICRO_TURN_CHARS

        # Stage 3a: unlock when learner hits key step
        step3_key = run_micro_turn_step(
            current_stage="nudge",
            turn_index=3,
            topic="拉格朗日中值定理",
            student_response="内部某点切线平行于两端点割线斜率",
            reference_answer="f'(xi) = (f(b)-f(a))/(b-a)",
            key_step_keywords=["割线斜率", "开区间可导"],
            language="zh",
        )
        assert step3_key.stage == "unlock"
        assert step3_key.allow_answer_reveal is True
        assert "f'(xi)" in step3_key.reply

        # Stage 3b: unlock immediately on explicit help request
        assert (
            advance_micro_turn_stage(
                "nudge",
                turn_index=2,
                student_response="我卡住了，直接告诉我吧",
            )
            == "unlock"
        )

        # Prefix cache stability across all 3 stages
        p1 = build_micro_turn_prompt("diagnostic", topic="特征值", language="zh")
        p2 = build_micro_turn_prompt("nudge", topic="特征值", language="zh")
        p3 = build_micro_turn_prompt("unlock", topic="特征值", language="zh")
        assert p1.cacheable_system_prefix == p2.cacheable_system_prefix == p3.cacheable_system_prefix

    def test_enforce_constraints_handles_english_and_empty_inputs(self):
        reply, redacted, truncated = enforce_micro_turn_constraints(
            "The answer is 42. Here is an exhaustive multi-paragraph lecture. " * 12,
            stage="nudge",
            reference_answer="42",
            topic="Eigenvalues",
            language="en",
        )
        assert redacted is True
        assert "42" not in reply
        assert len(reply) <= MAX_MICRO_TURN_CHARS

        fallback, _, _ = enforce_micro_turn_constraints("", stage="diagnostic", language="en")
        assert 5 < len(fallback) <= MAX_MICRO_TURN_CHARS

    def test_socratic_regression_turn1_guard_decimal_spoilers_whitespace_and_chinese_modal(self):
        # 1. Turn-1 hard no-spoiler invariant even if learner opens with "我不会"
        t1_help = run_micro_turn_step(
            current_stage="diagnostic",
            turn_index=1,
            student_response="这道题我不会，帮帮我",
            reference_answer="42",
        )
        assert t1_help.stage == "diagnostic"
        assert t1_help.allow_answer_reveal is False
        assert "42" not in t1_help.reply

        # 2. Normal Chinese reasoning using modal "不会" MUST NOT trigger false-positive unlock
        t2_modal = run_micro_turn_step(
            current_stage="diagnostic",
            turn_index=2,
            student_response="这里分母不会等于零，所以导数不会变号",
            reference_answer="42",
        )
        assert t2_modal.stage == "nudge"
        assert t2_modal.allow_answer_reveal is False

        # 3. Decimal spoiler lead must not leave broken ".14." fragment
        dec_reply, dec_redacted, _ = enforce_micro_turn_constraints(
            "The answer is 3.14. What relates circumference to diameter?",
            stage="diagnostic",
            reference_answer="3.14",
            language="en",
        )
        assert dec_redacted is True
        assert "3.14" not in dec_reply
        assert ".14" not in dec_reply
        assert dec_reply.startswith("What relates")

        # 4. Whitespace-normalized formula spoiler & single-char choice spoiler are redacted
        space_reply, space_redacted, _ = enforce_micro_turn_constraints(
            "由公式 F=ma 可知，合力为零时加速度是多少？",
            stage="nudge",
            reference_answer="F = ma",
            language="zh",
        )
        assert space_redacted is True
        assert "F=ma" not in space_reply

        single_reply, single_redacted, _ = enforce_micro_turn_constraints(
            "所以这道题应该选 B，再想想单调性？",
            stage="nudge",
            reference_answer="B",
            language="zh",
        )
        assert single_redacted is True
        assert "选 B" not in single_reply

        # 5. Final nudge turn reports next_stage == "unlock"
        final_nudge = run_micro_turn_step(
            current_stage="nudge",
            turn_index=4,
            max_nudge_turns=3,
            student_response="还是不太确定",
        )
        assert final_nudge.stage == "nudge"
        assert final_nudge.next_stage == "unlock"

        # 6. English nudge fallback with key_step_hint MUST respect <= 2 sentences ceiling
        en_nudge_fb = run_micro_turn_step(
            current_stage="diagnostic",
            turn_index=2,
            student_response="I am not sure",
            key_step_hint="chain rule",
            language="en",
        )
        assert en_nudge_fb.stage == "nudge"
        assert en_nudge_fb.sentence_count <= MAX_MICRO_TURN_SENTENCES
        assert en_nudge_fb.char_count <= MAX_MICRO_TURN_CHARS

        # 7. Diagnostic fallback with abbreviated topic ("Ch. 3 ...") stays <= 1 sentence
        en_diag_topic = run_micro_turn_step(
            current_stage=None,
            turn_index=1,
            topic="Ch. 3 Mean Value Theorem",
            language="en",
        )
        assert en_diag_topic.stage == "diagnostic"
        assert en_diag_topic.sentence_count <= 1
        assert en_diag_topic.char_count <= MAX_MICRO_TURN_CHARS

        # 8. LaTeX $-wrapped reference_answer catches bare formula leak, English single-char choice,
        #    short diagnostic filler lead ("OK. What ...?"), and hint re-leak in fallback
        dollar_reply, dollar_redacted, _ = enforce_micro_turn_constraints(
            "Notice that f'(x) = 2x here, what is the slope?",
            stage="nudge",
            reference_answer="$f'(x) = 2x$",
            language="en",
        )
        assert dollar_redacted is True
        assert "f'(x) = 2x" not in dollar_reply

        en_choice_reply, en_choice_redacted, _ = enforce_micro_turn_constraints(
            "You should choose B here, why does it hold?",
            stage="nudge",
            reference_answer="B",
            language="en",
        )
        assert en_choice_redacted is True
        assert "choose B" not in en_choice_reply

        diag_filler, _, _ = enforce_micro_turn_constraints(
            "OK. What is the first condition you notice for continuity?",
            stage="diagnostic",
            language="en",
        )
        assert diag_filler.endswith("?")
        assert "continuity" in diag_filler

        hint_leak = run_micro_turn_step(
            current_stage="diagnostic",
            turn_index=2,
            student_response="hmm",
            reference_answer="F = ma",
            key_step_hint="use F = ma",
            candidate_reply="The answer is F = ma.",
            language="en",
        )
        assert "F = ma" not in hint_leak.reply
        assert hint_leak.sentence_count <= MAX_MICRO_TURN_SENTENCES

        # 9. Empty local_engine_name must not produce duplicate "本地 本地引擎"
        empty_engine = compute_token_savings_summary(local_engine_name="")
        assert empty_engine.human_label_zh == "本地引擎零消耗"
        assert empty_engine.human_label_en == "Local Engine · Zero tokens"
        assert "本地 本地" not in empty_engine.human_label_zh
        assert "本地 本地" not in empty_engine.detail_zh

    def test_token_savings_summary_modes_and_zero_anxiety_copy(self):
        # 1. local_zero_token
        local = compute_token_savings_summary(local_engine_name="SymPy")
        assert local.mode == "local_zero_token"
        assert local.cache_hit_ratio == 1.0
        assert local.estimated_tokens_saved > 0
        assert local.human_label_zh == "本地 SymPy 零消耗"

        # 2. cache_hit
        cached = compute_token_savings_summary(
            total_prompt_tokens=1000,
            cached_prompt_tokens=880,
            completion_tokens=45,
            baseline_tokens=900,
        )
        assert cached.mode == "cache_hit"
        assert cached.cache_hit_ratio == 0.88
        assert cached.estimated_tokens_saved >= 880
        assert "88%" in cached.human_label_zh

        # 3. compact_turn
        compact = compute_token_savings_summary(
            total_prompt_tokens=180,
            cached_prompt_tokens=0,
            completion_tokens=40,
            baseline_tokens=860,
        )
        assert compact.mode == "compact_turn"
        assert compact.cache_hit_ratio == 0.0
        assert compact.estimated_tokens_saved == 640
        assert "Token" in compact.human_label_zh

        # Strict zero-anxiety check across all modes
        for summary in (local, cached, compact):
            combined = f"{summary.human_label_zh} {summary.detail_zh} {summary.human_label_en} {summary.detail_en}"
            for forbidden in ("余额", "充值", "倒计时", "警告", "balance", "top up", "countdown", "expired"):
                assert forbidden not in combined.lower()


class TestStudyFlowRouter:
    def _client(self) -> TestClient:
        app = FastAPI()
        app.include_router(study_flow_router, prefix="/api/study-flow")
        return TestClient(app)

    def test_all_study_flow_endpoints_end_to_end(self):
        client = self._client()
        now_ts = time.time()

        # 1. evaluate (zero internal FSRS acronym leak in learner-facing messages or token pill)
        r_eval = client.post(
            "/api/study-flow/backlog-recovery/evaluate",
            json={"days_since_last_review": 4, "overdue_count": 55},
        )
        assert r_eval.status_code == 200
        eval_body = r_eval.json()
        assert eval_body["should_trigger"] is True
        assert eval_body["token_savings"]["mode"] == "local_zero_token"
        assert "FSRS" not in eval_body["message_zh"]
        assert "FSRS" not in eval_body["message_en"]
        assert "FSRS" not in eval_body["token_savings"]["human_label_zh"]
        assert "FSRS" not in eval_body["token_savings"]["human_label_en"]

        # 2. plan
        cards = _make_overdue_cards(45, now_ts)
        r_plan = client.post(
            "/api/study-flow/backlog-recovery/plan",
            json={"cards": cards, "daily_cap": 15, "spread_days": 5, "days_since_last_review": 3},
        )
        assert r_plan.status_code == 200
        plan_body = r_plan.json()
        assert plan_body["kept_today"] == 15
        assert plan_body["deferred_count"] == 30
        assert plan_body["fsrs_parameters_preserved"] is True

        # 3. pause-new-cards
        r_pause = client.post(
            "/api/study-flow/backlog-recovery/pause-new-cards",
            json={"paused": True, "previous_new_cards_per_day": 18, "persist": False},
        )
        assert r_pause.status_code == 200
        assert r_pause.json()["new_cards_per_day"] == 0
        assert r_pause.json()["pause_new_cards"] is True

        # 4. nudge-interval
        r_nudge = client.post(
            "/api/study-flow/backlog-recovery/nudge-interval",
            json={
                "card": {"entry_id": 7, "interval_days": 8.0, "stability": 9.1, "difficulty": 4.4},
                "target_interval_days": 500.0,
            },
        )
        assert r_nudge.status_code == 200
        nudge_body = r_nudge.json()
        assert nudge_body["clamped"] is True
        assert nudge_body["applied_interval_days"] == 24.0
        assert nudge_body["stability"] == 9.1
        assert nudge_body["difficulty"] == 4.4
        assert "FSRS" not in nudge_body["transparency_note_zh"]
        assert "FSRS" not in nudge_body["transparency_note_en"]

        # 5. socratic micro-turn
        r_turn = client.post(
            "/api/study-flow/socratic/micro-turn",
            json={
                "current_stage": "diagnostic",
                "turn_index": 2,
                "topic": "牛顿第二定律",
                "student_response": "合力应该和速度有关？",
                "reference_answer": "F = ma",
                "candidate_reply": "答案是 F = ma。合力决定了加速度而不是速度，试想合力为零时速度会怎么变化？再多说一句凑字数。",
                "local_zero_token": False,
                "total_prompt_tokens": 500,
                "cached_prompt_tokens": 440,
                "completion_tokens": 30,
            },
        )
        assert r_turn.status_code == 200
        turn_body = r_turn.json()
        assert turn_body["stage"] == "nudge"
        assert turn_body["allow_answer_reveal"] is False
        assert "F = ma" not in turn_body["reply"]
        assert turn_body["char_count"] <= MAX_MICRO_TURN_CHARS
        assert turn_body["token_savings"]["mode"] == "cache_hit"

        # 6. token-savings estimate
        r_est = client.post(
            "/api/study-flow/token-savings/estimate",
            json={"local_engine_name": "SymPy"},
        )
        assert r_est.status_code == 200
        assert r_est.json()["mode"] == "local_zero_token"

        # 7. Validation & malformed inputs return clean 200/422 instead of 500
        r_bad_card = client.post(
            "/api/study-flow/backlog-recovery/plan",
            json={"cards": [{"id": "bad", "interval_days": "oops", "review_count": "bad"}]},
        )
        assert r_bad_card.status_code == 200

        r_bad_now = client.post(
            "/api/study-flow/backlog-recovery/plan",
            json={"cards": [], "now": 1e18},
        )
        assert r_bad_now.status_code == 422

        r_inverted = client.post(
            "/api/study-flow/backlog-recovery/nudge-interval",
            json={
                "card": {"id": "c1"},
                "target_interval_days": 10.0,
                "min_days": 100.0,
                "max_days": 10.0,
            },
        )
        assert r_inverted.status_code == 422

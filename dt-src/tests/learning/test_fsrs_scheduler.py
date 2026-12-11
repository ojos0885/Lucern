"""Unit tests for the calibrated FSRS-5 memory scheduler and Idea Specimen FSRS linkage."""

from __future__ import annotations

import json
import math
import sqlite3
import time
import unittest

from deeptutor.learning.models import (
    KnowledgeType,
    LearningEvidence,
    LearningProgress,
    ReviewStrategyTemplate,
)
from deeptutor.learning.review_strategy import scheduler_for_progress
from deeptutor.learning.scheduler import (
    DEFAULT_FSRS_WEIGHTS,
    FSRSScheduler,
    fsrs_next_interval,
    fsrs_power_forgetting_curve,
    fsrs_stability_from_interval,
)


class TestFSRSScheduler(unittest.TestCase):
    def test_fsrs_power_law_exact_identity_at_stability(self) -> None:
        for s in (0.5, 3.173, 12.5, 60.0):
            self.assertTrue(math.isclose(fsrs_power_forgetting_curve(s, s), 0.90, rel_tol=1e-9))
            inv = fsrs_next_interval(s, 0.90)
            self.assertTrue(math.isclose(inv, s, rel_tol=1e-9))

        self.assertLess(fsrs_next_interval(10.0, 0.95), 10.0)
        self.assertGreater(fsrs_next_interval(10.0, 0.85), 10.0)
        recovered = fsrs_stability_from_interval(fsrs_next_interval(8.4, 0.87), 0.87)
        self.assertTrue(math.isclose(recovered, 8.4, rel_tol=1e-6))

    def test_fsrs_scheduler_expands_stability_and_handles_lapses(self) -> None:
        sched = FSRSScheduler(desired_retention=0.9)
        t0 = 1_700_000_000.0
        state = sched.get_initial_state(KnowledgeType.CONCEPT, now=t0)
        self.assertEqual(state.review_count, 0)

        ev1 = LearningEvidence(
            knowledge_point_id="kp_bayes",
            timestamp=t0 + 86400.0,
            assessment_type="quiz",
            result="correct",
            quality=0.85,
        )
        sched.schedule_review(state, KnowledgeType.CONCEPT, ev1)
        s1 = state.stability
        self.assertGreaterEqual(s1, DEFAULT_FSRS_WEIGHTS[2])
        self.assertEqual(state.review_count, 1)
        self.assertEqual(state.lapse_count, 0)

        t2 = ev1.timestamp + s1 * 86400.0
        r_before = sched.retrievability(state, now=t2)
        self.assertAlmostEqual(r_before, 0.90, places=2)

        ev2 = LearningEvidence(
            knowledge_point_id="kp_bayes",
            timestamp=t2,
            assessment_type="review",
            result="correct",
            quality=0.88,
        )
        sched.schedule_review(state, KnowledgeType.CONCEPT, ev2)
        s2 = state.stability
        self.assertGreater(s2, s1 * 1.8)

        t3 = t2 + s2 * 86400.0
        ev3 = LearningEvidence(
            knowledge_point_id="kp_bayes",
            timestamp=t3,
            assessment_type="review",
            result="incorrect",
            quality=0.1,
        )
        sched.schedule_review(state, KnowledgeType.CONCEPT, ev3)
        self.assertEqual(state.lapse_count, 1)
        self.assertLess(state.stability, s2)
        self.assertTrue(state.scheduled_after_failure)

    def test_review_strategy_resolves_fsrs_engine_without_breaking_baseline(self) -> None:
        prog = LearningProgress(path_id="p1", book_id="b1", title="Linear Algebra")
        default_sched = scheduler_for_progress(prog)
        self.assertTrue(isinstance(default_sched, FSRSScheduler))

        base_tpl = ReviewStrategyTemplate(
            template_id="fixed-baseline",
            name="Fixed Baseline",
            desired_retention=0.9,
            scheduler_engine="baseline",
            intervals={
                KnowledgeType.MEMORY: [0, 1, 3, 7, 14, 30, 60],
                KnowledgeType.CONCEPT: [3, 7, 14, 30],
                KnowledgeType.PROCEDURE: [3, 7, 14],
                KnowledgeType.DESIGN: [14, 28],
            },
        )
        prog.review_strategy = base_tpl.as_binding()
        base_sched = scheduler_for_progress(prog)
        self.assertFalse(isinstance(base_sched, FSRSScheduler))

        tpl = ReviewStrategyTemplate(
            template_id="fsrs-scientific",
            name="FSRS Scientific",
            desired_retention=0.9,
            scheduler_engine="fsrs",
            intervals={
                KnowledgeType.MEMORY: [0, 1, 3, 7, 14, 30, 60],
                KnowledgeType.CONCEPT: [3, 7, 14, 30],
                KnowledgeType.PROCEDURE: [3, 7, 14],
                KnowledgeType.DESIGN: [14, 28],
            },
        )
        prog.review_strategy = tpl.as_binding()
        fsrs_sched = scheduler_for_progress(prog)
        self.assertTrue(isinstance(fsrs_sched, FSRSScheduler))


if __name__ == "__main__":
    unittest.main()

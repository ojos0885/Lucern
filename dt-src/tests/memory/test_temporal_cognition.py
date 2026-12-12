"""Unit tests for Graphiti-inspired bi-temporal cognitive evolution memory."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from deeptutor.learning.models import (
    ErrorRecord,
    ErrorType,
    KnowledgePoint,
    KnowledgeType,
    LearningModule,
    LearningProgress,
    RetryAttempt,
)
from deeptutor.learning.storage import LearningStore
from deeptutor.services.memory.paths import memory_path_service_override
from deeptutor.services.memory.store import get_memory_store
from deeptutor.services.memory.temporal_cognition import (
    get_temporal_cognition_snapshot,
    record_cognitive_state,
    sync_temporal_cognition_from_learning,
)
from deeptutor.services.path_service import PathService


class TemporalCognitionTests(unittest.TestCase):
    def test_supersedes_misconception_without_overwriting_history_and_injects_l3(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ps = PathService(workspace_root=Path(tmp) / "ws")
            with memory_path_service_override(ps):
                # Default read_l3_concat remains unchanged when no temporal edges exist
                mem_store = get_memory_store()
                self.assertEqual("", mem_store.read_l3_concat())

                first = record_cognitive_state(
                    concept_label="实对称矩阵特征向量正交性",
                    concept_key="sym_matrix_ortho",
                    epistemic_state="misconception",
                    summary="误以为任意方阵不同特征值对应的特征向量均彼此正交",
                    surface="quiz",
                    evidence_ref="quiz:q_101",
                    valid_from="2026-11-10T09:00:00Z",
                )
                self.assertFalse(first["transitioned"])
                self.assertIsNone(first["edge"]["invalid_at"])

                # Transition to mastered -> prior edge invalidated & linked, never overwritten!
                second = record_cognitive_state(
                    concept_label="实对称矩阵特征向量正交性",
                    concept_key="sym_matrix_ortho",
                    epistemic_state="mastered",
                    summary="已掌握谱定理：仅实对称/正规矩阵必然存在标准正交特征基",
                    surface="quiz",
                    evidence_ref="quiz:q_108",
                    valid_from="2026-11-18T14:30:00Z",
                )
                self.assertTrue(second["transitioned"])
                self.assertEqual(
                    second["superseded_edge"]["invalid_at"],
                    "2026-11-18T14:30:00Z",
                )
                self.assertEqual(
                    second["superseded_edge"]["superseded_by"],
                    second["edge"]["edge_id"],
                )
                self.assertEqual(
                    second["edge"]["supersedes"],
                    first["edge"]["edge_id"],
                )

                snap = get_temporal_cognition_snapshot(sync_learning=False)
                self.assertEqual(snap["stats"]["total_edges"], 2)
                self.assertEqual(snap["stats"]["active_mastered"], 1)
                self.assertEqual(snap["stats"]["active_misconceptions"], 0)
                self.assertEqual(snap["stats"]["breakthroughs_count"], 1)

                from deeptutor.services.memory.temporal_cognition import (
                    format_temporal_cognition_for_prompt,
                )

                self.assertEqual("", mem_store.read_l3_concat())
                l3_prompt = format_temporal_cognition_for_prompt()
                self.assertIn("Cognitive Evolution (Bi-Temporal)", l3_prompt)
                self.assertIn("Overcome Breakthrough", l3_prompt)
                self.assertIn("supersedes invalidated misconception", l3_prompt)

    def test_sync_from_learning_progress_materializes_breakthrough_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ps = PathService(workspace_root=root / "ws")
            learning_store = LearningStore(root / "learning")

            progress = LearningProgress(
                book_id="lin_alg_path",
                modules=[
                    LearningModule(
                        id="m1",
                        name="Eigenvalues",
                        order=1,
                        knowledge_points=[
                            KnowledgePoint(
                                id="kp_svd",
                                name="奇异值分解与特征值分解的区别",
                                type=KnowledgeType.CONCEPT,
                                module_id="m1",
                            )
                        ],
                    )
                ],
                mastery_levels={"kp_svd": 0.9},
                error_records=[
                    ErrorRecord(
                        id="err_1",
                        question_id="q_55",
                        knowledge_point_id="kp_svd",
                        module_id="m1",
                        error_type=ErrorType.UNDERSTANDING_DEVIATION,
                        ai_confirmation="混淆了非方阵奇异值与方阵特征值定义域",
                        retry_history=[
                            RetryAttempt(timestamp=1_795_005_600.0, is_correct=True, attempt_number=1)
                        ],
                        status="graduated",
                        created_at=1_795_000_000.0,
                    )
                ],
            )
            learning_store.save(progress)

            with memory_path_service_override(ps):
                edges = sync_temporal_cognition_from_learning(learning_store)
                self.assertEqual(len(edges), 2)
                old_edge = next(e for e in edges if e.epistemic_state == "provisional")
                new_edge = next(e for e in edges if e.epistemic_state == "mastered")
                self.assertIsNotNone(old_edge.review_due_at)
                self.assertEqual(old_edge.invalid_at, new_edge.valid_from)
                from datetime import datetime

                self.assertEqual(datetime.fromisoformat(new_edge.valid_from).timestamp(), 1_795_005_600.0)
                self.assertEqual(old_edge.superseded_by, new_edge.edge_id)
                self.assertEqual(new_edge.supersedes, old_edge.edge_id)


if __name__ == "__main__":
    unittest.main()

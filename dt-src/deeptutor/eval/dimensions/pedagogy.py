from __future__ import annotations


def evaluate(case):
    data = case.inputs
    if case.task == "isomorphic":
        import asyncio

        from deeptutor.services.practice.isomorphic_variant_service import verify_candidate

        try:
            _, provenance = asyncio.run(verify_candidate(data["candidate"], data["original"], "en"))
        except ValueError:
            return "rejected"
        return provenance
    if case.task == "problem_episode":
        from deeptutor.services.practice.tutor_guard import detect_problem_episode_state

        return detect_problem_episode_state(data["question"], data["history"])
    if case.task == "worked_example":
        from contextlib import closing
        from pathlib import Path
        import sqlite3
        from tempfile import TemporaryDirectory
        from time import time

        from deeptutor.services.cognition.identity import scope_keys
        from deeptutor.services.cognition.store import append_cognitive_evidence, resolve_or_mint_kc
        from deeptutor.services.practice.closed_loop_engine.pedagogy import (
            _should_use_worked_example,
        )
        from deeptutor.services.storage.sqlite_conn import close_thread_local_connections

        with TemporaryDirectory() as directory:
            try:
                db = Path(directory) / "prior.sqlite3"
                user, workspace = scope_keys(None, None)
                scope = {"user_id": user, "workspace_id": workspace}
                with closing(sqlite3.connect(db)) as conn, conn:
                    kc = resolve_or_mint_kc(conn, label=data["topic"], **scope)
                    for n, correct in enumerate(data["prior_answers"]):
                        append_cognitive_evidence(
                            conn,
                            **scope,
                            event={
                                "kc_id": kc,
                                "event_id": f"prior-{n}",
                                "observed_at": time() - 600 + n,
                                "event_kind": "quiz_attempt",
                                "source_brain": "practice",
                                "grading_tier": "deterministic",
                                "is_correct": int(correct),
                                "material_id": data["material"],
                            },
                        )
                return _should_use_worked_example(
                    db, user_text=data["question"], material_id=data["material"]
                )
            finally:
                close_thread_local_connections(path_prefix=directory, checkpoint=True)
    if case.task == "derivation":
        from deeptutor.services.practice.step_verifier import _verify_steps_deterministic

        result = _verify_steps_deterministic(
            data["steps"], expected_answer=data["answer"], zh=False
        )
        if result is None:
            raise ValueError("Step verifier returned no verdict")
        return result["earliest_error_step"] or 0
    if case.task == "forgetting":
        from deeptutor.services.practice.scheduler import compute_retrievability

        return compute_retrievability(data["days"], data["stability"])
    if case.task == "symbolic":
        from deeptutor.services.practice.math_verifier import check_symbolic_equivalence

        verdict, _ = check_symbolic_equivalence(data["student"], data["answer"])
        return verdict
    if case.task == "try_first":
        from deeptutor.services.practice.tutor_guard import StreamingSpoilerGate

        gate = StreamingSpoilerGate(user_prompt=data["question"], language="en")
        delivered = "".join(
            gate.feed(text, expected_answer=data["answer"]) for text in data["chunks"]
        )
        delivered += gate.flush(expected_answer=data["answer"])
        return {"held": gate.tripped, "answer_visible": data["answer"] in delivered}
    raise ValueError(f"Unknown pedagogy task {case.task}")

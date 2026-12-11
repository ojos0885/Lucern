import sqlite3

from deeptutor.services import auth
from deeptutor.services.practice import feedback_engine as feedback


def test_legacy_desktop_feedback_replays_and_undo_preserves_other_scopes(tmp_path, monkeypatch):
    with sqlite3.connect(tmp_path / "course.sqlite3") as conn:
        conn.row_factory = sqlite3.Row
        feedback.initialize_feedback_tables(conn)

        def review(owner, workspace, request):
            return feedback.record_attempt_feedback(
                conn,
                owner_id=owner,
                workspace_id=workspace,
                entry_id=1,
                request_id=request,
                rating="good",
                correct=True,
                was_mistake=False,
            )

        monkeypatch.setattr(auth, "AUTH_ENABLED", True)
        review("local-admin", "a", "old")
        review("local-admin", "b", "other-workspace")
        review("learner", "a", "other-learner")
        assert (
            feedback.get_momentum_state(conn, owner_id="local", workspace_id="a")["reviewCount"]
            == 0
        )
        monkeypatch.setattr(auth, "AUTH_ENABLED", False)
        conn.commit()
        with sqlite3.connect(f"file:{tmp_path / 'course.sqlite3'}?mode=ro", uri=True) as reader:
            reader.row_factory = sqlite3.Row
            assert (
                feedback.get_momentum_state(reader, owner_id="local", workspace_id="a")[
                    "reviewCount"
                ]
                == 1
            )
        review("local", "a", "old")
        assert (
            feedback.get_momentum_state(conn, owner_id="local", workspace_id="a")["reviewCount"]
            == 1
        )
        assert (
            feedback.void_attempt_feedback(
                conn, owner_id="local", workspace_id="a", request_id="old"
            )["reviewCount"]
            == 0
        )
        assert list(
            map(
                tuple,
                conn.execute(
                    "SELECT owner_id,workspace_id FROM practice_feedback_events ORDER BY request_id"
                ),
            )
        ) == [
            ("local", "a"),
            ("learner", "a"),
            ("local-admin", "b"),
        ]

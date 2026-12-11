import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from deeptutor.services.practice.drafts import DraftConflict, initialize_drafts, read_draft, save_draft


def connect(path):
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def test_late_save_cannot_replace_new_answer_or_confirmed_submission(tmp_path):
    with connect(tmp_path / 'drafts.db') as conn:
        initialize_drafts(conn)
        first = save_draft(conn, 'quiz', 'q:1', {'typed': 'first'}, expected_updated_at=0)
        second = save_draft(conn, 'quiz', 'q:1', {'typed': 'second'}, expected_updated_at=first['updated_at'])
        with pytest.raises(DraftConflict):
            save_draft(conn, 'quiz', 'q:1', {'typed': 'late'}, expected_updated_at=first['updated_at'])
        saved = save_draft(conn, 'quiz', 'q:1', {}, 'submitted', expected_updated_at=second['updated_at'])
        with pytest.raises(DraftConflict):
            save_draft(conn, 'quiz', 'q:1', {'typed': 'resurrected'}, expected_updated_at=second['updated_at'])
        assert read_draft(conn, 'quiz', 'q:1') == saved


def test_concurrent_tabs_cannot_both_replace_the_same_revision(tmp_path):
    path = tmp_path / 'drafts.db'
    with connect(path) as conn:
        initialize_drafts(conn)
        original = save_draft(conn, 'practice', 'entry:1', {'answer': 'original'})

    def write(text):
        with connect(path) as conn:
            try:
                return save_draft(conn, 'practice', 'entry:1', {'answer': text}, expected_updated_at=original['updated_at'])
            except DraftConflict:
                return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(write, ['tab-a', 'tab-b']))
    assert sum(value is not None for value in results) == 1
    with connect(path) as conn:
        assert read_draft(conn, 'practice', 'entry:1') == next(value for value in results if value)


def test_revision_advances_even_if_clock_moves_back_and_legacy_rows_remain_readable(tmp_path):
    with connect(tmp_path / 'drafts.db') as conn:
        initialize_drafts(conn)
        original = save_draft(conn, 'quiz', 'q:1', {'typed': 'old'}, now=100)
        updated = save_draft(conn, 'quiz', 'q:1', {'typed': 'new'}, now=90, expected_updated_at=100)
        assert updated['updated_at'] > original['updated_at']
        with pytest.raises(DraftConflict):
            save_draft(conn, 'quiz', 'q:1', {'typed': 'incorrectly assumed absent'}, expected_updated_at=0)

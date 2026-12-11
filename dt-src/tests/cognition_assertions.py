"""Read the canonical identity stored by a real practice or mastery write."""

from contextlib import closing
import sqlite3

from deeptutor.services.cognition.identity import normalize_label, scope_keys


def persisted_kc(db_path, legacy, *, path_id=""):
    scope = scope_keys(None, None)
    with closing(sqlite3.connect(db_path)) as con:
        rows = con.execute(
            """SELECT kc_id FROM kc_objective_links WHERE user_id=? AND workspace_id=?
            AND objective_id=? AND (?='' OR path_id=?)
            UNION SELECT kc_id FROM kc_aliases WHERE user_id=? AND workspace_id=? AND alias_norm=?""",
            (*scope, legacy, path_id, path_id, *scope, normalize_label(legacy)),
        ).fetchall()
        assert len(rows) == 1, (legacy, path_id, rows)
        return rows[0][0]

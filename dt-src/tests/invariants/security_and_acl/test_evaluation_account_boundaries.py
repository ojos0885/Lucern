"""The release ACL probe must work from an uninstalled checkout with no source path hints."""

from deeptutor.eval.account_matrix import READ_SURFACES, ROLES, account_matrix


def test_isolated_probe_checks_all_roles_and_rejects_anonymous_reads(monkeypatch, tmp_path):
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.chdir(tmp_path)
    account_matrix.cache_clear()
    try:
        matrix = account_matrix()
    finally:
        account_matrix.cache_clear()
    assert set(matrix) == {*ROLES, "anonymous"}
    for field in (*READ_SURFACES, "profile", "directory", "model_catalog"):
        assert matrix["anonymous"][field] == 401, field
    for name, role in ROLES.items():
        row = matrix[name]
        assert row["profile"] == 200 and row["own_profile"], name
        assert row["directory"] == (200 if role == "admin" else 403), name
        assert row["directory_count"] == (len(ROLES) if role == "admin" else 0)

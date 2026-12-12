"""Zero-trust security, 3-way merge, firewall, and echo-card tests for Obsidian mirror."""

from __future__ import annotations

import ast
from pathlib import Path
import time

from fastapi.testclient import TestClient
import pytest

from deeptutor.services.cognition.schema import ensure_cognition_schema
from deeptutor.services.practice.ecosystem_sync import parse_obsidian_markdown_cards
from deeptutor.services.storage.sqlite_conn import open_sqlite
from deeptutor.services.wiki import (
    compile_page_deterministic,
    edit_user_section,
    get_wiki_page_detail,
    resolve_wiki_file,
    sync_obsidian_mirror,
)
from deeptutor.services.wiki.obsidian_mirror import _resolve_mirror_root
from deeptutor.services.wiki.schema import ensure_wiki_schema


def _seed_learning_kc(conn, kc_id: str = "u_calc.limit_def") -> None:
    ensure_cognition_schema(conn)
    now = time.time()
    conn.execute(
        """INSERT OR REPLACE INTO cognitive_kcs
           (kc_id, workspace_id, user_id, canonical_slug, display_name, domain_tag,
            knowledge_type, status, origin_kind, refinement_tier, initial_prior, created_at, updated_at)
           VALUES (?, 'default', 'local', ?, ?, 'u_calc', 'concept', 'active', 'practice', 'rule', 0.25, ?, ?)""",
        (kc_id, kc_id, kc_id, now, now),
    )
    conn.execute(
        """INSERT OR REPLACE INTO learner_kc_state
           (workspace_id, user_id, kc_id, bkt_p_known, bkt_p_peak,
            fsrs_stability_days, fsrs_card_state, fsrs_reps, fsrs_lapses, fsrs_consecutive_lapses,
            verified_attempts, total_attempts, epistemic_tier, last_evidence_at, last_verified_at, updated_at)
           VALUES ('default', 'local', ?, 0.42, 0.42, 5.0, 'learning', 1, 0, 0, 1, 1, 'learning', ?, ?, ?)""",
        (kc_id, now, now, now),
    )


def test_obsidian_mirror_ast_has_zero_ledger_or_store_write_imports() -> None:
    mirror_file = (
        Path(__file__).resolve().parents[3]
        / "deeptutor"
        / "services"
        / "wiki"
        / "obsidian_mirror.py"
    )
    src = mirror_file.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(mirror_file))

    forbidden_symbols = {
        "append_cognitive_evidence",
        "rebuild_kc_projections",
        "PracticeStore",
        "LearningStore",
    }
    imported_names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported_names.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            for alias in node.names:
                imported_names.add(alias.name)
                imported_names.add(f"{mod}.{alias.name}")
        elif isinstance(node, ast.Name) and node.id in forbidden_symbols:
            pytest.fail(f"Forbidden symbol {node.id!r} referenced in obsidian_mirror.py:{node.lineno}")
        elif isinstance(node, ast.Attribute) and node.attr in forbidden_symbols:
            pytest.fail(f"Forbidden attribute {node.attr!r} referenced in obsidian_mirror.py:{node.lineno}")

    for sym in forbidden_symbols:
        assert not any(sym in name for name in imported_names), f"Forbidden import {sym!r} in obsidian_mirror.py"


def test_obsidian_mirror_path_locked_to_lucern_wiki_subdir(tmp_path: Path) -> None:
    vault = tmp_path / "MyVault"
    vault.mkdir()
    (vault / ".obsidian").mkdir()

    vault_dir, mirror_root = _resolve_mirror_root(str(vault))
    assert mirror_root == (vault_dir / "Lucern" / "Wiki").resolve()

    with pytest.raises(ValueError):
        _resolve_mirror_root(str(tmp_path / "DoesNotExistVault"))


def test_forged_mastery_frontmatter_dropped_logged_and_sqlite_unchanged(
    tmp_path: Path, monkeypatch
) -> None:
    vault = tmp_path / "ObsidianVault"
    vault.mkdir()
    (vault / ".obsidian").mkdir()
    monkeypatch.setenv("DEEPTUTOR_LINKED_FOLDER_ROOTS", str(tmp_path))

    db_path = tmp_path / "chat_history.db"
    wiki_root = tmp_path / "wiki"

    with open_sqlite(db_path) as conn:
        ensure_wiki_schema(conn)
        _seed_learning_kc(conn, "u_calc.limit_def")
        compile_page_deterministic(conn, "subjects/u_calc/u_calc.limit_def", wiki_root=wiki_root)

        # Initial push to <vault>/Lucern/Wiki/
        push_res = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="push",
            wiki_root=wiki_root,
        )
        assert "Lucern/Wiki/subjects/u_calc/u_calc.limit_def.md" in push_res["pushed_files"]

        vault_md_path = vault / "Lucern" / "Wiki" / "subjects" / "u_calc" / "u_calc.limit_def.md"
        assert vault_md_path.is_file()

        # Challenger attack: forge mastery: mastered, mastery_tier_readonly: mastered_fresh, fsrs_stability: 999
        original_text = vault_md_path.read_text(encoding="utf-8")
        forged_text = original_text.replace(
            "mastery_tier_readonly: learning",
            "mastery: mastered\nmastery_tier_readonly: mastered_fresh\nfsrs_stability: 999\nverified_attempts_readonly: 99",
        ).replace("aliases: []", "aliases:\n  - 极限直觉").replace("tags: []", "tags:\n  - calculus")
        vault_md_path.write_text(forged_text, encoding="utf-8")

        sync_res = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            wiki_root=wiki_root,
        )
        for forged_key in ("mastery", "mastery_tier_readonly", "fsrs_stability", "verified_attempts_readonly"):
            assert forged_key in sync_res["ignored_frontmatter_keys"]

        # Log audit recorded ignored_frontmatter_keys
        log_text = resolve_wiki_file(wiki_root, "log").read_text(encoding="utf-8")
        assert "ignored_frontmatter_keys" in log_text

        # Authoritative SQLite truth MUST be unchanged
        row = conn.execute(
            "SELECT epistemic_tier, verified_attempts FROM learner_kc_state WHERE kc_id = 'u_calc.limit_def'"
        ).fetchone()
        assert tuple(row) == ("learning", 1)
        assert conn.execute("SELECT COUNT(*) FROM cognitive_evidence_log").fetchone()[0] == 0

        # Vault file restored back to authoritative mastery_tier_readonly: learning
        restored_vault_text = vault_md_path.read_text(encoding="utf-8")
        assert "mastery_tier_readonly: learning" in restored_vault_text
        assert "mastery: mastered" not in restored_vault_text


def test_obsidian_3_way_merge_conflict_and_compiled_fence_staging(
    tmp_path: Path, monkeypatch
) -> None:
    vault = tmp_path / "Vault3Way"
    vault.mkdir()
    (vault / ".obsidian").mkdir()
    monkeypatch.setenv("DEEPTUTOR_LINKED_FOLDER_ROOTS", str(tmp_path))

    db_path = tmp_path / "chat_history.db"
    wiki_root = tmp_path / "wiki"
    pk = "subjects/u_calc/u_calc.limit_def"

    with open_sqlite(db_path) as conn:
        ensure_wiki_schema(conn)
        _seed_learning_kc(conn, "u_calc.limit_def")
        compile_page_deterministic(conn, pk, wiki_root=wiki_root)

        # Baseline push
        sync_obsidian_mirror(conn, vault_path=str(vault), direction="push", wiki_root=wiki_root)
        vault_file = vault / "Lucern" / "Wiki" / "subjects" / "u_calc" / "u_calc.limit_def.md"

        # 1. Unchanged both sides -> no-op
        noop_res = sync_obsidian_mirror(
            conn, vault_path=str(vault), direction="bidirectional", wiki_root=wiki_root
        )
        assert noop_res["pushed_files"] == []
        assert noop_res["pulled_user_edits"] == []
        assert noop_res["conflicts"] == []

        # 2. Vault-only user edit -> pulled cleanly into Lucern
        cur_vault = vault_file.read_text(encoding="utf-8")
        vault_file.write_text(
            cur_vault.replace(
                "<!-- lucern:user:end -->",
                "\nObsidian vault note addition.\n<!-- lucern:user:end -->",
            ),
            encoding="utf-8",
        )
        pull_res = sync_obsidian_mirror(
            conn, vault_path=str(vault), direction="bidirectional", wiki_root=wiki_root
        )
        assert pk in pull_res["pulled_user_edits"]
        detail = get_wiki_page_detail(conn, pk, wiki_root=wiki_root)
        assert "Obsidian vault note addition." in detail["user_section_md"]

        # 3. Dual-side user edit -> creates .conflict-*.md inside <vault>/Lucern/Wiki/
        edit_user_section(
            conn,
            pk,
            markdown="Lucern side edit.",
            expected_user_hash=detail["user_section_hash"],
            wiki_root=wiki_root,
        )
        vault_file.write_text(
            vault_file.read_text(encoding="utf-8").replace(
                "Obsidian vault note addition.",
                "Vault side edit.",
            ),
            encoding="utf-8",
        )
        conflict_res = sync_obsidian_mirror(
            conn, vault_path=str(vault), direction="bidirectional", wiki_root=wiki_root
        )
        assert len(conflict_res["conflicts"]) == 1
        conflict_rel = conflict_res["conflicts"][0]["conflict_file_rel"]
        conflict_path = vault / "Lucern" / "Wiki" / conflict_rel
        assert conflict_path.is_file()
        assert ".conflict-" in conflict_path.name
        # Neither side silently overwritten
        after_detail = get_wiki_page_detail(conn, pk, wiki_root=wiki_root)
        assert after_detail["user_section_md"] == "Lucern side edit."
        m_status = conn.execute(
            "SELECT conflict_status FROM wiki_obsidian_mirror_state WHERE page_key = ?",
            (pk,),
        ).fetchone()
        assert m_status[0] == "conflict_pending"

        # 4. Compiled fence edit in Vault -> stages pending_review & restores compiled fence in Vault
        # Reset baseline first via push
        sync_obsidian_mirror(conn, vault_path=str(vault), direction="push", wiki_root=wiki_root)
        tampered_compiled = vault_file.read_text(encoding="utf-8").replace(
            "## ① 教材原页精要",
            "## ① 教材原页精要\n- Tampered inside compiled fence",
        )
        vault_file.write_text(tampered_compiled, encoding="utf-8")
        stage_res = sync_obsidian_mirror(
            conn, vault_path=str(vault), direction="bidirectional", wiki_root=wiki_root
        )
        assert len(stage_res["staged_revisions"]) == 1
        assert stage_res["staged_revisions"][0]["author_kind"] == "obsidian_import"
        rev_row = conn.execute(
            "SELECT status, author_kind FROM wiki_page_revisions WHERE revision_id = ?",
            (stage_res["staged_revisions"][0]["revision_id"],),
        ).fetchone()
        assert tuple(rev_row) == ("pending_review", "obsidian_import")
        # Vault file compiled fence restored to authoritative Lucern projection
        assert "Tampered inside compiled fence" not in vault_file.read_text(encoding="utf-8")


def test_ecosystem_sync_skips_lucern_fences_zero_echo_flashcards() -> None:
    md_with_lucern_fences = """---
page_key: subjects/u_calc/u_calc.limit_def
---
<!-- lucern:compiled:start sha256="abc123" -->
## ① 教材原页精要
Question inside compiled fence :: Should never become an echo flashcard
### Card inside compiled #card
Should also be skipped
<!-- lucern:compiled:end -->

<!-- lucern:user:start -->
User Q inside fence :: Should also be skipped by echo guard
==Highlighted phrase inside user fence==
<!-- lucern:user:end -->
"""
    cards = parse_obsidian_markdown_cards(md_with_lucern_fences, include_highlights=True)
    assert cards == []


def test_obsidian_endpoints_return_403_for_non_admin_lan_companion_and_disallowed_path(
    mu_isolated_root: Path, tmp_path: Path, monkeypatch
) -> None:
    from deeptutor.api.main import app
    from deeptutor.api.routers import auth as auth_router
    from deeptutor.multi_user import identity as mu_identity
    from deeptutor.services import auth as auth_service

    vault = tmp_path / "AllowedVault"
    vault.mkdir()
    (vault / ".obsidian").mkdir()
    outside_vault = tmp_path / "DisallowedVault"
    outside_vault.mkdir()
    (outside_vault / ".obsidian").mkdir()

    monkeypatch.setenv("DEEPTUTOR_HOME", str(mu_isolated_root))
    monkeypatch.setenv("DEEPTUTOR_LINKED_FOLDER_ROOTS", str(vault))
    monkeypatch.setattr(auth_service, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_router, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth_service, "AUTH_SECRET", "obsidian-sec-test-secret-0123456789")

    admin_rec = mu_identity.save_user(
        "admin_obs", auth_service.hash_password("admin-pass-1234"), role="admin"
    )
    student_rec = mu_identity.save_user(
        "student_obs", auth_service.hash_password("student-pass-1234"), role="user"
    )
    admin_headers = {
        "Authorization": f"Bearer {auth_service.create_token('admin_obs', 'admin', admin_rec['id'])}"
    }
    student_headers = {
        "Authorization": f"Bearer {auth_service.create_token('student_obs', 'user', student_rec['id'])}"
    }

    client = TestClient(app)
    # 1. Non-admin -> 403
    r1 = client.get("/api/wiki/obsidian/status", headers=student_headers)
    assert r1.status_code == 403
    r2 = client.post(
        "/api/wiki/obsidian/sync",
        headers=student_headers,
        json={"vault_path": str(vault), "direction": "push"},
    )
    assert r2.status_code == 403

    # 2. LAN companion device -> 403 even if admin
    monkeypatch.setattr(
        "deeptutor.api.local_origin_guard.get_lan_companion_device",
        lambda: {"device_id": "lan-ipad"},
    )
    r3 = client.get("/api/wiki/obsidian/status", headers=admin_headers)
    assert r3.status_code == 403

    # 3. Admin on local host with disallowed vault path -> 403
    monkeypatch.setattr(
        "deeptutor.api.local_origin_guard.get_lan_companion_device",
        lambda: None,
    )
    r4 = client.post(
        "/api/wiki/obsidian/sync",
        headers=admin_headers,
        json={"vault_path": str(outside_vault), "direction": "push"},
    )
    assert r4.status_code == 403

    # 4. Admin on local host with allowed vault inside DEEPTUTOR_LINKED_FOLDER_ROOTS -> 200
    r5 = client.get(
        "/api/wiki/obsidian/status",
        headers=admin_headers,
        params={"vault_path": str(vault)},
    )
    assert r5.status_code == 200
    assert r5.json()["mirror_subdir"] == "Lucern/Wiki"

    r6 = client.post(
        "/api/wiki/obsidian/sync",
        headers=admin_headers,
        json={"vault_path": str(vault), "direction": "push"},
    )
    assert r6.status_code == 200
    assert Path(r6.json()["vault_path"]).resolve() == vault.resolve()


def test_first_time_sync_without_baseline_never_overwrites_lucern_handwritten_notes(
    tmp_path: Path, monkeypatch
) -> None:
    """C01 regression: first sync with no common baseline preserves handwritten notes on both sides."""
    vault = tmp_path / "VaultNoBaseline"
    vault.mkdir()
    (vault / ".obsidian").mkdir()
    monkeypatch.setenv("DEEPTUTOR_LINKED_FOLDER_ROOTS", str(tmp_path))

    db_path = tmp_path / "chat_history.db"
    wiki_root = tmp_path / "wiki"
    pk = "subjects/u_calc/u_calc.limit_def"
    vault_file = vault / "Lucern" / "Wiki" / "subjects" / "u_calc" / "u_calc.limit_def.md"
    vault_file.parent.mkdir(parents=True, exist_ok=True)

    with open_sqlite(db_path) as conn:
        ensure_wiki_schema(conn)
        _seed_learning_kc(conn, "u_calc.limit_def")
        compile_page_deterministic(conn, pk, wiki_root=wiki_root)
        initial = get_wiki_page_detail(conn, pk, wiki_root=wiki_root)

        # Case 1: Both sides have different handwritten notes and NO common baseline
        edit_user_section(
            conn,
            pk,
            markdown="Lucern original handwritten proof.",
            expected_user_hash=initial["user_section_hash"],
            wiki_root=wiki_root,
        )
        vault_original = "Obsidian independent handwritten derivation."
        vault_file.write_text(vault_original, encoding="utf-8")

        # dry_run detects conflict with zero writes
        dry_res = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            dry_run=True,
            wiki_root=wiki_root,
        )
        assert len(dry_res["conflicts"]) == 1
        assert dry_res["conflicts"][0]["reason"] == "no_baseline_divergence"
        assert dry_res["pulled_user_edits"] == []
        assert dry_res["pushed_files"] == []
        assert not list(vault_file.parent.glob("*.conflict-*.md"))
        assert (
            conn.execute("SELECT COUNT(*) FROM wiki_obsidian_mirror_state").fetchone()[0] == 0
        )

        # Real sync writes conflict snapshot and keeps both originals intact
        res1 = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            wiki_root=wiki_root,
        )
        assert len(res1["conflicts"]) == 1
        assert res1["conflicts"][0]["reason"] == "no_baseline_divergence"
        assert res1["pulled_user_edits"] == []
        assert res1["pushed_files"] == []
        after1 = get_wiki_page_detail(conn, pk, wiki_root=wiki_root)
        assert after1["user_section_md"] == "Lucern original handwritten proof."
        assert vault_file.read_text(encoding="utf-8") == vault_original

        # Second sync within same minute must keep both originals and emit a distinct conflict file
        res2 = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            wiki_root=wiki_root,
        )
        assert len(res2["conflicts"]) == 1
        assert res2["conflicts"][0]["conflict_file_rel"] != res1["conflicts"][0]["conflict_file_rel"]
        assert get_wiki_page_detail(conn, pk, wiki_root=wiki_root)["user_section_md"] == (
            "Lucern original handwritten proof."
        )

        # Case 2: Compiled fence present in vault, user fence missing -> conflict, never placeholder overwrite
        conn.execute("DELETE FROM wiki_obsidian_mirror_state")
        vault_file.write_text(
            '---\npage_key: subjects/u_calc/u_calc.limit_def\n---\n'
            '<!-- lucern:compiled:start sha256="abc" -->\n## Body\n<!-- lucern:compiled:end -->\n',
            encoding="utf-8",
        )
        broken_res = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            wiki_root=wiki_root,
        )
        assert len(broken_res["conflicts"]) == 1
        assert broken_res["conflicts"][0]["reason"] == "missing_user_fence"
        assert broken_res["pulled_user_edits"] == []
        assert get_wiki_page_detail(conn, pk, wiki_root=wiki_root)["user_section_md"] == (
            "Lucern original handwritten proof."
        )

        # Case 3: Vault is empty/placeholder while Lucern has real notes -> preserve Lucern & push
        conn.execute("DELETE FROM wiki_obsidian_mirror_state")
        vault_file.write_text("   \n", encoding="utf-8")
        lucern_wins = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            wiki_root=wiki_root,
        )
        assert lucern_wins["conflicts"] == []
        assert lucern_wins["pulled_user_edits"] == []
        assert "Lucern/Wiki/subjects/u_calc/u_calc.limit_def.md" in lucern_wins["pushed_files"]
        assert get_wiki_page_detail(conn, pk, wiki_root=wiki_root)["user_section_md"] == (
            "Lucern original handwritten proof."
        )
        assert "Lucern original handwritten proof." in vault_file.read_text(encoding="utf-8")

        # Case 4: Both sides have identical notes without baseline -> zero conflict, zero pull
        conn.execute("DELETE FROM wiki_obsidian_mirror_state")
        same_res = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="bidirectional",
            wiki_root=wiki_root,
        )
        assert same_res["conflicts"] == []
        assert same_res["pulled_user_edits"] == []
        assert get_wiki_page_detail(conn, pk, wiki_root=wiki_root)["user_section_md"] == (
            "Lucern original handwritten proof."
        )


def test_first_time_sync_pulls_when_lucern_still_on_default_placeholder(
    tmp_path: Path, monkeypatch
) -> None:
    """When Lucern only holds the untouched placeholder, initial pull safely adopts Vault notes."""
    vault = tmp_path / "VaultOnlyNotes"
    vault.mkdir()
    (vault / ".obsidian").mkdir()
    monkeypatch.setenv("DEEPTUTOR_LINKED_FOLDER_ROOTS", str(tmp_path))

    db_path = tmp_path / "chat_history.db"
    wiki_root = tmp_path / "wiki"
    pk = "subjects/u_calc/u_calc.limit_def"
    vault_file = vault / "Lucern" / "Wiki" / "subjects" / "u_calc" / "u_calc.limit_def.md"
    vault_file.parent.mkdir(parents=True, exist_ok=True)
    vault_file.write_text("Only Obsidian has handwritten notes.", encoding="utf-8")

    with open_sqlite(db_path) as conn:
        ensure_wiki_schema(conn)
        _seed_learning_kc(conn, "u_calc.limit_def")
        compile_page_deterministic(conn, pk, wiki_root=wiki_root)

        res = sync_obsidian_mirror(
            conn,
            vault_path=str(vault),
            direction="pull",
            wiki_root=wiki_root,
        )
        assert res["conflicts"] == []
        assert res["pulled_user_edits"] == [pk]
        detail = get_wiki_page_detail(conn, pk, wiki_root=wiki_root)
        assert detail["user_section_md"] == "Only Obsidian has handwritten notes."
        # Pull recorded common baseline hash
        row = conn.execute(
            "SELECT last_exported_user_hash FROM wiki_obsidian_mirror_state WHERE page_key = ?",
            (pk,),
        ).fetchone()
        assert row is not None and row[0] == detail["user_section_hash"]

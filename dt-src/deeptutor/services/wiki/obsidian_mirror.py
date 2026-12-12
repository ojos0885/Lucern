"""Zero-trust 3-way Obsidian Vault Wiki mirror (<vault>/Lucern/Wiki/).

SECURITY INVARIANT:
This module MUST NEVER import ``append_cognitive_evidence``, ``rebuild_kc_projections``,
``PracticeStore``, or any ``LearningStore`` write methods. Inbound YAML frontmatter
from Obsidian is treated as untrusted: only ``aliases`` and ``tags`` are admitted,
while any ``mastery*`` / ``fsrs*`` / ``verified*`` / ``*_readonly`` ledger keys are
hard-dropped and logged.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any
import uuid

from deeptutor.capabilities.obsidian.vault import _WIKILINK_RE, _safe_join, split_frontmatter
from deeptutor.services.cognition.identity import scope_keys
from deeptutor.services.practice.ecosystem_sync import (
    _atomic_write_text,
    _render_yaml_frontmatter,
    _validate_vault_dir,
    list_configured_obsidian_vaults,
)
from deeptutor.services.wiki.compiler import (
    DEFAULT_USER_PLACEHOLDER,
    append_wiki_audit_log,
    edit_user_section,
    extract_dual_fences,
    get_wiki_page_detail,
    render_wiki_markdown,
)
from deeptutor.services.wiki.paths import resolve_wiki_file, validate_page_key
from deeptutor.services.wiki.sanitizer import scan_wiki_prompt_injection
from deeptutor.services.wiki.schema import ensure_wiki_schema

ALLOWED_INBOUND_FRONTMATTER_KEYS: frozenset[str] = frozenset({"aliases", "tags"})
VALID_SYNC_DIRECTIONS: frozenset[str] = frozenset({"push", "pull", "bidirectional"})


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _vault_id_for_path(vault_dir: Path) -> str:
    return hashlib.sha256(str(vault_dir.resolve()).encode("utf-8")).hexdigest()[:16]


def _is_empty_or_placeholder_user(text: str | None) -> bool:
    stripped = str(text or "").strip()
    return not stripped or stripped == DEFAULT_USER_PLACEHOLDER.strip()


def _resolve_mirror_root(vault_path: str) -> tuple[Path, Path]:
    vault = _validate_vault_dir(vault_path)
    mirror_root = (vault / "Lucern" / "Wiki").resolve()
    if mirror_root == vault or not mirror_root.is_relative_to(vault):
        raise ValueError("Resolved Obsidian Wiki mirror folder escapes vault boundary.")
    return vault, mirror_root


def _resolve_wiki_root(wiki_root: Path | None) -> Path:
    if wiki_root is not None:
        return Path(wiki_root)
    from deeptutor.services.path_service import get_path_service

    return get_path_service().get_wiki_dir()


def _frontmatter_values_match(expected: Any, actual: Any) -> bool:
    if isinstance(expected, float) or isinstance(actual, float):
        try:
            return abs(float(expected) - float(actual)) < 1e-6
        except (TypeError, ValueError):
            return False
    if isinstance(expected, int) and not isinstance(expected, bool):
        if isinstance(actual, bool):
            return False
        try:
            return int(expected) == int(actual)
        except (TypeError, ValueError):
            return False
    return str(expected or "") == str(actual or "")


_RAW_FM_BLOCK_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
_RAW_FM_TOP_KEY_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*:", re.MULTILINE)


def _duplicate_raw_frontmatter_keys(markdown_text: str) -> set[str]:
    m = _RAW_FM_BLOCK_RE.match(markdown_text or "")
    if not m:
        return set()
    counts: dict[str, int] = {}
    for key_match in _RAW_FM_TOP_KEY_RE.finditer(m.group(1)):
        k = key_match.group(1)
        counts[k] = counts.get(k, 0) + 1
    return {k for k, c in counts.items() if c > 1}


def _filter_inbound_frontmatter(
    raw_fm: dict[str, Any],
    *,
    expected_system_fm: dict[str, Any] | None = None,
    duplicate_raw_keys: set[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Admit ONLY ``aliases`` and ``tags``; allow unchanged Lucern system keys silently,
    and hard-drop forged keys, duplicate-key smuggling, or tampered ``*_readonly`` / system values.
    """
    admitted: dict[str, Any] = {}
    ignored: list[str] = list(duplicate_raw_keys or ())
    system_keys = (
        set(expected_system_fm.keys()) - ALLOWED_INBOUND_FRONTMATTER_KEYS
        if expected_system_fm is not None
        else set()
    )
    for k, v in (raw_fm or {}).items():
        key_str = str(k)
        lowered = key_str.lower()
        if key_str in ALLOWED_INBOUND_FRONTMATTER_KEYS and not lowered.endswith("_readonly"):
            if isinstance(v, list):
                admitted[key_str] = [str(item) for item in v[:32]]
            elif isinstance(v, str) and v.strip():
                admitted[key_str] = [v.strip()]
            continue
        if expected_system_fm is not None and key_str in system_keys:
            if key_str in (duplicate_raw_keys or ()):
                ignored.append(key_str)
                continue
            if key_str == "updated_at":
                if isinstance(v, str) and len(v) <= 64:
                    continue
                ignored.append(key_str)
                continue
            if _frontmatter_values_match(expected_system_fm[key_str], v):
                continue
        ignored.append(key_str)
    return admitted, sorted(set(ignored))


def _page_key_from_vault_rel(rel_posix: str) -> str | None:
    if not rel_posix.lower().endswith(".md"):
        return None
    if ".conflict-" in rel_posix:
        return None
    candidate = rel_posix[:-3]
    try:
        parsed = validate_page_key(candidate)
        if parsed.page_kind == "log":
            return None
        return parsed.page_key
    except ValueError:
        return None


def _build_export_frontmatter(detail: dict[str, Any]) -> dict[str, Any]:
    honest = detail["honest_mastery"]
    return {
        "schema_version": 1,
        "page_key": detail["page_key"],
        "title": detail["title"],
        "subject_id": detail["subject_id"],
        "atlas_kc_id": detail["atlas_kc_id"],
        "compiled_rev": detail["compiled_rev"],
        "updated_at": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        "mastery_tier_readonly": honest["epistemic_tier"],
        "m_live_readonly": honest["m_live"],
        "retrievability_readonly": honest["retrievability"],
        "verified_attempts_readonly": honest["verified_attempts"],
        "lint_status": detail["lint_status"],
        "aliases": detail.get("aliases") or [],
        "tags": detail.get("tags") or [],
    }


def get_obsidian_mirror_status(
    conn: sqlite3.Connection,
    *,
    vault_path: str | None = None,
    user_id: str | None = None,
    workspace_id: str | None = None,
) -> dict[str, Any]:
    """Return configured Obsidian vaults and current 3-way mirror state."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    configured = list_configured_obsidian_vaults()
    resolved_vault = ""
    vault_id_filter: str | None = None
    if vault_path and vault_path.strip():
        vault_dir, _ = _resolve_mirror_root(vault_path)
        resolved_vault = str(vault_dir)
        vault_id_filter = _vault_id_for_path(vault_dir)

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        if vault_id_filter:
            rows = [
                dict(r)
                for r in conn.execute(
                    """SELECT * FROM wiki_obsidian_mirror_state
                       WHERE user_id = ? AND workspace_id = ? AND vault_id = ?
                       ORDER BY last_synced_at DESC""",
                    (uid, ws, vault_id_filter),
                ).fetchall()
            ]
        else:
            rows = [
                dict(r)
                for r in conn.execute(
                    """SELECT * FROM wiki_obsidian_mirror_state
                       WHERE user_id = ? AND workspace_id = ?
                       ORDER BY last_synced_at DESC""",
                    (uid, ws),
                ).fetchall()
            ]
        conflicts = [r for r in rows if r.get("conflict_status") == "conflict_pending"]
        last_synced = max((float(r.get("last_synced_at") or 0.0) for r in rows), default=0.0)
        return {
            "configured_vaults": configured,
            "vault_path": resolved_vault,
            "mirror_subdir": "Lucern/Wiki",
            "tracked_pages": len(rows),
            "pending_conflicts": len(conflicts),
            "last_synced_at": last_synced,
            "states": rows,
        }
    finally:
        conn.row_factory = prev_rf


def sync_obsidian_mirror(
    conn: sqlite3.Connection,
    *,
    vault_path: str,
    direction: str = "bidirectional",
    dry_run: bool = False,
    user_id: str | None = None,
    workspace_id: str | None = None,
    wiki_root: Path | None = None,
) -> dict[str, Any]:
    """Perform 3-way hash-verified sync between Lucern Wiki and ``<vault>/Lucern/Wiki/``."""
    ensure_wiki_schema(conn)
    uid, ws = scope_keys(user_id, workspace_id)
    clean_dir = str(direction or "bidirectional").strip().lower()
    if clean_dir not in VALID_SYNC_DIRECTIONS:
        raise ValueError(f"Unsupported obsidian sync direction: {direction!r}")

    vault_dir, mirror_root = _resolve_mirror_root(vault_path)
    if not dry_run:
        mirror_root.mkdir(parents=True, exist_ok=True)
    vault_id = _vault_id_for_path(vault_dir)
    wroot = _resolve_wiki_root(wiki_root)

    pushed_files: list[str] = []
    pulled_user_edits: list[str] = []
    staged_revisions: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    ignored_frontmatter_keys: list[str] = []

    prev_rf = conn.row_factory
    conn.row_factory = sqlite3.Row
    try:
        # Load existing mirror state
        mirror_states = {
            str(r["page_key"]): dict(r)
            for r in conn.execute(
                """SELECT * FROM wiki_obsidian_mirror_state
                   WHERE user_id = ? AND workspace_id = ? AND vault_id = ?""",
                (uid, ws, vault_id),
            ).fetchall()
        }

        # Load Lucern Wiki pages (excluding log)
        lucern_pages = {
            str(r["page_key"]): dict(r)
            for r in conn.execute(
                """SELECT * FROM wiki_pages
                   WHERE user_id = ? AND workspace_id = ? AND page_kind != 'log'""",
                (uid, ws),
            ).fetchall()
        }

        # Discover vault files inside <vault>/Lucern/Wiki/
        vault_files: dict[str, Path] = {}
        if mirror_root.is_dir():
            for md_file in sorted(mirror_root.rglob("*.md")):
                resolved_md = md_file.resolve()
                if resolved_md.is_symlink() or not resolved_md.is_relative_to(mirror_root):
                    continue
                rel_posix = resolved_md.relative_to(mirror_root).as_posix()
                pk = _page_key_from_vault_rel(rel_posix)
                if pk:
                    vault_files[pk] = resolved_md

        all_keys = sorted(set(lucern_pages) | set(vault_files))
        now = time.time()

        for pk in all_keys:
            parsed = validate_page_key(pk)
            vault_target = _safe_join(mirror_root, parsed.rel_path)
            if vault_target.is_symlink() or not vault_target.is_relative_to(mirror_root):
                continue

            state = mirror_states.get(pk)
            base_fence_hash = str(state["last_exported_fence_hash"]) if state else ""
            base_user_hash = str(state["last_exported_user_hash"]) if state else ""

            detail = (
                get_wiki_page_detail(conn, pk, user_id=uid, workspace_id=ws, wiki_root=wroot)
                if pk in lucern_pages
                else None
            )
            lucern_fence_hash = str(detail["compiled_hash"]) if detail else ""
            lucern_user_hash = str(detail["user_section_hash"]) if detail else ""

            vault_text = (
                vault_target.read_text(encoding="utf-8", errors="replace")
                if vault_target.is_file()
                else None
            )

            # Inbound processing when pull/bidirectional and vault file exists
            page_dropped_keys: list[str] = []
            if vault_text is not None and clean_dir in {"pull", "bidirectional"}:
                raw_fm, body_no_fm = split_frontmatter(vault_text)
                dup_keys = _duplicate_raw_frontmatter_keys(vault_text)
                expected_sys_fm = _build_export_frontmatter(detail) if detail is not None else None
                admitted_fm, dropped_keys = _filter_inbound_frontmatter(
                    raw_fm,
                    expected_system_fm=expected_sys_fm,
                    duplicate_raw_keys=dup_keys,
                )
                page_dropped_keys = dropped_keys
                if dropped_keys:
                    ignored_frontmatter_keys.extend(dropped_keys)
                    if not dry_run:
                        append_wiki_audit_log(
                            wroot,
                            f"`obsidian_firewall` **{pk}** ignored_frontmatter_keys={dropped_keys}",
                        )

                v_compiled, v_user = extract_dual_fences(body_no_fm)
                missing_user_fence = v_compiled is not None and v_user is None
                if v_user is None and v_compiled is None:
                    # Plain vault file without markers: treat entire body as user edit
                    v_user = body_no_fm.strip("\r\n")
                    v_compiled = detail["compiled_md"] if detail else ""

                v_compiled_str = v_compiled if v_compiled is not None else ""
                v_user_str = v_user if v_user is not None else DEFAULT_USER_PLACEHOLDER
                v_fence_hash = _sha256_hex(v_compiled_str)
                v_user_hash = _sha256_hex(v_user_str)

                # Update whitelisted aliases/tags only if changed
                if detail is not None and admitted_fm and not dry_run:
                    cur_aliases = detail.get("aliases", [])
                    cur_tags = detail.get("tags", [])
                    new_aliases = admitted_fm.get("aliases", cur_aliases)
                    new_tags = admitted_fm.get("tags", cur_tags)
                    if new_aliases != cur_aliases or new_tags != cur_tags:
                        conn.execute(
                            """UPDATE wiki_pages SET aliases_json = ?, tags_json = ?, updated_at = ?
                               WHERE user_id = ? AND workspace_id = ? AND page_key = ?""",
                            (
                                json.dumps(new_aliases, ensure_ascii=False),
                                json.dumps(new_tags, ensure_ascii=False),
                                now,
                                uid,
                                ws,
                                pk,
                            ),
                        )
                        detail["aliases"] = new_aliases
                        detail["tags"] = new_tags

                # Check if Vault edited inside compiled fence
                if detail is not None and v_compiled is not None and v_fence_hash != lucern_fence_hash and (
                    not base_fence_hash or v_fence_hash != base_fence_hash
                ):
                    rev_id = f"wrev_{uuid.uuid4().hex[:16]}"
                    staged_revisions.append(
                        {"revision_id": rev_id, "page_key": pk, "author_kind": "obsidian_import"}
                    )
                    if not dry_run:
                        san_compiled = scan_wiki_prompt_injection(v_compiled_str, workspace_id=ws)
                        conn.execute(
                            """INSERT INTO wiki_page_revisions (
                                   revision_id, user_id, workspace_id, page_key, base_compiled_rev,
                                   author_kind, status, compiled_md, user_section_md, diff_summary,
                                   model_id, safety_checked, created_at, decided_at
                               ) VALUES (?, ?, ?, ?, ?, 'obsidian_import', 'pending_review', ?, ?, ?, '', ?, ?, NULL)""",
                            (
                                rev_id,
                                uid,
                                ws,
                                pk,
                                detail["compiled_rev"],
                                san_compiled.clean_text,
                                detail["user_section_md"],
                                "Obsidian edit inside compiled fence (staged for review)",
                                0 if san_compiled.injection_detected else 1,
                                now,
                            ),
                        )
                        append_wiki_audit_log(
                            wroot,
                            f"`obsidian_compiled_edit` **{pk}** staged pending_review={rev_id}",
                        )

                # 3-Way User Fence Merge (C01: never silently overwrite handwritten notes without common baseline)
                lucern_has_real_user = detail is not None and not _is_empty_or_placeholder_user(
                    detail.get("user_section_md")
                )
                vault_has_real_user = not missing_user_fence and not _is_empty_or_placeholder_user(
                    v_user_str
                )
                if not base_user_hash:
                    if detail is None:
                        vault_user_changed = True
                        lucern_user_changed = False
                        conflict_reason = ""
                    elif missing_user_fence and lucern_has_real_user:
                        vault_user_changed = True
                        lucern_user_changed = True
                        conflict_reason = "missing_user_fence"
                    elif v_user_hash == lucern_user_hash:
                        vault_user_changed = False
                        lucern_user_changed = False
                        conflict_reason = ""
                    elif lucern_has_real_user and vault_has_real_user:
                        vault_user_changed = True
                        lucern_user_changed = True
                        conflict_reason = "no_baseline_divergence"
                    elif vault_has_real_user and not lucern_has_real_user:
                        vault_user_changed = True
                        lucern_user_changed = False
                        conflict_reason = ""
                    else:
                        # Only Lucern has handwritten notes (vault is empty/placeholder): preserve Lucern
                        vault_user_changed = False
                        lucern_user_changed = lucern_has_real_user
                        conflict_reason = ""
                else:
                    vault_user_changed = v_user_hash != base_user_hash
                    lucern_user_changed = lucern_user_hash != base_user_hash
                    if missing_user_fence and lucern_has_real_user:
                        vault_user_changed = True
                        lucern_user_changed = True
                        conflict_reason = "missing_user_fence"
                    else:
                        conflict_reason = "dual_user_edit"

                if (
                    vault_user_changed
                    and lucern_user_changed
                    and detail is not None
                    and (missing_user_fence or v_user_hash != lucern_user_hash)
                ):
                    # Dual-side / no-baseline conflict -> write unique .conflict-*.md in <vault>/Lucern/Wiki/
                    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d-%H%M")
                    conflict_rel = parsed.rel_path[:-3] + f".conflict-{stamp}-{uuid.uuid4().hex[:6]}.md"
                    conflict_path = _safe_join(mirror_root, conflict_rel)
                    conflicts.append(
                        {
                            "page_key": pk,
                            "conflict_file_rel": conflict_rel,
                            "reason": conflict_reason or "dual_user_edit",
                        }
                    )
                    if not dry_run:
                        vault_snapshot_md = (
                            body_no_fm.strip("\r\n") if missing_user_fence else v_user_str
                        )
                        conflict_md = (
                            f"# Conflict for {pk} ({stamp})\n\n"
                            "## Obsidian Vault Version\n\n"
                            f"{vault_snapshot_md}\n\n"
                            "## Lucern Version\n\n"
                            f"{detail['user_section_md']}\n"
                        )
                        _atomic_write_text(conflict_path, conflict_md)
                        conn.execute(
                            """INSERT INTO wiki_obsidian_mirror_state (
                                   user_id, workspace_id, vault_id, page_key, rel_vault_path,
                                   last_exported_rev, last_exported_fence_hash, last_exported_user_hash,
                                   last_vault_mtime_ns, conflict_status, conflict_file_rel, last_synced_at
                               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'conflict_pending', ?, ?)
                               ON CONFLICT(user_id, workspace_id, vault_id, page_key) DO UPDATE SET
                                   conflict_status = 'conflict_pending',
                                   conflict_file_rel = excluded.conflict_file_rel,
                                   last_synced_at = excluded.last_synced_at""",
                            (
                                uid,
                                ws,
                                vault_id,
                                pk,
                                parsed.rel_path,
                                detail["compiled_rev"],
                                base_fence_hash,
                                base_user_hash,
                                int(vault_target.stat().st_mtime_ns) if vault_target.is_file() else 0,
                                conflict_rel,
                                now,
                            ),
                        )
                        append_wiki_audit_log(
                            wroot,
                            f"`obsidian_conflict` **{pk}** reason={conflict_reason or 'dual_user_edit'} file={conflict_rel}",
                        )
                    continue

                if vault_user_changed and (detail is None or not lucern_user_changed):
                    san_user = scan_wiki_prompt_injection(v_user_str, workspace_id=ws)
                    pulled_user_edits.append(pk)
                    if not dry_run:
                        if detail is None:
                            detail = get_wiki_page_detail(
                                conn, pk, user_id=uid, workspace_id=ws, wiki_root=wroot
                            )
                        detail = edit_user_section(
                            conn,
                            pk,
                            markdown=san_user.clean_text,
                            expected_user_hash=detail["user_section_hash"],
                            user_id=uid,
                            workspace_id=ws,
                            wiki_root=wroot,
                        )
                        lucern_fence_hash = detail["compiled_hash"]
                        lucern_user_hash = detail["user_section_hash"]
                        if clean_dir == "pull":
                            mtime_ns = int(vault_target.stat().st_mtime_ns) if vault_target.is_file() else 0
                            conn.execute(
                                """INSERT INTO wiki_obsidian_mirror_state (
                                       user_id, workspace_id, vault_id, page_key, rel_vault_path,
                                       last_exported_rev, last_exported_fence_hash, last_exported_user_hash,
                                       last_vault_mtime_ns, conflict_status, conflict_file_rel, last_synced_at
                                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'clean', '', ?)
                                   ON CONFLICT(user_id, workspace_id, vault_id, page_key) DO UPDATE SET
                                       last_exported_rev = excluded.last_exported_rev,
                                       last_exported_fence_hash = excluded.last_exported_fence_hash,
                                       last_exported_user_hash = excluded.last_exported_user_hash,
                                       last_vault_mtime_ns = excluded.last_vault_mtime_ns,
                                       conflict_status = 'clean',
                                       conflict_file_rel = '',
                                       last_synced_at = excluded.last_synced_at""",
                                (
                                    uid,
                                    ws,
                                    vault_id,
                                    pk,
                                    parsed.rel_path,
                                    detail["compiled_rev"],
                                    detail["compiled_hash"],
                                    detail["user_section_hash"],
                                    mtime_ns,
                                    now,
                                ),
                            )

            # Outbound push (push or bidirectional): write/restore authoritative frontmatter + compiled fence
            if detail is not None and clean_dir in {"push", "bidirectional"}:
                needs_push = (
                    vault_text is None
                    or clean_dir == "push"
                    or pk in pulled_user_edits
                    or lucern_fence_hash != base_fence_hash
                    or lucern_user_hash != base_user_hash
                    or bool(page_dropped_keys)
                )
                # Ensure any forged frontmatter or tampered compiled fence in vault gets overwritten back cleanly
                if not needs_push and vault_text is not None:
                    v_comp_chk, _ = extract_dual_fences(vault_text)
                    if v_comp_chk is None or _sha256_hex(v_comp_chk) != lucern_fence_hash:
                        needs_push = True

                if needs_push:
                    fm = _build_export_frontmatter(detail)
                    out_md = render_wiki_markdown(
                        frontmatter=fm,
                        compiled_md=detail["compiled_md"],
                        compiled_hash=detail["compiled_hash"],
                        user_section_md=detail["user_section_md"],
                    )
                    rel_vault = f"Lucern/Wiki/{parsed.rel_path}"
                    pushed_files.append(rel_vault)
                    if not dry_run:
                        _atomic_write_text(vault_target, out_md)
                        mtime_ns = int(vault_target.stat().st_mtime_ns)
                        conn.execute(
                            """INSERT INTO wiki_obsidian_mirror_state (
                                   user_id, workspace_id, vault_id, page_key, rel_vault_path,
                                   last_exported_rev, last_exported_fence_hash, last_exported_user_hash,
                                   last_vault_mtime_ns, conflict_status, conflict_file_rel, last_synced_at
                               ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'clean', '', ?)
                               ON CONFLICT(user_id, workspace_id, vault_id, page_key) DO UPDATE SET
                                   last_exported_rev = excluded.last_exported_rev,
                                   last_exported_fence_hash = excluded.last_exported_fence_hash,
                                   last_exported_user_hash = excluded.last_exported_user_hash,
                                   last_vault_mtime_ns = excluded.last_vault_mtime_ns,
                                   conflict_status = 'clean',
                                   conflict_file_rel = '',
                                   last_synced_at = excluded.last_synced_at""",
                            (
                                uid,
                                ws,
                                vault_id,
                                pk,
                                parsed.rel_path,
                                detail["compiled_rev"],
                                detail["compiled_hash"],
                                detail["user_section_hash"],
                                mtime_ns,
                                now,
                            ),
                        )

        if not dry_run:
            # Ensure wiki_root disk files exist in sync if pulled
            for pk in pulled_user_edits:
                resolve_wiki_file(wroot, pk)

        return {
            "vault_path": str(vault_dir),
            "mirror_root": str(mirror_root),
            "direction": clean_dir,
            "dry_run": bool(dry_run),
            "pushed_files": pushed_files,
            "pulled_user_edits": pulled_user_edits,
            "staged_revisions": staged_revisions,
            "conflicts": conflicts,
            "ignored_frontmatter_keys": sorted(set(ignored_frontmatter_keys)),
        }
    finally:
        conn.row_factory = prev_rf


__all__ = [
    "ALLOWED_INBOUND_FRONTMATTER_KEYS",
    "VALID_SYNC_DIRECTIONS",
    "get_obsidian_mirror_status",
    "sync_obsidian_mirror",
]

"""User-scoped drafts produced by create mode's ``propose_creation`` tool.

Modelled closely on :mod:`deeptutor.services.partners.drafts`: a draft is
deliberately separate from the real Skill/Persona it may become. Only the
authenticated user's explicit Approve, through the ``/api/creations`` router,
writes anything through ``SkillService``/``PersonaService``.
"""

from __future__ import annotations

from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import threading
from typing import Any
from uuid import uuid4
from weakref import WeakValueDictionary

from deeptutor.multi_user.context import get_current_user
from deeptutor.multi_user.paths import get_current_path_service
from deeptutor.services.file_io import atomic_write_json
from deeptutor.utils.file_lock import exclusive_lock

_SAFE_ID = re.compile(r"^[a-f0-9]{32}$")
_LOCKS: WeakValueDictionary[Path, threading.RLock] = WeakValueDictionary()
_LOCKS_GUARD = threading.Lock()
_HELD = threading.local()
_BEFORE_PUBLISH = ContextVar("creation_before_publish", default=None)


def _lock_for(path: Path) -> threading.RLock:
    resolved = path.resolve()
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(resolved, threading.RLock())


@contextmanager
def object_locks(*paths: Path):
    """Lock both names in sorted order. Publishing re-enters the service lock."""
    held = getattr(_HELD, "paths", None)
    if held is None:
        held = _HELD.paths = set()
    with ExitStack() as stack:
        for path in sorted({p.parent.resolve() / p.name for p in paths}):
            if path in held:
                continue
            stack.enter_context(_lock_for(path))
            lock_dir = path.parent / ".locks"
            lock_dir.mkdir(parents=True, exist_ok=True)
            stack.enter_context(exclusive_lock(lock_dir / (path.name + ".lock")))
            held.add(path)
            stack.callback(held.remove, path)
        yield


def record_staged_publication(primary: Path) -> None:
    """Capture the exact staged file, before its same-volume rename."""
    callback = _BEFORE_PUBLISH.get()
    if callback is not None:
        callback(primary)


def replace_object_body(old_dir: Path, new_dir: Path, filename: str, body: str) -> None:
    """Stage outside the moving directory. A failed swap leaves the old file intact."""
    if not isinstance(body, str) or "\x00" in body:
        raise ValueError("Invalid document content")
    if old_dir.is_symlink() or new_dir.is_symlink():
        raise ValueError("Cannot update a linked directory")
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=old_dir.parent,
            mode="w",
            encoding="utf-8",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        record_staged_publication(temporary)
        if old_dir != new_dir:
            old_dir.rename(new_dir)
        try:
            os.replace(temporary, new_dir / filename)
        except BaseException:
            if old_dir != new_dir:
                new_dir.rename(old_dir)
            raise
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


@dataclass(slots=True)
class CreationDraft:
    draft_id: str
    owner_id: str
    kind: str
    session_id: str
    name: str
    description: str
    content: str
    tags: list[str] = field(default_factory=list)
    references: list[dict[str, str]] = field(default_factory=list)
    status: str = "pending"  # "pending" | "created"
    created_name: str = ""
    replaced: bool = False
    created_at: str = ""
    approved_at: str = ""
    version: int = 1
    publication: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """What the draft card renders: references projected to path + size."""
        data = asdict(self)
        data.pop("publication", None)
        data["references"] = [
            {"path": ref.get("path", ""), "size": len(str(ref.get("content", "")).encode("utf-8"))}
            for ref in self.references
        ]
        return data


class CreationDraftStore:
    """Small atomic JSON store rooted in the current human user's workspace."""

    @property
    def root(self) -> Path:
        path = get_current_path_service().get_user_root() / "creation_drafts"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def create(
        self,
        *,
        kind: str,
        session_id: str,
        name: str,
        description: str,
        content: str,
        tags: list[str] | None = None,
        references: list[dict[str, str]] | None = None,
    ) -> CreationDraft:
        draft = CreationDraft(
            draft_id=uuid4().hex,
            owner_id=get_current_user().id,
            kind=str(kind or ""),
            session_id=str(session_id or ""),
            name=str(name or ""),
            description=str(description or ""),
            content=str(content or ""),
            tags=list(tags or []),
            references=list(references or []),
            created_at=datetime.now(UTC).isoformat(),
        )
        if not draft.kind or not draft.name:
            raise ValueError("A creation draft needs a kind and a name.")
        self.save(draft)
        return draft

    def get(self, draft_id: str) -> CreationDraft | None:
        path = self._path(draft_id)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            draft = CreationDraft(**payload)
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return None
        if (
            draft.owner_id != get_current_user().id
            or draft.draft_id != path.stem
            or not isinstance(draft.publication, dict)
        ):
            return None
        return draft

    def save(self, draft: CreationDraft) -> None:
        if draft.owner_id != get_current_user().id:
            raise PermissionError("Creation draft belongs to another user.")
        path = self._path(draft.draft_id)
        with object_locks(path):
            atomic_write_json(path, asdict(draft))

    def approval_lock(self, draft_id: str):
        return object_locks(self._path(draft_id))

    @staticmethod
    def target(draft: CreationDraft) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", draft.name):
            raise ValueError("Invalid publication name")
        if draft.kind == "skill":
            from deeptutor.services.skill import get_skill_service

            return get_skill_service().root / draft.name / "SKILL.md"
        if draft.kind != "persona":
            raise ValueError("Unknown publication type")
        from deeptutor.services.persona import get_persona_service

        return get_persona_service().root / draft.name / "PERSONA.md"

    @staticmethod
    def _intent(draft: CreationDraft) -> str:
        fields = [
            draft.owner_id,
            draft.draft_id,
            draft.session_id,
            draft.kind,
            draft.name,
            draft.description,
            draft.content,
            draft.tags,
            draft.references,
        ]
        return hashlib.sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()

    @staticmethod
    def _fingerprint(primary: Path, draft: CreationDraft) -> str:
        # An identical copy made by another draft is not this publication.
        # Same-volume renames preserve the file identity of the staged body.
        if primary.is_symlink() or primary.parent.is_symlink():
            raise ValueError("Invalid publication target")
        stat = primary.stat()
        digest = hashlib.sha256(f"{stat.st_dev}:{stat.st_ino}:{stat.st_mtime_ns}".encode())
        for relative in ["", *sorted(ref["path"] for ref in draft.references)]:
            path = primary if not relative else primary.parent / relative
            if path.is_symlink() or not path.resolve().is_relative_to(primary.parent.resolve()):
                raise ValueError("Invalid publication reference")
            with path.open("rb") as stream:
                digest.update(hashlib.file_digest(stream, "sha256").digest())
        return digest.hexdigest()

    def owns_target(self, draft: CreationDraft) -> bool:
        record = draft.publication
        if (
            not isinstance(record, dict)
            or record.get("draft_id") != draft.draft_id
            or record.get("digest") != self._intent(draft)
            or not record.get("target")
        ):
            return False
        try:
            return record.get("target") == self._fingerprint(self.target(draft), draft)
        except (OSError, ValueError):
            return False

    @contextmanager
    def preparing(self, draft: CreationDraft, *, replace: bool):
        draft.publication = {
            "draft_id": draft.draft_id,
            "digest": self._intent(draft),
            "replace": replace,
        }
        self.save(draft)

        def staged(primary: Path) -> None:
            draft.publication["target"] = self._fingerprint(primary, draft)
            self.save(draft)

        token = _BEFORE_PUBLISH.set(staged)
        try:
            yield
        finally:
            _BEFORE_PUBLISH.reset(token)

    def mark_created(
        self, draft: CreationDraft, *, created_name: str, replaced: bool
    ) -> CreationDraft:
        draft.status = "created"
        draft.created_name = created_name
        draft.replaced = replaced
        draft.approved_at = datetime.now(UTC).isoformat()
        self.save(draft)
        return draft

    def created_by_session(self, session_id: str, kind: str, name: str) -> bool:
        """Did THIS session already create ``name`` as this ``kind``?

        That earlier creation is what turns a second ``propose_creation`` (or
        a second Approve) with the same name into an update instead of a
        name-collision conflict.
        """
        slug = str(name or "").strip().lower()
        session_id = str(session_id or "")
        if not session_id:
            return False
        legacy_match = False
        has_receipt = False
        for draft in self._iter_drafts():
            if draft.kind != kind or (draft.created_name or draft.name).strip().lower() != slug:
                continue
            same_session = draft.status == "created" and draft.session_id == session_id
            if draft.publication.get("target"):
                has_receipt = True
                if self.owns_target(draft):
                    return same_session
            elif same_session:
                legacy_match = True
        # Legacy confirmation records cannot authorize overwriting a newer,
        # fingerprinted publication (including one awaiting confirmation).
        return legacy_match and not has_receipt

    def latest_for_session(self, session_id: str, kind: str) -> CreationDraft | None:
        session_id = str(session_id or "")
        matches = [
            draft
            for draft in self._iter_drafts()
            if draft.kind == kind and draft.session_id == session_id
        ]
        if not matches:
            return None
        return max(matches, key=lambda draft: draft.created_at)

    def _iter_drafts(self) -> list[CreationDraft]:
        if not self.root.exists():
            return []
        owner = get_current_user().id
        drafts: list[CreationDraft] = []
        for path in sorted(self.root.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
                draft = CreationDraft(**payload)
            except (OSError, TypeError, ValueError, json.JSONDecodeError):
                continue
            if (
                draft.owner_id != owner
                or draft.draft_id != path.stem
                or not isinstance(draft.publication, dict)
            ):
                continue
            drafts.append(draft)
        return drafts

    def _path(self, draft_id: str) -> Path:
        normalized = str(draft_id or "").strip().lower()
        if not _SAFE_ID.fullmatch(normalized):
            raise ValueError("Invalid creation draft id.")
        return self.root / f"{normalized}.json"


__all__ = ["CreationDraft", "CreationDraftStore"]

"""
Progress Tracker - Tracks knowledge base initialization progress
"""

import asyncio
from collections.abc import Callable
from contextlib import contextmanager
from datetime import datetime
from enum import Enum
import json
import logging
import math
import os
from pathlib import Path
import sys
import time
from typing import Any

from deeptutor.services.file_io import atomic_write_json

# Use unified logging system

_logger = logging.getLogger(__name__)


def _logger_instance():
    return _logger


@contextmanager
def _progress_write_lock(kb_dir: Path):
    """Serialize ownership checks and both snapshots across tracker instances.

    The indexing lease does not cover a task's initial/terminal progress or
    callbacks from a settled worker. This short-lived file lock protects only
    the existing progress record; the task and indexing journal stay authoritative.
    """
    with (kb_dir / ".progress.lock").open("a+b") as handle:
        handle.seek(0)
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            # A competing Windows handle cannot read a byte locked by this
            # writer. Initialize only after the range lock is held; byte-range
            # locks are valid even when the file is initially empty.
            if os.fstat(handle.fileno()).st_size == 0:
                handle.write(b"\0")
                handle.flush()
            yield
        finally:
            handle.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def render_message_template(template: str, params: dict[str, object]) -> str:
    """Fill an i18next-style ``{{name}}`` template with *params*.

    Progress lines are shown verbatim in the web log box, so they have to be
    translatable — but the backend has no viewer language (indexing runs as a
    detached task, and the language of record lives in the browser). So the
    wire carries the English template plus its values and the frontend renders
    it with ``t()``; this produces the English fallback for every other
    consumer, from the same single string.
    """
    text = template
    for name, value in params.items():
        text = text.replace("{{" + name + "}}", str(value))
    return text


class ProgressStage(Enum):
    """Initialization stage"""

    INITIALIZING = "initializing"  # Initializing
    PROCESSING_DOCUMENTS = "processing_documents"  # Processing documents
    PROCESSING_FILE = "processing_file"  # Processing single file
    COMPLETED = "completed"  # Completed
    ERROR = "error"  # Error


def visible_progress(progress: dict, kb_dir: Path) -> dict:
    """Return the visible progress dict for a KB."""
    return progress


class ProgressTracker:
    """Progress tracker"""

    def __init__(self, kb_name: str, base_dir: Path):
        self.kb_name = kb_name
        self.base_dir = base_dir
        from deeptutor.knowledge.lifecycle import generation

        self.kb_dir = base_dir / kb_name
        self._generation = generation(self.kb_dir)
        self._initial = not self._generation and not self.kb_dir.exists()
        self.progress_file = self.kb_dir / ".progress.json"
        self._callbacks: list = []  # Support multiple callbacks
        self._task_id: str | None = None
        self._previous_progress_owner: str | None = None
        # D1: the four import phases (parsing → chunking → embedding →
        # publishing) are reported by the RAG pipeline. The tracker owns the
        # clock so every consumer sees one authoritative duration per phase
        # instead of each computing it from a different event.
        self._phase: str | None = None
        self._phase_started_at: float | None = None
        self._phase_started_monotonic: float | None = None
        self._phase_restored_elapsed = 0.0
        self._phase_seconds: dict[str, float] = {}
        self._parser_activity: dict | None = None
        # Counters belong to a phase, not to the whole import. A new phase is
        # indeterminate until its own measurable counters arrive.
        self._last_current = 0
        self._last_total = 0

    @property
    def task_id(self) -> str | None:
        return self._task_id

    @task_id.setter
    def task_id(self, value: str | None) -> None:
        """Bind clocks to an exact task; legacy post-construction assignment is safe."""
        if value == self._task_id:
            return
        self._task_id = value
        self._previous_progress_owner = self._read_progress_owner()
        self._phase = None
        self._phase_started_at = None
        self._phase_started_monotonic = None
        self._phase_restored_elapsed = 0.0
        self._phase_seconds = {}
        self._parser_activity = None
        self._last_current = self._last_total = 0
        if value:
            self._restore_phase_seconds(value)

    def _read_progress_owner(self) -> str | None:
        try:
            payload = json.loads(self.progress_file.read_text(encoding="utf-8"))
            owner = payload.get("task_id") if isinstance(payload, dict) else None
            return owner if isinstance(owner, str) else None
        except (OSError, ValueError):
            return None

    def _owns_progress(self) -> bool:
        if self.task_id is None:
            return True
        return self._read_progress_owner() in {self.task_id, self._previous_progress_owner}

    @staticmethod
    def _valid_seconds(value: object) -> bool:
        return type(value) in (int, float) and math.isfinite(value) and value >= 0

    def _restore_phase_seconds(self, task_id: str) -> None:
        """Restore only observations from this task, never a prior import's time."""
        try:
            persisted = json.loads(self.progress_file.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(persisted, dict) or persisted.get("task_id") != task_id:
            return
        seconds = persisted.get("phase_seconds")
        for name, value in (seconds if isinstance(seconds, dict) else {}).items():
            if name in {"parsing", "chunking", "embedding", "publishing"} and self._valid_seconds(
                value
            ):
                self._phase_seconds[name] = float(value)
        phase = persisted.get("phase")
        elapsed = persisted.get("phase_elapsed_seconds")
        if (
            persisted.get("stage") not in {"completed", "error"}
            and phase in {"parsing", "chunking", "embedding", "publishing"}
            and self._valid_seconds(elapsed)
        ):
            # Do not infer progress or count downtime after the last observed
            # checkpoint. Wall-clock changes cannot alter measured durations.
            self._phase = phase
            self._phase_restored_elapsed = float(elapsed)
            self._phase_started_at = time.time()
            self._phase_started_monotonic = time.monotonic()
            current, total = persisted.get("current"), persisted.get("total")
            if type(current) is int and type(total) is int and 0 <= current <= total:
                self._last_current, self._last_total = current, total

    def _close_phase(self, now: float) -> None:
        if self._phase is None:
            return
        if self._phase_started_monotonic is not None:
            elapsed = self._phase_restored_elapsed + max(0.0, now - self._phase_started_monotonic)
            self._phase_seconds[self._phase] = round(
                self._phase_seconds.get(self._phase, 0.0) + elapsed, 2
            )
        self._phase = None
        self._phase_started_at = None
        self._phase_started_monotonic = None
        self._phase_restored_elapsed = 0.0

    def report_parser_progress(self, activity: dict) -> None:
        """Keep a parser's page counter visibly separate from whole-index readiness."""
        current, total = activity.get("current"), activity.get("total")
        unit = activity.get("unit")
        known_pages = (
            unit == "pages"
            and type(current) is int
            and type(total) is int
            and 0 <= current <= total
            and total > 0
        )
        known_percent = (
            unit == "percent"
            and type(current) is int
            and type(total) is int
            and 0 <= current <= total
            and total > 0
        )
        known = known_pages or known_percent
        step = activity.get("step")
        sub_current = activity.get("sub_current")
        sub_total = activity.get("sub_total")
        has_sub = (
            type(sub_current) is int
            and type(sub_total) is int
            and sub_total > 0
            and 0 <= sub_current <= sub_total
        )
        key = {
            "parser": "Parsing {{file}}; page progress is not available yet",
            "page_evidence": "Preparing page references: {{file}}",
            "visual_assets": "Preparing document images: {{file}}",
            "smart_toc": "Extracting table of contents: {{file}}",
            "smart_toc_offset": "Calibrating printed page offset: {{file}}",
            "document_ready": "Document parsing finished: {{file}}",
        }.get(step, "Parsing {{file}}; page progress is not available yet")
        params: dict[str, Any] = {"file": str(activity.get("file_name") or "")}
        if known_pages:
            key = "Pages processed in {{file}}: {{current}}/{{total}}"
            params.update(current=current, total=total)
        elif step == "smart_toc" and has_sub:
            key = "Extracting table of contents ({{current}}/{{total}}): {{file}}"
            params.update(current=sub_current, total=sub_total)
        self.update(
            ProgressStage.PROCESSING_DOCUMENTS,
            message_key=key,
            message_params=params,
            file_name=params["file"],
            phase="parsing",
            current=current if known else 0,
            total=total if known else 0,
            parser_activity=activity,
        )

    def set_callback(self, callback: Callable[[dict], None]):
        """Set progress callback function (can be called multiple times to add multiple callbacks)"""
        if callback not in self._callbacks:
            self._callbacks.append(callback)

    def remove_callback(self, callback: Callable[[dict], None]):
        """Remove progress callback function"""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def _notify(self, progress: dict):
        """Notify progress update (call all callbacks)"""
        from deeptutor.runtime.mode import is_server

        if is_server():
            try:
                from deeptutor.knowledge.progress_events import broadcast_progress

                try:
                    loop = asyncio.get_running_loop()
                    loop.create_task(broadcast_progress(self.kb_name, progress))
                except RuntimeError:
                    pass
            except (ImportError, Exception):
                pass

        for callback in self._callbacks:
            try:
                callback(progress)
            except Exception as e:
                _logger_instance().debug("Progress callback error: %s", e)

    def _save_progress(self, progress: dict):
        """Save progress to kb_config.json and local .progress.json file"""
        from deeptutor.knowledge.lifecycle import IndexingCancelled, commit_guard

        try:
            with commit_guard(self.kb_dir, self._generation, allow_initial=self._initial):
                if self._initial:
                    self.kb_dir.mkdir(exist_ok=True)
                    self._initial = False
                with _progress_write_lock(self.kb_dir):
                    return self._save_progress_locked(progress)
        except IndexingCancelled:
            return False
        except OSError as exc:
            _logger_instance().warning("Could not lock progress for '%s': %s", self.kb_name, exc)
            return False

    def _save_progress_locked(self, progress: dict):
        # This check and both writes must remain inside one shared lock: an
        # old callback can pass update()'s early check just before a new owner.
        if not self._owns_progress():
            return False
        # Save to kb_config.json (centralized config)
        stored_progress = progress
        try:
            from deeptutor.knowledge.manager import KnowledgeBaseManager

            manager = KnowledgeBaseManager(base_dir=str(self.base_dir))

            # A prepared completion remains processing until its version is published.
            progress = visible_progress(progress, self.kb_dir)
            stage = progress.get("stage", "")
            if stage == "completed":
                status = "ready"
            elif stage == "error":
                status = "error"
            elif stage in [
                "initializing",
                "processing_documents",
                "processing_file",
            ]:
                status = "processing"
            else:
                status = "initializing"

            # Update kb_config.json with status and progress
            manager.update_kb_status(
                name=self.kb_name,
                status=status,
                progress={
                    "stage": progress.get("stage"),
                    "message": progress.get("message"),
                    "percent": progress.get("progress_percent", 0),
                    "current": progress.get("current", 0),
                    "total": progress.get("total", 0),
                    "file_name": progress.get("file_name"),
                    "error": progress.get("error"),
                    "error_code": progress.get("error_code"),
                    "retryable": progress.get("retryable"),
                    "timestamp": progress.get("timestamp"),
                    "task_id": progress.get("task_id"),
                    "indexed_count": progress.get("indexed_count"),
                    "index_changed": progress.get("index_changed"),
                    "index_action": progress.get("index_action"),
                    # Carried alongside the rendered English so a page reload
                    # can still translate the last line it shows.
                    "message_key": progress.get("message_key"),
                    "message_params": progress.get("message_params"),
                    # D1: the live import step and its finished durations. The
                    # KB page renders a four-step strip from these; a reload
                    # reads the same numbers back from kb_config.json.
                    "phase": progress.get("phase"),
                    "phase_started_at": progress.get("phase_started_at"),
                    "phase_seconds": progress.get("phase_seconds"),
                    "phase_elapsed_seconds": progress.get("phase_elapsed_seconds"),
                    "progress_known": progress.get("progress_known"),
                    "progress_scope": progress.get("progress_scope"),
                    "parser_activity": progress.get("parser_activity"),
                },
            )
        except Exception as e:
            _logger_instance().warning("Failed to save progress to kb_config.json: %s", e)

        # Persist the last seen progress snapshot so websocket subscribers and
        # page reloads can recover the live state without relying on in-memory callbacks.
        try:
            atomic_write_json(self.progress_file, stored_progress, create_parent=False)
            self._previous_progress_owner = self.task_id
        except Exception as e:
            _logger_instance().warning(
                "Failed to persist progress snapshot for '%s': %s", self.kb_name, e
            )
            return False
        return True

    def update(
        self,
        stage: ProgressStage,
        message: str = "",
        current: int | None = None,
        total: int | None = None,
        file_name: str = "",
        error: str | None = None,
        error_code: str | None = None,
        retryable: bool | None = None,
        indexed_count: int | None = None,
        index_changed: bool | None = None,
        index_action: str | None = None,
        message_key: str | None = None,
        message_params: dict[str, object] | None = None,
        publication_version: str | None = None,
        phase: str | None = None,
        parser_activity: dict | None = None,
    ):
        """Update progress.

        Pass ``message_key`` (an English ``{{name}}`` template) plus
        ``message_params`` instead of a pre-formatted ``message`` so the web log
        box can translate the line; ``message`` is then rendered from the same
        template for every consumer that has no i18n of its own.

        ``phase`` (D1) names the import step that is running now. Omitting
        ``current``/``total`` keeps the last counters within that phase. A phase
        change resets unknown counters instead of carrying files/pages/batches
        across different units.
        """
        # A delayed callback from a settled worker cannot replace a newer
        # task's durable snapshot or emit a misleading live event.
        if not self._owns_progress():
            return
        now = time.time()
        monotonic_now = time.monotonic()
        if phase is not None and phase != self._phase:
            self._close_phase(monotonic_now)
            self._phase = phase
            self._phase_started_at = now
            self._phase_started_monotonic = monotonic_now
            self._last_current = self._last_total = 0
            self._parser_activity = None
        if current is None:
            current = self._last_current
        if total is None:
            total = self._last_total
        self._last_current = current
        self._last_total = total
        if parser_activity is not None and self._phase == "parsing":
            self._parser_activity = dict(parser_activity)
        if stage in (ProgressStage.COMPLETED, ProgressStage.ERROR):
            # The task is over: stop the clock so the last phase's seconds are
            # final instead of growing while the completed page sits open.
            self._close_phase(monotonic_now)
            self._parser_activity = None
        params = message_params or {}
        if message_key and not message:
            message = render_message_template(message_key, params)
        progress: dict[str, object] = {
            "kb_name": self.kb_name,
            "task_id": self.task_id,
            "stage": stage.value,
            "message": message,
            "current": current,
            "total": total,
            "file_name": file_name,
            "progress_percent": int(current / total * 100) if total > 0 else 0,
            "progress_known": total > 0,
            "progress_scope": "parser_step"
            if self._parser_activity
            else "phase"
            if self._phase
            else "task",
            "timestamp": datetime.now().isoformat(),
        }
        if self._phase is not None:
            progress["phase"] = self._phase
            progress["phase_started_at"] = self._phase_started_at
            progress["phase_elapsed_seconds"] = round(
                self._phase_restored_elapsed
                + max(
                    0.0,
                    monotonic_now
                    - (
                        self._phase_started_monotonic
                        if self._phase_started_monotonic is not None
                        else monotonic_now
                    ),
                ),
                3,
            )
        if self._parser_activity is not None:
            progress["parser_activity"] = self._parser_activity
        if self._phase_seconds:
            progress["phase_seconds"] = {
                name: round(seconds, 1) for name, seconds in self._phase_seconds.items()
            }
        if indexed_count is not None:
            progress["indexed_count"] = indexed_count
        if index_changed is not None:
            progress["index_changed"] = index_changed
        if index_action:
            progress["index_action"] = index_action
        if message_key:
            progress["message_key"] = message_key
            progress["message_params"] = params

        if error:
            progress["error"] = error
            progress["stage"] = ProgressStage.ERROR.value
        if error_code:
            progress["error_code"] = error_code
        if retryable is not None:
            progress["retryable"] = retryable

        if publication_version is not None:
            progress["publication_version"] = publication_version
        persisted_progress = progress
        progress = visible_progress(progress, self.kb_dir)
        message = str(progress["message"])

        # Output to logger (terminal and log file)
        try:
            logger = _logger_instance()
            prefix = f"[{self.task_id}]" if self.task_id else ""

            if total > 0 and progress.get("progress_known") is not False:
                percent = progress["progress_percent"]
                progress_msg = f"{prefix} {message} ({current}/{total}, {percent}%)"
                if file_name:
                    progress_msg += f" - File: {file_name}"
            else:
                progress_msg = f"{prefix} {message}"
                if file_name:
                    progress_msg += f" - File: {file_name}"

            if error:
                logger.error(f"{progress_msg} - Error: {error}")
            else:
                logger.info(progress_msg)
        except Exception:
            # If unified logging fails unexpectedly, use stdlib logger as fallback.
            fallback_logger = logging.getLogger("deeptutor.ProgressTracker")
            prefix = f"[{self.task_id}]" if self.task_id else ""
            fallback_logger.warning(
                "%s [ProgressTracker] %s (%s/%s)",
                prefix,
                message,
                current,
                total if total > 0 else "?",
            )
            if error:
                fallback_logger.error("%s [ProgressTracker] Error: %s", prefix, error)

        if self._save_progress(persisted_progress) is False:
            return

        if self.task_id:
            try:
                from deeptutor.knowledge.progress_events import emit_task_progress

                emit_task_progress(self.task_id, progress)
            except Exception as e:
                _logger_instance().debug("Failed to emit task progress event: %s", e)

        self._notify(progress)

    def verify_terminal(
        self,
        *,
        current: int,
        total: int,
        indexed_count: int,
        index_action: str,
        publication_version: str | None = None,
    ) -> None:
        """Fail publication if either required terminal persistence write was lost."""
        expected = {
            "stage": "completed",
            "task_id": self.task_id,
            "current": current,
            "total": total,
            "indexed_count": indexed_count,
            "index_changed": True,
            "index_action": index_action,
            "progress_percent": 100,
        }
        if publication_version is not None:
            expected["publication_version"] = publication_version
        try:
            with self.progress_file.open(encoding="utf-8") as handle:
                persisted = json.load(handle)
            if not isinstance(persisted, dict) or any(
                persisted.get(key) != value for key, value in expected.items()
            ):
                raise ValueError("Terminal progress does not match this task.")
            from deeptutor.knowledge.manager import KnowledgeBaseManager

            manager = KnowledgeBaseManager(base_dir=str(self.base_dir))
            entry = manager.get_kb_entry(self.kb_name) or {}
            expected_status = "processing" if publication_version else "ready"
            if entry.get("status") != expected_status:
                raise ValueError("Knowledge-base status was not persisted.")
            if publication_version and (entry.get("progress") or {}).get("task_id") != self.task_id:
                raise ValueError("Knowledge-base progress belongs to another task.")
        except Exception as exc:
            raise RuntimeError("Index terminal state was not persisted.") from exc

    def get_progress(self) -> dict | None:
        """Get current progress"""
        if self.progress_file.exists():
            try:
                with open(self.progress_file, encoding="utf-8") as f:
                    return visible_progress(json.load(f), self.kb_dir)
            except Exception as e:
                _logger_instance().debug(f"Failed to read progress file for '{self.kb_name}': {e}")

        try:
            from deeptutor.knowledge.manager import KnowledgeBaseManager

            manager = KnowledgeBaseManager(base_dir=str(self.base_dir))
            status = manager.get_kb_status(self.kb_name)
            if status and status.get("progress"):
                return status.get("progress")
        except Exception as e:
            _logger_instance().debug(
                "Failed to recover progress snapshot from kb_config for '%s': %s",
                self.kb_name,
                e,
            )

        return None

    def clear(self):
        """Clear progress file"""
        if self.progress_file.exists():
            try:
                self.progress_file.unlink()
            except Exception as e:
                _logger_instance().debug(f"Failed to clear progress file for '{self.kb_name}': {e}")

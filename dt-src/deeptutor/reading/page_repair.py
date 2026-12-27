"""Durable, explicitly reviewed page correction jobs, scoped to ReadingStore."""

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import time
from uuid import uuid4

import psutil

from deeptutor.services.file_io import atomic_write_json

from . import page_index
from .models import ReadingError, ReadingUpgradeConflict
from .page_snapshots import PageRepairCancelled, apply_page_text, page_view

WORKING = {"queued", "extracting", "loading_index", "embedding", "writing_index", "verifying_index"}


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_view(view):
    rotation = view.get("rotation", 0)
    crop = view.get("crop", [0, 0, 1, 1])
    if type(rotation) is not int or rotation not in (0, 90, 180, 270):
        raise ReadingError("Rotation must be 0, 90, 180 or 270 degrees.")
    if (
        not isinstance(crop, (list, tuple))
        or len(crop) != 4
        or any(type(v) not in (int, float) for v in crop)
    ):
        raise ReadingError("Invalid page crop")
    left, top, right, bottom = crop
    if not (
        0 <= left < right <= 1
        and 0 <= top < bottom <= 1
        and right - left >= 0.02
        and bottom - top >= 0.02
    ):
        raise ReadingError("The crop must remain inside the original page.")
    return {"rotation": rotation, "crop": list(crop)}


def render_page(store, material_id, locator, view=None):
    from deeptutor.services.pdf_backend import PdfRect, open_pdf
    from deeptutor.services.pdf_backend.coords import unrotated_norm_to_visual_rect

    manifest = store.manifest(material_id)
    if manifest.render_mode != "pdf" or not 1 <= locator <= manifest.unit_count:
        raise ReadingError("A PDF page is required")
    view = validate_view(page_view(store, material_id, locator) if view is None else view)
    with open_pdf(store.render_path(material_id)) as document:
        page = document[locator - 1]
        crop = unrotated_norm_to_visual_rect(PdfRect(*view["crop"]), page.rotation)
        clip = crop.in_page(page.rect)
        scale = min(1.6, 1400 / max(clip.width, clip.height))
        return page.render_png(
            dpi=72 * scale, clip_norm=crop, rotate_override=(page.rotation + view["rotation"]) % 360
        )


class PageRepairService:
    def __init__(self, store):
        self.store = store

    def _dir(self, material):
        return self.store._dir(material) / ".page-tasks"

    def _path(self, material, identity):
        if not re.fullmatch(r"[0-9a-f]{32}", identity):
            raise ReadingError("Invalid page task")
        return self._dir(material) / f"{identity}.json"

    def _read(self, material, identity):
        try:
            row = json.loads(self._path(material, identity).read_bytes())
        except FileNotFoundError as exc:
            raise ReadingError("Page task not found") from exc
        if row.get("material_id") != material:
            raise ReadingError("This task belongs to a different material")
        return row

    def _write(self, material, row):
        atomic_write_json(self._path(material, row["id"]), {**row, "updated_at": time.time()})

    def get(self, material, identity):
        with self.store._locked(material):
            row = self._read(material, identity)
            manifest = self.store.manifest(material)
            committed = manifest if manifest.page_repair_id == identity else None
            if committed is None and row["state"] != "applied":
                committed = next(
                    (m for m in self.store.revisions(material) if m.page_repair_id == identity),
                    None,
                )
            if committed is not None and row["state"] != "applied":
                row.update(state="applied", applied_revision=committed.revision)
                self._write(material, row)
            if row["state"] in WORKING:
                try:
                    alive = psutil.Process(row["pid"]).create_time() == row["process_started_at"]
                except (psutil.Error, KeyError, TypeError):
                    alive = False
                if not alive:
                    row.update(
                        state="interrupted", error="Preparation was interrupted. Resume when ready."
                    )
                    self._write(material, row)
            return {
                k: v
                for k, v in row.items()
                if k not in {"pid", "process_started_at", "fingerprint", "inherit_view"}
            }

    def list(self, material, locator=None):
        self.store.manifest(material)
        paths = sorted(
            self._dir(material).glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True
        )
        rows = []
        for path in paths[:200]:
            if json.loads(path.read_bytes()).get("material_id") != material:
                continue
            row = self.get(material, path.stem)
            if locator is None or row["locator"] == locator:
                rows.append(row)
        return rows[:30]

    def create(
        self,
        material,
        *,
        locator,
        base_revision,
        text=None,
        engine="native",
        view=None,
        source_revision=None,
    ):
        inherit_view = view is None
        if engine not in {"native", "configured", "manual", "restore"}:
            raise ReadingError("Unsupported extraction option")
        if text is not None and (not isinstance(text, str) or len(text) > 64000):
            raise ReadingError("Page text exceeds 64,000 characters")
        if engine == "manual" and text is None:
            raise ReadingError("A reviewed page text is required")
        with self.store._locked(material):
            manifest = self.store.manifest(material)
            if (
                manifest.render_mode != "pdf"
                or type(locator) is not int
                or not 1 <= locator <= manifest.unit_count
            ):
                raise ReadingError("A PDF page is required")
            if manifest.revision != base_revision:
                raise ReadingUpgradeConflict(
                    "The material changed. Reload the page before preparing a correction."
                )
            if engine == "restore":
                if type(source_revision) is not int or not 1 <= source_revision < base_revision:
                    raise ReadingError("Choose an earlier text revision")
                text = self.store.revision_unit_text(material, source_revision, locator)
            plan = {
                "material_id": material,
                "locator": locator,
                "base_revision": base_revision,
                "engine": engine,
                "view": validate_view(
                    page_view(self.store, material, locator) if inherit_view else view
                ),
                "inherit_view": inherit_view,
                "text": text,
                "source_revision": source_revision,
            }
            fingerprint = hashlib.sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest()
            for path in self._dir(material).glob("*.json"):
                if json.loads(path.read_bytes()).get("material_id") != material:
                    continue
                prior = self._read(material, path.stem)
                if prior["fingerprint"] == fingerprint and prior["state"] in WORKING | {
                    "ready",
                    "interrupted",
                }:
                    return self.get(material, prior["id"])
            task = {
                **plan,
                "id": uuid4().hex,
                "state": "queued",
                "created_at": time.time(),
                "source_digest": _digest(self.store.raw_path(material)),
                "fingerprint": fingerprint,
                "before_text": self.store.revision_unit_text(material, base_revision, locator),
                "cancel_requested": False,
                "pid": os.getpid(),
                "process_started_at": psutil.Process().create_time(),
            }
            self._write(material, task)
            return self.get(material, task["id"])

    def _update(self, material, identity, **changes):
        with self.store._locked(material):
            row = self._read(material, identity)
            if row["cancel_requested"] or row["state"] == "cancelled":
                raise PageRepairCancelled("Page repair cancelled")
            row.update(changes)
            self._write(material, row)
            return row

    def cancel(self, material, identity):
        with self.store._locked(material):
            row = self._read(material, identity)
            if (
                self.store.manifest(material).page_repair_id == identity
                or row["state"] == "applied"
            ):
                raise ReadingUpgradeConflict(
                    "This correction is already applied. Restore a previous text revision instead."
                )
            row.update(cancel_requested=True, state="cancelled")
            self._write(material, row)
        return self.get(material, identity)

    def resume(self, material, identity):
        with self.store._locked(material):
            row = self.get(material, identity)
            if row["state"] not in {"interrupted", "failed"}:
                raise ReadingError("Only interrupted or failed preparations can resume")
            if self.store.manifest(material).revision != row["base_revision"]:
                raise ReadingUpgradeConflict("The material changed. Prepare a new correction.")
            self._update(
                material,
                identity,
                state="queued",
                error="",
                pid=os.getpid(),
                process_started_at=psutil.Process().create_time(),
            )
        return self.get(material, identity)

    def _extract(self, material, task):
        from deeptutor.services.pdf_backend import PdfRect, open_pdf, write_cropped_single_page_pdf
        from deeptutor.services.pdf_backend.coords import unrotated_norm_to_visual_rect

        if task["text"] is not None:
            return task["text"]
        source = self.store.render_path(material)
        index = task["locator"] - 1
        crop = PdfRect(*task["view"]["crop"])
        with open_pdf(source) as document:
            page = document[index]
            if task["engine"] == "native":
                clip = unrotated_norm_to_visual_rect(crop, page.rotation)
                return page.extract_text(clip_norm=clip, safe=True, sort=True).strip()
            rotation = (page.rotation + task["view"]["rotation"]) % 360

        from deeptutor.services.parsing.service import get_parse_service

        with tempfile.TemporaryDirectory(prefix="extract-", dir=self._dir(material)) as temporary:
            derived = Path(temporary) / "page.pdf"
            write_cropped_single_page_pdf(
                source, index, crop_norm=crop, rotation_deg=rotation, dst_path=derived
            )
            return get_parse_service().parse(derived).markdown.strip()

    def run(self, material, identity):
        from .material_lock import material_lock

        acquired = False
        try:
            # A duplicated HTTP retry cannot start a second embedding worker.
            with material_lock(self._dir(material), identity):
                acquired = True
                task = self._read(material, identity)
                if task["state"] != "queued" or task["cancel_requested"]:
                    return
                task = self._update(material, identity, state="extracting")
                if (
                    self.store.manifest(material).revision != task["base_revision"]
                    or _digest(self.store.raw_path(material)) != task["source_digest"]
                ):
                    raise ReadingUpgradeConflict("The source changed. Prepare a new correction.")
                text = self._extract(material, task)
                if len(text) > 64000:
                    raise ReadingError(
                        "Extracted page exceeds 64,000 characters; choose a smaller region."
                    )
                task = self._update(material, identity, text=text)

                def cancelled():
                    return self._read(material, identity)["cancel_requested"]

                receipt = page_index.prepare(
                    self.store,
                    material,
                    task,
                    report=lambda phase: self._update(material, identity, state=phase),
                    cancelled=cancelled,
                )
                self._update(material, identity, state="ready", index=receipt)
        except PageRepairCancelled:
            pass
        except Exception as exc:
            if not acquired:
                return
            from deeptutor.services.parsing.progress import _redact

            try:
                self._update(material, identity, state="failed", error=_redact(str(exc))[:600])
            except PageRepairCancelled:
                pass

    def apply(self, material, identity):
        with self.store._locked(material):
            task = self.get(material, identity)
            if task["state"] == "applied":
                return task
            if task["state"] != "ready" or task["cancel_requested"]:
                raise ReadingUpgradeConflict("Only a ready, reviewed candidate can be applied")
            if _digest(self.store.raw_path(material)) != task["source_digest"]:
                raise ReadingUpgradeConflict(
                    "The original source changed. Prepare a new correction."
                )
            with page_index.activation(task):
                result = apply_page_text(
                    self.store,
                    material,
                    locator=task["locator"],
                    text=task["text"],
                    expected_revision=task["base_revision"],
                    repair_id=identity,
                    view=None
                    if self._read(material, identity).get("inherit_view")
                    else task["view"],
                )
            self._update(material, identity, state="applied", applied_revision=result["revision"])
        return self.get(material, identity)

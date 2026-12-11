"""Bind video study actions to the transcript the learner actually opened."""

from __future__ import annotations

from deeptutor.reading.models import ReadingError, ReadingUpgradeConflict


def requested_kind(config):
    kind = config.get("video_study_task") if isinstance(config, dict) else None
    return kind if kind in ("points", "article") else None


def check_revision(manifest, expected):
    if expected is not None and expected != manifest.revision:
        raise ReadingUpgradeConflict(
            "The subtitles changed. Reopen the video to use the current revision."
        )


def prepare_source(material_id, workspace_id, expected):
    from deeptutor.multi_user.learning_access import assert_learning_material
    from deeptutor.reading import ReadingCatalogStore, ReadingStore
    from deeptutor.reading.service import unit_timestamps

    if not material_id or not workspace_id:
        raise ReadingError("Open the video in a learning collection first.")
    assert_learning_material(material_id)
    workspace = ReadingCatalogStore().get_workspace(workspace_id)
    if workspace is None or not any(
        tab.material.material_id == material_id for tab in workspace.tabs
    ):
        raise ReadingError("This material is unavailable in this learning collection.")
    store = ReadingStore()
    manifest = store.manifest(material_id)
    check_revision(manifest, expected)
    if (
        manifest.render_mode not in {"audio", "video"}
        or manifest.unit != "segment"
        or manifest.extractor in {"media-pending", "youtube-no-captions", "media-no-transcript"}
        or manifest.extractor.startswith("bilibili-")
        or not unit_timestamps(store, manifest)
    ):
        raise ReadingError(
            "Import timed subtitles or transcribe the audio before generating a learning result."
        )
    return manifest.revision


def save_video_article(storage, title, content, binding):
    from deeptutor.reading import ReadingStore
    from deeptutor.reading.video_citations import cited_times, link_article
    from deeptutor.services.llm.utils import clean_thinking_tags

    proof = binding.get("video_evidence") or {}
    times = proof.get("times") or {}
    path = proof.get("path")
    material = binding["material_id"]
    rev = binding["video_revision"]
    if (
        not binding.get("video_turn_id")
        or not times
        or not path
        or proof.get("material_id") != material
        or proof.get("revision") != rev
    ):
        raise ReadingError(
            "Read the timed subtitles for this revision before saving a video article."
        )
    content = link_article(clean_thinking_tags(content), proof)
    if not cited_times(content, proof):
        raise ReadingError(
            "Add a citation to a timestamp actually read in this video, then save the article."
        )
    store = ReadingStore()
    with store._locked(material):
        check_revision(store.manifest(material), rev)
        return storage.create_document(
            title=title[:200],
            content=content,
            creation_key="video-article:" + binding["video_turn_id"],
        )

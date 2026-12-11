"""ADR-VID-200 V2-P2 §4.3: Idempotent Illustrated Lecture Guide Archive.

Generates a deterministic 16-hex `guide_material_id` from `(provider, canonical_url)` so
re-saving the same lecture updates the existing Reading Library guide in place instead of
spawning duplicate `.md` files. Board snapshots are copied as clean relative assets
(`assets/board_NN.jpg`) with zero Base64 bloat, and referenced keyframes are marked
`archived=True` so `disk_gc` preserves them permanently.
"""

from __future__ import annotations

import base64
import hashlib
import re
import time
from typing import Any

from deeptutor.video_learning.canonical_url import canonicalize_lecture_url
from deeptutor.video_learning.lecture_workbench import (
    PROVIDER_LABELS_EN,
    PROVIDER_LABELS_ZH,
    build_lecture_concept_map,
    chunk_transcript_chapters,
    format_clock,
    normalize_segments,
    parse_subtitle_text,
)


def deterministic_guide_material_id(provider: str, source_url: str, title: str = "") -> str:
    """Compute a stable 16-hex material_id for a lecture's illustrated Reading Library guide."""
    canon = canonicalize_lecture_url(provider, source_url) if source_url.strip() else title.strip()
    seed = f"lecture-guide:{(provider or 'local').strip().lower()}:{canon}"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:16]


def _decode_data_url_bytes(raw: str) -> bytes | None:
    text = (raw or "").strip()
    if not text:
        return None
    if "," in text and text.startswith("data:image/"):
        text = text.split(",", 1)[1]
    elif text.startswith(("http://", "https://", "/api/")):
        return None
    try:
        blob = base64.b64decode(text, validate=False)
        return blob if 64 <= len(blob) <= 4 * 1024 * 1024 else None
    except Exception:
        return None


def archive_lecture_guide_idempotent(
    *,
    title: str,
    source_url: str = "",
    provider: str = "bilibili",
    source_material_id: str = "",
    chapters: list[dict[str, Any]] | None = None,
    segments: list[dict[str, Any]] | None = None,
    raw_transcript: str = "",
    blackboard_notes: list[dict[str, Any]] | None = None,
    keyframes: list[dict[str, Any]] | None = None,
    concept_map: dict[str, Any] | None = None,
    reading_store: Any,
    catalog: Any,
    workspace_id: str = "",
    language: str = "zh",
) -> dict[str, Any]:
    """Build an illustrated Markdown lecture guide and upsert it idempotently via `ingest_units`."""
    zh = (language or "zh").lower().startswith("zh")
    clean_title = (title or ("网课讲义" if zh else "Lecture Notes")).strip()[:160]
    canon_url = canonicalize_lecture_url(provider, source_url) if source_url.strip() else ""
    guide_id = deterministic_guide_material_id(provider, canon_url or source_url, clean_title)

    provider_label = (
        PROVIDER_LABELS_ZH.get(provider, provider)
        if zh
        else PROVIDER_LABELS_EN.get(provider, provider)
    )

    merged_segs = list(segments or [])
    if raw_transcript.strip():
        merged_segs.extend(parse_subtitle_text(raw_transcript))
    norm_segs = normalize_segments(merged_segs)
    resolved_chapters = list(chapters or []) or chunk_transcript_chapters(
        norm_segs, language=language
    )
    resolved_map = concept_map or build_lecture_concept_map(
        clean_title, resolved_chapters, blackboard_notes=blackboard_notes, language=language
    )

    assets: dict[str, bytes] = {}
    archived_kf_ids: list[str] = []
    board_entries: list[dict[str, Any]] = []

    # 1. Pull real full-res board JPEGs from source material's keyframes/ directory (zero Base64)
    if source_material_id and reading_store is not None:
        try:
            from deeptutor.reading.video_keyframes import (
                _keyframes_dir,
                list_video_keyframes,
                patch_video_keyframe,
            )

            kf_listing = list_video_keyframes(reading_store, source_material_id)
            kf_dir = _keyframes_dir(reading_store, source_material_id)
            candidates = list(keyframes or []) or [
                item
                for item in kf_listing.get("items") or []
                if item.get("pinned") or item.get("kind") in {"captured", "auto_board", "slide"}
            ]
            for idx, item in enumerate(candidates[:24], start=1):
                url = str(item.get("full_image_url") or item.get("image_url") or "")
                fname = url.rsplit("/", 1)[-1] if "/" in url else ""
                src_file = (kf_dir / fname) if fname else None
                asset_name = ""
                if src_file is not None and src_file.is_file():
                    asset_name = f"board_{idx:02d}.jpg"
                    assets[asset_name] = src_file.read_bytes()
                    if item.get("id"):
                        archived_kf_ids.append(str(item["id"]))
                board_entries.append(
                    {
                        "timestamp": float(item.get("timestamp") or 0.0),
                        "clock": str(item.get("time_label") or format_clock(float(item.get("timestamp") or 0.0))),
                        "caption": str(item.get("caption") or "").strip(),
                        "ocr_text": str(item.get("ocr_text") or "").strip(),
                        "asset_name": asset_name,
                    }
                )
            for kf_id in archived_kf_ids:
                try:
                    patch_video_keyframe(reading_store, source_material_id, kf_id, archived=True)
                except Exception:
                    pass
        except Exception:
            pass

    # 2. Include user blackboard notes (extracting any inline image cleanly into assets/)
    for note in blackboard_notes or []:
        ts = int(note.get("timestamp_seconds", note.get("time", 0)) or 0)
        body = str(note.get("ocr_text") or note.get("text") or note.get("summary") or "").strip()
        asset_name = ""
        img_bytes = _decode_data_url_bytes(str(note.get("frameUrl") or note.get("image_base64") or ""))
        if img_bytes and len(assets) < 32:
            asset_name = f"note_{len(assets) + 1:02d}.jpg"
            assets[asset_name] = img_bytes
        if body or asset_name:
            board_entries.append(
                {
                    "timestamp": float(ts),
                    "clock": format_clock(ts),
                    "caption": body,
                    "ocr_text": str(note.get("ocr_text") or "").strip(),
                    "asset_name": asset_name,
                }
            )

    board_entries.sort(key=lambda b: float(b.get("timestamp") or 0.0))

    # Build clean multi-unit Markdown document (Overview + Chapters + Illustrated Boards + Transcript)
    units: list[str] = []

    overview: list[str] = [
        f"# {clean_title}",
        "",
        f"- **{'来源平台' if zh else 'Platform'}**: {provider_label}",
    ]
    if canon_url or source_url.strip():
        overview.append(f"- **{'原始链接' if zh else 'Source URL'}**: {canon_url or source_url.strip()}")
    overview.append(f"- **{'整理时间' if zh else 'Captured At'}**: {time.strftime('%Y-%m-%d %H:%M')}")
    overview.append("")
    if resolved_chapters:
        overview.append("## " + ("时间轴章节与要点" if zh else "Timestamped Chapters"))
        overview.append("")
        for ch in resolved_chapters:
            overview.append(
                f"### [{ch.get('clock', '00:00')} - {ch.get('end_clock', '00:00')}] {ch.get('title', '')}"
            )
            if ch.get("summary"):
                overview.append("")
                overview.append(str(ch["summary"]))
            for kp in ch.get("key_points") or []:
                overview.append(f"- {kp}")
            overview.append("")
    mermaid = (resolved_map or {}).get("mermaid")
    if mermaid:
        overview.append("## " + ("课程概念图谱" if zh else "Lecture Concept Map"))
        overview.append("")
        overview.append("```mermaid")
        overview.append(str(mermaid))
        overview.append("```")
        overview.append("")
    units.append("\n".join(overview).strip() + "\n")

    if board_entries:
        board_lines = ["## " + ("板书图集与公式摘录" if zh else "Illustrated Blackboard & Notes"), ""]
        for entry in board_entries:
            board_lines.append(f"### [{entry['clock']}]")
            if entry["asset_name"]:
                alt = entry["caption"][:60] or f"Board {entry['clock']}"
                board_lines.append(f"![{alt}](assets/{entry['asset_name']})")
            if entry["ocr_text"]:
                board_lines.append("")
                board_lines.append(entry["ocr_text"])
            elif entry["caption"]:
                board_lines.append("")
                board_lines.append(entry["caption"])
            board_lines.append("")
        units.append("\n".join(board_lines).strip() + "\n")

    if norm_segs:
        # Chunk long transcripts into readable 120-line units so ReadingFtsIndex stays razor-sharp
        chunk_size = 120
        for start_i in range(0, len(norm_segs), chunk_size):
            batch = norm_segs[start_i : start_i + chunk_size]
            heading = (
                f"## {'完整时间轴逐字稿' if zh else 'Timestamped Transcript'} ({batch[0]['clock']} - {batch[-1]['clock']})"
            )
            t_lines = [heading, ""]
            for seg in batch:
                t_lines.append(f"- **[{seg['clock']}]** {seg['text']}")
            units.append("\n".join(t_lines).strip() + "\n")

    full_md = "\n\n".join(units)
    safe_slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff_-]+", "_", clean_title).strip("_")[:60] or "lecture_notes"
    filename = f"{safe_slug}.md"
    display_title = f"[{'网课讲义' if zh else 'Lecture'}] {clean_title}"

    manifest = reading_store.ingest_units(
        guide_id,
        filename=filename,
        units=units,
        unit="section",
        title=display_title,
        mime="text/markdown",
        extractor="lecture-guide-archive",
        render_mode="text",
        content_format="web_markdown",
        source_type="lecture_guide",
        source_url=canon_url or source_url.strip(),
        assets=assets or None,
    )
    catalog.register_manifest(manifest)
    try:
        catalog.rename_material(manifest.material_id, display_title)
    except Exception:
        pass

    target_ws = (workspace_id or "").strip()
    if target_ws and catalog.get_workspace(target_ws) is not None:
        try:
            catalog.add_material(target_ws, manifest.material_id)
        except Exception:
            pass
    else:
        ws = catalog.create_workspace(display_title, [manifest.material_id])
        target_ws = ws.workspace_id

    return {
        "ok": True,
        "material_id": manifest.material_id,
        "workspace_id": target_ws,
        "title": display_title,
        "char_count": len(full_md),
        "chapter_count": len(resolved_chapters),
        "segment_count": len(norm_segs),
        "asset_count": len(assets),
        "read_href": f"/learning/reading/{target_ws}?material={manifest.material_id}&unit=1",
    }

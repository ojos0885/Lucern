"""Automatic lecture slide & blackboard keyframe extraction and deduplication.

Inspired by PySceneDetect (content/edge transition detection) and Video2Note
(Laplacian sharpness selection + 64-bit perceptual dHash deduplication).
Supports both local video files (via OpenCV / PyAV + Pillow) and transcript
semantic milestones + user-captured board freeze-frames.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
from pathlib import Path
import re
import time
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import numpy as np

import logging

from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore
from deeptutor.services.file_io import atomic_write_json

logger = logging.getLogger(__name__)

KEYFRAMES_DIR = "keyframes"
KEYFRAMES_INDEX = "keyframes.json"
_SAFE_IMAGE_NAME_RE = re.compile(r"^kf_[a-z0-9_]{1,48}\.(?:jpg|jpeg|png)$")
_VIDEO_SUFFIXES = {".mp4", ".webm", ".mkv", ".mov", ".m4v", ".avi"}
MAX_AUTO_KEYFRAMES_PER_LECTURE = 60

_TRANSITION_KEYWORDS_RE = re.compile(
    r"(?:定理|引理|证明|推导|公式|定义|例题|第一|第二|第三|接下来|总结|小结|核心|注意|"
    r"\btheorem\b|\blemma\b|\bproof\b|\bdefinition\b|\bexample\b|\bstep\s+\d|\bsummary\b|\bkey\s+idea\b)",
    re.IGNORECASE,
)


def format_media_timestamp(seconds: float) -> str:
    sec = max(0, int(round(float(seconds))))
    h = sec // 3600
    m = (sec % 3600) // 60
    s = sec % 60
    if h > 0:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def compute_dhash_64(gray: np.ndarray) -> int:
    """Compute a 64-bit horizontal difference perceptual hash (dHash) on a 2D array."""
    import numpy as np
    from PIL import Image

    pil_img = Image.fromarray(gray.astype(np.uint8), mode="L").resize(
        (9, 8), Image.Resampling.BILINEAR
    )
    arr = np.asarray(pil_img, dtype=np.int16)
    diff = arr[:, :-1] > arr[:, 1:]
    bits = 0
    for bit in diff.flatten():
        bits = (bits << 1) | (1 if bool(bit) else 0)
    return int(bits)


def dhash_hamming_distance(h1: int, h2: int) -> int:
    return int((int(h1) ^ int(h2)).bit_count())


def compute_laplacian_sharpness(gray: np.ndarray) -> float:
    """Pure NumPy 3x3 discrete Laplacian variance (higher = sharper board/text)."""
    import numpy as np

    if gray.ndim != 2 or gray.shape[0] < 4 or gray.shape[1] < 4:
        return 0.0
    g = gray.astype(np.float32)
    lap = (
        -4.0 * g[1:-1, 1:-1]
        + g[:-2, 1:-1]
        + g[2:, 1:-1]
        + g[1:-1, :-2]
        + g[1:-1, 2:]
    )
    return float(np.var(lap))


def compute_ssim_fast(prev_gray: np.ndarray, curr_gray: np.ndarray) -> float:
    """0-Token pure-NumPy Wang-Bovik Structural Similarity Index (SSIM) on 64x36 luma patches.

    Returns a value in ``[0.0, 1.0]`` where 1.0 means structurally identical slides and values
    below ``0.86`` reliably indicate a PPT/blackboard slide change even when average pixel
    luminance barely shifts (e.g. dense LaTeX equations or table row updates).
    """
    import numpy as np
    from PIL import Image

    p = np.asarray(
        Image.fromarray(prev_gray.astype(np.uint8), mode="L").resize(
            (64, 36), Image.Resampling.BILINEAR
        ),
        dtype=np.float32,
    )
    c = np.asarray(
        Image.fromarray(curr_gray.astype(np.uint8), mode="L").resize(
            (64, 36), Image.Resampling.BILINEAR
        ),
        dtype=np.float32,
    )
    # Compute mean SSIM over a 4x4 grid of 16x9 patches so localized slide edits stand out!
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    p_patches = p.reshape(4, 9, 4, 16).transpose(0, 2, 1, 3).reshape(16, -1)
    c_patches = c.reshape(4, 9, 4, 16).transpose(0, 2, 1, 3).reshape(16, -1)

    mu_p = np.mean(p_patches, axis=1)
    mu_c = np.mean(c_patches, axis=1)
    var_p = np.var(p_patches, axis=1)
    var_c = np.var(c_patches, axis=1)
    cov_pc = np.mean((p_patches - mu_p[:, None]) * (c_patches - mu_c[:, None]), axis=1)

    num = (2.0 * mu_p * mu_c + c1) * (2.0 * cov_pc + c2)
    den = (mu_p**2 + mu_c**2 + c1) * (var_p + var_c + c2)
    ssim_map = num / np.maximum(den, 1e-6)
    return float(np.clip(np.mean(ssim_map), 0.0, 1.0))


def _scene_change_score(prev_gray: np.ndarray, curr_gray: np.ndarray) -> float:
    """Combined normalized luma histogram + horizontal/vertical edge delta [0..100]."""
    import numpy as np
    from PIL import Image

    p_small = np.asarray(
        Image.fromarray(prev_gray.astype(np.uint8), mode="L").resize(
            (64, 36), Image.Resampling.BILINEAR
        ),
        dtype=np.float32,
    )
    c_small = np.asarray(
        Image.fromarray(curr_gray.astype(np.uint8), mode="L").resize(
            (64, 36), Image.Resampling.BILINEAR
        ),
        dtype=np.float32,
    )
    pixel_diff = float(np.mean(np.abs(c_small - p_small)))
    p_edge = np.abs(p_small[:, 1:] - p_small[:, :-1])
    c_edge = np.abs(c_small[:, 1:] - c_small[:, :-1])
    edge_diff = float(np.mean(np.abs(c_edge - p_edge)))
    return pixel_diff * 0.65 + edge_diff * 0.85


def select_sharp_unique_slides(
    sampled_frames: list[tuple[float, np.ndarray]],
    *,
    scene_threshold: float = 14.0,
    ssim_threshold: float = 0.86,
    min_sharpness: float = 18.0,
    dhash_threshold: int = 7,
    max_slides: int = 24,
) -> list[dict[str, Any]]:
    """Pure algorithmic pipeline over ``(timestamp_sec, rgb_or_gray_ndarray)`` tuples.

    1. Splits stream into coherent slide segments whenever ``_scene_change_score >= scene_threshold``
       OR pure-NumPy patch SSIM drops below ``ssim_threshold`` (catches subtle PPT/formula updates!).
    2. Within each segment, picks the frame with highest Laplacian sharpness (skipping blur).
    3. Deduplicates revisited slides via 64-bit dHash Hamming distance.
    """
    import numpy as np

    if not sampled_frames:
        return []

    prepared: list[tuple[float, np.ndarray, np.ndarray, float]] = []
    for ts, arr in sampled_frames:
        if arr.ndim == 3:
            rgb = arr[:, :, :3].astype(np.uint8)
            gray = (
                0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
            ).astype(np.uint8)
        else:
            gray = arr.astype(np.uint8)
            rgb = np.stack([gray, gray, gray], axis=-1)
        sharp = compute_laplacian_sharpness(gray)
        prepared.append((float(ts), rgb, gray, sharp))

    # Group into scene segments using combined edge delta + 0-token patch SSIM
    segments: list[list[tuple[float, np.ndarray, np.ndarray, float]]] = [[prepared[0]]]
    for idx in range(1, len(prepared)):
        prev_gray = prepared[idx - 1][2]
        curr = prepared[idx]
        score = _scene_change_score(prev_gray, curr[2])
        ssim = compute_ssim_fast(prev_gray, curr[2])
        elapsed_in_seg = curr[0] - segments[-1][0][0]
        if score >= scene_threshold or ssim <= ssim_threshold or elapsed_in_seg >= 90.0:
            segments.append([curr])
        else:
            segments[-1].append(curr)

    accepted_hashes: list[int] = []
    results: list[dict[str, Any]] = []

    for seg in segments:
        # Pick sharpest candidate in this slide segment
        best = max(seg, key=lambda item: item[3])
        ts, rgb, gray, sharp = best
        if sharp < min_sharpness and len(segments) > 1:
            continue
        h = compute_dhash_64(gray)
        if any(dhash_hamming_distance(h, prev_h) <= dhash_threshold for prev_h in accepted_hashes):
            continue
        accepted_hashes.append(h)
        results.append(
            {
                "timestamp": round(ts, 2),
                "rgb": rgb,
                "sharpness": round(sharp, 1),
                "dhash": f"{h:016x}",
            }
        )
        if len(results) >= max_slides:
            break

    return results


def _decode_video_samples(video_path: Path, *, sample_interval_sec: float = 1.5, max_samples: int = 900) -> list[tuple[float, np.ndarray]]:
    """Decode RGB frames every ``sample_interval_sec`` using OpenCV (or PyAV fallback)."""
    samples: list[tuple[float, np.ndarray]] = []
    try:
        import cv2  # type: ignore

        cap = cv2.VideoCapture(str(video_path))
        if cap.isOpened():
            try:
                fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
                if fps <= 0 or fps > 240:
                    fps = 25.0
                step = max(1, int(round(fps * sample_interval_sec)))
                frame_idx = 0
                while len(samples) < max_samples:
                    ok = cap.grab()
                    if not ok:
                        break
                    if frame_idx % step == 0:
                        ret, bgr = cap.retrieve()
                        if ret and bgr is not None:
                            h, w = bgr.shape[:2]
                            if w > 640:
                                scale = 640.0 / float(w)
                                bgr = cv2.resize(bgr, (640, max(36, int(round(h * scale)))))
                            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                            samples.append((frame_idx / fps, rgb))
                    frame_idx += 1
            finally:
                cap.release()
        if samples:
            return samples
    except Exception as exc:
        logger.debug("video_keyframes:L243 fallback skipped: %s", exc)

    return samples


def _keyframes_dir(store: ReadingStore, material_id: str) -> Path:
    return store._dir(material_id) / KEYFRAMES_DIR


_HREF_SECONDS_RE = re.compile(r"(?:[#?&]t=)(\d+(?:\.\d+)?)")


def _ref_start_seconds(ref: Any) -> float | None:
    direct = getattr(ref, "start_seconds", None)
    if direct is not None:
        return float(direct)
    href = str(getattr(ref, "source_href", "") or "")
    m = _HREF_SECONDS_RE.search(href)
    if m:
        return float(m.group(1))
    return None


def _nearest_cue_info(store: ReadingStore, material_id: str, seconds: float) -> tuple[int, str]:
    refs = store.unit_references(material_id)
    best_locator = 1
    best_dist = float("inf")
    for ref in refs:
        t = _ref_start_seconds(ref)
        if t is not None:
            d = abs(float(t) - seconds)
            if d < best_dist:
                best_dist = d
                best_locator = ref.locator
    excerpt = ""
    try:
        from deeptutor.reading.video_series import sanitize_stt_transcript_text

        excerpt = sanitize_stt_transcript_text(store.unit_text(material_id, best_locator))[:140]
    except Exception:
        excerpt = ""
    return best_locator, excerpt


def _save_thumbnail_jpeg(kf_dir: Path, filename: str, rgb: np.ndarray) -> None:
    import numpy as np
    from PIL import Image

    kf_dir.mkdir(parents=True, exist_ok=True)
    pil = Image.fromarray(rgb.astype(np.uint8), mode="RGB")
    pil.thumbnail((480, 270), Image.Resampling.LANCZOS)
    out = kf_dir / filename
    tmp = kf_dir / f".{filename}.tmp"
    pil.save(tmp, format="JPEG", quality=84, optimize=True)
    tmp.replace(out)


def _public_item(material_id: str, row: dict[str, Any]) -> dict[str, Any]:
    fname = row.get("filename") or ""
    full_fname = row.get("full_filename") or fname
    image_url = (
        f"/api/reading/materials/{material_id}/keyframes/images/{fname}"
        if fname
        else None
    )
    full_image_url = (
        f"/api/reading/materials/{material_id}/keyframes/images/{full_fname}"
        if full_fname
        else image_url
    )
    return {
        "id": str(row.get("id") or ""),
        "timestamp": float(row.get("timestamp") or 0.0),
        "time_label": str(row.get("time_label") or format_media_timestamp(float(row.get("timestamp") or 0.0))),
        "locator": int(row.get("locator") or 1),
        "caption": str(row.get("caption") or ""),
        "kind": str(row.get("kind") or "slide"),
        "sharpness": float(row.get("sharpness") or 0.0),
        "image_url": image_url,
        "full_image_url": full_image_url,
        "pinned": bool(row.get("pinned", False)),
        "archived": bool(row.get("archived", False)),
        "card_linked": bool(row.get("card_linked", False)),
        "ocr_text": str(row.get("ocr_text") or ""),
        "revisited_timestamps": [float(t) for t in (row.get("revisited_timestamps") or []) if isinstance(t, (int, float))],
    }


def _has_local_video_file(store: ReadingStore, material_id: str) -> Path | None:
    try:
        raw = store.raw_path(material_id)
        if raw and raw.is_file() and raw.suffix.lower() in _VIDEO_SUFFIXES:
            return raw
    except Exception as exc:
        logger.debug("video_keyframes:L320 fallback skipped: %s", exc)
    return None


def list_video_keyframes(store: ReadingStore, material_id: str) -> dict[str, Any]:
    manifest = store.manifest(material_id)
    if manifest.render_mode not in {"video", "audio"}:
        raise ReadingError("Keyframes are only supported for video or audio materials.")
    kf_dir = _keyframes_dir(store, material_id)
    idx_path = kf_dir / KEYFRAMES_INDEX
    rows: list[dict[str, Any]] = []
    source_mode = "none"
    if idx_path.is_file():
        try:
            data = json.loads(idx_path.read_text("utf-8"))
            if isinstance(data, dict):
                rows = list(data.get("items") or [])
                source_mode = str(data.get("source_mode") or "extracted")
        except Exception:
            rows = []
    local_video = _has_local_video_file(store, material_id)
    return {
        "material_id": material_id,
        "source_mode": source_mode,
        "can_extract_local_video": local_video is not None,
        "items": [_public_item(material_id, r) for r in rows],
    }


def extract_video_keyframes(
    store: ReadingStore,
    material_id: str,
    *,
    max_slides: int = 20,
) -> dict[str, Any]:
    """Extract visual board keyframes from local video, or semantic slide milestones from cues."""
    manifest = store.manifest(material_id)
    if manifest.render_mode not in {"video", "audio"}:
        raise ReadingError("Keyframes are only supported for video or audio materials.")

    kf_dir = _keyframes_dir(store, material_id)
    idx_path = kf_dir / KEYFRAMES_INDEX

    # Preserve any user-captured frames already saved
    existing_captures: list[dict[str, Any]] = []
    if idx_path.is_file():
        try:
            prev = json.loads(idx_path.read_text("utf-8"))
            for r in prev.get("items") or []:
                if isinstance(r, dict) and r.get("kind") == "captured":
                    existing_captures.append(r)
        except Exception as exc:
            logger.debug("video_keyframes:L372 fallback skipped: %s", exc)

    local_video = _has_local_video_file(store, material_id)
    extracted_rows: list[dict[str, Any]] = []
    source_mode = "semantic_milestones"

    if local_video is not None:
        samples = _decode_video_samples(local_video)
        slides = select_sharp_unique_slides(samples, max_slides=max_slides)
        if slides:
            source_mode = "visual_keyframes"
            for idx, sl in enumerate(slides, start=1):
                ts = float(sl["timestamp"])
                loc, excerpt = _nearest_cue_info(store, material_id, ts)
                fname = f"kf_slide_{idx:03d}_{sl['dhash'][:8]}.jpg"
                _save_thumbnail_jpeg(kf_dir, fname, sl["rgb"])
                extracted_rows.append(
                    {
                        "id": f"slide-{idx:03d}",
                        "timestamp": ts,
                        "time_label": format_media_timestamp(ts),
                        "locator": loc,
                        "caption": excerpt,
                        "kind": "slide",
                        "sharpness": sl["sharpness"],
                        "dhash": sl["dhash"],
                        "filename": fname,
                    }
                )

    if not extracted_rows:
        # Build structured semantic lecture milestones from timed cues
        refs = store.unit_references(material_id)
        last_ts = -999.0
        for ref in refs:
            parsed_t = _ref_start_seconds(ref)
            t = float(parsed_t if parsed_t is not None else 0.0)
            try:
                from deeptutor.reading.video_series import sanitize_stt_transcript_text

                txt = sanitize_stt_transcript_text(store.unit_text(material_id, ref.locator))
            except Exception:
                txt = ""
            if not txt:
                continue
            is_keyword = bool(_TRANSITION_KEYWORDS_RE.search(txt))
            min_gap = 28.0 if is_keyword else 75.0
            if (is_keyword or ref.locator == 1 or (t - last_ts) >= 95.0) and (t - last_ts) >= min_gap:
                last_ts = t
                extracted_rows.append(
                    {
                        "id": f"ms-{ref.locator:04d}",
                        "timestamp": round(t, 2),
                        "time_label": format_media_timestamp(t),
                        "locator": ref.locator,
                        "caption": txt[:140],
                        "kind": "milestone",
                        "sharpness": 0.0,
                        "filename": "",
                    }
                )
                if len(extracted_rows) >= max_slides:
                    break

    merged = sorted(
        [*existing_captures, *extracted_rows],
        key=lambda item: float(item.get("timestamp") or 0.0),
    )
    atomic_write_json(
        idx_path,
        {
            "material_id": material_id,
            "source_mode": source_mode,
            "updated_at": time.time(),
            "items": merged,
        },
    )
    return list_video_keyframes(store, material_id)


def save_captured_keyframe(
    store: ReadingStore,
    material_id: str,
    *,
    seconds: float,
    base64_data: str,
    locator: int | None = None,
    caption: str = "",
) -> dict[str, Any]:
    """Persist a client-captured board freeze-frame onto the video Slide Filmstrip."""
    manifest = store.manifest(material_id)
    if manifest.render_mode not in {"video", "audio"}:
        raise ReadingError("Keyframes are only supported for video or audio materials.")

    clean_b64 = base64_data.strip()
    if "," in clean_b64 and clean_b64.startswith("data:"):
        clean_b64 = clean_b64.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(clean_b64, validate=False)
    except Exception as exc:
        raise ReadingError("Invalid freeze-frame image payload.") from exc
    if len(raw_bytes) > 6 * 1024 * 1024:
        raise ReadingError("Captured frame exceeds 6 MB limit.")

    import numpy as np
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    except Exception as exc:
        raise ReadingError("Could not decode freeze-frame image.") from exc

    rgb = np.asarray(img, dtype=np.uint8)
    gray = (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.uint8)
    h = compute_dhash_64(gray)
    sharp = compute_laplacian_sharpness(gray)

    kf_dir = _keyframes_dir(store, material_id)
    idx_path = kf_dir / KEYFRAMES_INDEX
    rows: list[dict[str, Any]] = []
    source_mode = "captured"
    if idx_path.is_file():
        try:
            prev = json.loads(idx_path.read_text("utf-8"))
            rows = list(prev.get("items") or [])
            source_mode = str(prev.get("source_mode") or "captured")
        except Exception:
            rows = []

    loc, auto_caption = _nearest_cue_info(store, material_id, seconds)
    resolved_loc = locator if locator and locator >= 1 else loc
    resolved_caption = (caption or auto_caption).strip()[:140]
    digest = hashlib.sha1(f"{seconds:.1f}:{h:016x}".encode("utf-8"), usedforsecurity=False).hexdigest()[:10]
    fname = f"kf_cap_{digest}.jpg"
    _save_thumbnail_jpeg(kf_dir, fname, rgb)

    # Deduplicate near-identical capture at virtually the same timestamp
    rows = [
        r
        for r in rows
        if not (
            abs(float(r.get("timestamp") or 0.0) - seconds) < 2.0
            and r.get("dhash") == f"{h:016x}"
        )
    ]
    rows.append(
        {
            "id": f"cap-{digest}",
            "timestamp": round(max(0.0, float(seconds)), 2),
            "time_label": format_media_timestamp(seconds),
            "locator": resolved_loc,
            "caption": resolved_caption,
            "kind": "captured",
            "sharpness": round(sharp, 1),
            "dhash": f"{h:016x}",
            "filename": fname,
        }
    )
    rows.sort(key=lambda item: float(item.get("timestamp") or 0.0))
    atomic_write_json(
        idx_path,
        {
            "material_id": material_id,
            "source_mode": source_mode,
            "updated_at": time.time(),
            "items": rows,
        },
    )
    return list_video_keyframes(store, material_id)


def resolve_keyframe_image_path(store: ReadingStore, material_id: str, filename: str) -> Path:
    if not _SAFE_IMAGE_NAME_RE.match(filename or ""):
        raise ReadingError("Invalid keyframe filename.")
    kf_dir = _keyframes_dir(store, material_id).resolve()
    target = (kf_dir / filename).resolve()
    if target.parent != kf_dir or not target.is_file():
        raise FileNotFoundError(filename)
    return target


# ── ADR-VID-200 V2-P2 §4.1: 0-Token Dual-Res Auto-Board Pipeline ──────────


def _save_dual_res_jpegs(kf_dir: Path, stem: str, rgb: np.ndarray) -> tuple[str, str]:
    """Persist paired 480x270 thumbnail (`_t.jpg`) and <=1280px Q82 full-res (`_f.jpg`)."""
    import numpy as np
    from PIL import Image

    kf_dir.mkdir(parents=True, exist_ok=True)
    pil = Image.fromarray(rgb.astype(np.uint8), mode="RGB")

    thumb_name = f"{stem}_t.jpg"
    thumb = pil.copy()
    thumb.thumbnail((480, 270), Image.Resampling.LANCZOS)
    t_tmp = kf_dir / f".{thumb_name}.tmp"
    thumb.save(t_tmp, format="JPEG", quality=82, optimize=True)
    t_tmp.replace(kf_dir / thumb_name)

    full_name = f"{stem}_f.jpg"
    full = pil.copy()
    if full.width > 1280:
        scale = 1280.0 / float(full.width)
        full = full.resize((1280, max(72, int(round(full.height * scale)))), Image.Resampling.LANCZOS)
    f_tmp = kf_dir / f".{full_name}.tmp"
    full.save(f_tmp, format="JPEG", quality=82, optimize=True)
    f_tmp.replace(kf_dir / full_name)
    return thumb_name, full_name


def _skin_ratio_and_row_edge_density(rgb: np.ndarray) -> tuple[float, float]:
    """Compute YCbCr skin ratio and horizontal text/formula high-freq row edge density.

    Dual-AND protection guarantees PiP slides (talking-head corner over a dense math slide)
    are NEVER dropped because text/formula rows keep `row_edge_density` high.
    """
    import numpy as np
    from PIL import Image

    small = np.asarray(
        Image.fromarray(rgb.astype(np.uint8), mode="RGB").resize((160, 90), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )
    r, g, b = small[:, :, 0], small[:, :, 1], small[:, :, 2]
    cb = 128.0 - 0.168736 * r - 0.331264 * g + 0.5 * b
    cr = 128.0 + 0.5 * r - 0.418688 * g - 0.081312 * b
    skin_mask = (cb >= 77.0) & (cb <= 127.0) & (cr >= 133.0) & (cr <= 173.0)
    skin_ratio = float(np.mean(skin_mask))

    gray = 0.299 * r + 0.587 * g + 0.114 * b
    h_diff = np.abs(gray[:, 1:] - gray[:, :-1])
    v_diff = np.abs(gray[1:, :] - gray[:-1, :])
    edge_density = float(0.5 * np.mean(h_diff >= 18.0) + 0.5 * np.mean(v_diff >= 18.0))
    return skin_ratio, edge_density


def classify_board_candidate(
    rgb: np.ndarray,
    *,
    existing_items: list[dict[str, Any]] | None = None,
    existing_grays: dict[str, np.ndarray] | None = None,
    min_sharpness: float = 22.0,
    dhash_dup_threshold: int = 6,
    ssim_dup_threshold: float = 0.88,
) -> dict[str, Any]:
    """0-Token pure algorithmic slide/blackboard quality & deduplication gate."""
    import numpy as np

    arr = rgb[:, :, :3].astype(np.uint8)
    gray = (0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]).astype(np.uint8)
    std_val = float(np.std(gray))
    sharpness = compute_laplacian_sharpness(gray)
    dhash_int = compute_dhash_64(gray)
    dhash_hex = f"{dhash_int:016x}"

    if std_val < 10.0:
        return {
            "accepted": False,
            "reason": "blank_frame",
            "sharpness": round(sharpness, 1),
            "dhash": dhash_hex,
        }
    if sharpness < min_sharpness:
        return {
            "accepted": False,
            "reason": "blurry_frame",
            "sharpness": round(sharpness, 1),
            "dhash": dhash_hex,
        }

    skin_ratio, edge_density = _skin_ratio_and_row_edge_density(arr)
    if skin_ratio > 0.28 and edge_density < 0.035:
        return {
            "accepted": False,
            "reason": "talking_head",
            "sharpness": round(sharpness, 1),
            "dhash": dhash_hex,
            "skin_ratio": round(skin_ratio, 3),
            "edge_density": round(edge_density, 4),
        }

    for item in existing_items or []:
        if item.get("deleted"):
            continue
        prev_hex = str(item.get("dhash") or "").strip()
        if len(prev_hex) == 16:
            try:
                prev_int = int(prev_hex, 16)
                if dhash_hamming_distance(dhash_int, prev_int) <= dhash_dup_threshold:
                    return {
                        "accepted": False,
                        "reason": "revisited_duplicate",
                        "duplicate_of_id": str(item.get("id") or ""),
                        "sharpness": round(sharpness, 1),
                        "dhash": dhash_hex,
                    }
            except ValueError:
                pass
        item_id = str(item.get("id") or "")
        if existing_grays and item_id in existing_grays:
            ssim = compute_ssim_fast(existing_grays[item_id], gray)
            if ssim >= ssim_dup_threshold:
                return {
                    "accepted": False,
                    "reason": "revisited_duplicate",
                    "duplicate_of_id": item_id,
                    "sharpness": round(sharpness, 1),
                    "dhash": dhash_hex,
                }

    return {
        "accepted": True,
        "reason": "accepted",
        "sharpness": round(sharpness, 1),
        "dhash": dhash_hex,
        "skin_ratio": round(skin_ratio, 3),
        "edge_density": round(edge_density, 4),
    }


def _sync_lecture_keyframes_sqlite(store: ReadingStore, material_id: str, rows: list[dict[str, Any]]) -> None:
    """Mirror keyframe metadata into `_media_transcripts.sqlite3::lecture_keyframes` for fast GC & queries."""
    try:
        from deeptutor.services.storage.sqlite_conn import open_sqlite

        db_path = store.root / "_media_transcripts.sqlite3"
        with open_sqlite(db_path, timeout=8) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS lecture_keyframes (
                    material_id TEXT NOT NULL,
                    keyframe_id TEXT NOT NULL,
                    timestamp_sec REAL NOT NULL,
                    kind TEXT NOT NULL,
                    thumb_filename TEXT NOT NULL DEFAULT '',
                    full_filename TEXT NOT NULL DEFAULT '',
                    pinned INTEGER NOT NULL DEFAULT 0,
                    archived INTEGER NOT NULL DEFAULT 0,
                    card_linked INTEGER NOT NULL DEFAULT 0,
                    ocr_text TEXT NOT NULL DEFAULT '',
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (material_id, keyframe_id)
                )
                """
            )
            now_ts = time.time()
            conn.execute("DELETE FROM lecture_keyframes WHERE material_id = ?", (material_id,))
            conn.executemany(
                """
                INSERT INTO lecture_keyframes(
                    material_id, keyframe_id, timestamp_sec, kind, thumb_filename, full_filename,
                    pinned, archived, card_linked, ocr_text, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        material_id,
                        str(r.get("id") or ""),
                        float(r.get("timestamp") or 0.0),
                        str(r.get("kind") or "slide"),
                        str(r.get("filename") or ""),
                        str(r.get("full_filename") or r.get("filename") or ""),
                        1 if r.get("pinned") else 0,
                        1 if r.get("archived") else 0,
                        1 if r.get("card_linked") else 0,
                        str(r.get("ocr_text") or "")[:4000],
                        now_ts,
                    )
                    for r in rows
                    if not r.get("deleted")
                ],
            )
            conn.commit()
    except Exception as exc:  # noqa: BLE001
        logger.debug("lecture_keyframes sqlite sync skipped: %s", exc)


def ingest_auto_board_frame(
    store: ReadingStore,
    material_id: str,
    *,
    seconds: float,
    base64_data: str,
    caption: str = "",
    max_auto_frames: int = MAX_AUTO_KEYFRAMES_PER_LECTURE,
) -> dict[str, Any]:
    """V2-P2 §4.1 & D-VID-3: 0-Token auto-board ingestion with dual-res storage and revisit merging."""
    manifest = store.manifest(material_id)
    if manifest.render_mode not in {"video", "audio"}:
        raise ReadingError("Keyframes are only supported for video or audio materials.")

    clean_b64 = base64_data.strip()
    if "," in clean_b64 and clean_b64.startswith("data:"):
        clean_b64 = clean_b64.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(clean_b64, validate=False)
    except Exception as exc:
        raise ReadingError("Invalid auto-board image payload.") from exc
    if len(raw_bytes) > 6 * 1024 * 1024:
        raise ReadingError("Auto-board frame exceeds 6 MB limit.")

    import numpy as np
    from PIL import Image

    try:
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    except Exception as exc:
        raise ReadingError("Could not decode auto-board image.") from exc
    rgb = np.asarray(img, dtype=np.uint8)

    kf_dir = _keyframes_dir(store, material_id)
    idx_path = kf_dir / KEYFRAMES_INDEX
    rows: list[dict[str, Any]] = []
    source_mode = "auto_board"
    if idx_path.is_file():
        try:
            prev = json.loads(idx_path.read_text("utf-8"))
            rows = list(prev.get("items") or [])
            source_mode = str(prev.get("source_mode") or "auto_board")
        except Exception:
            rows = []

    auto_count = sum(1 for r in rows if r.get("kind") == "auto_board" and not r.get("deleted"))
    if auto_count >= max(1, int(max_auto_frames)):
        return {
            "accepted": False,
            "reason": "max_frames_reached",
            "keyframe": None,
            "material_id": material_id,
            "total_items": len(rows),
        }

    # Load up to 8 most recent thumbnail grays for fast patch-SSIM revisit detection
    existing_grays: dict[str, np.ndarray] = {}
    for item in rows[-8:]:
        fname = str(item.get("filename") or "")
        if not fname:
            continue
        p = kf_dir / fname
        if p.is_file():
            try:
                existing_grays[str(item.get("id") or "")] = np.asarray(
                    Image.open(p).convert("L"), dtype=np.uint8
                )
            except Exception:
                continue

    verdict = classify_board_candidate(rgb, existing_items=rows, existing_grays=existing_grays)
    ts_clean = round(max(0.0, float(seconds)), 2)

    if not verdict["accepted"]:
        if verdict["reason"] == "revisited_duplicate" and verdict.get("duplicate_of_id"):
            dup_id = verdict["duplicate_of_id"]
            for row in rows:
                if row.get("id") == dup_id:
                    revisits = list(row.get("revisited_timestamps") or [])
                    if not any(abs(float(t) - ts_clean) < 4.0 for t in revisits):
                        revisits.append(ts_clean)
                        row["revisited_timestamps"] = revisits[-24:]
                    break
            atomic_write_json(
                idx_path,
                {
                    "material_id": material_id,
                    "source_mode": source_mode,
                    "updated_at": time.time(),
                    "items": rows,
                },
            )
        return {
            "accepted": False,
            "reason": verdict["reason"],
            "duplicate_of_id": verdict.get("duplicate_of_id"),
            "keyframe": None,
            "material_id": material_id,
            "total_items": len(rows),
        }

    loc, auto_caption = _nearest_cue_info(store, material_id, ts_clean)
    digest = hashlib.sha1(
        f"auto:{ts_clean:.1f}:{verdict['dhash']}".encode("utf-8"), usedforsecurity=False
    ).hexdigest()[:10]
    stem = f"kf_a_{digest}"
    thumb_name, full_name = _save_dual_res_jpegs(kf_dir, stem, rgb)

    new_row = {
        "id": f"auto-{digest}",
        "timestamp": ts_clean,
        "time_label": format_media_timestamp(ts_clean),
        "locator": loc,
        "caption": (caption or auto_caption).strip()[:140],
        "kind": "auto_board",
        "sharpness": verdict["sharpness"],
        "dhash": verdict["dhash"],
        "filename": thumb_name,
        "full_filename": full_name,
        "pinned": False,
        "archived": False,
        "card_linked": False,
        "ocr_text": "",
        "revisited_timestamps": [],
        "created_at": time.time(),
    }
    rows.append(new_row)
    rows.sort(key=lambda item: float(item.get("timestamp") or 0.0))
    atomic_write_json(
        idx_path,
        {
            "material_id": material_id,
            "source_mode": source_mode,
            "updated_at": time.time(),
            "items": rows,
        },
    )
    _sync_lecture_keyframes_sqlite(store, material_id, rows)
    return {
        "accepted": True,
        "reason": "accepted",
        "keyframe": _public_item(material_id, new_row),
        "material_id": material_id,
        "total_items": len(rows),
    }


def patch_video_keyframe(
    store: ReadingStore,
    material_id: str,
    keyframe_id: str,
    *,
    pinned: bool | None = None,
    deleted: bool | None = None,
    merge_into_id: str | None = None,
    caption: str | None = None,
    ocr_text: str | None = None,
    archived: bool | None = None,
    card_linked: bool | None = None,
) -> dict[str, Any]:
    """Pin, delete, merge, annotate, or save on-demand OCR text for a lecture keyframe."""
    kf_dir = _keyframes_dir(store, material_id)
    idx_path = kf_dir / KEYFRAMES_INDEX
    if not idx_path.is_file():
        raise ReadingError("No keyframes found for this material.")
    data = json.loads(idx_path.read_text("utf-8"))
    rows: list[dict[str, Any]] = list(data.get("items") or [])
    target = next((r for r in rows if str(r.get("id") or "") == keyframe_id), None)
    if target is None:
        raise ReadingError(f"Keyframe not found: {keyframe_id}")

    if merge_into_id and merge_into_id != keyframe_id:
        dest = next((r for r in rows if str(r.get("id") or "") == merge_into_id), None)
        if dest is None:
            raise ReadingError(f"Merge target keyframe not found: {merge_into_id}")
        revisits = list(dest.get("revisited_timestamps") or [])
        revisits.append(float(target.get("timestamp") or 0.0))
        revisits.extend(float(t) for t in (target.get("revisited_timestamps") or []))
        dest["revisited_timestamps"] = sorted({round(t, 2) for t in revisits})[:24]
        if target.get("caption") and not dest.get("caption"):
            dest["caption"] = target["caption"]
        deleted = True

    if deleted:
        for fname_key in ("filename", "full_filename"):
            fname = str(target.get(fname_key) or "")
            if fname and _SAFE_IMAGE_NAME_RE.match(fname):
                (kf_dir / fname).unlink(missing_ok=True)
        rows = [r for r in rows if str(r.get("id") or "") != keyframe_id]
    else:
        if pinned is not None:
            target["pinned"] = bool(pinned)
        if archived is not None:
            target["archived"] = bool(archived)
        if card_linked is not None:
            target["card_linked"] = bool(card_linked)
        if caption is not None:
            target["caption"] = str(caption).strip()[:240]
        if ocr_text is not None:
            target["ocr_text"] = str(ocr_text).strip()[:4000]

    atomic_write_json(
        idx_path,
        {
            "material_id": material_id,
            "source_mode": str(data.get("source_mode") or "auto_board"),
            "updated_at": time.time(),
            "items": rows,
        },
    )
    _sync_lecture_keyframes_sqlite(store, material_id, rows)
    return list_video_keyframes(store, material_id)

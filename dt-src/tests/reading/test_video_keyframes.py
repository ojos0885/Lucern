"""Unit tests for lecture slide keyframe extraction, blur rejection, and dHash deduplication."""

from __future__ import annotations

import base64
import io
from pathlib import Path
import unittest

import numpy as np
from PIL import Image, ImageFilter

from deeptutor.reading.models import ReadingError
from deeptutor.reading.store import ReadingStore
from deeptutor.reading.video_keyframes import (
    compute_dhash_64,
    compute_laplacian_sharpness,
    dhash_hamming_distance,
    extract_video_keyframes,
    resolve_keyframe_image_path,
    save_captured_keyframe,
    select_sharp_unique_slides,
)
from deeptutor.services.storage.sqlite_conn import temporary_sqlite_directory


def _make_slide(pattern_kind: str) -> np.ndarray:
    arr = np.full((180, 320, 3), 245, dtype=np.uint8)
    if pattern_kind == "slide_a":
        # Crisp high-contrast horizontal equation bars on left half
        arr[30:42, 24:180] = 20
        arr[65:75, 24:220] = [15, 60, 150]
        arr[105:115, 24:150] = 30
    elif pattern_kind == "slide_b":
        # Distinct right-side geometric diagram + grid
        arr[25:155, 175:295] = 25
        arr[35:145, 185:285] = 240
        arr[85:95, 40:285] = [160, 40, 30]
    return arr


class TestVideoKeyframesPipeline(unittest.TestCase):
    def test_laplacian_sharpness_and_dhash_deduplication(self) -> None:
        slide_a_sharp = _make_slide("slide_a")
        pil_blur = Image.fromarray(slide_a_sharp).filter(ImageFilter.GaussianBlur(radius=6))
        slide_a_blurry = np.asarray(pil_blur, dtype=np.uint8)
        slide_b_sharp = _make_slide("slide_b")

        gray_sharp = slide_a_sharp[:, :, 0]
        gray_blur = slide_a_blurry[:, :, 0]
        self.assertGreater(
            compute_laplacian_sharpness(gray_sharp),
            compute_laplacian_sharpness(gray_blur) * 3.0,
        )

        # Stream: [t=0 blurry A, t=2 sharp A, t=12 sharp B, t=25 revisited sharp A]
        stream = [
            (0.0, slide_a_blurry),
            (2.0, slide_a_sharp),
            (12.0, slide_b_sharp),
            (25.0, slide_a_sharp),
        ]
        selected = select_sharp_unique_slides(stream, scene_threshold=10.0)
        # Should pick sharp A at t=2.0 (skipping blurry t=0.0), sharp B at t=12.0,
        # and deduplicate revisited A at t=25.0!
        self.assertEqual(len(selected), 2)
        self.assertAlmostEqual(selected[0]["timestamp"], 2.0)
        self.assertAlmostEqual(selected[1]["timestamp"], 12.0)

        h1 = compute_dhash_64(slide_a_sharp[:, :, 0])
        h2 = compute_dhash_64(slide_b_sharp[:, :, 0])
        self.assertGreater(dhash_hamming_distance(h1, h2), 8)

    def test_semantic_milestones_and_captured_frame_persistence(self) -> None:
        from deeptutor.reading.models import UnitReference

        with temporary_sqlite_directory() as tmp:
            store = ReadingStore(Path(tmp))
            mid = "a1b2c3d4e5f60001"
            manifest = store.ingest_units(
                mid,
                filename="lecture.mp4",
                units=[
                    "欢迎来到线性代数公开课，今天我们介绍特征值定义。",
                    "定理 1：实对称矩阵的特征值必为实数，下面给出证明。",
                    "总结一下今天的核心推导步骤。",
                ],
                unit="segment",
                title="Linear Algebra Lecture",
                extractor="youtube-captions",
                render_mode="video",
                unit_refs=[
                    UnitReference(locator=1, source_href="#t=1", title="00:01"),
                    UnitReference(locator=2, source_href="#t=45", title="00:45"),
                    UnitReference(locator=3, source_href="#t=130", title="02:10"),
                ],
            )

            res = extract_video_keyframes(store, manifest.material_id)
            self.assertEqual(res["source_mode"], "semantic_milestones")
            self.assertGreaterEqual(len(res["items"]), 2)

            # Capture a client board snapshot at t=46s
            buf = io.BytesIO()
            Image.fromarray(_make_slide("slide_b")).save(buf, format="PNG")
            b64 = "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

            cap_res = save_captured_keyframe(
                store,
                manifest.material_id,
                seconds=46.0,
                base64_data=b64,
                caption="定理 1 板书推导",
            )
            captured_items = [x for x in cap_res["items"] if x["kind"] == "captured"]
            self.assertEqual(len(captured_items), 1)
            self.assertTrue(captured_items[0]["image_url"].endswith(".jpg"))

            # Verify path traversal guard rejects unsafe filenames
            with self.assertRaises(ReadingError):
                resolve_keyframe_image_path(store, manifest.material_id, "../manifest.json")


if __name__ == "__main__":
    unittest.main()

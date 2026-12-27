#!/usr/bin/env python3
"""Build per-subject on-demand Lucern curriculum packs (.tar.zst) + catalog + cross-subject skeleton.

Outputs:
- ``<output_dir>/packs/<version>/lucern-pack-<subject_id>-<version>.tar.zst`` (pure data, 0 ``.py`` files)
- ``<output_dir>/atlas_catalog.json`` (``lucern.atlas_catalog.v1`` with R2 + GitHub Releases URLs & SHA-256)
- ``<output_dir>/cross_subject_skeleton.json`` (< 80 KB built-in cross-subject prerequisite skeleton)

Usage:
    python scripts/build_atlas_packs.py --output-dir dist/atlas-packs --version 1.2.5
    python scripts/build_atlas_packs.py --write-builtin-metadata --version 1.2.5
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tarfile
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from deeptutor.learning.atlas.bridge_resolver import (  # noqa: E402
    ALL_CROSS_SUBJECT_BRIDGE_SPECS,
    CANONICAL_TEN_SUBJECTS,
)
from deeptutor.learning.atlas.loader import AtlasRegistry  # noqa: E402
from deeptutor.learning.atlas.pack_manifest import (  # noqa: E402
    _EXECUTABLE_PY_EXTS,
    CurriculumPackManifest,
    _looks_like_python_file,
    bundled_pack_version,
)

DEFAULT_R2_BASE_URL = "https://packs.lucern.cc"
DEFAULT_GITHUB_REPO = "ojos0885/Lucern"
DEFAULT_VERSION = bundled_pack_version()
DEFAULT_MIN_APP_VERSION = "1.2.1"
MAX_SKELETON_BYTES = 80 * 1024

_OFFLINE_PACK_SUBDIRS: tuple[str, ...] = (
    "boss",
    "diagrams_v2",
    "feynman",
    "kaoyan_packs",
    "scenes_v1",
    "source_slices",
    "trees",
    "variants",
    "whiteboard_frames",
)

_KAOYAN_EXAM_SUBJECTS: frozenset[str] = frozenset({"u_calc", "u_linalg", "u_prob"})

_SUBJECT_ENGLISH_TOPICS: dict[str, str] = {
    "j_math": "Junior High Mathematics",
    "j_phys": "Junior High Physics",
    "j_chem": "Junior High Chemistry",
    "h_math": "High School Mathematics",
    "h_phys": "High School Physics",
    "h_chem": "High School Chemistry",
    "h_bio": "High School Biology",
    "u_calc": "University Calculus",
    "u_linalg": "University Linear Algebra",
    "u_prob": "University Probability & Statistics",
}


def _require_zstandard() -> Any:
    try:
        import zstandard  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError(
            "Building .tar.zst curriculum packs requires the 'zstandard' package. "
            "Install it with: pip install 'zstandard>=0.22.0'"
        ) from exc
    return zstandard


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _assert_clean_data_file(path: Path) -> None:
    if path.is_symlink() or os.path.islink(path):
        raise ValueError(f"Symlink forbidden in curriculum pack: {path}")
    if path.suffix.lower() in _EXECUTABLE_PY_EXTS or _looks_like_python_file(path):
        raise ValueError(f"Executable Python file forbidden in curriculum pack: {path}")


def _collect_subject_files(atlas_dir: Path, subject_id: str) -> dict[str, Path]:
    """Collect ``{archive_rel_posix: source_path}`` for one subject (pure data, 0 .py)."""
    files: dict[str, Path] = {}

    def _add_file(rel_posix: str, src: Path) -> None:
        if not src.is_file():
            return
        _assert_clean_data_file(src)
        files[rel_posix] = src

    def _add_tree(src_dir: Path, dst_prefix: str) -> None:
        if not src_dir.is_dir():
            return
        for p in sorted(src_dir.rglob("*")):
            if p.is_symlink() or os.path.islink(p):
                raise ValueError(f"Symlink forbidden in curriculum pack tree: {p}")
            if not p.is_file():
                continue
            if "__pycache__" in p.parts or p.suffix.lower() in _EXECUTABLE_PY_EXTS:
                continue
            _assert_clean_data_file(p)
            rel = p.relative_to(src_dir).as_posix()
            files[f"{dst_prefix}/{rel}"] = p

    # 1. subjects/<sid>/
    subj_dir = atlas_dir / "subjects" / subject_id
    if not (subj_dir / "curriculum_plan.json").is_file():
        raise FileNotFoundError(f"Missing subjects/{subject_id}/curriculum_plan.json under {atlas_dir}")
    _add_tree(subj_dir, f"subjects/{subject_id}")

    # 2. banks/<sid>/
    _add_tree(atlas_dir / "banks" / subject_id, f"banks/{subject_id}")

    # 3. edition_views/<sid>/
    ev_dir = atlas_dir / "edition_views" / subject_id
    if ev_dir.is_dir():
        for jp in sorted(ev_dir.glob("*.json")):
            _add_file(f"edition_views/{subject_id}/{jp.name}", jp)

    # 4. offline_packs/<subdir>/<sid>*
    offline_root = atlas_dir / "offline_packs"
    for subdir in _OFFLINE_PACK_SUBDIRS:
        sdir = offline_root / subdir
        if not sdir.is_dir():
            continue
        for candidate in sorted(sdir.iterdir()):
            if not candidate.is_file():
                continue
            name = candidate.name
            is_match = (
                name in {f"{subject_id}.jsonl.gz", f"{subject_id}.json.gz", f"{subject_id}.json", f"{subject_id}.jsonl"}
                or name.startswith(f"{subject_id}_part")
            )
            if is_match:
                _add_file(f"offline_packs/{subdir}/{name}", candidate)

    # 5. m0_micro_packs/<sid>_m0_6pack.json
    m0_file = atlas_dir / "m0_micro_packs" / f"{subject_id}_m0_6pack.json"
    if m0_file.is_file():
        _add_file(f"m0_micro_packs/{m0_file.name}", m0_file)

    # 6. exam_packs/kaoyan_exam_freq_5yr_2021_2025.json (for university math subjects)
    if subject_id in _KAOYAN_EXAM_SUBJECTS:
        exam_file = atlas_dir / "exam_packs" / "kaoyan_exam_freq_5yr_2021_2025.json"
        if exam_file.is_file():
            _add_file(f"exam_packs/{exam_file.name}", exam_file)

    return files


def _load_atlas_index(atlas_dir: Path) -> dict[str, Any]:
    idx_path = atlas_dir / "stem_atlas_index.json"
    if not idx_path.is_file():
        return {}
    raw = json.loads(idx_path.read_text(encoding="utf-8"))
    return raw.get("subjects") if isinstance(raw, dict) and isinstance(raw.get("subjects"), dict) else {}


def build_subject_pack(
    atlas_dir: Path,
    subject_id: str,
    *,
    output_packs_dir: Path,
    version: str = DEFAULT_VERSION,
    min_app_version: str = DEFAULT_MIN_APP_VERSION,
    r2_base_url: str = DEFAULT_R2_BASE_URL,
    github_base_url: str | None = None,
    compression_level: int = 10,
) -> dict[str, Any]:
    """Build one ``lucern-pack-<subject_id>-<version>.tar.zst`` archive and return its catalog entry."""
    zstd = _require_zstandard()
    index_meta = _load_atlas_index(atlas_dir).get(subject_id, {})
    plan_path = atlas_dir / "subjects" / subject_id / "curriculum_plan.json"
    plan_raw = json.loads(plan_path.read_text(encoding="utf-8"))

    name_zh = str(index_meta.get("name_zh") or plan_raw.get("name_zh") or subject_id)
    name_en = str(
        index_meta.get("name_en")
        or plan_raw.get("name_en")
        or _SUBJECT_ENGLISH_TOPICS.get(subject_id)
        or subject_id
    )
    grade_band = str(index_meta.get("grade_band") or plan_raw.get("grade_band") or "high_school")
    discipline_family = str(
        index_meta.get("discipline_family") or plan_raw.get("discipline_family") or "math"
    )
    unit_count = int(index_meta.get("unit_count") or len(plan_raw.get("units") or []))
    kc_count = int(
        index_meta.get("sub_kc_count")
        or sum(
            len(topic.get("sub_kc_ids") or [])
            for unit in (plan_raw.get("units") or [])
            for topic in (unit.get("topics") or [])
        )
    )

    files = _collect_subject_files(atlas_dir, subject_id)
    edition_files = [k for k in files if k.startswith(f"edition_views/{subject_id}/") and k.endswith(".json")]
    edition_count = len(edition_files)

    has_offline = any(k.startswith("offline_packs/") for k in files)
    m0_rel = f"m0_micro_packs/{subject_id}_m0_6pack.json"
    exam_rel = "exam_packs/kaoyan_exam_freq_5yr_2021_2025.json"

    manifest_obj = CurriculumPackManifest(
        schema_version="lucern.curriculum_pack.v1",
        pack_id=f"lucern-pack-{subject_id}",
        pack_version=version,
        title=f"{name_zh} ({name_en})",
        description=f"Lucern v{version} on-demand curriculum pack for {subject_id} ({kc_count} sub-KCs, {edition_count} textbook editions).",
        distribution_tier="dual_license",
        license_spdx="Apache-2.0 AND LicenseRef-Lucern-CN-Content",
        sha256sums_path="SHA256SUMS",
        subjects_root="subjects",
        banks_root="banks",
        subjects=[
            {
                "subject_id": subject_id,
                "title_zh": name_zh,
                "title_en": name_en,
                "grade_band": grade_band,
                "curriculum_plan_path": f"subjects/{subject_id}/curriculum_plan.json",
                "units_dir": f"subjects/{subject_id}/units",
                "bank_dir": f"banks/{subject_id}",
                "edition_views_dir": f"edition_views/{subject_id}" if edition_count > 0 else None,
                "m0_micro_pack_path": m0_rel if m0_rel in files else None,
                "exam_pack_path": exam_rel if exam_rel in files else None,
                "module_count": unit_count,
                "kc_count": kc_count,
                "edition_count": edition_count,
            }
        ],
        offline_assets={
            "root": "offline_packs" if has_offline else None,
            "feynman_dir": "offline_packs/feynman" if any(k.startswith("offline_packs/feynman/") for k in files) else None,
            "trees_dir": "offline_packs/trees" if any(k.startswith("offline_packs/trees/") for k in files) else None,
            "boss_dir": "offline_packs/boss" if any(k.startswith("offline_packs/boss/") for k in files) else None,
        },
    )
    manifest_bytes = (
        json.dumps(manifest_obj.model_dump(exclude_none=True), ensure_ascii=False, indent=2) + "\n"
    ).encode("utf-8")

    # Compute SHA256SUMS over every file in the pack (including pack_manifest.json)
    checksum_entries: list[tuple[str, str]] = [("pack_manifest.json", _sha256_bytes(manifest_bytes))]
    uncompressed_bytes = len(manifest_bytes)
    for rel_posix in sorted(files):
        src = files[rel_posix]
        checksum_entries.append((rel_posix, _sha256_file(src)))
        uncompressed_bytes += src.stat().st_size
    checksum_entries.sort(key=lambda item: item[0])
    sha256sums_bytes = "".join(f"{digest}  {rel}\n" for rel, digest in checksum_entries).encode("utf-8")
    uncompressed_bytes += len(sha256sums_bytes)

    filename = f"lucern-pack-{subject_id}-{version}.tar.zst"
    output_packs_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_packs_dir / filename

    cctx = zstd.ZstdCompressor(level=compression_level)
    with archive_path.open("wb") as raw_out:
        with cctx.stream_writer(raw_out) as zstd_out:
            with tarfile.open(fileobj=zstd_out, mode="w|") as tar:
                def _write_bytes(rel_name: str, payload: bytes) -> None:
                    info = tarfile.TarInfo(name=rel_name)
                    info.size = len(payload)
                    info.mtime = 0
                    info.mode = 0o644
                    info.uid = 0
                    info.gid = 0
                    info.uname = ""
                    info.gname = ""
                    tar.addfile(info, io.BytesIO(payload))

                _write_bytes("pack_manifest.json", manifest_bytes)
                _write_bytes("SHA256SUMS", sha256sums_bytes)
                for rel_posix in sorted(files):
                    src = files[rel_posix]
                    _assert_clean_data_file(src)
                    raw_data = src.read_bytes()
                    _write_bytes(rel_posix, raw_data)

    # Post-build integrity check: verify zero .py / symlink / traversal entries inside archive
    _verify_built_archive(archive_path)

    archive_sha256 = _sha256_file(archive_path)
    archive_size = archive_path.stat().st_size

    r2_clean = r2_base_url.rstrip("/")
    gh_clean = (
        github_base_url.rstrip("/")
        if github_base_url
        else f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/download/atlas-packs-v{version}"
    )

    return {
        "subject_id": subject_id,
        "pack_id": f"lucern-pack-{subject_id}",
        "version": version,
        "min_app_version": min_app_version,
        "name_zh": name_zh,
        "name_en": name_en,
        "grade_band": grade_band,
        "discipline_family": discipline_family,
        "filename": filename,
        "size_bytes": archive_size,
        "uncompressed_bytes": uncompressed_bytes,
        "file_count": len(checksum_entries) + 1,
        "sha256": archive_sha256,
        "r2_url": f"{r2_clean}/packs/{version}/{filename}",
        "github_url": f"{gh_clean}/{filename}",
        "kc_count": kc_count,
        "unit_count": unit_count,
        "edition_count": edition_count,
    }


def _verify_built_archive(archive_path: Path) -> None:
    zstd = _require_zstandard()
    dctx = zstd.ZstdDecompressor()
    has_manifest = False
    has_sums = False
    with archive_path.open("rb") as fh:
        with dctx.stream_reader(fh) as reader:
            with tarfile.open(fileobj=reader, mode="r|") as tar:
                for member in tar:
                    if member.issym() or member.islnk():
                        raise ValueError(f"Built archive contains forbidden link: {member.name}")
                    norm = member.name.replace("\\", "/")
                    if norm.startswith("/") or ".." in norm.split("/"):
                        raise ValueError(f"Built archive contains unsafe path: {member.name}")
                    if Path(norm).suffix.lower() in _EXECUTABLE_PY_EXTS:
                        raise ValueError(f"Built archive contains forbidden Python file: {member.name}")
                    if norm == "pack_manifest.json":
                        has_manifest = True
                    elif norm == "SHA256SUMS":
                        has_sums = True
    if not has_manifest or not has_sums:
        raise ValueError(f"Built archive missing pack_manifest.json or SHA256SUMS: {archive_path}")


_SHORT_SUBJECT_EN: dict[str, str] = {
    "j_math": "Jr Math",
    "j_phys": "Jr Physics",
    "j_chem": "Jr Chem",
    "h_math": "HS Math",
    "h_phys": "HS Physics",
    "h_chem": "HS Chem",
    "h_bio": "HS Bio",
    "u_calc": "Calculus",
    "u_linalg": "Linear Alg",
    "u_prob": "Prob & Stats",
}

_CONCEPT_EN_GLOSSARY: tuple[tuple[str, str], ...] = (
    ("微积分", "Calculus"),
    ("二重积分", "Double Integral"),
    ("反常积分", "Improper Integral"),
    ("定积分", "Definite Integral"),
    ("不定积分", "Indefinite Integral"),
    ("偏导数", "Partial Derivative"),
    ("导数", "Derivative"),
    ("极值", "Extrema"),
    ("极限", "Limit"),
    ("级数", "Series"),
    ("微分方程", "Differential Eq"),
    ("矩阵", "Matrix"),
    ("行列式", "Determinant"),
    ("特征值", "Eigenvalue"),
    ("向量", "Vector"),
    ("线性方程组", "Linear Systems"),
    ("条件概率", "Conditional Prob"),
    ("全概率", "Total Probability"),
    ("古典概型", "Classical Prob"),
    ("概率", "Probability"),
    ("排列组合", "Combinatorics"),
    ("二项式", "Binomial"),
    ("数列", "Sequence"),
    ("三角函数", "Trigonometry"),
    ("三角比", "Trig Ratios"),
    ("二次函数", "Quadratic Func"),
    ("一次函数", "Linear Func"),
    ("正比例函数", "Direct Proportion"),
    ("反比例函数", "Inverse Proportion"),
    ("指数函数", "Exponential Func"),
    ("对数", "Logarithm"),
    ("复合函数", "Composite Func"),
    ("函数", "Function"),
    ("勾股定理", "Pythagorean Thm"),
    ("相似三角形", "Similar Triangles"),
    ("圆", "Circle"),
    ("椭圆", "Ellipse"),
    ("双曲线", "Hyperbola"),
    ("抛物线", "Parabola"),
    ("方程组", "Eq Systems"),
    ("一元二次方程", "Quadratic Eq"),
    ("一元一次方程", "Linear Eq"),
    ("不等式", "Inequality"),
    ("因式分解", "Factorization"),
    ("分式", "Rational Expr"),
    ("绝对值", "Absolute Value"),
    ("科学记数法", "Sci Notation"),
    ("有理数", "Rational Numbers"),
    ("牛顿", "Newton's Law"),
    ("速度", "Velocity"),
    ("加速度", "Acceleration"),
    ("做功", "Mechanical Work"),
    ("功率", "Power"),
    ("压强", "Pressure"),
    ("浮力", "Buoyancy"),
    ("密度", "Density"),
    ("杠杆", "Lever"),
    ("欧姆定律", "Ohm's Law"),
    ("电功率", "Electric Power"),
    ("焦耳定律", "Joule's Law"),
    ("电磁感应", "EM Induction"),
    ("磁场", "Magnetic Field"),
    ("折射", "Refraction"),
    ("反射", "Reflection"),
    ("透镜", "Lens Optics"),
    ("比热容", "Specific Heat"),
    ("质量守恒", "Mass Conservation"),
    ("化学方程式", "Chemical Eq"),
    ("氧化还原", "Redox Reaction"),
    ("溶解", "Solubility"),
    ("溶液", "Solution"),
    ("pH", "pH & Acid-Base"),
    ("酸碱", "Acid-Base"),
    ("平衡", "Equilibrium"),
    ("反应速率", "Reaction Rate"),
    ("电离", "Ionization"),
    ("电池", "Electrochemistry"),
    ("物质的量", "Mole Concept"),
    ("化合价", "Valence"),
    ("元素", "Elements"),
    ("遗传", "Genetics"),
    ("光合", "Photosynthesis"),
    ("呼吸", "Cellular Resp"),
    ("细胞", "Cell Biology"),
    ("种群", "Population"),
    ("生态", "Ecology"),
)


def _derive_concise_concept_en(kc_id: str, name_zh: str) -> str:
    sid = kc_id.split(".", 1)[0]
    short_subj = _SHORT_SUBJECT_EN.get(sid, sid)
    matched: list[str] = []
    for zh_tok, en_tok in _CONCEPT_EN_GLOSSARY:
        if zh_tok in name_zh and en_tok not in matched:
            matched.append(en_tok)
            if len(matched) == 2:
                break
    if matched:
        return " & ".join(matched)
    parts = kc_id.split(".")
    code = ".".join(parts[1:3]).upper() if len(parts) >= 3 else kc_id
    return f"{short_subj} {code}"


def build_cross_subject_skeleton(atlas_dir: Path) -> dict[str, Any]:
    """Generate the built-in lightweight (< 80 KB) cross-subject skeleton across all 10 subjects."""
    reg = AtlasRegistry(v2_root=atlas_dir)
    index_meta = _load_atlas_index(atlas_dir)

    subjects_out: dict[str, dict[str, Any]] = {}
    for sid in CANONICAL_TEN_SUBJECTS:
        meta = index_meta.get(sid, {})
        ev_dir = atlas_dir / "edition_views" / sid
        ed_count = len(list(ev_dir.glob("*.json"))) if ev_dir.is_dir() else 0
        subjects_out[sid] = {
            "zh": str(meta.get("name_zh") or sid),
            "en": str(meta.get("name_en") or _SUBJECT_ENGLISH_TOPICS.get(sid) or sid),
            "band": str(meta.get("grade_band") or "high_school"),
            "fam": str(meta.get("discipline_family") or "math"),
            "units": int(meta.get("unit_count") or 0),
            "kcs": int(meta.get("sub_kc_count") or 0),
            "editions": ed_count,
        }

    referenced_kc_ids: set[str] = set()
    edges_out: list[dict[str, Any]] = []
    for spec in ALL_CROSS_SUBJECT_BRIDGE_SPECS:
        referenced_kc_ids.add(spec.source_kc_id)
        for tid in spec.target_v2_ids:
            referenced_kc_ids.add(tid)
        edges_out.append(
            {
                "id": spec.bridge_id,
                "src": spec.source_kc_id,
                "tgt": list(spec.target_v2_ids),
                "rel": "h" if spec.relation == "hard_prereq" else "s",
                "zh": spec.concept_zh,
            }
        )

    concepts_out: dict[str, dict[str, str]] = {}
    for kid in sorted(referenced_kc_ids):
        kc = reg.get_kc_or_none(kid)
        if kc is None:
            continue
        concepts_out[kid] = {
            "zh": kc.name_zh,
            "en": _derive_concise_concept_en(kid, kc.name_zh),
            "t": str(kc.tier),
        }

    payload: dict[str, Any] = {
        "schema_version": "lucern.cross_subject_skeleton.v1",
        "license_spdx": "Apache-2.0",
        "subjects": subjects_out,
        "concepts": concepts_out,
        "edges": edges_out,
    }
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) >= MAX_SKELETON_BYTES:
        raise ValueError(
            f"cross_subject_skeleton.json exceeded 80 KB budget ({len(encoded)} bytes >= {MAX_SKELETON_BYTES})"
        )
    return payload


def build_all_packs(
    *,
    atlas_dir: Path,
    output_dir: Path,
    subjects: list[str] | None = None,
    version: str = DEFAULT_VERSION,
    min_app_version: str = DEFAULT_MIN_APP_VERSION,
    r2_base_url: str = DEFAULT_R2_BASE_URL,
    github_base_url: str | None = None,
    compression_level: int = 10,
    write_builtin_metadata: bool = False,
) -> dict[str, Any]:
    target_subjects = list(subjects) if subjects else list(CANONICAL_TEN_SUBJECTS)
    output_dir.mkdir(parents=True, exist_ok=True)
    packs_dir = output_dir / "packs" / version

    pack_entries: list[dict[str, Any]] = []
    for sid in target_subjects:
        entry = build_subject_pack(
            atlas_dir,
            sid,
            output_packs_dir=packs_dir,
            version=version,
            min_app_version=min_app_version,
            r2_base_url=r2_base_url,
            github_base_url=github_base_url,
            compression_level=compression_level,
        )
        pack_entries.append(entry)

    gh_clean = (
        github_base_url.rstrip("/")
        if github_base_url
        else f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/download/atlas-packs-v{version}"
    )
    catalog: dict[str, Any] = {
        "schema_version": "lucern.atlas_catalog.v1",
        "status": "ready",
        "version": version,
        "min_app_version": min_app_version,
        "updated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "r2_base_url": r2_base_url.rstrip("/"),
        "github_base_url": gh_clean,
        "packs": pack_entries,
    }
    catalog_path = output_dir / "atlas_catalog.json"
    catalog_text = json.dumps(catalog, ensure_ascii=False, indent=2) + "\n"
    catalog_path.write_text(catalog_text, encoding="utf-8")

    skeleton = build_cross_subject_skeleton(atlas_dir)
    skeleton_text = json.dumps(skeleton, ensure_ascii=False, separators=(",", ":")) + "\n"
    skeleton_path = output_dir / "cross_subject_skeleton.json"
    skeleton_path.write_text(skeleton_text, encoding="utf-8")

    if write_builtin_metadata:
        (atlas_dir / "cross_subject_skeleton.json").write_text(skeleton_text, encoding="utf-8")
        if set(target_subjects) == set(CANONICAL_TEN_SUBJECTS):
            (atlas_dir / "atlas_catalog.json").write_text(catalog_text, encoding="utf-8")

    return {
        "catalog_path": str(catalog_path),
        "skeleton_path": str(skeleton_path),
        "skeleton_bytes": len(skeleton_text.encode("utf-8")),
        "pack_count": len(pack_entries),
        "total_compressed_bytes": sum(int(p["size_bytes"]) for p in pack_entries),
        "total_uncompressed_bytes": sum(int(p["uncompressed_bytes"]) for p in pack_entries),
        "packs": pack_entries,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--atlas-dir",
        type=Path,
        default=PROJECT_ROOT / "deeptutor" / "learning" / "atlas",
        help="Source atlas directory (default: deeptutor/learning/atlas)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "dist" / "atlas-packs",
        help="Directory to write .tar.zst packs, atlas_catalog.json, and cross_subject_skeleton.json",
    )
    parser.add_argument("--version", default=DEFAULT_VERSION, help="Pack version (e.g. 1.2.5)")
    parser.add_argument(
        "--min-app-version",
        default=DEFAULT_MIN_APP_VERSION,
        help="Minimum compatible Lucern app version",
    )
    parser.add_argument("--r2-base-url", default=DEFAULT_R2_BASE_URL)
    parser.add_argument("--github-base-url", default=None)
    parser.add_argument(
        "--subjects",
        nargs="*",
        default=None,
        help="Optional subset of subject IDs to build",
    )
    parser.add_argument("--compression-level", type=int, default=10)
    parser.add_argument(
        "--write-builtin-metadata",
        action="store_true",
        help="Also update built-in cross_subject_skeleton.json and atlas_catalog.json in atlas_dir",
    )
    args = parser.parse_args(argv)

    summary = build_all_packs(
        atlas_dir=args.atlas_dir.resolve(),
        output_dir=args.output_dir.resolve(),
        subjects=args.subjects,
        version=args.version,
        min_app_version=args.min_app_version,
        r2_base_url=args.r2_base_url,
        github_base_url=args.github_base_url,
        compression_level=args.compression_level,
        write_builtin_metadata=args.write_builtin_metadata,
    )
    print(
        f"Built {summary['pack_count']} pack(s): "
        f"{summary['total_uncompressed_bytes'] / (1024 * 1024):.2f} MB -> "
        f"{summary['total_compressed_bytes'] / (1024 * 1024):.2f} MB (.tar.zst); "
        f"skeleton={summary['skeleton_bytes']} bytes"
    )
    for p in summary["packs"]:
        print(
            f"  - {p['subject_id']:10s} {p['size_bytes'] / (1024 * 1024):5.2f} MB "
            f"(KCs={p['kc_count']}, editions={p['edition_count']}) sha256={p['sha256'][:12]}..."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

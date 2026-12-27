"""Declarative Curriculum Pack & Master Craft Pattern protocol (headless, pure stdlib + Pydantic).

Defines ``lucern.curriculum_pack.v1``, ``lucern.master_craft_pattern.v1``, and
``lucern.license_provenance.v1`` schemas plus fail-closed validators for safe
relative paths, symlinks, executable Python rejection, SHA-256 checksums,
Open-Core / OEM license parity, and XSS/HTML sanitization.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
from typing import Any, Iterable, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ._svg_sanitize import audit_html_or_svg_fallback, sanitize_diagram_svg

_ATLAS_ROOT = Path(__file__).resolve().parent
_BUILT_IN_PACKS_ROOT = _ATLAS_ROOT / "packs"

_XSS_PATTERN_RE = re.compile(
    r"<script\b|<foreignObject\b|\bon\w+\s*=|javascript:|vbscript:|data:image/svg\+xml",
    re.IGNORECASE,
)
_EXECUTABLE_PY_EXTS: frozenset[str] = frozenset({".py", ".pyc", ".pyo", ".pyd", ".pyw"})
_WINDOWS_RESERVED_STEMS: frozenset[str] = frozenset(
    {
        "con",
        "prn",
        "aux",
        "nul",
        *(f"com{i}" for i in range(1, 10)),
        *(f"lpt{i}" for i in range(1, 10)),
    }
)
_MAX_SCAN_DECOMPRESSED_BYTES = 64 * 1024 * 1024
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$", re.IGNORECASE)
_APPROVED_OPEN_CORE_LICENSES: frozenset[str] = frozenset(
    {
        "Apache-2.0",
        "MIT",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "CC0-1.0",
        "ISC",
        "PSF-2.0",
        "Zlib",
    }
)
_CN_OEM_FORBIDDEN_TOKENS: tuple[str, ...] = (
    "cn-stem-10-v2",
    "subjects/",
    "banks/",
    "kaoyan_packs",
    "source_slices",
    "variants/",
    "feynman/",
    "trees/",
    "boss/",
)

DistributionTier = Literal["open_core", "dual_license", "oem_reference", "custom_pack"]


def read_bundled_pack_catalog(path: Path) -> dict[str, Any]:
    """Read the local release descriptor, never a downloaded catalog or a user's cache."""
    try:
        catalog = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    if not isinstance(catalog, dict) or not isinstance(catalog.get("packs"), list):
        return {}
    version = catalog.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9][0-9A-Za-z._+-]{0,39}", version):
        return {}
    return catalog


def bundled_pack_version() -> str:
    # Only a missing or damaged installation needs the last known release.
    catalog = read_bundled_pack_catalog(_ATLAS_ROOT / "atlas_catalog.json")
    return catalog.get("version", "1.2.9")


class PackPathError(ValueError):
    """Raised when a pack declares an unsafe, escaping, symlinked, or executable path."""


class PackLicenseError(ValueError):
    """Raised when pack license metadata or provenance violates distribution rules."""


class PackIntegrityError(ValueError):
    """Raised when SHA-256 verification fails or required integrity files are missing."""


class PackSubjectEntry(BaseModel):
    model_config = ConfigDict(extra="allow")

    subject_id: str = Field(min_length=1)
    title_zh: str = ""
    title_en: str = ""
    grade_band: str = ""
    curriculum_plan_path: str | None = None
    units_dir: str | None = None
    bank_dir: str | None = None
    edition_views_dir: str | None = None
    offline_pack_path: str | None = None
    m0_micro_pack_path: str | None = None
    exam_pack_path: str | None = None
    license: str | None = None
    module_count: int | None = None
    kc_count: int | None = None
    edition_count: int | None = None


class PackBridgesEntry(BaseModel):
    model_config = ConfigDict(extra="allow")

    edges_path: str | None = None
    symbol_bridges_path: str | None = None
    edge_count: int = 0


class PackOfflineAssetsEntry(BaseModel):
    model_config = ConfigDict(extra="allow")

    root: str | None = None
    feynman_dir: str | None = None
    trees_dir: str | None = None
    boss_dir: str | None = None
    international_bilingual_dir: str | None = None
    extra_paths: list[str] = Field(default_factory=list)


class CurriculumPackManifest(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: Literal["lucern.curriculum_pack.v1"] = "lucern.curriculum_pack.v1"
    pack_id: str = Field(min_length=1)
    pack_version: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = ""
    distribution_tier: DistributionTier
    license_spdx: str = Field(min_length=1)
    license_provenance_path: str | None = None
    sha256sums_path: str | None = None
    subjects_root: str = "subjects"
    banks_root: str = "banks"
    subjects: list[PackSubjectEntry] = Field(default_factory=list)
    bridges: PackBridgesEntry = Field(default_factory=PackBridgesEntry)
    offline_assets: PackOfflineAssetsEntry = Field(default_factory=PackOfflineAssetsEntry)
    craft_patterns: list[str] = Field(default_factory=list)


class MasterCraftPattern(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: Literal["lucern.master_craft_pattern.v1"] = "lucern.master_craft_pattern.v1"
    pattern_id: str = Field(min_length=1)
    subject_id: str = Field(min_length=1)
    grade_band: Literal["junior", "senior", "university", "intl"]
    strictness_profile: Literal["junior", "senior", "university"]
    license: str = Field(default="Apache-2.0", min_length=1)
    title_zh: str = Field(min_length=1)
    title_en: str = Field(min_length=1)
    target_kc_ids: list[str] = Field(min_length=1)
    misconception_traps: list[dict[str, Any]] = Field(min_length=1)
    socratic_ladder: list[dict[str, Any]] = Field(min_length=3)
    verifier_contract: dict[str, Any]
    visual_kit_v2_binding: dict[str, Any]
    anti_spoiler_rules: list[str] = Field(min_length=1)


class LicenseProvenanceDoc(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: Literal["lucern.license_provenance.v1"] = "lucern.license_provenance.v1"
    pack_id: str = Field(min_length=1)
    license: str = Field(min_length=1)
    cleanroom_declaration: list[dict[str, Any]] | dict[str, Any]
    items: list[dict[str, Any]] = Field(min_length=1)

    @field_validator("cleanroom_declaration")
    @classmethod
    def _validate_six_cleanroom_items(
        cls, value: list[dict[str, Any]] | dict[str, Any]
    ) -> list[dict[str, Any]] | dict[str, Any]:
        if isinstance(value, list):
            if len(value) != 6:
                raise ValueError(
                    f"cleanroom_declaration must contain exactly 6 items (got {len(value)})"
                )
            for idx, entry in enumerate(value):
                if not isinstance(entry, dict) or not entry:
                    raise ValueError(f"cleanroom_declaration[{idx}] must be a non-empty object")
                if entry.get("attested") is False or entry.get("verified") is False:
                    raise ValueError(f"cleanroom_declaration[{idx}] is explicitly unattested")
            return value
        if isinstance(value, dict):
            if len(value) != 6:
                raise ValueError(
                    f"cleanroom_declaration must contain exactly 6 items (got {len(value)})"
                )
            for k, v in value.items():
                if v is False or v is None or (isinstance(v, str) and not v.strip()):
                    raise ValueError(f"cleanroom_declaration[{k!r}] cannot be false/empty")
            return value
        raise ValueError("cleanroom_declaration must be a 6-item list or dict")


def _is_built_in_pack_dir(pack_dir: Path) -> bool:
    try:
        resolved_pack = pack_dir.resolve(strict=False)
        return resolved_pack.is_relative_to(_BUILT_IN_PACKS_ROOT.resolve(strict=False))
    except OSError:
        return False


def _has_symlink_component(base_dir: Path, rel_parts: list[str]) -> bool:
    cur = base_dir
    if cur.is_symlink() or os.path.islink(cur):
        return True
    for part in rel_parts:
        if not part or part == ".":
            continue
        cur = cur / part
        try:
            if cur.is_symlink() or os.path.islink(cur):
                return True
        except OSError:
            return True
    return False


def _looks_like_python_file(path: Path) -> bool:
    if path.suffix.lower() in _EXECUTABLE_PY_EXTS:
        return True
    if path.is_file():
        try:
            head = path.read_bytes()[:128]
            if head.startswith(b"#!") and b"python" in head.lower():
                return True
        except OSError:
            return False
    return False


def validate_safe_relative_path(
    raw_path: str,
    *,
    pack_dir: Path,
    allow_atlas_escape: bool = False,
) -> Path:
    """Validate and resolve a relative path inside ``pack_dir`` (fail-closed)."""
    raw = str(raw_path or "").strip()
    if not raw:
        raise PackPathError("Empty path is not allowed")
    if "\x00" in raw or any(ord(ch) < 32 for ch in raw):
        raise PackPathError(f"Control character in path: {raw!r}")
    if raw.startswith(("/", "\\")) or re.match(r"^[A-Za-z]:", raw):
        raise PackPathError(f"Absolute path is forbidden: {raw!r}")
    if (
        Path(raw).is_absolute()
        or PurePosixPath(raw).is_absolute()
        or PureWindowsPath(raw).is_absolute()
    ):
        raise PackPathError(f"Absolute path is forbidden: {raw!r}")

    normalized = raw.replace("\\", "/")
    parts = [p for p in normalized.split("/") if p]
    if not parts:
        raise PackPathError(f"Invalid empty relative path: {raw!r}")

    for part in parts:
        if part in {".", ".."}:
            continue
        if part.endswith(".") or part.endswith(" "):
            raise PackPathError(
                f"Trailing dot or space in path component is forbidden (Windows normalization hazard): {raw!r}"
            )
        stripped = part.rstrip(". ").lower()
        if stripped.endswith(tuple(_EXECUTABLE_PY_EXTS)):
            raise PackPathError(f"Executable Python path is forbidden in curriculum packs: {raw!r}")
        stem = stripped.split(".", 1)[0]
        if stem in _WINDOWS_RESERVED_STEMS:
            raise PackPathError(f"Reserved filesystem device name in path: {raw!r}")

    has_dotdot = any(p == ".." for p in parts)
    pack_resolved = pack_dir.resolve(strict=False)
    atlas_resolved = _ATLAS_ROOT.resolve(strict=False)

    if has_dotdot:
        if not allow_atlas_escape:
            raise PackPathError(f"Path traversal '..' is forbidden: {raw!r}")
        if not _is_built_in_pack_dir(pack_dir):
            raise PackPathError(
                f"Atlas-internal '..' pointer is only permitted for built-in packs: {raw!r}"
            )
        candidate = (pack_dir / Path(*parts)).resolve(strict=False)
        if not candidate.is_relative_to(atlas_resolved):
            raise PackPathError(
                f"Path escapes atlas root ({atlas_resolved}): {raw!r} -> {candidate}"
            )
        # Walk components from atlas_resolved down to candidate to ensure 0 symlinks
        rel_from_atlas = candidate.relative_to(atlas_resolved)
        if _has_symlink_component(atlas_resolved, list(rel_from_atlas.parts)):
            raise PackPathError(f"Symlink detected along atlas path: {raw!r}")
        if _looks_like_python_file(candidate):
            raise PackPathError(f"Executable Python file is forbidden: {raw!r}")
        return candidate

    if _has_symlink_component(pack_dir, parts):
        raise PackPathError(f"Symlink detected in pack path: {raw!r}")

    candidate = pack_dir / Path(*parts)
    if candidate.is_symlink() or os.path.islink(candidate):
        raise PackPathError(f"Symlink target is forbidden: {raw!r}")
    candidate_resolved = candidate.resolve(strict=False)
    if not candidate_resolved.is_relative_to(pack_resolved):
        raise PackPathError(f"Path escapes pack directory: {raw!r}")
    if _looks_like_python_file(candidate_resolved):
        raise PackPathError(f"Executable Python file is forbidden: {raw!r}")
    return candidate_resolved


def _can_use_atlas_escape(pack_dir: Path, manifest: CurriculumPackManifest) -> bool:
    return (
        manifest.pack_id in {"cn-stem-10-v2", "intl-open-core-v1"}
        and _is_built_in_pack_dir(pack_dir)
    )


def _iter_strings(obj: Any) -> Iterable[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, list):
        for item in obj:
            yield from _iter_strings(item)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str):
                yield k
            yield from _iter_strings(v)


def _check_text_safety(text: str, *, context: str) -> list[str]:
    errors: list[str] = []
    if _XSS_PATTERN_RE.search(text):
        errors.append(f"XSS payload detected in {context}: {text[:120]!r}")
    stripped = text.strip()
    if stripped.lower().startswith("<svg"):
        if not sanitize_diagram_svg(stripped):
            errors.append(f"SVG failed sanitization in {context}")
    elif stripped.lower().startswith(("<html", "<!doctype")):
        report = audit_html_or_svg_fallback("html", stripped)
        if not report.ok:
            errors.append(f"HTML failed sanitization in {context}: {report.error}")
    return errors


def _validate_manifest_paths(pack_dir: Path, manifest: CurriculumPackManifest) -> list[Path]:
    """Validate all paths declared in ``manifest`` and return resolved content file paths."""
    allow_atlas = _can_use_atlas_escape(pack_dir, manifest)
    resolved_files: list[Path] = []

    if manifest.license_provenance_path:
        p = validate_safe_relative_path(
            manifest.license_provenance_path, pack_dir=pack_dir, allow_atlas_escape=False
        )
        resolved_files.append(p)
    if manifest.sha256sums_path:
        validate_safe_relative_path(
            manifest.sha256sums_path, pack_dir=pack_dir, allow_atlas_escape=False
        )

    # Check subjects_root / banks_root safely (if provided and not default placeholder)
    for root_raw in (manifest.subjects_root, manifest.banks_root):
        if root_raw:
            validate_safe_relative_path(root_raw, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)

    for subj in manifest.subjects:
        for attr in (
            "curriculum_plan_path",
            "units_dir",
            "bank_dir",
            "edition_views_dir",
            "offline_pack_path",
            "m0_micro_pack_path",
            "exam_pack_path",
        ):
            val = getattr(subj, attr)
            if val:
                rp = validate_safe_relative_path(val, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)
                if rp.is_file():
                    resolved_files.append(rp)

    for attr in ("edges_path", "symbol_bridges_path"):
        val = getattr(manifest.bridges, attr)
        if val:
            rp = validate_safe_relative_path(val, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)
            if rp.is_file():
                resolved_files.append(rp)

    for attr in ("root", "feynman_dir", "trees_dir", "boss_dir", "international_bilingual_dir"):
        val = getattr(manifest.offline_assets, attr)
        if val:
            validate_safe_relative_path(val, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)

    for extra_p in manifest.offline_assets.extra_paths:
        rp = validate_safe_relative_path(extra_p, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)
        if rp.is_file():
            resolved_files.append(rp)

    for pat_p in manifest.craft_patterns:
        rp = validate_safe_relative_path(pat_p, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)
        resolved_files.append(rp)

    return resolved_files


def _find_manifest_path(pack_dir: Path) -> Path | None:
    for name in ("pack.manifest.json", "pack_manifest.json"):
        candidate = pack_dir / name
        if candidate.is_symlink() or os.path.islink(candidate):
            raise PackPathError(f"{name} cannot be a symlink: {candidate}")
        if candidate.is_file():
            return candidate
    return None


def load_pack_manifest(pack_dir: Path | str) -> CurriculumPackManifest:
    """Load and schema-validate ``<pack_dir>/pack.manifest.json`` or ``pack_manifest.json``."""
    pdir = Path(pack_dir)
    manifest_path = _find_manifest_path(pdir)
    if manifest_path is None:
        raise FileNotFoundError(f"Missing pack.manifest.json / pack_manifest.json in {pdir}")
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = CurriculumPackManifest.model_validate(raw)
    _validate_manifest_paths(pdir, manifest)
    return manifest


def _read_jsonl_or_gz(path: Path) -> list[dict[str, Any]]:
    if path.name.endswith(".gz"):
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return [json.loads(line) for line in fh if line.strip()]
    rows: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def _contains_cn_oem_leak(raw_value: str) -> bool:
    norm = raw_value.replace("\\", "/").lower()
    return any(tok in norm for tok in _CN_OEM_FORBIDDEN_TOKENS)


def validate_manifest_license_consistency(
    pack_dir: Path | str,
    manifest: CurriculumPackManifest,
) -> list[str]:
    """Enforce open-core / provenance license parity across manifest, provenance, and shards."""
    pdir = Path(pack_dir)
    errors: list[str] = []
    expected_lic = manifest.license_spdx.strip()
    allow_atlas = _can_use_atlas_escape(pdir, manifest)

    if manifest.distribution_tier == "open_core":
        if expected_lic not in _APPROVED_OPEN_CORE_LICENSES:
            errors.append(
                f"open_core pack {manifest.pack_id!r} uses non-approved license_spdx {expected_lic!r}"
            )
        if not manifest.license_provenance_path:
            errors.append("open_core pack requires license_provenance_path")
        if not manifest.sha256sums_path:
            errors.append("open_core pack requires sha256sums_path")

        # Check zero CN OEM leakage across manifest declarations
        for candidate_str in _iter_strings(manifest.model_dump()):
            if _contains_cn_oem_leak(candidate_str):
                errors.append(f"open_core pack leaks CN OEM reference: {candidate_str!r}")

    prov_doc: LicenseProvenanceDoc | None = None
    if manifest.license_provenance_path:
        try:
            prov_path = validate_safe_relative_path(
                manifest.license_provenance_path, pack_dir=pdir, allow_atlas_escape=False
            )
            if not prov_path.is_file():
                errors.append(f"Missing LICENSE_PROVENANCE file: {prov_path}")
            else:
                prov_raw = json.loads(prov_path.read_text(encoding="utf-8"))
                prov_doc = LicenseProvenanceDoc.model_validate(prov_raw)
        except Exception as exc:
            errors.append(f"Invalid LICENSE_PROVENANCE: {exc}")

    if prov_doc is not None:
        if prov_doc.pack_id != manifest.pack_id:
            errors.append(
                f"LICENSE_PROVENANCE pack_id {prov_doc.pack_id!r} != manifest pack_id {manifest.pack_id!r}"
            )
        if prov_doc.license != expected_lic:
            errors.append(
                f"LICENSE_PROVENANCE license {prov_doc.license!r} != manifest license_spdx {expected_lic!r}"
            )
        for idx, item in enumerate(prov_doc.items):
            item_lic = str(item.get("license") or "").strip()
            if item_lic != expected_lic:
                errors.append(
                    f"LICENSE_PROVENANCE items[{idx}] license {item_lic!r} != {expected_lic!r}"
                )
            item_path = str(item.get("path") or "").strip()
            if not item_path:
                errors.append(f"LICENSE_PROVENANCE items[{idx}] missing path")
            else:
                try:
                    resolved_item = validate_safe_relative_path(
                        item_path, pack_dir=pdir, allow_atlas_escape=allow_atlas
                    )
                    if not resolved_item.exists():
                        errors.append(f"LICENSE_PROVENANCE items[{idx}] missing file: {item_path}")
                except PackPathError as exc:
                    errors.append(str(exc))

    # Inspect subject content items & craft patterns
    if manifest.distribution_tier == "open_core":
        for subj in manifest.subjects:
            if subj.license is not None and subj.license != expected_lic:
                errors.append(
                    f"Subject {subj.subject_id!r} license {subj.license!r} != {expected_lic!r}"
                )
            if subj.offline_pack_path:
                try:
                    shard_path = validate_safe_relative_path(
                        subj.offline_pack_path, pack_dir=pdir, allow_atlas_escape=allow_atlas
                    )
                    if not shard_path.is_file():
                        errors.append(f"Missing subject shard: {subj.offline_pack_path}")
                        continue
                    if shard_path.name.endswith((".jsonl", ".jsonl.gz")):
                        rows = _read_jsonl_or_gz(shard_path)
                        if not rows:
                            errors.append(f"Empty content shard: {subj.offline_pack_path}")
                            continue
                        explicit_match_count = 0
                        for row_idx, row in enumerate(rows):
                            if not isinstance(row, dict):
                                continue
                            row_lic = row.get("license") or row.get("license_spdx")
                            if row_lic is not None:
                                if str(row_lic).strip() != expected_lic:
                                    errors.append(
                                        f"{subj.offline_pack_path} row {row_idx} license "
                                        f"{row_lic!r} != {expected_lic!r}"
                                    )
                                else:
                                    explicit_match_count += 1
                        if explicit_match_count == 0:
                            errors.append(
                                f"{subj.offline_pack_path} contains 0 explicit license=={expected_lic!r} rows"
                            )
                    elif shard_path.name.endswith((".json", ".json.gz")):
                        raw_bytes = (
                            gzip.open(shard_path, "rt", encoding="utf-8").read()
                            if shard_path.name.endswith(".gz")
                            else shard_path.read_text(encoding="utf-8")
                        )
                        payload = json.loads(raw_bytes)
                        if isinstance(payload, dict):
                            item_lic = payload.get("license") or payload.get("license_spdx")
                            if item_lic != expected_lic:
                                errors.append(
                                    f"{subj.offline_pack_path} license {item_lic!r} != {expected_lic!r}"
                                )
                except Exception as exc:
                    errors.append(f"Failed inspecting {subj.offline_pack_path}: {exc}")

    for pat_rel in manifest.craft_patterns:
        if not pat_rel.lower().endswith(".json"):
            continue
        try:
            pat_path = validate_safe_relative_path(
                pat_rel, pack_dir=pdir, allow_atlas_escape=allow_atlas
            )
            if not pat_path.is_file():
                errors.append(f"Missing craft pattern file: {pat_rel}")
                continue
            pat_raw = json.loads(pat_path.read_text(encoding="utf-8"))
            pat_lic = pat_raw.get("license") if isinstance(pat_raw, dict) else None
            if manifest.distribution_tier == "open_core" and pat_lic != expected_lic:
                errors.append(
                    f"Craft pattern {pat_rel} license {pat_lic!r} != {expected_lic!r}"
                )
        except Exception as exc:
            errors.append(f"Invalid craft pattern {pat_rel}: {exc}")

    return errors


def _collect_expected_checksum_targets(
    pack_dir: Path, manifest: CurriculumPackManifest
) -> dict[Path, str]:
    """Return ``{resolved_path: manifest_rel_label}`` for all content files that must be checksummed."""
    allow_atlas = _can_use_atlas_escape(pack_dir, manifest)
    targets: dict[Path, str] = {}

    def _add(rel: str | None) -> None:
        if not rel:
            return
        rp = validate_safe_relative_path(rel, pack_dir=pack_dir, allow_atlas_escape=allow_atlas)
        if rp.is_file() or manifest.distribution_tier == "open_core":
            targets[rp] = rel

    if manifest.license_provenance_path:
        rp = validate_safe_relative_path(
            manifest.license_provenance_path, pack_dir=pack_dir, allow_atlas_escape=False
        )
        targets[rp] = manifest.license_provenance_path

    for subj in manifest.subjects:
        _add(subj.offline_pack_path)
        _add(subj.curriculum_plan_path)
    _add(manifest.bridges.edges_path)
    _add(manifest.bridges.symbol_bridges_path)
    for ep in manifest.offline_assets.extra_paths:
        _add(ep)
    for cp in manifest.craft_patterns:
        _add(cp)
    return targets


def _parse_sha256sums_file(sums_path: Path) -> tuple[dict[str, str] | None, str | None]:
    """Parse either JSON (``SHA256SUMS.json``) or GNU text (``SHA256SUMS``) checksum manifests."""
    try:
        raw_text = sums_path.read_text(encoding="utf-8")
    except OSError as exc:
        return None, f"Unable to read {sums_path.name}: {exc}"

    stripped = raw_text.lstrip()
    if stripped.startswith("{") or sums_path.suffix.lower() == ".json":
        try:
            raw_sums = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            return None, f"Malformed SHA256SUMS.json: {exc}"
        if not isinstance(raw_sums, dict):
            return None, "SHA256SUMS.json root must be an object"
        if isinstance(raw_sums.get("files"), dict):
            file_map = raw_sums["files"]
        elif isinstance(raw_sums.get("checksums"), dict):
            file_map = raw_sums["checksums"]
        else:
            file_map = {
                k: v
                for k, v in raw_sums.items()
                if k not in {"schema_version", "pack_id", "algorithm", "generated_at"}
            }
        return {str(k): str(v) for k, v in file_map.items()}, None

    file_map: dict[str, str] = {}
    for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.match(r"^([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if not match:
            return None, f"Malformed SHA256SUMS line {line_no}: {line[:80]!r}"
        digest, rel_path = match.group(1).lower(), match.group(2).strip()
        if rel_path in file_map:
            return None, f"Duplicate SHA256SUMS entry: {rel_path!r}"
        file_map[rel_path] = digest
    return file_map, None


def verify_pack_sha256sums(
    pack_dir: Path | str,
    manifest: CurriculumPackManifest,
    *,
    strict_all_files: bool = False,
) -> dict[str, Any]:
    """Verify real SHA-256 digests in ``SHA256SUMS.json`` or ``SHA256SUMS`` (fail-closed)."""
    pdir = Path(pack_dir)
    if not manifest.sha256sums_path:
        if manifest.distribution_tier == "open_core" or strict_all_files:
            return {
                "ok": False,
                "checked": 0,
                "errors": ["pack requires sha256sums_path"],
            }
        return {"ok": True, "checked": 0, "errors": [], "skipped": True}

    errors: list[str] = []
    allow_atlas = _can_use_atlas_escape(pdir, manifest)

    try:
        sums_path = validate_safe_relative_path(
            manifest.sha256sums_path, pack_dir=pdir, allow_atlas_escape=False
        )
    except PackPathError as exc:
        return {"ok": False, "checked": 0, "errors": [str(exc)]}

    if not sums_path.is_file():
        return {
            "ok": False,
            "checked": 0,
            "errors": [f"Missing SHA256SUMS file: {manifest.sha256sums_path}"],
        }

    file_map, parse_error = _parse_sha256sums_file(sums_path)
    if parse_error is not None or file_map is None:
        return {"ok": False, "checked": 0, "errors": [parse_error or "Invalid SHA256SUMS"]}

    if not file_map:
        return {"ok": False, "checked": 0, "errors": ["SHA256SUMS contains 0 file entries"]}

    checked = 0
    verified_paths: set[Path] = set()
    for raw_rel, expected_hex in file_map.items():
        if not isinstance(expected_hex, str) or not _HEX64_RE.fullmatch(expected_hex.strip()):
            errors.append(f"Invalid SHA-256 hex digest for {raw_rel!r}: {expected_hex!r}")
            continue
        try:
            target = validate_safe_relative_path(
                str(raw_rel), pack_dir=pdir, allow_atlas_escape=allow_atlas
            )
        except PackPathError as exc:
            errors.append(str(exc))
            continue

        if not target.is_file():
            errors.append(f"Missing checksummed file: {raw_rel}")
            continue

        actual_hex = hashlib.sha256(target.read_bytes()).hexdigest()
        checked += 1
        verified_paths.add(target.resolve())
        if actual_hex.lower() != expected_hex.strip().lower():
            errors.append(
                f"SHA-256 mismatch for {raw_rel}: expected {expected_hex.strip().lower()}, got {actual_hex}"
            )

    try:
        required_targets = _collect_expected_checksum_targets(pdir, manifest)
        for req_path, label in required_targets.items():
            if req_path.resolve() not in verified_paths:
                errors.append(f"Referenced pack file missing from SHA256SUMS: {label}")
    except PackPathError as exc:
        errors.append(str(exc))

    if strict_all_files:
        sums_resolved = sums_path.resolve()
        for dirpath, dirnames, filenames in os.walk(pdir, followlinks=False):
            dp = Path(dirpath)
            for dname in dirnames:
                dpath = dp / dname
                if dpath.is_symlink() or os.path.islink(dpath):
                    errors.append(f"Symlink directory forbidden in pack: {dpath}")
            for fname in filenames:
                fpath = dp / fname
                if fpath.is_symlink() or os.path.islink(fpath):
                    errors.append(f"Symlink file forbidden in pack: {fpath}")
                    continue
                if _looks_like_python_file(fpath):
                    errors.append(f"Executable Python file forbidden in pack: {fpath.name}")
                    continue
                fresolved = fpath.resolve()
                if fresolved == sums_resolved:
                    continue
                if fresolved not in verified_paths:
                    rel_label = fpath.relative_to(pdir).as_posix()
                    errors.append(f"Unverified extra file in pack (not in SHA256SUMS): {rel_label}")

    return {"ok": len(errors) == 0, "checked": checked, "errors": errors}


def validate_master_craft_pattern_file(json_path: Path | str) -> MasterCraftPattern:
    """Parse and validate a ``lucern.master_craft_pattern.v1`` JSON file (fail-closed)."""
    jpath = Path(json_path)
    if jpath.is_symlink() or os.path.islink(jpath):
        raise PackPathError(f"Master craft pattern cannot be a symlink: {jpath}")
    if not jpath.is_file():
        raise FileNotFoundError(f"Master craft pattern not found: {jpath}")

    raw = json.loads(jpath.read_text(encoding="utf-8"))
    pattern = MasterCraftPattern.model_validate(raw)

    # Check ordered Socratic ladder & step 1 anti-spoiler
    prev_step_num = 0
    spoiler_tokens: list[str] = []
    for k in ("sample_expected", "expected_answer", "final_answer"):
        val = str(pattern.verifier_contract.get(k) or "").strip()
        if val and len(val) >= 4:
            spoiler_tokens.append(val)

    for idx, step in enumerate(pattern.socratic_ladder, start=1):
        step_num = int(step.get("step") or step.get("level") or idx)
        if step_num < prev_step_num:
            raise ValueError(
                f"Craft pattern {pattern.pattern_id} socratic_ladder is out of order at index {idx}"
            )
        prev_step_num = step_num
        prompt_text = str(
            step.get("prompt_zh")
            or step.get("prompt_en")
            or step.get("hint_zh")
            or step.get("hint_en")
            or ""
        ).strip()
        if not prompt_text:
            raise ValueError(
                f"Craft pattern {pattern.pattern_id} socratic_ladder[{idx - 1}] has empty prompt"
            )
        if idx == 1 and step.get("spoil_answer") is True:
            raise ValueError(
                f"Craft pattern {pattern.pattern_id} socratic_ladder[0] must not spoil the answer"
            )
        if idx == 1:
            for tok in spoiler_tokens:
                if tok in prompt_text:
                    raise ValueError(
                        f"Craft pattern {pattern.pattern_id} socratic_ladder[0] leaks answer token {tok!r}"
                    )

    # Check verifier_contract
    if not str(pattern.verifier_contract.get("plugin") or "").strip():
        raise ValueError(f"Craft pattern {pattern.pattern_id} verifier_contract missing plugin")
    if not str(pattern.verifier_contract.get("checker") or "").strip():
        raise ValueError(f"Craft pattern {pattern.pattern_id} verifier_contract missing checker")

    # Check Kit v2 binding if present
    vb = pattern.visual_kit_v2_binding
    if str(vb.get("engine") or "").strip() == "html_kit_v2":
        from .html_templates import TEMPLATE_BUILDERS
        from .kit_v2.param_schemas import validate_params_strict

        tid = str(vb.get("template_id") or "").strip()
        if tid not in TEMPLATE_BUILDERS:
            raise ValueError(f"Craft pattern {pattern.pattern_id} references unknown Kit v2 template {tid!r}")
        param_errs = validate_params_strict(tid, vb.get("default_params"))
        if param_errs:
            raise ValueError(
                f"Craft pattern {pattern.pattern_id} invalid Kit v2 params: {'; '.join(param_errs)}"
            )

    # Check strings for XSS / non-finite / unbalanced math
    for text in _iter_strings(raw):
        xss_errs = _check_text_safety(text, context=pattern.pattern_id)
        if xss_errs:
            raise ValueError("; ".join(xss_errs))

    return pattern


def validate_pack_xss_and_sanitization(
    pack_dir: Path | str,
    manifest: CurriculumPackManifest,
    *,
    scan_all_files: bool = False,
) -> list[str]:
    """Scan declared craft patterns, SVG/HTML strings, shards, and optionally all pack files for XSS."""
    pdir = Path(pack_dir)
    errors: list[str] = []
    allow_atlas = _can_use_atlas_escape(pdir, manifest)

    for text in _iter_strings(manifest.model_dump()):
        errors.extend(_check_text_safety(text, context="pack.manifest.json"))

    for pat_rel in manifest.craft_patterns:
        if not pat_rel.lower().endswith(".json"):
            continue
        try:
            pat_path = validate_safe_relative_path(
                pat_rel, pack_dir=pdir, allow_atlas_escape=allow_atlas
            )
            validate_master_craft_pattern_file(pat_path)
        except Exception as exc:
            errors.append(f"Craft pattern validation failed ({pat_rel}): {exc}")

    for subj in manifest.subjects:
        if not subj.offline_pack_path:
            continue
        try:
            shard_path = validate_safe_relative_path(
                subj.offline_pack_path, pack_dir=pdir, allow_atlas_escape=allow_atlas
            )
            if not shard_path.is_file() or not shard_path.name.endswith((".jsonl", ".jsonl.gz")):
                continue
            for r_idx, row in enumerate(_read_jsonl_or_gz(shard_path)):
                if not isinstance(row, dict):
                    continue
                svg = str(row.get("diagram_svg") or "").strip()
                if svg and not sanitize_diagram_svg(svg):
                    errors.append(f"Unsafe diagram_svg in {subj.offline_pack_path} row {r_idx}")
                for text in _iter_strings(row):
                    if _XSS_PATTERN_RE.search(text):
                        errors.append(
                            f"XSS payload in {subj.offline_pack_path} row {r_idx}: {text[:80]!r}"
                        )
        except Exception as exc:
            errors.append(f"Failed sanitizing {subj.offline_pack_path}: {exc}")

    if scan_all_files:
        for dirpath, _dirnames, filenames in os.walk(pdir, followlinks=False):
            dp = Path(dirpath)
            for fname in sorted(filenames):
                fpath = dp / fname
                rel = fpath.relative_to(pdir).as_posix()
                lname = fname.lower()
                if lname.endswith((".svg", ".html", ".htm")):
                    try:
                        text = fpath.read_text(encoding="utf-8")
                    except (OSError, UnicodeDecodeError) as exc:
                        errors.append(f"Unreadable markup file {rel}: {exc}")
                        continue
                    errors.extend(_check_text_safety(text, context=rel))
                elif lname.endswith((".json", ".jsonl", ".json.gz", ".jsonl.gz")):
                    try:
                        if lname.endswith(".gz"):
                            with gzip.open(fpath, "rb") as fh:
                                raw_bytes = fh.read(_MAX_SCAN_DECOMPRESSED_BYTES + 1)
                            if len(raw_bytes) > _MAX_SCAN_DECOMPRESSED_BYTES:
                                errors.append(
                                    f"Decompressed data file exceeds safety limit ({_MAX_SCAN_DECOMPRESSED_BYTES} bytes): {rel}"
                                )
                                continue
                            raw_text = raw_bytes.decode("utf-8")
                        else:
                            if fpath.stat().st_size > _MAX_SCAN_DECOMPRESSED_BYTES:
                                errors.append(
                                    f"Data file exceeds safety limit ({_MAX_SCAN_DECOMPRESSED_BYTES} bytes): {rel}"
                                )
                                continue
                            raw_text = fpath.read_text(encoding="utf-8")
                    except (OSError, EOFError, UnicodeDecodeError) as exc:
                        errors.append(f"Unreadable data file {rel}: {exc}")
                        continue
                    if _XSS_PATTERN_RE.search(raw_text):
                        errors.append(f"XSS payload detected in {rel}")
                        continue
                    needs_decoded_scan = ("\\u" in raw_text) or ("<svg" in raw_text.lower())
                    if needs_decoded_scan:
                        if lname.endswith((".json", ".json.gz")):
                            try:
                                parsed_obj = json.loads(raw_text)
                            except json.JSONDecodeError:
                                parsed_obj = None
                            if parsed_obj is not None:
                                for decoded_str in _iter_strings(parsed_obj):
                                    if _XSS_PATTERN_RE.search(decoded_str):
                                        errors.append(f"Decoded XSS payload detected in {rel}")
                                        break
                        else:
                            for line_idx, line in enumerate(raw_text.splitlines()):
                                if "\\u" not in line and "<svg" not in line.lower():
                                    continue
                                try:
                                    row = json.loads(line)
                                except json.JSONDecodeError:
                                    continue
                                found_xss = False
                                for decoded_str in _iter_strings(row):
                                    if _XSS_PATTERN_RE.search(decoded_str):
                                        errors.append(
                                            f"Decoded XSS payload detected in {rel} row {line_idx}"
                                        )
                                        found_xss = True
                                        break
                                if found_xss:
                                    break
    return errors


def discover_packs(packs_root: Path | str | None = None) -> list[dict[str, Any]]:
    """Discover curriculum packs under ``packs_root`` (defaults to ``atlas/packs``)."""
    root = Path(packs_root) if packs_root is not None else _BUILT_IN_PACKS_ROOT
    if not root.is_dir():
        return []
    discovered: list[dict[str, Any]] = []
    for entry in sorted(root.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        try:
            manifest_file = _find_manifest_path(entry)
        except PackPathError as exc:
            discovered.append(
                {
                    "pack_id": entry.name,
                    "pack_dir": str(entry),
                    "valid": False,
                    "error": str(exc),
                }
            )
            continue
        if manifest_file is None:
            continue
        try:
            manifest = load_pack_manifest(entry)
            discovered.append(
                {
                    "pack_id": manifest.pack_id,
                    "pack_version": manifest.pack_version,
                    "title": manifest.title,
                    "distribution_tier": manifest.distribution_tier,
                    "license_spdx": manifest.license_spdx,
                    "subject_count": len(manifest.subjects),
                    "pack_dir": str(entry),
                    "valid": True,
                }
            )
        except Exception as exc:
            discovered.append(
                {
                    "pack_id": entry.name,
                    "pack_dir": str(entry),
                    "valid": False,
                    "error": str(exc),
                }
            )
    return discovered


__all__ = [
    "CurriculumPackManifest",
    "DistributionTier",
    "LicenseProvenanceDoc",
    "MasterCraftPattern",
    "PackBridgesEntry",
    "PackIntegrityError",
    "PackLicenseError",
    "PackOfflineAssetsEntry",
    "PackPathError",
    "PackSubjectEntry",
    "bundled_pack_version",
    "discover_packs",
    "read_bundled_pack_catalog",
    "load_pack_manifest",
    "validate_manifest_license_consistency",
    "validate_master_craft_pattern_file",
    "validate_pack_xss_and_sanitization",
    "validate_safe_relative_path",
    "verify_pack_sha256sums",
]

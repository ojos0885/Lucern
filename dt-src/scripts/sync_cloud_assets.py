#!/usr/bin/env python3
"""Pure-stdlib cloud & local forge asset hydration and CI verification CLI (v0.95-B1).

Exit codes (Blueprint §8.3):
  0: Success (idempotent 0-diff; ``pending_cloud_wave`` entries allowed)
  2: Invalid CLI arguments or explicit ``--source-root`` / required source missing
  3: Hash / schema validation failure (``file_sha256``, ``envelope_sha256``,
     ``feature_schema_hash``, or canonical ``sha256`` mismatch)
  4: License firewall violation (AGPL/GPL or un-isolated CC-BY-SA-4.0 fulltext)
  5: Content quality violation (malformed JSONL, KaTeX spaced math / control-char
     corruption, raw LaTeX in ``spoken_narration_zh``, sanitized-empty SVG, or
     missing ``frames[]``)
  6: Repo hygiene / size violation (shard > 2,097,152 B or ``.gguf``/``.opus`` binary)
"""

from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import gzip
import hashlib
import html
import io
import json
from pathlib import Path
import re
import ssl
import sys
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import zipfile

MAX_SHARD_BYTES = 2_097_152  # 2.0 MiB
MAX_HUB_BYTES = 131_072      # 128 KiB
MAX_ENVELOPE_BYTES = 49_152  # 48 KiB
REPO_BASELINE_HEAD = "06b974ef"

DEFAULT_REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST_RELPATH = "dt-src/deeptutor/learning/atlas/offline_packs/asset_sync_manifest.json"
OFFLINE_PACKS_RELPATH = "dt-src/deeptutor/learning/atlas/offline_packs"

_SUPPORTED_HUB_SCHEMAS = frozenset(
    {
        "lucern.model_hub_capabilities.v1",
        "lucern.model_hub_capabilities.v2",
        "lucern.model_hub_capabilities.v3",
    }
)

_FORBIDDEN_LICENSE_RE = re.compile(r"\b(?:A?GPL(?:-[0-9.]+)?)\b", re.IGNORECASE)
_FULLTEXT_KEYS = frozenset({"fulltext", "chapter_text", "raw_text", "book_text", "body", "markdown"})
_CONTROL_CHAR_CORRUPTION_RE = re.compile(r"[\t\r\b\f\a\v]|\n(?:eq\b|otin\b|u\b|abla\b|ewline\b)")
_CURRENCY_NON_MATH_OPS_RE = re.compile(r"[\\^_{}=<>|()\[\]±×÷·+\-*/:'%]")
_RAW_LATEX_SPOKEN_RE = re.compile(r"\$|\\[A-Za-z]+")
_PARAM_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_CTRL_LATEX_REPAIR_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\n(?=eq\b|otin\b|u\b|abla\b|ewline\b)"), r"\\n"),
    (re.compile(r"\t(?=ext\b|heta\b|imes\b|an\b|au\b|o\b|riangle\b|op\b)"), r"\\t"),
    (re.compile(r"\r(?=ho\b|ight\b|angle\b)"), r"\\r"),
    (re.compile(r"\f(?=rac\b|orall\b)"), r"\\f"),
    (re.compile(r"\x08(?=egin\b|eta\b|ar\b|inom\b|matrix\b|f\b)"), r"\\b"),
)


class AssetSyncError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().lower()


def _canonical_json_sha256(data: dict[str, Any]) -> str:
    payload = {k: v for k, v in data.items() if k != "sha256"}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().lower()


def _compute_envelope_sha256(env: dict[str, Any]) -> str:
    """Match ``calibrator_bus.schema.compute_envelope_sha256``."""
    payload = {
        "calibrator_id": env["calibrator_id"],
        "feature_schema_hash": env["feature_schema_hash"],
        "task_type": env["task_type"],
        "auxiliary_params": env.get("auxiliary_params", {}),
        "fallback_defaults": env["fallback_defaults"],
        "models": env["models"],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest().lower()


def _directory_merkle_sha256(directory: Path) -> tuple[str, int, int]:
    """Compute deterministic SHA-256 over sorted ``*.jsonl.gz`` shard hashes."""
    files = sorted(p for p in directory.glob("*.jsonl.gz") if p.is_file())
    if not files:
        return "", 0, 0
    entries: list[str] = []
    total_bytes = 0
    total_records = 0
    for f in files:
        raw = f.read_bytes()
        total_bytes += len(raw)
        entries.append(f"{f.name}:{len(raw)}:{_sha256_bytes(raw)}")
        with gzip.open(io.BytesIO(raw), "rt", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    total_records += 1
    digest = _sha256_bytes("\n".join(entries).encode("utf-8"))
    return digest, total_bytes, total_records


def _looks_like_currency_prose(inner: str, *, is_tight: bool = False) -> bool:
    s = inner.strip()
    if not s or not s[0].isdigit():
        return False
    if _CURRENCY_NON_MATH_OPS_RE.search(s):
        return False
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)+", s):
        return False
    if is_tight and not re.search(r"[\u4e00-\u9fff]", s):
        return False
    return bool(re.search(r"[\s\u4e00-\u9fff]", s))


def find_spaced_inline_math(text: str) -> list[str]:
    """Black-box detector for spaced ``$ ... $`` inline math spans."""
    raw = str(text or "")
    if "$" not in raw:
        return []
    hits: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        if raw.startswith("```", i):
            end = raw.find("```", i + 3)
            i = (end + 3) if end != -1 else (i + 3)
            continue
        if raw[i] == "`":
            k = 1
            while i + k < n and raw[i + k] == "`":
                k += 1
            fence = "`" * k
            end = raw.find(fence, i + k)
            if end != -1 and "\n" not in raw[i + k : end]:
                i = end + k
                continue
            i += k
            continue
        if raw[i] == "\\" and i + 1 < n:
            i += 2
            continue
        if raw.startswith("$$", i):
            j = i + 2
            end_d = -1
            while j < n:
                if raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if raw.startswith("$$", j):
                    end_d = j
                    break
                j += 1
            i = (end_d + 2) if end_d != -1 else (i + 2)
            continue
        if raw[i] == "$":
            j = i + 1
            closed = -1
            while j < n and raw[j] != "\n":
                if raw[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if raw[j] == "`":
                    break
                if raw[j] == "$":
                    if j + 1 < n and raw[j + 1] == "$":
                        break
                    closed = j
                    break
                j += 1
            if closed == -1:
                i += 1
                continue
            inner = raw[i + 1 : closed]
            trimmed = inner.strip()
            next_ch = raw[closed + 1] if closed + 1 < n else ""
            if (
                not trimmed
                or (next_ch.isdigit() and not re.search(r"[\\^_]", trimmed))
                or _looks_like_currency_prose(inner, is_tight=(inner == trimmed))
            ):
                i += 1
                continue
            if inner != trimmed:
                hits.append(raw[i : closed + 1])
            i = closed + 1
            continue
        i += 1
    return hits


def _strip_backticks_inside_math(text: str) -> str:
    """Strip stray backtick characters accidentally emitted inside ``$...$`` spans."""
    if "$" not in text or "`" not in text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == "\\" and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
            continue
        if text[i] == "$" and not text.startswith("$$", i):
            j = i + 1
            closed = -1
            while j < n and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "$":
                    if j + 1 < n and text[j + 1] == "$":
                        break
                    closed = j
                    break
                j += 1
            if closed != -1:
                inner = text[i + 1 : closed]
                if "`" in inner and (
                    "\\" in inner or "=" in inner or "^" in inner or "_" in inner
                ):
                    inner = inner.replace("`", "")
                out.append("$" + inner + "$")
                i = closed + 1
                continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _tighten_spaced_inline_math(text: str) -> str:
    """Tighten ``$ expr $`` -> ``$expr$`` without touching code fences or currency."""
    if "$" not in text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text.startswith("```", i):
            end = text.find("```", i + 3)
            if end == -1:
                out.append(text[i:])
                break
            out.append(text[i : end + 3])
            i = end + 3
            continue
        if text[i] == "`":
            k = 1
            while i + k < n and text[i + k] == "`":
                k += 1
            fence = "`" * k
            end = text.find(fence, i + k)
            if end != -1 and "\n" not in text[i + k : end]:
                out.append(text[i : end + k])
                i = end + k
                continue
            out.append(text[i : i + k])
            i += k
            continue
        if text[i] == "\\" and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
            continue
        if text.startswith("$$", i):
            j = i + 2
            end_d = -1
            while j < n:
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text.startswith("$$", j):
                    end_d = j
                    break
                j += 1
            if end_d == -1:
                out.append("$$")
                i += 2
            else:
                out.append(text[i : end_d + 2])
                i = end_d + 2
            continue
        if text[i] == "$":
            j = i + 1
            closed = -1
            while j < n and text[j] != "\n":
                if text[j] == "\\" and j + 1 < n:
                    j += 2
                    continue
                if text[j] == "`":
                    break
                if text[j] == "$":
                    if j + 1 < n and text[j + 1] == "$":
                        break
                    closed = j
                    break
                j += 1
            if closed == -1:
                out.append("$")
                i += 1
                continue
            inner = text[i + 1 : closed]
            trimmed = inner.strip()
            next_ch = text[closed + 1] if closed + 1 < n else ""
            if (
                not trimmed
                or (next_ch.isdigit() and not re.search(r"[\\^_]", trimmed))
                or _looks_like_currency_prose(inner, is_tight=(inner == trimmed))
            ):
                out.append("$")
                i += 1
                continue
            out.append(f"${trimmed}$")
            i = closed + 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def repair_katex_text(text: str) -> str:
    """Repair unescaped control-char LaTeX escapes and spaced ``$ ... $`` during hydration."""
    s = str(text)
    for pat, repl in _CTRL_LATEX_REPAIR_PATTERNS:
        s = pat.sub(repl, s)
    s = _strip_backticks_inside_math(s)
    s = _tighten_spaced_inline_math(s)
    return s


def repair_record_katex(obj: Any) -> Any:
    if isinstance(obj, str):
        return repair_katex_text(obj)
    if isinstance(obj, list):
        return [repair_record_katex(item) for item in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k == "spoken_narration_zh" and isinstance(v, str):
                cleaned = re.sub(r" {2,}", " ", v.replace("\t", " ").replace("\r", " "))
                out[k] = cleaned
            else:
                out[k] = repair_record_katex(v)
        return out
    return obj


def sanitize_diagram_svg(raw_svg: str) -> str:
    """Mirror ``step_scaffold_runtime._sanitize_diagram_svg`` (exempt W3C xmlns, reject XSS)."""
    s = str(raw_svg or "").strip()
    if not s:
        return ""
    if not re.match(r"^<svg\b[\s\S]*</svg>$", s, re.IGNORECASE):
        return ""
    decoded = html.unescape(s)
    for probe in (s, decoded):
        url_probe = _W3C_SVG_XMLNS_RE.sub("", probe)
        if re.search(
            r"<script\b|<foreignObject\b|\bon\w+\s*=|javascript:|vbscript:|data:image/svg\+xml|https?://",
            url_probe,
            re.IGNORECASE,
        ):
            return ""
        for m in re.finditer(r"<(?:set|animate\w*)\b([^>]*)>", probe, re.IGNORECASE):
            attrs = m.group(1)
            if re.search(
                r"""\battributeName\s*=\s*(?:['"])?\s*(?:on\w+|(?:xlink:)?href)\b""",
                attrs,
                re.IGNORECASE,
            ):
                return ""
    return s


def _validate_katex_and_narration_tree(
    obj: Any,
    *,
    asset_id: str,
    row_idx: int,
    path: str = "",
) -> None:
    if isinstance(obj, str):
        if _CONTROL_CHAR_CORRUPTION_RE.search(obj):
            raise AssetSyncError(
                5,
                f"[{asset_id}] row {row_idx} {path}: control-char LaTeX corruption detected.",
            )
        spaced = find_spaced_inline_math(obj)
        if spaced:
            raise AssetSyncError(
                5,
                f"[{asset_id}] row {row_idx} {path}: spaced inline math detected: {spaced[0]!r}",
            )
        if path.endswith(".spoken_narration_zh") or path == "spoken_narration_zh":
            if _RAW_LATEX_SPOKEN_RE.search(obj):
                raise AssetSyncError(
                    5,
                    f"[{asset_id}] row {row_idx} {path}: raw LaTeX in spoken_narration_zh.",
                )
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            _validate_katex_and_narration_tree(
                item, asset_id=asset_id, row_idx=row_idx, path=f"{path}[{i}]"
            )
    elif isinstance(obj, dict):
        for k, v in obj.items():
            child = f"{path}.{k}" if path else str(k)
            _validate_katex_and_narration_tree(
                v, asset_id=asset_id, row_idx=row_idx, path=child
            )


def _check_license_firewall(license_str: str, *, asset_id: str) -> None:
    if _FORBIDDEN_LICENSE_RE.search(str(license_str or "")):
        raise AssetSyncError(4, f"[{asset_id}] Forbidden AGPL/GPL license detected: {license_str!r}")


def _validate_source_slice_row(row: dict[str, Any], *, asset_id: str, row_idx: int) -> None:
    lic = str(row.get("license") or row.get("license_spdx") or "")
    if lic:
        _check_license_firewall(lic, asset_id=asset_id)
    for k in row:
        if str(k).lower() in _FULLTEXT_KEYS and str(row.get(k) or "").strip():
            raise AssetSyncError(
                4,
                f"[{asset_id}] row {row_idx}: fulltext field {k!r} not allowed in pointer-only source_slices.",
            )


def _validate_diagram_v2_row(row: dict[str, Any], *, asset_id: str, row_idx: int) -> None:
    raw_svg = str(row.get("svg_template") or row.get("diagram_svg") or row.get("svg") or "").strip()
    if not raw_svg:
        raise AssetSyncError(5, f"[{asset_id}] row {row_idx}: missing diagram SVG template.")
    merged: dict[str, str] = {
        str(pk): str(pk)
        for pk in (row.get("param_keys") or [])
        if str(pk).strip()
    }
    params = row.get("sample_params_0") or row.get("params") or {}
    if isinstance(params, dict):
        for k, v in params.items():
            merged[str(k)] = str(v)
    rendered = raw_svg
    for k, v in merged.items():
        rendered = rendered.replace("{" + str(k) + "}", str(v))
    probe = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", "", rendered, flags=re.IGNORECASE)
    while True:
        updated = re.sub(r"\\[A-Za-z]+\{[^{}]*\}", "", probe)
        updated = re.sub(r"[_^]\{[^{}]*\}", "", updated)
        if updated == probe:
            break
        probe = updated
    if _PARAM_PLACEHOLDER_RE.search(probe):
        raise AssetSyncError(5, f"[{asset_id}] row {row_idx}: unresolved {{param_key}} in SVG.")
    if not sanitize_diagram_svg(rendered):
        raise AssetSyncError(5, f"[{asset_id}] row {row_idx}: SVG sanitized to empty.")


def _validate_whiteboard_row(row: dict[str, Any], *, asset_id: str, row_idx: int) -> None:
    frames = row.get("frames")
    if not isinstance(frames, list) or not frames:
        raise AssetSyncError(5, f"[{asset_id}] row {row_idx}: missing non-empty frames[].")
    for frame in frames:
        if isinstance(frame, dict) and isinstance(frame.get("spoken_narration_zh"), str):
            raw_spoken = frame["spoken_narration_zh"]
            frame["spoken_narration_zh"] = re.sub(
                r" {2,}", " ", raw_spoken.replace("\t", " ").replace("\r", " ")
            )


def _validate_hydrated_rows(
    rows: list[dict[str, Any]],
    *,
    asset_id: str,
    kind: str,
) -> None:
    for idx, row in enumerate(rows):
        lic = str(row.get("license") or row.get("license_spdx") or "")
        if lic:
            _check_license_firewall(lic, asset_id=asset_id)
        if kind == "source_slices":
            _validate_source_slice_row(row, asset_id=asset_id, row_idx=idx)
        elif kind in {"variants", "kaoyan_bilingual", "international_bilingual"}:
            _validate_katex_and_narration_tree(row, asset_id=asset_id, row_idx=idx)
        elif kind == "diagrams_v2":
            _validate_diagram_v2_row(row, asset_id=asset_id, row_idx=idx)
        elif kind == "whiteboard_frames":
            _validate_whiteboard_row(row, asset_id=asset_id, row_idx=idx)
            _validate_katex_and_narration_tree(row, asset_id=asset_id, row_idx=idx)


def _gzip_deterministic(raw_bytes: bytes) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", compresslevel=9, mtime=0) as gz:
        gz.write(raw_bytes)
    return buf.getvalue()


def _shard_subject_rows(
    sid: str,
    rows: list[dict[str, Any]],
    *,
    force_part_suffix: bool,
    max_bytes: int = MAX_SHARD_BYTES,
) -> dict[str, bytes]:
    """Deterministically serialize and shard a subject's JSONL rows to <= ``max_bytes``."""
    encoded_lines = [
        (json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        for r in rows
    ]
    if not encoded_lines:
        return {}
    full_gz = _gzip_deterministic(b"".join(encoded_lines))
    if len(full_gz) <= max_bytes and not force_part_suffix:
        return {f"{sid}.jsonl.gz": full_gz}
    if len(full_gz) <= max_bytes and force_part_suffix:
        return {f"{sid}_part01.jsonl.gz": full_gz}

    shards: dict[str, bytes] = {}
    part_num = 1
    idx = 0
    n = len(encoded_lines)
    while idx < n:
        # Grow chunk greedily using binary search on line count so compressed size <= max_bytes
        lo, hi = 1, n - idx
        best_count = 1
        best_gz: bytes | None = None
        while lo <= hi:
            mid = (lo + hi) // 2
            cand_gz = _gzip_deterministic(b"".join(encoded_lines[idx : idx + mid]))
            if len(cand_gz) <= max_bytes:
                best_count = mid
                best_gz = cand_gz
                lo = mid + 1
            else:
                hi = mid - 1
        if best_gz is None:
            best_gz = _gzip_deterministic(encoded_lines[idx])
            if len(best_gz) > max_bytes:
                raise AssetSyncError(6, f"Single record in {sid} exceeds {max_bytes} bytes.")
            best_count = 1
        shards[f"{sid}_part{part_num:02d}.jsonl.gz"] = best_gz
        part_num += 1
        idx += best_count
    return shards


def _load_jsonl_text(text: str, *, asset_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise AssetSyncError(5, f"[{asset_id}] malformed JSONL at line {lineno}: {exc}") from exc
        if not isinstance(obj, dict):
            raise AssetSyncError(5, f"[{asset_id}] non-object JSONL row at line {lineno}.")
        rows.append(obj)
    return rows


def _unpack_source_payload(path: Path, *, inline_key: str = "verified_jsonl_gz_b64", asset_id: str) -> list[dict[str, Any]]:
    """Unpack ``.jsonl``, ``.jsonl.gz``, ``.zip``, or ``raw_results/*.json`` (``inline_payloads_gz_b64``)."""
    if not path.is_file():
        raise AssetSyncError(2, f"[{asset_id}] missing source file: {path}")
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        return _load_jsonl_text(path.read_text(encoding="utf-8"), asset_id=asset_id)
    if path.name.endswith(".jsonl.gz"):
        raw = gzip.decompress(path.read_bytes()).decode("utf-8")
        return _load_jsonl_text(raw, asset_id=asset_id)
    if suffix == ".json":
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            raise AssetSyncError(5, f"[{asset_id}] malformed JSON in {path}: {exc}") from exc
        inline = data.get("inline_payloads_gz_b64") if isinstance(data, dict) else None
        if not isinstance(inline, dict) or inline_key not in inline:
            raise AssetSyncError(2, f"[{asset_id}] {path} missing inline_payloads_gz_b64[{inline_key!r}].")
        raw_gz = base64.b64decode(inline[inline_key])
        raw_txt = gzip.decompress(raw_gz).decode("utf-8")
        return _load_jsonl_text(raw_txt, asset_id=asset_id)
    if suffix == ".zip":
        rows: list[dict[str, Any]] = []
        with zipfile.ZipFile(path, "r") as zf:
            for member in sorted(zf.namelist()):
                if member.endswith(".jsonl"):
                    rows.extend(_load_jsonl_text(zf.read(member).decode("utf-8"), asset_id=asset_id))
                elif member.endswith(".jsonl.gz"):
                    txt = gzip.decompress(zf.read(member)).decode("utf-8")
                    rows.extend(_load_jsonl_text(txt, asset_id=asset_id))
        return rows
    raise AssetSyncError(2, f"[{asset_id}] unsupported source archive format: {path}")


def _verify_calibrator_envelope(raw_bytes: bytes, *, asset_id: str) -> tuple[dict[str, Any], str, str, str, int]:
    if len(raw_bytes) > MAX_ENVELOPE_BYTES:
        raise AssetSyncError(6, f"[{asset_id}] envelope size {len(raw_bytes)} > {MAX_ENVELOPE_BYTES} B.")
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise AssetSyncError(3, f"[{asset_id}] invalid JSON envelope: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") != "lucern.calibrator.envelope.v1":
        raise AssetSyncError(3, f"[{asset_id}] invalid envelope schema_version.")
    recorded_sha = str(data.get("sha256") or "").strip().lower()
    try:
        expected_sha = _compute_envelope_sha256(data)
    except KeyError as exc:
        raise AssetSyncError(3, f"[{asset_id}] envelope missing required field {exc}") from exc
    if not recorded_sha or recorded_sha != expected_sha:
        raise AssetSyncError(3, f"[{asset_id}] envelope_sha256 mismatch: {recorded_sha} != {expected_sha}")
    fhash = str(data.get("feature_schema_hash") or "").strip().lower()
    if len(fhash) != 64:
        raise AssetSyncError(3, f"[{asset_id}] invalid feature_schema_hash.")
    n_samples = int(data.get("n_samples") or 0)
    if not n_samples:
        metrics = data.get("metrics") if isinstance(data.get("metrics"), dict) else {}
        n_samples = int(metrics.get("n_samples") or data.get("sample_count") or 0)
    return data, _sha256_bytes(raw_bytes), recorded_sha, fhash, n_samples


def _verify_model_hub(raw_bytes: bytes, *, asset_id: str) -> tuple[dict[str, Any], str, str, int]:
    if len(raw_bytes) > MAX_HUB_BYTES:
        raise AssetSyncError(6, f"[{asset_id}] hub size {len(raw_bytes)} > {MAX_HUB_BYTES} B.")
    try:
        data = json.loads(raw_bytes.decode("utf-8"))
    except Exception as exc:
        raise AssetSyncError(3, f"[{asset_id}] invalid Model Hub JSON: {exc}") from exc
    if not isinstance(data, dict) or data.get("schema_version") not in _SUPPORTED_HUB_SCHEMAS:
        raise AssetSyncError(3, f"[{asset_id}] unsupported Model Hub schema_version.")
    recorded_sha = str(data.get("sha256") or "").strip().lower()
    expected_sha = _canonical_json_sha256(data)
    if not recorded_sha or recorded_sha != expected_sha:
        raise AssetSyncError(3, f"[{asset_id}] Model Hub canonical sha256 mismatch.")
    return data, _sha256_bytes(raw_bytes), recorded_sha, int(data.get("models_count") or len(data.get("models") or {}))


def _scan_hygiene_no_binaries(root: Path) -> None:
    if not root.exists():
        return
    for p in root.rglob("*"):
        if p.is_file() and p.suffix.lower() in {".gguf", ".opus", ".bin", ".safetensors"}:
            raise AssetSyncError(6, f"Forbidden Tier-3 binary in Git workspace: {p}")


def _verify_repo_directory_shards(
    target_dir: Path,
    *,
    asset_id: str,
    kind: str,
    expected_file_sha256: str | None,
) -> tuple[str, int, int]:
    _scan_hygiene_no_binaries(target_dir)
    if not target_dir.is_dir():
        raise AssetSyncError(2, f"[{asset_id}] missing hydrated directory: {target_dir}")
    files = sorted(target_dir.glob("*.jsonl.gz"))
    if not files:
        raise AssetSyncError(2, f"[{asset_id}] no .jsonl.gz shards in {target_dir}")
    for f in files:
        sz = f.stat().st_size
        if sz > MAX_SHARD_BYTES:
            raise AssetSyncError(6, f"[{asset_id}] shard {f.name} size {sz} > {MAX_SHARD_BYTES} B.")
        try:
            txt = gzip.decompress(f.read_bytes()).decode("utf-8")
        except Exception as exc:
            raise AssetSyncError(5, f"[{asset_id}] corrupt gzip in {f.name}: {exc}") from exc
        rows = _load_jsonl_text(txt, asset_id=f"{asset_id}:{f.name}")
        _validate_hydrated_rows(rows, asset_id=asset_id, kind=kind)
    merkle, total_bytes, total_records = _directory_merkle_sha256(target_dir)
    if expected_file_sha256 and merkle != expected_file_sha256:
        raise AssetSyncError(3, f"[{asset_id}] shard file_sha256 mismatch: {merkle} != {expected_file_sha256}")
    return merkle, total_bytes, total_records


def _build_default_registry(source_root: Path | None = None) -> list[dict[str, Any]]:
    diag_primary = "s2e_multimodal_v3_and_classroom/diagram_svg_pack_2e_merged.jsonl"
    diag_fallback = "s2d_diagrams_and_vl_v2/diagram_svg_pack_2_verified.jsonl"
    diag_sub = (
        diag_primary
        if source_root is None or (source_root / diag_primary).is_file()
        else diag_fallback
    )

    wb_primary = "s2e_multimodal_v3_and_classroom/whiteboard_lesson_frames_1212_complete.jsonl"
    wb_fallback = "s2d_diagrams_and_vl_v2/whiteboard_lesson_frames_1212.jsonl"
    wb_sub = (
        wb_primary
        if source_root is None or (source_root / wb_primary).is_file()
        else wb_fallback
    )

    kaoyan_subpaths = [
        "s2c_content_v2_3b/wave_outputs/wave3b_1_kaoyan_verified.jsonl",
        "s2d_open_core_and_sprint/kaoyan_660_traps_300.jsonl",
        "s2d_open_core_and_sprint/kaoyan_step0_trees_180.jsonl",
        "s2d_open_core_and_sprint/kaoyan_multi_method_cards_500.jsonl",
    ]

    intl_subpaths = ["s2d_open_core_and_sprint/open_core_intl_pack_v1.jsonl"]
    intl_wb_opt = "s2e_multimodal_v3_and_classroom/whiteboard_intl_280_en.jsonl"
    if source_root is None or (source_root / intl_wb_opt).is_file():
        intl_subpaths.append(intl_wb_opt)

    return [
        {
            "asset_id": "s2d_ocr_bucket_calibrator_v7",
            "tier": 1,
            "wave": "Stage 2D-OCR v7",
            "kind": "calibrator_envelope",
            "target_relpath": "dt-src/deeptutor/reading/ocr_bucket_calibrator.json",
            "forge_relpath": "gpu_runs/s2d_diagrams_and_vl_v2/ocr_envelope_v7_s2d.json",
            "source_subpath": "s2d_diagrams_and_vl_v2/ocr_envelope_v7_s2d.json",
            "license": "MIT",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2c_2a_offloading_calibrator_v2",
            "tier": 1,
            "wave": "Stage 2C-2A #7 V2",
            "kind": "calibrator_envelope",
            "target_relpath": "dt-src/deeptutor/services/practice/offloading_guard_calibrator.json",
            "forge_relpath": "gpu_runs/s2c_models_v2/offloading_envelope_v2_s2c.json",
            "source_subpath": "s2c_models_v2/offloading_envelope_v2_s2c.json",
            "license": "MIT",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2c_model_hub_capabilities_v3",
            "tier": 1,
            "wave": "Stage 2C Model Hub v3",
            "kind": "model_hub",
            "target_relpath": "dt-src/deeptutor/services/config/model_hub_capabilities.json",
            "forge_relpath": "gpu_runs/model_hub_capabilities_v3.json",
            "source_subpath": "model_hub_capabilities_v3.json",
            "license": "MIT",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2c_5_source_slice_refs",
            "tier": 2,
            "wave": "Stage 2C-5",
            "kind": "source_slices",
            "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/source_slices/",
            "forge_relpath": "gpu_runs/s2c_ecosystem/source_slice_refs.jsonl",
            "source_subpath": "s2c_ecosystem/source_slice_refs.jsonl",
            "license": "CC-BY-4.0+Apache-2.0 (12 CC-BY-SA-4.0 fulltext isolated externally)",
            "attribution_isolated": True,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2c_3b_variants",
            "tier": 2,
            "wave": "Stage 2C-3B",
            "kind": "variants",
            "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/variants/",
            "forge_relpath": "gpu_runs/s2c_content_v2_3b/wave_outputs/wave3b_2_hmp_verified.jsonl+raw_results/wave3b_3_hcb_v1_result.json",
            "source_subpaths": [
                "s2c_content_v2_3b/wave_outputs/wave3b_2_hmp_verified.jsonl",
                "s2c_content_v2_3b/raw_results/wave3b_3_hcb_v1_result.json",
            ],
            "license": "Apache-2.0",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2d_a1_diagrams_v2",
            "tier": 2,
            "wave": "Stage 2D-A1",
            "kind": "diagrams_v2",
            "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/diagrams_v2/",
            "forge_relpath": f"gpu_runs/{diag_sub}",
            "source_subpath": diag_sub,
            "license": "MIT",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2d_a3_whiteboard_frames_1212",
            "tier": 2,
            "wave": "Stage 2D-A3",
            "kind": "whiteboard_frames",
            "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/whiteboard_frames/",
            "forge_relpath": f"gpu_runs/{wb_sub}",
            "source_subpath": wb_sub,
            "license": "MIT",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2c_3b_kaoyan_bilingual",
            "tier": 2,
            "wave": "Stage 2C-3B Kaoyan",
            "kind": "kaoyan_bilingual",
            "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/kaoyan_packs/",
            "forge_relpath": "gpu_runs/" + "+".join(kaoyan_subpaths),
            "source_subpaths": kaoyan_subpaths,
            "license": "Apache-2.0",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
        {
            "asset_id": "s2d_b_international_bilingual",
            "tier": 2,
            "wave": "Stage 2D-B",
            "kind": "international_bilingual",
            "target_relpath": "dt-src/deeptutor/learning/atlas/offline_packs/international_bilingual/",
            "forge_relpath": "gpu_runs/" + "+".join(intl_subpaths),
            "source_subpaths": intl_subpaths,
            "license": "MIT",
            "attribution_isolated": False,
            "default_b1_hydrate": True,
        },
    ]


def _fetch_remote_manifest(url: str) -> dict[str, Any]:
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise AssetSyncError(2, f"--manifest-url must use https:// (got {parsed.scheme!r})")
    ctx = ssl.create_default_context()
    try:
        with urllib.request.urlopen(url, timeout=15.0, context=ctx) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        raise AssetSyncError(2, f"Failed to fetch manifest from {url}: {exc}") from exc


def _check_mode(
    *,
    repo_root: Path,
    tiers: set[int],
    asset_filter: set[str] | None,
) -> int:
    _scan_hygiene_no_binaries(repo_root / OFFLINE_PACKS_RELPATH)
    manifest_path = repo_root / MANIFEST_RELPATH
    if not manifest_path.is_file():
        raise AssetSyncError(2, f"Missing manifest: {manifest_path}")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise AssetSyncError(3, f"Corrupt manifest JSON: {exc}") from exc

    entries = manifest.get("entries")
    if not isinstance(entries, list) or not entries:
        raise AssetSyncError(3, "Manifest missing entries[].")

    kind_by_id = {spec["asset_id"]: spec["kind"] for spec in _build_default_registry()}
    checked = 0
    for entry in entries:
        if not isinstance(entry, dict):
            raise AssetSyncError(3, "Invalid manifest entry object.")
        asset_id = str(entry.get("asset_id") or "")
        tier = int(entry.get("tier") or 0)
        if tier not in tiers:
            continue
        if asset_filter and asset_id not in asset_filter:
            continue

        lic = str(entry.get("license") or "")
        _check_license_firewall(lic, asset_id=asset_id)
        status = str(entry.get("status") or "")
        if status == "pending_cloud_wave":
            checked += 1
            continue
        if status != "hydrated":
            raise AssetSyncError(3, f"[{asset_id}] unexpected status: {status!r}")

        target_path = repo_root / str(entry.get("target_relpath") or "")
        kind = kind_by_id.get(asset_id, "")
        if kind == "calibrator_envelope":
            if not target_path.is_file():
                raise AssetSyncError(2, f"[{asset_id}] missing file: {target_path}")
            raw = target_path.read_bytes()
            _, file_sha, env_sha, fhash, _ = _verify_calibrator_envelope(raw, asset_id=asset_id)
            if file_sha != entry.get("file_sha256"):
                raise AssetSyncError(3, f"[{asset_id}] file_sha256 mismatch.")
            if env_sha != entry.get("envelope_sha256"):
                raise AssetSyncError(3, f"[{asset_id}] envelope_sha256 mismatch.")
            if fhash != entry.get("feature_schema_hash"):
                raise AssetSyncError(3, f"[{asset_id}] feature_schema_hash mismatch.")
        elif kind == "model_hub":
            if not target_path.is_file():
                raise AssetSyncError(2, f"[{asset_id}] missing file: {target_path}")
            raw = target_path.read_bytes()
            _, file_sha, env_sha, _ = _verify_model_hub(raw, asset_id=asset_id)
            if file_sha != entry.get("file_sha256"):
                raise AssetSyncError(3, f"[{asset_id}] file_sha256 mismatch.")
            if env_sha != entry.get("envelope_sha256"):
                raise AssetSyncError(3, f"[{asset_id}] envelope_sha256 mismatch.")
        else:
            if "CC-BY-SA-4.0" in lic and not entry.get("attribution_isolated"):
                raise AssetSyncError(4, f"[{asset_id}] CC-BY-SA-4.0 attribution_isolated must be true.")
            _verify_repo_directory_shards(
                target_path,
                asset_id=asset_id,
                kind=kind,
                expected_file_sha256=entry.get("file_sha256"),
            )
        checked += 1
    print(f"[sync_cloud_assets] --check OK ({checked} entries verified, 0 diffs, 0 errors)")
    return 0


def _hydrate_mode(
    *,
    repo_root: Path,
    source_root: Path | None,
    tiers: set[int],
    asset_filter: set[str] | None,
    dry_run: bool,
) -> int:
    _scan_hygiene_no_binaries(repo_root / OFFLINE_PACKS_RELPATH)
    manifest_path = repo_root / MANIFEST_RELPATH
    existing_entries: dict[str, dict[str, Any]] = {}
    if manifest_path.is_file():
        try:
            old = json.loads(manifest_path.read_text(encoding="utf-8"))
            for item in old.get("entries") or ():
                if isinstance(item, dict) and item.get("asset_id"):
                    existing_entries[str(item["asset_id"])] = item
        except Exception:
            pass

    registry = _build_default_registry(source_root)
    new_entries: list[dict[str, Any]] = []
    planned_actions: list[str] = []

    for spec in registry:
        asset_id = spec["asset_id"]
        tier = int(spec["tier"])
        kind = spec["kind"]
        _check_license_firewall(spec["license"], asset_id=asset_id)

        selected = (tier in tiers) and (asset_filter is None or asset_id in asset_filter)
        should_hydrate = selected and (
            bool(spec.get("default_b1_hydrate")) or (asset_filter is not None and asset_id in asset_filter)
        )

        if not should_hydrate:
            prev = existing_entries.get(asset_id)
            if prev is not None and prev.get("status") == "hydrated":
                new_entries.append(prev)
            else:
                new_entries.append(
                    {
                        "asset_id": asset_id,
                        "tier": tier,
                        "wave": spec["wave"],
                        "target_relpath": spec["target_relpath"],
                        "forge_relpath": spec["forge_relpath"],
                        "file_sha256": None,
                        "envelope_sha256": None,
                        "feature_schema_hash": None,
                        "size_bytes": 0,
                        "record_count": 0,
                        "license": spec["license"],
                        "attribution_isolated": bool(spec["attribution_isolated"]),
                        "status": "pending_cloud_wave",
                    }
                )
            continue

        target_path = repo_root / spec["target_relpath"]

        if kind == "calibrator_envelope":
            if source_root is not None:
                src = source_root / spec["source_subpath"]
                if not src.is_file():
                    raise AssetSyncError(2, f"[{asset_id}] missing source file: {src}")
                raw = src.read_bytes()
            elif target_path.is_file():
                raw = target_path.read_bytes()
            else:
                raise AssetSyncError(2, f"[{asset_id}] no --source-root and target missing: {target_path}")
            _, file_sha, env_sha, fhash, n_samples = _verify_calibrator_envelope(raw, asset_id=asset_id)
            if not dry_run:
                if not target_path.is_file() or target_path.read_bytes() != raw:
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    target_path.write_bytes(raw)
            planned_actions.append(f"HYDRATE {asset_id} -> {spec['target_relpath']} ({len(raw)} B)")
            new_entries.append(
                {
                    "asset_id": asset_id,
                    "tier": tier,
                    "wave": spec["wave"],
                    "target_relpath": spec["target_relpath"],
                    "forge_relpath": spec["forge_relpath"],
                    "file_sha256": file_sha,
                    "envelope_sha256": env_sha,
                    "feature_schema_hash": fhash,
                    "size_bytes": len(raw),
                    "record_count": n_samples,
                    "license": spec["license"],
                    "attribution_isolated": False,
                    "status": "hydrated",
                }
            )
            continue

        if kind == "model_hub":
            # Target model_hub_capabilities.json is merged/signed in repo; verify it here.
            if target_path.is_file():
                raw = target_path.read_bytes()
            elif source_root is not None and (source_root / spec["source_subpath"]).is_file():
                raw = (source_root / spec["source_subpath"]).read_bytes()
            else:
                raise AssetSyncError(2, f"[{asset_id}] missing model hub file: {target_path}")
            _, file_sha, env_sha, n_models = _verify_model_hub(raw, asset_id=asset_id)
            planned_actions.append(f"VERIFY {asset_id} -> {spec['target_relpath']} ({len(raw)} B)")
            new_entries.append(
                {
                    "asset_id": asset_id,
                    "tier": tier,
                    "wave": spec["wave"],
                    "target_relpath": spec["target_relpath"],
                    "forge_relpath": spec["forge_relpath"],
                    "file_sha256": file_sha,
                    "envelope_sha256": env_sha,
                    "feature_schema_hash": None,
                    "size_bytes": len(raw),
                    "record_count": n_models,
                    "license": spec["license"],
                    "attribution_isolated": False,
                    "status": "hydrated",
                }
            )
            continue

        # Tier-2 sharded JSONL.gz directory targets
        if source_root is None:
            raise AssetSyncError(2, f"[{asset_id}] --source-root is required to hydrate Tier-2 assets.")

        rows: list[dict[str, Any]] = []
        subpaths = spec.get("source_subpaths") or [spec["source_subpath"]]
        for sub in subpaths:
            src_file = source_root / sub
            rows.extend(_unpack_source_payload(src_file, asset_id=asset_id))

        if kind in {"variants", "kaoyan_bilingual", "international_bilingual", "whiteboard_frames"}:
            rows = [repair_record_katex(r) for r in rows]

        _validate_hydrated_rows(rows, asset_id=asset_id, kind=kind)

        # Group by subject_id (or course_id for international courses) deterministically
        by_subject: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            sid = str(row.get("subject_id") or row.get("course_id") or "general").strip() or "general"
            by_subject.setdefault(sid, []).append(row)

        shard_files: dict[str, bytes] = {}
        force_part = kind == "variants"
        for sid in sorted(by_subject):
            shard_files.update(
                _shard_subject_rows(sid, by_subject[sid], force_part_suffix=force_part)
            )

        total_bytes = sum(len(b) for b in shard_files.values())
        merkle_entries = [
            f"{fname}:{len(shard_files[fname])}:{_sha256_bytes(shard_files[fname])}"
            for fname in sorted(shard_files)
        ]
        merkle_sha = _sha256_bytes("\n".join(merkle_entries).encode("utf-8"))
        planned_actions.append(
            f"HYDRATE {asset_id} -> {spec['target_relpath']} ({len(shard_files)} shards, {total_bytes} B, {len(rows)} rows)"
        )

        if not dry_run:
            target_path.mkdir(parents=True, exist_ok=True)
            desired_names = set(shard_files.keys())
            for old_file in target_path.glob("*.jsonl.gz"):
                if old_file.name not in desired_names:
                    old_file.unlink()
            for fname, payload in sorted(shard_files.items()):
                out_file = target_path / fname
                if not out_file.is_file() or out_file.read_bytes() != payload:
                    out_file.write_bytes(payload)

        new_entries.append(
            {
                "asset_id": asset_id,
                "tier": tier,
                "wave": spec["wave"],
                "target_relpath": spec["target_relpath"],
                "forge_relpath": spec["forge_relpath"],
                "file_sha256": merkle_sha,
                "envelope_sha256": None,
                "feature_schema_hash": None,
                "size_bytes": total_bytes,
                "record_count": len(rows),
                "license": spec["license"],
                "attribution_isolated": bool(spec["attribution_isolated"]),
                "status": "hydrated",
            }
        )

    manifest_obj = {
        "schema_version": 1,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "repo_baseline_head": REPO_BASELINE_HEAD,
        "entries": new_entries,
    }
    if dry_run:
        for line in planned_actions:
            print(f"[dry-run] {line}")
        return 0

    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    # Preserve generated_at_utc if entries are completely identical (idempotent zero-diff)
    if manifest_path.is_file():
        try:
            old_m = json.loads(manifest_path.read_text(encoding="utf-8"))
            if old_m.get("entries") == new_entries:
                manifest_obj["generated_at_utc"] = old_m.get("generated_at_utc", manifest_obj["generated_at_utc"])
        except Exception:
            pass
    manifest_text = json.dumps(manifest_obj, indent=2, ensure_ascii=False) + "\n"
    if not manifest_path.is_file() or manifest_path.read_text(encoding="utf-8") != manifest_text:
        manifest_path.write_text(manifest_text, encoding="utf-8")

    for line in planned_actions:
        print(f"[sync_cloud_assets] {line}")
    return 0


def _parse_tiers(raw: str) -> set[int]:
    parts = [p.strip() for p in str(raw or "").split(",") if p.strip()]
    if not parts:
        raise AssetSyncError(2, "Empty --tier argument.")
    out: set[int] = set()
    for p in parts:
        if p == "3":
            raise AssetSyncError(6, "Tier-3 binary assets (.gguf/.opus) are forbidden in Git repo.")
        if p not in {"1", "2"}:
            raise AssetSyncError(2, f"Unsupported --tier value {p!r}; expected 1, 2, or 1,2.")
        out.add(int(p))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Lucern v0.95-B1 Cloud/Forge Asset Sync & CI Gate")
    parser.add_argument("--source-root", type=str, default=None, help="Read-only local forge root (e.g. D:\\Lucern-Dev-Forge\\gpu_runs)")
    parser.add_argument("--manifest-url", type=str, default=None, help="Optional HTTPS cloud manifest URL")
    parser.add_argument("--tier", type=str, default="1,2", help="Tier filter: 1, 2, or 1,2 (default: 1,2)")
    parser.add_argument("--assets", type=str, default=None, help="Comma-separated asset_id filter")
    parser.add_argument("--check", action="store_true", help="Read-only CI verification mode")
    parser.add_argument("--dry-run", action="store_true", help="Print planned changes without writing disk")
    parser.add_argument("--repo-root", type=str, default=str(DEFAULT_REPO_ROOT), help="Target repository root")

    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 2 if exc.code != 0 else 0

    try:
        tiers = _parse_tiers(args.tier)
        repo_root = Path(args.repo_root).resolve()
        source_root: Path | None = None
        if args.source_root is not None:
            source_root = Path(args.source_root)
            if not source_root.is_dir():
                raise AssetSyncError(2, f"--source-root does not exist: {source_root}")

        if args.manifest_url is not None:
            _fetch_remote_manifest(args.manifest_url)

        asset_filter: set[str] | None = None
        if args.assets is not None:
            asset_filter = {a.strip() for a in args.assets.split(",") if a.strip()}
            if not asset_filter:
                raise AssetSyncError(2, "Empty --assets filter.")

        if args.check:
            return _check_mode(repo_root=repo_root, tiers=tiers, asset_filter=asset_filter)
        return _hydrate_mode(
            repo_root=repo_root,
            source_root=source_root,
            tiers=tiers,
            asset_filter=asset_filter,
            dry_run=bool(args.dry_run),
        )
    except AssetSyncError as exc:
        print(f"[sync_cloud_assets] ERROR (exit={exc.code}): {exc.message}", file=sys.stderr)
        return exc.code


if __name__ == "__main__":
    sys.exit(main())

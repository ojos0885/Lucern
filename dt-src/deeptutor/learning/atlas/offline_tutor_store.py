"""Pure-stdlib lazy-loaded offline tutor pack store (< 10 ms single-subject shard lookup).

Invariants:
- Pure stdlib only (``gzip``, ``json``, ``functools.lru_cache``, ``pathlib``, ``re``, ``typing``).
- Zero third-party imports and zero ``AtlasRegistry`` / ``loader.py`` imports.
- Lazy-loads each subject's shard (``trees``, ``feynman``, ``boss``) on first access and
  caches in-memory with ``lru_cache``.
- All lookup functions safely return ``None`` (or ``[]``) on missing, unknown, or malformed
  IDs — never raise ``KeyError`` or ``FileNotFoundError``.
"""

from __future__ import annotations

from functools import lru_cache
import gzip
import json
from pathlib import Path
import re
from typing import Any, Mapping

_PACKS_ROOT = Path(__file__).resolve().parent / "offline_packs"
_INTL_BINDINGS_PATH = Path(__file__).resolve().parent / "kit_v2" / "intl_bindings.json"
_REGISTERED_PACK_ROOTS: list[Path] = []
_SAFE_SUBJECT_RE = re.compile(r"^[a-z0-9_]+$")
_SAFE_KC_ID_RE = re.compile(r"^[a-z0-9_.-]+$")
_PARAM_PLACEHOLDER_RE = re.compile(r"\{[a-zA-Z_][a-zA-Z0-9_]*\}")
_W3C_SVG_XMLNS_RE = re.compile(
    r"""(?<=\s)xmlns(?::xlink)?\s*=\s*(?:"https?://www\.w3\.org/(?:2000/svg|1999/xlink)"|'https?://www\.w3\.org/(?:2000/svg|1999/xlink)')""",
    re.IGNORECASE,
)
_SVG_XSS_RE = re.compile(
    r"<script\b|<foreignObject\b|\bon\w+\s*=|javascript:|vbscript:|https?://|"
    r"data:image/svg\+xml|&#(?:\d+|x[0-9a-fA-F]+);|<set\b[^>]*\battributeName\s*=\s*[\"']?on",
    re.IGNORECASE,
)
_SVG_ANIMATE_ATTR_RE = re.compile(
    r"""<(?:set|animate\w*)\b([^>]*)>""",
    re.IGNORECASE,
)
_SVG_BAD_ANIM_TARGET_RE = re.compile(
    r"""\battributeName\s*=\s*(?:['"])?\s*(?:on\w+|(?:xlink:)?href)\b""",
    re.IGNORECASE,
)
_SVG_NON_FINITE_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:NaN|-?Infinity|undefined|None)(?![A-Za-z0-9_])"
)
_XML_TOKEN_RE = re.compile(
    r"<!--[\s\S]*?-->|<!\[CDATA\[[\s\S]*?\]\]>|<\?[\s\S]*?\?>|<![A-Za-z][^>]*>|"
    r"<(/?)([A-Za-z_][A-Za-z0-9_.:-]*)((?:\s+[^<>\"']*(?:\"[^\"]*\"|'[^']*'))*\s*)(/?)>",
)
_XML_ATTR_RE = re.compile(r"""([A-Za-z_][A-Za-z0-9_.:-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_TEXT_ELEMENT_RE = re.compile(r"<text\b([^>]*)>([\s\S]*?)</text>", re.IGNORECASE)
_SIMPLE_PATH_LINE_RE = re.compile(
    r"^\s*M\s*([-+]?\d+(?:\.\d+)?)\s*[,\s]\s*([-+]?\d+(?:\.\d+)?)\s*"
    r"L\s*([-+]?\d+(?:\.\d+)?)\s*[,\s]\s*([-+]?\d+(?:\.\d+)?)\s*$",
    re.IGNORECASE,
)
_PRIMITIVE_TAGS = frozenset({"path", "circle", "rect", "line", "polygon", "polyline", "ellipse"})
_CLOSED_SHAPE_TAGS = frozenset({"polygon", "circle", "ellipse", "path"})
_GEOM_NUMERIC_ATTRS = frozenset(
    {"x", "y", "x1", "y1", "x2", "y2", "cx", "cy", "r", "rx", "ry", "dx", "dy", "width", "height"}
)
_NON_NEGATIVE_GEOM_ATTRS = frozenset({"width", "height", "r", "rx", "ry"})
_GEOM_NUM_UNIT_RE = re.compile(
    r"^\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)(px|pt|em|ex|%)?\s*$"
)
_POINTS_LIST_RE = re.compile(
    r"^\s*[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
    r"(?:\s*[,\s]\s*[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)*\s*$"
)
_PATH_D_ALLOWED_RE = re.compile(r"^\s*[Mm][MmLlHhVvCcSsQqTtAaZz0-9eE.,+\-\s]*$")
_PATH_D_CMD_SET = frozenset("MmLlHhVvCcSsQqTtAaZz")
_SVG_TEXT_LATEX_RE = re.compile(
    r"\$|\\\(|\\\)|\\[,;!:]|"
    r"\\(?:"
    r"frac|dfrac|tfrac|sqrt|sin|cos|tan|cot|sec|csc|log|ln|exp|lim|sum|prod|int|oint|"
    r"partial|nabla|infty|cdot|times|div|pm|mp|leq|geq|neq|approx|equiv|sim|"
    r"alpha|beta|gamma|delta|theta|lambda|mu|pi|sigma|omega|Delta|Sigma|Omega|"
    r"degree|circ|bar|max|min|text|mathrm|mathbf|mathbb|left|right|quad|qquad"
    r")(?![A-Za-z])"
)
_INTL_COURSE_IDS: tuple[str, ...] = ()

PREBAKED_INTENT_RE = re.compile(
    r"为什么这一步|为什么这么做|干嘛做这步|思路是什么|why\s+this\s+step|"
    r"换.*类比|生活类比|举个例子|打个比方|大白话|通俗解释|analogy|example|"
    r"为什么发明|为什么引入|动机|由来|why\s+invent|"
    r"边界|反例|什么时候不成立|失效|counterexample|boundary|"
    r"常见坑|误区|易错|踩坑|pitfall|mistake|"
    r"直觉|30秒|看懂|intuition",
    re.IGNORECASE,
)

_WHY_STEP_RE = re.compile(
    r"为什么这一步|为什么这么做|干嘛做这步|思路是什么|why\s+this\s+step",
    re.IGNORECASE,
)
_ANALOGY_RE = re.compile(
    r"换.*类比|生活类比|举个例子|打个比方|大白话|通俗解释|analogy|(?<!counter)example",
    re.IGNORECASE,
)
_WHY_INVENT_RE = re.compile(
    r"为什么发明|为什么引入|动机|由来|why\s+invent",
    re.IGNORECASE,
)
_BOUNDARY_RE = re.compile(
    r"边界|反例|什么时候不成立|失效|counterexample|boundary",
    re.IGNORECASE,
)
_PITFALL_RE = re.compile(
    r"常见坑|误区|易错|踩坑|pitfall|mistake",
    re.IGNORECASE,
)
_INTUITION_RE = re.compile(
    r"直觉|30秒|看懂|intuition",
    re.IGNORECASE,
)


def _extract_subject_id(kc_id: str) -> str:
    clean = str(kc_id or "").strip()
    if not clean or "." not in clean or not _SAFE_KC_ID_RE.fullmatch(clean):
        return ""
    sid = clean.split(".", 1)[0]
    return sid if _SAFE_SUBJECT_RE.fullmatch(sid) else ""


def _read_jsonl_gz(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            for line in fh:
                stripped = line.strip()
                if not stripped:
                    continue
                obj = json.loads(stripped)
                if isinstance(obj, dict):
                    rows.append(obj)
    except (OSError, EOFError, json.JSONDecodeError, ValueError):
        return []
    return rows


def register_pack_root(pack_root: str | Path, *, prepend: bool = False) -> Path:
    """Register an additional offline pack root directory and clear lookup caches."""
    resolved = Path(pack_root).resolve()
    if resolved in _REGISTERED_PACK_ROOTS:
        _REGISTERED_PACK_ROOTS.remove(resolved)
    if prepend:
        _REGISTERED_PACK_ROOTS.insert(0, resolved)
    else:
        _REGISTERED_PACK_ROOTS.append(resolved)
    clear_caches()
    return resolved


def unregister_pack_root(pack_root: str | Path) -> bool:
    """Remove a registered custom offline pack root and clear lookup caches."""
    resolved = Path(pack_root).resolve()
    if resolved in _REGISTERED_PACK_ROOTS:
        _REGISTERED_PACK_ROOTS.remove(resolved)
        clear_caches()
        return True
    return False


def list_registered_pack_roots() -> list[Path]:
    """Return currently registered custom offline pack roots (in search order)."""
    return list(_REGISTERED_PACK_ROOTS)


def clear_registered_pack_roots() -> None:
    """Remove all registered custom offline pack roots and clear lookup caches."""
    _REGISTERED_PACK_ROOTS.clear()
    clear_caches()


def _candidate_pack_roots() -> list[Path]:
    roots: list[Path] = []
    for root in (*_REGISTERED_PACK_ROOTS, _PACKS_ROOT):
        if root not in roots:
            roots.append(root)
    return roots


def resolve_pack_file(subdir: str, filename: str) -> Path | None:
    """Locate a pack asset ``<root>/<subdir>/<filename>`` across mounted and built-in roots."""
    clean_sub = str(subdir or "").strip().strip("/\\")
    clean_name = str(filename or "").strip().strip("/\\")
    if not clean_sub or not clean_name or ".." in clean_sub or ".." in clean_name:
        return None
    for root in _candidate_pack_roots():
        cand = root / clean_sub / clean_name
        if cand.is_file():
            return cand
    return None


def _read_pack_rows(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    name = path.name.lower()
    if name.endswith(".jsonl.gz"):
        return _read_jsonl_gz(path)
    try:
        if name.endswith(".json.gz"):
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                payload = json.load(fh)
        elif name.endswith(".json"):
            payload = json.loads(path.read_text(encoding="utf-8"))
        elif name.endswith(".jsonl"):
            rows: list[dict[str, Any]] = []
            for line in path.read_text(encoding="utf-8").splitlines():
                s = line.strip()
                if s:
                    obj = json.loads(s)
                    if isinstance(obj, dict):
                        rows.append(obj)
            return rows
        else:
            return []
    except (OSError, EOFError, json.JSONDecodeError, ValueError):
        return []

    if isinstance(payload, list):
        return [row for row in payload if isinstance(row, dict)]
    if isinstance(payload, dict):
        for key in ("items", "rows", "records", "specs"):
            inner = payload.get(key)
            if isinstance(inner, list):
                return [row for row in inner if isinstance(row, dict)]
        return [payload]
    return []


def _find_pack_file(subdir: str, stem: str) -> Path | None:
    for root in _candidate_pack_roots():
        base = root / subdir if subdir else root
        for ext in (".jsonl.gz", ".json.gz", ".json", ".jsonl"):
            cand = base / f"{stem}{ext}"
            if cand.is_file():
                return cand
    return None


# Generated tutor shards put the subject-scoped key first. Index the bytes
# without constructing hundreds of unrelated nested cards on first open.
# Alternate formats and user packs with other key layouts keep the full parser.
_CARD_KEY = re.compile(rb'^\s*\{\s*"sub_kc_id"\s*:\s*"([a-z0-9_.-]+)"\s*[,}]')
_CardIndex = dict[str, bytes | dict[str, Any]]


def _index_tutor_cards(kind: str, subject_id: str) -> _CardIndex:
    if not _SAFE_SUBJECT_RE.fullmatch(subject_id):
        return {}
    path = _find_pack_file(kind, subject_id)
    if path is None:
        return {}
    out: _CardIndex = {}
    if path.name.endswith(".jsonl.gz"):
        try:
            with gzip.open(path, "rb") as source:
                for line in source:
                    if not line.strip():
                        continue
                    match = _CARD_KEY.match(line)
                    if not match:
                        break
                    out[match[1].decode("ascii")] = line
                else:
                    return out
        except (OSError, EOFError):
            return {}
        out.clear()
    for row in _read_pack_rows(path):
        kid = str(row.get("sub_kc_id") or row.get("kc_id") or "").strip()
        if kid:
            out[kid] = row
    return out


def _lookup_tutor_card(index: _CardIndex, kc_id: str) -> dict[str, Any] | None:
    key = str(kc_id).strip()
    row = index.get(key)
    if not isinstance(row, bytes):
        return row
    try:
        parsed = json.loads(row)
    except (ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or parsed.get("sub_kc_id") != key:
        return None
    return parsed


@lru_cache(maxsize=16)
def _load_feynman_subject(subject_id: str) -> _CardIndex:
    return _index_tutor_cards("feynman", subject_id)


@lru_cache(maxsize=16)
def _load_trees_subject(subject_id: str) -> _CardIndex:
    return _index_tutor_cards("trees", subject_id)


@lru_cache(maxsize=16)
def _load_boss_subject(subject_id: str) -> dict[str, list[dict[str, Any]]]:
    if not _SAFE_SUBJECT_RE.fullmatch(subject_id):
        return {}
    path = _find_pack_file("boss", subject_id)
    if path is None:
        return {}
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _read_pack_rows(path):
        uid = str(row.get("unit_id") or "").strip()
        if uid:
            out.setdefault(uid, []).append(row)
    return out


@lru_cache(maxsize=1)
def _load_bridges() -> dict[str, dict[str, Any]]:
    path = _find_pack_file("", "bridges_177")
    if path is None:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in _read_pack_rows(path):
        eid = str(row.get("edge_id") or "").strip()
        if eid:
            out[eid] = row
    return out


def _subject_shard_paths(subdir: str, subject_id: str) -> list[Path]:
    if not _SAFE_SUBJECT_RE.fullmatch(subject_id):
        return []
    found: list[Path] = []
    seen_names: set[str] = set()
    for root in _candidate_pack_roots():
        pack_dir = root / subdir
        if not pack_dir.is_dir():
            continue
        for pat in (f"{subject_id}*.jsonl.gz", f"{subject_id}*.json.gz", f"{subject_id}*.json"):
            for p in sorted(pack_dir.glob(pat)):
                is_exact = p.name in {
                    f"{subject_id}.jsonl.gz",
                    f"{subject_id}.json.gz",
                    f"{subject_id}.json",
                }
                if (
                    is_exact or p.name.startswith(f"{subject_id}_part")
                ) and p.name not in seen_names:
                    seen_names.add(p.name)
                    found.append(p)
    return found


def _read_subject_shards(subdir: str, subject_id: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for shard in _subject_shard_paths(subdir, subject_id):
        rows.extend(_read_pack_rows(shard))
    return rows


@lru_cache(maxsize=16)
def _load_source_slices_subject(subject_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _read_subject_shards("source_slices", subject_id):
        kid = str(row.get("sub_kc_id") or row.get("kc_id") or "").strip()
        if kid:
            out.setdefault(kid, []).append(row)
    return out


@lru_cache(maxsize=16)
def _load_variants_subject(subject_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _read_subject_shards("variants", subject_id):
        kid = str(row.get("sub_kc_id") or row.get("kc_id") or "").strip()
        if kid:
            out.setdefault(kid, []).append(row)
    return out


@lru_cache(maxsize=16)
def _load_diagrams_v2_subject(subject_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _read_subject_shards("diagrams_v2", subject_id):
        seen_kids: set[str] = set()
        for key_field in ("sub_kc_id", "atlas_kc_id", "kc_id"):
            kid = str(row.get(key_field) or "").strip()
            if kid and kid not in seen_kids:
                seen_kids.add(kid)
                out.setdefault(kid, []).append(row)
    return out


@lru_cache(maxsize=16)
def _load_whiteboard_frames_subject(subject_id: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in _read_subject_shards("whiteboard_frames", subject_id):
        if row.get("topic_id") == "u_calc.u03.t03":
            chart = _load_calculus_guidance()["mvt_chart"]
            if row.get("declarative_micro_chart") == chart["original"]:
                row = {**row, "declarative_micro_chart": chart["corrected"]}
        single = str(row.get("sub_kc_id") or row.get("kp_id") or row.get("kc_id") or "").strip()
        if single:
            out[single] = row
        tid = str(row.get("topic_id") or "").strip()
        if tid:
            out[tid] = row
        for raw_kid in row.get("sub_kc_ids") or ():
            kid = str(raw_kid or "").strip()
            if kid:
                out[kid] = row
    return out


@lru_cache(maxsize=16)
def _load_kaoyan_bilingual_subject(subject_id: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in _read_subject_shards("kaoyan_packs", subject_id):
        kid = str(row.get("sub_kc_id") or row.get("kc_id") or "").strip()
        if kid:
            out.setdefault(kid, []).append(row)
    return out


def _extract_intl_course_id(kc_or_course_id: str) -> str:
    clean = str(kc_or_course_id or "").strip()
    if not clean:
        return ""
    head = clean.split(".", 1)[0]
    if _SAFE_SUBJECT_RE.fullmatch(head) and head.startswith("intl_"):
        return head
    return ""


@lru_cache(maxsize=8)
def _load_international_course_data(course_id: str) -> dict[str, Any]:
    clean_cid = str(course_id or "").strip()
    if not clean_cid or not _SAFE_SUBJECT_RE.fullmatch(clean_cid):
        return {}
    path = _find_pack_file("international_bilingual", clean_cid)
    if path is None:
        return {}
    rows = _read_pack_rows(path)
    if not rows:
        return {}

    kcs_by_id: dict[str, dict[str, Any]] = {}
    wbs_by_id: dict[str, dict[str, Any]] = {}
    course_en = ""
    course_zh = ""
    license_spdx = "Apache-2.0"
    for row in rows:
        kid = str(row.get("kc_id") or "").strip()
        if not kid:
            continue
        course_en = course_en or str(row.get("course_en") or "").strip()
        course_zh = course_zh or str(row.get("course_zh") or "").strip()
        if row.get("license"):
            license_spdx = str(row.get("license")).strip()
        if "frames" in row:
            wbs_by_id[kid] = row
        else:
            kcs_by_id[kid] = row

    all_ids = sorted(set(kcs_by_id) | set(wbs_by_id))
    return {
        "course_id": clean_cid,
        "course_en": course_en or clean_cid,
        "course_zh": course_zh or course_en or clean_cid,
        "license": license_spdx,
        "kcs_by_id": kcs_by_id,
        "wbs_by_id": wbs_by_id,
        "all_ids": all_ids,
        "row_count": len(rows),
    }


@lru_cache(maxsize=1)
def _load_intl_bindings() -> dict[str, dict[str, Any]]:
    if not _INTL_BINDINGS_PATH.is_file():
        return {}
    try:
        payload = json.loads(_INTL_BINDINGS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    raw = payload.get("bindings") if isinstance(payload.get("bindings"), dict) else payload
    return {
        str(k).strip(): v
        for k, v in raw.items()
        if str(k).strip() and isinstance(v, dict) and isinstance(v.get("engine"), str)
    }


_pack_generation = 0


def pack_generation() -> int:
    """Monotonic revision for derived views, without importing those views."""
    return _pack_generation


def clear_caches() -> None:
    """Clear LRU shard caches (useful in benchmarks and unit tests)."""
    global _pack_generation
    _pack_generation += 1
    _load_feynman_subject.cache_clear()
    _load_calculus_guidance.cache_clear()
    _installed_step_repairs.cache_clear()
    _load_trees_subject.cache_clear()
    _load_boss_subject.cache_clear()
    _load_bridges.cache_clear()
    _load_source_slices_subject.cache_clear()
    _load_variants_subject.cache_clear()
    _load_diagrams_v2_subject.cache_clear()
    _load_whiteboard_frames_subject.cache_clear()
    _load_kaoyan_bilingual_subject.cache_clear()
    _load_international_course_data.cache_clear()
    _load_intl_bindings.cache_clear()


def get_source_slice_refs(kc_id: str) -> list[dict[str, Any]]:
    """Return Stage 2C-5 pointer-only textbook slice refs for ``kc_id``, or ``[]``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return []
    return list(_load_source_slices_subject(sid).get(str(kc_id).strip(), ()))


def _is_quarantined_row(row: Any) -> bool:
    if not isinstance(row, dict):
        return False
    if str(row.get("audit_status") or "").strip().lower() == "quarantined":
        return True
    spec = row.get("spec")
    return (
        isinstance(spec, dict)
        and str(spec.get("audit_status") or "").strip().lower() == "quarantined"
    )


def get_variant_specs(kc_id: str, *, include_quarantined: bool = False) -> list[dict[str, Any]]:
    """Return Stage 2C-3B verified variant specs for ``kc_id`` (sharded), or ``[]``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return []
    rows = list(_load_variants_subject(sid).get(str(kc_id).strip(), ()))
    if include_quarantined:
        return rows
    return [r for r in rows if not _is_quarantined_row(r)]


def instantiate_diagram_v2_svg(
    record_or_svg: dict[str, Any] | str,
    params: dict[str, Any] | None = None,
    *,
    fallback_sample_params: dict[str, Any] | None = None,
) -> str:
    """Substitute ``{param_key}`` placeholders using ``params`` with ``sample_params_0`` fallback.

    Raises ``ValueError`` if any ``{param_key}`` placeholder remains unresolved.
    """
    if isinstance(record_or_svg, dict):
        raw_svg = str(
            record_or_svg.get("svg_template")
            or record_or_svg.get("diagram_svg")
            or record_or_svg.get("svg")
            or ""
        )
        default_params = record_or_svg.get("sample_params_0")
        if not isinstance(default_params, dict):
            default_params = {}
    else:
        raw_svg = str(record_or_svg or "")
        default_params = {}

    if not raw_svg:
        return ""

    merged: dict[str, Any] = {}
    merged.update(default_params)
    if isinstance(fallback_sample_params, dict):
        merged.update(fallback_sample_params)
    if isinstance(params, dict):
        merged.update(params)

    rendered = raw_svg
    for key, val in merged.items():
        rendered = rendered.replace("{" + str(key) + "}", str(val))

    probe = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", "", rendered, flags=re.IGNORECASE)
    while True:
        updated = re.sub(r"\\[A-Za-z]+\{[^{}]*\}", "", probe)
        updated = re.sub(r"[_^]\{[^{}]*\}", "", updated)
        if updated == probe:
            break
        probe = updated
    unresolved = _PARAM_PLACEHOLDER_RE.findall(probe)
    if unresolved:
        raise ValueError(f"Unresolved diagram SVG placeholders: {unresolved}")
    return rendered


def _parse_xml_attrs(attr_text: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for m in _XML_ATTR_RE.finditer(attr_text or ""):
        key = m.group(1).strip()
        val = m.group(2) if m.group(2) is not None else (m.group(3) or "")
        attrs[key] = val
    return attrs


def _validate_xml_and_extract(
    svg: str,
) -> tuple[bool, dict[str, str], dict[str, int], list[tuple[float, float, float, float]]]:
    """Validate XML tag balance & <svg> root in pure stdlib and extract geometric features."""
    stripped = str(svg or "").strip()
    if not stripped:
        return False, {}, {}, []
    if stripped.startswith("<?xml"):
        end_decl = stripped.find("?>")
        if end_decl == -1:
            return False, {}, {}, []
        stripped_body = stripped[end_decl + 2 :].lstrip()
    else:
        stripped_body = stripped
    if not stripped_body.lower().startswith("<svg") or not stripped_body.lower().endswith("</svg>"):
        return False, {}, {}, []

    # Check that there are no stray unescaped '<' outside known XML tokens
    pos = 0
    stack: list[str] = []
    root_seen = False
    root_attrs: dict[str, str] = {}
    prim_counts: dict[str, int] = {t: 0 for t in _PRIMITIVE_TAGS}
    segments: list[tuple[float, float, float, float]] = []

    for m in _XML_TOKEN_RE.finditer(stripped):
        gap = stripped[pos : m.start()]
        if "<" in gap:
            return False, {}, {}, []
        if pos == 0 and gap.strip():
            return False, {}, {}, []
        pos = m.end()

        token = m.group(0)
        if token.startswith(("<!--", "<![CDATA[", "<?", "<!")):
            continue

        is_close = bool(m.group(1))
        raw_tag = m.group(2)
        tag = raw_tag.split(":")[-1].lower()
        attr_text = m.group(3) or ""
        self_close = bool(m.group(4))

        if is_close:
            if not stack or stack[-1] != tag:
                return False, {}, {}, []
            stack.pop()
            if not stack and stripped[pos:].strip():
                return False, {}, {}, []
        else:
            if not root_seen:
                if tag != "svg":
                    return False, {}, {}, []
                root_seen = True
                root_attrs = _parse_xml_attrs(attr_text)
            if not self_close:
                stack.append(tag)
            if tag in prim_counts:
                prim_counts[tag] += 1
            if tag == "line":
                attrs = _parse_xml_attrs(attr_text)
                try:
                    x1 = float(attrs.get("x1", ""))
                    y1 = float(attrs.get("y1", ""))
                    x2 = float(attrs.get("x2", ""))
                    y2 = float(attrs.get("y2", ""))
                    dx = x2 - x1
                    dy = y2 - y1
                    if (dx * dx + dy * dy) ** 0.5 >= 25.0:
                        segments.append((x1, y1, x2, y2))
                except (ValueError, TypeError):
                    pass
            elif tag == "path":
                attrs = _parse_xml_attrs(attr_text)
                pm = _SIMPLE_PATH_LINE_RE.match(attrs.get("d", ""))
                if pm:
                    try:
                        x1, y1, x2, y2 = (float(pm.group(i)) for i in range(1, 5))
                        dx = x2 - x1
                        dy = y2 - y1
                        if (dx * dx + dy * dy) ** 0.5 >= 25.0:
                            segments.append((x1, y1, x2, y2))
                    except (ValueError, TypeError):
                        pass

    if not root_seen or stack or "<" in stripped[pos:] or stripped[pos:].strip():
        return False, {}, {}, []
    return True, root_attrs, prim_counts, segments


def _has_invalid_geometry_or_path(candidate: str) -> tuple[bool, bool]:
    """Validate finite numeric geometry attributes and well-formed path/points strings."""
    bad_geom = False
    bad_path_or_points = False
    for m in _XML_TOKEN_RE.finditer(candidate):
        if m.group(1) or not m.group(2):
            continue
        tag = m.group(2).split(":")[-1].lower()
        if tag == "style":
            continue
        attrs = _parse_xml_attrs(m.group(3) or "")
        for k, v in attrs.items():
            kl = k.lower()
            if kl in _GEOM_NUMERIC_ATTRS:
                nm = _GEOM_NUM_UNIT_RE.fullmatch(v)
                if not nm:
                    bad_geom = True
                    continue
                unit = nm.group(2) or ""
                if (
                    unit == "%"
                    and kl not in {"width", "height"}
                    and tag not in {"lineargradient", "radialgradient", "pattern"}
                ):
                    bad_geom = True
                    continue
                try:
                    val = float(nm.group(1))
                except ValueError:
                    bad_geom = True
                    continue
                if not (val == val and abs(val) < 1e9):
                    bad_geom = True
                    continue
                if kl in _NON_NEGATIVE_GEOM_ATTRS and val < 0.0:
                    bad_geom = True
        if tag == "path":
            d = attrs.get("d", "").strip()
            d_no_exp = re.sub(r"(?<=\d)[eE][+-]?\d+", "", d)
            cmds = re.findall(r"[A-Za-z]+", d_no_exp)
            if (
                not d
                or not _PATH_D_ALLOWED_RE.fullmatch(d)
                or any(len(c) != 1 or c not in _PATH_D_CMD_SET for c in cmds)
            ):
                bad_path_or_points = True
        elif tag in {"polygon", "polyline"}:
            pts = attrs.get("points", "").strip()
            if not pts or not _POINTS_LIST_RE.fullmatch(pts):
                bad_path_or_points = True
    return bad_geom, bad_path_or_points


def validate_diagram_v2_visual_quality(
    svg: str,
    sample_params: Mapping[str, Any] | None = None,
) -> tuple[bool, list[str]]:
    """Deterministic visual quality gate for ``diagrams_v2`` and international SVGs."""
    reasons: list[str] = []
    candidate = str(svg or "").strip()
    if isinstance(sample_params, Mapping):
        for k, v in sample_params.items():
            candidate = candidate.replace("{" + str(k) + "}", str(v))

    xml_ok, root_attrs, prim_counts, segments = _validate_xml_and_extract(candidate)
    if not xml_ok:
        reasons.append("invalid_xml")
        return False, reasons

    # XSS check (exempting W3C SVG/xlink xmlns declarations)
    url_probe = _W3C_SVG_XMLNS_RE.sub("", candidate)
    xss_hit = bool(_SVG_XSS_RE.search(url_probe))
    if not xss_hit:
        for am in _SVG_ANIMATE_ATTR_RE.finditer(candidate):
            if _SVG_BAD_ANIM_TARGET_RE.search(am.group(1)):
                xss_hit = True
                break
    if xss_hit:
        reasons.append("xss_pattern")

    if "var(--" in candidate:
        reasons.append("css_var_present")

    # Placeholder / LaTeX leak check
    probe = re.sub(r"<style\b[^>]*>[\s\S]*?</style>", "", candidate, flags=re.IGNORECASE)
    if "$" in probe or r"\text{" in probe or _PARAM_PLACEHOLDER_RE.search(probe):
        reasons.append("uninterpolated_placeholder")

    if _SVG_NON_FINITE_RE.search(probe):
        reasons.append("non_finite_or_null_token")

    bad_geom, bad_path_or_points = _has_invalid_geometry_or_path(candidate)
    if bad_geom:
        reasons.append("invalid_geometry_attr")
    if bad_path_or_points:
        reasons.append("invalid_path_or_points")

    # Positive viewBox check
    vb_raw = str(root_attrs.get("viewBox") or root_attrs.get("viewbox") or "").strip()
    vb_parts = [p for p in re.split(r"[\s,]+", vb_raw) if p]
    vb_ok = False
    if len(vb_parts) == 4:
        try:
            vx, vy, vw, vh = (float(p) for p in vb_parts)
            vb_ok = abs(vx) < 1e9 and abs(vy) < 1e9 and 0.0 < vw < 1e9 and 0.0 < vh < 1e9
        except ValueError:
            vb_ok = False
    if not vb_ok:
        reasons.append("invalid_viewbox")

    # Minimum geometric primitives >= 4
    total_prims = sum(prim_counts.values())
    if total_prims < 4:
        reasons.append("insufficient_primitives")

    # Closed shape requirement (reject open U-shaped scatter lines without a geometric region)
    closed_count = sum(prim_counts.get(t, 0) for t in _CLOSED_SHAPE_TAGS)
    if closed_count == 0 and prim_counts.get("rect", 0) <= 1:
        reasons.append("no_closed_shape")

    # Parallel 1-4px ghost line / collinear duplicate rejection
    if len(segments) >= 2:
        offset_ghost_pairs = 0
        collinear_ghost_pairs = 0
        max_offset_len = 0.0
        for i in range(len(segments)):
            x1a, y1a, x2a, y2a = segments[i]
            dxa, dya = x2a - x1a, y2a - y1a
            la = (dxa * dxa + dya * dya) ** 0.5
            uxa, uya = dxa / la, dya / la
            p1a = x1a * uxa + y1a * uya
            p2a = x2a * uxa + y2a * uya
            if p1a > p2a:
                p1a, p2a = p2a, p1a
            for j in range(i + 1, len(segments)):
                x1b, y1b, x2b, y2b = segments[j]
                dxb, dyb = x2b - x1b, y2b - y1b
                lb = (dxb * dxb + dyb * dyb) ** 0.5
                uxb, uyb = dxb / lb, dyb / lb
                if abs(uxa * uxb + uya * uyb) < 0.995:
                    continue
                d_perp = abs(uxa * (y1b - y1a) - uya * (x1b - x1a))
                if d_perp <= 4.0:
                    p1b = x1b * uxa + y1b * uya
                    p2b = x2b * uxa + y2b * uya
                    if p1b > p2b:
                        p1b, p2b = p2b, p1b
                    overlap = min(p2a, p2b) - max(p1a, p1b)
                    min_len = min(la, lb)
                    if overlap > 0.35 * min_len:
                        if d_perp >= 0.5:
                            offset_ghost_pairs += 1
                            if min_len > max_offset_len:
                                max_offset_len = min_len
                        else:
                            collinear_ghost_pairs += 1
        total_ghost = offset_ghost_pairs + collinear_ghost_pairs
        if (
            (offset_ghost_pairs >= 1 and max_offset_len >= 40.0)
            or collinear_ghost_pairs >= 2
            or (len(segments) >= 3 and total_ghost / len(segments) >= 0.35)
        ):
            reasons.append("parallel_ghost_lines")

    # <text> coordinate collision, raw braces, and raw LaTeX rejection
    text_coords: list[tuple[float, float]] = []
    text_has_brace = False
    text_has_latex = False
    for tm in _TEXT_ELEMENT_RE.finditer(candidate):
        inner = re.sub(r"<[^>]+>", "", tm.group(2) or "").strip()
        if not inner:
            continue
        if "{" in inner or "}" in inner:
            text_has_brace = True
        if _SVG_TEXT_LATEX_RE.search(inner):
            text_has_latex = True
        t_attrs = _parse_xml_attrs(tm.group(1) or "")
        try:
            tx = float(t_attrs.get("x", ""))
            ty = float(t_attrs.get("y", ""))
        except (ValueError, TypeError):
            continue
        text_coords.append((tx, ty))
    if text_has_brace and "uninterpolated_placeholder" not in reasons:
        reasons.append("uninterpolated_placeholder")
    if text_has_latex:
        reasons.append("raw_latex_in_svg_text")
    text_collided = False
    for i in range(len(text_coords)):
        x1, y1 = text_coords[i]
        for j in range(i + 1, len(text_coords)):
            x2, y2 = text_coords[j]
            if abs(x1 - x2) < 14.0 and abs(y1 - y2) < 10.0:
                text_collided = True
                break
        if text_collided:
            break
    if text_collided:
        reasons.append("text_collision")

    return (len(reasons) == 0), reasons


def get_diagram_v2(
    kc_id: str,
    params: dict[str, Any] | None = None,
    *,
    require_visual_quality: bool = True,
) -> dict[str, Any] | None:
    """Return Stage 2D-A1 diagram record for ``kc_id`` (with ``rendered_svg``), or ``None``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return None
    candidates = _load_diagrams_v2_subject(sid).get(str(kc_id).strip())
    if not candidates:
        return None
    for rec in candidates:
        try:
            rendered_svg = instantiate_diagram_v2_svg(rec, params=params)
        except ValueError:
            continue
        if not rendered_svg:
            continue
        if require_visual_quality:
            ok, _ = validate_diagram_v2_visual_quality(rendered_svg)
            if not ok:
                continue
        out = dict(rec)
        out["rendered_svg"] = rendered_svg
        return out
    return None


def get_whiteboard_frames(kc_id: str) -> dict[str, Any] | None:
    """Return Stage 2D-A3 whiteboard frames record for ``kc_id``, or ``None``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return None
    return _load_whiteboard_frames_subject(sid).get(str(kc_id).strip())


def get_kaoyan_bilingual(kc_id: str) -> list[dict[str, Any]]:
    """Return Stage 2C-3B Kaoyan bilingual pack entries for ``kc_id``, or ``[]``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return []
    return list(_load_kaoyan_bilingual_subject(sid).get(str(kc_id).strip(), ()))


def get_kaoyan_enrichment(kc_id: str) -> dict[str, Any]:
    """Return structured Kaoyan enrichment (660 traps, step0 trees, multi-method cards, variants)."""
    clean_kc = str(kc_id or "").strip()
    sid = _extract_subject_id(clean_kc)
    rows = get_kaoyan_bilingual(clean_kc) if sid else []
    traps: list[dict[str, Any]] = []
    step0_trees: list[dict[str, Any]] = []
    multi_method_cards: list[dict[str, Any]] = []
    variant_items: list[dict[str, Any]] = []

    for row in rows:
        item_id = str(row.get("item_id") or "").strip()
        if row.get("card_id") or "standard_method_zh" in row:
            multi_method_cards.append(row)
        elif item_id.startswith("ky660_") or "trap_takeaway_zh" in row:
            traps.append(row)
        elif item_id.startswith("kystep0_") or "step0_visual_signal_zh" in row:
            step0_trees.append(row)
        else:
            variant_items.append(row)

    return {
        "kc_id": clean_kc,
        "subject_id": sid,
        "has_enrichment": bool(traps or step0_trees or multi_method_cards or variant_items),
        "traps": traps,
        "step0_trees": step0_trees,
        "multi_method_cards": multi_method_cards,
        "variant_items": variant_items,
    }


def list_international_courses() -> list[dict[str, Any]]:
    """Lazy-load metadata catalog for the 4 Apache-2.0 international open-core courses."""
    courses: list[dict[str, Any]] = []
    for cid in _INTL_COURSE_IDS:
        data = _load_international_course_data(cid)
        if not data:
            continue
        kcs_by_id = data["kcs_by_id"]
        wbs_by_id = data["wbs_by_id"]
        all_ids = data["all_ids"]
        units_map: dict[str, dict[str, str]] = {}
        for kid in all_ids:
            kc_row = kcs_by_id.get(kid) or {}
            wb_row = wbs_by_id.get(kid) or {}
            uid = str(kc_row.get("unit_id") or wb_row.get("unit_id") or "").strip()
            if uid and uid not in units_map:
                units_map[uid] = {
                    "unit_id": uid,
                    "unit_en": str(kc_row.get("unit_en") or wb_row.get("unit_en") or uid).strip(),
                    "unit_zh": str(kc_row.get("unit_zh") or wb_row.get("unit_zh") or "").strip(),
                }
        courses.append(
            {
                "course_id": data["course_id"],
                "course_en": data["course_en"],
                "course_zh": data["course_zh"],
                "license": data["license"],
                "kc_count": len(kcs_by_id),
                "whiteboard_count": len(wbs_by_id),
                "total_rows": data["row_count"],
                "total_kcs": len(all_ids),
                "units": [units_map[u] for u in sorted(units_map)],
            }
        )
    return courses


def get_international_kcs(course_id: str) -> list[dict[str, Any]]:
    """Return merged bilingual KC metadata list for an international course ``course_id``."""
    data = _load_international_course_data(course_id)
    if not data:
        return []
    kcs_by_id = data["kcs_by_id"]
    wbs_by_id = data["wbs_by_id"]
    intl_bindings = _load_intl_bindings()
    items: list[dict[str, Any]] = []
    for kid in data["all_ids"]:
        kc_row = kcs_by_id.get(kid) or {}
        wb_row = wbs_by_id.get(kid) or {}
        items.append(
            {
                "kc_id": kid,
                "course_id": data["course_id"],
                "unit_id": str(kc_row.get("unit_id") or wb_row.get("unit_id") or "").strip(),
                "unit_en": str(kc_row.get("unit_en") or wb_row.get("unit_en") or "").strip(),
                "unit_zh": str(kc_row.get("unit_zh") or wb_row.get("unit_zh") or "").strip(),
                "kc_en": str(kc_row.get("kc_en") or wb_row.get("kc_en") or kid).strip(),
                "kc_zh": str(kc_row.get("kc_zh") or wb_row.get("kc_zh") or "").strip(),
                "license": str(kc_row.get("license") or data["license"] or "Apache-2.0").strip(),
                "has_whiteboard": bool(wb_row and wb_row.get("frames")),
                "has_diagram": bool(str(kc_row.get("diagram_svg") or "").strip()),
                "has_feynman": bool(kc_row.get("feynman_card")),
                "has_problem": bool(kc_row.get("problem_spec")),
                "has_interactive_lab": kid in intl_bindings,
            }
        )
    return items


def get_international_whiteboard(kc_id: str) -> dict[str, Any] | None:
    """Return merged international whiteboard + KC record for ``kc_id``, or ``None``."""
    clean_kc = str(kc_id or "").strip()
    cid = _extract_intl_course_id(clean_kc)
    candidate_courses = [cid] if cid else list(_INTL_COURSE_IDS)
    for course_id in candidate_courses:
        data = _load_international_course_data(course_id)
        if not data:
            continue
        wb_row = data["wbs_by_id"].get(clean_kc)
        kc_row = data["kcs_by_id"].get(clean_kc)
        if wb_row is None and kc_row is None:
            continue
        merged: dict[str, Any] = {}
        if kc_row:
            merged.update(kc_row)
        if wb_row:
            merged.update(wb_row)
            if kc_row and kc_row.get("unit_zh") and not merged.get("unit_zh"):
                merged["unit_zh"] = kc_row["unit_zh"]
        merged.setdefault("kc_id", clean_kc)
        merged.setdefault("course_id", data["course_id"])
        merged.setdefault("course_en", data["course_en"])
        merged.setdefault("course_zh", data["course_zh"])
        merged.setdefault("license", data["license"])
        binding = _load_intl_bindings().get(clean_kc)
        if binding is not None:
            merged["visualizer_binding"] = {
                k: (dict(v) if isinstance(v, dict) else v) for k, v in binding.items()
            }
        return merged
    return None


def get_feynman_card(kc_id: str, *, include_quarantined: bool = False) -> dict[str, Any] | None:
    """Return the pre-baked Feynman intuition card for ``kc_id``, or ``None``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return None
    row = _lookup_tutor_card(_load_feynman_subject(sid), kc_id)
    if not include_quarantined and _is_quarantined_row(row):
        return None
    return row


@lru_cache(maxsize=1)
def _load_calculus_guidance() -> dict[str, Any]:
    """Share the old-pack fixes with the bank reader without importing the course registry."""
    path = Path(__file__).with_name("calculus_guidance.json")
    return json.loads(path.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _installed_step_repairs() -> dict[str, Any]:
    path = Path(__file__).with_name("tutor_steps_1_2_13.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _match_installed_steps(row: dict[str, Any]) -> dict[str, Any]:
    """Repair the exact published lists in memory, leaving later course edits alone."""
    repair = _installed_step_repairs().get(row.get("sub_kc_id"))
    if not repair:
        return row
    original = repair["steps"]
    if row.get("step_branches") != original or row.get("step_branch_index") != {
        item["step_id"]: item for item in original
    }:
        return row
    rows = repair.get("replace") or [*original, repair["append"]]
    branches = [dict(branch) for branch in rows]
    fixed = {
        **row,
        "step_branches": branches,
        "step_branch_index": {branch["step_id"]: branch for branch in branches},
    }
    prompts = repair.get("questions")
    questions = row.get("misconception_socratic_branches")
    index = row.get("misconception_index")
    if not prompts or not isinstance(questions, list) or not isinstance(index, dict):
        return fixed
    updates = {}
    for item in questions:
        if not isinstance(item, dict):
            continue
        code = item.get("code")
        if (
            code in prompts
            and index.get(code) == item
            and item.get("socratic_zh") == prompts[code][0]
        ):
            updates[code] = {**item, "socratic_zh": prompts[code][1]}
    if updates:
        fixed["misconception_socratic_branches"] = [
            updates.get(item.get("code"), item) if isinstance(item, dict) else item
            for item in questions
        ]
        fixed["misconception_index"] = {**index, **updates}
    return fixed


def match_step_guidance(row: dict[str, Any]) -> dict[str, Any]:
    """Keep the step list and its lookup index consistent without editing the cache."""
    changes = _load_calculus_guidance()["branches"].get(row.get("sub_kc_id"))
    if not changes:
        return row
    branches = row.get("step_branches")
    index = row.get("step_branch_index")
    if not isinstance(branches, list) or not isinstance(index, dict):
        return row
    updates = {}
    for branch in branches:
        if not isinstance(branch, dict):
            continue
        key = branch.get("step_id")
        if key not in changes or branch != index.get(key):
            continue
        corrections = {
            field: new for field, (old, new) in changes[key].items() if branch.get(field) == old
        }
        if corrections:
            updates[key] = {**branch, **corrections}
    if not updates:
        return row
    return {
        **row,
        "step_branches": [
            updates.get(branch.get("step_id"), branch) if isinstance(branch, dict) else branch
            for branch in branches
        ],
        "step_branch_index": {**index, **updates},
    }


def get_tutor_tree(kc_id: str, *, include_quarantined: bool = False) -> dict[str, Any] | None:
    """Return the pre-baked tutor tree record for ``kc_id``, or ``None``."""
    sid = _extract_subject_id(kc_id)
    if not sid:
        return None
    row = _lookup_tutor_card(_load_trees_subject(sid), kc_id)
    if not include_quarantined and _is_quarantined_row(row):
        return None
    if row is not None:
        row = _match_installed_steps(row)
        if sid == "u_calc":
            return match_step_guidance(row)
    return row


def get_step_branch(kc_id: str, step_id: str) -> dict[str, Any] | None:
    """Return the step-level guidance branch for ``(kc_id, step_id)``, or ``None``."""
    tree = get_tutor_tree(kc_id)
    if not tree:
        return None
    clean_step = str(step_id or "").strip()
    if not clean_step:
        return None
    idx = tree.get("step_branch_index")
    if isinstance(idx, dict):
        hit = idx.get(clean_step)
        if isinstance(hit, dict):
            return hit
    for item in tree.get("step_branches") or ():
        if isinstance(item, dict) and str(item.get("step_id") or "").strip() == clean_step:
            return item
    return None


def get_misconception_branch(kc_id: str, code: str) -> dict[str, Any] | None:
    """Return the Socratic misconception rebuttal branch for ``(kc_id, code)``, or ``None``."""
    tree = get_tutor_tree(kc_id)
    if not tree:
        return None
    clean_code = str(code or "").strip()
    if not clean_code:
        return None
    idx = tree.get("misconception_index")
    if isinstance(idx, dict):
        hit = idx.get(clean_code)
        if isinstance(hit, dict):
            return hit
    for item in tree.get("misconception_socratic_branches") or ():
        if isinstance(item, dict) and str(item.get("code") or "").strip() == clean_code:
            return item
    return None


def get_unit_boss_problems(
    subject_id: str,
    unit_id: str,
    *,
    include_quarantined: bool = False,
) -> list[dict[str, Any]]:
    """Return all capstone boss problems for ``(subject_id, unit_id)``, or ``[]``."""
    clean_sid = str(subject_id or "").strip()
    clean_uid = str(unit_id or "").strip()
    if not clean_sid or not clean_uid or not _SAFE_SUBJECT_RE.fullmatch(clean_sid):
        return []
    rows = list(_load_boss_subject(clean_sid).get(clean_uid, ()))
    if include_quarantined:
        return rows
    return [r for r in rows if not _is_quarantined_row(r)]


def get_bridge_micro_lesson(edge_id: str) -> dict[str, Any] | None:
    """Return the cross-subject bridge micro-lesson for ``edge_id``, or ``None``."""
    clean_eid = str(edge_id or "").strip()
    if not clean_eid:
        return None
    bridges = _load_bridges()
    direct = bridges.get(clean_eid)
    if direct is not None:
        return direct
    if "->" in clean_eid:
        src, dst = (part.strip() for part in clean_eid.split("->", 1))
        for row in bridges.values():
            local_kc = str(row.get("local_sub_kc_id") or "").strip()
            targets = [
                str(t).strip() for t in (row.get("target_sub_kc_ids") or ()) if str(t).strip()
            ]
            if (local_kc == src and dst in targets) or (local_kc == dst and src in targets):
                return row
    return None


def find_bridge_micro_lesson(src_kc: str, dst_kc: str) -> dict[str, Any] | None:
    """Find a cross-subject bridge micro-lesson matching ``(src_kc, dst_kc)`` in either direction."""
    s_kc = str(src_kc or "").strip()
    d_kc = str(dst_kc or "").strip()
    if not s_kc or not d_kc:
        return None
    return get_bridge_micro_lesson(f"{s_kc}->{d_kc}")


def _resolve_step_branch_with_fallback(kc_id: str, step_id: str | None) -> dict[str, Any] | None:
    clean_step = str(step_id or "").strip()
    if clean_step:
        branch = get_step_branch(kc_id, clean_step)
        if branch is not None:
            return branch
    branch = get_step_branch(kc_id, "s1")
    if branch is not None:
        return branch
    tree = get_tutor_tree(kc_id)
    if tree:
        branches = tree.get("step_branches") or ()
        if branches and isinstance(branches[0], dict):
            return branches[0]
    return None


def _format_pitfalls(card: dict[str, Any]) -> str:
    pitfalls = card.get("top3_pitfalls_zh") or ()
    lines: list[str] = []
    for item in pitfalls:
        if isinstance(item, dict):
            tip = str(item.get("tip_zh") or "").strip()
            if tip:
                lines.append(f"- {tip}")
    return "\n".join(lines)


def match_prebaked_reply(
    kc_id: str,
    step_id: str | None = None,
    user_query: str = "",
    misconception_code: str | None = None,
    *,
    allow_generic_fallback: bool = False,
) -> dict[str, str] | None:
    """Deterministically match a pre-baked tutor reply in < 10 ms (0 LLM, 0 DB)."""
    clean_kc = str(kc_id or "").strip()
    if not _extract_subject_id(clean_kc):
        return None
    clean_step = str(step_id or "").strip()
    clean_query = str(user_query or "").strip()
    clean_code = str(misconception_code or "").strip()

    if clean_code:
        m_branch = get_misconception_branch(clean_kc, clean_code)
        if m_branch is not None:
            text = str(m_branch.get("socratic_zh") or "").strip()
            if text:
                return {
                    "kind": "misconception",
                    "text": text,
                    "kc_id": clean_kc,
                    "step_id": clean_step,
                    "misconception_code": clean_code,
                }

    if clean_query:
        if _WHY_STEP_RE.search(clean_query):
            branch = _resolve_step_branch_with_fallback(clean_kc, clean_step)
            if branch is not None:
                text = str(branch.get("why_this_step_zh") or "").strip()
                if text:
                    return {
                        "kind": "why_this_step",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": str(branch.get("step_id") or clean_step or "s1"),
                        "misconception_code": "",
                    }

        if _ANALOGY_RE.search(clean_query):
            branch = _resolve_step_branch_with_fallback(clean_kc, clean_step)
            if branch is not None:
                text = str(branch.get("everyday_analogy_zh") or "").strip()
                if text:
                    return {
                        "kind": "everyday_analogy",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": str(branch.get("step_id") or clean_step or "s1"),
                        "misconception_code": "",
                    }
            card = get_feynman_card(clean_kc)
            if card is not None:
                text = str(card.get("intuition_30s_zh") or "").strip()
                if text:
                    return {
                        "kind": "everyday_analogy",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": clean_step,
                        "misconception_code": "",
                    }

        if _WHY_INVENT_RE.search(clean_query):
            card = get_feynman_card(clean_kc)
            if card is not None:
                text = str(card.get("why_invent_zh") or "").strip()
                if text:
                    return {
                        "kind": "why_invent",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": clean_step,
                        "misconception_code": "",
                    }

        if _BOUNDARY_RE.search(clean_query):
            card = get_feynman_card(clean_kc)
            if card is not None:
                text = str(card.get("boundary_counterexample_zh") or "").strip()
                if text:
                    return {
                        "kind": "boundary",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": clean_step,
                        "misconception_code": "",
                    }

        if _PITFALL_RE.search(clean_query):
            card = get_feynman_card(clean_kc)
            if card is not None:
                text = _format_pitfalls(card)
                if text:
                    return {
                        "kind": "top3_pitfalls",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": clean_step,
                        "misconception_code": "",
                    }

        if _INTUITION_RE.search(clean_query):
            card = get_feynman_card(clean_kc)
            if card is not None:
                text = str(card.get("intuition_30s_zh") or "").strip()
                if text:
                    return {
                        "kind": "feynman_intuition",
                        "text": text,
                        "kc_id": clean_kc,
                        "step_id": clean_step,
                        "misconception_code": "",
                    }

    if allow_generic_fallback:
        card = get_feynman_card(clean_kc)
        if card is not None:
            text = str(card.get("intuition_30s_zh") or "").strip()
            if text:
                return {
                    "kind": "feynman_intuition",
                    "text": text,
                    "kc_id": clean_kc,
                    "step_id": clean_step,
                    "misconception_code": "",
                }

    return None


__all__ = [
    "PREBAKED_INTENT_RE",
    "clear_caches",
    "pack_generation",
    "clear_registered_pack_roots",
    "find_bridge_micro_lesson",
    "get_bridge_micro_lesson",
    "get_diagram_v2",
    "get_feynman_card",
    "get_international_kcs",
    "get_international_whiteboard",
    "get_kaoyan_bilingual",
    "get_kaoyan_enrichment",
    "get_misconception_branch",
    "get_source_slice_refs",
    "get_step_branch",
    "get_tutor_tree",
    "get_unit_boss_problems",
    "get_variant_specs",
    "get_whiteboard_frames",
    "instantiate_diagram_v2_svg",
    "list_international_courses",
    "list_registered_pack_roots",
    "match_prebaked_reply",
    "register_pack_root",
    "resolve_pack_file",
    "unregister_pack_root",
    "validate_diagram_v2_visual_quality",
]

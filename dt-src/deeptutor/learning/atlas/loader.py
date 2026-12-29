"""Singleton registry loader for the offline STEM Mastery Atlas (split v2 with lazy subject loading)."""

from __future__ import annotations

import ast
from collections import deque
from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import threading
from typing import TYPE_CHECKING, Any, Literal
import warnings

from pydantic import ValidationError

from deeptutor.learning.models import (
    AtlasSubKcV2,
    CrossSubjectBridgeRef,
    CurriculumPlanV2,
    KnowledgeTier,
    StepScaffoldProblemSpec,
)

if TYPE_CHECKING:
    from .diagnostic_templates import DiagnosticItem
    from .pack_manifest import CurriculumPackManifest


def __getattr__(name: str) -> Any:
    if name == "DiagnosticItem":
        from .diagnostic_templates import DiagnosticItem

        return DiagnosticItem
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


_DEFAULT_ATLAS_DIR = Path(__file__).parent
_DEFAULT_ALIAS_MAP_PATH = _DEFAULT_ATLAS_DIR / "legacy_v1_alias_map.json"
_DEFAULT_SYMBOL_BRIDGES_PATH = _DEFAULT_ATLAS_DIR / "default_symbol_bridges.json"

_INTERNAL_OUTLINE_META_RE = re.compile(
    r"\s*[（(]\s*(?:\*\*)?\s*(?:"
    r"科内并行起点(?:\s*[#＃]?\d+)?"
    r"|[MI]\d+[a-z]?"
    r"|L[0-2]"
    r"|Tier\s*[A-C]"
    r"|(?:0|零)\s*依赖[^（）()]*"
    r"|无前置[^（）()]*"
    r"|必做(?:实验)?(?:\s*[#＃]?[A-Za-z]?\d+[a-z]?|\s+[A-Za-z]\d+[a-z]?|[^（）()]*)?"
    r"|(?:必修|选必|选择性必修)[一二三四五1-5](?:\s*Ch\.\s*\d+)?[^（）()]*"
    r")\s*(?:\*\*)?\s*[）)]"
    r"|\s*(?:【缺口[①-⑩\d]+】|\[补缺\]|【补缺】|\[整章补齐\]|【整章补齐】)",
    re.IGNORECASE,
)


def _strip_internal_outline_markers(raw: Any) -> str:
    s = str(raw or "").strip()
    if not s:
        return ""
    prev = None
    while prev != s:
        prev = s
        s = _INTERNAL_OUTLINE_META_RE.sub("", s).strip()
    return re.sub(r"\s{2,}", " ", s).strip()


_SUBJECT_META_DEFAULTS: dict[str, dict[str, str]] = {
    "j_math": {
        "grade_band": "junior_high",
        "name_zh": "初中数学",
        "name_en": "Junior High Mathematics",
        "symbol_preset": "math_basic",
        "default_verifier_plugin": "math_school",
    },
    "j_phys": {
        "grade_band": "junior_high",
        "name_zh": "初中物理",
        "name_en": "Junior High Physics",
        "symbol_preset": "phys_basic",
        "default_verifier_plugin": "physics",
    },
    "j_chem": {
        "grade_band": "junior_high",
        "name_zh": "初中化学",
        "name_en": "Junior High Chemistry",
        "symbol_preset": "chem_basic",
        "default_verifier_plugin": "chemistry",
    },
    "j_bio": {
        "grade_band": "junior_high",
        "name_zh": "初中生物",
        "name_en": "Junior High Biology",
        "symbol_preset": "bio_basic",
        "default_verifier_plugin": "biology",
    },
    "h_math": {
        "grade_band": "high_school",
        "name_zh": "高中数学",
        "name_en": "High School Mathematics",
        "symbol_preset": "math_hs",
        "default_verifier_plugin": "math_school",
    },
    "h_phys": {
        "grade_band": "high_school",
        "name_zh": "高中物理",
        "name_en": "High School Physics",
        "symbol_preset": "phys_hs",
        "default_verifier_plugin": "physics",
    },
    "h_chem": {
        "grade_band": "high_school",
        "name_zh": "高中化学",
        "name_en": "High School Chemistry",
        "symbol_preset": "chem_hs",
        "default_verifier_plugin": "chemistry",
    },
    "h_bio": {
        "grade_band": "high_school",
        "name_zh": "高中生物",
        "name_en": "High School Biology",
        "symbol_preset": "bio_hs",
        "default_verifier_plugin": "biology",
    },
    "u_calc": {
        "grade_band": "university",
        "name_zh": "大学微积分/高等数学",
        "name_en": "University Calculus",
        "symbol_preset": "univ_calc",
        "default_verifier_plugin": "u_calc",
    },
    "u_linalg": {
        "grade_band": "university",
        "name_zh": "大学线性代数",
        "name_en": "University Linear Algebra",
        "symbol_preset": "univ_linalg",
        "default_verifier_plugin": "u_linalg",
    },
    "u_prob": {
        "grade_band": "university",
        "name_zh": "大学概率论与数理统计",
        "name_en": "University Probability & Statistics",
        "symbol_preset": "univ_prob",
        "default_verifier_plugin": "u_prob",
    },
    "u_discrete": {
        "grade_band": "university",
        "name_zh": "大学离散数学",
        "name_en": "University Discrete Mathematics",
        "symbol_preset": "univ_discrete",
        "default_verifier_plugin": "math_school",
    },
}


@dataclass(frozen=True, slots=True)
class AtlasModuleSpec:
    module_id: str
    order: int
    name_zh: str
    objective_zh: str
    kc_ids: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class SubjectSpec:
    subject_id: str
    grade_band: str
    name_zh: str
    name_en: str
    symbol_preset: str
    default_verifier_plugin: str
    modules: list[AtlasModuleSpec] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class AtlasKcSpec:
    atlas_kc_id: str
    subject_id: str
    module_id: str
    grade_band: str
    name_zh: str
    kp_type: Literal["memory", "concept", "procedure", "design"]
    est_minutes: int
    difficulty_tier: int
    prerequisite_ids: list[str]
    visualizer_binding: dict[str, Any]
    symbol_bridge: list[dict[str, str]]
    feynman_check: dict[str, Any]
    verifier_binding: dict[str, str]
    misconception_codes: list[str]
    placement_anchor: bool
    diagnostic_template_id: str
    ladder_template_id: str
    template_quality: Literal["dedicated", "generic", "module_level", "dedicated_verified"] = (
        "generic"
    )
    tier: KnowledgeTier = "A"
    unit_id: str = ""
    topic_id: str = ""
    semester_order: int = 1
    hs_term: int | None = None
    global_semester_order: int | None = None
    course_phase: int | None = None
    kaoyan_tracks: list[str] = field(default_factory=list)
    soft_reference_ids: list[str] = field(default_factory=list)
    legacy_v1_kc_ids: list[str] = field(default_factory=list)
    cross_subject_bridges: list[CrossSubjectBridgeRef] = field(default_factory=list)
    is_placement_anchor: bool = False


def _default_feynman_check(kc_name: str) -> dict[str, Any]:
    return {
        "prompt_zh": f"用自己的话解释「{kc_name}」最关键的成立条件或易错边界是什么？",
        "must_include_any": [
            ["条件", "前提", "定义", "守恒", "方向", "范围", "配对", "比例", "符号"]
        ],
        "trap_patterns": ["背口诀", "差不多", "书上写的"],
    }


def _normalize_visualizer_binding(vb_raw: dict[str, Any] | None) -> dict[str, Any]:
    raw = dict(vb_raw or {})
    raw_scene_id = raw.get("scene_id")
    scene_id = str(raw_scene_id).strip() if raw_scene_id is not None else ""
    normalized: dict[str, Any] = {
        "engine": str(raw.get("engine") or "interactive_math"),
        "optional_upgrade_engine": raw.get("optional_upgrade_engine"),
        "template_id": raw.get("template_id"),
        "scene_id": scene_id or None,
        "default_params": dict(raw.get("default_params") or {}),
    }
    if raw.get("param_profile") is not None:
        normalized["param_profile"] = str(raw["param_profile"]).strip()
    if raw.get("geom_engine") is not None:
        geom_engine = str(raw["geom_engine"]).strip()
        if geom_engine:
            normalized["geom_engine"] = geom_engine
    return normalized


_SAFE_EXPR_FUNCS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "int": int,
    "float": float,
    "str": str,
    "len": len,
    "sum": sum,
    "sqrt": math.sqrt,
    "ceil": math.ceil,
    "floor": math.floor,
    "gcd": math.gcd,
    "lcm": math.lcm,
    "Fraction": Fraction,
}

_SAFE_MATH_ATTRS: dict[str, Any] = {
    "sqrt": math.sqrt,
    "ceil": math.ceil,
    "floor": math.floor,
    "gcd": math.gcd,
    "lcm": math.lcm,
    "fabs": math.fabs,
}

_LATEX_ARG_CMDS_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|cfrac|binom|dbinom|tbinom|sqrt|text|mathrm|mathbf|overline|underline|hat|vec|bar|tilde)(?:\[[^\]]*\])?$"
)
_LATEX_TEXT_LITERAL_CMDS_RE = re.compile(
    r"\\(?:text|mathrm|mathbf|operatorname|mathcal|mathbb|mathsf|mathtt)$"
)
_LATEX_SCRIPT_OP_BASE_RE = re.compile(r"\\(?:int|iint|iiint|oint|sum|prod|lim|bigcup|bigcap)$")
_LATEX_CHEM_SUB_BASE_RE = re.compile(r"\\(?:text|mathrm)\{[A-Za-z]{1,6}\}$")
_LATEX_MATRIX_OP_BASE_RE = re.compile(
    r"(?:[A-Z\)\]]|\\(?:mathbf|mathrm|vec|hat|bar|tilde|overline)\{[^{}]+\})$"
)
_LATEX_FRAC_SECOND_ARG_RE = re.compile(
    r"\\(?:frac|dfrac|tfrac|cfrac|binom|dbinom|tbinom)\{[^{}]*\}$"
)
_LATEX_TEXT_SPAN_RE = re.compile(r"\\(?:text|mathrm|mathbf)\{[^{}]*\}")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _preprocess_js_ternary(expr: str) -> str:
    """Convert JS-style `cond ? a : b` outside string quotes into Python `IfExp` syntax."""
    if "?" not in expr:
        return expr

    def _convert_segment(seg: str) -> str:
        depth = 0
        q_idx = -1
        c_idx = -1
        sq = False
        dq = False
        idx = 0
        while idx < len(seg):
            ch = seg[idx]
            if ch == "\\" and (sq or dq):
                idx += 2
                continue
            if ch == "'" and not dq:
                sq = not sq
            elif ch == '"' and not sq:
                dq = not dq
            elif not sq and not dq:
                if ch in "([{":
                    depth += 1
                elif ch in ")]}":
                    depth -= 1
                elif depth == 0:
                    if ch == "?" and q_idx == -1:
                        q_idx = idx
                    elif ch == ":" and q_idx != -1 and c_idx == -1:
                        c_idx = idx
                        break
            idx += 1
        if q_idx != -1 and c_idx != -1:
            cond = seg[:q_idx].strip()
            t_br = _convert_segment(seg[q_idx + 1 : c_idx].strip())
            f_br = _convert_segment(seg[c_idx + 1 :].strip())
            return f"({t_br}) if ({cond}) else ({f_br})"
        return seg

    out: list[str] = []
    depth = 0
    sq = False
    dq = False
    start = 0
    i = 0
    n = len(expr)
    while i < n:
        ch = expr[i]
        if ch == "\\" and (sq or dq):
            i += 2
            continue
        if ch == "'" and not dq:
            sq = not sq
        elif ch == '"' and not sq:
            dq = not dq
        elif not sq and not dq:
            if ch == "[":
                if depth == 0:
                    out.append(expr[start : i + 1])
                    start = i + 1
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    out.append(_convert_segment(expr[start:i]))
                    out.append("]")
                    start = i + 1
        i += 1
    out.append(expr[start:])
    return _convert_segment("".join(out))


def _eval_ast_node(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_ast_node(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id == "True":
            return True
        if node.id == "False":
            return False
        if node.id == "None":
            return None
        raise NameError(node.id)
    if isinstance(node, ast.List):
        return [_eval_ast_node(el, env) for el in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_eval_ast_node(el, env) for el in node.elts)
    if isinstance(node, ast.UnaryOp):
        val = _eval_ast_node(node.operand, env)
        if isinstance(node.op, ast.UAdd):
            return +val
        if isinstance(node.op, ast.USub):
            return -val
        if isinstance(node.op, ast.Not):
            return not val
        raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _eval_ast_node(node.left, env)
        right = _eval_ast_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
        if isinstance(node.op, ast.FloorDiv):
            return left // right
        if isinstance(node.op, ast.Mod):
            return left % right
        if isinstance(node.op, ast.Pow):
            return left**right
        raise ValueError(f"Unsupported binary op: {type(node.op).__name__}")
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            res: Any = True
            for operand in node.values:
                res = _eval_ast_node(operand, env)
                if not res:
                    return res
            return res
        if isinstance(node.op, ast.Or):
            res = False
            for operand in node.values:
                res = _eval_ast_node(operand, env)
                if res:
                    return res
            return res
        raise ValueError(f"Unsupported bool op: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_ast_node(node.left, env)
        for op, comp in zip(node.ops, node.comparators, strict=True):
            right = _eval_ast_node(comp, env)
            if isinstance(op, ast.Eq):
                ok = left == right
            elif isinstance(op, ast.NotEq):
                ok = left != right
            elif isinstance(op, ast.Lt):
                ok = left < right
            elif isinstance(op, ast.LtE):
                ok = left <= right
            elif isinstance(op, ast.Gt):
                ok = left > right
            elif isinstance(op, ast.GtE):
                ok = left >= right
            elif isinstance(op, ast.In):
                ok = left in right
            elif isinstance(op, ast.NotIn):
                ok = left not in right
            else:
                raise ValueError(f"Unsupported compare op: {type(op).__name__}")
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        cond = _eval_ast_node(node.test, env)
        return _eval_ast_node(node.body if cond else node.orelse, env)
    if isinstance(node, ast.Subscript):
        container = _eval_ast_node(node.value, env)
        key = _eval_ast_node(node.slice, env)
        return container[key]
    if isinstance(node, ast.Attribute):
        if (
            isinstance(node.value, ast.Name)
            and node.value.id == "math"
            and node.attr in _SAFE_MATH_ATTRS
        ):
            return _SAFE_MATH_ATTRS[node.attr]
        raise ValueError(f"Unsupported attribute access: {node.attr}")
    if isinstance(node, ast.Call):
        fn: Any = None
        if isinstance(node.func, ast.Name):
            fn = _SAFE_EXPR_FUNCS.get(node.func.id)
        elif (
            isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "math"
        ):
            fn = _SAFE_MATH_ATTRS.get(node.func.attr)
        if fn is None:
            raise ValueError("Unsupported call target")
        args = [_eval_ast_node(arg, env) for arg in node.args]
        kwargs = {kw.arg: _eval_ast_node(kw.value, env) for kw in node.keywords if kw.arg}
        return fn(*args, **kwargs)
    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


def _safe_ast_eval_expr(expr: str, env: dict[str, Any]) -> Any:
    prepared = _preprocess_js_ternary(str(expr or "").strip())
    prepared = _rawify_expr_quotes(prepared)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        tree = ast.parse(prepared, mode="eval")
    return _eval_ast_node(tree, env)


def _rawify_expr_quotes(expr: str) -> str:
    """Prefix unprefixed string literals with `r` so LaTeX `\\tan` is not unescaped as TAB."""
    if "\\" not in expr:
        return expr

    def _repl(match: re.Match[str]) -> str:
        prefix, quote, body = match.group(1), match.group(2), match.group(3)
        if prefix or body.endswith("\\"):
            return match.group(0)
        return f"r{quote}{body}{quote}"

    return re.sub(r"([rRfFbBuU]?)(['\"])((?:\\.|[^\\])*?)\2", _repl, expr)


def _format_template_value(val: Any) -> str:
    if isinstance(val, bool):
        return str(val)
    if isinstance(val, float):
        if math.isfinite(val) and val.is_integer():
            return str(int(val))
        return f"{val:g}" if abs(val) >= 1e-6 else str(val)
    return str(val)


def _find_matching_brace(text: str, open_idx: int) -> int:
    depth = 0
    i = open_idx
    n = len(text)
    while i < n:
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return -1


def _strip_non_latex_dollar_braces(text: str) -> str:
    """Strip `$` from JS-style `${var}` placeholders while preserving balanced LaTeX `$...$`."""
    out: list[str] = []
    i = 0
    n = len(text)
    in_display = False
    in_inline = False
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            out.append(text[i : i + 2])
            i += 2
            continue
        if ch == "$":
            if i + 1 < n and text[i + 1] == "$":
                in_display = not in_display
                out.append("$$")
                i += 2
                continue
            if not in_display and not in_inline and i + 1 < n and text[i + 1] == "{":
                end_b = _find_matching_brace(text, i + 1)
                if end_b != -1:
                    after = text[end_b + 1 :]
                    m_next = re.search(r"(?<!\\)\$", after)
                    if m_next is None:
                        i += 1
                        continue
                    if m_next.start() + 1 < len(after) and after[m_next.start() + 1] in {"$", "{"}:
                        i += 1
                        continue
                    between = after[: m_next.start()]
                    between_no_text = _LATEX_TEXT_SPAN_RE.sub("", between)
                    if "${" in between or _CJK_RE.search(between_no_text):
                        i += 1
                        continue
                    in_inline = True
                    out.append("$")
                    i += 1
                    continue
            in_inline = not in_inline
            out.append("$")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _label_composite_choices(env: dict[str, Any]) -> None:
    """Keep atomic answers reusable while naming each claim in a compound choice."""
    labels = env.pop("claim_labels_zh", None)
    if not labels:
        return
    expanded = {}
    for key in ("ok", "w1", "w2", "w3"):
        parts = env[key].split("　")
        if not all(part.startswith(m) for m, part in zip("①②③④", parts)):
            raise ValueError("Expected numbered claims for labelled options")
        expanded[key] = "　".join(
            part[0] + before + part[1:] + after
            for part, (before, after) in zip(parts, labels, strict=True)
        )
    env.update(expanded)


class AtlasRegistry:
    """Read-only, in-memory indexed STEM Mastery Atlas registry (split v2 with lazy subject loading)."""

    def __init__(
        self,
        atlas_path: Path | None = None,
        *,
        v2_root: Path | None = None,
        hybrid: bool = False,
        allow_default_cn_pack: bool = True,
    ) -> None:
        self._subjects: dict[str, SubjectSpec] = {}
        self._kcs: dict[str, AtlasKcSpec] = {}
        self._subject_kcs: dict[str, list[AtlasKcSpec]] = {}
        self._edges: list[tuple[str, str]] = []
        self._dependents: dict[str, list[str]] = {}
        self._v2_plans: dict[str, CurriculumPlanV2] = {}
        self._v1_to_v2: dict[str, list[str]] = {}
        self._v2_to_v1: dict[str, list[str]] = {}
        self._default_bridges: dict[str, list[dict[str, str]]] = {}
        self._v2_index: dict[str, Any] | None = None
        self._unit_bank_cache: dict[tuple[str, str], dict[str, Any]] = {}
        self._subject_dirs: dict[str, Path] = {}
        self._subject_bank_dirs: dict[str, Path] = {}
        self._mounted_banks_roots: list[Path] = []
        self._mounted_packs: dict[str, tuple[Path, CurriculumPackManifest]] = {}
        self._subject_mount_hooks: dict[str, dict[str, Any]] = {}
        self._intl_subject_packs: dict[str, Path] = {}
        self._loaded_subjects: set[str] = set()
        self._all_subjects_loaded: bool = False
        self._load_lock = threading.RLock()
        self._kcs_version: int = 0
        self._kc_by_id_cf_cache: dict[str, AtlasKcSpec] = {}
        self._kc_by_id_cf_version: int = -1
        self._module_map_cache: dict[str, AtlasModuleSpec] = {}
        self._module_map_version: int = -1
        self._module_summaries_cache: dict[str, dict[str, Any]] = {}

        resolved_path = Path(atlas_path) if atlas_path is not None else None
        resolved_v2 = Path(v2_root) if v2_root is not None else None

        # Directory passed as atlas_path -> treat as v2_root
        if resolved_path is not None and resolved_path.is_dir():
            if resolved_v2 is None:
                resolved_v2 = resolved_path
                resolved_path = None

        if resolved_path is None and resolved_v2 is None and not allow_default_cn_pack:
            self.v2_root = None
            self._v2_root = None
            self._banks_root = Path(__file__).with_name("banks")
            self.atlas_path = _DEFAULT_ATLAS_DIR
            self.schema_version = "stem_atlas_v2"
            self._all_subjects_loaded = True
            return

        # No-arg AtlasRegistry() defaults to pure v2 split-atlas directory
        if resolved_path is None and resolved_v2 is None:
            resolved_v2 = _DEFAULT_ATLAS_DIR

        self.v2_root: Path | None = resolved_v2
        self._v2_root: Path | None = resolved_v2
        if resolved_v2 is not None and (resolved_v2 / "banks").is_dir():
            self._banks_root: Path = resolved_v2 / "banks"
        else:
            self._banks_root = Path(__file__).with_name("banks")

        if resolved_v2 is not None and resolved_path is not None:
            # Explicit custom file + v2 directory overlay
            self.atlas_path: Path = resolved_path
            self._load_v1_file(resolved_path)
            self._loaded_subjects.update(self._subjects.keys())
            self._load_v2_directory(resolved_v2, overlay=True)
            self._all_subjects_loaded = True
            self.schema_version = "stem_atlas_v1+v2"
            self._rebuild_edges_and_aliases()
        elif resolved_v2 is not None:
            # Pure v2 split-atlas directory (lazy subject loading when indexed)
            self.atlas_path = resolved_v2
            self.schema_version = "stem_atlas_v2"
            if hybrid:
                self._load_default_bridges(resolved_v2)
            self._load_v2_directory(resolved_v2, overlay=False)
        else:
            # Explicit single-file JSON fixture
            assert resolved_path is not None
            self.atlas_path = resolved_path
            self._load_v1_file(resolved_path)
            self._loaded_subjects.update(self._subjects.keys())
            self._all_subjects_loaded = True
            self._rebuild_edges_and_aliases()

    def _load_v1_file(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.schema_version = str(raw.get("schema_version") or "stem_atlas_v1")

        # Support single-file v2 curriculum plan JSON if explicitly passed
        if "units" in raw and "subject_id" in raw and "kcs" not in raw:
            self._ingest_v2_plan_payload(raw, sub_kcs_payload=raw.get("sub_kcs"))
            self.schema_version = "stem_atlas_v2"
            return

        self._default_bridges = dict(raw.get("default_symbol_bridges") or {})
        for subj_raw in raw.get("subjects") or []:
            mods = [
                AtlasModuleSpec(
                    module_id=str(m["module_id"]),
                    order=int(m["order"]),
                    name_zh=_strip_internal_outline_markers(m["name_zh"]) or str(m["name_zh"]),
                    objective_zh=_strip_internal_outline_markers(m["objective_zh"])
                    or str(m["objective_zh"]),
                    kc_ids=[str(k) for k in m.get("kc_ids") or []],
                )
                for m in subj_raw.get("modules") or []
            ]
            subj = SubjectSpec(
                subject_id=str(subj_raw["subject_id"]),
                grade_band=str(subj_raw["grade_band"]),
                name_zh=str(subj_raw["name_zh"]),
                name_en=str(subj_raw["name_en"]),
                symbol_preset=str(subj_raw["symbol_preset"]),
                default_verifier_plugin=str(subj_raw["default_verifier_plugin"]),
                modules=mods,
            )
            self._subjects[subj.subject_id] = subj
            self._subject_kcs[subj.subject_id] = []

        for kc_raw in raw.get("kcs") or []:
            subj_id = str(kc_raw["subject_id"])
            kc_id = str(kc_raw["atlas_kc_id"])
            kc_name = _strip_internal_outline_markers(kc_raw["name_zh"]) or str(kc_raw["name_zh"])
            vb = _normalize_visualizer_binding(kc_raw.get("visualizer_binding"))
            bridge = list(kc_raw.get("symbol_bridge") or self._default_bridges.get(subj_id) or [])
            feynman = dict(kc_raw.get("feynman_check") or _default_feynman_check(kc_name))
            prereqs = [str(p) for p in kc_raw.get("prerequisite_ids") or []]
            verifier_binding = dict(kc_raw.get("verifier_binding") or {})
            checker = str(verifier_binding.get("checker") or "")
            from .diagnostic_templates import get_template_quality

            anchor = bool(kc_raw.get("placement_anchor", False))
            legacy_ids = [str(x) for x in kc_raw.get("legacy_v1_kc_ids") or []]
            bridges = [
                CrossSubjectBridgeRef.model_validate(b)
                for b in kc_raw.get("cross_subject_bridges") or []
            ]
            kc = AtlasKcSpec(
                atlas_kc_id=kc_id,
                subject_id=subj_id,
                module_id=str(kc_raw["module_id"]),
                grade_band=str(kc_raw["grade_band"]),
                name_zh=kc_name,
                kp_type=kc_raw["kp_type"],
                est_minutes=int(kc_raw.get("est_minutes", 6)),
                difficulty_tier=int(kc_raw.get("difficulty_tier", 3)),
                prerequisite_ids=prereqs,
                visualizer_binding=vb,
                symbol_bridge=bridge,
                feynman_check=feynman,
                verifier_binding=verifier_binding,
                misconception_codes=[str(c) for c in kc_raw.get("misconception_codes") or []],
                placement_anchor=anchor,
                diagnostic_template_id=str(kc_raw.get("diagnostic_template_id") or f"diag.{kc_id}"),
                ladder_template_id=str(kc_raw.get("ladder_template_id") or f"ldr.{kc_id}"),
                template_quality=get_template_quality(kc_id, checker),
                tier=kc_raw.get("tier", "A"),
                unit_id=str(kc_raw.get("unit_id") or ""),
                topic_id=str(kc_raw.get("topic_id") or ""),
                semester_order=int(kc_raw.get("semester_order", 1)),
                hs_term=kc_raw.get("hs_term"),
                global_semester_order=kc_raw.get("global_semester_order"),
                course_phase=kc_raw.get("course_phase"),
                kaoyan_tracks=[str(t) for t in kc_raw.get("kaoyan_tracks") or []],
                soft_reference_ids=[str(s) for s in kc_raw.get("soft_reference_ids") or []],
                legacy_v1_kc_ids=legacy_ids,
                cross_subject_bridges=bridges,
                is_placement_anchor=anchor,
            )
            self._kcs[kc_id] = kc
            self._subject_kcs.setdefault(subj_id, []).append(kc)
        self._kcs_version += 1

    @classmethod
    def from_v1_only(cls, atlas_path: Path | None = None) -> AtlasRegistry:
        """Deprecated: stem_atlas_v1.json is retired; requires an explicit file path if called."""
        if atlas_path is None:
            raise FileNotFoundError(
                "stem_atlas_v1.json has been retired; pass an explicit atlas_path or use AtlasRegistry()."
            )
        return cls(atlas_path=atlas_path, v2_root=None, hybrid=False)

    def _load_default_bridges(self, v2_dir: Path | None = None) -> None:
        if self._default_bridges:
            return
        candidates = []
        if v2_dir is not None:
            candidates.append(v2_dir / "default_symbol_bridges.json")
        candidates.append(_DEFAULT_SYMBOL_BRIDGES_PATH)
        for path in candidates:
            if path.is_file():
                try:
                    raw = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(raw, dict):
                        self._default_bridges = {
                            str(k): list(v) for k, v in raw.items() if isinstance(v, list)
                        }
                        return
                except (OSError, json.JSONDecodeError):
                    continue

    def _load_legacy_alias_map(self, v2_dir: Path) -> None:
        alias_path = v2_dir / "legacy_v1_alias_map.json"
        if not alias_path.is_file():
            return
        try:
            raw = json.loads(alias_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        if not isinstance(raw, dict):
            return
        v1_map = raw.get("v1_to_v2")
        if not isinstance(v1_map, dict):
            v1_map = raw
        for v1_id, v2_ids in v1_map.items():
            clean_v1 = str(v1_id or "").strip()
            if not clean_v1 or not isinstance(v2_ids, list):
                continue
            target_list = self._v1_to_v2.setdefault(clean_v1, [])
            for raw_v2 in v2_ids:
                clean_v2 = str(raw_v2 or "").strip()
                if not clean_v2:
                    continue
                if clean_v2 not in target_list:
                    target_list.append(clean_v2)
                rev_list = self._v2_to_v1.setdefault(clean_v2, [])
                if clean_v1 not in rev_list:
                    rev_list.append(clean_v1)

    @staticmethod
    def _load_subject_sub_kcs_payload(subj_dir: Path, plan_raw: dict[str, Any]) -> Any:
        units_dir = subj_dir / "units"
        if units_dir.is_dir():
            unit_files = sorted(units_dir.glob("u*.json"))
            if unit_files:
                merged: list[Any] = []
                for unit_file in unit_files:
                    unit_raw = json.loads(unit_file.read_text(encoding="utf-8"))
                    if isinstance(unit_raw, list):
                        merged.extend(unit_raw)
                    elif isinstance(unit_raw, dict):
                        items = unit_raw.get("sub_kcs")
                        if items is None:
                            items = unit_raw.get("kcs")
                        if isinstance(items, list):
                            merged.extend(items)
                return merged

        sub_kcs_file = subj_dir / "sub_kcs.json"
        if sub_kcs_file.is_file():
            return json.loads(sub_kcs_file.read_text(encoding="utf-8"))
        return plan_raw.get("sub_kcs")

    def _load_v2_directory(self, v2_dir: Path, *, overlay: bool) -> None:
        if not v2_dir.exists():
            raise FileNotFoundError(f"v2 atlas directory does not exist: {v2_dir}")

        self._load_default_bridges(v2_dir)

        index_path = v2_dir / "stem_atlas_index.json"
        if index_path.is_file():
            try:
                loaded_index = json.loads(index_path.read_text(encoding="utf-8"))
                if isinstance(loaded_index, dict):
                    self._v2_index = loaded_index
            except (OSError, json.JSONDecodeError):
                self._v2_index = None

        # Fast lazy path: when index is present and not overlaying a base file,
        # register lightweight subject metadata and defer curriculum_plan + units loading.
        if (
            not overlay
            and isinstance(self._v2_index, dict)
            and isinstance(self._v2_index.get("subjects"), dict)
        ):
            indexed_subjects = self._v2_index["subjects"]
            registered_any = False
            for raw_sid, meta in indexed_subjects.items():
                sid = str(raw_sid or "").strip()
                if not sid or not isinstance(meta, dict):
                    continue
                plan_rel = str(
                    meta.get("curriculum_plan") or f"subjects/{sid}/curriculum_plan.json"
                )
                plan_path = v2_dir / plan_rel
                if not plan_path.is_file():
                    continue
                subj_dir = plan_path.parent
                self._subject_dirs[sid] = subj_dir
                defaults = _SUBJECT_META_DEFAULTS.get(sid, {})
                self._subjects[sid] = SubjectSpec(
                    subject_id=sid,
                    grade_band=str(
                        meta.get("grade_band") or defaults.get("grade_band") or "high_school"
                    ),
                    name_zh=str(meta.get("name_zh") or defaults.get("name_zh") or sid),
                    name_en=str(meta.get("name_en") or defaults.get("name_en") or sid),
                    symbol_preset=str(
                        meta.get("symbol_preset") or defaults.get("symbol_preset") or "math_basic"
                    ),
                    default_verifier_plugin=str(
                        meta.get("default_verifier_plugin")
                        or defaults.get("default_verifier_plugin")
                        or "math_school"
                    ),
                    modules=[],
                )
                self._subject_kcs[sid] = []
                registered_any = True

            if registered_any:
                self._load_legacy_alias_map(v2_dir)
                self._all_subjects_loaded = False
                return

        loaded_any = False
        loaded_dirs: set[Path] = set()

        # Case 1: Single-subject directory with curriculum_plan.json at root
        root_plan = v2_dir / "curriculum_plan.json"
        if root_plan.is_file():
            plan_raw = json.loads(root_plan.read_text(encoding="utf-8"))
            sub_kcs_raw = self._load_subject_sub_kcs_payload(v2_dir, plan_raw)
            self._ingest_v2_plan_payload(plan_raw, sub_kcs_payload=sub_kcs_raw, overlay=overlay)
            loaded_dirs.add(v2_dir.resolve())
            loaded_any = True

        # Case 2: Multi-subject subdirectories `<v2_dir>/<sid>/curriculum_plan.json`
        # and `<v2_dir>/subjects/<sid>/curriculum_plan.json`
        scan_roots: list[Path] = [v2_dir]
        subjects_root = v2_dir / "subjects"
        if subjects_root.is_dir():
            scan_roots.append(subjects_root)

        for scan_root in scan_roots:
            for child in sorted(scan_root.iterdir()):
                if not child.is_dir():
                    continue
                resolved_child = child.resolve()
                if resolved_child in loaded_dirs:
                    continue
                plan_path = child / "curriculum_plan.json"
                if plan_path.is_file():
                    plan_raw = json.loads(plan_path.read_text(encoding="utf-8"))
                    sub_kcs_raw = self._load_subject_sub_kcs_payload(child, plan_raw)
                    self._ingest_v2_plan_payload(
                        plan_raw, sub_kcs_payload=sub_kcs_raw, overlay=overlay
                    )
                    loaded_dirs.add(resolved_child)
                    loaded_any = True

        # Case 3: Flat per-subject JSON files `<v2_dir>/<subject_id>.json` or `<v2_dir>/subjects/*.json`
        if not loaded_any:
            json_candidates = sorted(v2_dir.glob("*.json"))
            if subjects_root.is_dir():
                json_candidates.extend(sorted(subjects_root.glob("*.json")))
            for jp in json_candidates:
                if jp.name in {
                    "manifest.json",
                    "bridge_queue.json",
                    "stem_atlas_index.json",
                    "legacy_v1_alias_map.json",
                    "default_symbol_bridges.json",
                    "atlas_catalog.json",
                    "cross_subject_skeleton.json",
                }:
                    continue
                payload = json.loads(jp.read_text(encoding="utf-8"))
                if isinstance(payload, dict) and "units" in payload and "subject_id" in payload:
                    self._ingest_v2_plan_payload(
                        payload,
                        sub_kcs_payload=payload.get("sub_kcs"),
                        overlay=overlay,
                    )
                    loaded_any = True

        if not loaded_any:
            is_stripped_atlas_core = (
                (v2_dir / "stem_atlas_index.json").is_file()
                or (v2_dir / "atlas_catalog.json").is_file()
                or (v2_dir / "cross_subject_skeleton.json").is_file()
            )
            if is_stripped_atlas_core:
                self._load_legacy_alias_map(v2_dir)
                self._all_subjects_loaded = True
                return
            raise FileNotFoundError(
                f"No v2 curriculum_plan.json or subject bundle files found under {v2_dir}"
            )

        self._loaded_subjects.update(self._subjects.keys())
        self._all_subjects_loaded = True
        if not overlay:
            self._rebuild_edges_and_aliases()

    def _ingest_v2_plan_payload(
        self,
        plan_raw: dict[str, Any],
        *,
        sub_kcs_payload: Any = None,
        overlay: bool = False,
    ) -> None:
        plan = CurriculumPlanV2.model_validate(plan_raw)
        sid = plan.subject_id

        if overlay and sid in self._subjects:
            # Remove existing v1 KCs for this overlaid subject
            old_ids = [k.atlas_kc_id for k in self._subject_kcs.get(sid, [])]
            for old_id in old_ids:
                self._kcs.pop(old_id, None)
            self._subject_kcs[sid] = []

        self._v2_plans[sid] = plan

        raw_list: list[dict[str, Any]] = []
        if isinstance(sub_kcs_payload, list):
            raw_list = [dict(x) for x in sub_kcs_payload]
        elif isinstance(sub_kcs_payload, dict):
            raw_list = [
                dict(x)
                for x in (sub_kcs_payload.get("sub_kcs") or sub_kcs_payload.get("kcs") or [])
            ]

        parsed_subs = [AtlasSubKcV2.model_validate(item) for item in raw_list]
        unit_module_map: dict[str, str] = {}
        unit_kcs: dict[str, list[str]] = {}
        for unit in plan.units:
            mod_id = unit.module_id or unit.unit_id
            unit_module_map[unit.unit_id] = mod_id
            unit_kcs[unit.unit_id] = []

        for sub in parsed_subs:
            unit_kcs.setdefault(sub.unit_id, []).append(sub.sub_kc_id)

        modules = [
            AtlasModuleSpec(
                module_id=unit.module_id or unit.unit_id,
                order=unit.order,
                name_zh=_strip_internal_outline_markers(unit.name_zh) or unit.name_zh,
                objective_zh=(
                    _strip_internal_outline_markers("；".join(unit.core_literacy_goals_zh))
                    or _strip_internal_outline_markers(unit.name_zh)
                    or unit.name_zh
                ),
                kc_ids=list(unit_kcs.get(unit.unit_id, [])),
            )
            for unit in sorted(plan.units, key=lambda u: u.order)
        ]

        defaults = _SUBJECT_META_DEFAULTS.get(sid, {})
        subj = SubjectSpec(
            subject_id=sid,
            grade_band=str(plan.grade_band or defaults.get("grade_band", "high_school")),
            name_zh=str(plan_raw.get("name_zh") or defaults.get("name_zh") or sid),
            name_en=str(plan_raw.get("name_en") or defaults.get("name_en") or sid),
            symbol_preset=str(
                plan_raw.get("symbol_preset") or defaults.get("symbol_preset") or "math_basic"
            ),
            default_verifier_plugin=str(
                plan_raw.get("default_verifier_plugin")
                or defaults.get("default_verifier_plugin")
                or "math_school"
            ),
            modules=modules,
        )
        self._subjects[sid] = subj
        new_subject_kcs: list[AtlasKcSpec] = []

        unit_meta_map = {u.unit_id: u for u in plan.units}
        for sub, raw_sub in zip(parsed_subs, raw_list, strict=True):
            unit = unit_meta_map.get(sub.unit_id)
            mod_id = unit_module_map.get(sub.unit_id, sub.unit_id)
            vb = _normalize_visualizer_binding(sub.visualizer_binding)
            bridge = list(raw_sub.get("symbol_bridge") or self._default_bridges.get(sid) or [])
            feynman = dict(raw_sub.get("feynman_check") or _default_feynman_check(sub.name_zh))
            hs_term = sub.hs_term if sub.hs_term is not None else (unit.hs_term if unit else None)
            global_sem = (
                sub.global_semester_order
                if sub.global_semester_order is not None
                else (unit.global_semester_order if unit else None)
            )
            course_phase = (
                sub.course_phase
                if sub.course_phase is not None
                else (unit.course_phase if unit else None)
            )
            sem_order = (
                sub.semester_order if sub.semester_order else (unit.semester_order if unit else 1)
            )

            kc_clean_name = _strip_internal_outline_markers(sub.name_zh) or sub.name_zh
            kc = AtlasKcSpec(
                atlas_kc_id=sub.sub_kc_id,
                subject_id=sub.subject_id,
                module_id=mod_id,
                grade_band=subj.grade_band,
                name_zh=kc_clean_name,
                kp_type=sub.kp_type.value if hasattr(sub.kp_type, "value") else str(sub.kp_type),
                est_minutes=sub.est_minutes,
                difficulty_tier=sub.difficulty_tier,
                prerequisite_ids=list(sub.prerequisite_ids),
                visualizer_binding=vb,
                symbol_bridge=bridge,
                feynman_check=feynman,
                verifier_binding=dict(sub.verifier_binding),
                misconception_codes=list(sub.misconception_codes),
                placement_anchor=bool(sub.is_placement_anchor),
                diagnostic_template_id=str(
                    raw_sub.get("diagnostic_template_id") or f"diag.{sub.sub_kc_id}"
                ),
                ladder_template_id=str(raw_sub.get("ladder_template_id") or f"ldr.{sub.sub_kc_id}"),
                template_quality=sub.template_quality,
                tier=sub.tier,
                unit_id=sub.unit_id,
                topic_id=sub.topic_id,
                semester_order=sem_order,
                hs_term=hs_term,
                global_semester_order=global_sem,
                course_phase=course_phase,
                kaoyan_tracks=list(sub.kaoyan_tracks),
                soft_reference_ids=list(sub.soft_reference_ids),
                legacy_v1_kc_ids=list(sub.legacy_v1_kc_ids),
                cross_subject_bridges=list(sub.cross_subject_bridges),
                is_placement_anchor=bool(sub.is_placement_anchor),
            )
            self._kcs[kc.atlas_kc_id] = kc
            new_subject_kcs.append(kc)
        self._subject_kcs[sid] = new_subject_kcs
        self._kcs_version += 1

    def _index_subject_edges_and_aliases(self, sid: str) -> None:
        for kc in self._subject_kcs.get(sid, ()):
            for p in kc.prerequisite_ids:
                self._edges.append((p, kc.atlas_kc_id))
                self._dependents.setdefault(p, []).append(kc.atlas_kc_id)
            for v1_id in kc.legacy_v1_kc_ids:
                clean_v1 = str(v1_id or "").strip()
                if not clean_v1:
                    continue
                v2_list = self._v1_to_v2.setdefault(clean_v1, [])
                if kc.atlas_kc_id not in v2_list:
                    v2_list.append(kc.atlas_kc_id)
                v1_list = self._v2_to_v1.setdefault(kc.atlas_kc_id, [])
                if clean_v1 not in v1_list:
                    v1_list.append(clean_v1)

    def _ingest_intl_pack_subject(self, sid: str, pack_file: Path) -> bool:
        if not pack_file.is_file():
            return False
        rows: list[dict[str, Any]] = []
        try:
            if pack_file.name.endswith(".gz"):
                with gzip.open(pack_file, "rt", encoding="utf-8") as fh:
                    for line in fh:
                        if line.strip():
                            obj = json.loads(line)
                            if isinstance(obj, dict):
                                rows.append(obj)
            else:
                for line in pack_file.read_text(encoding="utf-8").splitlines():
                    if line.strip():
                        obj = json.loads(line)
                        if isinstance(obj, dict):
                            rows.append(obj)
        except (OSError, EOFError, json.JSONDecodeError, ValueError):
            return False

        units_map: dict[str, tuple[str, list[str]]] = {}
        subj_kcs: list[AtlasKcSpec] = []
        seen_kcs: set[str] = set()
        course_en = sid
        course_zh = sid
        for row in rows:
            kid = str(row.get("kc_id") or row.get("sub_kc_id") or "").strip()
            if not kid or kid in seen_kcs or "frames" in row and "kc_en" not in row:
                continue
            seen_kcs.add(kid)
            course_en = str(row.get("course_en") or course_en)
            course_zh = str(row.get("course_zh") or course_zh)
            uid = str(row.get("unit_id") or f"{sid}.u01").strip()
            u_zh = str(row.get("unit_zh") or row.get("unit_en") or uid).strip()
            units_map.setdefault(uid, (u_zh, []))[1].append(kid)
            vb = _normalize_visualizer_binding(row.get("visualizer_binding"))
            kc = AtlasKcSpec(
                atlas_kc_id=kid,
                subject_id=sid,
                module_id=uid,
                grade_band=str(row.get("grade_band") or "university"),
                name_zh=str(row.get("kc_zh") or row.get("kc_en") or kid),
                kp_type="concept",
                est_minutes=8,
                difficulty_tier=3,
                prerequisite_ids=[],
                visualizer_binding=vb,
                symbol_bridge=[],
                feynman_check=dict(
                    row.get("feynman_card") or _default_feynman_check(str(row.get("kc_zh") or kid))
                ),
                verifier_binding=dict(
                    row.get("verifier_binding") or {"plugin": "univ_stem", "checker": ""}
                ),
                misconception_codes=[],
                placement_anchor=False,
                diagnostic_template_id=f"diag.{kid}",
                ladder_template_id=f"ldr.{kid}",
                template_quality="dedicated",
                tier="A",
                unit_id=uid,
                topic_id=uid,
            )
            self._kcs[kid] = kc
            subj_kcs.append(kc)

        modules = [
            AtlasModuleSpec(
                module_id=uid,
                order=idx,
                name_zh=u_zh,
                objective_zh=u_zh,
                kc_ids=kid_list,
            )
            for idx, (uid, (u_zh, kid_list)) in enumerate(sorted(units_map.items()), start=1)
        ]
        existing_subj = self._subjects.get(sid)
        self._subjects[sid] = SubjectSpec(
            subject_id=sid,
            grade_band=existing_subj.grade_band if existing_subj else "university",
            name_zh=existing_subj.name_zh if existing_subj else course_zh,
            name_en=existing_subj.name_en if existing_subj else course_en,
            symbol_preset=existing_subj.symbol_preset if existing_subj else "univ_calc",
            default_verifier_plugin=existing_subj.default_verifier_plugin
            if existing_subj
            else "univ_stem",
            modules=modules,
        )
        self._subject_kcs[sid] = subj_kcs
        self._kcs_version += 1
        return True

    def _purge_subject_runtime_state_locked(self, sid: str) -> None:
        old_kcs = self._subject_kcs.pop(sid, ())
        for kc in old_kcs:
            self._kcs.pop(kc.atlas_kc_id, None)
        # Also sweep any residual KC keyed under this subject
        stale_kids = [kid for kid, kc in self._kcs.items() if kc.subject_id == sid]
        for kid in stale_kids:
            self._kcs.pop(kid, None)
        self._v2_plans.pop(sid, None)
        self._loaded_subjects.discard(sid)
        self._module_summaries_cache.pop(sid, None)
        for cache_key in [k for k in self._unit_bank_cache if k[0] == sid]:
            self._unit_bank_cache.pop(cache_key, None)

    def _unregister_subject_hooks_locked(self, sid: str) -> None:
        hooks = self._subject_mount_hooks.pop(sid, None)
        if not hooks:
            return
        other_hooks = list(self._subject_mount_hooks.values())

        def _shared(key: str, val: Path) -> bool:
            return any(h.get(key) == val for h in other_hooks)

        ev_dir = hooks.get("edition_views_dir")
        if isinstance(ev_dir, Path):
            from . import edition_views

            edition_views.unregister_edition_views_root(sid)
            if not _shared("edition_views_dir", ev_dir):
                edition_views.unregister_edition_views_root(ev_dir)

        offline_root = hooks.get("offline_root")
        if isinstance(offline_root, Path) and not _shared("offline_root", offline_root):
            from . import offline_tutor_store

            offline_tutor_store.unregister_pack_root(offline_root)

        scenes_dir = hooks.get("scenes_dir")
        if isinstance(scenes_dir, Path) and not _shared("scenes_dir", scenes_dir):
            from .kit_v2 import scene_store

            scene_store.unregister_scenes_root(scenes_dir)

        m0_dir = hooks.get("m0_dir")
        if isinstance(m0_dir, Path) and not _shared("m0_dir", m0_dir):
            from deeptutor.learning import stem_placement

            stem_placement.unregister_m0_pack_root(m0_dir)

        exam_dir = hooks.get("exam_dir")
        if isinstance(exam_dir, Path) and not _shared("exam_dir", exam_dir):
            from deeptutor.services.exam_heatmap import kaoyan_pack_loader

            kaoyan_pack_loader.unregister_exam_pack_root(exam_dir)

        banks_root = hooks.get("banks_root")
        if (
            isinstance(banks_root, Path)
            and not _shared("banks_root", banks_root)
            and banks_root in self._mounted_banks_roots
        ):
            self._mounted_banks_roots.remove(banks_root)

    def mount_pack(self, pack_dir: Path | str, *, eager: bool = False) -> CurriculumPackManifest:
        """Mount a declarative ``lucern.curriculum_pack.v1`` pack into this registry (hot-mount)."""
        import sys

        from . import edition_views, offline_tutor_store
        from .kit_v2 import scene_store
        from .pack_manifest import load_pack_manifest, validate_safe_relative_path

        pdir = Path(pack_dir)
        manifest = load_pack_manifest(pdir)
        allow_atlas = manifest.pack_id in {"cn-stem-10-v2", "intl-open-core-v1"}

        with self._load_lock:
            # Unregister previous hooks for all subjects declared by this pack FIRST,
            # before registering the new pack's roots (prevents same-path re-mount from
            # immediately unregistering the exact roots we just registered).
            for subj in manifest.subjects:
                self._unregister_subject_hooks_locked(subj.subject_id)
                self._purge_subject_runtime_state_locked(subj.subject_id)

            newly_added_banks_root: Path | None = None
            newly_added_offline_root: Path | None = None
            newly_added_scenes_dir: Path | None = None
            newly_added_m0_dirs: list[Path] = []
            newly_added_exam_dirs: list[Path] = []
            newly_added_ev_sids: list[str] = []

            try:
                if manifest.bridges.symbol_bridges_path:
                    sb_path = validate_safe_relative_path(
                        manifest.bridges.symbol_bridges_path,
                        pack_dir=pdir,
                        allow_atlas_escape=allow_atlas,
                    )
                    if sb_path.is_file():
                        try:
                            sb_raw = json.loads(sb_path.read_text(encoding="utf-8"))
                            if isinstance(sb_raw, dict):
                                for k, v in sb_raw.items():
                                    if isinstance(v, list):
                                        self._default_bridges[str(k)] = list(v)
                        except (OSError, json.JSONDecodeError):
                            pass

                mounted_banks_root: Path | None = None
                if manifest.banks_root:
                    b_root = validate_safe_relative_path(
                        manifest.banks_root, pack_dir=pdir, allow_atlas_escape=allow_atlas
                    )
                    if b_root.is_dir():
                        mounted_banks_root = b_root.resolve()
                        if mounted_banks_root not in self._mounted_banks_roots:
                            self._mounted_banks_roots.insert(0, mounted_banks_root)
                            newly_added_banks_root = mounted_banks_root

                # Resolve pack-level offline assets, scenes, m0 micro packs, exam packs
                offline_root: Path | None = None
                if manifest.offline_assets.root:
                    cand_off = validate_safe_relative_path(
                        manifest.offline_assets.root, pack_dir=pdir, allow_atlas_escape=allow_atlas
                    )
                    if cand_off.is_dir():
                        offline_root = cand_off.resolve()
                elif (pdir / "offline_packs").is_dir():
                    offline_root = (pdir / "offline_packs").resolve()

                scenes_dir: Path | None = None
                if offline_root is not None:
                    offline_tutor_store.register_pack_root(offline_root, prepend=True)
                    newly_added_offline_root = offline_root
                    cand_scenes = offline_root / "scenes_v1"
                    if cand_scenes.is_dir():
                        scenes_dir = cand_scenes.resolve()
                        scene_store.register_scenes_root(scenes_dir, prepend=True)
                        newly_added_scenes_dir = scenes_dir

                m0_dir: Path | None = None
                if (pdir / "m0_micro_packs").is_dir():
                    from deeptutor.learning import stem_placement

                    m0_dir = (pdir / "m0_micro_packs").resolve()
                    stem_placement.register_m0_pack_root(m0_dir, prepend=True)
                    newly_added_m0_dirs.append(m0_dir)

                exam_dir: Path | None = None
                if (pdir / "exam_packs").is_dir():
                    from deeptutor.services.exam_heatmap import kaoyan_pack_loader

                    exam_dir = (pdir / "exam_packs").resolve()
                    kaoyan_pack_loader.register_exam_pack_root(exam_dir, prepend=True)
                    newly_added_exam_dirs.append(exam_dir)

                for subj in manifest.subjects:
                    sid = subj.subject_id

                    if subj.bank_dir:
                        b_dir = validate_safe_relative_path(
                            subj.bank_dir, pack_dir=pdir, allow_atlas_escape=allow_atlas
                        )
                        if b_dir.is_dir():
                            self._subject_bank_dirs[sid] = b_dir.resolve()

                    ev_dir: Path | None = None
                    if getattr(subj, "edition_views_dir", None):
                        cand_ev = validate_safe_relative_path(
                            str(subj.edition_views_dir),
                            pack_dir=pdir,
                            allow_atlas_escape=allow_atlas,
                        )
                        if cand_ev.is_dir():
                            ev_dir = cand_ev.resolve()
                            edition_views.register_edition_views_root(
                                ev_dir, subject_id=sid, prepend=True
                            )
                            newly_added_ev_sids.append(sid)
                    elif (pdir / "edition_views" / sid).is_dir():
                        ev_dir = (pdir / "edition_views" / sid).resolve()
                        edition_views.register_edition_views_root(
                            ev_dir, subject_id=sid, prepend=True
                        )
                        newly_added_ev_sids.append(sid)

                    subj_m0_dir = m0_dir
                    if getattr(subj, "m0_micro_pack_path", None) and subj_m0_dir is None:
                        cand_m0 = validate_safe_relative_path(
                            str(subj.m0_micro_pack_path),
                            pack_dir=pdir,
                            allow_atlas_escape=allow_atlas,
                        )
                        if cand_m0.is_file():
                            from deeptutor.learning import stem_placement

                            subj_m0_dir = cand_m0.parent.resolve()
                            stem_placement.register_m0_pack_root(subj_m0_dir, prepend=True)
                            newly_added_m0_dirs.append(subj_m0_dir)

                    subj_exam_dir = exam_dir
                    if getattr(subj, "exam_pack_path", None) and subj_exam_dir is None:
                        cand_ex = validate_safe_relative_path(
                            str(subj.exam_pack_path),
                            pack_dir=pdir,
                            allow_atlas_escape=allow_atlas,
                        )
                        if cand_ex.is_file():
                            from deeptutor.services.exam_heatmap import kaoyan_pack_loader

                            subj_exam_dir = cand_ex.parent.resolve()
                            kaoyan_pack_loader.register_exam_pack_root(subj_exam_dir, prepend=True)
                            newly_added_exam_dirs.append(subj_exam_dir)

                    defaults = _SUBJECT_META_DEFAULTS.get(sid, {})
                    if subj.curriculum_plan_path:
                        plan_path = validate_safe_relative_path(
                            subj.curriculum_plan_path,
                            pack_dir=pdir,
                            allow_atlas_escape=allow_atlas,
                        )
                        subj_dir = plan_path.parent
                        self._subject_dirs[sid] = subj_dir
                        self._loaded_subjects.discard(sid)
                        self._subjects[sid] = SubjectSpec(
                            subject_id=sid,
                            grade_band=str(
                                subj.grade_band or defaults.get("grade_band") or "high_school"
                            ),
                            name_zh=str(subj.title_zh or defaults.get("name_zh") or sid),
                            name_en=str(subj.title_en or defaults.get("name_en") or sid),
                            symbol_preset=str(defaults.get("symbol_preset") or "math_basic"),
                            default_verifier_plugin=str(
                                defaults.get("default_verifier_plugin") or "math_school"
                            ),
                            modules=[],
                        )
                        self._subject_kcs[sid] = []
                        self._all_subjects_loaded = False
                        if eager:
                            self._ensure_subject_loaded(sid)
                    elif subj.offline_pack_path:
                        pack_file = validate_safe_relative_path(
                            subj.offline_pack_path,
                            pack_dir=pdir,
                            allow_atlas_escape=allow_atlas,
                        )
                        self._intl_subject_packs[sid] = pack_file
                        self._loaded_subjects.discard(sid)
                        self._subjects[sid] = SubjectSpec(
                            subject_id=sid,
                            grade_band=str(subj.grade_band or "intl"),
                            name_zh=str(subj.title_zh or sid),
                            name_en=str(subj.title_en or sid),
                            symbol_preset="univ_calc",
                            default_verifier_plugin="univ_stem",
                            modules=[],
                        )
                        self._subject_kcs[sid] = []
                        self._all_subjects_loaded = False
                        if eager:
                            self._ensure_subject_loaded(sid)

                    self._subject_mount_hooks[sid] = {
                        "pack_id": manifest.pack_id,
                        "pack_dir": pdir.resolve(),
                        "banks_root": mounted_banks_root,
                        "edition_views_dir": ev_dir,
                        "offline_root": offline_root,
                        "scenes_dir": scenes_dir,
                        "m0_dir": subj_m0_dir,
                        "exam_dir": subj_exam_dir,
                    }
            except Exception:
                # Roll back any subsystem roots registered during this failed mount attempt
                for sid in newly_added_ev_sids:
                    edition_views.unregister_edition_views_root(sid)
                if newly_added_offline_root is not None:
                    offline_tutor_store.unregister_pack_root(newly_added_offline_root)
                if newly_added_scenes_dir is not None:
                    scene_store.unregister_scenes_root(newly_added_scenes_dir)
                if newly_added_m0_dirs:
                    from deeptutor.learning import stem_placement

                    for d in newly_added_m0_dirs:
                        stem_placement.unregister_m0_pack_root(d)
                if newly_added_exam_dirs:
                    from deeptutor.services.exam_heatmap import kaoyan_pack_loader

                    for d in newly_added_exam_dirs:
                        kaoyan_pack_loader.unregister_exam_pack_root(d)
                if (
                    newly_added_banks_root is not None
                    and newly_added_banks_root in self._mounted_banks_roots
                ):
                    self._mounted_banks_roots.remove(newly_added_banks_root)
                for subj in manifest.subjects:
                    self._purge_subject_runtime_state_locked(subj.subject_id)
                    self._subjects.pop(subj.subject_id, None)
                    self._subject_dirs.pop(subj.subject_id, None)
                    self._subject_bank_dirs.pop(subj.subject_id, None)
                    self._intl_subject_packs.pop(subj.subject_id, None)
                    self._subject_mount_hooks.pop(subj.subject_id, None)
                raise

            self._mounted_packs[manifest.pack_id] = (pdir.resolve(), manifest)
            self._module_summaries_cache.clear()
            self._kcs_version += 1
            get_atlas_kc_by_id_cf.cache_clear()
            rw_mod = sys.modules.get("deeptutor.services.practice.review_workbench")
            clear_rw = (
                getattr(rw_mod, "clear_static_atlas_caches", None) if rw_mod is not None else None
            )
            if callable(clear_rw):
                clear_rw()
            return manifest

    def unmount_pack(self, subject_id: str) -> bool:
        """Hot-unmount a subject pack from this registry and clear all subsystem caches.

        Never touches ``chat_history.db`` or user learning records; reinstalling the pack
        restores full curriculum access over existing progress and FSRS state.
        """
        sid = str(subject_id or "").strip()
        if not sid:
            return False
        with self._load_lock:
            existed = (
                sid in self._subjects
                or sid in self._subject_dirs
                or sid in self._subject_bank_dirs
                or sid in self._subject_mount_hooks
                or sid in self._intl_subject_packs
            )
            if not existed:
                return False

            hooks = self._subject_mount_hooks.get(sid)
            pack_id = hooks.get("pack_id") if isinstance(hooks, dict) else None
            self._unregister_subject_hooks_locked(sid)
            self._purge_subject_runtime_state_locked(sid)
            self._subjects.pop(sid, None)
            self._subject_dirs.pop(sid, None)
            self._subject_bank_dirs.pop(sid, None)
            self._intl_subject_packs.pop(sid, None)
            if pack_id and not any(
                h.get("pack_id") == pack_id for h in self._subject_mount_hooks.values()
            ):
                self._mounted_packs.pop(pack_id, None)

            self._rebuild_edges_and_aliases()
            self._module_summaries_cache.clear()
            self._kc_by_id_cf_cache.clear()
            self._kc_by_id_cf_version = -1
            self._module_map_cache.clear()
            self._module_map_version = -1
            self._kcs_version += 1
            get_atlas_kc_by_id_cf.cache_clear()
            import sys

            rw_mod = sys.modules.get("deeptutor.services.practice.review_workbench")
            clear_rw = (
                getattr(rw_mod, "clear_static_atlas_caches", None) if rw_mod is not None else None
            )
            if callable(clear_rw):
                clear_rw()
            return True

    def is_subject_installed(self, subject_id: str) -> bool:
        """Return True if ``subject_id`` is currently registered/mounted in this registry."""
        sid = str(subject_id or "").strip()
        if not sid:
            return False
        with self._load_lock:
            return (
                sid in self._subjects
                or sid in self._subject_dirs
                or sid in self._intl_subject_packs
            )

    def installed_subject_ids(self) -> list[str]:
        """Return sorted subject IDs currently available in this registry without loading units."""
        with self._load_lock:
            return sorted(
                set(self._subjects) | set(self._subject_dirs) | set(self._intl_subject_packs)
            )

    @classmethod
    def from_pack(
        cls,
        pack_dir: Path | str,
        *,
        eager: bool = False,
        allow_default_cn_pack: bool = False,
    ) -> AtlasRegistry:
        """Construct an ``AtlasRegistry`` directly from a declarative pack directory."""
        reg = cls(allow_default_cn_pack=allow_default_cn_pack)
        reg.mount_pack(pack_dir, eager=eager)
        return reg

    def _ensure_subject_loaded(self, subject_id: str) -> bool:
        sid = str(subject_id or "").strip()
        if not sid:
            return False
        with self._load_lock:
            if sid in self._loaded_subjects:
                return True
            subj_dir = self._subject_dirs.get(sid)
            if subj_dir is not None:
                plan_path = subj_dir / "curriculum_plan.json"
                if not plan_path.is_file():
                    return False
                plan_raw = json.loads(plan_path.read_text(encoding="utf-8"))
                sub_kcs_raw = self._load_subject_sub_kcs_payload(subj_dir, plan_raw)
                self._ingest_v2_plan_payload(plan_raw, sub_kcs_payload=sub_kcs_raw, overlay=False)
                self._index_subject_edges_and_aliases(sid)
                self._loaded_subjects.add(sid)
                if len(self._loaded_subjects) >= len(self._subject_dirs) + len(
                    self._intl_subject_packs
                ):
                    self._all_subjects_loaded = True
                return True

            intl_pack = self._intl_subject_packs.get(sid)
            if intl_pack is not None:
                if self._ingest_intl_pack_subject(sid, intl_pack):
                    self._loaded_subjects.add(sid)
                    if len(self._loaded_subjects) >= len(self._subject_dirs) + len(
                        self._intl_subject_packs
                    ):
                        self._all_subjects_loaded = True
                    return True
            return False

    def _ensure_all_subjects_loaded(self) -> None:
        with self._load_lock:
            if self._all_subjects_loaded:
                return
            for sid in list(self._subject_dirs):
                self._ensure_subject_loaded(sid)
            for sid in list(self._intl_subject_packs):
                self._ensure_subject_loaded(sid)
            self._all_subjects_loaded = True

    def _ensure_kc_subject_loaded(self, kc_id: str) -> None:
        kid = str(kc_id or "").strip()
        if not kid:
            return
        with self._load_lock:
            if kid in self._kcs or self._all_subjects_loaded:
                return
            loaded_targeted = False
            for v2_id in self._v1_to_v2.get(kid, ()):
                if "." in v2_id:
                    prefix = v2_id.split(".", 1)[0]
                    if prefix in self._subject_dirs:
                        self._ensure_subject_loaded(prefix)
                        loaded_targeted = True
            for v1_id in self._v2_to_v1.get(kid, ()):
                if "." in v1_id:
                    prefix = v1_id.split(".", 1)[0]
                    if prefix in self._subject_dirs:
                        self._ensure_subject_loaded(prefix)
                        loaded_targeted = True
            if "." in kid:
                prefix = kid.split(".", 1)[0]
                if prefix in self._subject_dirs:
                    self._ensure_subject_loaded(prefix)
                    loaded_targeted = True
            if not loaded_targeted:
                self._ensure_all_subjects_loaded()

    def _rebuild_edges_and_aliases(self) -> None:
        self._edges = []
        self._dependents = {}
        self._v1_to_v2 = {}
        self._v2_to_v1 = {}

        for kc in self._kcs.values():
            for p in kc.prerequisite_ids:
                self._edges.append((p, kc.atlas_kc_id))
                self._dependents.setdefault(p, []).append(kc.atlas_kc_id)
            for v1_id in kc.legacy_v1_kc_ids:
                clean_v1 = str(v1_id or "").strip()
                if not clean_v1:
                    continue
                v2_list = self._v1_to_v2.setdefault(clean_v1, [])
                if kc.atlas_kc_id not in v2_list:
                    v2_list.append(kc.atlas_kc_id)
                v1_list = self._v2_to_v1.setdefault(kc.atlas_kc_id, [])
                if clean_v1 not in v1_list:
                    v1_list.append(clean_v1)

    def is_v2(self) -> bool:
        return (
            bool(self._v2_plans)
            or self._v2_root is not None
            or self.schema_version.startswith("stem_atlas_v2")
        )

    def iter_subjects(self) -> list[SubjectSpec]:
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            return list(self._subjects.values())

    def iter_all_kcs(self) -> list[AtlasKcSpec]:
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            return list(self._kcs.values())

    def get_kc_by_id_cf(self) -> dict[str, AtlasKcSpec]:
        """Return a thread-safe, cached casefold-keyed mapping of all Atlas KCs."""
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            if self._kc_by_id_cf_version != self._kcs_version or len(
                self._kc_by_id_cf_cache
            ) != len(self._kcs):
                self._kc_by_id_cf_cache = {kid.casefold(): kc for kid, kc in self._kcs.items()}
                self._kc_by_id_cf_version = self._kcs_version
            return self._kc_by_id_cf_cache

    def get_module_map(self) -> dict[str, AtlasModuleSpec]:
        """Return a thread-safe, cached `{module_id: AtlasModuleSpec}` lookup map."""
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            if self._module_map_version != self._kcs_version or not self._module_map_cache:
                self._module_map_cache = {
                    mod.module_id: mod for subj in self._subjects.values() for mod in subj.modules
                }
                self._module_map_version = self._kcs_version
            return self._module_map_cache

    def _build_subject_module_summary(self, sid: str) -> dict[str, Any] | None:
        cached = self._module_summaries_cache.get(sid)
        if cached is not None:
            return cached

        subj_meta = self._subjects.get(sid)
        defaults = _SUBJECT_META_DEFAULTS.get(sid, {})
        idx_meta = (
            (self._v2_index.get("subjects") or {}).get(sid, {})
            if isinstance(self._v2_index, dict)
            else {}
        )
        name_zh = str(
            (subj_meta.name_zh if subj_meta is not None else "")
            or idx_meta.get("name_zh")
            or defaults.get("name_zh")
            or sid
        )
        name_en = str(
            (subj_meta.name_en if subj_meta is not None else "")
            or idx_meta.get("name_en")
            or defaults.get("name_en")
            or sid
        )
        grade_band = str(
            (subj_meta.grade_band if subj_meta is not None else "")
            or idx_meta.get("grade_band")
            or defaults.get("grade_band")
            or "high_school"
        )

        modules: list[dict[str, Any]] = []
        if subj_meta is not None and subj_meta.modules:
            for mod in sorted(subj_meta.modules, key=lambda m: (m.order, m.module_id)):
                modules.append(
                    {
                        "module_id": mod.module_id,
                        "name_zh": _strip_internal_outline_markers(mod.name_zh) or mod.name_zh,
                        "order": int(mod.order),
                        "total_kcs": len(mod.kc_ids),
                    }
                )
        else:
            subj_dir = self._subject_dirs.get(sid)
            if subj_dir is None:
                if subj_meta is None:
                    return None
            else:
                plan_path = subj_dir / "curriculum_plan.json"
                if plan_path.is_file():
                    try:
                        plan_raw = json.loads(plan_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        plan_raw = {}
                    if isinstance(plan_raw, dict):
                        name_zh = str(plan_raw.get("name_zh") or name_zh)
                        name_en = str(plan_raw.get("name_en") or name_en)
                        grade_band = str(plan_raw.get("grade_band") or grade_band)
                        raw_units = plan_raw.get("units") or []
                        parsed_mods: list[dict[str, Any]] = []
                        for unit in raw_units:
                            if not isinstance(unit, dict):
                                continue
                            mod_id = str(unit.get("module_id") or unit.get("unit_id") or "").strip()
                            if not mod_id:
                                continue
                            kc_tiers = unit.get("kc_tiers")
                            if isinstance(kc_tiers, dict):
                                mod_total = sum(
                                    len(v) for v in kc_tiers.values() if isinstance(v, list)
                                )
                            elif isinstance(unit.get("kc_ids"), list):
                                mod_total = len(unit["kc_ids"])
                            else:
                                mod_total = int(unit.get("sub_kc_count") or 0)
                            parsed_mods.append(
                                {
                                    "module_id": mod_id,
                                    "name_zh": _strip_internal_outline_markers(unit.get("name_zh"))
                                    or mod_id,
                                    "order": int(unit.get("order") or 0),
                                    "total_kcs": int(mod_total),
                                }
                            )
                        parsed_mods.sort(key=lambda m: (m["order"], m["module_id"]))
                        modules = parsed_mods

        total_kcs = sum(int(m["total_kcs"]) for m in modules)
        if total_kcs == 0 and isinstance(idx_meta, dict) and idx_meta.get("sub_kc_count"):
            total_kcs = int(idx_meta["sub_kc_count"])

        summary = {
            "subject_id": sid,
            "name_zh": name_zh,
            "name_en": name_en,
            "grade_band": grade_band,
            "total_kcs": total_kcs,
            "modules": modules,
        }
        self._module_summaries_cache[sid] = summary
        return summary

    def get_subject_module_summaries(
        self, subject_id: str | None = None
    ) -> dict[str, dict[str, Any]]:
        """Return lightweight cached subject/module summaries without loading `units/u*.json`.

        Reads ONLY `stem_atlas_index.json` metadata + each subject's `curriculum_plan.json`
        and never invokes `_ensure_all_subjects_loaded()`.
        """
        with self._load_lock:
            if subject_id is not None:
                sid = str(subject_id or "").strip()
                if not sid:
                    return {}
                summary = self._build_subject_module_summary(sid)
                return {sid: summary} if summary is not None else {}

            target_sids = list(dict.fromkeys([*self._subjects.keys(), *self._subject_dirs.keys()]))
            out: dict[str, dict[str, Any]] = {}
            for sid in target_sids:
                summary = self._build_subject_module_summary(sid)
                if summary is not None:
                    out[sid] = summary
            return out

    def iter_kcs(self) -> list[AtlasKcSpec]:
        """Alias of `iter_all_kcs()` for cognition schema projection compatibility."""
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            return list(self._kcs.values())

    def iter_v2_plans(self) -> list[CurriculumPlanV2]:
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            return list(self._v2_plans.values())

    def get_v2_plan(self, subject_id: str) -> CurriculumPlanV2 | None:
        sid = str(subject_id or "").strip()
        with self._load_lock:
            self._ensure_subject_loaded(sid)
            return self._v2_plans.get(sid)

    def get_subject(self, subject_id: str) -> SubjectSpec:
        sid = str(subject_id or "").strip()
        with self._load_lock:
            self._ensure_subject_loaded(sid)
            if sid not in self._subjects:
                raise KeyError(f"Unknown atlas subject_id: {sid!r}")
            return self._subjects[sid]

    def get_subject_or_none(self, subject_id: str) -> SubjectSpec | None:
        """Safe subject lookup returning ``None`` instead of raising ``KeyError``."""
        sid = str(subject_id or "").strip()
        with self._load_lock:
            self._ensure_subject_loaded(sid)
            return self._subjects.get(sid)

    def get_kc(self, atlas_kc_id: str) -> AtlasKcSpec:
        kid = str(atlas_kc_id or "").strip()
        with self._load_lock:
            if kid not in self._kcs:
                self._ensure_kc_subject_loaded(kid)
            if kid not in self._kcs:
                raise KeyError(f"Unknown atlas_kc_id: {kid!r}")
            return self._kcs[kid]

    def get_kc_or_none(self, atlas_kc_id: str) -> AtlasKcSpec | None:
        kid = str(atlas_kc_id or "").strip()
        with self._load_lock:
            if kid and kid not in self._kcs:
                self._ensure_kc_subject_loaded(kid)
            return self._kcs.get(kid)

    def resolve_kc_id(self, legacy_v1_id: str) -> str:
        """Resolve a legacy v1 KC ID to its primary v2 Sub-KC ID (or return input if already v2/unmapped)."""
        kid = str(legacy_v1_id or "").strip()
        if not kid:
            return ""
        with self._load_lock:
            mapped = self._v1_to_v2.get(kid)
            if mapped:
                return mapped[0]
            return kid

    def resolve_v2_kc_ids(self, kc_id: str) -> list[str]:
        """Resolve a legacy v1 KC ID (or v2 Sub-KC ID) to matching v2 Sub-KC IDs."""
        kid = str(kc_id or "").strip()
        if not kid:
            return []
        with self._load_lock:
            if kid in self._v1_to_v2:
                return list(self._v1_to_v2[kid])
            kc = self.get_kc_or_none(kid)
            if kc is not None and (kc.unit_id or self.is_v2()):
                return [kid]
            return []

    def resolve_v1_kc_ids(self, kc_id: str) -> list[str]:
        """Resolve a v2 Sub-KC ID (or v1 KC ID) back to legacy v1 KC IDs."""
        kid = str(kc_id or "").strip()
        if not kid:
            return []
        with self._load_lock:
            if kid in self._v2_to_v1:
                return list(self._v2_to_v1[kid])
            kc = self.get_kc_or_none(kid)
            if kc is not None and kc.legacy_v1_kc_ids:
                return list(kc.legacy_v1_kc_ids)
            if kid in self._v1_to_v2 or (kc is not None and not kc.unit_id):
                return [kid]
            return []

    def get_kc_or_alias(self, kc_id: str) -> AtlasKcSpec:
        """Look up a KC by exact ID or bidirectional ``legacy_v1_kc_ids`` alias."""
        kid = str(kc_id or "").strip()
        with self._load_lock:
            if kid in self._kcs:
                return self._kcs[kid]
            self._ensure_kc_subject_loaded(kid)
            if kid in self._kcs:
                return self._kcs[kid]
            for v2_id in self._v1_to_v2.get(kid, ()):
                kc = self.get_kc_or_none(v2_id)
                if kc is not None:
                    return kc
            for v1_id in self._v2_to_v1.get(kid, ()):
                kc = self.get_kc_or_none(v1_id)
                if kc is not None:
                    return kc
            raise KeyError(f"Unknown atlas_kc_id or alias: {kid!r}")

    def iter_subject_kcs(self, subject_id: str) -> list[AtlasKcSpec]:
        sid = str(subject_id or "").strip()
        with self._load_lock:
            self.get_subject(sid)
            return list(self._subject_kcs.get(sid, ()))

    def iter_edges(self) -> list[tuple[str, str]]:
        """Return all `(prereq_kc_id, target_kc_id)` prerequisite edges in the Atlas."""
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            return list(self._edges)

    def _resolve_prereq_kcs(self, prereq_id: str) -> list[AtlasKcSpec]:
        """Resolve a prerequisite ID to active `AtlasKcSpec` nodes, including v1->v2 aliases."""
        pid = str(prereq_id or "").strip()
        if not pid:
            return []
        direct = self.get_kc_or_none(pid)
        if direct is not None:
            return [direct]
        resolved: list[AtlasKcSpec] = []
        seen: set[str] = set()
        for mapped_id in (*self._v1_to_v2.get(pid, ()), *self._v2_to_v1.get(pid, ())):
            kc = self.get_kc_or_none(mapped_id)
            if kc is not None and kc.atlas_kc_id not in seen:
                seen.add(kc.atlas_kc_id)
                resolved.append(kc)
        return resolved

    def get_reverse_prereq_hops(self, atlas_kc_id: str, max_hops: int = 2) -> dict[str, int]:
        """Return `{prereq_kc_id: min_hop_distance}` walking backward `<= max_hops` along `prerequisite_of`."""
        self.get_kc(atlas_kc_id)
        if max_hops < 1:
            return {}
        hops: dict[str, int] = {}
        queue: deque[tuple[str, int]] = deque([(atlas_kc_id, 0)])
        while queue:
            cur_id, dist = queue.popleft()
            if dist >= max_hops:
                continue
            cur_kc = self._kcs.get(cur_id)
            if cur_kc is None:
                continue
            for prereq_id in cur_kc.prerequisite_ids:
                for prereq in self._resolve_prereq_kcs(prereq_id):
                    resolved_id = prereq.atlas_kc_id
                    if resolved_id == atlas_kc_id:
                        continue
                    next_dist = dist + 1
                    if resolved_id not in hops or next_dist < hops[resolved_id]:
                        hops[resolved_id] = next_dist
                        queue.append((resolved_id, next_dist))
        return hops

    def get_reverse_prereqs(self, atlas_kc_id: str, max_hops: int = 2) -> list[AtlasKcSpec]:
        """Return prerequisite `AtlasKcSpec` nodes within `max_hops` backward hops of `atlas_kc_id`."""
        hops = self.get_reverse_prereq_hops(atlas_kc_id, max_hops=max_hops)
        return [self._kcs[kid] for kid in hops]

    def get_external_prereqs(self, subject_id: str, max_hops: int = 2) -> list[AtlasKcSpec]:
        """Return external (non-`subject_id`) prerequisite KCs within `max_hops` downward hops."""
        self.get_subject(subject_id)
        if max_hops < 1:
            return []
        visited_dist: dict[str, int] = {}
        queue: deque[tuple[str, int]] = deque()
        for kc in self.iter_subject_kcs(subject_id):
            for prereq_id in kc.prerequisite_ids:
                for prereq in self._resolve_prereq_kcs(prereq_id):
                    resolved_id = prereq.atlas_kc_id
                    if prereq.subject_id == subject_id:
                        continue
                    if resolved_id not in visited_dist:
                        visited_dist[resolved_id] = 1
                        queue.append((resolved_id, 1))
        while queue:
            cur_id, dist = queue.popleft()
            if dist >= max_hops:
                continue
            cur_kc = self._kcs[cur_id]
            for prereq_id in cur_kc.prerequisite_ids:
                for prereq in self._resolve_prereq_kcs(prereq_id):
                    resolved_id = prereq.atlas_kc_id
                    if prereq.subject_id == subject_id:
                        continue
                    if resolved_id not in visited_dist:
                        visited_dist[resolved_id] = dist + 1
                        queue.append((resolved_id, dist + 1))
        return [self._kcs[kid] for kid in visited_dist]

    def get_dependents(self, atlas_kc_id: str) -> list[str]:
        kid = str(atlas_kc_id or "").strip()
        with self._load_lock:
            self._ensure_all_subjects_loaded()
            seen: list[str] = []
            for candidate in (
                kid,
                *self._v2_to_v1.get(kid, ()),
                *self._v1_to_v2.get(kid, ()),
            ):
                for dep in self._dependents.get(candidate, ()):
                    if dep not in seen:
                        seen.append(dep)
            return seen

    def render_diagnostic_item(self, template_id: str, seed: int | str = 0) -> DiagnosticItem:
        from .diagnostic_templates import render_diagnostic_item as _render_diagnostic_item

        tid = str(template_id or "").strip()
        kid = tid[5:] if tid.startswith("diag.") else tid
        kc = self.get_kc(kid)
        unit_bank = self.load_unit_bank(kc.subject_id, kc.unit_id or kc.module_id)
        return _render_diagnostic_item(
            tid,
            seed=seed,
            kc_meta={
                "atlas_kc_id": kc.atlas_kc_id,
                "subject_id": kc.subject_id,
                "name_zh": kc.name_zh,
                "unit_id": kc.unit_id or kc.module_id,
                "verifier_binding": kc.verifier_binding,
                "misconception_codes": kc.misconception_codes,
                "template_quality": kc.template_quality,
            },
            unit_bank=unit_bank,
        )

    def render_worked_example_ladder(
        self, ladder_template_id: str, seed: int | str = 0
    ) -> dict[str, Any]:
        from .diagnostic_templates import (
            render_worked_example_ladder as _render_worked_example_ladder,
        )

        return _render_worked_example_ladder(ladder_template_id, seed=seed)

    def render_visualizer_template(
        self,
        template_id: str,
        params: dict[str, Any] | None = None,
        *,
        kc_id: str | None = None,
        lang: str = "zh",
    ) -> str:
        from .html_templates import render_visualizer_template as _render_visualizer_template

        return _render_visualizer_template(template_id, params=params, kc_id=kc_id, lang=lang)

    @staticmethod
    def resolve_runtime_visualizer_id(engine: str) -> str:
        from .html_templates import resolve_visualizer_id

        return resolve_visualizer_id(engine)

    @staticmethod
    def _normalize_unit_slug(unit_id: str) -> str:
        raw = str(unit_id or "").strip()
        if not raw:
            return ""
        if "." in raw:
            parts = [p for p in raw.split(".") if p]
            for part in parts:
                if len(part) >= 2 and part[0] in {"u", "m"} and part[1:].isdigit():
                    return part
            return parts[-1] if parts else raw
        return raw

    @staticmethod
    def _index_unit_bank_payload(raw_payload: Any) -> dict[str, Any]:
        def _index_list(entries: list[Any]) -> dict[str, Any]:
            indexed: dict[str, Any] = {}
            for item in entries:
                if not isinstance(item, dict):
                    continue
                kid = str(item.get("sub_kc_id") or item.get("atlas_kc_id") or "").strip()
                if not kid:
                    continue
                existing = indexed.get(kid)
                if existing is None:
                    indexed[kid] = item
                elif isinstance(existing, list):
                    existing.append(item)
                else:
                    indexed[kid] = [existing, item]
            return indexed

        if isinstance(raw_payload, list):
            return _index_list(raw_payload)
        if not isinstance(raw_payload, dict):
            return {}

        for wrapper_key in ("items", "specs", "verified_specs", "problems", "sub_kcs", "entries"):
            inner = raw_payload.get(wrapper_key)
            if isinstance(inner, list):
                return _index_list(inner)
            if isinstance(inner, dict):
                return {str(k): v for k, v in inner.items()}

        metadata_keys = {"schema_version", "subject_id", "unit_id", "generated_at", "metadata"}
        return {str(k): v for k, v in raw_payload.items() if str(k) not in metadata_keys}

    def load_unit_bank(self, subject_id: str, unit_id: str) -> dict[str, Any]:
        """Lazy on-demand loader for ``<banks_root>/<subject_id>/<unit_slug>.json[.gz]``."""
        sid = str(subject_id or "").strip()
        unit_slug = self._normalize_unit_slug(unit_id)
        if not sid or not unit_slug:
            return {}

        cache_key = (sid, unit_slug)
        with self._load_lock:
            if cache_key in self._unit_bank_cache:
                return self._unit_bank_cache[cache_key]

            candidate_paths: list[Path] = []
            subj_bank_dir = self._subject_bank_dirs.get(sid)
            if subj_bank_dir is not None:
                candidate_paths.append(subj_bank_dir / f"{unit_slug}.json")
                candidate_paths.append(subj_bank_dir / f"{unit_slug}.json.gz")
            for b_root in (*self._mounted_banks_roots, self._banks_root):
                candidate_paths.append(b_root / sid / f"{unit_slug}.json")
                candidate_paths.append(b_root / sid / f"{unit_slug}.json.gz")

            bank_path = next((p for p in candidate_paths if p.is_file()), None)
            if bank_path is None:
                self._unit_bank_cache[cache_key] = {}
                return {}

            try:
                if bank_path.name.endswith(".gz"):
                    with gzip.open(bank_path, "rt", encoding="utf-8") as fh:
                        raw = json.load(fh)
                else:
                    raw = json.loads(bank_path.read_text(encoding="utf-8"))
            except (OSError, EOFError, json.JSONDecodeError, ValueError):
                self._unit_bank_cache[cache_key] = {}
                return {}

            indexed = self._index_unit_bank_payload(raw)
            if (
                sid in {"u_calc", "u_linalg", "u_prob", "h_phys"}
                and bank_path.parent.parent in self._mounted_banks_roots
            ):
                from .published_bank_guidance import match_published_question

                indexed = {
                    kid: match_published_question(kid, spec) for kid, spec in indexed.items()
                }
            self._unit_bank_cache[cache_key] = indexed
            return indexed

    @staticmethod
    def _resolve_template_placeholder(
        inner: str,
        params: dict[str, Any],
        raw_env: dict[str, Any],
    ) -> str | None:
        if inner in params:
            return _format_template_value(params[inner])
        normalized = inner.replace("__", "_")
        if normalized in params:
            return _format_template_value(params[normalized])
        if "{" in inner or "}" in inner:
            return None
        if "\\" in inner and "'" not in inner and '"' not in inner:
            return None
        try:
            prepared = _rawify_expr_quotes(_preprocess_js_ternary(inner.strip()))
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SyntaxWarning)
                tree = ast.parse(prepared, mode="eval")
            has_var = any(
                isinstance(node, ast.Name) and node.id in raw_env for node in ast.walk(tree)
            )
            if not has_var:
                return None
            evaluated = _eval_ast_node(tree, raw_env)
        except Exception:
            return None
        return _format_template_value(evaluated)

    @staticmethod
    def _ends_with_latex_frac_first_arg(before: str) -> bool:
        """Return True if `before` ends with `\\frac{...}` (including nested braces like `\\frac{{a}}`)."""
        if _LATEX_FRAC_SECOND_ARG_RE.search(before):
            return True
        if not before.endswith("}"):
            return False
        depth = 0
        idx = len(before) - 1
        while idx >= 0:
            ch = before[idx]
            if ch == "}":
                depth += 1
            elif ch == "{":
                depth -= 1
                if depth == 0:
                    prefix = before[:idx]
                    return prefix.endswith(
                        (
                            "\\frac",
                            "\\dfrac",
                            "\\tfrac",
                            "\\cfrac",
                            "\\binom",
                            "\\dbinom",
                            "\\tbinom",
                        )
                    )
            idx -= 1
        return False

    @classmethod
    def _is_latex_command_arg(cls, text: str, brace_start: int, inner: str) -> tuple[bool, bool]:
        """Return `(is_cmd_arg, should_skip_symbolic)` for `{inner}` at `brace_start`."""
        before = text[:brace_start]
        if _LATEX_TEXT_LITERAL_CMDS_RE.search(before):
            # Never interpolate bare single-brace LaTeX text/unit/operator commands such as
            # `\text{ K}`, `\text{ m}`, `\text{p}K_a`, `\text{n}`, `\mathrm{tr}`.
            # (Double braces `\text{{{var}}}` or nested `{var}` inside `\text{ {var}}` still work.)
            return True, True
        if cls._ends_with_latex_frac_first_arg(before):
            if len(inner) == 1 and inner.isalpha():
                return True, True
            return True, False
        if _LATEX_ARG_CMDS_RE.search(before):
            if (
                before.endswith(
                    ("\\frac", "\\dfrac", "\\tfrac", "\\cfrac", "\\binom", "\\dbinom", "\\tbinom")
                )
                and len(inner) == 1
                and inner.isalpha()
            ):
                return True, True
            return True, False
        return False, False

    @staticmethod
    def _unescaped_latex_script_op(before: str) -> str:
        """Return `'_'` or `'^'` if `before` ends with an unescaped LaTeX script operator."""
        if not before or before[-1] not in {"_", "^"}:
            return ""
        bs = 0
        idx = len(before) - 2
        while idx >= 0 and before[idx] == "\\":
            bs += 1
            idx -= 1
        return before[-1] if (bs % 2 == 0) else ""

    @classmethod
    def _resolve_latex_script_placeholder(
        cls,
        script_op: str,
        before: str,
        inner: str,
        params: dict[str, Any],
    ) -> str | None:
        """Resolve `{inner}` directly following unescaped `_` or `^` without breaking LaTeX scripts.

        Rules:
        - NEVER AST-evaluate arithmetic/symbolic expressions inside `_{...}` or `^{...}`
          (e.g. `$v_{x/2}$`, `$x_{n+1}$`, `$2^{n-1}$`, `$x^{-p}$`, `$y^{(k)}$`, `$P_{n-1}[x]$`).
        - For subscripts `_{key}` where `key` is a direct parameter name, protect symbolic
          variable subscripts like `$E_{p1}$`, `$E_{p2}$`, `$v_{x}$`, `$\\vec{v}_{x}$`,
          `$\\mathbf{E}_{x}$` unless the subscript is an explicit template variable (`_` in key,
          e.g. `a_coeff`), follows a chemical element text base (`\\text{C}_{a}`, `\\mathrm{H}_{b}`),
          or follows an operator base (`\\int_{a}`, `\\sum_{k}`).
        - For superscripts `^{key}`, protect matrix/operator superscripts like `$A^{T}$`, `$(AB)^{T}$`,
          `$M^{H}$` while allowing direct parameter keys (e.g. `{a}^{n}`, `x^{b}`, `e^{pa_tex}`,
          `\\int_{0}^{c}`).
        """
        direct_key: str | None = None
        if inner in params:
            direct_key = inner
        else:
            normalized = inner.replace("__", "_")
            if normalized in params:
                direct_key = normalized
        if direct_key is None:
            return None
        base = before[:-1]
        if script_op == "_":
            if "_" in direct_key:
                return _format_template_value(params[direct_key])
            if _LATEX_CHEM_SUB_BASE_RE.search(base) or _LATEX_SCRIPT_OP_BASE_RE.search(base):
                return _format_template_value(params[direct_key])
            return None
        if direct_key in {"T", "H"} and _LATEX_MATRIX_OP_BASE_RE.search(base):
            return None
        return _format_template_value(params[direct_key])

    @classmethod
    def _format_bank_template_text(
        cls,
        text: str,
        params: dict[str, Any],
        raw_env: dict[str, Any] | None = None,
    ) -> str:
        rendered = str(text or "")
        if not rendered or not params:
            return rendered
        eval_env = raw_env if raw_env is not None else params
        cleaned = _strip_non_latex_dollar_braces(rendered)
        out: list[str] = []
        i = 0
        n = len(cleaned)
        while i < n:
            if cleaned[i] == "{":
                if i + 1 < n and cleaned[i + 1] == "{":
                    end_inner = _find_matching_brace(cleaned, i + 1)
                    if end_inner != -1 and end_inner + 1 < n and cleaned[end_inner + 1] == "}":
                        inner = cleaned[i + 2 : end_inner]
                        rep = cls._resolve_template_placeholder(inner, params, eval_env)
                        if rep is not None:
                            out.append("{" + rep + "}")
                            i = end_inner + 2
                            continue
                end_b = _find_matching_brace(cleaned, i)
                if end_b != -1:
                    inner = cleaned[i + 1 : end_b]
                    before = cleaned[:i]
                    script_op = cls._unescaped_latex_script_op(before)
                    if script_op:
                        rep = cls._resolve_latex_script_placeholder(
                            script_op, before, inner, params
                        )
                        if rep is not None:
                            # Keep braces for multi-char or signed values (`e^{-0.4}`, `C_{12}`);
                            # emit single ASCII alphanumeric directly (`C_1`, `3^4`) for compatibility
                            # with chemistry/LaTeX single-token script conventions.
                            if len(rep) == 1 and rep.isascii() and rep.isalnum():
                                out.append(rep)
                            else:
                                out.append("{" + rep + "}")
                            i = end_b + 1
                            continue
                        # Preserve flat LaTeX script groups verbatim (e.g. `_{x/2}`, `^{n+1}`, `_{p1}`).
                        # If `inner` contains nested braces (e.g. `^{-p{a}}`, `^{-{k}}`), fall through
                        # so inner `{var}` placeholders are still interpolated inside the outer braces.
                        if "{" not in inner:
                            out.append(cleaned[i : end_b + 1])
                            i = end_b + 1
                            continue
                    is_cmd_arg, skip_symbolic = cls._is_latex_command_arg(cleaned, i, inner)
                    if not skip_symbolic:
                        rep = cls._resolve_template_placeholder(inner, params, eval_env)
                        if rep is not None:
                            if is_cmd_arg:
                                out.append("{" + rep + "}")
                            else:
                                out.append(rep)
                            i = end_b + 1
                            continue
                    elif is_cmd_arg and "{" not in inner:
                        out.append(cleaned[i : end_b + 1])
                        i = end_b + 1
                        continue
            out.append(cleaned[i])
            i += 1
        return "".join(out)

    @classmethod
    def _format_bank_nested(
        cls,
        value: Any,
        params: dict[str, Any],
        raw_env: dict[str, Any],
    ) -> Any:
        if isinstance(value, str):
            return cls._format_bank_template_text(value, params, raw_env)
        if isinstance(value, list):
            return [cls._format_bank_nested(item, params, raw_env) for item in value]
        if isinstance(value, dict):
            formatted: dict[Any, Any] = {}
            for k, v in value.items():
                new_k = (
                    cls._format_bank_template_text(k, params, raw_env)
                    if isinstance(k, str) and ("{" in k or "$" in k)
                    else k
                )
                formatted[new_k] = cls._format_bank_nested(v, params, raw_env)
            return formatted
        return value

    @classmethod
    def _resolve_variant_derived(
        cls,
        derived: dict[str, Any],
        base_env: dict[str, Any],
    ) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """Resolve `variant_pool['derived']` in dependency order; returns `(params, raw_env, all_ok)`."""
        params = dict(base_env)
        raw_env = dict(base_env)
        all_ok = True
        pending: list[tuple[str, Any]] = [(str(k), v) for k, v in derived.items()]
        for _ in range(len(pending) + 1):
            next_pending: list[tuple[str, Any]] = []
            for dk, dv in pending:
                if isinstance(dv, dict):
                    raw_env[dk] = dv
                    cur: Any = dv
                    while isinstance(cur, dict):
                        matched = None
                        for ev in params.values():
                            sev = str(ev)
                            if sev in cur:
                                matched = cur[sev]
                                break
                        if matched is None:
                            break
                        cur = matched
                    params[dk] = cur if not isinstance(cur, dict) else str(cur)
                elif isinstance(dv, str):
                    if "{" in dv or "$" in dv or "\\" in dv:
                        if ("'" in dv or '"' in dv) and "{" not in dv:
                            try:
                                val = _safe_ast_eval_expr(dv, raw_env)
                                params[dk] = val
                                raw_env[dk] = val
                                continue
                            except NameError:
                                next_pending.append((dk, dv))
                                continue
                            except Exception:
                                all_ok = False
                        if "{" not in dv:
                            params[dk] = dv
                            raw_env[dk] = dv
                        else:
                            formatted = cls._format_bank_template_text(dv, params, raw_env)
                            params[dk] = formatted
                            raw_env[dk] = formatted
                    else:
                        try:
                            val = _safe_ast_eval_expr(dv, raw_env)
                            params[dk] = val
                            raw_env[dk] = val
                        except NameError:
                            next_pending.append((dk, dv))
                        except Exception:
                            all_ok = False
                            params[dk] = dv
                            raw_env[dk] = dv
                else:
                    params[dk] = dv
                    raw_env[dk] = dv
            if not next_pending:
                break
            if len(next_pending) == len(pending):
                all_ok = False
                for dk, dv in next_pending:
                    params[dk] = dv
                    raw_env[dk] = dv
                break
            pending = next_pending
        return params, raw_env, all_ok

    @classmethod
    def _instantiate_variant_pool(
        cls,
        kid: str,
        variant_pool: Any,
        *,
        seed: int | str,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        if isinstance(variant_pool, list) and variant_pool:
            v_digest = hashlib.sha256(f"{kid}:variant:{seed}".encode("utf-8")).digest()
            v_idx = int.from_bytes(v_digest[:8], "big") % len(variant_pool)
            raw_var = variant_pool[v_idx]
            if not isinstance(raw_var, dict):
                return {}, {}
            base_env: dict[str, Any] = {}
            for bucket in ("scenarios", "params"):
                sub_map = raw_var.get(bucket)
                if isinstance(sub_map, dict):
                    base_env.update(sub_map)
            for k_raw, v_raw in raw_var.items():
                if k_raw not in {"params", "constraint", "derived", "scenarios"}:
                    base_env[str(k_raw)] = v_raw
            derived = raw_var.get("derived")
            if isinstance(derived, dict) and derived:
                params, raw_env, _ = cls._resolve_variant_derived(derived, base_env)
                return params, raw_env
            return base_env, dict(base_env)

        if not isinstance(variant_pool, dict):
            return {}, {}

        scenarios = variant_pool.get("scenarios")
        vp_params = variant_pool.get("params")
        constraint = variant_pool.get("constraint")
        derived = variant_pool.get("derived")

        fallback_pair: tuple[dict[str, Any], dict[str, Any]] | None = None
        constraint_pair: tuple[dict[str, Any], dict[str, Any]] | None = None

        for attempt in range(32):
            suffix = "" if attempt == 0 else f":{attempt}"
            env: dict[str, Any] = {}
            if isinstance(scenarios, list) and scenarios:
                s_digest = hashlib.sha256(f"{kid}:scenario:{seed}{suffix}".encode("utf-8")).digest()
                s_idx = int.from_bytes(s_digest[:8], "big") % len(scenarios)
                if isinstance(scenarios[s_idx], dict):
                    env.update(scenarios[s_idx])
                    _label_composite_choices(env)
            str_params: dict[str, str] = {}
            if isinstance(vp_params, dict):
                for p_key, p_vals in vp_params.items():
                    key_str = str(p_key)
                    if isinstance(p_vals, list) and p_vals:
                        p_digest = hashlib.sha256(
                            f"{kid}:p:{p_key}:{seed}{suffix}".encode("utf-8")
                        ).digest()
                        env[key_str] = p_vals[int.from_bytes(p_digest[:8], "big") % len(p_vals)]
                    elif isinstance(p_vals, str):
                        str_params[key_str] = p_vals
                    elif not isinstance(p_vals, (dict, list)):
                        env[key_str] = p_vals
            for p_key, p_expr in str_params.items():
                try:
                    env[p_key] = _safe_ast_eval_expr(p_expr, env)
                except Exception:
                    env[p_key] = p_expr

            constraint_ok = True
            if isinstance(constraint, str) and constraint.strip():
                try:
                    constraint_ok = bool(_safe_ast_eval_expr(constraint, env))
                except Exception:
                    constraint_ok = False

            if isinstance(derived, dict) and derived:
                params, raw_env, derived_ok = cls._resolve_variant_derived(derived, env)
            else:
                params, raw_env, derived_ok = env, dict(env), True

            if fallback_pair is None:
                fallback_pair = (params, raw_env)
            if constraint_ok and constraint_pair is None:
                constraint_pair = (params, raw_env)
            if constraint_ok and derived_ok:
                return params, raw_env

        if constraint_pair is not None:
            return constraint_pair
        return fallback_pair if fallback_pair is not None else ({}, {})

    @staticmethod
    def _is_quarantined_entry(entry: Any) -> bool:
        return (
            isinstance(entry, dict)
            and str(entry.get("audit_status") or "").strip().lower() == "quarantined"
        )

    def get_sub_kc_bank_spec(
        self,
        sub_kc_id: str,
        *,
        seed: int | str = 0,
        include_quarantined: bool = False,
    ) -> StepScaffoldProblemSpec | None:
        """Resolve and validate one `StepScaffoldProblemSpec` from unit banks on demand.

        Entries marked ``audit_status == "quarantined"`` are excluded by default so
        callers safely degrade to L2 ``kc_templates``.
        """
        kid = str(sub_kc_id or "").strip()
        if not kid:
            return None

        kc = self.get_kc_or_none(kid)
        subject_id = ""
        unit_id = ""
        if kc is not None:
            subject_id = kc.subject_id
            unit_id = kc.unit_id or kc.module_id

        if not subject_id or not unit_id:
            parts = [p for p in kid.split(".") if p]
            if len(parts) >= 2:
                subject_id = subject_id or parts[0]
                unit_id = unit_id or parts[1]

        if not subject_id or not unit_id:
            return None

        unit_bank = self.load_unit_bank(subject_id, unit_id)
        if not unit_bank:
            return None

        entry = unit_bank.get(kid)
        if entry is None and kc is not None:
            entry = unit_bank.get(kc.atlas_kc_id)
        if entry is None:
            return None

        if not include_quarantined and self._is_quarantined_entry(entry):
            return None

        if isinstance(entry, list):
            candidates = entry
        elif isinstance(entry, dict) and isinstance(entry.get("variants"), list):
            candidates = entry["variants"]
        elif isinstance(entry, dict) and isinstance(entry.get("specs"), list):
            candidates = entry["specs"]
        elif isinstance(entry, dict):
            candidates = [entry]
        else:
            return None

        if not include_quarantined:
            candidates = [c for c in candidates if not self._is_quarantined_entry(c)]

        if not candidates:
            return None

        digest = hashlib.sha256(f"{kid}:{seed}".encode("utf-8")).digest()
        idx = int.from_bytes(digest[:8], "big") % len(candidates)
        chosen = candidates[idx]
        if not isinstance(chosen, dict):
            return None

        payload = dict(chosen)
        if kid == "u_calc.u01.t01.s1":
            from .calculus_guidance import match_first_question

            payload = match_first_question(payload)
        payload.setdefault("atlas_kc_id", str(payload.get("sub_kc_id") or kid))
        payload.setdefault("subject_id", subject_id)
        if not payload.get("problem_id"):
            payload["problem_id"] = f"{kid}.bank.{idx}"

        params: dict[str, Any] = {}
        raw_env: dict[str, Any] = {}
        variant_pool = payload.get("variant_pool")
        if variant_pool is not None:
            params, raw_env = self._instantiate_variant_pool(kid, variant_pool, seed=seed)
            if raw_env or params:
                payload.setdefault("instantiated_params", dict(raw_env or params))

        if "stem_zh" not in payload and (
            "stem_zh_template" in payload or "stem_zh_template" in params
        ):
            stem_tmpl = str(params.get("stem_zh_template") or payload.get("stem_zh_template") or "")
            payload["stem_zh"] = self._format_bank_template_text(stem_tmpl, params, raw_env)
        elif params and isinstance(payload.get("stem_zh"), str):
            payload["stem_zh"] = self._format_bank_template_text(
                payload["stem_zh"], params, raw_env
            )

        if params and isinstance(payload.get("stem_en"), str):
            payload["stem_en"] = self._format_bank_template_text(
                payload["stem_en"], params, raw_env
            )

        if "final_answer" not in payload and (
            "final_answer_template" in payload or "final_answer_template" in params
        ):
            final_tmpl = str(
                params.get("final_answer_template") or payload.get("final_answer_template") or ""
            )
            payload["final_answer"] = self._format_bank_template_text(final_tmpl, params, raw_env)
        elif params and isinstance(payload.get("final_answer"), str):
            payload["final_answer"] = self._format_bank_template_text(
                payload["final_answer"], params, raw_env
            )

        if params:
            for list_field in ("final_options", "concept_rubric"):
                if isinstance(payload.get(list_field), list):
                    payload[list_field] = self._format_bank_nested(
                        payload[list_field], params, raw_env
                    )

        raw_steps = payload.get("steps")
        if isinstance(raw_steps, list):
            norm_steps: list[dict[str, Any]] = []
            for s_idx, raw_step in enumerate(raw_steps, start=1):
                if not isinstance(raw_step, dict):
                    continue
                step_copy = dict(raw_step)
                step_copy.setdefault("step_index", s_idx)
                raw_hints = step_copy.get("hints")
                if isinstance(raw_hints, list):
                    norm_hints: list[dict[str, Any]] = []
                    for h in raw_hints:
                        if not isinstance(h, dict):
                            continue
                        h_copy = dict(h)
                        if "prompt_zh" not in h_copy and "text_zh" in h_copy:
                            h_copy["prompt_zh"] = h_copy["text_zh"]
                        norm_hints.append(h_copy)
                    step_copy["hints"] = norm_hints
                if params:
                    step_copy = self._format_bank_nested(step_copy, params, raw_env)
                norm_steps.append(step_copy)
            payload["steps"] = norm_steps

        try:
            spec = StepScaffoldProblemSpec.model_validate(payload)
            if spec.subject_id == "u_calc":
                from .calculus_variants import prepare_calculus_variant

                prepare_calculus_variant(spec)
            elif spec.subject_id == "h_phys":
                from .physics_variants import prepare_physics_variant

                prepare_physics_variant(spec)
            return spec
        except (ValidationError, ValueError, TypeError):
            return None


_REGISTRY_LOCK = threading.RLock()
_SINGLETON_REGISTRY: AtlasRegistry | None = None


def _clear_atlas_registry_cache() -> None:
    global _SINGLETON_REGISTRY
    with _REGISTRY_LOCK:
        _SINGLETON_REGISTRY = None


def get_atlas_registry() -> AtlasRegistry:
    """Return the cached singleton `AtlasRegistry` instance (pure v2 with lazy subject loading)."""
    global _SINGLETON_REGISTRY
    if _SINGLETON_REGISTRY is not None:
        return _SINGLETON_REGISTRY
    with _REGISTRY_LOCK:
        if _SINGLETON_REGISTRY is None:
            reg = AtlasRegistry(v2_root=_DEFAULT_ATLAS_DIR)
            try:
                from .pack_manager import mount_installed_packs

                mount_installed_packs(registry=reg)
            except Exception:
                pass
            _SINGLETON_REGISTRY = reg
        return _SINGLETON_REGISTRY


get_atlas_registry.cache_clear = _clear_atlas_registry_cache  # type: ignore[attr-defined]


@lru_cache(maxsize=1)
def get_atlas_kc_by_id_cf() -> dict[str, AtlasKcSpec]:
    """Return a cached module-level casefold KC lookup dict for the singleton `AtlasRegistry`."""
    return get_atlas_registry().get_kc_by_id_cf()


__all__ = [
    "AtlasKcSpec",
    "AtlasModuleSpec",
    "AtlasRegistry",
    "DiagnosticItem",
    "SubjectSpec",
    "get_atlas_kc_by_id_cf",
    "get_atlas_registry",
]

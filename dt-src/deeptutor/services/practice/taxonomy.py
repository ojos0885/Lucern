"""0-Token 4-Level Hierarchical Review Taxonomy & Deterministic Backfill Engine (M8-Review §1).

Unifies the 9-subject STEM Atlas hierarchy (`grade_band` -> `subject_id` -> `module_id` -> `knowledge_point_id`)
with custom courses (`course:<path_id>`), reading materials (`material:<mat_id>`), categories (`category:<cat_id>`),
and uncategorized fallback (`('custom', '', '')`).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any

from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

STEM_SUBJECT_IDS: tuple[str, ...] = (
    "j_math",
    "j_phys",
    "j_chem",
    "h_math",
    "h_phys",
    "h_chem",
    "h_bio",
    "u_calc",
    "u_linalg",
    "u_prob",
)

STEM_SUBJECT_GRADE_BAND: dict[str, str] = {
    "j_math": "junior_high",
    "j_phys": "junior_high",
    "j_chem": "junior_high",
    "h_math": "high_school",
    "h_phys": "high_school",
    "h_chem": "high_school",
    "h_bio": "high_school",
    "u_calc": "university",
    "u_linalg": "university",
    "u_prob": "university",
}

# L8 guard: 8 legacy cross-subject generic misconception codes must NEVER be used
# to infer a card's subject in P4 (e.g., `sign_inversion` has metadata `j_math`
# only as its foundational origin, not because every sign error belongs to junior math).
CROSS_SUBJECT_GENERIC_MISCONCEPTIONS: frozenset[str] = frozenset(
    {
        "sign_inversion",
        "formula_misapplied",
        "domain_boundary_omitted",
        "converse_confusion",
        "coefficient_dropped",
        "chain_rule_missing_inner",
        "trig_function_swap",
        "integral_bounds_not_updated",
    }
)

# Strictly 10-subject prefixed misconception codes -> subject_id (M8-Review §1.4 P4).
_PREFIX_TO_SUBJECT: tuple[tuple[str, str], ...] = (
    ("jm_", "j_math"),
    ("jp_", "j_phys"),
    ("jc_", "j_chem"),
    ("hm_", "h_math"),
    ("hp_", "h_phys"),
    ("hc_", "h_chem"),
    ("hb_", "h_bio"),
    ("uc_", "u_calc"),
    ("ul_", "u_linalg"),
    ("up_", "u_prob"),
)

# High-precision explicit subject cues for P4 fallback (conservative — never guesses).
# Ordered in two tiers:
#   1) Explicit subject-level / textbook-edition cues ALWAYS win over topic keywords;
#   2) Unambiguous topic-level cues only match when no explicit subject cue is present.
_TIER1_EXPLICIT_SUBJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("j_phys", re.compile(r"(?:初中物理|中考物理|八年级物理|九年级物理|junior\s+high\s+physics)", re.I)),
    ("j_chem", re.compile(r"(?:初中化学|中考化学|九年级化学|junior\s+high\s+chemistry)", re.I)),
    ("j_math", re.compile(r"(?:初中数学|中考数学|七年级数学|八年级数学|九年级数学|junior\s+high\s+math)", re.I)),
    ("h_phys", re.compile(r"(?:高中物理|高考物理|高[一二三]物理|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?物理|物理[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+physics)", re.I)),
    ("h_chem", re.compile(r"(?:高中化学|高考化学|高[一二三]化学|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?化学|化学[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+chemistry)", re.I)),
    ("h_bio", re.compile(r"(?:高中生物|高考生物|高[一二三]生物|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?生物|生物[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+biology)", re.I)),
    ("h_math", re.compile(r"(?:高中数学|高考数学|高[一二三]数学|(?:(?<!选择性)必修|选择性必修|选必)[^\n]{0,12}?数学|数学[^\n]{0,12}?(?:(?<!选择性)必修|选择性必修|选必)|high\s+school\s+math)", re.I)),
    ("u_calc", re.compile(r"(?:高等数学|大学高数|多元微积分|微积分|multivariable\s+calculus|calculus\s+(?:i|ii|iii))", re.I)),
    ("u_linalg", re.compile(r"(?:线性代数|大学线代|linear\s+algebra)", re.I)),
    ("u_prob", re.compile(r"(?:概率论与数理统计|概率论|数理统计|大学概统|probability\s+theory|mathematical\s+statistics)", re.I)),
)

_TIER2_TOPIC_SUBJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("u_calc", re.compile(r"(?:重积分|曲线曲面积分|无穷级数|常微分方程|differential\s+equations)", re.I)),
    ("u_linalg", re.compile(r"(?:eigenvalue|奇异值分解|正交对角化|二次型与正定矩阵)", re.I)),
    ("u_prob", re.compile(r"(?:极大似然估计|最大似然估计|极大似然|矩估计|中心极限定理|随机变量|分布列|贝叶斯公式|贝叶斯|全概率公式|假设检验|置信区间|切比雪夫|大数定律|协方差|相关系数|方差分析|\bANOVA\b|卡方检验|拟合优度|列联表|最小二乘|一元线性回归|抽样分布|泊松分布|二项分布|正态分布|指数分布|概率密度|分布函数)", re.I)),
    ("h_phys", re.compile(r"(?:匀变速直线运动|共点力平衡|牛顿运动定律|万有引力|带电粒子在电场中的运动|闭合电路欧姆定律|动量守恒定律|(?:法拉第|(?:选择性必修|选必)[\s\S]{0,24}?)电磁感应|洛伦兹力|理想变压器|分子动理论(?!初步)|光电效应)", re.I)),
    ("h_chem", re.compile(r"(?:有机化学基础|化学反应原理|物质结构与性质|(?:选择性必修|选必)[二三23]?[\s\S]{0,16}?(?:物质结构|晶体|杂化|配合物|有机)|物质的量|阿伏伽德罗常数|气体摩尔体积|离子反应|离子方程式|氧化还原反应|双线桥|单线桥|元素周期律|第一电离能|电负性|盖斯定律|反应焓|中和热|化学反应速率|化学平衡|平衡常数|勒夏特列|电离平衡|水的离子积|盐类水解|溶度积|\bKsp\b|原电池|电解池|电化学|离子交换膜|盐桥|金属腐蚀与防护|酸碱中和滴定|原子轨道|电子排布式|杂化轨道|\bVSEPR\b|价层电子对互斥|配合物|晶胞|晶体结构|均摊法|同分异构体|官能团|有机逆合成|酯化反应|无机化工流程|化工流程)", re.I)),
    ("h_bio", re.compile(r"(?:孟德尔遗传|分离定律|自由组合定律|伴性遗传|伴X|伴 X|伴Y|伴 Y|遗传系谱图|减数分裂|有丝分裂|同源染色体|四分体|细胞学说|脱水缩合|肽键|跨膜运输|质壁分离|酶的专一性|细胞呼吸|有氧呼吸|无氧呼吸|呼吸商|光合作用|光反应|暗反应|卡尔文循环|光补偿点|光饱和点|半保留复制|中心法则|密码子|单倍体育种|多倍体育种|现代生物进化理论|基因频率|哈迪-温伯格|Hardy-Weinberg|内环境稳态|静息电位|动作电位|突触传递|分级调节|负反馈调节|血糖调节|水盐调节|抗利尿激素|体液免疫|细胞免疫|植物激素|生长素|种群数量|标志重捕法|标记重捕法|群落演替|生态系统|传递效率|同化量|发酵工程|稀释涂布平板|血细胞计数板|植物组织培养|动物细胞融合|单克隆抗体|胚胎工程|基因工程|生物技术与工程|(?:选择性必修|选必)[一二三123]?[\s\S]{0,16}?(?:稳态与调节|生物与环境|生物技术与工程)|PCR|限制酶|双酶切|琼脂糖凝胶电泳|凝胶电泳)", re.I)),
    ("h_math", re.compile(r"(?:立体几何|空间向量|圆锥曲线|一元函数的导数|三角恒等变换|常用逻辑用语|解三角形|数学归纳法|复数及其几何意义)", re.I)),
    ("j_chem", re.compile(r"(?:质量守恒定律|化学方程式配平|金属活动性顺序|溶质质量分数|粗盐提纯|复分解反应)", re.I)),
)

_TIER2_CROSS_FIELD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("h_phys", re.compile(r"(?:选择性必修|选必)[\s\S]{0,24}?电磁感应", re.I)),
)

_EXPLICIT_SUBJECT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    *_TIER1_EXPLICIT_SUBJECT_PATTERNS,
    *_TIER2_TOPIC_SUBJECT_PATTERNS,
)

_BG_LOCK = threading.Lock()
_BG_RUNNING_DBS: set[str] = set()
_BACKFILL_CHECKED_SIGS: dict[str, tuple[int, int, int, int]] = {}
_ATLAS_LOOKUP_LOCK = threading.Lock()
_ATLAS_LOOKUP_CACHE: tuple[int, int, Any, dict[str, Any], dict[str, list[Any]]] | None = None


def _db_file_signature(db_path: Path) -> tuple[int, int, int, int] | None:
    """Return `(mtime_ns, size, wal_mtime_ns, wal_size)` for *db_path* (None if missing)."""
    try:
        resolved = Path(db_path).resolve()
        st = resolved.stat()
    except OSError:
        return None
    wal = resolved.parent / f"{resolved.name}-wal"
    try:
        wst = wal.stat()
        return (
            st.st_mtime_ns,
            st.st_size,
            wst.st_mtime_ns if wst.st_size > 0 else 0,
            wst.st_size,
        )
    except OSError:
        return (st.st_mtime_ns, st.st_size, 0, 0)


def should_schedule_taxonomy_backfill(db_path: Path) -> bool:
    """Return True if *db_path* has not yet completed backfill for its current `(path, mtime)`."""
    try:
        key = str(Path(db_path).resolve())
    except OSError:
        return False
    sig = _db_file_signature(db_path)
    if sig is None:
        return False
    with _BG_LOCK:
        if key in _BG_RUNNING_DBS:
            return False
        return _BACKFILL_CHECKED_SIGS.get(key) != sig


def mark_taxonomy_backfill_checked(db_path: Path) -> None:
    """Record that *db_path* has zero pending taxonomy backfill at its current `(path, mtime)`."""
    try:
        key = str(Path(db_path).resolve())
    except OSError:
        return
    sig = _db_file_signature(db_path)
    if sig is None:
        return
    with _BG_LOCK:
        _BACKFILL_CHECKED_SIGS[key] = sig


@dataclass(frozen=True, slots=True)
class PracticeScopeFilter:
    """Structured scope filter shared across overview, queue, diagnosis, history & export."""

    grade_band: str = ""
    subject_id: str = ""
    module_id: str = ""
    kc_id: str = ""
    misconception_code: str = ""
    course_id: str = ""
    material_id: str = ""

    def normalized(self) -> "PracticeScopeFilter":
        def _s(v: Any) -> str:
            raw = v.default if not isinstance(v, (str, bytes, type(None))) and hasattr(v, "default") else v
            return str(raw or "").strip()

        return PracticeScopeFilter(
            grade_band=_s(self.grade_band),
            subject_id=_s(self.subject_id),
            module_id=_s(self.module_id),
            kc_id=_s(self.kc_id),
            misconception_code=_s(self.misconception_code),
            course_id=_s(self.course_id),
            material_id=_s(self.material_id),
        )

    def is_empty(self) -> bool:
        n = self.normalized()
        return not any(
            (
                n.grade_band,
                n.subject_id,
                n.module_id,
                n.kc_id,
                n.misconception_code,
                n.course_id,
                n.material_id,
            )
        )


def _get_atlas_lookup() -> tuple[Any | None, dict[str, Any], dict[str, list[Any]]]:
    """Return `(registry, kc_by_casefold_id, kcs_by_name_zh)` safely (cached)."""
    global _ATLAS_LOOKUP_CACHE
    try:
        from deeptutor.learning.atlas.loader import get_atlas_registry

        reg = get_atlas_registry()
        reg_id = id(reg)
        get_cf = getattr(reg, "get_kc_by_id_cf", None)
        base_cf = get_cf() if callable(get_cf) else None
        ver = int(getattr(reg, "_kcs_version", 0))
        with _ATLAS_LOOKUP_LOCK:
            cached = _ATLAS_LOOKUP_CACHE
            if cached is not None and cached[0] == reg_id and cached[1] == ver:
                return cached[2], cached[3], cached[4]
        kcs = list(base_cf.values()) if base_cf is not None else reg.iter_all_kcs()
        by_id = dict(base_cf) if base_cf is not None else {kc.atlas_kc_id.casefold(): kc for kc in kcs}
        by_name: dict[str, list[Any]] = {}
        for kc in kcs:
            for v1_id in getattr(kc, "legacy_v1_kc_ids", ()) or ():
                clean_v1 = str(v1_id or "").strip().casefold()
                if clean_v1:
                    by_id.setdefault(clean_v1, kc)
            by_name.setdefault(kc.name_zh.strip().casefold(), []).append(kc)
        with _ATLAS_LOOKUP_LOCK:
            _ATLAS_LOOKUP_CACHE = (reg_id, ver, reg, by_id, by_name)
        return reg, by_id, by_name
    except Exception:  # noqa: BLE001
        return None, {}, {}


def _subject_from_misconception_code(code: str) -> str:
    clean = str(code or "").strip().lower()
    if not clean or clean in CROSS_SUBJECT_GENERIC_MISCONCEPTIONS:
        return ""
    for prefix, subj_id in _PREFIX_TO_SUBJECT:
        if clean.startswith(prefix):
            return subj_id
    return ""


def _load_mastery_progress_cached(
    path_id: str,
    cache: dict[str, Any] | None = None,
) -> Any | None:
    pid = str(path_id or "").strip()
    if not pid:
        return None
    if cache is not None and pid in cache:
        return cache[pid]
    prog = None
    try:
        from deeptutor.learning.storage import LearningStore

        lstore = LearningStore()
        if lstore.exists(pid):
            prog = lstore.load(pid)
    except Exception:  # noqa: BLE001
        prog = None
    if cache is not None:
        cache[pid] = prog
    return prog


def _resolve_mastery_path_atlas_info(
    prog: Any,
    kc_raw: str,
    kc_by_id: dict[str, Any],
) -> tuple[str, str, str]:
    """Extract `(atlas_subject_id, module_id, atlas_kc_id)` from a `LearningProgress`."""
    if prog is None:
        return "", "", ""
    atlas_subj = str(getattr(prog, "atlas_subject_id", "") or "").strip()
    target_norm = str(kc_raw or "").strip().casefold()
    matched_mod_id = ""
    matched_atlas_kc_id = ""
    for mod in getattr(prog, "modules", None) or ():
        mod_id = str(getattr(mod, "id", "") or "").strip()
        for kp in getattr(mod, "knowledge_points", None) or ():
            kp_id = str(getattr(kp, "id", "") or "").strip()
            kp_atlas = str(getattr(kp, "atlas_kc_id", "") or "").strip()
            kp_name = str(getattr(kp, "name", "") or "").strip()
            if target_norm and target_norm in {
                kp_id.casefold(),
                kp_atlas.casefold(),
                kp_name.casefold(),
            }:
                matched_mod_id = mod_id
                matched_atlas_kc_id = kp_atlas
                break
        if matched_mod_id or matched_atlas_kc_id:
            break
    if matched_atlas_kc_id and matched_atlas_kc_id.casefold() in kc_by_id:
        akc = kc_by_id[matched_atlas_kc_id.casefold()]
        return akc.subject_id, akc.module_id, akc.atlas_kc_id
    return atlas_subj, matched_mod_id, matched_atlas_kc_id


def resolve_entry_taxonomy_in_conn(
    conn: sqlite3.Connection,
    entry: dict[str, Any],
    *,
    path_cache: dict[str, Any] | None = None,
    atlas_cache: tuple[Any | None, dict[str, Any], dict[str, list[Any]]] | None = None,
    misconception_codes: list[str] | None = None,
    category_ids: list[int] | None = None,
    now: float | None = None,
) -> tuple[str, str, str, str, float]:
    """Deterministically resolve `(grade_band, subject_id, module_id, taxonomy_source, taxonomy_updated_at)` with 0 LLM tokens.

    Implements the strict 5-level short-circuit cascade (`M8-Review §1.4`):
    P1 `atlas_exact` -> P2 `cognition_domain` -> P3 `mastery_path` -> P4 `rule_map` -> P5 `custom_fallback`.
    """
    ts = time.time() if now is None else float(now)
    reg, kc_by_id, kcs_by_name = atlas_cache if atlas_cache is not None else _get_atlas_lookup()

    raw_kp = str(entry.get("knowledge_point_id") or "").strip()
    raw_mp = str(entry.get("mastery_path_id") or "").strip()
    raw_subj = str(entry.get("subject_id") or "").strip()
    raw_mod = str(entry.get("module_id") or "").strip()
    raw_mat = str(entry.get("material_id") or "").strip()
    raw_sec_id = str(entry.get("section_id") or "").strip()
    raw_sec_title = str(entry.get("section_title") or "").strip()
    raw_mat_title = str(entry.get("material_title") or "").strip()
    raw_kc_label = str(entry.get("kc_label") or "").strip()
    entry_id = entry.get("id")

    prog = _load_mastery_progress_cached(raw_mp, path_cache) if raw_mp else None
    mp_atlas_subj, mp_mod_id, mp_atlas_kc = _resolve_mastery_path_atlas_info(prog, raw_kp, kc_by_id)

    # Collect candidate KC identifiers/names for P1 & P2
    tables = {
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('cognitive_kcs', 'kc_aliases', 'kc_registry', 'notebook_entry_categories', 'practice_review_events', 'practice_attempt_artifacts', 'cognitive_evidence_log')"
        ).fetchall()
    }

    cog_row = None
    if raw_kp and "cognitive_kcs" in tables:
        cog_row = conn.execute(
            "SELECT kc_id, canonical_slug, display_name, domain_tag FROM cognitive_kcs WHERE lower(kc_id) = lower(?) LIMIT 1",
            (raw_kp,),
        ).fetchone()
        if cog_row is None and "kc_aliases" in tables:
            alias_row = conn.execute(
                "SELECT kc_id FROM kc_aliases WHERE lower(alias_norm) = lower(?) LIMIT 1",
                (raw_kp,),
            ).fetchone()
            if alias_row:
                cog_row = conn.execute(
                    "SELECT kc_id, canonical_slug, display_name, domain_tag FROM cognitive_kcs WHERE kc_id = ? LIMIT 1",
                    (alias_row[0],),
                ).fetchone()

    # ── P1: atlas_exact ────────────────────────────────────────────────
    candidate_ids = [raw_kp]
    if mp_atlas_kc:
        candidate_ids.append(mp_atlas_kc)
    if cog_row is not None:
        candidate_ids.extend([str(cog_row[0] or ""), str(cog_row[1] or "")])
    for cid in candidate_ids:
        key = cid.strip().casefold()
        if key and key in kc_by_id:
            akc = kc_by_id[key]
            return akc.grade_band, akc.subject_id, akc.module_id, "atlas_exact", ts

    # Check exact unique name_zh match (or disambiguated by mastery_path.atlas_subject_id)
    candidate_names: list[str] = []
    if raw_kc_label:
        candidate_names.append(raw_kc_label)
    if cog_row is not None and cog_row[2]:
        candidate_names.append(str(cog_row[2]))
    if raw_kp:
        candidate_names.append(raw_kp)
    if raw_kp and "kc_registry" in tables:
        kr = conn.execute(
            "SELECT label FROM kc_registry WHERE kc_id = ? LIMIT 1", (raw_kp,)
        ).fetchone()
        if kr and kr[0]:
            candidate_names.append(str(kr[0]))
    for cname in candidate_names:
        hits = kcs_by_name.get(cname.strip().casefold()) or []
        if len(hits) == 1:
            akc = hits[0]
            return akc.grade_band, akc.subject_id, akc.module_id, "atlas_exact", ts
        if len(hits) > 1 and mp_atlas_subj:
            sub_hits = [h for h in hits if h.subject_id == mp_atlas_subj]
            if len(sub_hits) == 1:
                akc = sub_hits[0]
                return akc.grade_band, akc.subject_id, akc.module_id, "atlas_exact", ts

    # ── P2: cognition_domain ───────────────────────────────────────────
    if cog_row is not None:
        domain_tag = str(cog_row[3] or "").strip()
        if domain_tag.startswith("stem_atlas:"):
            subj_id = domain_tag.split(":", 1)[1].strip()
            if subj_id in STEM_SUBJECT_GRADE_BAND:
                slug_key = str(cog_row[1] or cog_row[0] or "").strip().casefold()
                mod_id = kc_by_id[slug_key].module_id if slug_key in kc_by_id else ""
                return STEM_SUBJECT_GRADE_BAND[subj_id], subj_id, mod_id, "cognition_domain", ts

    # ── P3: mastery_path ───────────────────────────────────────────────
    if raw_mp:
        if mp_atlas_subj in STEM_SUBJECT_GRADE_BAND:
            return STEM_SUBJECT_GRADE_BAND[mp_atlas_subj], mp_atlas_subj, mp_mod_id, "mastery_path", ts
        return "custom", f"course:{raw_mp}", mp_mod_id, "mastery_path", ts

    # ── P4: rule_map (9-subject prefix misconception codes + explicit subject keywords) ──
    codes_to_check: list[str] = list(misconception_codes or [])
    if entry.get("misconception_code"):
        codes_to_check.insert(0, str(entry["misconception_code"]).strip())
    if not codes_to_check and entry_id is not None:
        eid = int(entry_id)
        if "practice_review_events" in tables:
            ev_cols = {
                str(r[1])
                for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()
            }
            if "misconception_code" in ev_cols:
                for (mc,) in conn.execute(
                    "SELECT misconception_code FROM practice_review_events WHERE entry_id = ? AND undone_at IS NULL AND misconception_code != '' ORDER BY rowid DESC LIMIT 6",
                    (eid,),
                ).fetchall():
                    codes_to_check.append(str(mc))
            if "artifact_id" in ev_cols and "practice_attempt_artifacts" in tables:
                for (mc,) in conn.execute(
                    """SELECT art.misconception_code
                       FROM practice_review_events e
                       JOIN practice_attempt_artifacts art ON art.artifact_id = e.artifact_id
                       WHERE e.entry_id = ? AND e.undone_at IS NULL AND art.misconception_code != ''
                       ORDER BY e.rowid DESC LIMIT 6""",
                    (eid,),
                ).fetchall():
                    codes_to_check.append(str(mc))
        if "cognitive_evidence_log" in tables:
            for (mc,) in conn.execute(
                "SELECT misconception_code FROM cognitive_evidence_log WHERE entry_id = ? AND voided_at IS NULL AND misconception_code != '' ORDER BY rowid DESC LIMIT 6",
                (eid,),
            ).fetchall():
                codes_to_check.append(str(mc))

    for mc in codes_to_check:
        subj_id = _subject_from_misconception_code(mc)
        if subj_id in STEM_SUBJECT_GRADE_BAND:
            return STEM_SUBJECT_GRADE_BAND[subj_id], subj_id, "", "rule_map", ts

    # Preserve explicit valid STEM subject_id (including non-Atlas v1 subjects like j_chem)
    # before heuristic material/section title keyword scanning so cross-subject titles
    # cannot override an explicit subject_id.
    if raw_subj in STEM_SUBJECT_GRADE_BAND:
        return STEM_SUBJECT_GRADE_BAND[raw_subj], raw_subj, raw_mod, "explicit_subject", ts

    # Conservative explicit subject keyword scan on material/section titles
    title_fields = [p for p in (raw_mat_title, raw_sec_title, raw_kc_label) if p]
    title_probe = "\n".join(title_fields).strip()
    if title_probe:
        best_tier1_subj = ""
        best_tier1_span: tuple[int, int] | None = None
        for subj_id, pat in _TIER1_EXPLICIT_SUBJECT_PATTERNS:
            m = pat.search(title_probe)
            if m is not None:
                span = (m.start(), m.end())
                if best_tier1_span is None or span < best_tier1_span:
                    best_tier1_span = span
                    best_tier1_subj = subj_id
        if best_tier1_subj:
            return STEM_SUBJECT_GRADE_BAND[best_tier1_subj], best_tier1_subj, "", "rule_map", ts
        for field_text in title_fields:
            best_tier2_subj = ""
            best_tier2_span: tuple[int, int] | None = None
            for subj_id, pat in _TIER2_TOPIC_SUBJECT_PATTERNS:
                m = pat.search(field_text)
                if m is not None:
                    span = (m.start(), m.end())
                    if best_tier2_span is None or span < best_tier2_span:
                        best_tier2_span = span
                        best_tier2_subj = subj_id
            if best_tier2_subj:
                return STEM_SUBJECT_GRADE_BAND[best_tier2_subj], best_tier2_subj, "", "rule_map", ts
        for subj_id, pat in _TIER2_CROSS_FIELD_PATTERNS:
            if pat.search(title_probe):
                return STEM_SUBJECT_GRADE_BAND[subj_id], subj_id, "", "rule_map", ts

    # Structured `<stem_subject>.<...>` KC prefixes when P1-P4 fail to find a more specific Atlas KC.
    for cid in (*candidate_ids, raw_kc_label):
        cid_clean = str(cid or "").strip()
        if "." in cid_clean:
            parts = cid_clean.split(".")
            subj_prefix = parts[0].strip().lower()
            if subj_prefix in STEM_SUBJECT_GRADE_BAND:
                inferred_mod = raw_mod
                if not inferred_mod and len(parts) >= 2 and re.fullmatch(r"(?:u\d+|m\d+)", parts[1].strip(), re.I):
                    inferred_mod = f"{subj_prefix}.{parts[1].strip().lower()}"
                return STEM_SUBJECT_GRADE_BAND[subj_prefix], subj_prefix, inferred_mod, "rule_map", ts

    # ── P5: custom_fallback ────────────────────────────────────────────
    if raw_mat:
        return "custom", f"material:{raw_mat}", raw_sec_id, "custom_fallback", ts

    if category_ids is None and entry_id is not None and "notebook_entry_categories" in tables:
        category_ids = [
            int(r[0])
            for r in conn.execute(
                "SELECT category_id FROM notebook_entry_categories WHERE entry_id = ? ORDER BY category_id ASC",
                (int(entry_id),),
            ).fetchall()
        ]
    if category_ids and len(category_ids) == 1:
        return "custom", f"category:{int(category_ids[0])}", "", "custom_fallback", ts

    return "custom", "", "", "custom_fallback", ts


def backfill_review_taxonomy_batch(
    db_path_or_conn: Path | sqlite3.Connection,
    *,
    limit: int = 500,
    now: float | None = None,
) -> dict[str, Any]:
    """Synchronously classify up to `limit` unclassified non-paper entries (0 LLM tokens).

    Never overwrites rows with `taxonomy_source = 'manual'`.
    """
    from .learner_model import exclude_paper_fsrs_entry_sql

    owns_conn = not isinstance(db_path_or_conn, sqlite3.Connection)
    if owns_conn:
        db_path = Path(db_path_or_conn)
        if not db_path.exists():
            return {"updated": 0, "remaining": 0, "pending": False}
        ctx = open_sqlite(db_path, timeout=8)
    else:
        ctx = None

    def _run(conn: sqlite3.Connection) -> dict[str, Any]:
        conn.row_factory = sqlite3.Row
        has_nb = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
        ).fetchone()
        if not has_nb:
            return {"updated": 0, "remaining": 0, "pending": False}
        nb_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
        if "taxonomy_source" not in nb_cols:
            return {"updated": 0, "remaining": 0, "pending": False}

        paper_sql = exclude_paper_fsrs_entry_sql(conn, alias="n")
        batch_cap = max(1, min(int(limit), 2000))
        rows = conn.execute(
            f"""
            SELECT n.id, n.knowledge_point_id, n.mastery_path_id, n.subject_id, n.module_id,
                   n.material_id, n.material_title, n.section_id, n.section_title
            FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE COALESCE(n.taxonomy_source, '') = ''
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_sql}
            ORDER BY n.id ASC
            LIMIT ?
            """,  # nosec B608 - fixed static predicate
            (batch_cap + 1,),
        ).fetchall()

        has_more = len(rows) > batch_cap
        batch = rows[:batch_cap]
        if not batch:
            return {"updated": 0, "remaining": 0, "pending": False}

        eids = [int(r["id"]) for r in batch]
        ph = ",".join("?" for _ in eids)
        cats_by_entry: dict[int, list[int]] = {}
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entry_categories'"
        ).fetchone():
            for cr in conn.execute(
                f"SELECT entry_id, category_id FROM notebook_entry_categories WHERE entry_id IN ({ph}) ORDER BY category_id ASC",
                eids,
            ).fetchall():
                cats_by_entry.setdefault(int(cr[0]), []).append(int(cr[1]))

        mc_by_entry: dict[int, list[str]] = {}
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='practice_review_events'"
        ).fetchone():
            ev_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()}
            if "misconception_code" in ev_cols:
                for mr in conn.execute(
                    f"SELECT entry_id, misconception_code FROM practice_review_events WHERE entry_id IN ({ph}) AND undone_at IS NULL AND misconception_code != '' ORDER BY rowid DESC",
                    eids,
                ).fetchall():
                    mc_by_entry.setdefault(int(mr[0]), []).append(str(mr[1]))

        atlas_cache = _get_atlas_lookup()
        path_cache: dict[str, Any] = {}
        eff_now = time.time() if now is None else float(now)
        updates: list[tuple[str, str, str, str, float, int]] = []
        for row in batch:
            eid = int(row["id"])
            entry_dict = dict(row)
            gb, subj, mod, src, ts = resolve_entry_taxonomy_in_conn(
                conn,
                entry_dict,
                path_cache=path_cache,
                atlas_cache=atlas_cache,
                misconception_codes=mc_by_entry.get(eid, []),
                category_ids=cats_by_entry.get(eid, []),
                now=eff_now,
            )
            updates.append((gb, subj, mod, src, ts, eid))

        if owns_conn:
            conn.execute("BEGIN IMMEDIATE")
        conn.executemany(
            """
            UPDATE notebook_entries
            SET grade_band = ?, subject_id = ?, module_id = ?,
                taxonomy_source = ?, taxonomy_updated_at = ?
            WHERE id = ? AND COALESCE(taxonomy_source, '') != 'manual'
            """,
            updates,
        )
        rem_row = conn.execute(
            f"""
            SELECT COUNT(*) FROM notebook_entries n
            LEFT JOIN sessions s ON s.id = n.session_id
            WHERE COALESCE(n.taxonomy_source, '') = ''
              AND (n.session_id IS NULL OR s.deleted_at IS NULL)
              AND {paper_sql}
            """,  # nosec B608
        ).fetchone()
        remaining = int(rem_row[0]) if rem_row else 0
        if owns_conn:
            conn.commit()
        return {
            "processed": len(updates),
            "updated": len(updates),
            "remaining": remaining,
            "pending": remaining > 0 or has_more,
        }

    if owns_conn:
        with ctx as conn:  # type: ignore[union-attr]
            res = _run(conn)
        if not res.get("pending") and int(res.get("remaining") or 0) == 0:
            mark_taxonomy_backfill_checked(db_path)
        return res
    return _run(db_path_or_conn)  # type: ignore[arg-type]


async def schedule_background_taxonomy_backfill(
    db_path: Path, *, now: float | None = None
) -> None:
    """Run a single non-blocking cursor backfill coroutine per database path."""
    if not should_schedule_taxonomy_backfill(db_path):
        return
    key = str(Path(db_path).resolve())
    with _BG_LOCK:
        if key in _BG_RUNNING_DBS:
            return
        _BG_RUNNING_DBS.add(key)

    async def _worker() -> None:
        try:
            while True:
                res = await asyncio.to_thread(
                    backfill_review_taxonomy_batch, Path(key), limit=500, now=now
                )
                if not res.get("pending") or int(res.get("updated") or 0) == 0:
                    if not res.get("pending") and int(res.get("remaining") or 0) == 0:
                        mark_taxonomy_backfill_checked(Path(key))
                    break
                await asyncio.sleep(0.005)
        except Exception as exc:  # noqa: BLE001
            logger.debug("Background review taxonomy backfill stopped: %s", exc)
        finally:
            with _BG_LOCK:
                _BG_RUNNING_DBS.discard(key)

    try:
        asyncio.create_task(_worker())
    except RuntimeError:
        with _BG_LOCK:
            _BG_RUNNING_DBS.discard(key)


def build_taxonomy_scope_sql(
    conn: sqlite3.Connection,
    scope_filter: PracticeScopeFilter | None,
    *,
    alias: str = "n",
    leading_and: bool = True,
) -> tuple[str, list[Any]]:
    """Build parameterized SQL filter clauses for `PracticeScopeFilter`."""
    if scope_filter is None:
        return "", []
    f = scope_filter.normalized()
    if f.is_empty():
        return "", []

    nb_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(notebook_entries)").fetchall()}
    tables = {
        str(r[0])
        for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name IN ('kc_aliases', 'kc_objective_links', 'practice_review_events', 'practice_attempt_artifacts', 'cognitive_evidence_log')"
        ).fetchall()
    }
    clauses: list[str] = []
    params: list[Any] = []

    if f.grade_band and "grade_band" in nb_cols:
        clauses.append(f"{alias}.grade_band = ?")
        params.append(f.grade_band)

    if f.subject_id and "subject_id" in nb_cols:
        clauses.append(f"{alias}.subject_id = ?")
        params.append(f.subject_id)

    if f.module_id and "module_id" in nb_cols:
        clauses.append(f"{alias}.module_id = ?")
        params.append(f.module_id)

    if f.material_id and "material_id" in nb_cols:
        clauses.append(f"{alias}.material_id = ?")
        params.append(f.material_id)

    if f.course_id:
        raw_cid = f.course_id
        clean_cid = raw_cid[7:] if raw_cid.startswith("course:") else raw_cid
        if "mastery_path_id" in nb_cols and "subject_id" in nb_cols:
            clauses.append(f"({alias}.mastery_path_id = ? OR {alias}.subject_id = ?)")
            params.extend([clean_cid, f"course:{clean_cid}"])
        elif "mastery_path_id" in nb_cols:
            clauses.append(f"{alias}.mastery_path_id = ?")
            params.append(clean_cid)

    if f.kc_id and "knowledge_point_id" in nb_cols:
        kc_parts = [f"lower({alias}.knowledge_point_id) = lower(?)"]
        kc_params: list[Any] = [f.kc_id]
        if "kc_aliases" in tables:
            kc_parts.append(
                f"{alias}.knowledge_point_id IN (SELECT kc_id FROM kc_aliases WHERE lower(alias_norm) = lower(?))"
            )
            kc_params.append(f.kc_id)
        if "kc_objective_links" in tables:
            kc_parts.append(
                f"{alias}.knowledge_point_id IN (SELECT kc_id FROM kc_objective_links WHERE lower(objective_id) = lower(?))"
            )
            kc_params.append(f.kc_id)
        clauses.append("(" + " OR ".join(kc_parts) + ")")
        params.extend(kc_params)

    if f.misconception_code:
        mc_parts: list[str] = []
        mc_params: list[Any] = []
        if "practice_review_events" in tables:
            ev_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(practice_review_events)").fetchall()}
            art_join = (
                "LEFT JOIN practice_attempt_artifacts art_mc ON art_mc.artifact_id = e_mc.artifact_id AND e_mc.artifact_id != ''"
                if ("artifact_id" in ev_cols and "practice_attempt_artifacts" in tables)
                else ""
            )
            conds = ["json_extract(e_mc.outcome_json, '$.misconception_code') = ?"]
            sub_p: list[Any] = [f.misconception_code]
            if "misconception_code" in ev_cols:
                conds.append("e_mc.misconception_code = ?")
                sub_p.append(f.misconception_code)
            if art_join:
                conds.append("art_mc.misconception_code = ?")
                sub_p.append(f.misconception_code)
            mc_parts.append(
                f"EXISTS (SELECT 1 FROM practice_review_events e_mc {art_join} "
                f"WHERE e_mc.entry_id = {alias}.id AND e_mc.undone_at IS NULL AND ({' OR '.join(conds)}))"
            )
            mc_params.extend(sub_p)
        if "cognitive_evidence_log" in tables:
            mc_parts.append(
                f"EXISTS (SELECT 1 FROM cognitive_evidence_log cel_mc "
                f"WHERE cel_mc.entry_id = {alias}.id AND cel_mc.voided_at IS NULL AND cel_mc.misconception_code = ?)"
            )
            mc_params.append(f.misconception_code)
        if mc_parts:
            clauses.append("(" + " OR ".join(mc_parts) + ")")
            params.extend(mc_params)
        else:
            clauses.append("0")

    if not clauses:
        return "", []
    joined = " AND ".join(clauses)
    return (f" AND {joined}" if leading_and else joined), params

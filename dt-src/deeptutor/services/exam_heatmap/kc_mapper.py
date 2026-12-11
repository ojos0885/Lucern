"""Two-stage KC mapper: Stage 1 (0-LLM BM25 + math symbol dict) + Stage 2 (optional constrained LLM)."""

from __future__ import annotations

from dataclasses import dataclass
import math
import re
import threading
from typing import Any, Callable

from pydantic import BaseModel, ConfigDict, Field

from .models import ConfidenceTier, MappingSource, confidence_tier_from_score

# Math symbol / LaTeX / STEM keyword expansions for zero-LLM recall boost
_MATH_SYMBOL_LEXICON: dict[str, tuple[str, ...]] = {
    r"\lim": ("极限", "无穷小", "未定式"),
    "lim": ("极限", "无穷小", "未定式"),
    r"\int": ("积分", "定积分", "不定积分", "原函数"),
    r"\iint": ("二重积分", "极坐标", "累次积分"),
    r"\iiint": ("三重积分", "柱面坐标", "球面坐标"),
    r"\oint": ("曲线积分", "曲面积分", "格林公式", "斯托克斯"),
    r"\sum": ("级数", "无穷级数", "幂级数", "收敛"),
    r"\det": ("行列式", "矩阵"),
    r"\partial": ("偏导数", "多元函数", "全微分"),
    "cov": ("协方差", "相关系数", "二维随机变量"),
    r"\mathrm{cov}": ("协方差", "相关系数"),
    r"\chi^2": ("卡方分布", "抽样分布", "拟合优度"),
    "chi^2": ("卡方分布", "抽样分布"),
    "taylor": ("泰勒", "麦克劳林", "展开"),
    "泰勒": ("泰勒", "展开", "未定式"),
    "洛必达": ("洛必达", "未定式"),
    "罗尔": ("罗尔", "中值定理", "辅助函数"),
    "拉格朗日": ("拉格朗日", "中值定理"),
    "微分方程": ("微分方程", "通解", "特解", "特征方程"),
    "特征值": ("特征值", "特征向量", "相似", "对角化"),
    "特征向量": ("特征值", "特征向量", "正交"),
    "幂级数": ("幂级数", "收敛域", "收敛半径", "和函数"),
    "二重积分": ("二重积分", "极坐标", "交换积分次序"),
    "极大似然": ("极大似然", "点估计", "似然函数"),
    "置信区间": ("置信区间", "枢轴量", "区间估计"),
    "假设检验": ("假设检验", "拒绝域", "显著性水平"),
    "正态分布": ("正态分布", "标准化", "期望", "方差"),
    "矩阵": ("矩阵", "逆矩阵", "秩", "伴随矩阵"),
    "线性方程组": ("线性方程组", "基础解系", "齐次", "非齐次"),
    "二次型": ("二次型", "正定", "惯性指数", "正交变换"),
    "等价无穷小": ("等价无穷小", "极限"),
    "渐近线": ("渐近线", "极限"),
    "极值": ("极值", "拐点", "驻点", "单调性"),
    "拐点": ("拐点", "凹凸性", "二阶导数"),
    "无穷小": ("无穷小", "阶", "极限"),
    "傅里叶": ("傅里叶级数", "狄利克雷"),
}

_LATEX_CMD_RE = re.compile(r"\\[A-Za-z]+(?:\{[A-Za-z0-9_]+\})?")
_EN_WORD_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,32}")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")


class LlmKcDisambigOutput(BaseModel):
    """Constrained Stage-2 LLM disambiguation output.

    Physically excludes `points`, `exam_year`, and `freq` to uphold the zero-fake-frequency rule.
    """

    model_config = ConfigDict(extra="forbid")

    selected_kc_id: str = Field(min_length=1, max_length=160)
    secondary_kc_id: str | None = Field(default=None, max_length=160)
    rationale_zh: str = Field(default="", max_length=300)


@dataclass(frozen=True, slots=True)
class KcIndexDoc:
    kc_id: str
    name_zh: str
    subject_id: str
    unit_id: str
    terms: dict[str, int]
    length: int


def tokenize_math_text(text: str) -> list[str]:
    """Extract normalized tokens + CJK bigrams + expanded math symbols."""
    raw = str(text or "")
    low = raw.lower()
    tokens: list[str] = []

    for sym, expansions in _MATH_SYMBOL_LEXICON.items():
        if sym.lower() in low:
            tokens.append(sym.lower())
            for exp in expansions:
                tokens.append(exp)
                for i in range(len(exp) - 1):
                    tokens.append(exp[i : i + 2])

    for cmd in _LATEX_CMD_RE.findall(low):
        tokens.append(cmd)

    for word in _EN_WORD_RE.findall(low):
        tokens.append(word)

    for run in _CJK_RUN_RE.findall(raw):
        if len(run) >= 2:
            for i in range(len(run) - 1):
                tokens.append(run[i : i + 2])
            if len(run) <= 8:
                tokens.append(run)
        else:
            tokens.append(run)

    return tokens


class Bm25KcIndex:
    """In-memory BM25 inverted index over Atlas Sub-KCs or custom LearningPath KPs."""

    def __init__(self, docs: list[KcIndexDoc], *, k1: float = 1.5, b: float = 0.75) -> None:
        self.docs = docs
        self.k1 = k1
        self.b = b
        self.n_docs = len(docs)
        self.avg_dl = (sum(d.length for d in docs) / self.n_docs) if self.n_docs else 1.0
        self.df: dict[str, int] = {}
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for idx, doc in enumerate(docs):
            for term, tf in doc.terms.items():
                self.df[term] = self.df.get(term, 0) + 1
                self.postings.setdefault(term, []).append((idx, tf))

    def search_top_k(self, query_text: str, *, top_k: int = 8) -> tuple[list[dict[str, Any]], float]:
        if not self.docs:
            return [], 0.0
        q_tokens = tokenize_math_text(query_text)
        if not q_tokens:
            return [], 0.0
        q_unique = list(dict.fromkeys(q_tokens))
        scores: dict[int, float] = {}
        max_possible_idf = 0.0
        for term in q_unique:
            df = self.df.get(term, 0)
            if df <= 0:
                continue
            idf = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))
            max_possible_idf += idf
            for doc_idx, tf in self.postings.get(term, ()):
                dl = self.docs[doc_idx].length
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(1.0, self.avg_dl)))
                bm25 = idf * ((tf * (self.k1 + 1.0)) / max(1e-6, denom))
                scores[doc_idx] = scores.get(doc_idx, 0.0) + bm25

        if not scores:
            return [], 0.0

        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], self.docs[kv[0]].kc_id))[:top_k]
        top_raw = ranked[0][1]
        second_raw = ranked[1][1] if len(ranked) > 1 else 0.0
        # Calibrate deterministic score s_det into [0, 1] from absolute coverage + margin
        coverage = min(1.0, top_raw / max(2.5, 0.45 * max_possible_idf * (self.k1 + 1.0)))
        margin = (top_raw - second_raw) / max(1e-6, top_raw) if len(ranked) > 1 else 0.5
        s_det = max(0.0, min(0.99, 0.75 * coverage + 0.25 * min(1.0, margin * 1.4)))

        candidates: list[dict[str, Any]] = []
        for idx, raw_sc in ranked:
            doc = self.docs[idx]
            rel_score = s_det * (raw_sc / max(1e-6, top_raw))
            candidates.append(
                {
                    "kc_id": doc.kc_id,
                    "name_zh": doc.name_zh,
                    "score": round(max(0.0, min(1.0, rel_score)), 4),
                }
            )
        return candidates, round(s_det, 4)


_INDEX_LOCK = threading.RLock()
_SUBJECT_INDEX_CACHE: dict[str, Bm25KcIndex] = {}


def _build_doc(kc_id: str, name_zh: str, subject_id: str, unit_id: str, extra_text: str = "") -> KcIndexDoc:
    combined = f"{name_zh} {extra_text}".strip()
    toks = tokenize_math_text(combined)
    # Give exact name tokens extra weight
    name_toks = tokenize_math_text(name_zh)
    all_toks = [*toks, *name_toks]
    tf: dict[str, int] = {}
    for t in all_toks:
        tf[t] = tf.get(t, 0) + 1
    return KcIndexDoc(
        kc_id=kc_id,
        name_zh=name_zh,
        subject_id=subject_id,
        unit_id=unit_id,
        terms=tf,
        length=max(1, len(all_toks)),
    )


def get_atlas_bm25_index(scope_id: str | None = None) -> Bm25KcIndex:
    key = str(scope_id or "__all__").strip() or "__all__"
    with _INDEX_LOCK:
        cached = _SUBJECT_INDEX_CACHE.get(key)
        if cached is not None:
            return cached

    from deeptutor.learning.atlas.loader import get_atlas_registry

    reg = get_atlas_registry()
    if key != "__all__" and reg.get_subject_or_none(key) is not None:
        kcs = reg.iter_subject_kcs(key)
    else:
        kcs = reg.iter_all_kcs()

    docs: list[KcIndexDoc] = []
    for kc in kcs:
        extra = " ".join(
            str(m) for m in (getattr(kc, "misconception_codes", ()) or ())
        )
        docs.append(
            _build_doc(
                kc.atlas_kc_id,
                kc.name_zh,
                kc.subject_id,
                getattr(kc, "unit_id", "") or kc.module_id,
                extra,
            )
        )

    idx = Bm25KcIndex(docs)
    with _INDEX_LOCK:
        _SUBJECT_INDEX_CACHE[key] = idx
    return idx


def build_custom_path_bm25_index(path_id: str) -> Bm25KcIndex:
    from deeptutor.learning.storage import LearningStore

    store = LearningStore()
    progress = store.load(path_id)
    if progress is None:
        return Bm25KcIndex([])
    docs: list[KcIndexDoc] = []
    for mod in progress.modules:
        for kp in mod.knowledge_points:
            kid = kp.atlas_kc_id or kp.id
            docs.append(_build_doc(kid, kp.name, kp.subject_id or progress.atlas_subject_id or "", mod.id, mod.name))
    return Bm25KcIndex(docs)


def _default_llm_disambig(
    question_text: str,
    candidates: list[dict[str, Any]],
) -> LlmKcDisambigOutput | None:
    """Optional Stage-2 structured LLM call restricted to Top-8 candidates."""
    try:
        from deeptutor.services.llm.config import get_llm_config

        cfg = get_llm_config()
        if not getattr(cfg, "model", None) or not getattr(cfg, "api_key", None):
            return None
    except Exception:
        return None

    try:
        import asyncio
        from deeptutor.services.llm import factory
        from deeptutor.services.llm.structured_output import generate_structured_json

        cand_lines = "\n".join(
            f"- {c['kc_id']}: {c['name_zh']}" for c in candidates[:8]
        )
        prompt = (
            "Select the best matching knowledge component ID from the Top-8 candidates below.\n"
            f"Question excerpt:\n{question_text[:600]}\n\nCandidates:\n{cand_lines}\n"
            "Return JSON matching the schema with selected_kc_id from the candidate list."
        )

        async def _call():
            return await generate_structured_json(
                factory.complete,
                prompt=prompt,
                system_prompt="You are a STEM curriculum classifier. Pick only from the given candidates.",
                schema=LlmKcDisambigOutput,
                purpose="exam_heatmap_kc_disambig",
                max_tokens=220,
            )

        res = asyncio.run(_call())
        if res.ok and isinstance(res.data, dict):
            return LlmKcDisambigOutput.model_validate(res.data)
    except Exception:
        return None
    return None


def map_question_to_kc(
    question_text: str,
    *,
    scope_kind: str = "atlas_subject",
    scope_id: str = "u_calc",
    allow_llm_disambig: bool = True,
    llm_caller: Callable[[str, list[dict[str, Any]]], LlmKcDisambigOutput | dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Map question text to Top-8 KCs via Stage 1 BM25 and optional Stage 2 LLM disambiguation."""
    if scope_kind == "custom_path":
        index = build_custom_path_bm25_index(scope_id)
    else:
        index = get_atlas_bm25_index(scope_id)

    candidates, s_det = index.search_top_k(question_text, top_k=8)
    if not candidates:
        return {
            "mapped_kc_id": None,
            "secondary_kc_ids": [],
            "mapping_confidence": 0.0,
            "confidence_tier": "low",
            "mapping_source": "deterministic_bm25",
            "top_candidates": [],
        }

    mapped_kc_id = candidates[0]["kc_id"]
    secondary_kc_ids: list[str] = []
    conf = s_det
    source: MappingSource = "deterministic_bm25"

    if allow_llm_disambig and 0.40 <= s_det < 0.85:
        allowed_ids = {c["kc_id"] for c in candidates[:8]}
        caller = llm_caller or _default_llm_disambig
        raw_out = None
        try:
            raw_out = caller(question_text, candidates[:8])
        except Exception:
            raw_out = None
        validated: LlmKcDisambigOutput | None = None
        if isinstance(raw_out, LlmKcDisambigOutput):
            validated = raw_out
        elif isinstance(raw_out, dict):
            try:
                validated = LlmKcDisambigOutput.model_validate(raw_out)
            except Exception:
                validated = None
        if validated is not None and validated.selected_kc_id in allowed_ids:
            mapped_kc_id = validated.selected_kc_id
            if (
                validated.secondary_kc_id
                and validated.secondary_kc_id in allowed_ids
                and validated.secondary_kc_id != mapped_kc_id
            ):
                secondary_kc_ids = [validated.secondary_kc_id]
            conf = max(s_det, 0.82) if s_det >= 0.55 else max(s_det, 0.68)
            source = "llm_top8_disambig"

    tier: ConfidenceTier = confidence_tier_from_score(conf)
    return {
        "mapped_kc_id": mapped_kc_id,
        "secondary_kc_ids": secondary_kc_ids,
        "mapping_confidence": round(max(0.0, min(1.0, conf)), 4),
        "confidence_tier": tier,
        "mapping_source": source,
        "top_candidates": candidates,
    }

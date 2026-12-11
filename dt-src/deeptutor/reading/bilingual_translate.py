"""Formula-safe viewport-lazy bilingual page translation with SQLite cache."""

from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import closing
import hashlib
import html as html_lib
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import TYPE_CHECKING, Any, Literal

from deeptutor.reading.models import ReadingError
from deeptutor.services.path_service import get_path_service
from deeptutor.services.storage.sqlite_conn import connect_sqlite
from deeptutor.services.storage.store_registry import SQLiteStoreRegistry

if TYPE_CHECKING:
    from deeptutor.reading.store import ReadingStore

logger = logging.getLogger(__name__)

BILINGUAL_CACHE_DB = "paper_bilingual_cache.sqlite3"
_MAX_TRANSLATE_PARAGRAPHS = 18
_MAX_SINGLE_RETRY = 3

_MATH_PROTECT_RE = re.compile(
    r"(\\begin\{(?:equation|align|gather|multline|eqnarray)\*?\}[\s\S]*?\\end\{(?:equation|align|gather|multline|eqnarray)\*?\}|"
    r"\$\$[\s\S]*?\$\$|"
    r"\\\[[\s\S]*?\\\]|"
    r"\\\([\s\S]*?\\\)|"
    r"(?<!\\)\$(?!\$)[^\$\n]{1,180}(?<!\\)\$)"
)
_ISOLATED_CURRENCY_DOLLAR_RE = re.compile(
    r"(?<!\\)\$(?=\d[\d,]*(?:\.\d+)?(?=(?:$|[\s,;!?)\]\"'”’\u4e00-\u9fff]|\.(?=\s|$)))(?!\s*[=+\-*/^_{}\\]))"
)
_MATH_TOKEN_CAPTURE_RE = re.compile(r"(?:\[\[|【【)\s*MATH[_\s]*(\d+)\s*(?:\]\]|】】)", re.I)

_BILINGUAL_STEM_GLOSSARY_ZH = (
    "十科标准译名参考："
    "数学(discriminant 判别式, quadratic 二次, eigenvalue 特征值, determinant 行列式, "
    "gradient 梯度, divergence 散度, curl 旋度, integral 积分, convergence 收敛, "
    "conditional probability 条件概率, variance 方差, hypothesis test 假设检验)；"
    "物理(momentum 动量, torque 力矩, kinetic energy 动能, flux 通量, refraction 折射)；"
    "化学(stoichiometry 化学计量, redox 氧化还原, enthalpy 焓, equilibrium 化学平衡, stereochemistry 立体化学)；"
    "生物(glycolysis 糖酵解, oxidative phosphorylation 氧化磷酸化, transcription 转录, meiosis 减数分裂)。"
)

_BILINGUAL_STEM_GLOSSARY_EN = (
    "10-Subject STEM Terminology Reference: "
    "Math (判别式=discriminant, 特征值=eigenvalue, 行列式=determinant, 梯度=gradient, "
    "散度=divergence, 旋度=curl, 收敛=convergence, 方差=variance, 假设检验=hypothesis test); "
    "Physics (动量=momentum, 力矩=torque, 通量=flux, 折射=refraction); "
    "Chemistry (化学计量=stoichiometry, 氧化还原=redox, 焓=enthalpy, 立体化学=stereochemistry); "
    "Biology (糖酵解=glycolysis, 氧化磷酸化=oxidative phosphorylation, 转录=transcription, 减数分裂=meiosis)."
)


def _bilingual_legacy_db_path() -> Path:
    ps = get_path_service()
    ws_getter = getattr(ps, "get_workspace_dir", None)
    base = Path(ws_getter()) if callable(ws_getter) else Path(ps.get_settings_dir())
    return base / BILINGUAL_CACHE_DB


class _BilingualPageCache:
    """Minimal self-contained SQLite cache for page bilingual translations."""

    def __init__(self, db_path: Path | None = None) -> None:
        legacy = None if db_path is not None else _bilingual_legacy_db_path()
        root = Path(db_path).parent if db_path is not None else legacy.parent / "reading"
        self.db_path = Path(db_path) if db_path is not None else root / "ai_artifact_cache.sqlite3"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        SQLiteStoreRegistry.initialize(
            self.db_path,
            "bilingual_page_cache",
            1,
            self._init_schema,
            legacy=legacy,
            tables=("page_bilingual_cache",),
        )

    def _connect(self) -> sqlite3.Connection:
        return connect_sqlite(self.db_path, timeout=15.0, row_factory=sqlite3.Row)

    def _init_schema(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS page_bilingual_cache (
                    material_id TEXT NOT NULL,
                    locator INTEGER NOT NULL,
                    page_hash TEXT NOT NULL,
                    target_lang TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (material_id, locator, page_hash, target_lang)
                );
                """
            )

    def get_bilingual(
        self, material_id: str, locator: int, page_hash: str, target_lang: str
    ) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                """SELECT payload_json FROM page_bilingual_cache
                   WHERE material_id=? AND locator=? AND page_hash=? AND target_lang=?""",
                (material_id, int(locator), page_hash, target_lang),
            ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(str(row["payload_json"]))
            return data if isinstance(data, dict) else None
        except ValueError:
            return None

    def get_bilingual_any(
        self, material_id: str, locator: int, target_lang: str
    ) -> dict[str, Any] | None:
        """<1ms 0-token cache lookup by (material_id, locator, target_lang) for instant page-turn hydration."""
        with closing(self._connect()) as conn:
            row = conn.execute(
                """SELECT payload_json FROM page_bilingual_cache
                   WHERE material_id=? AND locator=? AND target_lang=?
                   ORDER BY created_at DESC LIMIT 1""",
                (material_id, int(locator), target_lang),
            ).fetchone()
        if row is None:
            return None
        try:
            data = json.loads(str(row["payload_json"]))
            return data if isinstance(data, dict) else None
        except ValueError:
            return None

    def put_bilingual(
        self,
        material_id: str,
        locator: int,
        page_hash: str,
        target_lang: str,
        payload: dict[str, Any],
    ) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """INSERT OR REPLACE INTO page_bilingual_cache
                   (material_id, locator, page_hash, target_lang, payload_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    material_id,
                    int(locator),
                    page_hash,
                    target_lang,
                    json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
                    time.time(),
                ),
            )


def preescape_isolated_currency_dollars(text: str) -> str:
    """Escape isolated currency `$` (e.g. `$45`, `$12.50`) before `protect_math_spans`."""
    return _ISOLATED_CURRENCY_DOLLAR_RE.sub(r"\\$", text or "")


def _math_token_multiset(text: str) -> Counter[int]:
    return Counter(int(idx) for idx in _MATH_TOKEN_CAPTURE_RE.findall(text or ""))


def protect_math_spans(text: str) -> tuple[str, list[str]]:
    """Replace display & inline math spans with immutable ``[[MATH_k]]`` tokens."""
    spans: list[str] = []

    def _repl(match: re.Match[str]) -> str:
        idx = len(spans)
        spans.append(match.group(0))
        return f"[[MATH_{idx}]]"

    protected = _MATH_PROTECT_RE.sub(_repl, text or "")
    return protected, spans


def restore_math_spans(text: str, spans: list[str]) -> str:
    """Restore ``[[MATH_k]]`` placeholders back to exact verbatim LaTeX formulas."""
    restored, _ = restore_math_spans_checked(text, spans)
    return restored


def restore_math_spans_checked(text: str, spans: list[str]) -> tuple[str, list[int]]:
    """Restore every math placeholder and recover any formula dropped by a weak LLM."""
    out = text or ""
    dropped: list[int] = []
    for idx, original in enumerate(spans):
        token_re = re.compile(rf"(?:\[\[|【【)\s*MATH[_\s]*{idx}\s*(?:\]\]|】】)", re.I)
        if token_re.search(out):
            out = token_re.sub(lambda _m, val=original: val, out)
        else:
            dropped.append(idx)
            out = f"{out.rstrip()} {original}".strip()
    return out, dropped


_PAGE_NUM_FURNITURE_RE = re.compile(r"^\d{1,4}$")


def _is_pdf_block_furniture(b: Any, pw: float, ph: float) -> bool:
    txt = str(b[4] or "").strip()
    if (b[3] < ph * 0.06 or b[1] > ph * 0.94) and len(txt) < 90:
        return True
    x_center = 0.5 * (float(b[0]) + float(b[2])) / max(1.0, pw)
    if _PAGE_NUM_FURNITURE_RE.fullmatch(txt) and 0.35 <= x_center <= 0.65:
        if float(b[1]) >= ph * 0.91 or float(b[3]) <= ph * 0.08:
            return True
    return False


def _parse_id_keyed_translations(
    raw_translations: Any, batch_len: int, *, error_context: str = "Bilingual translation"
) -> dict[int, str]:
    if isinstance(raw_translations, dict):
        mapped: dict[int, str] = {}
        for k, v in raw_translations.items():
            try:
                idx = int(str(k).strip())
            except (TypeError, ValueError):
                continue
            if 0 <= idx < batch_len and v is not None:
                mapped[idx] = str(v)
        return mapped
    if isinstance(raw_translations, list):
        if len(raw_translations) == batch_len:
            return {
                idx: ("" if val is None else str(val))
                for idx, val in enumerate(raw_translations)
            }
        return {}
    raise ReadingError(f"{error_context} model returned invalid JSON.")


def _extract_single_retry_translation(retry_parsed: Any) -> str:
    if not isinstance(retry_parsed, dict):
        return ""
    raw_tr = retry_parsed.get("translations")
    if isinstance(raw_tr, dict):
        if "0" in raw_tr and raw_tr["0"] is not None:
            return str(raw_tr["0"]).strip()
        if 0 in raw_tr and raw_tr[0] is not None:
            return str(raw_tr[0]).strip()
        for val in raw_tr.values():
            if val is not None and str(val).strip():
                return str(val).strip()
        return ""
    if isinstance(raw_tr, list) and len(raw_tr) == 1 and raw_tr[0] is not None:
        return str(raw_tr[0]).strip()
    return ""


def _extract_reading_order_paragraphs(
    store: ReadingStore, material_id: str, locator: int
) -> list[str]:
    """Extract clean reading-order paragraphs (two-column safe on PDFs via PdfBackend)."""
    from deeptutor.utils.document_extractor import safe_pdf_blocks

    manifest = store.manifest(material_id)
    if manifest.render_mode == "pdf":
        pdf_path = store.raw_path(material_id)
        if pdf_path is not None and pdf_path.is_file():
            try:
                from deeptutor.services.pdf_backend import open_pdf

                with open_pdf(pdf_path) as doc:
                    if 1 <= locator <= len(doc):
                        page = doc[locator - 1]
                        pw = max(1.0, float(page.rect.width))
                        ph = max(1.0, float(page.rect.height))
                        blocks = safe_pdf_blocks(page)
                        # Drop running headers/footers/page numbers so they never waste tokens
                        text_blocks = [
                            b
                            for b in blocks
                            if len(b) >= 7
                            and int(b[6]) == 0
                            and str(b[4] or "").strip()
                            and not _is_pdf_block_furniture(b, pw, ph)
                        ]
                        # Strict true-two-column detection & partition with seen_indices dedup
                        mid_x = pw * 0.50
                        cross_mid = [b for b in text_blocks if b[0] < mid_x and b[2] > mid_x]
                        left_multi = [
                            b
                            for b in text_blocks
                            if b[2] <= mid_x and "\n" in str(b[4] or "").strip()
                        ]
                        right_multi = [
                            b
                            for b in text_blocks
                            if b[0] >= mid_x and "\n" in str(b[4] or "").strip()
                        ]
                        use_two_col = False
                        if (
                            text_blocks
                            and (len(cross_mid) / len(text_blocks)) < 0.35
                            and len(left_multi) >= 3
                            and len(right_multi) >= 3
                        ):
                            ly0 = min(b[1] for b in left_multi)
                            ly1 = max(b[3] for b in left_multi)
                            ry0 = min(b[1] for b in right_multi)
                            ry1 = max(b[3] for b in right_multi)
                            use_two_col = min(ly1, ry1) > max(ly0, ry0)

                        if use_two_col:
                            min_col_y = min(b[1] for b in (left_multi + right_multi))
                            seen_indices: set[int] = set()
                            top_spans: list[tuple[int, Any]] = []
                            left_col: list[tuple[int, Any]] = []
                            right_col: list[tuple[int, Any]] = []
                            bottom_spans: list[tuple[int, Any]] = []

                            for idx, b in enumerate(text_blocks):
                                if b[0] < mid_x and b[2] > mid_x:
                                    if b[3] <= min_col_y + 24:
                                        top_spans.append((idx, b))
                                    else:
                                        bottom_spans.append((idx, b))
                                elif b[2] <= mid_x:
                                    left_col.append((idx, b))
                                else:
                                    right_col.append((idx, b))

                            ordered: list[Any] = []
                            for bucket in (top_spans, left_col, right_col, bottom_spans):
                                bucket.sort(key=lambda item: (item[1][1], item[1][0]))
                                for idx, b in bucket:
                                    if idx not in seen_indices:
                                        seen_indices.add(idx)
                                        ordered.append(b)
                        else:
                            ordered = sorted(text_blocks, key=lambda b: (b[1], b[0]))
                        paras: list[str] = []
                        for b in ordered:
                            cleaned = re.sub(r"-\n(\w)", r"\1", str(b[4]).strip())
                            cleaned = re.sub(r"\s*\n\s*", " ", cleaned).strip()
                            if len(cleaned) >= 12:
                                paras.append(cleaned)
                        if paras:
                            return paras[:_MAX_TRANSLATE_PARAGRAPHS]
            except Exception as exc:  # noqa: BLE001
                logger.debug("PdfBackend column paragraph extraction fell back to unit text: %s", exc)

    raw_text = store.unit_text(material_id, locator)
    chunks = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", raw_text or "")]
    return [c for c in chunks if len(c) >= 10][:_MAX_TRANSLATE_PARAGRAPHS]


def parse_arxiv_latexml_paragraphs(raw_html: str) -> list[str]:
    """Parse arXiv LaTeXML HTML5 `<p class="ltx_p">` + `<math alttext="...">` into lossless LaTeX paragraphs."""
    if not raw_html or "ltx_p" not in raw_html:
        return []

    def _replace_math(match: re.Match[str]) -> str:
        attrs = match.group(1) or ""
        alt_m = re.search(r'\balttext\s*=\s*"([^"]+)"', attrs) or re.search(
            r"\balttext\s*=\s*'([^']+)'", attrs
        )
        if not alt_m:
            return " "
        latex = html_lib.unescape(alt_m.group(1)).strip()
        if not latex:
            return " "
        is_block = bool(re.search(r'\bdisplay\s*=\s*["\']block["\']', attrs, re.I))
        return f" $${latex}$$ " if is_block else f" ${latex}$ "

    p_blocks = re.findall(
        r'<p\b[^>]*class="[^"]*\bltx_p\b[^"]*"[^>]*>([\s\S]*?)</p>', raw_html, re.I
    )
    out: list[str] = []
    for inner in p_blocks[:220]:
        with_latex = re.sub(
            r"<math\b([^>]*)>[\s\S]*?</math>", _replace_math, inner, flags=re.I
        )
        plain = re.sub(r"<[^>]+>", " ", with_latex)
        plain = html_lib.unescape(plain)
        plain = re.sub(r"\s+", " ", plain).strip()
        if len(plain) >= 24:
            out.append(plain[:2400])
    return out


def _upgrade_paragraphs_with_arxiv_html(
    pdf_paras: list[str], html_paras: list[str]
) -> tuple[list[str], int]:
    """Align PDF page paragraphs to arXiv HTML5 LaTeXML paragraphs to restore pristine LaTeX math."""
    if not pdf_paras or not html_paras:
        return pdf_paras, 0
    stop = {"the", "and", "for", "with", "that", "this", "from", "are", "was", "have", "which"}

    def _sig(s: str) -> set[str]:
        return {w for w in re.findall(r"[a-z]{4,}", s.casefold()) if w not in stop}

    html_sigs = [(hp, _sig(hp)) for hp in html_paras]
    upgraded: list[str] = []
    replaced_count = 0
    for pp in pdf_paras:
        ps = _sig(pp)
        if len(ps) < 4:
            upgraded.append(pp)
            continue
        best_hp = ""
        best_score = 0.0
        for hp, hs in html_sigs:
            if not hs:
                continue
            inter = len(ps & hs)
            score = inter / max(1, min(len(ps), len(hs)))
            if score > best_score:
                best_score = score
                best_hp = hp
        if best_hp and best_score >= 0.62 and "$" in best_hp:
            upgraded.append(best_hp)
            replaced_count += 1
        else:
            upgraded.append(pp)
    return upgraded, replaced_count


async def translate_reading_page_bilingual(
    store: ReadingStore,
    material_id: str,
    locator: int,
    *,
    target_lang: Literal["zh", "en"] = "zh",
    selection_text: str = "",
    force: bool = False,
    cache_only: bool = False,
    cache: Any | None = None,
    graph_cache: Any | None = None,
    llm_complete=None,
) -> dict[str, Any]:
    """Viewport-lazy formula-safe bilingual translation with SQLite permanent cache."""
    del graph_cache  # Preserved in signature for backward compatibility.
    await asyncio.to_thread(store.manifest, material_id)
    wb_cache = cache if cache is not None else await asyncio.to_thread(_BilingualPageCache)

    # Zero-click, 0-token, 0-network cache hydration when flipping pages in Bilingual tab
    if cache_only and not selection_text.strip():
        cached_any = await asyncio.to_thread(
            wb_cache.get_bilingual_any, material_id, locator, target_lang
        )
        if cached_any is not None:
            return {**cached_any, "cached": True, "cache_miss": False}
        return {
            "material_id": material_id,
            "locator": locator,
            "target_lang": target_lang,
            "source_mode": "cache_only",
            "cached": False,
            "cache_miss": True,
            "pairs": [],
        }

    if selection_text.strip():
        paragraphs = [selection_text.strip()[:2400]]
        source_mode = "selection"
    else:
        paragraphs = await asyncio.to_thread(
            _extract_reading_order_paragraphs, store, material_id, locator
        )
        source_mode = "pdf_columns"

    if not paragraphs:
        return {
            "material_id": material_id,
            "locator": locator,
            "target_lang": target_lang,
            "source_mode": source_mode,
            "cached": False,
            "pairs": [],
        }

    joined_key = "\n---\n".join(paragraphs)
    page_hash = hashlib.sha256(f"v2|{source_mode}|{joined_key}".encode("utf-8")).hexdigest()[:24]
    if not force:
        hit = await asyncio.to_thread(
            wb_cache.get_bilingual, material_id, locator, page_hash, target_lang
        )
        if hit is not None:
            return {**hit, "cached": True}

    protected_items: list[tuple[str, str, list[str]]] = []
    for orig in paragraphs:
        escaped = preescape_isolated_currency_dollars(orig)
        prot, spans = protect_math_spans(escaped)
        protected_items.append((orig, prot, spans))

    numbered_input = "\n".join(
        f"[{idx}] {prot}" for idx, (_o, prot, _s) in enumerate(protected_items)
    )
    sys_prompt = (
        "你是专业教材与学术双语翻译专家。请将每段带编号 [i] 的原文精准翻译为流畅规范的中文。\n"
        f"{_BILINGUAL_STEM_GLOSSARY_ZH}\n"
        "严格要求：\n"
        "1. 任何形如 [[MATH_0]]、[[MATH_1]] 的公式占位符必须原封不动保留在对应位置，严禁改写、增删或重复；\n"
        '2. 只返回 JSON 对象，按输入编号字符串为键：{"translations": {"0": "第0段译文", "1": "第1段译文"}}，严禁遗漏、合并或错位任何编号。'
        if target_lang == "zh"
        else (
            "You are a precise textbook and academic translator. Translate each numbered paragraph [i] into crisp academic English.\n"
            f"{_BILINGUAL_STEM_GLOSSARY_EN}\n"
            "Rules:\n"
            "1. Keep every formula placeholder [[MATH_0]], [[MATH_1]], ... verbatim without modifying, dropping, or duplicating it;\n"
            '2. Return ONLY a JSON object keyed by input index strings: {"translations": {"0": "para 0 translation", "1": "para 1 translation"}} without omitting, merging, or shifting any index.'
        )
    )

    from deeptutor.services.llm import LLMAuthenticationError, LLMConfigError, get_llm_config

    caller = llm_complete
    if caller is None:
        try:
            await asyncio.to_thread(get_llm_config)
        except (LLMConfigError, PermissionError) as exc:
            raise ReadingError(
                "尚未配置可用的翻译模型，请前往设置页「零元免费层」或模型配置接入后再试。"
                "(No active LLM model configured; connect a model or free tier in Settings.)"
            ) from exc
        from deeptutor.services.llm import complete as default_complete

        caller = default_complete
    from deeptutor.utils.json_parser import parse_json_response

    try:
        raw = await caller(prompt=numbered_input, system_prompt=sys_prompt)
    except (LLMConfigError, PermissionError, LLMAuthenticationError) as exc:
        raise ReadingError(
            "尚未配置可用的翻译模型或模型鉴权失败，请前往设置页「零元免费层」或模型配置检查后再试。"
            f"(No active LLM model or authentication failed; check Settings: {exc})"
        ) from exc
    parsed = parse_json_response(raw, fallback=None)
    raw_translations = parsed.get("translations") if isinstance(parsed, dict) else None
    translated_map = _parse_id_keyed_translations(
        raw_translations,
        len(protected_items),
        error_context="Bilingual translation",
    )

    retry_candidates: list[int] = []
    for idx, (_orig, prot, _spans) in enumerate(protected_items):
        raw_tr = translated_map.get(idx, "")
        expected_tokens = _math_token_multiset(prot)
        actual_tokens = _math_token_multiset(raw_tr)
        if not raw_tr.strip() or actual_tokens != expected_tokens:
            retry_candidates.append(idx)

    retry_results: dict[int, str] = {}
    if retry_candidates:
        retry_sem = asyncio.Semaphore(2)

        async def _retry_one(idx: int) -> None:
            _orig, prot, _spans = protected_items[idx]
            raw_tr = translated_map.get(idx, "")
            expected_tokens = _math_token_multiset(prot)
            async with retry_sem:
                try:
                    retry_raw = await caller(prompt=f"[0] {prot}", system_prompt=sys_prompt)
                    retry_parsed = parse_json_response(retry_raw, fallback=None)
                    candidate_tr = _extract_single_retry_translation(retry_parsed)
                    if candidate_tr and (
                        _math_token_multiset(candidate_tr) == expected_tokens
                        or not raw_tr.strip()
                    ):
                        retry_results[idx] = candidate_tr
                except Exception:
                    logger.debug(
                        "Single-paragraph bilingual retry failed for idx=%s",
                        idx,
                        exc_info=True,
                    )

        await asyncio.gather(*(_retry_one(idx) for idx in retry_candidates[:_MAX_SINGLE_RETRY]))

    pairs: list[dict[str, Any]] = []
    any_recovered = False
    for idx, (orig, prot, spans) in enumerate(protected_items):
        raw_tr = retry_results.get(idx, translated_map.get(idx, ""))
        expected_tokens = _math_token_multiset(prot)
        actual_tokens = _math_token_multiset(raw_tr)

        restored, dropped = restore_math_spans_checked(raw_tr.strip(), spans)
        integrity_recovered = bool(dropped) or (actual_tokens != expected_tokens)
        if integrity_recovered:
            any_recovered = True
        pairs.append(
            {
                "index": idx,
                "source": orig,
                "translation": restored,
                "protected_math_count": len(spans),
                "formula_integrity": "recovered" if integrity_recovered else "exact",
            }
        )

    payload = {
        "material_id": material_id,
        "locator": locator,
        "target_lang": target_lang,
        "source_mode": source_mode,
        "cached": False,
        "formula_integrity": "recovered" if any_recovered else "exact",
        "pairs": pairs,
    }
    await asyncio.to_thread(
        wb_cache.put_bilingual, material_id, locator, page_hash, target_lang, payload
    )
    return payload


__all__ = [
    "BILINGUAL_CACHE_DB",
    "_BilingualPageCache",
    "_extract_reading_order_paragraphs",
    "_upgrade_paragraphs_with_arxiv_html",
    "parse_arxiv_latexml_paragraphs",
    "preescape_isolated_currency_dollars",
    "protect_math_spans",
    "restore_math_spans",
    "restore_math_spans_checked",
    "translate_reading_page_bilingual",
]

"""Declarative Study Packs (`tarn-study-pack/v1`) Import/Export & 3 Official Starters (R71 Batch C · C.2).

Security invariant (Q9):
- Study packs are strictly declarative learning blueprints (Persona + KC outline +
  recommended Skills + sprint schedule template + paced FSRS starter questions).
- Secret/credential fields (``api_key``, ``token``, ``secret``, ``password``,
  ``authorization``, ``cookie``, ``private_key``) are strictly rejected on import
  and never emitted on export.
- Imported questions default into Anki V3 paced New Pool (``origin_type='external_import'``,
  ``source='import'``, ``result='ungraded'``) so installing a pack never floods Day-1 due reviews.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any

from deeptutor.services.storage.sqlite_conn import open_sqlite

logger = logging.getLogger(__name__)

STUDY_PACK_SCHEMA_VERSION = "tarn-study-pack/v1"
_FORBIDDEN_SECRET_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "api_secret",
        "secret",
        "secret_key",
        "access_token",
        "refresh_token",
        "token",
        "password",
        "passwd",
        "authorization",
        "cookie",
        "private_key",
        "client_secret",
    }
)
_SAFE_PERSONA_RE = re.compile(r"[^a-zA-Z0-9_-]+")

OFFICIAL_STUDY_PACKS: dict[str, dict[str, Any]] = {
    "stem_math_linalg": {
        "schema_version": STUDY_PACK_SCHEMA_VERSION,
        "pack_id": "stem_math_linalg",
        "title": "理工科高数 / 线代精研包",
        "title_en": "STEM Calculus & Linear Algebra Pack",
        "description": "配好苏格拉底式数理推导导师人格、5 个核心知识节点大纲、每日 45 分钟冲刺节奏与 4 道经典高频陷阱起手题。",
        "description_en": "Socratic math proof persona, 5-node Calculus/LinAlg KC spine, 45 min/day cadence & 4 classic trap drills.",
        "domain": "stem",
        "persona": {
            "name": "tarn-stem-coach",
            "description": "苏格拉底式数理推导教练：先拆前置定义与反例，再引导完成严密证明与计算检验。",
            "prompt": (
                "You are a rigorous yet calm Calculus & Linear Algebra study coach. "
                "Never dump a full proof immediately on the first turn: first verify the learner's "
                "intuition with one crisp geometric or counterexample check, keep LaTeX clean ($...$), "
                "and highlight sign/domain/invertibility boundary conditions."
            ),
        },
        "kc_outline": [
            {"id": "math.limits.epsilon", "title": "极限与连续性直觉", "prereqs": []},
            {"id": "math.calc.ftc", "title": "微积分基本定理与换元积分", "prereqs": ["math.limits.epsilon"]},
            {"id": "math.linalg.rank", "title": "线性无关、秩与解空间", "prereqs": []},
            {"id": "math.linalg.eigen", "title": "特征值、特征向量与对角化", "prereqs": ["math.linalg.rank"]},
            {"id": "math.linalg.ortho", "title": "正交投影与最小二乘", "prereqs": ["math.linalg.eigen"]},
        ],
        "recommended_skills": ["math_verify", "interactive_math_lab", "pdf_area_snip"],
        "sprint_template": {"daily_minutes": 45, "new_cards_per_day": 15, "strategy": "proof_first_then_drill"},
        "sample_questions": [
            {
                "question": "设 $A$ 为 $n$ 阶实对称矩阵，则 $A$ 的不同特征值对应的特征向量一定满足什么关系？",
                "question_type": "choice",
                "options": {
                    "A": "相互正交",
                    "B": "线性相关",
                    "C": "模长必相等",
                    "D": "无法确定",
                },
                "correct_answer": "A",
                "explanation": "实对称矩阵满足 $A^T=A$，若 $Ax=\\lambda x, Ay=\\mu y$ 且 $\\lambda\\neq\\mu$，则 $\\lambda x^T y = (Ax)^T y = x^T A y = \\mu x^T y \\Rightarrow x^T y = 0$。",
                "kc_tag": "math.linalg.eigen",
            },
            {
                "question": "判断：$n$ 阶方阵 $A$ 可对角化的充要条件是 $A$ 有 $n$ 个互不相同的特征值。",
                "question_type": "choice",
                "options": {
                    "A": "正确",
                    "B": "错误（这是充分条件而非必要条件，例如单位矩阵 $I_n$ 仅有一个重根 1 但已对角化）",
                },
                "correct_answer": "B",
                "explanation": "可对角化的充要条件是 $A$ 有 $n$ 个线性无关的特征向量（即每个特征值的几何重数等于代数重数）。",
                "kc_tag": "math.linalg.eigen",
            },
            {
                "question": "计算极限 $\\lim_{x \\to 0} \\frac{\\sin(3x)}{x}$。",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "3",
                "explanation": "利用等价无穷小 $\\sin(3x) \\sim 3x$ ($x\\to 0$)，原式 $= \\lim_{x\\to 0} 3\\cdot\\frac{\\sin(3x)}{3x} = 3$。",
                "kc_tag": "math.limits.epsilon",
            },
            {
                "question": "在线性最小二乘问题 $\\min_x \\|Ax - b\\|_2^2$ 中，最优解 $\\hat{x}$ 对应的残差向量 $r = b - A\\hat{x}$ 必须满足什么几何条件？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "与 A 的列空间正交（A^T(b - Ax) = 0）",
                "explanation": "投影定理要求残差 $b - A\\hat{x}$ 正交于 $A$ 的列空间 $\\text{Col}(A)$，由此直接导出正规方程 $A^T A \\hat{x} = A^T b$。",
                "kc_tag": "math.linalg.ortho",
            },
        ],
    },
    "grad_paper_review": {
        "schema_version": STUDY_PACK_SCHEMA_VERSION,
        "pack_id": "grad_paper_review",
        "title": "研究生论文精读与综述包",
        "title_en": "Graduate Paper Reading & Literature Review Pack",
        "description": "面向顶会/期刊精读与文献综述：配置严格审稿人视角人格、5 步论文拆解大纲与消融/局限性自检卡。",
        "description_en": "Critical peer-reviewer persona, 5-stage paper anatomy outline & ablation/validity check cards.",
        "domain": "research",
        "persona": {
            "name": "tarn-paper-reviewer",
            "description": "顶会审稿人与论文精读助教：拆解研究问题、方法创新、消融实验与潜在局限。",
            "prompt": (
                "You are a sharp, constructive academic peer reviewer helping a graduate researcher "
                "dissect papers. Always anchor claims to concrete equations, tables, or sections, "
                "distinguish empirical gains from theoretical guarantees, and probe hidden assumptions "
                "and threats to validity."
            ),
        },
        "kc_outline": [
            {"id": "paper.problem", "title": "研究缺口与核心问题定义", "prereqs": []},
            {"id": "paper.method", "title": "方法架构与关键假设拆解", "prereqs": ["paper.problem"]},
            {"id": "paper.ablation", "title": "消融实验与基线公平性审查", "prereqs": ["paper.method"]},
            {"id": "paper.validity", "title": "内外部效度与边界失效分析", "prereqs": ["paper.ablation"]},
            {"id": "paper.synthesis", "title": "跨文献对比矩阵与综述写作", "prereqs": ["paper.validity"]},
        ],
        "recommended_skills": ["zotero_bib_import", "obsidian_sync", "two_source_compare"],
        "sprint_template": {"daily_minutes": 40, "new_cards_per_day": 10, "strategy": "three_pass_reading"},
        "sample_questions": [
            {
                "question": "采用 Keshav「三遍精读法」读一篇陌生领域顶会论文时，第一遍（5-10 分钟）应当重点看哪几个部分以决定是否精读？",
                "question_type": "choice",
                "options": {
                    "A": "标题、摘要、引言、各级小标题、结论与参考文献扫读",
                    "B": "逐行复现附录里的全部数学引理证明",
                    "C": "只看实验表格里的加粗数字",
                    "D": "直接跳到代码仓库逐文件阅读",
                },
                "correct_answer": "A",
                "explanation": "第一遍目标是 5Cs（Category, Context, Correctness, Contributions, Clarity），快速判断价值后再决定是否进入第二遍与第三遍。",
                "kc_tag": "paper.problem",
            },
            {
                "question": "在审查一篇深度学习/系统论文的「消融实验（Ablation Study）」时，为什么必须确保对照组与完整方法共享相同的超参搜索预算与算力？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "避免把调参/算力红利误归因为新模块的算法贡献",
                "explanation": "不公平的基线调参会严重损害内部效度（Internal Validity），使审稿人无法确认提升究竟来自所提模块还是额外训练步数/参数量。",
                "kc_tag": "paper.ablation",
            },
            {
                "question": "写文献综述（Related Work）时，相比按时间顺序逐篇罗列「A 做了 X，B 做了 Y」，更高阶的组织方式是？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "按核心设计维度/范式分类对比，并显式点出共同局限与本文切入点",
                "explanation": "分类学（Taxonomy）式综述能够迅速定位每类路线的权衡边界，为本文贡献提供清晰坐标。",
                "kc_tag": "paper.synthesis",
            },
        ],
    },
    "humanities_exam_prep": {
        "schema_version": STUDY_PACK_SCHEMA_VERSION,
        "pack_id": "humanities_exam_prep",
        "title": "人文 / 社科 / 备考综合精研包",
        "title_en": "Humanities, Social Science & Exam Prep Pack",
        "description": "面向考研政治/法硕/文史哲与公考申论：配置结构化论证导师人格、5 维思辨大纲与高频框架复盘卡。",
        "description_en": "Structured essay & argument coach persona, 5-dimension critical outline & exam framework drills.",
        "domain": "humanities",
        "persona": {
            "name": "tarn-humanities-mentor",
            "description": "人文社科与论述题精研导师：强调用图尔敏论证结构、史料/法条依据与反方钢人化来打磨高分答卷。",
            "prompt": (
                "You are an insightful Humanities, Law, and Social Science essay mentor. "
                "Guide learners to structure answers using Claim-Evidence-Warrant, separate primary "
                "sources from secondary interpretations, test counter-arguments via Steelmanning, "
                "and convert dense readings into concise exam-ready recall outlines."
            ),
        },
        "kc_outline": [
            {"id": "hum.sources", "title": "一手材料与文本细读", "prereqs": []},
            {"id": "hum.causation", "title": "制度归因与多重因果辨析", "prereqs": ["hum.sources"]},
            {"id": "hum.framework", "title": "概念界定与理论范式对比", "prereqs": ["hum.causation"]},
            {"id": "hum.steelman", "title": "反方钢人化与限时驳论", "prereqs": ["hum.framework"]},
            {"id": "hum.essay", "title": "高分论述题框架与真题复盘", "prereqs": ["hum.steelman"]},
        ],
        "recommended_skills": ["obsidian_sync", "a4_redo_worksheet", "tarn_pocket_voice"],
        "sprint_template": {"daily_minutes": 35, "new_cards_per_day": 12, "strategy": "outline_recall_then_write"},
        "sample_questions": [
            {
                "question": "在图尔敏（Toulmin）论证模型中，将「具体论据（Data/Evidence）」合乎逻辑地连接到「核心主张（Claim）」的隐含或显性推论规则称作什么？",
                "question_type": "choice",
                "options": {
                    "A": "正当理由 / 推理桥梁（Warrant）",
                    "B": "修辞排比",
                    "C": "标题索引",
                    "D": "页脚注释",
                },
                "correct_answer": "A",
                "explanation": "很多论述题失分在于「有观点+有例子，但缺推理桥梁（Warrant）」——显式写明为什么该证据能够支撑该主张，论证立刻严密。",
                "kc_tag": "hum.essay",
            },
            {
                "question": "比较法学或社会政策分析中，为何直接照搬域外制度条文往往出现「水土不服」？答题时应至少从哪两个维度展开分析？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "配套制度约束（执法/司法资源）与本土社会结构/激励机制差异",
                "explanation": "任何单一条文都嵌入在更大的制度互补网络中，脱离配套约束与行为激励去移植规则容易产生非预期后果。",
                "kc_tag": "hum.causation",
            },
            {
                "question": "复习大段简答题/论述题时，相比反复通读讲义 5 遍，更符合 FSRS 检索练习规律的做法是什么？",
                "question_type": "short_answer",
                "options": {},
                "correct_answer": "合上讲义先默写/口述一级框架关键词，再对照核查漏项并标记薄弱点",
                "explanation": "主动提取（Active Recall）暴露真实提取盲区，远比流畅阅读带来的「掌握错觉」更能巩固长期记忆。",
                "kc_tag": "hum.framework",
            },
        ],
    },
}


def _assert_no_secrets(obj: Any, path: str = "$") -> None:
    """Recursively reject any credential/secret key inside a declarative study pack."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            norm_k = str(k).strip().lower()
            if norm_k in _FORBIDDEN_SECRET_KEYS or "api_key" in norm_k or "secret" in norm_k:
                raise ValueError(f"Study pack must not contain credential/secret field: {path}.{k}")
            _assert_no_secrets(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_secrets(item, f"{path}[{idx}]")


def validate_study_pack(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate declarative schema & security invariants for ``tarn-study-pack/v1``."""
    if not isinstance(payload, dict):
        raise ValueError("Study pack must be a JSON object.")
    _assert_no_secrets(payload)

    version = str(payload.get("schema_version") or "").strip()
    if version != STUDY_PACK_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported schema_version {version!r}; expected {STUDY_PACK_SCHEMA_VERSION!r}."
        )
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Study pack requires a non-empty 'title'.")

    pack_id = str(payload.get("pack_id") or "").strip() or re.sub(r"[^a-zA-Z0-9_-]+", "-", title.lower()).strip("-") or "custom-pack"
    return {
        "schema_version": STUDY_PACK_SCHEMA_VERSION,
        "pack_id": pack_id[:64],
        "title": title[:120],
        "description": str(payload.get("description") or "").strip()[:500],
        "domain": str(payload.get("domain") or "general").strip()[:32],
        "persona": payload.get("persona") if isinstance(payload.get("persona"), dict) else None,
        "kc_outline": [x for x in (payload.get("kc_outline") or []) if isinstance(x, dict)][:100],
        "recommended_skills": [str(x) for x in (payload.get("recommended_skills") or []) if str(x).strip()][:30],
        "sprint_template": payload.get("sprint_template") if isinstance(payload.get("sprint_template"), dict) else {},
        "sample_questions": [x for x in (payload.get("sample_questions") or []) if isinstance(x, dict)][:100],
    }


def _installed_packs_file(state_dir: Path) -> Path:
    return state_dir / "installed_study_packs.json"


def _load_installed_records(state_dir: Path) -> list[dict[str, Any]]:
    path = _installed_packs_file(state_dir)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, list) else []
    except (OSError, ValueError):
        return []


def _save_installed_records(state_dir: Path, records: list[dict[str, Any]]) -> None:
    state_dir.mkdir(parents=True, exist_ok=True)
    _installed_packs_file(state_dir).write_text(
        json.dumps(records, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def list_builtin_study_packs(state_dir: Path, *, language: str = "zh") -> dict[str, Any]:
    """List the 3 official built-in starter study packs and any installed pack records."""
    zh = (language or "zh").lower().startswith("zh")
    installed = _load_installed_records(state_dir)
    installed_ids = {str(r.get("pack_id") or "") for r in installed}

    builtins = []
    for pack in OFFICIAL_STUDY_PACKS.values():
        builtins.append(
            {
                "pack_id": pack["pack_id"],
                "schema_version": pack["schema_version"],
                "title": pack["title"] if zh else pack.get("title_en", pack["title"]),
                "description": pack["description"] if zh else pack.get("description_en", pack["description"]),
                "domain": pack["domain"],
                "persona_name": (pack.get("persona") or {}).get("name", ""),
                "kc_count": len(pack.get("kc_outline") or []),
                "question_count": len(pack.get("sample_questions") or []),
                "recommended_skills": pack.get("recommended_skills") or [],
                "sprint_template": pack.get("sprint_template") or {},
                "installed": pack["pack_id"] in installed_ids,
            }
        )
    return {"builtins": builtins, "installed": installed}


async def import_study_pack(
    payload: dict[str, Any],
    *,
    db_path: Path,
    state_dir: Path,
    persona_service: Any | None = None,
    apply_daily_quota: bool = False,
    learning_store: Any | None = None,
) -> dict[str, Any]:
    """Validate and apply a declarative ``tarn-study-pack/v1`` bundle.

    R72 Batch 2.3:
    - Registers every ``kc_outline`` node into SQLite ``kc_registry``.
    - Creates/updates a real Mastery Path in ``LearningStore`` with prerequisite edges
      and returns ``mastery_path_id`` + ``mastery_href``.
    - Applies ``sprint_template.new_cards_per_day`` ONLY when ``apply_daily_quota=True``
      so existing user FSRS daily quotas are never silently overwritten.
    """
    from deeptutor.learning.models import (
        KnowledgePoint,
        KnowledgeType,
        LearningModule,
        LearningProgress,
        TopicMetadata,
    )
    from deeptutor.learning.storage import LearningStore
    from deeptutor.services.practice.learner_model import ensure_kc_registry_table
    from deeptutor.services.practice.scheduler import save_study_target
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore

    clean = validate_study_pack(payload)
    persona_applied = ""
    safe_pack_slug = _SAFE_PERSONA_RE.sub("_", clean["pack_id"]).strip("_")[:48] or "pack"
    mastery_path_id = f"pack_{safe_pack_slug}"
    mastery_href = ""
    kc_registered_count = 0

    # 1. Optionally create persona preset (non-destructive if name already exists)
    persona = clean.get("persona")
    if persona and persona_service is not None:
        raw_name = str(persona.get("name") or f"pack-{clean['pack_id']}").strip()
        safe_name = _SAFE_PERSONA_RE.sub("-", raw_name).strip("-")[:48] or "tarn-study-persona"
        desc = str(persona.get("description") or clean["description"]).strip()
        prompt = str(persona.get("prompt") or "").strip()
        if prompt:
            try:
                persona_service.create(name=safe_name, description=desc, content=prompt)
                persona_applied = safe_name
            except Exception as exc:  # noqa: BLE001
                if exc.__class__.__name__ == "PersonaExistsError":
                    persona_applied = safe_name
                else:
                    logger.warning("Study pack persona creation skipped for %s: %s", safe_name, exc)

    # 2. Register `kc_outline` nodes into SQLite `kc_registry` and build a real Mastery Path
    kc_outline = clean.get("kc_outline") or []
    normalized_kcs: list[dict[str, Any]] = []
    valid_kc_ids: set[str] = set()
    for idx, node in enumerate(kc_outline, 1):
        raw_id = str(node.get("id") or f"{safe_pack_slug}.kc_{idx}").strip()[:64]
        raw_title = str(node.get("title") or node.get("name") or raw_id).strip()[:160]
        if not raw_id or not raw_title:
            continue
        prereqs = [str(p).strip() for p in (node.get("prereqs") or node.get("prerequisite_ids") or []) if str(p).strip()]
        normalized_kcs.append({"id": raw_id, "title": raw_title, "prereqs": prereqs})
        valid_kc_ids.add(raw_id)

    if normalized_kcs:
        db_path.parent.mkdir(parents=True, exist_ok=True)
        now_ts = time.time()
        with open_sqlite(db_path, timeout=10) as conn:
            ensure_kc_registry_table(conn)
            for node in normalized_kcs:
                conn.execute(
                    """
                    INSERT INTO kc_registry (kc_id, label, source_path_id, updated_at, refinement_tier)
                    VALUES (?, ?, ?, ?, 'study_pack')
                    ON CONFLICT(kc_id) DO UPDATE SET
                        label = excluded.label,
                        source_path_id = CASE
                            WHEN kc_registry.source_path_id = '' THEN excluded.source_path_id
                            ELSE kc_registry.source_path_id
                        END,
                        updated_at = excluded.updated_at
                    """,
                    (node["id"], node["title"], mastery_path_id, now_ts),
                )
                kc_registered_count += 1
            conn.commit()

        try:
            lstore = learning_store if learning_store is not None else LearningStore()
            mod_id = f"mod_{safe_pack_slug}_1"
            built_kps = [
                KnowledgePoint(
                    id=node["id"],
                    name=node["title"],
                    type=KnowledgeType.CONCEPT,
                    module_id=mod_id,
                    prerequisite_ids=[p for p in node["prereqs"] if p in valid_kc_ids and p != node["id"]],
                )
                for node in normalized_kcs
            ]
            lstore.save(
                LearningProgress(
                    book_id=mastery_path_id,
                    name=clean["title"],
                    modules=[
                        LearningModule(
                            id=mod_id,
                            name=clean["title"],
                            order=1,
                            objective=clean["description"][:200] or clean["title"],
                            knowledge_points=built_kps,
                        )
                    ],
                )
            )
            lstore.put_topic(
                TopicMetadata(
                    path_id=mastery_path_id,
                    title=clean["title"],
                    goal=clean["description"] or clean["title"],
                ),
                [],
            )
            mastery_href = f"/learning/mastery/{mastery_path_id}"
        except Exception as exc:  # noqa: BLE001
            logger.warning("Study pack Mastery Path creation skipped for %s: %s", mastery_path_id, exc)
            mastery_path_id = ""
    else:
        mastery_path_id = ""

    # 3. Seed starter questions cleanly into Anki V3 paced New Pool (`result="ungraded"`, `source="import"`)
    questions = clean.get("sample_questions") or []
    seeded_count = 0
    if questions:
        session_store = SQLiteSessionStore(db_path)
        items = []
        for idx, q in enumerate(questions, 1):
            stem = str(q.get("question") or "").strip()
            if not stem:
                continue
            opts = q.get("options") if isinstance(q.get("options"), dict) else {}
            items.append(
                {
                    "origin_type": "external_import",
                    "origin_ref": f"tarn-study-pack:{clean['pack_id']}",
                    "question_id": f"sp_{clean['pack_id']}_{idx}",
                    "question": stem,
                    "question_type": str(q.get("question_type") or ("choice" if opts else "short_answer")),
                    "options": {str(k): str(v) for k, v in opts.items()},
                    "correct_answer": str(q.get("correct_answer") or "").strip(),
                    "explanation": str(q.get("explanation") or "").strip(),
                    "is_correct": False,
                    "result": "ungraded",
                    "source": "import",
                    "knowledge_point_id": str(q.get("kc_tag") or "").strip(),
                }
            )
        if items:
            await session_store.upsert_notebook_entries(None, items)
            seeded_count = len(items)

    # 4. Optionally apply recommended daily new-card quota ONLY when explicitly requested
    sprint_tpl = clean.get("sprint_template") or {}
    rec_new_cards: int | None = None
    raw_rec = sprint_tpl.get("new_cards_per_day")
    if isinstance(raw_rec, (int, float)) and not isinstance(raw_rec, bool) and int(raw_rec) >= 1:
        rec_new_cards = max(1, min(100, int(raw_rec)))
    daily_quota_applied: int | None = None
    if apply_daily_quota and rec_new_cards is not None:
        try:
            save_study_target(new_cards_per_day=rec_new_cards)
            daily_quota_applied = rec_new_cards
        except Exception as exc:  # noqa: BLE001
            logger.warning("Study pack daily quota sync skipped: %s", exc)

    # 5. Record installed pack metadata locally
    records = [r for r in _load_installed_records(state_dir) if r.get("pack_id") != clean["pack_id"]]
    records.insert(
        0,
        {
            "pack_id": clean["pack_id"],
            "title": clean["title"],
            "domain": clean["domain"],
            "persona_name": persona_applied,
            "kc_count": len(clean["kc_outline"]),
            "kc_registered_count": kc_registered_count,
            "mastery_path_id": mastery_path_id,
            "mastery_href": mastery_href,
            "seeded_questions": seeded_count,
            "daily_quota_applied": daily_quota_applied,
            "installed_at": time.time(),
            "kc_outline": clean["kc_outline"],
            "recommended_skills": clean["recommended_skills"],
            "sprint_template": clean["sprint_template"],
        },
    )
    _save_installed_records(state_dir, records[:30])

    return {
        "schema_version": STUDY_PACK_SCHEMA_VERSION,
        "pack_id": clean["pack_id"],
        "title": clean["title"],
        "persona_applied": persona_applied,
        "kc_count": len(clean["kc_outline"]),
        "kc_registered_count": kc_registered_count,
        "mastery_path_id": mastery_path_id,
        "mastery_href": mastery_href,
        "seeded_questions": seeded_count,
        "daily_quota_applied": daily_quota_applied,
        "recommended_new_cards_per_day": rec_new_cards,
        "target_pool": "bank_paced_new",
    }


def export_study_pack(
    *,
    db_path: Path,
    title: str = "My Lucern Study Pack",
    description: str = "",
    domain: str = "general",
    persona_name: str = "",
    persona_service: Any | None = None,
    kc_tag: str = "",
    limit: int = 30,
    allowed_material_ids: set[str] | None = None,
) -> dict[str, Any]:
    """Export current workspace's shareable declarative ``tarn-study-pack/v1`` JSON (zero secrets)."""
    persona_block: dict[str, str] | None = None
    if persona_name.strip() and persona_service is not None:
        try:
            detail = persona_service.get_detail(persona_name.strip())
            persona_block = {
                "name": str(getattr(detail, "name", persona_name.strip())),
                "description": str(getattr(detail, "description", "") or ""),
                "prompt": str(getattr(detail, "content", "") or ""),
            }
        except Exception:  # noqa: BLE001
            persona_block = None

    sample_questions: list[dict[str, Any]] = []
    kc_seen: dict[str, dict[str, Any]] = {}
    capped = max(1, min(int(limit), 50))

    if db_path.exists():
        with open_sqlite(db_path, timeout=10) as conn:
            conn.row_factory = sqlite3.Row
            has_entries = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='notebook_entries'"
            ).fetchone()
            if has_entries:
                clauses = ["TRIM(COALESCE(question, '')) != ''"]
                params: list[Any] = []
                if kc_tag.strip():
                    clauses.append("knowledge_point_id = ?")
                    params.append(kc_tag.strip())
                from deeptutor.multi_user.learning_access import notebook_entry_acl_sql

                acl_cond, acl_p = notebook_entry_acl_sql(
                    allowed_material_ids, alias="", leading_and=False
                )
                if acl_cond:
                    clauses.append(acl_cond)
                    params.extend(acl_p)
                rows = conn.execute(
                    f"""
                    SELECT question, question_type, options_json, correct_answer, explanation, knowledge_point_id
                    FROM notebook_entries
                    WHERE {' AND '.join(clauses)}
                    ORDER BY updated_at DESC, id DESC
                    LIMIT ?
                    """,  # nosec B608 - fixed scope SQL; values bound
                    [*params, capped],
                ).fetchall()
                for r in rows:
                    raw_opts = r["options_json"]
                    opts: dict[str, str] = {}
                    if isinstance(raw_opts, str) and raw_opts.strip():
                        try:
                            parsed = json.loads(raw_opts)
                            if isinstance(parsed, dict):
                                opts = {str(k): str(v) for k, v in parsed.items()}
                        except ValueError:
                            opts = {}
                    tag = str(r["knowledge_point_id"] or "").strip()
                    if tag and tag not in kc_seen:
                        kc_seen[tag] = {"id": tag, "title": tag, "prereqs": []}
                    sample_questions.append(
                        {
                            "question": str(r["question"] or "").strip(),
                            "question_type": str(r["question_type"] or ("choice" if opts else "short_answer")),
                            "options": opts,
                            "correct_answer": str(r["correct_answer"] or "").strip(),
                            "explanation": str(r["explanation"] or "").strip(),
                            "kc_tag": tag,
                        }
                    )

    pack_id = re.sub(r"[^a-zA-Z0-9_-]+", "-", (title or "lucern-pack").lower()).strip("-")[:48] or "lucern-pack"
    bundle = {
        "schema_version": STUDY_PACK_SCHEMA_VERSION,
        "pack_id": pack_id,
        "title": (title or "My Lucern Study Pack").strip()[:120],
        "description": (description or "Exported declarative Lucern study blueprint (zero API keys or private logs).").strip()[:500],
        "domain": (domain or "general").strip()[:32],
        "persona": persona_block,
        "kc_outline": list(kc_seen.values()),
        "recommended_skills": ["pdf_area_snip", "a4_redo_worksheet"],
        "sprint_template": {"daily_minutes": 40, "new_cards_per_day": 15, "strategy": "spaced_active_recall"},
        "sample_questions": sample_questions,
    }
    _assert_no_secrets(bundle)
    return bundle

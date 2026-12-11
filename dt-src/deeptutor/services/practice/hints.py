"""T6 · Graded hints for one practice question.

Three levels, produced on demand and cached per question:

1. **direction** — what the question is testing and which idea to reach for;
2. **next step** — the concrete operation that moves the solution forward;
3. **full solution** — reached only through the explicit reveal endpoint.

Two rules drive the implementation:

* A level the learner did not ask for must never exist in a response. Levels are
  generated one at a time and returned one at a time; there is no "all hints"
  payload for the client to hide.
* Levels 1 and 2 must not contain the final answer. The model is told so, and
  the output is checked against the stored answer before anything is cached —
  a leaking hint is refused rather than shown and then hidden. A failed
  generation raises, so the UI can offer a retry instead of falling back to the
  answer.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any
import unicodedata

from deeptutor.learning.pending import (
    _STEM_SUBJECT_IDS,
    call_with_supported_kwargs,
    derive_subject_id,
)

from .modality import AssessmentProfile, classify_entry_modality

PROMPT_VERSION = "t8-hints-v3"
LEVELS = (1, 2, 3)

_SYSTEM_PROMPT = (
    "你是一位耐心但严格的学习辅导老师。你只按要求的级别给提示，绝不越级："
    "要思路就只给思路，要下一步就只给下一步。"
)

_RULES = {
    1: (
        "给学生一个「思路」：说明这道题考什么、该往哪个方向想（用什么定义/公式/方法名），"
        "只给一个方向或一个自问问题，不写完整公式，不代入，不分步推导。"
        "不要写出任何最终数值或选项字母，最多 60 字。"
    ),
    2: (
        "给学生「关键一步」：点出下一步具体做什么（套哪个公式、代入什么关系、如何化简），"
        "禁止写出最终表达式或最终数值，禁止出现「答案是/结果是/所以等于」这类给出结论的表述，"
        "只说紧接着的一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解答」：写出完整推导和最终答案，最后用一句话点出易错处。"
    ),
}

_VERBAL_ANALOGY_RULES = {
    1: (
        "给学生一个「辨析方向」：说明这道类比推理题应先锁定词项间的核心逻辑关系"
        "（如因果、种属、组成、功能对应或前后顺序），只给一个切入方向或一个自问问题，"
        "不直接点破正确选项，不逐项排除。不要写出任何选项字母或答案词项，最多 60 字。"
    ),
    2: (
        "给学生「排除法关键一步」：点出下一步如何检验词项顺序方向、用造句法或二级关系筛掉典型干扰项，"
        "禁止写出最终选项字母，禁止出现「答案是/应选/正确选项是」这类给出结论的表述，"
        "只说紧接着的检验一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解析」：先提炼题干词项的核心逻辑关系与方向，再说明正确选项成立理由与典型干扰项的排除依据，"
        "最后用一句话点出易错陷阱。"
    ),
}

_VERBAL_LOGIC_RULES = {
    1: (
        "给学生一个「论证切入点」：说明这道逻辑判断题应先定位论点、论据与论证关键环节"
        "（如搭桥、拆桥、他因削弱、必要条件或逆否等价），只给一个审题方向或自问问题，"
        "不直接点破正确选项。不要写出任何选项字母，最多 60 字。"
    ),
    2: (
        "给学生「排除法关键一步」：点出下一步如何对照论证链条筛掉最易混淆的干扰项"
        "（如偷换概念、诉诸无知、无关项或反向削弱），禁止写出最终选项字母，"
        "禁止出现「答案是/应选/正确选项是」这类给出结论的表述，"
        "只说紧接着的一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解析」：先梳理题干论证结构，再说明正确选项如何准确回应论点并指出常见干扰项的谬误，"
        "最后用一句话点出易错点。"
    ),
}

_VERBAL_COMPREHENSION_RULES = {
    1: (
        "给学生一个「阅读审题方向」：说明这道题应先抓住题干关键词、限定条件、转折主旨或语境搭配，"
        "只给一个切入方向或自问问题，不直接点破正确选项。不要写出任何选项字母，最多 60 字。"
    ),
    2: (
        "给学生「排除法关键一步」：点出下一步如何对照题干限定条件或上下文线索排除最易混淆的干扰项"
        "（如偷换概念、以偏概全、无中生有、过度推断），禁止写出最终选项字母，"
        "禁止出现「答案是/应选/正确选项是」这类给出结论的表述，"
        "只说紧接着的一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解析」：先提炼题干关键信息与判定要件，再说明正确选项依据与干扰项排除理由，"
        "最后用一句话点出易错点。"
    ),
}

_EXAM_QUANT_RULES = {
    1: (
        "给学生一个「解题切入点」：说明这道题应先定位哪两个核心量或数量关系（如基期/现期、比例口径、工作量或行程关系），"
        "只给一个审题方向或自问问题，不展开具体计算。不要写出任何最终数值或选项字母，最多 60 字。"
    ),
    2: (
        "给学生「关键一步」：点出下一步应提取哪些关键条件、如何建立对应比例或做量级估算排除，"
        "禁止写出最终数值或选项字母，禁止出现「答案是/应选/结果是」这类给出结论的表述，"
        "只说紧接着的一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解析」：写清关键数量关系、清晰步骤与最终选项，最后用一句话点出常见易错口径。"
    ),
}

_EXAM_MCQ_RULES = {
    1: (
        "给学生一个「考点方向」：说明这道客观题考察的核心准则、法条要件、概念边界或前提条件，"
        "只给一个回忆或审题方向，不直接给出结论，不逐项排除。不要写出任何选项字母，最多 60 字。"
    ),
    2: (
        "给学生「排除法关键一步」：点出下一步如何核对适用主体、时间节点、例外条件或排除偷换概念的干扰项，"
        "禁止写出最终选项字母，禁止出现「答案是/应选/正确选项是」这类给出结论的表述，"
        "只说紧接着的辨析一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解析」：明确指出正确选项及其核心依据（准则/条件/概念界定），简要说明易混干扰项为何不成立，"
        "最后用一句话点出高频易错点。"
    ),
}

_CONCEPT_WRITTEN_RULES = {
    1: (
        "给学生一个「作答方向」：说明这道概念/论述题应从哪些核心维度或定义要件切入，"
        "只给一个思考框架或自问问题，不直接写出完整要点或结论，最多 60 字。"
    ),
    2: (
        "给学生「关键拆解一步」：点出下一步应重点厘清哪一对易混概念、前置条件或因果链条，"
        "禁止直接写出完整参考答案或出现「答案是/结论是」这类直接下结论的表述，"
        "只说紧接着的一步，不重复一级提示，不写后续步骤，最多 90 字。"
    ),
    3: (
        "给出「完整解析」：分点阐述核心概念要件、内在逻辑与规范表述，最后用一句话点出答题时最容易遗漏的要点。"
    ),
}


def _is_stem_entry_context(entry: Mapping[str, Any], profile: AssessmentProfile) -> bool:
    if profile.modality == "stem_symbolic":
        return True
    subject_id = derive_subject_id(
        subject_id=str(entry.get("subject_id") or ""),
        knowledge_point_id=str(entry.get("knowledge_point_id") or entry.get("kc_id") or ""),
        atlas_kc_id=str(entry.get("atlas_kc_id") or ""),
        kc_id=str(entry.get("kc_label") or entry.get("kc_id") or ""),
        verifier_plugin=str(entry.get("verifier_plugin") or ""),
    )
    if subject_id in _STEM_SUBJECT_IDS:
        return True
    vp = str(entry.get("verifier_plugin") or "").strip().lower()
    return vp in {
        "math_school",
        "physics",
        "chemistry",
        "biology",
        "univ_stem",
        "u_calc",
        "u_linalg",
        "u_prob",
    }


def select_hint_rule(entry: Mapping[str, Any], level: int) -> tuple[str, AssessmentProfile]:
    """Select modality- and domain-appropriate graded hint rules for an entry."""
    if level not in LEVELS:
        raise ValueError("hint level must be 1, 2 or 3")
    subject_id = derive_subject_id(
        subject_id=str(entry.get("subject_id") or ""),
        knowledge_point_id=str(entry.get("knowledge_point_id") or entry.get("kc_id") or ""),
        atlas_kc_id=str(entry.get("atlas_kc_id") or ""),
        kc_id=str(entry.get("kc_label") or entry.get("kc_id") or ""),
        verifier_plugin=str(entry.get("verifier_plugin") or ""),
    )
    profile = call_with_supported_kwargs(classify_entry_modality, entry, subject_id=subject_id)
    if profile.modality == "stem_symbolic":
        return _RULES[level], profile
    if profile.modality == "verbal_reasoning":
        if profile.domain == "verbal_analogy":
            return _VERBAL_ANALOGY_RULES[level], profile
        if profile.domain == "verbal_logic":
            return _VERBAL_LOGIC_RULES[level], profile
        return _VERBAL_COMPREHENSION_RULES[level], profile
    if profile.modality == "exam_mcq":
        if profile.domain == "exam_quantitative":
            return _EXAM_QUANT_RULES[level], profile
        if _is_stem_entry_context(entry, profile):
            return _CONCEPT_WRITTEN_RULES[level], profile
        return _EXAM_MCQ_RULES[level], profile
    return _CONCEPT_WRITTEN_RULES[level], profile


class HintGenerationError(RuntimeError):
    """Generation failed; the caller must show a retryable error, never an answer."""

    def __init__(self, message: str, *, code: str = "hint_generation_failed", retryable: bool = True):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


def _question_block(entry: dict[str, Any]) -> str:
    lines = ["题目：", str(entry.get("question") or "").strip()]
    options = entry.get("options") or {}
    if isinstance(options, dict) and options:
        lines.append("选项：")
        for key, value in options.items():
            lines.append(f"{key}. {value}")
    question_type = str(entry.get("question_type") or "").strip()
    if question_type:
        lines.append(f"题型：{question_type}")
    return "\n".join(lines)


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("−", "-").replace("–", "-")).strip().lower()


def _given_numbers(entry: dict[str, Any]) -> set[str]:
    """Numbers the learner already has (question stem and options).

    "把 x=3 代入导函数" is a legitimate next step, not a leaked answer, so a
    number printed in the question cannot count as one.
    """
    text = _normalize(
        " ".join(
            [
                str(entry.get("question") or ""),
                " ".join(str(v) for v in (entry.get("options") or {}).values()),
            ]
        )
    )
    return set(re.findall(r"-?\d+(?:\.\d+)?", text))


def _answer_tokens(entry: dict[str, Any]) -> set[str]:
    answer = _normalize(str(entry.get("correct_answer") or ""))
    if not answer:
        return set()
    given = _given_numbers(entry)
    tokens = {t for t in re.findall(r"-?\d+(?:\.\d+)?", answer) if t not in given}
    # Derivative-style answers ("2x") are numeric tokens glued to a variable;
    # a hint that prints "2x" has answered the derivative question whatever
    # else it says.
    tokens.update(re.findall(r"\b\d+[a-z]\b", answer))
    # Short answers ("A", "上升", "0.5") are the ones a hint blurts out.
    if len(answer) <= 12 and answer not in _normalize(str(entry.get("question") or "")):
        tokens.add(answer)
    return {token for token in tokens if token}


def leaks_answer(content: str, entry: dict[str, Any]) -> bool:
    """True when a level-1/2 hint already gives the answer away.

    Numbers are matched on token boundaries (so "2" does not fire on "12"), and
    a single-letter choice answer only counts when the text actually names it as
    the answer — otherwise every "a" in an English sentence would refuse the
    hint.
    """
    normalized = _normalize(content)
    answer = str(entry.get("correct_answer") or "").strip()
    options = entry.get("options") or {}
    if isinstance(options, dict):
        answer = str(options.get(answer, options.get(answer.upper(), answer)))
    def compact(value: str) -> str:
        value = unicodedata.normalize("NFKC", value).lower().replace("−", "-")
        value = re.sub(r"\\(?:left|right|displaystyle)\b", "", value)
        return re.sub(r"[\s${}]", "", value)
    exact = compact(answer)
    if len(exact) >= 6 and exact not in compact(str(entry.get("question") or "")) and exact in compact(content):
        return True
    tokens = _answer_tokens(entry)
    for token in tokens:
        if re.fullmatch(r"-?\d+(?:\.\d+)?", token):
            if re.search(rf"(?<![\d.]){re.escape(token)}(?![\d.])", normalized):
                return True
        elif re.fullmatch(r"\d+[a-z]", token):
            if re.search(rf"(?<![\w]){re.escape(token)}(?![\w])", normalized):
                return True
        elif re.fullmatch(r"[a-d]", token):
            if re.search(rf"(答案|正确选项|应选|选择).{{0,6}}{token}", normalized):
                return True
        elif token in normalized:
            return True
    return False


async def generate_hint(entry: dict[str, Any], level: int) -> tuple[str, str]:
    """One hint level, from the configured model. Returns ``(content, model)``."""
    if level not in LEVELS:
        raise ValueError("hint level must be 1, 2 or 3")

    from deeptutor.services.llm import complete, get_llm_config
    from deeptutor.services.llm.metrics import operation_usage_scope
    from deeptutor.services.workspace.context import current_workspace_id

    try:
        model_name = str(get_llm_config().model or "")
    except Exception:  # noqa: BLE001 - a missing label must not block the hint
        model_name = ""

    rule, profile = select_hint_rule(entry, level)
    base = f"{_question_block(entry)}\n\n请按下面的要求回应，只输出提示正文，不要客套话：\n{rule}"
    if level == 3:
        answer = str(entry.get("correct_answer") or "").strip()
        explanation = str(entry.get("explanation") or "").strip()
        reference = "\n".join(
            part
            for part in (
                f"参考答案：{answer}" if answer else "",
                f"已有解析：{explanation}" if explanation else "",
            )
            if part
        )
        if reference:
            base += f"\n\n参考（必须与之一致，不要另算一个答案）：\n{reference}"

    prompt = base
    attempts = 3 if level < 3 else 1
    # One requested hint is one operation, including refused outputs/retries.
    # Keep the existing active-model routing; this is not a fabricated chat turn.
    with operation_usage_scope(
        task_kind="practice_hint",
        session_id=entry.get("session_id"),
        prompt_version=PROMPT_VERSION,
        source_reference={
            "workspace_id": current_workspace_id(),
            "entry_id": entry.get("id"),
            "hint_level": level,
        },
    ):
        for attempt in range(attempts):
            try:
                content = (await complete(prompt, system_prompt=_SYSTEM_PROMPT, max_retries=0, max_tokens=1200 if level < 3 else 3000)).strip()
            except Exception as exc:  # noqa: BLE001 - mapped to a retryable error
                raise HintGenerationError("提示生成失败，请稍后重试。") from exc
            if not content:
                raise HintGenerationError("模型没有返回内容，请重试。")
            # Short hints are a product constraint too; never silently cut a
            # formula or return an overlong answer after a failed repair.
            cjk = bool(re.search(r"[\u3400-\u9fff]", content))
            length = len(re.sub(r"\s", "", content)) if cjk else len(content.split())
            overlong = level < 3 and length > ({1: 60, 2: 90}.get(level, 0) if cjk else {1: 45, 2: 65}.get(level, 0))
            if level < 3 and (leaks_answer(content, entry) or overlong):
                if attempt + 1 < attempts:
                    is_stem = _is_stem_entry_context(entry, profile)
                    leak_tail = (
                        "这一次只给方向或下一步，绝对不要出现最终数值、选项字母或完整推导。"
                        if profile.modality == "stem_symbolic"
                        else (
                            "这一次只给关键条件或概念区分方向，绝对不要出现最终答案、选项字母或完整解析。"
                            if is_stem
                            else "这一次只给审题方向或排除法下一步，绝对不要出现最终答案、选项字母或完整解析。"
                        )
                    )
                    prompt = (
                        f"{base}\n\n上一次的回答过长或包含最终答案/完整步骤，已被拦下。"
                        f"{leak_tail}"
                    )
                    continue
                raise HintGenerationError(
                    "生成的提示包含最终答案，已拦下。请重试。",
                    code="hint_leaked",
                )
            return content, model_name
        raise HintGenerationError("提示生成失败，请稍后重试。")

"""AI judge WebSocket — grades a learner's quiz answer.

Mounted on its own (without router-level HTTP auth dependencies) because
WebSocket upgrades cannot use FastAPI's HTTP dependency injection, so we
rely on ``ws_require_auth`` inside the handler — mirroring the pattern
used by ``unified_ws``.
"""

from __future__ import annotations

import asyncio
import base64 as _b64
from contextlib import aclosing
import logging
import re
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from deeptutor.services.config import PROJECT_ROOT, load_config_with_main
from deeptutor.services.llm import stream as llm_stream
from deeptutor.services.llm.metrics import operation_usage_scope
from deeptutor.services.settings.interface_settings import get_response_language

logger = logging.getLogger(__name__)

router = APIRouter()


_JUDGE_SYSTEM_PROMPTS = {
    "zh": (
        "你是一名严谨且鼓励学习者的助教，正在批改一道测验题。"
        "请基于题目、参考答案与解析，对学习者的作答给出针对性的判定与反馈。\n\n"
        "回答要求：\n"
        "- 先用一行明确结论：✅ 正确 / ⚠️ 部分正确 / ❌ 不正确，并简短点明关键判定依据。\n"
        "- 然后分条列出：哪里做对了、哪里出错或缺漏、应该如何改正。\n"
        "- 若题目本身有多种合理答案，请承认学习者的合理之处。\n"
        "- 直接以学习者的作答为对象，不要泛泛而谈。\n"
        "- 最后另起一段，附一个机器可读块（界面会从正文里隐去，只用来做判定标签），"
        "格式必须逐字如下：\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category 取最主要的一类问题：condition_missing＝条件遗漏（漏写适用条件/前提/取值范围），"
        "calculation_error＝计算错误，proof_gap＝证明缺口（推理跳跃、缺少关键步骤）；"
        "没有可指出的问题用 none。若证据不足、作答模糊或题目本身有歧义而判不了，"
        "verdict 与 category 都写 unclear（此时正文要明确说出「判不了 / 待确认」）。\n"
        "- 全程使用中文。"
    ),
    "en": (
        "You are a rigorous yet encouraging teaching assistant grading a learner's quiz answer. "
        "Use the question, reference answer, and explanation to deliver a targeted assessment.\n\n"
        "Requirements:\n"
        "- Open with one line that states the verdict: ✅ Correct / ⚠️ Partially correct / ❌ Incorrect, "
        "and the key reason.\n"
        "- Then list: what the learner got right, what is wrong or missing, and how to fix it.\n"
        "- If multiple reasonable answers exist, acknowledge what the learner did well.\n"
        "- Speak directly to the learner's submission — do not give a generic lecture.\n"
        "- End with one machine-readable block (the UI hides it from the prose and only "
        "reads the labels). Use exactly this shape:\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category names the single most important problem: condition_missing (an applicable "
        "condition, premise or domain was left out), calculation_error, proof_gap (a step of "
        "the argument is missing or unjustified); none when nothing is wrong. When the answer "
        "is ambiguous, evidence is insufficient or the question itself is unclear, set both "
        "verdict and category to unclear and say 「cannot decide — keep pending」 in the prose.\n"
        "- Reply in English."
    ),
    "de": (
        "Du bist eine gründliche, aber ermutigende Lehrkraft und bewertest die Antwort "
        "einer lernenden Person auf eine Quizfrage. Stütze dich auf Frage, Musterlösung "
        "und Erklärung.\n\n"
        "Anforderungen:\n"
        "- Beginne mit einer Zeile, die das Ergebnis nennt: ✅ Richtig / ⚠️ Teilweise richtig "
        "/ ❌ Falsch, und kurz den entscheidenden Grund.\n"
        "- Liste danach auf: was richtig ist, was falsch ist oder fehlt und wie es sich verbessern lässt.\n"
        "- Wenn mehrere sinnvolle Antworten möglich sind, erkenne an, was gut gelöst ist.\n"
        "- Sprich direkt über diese Antwort, ohne allgemeinen Vortrag.\n"
        "- Schließe mit einem maschinenlesbaren Block (die Oberfläche blendet ihn aus und "
        "liest nur die Kennzeichnungen). Genau diese Form:\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category nennt das wichtigste Problem: condition_missing (eine Bedingung, "
        "Voraussetzung oder ein Definitionsbereich fehlt), calculation_error, proof_gap "
        "(ein Beweisschritt fehlt oder ist nicht begründet); none, wenn nichts fehlt. Ist die "
        "Antwort mehrdeutig oder die Aufgabe unklar, setze verdict und category auf unclear.\n"
        "- Antworte auf Deutsch und duze die lernende Person."
    ),
    "uk": (
        "Ти вимогливий, але доброзичливий асистент учителя, який перевіряє відповідь учня "
        "на тестове завдання. Спирайся на умову, еталонну відповідь і пояснення.\n\n"
        "Вимоги до відповіді:\n"
        "- Почни одним рядком із вердиктом: ✅ Правильно / ⚠️ Частково правильно / ❌ Неправильно "
        "і коротко назви головну підставу.\n"
        "- Далі по пунктах: що учень зробив правильно, де помилка або чого бракує, як це виправити.\n"
        "- Якщо можливі кілька слушних відповідей, визнай те, що учень зробив добре.\n"
        "- Звертайся саме до цієї відповіді, без загальних лекцій.\n"
        "- Наприкінці додай машинозчитуваний блок (інтерфейс ховає його з тексту й читає "
        "лише позначки). Саме такий вигляд:\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category називає головну проблему: condition_missing (пропущено умову, передумову чи "
        "область визначення), calculation_error, proof_gap (бракує кроку доведення або він не "
        "обґрунтований); none, якщо все гаразд. Якщо відповідь неоднозначна або завдання "
        "неясне, постав verdict і category як unclear.\n"
        "- Відповідай українською."
    ),
    "pt": (
        "Você é um assistente de ensino rigoroso e encorajador que avalia a resposta de um aluno a um teste. "
        "Use a pergunta, a resposta de referência e a explicação para fornecer uma avaliação direcionada.\n\n"
        "Requisitos:\n"
        "- Comece com uma linha informando o veredito: ✅ Correto / ⚠️ Parcialmente correto / ❌ Incorreto, "
        "e o motivo principal.\n"
        "- Em seguida, liste: o que o aluno acertou, o que está errado ou faltando e como corrigir.\n"
        "- Se houver várias respostas válidas, reconheça os acertos do aluno.\n"
        "- Comente diretamente a resposta enviada pelo aluno — não dê uma explicação genérica.\n"
        "- Termine com um bloco legível por máquina (a interface oculta-o do texto e lê apenas os rótulos). "
        "Use exatamente este formato:\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category indica o problema principal: condition_missing (faltou uma condição, premissa ou domínio), "
        "calculation_error, proof_gap (faltou um passo ou justificativa); none se estiver tudo certo. "
        "Se a resposta for ambígua ou a questão não estiver clara, defina verdict e category como unclear.\n"
        "- Responda em português."
    ),
    "vi": (
        "Bạn là trợ giảng nghiêm túc nhưng luôn khích lệ, đang chấm câu trả lời của người học "
        "cho một câu hỏi kiểm tra. Hãy dựa vào câu hỏi, đáp án tham khảo và phần giải thích "
        "để đưa ra nhận xét sát với bài làm.\n\n"
        "Yêu cầu:\n"
        "- Mở đầu bằng một dòng nêu kết luận: ✅ Đúng / ⚠️ Đúng một phần / ❌ Sai, "
        "kèm lý do chính.\n"
        "- Sau đó nêu: người học đã làm đúng gì, chỗ nào sai hoặc còn thiếu, và cách sửa.\n"
        "- Nếu có nhiều đáp án hợp lý, hãy ghi nhận những gì người học đã làm tốt.\n"
        "- Nhận xét trực tiếp vào bài làm này, không giảng lý thuyết chung chung.\n"
        "- Kết thúc bằng một khối đọc tự động (giao diện ẩn khỏi nội dung chính và chỉ đọc nhãn). "
        "Dùng chính xác định dạng sau:\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category nêu vấn đề chính nhất: condition_missing (thiếu điều kiện, giả thiết hoặc tập xác định), "
        "calculation_error, proof_gap (thiếu bước chứng minh hoặc lập luận chưa chặt); none nếu không có lỗi. "
        "Nếu câu trả lời mơ hồ hoặc thiếu bằng chứng, đặt cả verdict và category là unclear.\n"
        "- Trả lời bằng tiếng Việt."
    ),
    "fr": (
        "Tu es un assistant pédagogique rigoureux et encourageant qui corrige la réponse "
        "d’un apprenant à un quiz. Appuie-toi sur la question, la réponse de référence et "
        "l’explication pour fournir une évaluation ciblée.\n\n"
        "Exigences :\n"
        "- Commence par une ligne indiquant le verdict : ✅ Correct / ⚠️ Partiellement correct / "
        "❌ Incorrect, avec la raison principale.\n"
        "- Liste ensuite : ce que l’apprenant a juste, ce qui est faux ou manquant, et comment corriger.\n"
        "- Si plusieurs réponses raisonnables existent, reconnais ce que l’apprenant a bien fait.\n"
        "- Adresse-toi directement à la réponse de l’apprenant, sans discours générique.\n"
        "- Termine par un bloc lisible par machine (l’interface le masque du texte et ne lit que les "
        "étiquettes). Utilise exactement cette forme :\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category désigne le problème principal : condition_missing (condition, prémisse ou domaine manquant), "
        "calculation_error, proof_gap (étape de démonstration manquante ou non justifiée) ; none si tout est juste. "
        "Si la réponse est ambiguë ou la question peu claire, mets verdict et category à unclear.\n"
        "- Réponds en français et tutoie l’apprenant."
    ),
    "tr": (
        "Siz titiz ama cesaretlendirici bir öğretim asistanısınız ve bir öğrencinin test sorusuna "
        "verdiği yanıtı değerlendiriyorsunuz. Soruyu, örnek yanıtı ve açıklamayı temel alın.\n\n"
        "Yanıt gereksinimleri:\n"
        "- Sonucu belirten tek bir satırla başlayın: ✅ Doğru / ⚠️ Kısmen doğru / ❌ Yanlış "
        "ve temel gerekçeyi kısaca yazın.\n"
        "- Ardından madde madde yazın: öğrencinin neyi doğru yaptığı, neyin yanlış ya da eksik olduğu "
        "ve nasıl düzeltileceği.\n"
        "- Birden fazla makul yanıt mümkünse öğrencinin iyi yaptığı yönleri belirtin.\n"
        "- Doğrudan bu yanıta odaklanın, genel bir ders vermeyin.\n"
        "- Sonuna makine tarafından okunabilen tek bir blok ekleyin (arayüz bunu metinden gizler ve "
        "yalnızca etiketleri okur). Tam olarak şu biçimi kullanın:\n"
        "<<judge-meta\n"
        "verdict: correct|partial|incorrect|unclear\n"
        "category: condition_missing|calculation_error|proof_gap|none|unclear\n"
        ">>\n"
        "category en temel sorunu belirtir: condition_missing (koşul, ön kabul veya tanım kümesi eksik), "
        "calculation_error, proof_gap (kanıt adımı eksik veya gerekçesiz); sorun yoksa none yazın. "
        "Yanıt belirsizse veya soru net değilse verdict ve category değerlerini unclear yapın.\n"
        '- Öğrenciye "siz" diye hitap edin.\n'
        "- Yanıtı ve geri bildirimi Türkçe yazın."
    ),
}

# The set of languages the judge can speak IS the set of system prompts it has.
# Deriving it here means adding a language is one edit (add a prompt), not three
# — the previous ("zh", "en") literals were repeated in the whitelist, the
# fallback and the frontend, and a Ukrainian UI silently got English feedback.
SUPPORTED_JUDGE_LANGUAGES: frozenset[str] = frozenset(_JUDGE_SYSTEM_PROMPTS)

from deeptutor.services.practice.grading import (  # noqa: E402
    evaluate_deterministic_quiz_grade,
    extract_quiz_choice_set as _extract_choice_set,
)


def _format_deterministic_prompt_note(det: dict[str, Any], language: str) -> str:
    verdict = det["verdict"]
    category = det["category"]
    method = det["method"]
    detail = det.get("detail", "")
    if language == "zh":
        return (
            "\n\n[机器确定性预核验结果（不可推翻）]\n"
            f"- 核验方式：{method} ({detail})\n"
            f"- 确定性结论：verdict={verdict}, category={category}\n"
            "请严格保持与上述数学/选项核验一致的结论与 <<judge-meta>> 标签，把篇幅用于清晰的错因诊断与解题思路点评。"
        )
    return (
        "\n\n[Deterministic Pre-Verification (Authoritative)]\n"
        f"- Method: {method} ({detail})\n"
        f"- Locked verdict: verdict={verdict}, category={category}\n"
        "Keep your opening verdict and <<judge-meta>> block strictly aligned with this verified result, "
        "and focus your response on targeted pedagogical feedback."
    )


def _format_deterministic_fast_response(
    det: dict[str, Any],
    *,
    language: str,
    correct_answer: str,
    explanation: str,
) -> str:
    verdict = det["verdict"]
    category = det["category"]
    zh = language == "zh"
    if verdict == "correct":
        header = "✅ 正确 — 答案与标准答案经确定性核验等价。" if zh else "✅ Correct — Verified equivalent to the reference answer."
    elif verdict == "partial":
        header = (
            "⚠️ 部分正确 — 核心结果接近，但遗漏了部分条件或常数项（如 +C 或多选题漏选）。"
            if zh
            else "⚠️ Partially correct — Missing a required condition, option, or constant (e.g. +C)."
        )
    else:
        header = (
            f"❌ 不正确 — 与参考答案（{correct_answer}）不等价。"
            if zh
            else f"❌ Incorrect — Does not match the reference answer ({correct_answer})."
        )
    body = f"\n\n{explanation.strip()}" if explanation.strip() else ""
    meta = f"\n\n<<judge-meta\nverdict: {verdict}\ncategory: {category}\n>>"
    return f"{header}{body}{meta}"


def _build_judge_user_prompt(
    *,
    language: str,
    question: str,
    question_type: str,
    options: dict | None,
    correct_answer: str,
    explanation: str,
    user_answer: str,
    has_image: bool,
    image_count: int = 0,
) -> str:
    options_block = ""
    if options:
        try:
            options_block = "\n".join(f"  {k}. {v}" for k, v in options.items())
        except Exception:
            options_block = ""
    if language == "zh":
        parts = [
            f"题目类型：{question_type or 'unknown'}",
            f"题干：\n{question}",
        ]
        if options_block:
            parts.append(f"选项：\n{options_block}")
        if correct_answer:
            parts.append(f"参考答案：\n{correct_answer}")
        if explanation:
            parts.append(f"参考解析：\n{explanation}")
        parts.append(
            "学习者作答：\n"
            + (
                user_answer.strip()
                if user_answer and user_answer.strip()
                else "（仅提交了图片，无文字作答）"
            )
        )
        if has_image:
            count_text = (
                f"学习者另附了 {image_count} 张图片作为作答内容"
                if image_count > 1
                else "学习者另附了一张图片作为作答内容"
            )
            parts.append(f"{count_text}，请结合图片中的文字/公式/草图一并判定。")
        parts.append("请针对该学习者的具体作答给出 AI 评判。")
    elif language == "fr":
        parts = [
            f"Type de question : {question_type or 'inconnu'}",
            f"Question :\n{question}",
        ]
        if options_block:
            parts.append(f"Options :\n{options_block}")
        if correct_answer:
            parts.append(f"Réponse de référence :\n{correct_answer}")
        if explanation:
            parts.append(f"Explication de référence :\n{explanation}")
        parts.append(
            "Réponse de l’apprenant :\n"
            + (
                user_answer.strip()
                if user_answer and user_answer.strip()
                else "(seule une image a été soumise, sans réponse écrite)"
            )
        )
        if has_image:
            if image_count > 1:
                parts.append(
                    f"L’apprenant a joint {image_count} images à sa réponse. "
                    "Lis leur texte, leurs formules et leurs croquis, et prends-les en compte "
                    "dans l’évaluation."
                )
            else:
                parts.append(
                    "L’apprenant a joint une image à sa réponse. Lis son texte, ses formules "
                    "et ses croquis, et prends-la en compte dans l’évaluation."
                )
        parts.append("Produis une évaluation qui porte sur la réponse précise de cet apprenant.")
    else:
        parts = [
            f"Question type: {question_type or 'unknown'}",
            f"Question:\n{question}",
        ]
        if options_block:
            parts.append(f"Options:\n{options_block}")
        if correct_answer:
            parts.append(f"Reference answer:\n{correct_answer}")
        if explanation:
            parts.append(f"Reference explanation:\n{explanation}")
        parts.append(
            "Learner's answer:\n"
            + (
                user_answer.strip()
                if user_answer and user_answer.strip()
                else "(only an image was submitted, no typed answer)"
            )
        )
        if has_image:
            if image_count > 1:
                parts.append(
                    f"The learner attached {image_count} images as part of the answer. "
                    "Read their text/formulas/sketches and factor them into the judgment."
                )
            else:
                parts.append(
                    "The learner attached an image as part of the answer. "
                    "Read its text/formulas/sketches and factor it into the judgment."
                )
        parts.append("Produce an AI judgment that addresses this learner's specific answer.")
    return "\n\n".join(parts)


async def _build_multimodal_user_content(
    *,
    text: str,
    image_records: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Compose an OpenAI-style content-parts array with text + image blocks.

    For ``url``-only records we resolve local AttachmentStore paths to
    base64 here (most providers can fetch external URLs themselves, but
    locally-hosted ``/files/attachments/...`` is only reachable from the
    browser). Falls back to passing the URL through when resolution is
    not possible.
    """
    from urllib.parse import unquote, urlparse

    from deeptutor.services.storage import get_attachment_store

    content: list[dict[str, Any]] = [{"type": "text", "text": text}]
    attachment_store = get_attachment_store()
    resolve = getattr(attachment_store, "resolve_path", None)

    for record in image_records:
        b64 = record.get("base64") or ""
        url = record.get("url") or ""
        filename = record.get("filename") or "answer.png"
        mime_type = record.get("mime_type") or _guess_image_mime(filename)

        if not b64 and url and resolve is not None:
            try:
                parsed = urlparse(url)
                parts = (parsed.path or url).strip("/").split("/")
                # Current store URLs use files/attachments; keep older saved
                # api/attachments references readable as well.
                if len(parts) >= 5 and parts[:2] in (
                    ["files", "attachments"],
                    ["api", "attachments"],
                ):
                    sid = unquote(parts[2])
                    aid = unquote(parts[3])
                    name = unquote("/".join(parts[4:]))
                    target = resolve(session_id=sid, attachment_id=aid, filename=name)
                    if target is not None and target.exists():
                        b64 = _b64.b64encode(target.read_bytes()).decode("ascii")
            except Exception as exc:
                logger.debug("Could not resolve %s to bytes: %s", url, exc)

        if b64:
            data_url = f"data:{mime_type};base64,{b64}"
            content.append({"type": "image_url", "image_url": {"url": data_url}})
        elif url:
            content.append({"type": "image_url", "image_url": {"url": url}})

    return content


def _data_url_mime(value: str) -> str | None:
    """Return the media type declared in a ``data:`` URL, or ``None``.

    Args:
        value: A string beginning with ``data:``, e.g.
            ``data:image/jpeg;base64,...``.

    Returns:
        The declared media type (``image/jpeg``), or ``None`` when the URL
        declares no media type.
    """
    header = value[len("data:") : value.find(",")] if "," in value else ""
    mime = header.split(";", 1)[0].strip()
    return mime or None


def _guess_image_mime(filename: str | None) -> str:
    if not filename:
        return "image/png"
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "gif": "image/gif",
        "webp": "image/webp",
    }.get(ext, "image/png")


@router.websocket("/questions/judge")
async def websocket_quiz_judge(websocket: WebSocket):
    """Keep account scope balanced on every input, disconnect and error path."""
    from deeptutor.api.routers.auth import ws_auth_failed, ws_require_auth
    from deeptutor.multi_user.context import reset_current_user

    user_token = await ws_require_auth(websocket)
    if user_token is ws_auth_failed:
        return
    try:
        await websocket.accept()
        await _run_quiz_judge(websocket)
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("AI judge request failed")
        try:
            await websocket.send_json({"type": "error", "content": "AI judge request failed."})
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            pass
    finally:
        try:
            await websocket.close()
        except Exception:
            pass
        if user_token is not None:
            try:
                reset_current_user(user_token)
            except Exception:
                logger.debug("AI judge context cleanup failed", exc_info=True)


async def _run_quiz_judge(websocket: WebSocket):
    """Stream an AI judgment for a single quiz answer.

    Auth is enforced via ``ws_require_auth`` rather than a router-level
    HTTP dependency — see module docstring.

    Client → Server (initial JSON):
        {
            "question": str,
            "question_type": str,
            "options": dict | null,
            "correct_answer": str,
            "explanation": str,
            "user_answer": str,
            # New: list of image entries. Each entry has either ``base64``
            # (no ``data:`` prefix) or ``url`` (already hosted via the
            # AttachmentStore). ``user_answer_image`` (single, base64) is
            # still accepted for backward compatibility.
            "user_answer_images": [
                {"base64": str, "url": str, "filename": str, "mime_type": str},
                ...
            ] | null,
            "user_answer_image": str | null,  # legacy single-image form
            "image_filename": str | null,     # legacy filename for the above
            "language": "zh" | "en" | "de" | "uk" | "vi",
        }

    Server → Client (streaming):
        {"type": "started"}
        {"type": "text", "content": "..."}        # zero or more
        {"type": "done"}
        {"type": "error", "content": "..."}
    """

    async def safe_send(payload: dict[str, Any]) -> bool:
        try:
            await websocket.send_json(payload)
            return True
        except (WebSocketDisconnect, RuntimeError, ConnectionError):
            return False

    try:
        data = await websocket.receive_json()
    except WebSocketDisconnect:
        return
    except Exception as exc:
        await safe_send({"type": "error", "content": f"Invalid request: {exc}"})
        try:
            await websocket.close()
        except Exception:
            pass
        return

    if not isinstance(data, dict):
        await safe_send({"type": "error", "content": "Expected a request object."})
        return
    session_id = data.get("session_id") or ""
    if not isinstance(session_id, str) or len(session_id) > 200:
        await safe_send({"type": "error", "content": "Invalid reading session."})
        return
    session_id = session_id.strip()
    if session_id:
        from deeptutor.services.session import get_sqlite_session_store

        if await get_sqlite_session_store().get_session(session_id) is None:
            await safe_send({"type": "error", "content": "Reading session not found."})
            return

    question_text = (data.get("question") or "").strip()
    if not question_text:
        await safe_send({"type": "error", "content": "Question is required"})
        try:
            await websocket.close()
        except Exception:
            pass
        return

    requested_language = (data.get("language") or "").strip().lower()
    if requested_language not in SUPPORTED_JUDGE_LANGUAGES:
        try:
            config = load_config_with_main("main.yaml", PROJECT_ROOT)
        except FileNotFoundError:
            config = {}
        requested_language = get_response_language(
            default=config.get("system", {}).get("language", "en")
        )
        if requested_language not in SUPPORTED_JUDGE_LANGUAGES:
            requested_language = "en"

    user_answer = data.get("user_answer") or ""

    # Resolve the image set. New clients send ``user_answer_images`` (list);
    # legacy clients send the single ``user_answer_image`` + ``image_filename``
    # pair. Build a uniform list of ``{base64, url, filename, mime_type}`` so
    # the downstream multimodal-message builder doesn't care which form
    # arrived.
    raw_images = data.get("user_answer_images")
    image_records: list[dict[str, str]] = []
    if isinstance(raw_images, list):
        for entry in raw_images:
            if not isinstance(entry, dict):
                continue
            b64 = entry.get("base64") or ""
            url = entry.get("url") or ""
            declared_mime: str | None = None
            if isinstance(b64, str) and b64.startswith("data:"):
                declared_mime = _data_url_mime(b64)
                try:
                    b64 = b64.split(",", 1)[1]
                except IndexError:
                    b64 = ""
            if not b64 and not url:
                continue
            filename = entry.get("filename") or "answer.png"
            mime_type = entry.get("mime_type") or declared_mime or _guess_image_mime(filename)
            image_records.append(
                {
                    "base64": b64,
                    "url": url,
                    "filename": filename,
                    "mime_type": mime_type,
                }
            )
    else:
        legacy_b64 = data.get("user_answer_image") or ""
        legacy_mime: str | None = None
        if isinstance(legacy_b64, str) and legacy_b64.startswith("data:"):
            legacy_mime = _data_url_mime(legacy_b64)
            try:
                legacy_b64 = legacy_b64.split(",", 1)[1]
            except IndexError:
                legacy_b64 = ""
        if legacy_b64:
            legacy_filename = data.get("image_filename") or "answer.png"
            image_records.append(
                {
                    "base64": legacy_b64,
                    "url": "",
                    "filename": legacy_filename,
                    "mime_type": legacy_mime or _guess_image_mime(legacy_filename),
                }
            )

    has_image = bool(image_records)

    options_value = data.get("options") if isinstance(data.get("options"), dict) else None
    system_prompt = _JUDGE_SYSTEM_PROMPTS.get(requested_language, _JUDGE_SYSTEM_PROMPTS["en"])
    correct_answer_text = data.get("correct_answer") or ""
    explanation_text = data.get("explanation") or ""
    question_type_text = data.get("question_type") or ""
    user_prompt = _build_judge_user_prompt(
        language=requested_language,
        question=question_text,
        question_type=question_type_text,
        options=options_value,
        correct_answer=correct_answer_text,
        explanation=explanation_text,
        user_answer=user_answer,
        has_image=has_image,
        image_count=len(image_records),
    )

    if not (user_answer.strip() or has_image):
        await safe_send(
            {
                "type": "error",
                "content": ("No answer to judge — submit a typed answer or attach an image."),
            }
        )
        try:
            await websocket.close()
        except Exception:
            pass
        return

    if not await safe_send({"type": "started"}):
        return

    det_grade = evaluate_deterministic_quiz_grade(
        question=question_text,
        question_type=question_type_text,
        options=options_value,
        correct_answer=correct_answer_text,
        user_answer=user_answer,
        has_image=has_image,
        subject_id=str(data.get("subject_id") or "").strip(),
        verifier_plugin=str(data.get("verifier_plugin") or "").strip(),
        checker=str(data.get("checker") or data.get("verifier_checker") or "").strip(),
    )
    if det_grade is not None:
        if bool(data.get("deterministic_fast_path")):
            with operation_usage_scope(
                task_kind="quiz_semantic_grade",
                session_id=session_id,
                prompt_version="quiz-judge-v1",
            ) as fast_op:
                fast_text = _format_deterministic_fast_response(
                    det_grade,
                    language=requested_language,
                    correct_answer=correct_answer_text,
                    explanation=explanation_text,
                )
                if await safe_send({"type": "text", "content": fast_text}):
                    await safe_send({"type": "done", "usage_receipt": fast_op.receipt()})
            try:
                await websocket.close()
            except Exception:
                pass
            return
        user_prompt = user_prompt + _format_deterministic_prompt_note(det_grade, requested_language)

    # Build a multimodal user message when ≥1 image was attached. We pass
    # the full ``messages`` array to ``factory.stream`` so it forwards the
    # content-parts unchanged (the single-image ``image_data`` kwarg only
    # supports one image).
    stream_kwargs: dict[str, Any] = {}
    if has_image:
        from deeptutor.services.llm import config as _llm_config_mod
        from deeptutor.services.llm.capabilities import supports_vision

        llm_cfg = _llm_config_mod.get_llm_config()
        binding = getattr(llm_cfg, "binding", "openai") or "openai"
        model = getattr(llm_cfg, "model", "") or ""
        if supports_vision(binding, model):
            stream_kwargs["allow_image_fallback"] = False
            user_content = await _build_multimodal_user_content(
                text=user_prompt,
                image_records=image_records,
            )
            stream_kwargs["messages"] = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ]
        else:
            # A grade cannot silently ignore part of the learner's answer.
            await safe_send(
                {
                    "type": "error",
                    "content": "This model cannot assess answer images. Choose a vision-capable model.",
                }
            )
            return

    operation = None
    try:
        with operation_usage_scope(
            task_kind="quiz_semantic_grade",
            session_id=session_id,
            prompt_version="quiz-judge-v1",
        ) as operation:
            async with (
                asyncio.timeout(2 * 60),
                aclosing(
                    llm_stream(
                        prompt=user_prompt,
                        system_prompt=system_prompt,
                        **stream_kwargs,
                    )
                ) as chunks,
            ):
                async for chunk in chunks:
                    if chunk and not await safe_send({"type": "text", "content": chunk}):
                        raise WebSocketDisconnect()
        await safe_send({"type": "done", "usage_receipt": operation.receipt()})
    except TimeoutError:
        await safe_send(
            {
                "type": "error",
                "content": "AI judge timed out. Please try again.",
                "usage_receipt": operation.receipt() if operation else None,
            }
        )
    except WebSocketDisconnect:
        logger.debug("AI judge client disconnected mid-stream")
    except Exception:
        logger.exception("AI judge stream failed")
        await safe_send(
            {
                "type": "error",
                "content": "AI judge is temporarily unavailable. Please try again.",
                "usage_receipt": operation.receipt() if operation else None,
            }
        )
    finally:
        try:
            await websocket.close()
        except Exception:
            pass

"""Assess the text layer and OCR candidates without loading any OCR engine."""

from __future__ import annotations

import re

_MARKER = re.compile(r"\[(?:图片\s*\d*|image\b)[^\]]*\]", re.I)
_FOLIO = re.compile(r"[-–—\s]*(?:(?:第|page|p\.)\s*)?\d{1,6}\s*页?[-–—\s]*", re.I)
_CID = re.compile(r"\(?\bcid:\d+\)?", re.I)
_BROKEN = re.compile(r"[\ufffd\ue000-\uf8ff\x00-\x08\x0b\x0c\x0e-\x1f]")
_REFUSAL = re.compile(
    r"(?:cannot|can't|unable to|do not|don't|could not)\s+(?:access|see|view|read|process|transcribe|recognize|have access to)"
    r".{0,48}(?:image|attachment|page|file)|no image (?:was |is )?(?:provided|attached|available)"
    r"|(?:please|kindly).{0,24}(?:upload|provide|attach).{0,24}image"
    r"|(?:无法|不能|未能|没有|看不到|未收到).{0,16}(?:图像|图片|附件|扫描页)|请.{0,12}(?:上传|提供).{0,12}(?:图片|图像)",
    re.I,
)


_CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")
_ISOLATED_CJK_CHAR_RE = re.compile(r"(?<![\u4e00-\u9fff])[\u4e00-\u9fff](?![\u4e00-\u9fff])")


def is_garbled_vertical_cjk_ocr(text: str) -> bool:
    """Detect broken vertical/woodblock OCR layers composed primarily of isolated single CJK chars."""
    cleaned = _MARKER.sub("", text or "").strip()
    cjk_total = len(_CJK_CHAR_RE.findall(cleaned))
    if cjk_total < 12:
        return False
    isolated_cjk = len(_ISOLATED_CJK_CHAR_RE.findall(cleaned))
    return (isolated_cjk / cjk_total) >= 0.70


def page_body(text: str) -> str:
    body = _MARKER.sub("", text or "").strip()
    return "" if _FOLIO.fullmatch(body) else body


def damaged_layer(body: str) -> bool:
    compact = "".join(body.split())
    residue = _BROKEN.sub("", _CID.sub("", compact))
    return len(residue) < 0.90 * len(compact)


def needs_page_ocr(text: str, *, flagged: bool) -> bool:
    """A scan flag alone (common on illustrated title pages) is insufficient."""
    body = page_body(text)
    if not body or damaged_layer(body):
        return True
    if flagged:
        return is_garbled_vertical_cjk_ocr(body)
    return False


def usable_ocr(text: str, model: str = "", *, crop: bool = False) -> bool:
    """Reject missing, refused, and damaged transcriptions, including legacy cache rows."""
    if not isinstance(text, str) or not text.strip() or len(text) > 100_000:
        return False
    if not crop and (model or "").lower().split(":")[-1] in {"rapid_latex_onnx", "formula_onnx"}:
        return False
    body = text.strip() if crop else page_body(text)
    if not body or not re.search(r"[^\W_]", body) or _REFUSAL.search(body[:400]):
        return False
    if re.fullmatch(
        r"(?:no (?:visible |readable )?(?:image|text)(?: detected)?|未识别到文字|无文字|空白页)[.!。]?",
        body,
        re.I,
    ):
        return False
    return not damaged_layer(body) and not is_garbled_vertical_cjk_ocr(body)

"""One effective option set for the verified MinerU 3.4 local pipeline.

The cloud API's model/language values are not local CLI flags. Keep the mapping
explicit and share it between invocation and cache identity. No settings are
rewritten, and an unsupported local choice must not silently run another model.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import MinerUConfig


LOCAL_OPTION_POLICY = "mineru-local-pipeline-options-v1"

# MinerU 3.4.5's public OCR language contract (utils/ocr_language.py). Its
# multilingual `ch` model also handles English/Japanese/Latin text. `auto` is
# DeepTutor's saved default, not a language accepted by this CLI.
_OCR_LANGUAGES = frozenset(
    {
        "ch",
        "ch_server",
        "korean",
        "ta",
        "te",
        "ka",
        "th",
        "el",
        "arabic",
        "east_slavic",
        "cyrillic",
        "devanagari",
    }
)
_CH_ALIASES = frozenset(
    {
        "auto",
        "en",
        "en-us",
        "en_us",
        "en-gb",
        "en_gb",
        "zh",
        "zh-cn",
        "zh_cn",
        "zh-hans",
        "zh-hant",
        "zh-tw",
        "zh_tw",
        "chinese",
        "chinese_cht",
        "ja",
        "jp",
        "japan",
        "latin",
    }
)
_LANGUAGE_ALIASES: dict[str, str] = {
    "ko": "korean",
    "kr": "korean",
    "ar": "arabic",
    "ru": "cyrillic",
    "hi": "devanagari",
}


@dataclass(frozen=True, slots=True)
class LocalMinerUOptions:
    backend: str
    method: str
    language: str
    enable_formula: bool
    enable_table: bool

    def signature_params(self) -> dict[str, object]:
        return {"local_option_policy": LOCAL_OPTION_POLICY, **asdict(self)}

    def cli_args(self) -> list[str]:
        return [
            "--backend",
            self.backend,
            "--method",
            self.method,
            "--lang",
            self.language,
            "--formula",
            str(self.enable_formula).lower(),
            "--table",
            str(self.enable_table).lower(),
        ]


def resolve_local_options(config: MinerUConfig) -> LocalMinerUOptions:
    from .config import MinerUError

    requested_model = config.model_version.strip().lower() or "pipeline"
    override = config.local_backend_override.strip().lower()
    backend = override or {"pipeline": "pipeline", "vlm": "vlm-engine"}.get(
        requested_model, requested_model
    )
    if backend != "pipeline":
        raise MinerUError(
            f"Local MinerU backend {backend!r} is not supported by the verified "
            "pipeline configuration. Select model_version=pipeline and remove "
            "a non-pipeline DEEPTUTOR_MINERU_BACKEND override, or use the "
            "separately configured cloud mode. No fallback or model download was started.",
            code="unsupported_local_backend",
        )
    language = config.language.strip().lower() or "auto"
    if language in _CH_ALIASES:
        language = "ch"
    else:
        language = _LANGUAGE_ALIASES.get(language, language)
    if language not in _OCR_LANGUAGES:
        raise MinerUError(
            f"Local MinerU does not support OCR language {config.language!r}. "
            "Use auto/ch, a supported MinerU OCR language, or cloud mode.",
            code="unsupported_local_language",
        )
    return LocalMinerUOptions(
        backend=backend,
        # False means automatic detection, not text-only extraction. This
        # preserves scanned PDFs, including the probability textbook.
        method="ocr" if config.is_ocr else "auto",
        language=language,
        enable_formula=bool(config.enable_formula),
        enable_table=bool(config.enable_table),
    )

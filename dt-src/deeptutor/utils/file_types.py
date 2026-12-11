"""
File Type Router
================

Centralized file type classification and routing for the RAG pipeline.
Determines the appropriate processing method for each document type.
"""

import codecs
from dataclasses import dataclass
from enum import Enum
import logging
from pathlib import Path
from typing import List

logger = logging.getLogger(__name__)


class DocumentType(Enum):
    """Document type classification."""

    PDF = "pdf"
    TEXT = "text"
    MARKDOWN = "markdown"
    DOCX = "docx"
    SPREADSHEET = "spreadsheet"
    PRESENTATION = "presentation"
    EPUB = "epub"
    IMAGE = "image"
    DOCUMENT = "document"
    UNKNOWN = "unknown"


@dataclass
class FileClassification:
    """Result of file classification."""

    parser_files: List[str]
    text_files: List[str]
    image_files: List[str]
    unsupported: List[str]


class FileTypeRouter:
    """File type router for the RAG pipeline.

    Classifies files before processing to route them to appropriate handlers:
    - PDF / Office / EPUB files -> parser-based text extraction
    - Text files -> Direct read (fast, simple)
    - Unsupported -> Skip with warning
    """

    MARGINNOTE_ARCHIVES = frozenset({".mn4", ".marginpkg"})
    PDF_EXTENSIONS = {".pdf"}
    OFFICE_EXTENSIONS = {".docx", ".xlsx", ".pptx"}
    EPUB_EXTENSIONS = {".epub"}
    PARSER_EXTENSIONS = PDF_EXTENSIONS | OFFICE_EXTENSIONS | EPUB_EXTENSIONS

    TEXT_EXTENSIONS = {
        # Plain text & docs
        ".txt",
        ".text",
        ".log",
        ".md",
        ".markdown",
        ".vtt",
        ".srt",
        ".rst",
        ".asciidoc",
        # Data / config
        ".json",
        ".jsonc",
        ".json5",
        ".yaml",
        ".yml",
        ".toml",
        ".csv",
        ".tsv",
        ".ini",
        ".cfg",
        ".conf",
        ".env",
        ".properties",
        # Typesetting
        ".tex",
        ".latex",
        ".bib",
        # JavaScript / TypeScript family
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".mts",
        ".cts",
        ".jsx",
        ".tsx",
        # Web frameworks
        ".vue",
        ".svelte",
        # Python / Notebooks
        ".py",
        ".ipynb",
        # JVM languages
        ".java",
        ".kt",
        ".kts",
        ".scala",
        ".groovy",
        ".gradle",
        # Systems languages
        ".c",
        ".h",
        ".cpp",
        ".cc",
        ".cxx",
        ".hpp",
        ".hh",
        ".hxx",
        ".cs",
        ".go",
        ".rs",
        ".zig",
        ".nim",
        # Apple platforms
        ".swift",
        ".m",
        ".mm",
        # Scripting
        ".rb",
        ".php",
        ".pl",
        ".pm",
        ".lua",
        ".r",
        ".jl",
        ".dart",
        # Functional
        ".hs",
        ".clj",
        ".cljs",
        ".cljc",
        ".ex",
        ".exs",
        ".erl",
        ".ml",
        ".mli",
        ".fs",
        ".fsx",
        ".lisp",
        ".lsp",
        ".scm",
        ".rkt",
        # Web markup / styles
        ".html",
        ".htm",
        ".xml",
        ".svg",
        ".css",
        ".scss",
        ".sass",
        ".less",
        # Smart contracts
        ".sol",
        # Shells / editors
        ".sh",
        ".bash",
        ".zsh",
        ".fish",
        ".ps1",
        ".vim",
        # Query / IDL
        ".sql",
        ".graphql",
        ".gql",
        ".proto",
        # Build / infra
        ".cmake",
        ".mk",
        ".tf",
        ".hcl",
        ".nginxconf",
        ".dockerfile",
    }

    IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tiff", ".tif"}

    @classmethod
    def get_document_type(cls, file_path: str) -> DocumentType:
        """Classify a single file by its type."""
        ext = cls.get_extension(file_path)

        if ext in cls.PDF_EXTENSIONS:
            return DocumentType.PDF
        elif ext in cls.TEXT_EXTENSIONS:
            return DocumentType.TEXT
        elif ext == ".docx":
            return DocumentType.DOCX
        elif ext == ".xlsx":
            return DocumentType.SPREADSHEET
        elif ext == ".pptx":
            return DocumentType.PRESENTATION
        elif ext in cls.EPUB_EXTENSIONS:
            return DocumentType.EPUB
        elif ext in cls.IMAGE_EXTENSIONS:
            return DocumentType.IMAGE
        elif ext in cls.get_parser_extensions():
            # Formats added by optional rich parsers, such as OpenDocument,
            # legacy Office, mail, archives, audio/video and scientific data.
            return DocumentType.DOCUMENT
        else:
            if cls._is_text_file(file_path):
                return DocumentType.TEXT
            if cls.active_parser_accepts_any_format():
                return DocumentType.DOCUMENT
            return DocumentType.UNKNOWN

    @classmethod
    def _is_text_file(cls, file_path: str, sample_size: int = 8192) -> bool:
        """Detect if a file is text-based by examining its content."""
        try:
            with open(file_path, "rb") as f:
                chunk = f.read(sample_size)
                if b"\x00" in chunk:
                    return False
                decoder = codecs.getincrementaldecoder("utf-8")()
                decoder.decode(chunk, final=False)
                # Finish only a code point cut by the sample, never ignore bad bytes.
                while decoder.getstate()[0]:
                    extra = f.read(1)
                    decoder.decode(extra, final=not extra)
            return True
        except (UnicodeDecodeError, IOError, OSError):
            return False

    @classmethod
    def classify_files(cls, file_paths: List[str]) -> FileClassification:
        """Classify a list of files by processing method."""
        parser_files = []
        text_files = []
        image_files = []
        unsupported = []

        for path in file_paths:
            doc_type = cls.get_document_type(path)

            if doc_type in (
                DocumentType.PDF,
                DocumentType.DOCX,
                DocumentType.SPREADSHEET,
                DocumentType.PRESENTATION,
                DocumentType.EPUB,
                DocumentType.DOCUMENT,
            ):
                parser_files.append(path)
            elif doc_type in (DocumentType.TEXT, DocumentType.MARKDOWN):
                text_files.append(path)
            elif doc_type == DocumentType.IMAGE:
                image_files.append(path)
            else:
                unsupported.append(path)

        logger.debug(
            f"Classified {len(file_paths)} files: "
            f"{len(parser_files)} parser, {len(text_files)} text, "
            f"{len(image_files)} image, {len(unsupported)} unsupported"
        )

        return FileClassification(
            parser_files=parser_files,
            text_files=text_files,
            image_files=image_files,
            unsupported=unsupported,
        )

    TEXT_DECODING_CANDIDATES = (
        "utf-8-sig",
        "utf-8",
        "gb18030",
        "big5",
        "cp950",
        "shift_jis",
        "cp932",
        "euc_jp",
        "gbk",
        "gb2312",
        "latin-1",
        "cp1252",
    )

    @staticmethod
    def _score_decoded_cjk_text(text: str, encoding: str) -> float:
        """BUG-37: Statistical plane-frequency readability scorer distinguishing GB18030, Big5,
        Shift-JIS, EUC-JP, and EUC-KR without sample hardcoding.

        Information-theoretic basis: genuine text lands >90% in each charset's Level-1 common
        plane + standard CJK punctuation / Kana, whereas mojibake scatters uniformly across
        Level-2 obscure Kanji/Hanzi, Unicode PUA, control codes, and non-matching scripts.
        """
        if not text:
            return -100.0
        sample = text[:4096]
        n = len(sample)
        score = 0.0
        non_ascii = 0
        hangul = 0
        hanzi = 0
        kana = 0
        cjk_punct = 0

        for ch in sample:
            cp = ord(ch)
            if cp < 0x80:
                if cp < 0x20 and ch not in "\r\n\t":
                    score -= 25.0
                elif cp == 0x7F:
                    score -= 25.0
                else:
                    score += 0.3
                continue

            non_ascii += 1
            if ch == "\ufffd":
                score -= 30.0
            elif 0xE000 <= cp <= 0xF8FF:
                score -= 25.0
            elif 0x80 <= cp <= 0x9F:
                score -= 25.0
            elif 0xFF61 <= cp <= 0xFF9F:
                # Half-width Katakana rarely dominates real prose; classic Shift-JIS mojibake artifact
                score -= 4.5
            elif 0x3040 <= cp <= 0x30FF:
                kana += 1
                # Genuine Chinese GB/Big5 prose practically never contains Hiragana/Katakana;
                # EUC-JP decoded as GB18030 produces Kana mixed with random GB2312 Hanzi!
                if encoding in ("gb18030", "gbk", "gb2312", "big5", "cp950"):
                    score -= 1.5
                else:
                    score += 4.5
            elif 0xAC00 <= cp <= 0xD7A3:
                hangul += 1
                # Keep single Hangul score slightly below GB2312 Level-1 (2.6) so 2-char GBK strings
                # like `"你好"` never collide into EUC-KR; real Korean sentences win via word-space & Hangul density.
                score += 2.45 if encoding in ("euc_kr", "cp949") else 0.5
            elif ch in "，。！？：；（）「」『』【】《》、—…·～":
                cjk_punct += 1
                score += 4.5
            elif 0x4E00 <= cp <= 0x9FFF:
                hanzi += 1
                # Plane-level frequency discrimination using stdlib codepoint tables
                if encoding in ("gb18030", "gbk", "gb2312"):
                    try:
                        b = ch.encode("gb2312")
                        # GB2312 Level-1 (3,755 most common Simplified Chinese chars): rows 16-55 (0xB0..0xD7)
                        if len(b) == 2 and 0xB0 <= b[0] <= 0xD7:
                            score += 2.6
                        else:
                            score -= 0.6
                    except UnicodeEncodeError:
                        score -= 1.8
                elif encoding in ("big5", "cp950"):
                    try:
                        b = ch.encode("big5")
                        # Big5 Level-1 (5,401 most common Traditional Chinese chars): 0xA440..0xC67E
                        if len(b) == 2 and (0xA4 <= b[0] <= 0xC6):
                            score += 2.6
                        else:
                            score -= 1.0
                    except UnicodeEncodeError:
                        score -= 1.8
                elif encoding in ("shift_jis", "cp932"):
                    try:
                        b = ch.encode("shift_jis")
                        # JIS X 0208 Level-1 Kanji: 0x889F..0x9872
                        if len(b) == 2 and (0x88 <= b[0] <= 0x98):
                            score += 2.6
                        else:
                            score -= 1.2
                    except UnicodeEncodeError:
                        score -= 1.8
                elif encoding in ("euc_jp", "euc_jis_2004"):
                    try:
                        b = ch.encode("euc_jp")
                        # JIS X 0208 Level-1 Kanji in EUC-JP: 0xB0A1..0xCFD3
                        if len(b) == 2 and (0xB0 <= b[0] <= 0xCF):
                            score += 2.6
                        else:
                            score -= 1.2
                    except UnicodeEncodeError:
                        score -= 1.8
                else:
                    score += 0.5
            elif (0x3400 <= cp <= 0x4DBF) or (0x20000 <= cp <= 0x2FA1F):
                score -= 3.5
            elif ch in "∈∷〖〗¨±×÷≠≤≥∞∑∏√∫≈“”‘’":
                score += 0.2 if ch in "“”‘’" else -2.0
            elif 0x00C0 <= cp <= 0x00FF or ch in "€—–’‘“”…":
                score += 1.6
            elif 0x0100 <= cp <= 0x024F:
                score += 1.0
            else:
                score -= 2.0

        # Interleaved Hangul + obscure Hanzi is a classic GBK-decoded-as-EUC-KR artifact:
        # genuine modern Korean prose is overwhelmingly Hangul (>70% of CJK/Hangul chars).
        if encoding in ("euc_kr", "cp949") and non_ascii >= 4:
            if hangul == 0 or (hanzi > hangul * 0.45):
                score -= non_ascii * 3.5
        # Genuine Japanese text almost always includes Kana when non-ASCII length >= 8
        if encoding in ("shift_jis", "cp932", "euc_jp") and non_ascii >= 8 and kana == 0:
            score -= non_ascii * 1.2
        # GB18030 decoding of Korean EUC-KR produces Space-delimited 1-3 char CJK chunks (Korean word spaces!)
        if encoding in ("gb18030", "gbk", "big5", "cp950") and hanzi >= 6:
            # Count ASCII spaces directly surrounded by Hanzi (very common in Korean, rare in Chinese prose)
            space_between_hanzi = sum(
                1
                for i in range(1, len(sample) - 1)
                if sample[i] == " "
                and "\u4e00" <= sample[i - 1] <= "\u9fff"
                and "\u4e00" <= sample[i + 1] <= "\u9fff"
            )
            if space_between_hanzi >= 3:
                score -= space_between_hanzi * 4.0

        return score / max(1, n)

    @classmethod
    def decode_bytes(cls, data: bytes) -> str:
        """Decode raw bytes using BOM-aware detection, strict UTF-8, and scored multi-CJK fallback.

        Used by the chat-attachment extractor and text reader so path-based and
        bytes-based callers share one source of truth for supported encodings,
        including UTF-32/UTF-16LE/BE BOM, UTF-8, GB18030, Big5, Shift-JIS, and EUC-JP.
        """
        if data.startswith((b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff")):
            try:
                return data.decode("utf-32")
            except UnicodeDecodeError:
                pass
        elif data.startswith((b"\xff\xfe", b"\xfe\xff")):
            try:
                return data.decode("utf-16")
            except UnicodeDecodeError:
                pass
        elif data.startswith(b"\xef\xbb\xbf"):
            try:
                return data.decode("utf-8-sig")
            except UnicodeDecodeError:
                pass

        # Fast path: strict UTF-8 succeeds cleanly for all modern UTF-8 / ASCII text.
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            pass

        # BUG-37: Score candidate legacy/CJK encodings using Level-1 plane frequency +
        # charset_normalizer tie-breaking (skipping statistical CN guesswork on tiny <16B inputs
        # where GBK vs Big5 bytes are statistically indistinguishable).
        scored: list[tuple[float, int, str, str]] = []
        cn_preferred: str = ""
        cn_strong: bool = False
        if len(data) >= 16:
            try:
                from charset_normalizer import from_bytes as _cn_from_bytes

                best = _cn_from_bytes(data).best()
                if best is not None and best.encoding:
                    cn_preferred = str(best.encoding).lower().replace("-", "_")
                    cn_strong = len(data) >= 256 and float(getattr(best, "chaos", 1.0)) <= 0.02
            except Exception:  # noqa: BLE001
                cn_preferred = ""

        legacy_encodings = (
            "gb18030",
            "big5",
            "cp950",
            "shift_jis",
            "cp932",
            "euc_jp",
            "euc_kr",
            "cp1252",
            "latin-1",
        )
        seen_enc: set[str] = set()
        ordered_encs = (
            ([cn_preferred] if cn_preferred else [])
            + list(legacy_encodings)
        )
        for priority, enc in enumerate(ordered_encs):
            norm_enc = enc.lower().replace("-", "_")
            if not norm_enc or norm_enc in seen_enc:
                continue
            seen_enc.add(norm_enc)
            try:
                decoded = data.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
            s = cls._score_decoded_cjk_text(decoded, norm_enc)
            # Modest tie-break nudge for charset_normalizer on longer, clean text
            if cn_preferred and norm_enc == cn_preferred:
                has_pua_or_ctrl = any(
                    (0xE000 <= ord(c) <= 0xF8FF) or (ord(c) < 0x20 and c not in "\r\n\t")
                    for c in decoded[:2048]
                )
                if not has_pua_or_ctrl:
                    s += 0.35 if cn_strong else 0.12
            if norm_enc == "latin_1":
                s -= 1.0
            elif norm_enc == "cp1252":
                # Keep cp1252 neutral on pure Western text; only nudge below CJK when CJK is absent
                if cn_preferred and cn_preferred not in ("cp1252", "latin_1") and cn_preferred.startswith("cp125"):
                    s += 0.20
            scored.append((s, -priority, norm_enc, decoded))

        if scored:
            scored.sort(reverse=True)
            return scored[0][3]
        return data.decode("utf-8", errors="replace")

    @classmethod
    async def read_text_file(cls, file_path: str) -> str:
        """Read a text file with automatic BOM-aware encoding detection."""
        with open(file_path, "rb") as f:
            text = cls.decode_bytes(f.read())

        if Path(file_path).suffix.lower() == ".bib":
            from deeptutor.utils.bibtex_converter import bibtex_to_markdown

            return bibtex_to_markdown(text, Path(file_path).stem)
        return text

    @classmethod
    def needs_parser(cls, file_path: str) -> bool:
        """Quick check if a single file needs parser processing."""
        doc_type = cls.get_document_type(file_path)
        return doc_type in (
            DocumentType.PDF,
            DocumentType.DOCX,
            DocumentType.SPREADSHEET,
            DocumentType.PRESENTATION,
            DocumentType.EPUB,
            DocumentType.IMAGE,
            DocumentType.DOCUMENT,
        )

    @classmethod
    def is_text_readable(cls, file_path: str) -> bool:
        """Check if a file can be read directly as text."""
        doc_type = cls.get_document_type(file_path)
        return doc_type in (DocumentType.TEXT, DocumentType.MARKDOWN)

    @classmethod
    def get_supported_extensions(cls) -> set[str]:
        """Get the set of all supported file extensions."""
        return cls.get_parser_extensions() | cls.TEXT_EXTENSIONS | cls.IMAGE_EXTENSIONS

    @classmethod
    def get_parser_extensions(cls) -> set[str]:
        """Parser-backed formats accepted by the knowledge-base pipeline.

        The built-in set remains separate because ``document_extractor`` uses
        it for text-only parsing. Lightweight format helpers contribute every
        adapter's current upstream list without importing optional engines.
        """
        from deeptutor.services.parsing.engines.formats import known_parser_formats

        return cls.PARSER_EXTENSIONS | set(known_parser_formats())

    @classmethod
    def accepted_upload_extensions(cls) -> set[str]:
        from deeptutor.services.parsing.service import get_parse_service

        return get_parse_service().accepted_extensions()

    @classmethod
    def active_parser_accepts_any_format(cls) -> bool:
        """Whether the selected engine delegates format detection at runtime."""
        try:
            from deeptutor.services.parsing.engines.factory import get_parser
            from deeptutor.services.parsing.service import get_parse_service

            service = get_parse_service()
            return not get_parser(service.active_engine()).supported_formats()
        except Exception:
            return False

    @classmethod
    def get_extension(
        cls, file_path: str | Path, extensions: set[str] | frozenset[str] | None = None
    ) -> str:
        """Return the longest recognized suffix, including compound suffixes."""
        name = Path(file_path).name.lower()
        candidates = extensions if extensions is not None else cls.get_supported_extensions()
        matches = [
            extension.lower() for extension in candidates if name.endswith(extension.lower())
        ]
        return max(matches, key=len) if matches else Path(file_path).suffix.lower()

    @classmethod
    def has_supported_extension(cls, file_path: str | Path) -> bool:
        """Return True when ``file_path`` has a supported extension.

        The check is case-insensitive so files such as ``Report.PDF`` are
        discovered consistently across upload, CLI, folder sync, and reindex.
        """
        if cls.active_parser_accepts_any_format():
            return True
        supported = cls.get_supported_extensions()
        return cls.get_extension(file_path, supported) in supported

    @classmethod
    def collect_supported_files(cls, directory: str | Path, recursive: bool = False) -> list[Path]:
        """Collect supported files from a directory with case-insensitive suffix matching."""
        root = Path(directory)
        if not root.exists() or not root.is_dir():
            return []

        paths = root.rglob("*") if recursive else root.iterdir()
        return sorted(
            (path for path in paths if path.is_file() and cls.has_supported_extension(path)),
            key=lambda path: str(path).lower(),
        )

    @classmethod
    def get_glob_patterns(cls) -> list[str]:
        """Get glob patterns for file searching."""
        return [f"*{ext}" for ext in sorted(cls.get_supported_extensions())]
